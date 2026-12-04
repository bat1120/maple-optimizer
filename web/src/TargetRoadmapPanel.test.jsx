import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import TargetRoadmapPanel from "./TargetRoadmapPanel.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); document.documentElement.removeAttribute("data-mapleopt-ext"); });

const ok = (body) => ({ ok: true, status: 200, json: async () => body });
const DATA = {
  current_ratio: 100, target_ratio: 120, needed_multiplier: 1.2, reached: false, final_ratio: 118.7,
  total_cost_text: "1129억", hexa_core_multiplier: 1.02, equipment_steps: 2, events: { label: "이벤트 없음" }, note: "추정",
  steps: [
    { slot: "펜던트", path: "스타포스", name: "도미네이터 펜던트", from_star: 15, to_star: 16, delta_pct: 0.4, cost_text: "5000만",
      ratio_after: 100.4, total_cost_text: "5000만" },
    { slot: "HEXA 코어", path: "HEXA 코어", name: "화중군자 VI 1→2레벨", delta_pct: 0.47, cost_text: "2억 6600만",
      ratio_after: 100.87, total_cost_text: "3억 1600만" },
    { slot: "심볼", path: "심볼", name: "어센틱심볼 : 세르니움", from_level: 9, to_level: 10, delta_pct: 0.3, cost_text: "7억 900만",
      ratio_after: 101.17, total_cost_text: "10억 2500만", remaining_symbols: 263 },
  ],
  scouter: { v: 1, slot: "로드맵", from: "지금 템", to: "목표 실딜 +20% 로드맵", name: "천지만물렌", job: "렌", level: 284,
             rows: { main: ["STR"], sub: ["DEX"], attack: "공격력" }, fields: { "STR|기본": 10 }, ied_add: [], ied_remove: [] },
};

async function run() {
  const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
  render(<TargetRoadmapPanel name="천지만물렌" defense={300} />);
  fireEvent.change(screen.getByLabelText("목표 실딜(+%)"), { target: { value: "20" } });
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "로드맵 만들기" })); });
  return f;
}

describe("목표 실딜 로드맵 패널", () => {
  it("목표 실딜로 로드맵을 불러와 단계별 누적 실딜(지금=100 기준)과 비용을 보여 준다", async () => {
    const f = await run();
    expect(f.mock.calls[0][0]).toContain("/target-roadmap?");
    expect(f.mock.calls[0][0]).toContain("target_gain=20");
    const rows = within(screen.getByRole("table", { name: "목표 실딜 로드맵" })).getAllByRole("row");
    expect(rows[1]).toHaveTextContent("도미네이터 펜던트 15→16성");
    expect(rows[1]).toHaveTextContent("+0.40%");
    expect(screen.getByText("+18.70%")).toBeInTheDocument();
    expect(rows[3]).toHaveTextContent("심볼 · 어센틱심볼 : 세르니움 9→10레벨");
    expect(rows[3]).toHaveTextContent("심볼 263개");
  });
  it("MapleScouter에 자동으로 넣어 배율을 읽는 버튼은 없다(2026-10-13, 운영자 연동 불가)", async () => {
    document.documentElement.setAttribute("data-mapleopt-ext", "0.1.0");
    await run();
    expect(screen.queryByRole("button", { name: /진짜 배율 보기/ })).toBeNull();
    expect(screen.queryByText(/크롬 확장/)).toBeNull();
  });
  it("[변화량 복사] — 로드맵 장비 변화(큐브·스타포스·HEXA 스탯·심볼)를 사람이 읽는 글로 복사한다", async () => {
    const writeText = vi.fn().mockResolvedValue();
    Object.assign(navigator, { clipboard: { writeText } });
    await run();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "변화량 복사" })); });
    const text = writeText.mock.calls[0][0];
    expect(text).toContain("로드맵: 지금 템 → 목표 실딜 +20% 로드맵");
    expect(text).toContain("STR +10");
    expect(text).not.toContain("MAPLEOPT1");
  });
});

describe("목표 실딜 로드맵 — 우리 계산값(2026-12-04 사용자: MapleScouter 배율 대신)", () => {
  it("다른 사이트 배율을 넣는 칸·보스 칸이 없고, 페이지 위쪽 보스로 계산한다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<TargetRoadmapPanel name="천지만물렌" defense="kalos-extreme" />);
    expect(screen.queryByLabelText("지금 배율(%)")).toBeNull();
    expect(screen.queryByLabelText("보스")).toBeNull();
    expect(screen.queryByText(/MapleScouter/)).toBeNull();
    expect(screen.getByText(/우리 계산값이에요/)).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "로드맵 만들기" })); });
    expect(f.mock.calls[0][0]).toContain("boss=kalos-extreme");
    expect(f.mock.calls[0][0]).toContain("target_gain=30");
    expect(f.mock.calls[0][0]).not.toContain("current_ratio");
  });
  it("단계 상한에서 멈추면 '불가능'이 아니라 상한이라고 알린다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, stopped_at_max_steps: true }));
    render(<TargetRoadmapPanel name="천지만물렌" defense={300} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "로드맵 만들기" })); });
    expect(screen.getByText(/단계 수 상한/)).toBeInTheDocument();
  });
  it("목표를 비우면 단추가 왜 안 눌리는지 적는다", () => {
    render(<TargetRoadmapPanel name="내신부레테" defense={300} />);
    expect(screen.getByRole("button", { name: "로드맵 만들기" })).toBeEnabled();   // 기본 +30%
    fireEvent.change(screen.getByLabelText("목표 실딜(+%)"), { target: { value: "" } });
    expect(screen.getByRole("button", { name: "로드맵 만들기" })).toBeDisabled();
    expect(screen.getByText(/0보다 크게 넣으면 단추가 눌려요/)).toBeInTheDocument();
  });
});
