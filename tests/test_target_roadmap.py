"""목표 배율 로드맵(2026-10-09): 지금 보스 배율(예: MapleScouter 익스트림 스우 34.52%)에서 목표(50%)까지,
억당 효율 순으로 업그레이드를 쌓는다. 스타포스는 같은 부위를 한 성씩 이어서 올린다."""
import pytest

from engine.market.events import Events
from engine.market.target_roadmap import target_roadmap
from engine.stats.evaluate import rank_settings
from engine.stats.metrics import BossProfile
from engine.stats.sets import SetCatalog
from helpers import bundle
from nexon.convert import snapshot

CAT, BOSS = SetCatalog.load(), BossProfile("기준", 300.0)


def _run(current=34.52, target=50.0, **kw):
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    return snap, target_roadmap(snap, setting, BOSS, CAT, Events(**kw), [], current, target)


def test_steps_are_ordered_and_cumulative_ratio_grows():
    _, r = _run(target=40.0)
    steps = r["steps"]
    assert steps and r["needed_multiplier"] == pytest.approx(40.0 / 34.52)
    ratios = [s["ratio_after"] for s in steps]
    assert ratios == sorted(ratios) and ratios[0] > 34.52
    costs = [s["total_cost"] for s in steps]
    assert costs == sorted(costs)
    assert r["reached"] == (ratios[-1] >= 40.0)


def test_starforce_chains_one_star_at_a_time_on_same_slot():
    _, r = _run(target=80.0)
    sf = [s for s in r["steps"] if s["path"] == "스타포스"]
    by_slot = {}
    for s in sf:
        by_slot.setdefault(s["slot"], []).append((s["from_star"], s["to_star"]))
    for slot, seq in by_slot.items():
        assert all(b == a + 1 for a, b in seq), (slot, seq)          # 한 성씩
        assert all(seq[i][1] == seq[i + 1][0] for i in range(len(seq) - 1)), (slot, seq)  # 이어서


def test_each_cube_slot_kind_used_at_most_once():
    _, r = _run(target=80.0)
    keys = [(s["slot"], s.get("kind")) for s in r["steps"] if s["path"] == "큐브"]
    assert len(keys) == len(set(keys))


def test_already_reached_returns_no_steps():
    _, r = _run(current=60.0, target=50.0)
    assert r["steps"] == [] and r["reached"] is True


def test_scouter_payload_combines_equipment_changes():
    from server.service import target_roadmap as service_target
    snap = snapshot(bundle("레테"))
    out = service_target(snap, 300.0, [], current_ratio=34.52, target_ratio=40.0)
    p = out["scouter"]
    assert p and "name" in p and p["job"] == "레테" and p["fields"]  # 픽스처는 이름을 지운 데이터
    assert p["slot"] == "로드맵" and any(v for v in p["fields"].values())
    assert out["equipment_steps"] >= 1


def test_api_and_agent_tool(tmp_path):
    from fastapi.testclient import TestClient
    from agent.tools import TOOL_DEFS, ToolBox
    from server.app import create_app
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3")))
    r = c.get("/api/character/x/target-roadmap?target_gain=15").json()
    assert r["steps"] and r["steps"][0]["cost_text"] and r["scouter"]["fields"]
    assert r["current_ratio"] == 100.0 and r["target_ratio"] == 115.0      # 지금 실딜 = 100(우리 계산값, 2026-12-04)
    assert "다른 계산기의 배율이 아니에요" in r["note"]
    assert c.get("/api/character/x/target-roadmap?target_gain=0").status_code == 400
    old = c.get("/api/character/x/target-roadmap?current_ratio=34.52&target_ratio=40").json()   # 옛 MapleScouter 배율은 쓰지 않는다
    assert old["current_ratio"] == 100.0
    assert "target_roadmap" in {t["name"] for t in TOOL_DEFS}
    box = ToolBox(lambda name, date=None: snapshot(bundle("레테")))
    out = box.run("target_roadmap", {"name": "x", "target_gain_pct": 15})
    assert out["steps"] and "scouter" not in out and out["target_ratio"] == 115.0
    assert "error" in box.run("target_roadmap", {"name": "x", "target_gain_pct": 0})


