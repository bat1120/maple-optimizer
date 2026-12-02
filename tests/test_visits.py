"""방문자 세기(2026-12-02 사용자: 자체 카운터) — 쿠키·IP·닉네임을 남기지 않는다."""
import sqlite3

from fastapi.testclient import TestClient

from helpers import bundle
from server.admin import make_password_hash
from server.app import create_app


def _app(tmp_path, now):
    return TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3"), clock=lambda: now[0],
                                 admin_password_hash=make_password_hash("pw", iterations=1000), session_secret="s" * 32))


def test_counts_visitors_views_and_characters_per_day(tmp_path):
    now = [1_800_000_000.0]
    c = _app(tmp_path, now)
    for page in ("home", "character:summary", "character:upgrade", "character:upgrade"):
        assert c.post("/api/hit", json={"page": page}).json() == {"ok": True}
    c.post("/api/hit", json={"page": "admin"})                      # 모르는 화면(관리자 등)은 세지 않는다
    c.get("/api/character/레테")
    c.get("/api/character/레테")                                     # 같은 캐릭터는 하루 한 번
    assert c.get("/api/admin/stats").status_code == 401              # 관리자만
    c.post("/api/admin/login", json={"password": "pw"})
    today = c.get("/api/admin/stats", params={"days": 2}).json()["days"][0]
    assert today["visitors"] == 1 and today["views"] == 4 and today["characters"] == 1
    assert today["pages"] == {"home": 1, "character:summary": 1, "character:upgrade": 2}
    now[0] += 86400                                                  # 다음 날: 같은 사람도 새로
    c.post("/api/hit", json={"page": "home"})
    c.post("/api/admin/login", json={"password": "pw"})
    days = c.get("/api/admin/stats", params={"days": 2}).json()["days"]
    assert [d["visitors"] for d in days] == [1, 1] and days[0]["views"] == 1


def test_no_ip_or_nickname_is_stored(tmp_path):
    now = [1_800_000_000.0]
    c = _app(tmp_path, now)
    c.post("/api/hit", json={"page": "home"})
    c.get("/api/character/레테")
    db = sqlite3.connect(tmp_path / "c.sqlite3")
    rows = [str(r) for t in ("visit_who", "visit_lookups") for r in db.execute(f"SELECT * FROM {t}")]
    assert rows and not any("testclient" in r or "레테" in r for r in rows)


def test_hits_do_not_use_up_the_calculation_rate_limit(tmp_path):
    now = [1_800_000_000.0]
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3"), clock=lambda: now[0], rate_limit=3))
    for _ in range(10):
        assert c.post("/api/hit", json={"page": "home"}).status_code == 200
    assert c.get("/api/character/레테").status_code == 200           # 방문 세기 10번 뒤에도 계산 요청은 된다
