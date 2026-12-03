"""링크 스킬 이름 → 그 링크를 주는 직업 표(engine/data/link_jobs.json) 만들기(2026-12-03 화면 평가 27회차 남은 것: 링크를 올리려면
어느 직업 캐릭터를 키워야 하는지 화면에 없었다).

넥슨 Open API character/link-skill의 character_owned_link_skill(그 캐릭터가 주는 링크)과 character_class를 저장해 둔 캐릭터 묶음(.data/sweep)에서
짝짓는다 — 공식 응답만 쓴다. 여러 직업이 나눠 주는 링크는 '시그너스 블레스(궁수)'처럼 괄호가 붙어 오고, 장착 목록에는 괄호 없이 하나로 오므로
괄호 앞 이름으로 묶는다. 캐릭터 정보는 남기지 않는다.

    uv run python tools/derive_link_jobs.py
"""
import collections
import datetime as dt
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "engine" / "data" / "link_jobs.json"
_SUFFIX = re.compile(r"\s*\(.*\)$")


def base_name(name: str) -> str:
    return _SUFFIX.sub("", name or "").strip()


def collect(bundles) -> dict[str, list[str]]:
    seen: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for b in bundles:
        ls = b.get("character/link-skill") or {}
        cls = ls.get("character_class") or (b.get("character/basic") or {}).get("character_class")
        owned = ls.get("character_owned_link_skill")
        if cls and isinstance(owned, dict) and owned.get("skill_name"):
            seen[base_name(owned["skill_name"])][cls] += 1
    return {name: sorted(c) for name, c in sorted(seen.items())}


def main() -> None:
    bundles = []
    for f in sorted((ROOT / ".data" / "sweep").glob("*.json")):
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(b, dict):
            bundles.append(b)
    jobs = collect(bundles)
    OUT.write_text(json.dumps({
        "_source": "넥슨 Open API character/link-skill의 character_owned_link_skill · character_class "
                   f"(저장 캐릭터 {len(bundles)}명의 응답, {dt.date.today().isoformat()} 모음). 괄호 붙은 링크는 괄호 앞 이름으로 묶음",
        "jobs": jobs}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(jobs)}개")


if __name__ == "__main__":
    main()
