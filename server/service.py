"""엔진 호출을 API 응답 형태로 묶는다. 계산은 전부 engine이 한다."""
import dataclasses
from dataclasses import asdict

from engine.market.listing import DEFAULT_FEE_RATE, Listing, NoDamage, item_from_input, net_resale, rank_listings
from engine.market.recommend import cooldown_seconds
from engine.stats.evaluate import evaluate_setting, rank_settings
from engine.stats.formula import stat_attack_max
from engine.stats.jobs import job_profile
from engine.stats.metrics import BossProfile
from engine.stats.sets import SetCatalog
from engine.stats.snapshot import CharacterSnapshot, Setting

CATALOG = SetCatalog.load()


def boss(defense: "float | BossProfile") -> BossProfile:
    """방어율 숫자(예전 boss_defense) 또는 이미 고른 BossProfile(보스 목록 id, choose)."""
    if isinstance(defense, BossProfile):
        return defense
    return BossProfile(f"방어율 {defense:g}%", defense)


# 계산 기준 고지(2026-10-17 점검) — 추천 화면마다 붙인다
BASIS_NOTE = ("실딜은 넥슨 스탯창 기준이에요 — 늘 켜는 버프(쓸만한 샤프 아이즈 같은 것)는 켜진 상태로 맞추고, 도핑·하루짜리 버프는 넣지 않았어요"
              "(최근 한 달 스탯창을 불러온 뒤부터 적용돼요). 도핑이 빠져 있어 방어율 무시·크리티컬 데미지 가치가 "
              "도핑까지 켠 기준(MapleScouter 등)보다 크게 나올 수 있어요. 크리티컬 확률은 스탯창 값을 하한으로 봐요.")
LOW_ARMOR = 0.5  # 방어율 계수(1 − 방어율×(1 − 방무))가 이보다 작으면 방무 줄 가치가 크게 부풀어 경고


def _basis_warning(snap, setting, b) -> str | None:
    from engine.stats.evaluate import predict_setting
    pred = predict_setting(snap, setting, CATALOG)
    armor = max(0.0, 1 - b.defense / 100 * (1 - pred.ied / 100))
    if armor >= LOW_ARMOR:
        return None
    return (f"이 캐릭터는 스탯창 방어율 무시가 {pred.ied:.1f}%라, 방어율 {b.defense:g}% 보스에서 들어가는 피해가 {armor * 100:.0f}%뿐이에요. "
            "이럴 때는 방어율 무시 줄 하나의 가치가 아주 크게 계산돼요 — 버프·도핑으로 오르는 방어율 무시가 빠진 값이라 "
            "실제보다 과장됐을 수 있으니, 방무 위주 추천은 환산 사이트로 한 번 더 확인해 주세요.")


def no_damage_text(snap, defense: float) -> str | None:
    """이 보스 방어율에 피해가 아예 안 들어가는 캐릭터면 안내 문구, 아니면 None.
    2026-11-24 직업별 측정: 계정의 200레벨 캐릭터 19개 직업이 방어율 300%에서 실딜 지수 0 → 추천 API가 전부 500이었다."""
    defense = getattr(defense, "defense", defense)       # 숫자 또는 BossProfile
    armor = 1 - defense / 100 * (1 - snap.final.ied / 100)
    if armor > 0:
        return None
    need = (1 - 100 / defense) * 100
    return (f"이 캐릭터는 방어율 무시가 {snap.final.ied:.1f}%라, 방어율 {defense:g}% 보스에는 피해가 들어가지 않아요"
            f"({need:.1f}%를 넘어야 해요). 지금 잡는 보스에 맞게 위의 보스 방어율을 낮추면 추천이 나와요.")


def with_basis(fn):
    """추천 결과(note·evaluation_setting·boss가 있는 dict)에 계산 기준 고지와 낮은 방어율 계수 경고를 붙인다."""
    import functools

    @functools.wraps(fn)
    def wrapper(snap, defense, *args, **kwargs):
        try:
            r = fn(snap, defense, *args, **kwargs)
        except ZeroDivisionError:
            text = no_damage_text(snap, defense)        # 지금 실딜이 0이면 '몇 % 오른다'를 정의할 수 없다
            if text is None:
                raise
            raise NoDamage(text) from None
        r["note"] = f"{r.get('note') or ''} {BASIS_NOTE}".strip()
        r["basis_warning"] = _basis_warning(snap, Setting(**r["evaluation_setting"]), boss(defense))
        return r
    return wrapper


def choose(snap: CharacterSnapshot | None, defense: float, boss_id: str | None = None,
           arcane_force: int | None = None, authentic_force: int | None = None):
    """(스냅샷, 보스). boss_id가 있으면 보스 목록(engine/data/bosses.json)의 방어율·요구 포스, 없으면 방어율 숫자만.
    arcane_force·authentic_force: 사용자가 넣은 총 포스(보스 세팅 기준) — 넣으면 API 값 대신 쓴다(하이퍼·칭호 프리셋 보정 없이).
    없는 보스 id면 KeyError."""
    import dataclasses
    from engine.stats.force import boss as listed
    b = listed(boss_id) if boss_id else boss(defense)
    if snap is not None and (arcane_force is not None or authentic_force is not None):
        snap = dataclasses.replace(
            snap, arcane_force=snap.arcane_force if arcane_force is None else arcane_force,
            authentic_force=snap.authentic_force if authentic_force is None else authentic_force,
            hyper_force=snap.hyper_force if arcane_force is None else {},
            # 칭호 프리셋 차이도 사용자가 넣은 종류에는 안 붙인다(그 값이 이미 보스 세팅 기준)
            title_force={n: {"아케인": 0 if arcane_force is not None else v.get("아케인", 0),
                             "어센틱": 0 if authentic_force is not None else v.get("어센틱", 0)}
                         for n, v in (snap.title_force or {}).items()})
    return snap, b


def force_of(snap: CharacterSnapshot, setting: Setting, b: BossProfile) -> dict | None:
    """화면 표시: {'kind', 'required', 'current', 'damage_pct'} — 요구 포스 없는 보스는 None."""
    from engine.stats.force import character_force, force_info
    return force_info(b, character_force(snap, setting))


def summary(snap: CharacterSnapshot) -> dict:
    weapon = snap.equipment_presets[snap.active_equipment_preset]["무기"].part
    engine_sa = stat_attack_max(snap.final, job_profile(snap.character_class), weapon)
    f = snap.final
    return {
        "character_class": snap.character_class,
        "level": snap.level,
        "date": snap.date,
        "active_setting": asdict(snap.active_setting),
        "stat_attack": {"engine": engine_sa, "api": f.stat_attack_max},
        "combat_power_reference": f.combat_power,
        "final": {"stats": f.stats, "atk": f.atk, "matk": f.matk, "dmg": f.dmg, "boss": f.boss,
                  "fd": f.fd, "cd": f.cd, "ied": f.ied},
        "profile": {k: snap.profile.get(k) for k in ("name", "world", "guild", "image", "class_level", "date_create")},
        "equipment_presets": {str(n): [{"slot": it.slot, "name": it.name, "starforce": it.starforce, "icon": it.icon,
                                        "potential_grade": it.potential_grade, "additional_grade": it.additional_grade,
                                        "potentials": list(it.potentials), "additional": list(it.additional),
                                        "level": it.level, "special_ring_level": it.special_ring_level, "stats": it.tip_stats}
                                       for it in items.values()]
                              for n, items in snap.equipment_presets.items() if items},
        "excluded": sorted(set(snap.excluded)),
        "baseline": _baseline(snap),
    }


def _baseline(snap: CharacterSnapshot) -> dict | None:
    """버프 없는 기준을 썼는지(화면이 알려 줄 수 있게). 기준이 없으면 None."""
    if not snap.floors:
        return None
    from engine.stats.residual import FLOOR_KEYS, ON_KEYS, _raw_calibrate
    pending = bool(snap.floors.get("pending"))
    raw = _raw_calibrate(snap, CATALOG)
    # lowered = 기준에 맞추느라 바뀐 항목(이름은 예전 그대로 둔다 — 화면이 쓴다). 늘 켜는 버프 항목(ON_KEYS)은 올라갈 수도 있다(2026-12-01)
    lowered = [k for k in FLOOR_KEYS if k in snap.floors and
               (abs(getattr(raw, k) - snap.floors[k]) > 1e-9 if k in ON_KEYS else getattr(raw, k) > snap.floors[k] + 1e-9)]
    return {"pending": pending, "buffed": bool(lowered), "lowered": lowered,
            # 한 줄로 짧게(2026-12-01 화면 평가: 전 문구는 화면 폭을 꽉 채운 한 줄이라 읽히지 않았다)
            "note": ("늘 켜는 버프(쓸만한 샤프 아이즈 등)가 켜진 상태로 맞춰 계산했어요. 도핑·하루짜리 버프는 넣지 않아요." if lowered else
                     "최근 한 달의 스탯창을 불러와 늘 켜는 버프 기준을 확인하는 중이에요." if pending else
                     "최근 한 달의 스탯창과 비교해 지금 스탯창이 기준(늘 켜는 버프가 켜진 상태)과 같은 것을 확인했어요.")}


FREE_AXES = ("equipment", "hyper", "ability", "union", "link")


def free_breakdown(snap: CharacterSnapshot, top: Setting, b: BossProfile) -> list[dict]:
    """'먼저 무료로' 상승폭을 축별로: top이 지금 착용과 다른 축마다 그 축만 바꿨을 때의 실딜(큰 순).
    2026-11-16 사용자: +84.7%를 보고 장비가 빠져서인 줄 알았다 — 실제론 장비 +2.7%, 하이퍼·유니온이 +35%씩."""
    from dataclasses import replace
    active = snap.active_setting
    base = evaluate_setting(snap, active, b, CATALOG)
    if base <= 0:
        return []
    rows = [{"axis": ax, "from": getattr(active, ax), "to": getattr(top, ax),
             "relative_to_active": evaluate_setting(snap, replace(active, **{ax: getattr(top, ax)}), b, CATALOG) / base}
            for ax in FREE_AXES if getattr(top, ax) is not None and getattr(top, ax) != getattr(active, ax)]
    return sorted(rows, key=lambda x: x["relative_to_active"], reverse=True)


def power_estimate(snap: CharacterSnapshot, setting) -> int | None:
    """그 세팅의 오늘 전투력 추정(2026-12-07 사용자: '검색하면 그 캐릭 정보를 다 불러오잖아 — 전투력도 오늘 거에서 나와야지',
    '인게임에서 보여 주는 전투력으로 맞추자'). 넥슨은 지금 낀 세팅의 전투력 하나만 준다 — 그 값에 두 세팅의 전투력 공식 값
    (engine/stats/formula.combat_power_index, 오늘 장비·스탯으로 예측) 비율을 곱한다. 직업 상수는 비율에서 지워진다.
    예전(2026-11-30)에는 그 세팅을 끼고 있던 가장 최근 날의 기록을 썼는데, 그 뒤에 오른 스펙이 빠졌다(행복누림공익: 12월 1일 6470만).
    넥슨 전투력은 같은 날 스탯과 같이 움직이지 않을 때가 있다(11월 15~18일 전투력은 같은데 스공이 다름 — 마지막 갱신 값).
    지금 낀 세팅과 같으면 None — 넥슨 값을 그대로 쓴다."""
    from engine.stats.evaluate import predict_setting
    from engine.stats.formula import combat_power_index
    from engine.stats.residual import preset_items
    setting = setting if isinstance(setting, Setting) else Setting(**setting)
    worn = snap.active_setting
    if not snap.final.combat_power or all(getattr(setting, k) == getattr(worn, k) for k in ("equipment", "hyper", "ability")):
        return None
    job = job_profile(snap.character_class)

    def value(s):
        return combat_power_index(predict_setting(snap, s, CATALOG), job, preset_items(snap, s.equipment)["무기"].part)
    now = value(worn)
    return int(snap.final.combat_power * value(setting) / now) if now > 0 else None


