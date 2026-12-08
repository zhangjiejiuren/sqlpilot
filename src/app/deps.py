

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session
import jwt

from app.core.db import get_db
from app.core.security import decode_token
from app.models.user import User


__all__ = ["get_db", "current_user"]


bearer = HTTPBearer(auto_error=False)

def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:

    if(credentials is None):
        raise HTTPException(401,"未登录，请先登录",headers={"WWW-Authenticate": "Bearer"})

    try:
        payload=decode_token(credentials.credentials)
    except jwt.PyJWTError:
        raise HTTPException(
        status_code=401,
        detail="登录已失效，请重新登录",
        headers={"WWW-Authenticate": "Bearer"},
    )

    user_id=int(payload["sub"])

    user=db.get(User,user_id)

    if user is None or not user.is_active:
        raise HTTPException(401, "账号不可用，请联系管理员")
    return user
    