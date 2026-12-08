
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.config import get_settings


def hash_password(raw: str) -> str:


    salt=bcrypt.gensalt(12)
    raw=raw.encode()
    password_after_hash=bcrypt.hashpw(raw,salt)
    password_after_hash=password_after_hash.decode()
    return password_after_hash


def verify_password(raw: str, hashed: str) -> bool:

    try:
        return bcrypt.checkpw(raw.encode(), hashed.encode())
    except ValueError:
        return False
    


def create_access_token(user_id: int, role: str) -> str:

    settings=get_settings()
    nowtime=datetime.now(timezone.utc)
    finaltime=nowtime+timedelta(minutes=settings.jwt_expire_minutes)
    payload={
        "sub": str(user_id),
        "role":role,
        "iat":nowtime,
        "exp":finaltime,
    }
    jwt_token=jwt.encode(payload=payload,key=settings.jwt_secret,algorithm=settings.jwt_algorithm)
    return jwt_token

    


def decode_token(token: str) -> dict:

    settings=get_settings()
    payload=jwt.decode(token,key=settings.jwt_secret,algorithms=[settings.jwt_algorithm])
    return payload
