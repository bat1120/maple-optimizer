// 목표 세팅 컨설팅(2026-11-26 사용자: 메이플 템 세팅은 한 단계씩이 아니라, 메소를 모아 오래 쓸 템들로 한 번에 갈아타는 것).
// 서버가 성(17·18·21·22)마다 방어구·장신구 세팅을 통째로 계산해 준다(세트 효과가 같이 바뀌는 것까지). 화면은 그 결과를 그대로 보여 주고,
// 살 템의 시세만 사용자가 넣는다(넥슨이 주지 않는다) — 넣은 만큼 합계와 1억 메소당 효율을 계산한다(합·나눗셈뿐이라 화면에서 한다).
import HwansanEq from "./HwansanEq.jsx";
import { useEffect, useRef, useState } from "react";
import { getConsult, getConsultBest, SF_EVENTS, SHINING } from "./api.js";
import { formatMeso, formatPct, parsePrice } from "./format.js";
import { EmptyState, PanelHead, RowsSkeleton } from "./ui/Guide.jsx";
import { ItemIcon, WithIcon, iconOf, useIcons } from "./icons.jsx";

// 세팅 전체의 실딜은 수십 %라 소수 한 자리면 충분하다(1억 메소당 효율은 작은 수라 formatPct 그대로)
const pct1 = (x) => `${x >= 0 ? "+" : ""}${x.toFixed(1)}%`;
// 할 일 목록: PC에서는 ' · '로 이은 한 문단, 휴대폰에서는 한 줄에 하나(2026-11-27 운영 휴대폰 — 큐브 18칸이 한 문단이라 읽기 어려웠다)
const lines = (items) => items.map((t, i) => <span key={i} className="plan-item">{i ? <span className="plan-sep"> · </span> : null}{t}</span>);
const SHORT = (s) => (s || "").replace("의 보스 세트", "").replace(" 세트", "");

// onEvaluate: 할 일의 살 템 [찾기] → 화면 공유 평가 칸을 열고 '찾는 템'을 보여 준다(계획 → 경매장 검색 → 화면 공유로 매물 평가)
// onBest: 추천 조합 결과(가진 메소·고른 성·보스 실딜)를 페이지에 알린다 — 아래 '내 업그레이드 계획'이 같은 메소의 다른 답과 견줄 수 있게
// 가진 메소 빠른 선택(2026-12-01): 유저가 묻는 모양이 "300억으로 어디까지?"다(인벤 제목 조사) — 구간이 다른 금액 넷
export const CONSULT_QUICK = ["100억", "500억", "3000억", "1조"];

