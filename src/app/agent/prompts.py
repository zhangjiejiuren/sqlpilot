
from __future__ import annotations


def build_sql_prompt(
    question: str,
    schema_text: str,
    system_prompt: str,
    feedback: str | None = None,
) -> list[dict[str, str]]:


    parts=[question,schema_text]
    if feedback:
        parts.append(feedback)
    user_content="\n\n".join(parts)
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    
