"""DeepSeek Vision API client with SSE streaming and Thinking Mode support.

Implements the official OpenAI-compatible DeepSeek `/chat/completions` and
`/models` endpoints using Python's standard library (`urllib` + `ssl`), with
`certifi` CA bundle support when installed.
"""

from __future__ import annotations

import json
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Iterator, Optional

from PIL import Image

from .capture import EncodedImage, encode_image_for_api
from .config import AppConfig, DEFAULT_SYSTEM_PROMPT

RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class TokenUsage:
    """Token consumption summary returned by DeepSeek API."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    reasoning_tokens: int = 0


@dataclass(frozen=True)
class StreamChunk:
    """Incremental chunk emitted during streaming completion."""

    reasoning_delta: str = ""
    content_delta: str = ""
    finish_reason: Optional[str] = None
    usage: Optional[TokenUsage] = None


@dataclass
class SolveResult:
    """Complete result accumulated from a single vision solve request."""

    reasoning: str = ""
    content: str = ""
    usage: Optional[TokenUsage] = None
    elapsed_seconds: float = 0.0
    model: str = ""
    image_info: Optional[EncodedImage] = None
    cancelled: bool = False


class DeepSeekAPIError(RuntimeError):
    """Structured error raised when DeepSeek API calls fail."""

    def __init__(self, message: str, status_code: Optional[int] = None, raw_body: str = "") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.raw_body = raw_body


def _build_ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _format_http_error(status_code: int, raw_body: str) -> str:
    detail = ""
    try:
        parsed = json.loads(raw_body)
        if isinstance(parsed, dict):
            err = parsed.get("error")
            if isinstance(err, dict):
                detail = str(err.get("message") or err.get("code") or "")
            elif isinstance(err, str):
                detail = err
    except Exception:
        detail = raw_body.strip()[:240]

    hints = {
        400: "请求参数错误（若提示不支持图片，请确认模型设置为 deepseek-flash）",
        401: "API Key 无效或已过期，请在设置中检查 DEEPSEEK_API_KEY",
        402: "DeepSeek 账户余额不足，请前往 platform.deepseek.com 充值",
        404: "接口地址不存在，请检查 Base URL（默认 https://api.deepseek.com）",
        422: "请求内容无法处理，请检查参数配置",
        429: "请求过于频繁或触发速率限制，请稍后再试",
        500: "DeepSeek 服务端内部错误，请稍后重试",
        503: "DeepSeek 服务暂时繁忙，请稍后重试",
    }
    base_msg = hints.get(status_code, f"DeepSeek API 返回错误（HTTP {status_code}）")
    if detail:
        return f"{base_msg}\n详情：{detail}"
    return base_msg


def _parse_usage(raw_usage: Any) -> Optional[TokenUsage]:
    if not isinstance(raw_usage, dict):
        return None
    details = raw_usage.get("completion_tokens_details") or {}
    reasoning_tokens = 0
    if isinstance(details, dict):
        reasoning_tokens = int(details.get("reasoning_tokens") or 0)
    return TokenUsage(
        prompt_tokens=int(raw_usage.get("prompt_tokens") or 0),
        completion_tokens=int(raw_usage.get("completion_tokens") or 0),
        total_tokens=int(raw_usage.get("total_tokens") or 0),
        reasoning_tokens=reasoning_tokens,
    )


class DeepSeekClient:
    """Streaming DeepSeek Vision + Thinking Mode client."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config.normalized()
        self._ssl_context = _build_ssl_context()

    def _endpoint(self, path: str) -> str:
        base = self.config.base_url.rstrip("/")
        if base.endswith("/v1"):
            return f"{base}{path}"
        return f"{base}{path}"

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream, application/json",
            "User-Agent": "StudyAssistant/0.1.0",
        }

    def build_vision_payload(
        self,
        encoded_image: EncodedImage,
        user_instruction: str = "",
        stream: bool = True,
    ) -> dict[str, Any]:
        """Construct the DeepSeek Vision Chat Completions request body."""
        prompt_text = (user_instruction or "").strip() or "请仔细识别截图中的题目或内容，并给出清晰、分步骤的详细解答。"
        system_prompt = self.config.system_prompt or DEFAULT_SYSTEM_PROMPT

        payload: dict[str, Any] = {
            "model": self.config.model,
            "stream": stream,
            "messages": [
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt_text},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": encoded_image.data_url,
                                "detail": self.config.image_detail,
                            },
                        },
                    ],
                },
            ],
        }

        if stream:
            payload["stream_options"] = {"include_usage": True}

        if self.config.thinking_enabled and self.config.thinking_effort != "none":
            payload["thinking"] = {"type": "enabled"}
            payload["reasoning_effort"] = self.config.thinking_effort
        else:
            payload["thinking"] = {"type": "disabled"}

        return payload

    def test_connection(self) -> tuple[bool, str, list[str]]:
        """Verify API key and connectivity via `GET /models`."""
        api_key = self.config.effective_api_key()
        if not api_key:
            return False, "未填写 DeepSeek API Key。", []

        req = urllib.request.Request(
            self._endpoint("/models"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Accept": "application/json",
                "User-Agent": "StudyAssistant/0.1.0",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(
                req, timeout=min(15.0, self.config.timeout_seconds), context=self._ssl_context
            ) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                data = json.loads(body)
                models = [
                    str(item.get("id", ""))
                    for item in data.get("data", [])
                    if isinstance(item, dict) and item.get("id")
                ]
                has_current = self.config.model in models
                if models:
                    note = (
                        f"连接成功！可用模型：{', '.join(models)}"
                        if has_current
                        else f"连接成功！当前设置模型 `{self.config.model}` 未出现在列表中（可用：{', '.join(models)}）"
                    )
                else:
                    note = "连接成功！"
                return True, note, models
        except urllib.error.HTTPError as err:
            raw = err.read().decode("utf-8", errors="replace")
            return False, _format_http_error(err.code, raw), []
        except Exception as exc:
            return False, f"网络请求失败：{exc}", []

    def stream_solve_image(
        self,
        image: Image.Image,
        user_instruction: str = "",
        cancel_event: Optional[threading.Event] = None,
        max_retries: int = 2,
    ) -> Iterator[StreamChunk]:
        """Encode `image` and stream reasoning + answer chunks from DeepSeek API."""
        api_key = self.config.effective_api_key()
        if not api_key:
            raise DeepSeekAPIError(
                "尚未配置 DeepSeek API Key。请点击右上角“设置”填写 API Key，或在环境变量中设置 DEEPSEEK_API_KEY。"
            )

        encoded = encode_image_for_api(image)
        payload = self.build_vision_payload(encoded, user_instruction=user_instruction, stream=True)
        body_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        url = self._endpoint("/chat/completions")

        response = None
        last_exc: Optional[Exception] = None
        for attempt in range(max_retries + 1):
            if cancel_event is not None and cancel_event.is_set():
                return
            req = urllib.request.Request(
                url, data=body_bytes, headers=self._headers(api_key), method="POST"
            )
            try:
                response = urllib.request.urlopen(
                    req, timeout=self.config.timeout_seconds, context=self._ssl_context
                )
                break
            except urllib.error.HTTPError as err:
                raw = err.read().decode("utf-8", errors="replace")
                if err.code in RETRYABLE_STATUS_CODES and attempt < max_retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise DeepSeekAPIError(
                    _format_http_error(err.code, raw), status_code=err.code, raw_body=raw
                ) from err
            except (urllib.error.URLError, TimeoutError, OSError) as err:
                last_exc = err
                if attempt < max_retries:
                    time.sleep(0.8 * (attempt + 1))
                    continue
                raise DeepSeekAPIError(f"连接 DeepSeek API 失败：{err}") from err

        if response is None:
            raise DeepSeekAPIError(f"未能建立与 DeepSeek API 的连接：{last_exc}")

        try:
            content_type = (response.headers.get("Content-Type") or "").lower()
            if "application/json" in content_type and "text/event-stream" not in content_type:
                # Graceful fallback if a proxy returns a non-streaming JSON payload
                raw_json = response.read().decode("utf-8", errors="replace")
                parsed = json.loads(raw_json)
                choices = parsed.get("choices") or []
                usage = _parse_usage(parsed.get("usage"))
                if choices:
                    msg = choices[0].get("message") or {}
                    yield StreamChunk(
                        reasoning_delta=str(msg.get("reasoning_content") or ""),
                        content_delta=str(msg.get("content") or ""),
                        finish_reason=choices[0].get("finish_reason"),
                        usage=usage,
                    )
                return

            while True:
                if cancel_event is not None and cancel_event.is_set():
                    break
                raw_line = response.readline()
                if not raw_line:
                    break
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or line.startswith(":"):
                    # Keep-alive comments or blank SSE separators
                    continue
                if not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    event = json.loads(data_str)
                except json.JSONDecodeError:
                    continue

                if "error" in event and isinstance(event["error"], dict):
                    err_msg = event["error"].get("message") or json.dumps(event["error"], ensure_ascii=False)
                    raise DeepSeekAPIError(f"流式返回错误：{err_msg}")

                usage = _parse_usage(event.get("usage"))
                choices = event.get("choices") or []
                if choices:
                    choice = choices[0]
                    delta = choice.get("delta") or {}
                    reasoning_delta = str(delta.get("reasoning_content") or "")
                    content_delta = str(delta.get("content") or "")
                    finish_reason = choice.get("finish_reason")
                    if reasoning_delta or content_delta or finish_reason or usage:
                        yield StreamChunk(
                            reasoning_delta=reasoning_delta,
                            content_delta=content_delta,
                            finish_reason=finish_reason,
                            usage=usage,
                        )
                elif usage is not None:
                    yield StreamChunk(usage=usage)
        finally:
            try:
                response.close()
            except Exception:
                pass
