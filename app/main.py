"""FastAPI のエントリーポイント。"""

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import STATIC_DIR, get_settings
from app.dialogue import mock_turn, new_state
from app.gemini_student import gemini_turn
from app.models import (
    Reflection,
    ReflectionRequest,
    SubmitRequest,
    TurnRequest,
    TurnResponse,
    Unit,
)
from app.reflection import build_reflection
from app.teacher import add_demo_session, summarize
from app.units import get_unit, load_units

app = FastAPI(title="誤解を持つ生徒役 AI に教える（デモ）")


def _unit_or_404(unit_id: str) -> Unit:
    unit = get_unit(unit_id)
    if unit is None:
        raise HTTPException(status_code=404, detail="単元が見つかりません")
    return unit


@app.get("/api/health")
def health() -> dict[str, str]:
    """動作モードを返す。

    Returns:
        モードとモデル名。
    """
    s = get_settings()
    return {"mode": s.demo_mode, "model": s.gemini_model}


@app.get("/api/units")
def list_units() -> list[dict[str, str]]:
    """単元の一覧を返す。

    Returns:
        単元の概要のリスト。
    """
    return [
        {
            "id": u.id,
            "subject": u.subject,
            "grade": u.grade,
            "title": u.title,
            "character": u.character.name,
            "avatar": u.character.avatar,
        }
        for u in load_units().values()
    ]


@app.get("/api/units/{unit_id}")
def unit_detail(unit_id: str) -> dict[str, Any]:
    """単元の詳細（教員向けの誤解・納得条件と、会話の初期状態）を返す。

    Args:
        unit_id: 単元 ID。

    Returns:
        単元の詳細。キーワードなどの判定用データは含めない。
    """
    u = _unit_or_404(unit_id)
    return {
        "id": u.id,
        "subject": u.subject,
        "grade": u.grade,
        "title": u.title,
        "character": u.character.model_dump(),
        "misconception": u.misconception.model_dump(),
        "criteria": [
            {"id": c.id, "label": c.label, "description": c.description} for c in u.criteria
        ],
        "opening": u.opening,
        "presets": [p.model_dump() for p in u.presets],
        "initial_state": new_state(u).model_dump(),
    }


@app.post("/api/turn")
def turn(req: TurnRequest) -> TurnResponse:
    """子どもの発話を受けて、生徒役 AI の返答を返す。

    Args:
        req: 発話と会話の状態。

    Returns:
        返答と更新後の状態。
    """
    unit = _unit_or_404(req.unit_id)
    settings = get_settings()
    state = req.state or new_state(unit)
    if settings.demo_mode == "live" and settings.gemini_api_key:
        return gemini_turn(unit, state, req.history, req.utterance, settings)
    return mock_turn(unit, state, req.utterance, settings)


@app.post("/api/reflection")
def reflection(req: ReflectionRequest) -> Reflection:
    """振り返りを返す。

    Args:
        req: 単元と終了時の状態。

    Returns:
        振り返り。
    """
    return build_reflection(_unit_or_404(req.unit_id), req.state)


@app.post("/api/teacher/sessions")
def submit_session(req: SubmitRequest) -> dict[str, bool]:
    """終わったセッションをクラス集計に加える。

    Args:
        req: 単元と終了時の状態、先生が直した判定。

    Returns:
        受け付けたかどうか。
    """
    add_demo_session(_unit_or_404(req.unit_id), req.state, req.overrides)
    return {"ok": True}


@app.get("/api/teacher/summary/{unit_id}")
def teacher_summary(unit_id: str) -> dict[str, Any]:
    """クラスの詰まりポイントの集計を返す。

    Args:
        unit_id: 単元 ID。

    Returns:
        集計結果。
    """
    return summarize(_unit_or_404(unit_id))


@app.get("/")
def index() -> FileResponse:
    """画面を返す。

    Returns:
        index.html。
    """
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
