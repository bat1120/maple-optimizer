"""FastAPI 앱. 넥슨 오류·엔진 오류를 구분된 HTTP 상태와 한국어 메시지로 돌려준다 (스펙 §12)."""
import contextvars
import dataclasses
import datetime as dt
import threading
import hashlib
import hmac
import os
import pathlib
import time
from collections.abc import Callable

import json

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from engine.market.listing import InvalidPrice, NoDamage
from engine.stats.jobs import UnsupportedJob
from engine.stats.snapshot import Setting
from engine.stats.weapons import UnknownWeapon
from nexon.client import ENDPOINTS, CharacterNotFound, InvalidKey, NexonError, RateLimited, Unavailable, background_calls
from nexon.convert import snapshot
from server import service
from server.cache import BundleCache
from server.ratelimit import SlidingWindow
from pydantic import BaseModel, Field

from server import admin
from server.schemas import CraftIn, CubeIn, ListingsIn, OptimizeIn, StarforceIn

ROOT = pathlib.Path(__file__).resolve().parent.parent
# 갈아타기·세트 조합에 가정할 수 있는 스타포스 — 목표 세팅 컨설팅이 구간마다 쓰는 성 전부(2026-12-01: 낮은 구간 10·12·15성, 높은 구간 23~30성)
SWAP_STARS = (10, 12, 15, 17, 18, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30)


CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
       "font-src 'self' data: https://cdn.jsdelivr.net; img-src 'self' data: blob: https://open.api.nexon.com; "
       "connect-src 'self'; media-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, extra: dict | None = None):
        super().__init__(message)
        self.status, self.code, self.message, self.extra = status, code, message, extra or {}


_NEXON = [  # 하위 클래스 먼저
    (CharacterNotFound, 404, "NOT_FOUND", "캐릭터를 찾을 수 없습니다."),
    (RateLimited, 503, "NEXON_RATE_LIMIT", "넥슨 API 호출 한도를 넘었습니다. 잠시 후 다시 시도해 주세요."),
    (Unavailable, 502, "NEXON_UNAVAILABLE", "넥슨 API가 점검 중이거나 데이터를 준비 중입니다."),
    (InvalidKey, 500, "SERVER_CONFIG", "서버 설정 오류입니다(넥슨 API 키). 관리자에게 알려 주세요."),
    (NexonError, 502, "NEXON_ERROR", "넥슨 API 오류가 발생했습니다."),
]


def _err(e: ApiError) -> JSONResponse:
    return JSONResponse(status_code=e.status, content={"code": e.code, "message": e.message, **e.extra})


import logging  # noqa: E402
_log = logging.getLogger("uvicorn.error")


BASELINE_STEP = 4  # 버프 없는 기준을 보는 과거 날짜 간격(일)
BASELINE_RETRY = 600  # 기준일을 못 불러왔으면 이만큼(초) 지난 뒤에만 다시 시도한다


# 계산 결과를 다시 쓰는 시간(초)과 개수. 2026-12-01: 60초 → 300초 — 운영에서 컨설팅 한 번이 4.4초라, 화면을 1분 넘게 보다가 탭을 오가면
# 매번 다시 계산했다. 캐릭터 데이터(받은 시각)·버프 기준이 바뀌면 열쇠가 달라져 바로 새로 계산하고, 시세(관측 기록)만 최대 5분 늦게 반영된다
MEMO_TTL, MEMO_SIZE = 300, 300

STALE_HOLD = 5 * 60  # 넥슨이 막혔을 때 같은 캐릭터를 다시 불러 보기까지 기다리는 시간(초)

POWER_TTL, POWER_RETRY = 6 * 3600, 10 * 60  # 세팅 전투력을 찾은 결과를 기억하는 시간(초), 못 찾아봤을 때 다시 해 보기까지


