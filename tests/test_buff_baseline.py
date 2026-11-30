"""버프 없는 기준(2026-11-23): 넥슨 스탯창은 접속 종료 시점 값이라 그때 켜져 있던 버프가 섞인다.
실측(같은 캐릭터 15일치): 장비·세팅이 같은데 데미지 91→209%, 최종뎀 186.7→220.7%. 이때 잠재·에디 추천의 상승폭이 최대 1.2배 달라지고 1위가 바뀌었다.
과거 날짜들의 잔차 중 가장 낮은 값을 기준으로 쓰면 같은 답이 나온다."""
import dataclasses
import datetime as dt

from fastapi.testclient import TestClient

from engine.stats.evaluate import evaluate_setting, swap_item
from engine.stats.model import StatBlock
from engine.stats.metrics import BossProfile
from engine.stats.residual import _raw_calibrate, calibrate, clean_floors
from engine.stats.sets import SetCatalog
from helpers import bundle
from nexon.convert import snapshot
from server.app import create_app

CAT, BOSS = SetCatalog.load(), BossProfile("기준", 300.0)


def _buffed(snap, dmg=118.0, boss=66.0, fd_mult=1.118):
    """스탯창에 버프를 얹은 스냅샷(데미지·보공은 더하고 최종뎀은 곱한다)."""
    f = snap.final
    return dataclasses.replace(snap, final=dataclasses.replace(f, dmg=f.dmg + dmg, boss=f.boss + boss, fd=((1 + f.fd / 100) * fd_mult - 1) * 100))


def test_floors_take_the_lowest_value_per_item():
    clean = snapshot(bundle("레테"))
    a, b = _raw_calibrate(clean, CAT), _raw_calibrate(_buffed(clean), CAT)
    fl = clean_floors([b, a])
    assert fl["dmg"] == a.dmg < b.dmg and fl["boss"] == a.boss and abs(fl["fd_factor"] - a.fd_factor) < 1e-9
    assert clean_floors([]) == {}


def test_buffed_snapshot_with_floors_calibrates_like_the_clean_one():
    clean = snapshot(bundle("레테"))
    buffed = _buffed(clean)
    assert calibrate(buffed, CAT).dmg > calibrate(clean, CAT).dmg                      # 기준이 없으면 버프가 잔차에 들어간다
    fixed = dataclasses.replace(buffed, floors=clean_floors([_raw_calibrate(clean, CAT), _raw_calibrate(buffed, CAT)]))
    x, y = calibrate(fixed, CAT), calibrate(clean, CAT)
    assert (x.dmg, x.boss, x.cd, x.cr) == (y.dmg, y.boss, y.cd, y.cr) and abs(x.fd_factor - y.fd_factor) < 1e-9
    # 주스탯 잔차와 방무는 건드리지 않는다(실제로 변하는 값)
    assert x.stat_pct == _raw_calibrate(buffed, CAT).stat_pct and x.ied_remain == _raw_calibrate(buffed, CAT).ied_remain


def test_recommendation_no_longer_depends_on_buffs_at_logout():
    """같은 장비인데 조회 시점의 버프 때문에 '보공 줄'의 가치가 달라지던 것 — 기준을 쓰면 같아진다."""
    clean = snapshot(bundle("레테"))
    buffed = _buffed(clean)
    setting = clean.active_setting
    def boss_line_gain(s):
        it = s.equipment_presets[setting.equipment]["보조무기"]
        better = dataclasses.replace(it, stats=it.stats + StatBlock(boss=30.0))
        return swap_item(s, setting, "보조무기", better, BOSS, CAT) / evaluate_setting(s, setting, BOSS, CAT)
    fixed = dataclasses.replace(buffed, floors=clean_floors([_raw_calibrate(clean, CAT), _raw_calibrate(buffed, CAT)]))
    assert abs(boss_line_gain(buffed) - boss_line_gain(clean)) > 0.002      # 버프가 섞이면 답이 달라진다
    assert abs(boss_line_gain(fixed) - boss_line_gain(clean)) < 1e-9        # 기준을 쓰면 같다


