"""executor 测试：_jsonable 是纯函数；execute 需要本机 MySQL 业务库，连不上自动跳过。"""

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.db import business_engine
from app.services.executor import _jsonable, execute


def _db_ready() -> bool:
    try:
        with business_engine.connect() as conn:
            conn.exec_driver_sql("select 1")
        return True
    except SQLAlchemyError:
        return False


pytestmark = pytest.mark.skipif(not _db_ready(), reason="需要本机 MySQL 业务库")


def test_basic_query():
    result = execute("select id, name, registered_at from users limit 2", max_rows=10)
    assert result["ok"] is True
    assert result["columns"] == ["id", "name", "registered_at"]
    assert result["row_count"] == 2
    assert len(result["rows"]) == 2
    assert result["truncated"] is False
    assert result["error_raw"] is None
    assert result["elapsed_ms"] >= 0


def test_decimal_and_datetime_are_json_safe():
    result = execute("select amount, created_at from orders limit 1")
    assert result["ok"] is True
    amount, created_at = result["rows"][0]
    assert isinstance(amount, float)
    assert isinstance(created_at, str)
    json.dumps(result, ensure_ascii=False)


def test_truncation_detected():
    result = execute("select id from orders", max_rows=5)
    assert result["ok"] is True
    assert result["truncated"] is True
    assert result["row_count"] == 5
    assert len(result["rows"]) == 5


def test_no_truncation_when_rows_below_limit():
    result = execute("select id from orders", max_rows=100000)
    assert result["ok"] is True
    assert result["truncated"] is False
    assert result["row_count"] == len(result["rows"])
    assert result["row_count"] > 5


def test_missing_table_returns_original_error():
    result = execute("select * from no_such_table")
    assert result["ok"] is False
    assert result["columns"] == []
    assert result["rows"] == []
    assert result["row_count"] == 0
    assert result["truncated"] is False
    assert isinstance(result["error_raw"], str)
    assert "1146" in result["error_raw"]
    json.dumps(result, ensure_ascii=False)


def test_unknown_column_returns_1054():
    result = execute("select no_such_column from orders")
    assert result["ok"] is False
    assert "1054" in result["error_raw"]


def test_timeout_interrupts_heavy_query():
    sql = (
        "select count(*) from orders a join orders b join orders c "
        "where a.id + b.id + c.id > 0"
    )
    result = execute(sql, timeout_ms=300)
    assert result["ok"] is False
    assert "3024" in result["error_raw"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (Decimal("12.50"), 12.5),
        (datetime(2026, 11, 1, 10, 30, 5), "2026-11-01 10:30:05"),
        (date(2026, 11, 1), "2026-11-01"),
        (time(10, 30, 5), "10:30:05"),
        (b"abc", "abc"),
        ("plain", "plain"),
        (123, 123),
        (None, None),
    ],
)
def test_jsonable(value, expected):
    assert _jsonable(value) == expected


def test_jsonable_timedelta():
    assert _jsonable(timedelta(days=1, seconds=30)) == "1 day, 0:00:30"
