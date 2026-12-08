
from sqlalchemy.exc import IntegrityError
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.deps import current_user, get_db
from app.models.user import User
from app.schemas import LoginIn, RegisterIn, TokenOut, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, db: Session = Depends(get_db)):

    stmt=select(User).where(User.username == body.username)
    user=db.scalars(stmt).first()
    if user is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")
    password=hash_password(body.password)
    userone=User(
        username=body.username,
        password_hash=password,
        role="guest"
    )
    try:
        db.add(userone)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "用户名已被占用")
    db.refresh(userone)
    return userone

    
    


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, db: Session = Depends(get_db)):

    stmt=select(User).where(User.username == body.username)
    user=db.scalars(stmt).first()
    if user is  None:
        raise HTTPException(401, "用户名或密码错误")
    hashpassword=user.password_hash
    if not verify_password(body.password,hashpassword):
        raise HTTPException(401, "用户名或密码错误")
    if not user.is_active:
        raise HTTPException(401, "账号已被禁用")
    jwt_user=create_access_token(user.id,user.role)
    return TokenOut(
        access_token=jwt_user,
        user=UserOut(
            id=user.id,
            username=user.username,
            role=user.role
        )
    )


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(current_user)):

    return user


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout():
    """登出。

    """

