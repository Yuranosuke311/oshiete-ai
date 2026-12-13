"""判定の一致率を測る（samples/eval_cases.json・samples/eval_cases_test2.json）。

発話ごとに、モックの判定（条件ごとの none / partial / met）が期待と同じかを数える。
「関係ない発話を納得にしてしまう」誤りは特に重いので、別に数える。

- dev: 判定の規則の調整に使う
- test: 開発者が規則を直す前に書いた評価用。調整中は見ない
- test2: 開発者以外が書いた評価用（eval_cases_test2.json）。書いた直後に一度だけ測る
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


CASE_FILES = ("eval_cases.json", "eval_cases_test2.json")
SPLITS = ("dev", "test", "test2")
LEVELS = ("none", "partial", "met")


def load_cases() -> list[dict]:
    """評価用の発話を読む（dev・test・test2）。

    Returns:
        発話のリスト。

    Raises:
        ValueError: 単元・条件・到達度・split に知らない値があるとき。
    """
    cases: list[dict] = []
    for name in CASE_FILES:
        path = SAMPLES_DIR / name
        if path.exists():
            cases += json.loads(path.read_text(encoding="utf-8"))["cases"]
    for case in cases:
        validate_case(case)
    return cases


def validate_case(case: dict) -> None:
    """評価用の発話1件の書き方を確かめる（開発者以外が書いた発話の書き間違いを早く見つける）。

    Args:
        case: 発話1件。

    Raises:
        ValueError: 単元・条件・到達度・split に知らない値があるとき。
    """
    text = case.get("text", "")
    unit = get_unit(case.get("unit_id", ""))
    if unit is None:
        raise ValueError(f"単元が見つかりません: {case.get('unit_id')}（{text}）")
    if case.get("split") not in SPLITS:
        raise ValueError(f"split は {SPLITS} のどれか: {case.get('split')}（{text}）")
    if not text.strip():
        raise ValueError(f"発話が空です（{unit.id}）")
    ids = {c.id for c in unit.criteria}
    for cid, level in case.get("expect", {}).items():
        if cid not in ids:
            raise ValueError(f"{unit.id} に条件 {cid} はありません（{text}）")
        if level not in LEVELS:
            raise ValueError(f"到達度は {LEVELS} のどれか: {level}（{text}）")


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
