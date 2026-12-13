"""生徒役 AI の対話ロジック。

納得するかどうかは、AI の気分ではなく「納得条件がすべて met になったか」で機械的に決める。
モックはキーワードで各条件を判定し、samples の固定セリフを返す。
live は Gemini に条件ごとの判定とセリフを JSON で返させ、状態の更新はモックと同じ関数で行う。
"""

import re
import unicodedata
from typing import NamedTuple

from app.config import Settings
from app.models import (
    Clue,
    Criterion,
    CriterionState,
    Evidence,
    Judgement,
    Message,
    Mood,
    Rule,
    SessionState,
    Status,
    TurnResponse,
    Unit,
    VagueHit,
)

_RANK: dict[Status, int] = {"none": 0, "partial": 1, "met": 2}


def normalize(text: str) -> str:
    """判定用に NFKC で全角の数字・記号・英字をそろえ、空白を取り除く。

    静的版（static/mock_api.js）も同じ処理をする。変えるときは両方を直す。

    Args:
        text: 子どもの発話。

    Returns:
        正規化した文字列。
    """
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


# ---- 説明として数えない部分（質問・否定）--------------------------------------------
# 静的版（static/mock_api.js）も同じ規則・同じ正規表現の文字列にしてある。変えるときは両方を直す。
# 発話を「、。!?」で区切り（区切り＝節）、節ごとに次のように扱う。
# - 質問の節（「〜って何？」「どういうこと？」「なんで〜の？」）は丸ごと除く
# - 否定（「〜じゃない」「〜ではなく」「〜は関係ない」）は、否定された部分（直前の「は・が・も」
#   または節の始まりから否定の語まで）を除く。「〜だけじゃなく」（〜だけでなく）と
#   「〜じゃないかな」「〜じゃない？」（自信のない言い方）は否定として扱わない
# - キーワード自体が否定を含むもの（「重さは関係ない」など、誤解を否定する説明）は、
#   否定を除く前の文に対して照合する

_CLAUSE = re.compile(r"([^、。!?]*)([、。!?]?)")
# 「〜って何？」「〜とは何か」「どういうこと？」など、言葉の意味をたずねる節
_ASK_MEANING = re.compile(
    r"(って|とは)(何|なに)(?=$|です|だ|の|か)|(って|とは)なん(?=です|だ|なの)"
    r"|どう(いう|ゆう)(こと|意味|いみ)(?=$|です|なの)"
)
_ASK_WHY = re.compile(r"なんで|どうして|なぜ")
_ASK_END = re.compile(r"(の|のかな|んだろう|んだろ)$")
_NEGATION = re.compile(
    r"(じゃ|では)(な(い|くて|く|かっ)|ありません)|(とは|とも|には|は|も|に)?関係(な(い|くて|く|かっ)|ありません)"
)
_NEGATED_START = "はがも"
_NOT_ONLY = ("だけ", "ばかり")
_TENTATIVE = ("か", "の")
_GAP = "、"


class Said(NamedTuple):
    """判定に使う発話（normalize 済み）。

    Attributes:
        stated: 質問の節を除いた文。否定を含むキーワードはこちらで照合する。
        affirmed: stated から否定された部分も除いた文。それ以外のキーワードと正規表現で照合する。
    """

    stated: str
    affirmed: str


def _is_question(body: str, end: str, rest: str) -> bool:
    """節が質問か。

    Args:
        body: 節の本文（区切りの記号を除く）。
        end: 節の区切りの記号（なければ空文字）。
        rest: この節のあとに続く文字列。

    Returns:
        言葉の意味をたずねる節、または「なんで・どうして・なぜ」でたずねる節なら True。
        「〜いくつ入る？」のような問いかけながらの説明は質問にしない。
    """
    if _ASK_MEANING.search(body):
        return True
    quoted = rest.startswith(("って", "と"))  # 「なんで？って思うよね」は引用
    if end == "?" and not quoted and (_ASK_WHY.search(body) or body.endswith("って")):
        return True
    return bool(_ASK_WHY.search(body) and _ASK_END.search(body))


def _drop_negated(body: str, end: str) -> str:
    """節から否定された部分を除く。

    Args:
        body: 節の本文。
        end: 節の区切りの記号。

    Returns:
        否定された部分を「、」に置き換えた本文。
    """
    pos = 0
    while m := _NEGATION.search(body, pos):
        before, after = body[: m.start()], body[m.end() :]
        tentative = after.startswith(_TENTATIVE) or (not after and end == "?")
        if before.endswith(_NOT_ONLY) or tentative:
            pos = m.end()
            continue
        start = max(before.rfind(c) for c in _NEGATED_START) + 1
        body = body[:start] + _GAP + after
        pos = start + len(_GAP)
    return body