def test_crit_rate_below_100_lowers_index():
    """2026-10-09 실사이트: 로드맵이 크확 줄을 빼 크확 94%가 됐는데(MapleScouter '크확 100%미만!!') 엔진은 크확 100% 고정이었다."""
    from types import SimpleNamespace
    from engine.stats import metrics
    job = SimpleNamespace(mains=("STR",), subs=("DEX",), attack="ATK")
    orig = metrics.stat_attack
    metrics.stat_attack = lambda pred, job, part: 1.0
    try:
        mk = lambda cr: SimpleNamespace(dmg=0.0, boss=0.0, cd=50.0, cr=cr, ied=0.0)  # noqa: E731
        full, over, low = (metrics.boss_index(mk(0.0), job, "x", BossProfile("b", 0.0), crit_rate=c) for c in (100.0, 120.0, 94.0))
        default = metrics.boss_index(mk(69.0), job, "x", BossProfile("b", 0.0))  # 스탯창 크확(렌 69%)은 쓰지 않는다
    finally:
        metrics.stat_attack = orig
    assert full == pytest.approx(1.85) and over == full and default == full  # 100% 이상·기본값은 같다
    assert low == pytest.approx(1 + 0.94 * 0.85) and low < full    # 100% 밑은 치명타가 덜 터진다


def test_crit_loss_counts_only_below_100_percent():
    """스탯창 크확(직업 스킬 크확이 빠진 값)이 100%를 넘으면 그 여유만큼은 줄어도 손해가 아니다(2026-10-17 점검:
    레테 보스 세팅 예측 크확 103%인데 '크리티컬 확률 +3%' 줄을 빼면 -1.65%로 잡았다). 여유보다 더 줄면 손해."""
    import copy
    import dataclasses
    from engine.market.recommend import _Planner, with_additional
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    pl = _Planner(snap, setting, BOSS, CAT, None)
    em = pl.raw["엠블렘"]
    assert "크리티컬 확률 +3%" in em.additional
    lines = [x for x in em.additional if x != "크리티컬 확률 +3%"]
    no_crit_line = pl.ev.index({**pl.items, "엠블렘": with_additional(em, lines, snap.level)})
    without_line_and_other = with_additional(em, lines, snap.level)
    # 크확이 여유(3%)보다 많이 줄면 손해
    stats = copy.deepcopy(without_line_and_other.stats)
    stats.cr -= 10
    much_less = pl.ev.index({**pl.items, "엠블렘": dataclasses.replace(without_line_and_other, stats=stats)})
    assert much_less < no_crit_line
    # 크확 3% 줄만 빼면(여유 안) 남은 줄 차이만 남는다 — 크확 손해로 줄지 않는다
    stats0 = copy.deepcopy(em.stats)
    stats0.cr -= 3
    same_lines_less_crit = pl.ev.index({**pl.items, "엠블렘": dataclasses.replace(em, stats=stats0)})
    assert same_lines_less_crit == pytest.approx(pl.base)


def test_roadmap_keeps_crit_rate_by_default():
    """MapleScouter는 크확 100% 미만이면 결과를 안 보여 준다 — 기본 로드맵은 크확을 깎는 큐브를 고르지 않는다."""
    from server.service import target_roadmap as service_target
    out = service_target(snapshot(bundle("레테")), 300.0, [], current_ratio=34.52, target_ratio=50.0)
    assert out["scouter"]["fields"]["크리티컬 확률"] >= 0
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    free = target_roadmap(snap, setting, BOSS, CAT, Events(), [], 34.52, 50.0, keep_crit=False)
    assert any(s["slot"] == "엠블렘" and s["path"] == "큐브" for s in free["steps"])  # 끄면 크확을 내주는 교환도 고른다


