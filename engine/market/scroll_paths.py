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

from engine.enhance.fixed import fixed_reason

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
    if not b or n <= 0 or fixed_reason(it):          # PC방 템은 주문서 작을 할 수 없다(2026-12-06 사용자)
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


# ---- 놀긍 리턴작(2026-12-05 사용자: 6리턴작 같은 것도 — 2번까지: 다 바른 템은 아크 이노센트로 초기화하고 다시) ----
_C = _D["chaos"]
_DIST = {int(k): v / 100 for k, v in _C["dist"].items()}
_MEAN = sum(k * p for k, p in _DIST.items())                        # 목표가 아닌 옵션 한 칸 평균(+1.78)
_LABEL = {"STR": "STR", "DEX": "DEX", "INT": "INT", "LUK": "LUK", "최대 HP": "HP", "공격력": "ATK", "마력": "MATK"}
CHAOS_CATS = ("방어구", "장갑", "장신구")                             # 무기는 15%작, 기계 심장은 전용 주문서라 뺀다


def scroll_part(it) -> dict:
    """지금 템의 주문서 몫(item_etc_option) — 아크 이노센트로 지우면 빠지는 값."""
    return {_LABEL[r["label"]]: r["etc"] for r in it.tip_stats if r.get("etc") and r["label"] in _LABEL}


def present(it, without_scroll: bool) -> set:
    """놀긍이 올릴 수 있는 옵션 = 지금 장비에 있는 옵션(주문서를 지우면 그 몫을 뺀 뒤에도 남는 것)."""
    return {_LABEL[r["label"]] for r in it.tip_stats if r["label"] in _LABEL
            and r["total"] - (r.get("etc", 0) if without_scroll else 0) > 0}


def chaos_target(t: int) -> tuple[float, float]:
    """목표 공/마 t 이상: (한 번에 나올 확률, 나왔을 때 평균 공/마)."""
    p = sum(q for k, q in _DIST.items() if k >= t)
    return p, sum(k * q for k, q in _DIST.items() if k >= t) / p


def chaos_setup(it, job) -> dict | None:
    """놀긍 리턴작을 할 수 있는 템이면 그 조건: 남은 칸이 있으면 그 칸, 다 발랐으면 아크 이노센트로 지우고 전체 칸.
    start = 놀긍을 바르기 전 상태(초기화면 주문서 몫을 뺀 템). 계획 엔진(target_roadmap)과 아래 chaos_paths가 같이 쓴다."""
    cat = category(it)
    if cat not in CHAOS_CATS or it.amazing or fixed_reason(it):   # PC방 템: 놀긍·아크 이노센트 불가(2026-12-06 사용자)
        return None
    reset = it.scroll_left <= 0
    n = it.upgrade_slots if reset else it.scroll_left
    keys = present(it, reset)
    if n <= 0 or job.attack not in keys:
        return None                                               # 공/마 옵션이 없는 템은 리턴할 목표가 없다
    start = with_stats(it, {k: -v for k, v in scroll_part(it).items()}) if reset else it
    return {"category": cat, "reset": reset, "n": n, "keys": keys, "start": start,
            "mode": "아크 이노센트 후 다시" if reset else "남은 칸", "removed": scroll_part(it) if reset else {},
            "traces": _C["arc_innocent_traces"] if reset else 0}


def chaos_plans(it, job) -> list[dict]:
    """목표 공/마 t 이상(6·4·3)마다: 바른 뒤 템(item, 기대 스탯을 더한 것)·평균 시도·메소."""
    c = chaos_setup(it, job)
    if c is None:
        return []
    out = []
    for t in _C["targets"]:
        p, mean = chaos_target(t)
        add = {k: (_MEAN * (10 if k == "HP" else 1)) * c["n"] for k in c["keys"] if k != job.attack}
        add[job.attack] = mean * c["n"]
        out.append({"target": t, "attempts": c["n"] / p, "expected": add, "item": with_stats(c["start"], add),
                    "cost": c["n"] / p * (_C["meso_chaos"] + _C["meso_return"])})
    return out


