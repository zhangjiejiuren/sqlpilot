"""events 测试：固定前后端事件契约与 SSE 帧格式，不连库、不联网。"""

import json
from decimal import Decimal

import pytest

from app.agent import events


@pytest.mark.parametrize(
    ("factory", "expected"),
    [
        (
            lambda: events.schema_recalled(["orders"], 5),
            {"event": "schema_recalled", "tables": ["orders"], "columns": 5},
        ),
        (
            lambda: events.sql_generated(1, "SELECT id FROM orders"),
            {
                "event": "sql_generated",
                "attempt": 1,
                "sql": "SELECT id FROM orders",
            },
        ),
        (
            lambda: events.sql_validated(2, False, "无权访问表 users", False),
            {
                "event": "sql_validated",
                "attempt": 2,
                "passed": False,
                "reason": "无权访问表 users",
                "limit_applied": False,
            },
        ),
        (
            lambda: events.sql_executed(1, ["id"], [], 12, False),
            {
                "event": "sql_executed",
                "attempt": 1,
                "columns": ["id"],
                "rows": [],
                "elapsed_ms": 12,
                "truncated": False,
            },
        ),
        (
            lambda: events.sql_failed(1, "Unknown column foo", "column_not_found"),
            {
                "event": "sql_failed",
                "attempt": 1,
                "error_raw": "Unknown column foo",
                "error_type": "column_not_found",
            },
        ),
        (
            lambda: events.empty_attributed("no_data", "表 orders 没有数据", False),
            {
                "event": "empty_attributed",
                "cause": "no_data",
                "detail": "表 orders 没有数据",
                "relaxed": False,
            },
        ),
        (
            lambda: events.final("共查到 2 条订单。", 2, 35),
            {
                "event": "final",
                "answer": "共查到 2 条订单。",
                "attempts": 2,
                "elapsed_ms": 35,
            },
        ),
        (
            lambda: events.error("模型暂时不可用"),
            {"event": "error", "message": "模型暂时不可用"},
        ),
    ],
)
def test_event_contract(factory, expected):
    assert factory() == expected


def test_encode_produces_one_sse_frame():
    event = events.error("模型暂时不可用")
    frame = events.encode(event)

    assert frame.startswith("data: ")
    assert frame.endswith("\n\n")
    assert json.loads(frame[6:]) == event


def test_encode_preserves_chinese_and_falls_back_to_str():
    frame = events.encode(
        {"event": "test", "message": "中文", "amount": Decimal("12.30")}
    )

    assert "中文" in frame
    assert "\\u4e2d" not in frame
    assert json.loads(frame[6:]) == {
        "event": "test",
        "message": "中文",
        "amount": "12.30",
    }


def test_encoded_frames_can_be_split_and_decoded():
    stream = events.encode(events.error("第一次错误")) + events.encode(
        events.final("完成", 1, 20)
    )
    parts = stream.split("\n\n")

    assert parts[-1] == ""
    decoded = [json.loads(part[6:]) for part in parts[:-1]]
    assert [item["event"] for item in decoded] == ["error", "final"]
