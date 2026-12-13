// おしえてAI：画面の制御（素の JavaScript）
const $ = (id) => document.getElementById(id);
const MOOD = {
  confused: { icon: "help", text: "わからない", cls: "" },
  doubtful: { icon: "contact_support", text: "うたがっている", cls: "md-tag--tertiary" },
  aha: { icon: "lightbulb", text: "気づいた", cls: "md-tag--primary" },
  convinced: { icon: "check_circle", text: "納得した", cls: "md-tag--primary" },
};
const STATUS = {
  none: { label: "まだ", icon: "radio_button_unchecked", cls: "" },
  partial: { label: "もう少し", icon: "pending", cls: "md-tag--tertiary" },
  met: { label: "納得", icon: "check_circle", cls: "md-tag--primary" },
};

const app = {
  units: [],
  unit: null, // 単元の詳細
  state: null, // SessionState（サーバーと往復）
  history: [],
  overrides: {}, // 先生が直した判定（条件 ID → 到達度）
  busy: false,
};

function esc(s) {
  return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}
const icon = (name, cls = "") => `<span class="material-symbols-outlined ${cls}" aria-hidden="true">${name}</span>`;
const tag = (s) => `<span class="md-tag ${s.cls}">${icon(s.icon)}${esc(s.label ?? s.text)}</span>`;
const initial = (name) => esc(String(name).charAt(0));

// 静的版（window.APP_MODE === "static"）では、/api/* をブラウザ内のモック（mock_api.js）で答える。
let mockApi = null;
async function loadMockApi() {
  const get = (p) => fetch(p).then((r) => { if (!r.ok) throw new Error(`${p}: ${r.status}`); return r.json(); });
  const [units, classData] = await Promise.all([get("data/units.json"), get("data/class_sessions.json")]);
  return MockApi.createMockApi(units, classData, { hintAfter: 2 });
}

async function api(path, body) {
  if (window.APP_MODE === "static") {
    mockApi = mockApi || await loadMockApi();
    return structuredClone(await mockApi.request(path, body && structuredClone(body)));
  }
  const res = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {});
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

function snackbar(text) {
  const el = $("snackbar");
  el.classList.remove("hidden");
  el.textContent = text;
  clearTimeout(snackbar.timer);
  snackbar.timer = setTimeout(() => el.classList.add("hidden"), 4000);
}

// ---- 画面切り替え ----
const tabs = () => [...document.querySelectorAll(".step")];

