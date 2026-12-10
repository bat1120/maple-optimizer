"""잔차 보정: 보이지 않는 출처(패시브 스킬, 버프, 펫·캐시, 링크 등)를 한 스냅샷에서 역산해 고정한다.

출처 분류 (스펙 §5.4, G1 계획의 실측 근거):
- pct(%적용) 블록: 장비 아이템, 세트 효과, 칭호, 링크 스킬(조건 없는 효과), 유니온 프리셋 효과(점령)
- nopct(%미적용) 블록: 하이퍼스탯, 어빌리티, 아케인·어센틱 심볼, 유니온 공격대원 효과
  (유니온 프리셋 효과의 %적용은 2026-10-04 같은 상태 짝으로 실측: INT 오차 −350/+332 → +41/−39.
   하이퍼·공격대원을 %적용으로 바꾸면 오히려 나빠졌다)

주·부스탯   최종 = ⌊(AP + pct 고정) × (1 + (pct% + 잔차%)/100)⌋ + nopct 고정      잔차 = %
공격력/마력 최종 = ⌊(모든 고정 + 잔차 고정) × (1 + 공마%/100)⌋                     잔차 = 고정값
데미지·보공·크뎀·크확  합연산 잔차 / 최종뎀 곱연산 잔차 / 방무 곱연산 잔차
"""
import math
import statistics
from dataclasses import dataclass, field, replace

from engine.options import StatLine
from engine.stats.model import StatBlock
from engine.stats.sets import NOT_WORN_SLOTS, SetCatalog, count_sets, set_block
from engine.stats.jobs import job_profile
from engine.stats.snapshot import CharacterSnapshot, Item, Setting

STATS = ("STR", "DEX", "INT", "LUK")
ALL_STATS = (*STATS, "HP")  # HP는 데몬어벤져의 주스탯 — 같은 식(순수 HP + %적용 고정) × (1 + %) + %미적용 고정으로 본다
ATTACKS = ("ATK", "MATK")


@dataclass
class Sources:
    pct: StatBlock
    nopct: StatBlock
    excluded: list[str] = field(default_factory=list)

    def total(self) -> StatBlock:
        return self.pct + self.nopct


@dataclass(frozen=True)
class Calibration:
    ap: dict[str, int]
    stat_pct: dict[str, float]    # 주·부스탯 잔차 %
    attack_flat: dict[str, float]  # 공격력/마력 잔차 고정값
    dmg: float
    boss: float
    cd: float
    cr: float
    fd_factor: float
    ied_remain: float              # 잔차 방무의 (1 - x) 곱


@dataclass(frozen=True)
class Predicted:
    stats: dict[str, float]
    atk: float
    matk: float
    dmg: float
    boss: float
    fd: float
    cd: float
    cr: float
    ied: float
    pure_hp: float = 0.0   # 데몬어벤져 스탯공격력 식에 쓰는 순수 HP


def preset_items(snap: CharacterSnapshot, equipment_preset: int) -> dict[str, Item]:
    """프리셋 장비. 프리셋에 비어 있는 슬롯은 현재 착용 템으로 채운다 (Ruling, G1 계획)."""
    worn = snap.equipment_presets[snap.active_equipment_preset]
    items = dict(worn)
    items.update(snap.equipment_presets.get(equipment_preset) or {})
    return items


_SET_BLOCKS: dict = {}   # (세트 개수 — 순서 포함, 레벨) → (카탈로그, 세트 효과 합, 제외 목록)


def _set_block(counts, level: int, catalog: SetCatalog):
    """set_block을 세트 개수가 같을 때 다시 계산하지 않는다 — 계획 한 번에 3만 번 넘게 불리는데 개수 조합은 수십 가지뿐이다
    (2026-12-11 실측 3초). 더하는 순서가 결과에 들어가므로 개수의 순서까지 같아야 같은 것으로 본다. 돌려준 묶음은 읽기만 한다."""
    key = (tuple(counts.items()), level)
    hit = _SET_BLOCKS.get(key)
    if hit is None or hit[0] is not catalog:
        if len(_SET_BLOCKS) > 4096:
            _SET_BLOCKS.clear()
        block, excluded = set_block(counts, level, catalog)
        hit = _SET_BLOCKS[key] = (catalog, block, tuple(excluded))
    return hit[1], list(hit[2])


