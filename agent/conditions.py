"""대화 조건(2026-12-05 사용자: 고려할 게 많다 — 단순 직렬로는 안 될 것 같다).

사용자가 대화에서 말한 조건(조회한 캐릭터·가진 메소·보스)을 질문마다 모델에게 맡겨 다시 뽑게 하지 않고, 여기서 한 번 읽어
상태로 둔다. 화면이 지난 메시지를 매번 다시 보내므로 질문 사이에도 유지된다(뒤에 말한 값이 이긴다).
- 사용자 글에서만 읽는다(도구 결과·모델 답에서 읽지 않는다) — 사용자가 말한 값만 조건이 된다
- 보스 방어율·요구 포스는 보스 목록(engine/data/bosses.json) 값. 이름만으로 방어율이 갈리면(칼로스 노멀 1·2페이즈 330/380)
  정하지 않고 ambiguous에 남겨 모델이 묻게 한다
- 도구 인자 채우기·막기는 agent/loop.py(fill_arguments)와 agent/tools.py(ToolBox.conditions)
"""
import dataclasses
import re

from agent import boss_cuts
from engine.stats.force import boss_list

_LOOKED_UP = re.compile(r"\[조회한 캐릭터: ([^\]\n]+)\]")
_AMOUNT = re.compile(r"(?:(\d+(?:\.\d+)?)\s*조)?\s*(?:(\d+(?:\.\d+)?)\s*억)?\s*(?:(\d+)\s*만)?")
# 금액 뒤에 오면 '가진 메소'로 읽는 말 — '300억짜리 템', '1억당'은 예산이 아니다
_HAVE_AFTER = re.compile(r"^\s*(?:메소\s*)?(?:정도\s*|쯤\s*)?(?:있|가지|가진|갖고|모았|모아|밖에|예산|으로|로(?![가-힣])|로\s|써서|쓸\s|쓰면|투자)")
_HAVE_BEFORE = re.compile(r"(?:예산|가진\s*메소|가진\s*돈|메소는?|돈은?)\s*(?:이|은|는|:)?\s*$")
_DEFENSE = re.compile(r"방어율\s*(?:은|는|이|가)?\s*(\d{2,3})(?!\d)\s*%?|(\d{3})\s*%?\s*(?:짜리\s*)?보스")
# 가진 솔 에르다(거래 불가 — HEXA 코어를 그 개수 안에서만): '솔 에르다 200개', '에르다 200개 있어'. '솔 에르다 조각 N개'는 아니다
_ERDA = re.compile(r"(?:솔\s*)?에르다(?!\s*조각)\s*(?:는|가|을|를|도)?\s*(\d+)\s*개")
# 가진 교환 불가 큐브(2026-12-07 사용자: '교불이라 가진 개수만 적고'): '골드 큐브 300개', '실버큐브 20개', '브론즈 에디셔널 큐브 5개'
_CUBE = re.compile(r"(골드|실버|브론즈)\s*(?:에디셔널\s*)?큐브\s*(?:는|가|을|를|도|이)?\s*(\d[\d,]*)\s*개")
# 솔 에르다 조각 1개 값: '조각 700만', '조각값 650만', '조각 1개 700만'
_FRAGMENT = re.compile(r"조각\s*(?:1\s*개\s*)?(?:은|는|이|값|시세|가격|당)?\s*(?:은|는|이)?\s*(\d+(?:\.\d+)?)\s*만")
# 주문의 흔적 1개 값: '주흔 3000', '주흔 개당 2500', '주흔 시세 2800메소' — 1000개 단위는 '주흔 1000개당 270만'
_TRACE = re.compile(r"주흔\s*(?:1\s*개\s*|개당\s*|시세\s*|값\s*|가격\s*)?(?:은|는|이|가)?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)(?![\d,])\s*(만)?\s*(?:메소|원)?(?!\s*개)")
_TRACE_K = re.compile(r"주흔\s*1,?000\s*개\s*(?:당|에)\s*(\d+(?:\.\d+)?)\s*(만)?")
# 프리셋: '장비 프리셋 2', '2번 프리셋', '하이퍼 3번', '어빌 프리셋 1' — 종류를 안 말하면 장비. '지금 낀 세팅'은 적용 중인 프리셋
_PRESET = re.compile(r"(장비|하이퍼|어빌(?:리티)?)?\s*프리셋\s*([123])(?!\d)|([123])\s*번\s*(장비|하이퍼|어빌(?:리티)?)?\s*프리셋"
                     r"|(하이퍼|어빌(?:리티)?)\s*([123])\s*번")
