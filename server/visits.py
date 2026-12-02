"""방문자 세기(2026-12-02 사용자: 자체 카운터). 쿠키·IP·닉네임을 남기지 않는다.

- 방문자: 하루(KST) 안에서 같은 곳(IP)을 한 명으로 — IP 대신 날짜가 들어간 HMAC 해시만 저장(화면 분석 한도와 같은 방식).
  같은 와이파이를 쓰는 사람은 한 명으로 셀 수 있고, 날이 바뀌면 같은 사람도 새로 센다.
- 화면 열람: 화면 이름(첫 화면·요약·업그레이드·계산기…)별 하루 횟수. 브라우저가 화면을 열 때 보낸다(스크립트를 돌리지 않는 검색 로봇은 안 센다).
- 캐릭터 조회: 하루에 조회된 서로 다른 캐릭터 수 — 닉네임 대신 날짜가 들어간 해시만.
"""
import datetime as dt
import pathlib
import sqlite3
import threading
from typing import Callable

PAGES = ("home", "calc", "character:summary", "character:upgrade", "character:calc")
KST = dt.timezone(dt.timedelta(hours=9))


class VisitStore:
    def __init__(self, path: str, clock: Callable[[], float]):
        pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._lock = threading.Lock()
        self._db.execute("CREATE TABLE IF NOT EXISTS visit_who (day TEXT, who TEXT, PRIMARY KEY (day, who))")
        self._db.execute("CREATE TABLE IF NOT EXISTS visit_pages (day TEXT, page TEXT, n INTEGER, PRIMARY KEY (day, page))")
        self._db.execute("CREATE TABLE IF NOT EXISTS visit_lookups (day TEXT, name TEXT, PRIMARY KEY (day, name))")
        self._clock = clock

    def day(self, at: float | None = None) -> str:
        return dt.datetime.fromtimestamp(self._clock() if at is None else at, KST).date().isoformat()

    def page(self, who: str, page: str) -> None:
        if page not in PAGES:
            return
        d = self.day()
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO visit_who VALUES (?, ?)", (d, who))
            self._db.execute("INSERT INTO visit_pages VALUES (?, ?, 1) ON CONFLICT(day, page) DO UPDATE SET n = n + 1", (d, page))
            self._db.commit()

    def lookup(self, name_hash: str) -> None:
        with self._lock:
            self._db.execute("INSERT OR IGNORE INTO visit_lookups VALUES (?, ?)", (self.day(), name_hash))
            self._db.commit()

    def summary(self, days: int = 30) -> list[dict]:
        """최근 days일(오늘 포함), 새 날짜부터: 방문자·화면 열람(화면별)·조회된 캐릭터 수."""
        today = dt.datetime.fromtimestamp(self._clock(), KST).date()
        out = []
        with self._lock:
            for k in range(max(1, min(days, 365))):
                d = (today - dt.timedelta(days=k)).isoformat()
                who = self._db.execute("SELECT COUNT(*) FROM visit_who WHERE day = ?", (d,)).fetchone()[0]
                pages = dict(self._db.execute("SELECT page, n FROM visit_pages WHERE day = ?", (d,)).fetchall())
                names = self._db.execute("SELECT COUNT(*) FROM visit_lookups WHERE day = ?", (d,)).fetchone()[0]
                out.append({"day": d, "visitors": who, "views": sum(pages.values()), "pages": pages, "characters": names})
        return out
