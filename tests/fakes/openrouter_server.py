"""A small fake of OpenRouter's key endpoints (TDD 24): GET /key, POST /keys and
DELETE /keys/{hash}. Model calls are not faked; tests use AGENT_MODEL=stub.

In tests, pass `httpx.ASGITransport(app=fake.app)` as the openrouter transport.
For local demos run it on loopback and set OPENROUTER_API_URL:

    uv run python -m tests.fakes.openrouter_server --port 8106

Every key here is invented and accepted only by this fake. Keys are built at
runtime so no credential-shaped string is committed.
"""

import argparse
import secrets

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

PREFIX = "sk-or-v1-"
MANAGEMENT_KEY = "synthetic-openrouter-management"
# The fake accepts any key it issued or one made by synthetic_key().
GOOD = "synthetic"


def synthetic_key(label: str) -> str:
    """An invented OpenRouter-shaped key the fake accepts."""
    return f"{PREFIX}{GOOD}-{label}"


class FakeOpenRouter:
    def __init__(self):
        self.issued: dict[str, dict] = {}  # hash -> {"key", "limit", "reset"}
        self.deleted: list[str] = []
        self.app = Starlette(
            routes=[
                Route("/api/v1/key", self.current, methods=["GET"]),
                Route("/api/v1/keys", self.create, methods=["POST"]),
                Route("/api/v1/keys/{hash}", self.delete, methods=["DELETE"]),
                Route("/fake/ready", lambda _: JSONResponse({"ready": True})),
            ]
        )

    @staticmethod
    def bearer(request: Request) -> str:
        return request.headers.get("authorization", "").removeprefix("Bearer ")

    async def current(self, request: Request):
        key = self.bearer(request)
        issued = next((v for v in self.issued.values() if v["key"] == key), None)
        if issued is None and not key.startswith(synthetic_key("")):
            return JSONResponse({"error": {"code": 401}}, status_code=401)
        limit = issued["limit"] if issued else None
        return JSONResponse(
            {
                "data": {
                    "label": key[:12] + "...",
                    "usage": 1.25,
                    "usage_daily": 0.05,
                    "usage_weekly": 0.4,
                    "usage_monthly": 1.25,
                    "limit": limit,
                    "limit_remaining": None if limit is None else limit - 1.25,
                    "limit_reset": issued["reset"] if issued else None,
                    "is_management_key": False,
                }
            }
        )

    async def create(self, request: Request):
        if self.bearer(request) != MANAGEMENT_KEY:
            return JSONResponse({"error": {"code": 401}}, status_code=401)
        body = await request.json()
        key = PREFIX + secrets.token_hex(16)
        key_hash = secrets.token_hex(32)
        self.issued[key_hash] = {
            "key": key,
            "limit": body.get("limit"),
            "reset": body.get("limit_reset"),
        }
        return JSONResponse(
            {"data": {"hash": key_hash, "name": body["name"]}, "key": key},
            status_code=201,
        )

    async def delete(self, request: Request):
        if self.bearer(request) != MANAGEMENT_KEY:
            return JSONResponse({"error": {"code": 401}}, status_code=401)
        key_hash = request.path_params["hash"]
        if self.issued.pop(key_hash, None) is None:
            return JSONResponse({"error": {"code": 404}}, status_code=404)
        self.deleted.append(key_hash)
        return JSONResponse({"deleted": True})


def main():
    parser = argparse.ArgumentParser(description="Serve fake OpenRouter key routes.")
    parser.add_argument("--port", type=int, default=8106)
    import uvicorn

    uvicorn.run(FakeOpenRouter().app, host="127.0.0.1", port=parser.parse_args().port,
                access_log=False)  # fmt: skip


if __name__ == "__main__":
    main()
