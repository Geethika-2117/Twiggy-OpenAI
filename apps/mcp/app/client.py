import httpx
from app.auth_context import get_bearer_token
from app.config import mcp_settings


class ApiError(Exception):
    def __init__(self, status_code: int, detail: object):
        super().__init__(f"Commerce API error {status_code}: {detail}")
        self.status_code = status_code
        self.detail = detail


async def api_request(method: str, path: str, *, params: dict | None = None, json: dict | None = None) -> dict | list:
    token = get_bearer_token()
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(base_url=mcp_settings.api_base_url, timeout=mcp_settings.request_timeout_seconds) as client:
        resp = await client.request(method, path, params=params, json=json, headers=headers)
    if resp.status_code >= 400:
        try:
            detail = resp.json()
        except Exception:
            detail = resp.text
        raise ApiError(resp.status_code, detail)
    return resp.json()
