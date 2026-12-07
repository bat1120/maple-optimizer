import datetime as dt

import pytest
from fastapi.testclient import TestClient

from helpers import bundle, pair_bundle
from nexon.client import CharacterNotFound
from server.app import create_app

RING = {"slot": "반지4", "part": "반지", "name": "어센던트 펄스 링",
        "total": {"INT": 59, "LUK": 59, "MATK": 16}, "potentials": ["INT +12%", "LUK +9%", "INT +9%", "마력 +10", "INT +6"]}


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


@pytest.fixture
def clock():
    return Clock()


def make(tmp_path, clock, source=None, calls=None, **kw):
    def fetcher(name, day):
        if calls is not None:
            calls.append((name, day))
        if isinstance(source, Exception):
            raise source
        return bundle("레테") if source is None else source(name)
    return TestClient(create_app(fetcher, str(tmp_path / "c.sqlite3"), clock=clock, **kw))


def test_health(tmp_path, clock):
    assert make(tmp_path, clock).get("/api/health").json() == {"status": "ok"}


def test_character_summary(tmp_path, clock):
    r = make(tmp_path, clock).get("/api/character/내신부레테").json()
    assert r["character_class"] == "레테" and r["level"] == 287
    assert r["active_setting"] == {"equipment": 1, "hyper": 1, "ability": 1, "union": 2, "link": 1}
    assert r["stat_attack"]["engine"] == pytest.approx(r["stat_attack"]["api"], rel=1e-4)
    assert r["combat_power_reference"] == 72267618


def test_character_summary_lists_presets(tmp_path, clock):
    r = make(tmp_path, clock).get("/api/character/내신부레테").json()
    assert set(r["equipment_presets"]) == {"1", "2", "3"}
    weapon = next(i for i in r["equipment_presets"]["1"] if i["slot"] == "무기")
    assert {k: weapon[k] for k in ("slot", "name", "starforce")} == {"slot": "무기", "name": "제네시스 카르타", "starforce": 22}
    assert {"icon", "potential_grade", "potentials", "additional"} <= set(weapon)  # UI 개편(2026-10-07): 장비창 상세


def test_settings_ranking(tmp_path, clock):
    r = make(tmp_path, clock).get("/api/character/내신부레테/settings?boss_defense=300").json()
    assert len(r["ranking"]) == 162
    assert r["ranking"][0]["setting"] == {"equipment": 2, "hyper": 3, "ability": 2, "union": 3, "link": 2}
    assert r["ranking"][0]["relative_to_active"] > 1


def test_settings_boss_defense_changes_index(tmp_path, clock):
    c = make(tmp_path, clock)
    a = c.get("/api/character/내신부레테/settings?boss_defense=100").json()["ranking"][0]["index"]
    b = c.get("/api/character/내신부레테/settings?boss_defense=300").json()["ranking"][0]["index"]
    assert a > b


def test_settings_reports_how_much_damage_gets_through_the_boss_defense(tmp_path, clock):
    """2026-11-29 직업·구간 점검: 방무 66.7%로 방어율 300%에 피해가 0.1%만 들어가는 캐릭터에게 '+92,314%'가 나왔다 — 화면이 보스를 낮출 수 있게
    방어율 계수(1 − 방어율 × (1 − 방무), 1위 세팅의 예측 방무)를 같이 준다."""
    c = make(tmp_path, clock)
    r = c.get("/api/character/내신부레테/settings?boss_defense=300").json()
    assert r["armor"] == pytest.approx(1 - 3 * (1 - r["best"]["final"]["ied"] / 100))
    assert 0.1 < r["armor"] < 1
    assert c.get("/api/character/내신부레테/settings?boss_defense=100").json()["armor"] > r["armor"]
    assert c.get("/api/character/내신부레테/settings?boss_defense=100000").json()["armor"] == 0.0


def test_listings_ranked_by_efficiency(tmp_path, clock):
    body = {"setting": {"equipment": 1, "hyper": 1, "ability": 1}, "boss_defense": 300,
            "listings": [{**RING, "price": 5_000_000_000}, {**RING, "price": 1_000_000_000}]}
    r = make(tmp_path, clock).post("/api/character/내신부레테/listings", json=body).json()
    assert [x["price"] for x in r["ranking"]] == [1_000_000_000, 5_000_000_000]
    assert r["ranking"][0]["delta_pct"] > 0 and r["ranking"][0]["excluded"] == []


def test_listing_invalid_price_is_400_korean(tmp_path, clock):
    body = {"listings": [{**RING, "price": 95, "resale": 100}]}  # 수수료 5% 뺀 판매 대금 95 = 가격
    r = make(tmp_path, clock).post("/api/character/내신부레테/listings", json=body)
    assert r.status_code == 400 and r.json()["code"] == "INVALID_PRICE" and "가격" in r.json()["message"]


def test_listing_unknown_total_key_is_422(tmp_path, clock):
    body = {"listings": [{**RING, "total": {"STRR": 1}, "price": 10**9}]}
    assert make(tmp_path, clock).post("/api/character/내신부레테/listings", json=body).status_code == 422


def test_listing_defaults_to_best_boss_setting(tmp_path, clock):
    body = {"listings": [{**RING, "price": 10**9}]}
    r = make(tmp_path, clock).post("/api/character/내신부레테/listings", json=body).json()
    assert r["setting"] == {"equipment": 2, "hyper": 3, "ability": 2, "union": 3, "link": 2}


def test_unsupported_job_is_422(tmp_path, clock):
    import copy
    body = copy.deepcopy(bundle("레테"))
    body["character/basic"]["character_class"] = "처음보는직업"
    r = make(tmp_path, clock, source=lambda _: body).get("/api/character/x")
    assert r.status_code == 422 and r.json()["code"] == "UNSUPPORTED" and "처음보는직업" in r.json()["message"]


def test_demon_avenger_is_supported(tmp_path, clock):
    """2026-11-25: 스탯창 HP는 표시 상한(500,000)이지만 스탯공격력에서 되짚어 계산한다."""
    c = make(tmp_path, clock, source=lambda _: bundle("데몬어벤져"))
    r = c.get("/api/character/x")
    assert r.status_code == 200 and r.json()["character_class"] == "데몬어벤져"
    plan = c.get("/api/character/x/budget-roadmap")
    assert plan.status_code == 200 and plan.json()["steps"]


