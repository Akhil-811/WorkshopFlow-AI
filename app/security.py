import hashlib, hmac, secrets
from fastapi import Request, HTTPException
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from app.config import settings

serializer = URLSafeTimedSerializer(settings.secret_key or "development-only-secret-change-me")

def hash_password(password: str) -> str:
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 310_000)
    return f"pbkdf2_sha256$310000${salt.hex()}${digest.hex()}"

def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, rounds, salt_hex, digest_hex = encoded.split("$")
        if scheme != "pbkdf2_sha256": return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
        return hmac.compare_digest(digest.hex(), digest_hex)
    except (ValueError, TypeError):
        return False

def sign_session(user_id: int, username: str, role: str) -> str:
    return serializer.dumps({"uid": user_id, "username": username, "role": role})

def current_user(request: Request):
    token = request.cookies.get("workshop_session")
    if not token: return None
    try:
        data = serializer.loads(token, max_age=settings.session_max_age)
        return data
    except (BadSignature, SignatureExpired):
        return None

def require_user(request: Request):
    user = current_user(request)
    if not user: raise HTTPException(status_code=401, detail="Please sign in")
    return user

def require_staff(request: Request):
    user = require_user(request)
    if user.get("role") not in {"admin", "staff"}: raise HTTPException(status_code=403, detail="Insufficient permissions")
    return user

def require_admin(request: Request):
    user = require_user(request)
    if user.get("role") != "admin": raise HTTPException(status_code=403, detail="Administrator access required")
    return user

def csrf_token(request: Request):
    token = request.cookies.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
    return token

def verify_csrf(request: Request, submitted: str):
    cookie = request.cookies.get("csrf_token", "")
    if not cookie or not submitted or not hmac.compare_digest(cookie, submitted):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")
