
import os
from urllib.parse import urlparse

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import (
    Blueprint,
    jsonify,
    render_template,
    request,
    session,
    redirect,
)
from psycopg.errors import UniqueViolation


def init_wordpress_publisher(app, get_db):

    publisher = Blueprint("wordpress_publisher", __name__)

    # --------------------------------------------------
    # Authentication
    # --------------------------------------------------

    def is_logged_in():
        return bool(session.get("user_id"))

    def login_required_response():
        return jsonify({
            "status": "error",
            "message": "Please log in first."
        }), 401

    # --------------------------------------------------
    # Decrypt WordPress Application Password
    # --------------------------------------------------

    def decrypt_application_password(encrypted_password):

        encryption_key = os.getenv("WORDPRESS_ENCRYPTION_KEY")

        if not encryption_key:
            raise RuntimeError(
                "WORDPRESS_ENCRYPTION_KEY is missing from .env."
            )

        cipher = Fernet(encryption_key.encode("utf-8"))

        return cipher.decrypt(
            encrypted_password.encode("utf-8")
        ).decode("utf-8")

    # --------------------------------------------------
    # Validate WordPress URL
    # --------------------------------------------------

    def validate_wordpress_url(site_url):

        site_url = (site_url or "").strip().rstrip("/")
        parsed = urlparse(site_url)

        if parsed.scheme not in ("http", "https"):
            raise ValueError(
                "WordPress URL must start with http:// or https://."
            )

        if not parsed.hostname or not parsed.netloc:
            raise ValueError("Please enter a valid WordPress URL.")

        if parsed.username or parsed.password:
            raise ValueError(
                "Do not include login credentials in the website URL."
            )

        return site_url

    # --------------------------------------------------
    # WordPress REST API Request
    # --------------------------------------------------

    def wordpress_request(
        site_url,
        username,
        application_password,
        endpoint,
        method="GET",
        payload=None
    ):

        site_url = validate_wordpress_url(site_url)

        api_url = (
            site_url
            + "/wp-json/wp/v2/"
            + endpoint.lstrip("/")
        )

        return requests.request(
            method=method,
            url=api_url,
            auth=(username, application_password),
            json=payload,
            timeout=30,
            allow_redirects=False
        )

    # --------------------------------------------------
    # Publisher Page
    # --------------------------------------------------

    @publisher.route("/wordpress-publisher")
    def publisher_page():

        if not is_logged_in():
            return redirect("/login?next=/wordpress-publisher")

        return render_template("wordpress_publisher.html")

    # --------------------------------------------------
    # Get Posts Connected to WordPress
    # --------------------------------------------------

    @publisher.route(
        "/api/wordpress/publishable-posts",
        methods=["GET"]
    )
    def publishable_posts():

        if not is_logged_in():
            return login_required_response()

        try:
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT
                            sp.id,
                            sp.project_id,
                            sp.title,
                            sp.content,
                            sp.approval_status,
                            sp.created_at,
                            p.name AS project_name,
                            wc.site_url,
                            wc.connection_status,
                            wp.published_url,
                            wp.publication_status,
                            wp.published_at
                        FROM social_posts sp
                        JOIN projects p
                            ON p.id = sp.project_id
                        JOIN wordpress_connections wc
                            ON wc.project_id = sp.project_id
                        LEFT JOIN wordpress_publications wp
                            ON wp.post_id = sp.id
                        ORDER BY sp.created_at DESC
                        LIMIT 100
                    """)

                    posts = cur.fetchall()

            return jsonify({
                "status": "success",
                "posts": posts
            }), 200

        except Exception:
            app.logger.exception(
                "Failed to load WordPress publishable posts."
            )

            return jsonify({
                "status": "error",
                "message": "Could not load posts. Check the database."
            }), 500

    # --------------------------------------------------
    # Test WordPress Connection
    # --------------------------------------------------

    @publisher.route(
        "/api/wordpress/publisher-test/<int:project_id>",
        methods=["POST"]
    )
    def test_wordpress_connection(project_id):

        if not is_logged_in():
            return login_required_response()

        try:
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT
                            site_url,
                            username,
                            app_password_encrypted
                        FROM wordpress_connections
                        WHERE project_id = %s
                    """, (project_id,))

                    connection = cur.fetchone()

            if not connection:
                return jsonify({
                    "status": "error",
                    "message": "No WordPress connection found."
                }), 404

            password = decrypt_application_password(
                connection["app_password_encrypted"]
            )

            response = wordpress_request(
                site_url=connection["site_url"],
                username=connection["username"],
                application_password=password,
                endpoint="users/me"
            )

            if response.status_code != 200:
                return jsonify({
                    "status": "error",
                    "message": (
                        "WordPress connection failed. "
                        "Check URL, username and Application Password."
                    )
                }), 400

            wordpress_user = response.json()

            return jsonify({
                "status": "success",
                "message": "WordPress connection is working.",
                "wordpress_user": wordpress_user.get(
                    "name", "Connected WordPress User"
                )
            }), 200

        except InvalidToken:
            return jsonify({
                "status": "error",
                "message": (
                    "Application Password decryption failed. "
                    "Check WORDPRESS_ENCRYPTION_KEY."
                )
            }), 500

        except (ValueError, RuntimeError) as error:
            return jsonify({
                "status": "error",
                "message": str(error)
            }), 400

        except requests.RequestException:
            app.logger.exception("WordPress connection test failed.")

            return jsonify({
                "status": "error",
                "message": "Could not reach the WordPress website."
            }), 502

        except Exception:
            app.logger.exception(
                "Unexpected WordPress connection test error."
            )

            return jsonify({
                "status": "error",
                "message": "Connection test failed."
            }), 500

    # --------------------------------------------------
    # Publish Post to WordPress
    # --------------------------------------------------

    @publisher.route(
        "/api/wordpress/publish/<int:post_id>",
        methods=["POST"]
    )
    def publish_to_wordpress(post_id):

        if not is_logged_in():
            return login_required_response()

        data = request.get_json(silent=True) or {}

        post_status = (
            data.get("status") or "publish"
        ).strip().lower()

        if post_status not in ("publish", "draft"):
            return jsonify({
                "status": "error",
                "message": "Status must be publish or draft."
            }), 400

        try:
            # Load post and connection.
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT
                            sp.id,
                            sp.project_id,
                            sp.title,
                            sp.content,
                            wc.site_url,
                            wc.username,
                            wc.app_password_encrypted
                        FROM social_posts sp
                        JOIN wordpress_connections wc
                            ON wc.project_id = sp.project_id
                        WHERE sp.id = %s
                    """, (post_id,))

                    record = cur.fetchone()

                    if not record:
                        return jsonify({
                            "status": "error",
                            "message": (
                                "Post or WordPress connection was not found."
                            )
                        }), 404

                    cur.execute("""
                        SELECT id, published_url
                        FROM wordpress_publications
                        WHERE post_id = %s
                    """, (post_id,))

                    existing = cur.fetchone()

                    if existing:
                        return jsonify({
                            "status": "error",
                            "message": (
                                "This post already has a WordPress "
                                "publication record."
                            ),
                            "published_url": existing["published_url"]
                        }), 409

            # Decrypt credentials.
            application_password = decrypt_application_password(
                record["app_password_encrypted"]
            )

            # Send content to WordPress.
            wordpress_payload = {
                "title": record["title"],
                "content": record["content"],
                "status": post_status
            }

            response = wordpress_request(
                site_url=record["site_url"],
                username=record["username"],
                application_password=application_password,
                endpoint="posts",
                method="POST",
                payload=wordpress_payload
            )

            if response.status_code not in (200, 201):

                try:
                    error_data = response.json()
                    error_message = error_data.get(
                        "message",
                        "WordPress rejected the post."
                    )
                except ValueError:
                    error_message = (
                        "WordPress returned an invalid response."
                    )

                app.logger.warning(
                    "WordPress publishing failed with HTTP %s",
                    response.status_code
                )

                return jsonify({
                    "status": "error",
                    "message": error_message
                }), 502

            wordpress_post = response.json()

            wordpress_post_id = wordpress_post.get("id")
            published_url = wordpress_post.get("link")

            if not wordpress_post_id or not published_url:
                return jsonify({
                    "status": "error",
                    "message": (
                        "WordPress did not return the post ID or URL."
                    )
                }), 502

            publication_status = (
                "published" if post_status == "publish" else "draft"
            )

            # Save publication history.
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        INSERT INTO wordpress_publications (
                            post_id,
                            project_id,
                            wordpress_post_id,
                            published_url,
                            publication_status
                        )
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        post_id,
                        record["project_id"],
                        wordpress_post_id,
                        published_url,
                        publication_status
                    ))

            return jsonify({
                "status": "success",
                "message": (
                    "Post published successfully on WordPress."
                    if post_status == "publish"
                    else "WordPress draft created successfully."
                ),
                "wordpress_post_id": wordpress_post_id,
                "published_url": published_url,
                "publication_status": publication_status
            }), 200

        except UniqueViolation:
            return jsonify({
                "status": "error",
                "message": "This post already has a publication record."
            }), 409

        except InvalidToken:
            return jsonify({
                "status": "error",
                "message": (
                    "Application Password decryption failed. "
                    "Check your encryption key."
                )
            }), 500

        except (ValueError, RuntimeError) as error:
            return jsonify({
                "status": "error",
                "message": str(error)
            }), 400

        except requests.RequestException:
            app.logger.exception("WordPress publishing request failed.")

            return jsonify({
                "status": "error",
                "message": (
                    "Could not connect to WordPress. "
                    "Check the website URL and connection."
                )
            }), 502

        except Exception:
            app.logger.exception("Unexpected WordPress publishing error.")

            return jsonify({
                "status": "error",
                "message": (
                    "An unexpected error occurred while publishing."
                )
            }), 500

    # Register all publisher routes.
    app.register_blueprint(publisher)
