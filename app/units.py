"""samples/units/ の単元データを読む。"""

import json
from functools import lru_cache

from app.config import SAMPLES_DIR
from app.models import Unit


@lru_cache(maxsize=1)
def load_units() -> dict[str, Unit]:
    """単元データをすべて読み込む。

    Returns:
        単元 ID をキーにした辞書。
    """
    units: dict[str, Unit] = {}
    for path in sorted((SAMPLES_DIR / "units").glob("*.json")):
        unit = Unit.model_validate(json.loads(path.read_text(encoding="utf-8")))
        units[unit.id] = unit
    return units


def get_unit(unit_id: str) -> Unit | None:
    """単元を1つ取り出す。

    Args:
        unit_id: 単元 ID。

    Returns:
        見つかった単元。なければ None。
    """
    return load_units().get(unit_id)
