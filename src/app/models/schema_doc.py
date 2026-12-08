from sqlalchemy import JSON, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class SchemaDoc(Base):


    __tablename__ = "schema_docs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    table_name: Mapped[str] = mapped_column(String(64))
    column_name: Mapped[str] = mapped_column(String(64))
    dtype: Mapped[str] = mapped_column(String(32))
    column_comment: Mapped[str | None] = mapped_column(String(255))
    samples: Mapped[list | None] = mapped_column(JSON)
