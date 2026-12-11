"""대화 조건(2026-12-05 사용자: 고려할 게 많다 — 단순 직렬로는 안 될 것 같다): 사용자가 말한 캐릭터·가진 메소·보스를
질문 사이에 유지하고, 도구 인자를 거기서 채운다. 모델이 사용자가 말하지 않은 방어율·예산을 넣으면 막는다. OpenAI 호출 없음(가짜 클라이언트)."""
import json
from types import SimpleNamespace as NS

from agent.conditions import boss_of, budget_of, power_of, read
from agent.loop import fill_arguments, run_agent
from agent.tools import ToolBox
from helpers import bundle
from nexon.convert import snapshot


def test_budget_is_read_only_when_said_as_money_on_hand():
    assert budget_of("50억 있는데 어디까지 올려") == (5_000_000_000, "50억")
    assert budget_of("예산 1조 2000억으로 뭐 할까") == (1_200_000_000_000, "1조 2000억")
    assert budget_of("가진 메소는 450억 5000만") == (45_050_000_000, "450억 5000만")
    assert budget_of("300억으로 카링 하드 기준") == (30_000_000_000, "300억")
    assert budget_of("300억짜리 템 살까") is None and budget_of("1억당 효율이 뭐야") is None   # 템 값·단위는 예산이 아니다


def test_boss_names_become_defense_and_ambiguous_ones_are_asked():
    assert boss_of("카링 하드 기준")[0] == {"id": "kaling-hard", "label": "카링 하드", "defense": 380.0}
    assert boss_of("세렌 하드 1페")[0]["id"] == "seren-hard-1"
    assert boss_of("검마 잡으려고")[0] == {"id": None, "label": "검은 마법사", "defense": 300.0}   # 하드·익스트림 모두 300
    assert boss_of("방어율 380% 기준")[0]["defense"] == 380.0 and boss_of("380 보스")[0]["defense"] == 380.0
    none, why = boss_of("칼로스 노멀")                                                      # 1페이즈 330 · 2페이즈 380
    assert none is None and "330%" in why and "380%" in why and "칼로스는" in why
    assert boss_of("칼로스 노멀 2페 기준")[0]["defense"] == 380.0


def test_conditions_persist_across_questions_and_only_user_text_counts():
    c = read([{"role": "user", "content": "[조회한 캐릭터: 예시제논] 50억 있어"},
              {"role": "assistant", "content": "300억이면 카링 하드도 돼요"},                 # 모델 답에서 읽지 않는다
              {"role": "user", "content": "그럼 루시드 하드 기준으로"},
              {"role": "user", "content": "아니 카링 하드"}])
    assert (c.character, c.budget, c.boss_id, c.boss_defense) == ("예시제논", 5_000_000_000, "kaling-hard", 380.0)
    line = c.line()
    assert "예시제논" in line and "가진 메소 50억(budget=5000000000)" in line and "카링 하드(방어율 380%, 요구 포스 포함)" in line
    assert "정하지 못한 조건" in read([{"role": "user", "content": "칼로스 노멀 기준"}]).line()


def test_fill_arguments_uses_conditions_and_blocks_values_the_user_did_not_say():
    texts = ["[조회한 캐릭터: 레테] 50억 있어", "카링 하드 기준"]
    c = read([{"role": "user", "content": t} for t in texts])
    args = {"name": "레테"}
    assert fill_arguments("budget_roadmap", args, c, texts) is None
    assert args == {"name": "레테", "budget": 5_000_000_000, "boss_defense": 380.0}
    assert "카링 하드" in fill_arguments("budget_roadmap", {"name": "레테", "boss_defense": 300}, c, texts)["error"]
    assert "50억" in fill_arguments("budget_roadmap", {"name": "레테", "budget": 30_000_000_000}, c, texts)["error"]
    plain = read([{"role": "user", "content": "[조회한 캐릭터: 레테] 뭐부터 해"}])
    assert fill_arguments("upgrade_paths", {"name": "레테", "boss_defense": 300}, plain, ["뭐부터 해"]) is None     # 기본값은 된다
    assert "boss_defense=380" in fill_arguments("upgrade_paths", {"name": "레테", "boss_defense": 380}, plain, ["뭐부터 해"])["error"]
    args = {"name": "레테"}
    assert fill_arguments("upgrade_paths", args, plain, ["뭐부터 해"]) is None and args == {"name": "레테"}   # 조건이 없으면 채우지 않는다


def test_toolbox_uses_the_listed_boss_with_force_when_a_boss_was_named():
    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    tb.conditions = read([{"role": "user", "content": "카링 하드 기준"}])
    named = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": 5, "boss_defense": 380.0})
    tb.conditions = None
    number = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": 5, "boss_defense": 380.0})
    assert "error" not in named and named["boss"]["id"] == "kaling-hard" and named["boss"]["name"] == "카링 하드"
    assert number["boss"]["name"] == "방어율 380%"


def _call(name, args, cid="c1"):
    return NS(output=[NS(type="function_call", call_id=cid, name=name, arguments=json.dumps(args, ensure_ascii=False))],
              output_text="", status="completed", usage=NS(input_tokens=1, output_tokens=1))


