
from functools import wraps

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    session,
    flash,
    jsonify
)

from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)


auth = Blueprint("auth", __name__)


# =====================================
# LOGIN REQUIRED DECORATOR
# =====================================

def login_required(view):

    @wraps(view)
    def wrapped_view(*args, **kwargs):

        if not session.get("user_id"):

            if request.path.startswith("/api/"):
                return jsonify({
                    "success": False,
                    "error": "Authentication required."
                }), 401

            return redirect(url_for("auth.login"))

        return view(*args, **kwargs)

    return wrapped_view


# =====================================
# AUTHENTICATION ROUTES
# =====================================

def init_auth(app, get_db):

    # =================================
    # SIGNUP
    # =================================

    @auth.route("/signup", methods=["GET", "POST"])
    def signup():

        if request.method == "POST":

            full_name = (
                request.form.get("full_name") or ""
            ).strip()

            email = (
                request.form.get("email") or ""
            ).strip().lower()

            password = request.form.get("password") or ""

            if not full_name or not email or not password:
                flash("All fields are required.", "error")
                return render_template("signup.html")

            if len(full_name) > 150:
                flash("Name is too long.", "error")
                return render_template("signup.html")

            if len(email) > 255 or "@" not in email:
                flash("Please enter a valid email address.", "error")
                return render_template("signup.html")

            if len(password) < 8:
                flash(
                    "Password must contain at least 8 characters.",
                    "error"
                )
                return render_template("signup.html")

            if len(password) > 128:
                flash("Password is too long.", "error")
                return render_template("signup.html")

            password_hash = generate_password_hash(password)

            try:

                with get_db() as conn:
                    with conn.cursor() as cur:

                        cur.execute("""
                            INSERT INTO users (
                                full_name,
                                email,
                                password_hash
                            )
                            VALUES (%s, %s, %s)
                            RETURNING id, full_name, email
                        """, (
                            full_name,
                            email,
                            password_hash
                        ))

                        user = cur.fetchone()

                session.clear()

                session["user_id"] = user["id"]
                session["user_name"] = user["full_name"]

                flash(
                    "Account created successfully.",
                    "success"
                )

                return redirect(url_for("dashboard"))

            except Exception as error:

                if "unique" in str(error).lower():

                    flash(
                        "An account with this email already exists.",
                        "error"
                    )

                else:

                    app.logger.exception("Signup failed")

                    flash(
                        "Unable to create account. Please try again.",
                        "error"
                    )

                return render_template("signup.html")

        return render_template("signup.html")

    # =================================
    # LOGIN
    # =================================

    @auth.route("/login", methods=["GET", "POST"])
    def login():

        if request.method == "POST":

            email = (
                request.form.get("email") or ""
            ).strip().lower()

            password = request.form.get("password") or ""

            if not email or not password:

                flash(
                    "Email and password are required.",
                    "error"
                )

                return render_template("login.html")

            try:

                with get_db() as conn:
                    with conn.cursor() as cur:

                        cur.execute("""
                            SELECT
                                id,
                                full_name,
                                email,
                                password_hash,
                                is_active
                            FROM users
                            WHERE LOWER(email) = %s
                            LIMIT 1
                        """, (email,))

                        user = cur.fetchone()

                if (
                    not user
                    or not user["is_active"]
                    or not check_password_hash(
                        user["password_hash"],
                        password
                    )
                ):

                    flash(
                        "Invalid email or password.",
                        "error"
                    )

                    return render_template("login.html")

                session.clear()

                session["user_id"] = user["id"]
                session["user_name"] = user["full_name"]

                return redirect(url_for("dashboard"))

            except Exception:

                app.logger.exception("Login failed")

                flash(
                    "Unable to log in. Please try again.",
                    "error"
                )

                return render_template("login.html")

        return render_template("login.html")

    # =================================
    # LOGOUT
    # =================================

    @auth.route("/logout")
    def logout():

        session.clear()

        flash(
            "You have been logged out.",
            "success"
        )

        return redirect(url_for("auth.login"))

    # Register authentication blueprint

    app.register_blueprint(auth)
