// おしえてAI：ブラウザ内モック（静的版で /api/* の代わりに動く）
//
// app/dialogue.py・app/reflection.py・app/teacher.py のモック部分を JavaScript に移したもの。
// Python と同じ結果になることを tests/js/parity.test.mjs で確かめる（期待値は
// tests/make_parity.py が Python から作る）。片方を直したら、もう片方も直してテストを回す。
(function (root) {
  "use strict";

  const RANK = { none: 0, partial: 1, met: 2 };

  /** 判定用に NFKC で全角の数字・記号・英字をそろえ、空白を取り除く。 */
  function normalize(text) {
    return String(text).normalize("NFKC").replace(/\s+/g, "");
  }

  // ---- 説明として数えない部分（質問・否定）----
  // app/dialogue.py の understand と同じ規則で、正規表現の文字列も同じ。変えるときは両方を直す。
  const CLAUSE = /([^、。!?]*)([、。!?]?)/g;
  const ASK_MEANING = new RegExp(
    "(って|とは)(何|なに)(?=$|です|だ|の|か)|(って|とは)なん(?=です|だ|なの)"
    + "|どう(いう|ゆう)(こと|意味|いみ)(?=$|です|なの)",
  );
  const ASK_WHY = /なんで|どうして|なぜ/;
  const ASK_END = /(の|のかな|んだろう|んだろ)$/;
  const NEGATION_SRC =
    "(じゃ|では)(な(い|くて|く|かっ)|ありません)|(とは|とも|には|は|も|に)?関係(な(い|くて|く|かっ)|ありません)";
  const NEGATION = new RegExp(NEGATION_SRC);
  const NEGATED_START = "はがも";
  const NOT_ONLY = ["だけ", "ばかり"];
  const TENTATIVE = ["か", "の"];
  const GAP = "、";

  /** 節が質問か（言葉の意味をたずねる節か、「なんで・どうして・なぜ」でたずねる節）。 */
  function isQuestion(body, end, rest) {
    if (ASK_MEANING.test(body)) return true;
    const quoted = rest.startsWith("って") || rest.startsWith("と");
    if (end === "?" && !quoted && (ASK_WHY.test(body) || body.endsWith("って"))) return true;
    return ASK_WHY.test(body) && ASK_END.test(body);
  }

  /** 節から否定された部分を除く（「、」に置き換える）。 */
  function dropNegated(body, end) {
    const re = new RegExp(NEGATION_SRC, "g");
    let pos = 0;
    let m;
    while ((re.lastIndex = pos), (m = re.exec(body))) {
      const before = body.slice(0, m.index);
      const after = body.slice(m.index + m[0].length);
      const tentative = TENTATIVE.some((t) => after.startsWith(t)) || (!after && end === "?");
      if (NOT_ONLY.some((w) => before.endsWith(w)) || tentative) {
        pos = m.index + m[0].length;
        continue;
      }
      const start = Math.max(...[...NEGATED_START].map((c) => before.lastIndexOf(c))) + 1;
      body = body.slice(0, start) + GAP + after;
      pos = start + GAP.length;
    }
    return body;
  }

  /** 発話から、説明として数えない部分（質問・否定）を除く。 */
  function understand(utterance) {
    const text = normalize(utterance);
    let stated = "";
    let affirmed = "";
    for (const m of text.matchAll(CLAUSE)) {
      const body = m[1];
      const end = m[2];
      if (!body && !end) continue;
      if (isQuestion(body, end, text.slice(m.index + m[0].length))) continue;
      stated += body + end;
      affirmed += dropNegated(body, end) + end;
    }
    return { stated, affirmed };
  }

  function contains(said, keywords, patterns) {
    const has = (keyword) => {
      const k = normalize(keyword);
      return (NEGATION.test(k) ? said.stated : said.affirmed).includes(k);
    };
    return (keywords || []).some(has) || (patterns || []).some((p) => new RegExp(p).test(said.affirmed));
  }

  function ruleFound(rule, said) {
    return contains(said, rule.keywords, rule.patterns);
  }

  function newState(unit) {
    const criteria = {};
    for (const c of unit.criteria) criteria[c.id] = { status: "none", evidence: [] };
    return { criteria, vague_hits: [], child_turns: 0, stuck_turns: 0, convinced: false };
  }

  /** 要素の規則で発話を判定する。 */
  function mockEvaluate(unit, utterance) {
    const said = understand(utterance);
    const levels = {};
    for (const c of unit.criteria) {
      if (c.met_rules.every((r) => ruleFound(r, said))) levels[c.id] = "met";
      else if (contains(said, c.partial_keywords, c.partial_patterns)) levels[c.id] = "partial";
      else levels[c.id] = "none";
    }
    const vague = unit.vague_patterns.filter((p) => contains(said, p.keywords, [])).map((p) => p.id);
    return { levels, vague };
  }

  /** まだ納得していない条件について、見つかった要素と足りない要素を返す。 */
  function mockClues(unit, state, utterance) {
    const said = understand(utterance);
    const clues = [];
    for (const c of unit.criteria) {
      const cs = state.criteria[c.id] || { status: "none" };
      if (cs.status === "met") continue;
      clues.push({
        criterion_id: c.id,
        found: c.met_rules.filter((r) => ruleFound(r, said)).map((r) => r.label),
        missing: c.met_rules.filter((r) => !ruleFound(r, said)).map((r) => r.label),
      });
    }
    return clues;
  }

  function probe(unit, clues) {
    for (const clue of clues) {
      if (!clue.found.length || !clue.missing.length) continue;
      const c = unit.criteria.find((x) => x.id === clue.criterion_id);
      const rule = c.met_rules.find((r) => r.label === clue.missing[0]);
      if (rule.probe) return rule.probe;
    }
    return null;
  }

  function nextTarget(unit, state) {
    return unit.criteria.find((c) => (state.criteria[c.id] || { status: "none" }).status !== "met") || null;
  }

  /** 1発話の判定を状態に反映する。到達度は下がらない。 */
  function applyJudgement(unit, state, utterance, levels, vagueIds, hintAfter) {
    const next = structuredClone(state);
    for (const c of unit.criteria) if (!next.criteria[c.id]) next.criteria[c.id] = { status: "none", evidence: [] };
    next.child_turns += 1;
    const turn = next.child_turns;
    const judgement = { newly_met: [], newly_partial: [], vague: [] };

    for (const c of unit.criteria) {
      const level = levels[c.id] || "none";
      const cs = next.criteria[c.id];
      if (level === "none" || RANK[level] < RANK[cs.status]) continue;
      cs.evidence.push({ turn, text: utterance, level });
      if (RANK[level] > RANK[cs.status]) {
        cs.status = level;
        (level === "met" ? judgement.newly_met : judgement.newly_partial).push(c.id);
      }
    }

    if (!judgement.newly_met.length) {
      for (const vid of vagueIds) {
        const p = unit.vague_patterns.find((x) => x.id === vid);
        if (!p) continue;
        next.vague_hits.push({ pattern_id: vid, label: p.label, turn, text: utterance });
        judgement.vague.push(vid);
      }
    }

    next.stuck_turns = judgement.newly_met.length ? 0 : next.stuck_turns + 1;
    next.convinced = unit.criteria.every((c) => next.criteria[c.id].status === "met");

    let hint = null;
    const target = nextTarget(unit, next);
    if (!next.convinced && target && next.stuck_turns >= hintAfter) hint = target.hint;
    return { state: next, judgement, hint };
  }

  function decideMood(state, judgement, levels) {
    if (state.convinced) return "convinced";
    if (judgement.newly_met.length) return "aha";
    if (Object.values(levels).some((v) => v === "partial")) return "doubtful";
    return "confused";
  }

  function mockReply(unit, state, judgement, levels, clues) {
    const target = nextTarget(unit, state);
    if (judgement.newly_met.length) {
      const parts = judgement.newly_met.map((id) => unit.criteria.find((c) => c.id === id).on_met);
      parts.push(state.convinced ? unit.convinced_reply : target ? target.ask : "");
      return parts.filter((p) => p).join("\n");
    }
    const partial = unit.criteria.filter((c) => levels[c.id] === "partial" && state.criteria[c.id].status !== "met");
    if (partial.length) return partial[0].on_partial;
    const pr = probe(unit, clues);
    if (pr) return pr;
    const replies = judgement.vague
      .map((v) => unit.vague_patterns.find((p) => p.id === v).reply)
      .filter((r) => r);
    const n = unit.fallback_replies.length;
    const opener = replies.length ? replies[0] : unit.fallback_replies[(((state.child_turns - 1) % n) + n) % n];
    return target ? `${opener}\n${target.ask}` : opener;
  }

  function mockTurn(unit, state, utterance, hintAfter) {
    const { levels, vague } = mockEvaluate(unit, utterance);
    const r = applyJudgement(unit, state, utterance, levels, vague, hintAfter);
    const clues = mockClues(unit, r.state, utterance);
    return {
      reply: mockReply(unit, r.state, r.judgement, levels, clues),
      mood: decideMood(r.state, r.judgement, levels),
      state: r.state,
      judgement: r.judgement,
      hint: r.hint,
      clues,
      source: "mock",
    };
  }

  /** 振り返り（採点はしない。どの発話からそう言えるかを添える）。 */
  function buildReflection(unit, state) {
    const good = [];
    const vague = [];
    const notYet = [];
    for (const c of unit.criteria) {
      const cs = state.criteria[c.id];
      if (!cs) continue;
      const metTexts = cs.evidence.filter((e) => e.level === "met").map((e) => e.text);
      const partialTexts = cs.evidence.filter((e) => e.level === "partial").map((e) => e.text);
      if (cs.status === "met") good.push({ label: c.label, comment: c.good_feedback, evidence: metTexts.slice(0, 1) });
      else notYet.push({ label: c.label, comment: `${c.missing_feedback}（ヒント：${c.hint}）`, evidence: [] });
      if (partialTexts.length) {
        const after = cs.status === "met" ? "そのあと理由まで説明できました。" : "";
        vague.push({
          label: `${c.label}：答えや用語だけになっていた`,
          comment: `結論や言葉は言えていましたが、理由がまだでした。${after}`,
          evidence: partialTexts,
        });
      }
    }
    for (const p of unit.vague_patterns) {
      const texts = state.vague_hits.filter((h) => h.pattern_id === p.id).map((h) => h.text);
      if (texts.length) vague.push({ label: p.label, comment: p.suggestion, evidence: texts });
    }
    return { convinced: state.convinced, child_turns: state.child_turns, good_points: good, vague_points: vague, not_yet: notYet };
  }

  function round1(value) {
    return Math.floor(value * 10 + 0.5) / 10;
  }

  /** デモのセッションを集計用レコードにする。先生が直した判定があればそちらを使う。 */
  function sessionToRecord(unit, state, overrides) {
    overrides = overrides || {};
    const criteria = {};
    const stuck = [];
    const examples = {};
    const corrected = [];
    for (const c of unit.criteria) {
      const cs = state.criteria[c.id];
      const judged = cs ? cs.status : "none";
      const status = overrides[c.id] || judged;
      if (status !== judged) corrected.push({ criterion_id: c.id, from: judged, to: status });
      criteria[c.id] = status;
      const partial = cs ? cs.evidence.filter((e) => e.level === "partial").map((e) => e.text) : [];
      if (status !== "met" || partial.length) stuck.push(c.id);
      if (partial.length) examples[c.id] = partial[0];
    }
    const vague = [...new Set(state.vague_hits.map((h) => h.pattern_id))].sort();
    return {
      student: "デモ（いま教えた人）",
      child_turns: state.child_turns,
      convinced: state.convinced,
      criteria,
      stuck,
      vague,
      stuck_utterances: examples,
      corrected,
    };
  }

  function stableSortDesc(items, key) {
    return items.map((x, i) => [x, i]).sort((a, b) => key(b[0]) - key(a[0]) || a[1] - b[1]).map((p) => p[0]);
  }

  function summarizeRecords(unit, records, demoCount) {
    const n = records.length;
    const convinced = records.filter((r) => r.convinced);
    const avg = convinced.length ? round1(convinced.reduce((s, r) => s + r.child_turns, 0) / convinced.length) : null;

    const criteria = stableSortDesc(unit.criteria.map((c) => {
      const counts = { met: 0, partial: 0, none: 0 };
      for (const r of records) counts[r.criteria[c.id] || "none"] += 1;
      const examples = records.filter((r) => c.id in r.stuck_utterances).map((r) => r.stuck_utterances[c.id]);
      return {
        id: c.id,
        label: c.label,
        ...counts,
        stuck: records.filter((r) => r.stuck.includes(c.id)).length,
        examples: [...new Set(examples)].slice(0, 4),
      };
    }), (x) => x.stuck);

    const labels = Object.fromEntries(unit.vague_patterns.map((p) => [p.id, p.label]));
    const vagueCounts = new Map();
    for (const r of records) for (const pid of r.vague) vagueCounts.set(pid, (vagueCounts.get(pid) || 0) + 1);
    const vague = stableSortDesc([...vagueCounts.entries()].map(([pid, cnt]) => ({ id: pid, label: labels[pid] || pid, count: cnt })), (x) => x.count);

    const critLabels = Object.fromEntries(unit.criteria.map((c) => [c.id, c.label]));
    const students = records.map((r) => ({
      student: r.student,
      child_turns: r.child_turns,
      convinced: r.convinced,
      stuck: r.stuck.map((s) => critLabels[s] || s),
      corrected: (r.corrected || []).map((x) => critLabels[x.criterion_id] || x.criterion_id),
    }));
    return {
      unit_id: unit.id,
      n,
      convinced: convinced.length,
      avg_turns_convinced: avg,
      criteria,
      vague,
      students,
      demo_sessions: demoCount,
      corrected_sessions: records.filter((r) => (r.corrected || []).length).length,
    };
  }

  function unitSummary(u) {
    return { id: u.id, subject: u.subject, grade: u.grade, title: u.title, character: u.character.name, avatar: u.character.avatar };
  }

  function unitDetail(u) {
    return {
      id: u.id,
      subject: u.subject,
      grade: u.grade,
      title: u.title,
      character: { ...u.character },
      misconception: { ...u.misconception },
      criteria: u.criteria.map((c) => ({ id: c.id, label: c.label, description: c.description })),
      opening: u.opening,
      presets: u.presets.map((p) => ({ ...p })),
      initial_state: newState(u),
    };
  }

  /**
   * /api/* と同じ形で答えるモック。データは静的版の data/ から読む。
   * 先生の画面に加えたデモの回は、このページを開いている間だけ残る（ほかの人とは共有しない）。
   */
  function createMockApi(units, classData, options) {
    const hintAfter = (options && options.hintAfter) || 2;
    const byId = Object.fromEntries(units.map((u) => [u.id, u]));
    const demo = {};
    const unitOr404 = (id) => {
      const u = byId[id];
      if (!u) throw new Error("404 単元が見つかりません");
      return u;
    };
    return {
      async request(path, body) {
        let m;
        if (path === "/api/health") return { mode: "static", model: "" };
        if (path === "/api/units") return units.map(unitSummary);
        if ((m = path.match(/^\/api\/units\/([\w-]+)$/))) return unitDetail(unitOr404(m[1]));
        if (path === "/api/turn") {
          const u = unitOr404(body.unit_id);
          const text = String(body.utterance || "");
          if (text.length < 1 || text.length > 500) throw new Error("422 発話は1〜500文字にしてください");
          return mockTurn(u, body.state || newState(u), text, hintAfter);
        }
        if (path === "/api/reflection") return buildReflection(unitOr404(body.unit_id), body.state);
        if (path === "/api/teacher/sessions") {
          const u = unitOr404(body.unit_id);
          (demo[u.id] = demo[u.id] || []).push(sessionToRecord(u, body.state, body.overrides));
          return { ok: true };
        }
        if ((m = path.match(/^\/api\/teacher\/summary\/([\w-]+)$/))) {
          const u = unitOr404(m[1]);
          const extra = demo[u.id] || [];
          return summarizeRecords(u, [...(classData[u.id] || []), ...extra], extra.length);
        }
        throw new Error(`404 ${path}`);
      },
    };
  }

  const api = {
    normalize, understand, newState, mockEvaluate, mockClues, applyJudgement, mockTurn, buildReflection,
    sessionToRecord, summarizeRecords, round1, createMockApi,
  };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.MockApi = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
