"""경매장 판매 완료 수집본(경매장 시세 탭 화면에서 읽은 JSON) → engine/data/auction_sold.json(관측 시세 행).

    uv run python tools/import_auction_sold.py <수집본.json> [...]

- 수집본 한 줄: nm(카드의 아이템 이름) · p(판매가) · d(판매일) · s(스타포스) · pg/pl(잠재 등급·줄) · ag/al(에디) ·
  f(툴팁의 추옵 수치, 스탯 이름 → 값) · sc(주문서 수치) · cut(가위) · up(주문서 강화 횟수).
- 툴팁 '합계'는 수집하지 않아서 engine/market/swaps.synth_json으로 다시 만든다: 기본(실측 표) + 스타포스(성별 표) + 추옵 + 주문서.
  실측 표(engine/data/item_bases.json)에 없는 이름(무기 등)·툴팁을 못 읽은 줄은 뺀다. 장갑은 기본 옵션이 공격력·마력 중 하나뿐인 직업 장갑만 1성 이상을 넣는다.
- 이름은 카드의 이름만 쓴다 — 툴팁 첫 줄에는 제작자(다른 사람) 이름이 붙을 수 있어 저장하지 않는다.
- seen_at = 판매일(KST) 0시 — 서버는 최근 30일만 지금 시세로 쓰므로 오래된 판매는 저절로 빠진다(server/auction_sold.py).
- 보조무기(2026-12-08, 종류별 레전드리 수집 — src가 'sec'로 시작하거나 cat이 '보조무기'): 칸은 '보조무기', equip_type은 종류
  (실측 표에 있으면 표의 부위 = 넥슨 API item_equipment_part, 없으면 경매장 종류 이름). 실측 표에 없는 이름은 경매장 툴팁으로 잰
  기본 옵션 표(engine/data/secondary_bases.json, 2026-12-11)를 쓰고 base_known을 붙인다. 그 표에도 없으면(성장형·블레이드 등) 합계를 비워 둔다 —
  경로 비교(합계나 base_known이 있어야 함)에는 안 쓰이고 시세(잠재 줄·가격)에만 쓰인다. 종류가 같아야 쓰인다(engine/market/secondary.py).
"""
import datetime as dt
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.market.swaps import BASES, synth_json  # noqa: E402
from server.observations import RECENT_SECONDS  # noqa: E402

OUT = ROOT / "engine" / "data" / "auction_sold.json"
SOURCE = "경매장 판매 완료"
KST = dt.timezone(dt.timedelta(hours=9))
TIP_TO_API = {"STR": "str", "DEX": "dex", "INT": "int", "LUK": "luk", "최대 HP": "max_hp", "공격력": "attack_power",
              "마력": "magic_power", "보스 몬스터 데미지": "boss_damage", "데미지": "damage", "올스탯": "all_stat",
              "몬스터 방어율 무시": "ignore_monster_armor"}
API_TO_TOTAL = {"str": "STR", "dex": "DEX", "int": "INT", "luk": "LUK", "max_hp": "HP", "attack_power": "ATK",
                "magic_power": "MATK", "all_stat": "ALL%", "boss_damage": "BOSS", "damage": "DMG", "ignore_monster_armor": "IED"}
GRADES = ("레어", "에픽", "유니크", "레전드리")
SECONDARY = "보조무기"
SEC_KEY = "mo_sec_"  # 수집기(tools/auction_sold_collector.js)가 종류 선택 검색으로 모은 줄의 q 접두 — 뒤가 종류 이름
# 경매장 보조무기 종류 이름 → 넥슨 API item_equipment_part(저장소의 실측 캐릭터 응답에서 확인한 것만 — 아크 '패스 오브 어비스',
# 카이저 '용의 정수'). 띄어쓰기 차이(매직 윙·웨폰벨트)는 secondary._norm이 맞춘다
AUCTION_TYPE_TO_PART = {"패스": "패스 오브 어비스", "노바의 정수": "용의 정수"}
# 실측 표(item_bases)에 없는 보조무기의 기본 옵션(2026-12-11, 경매장 툴팁 실측 — engine/data/secondary_bases.json).
# 강화가 안 되는 템이라 합계 = 기본 옵션. 여기 있는 이름은 base_known을 붙인다(기본 옵션이 아예 없는 템도 있어 합계가 빈 사전일 수 있다)
_SEC = json.loads((ROOT / "engine" / "data" / "secondary_bases.json").read_text(encoding="utf-8"))
SEC_BASES: dict[str, dict] = _SEC["items"]
BLADES: dict[str, dict] = _SEC["blades"]   # 스타포스·주문서가 붙는 보조무기(듀얼블레이더) — 매물마다 합계를 계산한다