def settings(snap: CharacterSnapshot, defense: float) -> dict:
    from engine.stats.evaluate import predict_setting
    from engine.stats.residual import preset_items
    from engine.stats.metrics import equivalent_main_stat
    b = boss(defense)
    ranked = rank_settings(snap, b, CATALOG)
    active = evaluate_setting(snap, snap.active_setting, b, CATALOG)
    base = predict_setting(snap, snap.active_setting, CATALOG)
    job = job_profile(snap.character_class)
    # 화면 기본 = 보스 세팅(2026-10-17 사용자: 처음 들어가면 보스 최적 세팅으로). 1위 조합의 예측 최종 스탯·스공
    top, top_index = ranked[0]
    pred = predict_setting(snap, top, CATALOG)
    weapon = preset_items(snap, top.equipment)["무기"].part
    best = {"setting": asdict(top), "stat_attack": stat_attack_max(pred, job, weapon), "power_estimate": power_estimate(snap, top),
            "final": {"stats": pred.stats, "atk": pred.atk, "matk": pred.matk, "dmg": pred.dmg, "boss": pred.boss,
                      "fd": pred.fd, "cd": pred.cd, "ied": pred.ied}}
    from engine.market.consult import stars_for
    return {"boss": asdict(b), "force": force_of(snap, ranked[0][0], b), "best": best,
            # 이 캐릭터에게 보여 줄 목표 성(2026-12-01 화면 평가 6회차: 세트 조합·갈아타기 패널은 구간과 상관없이 17·18·21·22성이었다 —
            # 목표 세팅 컨설팅과 같은 성을 쓰게 화면이 이 값을 받는다)
            "stars": list(stars_for(snap, top)),
            # 방어율 계수(1 − 방어율 × (1 − 방무)) = 이 보스에 들어가는 피해의 비율(2026-11-29). 0에 가까우면 '몇 % 오른다'가 수십만 %로 부푼다
            # (직업·구간 점검 실측: 방무 66.7%·방어율 300% → 계수 0.001, 30억 추천이 +92,314%) — 화면이 보스를 자동으로 낮추는 데 쓴다
            "armor": max(0.0, 1 - b.defense / 100 * (1 - pred.ied / 100)),
            "free_breakdown": free_breakdown(snap, top, b),
            # 2026-11-26 사용자: 전부 보스 세팅 기준 — 지금 착용(사냥용일 수 있다)이 아니라 1위 조합과 비교한 값을 같이 준다
            "ranking": [{"setting": asdict(s), "index": v, "relative_to_active": v / active if active > 0 else None,
                         "main_stat_vs_active": equivalent_main_stat(base, job, v / active) if active > 0 else None,
                         "relative_to_best": v / top_index if top_index > 0 else None,
                         "main_stat_vs_best": equivalent_main_stat(pred, job, v / top_index) if top_index > 0 else None}
                        for s, v in ranked]}


def main_stat_of(snap: CharacterSnapshot, setting, gain_pct: float) -> float:
    """보스 실딜이 gain_pct% 오르는 것을 주스탯으로 치면 얼마인지(engine.stats.metrics.equivalent_main_stat — 그 세팅의 예측 스탯 기준).
    2026-12-01 유저층 조사: 유저는 '환산'(주스탯으로 친 값)으로 말한다 — '+x%'만으로는 자기가 아는 숫자와 견줄 수 없다.
    환산주스탯 사이트의 값과 정의가 달라 같은 숫자는 아니다(화면에 적는다)."""
    from engine.stats.evaluate import predict_setting
    from engine.stats.metrics import equivalent_main_stat
    setting = setting if isinstance(setting, Setting) else Setting(**setting)
    return equivalent_main_stat(predict_setting(snap, setting, CATALOG), job_profile(snap.character_class), 1 + gain_pct / 100)