def sources_for(snap: CharacterSnapshot, setting: Setting, catalog: SetCatalog,
                items: dict[str, Item] | None = None) -> Sources:
    items = preset_items(snap, setting.equipment) if items is None else items
    # 예비 특수 반지도 스탯은 들어간다(2026-10-04 인게임 툴팁 실측). 세트 개수에서는 뺀다(API 세트 개수와 일치).
    worn = [it for it in items.values() if it.slot not in NOT_WORN_SLOTS]
    counts = count_sets(worn, job_profile(snap.character_class).branches, catalog)
    sets, excluded = _set_block(counts, snap.level, catalog)
    link = setting.link if setting.link is not None else snap.active_link_preset
    union_state = snap.union_states.get(setting.union or snap.active_union_preset, StatBlock())
    # 한 번에 더한다(StatBlock.total — 더하는 순서는 전과 같다: 장비 → 세트 → 칭호 → 링크 → 유니온)
    pct = StatBlock.total([*(it.stats for it in items.values()), sets, snap.titles.get(setting.equipment, StatBlock()),
                           snap.link_presets.get(link, StatBlock()), union_state])
    nopct = StatBlock.total([snap.hyper_presets.get(setting.hyper, StatBlock()), snap.ability_presets.get(setting.ability, StatBlock()),
                             snap.symbols, snap.union])
    if snap.character_class == "데몬어벤져":
        # 컨버전 스타포스·이너 스트렝스의 HP(HP% 적용). 스타포스를 올리면 HP가 같이 오른다 — 빼먹으면 HP% 줄 가치가 낮게 나온다
        from engine.stats.formula import DA_SKILL_HP, demon_avenger_conversion_hp
        stars = sum(it.starforce for it in worn if it.slot != "훈장")
        pct.add(StatLine("HP", demon_avenger_conversion_hp(stars) + DA_SKILL_HP, False))
    # 지금 HEXA 스탯(2026-10-11): 주력 스탯은 %미적용이라 빼먹으면 주스탯 잔차%로 흡수돼 고정 주스탯 가치가 ~10% 부풀었다
    if snap.hexa_stat:
        from engine.stats import hexa
        job = job_profile(snap.character_class)
        hb = hexa.stat_block([ln for c in snap.hexa_stat for ln in c["lines"]], job.mains[0], xenon=job.name == "제논")
        pct, nopct = pct + hb["pct"], nopct + hb["nopct"]
    return Sources(pct, nopct, excluded)


def _ied_remain(values: list[float]) -> float:
    r = 1.0
    for x in values:
        r *= 1 - x / 100
    return r


# 버프가 얹히는 잔차(더해지기만 한다): 데미지·보공·크뎀·크확·공/마 고정값·최종뎀 배수.
# 주스탯 잔차%와 방무는 레벨업·성장으로 실제로 변해서 바닥으로 자르지 않는다(2026-11-23 과거 15일 실측: 주스탯 잔차 45→55, 방무 잔여 0.46→0.24로 꾸준히 이동)
FLOOR_KEYS = ("dmg", "boss", "cd", "cr", "fd_factor")


def _usual(values: list[float], digits: int) -> float:
    """여러 날의 값 중 '평소 값': 가장 자주 나온 값(같은 횟수면 낮은 쪽). 되풀이된 값이 없으면 가장 낮은 값."""
    counts: dict[float, int] = {}
    for v in values:
        counts[round(v, digits)] = counts.get(round(v, digits), 0) + 1
    top = max(counts.values())
    if top == 1:
        return min(values)
    key = min(k for k, n in counts.items() if n == top)
    return min(v for v in values if round(v, digits) == key)


# 늘 켜는 버프가 얹히는 항목(2026-12-01 사용자: "유저들이 무조건 켜는 버프 — 쓸만한 샤프 아이즈 같은 것 — 는 켜져 있다고 보고 계산").
# 쓸만한 샤프 아이즈 30레벨 = 크리티컬 확률 10%·크리티컬 데미지 8%(나무위키 'V 매트릭스/전 직업 공용 스킬', 펫 버프 자동 등록 가능).
# 내신부레테 16일 실측: 크뎀 잔차가 25(8일)·33(5일)로 갈리고 33인 날은 최종뎀 배수도 2.867 → 2.8893으로 같이 올라 있었다 — 그 버프들이 켜진 날이다.
# 이 항목들은 '켜진 상태'(되풀이해 보인 값 중 가장 높은 값)를 기준으로 삼고, 지금 스탯창이 꺼진 상태여도 그 값으로 올린다
ON_KEYS = ("cd", "cr", "fd_factor")


def _on_state(values: list[float], digits: int) -> float:
    """늘 켜는 버프가 켜진 상태의 값: 이틀 이상 되풀이해 보인 값 중 가장 높은 값. 되풀이가 없으면 _usual(가장 낮은 값).
    하루만 보인 높은 값(이벤트·도핑·파티 버프)은 '늘 켜는 버프'가 아니라서 기준으로 삼지 않는다."""
    counts: dict[float, int] = {}
    for v in values:
        counts[round(v, digits)] = counts.get(round(v, digits), 0) + 1
    seen = [k for k, n in counts.items() if n >= 2]
    if not seen:
        return _usual(values, digits)
    return max(v for v in values if round(v, digits) == max(seen))


