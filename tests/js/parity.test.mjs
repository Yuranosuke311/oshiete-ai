// 静的版のモック（static/mock_api.js）が Python と同じ結果を出すかを確かめる。
// 期待値は tests/fixtures/parity.json（`uv run python -m tests.make_parity` で作る）。
// 実行：node --test tests/js/parity.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const require = createRequire(import.meta.url);
const M = require(path.join(root, "static/mock_api.js"));
const readJson = (p) => JSON.parse(readFileSync(path.join(root, p), "utf-8"));

const units = Object.fromEntries(
  readdirSync(path.join(root, "samples/units")).filter((f) => f.endsWith(".json")).map((f) => {
    const u = readJson(`samples/units/${f}`);
    return [u.id, u];
  }),
);
const classData = readJson("samples/class_sessions.json");
const parity = readJson("tests/fixtures/parity.json");

test("発話ごとの質問・否定の除き方・判定・手がかりが Python と同じ", () => {
  for (const c of parity.cases) {
    const u = units[c.unit_id];
    assert.deepEqual(M.understand(c.text), c.said, c.text);
    const { levels, vague } = M.mockEvaluate(u, c.text);
    assert.deepEqual(levels, c.levels, c.text);
    assert.deepEqual(vague, c.vague, c.text);
    assert.deepEqual(M.mockClues(u, M.newState(u), c.text), c.clues, c.text);
  }
});

test("会話の流れ・振り返り・集計が Python と同じ", () => {
  for (const f of parity.flows) {
    const u = units[f.unit_id];
    let state = M.newState(u);
    for (const step of f.steps) {
      const res = M.mockTurn(u, state, step.utterance, 2);
      assert.deepEqual(res, step.response, `${f.unit_id}/${f.name}: ${step.utterance}`);
      state = res.state;
    }
    assert.deepEqual(M.buildReflection(u, state), f.reflection, `${f.unit_id}/${f.name}`);
    const record = M.sessionToRecord(u, state, f.overrides);
    assert.deepEqual(record, f.record, `${f.unit_id}/${f.name}`);
    const summary = M.summarizeRecords(u, [...(classData[u.id] || []), record], 1);
    assert.deepEqual(summary, f.summary, `${f.unit_id}/${f.name}`);
  }
});

test("モック API が /api/* と同じ形で答える", async () => {
  const api = M.createMockApi(Object.values(units), classData, { hintAfter: 2 });
  assert.equal((await api.request("/api/health")).mode, "static");
  assert.equal((await api.request("/api/units")).length, 3);
  const d = await api.request("/api/units/math6_fraction_div");
  assert.equal(d.criteria.length, 2);
  assert.ok(!("met_rules" in d.criteria[0]));
  const before = await api.request("/api/teacher/summary/sci6_plant");
  assert.equal(before.n, 28);
  await api.request("/api/teacher/sessions", { unit_id: "sci6_plant", state: d.initial_state, overrides: {} });
  assert.equal((await api.request("/api/teacher/summary/sci6_plant")).demo_sessions, 1);
  await assert.rejects(api.request("/api/turn", { unit_id: "math6_fraction_div", utterance: "", state: d.initial_state }));
  await assert.rejects(api.request("/api/units/nope"));
});

test("round1 は四捨五入（Python 側と同じ式）", () => {
  assert.equal(M.round1(4.25), 4.3);
  assert.equal(M.round1(3.14), 3.1);
});
