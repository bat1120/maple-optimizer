"""목표 세팅 컨설팅(2026-11-26 사용자: 메이플 템 세팅은 한 단계씩이 아니라, 메소를 모아 오래 쓸 템들로 한 번에 갈아타는 것).

한 자리씩 바꾸는 계산(갈아타기)은 세트 효과 때문에 답이 틀어진다 — 귀고리 하나만 다른 세트로 바꾸면 지금 세트가 깨져 손해로
나오지만, 장신구 여러 개를 같이 바꾸면 새 세트 효과가 켜진다. 여기서는 세팅 전체를 한 번에 잰다.

- 방어구 7칸: 방어구 세트 조합(engine/market/armor_sets.py)의 실딜 1위
- 장신구: 칸마다 '지금 템' 또는 보스 장신구 계열 세트 템을 골라, 세트 구성이 같은 묶음마다 템 자체 몫이 가장 큰 배치를 남기고
  (방어구 조합과 같은 방법) 세트 효과까지 넣어 정확히 잰 것 중 1위
- 둘을 같이 낀 세팅을 다시 정확히 잰다(방어구·장신구가 서로의 세트 개수를 바꾸지는 않지만 실딜은 곱으로 겹친다)

가정(갈아타기와 같다 — 숫자 추정 금지): 바꿀 템의 기본 옵션·주문서 칸 수는 넥슨 API 실측 표(BASES), 스타포스는 고른 성(그 템 최대 성 이하),
잠재·에디·추옵·주문서 수치는 지금 그 자리 템 것을 옮긴다고 본다. 가격은 여기서 다루지 않는다(시세는 화면으로 읽거나 사용자가 넣는다).
"""

from engine.enhance.starforce import StarforceConditions, expected_totals
from engine.market.armor_sets import ARMOR_SLOTS, _anon, armor_combos
from engine.market.recommend import UNTRADEABLE_PREFIX, _part, _valued
from engine.market.swaps import BASES, _Swapper
from engine.stats.metrics import BossProfile
from engine.stats.sets import SetCatalog, count_sets
from engine.stats.snapshot import CharacterSnapshot, Setting

ACCESSORY_PARTS = ("반지", "펜던트", "귀고리", "얼굴장식", "눈장식", "벨트", "포켓 아이템", "뱃지")
ACCESSORY_SETS = ("칠흑의 보스 세트", "여명의 보스 세트", "보스 장신구 세트", "광휘의 보스 세트")
STARS = (17, 18, 21, 22)  # 2026-11-16·2026-11-26 사용자: 대표적인 성
STAY = 0  # "지금 템 그대로" — 템을 바꾸지도 강화하지도 않는 세팅(2026-11-29, 가진 메소 추천의 기준)
# 2026-11-29 사용자: "26~27성 둘둘일 텐데 22성이면 2.4% 세진다고? … 모든 유저에 대해 스펙업이 어떤 게 효율인지 나타내는 거잖아" —
# 목표 성을 17·18·21·22로만 두면 이미 그보다 높은 유저에게는 할 말이 없다. 대표 성 위로 23~30성을 잇고, 캐릭터의 지금 성 근처 네 개를 쓴다
STAR_LADDER = (17, 18, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30)
# 낮은 구간(2026-12-01 화면 평가 2회차): 전투력 24만의 216레벨 캐릭터에게 '22성 세팅으로 갈아타면 +831%'(살 템 12개)가 맨 위에 나왔다 —
# 그 구간 유저가 실제로 맞추는 성이 아니다. 커뮤니티 가이드(mpgg.kr '메이플 템셋팅 완벽정리', 2023-08)의 저자본 세팅이 10~12성이라,
# 지금 성이 15성에 못 미치는 캐릭터에게는 10·12·15·17성을 보여 준다
LOW_STARS = (10, 12, 15, 17)
MID_STARS = (15, 17, 18, 21)