def test_no_damage_is_422(tmp_path, clock):
    c = make(tmp_path, clock, source=lambda _: bundle("나이트로드"))
    active = c.get("/api/character/x").json()["active_setting"]  # 현재 착용 세팅은 방무 66.7% 미만
    body = {"setting": active, "boss_defense": 300, "listings": [{**RING, "slot": "반지1", "price": 10**9}]}
    r = c.post("/api/character/x/listings", json=body)
    assert r.status_code == 422 and r.json()["code"] == "NO_DAMAGE"


def test_bad_date_is_400(tmp_path, clock):
    r = make(tmp_path, clock).get("/api/character/내신부레테?date=2026-13-40")
    assert r.status_code == 400 and r.json()["code"] == "BAD_DATE"


def test_date_is_passed_to_fetcher(tmp_path, clock):
    calls = []
    make(tmp_path, clock, calls=calls).get("/api/character/내신부레테?date=2026-10-01")
    assert calls == [("내신부레테", dt.date(2026, 10, 1))]


def test_current_cache_expires_after_15_minutes(tmp_path, clock):
    calls = []
    c = make(tmp_path, clock, calls=calls)
    c.get("/api/character/내신부레테")
    clock.t += 14 * 60
    c.get("/api/character/내신부레테")
    clock.t += 2 * 60
    c.get("/api/character/내신부레테")
    assert len(calls) == 2


def test_past_date_cache_kept_but_purged_after_30_days(tmp_path, clock):
    calls = []
    c = make(tmp_path, clock, calls=calls)
    c.get("/api/character/내신부레테?date=2026-10-01")
    clock.t += 29 * 86400
    c.get("/api/character/내신부레테?date=2026-10-01")
    clock.t += 2 * 86400
    c.get("/api/character/내신부레테?date=2026-10-01")
    assert len(calls) == 2


def test_name_is_case_insensitive_for_cache(tmp_path, clock):
    calls = []
    c = make(tmp_path, clock, calls=calls)
    c.get("/api/character/BrutalThief")
    c.get("/api/character/brutalthief")
    assert len(calls) == 1


def test_character_not_found_is_404(tmp_path, clock):
    r = make(tmp_path, clock, source=CharacterNotFound("OPENAPI00004", "x", 400)).get("/api/character/없음")
    assert r.status_code == 404 and r.json()["code"] == "NOT_FOUND"


def test_pair_snapshot_summary_is_boss_setting(tmp_path, clock):
    r = make(tmp_path, clock, source=lambda _: pair_bundle("레테_boss")).get("/api/character/x").json()
    assert r["active_setting"] == {"equipment": 2, "hyper": 3, "ability": 2, "union": 3, "link": 2}


def test_starforce_endpoint_exact_and_distribution(tmp_path, clock):
    r = make(tmp_path, clock).post("/api/enhance/starforce", json={
        "level": 200, "start": 20, "target": 21, "destroy_cost": 0, "trials": 2000, "conditions": {"discount30": True}})
    body = r.json()
    assert r.status_code == 200 and body["exact_mean"] > 0 and body["conditions"]["discount30"] is True


def test_starforce_target_above_cap_is_422(tmp_path, clock):
    r = make(tmp_path, clock).post("/api/enhance/starforce", json={"level": 130, "start": 0, "target": 22, "destroy_cost": 0})
    assert r.status_code == 422 and r.json()["code"] == "INVALID_INPUT"


def test_cube_unknown_table_is_404(tmp_path, clock):
    r = make(tmp_path, clock).post("/api/enhance/cube", json={"table": "없는표", "level": 200, "grade": "레전드리",
                                                               "lines_at_least": {"BOSS": 1}})
    assert r.status_code == 404 and r.json()["code"] == "NO_TABLE"


def test_cube_other_part_and_missing_band(tmp_path, clock):
    """부위·구간 표(2026-12-03): 장갑 250은 계산되고, 표가 없는 벨트 250은 404 NO_TABLE."""
    c = make(tmp_path, clock)
    r = c.post("/api/enhance/cube", json={"table": "레전드리/장갑/250", "level": 250, "grade": "레전드리", "lines_at_least": {"CD": 1}})
    assert r.status_code == 200 and r.json()["probability"] > 0 and r.json()["cost_per_reset"] == 50_000_000
    r = c.post("/api/enhance/cube", json={"table": "레전드리/벨트/250", "level": 250, "grade": "레전드리", "lines_at_least": {"CD": 1}})
    assert r.status_code == 404 and r.json()["code"] == "NO_TABLE"


def test_cube_additional_uses_additional_cost(tmp_path, clock):
    """에디셔널(2026-12-03): 에디 표로 계산하고 1회 비용은 에디셔널 비용표(200제 레전드리 8,800만)."""
    c = make(tmp_path, clock)
    r = c.post("/api/enhance/cube", json={"table": "에디/레전드리/무기/200", "level": 200, "grade": "레전드리",
                                          "lines_at_least": {"ATK": 1}})
    assert r.status_code == 200
    assert r.json()["kind"] == "에디" and r.json()["cost_per_reset"] == 88_000_000 and r.json()["probability"] > 0
    r = c.post("/api/enhance/cube", json={"table": "레전드리/무기/200", "level": 200, "grade": "레전드리",
                                          "lines_at_least": {"ATK": 1}})
    assert r.json()["kind"] == "잠재" and r.json()["cost_per_reset"] != 88_000_000


def test_cube_without_target_is_422(tmp_path, clock):
    r = make(tmp_path, clock).post("/api/enhance/cube", json={"table": "레전드리/무기/200", "level": 200, "grade": "레전드리"})
    assert r.status_code == 422


def test_optimize_respects_budget(tmp_path, clock):
    body = {"budget": 2_000_000_000, "candidates": [{**RING, "price": 3_000_000_000}]}
    r = make(tmp_path, clock).post("/api/character/내신부레테/optimize", json=body).json()
    assert r["actions"] == [] and r["spent"] == 0


