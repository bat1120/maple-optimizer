"""에이전트 도구: 엔진/서비스 함수를 감싼 얇은 래퍼. 입력 검증은 서버 스키마(pydantic)를 재사용한다."""
from collections.abc import Callable

from engine.stats.snapshot import CharacterSnapshot, Setting
from server import service
from server.schemas import CraftIn, CubeIn, ListingIn, StarforceIn

_LISTING = {
    "type": "object",
    "description": "경매장 매물. total은 툴팁의 총 옵션(키: STR DEX INT LUK HP ATK MATK ALL% BOSS IED DMG), potentials는 잠재·에디 문자열.",
    "properties": {
        "slot": {"type": "string", "description": "부위 (예: 반지4, 무기, 펜던트)"},
        "part": {"type": "string", "description": "아이템 종류 (예: 반지, 카르타)"},
        "name": {"type": "string"},
        "total": {"type": "object", "additionalProperties": {"type": "number"}},
        "potentials": {"type": "array", "items": {"type": "string"}},
        "price": {"type": ["integer", "null"], "description": "메소 정수(45억 3000만 → 4530000000). 화면 매물의 price가 null이면 null 그대로"},
        "list_prices": {"type": "array", "items": {"type": "integer"},
                        "description": "화면 매물에 있으면 그대로 넘긴다 — price가 null일 때 후보 가격마다 계산한다"},
        "unverified_lines": {"type": "array", "items": {"type": "string"},
                             "description": "화면 매물에 있으면 그대로 넘긴다 — 공식 옵션표에 없는 줄이라 평가를 보류한다"},
        "special_ring_level": {"type": "integer", "description": "화면 매물에 있으면 그대로 넘긴다(특수 반지 레벨)"},
        "special_ring_note": {"type": "string", "description": "화면 매물에 있으면 그대로 넘긴다"},
        "resale": {"type": "integer", "description": "지금 그 부위 템 판매 예상가(메소), 없으면 0"},
    },
    "required": ["slot", "part", "name"],
}
_SETTING = {
    "type": "object",
    "description": "사용자가 특정 프리셋 조합을 요청했을 때만 넣는다. 생략하면 보스 실딜 최적 세팅으로 계산한다.",
    "properties": {k: {"type": "integer"} for k in ("equipment", "hyper", "ability", "union", "link")},
    "required": ["equipment", "hyper", "ability"],
}
_CONDITIONS = {
    "type": "object",
    "properties": {"discount30": {"type": "boolean"}, "destroy_down30": {"type": "boolean"},
                   "guarantee_5_10_15": {"type": "boolean"}, "protect": {"type": "boolean"},
                   "restore": {"type": "string", "enum": ["full", "basic"]}},
}

_NAME = {"type": "string", "description": "캐릭터 닉네임 — 조회한 캐릭터, 또는 사용자가 말한 이름"}
_COOLDOWN = {"type": "number", "description": "쿨감 1초 = 주스탯 몇 %로 볼지. 사용자가 숫자를 정해 말했을 때만 넣는다(결과의 note가 지금 쿨감을 어떻게 반영했는지 알려 준다)"}
_BOSS_DEF = {"type": "number", "description": "보스 방어율(%). 사용자가 보스나 방어율을 말했을 때만(예: 380), 생략하면 300"}
_FEE = {"type": "number", "description": "경매장 판매 수수료(판매 대금에서 빠짐). 사용자가 MVP 실버 이상이나 PC방이라고 하면 0.03, 그 밖에는 생략(0.05)"}