_ACTIVE = re.compile(r"(?:지금|현재)\s*(?:낀|끼고\s*있는|쓰는|착용한|착용\s*중인|사용\s*중인|적용된|적용\s*중인)\s*(?:세팅|프리셋|장비)")
# 목표 전투력: '전투력 1억 5000(만)', '1억 5천이 목표' — 억 뒤의 만 없는 숫자는 만 단위(전투력은 그렇게 부른다).
# 메소 예산 뜻이 있으면(budget_of) 전투력으로 읽지 않는다
_POWER_NUM = r"(\d+(?:\.\d+)?)\s*억\s*(?:(\d+)\s*(천만|천|만)?)?|(\d+)\s*(천만|만)"
# 목표는 목표·찍·까지 같은 말이 있어야 한다 — '지금 전투력 1억 2000'은 목표가 아니라 지금 값(2026-12-06: 넥슨 스탯창 전투력은
# 지금 낀 프리셋 값이라 계산 기준인 보스 세팅과 다를 수 있다 — 사용자가 말한 지금 전투력이 있으면 그걸 쓴다)
_CUE = r"\s*(?:이|가|을|를|정도)?\s*(?:까지|목표|찍|만들|달성|넘기|넘게)"
# '전투력' 바로 뒤 숫자에만 붙는 말 — 2026-12-09 사용자: '전투력 1억 5000되려면 어떻게 해야해'를 목표로 못 읽어 AI가 계산을 못 했다.
# '지금 전투력 1억 2000 되는데'는 목표가 아니라서 '되' 하나가 아니라 목표 뜻의 꼴만 넣는다
# '되게'(=매우)·'되면'(지금 값으로 되면 — 가정)은 목표가 아니다(2026-12-09 검토: '지금 전투력 8000만 되게 낮지?'가 목표로 읽혔다)
_GOAL_VERB = r"되려|되렴|되고\s*싶|되게\s*(?:하려면|만들)|될\s*때까지|가려|갈려|가고\s*싶|도달"   # 되려·되렴: '되렴념' 같은 오타(2026-12-09 운영)
_CUE_POWER = _CUE[:-1] + "|" + _GOAL_VERB + ")"
_POWER = re.compile(r"전투력\s*(?:목표|목표는|목표가)\s*(?:" + _POWER_NUM + r")"
                    r"|목표\s*(?:는|가)?\s*전투력\s*(?:은|는|이|가)?\s*(?:" + _POWER_NUM + r")"
                    r"|전투력\s*(?:을|를|은|는|이|가)?\s*(?:" + _POWER_NUM + r")" + _CUE_POWER +
                    r"|(?:" + _POWER_NUM + r")" + _CUE.replace("까지|", "")[:-1] + r"|되려면|가려면)")
