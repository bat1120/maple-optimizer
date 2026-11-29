"""직업 기준값(스킬 딜 지분) 하루 수집(2026-11-29 사용자: "이것도 자동으로 진행하게 만들어").

    uv run python tools/collect_daily.py                 # 오늘 몫을 받아 main에 올리고 텔레그램으로 알린다
    uv run python tools/collect_daily.py --dry-run       # 무엇을 받을지만 보여 준다(넥슨을 부르지 않는다)
    uv run python tools/collect_daily.py --no-push       # 받되 올리지 않는다

Windows 작업 스케줄러(작업 이름 maple-collect-skill-shares)가 하루 한 번 부른다.

- 넥슨 키는 운영과 같은 개발 단계 키(하루 1,000회)다 — 한 번에 --max-calls(기본 450회)까지만 쓰고 멈춘다
- 순서: 아직 없는 직업 → 랭커 코어 레벨 없이 받아 둔 직업. 같은 직업은 7일 안에 다시 시도하지 않는다(.data/collect_state.json)
- 받은 값은 올리기 전에 검사한다(표본 1명 이상, 지분 합 80~120%). 이상하면 그 직업은 버린다
- 올리기: 작업 중인 브랜치를 건드리지 않게 따로 둔 작업 폴더(.data/auto-main, origin/main 그대로)에서
  engine/data/skill_share.json만 바꿔 커밋하고 main에 올린다 → 평소처럼 테스트를 거쳐 운영에 배포된다
- 올리기 전에 그 작업 폴더에서 전체 테스트를 돌린다(2026-11-29: 레테 기준값이 바뀌어 테스트 하나가 걸리고 배포가 실패했다).
  실패하면 올리지 않고 무엇이 걸렸는지 알린다 — 받은 값은 .data/collect_pending.json에 남긴다
- 다 받았으면 아무것도 부르지 않고 끝난다
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine.stats.jobs import _TABLE  # noqa: E402
from nexon.client import NexonClient, RateLimited, load_api_key  # noqa: E402
from tools.collect_skill_shares import Budget, OutOfBudget, collect, merge_job  # noqa: E402

WORK = ROOT / ".data" / "auto-main"
STATE = ROOT / ".data" / "collect_state.json"
PENDING = ROOT / ".data" / "collect_pending.json"
DATA = pathlib.Path("engine") / "data" / "skill_share.json"
RETRY_DAYS = 7


def plan(jobs: dict, state: dict, today: dt.date, names=None) -> list[str]:
    """오늘 받을 순서: 없는 직업 먼저, 그다음 코어 레벨 없이 받아 둔 직업. 최근 RETRY_DAYS일 안에 시도한 직업은 뺀다."""
    def due(job: str) -> bool:
        last = state.get(job)
        return not last or (today - dt.date.fromisoformat(last)).days >= RETRY_DAYS
    names = list(names or _TABLE)
    new = [j for j in names if j not in jobs and due(j)]
    old = [j for j in names if j in jobs and not jobs[j].get("core_levels") and due(j)]
    return new + old


def valid(r: dict) -> bool:
    total = sum(r["shares"].values())
    return r["samples"] >= 1 and 80.0 <= total <= 120.0


def _git(*args: str, cwd: pathlib.Path = ROOT) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def prepare_work() -> pathlib.Path:
    """origin/main 그대로인 작업 폴더를 준비한다 — 이 폴더에는 이 도구의 변경만 들어간다."""
    _git("fetch", "origin", "main")
    if not (WORK / ".git").exists():
        WORK.parent.mkdir(parents=True, exist_ok=True)
        _git("worktree", "add", "--detach", str(WORK), "origin/main")
    else:
        _git("checkout", "--detach", "-f", "origin/main", cwd=WORK)
    return WORK / DATA


def run_tests(work: pathlib.Path) -> list[str]:
    """작업 폴더에서 배포와 같은 테스트를 돌린다 — 걸린 테스트 이름들(없으면 통과). 돌리지 못했으면 그 사실을 한 줄로."""
    try:
        r = subprocess.run([sys.executable, "-m", "pytest", "-q", "--ignore=tests/goals", "-p", "no:cacheprovider"], cwd=work,
                           capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=1500)
    except Exception as e:  # noqa: BLE001 — 못 돌렸으면 올리지 않는다
        return [f"테스트를 돌리지 못함: {type(e).__name__}"]
    if r.returncode == 0:
        return []
    failed = [ln.split(" - ")[0].removeprefix("FAILED ").strip() for ln in r.stdout.splitlines() if ln.startswith("FAILED ")]
    return failed or [f"pytest 종료 코드 {r.returncode}"]


def say(text: str) -> None:
    try:
        subprocess.run([sys.executable, str(ROOT / "tools" / "notify_telegram.py"), "--say", text], cwd=ROOT, check=False,
                       capture_output=True, timeout=60)
    except Exception:  # noqa: BLE001 — 알림 실패가 수집을 망치면 안 된다
        pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-calls", type=int, default=450)
    ap.add_argument("--top", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-push", action="store_true")
    ap.add_argument("--skip-tests", action="store_true", help="올리기 전 테스트를 건너뛴다(배포 쪽 테스트는 그대로 돈다)")
    a = ap.parse_args()
    today = dt.date.today()
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    if a.dry_run:
        jobs = json.loads((ROOT / DATA).read_text(encoding="utf-8"))["jobs"]
        todo = plan(jobs, state, today)
        print(f"받을 직업 {len(todo)}개: {' '.join(todo) or '없음'}")
        return 0
    out = prepare_work()
    data = json.loads(out.read_text(encoding="utf-8"))
    todo = plan(data["jobs"], state, today)
    if not todo:
        print(f"{today} 받을 직업이 없어요(모두 받았거나 최근에 시도했어요)")
        return 0
    client = NexonClient(load_api_key(ROOT))
    budget = Budget(client, a.max_calls)
    day = (today - dt.timedelta(days=1)).isoformat()
    done, empty, stopped = [], [], ""
    for job in todo:
        try:
            r = collect(client, job, a.top, day)
        except RateLimited:
            stopped = f"{job}에서 넥슨 호출 한도에 걸려 멈춤"
            break
        except OutOfBudget:
            stopped = f"{job}에서 오늘 상한({a.max_calls}회)을 다 써서 멈춤"
            break
        state[job] = today.isoformat()
        if r is None or not valid(r):
            empty.append(job)
            continue
        if merge_job(data, job, r):
            done.append(f"{job} {r['samples']}명")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    pushed = ""
    if done:
        out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        failed = [] if a.skip_tests else run_tests(WORK)
        if failed:
            PENDING.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            _git("checkout", "--", str(DATA).replace("\\", "/"), cwd=WORK)
            pushed = f"테스트 {len(failed)}개가 걸려 올리지 않음: {', '.join(failed[:5])} (받은 값은 .data/collect_pending.json)"
        else:
            _git("add", str(DATA).replace("\\", "/"), cwd=WORK)
            _git("commit", "-m", f"feat(data): daily skill-share collection {today.isoformat()} ({len(done)} jobs)", cwd=WORK)
            if a.no_push:
                pushed = "올리지 않음(--no-push)"
            else:
                _git("push", "origin", "HEAD:main", cwd=WORK)
                pushed = "main에 올림(테스트 뒤 운영 배포)"
    left = len(plan(data["jobs"], state, today))
    lines = [f"직업 기준값 자동 수집 {today.isoformat()}", f"받음 {len(done)}개: {', '.join(done) or '없음'}"]
    if empty:
        lines.append(f"기록 없음 {len(empty)}개: {', '.join(empty)}")
    if stopped:
        lines.append(stopped)
    lines.append(f"넥슨 호출 {budget.used}회 · 직업 기준값 {len(data['jobs'])}개 직업 · 남은 직업 {left}개" + (f" · {pushed}" if pushed else ""))
    text = "\n".join(lines)
    print(text)
    say(text)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as e:      # git 실패: 무엇이 안 됐는지 남기고 알린다(키·토큰은 git 출력에 없다)
        msg = f"직업 기준값 자동 수집 실패: git {' '.join(e.cmd[1:3])} — {(e.stderr or '').strip()[:300]}"
        print(msg)
        say(msg)
        raise SystemExit(1) from e
