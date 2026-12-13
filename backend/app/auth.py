# backend/app/auth.py
import hmac
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from app.settings import settings

COOKIE_NAME = "auth"
PUBLIC_PATHS = {"/api/health", "/api/admin/login", "/api/webpush/vapid-public"}
# /api/ics/* is public (token in the address), checked by the route itself

class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not settings.auth_enabled:
            return await call_next(request)
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        if path in PUBLIC_PATHS or path.startswith("/api/ics/"):
            return await call_next(request)
        cookie = request.cookies.get(COOKIE_NAME, "")
        if not hmac.compare_digest(cookie, settings.auth_token):
            return JSONResponse({"error": {"code": "unauthorized", "message": "Invalid auth"}}, status_code=401)
        return await call_next(request)
