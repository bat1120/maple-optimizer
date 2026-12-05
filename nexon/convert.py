"""넥슨 응답 JSON → 엔진 타입. 넥슨 키 이름은 이 파일 밖으로 나가지 않는다."""
import copy
import re

from engine.options import StatLine, link_block, parse_option, union_texts
from engine.stats.model import FinalStats, StatBlock
from engine.stats.snapshot import CharacterSnapshot, Item

_FOUR = ("STR", "DEX", "INT", "LUK")


def num(v) -> float:
    """숫자 필드는 문자열("129", "116.00", "-633")이거나 정수로 온다."""
    if v is None or v == "":
        return 0.0
    return float(str(v).replace(",", ""))


# 공식·평가에 쓰는 스탯. 빠지면 0으로 메우지 않고 멈춘다 (스펙: 추정하지 않는다).
_REQUIRED = {*_FOUR, "HP", "공격력", "마력", "데미지", "보스 몬스터 데미지", "최종 데미지",
             "크리티컬 데미지", "방어율 무시", "최대 스탯공격력"}


def final_stats(stat_json: dict) -> FinalStats:
    s = {x["stat_name"]: x["stat_value"] for x in stat_json["final_stat"]}
    missing = sorted(_REQUIRED - s.keys())
    if missing:
        raise ValueError(f"스탯 응답에 필수 항목이 없습니다: {', '.join(missing)}")

    def i(name: str) -> int:
        return int(num(s.get(name)))

    def f(name: str) -> float:
        return num(s.get(name))

    return FinalStats(
        stats={k: i(k) for k in (*_FOUR, "HP")},
        ap={k: i(f"AP 배분 {k}") for k in (*_FOUR, "HP", "MP")},
        atk=i("공격력"),
        matk=i("마력"),
        dmg=f("데미지"),
        boss=f("보스 몬스터 데미지"),
        fd=f("최종 데미지"),
        cd=f("크리티컬 데미지"),
        cr=f("크리티컬 확률"),
        ied=f("방어율 무시"),
        stat_attack_min=i("최소 스탯공격력"),
        stat_attack_max=i("최대 스탯공격력"),
        combat_power=i("전투력"),
    )


def weapon_part(equipment_json: dict, preset: int | None = None) -> str:
    key = "item_equipment" if preset is None else f"item_equipment_preset_{preset}"
    for item in equipment_json.get(key) or []:
        if item["item_equipment_slot"] == "무기":
            return item["item_equipment_part"]
    raise ValueError(f"무기를 찾을 수 없습니다 ({key})")


_OPTION_FLAT = {"str": "STR", "dex": "DEX", "int": "INT", "luk": "LUK", "max_hp": "HP",
                "attack_power": "ATK", "magic_power": "MATK"}


def _total_option_block(opt: dict) -> StatBlock:
    """옵션 블록 → StatBlock. item_total_option은 기본+추옵+주문서+스타포스 합이고 익셉셔널은 들어 있지 않다
    (fixture 66건 실측) — 익셉셔널 블록은 따로 넘겨 더한다."""
    b = StatBlock()
    for k, key in _OPTION_FLAT.items():
        if num(opt.get(k)):
            b.add(StatLine(key, num(opt.get(k)), False))
    if num(opt.get("all_stat")):
        for key in _FOUR:
            b.add(StatLine(key, num(opt["all_stat"]), True))
    if num(opt.get("max_hp_rate")):
        b.add(StatLine("HP", num(opt["max_hp_rate"]), True))
    if num(opt.get("boss_damage")):
        b.add(StatLine("BOSS", num(opt["boss_damage"]), True))
    if num(opt.get("damage")):
        b.add(StatLine("DMG", num(opt["damage"]), True))
    if num(opt.get("ignore_monster_armor")):
        b.add(StatLine("IED", num(opt["ignore_monster_armor"]), True))
    return b