def test_budget_mode_fills_the_budget_and_skips_what_it_cannot_afford():
    """2026-11-23: 예산 모드 — 남은 돈으로 못 사는 단계는 건너뛰고 그다음 효율 단계로 채운다. 예산을 넘지 않는다."""
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    # 35억: 32억대까지 쌓은 뒤 6억대 심볼이 안 들어가 건너뛰고 2억짜리 추옵으로 이어진다. 2026-11-29 전에는 50억으로 봤는데,
    # 그때 건너뛰던 보조무기 큐브(방무 줄)가 스킬별 방무 반영으로 순서가 뒤로 밀려 50억에서는 건너뛴 뒤 이어지는 단계가 없어졌다
    budget = 3_500_000_000
    r = target_roadmap(snap, setting, BOSS, CAT, Events(), [], 100.0, 1e9, budget=budget, flames=True)
    assert r["steps"] and r["total_cost"] <= budget
    skipped = r["skipped_first"]
    assert skipped and skipped["cost"] > budget - r["steps"][-1]["total_cost"]
    # 건너뛴 뒤에도 더 싼 단계를 이어서 쌓았다(앞에서 자르기만 하면 34억대에서 멈춘다)
    assert any(s["per_100m"] < skipped["per_100m"] for s in r["steps"])
    mults = [s["multiplier"] for s in r["steps"]]
    assert mults == sorted(mults) and mults[0] > 1


def test_flames_join_only_when_asked_and_target_mode_is_unchanged():
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    plain = target_roadmap(snap, setting, BOSS, CAT, Events(), [], 34.52, 36.0)
    assert "추옵" not in {s["path"] for s in plain["steps"]} and plain["skipped_first"] is None
    with_flames = target_roadmap(snap, setting, BOSS, CAT, Events(), [], 100.0, 1e9, budget=5_000_000_000, flames=True)
    flame_slots = [s["slot"] for s in with_flames["steps"] if s["path"] == "추옵"]
    assert flame_slots and len(flame_slots) == len(set(flame_slots))  # 부위마다 한 번


def test_budget_roadmap_route_answers_how_far_the_budget_goes(tmp_path):
    """화면의 '내 예산' 칸이 부르는 API(2026-11-23) — AI 도구와 같은 계산."""
    from fastapi.testclient import TestClient
    from server.app import create_app
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3")))
    r = c.get("/api/character/레테/budget-roadmap", params={"budget": 5_000_000_000})
    assert r.status_code == 200
    body = r.json()
    assert body["budget_text"] == "50억" and body["steps"] and body["gain_pct"] > 0
    assert body["spent_text"] == body["steps"][-1]["total_cost_text"]
    assert c.get("/api/character/레테/budget-roadmap", params={"budget": 50}).status_code == 400


def test_plan_without_budget_lists_the_first_steps_and_marks_buyable_cube_steps(tmp_path):
    """2026-11-23 사용자: 계획 하나로 합친다 — 메소를 안 넣어도 효율 순서 앞 단계가 나오고, 큐브 단계는 경매장에서 살 수 있는지 알려 준다."""
    from fastapi.testclient import TestClient
    from server import service
    from server.app import create_app
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3")))
    body = c.get("/api/character/레테/budget-roadmap").json()
    assert body["budget"] is None and body["budget_text"] is None and body["left_text"] is None
    assert len(body["steps"]) == service.PLAN_STEPS
    eff = [s["per_100m"] for s in body["steps"]]
    assert eff[0] == max(eff)
    # 2026-11-29: HEXA 스탯 종류 바꾸기가 계획에 들어오면서 첫 큐브 단계가 16번째 밖(17번째)으로 밀렸다 — 큐브 단계의 표시는 24단계에서 본다
    # 2026-12-06: 계획에 HEXA 코어(조각 기본 700만)가 들어오면서 큐브 단계가 24단계 밖으로 밀렸다 — 큐브 표시는 HEXA를 뺀 계획에서 본다
    # (HEXA가 든 계획은 tests/test_hexa_core.py::test_plan_screen_includes_skill_cores_with_the_default_fragment_price)
    cube = [s for s in c.get("/api/character/레테/budget-roadmap", params={"steps": 24, "fragment_price": 0}).json()["steps"] if s["path"] == "큐브"]
    assert cube and all(s["route"] in ("경매장", "큐브") and s["target"] and s["lines_good"] for s in cube)
    assert len(c.get("/api/character/레테/budget-roadmap", params={"steps": 1}).json()["steps"]) == 1
    assert c.get("/api/character/레테/budget-roadmap", params={"steps": 0}).status_code == 400


