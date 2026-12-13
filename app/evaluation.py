"""判定の一致率を測る（samples/eval_cases.json）。

発話ごとに、モックの判定（条件ごとの none / partial / met）が期待と同じかを数える。
「関係ない発話を納得にしてしまう」誤りは特に重いので、別に数える。
"""

import json
from dataclasses import dataclass, field

from app.config import SAMPLES_DIR
from app.dialogue import mock_evaluate
from app.units import get_unit


@dataclass
class SplitScore:
    """1つの分け方（dev / test）の結果。

    Attributes:
        total: 発話の数。
        matched: 全条件の判定が期待と同じだった数。
        false_met: 期待が met でない条件を met と判定した数。
        misses: 一致しなかった発話と、期待・判定の組。
    """

    total: int = 0
    matched: int = 0
    false_met: int = 0
    misses: list[dict] = field(default_factory=list)

    @property
    def rate(self) -> float:
        """一致率（0〜1）。"""
        return self.matched / self.total if self.total else 0.0


def load_cases() -> list[dict]:
    """評価用の発話を読む。

    Returns:
        発話のリスト。
    """
    path = SAMPLES_DIR / "eval_cases.json"
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def score(cases: list[dict]) -> dict[str, SplitScore]:
    """発話ごとにモックの判定を期待と比べる。

    Args:
        cases: 評価用の発話。

    Returns:
        split（dev / test）ごとの結果。
    """
    result: dict[str, SplitScore] = {}
    for case in cases:
        unit = get_unit(case["unit_id"])
        if unit is None:
            raise ValueError(f"単元が見つかりません: {case['unit_id']}")
        levels, _ = mock_evaluate(unit, case["text"])
        want = {c.id: case["expect"].get(c.id, "none") for c in unit.criteria}
        s = result.setdefault(case["split"], SplitScore())
        s.total += 1
        s.false_met += sum(1 for cid, lv in levels.items() if lv == "met" and want[cid] != "met")
        if levels == want:
            s.matched += 1
        else:
            s.misses.append({"text": case["text"], "want": want, "got": levels})
    return result