def meso_text(v: float | None) -> str | None:
    """메소 → "327억 9999만". 만 미만은 버린다(답변에 그대로 인용하도록 도구 결과에 싣는다)."""
    if v is None:
        return None
    if v < 0:                                   # '그 대신' 구매가 쓴 돈보다 싸면 음수 — 내림 나눗셈이 '-1조 9993억'을 만들었다(2026-12-09 검토)
        return "-" + meso_text(-v)
    jo, eok, man = int(v // 10**12), int(v % 10**12 // 100_000_000), int(v % 100_000_000 // 10_000)   # 1조부터는 조 단위(2026-11-29)
    return " ".join(p for p in (f"{jo}조" if jo else "", f"{eok}억" if eok else "", f"{man}만" if man else "") if p) or f"{int(v)}"


_NO_TOTAL = "총 옵션이 없어 평가하지 않았어요 — 툴팁 윗부분이 보이게 띄워 주세요"


def _resale(snap: CharacterSnapshot, setting: Setting, slot: str, resale: float) -> tuple[float, str | None]:
    """지금 그 부위 템을 팔 수 없으면(PC방 템, 2026-10-17) 판매 대금 0과 안내 문구."""
    from engine.enhance.fixed import cannot_sell
    from engine.stats.residual import preset_items
    cur = preset_items(snap, setting.equipment).get(slot)
    why = cannot_sell(cur) if cur is not None else None
    return (0, why) if why and resale else (resale, why)


def listings(snap: CharacterSnapshot, setting: Setting | None, defense: float, inputs: list,
             fee_rate: float = DEFAULT_FEE_RATE) -> dict:
    if not 0 <= fee_rate <= 0.1:
        raise ValueError(f"수수료율은 0~0.1 사이여야 해요(5%면 0.05): {fee_rate}")
    b = boss(defense)
    chosen = setting or rank_settings(snap, b, CATALOG)[0][0]
    # 총 옵션 없이 평가하면 기본 스탯 0인 템처럼 계산돼 큰 음수가 나온다(2026-10-04 실사용 -19.5%) → 보류
    held = [{"name": x.name, "price_text": meso_text(x.price), "reason": _NO_TOTAL} for x in inputs if not x.total]
    notes = {}
    built = []
    for x in inputs:
        if not x.total:
            continue
        resale, why = _resale(snap, chosen, x.slot, x.resale)
        if why:
            notes[x.slot] = why
        built.append(Listing(x.slot, item_from_input(x.slot, x.part, x.name, x.total, x.potentials, snap.level, x.starforce),
                             x.price, resale, fee_rate))
    ranked = rank_listings(snap, chosen, built, b, CATALOG) if built else []
    return {"setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b), "held": held, "fee_rate": fee_rate,
            "fee_note": "판매 수수료는 사는 가격엔 붙지 않고, 지금 템 판매 대금(resale)에서만 빠져요.",
            "ranking": [{"slot": e.listing.slot, "name": e.listing.item.name, "price": e.listing.price,
                         "price_text": meso_text(e.listing.price),
                         "cooldown_s_not_valued": cooldown_seconds(e.listing.item),  # 실딜 계산에 안 들어간 쿨감 초
                         "resale": e.listing.resale, "net_resale": net_resale(e.listing.resale, fee_rate),
                         "net_cost": e.listing.price - net_resale(e.listing.resale, fee_rate),
                         "net_cost_text": meso_text(e.listing.price - net_resale(e.listing.resale, fee_rate)),
                         "delta_pct": e.delta_pct, "per_100m": e.per_100m,
                         "main_stat_gain": e.main_stat_gain, "main_stat_gain_per_100m": e.main_stat_gain_per_100m,
                         "excluded": e.listing.item.excluded,
                         **({"resale_note": notes[e.listing.slot]} if e.listing.slot in notes else {})} for e in ranked]}


def _conditions(c):
    from engine.enhance.starforce import StarforceConditions
    return StarforceConditions(**c.model_dump())


def _dist(d) -> dict:
    return {"mean": d.mean, "median": d.median, "p75": d.p75, "p90": d.p90}


def starforce(body) -> dict:
    from engine.enhance.starforce import expected_cost, simulate
    cond = _conditions(body.conditions)
    exact = expected_cost(body.level, body.start, body.target, body.destroy_cost, cond)
    mc = simulate(body.level, body.start, body.target, body.destroy_cost, cond, body.trials, seed=20261003)
    return {"exact_mean": exact, "distribution": _dist(mc), "conditions": body.conditions.model_dump(),
            "note": "확률은 2026-03 기준(스타캐치 상시 적용), 비용 공식은 비공식(나무위키)"}


def cube(body) -> dict:
    from engine.enhance.cube import CubeTable, cubes_needed, kind_of, lines_at_least, stat_sum_at_least, \
        success_probability
    from engine.market.cube_value import reset_cost_for
    preds = [lines_at_least(k, n) for k, n in body.lines_at_least.items()]
    preds += [stat_sum_at_least(t.key, t.percent, t.value) for t in body.sum_at_least]
    if not preds:
        raise ValueError("목표 조건(lines_at_least 또는 sum_at_least)을 하나 이상 넣어 주세요")
    table = CubeTable.load(body.table)
    p = success_probability(table, lambda opts: all(f(opts) for f in preds))
    kind = kind_of(body.table)  # 에디셔널은 재설정 비용표가 다르다(engine/data/cube_additional_cost.json)
    cost = reset_cost_for(kind, body.level, body.grade)
    out = {"probability": p, "cost_per_reset": cost, "kind": kind}
    if p > 0:
        d = cubes_needed(p)
        out["cubes"] = _dist(d)
        out["meso"] = {k: v * cost for k, v in _dist(d).items()}
    return out


def craft_compare(body) -> dict:
    from engine.market.craft import CraftPlan, compare_listing
    plan = CraftPlan(body.base_price, body.level, body.start_star, body.target_star, body.destroy_cost,
                     _conditions(body.conditions), body.cube_p, body.cube_cost)
    c = compare_listing(plan, body.price)
    return {"price": c.price, "craft_mean": c.craft_mean, "distribution": _dist(c.distribution),
            "ratio_to_mean": c.ratio_to_mean, "prob_craft_costs_more": c.prob_craft_costs_more,
            "note": "추옵(환불) 비용 미포함"}


def optimize(snap: CharacterSnapshot, setting: Setting | None, defense: float, budget: float, candidates: list,
             fee_rate: float = DEFAULT_FEE_RATE) -> dict:
    from engine.optimize.budget import Action, greedy
    from engine.stats.evaluate import Evaluator
    b = boss(defense)
    chosen = setting or rank_settings(snap, b, CATALOG)[0][0]
    actions = [Action(x.slot, item_from_input(x.slot, x.part, x.name, x.total, x.potentials, snap.level, x.starforce),
                      x.price - net_resale(_resale(snap, chosen, x.slot, x.resale)[0], fee_rate), x.name) for x in candidates]
    plan = greedy(Evaluator(snap, chosen, b, CATALOG), actions, budget)
    return {"setting": asdict(chosen), "budget": budget, "spent": plan.spent, "gain_pct": plan.gain_pct,
            "actions": [{"slot": a.slot, "name": a.item.name, "cost": a.cost} for a in plan.actions]}


def _set_change(snap: CharacterSnapshot, setting: Setting, slot: str, item) -> list[dict]:
    """그 자리 템을 item으로 바꿀 때 개수가 달라지는 세트와, 그 때문에 사라지거나 켜지는 단계의 효과 문장."""
    from engine.stats.residual import preset_items
    from engine.stats.sets import count_sets
    worn = preset_items(snap, setting.equipment)
    branches = job_profile(snap.character_class).branches
    before = count_sets(list(worn.values()), branches, CATALOG)
    after = count_sets([item if s == slot else it for s, it in worn.items()] + ([] if slot in worn else [item]), branches, CATALOG)
    out = []
    for name in sorted(set(before) | set(after)):
        b, a = before.get(name, 0), after.get(name, 0)
        if a == b:
            continue
        tiers = {int(n): text for n, text in (CATALOG.tiers.get(name) or {}).items()}
        out.append({"set": name, "before": b, "after": a,
                    "lost": [" ".join(str(tiers[n]).split()) for n in sorted(tiers) if a < n <= b],
                    "gained": [" ".join(str(tiers[n]).split()) for n in sorted(tiers) if b < n <= a]})
    return out


def vision_items(snap: CharacterSnapshot | None, setting: Setting | None, defense: float, listings: list[dict],
                 seen: set[str]) -> list[dict]:
    """비전으로 읽은 매물을 평가한다. 반지·펜던트는 슬롯 후보 중 실딜이 가장 오르는 자리를 고른다."""
    from engine.stats.evaluate import evaluate_setting, predict_setting, swap_item
    from engine.stats.metrics import equivalent_main_stat
    from server.vision import SLOTS_BY_CATEGORY, signature

    out = []
    b = boss(defense)
    chosen = (setting or rank_settings(snap, b, CATALOG)[0][0]) if snap else None
    base = evaluate_setting(snap, chosen, b, CATALOG) if snap else None
    from server.score import expected_from_item
    worn = [it for preset in (snap.equipment_presets.values() if snap else []) for it in preset.values()]
    own = {(it.name, tuple(sorted(it.potentials))) for it in worn if it.potentials}
    # 잠재 없는 착용 템(포켓·훈장·특수 반지)은 이름 + 총 옵션으로 알아본다
    own_plain = {(it.name, _total_key(expected_from_item(it)["total"])) for it in worn
                 if not it.potentials and it.core is not None}
    own_rings = [it for it in worn if it.special_ring_level]
    for x in listings:
        sig = signature(x)
        from server.vision import checksum_failures, unverified_lines
        row = {"signature": sig, "read": x, "evaluated": False,
               "unverified_lines": unverified_lines(list(x.get("potentials") or [])),
               "unverified_totals": checksum_failures(x),
               "starforce_note": ("스타포스는 툴팁 별을 코드로 센 값이에요" if x.get("starforce_source") == "별 세기" else
                                  "스타포스는 화면 판독값이라 틀릴 수 있어요(확인 필요) — 실딜은 총 옵션으로 계산해서 영향이 없어요")}
        if sig in seen:
            out.append(row)
            continue
        if snap is None:
            row["reason"] = "캐릭터를 먼저 조회해 주세요 — 조회하면 자동으로 다시 평가해요"
            out.append(row)
            continue
        main_lines = sorted(x.get("potential_lines") or x.get("potentials") or [])
        if (main_lines and (x.get("name"), tuple(main_lines)) in own) or (
                not main_lines and (x.get("name"), _total_key(x.get("total"))) in own_plain):
            # 넥슨 API의 착용 템과 이름·윗잠이 같다 = 옆에 뜬 '현재 장착 중인 장비' 비교 툴팁(AI가 놓쳐도 잡는다)
            row["equipped"] = True
            row["reason"] = "지금 착용 중인 템이에요(비교 툴팁) — 매물로 평가하지 않아요"
            out.append(row)
            continue
        if row["unverified_totals"]:
            # 괄호 합이 안 맞으면 숫자를 잘못 읽은 것 — 틀린 숫자로 평가하지 않는다(실측값 원칙)
            row["reason"] = ("총 옵션 검산이 맞지 않아요(" + ", ".join(row["unverified_totals"])
                             + ") — 화면이 작게 잡혔을 수 있어요. 툴팁을 다시 띄워 주세요")
            out.append(row)
            continue
        if not x.get("total"):
            # 총 옵션 없이 평가하면 기본 스탯 0인 템처럼 계산돼 큰 음수가 나온다 → 보류
            row["reason"] = "총 옵션을 읽지 못했어요 — 툴팁 윗부분(STR·INT·마력 합계)이 보이게 띄워 주세요"
            out.append(row)
            continue
        cat = x.get("category") or "기타"
        if cat == "보조무기":
            # 보조무기는 직업마다 종류가 다르다(engine/market/secondary.py) — 낄 수 없는 종류는 평가하지 않는다
            from engine.market.recommend import UNTRADEABLE_SECONDARY_JOBS
            from engine.market.secondary import secondary_fits
            if snap.character_class in UNTRADEABLE_SECONDARY_JOBS:
                row["reason"] = f"{snap.character_class}는 보조무기를 경매장에서 살 수 없어요(교환 불가) — 지금 보조무기에 큐브만 가능해요"
                out.append(row)
                continue
            mine = snap.equipment_presets.get(chosen.equipment, {}).get("보조무기")
            fits = secondary_fits(mine.part if mine else None, job_profile(snap.character_class).branches,
                                  x.get("equip_type"), x.get("job_groups"), snap.character_class, x.get("wear_job"))
            if fits is False:
                row["reason"] = (f"이 캐릭터가 낄 수 없는 보조무기로 보여요(매물 {x.get('equip_type')}"
                                 + (f"·{'/'.join(x.get('job_groups') or [])}" if x.get("job_groups") else "")
                                 + f", 지금 낀 보조무기는 {mine.part if mine else '없음'}) — 평가하지 않아요")
                out.append(row)
                continue
            if fits is None:
                row["secondary_note"] = "툴팁의 장비분류(보조무기 종류)를 못 읽어서, 이 캐릭터가 낄 수 있는 보조무기인지 확인이 필요해요"
        slots = SLOTS_BY_CATEGORY.get(cat, (cat,))
        if not x.get("special_ring_level"):  # 일반 반지 매물은 특수 반지 칸에 넣지 않는다(2026-10-11)
            from engine.stats.residual import preset_items
            worn = preset_items(snap, chosen.equipment)
            slots = tuple(s for s in slots if not (worn.get(s) and worn[s].special_ring_level))
            if not slots:
                row["reason"] = "반지 칸이 모두 특수 반지예요 — 특수 반지 스킬 효과는 실딜에 없어서 일반 반지와 바꾸는 평가는 하지 않아요"
                out.append(row)
                continue
        item = item_from_input(slots[0], x.get("part") or cat, x.get("name") or "?", x.get("total") or {},
                               x.get("potentials") or [], snap.level, x.get("starforce") or 0)
        scored = [(s, swap_item(snap, chosen, s, item, b, CATALOG)) for s in slots]
        slot, new = max(scored, key=lambda t: t[1])
        delta = (new / base - 1) * 100 if base else None
        gain = equivalent_main_stat(predict_setting(snap, chosen, CATALOG), job_profile(snap.character_class),
                                    new / base) if base else None
        price = x.get("price")
        ring = next((it for it in own_rings if it.name == x.get("name")), None) or (
            own_rings[0] if own_rings and x.get("special_ring_level") else None)
        if ring is not None or x.get("special_ring_level"):
            lv = x.get("special_ring_level")
            row["special_ring_note"] = (
                "특수 반지 스킬 효과는 실딜 계산에 없어요 — 스탯만 계산했어요. "
                f"이 매물 {f'{lv}레벨' if lv else '레벨 못 읽음'}"
                + (f" · 지금 낀 {ring.name} {ring.special_ring_level}레벨" if ring else ""))
        try:
            row["scouter"] = scouter_delta(snap, chosen, slot, item)  # 사람이 읽는 변화량(변화량 복사 버튼)
        except Exception:  # noqa: BLE001 — 변화량을 못 구해도 평가는 보여 준다
            row["scouter"] = None
        # 세트 효과 변화: 옵션만 보면 좋아 보이는 매물이 낮게 나오는 까닭(2026-11-26 실사용 — 에스텔라를 데아 시두스로 바꾸면
        # 여명 3세트가 깨져 올스탯·마력이 빠지는데 화면에는 숫자만 있어 계산이 맞는지 알 수 없었다)
        row["set_change"] = _set_change(snap, chosen, slot, item)
        row.update({"evaluated": True, "slot": slot, "setting": asdict(chosen), "delta_pct": delta,
                    "main_stat_gain": gain, "excluded": item.excluded,
                    "per_100m": (delta / (price / 1e8)) if (delta is not None and price) else None})
        out.append(row)
    return out


def plan_metrics(snap: CharacterSnapshot, setting, m: dict | None) -> dict | None:
    """계획이 끝난 상태를 세 단위로(2026-12-09 사용자: 전투력으로 묻든 실딜로 묻든 환산주스탯으로 묻든 일관된 답이 나와야 한다):
    보스 실딜 상승률·전투력 상승률(넥슨 전투력 공식)·환산 주스탯(실딜 상승을 주스탯으로 친 값). 같은 캐릭터 안의 비율이라 직업 상수는 지워진다."""
    if not m:
        return None
    boss_gain = (m["boss_mult"] - 1) * 100
    return {"boss_gain_pct": boss_gain, "power_gain_pct": (m["power_mult"] - 1) * 100,
            "main_stat": main_stat_of(snap, setting, boss_gain), "boss_label": m["boss_name"], "approx_power": m["approx_power"]}


@with_basis
def target_roadmap(snap: CharacterSnapshot, defense: float, observed: list[dict] | None, current_ratio: float,
                   target_ratio: float, events=None, budget: float | None = None, flames: bool = False,
                   max_steps: int = 120, prefer: tuple | None = None, chaos: bool = False, trace_price: float | None = None,
                   spread: bool = False, hexa_cores: bool = True, erda: int | None = None, rescroll: bool = False,
                   recube: bool = False, metric: str = "boss", report_defense: float | None = None) -> dict:
    """목표 배율 로드맵 + 사람이 읽는 장비 변화량(변화량 복사: 큐브·스타포스·HEXA 스탯·심볼. HEXA 코어는 칸이 없어 빠진다)."""
    from engine.market.events import Events
    from engine.market.hexa_paths import _block, _lines
    from engine.market.symbol_paths import extra_of
    from engine.market.target_roadmap import target_roadmap as build
    from engine.stats.model import StatBlock
    from engine.stats import hexa as H
    events = events or Events()
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    r = build(snap, chosen, b, CATALOG, events, observed or [], current_ratio, target_ratio, max_steps=max_steps, budget=budget, flames=flames,
              prefer=prefer, chaos=chaos, trace_price=trace_price, spread=spread, hexa_cores=hexa_cores, erda=erda,
              rescroll=rescroll, recube=recube, metric=metric,
              report_boss=boss(report_defense) if report_defense is not None else None)
    job = job_profile(snap.character_class)
    extra = None
    for core in snap.hexa_stat:
        lv = r["hexa_stat"].get(core["core"])
        if lv:
            sub_lv = (H.MAX_G - lv) / 2
            d = H.delta(_block(_lines(core, lv, (sub_lv, sub_lv)), job), _block(core["lines"], job))
            extra = d if extra is None else {k: extra[k] + d[k] for k in ("pct", "nopct")}
    if r.get("hexa_type_extra"):                           # HEXA 스탯 종류 바꾸기로 바뀐 스탯(2026-11-29)
        d = r["hexa_type_extra"]
        extra = d if extra is None else {k: extra[k] + d[k] for k in ("pct", "nopct")}
    sym_stat: dict = {}  # 심볼 단계로 늘어난 주스탯(%미적용) — MapleScouter '% 미적용' 칸
    for s in r["steps"]:
        if s["path"] == "심볼":
            for k, v in s["stat_gain"].items():
                sym_stat[k] = sym_stat.get(k, 0.0) + v
    if sym_stat:
        d = extra_of(sym_stat)
        extra = {"pct": StatBlock(), **d} if extra is None else {"pct": extra["pct"], "nopct": extra["nopct"] + d["nopct"]}
    steps = [{**s, "cost_text": meso_text(s["cost"]), "total_cost_text": meso_text(s["total_cost"])} for s in r["steps"]]
    eq = sum(1 for s in r["steps"] if s["path"] in ("큐브", "스타포스", "HEXA 스탯", "HEXA 스탯 종류", "심볼", "리턴작", "구매"))
    scouter = (scouter_delta_multi(snap, chosen, r["changed"], extra, label=f"목표 실딜 +{target_ratio / current_ratio * 100 - 100:g}% 로드맵")
               if (r["changed"] or extra) else None)
    hexa_core = [s for s in r["steps"] if s["path"] == "HEXA 코어"]
    mult_core = 1.0
    for s in hexa_core:
        mult_core *= 1 + s["delta_pct"] / 100
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b),
            **empty_slots(snap, chosen, r["steps"]),
            "events": {**asdict(events), "label": events.label()},
            "current_ratio": current_ratio, "target_ratio": target_ratio, "needed_multiplier": r["needed_multiplier"],
            "reached": r["reached"], "final_ratio": r["final_ratio"], "total_cost": r["total_cost"],
            "total_cost_text": meso_text(r["total_cost"]), "steps": steps, "equipment_steps": eq,
            "scouter": scouter, "hexa_core_multiplier": mult_core, "skipped_first": r["skipped_first"], "skipped_key": r.get("skipped_key"),
            "cube_candidates": r["cube_candidates"], "erda_used": r.get("erda_used", 0), "erda_have": erda,
            "metrics": plan_metrics(snap, chosen, r.get("metrics")),
            **owned_summary(r),
            "note": ("스페어 값·썬데이 이벤트·추옵(환생의 불꽃)은 아직 로드맵에 넣지 않아요 — 실제 비용은 이보다 클 수 있어요. "
                     "숫자는 지금 보스 실딜을 100으로 놓은 우리 계산값이에요 — 다른 계산기의 배율이 아니에요(레벨 보정은 그대로, 포스 보정은 고른 보스의 요구 포스로 계산 — 심볼로 포스가 오르면 실딜에 들어가요). 스타포스는 한 성씩, 심볼은 한 레벨씩 이어서"
                     "(심볼 비용은 강화 메소만 — 심볼 개수는 단계마다 따로), "
                     f"큐브는 부위마다 한 단계, HEXA 코어는 코어마다 몇 레벨까지 갈지(솔 에르다 {r.get('erda_used', 0)}개가 있다고 봤어요 — 거래 불가). "
                     "경매장 구매 = 경로 비교와 같은 매물(최근 30일 판매 완료 시세·화면 관측)을 그 값에 산다고 본 것 — 같은 템이 그 값에 다시 나온다는 보장은 없고, "
                     "지금 템 판매 대금은 빼지 않았어요. " + CRAFT_NOTE + "변화량 복사에는 HEXA 코어가 빠져요"
                     "(입력칸이 없어요) — 그 몫은 따로 곱해 계산했어요.")}


