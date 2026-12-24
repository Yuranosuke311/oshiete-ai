"""環境変数から読む設定。"""

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SAMPLES_DIR = BASE_DIR / "samples"
STATIC_DIR = BASE_DIR / "static"


@dataclass(frozen=True)
class Settings:
    """アプリ全体の設定。

    Attributes:
        demo_mode: "mock"（既定。API を呼ばない）または "live"（Gemini API を呼ぶ）。
        gemini_model: live モードで使うモデル名。
        gemini_api_key: live モードで使う API キー。値はログや画面に出さない。
        hint_after_stuck_turns: 新しく納得した条件がないまま何回続いたらヒントを出すか。
    """

    demo_mode: str
    gemini_model: str
    gemini_api_key: str | None
    hint_after_stuck_turns: int


def get_settings() -> Settings:
    """環境変数から設定を作る。

    Returns:
        現在の設定。
    """
    mode = os.environ.get("DEMO_MODE", "mock").strip().lower()
    return Settings(
        demo_mode="live" if mode == "live" else "mock",
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_api_key=os.environ.get("GEMINI_API_KEY") or None,
        hint_after_stuck_turns=int(os.environ.get("HINT_AFTER_STUCK_TURNS", "2")),
    )
