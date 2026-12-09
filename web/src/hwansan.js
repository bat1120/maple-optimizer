// 사용자가 넣은 지금 환산·헥사환산(환산 사이트 값) — 캐릭터마다 이 브라우저에 둔다. AI에게 물어볼 때만 질문에 붙여 보낸다(AgentPanel).
// 2026-12-09 사용자: '헥사환산으로 물어도 되게', '다 똑같이 적용해' — 환산 사이트 점수는 사이트마다 기준이 달라
// 절대값으로 계산하지 않고, 지금 값에서 실딜 상승률만큼 올린 값을 보여 준다. 점수는 실딜에 비례하지 않는다:
// 2026-12-09 maplescouter 직접입력으로 잰 관계 점수 ∝ 실딜^0.39(실딜 2배 ≈ 점수 ×1.3) — agent/tools.py HWANSAN_EXP와 같은 값.
const KEY = (name) => `maple-optimizer:hwansan:${name}`;
export const HWANSAN_EVENT = "maple-optimizer:hwansan";
export const HWANSAN_KINDS = [["hexa", "헥사환산"], ["plain", "환산"]];

export function loadHwansan(name) {
  try {
    const v = JSON.parse(localStorage.getItem(KEY(name)) || "{}");
    const out = {};
    for (const [k] of HWANSAN_KINDS) if (Number.isFinite(v[k]) && v[k] > 0) out[k] = v[k];
    return out;
  } catch {
    return {};
  }
}

export function saveHwansan(name, values) {
  try { localStorage.setItem(KEY(name), JSON.stringify(values)); } catch { /* 저장 못 해도 이번 화면에서는 쓴다 */ }
  window.dispatchEvent(new CustomEvent(HWANSAN_EVENT, { detail: { name } }));
}

export const HWANSAN_EXP = 0.39;

// 실딜이 gainPct% 오르면 환산 사이트 점수는 — 반올림한 정수
export function hwansanAfter(now, gainPct) {
  return Math.round(now * (1 + gainPct / 100) ** HWANSAN_EXP);
}

// '4만 477', '40,477', '40477' → 40477 (못 읽으면 null)
export function parseHwansan(text) {
  const t = String(text ?? "").replace(/\s/g, "");
  const m = t.match(/^(\d+)만(\d+)?$/);
  if (m) return Number(m[1]) * 10000 + Number(m[2] || 0);
  const n = Number(t.replace(/,/g, ""));
  return Number.isFinite(n) && n >= 1000 ? Math.round(n) : null;
}
