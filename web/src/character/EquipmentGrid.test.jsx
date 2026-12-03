import { describe, expect, it } from "vitest";
import { slotLabel } from "./EquipmentGrid.jsx";

// 2026-12-03 프론트 리뷰: 칸 테두리 색(잠재 등급)과 ★ 숫자가 화면 읽기 이름에 없었다
describe("장비 칸 이름", () => {
  it("부위 · 템 이름 · 스타포스 · 잠재 등급을 함께 읽는다", () => {
    expect(slotLabel("무기", { name: "제네시스 카르타", starforce: 22, potential_grade: "레전드리" })).toBe("무기 제네시스 카르타 22성 잠재 레전드리");
    expect(slotLabel("반지1", { name: "리스트레인트 링", starforce: 0, potential_grade: null })).toBe("반지1 리스트레인트 링");
  });
});
