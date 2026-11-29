"""직업·구간별 실제 캐릭터로 모든 계산을 돌려 보는 점검(2026-11-29 사용자: "모든 캐릭터 모든 구간별 유저가 원하는 결과를 얻게").

1) fetch: 공식 랭킹(ranking/overall, 직업 필터)의 여러 쪽에서 직업마다 한 명씩 골라 넥슨 응답 묶음을 .data/sweep/에 저장한다
   (커밋하지 않는다 — 남의 캐릭터 데이터다). 한도에 걸리면 바로 멈춘다.
2) check: 저장한 묶음마다 화면이 부르는 계산을 전부 돌려 오류·빈 추천·이상한 숫자를 .data/sweep/report.json에 적는다.

사용: uv run python tools/sweep_users.py fetch [--pages 1,15,100] [--jobs 레테,히어로] [--limit 3000]
      uv run python tools/sweep_users.py check [--only 레테_p1] [--workers 4]
"""
import argparse
import concurrent.futures
import datetime as dt
import json
import math
import pathlib
import sys
import time
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

OUT = ROOT / ".data" / "sweep"
BUDGETS = (30e8, 300e8, 3000e8, 2e12, 2e13)


def fetch(pages: list[int], jobs: list[str] | None, limit: int) -> None:
    from collect_skill_shares import Budget, OutOfBudget, rank_classes

    from engine.stats.jobs import _TABLE
    from nexon.client import NexonClient, NexonError, RateLimited, load_api_key
    OUT.mkdir(parents=True, exist_ok=True)
    c = NexonClient(load_api_key(ROOT))
    budget = Budget(c, limit)
    day = (dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date() - dt.timedelta(days=2)).isoformat()
    cls_of: dict[str, str] = {}
    try:
        for page in pages:
            for job in jobs or sorted(_TABLE):
                path = OUT / f"{job}_p{page}.json"
                if path.exists():
                    continue
                rows = []
                for cls in ([cls_of[job]] if job in cls_of else rank_classes(job)):
                    try:
                        got = (c._request("ranking/overall", {"date": day, "class": cls, "page": page}) or {}).get("ranking") or []
                    except RateLimited:
                        raise
                    except NexonError:
                        continue
                    mine = [r for r in got if job in (r.get("class_name"), r.get("sub_class_name"))]
                    if mine and len(mine) * 2 >= len(got):
                        rows, cls_of[job] = mine, cls
                        break
                if not rows:
                    print(f"{job} p{page}: 랭킹 없음", flush=True)
                    continue
                for row in rows[:3]:                              # 오래 접속하지 않은 캐릭터는 데이터가 없다 — 세 명까지 본다
                    try:
                        body = c.fetch_bundle(row["character_name"])
                    except RateLimited:
                        raise
                    except NexonError as e:
                        print(f"{job} p{page}: {type(e).__name__}", flush=True)
                        continue
                    if body.get("character/basic") and body.get("character/item-equipment"):
                        body["_sweep"] = {"job": job, "page": page, "level": row.get("character_level")}
                        path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
                        print(f"{job} p{page}: 레벨 {row.get('character_level')} (호출 {budget.used})", flush=True)
                        break
    except RateLimited:
        print(f"넥슨 호출 한도에 걸려 멈춤 (호출 {budget.used})", flush=True)
    except OutOfBudget:
        print(f"정한 호출 수({limit})에서 멈춤", flush=True)


def _bad_numbers(obj, path="") -> list[str]:
    out = []
    if isinstance(obj, float) and not math.isfinite(obj):
        out.append(path)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out += _bad_numbers(v, f"{path}.{k}")
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj):
            out += _bad_numbers(v, f"{path}[{i}]")
    return out[:5]


