"""orchestrator 测试：假客户端 + 假执行函数 + 假 Session，不连库、不联网。"""

import asyncio
import json
from types import SimpleNamespace

import pytest

from app.agent.orchestrator import Orchestrator
from app.core.llm import LLMError
from app.models.schema_doc import SchemaDoc
from app.models.session import ChatSession, Execution, Turn
from app.models.user import User

DOCS = [
    SchemaDoc(table_name="orders", column_name="id", dtype="int"),
    SchemaDoc(table_name="orders", column_name="amount", dtype="decimal"),
]

OK_RESULT = {
    "ok": True,
    "columns": ["cnt"],
    "rows": [[2]],
    "row_count": 1,
    "elapsed_ms": 5,
    "truncated": False,
    "error_raw": None,
}
EMPTY_RESULT = dict(OK_RESULT, rows=[], row_count=0)
FAIL_RESULT = {
    "ok": False,
    "columns": [],
    "rows": [],
    "row_count": 0,
    "elapsed_ms": 3,
    "truncated": False,
    "error_raw": "(1146, \"Table 'orders2' doesn't exist\")",
}

SQL_OK = "SELECT COUNT(*) FROM orders"


class FakeClient:
    """按顺序返回 chat 结果；json 固定选 orders。"""

    def __init__(self, replies):
        self.replies = list(replies)

    async def chat(self, messages, temperature=0.0):
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    async def json(self, messages, temperature=0.0):
        return {"tables": ["orders"]}


class FakeDB:
    """记录 ORM 对象；refresh 模拟自增主键。"""

    def __init__(self):
        self.rows = []
        self._next_id = 0

    def add(self, obj):
        self.rows.append(obj)

    def commit(self):
        pass

    def refresh(self, obj):
        self._next_id += 1
        obj.id = self._next_id

    def rollback(self):
        pass

    def get(self, model, ident):
        for row in self.rows:
            if isinstance(row, model) and getattr(row, "id", None) == ident:
                return row
        return None


def seq_runner(results):
    """按顺序返回执行结果，并记录收到的 SQL。"""
    iterator = iter(results)
    calls = []

    def run_sql(sql, max_rows=None, timeout_ms=None):
        calls.append(sql)
        return next(iterator)

    return run_sql, calls


def collect(orch):
    async def _collect():
        return [json.loads(frame[6:]) async for frame in orch.run("q", 1, "guest", "s-1")]

    return asyncio.run(_collect())


def event_names(events):
    return [evt["event"] for evt in events]


@pytest.fixture(autouse=True)
def fake_env(monkeypatch):
    monkeypatch.setattr("app.services.retriever.load_docs", lambda db: DOCS)
    monkeypatch.setattr(
        "app.agent.orchestrator.get_settings",
        lambda: SimpleNamespace(max_attempts=3),
    )


def make_orch(replies, results, diagnose=None, db=None, intent=None):
    run_sql, calls = seq_runner(results)
    kwargs = {
        "db": db or FakeDB(),
        "client": FakeClient(replies),
        "run_sql": run_sql,
    }
    if diagnose is not None:
        kwargs["diagnose_fn"] = diagnose
    if intent is not None:
        kwargs["intent_fn"] = intent
    return Orchestrator(**kwargs), calls


# ---------- 意图判断 ----------


def test_irrelevant_question_returns_final_without_recall():
    db = FakeDB()

    async def intent_fn(question, client=None):
        return {"route": "chitchat", "confidence": 1.0, "reason": "问候"}

    orch, _ = make_orch([], [], db=db, intent=intent_fn)
    events = collect(orch)

    assert event_names(events) == ["final"]
    assert "问数" in events[0]["answer"]
    assert not any(isinstance(row, Turn) for row in db.rows)


@pytest.mark.parametrize(
    ("route", "keyword"),
    [
        ("identity", "角色"),
        ("meta", "orders"),
        ("unclear", "可以试试"),
        ("chitchat", "问数助手"),
    ],
)
def test_non_data_route_returns_final(route, keyword):
    async def intent_fn(question, client=None, _route=route):
        return {"route": _route, "confidence": 1.0, "reason": ""}

    orch, _ = make_orch([], [], intent=intent_fn)
    events = collect(orch)

    assert event_names(events) == ["final"]
    assert keyword in events[0]["answer"]


def test_identity_route_uses_username():
    db = FakeDB()
    user = User(username="guest01", password_hash="x", role="guest")
    user.id = 1
    db.rows.append(user)

    async def intent_fn(question, client=None):
        return {"route": "identity", "confidence": 1.0, "reason": ""}

    orch, _ = make_orch([], [], db=db, intent=intent_fn)
    events = collect(orch)

    assert "guest01" in events[0]["answer"]


# ---------- 正常路径 ----------


def test_happy_path_event_order():
    orch, _ = make_orch([SQL_OK, "共 2 条订单"], [OK_RESULT])
    events = collect(orch)

    assert event_names(events) == [
        "schema_recalled",
        "sql_generated",
        "sql_validated",
        "sql_executed",
        "final",
    ]
    assert events[0]["tables"] == ["orders"]
    assert events[0]["columns"] == 2
    assert events[1]["attempt"] == 1
    assert events[2]["passed"] is True
    assert events[4]["answer"] == "共 2 条订单"
    assert events[4]["attempts"] == 1


def test_execute_uses_sql_with_limit():
    orch, calls = make_orch([SQL_OK, "回答"], [OK_RESULT])
    collect(orch)

    assert len(calls) == 1
    assert "LIMIT" in calls[0].upper()


# ---------- 重试路径 ----------


