import contextlib
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from app.auth_context import set_bearer_token
from app.tools import mcp


class BearerAuthMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers") or [])
        auth_val = headers.get(b"authorization", b"").decode("latin-1")
        if not auth_val.lower().startswith("bearer "):
            resp = JSONResponse({"error": "Missing Bearer token"}, status_code=401)
            await resp(scope, receive, send)
            return

        token = auth_val.split(" ", 1)[1].strip()
        ctx_token = set_bearer_token(token)
        try:
            await self.app(scope, receive, send)
        finally:
            set_bearer_token(None)
            _ = ctx_token


async def health(_request):
    return JSONResponse({"status": "ok", "endpoint": "/mcp"})


@contextlib.asynccontextmanager
async def lifespan(_app):
    async with mcp.session_manager.run():
        yield


mcp_http_app = mcp.streamable_http_app()
mcp_http_app.router.routes = [
    r for r in mcp_http_app.router.routes if getattr(r, "path", None) != "/mcp"
]

app = Starlette(
    routes=[
        Route("/health", health),
        Mount("/", app=mcp_http_app),
    ],
    lifespan=lifespan,
)
app.add_middleware(BearerAuthMiddleware)
