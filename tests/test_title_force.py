"""장비 프리셋별 칭호 포스(2026-12-04): 칭호는 장비 프리셋마다 따로 낄 수 있다(넥슨 공지).
API 총 포스는 지금 낀 프리셋 칭호 값이라, 다른 장비 프리셋을 평가할 때 그 칭호 차이만큼 바꾼다.
저장소 표본에는 포스 칭호가 없어 가상의 칭호 문장('아케인포스 +50')으로 시험한다."""
import copy

from engine.stats.force import character_force
from engine.stats.snapshot import Setting
from helpers import bundle
from nexon.convert import _title_force, snapshot


def _t(name, desc, expire=None):
    return {"title_name": name, "title_description": desc, "date_option_expire": expire}


def test_parses_force_lines_and_skips_expired_titles():
    eq = {"title_preset1": _t("가", "보스 공격 시 데미지 +10%\n아케인포스 +50"),
          "title_preset2": _t("나", "어센틱포스 +30"),
          "title_preset3": _t("다", "아케인포스 +50", "expired")}
    tf = _title_force(eq, 1)
    assert tf[1] == {"아케인": 50, "어센틱": 0}
    assert tf[2] == {"아케인": 0, "어센틱": 30}
    assert tf[3] == {"아케인": 0, "어센틱": 0}          # 옵션 기간이 끝난 칭호는 포스가 없다


def test_empty_presets_fall_back_to_preset_1_and_the_worn_title():
    eq = {"title": _t("가", "아케인포스 +50"), "title_preset1": None, "title_preset2": {}, "title_preset3": None}
    tf = _title_force(eq, 1)
    assert tf == {n: {"아케인": 50, "어센틱": 0} for n in (1, 2, 3)}   # 2·3번이 비면 1번 칭호(넥슨 공지)


def test_other_equipment_preset_swaps_only_the_title_share():
    snap = snapshot(bundle("레테"))
    s = copy.deepcopy(snap)
    a = s.active_equipment_preset
    other = next(n for n in (1, 2, 3) if n != a)
    s.title_force = {n: {"아케인": 0, "어센틱": 0} for n in (1, 2, 3)}
    s.title_force[a] = {"아케인": 50, "어센틱": 0}
    here = character_force(s, Setting(a, s.active_hyper_preset, s.active_ability_preset))
    there = character_force(s, Setting(other, s.active_hyper_preset, s.active_ability_preset))
    assert here["아케인"] == snap.arcane_force
    assert there["아케인"] == snap.arcane_force - 50
    assert there["어센틱"] == snap.authentic_force


def test_real_fixture_has_no_force_title():
    tf = snapshot(bundle("레테")).title_force       # 레테 칭호는 '스타포스 +30'(만료) — 아케인·어센틱 포스가 아니다
    assert all(v == {"아케인": 0, "어센틱": 0} for v in tf.values())


def test_user_entered_force_gets_no_title_correction():
    from server.service import choose
    snap = copy.deepcopy(snapshot(bundle("레테")))
    a = snap.active_equipment_preset
    other = next(n for n in (1, 2, 3) if n != a)
    snap.title_force = {n: {"아케인": 50 if n == a else 0, "어센틱": 30 if n == a else 0} for n in (1, 2, 3)}
    s, _ = choose(snap, 300.0, arcane_force=1400)
    f = character_force(s, Setting(other, s.active_hyper_preset, s.active_ability_preset))
    assert f["아케인"] == 1400                           # 사용자가 넣은 값 그대로
    assert f["어센틱"] == snap.authentic_force - 30      # 넣지 않은 종류는 칭호 차이가 붙는다
