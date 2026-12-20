"""Password hashing (PBKDF2) + JWT login tokens."""
import hashlib
import hmac
import os
import secrets
import time

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db

_bearer = HTTPBearer(auto_error=False)
_secret_cache = None


def _secret() -> str:
    global _secret_cache
    if _secret_cache:
        return _secret_cache
    s = os.getenv("NEURO_SECRET")
    if not s and os.getenv("NEURO_ENV") == "production":
        raise RuntimeError("NEURO_SECRET must be set when NEURO_ENV=production")
    if not s:
        path = os.path.join(os.path.dirname(db.DB_PATH) or ".", ".secret")
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(secrets.token_hex(32))
        with open(path) as f:
            s = f.read().strip()
    _secret_cache = s
    return s


def hash_pw(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"


def verify_pw(pw: str, stored: str) -> bool:
    try:
        salt, h = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), 200_000).hex()
        return hmac.compare_digest(calc, h)
    except Exception:
        return False


def make_token(uid: int) -> str:
    return jwt.encode({"sub": str(uid), "exp": int(time.time()) + 7 * 86400}, _secret(), algorithm="HS256")


def current_user(cred: HTTPAuthorizationCredentials = Depends(_bearer)):
    if cred is None:
        raise HTTPException(401, "Login required")
    try:
        uid = int(jwt.decode(cred.credentials, _secret(), algorithms=["HS256"])["sub"])
    except Exception:
        raise HTTPException(401, "Session expired, please login again")
    u = db.one("SELECT * FROM users WHERE id=?", (uid,))
    if not u:
        raise HTTPException(401, "Account not found")
    return u


def make_reset_token(user) -> str:
    """30-minute single-use token: it embeds a fragment of the current password hash, so it dies once used."""
    return jwt.encode({"sub": str(user["id"]), "typ": "reset", "pwh": user["pw_hash"][-12:],
                       "exp": int(time.time()) + 1800}, _secret(), algorithm="HS256")


def user_from_reset_token(token: str):
    try:
        d = jwt.decode(token, _secret(), algorithms=["HS256"])
        if d.get("typ") != "reset":
            return None
        u = db.one("SELECT * FROM users WHERE id=?", (int(d["sub"]),))
        return u if u and u["pw_hash"][-12:] == d.get("pwh") else None
    except Exception:
        return None


def make_verify_token(user) -> str:
    return jwt.encode({"sub": str(user["id"]), "typ": "verify", "em": user["email"], "exp": int(time.time()) + 3 * 86400},
                      _secret(), algorithm="HS256")


def user_from_verify_token(token: str):
    try:
        d = jwt.decode(token, _secret(), algorithms=["HS256"])
        if d.get("typ") != "verify":
            return None
        u = db.one("SELECT * FROM users WHERE id=?", (int(d["sub"]),))
        return u if u and u["email"] == d.get("em") else None
    except Exception:
        return None