MIN_BUDGET = 10_000  # 이보다 작은 예산은 '50억'을 50으로 넣은 단위 실수다
PLAN_STEPS = 16  # 메소를 넣지 않았을 때 계산하는 단계 수(화면은 앞의 몇 줄과 경매장에서 살 수 있는 첫 줄을 보여 준다)
_BUDGET_STEP = ("slot", "path", "name", "kind", "grade", "lines_good", "target", "flame", "from_star", "to_star", "from_level", "to_level", "labels",
                "cost", "cost_text", "delta_pct", "per_100m", "total_cost_text", "mode", "slots", "attempts", "traces", "removed",
                "erda", "fragments", "replaces", "pct", "stat", "stat_any", "chaos_pct", "white", "whites", "trace_price", "assumed",
                "owned_used", "listing", "sold", "seen_at", "source", "price", "replaced_cost", "craft", "fills_empty")


BUDGET_STEPS = 300
PLAN_TRACE_PRICE = 2700.0   # 주문의 흔적 1개 메소 — 시세 출처가 없어 사용자가 정한 기본값(2026-12-06), AI 목표 계획과 같다
PLAN_FRAGMENT_PRICE = 7e6   # 솔 에르다 조각 1개 메소 — 추천 조합 기본값과 같다(시세 출처 없음, 화면에 적는다)


OWNED_NOTE = ("가진 큐브(교환 불가)는 등급 올리기에 먼저 써요 — 실버(장인의 큐브와 같은 확률) → 골드(명장의 큐브와 같은 확률), 에디는 브론즈 "
              "에디셔널. 다 써도 못 오르면 그 등급은 메소 재설정(천장 포함 평균)으로 셌고, 줄 맞추기는 메소 재설정이에요. 에테르넬(250제)에는 안 써요. "
              "쓰는 개수는 평균이에요")


# 넥슨 장비 칸(예비 특수 반지 제외). 펜던트는 '펜던트'·'펜던트2'
from engine.market.paths import empty_slots_of  # noqa: E402


CRAFT_NOTE = ("'사서 강화'(직작 갈아타기)는 지금 끼우면 손해인 매물을 사서 17~22성까지 올리고 필요하면 잠재·에디를 큐브로 맞춘 값이에요 — "
              "스타포스는 평균 비용이고 파괴되면 같은 값의 베이스를 다시 산다고 봤어요. 추옵은 매물 그대로예요. "
              "산 템의 성별 상승은 직업 스탯 두 개와 공/마만 셌어요(매물의 기본 옵션을 몰라 낮게 잡은 값). ")


def empty_slots(snap: CharacterSnapshot, setting, steps: list[dict] | None = None) -> dict:
    """비어 있는 장비 칸(2026-12-09 페르소나 점검 — 입문 유저): 계획은 낀 템을 올리는 것만 계산한다. 칸이 여럿 빈 캐릭터에
    '귀고리 큐브 5억'을 권하고 빈 칸은 말하지 않았다. 한벌옷이면 하의는 빈 칸이 아니다."""
    from engine.stats.residual import preset_items
    setting = setting if isinstance(setting, Setting) else Setting(**setting)
    worn = preset_items(snap, setting.equipment)
    empty = empty_slots_of(worn)
    if not empty:
        return {}
    filled = [s for s in empty if any(st.get("fills_empty") and st.get("slot") == s for st in steps or ())]
    rest = [s for s in empty if s not in filled]
    head = f"장비 칸 {len(empty)}곳({'·'.join(empty)})이 비어 있어요 — "
    if filled:   # 2026-12-10 사용자: '둘다 만들어' — 판매 완료 시세가 있는 부위는 빈 칸에 살 템을 계획에 넣는다
        note = (f"이 계획에 {'·'.join(filled)} 칸을 경매장 시세로 채우는 줄('빈 칸 채우기')이 들어 있어요. "
                + (f"{'·'.join(rest)}은(는) 시세 자료가 없거나 예산·순서에 안 들어와 빠졌어요(무기·엠블렘은 낄 수 있는 종류를 확인할 수 없어 권하지 않아요. 보조무기는 이 직업이 끼는 종류의 매물만 봐요). " if rest else "")
                + "빈 칸에 템을 채우는 것이 보통 가장 큰 스펙업이에요.")
    else:
        note = ("이 계획에는 빈 칸을 채우는 줄이 없어요(그 부위 시세 자료가 없거나 예산에 안 들어와요) — 낀 템을 올리는 것만 계산했어요. "
                "빈 칸에 템을 채우는 것이 보통 가장 큰 스펙업이라, 그것부터 하세요(채운 뒤 다시 조회하면 그 템도 계획에 들어가요).")
    return {"empty_slots": empty, "empty_filled": filled, "empty_note": head + note}


def owned_summary(r: dict) -> dict:
    """가진 큐브(2026-12-07 사용자: '교불이라 가진 개수만 적고 없으면 그냥 메소로'): 넣은 개수·계획이 쓰는 평균 개수·가정."""
    have = r.get("owned_cubes") or {}
    if not have:
        return {}
    used = r.get("owned_used") or {}
    return {"owned_cubes": have, "owned_used": {n: round(used.get(n, 0.0), 1) for n in have}, "owned_note": OWNED_NOTE}


