
from __future__ import annotations

from sqlglot import exp

from app.models.schema_doc import SchemaDoc

# 角色 → 可访问的表。未知角色按 guest 处理（收紧而不是放开）
ROLE_TABLES: dict[str, set[str]] = {
    "admin": {"users", "products", "orders", "order_items", "refunds"},
    "analyst": {"users", "products", "orders", "order_items", "refunds"},
    "guest": {"products", "orders"},
}

# 敏感列：除 admin 外一律不可见、不可查
SENSITIVE_COLUMNS: set[str] = {"phone"}


def visible_tables(role: str) -> set[str]:

    visible=ROLE_TABLES.get(role) if ROLE_TABLES.get(role) else ROLE_TABLES.get("guest")
    
    return set(visible)


def is_sensitive_column(name: str) -> bool:

    name=name.strip().strip("`").lower()
    if name in SENSITIVE_COLUMNS:
        return True
    return False


def filter_schema(docs: list[SchemaDoc], role: str) -> list[SchemaDoc]:

    tables = visible_tables(role)
    result=[]
    for doc in docs:
        if doc.table_name in tables and (not is_sensitive_column(doc.column_name)  or role=="admin"):
            result.append(doc)
    return result



def check_sql_permission(node: exp.Expression | None, role: str) -> dict:

    if not node:
        return {"ok": False, "reason": "SQL无法解析"}
    tables = visible_tables(role)

    cte_names = {cte.alias_or_name.lower() for cte in node.find_all(exp.CTE)}
    for table in node.find_all(exp.Table):
        table_name=table.name.lower()
        if table_name in cte_names:
            continue
        if table_name not in tables:
            return  {"ok": False, "reason": f"用户无权查看表{table_name}"}
            
    if role!="admin":
        for column in node.find_all(exp.Column):
            column_name=column.name
            if is_sensitive_column(column_name):
                return  {"ok": False, "reason": f"用户无权查看{column_name}字段"}
        for star in node.find_all(exp.Star):
            if isinstance(star.parent, (exp.Select, exp.Column)):
                return {"ok": False, "reason": "不允许使用 * 查全部字段，请写明需要的列"}
    return {"ok": True, "reason": "无越权行为"}
