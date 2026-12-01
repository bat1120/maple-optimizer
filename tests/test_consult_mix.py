"""섞은 목표(engine/market/consult_mix.py): 예산 안에서 칸마다 다른 잠재·에디 목표를 고른 조합."""
import pytest
from helpers import bundle
from engine.market.consult import consult
from engine.market.consult_mix import _options, mix, pick
from engine.market.recommend import SWAP, _valued
from engine.market.swaps import _Swapper
from nexon.convert import snapshot
from server import service


def _setup():
    snap = snapshot(bundle("레테"))
    b = service.boss(300.0)
    return snap, service.rank_settings(snap, b, service.CATALOG)[0][0], b


def test_mixed_pick_is_exactly_the_index_of_wearing_those_lines():
    snap, setting, b = _setup()
    r = mix(snap, setting, b, service.CATALOG, 22, 3000e8, symbols=False, flames=False, fragment_price=0)   # 손으로 다시 끼는 검산은 잠재·에디만(심볼·추옵은 아래 따로)
    assert r["picks"] and r["cost"] <= 3000e8 and r["delta_pct"] > r["base_delta_pct"]
    assert len({(x["slot"], x["kind"]) for x in r["picks"]}) == len(r["picks"])            # 칸·종류마다 하나
    # 손으로 다시 낀다: 지금 그대로 세팅 + 고른 줄
    same = next(o for o in consult(snap, setting, b, service.CATALOG, stars=(22,)) if o["potential"] == "same")
    sw = _Swapper(snap, setting, b, service.CATALOG, None, 22)
    raw = {p["slot"]: (sw.like_current(p["slot"], p["name"]) if not p["kept"] or p["starforce"] > sw.pl.raw[p["slot"]].starforce
                       else sw.pl.raw[p["slot"]]) for p in same["pieces"]}
    for p in same["pieces"]:                                # 살 템은 잠재·에디 없는 매물이 기준
        if not p["kept"]:
            raw[p["slot"]] = SWAP["에디"](SWAP["잠재"](raw[p["slot"]], [], snap.level), [], snap.level)
    for x in sorted(r["picks"], key=lambda x: x["kind"] != "잠재"):
        raw.setdefault(x["slot"], sw.pl.raw[x["slot"]])
        raw[x["slot"]] = SWAP[x["kind"]](raw[x["slot"]], x["target"], snap.level)
    worn = dict(sw.pl.items)
    worn.update({s: _valued(it, sw.pl.mains, sw.pl.per_sec) for s, it in raw.items()})
    assert (sw.pl.ev.index(worn) / sw.pl.base - 1) * 100 == r["delta_pct"]
    # 기준(살 템 잠재·에디 없음)은 컨설팅 '지금 그대로'(살 템에 지금 수준이 공짜로 붙음)보다 낮고, '지금 템 수준'도 선택지다
    assert r["base_delta_pct"] < r["with_current_delta_pct"] and r["bare_buys"] == len(same["buy"])
    assert any(x["label"] == "지금 템 수준" and x["target"] for x in mix(snap, setting, b, service.CATALOG, 22, 1500e8, symbols=False, flames=False, fragment_price=0)["picks"])   # 싼 칸은 지금 수준으로 맞추는 게 효율이 좋다
    # 레테: 섞으면 같은 예산의 한 단계 목표보다 낫다 — 무기류 에디처럼 효율 좋은 칸이 섞인다
    assert {x["group"] for x in r["picks"]} >= {"무기"} and {x["kind"] for x in r["picks"]} == {"잠재", "에디"}


def test_more_budget_never_lowers_the_pick_and_zero_budget_is_the_same_build():
    snap, setting, b = _setup()
    builds = consult(snap, setting, b, service.CATALOG, stars=(22,))
    options = _options(builds)
    sums = []
    for budget in (0, 300e8, 1000e8, 2000e8, 4000e8, 8000e8, 1e14):
        chosen = pick(options, budget)
        assert sum(o["cost"] for o in chosen.values()) <= budget
        sums.append(sum(o["gain_pct"] for o in chosen.values()))
    assert sums[0] == 0 and all(a <= b for a, b in zip(sums, sums[1:]))
    assert pick(options, 1e14) == {k: max(v, key=lambda o: o["gain_pct"]) for k, v in options.items()
                                   if max(o["gain_pct"] for o in v) > 0}                       # 예산이 넉넉하면 칸마다 가장 큰 단계
    zero = mix(snap, setting, b, service.CATALOG, 22, 0)
    assert zero["picks"] == [] and zero["delta_pct"] == zero["base_delta_pct"]


