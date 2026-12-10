"""보스 솔플 컷(헥사환산) — engine/data/boss_cuts.json(2026-12-09 사용자: "보스컷 같은 건 환산주스탯 커뮤니티 참고해").

값은 환산주스탯(maplescouter) '효율·보스컷' 화면의 달성률 100% 지점이다. 그 화면에 직접입력으로 스펙을 바꿔 가며 달성률이
100%를 넘는 지점을 사이로 좁혀 읽었다(잰 방법·한계는 데이터 파일의 note와 docs/PERSONA_LOOP.md).
여기서는 사용자 글에서 보스를 찾고, 말한 헥사환산과 컷을 견주는 일만 한다.
"""
import functools
import json
import pathlib
import re

PATH = pathlib.Path(__file__).parent.parent / "engine" / "data" / "boss_cuts.json"
DIFFS = ("이지", "노멀", "하드", "카오스", "익스트림")
# 유저가 쓰는 줄임말 → '난이도 보스'('하진'·'노진'처럼 흔한 말과 겹치는 것은 넣지 않는다). 앞에 한글이 붙었거나 뒤가 조사가 아닌 한글이면 다른 낱말이다('이카루스'의 '이카').
ALIASES = {"익스우": "익스트림 스우", "하스우": "하드 스우", "노세": "노멀 세렌", "하세": "하드 세렌", "익세": "익스트림 세렌",
           "이칼": "이지 칼로스", "노칼": "노멀 칼로스", "카칼": "카오스 칼로스", "익칼": "익스트림 칼로스",
           "이카": "이지 카링", "노카": "노멀 카링", "하카": "하드 카링", "익카": "익스트림 카링",
           "하검": "하드 검은 마법사", "익검": "익스트림 검은 마법사", "검마": "검은 마법사", "검은마법사": "검은 마법사",
           "진힐라": "진 힐라", "하듄": "하드 듄켈", "카더": "카오스 더스크",
           "하윌": "하드 윌", "하루시": "하드 루시드", "노말": "노멀", "노대적": "노멀 대적자", "이대적": "이지 대적자"}
_ALIAS = re.compile(r"(?<![가-힣])(" + "|".join(sorted(map(re.escape, ALIASES), key=len, reverse=True)) + ")(?=$|[^가-힣]|[는은이가를을도만의로에랑과와])")
# 컷을 묻는 말: '가능해?'·'솔플 컷'·'잡으려면'·'깰 수 있어'
ASKS = re.compile(r"컷|솔플|솔격|가능|잡|깨|깰|격파|클리어|되나|될까|돼\?|갈\s*수")
WANTS = re.compile(r"하려면|잡으려면|깨려면|가려면|되려면|갈려면|하고\s*싶|잡고\s*싶|깨고\s*싶|목표")


@functools.cache
def data() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8"))


def label(cut: dict) -> str:
    return f"{cut['difficulty']} {cut['boss']}"


def expand(text: str) -> str:
    """줄임말을 풀어 쓴 글('익스우' → '익스트림 스우')."""
    return _ALIAS.sub(lambda m: ALIASES[m.group(1)], text)


def asked(text: str) -> list[dict]:
    """사용자 글이 컷을 묻는 보스들(데이터에 있는 것만). 난이도를 말하지 않았으면 그 보스의 모든 난이도."""
    text = expand(text)
    if not ASKS.search(text):
        return []
    found = []
    for boss in sorted({c["boss"] for c in data()["cuts"]}, key=len, reverse=True):
        for m in re.finditer(re.escape(boss).replace(r"\ ", r"\s*"), text):
            near = text[max(0, m.start() - 8):m.start()] + "|" + text[m.end():m.end() + 8]
            diffs = [d for d in DIFFS if d in near]
            if len(boss) == 1 and not diffs:        # '윌' 한 글자는 난이도가 붙어야 보스로 본다
                continue
            for c in data()["cuts"]:
                if c["boss"] == boss and (not diffs or c["difficulty"] in diffs) and c not in found:
                    found.append(c)
    return found


LEVEL = re.compile(r"(?:레벨|렙|lv\.?)\s*(2\d\d)|(2\d\d)\s*(?:레벨|렙)", re.I)


def level_of(text: str) -> int | None:
    """사용자가 말한 캐릭터 레벨('281레벨', '레벨 281') — 마지막 것."""
    found = None
    for m in LEVEL.finditer(text):
        found = int(m.group(1) or m.group(2))
    return found


def level_factor(cut: dict, level: int | None) -> float | None:
    """그 레벨에서 적용 환산 ÷ 내 헥사환산(1 = 손실 없음). 레벨을 모르거나 재지 못한 보스면 None."""
    full = cut.get("full_level")
    if level is None or full is None:
        return None
    gap, curve = max(full - level, 0), data()["level_curve"]
    for (g0, f0), (g1, f1) in zip(curve, curve[1:]):
        if gap <= g1:
            return f0 + (f1 - f0) * (gap - g0) / (g1 - g0)
    return curve[-1][1]


def compare(cut: dict, now: int | None, level: int | None = None) -> dict:
    """컷 한 줄. level이 있으면 그 레벨에 맞춘 컷으로, now(사용자가 말한 헥사환산)가 있으면 넘는지·얼마나 모자란지까지."""
    need, factor = cut["hexa"], level_factor(cut, level)
    out = {"boss": label(cut)}
    if factor is not None and factor < 1:
        need = int(round(cut["hexa"] / factor, -2))
        out["level_text"] = (f"{level}레벨은 이 보스에서 헥사환산의 {factor * 100:.1f}%만 적용된다 — "
                             f"{cut['full_level']}레벨 이상이면 컷은 {cut['hexa']:,}")
    elif level is None and cut.get("full_level"):
        out["level_text"] = f"{cut['full_level']}레벨 이상 기준 — 레벨이 그보다 낮으면 더 필요하다(예: {cut['full_level'] - 10}레벨이면 약 {int(round(cut['hexa'] / 0.876, -2)):,})"
    out.update(cut=need, cut_text=f"헥사환산 약 {need:,}")
    if cut.get("approx"):
        out["approx"] = "잰 범위 밖이라 어림값이다"
    if now is not None:
        gap = need - now
        out["verdict"] = f"모자람 — 헥사환산 {gap:,} 부족" if gap > 0 else f"넘음 — 헥사환산 {-gap:,} 여유"
        out["short"] = max(gap, 0)
    return out
