"""Setup progress for Home's checklist."""

from uuid import UUID

from fastapi import APIRouter

from accanto.dtos.setup import SetupResult
from accanto.routers.authentication import Session, Token
from accanto.services.setup import read_setup

router = APIRouter(prefix="/api/entities/{entity_id}/setup", tags=["Entity settings"])


@router.get("", response_model=SetupResult)
async def get_setup(entity_id: UUID, session: Session, token: Token):
    return await read_setup(session, token, entity_id)
