"""Argon2 passwords and revocable, expiring opaque bearer sessions."""
import hashlib
import secrets
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError

from db import open_database

password_hasher = PasswordHash.recommended()
DUMMY_HASH = password_hasher.hash(secrets.token_urlsafe(32))
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
SESSION_SECONDS = 1800

def hash_password(password):
    if not 12 <= len(password) <= 128:
        raise ValueError("Password must contain 12 to 128 characters.")
    return password_hasher.hash(password)

def verify_password(password, stored_hash):
    if not stored_hash:
        password_hasher.verify(password, DUMMY_HASH)
        return False
    try:
        return password_hasher.verify(password, stored_hash)
    except (ValueError, UnknownHashError):
        password_hasher.verify(password, DUMMY_HASH)
        return False

def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()

def public_user(user):
    return {key: user[key] for key in ("user_id", "university_id", "full_name", "role")}

def unauthorized():
    return HTTPException(401, "Invalid or expired login. Please sign in again.",
                         headers={"WWW-Authenticate": "Bearer"})

def initialize_auth(path):
    with open_database(path, write=True) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS auth_sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                created_at INTEGER NOT NULL,
                expires_at INTEGER NOT NULL CHECK(expires_at > created_at)
            )
        """)
        connection.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id)")
        connection.execute("CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry ON auth_sessions(expires_at)")

def set_account_password(path, university_id, password):
    encoded = hash_password(password)
    with open_database(path, write=True) as connection:
        connection.execute("BEGIN IMMEDIATE")
        user = connection.execute(
            "SELECT user_id, university_id, full_name, role, is_active FROM users WHERE university_id = ?",
            (university_id,),
        ).fetchone()
        if user is None or not user["is_active"]:
            raise ValueError("No active account exists with that university ID.")
        connection.execute("UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
                           (encoded, user["user_id"]))
        connection.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user["user_id"],))
    return public_user(user)

class LoginLimiter:
    """Per-process throttling for the single-server local prototype."""
    def __init__(self, limit=10, window=60):
        self.limit, self.window = limit, window
        self.attempts = {}
        self.lock = threading.Lock()

    def check(self, client):
        now = time.monotonic()
        with self.lock:
            for key in list(self.attempts):
                while self.attempts[key] and self.attempts[key][0] <= now - self.window:
                    self.attempts[key].popleft()
                if not self.attempts[key]:
                    del self.attempts[key]
            if client not in self.attempts and len(self.attempts) >= 1024:
                raise HTTPException(429, "Too many login attempts. Try again later.", headers={"Retry-After": "60"})
            attempts = self.attempts.setdefault(client, deque())
            if len(attempts) >= self.limit:
                raise HTTPException(429, "Too many login attempts. Try again in one minute.", headers={"Retry-After": "60"})
            attempts.append(now)

class AuthService:
    def __init__(self, path):
        self.path = path
        self.limiter = LoginLimiter()

    def login(self, university_id, password, client):
        self.limiter.check(client)
        with open_database(self.path) as connection:
            user = connection.execute(
                "SELECT user_id, university_id, full_name, role, is_active, password_hash FROM users WHERE university_id = ?",
                (university_id,),
            ).fetchone()
        valid = verify_password(password, user["password_hash"] if user else None)
        if not valid or not user or not user["is_active"]:
            raise HTTPException(401, "Incorrect university ID or password.", headers={"WWW-Authenticate": "Bearer"})
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with open_database(self.path, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute("SELECT is_active, password_hash FROM users WHERE user_id = ?", (user["user_id"],)).fetchone()
            if not current or not current["is_active"] or current["password_hash"] != user["password_hash"]:
                raise unauthorized()
            connection.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now,))
            connection.execute("INSERT INTO auth_sessions(token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                               (token_hash(token), user["user_id"], now, now + SESSION_SECONDS))
        return {"access_token": token, "token_type": "bearer", "expires_in": SESSION_SECONDS}

    def current_user(self, request: Request, token: str = Depends(oauth2)):
        if len(token) != 43:
            raise unauthorized()
        with open_database(self.path) as connection:
            user = connection.execute("""
                SELECT u.user_id, u.university_id, u.full_name, u.role, s.token_hash
                FROM auth_sessions s JOIN users u ON u.user_id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ? AND u.is_active = 1
            """, (token_hash(token), int(time.time()))).fetchone()
        if not user:
            raise unauthorized()
        with open_database(self.path) as c:
            required=c.execute('SELECT must_change_password FROM account_security WHERE user_id=?',(user['user_id'],)).fetchone()
        if required and required[0] and request.url.path not in ('/api/auth/me','/api/auth/security','/api/auth/change-password','/api/auth/logout'):
            raise HTTPException(403,'Change your password before accessing your account.')
        return dict(user)

    def logout(self, user):
        with open_database(self.path, write=True) as connection:
            connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (user["token_hash"],))

    def change_password(self, user, old_password, new_password, client):
        self.limiter.check(client)
        if old_password == new_password:
            raise HTTPException(400, 'Choose a different new password.')
        with open_database(self.path) as connection:
            current = connection.execute("SELECT password_hash FROM users WHERE user_id = ?", (user["user_id"],)).fetchone()
        if not current or not verify_password(old_password, current["password_hash"]):
            raise HTTPException(400, "Current password is incorrect.")
        encoded = hash_password(new_password)
        with open_database(self.path, write=True) as connection:
            connection.execute("BEGIN IMMEDIATE")
            result = connection.execute("""
                UPDATE users SET password_hash = ?, updated_at = CURRENT_TIMESTAMP
                WHERE user_id = ? AND password_hash = ? AND is_active = 1
            """, (encoded, user["user_id"], current["password_hash"]))
            if result.rowcount != 1:
                raise unauthorized()
            connection.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user["user_id"],))
            connection.execute("DELETE FROM account_security WHERE user_id=?", (user["user_id"],))
