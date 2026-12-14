"""Web session storage and same-origin request checks."""

from hashlib import sha256
from secrets import token_urlsafe

from fastapi import HTTPException, Request, Response

from app.repositories.database import get_database_manager


SESSION_COOKIE = "__Host-adrag_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def require_browser_request(request: Request) -> None:
    if request.headers.get("sec-fetch-site") != "same-origin" or (
        request.method not in SAFE_METHODS and request.headers.get("x-adrag-request") != "1"
    ):
        raise HTTPException(status_code=403, detail="Same-origin web session request required.")


def _cookie_digest(request: Request) -> str | None:
    cookie = request.cookies.get(SESSION_COOKIE)
    if not cookie or len(cookie) != 43:
        return None
    return sha256(cookie.encode()).hexdigest()


def set_browser_session(
    request: Request, response: Response, user_id: str, token: str, expires_at: int
) -> None:
    session_id = token_urlsafe(32)
    current_digest = _cookie_digest(request)
    get_database_manager().execute_update(
        """
        WITH expired_or_replaced AS (
            DELETE FROM tb_web_sessions WHERE expires_at <= now() OR session_digest = %s
        )
        INSERT INTO tb_web_sessions (session_digest, user_id, access_token, expires_at)
        VALUES (%s, %s, %s, to_timestamp(%s))
        """,
        (current_digest, sha256(session_id.encode()).hexdigest(), user_id, token, expires_at),
    )
    response.set_cookie(SESSION_COOKIE, session_id, path="/", secure=True, httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "no-store"


def get_browser_token(request: Request) -> str | None:
    digest = _cookie_digest(request)
    if not digest:
        return None
    require_browser_request(request)
    rows = get_database_manager().execute_query(
        "SELECT access_token FROM tb_web_sessions WHERE session_digest = %s AND expires_at > now()",
        (digest,),
    )
    return rows[0]["access_token"] if rows else None


def clear_browser_session(request: Request, response: Response) -> str | None:
    require_browser_request(request)
    digest = _cookie_digest(request)
    rows = []
    if digest:
        rows = get_database_manager().execute_query(
            "DELETE FROM tb_web_sessions WHERE session_digest = %s RETURNING user_id",
            (digest,),
        )
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    return rows[0]["user_id"] if rows else None
