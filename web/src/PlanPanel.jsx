import HwansanEq from "./HwansanEq.jsx";
import { useEffect, useRef, useState } from "react";
import { getBudgetRoadmap, getSwaps, SF_EVENTS, SHINING } from "./api.js";
import { useAbbr } from "./abbr.js";
import { WithIcon, iconOf, useIcons } from "./icons.jsx";
import { SOLD_SOURCE, bossBasis, formatMeso, parsePrice, soldDay } from "./format.js";
import { hrefFor } from "./router.js";
import { stepName } from "./flow.js";
import { EmptyState, PanelHead, RowsSkeleton } from "./ui/Guide.jsx";

// 내 업그레이드 계획(2026-11-23 사용자: 계획 하나로 합친다).
// 전에는 '내 메소로' 계획표와 '가격 대비 순위' 카드가 따로 있어, 메소를 넣으면 서로 다른 답을 냈다(디자인 심사 5회차 공통 지적).
// 이제 답은 이 목록 하나다: 같은 메소로 실딜이 많이 오르는 순서. 가진 메소를 넣으면 그 안에서 끊는다.
// 경매장에서 살 수 있는 줄(큐브 · route '경매장')은 눌러서 2단계(검색 조건) → 3단계(화면 공유) → 4단계(실딜)로 이어진다.
const QUICK = ["10억", "50억", "100억", "300억"];
const MIN = 10_000;
const FIRST = 6; // 처음에 보이는 줄 수
// 음수에 를 붙이면 "+-0.12%"가 된다(2026-12-03 리뷰) — 0 이상만 
const pct = (x, d = 2) => `${Number(x) >= 0 ? "+" : ""}${Number(x).toFixed(d)}%`;
// 1억 메소당 효율: 값이 클수록 소수 자리를 줄인다 — 값싼 강화가 큰 캐릭터는 '+218.635%'처럼 길어져 %가 다음 줄로 넘어갔다(2026-11-25 운영)
export const effPct = (x) => pct(x, Math.abs(x) >= 100 ? 0 : Math.abs(x) >= 10 ? 1 : 3);

export function stepLabel(s) {
  if (s.path === "스타포스") return `${s.name} ${s.from_star}→${s.to_star}성`;
  // 자리 이름('펜던트2')보다 템 이름이 먼저(2026-12-02 사용자: 헷갈린다) — 자리는 아래 작은 글씨로
  if (s.path === "추옵") return `${s.name || s.slot} 추옵 재설정`;
  if (s.path === "큐브") return `${s.name || s.slot} ${s.kind} ${s.grade || ""}${s.lines_good ? ` ${s.lines_good}줄` : ""}`.trim();
  if (s.path === "심볼" || s.path === "HEXA 코어") return s.from_level != null ? `${s.name} ${s.from_level}→${s.to_level}레벨` : s.name;
  // 떡작·주흔작(2026-12-06 사용자: 떡작도 넣어봐): 놀긍을 칸마다 한 장 / 주흔을 칸마다(순백으로 실패 칸 복구)
  if (s.path === "리턴작" && s.target == null) return `${s.name} 놀긍 ${s.chaos_pct || 100}% 떡작 ${s.slots}칸`;
  if (s.path === "리턴작") return `${s.name} 놀긍 리턴작 · 공/마 ${s.target}${s.target < 6 ? " 이상" : ""}`;
  if (s.path === "주흔작") return `${s.name} 주흔 ${s.pct}% ${s.stat_any ? `${s.stat_any} 중 하나` : s.stat || "공/마"}작 ${s.slots}칸`;
  // 경매장 구매(2026-12-08 사용자: 계획에 구매도 넣기) — 최근 30일 판매 완료가로 그 템을 산다
  // 사서 강화(2026-12-10 — 직작 갈아타기): 매물을 사서 목표 성까지 올리고 필요하면 큐브까지 / 빈 칸 채우기: 비어 있는 칸에 사기
  if (s.path === "구매" && s.craft) return `${s.name} 사서 ${s.craft.to_star}성까지 강화`;
  if (s.path === "구매") return `${s.fills_empty ? "빈 칸 채우기 · " : ""}${s.name}${s.listing?.starforce ? ` ${s.listing.starforce}성` : ""} 사기`;
  return s.name;
}
// 그 줄을 어디서 하는지 — 목록만 있고 다음 행동이 없었다(심사 2회차)
export const HOW = { 구매: "경매장에서 사기", 리턴작: "게임에서 놀긍 100% + 리턴 스크롤", 주흔작: "게임에서 주문의 흔적 작", 추옵: "게임에서 추가옵션 재설정", 스타포스: "게임에서 스타포스 강화", 심볼: "게임에서 심볼 강화", "HEXA 스탯 종류": "게임 HEXA 스탯에서 종류 변경", "HEXA 코어": "게임 HEXA 매트릭스에서 코어 강화" };
const how = (s) => (s.path === "리턴작" && s.target == null ? "게임에서 놀긍 칸마다 한 장" : s.path === "큐브" ? (s.route === "경매장" ? "경매장에서 사거나 큐브" : "지금 템에 큐브(경매장 구매 불가 템)")
  : HOW[s.path] || (String(s.path).startsWith("HEXA") ? "게임에서 HEXA 강화" : s.path));
// 0성 템 스타포스(2026-12-04): 어느 스탯에 붙는지 실측 규칙으로 정했다 — 가정을 줄에 적는다
const ZERO_SF = "0성 템 — 스탯은 실측 규칙으로 계산";
// 그 대신(2026-12-06 사용자: 업그레이드 화면도 똑같이): 앞에서 고른 같은 부위 큐브·리턴작을 더 높은 등급·목표로 바꾸는 줄 — 비용은 더 드는 만큼
const REPLACES = "앞 단계 대신 · 더 드는 만큼만";
const replacesText = (s) => (s.path === "구매" && s.replaced_cost ? `앞 강화 대신 사요 · 매물 ${formatMeso(s.price)} − 앞에 쓴 ${formatMeso(s.replaced_cost)}` : REPLACES);
// 뒤에서 바뀌는 줄: 주문서는 되돌릴 수 없어 건너뛰라고, 큐브는 그 단계에서 이어서 돌리면 된다고
const replacedBy = (s) => (!s.replaced_by ? null : s.replaced_by_buy ? `이 부위는 ${s.replaced_by}번째 단계에서 새로 사요 — 이 줄은 건너뛰어요`
  : s.path === "큐브" ? `${s.replaced_by}번째 단계에서 더 높은 등급으로 이어서 돌려요`
  : `주문서는 되돌릴 수 없어요 — 이 줄은 건너뛰고 ${s.replaced_by}번째 단계로 바로`);
