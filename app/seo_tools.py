
from flask import render_template, request, jsonify, session
from app.auth import login_required
from app.ai_assistant import optimize_content


def init_seo_tools(app, get_db):

    # ==========================================
    # CONTENT OPTIMIZER PAGE
    # ==========================================

    @app.route("/content-optimizer")
    @login_required
    def content_optimizer_page():
        return render_template("content_optimizer.html")

    # ==========================================
    # CONTENT OPTIMIZER API
    # ==========================================

    @app.route("/api/content-optimizer", methods=["POST"])
    @login_required
    def content_optimizer_api():

        data = request.get_json(silent=True) or {}

        content = data.get("content", "")
        target_keyword = data.get("target_keyword", "")
        website_url = data.get("website_url", "")

        if not isinstance(content, str):
            return jsonify({
                "status": "error",
                "message": "Content must be text."
            }), 400

        if not isinstance(target_keyword, str):
            return jsonify({
                "status": "error",
                "message": "Target keyword must be text."
            }), 400

        if not isinstance(website_url, str):
            return jsonify({
                "status": "error",
                "message": "Website URL must be text."
            }), 400

        if len(website_url) > 2048:
            return jsonify({
                "status": "error",
                "message": "Website URL is too long."
            }), 400

        result = optimize_content(
            content,
            target_keyword,
            website_url
        )

        status_code = 200 if result.get("status") == "success" else 400

        return jsonify(result), status_code

    # ==========================================
    # SEO REPORTS PAGE
    # ==========================================

    @app.route("/seo-reports")
    @login_required
    def seo_reports_page():
        return render_template("seo_reports.html")

    # ==========================================
    # SEO REPORTS API
    # ==========================================

    @app.route("/api/seo-reports", methods=["GET"])
    @login_required
    def get_seo_reports():

        user_id = session.get("user_id")

        try:
            with get_db() as conn:
                reports = conn.execute(
                    """
                    SELECT
                        sr.id,
                        sr.project_id,
                        sr.report_data,
                        sr.created_at,
                        p.name AS project_name
                    FROM seo_reports sr
                    LEFT JOIN projects p
                        ON p.id = sr.project_id
                        AND p.user_id = sr.user_id
                    WHERE sr.user_id = %s
                    ORDER BY sr.created_at DESC
                    LIMIT 100
                    """,
                    (user_id,)
                ).fetchall()

            results = []

            for report in reports:
                report_data = report["report_data"] or {}

                results.append({
                    "id": report["id"],
                    "project_id": report["project_id"],
                    "project_name": report["project_name"],
                    "url": report_data.get("url", ""),
                    "title": report_data.get("title", "SEO Audit"),
                    "score": report_data.get("score"),
                    "created_at": (
                        report["created_at"].isoformat()
                        if report["created_at"] else None
                    ),
                    "report_data": report_data
                })

            return jsonify({
                "status": "success",
                "reports": results
            })

        except Exception:
            app.logger.exception("Could not retrieve SEO reports")

            return jsonify({
                "status": "error",
                "message": "Could not retrieve SEO reports."
            }), 500


# ==========================================
# SAVE SEO AUDIT REPORT
# ==========================================

def save_seo_report(get_db, user_id, result, project_id=None):

    try:
        with get_db() as conn:

            owned_project_id = None

            if project_id is not None:
                project = conn.execute(
                    """
                    SELECT id
                    FROM projects
                    WHERE id = %s AND user_id = %s
                    """,
                    (project_id, user_id)
                ).fetchone()

                if project:
                    owned_project_id = project["id"]

            if owned_project_id is None:
                project = conn.execute(
                    """
                    SELECT id
                    FROM projects
                    WHERE user_id = %s AND website_url = %s
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (user_id, result.get("url", ""))
                ).fetchone()

                if project:
                    owned_project_id = project["id"]

            conn.execute(
                """
                INSERT INTO seo_reports
                    (user_id, project_id, report_data)
                VALUES (%s, %s, %s)
                """,
                (user_id, owned_project_id, result)
            )

        return True

    except Exception:
        app_logger = getattr(get_db, "logger", None)
        if app_logger:
            app_logger.exception("Could not save SEO report")
        return False
