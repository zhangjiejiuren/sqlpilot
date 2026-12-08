"""generator 测试：_extract_sql 纯函数；generate 用假客户端，不花钱不联网。"""

import asyncio

import pytest

from app.core.llm import LLMError
from app.services.generator import GeneratorError, _extract_sql, generate


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("SELECT * FROM orders", "SELECT * FROM orders"),
        ("SELECT id\nFROM orders\nWHERE id > 1", "SELECT id\nFROM orders\nWHERE id > 1"),
        ("这是 SQL：\nSELECT id FROM users", "SELECT id FROM users"),
        ("```sql\nSELECT 1\n```", "SELECT 1"),
        ("说明\n```sql\nselect id\nfrom orders\n```\n谢谢", "select id\nfrom orders"),
        ("```json\n{\"a\": 1}\n```", ""),
        ("抱歉，我无法回答", ""),
        ("SQL 语句如下：\nselect 1", "select 1"),
        ("WITH t AS (SELECT 1) SELECT * FROM t", "WITH t AS (SELECT 1) SELECT * FROM t"),
        ("", ""),
        ("   ", ""),
    ],
)
def test_extract_sql(raw, expected):
    result = _extract_sql(raw)
    assert result == expected
    assert isinstance(result, str)


class FakeClient:
    """只实现 chat，用来替代真实 LLMClient。"""

    def __init__(self, reply=None, error=None):
        self.reply = reply
        self.error = error
        self.calls = 0

    async def chat(self, messages, temperature=0.0):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.reply


def test_generate_cleans_fenced_sql():
    client = FakeClient('```sql\nSELECT id FROM orders\n```')
    sql = asyncio.run(generate([{"role": "user", "content": "x"}], client=client))
    assert sql == "SELECT id FROM orders"
    assert client.calls == 1


def test_generate_raises_when_not_sql():
    client = FakeClient("抱歉，我无法回答")
    with pytest.raises(GeneratorError):
        asyncio.run(generate([{"role": "user", "content": "x"}], client=client))


def test_generate_propagates_llm_error():
    client = FakeClient(error=LLMError("timeout"))
    with pytest.raises(LLMError):
        asyncio.run(generate([{"role": "user", "content": "x"}], client=client))


def test_generate_keeps_multi_statement_for_guard():
    client = FakeClient("select 1;\ndelete from orders")
    sql = asyncio.run(generate([{"role": "user", "content": "x"}], client=client))
    assert sql.startswith("select 1")
    assert "delete" in sql