def test_listing_and_settings_report_equivalent_main_stat(tmp_path, clock):
    c = make(tmp_path, clock)
    stronger = {**RING, "total": {"INT": 90, "LUK": 59, "MATK": 30}}  # 현재 보스 반지보다 센 매물
    lst = c.post("/api/character/내신부레테/listings", json={"listings": [{**stronger, "price": 3_000_000_000}]}).json()
    assert lst["ranking"][0]["main_stat_gain"] > 0 and "main_stat_gain_per_100m" in lst["ranking"][0]
    st = c.get("/api/character/내신부레테/settings").json()["ranking"][0]
    assert st["main_stat_vs_active"] > 0


def test_recommend_route_returns_search_cards_on_boss_setting(tmp_path, clock):
    r = make(tmp_path, clock).get("/api/character/내신부레테/recommend?boss_defense=300&top=3").json()
    assert r["evaluation_setting"]["equipment"] == 2 and len(r["recommendations"]) == 3
    first = r["recommendations"][0]
    assert first["search"].startswith(f"{first['category']} · ") and first["delta_pct"] > 0
    both = [c for c in r["recommendations"] if len(c["parts"]) == 2]  # 윗잠·에디를 한 카드로(2026-10-11)
    assert all(" · 잠재 " in c["search"] and " · 에디 " in c["search"] for c in both)
    ring = make(tmp_path, clock).get("/api/character/내신부레테/recommend?top=20").json()["recommendations"]
    assert all(c["category"] == "반지" for c in ring if c["slot"].startswith("반지"))


def test_index_page_is_not_cached_but_hashed_assets_are(tmp_path, clock):
    """새로 빌드해도 브라우저가 옛 화면을 계속 쓰던 문제(2026-10-05) — index.html은 매번 새로 확인하게 한다."""
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<html>new</html>", encoding="utf-8")
    (web / "assets" / "index-abc.js").write_text("x", encoding="utf-8")
    c = make(tmp_path, clock, static_dir=str(web))
    assert c.get("/").headers.get("cache-control") == "no-cache"
    assert "no-cache" not in (c.get("/assets/index-abc.js").headers.get("cache-control") or "")


def test_page_addresses_without_hash_open_the_app(tmp_path, clock):
    """2026-12-02 사용자: URL에 # 쓰지 말 것 — /c/<닉네임>·/calc·/admin을 바로 열거나 새로고침해도 화면(index.html)을 준다."""
    web = tmp_path / "dist"
    web.mkdir()
    (web / "index.html").write_text("<html>app</html>", encoding="utf-8")
    c = make(tmp_path, clock, static_dir=str(web))
    for path in ("/c/%EB%A0%88%ED%85%8C", "/c/%EB%A0%88%ED%85%8C?tab=upgrade", "/calc", "/admin", "/privacy"):
        r = c.get(path)
        assert r.status_code == 200 and r.text == "<html>app</html>", path
        assert r.headers.get("cache-control") == "no-cache"
    assert c.get("/admin").headers.get("x-robots-tag") == "noindex, nofollow"   # 관리자 화면은 검색에 넣지 않는다
    assert "x-robots-tag" not in c.get("/calc").headers
    assert "x-robots-tag" not in c.get("/privacy").headers   # 개인정보처리방침은 검색에 나와도 된다(광고 심사가 본다)
    page = c.get("/calc")
    csp = page.headers["content-security-policy"]                     # 2026-12-02 보안 점검: 화면에는 보안 정책
    assert "script-src 'self';" in csp and "frame-ancestors 'none'" in csp and "unsafe-eval" not in csp
    assert "camera=()" in page.headers["permissions-policy"] and "display-capture=(self)" in page.headers["permissions-policy"]
    assert c.get("/api/character/x").json()["character_class"]      # API는 그대로
    assert c.get("/nothing-here").status_code == 404                 # 모르는 주소는 그대로 404


def test_optional_endpoints_may_be_empty(tmp_path, clock):
    """2026-10-08 회귀: 연무장 기록·HEXA 같은 선택 데이터가 비어 있어도(None) 조회는 된다 — 필수 데이터만 '없음' 판정."""
    def src(_):
        b = bundle("레테")
        b.update({"battle-practice/result": None, "character/hexamatrix": None, "character/hexamatrix-stat": None,
                  "character/skill_6": None})
        return b
    r = make(tmp_path, clock, source=src).get("/api/character/x")
    assert r.status_code == 200 and r.json()["character_class"] == "레테"


def test_required_endpoint_missing_is_no_data(tmp_path, clock):
    def src(_):
        b = bundle("레테")
        b["character/stat"] = None
        return b
    r = make(tmp_path, clock, source=src).get("/api/character/x")
    assert r.status_code == 404 and r.json()["code"] == "NO_DATA"


def test_concurrent_cold_lookups_call_nexon_once(tmp_path, clock):
    """2026-11-25 운영: 화면이 요약·세팅·계획을 한꺼번에 불러, 캐시가 빈 첫 조회에서 넥슨을 겹쳐 불렀다(초당 한도 초과 + 호출량 3배)."""
    import threading
    import time
    calls, body = [], bundle("레테")

    def slow(name, day):
        calls.append(name)
        time.sleep(0.3)                                    # 넥슨을 부르는 동안 다른 요청이 들어온다
        return body
    c = TestClient(create_app(slow, str(tmp_path / "c.sqlite3"), clock=clock))
    out = []
    paths = ["/api/character/x", "/api/character/x/settings", "/api/character/x/budget-roadmap", "/api/character/X"]
    ts = [threading.Thread(target=lambda p=p: out.append(c.get(p).status_code)) for p in paths]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert out == [200] * 4 and len(calls) == 1