// have·onHave(2026-12-03 디자인 심사): 캐릭터 화면 업그레이드 탭은 '가진 메소'를 페이지가 들고 이 칸 하나로 컨설팅과 아래 계획에 같이 쓴다.
// 안 넘기면(단독으로 쓸 때) 예전처럼 이 패널이 들고 기억한다
export default function ConsultPanel({ name, defense, onEvaluate, onBest, have: haveProp, onHave, erda: erdaProp }) {
  const icons = useIcons();
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [star, setStarRaw] = useState(22);
  const starPicked = useRef(false);            // 사용자가 탭을 직접 골랐는지 — 안 골랐으면 서버가 준 처음 탭(default_star)을 연다
  const setStar = (v) => { starPicked.current = true; setStarRaw(v); };
  // 잠재 목표(2026-11-26 사용자: 오래 쓸 세팅인데 잠재는 어떻게 되는가): same = 지금 그대로, legend2·legend3 = 레전드리 좋은 줄 2·3개
  const [pot, setPot] = useState("same");
  // 스타포스 이벤트(2026-11-26): 강화 비용에만 들어간다(실딜은 그대로). 진행 중인 이벤트는 넥슨 공지에서 확인해 사용자가 켠다
  const [ev, setEv] = useState({});
  const [reloading, setReloading] = useState(false);
  const lastKey = useRef("");
  const sf = SF_EVENTS.filter((k) => ev[k]).join(",");
  const shining = SHINING.every((k) => ev[k]);
  const [addi, setAddi] = useState("same"); // 에디 목표: same | epic2 | unique2 | legend2
  const [off, setOff] = useState({});       // 잠재 목표에서 뺀 칸: "성/목표/칸" → true
  const [prices, setPrices] = useState({}); // 템 이름 → 사용자가 적은 가격 글자
  // 처음엔 결론(성별 실딜)만 보이고 살 템·강화 목록은 눌러서 편다 — 바로 아래 '내 업그레이드 계획' 첫 줄이 첫 화면에서 밀려나지 않게
  const [open, setOpen] = useState(false);
  // 가진 메소는 이 브라우저에 캐릭터별로 기억한다(다음에 와도 다시 안 쳐도 되게 — 서버로 보내지 않는다, 2026-11-27)
  // 솔 에르다 조각 1개 값(만 메소, 기본 700 — 2026-11-27). 캐릭터와 상관없는 시세라 한 번 넣으면 기억한다. 0이면 헥사를 넣지 않는다
  const [frag, setFragRaw] = useState(() => { try { return localStorage.getItem("consult-fragment") ?? "700"; } catch { return "700"; } });
  const setFrag = (v) => { setFragRaw(v); try { localStorage.setItem("consult-fragment", v); } catch { /* 저장 못 해도 화면은 된다 */ } };
  const fragMan = Number.isFinite(Number(frag)) && Number(frag) >= 0 ? Number(frag) : 700;
  // 가진 솔 에르다(2026-11-29): 메소로 못 사서, 넣으면 HEXA 코어를 그 개수 안에서만 고른다. 비워 두면 한도 없이 고르고 필요한 개수를 적는다
  const erdaKey = `consult-erda:${name}`;
  const [erdaText, setErdaRaw] = useState(() => { try { return localStorage.getItem(erdaKey) ?? ""; } catch { return ""; } });
  const setErda = (v) => { setErdaRaw(v); try { localStorage.setItem(erdaKey, v); } catch { /* 저장 못 해도 화면은 된다 */ } };
  // erdaProp(2026-12-06): 캐릭터 화면은 맨 위 칸 하나로 컨설팅·계획에 같이 쓴다(undefined면 이 패널의 칸)
  const erdaLinked = erdaProp !== undefined;
  const erdaHave = erdaLinked ? erdaProp : (erdaText.trim() === "" ? null : Number(erdaText));
  const haveKey = `consult-have:${name}`;
  const [haveOwn, setHaveRaw] = useState(() => { try { return localStorage.getItem(haveKey) || ""; } catch { return ""; } });
  const linked = haveProp !== undefined;
  const have = linked ? haveProp : haveOwn;
  const setHave = linked ? (v) => onHave?.(v)
    : (v) => { setHaveRaw(v); try { if (v) localStorage.setItem(haveKey, v); else localStorage.removeItem(haveKey); } catch { /* 저장 못 해도 화면은 된다 */ } }; // 가진 메소(글자)
  const seq = useRef(0);

  useEffect(() => {
    if (!name) return;
    const mine = ++seq.current;
    // 이벤트만 바꿨으면 보던 화면을 두고 다시 계산한다(전체가 빈 칸으로 깜빡이지 않게) — 캐릭터·방어율이 바뀌면 비운다
    if (lastKey.current !== `${name}/${defense}`) setData(null);
    lastKey.current = `${name}/${defense}`;
    setError(null);
    setReloading(true);
    getConsult(name, defense, sf)
      .then((d) => {
        if (mine !== seq.current) return;
        setData(d);
        // 처음 여는 탭은 서버가 준 것(낮은 구간은 12성 — 2026-12-01). 사용자가 고른 뒤에는 건드리지 않는다
        if (!starPicked.current && d?.default_star != null) setStarRaw(d.default_star);
      })
      .catch((e) => { if (mine === seq.current) setError(e); })
      .finally(() => { if (mine === seq.current) setReloading(false); });
  }, [name, defense, sf]); // eslint-disable-line react-hooks/exhaustive-deps

  // 휴대폰에서는 고르는 줄이 옆으로 밀리는 한 줄이다 — 고른 알약이 화면 밖에 있으면 그 줄만 옆으로 밀어 보이게 한다(페이지는 안 움직인다)
  const panel = useRef(null);
  useEffect(() => {
    for (const row of panel.current?.querySelectorAll(".consult-stars") || []) {
      const on = row.querySelector('[aria-pressed="true"]');
      if (on && (on.offsetLeft < row.scrollLeft || on.offsetLeft + on.offsetWidth > row.scrollLeft + row.clientWidth)) {
        row.scrollLeft = Math.max(0, on.offsetLeft - row.offsetLeft - 40);
      }
    }
  }, [data, star, pot, addi]);
  const all = data?.builds || [];
  const pots = [...new Set(all.map((b) => b.potential || "same"))];
  const mine = pots.includes(pot) ? pot : pots[0];
  const builds = all.filter((b) => (b.potential || "same") === mine);
  const build = builds.find((b) => b.starforce === star) || builds[builds.length - 1];
  // 에디 목표(에픽·유니크·레전드리 2줄): 서버가 세팅마다 '에디까지 얹은 실딜'과 칸별 목표를 준다(additional_options)
  const optOf = (b) => (b?.additional_options || []).find((a) => a.key === addi) || null;
  const opt = optOf(build);
  const deltaOf = (b) => (optOf(b) || b).delta_pct;
  const potGoal = !!build && mine !== "same";
  const goal = potGoal || !!opt;                       // 목표를 골랐다 — 실딜에 그 잠재·에디가 들어 있으니 큐브 비용도 합계에 넣는다
  const cubes = potGoal ? build.cube || [] : [];
  const addis = opt ? opt.slots : [];
  // 목표에서 뺀 칸(체크를 푼 칸): 효율이 나쁜 칸(예: 모자 쿨감 줄을 지키며 2줄 — 800억에 1%p)을 사용자가 가려 뺀다.
  // 합계는 그 칸의 큐브 비용을 정확히 빼고, 실딜은 서버가 준 칸별 몫을 뺀다(곱으로 겹치는 부분만큼 어긋나 '약'으로 적는다)
  const offKey = (slot, kind = "잠재") => `${build?.starforce}/${kind}/${kind === "에디" ? addi : mine}/${slot}`;
  const isOff = (slot, kind) => !!off[offKey(slot, kind)];
  const toggle = (slot, kind) => (e) => setOff((o) => ({ ...o, [offKey(slot, kind)]: !e.target.checked }));
  // 살 템의 에디 목표 비용은 '지금 수준으로 맞추는 에디 비용'(match_parts.에디) 자리에 들어간다 — 더해지는 건 그 차이
  const buyOf = Object.fromEntries((build?.buy || []).map((x) => [x.slot, x]));
  const addiCost = (a) => (a.cost || 0) - (a.kept ? 0 : buyOf[a.slot]?.match_parts?.["에디"]?.cost || 0);
  const dropped = !goal ? [] : [
    // 실딜에서 빼는 몫은 share_pct(서버가 칸별 몫의 합을 전체 상승과 같게 나눈 값 — 무기류 줄은 곱으로 겹친다). 없으면 gain_pct
    ...(potGoal ? build.buy.filter((x) => x.goal && isOff(x.slot)).map((x) => ({ group: x.group, kept: false, ...x.goal, gain_pct: x.goal.share_pct ?? x.goal.gain_pct })) : []),
    ...cubes.filter((x) => isOff(x.slot)).map((x) => ({ ...x, kept: true, gain_pct: x.share_pct ?? x.gain_pct })),
    ...addis.filter((a) => isOff(a.slot, "에디")).map((a) => ({ group: a.group, kept: a.kept, gain_pct: a.share_pct ?? a.gain_pct, cost: addiCost(a) })),
  ];
  const drop = (group, key, kept) => dropped.filter((x) => (!group || x.group === group) && (kept == null || x.kept === kept))
    .reduce((a, x) => a + (x[key] || 0), 0);
  const sum = (xs, f) => xs.reduce((a, x) => a + (f(x) || 0), 0);
  const inGroup = (group) => (x) => !group || x.group === group;
  // 큐브 비용: 살 템(잠재·에디) + 지금 템(잠재·에디) − 뺀 칸
  const buyCubeOf = (group) => (goal ? sum((build.buy || []).filter(inGroup(group)), (x) => x.match_cost)
    + sum(addis.filter((a) => !a.kept).filter(inGroup(group)), addiCost) - drop(group, "cost", false) : 0);
  const keptCubeOf = (group) => (goal ? sum(cubes.filter(inGroup(group)), (x) => x.cost)
    + sum(addis.filter((a) => a.kept).filter(inGroup(group)), addiCost) - drop(group, "cost", true) : 0);
  const buyCube = buyCubeOf(null), keptCube = keptCubeOf(null);
  const cubeAll = buyCube + keptCube;
  const shown = (delta, group) => (dropped.length ? `약 ${pct1(delta - drop(group, "gain_pct"))}` : pct1(delta));
  const eff = (g) => (g ? `${pct1(g.gain_pct)}${g.per_100m ? ` · 100억당 +${(g.per_100m * 100).toFixed(2)}%` : ""}` : "");
  const whole = build ? (opt || build).delta_pct : 0;
  const armorPct = build?.armor ? (opt ? opt.armor_delta_pct : build.armor.delta_pct) : 0;
  const accPct = build?.accessory ? (opt ? opt.accessory_delta_pct : build.accessory.delta_pct) : 0;
  const goalText = [potGoal && `잠재를 ${build.potential_label}로`, opt && `에디를 ${opt.label}로`].filter(Boolean).join(" · ");
  const unknown = build ? build.match_unknown + (potGoal ? build.cube_unknown || 0 : 0) + (opt ? opt.unknown || 0 : 0) : 0;
  const priced = (build?.buy || []).map((x) => parsePrice(prices[x.name] || ""));
  const missing = priced.filter((p) => !p).length;
  const buyTotal = priced.reduce((a, p) => a + (p || 0), 0);
  const total = buyTotal + (build?.raise_cost || 0) + cubeAll;
  // 나눠서 한다면: 장신구만 · 방어구만 · 둘 다. 강화 비용은 서버가 준 평균, 살 템은 넣은 시세만큼만 안다
  const budget = parsePrice(have);
  const part = (group) => {
    const buy = (build?.buy || []).filter((x) => !group || x.group === group);
    const known = buy.map((x) => parsePrice(prices[x.name] || ""));
    const raise = (build?.raise || []).filter((x) => !group || x.group === group).reduce((a, x) => a + x.cost, 0)
      + buyCubeOf(group) + keptCubeOf(group);
    return { buy: buy.length, missing: known.filter((p) => !p).length, cost: raise + known.reduce((a, p) => a + (p || 0), 0), raise };
  };
  const options = build ? [
    build.accessory && { label: "장신구만", text: shown(accPct, "장신구"), ...part("장신구") },
    build.armor && { label: "방어구만", text: shown(armorPct, "방어구"), ...part("방어구") },
    // 무기·보조무기·엠블렘의 잠재·에디는 방어구·장신구 어느 쪽도 아니라 '둘 다'에만 들어간다 — 그렇게 이름에 적는다
    { label: [...cubes, ...addis].some((x) => x.group === "무기") ? "둘 다 + 무기류" : "둘 다", text: shown(whole, null), ...part(null) },
  ].filter((o) => o && (o.buy > 0 || o.raise > 0)) : [];
  // 가진 메소로 어디까지(2026-11-26): 강화·살 템(넣은 시세)은 먼저 들어가고, 남는 메소로 목표 칸(잠재·에디)을 100억당 효율 높은 순으로 채운다.
  // 쓰는 값은 서버가 준 칸별 몫·큐브 평균뿐이다(새 숫자를 만들지 않는다). 칸 체크와 같은 근사라 실딜은 '약'
  const units = !goal ? [] : [
    ...(potGoal ? build.buy.filter((x) => x.goal).map((x) => ({ slot: x.slot, kind: "잠재", name: x.name, cost: x.goal.cost, gain: x.goal.gain_pct, share: x.goal.share_pct ?? x.goal.gain_pct })) : []),
    ...cubes.map((x) => ({ slot: x.slot, kind: "잠재", name: x.name, cost: x.cost, gain: x.gain_pct, share: x.share_pct ?? x.gain_pct })),
    ...addis.map((x) => ({ slot: x.slot, kind: "에디", name: x.name, cost: addiCost(x), gain: x.gain_pct, share: x.share_pct ?? x.gain_pct })),
  ].filter((u) => u.cost > 0 && u.gain > 0);
  const fit = (() => {
    if (!budget || !units.length) return null;
    const on = (u) => !isOff(u.slot, u.kind);
    const base = total - sum(units.filter(on), (u) => u.cost);          // 목표 칸을 다 뺀 합계(강화 + 넣은 시세 + 그 밖의 큐브)
    if (base > budget) return { short: base - budget, base };
    let left = budget - base;
    const keep = [];
    for (const u of [...units].sort((a, b) => b.gain / b.cost - a.gain / a.cost)) {
      if (u.cost <= left) { keep.push(u); left -= u.cost; }
    }
    const gain = whole - sum(units.filter((u) => !keep.includes(u)), (u) => u.share);
    return { keep, spent: sum(keep, (u) => u.cost), gain, left };
  })();
  const applyFit = () => setOff((o) => {
    const next = { ...o };
    for (const u of units) next[offKey(u.slot, u.kind)] = !fit.keep.includes(u);
    return next;
  });
  // 추천 조합(섞은 목표 + 성까지 같이): 가진 메소 전체를 서버에 보내면, 성마다 강화 평균과 넣은 시세를 빼고 남는 메소로
  // 칸마다 잠재·에디 목표를 따로 고른 조합을 정확히 재서 가장 많이 오르는 성을 돌려준다
  const [bestRaw, setBest] = useState(null);
  // 살 템 시세를 안 넣었으면 값이 다 매겨진 답('지금 템 그대로')을 추천으로 삼는다(2026-12-01 사용자 결정: "값이 다 매겨진 값(안 사는 쪽)으로").
  // 서버가 고른 갈아타기 답은 살 템 값이 빠진 숫자라 큰 숫자로 두지 않고, 아래에 '시세를 넣으면'으로 따로 적는다(swap_alt)
  const swapBuild = bestRaw?.best ? all.find((b) => (b.potential || "same") === "same" && b.starforce === bestRaw.best) : null;
  const swapUnpriced = swapBuild ? swapBuild.buy.filter((x) => !parsePrice(prices[x.name] || "")).length : 0;
  const best = bestRaw && bestRaw.best && bestRaw.stay && swapUnpriced > 0
    ? { ...bestRaw, best: 0, mix: bestRaw.stay, swap_alt: { star: bestRaw.best, delta_pct: bestRaw.mix.delta_pct, unpriced: swapUnpriced } }
    : bestRaw;
  const bestSeq = useRef(0);
  useEffect(() => {
    if (!build || !budget) { setBest(null); return undefined; }
    const mine = ++bestSeq.current;
    const t = setTimeout(() => {
      getConsultBest(name, defense, budget, buyTotal, sf, fragMan, erdaHave)
        .then((d) => { if (mine === bestSeq.current) setBest(d); })
        .catch(() => { if (mine === bestSeq.current) setBest(null); });
    }, 400);                                                   // 메소를 치는 동안 매 글자마다 부르지 않는다
    return () => clearTimeout(t);
  }, [name, defense, !!build, budget, buyTotal, sf, fragMan, erdaHave]); // eslint-disable-line react-hooks/exhaustive-deps
  const mixed = best?.mix || null;
  useEffect(() => {
    onBest?.(mixed && best ? { budget: best.total, star: best.best, delta_pct: mixed.delta_pct } : null);
  }, [mixed, best]); // eslint-disable-line react-hooks/exhaustive-deps
  const bestRow = best?.stars?.find((x) => x.starforce === best.best);
  const cheapest = best?.stars?.reduce((a, x) => (!a || x.short < a.short ? x : a), null);
  const [mixOpen, setMixOpen] = useState(false);
  const [starsOpen, setStarsOpen] = useState(false);
  const [planOpen, setPlanOpen] = useState(false);
  // 할 일 순서(2026-11-26): 추천 조합을 실제로 하는 순서 — 살 템(경매장에서 찾을 것) → 강화 → 큐브. 고른 성의 '지금 그대로' 세팅에서 꺼낸다
  // 큐브 칸을 칸별로 묶는다 — 칸 순서는 그 칸에서 가장 효율이 좋은 목표 순(picks가 이미 효율 순), 칸 안에서는 잠재 먼저
  const cubeSlots = [];
  const symPicks = (best?.mix?.picks || []).filter((x) => x.kind === "심볼");   // 심볼은 큐브와 따로 적는다(2026-11-27)
  const symCost = symPicks.reduce((a, x) => a + x.cost, 0);
  const hexPicks = (best?.mix?.picks || []).filter((x) => x.kind === "헥사");  // HEXA 코어도 따로(2026-11-27)
  const hexCoreCost = hexPicks.reduce((a, x) => a + x.cost, 0);
  const statPicks = (best?.mix?.picks || []).filter((x) => x.kind === "헥사스탯");  // HEXA 스탯 코어(확률이라 평균값)
  const hexStatCost = statPicks.reduce((a, x) => a + x.cost, 0);
  const typePicks = (best?.mix?.picks || []).filter((x) => x.kind === "헥사종류");  // HEXA 스탯 종류 바꾸기(레벨 그대로, 코어당 1억)
  const hexTypeCost = typePicks.reduce((a, x) => a + x.cost, 0);
  const hexCost = hexCoreCost + hexStatCost + hexTypeCost;
  const cubeCost = (best?.mix?.cost || 0) - symCost - hexCost;
  for (const x of (best?.mix?.picks || []).filter((p) => p.kind !== "심볼" && p.kind !== "헥사" && p.kind !== "헥사스탯" && p.kind !== "헥사종류")) {
    const row = cubeSlots.find(([s]) => s === x.slot);
    if (row) row[1].push(x); else cubeSlots.push([x.slot, [x]]);
  }
  for (const [, xs] of cubeSlots) xs.sort((a, b) => (a.kind === "잠재" ? 0 : 1) - (b.kind === "잠재" ? 0 : 1));
  // 메소 배분 막대(2026-11-27 디자인): 가진 메소가 강화·살 템·큐브·심볼에 얼마씩 가는지, 남는 메소까지 한눈에
  const spend = mixed && bestRow ? [
    { key: "raise", label: "강화", cost: bestRow.raise_cost || 0 },
    { key: "buy", label: "살 템", cost: best.best === 0 ? 0 : buyTotal },
    { key: "cube", label: (mixed.picks || []).some((x) => x.kind === "추옵") ? "큐브·추옵" : "큐브", cost: cubeCost },
    { key: "symbol", label: "심볼", cost: symCost },
    { key: "hexa", label: "헥사", cost: hexCost },
    { key: "left", label: "남는 메소", cost: Math.max(0, budget - (bestRow.raise_cost || 0) - (best.best === 0 ? 0 : buyTotal) - (mixed.cost || 0)) },
  ].filter((x) => x.cost >= 1e8) : [];
  // 0성 = '지금 템 그대로'(2026-11-29): 템을 바꾸지도 강화하지도 않고 큐브·심볼·헥사만 — 메소가 적어 갈아타면 오히려 약해질 때 고른다
  const stay = best?.best === 0;
  const starName = stay ? "지금 템 그대로" : `${best?.best}성`;
  const planBuild = stay ? { buy: [], raise: [] }
    : best?.best != null ? all.find((b) => (b.potential || "same") === "same" && b.starforce === best.best) : null;
  const verdict = (o) => {
    if (!budget) return o.missing ? `${goal ? "강화·큐브" : "강화"} ${formatMeso(o.raise) || "0"} + 살 템 ${o.missing}개 시세` : formatMeso(o.cost);
    if (o.cost > budget) return `${formatMeso(o.cost - budget)} 모자라요${o.missing ? `(시세를 안 넣은 템 ${o.missing}개 빼고도)` : ""}`;
    if (o.missing) return `살 템 ${o.missing}개에 ${formatMeso(budget - o.cost)}까지 쓸 수 있어요`;
    return `돼요 · ${formatMeso(budget - o.cost)} 남아요`;
  };

  return (
    <section className="panel consult-panel" aria-label="목표 세팅 컨설팅" ref={panel}>
      <PanelHead title="목표 세팅 컨설팅" icon="trend"
                 subtitle="메소를 모아 한 번에 갈아탄다면 — 방어구·장신구를 통째로 바꾼 세팅의 보스 실딜이에요(세트 효과 포함)." />
      {error && <p role="alert" className="inline-error"><strong>{error.message}</strong></p>}
      {!data && !error && <RowsSkeleton rows={4} />}
      {data && builds.length === 0 && (
        <EmptyState icon="trend" title="계산할 세팅을 찾지 못했어요">바꿔 볼 방어구·장신구 칸이 없어요.</EmptyState>
      )}
      {build && (
        <>
          {/* 결론이 먼저(2026-11-26: 에디 줄이 늘어 휴대폰에서 결론이 첫 화면 밖으로 밀렸다 — 고르는 줄은 그 아래) */}
          {/* 가진 메소를 넣으면 결론은 추천 조합(고른 성 · 잠재 없는 매물 + 큐브 — 진짜로 할 수 있는 것)이고, 탭 결론은 비교용으로 내린다(2026-11-27) */}
          {mixed && bestRow ? (
            <p className="consult-headline">
              {/* 최상위 캐릭터에게 30억은 쓸 곳이 없다(2026-11-29 점검: 랭커 4명) — '+0.0%' 대신 그렇다고 적는다 */}
              <span>{stay && !mixed.picks.length ? `${formatMeso(budget)}으로는 지금 올릴 수 있는 것이 없어요 — 가장 싼 것도 이보다 비싸요` : `${formatMeso(budget)}이면 ${stay ? "지금 템을 그대로 쓰는" : `${best.best}성`} 추천 조합으로 보스 실딜`}</span>
              {!(stay && !mixed.picks.length) && <strong className="consult-gain num">{pct1(mixed.delta_pct)}</strong>}
              <span className="muted small">
                {/* 같은 성끼리 비교한다(2026-11-27 운영: 추천은 21성인데 비교가 22성 탭이라 엇갈렸다) */}
                {stay ? (best.swap_alt ? "값이 다 매겨진 답이에요 — 템을 사지 않고 지금 템에만 쓴 값" : "템을 사서 갈아타면 이 메소로는 이보다 덜 올라요(살 템은 잠재·에디 없는 매물 기준)")
                  : `비교: ${best.best}성 탭 결론 ${pct1(mixed.with_current_delta_pct ?? whole)}(살 템에 지금 수준 잠재가 붙은 매물, 큐브 전)`}
              </span>
            </p>
          ) : (
            <p className="consult-headline">
              <span>{build.starforce}성{potGoal ? ` · 잠재 ${build.potential_label}` : ""}{opt ? ` · 에디 ${opt.label}` : ""} 세팅으로 갈아타면 보스 실딜</span>
              <strong className="consult-gain num">{shown(whole, null)}</strong>
              <span className="muted small">
                {[build.armor && `방어구 ${build.armor.label} ${pct1(armorPct)}`,
                  build.accessory && `장신구 ${build.accessory.label} ${pct1(accPct)}`,
                  build.buy.length > 0 && "살 템은 지금 수준 잠재가 붙은 매물 기준"].filter(Boolean).join(" · ")}
              </span>
            </p>
          )}
          <div className="consult-stars" role="group" aria-label="목표 스타포스">
            {builds.map((b) => (
              <button key={b.starforce} type="button" aria-pressed={b.starforce === build.starforce}
                      className={b.starforce === build.starforce ? "pill is-on" : "pill"} onClick={() => setStar(b.starforce)}>
                {b.starforce}성 <strong className="num">{pct1(deltaOf(b))}</strong>
              </button>
            ))}
          </div>
          {pots.length > 1 && (
            <div className="consult-stars consult-pots" role="group" aria-label="잠재 목표">
              <span className="muted small">잠재</span>
              {pots.map((k) => {
                const b = all.find((x) => (x.potential || "same") === k && x.starforce === build.starforce);
                return (
                  <button key={k} type="button" aria-pressed={k === mine} className={k === mine ? "pill is-on" : "pill"}
                          onClick={() => setPot(k)}>
                    {b?.potential_label || k}{b ? <> <strong className="num">{pct1(deltaOf(b))}</strong></> : null}
                  </button>
                );
              })}
            </div>
          )}
          {(build.additional_options || []).length > 0 && (
            <div className="consult-stars consult-pots" role="group" aria-label="에디 목표">
              <span className="muted small">에디</span>
              <button type="button" aria-pressed={!opt} className={!opt ? "pill is-on" : "pill"} onClick={() => setAddi("same")}>
                지금 그대로 <strong className="num">{pct1(build.delta_pct)}</strong>
              </button>
              {build.additional_options.map((a) => (
                <button key={a.key} type="button" aria-pressed={opt?.key === a.key} className={opt?.key === a.key ? "pill is-on" : "pill"}
                        onClick={() => setAddi(a.key)}>
                  {a.label} <strong className="num">{pct1(a.delta_pct)}</strong>
                </button>
              ))}
            </div>
          )}

          {/* 가진 메소는 처음 온 사람도 보이게 펼침 버튼 옆에 늘 둔다(전에는 접힌 목록 안에 있었다 — 2026-11-27) */}
          <div className="consult-actions">
            {!linked && (
            <div className="consult-budget">
              <label htmlFor="consult-have">가진 메소</label>
              <input id="consult-have" aria-label="컨설팅에 쓸 메소" inputMode="text" autoComplete="off" placeholder="예: 3000억" value={have}
                     onChange={(e) => setHave(e.target.value)} />
              {/* 읽지 못한 값은 그렇다고 말한다(2026-11-27: "3000억원"처럼 넣으면 아무 반응이 없었다) */}
              {have.trim() && !budget
                ? <span className="small consult-have-bad" role="alert">읽지 못했어요 — "3000억", "1조 2000억", "450억 5000만"처럼 적어 주세요</span>
                : budget ? <span className="muted small">이 메소로 가장 많이 오르는 조합을 골랐어요</span>
                  /* 메소를 넣기 전에는 가장 비싼 답(22성 갈아타기)만 크게 보였다(2026-12-01 화면 평가 1회차) — 한 번 눌러 '내 메소로는?'을 바로 보게 */
                  : <span className="budget-quick consult-quick" aria-label="자주 쓰는 금액">
                      <span className="muted small">내 메소로는?</span>
                      {CONSULT_QUICK.map((q) => <button key={q} type="button" className="pill" onClick={() => setHave(q)}>{q}</button>)}
                    </span>}
            </div>
            )}
            <button type="button" className="ghost more-ranks" aria-expanded={open} onClick={() => setOpen(!open)}>
              {open ? "접기" : `살 템 ${build.buy.length}개 · 강화할 템 ${build.raise.length}개${cubes.length ? ` · 잠재 올릴 템 ${cubes.length}개` : ""}${addis.length ? ` · 에디 올릴 템 ${addis.length}개` : ""} 보기`}
            </button>
          </div>
          {best && !mixed && cheapest && (
            <p className="consult-fit"><strong>강화{buyTotal ? "·살 템" : ""}만으로 {cheapest.short_text} 모자라요</strong>
              <span className="muted small"> — 가장 싼 {cheapest.starforce}성 강화(평균 {cheapest.raise_cost_text})도 아직 어려워요.</span></p>
          )}
          {mixed && bestRow && (
            <div className="consult-fit consult-mix" aria-label="추천 조합">
              <p>
                <span className="muted small">추천 조합 · </span>
                {formatMeso(budget)}이면 <strong>{stay ? "지금 템을 그대로 쓰는 쪽" : starName}</strong>이 가장 많이 올라요 — {bestRow.raise_cost ? `강화 ${bestRow.raise_cost_text}` : stay ? "템을 사거나 강화하지 않고" : "강화 없이"}{buyTotal && !stay ? ` + 살 템 ${formatMeso(buyTotal)}` : ""} + 큐브{symCost ? "·심볼" : ""}{hexCost ? "·헥사" : ""} <strong>{mixed.cost_text || "0"}</strong>,
                보스 실딜 <strong className="num consult-mix-gain">{pct1(mixed.delta_pct)}</strong>
                {mixed.main_stat > 0 && <span className="muted small main-stat-eq" title="보스 실딜이 그만큼 오르는 것과 같은 효과를 내는 최종 주스탯 증가량이에요. 환산주스탯 사이트의 값과는 계산 방법이 달라 같은 숫자가 아니에요."> (주스탯으로 치면 약 +{Math.round(mixed.main_stat).toLocaleString()})</span>}
                {" "}<HwansanEq name={name} gainPct={mixed.delta_pct} />
                {!stay && best.best !== build.starforce && <> <button type="button" className="ghost small" onClick={() => setStar(best.best)}>{best.best}성 세팅 보기</button></>}
              </p>
              {/* 갈아타는 답은 살 템 값이 빠져 있어 큰 숫자로 두지 않는다(2026-12-01 사용자 결정) — 얼마까지 오르는지와 무엇이 빠졌는지만 적는다 */}
              {best.swap_alt && (
                <p className="small consult-unpriced" role="note">
                  템을 사서 <strong>{best.swap_alt.star}성</strong>으로 갈아타면 보스 실딜 <strong className="num">{pct1(best.swap_alt.delta_pct)}</strong>까지 올라요 —
                  다만 <strong>살 템 {best.swap_alt.unpriced}개 값이 이 {formatMeso(budget)}에 들어 있지 않아요.</strong>
                  <span className="muted"> 아래 목록에 시세를 넣으면 그 값을 빼고 다시 골라요.</span>
                  {best.swap_alt.star !== build.starforce && <> <button type="button" className="ghost small" onClick={() => setStar(best.swap_alt.star)}>{best.swap_alt.star}성 세팅 보기</button></>}
                </p>
              )}
              {spend.length > 0 && (
                <div className="consult-spend" aria-label="메소 배분">
                  <div className="consult-spend-bar" aria-hidden="true">
                    {spend.map((x) => <span key={x.key} className={`seg seg-${x.key}`} style={{ flexGrow: x.cost }} />)}
                  </div>
                  <ul className="consult-spend-legend">
                    {spend.map((x) => (
                      <li key={x.key}><span className={`dot seg-${x.key}`} aria-hidden="true" />{x.label} <strong className="num">{formatMeso(Math.round(x.cost / 1e8) * 1e8)}</strong></li>
                    ))}
                  </ul>
                </div>
              )}
              {/* 솔 에르다는 메소로 못 산다 — 결과 숫자가 그 개수를 전제로 한다는 것을 숫자 가까이에 적는다(2026-11-27: 코어를 여러 레벨 올리면 수백 개) */}
              {hexPicks.length > 0 && erdaHave == null && (
                <p className="small consult-erda-note">이 값은 <strong>솔 에르다 {hexPicks.reduce((a, x) => a + x.erda, 0).toLocaleString()}개</strong>가 있을 때예요. 솔 에르다는 메소로 살 수 없어요 — {erdaLinked ? '위 "솔 에르다"' : '아래 "가진 솔 에르다"'}에 개수를 넣으면 그 안에서만 골라요.</p>
              )}
              {erdaHave != null && (
                <p className="small consult-erda-note">가진 솔 에르다 <strong>{erdaHave.toLocaleString()}개</strong> 안에서 골랐어요{hexPicks.length ? ` — ${hexPicks.reduce((a, x) => a + x.erda, 0).toLocaleString()}개를 써요` : " — 이 개수로 올릴 수 있는 HEXA 코어가 없어요"}.</p>
              )}
              <p className="consult-mix-buttons">
                <button type="button" className="ghost small" aria-expanded={starsOpen} onClick={() => setStarsOpen(!starsOpen)}>
                  {starsOpen ? "성별 비교 접기" : "성별 비교"}</button>
                {mixed.picks.length > 0 && <button type="button" className="ghost small" aria-expanded={mixOpen} onClick={() => setMixOpen(!mixOpen)}>
                  {mixOpen ? "접기" : `칸별 목표 ${mixed.picks.length}개 보기`}</button>}
                {planBuild && <button type="button" className="ghost small" aria-expanded={planOpen} onClick={() => setPlanOpen(!planOpen)}>
                  {planOpen ? "할 일 접기" : "할 일 순서로 보기"}</button>}
                <label className="consult-frag muted small">솔 에르다 조각 1개
                  <input aria-label="솔 에르다 조각 1개 값(만 메소)" inputMode="numeric" autoComplete="off" value={frag}
                         onChange={(e) => setFrag(e.target.value.replace(/[^0-9.]/g, ""))} />만 메소
                </label>
                {!erdaLinked && <label className="consult-frag consult-erda muted small">가진 솔 에르다
                  <input aria-label="가진 솔 에르다 개수" inputMode="numeric" autoComplete="off" placeholder="모름" value={erdaText}
                         onChange={(e) => setErda(e.target.value.replace(/[^0-9]/g, ""))} />개
                </label>}
              </p>
              {best.hexa && best.hexa !== "ok" && (
                <p className="muted small">{best.hexa === "off" ? "조각 값이 0이라 HEXA 코어는 넣지 않았어요."
                  : best.hexa === "no_cores" ? "HEXA 코어 정보가 없어 헥사는 넣지 않았어요."
                    : "이 직업은 스킬 딜 지분 자료가 아직 없어 HEXA 코어를 넣지 못했어요(연무장 기록이 있는 캐릭터는 그 기록으로 계산해요)."}</p>
              )}
              {best.hexa_unopened?.length > 0 && (
                <p className="small consult-erda-note" role="note">아직 열지 않은 HEXA 코어 <strong>{best.hexa_unopened.length}개</strong>({best.hexa_unopened.slice(0, 3).join(", ")}{best.hexa_unopened.length > 3 ? " 등" : ""})는 추천에 넣지 못했어요 — 여는 값은 계산할 자료가 없어요. 주력 스킬 코어라면 여는 것이 먼저일 수 있어요.</p>
              )}
              {starsOpen && (
                <table className="consult-options" aria-label="성별 비교">
                  <thead><tr><th>성</th><th className="num">강화 평균 · 큐브</th><th className="num">보스 실딜</th></tr></thead>
                  <tbody>
                    {best.stars.map((x) => (
                      <tr key={x.starforce} className={x.starforce === best.best ? "is-ok" : ""}>
                        <td>{x.starforce === 0 ? "지금 템 그대로" : `${x.starforce}성`}</td>
                        <td className="num">{x.raise_cost ? x.raise_cost_text : "강화 없음"}<span className="muted small">{x.delta_pct == null ? "—" : `+ 큐브 ${x.cost_text}`}</span></td>
                        <td className="num">{x.delta_pct == null ? <span className="muted">{x.short_text} 모자라요</span> : (
                          <span className="consult-starbar"><span className="track" aria-hidden="true"><span className="fill" style={{ width: `${Math.max(2, Math.min(100, (x.delta_pct / (mixed.delta_pct || 1)) * 100))}%` }} /></span><strong>{pct1(x.delta_pct)}</strong></span>)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
              <details className="consult-how"><summary className="muted small">어떻게 계산했나요</summary>
              <p className="muted small">성마다 강화 평균{buyTotal ? "과 넣은 시세(성마다 같게)" : ""}를 먼저 빼고, 남는 메소로 칸마다 잠재·에디 목표를 따로 골라 가장 많이 오르는 조합이에요(위 탭과 따로).
                실딜은 고른 줄을 실제로 낀 세팅으로 잰 값이고, 살 템은 잠재·에디 없는 매물을 사서 큐브로 맞춘다고 봤어요
                {mixed.with_current_delta_pct != null ? `(지금 템 수준 잠재가 이미 붙은 매물을 사면 큐브 전에 ${pct1(mixed.with_current_delta_pct)}부터 시작해요)` : ""}.
                {missing > 0 ? ` 시세를 안 넣은 살 템 ${missing}개는 계산에 없어요.` : ""}
                {mixed.flame_assumed != null ? ` 살 템의 추옵도 메소 재설정으로 지금 템 수준을 맞추는 비용을 넣었어요${mixed.flame_assumed > 0 ? ` — 다만 ${mixed.flame_assumed}개는 비용을 잴 수 없어 지금 템 수준이 붙어 있다고 봤어요` : ""}.` : ""}</p>
              </details>
              {planOpen && planBuild && (
                <ol className="consult-plan" aria-label="할 일 순서">
                  {planBuild.buy.length > 0 && (
                    <li><strong>경매장에서 살 템 {planBuild.buy.length}개</strong> <span className="muted small">— {best.best}성 이상, 잠재·에디 없는 매물 기준이에요(필요한 잠재·에디는 아래 큐브 칸에 들어 있어요)</span>
                      <span className="consult-plan-items">{planBuild.buy.map((x, i) => (
                        <span key={x.slot}>{i ? " · " : ""}<ItemIcon src={iconOf(icons, x.name)} size={20} />{x.name}{prices[x.name] ? ` (${prices[x.name]})` : ""}
                          {/* 화면 공유 평가는 PC에서만 열린다 — 휴대폰에서는 눌러도 아무 일이 없어(2026-11-27 운영 휴대폰 확인) 버튼을 숨긴다 */}
                              {onEvaluate && <button type="button" className="link-button pc-only-inline" aria-label={`${x.name} 경매장에서 찾기`}
                                                 onClick={() => onEvaluate({
                                                   slot: x.slot, item: x.name, kind: "스타포스", grade: `${best.best}성 이상`, target: [], star: best.best,
                                                   // 그 매물 값을 더하면 계획 합계가 얼마인지 화면 공유 쪽에서 바로 보여 주려고: 이 템 시세를 뺀 나머지 계획 비용
                                                   plan: { cost: (bestRow.raise_cost || 0) + (mixed.cost || 0) + buyTotal - (parsePrice(prices[x.name] || "") || 0),
                                                           gain: mixed.delta_pct, missing: planBuild.buy.filter((y) => y.name !== x.name && !parsePrice(prices[y.name] || "")).length },
                                                 })}>찾기</button>}
                        </span>))}</span></li>
                  )}
                  {planBuild.raise.length > 0 && (
                    <li><strong>강화 {planBuild.raise.length}개</strong> <span className="muted small">— 평균 {planBuild.raise_cost_text}</span>
                      <span className="consult-plan-items">{lines(planBuild.raise.map((x) => `${x.name || x.slot} ${x.from_star}→${x.starforce}성`))}</span></li>
                  )}
                  {cubeSlots.length > 0 && (
                    <li><strong>{(best?.mix?.picks || []).some((x) => x.kind === "추옵") ? "큐브·추옵" : "큐브"} {cubeSlots.length}칸</strong> <span className="muted small">— 평균 {formatMeso(cubeCost)}, 효율 높은 칸부터</span>
                      {/* 칸별로 묶는다(2026-11-26 운영: 잠재·에디가 따로 30줄로 나와 읽기 어려웠다) */}
                      <span className="consult-plan-items">{lines(cubeSlots.map(([slot, xs]) => `${xs[0]?.name || slot} ${xs.map((x) => `${x.kind} ${x.label}`).join(" + ")}`))}</span></li>
                  )}
                  {symPicks.length > 0 && (
                    <li><strong>심볼 {symPicks.length}개</strong> <span className="muted small">— 강화 메소 {formatMeso(symCost)}, 지금 모은 심볼로 할 수 있는 만큼만</span>
                      <span className="consult-plan-items">{lines(symPicks.map((x) => `${x.name.replace(/^.*?: /, "")} ${x.label}${x.remaining_symbols ? ` (심볼 ${x.remaining_symbols}개 더${x.days ? `, 약 ${x.days}일` : ""})` : ""}`))}</span></li>
                  )}
                  {hexPicks.length > 0 && (
                    <li><strong>HEXA 코어 {hexPicks.length}개</strong> <span className="muted small">— 조각 {hexPicks.reduce((a, x) => a + x.fragments, 0).toLocaleString()}개 × {fragMan.toLocaleString()}만 = {formatMeso(hexCoreCost)}, 솔 에르다 {hexPicks.reduce((a, x) => a + x.erda, 0)}개도 필요해요(거래 불가 — 모자라면 그만큼 못 올려요) · {mixed.hexa_source}</span>
                      <span className="consult-plan-items">{lines(hexPicks.map((x) => `${x.name} ${x.label}`))}</span></li>
                  )}
                  {statPicks.length > 0 && (
                    <li><strong>HEXA 스탯 {statPicks.length}개</strong> <span className="muted small">— 조각 평균 {Math.round(statPicks.reduce((a, x) => a + x.fragments, 0)).toLocaleString()}개 × {fragMan.toLocaleString()}만{statPicks.some((x) => x.reset_meso) ? " + 초기화 메소" : ""} = {formatMeso(hexStatCost)}. 확률이라 조각 개수와 실딜 모두 평균이에요</span>
                      <span className="consult-plan-items">{lines(statPicks.map((x) => x.label))}</span></li>
                  )}
                  {typePicks.map((x) => (
                    <li key="hexa-type"><strong>HEXA 스탯 종류 바꾸기</strong> <span className="muted small">— 코어 {x.cores}개 × 1억 = {formatMeso(x.cost)}, 보스 실딜 {pct1(x.gain_pct)}쯤. 레벨은 그대로고 종류만 바꿔요(방무는 스킬별 방무를 넣어 쟀어요)
                      {x.now_pct != null && <> <b>이 조합대로 템을 다 맞춘 뒤 기준이에요.</b> {x.now_pct < 0.1
                        ? <>지금 템 그대로면 오르지 않아서({x.now_pct >= 0 ? "+" : "−"}{Math.abs(x.now_pct).toFixed(2)}%) 지금 배치가 맞아요. 템을 맞춘 다음 마지막에 바꾸세요</>
                        : x.now_pct >= x.gain_pct * 0.7
                          ? <>지금 템 그대로여도 +{x.now_pct.toFixed(2)}% 올라서 먼저 바꿔도 돼요</>
                          : <>지금 템 그대로면 +{x.now_pct.toFixed(2)}%뿐이라 템을 맞춘 다음 마지막에 바꾸세요(종류끼리 차이가 작아 다른 계산기와 순위가 다를 수 있어요)</>}</>}</span>
                      <span className="consult-plan-items">{lines(x.label.split(" / "))}</span></li>
                  ))}
                  <li><strong>보스 실딜 {pct1(mixed.delta_pct)}</strong>
                    <span className="muted small"> — 강화 {bestRow.raise_cost ? bestRow.raise_cost_text : "없음"}{buyTotal && !stay ? ` + 살 템 ${formatMeso(buyTotal)}` : ""} + 큐브{symCost ? "·심볼" : ""}{hexCost ? "·헥사" : ""} {mixed.cost_text || "0"}{missing > 0 && !stay ? ` + 시세를 안 넣은 살 템 ${missing}개` : ""}</span></li>
                </ol>
              )}
              {mixOpen && (
                <table className="consult-options" aria-label="추천 조합 칸별 목표">
                  <thead><tr><th>칸</th><th>목표</th><th className="num">몫 · 큐브 평균</th></tr></thead>
                  <tbody>
                    {mixed.picks.map((x) => (
                      <tr key={`${x.slot}/${x.kind}`}>
                        <td>{x.slot} <span className="muted small">{x.name}</span></td>
                        <td>{x.kind} {x.label} <span className="muted small">{x.target.join(" · ")}</span></td>
                        <td className="num"><strong>{pct1(x.gain_pct)}</strong><span className="muted small">{x.cost_text}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
          {open && options.length > 0 && (
            <>
              <fieldset className="events consult-events">
                <legend className="muted small">강화 비용에 넣을 스타포스 이벤트 {reloading ? "— 다시 계산 중…" : data?.events_label && data.events_label !== "이벤트 없음" ? `— ${data.events_label}` : "— 없음"}</legend>
                {[["discount30", "30% 할인"], ["destroy_down30", "21성 이하 파괴 30% 감소"], ["guarantee_5_10_15", "5·10·15성 100%"]].map(([k, label]) => (
                  <label key={k} className="chip"><input type="checkbox" checked={!!ev[k]} onChange={() => setEv((e) => ({ ...e, [k]: !e[k] }))} /> {label}</label>
                ))}
                <button type="button" className="ghost small" aria-pressed={shining}
                        onClick={() => setEv((e) => ({ ...e, ...Object.fromEntries(SHINING.map((k) => [k, !shining])) }))}>샤이닝 스타포스{shining ? " ✓" : ""}</button>
              </fieldset>
              {fit && (
                <div className="consult-fit" aria-label="가진 메소로 고른 칸">
                  {fit.short ? (
                    <p><strong>강화{buyTotal ? "·살 템" : ""}만으로 {formatMeso(fit.short)} 모자라요</strong> <span className="muted small">— 목표 칸을 넣을 메소가 남지 않아요.</span></p>
                  ) : (
                    <>
                      <p>
                        <span className="muted small">고른 목표 안에서 · </span>{formatMeso(budget)}이면 목표 칸 <strong>{fit.keep.length}/{units.length}개</strong>까지(큐브 평균 {formatMeso(fit.spent) || "0"}) —
                        보스 실딜 <strong className="num">{fit.keep.length < units.length ? `약 ${pct1(fit.gain)}` : pct1(whole)}</strong>
                        {fit.keep.length < units.length && (units.every((u) => isOff(u.slot, u.kind) === !fit.keep.includes(u))
                          ? <span className="muted small"> · 아래 체크가 이대로예요</span>
                          : <> <button type="button" className="ghost small" onClick={applyFit}>이대로 체크하기</button></>)}
                      </p>
                      <p className="muted small">강화{buyTotal ? "와 넣은 시세" : ""}를 먼저 빼고, 남는 메소로 100억당 효율 높은 칸부터 넣었어요.
                        {missing > 0 ? ` 시세를 안 넣은 살 템 ${missing}개는 계산에 없어요.` : ""}{fit.keep.length < units.length ? " 실딜은 칸별 몫으로 계산해 '약'이에요." : ""}</p>
                    </>
                  )}
                </div>
              )}
              <table className="consult-options" aria-label="나눠서 한다면">
                <thead><tr><th>나눠서 한다면</th><th className="num">보스 실딜</th><th>{budget ? `${formatMeso(budget)}으로` : "필요한 메소"}</th></tr></thead>
                <tbody>
                  {options.map((o) => (
                    <tr key={o.label} className={budget && o.cost <= budget && !o.missing ? "is-ok" : ""}>
                      <td>{o.label}</td><td className="num"><strong>{o.text}</strong></td><td>{verdict(o)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
          {open && build.buy.length > 0 && (
            <>
              <h4 className="consult-sub">살 템 {build.buy.length}개 <span className="muted small">— 시세를 넣으면 합계가 나와요(예: 30억)</span></h4>
              <ul className="consult-list" aria-label="살 템">
                {build.buy.map((x) => (
                  <li key={x.slot}>
                    <span className="consult-slot muted small">{x.slot}</span>
                    <span className="consult-name"><strong><WithIcon icons={[iconOf(icons, x.name)]}>{x.name}</WithIcon></strong> <span className="muted small">{x.starforce}성{x.set ? ` · ${SHORT(x.set)}` : ""}</span>
                      {/* 잠재·에디를 지금 그 자리 템 수준으로 큐브로 처음부터 맞추는 평균(위쪽 한계) — 잠재 붙은 매물을 사면 덜 든다 */}
                      <span className="consult-match muted small">
                        {x.goal ? (
                          <label className="consult-pick">
                            <input type="checkbox" aria-label={`${x.name} 잠재 목표 넣기`} checked={!isOff(x.slot)} onChange={toggle(x.slot)} />
                            <span className={isOff(x.slot) ? "is-off" : ""}>잠재를 목표로 <strong className="num">{eff(x.goal)}</strong>{x.goal.cost_text ? ` · 큐브 평균 ${x.goal.cost_text}` : ""}</span>
                          </label>
                        ) : null}
                        {x.target ? `목표 잠재 ${x.target.join(" · ")}` : ""}
                        {addis.some((a) => a.slot === x.slot && !isOff(a.slot, "에디"))
                          ? (x.target ? "" : x.match_parts?.["잠재"]?.cost ? `잠재를 지금 수준으로 맞추면 평균 +${x.match_parts["잠재"].text}` : "")
                          : `${x.target ? " — " : ""}${x.match_cost == null ? "잠재 맞추는 비용은 계산하지 못했어요" : x.match_cost === 0 ? "맞출 잠재 없음"
                            : x.target ? `에디(지금 수준)까지 합치면 평균 ${x.match_text}` : `잠재·에디까지 맞추면 평균 +${x.match_text}`}`}
                      </span>
                      {/* 참고 시세(2026-11-27): 화면 공유로 읽은 관측 매물 — 잠재가 붙은 값이라 잠재 없는 매물보다 비쌀 수 있다 */}
                      {x.observed && (
                        <span className="consult-match muted small" aria-label={`${x.name} 관측 시세`}>
                          관측 매물 {x.observed.count}건 · 최저 {x.observed.min_text}({x.observed.min_star}성){x.observed.count > 2 ? ` · 가운데 ${x.observed.median_text}` : ""} · 마지막 {x.observed.latest_day}
                          {!prices[x.name] && <> <button type="button" className="link-button" onClick={() => setPrices((p) => ({ ...p, [x.name]: x.observed.min_text }))}>최저가 넣기</button></>}
                        </span>
                      )}
                    </span>
                    <input aria-label={`${x.name} 시세`} inputMode="text" autoComplete="off" placeholder="시세" value={prices[x.name] || ""}
                           onChange={(e) => setPrices((p) => ({ ...p, [x.name]: e.target.value }))} />
                  </li>
                ))}
              </ul>
            </>
          )}

          {open && build.raise.length > 0 && (
            <>
              <h4 className="consult-sub">지금 템을 강화 {build.raise.length}개 <span className="muted small">— 평균 {build.raise_cost_text}</span></h4>
              <ul className="consult-list" aria-label="강화할 템">
                {build.raise.map((x) => (
                  <li key={x.slot}>
                    <span className="consult-slot muted small">{x.slot}</span>
                    <span className="consult-name"><strong><WithIcon icons={[iconOf(icons, x.name)]}>{x.name}</WithIcon></strong> <span className="muted small">{x.from_star}→{x.starforce}성</span></span>
                    <span className="num">{x.cost_text}</span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {open && cubes.length > 0 && (
            <>
              <h4 className="consult-sub">지금 템 잠재 올리기 {cubes.length}개 <span className="muted small">— 큐브 평균 {build.cube_cost_text || "계산 못 함"}</span></h4>
              <ul className="consult-list" aria-label="잠재 올릴 템">
                {cubes.map((x) => (
                  <li key={x.slot}>
                    <span className="consult-slot muted small">{x.slot}</span>
                    <span className="consult-name"><strong><WithIcon icons={[iconOf(icons, x.name)]}>{x.name}</WithIcon></strong> <span className="muted small">{x.from_grade === "레전드리" ? "레전드리 · 줄만 바꿈" : `${x.from_grade} → 레전드리`}</span>
                      <span className="consult-match muted small">
                        <label className="consult-pick">
                          <input type="checkbox" aria-label={`${x.name} 잠재 목표 넣기`} checked={!isOff(x.slot)} onChange={toggle(x.slot)} />
                          <span className={isOff(x.slot) ? "is-off" : ""}>보스 실딜 <strong className="num">{eff(x)}</strong></span>
                        </label>
                        목표 잠재 {x.target.join(" · ")}
                      </span>
                    </span>
                    <span className="num">{x.cost_text || "계산 못 함"}</span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {open && addis.length > 0 && (
            <>
              <h4 className="consult-sub">에디 올리기 {addis.length}개 <span className="muted small">— {opt.label}, 큐브 평균 {opt.cost_text || "계산 못 함"}</span></h4>
              <ul className="consult-list" aria-label="에디 올릴 템">
                {addis.map((x) => (
                  <li key={x.slot}>
                    <span className="consult-slot muted small">{x.slot}</span>
                    <span className="consult-name"><strong><WithIcon icons={[iconOf(icons, x.name)]}>{x.name}</WithIcon></strong> <span className="muted small">
                      {!x.kept ? "살 템 · 레어에서" : x.from_grade === opt.label.split(" ")[0] ? `${x.from_grade} · 줄만 바꿈` : `${x.from_grade} → ${opt.label.split(" ")[0]}`}</span>
                      <span className="consult-match muted small">
                        <label className="consult-pick">
                          <input type="checkbox" aria-label={`${x.name} 에디 목표 넣기`} checked={!isOff(x.slot, "에디")} onChange={toggle(x.slot, "에디")} />
                          <span className={isOff(x.slot, "에디") ? "is-off" : ""}>보스 실딜 <strong className="num">{eff(x)}</strong></span>
                        </label>
                        목표 에디 {x.target.join(" · ")}
                      </span>
                    </span>
                    <span className="num">{x.cost_text || "계산 못 함"}</span>
                  </li>
                ))}
              </ul>
            </>
          )}

          {open && <p className="consult-total" aria-live="polite">
            {total > 0 ? (
              <>
                <span>필요한 메소</span> <strong className="num">{formatMeso(total)}</strong>
                {missing > 0
                  ? <span className="muted small"> + 시세를 안 넣은 템 {missing}개</span>
                  : <span className="muted small"> · 1억 메소당 <strong className="num">{formatPct((whole - drop(null, "gain_pct")) / (total / 1e8))}</strong></span>}
              </>
            ) : <span className="muted small">살 템의 시세를 넣으면 필요한 메소와 1억 메소당 효율을 계산해요.</span>}
            {goal && cubeAll > 0 && (
              <span className="consult-match-total muted small">
                위 합계에는 {goalText} 맞추는 큐브 평균 <strong className="num">{formatMeso(cubeAll)}</strong>이 들어 있어요
                (살 템 {formatMeso(buyCube) || "0"} · 지금 템 {formatMeso(keptCube) || "0"}) — 잠재가 붙은 매물을 사면 그보다 덜 들어요.{" "}
                {opt ? (potGoal ? "추옵은" : "잠재는 지금 수준(살 템은 큐브로 맞추는 평균 포함), 추옵은") : "에디·추옵은"} 지금 그대로로 봤어요.
                {dropped.length > 0 ? ` ${opt ? "목표" : "잠재 목표"}에서 뺀 칸 ${dropped.length}개는 지금 ${opt ? "것" : "잠재"} 그대로예요 — 실딜은 칸별 몫을 뺀 값이라 '약'이에요.` : " 효율이 낮은 칸은 체크를 풀어 뺄 수 있어요."}
                {unknown > 0 ? ` 계산하지 못한 템 ${unknown}개는 빠져 있어요.` : ""}
              </span>
            )}
            {!goal && build.match_cost > 0 && (
              <span className="consult-match-total muted small">
                위는 잠재 없는 템만 살 때예요. 잠재·에디까지 지금 수준으로 큐브로 맞추면 평균 <strong className="num">{build.match_cost_text}</strong>이 더 들어요
                (합계 {formatMeso(total + build.match_cost)}{missing > 0 ? " + 안 넣은 시세" : ""}) — 잠재가 붙은 매물을 사면 그보다 덜 드니 위쪽 한계로 보세요.
                {build.match_unknown > 0 ? ` 계산하지 못한 템 ${build.match_unknown}개는 빠져 있어요.` : ""}
              </span>
            )}
          </p>}

          {open && build.set_change.some((c) => c.lost.length || c.gained.length) && (
            <ul className="small watch-sets" aria-label="세트 효과 변화">
              {build.set_change.filter((c) => c.lost.length || c.gained.length).map((c) => (
                <li key={c.set}>
                  <strong>{c.set} {c.before}→{c.after}개</strong>
                  {c.gained.length ? <span className="pos"> · 새로 켜지는 효과: {c.gained.join(" / ")}</span> : null}
                  {c.lost.length ? <span className="neg"> · 사라지는 효과: {c.lost.join(" / ")}</span> : null}
                </li>
              ))}
            </ul>
          )}
          {open && <details className="plan-note"><summary>계산 방법 · 들어 있지 않은 비용</summary><p className="muted small">{data.note}</p></details>}
        </>
      )}
    </section>
  );
}
