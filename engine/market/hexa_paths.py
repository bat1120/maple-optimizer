"""HEXA 스탯 경로(2026-10-07): 코어마다 '강화 계속'(20등급 미만)과 '초기화해서 메인 L레벨 이상'의 실딜·조각 기대값.

- 실딜: 지금 HEXA 스탯 대신 바뀐 스탯을 넣어 보스 지수를 다시 계산(engine/stats/hexa.py, 주력 스탯은 %미적용)
- 초기화 목표: 메인 L레벨, 부가 둘은 남은 (20−L)레벨을 반씩 나눈 평균(부가 종류는 그대로)
- 비용: 조각 기대값 × 조각 시세 + 초기화 메소(최적 초기화 시점, 나무위키 기대값표 재현). 조각 시세가 없으면 경로를 만들지 않는다
"""
from engine.stats import hexa as H
from engine.stats.jobs import job_profile

RESET_MESO = H._T["reset_meso"]


def _lines(core: dict, main_level: float | None = None, sub_levels: tuple | None = None) -> list:
    out = []
    subs = iter(sub_levels or ())
    for name, lv, is_main in core["lines"]:
        if is_main:
            out.append((name, main_level if main_level is not None else lv, True))
        else:
            out.append((name, next(subs) if sub_levels else lv, False))
    return out


def _block(lines, job):
    # 부가 스탯 평균 레벨이 소수일 수 있어 단위로 직접 계산(stat_block은 정수 레벨 표를 쓴다 — 메인은 정수만 넣는다)
    whole = [(n, int(lv), m) for n, lv, m in lines]
    b = H.stat_block(whole, job.mains[0], xenon=job.name == "제논")
    for n, lv, m in lines:
        frac = lv - int(lv)
        if frac and not m:
            extra = H.stat_block([(n, 1, False)], job.mains[0], xenon=job.name == "제논")
            for part in ("pct", "nopct"):
                for k, v in extra[part].flat.items():
                    b[part].flat[k] = b[part].flat.get(k, 0.0) + v * frac
                for attr in ("dmg", "boss", "cd"):
                    setattr(b[part], attr, getattr(b[part], attr) + getattr(extra[part], attr) * frac)
                b[part].ied += [x * frac for x in extra[part].ied]
    return b


def _spread(subs: tuple, rest: float, cap: float = 10) -> tuple:
    """남은 레벨을 부가 스탯에 반씩 나누되 한 줄 상한(10레벨, 나무위키 레벨표)을 넘긴 몫은 다른 줄로(2026-10-11)."""
    out = list(subs)
    while rest > 1e-9:
        open_ = [i for i, v in enumerate(out) if v < cap]
        if not open_:
            break
        share = rest / len(open_)
        for i in open_:
            add = min(share, cap - out[i])
            out[i] += add
            rest -= add
    return tuple(out)


def stat_options(snap, fragment_price: float, sunday: bool = False) -> list[dict]:
    """코어마다 고를 수 있는 선택지 — '강화 계속'(20등급 미만)과 '초기화 → 메인 L레벨 이상'. 실딜은 재지 않고
    outcomes [(확률, 지금 대비 스탯 변화 extra)]만 준다 — 어떤 세팅에서 잴지는 부르는 쪽이 정한다(경로 비교: 지금 템, 추천 조합: 갈아탄 뒤)."""
    if not fragment_price or not snap.hexa_stat:
        return []
    job = job_profile(snap.character_class)
    out = []
    for core in snap.hexa_stat:
        cur = _block(core["lines"], job)
        if cur["unknown"]:
            continue
        main_now = next(lv for _, lv, m in core["lines"] if m)
        main_name = next(n for n, _, m in core["lines"] if m)

        def extra(main_level, subs, core=core, cur=cur):
            return H.delta(_block(_lines(core, main_level, subs), job), cur)

        label = f"코어 {'I' * core['core']} 메인 {main_name.replace(' 증가', '')}"
        if core["grade"] < H.MAX_G:  # 강화 계속: 최종 메인 레벨 분포
            dist, frag = H.main_distribution(core["grade"], main_now, sunday)
            subs_now = [lv for _, lv, m in core["lines"] if not m]
            outcomes = [(q, extra(m, _spread(tuple(subs_now), (H.MAX_G - core["grade"]) - (m - main_now)))) for m, q in dist.items()]
            out.append({"core": core["core"], "name": f"{label} 강화 계속 {core['grade']}→20등급", "cost": frag * fragment_price,
                        "fragments": frag, "reset_meso": 0.0, "outcomes": outcomes})
        reset_meso = RESET_MESO[str(core["core"])]
        for target in range(main_now + 1, H.MAX_L + 1):
            r = H.reach_cost(target, reset_meso / fragment_price, sunday)
            sub = (H.MAX_G - target) / 2
            out.append({"core": core["core"], "name": f"{label} 초기화 → {target}레벨 이상", "target_level": target,
                        "cost": (r["fragments"] * fragment_price) + reset_meso,  # 지금 상태에서 첫 초기화 1회 포함
                        "fragments": r["fragments"], "reset_meso": reset_meso, "outcomes": [(1.0, extra(target, (sub, sub)))]})
    return out


