"""repair 测试：错误分类与回喂文案，纯函数，不联网不连库。"""

import json
from pathlib import Path

import pytest

from app.services.repair import FEEDBACK_HINTS, build_feedback, classify

CASES = json.loads((Path(__file__).parent / "fixtures" / "db_errors.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("raw", "expected"),
    [(case["raw"], case["type"]) for case in CASES],
)
def test_classify(raw, expected):
    assert classify(raw) == expected


def test_classify_empty_and_garbage():
    assert classify("") == "other"
    assert classify("something completely unexpected") == "other"


@pytest.mark.parametrize("error_type", sorted(FEEDBACK_HINTS))
def test_build_feedback_contains_raw_and_hint(error_type):
    raw = '(1146, "Table \'orders2\' doesn\'t exist")'
    feedback = build_feedback(raw, error_type)
    lines = feedback.splitlines()
    assert len(lines) == 4
    assert raw in lines[1]
    assert FEEDBACK_HINTS[error_type] in lines[2]
    assert isinstance(feedback, str)


@pytest.mark.parametrize("error_type", ["", "unknown_type", None])
def test_build_feedback_falls_back_to_other(error_type):
    feedback = build_feedback("boom", error_type)
    assert FEEDBACK_HINTS["other"] in feedback
    assert feedback.count("\n") == 3