def test_validation_failure_then_retry():
    # guard 失败（危险函数）可以回喂重写；权限失败是另一条分支
    orch, _ = make_orch(
        ["SELECT SLEEP(5)", SQL_OK, "回答"],
        [OK_RESULT],
    )
    events = collect(orch)

    assert event_names(events) == [
        "schema_recalled",
        "sql_generated",
        "sql_validated",
        "sql_generated",
        "sql_validated",
        "sql_executed",
        "final",
    ]
    assert events[2]["passed"] is False
    assert events[3]["attempt"] == 2


def test_permission_denied_terminates_without_retry():
    # guest 看不到 users：校验失败后直接 final，不再生成第二条 SQL
    orch, calls = make_orch(["SELECT id FROM users"], [])
    events = collect(orch)

    assert event_names(events) == [
        "schema_recalled",
        "sql_generated",
        "sql_validated",
        "final",
    ]
    assert events[2]["passed"] is False
    assert "无权" in events[3]["answer"]
    assert calls == []


def test_session_owned_by_another_user_is_rejected():
    # 前端换账号后没换 session_id：不能把新 Turn 写进别人的会话
    db = FakeDB()
    db.rows.append(ChatSession(id="s-1", user_id=2, title="别人的会话"))

    orch, _ = make_orch([], [], db=db)
    events = collect(orch)

    assert event_names(events) == ["final"]
    assert "新对话" in events[0]["answer"]
    assert not any(isinstance(row, Turn) for row in db.rows)


def test_unanswerable_question_returns_clarification(monkeypatch):
    # 路由判成 data，但召回明确说没有可用表：不生成 SQL，直接澄清
    async def empty_recall(question, docs, client=None):
        return {"tables": [], "columns": [], "schema_text": ""}

    monkeypatch.setattr("app.agent.orchestrator.retriever.recall", empty_recall)
    orch, _ = make_orch([], [])
    events = collect(orch)

    assert event_names(events) == ["final"]
    assert "找不到" in events[0]["answer"]


def test_execution_failure_then_retry():
    orch, _ = make_orch(
        [SQL_OK, SQL_OK, "回答"],
        [FAIL_RESULT, OK_RESULT],
    )
    events = collect(orch)

    assert event_names(events) == [
        "schema_recalled",
        "sql_generated",
        "sql_validated",
        "sql_failed",
        "sql_generated",
        "sql_validated",
        "sql_executed",
        "final",
    ]
    assert events[3]["attempt"] == 1
    assert events[4]["attempt"] == 2
    assert events[-1]["attempts"] == 2


def test_empty_result_retries_then_success(monkeypatch):
    captured = {}

    async def fake_explain(question, sql, result, attribution=None, client=None):
        captured["attribution"] = attribution
        return "放宽后查到 2 条"

    monkeypatch.setattr("app.agent.orchestrator.explain", fake_explain)

    orch, _ = make_orch(
        [SQL_OK, SQL_OK, "回答"],
        [EMPTY_RESULT, OK_RESULT],
        diagnose=lambda *args, **kwargs: {
            "cause": "condition_too_strict",
            "detail": "表 orders 至少有 5 行",
            "relaxed_sql": "SELECT * FROM orders",
        },
    )
    events = collect(orch)

    assert event_names(events) == [
        "schema_recalled",
        "sql_generated",
        "sql_validated",
        "sql_executed",
        "empty_attributed",
        "sql_generated",
        "sql_validated",
        "sql_executed",
        "final",
    ]
    assert events[4]["cause"] == "condition_too_strict"
    # 第二轮成功时不能再带着上一轮的归因
    assert captured["attribution"] is None
    assert events[-1]["answer"] == "放宽后查到 2 条"


def test_exhausted_attempts_emit_error():
    orch, _ = make_orch([SQL_OK, SQL_OK, SQL_OK], [FAIL_RESULT] * 3)
    events = collect(orch)

    assert event_names(events)[-1] == "error"
    assert "final" not in event_names(events)
    assert event_names(events).count("sql_failed") == 3


# ---------- 降级 ----------


def test_explain_failure_degrades_to_final():
    orch, _ = make_orch(
        [SQL_OK, LLMError("explain boom")],
        [OK_RESULT],
    )
    events = collect(orch)

    assert event_names(events)[-1] == "final"
    assert "error" not in event_names(events)
    assert events[-1]["answer"]


def test_generate_llm_error_emits_error():
    orch, _ = make_orch([LLMError("model down")], [OK_RESULT])
    events = collect(orch)

    assert event_names(events) == ["schema_recalled", "error"]


def test_generator_error_retries_and_hits_exhausted(monkeypatch):
    monkeypatch.setattr(
        "app.agent.orchestrator.generate",
        _raise_generator_error,
    )
    orch, _ = make_orch(["", "", ""], [OK_RESULT])
    events = collect(orch)

    # 生成失败不发事件，三次用尽后只推 error
    assert event_names(events) == ["schema_recalled", "error"]


async def _raise_generator_error(messages, client=None):
    from app.services.generator import GeneratorError

    raise GeneratorError("no sql")


# ---------- 落库 ----------


def test_persist_turn_and_executions():
    db = FakeDB()
    orch, _ = make_orch(
        ["SELECT SLEEP(5)", SQL_OK, "回答"],
        [OK_RESULT],
        db=db,
    )
    collect(orch)

    turns = [row for row in db.rows if isinstance(row, Turn)]
    executions = [row for row in db.rows if isinstance(row, Execution)]

    assert len(turns) == 1
    assert turns[0].question == "q"
    assert turns[0].answer == "回答"
    assert turns[0].attempts == 2
    assert len(executions) >= 3          # generate / guard(blocked) / generate / guard / execute

    blocked = [row for row in executions if row.status == "blocked"]
    assert len(blocked) == 1
