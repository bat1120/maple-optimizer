"""11레벨 지역 보스 데미지(2026-12-04 사용자: 넣는다): 그 지역 어센틱·그랜드 어센틱심볼이 11레벨이면 그 지역 보스에 데미지% +20.
종류는 나무위키 '메이플스토리/스탯' 2.4절 — '특정 보스 공격 시 데미지%'는 데미지% 총합의 항(최종 데미지가 아니다)."""
import copy
import json

import pytest

from engine.stats import force as F
from engine.stats.evaluate import Evaluator, rank_settings
from engine.stats.metrics import BossProfile
from engine.stats.sets import SetCatalog
from helpers import bundle
from nexon.convert import snapshot

CAT = SetCatalog.load()


def _with_level(snap, region, level):
    s = copy.deepcopy(snap)
    for sym in s.symbol_items:
        if sym["region"] == region:
            sym["level"] = level
    return s


def test_value_and_sources_are_recorded():
    raw = json.loads(F.PATH.read_text(encoding="utf-8"))
    assert raw["region_damage"]["pct"] == 20.0 == F.REGION_DAMAGE
    src = " ".join(raw["region_damage"]["source"])
    assert "news/update/791" in src and "%EC%8A%A4%ED%83%AF" in src   # 공지 791 + 나무위키 '메이플스토리/스탯'


def test_only_the_bosses_of_a_maxed_region_get_it():
    snap = snapshot(bundle("레테"))                       # 세르니움 9레벨
    seren, kalos, plain = F.boss("seren-hard-1"), F.boss("kalos-normal-1"), BossProfile("기준", 300.0)
    assert F.region_damage(seren, snap) == 0.0
    assert F.region_damage(seren, snap, {"세르니움": 10}) == 0.0
    assert F.region_damage(seren, snap, {"세르니움": 11}) == 20.0
    assert F.region_damage(seren, _with_level(snap, "세르니움", 11)) == 20.0
    assert F.region_damage(kalos, _with_level(snap, "세르니움", 11)) == 0.0   # 아르크스 보스는 세르니움 11레벨과 상관없다
    assert F.region_damage(plain, _with_level(snap, "세르니움", 11)) == 0.0   # 방어율만 넣은 보스는 지역이 없다


def test_it_is_added_to_the_damage_sum_not_multiplied(monkeypatch):
    import engine.stats.metrics as M
    monkeypatch.setattr(M, "stat_attack", lambda pred, job, part: 1.0)   # 데미지 항만 본다

    class P:                                             # 데미지 50 · 보공 300
        dmg, boss, cd, ied = 50.0, 300.0, 0.0, 0.0
    b = BossProfile("기준", 0.0)
    ratio = M.boss_index(P, None, "무기", b, 100.0, 1.0, 20.0) / M.boss_index(P, None, "무기", b, 100.0, 1.0, 0.0)
    assert ratio == pytest.approx((100 + 50 + 300 + 20) / (100 + 50 + 300))   # 1.2배가 아니라 합 450 → 470
    assert ratio < 1.2


def test_evaluator_gains_only_when_the_step_reaches_level_11():
    snap = snapshot(bundle("레테"))
    seren = F.boss("seren-hard-1")
    setting = rank_settings(snap, seren, CAT)[0][0]
    ev = Evaluator(snap, setting, seren, CAT)
    items = ev.base_items()
    base = ev.index(items)
    assert ev.index(items, {"symbol_level": {"세르니움": 10}}) == pytest.approx(base)
    up = ev.index(items, {"symbol_level": {"세르니움": 11}}) / base
    assert 1.02 < up < 1.2
    # 이미 11레벨인 캐릭터는 기준 지수에 들어가 있다 — 다른 변화의 몫은 그 합 위에서 잰다
    snap11 = _with_level(snap, "세르니움", 11)
    ev11 = Evaluator(snap11, setting, seren, CAT)
    assert ev11.index(ev11.base_items()) / base == pytest.approx(up, rel=1e-9)


def test_symbol_path_to_11_includes_it_for_that_regions_boss():
    from engine.market.recommend import _Planner
    from engine.market.symbol_paths import extra_of, symbol_paths
    snap = snapshot(bundle("레테"))
    seren = F.boss("seren-hard-1")
    pl = _Planner(snap, rank_settings(snap, seren, CAT)[0][0], seren, CAT, None)
    ser = {p["to_level"]: p for p in symbol_paths(pl) if p["region"] == "세르니움"}
    without = (pl.ev.index(pl.items, extra_of(ser[11]["stat_gain"], ser[11]["force_gain"])) / pl.base - 1) * 100   # 지역 레벨을 안 넘긴 값
    assert ser[11]["delta_pct"] > without + 2            # 11레벨 단계에는 데미지 +20 몫이 붙는다
    assert ser[10]["delta_pct"] < ser[11]["delta_pct"] - 2
