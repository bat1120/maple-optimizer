"""화면 분석 통합: 툴팁을 찾아 원래 크기로 잘라 함께 보내고, 별은 코드가 세고, 이름 오타는 세트 장비 이름으로 바로잡는다."""
import base64
import io
import json
from types import SimpleNamespace as NS

from test_tooltip_image import _frame, _tooltip

from server.vision import _PROMPT, _SCHEMA, analyze_frame

KEYS = ("STR", "DEX", "INT", "LUK", "HP", "ATK", "MATK", "ALL%", "BOSS", "IED", "DMG")


def _url(img):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _listing(name, starforce, tooltip):
    return {"name": name, "category": "장갑", "part": "장갑", "starforce": starforce, "level": 250,
            "potential_grade": "레전드리", "additional_grade": "에픽", "total": {k: None for k in KEYS} | {"STR": 253},
            "breakdown": {k: None for k in KEYS}, "potentials": ["크리티컬 데미지 +8%"], "additional": ["STR +5%"],
            "price": 10_000_000_000, "equipped": False, "tooltip": tooltip}


class FakeClient:
    def __init__(self, listings):
        self.calls, self.listings = [], listings
        self.responses = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        out = {"tooltip_visible": True, "fee_rate": None, "listings": self.listings}
        return NS(output=[], output_text=json.dumps(out, ensure_ascii=False), status="completed",
                  usage=NS(input_tokens=1, output_tokens=1))


def _images(call):
    return [c for c in call["input"][0]["content"] if c["type"] == "input_image"]


def test_schema_asks_which_tooltip_and_prompt_has_example():
    assert "tooltip" in _SCHEMA["properties"]["listings"]["items"]["required"]
    assert "예시" in _PROMPT and "breakdown" in _PROMPT


def test_sends_full_frame_plus_original_size_tooltip_crops():
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    imgs = _images(fake.calls[0])
    assert len(imgs) == 2 and all(i["detail"] == "high" for i in imgs)


def test_starforce_is_replaced_by_counted_stars():
    fake = FakeClient([_listing("에테르넬 나이트글러브", 25, 0)])
    data = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    x = data["listings"][0]
    assert (x["starforce"], x["starforce_ai"], x["starforce_source"]) == (18, 25, "별 세기")


def test_starforce_stays_unverified_when_stars_cannot_be_counted():
    fake = FakeClient([_listing("에테르넬 나이트글러브", 22, None)])
    data = analyze_frame(fake, _url(_frame([])))
    x = data["listings"][0]
    assert x["starforce"] == 22 and x["starforce_source"] == "화면 판독(확인 필요)"
    assert len(_images(fake.calls[0])) == 1


def test_name_misread_is_corrected_with_set_item_names():
    fake = FakeClient([_listing("에테르널 나이트글러브", 18, 0)])
    data = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    x = data["listings"][0]
    assert (x["name"], x["name_read"]) == ("에테르넬 나이트글러브", "에테르널 나이트글러브")


