import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import PlanPanel, { GLOSSARY, buyable, effPct, stepLabel, stepSub } from "./PlanPanel.jsx";
import { resetAbbrForTest } from "./abbr.js";
import { resetIconsForTest } from "./icons.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); swapRows = []; resetAbbrForTest(); resetIconsForTest(); });

const cube = { slot: "하의", path: "큐브", kind: "잠재", grade: "레전드리", lines_good: 2, name: "도전자의 하의", route: "경매장",
  target: ["INT +12%", "INT +9%"], cost_text: "30억 4736만", total_cost_text: "36억 4874만", per_100m: 0.0172, delta_pct: 0.52, gain_pct_after: 1.45 };
const plan = {
  budget_text: null, spent_text: "36억 4874만", left_text: null, gain_pct: 1.45, next_step: null, note: "비용은 평균 기대값이에요.",
  steps: [
    { slot: "귀고리", path: "추옵", name: "에스텔라 이어링", cost_text: "4395만", total_cost_text: "4395만", per_100m: 0.3537, delta_pct: 0.156, gain_pct_after: 0.156 },
    { slot: "장갑", path: "스타포스", name: "에테르넬 메이지글러브", from_star: 15, to_star: 16, cost_text: "4억 9743만",
      total_cost_text: "5억 4138만", per_100m: 0.1287, delta_pct: 0.64, gain_pct_after: 0.797 },
    cube,
    { slot: "무기", path: "큐브", kind: "에디", grade: "레전드리", lines_good: 2, name: "제네시스 카르타", route: "큐브",
      target: ["마력 +12%", "마력 +9%"], cost_text: "185억 6870만", total_cost_text: "222억 1744만", per_100m: 0.019, delta_pct: 3.5, gain_pct_after: 5.0 },
  ],
};
const budgeted = { ...plan, budget_text: "50억", spent_text: "47억 7020만", left_text: "2억 2979만", gain_pct: 3.9299,
  next_step: { slot: "보조무기", path: "큐브", kind: "잠재", grade: "레전드리", lines_good: 3, route: "경매장", cost_text: "105억 8996만", short_text: "103억 6016만" } };
// 템 아이콘 표(2026-12-02 사용자: 글자만 말고 그림으로) — 넥슨 아이콘 주소 꼴
const ICONS = { "에스텔라 이어링": "https://open.api.nexon.com/static/maplestory/item/icon/EAR" };
// 계획 요청에는 bodies를 차례로 준다. '템을 바꾸면'(/swaps, 2026-11-30)은 따로 — 기본은 후보 없음
let swapRows = [];
const mock = (...bodies) => {
  const queue = [...bodies];
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => {
    if (String(url).includes("/swaps")) return { ok: true, status: 200, json: async () => ({ swaps: swapRows }) };
    if (String(url).includes("/item-icons")) return { ok: true, status: 200, json: async () => ({ icons: ICONS }) };
    if (String(url).includes("/item-abbr")) return { ok: true, status: 200, json: async () => ({ abbr: { "고통의 근원": "고근", "도미네이터 펜던트": "도미" } }) };
    return queue.length ? { ok: true, status: 200, json: async () => queue.shift() } : undefined;
  });
};
const planCalls = (f) => f.mock.calls.filter(([u]) => String(u).includes("/budget-roadmap"));
const rows = () => within(screen.getByRole("list", { name: "할 순서" })).getAllByRole("listitem").filter((li) => li.classList.contains("plan-row"));

describe("PlanPanel — 템 아이콘(2026-12-02 사용자: 글자만 말고 그림으로)", () => {
  it("표에 있는 템은 줄 앞에 넥슨 아이콘을 붙이고, 없는 템은 글자만", async () => {
    mock(plan);
    render(<PlanPanel name="레테" defense={300} />);
    const row = (await screen.findByText("에스텔라 이어링 추옵 재설정")).closest("li");
    await waitFor(() => expect(row.querySelector("img.item-icon")).toHaveAttribute("src", ICONS["에스텔라 이어링"]));
    const glove = screen.getByText(/에테르넬 메이지글러브 15→16성/).closest("li");
    expect(glove.querySelector("img.item-icon")).toBeNull();
  });
});

