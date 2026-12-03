"""보스 목록과 포스 보정(2026-10-11): engine/data/bosses.json — 나무위키 보스 문서(방어율)·'아케인포스'·'어센틱포스'
(요구 포스, 격차별 주는 피해 비율), 공지 791(11레벨 지역 보스). 출처·확인 날짜는 파일 안.

- 아케인: 캐릭터 ARC / 요구 ARC 비율 구간별 주는 피해(10%~150%)
- 어센틱: 캐릭터 AUT − 요구 AUT 격차 행별 주는 피해(5%~125%). 행 사이 격차는 바로 아래 행(표에 규칙이 없어 보수적으로)
- 캐릭터 포스: 넥슨 character/stat의 '아케인포스'·'어센틱포스'(심볼·하이퍼·길드 등 전부 들어간 값).
  다른 하이퍼 프리셋을 평가하면 하이퍼 아케인포스 몫만 바꾸고(다른 장비 프리셋이면 그 프리셋 칭호의 포스 몫도), 심볼을 올리면 symbol_force 증가분만 더한다
- 11레벨 지역 보스 '데미지 +20%'(2026-12-04 사용자: 넣는다): 그 지역 어센틱·그랜드 어센틱심볼이 11레벨이면 그 보스에 데미지% +20.
  종류는 나무위키 '메이플스토리/스탯' 2.4절 — '특정 보스 공격 시 데미지%'는 데미지% 총합의 항(최종 데미지가 아니다). region_damage()
"""
import json
import pathlib

from engine.stats.metrics import BossProfile

PATH = pathlib.Path(__file__).parent.parent / "data" / "bosses.json"
_T = json.loads(PATH.read_text(encoding="utf-8"))
_BY_ID = {b["id"]: b for b in _T["bosses"]}
CHECKED = _T["_checked"]
KINDS = {"아케인": "아케인포스", "어센틱": "어센틱포스"}


def boss_list() -> list[dict]:
    return list(_T["bosses"])


def boss(boss_id: str) -> BossProfile:
    """보스 id → BossProfile. 없으면 KeyError."""
    b = _BY_ID[boss_id]
    label = " ".join(x for x in (b["name"], b["difficulty"], b.get("phase")) if x)
    return BossProfile(label, float(b["defense"]), b["id"], b["difficulty"], b.get("arcane"), b.get("authentic"),
                       b.get("symbol_region"))


def _rows(table: str) -> list:
    return _T[table]["rows"]


def arcane_mult(have: int, need: int) -> float:
    """비율(%) 구간: 정수 비교로 경계(예: 1452/1320 = 110%)를 정확히 가른다."""
    for at, pct in _rows("arcane_table"):
        if have * 100 >= need * at:
            return pct / 100
    return _rows("arcane_table")[-1][1] / 100


def authentic_mult(have: int, need: int) -> float:
    gap = have - need
    for at, pct in _rows("authentic_table"):
        if gap >= at:
            return pct / 100
    return _rows("authentic_table")[-1][1] / 100


def character_force(snap, setting=None, extra: dict | None = None) -> dict:
    """{'아케인': n|None, '어센틱': n|None} — API 총 포스에서 하이퍼 프리셋 차이와 extra(심볼 레벨업 증가분)만 바꾼다."""
    arc, aut = snap.arcane_force, snap.authentic_force
    if arc is not None and setting is not None and snap.hyper_force:
        arc += snap.hyper_force.get(setting.hyper, 0) - snap.hyper_force.get(snap.active_hyper_preset, 0)
    # 칭호(2026-12-04): 장비 프리셋마다 칭호가 다를 수 있다 — API 총 포스는 지금 낀 프리셋의 칭호 값이라 그 차이만 바꾼다
    tf = getattr(snap, "title_force", None) or {}
    if setting is not None and tf and setting.equipment != snap.active_equipment_preset:
        now, then = tf.get(snap.active_equipment_preset, {}), tf.get(setting.equipment, {})
        if arc is not None:
            arc += then.get("아케인", 0) - now.get("아케인", 0)
        if aut is not None:
            aut += then.get("어센틱", 0) - now.get("어센틱", 0)
    out = {"아케인": arc, "어센틱": aut}
    for k, v in (extra or {}).items():
        if out.get(k) is not None:
            out[k] += v
    return out


def _need(boss: BossProfile) -> tuple[str, int] | None:
    if boss.arcane:
        return "아케인", boss.arcane
    if boss.authentic:
        return "어센틱", boss.authentic
    return None


def force_mult(boss: BossProfile, force: dict) -> float:
    """요구 포스가 없는 보스이거나 캐릭터 포스를 모르면 1."""
    n = _need(boss)
    if n is None or force.get(n[0]) is None:
        return 1.0
    kind, need = n
    return (arcane_mult if kind == "아케인" else authentic_mult)(force[kind], need)


def force_info(boss: BossProfile, force: dict) -> dict | None:
    """화면 표시용: {'kind': '어센틱포스', 'required': 480, 'current': 450, 'damage_pct': 70.0}. 요구 포스 없는 보스는 None."""
    n = _need(boss)
    if n is None:
        return None
    kind, need = n
    cur = force.get(kind)
    return {"kind": KINDS[kind], "required": need, "current": cur,
            "damage_pct": round(force_mult(boss, force) * 100, 2) if cur is not None else None}


REGION_DAMAGE = float(_T["region_damage"]["pct"])
_AUTHENTIC_KINDS = ("어센틱심볼", "그랜드 어센틱심볼")


def region_damage(boss: BossProfile, snap, levels: dict | None = None) -> float:
    """보스의 지역 어센틱심볼이 최대(11)레벨이면 데미지% +20, 아니면 0. levels: {지역: 올린 뒤 레벨}(심볼 강화 단계를 잴 때)."""
    if not boss.symbol_region:
        return 0.0
    from engine.stats.symbols import max_level
    for s in getattr(snap, "symbol_items", None) or []:
        if s.get("region") == boss.symbol_region and s.get("kind") in _AUTHENTIC_KINDS:
            lv = (levels or {}).get(boss.symbol_region, s.get("level") or 0)
            return REGION_DAMAGE if lv >= max_level(s["kind"]) else 0.0
    return 0.0
