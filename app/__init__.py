from flask import Flask, render_template, request, session
from dotenv import load_dotenv
from psycopg.rows import dict_row
from urllib.parse import urlparse
from datetime import datetime
from zoneinfo import ZoneInfo
from app.wordpress_connections import init_wordpress_connections
from app.auth import init_auth, login_required
from app.seo_audit import analyze_page

from app.google_search_console import init_google_search_console

from app.wordpress_publisher import init_wordpress_publisher
from app.seo_tools import init_seo_tools, save_seo_report

from app.keyword_research import generate_keyword_ideas
from app.competitor_analysis import analyze_competitors
from app.ai_assistant import (
    ask_seo_assistant,
    generate_social_content
)

import os
import psycopg
import requests


load_dotenv()

PAKISTAN_TZ = ZoneInfo("Asia/Karachi")


def create_app():
    app = Flask(__name__)

    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY")

    if not app.config["SECRET_KEY"]:
        raise RuntimeError("SECRET_KEY is missing from environment.")

    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.getenv("FLASK_ENV", "").lower() == "production"
    )

    
    def get_db():
        database_url = os.getenv("DATABASE_URL")

        if not database_url:
            raise RuntimeError("DATABASE_URL is missing from environment.")

        conn = psycopg.connect(
            database_url,
            row_factory=dict_row
        )

        conn.execute("SET search_path TO public")

        return conn



    init_auth(app, get_db)
    init_wordpress_connections(app, get_db)

    init_wordpress_publisher(app, get_db)

    init_google_search_console(app, get_db)
    init_seo_tools(app, get_db)



    # ==============================
    # Dashboard Routes
    # ==============================

    @app.route("/")
    def home():
        return render_template("dashboard.html")

    @app.route("/dashboard")
    def dashboard():
        return render_template("dashboard.html")

    @app.route("/health")
    def health():
        return {"status": "healthy"}

    @app.route("/db-check")
    def db_check():
        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT current_database()")
                    database = cur.fetchone()["current_database"]

            return {
                "status": "connected",
                "database": database
            }

        except Exception:
            app.logger.exception("Database connection check failed")

            return {
                "status": "error",
                "message": "Database connection failed"
            }, 500

    # ==============================
    # Projects API
    # ==============================

    @app.route("/api/projects", methods=["GET", "POST"])
    def projects_api():

        if request.method == "GET":
            try:
                with get_db() as conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT
                                id,
                                name,
                                website_url,
                                wordpress_url,
                                created_at
                            FROM projects
                            ORDER BY id DESC
                        """)

                        projects = cur.fetchall()

                return {
                    "status": "success",
                    "projects": projects
                }

            except Exception:
                app.logger.exception("Could not load projects")

                return {
                    "status": "error",
                    "message": "Could not load projects"
                }, 500

        data = request.get_json(silent=True) or {}

        name = (data.get("name") or "").strip()
        website_url = (data.get("website_url") or "").strip()
        wordpress_url = (data.get("wordpress_url") or "").strip()

        if not name or not website_url:
            return {
                "status": "error",
                "message": "Project name and website URL are required"
            }, 400

        if not website_url.startswith(("http://", "https://")):
            return {
                "status": "error",
                "message": "Website URL must start with http:// or https://"
            }, 400

        if wordpress_url and not wordpress_url.startswith(
            ("http://", "https://")
        ):
            return {
                "status": "error",
                "message": "WordPress URL must start with http:// or https://"
            }, 400

        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO projects
                            (name, website_url, wordpress_url)
                        VALUES (%s, %s, %s)
                        RETURNING
                            id,
                            name,
                            website_url,
                            wordpress_url,
                            created_at
                    """, (
                        name,
                        website_url,
                        wordpress_url or None
                    ))

                    project = cur.fetchone()

            return {
                "status": "success",
                "message": "Project created successfully",
                "project": project
            }, 201

        except Exception:
            app.logger.exception("Could not save project")

            return {
                "status": "error",
                "message": "Could not save project"
            }, 500

    # ==============================
    # Keyword Research Page
    # ==============================

    @app.route("/keywords")
    def keyword_research_page():
        return render_template("keywords.html")

    # ==============================
    # AI Keyword Research API
    # ==============================

    @app.route("/api/keyword-research", methods=["POST"])
    def keyword_research_api():

        data = request.get_json(silent=True) or {}

        seed_keyword = (data.get("keyword") or "").strip()
        website_url = (data.get("website_url") or "").strip()

        if not seed_keyword:
            return {
                "status": "error",
                "message": "Please enter a keyword."
            }, 400

        if len(seed_keyword) > 255:
            return {
                "status": "error",
                "message": "Keyword must be 255 characters or fewer."
            }, 400

        if website_url and len(website_url) > 2048:
            return {
                "status": "error",
                "message": "Website URL is too long."
            }, 400

        result = generate_keyword_ideas(
            seed_keyword,
            website_url or None
        )

        if result.get("status") != "success":
            return result, 502

        return result

    # ==============================
    # Saved Keywords API
    # ==============================

    @app.route("/api/keywords", methods=["GET", "POST"])
    def keywords_api():

        if request.method == "GET":

            project_id = request.args.get("project_id", type=int)

            try:
                with get_db() as conn:
                    with conn.cursor() as cur:

                        if project_id is not None:
                            cur.execute("""
                                SELECT
                                    id,
                                    project_id,
                                    keyword,
                                    search_volume,
                                    difficulty,
                                    search_intent,
                                    created_at
                                FROM keywords
                                WHERE project_id = %s
                                ORDER BY id DESC
                            """, (project_id,))
                        else:
                            cur.execute("""
                                SELECT
                                    id,
                                    project_id,
                                    keyword,
                                    search_volume,
                                    difficulty,
                                    search_intent,
                                    created_at
                                FROM keywords
                                ORDER BY id DESC
                            """)

                        keywords = cur.fetchall()

                return {
                    "status": "success",
                    "keywords": keywords
                }

            except Exception:
                app.logger.exception("Could not load saved keywords")

                return {
                    "status": "error",
                    "message": "Could not load saved keywords."
                }, 500

        data = request.get_json(silent=True) or {}

        keyword = (data.get("keyword") or "").strip()
        search_intent = (
            data.get("search_intent") or "Informational"
        ).strip().title()

        project_id = data.get("project_id")

        if not keyword:
            return {
                "status": "error",
                "message": "Keyword is required."
            }, 400

        if len(keyword) > 255:
            return {
                "status": "error",
                "message": "Keyword must be 255 characters or fewer."
            }, 400

        valid_intents = {
            "Informational",
            "Navigational",
            "Commercial",
            "Transactional"
        }

        if search_intent not in valid_intents:
            return {
                "status": "error",
                "message": "Invalid search intent."
            }, 400

        if project_id is not None:
            try:
                project_id = int(project_id)

                if project_id <= 0:
                    raise ValueError

            except (ValueError, TypeError):
                return {
                    "status": "error",
                    "message": "Invalid project ID."
                }, 400

        try:
            with get_db() as conn:
                with conn.cursor() as cur:

                    if project_id is not None:
                        cur.execute("""
                            SELECT id
                            FROM projects
                            WHERE id = %s
                        """, (project_id,))

                        if not cur.fetchone():
                            return {
                                "status": "error",
                                "message": "Project not found."
                            }, 404

                    cur.execute("""
                        SELECT
                            id,
                            project_id,
                            keyword,
                            search_volume,
                            difficulty,
                            search_intent,
                            created_at
                        FROM keywords
                        WHERE LOWER(keyword) = LOWER(%s)
                        AND project_id IS NOT DISTINCT FROM %s
                        LIMIT 1
                    """, (keyword, project_id))

                    existing = cur.fetchone()

                    if existing:
                        return {
                            "status": "success",
                            "message": "Keyword is already saved.",
                            "keyword": existing
                        }

                    cur.execute("""
                        INSERT INTO keywords (
                            project_id,
                            keyword,
                            search_volume,
                            difficulty,
                            search_intent
                        )
                        VALUES (%s, %s, NULL, NULL, %s)
                        RETURNING
                            id,
                            project_id,
                            keyword,
                            search_volume,
                            difficulty,
                            search_intent,
                            created_at
                    """, (
                        project_id,
                        keyword,
                        search_intent
                    ))

                    saved_keyword = cur.fetchone()

            return {
                "status": "success",
                "message": "Keyword saved successfully.",
                "keyword": saved_keyword
            }, 201

        except Exception:
            app.logger.exception("Could not save keyword")

            return {
                "status": "error",
                "message": "Could not save keyword."
            }, 500

    # ==============================
    # WordPress Posts API
    # ==============================

    @app.route("/api/wordpress/posts")
    def wordpress_posts():

        project_id = request.args.get("project_id", type=int)

        if not project_id:
            return {
                "status": "error",
                "message": "Project ID is required"
            }, 400

        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT id, name, website_url
                        FROM projects
                        WHERE id = %s
                    """, (project_id,))

                    project = cur.fetchone()

            if not project:
                return {
                    "status": "error",
                    "message": "Project not found"
                }, 404

            website_url = project["website_url"].strip()
            parsed_url = urlparse(website_url)

            if (
                parsed_url.scheme not in ("http", "https")
                or not parsed_url.netloc
            ):
                return {
                    "status": "error",
                    "message": "Invalid website URL"
                }, 400

            api_url = (
                website_url.rstrip("/")
                + "/wp-json/wp/v2/posts"
            )

            response = requests.get(
                api_url,
                params={
                    "per_page": 20,
                    "status": "publish",
                    "_fields": "id,date,link,title,excerpt"
                },
                timeout=15
            )

            response.raise_for_status()

            wordpress_data = response.json()
            posts = []

            for post in wordpress_data:
                posts.append({
                    "id": post.get("id"),
                    "title": post.get(
                        "title", {}
                    ).get("rendered", ""),
                    "url": post.get("link", ""),
                    "date": post.get("date", ""),
                    "excerpt": post.get(
                        "excerpt", {}
                    ).get("rendered", "")
                })

            return {
                "status": "success",
                "project": project["name"],
                "total_posts": len(posts),
                "posts": posts
            }

        except requests.RequestException:
            return {
                "status": "error",
                "message": "Could not connect to WordPress"
            }, 502

        except Exception:
            app.logger.exception("Could not retrieve WordPress posts")

            return {
                "status": "error",
                "message": "Could not retrieve WordPress posts"
            }, 500

   
    # ==============================
    # SEO Audit API
    # ==============================

    @app.route("/api/seo-audit", methods=["POST"])
    @login_required
    def seo_audit_api():

        data = request.get_json(silent=True) or {}
        url = (data.get("url") or "").strip()

        if not url:
            return {
                "status": "error",
                "message": "Website URL is required"
            }, 400

        local_testing_enabled = (
            os.getenv("ALLOW_LOCAL_SEO_AUDIT", "").lower() == "true"
            and os.getenv("FLASK_ENV", "").lower() == "development"
        )

        result = analyze_page(
            url,
            allow_local=local_testing_enabled
        )

        if result.get("status") == "success":
            project_id = data.get("project_id")

            if project_id not in (None, ""):
                try:
                    project_id = int(project_id)
                except (ValueError, TypeError):
                    project_id = None
            else:
                project_id = None

            saved = save_seo_report(
                get_db,
                session["user_id"],
                result,
                project_id
            )

            if not saved:
                app.logger.error(
                    "SEO audit completed, but report could not be saved."
                )

        status_code = (
            200 if result.get("status") == "success" else 502
        )

        return result, status_code

    # ==============================
    # SEO Audit Page
    # ==============================

    @app.route("/seo-audit")
    def seo_audit_page():
        return render_template("seo_audit.html")

    # ==============================
    # WordPress Page
    # ==============================

    @app.route("/wordpress")
    def wordpress_page():
        return render_template("wordpress.html")

    # ==============================
    # WordPress Connections Page
    # ==============================

    @app.route("/wordpress-connections")
    def wordpress_connections_page():
        return render_template("wordpress_connections.html")

    # ==============================
    # AI Assistant
    # ==============================

    @app.route("/ai-assistant")
    def ai_assistant_page():
        return render_template("ai_assistant.html")

    @app.route("/api/ai-assistant", methods=["POST"])
    def ai_assistant_api():

        data = request.get_json(silent=True) or {}

        message = (data.get("message") or "").strip()
        website_url = (data.get("website_url") or "").strip()

        if not message:
            return {
                "status": "error",
                "message": "Please enter your SEO question."
            }, 400

        if len(website_url) > 2048:
            return {
                "status": "error",
                "message": "Website URL is too long."
            }, 400

        result = ask_seo_assistant(
            message,
            website_url or None
        )

        if result.get("status") != "success":
            return result, 500

        return result

    # ==============================
    # Competitor Analysis
    # ==============================

    @app.route("/competitor-analysis")
    def competitor_analysis_page():
        return render_template("competitor_analysis.html")

    @app.route("/api/competitor-analysis", methods=["POST"])
    def competitor_analysis_api():

        data = request.get_json(silent=True) or {}

        main_url = data.get("main_url", "")
        competitor_urls = data.get("competitor_urls", [])

        if not isinstance(main_url, str):
            return {
                "status": "error",
                "message": "Your website URL must be text."
            }, 400

        if not isinstance(competitor_urls, list):
            return {
                "status": "error",
                "message": "Competitor URLs must be provided as a list."
            }, 400

        main_url = main_url.strip()

        if not main_url:
            return {
                "status": "error",
                "message": "Your website URL is required."
            }, 400

        if len(main_url) > 2048:
            return {
                "status": "error",
                "message": "Your website URL is too long."
            }, 400

        if len(competitor_urls) > 4:
            return {
                "status": "error",
                "message": "You can analyze a maximum of four competitors."
            }, 400

        if any(
            not isinstance(url, str) or len(url) > 2048
            for url in competitor_urls
        ):
            return {
                "status": "error",
                "message": "One or more competitor URLs are invalid."
            }, 400

        result = analyze_competitors(
            main_url,
            competitor_urls
        )

        if result.get("status") != "success":
            return result, 400

        return result

    # ==============================
    # Auto Poster Page
    # ==============================

    @app.route("/auto-poster")
    def auto_poster():
        return render_template("auto_poster.html")

    # ==============================
    # Auto Poster - Save Post API
    # ==============================

    @app.route("/api/auto-poster/posts", methods=["POST"])
    def save_social_post():

        data = request.get_json(silent=True) or {}

        project_id = data.get("project_id")
        topic = (data.get("topic") or "").strip()
        content = (data.get("content") or "").strip()
        platforms = data.get("platforms", [])
        publishing_mode = data.get("publishing_mode", "manual")

        scheduled_at = None
        scheduled_at_value = (
            data.get("scheduled_at") or ""
        ).strip()

        # HTML datetime-local values are interpreted as Pakistan local time.
        if scheduled_at_value:
            try:
                scheduled_at = datetime.fromisoformat(
                    scheduled_at_value
                )

                if scheduled_at.tzinfo is not None:
                    scheduled_at = scheduled_at.astimezone(
                        PAKISTAN_TZ
                    ).replace(tzinfo=None)

                now_pakistan = datetime.now(
                    PAKISTAN_TZ
                ).replace(tzinfo=None)

                if scheduled_at <= now_pakistan:
                    return {
                        "status": "error",
                        "message": (
                            "Schedule date and time must be in the future."
                        )
                    }, 400

            except ValueError:
                return {
                    "status": "error",
                    "message": "Invalid schedule date and time."
                }, 400

        allowed_platforms = {
            "wordpress",
            "facebook",
            "instagram",
            "linkedin",
            "pinterest",
            "x",
            "tiktok",
            "youtube",
            "threads"
        }

        if not project_id or not topic or not content:
            return {
                "status": "error",
                "message": "Project, topic and content are required."
            }, 400

        try:
            project_id = int(project_id)

            if project_id <= 0:
                raise ValueError

        except (ValueError, TypeError):
            return {
                "status": "error",
                "message": "Invalid project."
            }, 400

        if not isinstance(platforms, list):
            return {
                "status": "error",
                "message": "Platforms must be a list."
            }, 400

        if not platforms or any(
            not isinstance(platform, str)
            or platform not in allowed_platforms
            for platform in platforms
        ):
            return {
                "status": "error",
                "message": "Select valid social media platforms."
            }, 400

        if publishing_mode not in {"manual", "automatic"}:
            return {
                "status": "error",
                "message": "Invalid publishing mode."
            }, 400

        # Manual posts require approval.
        # Automatic posts are approved immediately.
        approval_status = (
            "pending"
            if publishing_mode == "manual"
            else "approved"
        )

        # A manual schedule remains inactive until approval.
        # Automatic schedules are stored as scheduled.
        schedule_status = (
            "pending_approval"
            if publishing_mode == "manual"
            else "scheduled"
        )

        try:
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        SELECT id
                        FROM projects
                        WHERE id = %s
                    """, (project_id,))

                    if not cur.fetchone():
                        return {
                            "status": "error",
                            "message": "Selected project does not exist."
                        }, 404

                    cur.execute("""
                        INSERT INTO social_posts
                        (
                            project_id,
                            title,
                            content,
                            ai_generated,
                            approval_status,
                            publishing_mode
                        )
                        VALUES (%s, %s, %s, FALSE, %s, %s)
                        RETURNING id
                    """, (
                        project_id,
                        topic,
                        content,
                        approval_status,
                        publishing_mode
                    ))

                    post_id = cur.fetchone()["id"]

                    if scheduled_at:
                        cur.execute("""
                            INSERT INTO post_schedules
                            (
                                post_id,
                                scheduled_at,
                                status
                            )
                            VALUES (%s, %s, %s)
                        """, (
                            post_id,
                            scheduled_at,
                            schedule_status
                        ))

                    for platform in set(platforms):
                        cur.execute("""
                            INSERT INTO social_post_platforms
                            (post_id, platform)
                            VALUES (%s, %s)
                        """, (post_id, platform))

            return {
                "status": "success",
                "message": "Post saved successfully.",
                "post": {
                    "id": post_id,
                    "topic": topic,
                    "platforms": list(set(platforms)),
                    "approval_status": approval_status,
                    "schedule_status": (
                        schedule_status if scheduled_at else None
                    )
                }
            }, 201

        except Exception:
            app.logger.exception("Auto Poster post save failed")

            return {
                "status": "error",
                "message": "Unable to save post. Please try again."
            }, 500

    # ==============================
    # Auto Poster - Get Saved Posts
    # ==============================

    @app.route("/api/auto-poster/posts", methods=["GET"])
    def get_social_posts():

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
                            sp.publishing_mode,
                            sp.created_at,

                            (
                                SELECT ps.scheduled_at
                                FROM post_schedules ps
                                WHERE ps.post_id = sp.id
                                ORDER BY ps.created_at DESC
                                LIMIT 1
                            ) AS scheduled_at,

                            (
                                SELECT ps.status
                                FROM post_schedules ps
                                WHERE ps.post_id = sp.id
                                ORDER BY ps.created_at DESC
                                LIMIT 1
                            ) AS schedule_status,

                            COALESCE(
                                ARRAY_AGG(spp.platform)
                                FILTER (
                                    WHERE spp.platform IS NOT NULL
                                ),
                                ARRAY[]::VARCHAR[]
                            ) AS platforms

                        FROM social_posts sp

                        LEFT JOIN social_post_platforms spp
                            ON sp.id = spp.post_id

                        GROUP BY sp.id
                        ORDER BY sp.created_at DESC
                        LIMIT 50
                    """)

                    posts = cur.fetchall()

            return {
                "status": "success",
                "posts": posts
            }, 200

        except Exception:
            app.logger.exception("Unable to load social posts")

            return {
                "status": "error",
                "message": "Unable to load posts."
            }, 500

    # ==============================
    # Auto Poster - Delete Social Post
    # ==============================

    @app.route(
        "/api/auto-poster/posts/<int:post_id>",
        methods=["DELETE"]
    )
    def delete_social_post(post_id):

        try:
            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        DELETE FROM social_posts
                        WHERE id = %s
                        RETURNING id
                    """, (post_id,))

                    deleted_post = cur.fetchone()

                    if not deleted_post:
                        return {
                            "status": "error",
                            "message": "Post not found."
                        }, 404

            return {
                "status": "success",
                "message": "Post deleted successfully.",
                "post_id": post_id
            }, 200

        except Exception:
            app.logger.exception("Auto Poster post deletion failed")

            return {
                "status": "error",
                "message": "Unable to delete post. Please try again."
            }, 500

    # ==============================
    # Auto Poster - Approve / Reject
    # ==============================

    @app.route(
        "/api/auto-poster/posts/<int:post_id>/approval",
        methods=["POST"]
    )
    def update_social_post_approval(post_id):

        try:
            data = request.get_json(silent=True) or {}

            action = data.get("action", "")

            if not isinstance(action, str):
                return {
                    "status": "error",
                    "message": "Invalid approval action."
                }, 400

            action = action.strip().lower()

            status_map = {
                "approve": "approved",
                "reject": "rejected"
            }

            if action not in status_map:
                return {
                    "status": "error",
                    "message": "Invalid approval action."
                }, 400

            new_status = status_map[action]

            with get_db() as conn:
                with conn.cursor() as cur:

                    cur.execute("""
                        UPDATE social_posts
                        SET
                            approval_status = %s,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                          AND approval_status = 'pending'
                        RETURNING id, publishing_mode
                    """, (new_status, post_id))

                    updated_post = cur.fetchone()

                    if not updated_post:
                        return {
                            "status": "error",
                            "message": (
                                "Post not found or already reviewed."
                            )
                        }, 404

                    # Activate a manually scheduled post after approval.
                    # Cancel its schedule if the post is rejected.
                    schedule_status = (
                        "scheduled"
                        if action == "approve"
                        else "cancelled"
                    )

                    cur.execute("""
                        UPDATE post_schedules
                        SET status = %s
                        WHERE post_id = %s
                          AND status = 'pending_approval'
                    """, (
                        schedule_status,
                        post_id
                    ))

            return {
                "status": "success",
                "message": f"Post {new_status} successfully.",
                "post_id": post_id,
                "approval_status": new_status,
                "schedule_status": (
                    schedule_status
                    if updated_post["publishing_mode"] == "manual"
                    else None
                )
            }, 200

        except Exception:
            app.logger.exception("Auto Poster approval update failed")

            return {
                "status": "error",
                "message": "Unable to update post approval."
            }, 500

    # ==============================
    # Auto Poster - Dashboard Stats
    # ==============================

    @app.route("/api/auto-poster/stats", methods=["GET"])
    def auto_poster_stats():

        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT
                            (
                                SELECT COUNT(*)
                                FROM social_accounts
                                WHERE is_active = TRUE
                            ) AS connected_accounts,

                            (
                                SELECT COUNT(*)
                                FROM social_posts
                                WHERE approval_status = 'pending'
                            ) AS draft_posts,

                            (
                                SELECT COUNT(*)
                                FROM post_schedules
                                WHERE status = 'scheduled'
                            ) AS scheduled_posts,

                            (
                                SELECT COUNT(*)
                                FROM post_publications
                                WHERE status = 'published'
                            ) AS published_posts
                    """)

                    stats = cur.fetchone()

            return {
                "status": "success",
                "stats": stats
            }, 200

        except Exception:
            app.logger.exception(
                "Unable to load Auto Poster statistics"
            )

            return {
                "status": "error",
                "message": "Unable to load statistics."
            }, 500

    # ==============================
    # Auto Poster - AI Content Generation
    # ==============================

    @app.route(
        "/api/auto-poster/generate",
        methods=["POST"]
    )
    def generate_auto_poster_content():

        data = request.get_json(silent=True) or {}

        topic = (data.get("topic") or "").strip()
        platforms = data.get("platforms", [])
        project_id = data.get("project_id")

        if not topic:
            return {
                "status": "error",
                "message": "Please enter a topic."
            }, 400

        if len(topic) > 1000:
            return {
                "status": "error",
                "message": "Topic must be 1000 characters or fewer."
            }, 400

        if not project_id:
            return {
                "status": "error",
                "message": "Please select a project."
            }, 400

        try:
            project_id = int(project_id)

            if project_id <= 0:
                raise ValueError

        except (ValueError, TypeError):
            return {
                "status": "error",
                "message": "Invalid project ID."
            }, 400

        if not isinstance(platforms, list):
            return {
                "status": "error",
                "message": "Platforms must be a list."
            }, 400

        allowed_platforms = {
            "wordpress",
            "facebook",
            "instagram",
            "linkedin",
            "pinterest",
            "x",
            "tiktok",
            "youtube",
            "threads"
        }

        if any(
            not isinstance(platform, str)
            or platform not in allowed_platforms
            for platform in platforms
        ):
            return {
                "status": "error",
                "message": "One or more platforms are invalid."
            }, 400

        try:
            with get_db() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT website_url
                        FROM projects
                        WHERE id = %s
                    """, (project_id,))

                    project = cur.fetchone()

            if not project:
                return {
                    "status": "error",
                    "message": "Selected project does not exist."
                }, 404

            result = generate_social_content(
                topic,
                platforms,
                project["website_url"]
            )

            if result.get("status") != "success":
                return result, 502

            return {
                "status": "success",
                "message": "AI content generated successfully.",
                "content": result["answer"]
            }, 200

        except Exception:
            app.logger.exception("Auto Poster AI generation failed")

            return {
                "status": "error",
                "message": "Unable to generate content. Please try again."
            }, 500

    return app
