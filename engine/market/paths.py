"""업그레이드 경로 비교: 구매(관측 매물) · 직작(관측 매물을 베이스로 사서 큐브) · 지금 템 큐브를 억당 실딜로 정렬한다.

- 구매: 매물을 그대로 끼운 실딜. 세트 개수는 템 이름으로 다시 센다(세트가 깨지거나 맞춰지는 효과가 실딜에 들어간다).
  다른 월드 매물은 메이플포인트 수수료 10%를 더한다.
- 직작: 매물 가격 + 매물의 지금 등급에서 로드맵 단계까지 메소 재설정 평균 비용. 스타포스는 매물 그대로 본다.
- 큐브: 지금 템에 메소 재설정(로드맵의 cube_cost).
- 스타포스: 지금 템을 목표 성까지(성별 스탯 표 engine/enhance/starforce_stats.py). 비용은 메소 기대값만이고 파괴 시 스페어 비용은
  빼고 평균 파괴 횟수(expected_destroys)를 따로 준다.
- 추옵: 지금 템 추옵을 환생의 불꽃·메소 재설정으로 다시 굴려 목표 점수 이상이 나올 때까지(engine/enhance/flame.py).
  점수 = 추옵 줄이 주는 실딜(%), 키마다 실딜 기울기를 재서 더한 선형 근사. 비용 = 1개 값 ÷ 목표 이상 확률,
  실딜 = 목표 이상에서 멈췄을 때 평균 점수 − 지금 추옵 점수. 보스 장비로 확인되는 템만.
- 심볼: 아케인·어센틱 심볼을 다음 레벨부터 최대 레벨까지 — 비용은 강화 메소, 필요 심볼 개수는 따로(engine/market/symbol_paths.py).
가격이 없거나 총 옵션을 모르는 매물은 실딜을 계산할 수 없어 뺀다.
"""
import copy
import dataclasses
import json

from engine.enhance import flame
from engine.enhance.starforce import expected_totals as sf_expected_totals
from engine.enhance.starforce import max_star as sf_max_star
from engine.enhance.starforce_stats import eligible
from engine.enhance.starforce_stats import gain as sf_gain
from engine.market.cube_value import expected_cost
from engine.market.events import Events
from engine.market.hexa_core_paths import core_paths, shares_for
from engine.market.hexa_paths import hexa_stat_paths
from engine.market.symbol_paths import symbol_paths
from engine.market.listing import item_from_input
from engine.market.secondary import secondary_fits, types_for
from engine.market.recommend import KINDS, MIN_GAIN, SKIP_SLOTS, SWAP, UNTRADEABLE_SECONDARY_JOBS, _part, _Planner, _valued, roadmap
from engine.stats.jobs import job_profile
from engine.stats.metrics import BossProfile
from engine.options import StatLine
from engine.stats.sets import SetCatalog, count_sets
from engine.stats.snapshot import CharacterSnapshot, Item, Setting

EQUIP_SLOTS = ("무기", "보조무기", "엠블렘", "모자", "상의", "하의", "신발", "장갑", "망토", "어깨장식", "얼굴장식", "눈장식", "귀고리",
               "벨트", "펜던트", "펜던트2", "반지1", "반지2", "반지3", "반지4", "포켓 아이템", "기계 심장", "뱃지", "훈장")
# 빈 칸에 매물을 끼워 볼 수 없는 부위: 무기·엠블렘은 직업이 낄 수 있는 종류인지 지금 템 없이는 확인할 수 없다.
# 보조무기는 직업별 종류 표(secondary.types_for)가 있는 직업만 아래에서 따로 넣는다
NO_FILL = {"무기", "보조무기", "엠블렘"}


def empty_slots_of(worn) -> list[str]:
    """비어 있는 장비 칸. 한벌옷이면 하의는 빈 칸이 아니다."""
    top = worn.get("상의")
    overall = top is not None and "한벌" in (getattr(top, "part", "") or "")
    return [s for s in EQUIP_SLOTS if s not in worn and not (s == "하의" and overall)]


