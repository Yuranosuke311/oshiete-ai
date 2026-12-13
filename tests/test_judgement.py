from fastapi.testclient import TestClient

from app.evaluation import load_cases, score
from app.main import app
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
