"""単元データ・会話の状態・API の入出力モデル。"""

from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["none", "partial", "met"]
Mood = Literal["confused", "doubtful", "aha", "convinced"]


class Character(BaseModel):
    """生徒役 AI のキャラクター。"""

    name: str
    avatar: str
    profile: str
    speech_style: str


class Misconception(BaseModel):
    """生徒役 AI が持つ誤解（教員向けの説明）。"""

    summary: str
    details: list[str]


class Rule(BaseModel):
    """納得に必要な要素1つ（モックの判定用）。

    keywords のどれかが含まれるか、patterns のどれかに当てはまれば、この要素は「見つかった」。
    patterns は Python と JavaScript で同じ意味になる書き方（文字クラス・選択・量指定）
    だけを使う。
    判定する文字列は normalize（NFKC・空白除去）したあとのもの。
    """

    label: str
    keywords: list[str] = Field(default_factory=list)
    patterns: list[str] = Field(default_factory=list)
    probe: str = ""


class Criterion(BaseModel):
    """生徒役 AI が納得するための条件（子どもが説明すべき根拠）。"""

    id: str
    label: str
    description: str
    met_rules: list[Rule]
    partial_keywords: list[str]
    partial_patterns: list[str] = Field(default_factory=list)
    ask: str
    on_partial: str
    on_met: str
    hint: str
    good_feedback: str
    missing_feedback: str


class VaguePattern(BaseModel):
    """説明があいまいになる典型パターン。"""

    id: str
    label: str
    keywords: list[str]
    suggestion: str
    reply: str = ""


class Preset(BaseModel):
    """モック用の発話サンプル。"""

    id: str
    label: str
    text: str


class Unit(BaseModel):
    """単元1つぶんのデータ。"""

    id: str
    subject: str
    grade: str
    title: str
    character: Character
    misconception: Misconception
    opening: str
    criteria: list[Criterion]
    vague_patterns: list[VaguePattern]
    fallback_replies: list[str]
    convinced_reply: str
    presets: list[Preset]


class Evidence(BaseModel):
    """判定の根拠になった子どもの発話。"""

    turn: int
    text: str
    level: Status


class CriterionState(BaseModel):
    """納得条件1つの進み具合。"""

    status: Status = "none"
    evidence: list[Evidence] = Field(default_factory=list)


class VagueHit(BaseModel):
    """あいまいな説明として拾った発話。"""

    pattern_id: str
    label: str
    turn: int
    text: str


class SessionState(BaseModel):
    """1回の「教える」セッションの状態。クライアントが保持して毎回送る。"""

    criteria: dict[str, CriterionState] = Field(default_factory=dict)
    vague_hits: list[VagueHit] = Field(default_factory=list)
    child_turns: int = 0
    stuck_turns: int = 0
    convinced: bool = False


class Message(BaseModel):
    """会話の1発話。"""

    role: Literal["child", "ai"]
    text: str


class TurnRequest(BaseModel):
    """子どもの発話を1回送るリクエスト。"""

    unit_id: str
    utterance: str = Field(min_length=1, max_length=500)
    history: list[Message] = Field(default_factory=list)
    state: SessionState | None = None


class Judgement(BaseModel):
    """1ターンの判定結果（画面で「なぜそう返したか」を見せるため）。"""

    newly_met: list[str] = Field(default_factory=list)
    newly_partial: list[str] = Field(default_factory=list)
    vague: list[str] = Field(default_factory=list)


class Clue(BaseModel):
    """判定の手がかり：まだ納得していない条件について、この発話で見つかった要素と足りない要素。"""

    criterion_id: str
    found: list[str]
    missing: list[str]


class TurnResponse(BaseModel):
    """生徒役 AI の返答。"""

    reply: str
    mood: Mood
    state: SessionState
    judgement: Judgement
    hint: str | None = None
    clues: list[Clue] = Field(default_factory=list)
    source: Literal["mock", "gemini", "mock-fallback"]


class ReflectionRequest(BaseModel):
    """振り返りを作るリクエスト。"""

    unit_id: str
    state: SessionState


class ReflectionItem(BaseModel):
    """振り返りの1項目。"""

    label: str
    comment: str
    evidence: list[str] = Field(default_factory=list)


class Reflection(BaseModel):
    """子ども向けの振り返り。"""

    convinced: bool
    child_turns: int
    good_points: list[ReflectionItem]
    vague_points: list[ReflectionItem]
    not_yet: list[ReflectionItem]


class SubmitRequest(BaseModel):
    """終わったセッションをクラス集計に加えるリクエスト。

    overrides は先生が直した判定（条件 ID → 直したあとの到達度）。直していない条件は入れない。
    """

    unit_id: str
    state: SessionState
    overrides: dict[str, Status] = Field(default_factory=dict)
