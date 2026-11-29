"""HEXA 스탯(2026-10-07): engine/data/hexa_stat.json — 나무위키 기대값표로 확률 모델을 검산하고, 코어별 실딜·조각 기대값을 낸다."""
import pytest

from engine.stats.hexa import main_distribution, reach_cost, stat_block

NAMU_GE = {6: 0.41296, 8: 0.07238, 10: 0.00116}
NAMU_SUNDAY_GE = {6: 0.44891, 7: 0.25768, 8: 0.10358, 9: 0.02456, 10: 0.00247}


def test_main_level_distribution_after_20_grades_matches_namu():
    dist, fragments = main_distribution(0, 0)
    for lv, p in NAMU_GE.items():
        assert sum(q for m, q in dist.items() if m >= lv) == pytest.approx(p, abs=5e-5)
    assert fragments == pytest.approx(321.7, abs=0.1)


def test_sunday_multiplies_probability_from_main_5():
    dist, _ = main_distribution(0, 0, sunday=True)
    for lv, p in NAMU_SUNDAY_GE.items():
        assert sum(q for m, q in dist.items() if m >= lv) == pytest.approx(p, abs=5e-5)


def test_reach_cost_with_resets_matches_namu_expectations():
    # 나무 가정: 초기화 1,000만 메소, 조각 600만 메소 → 초기화 1회 = 조각 10/6개
    assert reach_cost(6, reset_fragments=10 / 6)["fragments"] == pytest.approx(715, rel=0.01)
    assert reach_cost(8, reset_fragments=10 / 6)["fragments"] == pytest.approx(3104, rel=0.01)


def test_stat_block_main_vs_sub_units():
    b = stat_block([("크리티컬 데미지 증가", 7, True), ("마력 증가", 7, False), ("주력 스탯 증가", 6, False)], main_stat="INT")
    assert b["pct"].cd == pytest.approx(3.5) and b["pct"].flat["MATK"] == 35
    assert b["nopct"].flat["INT"] == 600


def test_snapshot_reads_hexa_stat_and_paths_value_upgrades():
    from engine.market.hexa_paths import hexa_stat_paths
    from engine.market.recommend import _Planner
    from engine.stats.evaluate import rank_settings
    from engine.stats.metrics import BossProfile
    from engine.stats.sets import SetCatalog
    from helpers import bundle
    from nexon.convert import snapshot
    snap = snapshot(bundle("레테"))
    assert len(snap.hexa_stat) == 3 and all(c["grade"] == 20 for c in snap.hexa_stat)
    assert snap.hexa_stat[0]["lines"][0] == ("주력 스탯 증가", 7, True)
    cat, boss = SetCatalog.load(), BossProfile("기준", 300.0)
    pl = _Planner(snap, rank_settings(snap, boss, cat)[0][0], boss, cat, None)
    assert hexa_stat_paths(pl, 0) == []  # 조각 시세 없으면 경로 없음
    ps = hexa_stat_paths(pl, 7_000_000)
    core2 = [p for p in ps if p["core"] == 2]  # 메인 크뎀 4레벨 → 5레벨 이상
    assert core2 and core2[0]["target_level"] == 5 and core2[0]["delta_pct"] > 0
    assert all(a["cost"] < b["cost"] for a, b in zip(core2, core2[1:]))  # 목표가 높을수록 비싸다
    # 같은 메인 레벨이면 변화 0: 지금 상태를 그대로 넣은 평가는 기준과 같다
    from engine.stats import hexa as H
    from engine.market.hexa_paths import _block
    from engine.stats.jobs import job_profile
    cur = _block(snap.hexa_stat[0]["lines"], job_profile("레테"))
    assert pl.ev.index(pl.items, H.delta(cur, cur)) == pytest.approx(pl.base)


def test_paths_api_includes_hexa_stat_when_fragment_price_given(tmp_path):
    from fastapi.testclient import TestClient
    from helpers import bundle
    from server.app import create_app
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3")))
    assert not [p for p in c.get("/api/character/x/paths").json()["all"] if p["path"] == "HEXA 스탯"]
    r = c.get("/api/character/x/paths?fragment_price=7000000&hexa_sunday=true").json()
    hx = [p for p in r["all"] if p["path"] == "HEXA 스탯"]
    assert hx and all(p["fragments"] > 0 for p in hx) and "HEXA 스탯 확률" in r["events"]["label"]


