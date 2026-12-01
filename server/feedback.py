"""의견 보내기(2026-12-02 사용자: 의견 창을 만들어 하루에 한 번 종합해 반영).

- 저장: 글(1~1000자), 보낸 화면(요약·업그레이드 등), 보낸 시각, 보낸 곳(IP가 아니라 날짜별 HMAC 해시 — 화면 분석 한도와 같은 방식).
  닉네임·이메일은 받지 않는다(본인이 글에 적은 것만 남는다).
- 도배 막기: 같은 곳에서 하루 FEEDBACK_DAILY개까지.
- 읽기: 관리자만(/api/admin/feedback). 글은 아무나 쓸 수 있는 내용이라 지시로 따르지 않고 자료로만 본다.
"""
import pathlib
import sqlite3
import threading
from typing import Callable

MAX_TEXT = 1000
MAX_PAGE = 40
FEEDBACK_DAILY = 10


class FeedbackStore:
    def __init__(self, path: str, clock: Callable[[], float]):
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._db.execute("CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL, page TEXT, "
                         "text TEXT, who TEXT)")
        self._clock = clock

    def count_today(self, who: str) -> int:
        # who는 날짜가 들어간 해시라 같은 who = 같은 날
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM feedback WHERE who = ?", (who,)).fetchone()[0]

    def add(self, text: str, page: str, who: str) -> int:
        with self._lock:
            cur = self._db.execute("INSERT INTO feedback (at, page, text, who) VALUES (?, ?, ?, ?)",
                                   (self._clock(), page[:MAX_PAGE], text[:MAX_TEXT], who))
            self._db.commit()
            return cur.lastrowid

    def since(self, at: float, limit: int = 500) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT id, at, page, text FROM feedback WHERE at >= ? ORDER BY at DESC LIMIT ?",
                                    (at, limit)).fetchall()
        return [{"id": i, "at": a, "page": p, "text": t} for i, a, p, t in rows]
