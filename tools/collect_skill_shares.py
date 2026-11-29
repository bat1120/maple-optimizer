"""직업별 보스 딜 지분(스킬 점유율) 기준값 모으기(2026-10-07): 넥슨 Open API 연무장(battle-practice) 결과.

공식 랭킹(ranking/overall, 직업 필터) 상위 캐릭터의 최신 연무장 기록에서 스킬별 damage_percent를 모아
직업마다 스킬별 중앙값을 engine/data/skill_share.json에 쓴다. 캐릭터 이름·리플레이 ID는 저장하지 않는다(직업 집계만).
연무장 조건: 방어율 380% 허수아비, 고정 버프 — 실제 보스와 다를 수 있다(나무위키 '연무장').

사용: uv run python tools/collect_skill_shares.py 레테 [히어로 …] [--top 8]
API 호출: 직업당 랭킹 1~3회 + 캐릭터당 2회.
"""
import argparse
import datetime as dt
import json
import pathlib
import statistics
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.stats.jobs import _BRANCHES  # noqa: E402
from nexon.client import NexonClient, NexonError, RateLimited, load_api_key  # noqa: E402

OUT = ROOT / "engine" / "data" / "skill_share.json"


# 랭킹 API의 class 값은 '직업군-전직'인데 직업군 이름이 전사·마법사가 아닌 직업이 있다. 아래는 실제 호출로 확인한 값이다
# (2026-11-29: 기사단-소울마스터, 레지스탕스-블래스터·데몬슬레이어·데몬어벤져, 초월자-제로, 프렌즈 월드-키네시스 — 200명 모두 그 직업).
# 틀린 class를 주면 넥슨은 오류 대신 전체 랭킹(여러 직업이 섞인 200명)을 돌려준다 — 그 안의 두세 명만 보고 '없음'이 됐었다
_RANK_GROUPS = {"기사단": "소울마스터 미하일 플레임위자드 윈드브레이커 나이트워커 스트라이커",
                "레지스탕스": "블래스터 배틀메이지 와일드헌터 메카닉 데몬슬레이어 데몬어벤져 제논",
                "초월자": "제로", "프렌즈 월드": "키네시스"}


def rank_classes(job: str) -> list[str]:
    extra = [f"{g}-{job}" for g, names in _RANK_GROUPS.items() if job in names.split()]
    return extra + [f"{b}-{job}" for b in _BRANCHES.get(job, ())] + [f"{job}-{job}", f"{job}-전체 전직"]


def _rank(c: NexonClient, job: str, day: str) -> list[dict]:
    partial: list[dict] = []
    for cls in rank_classes(job):
        try:
            rows = (c._request("ranking/overall", {"date": day, "class": cls}) or {}).get("ranking") or []
        except RateLimited:
            raise                                       # 호출 한도는 '기록 없음'이 아니다 — 바로 멈춘다(2026-11-27: 삼키고 끝까지 불렀다)
        except NexonError:
            continue
        mine = [r for r in rows if job in (r.get("class_name"), r.get("sub_class_name"))]
        if len(mine) * 2 >= len(rows) and mine:              # 그 직업의 랭킹이 맞다
            return mine
        if len(mine) > len(partial):                         # 여러 직업이 섞인 목록(틀린 class) — 다른 후보가 없을 때만 쓴다
            partial = mine
    return partial


class Budget:
    """넥슨 호출 수를 세고 상한에서 멈춘다(2026-11-29) — 운영과 같은 키(개발 단계, 하루 1,000회)를 쓰기 때문에 하루에 쓸 만큼만 쓴다."""
    def __init__(self, client, limit: int):
        self.client, self.limit, self.used = client, limit, 0
        self._inner = client._request
        client._request = self._request

    def _request(self, path, params):
        if self.used >= self.limit:
            raise OutOfBudget()
        self.used += 1
        return self._inner(path, params)


class OutOfBudget(Exception):
    pass


