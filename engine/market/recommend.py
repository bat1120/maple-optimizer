"""매물 검색 추천과 전체 부위 로드맵.

부위마다 윗잠(잠재)·에디를 등급별 단계(에픽 2줄 → 에픽 3줄 → 유니크 2줄 → … → 레전드리 3줄)로 나눠, 각 단계에서
가장 좋은 '흔한' 조합(줄마다 공식 확률 2% 이상인 옵션 중 단독 기여가 가장 큰 것, 2·3번째 줄은 1번째 줄 수치인
'이탈'을 빼고)의 보스 실딜 상승을 계산한다.
추천 카드는 실딜이 처음 오르는 단계, 즉 '지금보다 한 단계 위'다(2026-10-04 실사용 피드백: 고점 한 번에 추천 X).

- 줄 수치·확률: engine/data/cube_tables.json (공식 큐브 확률표, tools/fetch_cube_tables.py). 201레벨부터 수치 +1.
- 쿨감(스킬 재사용 대기시간 -N초) 줄은 실딜 공식으로 값을 매길 수 없어 유지한다. '쿨감 1초 = 주스탯 N%'를 주거나
  직업 표(원문 주스탯% 또는 원문 최종뎀% → 캐릭터 스펙으로 주스탯% 변환)가 있으면 환산해 넣는다.
- 제네시스·데스티니 무기, 아스트라 보조무기, 미트라 엠블렘, 엔버·카이저·제논의 보조무기는 경매장에서 살 수 없어 검색 추천에서 빼고, 로드맵에 '큐브' 경로로만 보여 준다.
"""
import copy
import dataclasses
import functools
import json
import pathlib
import re
import statistics
from dataclasses import dataclass, field

from engine.enhance.fixed import fixed_reason  # 재설정 불가 템(PC방 도미네이터 등)
from engine.market.cube_value import expected_cost_owned
from engine.options import StatLine, parse_option
from engine.stats.evaluate import Evaluator
from engine.stats.jobs import job_profile
from engine.stats.metrics import BossProfile
from engine.stats.sets import SPECIAL_WEAPON, SetCatalog
from engine.stats.snapshot import CharacterSnapshot, Item, Setting

SKIP_SLOTS = ("훈장", "뱃지", "포켓 아이템", "기계 심장", "예비 특수 반지")
GRADES = ("에픽", "유니크", "레전드리")
KINDS = ("잠재", "에디")
COMMON_MIN_PROB = 2.0  # % — 이보다 드문 줄은 '흔한 조합'에 넣지 않는다
MIN_GAIN = 0.1         # % — 이보다 작은 실딜 상승은 '다음 단계'로 치지 않는다(노이즈 수준 교체 방지)
_COOLDOWN = re.compile(r"^스킬 재사용 대기시간\s*:?\s*-(\d+)초$")
_TABLES = pathlib.Path(__file__).resolve().parents[1] / "data" / "cube_tables.json"


# 빈 템에 잠재를 붙이는 주문서가 띄우는 등급(2026-12-07 사용자: '직작은 에픽 잠재부여 주문서 쓸텐데') — 윗잠은 에픽 잠재능력 부여 주문서로
# 에픽부터, 에디는 에디셔널 잠재능력 부여 주문서로 레어부터. 주문서 값·성공 확률은 공식 수치를 못 찾아 비용에 넣지 않는다(화면에 적는다)
BLANK_START = {"잠재": "에픽", "에디": "레어"}


@dataclass
class Recommendation:
    slot: str
    kind: str                         # 잠재 | 에디
    grade: str
    lines_good: int                   # 유효 줄 수
    target: list[str]
    delta_pct: float
    probability: float                # 이 조합이 한 번에 나올 확률(참고, 공식표 줄 확률의 곱)
    min_starforce: int
    current_name: str
    current: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    route: str = "경매장"


@functools.lru_cache(maxsize=1)
def _tables() -> dict:
    return json.loads(_TABLES.read_text(encoding="utf-8"))["tables"]


