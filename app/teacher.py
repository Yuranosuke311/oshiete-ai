"""教員画面：クラスの「説明に詰まったポイント」を集計する。

データは samples/class_sessions.json の架空データ。デモで終えたセッションはメモリ上で追加する。
"""

import json
import math
from functools import lru_cache
from typing import Any

from app.config import SAMPLES_DIR
from app.models import SessionState, Status, Unit

_demo_sessions: dict[str, list[dict[str, Any]]] = {}


@lru_cache(maxsize=1)
def _load_class_data() -> dict[str, list[dict[str, Any]]]:
    path = SAMPLES_DIR / "class_sessions.json"
    return json.loads(path.read_text(encoding="utf-8"))


def round1(value: float) -> float:
    """小数第1位で四捨五入する（静的版の JavaScript と同じ結果にするため round() は使わない）。

    Args:
        value: 値。

    Returns:
        四捨五入した値。
    """
    return math.floor(value * 10 + 0.5) / 10


def session_to_record(
    unit: Unit, state: SessionState, overrides: dict[str, Status] | None = None
) -> dict[str, Any]:
    """デモのセッションを集計用レコードに変換する。

    先生が直した判定（overrides）があれば、集計にはそちらを使い、直した内容を corrected に残す。
    「生徒役が納得したか」（convinced）は会話で起きたことなので、直しても変えない。

    Args:
        unit: 単元。
        state: 終了時の状態。
        overrides: 先生が直した判定（条件 ID → 到達度）。知らない条件 ID は無視する。

    Returns:
        class_sessions.json と同じ形のレコード（corrected を加えたもの）。
    """
    overrides = overrides or {}
    criteria: dict[str, str] = {}
    stuck: list[str] = []
    examples: dict[str, str] = {}
    corrected: list[dict[str, str]] = []
    for c in unit.criteria:
        cs = state.criteria.get(c.id)
        judged = cs.status if cs else "none"
        status = overrides.get(c.id, judged)
        if status != judged:
            corrected.append({"criterion_id": c.id, "from": judged, "to": status})
        criteria[c.id] = status
        partial = [e.text for e in cs.evidence if e.level == "partial"] if cs else []
        if status != "met" or partial:
            stuck.append(c.id)
        if partial:
            examples[c.id] = partial[0]
    return {
        "student": "デモ（いま教えた人）",
        "child_turns": state.child_turns,
        "convinced": state.convinced,
        "criteria": criteria,
        "stuck": stuck,
        "vague": sorted({h.pattern_id for h in state.vague_hits}),
        "stuck_utterances": examples,
        "corrected": corrected,
    }


def add_demo_session(
    unit: Unit, state: SessionState, overrides: dict[str, Status] | None = None
) -> None:
    """デモのセッションを集計に加える（プロセス内のみ・再起動で消える）。

    Args:
        unit: 単元。
        state: 終了時の状態。
        overrides: 先生が直した判定。
    """
    _demo_sessions.setdefault(unit.id, []).append(session_to_record(unit, state, overrides))


def summarize(unit: Unit) -> dict[str, Any]:
    """単元ごとのクラス集計を作る（架空のクラス + このプロセスで加えたデモの回）。

    Args:
        unit: 単元。

    Returns:
        画面に出す集計結果。
    """
    demo = _demo_sessions.get(unit.id, [])
    return summarize_records(unit, list(_load_class_data().get(unit.id, [])) + demo, len(demo))


def summarize_records(unit: Unit, records: list[dict[str, Any]], demo_count: int) -> dict[str, Any]:
    """レコードの一覧から集計を作る。静的版（static/mock_api.js）も同じ計算をする。

    Args:
        unit: 単元。
        records: 集計するレコード。
        demo_count: そのうちデモの回の数。

    Returns:
        画面に出す集計結果。
    """
    n = len(records)
    convinced = [r for r in records if r["convinced"]]
    avg_turns = (
        round1(sum(r["child_turns"] for r in convinced) / len(convinced)) if convinced else None
    )

    criteria = []
    for c in unit.criteria:
        counts = {"met": 0, "partial": 0, "none": 0}
        for r in records:
            counts[r["criteria"].get(c.id, "none")] += 1
        stuck_count = sum(1 for r in records if c.id in r["stuck"])
        examples = [r["stuck_utterances"][c.id] for r in records if c.id in r["stuck_utterances"]]
        criteria.append(
            {
                "id": c.id,
                "label": c.label,
                **counts,
                "stuck": stuck_count,
                "examples": list(dict.fromkeys(examples))[:4],
            }
        )
    criteria.sort(key=lambda x: x["stuck"], reverse=True)

    labels = {p.id: p.label for p in unit.vague_patterns}
    vague_counts: dict[str, int] = {}
    for r in records:
        for pid in r["vague"]:
            vague_counts[pid] = vague_counts.get(pid, 0) + 1
    vague = [
        {"id": pid, "label": labels.get(pid, pid), "count": cnt}
        for pid, cnt in sorted(vague_counts.items(), key=lambda x: x[1], reverse=True)
    ]

    crit_labels = {c.id: c.label for c in unit.criteria}
    students = [
        {
            "student": r["student"],
            "child_turns": r["child_turns"],
            "convinced": r["convinced"],
            "stuck": [crit_labels.get(s, s) for s in r["stuck"]],
            "corrected": [
                crit_labels.get(x["criterion_id"], x["criterion_id"])
                for x in r.get("corrected", [])
            ],
        }
        for r in records
    ]
    return {
        "unit_id": unit.id,
        "n": n,
        "convinced": len(convinced),
        "avg_turns_convinced": avg_turns,
        "criteria": criteria,
        "vague": vague,
        "students": students,
        "demo_sessions": demo_count,
        "corrected_sessions": sum(1 for r in records if r.get("corrected")),
    }
