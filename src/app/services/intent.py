
from __future__ import annotations

import re

from app.core.llm import LLMClient, LLMError, get_llm_client

ROUTES = {"data", "meta", "identity", "chitchat", "unclear"}

# 纯问候 / 客套；允许重复（"你好，你好"）和尾随标点
_GREETING = re.compile(
    r"^((你好|您好|嗨|哈喽|hi|hello|hey|在吗|在不在|早上好|中午好|下午好|晚上好|"
    r"谢谢|多谢|感谢|再见|拜拜|你能做什么|你会什么)"
    r"[\s!！。.？?，,~～、…；;：:]*)+$",
    re.IGNORECASE,
)

# 只有标点 / 空白，没有实际内容
_PUNCT_ONLY = re.compile(r"^[\s!！。.？?，,~～、…；;：:\-—_*=+*咳咳]+$")

# 询问自己的登录身份，不是业务数据
_SELF = re.compile(
    r"^(我是谁|我是哪(一)?个用户|我是什么用户|我的账号.*|我的用户名.*|"
    r"我的角色.*|我的身份.*|我的权限.*|whoami|who am i)"
    r"[\s!！。.？?，,~～、…；;：:]*$",
    re.IGNORECASE,
)

_SYSTEM = """你是 DataPilot 的路由器，把用户输入分到五类之一。
只输出 JSON，不要解释：
{"route": "...", "confidence": 0 到 1 的小数, "reason": "不超过 20 字"}

五类：
- data：询问业务数据，如数量、比例、趋势、排名、明细、转化率；也包括"有哪些商品/订单/城市"
  这类要查实际数据的问题，可带时间/城市/品类等条件
- meta：询问表名、字段名、字段含义、取值范围、表关系、口径定义；问的是"结构/定义"，
  不是具体数据
- identity：询问自己的登录账号、角色、权限
- chitchat：问候、感谢、闲聊
- unclear：像问题但无法判断要什么数据，或明显超出数据范围

示例：
"上个月各品类销售额" -> data
"退款率最高的品类" -> data
"有哪些商品" -> data
"商品是什么" -> data
"订单里涉及哪些城市" -> data
"你能查哪些表" -> meta
"products 表有哪些字段" -> meta
"退款状态有哪些取值" -> meta
"我是谁" -> identity
"我的权限是什么" -> identity
"你好" -> chitchat
"谢谢" -> chitchat
"昨天天气怎么样" -> unclear
"帮我写一首诗" -> unclear
"""


def _by_rule(question: str) -> dict | None:
    """规则快速通道；返回 None 表示交给 LLM。"""
    text = question.strip()
    if not text:
        return {"route": "chitchat", "confidence": 1.0, "reason": "空问题"}
    if _SELF.match(text):
        return {"route": "identity", "confidence": 1.0, "reason": "询问登录身份"}
    if _GREETING.match(text) or _PUNCT_ONLY.match(text):
        return {"route": "chitchat", "confidence": 1.0, "reason": "问候或闲聊"}
    return None


async def check_intent(question: str, client: LLMClient | None = None) -> dict:

    ruled = _by_rule(question)
    if ruled is not None:
        return ruled

    client = client or get_llm_client()
    try:
        data = await client.json(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "user", "content": question},
            ],
            temperature=0.0,
        )
    except LLMError:
        return {"route": "data", "confidence": 0.0, "reason": "分类失败，按数据问题处理"}

    route = str(data.get("route", "data")).lower()
    if route not in ROUTES:
        route = "data"
    try:
        confidence = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    return {
        "route": route,
        "confidence": confidence,
        "reason": str(data.get("reason", "")),
    }
