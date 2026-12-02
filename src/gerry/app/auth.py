"""Access control.

Galleries are public by unguessable link; everything else is yours alone.

Two mechanisms, in order of preference:

1. **Cloudflare Access** (preferred). When the app sits behind Access,
   Cloudflare injects `Cf-Access-Authenticated-User-Email` on every
   authenticated request and refuses unauthenticated ones upstream. The app
   just trusts the header -- which is only safe because the origin is not
   reachable except through Cloudflare.

2. **A shared password** (fallback). Useful before DNS is moved to
   Cloudflare, and on *.fly.dev where Access cannot be applied. Set
   ADMIN_PASSWORD; the app sets a signed cookie after a login form.

If neither is configured the app runs OPEN and logs a warning on every
start. That is acceptable for a demo with your own photos and not
acceptable once a client's images are in it.
"""

from __future__ import annotations

import hmac
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from itsdangerous import BadSignature, URLSafeSerializer

logger = logging.getLogger(__name__)

CF_HEADER = "Cf-Access-Authenticated-User-Email"
COOKIE = "gerry_session"

# Paths reachable without authentication. Galleries are deliberately public:
# the slug is the access control, so clients need no account.
PUBLIC_PREFIXES = ("/g/", "/healthz", "/login", "/static/")


def is_public(path: str) -> bool:
    """Whether a path bypasses authentication. Pure."""
    return any(path == p.rstrip("/") or path.startswith(p) for p in PUBLIC_PREFIXES)


def cloudflare_user(headers: dict[str, str] | Any) -> str | None:
    """Email of the Cloudflare Access-authenticated user, if present. Pure."""
    for key in (CF_HEADER, CF_HEADER.lower()):
        value = headers.get(key)
        if value:
            return str(value)
    return None


def check_password(supplied: str, expected: str) -> bool:
    """Constant-time comparison, so timing doesn't leak the password. Pure."""
    if not expected:
        return False
    return hmac.compare_digest(supplied.encode(), expected.encode())


def make_serializer(secret: str) -> URLSafeSerializer:
    return URLSafeSerializer(secret, salt="gerry-session")


def issue_cookie(response: Response, secret: str) -> None:
    response.set_cookie(
        COOKIE,
        make_serializer(secret).dumps({"ok": True}),
        httponly=True,
        samesite="lax",
        secure=True,
        max_age=60 * 60 * 24 * 30,
    )


def cookie_valid(raw: str | None, secret: str) -> bool:
    if not raw:
        return False
    try:
        data = make_serializer(secret).loads(raw)
    except BadSignature:
        return False
    return bool(isinstance(data, dict) and data.get("ok"))


LOGIN_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<title>Gerry</title><style>
 body{font-family:-apple-system,system-ui,sans-serif;background:#fafafa;color:#18181b;
      display:grid;place-items:center;height:100vh;margin:0}
 form{border:1px solid #e4e4e7;background:#fff;border-radius:8px;padding:2rem;
      box-shadow:0 1px 3px rgba(0,0,0,.06);min-width:18rem}
 h1{font-size:1.1rem;margin:0 0 1rem}
 input{width:100%%;padding:.5rem;border:1px solid #d4d4d8;border-radius:5px;
       font-size:.95rem;margin-bottom:.8rem}
 button{width:100%%;padding:.5rem;border:0;border-radius:5px;background:#18181b;
        color:#fff;font-size:.95rem;cursor:pointer}
 .err{color:#dc2626;font-size:.85rem;margin-bottom:.6rem}
</style></head><body>
<form method="post" action="/login">
  <h1>Gerry</h1>
  %(error)s
  <input type="password" name="password" placeholder="Password" autofocus required>
  <button type="submit">Sign in</button>
</form></body></html>"""


def build_auth_middleware(
    admin_password: str, secret_key: str
) -> Callable[[Request, Callable[[Request], Awaitable[Response]]], Awaitable[Response]]:
    """Middleware enforcing the policy described in this module's docstring."""

    configured = bool(admin_password)
    if not configured:
        logger.warning(
            "ADMIN_PASSWORD is not set and Cloudflare Access may not be in front: "
            "admin routes are OPEN. Do not put client work here until this is fixed."
        )

    async def middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if is_public(request.url.path):
            return await call_next(request)

        if cloudflare_user(request.headers) is not None:
            return await call_next(request)

        if not configured:
            return await call_next(request)

        if cookie_valid(request.cookies.get(COOKIE), secret_key):
            return await call_next(request)

        if request.method == "GET":
            return HTMLResponse(LOGIN_PAGE % {"error": ""}, status_code=401)
        return RedirectResponse("/login", status_code=303)

    return middleware
