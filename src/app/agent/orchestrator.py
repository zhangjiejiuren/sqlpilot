

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.agent import events
from app.agent.prompts import build_sql_prompt
from app.agent.state import TurnState
from app.config import get_settings
from app.core.llm import LLMClient, LLMError
from app.services import permission, retriever
from app.services.attribution import diagnose
from app.services.explainer import explain
from app.services.executor import execute
from app.services.generator import GeneratorError, generate
from app.services.guard import GuardError, validate
from app.services.intent import check_intent
from app.services.repair import build_feedback, classify
from app.models.session import Execution, Turn,ChatSession
from app.models.user import User
# SQL 生成的系统提示。
# 临时放在编排层：generator 不 import 它，不产生反向依赖；
# 后续建 services/prompts.py 时整体迁移过去（见 decisions Q88）。
SQL_SYSTEM = """你是一个严谨的 MySQL 查询生成器。
规则：
1. 只输出一条 SELECT 或 WITH 语句，不要解释、不要代码块围栏
2. 只能使用给定 schema 里的表和字段，不得编造
3. 不要使用 SELECT *
4. 不要写 DDL / DML / 存储过程
5. 需要限制行数时用 LIMIT
"""

# 非问数分支的固定回答；用 final 推送而不是 error：这是引导，不是系统故障
CHITCHAT_REPLY = (
    "我是 DataPilot 问数助手，只能回答和业务数据相关的问题。"
    "你可以问我：上个月各品类销售额、最近 30 天退款率最高的商品、近半年新增用户的首单转化率等。"
)

UNCLEAR_REPLY = (
    "我不太确定你想问哪方面的数据。可以试试：\n"
    "· 上个月各品类销售额是多少\n"
    "· 最近 30 天各品类退款率\n"
    "· 近半年新增用户的首单转化率"
)

# 路由判成 data，但召回发现现有表回答不了
NO_RELEVANT_TABLE_REPLY = (
    "我在现有数据里找不到能回答这个问题的表。可以试试：\n"
    "· 上个月各品类销售额是多少\n"
    "· 最近 30 天各品类退款率\n"
    "· 各城市注册用户数排名"
)

# 前端复用了别的账号的 session_id（例如切换账号没换 id）
SESSION_MISMATCH_REPLY = "这个会话属于其他账号，请点左侧「新对话」后重新提问。"


