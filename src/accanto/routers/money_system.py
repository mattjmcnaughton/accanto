"""Authenticated Money system routes (TDD 27)."""

from uuid import UUID

from fastapi import APIRouter, Path

from accanto.dtos.money_system import MoneySystem, Version, VersionInput
from accanto.routers.authentication import Session, Token
from accanto.routers.monthly import RequestKey, command
from accanto.services import money_system as service

router = APIRouter(
    prefix="/api/entities/{entity_id}/money-system", tags=["money system"]
)


@router.get("", response_model=MoneySystem)
async def read_system(entity_id: UUID, session: Session, token: Token):
    return await service.read_system(session, token, entity_id)


@router.get("/versions/{number}", response_model=Version)
async def read_version(
    entity_id: UUID, session: Session, token: Token, number: int = Path(ge=1)
):
    return await service.read_version(session, token, entity_id, number)


@router.post("/versions")
async def save_version(
    entity_id: UUID,
    body: VersionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await command(
        session, token, entity_id, "save_money_system_version", request_key, body
    )
