"""Integration tests for DeepSeekClient against a local mock DeepSeek SSE server."""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from study_assistant.config import AppConfig
from study_assistant.deepseek_client import DeepSeekAPIError, DeepSeekClient


class MockDeepSeekState:
    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.fail_first_503 = False
        self.force_status: int | None = None
        self.chunk_delay = 0.0


def start_mock_deepseek_server() -> tuple[ThreadingHTTPServer, MockDeepSeekState, str]:
    state = MockDeepSeekState()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            auth = self.headers.get("Authorization", "")
            if auth != "Bearer sk-valid-key":
                self._send_json(401, {"error": {"message": "Invalid API key"}})
                return
            if self.path == "/models":
                self._send_json(
                    200,
                    {
                        "object": "list",
                        "data": [
                            {"id": "deepseek-flash", "object": "model"},
                            {"id": "deepseek-v4-pro", "object": "model"},
                        ],
                    },
                )
                return
            self._send_json(404, {"error": {"message": "Not found"}})

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw_body = self.rfile.read(length).decode("utf-8")
            payload = json.loads(raw_body)
            state.requests.append(payload)

            if state.force_status is not None:
                self._send_json(state.force_status, {"error": {"message": "Forced error"}})
                return

            if state.fail_first_503:
                state.fail_first_503 = False
                self._send_json(503, {"error": {"message": "Server busy"}})
                return

            auth = self.headers.get("Authorization", "")
            if auth != "Bearer sk-valid-key":
                self._send_json(401, {"error": {"message": "Authentication fails"}})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()

            has_web_search = any(
                isinstance(t, dict) and t.get("type") == "deepseek_web_search"
                for t in (payload.get("tools") or [])
            )

            events = [": keep-alive\n\n"]
            if has_web_search:
                events.append(
                    'data: {"choices":[{"index":0,"delta":{},"server_tool_event":{"type":"call_started","step":0,"call":{"index":0,"id":"srv_1","type":"deepseek_web_search","kind":"deep_search","action":{"type":"search","queries":["x^2 - 5x + 6 = 0 因式分解"]}}}}]}\n\n'
                )
                events.append(
                    'data: {"choices":[{"index":0,"delta":{},"server_tool_event":{"type":"call_completed","step":0,"call":{"index":0,"id":"srv_1","status":"completed","sources":[{"url":"https://math.example.edu/quadratic","title":"一元二次方程因式分解详解","site_name":"数学百科"}]}}}]}\n\n'
                )

            events.extend(
                [
                    'data: {"choices":[{"index":0,"delta":{"reasoning_content":"先读取截图中的二次方程 x^2 - 5x + 6 = 0。"}}]}\n\n',
                    'data: {"choices":[{"index":0,"delta":{"reasoning_content":"因式分解得到 (x - 2)(x - 3) = 0。"}}]}\n\n',
                    'data: {"choices":[{"index":0,"delta":{"content":"## 题目识别\\n求解一元二次方程：`x^2 - 5x + 6 = 0`\\n\\n"}}]}\n\n',
                    'data: {"choices":[{"index":0,"delta":{"content":"## 解答步骤\\n1. 因式分解：`(x - 2)(x - 3) = 0`\\n2. 解得：**x = 2** 或 **x = 3**"}}]}\n\n',
                ]
            )

            final_delta: dict[str, Any] = {}
            usage_obj: dict[str, Any] = {
                "prompt_tokens": 420,
                "completion_tokens": 88,
                "total_tokens": 508,
                "completion_tokens_details": {"reasoning_tokens": 34},
            }
            if has_web_search:
                final_delta["annotations"] = [
                    {
                        "type": "url_citation",
                        "url_citation": {
                            "url": "https://math.example.edu/quadratic",
                            "title": "一元二次方程因式分解详解",
                            "start_index": 0,
                            "end_index": 12,
                        },
                    }
                ]
                usage_obj["server_tool_use"] = {
                    "tool_search": 1,
                    "tool_fetch": 0,
                    "tool_image_search": 0,
                }

            final_event = {
                "choices": [{"index": 0, "delta": final_delta, "finish_reason": "stop"}],
                "usage": usage_obj,
            }
            events.append(f"data: {json.dumps(final_event, ensure_ascii=False)}\n\n")
            events.append("data: [DONE]\n\n")

            for chunk in events:
                if state.chunk_delay > 0:
                    time.sleep(state.chunk_delay)
                try:
                    self.wfile.write(chunk.encode("utf-8"))
                    self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    return

        def _send_json(self, status: int, body: dict[str, Any]) -> None:
            encoded = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, state, f"http://127.0.0.1:{port}"