TOOL_DEFS = [
    {"name": "lookup_character", "description": "캐릭터가 지금 무엇을 끼고 있는지 물을 때. 닉네임으로 캐릭터 요약(직업·레벨·적용 세팅·스탯공격력)과 보스 세팅 장비(equipment: 부위·이름·스타포스·잠재·에디)를 조회한다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME}, "required": ["name"]}},
    {"name": "rank_settings", "description": "세팅(프리셋 조합) 자체를 물을 때만. 장비·하이퍼·어빌·유니온·링크 프리셋 조합을 보스 실딜 지수로 정렬한다(상위 10개). relative_to_active는 현재 세팅 대비 배율.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "boss_defense": {"type": "number"}},
                      "required": ["name"]}},
    {"name": "recommend_searches", "description": "'뭘 사야 해', '경매장에서 뭘 검색해' 질문에. 게임 경매장에서 무엇을 검색할지 추천한다: 부위마다 카드 하나 — 잠재·에디를 각각 지금보다 한 단계 위로 바꾼 조건을 한 번에 검색하도록 묶고(parts), 둘을 함께 바꾸면 보스 실딜이 몇 % 오르는지(delta_pct, 종류별은 parts[].delta_pct) 큰 순서로 돌려준다. 쿨감 줄은 유지(kept). 제네시스 무기처럼 경매장에서 못 사는 템은 빠진다. 각 카드는 그 부위의 다음 한 단계이고, search가 게임 경매장에 그대로 넣는 검색 조건(부위·잠재·에디·최소 스타포스)이다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "boss_defense": {"type": "number"},
                                                         "top": {"type": "integer"},
                                                         "cooldown_main_pct": _COOLDOWN},
                      "required": ["name"]}},
    {"name": "upgrade_roadmap", "description": "'전체 부위 어떻게 바꿔', '가성비'·'가격 대비' 질문에(가성비는 value_ranking). 전체 부위 로드맵: 부위마다 잠재·에디를 에픽→유니크→레전드리, 2줄→3줄 단계로 바꿨을 때 보스 실딜 상승(delta_pct)과 한 번에 나올 확률(probability). 부위의 잠재·에디 목록에는 next 단계(실딜이 처음 0.1% 이상 오르는 단계, 목록의 첫 항목)와 그다음 단계만 있다(next가 null이면 올릴 단계 없음). route '큐브'는 경매장에서 못 사는 템(제네시스 무기 등). value_ranking은 가격 대비 순위 상위 15개(메소 재설정 평균 비용 cube_cost·cube_cost_text, 억당 실딜 per_100m). 단계의 market은 화면에서 읽어 쌓인 관측 시세(count·median·min·per_100m).",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "boss_defense": {"type": "number"},
                                                         "cooldown_main_pct": _COOLDOWN}, "required": ["name"]}},
    {"name": "upgrade_paths", "description": "'뭐부터 올려', 구매·직작·큐브·스타포스 중 무엇을 할지 추천할 때 먼저 쓴다. 업그레이드 경로 비교: 구매(관측 매물)·직작(매물+큐브)·지금 템 큐브·스타포스(from_star→to_star, 파괴 시 스페어 비용 제외, expected_destroys=평균 파괴 횟수)를 억당 실딜(per_100m)로 정렬한다. 세트 효과 변화(set_change)가 실딜에 들어가 있다. best_by_slot은 부위별 최선 경로. sold=true는 체결 시세, false는 호가. cost_text를 그대로 인용.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "boss_defense": {"type": "number"},
                                                         "cooldown_main_pct": _COOLDOWN}, "required": ["name"]}},
    {"name": "target_roadmap", "description": "목표 실딜 로드맵(목표 전투력도 — '전투력 1억 5000이 목표'면 target_power): 지금 보스 실딜을 100으로 놓고 target_gain_pct(예: 30 → 130)까지 억당 효율 순으로 쌓은 업그레이드 단계(스타포스는 한 성씩, 큐브·HEXA·심볼, 경매장 구매 — path '구매'는 최근 30일 판매 완료 시세로 그 템을 산다고 본 것). 단계마다 ratio_after(지금=100 기준 누적 실딜)·total_cost_text. 긴 계획은 앞 단계(steps)와 템마다 묶음(by_item). all_units는 계획을 끝낸 상태를 보스 실딜 %·전투력 %(약 몇)·환산 주스탯 세 단위로 적은 문장(사용자가 지금 환산·헥사환산을 말했으면 그 값이 어디까지 오르는지도) — 사용자가 전투력·실딜·환산 중 무엇으로 물어도 이 문장의 숫자로 함께 답한다. "
                    "HEXA 스킬 코어는 조각 값(기본 700만)으로 코어마다 몇 레벨까지 올릴지 고른다 — erda(가진 솔 에르다)를 넣으면 그 개수 안에서, 안 넣으면 한도 없이 고르고 erda_used(드는 솔 에르다)를 '이만큼 있을 때'라고 말한다. 목표 전투력(target_power)이면 코어는 전투력을 올리지 않아 빠진다(hexa_core_note). "
                    "result 문장을 그대로 따른다 — 단계 수(한 성·한 레벨씩 센 것)보다 템 수로 말하고, 다 했을 때 부위마다 할 일(end_state — 큐브의 '→ 등급 줄'은 띄울 목표이지 지금 상태가 아니다)은 화면 계획 카드에 표로 보이니 card_shown대로 답을 짧게 쓰고, '목표 못 감'이면 total_cost_text를 목표까지의 비용이라고 말하지 않는다. 다른 계산기의 배율이 아니라 우리 엔진 값 — 숫자는 결과에서만 인용.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "target_gain_pct": {"type": "number", "description": "지금 대비 올릴 보스 실딜(%)"},
                                                       "fragment_price": {"type": "number", "description": "솔 에르다 조각 1개 메소(사용자가 말했을 때만, 기본 700만)"},
                                                       "erda": {"type": "integer", "description": "가진 솔 에르다 개수 — 사용자가 말했을 때만"},
                                                       "trace_price": {"type": "number", "description": "주문의 흔적 1개 메소(빼면 기본 2700 — 사용자가 말한 값만)"},
                                                       "boss_defense": _BOSS_DEF,
                                                       "target_power": {"type": "integer", "description": "사용자가 말한 목표 전투력(1억 5000만 → 150000000). "
                                                                        "넣으면 target_gain_pct 대신 지금 전투력과의 비율로 목표를 정하고, 결과 power의 가정(assumption)을 답에 그대로 적는다"},
                                                       "target_hwansan": {"type": "integer", "description": "사용자가 말한 목표 환산·헥사환산(헥사환산 8만 → 80000). "
                                                                          "지금 값은 대화 조건에서 읽어 실딜 목표로 바꾼다(점수는 실딜에 비례하지 않는다 — 실딜 2배 ≈ 점수 ×1.3) — 결과 hwansan의 가정을 답에 적는다"}},
                      "required": ["name"]}},
    {"name": "consult_best", "description": "가진 메소 전체로 '어떤 세팅까지 가능한지'(템 갈아타기·스타포스 목표 성·HEXA 코어/스탯을 한꺼번에) 물을 때, 그리고 가진 솔 에르다·HEXA 코어 질문에. "
                    "화면 '목표 세팅 컨설팅'과 같은 계산: 성마다 강화 평균을 빼고 남는 메소로 칸마다 잠재·에디 목표와 HEXA를 골라 실딜이 가장 큰 성(mix.starforce)을 준다. "
                    "mix.picks는 고른 것(kind 잠재/에디/추옵/헥사·헥사스탯·헥사종류, label, target 줄, cost_text, gain_pct, 헥사는 erda=드는 솔 에르다·fragments=조각). "
                    "stars는 성마다 결과(short_text가 있으면 그 성은 메소가 모자람). stay는 템을 바꾸지 않을 때. "
                    "erda(가진 솔 에르다)를 넣으면 HEXA 코어를 그 개수 안에서만 고르고, 안 넣으면 한도 없이 고른다 — 그때는 'HEXA 몫은 솔 에르다 N개(picks의 erda 합)가 있을 때'라고 말한다. "
                    "hexa_unopened는 아직 열지 않아 못 잰 코어. 살 템은 경매장 시세가 아니라 지금 템 수준을 맞추는 큐브 평균이다. 금액은 *_text를 인용한다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME,
                                                       "budget": {"type": "integer", "description": "가진 메소 정수(500억 → 50000000000). 사용자가 말한 금액"},
                                                       "boss_defense": _BOSS_DEF,
                                                       "erda": {"type": "integer", "description": "가진 솔 에르다 개수 — 사용자가 말했을 때만"},
                                                       "fragment_price": {"type": "number", "description": "솔 에르다 조각 1개 메소(사용자가 말했을 때만, 기본 700만)"}},
                      "required": ["name"]}},
    {"name": "budget_roadmap", "description": "사용자가 쓸 수 있는 메소(예산)를 말했을 때: '50억 있는데 어디까지 올려', '예산 100억으로 뭐 할까'. 억당 효율 순으로 업그레이드 단계(추옵 재설정, 스타포스는 한 성씩, 큐브·심볼·HEXA)를 예산이 찰 때까지 쌓아 돌려준다. 경매장 구매(path '구매' — 최근 30일 판매 완료 시세 매물을 그 값에 산다고 본 것, listing=성·잠재·에디)도 효율이 되면 들어간다. steps[].total_cost_text는 그 단계까지 누적 비용, gain_pct_after는 그 단계까지 누적 실딜 상승률. 계획이 길면(steps_total) steps는 앞 12단계뿐이고 by_item이 전체를 템마다 묶는다: 스타포스는 from_star→to_star(steps개 단계로 나눠 한 성씩 — 지금 성은 from_star), from_star는 넥슨 API에서 읽은 지금 성 그대로라 다시 확인하라고 덧붙이지 않는다. cost_text는 그 템에 드는 합계, end_step·end_total_cost_text·end_gain_pct는 그 템이 끝나는 단계와 그때까지의 누적 비용·누적 실딜(steps가 없으면 한 단계). 여러 템이 번갈아 오르므로 템 순서로 누적을 말하지 않는다. spent_text·gain_pct가 합계, next_step은 예산이 모자라 건너뛴 단계 중 효율이 가장 높은 것(이름은 label 그대로). 사용자가 붙여 넣은 매물은 evaluate_listings. all_units는 계획을 끝낸 상태를 보스 실딜 %·전투력 %(약 몇)·환산 주스탯 세 단위로 적은 문장(사용자가 지금 환산·헥사환산을 말했으면 그 값이 어디까지 오르는지도) — 사용자가 전투력·실딜·환산 중 무엇으로 물어도 이 문장의 숫자로 함께 답한다. "
                    "scrolls는 남은 업그레이드 칸의 주문서 작(부위마다 기대 실딜이 가장 큰 주문서: pct·stat·left칸·traces=주문의 흔적 개수·delta_pct, "
                    "best_if_all은 다 성공했을 때 더 큰 주문서) — 주흔 시세가 없어 메소·억당 효율이 없다. chaos는 놀긍 리턴작(놀긍 100% 3억 + 리턴 4억을 목표 공/마가 나올 때까지): "
                    "mode '남은 칸'이거나 '아크 이노센트 후 다시'(removed=지워지는 지금 주문서 몫, traces=아크 이노센트 주흔), target=목표 공/마 이상, attempts=평균 시도, "
                    "six=6/6(주스탯 main 6·공/마 6이 한 장에 같이) 대안. 리턴작은 효율이 되면 steps에 path '리턴작'으로 들어간다(mode·slots·attempts·traces) — "
                    "그 칸의 scrolls·chaos 줄에는 plan_step(계획의 몇 번째 단계)이 붙고, 주문서 작과 리턴작은 같은 칸이라 둘 중 하나다. "
                    "plan_step이 없는 chaos 줄은 계획에 못 든 것 — per_100m를 steps와 견줘 말한다. "
                    "주문서 작·놀긍·리턴작 질문에도 이 도구를 쓴다 — 예산을 말하지 않았으면 budget을 빼고 부른다(효율 순서 앞 단계만). "
                    "HEXA 코어 단계(from_level→to_level, erda=솔 에르다·fragments=조각)는 조각 1개 기본 700만으로 쳤다 — erda를 안 넣으면 erda_used개가 있다고 본 것이라 그렇게 말한다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME,
                                                       "budget": {"type": "integer", "description": "메소 정수(50억 → 5000000000). 사용자가 말한 금액 — 말하지 않았으면 뺀다"},
                                                       "fragment_price": {"type": "number", "description": "솔 에르다 조각 1개 메소(사용자가 말했을 때만, 기본 700만, 0이면 HEXA 제외)"},
                                                       "erda": {"type": "integer", "description": "가진 솔 에르다 개수 — 사용자가 말했을 때만"},
                                                       "boss_defense": _BOSS_DEF},
                      "required": ["name"]}},
    {"name": "refresh_market", "description": "웹 경매장을 검색해 관측 시세를 갱신한다(로컬 연결 시만). 로드맵 다음 단계 조건으로 판매 중·판매 완료(체결가)를 찾는다. 일일 검색 한도(100회)를 쓰므로 시세가 필요할 때만, max_searches는 작게(기본 10), 질문 하나에 두 번까지. 갱신 뒤 upgrade_paths를 다시 부른다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME,
                                                         "slots": {"type": "array", "items": {"type": "string"}},
                                                         "max_searches": {"type": "integer"}}, "required": ["name"]}},
    {"name": "evaluate_listings", "description": "사용자가 붙여 넣은 매물이나 '[경매장 화면에서 읽은 매물]'을 살지 판단할 때. 툴팁은 total(총 옵션)과 potentials(잠재·에디 줄)로 나눠 넣는다. 매물들을 같은 부위 템과 교체했을 때 실딜 상승률(%)·억당 효율·환산 주스탯으로 평가해 효율순 정렬한다. held는 평가를 보류한 매물과 이유(reason)다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "boss_defense": {"type": "number"},
                                                         "setting": _SETTING, "listings": {"type": "array", "items": _LISTING},
                                                         "fee_rate": _FEE},
                      "required": ["name", "listings"]}},
    {"name": "starforce_cost", "description": "스타포스 강화 비용: 정확한 기대값(exact_mean, 메소)과 분포(중앙값·p75·p90). destroy_cost는 파괴 시 비용(스페어+복구). 금액은 exact_mean_text·distribution_text를 그대로 인용.",
     "input_schema": {"type": "object", "properties": {"level": {"type": "integer"}, "start": {"type": "integer"},
                                                         "target": {"type": "integer"}, "destroy_cost": {"type": "number"},
                                                         "conditions": _CONDITIONS},
                      "required": ["level", "start", "target", "destroy_cost"]}},
    {"name": "cube_probability", "description": "레전드리·무기·200제 잠재 재설정에서 목표 옵션이 뜰 1회 확률(probability, 0~1)과 필요 횟수·메소 분포(금액은 meso_text를 그대로 인용). kind=lines면 그 옵션 줄 수 이상, kind=sum이면 % 합 이상.",
     "input_schema": {"type": "object", "properties": {"option": {"type": "string", "enum": ["BOSS", "IED", "MATK", "ATK", "INT", "STR", "DEX", "LUK", "DMG", "CR"]},
                                                         "kind": {"type": "string", "enum": ["lines", "sum"]}, "value": {"type": "number"}},
                      "required": ["option", "kind", "value"]}},
    {"name": "craft_compare", "description": "매물 가격을 직작 비용 분포(베이스 템+스타포스+잠재 재설정, 추옵 미포함)와 비교한다. 금액은 craft_mean_text·distribution_text를 그대로 인용.",
     "input_schema": {"type": "object", "properties": {"price": {"type": "number"}, "base_price": {"type": "number"}, "level": {"type": "integer"},
                                                         "start_star": {"type": "integer"}, "target_star": {"type": "integer"},
                                                         "destroy_cost": {"type": "number"}, "cube_p": {"type": "number"}, "cube_cost": {"type": "number"}},
                      "required": ["price", "base_price", "level"]}},
    {"name": "optimize_budget", "description": "예산 안에서 실딜을 가장 많이 올리는 후보 조합(부위당 1개)과 순서를 고른다.",
     "input_schema": {"type": "object", "properties": {"name": _NAME, "budget": {"type": "number"},
                                                         "boss_defense": {"type": "number"}, "setting": _SETTING,
                                                         "candidates": {"type": "array", "items": _LISTING}, "fee_rate": _FEE},
                      "required": ["name", "budget", "candidates"]}},
]
TOOL_DEFS.append(
    {"name": "boss_cut",
     "description": "'환산 6만이면 익스우 가능해?', '노말 칼로스 솔플 컷', '하세 잡으려면 환산 몇'처럼 보스를 솔플할 수 있는지·컷이 얼마인지 물을 때. "
                    "인자 없이 부른다(보스와 환산은 대화 조건에서 읽는다). 환산주스탯 사이트에서 잰 보스별 헥사환산 컷, 사용자가 말한 환산과의 차이, "
                    "모자라면 실딜로 몇 % 더 필요한지를 준다. cut_text·verdict·need_text와 note를 그대로 인용한다.",
     "input_schema": {"type": "object", "properties": {}}})
TOOL_DEFS.append(
    {"name": "request_auction_screen",
     "description": "'경매장에서 ○○ 찾아줘/보여줘'처럼 실제 매물을 봐야 하거나, 관측 시세가 없어 가격을 말할 수 없을 때. 사용자에게 게임 경매장 검색 화면을 채팅 안에서 공유해 달라고 요청한다. 검색 조건(부위·잠재·에디·최소 스타포스)을 "
                    "넣으면 화면에 [화면 연결] 카드가 뜨고, 사용자가 매물을 읽어 보내면 '[경매장 화면에서 읽은 매물]'이 붙은 다음 질문으로 온다. "
                    "조건은 recommend_searches 카드나 사용자가 말한 조건을 글자 그대로 옮긴다.",
     "input_schema": {"type": "object", "properties": {
         "category": {"type": "string", "description": "부위(예: 보조무기, 반지)"},
         "potentials": {"type": "array", "items": {"type": "string"}, "description": "잠재 줄(없으면 빈 목록)"},
         "additional": {"type": "array", "items": {"type": "string"}, "description": "에디 줄(없으면 빈 목록)"},
         "min_starforce": {"type": "integer"},
         "note": {"type": "string", "description": "사용자에게 보일 한 줄 안내"}},
         "required": ["category"]}})


