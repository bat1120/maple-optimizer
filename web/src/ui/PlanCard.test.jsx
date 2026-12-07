import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import PlanCard from "./PlanCard.jsx";
import AgentPanel, { answerFirst } from "../AgentPanel.jsx";

// 2026-12-07 사용자: 'AI 답변도 가독성 좋게 — JSON 형식으로 뿌려 주던가'. 서버가 도구 결과로 만든 계획 카드를 그대로 그린다
const card = {
  kind: "target", title: "목표 전투력 1억 5000만 계획", status: "reached", summary: "목표 도달",
  kpis: [{ label: "지금 전투력(보스 세팅)", value: "7187만" }, { label: "누적 비용", value: "2055억 6139만" }],
  work: "템 48개(스타포스 14부위)",
  rows: [{ slot: "장갑", name: "앱솔랩스 시프글러브", do: [{ text: "17→22성", cost_text: "120억" }, { text: "잠재 → 레전드리 크뎀 8% / 크뎀 8%", cost_text: "30억" }], cost_text: "150억" },
         { slot: "모자", name: "모자", do: ["추옵 재설정"], cost_text: "" }],
  notes: ["주흔작 비용 = 주흔 개수 × 2700메소", "전투력 공식(실측)"],
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("계획 카드", () => {
  it("합계·부위별 할 일(줄마다 하나)·가정을 그린다", () => {
    render(<PlanCard card={card} />);
    const box = screen.getByRole("region", { name: "목표 전투력 1억 5000만 계획" });
    expect(within(box).getByText("목표 도달")).toBeInTheDocument();
    expect(within(box).getByText("7187만")).toBeInTheDocument();
    expect(within(box).getByText("2055억 6139만")).toBeInTheDocument();
    const rows = within(box).getByRole("list", { name: "부위별 할 일" });
    expect(within(rows).getByText("장갑")).toBeInTheDocument();
    expect(within(rows).getByText("17→22성")).toBeInTheDocument();
    expect(within(rows).getByText("잠재 → 레전드리 크뎀 8% / 크뎀 8%")).toBeInTheDocument();
    expect(within(rows).getByText("150억")).toBeInTheDocument();                    // 템 합계
    expect(within(rows).getByText("120억")).toBeInTheDocument();                    // 할 일마다 자기 비용
    expect(within(rows).getByText("30억")).toBeInTheDocument();
    expect(within(box).getByText("가정·참고 2개")).toBeInTheDocument();
  });

  it("예전 모양(do가 ' + '로 이은 문장)도 줄로 나눈다", () => {
    render(<PlanCard card={{ ...card, rows: [{ slot: "신발", name: "신발", do: "17→22성 + 추옵 재설정", cost_text: "9억" }] }} />);
    expect(screen.getByText("17→22성")).toBeInTheDocument();
    expect(screen.getByText("추옵 재설정")).toBeInTheDocument();
  });

  it("템이 많으면 앞 8개만 펼치고 나머지는 접는다", () => {
    const many = Array.from({ length: 11 }, (_, i) => ({ slot: `부위${i}`, name: "", do: [{ text: "추옵 재설정", cost_text: "1억" }], cost_text: "1억" }));
    render(<PlanCard card={{ ...card, rows: many }} />);
    expect(within(screen.getByRole("list", { name: "부위별 할 일" })).getAllByText(/^부위\d+$/)).toHaveLength(8);
    expect(screen.getByText("나머지 3개 템 더 보기")).toBeInTheDocument();
  });

  it("AI 대화에서 card 이벤트가 오면 답변 위에 카드를 그린다", async () => {
    const sse = (events) => new Response(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""),
      { status: 200, headers: { "Content-Type": "text/event-stream" } });
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: "ok" }), { status: 200 }))
      .mockResolvedValueOnce(sse([
        { type: "tool_call", name: "target_roadmap", input: {} },
        { type: "tool_result", name: "target_roadmap" },
        { type: "card", card },
        { type: "text", text: "목표에 닿아요. 장갑부터 하세요." },
        { type: "done", unverified_numbers: [] },
      ]));
    render(<AgentPanel />);
    fireEvent.change(screen.getByLabelText("관리자 비밀번호"), { target: { value: "pw" } });
    fireEvent.click(screen.getByRole("button", { name: "로그인" }));
    fireEvent.change(await screen.findByLabelText("질문"), { target: { value: "1억 5000 목표" } });
    fireEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(await screen.findByRole("region", { name: "목표 전투력 1억 5000만 계획" })).toBeInTheDocument();
    const summary = screen.getByText(/장갑부터 하세요/);
    const box = screen.getByRole("region", { name: "목표 전투력 1억 5000만 계획" });
    // 결론(모델 요약)이 먼저, 카드가 그 아래 — 카드 이벤트가 먼저 와도
    expect(summary.compareDocumentPosition(box) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("answerFirst: 카드는 그 질문의 답 글 뒤로, 답이 없으면 그 자리(done 앞)에", () => {
    const c = { type: "card", card };
    expect(answerFirst([{ type: "user" }, { type: "tool_call" }, c, { type: "text" }, { type: "done" }]).map((e) => e.type))
      .toEqual(["user", "tool_call", "text", "card", "done"]);
    expect(answerFirst([{ type: "user" }, c, { type: "error" }, { type: "done" }]).map((e) => e.type))
      .toEqual(["user", "error", "card", "done"]);
  });
});
