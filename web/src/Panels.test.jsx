import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { CraftPanel, CubePanel, OptimizePanel, StarforcePanel } from "./Panels.jsx";

function mockFetch(body, status = 200) {
  return vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: status < 400, status, json: async () => body });
}
const sent = (f) => JSON.parse(f.mock.calls[0][1].body);
const set = (label, value) => fireEvent.change(screen.getByLabelText(label), { target: { value } });

afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("starforce panel", () => {
  it("입력을 보내고 평균·분포를 억 단위로 보여준다", async () => {
    const f = mockFetch({ exact_mean: 17_887_000_000, distribution: { mean: 1.79e10, median: 1.63e10, p75: 2.29e10, p90: 3.0e10 }, note: "n" });
    render(<StarforcePanel />);
    set("장비 레벨", "200"); set("시작 성", "0"); set("목표 성", "22"); set("파괴 시 비용", "30억");
    fireEvent.click(screen.getByLabelText("30% 할인"));
    fireEvent.click(screen.getByRole("button", { name: "스타포스 계산" }));
    expect(await screen.findByText(/평균 178억 8700만/)).toBeInTheDocument();
    expect(screen.getByText(/10명 중 9명은 300억 안에/)).toBeInTheDocument();   // p90 대신 유저 말로(2026-12-02)
    expect(screen.getByText(/절반은 163억 안에/)).toBeInTheDocument();
    expect(sent(f)).toMatchObject({ level: 200, start: 0, target: 22, destroy_cost: 3_000_000_000, conditions: { discount30: true } });
  });

  it("캐릭터 화면에서는 낀 장비로 레벨·시작 성·목표 성을 채운다(2026-12-03)", () => {
    const f = mockFetch({});
    render(<StarforcePanel items={[
      { slot: "장갑", name: "에테르넬 메이지글러브", level: 250, starforce: 17 },
      { slot: "모자", name: "도전자의 모자", level: 140, starforce: 22 },
      { slot: "엠블렘", name: "미트라의 분노", level: 200, starforce: 0 },   // 스타포스 없는 칸은 목록에 없다
    ]} />);
    const pick = screen.getByLabelText("내 장비로 채우기");
    expect([...pick.options].map((o) => o.textContent)).toEqual(["직접 입력", "장갑 · 에테르넬 메이지글러브 (250제 17성)", "모자 · 도전자의 모자 (140제 22성)"]);
    fireEvent.change(pick, { target: { value: "장갑" } });
    expect([screen.getByLabelText("장비 레벨").value, screen.getByLabelText("시작 성").value, screen.getByLabelText("목표 성").value]).toEqual(["250", "17", "22"]);
    fireEvent.change(pick, { target: { value: "모자" } });
    expect([screen.getByLabelText("장비 레벨").value, screen.getByLabelText("시작 성").value, screen.getByLabelText("목표 성").value]).toEqual(["140", "22", "23"]);
    expect(f).not.toHaveBeenCalled();   // 고르기만 해서는 계산하지 않는다
  });

  it("/calc 페이지(장비 없음)에는 고르기 칸이 없다", () => {
    render(<StarforcePanel />);
    expect(screen.queryByLabelText("내 장비로 채우기")).toBeNull();
  });

  it("목표 성이 시작 성 이하면 서버를 부르지 않고 안내한다", () => {
    const f = mockFetch({});
    render(<StarforcePanel />);
    set("시작 성", "22"); set("목표 성", "17");
    fireEvent.click(screen.getByRole("button", { name: "스타포스 계산" }));
    expect(f).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("목표 성");
  });
});

