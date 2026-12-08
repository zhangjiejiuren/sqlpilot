
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.llm import LLMClient, get_llm_client,LLMError
from app.models.schema_doc import SchemaDoc

TABLE_SELECT_SYSTEM = (
    "你是数据库查询助手。根据用户问题和候选表清单，判断问题能否由这些表回答，并选出必需的表。"
    "只输出 JSON，格式：{\"tables\": [\"表名1\"], \"relevant\": true}。"
    "如果问题与这些表无关（例如问天气、闲聊、超出业务范围），"
    "输出 {\"tables\": [], \"relevant\": false}。"
    "不要输出解释，不要编造清单里不存在的表。"
)


def load_docs(db: Session) -> list[SchemaDoc]:

    stmt=select(SchemaDoc).order_by(SchemaDoc.table_name, SchemaDoc.id)
    result=db.scalars(stmt).all()
    return result



def build_schema_text(docs: list[SchemaDoc], tables: list[str] | None = None) -> str:

    group_by_tablename={}
    tables=set(tables) if tables  else {d.table_name for d in docs}
    for doc in docs:
        if doc.table_name in tables:
            group_by_tablename.setdefault(doc.table_name,[]).append(doc)
    lines=[]
    for key,value in group_by_tablename.items():
        lines.append(f"表 {key}：")
        for subvalue in value:
            line= f"  {subvalue.column_name} {subvalue.dtype}"
            if subvalue.column_comment:
                line+=f" -- {subvalue.column_comment}"
            lines.append(line)
            if subvalue.samples:
                lines.append(f"    --示例:{subvalue.samples[0]}")
        lines.append("")
    return "\n".join(lines).strip()


async def recall(
    question: str,
    docs: list[SchemaDoc],
    client: LLMClient | None = None,
) -> dict:

    client=client if client else get_llm_client()
    
    group_by_tablename={}
    for doc in docs:
        group_by_tablename.setdefault(doc.table_name,[]).append(doc.column_name)

    summary = "\n".join(
    f"{table}: {', '.join(cols[:8])}" for table, cols in group_by_tablename.items()
)
    message=[
        {"role":"system","content":TABLE_SELECT_SYSTEM},
        {"role":"user","content":f"问题：{question}\n\n候选表：\n{summary}"}
    ]
    try:
        data=await client.json(messages=message)
    except LLMError:
        data={}
    final_table=[t for t in (data.get("tables") or[]) if t in group_by_tablename]
    if not final_table:

        if data.get("relevant") is False:
            final_table = []
        else:
            final_table=list(group_by_tablename)

    schema_text = build_schema_text(docs, final_table) if final_table else ""
    selected = set(final_table)
    columns = []
    for doc in docs:
        if doc.table_name in selected and doc.column_name not in columns:
            columns.append(doc.column_name)

    return {"tables": final_table, "columns": columns, "schema_text": schema_text}

