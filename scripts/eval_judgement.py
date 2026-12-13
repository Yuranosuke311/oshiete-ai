"""判定の一致率を表示する。

使い方: uv run python scripts/eval_judgement.py [--misses [dev|test|test2]]

--misses で外れた発話を表示する（split を省くと dev）。test・test2 の外れた例は、
規則を直し終えてから記録のために見る。見た結果に合わせて規則を直さない。
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.evaluation import load_cases, score  # noqa: E402


def main() -> None:
    """split（dev・test・test2）ごとの一致率と、納得の誤判定の数を表示する。"""
    args = sys.argv[1:]
    show = None
    if "--misses" in args:
        rest = args[args.index("--misses") + 1 :]
        show = rest[0] if rest and not rest[0].startswith("-") else "dev"
    for split, s in sorted(score(load_cases()).items()):
        print(f"{split}: 一致 {s.matched}/{s.total}（{s.rate:.0%}）・納得の誤判定 {s.false_met} 件")
        if split == show:
            for m in s.misses:
                print(f"  x {m['text']}\n    期待 {m['want']}\n    判定 {m['got']}")


if __name__ == "__main__":
    main()