class SeqClient:
    """첫 호출은 매물 판독, 다음 호출은 줄 다시 읽기 응답."""

    def __init__(self, *outputs):
        self.calls, self.outputs = [], list(outputs)
        self.responses = NS(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        return NS(output=[], output_text=json.dumps(self.outputs.pop(0), ensure_ascii=False), status="completed",
                  usage=NS(input_tokens=1, output_tokens=1))


def _with_breakdown(parts):
    x = _listing("고통의 근원", 18, 0)
    x["total"] = {k: None for k in KEYS} | {"STR": 216}
    x["breakdown"] = {k: None for k in KEYS} | {"STR": parts}
    return x


def test_checksum_failure_triggers_focused_reread_that_fixes_small_parts():
    """실측: AI가 괄호 안 작은 값(+1)을 빠뜨려 검산 헛경보 — 그 줄만 다시 읽혀 맞으면 받아들인다."""
    first = {"tooltip_visible": True, "fee_rate": None, "listings": [_with_breakdown([10, 131, 74])]}
    again = {"lines": [{"key": "STR", "total": 216, "parts": [10, 131, 1, 74]}]}
    fake = SeqClient(first, again)
    data = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    x = data["listings"][0]
    assert x["breakdown"]["STR"] == [10, 131, 1, 74] and x["reread"] == ["STR"]
    assert len(fake.calls) == 2 and len(_images(fake.calls[1])) == 1   # 다시 읽기는 그 툴팁 한 장만


def test_reread_that_still_disagrees_keeps_failure():
    first = {"tooltip_visible": True, "fee_rate": None, "listings": [_with_breakdown([10, 131, 74])]}
    again = {"lines": [{"key": "STR", "total": 216, "parts": [10, 131, 70]}]}
    data = analyze_frame(SeqClient(first, again), _url(_frame([((520, 120), _tooltip(lit=18))])))
    from server.vision import checksum_failures
    assert checksum_failures(data["listings"][0]) and data["listings"][0].get("reread") == []


def test_no_reread_when_checksum_passes():
    first = {"tooltip_visible": True, "fee_rate": None, "listings": [_with_breakdown([10, 131, 1, 74])]}
    fake = SeqClient(first)
    analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    assert len(fake.calls) == 1


def test_same_tooltip_again_reuses_previous_reading_without_ai():
    """실측(2026-10-05): 화면 46장 중 쓸모 있는 판독 15개 — 같은 툴팁을 다시 보면 AI를 부르지 않고 이전 판독을 쓴다."""
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    frame = _url(_frame([((520, 120), _tooltip(lit=18))]))
    analyze_frame(fake, frame, cache=cache)
    again = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])), cache=cache)
    assert len(fake.calls) == 1 and again["cached"] is True
    other = analyze_frame(fake, _url(_frame([((520, 120), _tip_with(["LUK +12%", "DEX +9%", "Crit Damage +8%"], lit=7, seed=9))])),
                          cache=cache)  # 글자가 다른 툴팁(별만 다르면 재사용하고 별은 다시 센다 — 아래 테스트)
    assert len(fake.calls) == 2 and other.get("cached") is not True


def test_unchanged_screen_without_tooltip_is_not_sent_again():
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([])
    analyze_frame(fake, _url(_frame([])), cache=cache)
    again = analyze_frame(fake, _url(_frame([])), cache=cache)
    assert len(fake.calls) == 1 and again["cached"] is True


def test_frame_without_tooltip_is_skipped_without_ai_when_tooltips_only():
    """실측(2026-10-05 장비창 훑기): 46장 중 31장이 툴팁 없는 화면이었고 AI도 아무것도 못 읽음 — 보내지 않는다."""
    fake = FakeClient([])
    data = analyze_frame(fake, _url(_frame([])), tooltips_only=True)
    assert len(fake.calls) == 0 and data["listings"] == [] and data["skipped"] == "툴팁 없음"
    analyze_frame(fake, _url(_frame([])), tooltips_only=False)   # 목록 화면도 읽기: 그대로 보낸다
    assert len(fake.calls) == 1


def test_same_tooltip_arriving_concurrently_calls_ai_once():
    """화면이 동시에 여러 장 보내면 같은 툴팁이 읽는 중에 또 온다 — AI는 한 번만 부르고, 뒤에 온 요청은 기다리지 않고
    '판독 중'으로 바로 돌려준다(2026-11-14 실사용: 기다리는 요청이 브라우저 동시 전송 6칸을 다 차지해 다음 매물을 10~20초 못 보냄).
    판독 결과는 먼저 온 요청이 돌려준다."""
    import threading
    import time
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    slow = fake._create
    # AI 판독은 다른 두 요청이 돌아올 때까지 끝나지 않는다 — 전에는 0.3초 잠으로 겹치게 했는데, 느린 CI에서는 뒤 요청이
    # 판독이 끝난 뒤에 도착해(캐시 적중) 가끔 실패했다(2026-11-25 배포 실패). 기대하는 동작은 그대로다
    others_back = threading.Event()
    fake.responses = NS(create=lambda **kw: (others_back.wait(20), slow(**kw))[1])
    frames = [_url(_frame([((520, 120), _tooltip(lit=18))])) for _ in range(3)]
    out = [None] * 3
    ts = [threading.Thread(target=lambda i=i: out.__setitem__(i, analyze_frame(fake, frames[i], cache=cache)))
          for i in range(3)]
    for t in ts:
        t.start()
    deadline = time.monotonic() + 20
    while sum(o is not None for o in out) < 2 and time.monotonic() < deadline:
        time.sleep(0.01)
    others_back.set()
    for t in ts:
        t.join()
    assert len(fake.calls) == 1
    assert sum(o.get("skipped") == "판독 중" and o["listings"] == [] for o in out) == 2
    assert [o["listings"][0]["name"] for o in out if o["listings"]] == ["에테르넬 나이트글러브"]