def budget_roadmap(snap: CharacterSnapshot, defense: float, observed: list[dict] | None, budget: float | None = None,
                   steps: int | None = None, events=None, fragment_price: float | None = None, erda: int | None = None,
                   trace_price: float | None = PLAN_TRACE_PRICE) -> dict:
    """업그레이드 계획 하나(2026-11-23 사용자: 계획 하나로 합친다). 목표 배율 로드맵 엔진의 예산 모드 —
    억당 효율 순으로 쌓는다(추옵 재설정 포함). budget(가진 메소)이 있으면 남은 돈으로 못 하는 단계는 건너뛰어 예산을 채우고,
    없으면 효율 순서 앞의 steps개(기본 PLAN_STEPS). 큐브 단계에는 route(경매장에서 살 수 있는 템인지)를 붙인다."""
    if budget is not None and (not isinstance(budget, (int, float)) or budget < MIN_BUDGET):
        raise ValueError(f"budget은 메소 정수다(50억 → 5000000000). {budget}는 억·만 단위로 넣은 것 같다 — 메소로 다시 넣는다")
    from engine.market.recommend import _route
    from engine.stats.residual import preset_items
    # 가진 메소를 넣었으면 단계 상한을 300으로(2026-12-01 점검: 120단계에서 멈춰 300억 중 184억이 남은 채 끝난 캐릭터가 있었다 — 샤이닝으로
    # 강화가 싸지면 작은 단계가 많아져 그 상한에 먼저 걸린다). 메소를 안 넣은 기본 화면은 전과 같다
    limit = max(1, min(int(steps), 120)) if steps else (BUDGET_STEPS if budget is not None else PLAN_STEPS)
    # HEXA(2026-12-06 사용자: 내신부레테로 검색했는데 스킬 코어가 안 뜬다): 이 화면은 조각 값을 넘기지 않아 HEXA가 늘 빠졌다.
    # 추천 조합(consult_best)과 같은 기본 700만 — 솔 에르다는 메소로 못 사니 단계마다 개수를 적는다(erda, erda_used)
    from engine.market.events import Events
    # fragment_price: None이면 기본(이벤트에 값이 없을 때 700만), 0이면 HEXA를 뺀다. erda: 가진 솔 에르다(코어는 그 안에서)
    events = events or Events()
    if fragment_price is not None:
        events = dataclasses.replace(events, fragment_price=max(0.0, float(fragment_price)))
    elif not events.fragment_price:
        events = dataclasses.replace(events, fragment_price=PLAN_FRAGMENT_PRICE)
    # events(2026-11-30 사용자: 샤타포스가 적용이 안 되어 있다): 스타포스 이벤트(샤이닝 = 30% 할인 + 21성 이하 파괴 30% 감소 등)를 강화 단계 비용에 넣는다
    # rescroll·recube(2026-12-06 사용자: 업그레이드 화면도 똑같이): 먼저 고른 싼 단계(에픽 2줄·낮은 리턴작 목표)에 부위가 묶이지 않게 —
    # 고른 뒤 더 높은 등급·목표를 '그 대신'(더 드는 만큼)으로 다시 견준다. AI 목표 계획과 같은 셈
    # 주문서(2026-12-06 사용자: 떡작도 넣어봐): 주흔작(순백 포함)·놀긍 떡작도 같은 순서에 — 주흔은 1개 PLAN_TRACE_PRICE로 친다
    # trace_price=None이면 주흔이 드는 단계(주흔작·떡작)를 빼고 예전처럼 리턴작만
    again = dict(rescroll=True, recube=True, trace_price=trace_price, spread=trace_price is not None)
    r = target_roadmap(snap, defense, observed, 100.0, 1e9, events, budget=budget, flames=True, max_steps=limit, chaos=True, erda=erda, **again)
    # 효율 순으로 채우면 큰 한 단계가 예산 밖으로 밀려 합계가 낮아질 수 있다(2026-12-01 점검: 샤이닝을 켜 강화가 싸지자 300억 합계가
    # +67.2% → +61.0%로 내려간 캐릭터가 있었다). 처음 건너뛴 단계를 먼저 하는 계획도 재서 누적 실딜이 큰 쪽을 쓴다
    # 비교는 건너뛴 단계가 큰 한 단계(가진 메소의 10% 이상)일 때만 — 작은 단계는 먼저 해도 합계가 거의 같고, 계획을 한 번 더 재면 첫 응답이 두 배(운영 7.6초)였다
    if budget is not None and r.get("skipped_key") and budget * 0.1 <= r["skipped_first"]["cost"] <= budget:
        alt = target_roadmap(snap, defense, observed, 100.0, 1e9, events, budget=budget, flames=True, max_steps=limit, prefer=r["skipped_key"],
                             chaos=True, erda=erda, **again)
        if alt["steps"] and (not r["steps"] or alt["steps"][-1]["multiplier"] > r["steps"][-1]["multiplier"] + 1e-9):
            r = alt
    worn = preset_items(snap, r["evaluation_setting"]["equipment"])

    def brief(s):
        out = {k: s[k] for k in _BUDGET_STEP if s.get(k) is not None}
        if s["path"] == "큐브" and worn.get(s["slot"]) is not None:
            out["route"] = _route(worn[s["slot"]], snap.character_class)  # '경매장' = 사서 바꿀 수 있다, '큐브' = 지금 템에 큐브만
        return out

    done, spent, skipped = r["steps"], r["total_cost"], r["skipped_first"]
    # 뒤에서 '그 대신'으로 바뀐 줄(2026-12-06): 주문서는 되돌릴 수 없어 앞 줄을 하면 손해다 — 바꾸는 줄 번호를 붙여 화면이 '건너뛰라'고 적는다.
    # 큐브는 이어서 돌리면 되니 '몇 번째에서 더 높은 등급으로'만 알린다
    group = lambda s: (("주문서", s["slot"]) if s["path"] in ("리턴작", "주흔작")       # noqa: E731
                       else ("큐브", s["slot"], s.get("kind")) if s["path"] == "큐브" else None)
    replaced_by: dict = {}
    for i, s in enumerate(done):
        if s.get("replaces") and group(s):
            for j in range(i - 1, -1, -1):
                if group(done[j]) == group(s) and j not in replaced_by:
                    replaced_by[j] = i + 1
                    break
    # 구매(2026-12-08): 손댄 부위를 '그 대신' 사면 그 부위의 앞 강화·큐브·주문서 줄은 건너뛴다
    buy_replaced = set()
    for i, s in enumerate(done):
        if s["path"] == "구매" and s.get("replaces"):
            for j in range(i):
                if done[j].get("slot") == s["slot"] and done[j]["path"] in ("스타포스", "큐브", "리턴작", "주흔작", "추옵", "구매"):
                    replaced_by[j] = i + 1
                    buy_replaced.add(j)
    for j in replaced_by:                                       # 여러 번 바뀌면 마지막 줄로(16 → 39 → 64면 16도 64로)
        while replaced_by[j] - 1 in replaced_by:
            replaced_by[j] = replaced_by[replaced_by[j] - 1]
    # 계획에서 주문서(리턴작·떡작·주흔작)를 하는 칸 → 마지막으로 고른 단계 번호와 종류(앞 계획을 '그 대신' 바꾼 칸은 뒤의 것)
    planned = {s["slot"]: i + 1 for i, s in enumerate(done) if s["path"] in ("리턴작", "주흔작")}
    plan_path = {s["slot"]: ("놀긍 떡작" if s["path"] == "리턴작" and s.get("target") is None else s["path"])
                 for s in done if s["path"] in ("리턴작", "주흔작")}
    per_pct = main_stat_of(snap, r["evaluation_setting"], 1.0) if done else 0.0     # 실딜 1%가 주스탯으로 얼마인지(상승률에 비례한다)
    # 경매장에서 찾는다면: 살 수 있는 큐브 후보 중 억당이 가장 좋은 것(계획에 이미 있어도 준다 — 화면이 겹치면 안 그린다)
    # 1억당 +0.0005%가 안 되는 후보는 권하지 않는다(2026-12-01 화면 평가 2회차: 300레벨 랭커에게 '장갑 에디 레전드리 3줄 +0.000% · 1조 3428억'이
    # '경매장에서 찾는다면 이것부터'로 나왔다 — 화면에 +0.000%로 찍히는 것은 추천이 아니다)
    auction = next((b for b in (brief(c | {"cost_text": meso_text(c["cost"])}) for c in r["cube_candidates"])
                    if b.get("route") == "경매장" and (b.get("per_100m") or 0) >= 0.0005), None)
    return {"evaluation_setting": r["evaluation_setting"], "boss": r["boss"], "basis_warning": r.get("basis_warning"),
            "budget": budget, "budget_text": meso_text(budget) if budget is not None else None,
            # 같은 칸(2026-12-05): 계획이 리턴작으로 쓰는 칸은 주문서 작·리턴작 목록에 표시한다(둘 중 하나라서)
            "scrolls": [x | ({"plan_step": planned[x["slot"]], "plan_path": plan_path[x["slot"]]} if x["slot"] in planned else {})
                        for x in scroll_rows(snap, Setting(**r["evaluation_setting"]), defense)],
            "chaos": [x | ({"plan_step": planned[x["slot"]], "plan_path": plan_path[x["slot"]]} if x["slot"] in planned else {})
                      for x in chaos_rows(snap, Setting(**r["evaluation_setting"]), defense)],
            # 주스탯으로 치면(2026-12-01): 상승폭을 유저가 쓰는 단위로도 준다 — 줄마다 '여기까지'(main_stat_after)와 계획 전체(main_stat)
            "steps": [brief(s) | {"gain_pct_after": (s["multiplier"] - 1) * 100, "main_stat_after": (s["multiplier"] - 1) * 100 * per_pct}
                      | ({"replaced_by": replaced_by[i]} if i in replaced_by else {})
                      | ({"replaced_by_buy": True} if i in buy_replaced else {}) for i, s in enumerate(done)],
            "main_stat": (done[-1]["multiplier"] - 1) * 100 * per_pct if done else 0.0,
            "spent_text": (meso_text(spent) if spent else "0"),
            "left_text": meso_text(budget - spent) if budget is not None else None,
            "gain_pct": (done[-1]["multiplier"] - 1) * 100 if done else 0.0,
            "metrics": r.get("metrics"),
            "auction_pick": auction,
            "events_label": events.label(),
            "erda_used": r.get("erda_used", 0), "erda_have": erda, "fragment_price": events.fragment_price, "trace_price": trace_price,
            **owned_summary(r),
            **empty_slots(snap, r["evaluation_setting"], done),
            "next_step": None if skipped is None else (
                brief(skipped | {"cost_text": meso_text(skipped["cost"])})
                | {"short_text": meso_text(skipped["cost"] - (budget - spent))}),
            "note": ("억당 효율이 높은 단계부터 쌓았어요. "
                     + (f"HEXA 코어는 솔 에르다 조각 1개 {meso_text(events.fragment_price)}으로 쳤고, 솔 에르다(거래 불가)는 "
                        + (f"가진 {erda}개 안에서 골랐어요. " if erda is not None else f"{r.get('erda_used', 0)}개가 있다고 봤어요. ")
                        if events.fragment_price else "조각 값이 0이라 HEXA는 넣지 않았어요. ")
                     + "가진 메소를 넣으면 남은 돈으로 못 하는 단계는 건너뛰어 그다음 효율 단계로 예산을 채워요 — "
                     "건너뛴 단계 중 효율이 가장 높은 것과 그 단계에 더 필요한 금액은 따로 알려 드려요. "
                     f"주문서는 주문의 흔적 1개 {trace_price or 0:g}메소로 쳤어요(시세 출처 없음) — 주흔작의 순백은 실패 칸을 복구해 전부 성공할 때까지의 평균, "
                     "놀긍 60% 떡작은 실패 칸을 순백으로 복구하고 성공 분포는 100% 놀긍과 같다고 봤어요. "
                     "같은 부위의 앞 단계를 더 높은 등급·목표로 바꾸는 줄(replaces)은 더 드는 만큼만 비용이에요. "
                     "비용은 평균 기대값이라 실제로는 더 들거나 덜 들 수 있어요. 추옵은 목표 이상에서 멈췄을 때의 평균 상승(근사)이에요. "
                     "큐브 단계의 비용은 내 템에 큐브를 직접 돌릴 때의 평균이에요 — 경매장에 그 옵션 매물이 이보다 싸면 사는 쪽이 이득이에요. "
                     "스타포스 이벤트는 위에서 켠 것만 강화 비용에 들어가요. 스타포스 스페어 값은 들어 있지 않아요. "
                     "경매장 구매는 최근 30일 판매 완료 시세 매물을 그 값에 산다고 본 것이라, 같은 값의 매물이 다시 나온다는 보장은 없어요"
                     "(같은 템·같은 성 중앙값의 10% 미만으로 팔린 기록은 뺐어요). "
                     + CRAFT_NOTE.strip())}


def scroll_rows(snap: CharacterSnapshot, setting: Setting, defense: float) -> list[dict]:
    """주문서 작(2026-12-05): 남은 업그레이드 칸에 주문의 흔적을 바르면 — engine/market/scroll_paths.
    계획 순서에는 주흔 1개 PLAN_TRACE_PRICE로 들어간다(2026-12-06) — 이 목록은 칸마다 한 번씩 바른 기대값과 '주흔 1,000개당 얼마 이하면 효율'."""
    from engine.market.recommend import _Planner
    from engine.market.scroll_paths import scroll_paths
    b = boss(defense)
    keep = ("slot", "name", "level", "category", "left", "done", "pct", "stat", "per_success", "expected", "probability_all",
            "traces", "delta_pct", "delta_all", "best_if_all")
    return [{k: r[k] for k in keep} for r in scroll_paths(_Planner(snap, setting, b, CATALOG, None), job_profile(snap.character_class))]


def chaos_rows(snap: CharacterSnapshot, setting: Setting, defense: float) -> list[dict]:
    """놀긍 리턴작(2026-12-05): 남은 칸, 다 바른 템은 아크 이노센트 후 다시 — engine/market/scroll_paths.chaos_paths.
    비용은 공식 메소 값(놀긍 100% 3억 + 리턴 4억, 목표가 나올 때까지). 아크 이노센트 주흔 24,000개는 시세를 몰라 따로 적는다."""
    from engine.market.recommend import _Planner
    from engine.market.scroll_paths import chaos_paths
    rows = chaos_paths(_Planner(snap, setting, boss(defense), CATALOG, None), job_profile(snap.character_class))
    return [{**r, "cost_text": meso_text(r["cost"]), "six": (r["six"] | {"cost_text": meso_text(r["six"]["cost"])}) if r["six"] else None}
            for r in rows]


def _total_key(total: dict | None) -> tuple:
    """총 옵션 비교용: 값이 있는 칸만, 정렬해서."""
    return tuple(sorted((k, v) for k, v in (total or {}).items() if v))