describe("PlanPanel — 이어지는 강화(2026-12-02 화면 평가 14회차)", () => {
  it("같은 템의 다음 성(20→21)은 앞 단계 번호를 적는다 — 효율이 더 높아 순서가 틀린 것처럼 보이지 않게", async () => {
    const st = (from, to, per) => ({ slot: "반지4", path: "스타포스", name: "황홀한 악몽", from_star: from, to_star: to, cost_text: "1억",
                                      total_cost_text: "1억", per_100m: per, delta_pct: 0.1, gain_pct_after: 0.1 });
    mock({ ...plan, steps: [st(18, 19, 0.007), st(19, 20, 0.004), st(20, 21, 0.006)] });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("황홀한 악몽 20→21성");
    const r = rows();
    expect(r[0].textContent).not.toContain("번 다음에");
    expect(r[1].textContent).toContain("1번 다음에");
    expect(r[2].textContent).toContain("2번 다음에");
  });

  it("앞에서 고른 같은 부위 큐브를 더 높은 등급으로 바꾸는 줄은 '앞 단계 대신 · 더 드는 만큼만'이라고 적는다", async () => {
    // 2026-12-06 사용자: '잠재는 에픽으로 되어있던데?' — 에픽에 묶이지 않고 뒤에 레전드리로 바꾸는 줄이 온다
    const c = (grade, extra) => ({ ...cube, slot: "신발", name: "아케인셰이드 시프슈즈", grade, target: ["올스탯 +9%", "올스탯 +6%"],
                                   cost_text: "1억", total_cost_text: "1억", per_100m: 0.02, delta_pct: 0.5, gain_pct_after: 0.5, ...extra });
    mock({ ...plan, steps: [c("에픽"), c("레전드리", { replaces: true })] });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("아케인셰이드 시프슈즈 잠재 레전드리 2줄");
    const r = rows();
    expect(r[0].textContent).not.toContain("앞 단계 대신");
    expect(r[1].textContent).toContain("앞 단계 대신 · 더 드는 만큼만 · 신발 · 올스탯 +9% / 올스탯 +6%");
  });

  it("주흔작·놀긍 떡작 줄을 보여 주고, 뒤에서 바뀌는 주문서 줄에는 '건너뛰고 N번째 단계로'라고 적는다", async () => {
    // 2026-12-06 사용자: 떡작도 넣어봐 — 주문서는 되돌릴 수 없어 앞 줄을 따라 하면 손해다
    const base = { slot: "신발", name: "아케인셰이드 시프슈즈", cost_text: "1억", total_cost_text: "1억", per_100m: 0.02, delta_pct: 0.5, gain_pct_after: 0.5 };
    mock({ ...plan, steps: [
      { ...base, path: "주흔작", pct: 100, stat: "STR", stat_any: "STR·DEX·LUK", slots: 8, traces: 2800, replaced_by: 2 },
      { ...base, path: "리턴작", mode: "남은 칸", slots: 8, chaos_pct: 60, whites: 5.333, replaces: true },
      { ...base, slot: "장갑", name: "아케인셰이드 시프글러브", path: "주흔작", pct: 15, slots: 8, traces: 964267, whites: 45.33 },
      { ...cube, slot: "모자", name: "에테르넬 시프반다나", grade: "에픽", cost_text: "1억", total_cost_text: "1억", per_100m: 0.02, gain_pct_after: 0.5, replaced_by: 9 },
    ] });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("아케인셰이드 시프슈즈 주흔 100% STR·DEX·LUK 중 하나작 8칸");
    expect(screen.getByText("아케인셰이드 시프슈즈 놀긍 60% 떡작 8칸")).toBeInTheDocument();
    expect(screen.getByText("아케인셰이드 시프글러브 주흔 15% 공/마작 8칸")).toBeInTheDocument();
    const r = rows();
    expect(r[0].textContent).toContain("주문서는 되돌릴 수 없어요 — 이 줄은 건너뛰고 2번째 단계로 바로");
    expect(r[1].textContent).toContain("앞 단계 대신 · 더 드는 만큼만 · 신발 · 남은 칸 · 실패 칸은 순백으로 복구(평균 5.3장)");
    expect(r[2].textContent).toContain("장갑 · 주흔 964,267개 · 실패 칸은 순백으로 복구(평균 45.3장)");
    expect(r[3].textContent).toContain("9번째 단계에서 더 높은 등급으로 이어서 돌려요");
  });
});