def test_hexa_stat_ied_counts_each_skills_own_defense_ignore():
    """2026-11-29: HEXA 스탯 방무를 모든 딜에 똑같이 재면 부풀려진다(사용자: "방무가 제일 효율이 좋다고?").
    스킬 자체 방무(5차 오버로드 30%, 앱솔루트 레인 60%)와 하이퍼 패시브 이그노어 가드(그 이름으로 시작하는 스킬에 20%)를
    딜 지분으로 가중해 잰다. 내신부레테(넥슨 API 2026-11-29: 이딕트-이그노어 가드만 1레벨), 방어율 300%, 메인 10레벨:
    방무 +3.74%(똑같이) → +3.61%(스킬 자체 방무) → +3.29%(이그노어 가드까지) < 주스탯 +3.46%."""
    from engine.market.hexa_paths import expected_index
    from engine.market.recommend import _Planner
    from engine.market.skill_ied import skill_ied
    from engine.stats import hexa as H
    from engine.stats.evaluate import rank_settings
    from engine.stats.metrics import BossProfile
    from engine.stats.sets import SetCatalog
    from helpers import bundle
    from nexon.convert import snapshot
    cat, boss = SetCatalog.load(), BossProfile("기준", 300.0)

    def gains(hyper):
        snap = snapshot({**bundle("레테"), "character/skill_hyperpassive": {"character_skill": hyper}})
        pl = _Planner(snap, rank_settings(snap, boss, cat)[0][0], boss, cat, None)
        none = H.stat_block([], "INT")
        one = lambda name: (expected_index(pl.ev, pl.items, [(1.0, H.delta(H.stat_block([(name, 10, True)], "INT"), none))]) / pl.base - 1) * 100  # noqa: E731
        got = one("방어율 무시 증가"), one("주력 스탯 증가")
        pl.ev._armor = None                                # 스킬별 방무를 끈 값(전 계산)
        uniform = (pl.ev.index(pl.items, H.delta(H.stat_block([("방어율 무시 증가", 10, True)], "INT"), none)) / pl.base - 1) * 100
        return snap, uniform, *got

    snap, uniform, own_only, main = gains([{"skill_name": "이딕트-이그노어 가드", "skill_level": 0, "skill_effect": None}])
    assert snap.hyper_passives == {}                                       # 0레벨은 안 찍은 것
    assert uniform == pytest.approx(3.74, abs=0.01) and own_only == pytest.approx(3.61, abs=0.01) and main == pytest.approx(3.46, abs=0.01)
    snap, _, with_hyper, main = gains([
        {"skill_name": "이딕트-이그노어 가드", "skill_level": 1, "skill_effect": "방어율 무시 20% 증가"},
        {"skill_name": "이딕트-보스 킬러", "skill_level": 1, "skill_effect": "보스 몬스터 공격 시 데미지 20% 증가"},
        {"skill_name": "인보크 : 바르가르-이그노어 가드", "skill_level": 0, "skill_effect": None}])
    assert with_hyper == pytest.approx(3.29, abs=0.01) and with_hyper < main
    own = skill_ied(snap, ["이딕트 : 램페이지 VI", "인보크 : 바르가르 VI", "앱솔루트 레인", "오버로드 : 템플러 온슬로트", "임프린트 VI"])
    assert own == {"이딕트 : 램페이지 VI": [20.0], "앱솔루트 레인": [60.0], "오버로드 : 템플러 온슬로트": [30.0]}


def test_type_change_keeps_levels_follows_the_slot_rules_and_never_loses():
    """HEXA 스탯 종류 바꾸기(2026-11-29): 레벨은 그대로 두고 종류만 바꾼다(사용자 확인) — 코어당 1억.
    규칙(공식 가이드): 한 코어 안 중복 불가, 메인은 코어끼리 겹치지 않고, 부가는 같은 종류를 2개 코어까지. 고른 배치는 지금보다 낮지 않다."""
    import re

    from engine.market.hexa_paths import CHANGE_MESO, expected_index, type_change
    from engine.market.recommend import _Planner
    from engine.stats.evaluate import rank_settings
    from engine.stats.metrics import BossProfile
    from engine.stats.sets import SetCatalog
    from helpers import bundle
    from nexon.convert import snapshot
    snap = snapshot({**bundle("레테"), "character/skill_hyperpassive": {"character_skill": [
        {"skill_name": "이딕트-이그노어 가드", "skill_level": 1, "skill_effect": "방어율 무시 20% 증가"}]}})
    cat = SetCatalog.load()
    low = BossProfile("기준", 300.0)                    # 방어율 300%: 지금 배치가 사실상 최선(가장 좋은 배치도 +0.06%) — 바꾸라고 하지 않는다
    assert type_change(_Planner(snap, rank_settings(snap, low, cat)[0][0], low, cat, None).ev,
                       _Planner(snap, rank_settings(snap, low, cat)[0][0], low, cat, None).items, snap) is None
    boss = BossProfile("기준", 380.0)                   # 방어율 380%: 방무를 넣는 배치가 +0.8%쯤
    pl = _Planner(snap, rank_settings(snap, boss, cat)[0][0], boss, cat, None)
    tc = type_change(pl.ev, pl.items, snap)
    assert tc and (expected_index(pl.ev, pl.items, tc["outcomes"]) / pl.base - 1) * 100 == pytest.approx(0.85, abs=0.05)
    assert any("방무" in lab.split(" → ")[1] for lab in tc["labels"])
    assert tc["cost"] == tc["cores"] * CHANGE_MESO == len(tc["labels"]) * 1e8
    assert expected_index(pl.ev, pl.items, tc["outcomes"]) > pl.base                  # 실제로 재서 오르는 배치만 준다
    mains, subs = [], []
    for lab in tc["labels"]:
        before, after = lab.split(": ", 1)[1].split(" → ")
        assert re.findall(r"\d+", before) == re.findall(r"\d+", after)                 # 레벨은 그대로
        names = [re.sub(r"\(메인\)| \d+", "", x) for x in after.split("·")]
        assert len(set(names)) == 3                                                    # 한 코어 안 중복 없음
        mains.append(next(re.sub(r"\(메인\)| \d+", "", x) for x in after.split("·") if "(메인)" in x))
        subs += [re.sub(r" \d+", "", x) for x in after.split("·") if "(메인)" not in x]
    if tc["cores"] == len(snap.hexa_stat):                                             # 전부 바뀐 경우에만 코어 사이 규칙을 문구로 확인할 수 있다
        assert len(set(mains)) == len(mains) and all(subs.count(x) <= 2 for x in subs)


