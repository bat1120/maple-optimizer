"""스킬별 방어율 무시(2026-11-29): HEXA 스탯의 방무를 '모든 딜에 똑같이' 재면 부풀려진다 — 자체 방무가 있는 스킬은 덜 오른다.

보스 지수의 방어 항은 1 − 방어율 × (1 − 방무) 하나다(engine/stats/metrics.boss_index). 스킬 k의 실제 항은
1 − 방어율 × (1 − 캐릭터 방무) × Π(1 − 스킬 방무)이므로, 방무가 바뀔 때의 배율을 스킬 딜 지분으로 가중 평균해
'똑같이 잰 배율'과의 비(armor_ratio)를 지수에 곱한다.

스킬 방무의 출처:
- 6차 스킬: 넥슨 API 효과 문장의 '방어율 N% 추가 무시' + 지금 레벨까지의 10·20·30레벨 보너스(합적용 — hexa_core_paths.bonus_factor와 같은 규칙)
- 5차 스킬(2026-12-05): 넥슨 API(character/skill grade 5) 효과 문장의 '방어율 N% 추가 무시'. API가 없을 때만
  engine/data/skill_ied.json(확인한 직업만)을 쓴다 — 둘 다 넣으면 같은 방무를 두 번 센다
- V 강화 코어(2026-12-05): 5차 스킬 목록의 'X 강화'. 설명의 'N레벨 : 몬스터 방어율 무시 M% 증가'(실측: '40레벨 : 몬스터 방어율 무시
  20% 증가')를 지금 레벨까지 X에 곱연산. 대상은 효과 문장 'X/Y의 최종 데미지'의 이름들이고, 이름이 정확히 같은 스킬에만 붙인다
  (6차 마스터리 'X VI'는 다른 스킬이다). 스탯창 방무에는 들어 있지 않다(나무위키 '메이플스토리/스탯': 코어 강화 방무는 스탯창에 안 보임)
- 하이퍼 패시브 'X-이그노어 가드'(방어율 무시 N% 증가): 이름이 X로 시작하는 스킬에 곱연산
딜 지분: 본인 연무장 기록, 없으면 직업 기준값을 내 코어 레벨에 맞춘 것(shares_at). 지분이 없으면 보정하지 않는다(전과 같다).
방무끼리 곱연산으로 합쳐진다고 본 것은 일반 방무 규칙을 따른 것이다(HEXA 스탯 방무도 같다고 본다 — 미확인).
"""
import json
import pathlib
import re

from engine.market.hexa_core_paths import _BONUS, _BONUS_ITEM, _SKILL_IED, job_shares, shares_at

_JOBS = json.loads((pathlib.Path(__file__).resolve().parents[1] / "data" / "skill_ied.json").read_text(encoding="utf-8"))["jobs"]
_HYPER = re.compile(r"방어율 무시 (\d+(?:\.\d+)?)% 증가")
_ENHANCED = re.compile(r"(.+?)의 최종 데미지")                # 강화 코어 효과: '로켓 시스템의 최종 데미지 120% 증가'
_HYPER_DMG = re.compile(r"데미지 (\d+(?:\.\d+)?)% 증가")      # 'X-리인포스: 데미지 20% 증가', 'X-보스 킬러: 보스 몬스터 공격 시 데미지 20% 증가'


def shares_for(snap, boss_defense: float) -> dict:
    if snap.own_shares:
        return snap.own_shares
    ref = (job_shares(snap.character_class) or {}).get("shares") or {}
    return shares_at(snap, ref, boss_defense) if ref else {}


def skill_ied(snap, names) -> dict[str, list[float]]:
    """names(지분 스킬 이름들) → 스킬마다 곱연산으로 들어가는 방무 목록(%)."""
    out: dict[str, list[float]] = {}
    fifth = getattr(snap, "fifth_skills", None) or {}
    for name, x in _JOBS.get(snap.character_class, {}).items():
        if name not in fifth:                                   # API 문장이 있으면 그쪽을 쓴다(두 번 세지 않는다)
            out.setdefault(name, []).append(float(x))
    for name, sk in fifth.items():
        if name.endswith(" 강화"):
            bonus = sum(float(x) for lv, text in _BONUS.findall(sk.get("description") or "") if int(lv) <= (sk.get("level") or 0)
                        for kind, x in _BONUS_ITEM.findall(text) if kind == "방어율 무시")
            if bonus:
                m = _ENHANCED.match(sk.get("effect") or "")
                for target in (m.group(1).split("/") if m else [name[:-3]]):
                    out.setdefault(target.strip(), []).append(min(100.0, bonus))
            continue
        own = sum(map(float, _SKILL_IED.findall(sk.get("effect") or "")))
        if own:
            out.setdefault(name, []).append(min(100.0, own))
    for name, sk in snap.hexa_skills.items():
        own = sum(map(float, _SKILL_IED.findall(sk.get("effect") or "")))
        own += sum(float(x) for lv, text in _BONUS.findall(sk.get("description") or "") if int(lv) <= (sk.get("level") or 0)
                   for kind, x in _BONUS_ITEM.findall(text) if kind == "방어율 무시")
        if own:
            out.setdefault(name, []).append(min(100.0, own))
    for hname, h in snap.hyper_passives.items():
        m = _HYPER.search(h.get("effect") or "")
        if not m or "-" not in hname:
            continue
        prefix = hname.rsplit("-", 1)[0].strip()
        for name in names:
            if name.startswith(prefix):
                out.setdefault(name, []).append(float(m.group(1)))
    return {k: v for k, v in out.items() if k in set(names)}