def _tip_with(lines, lit=18, seed=1):
    """별 줄은 _tooltip 그대로, 본문은 큰 글꼴(실제 툴팁 글자 크기)로 lines를 쓴다. 기본 몸통 12줄 + lines."""
    from PIL import ImageDraw, ImageFont
    t = _tooltip(lit=lit, seed=seed)
    d = ImageDraw.Draw(t)
    d.rectangle([2, 60, t.width - 3, t.height - 3], fill=(50, 57, 66))
    font = ImageFont.load_default(size=15)
    body = [f"STR +{100 + k * 7} ({k} +{k * 3})" for k in range(12)] + list(lines)
    for k, line in enumerate(body):
        d.text((16, 66 + k * 24), line, fill=(235, 235, 235), font=font)
    return t


def test_same_tooltip_on_changing_background_is_reused_by_text():
    """툴팁은 반투명이라 뒤 배경이 비친다 — 대고 있는 동안 0.5초마다 보내도(2026-10-06) 글자가 같으면 AI를 다시 부르지 않는다.
    별 줄(반짝이)은 지문에서 빼고, 재사용할 때 별은 지금 화면에서 다시 센다."""
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    tip = _tip_with(["INT +12%"])
    analyze_frame(fake, _url(_frame([((520, 120), tip)])), cache=cache)
    moved = _tip_with(["INT +12%"], lit=17, seed=5)            # 반짝이·별 바뀜, 1px 이동
    again = analyze_frame(fake, _url(_frame([((521, 121), moved)])), cache=cache)
    assert len(fake.calls) == 1 and again["cached"] is True
    assert again["listings"][0]["starforce"] == 17


def test_tooltip_at_another_position_is_read_again():
    """마우스를 다른 매물·다른 장비 칸으로 옮기면 툴팁 위치가 바뀐다 — 글자가 거의 같아도(숫자 하나 차이) 다시 읽는다.
    그림만으로는 숫자 하나 차이를 못 가른다(실측: 재압축만으로 글자 픽셀 925개 어긋남, 숫자 하나는 26개)."""
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    analyze_frame(fake, _url(_frame([((520, 120), _tip_with(["INT +12%", "INT +9%", "INT +9%"]))])), cache=cache)
    analyze_frame(fake, _url(_frame([((520, 180), _tip_with(["INT +12%", "INT +12%", "INT +9%"]))])), cache=cache)
    assert len(fake.calls) == 2


def test_same_position_after_a_while_is_read_again():
    """재사용은 '방금 대고 있던 툴팁'만(3초) — 목록을 넘긴 뒤 같은 자리에 온 다른 매물을 옛 판독으로 덮지 않는다."""
    from server.vision import FrameCache
    now = [100.0]
    cache = FrameCache(clock=lambda: now[0])
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    frame = _url(_frame([((520, 120), _tip_with(["INT +12%"]))]))
    analyze_frame(fake, frame, cache=cache)
    now[0] += 2.0
    assert analyze_frame(fake, frame, cache=cache)["cached"] is True    # 대고 있는 중(2초) → 재사용, 시간 연장
    now[0] += 2.5
    assert analyze_frame(fake, frame, cache=cache)["cached"] is True    # 마지막 재사용 2.5초 뒤 → 여전히 대고 있음
    now[0] += 4.0
    assert analyze_frame(fake, frame, cache=cache).get("cached") is not True
    assert len(fake.calls) == 2