SLOTS_BY_CATEGORY = {"반지": ("반지1", "반지2", "반지3", "반지4"), "펜던트": ("펜던트", "펜던트2")}
# 직업 전용 방어구 이름의 직업 단어(에테르넬 메이지햇·아케인셰이드 나이트슈즈…) — 다른 직업 방어구 매물로 그 칸을 바꾸라고 하지 않는다(2026-12-07)
CLASS_WORDS = {"나이트": "전사", "메이지": "마법사", "아처": "궁수", "시프": "도적", "파이렛": "해적",       # 에테르넬·아케인셰이드·앱솔랩스
               "워리어": "전사", "던위치": "마법사", "레인져": "궁수", "어새신": "도적", "원더러": "해적"}  # 루타비스(하이네스·이글아이·트릭스터)
# 방어구는 그림이 같고 이름의 직업 단어만 다르다(2026-12-07 사용자) — 이름으로 직업을 가른다


def job_fits(name: str | None, branches) -> bool:
    """이름에 직업 단어가 있으면 그 직업군만. 없으면(장신구 등) 누구나."""
    need = {b for w, b in CLASS_WORDS.items() if w in (name or "")}
    return not need or bool(need & set(branches))


CRAFT_BASES = 3  # 직작(사서 큐브로 잠재를 맞추기)은 같은 이름·같은 성 매물 중 싼 것 몇 개만 — 잠재를 갈아엎으니 베이스는 싼 게 답이고,
# 판매 완료 시세(수천 건, 2026-12-07)에서 매물마다 등급별 실딜을 다 재면 경로 비교가 30초를 넘는다


def _listings(observed: list[dict], branches) -> tuple[list[dict], set[int]]:
    """경로 비교에 쓸 매물: 가격·합계가 있고 그 직업이 낄 수 있는 것. 이름·성·잠재·에디·합계·다른 월드가 모두 같은 매물은
    가장 싼 하나만(같은 템이 여러 번 팔린 것). 판매 중 매물은 판매 완료와 따로 센다 — 살 수 있는 건 판매 중뿐이다. craft_ok = 직작을 잴 매물(id) — 같은 부위·이름·성에서 싼 CRAFT_BASES개."""
    cheapest: dict[str, dict] = {}
    for obs in observed:
        # base_known: 기본 옵션이 아예 없는 것으로 실측된 보조무기(카르트·마법 화살·오브 — engine/data/secondary_bases.json)는 합계가 비어도 쓴다
        if not obs.get("price") or not (obs.get("total") or obs.get("base_known")) or not job_fits(obs.get("name"), branches):
            continue
        key = json.dumps([obs.get("category"), obs.get("name"), obs.get("starforce") or 0, sorted(obs.get("potential_lines") or []),
                          sorted(obs.get("additional") or []), obs.get("total"), bool(obs.get("other_world")), bool(obs.get("sold")),
                          obs.get("special_ring_level"), obs.get("equip_type")], ensure_ascii=False, sort_keys=True)
        if key not in cheapest or obs["price"] < cheapest[key]["price"]:
            cheapest[key] = obs
    rows = list(cheapest.values())
    groups: dict[tuple, list[dict]] = {}
    for obs in rows:
        groups.setdefault((obs.get("category"), obs.get("name"), obs.get("starforce") or 0), []).append(obs)
    craft_ok = {id(o) for g in groups.values() for o in sorted(g, key=lambda o: o["price"])[:CRAFT_BASES]}
    return rows, craft_ok


OTHER_WORLD_FEE = 0.10  # 다른 월드 매물 구매 시 가격의 10% 메이플포인트 (maple-auction-mcp 응답 설명)


def listing_item(slot: str, row: dict, level: int) -> Item:
    """관측 매물 → 잠재·에디를 갈아 끼울 수 있는 Item."""
    base = item_from_input(slot, row.get("part") or row["category"], row.get("name") or "?", row.get("total") or {},
                           [], level, row.get("starforce") or 0)
    it = Item(slot=slot, part=base.part, name=base.name, starforce=base.starforce, stats=base.stats,
              core=base.stats, level=row.get("level") or 0,
              potential_grade=row.get("potential_grade"), additional_grade=row.get("additional_grade"))
    it = SWAP["잠재"](it, list(row.get("potential_lines") or []), level)
    return SWAP["에디"](it, list(row.get("additional") or []), level)