describe("cube panel", () => {
  it("줄 수 조건을 보내고 확률·평균 횟수·메소를 보여준다", async () => {
    const f = mockFetch({ probability: 0.02765, cost_per_reset: 45_000_000, cubes: { mean: 36.2, median: 25, p75: 50, p90: 83 },
                          meso: { mean: 1_628_000_000, median: 1_125_000_000, p75: 2_250_000_000, p90: 3_735_000_000 } });
    const onResult = vi.fn();
    render(<CubePanel onResult={onResult} />);
    set("옵션", "BOSS"); set("조건", "lines"); set("값", "2");
    fireEvent.click(screen.getByRole("button", { name: "큐브 계산" }));
    expect(await screen.findByText(/2\.765%/)).toBeInTheDocument();
    expect(screen.getByText(/평균 36\.2회/)).toBeInTheDocument();
    expect(screen.getByText(/재설정 1번에 4500만/)).toBeInTheDocument();   // '1회 4500만'은 확률인지 비용인지 모호했다(2026-12-03)
    expect(sent(f)).toMatchObject({ table: "레전드리/무기/200", lines_at_least: { BOSS: 2 } });
    expect(onResult).toHaveBeenCalledWith({ probability: 0.02765, cost: 45_000_000 });
  });

  it("부위·장비 레벨로 확률표와 레벨을 고른다(2026-12-03 화면 평가 31회차: 무기 200제만 됐다)", async () => {
    const f = mockFetch({ probability: 0.01, cost_per_reset: 50_000_000, cubes: { mean: 100, median: 69, p75: 138, p90: 230 }, meso: { mean: 1, median: 1, p75: 1, p90: 1 } });
    render(<CubePanel />);
    set("부위", "장갑"); set("장비 레벨", "250"); set("옵션", "CD"); set("조건", "lines"); set("값", "2");
    fireEvent.click(screen.getByRole("button", { name: "큐브 계산" }));
    await screen.findByText(/1\.000%/);
    expect(sent(f)).toMatchObject({ table: "레전드리/장갑/250", level: 250, lines_at_least: { CD: 2 } });
  });

  it("에디셔널을 고르면 에디 표로 보내고 비용 출처를 적는다(2026-12-03 화면 평가 32회차)", async () => {
    const f = mockFetch({ probability: 0.01, cost_per_reset: 88_000_000, kind: "에디", cubes: { mean: 100, median: 69, p75: 138, p90: 230 }, meso: { mean: 1, median: 1, p75: 1, p90: 1 } });
    render(<CubePanel />);
    expect(screen.getByText(/나무위키 2026-09-29/)).toBeTruthy();
    set("종류", "에디"); set("옵션", "ATK"); set("조건", "lines"); set("값", "2");
    expect(screen.getByText(/나무위키 2026-10-04/)).toBeTruthy();
    expect(screen.queryByText(/2026-09-29/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "큐브 계산" }));
    await screen.findByText(/1\.000%/);
    expect(sent(f)).toMatchObject({ table: "에디/레전드리/무기/200", level: 200, lines_at_least: { ATK: 2 } });
  });

  it("장비 레벨 200 이하는 200 구간 표", async () => {
    const f = mockFetch({ probability: 0.01, cost_per_reset: 45_000_000, cubes: { mean: 100, median: 69, p75: 138, p90: 230 }, meso: { mean: 1, median: 1, p75: 1, p90: 1 } });
    render(<CubePanel />);
    set("부위", "모자"); set("장비 레벨", "160");
    fireEvent.click(screen.getByRole("button", { name: "큐브 계산" }));
    await screen.findByText(/1\.000%/);
    expect(sent(f)).toMatchObject({ table: "레전드리/모자/200", level: 160 });
  });

  it("합 조건은 sum_at_least로 보낸다", async () => {
    const f = mockFetch({ probability: 0.007, cost_per_reset: 45_000_000, cubes: { mean: 140, median: 99, p75: 198, p90: 328 }, meso: { mean: 1, median: 1, p75: 1, p90: 1 } });
    render(<CubePanel />);
    set("옵션", "MATK"); set("조건", "sum"); set("값", "21");
    fireEvent.click(screen.getByRole("button", { name: "큐브 계산" }));
    await screen.findByText(/0\.700%/);
    expect(sent(f).sum_at_least).toEqual([{ key: "MATK", percent: true, value: 21 }]);
  });
});

