"""live モード：Gemini に生徒役 AI を演じさせる。

DEMO_MODE=live のときだけ呼ばれる。呼ぶ前にコスト見積もりの承認を取ること（README 参照）。
Gemini には「条件ごとの到達度」と「セリフ」を JSON で返させる。
納得したかどうかは Gemini ではなく、サーバー側で条件の到達度から決める。
"""

from typing import Literal

from pydantic import BaseModel

from app.config import Settings
from app.dialogue import apply_judgement, decide_mood, history_text, mock_turn
from app.models import Message, SessionState, Status, TurnResponse, Unit


class _CriterionJudge(BaseModel):
    id: str
    level: Literal["none", "partial", "met"]


class _LiveOutput(BaseModel):
    criteria: list[_CriterionJudge]
    vague: list[str]
    reply: str


def build_system_prompt(unit: Unit) -> str:
    """生徒役 AI のシステムプロンプトを作る。

    Args:
        unit: 単元。

    Returns:
        システムプロンプト。
    """
    c = unit.character
    criteria = "\n".join(
        f"- id={x.id}：{x.label}\n  正しい根拠の例：{x.description}" for x in unit.criteria
    )
    vague = "\n".join(f"- id={p.id}：{p.label}" for p in unit.vague_patterns)
    return f"""あなたは{unit.grade}の「{c.name}」です。{c.profile} 話し方：{c.speech_style}
単元：{unit.subject}「{unit.title}」

## あなたが持っている誤解
{unit.misconception.summary}
{chr(10).join(unit.misconception.details)}

## 役割
子どもがあなたに教えてくれます。あなたは誤解に基づいて質問・反論してください。
- 正解や正しい理由を自分から言ってはいけません。子どもに説明させます。
- 子どもが正しい根拠を説明した条件だけ、素直に納得してください。意地を張り続けてはいけません。
- 答え・用語・「ルールだから」だけの説明には納得せず、「なんで？」と理由を聞き返します。
- 1回のセリフは2〜3文、小学生にわかる言葉で。

## 納得の条件（子どもの「この発話」だけを見て判定）
{criteria}
level の基準：met=上の根拠を自分の言葉で説明できた／partial=結論・用語・答えだけ／none=触れていない

## あいまいな説明のパターン
{vague}

## 出力
JSON で次の3つを返す。
- criteria：全条件の id と level
- vague：当てはまるパターン id の配列
- reply：あなたのセリフ
判定の結果、すべての条件がこれまでに met になるなら、
reply では納得して、学んだことを自分の言葉で言い直す。
"""


def build_user_prompt(state: SessionState, history: list[Message], utterance: str) -> str:
    """ターンごとの入力を作る。

    Args:
        state: これまでの状態。
        history: 会話履歴。
        utterance: 子どもの今回の発話。

    Returns:
        ユーザープロンプト。
    """
    status = "\n".join(f"- {cid}: {cs.status}" for cid, cs in state.criteria.items())
    return f"""## これまでの条件の到達度
{status}

## これまでの会話
{history_text(history)}

## 子どもの今回の発話
{utterance}
"""


def gemini_turn(
    unit: Unit,
    state: SessionState,
    history: list[Message],
    utterance: str,
    settings: Settings,
) -> TurnResponse:
    """Gemini で1ターン進める。失敗したらモックに切り替える。

    Args:
        unit: 単元。
        state: これまでの状態。
        history: 会話履歴。
        utterance: 子どもの発話。
        settings: 設定。

    Returns:
        生徒役 AI の返答。
    """
    try:
        from google import genai
        from google.genai import types

        # 混雑（503 など）は短い間隔でやり直す。429（上限超過）は待っても直らないので対象にしない
        retry = types.HttpRetryOptions(
            attempts=3, initial_delay=1, http_status_codes=[500, 502, 503, 504]
        )
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options=types.HttpOptions(retry_options=retry),
        )
        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=build_user_prompt(state, history, utterance),
            config=types.GenerateContentConfig(
                system_instruction=build_system_prompt(unit),
                response_mime_type="application/json",
                response_schema=_LiveOutput,
                temperature=0.7,
                max_output_tokens=600,
                thinking_config=types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL),
            ),
        )
        parsed = response.parsed
        if not isinstance(parsed, _LiveOutput):
            parsed = _LiveOutput.model_validate_json(response.text or "")
    except Exception:  # API・ネットワーク・形式の失敗はデモを止めずにモックへ
        fallback = mock_turn(unit, state, utterance, settings)
        fallback.source = "mock-fallback"
        return fallback

    known = {c.id for c in unit.criteria}
    levels: dict[str, Status] = {x.id: x.level for x in parsed.criteria if x.id in known}
    new, judgement, hint = apply_judgement(
        unit, state, utterance, levels, parsed.vague, settings.hint_after_stuck_turns
    )
    return TurnResponse(
        reply=parsed.reply,
        mood=decide_mood(new, judgement, levels),
        state=new,
        judgement=judgement,
        hint=hint,
        source="gemini",
    )
