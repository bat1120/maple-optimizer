"""한 시점의 캐릭터: API 최종 스탯 + 프리셋별 출처 StatBlock."""
from dataclasses import dataclass, field

from engine.stats.model import FinalStats, StatBlock


@dataclass(frozen=True)
class Setting:
    """장비·하이퍼스탯·어빌리티·유니온 프리셋 번호 조합. union=None이면 스냅샷에 적용 중인 유니온 프리셋."""
    equipment: int
    hyper: int
    ability: int
    union: int | None = None
    link: int | None = None  # 링크 스킬 프리셋. None이면 스냅샷에 적용 중인 프리셋


@dataclass
class Item:
    slot: str
    part: str
    name: str
    starforce: int
    stats: StatBlock
    excluded: list[str] = field(default_factory=list)  # 해석 못 한 옵션 원문 (계산 제외)
    # 잠재 교체(검색 추천)용: 윗잠 원문, 윗잠을 뺀 기본 블록, 윗잠 뒤에 더해지는 원문(에디·소울). core가 None이면 교체 불가
    potentials: list[str] = field(default_factory=list)
    core: StatBlock | None = None
    after: list[str] = field(default_factory=list)
    additional: list[str] = field(default_factory=list)  # 에디 원문(after의 앞부분)
    level: int = 0
    potential_grade: str | None = None   # 레어·에픽·유니크·레전드리
    additional_grade: str | None = None  # 착용 레벨(item_base_option.base_equipment_level). 잠재 줄 수치 구간을 정한다
    special_ring_level: int = 0  # 특수 반지 스킬 레벨(컨티뉴어스·리스트레인트 등). 0이면 특수 반지 아님. 효과는 실딜에 없다
    icon: str | None = None      # 넥슨 Open API item_icon 주소(화면 표시용, 저장하지 않는다)
    # 스타포스 강화 경로용(2026-10-07): 지금 스타포스 옵션(STR DEX INT LUK ATK MATK), 순수+주문서 공격력, 놀장 사용 여부
    sf_option: dict[str, float] = field(default_factory=dict)
    scroll_attack: dict[str, float] = field(default_factory=dict)
    amazing: bool = False
    # 화면 툴팁용(2026-10-11 디자인 심사): 게임 툴팁처럼 스탯 줄마다 합계와 출처(기본·추옵·주문서·강화·익셉셔널). 계산에는 안 쓴다
    tip_stats: list[dict] = field(default_factory=list)
    # 추옵 재설정 경로용(2026-10-11): 지금 추옵(item_add_option, (키, %여부) → 값)과 순수 공격력·마력(item_base_option)
    add_option: dict = field(default_factory=dict)
    base_attack: dict[str, float] = field(default_factory=dict)
    # 0성 템 스타포스 경로용(2026-12-04): (1~15성 스탯 칸, 16성부터 스탯 칸). 직업 장비는 1~15성이 그 직업군 두 스탯,
    # 16성부터 기본·주문서에 0이 아닌 칸. 공용 장비는 둘 다 네 스탯. 추옵에만 있는 칸은 받지 않는다.
    # 장갑 추가 공격력이 붙는 쪽 = 직업 공격 종류. 실측 검산은 tests/test_starforce_zero.py
    sf_stat_keys: tuple = ((), ())
    upgrade_slots: int = 0       # 주문서 업그레이드 칸(쓴 칸 + 남은 칸 + 복구 가능 칸). 0이면 스타포스를 못 한다고 본다
    scroll_left: int = 0         # 남은 업그레이드 칸(scroll_upgradeable_count) — 주문서 작 경로(2026-12-05)
    scroll_done: int = 0         # 이미 성공한 업그레이드(scroll_upgrade) — 방어구 4번째 성공 공/마 +1을 셀 때
    job_attack: str | None = None


