"""guard 单测：危险语句零放行，正常查询零误杀。"""

import json
from pathlib import Path

import pytest

from app.config import get_settings
from app.services.guard import has_limit, parse_single, validate

FIXTURES = Path(__file__).parent / "fixtures"
CASES = json.loads((FIXTURES / "dangerous_sql.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("sql", CASES["dangerous"])
def test_dangerous_sql_is_blocked(sql):
    result = validate(sql)
    assert result["ok"] is False
    assert result["reason"]


@pytest.mark.parametrize("sql", CASES["safe"])
def test_safe_sql_passes(sql):
    result = validate(sql)
    assert result["ok"] is True, result["reason"]


@pytest.mark.parametrize("sql", ["", "   ", "\n\t"])
def test_empty_sql_is_blocked(sql):
    result = validate(sql)
    assert result["ok"] is False
    assert "为空" in result["reason"]


def test_failure_keeps_original_sql():
    result = validate("drop table orders")
    assert result["sql"] == "drop table orders"
    assert result["node"] is None
    assert result["limit_applied"] is False
    assert result["reason"].startswith("只允许查询语句")


def test_unparsable_sql_is_blocked():
    result = validate("seleect 1")
    assert result["ok"] is False
    assert "解析失败" in result["reason"]


def test_multi_statement_reason_contains_count():
    result = validate("select 1; select 2")
    assert result["ok"] is False
    assert "2" in result["reason"]


def test_limit_is_injected_when_missing():
    result = validate("select * from orders", max_rows=200)
    assert result["ok"] is True
    assert result["limit_applied"] is True
    assert result["sql"] == "SELECT * FROM (select * from orders) AS _sp LIMIT 200"


def test_existing_limit_is_kept():
    result = validate("select * from orders limit 10", max_rows=200)
    assert result["limit_applied"] is False
    assert result["sql"] == "select * from orders limit 10"


def test_trailing_semicolon_removed_before_wrapping():
    result = validate("select * from orders;", max_rows=200)
    assert result["sql"].endswith(") AS _sp LIMIT 200")
    assert ";" not in result["sql"]


def test_custom_max_rows():
    result = validate("select * from orders", max_rows=50)
    assert result["sql"].endswith("LIMIT 50")


def test_default_max_rows_from_settings():
    expected = f"LIMIT {get_settings().max_rows}"
    assert validate("select * from orders")["sql"].endswith(expected)


@pytest.mark.parametrize(
    ("sql", "expected"),
    [
        ("select * from orders", False),
        ("select * from orders limit 10", True),
        ("select 1 union select 2 limit 5", True),
        ("(select * from orders limit 3)", True),
        ("(select 1) limit 5", True),
        ("((select * from orders limit 3))", True),
    ],
)
def test_has_limit(sql, expected):
    assert has_limit(parse_single(sql)) is expected


def test_parse_single_returns_single_expression():
    node = parse_single("select * from orders")
    assert not isinstance(node, list)
    assert type(node).__name__ == "Select"