def _cooldown(snap: CharacterSnapshot, cooldown_main_pct: float | None, setting=None, b=None) -> tuple[dict, str]:
    """쿨감을 어떻게 반영했는지(출처 포함)와 안내 문구. 최종뎀 단위 출처는 이 캐릭터 기준 주스탯%도 같이 적는다."""
    from engine.market.recommend import _Planner, cooldown_valuer
    _, src = cooldown_valuer(snap.character_class, cooldown_main_pct)
    if src["kind"] == "table_fd" and setting is not None:
        src = _Planner(snap, setting, b, CATALOG, cooldown_main_pct).cooldown_source
    if src["kind"] == "manual":
        return src, f"쿨감 1초를 주스탯 {cooldown_main_pct:g}%로 환산했어요(직접 입력)."
    if src["kind"] == "table":
        steps = "·".join(f"{s}초 {v:g}%" for s, v in sorted(src["cumulative"].items()))
        return src, (f"{src['job']} 쿨감: {steps}({src['unit']}, 출처 {src['source']} · {src['date']}). "
                     "표에 없는 초수는 반영하지 않아요(계단식이라 짐작하지 않아요).")
    if src["kind"] == "table_fd":
        conv = src.get("converted", {})
        if "per_sec" in src:
            fd = {s: s * src["per_sec"] for s in conv}
            head = f"1초당 최종뎀 {src['per_sec']:g}%(원문 범위의 낮은 값)"
        else:
            fd = src["cumulative"]
            head = "·".join(f"{s}초 최종뎀 {v:g}%" for s, v in sorted(fd.items()))
        steps = "·".join(f"{s}초 주스탯 {conv[s]:g}%" for s in sorted(conv))
        old = " 오래된 자료(밸런스 패치 전)라 지금과 다를 수 있어요." if src.get("stale") else ""
        return src, (f"{src['job']} 쿨감: {head}(출처 {src['source']} · {src['date']}) → 이 캐릭터 스펙으로 바꾸면 {steps}. "
                     f"원문은 최종뎀 단위이고, 주스탯 환산은 실딜이 같은 만큼 오르는 값으로 엔진이 계산했어요.{old}")
    if src["kind"] == "reference":
        return src, (f"{src['job']} 쿨감은 {src['unit']} 단위 자료만 있어 실딜에 넣지 않았어요({src['source']}). "
                     "쿨감 1초 = 주스탯 몇 %인지 직접 입력하면 넣어요.")
    return src, "이 직업은 출처 있는 쿨감 수치를 못 찾아 실딜에 넣지 않았어요 — 쿨감 1초 = 주스탯 몇 %인지 직접 입력하면 넣어요."


@with_basis
def recommend(snap: CharacterSnapshot, defense: float, top: int = 5, cooldown_main_pct: float | None = None) -> dict:
    """게임 경매장 검색 조건 카드(잠재·에디). 평가는 언제나 보스 실딜 최적 세팅 기준(사냥 세팅이어도).
    제네시스·데스티니 무기처럼 경매장에서 살 수 없는 템은 빠진다(로드맵에서 큐브 경로로 본다)."""
    from engine.market.recommend import combined_searches
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    cards = []
    # 부위당 카드 하나: 윗잠·에디를 한 번에 검색(2026-10-11). 위쪽 키(kind·grade·target_potentials)는 첫 종류 — 예전 화면 호환
    for c in combined_searches(snap, chosen, b, CATALOG, top=top, cooldown_main_pct=cooldown_main_pct):
        category = c["slot"].rstrip("0123456789") or c["slot"]
        first = c["parts"][0]
        cond = " · ".join(f"{p['kind']} {p['grade']} {' / '.join(p['target'])}" for p in c["parts"])
        cards.append({"slot": c["slot"], "category": category, "kind": "+".join(p["kind"] for p in c["parts"]),
                      "grade": first["grade"], "lines_good": first["lines_good"], "target_potentials": first["target"],
                      "parts": c["parts"], "min_starforce": c["min_starforce"], "delta_pct": c["delta_pct"],
                      "probability": first["probability"], "kept": [k for p in c["parts"] for k in p["kept"]],
                      "search": f"{category} · {cond} · {c['min_starforce']}성 이상",
                      "current": {"name": c["current_name"], "starforce": c["min_starforce"],
                                  "potentials": next((p["current"] for p in c["parts"] if p["kind"] == "잠재"), []),
                                  "additional": next((p["current"] for p in c["parts"] if p["kind"] == "에디"), [])}})
    cd, cd_note = _cooldown(snap, cooldown_main_pct, chosen, b)
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b),
            "recommendations": cards,
            "cooldown_main_pct": cooldown_main_pct, "cooldown": cd,
            "note": ("부위마다 잠재·에디를 한 번에 검색하는 카드예요. 각각 지금보다 한 단계 위(실딜이 0.1% 이상 처음 오르는 등급·줄 수)를 골랐고, "
                     "카드 실딜은 둘을 함께 바꾼 값이에요(종류별 실딜은 카드 안에). "
                     "줄 수치는 공식 큐브 확률표의 흔한 줄(확률 2% 이상, 이탈 제외)이고, 그 줄만 바꾼 같은 템 기준이에요. "
                     "쿨감 줄은 유지해요 — " + cd_note)}


@with_basis
def paths(snap: CharacterSnapshot, defense: float, observed: list[dict] | None = None,
          cooldown_main_pct: float | None = None, top: int = 30, events=None) -> dict:
    """업그레이드 경로 비교: 구매·직작·지금 템 큐브·스타포스·추옵·HEXA·심볼을 억당 실딜로(세트 효과 반영)."""
    from engine.market.paths import balanced, upgrade_paths
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    from engine.market.events import Events
    events = events or Events()
    r = upgrade_paths(snap, chosen, b, CATALOG, observed, cooldown_main_pct, events)
    fmt = lambda ps: [{**p, "cost_text": meso_text(p["cost"])} for p in ps]  # noqa: E731
    # 딜 지분 자료가 없는 직업은 HEXA 코어 경로가 조용히 빠졌다(2026-10-17 점검) — 빠졌다고 알린다
    from engine.market.hexa_core_paths import job_shares
    hexa_note = ("HEXA 코어 = 이 직업은 딜 지분 자료가 없어(연무장 기록·직업 기준값 모두 없음) 계산하지 않았어요. "
                 if snap.hexa_cores and not snap.own_shares and not (job_shares(snap.character_class) or {}).get("shares") else "")
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b),
            "events": {**asdict(events), "label": events.label()},
            "all": fmt(balanced(r["all"], max(1, top // 4))),
            "best_by_slot": fmt(r["best_by_slot"]), "observed_count": len(observed or []),
            "note": (hexa_note + "구매 = 관측 매물을 그대로 끼운 실딜(세트 개수를 다시 세서 세트 효과 변화 포함), 다른 월드 매물은 +10%. "
                     "직작 = 관측 매물 가격 + 그 매물 등급에서 단계까지 메소 재설정 평균. 큐브 = 지금 템에 메소 재설정 평균. "
                     "스타포스 = 지금 템을 목표 성까지 메소 기대값(강화 + 흔적 복구 메소, 고른 이벤트 반영). 파괴되면 같은 장비가 복구에 필요해요"
                     "(18성 이하 1개·19~20성 2개·21성 3개·22성 이상 4개) — 평균 스페어 개수를 같이 적고, 스페어 값을 넣으면 비용에 더해요. "
                     "추옵 = 지금 템 추옵을 메소 재설정(공식 1회 300만 메소, 검은 환생의 불꽃과 같은 확률) 또는 가격을 넣은 "
                     "환생의 불꽃으로 목표 이상이 나올 때까지 — 비용 = 1개 값 × 평균 횟수, 실딜 = 목표 이상에서 멈췄을 때 평균 − 지금. "
                     "추옵 점수는 줄마다 실딜 기울기를 더한 근사이고, 보스 장비로 확인되는 템(보스 장신구·여명·칠흑·광휘·루타비스·"
                     "앱솔랩스·아케인셰이드·마이스터·제네시스 무기)만 계산해요. "
                     "심볼 = 아케인·어센틱 심볼을 다음 레벨부터 최대 레벨까지 — 비용은 강화 메소(나무위키 성장표), 심볼은 거래 불가라 "
                     "비용에 넣지 않고 필요 개수·지금 성장치로 남은 개수·일일 퀘스트 기준 날짜를 따로 줘요. 보스 목록에서 요구 포스가 있는 보스를 고르면 "
                     "심볼로 오르는 포스(force_gain)만큼 포스 보정(나무위키 격차별 피해 비율)이 바뀐 몫도 실딜에 넣어요. "
                     "11레벨 지역 보스 데미지 +20%는 최종뎀인지 데미지%인지 출처가 없어 실딜에 넣지 않았어요(문구만 보여 줘요). "
                     "그랜드 어센틱심볼은 주스탯이 없어 어센틱 보스를 골랐을 때만 포스 몫으로 나와요. "
                     "체결가는 판매 완료된 값(시세), 호가는 판매 중인 값. 비용은 평균 기대값이고 지금 템 판매 대금은 빼지 않았어요.")}


@with_basis
def swaps(snap: CharacterSnapshot, defense: float, cooldown_main_pct: float | None = None, per_slot: int = 3,
          starforce: int | None = 18) -> dict:
    # starforce None = 바꿀 템을 지금 그 자리 템과 같은 성으로(그 템 최대 성 이하) — 업그레이드 계획의 '템을 바꾸면'이 쓴다(2026-11-30)
    """다른 템으로 갈아타기(2026-11-13): 부위마다 다른 템(다른 세트)을 끼면 실딜이 어떻게 되는지와 손익분기."""
    from engine.market.swaps import swap_candidates
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    rows = swap_candidates(snap, chosen, b, CATALOG, cooldown_main_pct, per_slot=per_slot, starforce=starforce)
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b), "swaps": rows,
            "starforce": starforce,
            "note": ("다른 템으로 갈아탔을 때의 보스 실딜(지금 = 0%). 세트 개수를 템 이름으로 다시 세서 세트 효과 변화가 들어가요. "
                     "그 템의 기본 옵션·주문서 칸 수·추옵은 넥슨 API 실측(그 템을 낀 캐릭터들의 장비)이고, 스타포스는 성별 표예요. "
                     "'그대로 옮기면' = 바꿀 템은 고른 스타포스(그 템 최대 성 이하), 잠재·에디·추옵 수치·주문서(칸 수 비율)는 지금 템 그대로 옮겼을 때. "
                     "'추옵' = 추옵만 그 템 착용자들의 실제 추옵으로 바꿔 본 분포(지금보다 나은 비율과 함께). "
                     "'잠재' = 그 템에 그 잠재 단계(이상)를 띄우면 처음으로 지금보다 나아지는 단계. "
                     "'보통 매물이면' = 보통 매물 기준: 추옵은 착용자 실측 표본 중 실딜이 가운데인 표본, 에디는 없음 — 그때의 잠재 손익분기. "
                     "레벨이 높은 템은 잠재·추옵 줄 수치가 더 높게 나올 수 있어 '그대로 옮기면'은 보수적이에요. 익셉셔널은 옮기지 않아요. "
                     "경매장에서 살 수 있는지는 확인된 구매 불가 템만 뺐어요.")}


@with_basis
def union_raiders(snap: CharacterSnapshot, defense: float, cooldown_main_pct: float | None = None) -> dict:
    """다음에 키울 유니온 공격대원(2026-12-01 사용자: 유니온 추천도 넣어 봐) — engine/market/union_paths.py."""
    from engine.market.recommend import _Planner
    from engine.market.link_paths import link_paths
    from engine.market.union_paths import RANKS, placed, union_paths
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    pl = _Planner(snap, chosen, b, CATALOG, cooldown_main_pct)
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "rows": union_paths(pl), "links": link_paths(pl),
            "raiders": len(snap.union_raiders), "known": len(placed(snap.union_raiders)), "ranks": RANKS,
            "note": ("배치된 공격대원은 넥슨 API의 공격대원 효과 문구(한 명당 한 줄)로만 알아요 — 어느 캐릭터인지는 API가 주지 않아, "
                     "효과가 같은 직업이 여럿이면(STR 직업 등) '그 효과 직업 하나'로 적어요. 등급 레벨: B 60 · A 100 · S 140 · SS 200 · SSS 250, "
                     "효과 수치는 나무위키 '메이플 유니온/공격대원'(2026-12-01 확인). 새로 배치하려면 공격대 칸이 남아 있어야 해요"
                     "(칸 수는 유니온 등급에 따라 다르고 API로 알 수 없어요). 같은 직업 효과는 겹치지 않아요. "
                     "실딜은 늘어나는 효과만 보스 지수에 더해 다시 잰 값이에요. 와일드헌터(20% 확률 데미지)·메르세데스(쿨감) 같은 효과는 "
                     "넣지 않았어요. 레벨업에 드는 시간·메소는 계산하지 않아요. "
                     "링크 스킬 = 지금 낀 링크의 다음 레벨 효과(넥슨 API가 주는 공식 문구)로 올렸을 때 — 스탯창에 늘 붙는 효과만 넣고, "
                     "'전투 상태 돌입 시'·'중첩 당' 같은 조건부 효과는 지금 계산과 같이 빼요. 아직 끼지 않은 링크로 바꾸기는 아직 없어요.")}


