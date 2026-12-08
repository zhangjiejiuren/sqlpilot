

from __future__ import annotations

import asyncio
import traceback
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agent import events
from app.agent.orchestrator import Orchestrator
from app.deps import current_user, get_db
from app.models.user import User
from app.schemas import ChatIn

router = APIRouter(prefix="/chat", tags=["chat"])


SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post("/stream", summary="流式问答")
async def chat_stream(
    body: ChatIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:

    orch = Orchestrator(db=db)
    return StreamingResponse(
           _event_source(orch, body, user),
           media_type="text/event-stream",
           headers=SSE_HEADERS,
       )


async def _event_source(
    orch: Orchestrator,
    body: ChatIn,
    user: User,
) -> AsyncIterator[str]:

    try:
        async for frame in orch.run(body.question, user.id, user.role, body.session_id):
            yield frame
    except Exception:
        traceback.print_exc()
        yield events.encode(events.error("服务异常，请稍后重试"))