def test_plan_always_names_the_best_auction_buyable_cube_step():
    """2026-11-23 실제 캐릭터: 계획 16단계가 추옵·스타포스·심볼뿐이라 경매장으로 이어지는 줄이 없었다 → auction_pick을 따로 준다."""
    from server import service
    snap = snapshot(bundle("레테"))
    r = service.budget_roadmap(snap, 300.0, [], steps=2)
    assert all(s["path"] != "큐브" for s in r["steps"])            # 앞의 두 줄에는 큐브가 없다
    pick = r["auction_pick"]
    assert pick["path"] == "큐브" and pick["route"] == "경매장" and pick["target"] and pick["cost_text"]


def test_budget_plan_offers_the_hexa_stat_type_change_and_never_mixes_it_with_a_reset():
    """2026-11-29: 추천 조합에는 'HEXA 스탯 종류 바꾸기'가 있는데 업그레이드 계획에는 없었다 — 26성 유저(운영 실측)는 3억에 +0.56%로
    억당 효율이 가장 높은 줄인데 계획 1번이 '펜던트 18→19성(억당 +0.005%)'이었다. 방어율 380%의 저장해 둔 레테는 +0.85%쯤(3억)이다."""
    from helpers import bundle
    from nexon.convert import snapshot
    from server import service
    snap = snapshot({**bundle("레테"), "character/skill_hyperpassive": {"character_skill": [
        {"skill_name": "이딕트-이그노어 가드", "skill_level": 1, "skill_effect": "방어율 무시 20% 증가"}]}})
    r = service.budget_roadmap(snap, 380.0, None, 300e8)
    tc = [s for s in r["steps"] if s["path"] == "HEXA 스탯 종류"]
    assert len(tc) == 1 and tc[0]["name"] == "HEXA 스탯 종류 바꾸기" and tc[0]["labels"]
    assert tc[0]["delta_pct"] == pytest.approx(0.85, abs=0.1)
    assert all(" → " in lab for lab in tc[0]["labels"])
    assert not [s for s in r["steps"] if s["path"] == "HEXA 스탯"]           # 종류를 바꾼 계획에는 초기화·강화 계속을 같이 넣지 않는다
    plain = service.budget_roadmap(snap, 300.0, None, 300e8)
    assert not [s for s in plain["steps"] if s["path"] == "HEXA 스탯 종류"]   # 방어율 300%에서는 지금 배치가 최선(+0.06%)이라 넣지 않는다


def _belt_listing(price):
    """판매 완료 시세 한 줄(tools/import_auction_sold 변환) — 22성 INT 3줄 자쿰 벨트."""
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
    from import_auction_sold import convert
    return convert({"p": price, "d": "2026-12-07", "s": 22, "nm": "분노한 자쿰의 벨트", "f": {"INT": 68}, "sc": {"마력": 16},
                    "pg": "레전드리", "pl": ["INT +12%", "INT +12%", "INT +9%"], "ag": "레전드리", "al": ["마력 +14", "INT +9%", "INT +7%"]})


def test_plan_buys_from_sold_prices_and_only_once_per_slot():
    # 2026-12-08 사용자: 계획(목표·예산)에 경매장 구매도 — 같은 템이 싸게 팔렸으면 강화보다 사는 게 먼저
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    obs = [_belt_listing(1e8)]
    r = target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, max_steps=60, budget=500e8)
    buys = [s for s in r["steps"] if s["path"] == "구매"]
    assert len(buys) == 1 and buys[0]["slot"] == "벨트" and buys[0]["listing"]["starforce"] == 22 and buys[0]["sold"]
    i = r["steps"].index(buys[0])
    assert all(s["path"] == "스타포스" for s in r["steps"][i + 1:] if s.get("slot") == "벨트")   # 산 뒤에는 산 템의 스타포스만
    none = target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, max_steps=60, budget=500e8, purchases=False)
    assert not any(s["path"] == "구매" for s in none["steps"])


def _forced_belt_star(**kw):
    """벨트 스타포스를 먼저 하게 한 계획(prefer) — 그다음 사는 벨트는 '그 대신'이어야 한다."""
    from unittest import mock
    import engine.market.target_roadmap as T
    orig = T.target_roadmap

    def first_star(*a, **k):
        return orig(*a, **{**k, "prefer": ("스타포스", "벨트")})
    return mock.patch.object(T, "target_roadmap", first_star)