def _part(slot: str) -> str:
    return slot.rstrip("0123456789")


def line_tables(kind: str, grade: str, slot: str, level: int) -> list[dict[str, float]] | None:
    """[{옵션: 확률%}] × 3. 레벨 201 이상은 '250' 구간, 그 구간이 없는 부위는 '200' 구간."""
    bands = _tables().get(kind, {}).get(grade, {}).get(_part(slot))
    if not bands:
        return None
    return bands["250"] if level > 200 and "250" in bands else bands["200"]


def cooldown_seconds(it: Item) -> int:
    # 대부분의 템은 쿨감 줄이 없다 — 줄마다 정규식을 돌리기 전에 글자로 먼저 거른다(계획 한 번에 30만 번 불린다, 2026-12-11)
    return sum(int(m[1]) for ls in (it.potentials, it.after) for t in ls if "재사용" in t and (m := _COOLDOWN.match(t.strip())))


def _rebuild(it: Item, potentials: list[str], after: list[str], additional: list[str], level: int) -> Item:
    stats = it.core.copy()   # 잠재를 뺀 스탯(숫자뿐) — deepcopy는 계획 한 번에 4만 번 불려 5초를 썼다(2026-12-11 실측)
    excluded = []
    for t in potentials + after:
        parsed = parse_option(t, level)
        if parsed is None:
            excluded.append(t)
            continue
        for line in parsed:
            stats.add(line)
    # 줄만 바꾸고 스타포스·주문서·추옵 등 나머지는 그대로(2026-10-11: Item을 새로 만들어 sf_option이 사라져 로드맵 스타포스가 끊겼다)
    return dataclasses.replace(it, stats=stats, excluded=excluded, potentials=list(potentials), after=list(after),
                               additional=list(additional))


def _check(it: Item) -> None:
    if it.core is None:
        raise ValueError(f"{it.slot}: 잠재를 바꿀 수 없는 아이템이에요")


def with_potentials(it: Item, lines: list[str], level: int) -> Item:
    """윗잠만 lines로 바꾼 아이템. 에디·소울·기본 옵션은 그대로 둔다."""
    _check(it)
    return _rebuild(it, list(lines), it.after, it.additional, level)


def with_additional(it: Item, lines: list[str], level: int) -> Item:
    """에디만 lines로 바꾼 아이템. 윗잠·소울·기본 옵션은 그대로 둔다."""
    _check(it)
    rest = it.after[len(it.additional):]
    return _rebuild(it, it.potentials, list(lines) + rest, list(lines), level)


SWAP = {"잠재": with_potentials, "에디": with_additional}


_COOLDOWN_DATA = pathlib.Path(__file__).resolve().parents[1] / "data" / "cooldown_value.json"


def cooldown_valuer(character_class: str, manual_pct: float | None, fd_to_main=None):
    """(쿨감 총 초 → 주스탯 % 또는 None, 출처 정보). 직접 입력이 있으면 그 값 × 초.
    없으면 직업 표(출처 원문 숫자, 누적·계단식) — 표에 없는 초수·직업은 None(반영 안 함, 사이를 짐작하지 않는다).
    원문이 최종뎀% 단위면(jobs_final_damage) fd_to_main(최종뎀% → 주스탯%, 캐릭터 스펙으로 계산)이 있을 때만 반영한다."""
    if manual_pct:
        return (lambda s: s * manual_pct), {"kind": "manual", "pct_per_sec": manual_pct}
    data = json.loads(_COOLDOWN_DATA.read_text(encoding="utf-8"))
    e = data["jobs"].get(character_class)
    if e:
        table = {int(k): v for k, v in e["cumulative"].items()}
        return (lambda s: table.get(int(s))), {"kind": "table", "job": character_class, **{k: e[k] for k in ("unit", "source", "date", "basis")},
                                               "cumulative": table}
    f = data.get("jobs_final_damage", {}).get(character_class)
    if f:
        if f.get("per_sec"):
            fd_of = lambda s: round(int(s) * f["per_sec"], 6)  # noqa: E731 — 원문이 '1초당' 값
        else:
            fd_table = {int(k): v for k, v in f["cumulative"].items()}
            fd_of = lambda s: fd_table.get(int(s))  # noqa: E731

        def valuer(s):
            fd = fd_of(s)
            return None if fd is None or fd_to_main is None else round(fd_to_main(fd), 6)
        src = {"kind": "table_fd", "job": character_class,
               **{k: f[k] for k in ("unit", "source", "date", "basis", "quote")}, "stale": bool(f.get("stale"))}
        src.update({"per_sec": f["per_sec"]} if f.get("per_sec") else {"cumulative": {int(k): v for k, v in f["cumulative"].items()}})
        return valuer, src
    r = data["reference_only"].get(character_class)
    if r:
        return (lambda s: None), {"kind": "reference", "job": character_class, **{k: r[k] for k in ("unit", "source", "date", "why_not_applied")}}
    return (lambda s: None), {"kind": "none", "job": character_class}