// 가진 큐브(2026-12-07): 그 단계가 쓰는 평균 개수 — 비용은 나머지(메소 재설정)
const ownedSub = (s) => {
  const used = Object.entries(s.owned_used || {}).filter(([, u]) => u >= 0.5);
  return used.length ? `가진 큐브 ${used.map(([n, u]) => `${n} ${Math.round(u).toLocaleString("ko-KR")}개`).join(" · ")}` : null;
};
export const stepSub = (s) => [replacedBy(s), s.replaces ? replacesText(s) : null, ownedSub(s), baseSub(s)].filter(Boolean).join(" · ") || null;
const baseSub = (s) => (s.path === "큐브" && s.target?.length ? `${s.slot} · ${s.target.join(" / ")}`
  : s.path === "스타포스" && s.from_star === 0 ? `${s.slot} · ${ZERO_SF}` : s.path === "추옵" || s.path === "큐브" || s.path === "스타포스" ? s.slot
  : s.path === "HEXA 스탯 종류" ? "레벨은 그대로, 코어당 1억"
  : s.path === "구매" ? buySub(s)
  // HEXA 코어(2026-12-06 사용자: 스킬 코어가 안 뜬다): 비용은 조각 × 700만 — 솔 에르다는 거래가 안 돼 개수만 적는다
  : s.path === "HEXA 코어" ? `조각 ${(s.fragments || 0).toLocaleString("ko-KR")}개 · 솔 에르다 ${(s.erda || 0).toLocaleString("ko-KR")}개`
  // 리턴작(2026-12-05): 몇 칸에 평균 몇 번 — 다 바른 템은 아크 이노센트 주흔이 메소와 따로 든다
  : s.path === "리턴작" && s.target == null ? `${s.slot} · ${s.mode}${s.whites ? ` · 실패 칸은 순백으로 복구(평균 ${s.whites.toFixed(1)}장)` : " · 100% 놀긍"}${s.traces ? ` · 주흔 ${s.traces.toLocaleString("ko-KR")}개` : ""}`
  : s.path === "주흔작" ? `${s.slot} · 주흔 ${(s.traces || 0).toLocaleString("ko-KR")}개${s.whites ? ` · 실패 칸은 순백으로 복구(평균 ${s.whites.toFixed(1)}장)` : ""}`
  : s.path === "리턴작" ? `${s.slot} · ${s.mode} ${s.slots}칸 · 평균 ${Math.round(s.attempts)}번${s.traces ? ` · 아크 이노센트 주흔 ${s.traces.toLocaleString("ko-KR")}개 따로` : ""}` : null);
// 구매 줄: 부위 · 잠재/에디 줄 · 어느 날 판매 완료가인지(같은 옵션이 그 값에 다시 나온다는 보장은 없다)
const craftSub = (c) => (!c ? null : [`매물 ${formatMeso(c.base_price)}(${c.from_star}성)`, `스타포스 평균 ${formatMeso(c.starforce_cost)}(평균 파괴 ${c.expected_destroys.toFixed(1)}번 — 터지면 같은 값에 다시 산다고 봤어요)`,
  ...(c.cubes || []).map((q) => `${q.kind} ${q.grade} ${q.lines_good}줄 큐브 평균 ${formatMeso(q.cost)}`)].join(" + "));
const buySub = (s) => [s.slot, craftSub(s.craft), s.listing?.potential_lines?.length ? s.listing.potential_lines.join(" / ") : null,
  s.listing?.additional?.length ? `에디 ${s.listing.additional.join(" / ")}` : null,
  s.source === SOLD_SOURCE && s.seen_at ? `${soldDay(s.seen_at)} 판매 완료가` : s.sold ? "체결가" : "판매 중 값"].filter(Boolean).join(" · ");
export const buyable = (s) => s.path === "큐브" && s.route === "경매장";

// 휴대폰 → PC로 넘기기(심사 2회차: '휴대폰에서는 여기까지'에서 흐름이 끊겼다)
function CopyLink() {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(window.location.href); setDone(true); } catch { setDone(false); }
  };
  return <button type="button" className="ghost small mobile-only-inline copy-link" onClick={copy}>{done ? "주소를 복사했어요" : "이 화면 주소 복사"}</button>;
}

