"""Authenticated Wish list routes (TDD 31)."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from accanto.dtos.monthly import RevisionInput
from accanto.dtos.wish_list import (
    WishList,
    WishListGroup,
    WishListGroupEdit,
    WishListGroupInput,
    WishListItem,
    WishListItemEdit,
    WishListItemInput,
    WishListPromotion,
    WishListPurchase,
    WishListRank,
    WishListReflection,
    WishListReflectionEdit,
    WishListReflectionInput,
)
from accanto.routers.authentication import Session, Token
from accanto.routers.monthly import RequestKey
from accanto.services.monthly import write
from accanto.services.wish_list import read_wish_list

router = APIRouter(prefix="/api/entities/{entity_id}/wish-list", tags=["wish list"])


async def _command(
    session, token, entity_id, operation, key, body: BaseModel, target=None
):
    return await write(
        session, token, entity_id, operation, key, body.model_dump(mode="json"), target
    )


@router.get("", response_model=WishList)
async def get_wish_list(entity_id: UUID, session: Session, token: Token):
    return await read_wish_list(session, token, entity_id)


@router.post("/groups", response_model=WishListGroup)
async def create_group(
    entity_id: UUID,
    body: WishListGroupInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "create_wish_list_group", request_key, body
    )


@router.put("/groups/{group_id}", response_model=WishListGroup)
async def edit_group(
    entity_id: UUID,
    group_id: UUID,
    body: WishListGroupEdit,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "edit_wish_list_group", request_key, body, group_id
    )


@router.delete("/groups/{group_id}")
async def delete_group(
    entity_id: UUID,
    group_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "delete_wish_list_group", request_key, body, group_id
    )


@router.post("/items", response_model=WishListItem)
async def create_item(
    entity_id: UUID,
    body: WishListItemInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "create_wish_list_item", request_key, body
    )


@router.put("/items/{item_id}", response_model=WishListItem)
async def edit_item(
    entity_id: UUID,
    item_id: UUID,
    body: WishListItemEdit,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "edit_wish_list_item", request_key, body, item_id
    )


@router.delete("/items/{item_id}")
async def delete_item(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "delete_wish_list_item", request_key, body, item_id
    )


@router.post("/items/{item_id}/rank", response_model=WishListItem)
async def rank_item(
    entity_id: UUID,
    item_id: UUID,
    body: WishListRank,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "rank_wish_list_item", request_key, body, item_id
    )


@router.post("/items/{item_id}/promotion", response_model=WishListItem)
async def promote_item(
    entity_id: UUID,
    item_id: UUID,
    body: WishListPromotion,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "promote_wish_list_item", request_key, body, item_id
    )


@router.post("/items/{item_id}/purchase", response_model=WishListItem)
async def purchase_item(
    entity_id: UUID,
    item_id: UUID,
    body: WishListPurchase,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session, token, entity_id, "purchase_wish_list_item", request_key, body, item_id
    )


@router.post("/items/{item_id}/reflections", response_model=WishListReflection)
async def create_reflection(
    entity_id: UUID,
    item_id: UUID,
    body: WishListReflectionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session,
        token,
        entity_id,
        "create_wish_list_reflection",
        request_key,
        body,
        item_id,
    )


@router.put("/reflections/{reflection_id}", response_model=WishListReflection)
async def edit_reflection(
    entity_id: UUID,
    reflection_id: UUID,
    body: WishListReflectionEdit,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session,
        token,
        entity_id,
        "edit_wish_list_reflection",
        request_key,
        body,
        reflection_id,
    )


@router.delete("/reflections/{reflection_id}")
async def delete_reflection(
    entity_id: UUID,
    reflection_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await _command(
        session,
        token,
        entity_id,
        "delete_wish_list_reflection",
        request_key,
        body,
        reflection_id,
    )
