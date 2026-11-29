import pytest

from nexon.client import NexonError, RateLimited
from tools.collect_skill_shares import Budget, OutOfBudget, collect, merge_job, rank_classes


def test_fewer_samples_do_not_overwrite():
    data = {"jobs": {"렌": {"samples": 6, "shares": {"a": 1.0}}}}
    assert merge_job(data, "렌", {"samples": 1, "shares": {"b": 1.0}}) is False
    assert data["jobs"]["렌"]["samples"] == 6


def test_new_or_larger_sample_replaces():
    data = {"jobs": {"렌": {"samples": 3, "shares": {}}}}
    assert merge_job(data, "렌", {"samples": 3, "shares": {"x": 1.0}}) is True
    assert merge_job(data, "히어로", {"samples": 2, "shares": {}}) is True
    assert data["jobs"]["렌"]["shares"] == {"x": 1.0} and "히어로" in data["jobs"]


class _Client:
    """랭킹은 주고, n번째 캐릭터 조회부터 err를 던지는 가짜 클라이언트."""
    def __init__(self, err, after=0):
        self.err, self.after, self.calls = err, after, 0

    def _request(self, path, params):
        if path == "ranking/overall":
            return {"ranking": [{"character_name": f"c{i}", "class_name": "히어로"} for i in range(20)]}
        self.calls += 1
        if self.calls > self.after:
            raise self.err
        return {"replay_list": []}

    def get_ocid(self, name):
        return name


def test_rate_limit_stops_collection_instead_of_reading_as_no_record():
    """호출 한도(429)를 '연무장 기록 없음'으로 삼키면 한도에 걸린 채 남은 캐릭터를 끝까지 부른다(2026-11-27 운영 키로 실제 발생)."""
    c = _Client(RateLimited("OPENAPI00007", "Please try again later", 429), after=2)
    with pytest.raises(RateLimited):
        collect(c, "히어로", 3, "2026-11-26")
    assert c.calls == 3                                   # 걸린 그 호출에서 멈췄다
    c = _Client(NexonError("OPENAPI00004", "no record", 400))
    assert collect(c, "히어로", 3, "2026-11-26") is None   # 기록이 없는 것은 전처럼 건너뛴다


def test_rank_class_candidates_try_the_job_group_first():
    """시그너스·레지스탕스·데몬은 랭킹 class의 직업군 이름이 따로라, 그 후보를 먼저 묻고 전의 후보도 그대로 둔다."""
    assert rank_classes("소울마스터")[:2] == ["기사단-소울마스터", "전사-소울마스터"]
    assert rank_classes("데몬어벤져")[0] == "레지스탕스-데몬어벤져" and rank_classes("블래스터")[0] == "레지스탕스-블래스터"
    assert rank_classes("제로")[0] == "초월자-제로" and rank_classes("키네시스")[0] == "프렌즈 월드-키네시스"
    assert rank_classes("히어로") == ["전사-히어로", "히어로-히어로", "히어로-전체 전직"]


class _Full:
    """연무장 기록과 HEXA 코어 레벨까지 주는 가짜 클라이언트 — 캐릭터 i의 코어 레벨은 10 + i."""
    def __init__(self):
        self.paths = []

    def _request(self, path, params):
        self.paths.append(path)
        if path == "ranking/overall":
            return {"ranking": [{"character_name": f"c{i}", "class_name": "히어로"} for i in range(20)]}
        if path == "battle-practice/replay-id":
            return {"replay_list": [{"replay_id": params["ocid"], "period_no": 1, "register_date": "2026-11-20T00:00"}]}
        if path == "battle-practice/result":
            return {"skill_statistic": [{"skill_name": "레이징 블로우 VI", "damage_percent": "40"}]}
        if path == "character/hexamatrix":
            n = int(params["ocid"][1:])
            return {"character_hexa_core_equipment": [{"hexa_core_name": "스피릿 칼리버", "hexa_core_level": 10 + n}]}
        raise AssertionError(path)

    def get_ocid(self, name):
        return name


def test_collect_stores_the_rankers_core_levels_and_stops_at_the_call_budget():
    """2026-11-29: 랭커의 코어 레벨을 같이 받아 둔다(지분을 다른 코어 레벨로 환산하는 기준 — 없으면 30레벨로 본다).
    호출 상한을 넘기면 멈춘다(운영과 같은 키라 하루에 쓸 만큼만)."""
    r = collect(_Full(), "히어로", 3, "2026-11-28")
    assert r["samples"] == 3 and r["level_samples"] == 3 and r["core_levels"] == {"스피릿 칼리버": 11}   # 10·11·12의 중앙값
    c = _Full()
    b = Budget(c, 5)
    with pytest.raises(OutOfBudget):
        collect(c, "히어로", 3, "2026-11-28")
    assert b.used == 5 and len(c.paths) == 5