def starforceable(it: Item, starred_names: set) -> Item:
    """매물 템에 스타포스 계산에 필요한 칸을 채운다(2026-12-10). 매물은 합계 옵션뿐이라 전에는 산 템의 스타포스를 잴 수 없었다.
    - 스탯이 오르는 칸: 직업 장비(이름의 시프·나이트…)는 그 직업군 두 스탯, 공용 장비는 네 스탯. 직업 장비가 16성부터 받는
      직업군 밖 스탯은 매물의 기본 옵션을 몰라 세지 않는다(낮게 잡은 값 — 화면에 적는다). 공격력·마력은 성별 표 그대로.
    - 지금 성의 스타포스 옵션은 같은 표의 누적값으로 둔다(실측 옵션이 표와 일치 — tests/test_starforce_stats.py).
    - 0성 매물은 같은 이름이 1성 이상으로 팔린 기록이 있을 때만 강화할 수 있다고 본다(강화가 안 되는 템을 올리지 않게).
    무기·장갑·반지 0성은 계산하지 않는다(스타포스 표가 주문서 공격력·직업 공격 종류를 요구한다)."""
    from engine.enhance.starforce_stats import CLASS_STATS as _CLASS_STATS, STATS, _kind, cumulative
    if _kind(it) != "방어구" or not it.level or (it.starforce == 0 and it.name not in starred_names):
        return it
    pair = next((p for word, p in _CLASS_STATS if word in (it.name or "")), None) or STATS
    probe = dataclasses.replace(it, sf_stat_keys=(pair, pair), upgrade_slots=max(it.upgrade_slots, 1))
    now = cumulative(probe, it.starforce)
    if now is None:
        return it
    option = {k: now["STAT"] for k in pair if now["STAT"]} | {k: now[k] for k in ("ATK", "MATK") if now.get(k)}
    return dataclasses.replace(probe, sf_option=option)


class _Paths:
    def __init__(self, pl: _Planner, catalog: SetCatalog):
        self.pl, self.catalog = pl, catalog
        self.branches = job_profile(pl.snap.character_class).branches
        self.before = count_sets(pl.items.values(), self.branches, catalog)

    def delta(self, slot: str, item: Item) -> tuple[float, list[dict]]:
        trial = dict(self.pl.items)
        trial[slot] = _valued(item, self.pl.mains, self.pl.per_sec)
        after = count_sets(trial.values(), self.branches, self.catalog)
        change = [{"set": k, "before": self.before.get(k, 0), "after": after.get(k, 0)}
                  for k in sorted(set(self.before) | set(after)) if self.before.get(k, 0) != after.get(k, 0)]
        return (self.pl.ev.index(trial) / self.pl.base - 1) * 100, change


def _entry(slot, path, cost, delta, **kw) -> dict:
    return {"slot": slot, "path": path, "cost": cost, "delta_pct": delta, "per_100m": delta / (cost / 1e8), **kw}


SF_TARGETS = tuple(range(17, 31))  # 목표 성 후보(지금 성보다 높고 최대 성 이하만). 2026-11-29: 25성까지만 보던 것을 30성까지 — 26성 이상 유저에게 할 강화가 없었다
SF_PER_SLOT = 2  # 부위마다 억당 효율 상위 목표 성만(목록이 스타포스로 넘치지 않게)


def _starforce_paths(pl, px, events: Events) -> list[dict]:
    """지금 템을 목표 성까지 강화: 실딜은 성별 스탯 표(engine/enhance/starforce_stats.py), 비용은 메소 기대값
    (engine/enhance/starforce.py, 이벤트·파괴 방지 없음, 파괴 시 스페어·복구 비용 제외)."""
    out = []
    for slot, it in pl.raw.items():
        if not eligible(it):
            continue
        cap = sf_max_star(it.level)
        mine = []
        for target in (t for t in SF_TARGETS if it.starforce < t <= cap):
            g = sf_gain(it, target)
            if not g:
                continue
            stats = copy.deepcopy(it.stats)
            core = copy.deepcopy(it.core) if it.core is not None else None
            for k, v in g.items():
                stats.flat[k] = stats.flat.get(k, 0.0) + v
                if core is not None:
                    core.flat[k] = core.flat.get(k, 0.0) + v
            new = dataclasses.replace(it, starforce=target, stats=stats, core=core)
            d, change = px.delta(slot, new)
            # 평균 메소(강화 + 흔적 복구 메소), 평균 파괴·스페어 소모. 스페어 값을 주면 비용에 '스페어 × 값'도 더한다
            t = sf_expected_totals(it.level, it.starforce, target, events.starforce(), events.spare_for(slot))
            if d >= MIN_GAIN and t["cost"] > 0:
                mine.append(_entry(slot, "스타포스", t["cost"], d, kind=None, name=it.name, from_star=it.starforce,
                                   to_star=target, gain=g, expected_destroys=t["destroys"], expected_spares=t["spares"],
                                   meso=t["meso"], spare_price=events.spare_for(slot), set_change=change))
        out += sorted(mine, key=lambda p: p["per_100m"], reverse=True)[:SF_PER_SLOT]
    return out