def stars_for(snap: CharacterSnapshot, setting: Setting) -> tuple[int, ...]:
    """이 캐릭터에게 보여 줄 목표 성(네 개, 높은 유저는 22성을 더해 다섯 개): 스타포스가 붙는 템들의 가운데 성(중앙값) 바로 아래 단계부터.
    가운데가 18성이면 17·18·21·22(전과 같다), 22성이면 21·22·23·24, 26성이면 25·26·27·28. 30성을 넘지 않는다."""
    import statistics

    from engine.enhance.starforce_stats import eligible
    from engine.stats.residual import preset_items
    worn = [it.starforce for it in preset_items(snap, setting.equipment).values() if eligible(it) and it.starforce > 0]
    if not worn:
        return LOW_STARS                                    # 스타포스가 붙은 템이 하나도 없다 — 처음 맞추는 구간이다
    mid = statistics.median_low(worn)
    if mid < 15:
        return LOW_STARS
    if mid < 17:
        return MID_STARS
    at = max([i for i, s in enumerate(STAR_LADDER) if s <= mid] or [0])
    start = min(max(0, at - 1), len(STAR_LADDER) - len(STARS))
    picked = STAR_LADDER[start:start + len(STARS)]
    # 높은 성만 두면 가진 메소로 어느 목표도 못 가는 일이 생긴다(실측: 26성 유저, 3000억 — 25성 목표가 1조 4천억). 22성 밑으로 남은 템을
    # 22성까지 올리는 목표를 같이 둔다(23성 이상에서 파괴되면 22성 흔적으로 남는 그 22성)
    return picked if picked[0] <= 22 else (22, *picked)
NONE = "-"


def _short(set_name: str) -> str:
    return {"칠흑의 보스 세트": "칠흑", "여명의 보스 세트": "여명", "보스 장신구 세트": "보스 장신구", "광휘의 보스 세트": "광휘"}.get(set_name, set_name)


def match_cost(sw: _Swapper, slot: str, item) -> dict:
    """살 템(item — 지금 그 자리 템의 잠재·에디를 옮겨 놓은 것)에 그 잠재·에디를 큐브로 처음부터 맞추는 평균 비용.
    2026-11-26 사용자 결정(권장안): '잠재까지 지금 수준으로 맞추면 얼마'와 '잠재 없는 템만 사면 얼마'를 같이 보여 준다 —
    잠재가 붙은 매물을 사는 경우가 많아 이 값은 상한에 가깝다.
    방법(숫자 추정 없음): 지금 줄들 중 실딜에 쓰이는 줄의 기여 합 이상이 재설정 한 번에 나올 확률(_Planner.reach — 그 템 레벨·부위의
    공식 확률표)로, 레어에서 지금 등급까지 올리고 그 줄 수준이 나올 때까지의 평균 메소(cube_value.expected_cost).
    돌려주는 값: {'잠재': 메소|0|None, '에디': …} — 0 = 맞출 줄이 없다, None = 계산 못 함(확률표 없음·재설정 불가 템 등)."""
    import copy as _copy

    from engine.enhance.fixed import fixed_reason
    from engine.market.cube_value import expected_cost
    from engine.market.recommend import line_tables
    sub = _copy.copy(sw.pl)
    sub.raw = dict(sw.pl.raw)
    sub.raw[slot] = item
    out = {}
    for kind, lines, grade in (("잠재", item.potentials, item.potential_grade), ("에디", item.additional, item.additional_grade)):
        chosen = [t for t in (lines or []) if sub.is_useful(t)]
        if not chosen or grade is None:
            out[kind] = 0.0
            continue
        tables = line_tables(kind, grade, slot, item.level)
        if not tables or fixed_reason(item):
            out[kind] = None
            continue
        single = {o: sub.delta(slot, kind, [o]) for o in set(chosen)}
        reach = sub.reach(slot, kind, tables, [], chosen, single)
        out[kind] = expected_cost(kind, item.level, "레어", grade, reach) if reach > 0 else None
    return out


def accessory_slots(sw: _Swapper) -> list[str]:
    """바꿔 볼 장신구 칸: 지금 템이 있고, 특수 반지(스킬 반지)가 아닌 칸."""
    return [s for s, it in sw.pl.raw.items() if _part(s) in ACCESSORY_PARTS and not it.special_ring_level]