def create_app(fetcher: Callable[[str, dt.date | None], dict], db_path: str, *, rate_limit: int = 30,
               window: float = 60.0, clock: Callable[[], float] = time.time, static_dir: str | None = None,
               agent_client=None, admin_password_hash: str | None = None, session_secret: str | None = None,
               agent_daily_token_budget: int = 200_000, auction_mcp_command=None,
               vision_dataset_dir: str | None = None, vision_public_daily: int = 20, agent_ping_seconds: float = 10.0, agent_public_daily: int = 5, agent_public_request_tokens: int = 60000, agent_tracer=None,
               vision_frames_per_min: int = 240, ocr=None, baseline_dates: int = 0, baseline_background: bool = True,
               power_finder=None, power_background: bool = True, new_characters_per_ip: int = 30,
               sold_prices: bool = False) -> FastAPI:
    # power_finder(name, equipment, hyper, ability, today) → {"value", "date"} | None: 그 세팅을 끼고 있던 날의 인게임 전투력 찾기
    # (nexon.client.find_setting_power). None이면 그 기능을 끈다. power_background=False면 요청 안에서 찾는다(테스트용)
    # baseline_dates: 버프 없는 기준을 뽑으려고 같이 보는 과거 날짜 수(0 = 끔). 날짜 하나에 넥슨 호출 13번쯤.
    # baseline_background: 과거 날짜를 뒤에서 불러온다(첫 조회가 느려지지 않게). False면 조회 안에서 불러온다(테스트용)
    baseline_busy, baseline_retry, baseline_lock = set(), {}, threading.Lock()
    baseline_gen: dict = {}  # 이름 → 기준일을 새로 불러온 횟수(계산 결과를 다시 쓸지 가르는 열쇠의 일부)
    app = FastAPI(title="maple-optimizer", docs_url=None, redoc_url=None, openapi_url=None)  # 운영에 API 목록 노출 안 함
    usage = admin.UsageStore(db_path, clock)
    if agent_tracer is None:  # AI 상담 추적(Langfuse) — 키가 없으면 아무것도 안 한다(agent/tracing.py)
        from agent.tracing import from_env
        agent_tracer = from_env()
    cache = BundleCache(db_path, clock)
    app.state.baseline_jobs = []  # 뒤에서 도는 기준일 불러오기(테스트가 끝나기를 기다릴 수 있게)
    from server.observations import PUBLIC_SOURCE, open_log
    observations = open_log(db_path, clock)  # 지우지 않는 관측 기록 — DATABASE_URL(Neon)이면 Postgres
    prices = observations  # 지금 시세 = 관측 기록의 최근 30일(rows) — 서버가 다시 떠도 남는다(2026-10-13)
    if sold_prices:  # + 경매장 판매 완료 시세 파일의 최근 30일(2026-12-07, server/auction_sold.py). 테스트는 끈다(날짜에 따라 결과가 바뀌지 않게)
        from server.auction_sold import WithSold, load as load_sold
        prices = WithSold(observations, load_sold(), clock)
    from server.dataset import DatasetStore
    dataset = DatasetStore(vision_dataset_dir, clock) if vision_dataset_dir else None
    from server.vision import FrameCache
    frame_cache = FrameCache()  # 같은 툴팁·같은 화면은 AI를 다시 부르지 않는다
    import collections
    session_reads = collections.deque(maxlen=500)  # 장비창 채점용: 서버가 읽은 툴팁(매물·착용 템)을 기억한다

    def _require_admin(request: Request) -> None:
        if not (session_secret and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())):
            raise ApiError(401, "UNAUTHORIZED", "관리자 로그인이 필요합니다.")
    limiter = SlidingWindow(rate_limit, window, clock)
    # 일반 유저 화면 분석(2026-10-07 공개): 화면은 0.5초마다 오니 분당 상한을 따로 두고(툴팁 찾기는 AI 비용 0),
    # 하루 AI 토큰 한도 중 일반 사용자 몫은 80%(2026-12-03 보안 점검: IP 몇 개로 한도를 다 쓰면 관리자도 AI를 못 썼다).
    # 남은 20%는 관리자만 쓴다. 80%는 이 점검에서 정한 기본값이다(바꾸려면 이 숫자 하나)
    PUBLIC_TOKEN_SHARE = 0.8

    def _ai_budget_left(is_admin: bool) -> bool:
        return usage.used() < (agent_daily_token_budget if is_admin else agent_daily_token_budget * PUBLIC_TOKEN_SHARE)

    # AI를 실제로 부른 판독만 IP당 하루 vision_public_daily회로 센다. 횟수는 관측 DB에 둔다(재시작해도 이어서) —
    # IP 대신 날짜별 HMAC 해시만 저장한다(2026-10-11 사용자). 비밀값은 session_secret, 없으면 프로세스마다 새로
    vision_limiter = SlidingWindow(vision_frames_per_min, 60.0, clock)
    hit_limiter = SlidingWindow(60, 60.0, clock)   # 방문 세기: IP당 분당 60번(화면 넘김은 많아야 몇 번)
    from server.listprice import ListMemory
    list_memory = ListMemory()
    from server.vision import ScanRegistry
    scans = ScanRegistry()  # 스캔마다 인식한 툴팁·분석 중 수(AI와 상관없이, 2026-11-14)
    import secrets as _secrets
    quota_secret = (session_secret or _secrets.token_hex(32)).encode()

    def _quota_who(ip: str, kind: str = "vision") -> str:
        day = int((clock() + 9 * 3600) // 86400)  # KST 날짜 — 날이 바뀌면 같은 IP도 다른 해시
        return hmac.new(quota_secret, f"{kind}-quota|{day}|{ip}".encode(), hashlib.sha256).hexdigest()

    def _quota_take(who: str) -> int:
        """공개 한도 차감(2026-10-17): DB가 안 되면 막는다(fail-closed) — 그동안 한도가 없어지는 걸 막는다."""
        try:
            return observations.quota_take(who)
        except Exception as e:  # noqa: BLE001
            _log.warning("한도 차감 실패: %s", type(e).__name__)
            raise ApiError(503, "QUOTA_UNAVAILABLE", "잠시 사용 횟수를 확인할 수 없어요. 조금 뒤 다시 시도해 주세요.") from None

    def _quota_used(who: str) -> int:
        try:
            return observations.quota_used(who)
        except Exception as e:  # noqa: BLE001 — DB가 잠깐 안 되면 한도 없이 막지 않고 0으로(토큰 하루 한도가 따로 있다)
            _log.warning("한도 조회 실패: %s", type(e).__name__)
            return 0

    # 새 캐릭터를 넥슨에서 처음 불러오는 것은 IP당 하루 new_characters_per_ip명까지(2026-12-03 보안 점검: 새 이름 하나가 넥슨 호출
    # 110번쯤이라 낯선 이름 몇 개로 키의 하루 호출량을 다 쓸 수 있었다). 받아 둔 캐릭터를 다시 보는 것은 세지 않는다. 관리자는 제한 없음.
    # 요청한 IP는 미들웨어가 contextvar로 넘긴다(load가 여러 API에서 불려서 인자로 넘기기 어렵다). 서버 메모리에만 센다
    req_who: contextvars.ContextVar = contextvars.ContextVar("req_who", default=None)
    new_names: dict = {}
    new_names_lock = threading.Lock()

    def _count_new_character(name: str) -> None:
        who = req_who.get()
        if who is None or who[1]:                                  # 요청 밖(뒤 작업·테스트 직접 호출) 또는 관리자
            return
        today = dt.datetime.fromtimestamp(clock(), dt.timezone(dt.timedelta(hours=9))).date()
        with new_names_lock:
            for k in [k for k in new_names if k[0] != today]:
                del new_names[k]
            seen = new_names.setdefault((today, who[0]), set())
            if name.casefold() not in seen and len(seen) >= new_characters_per_ip:
                raise ApiError(429, "NEW_CHARACTER_LIMIT", f"오늘은 새 캐릭터를 {new_characters_per_ip}명까지 불러올 수 있어요. "
                               "이미 불러온 캐릭터는 계속 볼 수 있어요.")
            seen.add(name.casefold())

    @app.middleware("http")
    async def limit(request: Request, call_next):
        path = request.url.path
        req_who.set((request.client.host if request.client else "unknown",
                     bool(session_secret) and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())))
        # 관리자 화면 분석은 0.5초마다 들어온다 — IP당 제한 대신 하루 토큰 한도로 묶는다(2026-10-05: 23번 중 5번 거절)
        admin_vision = path.startswith("/api/vision/") and bool(session_secret) and admin.valid_session(
            request.cookies.get(admin.COOKIE), session_secret, clock())
        ip = request.client.host if request.client else "unknown"
        if path == "/api/hit":   # 방문 세기는 따로 센다 — 계산 요청 한도를 깎지 않게(2026-12-02)
            if not hit_limiter.allow(ip):
                return _err(ApiError(429, "RATE_LIMIT", "잠시 뒤 다시 시도해 주세요."))
        elif path == "/api/vision/listings" and not admin_vision:
            if not vision_limiter.allow(ip):
                return _err(ApiError(429, "RATE_LIMIT", "화면이 너무 자주 들어와요. 잠시 뒤 다시 시도해 주세요."))
        elif path.startswith("/api/") and not admin_vision:
            if not limiter.allow(ip):
                return _err(ApiError(429, "RATE_LIMIT", "요청이 너무 많습니다. 1분 뒤 다시 시도해 주세요."))
        return await call_next(request)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, e: ApiError):
        return _err(e)

    @app.exception_handler(UnsupportedJob)
    async def unsupported_job(_: Request, e: UnsupportedJob):
        return _err(ApiError(422, "UNSUPPORTED", f"계산 제외: {e}"))

    @app.exception_handler(NoDamage)
    async def no_damage(_: Request, e: NoDamage):
        return _err(ApiError(422, "NO_DAMAGE", str(e)))

    @app.exception_handler(UnknownWeapon)
    async def unknown_weapon(_: Request, e: UnknownWeapon):
        return _err(ApiError(422, "UNSUPPORTED", f"계산 제외: {e}"))

    fetch_locks, fetch_guard = {}, threading.Lock()
    stale_since: dict = {}  # (이름, 날짜) → 받은 시각. 넥슨이 막혀 오래된 캐시로 답하는 중인 캐릭터
    stale_hold: dict = {}   # (이름, 날짜) → 이 시각까지는 넥슨을 다시 부르지 않고 오래된 값으로 답한다

    def _fetch_lock(name: str, day):
        with fetch_guard:
            if len(fetch_locks) > 5000:                       # 이름마다 하나씩 쌓이지 않게(잠긴 것은 남긴다)
                for k in [k for k, v in fetch_locks.items() if not v.locked()]:
                    del fetch_locks[k]
            return fetch_locks.setdefault((name.casefold(), day), threading.Lock())

    def load(name: str, date: str | None, fetch: bool = True):
        """fetch=False: 받아 둔 데이터(만료된 것 포함)만 쓰고 넥슨은 부르지 않는다 — 없으면 None.
        공개 화면 평가가 쓴다(2026-12-03 보안 점검: 툴팁 없는 1×1 화면 + 이름으로 분당 240번 넥슨 조회를 일으킬 수 있었다)"""
        day = None
        if date:
            try:
                day = dt.date.fromisoformat(date)
            except ValueError:
                raise ApiError(400, "BAD_DATE", "날짜 형식은 YYYY-MM-DD 입니다.") from None
        body = cache.get(name, day)
        if body is None and not fetch:
            old = cache.stale(name, day)
            if old is None:
                return None
            body = old[0]
        if body is None:
            # 같은 캐릭터를 동시에 여러 요청이 찾으면 한 번만 넥슨을 부른다. 2026-11-25 운영: 화면이 요약·세팅·계획을 한꺼번에 불러
            # 캐시가 빈 첫 조회에서 넥슨을 3번씩(각 13회) 겹쳐 불렀고, 초당 한도에 걸려 '호출 한도를 넘었습니다'가 나왔다
            with _fetch_lock(name, day):
                body = cache.get(name, day)
                key = (name.casefold(), day)
                if body is None and clock() < stale_hold.get(key, 0):    # 방금 막혔던 캐릭터 — 잠깐은 다시 두드리지 않는다
                    old = cache.stale(name, day)
                    body = old[0] if old else None
                if body is None:
                    _count_new_character(name)
                    try:
                        body = fetcher(name, day)
                    except ValueError as e:  # 클라이언트의 날짜 하한 검사
                        raise ApiError(400, "BAD_DATE", str(e)) from None
                    except NexonError as e:
                        # 넥슨이 막혔으면(하루·초당 한도, 점검) 전에 받아 둔 값으로 답한다 — 오류 화면보다 조금 오래된 결과가 낫다.
                        # 화면에는 언제 데이터인지 적는다(stale_minutes). 2026-11-25
                        old = cache.stale(name, day) if isinstance(e, (RateLimited, Unavailable)) else None
                        if old is None:
                            status, code, msg = next((s, c, m) for cls, s, c, m in _NEXON if isinstance(e, cls))
                            raise ApiError(status, code, msg) from None
                        body, stale_since[key] = old
                        stale_hold[key] = clock() + STALE_HOLD
                    else:
                        stale_since.pop(key, None)
                        stale_hold.pop(key, None)
                        # 필수 데이터만 '없음' 판정 — 연무장 기록·HEXA·6차 스킬은 비어 있어도 된다(2026-10-08 회귀: 기록 없는 캐릭터가 전부 404)
                        if any(body[ep] is None for ep in ENDPOINTS if ep in body):
                            raise ApiError(404, "NO_DATA", "해당 날짜의 데이터가 없습니다.")
                        cache.put(name, day, body)
        snap = snapshot(body)
        if "무기" not in snap.equipment_presets.get(snap.active_equipment_preset, {}):
            # 2026-11-24 직업별 측정: 무기를 뺀 채 접속을 끝낸 캐릭터는 모든 조회가 500이었다(스탯공격력 1)
            raise ApiError(422, "NO_WEAPON", "무기를 끼지 않은 상태로 저장된 캐릭터예요. 무기를 끼고 게임에 접속했다 나온 뒤 다시 조회해 주세요.")
        if day is None and baseline_dates > 0:
            snap = dataclasses.replace(snap, floors=_floors(name, snap, fetch))
        return snap

    def _anchors() -> list:
        """버프 없는 기준을 보는 과거 기준일들. 4일마다 하나로 고정해 캐시(과거 날짜 30일 보관)를 여러 날 다시 쓴다."""
        today = dt.datetime.fromtimestamp(clock(), dt.timezone(dt.timedelta(hours=9))).date()
        first = today - dt.timedelta(days=2)                      # 어제 데이터는 아직 준비 중일 수 있다
        first -= dt.timedelta(days=first.toordinal() % BASELINE_STEP)
        return [first - dt.timedelta(days=BASELINE_STEP * i) for i in range(baseline_dates)]

    def _fetch_anchors(name: str, days: list) -> None:
        """없는 기준일을 넥슨에서 불러와 캐시에 넣는다. 실패하면 멈추고 잠시 뒤에만 다시 시도한다(호출량 초과 때 계속 두드리지 않게)."""
        try:
            for day in days:
                try:
                    with background_calls():                       # 뒤 작업 몫(하루 호출의 60%)으로 센다
                        body = fetcher(name, day)
                except (NexonError, ValueError):
                    baseline_retry[name.casefold()] = clock() + BASELINE_RETRY
                    return
                cache.put(name, day, body)                         # 빈 날짜(캐릭터 생성 전)도 저장해 다시 부르지 않는다
        finally:
            with baseline_lock:
                baseline_busy.discard(name.casefold())
                # 기준이 바뀌었다 — 그 전에 계산해 둔 답(memo)을 다시 쓰지 않게 한다(2026-12-01: 기준일을 다 불러온 직후 화면이 다시 물어도
                # 60초 동안은 기준 없이 계산한 옛 답이 돌아왔다 — 화면은 그 뒤 다시 묻지 않아 옛 숫자가 그대로 남는다)
                baseline_gen[name.casefold()] = baseline_gen.get(name.casefold(), 0) + 1

    def _floors(name: str, now, fetch: bool = True) -> dict:
        """버프 없는 기준: 지금 + 과거 기준일들의 잔차 중 항목별 최저(engine/stats/residual.py clean_floors).
        넥슨 스탯창은 접속 종료 시점 값이라 그때 켜져 있던 버프가 섞인다(2026-11-23 실측: 같은 장비·세팅인데 데미지 91→209%).
        과거 날짜는 뒤에서 불러온다(2026-11-23 사용자 결정) — 첫 조회는 지금처럼 바로 답하고 pending 표시만 붙인다. 불러오는 동안·실패해도
        조회 자체는 그대로 된다."""
        from engine.stats.residual import _raw_calibrate, clean_floors
        days = _anchors()
        bodies = [cache.get(name, d) for d in days]
        missing = [d for d, body in zip(days, bodies) if body is None]
        key = name.casefold()
        if missing and fetch and clock() >= baseline_retry.get(key, 0):
            if not baseline_background:
                baseline_busy.add(key)
                _fetch_anchors(name, missing)
                bodies = [cache.get(name, d) for d in days]
                missing = [d for d, body in zip(days, bodies) if body is None]
            else:
                with baseline_lock:
                    start = key not in baseline_busy
                    baseline_busy.add(key)
                if start:
                    t = threading.Thread(target=_fetch_anchors, args=(name, missing), daemon=True)
                    app.state.baseline_jobs.append(t)
                    t.start()
        cals = [_raw_calibrate(now, service.CATALOG)]
        for body in bodies:
            if body is None:
                continue
            try:
                past = snapshot(body)
                if past.character_class == now.character_class:
                    cals.append(_raw_calibrate(past, service.CATALOG))
            except Exception:  # noqa: BLE001 — 그 날짜 데이터가 비어 있거나 모자라면 건너뛴다
                continue
        floors = clean_floors(cals) if len(cals) > 1 else {}
        return floors | ({"pending": True} if key in baseline_busy else {})

    # 계산 결과 잠깐 다시 쓰기. 2026-11-25 운영 실측: 계획 23초·갈아타기 25초·방법별 비교 17초 — 화면이 같은 계획을
    # '1순위 한 줄'과 '계획표'로 두 번 부르고, 탭을 오갈 때마다 다시 계산했다. 같은 캐릭터 데이터(받은 시각이 같다)·같은 조건이면
    # MEMO_TTL초 동안 한 번 계산한 답을 쓰고, 동시에 온 같은 요청은 먼저 온 계산을 기다린다. 시세(관측 기록)가 바뀌어도
    # MEMO_TTL초 뒤에는 새로 계산한다
    memo_vals: dict = {}
    memo_locks: dict = {}
    memo_guard = threading.Lock()

    def memo(kind: str, name: str, date: str | None, params: tuple, compute):
        try:
            stamp = cache.fetched(name, dt.date.fromisoformat(date) if date else None)
        except ValueError:
            stamp = None
        if stamp is None:
            return compute()
        key = (kind, name.casefold(), date, stamp, baseline_gen.get(name.casefold(), 0), params)
        with memo_guard:
            for k in [k for k, (_, at) in memo_vals.items() if clock() - at >= MEMO_TTL]:
                del memo_vals[k]
            if len(memo_locks) > 2000:
                for k in [k for k, v in memo_locks.items() if not v.locked()]:
                    del memo_locks[k]
            lock = memo_locks.setdefault(key, threading.Lock())
        with lock:
            hit = memo_vals.get(key)
            if hit is not None and clock() - hit[1] < MEMO_TTL:
                return hit[0]
            out = compute()
            with memo_guard:
                memo_vals[key] = (out, clock())
                while len(memo_vals) > MEMO_SIZE:
                    memo_vals.pop(next(iter(memo_vals)))
            return out

    def pick(snap, boss_defense: float, boss: str | None = None, arcane_force: int | None = None,
             authentic_force: int | None = None):
        """(스냅샷, 보스): boss(보스 목록 id)가 있으면 그 방어율·요구 포스, 없으면 boss_defense 숫자(하위 호환)."""
        try:
            return service.choose(snap, boss_defense, boss, arcane_force, authentic_force)
        except KeyError:
            raise ApiError(400, "BAD_BOSS", f"보스 목록에 없는 보스예요: {boss}") from None

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/item-abbr")
    def item_abbr():
        """템 줄임말(2026-12-01): 유저가 템을 줄임말(루컨마·고근 등)로 부른다 — 나무위키 '메이플스토리/용어'의 약칭 중 우리 템 이름과 같은 것만.
        engine/data/item_abbr.json 그대로."""
        import json as _json
        return _json.loads((ROOT / "engine" / "data" / "item_abbr.json").read_text(encoding="utf-8"))

    @app.get("/api/item-icons")
    def item_icons():
        """템·심볼 이름 → 넥슨 아이콘 주소(2026-12-02 사용자: 글자만 말고 그림으로). engine/data/item_icons.json 그대로 —
        tools/derive_item_icons.py가 넥슨 API 응답에서 모은다."""
        import json as _json
        return _json.loads((ROOT / "engine" / "data" / "item_icons.json").read_text(encoding="utf-8"))

    @app.get("/api/bosses")
    def bosses():
        """보스 목록(방어율·요구 포스·출처). engine/data/bosses.json 그대로."""
        from engine.stats.force import CHECKED, boss_list
        return {"checked": CHECKED, "bosses": boss_list()}

    @app.get("/api/character/{name}")
    def character(name: str, date: str | None = None):
        out = service.summary(load(name, date))
        try:   # 방문자 세기(2026-12-02): 조회된 서로 다른 캐릭터 수 — 닉네임 대신 날짜가 들어간 해시만
            visits.lookup(hmac.new(quota_secret, f"lookup|{visits.day()}|{name.casefold()}".encode(), hashlib.sha256).hexdigest())
        except Exception as e:  # noqa: BLE001 — 세기가 실패해도 조회는 된다
            _log.warning("조회 세기 실패: %s", type(e).__name__)
        since = stale_since.get((name.casefold(), dt.date.fromisoformat(date) if date else None))
        out["stale_minutes"] = None if since is None else int((clock() - since) // 60)
        return out

    # 보스 세팅의 전투력(2026-11-30): 넥슨 기록에서 그 세팅을 끼고 있던 날의 값을 찾는다. 넥슨 호출이 40번쯤이라 뒤에서 찾고,
    # 찾은 값(없으면 없다는 사실)은 POWER_TTL초 동안 다시 찾지 않는다
    power_vals: dict = {}
    power_busy: set = set()
    power_lock = threading.Lock()

    def _find_power(key, name, eq, hy, ab):
        try:
            today = dt.datetime.fromtimestamp(clock(), dt.timezone(dt.timedelta(hours=9))).date()
            with background_calls():                               # 뒤 작업 몫(하루 호출의 60%)으로 센다
                found = power_finder(name, eq, hy, ab, today)
            out = {"status": "found", **found} if found else {"status": "none"}
            ttl = POWER_TTL
        except Exception as e:  # noqa: BLE001 — 한도·점검 등: 잠깐 뒤 다시 찾을 수 있게 짧게만 기억한다
            _log.warning("세팅 전투력 찾기 실패: %s", type(e).__name__)
            out, ttl = {"status": "none"}, POWER_RETRY
        with power_lock:
            power_vals[key] = (out, clock() + ttl)
            power_busy.discard(key)
            for k in [k for k, (_, until) in power_vals.items() if until < clock()]:
                del power_vals[k]

    def cached_power(name: str, equipment: int, hyper: int, ability: int) -> dict | None:
        """이미 찾아 둔 세팅 전투력만(AI 목표 전투력용, 2026-12-06) — 넥슨을 새로 부르지 않는다."""
        with power_lock:
            hit = power_vals.get((name.casefold(), equipment, hyper, ability))
        return hit[0] if hit and hit[1] >= clock() and hit[0].get("status") == "found" else None

    @app.get("/api/character/{name}/setting-power")
    def setting_power(name: str, equipment: int = Query(..., ge=1, le=3), hyper: int = Query(..., ge=1, le=3),
                      ability: int = Query(..., ge=1, le=3)):
        """그 세팅(장비·하이퍼·어빌 프리셋)을 끼고 있던 가장 최근 날의 인게임 전투력. status: found(value, date) · none · pending."""
        if power_finder is None:
            return {"status": "none"}
        key = (name.casefold(), equipment, hyper, ability)
        with power_lock:
            hit = power_vals.get(key)
            if hit and hit[1] >= clock():
                return hit[0]
            start = key not in power_busy
            power_busy.add(key)
        if start:
            if power_background:
                threading.Thread(target=_find_power, args=(key, name, equipment, hyper, ability), daemon=True).start()
            else:
                _find_power(key, name, equipment, hyper, ability)
                return power_vals[key][0]
        return {"status": "pending"}

    @app.get("/api/character/{name}/settings")
    def settings(name: str, boss_defense: float = 300.0, date: str | None = None, boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("settings", name, date, (boss_defense, boss, arcane_force, authentic_force), lambda: service.settings(snap, b))

    @app.get("/api/character/{name}/recommend")
    def recommend(name: str, boss_defense: float = 300.0, top: int = 5, cooldown_main_pct: float | None = None,
                  date: str | None = None, boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("recommend", name, date, (boss_defense, boss, arcane_force, authentic_force, top, cooldown_main_pct),
                    lambda: service.recommend(snap, b, max(1, min(top, 20)), cooldown_main_pct))

    @app.get("/api/character/{name}/roadmap")
    def roadmap(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
                miracle: bool = False, boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("roadmap", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, miracle),
                    lambda: service.roadmap(snap, b, cooldown_main_pct, prices.rows(), miracle=miracle))

    @app.get("/api/character/{name}/swaps")
    def swaps(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
              boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None, per_slot: int = 3,
              starforce: int = 18):
        """다른 템으로 갈아타기: 부위마다 다른 템(세트)을 끼면 실딜이 어떻게 되는지와 손익분기(잠재·추옵)."""
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        if starforce == 0:               # 0 = 지금 그 자리 템과 같은 성(2026-11-30 — 업그레이드 계획의 '템을 바꾸면')
            return memo("swaps", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, per_slot, 0),
                        lambda: service.swaps(snap, b, cooldown_main_pct, max(1, min(per_slot, 10)), None))
        if starforce not in SWAP_STARS:  # 고를 수 있는 성(2026-11-16 사용자: 17 18 21 22가 대표적)
            return JSONResponse({"detail": f"스타포스는 {', '.join(map(str, SWAP_STARS))}성 중에서 골라 주세요"}, status_code=422)
        return memo("swaps", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, per_slot, starforce),
                    lambda: service.swaps(snap, b, cooldown_main_pct, max(1, min(per_slot, 10)), starforce))

    @app.get("/api/character/{name}/armor-sets")
    def armor_sets(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
                   boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None,
                   starforce: int = 18):
        """방어구 세트 조합: 카루타·앱솔·아케인·에테르넬을 칸마다 맞췄을 때 실딜(3카5앱 같은 조합)."""
        if starforce not in SWAP_STARS:
            return JSONResponse({"detail": f"스타포스는 {', '.join(map(str, SWAP_STARS))}성 중에서 골라 주세요"}, status_code=422)
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("armor-sets", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, starforce),
                    lambda: service.armor_sets(snap, b, cooldown_main_pct, starforce))

    @app.get("/api/character/{name}/union-raiders")
    def union_raiders(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
                      boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        """다음에 키울 유니온 공격대원: 배치된 공격대원 등급 올리기·새 직업 배치의 실딜."""
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("union-raiders", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct),
                    lambda: service.union_raiders(snap, b, cooldown_main_pct))

    @app.post("/api/character/{name}/listings")
    def listings(name: str, body: ListingsIn, date: str | None = None):
        snap, b = pick(load(name, date), body.boss_defense, body.boss, body.arcane_force, body.authentic_force)
        setting = Setting(**body.setting.model_dump()) if body.setting else None
        try:
            return service.listings(snap, setting, b, body.listings, body.fee_rate)
        except InvalidPrice as e:
            raise ApiError(400, "INVALID_PRICE", str(e)) from None
        except NoDamage as e:
            raise ApiError(422, "NO_DAMAGE", str(e)) from None
        except ValueError as e:
            raise ApiError(422, "INVALID_INPUT", str(e)) from None

    @app.post("/api/enhance/starforce")
    def enhance_starforce(body: StarforceIn):
        try:
            return service.starforce(body)
        except ValueError as e:
            raise ApiError(422, "INVALID_INPUT", str(e)) from None

    @app.post("/api/enhance/cube")
    def enhance_cube(body: CubeIn):
        try:
            return service.cube(body)
        except KeyError:
            raise ApiError(404, "NO_TABLE", f"이 부위·장비 레벨 구간의 공식 확률표가 없어요({body.table})") from None
        except ValueError as e:
            raise ApiError(422, "INVALID_INPUT", str(e)) from None

    @app.post("/api/craft/compare")
    def craft_compare(body: CraftIn):
        try:
            return service.craft_compare(body)
        except ValueError as e:
            raise ApiError(422, "INVALID_INPUT", str(e)) from None

    @app.post("/api/character/{name}/optimize")
    def optimize(name: str, body: OptimizeIn, date: str | None = None):
        snap, b = pick(load(name, date), body.boss_defense, body.boss, body.arcane_force, body.authentic_force)
        setting = Setting(**body.setting.model_dump()) if body.setting else None
        try:
            return service.optimize(snap, setting, b, body.budget, body.candidates, body.fee_rate)
        except ValueError as e:
            raise ApiError(422, "INVALID_INPUT", str(e)) from None

    class LoginIn(BaseModel):
        password: str

    # 공개 AI 상담 입력(2026-10-17 점검): 역할은 user·assistant만, 내용은 글자만, 수·길이 상한 — 시스템 지시 덮어쓰기·
    # 이미지 끼워 넣기·초대형 입력으로 키를 범용으로 쓰거나 토큰 한도를 한 번에 태우지 못하게
    from typing import Literal

    class ChatMsg(BaseModel):
        role: Literal["user", "assistant"]
        content: str = Field(min_length=1, max_length=12000)

    class ChatIn(BaseModel):
        messages: list[ChatMsg] = Field(min_length=1, max_length=20)

    from server.visits import VisitStore
    visits = VisitStore(db_path, clock)

    class HitIn(BaseModel):
        page: str = Field(max_length=40)

    @app.post("/api/hit")
    def hit(body: HitIn, request: Request):
        """방문자 세기(2026-12-02 사용자: 자체 카운터): 화면 이름만. IP는 날짜별 해시로만 — 쿠키·닉네임 없음."""
        try:
            visits.page(_quota_who(request.client.host if request.client else "unknown", "visit"), body.page)
        except Exception as e:  # noqa: BLE001 — 세기가 실패해도 화면은 된다
            _log.warning("방문 세기 실패: %s", type(e).__name__)
        return {"ok": True}

    @app.get("/api/admin/stats")
    def admin_stats(request: Request, days: int = 30):
        """관리자: 최근 days일의 방문자·화면 열람·조회된 캐릭터 수(새 날짜부터)."""
        _require_admin(request)
        return {"days": visits.summary(days)}

    from server.feedback import FEEDBACK_DAILY, MAX_TEXT, FeedbackStore
    feedback = FeedbackStore(db_path, clock)

    class FeedbackIn(BaseModel):
        text: str
        page: str = ""

    @app.post("/api/feedback")
    def send_feedback(body: FeedbackIn, request: Request):
        """의견 보내기(2026-12-02): 글·보낸 화면만. IP는 날짜별 해시로만 — 하루 FEEDBACK_DAILY개까지."""
        text = body.text.strip()
        if not text:
            raise ApiError(422, "INVALID_INPUT", "의견을 적어 주세요.")
        if len(text) > MAX_TEXT:
            raise ApiError(422, "INVALID_INPUT", f"의견은 {MAX_TEXT}자까지 보낼 수 있어요.")
        who = _quota_who(request.client.host if request.client else "unknown", "feedback")
        if feedback.count_today(who) >= FEEDBACK_DAILY:
            raise ApiError(429, "FEEDBACK_LIMIT", f"오늘은 의견을 {FEEDBACK_DAILY}개까지 보낼 수 있어요. 내일 다시 보내 주세요.")
        feedback.add(text, body.page.strip(), who)
        return {"ok": True}

    @app.get("/api/admin/feedback")
    def admin_feedback(request: Request, days: float = 1.0):
        """관리자: 최근 days일의 의견(새 것부터). 하루 한 번 종합할 때 읽는다."""
        _require_admin(request)
        return {"items": feedback.since(clock() - max(0.0, min(days, 90.0)) * 86400)}

    @app.get("/api/admin/session")
    def admin_session(request: Request):
        """관리자 로그인 상태(쿠키) — 캐릭터 화면이 관리자에게만 AI 상담을 보인다(2026-10-12)."""
        return {"admin": bool(session_secret) and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())}

    # 로그인 무차별 대입 방어(2026-10-17): IP당 15분에 5번, 사이트 전체 1시간에 30번. 잠긴 동안은 맞는 비밀번호도 막는다.
    # 2026-12-03 보안 점검: IP 두세 개로 틀린 비밀번호를 넣어 전체 잠금을 걸면 관리자도 못 들어왔다 →
    # 두 한도 모두 틀린 시도만 세고(성공은 안 센다), 최근 30일 안에 로그인에 성공한 IP는 전체 잠금에서 뺀다(IP 한도는 그대로).
    # 성공한 IP 기억은 서버 메모리에만 둔다 — 재시작하면 지워지고, 그때는 전처럼 전체 잠금을 받는다
    login_ip_limiter = SlidingWindow(5, 900.0, clock)
    login_all_limiter = SlidingWindow(30, 3600.0, clock)
    login_known_ips: dict[str, float] = {}
    KNOWN_IP_TTL = 30 * 86400.0

    @app.post("/api/admin/login")
    def login(body: LoginIn, request: Request):
        if not (admin_password_hash and session_secret):
            raise ApiError(503, "ADMIN_DISABLED", "관리자 기능이 설정되지 않았습니다(ADMIN_PASSWORD_HASH·SESSION_SECRET).")
        ip = request.client.host if request.client else "unknown"
        now = clock()
        known = now - login_known_ips.get(ip, -KNOWN_IP_TTL) < KNOWN_IP_TTL
        if login_ip_limiter.full(ip) or (not known and login_all_limiter.full("all")):
            raise ApiError(429, "LOGIN_LOCKED", "로그인 시도가 너무 많아요. 15분 뒤 다시 시도해 주세요.")
        if not admin.check_password(body.password, admin_password_hash):
            login_ip_limiter.allow(ip)                    # 틀린 시도만 센다
            login_all_limiter.allow("all")
            _log.warning("관리자 로그인 실패")
            raise ApiError(401, "BAD_PASSWORD", "비밀번호가 틀렸습니다.")
        login_known_ips[ip] = now
        if len(login_known_ips) > 1000:                   # 메모리 상한 — 오래된 것부터 버린다
            for k in sorted(login_known_ips, key=login_known_ips.get)[:500]:
                login_known_ips.pop(k, None)
        r = JSONResponse({"status": "ok"})
        r.set_cookie(admin.COOKIE, admin.sign_session(session_secret, clock()), max_age=admin.SESSION_TTL,
                     httponly=True, samesite="strict", secure=request.url.scheme == "https")  # 운영은 HTTPS(프록시 헤더)
        return r

    @app.post("/api/admin/logout")
    def logout():
        """관리자 쿠키를 지운다(2026-10-17). 모든 기기에서 한꺼번에 끊으려면 SESSION_SECRET을 바꾼다."""
        r = JSONResponse({"status": "ok"})
        r.delete_cookie(admin.COOKIE)
        return r

    def _is_admin(request: Request) -> bool:
        return bool(session_secret) and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())

    def _agent_who(request: Request) -> str:
        return _quota_who(request.client.host if request.client else "unknown", "agent")

    @app.get("/api/agent/quota")
    def agent_quota(request: Request):
        """AI 상담 남은 횟수(2026-10-17 공개): 관리자는 제한 없음, 일반 사용자는 IP당 하루 agent_public_daily번."""
        if _is_admin(request):
            return {"admin": True, "limit": None, "remaining": None}
        return {"admin": False, "limit": agent_public_daily,
                "remaining": max(0, agent_public_daily - _quota_used(_agent_who(request)))}

    @app.post("/api/agent/chat")
    def agent_chat(body: ChatIn, request: Request):
        # 모두에게 연다(2026-10-17 사용자). 일반 사용자는 IP당 하루 질문 수 제한 + 웹 경매장 검색(refresh_market) 없음
        is_admin = _is_admin(request)
        if agent_client is None:
            raise ApiError(503, "AGENT_DISABLED", "에이전트가 설정되지 않았습니다(OPENAI_API_KEY).")
        if sum(len(m.content) for m in body.messages) > 40000:
            raise ApiError(422, "INVALID_INPUT", "대화가 너무 길어요. 새 대화로 다시 물어봐 주세요.")
        from agent.loop import run_agent
        from agent.tools import ToolBox
        who = None if is_admin else _agent_who(request)
        if who is not None and _quota_take(who) > agent_public_daily:  # 먼저 차감하고 비교(동시 요청 틈 없음), DB 오류면 막는다
            raise ApiError(429, "AGENT_QUOTA", f"오늘 AI 상담 한도({agent_public_daily}번)를 다 썼어요. 내일 다시 써 주세요.")
        messages = [m.model_dump() for m in body.messages]

        def events():
            if not _ai_budget_left(is_admin):
                yield {"type": "error", "message": "오늘 AI 상담에 쓸 수 있는 토큰 한도를 다 썼어요. 내일 다시 이용해 주세요."}
                yield {"type": "done", "unverified_numbers": []}
                return
            yield from run_agent(agent_client, ToolBox(lambda name, date=None: load(name, date), market=prices.rows,
                                                      refresh=_agent_refresh if is_admin else None, power=cached_power), messages,
                                 on_usage=usage.add, max_tokens=None if is_admin else agent_public_request_tokens,
                                 max_turns=8 if is_admin else 6, exclude_tools=() if is_admin else ("refresh_market",),
                                 tracer=agent_tracer, trace_user="admin" if is_admin else who,
                                 trace_meta={"public": not is_admin}, public_errors=not is_admin)

        def sse():
            # 도구 계산·모델 응답을 기다리는 동안 agent_ping_seconds마다 SSE 주석을 보내 연결을 살린다
            # (2026-10-12: 데모에서 31초 도구 + 모델 응답 동안 조용해 끊겨 '호출'에서 멈췄다)
            import queue
            import threading
            q: queue.Queue = queue.Queue()
            end = object()

            def work():
                try:
                    for e in events():
                        if not is_admin and e.get("type") == "tool_result":
                            e = {"type": "tool_result", "name": e.get("name")}  # 공개 사용자에게는 도구 결과 본문을 보내지 않는다
                        q.put(e)
                finally:
                    try:
                        agent_tracer.flush()  # 무료 서버는 곧 잠들 수 있다 — 대화가 끝나면 바로 보낸다
                    except Exception as e:  # noqa: BLE001
                        _log.warning("추적 전송 실패: %s", type(e).__name__)
                    q.put(end)

            threading.Thread(target=work, daemon=True).start()
            while True:
                try:
                    e = q.get(timeout=agent_ping_seconds)
                except queue.Empty:
                    yield ": ping\n\n"
                    continue
                if e is end:
                    return
                yield "data: " + json.dumps(e, ensure_ascii=False, default=str) + "\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    class VisionIn(BaseModel):
        image: str
        name: str | None = None
        boss_defense: float = 300.0
        boss: str | None = None
        setting: dict | None = None
        seen: list[str] = []
        tooltips_only: bool = True  # 툴팁 없는 화면은 AI에 보내지 않는다(목록 화면도 읽으려면 false)
        scan_id: str | None = Field(None, max_length=64)  # 화면 연결마다 새로(인식 개수를 연결 단위로 센다)

    @app.get("/api/character/{name}/consult")
    def consult(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
                boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None, sf: str | None = None):
        """목표 세팅 컨설팅: 성(17·18·21·22)마다 한 번에 갈아탈 방어구·장신구 세팅과 살 템·강화 비용.
        sf: 강화 비용에 넣을 스타포스 이벤트(쉼표: shining, discount30, destroy_down30, guarantee_5_10_15, restore_discount20, protect)."""
        events = sf_events(sf)
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("consult", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, events),
                    lambda: service.consult(snap, b, cooldown_main_pct, events, prices.rows()))

    def sf_events(sf: str | None):
        from engine.market.events import Events
        try:
            return Events.parse(sf)
        except ValueError as e:
            raise ApiError(400, "BAD_EVENTS", str(e)) from None

    @app.get("/api/character/{name}/consult/mix")
    def consult_mix(name: str, star: int = Query(22, ge=0, le=30), budget: float | None = Query(None, ge=0, le=1e16),
                    total: float | None = Query(None, ge=0, le=1e16), prices: float = Query(0, ge=0, le=1e16),
                    boss_defense: float = 300.0, cooldown_main_pct: float | None = None, date: str | None = None,
                    boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None,
                    sf: str | None = None, fragment_price: float = Query(7e6, ge=0, le=1e10),
                    erda: int | None = Query(None, ge=0, le=100000)):
        """섞은 목표: 큐브에 쓸 메소(budget) 안에서 칸마다 잠재·에디 목표를 따로 고른 조합과 그 정확한 보스 실딜.
        total(가진 메소 전체)을 주면 성까지 같이 고른다 — 성마다 강화 평균과 prices(넣은 살 템 시세)를 빼고 잰다.
        fragment_price: 솔 에르다 조각 1개 값(메소, 기본 700만 — total일 때 HEXA 코어 레벨업을 같이 고른다. 0이면 넣지 않는다).
        erda: 가진 솔 에르다 개수(거래 불가 — 주면 HEXA 코어를 그 개수 안에서만 고른다. 없으면 한도 없이 고르고 필요한 개수를 적는다)."""
        if (budget is None) == (total is None):
            raise ApiError(422, "BAD_REQUEST", "budget(큐브에 쓸 메소)과 total(가진 메소 전체) 중 하나만 주세요.")
        events = sf_events(sf)
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        if total is not None:
            total, prices = float(int(total // 1e8) * 1e8), float(int(prices // 1e8) * 1e8)
            spent = {"builds_ms": 0.0, "builds_computed": 0}   # 운영 진단(2026-11-27): 저장한 계산을 실제로 다시 쓰는지

            def builds_for(star, setting, b_):           # 성마다의 컨설팅 계산은 가진 메소와 상관없다 — 저장해 두고 다시 쓴다
                from engine.market.consult import consult as consult_builds
                t0 = time.perf_counter()

                def compute():
                    spent["builds_computed"] += 1
                    return consult_builds(snap, setting, b_, service.CATALOG, stars=(star,), cooldown_main_pct=cooldown_main_pct,
                                          sf=events.starforce())
                out = memo("consult_star", name, date, (star, boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, events),
                           compute)
                spent["builds_ms"] += (time.perf_counter() - t0) * 1000
                return out

            def best():
                t0 = time.perf_counter()
                r = service.consult_best(snap, b, total, prices, cooldown_main_pct, events, builds_for, fragment_price, erda)
                return {**r, "timing": {**spent, "total_ms": (time.perf_counter() - t0) * 1000}}
            return memo("consult_best", name, date, (total, prices, boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, events,
                                                      fragment_price, erda),
                        best)
        budget = float(int(budget // 1e8) * 1e8)              # 1억 단위(같은 계산을 다시 쓰게)
        return memo("consult_mix", name, date, (star, budget, boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct),
                    lambda: service.consult_mix(snap, b, star, budget, cooldown_main_pct))

    @app.get("/api/character/{name}/paths")
    def upgrade_paths(name: str, boss_defense: float = 300.0, cooldown_main_pct: float | None = None,
                      date: str | None = None, sf: str | None = None, miracle: bool = False,
                      spare_price: float | None = None, fragment_price: float | None = None, hexa_sunday: bool = False,
                      spare_by_slot: str | None = None, flame_prices: str | None = None, boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        """sf: 스타포스 이벤트(쉼표: shining, discount30, destroy_down30, guarantee_5_10_15, restore_discount20, protect),
        miracle: 미라클 타임, spare_price: 파괴 시 스페어 1개 값(메소), fragment_price: 솔 에르다 조각 1개 값(메소, HEXA 경로),
        hexa_sunday: HEXA 스탯 썬데이(메인 5레벨 이상 확률 ×1.2),
        flame_prices: 환생의 불꽃 1개 값 '불꽃:메소'를 쉼표로(강력·타오르는·영원·검은·심연, 추옵 경로)."""
        from engine.market.events import Events
        try:
            events = Events.parse(sf, miracle, spare_price, fragment_price, hexa_sunday, spare_by_slot, flame_prices)
        except ValueError as e:
            raise ApiError(400, "BAD_EVENTS", str(e)) from None
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("paths", name, date, (boss_defense, boss, arcane_force, authentic_force, cooldown_main_pct, sf, miracle, spare_price,
                                         fragment_price, hexa_sunday, spare_by_slot, flame_prices),
                    lambda: service.paths(snap, b, prices.rows(), cooldown_main_pct, events=events))

    @app.get("/api/character/{name}/target-roadmap")
    def target_roadmap(name: str, target_gain: float = 30.0, boss_defense: float = 300.0,
                       date: str | None = None, sf: str | None = None, miracle: bool = False,
                       spare_price: float | None = None, fragment_price: float | None = None, hexa_sunday: bool = False,
                      spare_by_slot: str | None = None, boss: str | None = None, arcane_force: int | None = None, authentic_force: int | None = None):
        """목표 실딜 로드맵(2026-12-04 사용자: 우리 계산값으로): 지금 보스 실딜을 100으로 놓고 target_gain(%)만큼 올리는 순서.
        전에는 MapleScouter 효율·보스컷의 배율을 사람이 옮겨 넣었다 — 다른 사이트 계산 결과를 입력으로 쓰지 않는다."""
        from engine.market.events import Events
        if not 0 < target_gain <= 1000:
            raise ApiError(400, "BAD_GAIN", "목표 실딜 상승은 0보다 크고 1000% 이하로 넣어 주세요.")
        try:
            events = Events.parse(sf, miracle, spare_price, fragment_price, hexa_sunday, spare_by_slot)
        except ValueError as e:
            raise ApiError(400, "BAD_EVENTS", str(e)) from None
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return service.target_roadmap(snap, b, prices.rows(), 100.0, 100.0 + target_gain, events)

    @app.get("/api/character/{name}/budget-roadmap")
    def budget_roadmap(name: str, budget: float | None = None, steps: int | None = None, boss_defense: float = 300.0,
                       date: str | None = None, boss: str | None = None,
                       arcane_force: int | None = None, authentic_force: int | None = None, sf: str | None = None,
                       fragment_price: float | None = Query(None, ge=0, le=1e10), erda: int | None = Query(None, ge=0, le=100000),
                       cubes: str | None = Query(None, max_length=80)):
        """업그레이드 계획: 억당 효율 순 단계와 누적 실딜. budget(가진 메소)이 있으면 그 안에서, 없으면 앞의 steps개.
        fragment_price: 솔 에르다 조각 1개 메소(빼면 700만, 0이면 HEXA 제외), erda: 가진 솔 에르다(HEXA 코어는 그 안에서).
        cubes: 가진 교환 불가 큐브 '골드:300,실버:20,브론즈:5'(2026-12-07 — 등급 올리기에 먼저 쓰고, 다 쓰면 메소 재설정)."""
        if budget is not None and not service.MIN_BUDGET <= budget <= 1e13:
            raise ApiError(400, "BAD_BUDGET", "예산은 메소로 넣어 주세요(50억 → 5000000000).")
        if steps is not None and not 1 <= steps <= 120:
            raise ApiError(400, "BAD_STEPS", "단계 수는 1~120 사이여야 해요.")
        events = sf_events(sf) if sf else None           # sf: 스타포스 이벤트(쉼표 — shining, discount30, destroy_down30, guarantee_5_10_15 …)
        if cubes:
            from engine.market.events import Events, parse_owned
            try:
                events = dataclasses.replace(events or Events(), owned_cubes=parse_owned(cubes))
            except ValueError as e:
                raise ApiError(400, "BAD_CUBES", str(e)) from None
        snap, b = pick(load(name, date), boss_defense, boss, arcane_force, authentic_force)
        return memo("budget-roadmap", name, date, (boss_defense, boss, arcane_force, authentic_force, budget, steps, events, fragment_price, erda),
                    lambda: service.budget_roadmap(snap, b, prices.rows(), budget, steps, events, fragment_price, erda))

    class MarketRefreshIn(BaseModel):
        name: str
        slots: list[str] | None = None
        max_searches: int = Field(15, ge=1, le=30)
        boss_defense: float = 300.0
        boss: str | None = None

    def _market_refresh(name: str, slots=None, max_searches: int = 15, boss_defense: float = 300.0,
                        boss: str | None = None) -> dict:
        if not auction_mcp_command:
            raise ApiError(503, "AUCTION_DISABLED",
                           "경매장 검색 연결이 꺼져 있어요. 로컬 PC에서 AUCTION_MCP_CMD(예: npx.cmd -y maple-auction-mcp)를 "
                           ".env에 넣고, 크롬에 maple-auction-mcp 확장을 설치해 웹 경매장에 로그인해 주세요.")
        from server.auction_mcp import McpUnavailable, refresh_market
        try:
            snap, b = pick(load(name, None), boss_defense, boss)
            return refresh_market(snap, auction_mcp_command, prices, slots, max_searches, b)
        except McpUnavailable as e:
            raise ApiError(503, "AUCTION_UNAVAILABLE", str(e)) from None

    @app.post("/api/market/refresh")
    def market_refresh(body: MarketRefreshIn, request: Request):
        """로드맵 다음 단계 조건으로 웹 경매장을 검색(판매 중·판매 완료)해 관측 시세에 넣는다(관리자, 일일 검색 한도 소진)."""
        if not (session_secret and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())):
            raise ApiError(401, "UNAUTHORIZED", "관리자 로그인이 필요합니다.")
        return _market_refresh(body.name, body.slots, body.max_searches, body.boss_defense, body.boss)

    def _agent_refresh(name, slots=None, max_searches=10):
        try:
            return _market_refresh(name, slots, min(int(max_searches), 15))
        except ApiError as e:
            return {"error": e.message}

    @app.get("/api/market/observed")
    def market_observed(request: Request):
        """화면 분석으로 쌓인 관측 시세(관리자 전용)."""
        if not (session_secret and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())):
            raise ApiError(401, "UNAUTHORIZED", "관리자 로그인이 필요합니다.")
        rows = prices.rows()
        return {"count": len(rows), "rows": rows[-200:]}

    class VisionEvalIn(BaseModel):
        name: str
        boss_defense: float = 300.0
        boss: str | None = None
        listings: list[dict]

    @app.get("/api/market/stats")
    def market_stats():
        """쌓인 경매장 관측 기록 수(부위별, 첫·마지막 날짜). 공개."""
        return observations.stats()

    @app.get("/api/market/export.csv")
    def market_export(request: Request):
        """관측 기록 전체 CSV(관리자)."""
        _require_admin(request)
        from fastapi.responses import Response
        return Response(observations.export_csv(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=observations.csv"})

    @app.post("/api/vision/evaluate")
    def vision_evaluate(body: VisionEvalIn, request: Request):
        """이미 화면에서 읽은 매물을 다시 평가한다(캐릭터 조회 전에 읽은 줄). 비전 호출 없음 — 일반 유저도 쓴다."""
        snap, b = pick(load(body.name, None), body.boss_defense, body.boss)
        return {"items": service.vision_items(snap, None, b, body.listings[:50], [])}

    @app.post("/api/vision/listings")
    def vision_listings(body: VisionIn, request: Request):
        """공유된 경매장 탭 캡처 → 매물 추출·평가. 일반 사용자 요청은 넥슨 서버를 부르지 않는다(화면 픽셀 + 받아 둔 캐릭터 데이터만).
        관리자만 캐릭터 데이터가 없을 때 넥슨에서 받는다.
        일반 유저도 쓴다(AI 판독 IP당 하루 상한). 학습 데이터 저장·장비창 채점 기록은 관리자 화면만."""
        is_admin = bool(session_secret) and admin.valid_session(request.cookies.get(admin.COOKIE), session_secret, clock())
        if len(body.image) > 6_000_000:
            raise ApiError(413, "IMAGE_TOO_LARGE", "화면 이미지가 너무 커요(최대 약 4MB).")
        if agent_client is None:
            raise ApiError(503, "AGENT_DISABLED", "AI 기능이 설정되지 않았습니다(OPENAI_API_KEY).")
        if not body.image.startswith("data:image/"):
            raise ApiError(422, "INVALID_INPUT", "이미지(data URL)가 필요합니다.")
        from server.vision import ImageTooLarge, VisionError, VisionQuota, analyze_frame
        ip = request.client.host if request.client else "unknown"
        who = _quota_who(ip)
        # AI를 부르기 직전에만 한도를 본다. 2026-11-25 실사용: 하루 토큰 한도가 차자 화면 평가 전체가 막혔다 — AI 없이 되는 일
        # (같은 툴팁 재사용, 툴팁 없는 화면 건너뛰기, 로컬 OCR 판독)까지 막을 이유가 없다
        blocked = []

        def allow_ai() -> bool:
            if not _ai_budget_left(is_admin):
                blocked.append("budget")
                return False
            return is_admin or _quota_take(who) <= vision_public_daily  # 일반 사용자는 AI 판독 횟수를 차감
        scan = f"{who}:{body.scan_id}" if body.scan_id else None  # 다른 사용자의 스캔과 섞이지 않게 IP 해시를 붙인다
        on_tip = (lambda key, done: scans.mark(scan, key, done, clock())) if scan else None
        try:
            data = analyze_frame(agent_client, body.image, on_usage=usage.add, cache=frame_cache,
                                 tooltips_only=body.tooltips_only or not is_admin, allow_ai=allow_ai, on_tip=on_tip,
                                 ocr=ocr)
        except ImageTooLarge:
            raise ApiError(413, "IMAGE_TOO_LARGE", "화면 이미지가 너무 커요(4K 해상도 이하로 공유해 주세요).") from None
        except VisionQuota as e:
            extra = {"diag": {**e.diag, "kind": "AI 한도"}}  # 한도에 막혀도 진단은 돌려준다
            if blocked:
                raise ApiError(429, "TOKEN_BUDGET", "오늘 AI 판독에 쓸 수 있는 토큰 한도를 다 썼어요. "
                               "이미 읽은 매물과 AI 없이 읽히는 매물은 계속 평가돼요.", extra) from None
            raise ApiError(429, "VISION_QUOTA", f"오늘 화면 평가 한도({vision_public_daily}회)를 다 썼어요. 내일 다시 써 주세요.", extra) from None
        except VisionError as e:
            raise ApiError(422, "VISION_PARSE", str(e)) from None
        snap, vb = pick(load(body.name, None, fetch=is_admin) if body.name else None, body.boss_defense, body.boss)
        setting = Setting(**body.setting) if body.setting else None
        from server.vision import normalize_fee, power_of
        # 툴팁이 목록의 가격 칸을 가린다(2026-11-13) — 툴팁이 뜨기 전 목록 화면에서 읽어 둔 줄 중
        # 전투력 증가량이 같은 줄의 가격을 붙인다(목록 읽기는 AI 없이, server/listprice.py)
        list_memory.remember(who, data.get("list_rows") or [], clock())
        for x in data["listings"]:
            if not x.get("price") and (price := list_memory.lookup(who, power_of(x), clock())):
                x["price"], x["price_source"] = price, "목록"
        for x in data["listings"]:
            # 공개 사용자 판독은 공용 시세(추천에 쓰임)에 넣지 않는다 — 조작한 툴팁으로 모두의 추천을 오염시키지 않게(2026-10-17).
            # 지우지 않는 관측 기록에는 출처를 '공개화면'으로 따로 남기고, 지금 시세(rows)는 이 출처를 읽지 않는다
            try:
                observations.record(x if is_admin else {**x, "source": PUBLIC_SOURCE})  # 영구 관측 기록(IP·이미지 없음)
            except Exception as e:  # noqa: BLE001 — DB가 잠깐 안 돼도 평가는 계속한다
                _log.warning("관측 기록 실패: %s", type(e).__name__)
        if is_admin and not data.get("cached"):
            session_reads.extend(data["listings"] + data.get("equipped_items", []))
        names = [x.get("name") for x in data["listings"] + data.get("equipped_items", [])]
        kind = f"건너뜀({data['skipped']})" if data.get("skipped") else "재사용" if data.get("cached") else "OCR 판독" if data.get("ocr") else "판독"
        _log.info("화면 %s · 툴팁 %s개 · %s", kind, data.get("tooltips_found", 0), ", ".join(n or "?" for n in names) or "-")
        from server.vision import list_log, price_log
        _log.info("목록 판독 · %s", list_log(data.get("frame_size"), data.get("list_rows") or []))
        if kind.endswith("판독") and (prices_read := price_log(data["listings"])):
            _log.info("가격 판독 · %s", prices_read)  # 2026-11-13: 80억 7999만 9999를 1,931,721로 읽음 — 화면 글자를 남겨 원인을 본다
        dataset_on = dataset if is_admin else None  # 일반 유저 화면은 저장하지 않는다
        if dataset_on:
            dataset.log_frame({"kind": kind, "tooltips": data.get("tooltips_found", 0), "names": names})
        if dataset_on and data.get("skipped") == "툴팁 없음":  # '판독 중'은 툴팁 화면 — 툴팁 없는 화면 모음에 넣지 않는다
            dataset.save_skipped(body.image, {"skipped": data["skipped"]})
        # 내 PC 학습 데이터(켜졌을 때만). 캐시로 돌려준 같은 화면은 다시 저장하지 않는다
        frame_id = (dataset.save_frame(body.image, data)
                    if dataset_on and not data.get("cached") and not data.get("skipped") else None)
        items = service.vision_items(snap, setting, vb, data["listings"], set(body.seen))
        for it in items:
            it["frame_id"] = frame_id
        return {"tooltip_visible": data["tooltip_visible"], "fee_rate": normalize_fee(data.get("fee_rate")),
                "frame_id": frame_id, "items": items,
                "tip_boxes": data.get("tip_boxes") or [],   # 매물 카드에 붙일 툴팁 그림의 자리(화면 픽셀) — 그림은 브라우저에서만 자른다
                "equipped_items": data.get("equipped_items", []),  # 착용 템 판독(장비창 채점용, 매물 아님)
                "ai_remaining": None if is_admin else max(0, vision_public_daily - _quota_used(who)),
                # 진단(2026-11-25 실사용: 매물 4개에 '인식 13개', AI 판독 17회) — 왜 새 툴팁으로 봤는지·왜 AI로 넘어갔는지. 개인 정보 없음
                "diag": {**(data.get("diag") or {}), "kind": kind},
                **dict(zip(("recognized", "analyzing"), scans.counts(scan, clock()) if scan else (None, None)))}

    class VisionCorrectIn(BaseModel):
        frame_id: str
        signature: str
        name: str
        boss_defense: float = 300.0
        boss: str | None = None
        fields: dict

    _EDITABLE = ("name", "starforce", "level", "potentials", "additional", "price", "total")

    @app.post("/api/vision/correct")
    def vision_correct(body: VisionCorrectIn, request: Request):
        """화면에서 잘못 읽은 값을 고친다: 정답으로 저장하고, 고친 값으로 다시 평가한다."""
        _require_admin(request)
        if dataset is None:
            raise ApiError(503, "DATASET_DISABLED", "학습 데이터 저장이 꺼져 있어요(VISION_DATASET_DIR).")
        from server.vision import signature
        try:
            reading = dataset.reading(body.frame_id)
        except KeyError:
            raise ApiError(404, "FRAME_NOT_FOUND", "그 화면 기록을 찾지 못했어요.") from None
        read = next((x for x in reading.get("listings") or [] if signature(x) == body.signature), None)
        if read is None:
            raise ApiError(404, "LISTING_NOT_FOUND", "그 매물을 찾지 못했어요.")
        fields = {k: v for k, v in body.fields.items() if k in _EDITABLE}
        dataset.save_correction(body.frame_id, body.signature, fields)
        read = {**read, **fields, "corrected": True}
        if "potentials" in fields or "additional" in fields:
            read["potential_lines"] = list(fields.get("potentials", read.get("potential_lines") or []))
            read["additional"] = list(fields.get("additional", read.get("additional") or []))
            read["potentials"] = read["potential_lines"] + read["additional"]
        if "starforce" in fields:
            read["starforce_source"] = "사용자 수정"
        snap, b = pick(load(body.name, None), body.boss_defense, body.boss)
        item = service.vision_items(snap, None, b, [read], [])[0]
        item["frame_id"] = body.frame_id
        return {"item": item}

    class VisionScoreIn(BaseModel):
        name: str
        reads: list[dict]

    @app.post("/api/vision/score")
    def vision_score(body: VisionScoreIn, request: Request):
        """장비창 훑기 채점: 화면에서 읽은 툴팁을 넥슨 API의 착용 템(정답)과 항목별로 비교한다."""
        _require_admin(request)
        from server.score import score_reads
        # 화면 쪽에서 판독이 빠져도(2026-10-05 실측) 서버가 기억한 판독을 함께 채점한다
        return score_reads(load(body.name, None), list(session_reads) + body.reads[:100])

    @app.post("/api/vision/score/reset")
    def vision_score_reset(request: Request):
        _require_admin(request)
        session_reads.clear()
        return {"cleared": True}

    @app.get("/api/vision/dataset")
    def vision_dataset(request: Request):
        _require_admin(request)
        return {"enabled": dataset is not None, **(dataset.stats() if dataset else {"frames": 0, "corrected": 0})}

    if static_dir and pathlib.Path(static_dir, "index.html").exists():
        @app.middleware("http")
        async def _no_cache_index(request: Request, call_next):
            # 새로 빌드해도 브라우저가 옛 화면을 계속 쓰던 문제(2026-10-05): index.html은 매번 새로 확인하게 한다.
            # /assets/는 파일 이름에 해시가 붙어 있어 캐시해도 된다.
            response = await call_next(request)
            path = request.url.path
            if not path.startswith(("/api/", "/assets/")):
                response.headers["Cache-Control"] = "no-cache"
            if path == "/admin":   # 검색에 넣지 않는다(2026-12-02 — robots.txt에 적으면 자리를 알리는 셈이라 머리글로)
                response.headers["X-Robots-Tag"] = "noindex, nofollow"
            if (response.headers.get("content-type") or "").startswith("text/html"):
                # 보안 정책(2026-12-02 점검): 스크립트는 이 사이트 파일만, 그림은 넥슨 이미지·잘라 낸 툴팁(data:)만,
                # 글꼴은 Pretendard(jsdelivr)만, 다른 사이트에 끼워 넣기 금지. 화면 공유(display-capture)만 쓰고 카메라·마이크·위치는 끈다
                response.headers["Content-Security-Policy"] = CSP
                response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=(), display-capture=(self)"
            return response

        # 화면 주소(2026-12-02 사용자: URL에 # 쓰지 말 것) — /c/<닉네임>·/calc·/admin을 바로 열거나 새로고침해도 화면을 준다
        index_html = pathlib.Path(static_dir, "index.html")

        @app.get("/c/{name:path}", include_in_schema=False)
        @app.get("/calc", include_in_schema=False)
        @app.get("/admin", include_in_schema=False)
        @app.get("/privacy", include_in_schema=False)
        def _spa(name: str | None = None):
            return FileResponse(index_html, media_type="text/html")

        app.mount("/", StaticFiles(directory=static_dir, html=True), name="web")  # API 라우트 뒤에 둔다
    return app


def default_app() -> FastAPI:
    """실서버용: .env의 넥슨 키, 저장소의 .cache/ SQLite."""
    from nexon.client import DailyBudget, NexonClient, load_api_key
    from server import ocr as _ocr
    # 하루 넥슨 호출 몫(2026-12-03 보안 점검): 개발 단계 키는 하루 1,000회 — 뒤에서 도는 작업은 그 60%까지, 나머지는 사람이 직접 하는 조회 몫
    client = NexonClient(load_api_key(ROOT), budget=DailyBudget(int(_env("NEXON_DAILY_LIMIT") or 1000), 0.6))
    admin_hash, secret = _env("ADMIN_PASSWORD_HASH"), _env("SESSION_SECRET")
    agent_client = None
    if admin_hash and secret and _env("OPENAI_API_KEY"):
        import openai
        agent_client = openai.OpenAI(api_key=_env("OPENAI_API_KEY"))
        if _env("OPENAI_MODEL"):
            os.environ.setdefault("OPENAI_MODEL", _env("OPENAI_MODEL"))
    from nexon.client import find_setting_power
    return create_app(client.fetch_bundle, str(ROOT / ".cache" / "cache.sqlite3"), static_dir=str(ROOT / "web" / "dist"),
                      power_finder=lambda name, eq, hy, ab, today: find_setting_power(client, name, eq, hy, ab, today),
                      agent_client=agent_client, admin_password_hash=admin_hash, session_secret=secret,
                      agent_daily_token_budget=int(_env("AGENT_DAILY_TOKEN_BUDGET") or 200_000),
                      auction_mcp_command=_env("AUCTION_MCP_CMD"),
                      vision_dataset_dir=_env("VISION_DATASET_DIR"),
                      vision_public_daily=int(_env("VISION_PUBLIC_DAILY") or 20),
                      agent_public_daily=int(_env("AGENT_PUBLIC_DAILY") or 5),
                      vision_frames_per_min=int(_env("VISION_FRAMES_PER_MIN") or 240),
                      baseline_dates=int(_env("BASELINE_DATES") or 7),  # 2026-12-01 사용자: "늘 켜는 버프는 켜져 있다고 보고 계산" — 기준을 뽑으려고 과거 7개 날짜를 본다(4일 간격, 첫 조회 때 넥슨 호출 110회쯤 — 뒤에서, 30일 저장).
                      # 2026-11-24에는 껐었다(3개 날짜·'가장 낮은 값' 기준으로는 더 흔들렸다 — 2026-11-30에 그 계산을 고쳤다). 끄려면 BASELINE_DATES=0
                      ocr=_ocr.lazy_reader(),
                      sold_prices=_env("SOLD_PRICES") != "0")  # 경매장 판매 완료 시세(engine/data/auction_sold.json). 끄려면 SOLD_PRICES=0


def _env(key: str) -> str | None:
    """환경변수, 없으면 저장소 .env. 값은 출력하지 않는다."""
    import os
    if os.environ.get(key):
        return os.environ[key]
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}=") and line.split("=", 1)[1].strip():
                return line.split("=", 1)[1].strip()
    return None
