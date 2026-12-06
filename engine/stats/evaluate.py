"""세팅·교체 평가: 스냅샷을 활성 세팅으로 보정하고, 다른 세팅·교체를 보스 실딜 지수로 비교한다."""
import itertools

from engine.stats.formula import combat_power_index
from engine.stats.force import character_force, force_mult, region_damage
from engine.stats.jobs import job_profile
from engine.stats.metrics import BossProfile, boss_index
from engine.stats.model import StatBlock
from engine.stats.residual import Sources, calibrate, predict, preset_items, sources_for
from engine.stats.sets import SetCatalog
from engine.stats.snapshot import CharacterSnapshot, Item, Setting


def effective_crit(pred_cr: float, base_cr: float) -> float:
    """실효 크확(%). 지금 상태를 max(100%, 스탯창 예측 크확)으로 본다 — 스탯창에는 직업 스킬 크확이 빠져 있어
    스탯창 값은 하한이다. 그래서 100%를 넘는 여유만큼은 줄어도 손해가 아니고, 그보다 더 줄면 덜 터진다(2026-10-17 점검:
    레테 보스 세팅 103%인데 크확 3% 줄을 빼면 -1.65%로 잡았다)."""
    return min(100.0, max(100.0, base_cr) + pred_cr - base_cr)


def _index(snap: CharacterSnapshot, setting: Setting, items: dict[str, Item], boss: BossProfile,
           catalog: SetCatalog) -> float:
    cal = calibrate(snap, catalog)
    pred = predict(cal, sources_for(snap, setting, catalog, items))
    # 실효 크확(Evaluator.index와 같게, 2026-10-11): 그 세팅의 원래 장비를 100%로 보고 교체로 줄어든 만큼만 뺀다
    # (기준을 지금 착용 세팅으로 하면 크확을 덜 찍은 보스 하이퍼 프리셋이 밀려 실제 보스 세팅이 1등에서 빠졌다)
    base_cr = predict(cal, sources_for(snap, setting, catalog, preset_items(snap, setting.equipment))).cr
    return boss_index(pred, job_profile(snap.character_class), items["무기"].part, boss, effective_crit(pred.cr, base_cr),
                      force_mult(boss, character_force(snap, setting)), region_damage(boss, snap))


def predict_setting(snap: CharacterSnapshot, setting: Setting, catalog: SetCatalog,
                    items: dict[str, Item] | None = None):
    """세팅(과 선택적 아이템 교체)의 예측 최종 스탯."""
    items = preset_items(snap, setting.equipment) if items is None else items
    return predict(calibrate(snap, catalog), sources_for(snap, setting, catalog, items))


def evaluate_setting(snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog) -> float:
    return _index(snap, setting, preset_items(snap, setting.equipment), boss, catalog)


def swap_item(snap: CharacterSnapshot, setting: Setting, slot: str, new_item: Item, boss: BossProfile,
              catalog: SetCatalog) -> float:
    items = preset_items(snap, setting.equipment)
    items[slot] = new_item
    return _index(snap, setting, items, boss, catalog)


def rank_settings(snap: CharacterSnapshot, boss: BossProfile, catalog: SetCatalog) -> list[tuple[Setting, float]]:
    """장비 × 하이퍼 × 어빌리티 × 유니온 × 링크 프리셋 조합 전부(비어 있는 장비·유니온 프리셋은 제외)를 실딜 지수 내림차순으로."""
    equips = [n for n in (1, 2, 3) if snap.equipment_presets.get(n)]
    unions = sorted(snap.union_states) or [None]
    links = sorted(n for n in snap.link_presets if n) or [None]
    only = getattr(snap, "preset_filter", None) or {}
    out = [(s, evaluate_setting(snap, s, boss, catalog))
           for s in (Setting(e, h, a, u, l) for e, h, a, u, l in
                     itertools.product(equips, (1, 2, 3), (1, 2, 3), unions, links))
           if all(getattr(s, k) == v for k, v in only.items())]
    return sorted(out, key=lambda x: x[1], reverse=True)