class TestDeepSeekClient(unittest.TestCase):
    def setUp(self) -> None:
        self.server, self.state, self.base_url = start_mock_deepseek_server()
        self.sample_img = Image.new("RGB", (320, 200), color=(240, 240, 240))

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def test_connection_success_and_auth_failure(self) -> None:
        ok_cfg = AppConfig(api_key="sk-valid-key", base_url=self.base_url, model="deepseek-flash")
        ok, msg, models = DeepSeekClient(ok_cfg).test_connection()
        self.assertTrue(ok)
        self.assertIn("deepseek-flash", models)
        self.assertIn("连接成功", msg)

        bad_cfg = AppConfig(api_key="sk-wrong", base_url=self.base_url)
        ok2, msg2, models2 = DeepSeekClient(bad_cfg).test_connection()
        self.assertFalse(ok2)
        self.assertEqual(models2, [])
        self.assertIn("API Key", msg2)

    def test_streaming_vision_thinking_and_web_search(self) -> None:
        cfg = AppConfig(
            api_key="sk-valid-key",
            base_url=self.base_url,
            model="deepseek-flash",
            thinking_enabled=True,
            thinking_effort="high",
            web_search_enabled=True,
            image_detail="high",
        )
        client = DeepSeekClient(cfg)

        reasoning_parts: list[str] = []
        content_parts: list[str] = []
        hints: list[str] = []
        citations = []
        usage = None
        for chunk in client.stream_solve_image(self.sample_img, user_instruction="请分步求解"):
            reasoning_parts.append(chunk.reasoning_delta)
            content_parts.append(chunk.content_delta)
            if chunk.status_hint:
                hints.append(chunk.status_hint)
            if chunk.citations:
                citations.extend(chunk.citations)
            if chunk.usage is not None:
                usage = chunk.usage

        self.assertEqual(len(self.state.requests), 1)
        req = self.state.requests[0]
        self.assertEqual(req["model"], "deepseek-flash")
        self.assertTrue(req["stream"])
        self.assertEqual(req["thinking"], {"type": "enabled"})
        self.assertEqual(req["reasoning_effort"], "high")
        self.assertEqual(
            req["tools"],
            [{"type": "deepseek_web_search"}, {"type": "deepseek_read_url"}],
        )

        user_content = req["messages"][1]["content"]
        self.assertEqual(user_content[0]["text"], "请分步求解")
        self.assertTrue(user_content[1]["image_url"]["url"].startswith("data:image/png;base64,"))

        self.assertTrue(any("联网搜索" in h for h in hints))
        self.assertIn("因式分解", "".join(reasoning_parts))
        self.assertIn("x = 2", "".join(content_parts))
        self.assertEqual(len(citations), 1)
        self.assertEqual(citations[0].url, "https://math.example.edu/quadratic")
        self.assertIsNotNone(usage)
        assert usage is not None
        self.assertEqual(usage.total_tokens, 508)
        self.assertEqual(usage.web_searches, 1)

    def test_retries_503_but_does_not_retry_402(self) -> None:
        self.state.fail_first_503 = True
        cfg = AppConfig(api_key="sk-valid-key", base_url=self.base_url, thinking_enabled=False)
        chunks = list(DeepSeekClient(cfg).stream_solve_image(self.sample_img))
        self.assertTrue(any(c.content_delta for c in chunks))
        self.assertEqual(len(self.state.requests), 2)
        self.assertEqual(self.state.requests[0]["thinking"], {"type": "disabled"})
        self.assertNotIn("tools", self.state.requests[0])

        self.state.requests.clear()
        self.state.force_status = 402
        with self.assertRaises(DeepSeekAPIError) as ctx:
            list(DeepSeekClient(cfg).stream_solve_image(self.sample_img))
        self.assertEqual(ctx.exception.status_code, 402)
        self.assertIn("余额不足", str(ctx.exception))
        self.assertEqual(len(self.state.requests), 1)

    def test_cancellation_stops_stream_promptly(self) -> None:
        self.state.chunk_delay = 0.08
        cfg = AppConfig(api_key="sk-valid-key", base_url=self.base_url)
        cancel = threading.Event()
        received = 0
        for _chunk in DeepSeekClient(cfg).stream_solve_image(self.sample_img, cancel_event=cancel):
            received += 1
            if received == 1:
                cancel.set()
        self.assertEqual(received, 1)


if __name__ == "__main__":
    unittest.main()