def armor_model(snap, boss_defense: float):
    """(방무 전 %, 방무 후 %) → (스킬별로 잰 배율) ÷ (똑같이 잰 배율)을 주는 함수. 지분·스킬 방무는 한 번만 읽는다
    (Evaluator.index가 계획 한 번에 10만 번 넘게 불린다). 지분이 없으면 None — 보정하지 않는다."""
    shares = shares_for(snap, boss_defense)
    if not shares:
        return None
    own = skill_ied(snap, shares)
    d = boss_defense / 100
    rest = max(0.0, 100.0 - sum(shares.values()))            # 지분 목록에 없는 딜: 스킬 방무 없음
    whole = sum(shares.values()) + rest
    rows = [(rest, 1.0)]
    for name, s in shares.items():
        keep = 1.0
        for x in own.get(name, ()):
            keep *= 1 - x / 100
        rows.append((s, keep))

    def ratio(ied_before: float, ied_after: float) -> float:
        if ied_before == ied_after:
            return 1.0
        k0, k1 = 1 - ied_before / 100, 1 - ied_after / 100
        f0, f1 = max(0.0, 1 - d * k0), max(0.0, 1 - d * k1)
        if f0 <= 0 or f1 <= 0:
            return 1.0
        total = 0.0
        for s, keep in rows:
            a, b = max(0.0, 1 - d * k0 * keep), max(0.0, 1 - d * k1 * keep)
            total += s * (b / a if a > 0 else 1.0)
        return total / whole / (f1 / f0)
    return ratio


def armor_ratio(snap, boss_defense: float, ied_before: float, ied_after: float) -> float:
    """방무가 ied_before → ied_after(%)로 바뀔 때 (스킬별로 잰 배율) ÷ (똑같이 잰 배율)."""
    model = armor_model(snap, boss_defense)
    return model(ied_before, ied_after) if model else 1.0


def skill_damage(snap, names) -> dict[str, float]:
    """names(지분 스킬 이름들) → 그 스킬에만 붙는 데미지·보공(%)의 합(2026-11-29).
    출처는 넥슨 API의 하이퍼 패시브뿐이다: 'X-리인포스'(데미지 N% 증가)·'X-보스 킬러'(보스 몬스터 공격 시 데미지 N% 증가)를
    이름이 X로 시작하는 스킬에 더한다(데미지·보공은 합적용). 스킬 자체에 적힌 다른 데미지 증가는 넣지 않았다."""
    out: dict[str, float] = {}
    for hname, h in snap.hyper_passives.items():
        m = _HYPER_DMG.search(h.get("effect") or "")
        if not m or "-" not in hname:
            continue
        prefix = hname.rsplit("-", 1)[0].strip()
        for name in names:
            if name.startswith(prefix):
                out[name] = out.get(name, 0.0) + float(m.group(1))
    return out


def damage_model(snap, boss_defense: float):
    """(데미지+보공 전 %, 후 %) → (스킬별로 잰 배율) ÷ (똑같이 잰 배율)을 주는 함수(2026-11-29 — 방무의 armor_model과 같은 구조).
    보스 지수의 데미지 항은 100 + 데미지 + 보공 하나인데, 하이퍼 패시브로 자기만의 데미지·보공이 붙은 스킬 k의 실제 항은
    100 + 데미지 + 보공 + e_k라서 보공·데미지가 오를 때 덜 오른다. 지분이 없거나 그런 스킬이 없으면 None — 보정하지 않는다."""
    shares = shares_for(snap, boss_defense)
    if not shares:
        return None
    own = skill_damage(snap, shares)
    if not own:
        return None
    rest = max(0.0, 100.0 - sum(shares.values()))
    whole = sum(shares.values()) + rest
    rows = [(rest, 0.0)] + [(s, own.get(name, 0.0)) for name, s in shares.items()]

    def ratio(before: float, after: float) -> float:
        if before == after:
            return 1.0
        total = sum(s * (100 + after + e) / (100 + before + e) for s, e in rows)
        return total / whole / ((100 + after) / (100 + before))
    return ratio
