"""주문서 작(2026-12-05 사용자: 주문서 작 같은 건 계산이 안 되나 — 업그레이드 계획에 없다).

남은 업그레이드 칸(넥슨 API scroll_upgradeable_count)에 주문의 흔적을 한 번씩 발랐을 때의 기대 실딜.
- 수치·확률·소모량: engine/data/spell_trace.json(나무위키 '주문의 흔적'·'메이플스토리/주문서 강화', 출처는 파일에)
- 칸마다 같은 주문서를 한 번씩(실패하면 그 칸은 끝 — 순백 복구·피버·손재주는 넣지 않는다). 기대 스탯 = 칸 수 × 확률 × 1작 스탯
- 방어구 4번째 성공 공/마 +1: 이미 성공한 횟수(scroll_upgrade)부터 세어 4번째가 나올 확률만큼
- 스탯은 직업 장비면 주스탯 하나씩, 공용 장비면 올스탯 주문서도 견준다. 제논은 직업 장비에도 올스탯, 데몬어벤져는 체력 주문서
  (2026-12-05 사용자: 두 직업은 전용 주문서가 있다). 그 밖의 직업에는 HP를 실딜에 쓰지 않아 뺀다
- 주흔 시세는 최신 출처가 없어 메소로 바꾸지 않는다 — 화면은 '주흔 1,000개당 얼마 이하면 계획 1번보다 효율'로 보여 준다
스타포스와의 순서: 2025-04-17부터 주문서를 다 하지 않아도 스타포스를 할 수 있다(넥슨 공지). 16성부터 스탯은 기본·주문서에 있는
칸에만 붙지만, 여기서는 지금 스타포스는 그대로 두고 주문서 몫만 잰다.
"""
import copy
import dataclasses
import json
import math
import pathlib

_D = json.loads((pathlib.Path(__file__).resolve().parents[1] / "data" / "spell_trace.json").read_text(encoding="utf-8"))
_ARMOR = ("모자", "상의", "하의", "신발", "망토", "어깨장식")
_ACC = ("반지", "펜던트", "귀고리", "눈장식", "얼굴장식", "벨트")
_STATS = ("STR", "DEX", "INT", "LUK")


def category(it) -> str | None:
    slot = it.slot.rstrip("0123456789")
    if slot in _ARMOR or it.part == "방패":
        return "방어구"
    if slot == "장갑":
        return "장갑"
    if slot in _ACC and not it.special_ring_level:
        return "장신구"
    if slot == "기계 심장":
        return "기계 심장"
    if slot in ("무기", "보조무기"):
        return "무기"
    return None


def bracket(cat: str, level: int) -> dict | None:
    rows = [b for b in _D["stats"][cat] if b["min"] <= level and level <= b.get("max", 10**9)]
    return rows[-1] if rows else None


def traces(cat: str, level: int, pct: str) -> int | None:
    """1회 소모량: 그 레벨 이하 표본 중 가장 가까운 레벨 값(없으면 None)."""
    table = _D["traces"][cat]
    lv = max((int(k) for k in table if int(k) <= level), default=None)
    if lv is None:
        return None
    row = table[str(lv)]
    i = _D["trace_order"].index(pct)
    return row[i] if i < len(row) else None


def _at_least(n: int, p: float, k: int) -> float:
    """이항분포 P(성공 ≥ k)."""
    if k <= 0:
        return 1.0
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def options(it, mains, attack: str) -> list[dict]:
    """남은 칸에 바를 수 있는 주문서 선택지마다 기대 스탯(flat)."""
    cat = category(it)
    n = it.scroll_left
    b = bracket(cat, it.level) if cat else None
    if not b or n <= 0:
        return []
    hp_job = tuple(mains) == ("HP",)                     # 데몬어벤져: 체력 주문서
    # 올스탯: 공용 장비, 그리고 주스탯이 여럿인 제논은 직업 장비에도(2026-12-05 사용자: 제논·데몬어벤져는 전용 주문서가 있다)
    allstat = len(it.sf_stat_keys[0]) == 4 or len(mains) > 1
    out = []
    for pct, row in b["rows"].items():
        p = _D["rates"][pct]
        if hp_job:
            keys = [("체력", ())] if b.get("hp", {}).get(pct) else ([(None, ())] if row.get("ATK") else [])
        else:
            keys = [(k, (k,)) for k in mains] if row.get("STAT") else [(None, ())]
            if allstat and b.get("all", {}).get(pct):
                keys.append(("올스탯", _STATS))
        for label, stat_keys in keys:
            per: dict[str, float] = {}
            if row.get("ATK"):
                per[attack] = row["ATK"]
            if label == "체력":
                per["HP"] = b["hp"][pct]
            stat = b["all"][pct] if label == "올스탯" else row.get("STAT", 0)
            for k in stat_keys:
                per[k] = per.get(k, 0) + stat
            exp = {k: v * n * p for k, v in per.items()}
            done = {k: v * n for k, v in per.items()}
            bonus = _D["fourth_success_atk"].get(cat)
            if bonus:
                need = 4 - getattr(it, "scroll_done", 0)
                if 0 < need <= n:
                    exp[attack] = exp.get(attack, 0) + bonus * _at_least(n, p, need)
                    done[attack] = done.get(attack, 0) + bonus
            t = traces(cat, it.level, pct)
            out.append({"pct": int(pct), "stat": label, "per_success": per, "expected": exp, "all_success": done,
                        "probability_all": p ** n, "traces": t * n if t else None})
    return out


def with_stats(it, add: dict):
    stats, core = copy.deepcopy(it.stats), (copy.deepcopy(it.core) if it.core is not None else None)
    for k, v in add.items():
        stats.flat[k] = stats.flat.get(k, 0.0) + v
        if core is not None:
            core.flat[k] = core.flat.get(k, 0.0) + v
    return dataclasses.replace(it, stats=stats, core=core, scroll_left=0)


def scroll_paths(pl, job) -> list[dict]:
    """부위마다 기대 실딜이 가장 큰 주문서 하나(지금 상태 기준 %)."""
    from engine.market.recommend import _valued
    def gain(slot, it, add) -> float:
        return (pl.ev.index({**pl.items, slot: _valued(with_stats(it, add), pl.mains, pl.per_sec)}) / pl.base - 1) * 100

    rows = []
    for slot, it in pl.raw.items():
        best, top = None, None
        for o in options(it, job.mains, job.attack):
            d, full = gain(slot, it, o["expected"]), gain(slot, it, o["all_success"])
            if d > 0 and (best is None or d > best["delta_pct"]):
                best = {**o, "delta_pct": d, "delta_all": full}
            if top is None or full > top["delta_all"]:          # 다 성공했을 때 가장 큰 주문서(순백으로 끝까지 노리는 15%작 등)
                top = {"pct": o["pct"], "stat": o["stat"], "delta_all": full, "probability_all": o["probability_all"]}
        if best:
            best["best_if_all"] = top if top and top["delta_all"] > best["delta_all"] + 1e-9 else None
            rows.append({"slot": slot, "name": it.name, "level": it.level, "category": category(it), "left": it.scroll_left,
                         "done": getattr(it, "scroll_done", 0), **best})
    return sorted(rows, key=lambda r: r["delta_pct"], reverse=True)
