"""주문서 작(2026-12-05 사용자: 주문서 작 같은 건 업그레이드 계획에 안 뜬다).

수치는 engine/data/spell_trace.json(나무위키 '주문의 흔적' 2026-10-08 판) 그대로 — 손으로 기대값을 다시 계산해 맞춘다."""
import dataclasses
import math

import pytest

from engine.market import scroll_paths as S
from engine.market.recommend import _Planner
from engine.stats.evaluate import rank_settings
from engine.stats.jobs import job_profile
from engine.stats.metrics import BossProfile
from engine.stats.sets import SetCatalog
from helpers import bundle
from nexon.convert import snapshot

CAT, BOSS = SetCatalog.load(), BossProfile("기준", 300.0)


def _item(snap, slot):
    s = rank_settings(snap, BOSS, CAT)[0][0]
    return s, _Planner(snap, s, BOSS, CAT, None).raw[slot]


def test_tables_follow_the_source():
    assert S.bracket("방어구", 250)["rows"]["15"] == {"STAT": 10}         # 120~250 방어구 15% 주스탯 +10
    assert S.bracket("방어구", 118)["rows"]["15"] == {"STAT": 7}          # 116~119는 아래 구간(75~115)
    assert S.bracket("장갑", 200)["rows"]["70"] == {"ATK": 2}
    assert S.bracket("장신구", 250) is None                                # 출처에 값이 없다('?')
    assert S.traces("방어구", 200, "15") == 910 and S.traces("방어구", 250, "100") == 850
    assert S.traces("장신구", 150, "30") == 195                            # 150 표본이 없어 140 값
    assert S.traces("장갑", 90, "100") is None                             # 100 아래 표본 없음


def test_expected_stats_and_fourth_success_bonus():
    snap = snapshot(bundle("레테"))
    _, hat = _item(snap, "모자")
    hat = dataclasses.replace(hat, scroll_left=8, scroll_done=0, level=200)
    job = job_profile(snap.character_class)
    by = {(o["pct"], o["stat"]): o for o in S.options(hat, job.mains, job.attack)}
    o = by[(15, "INT")]
    assert o["expected"]["INT"] == pytest.approx(8 * 0.15 * 10)
    p4 = sum(math.comb(8, i) * 0.15 ** i * 0.85 ** (8 - i) for i in range(4, 9))
    assert o["expected"]["MATK"] == pytest.approx(p4)                       # 4번째 성공 마력 +1(레테 = 마력)
    assert o["all_success"] == {"INT": 80, "MATK": 1} and o["traces"] == 8 * 910
    assert by[(100, "INT")]["expected"] == {"INT": 24, "MATK": 1}            # 100%는 확정
    done = dataclasses.replace(hat, scroll_done=5)                           # 이미 4번 넘게 성공 → 보너스 없음
    assert "MATK" not in {k for o in S.options(done, job.mains, job.attack) for k in o["expected"]}


def test_scroll_paths_rank_slots_with_left_upgrades():
    snap = snapshot(bundle("레테"))
    s, _ = _item(snap, "장갑")
    pl = _Planner(snap, s, BOSS, CAT, None)
    assert not S.scroll_paths(pl, job_profile(snap.character_class))        # 다 바른 템뿐이면 없다
    pl.raw = {**pl.raw, "장갑": dataclasses.replace(pl.raw["장갑"], scroll_left=7)}
    rows = S.scroll_paths(pl, job_profile(snap.character_class))
    assert [r["slot"] for r in rows] == ["장갑"] and rows[0]["delta_pct"] > 0 and rows[0]["expected"].get("MATK")
    assert rows[0]["delta_all"] >= rows[0]["delta_pct"]
