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
    for name, ok in (("하이네스 워리어헬름", "전사"), ("이글아이 던위치로브", "마법사"), ("트릭스터 레인져팬츠", "궁수"),
                     ("하이네스 어새신보닛", "도적"), ("이글아이 원더러코트", "해적")):     # 루타비스도 이름의 직업 단어로
        assert job_fits(name, [ok]) and not job_fits(name, ["전사" if ok != "전사" else "마법사"])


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


def test_convert_secondary_by_type():
    # 보조무기 종류별 수집(2026-12-08): 칸은 '보조무기', 종류는 실측 표의 부위(넥슨 API) — 표에 없으면 경매장 종류 이름
    sec = {"p": 3_000_000_000, "d": "2026-12-08", "s": 0, "nm": "파사부", "f": {}, "sc": {}, "pg": "레전드리",
           "pl": ["공격력 +12%", "공격력 +9%", "보스 몬스터 데미지 +30%"], "ag": "에픽", "al": ["공격력 +6%"],
           "q": "부적", "src": "secleg_부적", "lv": 100}
    r = convert(sec)
    assert r["category"] == "보조무기" and r["equip_type"] == r["part"] == "부적" and r["total"]
    path = convert({**sec, "nm": "얼티밋 패스", "q": "패스", "src": "secleg_패스"})
    # 2026-12-11: 얼티밋 패스는 경매장 툴팁으로 기본 옵션을 쟀다(engine/data/secondary_bases.json) — 전에는 몰라서 합계가 비어 있었다
    assert path["equip_type"] == "패스 오브 어비스" and path["total"] == {"STR": 10, "DEX": 10, "ATK": 3}
    unknown = convert({**sec, "nm": "극한의 포스실드", "q": "포스실드", "src": "secleg_포스실드"})   # 성장형 — 여전히 모른다
    assert unknown["equip_type"] == "포스실드" and unknown["total"] == {}   # 기본 스탯을 몰라 합계를 비운다(시세에만)
    assert convert({**sec, "nm": "진리의 노바의 정수", "q": "노바의 정수", "src": "secleg_노바의 정수"})["equip_type"] == "용의 정수"
    book = convert({**sec, "nm": "적녹의 서 <종장>", "q": "마도서", "src": "secleg_마도서"})   # 2026-12-08 실측(INT·LUK 10, 마력 3)
    assert book["equip_type"] == "마도서" and book["total"]["MATK"] >= 3 and book["total"]["INT"] >= 10
    rows, _ = _listings([unknown], ["도적"])
    assert rows == []                                                            # 합계가 없으면 경로 비교에는 안 쓴다
    assert convert({**sec, "nm": "표에 없는 이름", "src": None, "cat": "보조무기", "q": "검색어"}) is None  # 종류 검색이 아니면 q를 믿지 않는다
    assert convert({**BELT})["equip_type"] is None and convert(BELT)["category"] == "벨트"


def test_market_price_uses_same_secondary_type_only():
    from engine.market.recommend import _market
    from engine.stats.snapshot import Item, StatBlock
    it = Item(slot="보조무기", part="부적", name="파사부", starforce=0, stats=StatBlock())
    tier = {"target": ["공격력 +12%"], "delta_pct": 1.0}
    rows = [{"category": "보조무기", "name": n, "equip_type": t, "starforce": 0, "potential_lines": ["공격력 +12%"],
             "price": p, "seen_at": 1} for n, t, p in (("파사부", "부적", 10e8), ("퍼펙트 렐릭", "렐릭", 1e8), ("옛 기록", None, 1e8))]
    m = _market(rows, "보조무기", "잠재", it, tier, 290, ("도적",))
    assert m["count"] == 1 and m["min"] == 10e8                                  # 렐릭·종류 모름은 부적 시세에 섞이지 않는다


