"""What every /api route shares: connection, signed-in user, CSRF and the error shape."""
from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from pydantic import TypeAdapter

from app.db import Conn, connect

SESSION_COOKIE = "crm_session"


@dataclass(frozen=True)
class User:
    id: int
    name: str
    role: str


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.body = {"code": code, "message": message, **extra}


def not_found() -> ApiError:
    return ApiError(404, "not_found", "Not found.")


def response_json(value: Any) -> Any:
    """UTC times end in Z, the same spelling a successful response uses."""
    return TypeAdapter(Any).dump_python(value, mode="json")


class ApiRoute(APIRoute):
    """Turns errors into {code, message}, also the ones raised by dependencies."""

    def get_route_handler(self) -> Callable:
        handler = super().get_route_handler()

        async def wrapped(request: Request):
            try:
                return await handler(request)
            except ApiError as error:
                return JSONResponse(response_json(error.body), status_code=error.status)
            except RequestValidationError:
                # The default body echoes the input, which may hold a password.
                body = {"code": "invalid_request", "message": "Invalid request."}
                return JSONResponse(body, status_code=422)

        return wrapped


def get_conn() -> Iterator[Conn]:
    with connect() as conn:
        yield conn


def token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def csrf_token(session_token: str) -> str:
    """Derived from the HttpOnly cookie, so there is nothing else to store."""
    return hmac.new(session_token.encode(), b"csrf", hashlib.sha256).hexdigest()


DbConn = Annotated[Conn, Depends(get_conn)]


def current_user(request: Request, conn: DbConn) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    row = None
    if token:
        row = conn.execute(
            """SELECT u.id, u.name, u.role FROM sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = %s AND s.expires_at > now()""",
            (token_hash(token),),
        ).fetchone()
    if row is None:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    return User(**row)


CurrentUser = Annotated[User, Depends(current_user)]


def current_writer(request: Request, user: CurrentUser) -> User:
    expected = csrf_token(request.cookies[SESSION_COOKIE])
    given = request.headers.get("X-CSRF-Token", "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise ApiError(403, "bad_csrf", "Missing or wrong CSRF token.")
    return user


Writer = Annotated[User, Depends(current_writer)]