# 환산(2026-12-09 사용자: 헥사환산으로 물어도 되게): '헥사환산 40,477'은 지금 값, '헥사환산 8만 되려면'·'목표 헥사환산 8만'은 목표.
# 환산 사이트의 점수는 사이트마다 기준이 달라 절대값으로 맞추지 않는다 — 지금 값에서 실딜 비율로 바꾼다(agent/tools.py hwansan_after)
# 숫자: '4만 477'·'5.5만', '40,477'·'40477', 그리고 만을 뺀 '5.5'(2026-12-09 운영: '환산 5.5가려면'을 못 읽어 AI가 '측정값 없음'이라 했다)
_HW_NUM = r"(\d+(?:\.\d+)?)\s*만\s*(\d+)?|(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)"
_HW_NOT = r"(?![\d.]*\s*[%배위등])"
_HWANSAN = re.compile(r"(목표\s*(?:는|가)?\s*)?(헥사\s*환산|환산)\s*(?:주스[탯텟])?\s*(?:은|는|이|가|을|를)?\s*(?:" + _HW_NUM + r")" + _HW_NOT + r"(?:\s*(?:대|이상|넘게|컷))?"
                      r"(\s*(?:이|가|을|를|정도)?\s*(?:까지|목표|찍|만들|달성|넘기|넘게|맞추|맞출|" + _GOAL_VERB + r"))?")
_HW_GOAL = re.compile(r"[^.?!\n0-9]{0,12}?(?:" + _HW_NUM + r")" + _HW_NOT + r"(?:\s*(?:대|이상|컷))?\s*(?:이|가|을|를|정도)?\s*(?:까지|목표|찍|달성|넘기|넘게|맞추|맞출|" + _GOAL_VERB + ")")
_POWER_NOW = re.compile(r"(?:지금|현재|내|제)\s*전투력\s*(?:은|는|이|가)?\s*(?:" + _POWER_NUM + r")")
_KIND = {"장비": "equipment", "하이퍼": "hyper", "어빌": "ability", "어빌리티": "ability", None: "equipment"}
_KIND_KO = {"equipment": "장비", "hyper": "하이퍼", "ability": "어빌리티"}
_DIFFS = ("이지", "노멀", "하드", "카오스", "익스트림")
_ALIAS = {"검마": "검은 마법사", "진힐라": "진 힐라", "검밑": None}   # 흔한 줄임말(None = 보스가 아니다)


