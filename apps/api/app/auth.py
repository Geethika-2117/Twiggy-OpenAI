import hashlib
import secrets
from datetime import datetime, timezone
import psycopg
from fastapi import Header, HTTPException
from passlib.context import CryptContext
from app.config import settings

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")


def hash_password(password: str) -> str:
    return pwd_ctx.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return pwd_ctx.verify(password, hashed)


def hash_bearer_token(token: str) -> str:
    msg = f"{settings.mcp_bearer_pepper}:{token}".encode("utf-8")
    return hashlib.sha256(msg).hexdigest()


def issue_bearer_token(conn: psycopg.Connection, user_id: str, label: str = "mcp") -> str:
    raw = f"twg_{secrets.token_urlsafe(32)}"
    digest = hash_bearer_token(raw)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO api_tokens (user_id, token_hash, label) VALUES (%s, %s, %s)",
            (user_id, digest, label),
        )
    return raw


def get_current_user(authorization: str | None = Header(default=None)) -> dict:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    digest = hash_bearer_token(token)
    now = datetime.now(timezone.utc)

    with psycopg.connect(settings.database_url) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT u.id, u.email, u.city, u.address, u.diet, u.allergens, u.budget_inr
                FROM api_tokens t
                JOIN users u ON u.id = t.user_id
                WHERE t.token_hash = %s
                  AND t.revoked_at IS NULL
                  AND (t.expires_at IS NULL OR t.expires_at > %s)
                """,
                (digest, now),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return {
        "id": str(row[0]),
        "email": row[1],
        "city": row[2],
        "address": row[3],
        "diet": row[4],
        "allergens": row[5] or [],
        "budget_inr": row[6],
    }