def test_buying_a_slot_already_upgraded_counts_only_the_extra_cost(tmp_path):
    # 0성 템은 0→1성이 싸서 먼저 뽑힌다 — 그 부위를 막으면 18성 매물을 못 봤다(행복누림공익 어깨 4억 +4.9%). '그 대신 사기'로 견준다
    from server import service
    snap = snapshot(bundle("레테"))
    with _forced_belt_star():
        r = service.budget_roadmap(snap, 300.0, [_belt_listing(5e8)], budget=300e8)
    first, buy = r["steps"][0], next(i for i, s in enumerate(r["steps"]) if s["path"] == "구매")
    assert first["slot"] == "벨트" and first["path"] == "스타포스" and buy > 0
    b = r["steps"][buy]
    assert b["replaces"] and b["price"] == 5e8 and b["replaced_cost"] == pytest.approx(first["cost"])
    assert b["cost"] == pytest.approx(5e8 - first["cost"])                          # 더 드는 만큼
    assert first["replaced_by"] == buy + 1 and first["replaced_by_buy"]               # 앞 강화 줄은 건너뛴다
    assert b["listing"]["potential_lines"] == ["INT +12%", "INT +12%", "INT +9%"]


def test_flame_on_a_slot_does_not_block_buying_it_later():
    # 2026-12-08 운영 로그: 신발 추옵 1686만 하나 때문에 그 부위를 못 사게 막아 0→19성 66억 + 큐브 45억이 계획에 들어갔다.
    # 추옵(곱한 배율)은 사면 나눠서 되돌리고, 추옵 값도 '그 대신'에 넣는다
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    r = target_roadmap(snap, setting, BOSS, CAT, Events(), [_belt_listing(5e8)], 100.0, 1e9, max_steps=60, budget=500e8,
                       flames=True, prefer=("추옵", "벨트"))
    first = r["steps"][0]
    assert first["slot"] == "벨트" and first["path"] == "추옵"
    buy = next(s for s in r["steps"] if s["path"] == "구매")
    belt_before = [s for s in r["steps"][:r["steps"].index(buy)] if s.get("slot") == "벨트"]
    assert buy["slot"] == "벨트" and buy["replaces"]
    assert buy["replaced_cost"] == pytest.approx(sum(s["cost"] for s in belt_before))    # 추옵 값까지 '그 대신'
    prev = r["steps"][r["steps"].index(buy) - 1]["ratio_after"]
    assert buy["ratio_after"] == pytest.approx(prev * (1 + buy["delta_pct"] / 100), rel=1e-6)   # 되돌린 추옵 배율이 실딜에 맞게 들어갔다


def test_a_bought_slot_can_be_bought_again_with_a_stronger_listing():
    # 2026-12-08 사용자: '앱솔 뚝 같은 걸 끼는 걸 보니 세팅을 안 보는 것 같다' — 억당이 좋은 싼 템을 먼저 사면 그 부위가 막혀
    # 나중에 더 센 템(세트 유지)으로 못 갔다. 산 부위도 '그 대신'(그 부위에 쓴 메소를 뺀 더 드는 만큼) 다시 산다
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
    from import_auction_sold import convert
    from server import service
    cheap = convert({"p": 2e8, "d": "2026-12-07", "s": 18, "nm": "분노한 자쿰의 벨트", "f": {"INT": 60}, "sc": {"마력": 2},
                     "pg": "유니크", "pl": ["INT +9%", "INT +6%", "INT +6%"], "ag": "에픽", "al": ["마력 +11", "INT +4%", "INT +2%"]})
    snap = snapshot(bundle("레테"))
    r = service.budget_roadmap(snap, 300.0, [cheap, _belt_listing(80e8)], budget=500e8)
    buys = [(i, s) for i, s in enumerate(r["steps"]) if s["path"] == "구매" and s["slot"] == "벨트"]
    assert len(buys) == 2 and buys[0][1]["price"] == 2e8 and buys[1][1]["price"] == 80e8
    (i0, b0), (i1, b1) = buys
    spent = sum(s["cost"] for s in r["steps"][i0:i1] if s.get("slot") == "벨트")    # 산 값 + 산 뒤 강화
    assert b1["replaces"] and b1["replaced_cost"] == pytest.approx(b0["price"] + spent - b0["cost"])
    assert b1["cost"] == pytest.approx(80e8 - b1["replaced_cost"])
    assert b0["replaced_by"] == i1 + 1 and b0["replaced_by_buy"]                     # 앞 구매 줄은 건너뛴다


