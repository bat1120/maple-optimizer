"""다음에 키울 유니온 공격대원(2026-12-01 사용자: 유니온·링크 추천도 넣어 봐).
공격대원 효과 문구 → 효과 종류·등급(나무위키 표) → 등급 올리기·새 직업의 실딜. 실딜은 '그 문구로 바꾼 캐릭터'를 처음부터 다시 잰 값과 같아야 한다."""
import copy

import pytest

from engine.market.recommend import _Planner
from engine.market.union_paths import EFFECTS, candidates, delta_block, placed, union_paths
from engine.stats.evaluate import rank_settings
from engine.stats.metrics import BossProfile
from engine.stats.model import StatBlock
from engine.stats.sets import SetCatalog
from helpers import bundle
from nexon.convert import snapshot

CAT, BOSS = SetCatalog.load(), BossProfile("기준", 300.0)


def test_placed_reads_raider_texts_by_namu_table():
    texts = ["크리티컬 확률 5% 증가", "크리티컬 확률 4% 증가", "LUK 80 증가", "ALLSTAT 40, 최대 HP 2000 증가",
             "STR, DEX, LUK 50 증가", "방어율 무시 5% 증가", "공격 시 20%의 확률로 데미지 20% 증가", "LUK 70 증가"]
    got = placed(texts)
    assert {"id": "CR", "rank": 4} in got and {"id": "CR", "rank": 3} in got
    assert {"id": "LUK", "rank": 3} in got and {"id": "ALL", "rank": 3} in got and {"id": "XENON", "rank": 4} in got
    assert {"id": "IED", "rank": 3} in got
    assert len(got) == 6  # 와일드헌터(실딜에 안 넣음)·표에 없는 값(LUK 70)은 읽지 않는다


def test_ied_delta_is_the_multiplicative_difference():
    b = delta_block(EFFECTS["IED"], 3, 4)  # 5% → 6%
    assert b.ied == [pytest.approx((1 - 0.94 / 0.95) * 100)]
    assert delta_block(EFFECTS["ALL"], 3, 4).flat == {"STR": 10, "DEX": 10, "INT": 10, "LUK": 10, "HP": 500}


def test_candidates_raise_and_new():
    c = candidates(["크리티컬 확률 5% 증가", "크리티컬 확률 4% 증가", "STR 80 증가", "STR 80 증가"])
    keys = {(x["kind"], x["id"], x["to_rank"]) for x in c}
    assert ("raise", "CR", "SSS") in keys and ("raise", "STR", "SSS") in keys
    assert not any(x["kind"] == "new" and x["id"] == "CR" for x in c)          # 신궁·나로 둘 다 있다
    assert ("new", "CD", "SS") in keys and ("new", "IED", "S") in keys        # 은월·블래스터 없음
    assert next(x for x in c if x["id"] == "STR" and x["kind"] == "raise")["count"] == 2


@pytest.mark.parametrize("old,new,extra", [
    ("방어율 무시 5% 증가", "방어율 무시 6% 증가", StatBlock(ied=[(1 - 0.94 / 0.95) * 100])),
    ("LUK 80 증가", "LUK 100 증가", StatBlock(flat={"LUK": 20})),
    ("크리티컬 데미지 5% 증가", "크리티컬 데미지 6% 증가", StatBlock(cd=1)),
])
def test_gain_is_the_stat_change_on_the_calibrated_character(old, new, extra):
    """나이트로드(LUK): 한 줄을 다음 등급으로 올린 실딜 = 늘어난 스탯만 보스 지수에 더한 값.
    (캐릭터를 다시 만들면 스탯창 보정이 차이를 흡수해 0이 된다 — 그래서 다른 경로처럼 extra로 잰다)"""
    raw = copy.deepcopy(bundle("나이트로드"))
    texts = [t for t in raw["user/union-raider"]["union_raider_stat"] if t not in (old, new)] + [old]
    raw["user/union-raider"]["union_raider_stat"] = texts
    snap = snapshot(raw)
    pl = _Planner(snap, rank_settings(snap, BOSS, CAT)[0][0], BOSS, CAT, None)
    row = next(r for r in union_paths(pl) if r["kind"] == "raise" and r["after"] == new)
    assert row["delta_pct"] == pytest.approx((pl.ev.index(pl.items, {"nopct": extra}) / pl.base - 1) * 100, rel=1e-9)
    assert row["delta_pct"] > 0


