"""잠재능력 재설정(블랙 큐브) 확률 (공식 확률 페이지, engine/data/cube_black.json).

한 번 돌리면 세 줄이 각자의 줄 확률표에서 독립적으로 뽑힌다(Ruling: G5 계획).
목표 달성 확률 p → 필요한 횟수는 기하분포, 등급 상승은 천장이 있는 기하분포.
"""
import itertools
import json
import math
import pathlib
import random
from collections.abc import Callable
from dataclasses import dataclass

from engine.enhance.stats import Distribution
from engine.options import StatLine, parse_option

_DATA = json.loads((pathlib.Path(__file__).resolve().parent.parent / "data" / "cube_black.json").read_text(encoding="utf-8"))
# 부위·장비 레벨별 잠재 확률표(같은 공식 확률 페이지, engine/data/cube_tables.json — '레전드리/무기/200'은 위 표와 줄마다 같다).
# 계산기에서 무기 말고 다른 부위도 고르게(2026-12-03 화면 평가 31회차)
# 에디셔널도 같은 페이지의 표('에디/등급/부위/구간', 2026-12-03 화면 평가 32회차)
_TABLES = json.loads((pathlib.Path(__file__).resolve().parent.parent / "data" / "cube_tables.json").read_text(encoding="utf-8"))["tables"]


def table_lines(name: str) -> list[dict[str, float]]:
    """'등급/부위/구간'(잠재) 또는 '에디/등급/부위/구간'(에디셔널) — 구간 200 = 장비 레벨 200 이하, 250 = 201 이상
    → 줄마다 {옵션 글: 확률%}. 없으면 KeyError."""
    if name in _DATA["tables"]:
        return _DATA["tables"][name]["lines"]
    kind, rest = ("에디", name[3:]) if name.startswith("에디/") else ("잠재", name)
    grade, part, band = rest.split("/")
    return _TABLES[kind][grade][part][band]


def kind_of(name: str) -> str:
    """표 이름 → '잠재' | '에디' (재설정 비용표를 고를 때)."""
    return "에디" if name.startswith("에디/") else "잠재"


def band_of(level: int) -> str:
    return "200" if level <= 200 else "250"

Option = tuple[StatLine, ...]
Predicate = Callable[[list[Option]], bool]


@dataclass(frozen=True)
class CubeTable:
    name: str
    lines: list[list[tuple[Option, float]]]  # 줄마다 (옵션, 확률) — 확률 합 1로 정규화

    @classmethod
    def load(cls, name: str) -> "CubeTable":
        try:
            raw = table_lines(name)
        except ValueError:          # '/'로 세 조각이 아닌 이름
            raise KeyError(name) from None
        lines = []
        for line in raw:
            total = sum(line.values())
            lines.append([(tuple(parse_option(text, 200) or ()), pct / total) for text, pct in line.items()])
        return cls(name, lines)


def lines_at_least(key: str, n: int) -> Predicate:
    """% 줄만 센다: '공격력 2줄'에 고정 수치 줄(공격력 +32, 9레벨 당 STR +2)은 들어가지 않는다
    (2026-12-03 화면 평가 32회차 — 화면 옵션 이름이 '공격력%'인데 +32 줄까지 세고 있었다)."""
    return lambda options: sum(any(l.key == key and l.percent for l in opt) for opt in options) >= n


def stat_sum_at_least(key: str, percent: bool, value: float) -> Predicate:
    return lambda options: sum(l.value for opt in options for l in opt if l.key == key and l.percent == percent) >= value


def success_probability(table: CubeTable, predicate: Predicate) -> float:
    """세 줄 조합을 전부 열거한 정확한 1회 성공 확률."""
    total = 0.0
    for combo in itertools.product(*table.lines):
        if predicate([opt for opt, _ in combo]):
            total += math.prod(p for _, p in combo)
    return total


def simulate_success_rate(table: CubeTable, predicate: Predicate, trials: int, seed: int) -> float:
    rng = random.Random(seed)
    opts = [[o for o, _ in line] for line in table.lines]
    weights = [[p for _, p in line] for line in table.lines]
    hits = sum(predicate([rng.choices(opts[i], weights[i])[0] for i in range(len(opts))]) for _ in range(trials))
    return hits / trials


def _quantile_geometric(p: float, q: float) -> int:
    return 1 if p >= 1 else math.ceil(math.log(1 - q) / math.log(1 - p))


def cubes_needed(p: float) -> Distribution:
    if p <= 0:
        raise ValueError("목표 달성 확률이 0입니다")
    return Distribution(1 / p, _quantile_geometric(p, 0.5), _quantile_geometric(p, 0.75), _quantile_geometric(p, 0.9))


def tier_up_tries(p: float, ceiling: int) -> Distribution:
    """천장이 있는 등급 상승 횟수: k < 천장이면 p(1−p)^(k−1), 천장에서 나머지 전부."""
    probs = [p * (1 - p) ** (k - 1) for k in range(1, ceiling)] + [(1 - p) ** (ceiling - 1)]
    mean = sum(k * pk for k, pk in enumerate(probs, start=1))

    def q(x: float) -> int:
        acc = 0.0
        for k, pk in enumerate(probs, start=1):
            acc += pk
            if acc >= x - 1e-12:
                return k
        return ceiling

    return Distribution(mean, q(0.5), q(0.75), q(0.9))


def tier_up(grade: str) -> tuple[float, int]:
    """현재 등급 → (등급 상승 확률, 천장 횟수)."""
    p, ceiling = _DATA["tier_up"][grade]
    return p, ceiling


def reset_cost(level: int, grade: str) -> int:
    bracket = max(int(k) for k in _DATA["meso_cost"] if int(k) <= level)
    return _DATA["meso_cost"][str(bracket)][grade]