def test_end_state_drops_work_on_a_slot_that_is_bought_later():
    from agent.tools import _end_state
    steps = [{"path": "스타포스", "slot": "벨트", "name": "옛 벨트", "from_star": 0, "to_star": 17, "cost": 3e8, "cost_text": "3억"},
             {"path": "구매", "slot": "벨트", "name": "분노한 자쿰의 벨트", "cost": 7e8, "price": 10e8, "replaces": True, "replaced_cost": 3e8,
              "listing": {"starforce": 22, "potential_lines": ["INT +12%"], "additional": []}, "sold": True, "seen_at": 1796569200.0},
             {"path": "스타포스", "slot": "벨트", "name": "분노한 자쿰의 벨트", "from_star": 22, "to_star": 23, "cost": 5e8, "cost_text": "5억"}]
    rows = _end_state(steps)
    assert [r["name"] for r in rows] == ["분노한 자쿰의 벨트"]                 # 옛 벨트 0→17성은 하지 않는다
    assert rows[0]["do"].startswith("경매장에서 사기 — 22성 · 잠재 INT +12% (12/7 판매 완료가)") and "22→23성" in rows[0]["do"]
    assert rows[0]["cost_text"].startswith("10억")                              # 산 값은 매물 값 그대로


def test_plan_note_shows_numbers_not_field_names():
    """2026-12-09 화면 확인: 업그레이드 계획 안내문에 'erda_used개가 있다고 봤어요'·'next_step은 …'처럼 응답 칸 이름이 그대로 보였고,
    구매가 계획에 들어간 뒤에도 '경매장 구매는 들어 있지 않아요'라고 적혀 있었다."""
    import re

    from server import service
    snap = snapshot(bundle("레테"))
    r = service.budget_roadmap(snap, 300.0, [], steps=2)
    assert not re.search(r"[a-z]+_[a-z_]+", r["note"]), r["note"]             # snake_case 칸 이름이 사람에게 보이면 안 된다
    assert f"{r['erda_used']}개가 있다고 봤어요" in r["note"]
    assert "경매장 구매는 들어 있지 않아요" not in r["note"]


def test_a_buy_cheaper_than_what_the_slot_already_cost_stays_json_safe():
    """2026-12-09 검토: 벨트 강화에 쓴 돈보다 싼 매물을 '그 대신' 사면 비용이 음수라 per_100m이 inf였다 —
    FastAPI JSON(allow_nan=False)에서 예산 계획 API가 500을 냈고, 비용 글은 '-1조 9993억'으로 나왔다."""
    import json
    import math

    from server import service
    snap = snapshot(bundle("레테"))
    with _forced_belt_star():
        r = service.budget_roadmap(snap, 300.0, [_belt_listing(2e4)], budget=300e8)
    json.dumps(r, allow_nan=False)                                          # inf·nan이 있으면 ValueError
    buy = next(s for s in r["steps"] if s["path"] == "구매")
    assert buy["replaces"] and buy["cost"] < 0 and math.isfinite(buy["per_100m"])
    assert buy["cost_text"].startswith("-") and "조" not in buy["cost_text"]


def test_meso_text_writes_negative_amounts_plainly():
    from server.service import meso_text
    assert meso_text(-669_035_722) == "-6억 6903만"
    assert meso_text(-5e8) == "-5억"
    assert meso_text(3e12) == "3조"


def test_plans_say_which_equipment_slots_are_empty():
    """2026-12-09 페르소나 점검(입문 유저): 장비 칸이 여럿 빈 캐릭터에 계획이 '귀고리 큐브 5억'만 권하고 빈 칸은 말하지 않았다."""
    from server import service
    hero = snapshot(bundle("히어로"))                                   # 모자·상의·장갑 등 방어구와 보조무기·엠블렘이 비어 있는 캐릭터
    r = service.budget_roadmap(hero, 300.0, [], budget=1_000_000_000)
    assert {"모자", "상의", "장갑", "보조무기", "엠블렘"} <= set(r["empty_slots"]) and "무기" not in r["empty_slots"]
    assert f"장비 칸 {len(r['empty_slots'])}곳" in r["empty_note"] and "빈 칸에 템을 채우는 것" in r["empty_note"]
    full = snapshot(bundle("레테"))
    assert "empty_slots" not in service.budget_roadmap(full, 300.0, [], budget=1_000_000_000)   # 다 낀 캐릭터에는 붙이지 않는다