def _add_texts(block: StatBlock, texts, level: int, excluded: list[str]) -> None:
    for t in texts:
        if not t:
            continue
        lines = parse_option(t, level)
        if lines is None:
            excluded.append(t)
            continue
        for line in lines:
            block.add(line)


def item(item_json: dict, level: int, job_attack: str | None = None) -> Item:
    core = (_total_option_block(item_json.get("item_total_option") or {})
            + _total_option_block(item_json.get("item_exceptional_option") or {}))
    excluded: list[str] = []
    pots = [t for t in (item_json.get(f"potential_option_{n}") for n in (1, 2, 3)) if t]
    additional = [t for t in (item_json.get(f"additional_potential_option_{n}") for n in (1, 2, 3)) if t]
    after = additional + [item_json.get(f"soul_potential_option_{n}") for n in (1, 2, 3)]
    # 소울: soul_active가 비어 있어도 soul_option이 오는 경우가 있다(나이트로드). soul_pad/soul_mad는 의미 미확인 → 1b에서 판단.
    after = [t for t in after + [item_json.get("soul_option")] if t]
    stats = copy.deepcopy(core)
    _add_texts(stats, pots + after, level, excluded)
    return Item(
        slot=item_json["item_equipment_slot"],
        part=item_json["item_equipment_part"],
        name=item_json["item_name"],
        starforce=int(num(item_json.get("starforce"))),
        stats=stats,
        potentials=pots,
        core=core,
        after=after,
        additional=additional,
        potential_grade=item_json.get("potential_option_grade"),
        additional_grade=item_json.get("additional_potential_option_grade"),
        level=int(num((item_json.get("item_base_option") or {}).get("base_equipment_level"))),
        special_ring_level=int(num(item_json.get("special_ring_level"))),
        icon=item_json.get("item_icon") or None,
        excluded=excluded,
        sf_option=_sf_option(item_json.get("item_starforce_option") or {}),
        scroll_attack=_scroll_attack(item_json),
        sf_stat_keys=_sf_stat_keys(item_json),
        upgrade_slots=sum(int(num(item_json.get(k))) for k in ("scroll_upgrade", "scroll_upgradeable_count", "scroll_resilience_count")),
        scroll_left=int(num(item_json.get("scroll_upgradeable_count"))),
        scroll_done=int(num(item_json.get("scroll_upgrade"))),
        job_attack=job_attack,
        amazing=item_json.get("starforce_scroll_flag") == "사용",
        tip_stats=_tip_stats(item_json),
        add_option=_add_option(item_json.get("item_add_option") or {}),
        base_attack={k: num((item_json.get("item_base_option") or {}).get(src))
                     for src, k in (("attack_power", "ATK"), ("magic_power", "MATK"))
                     if num((item_json.get("item_base_option") or {}).get(src))},
    )


# 게임 툴팁 순서·이름. %는 퍼센트 줄
_TIP_KEYS = [("str", "STR", False), ("dex", "DEX", False), ("int", "INT", False), ("luk", "LUK", False),
             ("max_hp", "최대 HP", False), ("attack_power", "공격력", False), ("magic_power", "마력", False),
             ("boss_damage", "보스 몬스터 공격 시 데미지", True), ("ignore_monster_armor", "몬스터 방어율 무시", True),
             ("damage", "데미지", True), ("all_stat", "올스탯", True)]
_TIP_PARTS = {"base": "item_base_option", "add": "item_add_option", "etc": "item_etc_option",
              "sf": "item_starforce_option", "exc": "item_exceptional_option"}


def _tip_stats(item_json: dict) -> list[dict]:
    """툴팁 스탯 줄: 합계(item_total_option + 익셉셔널)와 출처별 값. 0인 줄은 뺀다."""
    out = []
    for src, label, pct in _TIP_KEYS:
        parts = {k: num((item_json.get(block) or {}).get(src)) for k, block in _TIP_PARTS.items()}
        total = num((item_json.get("item_total_option") or {}).get(src)) + parts["exc"]
        if total:
            out.append({"label": label, "pct": pct, "total": total, **{k: v for k, v in parts.items() if v}})
    return out