def blade_total(name: str, star: int, scroll: dict) -> dict | None:
    """블레이드 매물의 합계 = 기본 + 주문서(scroll: 툴팁 이름 → 값) + 스타포스(무기 방식). 표에 없는 성이면 None.
    근거와 대조는 engine/data/secondary_bases.json의 _blades."""
    from engine.enhance.starforce_stats import STATS, cumulative
    from engine.stats.model import StatBlock
    from engine.stats.snapshot import Item
    b = BLADES[name]
    sc = {API_TO_TOTAL[TIP_TO_API[k]]: v for k, v in (scroll or {}).items() if k in TIP_TO_API and TIP_TO_API[k] in API_TO_TOTAL and v}
    total = dict(b["base"])
    for k, v in sc.items():
        total[k] = total.get(k, 0) + v
    if star > 0:
        prov = Item(slot="무기", part="블레이드", name=name, starforce=star, stats=StatBlock(), level=b["level"],
                    scroll_attack={"ATK": total.get("ATK", 0)})
        sf, upto15 = cumulative(prov, star), cumulative(prov, min(star, 15))
        if sf is None or upto15 is None:
            return None
        for k in STATS:
            if k in b["sf_stats"]:
                total[k] = total.get(k, 0) + sf["STAT"]
            elif sc.get(k) and star > 15:   # 직업 스탯이 아닌 칸은 주문서에 그 스탯이 있을 때 16성부터만 오른다
                total[k] = total.get(k, 0) + sf["STAT"] - upto15["STAT"]
        total["ATK"] = total.get("ATK", 0) + sf["ATK"]
    return {k: v for k, v in total.items() if v}


def _api(block: dict | None) -> dict:
    return {TIP_TO_API[k]: v for k, v in (block or {}).items() if k in TIP_TO_API and v}


def _by_type(r: dict) -> bool:
    """보조무기 종류별 검색으로 모은 줄 — q가 검색어가 아니라 종류 이름이다."""
    return str(r.get("src") or "").startswith("sec") or str(r.get("q") or "").startswith(SEC_KEY)


def _glove_attack(b: dict) -> str | None:
    """장갑 5·7·9…성 추가 공격력이 붙는 쪽 — 실측 표의 기본 옵션에 공격력·마력 중 하나만 있는 직업 장갑만 안다
    (아케인셰이드 메이지글러브 = 마력 9, 나이트글러브 = 공격력 9). 둘 다 있거나 없으면 모른다(None → 1성 이상은 뺀다)."""
    a, m = b["base"].get("attack_power"), b["base"].get("magic_power")
    return "ATK" if a and not m else "MATK" if m and not a else None


def _is_secondary(r: dict) -> bool:
    return _by_type(r) or r.get("cat") == SECONDARY


def convert(r: dict) -> dict | None:
    """수집본 한 줄 → 관측 행. 쓸 수 없으면 None."""
    name = r.get("nm")
    b = BASES.get(name or "")
    sec = _is_secondary(r)
    if (b is None and not _by_type(r)) or not r.get("p") or not r.get("d") or "f" not in r:
        return None
    pl, al = list(r.get("pl") or []), list(r.get("al") or [])
    if not (pl or al):
        return None  # 관측 기록과 같은 규칙: 잠재·에디 줄이 하나는 있어야 한다
    star = int(r.get("s") or 0)
    if b is not None:
        j = synth_json(name, b["part"], star, _api(r.get("f")), _api(r.get("sc")),
                       glove_attack=_glove_attack(b) if b["part"] == "장갑" else None)
        if j is None:
            return None
        total = {API_TO_TOTAL[k]: v for k, v in j["item_total_option"].items() if k in API_TO_TOTAL and v}
        part, level, flame = b["part"], b["level"], _api(r.get("f"))
    else:  # 실측 표에 없는 보조무기 — 합계를 지어내지 않는다(시세에만 쓰인다)
        q = (r.get("q") or "").removeprefix(SEC_KEY)
        part, level, total, flame = AUCTION_TYPE_TO_PART.get(q, q) or None, r.get("lv"), {}, {}
        if not part:
            return None
        if name in SEC_BASES:
            level, total = SEC_BASES[name]["level"], dict(SEC_BASES[name]["total"])
        elif name in BLADES and "sc" in r:
            total = blade_total(name, star, r.get("sc") if isinstance(r.get("sc"), dict) else {}) or {}
            level = BLADES[name]["level"]
    day = dt.date.fromisoformat(r["d"])
    seen_at = dt.datetime.combine(day, dt.time(0, 0), KST).timestamp()  # 그날 0시 — 오늘 판매도 바로 쓰인다
    return {"category": SECONDARY if sec else part, "name": name, "part": part, "starforce": star, "level": level,
            "potential_grade": r.get("pg") if r.get("pg") in GRADES else None,
            "additional_grade": r.get("ag") if r.get("ag") in GRADES else None,
            "total": total, "potential_lines": pl, "additional": al, "price": int(r["p"]), "sold": True,
            "other_world": False, "source": SOURCE, "equip_type": part if sec else None, "job_groups": None, "seen_at": seen_at,
            # 툴팁의 '착용 직업' 줄 그대로(예: '히어로 직업군') — 2026-12-10부터 읽는다. 없으면 None
            "wear_job": r.get("jb") if sec else None,
            "flame": flame} | ({"base_known": True} if sec and b is None and name in SEC_BASES else {})


