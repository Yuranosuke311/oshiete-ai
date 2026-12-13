"""教員画面用の架空のクラスデータ（samples/class_sessions.json）を作る。

実在の児童の情報は使わない。乱数の種を固定しているので、何度実行しても同じ結果になる。
使い方：uv run python scripts/make_class_data.py
"""

import json
import random
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "samples" / "class_sessions.json"

# 単元ごと：条件 ID → (met の確率, partial の確率, 詰まったときの発話例)
PLAN: dict[str, dict[str, tuple[float, float, list[str]]]] = {
    "math6_fraction_div": {
        "why_bigger": (
            0.70,
            0.20,
            [
                "4 になるんだよ。計算したらそうなるから。",
                "答えは大きくなるの。かけ算と同じ。",
                "1/2 でわると 2 倍になるって決まってる。",
                "半分じゃなくて 4 だよ。",
            ],
        ),
        "why_reciprocal": (
            0.35,
            0.50,
            [
                "ひっくり返してかけるルールなんだよ。",
                "逆数にすればいいの。そう習った。",
                "わり算はひっくり返すとかけ算になるから。",
                "先生がひっくり返すって言ってた。",
            ],
        ),
    },
    "sci9_falling": {
        "air_resistance": (
            0.65,
            0.25,
            [
                "羽はひらひらしてるから遅いんだよ。",
                "形がちがうから。",
                "羽は軽いから遅いだけで、本当は同じ。",
            ],
        ),
        "same_without_air": (
            0.45,
            0.40,
            [
                "重さは関係なくて同時に落ちるよ。",
                "重力はみんな同じだから同時。",
                "同じ速さで落ちるって教科書に書いてあった。",
            ],
        ),
    },
    "sci6_plant": {
        "leaf_makes_starch": (
            0.55,
            0.40,
            [
                "光合成するから土はいらないよ。",
                "日光で育つんだよ。",
                "光合成で栄養をとってる。",
            ],
        ),
        "evidence_starch": (
            0.40,
            0.35,
            [
                "実験したらわかったよ。",
                "前に調べたことがある。",
                "教科書に書いてあった。",
            ],
        ),
    },
}

VAGUE: dict[str, list[tuple[str, float]]] = {
    "math6_fraction_div": [("rule_only", 0.45), ("unsure", 0.20)],
    "sci9_falling": [("term_only", 0.35), ("rule_only", 0.15), ("unsure", 0.20)],
    "sci6_plant": [("term_only", 0.50), ("rule_only", 0.20), ("unsure", 0.15)],
}


def make_unit(rng: random.Random, unit_id: str, n: int) -> list[dict]:
    """1単元ぶんの架空セッションを作る。

    Args:
        rng: 乱数生成器。
        unit_id: 単元 ID。
        n: 人数。

    Returns:
        セッションのリスト。
    """
    sessions = []
    for i in range(1, n + 1):
        criteria: dict[str, str] = {}
        stuck: list[str] = []
        examples: dict[str, str] = {}
        for cid, (p_met, p_partial, utterances) in PLAN[unit_id].items():
            x = rng.random()
            status = "met" if x < p_met else "partial" if x < p_met + p_partial else "none"
            criteria[cid] = status
            went_partial = status == "partial" or (status == "met" and rng.random() < 0.4)
            if status != "met" or went_partial:
                stuck.append(cid)
            if went_partial:
                examples[cid] = rng.choice(utterances)
        convinced = all(s == "met" for s in criteria.values())
        vague = [pid for pid, p in VAGUE[unit_id] if rng.random() < p]
        sessions.append(
            {
                "student": f"児童{i:02d}",
                "child_turns": rng.randint(3, 6) + 2 * len(stuck),
                "convinced": convinced,
                "criteria": criteria,
                "stuck": stuck,
                "vague": vague,
                "stuck_utterances": examples,
            }
        )
    return sessions


def main() -> None:
    """架空データを書き出す。"""
    rng = random.Random(20261105)
    data = {unit_id: make_unit(rng, unit_id, 28) for unit_id in PLAN}
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
