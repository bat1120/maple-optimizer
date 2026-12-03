import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import FeedbackBox from "./FeedbackBox.jsx";
import { FeedbackList } from "./pages/Admin.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const ok = (body) => ({ ok: true, status: 200, json: async () => body });

describe("의견 보내기(2026-12-02)", () => {
  it("글과 보낸 화면만 보내고, 고맙다고 말한다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ok: true }));
    render(<FeedbackBox page="character:upgrade" />);
    fireEvent.click(screen.getByRole("button", { name: "의견 보내기" }));
    fireEvent.change(screen.getByLabelText(/불편한 점/), { target: { value: "  22성 비용이 커요  " } });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(await screen.findByRole("status")).toHaveTextContent("하루에 한 번 모아 보고 고쳐요");
    expect(f.mock.calls[0][0]).toBe("/api/feedback");
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ text: "22성 비용이 커요", page: "character:upgrade" });
  });

  it("열면 바로 글 칸에 커서가 간다(2026-12-03 화면 평가 28회차)", () => {
    render(<FeedbackBox page="home" />);
    fireEvent.click(screen.getByRole("button", { name: "의견 보내기" }));
    expect(screen.getByLabelText(/불편한 점/)).toHaveFocus();
  });

  it("닫으면 초점이 '의견 보내기' 버튼으로 돌아온다(2026-12-03 프론트 리뷰)", () => {
    render(<FeedbackBox page="home" />);
    expect(screen.getByRole("button", { name: "의견 보내기" })).not.toHaveFocus();   // 처음 그릴 때는 초점을 뺏지 않는다
    fireEvent.click(screen.getByRole("button", { name: "의견 보내기" }));
    fireEvent.click(screen.getByRole("button", { name: "닫기" }));
    expect(screen.getByRole("button", { name: "의견 보내기" })).toHaveFocus();
  });

  it("빈 글은 보내지 않는다", async () => {
    const f = vi.spyOn(globalThis, "fetch");
    render(<FeedbackBox page="home" />);
    fireEvent.click(screen.getByRole("button", { name: "의견 보내기" }));
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("의견을 적어 주세요");
    expect(f).not.toHaveBeenCalled();
  });

  it("관리자 화면에 받은 의견을 새 것부터 보여 준다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ items: [{ id: 2, at: 1800000000, page: "character:upgrade", text: "숫자가 이상해요" }] }));
    render(<FeedbackList />);
    expect(await screen.findByText("숫자가 이상해요")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "받은 의견" })).toHaveTextContent("업그레이드");
  });
});

describe("방문자 표(2026-12-02 사용자: 자체 카운터)", () => {
  it("관리자 화면에 날짜별 방문자·열람·캐릭터 수와 30일 합계를 보여 준다", async () => {
    const { VisitStats } = await import("./pages/Admin.jsx");
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ days: [
      { day: "2026-12-02", visitors: 12, views: 40, characters: 9, pages: { home: 10, "character:upgrade": 20 } },
      { day: "2026-12-01", visitors: 3, views: 5, characters: 2, pages: { home: 5 } },
    ] }));
    render(<VisitStats />);
    const box = await screen.findByRole("region", { name: "방문자" });
    await screen.findByText("12-02");
    expect(box).toHaveTextContent("30일 합계: 방문자 15 · 화면 열람 45 · 조회한 캐릭터 11");
  });
});