def openai_tools(exclude: tuple = ()) -> list[dict]:
    """Responses API 함수 도구 형식(평평한 구조). 선택 필드가 있어 strict 정규화를 끈다."""
    # 최상위 인자는 정의된 것만 받는다(소형 모델이 없는 인자를 지어내는 것을 줄인다). strict는 선택 필드 때문에 끈다.
    return [{"type": "function", "name": t["name"], "description": t["description"],
             "parameters": {**t["input_schema"], "additionalProperties": False}, "strict": False} for t in TOOL_DEFS if t["name"] not in exclude]


MAX_REFRESH_PER_QUESTION = 2
VALUE_RANKING_TOP = 15  # 가격 대비 순위는 위에서 이만큼만 모델에게 준다(전체는 화면의 로드맵 탭에 있다)
MIN_LISTING_PRICE = 10_000  # 이보다 작은 가격은 '45억'을 45로 넣은 단위 실수다
FEE_RATES = (0.03, 0.05)
_DOING = {"추옵": "추가옵션 재설정", "스타포스": "스타포스 강화", "큐브": "잠재·에디 재설정", "심볼": "심볼 강화", "리턴작": "놀긍 리턴작",
          "구매": "경매장 구매"}
FIRST_STEPS = 12  # budget_roadmap: 이보다 긴 계획은 앞 단계만 순서대로, 나머지는 by_item(템마다 묶음)
SIDE_TOP = 5  # budget_roadmap의 주문서 작·놀긍 리턴작은 위에서 이만큼만(전체는 화면의 업그레이드 계획에 있다)
_SCROLL_FIELDS = ("slot", "name", "pct", "stat", "left", "traces", "probability_all", "delta_pct", "delta_all", "best_if_all", "plan_step")
_CHAOS_FIELDS = ("slot", "name", "mode", "slots", "removed", "traces", "target", "attempts", "delta_pct", "cost_text", "per_100m", "plan_step")
_EQUIPMENT_FIELDS = ("slot", "name", "starforce", "potential_grade", "additional_grade", "potentials", "additional")


def compact(value):
    """모델에 보내는 도구 결과의 숫자를 줄인다: 1000 이상(메소)은 정수로, 그 밖의 소수는 유효숫자 6자리로.
    0.007026608358000001 같은 긴 소수가 결과 글자 수의 큰 몫이었다(답변 숫자 검사의 허용 오차 0.1%보다 훨씬 작게 줄인다)."""
    if isinstance(value, float) and value == value and abs(value) != float("inf"):
        return round(value) if abs(value) >= 1000 else float(f"{value:.6g}")
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [compact(v) for v in value]
    return value


def eff_text(v: float) -> str:
    """억당 효율(%) 표시: 0.1 이상은 소수 둘째, 그보다 작으면 유효숫자 두 자리(0.000171845 → '+0.00017%').
    2026-12-05 실호출 평가: 모델이 0.000171845를 그대로 옮겼다 — 시스템 규칙(소수 둘째)으로는 0.00%가 돼 정보가 사라진다."""
    import math
    if not v:
        return "0%"
    d = 2 if abs(v) >= 0.1 else -math.floor(math.log10(abs(v))) + 1
    return f"{v:+.{d}f}%"


def with_eff_text(value):
    """결과 안의 모든 per_100m(숫자) 옆에 per_100m_text를 붙인다 — 모델은 그 글자를 그대로 쓴다."""
    if isinstance(value, dict):
        out = {k: with_eff_text(v) for k, v in value.items()}
        if isinstance(value.get("per_100m"), (int, float)) and not isinstance(value.get("per_100m"), bool):
            out["per_100m_text"] = eff_text(value["per_100m"])
        return out
    if isinstance(value, list):
        return [with_eff_text(v) for v in value]
    return value


DEAL_KEYS = ("delta_pct", "gain_pct", "gain_pct_after", "end_gain_pct", "boss_gain_pct", "with_current_delta_pct")


# 환산 사이트(maplescouter) 점수 ↔ 보스 실딜: 점수 ∝ 실딜^HWANSAN_EXP. 2026-12-09 그 사이트 직접입력으로 잰 값 —
# 공격력만 300~25,000으로 바꿔(실딜 ∝ 공격력) 보스380 헥사환산을 읽으니 3만~10만 구간 기울기가 제논 0.381·아델 0.401
# (실딜 2배 → 점수 ×1.3). 예전엔 비례(1.0)로 봐서 헥사환산 6만 계획(실딜 +48%)을 60,060이라 했는데 사이트에 그 끝 상태를 넣으면 47,145였다.
# 직업마다 조금 다르다(측정 2개 직업) — 가운데 0.39. tests/test_agent_conditions.py가 측정값을 고정한다. web/src/hwansan.js와 같은 값.
HWANSAN_EXP = 0.39
HWANSAN_NOTE = "환산 사이트 점수는 실딜에 비례하지 않는다 — 그 사이트 직접입력으로 잰 관계(점수 ∝ 실딜^0.39, 실딜 2배 ≈ 점수 ×1.3)로 바꿨고 직업마다 몇 % 다를 수 있다"


def hwansan_after(now: float, gain_pct: float) -> float:
    """실딜이 gain_pct% 오르면 환산 사이트 점수는 얼마가 되나."""
    return now * (1 + gain_pct / 100) ** HWANSAN_EXP


def deal_gain_for_hwansan(now: float, target: float) -> float:
    """환산 사이트 점수를 now → target으로 올리려면 실딜이 몇 % 올라야 하나."""
    return ((target / now) ** (1 / HWANSAN_EXP) - 1) * 100


def with_hwansan_text(value, hw: dict):
    """실딜 상승(%) 칸마다 옆에 '<칸>_hwansan'(사용자가 말한 환산·헥사환산이 오르는 양)을 붙인다 — 2026-12-09 운영: 환율만 주니
    모델이 곱한 값을 '측정값이 없다'고 했다(답의 숫자는 도구 결과에 있어야 한다). 변환은 hwansan_after."""
    if isinstance(value, dict):
        out = {k: with_hwansan_text(v, hw) for k, v in value.items()}
        for k in DEAL_KEYS:
            v = value.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                out[f"{k}_hwansan"] = " · ".join(f"{kind} {'+' if v >= 0 else ''}{round(hwansan_after(now, v) - now):,}" for kind, now in hw.items())
        return out
    if isinstance(value, list):
        return [with_hwansan_text(v, hw) for v in value]
    return value


def _by_item(steps: list[dict], raw_cost: bool = False) -> list[dict]:
    """계획 단계를 템(경로·부위·이름·종류)마다 묶는다: 몇 성→몇 성(심볼은 레벨), 단계 수, 합친 비용, 그 템이 끝나는 단계 번호와
    그때까지의 누적 비용·누적 실딜. 처음 나온 순서대로."""
    groups: dict = {}
    bought: dict = {}   # 부위 → 지금까지 그 부위를 산 횟수 — 산 전 강화와 산 뒤 강화(매물 이름이 같아도)를 한 줄로 묶지 않는다(2026-12-09 검토)
    for i, s in enumerate(steps, 1):
        key = (s["path"], s.get("slot"), s.get("name"), s.get("kind"), bought.get(s.get("slot"), 0))
        if s["path"] == "구매":
            bought[s.get("slot")] = bought.get(s.get("slot"), 0) + 1
        g = groups.get(key)
        if g is None:
            g = groups[key] = {k: s[k] for k in ("path", "slot", "name", "kind", "grade", "lines_good", "target", "labels",
                                                  "mode", "slots", "attempts", "traces", "from_star", "from_level", "from_blank", "target_main",
                                                  "pct", "stat", "trace_price", "white", "whites", "chaos_pct", "assumed", "stat_any", "replaces",
                                                  "owned_used", "listing", "sold", "seen_at", "source", "price", "replaced_by", "replaced_by_buy", "craft", "fills_empty")
                               if s.get(k) is not None}
            g.update(first_step=i, steps=0, _cost=0.0)
        g["steps"] += 1
        g["_cost"] += s.get("cost") or 0.0
        for k in ("erda", "fragments"):                    # HEXA 코어: 그 코어에 드는 솔 에르다·조각 합
            if s.get("path") == "HEXA 코어" and s.get(k):
                g[k] = g.get(k, 0) + s[k]
        for k in ("to_star", "to_level"):
            if s.get(k) is not None:
                g[k] = s[k]
        g.update(end_step=i, end_total_cost_text=s.get("total_cost_text"))
        g.update({"end_gain_pct": s["gain_pct_after"]} if s.get("gain_pct_after") is not None else {"end_ratio_after": s.get("ratio_after")})
    out = []
    for g in groups.values():
        cost = g.pop("_cost")
        if g["steps"] == 1:                                 # 한 단계짜리는 시작 = 끝(글자 수를 줄인다)
            del g["first_step"], g["steps"]
        out.append(g | ({"cost_text": service.meso_text(cost)} if cost else {}) | ({"cost": cost} if raw_cost else {}))
    return out


def _meso_texts(amounts: dict) -> dict:
    return {k: service.meso_text(v) for k, v in amounts.items()}


POWER_ASSUMPTION = ("전투력 공식(넥슨 비공개라 실측으로 맞춘 식): 최대 스탯공격력 ÷ (1+데미지) × (1+데미지+보공) × (1.35+크뎀) — "
                    "같은 날 넥슨 전투력과 이 값의 비가 직업마다 거의 일정했다(제논 3명 변동계수 2.5%). 단계 효과는 이 값의 증가율로 쟀고, "
                    "방무·크확·포스·지역 데미지는 전투력에 안 들어가 0으로 잡았다. 전투력에는 HEXA 스킬 코어(마스터리·강화) 레벨이 안 잡혀 그 단계는 인게임 전투력을 거의 올리지 않는다")
_PRESET_KO = (("equipment", "장비"), ("hyper", "하이퍼"), ("ability", "어빌"))
# 2026-12-06 사용자: '목표 전투력에 어떻게 도달하는지 알려 주질 않으니 답답하다' — 화면 기본 120단계에서 끊기면 목표까지의 길이 안 보인다.
# 400단계(한 성·한 레벨씩)면 실측 캐릭터의 +116% 목표가 161단계에 닿는다(4초). 이만큼 쌓고 멈췄으면 할 일이 더 남아 있을 수 있다
TARGET_MAX_STEPS = 400
# 2026-12-07 사용자: 'AI 답변도 가독성 좋게 — JSON 형식으로 뿌려 주던가'. 부위별 할 일 표는 화면 카드(plan_card)가 그린다
CARD_SHOWN = ("부위별 할 일 표(end_state)·합계·가정은 사용자 화면에 '계획 카드'로 이미 보인다 — 답에 표나 부위 목록을 다시 쓰지 않는다. "
              "답은 ① 결론 한 문장(도달 여부·누적 비용) ② 먼저 할 일 2~3개 — end_state 앞에서부터 템 단위로(예: '신발 0→19성·추옵·잠재 — 115억'), "
              "한 성씩 센 steps(0→1성)를 옮기지 않는다 ③ 꼭 알아야 할 주의 1~2개만, "
              "짧은 목록으로. 카드의 표를 보라고 한 번 말해도 된다")