def test_a_mixed_overall_ranking_is_not_taken_for_the_jobs_ranking():
    """틀린 class를 주면 넥슨은 전체 랭킹(여러 직업 200명)을 준다 — 그 안의 두세 명으로 끝내지 않고 다음 후보를 본다(2026-11-29 실제 발생)."""
    from tools.collect_skill_shares import _rank

    class C:
        def __init__(self):
            self.asked = []

        def _request(self, path, params):
            self.asked.append(params["class"])
            if params["class"] == "초월자-제로":
                return {"ranking": [{"character_name": f"z{i}", "class_name": "초월자", "sub_class_name": "제로"} for i in range(200)]}
            return {"ranking": [{"character_name": f"m{i}", "class_name": "마법사", "sub_class_name": "비숍"} for i in range(198)]
                    + [{"character_name": "a", "class_name": "초월자", "sub_class_name": "제로"}] * 2}

    c = C()
    assert len(_rank(c, "제로", "2026-11-28")) == 200 and c.asked == ["초월자-제로"]
    c = C()
    assert len(_rank(c, "히어로", "2026-11-28")) == 0 and len(c.asked) == 3     # 섞인 목록뿐이고 그 안에 히어로가 없다


def test_daily_plan_takes_missing_jobs_first_then_jobs_without_core_levels_and_waits_a_week_to_retry():
    """하루 자동 수집(2026-11-29): 없는 직업 → 코어 레벨 없이 받아 둔 직업 순서. 최근 7일 안에 시도한 직업은 다시 부르지 않는다."""
    import datetime as dt

    from tools.collect_daily import plan, valid
    jobs = {"히어로": {"samples": 3}, "제로": {"samples": 5, "core_levels": {"x": 30}}}
    today = dt.date(2026, 11, 30)
    names = ["히어로", "제로", "카인", "팬텀"]
    assert plan(jobs, {}, today, names) == ["카인", "팬텀", "히어로"]
    assert plan(jobs, {"카인": "2026-11-29", "히어로": "2026-11-20"}, today, names) == ["팬텀", "히어로"]
    assert plan(jobs, {"카인": "2026-11-23"}, today, names)[0] == "카인"                 # 7일이 지나면 다시
    assert valid({"samples": 3, "shares": {"a": 60.0, "b": 39.0}})
    assert not valid({"samples": 3, "shares": {"a": 20.0}}) and not valid({"samples": 0, "shares": {"a": 100.0}})


def test_a_result_with_core_levels_replaces_an_older_one_without_them():
    data = {"jobs": {"히어로": {"samples": 3, "shares": {"a": 100.0}}}}
    assert merge_job(data, "히어로", {"samples": 2, "shares": {"a": 100.0}, "core_levels": {"x": 30}})   # 2명이지만 코어 레벨이 있다
    data = {"jobs": {"히어로": {"samples": 6, "shares": {"a": 100.0}}}}
    assert not merge_job(data, "히어로", {"samples": 2, "shares": {"a": 100.0}, "core_levels": {"x": 30}})  # 절반 밑으로는 안 바꾼다
    data = {"jobs": {"히어로": {"samples": 5, "shares": {"a": 100.0}, "core_levels": {"x": 30}}}}
    assert not merge_job(data, "히어로", {"samples": 4, "shares": {"a": 100.0}, "core_levels": {"x": 30}})  # 이미 있으면 전 규칙 그대로


def test_daily_collection_names_the_failed_tests_and_passes_when_pytest_passes(monkeypatch, tmp_path):
    """2026-11-29: 새로 받은 레테 기준값 때문에 테스트 하나가 걸려 배포가 실패했다 — 올리기 전에 같은 테스트를 돌려 걸리면 올리지 않는다."""
    import subprocess

    from tools import collect_daily as d

    class R:
        def __init__(self, code, out):
            self.returncode, self.stdout = code, out
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R(0, "833 passed"))
    assert d.run_tests(tmp_path) == []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R(1, "FAILED tests/test_hexa_core.py::test_x - AssertionError: boom\n1 failed"))
    assert d.run_tests(tmp_path) == ["tests/test_hexa_core.py::test_x"]
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: R(2, "collection error"))
    assert d.run_tests(tmp_path) == ["pytest 종료 코드 2"]

    def boom(*a, **k):
        raise FileNotFoundError("uv")
    monkeypatch.setattr(subprocess, "run", boom)
    assert d.run_tests(tmp_path) == ["테스트를 돌리지 못함: FileNotFoundError"]