def _read(path: pathlib.Path) -> list[dict]:
    """수집본: JSON 배열 또는 받는 쪽(tools/auction_sold_receiver.py)이 쓴 jsonl."""
    text = path.read_text(encoding="utf-8")
    if text.lstrip().startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def main(paths: list[str]) -> None:
    raw = [r for p in paths for r in _read(pathlib.Path(p))]
    # 주 1회 수집(2026-12-10, docs/AUCTION_SOLD.md): 지금 파일의 줄에 새 줄을 더한다 — 이름 검색은 최근 500건만 읽혀서
    # 매번 처음부터 다시 만들면 지난주 판매분이 사라진다. 합친 뒤 최근 30일만 남긴다
    old = json.loads(OUT.read_text(encoding="utf-8"))["rows"] if OUT.exists() else []
    byk: dict[str, dict] = {}
    for row in old + [convert(r) for r in raw]:
        if row is None:
            continue
        key = json.dumps([row[k] for k in ("name", "starforce", "potential_lines", "additional", "price", "seen_at", "flame")],
                         ensure_ascii=False, sort_keys=True)
        byk[key] = row  # 같은 판매 기록은 한 번만 — 새로 읽은 줄이 남는다(착용 직업처럼 나중에 더 읽게 된 칸이 있다)
    rows = list(byk.values())
    # 착용 직업을 못 읽은 보조무기 줄(12-08 수집분, 툴팁이 안 뜬 줄)은 같은 이름의 다른 줄에서 읽은 값으로 채운다 — 같은 템이면 착용 직업이 같다
    wear = {x["name"]: x["wear_job"] for x in rows if x.get("wear_job")}
    for x in rows:
        if x["category"] == SECONDARY and not x.get("wear_job"):
            x["wear_job"] = wear.get(x["name"])
    # 기본 옵션을 나중에 실측한 보조무기(2026-12-11): 전에 합계 없이 넣어 둔 줄도 표의 값으로 채운다
    for x in rows:
        if x["category"] == SECONDARY and x["name"] in SEC_BASES and x["name"] not in BASES and not x.get("base_known"):
            x["total"], x["level"], x["base_known"] = dict(SEC_BASES[x["name"]]["total"]), SEC_BASES[x["name"]]["level"], True
    if rows:  # 서버는 최근 30일만 쓴다 — 가장 최근 판매일에서 30일이 지난 줄은 파일에 넣지 않는다(파일 크기)
        newest = max(x["seen_at"] for x in rows)
        rows = [x for x in rows if x["seen_at"] > newest - RECENT_SECONDS]
    rows.sort(key=lambda x: (x["seen_at"], x["name"], x["price"]))
    days = sorted({dt.datetime.fromtimestamp(x["seen_at"], KST).date().isoformat() for x in rows})
    OUT.write_text(json.dumps({"source": SOURCE, "collected": days[-1] if days else None, "from": days[0] if days else None,
                               "rows": rows}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"기존 {len(old)}줄 + 새 {len(raw)}줄 → {len(rows)}줄 ({days[0] if days else '-'} ~ {days[-1] if days else '-'}) → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main(sys.argv[1:])