def accessory_candidates(sw: _Swapper, catalog: SetCatalog) -> dict[str, list[dict]]:
    """칸마다 후보: 지금 템 + 보스 장신구 계열 세트의 그 부위 템(레벨 이하·구매 가능). 실측 표로 못 만드는 템은 뺀다."""
    out = {}
    for slot in accessory_slots(sw):
        cur = sw.pl.raw[slot]
        kept_item, kept_star = sw.pl.items[slot], cur.starforce
        if cur.name in BASES and sw.star_for(cur, cur.name) > cur.starforce:    # 지금 템도 고른 성까지 강화한다고 본다
            up = sw.like_current(slot, cur.name)
            if up is not None:
                kept_item, kept_star = _valued(up, sw.pl.mains, sw.pl.per_sec), up.starforce
        cs = [{"name": cur.name, "set": catalog.items.get(cur.name) or NONE, "item": kept_item, "starforce": kept_star, "kept": True}]
        for name, b in BASES.items():
            if (b["part"] != _part(slot) or b.get("set") not in ACCESSORY_SETS or b["level"] > sw.snap.level
                    or name == cur.name or name.startswith(UNTRADEABLE_PREFIX)):
                continue
            it = sw.like_current(slot, name)
            if it is None:
                continue
            cs.append({"name": name, "set": b["set"], "item": _valued(it, sw.pl.mains, sw.pl.per_sec), "starforce": it.starforce,
                       "kept": False, "raw": it})
        out[slot] = cs
    return out


def accessory_builds(sw: _Swapper, catalog: SetCatalog, top: int = 5) -> list[dict]:
    """장신구 세팅을 통째로: 세트 구성 묶음마다 최선의 배치를 세트 효과까지 넣어 정확히 잰 것(실딜 순 위 top개).
    같은 이름의 템은 한 번만 낀다(반지·펜던트는 같은 템을 두 개 못 낀다)."""
    cands = accessory_candidates(sw, catalog)
    slots = list(cands)
    base, ev = sw.pl.base, sw.pl.ev
    own = {}
    for s in slots:
        for i, c in enumerate(cands[s]):
            trial = dict(sw.pl.items)
            trial[s] = _anon(c["item"])
            own[s, i] = ev.index(trial) / base - 1
    best: dict[tuple, tuple[float, tuple[int, ...], frozenset]] = {(): (0.0, (), frozenset())}
    for s in slots:
        nxt: dict[tuple, tuple[float, tuple[int, ...], frozenset]] = {}
        for sig, (score, idx, used) in best.items():
            for i, c in enumerate(cands[s]):
                if c["name"] in used:
                    continue
                k = tuple(sorted(sig + (c["set"],)))
                v = score + own[s, i]
                if k not in nxt or v > nxt[k][0]:
                    nxt[k] = (v, idx + (i,), used | {c["name"]})
        best = nxt
    before = count_sets(sw.pl.items.values(), sw.job.branches, catalog)
    rows = []
    # 세트 효과가 클 수 있는 묶음을 놓치지 않게 전부 정확히 잰다(묶음 수는 세트 종류가 적어 수백 개)
    for _, idx, _ in best.values():
        combo = [cands[s][i] for s, i in zip(slots, idx)]
        trial = dict(sw.pl.items)
        trial.update({s: c["item"] for s, c in zip(slots, combo)})
        after = count_sets(trial.values(), sw.job.branches, catalog)
        # 이름표는 그 세팅을 낀 뒤의 실제 세트 개수로(바꾸지 않는 자리 — 엠블렘 등 — 의 세트 템도 센다. 운영 확인: 고른 칸만 세니
        # '칠흑 6'인데 세트 효과 변화는 '칠흑 3→7개'라 서로 달랐다)
        n = {k: after[k] for k in ACCESSORY_SETS if after.get(k)}
        rows.append({
            "label": " · ".join(f"{_short(k)} {v}" for k, v in sorted(n.items(), key=lambda x: ACCESSORY_SETS.index(x[0]))) or "지금 그대로",
            "pieces": {s: {"name": c["name"], "set": None if c["set"] == NONE else c["set"], "starforce": c["starforce"], "kept": c["kept"]}
                       for s, c in zip(slots, combo)},
            "set_change": [{"set": k, "before": before.get(k, 0), "after": after.get(k, 0)}
                           for k in sorted(set(before) | set(after)) if before.get(k, 0) != after.get(k, 0)],
            "delta_pct": (ev.index(trial) / base - 1) * 100,
            "_items": {s: c["item"] for s, c in zip(slots, combo)},
            "_raw": {s: c["raw"] for s, c in zip(slots, combo) if not c["kept"]},
        })
    rows.sort(key=lambda r: r["delta_pct"], reverse=True)
    return rows[:top]


