"""잠재 없는 템(2026-12-06 사용자: '잠재 없는 건 그냥 깡통으로 쓰라는 거야?' — 주문서·추옵까지 다 넣어야지).

잠재능력(에디셔널) 부여 주문서를 쓰면 레어가 붙으므로, 주문서 칸이 있는 잠재 없는 템은 레어부터 큐브 비용을 센다(주문서 값은 실측이
없어 비용에서 빼고 from_blank로 알린다). 주문서 칸이 없는 템(훈장·포켓·뱃지)과 시드링은 잠재를 붙일 수 없어 그대로 뺀다."""
import dataclasses

from agent.tools import _end_state, _end_state_notes
from engine.market.cube_value import expected_cost
from engine.market.recommend import _Planner
from engine.stats.evaluate import rank_settings
from helpers import bundle
from nexon.convert import snapshot
from server import service

SLOT = "모자"


def _with(snap, **change):
    """보스 세팅의 모자를 바꾼 스냅샷(잠재·에디를 지우고 change를 넣는다)."""
    setting = rank_settings(snap, service.boss(0.0), service.CATALOG)[0][0]
    presets = {n: dict(items) for n, items in snap.equipment_presets.items()}
    for items in presets.values():
        if SLOT in items:
            items[SLOT] = dataclasses.replace(items[SLOT], potentials=[], potential_grade=None, additional=[],
                                              additional_grade=None, after=[], **change)
    return dataclasses.replace(snap, equipment_presets=presets), setting


def _planner(snap, setting):
    return _Planner(snap, setting, service.boss(0.0), service.CATALOG, None)


def test_blank_item_with_scroll_slots_is_cubed_from_the_scroll_grade_and_says_so():
    """2026-12-07 사용자: '직작은 에픽 잠재부여 주문서 쓸텐데' — 윗잠은 에픽부터, 에디는 레어부터."""
    snap, setting = _with(snapshot(bundle("레테")))
    pl = _planner(snap, setting)
    it = pl.raw[SLOT]
    assert it.potentials == [] and it.potential_grade is None and it.upgrade_slots > 0
    assert SLOT in dict(pl.slots())
    for kind in ("잠재", "에디"):
        tiers = pl.tiers(SLOT, kind)
        assert tiers and all(t["from_blank"] for t in tiers), kind
        t = tiers[0]
        assert t["cube_cost"] == expected_cost(kind, it.level, {"잠재": "에픽", "에디": "레어"}[kind], t["grade"], t["reach_probability"])
    assert all(t["grade"] != "레어" for t in pl.tiers(SLOT, "잠재"))                 # 에픽으로 붙인 잠재를 레어로 낮추지 않는다


def test_items_that_cannot_hold_potential_stay_out():
    for change in ({"upgrade_slots": 0}, {"special_ring_level": 4}):      # 훈장·포켓·뱃지처럼 칸이 없거나, 시드링
        snap, setting = _with(snapshot(bundle("레테")), **change)
        assert SLOT not in dict(_planner(snap, setting).slots()), change


def test_items_with_potential_are_unchanged():
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, service.boss(0.0), service.CATALOG)[0][0]
    pl = _planner(snap, setting)
    for slot, it in pl.slots():
        if it.potentials:
            assert not any(t.get("from_blank") for t in pl.tiers(slot, "잠재")), slot


def test_end_state_names_the_scroll_and_each_kind():
    steps = [{"path": "스타포스", "slot": "신발", "name": "신", "from_star": 0, "to_star": 1, "cost": 1e8, "total_cost_text": "1억"},
             {"path": "스타포스", "slot": "신발", "name": "신", "from_star": 1, "to_star": 2, "cost": 1e8, "total_cost_text": "2억"},
             {"path": "큐브", "slot": "신발", "name": "신", "kind": "잠재", "grade": "에픽", "target": ["올스탯 +3%"], "from_blank": True, "cost": 2e8},
             {"path": "큐브", "slot": "신발", "name": "신", "kind": "에디", "grade": "에픽", "target": ["공격력 +11"], "from_blank": True, "cost": 3e8},
             {"path": "추옵", "slot": "신발", "name": "신", "target_main": 141.8, "cost": 1e7}]
    (row,) = _end_state(steps)
    assert row["do"].startswith("0→2성 + 잠재(빈 템, 에픽 주문서부터) → 에픽 올스탯 +3%")
    assert "에디(빈 템, 레어부터) → 에픽 공격력 +11" in row["do"] and row["do"].endswith("추옵 재설정(주스탯 환산 142 이상)")
    notes = _end_state_notes(steps)
    assert len(notes) == 2 and "에픽 잠재능력 부여 주문서" in notes[0] and "성공 확률은 비용에 없다" in notes[0]
    assert notes[1].startswith("'빈 템, 레어부터'(에디)")
    assert row["cost_text"] == "2억 + 2억 + 3억 + 1000만"


