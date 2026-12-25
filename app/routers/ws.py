import asyncio

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from ..database import SessionLocal
from ..models import Member
from ..oauth2 import user_from_token
from ..realtime import hub
from .messages import member_ids

router = APIRouter()


def sign_in(token: str) -> tuple[int, str] | None:
    with SessionLocal() as db:
        user = user_from_token(token, db)
        return (user.id, user.username) if user else None


def listeners(user_id: int, conversation_id: int) -> list[int]:
    """Other people in a chat, or nobody if the sender isn't in it."""
    with SessionLocal() as db:
        if db.get(Member, (conversation_id, user_id)) is None:
            return []
        return [i for i in member_ids(db, conversation_id) if i != user_id]


@router.websocket("/ws")
async def live(socket: WebSocket):
    """The first message must be {"token": "..."}. The token stays out of the URL, where it could be logged."""
    await socket.accept()
    try:
        hello = await asyncio.wait_for(socket.receive_json(), timeout=10)
        who = await run_in_threadpool(sign_in, str(hello.get("token", "")))
    except (asyncio.TimeoutError, ValueError, AttributeError, KeyError):
        who = None
    except WebSocketDisconnect:
        return
    if who is None:
        await socket.close(code=4401)
        return
    user_id, username = who
    hub.join(user_id, socket)
    try:
        await socket.send_json({"type": "ready"})
        while True:
            event = await socket.receive_json()
            if isinstance(event, dict) and event.get("type") == "typing" and isinstance(event.get("conversation_id"), int):
                others = await run_in_threadpool(listeners, user_id, event["conversation_id"])
                await hub.send(others, {"type": "typing", "conversation_id": event["conversation_id"], "username": username})
    except (WebSocketDisconnect, ValueError, KeyError, RuntimeError):
        pass
    finally:
        hub.leave(user_id, socket)