def consult(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog,
            stars: tuple[int, ...] = STARS, cooldown_main_pct: float | None = None,
            potentials: tuple[str, ...] | None = None, sf: StarforceConditions | None = None) -> list[dict]:
    """성(17·18·21·22) × 잠재 목표(지금 그대로·레전드리 2줄·3줄)마다 목표 세팅 하나: 방어구 1위 조합 + 장신구 1위 조합을 같이 낀
    세팅의 보스 실딜(지금 = 0%). 템 구성은 성마다 하나(잠재 목표는 그 템들에 얹는다)."""
    out = []
    from engine.market.armor_sets import _build
    if potentials is None:                                  # 캐릭터의 구간에 맞춘 잠재 목표(2026-12-01)
        potentials = potentials_for(snap, setting)
    for star in stars:
        # star 0 = '지금 템 그대로'(2026-11-29): 템을 바꾸지도 강화하지도 않는 세팅. 메소가 적을 때 살 템(잠재·에디 없는 매물)으로 갈아타면
        # 지금보다 약해진다(실측: 289레벨 레테 30억 → −7.2%를 추천했다) — 그럴 때 고를 수 있는 기준이 있어야 한다
        stay = star == STAY
        sw = _Swapper(snap, setting, boss, catalog, cooldown_main_pct, None if stay else star)
        acc = None if stay else accessory_builds(sw, catalog, top=1)
        armor = None if stay else armor_combos(snap, setting, boss, catalog, starforce=star, cooldown_main_pct=cooldown_main_pct, top=1, raise_kept=True)
        trial = dict(sw.pl.items)
        pieces, raws = {}, {}
        if stay:
            for s, it in sw.pl.raw.items():
                group = "방어구" if s in ARMOR_SLOTS else "장신구" if s in accessory_slots(sw) else None
                if group:
                    pieces[s] = {"name": it.name, "set": None, "starforce": it.starforce, "kept": True, "group": group}
        if armor:
            from engine.market.armor_sets import slot_candidates
            by = {s: {c.name: c for c in cs} for s, cs in slot_candidates(sw, raise_kept=True).items()}
            for s, p in armor[0]["pieces"].items():
                trial[s] = by[s][p["name"]].item
                pieces[s] = {**p, "group": "방어구"}
                if not p["kept"]:                           # 비어 있는 칸(2026-11-29: 모자 없이 저장된 캐릭터가 KeyError)은 잠재·추옵 없는 템으로
                    raws[s] = sw.like_current(s, p["name"]) if s in sw.pl.raw else _build(sw, s, p["name"])
        if acc:
            raws.update(acc[0]["_raw"])
            trial.update(acc[0]["_items"])
            pieces.update({s: {**p, "group": "장신구"} for s, p in acc[0]["pieces"].items()})
        before = count_sets(sw.pl.items.values(), sw.job.branches, catalog)
        after = count_sets(trial.values(), sw.job.branches, catalog)
        order = [s for s in sw.pl.raw if s in pieces] + [s for s in pieces if s not in sw.pl.raw]   # 뒤쪽 = 비어 있던 칸에 새로 끼는 템
        for s in order:                                    # 지금 템을 그대로 쓰되 성을 올리는 칸: 몇 성에서 몇 성으로, 평균 얼마
            cur, p = sw.pl.raw.get(s), pieces[s]
            p["from_star"] = cur.starforce if p["kept"] else None
            p["raise_cost"] = None
            if p["kept"] and p["starforce"] > cur.starforce:
                t = expected_totals(cur.level, cur.starforce, p["starforce"], sf or StarforceConditions(), 0.0)
                p["raise_cost"], p["raise_destroys"] = t["meso"], t["destroys"]
            if p["kept"]:                                  # 잠재 목표 계산에 쓸 원본(쿨감 환산 전) 템
                up = sw.like_current(s, cur.name) if p["starforce"] > cur.starforce and cur.name in BASES else None
                raws[s] = up if up is not None else cur
        match = {s: match_cost(sw, s, raws[s]) if raws.get(s) is not None else {"잠재": None, "에디": None}
                 for s in order if not pieces[s]["kept"]}
        set_change = [{"set": k, "before": before.get(k, 0), "after": after.get(k, 0)}
                      for k in sorted(set(before) | set(after)) if before.get(k, 0) != after.get(k, 0)]
        # 무기·보조무기·엠블렘(2026-11-26): 템은 바꾸지 않고, 잠재·에디 목표를 고르면 그 칸의 잠재·에디만 올린다(쓰던 템, 지금 등급에서).
        # 레테 실측: 보조무기 잠재 레전드리 3줄 +5.3%·106억, 엠블렘 에디 레전드리 2줄 +7.4%·253억 — 방어구·장신구 칸보다 효율이 훨씬 높다
        extra = [s for s in WEAPON_SLOTS if s in sw.pl.raw and s not in pieces]
        wpieces = {**pieces, **{s: {"name": sw.pl.raw[s].name, "kept": True, "group": "무기"} for s in extra}}
        for s in extra:
            raws[s] = sw.pl.raw[s]
        every = order + extra
        ladder: dict = {}                                  # 칸마다 레전드리 단계는 한 번만 잰다(2줄·3줄 목표가 같이 쓴다 — 운영에서 첫 응답 5초)
        # 에디 목표: 줄은 '지금 잠재 그대로' 세팅에서 한 번 고르고(잠재 목표마다 다시 고르면 9배 느리다 — 고르는 줄은 거의 같다),
        # 실딜은 잠재 목표마다 그 줄을 실제로 얹어 정확히 잰다
        addi = {k: _goals(sw, trial, raws, every, wpieces, n, ladder, kind="에디", grade=g) for k, (g, n) in ADDITIONALS.items()}
        for key in potentials:
            goal = _goals(sw, trial, raws, every, wpieces, POTENTIALS[key][1], ladder, grade=POTENTIALS[key][0]) if POTENTIALS[key] else {}
            worn = dict(trial)
            worn.update({s: g["item"] for s, g in goal.items()})
            # share_pct: 칸별 몫(gain_pct, 그 칸만 바꾼 차이)을 합이 목표 전체 상승과 같아지게 나눈 값 — 화면이 칸을 뺄 때 빼는 몫.
            # 무기류 줄(보공·방무)은 곱으로 겹쳐 칸별 몫의 합이 전체보다 최대 12% 컸다(레테 22성 3줄: 59.9 대 53.6)
            _share(goal, (sw.pl.ev.index(worn) - sw.pl.ev.index(trial)) / sw.pl.base * 100)
            part = {}                                      # 방어구만·장신구만 낀 실딜(잠재 목표 포함)
            for group in ("방어구", "장신구"):
                only = dict(sw.pl.items)
                only.update({s: worn[s] for s in order if pieces[s]["group"] == group})
                part[group] = (sw.pl.ev.index(only) / sw.pl.base - 1) * 100
            out.append({
                "starforce": star, "potential": key,
                "delta_pct": (sw.pl.ev.index(worn) / sw.pl.base - 1) * 100,
                "armor": {"label": armor[0]["label"], "delta_pct": part["방어구"] if goal else armor[0]["delta_pct"]} if armor else None,
                "accessory": {"label": acc[0]["label"], "delta_pct": part["장신구"] if goal else acc[0]["delta_pct"]} if acc else None,
                "pieces": [{"slot": s, **pieces[s]} for s in order],
                # match: 살 템의 잠재·에디를 큐브로 처음부터(레어에서) 맞추는 평균 — 잠재 목표를 고르면 잠재 쪽은 그 목표까지
                "buy": [{"slot": s, "name": pieces[s]["name"], "starforce": pieces[s]["starforce"], "group": pieces[s]["group"],
                         "target": goal[s]["target"] if s in goal else None,
                         # goal: 이 칸 잠재 목표만의 몫(실딜 %p·큐브 평균·1억 메소당) — 효율이 나쁜 칸을 가려 볼 수 있게
                         "goal": {k: goal[s][k] for k in ("gain_pct", "share_pct", "cost", "per_100m")} if s in goal else None,
                         "match": {**match[s], "잠재": goal[s]["cost"]} if s in goal else match[s]}
                        for s in order if not pieces[s]["kept"]],
                "raise": [{"slot": s, "name": pieces[s]["name"], "from_star": pieces[s]["from_star"], "starforce": pieces[s]["starforce"],
                           "cost": pieces[s]["raise_cost"], "destroys": pieces[s].get("raise_destroys"), "group": pieces[s]["group"]}
                          for s in order if pieces[s]["raise_cost"] is not None],
                "raise_cost": sum(pieces[s]["raise_cost"] or 0 for s in order),
                # cube: 그대로 쓰는 템의 잠재를 지금 등급에서 목표까지 큐브로 올리는 평균(None = 계산 못 함)
                "cube": [{"slot": s, "name": wpieces[s]["name"], "group": wpieces[s]["group"], "from_grade": raws[s].potential_grade,
                          "target": goal[s]["target"], "cost": goal[s]["cost"], "gain_pct": goal[s]["gain_pct"], "share_pct": goal[s]["share_pct"],
                          "per_100m": goal[s]["per_100m"]} for s in every if wpieces[s]["kept"] and s in goal],
                "additional_options": [_with_additional(sw, k, a, worn, goal, raws, every, wpieces) for k, a in addi.items() if a],
                "_order": order,
                "set_change": set_change,
            })
    return out