def test_agent_loop_puts_conditions_in_instructions_and_fills_the_next_questions_tool_call():
    """앞 질문에서 말한 '50억'·'카링 하드'를 다음 질문에서 모델이 빼먹어도 도구는 그 값으로 돈다."""
    seen = []
    final = NS(output=[NS(type="message", content=[NS(type="output_text", text="계획이에요")])], output_text="계획이에요",
               status="completed", usage=NS(input_tokens=1, output_tokens=1))
    seq = [_call("budget_roadmap", {"name": "레테"}), final]

    def create(**kw):
        seen.append(kw["instructions"])
        return seq.pop(0)

    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    messages = [{"role": "user", "content": "[조회한 캐릭터: 레테] 50억 있어. 카링 하드 기준"},
                {"role": "assistant", "content": "알겠어요"},
                {"role": "user", "content": "그럼 주문서 작은?"}]
    ev = list(run_agent(NS(responses=NS(create=create)), tb, messages))
    call = next(e for e in ev if e["type"] == "tool_call")
    result = next(e for e in ev if e["type"] == "tool_result")["result"]
    assert call["input"] == {"name": "레테", "budget": 5_000_000_000, "boss_defense": 380.0}
    assert "error" not in result and result["budget_text"] == "50억"
    assert "대화 조건" in seen[0] and "카링 하드" in seen[0]


def test_ambiguous_boss_is_asked_without_calling_the_model_and_the_short_answer_resolves_it():
    """조건 확인 단계: '칼로스 노멀'은 1·2페이즈 방어율이 달라 모델을 부르지 않고 바로 묻는다. '2페'만 답해도 노멀 2페이즈로 정한다."""
    def never(**kw):
        raise AssertionError("모델을 부르면 안 된다")

    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    first = [{"role": "user", "content": "[조회한 캐릭터: 레테] 칼로스 노멀 기준으로 계획 짜줘"}]
    ev = list(run_agent(NS(responses=NS(create=never)), tb, first))
    assert [e["type"] for e in ev] == ["text", "done"] and "330%" in ev[0]["text"] and "380%" in ev[0]["text"]
    c = read(first + [{"role": "assistant", "content": ev[0]["text"]}, {"role": "user", "content": "2페"}])
    assert (c.boss_id, c.boss_defense, c.ambiguous) == ("kalos-normal-2", 380.0, None)
    later = read(first + [{"role": "assistant", "content": "?"}, {"role": "user", "content": "주문서 작은?"}])
    assert later.ambiguous and not later.ambiguous_last          # 다음 질문에서는 막지 않고 모델이 물어보게(조건 줄에 남는다)


def test_erda_fragment_price_and_presets_are_read_from_what_the_user_said():
    """2026-12-05 사용자: 솔 에르다랑 프리셋도 넣어 — 가진 솔 에르다·조각 값·프리셋(장비·하이퍼·어빌, '지금 낀 세팅')."""
    def one(t):
        return read([{"role": "user", "content": t}])
    assert one("솔 에르다 200개 있어").erda == 200 and one("에르다 1500개").erda == 1500
    assert one("솔 에르다 조각 50개 있어").erda is None                                      # 조각 개수는 솔 에르다가 아니다
    assert one("조각 700만이야").fragment_price == 7_000_000 and one("조각값 650만").fragment_price == 6_500_000
    assert one("장비 프리셋 2 기준").preset == {"equipment": 2} and one("2번 프리셋으로").preset == {"equipment": 2}
    assert one("하이퍼 3번, 어빌 프리셋 1").preset == {"hyper": 3, "ability": 1}
    assert one("프리셋 25").preset == {}
    c = read([{"role": "user", "content": "장비 프리셋 2"}, {"role": "user", "content": "아니 지금 낀 세팅으로"}])
    assert c.active_preset and c.preset == {}                                                # 뒤에 말한 것이 이긴다
    line = read([{"role": "user", "content": "솔 에르다 300개, 조각 650만, 장비 프리셋 3"}]).line()
    assert "솔 에르다 300개(erda=300" in line and "650만 메소(fragment_price=6500000)" in line and "장비 3번" in line


def test_fill_arguments_fills_trace_price_and_blocks_invented_ones():
    """2026-12-06 사용자: 주흔 기본값 2700으로 하고 변경 가능하게 — 말한 값은 채우고, 지어낸 값은 막는다(빼면 도구가 2700)."""
    texts = ["[조회한 캐릭터: 레테] 주흔 3000이야 전투력 1억 목표"]
    c = read([{"role": "user", "content": t} for t in texts])
    args = {"name": "레테"}
    assert fill_arguments("target_roadmap", args, c, texts) is None and args["trace_price"] == 3000
    assert "trace_price=5000" in fill_arguments("target_roadmap", {"name": "레테", "trace_price": 5000}, c, texts)["error"]
    plain = read([{"role": "user", "content": "전투력 1억 목표"}])
    blank = {"name": "레테"}
    assert fill_arguments("target_roadmap", blank, plain, ["전투력 1억 목표"]) is None and "trace_price" not in blank


