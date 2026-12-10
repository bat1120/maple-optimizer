"""보조무기 착용 가능 판정(2026-10-07): 경매장 보조무기 매물은 직업마다 종류가 달라 아무 직업이나 낄 수 없다.

- 지금 낀 보조무기의 종류(넥슨 Open API item_equipment_part: 마법깃펜·포스실드·화살깃…)와 매물 툴팁의 '장비분류'가 같아야 한다
- '방패'는 전사·마법사·도적이 같이 쓰는 종류라 툴팁의 착용 가능 직업군까지 맞아야 한다
- 못 읽었으면 None(모름) — 추정하지 않는다. 지금과 다른 종류로 바꿔 끼는 경우(예: 마도서 ↔ 방패)는 확인하지 못해 맞지 않는 것으로 본다
- 직업별 종류 표(2026-12-10, engine/data/secondary_types.json — 경매장 툴팁 '착용 직업' 실측): 직업을 알면 지금 낀 것이 없어도(빈 칸)
  그 직업의 종류인지로 판정한다. 마도서처럼 같은 종류 안에서 직업이 갈리는 것은 매물의 '착용 직업' 줄(wear_job)이 있어야 맞다고 본다
"""
import functools
import json
import pathlib

SHARED_TYPES = ("방패",)


def _norm(s: str | None) -> str:
    return "".join(str(s or "").split())


@functools.cache
def _table() -> dict:
    d = json.loads((pathlib.Path(__file__).parents[1] / "data" / "secondary_types.json").read_text(encoding="utf-8"))
    return {"types": {_norm(t): v["wear"] for t, v in d["types"].items()}, "names": list(d["types"]), "wear": d["wear"],
            "raw": d["types"]}


def types_for(character_class: str) -> list[str]:
    """그 직업이 끼는 보조무기 종류(공용 방패 제외). 표에 없는 직업(제로)은 빈 목록."""
    t = _table()
    return [name for name in t["names"] if any(character_class in t["wear"].get(w, ()) for w in t["raw"][name]["wear"])]


def _by_class(character_class: str, equip_type: str, wear_job: str | None) -> bool | None:
    t = _table()
    wears = t["types"].get(_norm(equip_type))
    if wears is None:
        return None  # 표에 없는 종류(방패 등) — 옛 규칙으로
    mine = [w for w in wears if character_class in t["wear"].get(w, ())]
    if not mine:
        return False
    if len(wears) == 1:
        return True
    if not wear_job:
        return None  # 같은 종류 안에서 직업이 갈린다(마도서) — 매물의 착용 직업을 못 읽었으면 모른다
    return wear_job in mine


def secondary_fits(worn_part: str | None, branches: tuple[str, ...], equip_type: str | None,
                   job_groups: list[str] | None, character_class: str | None = None, wear_job: str | None = None) -> bool | None:
    if not equip_type:
        return None
    if character_class:
        known = _by_class(character_class, equip_type, wear_job)
        if known is not None or _norm(equip_type) in _table()["types"]:
            return known
    if not worn_part:
        return None
    if _norm(equip_type) != _norm(worn_part):
        return False
    if _norm(equip_type) in SHARED_TYPES:
        if not job_groups:
            return None
        return any(b in job_groups for b in branches)
    return True
