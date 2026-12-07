"""가진 교환 불가 큐브(2026-12-07 사용자: '골드·실버·브론즈 에디셔널은 교불이라 가진 개수만 적고 없으면 그냥 메소로 돌리는 값으로').
등급 올리기에 실버 → 골드(에디는 브론즈)를 먼저 쓰고, 다 써도 못 오르면 그 등급은 메소 재설정(천장 포함 평균)으로 센다.
확률은 넥슨 공식 확률 안내(골드 = 명장의 큐브, 실버 = 장인의 큐브, 브론즈 에디셔널 = 수상한 에디셔널 큐브 표)."""
import dataclasses

import pytest

from engine.market.cube_value import OWNED_CUBES, expected_cost, expected_cost_owned, reset_cost_for
from engine.market.events import Events, parse_owned
from engine.enhance.cube import tier_up_tries
from helpers import bundle
from nexon.convert import snapshot
from server import service


def test_official_rates():
    assert OWNED_CUBES["골드"] == ("잠재", {"레어": 0.079994, "에픽": 0.016959, "유니크": 0.001996})
    assert OWNED_CUBES["실버"] == ("잠재", {"레어": 0.047619, "에픽": 0.011858})
    assert OWNED_CUBES["브론즈"] == ("에디", {"레어": 0.004})


def test_no_owned_cubes_is_the_meso_cost():
    for owned in (None, {}, {"골드": 0}):
        assert expected_cost_owned("잠재", 200, "에픽", "레전드리", 0.1, owned) == (expected_cost("잠재", 200, "에픽", "레전드리", 0.1), {})


def test_owned_cubes_go_first_then_meso_for_what_is_left():
    """유니크 → 레전드리를 골드 300개로: 오를 확률 1 − (1−p)^300, 쓰는 평균 (1 − (1−p)^300)/p, 못 오르면 그 등급을 메소로 처음부터."""
    p, n = 0.001996, 300
    miss = (1 - p) ** n
    cost, used = expected_cost_owned("잠재", 200, "유니크", "레전드리", 0.2, {"골드": n})
    bp, ceiling = (0.014, 107)
    meso_tier = tier_up_tries(bp, ceiling).mean * reset_cost_for("잠재", 200, "유니크")
    lines = reset_cost_for("잠재", 200, "레전드리") * (1 / 0.2 - 1)
    assert used == {"골드": pytest.approx((1 - miss) / p)} and used["골드"] < n
    assert cost == pytest.approx(miss * meso_tier + lines)
    assert cost < expected_cost("잠재", 200, "유니크", "레전드리", 0.2)


def test_silver_before_gold_and_silver_stops_at_unique():
    cost, used = expected_cost_owned("잠재", 200, "에픽", "레전드리", 0.2, {"실버": 1000, "골드": 1000})
    s = 0.011858
    assert used["실버"] == pytest.approx((1 - (1 - s) ** 1000) / s)          # 에픽 → 유니크는 실버로(거의 확실히 오른다)
    assert used["골드"] > 0                                                  # 유니크 → 레전드리는 골드(실버는 못 올린다)


def test_bronze_is_for_additional_and_eternal_items_use_none():
    _, used = expected_cost_owned("에디", 200, "레어", "에픽", 0.2, {"브론즈": 100, "골드": 100})
    assert set(used) == {"브론즈"}
    assert expected_cost_owned("잠재", 250, "에픽", "유니크", 0.2, {"실버": 100}) == (expected_cost("잠재", 250, "에픽", "유니크", 0.2), {})


def test_parse_owned():
    assert parse_owned("골드:300, 실버:20,브론즈 에디셔널:5") == (("골드", 300), ("실버", 20), ("브론즈", 5))
    assert Events.parse(owned_cubes="골드:0,실버:3").owned() == {"실버": 3}
    for bad in ("다이아:3", "골드", "골드:-1"):
        with pytest.raises(ValueError):
            parse_owned(bad)


def _armor_blank_rete():
    """방어구 잠재를 지운 레테 — 빈 템은 에픽 주문서부터라 유니크·레전드리로 올릴 때 가진 큐브가 쓰인다."""
    armor = ("모자", "상의", "하의", "신발", "망토", "어깨장식", "장갑")
    snap = snapshot(bundle("레테"))
    return dataclasses.replace(snap, equipment_presets={
        n: {k: (dataclasses.replace(v, potentials=[], potential_grade=None) if k in armor else v) for k, v in items.items()}
        for n, items in snap.equipment_presets.items()})


def test_plan_spends_the_owned_cubes_once_across_items_and_costs_less():
    snap = _armor_blank_rete()
    args = dict(budget=1e11, max_steps=600, flames=True, chaos=True, trace_price=2700.0, spread=True, rescroll=True, recube=True)
    base = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), **args)
    have = {"골드": 400, "실버": 200}
    own = service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(owned_cubes=tuple(have.items())), **args)
    assert own["owned_cubes"] == have and "메소 재설정" in own["owned_note"]
    steps = [s for s in own["steps"] if s.get("owned_used")]
    assert steps, "가진 큐브를 쓰는 단계가 있다"
    total = {n: sum(s["owned_used"].get(n, 0.0) for s in steps) for n in have}
    for n, c in have.items():
        assert total[n] <= c + 1e-6, (n, total[n])                         # 여러 부위가 같은 큐브를 두 번 쓰지 않는다
        assert own["owned_used"][n] == round(total[n], 1)
    # 같은 큐브 단계(부위·종류·등급)는 가진 큐브만큼 싸진다. 예산 안의 전체 배율은 탐욕 순서가 바뀌어 조금 오르내릴 수 있어 보지 않는다
    cost = lambda r: {(s["slot"], s["kind"], s["grade"]): s["cost"] for s in r["steps"] if s["path"] == "큐브"}   # noqa: E731
    both = cost(base).keys() & cost(own).keys()
    assert both and all(cost(own)[k] <= cost(base)[k] + 1 for k in both)
    assert any(cost(own)[k] < cost(base)[k] * 0.8 for k in both)
    assert service.target_roadmap(snap, 0.0, [], 100.0, 1e9, Events(), **args).get("owned_cubes") is None


def test_ai_reads_owned_cubes_from_the_conversation():
    from agent.conditions import read
    c = read([{"role": "user", "content": "골드 큐브 300개랑 실버큐브는 1,200개, 브론즈 에디셔널 큐브 50개 있어"}])
    assert c.cubes == {"골드": 300, "실버": 1200, "브론즈": 50}
    assert "가진 큐브 골드 300개·실버 1200개·브론즈 50개" in c.line()