def _add_option(opt: dict) -> dict:
    """item_add_option → {(키, %여부): 값}. 실딜과 무관한 방어력·이동속도·점프력·MP·착감은 뺀다."""
    out = {(k, False): num(opt.get(src)) for src, k in _OPTION_FLAT.items() if num(opt.get(src))}
    for src, k in (("boss_damage", "BOSS"), ("damage", "DMG")):
        if num(opt.get(src)):
            out[(k, True)] = num(opt[src])
    if num(opt.get("all_stat")):
        out.update({(k, True): num(opt["all_stat"]) for k in _FOUR})
    return out


_SF_KEYS = {"str": "STR", "dex": "DEX", "int": "INT", "luk": "LUK", "attack_power": "ATK", "magic_power": "MATK"}


_CLASS_STATS = (("시프", ("DEX", "LUK")), ("나이트", ("STR", "DEX")), ("메이지", ("INT", "LUK")), ("아처", ("STR", "DEX")),
                 ("파이렛", ("STR", "DEX")), ("워리어", ("STR", "DEX")), ("어새신", ("DEX", "LUK")), ("레인져", ("STR", "DEX")),
                 ("던위치", ("INT", "LUK")), ("원더러", ("STR", "DEX")))


def _sf_stat_keys(item_json: dict) -> tuple:
    """스타포스 스탯이 붙는 칸(2026-12-04, 픽스처 실측으로 맞춤): (1~15성 칸, 16성부터 칸).
    직업 장비(이름의 시프·나이트·메이지·아처·파이렛…, 또는 기본 스탯이 직업군 두 스탯뿐인 템): 1~15성은 그 직업군 두 스탯, 16성부터는 기본·주문서에 0이 아닌 칸.
    공용 장비: 둘 다 네 스탯. 추옵에만 있는 스탯은 받지 않는다."""
    stats = (("str", "STR"), ("dex", "DEX"), ("int", "INT"), ("luk", "LUK"))
    name = item_json.get("item_name") or ""
    base, etc = item_json.get("item_base_option") or {}, item_json.get("item_etc_option") or {}
    pair = next((p for word, p in _CLASS_STATS if word in name), None)
    if pair is None:                                      # 이름에 직업군이 없어도 기본 스탯이 직업군 두 스탯뿐이면 직업 장비(도전자·매지션 심볼)
        own = tuple(k for src, k in stats if num(base.get(src)))
        pair = own if own in {p for _, p in _CLASS_STATS} else None
    if pair is None:
        every = tuple(k for _, k in stats)
        return every, every
    return pair, tuple(k for src, k in stats if num(base.get(src)) or num(etc.get(src)))


def _sf_option(opt: dict) -> dict[str, float]:
    return {k: num(opt.get(src)) for src, k in _SF_KEYS.items() if num(opt.get(src))}


def _scroll_attack(item_json: dict) -> dict[str, float]:
    """무기 1~15성 공격력 상승의 기준: 순수(기본) + 주문서 공격력·마력. 순수 값이 0인 쪽은 스타포스로 오르지 않는다."""
    base, etc = item_json.get("item_base_option") or {}, item_json.get("item_etc_option") or {}
    return {k: num(base.get(src)) + num(etc.get(src)) for src, k in (("attack_power", "ATK"), ("magic_power", "MATK"))
            if num(base.get(src))}


_PLUS_NUMBER = re.compile(r"[+-]\s*\d")