def _auction_list_frame(tips=()):
    """다크모드 경매장 목록(실제 캡처의 목록 부분, tests/fixtures/auction_list/p1.png)을 게임 화면에 붙인 프레임."""
    import pathlib
    from PIL import Image
    fr = _frame(list(tips))
    fr.paste(Image.open(pathlib.Path(__file__).parent / "fixtures" / "auction_list" / "p1.png").convert("RGB"), (470, 240))
    for (x, y), tip in tips:  # 툴팁은 목록 위에 뜬다
        fr.paste(tip, (x, y))
    return fr


def test_dark_mode_auction_list_alone_is_not_sent_to_ai():
    """2026-11-13 실사용(경매장 다크모드): 목록만 보이는 화면을 '툴팁 3개'로 보고 AI를 불렀다(판독 한도·토큰 낭비).
    실제 캡처 3장 모두 가짜 상자 3개, 진짜 툴팁 2개는 별 줄(18성)이 있고 가짜는 0개 —
    목록의 동전 줄이 보이는 화면에서는 별 줄 없는 상자를 툴팁으로 보지 않는다."""
    fake = FakeClient([])
    data = analyze_frame(fake, _url(_auction_list_frame()), tooltips_only=True)
    assert len(fake.calls) == 0 and data["skipped"] == "툴팁 없음"
    assert len(data["list_rows"]) >= 6


def test_tooltip_over_dark_mode_list_is_sent_alone():
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    data = analyze_frame(fake, _url(_auction_list_frame([((40, 60), _tooltip())])), tooltips_only=True)
    assert len(fake.calls) == 1 and data["tooltips_found"] == 1
    assert len(_images(fake.calls[0])) == 2  # 화면 전체 + 툴팁 조각 하나(목록 판넬 조각 없이)


def _tip_power(text):
    """경매장 툴팁: 오른쪽 위 큰 분홍 '전투력 증가량' 숫자만 다르고 나머지는 같다."""
    from PIL import ImageDraw, ImageFont
    t = _tip_with(["INT +9%", "INT +9%", "ALL +6%"])
    ImageDraw.Draw(t).text((120, 66), text, fill=(235, 45, 120), font=ImageFont.load_default(size=44))  # 실제 툴팁의 굵고 큰 숫자
    return t


def test_same_spot_different_power_number_is_read_again():
    """2026-11-14 실사용: 경매장 툴팁은 어느 줄에 대든 같은 자리에 뜬다 — 18성 커포링(-177만 4480) 판독을
    바로 다음에 댄 -9만 8551 매물에 재사용했다(글자 지문 거리 0.0117 < 0.02, 위치 차 3px).
    큰 색 글자(전투력 증가량)가 다르면 다시 읽는다 — 실측 불일치: 다른 매물 0.75~0.81, 같은 툴팁 재압축 0.20~0.24."""
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1774480"))])), cache=cache)
    other = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-98551"))])), cache=cache)
    assert len(fake.calls) == 2 and other.get("cached") is not True
    same = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-98551"))])), cache=cache)
    assert len(fake.calls) == 2 and same["cached"] is True


def test_tooltip_with_power_number_is_reused_when_hovered_again_later():
    """2026-11-14 실사용: 같은 매물에 다시 대면 3초가 지나 AI를 또 불렀다(131만 매물 3번) — 느리고 한도를 쓴다.
    전투력 숫자까지 같으면 다른 매물일 수 없으니 60초 안에는 재사용한다. 숫자가 없는 툴팁은 3초 그대로."""
    from server.vision import FrameCache
    now = [100.0]
    cache = FrameCache(clock=lambda: now[0])
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1310390"))])), cache=cache)
    now[0] += 20.0
    again = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1310390"))])), cache=cache)
    assert len(fake.calls) == 1 and again["cached"] is True
    now[0] += 61.0
    analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1310390"))])), cache=cache)
    assert len(fake.calls) == 2