def _with_main_pct(items: dict, mains, pct: float) -> dict:
    """items 사본 — 첫 아이템에 주스탯 pct%(퍼센트 줄)를 더한다(쿨감 환산 검산·변환용)."""
    out = dict(items)
    slot = next(iter(out))
    it = copy.copy(out[slot])
    it.stats = copy.deepcopy(it.stats)
    for m in ([mains] if isinstance(mains, str) else mains):
        it.stats.add(StatLine(m, pct, True))
    out[slot] = it
    return out


def _valued(it: Item, mains, valuer) -> Item:
    """쿨감 환산: 이 템의 쿨감 초를 주스탯%로 더한 사본(값이 없거나 쿨감이 없으면 그대로).
    mains: 주스탯 하나 또는 여럿(제논은 STR·DEX·LUK 모두). valuer: 초 → % 함수, 또는 예전처럼 1초당 % 숫자."""
    sec = cooldown_seconds(it)
    if not sec or not valuer:
        return it
    pct = valuer(sec) if callable(valuer) else sec * valuer
    if not pct:
        return it
    out = copy.copy(it)
    out.stats = copy.deepcopy(it.stats)
    for m in ([mains] if isinstance(mains, str) else mains):
        out.stats.add(StatLine(m, pct, True))
    return out


class _Planner:
    def __init__(self, snap, setting, boss, catalog, cooldown_main_pct, miracle: bool = False, owned: dict | None = None):
        self.miracle = miracle  # 미라클 타임: 큐브 등급 상승 확률 2배
        # 가진 교환 불가 큐브(골드·실버·브론즈 에디셔널, 2026-12-07) — 이름 → 남은 개수. 계획이 큐브 단계를 고를 때마다 쓴 만큼 줄인다
        self.owned = {k: float(v) for k, v in (owned or {}).items() if v}
        job = job_profile(snap.character_class)
        self.snap, self.main, self.mains = snap, job.mains[0], job.mains
        self.useful = {*job.mains, job.attack, "BOSS", "IED", "CD", "DMG"}  # 제논은 STR·DEX·LUK 모두(2026-10-17)
        self.ev = Evaluator(snap, setting, boss, catalog)
        self.raw = self.ev.base_items()
        self._raw_base, self._fd_cache = self.ev.index(self.raw), {}
        self.per_sec, self.cooldown_source = cooldown_valuer(snap.character_class, cooldown_main_pct, fd_to_main=self.fd_to_main)
        if self.cooldown_source["kind"] == "table_fd":  # 이 캐릭터 기준 주스탯% (안내·검산용)
            secs = sorted(self.cooldown_source["cumulative"]) if "cumulative" in self.cooldown_source else range(1, 6)
            self.cooldown_source["converted"] = {s: round(self.per_sec(s), 2) for s in secs}
        self.items = {s: _valued(it, self.mains, self.per_sec) for s, it in self.raw.items()}
        self.base = self.ev.index(self.items)

    def fd_to_main(self, fd_pct: float) -> float:
        """실딜을 fd_pct%만큼 올리는 주스탯%(이 캐릭터 스펙, 이분 탐색 — 원문 최종뎀%를 주스탯%로 바꿀 때만 쓴다)."""
        if fd_pct not in self._fd_cache:
            target, lo, hi = 1 + fd_pct / 100, 0.0, 400.0
            for _ in range(50):
                mid = (lo + hi) / 2
                if self.ev.index(_with_main_pct(self.raw, self.mains, mid)) / self._raw_base < target:
                    lo = mid
                else:
                    hi = mid
            self._fd_cache[fd_pct] = (lo + hi) / 2
        return self._fd_cache[fd_pct]

    def delta(self, slot: str, kind: str, lines: list[str]) -> float:
        trial = dict(self.items)
        trial[slot] = _valued(SWAP[kind](self.raw[slot], lines, self.snap.level), self.mains, self.per_sec)
        return (self.ev.index(trial) / self.base - 1) * 100

    def delta_both(self, slot: str, potentials: list[str] | None, additional: list[str] | None) -> float:
        """윗잠·에디를 함께 바꾼 실딜(%). None인 쪽은 그대로 둔다."""
        it = self.raw[slot]
        if potentials is not None:
            it = SWAP["잠재"](it, potentials, self.snap.level)
        if additional is not None:
            it = SWAP["에디"](it, additional, self.snap.level)
        trial = dict(self.items)
        trial[slot] = _valued(it, self.mains, self.per_sec)
        return (self.ev.index(trial) / self.base - 1) * 100

    def is_useful(self, option: str) -> bool:
        parsed = parse_option(option, self.snap.level)
        return bool(parsed) and any(line.key in self.useful for line in parsed)

    def tiers(self, slot: str, kind: str, grades: tuple[str, ...] = GRADES, counts: tuple[int, ...] = (2, 3)) -> list[dict]:
        it = self.raw[slot]
        kept = [t for t in it.potentials if _COOLDOWN.match(t.strip())] if kind == "잠재" else []
        single: dict[str, float] = {}
        out = []
        for grade in grades:
            tables = line_tables(kind, grade, slot, it.level)
            if not tables or any(k not in tables[0] for k in kept):  # 쿨감 -2초는 레전드리 1번째 줄에만 있다
                continue
            for n in counts:
                chosen, prob = [], 1.0
                for pos in range(len(kept), min(3, len(kept) + n)):
                    cands = [o for o, p in tables[pos].items() if p >= COMMON_MIN_PROB and self.is_useful(o)
                             and (pos == 0 or o not in tables[0])]
                    if not cands:
                        break
                    for o in cands:
                        if o not in single:
                            single[o] = self.delta(slot, kind, kept + [o])
                    # 앞서 고른 줄을 넣은 상태에서 더 오르는 줄(2026-10-11) — 단독 1등(방무)을 세 줄 다 고르면
                    # 곱연산이라 덜 올라 지금 템보다 못해졌다(레테 보조무기 잠재 추천이 사라짐)
                    marg = {o: self.delta(slot, kind, kept + chosen + [o]) for o in cands} if chosen else single
                    best = max(cands, key=lambda o: marg[o])
                    chosen.append(best)
                    prob *= tables[pos][best] / 100
                if not chosen:
                    continue
                target = kept + chosen
                reach = self.reach(slot, kind, tables, kept, chosen, single)
                cur = it.potential_grade if kind == "잠재" else it.additional_grade
                # 잠재가 없는 템(2026-12-06 사용자: 잠재 없는 건 깡통으로 쓰라는 거야? — 주문서·추옵까지 다 넣어야지): 부여 주문서로 잠재를
                # 붙이고 그 등급부터 큐브(BLANK_START). 주문서 값·성공 확률은 실측이 없어 비용에서 빼고 from_blank로 알린다.
                # 주문서 슬롯이 없는 템(훈장·포켓·뱃지)과 시드링은 잠재를 붙일 수 없다
                blank = cur is None and it.upgrade_slots > 0 and not it.special_ring_level
                if blank:
                    cur = BLANK_START[kind]
                # 잠재 재설정이 안 되는 템(PC방 도미네이터 등)은 큐브 비용이 없다 — 큐브 경로에서 빠진다(2026-10-17)
                cost, used = (None, {}) if fixed_reason(it) else expected_cost_owned(kind, it.level, cur, grade, reach, self.owned,
                                                                                         miracle=self.miracle)
                delta = self.delta(slot, kind, target)
                out.append({"grade": grade, "lines_good": len(chosen), "target": target, "probability": prob,
                            "reach_probability": reach, "delta_pct": delta, "cube_cost": cost,
                            "per_100m": delta / (cost / 1e8) if cost else None} | ({"from_blank": True} if blank else {})
                           | ({"owned_used": used} if used else {}))
        return out

    def reach(self, slot, kind, tables, kept, chosen, single) -> float:
        """재설정 한 번에 이 단계 이상(줄별 단독 기여의 합이 목표 조합 이상)이 나올 확률.
        줄 기여를 더해서 비교하는 근사다 — 실딜은 곱연산이라 정확한 값과 조금 다를 수 있다."""
        key0 = ("__kept__", kind)
        if key0 not in single:
            single[key0] = self.delta(slot, kind, list(kept))
        s0 = single[key0]
        factor = 1.0
        for pos, k in enumerate(kept):
            factor *= tables[pos].get(k, 0.0) / 100
        dists = []
        for pos in range(len(kept), 3):
            dist, mass = [], 0.0
            for o, pr in tables[pos].items():
                if self.is_useful(o):
                    if o not in single:
                        single[o] = self.delta(slot, kind, list(kept) + [o])
                    dist.append((single[o] - s0, pr / 100))
                    mass += pr / 100
            dist.append((0.0, max(0.0, 1 - mass)))
            dists.append(dist)
        goal = sum(single[o] - s0 for o in chosen) - 1e-9
        acc = [(0.0, 1.0)]
        for dist in dists:
            merged: dict[float, float] = {}
            for a, pa in acc:
                for b, pb in dist:
                    key = round(a + b, 9)
                    merged[key] = merged.get(key, 0.0) + pa * pb
            acc = list(merged.items())
        return min(1.0, factor * sum(pr for v, pr in acc if v >= goal))

    def slots(self):
        for slot, it in self.raw.items():
            # 잠재 없는 템도 주문서 칸이 있고 시드링이 아니면 잠재를 붙일 수 있다(2026-12-06, tiers의 from_blank)
            blank_ok = not it.potentials and it.upgrade_slots > 0 and not it.special_ring_level
            if slot in SKIP_SLOTS or it.core is None or not (it.potentials or blank_ok):
                continue
            if not line_tables("잠재", "레전드리", slot, it.level):
                continue
            yield slot, it


