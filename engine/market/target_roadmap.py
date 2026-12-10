"""목표 배율 로드맵(2026-10-09): 지금 보스 배율 → 목표 배율까지 억당 효율 순으로 업그레이드를 쌓는다.

- 배율(예: MapleScouter 효율·보스컷의 익스트림 스우 34.52%)은 사용자가 넣는다 — 우리 엔진은 상대 실딜만 계산하므로
  '배율은 실딜 %만큼 비례해서 오른다'고 본다(레벨 보정은 그대로, 포스 보정은 고른 보스·심볼 포스로 계산)
- 후보: 큐브(부위·잠재/에디마다 효율이 가장 좋은 단계 1개), HEXA 코어(2026-12-06부터 코어마다 지금 레벨에서 몇 레벨까지 갈지 억당 최고 — 고른 뒤 다음 목표를 다시, erda면 솔 에르다 합 한도 안에서), HEXA 스탯(코어마다 1개),
  스타포스(같은 부위를 한 성씩 이어서 — 2026-12-04부터 17성 아래면 17성까지 여러 성을 한 번에 가는 목표도 견준다 — 고를 때마다 지금 상태 기준으로 실딜·비용을 다시 계산),
  심볼(2026-10-11: 같은 심볼을 한 레벨씩 이어서 — 비용은 강화 메소, 실딜은 그때까지 오른 심볼 스탯·포스 기준으로 다시)
- (2026-10-17) 후보는 고르기 직전에 지금 상태 기준으로 다시 잰다(지연 탐욕) — 처음 상태 실딜을 그대로 곱하면
  같은 칸(보공·주스탯%)을 채울수록 줄어드는 효과가 빠져 '도달'을 거짓으로 보였다. 배율은 고른 변경을 모두 적용해 다시 잰 값.
  HEXA 코어(스킬 최종뎀)·HEXA 스탯 '강화 계속'(분포 평균)만 그 값을 곱한다. 경로 비교의 '직작'(사서 큐브만) 줄은 넣지 않는다 — 아래 '사서 강화'가 대신한다
- (2026-12-08 사용자: 'AI한테 물어봤는데 직작만 추천하는 것 같다' → 1번 진행) purchases=True면 경매장 구매(경로 비교와 같은 매물·같은 실딜,
  판매 완료 시세 포함)도 후보다 — 부위마다 처음 상태 억당 상위·실딜 상위 BUY_TOP개씩을 지금 상태 기준으로 다시 잰다. 이미 손댄 부위(강화·큐브·주문서)도
  '그 대신 사기'(replaces)로 견준다 — 비용은 그 부위에 쓴 만큼을 뺀 더 드는 만큼, 실딜은 지금(손댄) 상태 → 산 템(rescroll과 같은 셈 —
  0성 템은 0→1성이 22만이라 억당이 커서 먼저 뽑히고, 그 부위를 막으면 4억에 +4.9%인 18성 매물을 못 봤다). 추옵(상태로 못 나타내 곱한 배율)을
  한 부위도 산다 — 그 배율을 나눠 되돌리고 추옵 값도 '그 대신'에 넣는다. 산 부위도 더 센 매물을 '그 대신' 다시 산다. 사면 그 부위는 산 템이 되고 산 템의 스타포스만 이어서 본다(큐브·추옵·주문서 후보는 지금 템 기준이라 뺀다)
- (2026-12-10 사용자: '둘다 만들어') ① 사서 강화(직작 갈아타기): 그대로 끼우면 손해인 매물(upgrade_paths의 bases)을 사서 17~22성까지 올리고
  필요하면 잠재·에디를 큐브로 맞춘 모습도 구매 후보로 견준다(crafted). 스타포스는 평균 비용 + 파괴 횟수 × 매물 값. 매물 템의 스타포스 칸은
  engine/market/paths.starforceable이 채운다(직업 스탯 두 개 + 공/마 — 낮게 잡은 값). ② 빈 칸 채우기: 비어 있는 칸(fills_empty)에도 매물을 산다
- (2026-11-23) 예산 모드(budget): 목표 대신 쓸 수 있는 메소로 멈춘다 — 남은 돈으로 못 사는 후보는 건너뛰고 그다음 효율 후보를
  본다(남는 돈을 채운다). 가장 먼저 건너뛴 후보는 skipped_first. flames=True면 추옵 재설정(부위마다 억당이 가장 좋은 목표 1개)도
  후보다 — 추옵 실딜은 '목표 이상에서 멈췄을 때 평균'(선형 근사)이라 상태로 못 나타내 HEXA 코어처럼 그 값을 곱한다
- (2026-12-05) chaos=True면 놀긍 리턴작(부위마다 목표 공/마 6·4·3 이상 중 억당 최고)도 후보다 — 고르면 그 템 상태가 바뀌어
  뒤의 스타포스·큐브도 바뀐 템 기준으로 잰다. 한 부위에 한 번만(남은 칸에, 다 바른 템은 아크 이노센트 후 다시 — 주흔은 메소가 아니라 따로 적는다)
- 크확을 깎는 큐브는 기본으로 빼고(keep_crit), 실딜 평가 자체도 크확이 줄면 손해로 잡는다(engine/stats/evaluate.py)
"""
import copy
import dataclasses

from engine.enhance.starforce import expected_totals, max_star
from engine.enhance.starforce_stats import eligible, gain
from engine.market.cube_value import GRADE_ORDER
from engine.market.events import Events
from engine.market.paths import upgrade_paths
from engine.market.recommend import SWAP, _Planner, _valued
from engine.market.scroll_paths import chaos_plans, chaos_setup, options as trace_options, spread_plans, white_options, with_stats
from engine.market.hexa_core_paths import core_paths, shares_for
from engine.market.hexa_paths import _block, _lines
from engine.market.symbol_paths import extra_of, step as symbol_step
from engine.stats import hexa as H
from engine.stats.jobs import job_profile
from engine.stats.model import StatBlock