def test_starless_dark_panel_is_dropped_when_a_starred_tooltip_is_there():
    """2026-11-14 실사용(경매장 다크모드): 왼쪽 필터 칸도 상자로 잡히고 높이가 752·760·768로 흔들려, 같은 매물 툴팁이
    지문이 달라져 AI를 또 불렀다(193만 매물 4번). 별 줄 있는 툴팁이 있으면 별 줄 없는 상자는 빼고 보낸다."""
    from PIL import Image
    from server.tooltip import find_tooltips, stars_near
    panel = Image.new("RGB", (300, 470), (34, 40, 52))
    fr = _frame([((40, 200), panel), ((520, 120), _tooltip(lit=18))])
    boxes = find_tooltips(fr)
    assert sorted(stars_near(fr, b) is None for b in boxes) == [False, True]  # 가짜 상자가 실제로 잡히는 화면
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    data = analyze_frame(fake, _url(fr), tooltips_only=True)
    assert data["tooltips_found"] == 1 and len(_images(fake.calls[0])) == 2


def test_auction_sends_only_the_listing_tooltip_without_full_frame():
    """2026-11-14 실측(gpt-6-luna, 실제 툴팁): 화면 전체+툴팁 2개 11.8~12.3초 → 매물 툴팁 1개만 6.8~7.8초(대부분), 판독값 같음.
    착용 장비 툴팁('현재 장착 중인 장비', 전투력 숫자 없음)은 넥슨 API로 이미 알고, 목록 가격은 AI 없이 읽는다 —
    경매장 툴팁 모드에서는 전투력 숫자(큰 색 글자)가 있는 툴팁만 보내고 화면 전체는 보내지 않는다."""
    from PIL import ImageDraw, ImageFont
    worn = _tip_with(["INT +9%"])  # 착용 장비 툴팁도 주황 글자('교환 불가 (가위 사용 잔여 횟수 : 10/10)')가 있다 — 실측 241칸 vs 매물 1317칸
    ImageDraw.Draw(worn).text((130, 75), "10/10 (10/10) 10/10", fill=(255, 150, 30), font=ImageFont.load_default(size=20))
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    fr = _frame([((380, 120), _tip_power("-1931721")), ((700, 120), worn)])
    data = analyze_frame(fake, _url(fr), tooltips_only=True)
    imgs = _images(fake.calls[0])
    assert len(imgs) == 1 and imgs[0]["image_url"].startswith("data:image/png")  # 툴팁 조각 하나(화면 전체 JPEG 없음)
    assert data["tooltips_found"] == 1 and data["listings"][0]["starforce"] == 18


def test_tooltips_without_power_number_are_sent_as_before():
    """장비창처럼 전투력 숫자가 없는 화면, 관리자 전체 판독은 지금처럼 화면 전체 + 툴팁 전부."""
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    analyze_frame(fake, _url(_frame([((380, 120), _tip_with(["INT +12%"])), ((700, 120), _tip_with(["INT +9%"]))])),
                  tooltips_only=True)
    assert len(_images(fake.calls[0])) == 3
    fake2 = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    analyze_frame(fake2, _url(_frame([((380, 120), _tip_power("-1931721")), ((700, 120), _tip_with(["INT +9%"]))])),
                  tooltips_only=False)
    assert len(_images(fake2.calls[0])) == 3


def test_scan_registry_counts_distinct_tooltips_and_pending_reads():
    """2026-11-14 요청: 몇 개를 인식했는지는 AI와 상관없이 바로 — 같은 툴팁(위치·글자·전투력 숫자)은 하나로 센다."""
    from server.vision import FrameCache, ScanRegistry
    a = tuple(FrameCache.textprint(_tip_power("-1931721"), (520, 120)) for _ in range(1))
    b = tuple(FrameCache.textprint(_tip_power("-98551"), (520, 120)) for _ in range(1))
    reg = ScanRegistry()
    reg.mark("s", a, False, now=0)
    assert reg.counts("s", now=1) == (1, 1)
    reg.mark("s", a, False, now=2)                  # 같은 툴팁 다시 — 하나로 센다
    reg.mark("s", b, False, now=3)
    assert reg.counts("s", now=4) == (2, 2)
    reg.mark("s", a, True, now=5)
    reg.mark("s", a, False, now=6)                  # 끝난 뒤 다시 온 같은 툴팁은 '분석 중'으로 되돌리지 않는다
    assert reg.counts("s", now=7) == (2, 1)
    assert reg.counts("other", now=7) == (0, 0)     # 다른 스캔(사용자·연결)과 섞지 않는다
    assert reg.counts("s", now=7 + 1801) == (0, 0)  # 30분 지나면 버린다