def expected_index(ev, items, outcomes, extra: dict | None = None) -> float:
    """선택지 하나를 한 세팅(items, 이미 들어간 장비 밖 변화 extra)에서 잰 보스 지수의 평균."""
    from engine.stats.model import StatBlock
    total = 0.0
    for q, e in outcomes:
        merged = dict(extra or {})
        merged["pct"] = merged.get("pct", StatBlock()) + e["pct"]
        merged["nopct"] = merged.get("nopct", StatBlock()) + e["nopct"]
        idx = ev.index(items, merged)
        if e["pct"].ied:   # 방무가 바뀌는 선택지: 자체 방무가 있는 스킬은 덜 오른다(2026-11-29, engine/market/skill_ied)
            from engine.market.skill_ied import armor_ratio
            idx *= armor_ratio(ev.snap, ev.boss.defense, ev.ied(items, extra or None), ev.ied(items, merged))
        total += q * idx
    return total


def hexa_stat_paths(pl, fragment_price: float, sunday: bool = False) -> list[dict]:
    out = []
    for o in stat_options(pl.snap, fragment_price, sunday):
        d = 0.0
        for q, e in o["outcomes"]:
            d += q * (expected_index(pl.ev, pl.items, [(1.0, e)]) / pl.base - 1) * 100
        if d > 0 and o["cost"] > 0:
            out.append({"slot": "HEXA 스탯", "path": "HEXA 스탯", "name": o["name"], "cost": o["cost"], "delta_pct": d,
                        "per_100m": d / (o["cost"] / 1e8), "fragments": o["fragments"], "core": o["core"],
                        **({"target_level": o["target_level"]} if "target_level" in o else {}), "set_change": []})
    return out


CHANGE_MESO = 1e8   # 스탯 종류 변경 1회(나무위키 HEXA 매트릭스 '스탯 변경 시 1억 메소', 2026-11-13 판)
_SHORT = {"크리티컬 데미지 증가": "크뎀", "보스 데미지 증가": "보공", "방어율 무시 증가": "방무", "데미지 증가": "데미지",
          "공격력 증가": "공격력", "마력 증가": "마력", "주력 스탯 증가": "주스탯"}