@functools.lru_cache(maxsize=50_000)
def _line_stats(line: str, level: int) -> tuple[tuple, ...]:
    """줄 → (스탯, %여부, 값)들. 같은 줄을 시세 줄마다·목표마다 다시 풀지 않게 기억해 둔다(읽기만 하는 값)."""
    m = _COOLDOWN.match(line.strip())
    if m:
        return (("COOLDOWN", False, float(m[1])),)
    return tuple((x.key, x.percent, x.value) for x in parse_option(line, level) or [])


def covers(lines: list[str], target: list[str], level: int) -> bool:
    """매물 줄이 목표 줄을 모두 덮는가: 목표 줄마다 같은 스탯·같은 단위로 수치가 같거나 큰 매물 줄이 하나씩 있어야 한다.
    (올스탯 +9%는 주스탯 +9% 줄을 덮는다.) 실딜과 무관한 목표 줄은 따지지 않는다."""
    have = [_line_stats(x, level) for x in lines]
    used = [False] * len(have)
    need = sorted((_line_stats(t, level) for t in target), key=lambda s: -max((v for *_, v in s), default=0))
    for stats in need:
        if not stats:
            continue
        ok = [i for i, h in enumerate(have) if not used[i]
              and all(any(k == hk and p == hp and hv >= v for hk, hp, hv in h) for k, p, v in stats)]
        if not ok:
            return False
        used[min(ok, key=lambda i: sum(hv for *_, hv in have[i]))] = True
    return True


