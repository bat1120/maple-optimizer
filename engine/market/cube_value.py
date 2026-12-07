"""메소 재설정(큐브) 기대 비용: 지금 등급에서 목표 등급까지 올리고(천장 포함), 목표 등급에서 원하는 줄이 나올 때까지.

- 윗잠: engine/data/cube_black.json (메소 재설정 = 블랙 큐브, 등급 상승 확률·천장)
- 에디: engine/data/cube_additional_cost.json (메소 재설정 = 화이트 에디셔널 큐브)
- 등급이 오를 때는 줄이 새로 굴려지므로, 목표 등급 도달 후의 재설정 횟수만 성공 확률로 나눈다.
"""
import functools
import json
import pathlib

from engine.enhance.cube import tier_up_tries

GRADE_ORDER = ("레어", "에픽", "유니크", "레전드리")
_DATA = pathlib.Path(__file__).resolve().parents[1] / "data"
_FILES = {"잠재": "cube_black.json", "에디": "cube_additional_cost.json"}


@functools.lru_cache(maxsize=2)
def _data(kind: str) -> dict:
    return json.loads((_DATA / _FILES[kind]).read_text(encoding="utf-8"))


def reset_cost_for(kind: str, level: int, grade: str) -> int:
    costs = _data(kind)["meso_cost"]
    bracket = max(int(k) for k in costs if int(k) <= level)
    return costs[str(bracket)][grade]


def expected_cost(kind: str, level: int, current_grade: str | None, target_grade: str, p_success: float,
                  miracle: bool = False) -> float | None:
    """평균 메소. 목표 등급이 지금보다 낮거나 잠재가 없으면(None) 큐브로는 갈 수 없다.
    miracle: 미라클 타임(등급 상승 확률 2배, 천장은 그대로)."""
    if current_grade not in GRADE_ORDER or p_success <= 0:
        return None
    cur, tgt = GRADE_ORDER.index(current_grade), GRADE_ORDER.index(target_grade)
    if tgt < cur:
        return None
    cost = 0.0
    for g in GRADE_ORDER[cur:tgt]:
        p, ceiling = _data(kind)["tier_up"][g]
        cost += tier_up_tries(min(1.0, p * 2) if miracle else p, ceiling).mean * reset_cost_for(kind, level, g)
    # 등급이 오르는 그 한 번도 목표 등급 표에서 줄을 뽑는다 — 이미 성공 기회 1회(2026-10-11)
    tries = 1 / p_success - (1 if tgt > cur else 0)
    return cost + reset_cost_for(kind, level, target_grade) * tries


# 가진 교환 불가 큐브(2026-12-07 사용자: '교불이라 가진 개수만 적고 없으면 그냥 메소로 돌리는 값으로'). 등급 상승 확률은 넥슨 공식 확률 안내
# (2026-12-07 조회): 골드 = 명장의 큐브 표(maplestory.nexon.com/Guide/OtherProbability/cube/artisan), 실버 = 장인의 큐브 표(.../cube/master),
# 브론즈 에디셔널 = 수상한 에디셔널 큐브 표(.../cube/strangeAddi). 세 쪽 모두 천장 안내가 없어 천장 없이 센다. 실버를 먼저 쓴다(골드는 유니크→레전드리에 남긴다)
OWNED_CUBES = {
    "실버": ("잠재", {"레어": 0.047619, "에픽": 0.011858}),
    "골드": ("잠재", {"레어": 0.079994, "에픽": 0.016959, "유니크": 0.001996}),
    "브론즈": ("에디", {"레어": 0.004}),
}
OWNED_MAX_LEVEL = 249  # 에테르넬(250제)에는 못 쓴다(2026-12-07 사용자 — 공식 이름에도 '메멘토 … (200제)'가 따로 있다)


def expected_cost_owned(kind: str, level: int, current_grade: str | None, target_grade: str, p_success: float,
                        owned: dict | None = None, miracle: bool = False) -> tuple[float | None, dict]:
    """expected_cost와 같은 평균 메소인데, 등급 올리기에 가진 큐브(owned: 이름 → 남은 개수)를 먼저 쓴다.
    등급마다 가진 큐브 n개로 오를 확률 1 − (1−p)^n, 그 안에서 쓰는 평균 개수 (1 − (1−p)^n)/p. 다 써도 못 오르면 그 등급을 메소 재설정
    (천장 포함 평균)으로 처음부터 올린다(가진 큐브는 메소 재설정 천장에 안 쌓인다). 줄 맞추기는 메소 재설정 그대로.
    돌려주는 것: (평균 메소, 이름 → 평균 사용 개수)."""
    used: dict = {}
    if not owned or level > OWNED_MAX_LEVEL or current_grade not in GRADE_ORDER or p_success <= 0:
        return expected_cost(kind, level, current_grade, target_grade, p_success, miracle), used
    cur, tgt = GRADE_ORDER.index(current_grade), GRADE_ORDER.index(target_grade)
    if tgt < cur:
        return None, used
    cost = 0.0
    for g in GRADE_ORDER[cur:tgt]:
        fail = 1.0
        for name, (k, rates) in OWNED_CUBES.items():
            left = (owned.get(name) or 0) - used.get(name, 0.0)
            if k != kind or g not in rates or left <= 0:
                continue
            p = min(1.0, rates[g] * 2) if miracle else rates[g]
            miss = (1 - p) ** left
            used[name] = used.get(name, 0.0) + fail * (1 - miss) / p
            fail *= miss
        p, ceiling = _data(kind)["tier_up"][g]
        cost += fail * tier_up_tries(min(1.0, p * 2) if miracle else p, ceiling).mean * reset_cost_for(kind, level, g)
    tries = 1 / p_success - (1 if tgt > cur else 0)
    return cost + reset_cost_for(kind, level, target_grade) * tries, used
