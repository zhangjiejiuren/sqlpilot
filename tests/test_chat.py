"""chat 接口测试：TestClient + 假依赖 + 假 Orchestrator.run，不连库、不联网。"""

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agent import events
from app.api.v1 import chat
from app.deps import current_user, get_db
from app.main import app

FAKE_USER = SimpleNamespace(id=1, role="guest", username="tester")
URL = "/api/v1/chat/stream"


def parse_frames(body: str) -> list[dict]:
    """把 SSE 正文切成事件列表。"""
    frames = []
    for chunk in body.split("\n\n"):
        if not chunk.startswith("data: "):
            continue
        frames.append(json.loads(chunk[6:]))
    return frames


@pytest.fixture
def client(monkeypatch):
    """覆盖鉴权与数据库依赖，并让 run 产出固定三帧。"""

    async def fake_run(self, question, user_id, role, session_id):
        yield events.encode(events.schema_recalled(["orders"], 2))
        yield events.encode(events.sql_generated(1, "SELECT 1"))
        yield events.encode(events.final("回答", 1, 10))

    monkeypatch.setattr(chat.Orchestrator, "run", fake_run)
    app.dependency_overrides[current_user] = lambda: FAKE_USER
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def test_stream_returns_sse_frames(client):
    resp = client.post(URL, json={"question": "有多少订单", "session_id": "s-1"})

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")

    frames = parse_frames(resp.text)
    assert [frame["event"] for frame in frames] == [
        "schema_recalled",
        "sql_generated",
        "final",
    ]
    assert frames[0]["tables"] == ["orders"]
    assert frames[0]["columns"] == 2
    assert frames[2]["answer"] == "回答"


def test_stream_response_ends_with_blank_line(client):
    resp = client.post(URL, json={"question": "q", "session_id": "s-1"})

    assert resp.text.endswith("\n\n")
    assert resp.text.count("data: ") == 3


def test_missing_token_returns_401(monkeypatch):
    async def fake_run(self, *args):
        yield events.encode(events.error("never"))

    monkeypatch.setattr(chat.Orchestrator, "run", fake_run)
    # 只覆盖数据库，保留真实 current_user 来触发 401
    app.dependency_overrides[get_db] = lambda: None
    try:
        with TestClient(app) as test_client:
            resp = test_client.post(URL, json={"question": "q", "session_id": "s-1"})
    finally:
        app.dependency_overrides.clear()

    assert resp.status_code == 401


def test_invalid_body_returns_422(client):
    resp = client.post(URL, json={"question": "", "session_id": "s-1"})

    assert resp.status_code == 422


def test_orchestrator_exception_yields_error_frame(monkeypatch, client):
    async def boom_run(self, *args):
        yield events.encode(events.sql_generated(1, "SELECT 1"))
        raise ValueError("模拟内部错误")

    monkeypatch.setattr(chat.Orchestrator, "run", boom_run)

    resp = client.post(URL, json={"question": "q", "session_id": "s-1"})

    assert resp.status_code == 200
    frames = parse_frames(resp.text)
    assert frames[0]["event"] == "sql_generated"
    assert frames[-1]["event"] == "error"
    assert frames[-1]["message"] == "服务异常，请稍后重试"


def test_events_pass_role_and_session(monkeypatch, client):
    captured = {}

    async def record_run(self, question, user_id, role, session_id):
        captured.update(
            question=question, user_id=user_id, role=role, session_id=session_id
        )
        yield events.encode(events.final("ok", 1, 1))

    monkeypatch.setattr(chat.Orchestrator, "run", record_run)

    client.post(URL, json={"question": "订单", "session_id": "s-9"})

    assert captured == {
        "question": "订单",
        "user_id": 1,
        "role": "guest",
        "session_id": "s-9",
    }