@dataclasses.dataclass
class Conditions:
    character: str | None = None
    budget: int | None = None
    budget_said: str | None = None          # 사용자가 쓴 그대로(예: '50억')
    boss_id: str | None = None
    boss_label: str | None = None
    boss_defense: float | None = None
    erda: int | None = None                 # 가진 솔 에르다 개수
    cubes: dict = dataclasses.field(default_factory=dict)    # 가진 교환 불가 큐브 {'골드': 300, ...}
    fragment_price: float | None = None     # 솔 에르다 조각 1개 메소
    trace_price: float | None = None        # 주문의 흔적 1개 메소
    preset: dict = dataclasses.field(default_factory=dict)   # {'equipment': 2, 'hyper': 3, ...} 사용자가 고른 프리셋
    active_preset: bool = False             # '지금 낀 세팅' — 적용 중인 프리셋으로
    power_target: int | None = None         # 목표 전투력
    power_said: str | None = None
    power_now: int | None = None            # 사용자가 말한 지금 전투력(넥슨 스탯창 값보다 먼저 쓴다)
    power_now_said: str | None = None
    hwansan_now: dict = dataclasses.field(default_factory=dict)   # {'헥사환산': 40477, '환산': 48773} 사용자가 말한 지금 환산(사이트 값)
    hwansan_target: tuple | None = None    # ('헥사환산', 80000) 목표 환산
    boss_cuts: list = dataclasses.field(default_factory=list)     # 마지막 글이 솔플 컷을 물은 보스들(boss_cuts.asked)
    level_said: int | None = None           # 사용자가 말한 캐릭터 레벨('281레벨') — 보스 컷의 레벨 보정에 쓴다
    cut_hwansan: tuple | None = None        # 그 글에서 '환산 6만이면'처럼 가정으로 말한 (종류, 값)
    ambiguous: str | None = None            # 정하지 못한 조건 — 모델이 사용자에게 묻는다
    ambiguous_last: bool = False            # 그 조건이 마지막 사용자 글에서 생겼는지(그때는 모델을 부르지 않고 바로 묻는다)
    pending_boss: str | None = None         # 정하지 못한 보스 이름 — 다음 글의 '2페'·'하드'만으로 정한다

    def line(self) -> str:
        """모델에게 주는 한 줄: 질문마다 달라지는 사실은 프롬프트가 아니라 여기서."""
        parts = [f"조회한 캐릭터: {self.character} — 캐릭터 도구의 name에 이 이름을 쓴다." if self.character else
                 "조회한 캐릭터: 없음 — 캐릭터 도구는 닉네임이 필요하다. 사용자가 닉네임을 말하지 않았으면 먼저 닉네임을 받는다."]
        said = []
        if self.budget is not None:
            said.append(f"가진 메소 {self.budget_said}(budget={self.budget})")
        if self.boss_defense is not None:
            said.append(f"보스 {self.boss_label}(방어율 {self.boss_defense:g}%{', 요구 포스 포함' if self.boss_id else ''})")
        if self.erda is not None:
            said.append(f"가진 솔 에르다 {self.erda}개(erda={self.erda} — HEXA 코어는 그 개수 안에서)")
        if self.cubes:
            said.append("가진 큐브 " + "·".join(f"{n} {c}개" for n, c in self.cubes.items()) + "(계획 도구가 등급 올리기에 먼저 쓴다 — owned_used가 쓴 평균 개수)")
        if self.fragment_price is not None:
            said.append(f"솔 에르다 조각 1개 {self.fragment_price / 1e4:g}만 메소(fragment_price={int(self.fragment_price)})")
        if self.power_target is not None:
            said.append(f"목표 전투력 {self.power_said}(target_roadmap의 target_power={self.power_target})")
        if self.power_now is not None:
            said.append(f"지금 전투력 {self.power_now_said}(목표 전투력 계산의 기준)")
        if self.hwansan_now:
            said.append("지금 " + "·".join(f"{k} {v:,}" for k, v in self.hwansan_now.items()) + "(사용자가 말한 환산 사이트 값 — 계획 결과에 그 단위로 붙는다)")
        if self.hwansan_target:
            said.append(f"목표 {self.hwansan_target[0]} {self.hwansan_target[1]:,}(target_roadmap의 target_hwansan={self.hwansan_target[1]})")
        if self.boss_cuts:
            said.append("솔플 컷을 물은 보스 " + "·".join(boss_cuts.label(b) for b in self.boss_cuts[:6]) + "(boss_cut 도구가 컷과 모자란 환산을 준다)")
        if self.trace_price is not None:
            said.append(f"주문의 흔적 1개 {self.trace_price:g}메소(trace_price={self.trace_price:g})")
        if self.active_preset:
            said.append("프리셋은 지금 적용 중인 것으로(캐릭터 도구가 그 프리셋만 계산한다)")
        elif self.preset:
            said.append("프리셋 " + " · ".join(f"{_KIND_KO[k]} {v}번" for k, v in self.preset.items()) + "(캐릭터 도구가 그 프리셋으로만 계산한다)")
        if said:
            parts.append("대화 조건(사용자가 말한 값 — 도구 인자는 비워 두면 이 값으로 채워진다): " + " · ".join(said) + ".")
        if self.ambiguous:
            parts.append(f"정하지 못한 조건: {self.ambiguous} — 답하기 전에 사용자에게 물어본다.")
        return "\n".join(parts)


def _amount(m) -> int | None:
    jo, eok, man = m.group(1), m.group(2), m.group(3)
    if not (jo or eok):
        return None                          # '만'만 있으면 메소 예산으로 보지 않는다(너무 작다)
    return int(round(float(jo or 0) * 1e12 + float(eok or 0) * 1e8 + int(man or 0) * 1e4))


def budget_of(text: str) -> tuple[int, str] | None:
    """사용자 글에서 '가진 메소'로 말한 금액(마지막 것). 금액 앞뒤에 예산 뜻의 말이 있을 때만."""
    found = None
    for m in _AMOUNT.finditer(text):
        value = _amount(m)
        if value is None:
            continue
        if _HAVE_AFTER.match(text[m.end():m.end() + 12]) or _HAVE_BEFORE.search(text[max(0, m.start() - 10):m.start()]):
            found = (value, m.group(0).strip())
    return found