describe("craft panel", () => {
  it("잠재 결과를 옮긴 칸은 읽기 좋게 줄여 보이고, 계산에는 원래 값을 쓴다(2026-12-03 화면 평가 31회차)", async () => {
    const f = mockFetch({ price: 2e10, craft_mean: 2e10, distribution: { mean: 2e10, median: 2e10, p75: 2e10, p90: 2e10 },
                          ratio_to_mean: 1, prob_craft_costs_more: 0.5, note: "n" });
    render(<CraftPanel initialCube={{ probability: 0.0025799957132470, cost: 50_000_000 }} />);
    expect(screen.getByLabelText("목표 잠재 1회 확률(%)")).toHaveValue("0.258");
    expect(screen.getByLabelText("재설정 1회 가격")).toHaveValue("5000만");
    set("매물 가격", "200억");
    fireEvent.click(screen.getByRole("button", { name: "직작 비교" }));
    await screen.findByText(/직작 평균의 100\.0%/);
    expect(sent(f)).toMatchObject({ cube_p: 0.0025799957132470, cube_cost: 50_000_000 });
    set("목표 잠재 1회 확률(%)", "1");                      // 고치면 고친 값
    fireEvent.click(screen.getByRole("button", { name: "직작 비교" }));
    await waitFor(() => expect(f.mock.calls).toHaveLength(2));
    expect(JSON.parse(f.mock.calls[1][1].body).cube_p).toBe(0.01);
  });

  it("매물 가격의 직작 대비 위치를 보여준다", async () => {
    const f = mockFetch({ price: 2e10, craft_mean: 2.16e10, distribution: { mean: 2.16e10, median: 2.0e10, p75: 2.7e10, p90: 3.4e10 },
                          ratio_to_mean: 0.926, prob_craft_costs_more: 0.499, note: "추옵(환불) 비용 미포함" });
    render(<CraftPanel initialCube={{ probability: 0.02765, cost: 45_000_000 }} />);
    set("매물 가격", "200억"); set("베이스 템 가격", "20억"); set("장비 레벨", "200"); set("목표 성", "22"); set("파괴 시 비용", "30억");
    fireEvent.click(screen.getByRole("button", { name: "직작 비교" }));
    expect(await screen.findByText(/직작 평균의 92\.6%/)).toBeInTheDocument();
    expect(screen.getByText(/49\.9% 확률로 이 가격보다 더/)).toBeInTheDocument();
    expect(screen.getByText(/추옵\(환불\) 비용 미포함/)).toBeInTheDocument();
    expect(screen.queryByText(/베이스 템 가격을 비워/)).toBeNull();      // 넣었으면 안 붙는다
    expect(sent(f)).toMatchObject({ price: 2e10, base_price: 2e9, cube_p: 0.02765, cube_cost: 45_000_000, target_star: 22 });
  });

  it("잠재 칸이 비면 예시와 안내를 보여 주고 큐브 없이 보낸다(2026-12-03 화면 평가 26회차)", async () => {
    const f = mockFetch({ ratio_to_mean: 1, craft_mean: 2e10, prob_craft_costs_more: 0.5, distribution: { mean: 2e10, median: 2e10, p75: 2e10, p90: 2e10 }, note: "n" });
    render(<CraftPanel />);
    expect(screen.getByLabelText("목표 잠재 1회 확률(%)")).toHaveAttribute("placeholder", "예: 2.5");
    expect(screen.getByText(/비워 두면 큐브 없이 스타포스만/)).toBeInTheDocument();
    set("매물 가격", "200억");
    fireEvent.click(screen.getByRole("button", { name: "직작 비교" }));
    await screen.findByText(/직작 평균의 100\.0%/);
    expect(sent(f)).toMatchObject({ cube_p: 0, cube_cost: 0 });
    // 2026-12-03 현실 검증: 베이스 템 가격을 비우면 0으로 계산한다는 말이 없었다
    expect(screen.getByRole("note")).toHaveTextContent("베이스 템 가격을 비워 0으로 계산했어요");
  });
});

describe("optimize panel", () => {
  it("예산과 매물 목록으로 추천 순서를 보여준다", async () => {
    const f = mockFetch({ setting: { equipment: 2, hyper: 3, ability: 2, union: 3, link: 2 }, budget: 5e9, spent: 4e9, gain_pct: 2.006,
                          actions: [{ slot: "반지1", name: "더 센 반지", cost: 4e9 }] });
    const listings = [{ slot: "반지1", part: "반지", name: "더 센 반지", total: {}, potentials: [], price: 4e9, resale: 0 }];
    render(<OptimizePanel name="내신부레테" listings={listings} defense={300} />);
    set("예산", "50억");
    fireEvent.click(screen.getByRole("button", { name: "최적화" }));
    expect(await screen.findByText(/1\. 반지1 · 더 센 반지 · 40억/)).toBeInTheDocument();
    expect(screen.getByText(/실딜 \+2\.006%/)).toBeInTheDocument();
    expect(f.mock.calls[0][0]).toBe(`/api/character/${encodeURIComponent("내신부레테")}/optimize`);
    expect(sent(f)).toMatchObject({ budget: 5e9, boss_defense: 300, candidates: listings });
  });

  it("매물이 없으면 안내만 한다", () => {
    const f = mockFetch({});
    render(<OptimizePanel name="x" listings={[]} defense={300} />);
    fireEvent.click(screen.getByRole("button", { name: "최적화" }));
    expect(f).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent("매물");
  });
});