def test_plans_that_push_past_22_stars_say_swapping_gear_was_not_compared():
    """고자본 유저: 목표가 높으면 지금 템을 23성 이상으로 올리는 줄이 나온다(아케인 22→24성 1,166억).
    윗등급 템으로 갈아타는 쪽은 시세가 있는 매물만 후보라 빠질 수 있으니, 그 사실을 계획 주의에 적는다."""
    from agent.tools import ToolBox

    tb = ToolBox(lambda name, date=None: snapshot(bundle("비숍")), market=lambda: [])
    r = tb.run("target_roadmap", {"name": "비숍", "target_gain_pct": 30})
    assert r["reached"]
    assert any("23성 이상" in n and "갈아타" in n for n in r["end_state_notes"])
    low = ToolBox(lambda name, date=None: snapshot(bundle("나이트로드")), market=lambda: [])
    r = low.run("target_roadmap", {"name": "나이트로드", "target_gain_pct": 5})
    assert not any("23성 이상" in n for n in r["end_state_notes"])                         # 낮은 구간 계획에는 붙지 않는다


def _sold(name, star, price, grade="레전드리", lines=("INT +12%", "INT +12%", "INT +9%"), stat="INT", sc=None, al=None):
    import pathlib
    import sys
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
    from import_auction_sold import convert
    return convert({"p": price, "d": "2026-12-07", "s": star, "nm": name, "f": {stat: 68}, "sc": sc or {},
                    "pg": grade, "pl": list(lines), "ag": "레전드리", "al": al or [f"{stat} +9%", f"{stat} +7%"]})


def test_a_listing_that_is_worse_now_is_bought_and_starforced_when_that_pays():
    """2026-12-10 사용자: '둘다 만들어' — 직작 갈아타기. 12성 매물은 그대로 끼우면 22성 지금 템보다 약해 후보가 아니었다.
    사서 17성까지 올리면 더 세므로 '사서 강화' 한 줄로 들어간다: 비용 = 매물 값 + 스타포스 평균(파괴되면 같은 값에 다시 산다)."""
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    obs = [_sold("분노한 자쿰의 벨트", 12, 1e8, "유니크", ("INT +6%", "INT +6%", "INT +6%"), sc={"마력": 16}, al=["마력 +14", "INT +9%", "INT +7%"])]
    r = target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, max_steps=60, budget=500e8)
    buys = [s for s in r["steps"] if s["path"] == "구매"]
    assert len(buys) == 1 and buys[0]["slot"] == "벨트"
    c = buys[0]["craft"]
    assert c["from_star"] == 12 and c["to_star"] >= 17 and c["base_price"] == 1e8 and c["starforce_cost"] > 0
    assert buys[0]["price"] == pytest.approx(1e8 + c["starforce_cost"] + sum(q["cost"] for q in c["cubes"]))
    assert buys[0]["cost"] == pytest.approx(buys[0]["price"]) and buys[0]["delta_pct"] > 0
    i = r["steps"].index(buys[0])
    later = [s for s in r["steps"][i + 1:] if s.get("slot") == "벨트"]
    assert all(s["path"] == "스타포스" and s["from_star"] >= c["to_star"] for s in later)   # 그 뒤는 산 템을 이어서 올린다
    none = target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, max_steps=60, budget=500e8, purchases=False)
    assert not any(s["path"] == "구매" for s in none["steps"])


def test_a_bought_item_keeps_being_starforced():
    """매물은 합계 옵션뿐이라 산 템의 스타포스를 잴 수 없었다 — '산 템에 스타포스만 이어서'라고 적어 놓고 실제로는 멈췄다(2026-12-10)."""
    from engine.enhance.starforce_stats import cumulative
    from engine.market.paths import listing_item, starforceable
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    obs = [_sold("분노한 자쿰의 벨트", 17, 1e8)]
    r = target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, max_steps=60, budget=500e8)
    i = next(i for i, s in enumerate(r["steps"]) if s["path"] == "구매")
    after = [s for s in r["steps"][i + 1:] if s.get("slot") == "벨트"]
    assert after and after[0]["path"] == "스타포스" and after[0]["from_star"] == 17
    it = starforceable(listing_item("벨트", obs[0], snap.level), {"분노한 자쿰의 벨트"})
    now = cumulative(it, 17)
    assert it.sf_option["INT"] == now["STAT"] and it.sf_option["ATK"] == now["ATK"]          # 지금 성의 옵션 = 성별 표 누적
    zero = starforceable(listing_item("벨트", _sold("분노한 자쿰의 벨트", 0, 1e8), snap.level), set())
    assert not zero.sf_option and zero.upgrade_slots == 0                                      # 강화된 기록이 없는 0성 템은 올리지 않는다


