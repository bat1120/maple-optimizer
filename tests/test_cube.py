import math

import pytest

from engine.enhance.cube import CubeTable, cubes_needed, lines_at_least, stat_sum_at_least, success_probability, \
    tier_up_tries

T = CubeTable.load("레전드리/무기/200")


def test_line_probabilities_are_normalized():
    for line in T.lines:
        assert sum(p for _, p in line) == pytest.approx(1.0)


def test_three_boss_lines_equals_product_of_line_probabilities():
    def boss_p(line):
        return sum(p for opt, p in line if any(l.key == "BOSS" for l in opt))
    expected = math.prod(boss_p(line) for line in T.lines)
    assert success_probability(T, lines_at_least("BOSS", 3)) == pytest.approx(expected)


def test_stat_sum_predicate():
    assert success_probability(T, stat_sum_at_least("MATK", True, 0)) == pytest.approx(1.0)
    assert success_probability(T, stat_sum_at_least("MATK", True, 37)) == 0.0  # 12+12+12=36이 최대


def test_cubes_needed_geometric():
    d = cubes_needed(0.1)
    assert d.mean == pytest.approx(10)
    assert d.median == math.ceil(math.log(0.5) / math.log(0.9))


def test_tier_up_with_ceiling():
    p, n = 0.035, 42
    expected = sum(k * p * (1 - p) ** (k - 1) for k in range(1, n)) + n * (1 - p) ** (n - 1)
    d = tier_up_tries(p, n)
    assert d.mean == pytest.approx(expected) and d.p90 <= n


def test_unknown_table_is_error():
    with pytest.raises(KeyError):
        CubeTable.load("에픽/모자/100")


def test_other_parts_use_official_part_tables():
    """2026-12-03 화면 평가 31회차: 계산기가 무기 200제만 됐다. 부위·구간 표(cube_tables.json, 같은 공식 확률 페이지)를 읽는다."""
    from engine.enhance.cube import CubeTable, band_of, lines_at_least, success_probability, table_lines
    from engine.enhance import cube as cube_mod
    # 무기 200은 두 표가 줄마다 같다(같은 출처) — 새 경로가 기존 숫자를 바꾸지 않는다
    assert table_lines("레전드리/무기/200") == cube_mod._PARTS["레전드리"]["무기"]["200"]
    gloves = CubeTable.load("레전드리/장갑/200")
    assert len(gloves.lines) == 3
    assert success_probability(gloves, lines_at_least("CD", 1)) > 0     # 장갑엔 크리티컬 데미지 줄이 있다
    assert success_probability(gloves, lines_at_least("BOSS", 1)) == 0  # 보공은 무기류에만
    assert band_of(200) == "200" and band_of(201) == "250"
    for bad in ("레전드리/벨트/250", "레전드리/없는부위/200", "없는표"):
        with pytest.raises(KeyError):
            CubeTable.load(bad)

