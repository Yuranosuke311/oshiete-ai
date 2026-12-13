import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import dialogue
from app.evaluation import load_cases, score, validate_case
from app.main import app
from app.units import get_unit
from tests.make_parity import FIXTURE, build, dump

client = TestClient(app)


def _turn(unit_id: str, text: str, state: dict | None = None) -> dict:
    if state is None:
        state = client.get(f"/api/units/{unit_id}").json()["initial_state"]
    return client.post(
        "/api/turn", json={"unit_id": unit_id, "utterance": text, "history": [], "state": state}
    ).json()


def test_eval_rate_and_no_false_met():
    result = score(load_cases())
    assert result["test"].rate >= 0.8
    assert result["dev"].rate >= 0.9
    assert result["test"].false_met == 0
    assert result["dev"].false_met == 0


def test_single_keyword_is_not_met_anymore():
    res = _turn("math6_fraction_div", "1/2を入れると計算が変わるんだよ")
    assert res["judgement"]["newly_met"] == []


def test_clues_show_found_and_missing():
    res = _turn("math6_fraction_div", "1/2を入れると計算が変わるんだよ")
    clue = next(c for c in res["clues"] if c["criterion_id"] == "why_bigger")
    assert clue["found"] == ["わる数（1/2）をひとまとまりとして見る"]
    assert clue["missing"] == ["数える考え方（いくつ入るか・〜こ分）"]
    # 要素の一部だけ見つかったときは、足りない要素について聞き返す
    assert res["reply"] == "1/2 の話なのはわかるけど、それでどうして答えが大きくなるの？"


def test_clues_skip_met_criteria():
    res = _turn("sci9_falling", "空気の抵抗だよ")
    assert [c["criterion_id"] for c in res["clues"]] == ["same_without_air"]


def test_counting_with_units_is_met():
    res = _turn("math6_fraction_div", "ピザ2枚を半分ずつに切ったら4切れになるよね")
    assert res["judgement"]["newly_met"] == ["why_bigger"]


def test_teacher_override_goes_to_summary():
    state = _turn("sci9_falling", "形がひらひらしてるからだよ")["state"]
    before = client.get("/api/teacher/summary/sci9_falling").json()
    client.post(
        "/api/teacher/sessions",
        json={
            "unit_id": "sci9_falling",
            "state": state,
            "overrides": {"air_resistance": "met", "unknown": "met"},
        },
    )
    after = client.get("/api/teacher/summary/sci9_falling").json()
    assert after["corrected_sessions"] == before["corrected_sessions"] + 1
    demo = after["students"][-1]
    assert demo["corrected"] == ["羽が遅いのは重さではなく空気の抵抗のため"]
    assert demo["convinced"] is False
    air = next(c for c in after["criteria"] if c["id"] == "air_resistance")
    assert (
        air["met"] == next(c for c in before["criteria"] if c["id"] == "air_resistance")["met"] + 1
    )


def test_override_rejects_unknown_status():
    state = _turn("sci9_falling", "こんにちは")["state"]
    res = client.post(
        "/api/teacher/sessions",
        json={"unit_id": "sci9_falling", "state": state, "overrides": {"air_resistance": "ok"}},
    )
    assert res.status_code == 422


def test_parity_fixture_up_to_date():
    # 古いときは `uv run python -m tests.make_parity` で作り直し、node のテストも回す
    assert FIXTURE.read_text(encoding="utf-8") == dump(build())


@pytest.mark.parametrize(
    ("unit_id", "text"),
    [
        ("math6_fraction_div", "ひっくり返すってどういうこと？"),
        ("math6_fraction_div", "なんで逆数をかけるの？"),
        ("sci6_plant", "日光が当たった葉ででんぷんができるってどういうこと？"),
        ("sci9_falling", "空気の抵抗ってなに？"),
        ("sci9_falling", "空気の抵抗じゃないよ"),
        ("sci9_falling", "空気の抵抗は関係ないよ"),
        ("sci6_plant", "日光じゃなくて水だよ"),
    ],
)
def test_questions_and_negations_are_not_explanations(unit_id, text):
    levels, _ = dialogue.mock_evaluate(get_unit(unit_id), text)
    assert set(levels.values()) == {"none"}


@pytest.mark.parametrize(
    ("unit_id", "text", "criterion", "level"),
    [
        # 否定のあとで言い直した説明・誤解を否定する説明・問いかけながらの説明は数える
        ("sci9_falling", "重さじゃなくて空気の抵抗のせいだよ", "air_resistance", "met"),
        ("sci9_falling", "空気の抵抗だけじゃなくて、形も関係あるよ", "air_resistance", "met"),
        ("sci9_falling", "重さは関係ないよ", "same_without_air", "partial"),
        (
            "math6_fraction_div",
            "1の中に1/2はいくつ入る？2こだよね。だから2の中には4こ入るんだよ",
            "why_bigger",
            "met",
        ),
    ],
)
def test_explanations_around_questions_and_negations_still_count(unit_id, text, criterion, level):
    levels, _ = dialogue.mock_evaluate(get_unit(unit_id), text)
    assert levels[criterion] == level


def test_js_uses_same_question_and_negation_patterns():
    js = (Path(__file__).resolve().parent.parent / "static" / "mock_api.js").read_text(
        encoding="utf-8"
    )
    for pattern in (dialogue._NEGATION, dialogue._ASK_WHY, dialogue._ASK_END, dialogue._CLAUSE):
        assert pattern.pattern in js, pattern.pattern
    # ASK_MEANING は JS で2行に分けて書いているので、つなげて比べる
    joined = "".join(re.findall(r'"([^"]*)"', js.split("const ASK_MEANING")[1].split(");")[0]))
    assert joined == dialogue._ASK_MEANING.pattern


def test_validate_case_rejects_typos():
    ok = {"split": "test2", "unit_id": "sci9_falling", "text": "空気の抵抗", "expect": {}}
    validate_case(ok)
    for bad in (
        {**ok, "unit_id": "nope"},
        {**ok, "split": "test3"},
        {**ok, "text": " "},
        {**ok, "expect": {"air": "met"}},
        {**ok, "expect": {"air_resistance": "ok"}},
    ):
        with pytest.raises(ValueError):
            validate_case(bad)