def _market(observed: list[dict], slot: str, kind: str, it: Item, tier: dict, level: int, branches=(),
            character_class: str | None = None) -> dict | None:
    from engine.market.paths import job_fits  # paths가 이 모듈을 불러 위에서 못 부른다
    from engine.market.secondary import secondary_fits
    key = "potential_lines" if kind == "잠재" else "additional"
    sec = _part(slot) == "보조무기"  # 보조무기는 지금 낀 것과 같은 종류로 확인된 매물만(경로 비교와 같은 규칙, 2026-12-08)
    hits = [r for r in observed
            if r.get("category") == _part(slot) and job_fits(r.get("name"), branches) and (r.get("starforce") or 0) >= it.starforce
            and (not sec or secondary_fits(it.part, tuple(branches), r.get("equip_type"), r.get("job_groups"),
                                           character_class, r.get("wear_job")) is True)
            and covers(r.get(key) or [], tier["target"], level)]
    if not hits:
        return None
    prices = [r["price"] for r in hits]
    seen = [r.get("seen_at") or 0 for r in hits]
    med = statistics.median(prices)
    return {"count": len(prices), "median": med, "min": min(prices), "last_seen": max(seen),
            "per_100m": tier["delta_pct"] / (med / 1e8)}


# 경매장에서 살 수 없는 템 — 근거(2026-10-07 조사):
# - 아스트라 보조무기: 200제 교환 불가(2026-01-15 출시, 공식 '아스트라 보조무기 사양 및 전승 규칙 사전 안내', 2025-12-13)
# - 미트라의 분노 엠블렘: 교환 불가(인벤 2025-12-16 '엔버, 카이저, 제논 보조를 교가로 바꿔주세요' 등 커뮤니티 정리)
# - 보조무기 자체가 교환 불가인 직업: 엔젤릭버스터·카이저·제논(같은 글, 2025-12-16 기준). 레테 등 나머지는 교환 가능
UNTRADEABLE_PREFIX = SPECIAL_WEAPON + ("아스트라", "미트라의 분노")
UNTRADEABLE_SECONDARY_JOBS = ("엔젤릭버스터", "카이저", "제논")