FLAME_PER_SLOT = 2  # 부위마다 억당 상위 목표만
FLAME_TAILS = (0.5, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.001)  # 목표 점수 후보: 한 번에 이 확률 안쪽으로 나오는 점수


def _bump(it: Item, key: str, percent: bool, value: float) -> Item:
    stats = copy.deepcopy(it.stats)
    stats.add(StatLine(key, value, percent))
    core = None
    if it.core is not None:
        core = copy.deepcopy(it.core)
        core.add(StatLine(key, value, percent))
    return dataclasses.replace(it, stats=stats, core=core)


def _flame_weights(px, slot: str, it: Item, weapon: bool) -> dict:
    """추옵 키마다 실딜 기울기(%/1): 그 키가 5단계 한 줄에서 갖는 크기만큼 더해 잰다."""
    steps: dict = {}
    for o in flame.options(weapon, it.level):
        for k, v in flame.line_value(o, 5, it.level, weapon, it.base_attack).items():
            steps[k] = max(steps.get(k, 0), v)
    for k, v in it.add_option.items():
        steps.setdefault(k, v)
    out = {}
    for (key, pct), step in steps.items():
        if step > 0:
            out[(key, pct)] = max(0.0, px.delta(slot, _bump(it, key, pct, step))[0] / step)
    return out


def _flame_paths(pl, px, catalog, events: Events) -> list[dict]:
    prices = [(flame.MESO_RESET, float(flame.MESO_RESET_COST))] + list(events.flame_prices)
    out = []
    for slot, it in pl.raw.items():
        if (not it.add_option or not it.level or slot in SKIP_SLOTS or flame.no_flame_part(_part(slot))
                or not flame.is_boss_item(it.name, it.part, catalog)):
            continue
        weapon = _part(slot) == "무기"
        w = _flame_weights(px, slot, it, weapon)
        current = sum(w.get(k, 0.0) * v for k, v in it.add_option.items())
        main_w = max((w.get((k, False), 0.0) for k in ("STR", "DEX", "INT", "LUK", "HP")), default=0.0)

        def score_of(o, it=it, w=w, weapon=weapon):
            return {s: sum(w.get(k, 0.0) * v for k, v in flame.line_value(o, s, it.level, weapon, it.base_attack).items())
                    for s in range(3, 8)}

        mine = []
        for name, price in prices:
            dist = flame.score_distribution(name, weapon, it.level, True, score_of)
            ordered = sorted(dist, reverse=True)
            targets, acc = set(), 0.0
            tails = sorted(FLAME_TAILS)
            for s in ordered:  # 높은 점수부터 누적 — 누적 확률이 후보 확률에 처음 닿는 점수
                acc += dist[s]
                while tails and acc >= tails[0]:
                    targets.add(s)
                    tails.pop(0)
            better = [s for s in ordered if s > current + 1e-9]
            if better:
                targets.add(min(better))  # 지금보다 좋아질 때까지
            for t in sorted(targets):
                if t <= current + 1e-9:
                    continue
                st = flame.target_stats(dist, t)
                d = st["mean_score"] - current
                if st["probability"] <= 0 or d < MIN_GAIN:
                    continue
                tries = 1 / st["probability"]
                mine.append(_entry(slot, "추옵", price * tries, d, kind=None, name=it.name, flame=name,
                                   price_each=price, expected_tries=tries, reach_probability=st["probability"],
                                   target_score=t, mean_score=st["mean_score"], current_score=current,
                                   target_main=t / main_w if main_w else None,
                                   current_main=current / main_w if main_w else None, set_change=[]))
        out += sorted(mine, key=lambda p: p["per_100m"], reverse=True)[:FLAME_PER_SLOT]
    return out


