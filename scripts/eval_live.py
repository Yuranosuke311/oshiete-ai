"""live モード（Gemini）の判定を、人が付けた期待と比べる。料金がかかる。

使い方:
    DEMO_MODE=live uv run --env-file .env python scripts/eval_live.py [--limit 20] [--interval 4]

実行前に README のコスト見積もりで承認を取ること。1発話につき Gemini を1回呼ぶ。
使う発話は調整用（dev）だけ。test・test2 は調整に使わない決まりなので対象にしない。
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.genai import models as genai_models  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.dialogue import mock_evaluate, new_state  # noqa: E402
from app.evaluation import load_cases  # noqa: E402
from app.gemini_student import gemini_turn  # noqa: E402
from app.units import get_unit  # noqa: E402

MAX_CALLS = 40
PRICE_IN = 0.30 / 1_000_000
PRICE_OUT = 2.50 / 1_000_000


class Recorder:
    """Gemini の応答・使用トークン・エラーを記録する。

    gemini_turn は失敗を隠してモックに切り替えるため、ここで原因を残す。
    """

    def __init__(self) -> None:
        """generate_content を、記録つきのものに差し替える。"""
        self.tokens_in = 0
        self.tokens_out = 0
        self.error = ""
        original = genai_models.Models.generate_content

        def wrapped(models: genai_models.Models, **kwargs: Any) -> Any:
            self.error = ""
            try:
                response = original(models, **kwargs)
            except Exception as exc:
                self.error = f"{type(exc).__name__}: {str(exc)[:300]}"
                raise
            usage = response.usage_metadata
            if usage:
                self.tokens_in += usage.prompt_token_count or 0
                self.tokens_out += (usage.candidates_token_count or 0) + (
                    usage.thoughts_token_count or 0
                )
            return response

        genai_models.Models.generate_content = wrapped


def pick_cases(limit: int) -> list[dict]:
    """調整用の発話から、単元が偏らないように等間隔で選ぶ。

    Args:
        limit: 選ぶ数。

    Returns:
        発話のリスト。
    """
    cases = [c for c in load_cases() if c["split"] == "dev"]
    if limit >= len(cases):
        return cases
    return [cases[i * len(cases) // limit] for i in range(limit)]


def main() -> int:
    """発話ごとに判定し、一致率・応答時間・実費を表示する。

    Returns:
        終了コード。Gemini の失敗が1件でもあれば 1。
    """
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--interval", type=float, default=4.0, help="呼び出しの間隔（秒）")
    args = parser.parse_args()
    settings = get_settings()
    if settings.demo_mode != "live" or not settings.gemini_api_key:
        print("DEMO_MODE=live と GEMINI_API_KEY が必要です（Gemini は呼んでいません）")
        return 2
    cases = pick_cases(max(1, min(args.limit, MAX_CALLS)))
    recorder = Recorder()
    matched = mock_matched = false_met = failed = 0
    seconds: list[float] = []
    print(f"モデル: {settings.gemini_model} / {len(cases)} 発話")
    for case in cases:
        unit = get_unit(case["unit_id"])
        if unit is None:
            raise ValueError(f"単元が見つかりません: {case['unit_id']}")
        began = time.monotonic()
        result = gemini_turn(unit, new_state(unit), [], case["text"], settings)
        took = time.monotonic() - began
        if result.source != "gemini":
            failed += 1
            print(f"! 失敗: {recorder.error or '応答の形式が不正'}")
            if failed >= 3 and failed == len(seconds) + failed:
                print("最初から3回続けて失敗したため中止します")
                break
            continue
        seconds.append(took)
        want = {c.id: case["expect"].get(c.id, "none") for c in unit.criteria}
        got = {cid: cs.status for cid, cs in result.state.criteria.items()}
        matched += got == want
        mock_matched += mock_evaluate(unit, case["text"])[0] == want
        false_met += sum(1 for cid, lv in got.items() if lv == "met" and want[cid] != "met")
        print(f"{'o' if got == want else 'x'} {took:.1f}秒 {case['text']}")
        if got != want:
            print(f"    期待 {want}\n    判定 {got}")
        print(f"    返答 {result.reply}")
        time.sleep(max(0.0, args.interval - took))
    done = len(seconds)
    if done:
        print(f"\n一致: Gemini {matched}/{done}・モック {mock_matched}/{done}")
        print(f"納得の誤判定（Gemini）: {false_met} 件 / 失敗: {failed} 件")
        print(f"応答時間: 平均 {sum(seconds) / done:.1f}秒・最大 {max(seconds):.1f}秒")
    cost = recorder.tokens_in * PRICE_IN + recorder.tokens_out * PRICE_OUT
    print(f"トークン: 入力 {recorder.tokens_in}・出力 {recorder.tokens_out}（思考を含む）")
    print(f"有料枠での費用: ${cost:.4f}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