def test_fill_arguments_fills_erda_and_fragment_price_and_blocks_invented_ones():
    texts = ["[조회한 캐릭터: 레테] 500억 있고 솔 에르다 300개, 조각 650만"]
    c = read([{"role": "user", "content": t} for t in texts])
    args = {"name": "레테"}
    assert fill_arguments("consult_best", args, c, texts) is None
    assert args == {"name": "레테", "budget": 50_000_000_000, "erda": 300, "fragment_price": 6_500_000}
    assert "erda=999" in fill_arguments("consult_best", {"name": "레테", "erda": 999}, c, texts)["error"]
    plain = read([{"role": "user", "content": "500억 있어"}])
    assert fill_arguments("consult_best", {"name": "레테", "fragment_price": 7_000_000}, plain, ["500억 있어"]) is None   # 기본값
    assert "fragment_price" in fill_arguments("consult_best", {"name": "레테", "fragment_price": 4_800_000}, plain, ["500억 있어"])["error"]


def test_presets_narrow_every_character_tool_and_active_means_the_worn_preset():
    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    free = tb.run("lookup_character", {"name": "레테"})["evaluation_setting"]
    assert free["equipment"] == 2                                                            # 고르지 않으면 보스 최적(레테는 장비 2)
    tb.conditions = read([{"role": "user", "content": "장비 프리셋 1, 하이퍼 2번 기준"}])
    s = tb.run("lookup_character", {"name": "레테"})["evaluation_setting"]
    assert (s["equipment"], s["hyper"]) == (1, 2)
    plan = tb.run("budget_roadmap", {"name": "레테", "budget": 5_000_000_000})
    assert plan["evaluation_setting"]["equipment"] == 1 and plan["evaluation_setting"]["hyper"] == 2
    # 적용 중이 아닌 프리셋(레테는 장비 1·하이퍼 1을 끼고 있다)을 골라도 돈다 — 2026-12-05 실호출: 프리셋 데이터를 지웠더니 보정이 KeyError
    tb.conditions = read([{"role": "user", "content": "장비 프리셋 3, 하이퍼 2번, 어빌 프리셋 3"}])
    s = tb.run("lookup_character", {"name": "레테"})
    assert "error" not in s and (s["evaluation_setting"]["equipment"], s["evaluation_setting"]["hyper"], s["evaluation_setting"]["ability"]) == (3, 2, 3)
    paths = tb.run("upgrade_paths", {"name": "레테"})
    assert "error" not in paths
    tb.conditions = read([{"role": "user", "content": "지금 낀 세팅으로"}])
    s = tb.run("lookup_character", {"name": "레테"})["evaluation_setting"]
    assert s == {"equipment": 1, "hyper": 1, "ability": 1, "union": 2, "link": 1}             # 레테가 적용 중인 프리셋