SF_LOOKAHEAD_TO = 17   # 스타포스 후보: 17성 아래면 17성까지 한 번에 가는 목표도 본다(한 성 = 기존)
BUY_TOP = 8            # 구매 후보: 부위마다 처음 상태 억당 상위 + 실딜 상위 매물 몇 개씩만 단계마다 다시 잰다(매물 수천 개를 단계마다 재면 느리다)
BUY_FREE_EFF = 1e6  # '그 대신' 구매가 쓴 돈보다 싸면(비용 0 이하) 억당 자리에 넣는 값 — 어떤 실제 억당보다 크고 유한하다
CRAFT_TOP = 4          # '사서 강화' 후보: 부위마다 처음 상태에서 억당 상위·실딜 상위 베이스 몇 개씩만 단계마다 다시 잰다
CRAFT_STARS = (17, 18, 19, 20, 21, 22)   # 사서 올릴 목표 성 — 그 뒤(23성 이상)는 산 템의 스타포스 후보가 한 성씩 이어 간다
SLOT_KEYS = ("큐브", "추옵", "리턴작", "주흔작", "구매")   # 키의 두 번째가 부위인 후보 — 산 부위에서는 뺀다


def apply_star(it, target: int):
    """target성으로 올린 템(스탯·코어·스타포스 옵션까지). 계산할 수 없으면 None."""
    g = gain(it, target)
    if not g:
        return None, None
    stats, core = copy.deepcopy(it.stats), (copy.deepcopy(it.core) if it.core is not None else None)
    sf = dict(it.sf_option)
    for k, v in g.items():
        stats.flat[k] = stats.flat.get(k, 0.0) + v
        if core is not None:
            core.flat[k] = core.flat.get(k, 0.0) + v
        sf[k] = sf.get(k, 0.0) + v
    return dataclasses.replace(it, starforce=target, stats=stats, core=core, sf_option=sf), g


_PATHS_MEMO: tuple | None = None   # 마지막 경로 비교 한 번(같은 스냅샷·시세 목록 객체일 때만 다시 쓴다)


def _paths_once(snap, setting, boss, catalog, observed, events, purchases) -> dict:
    """경로 비교(upgrade_paths)를 같은 입력으로 연달아 부를 때 한 번만 계산한다(2026-12-11). 예산 계획은 '건너뛴 큰 단계를 먼저 하는
    계획'도 재느라 계획을 두 번 세우는데, 경로 비교는 예산·순서와 무관해 두 번 다 같은 값이다 — 가장 느린 경우 전체 시간의 30%였다.
    스냅샷·시세 목록은 같은 객체일 때만 같은 것으로 본다(내용 비교는 비싸다). 돌려줄 때마다 줄(사전)을 새로 만들어, 부르는 쪽이 줄을
    고쳐도 기억해 둔 값은 그대로다."""
    global _PATHS_MEMO
    m = _PATHS_MEMO
    if (m is not None and m[0] is snap and m[1] == setting and m[2] == boss and m[3] is catalog and m[4] is observed
            and m[5] == events and m[6] == purchases):
        res = m[7]
    else:
        res = upgrade_paths(snap, setting, boss, catalog, observed, None, events, keep_items=purchases)
        _PATHS_MEMO = (snap, setting, boss, catalog, observed, events, purchases, res)
    return {k: [dict(p) for p in v] for k, v in res.items()}