def balanced(paths: list[dict], per_path: int) -> list[dict]:
    """경로 종류(구매·직작·큐브·스타포스)마다 억당 상위 per_path개씩 모아 다시 억당 순으로(한 종류가 목록을 다 채우지 않게)."""
    count: dict[str, int] = {}
    keep = []
    for p in sorted(paths, key=lambda p: p["per_100m"], reverse=True):
        if count.get(p["path"], 0) < per_path:
            count[p["path"]] = count.get(p["path"], 0) + 1
            keep.append(p)
    return keep


def upgrade_paths(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog,
                  observed: list[dict] | None = None, cooldown_main_pct: float | None = None,
                  events: Events | None = None, keep_items: bool = False) -> dict:
    """keep_items: 구매 경로에 끼울 템(_item)을 붙인다 — 목표·예산 계획(engine/market/target_roadmap.py)이 구매 단계를 쌓을 때 쓴다.
    화면·API로 내보내는 결과에는 붙이지 않는다(Item은 JSON이 아니다)."""
    events = events or Events()
    pl = _Planner(snap, setting, boss, catalog, cooldown_main_pct, events.miracle)
    rm = roadmap(snap, setting, boss, catalog, cooldown_main_pct, observed, planner=pl)
    px = _Paths(pl, catalog)
    out = []
    for slot, row in rm.items():  # 지금 템에 큐브
        for kind in KINDS:
            for t in row[kind]:
                if t["cube_cost"] and t["delta_pct"] >= MIN_GAIN:
                    out.append(_entry(slot, "큐브", t["cube_cost"], t["delta_pct"], kind=kind, name=row["name"],
                                      grade=t["grade"], lines_good=t["lines_good"], target=t["target"],
                                      cube_cost=t["cube_cost"], reach_probability=t["reach_probability"],
                                      set_change=[], **({"from_blank": True} if t.get("from_blank") else {})))
    out += _starforce_paths(pl, px, events)  # 지금 템 스타포스 강화
    out += _flame_paths(pl, px, catalog, events)  # 지금 템 추옵 재설정(메소 재설정 + 가격을 넣은 불꽃)
    out += hexa_stat_paths(pl, events.fragment_price, events.hexa_sunday)  # HEXA 스탯(조각 시세가 있을 때)
    # 직업 기준값은 상위 랭커 기록이라 내 코어 레벨에 맞춘다(2026-11-29 — 추천 조합과 같은 지분·같은 숫자. engine/market/hexa_core_paths.shares_at)
    shares, source = shares_for(snap, boss.defense)
    out += core_paths(snap, shares, events.fragment_price, boss.defense, source)  # HEXA 스킬 코어
    out += symbol_paths(pl)  # 아케인·어센틱 심볼(다음 레벨부터 최대 레벨까지, 강화 메소)
    branches = job_profile(snap.character_class).branches
    listings, craft_ok = _listings(observed or [], branches)
    starred = {o.get("name") for o in listings if o.get("starforce")}
    # 빈 칸(2026-12-10 사용자: '둘다 만들어'): 비어 있는 칸에도 매물을 끼워 본다 — 전에는 낀 템이 있는 칸만 견줘서
    # 칸이 여럿 빈 캐릭터에게 살 것을 알려 주지 못했다. 무기·보조무기·엠블렘은 낄 수 있는 종류를 확인할 수 없어 뺀다
    empty = set(empty_slots_of(pl.raw)) - NO_FILL
    # 보조무기 빈 칸은 직업별 종류 표(engine/market/secondary.py, 2026-12-10)로 맞는 매물만 끼워 본다 — 무기·엠블렘은 여전히 뺀다
    if "보조무기" not in pl.raw and types_for(snap.character_class) and snap.character_class not in UNTRADEABLE_SECONDARY_JOBS:
        empty.add("보조무기")
    bases = []   # 지금은 끼우면 손해지만 사서 강화하면 나을 수 있는 매물(목표·예산 계획의 '사서 강화' 후보 — keep_items일 때만)
    for obs in listings:
        slots = [s for s in SLOTS_BY_CATEGORY.get(obs["category"], (obs["category"],)) if (s in pl.raw or s in empty)
                 and not (_part(s) == "보조무기" and snap.character_class in UNTRADEABLE_SECONDARY_JOBS)]  # 그 직업은 보조무기를 살 수 없다
        # 보조무기는 그 직업이 낄 수 있는 종류로 확인된 매물만(engine/market/secondary.py)
        slots = [s for s in slots if _part(s) != "보조무기" or secondary_fits(
            pl.raw[s].part if s in pl.raw else None, job_profile(snap.character_class).branches, obs.get("equip_type"),
            obs.get("job_groups"), snap.character_class, obs.get("wear_job")) is True]
        # 특수 반지(리스트레인트 등) 스킬 효과는 실딜에 없다 — 일반 반지 매물로 그 칸을 바꾸라고 하지 않는다(2026-10-11)
        if not obs.get("special_ring_level"):
            slots = [s for s in slots if s not in pl.raw or not pl.raw[s].special_ring_level]
        if (obs.get("level") or 0) > snap.level:   # 착용 레벨이 캐릭터 레벨보다 높은 템은 낄 수 없다(2026-12-10 — 전에는 확인하지 않았다)
            slots = []
        if not slots:
            continue
        price = obs["price"] * (1 + OTHER_WORLD_FEE if obs.get("other_world") else 1)
        meta = {"name": obs.get("name"), "sold": bool(obs.get("sold")), "seen_at": obs.get("seen_at"), "source": obs.get("source"),
                "listing": {k: obs.get(k) for k in ("starforce", "potential_lines", "additional", "price")}}
        try:
            built = {s: starforceable(listing_item(s, obs, snap.level), starred) for s in slots}
        except ValueError:
            continue
        scored = {s: px.delta(s, built[s]) for s in slots}
        slot = max(slots, key=lambda s: scored[s][0])
        d, change = scored[slot]
        if d >= MIN_GAIN:
            out.append(_entry(slot, "구매", price, d, kind=None, set_change=change, **meta)
                       | ({"fills_empty": True} if slot in empty else {})
                       | ({"_item": built[slot]} if keep_items else {}))
        if id(obs) not in craft_ok or slot in empty:   # 빈 칸은 견줄 큐브 목표(지금 템 기준 로드맵)가 없다
            continue
        base_item = built[slot]
        level = obs.get("level") or pl.raw[slot].level
        if keep_items and d < MIN_GAIN and eligible(base_item) and base_item.starforce < sf_max_star(base_item.level):
            cubes = []
            for kind in KINDS:
                grade = obs.get("potential_grade") if kind == "잠재" else obs.get("additional_grade")
                for t in rm.get(slot, {}).get(kind, []):
                    cube = expected_cost(kind, level, grade, t["grade"], t["reach_probability"], miracle=events.miracle)
                    if cube:
                        cubes.append({"kind": kind, "grade": t["grade"], "target": t["target"], "lines_good": t["lines_good"],
                                      "cost": cube, "reach_probability": t["reach_probability"]})
            bases.append({"slot": slot, "path": "구매", "cost": price, "_item": base_item, "_cubes": cubes, **meta})
        for kind in KINDS:
            grade = obs.get("potential_grade") if kind == "잠재" else obs.get("additional_grade")
            for t in rm.get(slot, {}).get(kind, []):
                cube = expected_cost(kind, level, grade, t["grade"], t["reach_probability"], miracle=events.miracle)
                if cube is None:
                    continue
                d, change = px.delta(slot, SWAP[kind](base_item, t["target"], snap.level))
                if d >= MIN_GAIN:
                    out.append(_entry(slot, "직작", price + cube, d, kind=kind, grade=t["grade"],
                                      lines_good=t["lines_good"], target=t["target"], base_price=price,
                                      cube_cost=cube, reach_probability=t["reach_probability"], set_change=change,
                                      **meta))
    out.sort(key=lambda p: p["per_100m"], reverse=True)
    best, seen = [], set()
    for p in out:
        if p["slot"] not in seen:
            seen.add(p["slot"])
            best.append(p)
    return {"all": out, "best_by_slot": best} | ({"bases": bases} if keep_items else {})


__all__ = ["upgrade_paths", "listing_item", "_part"]