describe("PlanPanel — 계획 하나", () => {
  it("메소를 넣지 않아도 효율 순서가 바로 나오고, 큰 숫자는 1억 메소당 효율이다", async () => {
    const f = mock(plan);
    render(<PlanPanel name="레테" defense={300} />);
    expect(await screen.findByText("에스텔라 이어링 추옵 재설정")).toBeInTheDocument();
    expect(planCalls(f)[0][0]).toContain("/budget-roadmap?");
    expect(planCalls(f)[0][0]).not.toContain("budget=");
    const first = rows()[0];
    expect(first.querySelector(".plan-eff")).toHaveTextContent("+0.354%");
    expect(first).toHaveTextContent("게임에서 추가옵션 재설정");
    expect(screen.queryByText(/까지 올릴 수 있어요/)).toBeNull(); // 메소를 넣기 전에는 예산 결론이 없다
  });

  it("가진 메소를 넣으면 메소로 바꿔 보내고, 어디까지 오르는지 결론을 먼저 보여 준다", async () => {
    const f = mock(plan, budgeted);
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    expect(await screen.findByText("+3.93%")).toBeInTheDocument();
    expect(planCalls(f)[1][0]).toContain("budget=5000000000");
    expect(screen.getByText(/47억 7020만 사용 · 2억 2979만 남음/)).toBeInTheDocument();
    expect(screen.queryByText(/주스탯으로 치면/)).toBeNull();                    // 서버가 값을 주지 않으면 적지 않는다
    // 예산이 모자란 다음 목표는 같은 목록의 마지막 줄 — 경매장에서 살 수 있으면 예산 안의 매물을 찾아볼 수 있다
    const next = rows().at(-1);
    expect(next.querySelector(".plan-no")).toHaveTextContent("다음");
    expect(next).toHaveTextContent("103억 6016만 더 있으면 할 수 있어요");
    expect(within(next).getByRole("button", { name: "경매장에서 찾기" })).toBeInTheDocument();
  });

  it("예산 밖 다음 줄이 추옵이면 '큐브'라고 적지 않는다(2026-12-03 운영)", async () => {
    mock({ ...budgeted, next_step: { slot: "펜던트", name: "데이브레이크 펜던트", path: "추옵", per_100m: 0.053, cost_text: "2억 10만", short_text: "7020만" } });
    render(<PlanPanel name="내신부레테" defense={300} budget={5_000_000_000} />);
    await screen.findByText(/47억 7020만 사용/);
    const next = rows().at(-1);
    expect(next.querySelector(".plan-no")).toHaveTextContent("다음");
    expect(next).toHaveTextContent("데이브레이크 펜던트 추옵 재설정");
    expect(next).toHaveTextContent("7020만 더 있으면 할 수 있어요");
    expect(next.textContent).not.toMatch(/큐브/);
  });

  it("금액을 읽을 수 없으면 서버를 부르지 않고 적는 법을 알려 준다", async () => {
    const f = mock(plan);
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "많이" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    expect(screen.getByRole("alert")).toHaveTextContent("50억");
    expect(planCalls(f)).toHaveLength(1);
  });

  it("경매장에서 살 수 있는 줄만 [경매장에서 찾기] — 누르면 2단계 조건, 공유를 누르면 그 줄 바로 아래에 공유 칸", async () => {
    mock(plan);
    const onEvaluate = vi.fn();
    const stages = [];
    render(<PlanPanel name="레테" defense={300} onEvaluate={onEvaluate} onStage={(n) => stages.push(n)} watch={<div>화면 공유 칸</div>} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    expect(screen.getAllByRole("button", { name: "경매장에서 찾기" })).toHaveLength(1);   // 추옵·스타포스·구매 불가 템에는 없다
    expect(within(rows()[3]).getByRole("link", { name: "큐브 비용 계산" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "경매장에서 찾기" }));
    const row = rows()[2];
    expect(row).toHaveTextContent("2단계");
    expect(within(row).getByRole("list", { name: "경매장 검색 조건" })).toHaveTextContent("옵션 1INT +12% 이상");
    expect(row).toHaveTextContent("30억 4736만보다 싸면 사는 쪽이");
    fireEvent.click(within(row).getByRole("button", { name: "화면 공유 칸 열기" }));
    expect(onEvaluate).toHaveBeenCalledWith(cube);
    expect(stages).toEqual([1, 2, 3]);
    const watch = screen.getByText("화면 공유 칸").closest("li");
    expect(Number(watch.style.order)).toBe(Number(row.style.order) + 1);   // 누른 줄 바로 아래
  });

  it("단계가 많으면 처음 6개만 보이고, 눌러서 모두 본다", async () => {
    const many = Array.from({ length: 9 }, (_, i) => ({ slot: `부위${i}`, path: "추옵", name: `템${i}`, cost_text: "1억", total_cost_text: `${i + 1}억`, per_100m: 0.1, gain_pct_after: i + 1 }));
    mock({ ...plan, steps: many });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("템0 추옵 재설정");
    expect(rows()).toHaveLength(6);
    fireEvent.click(screen.getByRole("button", { name: "9단계 모두 보기" }));
    expect(rows()).toHaveLength(9);
  });

  it("경매장에서 살 수 있는 첫 줄은 뒤쪽에 있어도 보인다(번호는 그대로) — 2~4단계로 갈 길", async () => {
    const many = Array.from({ length: 9 }, (_, i) => ({ slot: `부위${i}`, path: "추옵", name: `템${i}`, cost_text: "1억", total_cost_text: `${i + 1}억`, per_100m: 0.1, gain_pct_after: i + 1 }));
    mock({ ...plan, steps: [...many, cube] });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("템0 추옵 재설정");
    const list = rows();
    expect(list).toHaveLength(7);
    expect(list[6]).toHaveTextContent("도전자의 하의 잠재 레전드리 2줄");
    expect(list[6].querySelector(".plan-no")).toHaveTextContent("10");
    expect(list[6]).toHaveClass("after-gap");
    expect(list[6].dataset.gap).toMatch(/^7~9번은 '모두 보기'에 있어요/);
    expect(within(list[6]).getByRole("button", { name: "경매장에서 찾기" })).toBeInTheDocument();
  });

  // 2026-11-25 운영 화면: 건너뛴 줄이 하나일 때 '7~7번'이라고 나왔다
  it("건너뛴 줄이 하나면 '7번'이라고 적는다", async () => {
    const many = Array.from({ length: 7 }, (_, i) => ({ slot: `부위${i}`, path: "추옵", name: `템${i}`, cost_text: "1억", total_cost_text: `${i + 1}억`, per_100m: 0.1, gain_pct_after: i + 1 }));
    mock({ ...plan, steps: [...many, cube] });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("템0 추옵 재설정");
    expect(rows()[6].dataset.gap).toMatch(/^7번은 '모두 보기'에 있어요/);
  });

  it("계획에 경매장에서 살 수 있는 줄이 없으면 '경매장에서 찾는다면' 줄을 붙인다(계획에 있으면 안 붙인다)", async () => {
    const only = plan.steps.slice(0, 2);
    mock({ ...plan, steps: only, auction_pick: cube });
    const { unmount } = render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    const last = rows().at(-1);
    expect(last.querySelector(".plan-no")).toHaveTextContent("경매장");
    expect(last).toHaveTextContent("경매장에서 찾는다면 이것부터");
    expect(within(last).getByRole("button", { name: "경매장에서 찾기" })).toBeInTheDocument();
    unmount();
    mock({ ...plan, auction_pick: cube });   // 계획 안에 이미 살 수 있는 줄이 있다
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    expect(rows().some((li) => li.querySelector(".plan-no").textContent === "경매장")).toBe(false);
  });

  it("메소를 넣었으면 그 메소로 하는 줄을 전부 보여 준다(접지 않는다)", async () => {
    const many = Array.from({ length: 9 }, (_, i) => ({ slot: `부위${i}`, path: "추옵", name: `템${i}`, cost_text: "1억", total_cost_text: `${i + 1}억`, per_100m: 0.1, gain_pct_after: i + 1 }));
    mock({ ...budgeted, steps: many, next_step: null });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("템0 추옵 재설정");
    expect(rows()).toHaveLength(9);
    expect(screen.queryByRole("button", { name: /모두 보기/ })).toBeNull();
  });

  it("계획이 비면 새 장비부터 맞추라고 알려 준다(기본 장비만 낀 캐릭터)", async () => {
    mock({ ...plan, steps: [], next_step: null, auction_pick: null });
    render(<PlanPanel name="레테" defense={100} />);
    expect(await screen.findByText("지금 낀 장비로는 강화해서 올릴 단계가 없어요")).toBeInTheDocument();
    expect(screen.getByText(/방어구 세트 조합/)).toBeInTheDocument();
  });

  it("1억 메소당 효율은 값이 크면 소수 자리를 줄인다(줄이 넘치지 않게)", () => {
    expect([effPct(0.354), effPct(68.062), effPct(218.635)]).toEqual(["+0.354%", "+68.1%", "+219%"]);
    expect([effPct(-0.12), effPct(0)]).toEqual(["-0.120%", "+0.000%"]);   // "+-0.12%"가 되지 않는다
  });

  it("방어율이 바뀌면 늦게 온 옛 요청의 오류는 보여 주지 않는다", async () => {
    let failOld;
    vi.spyOn(globalThis, "fetch").mockImplementation((url) => (String(url).includes("/swaps") ? Promise.resolve({ ok: true, status: 200, json: async () => ({ swaps: [] }) })
      : String(url).includes("boss_defense=300")
      ? new Promise((r) => { failOld = () => r({ ok: false, status: 422, json: async () => ({ code: "NO_DAMAGE", message: "피해가 들어가지 않아요" }) }); })
      : Promise.resolve({ ok: true, status: 200, json: async () => plan })));
    const { rerender } = render(<PlanPanel name="레테" defense={300} />);
    rerender(<PlanPanel name="레테" defense={100} />);
    await screen.findByRole("list", { name: "할 순서" });
    await act(async () => { failOld(); });
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("list", { name: "할 순서" })).toBeInTheDocument();
  });

  // 2026-12-05 사용자: 고려할 게 많다 — 리턴작이 계획 단계로 들어가면 그 줄과, 같은 칸의 주문서 작·리턴작 목록에 몇 번째 단계인지
  it("계획에 든 리턴작 단계를 보여 주고, 같은 칸의 주문서 작·리턴작 목록에 '몇 번째 단계'를 붙인다", async () => {
    const chaosStep = { slot: "어깨장식", path: "리턴작", name: "아케인셰이드 메이지숄더", mode: "아크 이노센트 후 다시", slots: 2, target: 3,
      attempts: 8.08, traces: 24000, cost_text: "56억 5832만", total_cost_text: "60억", per_100m: 0.0011, delta_pct: 0.06, gain_pct_after: 1.5 };
    mock({ ...plan, steps: [...plan.steps, chaosStep],
      scrolls: [{ slot: "어깨장식", name: "아케인셰이드 메이지숄더", pct: 100, stat: "INT", left: 2, traces: 870, delta_pct: 0.05, delta_all: 0.05,
        per_success: { INT: 3 }, plan_step: 5 }],
      chaos: [{ slot: "어깨장식", name: "아케인셰이드 메이지숄더", mode: "아크 이노센트 후 다시", slots: 2, target: 3, attempts: 8.08, removed: {},
        traces: 24000, delta_pct: 0.06, cost: 56.6e8, cost_text: "56억 5832만", per_100m: 0.0011, six: null, plan_step: 5 }] });
    render(<PlanPanel name="레테" defense={300} />);
    expect(await screen.findByText("아케인셰이드 메이지숄더 놀긍 리턴작 · 공/마 3 이상")).toBeInTheDocument();
    expect(screen.getByText(/어깨장식 · 아크 이노센트 후 다시 2칸 · 평균 8번 · 아크 이노센트 주흔 24,000개 따로/)).toBeInTheDocument();
    expect(within(screen.getByLabelText("놀긍 리턴작")).getByText(/위 계획 5번째 단계에 들어 있어요/)).toBeInTheDocument();
    expect(within(screen.getByLabelText("주문서 작")).getByText(/위 계획은 이 칸을 5번째 단계 리턴작으로 써요\(둘 중 하나\)/)).toBeInTheDocument();
  });

  // 2026-12-05 사용자: 6리턴작 같은 것도 — 다 바른 템은 아크 이노센트로 초기화하고 다시까지
  it("'놀긍 리턴작'을 목표·평균 횟수·메소·아크 이노센트 주흔·계획 몇 번째쯤인지와 함께 보여 준다", async () => {
    mock({ ...plan, chaos: [
      { slot: "모자", name: "에테르넬 시프반다나", mode: "남은 칸", slots: 12, target: 3, attempts: 48.5, removed: {}, traces: 0,
        delta_pct: 2.584, cost: 339e8, cost_text: "339억", per_100m: 0.0762,
        six: { main: "INT", attempts: 3409.8, delta_pct: 4.1, cost: 23869e8, cost_text: "2조 3869억", per_100m: 0.0002 } },
      { slot: "펜던트", name: "도미네이터 펜던트", mode: "아크 이노센트 후 다시", slots: 5, target: 6, attempts: 84.3, removed: { LUK: 25 }, traces: 24000,
        delta_pct: 0.903, cost: 590e8, cost_text: "590억", per_100m: 0.0015, six: null },
    ] });
    render(<PlanPanel name="레테" defense={300} />);
    const box = await screen.findByLabelText("놀긍 리턴작");
    const items = within(box).getAllByRole("listitem").map((li) => li.textContent);
    expect(items[0]).toContain("에테르넬 시프반다나 · 남은 칸 12칸 · 공/마 3 이상 리턴");
    expect(items[0]).toContain("모자 · 평균 49번 · 339억");
    expect(items[0]).toContain("6/6(INT 6·공/마 6) 리턴이면 +4.10% · 평균 3410번 · 2조 3869억");
    expect(items[0]).toContain("+2.58%");
    expect(items[0]).toContain("1억당 +0.0762% · 계획 3번째 단계쯤이에요");      // 계획 4단계(0.3537·0.1287·0.0172·0.019) 중 앞의 둘만 더 높다
    expect(items[1]).toContain("도미네이터 펜던트 (도미) · 아크 이노센트 후 다시 5칸 · 공/마 6 리턴");
    expect(items[1]).toContain("590억 + 아크 이노센트 주흔 24,000개 · 지금 주문서 몫(LUK 25)은 지워져요");
    expect(items[1]).toContain("계획 4단계보다 낮아요");                     // 0.0015는 네 단계 모두보다 낮다
  });

  // 2026-12-05 사용자: 주문서 작 같은 건 업그레이드 계획에 안 뜬다
  it("남은 업그레이드 칸이 있으면 '주문서 작'을 기대 실딜·주흔 개수·주흔 1,000개당 값 기준과 함께 보여 준다", async () => {
    mock({ ...plan, scrolls: [
      { slot: "장갑", name: "아케인셰이드 시프글러브", left: 8, pct: 70, stat: null, per_success: { ATK: 2 }, traces: 6000, delta_pct: 0.4921, delta_all: 0.716 },
      { slot: "모자", name: "에테르넬 시프반다나", left: 12, pct: 100, stat: "STR", per_success: { STR: 3 }, traces: 10200, delta_pct: 0.33, delta_all: 0.33,
        best_if_all: { pct: 15, stat: "올스탯", delta_all: 1.106, probability_all: 1e-10 } },
      { slot: "반지3", name: "여명의 가디언 엔젤 링", left: 3, pct: 30, stat: "올스탯", per_success: { STR: 3 }, traces: null, delta_pct: 0.001, delta_all: 0.2 },
    ] });
    render(<PlanPanel name="레테" defense={300} />);
    const box = await screen.findByLabelText("주문서 작");
    const items = within(box).getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toHaveLength(2);                                             // +0.005% 미만은 뺀다
    expect(items[0]).toContain("아케인셰이드 시프글러브 · 70% 공격력 주흔 8장");
    expect(items[0]).toContain("장갑 · 남은 칸 8 · 다 성공하면 +0.72% · 주흔 6,000개");
    expect(items[0]).toContain("+0.49%");
    // 값 기준 = 실딜 ÷ 1억당 효율 ÷ (주흔 ÷ 1000): 0.4921 ÷ 0.3537 × 1억 ÷ 6 = 2318만
    expect(items[0]).toContain("주흔 1,000개당 2318만 이하면 1번보다");
    expect(items[1]).toContain("100% STR 주흔 12장");
    expect(items[1]).toContain("100% 확정");
    expect(items[1]).toContain("15% 올스탯 주흔으로 다 성공하면 +1.11%");             // 순백으로 끝까지 노리는 경우의 위쪽 값
    expect(box.textContent).toContain("모두 합쳐 +0.82%");
  });

  // 2026-11-30 사용자: "가지고 있는 템 기준뿐이다 — 템을 바꿨을 때(칠흑 같은 다른 세트 효과)도", "샤타포스가 적용이 안 되어 있다"
  it("계획 아래에 '템을 바꾸면'을 세트 효과 변화·실딜·얼마 이하면 이득인지와 함께 보여 준다", async () => {
    swapRows = [
      { slot: "펜던트2", name: "고통의 근원", starforce: 15, same: 3.9712, current: { name: "도미네이터 펜던트" }, potential: { none: -0.7509 },
        set_change: [{ set: "보스 장신구 세트", before: 5, after: 4 }, { set: "칠흑의 보스 세트", before: 3, after: 4 }] },
      { slot: "펜던트2", name: "카오스 혼테일의 목걸이", starforce: 15, same: 0.5, current: { name: "도미네이터 펜던트" }, set_change: [], potential: { none: null } },
      { slot: "벨트", name: "몽환의 벨트", starforce: 18, same: 2.0, current: { name: "분노한 자쿰의 벨트" }, set_change: [], potential: { none: 0.3 } },
      { slot: "반지1", name: "실버블라썸 링", starforce: 10, same: -1.2, current: { name: "마이스터링" }, set_change: [], potential: { none: null } },
    ];
    const f = mock(plan);
    render(<PlanPanel name="레테" defense={300} />);
    const box = await screen.findByLabelText("템을 바꾸는 선택");
    expect(f.mock.calls.some(([u]) => String(u).includes("/swaps?") && String(u).endsWith("starforce=0"))).toBe(true);   // 지금 템과 같은 성으로
    const items = within(box).getAllByRole("listitem").map((li) => li.textContent);
    expect(items).toHaveLength(2);                                             // 부위마다 가장 많이 오르는 템 하나, 손해인 교체는 뺀다
    expect(items[0]).toContain("도미네이터 펜던트 (도미) → 고통의 근원 (고근)");   // 자리(펜던트2)보다 템 이름이 먼저(2026-12-02 사용자)
    expect(items[0]).toContain("펜던트2 · 15성");   // 줄임말(나무위키 용어 문서, 2026-12-01)
    expect(items[0]).toContain("15성 · 보스 장신구 5→4개 · 칠흑 3→4개 · 잠재가 없는 매물이면 −0.75%");
    expect(box.textContent).toContain("줄마다 그 템 하나만 바꿨을 때예요(같은 템을 두 칸에 낄 수는 없어요). 바꿀 템은 지금 템과 같은 성, 지금 템의 잠재·에디·추옵이 그대로 붙은 매물 기준이에요.");
    expect(items[0]).toContain("+3.97%");
    // 값 기준 = 실딜 ÷ 그 단계의 1억당 효율: 3.9712 ÷ 0.3537 = 11.2억, 3.9712 ÷ 0.019 = 209억
    expect(items[0]).toContain("11억 이하면 1번보다, 209억 이하면 4번보다 효율이 높아요");
    expect(items[1]).toContain("분노한 자쿰의 벨트 → 몽환의 벨트");
    expect(items[1]).toContain("벨트 · 18성");
    expect(items[1]).toContain("세트 변화 없음");
  });

  it("스타포스 이벤트(샤이닝)를 켜면 그 조건으로, 넣어 둔 메소 그대로 다시 계산한다", async () => {
    const f = mock(plan, budgeted, { ...budgeted, events_label: "스타포스 30% 할인 · 파괴 30% 감소" });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    expect(screen.queryByText(/강화 비용에 넣은 스타포스 이벤트/)).toBeNull();
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    await screen.findByText("+3.93%");
    fireEvent.click(screen.getByRole("button", { name: "샤이닝 스타포스" }));
    expect((await screen.findByRole("note")).textContent).toBe("강화 비용에 넣은 스타포스 이벤트: 스타포스 30% 할인 · 파괴 30% 감소");
    const last = String(planCalls(f).at(-1)[0]);
    expect(last).toContain("budget=5000000000");
    expect(decodeURIComponent(last)).toContain("sf=discount30,destroy_down30");
    expect(screen.getByRole("button", { name: "샤이닝 스타포스 ✓" })).toHaveAttribute("aria-pressed", "true");
  });

  it("결론 옆에 같은 상승폭을 '주스탯으로 치면 약 +N'으로도 적는다(유저가 쓰는 단위, 2026-12-01)", async () => {
    mock(plan, { ...budgeted, main_stat: 2487.6, steps: budgeted.steps.map((x, i) => (i === 1 ? { ...x, main_stat_after: 504.4 } : x)) });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    expect(await screen.findByText("주스탯으로 치면 약 +2,488")).toBeInTheDocument();
    expect(rows()[1].querySelector(".plan-sum").textContent).toBe("5억 4138만 · +0.80% · 주스탯 +504");   // 줄마다 '여기까지'도
    expect(rows()[0].querySelector(".plan-sum").textContent).toBe("4395만 · +0.16%");                     // 값이 없으면 적지 않는다
  });

  it("장비 칸이 비어 있으면 계획 위에 그것부터 채우라고 적는다(2026-12-09 페르소나 점검 — 입문 유저)", async () => {
    const note = "장비 칸 2곳(모자·상의)이 비어 있어요 — 이 계획은 지금 낀 템을 올리는 것만 계산해요.";
    mock({ ...plan, empty_slots: ["모자", "상의"], empty_note: note });
    render(<PlanPanel name="레테" defense={300} />);
    expect(await screen.findByText(note)).toBeInTheDocument();
  });

  it("계획에 나온 줄임말만 '모르는 말 풀이'로 풀어 준다(입문·복귀 유저)", async () => {
    mock(plan);
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    const fold = screen.getByText(/모르는 말 풀이/).closest("details");
    expect(within(fold).getByText("추옵")).toBeInTheDocument();
    expect(within(fold).getByText(/환생의 불꽃으로 다시 뽑는/)).toBeInTheDocument();
    const text = JSON.stringify(plan.steps);
    for (const [w] of GLOSSARY) {                                     // 이 계획에 없는 말은 싣지 않는다
      if (!text.includes(w) && !(w === "추옵" && text.includes("추가옵션"))) expect(within(fold).queryByText(w)).toBeNull();
    }
  });

  it("실딜은 오르는데 전투력이 내려가는 계획이면 왜 그런지 적는다(방무는 전투력에 안 잡힌다)", async () => {
    mock(plan, { ...budgeted, metrics: { boss_gain_pct: 70.2, power_gain_pct: -19.84, main_stat: 1000, boss_label: "방어율 300%" } });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    expect(await screen.findByText("전투력 -19.84%")).toBeInTheDocument();
    expect(screen.getByText(/전투력은 내려가요 — 방무 옵션은 전투력에 안 잡혀서예요/)).toBeInTheDocument();
  });

  it("결론 옆에 전투력 상승률과 넣어 둔 헥사환산이 어디까지 오르는지도 적는다(2026-12-09 '다 똑같이 적용해')", async () => {
    localStorage.removeItem("maple-optimizer:hwansan:레테");
    mock(plan, { ...budgeted, metrics: { boss_gain_pct: 3.9299, power_gain_pct: 3.1, main_stat: 1000, boss_label: "방어율 300%" } });
    render(<PlanPanel name="레테" defense={300} />);
    await screen.findByText("에스텔라 이어링 추옵 재설정");
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(screen.getByRole("button", { name: "계산하기" }));
    expect(await screen.findByText("전투력 +3.10%")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "내 환산 넣기" }));               // 아직 안 넣었으면 넣는 버튼만
    fireEvent.change(screen.getByLabelText("헥사환산"), { target: { value: "4만 477" } });
    fireEvent.click(screen.getByRole("button", { name: "저장" }));
    expect(await screen.findByText("헥사환산 40,477 → 약 41,090")).toBeInTheDocument();   // 40,477 × 1.039299^0.39(점수는 실딜에 비례하지 않는다)
    expect(JSON.parse(localStorage.getItem("maple-optimizer:hwansan:레테"))).toEqual({ hexa: 40477 });   // 이 브라우저에만
    localStorage.removeItem("maple-optimizer:hwansan:레테");
  });

  it("단계 이름과 살 수 있는지 판단", () => {
    expect(stepLabel(cube)).toBe("도전자의 하의 잠재 레전드리 2줄");
    expect(stepLabel({ path: "심볼", name: "어센틱심볼 : 아르크스", from_level: 3, to_level: 4 })).toBe("어센틱심볼 : 아르크스 3→4레벨");
    expect(buyable(cube)).toBe(true);
    expect(buyable({ ...cube, route: "큐브" })).toBe(false);
    expect(buyable({ path: "추옵" })).toBe(false);
    // 경매장 구매(2026-12-08): 판매 완료가로 그 템을 산다 — 계획 안에서 '사기'로
    const buy = { path: "구매", slot: "벨트", name: "분노한 자쿰의 벨트", listing: { starforce: 22, potential_lines: ["INT +12%"], additional: [] },
      source: "경매장 판매 완료", seen_at: 1796569200, sold: true };
    expect(stepLabel(buy)).toBe("분노한 자쿰의 벨트 22성 사기");
    // 빈 칸 채우기 · 사서 강화(2026-12-10 사용자: '둘다 만들어')
    expect(stepLabel({ ...buy, fills_empty: true })).toBe("빈 칸 채우기 · 분노한 자쿰의 벨트 22성 사기");
    const craft = { ...buy, listing: { starforce: 12 }, craft: { from_star: 12, to_star: 17, base_price: 100000000, starforce_cost: 522728353, expected_destroys: 0.13,
      cubes: [{ kind: "잠재", grade: "레전드리", lines_good: 2, cost: 300000000 }] } };
    expect(stepLabel(craft)).toBe("분노한 자쿰의 벨트 사서 17성까지 강화");
    expect(stepSub(craft)).toContain("매물 1억(12성) + 스타포스 평균 5억 2272만(평균 파괴 0.1번 — 터지면 같은 값에 다시 산다고 봤어요) + 잠재 레전드리 2줄 큐브 평균 3억");
    expect(buyable(buy)).toBe(false);
  });

  it("위 컨설팅의 추천 조합과 같은 메소면 둘을 견주고, 다르면 그 메소로 계획도 볼 수 있게 한다", async () => {
    // 실제 서버 응답에는 budget(숫자)이 있다 — 위 budgeted 목업에 더한다
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: true, status: 200, json: async () => ({ ...budgeted, budget: 5000000000 }) });
    const { rerender } = render(<PlanPanel name="내신부레테" defense={300} compare={{ budget: 5000000000, star: 21, delta_pct: 64.0 }} />);
    fireEvent.change(screen.getByLabelText("가진 메소"), { target: { value: "50억" } });
    fireEvent.click(await screen.findByRole("button", { name: "계산하기" }));   // 처음 계획을 받는 동안은 '계산 중…'
    const note = await screen.findByLabelText("컨설팅과 비교");
    expect(note.textContent).toBe("같은 50억을 위 '목표 세팅 컨설팅'처럼 템을 갈아타는 데 쓰면 21성 추천 조합 +64.0%이에요 — 이 계획보다 더 올라요(심볼은 들어 있지 않아요).");
    rerender(<PlanPanel name="내신부레테" defense={300} compare={{ budget: 300000000000, star: 22, delta_pct: 90 }} />);
    expect(screen.queryByLabelText("컨설팅과 비교")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "위 컨설팅에 넣은 3000억으로 이 계획도 보기" }));
    await act(async () => {});
    expect(String(f.mock.calls.at(-1)[0])).toContain("budget=300000000000");
    expect(screen.getByLabelText("가진 메소")).toHaveValue("3000억");
  });
});

