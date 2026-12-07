// 서버 API 호출. 오류는 서버가 준 code·message를 그대로 담은 ApiError로 던진다.

// 서버가 설명을 안 준 실패: 'HTTP 500' 같은 개발자 문구 대신(2026-10-11 심사 5회차)
const friendly = (status) => (status >= 500 ? "서버가 잠시 계산하지 못했어요." : status === 429 ? "요청이 많아 잠시 쉬는 중이에요." : `요청이 실패했어요(${status}).`);

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function request(url, options) {
  let res;
  try {
    res = await fetch(url, options);
  } catch {
    throw new ApiError(0, "NETWORK", "서버에 연결할 수 없습니다.");
  }
  let body = null;
  try {
    body = await res.json();
  } catch {
    body = null;
  }
  if (!res.ok) {
    throw new ApiError(res.status, body?.code ?? "UNKNOWN", body?.message ?? friendly(res.status));
  }
  return body;
}

const base = (name) => `/api/character/${encodeURIComponent(name)}`;

// 보스: 문자열이면 보스 목록 id(boss=), 숫자면 예전처럼 방어율(boss_defense=) — 2026-10-11
export const bossQuery = (boss) => (typeof boss === "string" ? { boss } : { boss_defense: String(boss) });
export const bossBody = (boss) => (typeof boss === "string" ? { boss } : { boss_defense: boss });
const bq = (boss) => new URLSearchParams(bossQuery(boss)).toString();

export const getBosses = () => request("/api/bosses");
export const getItemAbbr = () => request("/api/item-abbr");
export const getItemIcons = () => request("/api/item-icons");

export function getCharacter(name) {
  return request(base(name));
}

// 그 세팅(장비·하이퍼·어빌 프리셋)을 끼고 있던 가장 최근 날의 인게임 전투력: { status: "found", value, date } · "none" · "pending"
export function getSettingPower(name, setting) {
  return request(`${base(name)}/setting-power?equipment=${setting.equipment}&hyper=${setting.hyper}&ability=${setting.ability}`);
}

export function getSettings(name, bossDefense = 300) {
  return request(`${base(name)}/settings?${bq(bossDefense)}`);
}

export function getRecommend(name, bossDefense = 300, top = 5, cooldownMainPct = null) {
  const cd = cooldownMainPct ? `&cooldown_main_pct=${cooldownMainPct}` : "";
  return request(`${base(name)}/recommend?${bq(bossDefense)}&top=${top}${cd}`);
}

export function getRoadmap(name, bossDefense = 300, cooldownMainPct = null) {
  const cd = cooldownMainPct ? `&cooldown_main_pct=${cooldownMainPct}` : "";
  return request(`${base(name)}/roadmap?${bq(bossDefense)}${cd}`);
}

// events: { discount30, destroy_down30, guarantee_5_10_15, restore_discount20, protect, miracle, spareEok, fragmentMan, hexaSunday }
// 썬데이 스타포스 이벤트는 하나씩. 샤이닝 스타포스 = SHINING 둘(나무위키, 2026-10-11). 예전 shining: true도 그 둘로 받는다
export const SF_EVENTS = ["discount30", "destroy_down30", "guarantee_5_10_15", "restore_discount20"];
export const SHINING = ["discount30", "destroy_down30"];
export function getPaths(name, bossDefense = 300, events = {}) {
  const q = new URLSearchParams(bossQuery(bossDefense));
  const sf = [...SF_EVENTS.filter((k) => events[k] || (events.shining && SHINING.includes(k))), events.protect && "protect"].filter(Boolean).join(",");
  if (sf) q.set("sf", sf);
  if (events.miracle) q.set("miracle", "true");
  const spare = Number(events.spareEok);
  if (spare > 0) q.set("spare_price", String(Math.round(spare * 1e8)));
  const frag = Number(events.fragmentMan);  // 솔 에르다 조각 1개 값(만 메소)
  if (frag > 0) q.set("fragment_price", String(Math.round(frag * 1e4)));
  if (events.hexaSunday) q.set("hexa_sunday", "true");
  const bySlot = Object.entries(events.spareBySlot || {}).filter(([, v]) => v !== "" && Number(v) >= 0)
    .map(([slot, v]) => `${slot}:${Math.round(Number(v) * 1e8)}`);
  if (bySlot.length) q.set("spare_by_slot", bySlot.join(","));
  // 환생의 불꽃 1개 값(만 메소): 공식 메소 가격이 없어 넣은 불꽃만 추옵 경로에 들어간다(메소 재설정은 항상)
  const flames = Object.entries(events.flameMan || {}).filter(([, v]) => Number(v) > 0)
    .map(([k, v]) => `${k}:${Math.round(Number(v) * 1e4)}`);
  if (flames.length) q.set("flame_prices", flames.join(","));
  return request(`${base(name)}/paths?${q}`);
}

