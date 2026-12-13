"""振り返り（よかった説明・あいまいだった点）を作る。

採点はしない。どの発話からそう言えるのかを必ず添える。
"""

from app.models import Reflection, ReflectionItem, SessionState, Unit


def build_reflection(unit: Unit, state: SessionState) -> Reflection:
    """セッションの状態から振り返りを作る。

    Args:
        unit: 単元。
        state: 終了時の状態。

    Returns:
        振り返り。
    """
    good: list[ReflectionItem] = []
    vague: list[ReflectionItem] = []
    not_yet: list[ReflectionItem] = []

    for c in unit.criteria:
        cs = state.criteria.get(c.id)
        if cs is None:
            continue
        met_texts = [e.text for e in cs.evidence if e.level == "met"]
        partial_texts = [e.text for e in cs.evidence if e.level == "partial"]
        if cs.status == "met":
            good.append(
                ReflectionItem(label=c.label, comment=c.good_feedback, evidence=met_texts[:1])
            )
        else:
            not_yet.append(
                ReflectionItem(label=c.label, comment=f"{c.missing_feedback}（ヒント：{c.hint}）")
            )
        if partial_texts:
            after = "そのあと理由まで説明できました。" if cs.status == "met" else ""
            vague.append(
                ReflectionItem(
                    label=f"{c.label}：答えや用語だけになっていた",
                    comment=f"結論や言葉は言えていましたが、理由がまだでした。{after}",
                    evidence=partial_texts,
                )
            )

    patterns = {p.id: p for p in unit.vague_patterns}
    for pid, pattern in patterns.items():
        texts = [h.text for h in state.vague_hits if h.pattern_id == pid]
        if texts:
            vague.append(
                ReflectionItem(label=pattern.label, comment=pattern.suggestion, evidence=texts)
            )

    return Reflection(
        convinced=state.convinced,
        child_turns=state.child_turns,
        good_points=good,
        vague_points=vague,
        not_yet=not_yet,
    )
