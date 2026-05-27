from flask import Blueprint, request, jsonify, session, redirect, url_for, current_app
from flask_jwt_extended import (
    create_access_token, create_refresh_token,
    jwt_required, get_jwt_identity, get_jwt
)
from datetime import datetime, timezone
import requests as http_requests

from app import db, limiter
from app.models import Employee, TokenBlocklist, RoleEnum

auth_bp = Blueprint("auth", __name__)


def _make_tokens(employee: Employee):
    additional_claims = {"role": employee.role, "email": employee.email}
    access_token  = create_access_token(identity=str(employee.id), additional_claims=additional_claims)
    refresh_token = create_refresh_token(identity=str(employee.id), additional_claims=additional_claims)
    return access_token, refresh_token


# ── Register ───────────────────────────────────────────────────────────────────
@auth_bp.post("/register")
@limiter.limit("10 per hour")
def register():
    """
    Register a new employee account.
    ---
    tags: [Auth]
    security: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [first_name, last_name, email, password, employee_code]
          properties:
            first_name:   {type: string}
            last_name:    {type: string}
            email:        {type: string, format: email}
            password:     {type: string, minLength: 8}
            employee_code:{type: string}
            phone:        {type: string}
            role:         {type: string, enum: [employee, manager, hr, admin, super_admin]}
    responses:
      201:
        description: Employee registered successfully
      400:
        description: Validation error
      409:
        description: Email already exists
    """
    data = request.get_json() or {}
    required = ["first_name", "last_name", "email", "password", "employee_code"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    if Employee.query.filter_by(email=data["email"]).first():
        return jsonify({"error": "Email already registered"}), 409

    if Employee.query.filter_by(employee_code=data["employee_code"]).first():
        return jsonify({"error": "Employee code already exists"}), 409

    role = data.get("role", RoleEnum.EMPLOYEE)
    if role not in RoleEnum.ALL:
        return jsonify({"error": f"Invalid role. Choose from: {RoleEnum.ALL}"}), 400

    emp = Employee(
        first_name    = data["first_name"],
        last_name     = data["last_name"],
        email         = data["email"],
        employee_code = data["employee_code"],
        phone         = data.get("phone"),
        role          = role,
    )
    emp.set_password(data["password"])
    db.session.add(emp)
    db.session.commit()

    access_token, refresh_token = _make_tokens(emp)
    return jsonify({
        "message": "Registered successfully",
        "employee": emp.to_dict(),
        "access_token": access_token,
        "refresh_token": refresh_token,
    }), 201


# ── Login ──────────────────────────────────────────────────────────────────────
@auth_bp.post("/login")
@limiter.limit("20 per hour")
def login():
    """
    Login with email and password.
    ---
    tags: [Auth]
    security: []
    parameters:
      - in: body
        name: body
        required: true
        schema:
          required: [email, password]
          properties:
            email:    {type: string}
            password: {type: string}
    responses:
      200:
        description: Login successful, returns JWT tokens
      401:
        description: Invalid credentials
    """
    data = request.get_json() or {}
    emp = Employee.query.filter_by(email=data.get("email"), is_active=True).first()

    if not emp or not emp.check_password(data.get("password", "")):
        return jsonify({"error": "Invalid email or password"}), 401

    # Store in server-side session too
    session["user_id"] = emp.id
    session["role"]    = emp.role

    access_token, refresh_token = _make_tokens(emp)
    return jsonify({
        "message": "Login successful",
        "employee": emp.to_dict(),
        "access_token": access_token,
        "refresh_token": refresh_token,
    }), 200


# ── Refresh ────────────────────────────────────────────────────────────────────
@auth_bp.post("/refresh")
@jwt_required(refresh=True)
def refresh():
    """
    Get a new access token using refresh token.
    ---
    tags: [Auth]
    responses:
      200:
        description: New access token
      401:
        description: Invalid or expired refresh token
    """
    identity = get_jwt_identity()
    emp = Employee.query.get(int(identity))
    if not emp or not emp.is_active:
        return jsonify({"error": "Employee not found or inactive"}), 401

    additional_claims = {"role": emp.role, "email": emp.email}
    new_token = create_access_token(identity=identity, additional_claims=additional_claims)
    return jsonify({"access_token": new_token}), 200


# ── Logout ─────────────────────────────────────────────────────────────────────
@auth_bp.post("/logout")
@jwt_required()
def logout():
    """
    Logout — revoke the current JWT access token.
    ---
    tags: [Auth]
    responses:
      200:
        description: Logged out successfully
    """
    jwt_data = get_jwt()
    jti      = jwt_data["jti"]
    exp      = datetime.fromtimestamp(jwt_data["exp"], tz=timezone.utc)

    blocked = TokenBlocklist(jti=jti, token_type="access", expires_at=exp)
    db.session.add(blocked)
    db.session.commit()

    session.clear()
    return jsonify({"message": "Logged out successfully"}), 200


# ── Me ─────────────────────────────────────────────────────────────────────────
@auth_bp.get("/me")
@jwt_required()
def me():
    """
    Get currently authenticated employee's profile.
    ---
    tags: [Auth]
    responses:
      200:
        description: Current employee profile
    """
    emp = Employee.query.get(int(get_jwt_identity()))
    if not emp:
        return jsonify({"error": "Employee not found"}), 404
    return jsonify(emp.to_dict(include_sensitive=True)), 200


# ── OAuth — Google ─────────────────────────────────────────────────────────────
@auth_bp.get("/oauth/google")
def oauth_google_redirect():
    """
    Redirect to Google OAuth consent screen.
    ---
    tags: [Auth]
    security: []
    responses:
      302:
        description: Redirect to Google
    """
    client_id    = current_app.config.get("GOOGLE_CLIENT_ID")
    redirect_uri = current_app.config.get("GOOGLE_REDIRECT_URI")
    scope        = "openid email profile"
    google_auth_url = (
        f"https://accounts.google.com/o/oauth2/v2/auth"
        f"?client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&response_type=code"
        f"&scope={scope}"
    )
    return redirect(google_auth_url)


@auth_bp.get("/oauth/google/callback")
def oauth_google_callback():
    """
    Handle Google OAuth callback, create or login employee.
    ---
    tags: [Auth]
    security: []
    parameters:
      - in: query
        name: code
        type: string
        required: true
    responses:
      200:
        description: OAuth login successful
      400:
        description: OAuth error
    """
    code = request.args.get("code")
    if not code:
        return jsonify({"error": "Missing authorization code"}), 400

    # Exchange code for tokens
    token_resp = http_requests.post("https://oauth2.googleapis.com/token", data={
        "code":          code,
        "client_id":     current_app.config.get("GOOGLE_CLIENT_ID"),
        "client_secret": current_app.config.get("GOOGLE_CLIENT_SECRET"),
        "redirect_uri":  current_app.config.get("GOOGLE_REDIRECT_URI"),
        "grant_type":    "authorization_code",
    })

    if not token_resp.ok:
        return jsonify({"error": "Failed to exchange token with Google"}), 400

    google_token = token_resp.json().get("access_token")

    # Get user info
    userinfo = http_requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {google_token}"}
    ).json()

    google_id = userinfo.get("id")
    email     = userinfo.get("email")
    name      = userinfo.get("name", "").split(" ", 1)

    # Find or create employee
    emp = Employee.query.filter_by(oauth_provider="google", oauth_id=google_id).first()
    if not emp:
        emp = Employee.query.filter_by(email=email).first()

    if not emp:
        import uuid
        emp = Employee(
            first_name    = name[0] if name else "Google",
            last_name     = name[1] if len(name) > 1 else "User",
            email         = email,
            employee_code = f"GOOGLE-{uuid.uuid4().hex[:6].upper()}",
            oauth_provider= "google",
            oauth_id      = google_id,
            avatar_url    = userinfo.get("picture"),
            role          = RoleEnum.EMPLOYEE,
        )
        db.session.add(emp)
    else:
        emp.oauth_provider = "google"
        emp.oauth_id       = google_id
        emp.avatar_url     = userinfo.get("picture")

    db.session.commit()

    access_token, refresh_token = _make_tokens(emp)
    return jsonify({
        "message": "OAuth login successful",
        "employee": emp.to_dict(),
        "access_token": access_token,
        "refresh_token": refresh_token,
    }), 200