@dataclass
class CharacterSnapshot:
    character_class: str
    level: int
    date: str | None
    final: FinalStats
    equipment_presets: dict[int, dict[str, Item]]  # 프리셋 번호 → 슬롯 → 아이템
    active_equipment_preset: int
    hyper_presets: dict[int, StatBlock]
    active_hyper_preset: int
    ability_presets: dict[int, StatBlock]
    active_ability_preset: int
    excluded: list[str] = field(default_factory=list)
    titles: dict[int, StatBlock] = field(default_factory=dict)  # 장비 프리셋 번호 → 칭호
    symbols: StatBlock = field(default_factory=StatBlock)        # 아케인·어센틱 심볼 (%미적용)
    union: StatBlock = field(default_factory=StatBlock)          # 유니온 공격대원 효과 (스탯은 %미적용)
    union_states: dict[int, StatBlock] = field(default_factory=dict)  # 유니온 프리셋별 효과 (union_state_stat_preset)
    union_raiders: list = field(default_factory=list)  # 공격대원 효과 문구 그대로(union_raider_stat) — 다음에 키울 공격대원 추천용
    active_union_preset: int = 0
    link_presets: dict[int, StatBlock] = field(default_factory=dict)  # 링크 스킬 프리셋 (조건 없는 효과만)
    active_link_preset: int = 0
    # 링크 스킬 프리셋별 원문(2026-12-01, 다음 레벨 추천용): {프리셋: [{"name", "level", "max", "effect", "next"}]} — 0 = 프리셋과 안 맞는 현재 목록
    link_skills: dict = field(default_factory=dict)
    profile: dict = field(default_factory=dict)  # 화면 표시용: 이름·월드·길드·캐릭터 이미지(넥슨 basic 그대로)
    # 고른 프리셋만으로 계산(2026-12-05 AI 상담 '장비 프리셋 1 기준'): {"equipment": 1, "hyper": 2, ...} — rank_settings가 이 값과 맞는
    # 조합만 본다. 프리셋 데이터는 지우지 않는다(보정 calibrate가 적용 중인 프리셋을 쓴다)
    preset_filter: dict = field(default_factory=dict)
    # HEXA 스탯 코어(2026-10-07): [{"core": 1|2|3, "grade": n, "lines": [(이름, 레벨, 메인인가), …]}] — 적용 중인 것
    hexa_stat: list = field(default_factory=list)
    hexa_cores: list = field(default_factory=list)  # HEXA 코어 레벨: [{"name", "level", "type", "skills"}]
    hexa_skills: dict = field(default_factory=dict)  # 6차 스킬 이름 → {level, effect, next, description}
    fifth_skills: dict = field(default_factory=dict)  # 5차 스킬(V 코어) 이름 → {level, effect, description} — 강화 코어 'X 강화' 포함(2026-12-05)
    hyper_passives: dict = field(default_factory=dict)  # 찍은(1레벨 이상) 하이퍼 패시브 이름 → {level, effect}
    own_shares: dict = field(default_factory=dict)   # 본인 최신 연무장 기록의 스킬별 딜 지분(%) — 없으면 비어 있다
    # 심볼 목록(2026-10-11, character/symbol-equipment): [{"name", "kind", "region", "level", "force", "growth",
    #   "require_growth", "other_effect", "stats"}] — growth는 지금 레벨에서 쌓인 성장치(필요치를 넘을 수 있다)
    symbol_items: list = field(default_factory=list)
    # 포스(2026-10-11): character/stat의 '아케인포스'·'어센틱포스'(없으면 None)와 하이퍼 프리셋별 아케인포스(stat_increase)
    # 버프 기준(2026-11-23 · 2026-12-01 고침): 과거 날짜들의 잔차에서 뽑은 기준 상태 — 늘 켜는 버프는 켜진 값, 그 밖은 평소 값(engine/stats/residual.py clean_floors).
    # 넥슨 스탯창은 접속 종료 시점 값이라 그때 켜져 있던 버프가 섞인다 — 있으면 보정이 이 값을 넘지 않게 자른다. 없으면 예전처럼 지금 스냅샷만
    floors: dict = field(default_factory=dict)
    arcane_force: int | None = None
    authentic_force: int | None = None
    hyper_force: dict = field(default_factory=dict)
    title_force: dict = field(default_factory=dict)   # 장비 프리셋 → 칭호의 {'아케인': n, '어센틱': n}(2026-12-04)

    @property
    def active_setting(self) -> Setting:
        return Setting(self.active_equipment_preset, self.active_hyper_preset, self.active_ability_preset,
                       self.active_union_preset or None, self.active_link_preset or None)
