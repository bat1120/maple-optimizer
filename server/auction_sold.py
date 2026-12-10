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


OUTLIER_RATIO = 0.1   # 같은 이름·같은 성 판매가 중앙값의 이 비율 미만이면 뺀다
OUTLIER_MIN = 5       # 그 묶음에 판매 기록이 이만큼은 있어야 중앙값을 믿는다


def drop_outliers(rows: list[dict]) -> list[dict]:
    """비정상적으로 싸게 팔린 기록을 뺀다(2026-12-10 사용자: '진행해'): 21성 아케인셰이드 어깨장식이 190만(중앙값 107억)에 팔린 기록이
    계획 맨 앞에 '190만에 사기'로 나왔다 — 실수로 올렸거나 지인 거래로 보이는 값은 시세가 아니다. 12-08 수집본에서는 방어구·장신구 8,101건 중
    12건이 걸린다. 보조무기는 종류·잠재에 따라 값 차이가 커서 건드리지 않는다 — 블레이드만 예외로 거른다(2026-12-11): 스타포스가 붙는 템이라
    방어구처럼 이름·성으로 값이 묶이고, 18성 아케인셰이드 블레이드가 140만(중앙값 185억)에 팔린 기록이 빈 칸 채우기 맨 앞에 나왔다."""
    import statistics

    def skip(r):
        return (r.get("category") == "보조무기" and r.get("equip_type") != "블레이드") or not r.get("price")
    groups: dict[tuple, list[float]] = {}
    for r in rows:
        if not skip(r):
            groups.setdefault((r.get("name"), r.get("starforce") or 0), []).append(r["price"])
    floor = {k: statistics.median(v) * OUTLIER_RATIO for k, v in groups.items() if len(v) >= OUTLIER_MIN}
    return [r for r in rows if skip(r) or r["price"] >= floor.get((r.get("name"), r.get("starforce") or 0), 0)]


def load(path: pathlib.Path = PATH) -> list[dict]:
    if not path.exists():
        return []
    rows = json.loads(path.read_text(encoding="utf-8"))["rows"]
    for r in rows:
        r.pop("flame", None)  # 중복 판정용으로만 남긴 값 — 소비처는 total을 쓴다
    return drop_outliers(rows)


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
