"""VLM 호출.

OpenAI 호환 vLLM ``/v1/chat/completions``에 base64 PNG를 넣어 보낸다. 서버·모델은 ``VLM_API_URL``·``VLM_API_KEY``·
``VLM_MODEL_NAME``(챗봇 답변 모델 ``VLLM_*``과 별개). 답변용 ``LLMClient.chat()``은 stop·thinking 값을 고정으로 넣어 쓰지 않는다.
- ``temperature=0``, ``response_format``(json_schema)로 형식을 강제한다. 서버가 400으로 거부하면 빼고 한 번 다시 부른다.
- 시간 초과·5xx는 한 번 다시 부른다. 로그·예외 문구에 키·주소·이미지·응답 원문을 넣지 않는다.
"""
from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from typing import Any, Optional

import httpx

from app.services.dependency_health import record_call


class VlmCallError(RuntimeError):
    """호출 실패(설정 없음·연결·시간 초과·응답 형식). ``vlm_status=failed:call``."""


@dataclass
class VlmResponse:
    text: str
    model: str
    prompt_tokens: Optional[int]
    completion_tokens: Optional[int]
    call_ms: int
    retries: int = 0
    used_response_format: bool = True
    timings: list[int] = field(default_factory=list)


def image_part(png: bytes) -> dict[str, Any]:
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(png).decode()}}


class VisionClient:
    def __init__(self, base_url: str, api_key: str, model: str, *, timeout: float = 180.0, max_tokens: int = 4096) -> None:
        if not base_url or not model:
            raise VlmCallError("VLM 설정(VLM_API_URL·VLM_MODEL_NAME)이 비어 있습니다.")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self._headers = {"Content-Type": "application/json"}
        if api_key:
            self._headers["Authorization"] = f"Bearer {api_key}"

    @classmethod
    def from_settings(cls, settings) -> "VisionClient":
        return cls(settings.vlm_api_url, settings.vlm_api_key, settings.vlm_model_name,
                   timeout=settings.excel_vlm_timeout, max_tokens=settings.excel_vlm_max_tokens)

    async def health(self, timeout: float = 5.0) -> bool:
        """``/v1/models``에 설정한 모델이 있으면 True."""
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.get(f"{self.base_url}/v1/models", headers=self._headers)
            resp.raise_for_status()
            return any(m.get("id") == self.model for m in resp.json().get("data", []))
        except (httpx.HTTPError, ValueError):
            return False

    async def chat(self, messages: list[dict[str, Any]], *, schema: Optional[dict[str, Any]] = None) -> VlmResponse:
        payload: dict[str, Any] = {
            "model": self.model, "messages": messages, "temperature": 0, "max_tokens": self.max_tokens, "stream": False,
        }
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
        started = time.perf_counter()
        retries, timings = 0, []
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            while True:
                attempt = time.perf_counter()
                try:
                    resp = await client.post(f"{self.base_url}/v1/chat/completions", json=payload, headers=self._headers)
                except httpx.TimeoutException as exc:
                    timings.append(round((time.perf_counter() - attempt) * 1000))
                    if retries:
                        record_call("vlm", exc)
                        raise VlmCallError(f"VLM 응답 시간이 {self.timeout:g}초를 넘었습니다.") from exc
                    retries += 1
                    continue
                except httpx.HTTPError as exc:
                    record_call("vlm", exc)
                    raise VlmCallError(f"VLM 서버에 연결하지 못했습니다({type(exc).__name__}).") from exc
                timings.append(round((time.perf_counter() - attempt) * 1000))
                if resp.status_code == 400 and "response_format" in payload:
                    payload.pop("response_format")       # 구조화 출력을 지원하지 않는 서버
                    retries += 1
                    continue
                if resp.status_code >= 500 and not retries:
                    retries += 1
                    continue
                record_call("vlm", down=resp.status_code >= 500)
                if resp.status_code >= 400:
                    raise VlmCallError(f"VLM 서버 오류(HTTP {resp.status_code}).")
                break
        try:
            data = resp.json()
            text = data["choices"][0]["message"]["content"] or ""
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise VlmCallError("VLM 응답 형식을 읽지 못했습니다.") from exc
        usage = data.get("usage") or {}
        return VlmResponse(
            text=text, model=data.get("model") or self.model,
            prompt_tokens=usage.get("prompt_tokens"), completion_tokens=usage.get("completion_tokens"),
            call_ms=round((time.perf_counter() - started) * 1000), retries=retries,
            used_response_format="response_format" in payload, timings=timings,
        )
