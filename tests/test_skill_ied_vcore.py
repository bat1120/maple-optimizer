"""스킬별 방무 — 5차 스킬과 V 강화 코어(2026-12-05 사용자: 실방무도 확인해서 계산하도록).

문장은 넥슨 API(character/skill grade 5) 실측 그대로다(2026-12-05 제논 캐릭터 1명 조회):
강화 코어 'X 강화'의 설명에 '40레벨 : 몬스터 방어율 무시 20% 증가', 효과에 'X의 최종 데미지 N% 증가'."""
import pytest

from engine.market.skill_ied import armor_ratio, skill_ied
from helpers import bundle
from nexon.convert import snapshot

ROCKET = {"skill_name": "로켓 시스템 강화", "skill_level": 60, "skill_effect": "로켓 시스템의 최종 데미지 120% 증가",
          "skill_description": "[마스터 레벨 : 60]\r\n로켓 시스템을 강화한다.\n\n20레벨 : 크리티컬 확률 5% 증가\n40레벨 : 몬스터 방어율 무시 20% 증가"}


def _with_fifth(rows):
    return snapshot({**bundle("레테"), "character/skill_5": {"character_skill": rows}})


def test_enhancement_core_adds_20_ied_from_level_40_only_to_the_same_named_skill():
    low = {**ROCKET, "skill_name": "컴뱃 스위칭 강화", "skill_level": 39, "skill_effect": "컴뱃 스위칭의 최종 데미지 100% 증가",
           "skill_description": ROCKET["skill_description"].replace("로켓 시스템", "컴뱃 스위칭")}
    both = {**ROCKET, "skill_name": "홀로그램 그래피티 : 융합 강화",
            "skill_effect": "홀로그램 그래피티 : 융합/홀로그램 그래피티 : 점멸의 최종 데미지 11% 증가"}
    snap = _with_fifth([ROCKET, low, both])
    got = skill_ied(snap, ["로켓 시스템", "로켓 시스템 VI", "컴뱃 스위칭", "홀로그램 그래피티 : 융합", "홀로그램 그래피티 : 점멸"])
    assert got == {"로켓 시스템": [20.0], "홀로그램 그래피티 : 융합": [20.0], "홀로그램 그래피티 : 점멸": [20.0]}  # 39레벨·VI는 없음


def test_fifth_skill_text_replaces_the_hand_written_table_without_counting_twice():
    names = ["오버로드 : 템플러 온슬로트"]
    assert skill_ied(snapshot(bundle("레테")), names) == {"오버로드 : 템플러 온슬로트": [30.0]}       # API 없음 → 표(나무위키)
    api = _with_fifth([{"skill_name": "오버로드 : 템플러 온슬로트", "skill_level": 30,
                        "skill_effect": "최대 10명의 적을 500%의 데미지로 5번 공격, 몬스터 방어율 30% 추가 무시", "skill_description": ""}])
    assert skill_ied(api, names) == {"오버로드 : 템플러 온슬로트": [30.0]}                           # 두 번 세지 않는다


def test_enhancement_ied_makes_stat_ied_worth_less():
    """그 스킬이 이미 방무 20%를 더 받으면, 스탯 방무를 올렸을 때 덜 오른다(380% 보스)."""
    share = "체인 커맨드"                                                    # 레테 기준 지분에 있는 스킬
    core = {**ROCKET, "skill_name": f"{share} 강화", "skill_effect": f"{share}의 최종 데미지 120% 증가"}
    plain, with_core = snapshot(bundle("레테")), _with_fifth([core])
    assert armor_ratio(with_core, 380.0, 90.0, 93.0) < armor_ratio(plain, 380.0, 90.0, 93.0) <= 1.0 + 1e-9
    assert armor_ratio(with_core, 380.0, 90.0, 90.0) == pytest.approx(1.0)