describe("PlanPanel — 가진 솔 에르다(2026-12-06 사용자: 입력칸도 넣어)", () => {
  const core = (from, to, erda) => ({ slot: "HEXA 코어", path: "HEXA 코어", name: "솔 야누스", from_level: from, to_level: to, erda, fragments: 100,
                                      cost_text: "7억", total_cost_text: "7억", per_100m: 0.05, delta_pct: 0.3, gain_pct_after: 0.3 });
  it("모르면 필요한 솔 에르다 개수를, 넣으면 그 개수로 다시 요청하고 '안에서 골랐다'고 적는다", async () => {
    const f = mock({ ...plan, steps: [core(5, 9, 12)], erda_used: 12, erda_have: null, fragment_price: 7e6 },
                   { ...plan, steps: [core(5, 7, 4)], erda_used: 4, erda_have: 5, fragment_price: 7e6 });
    const { rerender } = render(<PlanPanel name="레테" defense={300} />);
    expect(await screen.findByText("솔 야누스 5→9레벨")).toBeInTheDocument();
    expect(screen.getByText(/조각 100개 · 솔 에르다 12개/)).toBeInTheDocument();
    expect(document.querySelector(".plan-erda").textContent).toContain("12개(거래 불가)가 있어야 해요");
    expect(planCalls(f)[0][0]).not.toContain("erda=");
    rerender(<PlanPanel name="레테" defense={300} erda={5} />);
    expect(await screen.findByText("솔 야누스 5→7레벨")).toBeInTheDocument();
    expect(planCalls(f)[1][0]).toContain("erda=5");
    expect(document.querySelector(".plan-erda").textContent).toContain("5개 안에서 골라 4개를 써요");
  });
});

