"""attribution 测试：_relax/_main_table 纯函数；diagnose 用假 run，不依赖数据库。"""

import sqlglot
import pytest

from app.services.attribution import _main_table, _relax, diagnose


def _ok(rows, row_count=None):
    return {
        "ok": True,
        "columns": ["c"],
        "rows": rows,
        "row_count": len(rows) if row_count is None else row_count,
        "elapsed_ms": 1,
        "truncated": False,
        "error_raw": None,
    }


def _fail(error_raw="(1146, \"Table 'x' doesn't exist\")"):
    return {
        "ok": False,
        "columns": [],
        "rows": [],
        "row_count": 0,
        "elapsed_ms": 1,
        "truncated": False,
        "error_raw": error_raw,
    }


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("select * from orders where city = '杭州'", "SELECT * FROM orders"),
        ("select * from orders", None),
        ("select * from ((", None),
    ],
)
def test_relax(sql, expected):
    assert _relax(sql) == expected


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("select * from orders", "orders"),
        ("select 1", None),
        ("select o.id from orders o join users u on 1 = 1", "orders"),
    ],
)
def test_main_table(sql, expected):
    node = sqlglot.parse_one(sql, read="mysql")
    assert _main_table(node) == expected


def test_diagnose_no_data():
    def run(query, max_rows=200):
        return _ok([[0]], row_count=1)

    result = diagnose("测试", "select * from orders where id = 1", [], run=run)
    assert result["cause"] == "no_data"
    assert result["relaxed_sql"] is None


def test_diagnose_condition_too_strict():
    def run(query, max_rows=200):
        if "count(*)" in query:
            return _ok([[861]], row_count=1)
        return _ok([[1]], row_count=1)

    result = diagnose("测试", "select * from orders where city = '不存在市'", [], run=run)
    assert result["cause"] == "condition_too_strict"
    assert result["relaxed_sql"] == "SELECT * FROM orders"


def test_diagnose_no_where_is_other():
    def run(query, max_rows=200):
        return _ok([[861]], row_count=1)

    result = diagnose("测试", "select * from orders", [], run=run)
    assert result["cause"] == "other"
    assert result["relaxed_sql"] is None
    assert "没有可放宽" in result["detail"] or "没有where" in result["detail"]


def test_diagnose_relax_still_empty_is_other():
    def run(query, max_rows=200):
        if "count(*)" in query:
            return _ok([[861]], row_count=1)
        return _ok([], row_count=0)

    result = diagnose("测试", "select * from orders where id < 0", [], run=run)
    assert result["cause"] == "other"


def test_diagnose_count_failure():
    result = diagnose("测试", "select * from orders where id = 1", [], run=lambda q, max_rows=200: _fail())
    assert result["cause"] == "other"


def test_diagnose_parse_error():
    result = diagnose("测试", "select * from ((", [], run=lambda q, max_rows=200: _ok([[1]]))
    assert result["cause"] == "other"
    assert result["relaxed_sql"] is None


def test_diagnose_result_shape():
    result = diagnose("测试", "select * from orders where id = 1", [], run=lambda q, max_rows=200: _ok([[0]], 1))
    assert set(result) == {"cause", "detail", "relaxed_sql"}
    assert isinstance(result["detail"], str)
