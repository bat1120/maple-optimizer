import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen } from "@testing-library/react";
import App, { titleFor } from "./App.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); window.history.replaceState(null, "", "/"); localStorage.clear(); });

const ok = (body) => ({ ok: true, status: 200, json: async () => body });

describe("App shell (주소 → 화면)", () => {
  it("첫 화면: 큰 검색창, 위쪽 막대에는 작은 검색창 없음", () => {
    window.history.replaceState(null, "", "/");
    render(<App />);
    expect(screen.getByRole("heading", { name: /어디부터 바꿀까/ })).toBeInTheDocument();
    expect(screen.getAllByRole("searchbox")).toHaveLength(1);
  });
  it("계산기 페이지(들어갈 때 코드를 받는다 — 2026-12-03)", async () => {
    window.history.replaceState(null, "", "/calc");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "강화 계산기" })).toBeInTheDocument();
  });
  it("관리자 페이지", async () => {
    window.history.replaceState(null, "", "/admin");
    render(<App />);
    expect(await screen.findByRole("heading", { name: "관리자 도구" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "경매장 화면 연결" })).toBeInTheDocument();
  });
  it("캐릭터 주소면 캐릭터 화면을 불러오고, 주소가 바뀌면 따라간다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ character_class: "레테", level: 287, date: null,
      active_setting: { equipment: 1, hyper: 1, ability: 1 }, stat_attack: { engine: 1, api: 1 }, combat_power_reference: 1,
      equipment_presets: {}, excluded: [], profile: { name: "레테" }, ranking: [] }));
    window.history.replaceState(null, "", `/c/${encodeURIComponent("레테")}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "레테" })).toBeInTheDocument();
    await act(async () => { window.history.pushState(null, "", "/calc"); window.dispatchEvent(new PopStateEvent("popstate")); });   // 뒤로·앞으로 가기
    expect(screen.getByRole("heading", { name: "강화 계산기" })).toBeInTheDocument();
  });
});

describe("주소에 #이 없다(2026-12-02 사용자)", () => {
  it("예전 '#/c/…' 주소로 들어오면 새 주소로 바꿔 같은 화면을 연다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ character_class: "레테", level: 287, date: null,
      active_setting: { equipment: 1, hyper: 1, ability: 1 }, stat_attack: { engine: 1, api: 1 }, combat_power_reference: 1,
      equipment_presets: {}, excluded: [], profile: { name: "레테" }, ranking: [] }));
    window.history.replaceState(null, "", `/#/c/${encodeURIComponent("레테")}`);
    render(<App />);
    expect(await screen.findByRole("heading", { name: "레테" })).toBeInTheDocument();
    expect(window.location.hash).toBe("");
    expect(decodeURIComponent(window.location.pathname)).toBe("/c/레테");
  });
  it("사이트 안 링크를 누르면 새로 불러오지 않고 화면만 바꾼다", async () => {
    window.history.replaceState(null, "", "/");
    render(<App />);
    const { fireEvent } = await import("@testing-library/react");
    await act(async () => { fireEvent.click(screen.getAllByRole("link", { name: /계산기/ })[0]); });
    expect(window.location.pathname).toBe("/calc");
    expect(screen.getByRole("heading", { name: "강화 계산기" })).toBeInTheDocument();
  });
});

describe("본문으로 건너뛰기(2026-10-17 점검: 누르면 첫 화면으로 튕겼다)", () => {
  it("주소를 바꾸지 않고 본문으로 포커스만 옮긴다", async () => {
    window.history.replaceState(null, "", "/calc");
    render(<App />);
    const { fireEvent } = await import("@testing-library/react");
    fireEvent.click(screen.getByRole("link", { name: "본문으로 건너뛰기" }));
    expect(window.location.pathname).toBe("/calc");
    expect(document.activeElement).toBe(document.getElementById("main"));
  });
});

describe("탭 제목(2026-12-02 검색 등록)", () => {
  it("화면마다 다른 제목", () => {
    expect(titleFor({ page: "home" })).toBe("메이플 장비 최적화");
    expect(titleFor({ page: "character", name: "레테", tab: "upgrade" })).toBe("레테 업그레이드 — 메이플 장비 최적화");
    expect(titleFor({ page: "calc" })).toBe("스타포스·큐브 계산기 — 메이플 장비 최적화");
  });
  it("주소를 열면 문서 제목이 바뀐다", () => {
    window.history.replaceState(null, "", "/calc");
    render(<App />);
    expect(document.title).toBe("스타포스·큐브 계산기 — 메이플 장비 최적화");
  });
});

describe("화면이 바뀌면 초점을 본문으로(2026-12-03 프론트 리뷰)", () => {
  it("첫 화면은 초점을 옮기지 않고, 링크로 화면을 바꾸면 본문으로 옮긴다", async () => {
    window.history.replaceState(null, "", "/");
    render(<App />);
    expect(document.activeElement).not.toBe(document.getElementById("main"));
    const { fireEvent } = await import("@testing-library/react");
    await act(async () => { fireEvent.click(screen.getAllByRole("link", { name: /계산기/ })[0]); });
    expect(document.activeElement).toBe(document.getElementById("main"));
  });
});
