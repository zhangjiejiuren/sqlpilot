
from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

_settings = get_settings()


meta_engine: Engine = create_engine(
    _settings.meta_db_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)


MetaSessionLocal = sessionmaker(
    bind=meta_engine,
    autoflush=False,
    expire_on_commit=False,
)




business_engine: Engine = create_engine(
    _settings.business_db_url,
    pool_pre_ping=True,
    pool_recycle=3600,
)

def get_db() -> Iterator[Session]:

    db=MetaSessionLocal()
    try:
        yield db
    finally:
        db.close()