import datetime as dt

import httpx
import pytest

from nexon.client import (
    ENDPOINTS, OPTIONAL_ENDPOINTS, CharacterNotFound, InvalidKey, NexonClient, NexonError, RateLimited, Unavailable, load_api_key,
)


def make_client(handler):
    return NexonClient("test-key", transport=httpx.MockTransport(handler), min_interval=0)


def err(status, code, msg="x"):
    return httpx.Response(status, json={"error": {"name": code, "message": msg}})


def test_sends_key_header_and_returns_ocid():
    seen = {}

    def handler(req):
        seen["key"] = req.headers["x-nxopen-api-key"]
        seen["url"] = str(req.url)
        return httpx.Response(200, json={"ocid": "abc"})

    assert make_client(handler).get_ocid("내신부레테") == "abc"
    assert seen["key"] == "test-key"
    assert seen["url"].startswith("https://open.api.nexon.com/maplestory/v1/id?character_name=")


def test_unknown_name_raises_character_not_found():
    c = make_client(lambda req: err(400, "OPENAPI00004", "Please input valid parameter"))
    with pytest.raises(CharacterNotFound):
        c.get_ocid("없는캐릭터")


def test_rate_limit_raises_without_retry():
    calls = []

    def handler(req):
        calls.append(1)
        return err(429, "OPENAPI00007")

    with pytest.raises(RateLimited):
        make_client(handler).get("character/stat", "abc")
    assert len(calls) == 1


@pytest.mark.parametrize("status,code,exc", [
    (400, "OPENAPI00009", Unavailable),
    (400, "OPENAPI00010", Unavailable),
    (503, "OPENAPI00011", Unavailable),
    (400, "OPENAPI00005", InvalidKey),
    (403, "OPENAPI00002", InvalidKey),
    (500, "OPENAPI00001", NexonError),
])
def test_error_codes_map_to_exceptions(status, code, exc):
    with pytest.raises(exc) as info:
        make_client(lambda req: err(status, code)).get("character/stat", "abc")
    assert info.value.code == code
    assert info.value.status == status


def test_error_message_never_contains_key():
    with pytest.raises(NexonError) as info:
        make_client(lambda req: err(400, "OPENAPI00005")).get("character/stat", "abc")
    assert "test-key" not in str(info.value)


def test_date_param_and_lower_bound():
    seen = {}

    def handler(req):
        seen["date"] = req.url.params.get("date")
        return httpx.Response(200, json={"date": "2026-10-01T00:00+09:00", "character_class": "레테", "final_stat": [{"stat_name": "STR", "stat_value": "1"}]})

    c = make_client(handler)
    c.get("character/stat", "abc", dt.date(2026, 10, 1))
    assert seen["date"] == "2026-10-01"
    with pytest.raises(ValueError):
        c.get("character/stat", "abc", dt.date(2023, 12, 20))


def test_empty_day_returns_none():
    body = {"date": "2026-07-01T00:00+09:00", "character_class": None, "final_stat": [], "remain_ap": None}
    assert make_client(lambda req: httpx.Response(200, json=body)).get("character/stat", "abc", dt.date(2026, 7, 1)) is None


def test_zero_values_are_not_empty():
    body = {"date": None, "character_class": "레테", "remain_ap": 0, "final_stat": [{"stat_name": "STR", "stat_value": "0"}]}
    assert make_client(lambda req: httpx.Response(200, json=body)).get("character/stat", "abc") == body


def test_fetch_bundle_calls_all_endpoints():
    paths = []

    def handler(req):
        paths.append(req.url.path)
        if req.url.path.endswith("/id"):
            return httpx.Response(200, json={"ocid": "abc"})
        return httpx.Response(200, json={"date": None, "x": 1})

    b = make_client(handler).fetch_bundle("내신부레테")
    # 기본 + 선택(HEXA 스탯·코어) + 6차 스킬 + 연무장(기록이 없으면 결과는 None) — 2026-10-07 HEXA 경로
    assert list(b) == list(ENDPOINTS) + list(OPTIONAL_ENDPOINTS) + ["character/skill_6", "character/skill_5", "character/skill_hyperpassive",
                                                                     "battle-practice/result"]
    assert b["battle-practice/result"] is None
    assert len(paths) == 1 + len(ENDPOINTS) + len(OPTIONAL_ENDPOINTS) + 4  # 6차 스킬 + 5차 스킬(2026-12-05) + 하이퍼 패시브(2026-11-29) + 연무장 리플레이 목록