WEAPON_SLOTS = ("무기", "보조무기", "엠블렘")


def _share(goal: dict, whole: float) -> None:
    """칸별 몫을 합이 whole(목표 전체 상승 %p)이 되게 비례로 나눈 share_pct를 붙인다."""
    total = sum(g["gain_pct"] for g in goal.values())
    for g in goal.values():
        g["share_pct"] = g["gain_pct"] * whole / total if total else 0.0

# 에디 목표(2026-11-26): 등급별 좋은 줄 2개. 3줄은 두지 않는다 — 레테 실측으로 칸 하나에 평균 3,000억~1조 3,000억이라 목표가 못 된다
ADDITIONALS = {"epic2": ("에픽", 2), "unique2": ("유니크", 2), "legend2": ("레전드리", 2)}


def _with_additional(sw: _Swapper, key: str, addi: dict, worn: dict, goal: dict, raws: dict, order: list[str], pieces: dict) -> dict:
    """잠재 목표까지 낀 세팅(worn)에 에디 목표 줄을 얹은 세팅의 실딜(전체·방어구만·장신구만)과 칸별 목표."""
    from engine.market.recommend import SWAP
    top = dict(worn)
    for s, a in addi.items():
        base = goal[s]["raw"] if s in goal else raws[s]
        top[s] = _valued(SWAP["에디"](base, a["target"], sw.snap.level), sw.pl.mains, sw.pl.per_sec)
    addi = {s: dict(a) for s, a in addi.items()}           # 잠재 목표마다 몫이 다르다 — 복사해서 붙인다
    _share(addi, (sw.pl.ev.index(top) - sw.pl.ev.index(worn)) / sw.pl.base * 100)
    part = {}
    for group in ("방어구", "장신구"):
        only = dict(sw.pl.items)
        only.update({s: top[s] for s in order if pieces[s]["group"] == group})
        part[group] = (sw.pl.ev.index(only) / sw.pl.base - 1) * 100
    return {"key": key, "delta_pct": (sw.pl.ev.index(top) / sw.pl.base - 1) * 100,
            "armor_delta_pct": part["방어구"], "accessory_delta_pct": part["장신구"],
            "slots": [{"slot": s, "name": pieces[s]["name"], "group": pieces[s]["group"], "kept": pieces[s]["kept"],
                       "from_grade": raws[s].additional_grade if pieces[s]["kept"] else None,
                       **{k: addi[s][k] for k in ("target", "cost", "gain_pct", "share_pct", "per_100m")}} for s in order if s in addi]}


