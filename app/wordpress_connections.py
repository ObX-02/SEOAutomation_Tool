
import os
from urllib.parse import urlparse, urlunparse

import requests
from cryptography.fernet import Fernet, InvalidToken
from flask import Blueprint, jsonify, request, session


def init_wordpress_connections(app, get_db):
    wordpress_bp = Blueprint(
        "wordpress_connections",
        __name__,
        url_prefix="/api/wordpress/connections"
    )

    def get_cipher():
        key = os.getenv("WORDPRESS_ENCRYPTION_KEY")
        if not key:
            raise RuntimeError("WORDPRESS_ENCRYPTION_KEY is not configured.")
        return Fernet(key.encode())

    def authenticated():
        return bool(session.get("user_id"))

    def get_project(conn, project_id):
        project = conn.execute(
            "SELECT * FROM projects WHERE id = %s",
            (project_id,)
        ).fetchone()

        if not project:
            return None

        # Check project ownership when the projects table has a user_id column.
        if "user_id" in project:
            if str(project["user_id"]) != str(session.get("user_id")):
                return None

        return project

    def normalize_site_url(value):
        value = (value or "").strip().rstrip("/")

        parsed = urlparse(value)

        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise ValueError("Enter a valid website URL starting with http:// or https://.")

        if parsed.username or parsed.password:
            raise ValueError("Do not include credentials in the website URL.")

        if parsed.query or parsed.fragment:
            raise ValueError("Website URL must not contain query parameters or fragments.")

        return urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path.rstrip("/"),
            "",
            "",
            ""
        ))

    def wordpress_request(site_url, username, password):
        endpoint = site_url.rstrip("/") + "/wp-json/wp/v2/users/me"

        response = requests.get(
            endpoint,
            auth=(username, password),
            timeout=20,
            headers={"Accept": "application/json"}
        )

        if response.status_code == 401:
            raise ValueError("WordPress authentication failed. Check username and Application Password.")

        if response.status_code == 403:
            raise ValueError("WordPress denied access. Check Application Password permissions.")

        response.raise_for_status()

        data = response.json()

        if not isinstance(data, dict) or not data.get("id"):
            raise ValueError("WordPress returned an unexpected response.")

        return data

    @wordpress_bp.route("", methods=["GET"])
    def list_connections():
        if not authenticated():
            return jsonify({"error": "Please log in first."}), 401

        try:
            with get_db() as conn:
                rows = conn.execute(
                    """
                    SELECT
                        wc.id,
                        wc.project_id,
                        wc.site_url,
                        wc.username,
                        wc.connection_status,
                        wc.wordpress_user_id,
                        wc.wordpress_user_name,
                        wc.last_checked_at,
                        wc.last_error,
                        wc.created_at,
                        p.name AS project_name
                    FROM wordpress_connections wc
                    JOIN projects p ON p.id = wc.project_id
                    ORDER BY wc.created_at DESC
                    """
                ).fetchall()

            return jsonify({"connections": rows}), 200

        except Exception:
            app.logger.exception("Could not load WordPress connections.")
            return jsonify({"error": "Could not load WordPress connections."}), 500

    @wordpress_bp.route("", methods=["POST"])
    def create_connection():
        if not authenticated():
            return jsonify({"error": "Please log in first."}), 401

        data = request.get_json(silent=True) or {}

        try:
            project_id = int(data.get("project_id"))
            site_url = normalize_site_url(data.get("site_url"))
            username = (data.get("username") or "").strip()
            app_password = (data.get("app_password") or "").strip()

            if not username or not app_password:
                return jsonify({
                    "error": "WordPress username and Application Password are required."
                }), 400

            with get_db() as conn:
                project = get_project(conn, project_id)

                if not project:
                    return jsonify({"error": "Project not found or access denied."}), 404

                existing = conn.execute(
                    "SELECT id FROM wordpress_connections WHERE project_id = %s",
                    (project_id,)
                ).fetchone()

                if existing:
                    return jsonify({
                        "error": "This project already has a WordPress connection. Update or disconnect it first."
                    }), 409

                encrypted_password = get_cipher().encrypt(
                    app_password.encode()
                ).decode()

                conn.execute(
                    """
                    INSERT INTO wordpress_connections (
                        project_id,
                        site_url,
                        username,
                        app_password_encrypted,
                        connection_status
                    )
                    VALUES (%s, %s, %s, %s, 'pending')
                    """,
                    (
                        project_id,
                        site_url,
                        username,
                        encrypted_password
                    )
                )

            return jsonify({
                "message": "WordPress connection saved. Test the connection next."
            }), 201

        except (TypeError, ValueError) as error:
            return jsonify({"error": str(error)}), 400

        except Exception:
            app.logger.exception("Could not save WordPress connection.")
            return jsonify({"error": "Could not save WordPress connection."}), 500

    @wordpress_bp.route("/<int:connection_id>/test", methods=["POST"])
    def test_connection(connection_id):
        if not authenticated():
            return jsonify({"error": "Please log in first."}), 401

        try:
            with get_db() as conn:
                connection = conn.execute(
                    """
                    SELECT wc.*, p.id AS checked_project_id
                    FROM wordpress_connections wc
                    JOIN projects p ON p.id = wc.project_id
                    WHERE wc.id = %s
                    """,
                    (connection_id,)
                ).fetchone()

                if not connection:
                    return jsonify({"error": "Connection not found."}), 404

                project = get_project(conn, connection["project_id"])

                if not project:
                    return jsonify({"error": "Project access denied."}), 403

                password = get_cipher().decrypt(
                    connection["app_password_encrypted"].encode()
                ).decode()

                try:
                    wp_user = wordpress_request(
                        connection["site_url"],
                        connection["username"],
                        password
                    )

                    conn.execute(
                        """
                        UPDATE wordpress_connections
                        SET connection_status = 'connected',
                            wordpress_user_id = %s,
                            wordpress_user_name = %s,
                            last_checked_at = CURRENT_TIMESTAMP,
                            last_error = NULL,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (
                            wp_user["id"],
                            wp_user.get("name", ""),
                            connection_id
                        )
                    )

                    return jsonify({
                        "message": "WordPress connection successful.",
                        "wordpress_user": wp_user.get("name", ""),
                        "wordpress_user_id": wp_user["id"]
                    }), 200

                except (ValueError, requests.RequestException) as error:
                    conn.execute(
                        """
                        UPDATE wordpress_connections
                        SET connection_status = 'error',
                            last_checked_at = CURRENT_TIMESTAMP,
                            last_error = %s,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (str(error)[:1000], connection_id)
                    )

                    return jsonify({"error": str(error)}), 400

        except InvalidToken:
            return jsonify({"error": "Saved password could not be decrypted. Check your encryption key."}), 500

        except Exception:
            app.logger.exception("WordPress connection test failed.")
            return jsonify({"error": "Could not test WordPress connection."}), 500

    @wordpress_bp.route("/<int:connection_id>", methods=["DELETE"])
    def delete_connection(connection_id):
        if not authenticated():
            return jsonify({"error": "Please log in first."}), 401

        try:
            with get_db() as conn:
                connection = conn.execute(
                    """
                    SELECT project_id
                    FROM wordpress_connections
                    WHERE id = %s
                    """,
                    (connection_id,)
                ).fetchone()

                if not connection:
                    return jsonify({"error": "Connection not found."}), 404

                if not get_project(conn, connection["project_id"]):
                    return jsonify({"error": "Project access denied."}), 403

                conn.execute(
                    "DELETE FROM wordpress_connections WHERE id = %s",
                    (connection_id,)
                )

            return jsonify({"message": "WordPress connection disconnected."}), 200

        except Exception:
            app.logger.exception("Could not disconnect WordPress.")
            return jsonify({"error": "Could not disconnect WordPress."}), 500

    app.register_blueprint(wordpress_bp)
