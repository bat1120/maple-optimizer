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


def test_xenon_gets_allstat_on_job_gear_and_demon_avenger_gets_hp_scrolls():
    """2026-12-05 사용자: 제논·데몬어벤져는 전용 주문서가 있다 — 제논은 직업 장비에도 올스탯, 데몬어벤져는 체력 주문서."""
    xenon = snapshot(bundle("제논"))
    _, hat = _item(xenon, "모자")
    hat = dataclasses.replace(hat, scroll_left=8, scroll_done=8, level=200)
    assert len(hat.sf_stat_keys[0]) == 2                                     # 직업(시프·파이렛) 장비
    job = job_profile("제논")
    allstat = {(o["pct"], o["stat"]): o for o in S.options(hat, job.mains, job.attack)}
    assert allstat[(15, "올스탯")]["all_success"] == {"STR": 32, "DEX": 32, "INT": 32, "LUK": 32}   # 120~250 15% 올스탯 +4 × 8
    da = snapshot(bundle("데몬어벤져"))
    _, dhat = _item(da, "모자")
    dhat = dataclasses.replace(dhat, scroll_left=8, scroll_done=8, level=200)
    djob = job_profile("데몬어벤져")
    got = {(o["pct"], o["stat"]): o["all_success"] for o in S.options(dhat, djob.mains, djob.attack)}
    assert got == {(100, "체력"): {"HP": 1440}, (70, "체력"): {"HP": 2160}, (30, "체력"): {"HP": 3760}, (15, "체력"): {"HP": 5360}}


def test_rows_also_name_the_best_scroll_if_every_attempt_succeeds():
    snap = snapshot(bundle("레테"))
    s, _ = _item(snap, "모자")
    pl = _Planner(snap, s, BOSS, CAT, None)
    pl.raw = {**pl.raw, "모자": dataclasses.replace(pl.raw["모자"], scroll_left=8, scroll_done=8)}
    row = S.scroll_paths(pl, job_profile(snap.character_class))[0]
    assert row["pct"] == 100 and row["best_if_all"]["pct"] == 15 and row["best_if_all"]["delta_all"] > row["delta_all"]


def test_chaos_distribution_is_the_official_table():
    """넥슨 확률 공개(놀긍 100%): +0 18.3827 · +1 33.0081 · +2 23.8669 · +3 13.8661 · +4 4.9438 · +6 5.9324(%), +5 없음."""
    assert sum(S._DIST.values()) == pytest.approx(1.0, abs=1e-6) and 5 not in S._DIST
    p6, m6 = S.chaos_target(6)
    assert (p6, m6) == (pytest.approx(0.059324), pytest.approx(6))
    p3, m3 = S.chaos_target(3)
    assert p3 == pytest.approx(0.247423) and m3 == pytest.approx((3 * 0.138661 + 4 * 0.049438 + 6 * 0.059324) / 0.247423)


def test_chaos_paths_use_left_slots_or_reset_a_finished_item():
    snap = snapshot(bundle("레테"))
    s, _ = _item(snap, "모자")
    pl = _Planner(snap, s, BOSS, CAT, None)
    job = job_profile(snap.character_class)
    rows = {r["slot"]: r for r in S.chaos_paths(pl, job)}
    assert rows and all(r["mode"] == "아크 이노센트 후 다시" for r in rows.values())       # 레테는 다 바른 템뿐
    r = next(iter(rows.values()))
    it = pl.raw[r["slot"]]
    assert r["slots"] == it.upgrade_slots and r["removed"] == S.scroll_part(it) and r["traces"] == 24000
    p, _ = S.chaos_target(r["target"])
    assert r["cost"] == pytest.approx(r["slots"] / p * 7e8)                                  # (3억 + 4억) × 기대 시도
    pl.raw = {**pl.raw, "모자": dataclasses.replace(pl.raw["모자"], scroll_left=3)}
    left = {x["slot"]: x for x in S.chaos_paths(pl, job)}["모자"]
    assert left["mode"] == "남은 칸" and left["slots"] == 3 and left["removed"] == {} and left["traces"] == 0
    six = left["six"]                                                                       # 6/6: 주스탯 6과 공/마 6이 한 장에 같이
    assert six["main"] in job.mains and six["attempts"] == pytest.approx(3 / 0.059324 ** 2)
    assert six["cost"] == pytest.approx(3 / 0.059324 ** 2 * 7e8) and six["delta_pct"] > left["delta_pct"]
    no_atk = dataclasses.replace(pl.raw["모자"], tip_stats=[x for x in pl.raw["모자"].tip_stats if x["label"] not in ("공격력", "마력")])
    assert S.present(no_atk, False) & {"ATK", "MATK"} == set()                               # 공/마 옵션이 없으면 리턴할 목표가 없다


