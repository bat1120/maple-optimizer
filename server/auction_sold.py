"""경매장 판매 완료 시세(engine/data/auction_sold.json)를 지금 시세에 더한다(2026-12-07 사용자: '반영해').

- 파일은 tools/import_auction_sold.py가 경매장 시세 탭 화면에서 읽은 판매 완료 매물로 만든다(관측 기록과 같은 행 모양,
  source='경매장 판매 완료', sold=True, seen_at=판매일).
- 관측 기록처럼 최근 30일 판매만 쓴다 — 새로 모으지 않으면 판매일이 지나며 저절로 빠진다. 미래 날짜는 쓰지 않는다.
- DB에는 쓰지 않는다(배포한 파일 그대로). 관측 기록 rows()와 합쳐 같은 소비처(경로 비교·로드맵·계획·컨설팅)가 읽는다.
"""
import json
import pathlib
from collections.abc import Callable

from server.observations import RECENT_SECONDS

PATH = pathlib.Path(__file__).resolve().parents[1] / "engine" / "data" / "auction_sold.json"


def load(path: pathlib.Path = PATH) -> list[dict]:
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    for r in rows:
        r.pop("flame", None)  # 중복 판정용으로만 남긴 값 — 소비처는 total을 쓴다
    return rows


class WithSold:
    """관측 기록 + 판매 완료 시세. rows()만 바꾸고 나머지(record·stats 등)는 관측 기록에 넘긴다."""

    def __init__(self, log, sold: list[dict], clock: Callable[[], float]):
        self._log, self._sold, self._clock = log, sold, clock

    def rows(self, seconds: float = RECENT_SECONDS) -> list[dict]:
        now = self._clock()
        recent = [{**r, "total": dict(r["total"]), "potential_lines": list(r["potential_lines"]), "additional": list(r["additional"])}
                  for r in self._sold if now - seconds < r["seen_at"] <= now]  # 호출자가 고쳐도 원본은 그대로
        return self._log.rows(seconds) + recent

    def __getattr__(self, name):
        return getattr(self._log, name)