def test_serves_saved_data_when_nexon_is_blocked(tmp_path, clock):
    """넥슨 호출 한도·점검 때: 전에 받아 둔 값이 있으면 그걸로 답하고 얼마나 된 데이터인지 알린다. 없으면 전처럼 503."""
    from nexon.client import RateLimited
    calls, state = [], {"blocked": False}

    def fetcher(name, day):
        calls.append(name)
        if state["blocked"]:
            raise RateLimited("OPENAPI00007", "limit", 429)
        return bundle("레테")
    c = TestClient(create_app(fetcher, str(tmp_path / "c.sqlite3"), clock=clock))
    assert c.get("/api/character/a").json()["stale_minutes"] is None
    state["blocked"] = True
    clock.t += 40 * 60                                         # 캐시 기한(15분)이 지났고 넥슨은 막혔다
    r = c.get("/api/character/a")
    assert r.status_code == 200 and r.json()["stale_minutes"] == 40
    assert c.get("/api/character/a/budget-roadmap").status_code == 200
    assert len(calls) == 2                                     # 막힌 동안에는 요청마다 다시 두드리지 않는다
    r = c.get("/api/character/처음보는캐릭터")
    assert r.status_code == 503 and r.json()["code"] == "NEXON_RATE_LIMIT"
    state["blocked"] = False
    clock.t += 6 * 60                                          # 잠시 뒤에는 다시 불러 새 값으로 바꾼다
    assert c.get("/api/character/a").json()["stale_minutes"] is None and len(calls) == 4