def test_consult_best_tool_keeps_hexa_inside_the_erda_the_user_has():
    """목표 세팅 컨설팅(화면과 같은 계산)을 AI 도구로 — 가진 솔 에르다를 넣으면 HEXA 코어를 그 개수 안에서만 고른다."""
    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    free = tb.run("consult_best", {"name": "레테", "budget": 50_000_000_000})
    assert "error" not in free and free["budget_text"] == "500억" and free["mix"]["picks"] and free["stars"]
    assert free["erda_have"] is None
    if free["erda_needed"] > 0:
        cap = max(1, free["erda_needed"] // 3)
        held = tb.run("consult_best", {"name": "레테", "budget": 50_000_000_000, "erda": cap})
        assert held["erda_have"] == cap and held["erda_needed"] <= cap
    assert "가진 메소" in tb.run("consult_best", {"name": "레테"})["error"]


def test_power_target_is_read_and_money_amounts_are_not():
    """2026-12-06 사용자: 'AI한테 1억 5000이 목표라니까 안 알려 주던데' — 억 뒤의 만 없는 숫자는 전투력 단위(만)."""
    assert power_of("1억 5000이 목표야") == (150_000_000, "1억 5000만")
    assert power_of("전투력 1억 5천 찍고 싶어") == (150_000_000, "1억 5000만")
    assert power_of("전투력 목표 8000만") == (80_000_000, "8000만")
    assert power_of("전투력 2억까지") == (200_000_000, "2억")
    assert power_of("지금 전투력 1억 2000") is None and power_of("50억까지 써도 돼") is None   # 지금 값·메소는 목표가 아니다
    for money in ("50억 있어", "1억 5000만 메소 있어", "300억짜리 템", "1억당 효율"):
        assert power_of(money) is None, money
    # 2026-12-09 사용자: '전투력 1억 5000되려면 어떻게 행야해'를 못 읽어 AI가 "목표가 맞는지 확인해 달라"고만 했다
    assert power_of("전투력 1억 5000되려면 어떻게 행야해") == (150_000_000, "1억 5000만")
    assert power_of("전투력 2억 가려면 뭐부터 해") == (200_000_000, "2억")
    assert power_of("지금 전투력 1억 2000 되는데") is None                       # 지금 값은 여전히 목표가 아니다
    for not_goal in ("지금 전투력 8000만 되게 낮지?", "내 전투력 1억 되면서 보스 잡기 쉬워졌어", "지금 전투력 1억 2000 되면 어느 보스 가능?"):
        assert power_of(not_goal) is None, not_goal                          # '되게'(=매우)·'되면'은 목표가 아니다(2026-12-09 검토)
    assert power_of("지금 전투력 1억 2000인데 1억 5000 되려면") == (150_000_000, "1억 5000만")
    # 2026-12-09 운영 로그: 오타 '되렴념'을 못 읽어 AI가 실딜 목표로 바꿔 '목표에 못 미쳐요'라고 답했다
    assert power_of("전투력 1억 5000되렴념 뭐부터해야해") == (150_000_000, "1억 5000만")
    c = read([{"role": "user", "content": "[조회한 캐릭터: 레테] 1억 5000이 목표라니까"}])
    assert c.power_target == 150_000_000 and c.budget is None
    assert "target_power=150000000" in c.line()


def test_fill_arguments_fills_target_power_and_blocks_invented_ones():
    texts = ["[조회한 캐릭터: 레테] 전투력 1억 5000이 목표"]
    c = read([{"role": "user", "content": t} for t in texts])
    args = {"name": "레테"}
    assert fill_arguments("target_roadmap", args, c, texts) is None and args["target_power"] == 150_000_000
    pct = {"name": "레테", "target_gain_pct": 20}
    assert fill_arguments("target_roadmap", pct, c, texts) is None and "target_power" not in pct   # 모델이 %로 물으면 그대로
    assert "target_power=200000000" in fill_arguments("target_roadmap", {"name": "레테", "target_power": 200_000_000}, c, texts)["error"]


def test_target_roadmap_turns_a_power_target_into_a_gain_at_zero_defense_and_states_the_assumption():
    """레테는 지금 장비1·하이퍼1·어빌1을 끼고 있고(스탯창 전투력 72,267,618) 보스 계산 기준은 장비2·하이퍼3·어빌2다."""
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    worn = ToolBox(load, market=lambda: [])
    worn.conditions = read([{"role": "user", "content": "지금 낀 세팅으로 전투력 8000만이 목표"}])   # 기준 = 지금 낀 세팅 → 스탯창 값
    r = worn.run("target_roadmap", {"name": "레테", "target_power": 80_000_000})
    p = r["power"]
    assert p["current_power"] == 72_267_618 and p["current_power_text"] == "7226만" and p["target_power_text"] == "8000만"
    assert "넥슨 스탯창" in p["current_power_source"]
    assert p["target_gain_pct"] == round((80_000_000 / 72_267_618 - 1) * 100, 2)
    # 2026-12-07 사용자: '인게임에서 보여 주는 전투력으로 맞추자' — 가정은 실측으로 맞춘 전투력 공식
    assert "전투력 공식" in p["assumption"] and "HEXA 스킬 코어" in p["assumption"]
    same = worn.run("target_roadmap", {"name": "레테", "target_gain_pct": (80_000_000 / 72_267_618 - 1) * 100, "boss_defense": 0})
    assert [s.get("name") for s in r["steps"]] == [s.get("name") for s in same["steps"]]
    assert r["steps"] and r["final_ratio"] == same["final_ratio"]
    low = worn.run("target_roadmap", {"name": "레테", "target_power": 70_000_000})
    assert low["power"]["reached"] is True and "steps" not in low
    assert "11배" in worn.run("target_roadmap", {"name": "레테", "target_power": 10**10})["error"]


def _power_value(snap, setting):
    """인게임 전투력 공식 값을 테스트에서 따로 계산한다: 최대 스탯공격력 ÷ (1+데미지) × (1+데미지+보공) × (1.35+크뎀)."""
    from engine.stats.evaluate import predict_setting
    from engine.stats.formula import stat_attack_max
    from engine.stats.jobs import job_profile
    from engine.stats.residual import preset_items
    from server import service
    f = predict_setting(snap, setting, service.CATALOG)
    sa = stat_attack_max(f, job_profile(snap.character_class), preset_items(snap, setting.equipment)["무기"].part)
    return sa / (1 + f.dmg / 100) * (1 + (f.dmg + f.boss) / 100) * (1.35 + f.cd / 100)


def test_power_target_uses_the_power_of_the_setting_the_plan_is_built_on():
    """2026-12-06 운영: 다른 프리셋을 낀 캐릭터의 스탯창 전투력(5361만)을 보스 세팅 전투력으로 썼다 — 출처가 맞을 때만 쓴다."""
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    # 2026-12-06 사용자: 알려 주질 않으니 답답하다 — 되묻지 않고 추정한다. 2026-12-07 사용자: '인게임에서 보여 주는 전투력으로 맞추자' —
    # 두 세팅의 전투력 공식 값 비율(실딜이 아니라)
    from engine.stats.evaluate import rank_settings
    from server import service
    snap, b0 = load("레테"), service.boss(0.0)
    best = rank_settings(snap, b0, service.CATALOG)[0][0]
    ratio = _power_value(snap, best) / _power_value(snap, snap.active_setting)
    est = ToolBox(load, market=lambda: []).run("target_roadmap", {"name": "레테", "target_power": 80_000_000})["power"]
    assert est["current_power"] == int(72_267_618 * ratio) and ratio != 1
    assert est["current_power_source"].startswith("오늘 추정") and "장비2·하이퍼3·어빌2" in est["current_power_source"]
    assert est["current_power"] == service.power_estimate(snap, best)
    assert "7226만은 지금 낀 세팅(장비1·하이퍼1·어빌1)" in est["current_power_source"]
    asked = []
    def power(name, eq, hy, ab):
        asked.append((eq, hy, ab))
        return {"status": "found", "value": 76_000_000, "date": "2026-12-01"}
    found = ToolBox(load, market=lambda: [], power=power).run("target_roadmap", {"name": "레테", "target_power": 80_000_000})["power"]
    # 2026-12-07 사용자: '전투력도 오늘 거에서 나와야지' — 예전 날의 기록(그 뒤 오른 스펙이 빠진 값)은 참고로만, 숫자는 오늘 추정
    assert asked == [(2, 3, 2)] and found["current_power"] == est["current_power"]
    assert "2026-12-01의 게임 기록은 7600만(그 뒤 오른 스펙은 빠진 값)" in found["current_power_source"]
    said = ToolBox(load, market=lambda: [], power=power)
    said.conditions = read([{"role": "user", "content": "지금 전투력 7800만인데 8000만이 목표"}])
    assert said.conditions.power_target == 80_000_000 and said.conditions.power_now == 78_000_000
    p = said.run("target_roadmap", {"name": "레테", "target_power": 80_000_000})["power"]
    assert p["current_power"] == 78_000_000 and "사용자가 말한" in p["current_power_source"]   # 사용자가 말한 값이 먼저


def test_target_roadmap_says_whether_the_target_is_reached_and_keeps_the_plan_short():
    """2026-12-06 운영: 목표에 못 간 120단계 계획의 누적 비용을 '끝까지 934억'으로 답했다."""
    tb = ToolBox(lambda name, date=None: snapshot(bundle("레테")), market=lambda: [])
    far = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": 900})
    assert far["reached"] is False and far["result"].startswith("목표 못 감")
    assert "목표까지의 비용이 아니라" in far["result"] and far["total_cost_text"] in far["result"]
    assert len(far["steps"]) <= 12 and far["steps_total"] > 12 and far["by_item"]
    assert all("end_ratio_after" in g for g in far["by_item"]) and "equipment_steps" not in far
    near = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": 3})
    assert near["reached"] is True and near["result"].startswith("목표 도달")
    # 2026-12-06 사용자: '173단계라는데 어떻게 173단계야' — 템 수로 먼저, 단계(한 성·한 레벨씩)는 뒤에
    assert near["result"].startswith("목표 도달: 템 ") and f"단계로는 {len(near['steps'])}" in near["result"]
    assert f"단계로는 {far['steps_total']}" in far["result"] and "부위" in far["result"]
    # 2026-12-06 사용자: 마지막 단계에 어떤 템들이 있어야 되는지 — 부위마다 한 줄, 같은 부위의 스타포스·큐브는 합친다
    ends = far["end_state"]
    assert len({(e["slot"], e["name"]) for e in ends}) == len(ends) and all(e["do"] for e in ends)
    assert any(e["do"].endswith("성") or "성 + 잠재" in e["do"] for e in ends)


def test_settings_best_carries_todays_power_estimate_for_the_boss_setting():
    """2026-12-07 사용자: '검색하면 그 캐릭 정보를 다 불러오잖아 — 전투력도 오늘 거에서 나와야지'. 화면 큰 숫자와 AI 목표 전투력이 같은 값."""
    from server import service
    snap = snapshot(bundle("레테"))
    s = service.settings(snap, 300.0)
    top = service.Setting(**s["best"]["setting"])
    want = int(snap.final.combat_power * _power_value(snap, top) / _power_value(snap, snap.active_setting))
    assert s["best"]["power_estimate"] == want and want != snap.final.combat_power
    assert service.power_estimate(snap, snap.active_setting) is None                   # 지금 낀 세팅이면 넥슨 값 그대로


def test_combat_power_formula_tracks_the_in_game_power_across_settings():
    """2026-12-07 사용자: '전투력 기준을 제대로 — 인게임에서 보여 주는 전투력으로'. 같은 캐릭터가 보스 세팅·사냥 세팅을 끼고 받은
    넥슨 전투력(1억 1959만 · 7226만)의 비가 공식 값의 비와 2% 안에서 맞는다 — 넥슨 값 하나에 공식 비율을 곱하는 추정의 근거."""
    from helpers import pair_bundle
    from engine.stats.formula import combat_power_index
    from engine.stats.jobs import job_profile
    from engine.stats.residual import preset_items

    def both(name):
        s = snapshot(pair_bundle(name))
        weapon = preset_items(s, s.active_setting.equipment)["무기"].part
        return s.final.combat_power, combat_power_index(s.final, job_profile(s.character_class), weapon)
    (boss_cp, boss_f), (hunt_cp, hunt_f) = both("레테_boss"), both("레테_hunt2")
    assert boss_cp != hunt_cp
    assert abs((boss_cp / hunt_cp) / (boss_f / hunt_f) - 1) < 0.02


def test_power_target_plan_measures_steps_in_combat_power_not_boss_damage():
    """전투력 목표 계획은 단계 효과를 전투력 공식으로 잰다 — 방무만 올리는 단계는 전투력을 안 올려 계획에 들어가지 않는다."""
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    r = ToolBox(load, market=lambda: []).run("target_roadmap", {"name": "레테", "target_power": 150_000_000})
    assert "전투력 공식" in r["power"]["assumption"] and r["result"].count("전투력 +") == 1
    for st in r["steps"] + [x for v in (r.get("by_item") or []) for x in ([v] if isinstance(v, dict) else [])]:
        assert "방어율 무시" not in str(st.get("target", "")), st


def test_plans_state_the_end_state_in_all_three_units_consistently():
    """2026-12-09 사용자: '전투력으로 물어보든 실딜로 물어보든 환산주스탯으로 물어보든 일관된 답이 나와야' — 계획마다 끝 상태를
    보스 실딜 %·전투력 %(약 몇)·환산 주스탯 세 단위로 같이 준다. 계획 지표로 잰 값은 그 단위의 숫자와 같아야 한다."""
    import re

    import pytest

    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    tb.conditions = read([{"role": "user", "content": "지금 낀 세팅으로 전투력 8000만이 목표"}])
    r = tb.run("target_roadmap", {"name": "레테", "target_power": 80_000_000})
    m = r["metrics"]
    assert m["power_gain_pct"] == pytest.approx(r["final_ratio"] - 100, abs=0.01)        # 전투력 목표 = 전투력으로 잰 계획
    assert m["boss_label"] == "방어율 300%"                                              # 세팅은 방어율 0으로 골라도 실딜은 300% 기준
    after = r["power"]["estimated_power_after_text"].split("(")[0]
    assert f"전투력 +{m['power_gain_pct']:.2f}%(약 {after})" in r["all_units"]
    assert f"보스 실딜(방어율 300%) +{m['boss_gain_pct']:.2f}%" in r["all_units"] and "환산 주스탯 +" in r["all_units"]
    deal = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": 5})
    assert deal["metrics"]["boss_gain_pct"] == pytest.approx(deal["final_ratio"] - 100, abs=0.01)   # 실딜 목표 = 실딜로 잰 계획
    b = tb.run("budget_roadmap", {"name": "레테", "budget": 30_000_000_000})
    assert b["metrics"]["boss_gain_pct"] == pytest.approx(b["gain_pct"], abs=0.01)
    stat = float(re.search(r"환산 주스탯 \+([\d,]+)", b["all_units"]).group(1).replace(",", ""))
    assert stat == pytest.approx(b["main_stat"], rel=0.01)                              # 예산 계획 화면의 환산 주스탯과 같은 셈


def test_hwansan_values_and_targets_are_read_from_the_conversation():
    """2026-12-09 사용자: '헥사환산으로 물어도 되게' — '환산 48,773 헥사환산 40,477'은 지금 값, '헥사환산 8만 되려면'은 목표."""
    from agent.conditions import hwansan_of
    assert hwansan_of("환산 48,773 헥사환산 40,477") == [("환산", 48773, False), ("헥사환산", 40477, False)]
    assert hwansan_of("헥사환산 8만 되려면 얼마 들어?") == [("헥사환산", 80000, True)]
    assert hwansan_of("목표 헥사환산 9만") == [("헥사환산", 90000, True)]
    assert hwansan_of("지금 헥사 환산은 4만 477") == [("헥사환산", 40477, False)]
    assert hwansan_of("헥사환산 40477인데 6만까지 가려면") == [("헥사환산", 40477, False), ("헥사환산", 60000, True)]
    assert hwansan_of("환산 10% 오르면") == [] and hwansan_of("300억 있어") == []
    # 2026-12-09 운영 로그: '6만대 가려면'을 지금 값으로 읽어 AI가 '이미 6만대'라고 답했다
    assert hwansan_of("환산 6만대 가려면 어떻게해야해") == [("환산", 60000, True)]
    assert hwansan_of("헥사환산 40477인데 6만 이상 가려면") == [("헥사환산", 40477, False), ("헥사환산", 60000, True)]
    c = read([{"role": "user", "content": "[조회한 캐릭터: 레테] 환산 48,773 헥사환산 40,477"},
              {"role": "user", "content": "헥사환산 8만 되려면?"}])
    assert c.hwansan_now == {"환산": 48773, "헥사환산": 40477} and c.hwansan_target == ("헥사환산", 80000)
    assert "target_hwansan=80000" in c.line() and c.power_target is None and c.budget is None
    args = {"name": "레테"}
    assert fill_arguments("target_roadmap", args, c, ["헥사환산 8만 되려면?"]) is None and args["target_hwansan"] == 80000
    assert "target_hwansan=90000" in fill_arguments("target_roadmap", {"name": "레테", "target_hwansan": 90000}, c, [])["error"]


def test_target_roadmap_turns_a_hwansan_target_into_a_deal_target():
    """목표 헥사환산 ÷ 지금 헥사환산 = 실딜 목표. 지금 값을 모르면 계산하지 않고 물어보게 한다."""
    import pytest

    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    tb.conditions = read([{"role": "user", "content": "헥사환산 4만 되려면"}])
    assert "지금 헥사환산을 모른다" in tb.run("target_roadmap", {"name": "레테", "target_hwansan": 40000})["error"]
    tb.conditions = read([{"role": "user", "content": "헥사환산 40,000 이고 헥사환산 42,000 되려면"}])
    r = tb.run("target_roadmap", {"name": "레테", "target_hwansan": 42000})
    h = r["hwansan"]
    assert h["kind"] == "헥사환산" and h["now"] == 40000 and h["target_gain_pct"] == pytest.approx(13.33, abs=0.01)   # (42000/40000)^(1/0.39)
    same = tb.run("target_roadmap", {"name": "레테", "target_gain_pct": h["target_gain_pct"]})
    assert r["final_ratio"] == same["final_ratio"]                                      # 실딜 +5% 목표와 같은 계획
    assert h["after"] == int(40000 * (r["final_ratio"] / 100) ** 0.39) >= 42000
    assert "헥사환산 40,000 → 약" in r["all_units"]


def test_every_deal_tool_carries_the_hwansan_rate_the_user_said():
    """2026-12-09 사용자: '다 똑같이 적용해' — 환산·헥사환산을 말했으면 실딜 %가 나오는 도구마다 실딜 1%당 환산 값을 붙인다."""
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    plain = tb.run("rank_settings", {"name": "레테"})
    assert "hwansan_per_1pct" not in plain                                              # 말하지 않았으면 붙이지 않는다
    tb.conditions = read([{"role": "user", "content": "환산 48,773 헥사환산 40,477"}])
    r = tb.run("rank_settings", {"name": "레테"})
    assert r["hwansan_per_1pct"] == {"환산": 189.6, "헥사환산": 157.4}                     # 실딜 1%면 점수 1.01^0.39배
    assert "hwansan_per_1pct" not in tb.run("starforce_cost", {"level": 200, "start": 17, "target": 18, "destroy_cost": 0})


def test_every_deal_number_has_its_hwansan_text_next_to_it():
    """2026-12-09 운영 로그: 환율(1%당 값)만 주니 AI가 '환산 상승량은 측정값이 없다'고 했다 — 실딜 % 칸 옆에 환산 글자를 미리 붙인다."""
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    assert "_hwansan" not in str(tb.run("rank_settings", {"name": "레테"}))
    tb.conditions = read([{"role": "user", "content": "환산 48,773 헥사환산 40,477"}])
    r = tb.run("budget_roadmap", {"name": "레테", "budget": 30_000_000_000})
    g = r["gain_pct"]
    up = lambda now: round(now * (1 + g / 100) ** 0.39 - now)   # noqa: E731
    assert r["gain_pct_hwansan"] == f"환산 +{up(48773):,} · 헥사환산 +{up(40477):,}"


def test_hwansan_follows_the_site_measurements_not_a_proportional_rule():
    """2026-12-09 사용자: '저 헥사 6만의 템들을 환산주스탯 사이트에 직접 넣었을 때 어떻게 되는지 봐바' — maplescouter 직접입력으로 잰 값.
    실딜 비례로 보면 헥사환산 6만 계획(실딜 +48.382%) 끝이 60,060이었는데 사이트는 47,145였다. 공격력(실딜 ∝ 공격력)만 바꾼 보스380 헥사환산."""
    import pytest
    from agent.tools import deal_gain_for_hwansan, hwansan_after
    assert hwansan_after(40477, 48.382) == pytest.approx(47145, rel=0.01)              # 계획 끝 상태를 사이트에 넣은 값
    xenon = {1000: 29935, 2000: 38466, 2304: 40477, 3000: 44555, 4608: 52613, 10000: 70623}   # 제논: 기본 공격력 → 헥사환산
    adele = {1000: 24052, 2000: 33973, 2304: 35782, 4608: 46866, 10000: 64052}               # 아델: 같은 실험
    for table in (xenon, adele):
        for atk, score in table.items():
            guess = hwansan_after(table[2304], (atk / 2304 - 1) * 100)
            if score >= 29000:                                                          # 지수를 맞춘 구간(3만~10만)
                assert guess == pytest.approx(score, rel=0.03)
            else:                                                                       # 그 아래는 곡선이 가팔라 더 어긋난다(아델 2.4만: +7.4%)
                assert guess == pytest.approx(score, rel=0.08)
    assert deal_gain_for_hwansan(40477, 60000) == pytest.approx(174.4, abs=0.5)         # 헥사환산 6만은 실딜 약 2.7배
    assert deal_gain_for_hwansan(40000, 40000) == 0


def test_hwansan_goal_without_man_and_the_values_the_screen_attaches():
    """2026-12-09 운영 로그: '환산 5.5가려면 어떻게 해야해' — 5.5(=5.5만)를 못 읽어 target_hwansan이 막혔고 AI가 '측정값 없음'이라고 답했다."""
    import pytest
    from agent.conditions import hwansan_of
    assert hwansan_of("환산 5.5가려면 어떻게 해야해") == [("환산", 55000, True)]
    assert hwansan_of("환산 5.5만 가려면") == [("환산", 55000, True)]
    assert hwansan_of("헥사환산 40477인데 5.5가려면") == [("헥사환산", 40477, False), ("헥사환산", 55000, True)]
    assert hwansan_of("헥사환산 40477인데 60000까지") == [("헥사환산", 40477, False), ("헥사환산", 60000, True)]
    assert hwansan_of("헥사환산 40477 환산 6만 가려면") == [("헥사환산", 40477, False), ("환산", 60000, True)]
    for not_score in ("환산 5.5% 오르면", "환산 3배", "환산 1위 가려면", "헥사환산 40477인데 템 3개 사려면"):
        assert [x for x in hwansan_of(not_score) if x[2]] == [], not_score
    # 화면이 '내 환산 넣기' 값을 질문에 붙인다(web/src/AgentPanel.jsx withScreenItems) — 지금 값으로 읽고 목표는 질문에서
    q = "환산 5.5가려면 어떻게 해야해\n\n[조회한 캐릭터: 레테]\n[환산 사이트에서 본 지금 값: 헥사환산 40,477 · 환산 48,773]"
    c = read([{"role": "user", "content": q}])
    assert c.hwansan_now == {"헥사환산": 40477, "환산": 48773} and c.hwansan_target == ("환산", 55000)
    load = lambda name, date=None: snapshot(bundle("레테"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    tb.conditions = c
    args = {"name": "레테", "target_hwansan": 55000}
    assert fill_arguments("target_roadmap", args, c, [q]) is None
    r = tb.run("target_roadmap", args)
    assert r["hwansan"]["now"] == 48773 and r["hwansan"]["target_gain_pct"] == pytest.approx(36.08, abs=0.05)   # (55000/48773)^(1/0.39)
    # 지금 값을 모르면 계산하지 않고, 어디 값을 물어볼지 알려 준다(인게임 값이 아니라 환산 사이트 값)
    tb.conditions = read([{"role": "user", "content": "환산 5.5가려면 어떻게 해야해\n\n[조회한 캐릭터: 레테]"}])
    assert "환산 사이트의 지금 환산 값" in tb.run("target_roadmap", {"name": "레테", "target_hwansan": 55000})["error"]


def test_hwansan_shorthand_from_the_number_asking_persona():
    """2026-12-09 페르소나 점검(환산·전투력 숫자로 묻는 유저): 커뮤니티 말투 — '헥환', '7만컷', '5만5천', 가정 질문."""
    from agent.conditions import hwansan_of
    assert hwansan_of("헥환 6만 찍으려면") == [("헥사환산", 60000, True)]
    assert hwansan_of("환산 7만컷 맞추려면") == [("환산", 70000, True)]
    assert hwansan_of("헥사 환산 5만5천 가려면") == [("헥사환산", 55000, True)]
    assert hwansan_of("헥환 4만 5천인데 6만컷 맞추려면") == [("헥사환산", 45000, False), ("헥사환산", 60000, True)]
    assert hwansan_of("지금 환산 4.8인데 6 찍고싶어") == [("환산", 48000, False), ("환산", 60000, True)]
    for hypothetical in ("환산 6만이면 익스우 가능해?", "환산 7만컷이 뭐야", "헥환 8만 정도면 어디까지 가?"):
        assert hwansan_of(hypothetical) == [], hypothetical                             # 내 지금 값으로 읽지 않는다


def test_units_text_says_why_power_drops_when_the_plan_trades_attack_for_ignore_defense():
    """무기 잠재를 방무 줄로 가는 계획은 실딜이 오르고 전투력이 내려간다(방무는 전투력에 안 잡힌다).
    '전투력 +-19.84%'처럼 부호가 겹치면 안 되고, 왜 내려가는지와 낮은 방어율 보스면 다시 계산하라는 말이 같이 나와야 한다."""
    load = lambda name, date=None: snapshot(bundle("나이트로드"))   # noqa: E731
    tb = ToolBox(load, market=lambda: [])
    tb.conditions = read([{"role": "user", "content": "50억 있어"}])
    r = tb.run("budget_roadmap", {"name": "나이트로드", "budget": 50e8})
    m = r["metrics"]
    assert m["boss_gain_pct"] > 0 > m["power_gain_pct"]                                  # 이 캐릭터·예산이 바로 그 경우다
    assert "+-" not in r["all_units"] and f"전투력 {m['power_gain_pct']:.2f}%" in r["all_units"]
    assert "전투력은 내려간다" in r["all_units"] and "보스를 바꿔 다시 계산" in r["all_units"]


def test_bare_number_answers_the_pending_current_hwansan_question():
    """2026-12-11 운영 대화: 목표 환산만 말한 뒤 되물음에 '40528이고 방어율은 380이야'라고 답하면 지금 환산·방어율로 읽는다."""
    from agent.conditions import read
    u = lambda *t: [{"role": "user", "content": x} for x in t]  # noqa: E731
    c = read(u("[조회한 캐릭터: 예시제논] 환산 55,000까지 업그레이드 계획 알려줘", "40528이고 방어율은 380이야"))
    assert c.hwansan_target == ("환산", 55000) and c.hwansan_now == {"환산": 40528} and c.boss_defense == 380
    assert read(u("헥사환산 6만 찍고 싶어", "지금 48,773 정도야")).hwansan_now == {"헥사환산": 48773}
    # 목표를 묻지 않았거나, 이미 지금 값을 알거나, 금액·레벨·퍼센트면 읽지 않는다
    assert read(u("40528이고 방어율은 380이야")).hwansan_now == {}
    assert read(u("환산 40528인데 55000까지 가려면", "50000이야")).hwansan_now == {"환산": 40528}
    for t in ("5000억 있어", "3000만 메소", "1500개 있어", "2페로 해줘", "300억으로 해줘"):
        assert read(u("환산 55,000까지 계획 알려줘", t)).hwansan_now == {}, t
    assert read(u("방어율이 300인 보스")).boss_defense == 300
