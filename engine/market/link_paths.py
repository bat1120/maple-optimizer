"""링크 스킬 다음 레벨(2026-12-01 사용자: 유니온·링크 추천도 넣어 봐).

- 넥슨 API character/link-skill이 끼고 있는 링크마다 지금 효과(skill_effect)와 다음 레벨 효과(skill_effect_next)를 준다 — 공식 값 그대로 쓴다.
- 실딜: 지금·다음 효과를 스탯으로 읽어(engine.options.link_block — 스탯창 상시 효과만, 조건부 문장은 뺌) 늘어난 몫만 extra pct로 넣어
  보스 지수를 다시 잰다. 방무는 곱연산이라 남는 방어율의 비율로 바꿔 넣는다.
- 빠지는 것: 조건부 효과(무아의 전투 상태 데미지, 임피리컬 널리지 중첩, 시프 커닝 등)는 지금 계산과 같이 넣지 않는다.
  키울 직업(jobs)은 넥슨 응답에서 모은 표로 알려 준다(2026-12-03). 그 캐릭터를 몇 레벨까지 키워야 하는지와
  아직 끼지 않은 링크로 바꾸기는 다루지 않는다(공식 출처를 확인하지 않았다).
"""
import json
import pathlib

from engine.stats.model import StatBlock
from engine.options import link_block

# 링크 → 그 링크를 주는 직업(넥슨 응답 character_owned_link_skill로 만든 표, tools/derive_link_jobs.py). 표에 없으면 빈 목록
LINK_JOBS = json.loads((pathlib.Path(__file__).parents[1] / "data" / "link_jobs.json").read_text(encoding="utf-8"))["jobs"]


def _remain(ied: list[float]) -> float:
    r = 1.0
    for x in ied:
        r *= 1 - x / 100
    return r


def diff(now: StatBlock, nxt: StatBlock) -> StatBlock:
    """nxt − now. 방무는 (1 − 남는 방어율 비율)로 하나의 추가 방무로."""
    d = StatBlock()
    for src, dst in ((nxt.flat, d.flat), (nxt.pct, d.pct)):
        for k, v in src.items():
            dst[k] = v
    for k, v in now.flat.items():
        d.flat[k] = d.flat.get(k, 0.0) - v
    for k, v in now.pct.items():
        d.pct[k] = d.pct.get(k, 0.0) - v
    for a in ("dmg", "boss", "cd", "cr", "fd"):
        setattr(d, a, getattr(nxt, a) - getattr(now, a))
    r_now, r_next = _remain(now.ied), _remain(nxt.ied)
    if r_next < r_now:
        d.ied = [(1 - r_next / r_now) * 100]
    d.flat = {k: v for k, v in d.flat.items() if v}
    d.pct = {k: v for k, v in d.pct.items() if v}
    return d


def link_paths(pl, min_gain: float = 0.005) -> list[dict]:
    """pl = engine.market.recommend._Planner. 지금 평가 세팅의 링크 프리셋에서 다음 레벨 효과가 있는 링크만, 실딜 큰 순."""
    snap = pl.snap
    preset = pl.ev.setting.link if pl.ev.setting.link is not None else snap.active_link_preset
    rows = []
    for s in snap.link_skills.get(preset) or snap.link_skills.get(0) or []:
        if not s["next"]:
            continue
        d = diff(link_block([{"skill_effect": s["effect"]}], snap.level), link_block([{"skill_effect": s["next"]}], snap.level))
        gain = (pl.ev.index(pl.items, {"pct": d}) / pl.base - 1) * 100
        if gain < min_gain:
            continue
        rows.append({"name": s["name"], "level": s["level"], "to_level": s["level"] + 1, "max": s["max"],
                     "jobs": LINK_JOBS.get(s["name"], []),
                     "now": s["effect"], "after": s["next"], "delta_pct": gain})
    rows.sort(key=lambda r: -r["delta_pct"])
    return rows
