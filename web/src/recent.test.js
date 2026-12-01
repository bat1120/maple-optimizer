import { afterEach, describe, expect, it } from "vitest";
import { addRecent, loadRecent } from "./recent.js";

afterEach(() => localStorage.clear());

describe("recent searches", () => {
  it("최근 것이 앞, 중복은 한 번, 최대 8개", () => {
    for (const n of ["a", "b", "c", "a"]) addRecent(n);
    expect(loadRecent()).toEqual(["a", "c", "b"]);
    for (let i = 0; i < 10; i++) addRecent(`n${i}`);
    expect(loadRecent()).toHaveLength(8);
  });
  it("저장소가 깨져 있어도 빈 목록", () => {
    localStorage.setItem("maple-optimizer:recent", "{broken");
    expect(loadRecent()).toEqual([]);
  });
});


describe("지난 조회와 달라진 것(2026-12-01)", () => {
  it("하루에 한 번만 '지난번'으로 넘기고, 게임 값(레벨·보스 세팅 전투력·장비)만 견준다", async () => {
    const { rememberVisit, visitChanges } = await import("./recent.js");
    localStorage.clear();
    const a = { level: 289, power: 170000000, items: { 모자: ["에테르넬 메이지햇", 18, "유니크"], 반지1: ["마이스터링", 21, "레전드리"] } };
    expect(rememberVisit("내신부레테", a, "2026-11-30")).toBeNull();              // 처음
    expect(rememberVisit("내신부레테", { ...a, level: 290 }, "2026-11-30")).toBeNull();  // 같은 날 다시 — 비교할 전날 기록이 없다
    const b = { level: 290, power: 178798941, items: { 모자: ["에테르넬 메이지햇", 19, "레전드리"], 반지1: ["마이스터링", 21, "레전드리"] } };
    const prev = rememberVisit("내신부레테", b, "2026-12-01");
    expect(prev.day).toBe("2026-11-30");
    expect(prev.level).toBe(290);                                                  // 그날의 마지막 기록이 '지난번'이다
    expect(visitChanges(prev, b)).toEqual(["보스 세팅 전투력 +8,798,941", "모자 18 → 19성"]);
    expect(visitChanges({ ...prev, level: 289 }, b)[0]).toBe("레벨 289 → 290");
    expect(rememberVisit("내신부레테", b, "2026-12-01").day).toBe("2026-11-30");   // 같은 날 다시 열어도 비교 대상은 그대로
    expect(visitChanges(prev, { ...b, items: { 모자: ["에테르넬 메이지햇", 18, "레전드리"] } })).toContain("모자 잠재 유니크 → 레전드리");
    expect(visitChanges(prev, { ...prev })).toEqual([]);
    expect(visitChanges(null, b)).toEqual([]);
  });
});
