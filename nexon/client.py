"""넥슨 Open API(메이플스토리 KMS) 동기 클라이언트.

오류 판정은 HTTP 상태가 아니라 본문의 `error` 키로 한다. 재시도하지 않는다 — 호출량 초과는 호출자에게 그대로 알린다.
"""
import contextlib
import contextvars
import datetime as dt
import os
import pathlib
import threading
import time

import httpx

BASE_URL = "https://open.api.nexon.com/maplestory/v1/"
EARLIEST = dt.date(2023, 12, 21)
ENDPOINTS = (
    "character/basic",
    "character/stat",
    "character/item-equipment",
    "character/set-effect",
    "character/hyper-stat",
    "character/ability",
    "character/symbol-equipment",
    "user/union-raider",
    "character/link-skill",
)
# 2026-10-07: HEXA 스탯·HEXA 코어(헥사 경로용) — 실패해도 나머지 계산은 한다
OPTIONAL_ENDPOINTS = ("character/hexamatrix-stat", "character/hexamatrix")


class NexonError(Exception):
    def __init__(self, code: str | None, message: str, status: int):
        super().__init__(f"[{code}] {message} (HTTP {status})")
        self.code = code
        self.message = message
        self.status = status


class CharacterNotFound(NexonError):
    """닉네임에 해당하는 캐릭터가 없다 (OPENAPI00004 on /id)."""


class RateLimited(NexonError):
    """API 호출량 초과 (OPENAPI00007)."""


class DailyCapReached(RateLimited):
    """이 서버가 정한 하루 호출 몫을 다 썼다(2026-12-03 보안 점검: 새 캐릭터 첫 조회가 뒤에서 110번쯤 불러 키의 하루 호출량을
    몇 번 만에 다 쓸 수 있었다). 넥슨 쪽 초과(RateLimited)와 같게 다룬다 — 받아 둔 값이 있으면 그걸로 답한다."""


# 뒤에서 도는 작업(과거 기준일·세팅 전투력 찾기)이 부르는 호출인지. 스레드를 새로 띄우면 기본값(False)이라 작업 안에서 켠다
_BACKGROUND = contextvars.ContextVar("nexon_background", default=False)


@contextlib.contextmanager
def background_calls():
    """이 안의 넥슨 호출은 '뒤에서 도는 작업' 몫으로 센다(하루 몫의 background_share까지만)."""
    token = _BACKGROUND.set(True)
    try:
        yield
    finally:
        _BACKGROUND.reset(token)


class DailyBudget:
    """하루(한국 시간) 넥슨 호출 수. 뒤에서 도는 작업은 limit × background_share까지만 — 나머지는 사람이 직접 하는 조회 몫.
    서버 메모리에만 센다(재시작하면 0부터)."""

    def __init__(self, limit: int, background_share: float = 0.6, clock=time.time):
        self.limit, self.background_share, self._clock = limit, background_share, clock
        self._lock = threading.Lock()
        self._day, self._used = None, 0

    def _today(self):
        return dt.datetime.fromtimestamp(self._clock(), dt.timezone(dt.timedelta(hours=9))).date()

    def take(self) -> None:
        cap = self.limit * self.background_share if _BACKGROUND.get() else self.limit
        with self._lock:
            today = self._today()
            if today != self._day:
                self._day, self._used = today, 0
            if self._used >= cap:
                raise DailyCapReached("DAILY_CAP", f"오늘 넥슨 호출 몫({int(cap)}회)을 다 썼습니다.", 429)
            self._used += 1

    def used(self) -> int:
        with self._lock:
            return self._used if self._day == self._today() else 0


class Unavailable(NexonError):
    """데이터 준비 중·게임 점검·API 점검 (OPENAPI00009/00010/00011)."""


class InvalidKey(NexonError):
    """키가 없거나 권한이 없다 (OPENAPI00002/00005)."""


_BY_CODE = {
    "OPENAPI00002": InvalidKey,
    "OPENAPI00005": InvalidKey,
    "OPENAPI00007": RateLimited,
    "OPENAPI00009": Unavailable,
    "OPENAPI00010": Unavailable,
    "OPENAPI00011": Unavailable,
}


