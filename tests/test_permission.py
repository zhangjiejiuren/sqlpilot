"""permission 测试：纯函数 + sqlglot 解析，不连库、不联网。"""

from types import SimpleNamespace

import pytest
from sqlglot import parse_one

from app.services.permission import (
    ROLE_TABLES,
    SENSITIVE_COLUMNS,
    check_sql_permission,
    filter_schema,
    is_sensitive_column,
    visible_tables,
)

ALL_TABLES = {"users", "products", "orders", "order_items", "refunds"}
GUEST_TABLES = {"products", "orders"}


# ---------- visible_tables ----------

@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("admin", ALL_TABLES),
        ("analyst", ALL_TABLES),
        ("guest", GUEST_TABLES),
        ("hacker", GUEST_TABLES),
        ("", GUEST_TABLES),
    ],
)
def test_visible_tables(role, expected):
    assert visible_tables(role) == expected


def test_visible_tables_returns_copy():
    tables = visible_tables("guest")
    tables.add("users")
    assert "users" not in visible_tables("guest")
    assert ROLE_TABLES["guest"] == GUEST_TABLES


# ---------- is_sensitive_column ----------

@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("phone", True),
        ("Phone", True),
        ("PHONE", True),
        ("`phone`", True),
        (" id ", False),
        ("amount", False),
        ("", False),
    ],
)
def test_is_sensitive_column(name, expected):
    assert is_sensitive_column(name) is expected


def test_sensitive_columns_constant():
    assert "phone" in SENSITIVE_COLUMNS


# ---------- filter_schema ----------

DOCS = [
    SimpleNamespace(table_name="users", column_name="id"),
    SimpleNamespace(table_name="users", column_name="name"),
    SimpleNamespace(table_name="users", column_name="phone"),
    SimpleNamespace(table_name="orders", column_name="amount"),
    SimpleNamespace(table_name="refunds", column_name="reason"),
]


def _pairs(docs):
    return [(doc.table_name, doc.column_name) for doc in docs]


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (
            "admin",
            [
                ("users", "id"),
                ("users", "name"),
                ("users", "phone"),
                ("orders", "amount"),
                ("refunds", "reason"),
            ],
        ),
        (
            "analyst",
            [
                ("users", "id"),
                ("users", "name"),
                ("orders", "amount"),
                ("refunds", "reason"),
            ],
        ),
        ("guest", [("orders", "amount")]),
        ("unknown", [("orders", "amount")]),
    ],
)
def test_filter_schema(role, expected):
    assert _pairs(filter_schema(DOCS, role)) == expected


def test_filter_schema_does_not_mutate_input():
    before = _pairs(DOCS)
    filter_schema(DOCS, "guest")
    assert _pairs(DOCS) == before


def test_filter_schema_empty_input():
    assert filter_schema([], "guest") == []


# ---------- check_sql_permission ----------

def _check(sql_text, role):
    node = parse_one(sql_text, read="mysql") if sql_text else None
    return check_sql_permission(node, role)


@pytest.mark.parametrize(
    ("sql_text", "role"),
    [
        ("SELECT amount FROM orders", "guest"),
        ("SELECT o.amount FROM orders o WHERE o.amount > 100", "guest"),
        ("SELECT phone FROM users", "admin"),
        ("SELECT COUNT(*) FROM orders", "guest"),
        ("SELECT COUNT(*) FROM orders WHERE status = 'paid'", "guest"),
    ],
)
def test_check_sql_permission_allows(sql_text, role):
    result = _check(sql_text, role)
    assert result["ok"] is True
    assert isinstance(result["reason"], str)


@pytest.mark.parametrize(
    ("sql_text", "role", "keyword"),
    [
        ("SELECT id FROM users", "guest", "users"),
        ("SELECT amount FROM refunds", "guest", "refunds"),
        ("SELECT o.amount FROM orders o JOIN users u ON o.user_id = u.id", "guest", "users"),
        ("SELECT phone FROM users", "analyst", "phone"),
        ("SELECT COUNT(phone) FROM users", "analyst", "phone"),
        ("SELECT * FROM orders", "guest", "*"),
        ("SELECT u.* FROM users u", "analyst", "*"),
    ],
)
def test_check_sql_permission_denies(sql_text, role, keyword):
    result = _check(sql_text, role)
    assert result["ok"] is False
    assert keyword in result["reason"]


CTE_SQL = """WITH recent_users AS (
    SELECT id FROM users WHERE registered_at >= DATE_SUB(CURDATE(), INTERVAL 6 MONTH)
),
first_paid AS (
    SELECT o.user_id, MIN(o.pay_time) AS first_pay_time
    FROM orders o
    JOIN recent_users ru ON ru.id = o.user_id
    WHERE o.status = 'paid' AND o.pay_time IS NOT NULL
    GROUP BY o.user_id
)
SELECT COUNT(DISTINCT ru.id) AS new_user_cnt
FROM recent_users ru
LEFT JOIN first_paid fp ON fp.user_id = ru.id"""


def test_check_sql_permission_allows_cte():
    # CTE 名（recent_users / first_paid）不是真实表，不能被当成越权表拦下
    result = _check(CTE_SQL, "analyst")
    assert result["ok"] is True


def test_check_sql_permission_still_checks_tables_inside_cte():
    # CTE 外壳合法，但里面引用了 guest 不可见的 users，仍要拒绝
    sql = "WITH u AS (SELECT id FROM users) SELECT id FROM u"
    result = _check(sql, "guest")
    assert result["ok"] is False
    assert "users" in result["reason"]


def test_check_sql_permission_none_node():
    result = check_sql_permission(None, "guest")
    assert result["ok"] is False
    assert result["reason"]


def test_check_sql_permission_reason_type():
    result = check_sql_permission(parse_one("SELECT 1", read="mysql"), "guest")
    assert set(result) == {"ok", "reason"}
    assert isinstance(result["reason"], str)