def test_load_api_key_prefers_env(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text("NEXON_API_KEY=from-file\n", encoding="utf-8")
    monkeypatch.setenv("NEXON_API_KEY", "from-env")
    assert load_api_key(tmp_path) == "from-env"
    monkeypatch.delenv("NEXON_API_KEY")
    assert load_api_key(tmp_path) == "from-file"


def test_load_api_key_missing_raises(tmp_path, monkeypatch):
    monkeypatch.delenv("NEXON_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        load_api_key(tmp_path)


def test_request_pacing_holds_across_threads():
    """서버는 작업 스레드 여러 개가 같은 클라이언트를 쓴다 — 간격 검사가 겹치면 초당 한도를 넘는다(2026-11-25 운영)."""
    import threading
    import time
    stamps = []

    def handler(request):
        stamps.append(time.monotonic())
        return httpx.Response(200, json={"ok": 1})
    c = NexonClient("test-key", transport=httpx.MockTransport(handler), min_interval=0.05)
    ts = [threading.Thread(target=lambda: c._request("x", {})) for _ in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    stamps.sort()
    assert stamps[-1] - stamps[0] >= 0.05 * 5 * 0.9


def test_find_setting_power_prefers_the_latest_record_over_an_older_higher_one():
    """2026-12-04 실측(행복누림공익, 장비1·하이퍼3·어빌1): 11월 11일 1억 2,246만(에테르넬 17성 4칸) → 그 뒤 장비를 바꿔 같은 프리셋이
    11월 25일 7,749만, 12월 1일 6,470만. 화면은 11월 11일 값을 보여 줬다 — 지금 장비에 가까운 12월 1일 값이어야 한다."""
    from nexon.client import find_setting_power
    today = dt.date(2026, 12, 4)
    days = {"2026-12-03": (53603476, 2), "2026-12-02": (53603476, 2), "2026-12-01": (64701507, 1), "2026-11-30": (47200386, 2),
            "2026-11-25": (77494325, 1), "2026-11-11": (122468433, 1), "2026-11-08": (122403310, 1)}

    def handler(req):
        path, q = req.url.path.rsplit("/v1/", 1)[1], dict(req.url.params)
        if path == "id":
            return httpx.Response(200, json={"ocid": "abc"})
        row = days.get(q.get("date"))
        if path == "character/stat":
            return httpx.Response(200, json={"final_stat": [{"stat_name": "전투력", "stat_value": str(row[0])}] if row else []})
        if row is None:
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"character/item-equipment": {"preset_no": row[1], "item_equipment": [{}]},
                                         "character/hyper-stat": {"use_preset_no": "3"},
                                         "character/ability": {"preset_no": 1}}[path])

    assert find_setting_power(make_client(handler), "x", 1, 3, 1, today) == {"value": 64701507, "date": "2026-12-01"}


def test_find_setting_power_returns_the_latest_days_record_worn_with_that_setting():
    """2026-11-30 사용자: 큰 숫자는 보스 세팅 '전투력'이어야 한다. 세팅별 전투력은 넥슨이 주지 않아, 지난 날들의 전투력 기록에서
    그 세팅(장비·하이퍼·어빌 프리셋)을 끼고 있던 가장 최근 날을 찾는다(실측: 내신부레테 2·3·2 → 11월 17일 1억 7,768만)."""
    from nexon.client import find_setting_power
    today = dt.date(2026, 11, 30)
    # 날짜 → (전투력, 장비, 하이퍼, 어빌). 어제는 아직 자료가 없다(넥슨 오류). 17일·9일이 보스 세팅, 20일은 전투력이 높지만 다른 세팅
    days = {"2026-11-28": (95378865, 1, 1, 1), "2026-11-20": (190000000, 3, 3, 2), "2026-11-17": (177685644, 2, 3, 2),
            "2026-11-09": (171000000, 2, 3, 2), "2026-11-05": (95404621, 1, 1, 1)}
    calls = []

    def handler(req):
        path, q = req.url.path.rsplit("/v1/", 1)[1], dict(req.url.params)
        calls.append(path)
        if path == "id":
            return httpx.Response(200, json={"ocid": "abc"})
        if q.get("date") == "2026-11-29":
            return err(400, "OPENAPI00009")
        row = days.get(q.get("date"))
        if path == "character/stat":
            return httpx.Response(200, json={"final_stat": [{"stat_name": "전투력", "stat_value": str(row[0])}] if row else []})
        if row is None:
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"character/item-equipment": {"preset_no": row[1], "item_equipment": [{}]},
                                         "character/hyper-stat": {"use_preset_no": str(row[2])},
                                         "character/ability": {"preset_no": row[3]}}[path])

    c = make_client(handler)
    assert find_setting_power(c, "x", 2, 3, 2, today) == {"value": 177685644, "date": "2026-11-17"}
    # 최근 날부터: 28일(장비 1 — 다름) → 20일(장비 3 — 다름) → 17일(같음). 장비가 다르면 하이퍼·어빌은 부르지 않는다
    assert calls.count("character/stat") == 30 and calls.count("character/item-equipment") == 3
    assert calls.count("character/hyper-stat") == 1 and calls.count("character/ability") == 1
    assert find_setting_power(c, "x", 3, 1, 1, today) is None                                       # 그 세팅으로 나온 날이 없다
    # 같은 세팅이 여러 날이면 전투력이 높은 날이 아니라 가장 최근 날(2026-12-04: 높은 쪽을 고르면 예전 장비의 기록이 나왔다)
    assert find_setting_power(c, "x", 1, 1, 1, today) == {"value": 95378865, "date": "2026-11-28"}

    def limited(req):
        return httpx.Response(200, json={"ocid": "abc"}) if req.url.path.endswith("/id") else err(429, "OPENAPI00007")
    with pytest.raises(RateLimited):                                                                # 한도는 '없음'이 아니다
        find_setting_power(make_client(limited), "x", 2, 3, 2, today)