def understand(utterance: str) -> Said:
    """発話から、説明として数えない部分（質問・否定）を除く。

    Args:
        utterance: 子どもの発話。

    Returns:
        判定に使う発話。
    """
    text = normalize(utterance)
    stated: list[str] = []
    affirmed: list[str] = []
    for m in _CLAUSE.finditer(text):
        body, end = m.group(1), m.group(2)
        if not body and not end:
            continue
        if _is_question(body, end, text[m.end() :]):
            continue
        stated.append(body + end)
        affirmed.append(_drop_negated(body, end) + end)
    return Said(stated="".join(stated), affirmed="".join(affirmed))


def _contains(said: Said, keywords: list[str], patterns: list[str]) -> bool:
    """キーワードのどれかが含まれるか、正規表現のどれかが当てはまるか。"""

    def has(keyword: str) -> bool:
        k = normalize(keyword)
        return k in (said.stated if _NEGATION.search(k) else said.affirmed)

    return any(has(k) for k in keywords) or any(re.search(p, said.affirmed) for p in patterns)


def rule_found(rule: Rule, said: Said) -> bool:
    """納得に必要な要素1つが、発話に見つかるか。

    Args:
        rule: 要素。
        said: understand した発話。

    Returns:
        見つかれば True。
    """
    return _contains(said, rule.keywords, rule.patterns)


def new_state(unit: Unit) -> SessionState:
    """単元の納得条件をすべて none にした初期状態を作る。

    Args:
        unit: 単元。

    Returns:
        初期状態。
    """
    return SessionState(criteria={c.id: CriterionState() for c in unit.criteria})


def mock_evaluate(unit: Unit, utterance: str) -> tuple[dict[str, Status], list[str]]:
    """要素の規則で発話を判定する（モック用）。

    条件の要素（met_rules）がすべて見つかれば met、partial_keywords / partial_patterns に
    当てはまれば partial、どちらでもなければ none。質問・否定の部分は数えない（understand）。

    Args:
        unit: 単元。
        utterance: 子どもの発話。

    Returns:
        条件 ID ごとのこの発話の到達度と、当てはまったあいまいパターン ID の組。
    """
    said = understand(utterance)
    levels: dict[str, Status] = {}
    for c in unit.criteria:
        if all(rule_found(r, said) for r in c.met_rules):
            levels[c.id] = "met"
        elif _contains(said, c.partial_keywords, c.partial_patterns):
            levels[c.id] = "partial"
        else:
            levels[c.id] = "none"
    vague = [p.id for p in unit.vague_patterns if _contains(said, p.keywords, [])]
    return levels, vague


def mock_clues(unit: Unit, state: SessionState, utterance: str) -> list[Clue]:
    """まだ納得していない条件について、この発話で見つかった要素と足りない要素を返す。

    Args:
        unit: 単元。
        state: 更新後の状態。
        utterance: 子どもの発話。

    Returns:
        条件ごとの手がかり。納得済みの条件は含めない。
    """
    said = understand(utterance)
    clues: list[Clue] = []
    for c in unit.criteria:
        if state.criteria.get(c.id, CriterionState()).status == "met":
            continue
        found = [r.label for r in c.met_rules if rule_found(r, said)]
        missing = [r.label for r in c.met_rules if not rule_found(r, said)]
        clues.append(Clue(criterion_id=c.id, found=found, missing=missing))
    return clues


def _probe(unit: Unit, clues: list[Clue]) -> str | None:
    """要素の一部だけが見つかった条件について、足りない要素の聞き返しを返す。"""
    by_id = {c.id: c for c in unit.criteria}
    for clue in clues:
        if not clue.found or not clue.missing:
            continue
        rules = {r.label: r for r in by_id[clue.criterion_id].met_rules}
        probe = rules[clue.missing[0]].probe
        if probe:
            return probe
    return None