def _title_block(title: dict | None, level: int, excluded: list[str]) -> StatBlock:
    """칭호 설명문에서 "올스탯 +10", "공격력/마력+10" 같은 줄만 읽는다. 숫자 없는 줄은 설명문이다.
    옵션 적용 기간이 끝난 칭호(date_option_expire == "expired")는 효과가 없다."""
    b = StatBlock()
    if (title or {}).get("date_option_expire") == "expired":
        return b
    for raw in ((title or {}).get("title_description") or "").splitlines():
        line = raw.strip().lstrip("-").strip().replace("최대 HP/최대 MP", "최대 HP").replace("최대 HP/MP", "최대 HP")
        if not line or not _PLUS_NUMBER.search(line) or line.startswith("옵션 적용 기간"):
            continue
        _add_texts(b, [line], level, excluded)
    return b


_SYMBOL_KEYS = (("symbol_str", "STR"), ("symbol_dex", "DEX"), ("symbol_int", "INT"),
                ("symbol_luk", "LUK"), ("symbol_hp", "HP"))


def _symbol_block(symbol_json: dict | None) -> StatBlock:
    b = StatBlock()
    for s in (symbol_json or {}).get("symbol") or []:
        for k, key in _SYMBOL_KEYS:
            if num(s.get(k)):
                b.add(StatLine(key, num(s[k]), False))
    return b


def _force(stat_json: dict, name: str) -> int | None:
    """character/stat의 '아케인포스'·'어센틱포스' — 심볼·하이퍼·길드 등 출처를 다 더한 값(없으면 None)."""
    v = next((x["stat_value"] for x in stat_json.get("final_stat") or [] if x["stat_name"] == name), None)
    return None if v in (None, "") else int(num(v))


def _title_force(eq: dict, active_eq: int) -> dict[int, dict]:
    """장비 프리셋별 칭호의 포스(2026-12-04): 칭호 설명문의 '아케인포스 +50'·'어센틱포스 +N' 줄. 칭호는 장비 프리셋마다 따로 낄 수 있다
    (넥슨 공지 — 프리셋 변경 시 칭호도 함께, 2·3번에 칭호가 없으면 1번 칭호). 옵션 기간이 끝난 칭호는 0."""
    def one(t):
        out = {"아케인": 0, "어센틱": 0}
        if not t or t.get("date_option_expire") == "expired":
            return out
        for line in (t.get("title_description") or "").splitlines():
            m = re.search(r"(아케인|어센틱)\s*포스\s*\+\s*(\d+)", line)
            if m:
                out[m.group(1)] += int(m.group(2))
        return out
    raw = {n: eq.get(f"title_preset{n}") for n in (1, 2, 3)}
    if not (raw[active_eq] or {}).get("title_name") and eq.get("title"):
        raw[active_eq] = eq.get("title")
    for n in (2, 3):                                      # 2·3번에 칭호가 없으면 1번 칭호가 적용된다(넥슨 공지)
        if not (raw[n] or {}).get("title_name"):
            raw[n] = raw[1]
    return {n: one(raw[n]) for n in (1, 2, 3)}


def _hyper_force(hy: dict) -> dict[int, int]:
    """하이퍼 프리셋별 아케인포스: stat_increase '아케인포스 35 증가'의 숫자(레벨 0이면 0)."""
    out = {}
    for n in (1, 2, 3):
        rows = [s for s in hy.get(f"hyper_stat_preset_{n}") or [] if s.get("stat_type") == "아케인포스"]
        m = [re.search(r"(\d+)", s.get("stat_increase") or "") for s in rows]
        out[n] = sum(int(x.group(1)) for x in m if x)
    return out


def _symbol_items(symbol_json: dict | None) -> list:
    """심볼 경로용 목록(2026-10-11): 이름·종류·지역·레벨·성장치는 넥슨 필드 그대로."""
    out = []
    for s in (symbol_json or {}).get("symbol") or []:
        kind, _, region = (s.get("symbol_name") or "").partition(":")
        out.append({"name": s.get("symbol_name"), "kind": kind.strip(), "region": region.strip(),
                    "level": int(num(s.get("symbol_level"))), "force": int(num(s.get("symbol_force"))),
                    "growth": int(num(s.get("symbol_growth_count"))),
                    "require_growth": int(num(s.get("symbol_require_growth_count"))),
                    "other_effect": s.get("symbol_other_effect_description"),
                    "stats": {key: num(s[k]) for k, key in _SYMBOL_KEYS if num(s.get(k))}})
    return out


