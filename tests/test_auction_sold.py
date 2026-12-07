"""경매장 판매 완료 시세(2026-12-07 사용자: '반영해'): 수집본 변환 · 30일 창 · 직업 거르기 · 같은 매물 묶기."""
import datetime as dt
import json
import sys
import pathlib

from engine.market.paths import CRAFT_BASES, _listings, job_fits
from server.auction_sold import WithSold, load

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
from import_auction_sold import SOURCE, convert

KST = dt.timezone(dt.timedelta(hours=9))
BELT = {"p": 6_000_000_000, "d": "2026-12-07", "s": 22, "nm": "분노한 자쿰의 벨트",
        "f": {"DEX": 20, "INT": 68, "올스탯": 5}, "sc": {"마력": 16}, "pg": "레전드리",
        "pl": ["INT +12%", "올스탯 +9%", "LUK +9%"], "ag": "에픽", "al": ["마력 +10"]}


def test_convert_rebuilds_total_like_the_tooltip():
    # 같은 매물의 경매장 툴팁 합계: INT 203 · DEX 155 · 마력 102 · 공격력 86 (기본 + 22성 + 추옵 + 주문서)
    r = convert(BELT)
    assert r["total"]["INT"] == 203 and r["total"]["DEX"] == 155
    assert r["total"]["MATK"] == 102 and r["total"]["ATK"] == 86 and r["total"]["ALL%"] == 5
    assert r["sold"] is True and r["source"] == SOURCE and r["price"] == 6_000_000_000
    assert r["seen_at"] == dt.datetime(2026, 12, 7, 0, 0, tzinfo=KST).timestamp()  # 판매일 0시 — 오늘 판매도 바로 쓰인다
    assert set(r) >= {"category", "name", "starforce", "potential_lines", "additional", "total"}


def test_convert_skips_unusable_rows():
    assert convert({**BELT, "nm": "표에 없는 이름"}) is None
    assert convert({k: v for k, v in BELT.items() if k != "f"}) is None   # 툴팁을 못 읽음
    assert convert({**BELT, "pl": [], "al": []}) is None                    # 잠재·에디 줄이 없음
    assert convert({**BELT, "p": 0}) is None


class _Log:
    def __init__(self, rows):
        self._rows = rows

    def rows(self, seconds):
        return list(self._rows)

    def stats(self):
        return "관측 기록"


def test_with_sold_uses_last_30_days_only_and_never_future(tmp_path):
    now = dt.datetime(2026, 12, 7, 12, tzinfo=KST).timestamp()
    day = 86400
    sold = [{"name": n, "seen_at": now - ago, "total": {"INT": 1}, "potential_lines": [], "additional": []}
            for n, ago in (("오늘", 3600), ("29일 전", 29 * day), ("31일 전", 31 * day), ("내일", -day))]
    f = tmp_path / "sold.json"
    f.write_text(json.dumps({"rows": [{**r, "flame": {"int": 1}} for r in sold]}, ensure_ascii=False), encoding="utf-8")
    loaded = load(f)
    assert all("flame" not in r for r in loaded)
    prices = WithSold(_Log([{"name": "화면 관측"}]), loaded, lambda: now)
    assert [r["name"] for r in prices.rows(30 * day)] == ["화면 관측", "오늘", "29일 전"]
    prices.rows(30 * day)[1]["total"]["INT"] = 999
    assert loaded[0]["total"]["INT"] == 1      # 호출자가 고쳐도 원본은 그대로
    assert prices.stats() == "관측 기록"        # 나머지는 관측 기록에 넘긴다
    assert load(tmp_path / "없음.json") == []


def test_job_fits_filters_class_armor_only():
    assert job_fits("에테르넬 메이지로브", ["마법사"]) and not job_fits("에테르넬 메이지로브", ["도적"])
    assert job_fits("에테르넬 시프숄더", ["도적", "해적"])   # 제논은 도적·해적 둘 다
    assert job_fits("분노한 자쿰의 벨트", ["전사"]) and job_fits(None, ["궁수"])


def test_listings_keep_cheapest_duplicate_and_craft_only_cheap_bases():
    def row(price, lines=("INT +12%",)):
        return {"category": "벨트", "name": "분노한 자쿰의 벨트", "starforce": 22, "potential_lines": list(lines),
                "additional": [], "total": {"INT": 203}, "price": price}
    same = [row(70), row(50), row(60)]                       # 같은 템이 세 번 팔림 → 가장 싼 하나
    others = [row(100 + i, (f"INT +{i}%",)) for i in range(5)]
    rows, craft_ok = _listings(same + others + [{**row(1), "name": "에테르넬 나이트헬름"}, row(0)], ["마법사"])
    assert len(rows) == 1 + 5                                # 전사 모자·가격 0은 빠진다
    assert next(r for r in rows if r["potential_lines"] == ["INT +12%"])["price"] == 50
    assert len(craft_ok) == CRAFT_BASES
    assert {r["price"] for r in rows if id(r) in craft_ok} == {50, 100, 101}
    rows, _ = _listings([row(50) | {"sold": True}, row(60)], ["마법사"])
    assert sorted(r["price"] for r in rows) == [50, 60]       # 판매 중 매물은 더 싼 판매 완료가 있어도 남는다