def _route(it: Item, character_class: str = "") -> str:
    """경매장에서 살 수 없는 템은 지금 템에 큐브만."""
    if it.name.startswith(UNTRADEABLE_PREFIX):
        return "큐브"
    if _part(it.slot) == "보조무기" and character_class in UNTRADEABLE_SECONDARY_JOBS:
        return "큐브"
    return "경매장"


def roadmap(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog,
            cooldown_main_pct: float | None = None, observed: list[dict] | None = None, planner=None,
            miracle: bool = False) -> dict:
    """부위 → {name, starforce, route, current, 잠재/에디: [단계…], next: {종류: 처음 오르는 단계 번호|None}}."""
    pl = planner or _Planner(snap, setting, boss, catalog, cooldown_main_pct, miracle)
    out = {}
    # 시세를 부위별로 미리 나눈다 — 목표 줄마다 2만 줄 넘는 시세 전체를 훑느라 계획 한 번에 10초 넘게 썼다(2026-12-11 실측).
    # 부위 안의 순서는 그대로라 결과는 같다
    by_part: dict = {}
    for r in observed or []:
        by_part.setdefault(r.get("category"), []).append(r)
    for slot, it in pl.slots():
        row = {"name": it.name, "starforce": it.starforce, "level": it.level, "route": _route(it, snap.character_class),
               "current": {"잠재": list(it.potentials), "에디": list(it.additional)}, "next": {}}
        for kind in KINDS:
            tiers = pl.tiers(slot, kind)
            for t in tiers:
                t["market"] = _market(by_part.get(_part(slot), []), slot, kind, it, t, snap.level, job_profile(snap.character_class).branches,
                                        snap.character_class)
            row[kind] = tiers
            row["next"][kind] = next((i for i, t in enumerate(tiers) if t["delta_pct"] >= MIN_GAIN), None)
        out[slot] = row
    return out