_LINK_MAX = re.compile(r"마스터 레벨 : (\d+)")


def _link_rows(skills: list[dict] | None) -> list[dict]:
    out = []
    for s in skills or []:
        m = _LINK_MAX.search(s.get("skill_description") or "")
        out.append({"name": s.get("skill_name"), "level": int(num(s.get("skill_level"))), "max": int(m[1]) if m else None,
                    "effect": s.get("skill_effect") or "", "next": s.get("skill_effect_next") or ""})
    return out


def link_skill_rows(link_json: dict | None, active: int) -> dict[int, list[dict]]:
    """링크 스킬 프리셋별 원문(이름·레벨·마스터 레벨·지금/다음 효과). active가 0이면 현재 목록을 0번으로."""
    if not link_json:
        return {}
    out = {n: _link_rows(link_json.get(f"character_link_skill_preset_{n}")) for n in (1, 2, 3)
           if link_json.get(f"character_link_skill_preset_{n}")}
    current = _link_rows(link_json.get("character_link_skill"))
    if not active and current:
        out[0] = current
    # 프리셋 쪽에는 skill_effect_next가 없다(2026-12-01 저장 캐릭터 실측) — 현재 목록의 같은 이름·같은 레벨 것을 쓴다
    nxt = {(r["name"], r["level"]): r["next"] for r in current if r["next"]}
    for rows in out.values():
        for r in rows:
            r["next"] = r["next"] or nxt.get((r["name"], r["level"]), "")
    return out


def _link_presets(link_json: dict | None, level: int) -> tuple[dict[int, StatBlock], int]:
    if not link_json:
        return {}, 0
    presets, names = {}, {}
    for n in (1, 2, 3):
        skills = link_json.get(f"character_link_skill_preset_{n}") or []
        if skills:
            presets[n] = link_block(skills, level)
            names[n] = sorted(s["skill_name"] for s in skills)
    current = sorted(s["skill_name"] for s in link_json.get("character_link_skill") or [])
    active = next((n for n, v in names.items() if v == current), 0)
    if not active and current:  # 프리셋과 맞는 게 없으면 현재 목록을 0번으로
        presets[0] = link_block(link_json.get("character_link_skill"), level)
    return presets, active