def test_empty_slots_are_filled_from_sold_prices_and_level_is_respected():
    """2026-12-10 사용자: '둘다 만들어' — 빈 칸에 무엇을 살지. 전에는 낀 템이 있는 칸만 매물과 견줬다."""
    import dataclasses
    from agent.tools import buy_text
    from server import service
    hero = snapshot(bundle("히어로"))                                   # 모자가 비어 있다
    obs = [_sold("하이네스 워리어헬름", 17, 2e8, lines=("STR +12%", "STR +9%", "STR +9%"), stat="STR")]
    r = service.budget_roadmap(hero, 300.0, obs, budget=1_000_000_000)
    fill = [s for s in r["steps"] if s.get("fills_empty")]
    assert len(fill) == 1 and fill[0]["slot"] == "모자" and fill[0]["path"] == "구매"
    assert r["empty_filled"] == ["모자"] and "빈 칸 채우기" in r["empty_note"] and "모자" in r["empty_slots"]
    assert buy_text(fill[0]).startswith("빈 칸 채우기: 경매장에서 사기")
    low = dataclasses.replace(hero, level=140)                          # 150제는 140레벨이 낄 수 없다
    r = service.budget_roadmap(low, 300.0, obs, budget=1_000_000_000)
    assert not any(s["path"] == "구매" for s in r["steps"]) and r["empty_filled"] == []


def test_path_comparison_is_computed_once_for_the_same_inputs(monkeypatch):
    """2026-12-11: 예산 계획은 계획을 두 번 세우는데(건너뛴 큰 단계를 먼저 하는 계획도 잰다) 경로 비교는 두 번 다 같은 값이다 —
    같은 스냅샷·시세 목록이면 한 번만 계산하고, 결과는 따로 계산했을 때와 같아야 한다."""
    import engine.market.target_roadmap as T
    snap = snapshot(bundle("레테"))
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    observed = [{"category": "벨트", "name": "분노한 자쿰의 벨트", "starforce": 22, "level": 150, "price": 3_000_000_000,
                 "total": {"INT": 180, "MATK": 120}, "potential_lines": ["INT +12%", "INT +9%", "INT +9%"], "additional": ["마력 +12"],
                 "potential_grade": "레전드리", "additional_grade": "유니크", "sold": True}]
    calls = []
    real = T.upgrade_paths
    monkeypatch.setattr(T, "upgrade_paths", lambda *a, **k: calls.append(1) or real(*a, **k))
    monkeypatch.setattr(T, "_PATHS_MEMO", None)
    run = lambda obs, **kw: target_roadmap(snap, setting, BOSS, CAT, Events(), obs, 100.0, 1e9, budget=5e9, max_steps=40, **kw)  # noqa: E731
    first = run(observed)
    again = run(observed)
    assert len(calls) == 1 and again["steps"] == first["steps"] and first["steps"]
    run(observed, flames=True)                    # 예산·순서·추옵 같은 계획 옵션은 경로 비교와 무관하다
    assert len(calls) == 1
    other = run(list(observed))                   # 시세 목록이 다른 객체면 다시 계산한다(내용이 같아도) — 결과는 같다
    assert len(calls) == 2 and other["steps"] == first["steps"]
    run(observed, **{})                           # 방금 것과 다른 목록이라 또 계산
    assert len(calls) == 3
    T._paths_once(snap, setting, BOSS, CAT, observed, Events(), True)["all"][0]["cost"] = -1   # 돌려받은 줄을 고쳐도
    assert T._PATHS_MEMO[7]["all"][0]["cost"] != -1 and run(observed)["steps"] == first["steps"]   # 기억해 둔 값은 그대로