// focusHeading: ボタンで次の画面へ進んだときは、新しい画面の見出しにフォーカスを移す（タブで切り替えたときはタブに残す）
function show(step, { focusHeading = false } = {}) {
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${step}`));
  tabs().forEach((b) => {
    const on = b.dataset.step === step;
    b.setAttribute("aria-selected", String(on));
    b.tabIndex = on ? 0 : -1;
  });
  if (step === "teacher") loadTeacher();
  window.scrollTo({ top: 0 });
  if (focusHeading) $(`view-${step}`).querySelector("h2")?.focus({ preventScroll: true });
}
tabs().forEach((b) => b.addEventListener("click", () => !b.disabled && show(b.dataset.step)));
// タブの中は ← → Home End で移る（えらべないタブは飛ばす）
document.querySelector(".steps").addEventListener("keydown", (e) => {
  const list = tabs().filter((b) => !b.disabled);
  const i = list.indexOf(document.activeElement);
  if (i < 0) return;
  const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: list.length - 1 }[e.key];
  if (next === undefined) return;
  e.preventDefault();
  const b = list[(next + list.length) % list.length];
  b.focus();
  show(b.dataset.step);
});
function enableStep(step) { document.querySelector(`.step[data-step="${step}"]`).disabled = false; }

// ---- ① 単元選択 ----
const QUICK_START_UNIT = "math6_fraction_div";
const PRIVACY = {
  static: "判定はこのブラウザの中だけで行います。入力はサーバーにも Gemini にも送りません。",
  mock: "判定は手元のサーバーで行います。Gemini は使いません。",
  live: "生徒役の返事に Gemini API を使います。入力は Gemini に送られます。",
};

async function init() {
  try {
    await loadUnits();
  } catch (e) {
    showLoadError(e);
  }
}

function showLoadError(e) {
  const where = window.APP_MODE === "static" ? "デモのデータ（data/*.json）" : "サーバー";
  $("loadErrorText").textContent = `${where}に届きませんでした。通信の状態を確かめて、再読み込みしてください。（${e.message}）`;
  $("loadError").classList.remove("hidden");
  $("quickStartBtn").disabled = true;
}
$("reloadBtn").addEventListener("click", () => location.reload());

async function loadUnits() {
  const health = await api("/api/health");
  const badge = $("modeBadge");
  const live = health.mode === "live";
  const BADGE = {
    live: { cls: "md-tag--error", html: `${icon("cloud")}LIVE：${esc(health.model)}`, title: "Gemini API を呼びます" },
    static: { cls: "", html: `${icon("public")}公開デモ`, title: "ブラウザの中だけで判定します。入力はサーバーにも Gemini にも送りません" },
    mock: { cls: "", html: `${icon("cloud_off")}モックモード`, title: "API を呼びません" },
  };
  const b = BADGE[health.mode] || BADGE.mock;
  badge.className = `md-tag ${b.cls}`;
  badge.innerHTML = b.html;
  badge.title = b.title;
  $("judgeNote").classList.toggle("hidden", live);
  $("privacyText").textContent = PRIVACY[health.mode] || PRIVACY.mock;
  $("privacyNote").classList.remove("hidden");

  app.units = await api("/api/units");
  $("unitList").innerHTML = app.units.map((u, i) => `
    ${i ? '<hr class="md-divider">' : ""}
    <li><button class="md-list-item md-list-item--two-line md-state unit-item" data-id="${u.id}" aria-pressed="false">
      <span class="avatar">${initial(u.character)}</span>
      <span class="md-list-item__body">
        <span class="md-list-item__headline">${esc(u.title)}</span>
        <span class="md-list-item__supporting">${esc(u.grade)}・${esc(u.subject)}　生徒役：${esc(u.character)}</span>
      </span>
      ${icon("chevron_right", "md-list-item__leading")}
    </button></li>`).join("");
  $("unitList").querySelectorAll(".unit-item").forEach((b) => b.addEventListener("click", () => selectUnit(b.dataset.id)));
  $("tsUnit").innerHTML = app.units.map((u) => `<option value="${u.id}">${esc(u.grade)} ${esc(u.subject)}「${esc(u.title)}」</option>`).join("");
  $("tsUnit").addEventListener("change", loadTeacher);
  const quick = app.units.find((u) => u.id === QUICK_START_UNIT) || app.units[0];
  if (quick) {
    $("quickStartBtn").textContent = "";
    $("quickStartBtn").insertAdjacentHTML("beforeend", `${icon("play_arrow")}まず${esc(quick.title)}で試す`);
    $("quickStartBtn").dataset.id = quick.id;
    $("quickStartBtn").disabled = false;
  }
}

// 導線：単元をえらんで、そのまま教える画面へ
$("quickStartBtn").addEventListener("click", async (e) => {
  await selectUnit(e.currentTarget.dataset.id);
  startTeaching();
});

async function selectUnit(id) {
  document.querySelectorAll(".unit-item").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.id === id)));
  const u = await api(`/api/units/${id}`);
  app.unit = u;
  $("dAvatar").textContent = u.character.name.charAt(0);
  $("dName").textContent = `${u.character.name}（${u.grade}）`;
  $("dProfile").textContent = u.character.profile;
  $("dStyle").textContent = `話し方：${u.character.speech_style}`;
  $("dMis").textContent = `「${u.misconception.summary}」`;
  $("dMisDetails").innerHTML = u.misconception.details.map((d) => `<li>${esc(d)}</li>`).join("");
  $("dCriteria").innerHTML = u.criteria.map((c, i) => `
    <li class="md-list-item md-list-item--two-line">
      ${icon(`counter_${i + 1}`, "md-list-item__leading")}
      <div class="md-list-item__body">
        <div class="md-list-item__headline">${esc(c.label)}</div>
        <div class="md-list-item__supporting">${esc(c.description)}</div>
      </div>
    </li>`).join("");
  $("unitDetail").classList.remove("hidden");
  $("tsUnit").value = id;
}

$("startBtn").addEventListener("click", startTeaching);

// ---- ② 教える ----
function startTeaching() {
  const u = app.unit;
  app.state = structuredClone(u.initial_state);
  app.history = [{ role: "ai", text: u.opening }];
  $("tAvatar").textContent = u.character.name.charAt(0);
  $("tName").textContent = u.character.name;
  $("sName2").textContent = u.character.name;
  $("tUnit").textContent = `${u.grade} ${u.subject}「${u.title}」`;
  $("teachTitle").textContent = `${u.character.name}に「${u.title}」を教える`;
  $("chatLog").innerHTML = "";
  $("hintBox").classList.add("hidden");
  $("convincedBox").classList.add("hidden");
  $("judgeBox").textContent = "まだ発話がありません。";
  $("clueBox").innerHTML = "";
  app.overrides = {};
  setMood("confused");
  addMsg("ai", u.opening);
  speak(u.opening);
  $("presetList").innerHTML = u.presets.map((p) => `<button class="md-chip md-state" data-id="${p.id}" aria-pressed="false" title="${esc(p.text)}">${icon("chat_bubble")}${esc(p.label)}</button>`).join("");
  $("presetList").querySelectorAll(".md-chip").forEach((b) => b.addEventListener("click", () => {
    const p = u.presets.find((x) => x.id === b.dataset.id);
    b.setAttribute("aria-pressed", "true");
    b.querySelector(".material-symbols-outlined").textContent = "check";
    say(p.text);
  }));
  renderMeter([]);
  enableStep("teach");
  show("teach", { focusHeading: true });
}

function setMood(mood) {
  const m = MOOD[mood] || MOOD.confused;
  $("tMood").className = `md-tag ${m.cls}`;
  $("tMood").innerHTML = `${icon(m.icon)}${m.text}`;
}

function addMsg(role, text, source) {
  const u = app.unit;
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  const src = source && source !== "mock"
    ? `<div class="src md-label-small md-on-surface-variant">${source === "gemini" ? "Gemini の応答" : "Gemini に失敗したためモックで応答"}</div>`
    : "";
  div.innerHTML = role === "ai"
    ? `<div class="avatar avatar--small">${initial(u.character.name)}</div><div><div class="bubble">${esc(text)}</div>${src}</div>`
    : `<div class="bubble">${esc(text)}</div>`;
  $("chatLog").appendChild(div);
  $("chatLog").scrollTop = $("chatLog").scrollHeight;
}

function renderMeter(flashIds) {
  $("meter").innerHTML = app.unit.criteria.map((c) => {
    const st = STATUS[app.state.criteria[c.id].status];
    return `<li class="md-list-item ${flashIds.includes(c.id) ? "flash" : ""}">${tag(st)}<span class="md-list-item__body md-body-medium">${esc(c.label)}</span></li>`;
  }).join("");
}

function renderJudgement(j, vagueLabels) {
  const label = (id) => app.unit.criteria.find((c) => c.id === id)?.label || id;
  const items = [
    ...j.newly_met.map((id) => `<li>納得：${esc(label(id))}</li>`),
    ...j.newly_partial.map((id) => `<li>もう少し：${esc(label(id))}（理由がまだ）</li>`),
    ...vagueLabels.map((l) => `<li>あいまい：${esc(l)}</li>`),
  ];
  $("judgeBox").innerHTML = items.length ? `<ul>${items.join("")}</ul>` : "新しく説明できた条件はありません。";
}

// 判定の手がかり：まだ納得していない条件について、見つかった要素と足りない要素を見せる（モックのみ）
function renderClues(clues) {
  const label = (id) => app.unit.criteria.find((c) => c.id === id)?.label || id;
  const row = (ok, text) => `<div class="clue__row ${ok ? "found" : ""}">${icon(ok ? "check" : "close")}<span>${ok ? "見つかった" : "足りない"}：${esc(text)}</span></div>`;
  $("clueBox").innerHTML = (clues || []).map((c) => `
    <div><div class="clue__title">手がかり：${esc(label(c.criterion_id))}</div>
    ${c.found.map((f) => row(true, f)).join("")}${c.missing.map((m) => row(false, m)).join("")}</div>`).join("");
}

async function say(text) {
  text = text.trim();
  if (!text || app.busy || app.state.convinced) return;
  app.busy = true;
  addMsg("child", text);
  const typing = document.createElement("div");
  typing.className = "typing";
  typing.innerHTML = `<div class="md-progress-linear md-progress-linear--indeterminate"><span></span></div><span class="md-body-small md-on-surface-variant">${esc(app.unit.character.name)}が考えています</span>`;
  $("chatLog").appendChild(typing);
  try {
    const res = await api("/api/turn", { unit_id: app.unit.id, utterance: text, history: app.history, state: app.state });
    typing.remove();
    app.history.push({ role: "child", text }, { role: "ai", text: res.reply });
    app.state = res.state;
    addMsg("ai", res.reply, res.source);
    speak(res.reply);
    setMood(res.mood);
    renderMeter(res.judgement.newly_met);
    const newHits = res.state.vague_hits.filter((h) => h.turn === res.state.child_turns).map((h) => h.label);
    renderJudgement(res.judgement, newHits);
    renderClues(res.clues);
    $("hintBox").classList.toggle("hidden", !res.hint);
    if (res.hint) $("hintBox").innerHTML = `${icon("lightbulb")}<div><div class="md-title-small">ヒント</div><div class="md-body-medium">${esc(res.hint)}</div></div>`;
    if (res.state.convinced) {
      $("convincedBox").classList.remove("hidden");
      $("hintBox").classList.add("hidden");
      $("toReflectBtn").focus();
    }
  } catch (e) {
    typing.innerHTML = `<span class="md-body-small">エラーが起きました：${esc(e.message)}</span>`;
  } finally {
    app.busy = false;
  }
}

$("sayForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const v = $("sayInput").value;
  $("sayInput").value = "";
  say(v);
});
$("toReflectBtn").addEventListener("click", openReflection);
$("finishBtn").addEventListener("click", openReflection);
$("ttsToggle").addEventListener("click", (e) => {
  const b = e.currentTarget;
  const on = b.getAttribute("aria-pressed") !== "true";
  b.setAttribute("aria-pressed", String(on));
  b.querySelector(".material-symbols-outlined").textContent = on ? "check" : "volume_up";
  if (!on && window.speechSynthesis) speechSynthesis.cancel();
});

// 声：ブラウザの音声認識（本番は Gemini Live に置き換える）
(function setupMic() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const btn = $("micBtn");
  if (!SR) { btn.disabled = true; btn.title = "このブラウザは音声認識に対応していません"; return; }
  const rec = new SR();
  rec.lang = "ja-JP";
  rec.interimResults = true;
  rec.onresult = (e) => {
    const t = Array.from(e.results).map((r) => r[0].transcript).join("");
    $("sayInput").value = t;
    if (e.results[e.results.length - 1].isFinal) { $("sayInput").value = ""; say(t); }
  };
  rec.onend = () => btn.classList.remove("listening");
  btn.addEventListener("click", () => { btn.classList.add("listening"); rec.start(); });
})();

function speak(text) {
  if ($("ttsToggle").getAttribute("aria-pressed") !== "true" || !window.speechSynthesis) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "ja-JP";
  u.rate = 1.05;
  speechSynthesis.speak(u);
}

// ---- ③ ふりかえり ----
function itemHtml(it) {
  const evidence = it.evidence.map((e) => `<div class="md-evidence">${icon("record_voice_over")}<span>きみの発話：「${esc(e)}」</span></div>`).join("");
  return `<li class="md-list-item r-item"><div class="md-list-item__headline">${esc(it.label)}</div><div class="md-list-item__supporting">${esc(it.comment)}</div>${evidence}</li>`;
}
const listHtml = (items, emptyText) => items.map(itemHtml).join('<hr class="md-divider">') || `<li class="empty">${emptyText}</li>`;

async function openReflection() {
  if (!app.state || app.state.child_turns === 0) return;
  const r = await api("/api/reflection", { unit_id: app.unit.id, state: app.state });
  const name = app.unit.character.name;
  $("rSummary").textContent = r.convinced
    ? `${r.child_turns} 回の説明で、${name}は納得しました。どの説明が効いたか見てみましょう。`
    : `${r.child_turns} 回説明しました。${name}はまだ納得していません。どこを説明すればよいか見てみましょう。`;
  $("rGood").innerHTML = listHtml(r.good_points, "まだありません。");
  $("rVague").innerHTML = listHtml(r.vague_points, "あいまいな説明はありませんでした。");
  $("rNotYet").innerHTML = listHtml(r.not_yet, "");
  $("rNotYetWrap").classList.toggle("hidden", r.not_yet.length === 0);
  renderCheck();
  $("submitBtn").disabled = false;
  enableStep("reflect");
  show("reflect", { focusHeading: true });
}

// 先生の確認：条件ごとの判定を直す。直した値はクラスの集計に入る
function renderCheck() {
  const options = (selected) => ["met", "partial", "none"].map((v) => `<option value="${v}" ${v === selected ? "selected" : ""}>${STATUS[v].label}</option>`).join("");
  $("rCheck").innerHTML = app.unit.criteria.map((c) => {
    const judged = app.state.criteria[c.id].status;
    const now = app.overrides[c.id] || judged;
    return `<li class="md-list-item check-row ${now !== judged ? "changed" : ""}" data-id="${c.id}">
      <div class="md-list-item__body"><div class="md-list-item__headline">${esc(c.label)}</div>
      <div class="md-list-item__supporting">自動の判定：${STATUS[judged].label}<span class="check-mark">　→ 先生が直しました</span></div></div>
      <label class="md-body-small md-on-surface-variant">先生の判定 <select class="md-field__input" aria-label="${esc(c.label)}の先生の判定">${options(now)}</select></label>
    </li>`;
  }).join('<hr class="md-divider">');
  $("rCheck").querySelectorAll(".check-row").forEach((li) => li.querySelector("select").addEventListener("change", (e) => {
    const id = li.dataset.id;
    const judged = app.state.criteria[id].status;
    if (e.target.value === judged) delete app.overrides[id];
    else app.overrides[id] = e.target.value;
    li.classList.toggle("changed", e.target.value !== judged);
  }));
}

// この回の記録（試した人が自分で送れるように、テキストでコピーする。サーバーには集めない）
function recordText() {
  const u = app.unit;
  const name = u.character.name;
  const lines = [
    `おしえてAI の記録：${u.grade} ${u.subject}「${u.title}」`,
    `説明の回数：${app.state.child_turns} 回／${name}は${app.state.convinced ? "納得した" : "まだ納得していない"}`,
    "判定：",
    ...u.criteria.map((c) => {
      const judged = app.state.criteria[c.id].status;
      const fixed = app.overrides[c.id];
      return `- ${c.label}：${STATUS[judged].label}${fixed ? `（先生が「${STATUS[fixed].label}」に直した）` : ""}`;
    }),
    "会話：",
    ...app.history.map((m) => `${m.role === "child" ? "わたし" : name}：${m.text.replace(/\n/g, " ")}`),
  ];
  return lines.join("\n");
}

$("copyBtn").addEventListener("click", async () => {
  try {
    await navigator.clipboard.writeText(recordText());
    snackbar("この回の記録をコピーしました");
  } catch {
    snackbar("コピーできませんでした（ブラウザの設定を確かめてください）");
  }
});

$("againBtn").addEventListener("click", startTeaching);
$("submitBtn").addEventListener("click", async () => {
  $("submitBtn").disabled = true;
  await api("/api/teacher/sessions", { unit_id: app.unit.id, state: app.state, overrides: app.overrides });
  $("tsUnit").value = app.unit.id;
  show("teacher", { focusHeading: true });
  snackbar("このデモの回をクラスの集計に加えました");
});

// ---- ④ 先生の画面 ----
async function loadTeacher() {
  const id = $("tsUnit").value;
  if (!id) return;
  const s = await api(`/api/teacher/summary/${id}`);
  const kpi = (num, unit, label) => `<div class="md-card md-card--outlined"><div class="kpi__num">${num}<span class="md-body-medium"> ${unit}</span></div><div class="md-body-medium md-on-surface-variant">${label}</div></div>`;
  $("kpis").innerHTML = [
    kpi(s.n, "回", `教えた回数（うちデモ ${s.demo_sessions} 回）`),
    kpi(s.convinced, `/ ${s.n}`, "生徒役 AI が納得した回"),
    kpi(s.avg_turns_convinced ?? "-", "回", "納得までの平均の説明回数"),
    kpi(s.corrected_sessions, "回", "先生が判定を直した回"),
  ].join("");
  const pct = (v) => `${(100 * v) / s.n}%`;
  $("critBars").innerHTML = s.criteria.map((c) => `
    <div>
      <div class="bar-label md-body-medium"><span>${esc(c.label)}</span><span class="md-label-medium md-on-surface-variant">詰まった ${c.stuck} 人</span></div>
      <div class="bar" title="理由まで ${c.met} / 答え・用語だけ ${c.partial} / 触れていない ${c.none}">
        <span class="b-met" style="width:${pct(c.met)}"></span><span class="b-partial" style="width:${pct(c.partial)}"></span><span class="b-none" style="width:${pct(c.none)}"></span>
      </div>
      <div class="md-body-small md-on-surface-variant">理由まで ${c.met}・答え/用語だけ ${c.partial}・触れていない ${c.none}</div>
    </div>`).join("");
  $("vagueBars").innerHTML = s.vague.map((v) => `
    <div>
      <div class="bar-label md-body-medium"><span>${esc(v.label)}</span><span class="md-label-medium md-on-surface-variant">${v.count} 回</span></div>
      <div class="bar"><span class="b-vague" style="width:${pct(v.count)}"></span></div>
    </div>`).join("") || `<p class="empty">ありません。</p>`;
  $("examples").innerHTML = s.criteria.filter((c) => c.examples.length).map((c) => `
    <div class="ex-group"><div class="md-title-small">${esc(c.label)}</div>${c.examples.map((e) => `<div class="md-evidence">${icon("format_quote")}<span>${esc(e)}</span></div>`).join("")}</div>`).join("") || `<p class="empty">ありません。</p>`;
  $("studentTable").innerHTML = `<thead><tr><th>だれ</th><th>説明の回数</th><th>納得</th><th>詰まった条件</th><th>先生の修正</th></tr></thead><tbody>${
    [...s.students].reverse().map((r) => `<tr class="${r.student.startsWith("デモ") ? "demo" : ""}"><td>${esc(r.student)}</td><td>${r.child_turns}</td><td>${r.convinced ? "した" : "まだ"}</td><td>${esc(r.stuck.join("、") || "-")}</td><td>${esc((r.corrected || []).join("、") || "-")}</td></tr>`).join("")
  }</tbody>`;
}

// 途中の通信に失敗したときも、黙って止まらないように知らせる
window.addEventListener("unhandledrejection", (e) => snackbar(`うまく読み込めませんでした。再読み込みしてください（${e.reason?.message || e.reason}）`));

tabs().forEach((b) => { b.tabIndex = b.getAttribute("aria-selected") === "true" ? 0 : -1; });
init();