def snapshot(bundle: dict[str, dict]) -> CharacterSnapshot:
    basic = bundle["character/basic"]
    level = int(num(basic["character_level"]))
    eq = bundle["character/item-equipment"]
    hy = bundle["character/hyper-stat"]
    ab = bundle["character/ability"]
    excluded: list[str] = []
    from engine.stats.jobs import UnsupportedJob, job_profile
    try:
        job_attack = job_profile(basic["character_class"]).attack
    except UnsupportedJob:                                  # 지원하지 않는 직업이면 장갑 0성 경로만 빠진다
        job_attack = None

    equipment: dict[int, dict[str, Item]] = {}
    for n in (1, 2, 3):
        items = [item(x, level, job_attack) for x in eq.get(f"item_equipment_preset_{n}") or []]
        equipment[n] = {it.slot: it for it in items}
        for it in items:
            excluded.extend(it.excluded)
    # 프리셋을 쓰지 않는 캐릭터는 preset_no가 비거나 프리셋 목록이 null이다 → 현재 착용을 그 프리셋으로 본다.
    active_eq = int(num(eq.get("preset_no"))) or 1
    if not equipment.get(active_eq):
        current = [item(x, level, job_attack) for x in eq.get("item_equipment") or []]
        equipment[active_eq] = {it.slot: it for it in current}
        for it in current:
            excluded.extend(it.excluded)

    hyper: dict[int, StatBlock] = {}
    for n in (1, 2, 3):
        b = StatBlock()
        _add_texts(b, [s.get("stat_increase") for s in hy.get(f"hyper_stat_preset_{n}") or []], level, excluded)
        hyper[n] = b

    ability: dict[int, StatBlock] = {}
    for n in (1, 2, 3):
        b = StatBlock()
        info = (ab.get(f"ability_preset_{n}") or {}).get("ability_info", [])
        _add_texts(b, [a.get("ability_value") for a in info], level, excluded)
        ability[n] = b

    titles = {n: _title_block(eq.get(f"title_preset{n}"), level, excluded) for n in (1, 2, 3)}
    if not titles[active_eq].flat and eq.get("title"):
        titles[active_eq] = _title_block(eq.get("title"), level, excluded)
    ur = bundle.get("user/union-raider") or {}
    union = StatBlock()
    for text in ur.get("union_raider_stat") or []:
        _add_texts(union, union_texts(text), level, excluded)
    # 유니온 프리셋별 효과. 프리셋 목록이 없으면 현재 효과(union_state_stat)를 적용 중인 프리셋으로 본다.
    active_union = int(num(ur.get("use_preset_no"))) or 1
    union_states: dict[int, StatBlock] = {}
    for p in ur.get("union_state_stat_preset") or []:
        b = StatBlock()
        for text in p.get("union_state_stat") or []:
            _add_texts(b, union_texts(text), level, excluded)
        if p.get("union_state_stat"):
            union_states[int(num(p.get("preset_no")))] = b
    if active_union not in union_states and ur.get("union_state_stat"):
        b = StatBlock()
        for text in ur["union_state_stat"]:
            _add_texts(b, union_texts(text), level, excluded)
        union_states[active_union] = b

    link_presets, active_link = _link_presets(bundle.get("character/link-skill"), level)

    profile = {"name": basic.get("character_name"), "world": basic.get("world_name"),
               "guild": basic.get("character_guild_name"), "image": basic.get("character_image") or None,
               "class_level": basic.get("character_class_level"), "date_create": basic.get("character_date_create")}
    return CharacterSnapshot(
        character_class=basic["character_class"],
        level=level,
        date=bundle["character/stat"].get("date"),
        final=_final(bundle["character/stat"], basic["character_class"], level, equipment[active_eq]),
        equipment_presets=equipment,
        active_equipment_preset=active_eq,
        hyper_presets=hyper,
        active_hyper_preset=int(num(hy.get("use_preset_no"))) or 1,
        ability_presets=ability,
        active_ability_preset=int(num(ab.get("preset_no"))) or 1,
        excluded=excluded,
        titles=titles,
        symbols=_symbol_block(bundle.get("character/symbol-equipment")),
        symbol_items=_symbol_items(bundle.get("character/symbol-equipment")),
        arcane_force=_force(bundle["character/stat"], "아케인포스"),
        authentic_force=_force(bundle["character/stat"], "어센틱포스"),
        hyper_force=_hyper_force(hy),
        title_force=_title_force(eq, active_eq),
        union=union,
        union_states=union_states,
        union_raiders=list(ur.get("union_raider_stat") or []),
        active_union_preset=active_union if union_states else 0,
        link_presets=link_presets,
        active_link_preset=active_link,
        link_skills=link_skill_rows(bundle.get("character/link-skill"), active_link),
        profile=profile,
        hexa_stat=_hexa_stat(bundle.get("character/hexamatrix-stat")),
        hexa_cores=_hexa_cores(bundle.get("character/hexamatrix")),
        hexa_skills={s["skill_name"]: {"level": int(num(s.get("skill_level"))), "effect": s.get("skill_effect"),
                                       "next": s.get("skill_effect_next"), "description": s.get("skill_description")}
                     for s in (bundle.get("character/skill_6") or {}).get("character_skill") or []},
        fifth_skills={s["skill_name"]: {"level": int(num(s.get("skill_level"))), "effect": s.get("skill_effect") or "",
                                        "description": s.get("skill_description") or ""}
                      for s in (bundle.get("character/skill_5") or {}).get("character_skill") or []
                      if s.get("skill_name") and num(s.get("skill_level")) > 0},
        hyper_passives={s["skill_name"]: {"level": int(num(s.get("skill_level"))), "effect": s.get("skill_effect") or ""}
                        for s in (bundle.get("character/skill_hyperpassive") or {}).get("character_skill") or []
                        if s.get("skill_name") and num(s.get("skill_level")) > 0},
        own_shares={s["skill_name"]: float(s["damage_percent"])
                    for s in (bundle.get("battle-practice/result") or {}).get("skill_statistic") or []
                    if s.get("skill_name") and s.get("damage_percent") not in (None, "")},
    )


