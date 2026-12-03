import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import Home from "./Home.jsx";
import { addRecent } from "../recent.js";

afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage.clear(); window.history.replaceState(null, "", "/"); });

describe("home page", () => {
  it("검색하면 캐릭터 주소로 가고 최근 검색에 남는다", () => {
    render(<Home />);
    fireEvent.change(screen.getByRole("searchbox", { name: "캐릭터 닉네임" }), { target: { value: " 내신부레테 " } });
    fireEvent.submit(screen.getByRole("search"));
    expect(window.location.pathname).toBe(`/c/${encodeURIComponent("내신부레테")}`);
    expect(JSON.parse(localStorage.getItem("maple-optimizer:recent"))).toEqual(["내신부레테"]);
  });
  it("최근 검색을 눌러 다시 볼 수 있다", () => {
    addRecent("레테");
    render(<Home />);
    expect(screen.getByRole("link", { name: "레테" })).toHaveAttribute("href", `/c/${encodeURIComponent("레테")}`);
  });
  it("/ 키로 검색창에 바로 들어간다", () => {
    render(<Home />);
    fireEvent.keyDown(window, { key: "/" });
    expect(document.activeElement).toBe(screen.getByRole("searchbox", { name: "캐릭터 닉네임" }));
  });
  // 2026-12-03 프론트 리뷰: 의견 보내기 글 칸에서 '/'를 치면 글자가 안 써지고 검색 칸으로 튀었다
  it("다른 입력 칸에서 친 / 는 가로채지 않는다", () => {
    render(<><Home /><textarea aria-label="의견" /></>);
    const note = screen.getByRole("textbox", { name: "의견" });
    note.focus();
    const notPrevented = fireEvent.keyDown(note, { key: "/" });
    expect(notPrevented).toBe(true);
    expect(document.activeElement).toBe(note);
  });
  it("계산 기준에 버프 기준을 밝힌다(설정할 것 없음, 2026-12-02)", () => {
    render(<Home />);
    expect(screen.getByText("늘 켜는 버프는 켬 · 도핑은 뺌(설정할 것 없음)")).toBeInTheDocument();
  });
  it("계산기 바로가기", () => {
    render(<Home />);
    expect(screen.getByRole("link", { name: /스타포스·큐브 계산기/ })).toHaveAttribute("href", "/calc");
  });

  it("처음 오면 사용 안내(검색·탭 설명)가 보이고, 닫으면 다시 안 뜬다", () => {
    render(<Home />);
    const hint = screen.getByRole("region", { name: /처음이신가요/ });
    for (const t of ["추천 확인", "경매장에서 검색", "검색 화면 공유", "실딜 확인"]) expect(hint).toHaveTextContent(t);
    fireEvent.click(screen.getByRole("button", { name: "안내 닫기" }));
    expect(screen.queryByRole("region", { name: /처음이신가요/ })).toBeNull();
    cleanup();
    render(<Home />);
    expect(screen.queryByRole("region", { name: /처음이신가요/ })).toBeNull();
  });
  it("최근 검색 지우기", () => {
    addRecent("레테");
    render(<Home />);
    fireEvent.click(screen.getByRole("button", { name: "지우기" }));
    expect(screen.queryByRole("link", { name: "레테" })).toBeNull();
    expect(localStorage.getItem("maple-optimizer:recent")).toBeNull();
  });

  it("모인 경매장 관측 수를 보여준다(공개 통계)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => ({ total: 1234, by_category: {}, first_day: "2026-10-07" }) });
    render(<Home />);
    expect(await screen.findByText(/경매장 관측 1,234건/)).toBeInTheDocument();
  });

  it("홈 안내와 업그레이드 탭 단계 줄은 같은 이름·같은 순서다(번호가 화면마다 달랐다)", async () => {
    const { FIRST_STEPS } = await import("./Home.jsx");
    const { FLOW } = await import("../flow.js");
    expect(FIRST_STEPS.map((s) => s.title)).toEqual(FLOW.map((s) => s.title));
    expect(FLOW).toHaveLength(4);
  });
});