def test_analyze_frame_reports_tooltips_before_and_after_ai():
    from server.vision import FrameCache
    seen = []
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1931721"))])), cache=FrameCache(),
                  tooltips_only=True, on_tip=lambda key, done: seen.append((len(fake.calls), done)))
    assert seen == [(0, False), (1, True)]          # AI 부르기 전에 '인식', 끝나면 '완료'


def test_api_returns_recognized_and_analyzing_counts_per_scan(tmp_path):
    from fastapi.testclient import TestClient
    from helpers import bundle
    from server.app import create_app
    fake = FakeClient([_listing("커맨더 포스 이어링", 18, 0)])
    c = TestClient(create_app(lambda n, d: bundle("레테"), str(tmp_path / "c.sqlite3"), agent_client=fake))
    post = lambda tip, scan: c.post("/api/vision/listings", json={"image": _url(_frame([((520, 120), tip)])),  # noqa: E731
                                                                 "scan_id": scan}).json()
    r1 = post(_tip_power("-1931721"), "scan-a")
    assert (r1["recognized"], r1["analyzing"]) == (1, 0)
    r2 = post(_tip_power("-98551"), "scan-a")
    assert (r2["recognized"], r2["analyzing"]) == (2, 0)
    r3 = post(_tip_power("-1931721"), "scan-b")              # 새로 연결하면 0부터
    assert (r3["recognized"], r3["analyzing"]) == (1, 0)


def test_listing_tooltip_verified_by_ocr_is_not_sent_to_ai():
    """2026-11-21: 경매장 매물 툴팁은 로컬 OCR로 읽고, 코드로 확인되면 AI를 부르지 않는다(한도도 쓰지 않는다)."""
    from test_ocr_parse import LISTING
    fake, asked = FakeClient([]), []
    data = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1162430"))])), tooltips_only=True,
                         allow_ai=lambda: asked.append(1) or False, ocr=lambda tip: LISTING)
    assert fake.calls == [] and asked == [] and data["ocr"] is True and data["tooltips_found"] == 1
    x, = data["listings"]
    assert x["name"] == "커맨더 포스 이어링" and x["tooltip"] == 0 and x["power_delta_text"] == "116만 2430"
    assert x["starforce"] == 18 and x["starforce_source"] == "별 세기"   # 별은 코드가 센 값
    assert x["potential_lines"] == ["INT +12%", "올스탯 +6%", "INT +9%"] and x["potentials"] == x["potential_lines"]


def test_tooltip_ocr_cannot_verify_is_read_by_ai():
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    for ocr in (lambda tip: [(10, 10, "읽을 수 없는 글자")], lambda tip: 1 / 0):   # 확인 실패 · OCR 오류
        data = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1162430"))])), tooltips_only=True, ocr=ocr)
        assert data["listings"][0]["name"] == "에테르넬 나이트글러브" and not data.get("ocr")
    assert len(fake.calls) == 2


def test_frame_diagnostics_say_why_a_tooltip_was_new():
    """2026-11-25 실사용: 매물 4개에 '인식 13개'·AI 판독 17회. 같은 툴팁을 왜 새 것으로 봤는지 진단 값을 같이 돌려준다."""
    from server.vision import FrameCache
    cache = FrameCache()
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)] * 2)
    first = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])), cache=cache)
    assert {k: first["diag"][k] for k in ("tips", "tooltips_only", "listing_only", "hit", "nearest", "known")} == {
        "tips": 1, "tooltips_only": False, "listing_only": False, "hit": False, "nearest": None, "known": 0}
    assert len(first["diag"]["boxes"]) == 1 and len(first["diag"]["boxes"][0]) == 5
    again = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])), cache=cache)
    assert again["diag"]["hit"] is True and len(fake.calls) == 1
    moved = analyze_frame(fake, _url(_frame([((560, 150), _tooltip(lit=18))])), cache=cache)   # 같은 툴팁이 40px 옮겨 감 → 새 판독
    near = moved["diag"]["nearest"]
    assert moved["diag"]["hit"] is False and near["pos_px"] >= 30 and near["text_dist"] < 0.02 and len(fake.calls) == 2


