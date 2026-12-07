import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { BudgetBar, cubesQuery } from "./Character.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

// 2026-12-07 사용자: '골드·실버·브론즈 에디셔널은 교불이라 가진 개수만 적고 없으면 그냥 메소로'
describe("가진 큐브 칸", () => {
  it("골드·실버·브론즈 에디셔널 개수를 숫자로만 받는다", () => {
    const onCubes = vi.fn();
    render(<BudgetBar have="" onHave={() => {}} erda="" onErda={() => {}} cubes={{ 골드: "300" }} onCubes={onCubes} />);
    expect(screen.getByText("가진 큐브 1종")).toBeInTheDocument();
    expect(screen.getByLabelText("가진 골드 큐브 개수")).toHaveValue("300");
    fireEvent.change(screen.getByLabelText("가진 브론즈 에디셔널 큐브 개수"), { target: { value: "1,2a0" } });
    expect(onCubes).toHaveBeenCalledWith("브론즈", "120");
  });

  it("요청 값: 0·빈칸은 빼고 '이름:개수'를 쉼표로", () => {
    expect(cubesQuery({ 골드: "300", 실버: "", 브론즈: "0" })).toBe("골드:300");
    expect(cubesQuery({ 실버: "20", 브론즈: "5" })).toBe("실버:20,브론즈:5");
    expect(cubesQuery({})).toBeNull();
  });
});