DEFAULT_TRACE_PRICE = service.PLAN_TRACE_PRICE    # 주문의 흔적 1개 메소(업그레이드 화면 계획과 같은 기본값), 대화에서 바꿀 수 있다


def _end_state(steps: list[dict], joined: bool = True) -> list[dict]:
    """계획을 다 했을 때 부위마다 할 일 한 줄(2026-12-06 사용자: 마지막 단계에 어떤 템들이 있어야 되는지 보여 달라).
    스타포스는 처음→마지막 성, 큐브는 목표 잠재 줄, 심볼은 마지막 레벨 — 바뀌지 않는 부위는 없다(지금 그대로)."""
    rows: dict = {}
    for g in _by_item(_final_scrolls(steps), raw_cost=True):
        row = rows.setdefault((g.get("slot"), g.get("name")), {"slot": g.get("slot"), "name": g.get("name"), "do": [], "_cost": [], "_raw": 0.0})
        row["_raw"] += g.get("cost") or 0.0
        if g["path"] == "HEXA 스탯 종류" and g.get("labels"):
            # 2026-12-07 운영 확인: 'HEXA 스탯 종류'만 보여 무엇을 바꾸는지 몰랐다 — 코어마다 지금 → 바꿀 종류를 한 줄씩(비용은 첫 줄에 합계)
            row["do"].extend(g["labels"])
            row["_cost"].extend([g.get("cost_text")] + [None] * (len(g["labels"]) - 1))
            continue
        if g["path"] == "스타포스":
            row["do"].append(f"{g.get('from_star')}→{g.get('to_star')}성")
        elif g["path"] == "큐브":
            blank = ("(빈 템, 에픽 주문서부터)" if (g.get("kind") or "잠재") == "잠재" else "(빈 템, 레어부터)") if g.get("from_blank") else ""
            # 2026-12-06 사용자: '에디 12/9 아닌데?' — 지금 상태로 읽혔다. 목표 등급·줄이라는 걸 화살표로 보인다
            # 가진 큐브(2026-12-07): 그 부위에 쓰는 평균 개수를 붙인다 — 비용은 나머지(메소 재설정)
            own = " · ".join(f"{n} {u:,.0f}개" for n, u in (g.get("owned_used") or {}).items() if u >= 0.5)
            row["do"].append(f"{g.get('kind') or '잠재'}{blank} → {g.get('grade') or ''} ".replace("  ", " ") + " / ".join(g.get("target") or [])
                             + (f" (가진 큐브 {own})" if own else ""))
        elif g["path"] == "추옵":
            row["do"].append(f"추옵 재설정(주스탯 환산 {g['target_main']:.0f} 이상)" if g.get("target_main") else "추옵 재설정")
        elif g["path"] == "주흔작":
            white = f"순백 평균 {g['whites']:.1f}장·" if g.get("white") else ""
            stat = f"{g['stat_any']} 중 하나" if g.get("stat_any") else (g.get("stat") or "공/마")
            row["do"].append(f"주흔 {g.get('pct')}% {stat}작 {g.get('slots')}칸({white}주흔 {g.get('traces'):,}개)")
        elif g["path"] == "리턴작" and g.get("target") is None:
            white = f"(순백 평균 {g.get('whites', 0):.1f}장)" if g.get("chaos_pct") == 60 else ""
            row["do"].append(f"놀긍 {g.get('chaos_pct') or 100}% 떡작 {g.get('slots')}칸{white}" + (" — 아크 이노센트 후" if g.get("mode", "").startswith("아크") else ""))
        elif g["path"] == "리턴작":
            row["do"].append(f"놀긍 리턴작 공/마 {g.get('target')} 이상 {g.get('slots')}칸" + (" — 아크 이노센트 후" if g.get("mode", "").startswith("아크") else ""))
        elif g["path"] == "심볼":
            row["do"].append(f"{g.get('to_level')}레벨")
        elif g["path"] == "구매":
            row["do"].append(buy_text(g))
        elif g["path"] == "HEXA 코어":
            row["do"].append(f"HEXA 코어 {g.get('from_level')}→{g.get('to_level')}레벨(솔 에르다 {g.get('erda', 0):,}개·조각 {g.get('fragments', 0):,}개)")
        else:
            row["do"].append(g["path"])
        row["_cost"].append(g.get("cost_text"))
    if joined:
        return [{"slot": x["slot"], "name": x["name"], "do": " + ".join(x["do"]), "cost_text": " + ".join(c for c in x["_cost"] if c)}
                for x in rows.values()]
    # 화면 카드: 할 일마다 자기 비용을 옆에, 부위 합계는 따로(2026-12-07 화면 확인: 'A + B + C + D' 비용은 어느 일의 값인지 안 보였다)
    return [{"slot": x["slot"], "name": x["name"], "do": [{"text": d, "cost_text": c} for d, c in zip(x["do"], x["_cost"])],
             "cost_text": service.meso_text(x["_raw"]) if x["_raw"] else None} for x in rows.values()]


def plan_card(kind: str, r: dict, steps: list[dict], power: dict | None = None) -> dict:
    """화면에 바로 그리는 계획 카드(2026-12-07 사용자: 'AI 답변도 가독성 좋게 — JSON 형식으로 뿌려 주던가'). 부위별 할 일 표·합계·가정을
    모델이 옮겨 적지 않고 도구 결과에서 그대로 보낸다 — 모델은 요약만 쓴다(옮기다 줄을 빼먹거나 숫자를 바꾸는 일이 없다)."""
    final = _final_scrolls(steps)
    kpis = []
    if kind == "target":
        if power:
            kpis += [{"label": "지금 전투력(보스 세팅)", "value": power.get("current_power_text")},
                     {"label": "목표 전투력", "value": power.get("target_power_text")}]
            if power.get("estimated_power_after_text"):
                kpis.append({"label": "계획 뒤 전투력", "value": power["estimated_power_after_text"].split("(")[0]})
        gain = r.get("final_ratio", 100.0) - 100.0
        kpis += [{"label": "누적 비용", "value": r.get("total_cost_text")},
                 {"label": ("전투력" if power else "보스 실딜") + " 상승", "value": f"+{gain:.2f}%"}]
        title = (f"목표 전투력 {power.get('target_power_text')}" if power else
                 f"목표 실딜 +{r.get('target_ratio', 100.0) - r.get('current_ratio', 100.0):g}%") + " 계획"
        status = "reached" if r.get("reached") else "short"
    else:
        kpis += [{"label": "예산", "value": r.get("budget_text")}, {"label": "쓰는 돈", "value": r.get("spent_text")},
                 {"label": "보스 실딜 상승", "value": f"+{(r.get('gain_pct') or 0):.2f}%"}]
        title, status = f"예산 {r.get('budget_text')} 계획", "budget"
    notes = list(_end_state_notes(final))
    if power:
        notes.append(power.get("assumption") or "")
        if power.get("current_power_source"):
            notes.append("지금 전투력: " + power["current_power_source"])
    if r.get("hexa_core_note"):
        notes.append(r["hexa_core_note"])
    if r.get("owned_cubes"):
        used = r.get("owned_used") or {}
        notes.append("가진 큐브: " + " · ".join(f"{n} {used.get(n, 0):,.0f}개 / {c:,}개" for n, c in r["owned_cubes"].items()) + " 사용(평균) — "
                     + (r.get("owned_note") or ""))
    return {"kind": kind, "title": title, "status": status, "summary": r.get("result"),
            "kpis": [k for k in kpis if k.get("value")], "work": _work_text(steps) if steps else None,
            "rows": _end_state(steps, joined=False), "notes": [n for n in notes if n]}


def buy_text(s: dict) -> str:
    """구매 단계 한 줄: '경매장에서 사기 — 18성 · 잠재 LUK +9% / … · 에디 … (12/7 판매 완료가)'."""
    import datetime as _dt
    li = s.get("listing") or {}
    parts = [f"{li['starforce']}성" if li.get("starforce") else None,
             "잠재 " + " / ".join(li["potential_lines"]) if li.get("potential_lines") else None,
             "에디 " + " / ".join(li["additional"]) if li.get("additional") else None]
    when = ""
    if s.get("seen_at"):
        d = _dt.datetime.fromtimestamp(s["seen_at"], _dt.timezone(_dt.timedelta(hours=9)))
        when = f" ({d.month}/{d.day} {'판매 완료가' if s.get('sold') else '판매 중 값'})"
    text = "경매장에서 사기 — " + " · ".join(p for p in parts if p) + when
    if s.get("fills_empty"):
        text = "빈 칸 채우기: " + text
    c = s.get("craft")
    if c:   # 사서 강화(직작 갈아타기): 매물 값 + 스타포스 평균 + 큐브 평균
        cubes = "".join(f" · {q['kind']} {q['grade']} {q['lines_good']}줄 큐브 {service.meso_text(q['cost'])}" for q in c.get("cubes") or ())
        text += (f" → 사서 강화: {c['from_star']}→{c['to_star']}성(평균 {service.meso_text(c['starforce_cost'])}, 평균 파괴 {c['expected_destroys']:.1f}번)"
                 f"{cubes} · 매물 값 {service.meso_text(c['base_price'])}")
    return text


