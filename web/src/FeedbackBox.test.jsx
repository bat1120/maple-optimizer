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