describe("PlanPanel — 가진 큐브(2026-12-07 사용자: '교불이라 가진 개수만 적고 없으면 그냥 메소로')", () => {
  it("넣으면 그 개수로 다시 요청하고, 단계마다 쓰는 개수와 합계를 적는다", async () => {
    const owned = { ...cube, cost_text: "18억", owned_used: { 실버: 82.0, 골드: 226.6 } };
    const f = mock(plan, { ...plan, steps: [owned], owned_cubes: { 골드: 300, 실버: 100 }, owned_used: { 골드: 226.6, 실버: 82 },
                            owned_note: "다 써도 못 오르면 그 등급은 메소 재설정(천장 포함 평균)으로 셌고" });
    const { rerender } = render(<PlanPanel name="레테" defense={300} />);
    await screen.findAllByText(/도전자의 하의/);
    expect(planCalls(f)[0][0]).not.toContain("cubes=");
    rerender(<PlanPanel name="레테" defense={300} cubes="골드:300,실버:100" />);
    await waitFor(() => expect(planCalls(f)).toHaveLength(2));
    expect(decodeURIComponent(planCalls(f)[1][0])).toContain("cubes=골드:300,실버:100");
    expect(await screen.findByText(/가진 큐브 실버 82개 · 골드 227개/)).toBeInTheDocument();
    const note = [...document.querySelectorAll(".plan-erda")].map((n) => n.textContent).join(" ");
    expect(note).toContain("골드 227/300개 · 실버 82/100개");
    expect(note).toContain("메소 재설정(천장 포함 평균)");
  });
});