# ── 2026-12-03 보안 점검: 하루 넥슨 호출 몫. 뒤에서 도는 작업은 60%까지, 나머지는 사람이 직접 하는 조회 몫 ──
def test_daily_budget_keeps_a_share_for_people():
    from nexon.client import DailyBudget, DailyCapReached, RateLimited, background_calls
    now = [1_800_000_000.0]
    calls = []
    b = DailyBudget(10, 0.6, clock=lambda: now[0])
    c = NexonClient("test-key", transport=httpx.MockTransport(lambda r: calls.append(r) or httpx.Response(200, json={"ocid": "o"})),
                    min_interval=0, budget=b)
    with background_calls():
        for _ in range(6):
            c.get_ocid("레테")
        with pytest.raises(DailyCapReached):                        # 뒤 작업은 10 × 0.6 = 6번에서 멈춘다
            c.get_ocid("레테")
    for _ in range(4):
        c.get_ocid("레테")                                          # 사람이 하는 조회는 남은 4번을 쓴다
    with pytest.raises(RateLimited):                                # 넥슨 초과와 같게 다룬다(받아 둔 값으로 답하는 경로)
        c.get_ocid("레테")
    assert len(calls) == 10 and b.used() == 10                      # 막힌 호출은 넥슨에 나가지 않았다
    now[0] += 86400
    c.get_ocid("레테")                                              # 다음 날(한국 시간)엔 다시 0부터
    assert b.used() == 1
