"""state 测试：纯内存对象，不连库、不联网。"""

import time

from app.agent.state import TurnState
from app.models.session import Turn


def make_state(**kwargs):
    params = {"question": "查订单", "user_id": 1, "role": "guest"}
    params.update(kwargs)
    return TurnState(**params)


def test_defaults():
    state = make_state()
    assert state.attempt == 1
    assert state.session_id is None
    assert state.tables == []
    assert state.error_history == []
    assert state.result is None
    assert state.answer == ""


def test_mutable_defaults_are_isolated():
    first = make_state()
    second = make_state()
    first.tables.append("orders")
    first.error_history.append({"attempt": 1})
    assert second.tables == []
    assert second.error_history == []


def test_add_error_keeps_all_attempts():
    state = make_state()
    state.add_error(1, "Table orders2 doesn't exist", "table_not_found")
    state.add_error(2, "Unknown column foo", "column_not_found")

    assert len(state.error_history) == 2
    first = state.error_history[0]
    assert isinstance(first, dict)
    assert first == {
        "attempt": 1,
        "error_raw": "Table orders2 doesn't exist",
        "error_type": "table_not_found",
    }
    assert state.error_history[1]["attempt"] == 2


def test_elapsed_ms_is_non_negative_int():
    state = make_state()
    value = state.elapsed_ms()
    assert isinstance(value, int)
    assert value >= 0


def test_elapsed_ms_grows():
    state = make_state()
    before = state.elapsed_ms()
    time.sleep(0.02)
    assert state.elapsed_ms() > before


def test_to_turn_row_passes_fields():
    state = make_state(session_id="s-1")
    state.attempt = 3
    state.answer = "共查到 2 条订单。"

    row = state.to_turn_row()

    assert isinstance(row, Turn)
    assert row.session_id == "s-1"
    assert row.question == "查订单"
    assert row.answer == "共查到 2 条订单。"
    assert row.attempts == 3
    assert isinstance(row.elapsed_ms, int)
    assert row.elapsed_ms >= 0


def test_to_turn_row_uses_attempt_not_error_count():
    state = make_state()
    state.attempt = 3
    state.add_error(1, "x", "other")
    assert state.to_turn_row().attempts == 3