def test_fixture_characters_give_sorted_positive_rows():
    for cls in ("나이트로드", "히어로", "비숍"):
        snap = snapshot(bundle(cls))
        pl = _Planner(snap, rank_settings(snap, BOSS, CAT)[0][0], BOSS, CAT, None)
        rows = union_paths(pl)
        assert [r["delta_pct"] for r in rows] == sorted((r["delta_pct"] for r in rows), reverse=True)
        assert all(r["delta_pct"] > 0 and r["delta_all_pct"] >= r["delta_pct"] - 1e-9 for r in rows)


def test_link_next_level_uses_official_next_text_and_unconditional_lines_only():
    """링크 스킬(2026-12-01): 넥슨 API의 다음 레벨 문구 그대로. 프리셋 쪽엔 다음 문구가 없어 현재 목록에서 이름·레벨로 채운다."""
    from engine.market.link_paths import diff, link_paths
    from engine.options import link_block
    from nexon.convert import link_skill_rows
    link = {"character_link_skill": [
        {"skill_name": "자신감", "skill_level": 2, "skill_description": "[마스터 레벨 : 3]",
         "skill_effect": "방어율 무시 10% 증가, HP가 100%인 몬스터 공격 시 데미지 14% 증가",
         "skill_effect_next": "방어율 무시 15% 증가, HP가 100%인 몬스터 공격 시 데미지 19% 증가"},
        {"skill_name": "무아", "skill_level": 2, "skill_description": "[마스터 레벨 : 3]",
         "skill_effect": "전투 상태에 돌입 시 데미지 11% 증가, 지속시간 10초",
         "skill_effect_next": "전투 상태에 돌입 시 데미지 16% 증가, 지속시간 10초"}],
        "character_link_skill_preset_1": [
        {"skill_name": "자신감", "skill_level": 2, "skill_description": "[마스터 레벨 : 3]",
         "skill_effect": "방어율 무시 10% 증가, HP가 100%인 몬스터 공격 시 데미지 14% 증가"}]}
    rows = link_skill_rows(link, 1)
    assert rows[1][0]["next"].startswith("방어율 무시 15%") and rows[1][0]["max"] == 3
    d = diff(link_block([{"skill_effect": "방어율 무시 10% 증가"}], 280), link_block([{"skill_effect": "방어율 무시 15% 증가"}], 280))
    assert d.ied == [pytest.approx((1 - 0.85 / 0.90) * 100)]

    raw = copy.deepcopy(bundle("나이트로드"))
    raw["character/link-skill"] = link
    snap = snapshot(raw)
    setting = rank_settings(snap, BOSS, CAT)[0][0]
    pl = _Planner(snap, setting, BOSS, CAT, None)
    got = link_paths(pl)
    assert [r["name"] for r in got] == ["자신감"]          # 무아(전투 상태 돌입 시)는 조건부라 빠진다
    assert got[0]["jobs"] == ["호영"]                     # 링크를 주는 직업(넥슨 owned_link_skill로 만든 표, 2026-12-03)
    ied = StatBlock(ied=[(1 - 0.85 / 0.90) * 100])
    assert got[0]["delta_pct"] == pytest.approx((pl.ev.index(pl.items, {"pct": ied}) / pl.base - 1) * 100, rel=1e-9)


def test_no_raider_data_gives_no_raider_rows():
    """API가 공격대 정보를 비워 주면(date 없음) 모든 공격대원을 '새로 키우라'고 하지 않는다(2026-12-02 화면 평가 9회차)."""
    raw = copy.deepcopy(bundle("나이트로드"))
    raw["user/union-raider"]["union_raider_stat"] = []
    snap = snapshot(raw)
    pl = _Planner(snap, rank_settings(snap, BOSS, CAT)[0][0], BOSS, CAT, None)
    assert union_paths(pl) == []


def test_link_jobs_table_from_owned_link_skill():
    """링크 → 직업 표(2026-12-03): 넥슨 응답의 character_owned_link_skill·character_class만 쓴다. 괄호 붙은 링크는 괄호 앞 이름으로 묶는다."""
    from engine.market.link_paths import LINK_JOBS
    from tools.derive_link_jobs import collect
    def b(cls, name):
        return {"character/link-skill": {"character_class": cls, "character_owned_link_skill": {"skill_name": name}}}
    assert collect([b("윈드브레이커", "시그너스 블레스(궁수)"), b("소울마스터", "시그너스 블레스(전사)"), b("호영", "자신감"),
                    {"character/link-skill": {"character_class": "x", "character_owned_link_skill": None}}]) == {
        "시그너스 블레스": ["소울마스터", "윈드브레이커"], "자신감": ["호영"]}
    assert LINK_JOBS["데몬스 퓨리"] == ["데몬슬레이어"] and LINK_JOBS["와일드 레이지"] == ["데몬어벤져"]
    assert len(LINK_JOBS["시그너스 블레스"]) == 5