def apply_judgement(
    unit: Unit,
    state: SessionState,
    utterance: str,
    levels: dict[str, Status],
    vague_ids: list[str],
    hint_after: int,
) -> tuple[SessionState, Judgement, str | None]:
    """1発話の判定を状態に反映する。到達度は下がらない。

    Args:
        unit: 単元。
        state: これまでの状態。
        utterance: 子どもの発話。
        levels: この発話での条件ごとの到達度。
        vague_ids: この発話で当てはまったあいまいパターン ID。
        hint_after: 進展がないまま何回続いたらヒントを出すか。

    Returns:
        新しい状態、このターンの判定、子ども向けヒント（なければ None）の組。
    """
    new = state.model_copy(deep=True)
    for c in unit.criteria:
        new.criteria.setdefault(c.id, CriterionState())
    new.child_turns += 1
    turn = new.child_turns
    judgement = Judgement()

    for c in unit.criteria:
        level = levels.get(c.id, "none")
        cs = new.criteria[c.id]
        # 到達済みより低い判定は根拠として残さない（納得済みの条件に「あいまい」を付けない）
        if level == "none" or _RANK[level] < _RANK[cs.status]:
            continue
        cs.evidence.append(Evidence(turn=turn, text=utterance, level=level))
        if _RANK[level] > _RANK[cs.status]:
            cs.status = level
            (judgement.newly_met if level == "met" else judgement.newly_partial).append(c.id)

    # 新しく納得した条件がない発話だけ「あいまい」として拾う
    if not judgement.newly_met:
        patterns = {p.id: p for p in unit.vague_patterns}
        for vid in vague_ids:
            if vid in patterns:
                new.vague_hits.append(
                    VagueHit(pattern_id=vid, label=patterns[vid].label, turn=turn, text=utterance)
                )
                judgement.vague.append(vid)

    new.stuck_turns = 0 if judgement.newly_met else new.stuck_turns + 1
    new.convinced = all(new.criteria[c.id].status == "met" for c in unit.criteria)

    hint = None
    target = next_target(unit, new)
    if not new.convinced and target is not None and new.stuck_turns >= hint_after:
        hint = target.hint
    return new, judgement, hint


def next_target(unit: Unit, state: SessionState) -> Criterion | None:
    """次に説明してほしい（まだ met でない）条件を返す。

    Args:
        unit: 単元。
        state: 現在の状態。

    Returns:
        最初の未達の条件。すべて met なら None。
    """
    for c in unit.criteria:
        if state.criteria.get(c.id, CriterionState()).status != "met":
            return c
    return None


def decide_mood(state: SessionState, judgement: Judgement, levels: dict[str, Status]) -> Mood:
    """生徒役 AI の表情を決める。

    Args:
        state: 更新後の状態。
        judgement: このターンの判定。
        levels: この発話での条件ごとの到達度。

    Returns:
        表情。
    """
    if state.convinced:
        return "convinced"
    if judgement.newly_met:
        return "aha"
    if any(v == "partial" for v in levels.values()):
        return "doubtful"
    return "confused"


def mock_reply(
    unit: Unit,
    state: SessionState,
    judgement: Judgement,
    levels: dict[str, Status],
    clues: list[Clue],
) -> str:
    """固定セリフ（samples/units/）を組み合わせて返答を作る。

    優先順：新しく納得した条件 → 答えや用語だけの条件 → 要素の一部だけ見つかった条件の聞き返し
    → あいまいパターンへの返事 → 決まり文句。

    Args:
        unit: 単元。
        state: 更新後の状態。
        judgement: このターンの判定。
        levels: この発話での条件ごとの到達度。
        clues: この発話の手がかり。

    Returns:
        生徒役 AI のセリフ。
    """
    by_id = {c.id: c for c in unit.criteria}
    target = next_target(unit, state)
    if judgement.newly_met:
        parts = [by_id[cid].on_met for cid in judgement.newly_met]
        parts.append(unit.convinced_reply if state.convinced else target.ask if target else "")
        return "\n".join(p for p in parts if p)
    partial = [
        c
        for c in unit.criteria
        if levels.get(c.id) == "partial" and state.criteria[c.id].status != "met"
    ]
    if partial:
        return partial[0].on_partial
    probe = _probe(unit, clues)
    if probe:
        return probe
    patterns = {p.id: p for p in unit.vague_patterns}
    vague_replies = [patterns[v].reply for v in judgement.vague if patterns[v].reply]
    if vague_replies:
        opener = vague_replies[0]
    else:
        opener = unit.fallback_replies[(state.child_turns - 1) % len(unit.fallback_replies)]
    return f"{opener}\n{target.ask}" if target else opener


def mock_turn(unit: Unit, state: SessionState, utterance: str, settings: Settings) -> TurnResponse:
    """モックモードで1ターン進める。

    Args:
        unit: 単元。
        state: これまでの状態。
        utterance: 子どもの発話。
        settings: 設定。

    Returns:
        生徒役 AI の返答。
    """
    levels, vague = mock_evaluate(unit, utterance)
    new, judgement, hint = apply_judgement(
        unit, state, utterance, levels, vague, settings.hint_after_stuck_turns
    )
    clues = mock_clues(unit, new, utterance)
    return TurnResponse(
        reply=mock_reply(unit, new, judgement, levels, clues),
        mood=decide_mood(new, judgement, levels),
        state=new,
        judgement=judgement,
        hint=hint,
        clues=clues,
        source="mock",
    )


def history_text(history: list[Message]) -> str:
    """会話履歴をプロンプト用の文字列にする。

    Args:
        history: 会話履歴。

    Returns:
        1行1発話の文字列。
    """
    return "\n".join(f"{'子ども' if m.role == 'child' else 'あなた'}：{m.text}" for m in history)
