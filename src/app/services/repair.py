
from __future__ import annotations

import re

# MySQL 错误码 -> 分类
ERROR_CODE_TYPES: dict[int, str] = {
    1146: "table_not_found",      # Table 'x' doesn't exist
    1054: "unknown_column",       # Unknown column 'x' in 'field list'
    1064: "syntax_error",         # You have an error in your SQL syntax
    1052: "ambiguous_column",     # Column 'x' in field list is ambiguous
    1142: "permission_denied",    # SELECT command denied
    3024: "timeout",              # maximum statement execution time exceeded
}

# 没有错误码时的关键字兜底（顺序敏感：先匹配更具体的）
KEYWORD_TYPES: tuple[tuple[str, str], ...] = (
    ("doesn't exist", "table_not_found"),
    ("unknown column", "unknown_column"),
    ("ambiguous", "ambiguous_column"),
    ("command denied", "permission_denied"),
    ("maximum statement execution time", "timeout"),
    ("syntax", "syntax_error"),
)

# 每种类型给模型的一句话指引
FEEDBACK_HINTS: dict[str, str] = {
    "table_not_found": "表名不存在，请只使用 schema 中列出的表名。",
    "unknown_column": "字段不存在，请只使用 schema 中列出的字段名。",
    "syntax_error": "SQL 语法有误，请检查关键字、括号与引号是否配对。",
    "ambiguous_column": "字段名有歧义，请为字段加上表别名（如 o.id）。",
    "permission_denied": "该表或操作没有权限，请换用可访问的业务表。",
    "timeout": "查询执行超时，请缩小时间范围或先做聚合，不要全表扫描。",
    "other": "请检查 SQL 语法与字段后重新输出。",
}


def classify(error_raw: str) -> str:

    if not error_raw:
        return "other"
    match=re.search(r"\((\d{4})", error_raw)
    if  match:
        error_code=int(match.group(1))
        if error_code in ERROR_CODE_TYPES:
            error_type=str(ERROR_CODE_TYPES[error_code])
            return error_type
        #哪怕错误码不匹配也关键字兜底
        lowertext=error_raw.lower()
        for key,errortype in KEYWORD_TYPES:
            if key in lowertext:
                return str(errortype)
    else:
        lowertext=error_raw.lower()
        for key,errortype in KEYWORD_TYPES:
            if key in lowertext:
                return str(errortype)
    return "other"


def build_feedback(error_raw: str, error_type: str) -> str:

    information_1="上一次生成的SQL执行失败"
    information_2="请只输出修正后的SELECT语句，不要解释"
    ad_imformation=""
    db_information=f"数据库错误:{error_raw}"
    advise=FEEDBACK_HINTS.get(error_type,FEEDBACK_HINTS.get("other"))
    ad_imformation=f"修正方向{advise}"
    lines=[
        information_1,
        db_information,
        ad_imformation,
        information_2
    ]
    return  "\n".join(lines)