def test_far_too_cheap_sales_are_not_prices():
    """2026-12-10: 21성 아케인셰이드 어깨장식이 190만(같은 성 중앙값 107억)에 팔린 기록이 계획 맨 앞에 '190만에 사기'로 나왔다."""
    from server.auction_sold import drop_outliers
    row = lambda price, star=21, name="아케인셰이드 나이트숄더", cat="어깨장식": {"category": cat, "name": name, "starforce": star, "price": price}  # noqa: E731
    normal = [row(p) for p in (9e9, 10e9, 10.5e9, 11e9, 12e9, 3e9)]
    assert drop_outliers(normal + [row(1_900_000)]) == normal                  # 중앙값의 10% 미만만 뺀다(3억/105억 = 29%는 남는다)
    few = [row(9e9, 20), row(10e9, 20), row(1_900_000, 20)]
    assert drop_outliers(few) == few                                            # 기록이 5건 미만이면 중앙값을 믿지 않는다
    sec = [row(p, 0, "어떤 보조무기", "보조무기") for p in (9e9, 10e9, 11e9, 12e9, 13e9, 1e6)]
    assert drop_outliers(sec) == sec                                            # 보조무기는 건드리지 않는다
    # 블레이드만 예외(2026-12-11): 스타포스가 붙어 이름·성으로 값이 묶인다 — 18성 블레이드 140만 같은 기록은 시세가 아니다
    blades = [{"category": "보조무기", "equip_type": "블레이드", "name": "아케인셰이드 블레이드", "starforce": 18, "price": p}
              for p in (18_000_000_000, 18_500_000_000, 19_000_000_000, 20_000_000_000, 2_600_000_000, 1_400_000)]
    assert [r["price"] for r in drop_outliers(blades)] == [18_000_000_000, 18_500_000_000, 19_000_000_000, 20_000_000_000, 2_600_000_000]
    kept = load()
    assert not any(r["name"] == "아케인셰이드 나이트숄더" and r["starforce"] == 21 and r["price"] < 1e8 for r in kept)


def test_convert_new_collector_rows_gloves_and_wear_job():
    # 2026-12-10 수집기: 종류 선택 검색 줄은 q가 'mo_sec_<종류>', 툴팁의 '착용 직업' 줄(jb)을 같이 읽는다
    sec = {"p": 3_000_000_000, "d": "2026-12-10", "s": 0, "nm": "얼티밋 패스", "f": {}, "sc": {}, "pg": "레전드리",
           "pl": ["공격력 +12%"], "ag": "에픽", "al": ["공격력 +6%"], "q": "mo_sec_패스", "jb": "아크", "lv": 100}
    r = convert(sec)
    assert r["category"] == "보조무기" and r["equip_type"] == "패스 오브 어비스" and r["wear_job"] == "아크"
    # 장갑: 기본 옵션이 공격력·마력 중 하나뿐인 직업 장갑은 그쪽으로 5·7·9…성 추가 공격력을 센다(전에는 장갑을 통째로 뺐다)
    glove = {"p": 500_000_000, "d": "2026-12-10", "nm": "아케인셰이드 메이지글러브", "f": {"INT": 60}, "sc": {}, "pg": "유니크",
             "pl": ["INT +9%"], "al": [], "q": "mo_name_아케인셰이드 메이지글러브"}
    g0, g17 = convert({**glove, "s": 0}), convert({**glove, "s": 17})
    assert g0["category"] == "장갑" and g0["wear_job"] is None and g0["total"]["MATK"] == 9   # 기본 마력 9
    assert g17["total"]["MATK"] > g0["total"]["MATK"] + 7 and g17["total"].get("ATK", 0) < g17["total"]["MATK"]  # 보너스 7성은 마력에
    knight = convert({**glove, "nm": "아케인셰이드 나이트글러브", "f": {"STR": 60}, "pl": ["STR +9%"], "s": 17})
    assert knight["total"]["ATK"] > knight["total"].get("MATK", 0)


