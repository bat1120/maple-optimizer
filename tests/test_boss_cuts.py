"""보스 솔플 컷(헥사환산) — 2026-12-09 사용자: "보스컷 같은 건 환산주스탯 커뮤니티 참고해", "다른 직업들도 확인해서 직업별로 반영해"."""
from agent import boss_cuts
from agent.conditions import read
from agent.tools import ToolBox, deal_gain_for_hwansan


def said(text):
    return read([{"role": "user", "content": text}])


def cut(boss, difficulty):
    return next(c for c in boss_cuts.data()["cuts"] if c["boss"] == boss and c["difficulty"] == difficulty)


def test_data_names_its_source_and_harder_difficulties_need_more():
    d = boss_cuts.data()
    assert "maplescouter" in d["source"] and d["measured"] and "직업" in d["note"] and "289" in d["note"]
    order = {x: i for i, x in enumerate(boss_cuts.DIFFS)}
    by_boss = {}
    for c in d["cuts"]:
        assert c["difficulty"] in order and isinstance(c["hexa"], int) and 5_000 < c["hexa"] < 300_000
        by_boss.setdefault(c["boss"], []).append(c)
    for rows in by_boss.values():
        rows.sort(key=lambda c: order[c["difficulty"]])
        assert [c["hexa"] for c in rows] == sorted(c["hexa"] for c in rows)      # 같은 보스는 난이도가 오를수록 컷이 높다
    assert {"스우", "세렌", "칼로스", "대적자", "카링"} <= set(by_boss)


def test_finds_the_boss_from_how_players_write_it():
    assert [boss_cuts.label(c) for c in boss_cuts.asked("환산 6만이면 익스우 가능해?")] == ["익스트림 스우"]
    assert [boss_cuts.label(c) for c in boss_cuts.asked("노말 칼로스 솔플 컷이 얼마야")] == ["노멀 칼로스"]
    assert [boss_cuts.label(c) for c in boss_cuts.asked("하세 잡으려면 환산 몇이야")] == ["하드 세렌"]
    assert {c["difficulty"] for c in boss_cuts.asked("세렌 솔플 가능해?")} >= {"노멀", "하드"}      # 난이도를 안 말하면 전부
    assert boss_cuts.asked("이카루스 스킬 쓸 수 있어? 가능해?") == []                              # '이카'는 낱말 앞에서만 줄임말
    assert boss_cuts.asked("익스우 방어율 알려줘") == []                                           # 컷을 묻는 말이 아니다


def test_a_supposed_score_is_compared_with_the_cut():
    """'환산 6만이면'은 내 지금 값이 아니라 가정이다 — 지금 환산으로 기억하지 않고, 컷과 견주는 데만 쓴다."""
    c = said("헥사환산 6만이면 익스우 가능해?")
    assert c.hwansan_now == {} and c.cut_hwansan == ("헥사환산", 60000)
    tb = ToolBox(lambda name, date=None: None, market=lambda: [])
    tb.conditions = c
    r = tb.run("boss_cut", {})
    row, want = r["bosses"][0], cut("스우", "익스트림")["hexa"]
    assert row["boss"] == "익스트림 스우" and row["cut"] == want and f"{want:,}" in row["cut_text"]
    if want > 60000:
        assert row["verdict"] == f"모자람 — 헥사환산 {want - 60000:,} 부족"
        assert row["need_gain_pct"] == round(deal_gain_for_hwansan(60000, want), 1)                  # 계획 도구와 같은 환산 → 실딜 셈
    else:
        assert row["verdict"].startswith("넘음")
    assert "maplescouter" in r["source"] and "직업" in r["note"]


def test_wanting_to_solo_a_boss_makes_its_cut_the_target():
    c = said("[조회한 캐릭터: 예시제논] 지금 헥사환산 40477인데 노말 칼로스 솔플하려면 얼마 들어?")
    assert c.hwansan_now == {"헥사환산": 40477}
    assert c.hwansan_target == ("헥사환산", cut("칼로스", "노멀")["hexa"])
    c = said("헥사환산 40477인데 5만 가려면? 노칼 가능해?")                                          # 목표를 직접 말했으면 그 숫자가 목표
    assert c.hwansan_target == ("헥사환산", 50000)


def test_without_a_score_the_tool_gives_cuts_and_asks_for_one():
    tb = ToolBox(lambda name, date=None: None, market=lambda: [])
    tb.conditions = said("노말 대적자 솔플 컷 알려줘")
    r = tb.run("boss_cut", {})
    assert [b["boss"] for b in r["bosses"]] == ["노멀 대적자"] and "verdict" not in r["bosses"][0]
    assert "헥사환산을 알려 주면" in r["next"]
    c = said("환산 5만이면 하세 가능해?")                                                           # 일반 환산으로 물으면 기준이 다르다고 알린다
    tb.conditions = c
    assert "헥사환산 기준" in tb.run("boss_cut", {})["kind_note"]


def test_a_cut_question_does_not_ask_back_which_phase():
    """'노말 칼로스 솔플 컷'은 방어율이 필요 없는 질문이다 — 1페·2페를 되묻지 않고 바로 컷을 답한다."""
    c = said("노말 칼로스 솔플 컷 알려줘")
    assert c.ambiguous is None and not c.ambiguous_last
    c = said("헥사환산 6만이면 익스우 가능해?")
    assert c.ambiguous is None and [boss_cuts.label(b) for b in c.boss_cuts] == ["익스트림 스우"]
    assert said("칼로스 노멀 기준으로 뭐부터 올려?").ambiguous                                       # 컷 질문이 아니면 그대로 되묻는다