@with_basis
def armor_sets(snap: CharacterSnapshot, defense: float, cooldown_main_pct: float | None = None, starforce: int = 18,
               top: int = 30) -> dict:
    """방어구 세트 조합(2026-11-16 사용자: 카루타·앱솔·아케인·에테르넬을 어떤 조합으로 맞출지 — 3카5앱처럼)."""
    from engine.market.armor_sets import armor_combos, classic_rows
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    rows = armor_combos(snap, chosen, b, CATALOG, starforce=starforce, cooldown_main_pct=cooldown_main_pct)
    now = next((r for r in rows if all(p["kept"] for p in r["pieces"].values())), None)
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "starforce": starforce, "total": len(rows),
            "current": now, "combos": rows[:top], "classics": classic_rows(rows),
            "note": ("방어구 7칸(모자·상의·하의·신발·장갑·망토·어깨)을 지금 템 또는 카루타·앱솔랩스·아케인셰이드·에테르넬 템으로 맞췄을 때의 "
                     "보스 실딜(지금 = 0%). 세트 효과는 무기(제네시스 무기의 행운 효과 포함)까지 넣어 세요. 바꾼 칸은 고른 스타포스(그 템 최대 성 이하), "
                     "잠재·에디·추옵·주문서는 지금 그 칸 템 것을 옮긴다고 가정해요. 템 기본 옵션은 넥슨 API 실측. "
                     "세트 구성(세트별 개수)이 같은 조합끼리는 템 자체 스탯이 가장 좋은 배치 하나만 보여 줘요. 한벌옷(앱솔·아케인 상의)은 아직 없어요.")}