def target_roadmap(snap, setting, boss, catalog, events: Events | None, observed, current_ratio: float,
                   target_ratio: float, max_steps: int = 120, keep_crit: bool = True,
                   budget: float | None = None, flames: bool = False, prefer: tuple | None = None,
                   chaos: bool = False, trace_price: float | None = None, spread: bool = False,
                   hexa_cores: bool = True, erda: int | None = None, rescroll: bool = False,
                   recube: bool = False, metric: str = "boss", purchases: bool = True,
                   report_boss=None) -> dict:
    """metric: "boss"(보스 실딜 지수, 기본) 또는 "power"(인게임 전투력 — engine/stats/formula.combat_power_index, 2026-12-07 사용자:
    '인게임에서 보여 주는 전투력으로 맞추자'). 전투력 목표면 방무·크확·포스·지역 데미지처럼 전투력에 안 잡히는 변화는 효과 0으로 잰다.
    keep_crit: 크확을 깎는 큐브는 고르지 않는다(기본). MapleScouter는 크확 100% 미만이면 결과를 안 보여 주고,
    넥슨 스탯창 크확에는 직업 스킬 크확이 빠져 있어 여유분을 알 수 없다(2026-10-09)."""
    events = events or Events()
    need = target_ratio / current_ratio if current_ratio > 0 else float("inf")
    out = {"current_ratio": current_ratio, "target_ratio": target_ratio, "needed_multiplier": need, "steps": [],
           "reached": need <= 1, "final_ratio": current_ratio, "total_cost": 0.0, "changed": {}, "hexa_stat": {},
           "symbols": {}, "skipped_first": None, "skipped_key": None, "cube_candidates": [], "hexa_type_extra": None,
           "erda_used": 0}
    if need <= 1:
        return out
    pl = _Planner(snap, setting, boss, catalog, None, events.miracle, events.owned())
    owned_start = dict(pl.owned)
    out["owned_cubes"], out["owned_used"] = owned_start, {}
    raw = dict(pl.raw)  # 지금까지 바뀐 상태(큐브·스타포스 반영)
    raw0 = dict(pl.raw)  # 처음 상태 — 끝에서 다른 지표(실딜·전투력)로도 다시 잰다(out["metrics"])
    job = job_profile(snap.character_class)

    sym_level = {sym["name"]: sym["level"] for sym in snap.symbol_items}  # 지금까지 올린 심볼 레벨
    sym_stat: dict = {}  # 처음보다 늘어난 심볼 스탯(%미적용)
    sym_force: dict = {}  # 처음보다 늘어난 포스(요구 포스가 있는 보스면 피해 비율이 바뀐다)
    hexa = {"pct": StatBlock(), "nopct": StatBlock()}  # 고른 HEXA 스탯 초기화로 바뀐 스탯(처음 대비)
    fixed = [1.0]  # 상태로 나타낼 수 없는 배율(HEXA 코어 = 스킬 최종뎀, HEXA 스탯 '강화 계속' = 분포 평균)

    def region_levels(override=None):
        """지역 → 지금까지 올린 심볼 레벨(11레벨이면 그 지역 보스 데미지 +20 — engine/stats/force.region_damage)."""
        lv = {sym["region"]: sym_level[sym["name"]] for sym in snap.symbol_items}
        return {**lv, **(override or {})}

    def index_of(items=None, stat=None, force=None, hx=None, levels=None, measure=None):
        e = extra_of(sym_stat if stat is None else stat, sym_force if force is None else force)
        e["symbol_level"] = region_levels(levels)
        h = hexa if hx is None else hx
        e["pct"] = e.get("pct", StatBlock()) + h["pct"]
        e["nopct"] = e.get("nopct", StatBlock()) + h["nopct"]
        measure = measure or (pl.ev.power if metric == "power" else pl.ev.index)
        return measure({s: _valued(it, pl.mains, pl.per_sec) for s, it in (raw if items is None else items).items()}, e)

    base = index_of()

    def true_mult():
        """처음 상태 대비 지금 상태의 실제 배율(고른 변경을 모두 적용해 다시 잰 값) × 상태로 못 나타내는 배율."""
        return index_of() / base * fixed[0]

    def hexa_extra(p):
        """HEXA 스탯 '초기화 → L레벨' 경로의 스탯 변화(처음 대비). '강화 계속'은 분포 평균이라 None."""
        if p.get("target_level") is None:
            return None
        core = next((c for c in snap.hexa_stat if c["core"] == p["core"]), None)
        if core is None:
            return None
        sub = (H.MAX_G - p["target_level"]) / 2
        return H.delta(_block(_lines(core, p["target_level"], (sub, sub)), job), _block(core["lines"], job))

    cands: dict = {}
    buy_pool: dict = {}   # 부위 → 처음 상태 억당 상위 구매 매물(경로 비교 결과 — 끼울 템 _item 포함)
    paths0 = _paths_once(snap, setting, boss, catalog, observed, events, purchases)
    for p in paths0["all"]:
        if p["path"] == "구매":
            if purchases and (p["slot"] in raw or p.get("fills_empty")):
                buy_pool.setdefault(p["slot"], []).append(p)
            continue
        if p["path"] == "큐브":
            key = ("큐브", p["slot"], p["kind"])
            if keep_crit:
                new = SWAP[p["kind"]](raw[p["slot"]], p["target"], snap.level)
                if new.stats.cr < raw[p["slot"]].stats.cr:
                    continue
        elif p["path"] == "HEXA 코어":
            continue  # 아래 core_candidate가 코어마다 여러 레벨을 견준다(2026-12-06 사용자: 헥사 스킬 강화는 적용 안 되어 있어?)
        elif p["path"] == "HEXA 스탯":
            if metric == "power" and p.get("target_level") is None:
                continue  # '강화 계속'은 분포 평균 실딜 배율이라 전투력으로 다시 잴 수 없다 — 초기화 경로만 견준다
            key = ("HEXA 스탯", p["core"])
        elif p["path"] == "추옵" and flames:
            key = ("추옵", p["slot"])
        else:
            continue  # 스타포스는 아래에서 한 성씩, 구매·사서 강화는 아래 buy_candidate
        if key not in cands or p["per_100m"] > cands[key]["per_100m"]:
            cands[key] = p

    # 큐브 후보(처음 상태 기준, 억당 순) — 계획에 큐브 줄이 하나도 안 들어가도 '경매장에서 찾는다면'을 보여 줄 수 있게(2026-11-23:
    # 실제 캐릭터에서 추옵·스타포스·심볼만으로 계획이 차서 경매장으로 이어지는 줄이 없었다)
    out["cube_candidates"] = sorted(({k: v for k, v in p.items() if not k.startswith("_")} for key, p in cands.items() if key[0] == "큐브"),
                                    key=lambda p: p["per_100m"], reverse=True)

    # HEXA 스킬 코어(2026-12-06): 경로 비교는 다음 1레벨뿐이라 목표 계획에서 코어마다 1레벨에서 멈췄다. 같은 계산(core_paths,
    # 같은 지분 shares_for)으로 30레벨까지의 누적을 받아, 지금 고른 레벨 → 목표 레벨의 증가분 중 억당 최고를 후보로 둔다
    ladders: dict = {}
    if hexa_cores and events.fragment_price:
        shares, source = shares_for(snap, boss.defense)
        for e in core_paths(snap, shares, events.fragment_price, boss.defense, source, all_levels=True):
            name, lv = e["name"].rsplit(" ", 1)
            frm, to = (int(x) for x in lv.removesuffix("레벨").split("→"))
            ladders.setdefault(name, {"level": frm, "start": frm, "gain": 0.0, "cost": 0.0, "erda": 0, "fragments": 0, "by": {}})["by"][to] = e
    erda_used = [0]

    def core_candidate(name):
        c = ladders[name]
        best = None
        for to, e in c["by"].items():
            if to <= c["level"]:
                continue
            d = ((1 + e["delta_pct"] / 100) / (1 + c["gain"] / 100) - 1) * 100
            cost, need_erda = e["cost"] - c["cost"], e["erda"] - c["erda"]
            if d <= 0 or cost <= 0 or (erda is not None and erda_used[0] + need_erda > erda):
                continue
            if best is None or d / (cost / 1e8) > best["per_100m"]:
                best = {"slot": "HEXA 코어", "path": "HEXA 코어", "name": name, "from_level": c["level"], "to_level": to,
                        "cost": cost, "delta_pct": d, "per_100m": d / (cost / 1e8), "erda": need_erda,
                        "fragments": e["fragments"] - c["fragments"], "share_source": e["share_source"], "_cum": e}
        return best

    for name in ladders:
        c = core_candidate(name)
        if c:
            cands[("HEXA 코어", name)] = c

    for slot, lst in buy_pool.items():   # 억당 상위만 두면 싼 저성 매물만 남아 강화한 뒤엔 살 게 없다(2026-12-08 운영 로그:
        # 17→21성 직접 강화 58~78억이 계획에 들어갔다) — 실딜 상위도 같이 둔다
        eff = sorted(lst, key=lambda p: p["per_100m"], reverse=True)[:BUY_TOP]
        strong = sorted(lst, key=lambda p: p["delta_pct"], reverse=True)[:BUY_TOP]
        buy_pool[slot] = list({id(p): p for p in eff + strong}.values())

    slot_spent: dict = {}   # 부위 → 그 부위 템에 쓴 메소(사면 '그 대신'이라 그만큼 덜 든다)
    craft_pool: dict = {}   # 부위 → '사서 강화' 베이스 매물(처음 상태에서 추린 것)
    no_buy: set = set()     # 사지 않을 부위(지금은 비어 있다 — 산 부위도 다시 '그 대신' 산다)
    flame_mult: dict = {}   # 부위 → 고른 추옵 배율(fixed에 곱해 둔 값 — 그 부위를 사면 나눠서 되돌린다)

    def crafted(p, now, slot, spent):
        """사서 강화(2026-12-10 사용자: '둘다 만들어' — 직작 갈아타기): 지금은 끼우면 손해인 매물을 사서 목표 성까지 올리고, 필요하면
        잠재·에디도 큐브로 맞춘 모습. 비용 = 매물 값 + 스타포스 평균(파괴되면 같은 값의 베이스를 다시 산다고 본다) + 큐브 평균 − 그 부위에 쓴 값.
        성 → 잠재 → 에디 순으로, 억당이 좋아질 때만(또는 아직 손해일 때) 얹는다. 추옵은 매물 그대로."""
        it0, mult = p["_item"], flame_mult.get(slot, 1.0)

        def measured(item, cost):
            d = (index_of({**raw, slot: item}) / now / mult - 1) * 100
            net = cost - spent
            return d, (d / (net / 1e8) if net > 0 else (BUY_FREE_EFF + d if d > 0 else d))

        best = None   # (억당, 실딜, 템, 비용, 성 정보, 큐브)
        for target in CRAFT_STARS:
            if target <= it0.starforce or target > max_star(it0.level):
                continue
            new, _ = apply_star(it0, target)
            if new is None:
                continue
            t = expected_totals(it0.level, it0.starforce, target, events.starforce(), p["cost"])
            d, eff = measured(new, p["cost"] + t["cost"])
            if best is None or (eff > best[0] if d > 0 or best[1] > 0 else d > best[1]):
                best = (eff, d, new, p["cost"] + t["cost"], {"from_star": it0.starforce, "to_star": target, "starforce_cost": t["cost"],
                                                             "expected_destroys": t["destroys"]}, [])
        if best is None:
            return None
        for kind in ("잠재", "에디"):
            pick = None
            for c in p["_cubes"]:
                if c["kind"] != kind:
                    continue
                item = SWAP[kind](best[2], c["target"], snap.level)
                if keep_crit and item.stats.cr < best[2].stats.cr:
                    continue
                d, eff = measured(item, best[3] + c["cost"])
                if d > best[1] and (best[1] <= 0 or eff > best[0]) and (pick is None or eff > pick[0]):
                    pick = (eff, d, item, best[3] + c["cost"], best[4], best[5] + [{k: v for k, v in c.items() if k != "target"} | {"target": c["target"]}])
            if pick:
                best = pick
        eff, d, item, total, star, cubes = best
        if d <= 0:
            return None
        return {**{k: v for k, v in p.items() if k != "_cubes"}, "_item": item, "cost": total, "delta_pct": d,
                "craft": {**star, "base_price": p["cost"], "cubes": cubes}}

    def buy_candidate(slot):
        """경매장 구매: 이 부위 매물 중 지금 상태 기준 억당 최고. 손댄 부위는 '그 대신'(쓴 만큼을 뺀 비용).
        '사서 강화' 후보(craft_pool)도 같이 견준다 — 고르면 구매와 똑같이 그 부위가 산 템이 된다."""
        if slot in no_buy or not (buy_pool.get(slot) or craft_pool.get(slot)):
            return None
        spent = slot_spent.get(slot, 0.0)
        now, best = index_of(), None
        made = [c for c in (crafted(p, now, slot, spent) for p in craft_pool.get(slot, ())) if c]
        for p in made:
            cost = p["cost"] - spent
            if budget is not None and out["total_cost"] + cost > budget:
                continue
            eff = p["delta_pct"] / (cost / 1e8) if cost > 0 else BUY_FREE_EFF + p["delta_pct"]
            c = {**p, "price": p["cost"], "cost": cost, "per_100m": eff} | ({"replaces": True, "replaced_cost": spent} if spent else {})
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        for p in buy_pool[slot]:
            cost = p["cost"] - spent
            if budget is not None and out["total_cost"] + cost > budget:
                continue
            d = (index_of({**raw, slot: p["_item"]}) / now / flame_mult.get(slot, 1.0) - 1) * 100   # 지금 추옵 배율은 산 템에서 사라진다
            if d <= 0:
                continue
            # 쓴 돈보다 싸고 더 세면 바로 — inf는 JSON(allow_nan=False)에서 500이 나서 유한한 큰 값으로(2026-12-09 검토)
            eff = d / (cost / 1e8) if cost > 0 else BUY_FREE_EFF + d
            c = {**p, "price": p["cost"], "cost": cost, "delta_pct": d, "per_100m": eff} | ({"replaces": True, "replaced_cost": spent} if spent else {})
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        if best and slot in raw:
            best.pop("fills_empty", None)   # 이미 채운 칸을 다시 사는 건 '그 대신'이지 빈 칸 채우기가 아니다
        return best

    if purchases:
        now0, first = index_of(), {}
        for p in paths0.get("bases", ()):
            if p["slot"] in raw:
                c = crafted(p, now0, p["slot"], 0.0)
                if c:
                    first.setdefault(p["slot"], []).append((c["delta_pct"] / (c["cost"] / 1e8), c["delta_pct"], p))
        for slot, lst in first.items():
            eff = sorted(lst, key=lambda x: x[0], reverse=True)[:CRAFT_TOP]
            strong = sorted(lst, key=lambda x: x[1], reverse=True)[:CRAFT_TOP]
            craft_pool[slot] = list({id(x[2]): x[2] for x in eff + strong}.values())
            buy_pool.setdefault(slot, [])
    for slot in buy_pool:
        c = buy_candidate(slot)
        if c:
            cands[("구매", slot)] = c

    def sf_candidate(slot):
        """다음 한 성, 17성 아래면 17성까지의 목표 중 억당 최고(2026-12-04: 0성 템을 한 성씩만 보면 12~14성에서 멈췄다 —
        한 성씩의 효율은 낮아도 16·17성의 공격력까지 합치면 경로 비교의 0→17성처럼 효율이 높다)."""
        it = raw[slot]
        top = min(max_star(it.level), max(it.starforce + 1, SF_LOOKAHEAD_TO))
        if not eligible(it) or it.starforce + 1 > top:
            return None
        base = index_of()
        best = None
        for target in range(it.starforce + 1, top + 1):
            new, g = apply_star(it, target)
            if new is None:
                continue
            d = (index_of({**raw, slot: new}) / base - 1) * 100
            t = expected_totals(it.level, it.starforce, target, events.starforce(), events.spare_for(slot))
            if d <= 0 or t["cost"] <= 0:
                continue
            if budget is not None and out["total_cost"] + t["cost"] > budget:   # 여러 성 한 번에가 남은 돈을 넘으면 그 목표는 빼고 더 가까운 목표를 본다
                continue
            c = {"slot": slot, "path": "스타포스", "name": it.name, "from_star": it.starforce, "to_star": target,
                 "cost": t["cost"], "delta_pct": d, "per_100m": d / (t["cost"] / 1e8), "expected_destroys": t["destroys"],
                 "expected_spares": t["spares"], "gain": g, "_item": new}
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        return best

    for slot in raw:
        c = sf_candidate(slot)
        if c:
            cands[("스타포스", slot)] = c

    # HEXA 스탯 종류 바꾸기(2026-11-29): 추천 조합에는 있는데 이 계획에는 없었다 — 고성 유저(실측: 26성, 3억에 +0.56%)에게는
    # 억당 효율이 가장 높은 줄인데 빠져 있었다. 레벨은 그대로, 코어당 1억(engine/market/hexa_paths.type_change). 지금 템 기준으로 잰다
    from engine.market.hexa_paths import type_change
    tc = type_change(pl.ev, pl.items, snap) if snap.hexa_stat else None
    if tc:
        ex = tc["outcomes"][0][1]
        d = (index_of(hx={k: hexa[k] + ex[k] for k in ("pct", "nopct")}) / index_of() - 1) * 100
        if d > 0:
            cands[("HEXA 스탯 종류",)] = {"slot": "HEXA 스탯", "path": "HEXA 스탯 종류", "name": "HEXA 스탯 종류 바꾸기", "cost": tc["cost"],
                                       "cores": tc["cores"], "labels": tc["labels"], "delta_pct": d, "per_100m": d / (tc["cost"] / 1e8),
                                       "_hextra": ex}

    chaos_done: set = set()
    # rescroll(2026-12-06 사용자: '제논인데 STR작하라고 나오는데 맞아?'): 부위마다 처음 고른 주문서 계획에 묶이면, 싸서 억당이 높은
    # 100% 한 스탯 작이 먼저 뽑혀 제논처럼 올스탯 30%·놀긍 떡작이 훨씬 센 부위가 거기서 멈췄다. 켜면 이미 고른 부위도 '그 대신 이것'을
    # 후보로 둔다 — 비교는 주문서 전 상태에서, 비용은 더 드는 만큼(계획은 다 했을 때의 모습이라 처음부터 그걸로 하는 것과 같다)
    scroll_hist: dict = {}   # slot → {"diff": 주문서로 바뀐 스탯, "left": 원래 남은 칸, "cost": 그 계획 전체 비용}

    def scroll_base(slot):
        """주문서 전 상태(그 뒤의 스타포스·큐브는 그대로)와 이미 쓴 주문서 비용."""
        h = scroll_hist.get(slot)
        if h is None:
            return raw[slot], 0.0
        base = with_stats(raw[slot], {k: -v for k, v in h["diff"].items()})
        return dataclasses.replace(base, scroll_left=h["left"]), h["cost"]

    # recube(2026-12-06 사용자: '21성 19성이 맞아? 잠재는 에픽으로 되어있던데?'): 부위·잠재 종류마다 큐브 후보가 하나라, 싸서 억당이 높은
    # 에픽 2줄이 먼저 뽑히면 그 부위가 에픽에 묶였다 — 행복누림공익 신발은 에픽→레전드리(억당 0.017)보다 못한 19→20성(0.009)을 했다.
    # 켜면 고른 뒤 더 높은 등급을 '그 대신'으로 다시 둔다: 비용은 처음 등급부터의 평균에서 이미 쓴 만큼을 뺀 값(rescroll과 같은 셈)
    cube_spent: dict = {}   # (slot, kind) → 그 부위·종류에 쓴 큐브 비용 합
    cube_tiers: dict = {}
    slot_owned: dict = {}   # (slot, kind) → 그 부위·종류에 이미 쓴 가진 큐브(처음 등급부터의 평균 사용 개수)

    def owned_cost(p):
        """가진 큐브(2026-12-07)를 남은 개수 기준으로 다시 센 (비용, 이번에 더 쓰는 개수, 처음부터 쓴 개수). '그 대신'(replaces) 단계는
        그 부위가 이미 쓴 가진 큐브를 돌려놓고 처음 등급부터 다시 센 뒤 더 쓰는 만큼만 — 메소도 이미 쓴 만큼 뺀다(cube_up_candidate와 같은 셈)."""
        from engine.market.cube_value import expected_cost_owned
        from engine.market.recommend import BLANK_START
        k, it = (p["slot"], p["kind"]), pl.raw[p["slot"]]
        prev = slot_owned.get(k, {}) if p.get("replaces") else {}
        pool = {n: pl.owned.get(n, 0.0) + prev.get(n, 0.0) for n in set(pl.owned) | set(prev)}
        cur = (it.potential_grade if p["kind"] == "잠재" else it.additional_grade) or BLANK_START[p["kind"]]
        full, used = expected_cost_owned(p["kind"], it.level, cur, p["grade"], p["reach_probability"], pool, miracle=events.miracle)
        if full is None:
            return None
        spent = cube_spent.get(k, 0.0) if p.get("replaces") else 0.0
        return full - spent, {n: used.get(n, 0.0) - prev.get(n, 0.0) for n in used}, used

    def cube_up_candidate(p):
        k = (p["slot"], p["kind"])
        cube_spent[k] = cube_spent.get(k, 0.0) + p["cost"]
        if k not in cube_tiers:
            cube_tiers[k] = pl.tiers(p["slot"], p["kind"])
        best = None
        for t in cube_tiers[k]:
            if GRADE_ORDER.index(t["grade"]) <= GRADE_ORDER.index(p["grade"]) or not t.get("cube_cost"):
                continue
            cost = t["cube_cost"] - cube_spent[k]
            new = SWAP[p["kind"]](raw[p["slot"]], t["target"], snap.level)
            if cost <= 0 or (keep_crit and new.stats.cr < raw[p["slot"]].stats.cr):
                continue
            d = (index_of({**raw, p["slot"]: new}) / index_of() - 1) * 100
            if d <= 0:
                continue
            c = {"slot": p["slot"], "path": "큐브", "kind": p["kind"], "name": p.get("name"), "grade": t["grade"],
                 "lines_good": t["lines_good"], "target": t["target"], "reach_probability": t["reach_probability"],
                 "cube_cost": t["cube_cost"], "cost": cost, "delta_pct": d, "per_100m": d / (cost / 1e8), "set_change": [],
                 "replaces": True} | ({"from_blank": True} if t.get("from_blank") else {})
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        return best

    def stat_note(o):
        """제논처럼 주스탯이 여럿이면 한 스탯 작은 그중 아무거나 같은 값이다."""
        return {"stat_any": "·".join(job.mains)} if len(job.mains) > 1 and o.get("stat") in job.mains else {}

    def chaos_candidate(slot):
        """놀긍 리턴작: 목표 공/마 6·4·3 이상 중 지금 상태 기준 억당 최고. 한 부위에 한 번(고른 뒤에는 다시 보지 않는다)."""
        if slot in chaos_done and not rescroll:
            return None
        it, spent = scroll_base(slot) if rescroll else (raw[slot], 0.0)
        setup = chaos_setup(it, job)
        if setup is None:
            return None
        now, best = index_of(), None
        sp = spread_plans(it, job, trace_price) if spread else []   # 놀긍 떡작(리턴 없이 칸마다 한 장) — target None. 화면 계획은 아직 안 그린다
        for o in chaos_plans(it, job) + sp:
            cost = o["cost"] - spent
            if cost <= 0 or (budget is not None and out["total_cost"] + cost > budget):
                continue
            d = (index_of({**raw, slot: o["item"]}) / now - 1) * 100
            if d <= 0:
                continue
            c = {"slot": slot, "path": "리턴작", "name": it.name, "mode": setup["mode"], "slots": setup["n"], "target": o["target"],
                 "attempts": o["attempts"], "traces": setup["traces"], "removed": setup["removed"], "cost": cost,
                 "delta_pct": d, "per_100m": d / (cost / 1e8), "_item": o["item"], "_base": it, "_total": o["cost"]} \
                | ({"replaces": True} if spent else {}) \
                | {k: o[k] for k in ("chaos_pct", "whites", "assumed") if k in o}
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        return best

    if chaos:
        for slot in raw:
            c = chaos_candidate(slot)
            if c:
                cands[("리턴작", slot)] = c

    # 주흔작(2026-12-06 사용자: 주흔 기본값 2700으로 하고 변경 가능하게): 남은 업그레이드 칸에 주문의 흔적을 한 번씩 —
    # 기대 스탯은 scroll_paths.options(칸 수 × 확률 × 1작 스탯, 나무위키 출처), 비용 = 소모 주흔 × trace_price(사용자 값).
    # 부위마다 한 번(주흔작이든 리턴작이든 하나를 고르면 그 부위의 다른 주문서 후보는 뺀다)
    def trace_candidate(slot):
        if trace_price is None or (slot in chaos_done and not rescroll):
            return None
        it, spent = scroll_base(slot) if rescroll else (raw[slot], 0.0)
        now, best = index_of(), None
        for o in trace_options(it, job.mains, job.attack) + white_options(it, job.mains, job.attack):
            if not o["traces"]:
                continue
            total = o["traces"] * trace_price
            cost = total - spent
            if cost <= 0 or (budget is not None and out["total_cost"] + cost > budget):
                continue
            new = with_stats(it, o["expected"])
            d = (index_of({**raw, slot: new}) / now - 1) * 100
            if d <= 0:
                continue
            c = {"slot": slot, "path": "주흔작", "name": it.name, "pct": o["pct"], "stat": o["stat"], "slots": it.scroll_left,
                 "traces": o["traces"], "trace_price": trace_price, "cost": cost, "delta_pct": d, "per_100m": d / (cost / 1e8),
                 "_item": new, "_base": it, "_total": total} | ({"white": True, "whites": o["whites"]} if o.get("white") else {}) \
                | ({"replaces": True} if spent else {}) | stat_note(o)
            if best is None or c["per_100m"] > best["per_100m"]:
                best = c
        return best

    if trace_price is not None:
        for slot in raw:
            c = trace_candidate(slot)
            if c:
                cands[("주흔작", slot)] = c

    def symbol_candidate(sym):
        lv = sym_level[sym["name"]]
        st = symbol_step(sym, lv, lv + 1, snap.character_class)
        if st is None:
            return None
        stat, force = dict(sym_stat), dict(sym_force)
        for k, v in st["stat_gain"].items():
            stat[k] = stat.get(k, 0.0) + v
        for k, v in st["force_gain"].items():
            force[k] = force.get(k, 0) + v
        d = (index_of(raw, stat, force, levels={sym["region"]: lv + 1}) / index_of() - 1) * 100
        if d <= 0 or st["meso"] <= 0:
            return None
        return {"slot": "심볼", "path": "심볼", "name": sym["name"], "kind": sym["kind"], "region": sym["region"],
                "from_level": lv, "to_level": lv + 1, "cost": float(st["meso"]), "delta_pct": d,
                "per_100m": d / (st["meso"] / 1e8), **st, "_sym": sym}

    for sym in snap.symbol_items:
        c = symbol_candidate(sym)
        if c:
            cands[("심볼", sym["name"])] = c

    def refresh(p):
        """후보를 지금 상태 기준으로 다시 잰다(2026-10-17: 처음 상태 실딜을 그대로 곱해 '도달'을 거짓으로 보였다).
        다른 단계가 같은 칸(보공·주스탯%)을 먼저 채우면 효과가 줄어든다 — 없으면 None."""
        if p["path"] == "스타포스":
            return sf_candidate(p["slot"])
        if p["path"] == "구매":
            return buy_candidate(p["slot"])
        if p["path"] == "심볼":
            return symbol_candidate(p["_sym"])
        if p["path"] == "리턴작":
            return chaos_candidate(p["slot"])
        if p["path"] == "주흔작":
            return trace_candidate(p["slot"])
        if p["path"] == "큐브":
            new = SWAP[p["kind"]](raw[p["slot"]], p["target"], snap.level)
            if keep_crit and new.stats.cr < raw[p["slot"]].stats.cr:
                return None
            if owned_start:                               # 가진 큐브가 줄었으면 비용이 바뀐다 — 남은 개수로 다시 센다
                again = owned_cost(p)
                if again is None or again[0] <= 0:
                    return None
                p = {**p, "cost": again[0], "owned_used": {n: u for n, u in again[1].items() if u > 1e-9}, "_owned_full": again[2]}
            d = (index_of({**raw, p["slot"]: new}) / index_of() - 1) * 100
            return {**p, "delta_pct": d, "per_100m": d / (p["cost"] / 1e8), "_item": new}
        if p["path"] == "HEXA 스탯 종류":                 # '지금 레벨·종류 그대로'에서 잰 배치라, 초기화·강화 계속을 이미 골랐으면 쓰지 않는다
            if out["hexa_stat"]:
                return None
            d = (index_of(hx={k: hexa[k] + p["_hextra"][k] for k in ("pct", "nopct")}) / index_of() - 1) * 100
            return {**p, "delta_pct": d, "per_100m": d / (p["cost"] / 1e8)}
        if p["path"] == "HEXA 스탯":
            ex = p.get("_hextra") or hexa_extra(p)
            if ex is not None:
                hx = {k: hexa[k] + ex[k] for k in ("pct", "nopct")}
                d = (index_of(hx=hx) / index_of() - 1) * 100
                return {**p, "delta_pct": d, "per_100m": d / (p["cost"] / 1e8), "_hextra": ex}
        if p["path"] == "HEXA 코어":                      # 스킬 최종뎀이라 스탯과 독립 — 솔 에르다 한도만 다시 본다
            return core_candidate(p["name"])
        return p  # '강화 계속'은 그대로

    step_no, fresh = 0, {}  # fresh[key] = 그 후보를 마지막으로 다시 잰 단계 번호
    guard = 0
    while step_no < max_steps and cands and true_mult() < need and guard < max_steps * 200:
        guard += 1
        # prefer: 이 후보를 효율 순서와 상관없이 먼저 한다(예산 모드에서 '큰 한 단계를 먼저'와 견주려고 — 2026-12-01)
        key = prefer if prefer in cands else max(cands, key=lambda k: cands[k]["per_100m"])
        if fresh.get(key) != step_no:  # 이번 단계에 아직 안 쟀으면 다시 재고, 순위가 바뀌면 다음 후보를 본다(지연 탐욕)
            p = refresh(cands[key])
            if p is None or p["delta_pct"] <= 0:
                cands.pop(key)
                continue
            cands[key], fresh[key] = p, step_no
            continue
        p = cands.pop(key)
        if key == prefer:
            prefer = None
        if budget is not None and out["total_cost"] + p["cost"] > budget:  # 남은 돈으로 못 산다 → 건너뛰고 다음 효율 후보
            if p["path"] == "스타포스":                      # 남은 돈 안의 더 가까운 목표가 있으면 그걸로 다시 후보에 둔다
                c = sf_candidate(p["slot"])
                if c and c["to_star"] != p["to_star"]:
                    cands[key] = c
                    continue
            if p["path"] == "리턴작":                        # 남은 돈 안의 더 낮은 목표(공/마 3 이상 등)가 있으면 그걸로
                c = chaos_candidate(p["slot"])
                if c and c["target"] != p["target"]:
                    cands[key] = c
                    continue
            if out["skipped_first"] is None:
                out["skipped_first"] = {k: v for k, v in p.items() if not k.startswith("_")}
                out["skipped_key"] = key
            continue
        step_no += 1
        if p["path"] in ("스타포스", "큐브", "리턴작", "주흔작", "구매"):
            raw[p["slot"]] = p["_item"]
            out["changed"][p["slot"]] = p["_item"]
            if p["path"] == "구매":                           # 산 템이 됐다 — 지금 템 기준 큐브·추옵·주문서 후보는 뺀다
                for k in [k for k in cands if k[0] in SLOT_KEYS and k[1] == p["slot"]]:
                    cands.pop(k)
                chaos_done.add(p["slot"])
                # 산 부위도 더 센 매물을 '그 대신' 다시 살 수 있다(2026-12-08 사용자: 앱솔 뚝 같은 걸 끼는 걸 보니 세팅을 안 보는 것 같다 —
                # 억당이 좋은 18성 앱솔 모자 8억을 먼저 사면, 목표가 커져 17성 에테르넬 모자(세트 유지)가 나아져도 막혀 있었다)
                scroll_hist.pop(p["slot"], None)
                for k in [k for k in cube_spent if k[0] == p["slot"]]:
                    cube_spent.pop(k)
                for k in [k for k in slot_owned if k[0] == p["slot"]]:   # 그 부위에 쓴 가진 큐브는 쓰지 않은 게 된다 — 돌려놓는다
                    for n, u in slot_owned.pop(k).items():
                        pl.owned[n] = pl.owned.get(n, 0.0) + u
                        out["owned_used"][n] = out["owned_used"].get(n, 0.0) - u
                    cube_tiers.clear()
                slot_spent[p["slot"]] = p["price"]                # 그 부위에 쓴 메소 = 산 값(앞 강화는 이 구매가 대신했다)
                fixed[0] /= flame_mult.pop(p["slot"], 1.0)    # 그 부위 추옵은 산 템 추옵으로 바뀐다(산 템 실딜에 이미 들어 있다)
                c = buy_candidate(p["slot"])                  # 더 센 매물이 있으면 다시 후보로(그 대신)
                if c:
                    cands[("구매", p["slot"])] = c
            else:
                slot_spent[p["slot"]] = slot_spent.get(p["slot"], 0.0) + p["cost"]
            if p["path"] in ("리턴작", "주흔작"):              # 부위마다 주문서 계획은 하나
                chaos_done.add(p["slot"])
                cands.pop(("리턴작", p["slot"]), None)
                cands.pop(("주흔작", p["slot"]), None)
                if rescroll:                                   # 이 계획 대신 더 센 계획(더 드는 만큼)을 다시 후보로
                    b, new = p["_base"], p["_item"]
                    keys = set(b.stats.flat) | set(new.stats.flat)
                    scroll_hist[p["slot"]] = {"diff": {k: new.stats.flat.get(k, 0.0) - b.stats.flat.get(k, 0.0) for k in keys},
                                              "left": b.scroll_left, "cost": p["_total"]}
                    for k, c in ((("리턴작", p["slot"]), chaos_candidate(p["slot"]) if chaos else None),
                                 (("주흔작", p["slot"]), trace_candidate(p["slot"]))):
                        if c:
                            cands[k] = c
            if p["path"] == "큐브" and owned_start:       # 쓴 가진 큐브를 빼고, 다른 부위 후보는 남은 개수로 다시 잰다(refresh)
                for n, u in (p.get("owned_used") or {}).items():
                    pl.owned[n] = max(0.0, pl.owned.get(n, 0.0) - u)
                    out["owned_used"][n] = out["owned_used"].get(n, 0.0) + u
                slot_owned[(p["slot"], p["kind"])] = p.get("_owned_full") or {}
                cube_tiers.clear()
            if p["path"] == "큐브" and recube:
                c = cube_up_candidate(p)
                if c:
                    cands[("큐브", p["slot"], p["kind"])] = c
        elif p["path"] == "HEXA 스탯 종류":
            out["hexa_type_extra"] = p["_hextra"]           # 고른 배치의 스탯 변화(처음 대비) — 다시 재거나 변화량을 복사할 때 쓴다
            for k in ("pct", "nopct"):
                hexa[k] = hexa[k] + p["_hextra"][k]
            for key in [k for k in cands if k[0] == "HEXA 스탯"]:   # 종류를 바꾼 뒤의 초기화·강화 계속은 잰 적이 없다 — 같이 넣지 않는다
                cands.pop(key)
        elif p["path"] == "HEXA 스탯":
            out["hexa_stat"][p["core"]] = p.get("target_level")
            if p.get("_hextra") is not None:
                for k in ("pct", "nopct"):
                    hexa[k] = hexa[k] + p["_hextra"][k]
            else:
                fixed[0] *= 1 + p["delta_pct"] / 100
        elif p["path"] == "HEXA 코어":
            fixed[0] *= 1 + p["delta_pct"] / 100
            c, e = ladders[p["name"]], p["_cum"]
            c.update(level=p["to_level"], gain=e["delta_pct"], cost=e["cost"], erda=e["erda"], fragments=e["fragments"])
            erda_used[0] += p["erda"]
            out["erda_used"] = erda_used[0]
            nxt = core_candidate(p["name"])
            if nxt:
                cands[key] = nxt
        elif p["path"] == "추옵":
            fixed[0] *= 1 + p["delta_pct"] / 100
            # 추옵은 배율이라 사면 나눠서 되돌린다 — 예전엔 추옵 한 부위를 사지 못하게 해서 1686만 추옵 하나가 18성 매물을 막았다(2026-12-08)
            flame_mult[p["slot"]] = flame_mult.get(p["slot"], 1.0) * (1 + p["delta_pct"] / 100)
            slot_spent[p["slot"]] = slot_spent.get(p["slot"], 0.0) + p["cost"]
        elif p["path"] == "심볼":  # 같은 심볼의 다음 1레벨(지금까지 오른 스탯 기준으로 다시)
            sym = p["_sym"]
            sym_level[sym["name"]] = p["to_level"]
            out["symbols"][sym["name"]] = p["to_level"]
            for k, v in p["stat_gain"].items():
                sym_stat[k] = sym_stat.get(k, 0.0) + v
            for k, v in p["force_gain"].items():
                sym_force[k] = sym_force.get(k, 0) + v
            c = symbol_candidate(sym)
            if c:
                cands[("심볼", sym["name"])] = c
        out["total_cost"] += p["cost"]                  # 다음 스타포스 후보가 남은 돈을 보도록 먼저 더한다
        if p["path"] in ("스타포스", "큐브", "리턴작", "주흔작", "구매"):  # 이 부위의 다음 목표(지금 상태 기준으로 다시)
            c = sf_candidate(p["slot"])
            if c:
                cands[("스타포스", p["slot"])] = c
            else:
                cands.pop(("스타포스", p["slot"]), None)
        # 같은 부위에 메소를 쓰면 '그 대신' 구매가 싸져 억당이 오른다 — 지연 탐욕은 값이 내려가기만 한다고 보므로 여기서 다시 잰다(2026-12-09 검토)
        if p["path"] in ("스타포스", "큐브", "리턴작", "주흔작", "추옵") and p.get("slot") in buy_pool:
            c = buy_candidate(p["slot"])
            if c:
                cands[("구매", p["slot"])] = c
            else:
                cands.pop(("구매", p["slot"]), None)
        mult = true_mult()
        step = {k: v for k, v in p.items() if not k.startswith("_")}
        step.update({"ratio_after": current_ratio * mult, "multiplier": mult, "total_cost": out["total_cost"]})
        out["steps"].append(step)
    out["final_ratio"] = current_ratio * true_mult()
    out["metrics"] = _metrics(snap, setting, catalog, report_boss or boss, metric, pl, index_of, raw0, region_levels,
                              fixed[0], flame_mult,
                              any(x["path"] == "HEXA 스탯" and x.get("target_level") is None for x in out["steps"]))
    out["reached"] = out["final_ratio"] >= target_ratio
    out["stopped_at_max_steps"] = step_no >= max_steps and not out["reached"]  # 불가능이 아니라 단계 상한에서 멈춤
    return out


