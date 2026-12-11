"""HTTP routes for the coach chat (mounted at /api/v2)."""

from fastapi import APIRouter, Depends

from app.coach import service
from app.coach.schemas import CoachMessage, CoachThread, SendMessage
from app.core.auth import CurrentUser, get_current_user
from app.core.db import Database, get_db

router = APIRouter(tags=["coach-v2"])


@router.get("/coach/messages", response_model=list[CoachMessage])
def messages(thread_id: str | None = None, user: CurrentUser = Depends(get_current_user),
             db: Database = Depends(get_db)):
    """One conversation's messages (default: the most recent conversation)."""
    return service.list_messages(db, user.id, thread_id)


@router.get("/coach/threads", response_model=list[CoachThread])
def threads(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Past conversations, most recent first."""
    return service.list_threads(db, user.id)


@router.post("/coach/messages", response_model=CoachMessage)
def send(body: SendMessage, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Ask the coach. Returns its reply (with the conversation's thread_id), plus 0-3 proposed actions (buttons)
    that only run when clicked. Omit thread_id to start a new conversation."""
    return service.send(db, user.id, body.content, body.page, body.thread_id)


@router.delete("/coach/threads/{thread_id}", status_code=204)
def delete_thread(thread_id: str, user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    service.delete_thread(db, user.id, thread_id)


@router.delete("/coach/messages", status_code=204)
def clear(user: CurrentUser = Depends(get_current_user), db: Database = Depends(get_db)):
    """Delete every conversation."""
    service.clear(db, user.id)