def test_same_plan_request_is_computed_once(tmp_path, clock, monkeypatch):
    """2026-11-25 운영: 계획 23초 — 화면이 같은 계획을 두 번 부르고 탭을 오갈 때마다 다시 계산했다.
    같은 캐릭터 데이터·같은 조건이면 잠깐(MEMO_TTL) 한 번 계산한 답을 쓰고, 동시에 온 요청은 먼저 온 계산을 기다린다."""
    import threading
    import time

    from server import app as app_module
    from server import service
    real, runs = service.budget_roadmap, []

    def counted(*a, **kw):
        runs.append(a[3:])
        time.sleep(0.2)
        return real(*a, **kw)
    monkeypatch.setattr(service, "budget_roadmap", counted)
    c = make(tmp_path, clock)
    assert c.get("/api/character/x").status_code == 200
    out = []
    ts = [threading.Thread(target=lambda: out.append(c.get("/api/character/x/budget-roadmap").json())) for _ in range(3)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len(runs) == 1 and out[0] == out[1] == out[2] and out[0]["steps"]
    c.get("/api/character/X/budget-roadmap")                       # 대소문자만 다른 이름도 같은 캐릭터
    assert len(runs) == 1
    c.get("/api/character/x/budget-roadmap?boss_defense=100")      # 조건이 다르면 따로 계산
    c.get("/api/character/x/budget-roadmap?budget=5000000000")
    assert len(runs) == 3
    clock.t += app_module.MEMO_TTL + 1                              # 시간이 지나면 새로 계산(시세가 바뀌었을 수 있다)
    c.get("/api/character/x/budget-roadmap")
    assert len(runs) == 4
    clock.t += 16 * 60                                              # 캐릭터 데이터를 새로 받으면 새로 계산
    c.get("/api/character/x/budget-roadmap")
    assert len(runs) == 5


def test_settings_ranking_is_also_relative_to_the_boss_setting(tmp_path, clock):
    """2026-11-26 사용자: 전부 보스 기준 — 지금 착용(사냥용일 수 있다)이 아니라 1위 조합과 비교한 값을 준다."""
    rows = make(tmp_path, clock).get("/api/character/x/settings").json()["ranking"]
    assert rows[0]["relative_to_best"] == 1 and rows[0]["main_stat_vs_best"] == 0
    assert all(r["relative_to_best"] <= 1 and r["main_stat_vs_best"] <= 0 for r in rows)
    assert rows[1]["relative_to_best"] == rows[1]["index"] / rows[0]["index"] and rows[-1]["main_stat_vs_best"] < 0


def test_listing_evaluation_says_which_set_effect_breaks():
    """2026-11-26 실사용: 에스텔라 이어링(여명 세트)을 다른 귀고리로 바꾸면 여명 세트 단계가 깨져 실딜이 낮게 나오는데,
    화면에는 숫자만 있어 계산이 맞는지 알 수 없었다. 개수가 달라지는 세트와 사라지는 효과를 같이 준다."""
    from nexon.convert import snapshot
    from server import service
    read = {"name": "처음 보는 귀고리", "category": "귀고리", "part": "귀고리", "starforce": 18, "level": 130,
            "total": {"INT": 136, "LUK": 67, "MATK": 49}, "potentials": ["INT +12%"], "price": None}
    row = service.vision_items(snapshot(bundle("레테")), None, 300.0, [read], set())[0]
    assert row["evaluated"] is True and row["slot"] == "귀고리"
    assert row["set_change"] == [{"set": "여명의 보스 세트", "before": 4, "after": 3, "gained": [],
                                  "lost": ["올스탯 +10, 최대 HP +250, 공격력 +10, 마력 +10, 방어력 +100, 몬스터 방어율 무시 +10%"]}]


def test_consult_gives_whole_builds_per_star(tmp_path, clock):
    """2026-11-26 사용자: 템 세팅은 한 단계씩이 아니라 메소를 모아 한 번에 갈아타는 것 — 세팅 전체를 한 번에 잰 목표 세팅을 준다."""
    r = make(tmp_path, clock).get("/api/character/x/consult")
    assert r.status_code == 200
    every = r.json()["builds"]
    # 2026-11-26: 성 × 잠재 목표(지금 그대로·레전드리 2줄·3줄). 아래는 '지금 그대로' 줄
    assert [(b["starforce"], b["potential"]) for b in every] == [(s, k) for s in (17, 18, 21, 22) for k in ("same", "legend2", "legend3")]
    assert {b["potential_label"] for b in every} == {"지금 그대로", "레전드리 2줄", "레전드리 3줄"}
    for b in every:
        assert b["cube_cost"] == sum(c["cost"] or 0 for c in b["cube"]) and all(c["cost_text"] for c in b["cube"] if c["cost"])
        assert all(len(x["target"]) in (2, 3) for x in b["buy"] if x["target"]) and (b["potential"] != "same" or not b["cube"])
    best = [b for b in every if b["potential"] == "legend3"][-1]
    goals = [x["goal"] for x in best["buy"] if x["target"]]
    assert goals and all(g["gain_pct"] > 0 and g["cost_text"] and g["per_100m"] > 0 for g in goals)
    assert all(c["gain_pct"] > 0 for c in best["cube"]) and all(x["goal"] is None for x in every[0]["buy"])
    assert best["delta_pct"] > every[-3]["delta_pct"] and best["match_cost"] > every[-3]["match_cost"]
    for b in every:                                                          # 에디 목표: 세팅마다 에픽·유니크·레전드리 2줄
        opts = b["additional_options"]
        assert [(a["key"], a["label"]) for a in opts] == [("epic2", "에픽 2줄"), ("unique2", "유니크 2줄"), ("legend2", "레전드리 2줄")]
        assert b["delta_pct"] < opts[0]["delta_pct"] < opts[2]["delta_pct"]
        assert all(a["cost"] == sum(x["cost"] or 0 for x in a["slots"]) and a["cost_text"] and a["unknown"] == 0 for a in opts)
        assert all({"slot", "name", "group", "kept", "target", "cost", "cost_text", "gain_pct", "per_100m"} <= set(x) for a in opts for x in a["slots"])
    builds = [b for b in every if b["potential"] == "same"]
    assert [b["starforce"] for b in builds] == [17, 18, 21, 22]
    assert [b["delta_pct"] for b in builds] == sorted(b["delta_pct"] for b in builds) and builds[-1]["delta_pct"] > 0   # 성이 높을수록 높다
    top = builds[-1]
    assert top["buy"] and all(x["starforce"] <= 22 and x["name"] and x["slot"] for x in top["buy"])
    names = [p["name"] for p in top["pieces"]]
    assert len(names) == len(set(names))                                    # 같은 템을 두 번 끼지 않는다
    assert all(x["starforce"] > x["from_star"] and x["cost"] > 0 and x["cost_text"] for x in top["raise"])
    assert top["raise_cost"] == sum(x["cost"] for x in top["raise"])
    assert all({"set", "before", "after", "lost", "gained"} <= set(c) and c["before"] != c["after"] for c in top["set_change"])
    assert not {"무기", "보조무기", "엠블렘"} & {p["slot"] for p in top["pieces"]}   # 무기류는 그대로 둔다


def test_consult_mix_picks_per_slot_goals_within_budget(tmp_path, clock):
    """섞은 목표(2026-11-26): 큐브에 쓸 메소 안에서 칸마다 잠재·에디 목표를 따로 고르고, 그 조합을 실제로 낀 실딜을 준다."""
    c = make(tmp_path, clock)
    r = c.get("/api/character/x/consult/mix", params={"star": 22, "budget": 1500e8 + 12345})
    assert r.status_code == 200
    d = r.json()
    assert d["budget"] == 1500e8 and d["cost"] <= d["budget"] and d["cost_text"]           # 1억 단위로 내린다
    assert d["delta_pct"] > d["base_delta_pct"] and d["picks"] and d["evaluation_setting"] and d["note"]
    assert all({"slot", "kind", "name", "group", "kept", "label", "target", "cost", "cost_text", "gain_pct"} <= set(x) for x in d["picks"])
    assert {x["kind"] for x in d["picks"]} <= {"잠재", "에디", "심볼", "추옵"} and d["cost"] == sum(x["cost"] for x in d["picks"])   # 2026-11-27 심볼도
    effs = [x["gain_pct"] / x["cost"] for x in d["picks"]]
    assert effs == sorted(effs, reverse=True)                                               # 효율 순
    assert c.get("/api/character/x/consult/mix", params={"star": 22}).status_code == 422      # 예산은 꼭
    # 가진 메소 전체(total)를 주면 성까지 같이 고른다
    r = c.get("/api/character/x/consult/mix", params={"total": 3000e8 + 7, "prices": 50e8})
    assert r.status_code == 200
    d = r.json()
    assert d["total"] == 3000e8 and d["prices"] == 50e8 and [x["starforce"] for x in d["stars"]] == [0, 17, 18, 21, 22]   # 0 = 지금 템 그대로(2026-11-29)
    best = max((x for x in d["stars"] if x["delta_pct"] is not None), key=lambda x: x["delta_pct"])
    assert d["best"] == best["starforce"] == d["mix"]["starforce"] and d["mix"]["delta_pct"] == best["delta_pct"]
    assert all(x["raise_cost_text"] and x["cube_budget_text"] for x in d["stars"]) and all(p["cost_text"] for p in d["mix"]["picks"])
    assert c.get("/api/character/x/consult/mix", params={"total": 1e10, "budget": 1e10}).status_code == 422


def test_consult_raise_cost_follows_starforce_events(tmp_path, clock):
    """스타포스 이벤트(2026-11-26): 컨설팅·추천 조합의 강화 비용이 고른 이벤트를 따른다(샤이닝 = 30% 할인 + 파괴 30% 감소)."""
    c = make(tmp_path, clock)
    plain = c.get("/api/character/x/consult").json()
    shining = c.get("/api/character/x/consult", params={"sf": "shining"}).json()
    assert plain["events_label"] == "이벤트 없음" and shining["events_label"] == "스타포스 30% 할인 · 파괴 30% 감소"
    raised = [(a["raise_cost"], b["raise_cost"]) for a, b in zip(plain["builds"], shining["builds"]) if a["raise_cost"]]
    assert raised and all(s < p for p, s in raised)                                  # 강화가 있는 세팅은 모두 싸진다
    assert [b["delta_pct"] for b in plain["builds"]] == [b["delta_pct"] for b in shining["builds"]]   # 실딜은 그대로
    best_plain = c.get("/api/character/x/consult/mix", params={"total": 3000e8}).json()
    best_shining = c.get("/api/character/x/consult/mix", params={"total": 3000e8, "sf": "shining"}).json()
    for p, s in zip(best_plain["stars"], best_shining["stars"]):
        assert s["raise_cost"] <= p["raise_cost"] and (s["delta_pct"] or 0) >= (p["delta_pct"] or 0) - 1e-9
    assert c.get("/api/character/x/consult", params={"sf": "free"}).status_code == 400


def test_consult_best_reuses_per_star_builds_across_budgets(tmp_path, clock, monkeypatch):
    """가진 메소만 바꿔 다시 물으면 성마다의 컨설팅 계산은 다시 하지 않는다(2026-11-27: 첫 응답 6초, 금액을 바꿀 때마다 2.6초)."""
    import engine.market.consult as consult_mod
    calls = []
    real = consult_mod.consult
    monkeypatch.setattr(consult_mod, "consult", lambda *a, **k: calls.append(k.get("stars")) or real(*a, **k))
    c = make(tmp_path, clock)
    a = c.get("/api/character/x/consult/mix", params={"total": 2000e8}).json()
    first = len(calls)
    b = c.get("/api/character/x/consult/mix", params={"total": 3000e8}).json()
    assert first == 5 and len(calls) == first                                          # 지금 템 그대로(2026-11-29) + 성 4개 — 두 번째는 다시 안 잰다
    assert [x["raise_cost"] for x in a["stars"]] == [x["raise_cost"] for x in b["stars"]]
    assert b["mix"]["delta_pct"] >= a["mix"]["delta_pct"]


def test_consult_buy_items_carry_observed_auction_prices(tmp_path, clock):
    """살 템 참고 시세(2026-11-27): 화면 공유로 읽은 관측 매물 중 같은 템·그 성 이상이면 건수·최저가·중앙값·마지막 본 날을 준다.
    팔린 매물·다른 월드·성이 낮은 매물은 뺀다."""
    from server import service
    rows = [{"name": "커맨더 포스 이어링", "starforce": 22, "price": 40e8, "sold": False, "other_world": False, "seen_at": 1.0e9},
            {"name": "커맨더 포스 이어링", "starforce": 22, "price": 30e8, "sold": False, "other_world": False, "seen_at": 1.1e9},
            {"name": "커맨더 포스 이어링", "starforce": 23, "price": 50e8, "sold": False, "other_world": False, "seen_at": 1.0e9},
            {"name": "커맨더 포스 이어링", "starforce": 17, "price": 5e8, "sold": False, "other_world": False, "seen_at": 1.0e9},
            {"name": "커맨더 포스 이어링", "starforce": 22, "price": 1e8, "sold": True, "other_world": False, "seen_at": 1.0e9},
            {"name": "커맨더 포스 이어링", "starforce": 22, "price": 2e8, "sold": False, "other_world": True, "seen_at": 1.0e9}]
    got = service._observed_for("커맨더 포스 이어링", 22, rows)
    assert got == {"count": 3, "min": 30e8, "min_text": "30억", "min_star": 22, "median": 40e8, "median_text": "40억",
                   "latest_day": "2004-11-09"}                                            # 1.1e9초 = 2004-11-09 20:06 KST
    assert service._observed_for("커맨더 포스 이어링", 22, []) is None
    r = make(tmp_path, clock).get("/api/character/x/consult").json()
    assert all("observed" in x for b in r["builds"] for x in b["buy"])                   # 관측이 없으면 None


def test_setting_power_finds_once_and_remembers(tmp_path, clock):
    """보스 세팅 전투력(2026-11-30): 넥슨 기록에서 찾은 값을 그대로 주고, 같은 세팅은 다시 찾지 않는다. 못 찾으면 none, 기능이 꺼져 있어도 none."""
    asked = []

    def finder(name, eq, hy, ab, today):
        asked.append((name, eq, hy, ab, today.isoformat()))
        return {"value": 177685644, "date": "2026-11-17"} if (eq, hy, ab) == (2, 3, 2) else None
    c = make(tmp_path, clock, power_finder=finder, power_background=False)
    url = "/api/character/내신부레테/setting-power"
    assert c.get(url, params={"equipment": 2, "hyper": 3, "ability": 2}).json() == {"status": "found", "value": 177685644, "date": "2026-11-17"}
    assert c.get(url, params={"equipment": 2, "hyper": 3, "ability": 2}).json()["status"] == "found" and len(asked) == 1
    assert c.get(url, params={"equipment": 1, "hyper": 1, "ability": 1}).json() == {"status": "none"} and len(asked) == 2
    assert c.get(url, params={"equipment": 9, "hyper": 1, "ability": 1}).status_code == 422
    assert make(tmp_path, clock).get(url, params={"equipment": 2, "hyper": 3, "ability": 2}).json() == {"status": "none"}

    def broken(*a):
        raise RuntimeError("넥슨 한도")
    c = make(tmp_path, clock, power_finder=broken, power_background=False)
    assert c.get(url, params={"equipment": 2, "hyper": 3, "ability": 2}).json() == {"status": "none"}      # 오류 화면 대신 '없음'


def test_budget_plan_applies_starforce_events_and_swaps_can_keep_the_current_star(tmp_path, clock):
    """2026-11-30 사용자: "샤타포스가 적용이 안 되어 있다", "템을 바꿨을 때 기준도" — 계획이 스타포스 이벤트를 받고(강화 단계가 싸져 효율이 오른다),
    갈아타기는 바꿀 템을 지금 그 자리 템과 같은 성으로도 잰다(starforce=0)."""
    c = make(tmp_path, clock)
    plain = c.get("/api/character/x/budget-roadmap", params={"steps": 60}).json()
    shining = c.get("/api/character/x/budget-roadmap", params={"steps": 60, "sf": "shining"}).json()
    assert plain["events_label"] == "이벤트 없음" and shining["events_label"] == "스타포스 30% 할인 · 파괴 30% 감소"
    key = lambda s: (s["slot"], s["from_star"], s["to_star"])  # noqa: E731
    a = {key(s): s for s in plain["steps"] if s["path"] == "스타포스"}
    b = {key(s): s for s in shining["steps"] if s["path"] == "스타포스"}
    both = set(a) & set(b)
    assert both
    for k in both:                                          # 같은 강화의 평균 비용이 싸져 1억당 효율이 오른다(실딜 몫은 순서가 바뀌면 조금 달라진다 — 앞 단계 위에서 잰 값이라)
        assert b[k]["per_100m"] > a[k]["per_100m"] and b[k]["delta_pct"] == pytest.approx(a[k]["delta_pct"], rel=0.1)
    first = lambda d: next(i for i, s in enumerate(d["steps"]) if s["path"] == "스타포스")  # noqa: E731
    assert first(shining) <= first(plain)                   # 강화가 계획에서 더 앞으로 온다(뒤로 가지는 않는다)
    assert c.get("/api/character/x/budget-roadmap", params={"sf": "없는이벤트"}).status_code == 400
    same = c.get("/api/character/x/swaps", params={"starforce": 0}).json()
    assert same["starforce"] is None and same["swaps"]
    assert all(r["starforce"] <= max(r["current"]["starforce"], 0) for r in same["swaps"])      # 지금 템의 성(그 템 최대 성 이하)
    assert any(r["set_change"] for r in same["swaps"])                                          # 세트 효과 변화가 들어 있다
    assert c.get("/api/character/x/swaps", params={"starforce": 19}).status_code == 422


def test_plan_and_recommendation_also_give_the_gain_as_main_stat(tmp_path, clock):
    """2026-12-01 유저층 조사(인벤·유튜브): 유저는 스펙을 '환산'(주스탯으로 친 값)으로 말한다 — 상승폭을 주스탯으로도 준다.
    정의: 보스 실딜이 그만큼 오르는 것과 같은 효과의 최종 주스탯 증가량 = 상승률 × (4×주스탯 + 부스탯) ÷ 4(그 세팅의 예측 스탯)."""
    c = make(tmp_path, clock)
    plan = c.get("/api/character/x/budget-roadmap", params={"budget": 100e8}).json()
    s = c.get("/api/character/x/settings").json()["best"]["final"]["stats"]
    base = (4 * s["INT"] + s["LUK"]) / 4                      # 레테: 주스탯 INT, 부스탯 LUK
    assert plan["gain_pct"] > 0 and plan["main_stat"] == pytest.approx(plan["gain_pct"] / 100 * base, rel=1e-6)
    assert all(x["main_stat_after"] == pytest.approx(x["gain_pct_after"] / 100 * base, rel=1e-6) for x in plan["steps"])   # 줄마다 '여기까지'도
    best = c.get("/api/character/x/consult/mix", params={"total": 300e8}).json()
    assert best["mix"]["main_stat"] == pytest.approx(best["mix"]["delta_pct"] / 100 * base, rel=1e-6)
    assert best["hexa_unopened"] == []                       # 저장해 둔 레테는 코어를 다 열었다(0레벨 코어 이름을 주는 칸 — 2026-12-01)
    # '지금 템 그대로' 조합도 같이 준다(2026-12-01 사용자 결정: 살 템 시세를 안 넣었으면 값이 다 매겨진 이 답을 큰 숫자로 보여 준다)
    stay = best["stay"]
    assert stay["starforce"] == 0 and stay["bare_buys"] == 0 and stay["delta_pct"] == next(x["delta_pct"] for x in best["stars"] if x["starforce"] == 0)
    assert stay["delta_pct"] <= best["mix"]["delta_pct"] and stay["main_stat"] == pytest.approx(stay["delta_pct"] / 100 * base, rel=1e-6)
    assert all(x["kept"] and x["cost_text"] for x in stay["picks"]) and stay["cost"] <= 300e8


def test_consult_opens_on_a_star_that_fits_the_characters_tier(tmp_path, clock):
    """2026-12-01 화면 평가 2회차: 전투력 24만의 216레벨 캐릭터에게 '22성 세팅 +831%'가 맨 위에 나왔다. 낮은 구간(스타포스 가운데 값 15성 미만)은
    10·12·15·17성을 보여 주고 12성 탭을 먼저 연다. 저장해 둔 레테(18성대)는 전과 같이 17·18·21·22성에 22성 탭."""
    import copy
    c = make(tmp_path, clock)
    d = c.get("/api/character/x/consult").json()
    assert d["default_star"] == 22 and sorted({b["starforce"] for b in d["builds"]}) == [17, 18, 21, 22]

    def low(_name):
        bd = copy.deepcopy(bundle("레테"))
        for key, val in bd["character/item-equipment"].items():
            if key.startswith("item_equipment") and isinstance(val, list):
                for it in val:
                    if int(it.get("starforce") or 0) > 0:
                        it["starforce"] = "10"
        return bd
    d = make(tmp_path, clock, source=low).get("/api/character/y/consult").json()
    assert d["default_star"] == 12 and sorted({b["starforce"] for b in d["builds"]}) == [10, 12, 15, 17]
    # (실딜 값은 여기서 보지 않는다 — 이 시험용 캐릭터는 성 숫자만 10으로 바꾼 것이라 템의 스탯은 22성 그대로다)
    assert all(p["starforce"] <= 17 for b in d["builds"] for p in b["pieces"] if not p["kept"])
    # 잠재 목표도 그 구간에 맞춘다(2026-12-01 화면 평가 3회차): 낮은 구간은 에픽·유니크·레전드리 2줄, 18성대 레테는 전과 같이 레전드리 2줄·3줄
    assert {(b["potential"], b["potential_label"]) for b in d["builds"]} == {("same", "지금 그대로"), ("epic2", "에픽 2줄"), ("unique2", "유니크 2줄"), ("legend2", "레전드리 2줄")}
    assert {b["potential"] for b in c.get("/api/character/x/consult").json()["builds"]} == {"same", "legend2", "legend3"}
    for star in (10, 12, 15, 17):                            # 같은 성에서 목표 등급이 오를수록 실딜도 오른다(지금 잠재보다 낮은 칸은 그대로 둔다)
        row = {b["potential"]: b["delta_pct"] for b in d["builds"] if b["starforce"] == star}
        assert row["same"] <= row["epic2"] <= row["unique2"] <= row["legend2"]
        epic = next(b for b in d["builds"] if b["starforce"] == star and b["potential"] == "epic2")
        assert all(x["goal"] is None or x["goal"]["cost"] > 0 for x in epic["buy"])


def test_budget_plan_spends_the_money_and_events_never_lower_the_total(tmp_path, clock):
    """2026-12-01 점검(저장해 둔 실제 캐릭터 128명): 샤이닝을 켜면 가진 메소 합계가 오히려 낮아지는 캐릭터가 12명 있었다(최대 −9%).
    까닭 둘 — 계획이 120단계에서 멈춰 300억 중 184억이 남았고(강화가 싸지면 작은 단계가 많아진다), 효율 순으로 채우다 큰 한 단계가 밀렸다.
    이제 메소를 넣으면 300단계까지 보고, 처음 건너뛴 단계를 먼저 하는 계획과 견줘 큰 쪽을 쓴다."""
    c = make(tmp_path, clock)
    for budget in (100e8, 300e8, 1000e8):
        plain = c.get("/api/character/x/budget-roadmap", params={"budget": budget}).json()
        shining = c.get("/api/character/x/budget-roadmap", params={"budget": budget, "sf": "shining"}).json()
        assert shining["gain_pct"] >= plain["gain_pct"] - 1e-6, (budget, plain["gain_pct"], shining["gain_pct"])
        assert len(plain["steps"]) < 300                         # 단계 상한이 아니라 메소에서 멈춘다


def test_settings_give_the_target_stars_and_swaps_accept_them(tmp_path, clock):
    """2026-12-01 화면 평가 6회차: 세트 조합·갈아타기 패널은 구간과 상관없이 17·18·21·22성이었다 — 세팅 순위가 목표 성을 주고, 두 패널이 그 성을 받는다."""
    c = make(tmp_path, clock)
    assert c.get("/api/character/x/settings").json()["stars"] == [17, 18, 21, 22]          # 저장해 둔 레테(18성대)
    for star in (10, 12, 15, 25, 30):
        assert c.get("/api/character/x/swaps", params={"starforce": star}).status_code == 200
        assert c.get("/api/character/x/armor-sets", params={"starforce": star}).status_code == 200
    assert c.get("/api/character/x/swaps", params={"starforce": 19}).status_code == 422


def test_item_abbreviations_only_use_exact_item_names(tmp_path, clock):
    """템 줄임말(2026-12-01, 나무위키 '메이플스토리/용어'): 우리 템 목록과 이름이 정확히 같은 템만 — 출처를 함께 준다."""
    from engine.market.swaps import BASES
    d = make(tmp_path, clock).get("/api/item-abbr").json()
    assert "namu.wiki" in d["_source"] and d["abbr"]["고통의 근원"] == "고근" and d["abbr"]["루즈 컨트롤 머신 마크"] == "루컨마"
    assert all(name in BASES for name in d["abbr"])


def test_union_raiders_recommend_next_raider(tmp_path, clock):
    """다음에 키울 유니온 공격대원(2026-12-01 사용자: 유니온 추천도 넣어 봐): 실딜 큰 순, 출처·한계를 note에."""
    d = make(tmp_path, clock).get("/api/character/x/union-raiders").json()
    assert d["raiders"] >= d["known"] > 0
    rows = d["rows"]
    assert rows and [r["delta_pct"] for r in rows] == sorted((r["delta_pct"] for r in rows), reverse=True)
    assert all(r["kind"] in ("raise", "new") and r["level"] in (140, 200, 250) for r in rows)
    assert "나무위키" in d["note"] and "칸" in d["note"]


def test_item_icons_are_nexon_urls_and_cover_known_items(tmp_path, clock):
    """템 아이콘(2026-12-02 사용자: 글자만 말고 그림으로): 넥슨 API의 item_icon을 모은 표 — 넥슨 주소만, 우리 템 목록 대부분을 덮는다."""
    from engine.market.swaps import BASES
    d = make(tmp_path, clock).get("/api/item-icons").json()
    assert "넥슨 Open API" in d["_source"]
    icons = d["icons"]
    assert all(u.startswith("https://open.api.nexon.com/static/maplestory/") for u in icons.values())
    assert sum(1 for n in BASES if n in icons) >= 0.95 * len(BASES)
    assert "아케인심볼 : 소멸의 여로" in icons                         # 심볼도 있다(심볼 강화 줄)
    # 링크 스킬(2026-12-03 화면 평가 27회차): '링크:이름' 키로만 — 짧은 링크 이름이 템 이름 앞부분 일치에 걸리지 않게
    assert "링크:퍼미에이트" in icons and "링크:데몬스 퓨리" in icons
    assert "노블레스" not in icons and "무아" not in icons


def test_derive_item_icons_collects_link_skill_icons_under_link_prefix():
    from tools.derive_item_icons import collect
    u = "https://open.api.nexon.com/static/maplestory/skill/icon/X"
    b = {"character/link-skill": {"date": None, "character_link_skill": [{"skill_name": "퍼미에이트", "skill_icon": u}],
                                  "character_owned_link_skill": {"skill_name": "판단", "skill_icon": u},
                                  "character_link_skill_preset_1": [{"skill_name": "노블레스", "skill_icon": "http://elsewhere/x"}]}}
    assert collect([b]) == {"링크:퍼미에이트": u}   # 넥슨 주소가 아닌 것·목록이 아닌 칸은 건너뛴다


def test_budget_roadmap_takes_owned_cubes(tmp_path, clock):
    """2026-12-07 사용자: '골드·실버·브론즈 에디셔널은 교불이라 가진 개수만 적고' — cubes='골드:300,실버:20'."""
    c = make(tmp_path, clock, source=lambda _: bundle("레테"))
    got = c.get("/api/character/x/budget-roadmap", params={"cubes": "골드:300,실버:20"}).json()
    assert got["owned_cubes"] == {"골드": 300, "실버": 20} and set(got["owned_used"]) == {"골드", "실버"}
    assert "owned_cubes" not in c.get("/api/character/x/budget-roadmap").json()
    bad = c.get("/api/character/x/budget-roadmap", params={"cubes": "다이아:3"})
    assert bad.status_code == 400 and bad.json()["code"] == "BAD_CUBES"