def clean_floors(cals: list[Calibration]) -> dict:
    """여러 날짜의 보정에서 '버프 없는 기준'을 뽑는다 — 항목마다 평소 값(가장 자주 나온 값).
    2026-11-23 실측(같은 캐릭터 15일): 평소 데미지 33·보공 65·크뎀 25·크확 65·최종뎀 배수 2.867로 같고, 버프가 켜진 날만 44~151·100~131 등으로 튀었다.
    2026-11-30: 전에는 '가장 낮은 값'이었다 — 그런데 하루(내신부레테 11월 14일, 평소와 다른 프리셋 조합)의 보정이 평소보다 낮게 나오면
    (데미지 25·보공 19·크뎀 0) 그 하루가 기준이 되어 보스 세팅 스탯공격력을 6~8% 낮게 예측했다(날짜 7개: 1억 834만, 실제 1억 1,747만).
    버프는 올리기만 하지만 보정 오차는 양쪽으로 난다 — 그래서 가장 자주 나온 값을 쓰고(되풀이가 없으면 전처럼 가장 낮은 값),
    공/마 고정값은 날마다 조금씩 달라 가운데 값(3개 이상일 때)을 쓴다. 지금 값이 이보다 낮으면 calibrate가 지금 값을 그대로 둔다."""
    if not cals:
        return {}
    out = {k: (_on_state if k in ON_KEYS else _usual)([getattr(c, k) for c in cals], 3 if k == "fd_factor" else 1) for k in FLOOR_KEYS}
    out["attack_flat"] = {k: (statistics.median_low([c.attack_flat[k] for c in cals]) if len(cals) >= 3 else min(c.attack_flat[k] for c in cals))
                          for k in ATTACKS}
    return out


def _raw_calibrate(snap: CharacterSnapshot, catalog: SetCatalog) -> Calibration:
    src = sources_for(snap, snap.active_setting, catalog)
    f, p, n = snap.final, src.pct, src.nopct
    stat_pct = {}
    for k in ALL_STATS:
        base = f.ap.get(k, 0) + p.flat.get(k, 0)
        known = p.pct.get(k, 0) + n.pct.get(k, 0)
        stat_pct[k] = ((f.stats[k] - n.flat.get(k, 0)) / base - 1) * 100 - known if base > 0 else 0.0
    total = src.total()
    attack_flat = {}
    for k, final in (("ATK", f.atk), ("MATK", f.matk)):
        attack_flat[k] = final / (1 + total.pct.get(k, 0) / 100) - total.flat.get(k, 0)
    remain = _ied_remain(total.ied)
    return Calibration(
        ap=dict(f.ap),
        stat_pct=stat_pct,
        attack_flat=attack_flat,
        dmg=f.dmg - total.dmg,
        boss=f.boss - total.boss,
        cd=f.cd - total.cd,
        cr=f.cr - total.cr,
        fd_factor=(1 + f.fd / 100) / (1 + total.fd / 100),
        ied_remain=(1 - f.ied / 100) / remain if remain > 0 else 1.0,
    )


def calibrate(snap: CharacterSnapshot, catalog: SetCatalog) -> Calibration:
    """지금 스냅샷에서 보이지 않는 출처를 역산한다. snap.floors(버프 없는 기준)가 있으면 버프가 얹히는 항목을 그 값까지 내린다 —
    조회 시점에 버프가 켜져 있었는지에 따라 추천이 달라지지 않게."""
    cal = _raw_calibrate(snap, catalog)
    fl = snap.floors
    if not fl:
        return cal
    # 늘 켜는 버프 항목(ON_KEYS)은 기준값으로 맞춘다(꺼진 채 나왔으면 올리고, 하루짜리 버프가 더 얹혔으면 내린다). 그 밖은 기준을 넘지 않게만 자른다
    return replace(cal, **{k: (fl[k] if k in ON_KEYS else min(getattr(cal, k), fl[k])) for k in FLOOR_KEYS if k in fl},
                   attack_flat={k: min(v, fl.get("attack_flat", {}).get(k, v)) for k, v in cal.attack_flat.items()})


def predict(cal: Calibration, src: Sources) -> Predicted:
    p, n, total = src.pct, src.nopct, src.total()
    stats = {}
    for k in ALL_STATS:
        base = cal.ap.get(k, 0) + p.flat.get(k, 0)
        pct = p.pct.get(k, 0) + n.pct.get(k, 0) + cal.stat_pct[k]
        stats[k] = math.floor(base * (1 + pct / 100) + 1e-9) + n.flat.get(k, 0)
    atk = {k: math.floor((total.flat.get(k, 0) + cal.attack_flat[k]) * (1 + total.pct.get(k, 0) / 100) + 1e-9)
           for k in ATTACKS}
    return Predicted(
        stats=stats,
        atk=atk["ATK"],
        matk=atk["MATK"],
        dmg=total.dmg + cal.dmg,
        boss=total.boss + cal.boss,
        fd=((1 + total.fd / 100) * cal.fd_factor - 1) * 100,
        cd=total.cd + cal.cd,
        cr=total.cr + cal.cr,
        ied=(1 - _ied_remain(total.ied) * cal.ied_remain) * 100,
        pure_hp=cal.ap.get("HP", 0),
    )
