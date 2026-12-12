"""Transactions inbox: list staged transactions, propose, record, skip, undo."""

import hashlib
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Query, Request

from accanto.dtos.inbox import (
    BulkNoteInput,
    BulkProposalInput,
    BulkRecordInput,
    BulkRevisionInput,
    NoteInput,
    ProposalInput,
    RecordInput,
    ResolveInput,
    RevisionInput,
    SplitInput,
)
from accanto.routers.authentication import Session, Token
from accanto.services import inbox, inbox_proposals, inbox_record_batch
from accanto.services.access import RejectionError
from accanto.services.monthly import write

router = APIRouter(prefix="/api/entities/{entity_id}/inbox", tags=["inbox"])
RequestKey = Annotated[
    str, Header(alias="Idempotency-Key", min_length=1, max_length=120)
]
Status = Literal["waiting", "skipped", "recorded", "conflict", "removed", "split"]


def item_key(request_key, item_id) -> str:
    """One retry identity per item of a bulk request, within the column's length."""
    return hashlib.sha256(f"{request_key}:{item_id}".encode()).hexdigest()


def outcome(item_id, error: RejectionError):
    return {
        "item_id": str(item_id),
        "ok": False,
        "error": {"code": error.code, "message": error.message},
    }


@router.get("")
async def list_inbox(
    entity_id: UUID,
    session: Session,
    token: Token,
    status: Annotated[list[Status] | None, Query()] = None,
    month: date | None = None,
    source: UUID | None = None,
    proposed: bool | None = None,
    limit: Annotated[int | None, Query(ge=1, le=500)] = None,
):
    if month is not None and month.day != 1:
        raise HTTPException(422, "Use the first day of the calendar month.")
    return await inbox.read_inbox(
        session,
        token,
        entity_id,
        statuses=status,
        month=month,
        source=source,
        proposed=proposed,
        limit=limit,
    )


@router.get("/linked-entries")
async def linked_entries(entity_id: UUID, session: Session, token: Token):
    return await inbox.linked_entries(session, token, entity_id)


@router.get("/{item_id}/refund-candidates")
async def refund_candidates(
    entity_id: UUID,
    item_id: UUID,
    session: Session,
    token: Token,
    q: Annotated[str, Query(max_length=200)] = "",
):
    return await inbox.refund_candidates(session, token, entity_id, item_id, q)


@router.get("/proposal-run")
async def read_proposal_run(
    entity_id: UUID, request: Request, session: Session, token: Token
):
    """The latest proposal run's progress and the waiting items' proposal counts."""
    return await inbox_proposals.read_run(
        session, token, entity_id, request.app.state.auth_settings
    )


@router.post("/proposal-run", status_code=202)
async def start_proposal_run(
    entity_id: UUID, request: Request, session: Session, token: Token
):
    """Queue a background proposal run over every waiting item, or return the
    active one. Records nothing (TDD 12)."""
    return await inbox_proposals.start_run(
        session,
        token,
        entity_id,
        request.app.state.auth_settings,
        wake=request.app.state.wake_jobs,
    )


@router.delete("/proposal-run")
async def stop_proposal_run(
    entity_id: UUID, request: Request, session: Session, token: Token
):
    """Stop the active run; proposals it already set stay."""
    return await inbox_proposals.stop_run(
        session, token, entity_id, request.app.state.auth_settings
    )


@router.get("/{item_id}")
async def get_item(entity_id: UUID, item_id: UUID, session: Session, token: Token):
    return await inbox.read_item(session, token, entity_id, item_id)


