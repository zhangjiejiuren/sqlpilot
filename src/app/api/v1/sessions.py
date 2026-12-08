
from __future__ import annotations
from sqlalchemy.exc import SQLAlchemyError
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.deps import current_user, get_db
from app.models.session import ChatSession, Execution, Turn
from app.models.user import User

router = APIRouter(prefix="/sessions", tags=["sessions"])


def _owned_session(db: Session, session_id: str, user: User) -> ChatSession:

    session = db.get(ChatSession, session_id)
    if session is None or session.user_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "会话不存在")
    return session


@router.get("", summary="当前用户的会话列表")
async def list_sessions(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> list[dict]:

    session_stmt=select(ChatSession).where(ChatSession.user_id == user.id).order_by(ChatSession.created_at.desc())
    sessions=db.scalars(session_stmt).all()
    session_id_sets=[item.id for item in sessions]
    count_rows = db.execute(
        select(Turn.session_id, func.count(Turn.id))
        .where(Turn.session_id.in_(session_id_sets))
        .group_by(Turn.session_id)
    ).all()
    counts = {sid: cnt for sid, cnt in count_rows}
    return [
        {
            "id": item.id,
            "title": item.title,
            "created_at": item.created_at.isoformat() if item.created_at else None,
            "updated_at": item.updated_at.isoformat() if item.updated_at else None,
            "turn_count":counts.get(item.id,0)
        }
        for item in sessions
    ]

@router.get("/{session_id}/turns", summary="会话的轮次与执行记录")
async def list_turns(
    session_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:

    _owned_session(db, session_id, user)
    turn_stmt=select(Turn).where(Turn.session_id == session_id).order_by(Turn.id)
    turn_results=db.scalars(turn_stmt).all()
    turn_id_sets=[item.id for item in turn_results]
    if not turn_id_sets:
        return {"session_id": session_id, "turns": []}
    execution_stmt=select(Execution).where(Execution.turn_id.in_(turn_id_sets)).order_by(Execution.id)
    execution_results=db.scalars(execution_stmt).all()
    group_by_turnid={}
    for row in execution_results:
        group_by_turnid.setdefault(row.turn_id, []).append(row)
    return {
        "session_id": session_id,
        "turns": [
            {
                "id": turn.id,
                "question": turn.question,
                "answer": turn.answer,
                "attempts": turn.attempts,
                "elapsed_ms": turn.elapsed_ms,
                "created_at": turn.created_at.isoformat() if turn.created_at else None,
                "executions": [
                    {
                        "attempt": row.attempt,
                        "stage": row.stage,
                        "status": row.status,
                        "sql_text": row.sql_text,
                        "error_raw": row.error_raw,
                        "error_type": row.error_type,
                        "row_count": row.row_count,
                        "elapsed_ms": row.elapsed_ms,
                        "empty_cause": row.empty_cause,
                        "relaxed": row.relaxed,
                    }
                    for row in group_by_turnid.get(turn.id, [])
                ],
            }
            for turn in turn_results
        ],
    }


    


@router.delete("/{session_id}", summary="删除会话")
async def delete_session(
    session_id: str,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:

    _owned_session(db, session_id, user)
    try:
        turn_result=db.scalars(select(Turn.id).where(Turn.session_id == session_id)).all()
        db.execute(delete(Execution).where(Execution.turn_id.in_(turn_result)))
        db.execute(delete(Turn).where(Turn.session_id == session_id))
        db.execute(delete(ChatSession).where(ChatSession.id == session_id))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "删除失败，请稍后重试")
    return {"deleted": True, "session_id": session_id}
