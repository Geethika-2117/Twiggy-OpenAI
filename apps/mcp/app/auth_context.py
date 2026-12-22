from contextvars import ContextVar

_current_bearer_token: ContextVar[str | None] = ContextVar("current_bearer_token", default=None)


def set_bearer_token(token: str | None):
    return _current_bearer_token.set(token)


def get_bearer_token() -> str:
    token = _current_bearer_token.get()
    if not token:
        raise ValueError("Missing Authorization Bearer token for MCP request")
    return token
