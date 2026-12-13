"""判定の一致率を表示する。

使い方: uv run python scripts/eval_judgement.py [--misses]
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.evaluation import load_cases, score  # noqa: E402


def main() -> None:
    """調整用（dev）と評価用（test）ごとの一致率と、納得の誤判定の数を表示する。"""
    show_misses = "--misses" in sys.argv
    for split, s in sorted(score(load_cases()).items()):
        print(f"{split}: 一致 {s.matched}/{s.total}（{s.rate:.0%}）・納得の誤判定 {s.false_met} 件")
        if show_misses and split == "dev":
            for m in s.misses:
                print(f"  x {m['text']}\n    期待 {m['want']}\n    判定 {m['got']}")


if __name__ == "__main__":
    main()