def test_pick_is_optimal_on_a_small_case():
    """작은 경우를 전부 따져 본 답과 같다(칸 A: 3억 +3 / 5억 +4, 칸 B: 4억 +3.5, 예산 8억 → A 3억 + B 4억 = +6.5)."""
    opts = {("A", "잠재"): [{"cost": 3e8, "gain_pct": 3.0}, {"cost": 5e8, "gain_pct": 4.0}],
            ("B", "에디"): [{"cost": 4e8, "gain_pct": 3.5}]}
    got = pick(opts, 8e8)
    assert got == {("A", "잠재"): opts[("A", "잠재")][0], ("B", "에디"): opts[("B", "에디")][0]}
    assert pick(opts, 5e8) == {("A", "잠재"): opts[("A", "잠재")][1]}


def test_best_star_picks_the_star_with_the_highest_exact_damage_within_total():
    """가진 메소 전체(강화 + 큐브)로 성까지 같이 고른다 — 고른 성의 결과는 그 성의 큐브 예산으로 돌린 mix와 같고,
    가진 메소가 늘면 고른 결과의 실딜이 내려가지 않는다."""
    from engine.market.consult_mix import UNIT, best_star
    snap, setting, b = _setup()
    seen = []
    for total in (0, 1000e8, 3000e8, 6000e8, 12000e8):
        r = best_star(snap, setting, b, service.CATALOG, total, prices=50e8)
        # 2026-11-29: 맨 앞에 0 = '지금 템 그대로'(템을 사지도 강화하지도 않는다 — 넣은 살 템 시세도 빼지 않는다)가 생겼다
        assert [x["starforce"] for x in r["stars"]] == [0, 17, 18, 21, 22]
        for x in r["stars"]:
            buy = 0.0 if x["starforce"] == 0 else 50e8
            assert x["cube_budget"] == max(0.0, total - x["raise_cost"] - buy) and x["short"] == max(0.0, x["raise_cost"] + buy - total)
            assert (x["delta_pct"] is None) == (x["short"] > 0)
        assert r["stars"][0]["raise_cost"] == 0 and r["stars"][0]["delta_pct"] is not None      # 지금 템 그대로는 언제나 할 수 있다
        ok = [x for x in r["stars"] if x["delta_pct"] is not None]
        if total == 0:                                       # 메소가 없으면 지금 템 그대로(0%)다 — 전에는 추천이 비었다
            assert r["best"] == 0 and r["mix"]["delta_pct"] == pytest.approx(0.0, abs=1e-9) and not r["mix"]["picks"]
        top = max(ok, key=lambda x: x["delta_pct"])
        assert r["best"] == top["starforce"] == r["mix"]["starforce"]
        again = mix(snap, setting, b, service.CATALOG, top["starforce"], float(int(top["cube_budget"] // UNIT) * UNIT))
        assert again["delta_pct"] == r["mix"]["delta_pct"] and again["picks"] == r["mix"]["picks"]
        seen.append(r["mix"]["delta_pct"])
    got = [v for v in seen if v is not None]
    assert got == sorted(got) and len(got) >= 3


def test_symbols_join_the_mix_and_their_damage_is_measured_with_the_symbol_stats():
    """심볼(2026-11-27): 갈아타기 뒤 남는 메소로 심볼 레벨업도 같이 고른다. 고른 심볼의 주스탯·포스를 넣어 잰 실딜이
    장비만 고른 것보다 낮지 않고, 심볼 줄에는 모자란 심볼 개수·날수가 같이 온다."""
    from engine.market.symbol_paths import extra_of
    from engine.market.symbol_paths import step as symbol_step
    snap, setting, b = _setup()
    with_sym = mix(snap, setting, b, service.CATALOG, 22, 3000e8)
    without = mix(snap, setting, b, service.CATALOG, 22, 3000e8, symbols=False)
    syms = [x for x in with_sym["picks"] if x["kind"] == "심볼"]
    assert syms and all(x["group"] == "심볼" and x["remaining_symbols"] == 0 for x in syms)   # 지금 모은 심볼로 되는 레벨만
    assert with_sym["delta_pct"] >= without["delta_pct"] and with_sym["cost"] <= 3000e8
    # 심볼 몫은 그 심볼의 주스탯·포스만 넣어 잰 값과 같다
    sw = _Swapper(snap, setting, b, service.CATALOG, None, 22)
    x = syms[0]
    sym = next(s for s in snap.symbol_items if s["name"] == x["name"])
    to = int(x["label"].split("→")[1].replace("레벨", ""))
    st = symbol_step(sym, sym["level"], to, snap.character_class)
    assert st["meso"] == x["cost"] and x["gain_pct"] > 0
    assert sw.pl.ev.index(sw.pl.items, extra_of(st["stat_gain"], st["force_gain"])) > sw.pl.base


def test_flame_of_bought_items_is_not_free_when_it_can_be_costed():
    """추옵(2026-11-27): 살 템에 지금 템의 추옵을 공짜로 옮기지 않는다 — 보스 장비로 확인되는 살 템은 기준이 '추옵 없음'이고,
    '지금 템 수준'으로 맞추기(메소 재설정 300만 ÷ 그 수준 이상이 나올 확률)가 선택지다. 못 재는 살 템은 flame_assumed로 센다."""
    from engine.enhance import flame
    snap, setting, b = _setup()
    on = mix(snap, setting, b, service.CATALOG, 22, 3000e8, symbols=False)
    off = mix(snap, setting, b, service.CATALOG, 22, 3000e8, symbols=False, flames=False)
    picks = [x for x in on["picks"] if x["kind"] == "추옵"]
    assert picks and all(x["label"] == "지금 템 수준" and not x["kept"] and x["tries"] >= 1 for x in picks)
    assert all(abs(x["cost"] - flame.MESO_RESET_COST * x["tries"]) < 1e-6 and x["gain_pct"] > 0 for x in picks)
    assert on["base_delta_pct"] < off["base_delta_pct"]                  # 기준에서 공짜 추옵이 빠졌다
    assert on["flame_assumed"] > 0 and off["flame_assumed"] > on["flame_assumed"]
    zero = mix(snap, setting, b, service.CATALOG, 22, 0, symbols=False)
    assert zero["delta_pct"] == zero["base_delta_pct"] == on["base_delta_pct"]


def test_hexa_cores_join_the_mix_with_fragment_price_and_multiply_the_gear_index():
    """HEXA 코어(2026-11-27): 조각 값(기본 700만)으로 코어마다 다음 1레벨이 선택지에 들어간다 — 비용 = 조각 개수 × 조각 값,
    실딜은 장비·심볼로 오른 지수에 (1 + 고른 코어 몫의 합)을 곱한 값. 조각 값이 0이면 넣지 않고, 비싸지면 더 고르지 않는다."""
    from engine.market.consult_mix import FRAGMENT_PRICE
    from engine.market.hexa_core_paths import core_paths, job_shares, shares_at
    snap, setting, b = _setup()
    assert FRAGMENT_PRICE == 7e6
    on = mix(snap, setting, b, service.CATALOG, 22, 3000e8, hexa_stat=False)
    off = mix(snap, setting, b, service.CATALOG, 22, 3000e8, fragment_price=0)
    hexa = [x for x in on["picks"] if x["kind"] == "헥사"]
    assert hexa and not [x for x in off["picks"] if x["kind"] == "헥사"] and off["hexa_source"] is None
    assert on["delta_pct"] >= off["delta_pct"] and on["cost"] <= 3000e8 and on["hexa_source"]
    # 코어마다 30레벨까지가 선택지다(직업 기준값 지분은 내 코어 레벨에 맞춘 것)
    shares = snap.own_shares or shares_at(snap, job_shares(snap.character_class)["shares"], b.defense)
    paths = {p["name"]: p for p in core_paths(snap, shares, 7e6, b.defense, "", all_levels=True)}
    by_core = {}
    for name, p in paths.items():
        by_core.setdefault(name.rsplit(" ", 1)[0], []).append(p["delta_pct"])
    assert len({x["name"] for x in hexa}) == len(hexa)                                 # 코어마다 한 목표
    for x in hexa:
        p = paths[f"{x['name']} {x['label']}"]
        assert x["slot"] == x["group"] == "헥사" and x["cost"] == p["fragments"] * 7e6 == x["fragments"] * 7e6 and x["erda"] == p["erda"]
    # 넉넉하면 코어 전부를 몫이 가장 큰 레벨까지 고르고, 그 실딜은 헥사 없는 같은 조합의 지수에 (1 + 코어 몫 합)을 곱한 값이다
    rich = mix(snap, setting, b, service.CATALOG, 22, 1e14, hexa_stat=False)
    bare = mix(snap, setting, b, service.CATALOG, 22, 1e14, fragment_price=0)
    got = [x for x in rich["picks"] if x["kind"] == "헥사"]
    total = sum(paths[f"{x['name']} {x['label']}"]["delta_pct"] for x in got)
    assert len(got) == len(by_core) and [x for x in rich["picks"] if x["kind"] != "헥사"] == bare["picks"]
    assert all(paths[f"{x['name']} {x['label']}"]["delta_pct"] == max(by_core[x["name"]]) for x in got)
    assert abs((1 + rich["delta_pct"] / 100) - (1 + bare["delta_pct"] / 100) * (1 + total / 100)) < 1e-9
    costly = mix(snap, setting, b, service.CATALOG, 22, 3000e8, fragment_price=7e8, hexa_stat=False)
    assert len([x for x in costly["picks"] if x["kind"] == "헥사"]) <= len(hexa)


def test_hexa_stat_cores_join_the_mix_one_option_per_core_measured_on_the_chosen_build():
    """HEXA 스탯(2026-11-27): 코어마다 선택지 하나까지 — 비용 = 조각 평균 × 조각 값 + 초기화 메소(경로 비교와 같은 값),
    실딜은 고른 조합(템·심볼) 위에서 코어마다 다시 잰 평균 비율을 곱한 값. 조각 값이 0이면 넣지 않는다."""
    from engine.market.hexa_paths import stat_options
    snap, setting, b = _setup()
    opts = {o["name"]: o for o in stat_options(snap, 7e6)}
    assert opts
    rich = mix(snap, setting, b, service.CATALOG, 22, 1e14)
    bare = mix(snap, setting, b, service.CATALOG, 22, 1e14, hexa_stat=False)
    got = [x for x in rich["picks"] if x["kind"] == "헥사스탯"]
    assert got and not [x for x in bare["picks"] if x["kind"] == "헥사스탯"]
    assert not [x for x in mix(snap, setting, b, service.CATALOG, 22, 1e14, fragment_price=0)["picks"] if x["kind"] == "헥사스탯"]
    assert [x for x in rich["picks"] if x["kind"] != "헥사스탯"] == bare["picks"]     # 나머지 선택은 그대로
    cores = [opts[x["label"]]["core"] for x in got]
    assert len(cores) == len(set(cores))                                               # 코어마다 하나
    for x in got:
        o = opts[x["label"]]
        assert x["slot"] == x["group"] == "헥사" and x["name"] == "HEXA 스탯"
        assert x["cost"] == o["cost"] == o["fragments"] * 7e6 + o["reset_meso"] and x["fragments"] == o["fragments"]
    ratio = (1 + rich["delta_pct"] / 100) / (1 + bare["delta_pct"] / 100)
    assert ratio > 1
    assert all(x['gain_pct'] > 0 for x in got)
    tight = mix(snap, setting, b, service.CATALOG, 22, 300e8)
    assert tight['cost'] <= 300e8 and len([x for x in tight['picks'] if x['kind'] == '헥사스탯']) <= len(got)


def test_owned_sol_erda_caps_the_hexa_cores_the_mix_may_pick():
    """가진 솔 에르다(2026-11-29): 메소로 못 사는 재료라, 개수를 주면 HEXA 코어를 그 안에서만 고른다 — 안 주면 한도 없이 고른다(전과 같다).
    한도가 줄면 실딜은 늘지 않고, 0개면 HEXA 코어를 고르지 않는다(HEXA 스탯은 솔 에르다를 쓰지 않아 그대로 고를 수 있다)."""
    snap, setting, b = _setup()
    used = lambda r: sum(x["erda"] for x in r["picks"] if x["kind"] == "헥사")  # noqa: E731
    free = mix(snap, setting, b, service.CATALOG, 22, 3000e8)
    assert free["erda_have"] is None and used(free) > 60
    prev = free
    for have in (used(free), 60, 20, 5, 0):
        r = mix(snap, setting, b, service.CATALOG, 22, 3000e8, erda=have)
        assert r["erda_have"] == have and used(r) <= have and r["cost"] <= 3000e8
        assert r["delta_pct"] <= prev["delta_pct"] + 1e-9
        prev = r
    assert not [x for x in prev["picks"] if x["kind"] == "헥사"]
    same = mix(snap, setting, b, service.CATALOG, 22, 3000e8, erda=used(free))
    assert same["delta_pct"] == pytest.approx(free["delta_pct"])              # 넉넉한 한도는 결과를 바꾸지 않는다


def test_type_change_pick_also_reports_its_gain_on_the_current_gear():
    """2026-11-29 사용자: "환산주스탯에서 헥사 최적화하면 그냥 똑같이 나오던데" — 추천 조합의 종류 바꾸기는 갈아탄 뒤 세팅에서 잰 값이다.
    같은 배치를 지금 템 그대로에서 잰 값(now_pct)을 같이 준다: 저장해 둔 레테는 지금 템에서는 오르지 않고(-0.04%), 갈아탄 뒤에는 +0.7% 넘게 오른다."""
    snap, setting, b = _setup()
    tc = [x for x in mix(snap, setting, b, service.CATALOG, 21, 3000e8)["picks"] if x["kind"] == "헥사종류"]
    assert len(tc) == 1
    assert tc[0]["now_pct"] == pytest.approx(-0.037, abs=0.01) and tc[0]["gain_pct"] > 0.7


def test_star_targets_follow_the_characters_own_stars():
    """2026-11-29 사용자: "26~27성 둘둘일 텐데 22성이면 2.4% 세진다고? … 모든 유저에 대해 스펙업이 어떤 게 효율인지 나타내는 거잖아" —
    목표 성이 17·18·21·22뿐이라 이미 그보다 높은 유저에게는 23성 이상 강화가 선택지에 없었다.
    캐릭터의 가운데 성 바로 아래 단계부터 네 개를 쓰고, 그게 22성보다 높게 시작하면 '22성까지 따라잡기'를 같이 둔다."""
    import copy

    from engine.market.consult import STARS, stars_for
    from engine.market.paths import SF_TARGETS
    from helpers import bundle
    raw = bundle("레테")
    b = service.boss(300.0)

    def stars(star):
        bd = copy.deepcopy(raw)
        if star is not None:
            for key, val in bd["character/item-equipment"].items():
                if key.startswith("item_equipment") and isinstance(val, list):
                    for it in val:
                        if int(it.get("starforce") or 0) > 0:
                            it["starforce"] = str(star)
        snap = snapshot(bd)
        return stars_for(snap, service.rank_settings(snap, b, service.CATALOG)[0][0])
    assert stars(None) == STARS == (17, 18, 21, 22)          # 저장해 둔 레테(가운데 18성): 전과 같다
    assert stars(22) == (21, 22, 23, 24)
    assert stars(26) == (22, 25, 26, 27, 28)
    assert stars(30) == (22, 27, 28, 29, 30)                 # 30성을 넘지 않는다
    # 2026-12-01 화면 평가 2회차: 낮은 구간에는 그 구간이 실제로 맞추는 성을 보여 준다(전에는 12성 캐릭터에게도 17·18·21·22성이었다)
    assert stars(12) == (10, 12, 15, 17) and stars(14) == (10, 12, 15, 17)
    assert stars(15) == (15, 17, 18, 21) and stars(16) == (15, 17, 18, 21)
    assert stars(17) == (17, 18, 21, 22)
    assert max(SF_TARGETS) == 30                             # 한 템씩 올리는 계획도 30성까지 본다(전에는 25성)


def test_small_budget_never_recommends_a_build_weaker_than_the_current_gear():
    """2026-11-29 직업·구간 점검(289레벨 레테 실측): 30억을 넣으면 17성 갈아타기(잠재·에디 없는 매물 12개)를 추천했는데 실딜이 −7.2%였다 —
    큐브 30억으로는 지금 템의 잠재를 못 따라간다. '지금 템 그대로'(템을 바꾸지도 강화하지도 않고 큐브·심볼·헥사만)를 같이 재서,
    추천은 언제나 0% 이상이어야 한다."""
    from engine.market.consult_mix import best_star
    snap, setting, b = _setup()
    for total in (0.0, 5e8, 30e8, 100e8):
        r = best_star(snap, setting, b, service.CATALOG, total)
        assert r["mix"]["delta_pct"] >= 0.0
        swap17 = next(x for x in r["stars"] if x["starforce"] == 17)
        if swap17["delta_pct"] is not None and swap17["delta_pct"] < 0:
            assert r["best"] == 0
    stay = mix(snap, setting, b, service.CATALOG, 0, 30e8)
    assert stay["starforce"] == 0 and stay["bare_buys"] == 0 and stay["base_delta_pct"] == pytest.approx(0.0, abs=1e-9)
    assert stay["picks"] and all(x["kept"] for x in stay["picks"]) and stay["cost"] <= 30e8
    build = next(o for o in consult(snap, setting, b, service.CATALOG, stars=(0,)) if o["potential"] == "same")
    assert not build["buy"] and not build["raise"] and build["raise_cost"] == 0 and build["delta_pct"] == pytest.approx(0.0, abs=1e-9)
    assert all(p["kept"] and p["starforce"] == p["from_star"] for p in build["pieces"])


def test_a_character_saved_with_an_empty_armor_slot_still_gets_a_consult():
    """2026-11-29 직업·구간 점검: 모자를 벗은 채 저장된 히어로(300·275레벨 둘 다)가 목표 세팅 컨설팅·추천 조합에서 KeyError('모자')로 죽었다.
    빈 칸은 잠재·추옵 없는 새 템을 끼는 것으로 보고, 살 템 목록에 넣는다."""
    from engine.market.consult_mix import best_star
    raw = bundle("레테")
    eq = dict(raw["character/item-equipment"])
    for key in [k for k in eq if k.startswith("item_equipment") and isinstance(eq[k], list)]:
        eq[key] = [it for it in eq[key] if it.get("item_equipment_slot") != "모자"]
    snap = snapshot({**raw, "character/item-equipment": eq})
    assert "모자" not in snap.equipment_presets[snap.active_equipment_preset]
    b = service.boss(300.0)
    setting = service.rank_settings(snap, b, service.CATALOG)[0][0]
    build = next(o for o in consult(snap, setting, b, service.CATALOG, stars=(22,)) if o["potential"] == "same")
    hat = next(p for p in build["pieces"] if p["slot"] == "모자")
    assert not hat["kept"] and hat["from_star"] is None and "모자" in {x["slot"] for x in build["buy"]}
    r = best_star(snap, setting, b, service.CATALOG, 3000e8, stars=(22,))
    assert r["mix"] and r["mix"]["delta_pct"] > 0
    assert service.consult(snap, 300.0)["builds"]


def test_more_meso_on_the_current_gear_never_lowers_the_result_and_type_change_never_mixes_with_a_reset():
    """2026-11-29 직업·구간 점검(랭커 4명): 지금 템 그대로에 30억 +1.52% → 300억 +1.24%로 내려갔다 — 종류 바꾸기와 초기화가 같이 뽑히면
    종류 바꾸기만 지워 버렸기 때문이다. 이제 한쪽씩 뺀 조합 둘을 실제로 재서 큰 쪽을 쓴다."""
    snap = snapshot({**bundle("레테"), "character/skill_hyperpassive": {"character_skill": [
        {"skill_name": "이딕트-이그노어 가드", "skill_level": 1, "skill_effect": "방어율 무시 20% 증가"}]}})
    b = service.boss(380.0)
    setting = service.rank_settings(snap, b, service.CATALOG)[0][0]
    builds = consult(snap, setting, b, service.CATALOG, stars=(0,))
    seen = []
    for budget in (3e8, 30e8, 100e8, 300e8, 1000e8):
        r = mix(snap, setting, b, service.CATALOG, 0, budget, builds=builds)
        kinds = {x["kind"] for x in r["picks"]}
        assert not {"헥사종류", "헥사스탯"} <= kinds
        seen.append(r["delta_pct"])
    assert seen == sorted(seen) and seen[0] > 0          # 3억이면 종류 바꾸기(코어당 1억)부터