def _metrics(snap, setting, catalog, report_boss, metric, pl, index_of, raw0, region_levels, fixed, flame_mult,
             hexa_continue: bool) -> dict:
    """계획이 끝난 상태를 보스 실딜·전투력 두 지표로 다시 잰다(2026-12-09 사용자: 전투력으로 묻든 실딜로 묻든 환산주스탯으로 묻든
    일관된 답이 나와야 한다). 같은 캐릭터 안의 비율이라 직업 상수(무기 상수·넥슨 직업 배율)는 나눗셈으로 지워진다.
    - 실딜: report_boss(전투력 목표면 방어율 0 보스로 세팅을 골라도 실딜은 대화 보스 기준) 평가기로 처음 → 끝 상태.
      상태로 못 나타내는 배율 — 실딜 목표면 fixed 전체(추옵·HEXA 코어·HEXA 스탯 '강화 계속'), 전투력 목표면 추옵만(그 계획엔 코어·강화 계속이 없다)
    - 전투력: 넥슨 전투력 공식(formula.combat_power_index) 처음 → 끝 × 추옵 배율. HEXA 코어(스킬 최종뎀)는 전투력에 안 잡히고,
      HEXA 스탯 '강화 계속'은 분포 평균 실딜 배율이라 전투력으로 다시 잴 수 없어 뺀다(approx_power에 표시)
    추옵 배율은 계획 지표로 잰 값을 다른 지표에도 쓴다 — 추옵은 스탯·공격력·보공·데미지라 두 지표에서 거의 같은 비율이다."""
    from engine.stats.evaluate import Evaluator
    start = {"items": raw0, "stat": {}, "force": {}, "hx": {"pct": StatBlock(), "nopct": StatBlock()},
             "levels": {sym["region"]: sym["level"] for sym in snap.symbol_items}}
    flames = 1.0
    for v in flame_mult.values():
        flames *= v
    ev = Evaluator(snap, setting, report_boss, catalog) if report_boss is not pl.ev.boss else pl.ev
    boss_mult = index_of(measure=ev.index) / index_of(**start, measure=ev.index) * (fixed if metric == "boss" else flames)
    power_mult = index_of(measure=pl.ev.power) / index_of(**start, measure=pl.ev.power) * (fixed if metric == "power" else flames)
    return {"boss_mult": boss_mult, "power_mult": power_mult, "boss_defense": report_boss.defense, "boss_name": report_boss.name,
            "approx_power": metric == "boss" and hexa_continue}