def _final(stat_json: dict, character_class: str, level: int, items: dict) -> FinalStats:
    """스탯창 최종값. 데몬어벤져는 ap["HP"]를 순수 HP(레벨 기본 포함)로 바꾸고, HP가 표시 상한(500,000)에 걸렸으면
    최대 스탯공격력에서 되짚은 값으로 바꾼다(engine/stats/formula.py)."""
    import dataclasses

    from engine.stats import formula
    final = final_stats(stat_json)
    if character_class != formula.DEMON_AVENGER:
        return final
    pure = formula.demon_avenger_pure_hp(final.ap["HP"], level)
    hp = final.stats["HP"]
    if hp >= formula.HP_DISPLAY_CAP and "무기" in items and final.atk > 0:
        hp = formula.demon_avenger_hp(final.stat_attack_max, pure, final.stats["STR"], final.atk, final.dmg, final.fd, items["무기"].part)
    return dataclasses.replace(final, stats={**final.stats, "HP": hp}, ap={**final.ap, "HP": pure})


def _hexa_stat(j: dict | None) -> list:
    """적용 중인 HEXA 스탯 코어(character_hexa_stat_core, _2, _3)."""
    out = []
    for n, key in ((1, "character_hexa_stat_core"), (2, "character_hexa_stat_core_2"), (3, "character_hexa_stat_core_3")):
        for c in (j or {}).get(key) or []:
            if not c.get("main_stat_name"):
                continue
            lines = [(c["main_stat_name"], int(num(c.get("main_stat_level"))), True),
                     (c.get("sub_stat_name_1"), int(num(c.get("sub_stat_level_1"))), False),
                     (c.get("sub_stat_name_2"), int(num(c.get("sub_stat_level_2"))), False)]
            out.append({"core": n, "grade": int(num(c.get("stat_grade"))), "lines": [ln for ln in lines if ln[0]]})
    return out


def _hexa_cores(j: dict | None) -> list:
    return [{"name": c.get("hexa_core_name"), "level": int(num(c.get("hexa_core_level"))), "type": c.get("hexa_core_type"),
             "skills": [s.get("hexa_skill_id") for s in c.get("linked_skill") or []]}
            for c in (j or {}).get("character_hexa_core_equipment") or []]


def cube_attempts(potential_rows: list[dict], cube_rows: list[dict]) -> list:
    """확률 정보 조회(history/potential, history/cube) 기록 → CubeAttempt 목록 (시간순)."""
    from engine.enhance.history import CubeAttempt

    out = []
    for r in potential_rows:
        out.append(CubeAttempt(r["potential_type"], r["target_item"], r["item_equipment_part"], int(num(r["item_level"])),
                               r["potential_option_grade"], [x["value"] for x in r.get("after_potential_option") or []],
                               r["date_create"]))
    for r in cube_rows:
        out.append(CubeAttempt(r["cube_type"], r["target_item"], r["item_equipment_part"], int(num(r["item_level"])),
                               r["potential_option_grade"], [x["value"] for x in r.get("after_potential_option") or []],
                               r["date_create"]))
    return sorted(out, key=lambda a: a.date)