def test_spell_traces_join_the_target_plan_at_the_users_price():
    """2026-12-06 사용자: 주흔 기본값 2700으로 하고 변경 가능하게 — 남은 칸이 있는 템에 주흔작 후보, 비용 = 소모 주흔 × 시세."""
    from engine.market.events import Events
    snap, _ = _with(snapshot(bundle("레테")), scroll_left=8, scroll_done=0, upgrade_slots=8)
    off = service.target_roadmap(snap, 0.0, [], 100.0, 140.0, Events(), max_steps=400, flames=True, chaos=True)
    assert not any(s["path"] == "주흔작" for s in off["steps"])                     # 시세를 안 주면 넣지 않는다(화면 계획 그대로)
    on = service.target_roadmap(snap, 0.0, [], 100.0, 140.0, Events(), max_steps=400, flames=True, chaos=True, trace_price=2700.0)
    traces = [s for s in on["steps"] if s["path"] == "주흔작"]
    assert traces and all(s["cost"] == s["traces"] * 2700.0 and s["trace_price"] == 2700.0 for s in traces)
    slots = [s["slot"] for s in on["steps"] if s["path"] in ("주흔작", "리턴작")]
    assert len(slots) == len(set(slots))                                            # 부위마다 주문서 계획은 하나
    dear = service.target_roadmap(snap, 0.0, [], 100.0, 140.0, Events(), max_steps=400, flames=True, chaos=True, trace_price=27000.0)
    cheap = {s["slot"]: s for s in traces}
    for s in dear["steps"]:
        if s["path"] == "주흔작" and s["slot"] in cheap:
            assert s["cost"] == 10 * cheap[s["slot"]]["cost"] and s["traces"] == cheap[s["slot"]]["traces"]


def test_trace_price_is_read_from_what_the_user_said():
    from agent.conditions import read
    def one(t):
        return read([{"role": "user", "content": t}]).trace_price
    assert one("주흔 3000") == 3000 and one("주흔 개당 2500메소") == 2500 and one("주흔 2,700") == 2700
    assert one("주흔 1000개당 270만") == 2700 and one("주흔은 0.3만") == 3000
    assert one("주흔 24000개 있어") is None and one("조각 700만") is None
    assert "trace_price=3000" in read([{"role": "user", "content": "주흔 3000"}]).line()


def test_end_state_names_spell_traces():
    steps = [{"path": "주흔작", "slot": "모자", "name": "모", "pct": 100, "stat": "LUK", "slots": 12, "traces": 10200,
              "trace_price": 2700.0, "cost": 10200 * 2700.0}]
    (row,) = _end_state(steps)
    assert row["do"] == "주흔 100% LUK작 12칸(주흔 10,200개)" and row["cost_text"] == "2754만"
    assert _end_state_notes(steps) == ["주흔작 비용 = 주흔 개수 × 2700메소"]


def test_white_scroll_options_repeat_each_slot_until_it_succeeds():
    """2026-12-06 사용자: 순백까지 넣어야지 — 순백 100% = 주흔 20,000개로 실패 칸 1회 복구(넥슨 가이드). 칸마다 평균 1/p장, (1-p)/p번 복구."""
    from engine.market.scroll_paths import WHITE_TRACES, options, white_options
    from engine.stats.jobs import job_profile
    snap, setting = _with(snapshot(bundle("레테")), scroll_left=8, scroll_done=0, upgrade_slots=8)
    it, job = _planner(snap, setting).raw[SLOT], job_profile(snap.character_class)
    plain = {(o["pct"], o["stat"]): o for o in options(it, job.mains, job.attack)}
    whites = white_options(it, job.mains, job.attack)
    assert whites and all(o["pct"] < 100 for o in whites)
    for o in whites:
        base, p = plain[(o["pct"], o["stat"])], o["pct"] / 100
        assert o["whites"] == 8 * (1 - p) / p
        assert o["traces"] == round(base["traces"] / p + o["whites"] * WHITE_TRACES)
        assert o["expected"] == base["all_success"]                       # 결과는 전부 성공(4번째 성공 공/마 +1 포함)


