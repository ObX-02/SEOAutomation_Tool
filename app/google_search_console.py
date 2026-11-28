
import os
import secrets

from flask import (
    Blueprint,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from cryptography.fernet import Fernet
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google.auth.transport.requests import Request


SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly"
]


def init_google_search_console(app, get_db):

    bp = Blueprint("google_search_console", __name__)

    # -----------------------------------------
    # Configuration
    # -----------------------------------------

    def authenticated():
        return bool(session.get("user_id"))

    def get_cipher():
        key = os.getenv("WORDPRESS_ENCRYPTION_KEY")

        if not key:
            raise RuntimeError(
                "WORDPRESS_ENCRYPTION_KEY is not configured."
            )

        return Fernet(key.encode())

    def get_redirect_uri():
        uri = os.getenv("GOOGLE_REDIRECT_URI")

        if not uri:
            raise RuntimeError(
                "GOOGLE_REDIRECT_URI is missing."
            )

        return uri

    def get_client_config():

        client_id = os.getenv("GOOGLE_CLIENT_ID")
        client_secret = os.getenv("GOOGLE_CLIENT_SECRET")

        if not client_id or not client_secret:
            raise RuntimeError(
                "Google OAuth credentials are missing."
            )

        return {
            "web": {
                "client_id": client_id,
                "client_secret": client_secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [get_redirect_uri()],
            }
        }

    def create_flow(state=None):

        redirect_uri = get_redirect_uri()

        # Allow HTTP only for local development.
        if (
            os.getenv("FLASK_ENV", "").lower() == "development"
            and redirect_uri.startswith("http://127.0.0.1:")
        ):
            os.environ.setdefault(
                "OAUTHLIB_INSECURE_TRANSPORT",
                "1"
            )

        flow = Flow.from_client_config(
            get_client_config(),
            scopes=SCOPES,
            state=state
        )

        flow.redirect_uri = redirect_uri

        return flow

    def get_project(conn, project_id):

        return conn.execute(
            """
            SELECT id, name, user_id
            FROM projects
            WHERE id = %s
              AND user_id = %s
            """,
            (
                project_id,
                session.get("user_id")
            )
        ).fetchone()

    # -----------------------------------------
    # Main Page
    # -----------------------------------------

    @bp.route("/google-search-console")
    def page():

        if not authenticated():
            return redirect(url_for("auth.login"))

        return render_template(
            "google_search_console.html"
        )

    # -----------------------------------------
    # Start Google OAuth
    # -----------------------------------------

    @bp.route(
        "/google-search-console/connect",
        methods=["POST"]
    )
    def connect():

        if not authenticated():
            return jsonify({
                "error": "Please log in first."
            }), 401

        data = request.get_json(silent=True) or {}

        try:

            project_id = int(data.get("project_id"))

            with get_db() as conn:

                project = get_project(
                    conn,
                    project_id
                )

                if not project:
                    return jsonify({
                        "error": "Project not found or access denied."
                    }), 404

            state = secrets.token_urlsafe(32)

            session["gsc_oauth_state"] = state
            session["gsc_project_id"] = project_id

            flow = create_flow(state=state)

            
            authorization_url, returned_state = (
                flow.authorization_url(
                    access_type="offline",
                    include_granted_scopes="true",
                    prompt="consent"
                )
            )

            session["gsc_code_verifier"] = flow.code_verifier


            return jsonify({
                "authorization_url": authorization_url
            }), 200

        except (TypeError, ValueError) as error:

            return jsonify({
                "error": str(error)
            }), 400

        except Exception:

            app.logger.exception(
                "Could not start Google authorization."
            )

            return jsonify({
                "error": "Could not start Google authorization."
            }), 500

    # -----------------------------------------
    # Google OAuth Callback
    # -----------------------------------------

    @bp.route(
        "/google-search-console/callback"
    )
    def callback():

        if not authenticated():
            return redirect(url_for("auth.login"))

        if request.args.get("error"):
            session.pop("gsc_oauth_state", None)
            session.pop("gsc_project_id", None)

            return redirect(
                "/google-search-console?error=authorization_denied"
            )

        saved_state = session.pop(
            "gsc_oauth_state",
            None
        )

        project_id = session.pop(
            "gsc_project_id",
            None
        )

        saved_code_verifier = session.pop(
            "gsc_code_verifier",
            None
        )


        returned_state = request.args.get("state")

        if (
            not saved_state
            or not returned_state
            or not secrets.compare_digest(
                saved_state,
                returned_state
            )
            or not project_id
        ):

            return redirect(
                "/google-search-console?error=invalid_state"
            )

        try:

            with get_db() as conn:

                project = get_project(
                    conn,
                    int(project_id)
                )

                if not project:
                    return redirect(
                        "/google-search-console?error=project_access_denied"
                    )

                
                    
                flow = create_flow(state=saved_state)

                if not saved_code_verifier:
                    return redirect(
                        "/google-search-console?error=missing_code_verifier"
                    )

                flow.code_verifier = saved_code_verifier

                flow.fetch_token(
                    authorization_response=request.url
                )

                credentials = flow.credentials


                refresh_token = credentials.refresh_token

                if not refresh_token:

                    existing = conn.execute(
                        """
                        SELECT encrypted_refresh_token
                        FROM google_search_console_connections
                        WHERE project_id = %s
                        """,
                        (project_id,)
                    ).fetchone()

                    if existing:
                        encrypted_token = existing[
                            "encrypted_refresh_token"
                        ]
                    else:
                        return redirect(
                            "/google-search-console?error=missing_refresh_token"
                        )

                else:

                    encrypted_token = get_cipher().encrypt(
                        refresh_token.encode()
                    ).decode()

                scopes = " ".join(
                    credentials.scopes or SCOPES
                )

                conn.execute(
                    """
                    INSERT INTO google_search_console_connections (
                        project_id,
                        encrypted_refresh_token,
                        scopes,
                        connection_status,
                        last_error,
                        updated_at
                    )
                    VALUES (%s, %s, %s, 'connected', NULL, CURRENT_TIMESTAMP)
                    ON CONFLICT (project_id)
                    DO UPDATE SET
                        encrypted_refresh_token = EXCLUDED.encrypted_refresh_token,
                        scopes = EXCLUDED.scopes,
                        connection_status = 'connected',
                        last_error = NULL,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (
                        project_id,
                        encrypted_token,
                        scopes
                    )
                )

            return redirect(
                "/google-search-console?connected=1"
            )

        except Exception:

            app.logger.exception(
                "Google OAuth callback failed."
            )

            return redirect(
                "/google-search-console?error=callback_failed"
            )

    # -----------------------------------------
    # List Connections
    # -----------------------------------------

    @bp.route(
        "/api/google-search-console/connections"
    )
    def list_connections():

        if not authenticated():
            return jsonify({
                "error": "Please log in first."
            }), 401

        try:

            with get_db() as conn:

                rows = conn.execute(
                    """
                    SELECT
                        g.id,
                        g.project_id,
                        g.connection_status,
                        g.last_error,
                        g.created_at,
                        p.name AS project_name
                    FROM google_search_console_connections g
                    JOIN projects p ON p.id = g.project_id
                    WHERE p.user_id = %s
                    ORDER BY g.created_at DESC
                    """,
                    (session.get("user_id"),)
                ).fetchall()

            return jsonify({
                "connections": rows
            }), 200

        except Exception:

            app.logger.exception(
                "Could not load Google connections."
            )

            return jsonify({
                "error": "Could not load Google connections."
            }), 500

    # -----------------------------------------
    # Search Console Properties
    # -----------------------------------------

    @bp.route(
        "/api/google-search-console/<int:connection_id>/properties"
    )
    def properties(connection_id):

        if not authenticated():
            return jsonify({
                "error": "Please log in first."
            }), 401

        try:

            with get_db() as conn:

                connection = conn.execute(
                    """
                    SELECT
                        g.*,
                        p.user_id
                    FROM google_search_console_connections g
                    JOIN projects p ON p.id = g.project_id
                    WHERE g.id = %s
                      AND p.user_id = %s
                    """,
                    (
                        connection_id,
                        session.get("user_id")
                    )
                ).fetchone()

                if not connection:
                    return jsonify({
                        "error": "Connection not found or access denied."
                    }), 404

                refresh_token = get_cipher().decrypt(
                    connection[
                        "encrypted_refresh_token"
                    ].encode()
                ).decode()

                credentials = Credentials(
                    token=None,
                    refresh_token=refresh_token,
                    token_uri="https://oauth2.googleapis.com/token",
                    client_id=os.getenv("GOOGLE_CLIENT_ID"),
                    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
                    scopes=SCOPES
                )

                credentials.refresh(Request())

                service = build(
                    "searchconsole",
                    "v1",
                    credentials=credentials,
                    cache_discovery=False
                )

                result = service.sites().list().execute()

                sites = result.get("siteEntry", [])

                return jsonify({
                    "properties": sites
                }), 200

        except Exception:

            app.logger.exception(
                "Could not retrieve Search Console properties."
            )

            return jsonify({
                "error": "Could not retrieve Search Console properties. Check the Google connection."
            }), 500

    # -----------------------------------------
    # Disconnect Google
    # -----------------------------------------

    @bp.route(
        "/api/google-search-console/connections/<int:connection_id>",
        methods=["DELETE"]
    )
    def disconnect(connection_id):

        if not authenticated():
            return jsonify({
                "error": "Please log in first."
            }), 401

        try:

            with get_db() as conn:

                connection = conn.execute(
                    """
                    SELECT g.id
                    FROM google_search_console_connections g
                    JOIN projects p ON p.id = g.project_id
                    WHERE g.id = %s
                      AND p.user_id = %s
                    """,
                    (
                        connection_id,
                        session.get("user_id")
                    )
                ).fetchone()

                if not connection:
                    return jsonify({
                        "error": "Connection not found or access denied."
                    }), 404

                conn.execute(
                    """
                    DELETE FROM google_search_console_connections
                    WHERE id = %s
                    """,
                    (connection_id,)
                )

            return jsonify({
                "message": "Google Search Console disconnected."
            }), 200

        except Exception:

            app.logger.exception(
                "Could not disconnect Google Search Console."
            )

            return jsonify({
                "error": "Could not disconnect Google Search Console."
            }), 500

    app.register_blueprint(bp)