def test_boss_damage_is_worth_less_for_skills_with_their_own_damage_hyper_passives():
    """스킬별 데미지(2026-11-29 — 사용자: "환산주스탯에서 헥사 최적화하면 그냥 똑같이 나오던데"): 운영의 내신부레테는 지금 템에서도
    마력을 보공으로 바꾸라고 나왔다. 하이퍼 패시브(리인포스 데미지 20%, 보스 킬러 20%)가 붙은 스킬은 보공이 오를 때 덜 오르는데 그걸 안 넣고 있었다.
    넣으면 보공 1단위가 +0.159% → +0.155%, 데미지 1단위가 +0.119% → +0.116%로 내려간다(지금 세팅의 기준 지수는 그대로)."""
    from engine.market.hexa_paths import _block, expected_index
    from engine.market.recommend import _Planner
    from engine.market.skill_ied import damage_model, shares_for, skill_damage
    from engine.stats import hexa as H
    from engine.stats.evaluate import rank_settings
    from engine.stats.jobs import job_profile
    from engine.stats.metrics import BossProfile
    from engine.stats.sets import SetCatalog
    from helpers import bundle
    from nexon.convert import snapshot
    hyper = {"character_skill": [{"skill_name": n, "skill_level": 1, "skill_effect": e} for n, e in [
        ("인보크 : 바르가르-리인포스", "데미지 20% 증가"), ("인보크 : 템플러-리인포스", "데미지 20% 증가"), ("이딕트-리인포스", "데미지 20% 증가"),
        ("이딕트-이그노어 가드", "방어율 무시 20% 증가"), ("이딕트-보스 킬러", "보스 몬스터 공격 시 데미지 20% 증가")]]}
    cat, boss = SetCatalog.load(), BossProfile("기준", 300.0)
    with_hp = snapshot({**bundle("레테"), "character/skill_hyperpassive": hyper})
    plain = snapshot(bundle("레테"))
    own = skill_damage(with_hp, shares_for(with_hp, 300.0))
    assert own["이딕트 : 램페이지 VI"] == 40.0 and own["인보크 : 바르가르 VI"] == 20.0 and "임프린트 VI" not in own
    assert damage_model(plain, 300.0) is None                                  # 그런 스킬이 없으면 보정하지 않는다
    assert damage_model(with_hp, 300.0)(500.0, 500.0) == 1.0

    def unit(snap, name):
        job = job_profile(snap.character_class)
        pl = _Planner(snap, rank_settings(snap, boss, cat)[0][0], boss, cat, None)
        return pl, (expected_index(pl.ev, pl.items, [(1.0, H.delta(_block([(name, 1, False)], job), _block([], job)))]) / pl.base - 1) * 100
    a, boss_plain = unit(plain, "보스 데미지 증가")
    b, boss_hp = unit(with_hp, "보스 데미지 증가")
    assert a.base == pytest.approx(b.base)                                     # 지금 세팅의 기준 지수는 그대로
    assert boss_plain == pytest.approx(0.159, abs=0.001) and boss_hp == pytest.approx(0.1546, abs=0.001)
    assert unit(with_hp, "데미지 증가")[1] == pytest.approx(0.1159, abs=0.001)
    assert unit(with_hp, "데미지 증가")[1] < unit(plain, "데미지 증가")[1]
    assert unit(with_hp, "크리티컬 데미지 증가")[1] == pytest.approx(unit(plain, "크리티컬 데미지 증가")[1])   # 다른 종류는 그대로
