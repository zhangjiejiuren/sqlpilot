
from __future__ import annotations

from nt import truncate
import time
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import get_settings
from app.core.db import business_engine


def _jsonable(value):

    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dt_time):
        return value.isoformat()
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


def execute(
    sql: str,
    max_rows: int | None = None,
    timeout_ms: int | None = None,
) -> dict:

    timeout=timeout_ms if timeout_ms is not None else get_settings().statement_timeout_ms
    max_rows=max_rows if max_rows is not None else get_settings().max_rows
    start=time.perf_counter()
    try:
        with business_engine.connect() as conn:
            conn.exec_driver_sql("SET SESSION max_execution_time = %s", (timeout,))
            result = conn.execute(text(sql))
            columns=list(result.keys())
            fetched=result.fetchmany(max_rows+1)
            actucalresult=len(fetched)
            truncated=actucalresult>max_rows
            elapsed_ms=int((time.perf_counter()-start)*1000)
            data=fetched[:max_rows]
            rows=[[_jsonable(v)for v in row]for row in data]
            return {
                "ok": True,
                "columns": columns,
                "rows": rows,
                "row_count": len(rows),
                "elapsed_ms": elapsed_ms,
                "truncated": truncated,#表明是否有截断
                "error_raw": None,
            }
    except SQLAlchemyError as exc:
        elapsed_ms=int((time.perf_counter()-start)*1000)
        return {
            "ok": False,
            "columns": [],
            "rows": [],
            "row_count": 0,
            "elapsed_ms": elapsed_ms,
            "truncated": False,
            "error_raw": str(getattr(exc, "orig", None) or str(exc)),
        }