def _end_state_notes(steps: list[dict]) -> list[str]:
    """end_state 줄에서 뺀 가정 — 부위마다 되풀이하면 줄이 길어져 모델이 표로 옮길 때 항목을 통째로 뺐다
    (2026-12-06 운영 행복누림공익: 계산엔 놀긍 떡작·추옵·장갑 에디가 있었는데 답변 표에는 스타포스·잠재만 남았다)."""
    notes = []
    if any(s["path"] == "큐브" and s.get("from_blank") and (s.get("kind") or "잠재") == "잠재" for s in steps):
        notes.append("'빈 템, 에픽 주문서부터': 잠재가 없는 템(직작 등)은 에픽 잠재능력 부여 주문서로 에픽을 붙이고 그다음부터 큐브 — "
                     "주문서 값·성공 확률은 비용에 없다")
    if any(s["path"] == "큐브" and s.get("from_blank") and s.get("kind") == "에디" for s in steps):
        notes.append("'빈 템, 레어부터'(에디): 에디셔널이 없는 템은 에디셔널 잠재능력 부여 주문서로 레어부터 띄운다 — 주문서 값은 비용에 없다")
    if any(s["path"] == "리턴작" and s.get("target") is None and s.get("chaos_pct") == 60 for s in steps):
        notes.append("놀긍 60% 떡작: 칸마다 놀긍 60%, 실패 칸은 순백으로 복구 — 성공 분포는 100% 놀긍과 같다고 가정")
    if any(s["path"] == "리턴작" and s.get("target") is None and s.get("chaos_pct") != 60 for s in steps):
        notes.append("놀긍 100% 떡작: 칸마다 놀긍 100% 한 장, 리턴 없이")
    if any(s["path"] == "구매" for s in steps):
        notes.append("경매장 구매: 최근 30일 판매 완료 시세(경매장 화면에서 읽은 값)에 같은 템을 산다고 본 것 — 같은 옵션이 그 값에 다시 나온다는 "
                     "보장은 없고, 지금 템 판매 대금은 빼지 않았다. 산 부위는 산 템에 스타포스만 이어서 계산했다(매물은 기본 옵션을 몰라 성별 상승을 직업 스탯 두 개와 공/마만 센 낮은 값)")
    if any(s.get("craft") for s in steps):
        notes.append("사서 강화(직작 갈아타기): 지금 끼우면 손해인 매물을 사서 17~22성까지 올리고 필요하면 잠재·에디를 큐브로 맞춘 값 — 스타포스는 평균 비용이고 "
                     "파괴되면 같은 값의 베이스를 다시 산다고 가정했다. 추옵은 매물 그대로다")
    if any(s.get("fills_empty") for s in steps):
        notes.append("빈 칸 채우기: 비어 있는 장비 칸에 판매 완료 시세 매물을 산다고 본 줄 — 무기·엠블렘과 시세 자료가 없는 부위는 권하지 못한다(보조무기는 그 직업이 끼는 종류의 매물만 본다)")
    if any(s["path"] == "스타포스" and (s.get("to_star") or 0) >= 23 for s in steps):
        # 고자본 유저(2026-12-09 페르소나 P4): 아케인 22→24성 1,166억 같은 줄만 보고 '갈아타기보다 이게 낫다'로 읽으면 안 된다
        notes.append("23성 이상: 이 계획은 지금 낀 템을 계속 올리는 값만 계산했다 — 윗등급 템(에테르넬·칠흑 등)으로 갈아타는 쪽(사거나, 사서 22성까지 강화)은 "
                     "판매 완료 시세가 있는 매물만 후보라 빠졌을 수 있다. 갈아타기는 '목표 세팅 컨설팅'의 성별 비교와 함께 본다")
    price = next((s.get("trace_price") for s in steps if s["path"] == "주흔작"), None)
    if price is not None:
        notes.append(f"주흔작 비용 = 주흔 개수 × {price:g}메소" + (" — 순백은 실패 칸을 복구해 전부 성공할 때까지의 평균" if any(
            s["path"] == "주흔작" and s.get("white") for s in steps) else ""))
    return notes


def _final_scrolls(steps: list[dict]) -> list[dict]:
    """부위마다 마지막 주문서 계획(주흔작·리턴작)만 남긴다 — 앞의 계획을 '그 대신' 바꾼 단계(replaces)는 더 드는 만큼만 비용이라,
    남긴 줄의 비용에 앞 계획 비용을 더한다(2026-12-06: 제논 100% STR작 → 놀긍 떡작으로 바뀐 부위가 둘 다 '할 일'로 보였다).
    큐브도 같다(2026-12-06: 에픽을 고른 뒤 '그 대신' 레전드리로 올린 부위) — 부위·잠재 종류마다 마지막 목표 하나."""
    def key(s):
        if s["path"] in ("주흔작", "리턴작"):
            return ("주문서", s.get("slot"))
        return ("큐브", s.get("slot"), s.get("kind")) if s["path"] == "큐브" else None
    # 구매(2026-12-08): 그 부위를 사면 앞의 강화·큐브·주문서는 하지 않는다 — 산 단계 비용은 매물 값 그대로(price)
    buy_at = {s.get("slot"): i for i, s in enumerate(steps) if s["path"] == "구매"}
    steps = [({**s, "cost": s.get("price", s.get("cost"))} if s["path"] == "구매" else s) for i, s in enumerate(steps)
             if not (s.get("slot") in buy_at and i < buy_at[s.get("slot")] and s["path"] in ("스타포스", "큐브", "리턴작", "주흔작", "추옵", "구매"))]
    last = {key(s): i for i, s in enumerate(steps) if key(s)}
    paid: dict = {}
    owned: dict = {}                                   # 큐브: 그 부위·종류에 쓴 가진 큐브(평균 개수) 합
    out = []
    for i, s in enumerate(steps):
        k = key(s)
        if k:
            paid[k] = paid.get(k, 0.0) + (s.get("cost") or 0.0)
            for n, u in (s.get("owned_used") or {}).items():
                owned.setdefault(k, {})[n] = owned.get(k, {}).get(n, 0.0) + u
            if last[k] != i:
                continue
            s = {**s, "cost": paid[k]} | ({"owned_used": owned[k]} if k in owned else {})
        out.append(s)
    return out


def _work_text(steps: list[dict]) -> str:
    """'템 30개(스타포스 14부위·심볼 6개·큐브 9부위·HEXA 1) · 한 성·한 레벨씩 센 단계로는 161'."""
    seen: dict = {}
    for s in _final_scrolls(steps):
        seen.setdefault(s["path"], set()).add((s.get("slot"), s.get("name"), s.get("kind")))
    unit = {"스타포스": "부위", "큐브": "부위", "심볼": "개", "주흔작": "부위", "리턴작": "부위", "HEXA 코어": "개", "구매": "부위"}
    parts = [f"{path} {len(v)}{unit.get(path, '번')}" for path, v in seen.items()]
    return f"템 {sum(len(v) for v in seen.values())}개({'·'.join(parts)}) · 한 성·한 레벨씩 센 단계로는 {len(steps)}"


def _presets_text(setting) -> str:
    return "·".join(f"{ko}{getattr(setting, k)}" for k, ko in _PRESET_KO)


# 실딜 %(delta_pct·gain_pct 따위)를 돌려주는 캐릭터 도구 — 사용자가 환산을 말했으면 환산 단위 환율을 붙인다
HWANSAN_TOOLS = ("rank_settings", "recommend_searches", "upgrade_roadmap", "upgrade_paths", "target_roadmap", "consult_best",
                 "budget_roadmap", "evaluate_listings", "optimize_budget")


def _units_text(snap: CharacterSnapshot, r: dict, power_now: float | None = None, conditions=None) -> str | None:
    """계획을 끝낸 상태를 세 단위로 한 문장(2026-12-09 사용자: 전투력으로 묻든 실딜로 묻든 환산주스탯으로 묻든 일관된 답이 나와야 한다).
    단위를 바꿔 물어도 같은 끝 상태의 같은 세 숫자다 — 모델은 이 문장을 그대로 인용한다. 지금 전투력은 넥슨 조회를 더 하지 않고
    사용자가 말한 값 또는 오늘 장비로 추정한 값(service.power_estimate)."""
    m = r.get("metrics")
    if not m:
        return None
    if power_now is None and snap.final.combat_power:
        power_now = service.power_estimate(snap, r["evaluation_setting"]) or snap.final.combat_power
    p = m["power_gain_pct"]
    after = f"(약 {power_text(power_now * (1 + p / 100))})" if power_now else ""
    text = (f"계획을 끝낸 상태: 보스 실딜({m['boss_label']}) +{m['boss_gain_pct']:.2f}% · 전투력 {p:+.2f}%{after} · "
            f"환산 주스탯 +{m['main_stat']:,.0f}")
    for kind, now in (getattr(conditions, "hwansan_now", None) or {}).items():   # 사용자가 말한 환산 사이트 값 — hwansan_after
        text += f" · {kind} {now:,} → 약 {hwansan_after(now, m['boss_gain_pct']):,.0f}"
    notes = []
    if p < 0:   # 방무 줄로 갈면 실딜은 오르고 전투력은 내려간다 — 낮은 구간 유저가 '+-19%'만 보고 놀라지 않게 이유를 먼저 적는다
        notes.append(f"전투력은 내려간다: {m['boss_label']} 보스에는 방무 옵션이 더 세서 고른 것이고 방무는 전투력에 안 잡힌다 — "
                     "방어율이 낮은 보스를 돈다면 보스를 바꿔 다시 계산해야 한다")
    cores = any(s.get("path") == "HEXA 코어" for s in r.get("steps") or []) or r.get("hexa_core_multiplier", 1) not in (None, 1, 1.0)
    if cores:
        notes.append("HEXA 스킬 코어는 전투력에 안 잡혀 실딜에만 들어 있다")
        if "환산" in (getattr(conditions, "hwansan_now", None) or {}):
            notes.append("일반 환산(헥사환산 아님)은 HEXA 코어 몫만큼 덜 오를 수 있다")
    if m.get("approx_power"):
        notes.append("HEXA 스탯 '강화 계속'은 전투력으로 다시 잴 수 없어 전투력에서 뺐다")
    notes.append("방무·크확·포스는 전투력에 안 들어가 실딜과 전투력 상승률이 다를 수 있다")
    return text + " — " + ", ".join(notes)