def check_one(path_str: str) -> dict:
    from nexon.convert import snapshot
    from server import service
    path = pathlib.Path(path_str)
    body = json.loads(path.read_text(encoding="utf-8"))
    meta = body.pop("_sweep", {})
    row: dict = {"id": path.stem, **meta, "errors": [], "flags": [], "timing": {}}

    def run(label, fn):
        t0 = time.perf_counter()
        try:
            r = fn()
        except Exception as e:  # noqa: BLE001 — 점검: 어떤 오류든 적는다
            tb = traceback.extract_tb(e.__traceback__)[-1]
            row["errors"].append({"call": label, "type": type(e).__name__, "msg": str(e)[:300],
                                  "at": f"{pathlib.Path(tb.filename).name}:{tb.lineno}"})
            return None
        finally:
            row["timing"][label] = round(time.perf_counter() - t0, 1)
        bad = _bad_numbers(r)
        if bad:
            row["flags"].append(f"{label}: 숫자가 아닌 값 {bad}")
        return r

    snap = run("snapshot", lambda: snapshot(body))
    if snap is None:
        return row
    if "무기" not in snap.equipment_presets.get(snap.active_equipment_preset, {}):
        row["flags"].append("무기 없음(화면은 NO_WEAPON 안내)")
        return row
    from engine.market.consult import stars_for
    s = run("summary", lambda: service.summary(snap))
    if s:
        row["class"], row["level_now"] = s.get("character_class"), s.get("character_level")
    row["hexa_cores"] = len(snap.hexa_cores or ())
    # 화면과 같게: 방어율 300%에 피해가 0이거나 10%도 안 들어가면 100 → 50 → 10으로 낮춘다(web/src/pages/Character.jsx AUTO_DEFENSES·MIN_ARMOR)
    for defense in (300.0, 100.0, 50.0, 10.0):
        b = service.boss(defense)
        st = run("settings", lambda b=b: service.settings(snap, b))
        if st is None:
            return row
        if st["ranking"][0]["index"] > 0 and st["armor"] >= 0.1:
            break
    row["defense"] = defense
    setting = service.rank_settings(snap, b, service.CATALOG)[0][0]
    row["stars"] = list(stars_for(snap, setting))
    rec = run("recommend", lambda: service.recommend(snap, b, 5))
    if rec is not None:
        row["recommend_n"] = len(rec.get("items") or rec.get("recommendations") or [])
    run("roadmap", lambda: service.roadmap(snap, b))
    run("swaps", lambda: service.swaps(snap, b))
    run("armor_sets", lambda: service.armor_sets(snap, b))
    p = run("paths", lambda: service.paths(snap, b))
    if p is not None:
        row["paths_n"] = len(p.get("paths") or p.get("rows") or [])
    con = run("consult", lambda: service.consult(snap, b))
    if con is not None:
        row["consult"] = [(o["starforce"], o["potential"], round(o.get("delta_pct", 0.0), 2)) for o in con["builds"]
                          if o.get("potential") == "same"]
    row["best"] = {}
    prev = None
    for total in BUDGETS:
        r = run(f"best_{total / 1e8:.0f}", lambda t=total: service.consult_best(snap, b, t))
        if r is None:
            continue
        mix = r.get("mix")
        gain = round(mix["delta_pct"], 3) if mix else None
        row["best"][f"{total / 1e8:.0f}"] = {"star": r.get("best"), "gain": gain, "picks": len(mix["picks"]) if mix else 0,
                                             "hexa": r.get("hexa")}
        if gain is None:
            row["flags"].append(f"가진 메소 {total / 1e8:.0f}억: 추천 조합 없음")
        elif gain <= 0:
            row["flags"].append(f"가진 메소 {total / 1e8:.0f}억: 오르지 않음({gain}%)")
        elif prev is not None and gain < prev - 0.05:
            row["flags"].append(f"가진 메소 {total / 1e8:.0f}억: 메소가 늘었는데 덜 오름({prev}% → {gain}%)")
        if gain is not None and gain > 2000:
            row["flags"].append(f"가진 메소 {total / 1e8:.0f}억: 지나치게 큼({gain}%)")
        prev = gain if gain is not None else prev
    for budget in (30e8, 3000e8):
        r = run(f"plan_{budget / 1e8:.0f}", lambda t=budget: service.budget_roadmap(snap, b, None, t))
        if r is None:
            continue
        steps = r.get("steps") or []
        row[f"plan_{budget / 1e8:.0f}"] = {"steps": len(steps), "first": steps[0]["name"] if steps else None,
                                           "paths": sorted({x["path"] for x in steps})}
        if not steps:
            row["flags"].append(f"업그레이드 계획 {budget / 1e8:.0f}억: 단계 없음")
        if any((x.get("delta_pct") or 0) < -0.01 for x in steps):
            row["flags"].append(f"업그레이드 계획 {budget / 1e8:.0f}억: 실딜이 내려가는 단계")
    return row


def check(only: str | None, workers: int, page: str | None = None) -> None:
    files = sorted(str(p) for p in OUT.glob(f"*_p{page or '*'}.json") if not p.name.startswith("report") and (not only or p.stem in only.split(",")))
    rows = []
    with concurrent.futures.ProcessPoolExecutor(workers) as ex:
        for row in ex.map(check_one, files):
            rows.append(row)
            print(f"{row['id']}: 오류 {len(row['errors'])} · 표시 {len(row['flags'])} · {sum(row['timing'].values()):.0f}초", flush=True)
    (OUT / f"report{'_p' + page if page else ''}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("fetch", "check"))
    ap.add_argument("--pages", default="1,15,100")
    ap.add_argument("--jobs")
    ap.add_argument("--limit", type=int, default=3000)
    ap.add_argument("--only")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--page")
    a = ap.parse_args()
    if a.mode == "fetch":
        fetch([int(x) for x in a.pages.split(",")], a.jobs.split(",") if a.jobs else None, a.limit)
    else:
        check(a.only, a.workers, a.page)
