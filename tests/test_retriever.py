"""retriever 测试：纯函数 + 注入假 load_docs / 假 client，不依赖数据库和网络。"""

import asyncio

import pytest

from app.core.llm import LLMError
from app.models.schema_doc import SchemaDoc
from app.services import retriever


def _doc(table: str, column: str, dtype: str = "varchar", comment=None, samples=None) -> SchemaDoc:
    return SchemaDoc(
        table_name=table,
        column_name=column,
        dtype=dtype,
        column_comment=comment,
        samples=samples,
    )


DOCS = [
    _doc("orders", "id", "bigint", "订单 ID", ["1"]),
    _doc("orders", "amount", "decimal", "订单金额"),
    _doc("users", "id", "bigint", "用户 ID"),
    _doc("users", "name", "varchar", "用户名", ["张三"]),
]


class FakeClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    async def json(self, messages, temperature=0.0):
        self.calls.append(messages)
        if self.error is not None:
            raise self.error
        return self.payload


# ---------- build_schema_text ----------


def test_schema_text_filters_tables():
    text = retriever.build_schema_text(DOCS, ["orders"])
    assert "表 orders：" in text
    assert "users" not in text
    assert "id bigint -- 订单 ID" in text
    assert "--示例:1" in text or "示例" in text


def test_schema_text_all_when_none_or_empty():
    all_none = retriever.build_schema_text(DOCS)
    all_empty = retriever.build_schema_text(DOCS, [])
    assert "表 orders：" in all_none and "表 users：" in all_none
    assert all_none == all_empty


def test_schema_text_unknown_table_is_ignored():
    assert retriever.build_schema_text(DOCS, ["no_such_table"]) == ""


def test_schema_text_stable_between_calls():
    assert retriever.build_schema_text(DOCS, ["orders"]) == retriever.build_schema_text(DOCS, ["orders"])


# ---------- recall ----------


def test_recall_uses_model_selection():
    client = FakeClient({"tables": ["orders"]})
    result = __import__("asyncio").run(retriever.recall("订单金额", DOCS, client=client))

    assert result["tables"] == ["orders"]
    assert "amount" in result["columns"]
    assert "name" not in result["columns"]
    assert "表 orders：" in result["schema_text"]
    # messages 必须是 OpenAI 格式
    assert client.calls[0][0]["role"] == "system"
    assert client.calls[0][1]["role"] == "user"
    assert "候选表" in client.calls[0][1]["content"]


def test_recall_filters_unknown_tables():
    client = FakeClient({"tables": ["orders", "orders2"]})
    result = __import__("asyncio").run(retriever.recall("订单", DOCS, client=client))
    assert result["tables"] == ["orders"]


def test_recall_empty_selection_falls_back_to_all():
    client = FakeClient({"tables": []})
    result = __import__("asyncio").run(retriever.recall("随便问问", DOCS, client=client))
    assert set(result["tables"]) == {"orders", "users"}


def test_recall_llm_error_falls_back_to_all():
    client = FakeClient(error=LLMError("boom"))
    result = __import__("asyncio").run(retriever.recall("订单", DOCS, client=client))
    assert set(result["tables"]) == {"orders", "users"}
    assert "表 orders：" in result["schema_text"]


def test_recall_relevant_false_returns_empty():
    # 模型明确说现有表回答不了：返回空表，交给 orchestrator 澄清
    client = FakeClient({"tables": [], "relevant": False})
    result = asyncio.run(retriever.recall("昨天天气怎么样", DOCS, client=client))
    assert result["tables"] == []
    assert result["columns"] == []
    assert result["schema_text"] == ""


def test_recall_relevant_false_but_tables_kept():
    # 给了可用表就以表为准，relevant 不覆盖明确选中的表
    client = FakeClient({"tables": ["orders"], "relevant": False})
    result = asyncio.run(retriever.recall("订单金额", DOCS, client=client))
    assert result["tables"] == ["orders"]


# ---------- 真实数据库（连不上就跳过） ----------


def test_load_docs_real_db():
    try:
        from app.core.db import MetaSessionLocal

        db = MetaSessionLocal()
    except Exception:
        pytest.skip("元数据库不可用")

    try:
        docs = retriever.load_docs(db)
    except Exception as exc:  # noqa: BLE001 - 环境问题统一跳过
        pytest.skip(f"元数据库不可用: {exc}")
    finally:
        db.close()

    assert docs
    assert all(isinstance(d, SchemaDoc) for d in docs)
