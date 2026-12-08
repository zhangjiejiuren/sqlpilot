"""explainer 测试：_build_facts / _clean 是纯函数直接断言；explain 用假客户端，不联网。"""

import asyncio

import pytest

from app.core.llm import LLMError
from app.services.explainer import _build_facts, _clean, explain

OK_RESULT = {
    "ok": True,
    "columns": ["id", "region", "amount"],
    "rows": [[1, "华东", None], [2, "华南", 120.5]],
    "row_count": 2,
    "elapsed_ms": 9,
    "truncated": False,
    "error_raw": None,
}


# ---------- _build_facts ----------

@pytest.mark.parametrize(
    ("result", "attribution", "expected_in", "expected_not_in"),
    [
        (
            OK_RESULT,
            None,
            ["列名：id、region、amount", "行数：2", "是否截断：否", "amount=NULL", "region=华东"],
            ["空结果归因"],
        ),
        (
            {"columns": ["cnt"], "rows": [], "row_count": 0, "truncated": False},
            None,
            ["行数：0", "数据：0 行，没有匹配的记录"],
            ["数据（最多展示前 20 行）"],
        ),
        (
            {"columns": ["id"], "rows": [[1], [2]], "row_count": 200, "truncated": True},
            None,
            ["是否截断：是，仅返回了前 200 行", "行数：200"],
            ["是否截断：否"],
        ),
        (
            {"columns": ["cnt"], "rows": [], "row_count": 0, "truncated": False},
            {"cause": "condition_too_strict", "detail": "表 orders 至少有 5 行", "relaxed_sql": "SELECT 1"},
            ["空结果归因：condition_too_strict", "表 orders 至少有 5 行"],
            [],
        ),
        (
            {"columns": ["cnt"], "rows": [], "row_count": 0, "truncated": False},
            {"cause": "no_data", "detail": "该表没有数据", "relaxed_sql": None},
            ["空结果归因：no_data", "该表没有数据"],
            [],
        ),
    ],
)
def test_build_facts(result, attribution, expected_in, expected_not_in):
    facts = _build_facts(result, attribution)
    assert isinstance(facts, str)
    for item in expected_in:
        assert item in facts
    for item in expected_not_in:
        assert item not in facts


def test_build_facts_caps_at_twenty_rows():
    result = {
        "columns": ["id"],
        "rows": [[i] for i in range(30)],
        "row_count": 30,
        "truncated": False,
    }
    facts = _build_facts(result, None)
    assert "20. id=19" in facts
    assert "21. " not in facts


def test_build_facts_uses_row_count_not_len_rows():
    result = {"columns": ["id"], "rows": [[1], [2]], "row_count": 200, "truncated": True}
    facts = _build_facts(result, None)
    assert "行数：200" in facts
    assert "行数：2\n" not in facts


# ---------- _clean ----------

@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("普通回答", "普通回答"),
        ("  前后空格  ", "前后空格"),
        ("```\n回答正文\n```", "回答正文"),
        ("```markdown\n回答正文\n```", "回答正文"),
        ("", "查询结果如下"),
        ("   ", "查询结果如下"),
        ("```\n```", "查询结果如下"),
        ("```", "查询结果如下"),
    ],
)
def test_clean(raw, expected):
    assert _clean(raw) == expected


def test_clean_never_empty():
    for raw in ["", "   ", "```", "```\n```"]:
        assert _clean(raw) != ""


# ---------- explain ----------

class FakeClient:
    """只实现 chat，并记录收到的 messages。"""

    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.calls = 0
        self.last_messages = None

    async def chat(self, messages, temperature=0.0):
        self.calls += 1
        self.last_messages = messages
        if self.error is not None:
            raise self.error
        return self.reply


def test_explain_returns_cleaned_answer():
    client = FakeClient("```\n共查到 2 条订单。\n```")
    answer = asyncio.run(
        explain("查订单", "SELECT id FROM orders", OK_RESULT, None, client)
    )
    assert answer == "共查到 2 条订单。"
    assert client.calls == 1


def test_explain_puts_facts_into_messages():
    client = FakeClient("共查到 2 条订单。")
    asyncio.run(explain("查订单", "SELECT id FROM orders", OK_RESULT, None, client))
    messages = client.last_messages
    assert messages[0]["role"] == "system"
    user_content = messages[1]["content"]
    assert "查订单" in user_content
    assert "SELECT id FROM orders" in user_content
    assert "行数：2" in user_content


def test_explain_passes_attribution_to_facts():
    client = FakeClient("没有匹配数据。")
    attribution = {"cause": "condition_too_strict", "detail": "表 orders 至少有 5 行", "relaxed_sql": None}
    asyncio.run(
        explain(
            "查订单",
            "SELECT id FROM orders WHERE 1=0",
            {"columns": ["id"], "rows": [], "row_count": 0, "truncated": False},
            attribution,
            client,
        )
    )
    assert "condition_too_strict" in client.last_messages[1]["content"]


def test_explain_propagates_llm_error():
    client = FakeClient(error=LLMError("timeout"))
    with pytest.raises(LLMError):
        asyncio.run(explain("查订单", "SELECT 1", OK_RESULT, None, client))


def test_explain_empty_reply_falls_back():
    client = FakeClient("   ")
    answer = asyncio.run(explain("查订单", "SELECT 1", OK_RESULT, None, client))
    assert answer != ""
