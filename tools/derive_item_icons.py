"""템·심볼 이름 → 넥슨 아이콘 주소 표(engine/data/item_icons.json) 만들기(2026-12-02 사용자: 글자만 말고 그림으로 직관적이게).

넥슨 Open API의 character/item-equipment(item_icon)·character/symbol-equipment(symbol_icon)를 저장해 둔 캐릭터 묶음(.data/sweep)에서 모은다.
같은 이름에 아이콘이 여러 개면(외형 변경) 가장 많이 나온 것 = 기본 모양을 쓴다. 템 이름과 아이콘 주소만 남기고 캐릭터 정보는 남기지 않는다.

    uv run python tools/derive_item_icons.py
"""
import collections
import datetime as dt
import json
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "engine" / "data" / "item_icons.json"


def collect(bundles) -> dict[str, str]:
    seen: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for b in bundles:
        eq = b.get("character/item-equipment") or {}
        for v in eq.values():
            for it in v if isinstance(v, list) else []:
                if isinstance(it, dict) and it.get("item_name") and str(it.get("item_icon", "")).startswith("https://open.api.nexon.com/"):
                    seen[it["item_name"]][it["item_icon"]] += 1
        # 6차 스킬 아이콘(2026-12-02): HEXA 코어 줄의 그림 — 코어 이름이 스킬 이름이거나 'A/B' 꼴이면 앞쪽 스킬 이름과 같다.
        # 5차 강화 코어 스킬은 이 응답에 없어 그림이 없다
        for s in (b.get("character/skill_6") or {}).get("character_skill") or []:
            if s.get("skill_name") and str(s.get("skill_icon", "")).startswith("https://open.api.nexon.com/"):
                seen[s["skill_name"]][s["skill_icon"]] += 1
        for s in (b.get("character/symbol-equipment") or {}).get("symbol") or []:
            if s.get("symbol_name") and str(s.get("symbol_icon", "")).startswith("https://open.api.nexon.com/"):
                seen[s["symbol_name"]][s["symbol_icon"]] += 1
    return {name: c.most_common(1)[0][0] for name, c in sorted(seen.items())}


def main() -> None:
    bundles = []
    for f in sorted((ROOT / ".data" / "sweep").glob("*.json")):
        try:
            b = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(b, dict):
            bundles.append(b)
    icons = collect(bundles)
    OUT.write_text(json.dumps({
        "_source": "넥슨 Open API character/item-equipment item_icon · character/symbol-equipment symbol_icon · character/skill(6차) skill_icon "
                   f"(저장 캐릭터 {len(bundles)}명의 응답, {dt.date.today().isoformat()} 모음). 같은 이름에 여러 아이콘이면 가장 많이 나온 것(기본 모양)",
        "icons": icons}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(icons)}개")


if __name__ == "__main__":
    main()