export const postMarketRefresh = (body) => post("/api/market/refresh", body);
export const getMarketStats = () => request("/api/market/stats");

export function postListings(name, body) {
  return request(`${base(name)}/listings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

function post(url, body) {
  return request(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

export const postStarforce = (body) => post("/api/enhance/starforce", body);
export const postCube = (body) => post("/api/enhance/cube", body);
export const postCraft = (body) => post("/api/craft/compare", body);
export const postOptimize = (name, body) => post(`${base(name)}/optimize`, body);

export const adminLogin = (password) => post("/api/admin/login", { password });
export const getAdminSession = () => request("/api/admin/session");
export const getAgentQuota = () => request("/api/agent/quota");

// 에이전트 SSE 스트림: 이벤트마다 onEvent를 부른다. 연결·인증 실패는 ApiError로 던진다.
export async function streamAgent(messages, onEvent) {
  const res = await fetch("/api/agent/chat", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages }),
  });
  if (!res.ok) {
    let body = null;
    try { body = await res.json(); } catch { body = null; }
    throw new ApiError(res.status, body?.code ?? "UNKNOWN", body?.message ?? friendly(res.status));
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let finished = false;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const chunk = buf.slice(0, i);
      buf = buf.slice(i + 2);
      if (!chunk.startsWith("data: ")) continue; // ': ping' 같은 연결 유지 주석
      const ev = JSON.parse(chunk.slice(6));
      if (ev.type === "done") finished = true;
      onEvent(ev);
    }
  }
  // done 없이 끝나면 중간에 끊긴 것 — 아무 말 없이 멈춰 보이지 않게(2026-10-12)
  if (!finished) throw new ApiError(0, "STREAM_CUT", "연결이 끊겼어요 — 서버가 계산하는 동안 응답이 끊겼을 수 있어요. 다시 물어봐 주세요.");
}

export const postVision = (body) => post("/api/vision/listings", body);
export const postVisionEvaluate = (body) => post("/api/vision/evaluate", body);
export const postVisionCorrect = (body) => post("/api/vision/correct", body);
export const getVisionDataset = () => request("/api/vision/dataset");
export const postVisionScore = (body) => post("/api/vision/score", body);
export const postVisionScoreReset = () => post("/api/vision/score/reset", {});

// 다른 템으로 갈아타기(2026-11-13): 부위마다 다른 템(세트)을 끼면 실딜과 손익분기
// 방어구 세트 조합(2026-11-16): 카루타·앱솔·아케인·에테르넬을 칸마다 맞췄을 때 실딜(3카5앱 같은 조합)
export function getArmorSets(name, bossDefense = 300, starforce = 18) {
  return request(`${base(name)}/armor-sets?${bq(bossDefense)}&starforce=${starforce}`);
}

export function getUnionRaiders(name, bossDefense = 300) {
  return request(`${base(name)}/union-raiders?${bq(bossDefense)}`);
}

export function getSwaps(name, bossDefense = 300, starforce = 18) {
  return request(`${base(name)}/swaps?${bq(bossDefense)}&starforce=${starforce}`);
}

// 목표 세팅 컨설팅(2026-11-26): 성(17·18·21·22)마다 한 번에 갈아탈 방어구·장신구 세팅
// sf: 강화 비용에 넣을 스타포스 이벤트(쉼표로 — SF_EVENTS 이름). 빈 글자면 이벤트 없음
export function getConsult(name, bossDefense = 300, sf = "") {
  return request(`${base(name)}/consult?${bq(bossDefense)}${sf ? `&sf=${sf}` : ""}`);
}

// 섞은 목표(2026-11-26): 큐브에 쓸 메소(budget) 안에서 칸마다 잠재·에디 목표를 따로 고른 조합과 그 정확한 보스 실딜
export function getConsultMix(name, bossDefense = 300, star = 22, budget = 0) {
  return request(`${base(name)}/consult/mix?${bq(bossDefense)}&star=${star}&budget=${Math.max(0, Math.round(budget))}`);
}

// 성까지 같이(2026-11-26): 가진 메소 전체(total)에서 성마다 강화 평균과 넣은 살 템 시세(prices)를 빼고 추천 조합을 재서 가장 많이 오르는 성
// fragmentMan(2026-11-27): 솔 에르다 조각 1개 값(만 메소, 기본 700) — HEXA 코어 다음 1레벨을 같이 고른다. 0이면 헥사 제외
export function getConsultBest(name, bossDefense = 300, total = 0, prices = 0, sf = "", fragmentMan = 700, erda = null) {
  const frag = Math.max(0, Math.round((Number(fragmentMan) || 0) * 1e4));
  return request(`${base(name)}/consult/mix?${bq(bossDefense)}&total=${Math.max(0, Math.round(total))}&prices=${Math.max(0, Math.round(prices))}${sf ? `&sf=${sf}` : ""}&fragment_price=${frag}${erda == null ? "" : `&erda=${Math.max(0, Math.round(erda))}`}`);
}

// 업그레이드 계획(2026-11-23): budget(메소 정수)이 있으면 그 안에서, 없으면 효율 순서 앞의 steps개
// erda(2026-12-06 사용자: 입력칸도 넣어): 가진 솔 에르다 — HEXA 코어를 그 개수 안에서만 고른다. null이면 한도 없이 고르고 필요한 개수를 준다
// cubes(2026-12-07 사용자: '교불이라 가진 개수만 적고 없으면 메소로'): '골드:300,실버:20,브론즈:5' — 등급 올리기에 먼저 쓴다
export function getBudgetRoadmap(name, bossDefense = 300, budget = null, steps = null, sf = "", erda = null, cubes = null) {
  const q = new URLSearchParams(bossQuery(bossDefense));
  if (budget) q.set("budget", String(Math.round(budget)));
  if (steps) q.set("steps", String(steps));
  if (sf) q.set("sf", sf);                                 // 스타포스 이벤트(2026-11-30) — 강화 단계 비용에 넣는다
  if (erda != null) q.set("erda", String(Math.max(0, Math.round(erda))));
  if (cubes) q.set("cubes", cubes);
  return request(`${base(name)}/budget-roadmap?${q}`);
}

export function getTargetRoadmap(name, bossDefense = 300, { gain, fragmentMan } = {}) {
  const q = new URLSearchParams({ ...bossQuery(bossDefense), target_gain: String(gain) });
  const frag = Number(fragmentMan);
  if (frag > 0) q.set("fragment_price", String(Math.round(frag * 1e4)));
  return request(`${base(name)}/target-roadmap?${q}`);
}

// 의견 보내기(2026-12-02): 글과 보낸 화면만. 관리자는 최근 의견을 읽는다
export function postFeedback(text, page) {
  return post("/api/feedback", { text, page });
}

export function getAdminFeedback(days = 7) {
  return request(`/api/admin/feedback?days=${days}`);
}

// 방문자 세기(2026-12-02 사용자: 자체 카운터): 화면 이름만 보낸다. 실패해도 화면에는 아무 영향 없다
export function postHit(page) {
  return fetch("/api/hit", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ page }), keepalive: true })
    .catch(() => {});
}

export function getAdminStats(days = 30) {
  return request(`/api/admin/stats?days=${days}`);
}
