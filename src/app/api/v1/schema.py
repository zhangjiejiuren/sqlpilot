

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.deps import current_user, get_db
from app.models.user import User
from app.services import permission, retriever

router = APIRouter(prefix="/schema", tags=["schema"])


@router.get("", summary="当前角色可见的表结构")
async def get_schema(
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:

    docs = await asyncio.to_thread(retriever.load_docs, db)
    docs = permission.filter_schema(docs, user.role)
    schema_group_by_tablename={}
    for doc in docs:
        schema_group_by_tablename.setdefault(doc.table_name,[]).append(doc)
    return {
        "role":user.role,
        "tables":[
            {
                "name":table_name,
                "columns":[
                    {
                        "name":item.column_name,
                        "dtype":item.dtype,
                        "comment":item.column_comment,
                        "samples":item.samples,
                    }for item in columns
                ]
            }for table_name, columns in schema_group_by_tablename.items()
        ]
    }