def _is_empty(body: dict) -> bool:
    return all(v is None or v == [] or v == {} or v == "" for k, v in body.items() if k != "date")


class NexonClient:
    def __init__(self, api_key: str, *, transport: httpx.BaseTransport | None = None, min_interval: float = 0.25,
                 budget: DailyBudget | None = None):
        self._http = httpx.Client(
            base_url=BASE_URL, headers={"x-nxopen-api-key": api_key}, transport=transport, timeout=10.0,
        )
        self._min_interval = min_interval
        self._last = 0.0
        self._pace = threading.Lock()  # 요청 간격은 스레드가 여럿이어도 지킨다(서버는 작업 스레드 여러 개가 같은 클라이언트를 쓴다)
        self.budget = budget  # None이면 하루 몫을 세지 않는다(도구 스크립트·테스트)

    def _request(self, path: str, params: dict) -> dict:
        if self.budget is not None:
            self.budget.take()
        with self._pace:
            wait = self._min_interval - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
        r = self._http.get(path, params=params)
        try:
            body = r.json()
        except ValueError:
            body = {}
        err = body.get("error") if isinstance(body, dict) else None
        if err:
            code = err.get("name")
            raise _BY_CODE.get(code, NexonError)(code, err.get("message", ""), r.status_code)
        if r.status_code >= 400:
            raise NexonError(None, "알 수 없는 오류 응답", r.status_code)
        return body

    def get_ocid(self, name: str) -> str:
        try:
            return self._request("id", {"character_name": name})["ocid"]
        except NexonError as e:
            if e.code == "OPENAPI00004":
                raise CharacterNotFound(e.code, f"캐릭터를 찾을 수 없습니다: {name}", e.status) from e
            raise

    def get(self, endpoint: str, ocid: str, day: dt.date | None = None) -> dict | None:
        params = {"ocid": ocid}
        if day is not None:
            if day < EARLIEST:
                raise ValueError(f"{EARLIEST.isoformat()} 이후 날짜만 조회할 수 있습니다: {day.isoformat()}")
            params["date"] = day.isoformat()
        body = self._request(endpoint, params)
        return None if _is_empty(body) else body

    def fetch_bundle(self, name: str, day: dt.date | None = None) -> dict[str, dict | None]:
        ocid = self.get_ocid(name)
        out = {ep: self.get(ep, ocid, day) for ep in ENDPOINTS}
        for ep in OPTIONAL_ENDPOINTS:  # 없어도 계산은 된다(헥사 경로만 빠진다)
            try:
                out[ep] = self.get(ep, ocid, day)
            except NexonError:
                out[ep] = None
        try:  # 6차 스킬(레벨별 효과 문장) — HEXA 코어 경로용
            out["character/skill_6"] = self._request("character/skill", {"ocid": ocid, "character_skill_grade": "6"})
        except NexonError:
            out["character/skill_6"] = None
        try:  # 5차 스킬(2026-12-05) — V 강화 코어('X 강화')의 40레벨 방무 20%, 5차 스킬 자체 방무를 스킬별 방무 계산에 쓴다
            out["character/skill_5"] = self._request("character/skill", {"ocid": ocid, "character_skill_grade": "5"})
        except NexonError:
            out["character/skill_5"] = None
        try:  # 하이퍼 패시브(2026-11-29) — 스킬별 방무(이그노어 가드)를 HEXA 스탯 방무 계산에 쓴다
            out["character/skill_hyperpassive"] = self._request("character/skill", {"ocid": ocid, "character_skill_grade": "hyperpassive"})
        except NexonError:
            out["character/skill_hyperpassive"] = None
        out["battle-practice/result"] = None
        if day is None:  # 본인 최신 연무장 기록(있으면 딜 지분으로 쓴다). 기록이 없으면 넥슨이 400을 준다
            try:
                reps = (self._request("battle-practice/replay-id", {"ocid": ocid}) or {}).get("replay_list") or []
                if reps:
                    latest = max(reps, key=lambda r: (r.get("period_no") or 0, r.get("register_date") or ""))
                    out["battle-practice/result"] = self._request("battle-practice/result",
                                                                  {"replay_id": latest["replay_id"]})
            except NexonError:
                pass
        return out


