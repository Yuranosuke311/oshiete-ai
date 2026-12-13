"""静的版（static/mock_api.js）が Python と同じ結果を出すかを確かめるための期待値を作る。

判定・返答・振り返り・集計を Python で計算して tests/fixtures/parity.json に書く。
node のテスト（tests/js/parity.test.mjs）が同じ入力を JavaScript で計算して比べる。
Python 側を変えたら `uv run python -m tests.make_parity` で作り直す
（test_parity_fixture_up_to_date が古さを検出する）。
"""

import json
from pathlib import Path
from typing import Any

from app.config import Settings
from app.dialogue import mock_clues, mock_evaluate, mock_turn, new_state
from app.evaluation import load_cases
from app.reflection import build_reflection
from app.teacher import _load_class_data, session_to_record, summarize_records
from app.units import load_units

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "parity.json"
SETTINGS = Settings(
    demo_mode="mock", gemini_model="", gemini_api_key=None, hint_after_stuck_turns=2
)


def _flows(unit_id: str, presets: list[str], free: list[str]) -> dict[str, list[str]]:
    by_id = {p.id: p.text for p in load_units()[unit_id].presets}
    return {
        "presets_in_order": [by_id[p] for p in presets],
        "stuck_then_hint": [by_id[presets[-1]], by_id[presets[-1]], by_id[presets[0]]],
        "free_text": free,
    }


def build() -> dict[str, Any]:
    """期待値を作る。

    Returns:
        parity.json の中身。
    """
    units = load_units()
    cases = []
    for case in load_cases():
        unit = units[case["unit_id"]]
        levels, vague = mock_evaluate(unit, case["text"])
        clues = mock_clues(unit, new_state(unit), case["text"])
        cases.append(
            {
                "unit_id": unit.id,
                "text": case["text"],
                "levels": levels,
                "vague": vague,
                "clues": [c.model_dump() for c in clues],
            }
        )

    flows = []
    class_data = _load_class_data()
    for unit in units.values():
        free = [c["text"] for c in load_cases() if c["unit_id"] == unit.id]
        for name, utterances in _flows(unit.id, [p.id for p in unit.presets], free).items():
            state = new_state(unit)
            steps = []
            for text in utterances:
                res = mock_turn(unit, state, text, SETTINGS)
                state = res.state
                steps.append({"utterance": text, "response": res.model_dump()})
            first = unit.criteria[0].id
            overrides = {first: "partial" if state.criteria[first].status == "met" else "met"}
            record = session_to_record(unit, state, overrides)
            records = list(class_data.get(unit.id, [])) + [record]
            flows.append(
                {
                    "unit_id": unit.id,
                    "name": name,
                    "steps": steps,
                    "reflection": build_reflection(unit, state).model_dump(),
                    "overrides": overrides,
                    "record": record,
                    "summary": summarize_records(unit, records, 1),
                }
            )
    return {"cases": cases, "flows": flows}


def dump(data: dict[str, Any]) -> str:
    """parity.json に書く文字列にする。

    Args:
        data: build() の結果。

    Returns:
        JSON 文字列。
    """
    return json.dumps(data, ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    FIXTURE.write_text(dump(build()), encoding="utf-8")
    print(f"wrote {FIXTURE}")
