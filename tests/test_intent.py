"""intent 路由测试：规则 + 假客户端，不联网。"""

import asyncio

import pytest

from app.core.llm import LLMError
from app.services.intent import check_intent


class FakeClient:
    """记录是否被调用；按需返回 JSON 或抛 LLMError。"""

    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = 0

    async def json(self, messages, temperature=0.0):
        self.calls += 1
        if self.error:
            raise self.error
        return self.payload


def _run(question, client):
    return asyncio.run(check_intent(question, client))


@pytest.mark.parametrize(
    ("question", "route"),
    [
        ("你好", "chitchat"),
        ("你好，你好", "chitchat"),
        ("hi", "chitchat"),
        ("!!!", "chitchat"),
        ("   ", "chitchat"),
        ("我是谁", "identity"),
        ("我是哪一个用户", "identity"),
        ("我的账号是什么", "identity"),
        ("我的权限是什么", "identity"),
        ("whoami", "identity"),
    ],
)
def test_rule_routes_without_model_call(question, route):
    client = FakeClient(payload={"route": "data"})
    result = _run(question, client)
    assert result["route"] == route
    assert client.calls == 0


def test_llm_routes_data():
    client = FakeClient(payload={"route": "data", "confidence": 0.92, "reason": "数据问题"})
    result = _run("上个月各品类销售额", client)
    assert result["route"] == "data"
    assert result["confidence"] == 0.92
    assert client.calls == 1


def test_llm_routes_unclear():
    client = FakeClient(payload={"route": "unclear", "confidence": 0.8, "reason": "超出范围"})
    assert _run("昨天天气怎么样", client)["route"] == "unclear"


def test_invalid_route_falls_back_to_data():
    client = FakeClient(payload={"route": "unknown"})
    assert _run("订单数", client)["route"] == "data"


def test_llm_error_falls_back_to_data():
    client = FakeClient(error=LLMError("模型不可用"))
    result = _run("上个月订单数", client)
    assert result["route"] == "data"
    assert result["confidence"] == 0.0


def test_bad_confidence_defaults():
    client = FakeClient(payload={"route": "data", "confidence": "high"})
    assert _run("订单数", client)["confidence"] == 0.5