ADDITIONAL_LABELS = {"epic2": "에픽 2줄", "unique2": "유니크 2줄", "legend2": "레전드리 2줄"}
def _observed_for(name: str, star: int, rows: list[dict]) -> dict | None:
    """살 템의 참고 시세(2026-11-27): 화면 공유로 읽은 경매장 관측(최근 30일, 공개 판독 제외) 중 같은 이름·그 성 이상·
    팔리지 않은·같은 월드 매물. 관측 매물에는 잠재가 붙어 있어 '잠재 없는 매물 기준' 계획보다 비쌀 수 있다 — 숫자는 관측 값 그대로."""
    hits = sorted((r for r in rows if r.get("name") == name and int(r.get("starforce") or 0) >= star
                   and not r.get("sold") and not r.get("other_world") and r.get("price")), key=lambda r: r["price"])
    if not hits:
        return None
    import datetime as _dt
    kst = _dt.timezone(_dt.timedelta(hours=9))
    latest = max(r["seen_at"] for r in hits)
    mid = hits[(len(hits) - 1) // 2]["price"]
    return {"count": len(hits), "min": hits[0]["price"], "min_text": meso_text(hits[0]["price"]),
            "min_star": int(hits[0].get("starforce") or 0), "median": mid, "median_text": meso_text(mid),
            "latest_day": _dt.datetime.fromtimestamp(latest, kst).date().isoformat()}


from engine.market.consult import POTENTIAL_NAMES  # noqa: E402 — 잠재 목표 이름(구간마다 다른 목표 — 2026-12-01)


@with_basis
def consult(snap: CharacterSnapshot, defense: float, cooldown_main_pct: float | None = None, events=None,
            observed: list[dict] | None = None) -> dict:
    """목표 세팅 컨설팅(2026-11-26 사용자): 메소를 모아 오래 쓸 템들로 한 번에 갈아탈 때의 세팅을 통째로 계산한다.
    성(17·18·21·22)마다 방어구·장신구 세팅 하나와, 살 템 목록·지금 템 강화 비용(평균)·세트 효과 변화를 준다. 템 시세는 없다."""
    from engine.market.consult import consult as consult_builds
    from engine.market.swaps import BASES
    b = boss(defense)
    setting = rank_settings(snap, b, CATALOG)[0][0]
    from engine.market.events import Events
    events = events or Events()
    from engine.market.consult import stars_for
    builds = consult_builds(snap, setting, b, CATALOG, stars=stars_for(snap, setting), cooldown_main_pct=cooldown_main_pct, sf=events.starforce())
    for o in builds:
        o["raise_cost_text"] = meso_text(o["raise_cost"]) if o["raise_cost"] else None
        for r in o["raise"]:
            r["cost_text"] = meso_text(r["cost"])
        o.pop("_order", None)
        for x in o["buy"]:
            x["observed"] = _observed_for(x["name"], x["starforce"], observed or [])
            x["set"] = (BASES.get(x["name"]) or {}).get("set")
            x["level"] = (BASES.get(x["name"]) or {}).get("level")
            # 잠재·에디를 지금 그 자리 템 수준으로 큐브로 처음부터 맞추는 평균 비용(상한에 가깝다). None = 계산 못 함, 0 = 맞출 줄 없음
            m = x.pop("match")
            if x.get("goal") and x["goal"]["cost"]:
                x["goal"]["cost_text"] = meso_text(x["goal"]["cost"])
            x["match_cost"] = None if any(v is None for v in m.values()) else sum(m.values())
            x["match_parts"] = {k: (None if v is None else {"cost": v, "text": meso_text(v) if v else "0"}) for k, v in m.items()}
            x["match_text"] = meso_text(x["match_cost"]) if x["match_cost"] else ("0" if x["match_cost"] == 0 else None)
        o["match_cost"] = sum(x["match_cost"] or 0 for x in o["buy"])
        o["match_cost_text"] = meso_text(o["match_cost"]) if o["match_cost"] else None
        o["match_unknown"] = sum(1 for x in o["buy"] if x["match_cost"] is None)
        # 잠재 목표(레전드리 2줄·3줄)를 골랐을 때: 그대로 쓰는 템의 잠재를 지금 등급에서 목표까지 올리는 큐브 평균
        for c in o["cube"]:
            c["cost_text"] = meso_text(c["cost"]) if c["cost"] else None
        o["cube_cost"] = sum(c["cost"] or 0 for c in o["cube"])
        o["cube_cost_text"] = meso_text(o["cube_cost"]) if o["cube_cost"] else None
        o["cube_unknown"] = sum(1 for c in o["cube"] if c["cost"] is None)
        o["potential_label"] = POTENTIAL_NAMES[o["potential"]]
        # 에디 목표(에픽·유니크·레전드리 2줄): 이 세팅에 에디 줄까지 얹은 실딜과 칸별 목표·큐브 평균
        for a in o["additional_options"]:
            a["label"] = ADDITIONAL_LABELS[a["key"]]
            for x in a["slots"]:
                x["cost_text"] = meso_text(x["cost"]) if x["cost"] else None
            a["cost"] = sum(x["cost"] or 0 for x in a["slots"])
            a["cost_text"] = meso_text(a["cost"]) if a["cost"] else None
            a["unknown"] = sum(1 for x in a["slots"] if x["cost"] is None)
        for c in o["set_change"]:
            tiers = {int(n): text for n, text in (CATALOG.tiers.get(c["set"]) or {}).items()}
            c["lost"] = [" ".join(str(tiers[n]).split()) for n in sorted(tiers) if c["after"] < n <= c["before"]]
            c["gained"] = [" ".join(str(tiers[n]).split()) for n in sorted(tiers) if c["before"] < n <= c["after"]]
    # 처음 열어 줄 탭(2026-12-01): 22성이 목록에 있으면 22성(2026-11-26 사용자: 기본은 22성), 낮은 구간(10·12·15·17)은 12성,
    # 22성이 없는 그 밖의 목록은 둘째 칸
    shown = sorted({o["starforce"] for o in builds})
    default_star = 22 if 22 in shown else 12 if 12 in shown else shown[min(1, len(shown) - 1)]
    return {"evaluation_setting": asdict(setting), "boss": asdict(b), "builds": builds, "events_label": events.label(), "default_star": default_star,
            "note": ("세팅 전체를 한 번에 낀 보스 실딜이에요(지금 보스 세팅 = 0%) — 세트 효과가 같이 바뀌는 것까지 들어 있어요. "
                     "바꿀 템의 기본 옵션은 그 템을 낀 캐릭터들의 넥슨 API 실측이고, 스타포스는 고른 성(그 템 최대 성 이하), "
                     "잠재·에디·추옵·주문서는 지금 그 자리 템과 같은 수준으로 맞춘다고 봤어요. "
                     "잠재 목표를 '레전드리 2줄·3줄'로 고르면 방어구·장신구 칸의 윗잠재를 그 등급의 흔한 좋은 줄(공식 확률표에서 2% 이상인 줄 중 "
                     "실딜이 가장 오르는 조합)로 바꿔 세팅 전체를 다시 계산해요 — 지금 잠재가 이미 그 이상인 칸과 잠재가 없는 칸은 그대로 두고, "
                     "모자의 쿨타임 감소 줄은 남겨요. 큐브 비용은 평균이에요(살 템은 레어에서, 그대로 쓰는 템은 지금 등급에서 시작). "
                     "칸마다 적힌 '+x% · 100억당'은 그 칸의 잠재만 목표로 바꿨을 때의 몫이에요 — 체크를 풀어 그 칸을 빼면 합계는 정확히, "
                     "실딜은 칸별 몫을 빼는 방법으로(그래서 '약') 다시 보여 줘요. "
                     "에디 목표(에픽·유니크·레전드리 2줄)도 같은 방법이에요 — 에디가 없는 칸과 이미 그 이상인 칸은 그대로 두고, "
                     "3줄은 칸 하나에 평균 수천억이라 목표로 두지 않았어요. 에디 목표의 줄은 '잠재 지금 그대로' 세팅에서 골라요. "
                     "추옵은 어느 목표에서나 지금 그대로예요(환생의 불꽃 가격은 넥슨이 주지 않아 비용을 낼 수 없어요). "
                     "'잠재까지 맞추면'은 살 템에 지금 수준의 잠재·에디를 큐브로 처음부터(레어에서) 맞추는 평균 비용을 더한 값이에요 — "
                     "잠재가 붙은 매물을 사면 그보다 덜 드니 위쪽 한계로 보세요. 추옵·주문서를 맞추는 비용은 들어 있지 않아요. "
                     "지금 템을 그대로 쓰는 자리는 고른 성까지 강화한다고 봤고, 그 비용은 고른 스타포스 이벤트(없으면 이벤트 없음)의 평균이에요(파괴 시 스페어 값 제외). "
                     "살 템의 시세는 넥슨이 주지 않아서 직접 넣어야 합계가 나와요. 무기·보조무기·엠블렘·특수 반지는 바꾸지 않아요 — "
                     "다만 잠재·에디 목표를 고르면 무기·보조무기·엠블렘의 잠재·에디도 같은 방법으로 올려요('둘 다'에만 들어가요).")}


@with_basis
def consult_mix(snap: CharacterSnapshot, defense: float, star: int, budget: float, cooldown_main_pct: float | None = None) -> dict:
    """섞은 목표(2026-11-26): 큐브에 쓸 budget 메소 안에서 칸마다 잠재·에디 목표를 따로 고른 조합과, 그 줄들을 실제로 낀 보스 실딜."""
    from engine.market.consult_mix import mix
    b = boss(defense)
    setting = rank_settings(snap, b, CATALOG)[0][0]
    r = mix(snap, setting, b, CATALOG, star, budget, cooldown_main_pct, fragment_price=0.0)
    for x in r["picks"]:
        x["cost_text"] = meso_text(x["cost"])
    r["cost_text"] = meso_text(r["cost"]) if r["cost"] else None
    return {**r, "evaluation_setting": asdict(setting), "boss": asdict(b),
            "note": ("칸마다 잠재·에디 목표(그대로·레전드리 2줄·3줄 / 그대로·에픽·유니크·레전드리 2줄)를 따로 골라, 칸별 몫을 더한 값이 "
                     "예산 안에서 가장 큰 조합을 골랐어요(1억 단위). 보스 실딜은 고른 줄들을 실제로 낀 세팅으로 다시 잰 값이에요. "
                     "큐브 비용은 평균이에요. 살 템은 잠재·에디 없는 매물을 사서 레어부터 큐브를 돌린다고 봤고, '지금 템 수준'(지금 그 자리 템의 "
                     "잠재·에디)으로 맞추는 것도 선택지에 넣었어요. 남는 메소로 심볼 레벨업도 같이 골라요(지금 모은 심볼로 할 수 있는 레벨까지만 — 강화 메소). "
                     "살 템의 추옵도 공짜로 보지 않아요 — 보스 장비로 확인되는 살 템은 추옵 없는 매물이 기준이고, 메소 재설정(1회 300만 메소)으로 "
                     "지금 템 수준 이상을 맞추는 평균 비용을 선택지로 넣었어요. 확인되지 않는 살 템과 쓰던 템의 추옵은 지금 그대로예요.")}


@with_basis
def consult_best(snap: CharacterSnapshot, defense: float, total: float, prices: float = 0.0,
                 cooldown_main_pct: float | None = None, events=None, builds_for=None, fragment_price: float = 7e6,
                 erda: int | None = None) -> dict:
    """가진 메소 전체(강화 + 큐브)로 성까지 같이 고른 추천 조합: 성마다 강화 평균과 넣은 살 템 시세를 빼고 남는 메소로 추천 조합을 잰다."""
    from engine.market.consult_mix import best_star
    b = boss(defense)
    setting = rank_settings(snap, b, CATALOG)[0][0]
    from engine.market.events import Events
    events = events or Events()
    from engine.market.consult import stars_for
    r = best_star(snap, setting, b, CATALOG, total, prices, stars=stars_for(snap, setting), cooldown_main_pct=cooldown_main_pct, sf=events.starforce(),
                  builds_for=(lambda star: builds_for(star, setting, b)) if builds_for else None, fragment_price=fragment_price, erda=erda)
    for x in r["stars"]:
        x["raise_cost_text"] = meso_text(x["raise_cost"]) if x["raise_cost"] else "0"
        x["cube_budget_text"] = meso_text(x["cube_budget"]) if x["cube_budget"] else "0"
        x["short_text"] = meso_text(x["short"]) if x["short"] else None
        x["cost_text"] = meso_text(x["cost"]) if x["cost"] else ("0" if x["cost"] == 0 else None)
    for m in {id(x): x for x in (r["mix"], r.get("stay")) if x}.values():      # 고른 조합과 '지금 템 그대로' 조합(같은 것이면 한 번만)
        for x in m["picks"]:
            x["cost_text"] = meso_text(x["cost"])
        m["cost_text"] = meso_text(m["cost"]) if m["cost"] else None
        m["main_stat"] = main_stat_of(snap, setting, m["delta_pct"])            # 주스탯으로 치면(2026-12-01)
    from engine.market.hexa_core_paths import job_shares
    hexa = ("off" if not fragment_price else "no_cores" if not snap.hexa_cores else
            "no_shares" if not snap.own_shares and not (job_shares(snap.character_class) or {}).get("shares") else "ok")
    return {**r, "evaluation_setting": asdict(setting), "boss": asdict(b), "events_label": events.label(),
            "fragment_price": fragment_price, "hexa": hexa, "erda_have": erda,
            # 아직 열지 않은(0레벨) HEXA 코어(2026-12-01 직업별 대조: 블래스터·제논 등에서 주력 코어가 추천에 통째로 없었다 — 0레벨 코어는
            # 넥슨이 효과 문장을 주지 않아 '여는 값'을 잴 수 없다). 못 넣은 것을 숨기지 않고 이름을 준다
            "hexa_unopened": [c["name"] for c in (snap.hexa_cores or []) if not c.get("level")],
            "note": ("가진 메소에서 성마다 강화 평균(고른 스타포스 이벤트 반영)과 넣은 살 템 시세를 먼저 빼고, 남는 메소로 칸마다 잠재·에디 목표를 고른 "
                     "추천 조합을 성마다 정확히 재서 가장 많이 오르는 성을 골랐어요. 살 템 시세는 성마다 따로 받지 않아 넣은 값을 모든 성에서 똑같이 뺐어요. "
                     "HEXA 코어는 코어마다 몇 레벨까지 올릴지 골라요 — 스킬 딜 지분(내 연무장 기록, 없으면 직업 기준값) × 스킬 배율 증가, "
                     "비용은 그 사이 레벨의 조각 합 × 넣은 조각 값이에요. 레벨별 값은 강화 코어는 레벨표(1레벨 11% → 30레벨 60%), 그 밖은 지금·다음 레벨 값으로 잰 "
                     "레벨당 일정한 증가량이에요. 직업 기준값은 상위 랭커 기록이라 랭커 코어를 30레벨로 보고 내 코어 레벨에 맞춰 낮춰 잡았어요. "
                     "솔 에르다는 거래가 안 돼 개수만 적어요. "
                     "HEXA 스탯은 코어마다 '강화 계속'이나 '초기화해서 메인 몇 레벨 이상' 중 하나를 골라요 — 확률이라 조각 개수·실딜 모두 평균이고, "
                     "비용은 조각 평균 × 넣은 조각 값 + 초기화 메소예요. "
                     "HEXA 스탯 종류 바꾸기는 레벨을 그대로 두고 메인·부가 스탯의 종류만 바꾸는 것(코어당 1억 메소)이에요 — 방무는 스킬마다 붙은 "
                     "방무(스킬 자체·하이퍼 패시브)를 넣어 쟀어요.")}


@with_basis
def roadmap(snap: CharacterSnapshot, defense: float, cooldown_main_pct: float | None = None,
            observed: list[dict] | None = None, miracle: bool = False) -> dict:
    """전체 부위 로드맵: 부위마다 잠재·에디 등급별 단계와 각 단계의 보스 실딜 상승."""
    from engine.market.recommend import roadmap as build
    from engine.market.recommend import value_ranking
    b = boss(defense)
    chosen = rank_settings(snap, b, CATALOG)[0][0]
    rm = build(snap, chosen, b, CATALOG, cooldown_main_pct, observed, miracle=miracle)
    rows = [{"slot": slot, **row} for slot, row in rm.items()]
    value = [{**v, "cube_cost_text": meso_text(v["cube_cost"])} for v in value_ranking(rm)]
    cd, cd_note = _cooldown(snap, cooldown_main_pct, chosen, b)
    return {"evaluation_setting": asdict(chosen), "boss": asdict(b), "force": force_of(snap, chosen, b),
            "cooldown_main_pct": cooldown_main_pct, "cooldown": cd, "slots": rows, "value_ranking": value,
            "value_note": ("가격 대비 순위: 메소 재설정(윗잠=블랙 큐브, 에디=화이트 에디셔널 큐브)으로 그 단계까지 가는 평균 비용 "
                           "(등급 상승·천장 포함)과 억당 실딜 상승률. 도달 확률은 줄별 기여를 더해 비교한 근사예요. "
                           "경매장에서 그 단계 템을 이보다 싸게 사면 그쪽이 이득이에요 — 화면 매물 평가로 비교하세요."),
            "market_note": (f"관측 시세: 지금까지 화면 분석으로 읽은 매물 {len(observed or [])}건 중 같은 부위·스타포스 이상·"
                            "그 단계 줄을 모두 갖춘 매물의 가격(최근 30일). 다른 옵션(스타포스·추옵·다른 쪽 잠재)은 "
                            "다를 수 있어 참고용이에요."),
            "note": ("각 단계 = 그 등급에서 흔한 줄(확률 2% 이상, 이탈 제외)로 2줄·3줄을 맞춘 경우예요. probability는 큐브 한 번에 "
                     "그 조합이 나올 확률(참고)이에요. route가 '큐브'인 부위(제네시스 무기 등)는 경매장에서 살 수 없어요. "
                     + cd_note)}


_SCOUTER_ATTACK = {"MATK": "마력", "ATK": "공격력"}


def scouter_delta(snap: CharacterSnapshot, setting, slot: str, new_item) -> dict:
    """환산 계산기(MapleScouter) 입력칸 기준 변화량: slot을 new_item으로 바꿨을 때 스탯 출처 합(장비·세트 등)의 차이.
    칸 이름 그대로(INT|기본, INT|%, 마력|기본, 보스 데미지 …). 방무는 곱연산이라 더해진·빠진 줄을 따로(ied_add/ied_remove)."""
    return scouter_delta_multi(snap, setting, {slot: new_item})


def scouter_delta_multi(snap: CharacterSnapshot, setting, changes: dict, extra: dict | None = None,
                        label: str | None = None) -> dict:
    """여러 부위를 한꺼번에 바꾼 변화량(changes: 부위 → 새 템) + 장비 밖 변화(extra: HEXA 스탯 등 {'pct','nopct'})."""
    from collections import Counter
    from engine.market.recommend import cooldown_seconds
    from engine.stats.model import StatBlock
    from engine.stats.residual import Sources, preset_items, sources_for
    job = job_profile(snap.character_class)
    before = preset_items(snap, setting.equipment)
    after = {**before, **changes}
    sa, sb = sources_for(snap, setting, CATALOG, after), sources_for(snap, setting, CATALOG, before)
    if extra:
        sa = Sources(sa.pct + extra.get("pct", StatBlock()), sa.nopct + extra.get("nopct", StatBlock()), sa.excluded)
    a, b = sa.pct, sb.pct  # % 적용 출처(장비·세트·칭호·링크·유니온) — 템 교체는 여기만 바뀐다
    flat = lambda blk, k: blk.flat.get(k, 0.0)  # noqa: E731
    pct = lambda blk, k: blk.pct.get(k, 0.0)  # noqa: E731
    r = lambda x: round(x, 4)  # noqa: E731
    fields = {}
    for m in list(job.mains) + list(job.subs):
        fields[f"{m}|기본"] = r(flat(a, m) - flat(b, m))
        fields[f"{m}|%"] = r(pct(a, m) - pct(b, m))
        fields[f"{m}|% 미적용"] = r(flat(sa.nopct, m) - flat(sb.nopct, m))  # 하이퍼·어빌·심볼(템 교체로는 0)
    atk = _SCOUTER_ATTACK[job.attack]
    fields[f"{atk}|기본"] = r(flat(a, job.attack) - flat(b, job.attack))
    fields[f"{atk}|%"] = r(pct(a, job.attack) - pct(b, job.attack))
    fields.update({"데미지": r(a.dmg - b.dmg), "보스 데미지": r(a.boss - b.boss), "최종 데미지": r(a.fd - b.fd),
                   "크리티컬 확률": r(a.cr - b.cr), "크리 데미지": r(a.cd - b.cd)})
    fields["초"] = sum(cooldown_seconds(it) - (cooldown_seconds(before[s]) if s in before else 0) for s, it in changes.items())
    ca, cb = Counter(a.ied), Counter(b.ied)
    one = len(changes) == 1 and not extra and not label
    slot, new_item = next(iter(changes.items())) if changes else (None, None)
    old = before.get(slot) if one else None
    return {"slot": slot if one else "로드맵", "from": old.name if old else (None if one else "지금 템"),
            "to": new_item.name if one else (label or f"로드맵 {len(changes)}개 부위"), "fields": fields,
            "job": snap.character_class, "level": snap.level, "name": (snap.profile or {}).get("name"),
            "ied_add": sorted((ca - cb).elements()), "ied_remove": sorted((cb - ca).elements()),
            "rows": {"main": list(job.mains), "sub": list(job.subs), "attack": atk}}
