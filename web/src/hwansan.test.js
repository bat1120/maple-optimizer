import { describe, expect, it } from "vitest";
import { hwansanAfter, parseHwansan } from "./hwansan.js";

describe("환산 넣기(2026-12-09)", () => {
  it("사이트 값 글을 읽는다", () => {
    expect(parseHwansan("40,477")).toBe(40477);
    expect(parseHwansan("4만 477")).toBe(40477);
    expect(parseHwansan("8만")).toBe(80000);
    expect(parseHwansan("12")).toBeNull();          // 1000 미만은 환산 점수가 아니다
    expect(parseHwansan("abc")).toBeNull();
  });
  it("실딜 상승률만큼 올린다", () => {
    expect(hwansanAfter(40477, 60.69)).toBe(65042);
    expect(hwansanAfter(48773, 0)).toBe(48773);
  });
});