def test_spread_plans_put_one_chaos_scroll_on_every_slot():
    """놀긍 떡작: 칸마다 한 장, 옵션마다 평균 +1.78(넥슨 확률 공개).
    100% 놀긍 = 칸 수 × 3억. 60% 놀긍(50만, 2026-12-06 사용자 확인) = 실패 칸은 순백(주흔 20,000개)으로 복구 — 분포는 같다고 가정."""
    from engine.market.scroll_paths import _MEAN, WHITE_TRACES, chaos_setup, spread_plans
    from engine.stats.jobs import job_profile
    snap, setting = _with(snapshot(bundle("레테")), scroll_left=8, scroll_done=0, upgrade_slots=8)
    it, job = _planner(snap, setting).raw[SLOT], job_profile(snap.character_class)
    c = chaos_setup(it, job)
    (full,) = spread_plans(it, job)                                       # 주흔 시세가 없으면 60%(순백 값)를 셀 수 없다
    assert full["target"] is None and full["chaos_pct"] == 100 and full["cost"] == 8 * 300_000_000
    assert full["expected"][job.attack] == _MEAN * 8 and set(full["expected"]) == set(c["keys"])
    _, sixty = spread_plans(it, job, trace_price=2700.0)
    assert sixty["chaos_pct"] == 60 and sixty["assumed"] and sixty["expected"] == full["expected"]
    assert sixty["whites"] == 8 * 0.4 / 0.6
    assert sixty["cost"] == 8 / 0.6 * 500_000 + sixty["whites"] * WHITE_TRACES * 2700.0


def test_pc_bang_items_get_no_scrolls_but_keep_flames():
    """2026-12-06 사용자: PC방 템은 주문서 작이 안 된다(추옵은 된다)."""
    from engine.market.scroll_paths import chaos_setup, options, spread_plans, white_options
    from engine.stats.jobs import job_profile
    snap, setting = _with(snapshot(bundle("레테")), scroll_left=8, scroll_done=0, upgrade_slots=8)
    it, job = _planner(snap, setting).raw[SLOT], job_profile(snap.character_class)
    pc = dataclasses.replace(it, name="도미네이터 펜던트", potentials=["올스탯 +6%", "크리티컬 확률 +6%"])
    assert options(it, job.mains, job.attack) and chaos_setup(it, job)
    assert options(pc, job.mains, job.attack) == [] and white_options(pc, job.mains, job.attack) == []
    assert chaos_setup(pc, job) is None and spread_plans(pc, job, 2700.0) == []


def test_end_state_names_white_and_spread():
    steps = [{"path": "주흔작", "slot": "모자", "name": "모", "pct": 15, "stat": "올스탯", "slots": 8, "traces": 950_000,
              "trace_price": 2700.0, "white": True, "whites": 45.33, "cost": 1},
             {"path": "리턴작", "slot": "신발", "name": "신", "target": None, "slots": 8, "mode": "남은 칸", "cost": 1},
             {"path": "리턴작", "slot": "장갑", "name": "장", "target": None, "slots": 8, "mode": "남은 칸", "chaos_pct": 60,
              "whites": 5.333, "assumed": True, "cost": 1}]
    a, b, c = _end_state(steps)
    assert c["do"] == "놀긍 60% 떡작 8칸(순백 평균 5.3장)"
    assert a["do"] == "주흔 15% 올스탯작 8칸(순백 평균 45.3장·주흔 950,000개)"
    assert b["do"] == "놀긍 100% 떡작 8칸"
    # 2026-12-06 운영: 가정을 부위마다 되풀이하던 긴 줄을 모델이 표로 옮기며 떡작·추옵을 통째로 뺐다 — 가정은 표 아래 한 번
    assert _end_state_notes(steps) == [
        "놀긍 60% 떡작: 칸마다 놀긍 60%, 실패 칸은 순백으로 복구 — 성공 분포는 100% 놀긍과 같다고 가정",
        "놀긍 100% 떡작: 칸마다 놀긍 100% 한 장, 리턴 없이",
        "주흔작 비용 = 주흔 개수 × 2700메소 — 순백은 실패 칸을 복구해 전부 성공할 때까지의 평균"]


