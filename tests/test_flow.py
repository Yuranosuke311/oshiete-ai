from fastapi.testclient import TestClient

from app.main import app
from app.units import load_units

client = TestClient(app)


def _talk(unit_id: str, preset_ids: list[str]) -> list[dict]:
    detail = client.get(f"/api/units/{unit_id}").json()
    presets = {p["id"]: p["text"] for p in detail["presets"]}
    state = detail["initial_state"]
    history = [{"role": "ai", "text": detail["opening"]}]
    results = []
    for pid in preset_ids:
        res = client.post(
            "/api/turn",
            json={
                "unit_id": unit_id,
                "utterance": presets[pid],
                "history": history,
                "state": state,
            },
        ).json()
        history += [{"role": "child", "text": presets[pid]}, {"role": "ai", "text": res["reply"]}]
        state = res["state"]
        results.append(res)
    return results


def test_health_is_mock_by_default():
    assert client.get("/api/health").json()["mode"] == "mock"


def test_units_listed():
    ids = [u["id"] for u in client.get("/api/units").json()]
    assert set(ids) == {"math6_fraction_div", "sci9_falling", "sci6_plant"}


def test_rule_only_is_not_convincing():
    res = _talk("math6_fraction_div", ["p1"])[0]
    assert res["state"]["convinced"] is False
    assert res["judgement"]["newly_partial"] == ["why_reciprocal"]
    assert "rule_only" in res["judgement"]["vague"]
    assert res["mood"] == "doubtful"


def test_hint_appears_when_stuck():
    results = _talk("math6_fraction_div", ["p1", "p5"])
    assert results[0]["hint"] is None
    assert results[1]["hint"]


def test_convinced_only_after_all_reasons():
    for unit_id, path in {
        "math6_fraction_div": ["p1", "p2", "p3", "p4"],
        "sci9_falling": ["p1", "p2", "p3", "p4"],
        "sci6_plant": ["p1", "p2", "p3", "p4"],
    }.items():
        results = _talk(unit_id, path)
        assert [r["state"]["convinced"] for r in results] == [False, False, False, True], unit_id
        assert results[-1]["mood"] == "convinced"


def test_status_never_goes_down():
    results = _talk("math6_fraction_div", ["p3", "p5"])
    assert results[1]["state"]["criteria"]["why_bigger"]["status"] == "met"


def test_reflection_shows_evidence():
    state = _talk("math6_fraction_div", ["p1", "p2", "p3", "p4"])[-1]["state"]
    ref = client.post(
        "/api/reflection", json={"unit_id": "math6_fraction_div", "state": state}
    ).json()
    assert len(ref["good_points"]) == 2
    assert all(item["evidence"] for item in ref["good_points"])
    assert any("ルール" in e for item in ref["vague_points"] for e in item["evidence"])
    assert ref["not_yet"] == []


def test_teacher_summary_and_submit():
    before = client.get("/api/teacher/summary/sci6_plant").json()
    assert before["n"] == 28
    state = _talk("sci6_plant", ["p1"])[-1]["state"]
    client.post("/api/teacher/sessions", json={"unit_id": "sci6_plant", "state": state})
    after = client.get("/api/teacher/summary/sci6_plant").json()
    assert after["n"] == 29
    assert after["demo_sessions"] == 1


def test_units_have_enough_material():
    for unit in load_units().values():
        assert len(unit.presets) >= 4
        assert len(unit.criteria) >= 2


def test_free_text_with_other_wording_is_met():
    detail = client.get("/api/units/math6_fraction_div").json()
    res = client.post(
        "/api/turn",
        json={
            "unit_id": "math6_fraction_div",
            "utterance": "わる数を1にしたいから、わられる数とわる数の両方に同じ数をかけるんだよ。",
            "history": [],
            "state": detail["initial_state"],
        },
    ).json()
    assert res["judgement"]["newly_met"] == ["why_reciprocal"]


def test_rule_only_gets_specific_reply():
    results = _talk("math6_fraction_div", ["p5"])
    assert "ルールだから" in results[0]["reply"] or "先生がそう言った" in results[0]["reply"]


def test_met_criterion_does_not_collect_later_partial():
    state = _talk("sci6_plant", ["p3", "p4"])[-1]["state"]
    evidence = state["criteria"]["leaf_makes_starch"]["evidence"]
    assert [e["level"] for e in evidence] == ["met"]
