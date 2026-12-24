"""live モードが、混雑時にやり直し、だめならモックに切り替えることを確かめる。

Gemini は呼ばず、手元に立てた代わりのサーバーで確かめる。
"""

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.config import Settings
from app.dialogue import new_state
from app.gemini_student import gemini_turn
from app.units import get_unit

LIVE = Settings("live", "gemini-test", "dummy", 2)


@pytest.fixture
def busy_gemini(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    """指定した状態コードを順に返す、Gemini の代わりのサーバーを立てる。"""
    plan: dict = {"codes": [], "body": "{}", "requests": []}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            size = int(self.headers["Content-Length"])
            plan["requests"].append(json.loads(self.rfile.read(size)))
            code = plan["codes"].pop(0)
            part = {"content": {"role": "model", "parts": [{"text": plan["body"]}]}}
            ok = {"candidates": [part]}
            error = {"error": {"code": code, "message": "busy", "status": "UNAVAILABLE"}}
            data = json.dumps(ok if code == 200 else error).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args: object) -> None:
            """テストの出力を汚さない。"""

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("GOOGLE_GEMINI_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    yield plan
    server.shutdown()
    server.server_close()


def _turn(plan: dict, codes: list[int]) -> str:
    unit = get_unit("math6_fraction_div")
    assert unit is not None
    plan["codes"] = codes
    plan["body"] = json.dumps({"criteria": [], "vague": [], "reply": "なんで？"})
    return gemini_turn(unit, new_state(unit), [], "答えは4だよ", LIVE).source


def test_retries_when_busy(busy_gemini: dict) -> None:
    assert _turn(busy_gemini, [503, 200]) == "gemini"
    assert len(busy_gemini["requests"]) == 2


def test_falls_back_when_still_busy(busy_gemini: dict) -> None:
    assert _turn(busy_gemini, [503, 503, 503]) == "mock-fallback"


def test_does_not_retry_quota_error(busy_gemini: dict) -> None:
    assert _turn(busy_gemini, [429, 200]) == "mock-fallback"
    assert len(busy_gemini["requests"]) == 1