def test_server_fetches_past_anchor_dates_only_when_enabled(tmp_path):
    calls = []
    def fetch(name, day):
        calls.append(day)
        return bundle("레테")
    now = dt.datetime(2026, 11, 23, 12, tzinfo=dt.timezone(dt.timedelta(hours=9))).timestamp()
    off = TestClient(create_app(fetch, str(tmp_path / "a.sqlite3"), clock=lambda: now))
    assert off.get("/api/character/레테").json()["baseline"] is None
    assert calls == [None]
    calls.clear()
    on = TestClient(create_app(fetch, str(tmp_path / "b.sqlite3"), clock=lambda: now, baseline_dates=2, baseline_background=False))
    body = on.get("/api/character/레테").json()
    assert calls[0] is None and len(calls) == 3
    assert all(d.toordinal() % 4 == 0 and d <= dt.date(2026, 11, 21) for d in calls[1:]) and calls[1] - calls[2] == dt.timedelta(days=4)
    assert body["baseline"] == {"pending": False, "buffed": False, "lowered": [], "note": "최근 한 달의 스탯창과 비교해 지금 스탯창이 기준(늘 켜는 버프가 켜진 상태)과 같은 것을 확인했어요."}
    calls.clear()
    on.get("/api/character/레테/settings")                                  # 과거 날짜는 캐시에서 — 다시 부르지 않는다
    assert calls == []


def test_baseline_failure_never_breaks_the_lookup(tmp_path):
    from nexon.client import RateLimited
    def fetch(name, day):
        if day is not None:
            raise RateLimited("OPENAPI00007", "호출량 초과", 429)
        return bundle("레테")
    calls = []
    def counting(name, day):
        calls.append(day)
        return fetch(name, day)
    c = TestClient(create_app(counting, str(tmp_path / "c.sqlite3"), baseline_dates=3, baseline_background=False))
    r = c.get("/api/character/레테")
    assert r.status_code == 200 and r.json()["baseline"] is None
    n = len(calls)
    assert c.get("/api/character/레테/settings").status_code == 200
    assert len(calls) == n                                                  # 실패한 뒤에는 잠시 다시 두드리지 않는다


def test_background_fetch_answers_first_then_fills_the_baseline(tmp_path):
    """2026-11-23 사용자 결정: 과거 날짜는 뒤에서 불러온다 — 첫 조회는 바로 답하고 pending, 다 불러오면 다음 조회부터 기준을 쓴다."""
    import threading
    gate, calls = threading.Event(), []
    def fetch(name, day):
        calls.append(day)
        if day is not None:
            gate.wait(5)                                                    # 과거 날짜는 느리다
        return bundle("레테")
    now = dt.datetime(2026, 11, 23, 12, tzinfo=dt.timezone(dt.timedelta(hours=9))).timestamp()
    app = create_app(fetch, str(tmp_path / "d.sqlite3"), clock=lambda: now, baseline_dates=2)
    c = TestClient(app)
    first = c.get("/api/character/레테").json()                              # 과거 날짜를 기다리지 않는다
    assert first["baseline"]["pending"] is True and first["baseline"]["buffed"] is False
    assert c.get("/api/character/레테").json()["baseline"]["pending"] is True
    assert len(app.state.baseline_jobs) == 1                                # 같은 캐릭터로 두 번 시작하지 않는다
    gate.set()
    for t in app.state.baseline_jobs:
        t.join(5)
    done = c.get("/api/character/레테").json()["baseline"]
    assert done["pending"] is False and done["buffed"] is False
    assert [d for d in calls if d is not None] and len([d for d in calls if d is not None]) == 2


def test_one_odd_day_does_not_become_the_baseline():
    """2026-11-30 내신부레테 16일 실측: 평소 데미지 33·크뎀 25·최종뎀 배수 2.867인데 하루(11월 14일, 평소와 다른 프리셋 조합)의 보정이
    데미지 25·보공 19·크뎀 0으로 낮게 나왔다 — '가장 낮은 값'이 기준이면 그 하루 때문에 보스 세팅 스탯공격력을 6~8% 낮게 예측했다.
    가장 자주 나온 값을 기준으로 삼고(같은 횟수면 낮은 쪽, 되풀이가 없으면 전처럼 가장 낮은 값), 공/마 고정값은 가운데 값을 쓴다."""
    from engine.stats.residual import Calibration

    def cal(dmg, boss, cd, fd, matk):
        return Calibration(ap={}, stat_pct={}, attack_flat={"ATK": 0.0, "MATK": matk}, dmg=dmg, boss=boss, cd=cd, cr=65.0, fd_factor=fd, ied_remain=0.3)
    # 실측 순서 그대로(지금 = 버프가 켜진 11월 28일, 그 앞 7일): 데미지·보공·크뎀·최종뎀 배수·마력 고정값
    days = [cal(54, 45, 33, 2.8893, 507), cal(33, 45, 25, 2.867, 563), cal(33, 85, 25, 2.867, 624), cal(33, 85, 25, 2.867, 536),
            cal(33, 65, 25, 2.867, 536), cal(71, 65, 33, 2.8893, 537), cal(33, 65, 33, 2.8893, 537), cal(25, 19, 0, 2.867, 465)]
    fl = clean_floors(days)
    assert fl["dmg"] == 33                                                     # 하루짜리 버프(54·71)도 이상한 하루(25)도 아니다
    # 2026-12-01 사용자: "유저들이 무조건 켜는 버프(쓸만한 샤프 아이즈 같은 것)는 켜져 있다고 보고 계산" — 크뎀·최종뎀 배수는
    # 되풀이해 보인 값 중 높은 쪽(33 = 25 + 쓸만한 샤프 아이즈 8%, 2.8893)이 기준이다. 전날에는 꺼진 상태(25·2.867)를 기준으로 삼았었다
    assert (fl["cd"], fl["fd_factor"]) == (33, 2.8893)
    assert fl["boss"] == 65                                                    # 가장 자주 나온 값 — 지금 값(45)이 더 낮으면 calibrate가 45를 그대로 둔다
    assert fl["attack_flat"]["MATK"] == 536                                    # 가운데 값(465도 624도 아니다)
    assert clean_floors(days[:2])["dmg"] == 33 and clean_floors(days[:2])["attack_flat"]["MATK"] == 507   # 날이 둘뿐이면 전처럼 낮은 쪽
    assert clean_floors([cal(40, 45, 25, 2.867, 500), cal(33, 45, 25, 2.867, 500), cal(40, 45, 25, 2.867, 500), cal(33, 45, 25, 2.867, 500)])["dmg"] == 33  # 같은 횟수면 낮은 쪽


