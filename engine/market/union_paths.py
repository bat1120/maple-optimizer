"""다음에 키울 유니온 공격대원(2026-12-01 사용자: 유니온·링크 추천도 넣어 봐).

- 넥슨 API의 user/union-raider는 배치된 캐릭터 목록(union_block)이 비어 와서, 배치된 공격대원은
  union_raider_stat 문구(공격대원 하나당 한 줄)를 engine/data/union_raiders.json 표(나무위키)와 맞춰 효과 종류·등급만 안다.
  어느 직업인지는 효과가 하나뿐인 직업(은월·블래스터 등)만 알 수 있고, 주스탯 직업은 'STR 직업 하나'로만 말한다.
- 후보: (1) 배치된 공격대원을 다음 등급 레벨까지 키우기 (2) 아직 없는 효과의 직업을 새로 키워 배치하기(S 140·SS 200).
  새로 배치하려면 공격대 칸이 남아 있어야 한다 — 칸 수(유니온 등급)는 API로 확인할 수 없어 화면에 적는다.
- 실딜: 늘어나는 효과만 extra nopct로 넣어 보스 지수를 다시 잰다(심볼·HEXA 스탯 경로와 같은 방식). 방무는 곱연산이라
  지금 값에서 새 값으로 바뀌는 몫을 추가 방무 하나로 바꿔 넣는다.
- 실딜에 넣지 않는 효과: 와일드헌터(20% 확률 데미지)·메르세데스(쿨감)·메카닉·제로·팬텀 등 — 표의 _note.
"""
import json
import pathlib
import re

from engine.options import parse_option, union_texts
from engine.stats.model import StatBlock, StatLine

DATA = json.loads((pathlib.Path(__file__).parents[1] / "data" / "union_raiders.json").read_text(encoding="utf-8"))
RANKS = DATA["ranks"]
EFFECTS = {e["id"]: e for e in DATA["effects"]}
NEW_RANKS = (2, 3)  # 새로 키울 때 보여 줄 등급: S(140)·SS(200)


def _pattern(e: dict) -> re.Pattern:
    return re.compile("^" + re.escape(e["template"]).replace(r"\{v\}", r"(\d+)").replace(r"\{hp\}", r"(\d+)") + "$")


_PATTERNS = [(e, _pattern(e)) for e in DATA["effects"]]


def text_of(e: dict, rank: int) -> str:
    return e["template"].format(v=e["values"][rank], hp=(e.get("hp") or [0] * 5)[rank])


def placed(texts: list[str]) -> list[dict]:
    """union_raider_stat 문구 → [{'id', 'rank'}] (실딜 표에 있는 효과만, 표 값과 정확히 맞을 때만)."""
    out = []
    for t in texts:
        for e, pat in _PATTERNS:
            m = pat.match(t.strip())
            if m and int(m[1]) in e["values"]:
                out.append({"id": e["id"], "rank": e["values"].index(int(m[1]))})
                break
    return out


def delta_block(e: dict, old: int | None, new: int) -> StatBlock:
    """효과 e를 등급 old(None = 없음) → new로 바꿀 때 더해지는 스탯."""
    b = StatBlock()
    if e["id"] == "IED":
        before = 0.0 if old is None else e["values"][old]
        after = e["values"][new]
        b.add(StatLine("IED", (1 - (1 - after / 100) / (1 - before / 100)) * 100, True))
        return b
    v = e["values"][new] - (0 if old is None else e["values"][old])
    hp = e.get("hp") and e["hp"][new] - (0 if old is None else e["hp"][old])
    for t in union_texts(e["template"].format(v=v, hp=hp or 0)):
        for line in parse_option(t, 0) or []:
            b.add(line)
    return b


def candidates(texts: list[str]) -> list[dict]:
    have = placed(texts)
    out = []
    seen = set()
    for p in have:
        e, r = EFFECTS[p["id"]], p["rank"]
        if r + 1 >= len(RANKS) or (p["id"], r) in seen:
            continue
        seen.add((p["id"], r))
        out.append({"kind": "raise", "id": p["id"], "from_rank": RANKS[r]["rank"], "to_rank": RANKS[r + 1]["rank"],
                    "level": RANKS[r + 1]["level"], "count": sum(1 for q in have if q == p),
                    "now": text_of(e, r), "after": text_of(e, r + 1), "block": delta_block(e, r, r + 1)})
    for e in DATA["effects"]:
        n = sum(1 for q in have if q["id"] == e["id"])
        if n >= (len(e["jobs"]) if e.get("many") else e.get("slots", 1)):
            continue
        for r in NEW_RANKS:
            out.append({"kind": "new", "id": e["id"], "from_rank": None, "to_rank": RANKS[r]["rank"],
                        "level": RANKS[r]["level"], "count": 1, "now": None, "after": text_of(e, r),
                        "block": delta_block(e, None, r)})
    return out


def union_paths(pl, min_gain: float = 0.005) -> list[dict]:
    """pl = engine.market.paths._Planner. 실딜(%)이 큰 순서."""
    rows = []
    # 공격대원 문구가 하나도 없으면 넥슨 API가 정보를 안 준 것(date도 비어 온다 — 저장 캐릭터 143명 중 44명, 207~277레벨) — 없는 공격대원을 다 새로 키우라고 하지 않는다
    if not pl.snap.union_raiders:
        return rows
    gain = lambda b: (pl.ev.index(pl.items, {"nopct": b}) / pl.base - 1) * 100  # noqa: E731
    for c in candidates(pl.snap.union_raiders):
        block = c.pop("block")
        d = gain(block)
        if d < min_gain:
            continue
        e = EFFECTS[c["id"]]
        # 같은 등급의 같은 효과가 여럿이면(주스탯 직업 SS 7명 등) 모두 올렸을 때도 같이 준다
        total = block
        for _ in range(c["count"] - 1):
            total = total + block
        rows.append({**c, "label": e["label"], "jobs": e["jobs"], "delta_pct": d,
                     "delta_all_pct": gain(total) if c["count"] > 1 else d})
    rows.sort(key=lambda r: -r["delta_pct"])
    return rows