def _power_of(stat: dict | None) -> int | None:
    for row in (stat or {}).get("final_stat") or []:
        if row.get("stat_name") == "전투력":
            try:
                return int(float(row.get("stat_value")))
            except (TypeError, ValueError):
                return None
    return None


def find_setting_power(client: "NexonClient", name: str, equipment: int, hyper: int, ability: int, today: dt.date,
                       days: int = 30, checks: int = 8) -> dict | None:
    """그 세팅(장비·하이퍼·어빌 프리셋)을 끼고 있던 가장 최근 날의 인게임 전투력 — 넥슨이 준 값 그대로(계산하지 않는다).

    2026-11-30 사용자: 화면의 큰 숫자가 보스 세팅 '스탯공격력'(1억 3,342만)이었다 — 전투력이어야 한다. 세팅별 전투력은 넥슨이 주지 않고,
    공식(스탯 × 공마 × 데미지 × 크뎀)으로 계산하면 같은 캐릭터의 사냥·보스 기록 사이에서 7~15% 어긋났다(스탯창에 버프·스킬이 섞인다).
    그래서 지난 days일의 전투력(하루 1번 호출)을 보고, 최근 날부터 그날의 프리셋 번호가 같은지 확인한다.
    2026-12-04 사용자('행복누림공익 전투력 왜 저래'): 예전엔 전투력이 '높은' 날부터 봐서, 같은 프리셋이라도 그 뒤 장비를 바꾼 캐릭터에
    지금은 없는 장비의 기록(11월 11일 1억 2,246만 — 에테르넬 17성 4칸이 지금은 아케인 0성)을 보여 줬다. 최근 기록이 지금 장비에 가깝다.
    같은 전투력이 이어진 날들은 한 번만 본다(값마다 가장 최근 날). 장비 프리셋을 먼저 보고 다를 때는 하이퍼·어빌을 부르지 않는다.
    돌려주는 값: {"value", "date"} 또는 None(그 기간에 그 세팅으로 나온 날이 없음). 호출: days + 1 + checks × 3 이하."""
    ocid = client.get_ocid(name)
    seen: dict[int, dt.date] = {}                       # 전투력 → 그 값이 찍힌 가장 최근 날
    for back in range(1, days + 1):
        day = today - dt.timedelta(days=back)
        try:
            cp = _power_of(client.get("character/stat", ocid, day))
        except RateLimited:
            raise
        except (NexonError, ValueError):
            continue                                    # 어제 자료가 아직 없거나 캐릭터를 만들기 전
        if cp and cp not in seen:
            seen[cp] = day
    for cp, day in sorted(seen.items(), key=lambda kv: kv[1], reverse=True)[:checks]:   # 최근 날부터
        try:
            eq = (client.get("character/item-equipment", ocid, day) or {}).get("preset_no")
            if int(eq) != equipment:
                continue
            hy = (client.get("character/hyper-stat", ocid, day) or {}).get("use_preset_no")
            ab = (client.get("character/ability", ocid, day) or {}).get("preset_no")
            same = (int(hy), int(ab)) == (hyper, ability)
        except RateLimited:
            raise
        except (NexonError, ValueError, TypeError):
            continue
        if same:
            return {"value": cp, "date": day.isoformat()}
    return None


def load_api_key(root: pathlib.Path) -> str:
    """환경변수 NEXON_API_KEY, 없으면 root/.env 에서 읽는다. 값은 출력하지 않는다."""
    if os.environ.get("NEXON_API_KEY"):
        return os.environ["NEXON_API_KEY"]
    env = root / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("NEXON_API_KEY=") and line.split("=", 1)[1].strip():
                return line.split("=", 1)[1].strip()
    raise RuntimeError("NEXON_API_KEY가 없습니다. 환경변수나 .env에 넣어 주세요.")
