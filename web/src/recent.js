// 최근 검색한 캐릭터(이 브라우저에만). 서버로 보내지 않는다.
import { formatBig } from "./format.js";
const KEY = "maple-optimizer:recent";
const MAX = 8;

export function loadRecent() {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function addRecent(name) {
  const next = [name, ...loadRecent().filter((n) => n !== name)].slice(0, MAX);
  try { localStorage.setItem(KEY, JSON.stringify(next)); } catch { /* 저장 못 해도 검색은 된다 */ }
  return next;
}

export function clearRecent() {
  try { localStorage.removeItem(KEY); } catch { /* 지우지 못해도 화면에서는 숨긴다 */ }
  return [];
}

// 첫 방문 안내를 닫았는지(이 브라우저에만)
const HINT_KEY = "maple-optimizer:home-hint-closed";
export function hintClosed() {
  try { return localStorage.getItem(HINT_KEY) === "1"; } catch { return false; }
}
export function closeHint() {
  try { localStorage.setItem(HINT_KEY, "1"); } catch { /* 저장 못 하면 이번 화면에서만 닫힌다 */ }
}

// 지난 조회와 달라진 것(2026-12-01 화면 평가: 다시 들어올 까닭이 없었다). 이 브라우저에만, 서버로 보내지 않는다.
// 게임이 준 값만 비교한다(레벨, 보스 세팅의 전투력 기록, 보스 세팅 장비의 성·잠재 등급) — 우리 계산 방식이 바뀌어도 숫자가 흔들리지 않게.
// 하루에 한 번만 '지난번'으로 넘긴다: 같은 날 여러 번 열어도 비교 대상은 그 전날까지의 마지막 기록이다
const VISIT_KEY = "maple-optimizer:visits";
const VISIT_MAX = 30;

export function rememberVisit(name, now, day) {
  let all = {};
  try { all = JSON.parse(localStorage.getItem(VISIT_KEY) || "{}") || {}; } catch { all = {}; }
  const key = String(name).toLowerCase();
  const had = all[key] || {};
  const prev = had.last && had.last.day !== day ? had.last : had.prev || null;
  all[key] = { last: { ...now, day }, prev };
  const names = Object.keys(all);
  if (names.length > VISIT_MAX) {
    names.sort((a, b) => String(all[a].last?.day).localeCompare(String(all[b].last?.day)));
    for (const n of names.slice(0, names.length - VISIT_MAX)) delete all[n];
  }
  try { localStorage.setItem(VISIT_KEY, JSON.stringify(all)); } catch { /* 저장 못 해도 화면은 된다 */ }
  return prev;
}

const GRADE = ["레어", "에픽", "유니크", "레전드리"];
// 지난 기록(prev)과 지금(now)의 차이를 사람이 읽는 줄로. 달라진 것이 없으면 빈 배열
export function visitChanges(prev, now) {
  if (!prev || !now) return [];
  const out = [];
  if (now.level > prev.level) out.push(`레벨 ${prev.level} → ${now.level}`);
  // 전투력은 게임 기록이 찍힌 날(powerDate)이 다를 때만 견준다(2026-12-02 운영: 어제는 지금 낀 세팅의 기록, 오늘은 11월 30일의
  // 보스 세팅 기록이라 게임에선 아무것도 안 바뀌었는데 "+218만"이 떴다). 날짜가 없는 예전 기록과는 견주지 않는다
  if (prev.power && now.power && prev.powerDate && now.powerDate && now.powerDate > prev.powerDate && now.power !== prev.power) {
    const d = now.power - prev.power;
    // 프로필 카드와 같은 억·만 단위(2026-12-02 화면 평가 10회차: 운영에서 "+2,189,414"로 보였다)
    out.push(`보스 세팅 전투력 ${d > 0 ? "+" : "−"}${formatBig(Math.abs(d))}`);
  }
  for (const [slot, [nm, star, grade]] of Object.entries(now.items || {})) {
    const p = (prev.items || {})[slot];
    if (!p) continue;
    if (p[0] !== nm) out.push(`${slot} ${p[0]} → ${nm}`);
    else if (star > p[1]) out.push(`${slot} ${p[1]} → ${star}성`);
    else if (GRADE.indexOf(grade) > GRADE.indexOf(p[2])) out.push(`${slot} 잠재 ${p[2] || "없음"} → ${grade}`);
  }
  return out;
}