def test_always_on_buffs_are_assumed_on_even_when_the_stat_window_was_saved_without_them():
    """2026-12-01 사용자: 늘 켜는 버프는 켜진 상태가 기준이다. 버프를 끈 채 나온 날(크뎀 25)도, 하루짜리 버프가 더 얹힌 날(크뎀 76)도
    보정은 켜진 상태(33)가 된다 — 조회한 날에 따라 답이 달라지지 않는다. 데미지·보공은 전처럼 평소 값을 넘지 않게만 자른다."""
    from engine.stats.residual import Calibration
    snap = snapshot(bundle("레테"))
    raw = _raw_calibrate(snap, CAT)

    def day(cd, fd, dmg):
        return dataclasses.replace(raw, cd=cd, fd_factor=fd, dmg=dmg)
    off, on, event = day(raw.cd, raw.fd_factor, raw.dmg), day(raw.cd + 8, raw.fd_factor * 1.0078, raw.dmg), day(raw.cd + 51, raw.fd_factor * 1.0078, raw.dmg + 128)
    fl = clean_floors([off, off, on, on, event, off])
    assert fl["cd"] == raw.cd + 8 and fl["dmg"] == raw.dmg
    got = calibrate(dataclasses.replace(snap, floors=fl), CAT)                # 지금 스탯창은 꺼진 상태(레테 fixture)
    assert got.cd == raw.cd + 8 and abs(got.fd_factor - raw.fd_factor * 1.0078) < 1e-9 and got.dmg == raw.dmg
    assert isinstance(got, Calibration)


def test_answers_computed_before_the_baseline_arrived_are_not_reused_after_it(tmp_path):
    """2026-12-01: 기준일을 뒤에서 다 불러온 직후 화면이 세팅 순위를 다시 물어도, 60초 동안은 기준 없이 계산해 저장해 둔 옛 답이 돌아왔다
    (화면은 그 뒤 다시 묻지 않는다 — 옛 숫자가 남는다). 기준이 바뀌면 저장해 둔 답을 버린다."""
    import copy
    import threading
    gate = threading.Event()

    def on_day(body):                                                       # 늘 켜는 버프가 켜진 날의 스탯창: 크리티컬 데미지 +8%
        out = copy.deepcopy(body)
        for row in out["character/stat"]["final_stat"]:
            if row["stat_name"] == "크리티컬 데미지":
                row["stat_value"] = str(float(row["stat_value"]) + 8)
        return out

    def fetch(name, day):
        if day is None:
            return bundle("레테")
        gate.wait(5)
        return on_day(bundle("레테"))
    now = dt.datetime(2026, 11, 23, 12, tzinfo=dt.timezone(dt.timedelta(hours=9))).timestamp()
    app = create_app(fetch, str(tmp_path / "e.sqlite3"), clock=lambda: now, baseline_dates=2)
    c = TestClient(app)
    assert c.get("/api/character/레테").json()["baseline"]["pending"] is True
    before = c.get("/api/character/레테/settings").json()["best"]["final"]["cd"]      # 기준 없이 계산해 저장된 답
    gate.set()
    for t in app.state.baseline_jobs:
        t.join(5)
    done = c.get("/api/character/레테").json()["baseline"]
    assert done["pending"] is False and done["buffed"] is True and "cd" in done["lowered"]
    after = c.get("/api/character/레테/settings").json()["best"]["final"]["cd"]       # 시계가 멈춰 있어도(저장 시간 안) 새로 계산한다
    assert after == before + 8