def test_ocr_says_why_it_gave_up():
    from server.ocr import parse_tooltip
    why: list = []
    assert parse_tooltip([(10, 10, "아무 글자")], why=why) is None and why == ["전투력 증가량·레벨 줄을 못 찾음"]


def test_tooltip_less_screens_go_to_ai_at_most_once_per_gap():
    """관리자 '목록 화면도 읽기': 툴팁 없는 화면이 통째로 AI에 간다. 게임 배경이 계속 움직여 화면마다 조금씩 달라도
    방금 읽었으면 다시 보내지 않는다(2026-11-25 실사용: 한 번에 25장이 AI로 갔다)."""
    import numpy as np
    from PIL import Image

    from server.vision import FrameCache
    now = [0.0]
    cache = FrameCache(clock=lambda: now[0])
    fake = FakeClient([])

    def screen(seed):
        a = np.full((360, 640, 3), 235, dtype=np.uint8)                                   # 밝은 화면(툴팁 없음)
        a[40 + seed * 30:120 + seed * 30, 60 + seed * 50:260 + seed * 50] = (200, 90, 60)   # 화면마다 다른 자리의 큰 덩어리
        return Image.fromarray(a)
    for seed in range(5):
        analyze_frame(fake, _url(screen(seed)), cache=cache, tooltips_only=False)
        now[0] += 1.0
    assert len(fake.calls) == 1
    now[0] += FrameCache.PLAIN_GAP_S
    analyze_frame(fake, _url(screen(9)), cache=cache, tooltips_only=False)
    assert len(fake.calls) == 2


def test_tip_boxes_give_the_tooltip_position_in_reading_order():
    """매물 카드에 툴팁 그림을 붙이려고(2026-12-02 사용자: 이름만 말고 캡처도) 툴팁 상자 자리를 판독의 tooltip 번호 순서로 돌려준다."""
    fake = FakeClient([_listing("에테르넬 나이트글러브", 18, 0)])
    data = analyze_frame(fake, _url(_frame([((520, 120), _tooltip(lit=18))])))
    assert len(data["tip_boxes"]) == 1
    x0, y0, x1, y1 = data["tip_boxes"][0]
    assert 500 <= x0 <= 540 and 100 <= y0 <= 140 and x1 > x0 + 100 and y1 > y0 + 100   # 툴팁을 (520, 120)에 그렸다
    assert analyze_frame(FakeClient([]), _url(_frame([])))["tip_boxes"] == []


def test_busy_ocr_skips_the_frame_without_ai():
    """2026-12-03 보안 점검: 툴팁 화면을 빠르게 보내면 OCR 자물쇠 앞에 줄이 서 서버 작업 칸이 다 막혔다.
    자물쇠를 못 잡으면 그 화면은 건너뛴다 — AI로 넘기지 않아 한도·토큰도 쓰지 않는다."""
    from server.ocr import OcrBusy

    def busy(tip):
        raise OcrBusy
    fake, asked = FakeClient([]), []
    data = analyze_frame(fake, _url(_frame([((520, 120), _tip_power("-1162430"))])), tooltips_only=True,
                         allow_ai=lambda: asked.append(1) or True, ocr=busy)
    assert data["skipped"] == "판독 대기 많음" and data["listings"] == [] and data["tooltips_found"] == 1
    assert fake.calls == [] and asked == []


def test_ocr_lock_waits_only_briefly():
    import threading

    from server.ocr import OcrBusy, run_locked
    lock = threading.Lock()
    assert run_locked(lock, lambda: 7, wait=0.05) == 7 and not lock.locked()   # 비어 있으면 바로 읽고 놓는다
    lock.acquire()
    try:
        import pytest
        with pytest.raises(OcrBusy):
            run_locked(lock, lambda: 7, wait=0.05)
    finally:
        lock.release()