def spread_plans(it, job, trace_price: float | None = None) -> list[dict]:
    """놀긍 떡작(2026-12-06 사용자: 놀긍 떡작한다는 얘기도 있던 것 같은데 — 제논 등 중·저자본의 흔한 작): 칸마다 놀긍을
    한 장씩 바르고 리턴하지 않는다. 옵션마다 따로 평균(+1.78, 넥슨 확률 공개)만큼 오른다.
    - 100% 놀긍: 칸 수 × 3억
    - 60% 놀긍(50만, 사용자 확인): 실패하면 순백(주흔 20,000개)으로 그 칸을 되살려 성공할 때까지 — 칸마다 1/0.6장, 0.4/0.6번 복구.
      주흔 시세(trace_price)가 있어야 순백 값을 센다. 성공 분포는 100% 놀긍과 같다고 가정(assumed=True)"""
    c = chaos_setup(it, job)
    if c is None:
        return []
    n = c["n"]
    add = {k: (_MEAN * (10 if k == "HP" else 1)) * n for k in c["keys"]}
    item = with_stats(c["start"], add)
    out = [{"target": None, "chaos_pct": 100, "attempts": float(n), "expected": add, "item": item, "cost": n * _C["meso_chaos"]}]
    if trace_price is not None:
        p = _C["rate_chaos60"]
        whites = n * (1 - p) / p
        out.append({"target": None, "chaos_pct": 60, "attempts": n / p, "whites": whites, "assumed": True, "expected": add, "item": item,
                    "cost": n / p * _C["meso_chaos60"] + whites * WHITE_TRACES * trace_price})
    return out


WHITE_TRACES = 20000   # 순백의 주문서 100%: 주흔 20,000개로 실패한 칸 1회 복구(넥슨 가이드 articles/374, 2026-12-06 열람)


def white_options(it, mains, attack) -> list[dict]:
    """주흔 + 순백(2026-12-06 사용자: 순백까지 넣어야지): 확률이 100% 미만인 주흔을 칸마다 성공할 때까지 — 실패하면 순백(주흔 20,000개)으로
    그 칸을 되살린다. 칸마다 평균 1/p장 바르고 (1-p)/p번 복구 → 소모 주흔 = 칸 수 × (1회 소모/p + (1-p)/p × 20,000). 결과는 전부 성공."""
    out = []
    n = it.scroll_left
    for o in options(it, mains, attack):
        p = _D["rates"][str(o["pct"])]
        if p >= 1 or not o["traces"] or n <= 0:
            continue
        per = o["traces"] / n
        whites = n * (1 - p) / p
        out.append({**o, "expected": dict(o["all_success"]), "white": True, "whites": whites,
                    "traces": round(n * per / p + whites * WHITE_TRACES)})
    return out


def six_six_plan(it, job) -> dict | None:
    """'6/6 리턴작'(2026-12-05 사용자: 주스탯 6에 공/마 6) — 한 장마다 주스탯 +6·공/마 +6이 함께 나올 때까지 리턴.
    옵션은 따로 굴러 확률 = P(+6)². 주스탯이 여럿인 제논은 템에 있는 첫 주스탯 하나만 6으로 본다(나머지는 평균)."""
    c = chaos_setup(it, job)
    main = next((k for k in job.mains if k in c["keys"]), None) if c else None
    if main is None:
        return None
    p = _DIST[6] * _DIST[6]
    n, attack = c["n"], job.attack
    add = {k: (_MEAN * (10 if k == "HP" else 1)) * n for k in c["keys"] if k not in (attack, main)}
    add[main] = 6 * (10 if main == "HP" else 1) * n
    add[attack] = 6 * n
    return {"main": main, "attempts": n / p, "item": with_stats(c["start"], add), "cost": n / p * (_C["meso_chaos"] + _C["meso_return"])}


def chaos_paths(pl, job, steps_per_100m: list[float] | None = None) -> list[dict]:
    """부위마다 1억당 효율이 가장 좋은 놀긍 리턴작 하나. 남은 칸이 있으면 그 칸에, 다 발랐으면 아크 이노센트 후 전부 다시."""
    from engine.market.recommend import _valued

    def gain(slot, item) -> float:
        return (pl.ev.index({**pl.items, slot: _valued(item, pl.mains, pl.per_sec)}) / pl.base - 1) * 100

    rows = []
    for slot, it in pl.raw.items():
        best = None
        for o in chaos_plans(it, job):
            d = gain(slot, o["item"])
            row = {"target": o["target"], "attempts": o["attempts"], "expected": o["expected"], "delta_pct": d,
                   "cost": o["cost"], "per_100m": d / (o["cost"] / 1e8)}
            if d > 0 and (best is None or row["per_100m"] > best["per_100m"]):
                best = row
        if best:
            c, ss = chaos_setup(it, job), six_six_plan(it, job)
            six = None
            if ss:
                d = gain(slot, ss["item"])
                six = {"main": ss["main"], "attempts": ss["attempts"], "delta_pct": d, "cost": ss["cost"], "per_100m": d / (ss["cost"] / 1e8)}
            rows.append({"slot": slot, "name": it.name, "category": c["category"], "mode": c["mode"], "slots": c["n"],
                         "removed": c["removed"], "traces": c["traces"], **best, "six": six})
    return sorted(rows, key=lambda r: r["per_100m"], reverse=True)
