

from __future__ import annotations

from typing import Any

from app.core.llm import LLMClient, get_llm_client

EXPLAIN_SYSTEM = """你是 DataPilot 的数据分析助手。根据给定的【事实】写一段中文回答。

业务背景（演示电商库，共 5 张表）：
- users：注册用户表。一行 = 一个用户；字段 id、name（昵称）、city（所在城市）、phone（手机号，敏感字段）、registered_at（注册时间）。问“有多少用户”“用户分布”时以本表为准。
- products：商品表。一行 = 一个商品；字段 id、name、category（家电/数码/图书/家居/服饰/食品）、price（商品标价）。
- orders：订单主表。一行 = 一笔订单；status 取值为 paid（已支付）/ cancelled（已取消）/ unpaid（未支付）/ refunded（已退款）；pay_time 在未支付或已取消时为空；user_id 关联 users.id；city 是下单城市；amount 是订单金额。
- order_items：订单明细表。一行 = 订单中的一个商品；order_id 关联 orders.id，product_id 关联 products.id，quantity 是购买数量，unit_price 是成交单价。按商品计算销售额时用 quantity * unit_price，不要直接用 orders.amount。
- refunds：退款表。一行 = 一条明细的退款记录；order_item_id 关联 order_items.id；refund_status 取值为 refunded（已退款）/ pending（处理中）/ rejected（已拒绝）；refund_time 可能为空；reason 是退款原因。
表关系：users 1—N orders 1—N order_items 1—N refunds，products 1—N order_items。

回答规则：
1. 只能使用【事实】里出现的数字、列名和上面的业务背景，不得推测、不得计算未给出的指标
2. 行数、截断状态以【事实】为准；聚合结果只有一个数时，直接说出这个数
3. 3-5 句，口语化，不要复述 SQL，不要输出代码块
4. 用户问“这张表是什么 / 记录什么 / 有几个用户”时，要结合表说明回答表的用途和统计口径，不要只说“看不到字段含义”
5. 结果为 0 行时，按【归因】说明原因；没有归因就直说未查到匹配数据并给出可能原因
6. 涉及退款率、转化率等比例时，要说明分子分母分别来自哪些表；【事实】里没有分母就不要编
"""


async def explain(
    question: str,
    sql: str,
    result: dict[str, Any],
    attribution: dict[str, Any] | None = None,
    client: LLMClient | None = None,
) -> str:

    client=client if client else get_llm_client()

    facts=_build_facts(result,attribution)

    message=[
        {"role": "system", "content": EXPLAIN_SYSTEM}, 
        {"role": "user", "content": f"用户问题：{question},执行的sql语句:{sql}，事实：{facts}"}
    ]

    text= await client.chat(message, temperature=0.2)

    return _clean(text)

def _build_facts(result: dict[str, Any], attribution: dict[str, Any] | None) -> str:

    columns = result.get("columns") or []
    rows = result.get("rows") or []
    row_count = result.get("row_count", len(rows))
    truncated = bool(result.get("truncated"))

    parts = [f"列名：{'、'.join(str(name) for name in columns) if columns else '（无列）'}"]
    parts.append(f"行数：{row_count}")
    parts.append(
        f"是否截断：是，仅返回了前 {row_count} 行" if truncated else "是否截断：否"
    )

    if rows:
        parts.append("数据（最多展示前 20 行）：")
        for index, row in enumerate(rows[:20], start=1):
            cells = [
                f"{column}={'NULL' if value is None else value}"
                for column, value in zip(columns, row)
            ]
            parts.append(f"{index}. " + "，".join(cells))
    else:
        parts.append("数据：0 行，没有匹配的记录")

    if attribution:
        cause = attribution.get("cause", "other")
        detail = attribution.get("detail", "")
        parts.append(f"空结果归因：{cause} — {detail}")

    return "\n".join(parts)


def _clean(text: str) -> str:

    text=text.strip()
    if not text:
         return "查询结果如下"
    lines=text.splitlines()
    final_anser=[]
    if lines[0].strip().startswith("```"):
        if len(lines)==1:
            return "查询结果如下"
        final_anser=lines[1:]
        if lines[-1].strip().startswith("```"):
            if len(final_anser)==1:
                return "查询结果如下"
            final_anser=final_anser[:-1]
    else:
        return text
    return "\n".join(final_anser)