def type_change(ev, items, snap) -> dict | None:
    """HEXA 스탯 종류 바꾸기(2026-11-29): 코어마다 레벨은 그대로 두고 메인·부가 스탯의 종류만 바꾼다(코어당 1억 메소).
    '레벨은 유지되고 종류만 바뀐다'는 사용자 확인(2026-11-29) — 공식 가이드·나무위키에는 교체 가능·1억 메소만 적혀 있다.
    규칙(넥슨 공식 가이드 Articles/405): 한 코어에 같은 종류 중복 불가, 메인 스탯은 코어끼리 겹칠 수 없고, 부가 스탯은 같은 종류를 2개 코어까지.
    고르기: 종류마다 1단위의 실딜(지금 세팅에서 잰 값, 방무는 스킬별 방무 반영)에 줄의 단위 수를 곱한 합이 가장 큰 배치(전부 따져 본다).
    돌려주는 것: 바뀌는 코어·종류와 outcomes [(1.0, 지금 대비 스탯 변화)] — 실딜은 부르는 쪽이 그 세팅에서 다시 잰다. 바꿀 게 없으면 None."""
    import itertools

    import numpy as np
    cores = [c for c in snap.hexa_stat if not _block(c["lines"], job_profile(snap.character_class))["unknown"]]
    if not cores or len(cores) != len(snap.hexa_stat):
        return None
    job = job_profile(snap.character_class)
    types = ["크리티컬 데미지 증가", "보스 데미지 증가", "방어율 무시 증가", "데미지 증가",
             "마력 증가" if job.attack == "MATK" else "공격력 증가", "주력 스탯 증가"]
    if any(n not in types for c in cores for n, _, _ in c["lines"]):
        return None
    none = _block([], job)
    base = ev.index(items)
    unit = {t: expected_index(ev, items, [(1.0, H.delta(_block([(t, 1, False)], job), none))]) / base - 1 for t in types}
    IED = types.index("방어율 무시 증가")
    shape = []                                               # 코어마다 (메인 단위 수, 부가 레벨 둘)
    for c in cores:
        shape.append((H._T["main_units"][next(lv for _, lv, m in c["lines"] if m)], [lv for _, lv, m in c["lines"] if not m]))
    cands = []                                               # (단위 합 점수, 메인 배치, 부가 배치) — 메인 배치마다 위에서 몇 개씩
    for mains in itertools.permutations(range(len(types)), len(cores)):
        total, keep, count, picks = np.zeros(1), np.ones(1), np.zeros((1, len(types))), []
        for (mu, subs), mi in zip(shape, mains):
            pairs = [p for p in itertools.permutations([i for i in range(len(types)) if i != mi], len(subs))]
            lines = [[(mi, mu)] + list(zip(p, subs)) for p in pairs]                     # 배치마다 (종류, 단위 수) 줄들
            val = np.array([sum(u * unit[types[i]] for i, u in ln if i != IED) for ln in lines])
            kept = np.array([float(np.prod([1 - u / 100 for i, u in ln if i == IED])) for ln in lines])   # 방무는 줄끼리 곱연산
            keep = (keep[:, None] * kept[None, :]).reshape(-1)
            one = np.zeros((len(pairs), len(types)))
            for r, p in enumerate(pairs):
                one[r, list(p)] = 1
            total = (total[:, None] + val[None, :]).reshape(-1)
            count = (count[:, None, :] + one[None, :, :]).reshape(-1, len(types))
            picks.append(pairs)
        total = total + unit[types[IED]] * 100 * (1 - keep)
        total = np.where((count <= 2).all(axis=1), total, -np.inf)   # 부가 스탯은 같은 종류를 2개 코어까지
        for i in np.argsort(total)[-3:]:
            if not np.isfinite(total[i]):
                continue
            idx, chosen = int(i), []
            for pairs in reversed(picks):
                idx, r = divmod(idx, len(pairs))
                chosen.append(pairs[r])
            cands.append((float(total[i]), mains, list(reversed(chosen))))
    # 단위 합은 근사다(방무 줄끼리는 곱으로 넣었지만 종류 사이의 곱은 빠져 있다 — 2026-11-29: 그냥 더한 1위가 실제로는 −0.22%였다).
    # 점수 높은 배치 24개를 그 세팅에서 실제로 재서 가장 높은 것만, 지금보다 0.1% 넘게 오를 때만 쓴다
    from engine.market.recommend import MIN_GAIN
    job_cur = _block([x for c in cores for x in c["lines"]], job)
    best = None
    for _, mains, subs in sorted(cands, key=lambda c: -c[0])[:24]:
        new_all, per_core = [], []
        for c, mi, sp in zip(cores, mains, subs):
            it = iter(sp)
            new = [(types[mi], lv, True) if m else (types[next(it)], lv, False) for _, lv, m in c["lines"]]
            new_all += new
            per_core.append(new)
        outcomes = [(1.0, H.delta(_block(new_all, job), job_cur))]
        got = expected_index(ev, items, outcomes)
        if got > base * (1 + MIN_GAIN / 100) and (best is None or got > best[0]):   # 노이즈 수준(0.1% 미만)이면 바꾸라고 하지 않는다
            best = (got, per_core, outcomes)
    if best is None:
        return None
    changed, labels = 0, []
    show = lambda lines: "·".join(f"{_SHORT[n]}{'(메인)' if m else ''} {lv}" for n, lv, m in lines)  # noqa: E731
    for c, new in zip(cores, best[1]):
        if [n for n, _, _ in new] != [n for n, _, _ in c["lines"]]:
            changed += 1
            labels.append(f"코어 {'I' * c['core']}: {show(c['lines'])} → {show(new)}")
    outcomes = best[2]
    if not changed:
        return None
    return {"cost": changed * CHANGE_MESO, "cores": changed, "labels": labels,
            "outcomes": outcomes}