def power_text(v: float) -> str:
    """전투력 → '1억 5000만'(만 미만은 버린다)."""
    eok, man = int(v // 100_000_000), int(v % 100_000_000 // 10_000)
    return " ".join(p for p in (f"{eok}억" if eok else "", f"{man}만" if man else "") if p) or f"{int(v)}"


class ToolBox:
    """질문 하나에 하나씩 만든다 — refresh_market 횟수 같은 질문 단위 한도를 여기서 센다."""

    def __init__(self, load: Callable[..., CharacterSnapshot], market: Callable[[], list[dict]] | None = None,
                 refresh: Callable[..., dict] | None = None, power: Callable[..., dict | None] | None = None):
        self._raw_load = load
        # power(name, equipment, hyper, ability) → {"value", "date"} | None: 그 세팅을 끼고 있던 날의 인게임 전투력(서버가 이미 찾아 둔 값만 —
        # 넥슨을 새로 부르지 않는다). 넥슨 스탯창 전투력은 지금 낀 프리셋 값이라 계산 기준(보스 세팅)과 다를 수 있다
        self._power = power
        self._load = self._narrowed  # 대화 조건의 프리셋(장비·하이퍼·어빌)으로 좁힌 스냅샷 — 모든 도구가 그 프리셋으로만 계산
        self._refresh = refresh  # 웹 경매장 검색(maple-auction-mcp)으로 관측 시세 갱신 — 일일 검색 한도 소진
        self._market = market  # 관측 시세(화면 분석으로 쌓인 매물 가격)
        self._refreshes = 0
        self.cards: list[dict] = []  # 화면에 바로 그릴 계획 카드(plan_card) — loop가 도구를 부른 뒤 꺼내 보낸다
        self.conditions = None  # 대화 조건(agent/conditions.py) — 질문마다 loop가 넣는다. 보스를 골랐으면 방어율 대신 보스(요구 포스 포함)로 계산

    def _narrowed(self, name, date=None):
        """프리셋을 고른 대화면(2026-12-05 사용자: 프리셋도 넣어) 스냅샷에 preset_filter를 붙인다 — rank_settings가 그 조합만 본다
        (프리셋 데이터를 지우면 적용 중인 프리셋으로 하는 보정이 깨진다 — 2026-12-05 실호출: KeyError 2).
        '지금 낀 세팅'이면 적용 중인 장비·하이퍼·어빌·유니온·링크 프리셋. 고른 장비 프리셋이 비어 있으면 오류."""
        import dataclasses
        snap = self._raw_load(name, date) if date is not None else self._raw_load(name)
        c = self.conditions
        if snap is None or c is None or not (c.preset or c.active_preset):
            return snap
        want = ({"equipment": snap.active_equipment_preset, "hyper": snap.active_hyper_preset, "ability": snap.active_ability_preset}
                if c.active_preset else dict(c.preset))
        if "equipment" in want and not snap.equipment_presets.get(want["equipment"]):
            raise ValueError(f"장비 프리셋 {want['equipment']}번이 비어 있어요 — 사용자에게 다른 프리셋을 물어본다")
        if c.active_preset:                               # 유니온·링크도 적용 중인 것(목록에 있는 번호일 때만 — 0이면 조합이 없어진다)
            if snap.active_union_preset in snap.union_states:
                want["union"] = snap.active_union_preset
            if snap.active_link_preset in snap.link_presets:
                want["link"] = snap.active_link_preset
        return dataclasses.replace(snap, preset_filter=want)

    def run(self, name: str, args: dict) -> dict:
        """도구 실행. 실패는 예외 대신 {"error": 한국어 메시지}로 돌려 Claude가 보고 고칠 수 있게 한다."""
        try:
            fn = getattr(self, f"_{name}")
            c = self.conditions
            if c is not None and c.boss_id and args.get("boss_defense") == c.boss_defense:
                from engine.stats.force import boss as listed
                args = {**args, "boss_defense": listed(c.boss_id)}   # 같은 방어율이면 보스 목록의 요구 포스까지(API의 boss=id와 같은 계산)
            out = with_eff_text(compact(fn(**args)))
            hw = getattr(c, "hwansan_now", None) if c is not None else None
            if hw and isinstance(out, dict) and "error" not in out and name in HWANSAN_TOOLS:
                # 2026-12-09 사용자: '다 똑같이 적용해' — 실딜 %가 나오는 모든 답에 사용자가 말한 환산·헥사환산 단위도 같이.
                # 변환은 hwansan_after(계획 도구의 all_units와 같은 셈)
                out = with_hwansan_text(out, hw)
                out["hwansan_per_1pct"] = {k: round(hwansan_after(v, 1) - v, 1) for k, v in hw.items()}
                out["hwansan_note"] = HWANSAN_NOTE
            return out
        except AttributeError:
            return {"error": f"알 수 없는 도구: {name}"}
        except Exception as e:  # noqa: BLE001 — 도구 오류는 모델에게 그대로 보여 준다
            return {"error": f"{type(e).__name__}: {e}"}

    @staticmethod
    def _check_listings(listings, fee_rate):
        """프롬프트로 부탁하던 입력 규칙을 여기서 막는다 — 어기면 고칠 방법이 적힌 오류가 모델에게 간다."""
        if fee_rate not in FEE_RATES:
            raise ValueError(f"fee_rate는 0.05(기본) 또는 0.03(사용자가 MVP 실버 이상·PC방이라고 한 경우)만 넣는다: {fee_rate}")
        for x in listings:
            price = x.get("price")
            if isinstance(price, (int, float)) and 0 < price < MIN_LISTING_PRICE:
                raise ValueError(f"price는 메소 정수다(45억 3000만 → 4530000000). {price}는 억·만 단위로 넣은 것 같다 — 메소로 다시 넣는다")

    @staticmethod
    def _prepare(listings):
        """평가할 매물·보류할 매물·안내를 나눈다. 프롬프트로 부탁하던 일이다:
        공식 옵션표에 없는 줄이 있으면 보류, 가격을 못 읽었으면 목록 가격 후보마다 계산(후보도 없으면 보류), 특수 반지는 레벨로 비교."""
        ready, held, rings, candidates = [], [], {}, []
        for x in listings:
            x = dict(x)
            odd, prices = x.pop("unverified_lines", None), x.pop("list_prices", None)
            level, note = x.pop("special_ring_level", None), x.pop("special_ring_note", None)
            if odd:
                held.append({"name": x.get("name"), "reason": "공식 옵션표에 없는 줄이 있어 평가를 보류했어요(" + ", ".join(odd)
                                                             + ") — 화면에서 그 줄을 다시 확인해 달라고 한다"})
                continue
            if level or note:
                rings[x.get("name")] = ((note or f"특수 반지 스킬 효과는 실딜 계산에 없어요 — 스탯만 계산했어요. 이 매물 {level}레벨")
                                        + " 실딜 수치로 사라/말라 하지 않고, 반지 레벨과 가격으로 지금 낀 반지와 비교한다.")
            if x.get("price") is None:
                if not prices:
                    held.append({"name": x.get("name"), "reason": "가격을 읽지 못했어요 — 사용자에게 가격을 물어본다"})
                    continue
                candidates.append(x.get("name"))
                ready += [{**x, "price": price} for price in prices]
            else:
                ready.append(x)
        return ready, held, rings, candidates

    @staticmethod
    def _annotate(result, held, rings, candidates):
        result["held"] = list(result.get("held") or []) + held
        for row in result.get("ranking") or []:
            if row.get("name") in rings:
                row["special_ring_note"] = rings[row["name"]]
        if candidates:
            result["price_candidates_note"] = ("가격을 못 읽은 매물(" + ", ".join(candidates) + ")은 같은 이름 목록 행의 가격 후보마다 "
                                               "계산했어요 — 후보별 결과를 보여 주고 툴팁이 어느 행인지 확인을 부탁한다")
        return result

    @staticmethod
    def _request_auction_screen(category, potentials=None, additional=None, min_starforce=0, note=None):
        """화면이 이 결과(search)로 채팅 안 [화면 연결] 카드를 띄운다. 계산은 하지 않는다 — 매물은 다음 질문으로 온다."""
        return {"status": "requested", "note": note,
                "search": {"category": category, "potentials": list(potentials or []), "additional": list(additional or []),
                           "min_starforce": int(min_starforce or 0)},
                "next": "사용자가 화면을 연결해 매물을 보내면 evaluate_listings로 평가한다. 지금은 검색 조건만 안내하고 기다린다."}

    @staticmethod
    def _setting(s):
        return Setting(**s) if s else None

    def _lookup_character(self, name):
        snap = self._load(name)
        r = service.summary(snap)
        c = self.conditions
        b = 300.0 if c is None or c.boss_defense is None else c.boss_defense
        if c is not None and c.boss_id:
            from engine.stats.force import boss as listed
            b = listed(c.boss_id)
        best = service.settings(snap, b)["ranking"][0]["setting"]
        # 화면용 요약은 프리셋 3개 × 부위별 스탯 내역이라 5만 자가 넘는다(2026-11-22 평가: 질문 하나가 토큰 한도를 넘어 답이 없었다).
        # 모델에게는 평가 기준인 보스 세팅 장비의 이름·스타포스·잠재·에디만 준다. 수치 계산은 다른 도구가 한다
        presets = r.pop("equipment_presets")
        worn = presets.get(str(best["equipment"])) or presets.get(best["equipment"]) or []
        r["equipment"] = [{k: it[k] for k in _EQUIPMENT_FIELDS if it.get(k) not in (None, [], "")}
                          | ({"special_ring_level": it["special_ring_level"]} if it.get("special_ring_level") else {})
                          for it in worn]
        r["evaluation_setting"] = best
        r["evaluation_note"] = ("평가는 보스 실딜 최적 세팅(evaluation_setting) 기준이다. active_setting이 사냥 세팅인 것은 "
                                "사냥 중이라서 정상이다 — 프리셋 전환을 권하지 않는다.")
        return r

    def _rank_settings(self, name, boss_defense=300.0):
        r = service.settings(self._load(name), boss_defense)
        r["ranking"] = r["ranking"][:10]
        return r

    def _observed(self):
        return self._market() if self._market else None

    @staticmethod
    def _market_status(result, observed):
        if not observed:
            result["market_status"] = ("관측 시세 측정값 없음 — 경매장 가격은 이 결과에 없다. 가격을 말하려면 request_auction_screen으로 "
                                       "그 조건의 경매장 화면을 받아야 한다")
        return result

    def _recommend_searches(self, name, boss_defense=300.0, top=5, cooldown_main_pct=None):
        return service.recommend(self._load(name), boss_defense, max(1, min(int(top), 20)), cooldown_main_pct)

    def _upgrade_roadmap(self, name, boss_defense=300.0, cooldown_main_pct=None):
        observed = self._observed()
        r = service.roadmap(self._load(name), boss_defense, cooldown_main_pct, observed)
        # 화면용은 부위마다 모든 단계(종류당 6개)를 싣는다 — 모델에게는 답에 쓰는 'next 단계와 그다음 단계'만 준다(7만 자 → 2만 자대)
        for row in r["slots"]:
            for kind in ("잠재", "에디"):
                first = row["next"].get(kind)
                row[kind] = [] if first is None else [
                    stage | ({"cube_cost_text": service.meso_text(stage["cube_cost"])} if stage.get("cube_cost") else {})
                    for stage in row[kind][first:first + 2]]
                row["next"][kind] = None if first is None else 0
        r["value_ranking"] = r["value_ranking"][:VALUE_RANKING_TOP]
        return self._market_status(r, observed)

    def _upgrade_paths(self, name, boss_defense=300.0, cooldown_main_pct=None):
        observed = self._observed()
        return self._market_status(service.paths(self._load(name), boss_defense, observed, cooldown_main_pct), observed)

    def _target_roadmap(self, name, target_gain_pct=None, fragment_price=None, boss_defense=300.0, target_power=None,
                        trace_price=None, erda=None, target_hwansan=None):
        from engine.market.events import Events
        snap = self._load(name)
        power = None
        report_defense = boss_defense                # 전투력 목표여도 끝 상태의 실딜은 대화 보스(기본 300%) 기준으로 알려 준다
        hwansan = None
        if target_hwansan is not None and target_power is None:
            # 2026-12-09 사용자: '헥사환산으로 물어도 되게' — 환산 사이트 점수는 사이트마다 기준이 달라 절대값으로 맞추지 않는다.
            # 지금(사용자가 말한 사이트 값) → 목표를 실딜 목표로 바꾼다(deal_gain_for_hwansan — 비례가 아니다)
            c = self.conditions
            kind = (getattr(c, "hwansan_target", None) or ("헥사환산", None))[0]
            now = (getattr(c, "hwansan_now", None) or {}).get(kind)
            if not now:
                return {"error": f"지금 {kind}을 모른다 — 사용자에게 환산 사이트의 지금 {kind} 값(보스 세팅을 낀 상태)과 그 사이트의 보스 방어율을 물어본다"}
            if target_hwansan <= now:
                return {"hwansan": {"kind": kind, "now": now, "target": int(target_hwansan), "reached": True}, "note": f"지금 {kind}가 이미 목표 이상이다"}
            target_gain_pct = deal_gain_for_hwansan(now, target_hwansan)
            hwansan = {"kind": kind, "now": now, "target": int(target_hwansan), "target_gain_pct": round(target_gain_pct, 2),
                       "assumption": f"{HWANSAN_NOTE}. {kind} {now:,} → {int(target_hwansan):,}은 실딜 +{target_gain_pct:.1f}%로 잡았다. "
                                     "환산 사이트와 보스 방어율이 다르면 상승률이 조금 달라진다"
                                     + ("" if kind == "헥사환산" else " — 일반 환산이라 HEXA 스킬 코어는 뺐다")}
        if target_power is not None:
            # 2026-12-06 사용자: 'AI한테 1억 5000이 목표라니까 안 알려 주던데' — 엔진은 전투력을 계산하지 않는다(스펙 §5.1).
            # 넥슨 스탯창의 지금 전투력과의 비율을 실딜 목표로 바꾸고, 가정을 결과에 싣는다
            if not isinstance(target_power, (int, float)) or isinstance(target_power, bool) or target_power <= 0:
                return {"error": "target_power는 전투력 정수다(1억 5000만 → 150000000)"}
            current, source = self._current_power(name, snap)
            if current is None:
                return {"error": source}
            power = {"current_power": current, "current_power_text": power_text(current), "current_power_source": source,
                     "target_power": int(target_power), "target_power_text": power_text(target_power),
                     "assumption": POWER_ASSUMPTION}
            if target_power <= current:
                return {"power": power | {"reached": True}, "note": "지금 전투력이 이미 목표 이상이다"}
            target_gain_pct = (target_power / current - 1) * 100
            power["target_gain_pct"] = round(target_gain_pct, 2)
            boss_defense = 0.0                       # 전투력은 방어율·방무를 보지 않는다 — 세팅은 방어율 0 보스 기준으로 고른다
        if not isinstance(target_gain_pct, (int, float)) or isinstance(target_gain_pct, bool) or not 0 < target_gain_pct <= 1000:
            return {"error": "target_gain_pct는 0보다 크고 1000 이하인 숫자(%)" + (" — 목표 전투력이 지금의 11배를 넘는다" if power else "")}
        r = service.target_roadmap(snap, boss_defense, self._market() if self._market else None, 100.0,
                                   # 2026-12-06 사용자: '헥사 스킬 강화는 적용 안 되어 있어?' — 조각 값을 안 말하면 0이라 HEXA가 통째로 빠졌다.
                                   # consult_best와 같은 기본 700만. 전투력 목표면 코어(스킬 최종뎀)는 전투력에 안 잡혀 뺀다(POWER_ASSUMPTION)
                                   100.0 + target_gain_pct, Events(fragment_price=7e6 if fragment_price is None else float(fragment_price),
                                                                   owned_cubes=self._owned_cubes()),
                                   max_steps=TARGET_MAX_STEPS, hexa_cores=power is None and not (hwansan and hwansan["kind"] == "환산"), erda=erda,
                                   flames=True, chaos=True,   # 2026-12-06 사용자: 주문서·추옵까지 다 넣어야지 — 화면 예산 계획과 같은 후보
                                   trace_price=DEFAULT_TRACE_PRICE if trace_price is None else float(trace_price), spread=True,
                                   rescroll=True,   # 2026-12-06 사용자: 제논인데 STR작? — 싼 100% 한 스탯 작에 부위가 묶이지 않게
                                   recube=True,     # 2026-12-06 사용자: 잠재는 에픽? — 싼 에픽 2줄에 부위가 묶이지 않게
                                   # 2026-12-07 사용자: '인게임에서 보여 주는 전투력으로 맞추자' — 전투력 목표면 효율을 전투력 공식으로 잰다
                                   metric="power" if power else "boss", report_defense=report_defense)
        r.pop("scouter", None)
        steps = r.get("steps") or []
        # 2026-12-06 운영(전투력 목표): 120단계 6만 자를 받은 모델이 목표에 못 간 계획의 누적 비용을 '끝까지 934억'으로 답했다.
        # 앞 단계와 템마다 묶음만 주고, 목표에 닿았는지를 한 문장으로 준다
        r.pop("equipment_steps", None)                       # 화면 '변화량 복사'용
        if len(steps) > FIRST_STEPS:
            r["steps"], r["steps_total"], r["by_item"] = steps[:FIRST_STEPS], len(steps), _by_item(steps)
        r["steps"] = [{k: v for k, v in x.items() if k not in ("cost", "total_cost", "multiplier")} for x in r["steps"]]
        gain = r.get("final_ratio", 100.0) - 100.0
        # 2026-12-06 사용자: '173단계라는데 어떻게 173단계야' — 단계는 한 성·한 레벨씩 센 것이라 할 일의 수가 아니다. 템 기준으로 먼저 말한다
        work = _work_text(steps)
        r["end_state"] = _end_state(steps)
        r["end_state_notes"] = _end_state_notes(_final_scrolls(steps))
        what = "전투력" if power else "실딜"
        if r.get("reached"):
            r["result"] = f"목표 도달: {work} — 누적 {r.get('total_cost_text')}에 {what} +{gain:.2f}%"
        else:
            why = (f"단계 한도({TARGET_MAX_STEPS}단계)에서 멈춰 계산하지 않은 할 일이 더 있을 수 있다" if len(steps) >= TARGET_MAX_STEPS
                   else "더 올릴 단계가 없다(직작은 이 로드맵에 없고, 경매장 구매는 최근 30일 판매 완료 매물만 후보다)")
            r["result"] = (f"목표 못 감 — {work}(누적 {r.get('total_cost_text')})을 다 해도 {what} +{gain:.2f}%까지(목표 +{target_gain_pct:.2f}%). "
                           f"{why}. total_cost_text는 목표까지의 비용이 아니라 여기까지의 비용이다")
        if power:
            r["hexa_core_note"] = "HEXA 스킬 코어(마스터리·강화)는 인게임 전투력에 안 잡혀 전투력 목표 계획에서 뺐다 — 보스 실딜은 오르니 실딜 목표(target_gain_pct)로 물으면 들어간다"
            power["estimated_power_after"] = int(power["current_power"] * r.get("final_ratio", 100.0) / 100)
            power["estimated_power_after_text"] = power_text(power["estimated_power_after"]) + "(추정 — 가정 참고)"
            del power["estimated_power_after"]
            r["power"] = power
        if hwansan:
            hwansan["after"] = int(hwansan_after(hwansan["now"], r.get("final_ratio", 100.0) - 100))
            r["hwansan"] = hwansan
        r["all_units"] = _units_text(snap, r, power["current_power"] if power else None, self.conditions)
        self.cards.append(plan_card("target", r, steps, power))
        r["card_shown"] = CARD_SHOWN
        return r

    def settle(self):
        """대화 조건 가운데 캐릭터를 알아야 정해지는 것: '노말 칼로스 솔플하려면'의 목표 헥사환산은 그 캐릭터 레벨에 맞춘 컷이다
        (레벨이 모자라면 환산주스탯이 헥사환산을 깎아 적용한다 — boss_cuts.level_factor). 사용자가 레벨을 말했으면 conditions가 이미 맞췄다."""
        from agent import boss_cuts
        c = self.conditions
        cuts = getattr(c, "boss_cuts", None) or []
        if len(cuts) != 1 or c.level_said is not None or not c.character or c.hwansan_target != ("헥사환산", cuts[0]["hexa"]):
            return
        try:
            level = self._raw_load(c.character).level
        except Exception:  # noqa: BLE001 — 캐릭터를 못 읽으면 레벨 보정 없이 간다(조회 오류는 캐릭터 도구가 알린다)
            return
        c.hwansan_target = ("헥사환산", boss_cuts.compare(cuts[0], None, level)["cut"])

    def _boss_cut(self):
        """보스 솔플 컷(헥사환산)과 사용자가 말한 환산의 차이. 보스·환산은 대화 조건(conditions.read)에서 온다."""
        from agent import boss_cuts
        c = self.conditions
        cuts = list(getattr(c, "boss_cuts", None) or [])
        said = getattr(c, "cut_hwansan", None) or next(((k, v) for k, v in (getattr(c, "hwansan_now", None) or {}).items() if k == "헥사환산"), None) \
            or next(iter((getattr(c, "hwansan_now", None) or {}).items()), None)
        d = boss_cuts.data()
        level = getattr(c, "level_said", None)
        if level is None and getattr(c, "character", None):
            try:
                level = self._raw_load(c.character).level          # 조회한 캐릭터의 레벨(이미 받아 둔 스냅샷)
            except Exception:  # noqa: BLE001 — 위와 같다
                level = None
        # 2026-12-10 사용자: "헥사환산 기준으로 해" — 컷은 헥사환산이다. 일반 환산은 캐릭터마다 헥사환산과의 비율이 달라(잰 두 캐릭터 83%·89%)
        # 견주지 않고, 헥사환산을 알려 달라고 한다
        other = said if said and said[0] != "헥사환산" else None
        if other:
            said = None
        rows = []
        for cut in cuts or sorted(d["cuts"], key=lambda x: x["hexa"]):
            row = boss_cuts.compare(cut, said[1] if said else None, level)
            if said and row.get("short"):
                gain = deal_gain_for_hwansan(said[1], row["cut"])
                row["need_gain_pct"] = round(gain, 1)
                row["need_text"] = f"실딜로 약 +{gain:.1f}% 더 올려야 한다"
            rows.append(row)
        out = {"bosses": rows, "note": d["note"], "source": d["source"], "measured": d["measured"]}
        if level is not None:
            out["level"] = level
        if said:
            out["compared_with"] = f"{said[0]} {said[1]:,}"
            out["next"] = "모자란 보스까지의 비용·순서는 target_roadmap(조회한 캐릭터가 있고 지금 헥사환산을 말했을 때)"
        elif other:
            out["kind_note"] = (f"컷은 헥사환산 기준이다 — 사용자가 말한 {other[1]:,}은 일반 환산이라 견주지 않았다(헥사환산은 일반 환산보다 낮고 "
                                "그 비율이 캐릭터마다 다르다). 환산주스탯 화면의 '헥사' 값을 알려 달라고 한다")
            out["next"] = "컷(헥사환산)만 말하고, 헥사환산 값을 알려 주면 모자란 만큼을 계산한다고 말한다"
        else:
            out["next"] = "사용자의 지금 헥사환산을 모른다 — 컷만 말하고, 환산주스탯에서 본 헥사환산을 알려 주면 모자란 만큼을 계산한다고 말한다"
        return out

    def _owned_cubes(self) -> tuple:
        """대화에서 말한 가진 교환 불가 큐브(2026-12-07) — 계획 도구가 등급 올리기에 먼저 쓴다."""
        c = getattr(self.conditions, "cubes", None) or {}
        return tuple((n, int(v)) for n, v in c.items())

    def _current_power(self, name, snap) -> tuple[int | None, str]:
        """목표 전투력 계산의 지금 전투력과 출처. 계산 기준은 보스에 가장 센 세팅이라, 넥슨 스탯창 값(지금 낀 프리셋)은
        그 세팅을 끼고 있을 때만 쓴다(2026-12-06 운영: 다른 프리셋을 낀 캐릭터의 5361만을 보스 세팅 전투력으로 썼다)."""
        c = self.conditions
        if c is not None and getattr(c, "power_now", None):
            return c.power_now, f"사용자가 말한 지금 전투력 {c.power_now_said}"
        from engine.stats.evaluate import rank_settings
        chosen = rank_settings(snap, service.boss(0.0), service.CATALOG)[0][0]
        worn = snap.active_setting
        same = all(getattr(chosen, k) == getattr(worn, k) for k, _ in _PRESET_KO)
        if same and snap.final.combat_power:
            return snap.final.combat_power, f"넥슨 스탯창(지금 낀 세팅 {_presets_text(worn)} = 계산 기준 세팅)"
        if not snap.final.combat_power:
            return None, "넥슨 기록에 지금 전투력이 없다 — 사용자에게 보스 세팅을 꼈을 때의 지금 전투력을 물어본다"
        # 오늘 정보로(2026-12-07 사용자: '전투력도 오늘 거에서 나와야지'): 스탯창 전투력(지금 낀 세팅)에 두 세팅의 전투력 공식 값 비율을
        # 곱한다 — 그 세팅을 끼고 있던 예전 날의 기록은 그 뒤 오른 스펙이 빠져(12월 1일 6470만 vs 오늘 7185만) 참고로만 적는다
        est = service.power_estimate(snap, chosen)
        found = self._power(name, chosen.equipment, chosen.hyper, chosen.ability) if self._power else None
        old = (f" 참고: 그 세팅을 끼고 있던 {found.get('date')}의 게임 기록은 {power_text(found['value'])}(그 뒤 오른 스펙은 빠진 값)"
               if found and found.get("value") else "")
        return est, (f"오늘 추정 — 넥슨 스탯창 전투력 {power_text(snap.final.combat_power)}은 지금 낀 세팅({_presets_text(worn)}) 값이라, "
                     f"계산 기준 보스 세팅({_presets_text(chosen)})과의 전투력 공식 값 비율(오늘 장비·스탯)로 바꿨다. 사용자가 그 세팅의 실제 전투력을 "
                     "말하면('지금 전투력 1억 2000') 그 값으로 다시 계산한다." + old)

    def _budget_roadmap(self, name, budget=None, boss_defense=300.0, fragment_price=None, erda=None):
        if budget is not None and (not isinstance(budget, (int, float)) or isinstance(budget, bool)):
            raise ValueError(f"budget은 메소 정수다(50억 → 5000000000): {budget}")
        from engine.market.events import Events
        cubes = self._owned_cubes()
        r = service.budget_roadmap(self._load(name), boss_defense, self._observed(), budget, events=Events(owned_cubes=cubes) if cubes else None,
                                   fragment_price=fragment_price, erda=erda)
        r = {k: v for k, v in r.items() if k not in ("boss", "basis_warning", "budget")}
        # 화면용 주문서 작·놀긍은 부위마다 한 줄씩(놀긍만 15줄 8천 자) — 모델에게는 효율 상위 몇 줄과 답에 쓰는 값만 준다
        r["scrolls"] = [{k: x[k] for k in _SCROLL_FIELDS if x.get(k) is not None} for x in (r.get("scrolls") or [])[:SIDE_TOP]]
        r["chaos"] = [{k: x[k] for k in _CHAOS_FIELDS if x.get(k) not in (None, {})}
                      | ({"six": {k: v for k, v in x["six"].items() if k != "cost"}} if x.get("six") else {})
                      for x in (r.get("chaos") or [])[:SIDE_TOP]]
        if r.get("next_step"):
            # 2026-12-05 실호출 평가: next_step(파풀라투스 마크 · 눈장식 추옵)을 '신발 추옵'으로 옮겼다 — 이름·부위·할 일을 한 줄로 준다
            n = r["next_step"]
            r["next_step"] = n | {"label": f"{n.get('name') or n.get('slot')}({n.get('slot')}) {_DOING.get(n['path'], n['path'])}"}
        steps = r.get("steps") or []
        if len(steps) > FIRST_STEPS:
            # 2026-12-05 실호출 평가: 5000억 계획(174단계)이 한 질문 59,112토큰 — 공개 사용자 한도(6만)에 닿았고, 한 성씩 쪼갠 줄을
            # 모델이 이어 붙이며 '0성' 템을 '11→17성'처럼 옮겼다. 순서는 앞 단계만, 나머지는 템마다 묶어 준다(계획 전체는 화면에)
            r["steps"], r["steps_total"], r["by_item"] = steps[:FIRST_STEPS], len(steps), _by_item(steps)
        # 원래 비용(cost)은 묶음 합계에만 쓴다 — 모델은 cost_text를 인용한다(글자 수를 줄인다)
        r["steps"] = [{k: v for k, v in x.items() if k != "cost"} for x in r["steps"]]
        if r.get("next_step"):
            r["next_step"] = {k: v for k, v in r["next_step"].items() if k != "cost"}
        r["all_units"] = _units_text(self._load(name), r, conditions=self.conditions)
        if steps:
            self.cards.append(plan_card("budget", r, steps))
            r["card_shown"] = CARD_SHOWN
        return r

    def _consult_best(self, name, budget=None, boss_defense=300.0, erda=None, fragment_price=None):
        if budget is None:
            return {"error": "가진 메소를 모른다 — 사용자에게 쓸 수 있는 메소를 물어본다(목표 세팅 컨설팅은 가진 메소가 있어야 한다)."}
        if not isinstance(budget, (int, float)) or isinstance(budget, bool) or budget < service.MIN_BUDGET:
            raise ValueError(f"budget은 메소 정수다(500억 → 50000000000): {budget}")
        r = service.consult_best(self._load(name), boss_defense, float(budget), 0.0, None, None, None,
                                 7e6 if fragment_price is None else float(fragment_price), erda)
        pick = ("slot", "kind", "name", "label", "target", "cost_text", "gain_pct", "erda", "fragments", "kept")
        mix = r.get("mix") or {}
        out = {"evaluation_setting": r["evaluation_setting"], "budget_text": service.meso_text(budget),
               "mix": {"starforce": mix.get("starforce"), "delta_pct": mix.get("delta_pct"), "cost_text": mix.get("cost_text"),
                       "with_current_delta_pct": mix.get("with_current_delta_pct"),
                       "picks": [{k: x[k] for k in pick if x.get(k) not in (None, [], "")} for x in mix.get("picks") or []]},
               "stay": {k: (r.get("stay") or {}).get(k) for k in ("delta_pct", "cost_text")} if r.get("stay") else None,
               "stars": [{k: x[k] for k in ("starforce", "delta_pct", "cost_text", "raise_cost_text", "short_text") if x.get(k) is not None}
                         for x in r.get("stars") or []],
               "hexa": r.get("hexa"), "hexa_unopened": r.get("hexa_unopened"), "erda_have": r.get("erda_have"),
               "erda_needed": sum(x.get("erda") or 0 for x in mix.get("picks") or []),
               "fragment_price_text": service.meso_text(r.get("fragment_price") or 0) if r.get("fragment_price") else "0(HEXA 제외)",
               "note": r.get("note")}
        return out

    def _refresh_market(self, name, slots=None, max_searches=10):
        if not self._refresh:
            return {"error": "경매장 검색 연결이 없어요(AUCTION_MCP_CMD 미설정)."}
        if self._refreshes >= MAX_REFRESH_PER_QUESTION:
            return {"error": f"이 질문에서 시세 갱신을 이미 {MAX_REFRESH_PER_QUESTION}번 했어요(일일 검색 한도). 지금 있는 관측 시세로 답한다."}
        self._refreshes += 1
        return self._refresh(name, slots, max_searches)

    def _evaluate_listings(self, name, listings, boss_defense=300.0, setting=None, fee_rate=0.05):
        self._check_listings(listings, fee_rate)
        ready, held, rings, candidates = self._prepare(listings)
        r = service.listings(self._load(name), self._setting(setting), boss_defense, [ListingIn(**x) for x in ready], fee_rate)
        return self._annotate(r, held, rings, candidates)

    def _starforce_cost(self, level, start, target, destroy_cost, conditions=None):
        r = service.starforce(StarforceIn(level=level, start=start, target=target, destroy_cost=destroy_cost,
                                          conditions=conditions or {}, trials=20000))
        # 2026-11-22 평가: 모델이 87억 5915만을 '8억 7591만'으로 옮겼다 — 억·만 변환을 모델에게 맡기지 않는다
        return r | {"exact_mean_text": service.meso_text(r["exact_mean"]), "distribution_text": _meso_texts(r["distribution"])}

    def _cube_probability(self, option, kind, value):
        body = {"table": "레전드리/무기/200", "level": 200, "grade": "레전드리"}
        if kind == "lines":
            body["lines_at_least"] = {option: int(value)}
        else:
            body["sum_at_least"] = [{"key": option, "percent": True, "value": value}]
        r = service.cube(CubeIn(**body))
        return r | {"meso_text": _meso_texts(r["meso"])} if isinstance(r.get("meso"), dict) else r

    def _craft_compare(self, **kw):
        r = service.craft_compare(CraftIn(**kw))
        return r | {"craft_mean_text": service.meso_text(r["craft_mean"]), "distribution_text": _meso_texts(r["distribution"])}

    def _optimize_budget(self, name, budget, candidates, boss_defense=300.0, setting=None, fee_rate=0.05):
        self._check_listings(candidates, fee_rate)
        ready, held, rings, priced = self._prepare(candidates)
        r = service.optimize(self._load(name), self._setting(setting), boss_defense, budget,
                             [ListingIn(**x) for x in ready], fee_rate)
        return self._annotate(r, held, rings, priced)