# 잠재 목표(2026-11-26 사용자: "저 17 18 21 22성 템들은 잠재랑 추옵은 어떻게 되는거야?" — 오래 쓸 세팅인데 잠재가 지금 수준에 머물렀다).
# None = 지금 그대로, (등급, 좋은 줄 수) = 그 등급에서 맞출 좋은 줄 수
POTENTIALS = {"same": None, "epic2": ("에픽", 2), "unique2": ("유니크", 2), "legend2": ("레전드리", 2), "legend3": ("레전드리", 3)}
POTENTIAL_NAMES = {"same": "지금 그대로", "epic2": "에픽 2줄", "unique2": "유니크 2줄", "legend2": "레전드리 2줄", "legend3": "레전드리 3줄"}
# 구간마다 보여 줄 잠재 목표(2026-12-01 화면 평가 3회차: 목표 성 10~17성 구간 캐릭터에게 '레전드리 2줄·3줄'만 있었다 —
# 그 구간 가이드(mpgg.kr '메이플 템셋팅 완벽정리')의 저자본 세팅은 에픽 잠재다). 낮은 구간은 에픽·유니크·레전드리 2줄, 그 밖은 전과 같다
LOW_POTENTIALS = ("same", "epic2", "unique2", "legend2")
HIGH_POTENTIALS = ("same", "legend2", "legend3")


