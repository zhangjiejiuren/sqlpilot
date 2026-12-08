

from __future__ import annotations

import json
from typing import Any

import httpx

from app.config import get_settings


class LLMError(Exception):
    """模型调用失败：超时、HTTP 错误、返回为空、JSON 解析失败。


    """


class LLMClient:


    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        timeout: int | None = None,
    ) -> None:

        seting=get_settings()
        self.base_url=(base_url if base_url is not None else seting.llm_base_url).rstrip("/")
        self.api_key=api_key if api_key is not None else seting.llm_api_key
        self.model=model if model is not None else seting.llm_model
        self.timeout=timeout if timeout is not None else seting.llm_timeout

    async def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
    ) -> str:

        if not self.api_key:
            raise LLMError("未配置api_key字段")
        url= f"{self.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self.api_key}"}
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response=await client.post(url, headers=headers, json=payload)
                response.raise_for_status() 
                data = response.json() 
                content=data["choices"][0]["message"]["content"]
                if not content:
                    raise LLMError("模型返回为空")
        except httpx.HTTPError as exc: 
            raise LLMError(f"模型请求失败：{type(exc).__name__}") from exc
        except (KeyError, IndexError,ValueError) as exc:
            raise LLMError("模型返回结构异常") from exc
        
        return content





    async def json(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.0,
    ) -> dict[str, Any]:

        content=await self.chat(messages,temperature)
        content=self._strip_fence(content)
        try:
            dict_content=json.loads(content)
            if not isinstance(dict_content,dict):
                raise LLMError("大模型输出对象不正确")
        except json.JSONDecodeError as exc:
            raise LLMError(f"模型返回的不是合法 JSON：{exc}") from exc
        return dict_content

    @staticmethod
    def _strip_fence(text: str) -> str:

        text=text.strip()
        if not text:
            return ""
        if text.startswith("```"):
            tmp=text.splitlines()
            tmp=tmp[1:]
            text="\n".join(tmp)
        if not text:
            return ""
        if text.splitlines()[-1].strip().startswith("```"):
            tmp=text.splitlines()
            tmp=tmp[:-1]
            text="\n".join(tmp)
        text=text.strip()
        return text



def get_llm_client() -> LLMClient:

    return LLMClient()