def value_ranking(rm: dict) -> list[dict]:
    """가격 대비 순위: 부위·종류마다 억당 실딜 상승률이 가장 높은 큐브 단계 하나씩, 억당 내림차순.
    실딜이 MIN_GAIN 미만이거나 큐브로 갈 수 없는(지금보다 낮은 등급·잠재 없음) 단계는 뺀다."""
    out = []
    for slot, row in rm.items():
        for kind in KINDS:
            cands = [t for t in row[kind] if t["delta_pct"] >= MIN_GAIN and t["cube_cost"]]
            if cands:
                t = max(cands, key=lambda x: x["per_100m"])
                out.append({"slot": slot, "kind": kind, "name": row["name"], "route": row["route"],
                            "current": row["current"][kind], **t})
    return sorted(out, key=lambda x: x["per_100m"], reverse=True)


def recommend_searches(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog,
                       top: int = 5, cooldown_main_pct: float | None = None,
                       include_cube_route: bool = False) -> list[Recommendation]:
    """경매장 검색 카드: 부위·종류(잠재/에디)마다 실딜이 처음 오르는 단계를 상승률 내림차순으로."""
    rm = roadmap(snap, setting, boss, catalog, cooldown_main_pct)
    out = []
    for slot, row in rm.items():
        if row["route"] != "경매장" and not include_cube_route:
            continue
        for kind in KINDS:
            i = row["next"][kind]
            if i is None:
                continue
            t = row[kind][i]
            kept = [x for x in t["target"] if _COOLDOWN.match(x.strip())]
            out.append(Recommendation(slot, kind, t["grade"], t["lines_good"], t["target"], t["delta_pct"],
                                      t["probability"], row["starforce"], row["name"], row["current"][kind], kept,
                                      row["route"]))
    out.sort(key=lambda r: r.delta_pct, reverse=True)
    return out[:top]


def combined_searches(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog,
                      top: int = 5, cooldown_main_pct: float | None = None,
                      include_cube_route: bool = False) -> list[dict]:
    """경매장 검색 카드를 부위당 하나로(2026-10-11 사용자: 경매장은 윗잠·에디를 한 번에 검색한다).
    잠재·에디마다 recommend_searches와 같은 '다음 한 단계'를 고르고, 카드 실딜은 둘을 함께 바꾼 값.
    parts에 종류별 단계와 그것만 바꿨을 때의 실딜을 남긴다(한쪽만 맞는 매물도 비교할 수 있게)."""
    pl = _Planner(snap, setting, boss, catalog, cooldown_main_pct)
    rm = roadmap(snap, setting, boss, catalog, cooldown_main_pct, planner=pl)
    out = []
    for slot, row in rm.items():
        if row["route"] != "경매장" and not include_cube_route:
            continue
        parts = []
        for kind in KINDS:
            i = row["next"][kind]
            if i is None:
                continue
            t = row[kind][i]
            parts.append({"kind": kind, "grade": t["grade"], "lines_good": t["lines_good"], "target": t["target"],
                          "delta_pct": t["delta_pct"], "probability": t["probability"],
                          "kept": [x for x in t["target"] if _COOLDOWN.match(x.strip())], "current": row["current"][kind]})
        if not parts:
            continue
        by = {p["kind"]: p["target"] for p in parts}
        delta = parts[0]["delta_pct"] if len(parts) == 1 else pl.delta_both(slot, by.get("잠재"), by.get("에디"))
        out.append({"slot": slot, "delta_pct": delta, "parts": parts, "min_starforce": row["starforce"],
                    "current_name": row["name"], "route": row["route"]})
    out.sort(key=lambda c: c["delta_pct"], reverse=True)
    return out[:top]