def collect(c: NexonClient, job: str, top: int, day: str) -> dict | None:
    samples = []
    rows = _rank(c, job, day)
    if not rows:
        print(f"  {job}: 랭킹에서 이 직업을 찾지 못했어요(class 이름 후보 {rank_classes(job)})")
    for row in rows[: top * 8]:  # 연무장 기록이 있는 캐릭터가 드물다(2026-10-07 레테 상위 24명 중 1명)
        if len(samples) >= top:
            break
        try:
            ocid = c.get_ocid(row["character_name"])
            reps = (c._request("battle-practice/replay-id", {"ocid": ocid}) or {}).get("replay_list") or []
        except RateLimited:
            raise
        except NexonError:
            continue  # 연무장 기록이 없는 캐릭터
        if not reps:
            continue
        latest = max(reps, key=lambda r: (r.get("period_no") or 0, r.get("register_date") or ""))
        res = c._request("battle-practice/result", {"replay_id": latest["replay_id"]}) or {}
        shares = {s["skill_name"]: float(s["damage_percent"]) for s in res.get("skill_statistic") or []
                  if s.get("skill_name") and s.get("damage_percent") not in (None, "")}
        if shares:
            # 그 캐릭터의 HEXA 코어 레벨(2026-11-29) — 지분을 다른 캐릭터의 코어 레벨로 환산할 때 기준이 된다(없으면 30레벨로 본다)
            try:
                hx = c._request("character/hexamatrix", {"ocid": ocid}) or {}
            except RateLimited:
                raise
            except NexonError:
                hx = {}
            levels = {x["hexa_core_name"]: int(x["hexa_core_level"]) for x in hx.get("character_hexa_core_equipment") or []
                      if x.get("hexa_core_name") and x.get("hexa_core_level") is not None}
            samples.append({"period": latest.get("period_no"), "date": (latest.get("register_date") or "")[:10], "shares": shares,
                            "levels": levels})
    if not samples:
        return None
    names = sorted({k for s in samples for k in s["shares"]})
    med = {k: round(statistics.median(s["shares"].get(k, 0.0) for s in samples), 3) for k in names}
    cores = sorted({k for s in samples for k in s.get("levels", {})})
    with_levels = [s["levels"] for s in samples if s.get("levels")]
    core_levels = {k: int(statistics.median_low(lv[k] for lv in with_levels if k in lv)) for k in cores}
    return {"collected": dt.date.today().isoformat(), "samples": len(samples),
            **({"core_levels": core_levels, "level_samples": len(with_levels)} if core_levels else {}),
            "periods": sorted({s["period"] for s in samples}), "record_dates": sorted({s["date"] for s in samples}),
            "shares": {k: v for k, v in sorted(med.items(), key=lambda kv: -kv[1]) if v > 0}}


def merge_job(data: dict, job: str, r: dict) -> bool:
    """표본이 기존보다 적은 결과로 덮어쓰지 않는다(2026-11-02: 렌 6명 → 1명으로 덮일 뻔). 바꿨으면 True."""
    old = data["jobs"].get(job)
    # 코어 레벨 없이 받아 둔 직업은 코어 레벨이 붙은 새 결과로 바꾼다(2026-11-29) — 표본이 절반 밑으로 줄어들 때만 빼고
    gains_levels = bool(old) and not old.get("core_levels") and bool(r.get("core_levels")) and r["samples"] * 2 >= old.get("samples", 0)
    if old and r["samples"] < old.get("samples", 0) and not gains_levels:
        return False
    data["jobs"][job] = r
    return True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs", nargs="+")
    ap.add_argument("--top", type=int, default=8)
    ap.add_argument("--max-calls", type=int, default=400, help="이번 실행에서 쓸 넥슨 호출 상한(운영과 같은 키, 하루 1,000회)")
    a = ap.parse_args()
    c = NexonClient(load_api_key(ROOT))
    budget = Budget(c, a.max_calls)
    day = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {
        "_source": "넥슨 Open API 연무장(battle-practice/result skill_statistic.damage_percent), 직업 랭킹 상위 캐릭터 최신 기록의 스킬별 중앙값",
        "_note": "연무장: 방어율 380% 허수아비·고정 버프. 캐릭터 이름은 저장하지 않는다", "jobs": {}}
    for job in a.jobs:
        try:
            r = collect(c, job, a.top, day)
        except RateLimited:
            print(f"{job}: 넥슨 API 호출 한도에 걸려 여기서 멈춰요(운영과 같은 키) — 이 직업부터 다음에 다시")
            break
        except OutOfBudget:
            print(f"{job}: 이번 실행의 호출 상한({a.max_calls}회)을 다 써서 멈춰요 — 이 직업부터 다음에 다시")
            break
        print(job, "없음" if r is None else f"{r['samples']}명, 스킬 {len(r['shares'])}개, 코어 레벨 {r.get('level_samples', 0)}명", f"(누적 호출 {budget.used})")
        if r and not merge_job(data, job, r):
            print(f"  {job}: 기존 {data['jobs'][job]['samples']}명보다 적어 유지")
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"넥슨 호출 {budget.used}회")


if __name__ == "__main__":
    main()