// 템을 바꾸는 선택(2026-11-30): 계획은 지금 템을 그대로 두는 답이라, 다른 템(다른 세트)으로 바꿨을 때를 같은 화면에 둔다.
// 부위마다 가장 많이 오르는 템 하나 — 세트 개수를 다시 세서 세트 효과 변화가 들어간 보스 실딜(서버 /swaps, 바꿀 템은 지금 템과 같은 성).
// 시세는 넥슨이 주지 않아 순서에 끼워 넣지 못한다 — 대신 '얼마 이하면 계획의 몇 번보다 효율이 높은지'(실딜 ÷ 그 단계의 1억당 효율)를 적는다.
const SET_SHORT = (n) => String(n).replace("의 보스 세트", "").replace(" 세트", "");
export function SwapChoices({ swaps, steps }) {
  const abbr = useAbbr();
  const icons = useIcons();
  if (!swaps) return null;
  const best = new Map();
  for (const r of swaps) if (r.same > 0.05 && (!best.has(r.slot) || r.same > best.get(r.slot).same)) best.set(r.slot, r);
  const rows = [...best.values()].sort((a, b) => b.same - a.same).slice(0, 5);
  if (!rows.length) return null;
  const real = steps.filter((s) => s.per_100m > 0);
  const top = real[0], last = real[real.length - 1];
  const under = (r, s) => formatMeso(Math.floor((r.same / s.per_100m) * 1e8 / 1e8) * 1e8);
  return (
    <section className="plan-swaps" aria-label="템을 바꾸는 선택">
      <h3 className="plan-swaps-title">템을 바꾸면 <span className="muted small">— 다른 세트 효과까지 넣은 보스 실딜이에요. 위 순서에는 들어 있지 않아요(시세를 몰라서요)</span></h3>
      {/* 줄마다 되풀이하던 기준을 위에 한 번만(2026-12-01 화면 평가) */}
      <p className="muted small plan-swaps-basis">줄마다 그 템 <strong>하나만</strong> 바꿨을 때예요(같은 템을 두 칸에 낄 수는 없어요). 바꿀 템은 지금 템과 같은 성, 지금 템의 잠재·에디·추옵이 그대로 붙은 매물 기준이에요.</p>
      <ul className="plan-swaps-list">
        {rows.map((r) => (
          <li key={r.slot}>
            {/* 바꾸기 전 → 후 그림(2026-12-02 사용자: 글자만 말고 그림으로) */}
            <span className="plan-what"><strong><WithIcon icons={iconOf(icons, r.current.name) && iconOf(icons, r.name) ? [iconOf(icons, r.current.name), iconOf(icons, r.name)] : []}>
              {r.current.name}{abbr[r.current.name] ? ` (${abbr[r.current.name]})` : ""} → {r.name}{abbr[r.name] ? ` (${abbr[r.name]})` : ""}</WithIcon></strong>
              <span className="muted small plan-sub-full">{r.slot} · {r.starforce}성 · {r.set_change?.length ? r.set_change.map((c) => `${SET_SHORT(c.set)} ${c.before}→${c.after}개`).join(" · ") : "세트 변화 없음"}
                {r.potential?.none != null ? ` · 잠재가 없는 매물이면 ${r.potential.none >= 0 ? "+" : "−"}${Math.abs(r.potential.none).toFixed(2)}%` : ""}</span></span>
            <span className="plan-swaps-gain"><strong className="num">{pct(r.same)}</strong></span>
            <span className="plan-swaps-price small">{top ? <><strong>{under(r, top)}</strong> 이하면 1번보다{last && last !== top ? <>, <strong>{under(r, last)}</strong> 이하면 {real.length}번보다</> : ""} 효율이 높아요</> : "계획 단계가 없어 값 기준은 못 적어요"}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// 주문서 작(2026-12-05 사용자: 주문서 작 같은 건 업그레이드 계획에 안 뜬다) — 남은 업그레이드 칸에 주문의 흔적을 칸마다 한 번씩 바른 기대 실딜.
// 주흔 시세는 출처가 없어 순서에 넣지 않고 '주흔 1,000개당 얼마 이하면 계획 몇 번보다 효율'을 적는다(서버 budget-roadmap의 scrolls)
export function ScrollChoices({ scrolls, steps, tracePrice }) {
  const abbr = useAbbr();
  const icons = useIcons();
  const rows = (scrolls || []).filter((r) => r.delta_pct > 0.005);
  if (!rows.length) return null;
  const real = steps.filter((s) => s.per_100m > 0);
  const top = real[0], last = real[real.length - 1];
  const per1000 = (r, s) => formatMeso(Math.floor(((r.delta_pct / s.per_100m) * 1e8) / (r.traces / 1000)));
  const total = rows.reduce((m, r) => m * (1 + r.delta_pct / 100), 1);
  return (
    <section className="plan-swaps plan-scrolls" aria-label="주문서 작">
      <h3 className="plan-swaps-title">주문서 작 <span className="muted small">— 남은 업그레이드 칸에 주문의 흔적을 바르면. {tracePrice ? `위 순서에는 주흔 1개 ${tracePrice.toLocaleString("ko-KR")}메소로 쳐서 들어 있어요` : "위 순서에는 들어 있지 않아요(주흔 시세를 몰라서요)"}</span></h3>
      <p className="muted small plan-swaps-basis">칸마다 같은 주문서를 한 번씩 발라 실패한 칸은 그대로 둔 기대값이에요(순백 복구·피버·손재주는 빼고 계산). 다 바르면 모두 합쳐 <strong>{pct((total - 1) * 100)}</strong>예요.</p>
      <ul className="plan-swaps-list">
        {rows.map((r) => (
          <li key={r.slot}>
            <span className="plan-what"><strong><WithIcon icons={iconOf(icons, r.name) ? [iconOf(icons, r.name)] : []}>
              {r.name}{abbr[r.name] ? ` (${abbr[r.name]})` : ""} · {r.pct}% {r.stat || (r.per_success?.MATK ? "마력" : "공격력")} 주흔 {r.left}장</WithIcon></strong>
              <span className="muted small plan-sub-full">{r.slot} · 남은 칸 {r.left} · {r.pct < 100 ? `다 성공하면 ${pct(r.delta_all)}` : "100% 확정"}
                {r.traces ? ` · 주흔 ${r.traces.toLocaleString("ko-KR")}개` : " · 소모량 출처 없음"}
                {r.best_if_all ? ` · ${r.best_if_all.pct}% ${r.best_if_all.stat || (r.per_success?.MATK ? "마력" : "공격력")} 주흔으로 다 성공하면 ${pct(r.best_if_all.delta_all)}` : ""}
                {r.plan_step ? ` · 위 계획은 이 칸을 ${r.plan_step}번째 단계 ${r.plan_path || "리턴작"}으로 써요(둘 중 하나)` : ""}</span></span>
            <span className="plan-swaps-gain"><strong className="num">{pct(r.delta_pct)}</strong></span>
            <span className="plan-swaps-price small">{top && r.traces ? <>주흔 1,000개당 <strong>{per1000(r, top)}</strong> 이하면 1번보다{last && last !== top ? <>, <strong>{per1000(r, last)}</strong> 이하면 {real.length}번보다</> : ""} 효율이 높아요</> : "계획 단계가 없거나 소모량을 몰라 값 기준은 못 적어요"}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

// 놀긍 리턴작(2026-12-05 사용자: 6리턴작 같은 것도 — 다 바른 템은 아크 이노센트로 초기화하고 다시까지). 비용은 공식 메소 값이라
// 1억당 효율이 나온다 — 계획 몇 번째 단계쯤인지로 견준다(서버 budget-roadmap의 chaos)
const STAT_KO = { ATK: "공", MATK: "마", STR: "STR", DEX: "DEX", INT: "INT", LUK: "LUK", HP: "HP" };
const statText = (o) => Object.entries(o || {}).filter(([, v]) => v).map(([k, v]) => `${STAT_KO[k] || k} ${Math.round(v * 10) / 10}`).join(" · ");
export function ChaosChoices({ chaos, steps }) {
  const abbr = useAbbr();
  const icons = useIcons();
  const [all, setAll] = useState(false);
  const rows = (chaos || []).filter((r) => r.delta_pct > 0.005);
  if (!rows.length) return null;
  const real = steps.filter((s) => s.per_100m > 0);
  const rank = (r) => { if (r.plan_step) return `위 계획 ${r.plan_step}번째 단계에 들어 있어요`;
    const k = real.filter((s) => s.per_100m > r.per_100m).length; return k >= real.length ? `계획 ${real.length}단계보다 낮아요` : `계획 ${k + 1}번째 단계쯤이에요`; };
  const shown = all ? rows : rows.slice(0, 5);
  return (
    <section className="plan-swaps plan-chaos" aria-label="놀긍 리턴작">
      <h3 className="plan-swaps-title">놀긍 리턴작 <span className="muted small">— 놀라운 긍정의 혼돈 주문서 100%(3억) + 리턴(4억)을 목표 공/마가 나올 때까지</span></h3>
      <p className="muted small plan-swaps-basis">확률은 넥슨 공식 확률표(옵션마다 +0~6, +5 없음 · 지금 템에 있는 옵션만 올라요), 값은 공식 메소 값이에요. 목표가 아닌 옵션은 평균만큼 오른다고 봤어요. 6/6은 한 장마다 주스탯 +6과 공/마 +6이 같이 나올 때까지(확률 5.93%×5.93%)예요 — 주스탯이 여럿인 제논은 그중 하나만 6으로 봤어요. 위 주문서 작과 같은 칸이라 둘 중 하나예요. 효율이 되면 위 계획에도 단계로 들어가요(메소만 — 아크 이노센트 주흔은 따로).</p>
      <ul className="plan-swaps-list">
        {shown.map((r) => (
          <li key={r.slot}>
            <span className="plan-what"><strong><WithIcon icons={iconOf(icons, r.name) ? [iconOf(icons, r.name)] : []}>
              {r.name}{abbr[r.name] ? ` (${abbr[r.name]})` : ""} · {r.mode} {r.slots}칸 · 공/마 {r.target}{r.target < 6 ? " 이상" : ""} 리턴</WithIcon></strong>
              <span className="muted small plan-sub-full">{r.slot} · 평균 {Math.round(r.attempts)}번 · {r.cost_text}{r.traces ? ` + 아크 이노센트 주흔 ${r.traces.toLocaleString("ko-KR")}개` : ""}
                {r.mode !== "남은 칸" && Object.keys(r.removed || {}).length ? ` · 지금 주문서 몫(${statText(r.removed)})은 지워져요` : ""}
                {r.six ? ` · 6/6(${STAT_KO[r.six.main] || r.six.main} 6·공/마 6) 리턴이면 ${pct(r.six.delta_pct)} · 평균 ${Math.round(r.six.attempts)}번 · ${r.six.cost_text}` : ""}</span></span>
            <span className="plan-swaps-gain"><strong className="num">{pct(r.delta_pct)}</strong></span>
            <span className="plan-swaps-price small">1억당 {pct(r.per_100m, 4)} · {real.length ? rank(r) : "계획 단계가 없어 견줄 수 없어요"}</span>
          </li>
        ))}
      </ul>
      {rows.length > 5 ? <button type="button" className="ghost more-ranks" onClick={() => setAll(!all)}>{all ? "앞의 5개만 보기" : `${rows.length}개 모두 보기`}</button> : null}
    </section>
  );
}

// 입문·복귀 유저(2026-12-10 페르소나 P1): 계획 줄의 줄임말을 모르면 할 일이 읽히지 않는다 — 이 계획에 실제로 나온 말만 풀어 준다.
export const GLOSSARY = [
  ["추옵", "추가옵션. 환생의 불꽃으로 다시 뽑는, 장비마다 붙는 덤 옵션이에요."],
  ["잠재", "잠재능력. 큐브로 다시 뽑는 옵션 세 줄이에요."],
  ["에디", "에디셔널 잠재능력. 잠재능력과 따로 붙는 옵션 세 줄이고, 에디셔널 큐브로 다시 뽑아요."],
  ["스타포스", "장비에 별을 붙이는 강화예요. '17→18성'은 별 17개에서 18개로 올린다는 뜻이에요."],
  ["주흔작", "주문의 흔적으로 주문서를 발라 업그레이드 칸을 채우는 것이에요."],
  ["놀긍", "놀라운 긍정의 혼돈 주문서. 바를 때마다 오르는 수치가 달라지는 주문서예요."],
  ["떡작", "수치가 잘 뜰 때까지 고르지 않고, 칸마다 한 장씩 그대로 바르는 방식이에요."],
  ["리턴작", "리턴 스크롤을 써서, 놀긍 결과가 목표보다 낮으면 되돌리고 다시 바르는 방식이에요."],
  ["순백", "순백의 주문서. 실패해서 사라진 업그레이드 칸을 되살려요."],
  ["아크 이노센트", "아크 이노센트 주문서. 발라 둔 주문서만 지우고 스타포스·잠재능력은 남겨요."],
  ["HEXA 코어", "6차 스킬 강화예요. 솔 에르다와 솔 에르다 조각으로 레벨을 올려요."],
  ["솔 에르다", "HEXA 강화 재료예요. 솔 에르다는 거래가 안 되고, 솔 에르다 조각은 경매장에서 살 수 있어요."],
  ["심볼", "아케인·어센틱 심볼. 레벨을 올리면 주스탯과 포스가 올라요."],
];

function Glossary({ steps }) {
  const text = JSON.stringify(steps || []);
  const words = GLOSSARY.filter(([w]) => text.includes(w) || (w === "추옵" && text.includes("추가옵션")));
  if (!words.length) return null;
  return (
    <details className="plan-glossary">
      <summary>모르는 말 풀이 {words.length}개</summary>
      <dl>{words.map(([w, m]) => <div key={w}><dt>{w}</dt><dd>{m}</dd></div>)}</dl>
    </details>
  );
}

// onEvaluate(step): 그 줄의 조건으로 화면 공유 평가를 연다. watch: 화면 공유 칸(하나뿐인 인스턴스 — 공유 세션이 끊기지 않게
// 다시 만들지 않고, CSS order로 고른 줄 바로 아래에 보이게만 한다). onStage(n): 지금 단계(1 추천 · 2 검색 조건 · 3 화면 공유)
// compare: 위 '목표 세팅 컨설팅'의 추천 조합 { budget, star, delta_pct } — 같은 메소를 템 갈아타기에 쓰면 얼마인지 견준다(2026-11-27:
// 운영 레테 3000억 — 이 계획 +41.9%, 컨설팅 21성 +64.0%로 한 화면에서 답이 엇갈렸다. 둘은 다른 질문의 답이라 무엇이 다른지 적는다)
// budget(2026-12-03 디자인 심사: '가진 메소' 칸이 두 개라 서로 다른 값을 넣을 수 있었다): 넘기면 위 컨설팅의 '가진 메소' 하나를 따라가고
// 이 패널의 금액 칸은 숨긴다(null = 메소를 안 넣은 상태). 안 넘기면(undefined) 예전처럼 이 패널에 금액 칸이 있다
export default function PlanPanel({ name, defense, onEvaluate = null, watch = null, onStage = null, compare = null, budget, erda = null, cubes = null }) {
  const linked = budget !== undefined;
  const icons = useIcons();
  const [text, setText] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);
  const [open, setOpen] = useState(null);     // 검색 조건을 펼친 줄
  const [shared, setShared] = useState(null); // 화면 공유를 누른 줄 — 그 아래에 공유 칸이 온다
  // 스타포스 이벤트(2026-11-30 사용자: "샤타포스가 적용이 안 되어 있다") — 켜면 강화 단계 비용이 그 조건으로 바뀌어 순서가 달라진다
  const [ev, setEv] = useState({});
  const sf = SF_EVENTS.filter((k) => ev[k]).join(",");
  const shining = SHINING.every((k) => ev[k]);
  const budgetRef = useRef(null);             // 지금 화면의 계획이 쓴 메소(이벤트를 바꿔 다시 계산할 때 같은 메소로)
  // 템을 바꾸는 선택(2026-11-30 사용자: "가지고 있는 템 기준뿐이다 — 템을 바꿨을 때, 칠흑 같은 다른 세트 효과를 받는 것도")
  const [swaps, setSwaps] = useState(null);
  // 계획이 먼저 뜬 뒤에 부른다(2026-12-01 화면 평가 2회차: 운영 첫 조회가 10초를 넘겼다 — 컨설팅 4.4초·계획 2.1초·이 목록 1.9초가
  // 한꺼번에 돌아 서로 느려졌다). 계획 아래에 있는 목록이라 늦게 떠도 된다
  const planReady = !!data;
  useEffect(() => { setSwaps(null); }, [name, defense]);
  useEffect(() => {
    if (!name || !planReady) return undefined;
    let stop = false;
    getSwaps(name, defense, 0).then((d) => { if (!stop) setSwaps(d?.swaps || []); }).catch(() => { if (!stop) setSwaps([]); });
    return () => { stop = true; };
  }, [name, defense, planReady]);

  // 늦게 도착한 옛 요청의 답은 버린다. 2026-11-25 운영: 약한 캐릭터에서 방어율이 300 → 100%로 자동으로 바뀔 때, 먼저 보낸 300%
  // 요청의 '피해가 들어가지 않아요' 오류가 나중에 도착해 100% 계획 위에 빨간 오류가 그대로 남았다
  const seq = useRef(0);
  const load = async (meso) => {
    const mine = ++seq.current;
    setBusy(true);
    setError(null);
    try {
      const got = await getBudgetRoadmap(name, defense, meso, null, sf, erda, cubes);
      if (mine !== seq.current) return;
      budgetRef.current = meso;
      setData(got);
      setOpen(null); setShared(null); setAll(false);
      onStage?.(1);
    } catch (e) {
      if (mine === seq.current) setError(e);
    } finally {
      if (mine === seq.current) setBusy(false);
    }
  };
  useEffect(() => { if (name) load(linked ? budget : null); }, [name, defense]); // eslint-disable-line react-hooks/exhaustive-deps
  const firstBudget = useRef(true);
  useEffect(() => {                                          // 위 '가진 메소'를 바꾸면 그 메소로 다시 계산한다
    if (firstBudget.current) { firstBudget.current = false; return; }
    if (linked && name) load(budget);
  }, [budget]); // eslint-disable-line react-hooks/exhaustive-deps
  const firstErda = useRef(true);
  useEffect(() => {                                          // 위 '솔 에르다'를 바꾸면 같은 메소로 다시 계산한다(HEXA 코어가 그 개수 안에서)
    if (firstErda.current) { firstErda.current = false; return; }
    if (name) load(budgetRef.current);
  }, [erda]); // eslint-disable-line react-hooks/exhaustive-deps
  const firstCubes = useRef(true);
  useEffect(() => {                                          // 위 '가진 큐브'를 바꾸면 같은 메소로 다시 계산한다(2026-12-07)
    if (firstCubes.current) { firstCubes.current = false; return; }
    if (name) load(budgetRef.current);
  }, [cubes]); // eslint-disable-line react-hooks/exhaustive-deps
  const firstSf = useRef(true);
  useEffect(() => {                                          // 이벤트를 켜고 끄면 같은 메소로 다시 계산한다
    if (firstSf.current) { firstSf.current = false; return; }
    if (name) load(budgetRef.current);
  }, [sf]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = (value) => {
    const meso = parsePrice(value);
    if (!meso || meso < MIN) {
      setError({ message: "가진 메소를 '50억'이나 '12억 5000만'처럼 적어 주세요." });
      return;
    }
    load(meso);
  };
  const submit = (e) => { e.preventDefault(); run(text); };
  const pick = (q) => { setText(q); run(q); };
  const toggle = (i) => { const next = open === i ? null : i; setOpen(next); if (shared == null) onStage?.(next == null ? 1 : 2); };
  const share = (s, i) => { setShared(i); onStage?.(3); onEvaluate?.(s); };

  // 예산이 모자라 건너뛴 다음 목표도 같은 목록의 마지막 줄로 둔다 — 경매장에서 살 수 있으면 예산 안의 매물을 찾아볼 수 있다
  // 계획에 경매장에서 살 수 있는 줄이 하나도 없으면 '경매장에서 찾는다면'(살 수 있는 것 중 효율 1위)을 마지막에 붙인다 —
  // 실제 캐릭터에서 추옵·스타포스·심볼만으로 계획이 차서 2~4단계로 갈 길이 없었다(2026-11-23)
  const planned = [...(data?.steps || []), ...(data?.next_step ? [{ ...data.next_step, isNext: true }] : [])];
  const steps = [...planned, ...(data?.auction_pick && !planned.some(buyable) ? [{ ...data.auction_pick, isPick: true }] : [])];
  const done = data?.steps?.length || 0;
  // 처음엔 앞의 FIRST줄 + 경매장에서 살 수 있는 첫 줄(뒤쪽에 있어도) — 그 줄이 안 보이면 2~4단계로 갈 길이 없다
  const firstBuy = steps.findIndex(buyable);
  const keep = new Set([firstBuy, open, shared, data?.next_step ? done : null].filter((i) => i != null && i >= 0));
  // 메소를 넣었으면 그 메소로 하는 줄을 전부 보여 준다 — '47억을 쓴다'면서 6줄(18억)까지만 보이면 무엇을 사는지 알 수 없다(6회차 심사)
  const first = data?.budget_text ? done : FIRST;
  const shown = steps.map((s, i) => ({ s, i })).filter(({ i }) => all || i < first || keep.has(i));
  // 이어지는 강화(2026-12-02 화면 평가 14회차: 20→21성이 19→20성보다 효율이 높아 순서가 틀린 것처럼 보였다) — 앞 단계 번호를 적는다
  const after = (s, i) => {
    if (s.path !== "스타포스" && s.path !== "심볼" && s.path !== "HEXA 코어") return null;
    const from = s.path === "스타포스" ? s.from_star : s.from_level;
    const j = steps.findIndex((t, k) => k < i && t.path === s.path && t.name === s.name && (s.path === "스타포스" ? t.to_star : t.to_level) === from);
    return j >= 0 ? `${j + 1}번 다음에` : null;
  };
  return (
    <section className="panel plan-panel" aria-label="내 업그레이드 계획">
      <PanelHead title="내 업그레이드 계획" icon="trend"
                 /* 숫자의 단위와 기준 보스(2026-12-03 디자인 심사)는 이 부제목에 — 따로 한 줄을 두면 계획 첫 줄이 첫 화면 밖으로 밀렸다(화면 검증 PC 1050px) */
                 subtitle={`강화·큐브·심볼·경매장 구매 중 같은 메소로 보스 실딜이 많이 오르는 순서예요 — 큰 숫자는 1억 메소당 보스 실딜${bossBasis(data?.boss) ? `, ${bossBasis(data.boss)} 기준` : ""}. 세트 갈아타기는 아래에 따로 있어요.`} />
      <form className="budget-form" onSubmit={submit}>
        {linked ? (
          <p className="budget-label budget-linked">{budget
            ? <>위 '가진 메소' <strong>{formatMeso(budget)}</strong> 안에서 끊었어요{busy ? " — 계산 중…" : ""}</>
            : "위 '가진 메소'에 넣으면 그 안에서 끊어 드려요"}</p>
        ) : (
          <>
            <label className="budget-label" htmlFor="plan-budget">가진 메소를 넣으면 그 안에서 끊어 드려요</label>
            <input id="plan-budget" aria-label="가진 메소" inputMode="text" autoComplete="off" placeholder="예: 50억" value={text}
                   onChange={(e) => setText(e.target.value)} />
            <button type="submit" disabled={busy}>{busy ? "계산 중…" : "계산하기"}</button>
            <span className="budget-quick" aria-label="자주 쓰는 금액">
              {QUICK.map((q) => <button key={q} type="button" className="pill" disabled={busy} onClick={() => pick(q)}>{q}</button>)}
            </span>
          </>
        )}
        {/* 스타포스 이벤트는 금액 줄 끝에 둔다 — 따로 한 칸을 차지하면 계획 첫 줄이 화면 아래로 밀린다(화면 검증: PC 1050px 안에서 시작) */}
        <span className="budget-quick budget-events" aria-label="강화 비용에 넣을 스타포스 이벤트">
          <button type="button" className={shining ? "pill is-on" : "pill"} aria-pressed={shining} disabled={busy} title="비용 30% 할인 + 21성 이하 파괴 30% 감소"
                  onClick={() => setEv((e) => ({ ...e, ...Object.fromEntries(SHINING.map((k) => [k, !shining])) }))}>샤이닝 스타포스{shining ? " ✓" : ""}</button>
          <button type="button" className={ev.guarantee_5_10_15 ? "pill is-on" : "pill"} aria-pressed={!!ev.guarantee_5_10_15} disabled={busy}
                  onClick={() => setEv((e) => ({ ...e, guarantee_5_10_15: !e.guarantee_5_10_15 }))}>5·10·15성 100%{ev.guarantee_5_10_15 ? " ✓" : ""}</button>
        </span>
      </form>
      {error && <p role="alert" className="inline-error"><strong>{error.message}</strong></p>}
      {busy && !data && <RowsSkeleton rows={5} />}
      {data && (
        <div className="budget-result" aria-live="polite">
          {data.events_label && data.events_label !== "이벤트 없음" && (
            <p className="muted small plan-events-on" role="note">강화 비용에 넣은 스타포스 이벤트: <strong>{data.events_label}</strong></p>
          )}
          {/* 2026-12-09 페르소나 점검(입문 유저): 장비 칸이 비어 있으면 낀 템을 올리는 계획보다 그게 먼저다 */}
          {data.empty_note && <p className="muted small empty-slots" role="note">{data.empty_note}</p>}
          {data.budget_text && (done > 0 ? (
            <p className="budget-headline">
              <span><strong>{data.budget_text}</strong>이면 보스 실딜</span>
              <strong className="budget-gain num">{pct(data.gain_pct)}</strong>
              <span>까지 올릴 수 있어요</span>
              {/* 유저는 '환산'(주스탯으로 친 값)으로 말한다(2026-12-01 유저층 조사) — 같은 상승폭을 주스탯으로도 적는다 */}
              {data.main_stat > 0 && <span className="muted small main-stat-eq" title="보스 실딜이 그만큼 오르는 것과 같은 효과를 내는 최종 주스탯 증가량이에요. 환산주스탯 사이트의 값과는 계산 방법이 달라 같은 숫자가 아니에요.">주스탯으로 치면 약 +{Math.round(data.main_stat).toLocaleString()}</span>}
              {/* 2026-12-09 사용자: 전투력으로 묻든 실딜·환산으로 묻든 같은 끝 상태의 숫자 — 전투력은 넥슨 전투력 공식으로 다시 잰 값 */}
              {Number.isFinite(data.metrics?.power_gain_pct) && <span className="muted small power-eq" title="같은 계획을 넥슨 전투력 공식(최대 스탯공격력·보공·데미지·크뎀 — 방무·크확·포스·HEXA 스킬 코어는 안 들어감)으로 다시 잰 상승률이에요.">전투력 {pct(data.metrics.power_gain_pct)}</span>}
              {data.metrics?.power_gain_pct < 0 && <span className="muted small power-drop" role="note">전투력은 내려가요 — 방무 옵션은 전투력에 안 잡혀서예요. 방어율이 낮은 보스를 돈다면 위에서 보스를 바꿔 다시 보세요.</span>}
              <HwansanEq name={name} gainPct={data.gain_pct} />
              <span className="muted small budget-spend">{data.spent_text} 사용 · {data.left_text} 남음</span>
            </p>
          ) : (
            <p className="budget-headline"><span><strong>{data.budget_text}</strong>으로는 지금 할 수 있는 단계가 없어요.</span></p>
          ))}
          {data.budget_text && compare && compare.budget === data.budget && (
            <p className="muted small plan-compare" aria-label="컨설팅과 비교">
{compare.star ? (
                <>같은 {data.budget_text}을 위 '목표 세팅 컨설팅'처럼 템을 갈아타는 데 쓰면 {compare.star}성 추천 조합{" "}
                  <strong className="num">{pct(compare.delta_pct, 1)}</strong>
                  {Math.abs(compare.delta_pct - data.gain_pct) < 0.5 ? "이에요 — 이 계획과 비슷해요."
                    : compare.delta_pct > data.gain_pct ? "이에요 — 이 계획보다 더 올라요(심볼은 들어 있지 않아요)." : "이에요 — 이 계획이 더 올라요."}</>
              ) : (
                /* 컨설팅이 '지금 템 그대로'를 골랐다(2026-11-29) — 갈아타는 답이 아니라서 견주지 않고, 이 계획이 그 메소의 할 일이라고 적는다 */
                <>위 '목표 세팅 컨설팅'도 {data.budget_text}으로는 템을 갈아타지 않는 쪽을 추천해요 — 아래 순서가 그 메소로 할 일이에요.</>
              )}
            </p>
          )}
          {!linked && compare?.budget && compare.budget !== data.budget && (
            <p className="muted small plan-compare">
              <button type="button" className="link-button" onClick={() => { setText(formatMeso(compare.budget)); load(compare.budget); }}>
                위 컨설팅에 넣은 {formatMeso(compare.budget)}으로 이 계획도 보기</button>
            </p>
          )}
          {!data.budget_text && steps.length === 0 && (
            /* 2026-11-25: 기본 장비 몇 개만 낀 캐릭터(직업별 측정의 200레벨 부캐들)는 강화할 것이 없어 계획이 빈다 — 다음에 할 일을 알려 준다 */
            <EmptyState icon="trend" title="지금 낀 장비로는 강화해서 올릴 단계가 없어요">
              장비 칸이 많이 비어 있거나 기본 장비라면, 강화보다 새 장비를 먼저 맞추는 쪽이 훨씬 크게 올라요. 아래 ‘방어구 세트 조합’에서 세트별 보스 실딜을 비교해 보세요.
            </EmptyState>
          )}
          {steps.length > 0 && (
            <>
              <p className="plan-cols muted small" aria-hidden="true"><span>순서 · 무엇을</span><span>1억 메소당 보스 실딜</span><span>평균 비용</span><span>여기까지 · 누적 실딜</span></p>
              <ol className="plan-steps" aria-label="할 순서">
                {shown.map(({ s, i }, n) => (
                  <li key={i} className={`plan-row${open === i ? " is-open" : ""}${(n > 0 && shown[n - 1].i !== i - 1) || s.isPick ? " after-gap" : ""}`}
                      style={{ order: i * 2 }} data-gap={n > 0 && shown[n - 1].i !== i - 1 ? `${shown[n - 1].i + 2 === i ? i : `${shown[n - 1].i + 2}~${i}`}번은 '모두 보기'에 있어요${i === firstBuy ? " — 아래는 경매장에서 살 수 있는 첫 순서라 먼저 보여 드려요" : ""}` : s.isPick ? "위 순서에는 경매장에서 살 수 있는 것이 없어요 — 경매장에서 찾아본다면 효율이 가장 좋은 것은" : undefined}>
                    <div className="plan-line">
                      <span className={`plan-no${s.isNext || s.isPick ? " is-next" : ""}`}>{s.isNext ? "다음" : s.isPick ? "경매장" : i + 1}</span>
                      <span className="plan-what"><strong><WithIcon icons={[iconOf(icons, s.name)]}>{stepLabel(s)}</WithIcon></strong>
                        {/* 종류 바꾸기는 '무엇을 무엇으로'가 할 일 자체라 잘리면 안 된다(2026-11-29 운영: 한 줄에서 …로 잘렸다) */}
                        <span className={`muted small${s.path === "HEXA 스탯 종류" ? " plan-sub-full" : ""}`}>{[stepSub(s), how(s), after(s, i)].filter(Boolean).join(" · ")}</span>
                        {/* 코어마다 한 줄(2026-12-01 화면 평가: 세 코어가 한 문단으로 이어져 무엇을 무엇으로 바꾸는지 읽기 어려웠다) */}
                        {s.path === "HEXA 스탯 종류" && (s.labels || []).map((lab) => <span key={lab} className="muted small plan-sub-full plan-sub-line">{lab}</span>)}</span>
                      {/* 큰 숫자 = 순서의 기준인 1억 메소당 효율(2026-11-23 사용자 결정 — 전에는 보스 실딜이 커서 순서가 틀린 것처럼 보였다) */}
                      <span className="plan-eff" title="이 순서의 기준: 1억 메소를 쓸 때 오르는 보스 실딜"><strong className="num">{effPct(s.per_100m)}</strong></span>
                      {/* 비용·누적은 한 묶음: PC에서는 칸 두 개(display: contents), 휴대폰에서는 한 줄로 나란히 */}
                      <span className="plan-meta">
                        <span className="plan-cost num">{s.cost_text}</span>
                        {s.isPick
                          ? <span className="plan-sum muted small">경매장에서 찾는다면 이것부터</span>
                          : s.isNext
                          /* 다음 줄은 큐브만이 아니다(추옵·스타포스·심볼도 온다) — 2026-12-03 운영: 추옵 재설정 줄에 '큐브로는'이라고 적혀 있었다 */
                            ? <span className="plan-sum muted small"><strong className="plan-short">{s.short_text}</strong> 더 있으면 할 수 있어요</span>
                          : <span className="plan-sum muted small">{s.total_cost_text} · <strong className="num">{pct(s.gain_pct_after)}</strong>
                              {/* 유저의 단위(2026-12-01 화면 평가 1회차): 여기까지 하면 주스탯으로 얼마인지 */}
                              {s.main_stat_after > 0 && <span className="plan-stat" title="여기까지 했을 때의 상승폭을 최종 주스탯으로 친 값(이 사이트 계산)"> · 주스탯 +{Math.round(s.main_stat_after).toLocaleString()}</span>}</span>}
                      </span>
                      <span className="plan-act">
                        {buyable(s) ? (
                          <button type="button" className={open === i || i === firstBuy ? "small" : "ghost small"} aria-expanded={open === i} onClick={() => toggle(i)}>
                            {open === i ? "접기" : "경매장에서 찾기"}</button>
                        ) : s.path === "큐브" ? (
                          <a className="button-ghost" href={hrefFor({ page: "character", name, tab: "calc" })}>큐브 비용 계산</a>
                        ) : null}
                      </span>
                    </div>
                    {open === i && (
                      <div className="plan-detail">
                        <p className="cond-head"><span className="step-tag">{stepName(2)}</span>게임 경매장 › 상세 검색에 이 조건을 넣어 검색해요</p>
                        {/* 칸 = 게임 경매장 상세 검색 칸 순서(부위 → 등급 → 1·2·3줄, 각 줄은 '이상') */}
                        <ul className="rank-cond cond-form" aria-label="경매장 검색 조건">
                          <li className="cond-slot"><span className="cond-k">부위</span>{s.slot}</li>
                          <li><span className="cond-k">{s.kind} 등급</span>{s.grade}</li>
                          {(s.target || []).map((t, k) => <li key={k}><span className="cond-k">옵션 {k + 1}</span>{t} 이상</li>)}
                        </ul>
                        <p className="rank-buy small">매물이 <strong>{s.cost_text}</strong>보다 싸면 사는 쪽이, 비싸면 내 템에 큐브를 직접 돌리는 쪽이 이득이에요.</p>
                        <p className="cond-head pc-only-inline"><span className="step-tag">{stepName(3)}</span>검색 결과가 보이면
                          <button type="button" className="rank-copy" onClick={() => share(s, i)}>화면 공유 칸 열기</button></p>
                        <p className="small rank-help pc-only-inline">바로 아래에 공유 칸이 열려요. 거기서 [경매장 화면 연결]을 누르고 메이플 창을 고르면, 매물의 옵션·가격을 읽어 끼웠을 때 오르는 실딜을 보여 드려요.</p>
                        <p className="small mobile-only-inline rank-mobile-note">{stepName(3)}부터는 PC에서 돼요 — PC에서 이 주소를 열면 검색 화면을 읽어 실제 딜을 계산해요.</p>
                        <CopyLink />
                      </div>
                    )}
                  </li>
                ))}
                {/* 화면 공유 칸(3·4단계): 공유를 누른 줄 바로 아래에 보인다. 다른 곳(잠재·에디 순위)에서 열면 목록 맨 아래 */}
                {watch && <li className="plan-watch" style={{ order: shared != null ? shared * 2 + 1 : 9999 }}>{watch}</li>}
              </ol>
              {steps.length > shown.length || all ? (
                <button type="button" className="ghost more-ranks" onClick={() => setAll(!all)}>
                  {all ? "처음 단계만 보기" : `${done}단계 모두 보기`}
                </button>
              ) : null}
              <Glossary steps={steps} />
              {/* 솔 에르다(2026-12-06): 계획 첫 줄을 밀지 않게 목록 아래에 — 첫 줄 위치는 화면 검증(PC 1050px)이 본다 */}
              {data.owned_cubes && (
                <p className="muted small plan-erda" role="note">위 '가진 큐브' {Object.entries(data.owned_cubes).map(([n, c]) =>
                  `${n} ${Math.round(data.owned_used?.[n] || 0).toLocaleString("ko-KR")}/${c.toLocaleString("ko-KR")}개`).join(" · ")}를 써요(평균). {data.owned_note}</p>
              )}
              {(data.erda_used > 0 || data.erda_have != null) && (
                <p className="muted small plan-erda" role="note">HEXA 코어 줄은 솔 에르다 조각 1개 {Math.round((data.fragment_price || 0) / 1e4).toLocaleString("ko-KR")}만 메소로 쳤어요 — {data.erda_have != null
                  ? <>위 '솔 에르다' <strong>{data.erda_have.toLocaleString("ko-KR")}개</strong> 안에서 골라 {(data.erda_used || 0).toLocaleString("ko-KR")}개를 써요.</>
                  : <>솔 에르다 <strong>{data.erda_used.toLocaleString("ko-KR")}개</strong>(거래 불가)가 있어야 해요. 위 '솔 에르다'에 가진 개수를 넣으면 그 안에서만 골라요.</>}</p>
              )}
            </>
          )}
          <SwapChoices swaps={swaps} steps={data.steps || []} />
          <ScrollChoices scrolls={data.scrolls} steps={data.steps || []} tracePrice={data.trace_price} />
          <ChaosChoices chaos={data.chaos} steps={data.steps || []} />
          {data.basis_warning && <p role="note" className="error small">{data.basis_warning}</p>}
          <details className="note basis">
            <summary>계산 방법 · 들어 있지 않은 비용</summary>
            <p className="muted small">{data.note}</p>
          </details>
        </div>
      )}
    </section>
  );
}
