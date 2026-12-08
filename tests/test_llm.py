"""llm 测试：_strip_fence 是纯函数；json 用假 chat 验证，不依赖网络和 api_key。"""

import asyncio
import json

import pytest

from app.core.llm import LLMClient, LLMError


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("```json\n{\"a\": 1}\n```", '{"a": 1}'),
        ("```\n{}\n```", "{}"),
        ('{"a": 1}', '{"a": 1}'),
        ("```json\n{}", "{}"),
        ("```", ""),
        ("   ", ""),
        ("```json\n  {\"a\":1}  \n```", '{"a":1}'),
    ],
)
def test_strip_fence(raw, expected):
    result = LLMClient._strip_fence(raw)
    assert result == expected
    assert isinstance(result, str)


def test_strip_fence_never_returns_non_str():
    assert LLMClient._strip_fence(None or "") == ""


def _fake_chat(reply: str):
    async def chat(self, messages, temperature=0.0):
        return reply

    return chat


def test_json_parses_fenced_dict(monkeypatch):
    monkeypatch.setattr(LLMClient, "chat", _fake_chat('```json\n{"tables": ["orders"]}\n```'))
    data = asyncio.run(LLMClient(api_key="test").json([{"role": "user", "content": "x"}]))
    assert data == {"tables": ["orders"]}


def test_json_parses_plain_dict(monkeypatch):
    monkeypatch.setattr(LLMClient, "chat", _fake_chat('{"cause": "no_data"}'))
    data = asyncio.run(LLMClient(api_key="test").json([{"role": "user", "content": "x"}]))
    assert data == {"cause": "no_data"}


def test_json_rejects_invalid_json(monkeypatch):
    monkeypatch.setattr(LLMClient, "chat", _fake_chat("这不是 JSON"))
    with pytest.raises(LLMError):
        asyncio.run(LLMClient(api_key="test").json([{"role": "user", "content": "x"}]))


def test_json_rejects_non_dict_top_level(monkeypatch):
    monkeypatch.setattr(LLMClient, "chat", _fake_chat("[1, 2, 3]"))
    with pytest.raises(LLMError):
        asyncio.run(LLMClient(api_key="test").json([{"role": "user", "content": "x"}]))


def test_chat_requires_api_key():
    client = LLMClient(api_key="")
    with pytest.raises(LLMError):
        asyncio.run(client.chat([{"role": "user", "content": "x"}]))


def test_json_output_is_json_serializable(monkeypatch):
    monkeypatch.setattr(LLMClient, "chat", _fake_chat('{"tables": ["orders"], "n": 3}'))
    data = asyncio.run(LLMClient(api_key="test").json([{"role": "user", "content": "x"}]))
    json.dumps(data)
