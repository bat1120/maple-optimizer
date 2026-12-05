"""대화 조건(2026-12-05 사용자: 고려할 게 많다 — 단순 직렬로는 안 될 것 같다): 사용자가 말한 캐릭터·가진 메소·보스를
질문 사이에 유지하고, 도구 인자를 거기서 채운다. 모델이 사용자가 말하지 않은 방어율·예산을 넣으면 막는다. OpenAI 호출 없음(가짜 클라이언트)."""
import json
from types import SimpleNamespace as NS

from agent.conditions import boss_of, budget_of, read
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