def _power_value(groups) -> int | None:
    eok, rest, unit, man, man_unit = groups
    if eok:
        tail = int(rest or 0) * {"천만": 10**7, "천": 10**7, "만": 10**4, None: 10**4}[unit]   # '1억 5천' = 1억 5천만
        return int(round(float(eok) * 1e8)) + tail
    return int(man) * {"천만": 10**7, "만": 10**4}[man_unit]


def power_of(text: str) -> tuple[int, str] | None:
    """사용자 글의 목표 전투력(마지막 것). 메소 예산으로 읽힌 금액이면 전투력이 아니다."""
    found = None
    for m in _POWER.finditer(text):
        g = m.groups()
        value = _power_value(next(g[i:i + 5] for i in range(0, len(g), 5) if any(g[i:i + 5])))
        if value and value >= 10**6:
            span = m.group(0)
            if budget_of(span + text[m.end():m.end() + 12]) and "전투력" not in span:
                continue
            found = (value, _power_said(value))
    return found


def _power_said(value: int) -> str:
    eok, man = value // 10**8, value % 10**8 // 10**4
    return " ".join(p for p in (f"{eok}억" if eok else "", f"{man}만" if man else "") if p)


def _hw_value(wan, rest, plain, goal: bool) -> int:
    """환산 숫자 → 점수. 만을 뺀 소수('5.5')는 만 단위, 만을 뺀 작은 정수('6 가려면')는 목표일 때만 만 단위로 읽는다."""
    if wan:
        return round(float(wan) * 10**4) + int(rest or 0)
    value = float(plain.replace(",", ""))
    if value < 100 and ("." in plain or goal):
        return round(value * 10**4)
    return int(value)


def hwansan_of(text: str, hypothetical: bool = False) -> list[tuple[str, int, bool]]:
    """사용자 글의 환산 값들: (종류 '헥사환산'|'환산', 값, 목표인지). 1000 미만은 환산 점수가 아니다(퍼센트·배수 따위).
    hypothetical=True면 '환산 6만이면'처럼 가정으로 말한 값도 돌려준다(보스 컷 질문이 그 값을 쓴다)."""
    out = []
    # 줄임말·천 단위(2026-12-09 페르소나 점검): '헥환 6만', '5만5천' → '헥사환산 6만', '5만5000'
    text = re.sub(r"(만\s*\d)\s*천", r"\g<1>000", text.replace("헥환", "헥사환산"))
    for m in _HWANSAN.finditer(text):
        kind = "헥사환산" if "헥사" in m.group(2) else "환산"
        goal = bool(m.group(1) or m.group(6))
        value = _hw_value(m.group(3), m.group(4), m.group(5), goal)
        # '환산 6만이면 익스우 가능해?'·'환산 7만컷이 뭐야' — 가정·기준을 묻는 말이지 내 지금 값이 아니다
        if not goal and not hypothetical and (m.group(0).rstrip().endswith("컷") or re.match(r"\s*(?:정도)?\s*(?:이면|면|이라면|라면)", text[m.end():])):
            continue
        if value >= 1000:
            out.append((kind, value, goal))
        # '헥사환산 40477인데 6만까지 가려면' — 환산 값 뒤에 이어지는 목표 숫자(환산이라는 말 없이)는 같은 종류의 목표
        if not m.group(6):
            g = _HW_GOAL.match(text, m.end())
            if g and "환산" not in g.group(0):   # 사이에 '환산'이 또 나오면 그건 finditer가 따로 읽는다
                v = _hw_value(g.group(1), g.group(2), g.group(3), True)
                if v >= 1000:
                    out.append((kind, v, True))
    return out


def power_now_of(text: str) -> tuple[int, str] | None:
    """사용자가 말한 지금 전투력('지금 전투력 1억 2000') — 마지막 것."""
    found = None
    for m in _POWER_NOW.finditer(text):
        value = _power_value(m.groups())
        if value and value >= 10**6:
            found = (value, _power_said(value))
    return found


