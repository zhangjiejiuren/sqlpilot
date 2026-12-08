

from __future__ import annotations


import sqlglot
from sqlglot import exp
from sqlglot.errors import ParseError

from app.config import get_settings

DIALECT = "mysql"

# 根节点白名单：整棵树必须从这些节点开始
ALLOWED_ROOTS = (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Subquery)

# 出现在任意层级都直接拒绝的节点
FORBIDDEN_NODES = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Merge,
    exp.Create,
    exp.Drop,
    exp.Alter,
    exp.TruncateTable,
    exp.Command,  # SET / SHOW / GRANT / USE 之类
    exp.Into,     # SELECT ... INTO OUTFILE
    exp.Lock,     # SELECT ... FOR UPDATE
    exp.Set,
)

# 系统库：模型不需要查它们，查了就是越权
SYSTEM_SCHEMAS = {"information_schema", "mysql", "performance_schema", "sys"}

# 危险函数：拖库、拖时间、提权
DANGEROUS_FUNCTIONS = {
    "sleep",
    "benchmark",
    "load_file",
    "get_lock",
    "release_lock",
    "sys_exec",
    "sys_eval",
    "extractvalue",
    "updatexml",
}


class GuardError(Exception):
    """校验失败。message 会被原样回喂给模型，所以要写成人能看懂的话。"""


def parse_single(sql: str) -> exp.Expression:

    if sql is None  or sql.strip()=="":
        raise GuardError("SQL 为空")
    try:
        parsed=sqlglot.parse(sql,read=DIALECT)
    except ParseError as exc:
        raise GuardError("解析失败") from exc
    parse_bywash=[]
    for component in parsed:
        if component is not None:
            parse_bywash.append(component)
    count=len(parse_bywash)
    if count != 1:
        if count > 1:
            raise GuardError(f"只允许一条语句，检测到{count}条，解析失败，请检查语法后重新输出")
        else:
            raise GuardError(f"解析失败，未检测到合法SQL语句，请检查语法后重新输出")
    return parse_bywash[0]





def check_ast(node: exp.Expression) -> None:

    if not isinstance(node, ALLOWED_ROOTS):
        raise GuardError(f"只允许查询语句，检测到 {type(node).__name__} 操作")


    for sub in node.walk():

        if isinstance(sub, FORBIDDEN_NODES):
            raise GuardError(f"禁止的 SQL 操作：{type(sub).__name__}")


        if isinstance(sub, exp.Table):
            schema = (sub.db or sub.catalog or "").lower()
            if schema in SYSTEM_SCHEMAS:
                raise GuardError(f"禁止访问系统库 {schema}，请只使用业务表")


        if isinstance(sub, exp.Anonymous) and sub.name.lower() in DANGEROUS_FUNCTIONS:
            raise GuardError(f"禁止调用 {sub.name} 函数")


def has_limit(node: exp.Expression) -> bool:

    while(True):
        if node.args.get("limit") is not None:
            return True
        if not isinstance(node,exp.Subquery):
            return False
        node=node.this
    


def apply_limit(sql: str, limit: int) -> str:

    sql=sql.strip().rstrip(";").strip()
    stmt=f"SELECT * FROM ({sql}) AS _sp LIMIT {int(limit)}"
    return stmt

def validate(sql: str, max_rows: int | None = None) -> dict:

    limit=max_rows if max_rows is not None else get_settings().max_rows
    try:
        node=parse_single(sql)
        check_ast(node)
    except GuardError as exc:
        return {"ok":False,"sql":sql,"reason":str(exc),"node":None,"limit_applied":False}
    if not has_limit(node):
        sql=apply_limit(sql,limit)
    return  {"ok": True, "sql": sql, "reason": "", "node": node, "limit_applied": not has_limit(node)}