@router.put("/proposals")
async def set_proposals(
    entity_id: UUID,
    body: BulkProposalInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Each proposal is its own write; one rejection does not block the rest."""
    results = []
    for proposal in body.proposals:
        fields = proposal.model_dump(exclude={"item_id"})
        try:
            item = await inbox.propose(
                session,
                token,
                entity_id,
                proposal.item_id,
                item_key(request_key, proposal.item_id),
                fields,
            )
            results.append({"item_id": str(proposal.item_id), "ok": True, "item": item})
        except RejectionError as error:
            if error.status == 401:
                raise
            results.append(outcome(proposal.item_id, error))
    return {"results": results}


@router.put("/{item_id}/proposal")
async def set_proposal(
    entity_id: UUID,
    item_id: UUID,
    body: ProposalInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Store a proposal with its dry-run rejection, if any. Records nothing."""
    return await inbox.propose(
        session, token, entity_id, item_id, request_key, body.model_dump()
    )


@router.delete("/{item_id}/proposal")
async def clear_proposal(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await write(
        session,
        token,
        entity_id,
        "inbox_clear_proposal",
        request_key,
        body.model_dump(),
        item_id,
    )


@router.put("/note")
async def set_notes(
    entity_id: UUID,
    body: BulkNoteInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """One owner's note on many waiting or ignored items; each reports its outcome."""
    results = []
    for item in body.items:
        fields = {"expected_revision": item.expected_revision, "note": body.note}
        try:
            result = await write(
                session,
                token,
                entity_id,
                "inbox_note",
                item_key(request_key, item.item_id),
                fields,
                item.item_id,
            )
            results.append({"item_id": str(item.item_id), "ok": True, "item": result})
        except RejectionError as error:
            if error.status == 401:
                raise
            results.append(outcome(item.item_id, error))
    return {"results": results}


@router.put("/{item_id}/note")
async def set_note(
    entity_id: UUID,
    item_id: UUID,
    body: NoteInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Set or clear the owner's note. Recording keeps it on the entry's note."""
    return await write(
        session, token, entity_id, "inbox_note", request_key, body.model_dump(), item_id
    )


def record_key(revision: int) -> str:
    # The staged transaction's id (in the operation scope) and revision identify
    # a record attempt, so pressing Enter twice records one entry.
    return f"revision:{revision}"


@router.post("/record")
async def record_many(
    entity_id: UUID, body: BulkRecordInput, session: Session, token: Token
):
    """Commit accepted records together, with per-item rejection and replay."""
    return {
        "results": await inbox_record_batch.record_many(
            session, token, entity_id, body.items
        )
    }


async def act_on_many(
    session, token, entity_id, request_key, body: BulkRevisionInput, action
):
    """Ignore, return or undo many items; each is its own write with its own key."""
    results = []
    for item in body.items:
        key = item_key(request_key, item.item_id)
        fields = {"expected_revision": item.expected_revision}
        try:
            if action == "undo":
                result = await inbox.remove_entry(
                    session, token, entity_id, item.item_id, key, fields, "undo"
                )
            else:
                result = {
                    "item": await write(
                        session,
                        token,
                        entity_id,
                        f"inbox_{action}",
                        key,
                        fields,
                        item.item_id,
                    )
                }
            results.append({"item_id": str(item.item_id), "ok": True, **result})
        except RejectionError as error:
            if error.status == 401:
                raise
            results.append(outcome(item.item_id, error))
    return {"results": results}


@router.post("/skip")
async def skip_many(
    entity_id: UUID,
    body: BulkRevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await act_on_many(session, token, entity_id, request_key, body, "skip")


@router.post("/unskip")
async def unskip_many(
    entity_id: UUID,
    body: BulkRevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await act_on_many(session, token, entity_id, request_key, body, "unskip")


@router.post("/undo")
async def undo_many(
    entity_id: UUID,
    body: BulkRevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await act_on_many(session, token, entity_id, request_key, body, "undo")


@router.post("/{item_id}/record")
async def record_one(
    entity_id: UUID,
    item_id: UUID,
    body: RecordInput,
    session: Session,
    token: Token,
):
    """Record from the proposal, or from a completion that replaces it."""
    return await inbox.record(
        session,
        token,
        entity_id,
        item_id,
        record_key(body.expected_revision),
        body.model_dump(),
    )


@router.post("/{item_id}/skip")
async def skip(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await write(
        session, token, entity_id, "inbox_skip", request_key, body.model_dump(), item_id
    )


@router.post("/{item_id}/unskip")
async def unskip(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    return await write(
        session,
        token,
        entity_id,
        "inbox_unskip",
        request_key,
        body.model_dump(),
        item_id,
    )


@router.post("/{item_id}/undo")
async def undo(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Soft-delete the recorded entry through its delete command; item waits again."""
    return await inbox.remove_entry(
        session, token, entity_id, item_id, request_key, body.model_dump(), "undo"
    )


@router.post("/{item_id}/split")
async def split(
    entity_id: UUID,
    item_id: UUID,
    body: SplitInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Split a waiting item into lines that each record as their own entry."""
    return await write(
        session,
        token,
        entity_id,
        "inbox_split",
        request_key,
        body.model_dump(mode="json"),
        item_id,
    )


@router.post("/{item_id}/unsplit")
async def unsplit(
    entity_id: UUID,
    item_id: UUID,
    body: RevisionInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """Rejoin a split made in Accanto, given the original or any of its lines."""
    return await write(
        session,
        token,
        entity_id,
        "inbox_unsplit",
        request_key,
        body.model_dump(),
        item_id,
    )


@router.post("/{item_id}/resolve")
async def resolve(
    entity_id: UUID,
    item_id: UUID,
    body: ResolveInput,
    session: Session,
    token: Token,
    request_key: RequestKey,
):
    """F7 (open): keep the entry, or delete it through its normal delete command."""
    if body.resolution == "delete":
        return await inbox.remove_entry(
            session,
            token,
            entity_id,
            item_id,
            request_key,
            body.model_dump(),
            "delete",
        )
    return await write(
        session,
        token,
        entity_id,
        "inbox_keep",
        request_key,
        body.model_dump(),
        item_id,
    )
