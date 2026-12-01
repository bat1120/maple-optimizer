"""의견 보내기(2026-12-02 사용자: 의견 창을 만들어 하루에 한 번 종합해 반영)."""
from fastapi.testclient import TestClient

from helpers import bundle
from server.admin import make_password_hash
from server.app import create_app
from server.feedback import FEEDBACK_DAILY, MAX_TEXT


def _app(tmp_path, now):
    return TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3"), clock=lambda: now[0],
                                 admin_password_hash=make_password_hash("pw", iterations=1000), session_secret="s" * 32))


def test_feedback_is_saved_and_only_admin_reads_it(tmp_path):
    now = [1_800_000_000.0]
    c = _app(tmp_path, now)
    assert c.post("/api/feedback", json={"text": "  업그레이드 탭 숫자가 이상해요  ", "page": "upgrade"}).json() == {"ok": True}
    assert c.get("/api/admin/feedback").status_code == 401                 # 관리자만 읽는다
    c.post("/api/admin/login", json={"password": "pw"})
    items = c.get("/api/admin/feedback").json()["items"]
    assert [(x["text"], x["page"]) for x in items] == [("업그레이드 탭 숫자가 이상해요", "upgrade")]
    assert set(items[0]) == {"id", "at", "page", "text"}                    # 보낸 곳(해시)은 돌려주지 않는다
    now[0] += 2 * 86400
    c.post("/api/admin/login", json={"password": "pw"})                     # 이틀 뒤라 로그인이 끝났다
    assert c.get("/api/admin/feedback", params={"days": 1}).json()["items"] == []   # 최근 하루만
    assert len(c.get("/api/admin/feedback", params={"days": 3}).json()["items"]) == 1


def test_feedback_rejects_empty_too_long_and_flooding(tmp_path):
    now = [1_800_000_000.0]
    c = _app(tmp_path, now)
    assert c.post("/api/feedback", json={"text": "   "}).status_code == 422
    assert c.post("/api/feedback", json={"text": "가" * (MAX_TEXT + 1)}).status_code == 422
    for _ in range(FEEDBACK_DAILY):
        assert c.post("/api/feedback", json={"text": "좋아요"}).status_code == 200
    assert c.post("/api/feedback", json={"text": "좋아요"}).status_code == 429
    now[0] += 86400                                                         # 다음 날이면 다시
    assert c.post("/api/feedback", json={"text": "좋아요"}).status_code == 200


def test_raw_ip_is_not_stored(tmp_path):
    import sqlite3
    now = [1_800_000_000.0]
    _app(tmp_path, now).post("/api/feedback", json={"text": "의견"})
    row = sqlite3.connect(tmp_path / "c.sqlite3").execute("SELECT who FROM feedback").fetchone()
    assert "testclient" not in row[0] and len(row[0]) == 64                 # 날짜별 HMAC 해시만
