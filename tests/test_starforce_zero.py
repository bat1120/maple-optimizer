"""0성 템 스타포스(2026-12-04 사용자: 고쳐 — 0성·잠재 없는 방어구에 강화 추천이 안 나왔다).
스탯이 붙는 칸은 기본·주문서 옵션에 0이 아닌 칸이라고 본다. 실측 검산: 픽스처의 스타포스 템을 0성으로 되돌려
'0성 → 지금 성' 예측이 넥슨이 준 item_starforce_option과 같은지 본다."""
import copy
import glob
import json
import os

from engine.enhance.starforce_stats import eligible, gain
from nexon.convert import item

ROOT = os.path.join(os.path.dirname(__file__), "fixtures", "characters")
K = {"str": "STR", "dex": "DEX", "int": "INT", "luk": "LUK"}


def _zeroed(raw):
    z = copy.deepcopy(raw)
    z["starforce"] = "0"
    z["item_starforce_option"] = {}
    return z


def _cases():
    for d in sorted(glob.glob(os.path.join(ROOT, "*"))):
        eq = json.load(open(os.path.join(d, "character_item-equipment.json"), encoding="utf-8"))
        for raw in eq.get("item_equipment") or []:
            s = int(raw.get("starforce") or 0)
            if 0 < s <= 22 and raw.get("starforce_scroll_flag") != "사용":
                yield os.path.basename(d), raw, s


def test_zero_star_prediction_matches_measured_starforce_stats():
    """네 스탯 모두 '0성 → 지금 성' 예측 = 넥슨 실측 스타포스 옵션. 어긋나도 되는 건 1% 이하(직업 이름이 안 붙은 직업 장비 등)."""
    checked = same = 0
    bad = []
    for job, raw, s in _cases():
        it = item(_zeroed(raw), 0, "ATK")
        it.level = int((raw.get("item_base_option") or {}).get("base_equipment_level") or 0)
        if not eligible(it):
            continue
        g = gain(it, s)
        if g is None:
            continue
        real = {K[k]: float(v) for k, v in (raw.get("item_starforce_option") or {}).items() if k in K and float(v or 0)}
        pred = {k: v for k, v in g.items() if k in K.values()}
        checked += 1
        same += pred == real
        if pred != real:
            bad.append((job, raw["item_name"], s))
    assert checked >= 430                                  # 실측 432개(2026-12-04 픽스처 — 반지·업그레이드 칸 없는 템 제외)
    assert (checked - same) / checked <= 0.01, bad


def test_flame_only_stats_get_nothing_and_weapons_are_skipped():
    raw = {"item_equipment_slot": "모자", "item_equipment_part": "모자", "item_name": "에테르넬 시프반다나", "starforce": "0",
           "item_base_option": {"dex": "80", "luk": "80", "base_equipment_level": "250"},
           "item_add_option": {"str": "36"}, "item_etc_option": {}, "item_starforce_option": {}, "scroll_upgradeable_count": "11"}
    it = item(raw, 288, "ATK")
    assert it.sf_stat_keys == (("DEX", "LUK"), ("DEX", "LUK"))
    g = gain(it, 22)
    assert g["DEX"] == g["LUK"] and "STR" not in g and g["ATK"] > 0   # 추옵에만 있는 STR은 스타포스를 받지 않는다
    w = item({**raw, "item_equipment_slot": "무기", "item_equipment_part": "무기", "item_name": "어떤 무기"}, 288, "ATK")
    assert not eligible(w)
    assert not eligible(item({**raw, "scroll_upgradeable_count": "0"}, 288, "ATK"))   # 업그레이드 칸이 없으면 강화 못 함
    assert not eligible(item({**raw, "item_equipment_slot": "반지1", "item_equipment_part": "반지", "item_name": "어웨이크 링"}, 288, "ATK"))


def test_zero_star_glove_bonus_goes_to_the_job_attack():
    raw = {"item_equipment_slot": "장갑", "item_equipment_part": "장갑", "item_name": "아케인셰이드 시프글러브", "starforce": "0",
           "item_base_option": {"dex": "40", "luk": "40", "base_equipment_level": "200"}, "item_starforce_option": {},
           "scroll_upgradeable_count": "7"}
    a, m = gain(item(raw, 288, "ATK"), 17), gain(item(raw, 288, "MATK"), 17)
    assert a["ATK"] == m["MATK"] and a["ATK"] > a["MATK"]
    assert gain(item(raw, 288, None), 17) is None           # 직업 공격 종류를 모르면 계산하지 않는다


def test_zero_star_glove_keeps_going_one_star_at_a_time():
    """로드맵은 한 성씩 올린다 — 0→4성 뒤에도 장갑 5성 보너스가 직업 공격 종류로 계산돼야 한다(2026-12-04 운영: 4성에서 멈췄다)."""
    from engine.market.target_roadmap import apply_star
    raw = {"item_equipment_slot": "장갑", "item_equipment_part": "장갑", "item_name": "아케인셰이드 시프글러브", "starforce": "0",
           "item_base_option": {"dex": "40", "luk": "40", "base_equipment_level": "200"}, "item_starforce_option": {},
           "scroll_upgradeable_count": "7"}
    it = item(raw, 288, "ATK")
    for star in range(1, 18):
        it, g = apply_star(it, star)
        assert it is not None, star
    assert it.sf_option["ATK"] > it.sf_option["MATK"]
    assert it.sf_option["DEX"] == gain(item(raw, 288, "ATK"), 17)["DEX"]


def test_step_by_step_from_zero_equals_one_jump():
    """0성 망토(시프: 1~15성은 DEX·LUK, 16성부터 네 스탯)를 한 성씩 22성까지 올린 값 = 0→22 한 번에 = 실측 모양."""
    from engine.market.target_roadmap import apply_star
    raw = {"item_equipment_slot": "망토", "item_equipment_part": "망토", "item_name": "에테르넬 시프케이프", "starforce": "0",
           "item_base_option": {"str": "35", "dex": "35", "int": "35", "luk": "35", "base_equipment_level": "250"},
           "item_starforce_option": {}, "scroll_upgradeable_count": "7"}
    jump = gain(item(raw, 288, "ATK"), 22)
    it = item(raw, 288, "ATK")
    for star in range(1, 23):
        it, _ = apply_star(it, star)
    assert {k: it.sf_option[k] for k in K.values()} == {k: jump[k] for k in K.values()}
    assert jump["DEX"] == jump["LUK"] == 159 and jump["STR"] == jump["INT"] == 119   # 픽스처 에테르넬 시프케이프 22성 실측과 같은 모양


def test_budget_plan_takes_a_zero_star_armor_past_15():
    """0성 방어구를 한 성씩만 보면 16·17성 공격력을 못 보고 12~14성에서 멈췄다(2026-12-04 운영). 17성까지 한 번에 가는 목표도 견준다."""
    from helpers import bundle
    from nexon.convert import snapshot
    from server import service
    b = copy.deepcopy(bundle("제논"))
    eq = b["character/item-equipment"]
    for key in ("item_equipment", "item_equipment_preset_1", "item_equipment_preset_2", "item_equipment_preset_3"):
        for r in eq.get(key) or []:
            if r["item_equipment_slot"] == "망토":
                r["starforce"], r["item_starforce_option"] = "0", {}
    r = service.budget_roadmap(snapshot(b), 300.0, [], 100e8)
    cape = [s for s in r["steps"] if s["path"] == "스타포스" and s["slot"] == "망토"]
    assert cape and max(s["to_star"] for s in cape) >= 17
    assert not r["left_text"].startswith("-")              # 예산을 넘지 않는다