def _names(b: dict) -> list[str]:
    """보스를 부르는 이름: 전체 이름, 띄어쓰기 없앤 것, 마지막 낱말('선택받은 세렌' → '세렌')."""
    full = b["name"]
    out = {full, full.replace(" ", ""), full.split()[-1]}
    return sorted(out, key=len, reverse=True)


def boss_of(text: str) -> tuple[dict | None, str | None]:
    """(조건, 정하지 못한 이유). 조건 = {'id'|None, 'label', 'defense'} — 사용자 글의 마지막 보스 언급."""
    for short, full in _ALIAS.items():
        if full:
            text = text.replace(short, full)
    explicit = None
    for m in _DEFENSE.finditer(text):
        explicit = (m.start(), float(m.group(1) or m.group(2)))
    named, at = [], -1
    for b in boss_list():
        for n in _names(b):
            i = text.rfind(n)
            if i < 0:
                continue
            if i > at:
                named, at = [b], i
            elif i == at and b not in named:
                named.append(b)
            break
    if explicit and explicit[0] >= at:
        return {"id": None, "label": f"방어율 {explicit[1]:g}%", "defense": explicit[1]}, None
    if not named:
        return None, None
    tail = text[at:at + 30]
    diff = next((d for d in _DIFFS if d in tail), None)
    phase = re.search(r"([12])\s*페", tail)
    rows = [b for b in named if (diff is None or b["difficulty"] == diff)
            and (phase is None or b.get("phase", "").startswith(phase.group(1)))] or named
    name = rows[0]["name"]
    if len(rows) == 1:
        b = rows[0]
        label = " ".join(x for x in (b["name"], b["difficulty"], b.get("phase")) if x)
        return {"id": b["id"], "label": label, "defense": float(b["defense"])}, None
    defenses = sorted({float(b["defense"]) for b in rows})
    if len(defenses) == 1:
        label = name + (f" {diff}" if diff else "")
        return {"id": None, "label": label, "defense": defenses[0]}, None
    options = ", ".join(" ".join(x for x in (b["difficulty"], b.get("phase")) if x) + f" {b['defense']:g}%" for b in rows)
    return None, f"{name}{_topic(name)} 난이도·페이즈마다 방어율이 달라요({options})"


# 되물은 '지금 환산' 답: 글 머리의 맨숫자('40528이고 방어율은 380이야', '48,773 정도야') — 금액·퍼센트·개수·레벨은 아니다
_BARE_NOW = re.compile(r"^\s*(?:지금|현재)?\s*(?:은|는)?\s*(\d{1,3}(?:,\d{3})+|\d{4,6})(?![\d,.])\s*(?!억|조|만|천|%|퍼|배|개|렙|레벨|성|메소|원|번|일|년|월|시|분)")


def _topic(word: str) -> str:
    """은/는: 마지막 글자에 받침이 있으면 '은'."""
    last = word[-1]
    return "은" if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 else "는"


def said_amounts(texts: list[str]) -> set[int]:
    """사용자 글에 나온 모든 억·조 금액(메소) — 모델이 넣은 budget이 사용자가 말한 금액인지 볼 때."""
    return {v for t in texts for m in _AMOUNT.finditer(t) if (v := _amount(m)) is not None}