def potentials_for(snap: CharacterSnapshot, setting: Setting) -> tuple[str, ...]:
    """이 캐릭터에게 보여 줄 잠재 목표: 목표 성이 낮은 구간(LOW_STARS·MID_STARS)이면 에픽·유니크부터."""
    return LOW_POTENTIALS if stars_for(snap, setting)[0] < 17 else HIGH_POTENTIALS


def _goals(sw: _Swapper, trial: dict, raws: dict, order: list[str], pieces: dict, lines: int,
           ladder: dict | None = None, kind: str = "잠재", grade: str = "레전드리") -> dict[str, dict]:
    """세팅(trial)을 낀 상태에서 칸마다 잠재를 '레전드리 좋은 줄 lines개'로 바꾼 템과 그 큐브 평균 비용.
    목표 줄은 짓지 않는다 — 그 템 레벨·부위의 공식 확률표에서 흔한(2% 이상) 줄 중 실딜이 가장 오르는 조합(_Planner.tiers).
    지금 잠재가 이미 그 이상인 칸(바꾸면 실딜이 안 오르는 칸), 잠재가 없는 칸, 재설정이 안 되는 템은 그대로 둔다(결과에 없다).
    비용: 살 템은 레어에서, 그대로 쓰는 템은 지금 등급에서 목표 등급까지 올리고 그 줄 수준이 나올 때까지(cube_value.expected_cost).
    쿨감 줄(모자)은 남기고 나머지 줄을 고른다 — 그 칸은 lines가 3이어도 좋은 줄 2개까지다."""
    import copy as _copy

    from engine.enhance.fixed import fixed_reason
    from engine.market.cube_value import expected_cost
    from engine.market.recommend import SWAP
    sub = _copy.copy(sw.pl)
    sub.raw = {**sw.pl.raw, **{s: raws[s] for s in order if raws.get(s) is not None}}
    sub.items = trial
    sub.base = sw.pl.ev.index(trial)
    ladder = {} if ladder is None else ladder
    out = {}
    for s in order:
        it = raws.get(s)
        if it is None or not (it.potentials if kind == "잠재" else it.additional) or fixed_reason(it):
            continue
        # 잠재는 그 목표 등급만 잰다(칸마다 한 번 — 레전드리 2줄·3줄 목표가 같이 쓴다). 에디는 2줄 단계만 잰다(3줄은 목표로 두지 않는다 — 운영 첫 응답이 6초였다)
        key = (kind, s, grade) if kind == "잠재" else (kind, s)
        if key not in ladder:
            ladder[key] = (sub.tiers(s, kind, grades=(grade,)) if kind == "잠재"
                           else sub.tiers(s, kind, grades=("에픽", "유니크", "레전드리"), counts=(2,)))
        fit = [t for t in ladder[key] if t["grade"] == grade and t["lines_good"] <= lines]
        if not fit:
            continue
        t = max(fit, key=lambda t: t["lines_good"])
        if t["delta_pct"] <= 0:
            continue
        cost = expected_cost(kind, it.level, "레어", grade, t["reach_probability"]) if not pieces[s]["kept"] else t["cube_cost"]
        if pieces[s]["kept"] and cost is None:             # 쓰던 템의 지금 등급이 목표보다 높다 — 큐브로 내려갈 수는 없다
            continue
        new = SWAP[kind](it, t["target"], sw.snap.level)
        # gain_pct: 이 칸의 잠재만 목표로 바꿨을 때 세팅 실딜이 오르는 몫(지금 세팅 기준 %p — 다른 칸은 지금 잠재 그대로인 상태에서 잰 값)
        gain = t["delta_pct"] * sub.base / sw.pl.base
        out[s] = {"item": _valued(new, sw.pl.mains, sw.pl.per_sec), "raw": new, "target": t["target"], "cost": cost, "gain_pct": gain,
                  "per_100m": gain / (cost / 1e8) if cost else None}
    return out


__all__ = ["ACCESSORY_PARTS", "ACCESSORY_SETS", "ADDITIONALS", "ARMOR_SLOTS", "HIGH_POTENTIALS", "LOW_POTENTIALS", "LOW_STARS", "MID_STARS", "POTENTIALS", "POTENTIAL_NAMES", "STARS", "STAR_LADDER", "STAY", "accessory_builds",
           "accessory_candidates", "consult", "potentials_for", "stars_for"]