def test_budget_plan_puts_chaos_in_steps_once_per_slot_and_marks_the_side_lists():
    """2026-12-05 사용자: 고려할 게 많다 — 리턴작을 계획 밖 목록으로만 두면 AI·화면이 억당을 직접 견줘야 했다.
    계획(budget_roadmap)이 리턴작을 메소 단계로 같이 고르고, 같은 칸의 주문서 작·리턴작 목록에는 몇 번째 단계인지 붙인다."""
    from server import service
    snap = snapshot(bundle("레테"))
    # 2026-12-06: 계획에 HEXA 코어(조각 기본 700만, 솔 에르다 한도 없음)가 들어오면 이 픽스처의 500억은 코어가 먼저 쓴다 — 리턴작은 HEXA를 뺀 계획에서 본다
    # 2026-12-06: 계획에 주흔작·60% 떡작(주흔 기본 2700)이 들어오면 이 픽스처는 떡작을 고른다 — 리턴작 셈은 주흔 값을 뺀 계획에서 본다
    # 같은 날: 고른 잠재 등급을 더 높은 등급으로 바꿀 수 있게(recube) 되자 500억은 큐브가 먼저 쓴다 — 1조에서 본다
    r = service.budget_roadmap(snap, 300.0, [], 1e12, fragment_price=0, trace_price=None)
    chaos = [(i + 1, s) for i, s in enumerate(r["steps"]) if s["path"] == "리턴작"]
    assert chaos, "1조면 레테 계획에 리턴작이 들어간다"
    slots = [s["slot"] for _, s in chaos]
    assert len(slots) == len(set(slots))                                                    # 한 부위에 한 번
    for i, s in chaos:
        p, _ = S.chaos_target(s["target"])
        assert s["cost_text"] == service.meso_text(s["slots"] / p * 7e8)                     # 놀긍 3억 + 리턴 4억 × 평균 시도
        assert s["mode"] == "아크 이노센트 후 다시" and s["traces"] == 24000 and s["attempts"] == pytest.approx(s["slots"] / p)
        before = r["steps"][i - 2]["gain_pct_after"] if i > 1 else 0.0
        assert s["gain_pct_after"] > before                                                  # 고른 리턴작이 템 상태에 들어간다
        side = {x["slot"]: x for x in r["chaos"]}
        assert side[s["slot"]]["plan_step"] == i
    assert all("plan_step" not in x for x in r["chaos"] if x["slot"] not in slots)
    assert r["spent_text"] == r["steps"][-1]["total_cost_text"]
    # 2조면 같은 칸의 리턴작 목표를 올린다(3 → 4, 2026-12-06 rescroll): 비용은 더 드는 만큼, 앞 줄에는 바꾸는 줄 번호(화면이 '건너뛰라'고 적는다)
    more = service.budget_roadmap(snap, 300.0, [], 2e12, fragment_price=0, trace_price=None)["steps"]
    ups = [(i + 1, s) for i, s in enumerate(more) if s["path"] == "리턴작" and s.get("replaces")]
    assert ups
    for i, s in ups:
        (j, prev), = [(k + 1, t) for k, t in enumerate(more[:i - 1]) if t["path"] == "리턴작" and t["slot"] == s["slot"]]
        full = lambda t: t["slots"] / S.chaos_target(t["target"])[0] * 7e8                      # noqa: E731
        assert s["target"] > prev["target"] and s["cost_text"] == service.meso_text(full(s) - full(prev))
        assert prev["replaced_by"] == i and "replaced_by" not in s
    plain = service.target_roadmap(snap, 300.0, [], 100.0, 1e9, None, budget=500e9, flames=True, max_steps=300)
    assert all(s["path"] != "리턴작" for s in plain["steps"])                                 # 목표 로드맵 화면은 예전 그대로(chaos=False)


def test_budget_plan_puts_spread_and_traces_in_the_order_and_says_which_line_to_skip():
    """2026-12-06 사용자: '떡작도 넣어봐 — 다른 캐릭터들은 안 뜨고 제논만 뜨는 거 아니야?' — 업그레이드 화면 계획에도 주흔작·놀긍 떡작이
    주흔 1개 2700메소(기본)로 들어간다. 주문서는 되돌릴 수 없어, 뒤에서 '그 대신'으로 바뀐 앞 줄에는 바꾸는 줄 번호를 붙인다."""
    import dataclasses
    from server import service
    armor = ("모자", "상의", "하의", "신발", "망토", "어깨장식")
    for cls in ("제논", "나이트로드"):                                                     # 주스탯이 여럿인 직업만이 아니다
        snap = snapshot(bundle(cls))
        snap = dataclasses.replace(snap, equipment_presets={
            n: {k: (dataclasses.replace(v, scroll_left=v.upgrade_slots, scroll_done=0) if k in armor else v) for k, v in items.items()}
            for n, items in snap.equipment_presets.items()})
        r = service.budget_roadmap(snap, 300.0, [], 3e11, fragment_price=0)
        steps = r["steps"]
        assert r["trace_price"] == service.PLAN_TRACE_PRICE == 2700.0 and "주문의 흔적 1개 2700메소" in r["note"]
        assert any(s["path"] == "리턴작" and s.get("target") is None for s in steps), cls    # 놀긍 떡작이 계획에 있다
        final = {}
        for i, s in enumerate(steps, 1):
            if s["path"] in ("리턴작", "주흔작"):
                if s.get("replaces"):
                    assert s["slot"] in final                                                 # 바꾸는 줄 앞에는 같은 칸의 계획이 있다
                final[s["slot"]] = i
        for i, s in enumerate(steps, 1):
            if s["path"] in ("리턴작", "주흔작"):
                if final[s["slot"]] == i:
                    assert "replaced_by" not in s
                else:
                    assert s["replaced_by"] == final[s["slot"]]                              # 여러 번 바뀌어도 마지막 줄로
        side = {x["slot"]: x for x in r["scrolls"] + r["chaos"]}
        for slot, i in final.items():
            if slot in side:
                assert side[slot]["plan_step"] == i