def read(messages: list[dict]) -> Conditions:
    """사용자 메시지만 순서대로 읽어 조건을 만든다 — 뒤에 말한 값이 앞의 값을 바꾼다."""
    c = Conditions()
    for msg in messages:
        if msg.get("role") != "user" or not isinstance(msg.get("content"), str):
            continue
        text = msg["content"]
        names = _LOOKED_UP.findall(text)
        if names:
            c.character = names[-1].strip()
        body = _LOOKED_UP.sub("", text)
        have = budget_of(body)
        if have:
            c.budget, c.budget_said = have
        power = power_of(body)
        if power:
            c.power_target, c.power_said = power
        now = power_now_of(body)
        if now:
            c.power_now, c.power_now_said = now
        asked_kind = c.hwansan_target[0] if c.hwansan_target and c.hwansan_target[0] not in c.hwansan_now else None
        said = hwansan_of(body)
        for kind, value, goal in said:
            if goal:
                c.hwansan_target = (kind, value)
            else:
                c.hwansan_now[kind] = value
        bare = _BARE_NOW.match(body) if asked_kind and not said else None
        if bare and (v := int(bare.group(1).replace(",", ""))) >= 1000 and v != c.hwansan_target[1]:
            c.hwansan_now[asked_kind] = v                           # 목표만 말한 뒤 '지금 값'을 물으면 숫자만 답한다 — 그 종류의 지금 값
        c.level_said = boss_cuts.level_of(body) or c.level_said
        c.boss_cuts = boss_cuts.asked(body)                        # 컷 질문은 그 글에서만 — 다음 글까지 끌고 가지 않는다
        supposed = [h for h in hwansan_of(body, hypothetical=True) if not h[2]]
        c.cut_hwansan = supposed[-1][:2] if c.boss_cuts and supposed else None
        if len(c.boss_cuts) == 1 and boss_cuts.WANTS.search(body) and not any(h[2] for h in hwansan_of(body)):
            c.hwansan_target = ("헥사환산", boss_cuts.compare(c.boss_cuts[0], None, c.level_said)["cut"])   # '노말 칼로스 솔플하려면' = 그 컷이 목표 헥사환산
        for m in _ERDA.finditer(body):
            c.erda = int(m.group(1))
        for m in _CUBE.finditer(body):
            c.cubes[m.group(1)] = int(m.group(2).replace(",", ""))
        for m in _FRAGMENT.finditer(body):
            c.fragment_price = float(m.group(1)) * 1e4
        for m in _TRACE.finditer(body):
            c.trace_price = float(m.group(1).replace(",", "")) * (1e4 if m.group(2) else 1)
        for m in _TRACE_K.finditer(body):
            c.trace_price = float(m.group(1)) * (1e4 if m.group(2) else 1) / 1000
        for m in _PRESET.finditer(body):
            kind, n = (m.group(1), m.group(2)) if m.group(2) else (m.group(4), m.group(3)) if m.group(3) else (m.group(5), m.group(6))
            c.preset[_KIND[kind]] = int(n)
            c.active_preset = False
        if _ACTIVE.search(body):
            c.active_preset, c.preset = True, {}
        b, why = boss_of(boss_cuts.expand(body))                    # '검마'·'노말' 같은 줄임말도 보스 목록의 이름으로
        if why and c.boss_cuts:
            why = None                                              # 컷 질문은 방어율이 필요 없다 — 페이즈를 되묻지 않는다
        if not b and not why and c.pending_boss and (re.search(r"[12]\s*페", body) or any(d in body for d in _DIFFS)):
            b, why = boss_of(c.pending_boss + " " + body)          # '2페'·'하드'만 답해도 앞에서 물은 보스로 정한다
        c.ambiguous_last = False
        if b:
            c.boss_id, c.boss_label, c.boss_defense = b["id"], b["label"], b["defense"]
            c.ambiguous, c.pending_boss = None, None
        elif why:
            c.ambiguous, c.ambiguous_last = why, True
            name = why.split(" 난이도")[0][:-1]                     # '감시자 칼로스는 …' → '감시자 칼로스'
            diff = next((d for d in _DIFFS if d in body), None)      # 처음 글의 난이도는 남긴다('칼로스 노멀' → '2페')
            c.pending_boss = name + (f" {diff}" if diff else "")
    return c


def ask(c: Conditions) -> str | None:
    """마지막 글에서 정하지 못한 조건이 생겼으면 모델을 부르지 않고 바로 물을 문장(2026-12-05: 조건 확인 단계)."""
    if not (c.ambiguous and c.ambiguous_last):
        return None
    return f"{c.ambiguous}. 어느 쪽 기준으로 볼까요? (예: '2페', '하드')"
