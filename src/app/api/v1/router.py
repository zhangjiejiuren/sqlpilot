

from fastapi import APIRouter

from app.api.v1 import auth, chat, schema, sessions
from app.config import get_settings

api_router = APIRouter()

api_router.include_router(auth.router)
api_router.include_router(chat.router)
api_router.include_router(sessions.router)
api_router.include_router(schema.router)


@api_router.get("/health", tags=["system"], summary="健康检查")
async def health() -> dict:
    settings = get_settings()
    return {"status": "ok", "app": settings.app_name}
