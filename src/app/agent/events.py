

from __future__ import annotations

import json
from typing import Any


def encode(event: dict[str, Any]) -> str:

    json_str=json.dumps(event,ensure_ascii=False, default=str)
    SSE_str=f"data: {json_str}\n\n"
    return SSE_str


def schema_recalled(tables: list[str], columns: int) -> dict[str, Any]:

    return {
        "event":"schema_recalled",
        "tables":tables,
        "columns":columns
    }


def sql_generated(attempt: int, sql: str) -> dict[str, Any]:

    return {
        "event": "sql_generated", 
        "attempt": attempt, 
        "sql": sql
        }


def sql_validated(
    attempt: int,
    passed: bool,
    reason: str,
    limit_applied: bool,
) -> dict[str, Any]:

    return {
        "event": "sql_validated", 
        "attempt": attempt,
        "passed":passed, 
        "reason": reason,
        "limit_applied":limit_applied
        }


def sql_executed(
    attempt: int,
    columns: list[str],
    rows: list[list[Any]],
    elapsed_ms: int,
    truncated: bool,
) -> dict[str, Any]:

    return {
        "event": "sql_executed", 
        "attempt":attempt, 
        "columns":columns, 
        "rows":rows, 
        "elapsed_ms":elapsed_ms, 
        "truncated":truncated
        }


def sql_failed(
    attempt: int,
    error_raw: str,
    error_type: str,
) -> dict[str, Any]:

    return {
        "event": "sql_failed", 
        "attempt":attempt, 
        "error_raw":error_raw, 
        "error_type":error_type
        }


def empty_attributed(
    cause: str,
    detail: str,
    relaxed: bool,
) -> dict[str, Any]:

    return {
        "event": "empty_attributed",
        "cause": cause,
        "detail": detail,
        "relaxed": relaxed,
    }


def final(answer: str, attempts: int, elapsed_ms: int) -> dict[str, Any]:

    return {
        "event": "final",
        "answer": answer,
        "attempts": attempts,
        "elapsed_ms": elapsed_ms,
    }


def error(message: str) -> dict[str, Any]:

    return {
        "event": "error",
        "message": message,
    }