class Evaluator:
    """한 스냅샷·세팅·보스에 대해 보정을 한 번만 하고 여러 아이템 조합을 평가한다 (최적화용)."""

    def __init__(self, snap: CharacterSnapshot, setting: Setting, boss: BossProfile, catalog: SetCatalog):
        self.snap, self.setting, self.boss, self.catalog = snap, setting, boss, catalog
        self._cal = calibrate(snap, catalog)
        self._job = job_profile(snap.character_class)
        self._base_cr = None
        self._base_ied = None    # 지금 세팅의 방무(%) — 스킬별 방무 보정의 기준
        self._armor = False      # engine/market/skill_ied.armor_model(아직 안 만듦 = False, 지분 없음 = None)
        self._base_dmg = None    # 지금 세팅의 데미지+보공(%) — 스킬별 데미지 보정의 기준
        self._damage = False     # engine/market/skill_ied.damage_model(같은 규칙)

    def base_items(self) -> dict[str, Item]:
        return preset_items(self.snap, self.setting.equipment)

    def ied(self, items: dict[str, Item], extra: dict | None = None) -> float:
        """그 세팅의 방어율 무시(%) — 스킬별 방무 보정(engine/market/skill_ied)이 바뀌기 전·후 값을 본다."""
        src = sources_for(self.snap, self.setting, self.catalog, items)
        if extra:
            src = Sources(src.pct + extra.get("pct", StatBlock()), src.nopct + extra.get("nopct", StatBlock()), src.excluded)
        return predict(self._cal, src).ied

    def power(self, items: dict[str, Item], extra: dict | None = None) -> float:
        """인게임 전투력에 비례하는 값(engine/stats/formula.combat_power_index) — 목표 전투력 계획의 효율을 실딜이 아니라 이걸로 잰다.
        extra는 index와 같은 모양이지만 포스·지역 데미지는 전투력에 안 들어가 보지 않는다."""
        src = sources_for(self.snap, self.setting, self.catalog, items)
        if extra:
            src = Sources(src.pct + extra.get("pct", StatBlock()), src.nopct + extra.get("nopct", StatBlock()), src.excluded)
        return combat_power_index(predict(self._cal, src), self._job, items["무기"].part)

    def index(self, items: dict[str, Item], extra: dict | None = None) -> float:
        """extra: 장비 밖 스탯 변화 {'pct': StatBlock, 'nopct': StatBlock}(예: HEXA 스탯 바꾸기)
        와 포스 변화 {'force': {'아케인'|'어센틱': 증가량}}(심볼 레벨업 — 요구 포스가 있는 보스만 실딜이 바뀐다)."""
        src = sources_for(self.snap, self.setting, self.catalog, items)
        if extra:
            src = Sources(src.pct + extra.get("pct", StatBlock()), src.nopct + extra.get("nopct", StatBlock()), src.excluded)
        pred = predict(self._cal, src)
        # 실효 크확: 지금 상태를 딱 100%(여유 없음)로 보고 변경으로 줄어든 만큼만 뺀다 — 크확을 깎는 큐브·교체가 손해로 잡힌다
        if self._base_cr is None:
            self._base_cr = predict(self._cal, sources_for(self.snap, self.setting, self.catalog, self.base_items())).cr
        crit_rate = effective_crit(pred.cr, self._base_cr)
        fm = force_mult(self.boss, character_force(self.snap, self.setting, (extra or {}).get("force")))
        # 지역 보스 데미지(2026-12-04): 그 지역 어센틱심볼 11레벨이면 +20(심볼 강화 단계는 extra['symbol_level']로 올린 뒤 레벨)
        rd = region_damage(self.boss, self.snap, (extra or {}).get("symbol_level"))
        idx = boss_index(pred, self._job, items["무기"].part, self.boss, crit_rate, fm, rd)
        # 스킬별 방무(2026-11-29): 방무가 지금 세팅과 달라지면, 자체 방무가 있는 스킬은 덜 오르내린다 — 딜 지분으로 가중한 배율로 바로잡는다
        # (잠재능력의 방무 줄·HEXA 스탯 방무·세트 효과 방무 모두 같은 식. 지금 세팅에서는 1이라 기준 지수는 그대로다)
        if self._armor is False:
            from engine.market.skill_ied import armor_model
            self._armor = armor_model(self.snap, self.boss.defense)
            self._base_ied = predict(self._cal, sources_for(self.snap, self.setting, self.catalog, self.base_items())).ied
        if self._armor is not None and pred.ied != self._base_ied:
            idx *= self._armor(self._base_ied, pred.ied)
        # 스킬별 데미지(2026-11-29): 하이퍼 패시브(리인포스·보스 킬러)로 자기만의 데미지·보공이 붙은 스킬은 보공·데미지가 오를 때 덜 오른다
        if self._damage is False:
            from engine.market.skill_ied import damage_model
            self._damage = damage_model(self.snap, self.boss.defense)
            base = predict(self._cal, sources_for(self.snap, self.setting, self.catalog, self.base_items()))
            self._base_dmg = base.dmg + base.boss + region_damage(self.boss, self.snap)
        if self._damage is not None and pred.dmg + pred.boss + rd != self._base_dmg:
            idx *= self._damage(self._base_dmg, pred.dmg + pred.boss + rd)
        return idx