def test_secondary_base_table_matches_api_bases_and_fills_totals():
    """2026-12-11: 실측 표(item_bases)에 없는 보조무기의 기본 옵션을 경매장 툴팁으로 재서 넣었다(engine/data/secondary_bases.json).
    전에는 합계가 비어 메달·로자리오 등 31종이 구매 후보에서 통째로 빠졌다(히어로 빈 보조무기 칸이 안 채워졌다)."""
    from import_auction_sold import API_TO_TOTAL, BASES, SEC_BASES
    both = [n for n in SEC_BASES if n in BASES]
    assert len(both) >= 9   # 두 표에 다 있는 템은 값이 같아야 한다(툴팁 읽기가 넥슨 API 실측과 일치)
    for n in both:
        api = {API_TO_TOTAL[k]: v for k, v in BASES[n]["base"].items() if k in API_TO_TOTAL and v}
        assert api == SEC_BASES[n]["total"] and BASES[n]["level"] == SEC_BASES[n]["level"], n
    row = {"p": 1_600_000_000, "d": "2026-12-10", "s": 0, "f": {}, "sc": {}, "pg": "레전드리", "pl": ["공격력 +12%"], "al": [], "lv": 100}
    medal = convert({**row, "nm": "버츄스 메달", "q": "mo_sec_메달", "jb": "히어로 직업군"})
    assert medal["total"] == {"STR": 10, "DEX": 10, "ATK": 3} and medal["base_known"] is True and medal["level"] == 100
    evolving = convert({**row, "nm": "이볼빙 버츄스 메달", "q": "mo_sec_메달", "jb": "히어로 직업군"})
    assert evolving["total"]["ATK"] == 5
    card = convert({**row, "nm": "데르니에 카르트", "q": "mo_sec_카드", "jb": "팬텀"})   # 기본 옵션이 아예 없는 템
    assert card["total"] == {} and card["base_known"] is True
    grown = convert({**row, "nm": "극한의 포스실드", "q": "mo_sec_포스실드", "jb": "데몬 직업군"})   # 성장형은 매물마다 달라 표에 없다
    assert grown["total"] == {} and "base_known" not in grown
    kept, _ = _listings([medal, card, grown], ("전사", "도적"))
    assert sorted(o["name"] for o in kept) == ["데르니에 카르트", "버츄스 메달"]   # 합계가 없어도 base_known이면 경로 비교에 쓴다


def test_blade_total_matches_tooltips_and_api():
    """2026-12-11 사용자: '블레이드 보조무기 블레이드 있지않아?' — 블레이드는 스타포스·주문서가 붙어 매물마다 합계를 계산한다.
    기대값은 경매장 툴팁 실측(아케인셰이드 블레이드)과 픽스처 듀얼블레이더의 25성 블레이드(넥슨 API)."""
    from import_auction_sold import blade_total
    assert blade_total("아케인셰이드 블레이드", 0, {}) == {"LUK": 65, "ATK": 140}
    assert blade_total("아케인셰이드 블레이드", 0, {"LUK": 36, "공격력": 81}) == {"LUK": 101, "ATK": 221}
    assert blade_total("아케인셰이드 블레이드", 12, {}) == {"LUK": 96, "DEX": 31, "ATK": 184}
    assert blade_total("아케인셰이드 블레이드", 22, {}) == {"LUK": 210, "DEX": 145, "ATK": 298}
    # 17성·주문서 LUK 36: LUK 65+36+70 = 171, DEX 70(툴팁 실측). 주문서에 STR이 있으면 16성부터 몫만 오른다(23성 STR 27+105 = 132)
    t17 = blade_total("아케인셰이드 블레이드", 17, {"LUK": 36, "공격력": 81})
    assert t17["LUK"] == 171 and t17["DEX"] == 70 and "STR" not in t17
    assert blade_total("아케인셰이드 블레이드", 23, {"STR": 27, "LUK": 27, "DEX": 27, "공격력": 81})["STR"] == 132
    # 무기 방식 스타포스 공격력: 픽스처의 아스트라 블레이드(기본 225 + 주문서 90, 25성 → 스타포스 공격력 325)와 같은 식
    from engine.enhance.starforce_stats import cumulative
    from engine.stats.model import StatBlock
    from engine.stats.snapshot import Item
    astra = Item(slot="무기", part="블레이드", name="x", starforce=25, stats=StatBlock(), level=200, scroll_attack={"ATK": 315})
    assert cumulative(astra, 25) == {"STAT": 145, "ATK": 325}
    row = {"p": 17_000_000_000, "d": "2026-12-10", "s": 17, "nm": "아케인셰이드 블레이드", "f": {}, "sc": {"LUK": 36, "공격력": 81},
           "pg": "레전드리", "pl": ["보스 몬스터 데미지 +40%"], "al": [], "lv": 200, "jb": "듀얼블레이드 직업군", "q": "mo_sec_블레이드"}
    r = convert(row)
    assert r["equip_type"] == "블레이드" and r["level"] == 200 and r["starforce"] == 17 and r["total"] == t17
    assert convert({**row, "nm": "쟈이힌 블레이드"})["total"] == {}   # 표에 없는 블레이드는 여전히 시세에만

