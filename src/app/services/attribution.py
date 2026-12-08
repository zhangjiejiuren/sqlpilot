

from __future__ import annotations


import sqlglot
from sqlglot import exp

from app.services.executor import execute

DIALECT = "mysql"
from sqlglot.errors import ParseError


def diagnose(
    question: str,
    sql: str,
    columns: list[str],
    run=execute,
) -> dict:

    try:
        node=sqlglot.parse_one(sql, read=DIALECT)
    except ParseError:
        return {"cause": "other", "detail": "sql语句无法诊断", "relaxed_sql": None}
    table_name=_main_table(node)
    if not table_name:
        return {"cause": "other", "detail": "该sql语句不存在表名", "relaxed_sql": None}

    count_sql = f"select count(*) from {table_name}"
    count_result=run(count_sql)
    if  count_result["ok"] and count_result["rows"][0][0]==0:
        return {"cause": "no_data", "detail": "该表没有数据", "relaxed_sql": None}
    elif not count_result["ok"]:
        return {"cause": "other", "detail": f"无法诊断", "relaxed_sql": None}
    relax_sql=_relax(sql)
    if not relax_sql:
        return {"cause": "other", "detail": "原sql没有where语句，无法放宽，无法解释", "relaxed_sql": None}
    relax_result=run(relax_sql)
    if   relax_result["ok"] and relax_result["row_count"]>0:
        return  {"cause": "condition_too_strict", "detail": f"表 {table_name} 至少有 {relax_result["row_count"]} 行", "relaxed_sql": relax_sql}
    return {"cause": "other", "detail": f"无法诊断", "relaxed_sql": relax_sql}
    


def _main_table(node: exp.Expression) -> str | None:

    table_name=node.find(exp.Table)
    if not table_name:
        return None
    return table_name.name
    


def _relax(sql: str) -> str | None:

    try:
        node=sqlglot.parse_one(sql, read=DIALECT)
    except ParseError:
        return None
    if not node.args.get("where"):
        return None
    node.set("where",None)
    sql=node.sql(dialect=DIALECT)
    return sql