def test_xenon_plan_can_swap_a_cheap_single_stat_trace_for_a_stronger_scroll_plan():
    """2026-12-06 사용자: '행복누림공익 제논인데 STR작하라고 나오는데 맞아?' — 부위마다 처음 고른 주문서 계획에 묶여, 싸서 억당이 높은
    100% 한 스탯 작이 먼저 뽑히면 제논(STR·DEX·LUK 모두 주스탯)에게 훨씬 센 놀긍 떡작·올스탯 30%로 갈 수 없었다.
    rescroll이면 '그 대신'을 더 드는 비용으로 고르고, AI 결과는 부위마다 마지막 계획 하나(비용은 합친 값)."""
    from agent.tools import ToolBox, _end_state
    from engine.market.events import Events
    snap = snapshot(bundle("제논"))                                                   # 픽스처는 23성 완작 — 방어구 칸을 새 템처럼 되돌린다
    armor = ("모자", "상의", "하의", "신발", "망토", "어깨장식")
    snap = dataclasses.replace(snap, equipment_presets={
        n: {k: (dataclasses.replace(v, scroll_left=v.upgrade_slots, scroll_done=0) if k in armor else v) for k, v in items.items()}
        for n, items in snap.equipment_presets.items()})
    args = dict(max_steps=400, flames=True, chaos=True, trace_price=2700.0, spread=True)
    off = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), budget=3e11, **args)
    on = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), budget=3e11, rescroll=True, **args)
    assert on["final_ratio"] >= off["final_ratio"]                                    # 같은 돈으로 덜 오르지 않는다
    swaps = [s for s in on["steps"] if s.get("replaces")]
    assert swaps                                                                      # 이 픽스처에서 실제로 바꾼 부위가 있다
    for s in swaps:
        before = [t for t in on["steps"][:on["steps"].index(s)] if t["slot"] == s["slot"] and t["path"] in ("주흔작", "리턴작")]
        assert before and s["cost"] > 0                                               # 앞 계획이 있고, 더 드는 만큼만 센다
    rows = _end_state(on["steps"])
    for slot in {s["slot"] for s in swaps}:
        (row,) = [r for r in rows if r["slot"] == slot]
        assert row["do"].count("주흔 ") + row["do"].count("놀긍 ") == 1                # 부위마다 주문서 계획은 한 줄
    singles = [s for s in on["steps"] if s["path"] == "주흔작" and s.get("stat") in ("STR", "DEX", "LUK")]
    assert all(s["stat_any"] == "STR·DEX·LUK" for s in singles)
    r = ToolBox(lambda n, date=None: snap, market=lambda: []).run("target_roadmap", {"name": "x", "target_gain_pct": 30})
    assert "error" not in r and not any("STR작" in e["do"] for e in r["end_state"])


def test_plan_can_raise_a_cheaper_cube_grade_later():
    """2026-12-06 사용자: '21성 19성이 맞아? 잠재는 에픽으로 되어있던데?' — 부위·잠재 종류마다 큐브 후보가 하나라, 싸서 억당이 높은
    낮은 등급이 먼저 뽑히면 그 부위가 거기 묶였고 남은 돈은 억당이 더 낮은 스타포스로 갔다(운영 행복누림공익: 방어구 에픽 + 21성).
    recube면 고른 뒤 더 높은 등급을 '그 대신'(처음 등급부터의 평균 − 이미 쓴 큐브 비용)으로 다시 견준다."""
    from engine.market.events import Events
    armor = ("모자", "상의", "하의", "신발", "망토", "어깨장식", "장갑")
    snap = snapshot(bundle("레테"))                                                   # 방어구 잠재를 지운 레테(빈 잠재 → 레어부터)
    snap = dataclasses.replace(snap, equipment_presets={
        n: {k: (dataclasses.replace(v, potentials=[], potential_grade=None) if k in armor else v) for k, v in items.items()}
        for n, items in snap.equipment_presets.items()})
    args = dict(max_steps=600, flames=True, chaos=True, trace_price=2700.0, spread=True, rescroll=True)
    off = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), budget=1e11, **args)
    on = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), budget=1e11, recube=True, **args)
    assert on["final_ratio"] > off["final_ratio"]                                     # 같은 돈으로 더 오른다
    hat = [s for s in off["steps"] if s["path"] == "큐브" and s["slot"] == "모자" and s["kind"] == "잠재"]
    assert [s["grade"] for s in hat] == ["유니크"]                                    # 끄면 모자가 유니크에 묶인다(이 픽스처·예산)
    ups = [s for s in on["steps"] if s["path"] == "큐브" and s["slot"] == "모자" and s["kind"] == "잠재"]
    order = ("레어", "에픽", "유니크", "레전드리")
    assert [s["grade"] for s in ups][-1] == "레전드리" and len(ups) > 1
    assert all(order.index(b["grade"]) > order.index(a["grade"]) for a, b in zip(ups, ups[1:]))
    assert all(s.get("replaces") and s["cost"] > 0 for s in ups[1:])                 # 더 드는 만큼만 센다
    assert abs(sum(s["cost"] for s in ups) - ups[-1]["cube_cost"]) < 1                      # 합치면 처음부터 그 등급으로 간 평균과 같다
    (row,) = [r for r in _end_state(on["steps"]) if r["slot"] == "모자"]
    assert row["do"].count("잠재") == 1 and "→ 레전드리 " in row["do"]                # 마지막 목표 하나
