

from __future__ import annotations

from app.core.llm import LLMClient, LLMError, get_llm_client


class GeneratorError(Exception):
    """模型回复里没有可用的 SQL（比如它在解释、道歉、或者返回了别的语言）。"""


async def generate(
    messages: list[dict[str, str]],
    client: LLMClient | None = None,
) -> str:

    client=client if client is not None else get_llm_client()
    raw= await client.chat(messages, temperature=0)
    sql=_extract_sql(raw)
    if not sql:
        raise GeneratorError("模型并没有返回SQL语句")
    return sql


def _extract_sql(text: str) -> str:

    text=text.strip()
    if not text:
        return ""
    lines=text.splitlines()
    pos=0
    for line in lines:
        if line.lstrip().lower().startswith("```",):
            parts=text.split("```")
            text = parts[1]
            lines=text.splitlines()
            count1=0
            for lineone in lines:
                if lineone.lstrip().lower().startswith(("select", "with")):
                    text="\n".join(lines[count1:])
                    return text
                count1=count1+1
            break
        elif line.lstrip().lower().startswith(("select", "with")):
            text="\n".join(lines[pos:])
            return text
        else:
            pos=pos+1
    return ""
        
