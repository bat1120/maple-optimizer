import { describe, expect, it } from "vitest";
import { bossBasis, formatBig, formatMeso, formatPct, parsePrice, parsePotentials } from "./format.js";

describe("formatMeso", () => {
  it("억·만 단위로 표시", () => {
    expect(formatMeso(4_530_000_000)).toBe("45억 3000만");
    expect(formatMeso(100_000_000)).toBe("1억");
    expect(formatMeso(3_000_000_000_000)).toBe("3조");
    expect(formatMeso(1_234_567_890_000)).toBe("1조 2345억 6789만");
    expect(parsePrice(formatMeso(1_234_567_890_000))).toBe(1_234_567_890_000);
    expect(formatMeso(25_000_000)).toBe("2500만");
  });
  it("음수는 부호만 앞에 붙이고 같은 단위로 끊는다", () => {
    expect(formatMeso(-150_000_000)).toBe("-1억 5000만");
    expect(formatMeso(-3_000_000_000_000)).toBe("-3조");
    expect(formatBig(-123_456_789_012)).toBe("-1,234억 5,678만");
    expect(formatBig(-9_999)).toBe("-9,999");
  });
});

describe("parsePrice", () => {
  it("억·만 표기를 메소로", () => {
    expect(parsePrice("45억 3000만")).toBe(4_530_000_000);
    expect(parsePrice("4.5억")).toBe(450_000_000);
    expect(parsePrice("1조 2000억")).toBe(1_200_000_000_000);
    expect(parsePrice("1.5조")).toBe(1_500_000_000_000);
  });
  it("숫자만 쓰면 메소", () => {
    expect(parsePrice("1,000,000")).toBe(1_000_000);
  });
  it("해석 불가면 null", () => {
    expect(parsePrice("")).toBeNull();
    expect(parsePrice("많이")).toBeNull();
  });
});

describe("formatPct / parsePotentials", () => {
  it("상승률은 소수 셋째 자리, 부호 포함", () => {
    expect(formatPct(1.04862)).toBe("+1.049%");
    expect(formatPct(-0.5)).toBe("-0.500%");
  });
  it("잠재 텍스트는 줄 단위, 빈 줄 제거", () => {
    expect(parsePotentials("INT +12%\n\n  LUK +9% \n")).toEqual(["INT +12%", "LUK +9%"]);
  });
});

describe("settingLabel", () => {
  it("유니온 프리셋이 있으면 함께 표시", async () => {
    const { settingLabel } = await import("./format.js");
    expect(settingLabel({ equipment: 2, hyper: 3, ability: 2, union: 3 })).toBe("장비 2 · 하이퍼 3 · 어빌 2 · 유니온 3");
    expect(settingLabel({ equipment: 1, hyper: 1, ability: 1 })).toBe("장비 1 · 하이퍼 1 · 어빌 1");
  });
});

describe("formatStat", () => {
  it("환산 주스탯은 정수, 부호와 천 단위 구분", async () => {
    const { formatStat } = await import("./format.js");
    expect(formatStat(577.04)).toBe("+577");
    expect(formatStat(12345.6)).toBe("+12,346");
    expect(formatStat(-30.2)).toBe("-30");
  });
});

describe("formatBig", () => {
  it("억·만 단위에 쉼표(큰 숫자 카드용)", async () => {
    const { formatBig } = await import("./format.js");
    expect(formatBig(123_456_789_012)).toBe("1,234억 5,678만");
    expect(formatBig(98_765_432)).toBe("9,876만");
    expect(formatBig(9_999)).toBe("9,999");
    expect(formatBig(null)).toBe("—");
  });
});

describe("bossBasis — 효율 숫자의 기준 보스(2026-12-03)", () => {
  it("목록 보스는 이름(방어율), 직접 넣은 방어율은 '방어율 N% 보스', 없으면 빈 글자", () => {
    expect(bossBasis({ id: "seren-hard", name: "선택받은 세렌 하드 1페이즈", defense: 380 })).toBe("선택받은 세렌 하드 1페이즈(방어율 380%)");
    expect(bossBasis({ id: null, name: "방어율 300%", defense: 300 })).toBe("방어율 300% 보스");
    expect(bossBasis(null)).toBe("");
  });
});
