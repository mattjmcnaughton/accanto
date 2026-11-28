"""Request access (TDD 25): the one write that needs no sign-in."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from accanto.dtos.access_requests import AccessRequestInput
from accanto.routers.authentication import Session
from accanto.services.access_requests import request_access

router = APIRouter(prefix="/api/access-requests", tags=["Request access"])


@router.post("", status_code=202)
async def create(body: AccessRequestInput, request: Request, session: Session):
    if not body.website:
        await request_access(
            session,
            body.email,
            hourly_limit=request.app.state.auth_settings.access_requests_per_hour,
        )
    return JSONResponse({"requested": True}, status_code=202)