class Orchestrator:


    def __init__(
        self,
        db: Session,
        client: LLMClient | None = None,
        run_sql=execute,
        diagnose_fn=diagnose,
        intent_fn=check_intent,
    ) -> None:

        self.db = db
        self.client = client
        self.run_sql = run_sql
        self.diagnose_fn = diagnose_fn
        self.intent_fn = intent_fn

    async def run(
        self,
        question: str,
        user_id: int,
        role: str,
        session_id: str,
    ) -> AsyncIterator[str]:

        state = TurnState(
            question=question,
            user_id=user_id,
            role=role,
            session_id=session_id,
        )
        settings = get_settings()

        turn_id: int | None = None
        try:
            intent = await self.intent_fn(state.question, self.client)
            route = intent.get("route", "data")
            if route != "data":
                state.answer = await self._route_reply(state, route)
                yield events.encode(events.final(state.answer, 0, state.elapsed_ms()))
                return

            if not self._ensure_session(state):
                state.answer = SESSION_MISMATCH_REPLY
                yield events.encode(events.final(state.answer, 0, state.elapsed_ms()))
                return
            turn_id=self._persist_turn(state)
            recalled = await self._recall(state)
            state.tables=recalled["tables"]
            state.column_count=len(recalled["columns"])
            state.schema_text=recalled["schema_text"]
            if not state.tables:
                state.answer = NO_RELEVANT_TABLE_REPLY
                yield events.encode(events.final(state.answer, 0, state.elapsed_ms()))
                return
            yield events.encode(events.schema_recalled(state.tables,state.column_count))


            feed_back=None
            while state.attempt <= settings.max_attempts:
                state.attribution=None
                state.result = None
                try:
                    state.sql=await self._generate(state,feed_back)
                except GeneratorError as exc:
                    feed_back="上一次没有输出可执行的 SQL，请只输出一条 SELECT 语句。"
                    state.attempt=state.attempt+1
                    continue
                yield events.encode(events.sql_generated(state.attempt, state.sql))
                self._persist_execution(turn_id, state, "generate","ok")
                
                the_seconde_verdict=self._validate(state)
                if the_seconde_verdict["ok"]==False:
                    yield events.encode(events.sql_validated(state.attempt, False,the_seconde_verdict["reason"],the_seconde_verdict["limit_applied"],))
                    self._persist_execution(turn_id, state, "guard", "blocked")
                    if the_seconde_verdict["kind"] == "permission":
                        state.answer = f"当前角色无权查看相关数据：{the_seconde_verdict['reason']}。请换一个问题，或联系管理员申请权限。"
                        yield events.encode(events.final(state.answer, state.attempt, state.elapsed_ms()))
                        return
                    feed_back=f"上一次的 SQL 未通过安全校验，原因：{the_seconde_verdict['reason']}，请重新输出一条 SELECT 语句。"
                    state.attempt=state.attempt+1
                    continue
                state.sql=the_seconde_verdict["sql"]
                self._persist_execution(turn_id, state, "guard", "ok") 
                yield events.encode(events.sql_validated(state.attempt,the_seconde_verdict["ok"],the_seconde_verdict["reason"],the_seconde_verdict["limit_applied"]))

                result_dict=await self._execute(state, state.sql)
                if result_dict["ok"]==False:
                    this_error_type=classify(result_dict["error_raw"])
                    state.add_error(state.attempt,result_dict["error_raw"],this_error_type)
                    feed_back=build_feedback(result_dict["error_raw"],this_error_type)
                    self._persist_execution(turn_id, state, "execute", "error")
                    yield events.encode(events.sql_failed(state.attempt,result_dict["error_raw"],this_error_type))
                    state.attempt=state.attempt+1
                    continue
                state.result=result_dict
                self._persist_execution(turn_id, state, "execute", "ok")
                yield events.encode(events.sql_executed(state.attempt,result_dict["columns"],result_dict["rows"],result_dict["elapsed_ms"],result_dict["truncated"]) )

                if result_dict["row_count"]==0:
                    state.attribution=await self._attribute(state)
                    relaxed = state.attribution["cause"] == "condition_too_strict"
                    self._persist_execution(turn_id, state, "attribute", "empty")
                    yield events.encode(events.empty_attributed(state.attribution["cause"],state.attribution["detail"],relaxed))
                    cause = state.attribution["cause"]
                    if cause == "no_data":
                        state.answer = f"没有查到数据：{state.attribution['detail']}。"
                        yield events.encode(events.final(state.answer, state.attempt, state.elapsed_ms()))
                        return
                    feed_back = (
                        "上一次查询返回 0 行，条件可能太严，请根据用户原问题适当放宽后重新生成。"
                        if cause == "condition_too_strict"
                        else "上一次查询返回 0 行，诊断后仍无法确定原因，请检查过滤条件是否与问题一致。"
                    )
                    state.attempt += 1
                    continue

                try: 
                    state.answer=await self._explain(state)
                except LLMError:
                     state.answer = "查询已完成，结果见上方表格。"
                yield events.encode(events.final(state.answer, state.attempt, state.elapsed_ms()))
                return

            state.attempt = settings.max_attempts
            yield events.encode(events.error("多次尝试仍未生成可执行的结果"))
        except LLMError as exc:
            yield events.encode(events.error(f"模型调用失败：{exc}"))
        finally:
            self._finish_turn(turn_id, state)

    async def _route_reply(self, state: TurnState, route: str) -> str:

        if route == "identity":
            return self._identity_reply(state)
        if route == "meta":
            return await self._meta_reply(state)
        if route == "unclear":
            return UNCLEAR_REPLY
        return CHITCHAT_REPLY

    def _identity_reply(self, state: TurnState) -> str:

        username = None
        if self.db is not None:
            try:
                user = self.db.get(User, state.user_id)
                if user is not None:
                    username = user.username
            except SQLAlchemyError:
                username = None
        who = f"你的登录账号是 {username}" if username else f"你的用户 ID 是 {state.user_id}"
        return f"{who}，角色是 {state.role}。我只能访问业务数据，看不到密码等信息。"

    async def _meta_reply(self, state: TurnState) -> str:

        if self.db is None:
            return "当前无法读取表结构。"
        try:
            docs = await asyncio.to_thread(retriever.load_docs, self.db)
        except SQLAlchemyError:
            return "读取表结构失败，请稍后重试。"
        docs = permission.filter_schema(docs, state.role)
        counts: dict[str, int] = {}
        for doc in docs:
            counts[doc.table_name] = counts.get(doc.table_name, 0) + 1
        if not counts:
            return "当前角色没有可查看的表。"
        tables = "、".join(f"{name}（{count} 个字段）" for name, count in counts.items())
        return f"当前角色可以查看这些表：{tables}。直接问数据或口径即可。"

    async def _recall(self, state: TurnState) -> dict[str, Any]:

        docs=await asyncio.to_thread(retriever.load_docs, self.db)
        docs=permission.filter_schema(docs, state.role)
        return await retriever.recall(state.question, docs, self.client)

    async def _generate(self, state: TurnState, feedback: str | None) -> str:

        messages = build_sql_prompt(
            state.question,
            state.schema_text,
            SQL_SYSTEM,
            feedback,
        )
        return await generate(messages, self.client)

    def _validate(self, state: TurnState) -> dict[str, Any]:

        verdict=validate(state.sql)
        if not verdict.get("ok"):
            return {"ok": False, "sql": verdict["sql"], "reason": verdict.get("reason"), "limit_applied": verdict.get("limit_applied"), "kind": "guard"}
        sql_verdict=permission.check_sql_permission(verdict["node"], state.role)
        if not sql_verdict.get("ok"):
            return {"ok": False, "sql": verdict["sql"], "reason": sql_verdict.get("reason"), "limit_applied": verdict.get("limit_applied"), "kind": "permission"}
        return  {"ok": True, "sql": verdict["sql"], "reason": "", "limit_applied": verdict.get("limit_applied"), "kind": None}

    async def _execute(self, state: TurnState, sql: str) -> dict[str, Any]:

        return await asyncio.to_thread(self.run_sql, sql)

    async def _attribute(self, state: TurnState) -> dict[str, Any]:

        columns = state.result["columns"]
        return await asyncio.to_thread(
               self.diagnose_fn, state.question, state.sql, columns, self.run_sql
           )
        

    async def _explain(self, state: TurnState) -> str:

        return await explain(
            state.question, state.sql, state.result, state.attribution, self.client
        )

    def _persist_turn(self, state: TurnState) -> int | None:

        if self.db is None:
            return None

        turn = Turn(
            session_id=state.session_id,
            question=state.question,
            answer="",
            attempts=0,
            elapsed_ms=0,
        )
        try:
            self.db.add(turn)
            self.db.commit()
            self.db.refresh(turn)
            return turn.id
        except SQLAlchemyError:
            self.db.rollback()
            return None

    def _finish_turn(self, turn_id: int | None, state: TurnState) -> None:

        if self.db is None or turn_id is None:
            return
        try:
            turn = self.db.get(Turn, turn_id)
            if turn is None:
                return
            turn.answer = state.answer
            turn.attempts = state.attempt
            turn.elapsed_ms = state.elapsed_ms()
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()

    def _persist_execution(
        self, turn_id: int | None, state: TurnState, stage: str, status: str
    ) -> None:

        if self.db is None or turn_id is None:
            return

        last_error = state.error_history[-1] if state.error_history else {}
        result = state.result or {}
        attribution = state.attribution or {}

        row = Execution(
            turn_id=turn_id,
            attempt=state.attempt,
            stage=stage,
            sql_text=state.sql or None,
            status=status,
            error_raw=last_error.get("error_raw"),
            error_type=last_error.get("error_type"),
            row_count=result.get("row_count"),
            elapsed_ms=result.get("elapsed_ms"),
            empty_cause=attribution.get("cause"),
            relaxed=attribution.get("cause") == "condition_too_strict",
        )
        try:
            self.db.add(row)
            self.db.commit()
        except SQLAlchemyError:
            self.db.rollback()
    def _ensure_session(self, state: TurnState) -> bool:

        if self.db is None:
            return True
        try:
            existing = self.db.get(ChatSession, state.session_id)
            if existing is not None:

                return existing.user_id == state.user_id
            self.db.add(ChatSession(
                id=state.session_id,
                user_id=state.user_id,
                title=state.question[:20],
            ))
            self.db.commit()
            return True
        except SQLAlchemyError:
            self.db.rollback()

            return True
        
