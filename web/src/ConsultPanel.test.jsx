import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import ConsultPanel from "./ConsultPanel.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); localStorage.clear(); });   // 가진 메소를 브라우저에 기억하니 테스트끼리 섞이지 않게

// 실제 서버 응답 모양(2026-11-26, /api/character/{name}/consult)
const build = (starforce, delta, over = {}) => ({
  starforce, delta_pct: delta,
  armor: { label: "에테르넬 7", delta_pct: 22.67 }, accessory: { label: "칠흑 6 · 보스 장신구 2 · 광휘 3", delta_pct: 49.51 },
  pieces: [],
  buy: [{ slot: "귀고리", name: "커맨더 포스 이어링", starforce, group: "장신구", set: "칠흑의 보스 세트", level: 200,
          match_cost: 2866720000, match_text: "28억 6672만", match_parts: { 잠재: { cost: 1224980000, text: "12억 2498만" }, 에디: { cost: 1641740000, text: "16억 4174만" } } },
        { slot: "반지1", name: "근원의 속삭임", starforce, group: "장신구", set: "광휘의 보스 세트", level: 250,
          match_cost: null, match_text: null, match_parts: { 잠재: null, 에디: { cost: 0, text: "0" } } }],
  match_cost: 2866720000, match_cost_text: "28억 6672만", match_unknown: 1,
  raise: [{ slot: "모자", name: "에테르넬 메이지햇", from_star: 18, starforce, cost: 56362620000, cost_text: "563억 6262만", destroys: 1.2, group: "방어구" }],
  raise_cost: 56362620000, raise_cost_text: "563억 6262만",
  set_change: [{ set: "칠흑의 보스 세트", before: 0, after: 6, lost: [], gained: ["공격력 +10, 마력 +10, 보스 몬스터 데미지 +10%"] },
               { set: "여명의 보스 세트", before: 3, after: 0, lost: ["올스탯 +10, 최대 HP +250, 공격력 +10, 마력 +10"], gained: [] }],
  ...over,
});
const DATA = { evaluation_setting: { equipment: 2 }, boss: { defense: 300 }, note: "세팅 전체를 한 번에 낀 보스 실딜이에요.",
               builds: [build(17, 13.94, { raise: [], raise_cost: 0, raise_cost_text: null }), build(18, 20.07), build(21, 60.77), build(22, 77.24)] };
const ok = (body) => ({ ok: true, status: 200, json: async () => body });
// 실제 서버 응답 모양(2026-11-26, /api/character/{name}/consult/mix)
const MIX = { starforce: 22, budget: 13600000000, base_delta_pct: 40.1, with_current_delta_pct: 77.24, bare_buys: 2, delta_pct: 95.31, approx_pct: 96.1, cost: 13000000000, cost_text: "130억",
              candidates: 9, evaluation_setting: { equipment: 2 }, boss: { defense: 300 }, note: "칸마다…",
              picks: [{ slot: "무기", kind: "에디", name: "제네시스 카르타", group: "무기", kept: true, label: "레전드리 2줄", target: ["마력 +12%", "마력 +9%"],
                        cost: 11000000000, cost_text: "110억", gain_pct: 4.07 },
                      { slot: "귀고리", kind: "잠재", name: "커맨더 포스 이어링", group: "장신구", kept: false, label: "레전드리 2줄", target: ["INT +12%", "INT +9%"],
                        cost: 2000000000, cost_text: "20억", gain_pct: 1.1 },
                      { slot: "귀고리", kind: "에디", name: "커맨더 포스 이어링", group: "장신구", kept: false, label: "지금 템 수준", target: ["INT +4%"],
                        cost: 500000000, cost_text: "5억", gain_pct: 0.2 },
                      { slot: "심볼", kind: "심볼", name: "어센틱심볼 : 아르크스", group: "심볼", kept: true, label: "7→8레벨", target: [],
                        cost: 4400000000, cost_text: "44억", gain_pct: 2.2, remaining_symbols: 0, days: 0 }] };   // 같은 칸의 에디 — 할 일에서는 귀고리 한 칸으로 묶인다
// 실제 서버 응답 모양(2026-11-26, /consult/mix?total=&prices= — 성까지 같이)
const BEST = { total: 73000000000, prices: 3000000000, best: 21, evaluation_setting: { equipment: 2 }, boss: { defense: 300 }, note: "가진 메소에서…",
               stars: [{ starforce: 17, raise_cost: 0, raise_cost_text: "0", cube_budget: 0, cube_budget_text: "58억", short: 0, short_text: null, delta_pct: 60.0, cost: 500000000, cost_text: "5억" },
                       { starforce: 18, raise_cost: 4200000000, raise_cost_text: "42억", cube_budget: 0, cube_budget_text: "28억", short: 0, short_text: null, delta_pct: 70.0, cost: 2000000000, cost_text: "20억" },
                       { starforce: 21, raise_cost: 34200000000, raise_cost_text: "342억", cube_budget: 0, cube_budget_text: "358억", short: 0, short_text: null, delta_pct: 95.31, cost: 13000000000, cost_text: "130억" },
                       { starforce: 22, raise_cost: 60600000000, raise_cost_text: "606억", cube_budget: 0, cube_budget_text: "0", short: 24800000000, short_text: "248억", delta_pct: null, cost: null, cost_text: null }],
               mix: { ...MIX, starforce: 21 } };

describe("목표 세팅 컨설팅", () => {
  it("성마다 세팅 전체의 실딜을 보여 주고, 기본은 22성 — 살 템·강화할 템·세트 효과 변화가 나온다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    const tabs = await screen.findByRole("tablist", { name: "목표 스타포스" });
    expect(f.mock.calls.map(([u]) => String(u)).some((u) => u.includes("/consult?boss_defense=300"))).toBe(true);   // 아이콘 표(/api/item-icons)도 한 번 받는다
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["17성 +13.9%", "18성 +20.1%", "21성 +60.8%", "22성 +77.2%"]);
    expect(within(tabs).getByRole("tab", { name: /22성/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("22성 세팅으로 갈아타면 보스 실딜")).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "살 템" })).toBeNull();           // 처음엔 결론만 — 목록은 눌러서 편다
    fireEvent.click(screen.getByRole("button", { name: "살 템 2개 · 강화할 템 1개 보기" }));
    const buy = screen.getByRole("list", { name: "살 템" });
    expect(within(buy).getAllByRole("listitem")).toHaveLength(2);
    expect(buy).toHaveTextContent("커맨더 포스 이어링 22성 · 칠흑");
    expect(screen.getByRole("list", { name: "강화할 템" })).toHaveTextContent("에테르넬 메이지햇 18→22성563억 6262만");
    const sets = screen.getByRole("list", { name: "세트 효과 변화" });
    expect(sets).toHaveTextContent("칠흑의 보스 세트 0→6개 · 새로 켜지는 효과: 공격력 +10, 마력 +10, 보스 몬스터 데미지 +10%");
    expect(sets).toHaveTextContent("여명의 보스 세트 3→0개 · 사라지는 효과: 올스탯 +10, 최대 HP +250, 공격력 +10, 마력 +10");
  });

  it("시세를 넣으면 필요한 메소를 합치고, 다 넣으면 1억 메소당 효율까지 계산한다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    const total = () => document.querySelector(".consult-total").textContent;
    expect(total()).toContain("필요한 메소 563억 6262만");                       // 강화 비용만(시세 없음)
    expect(total()).toContain("시세를 안 넣은 템 2개");
    fireEvent.change(screen.getByLabelText("커맨더 포스 이어링 시세"), { target: { value: "30억" } });
    expect(total()).toContain("필요한 메소 593억 6262만");
    expect(total()).toContain("시세를 안 넣은 템 1개");
    fireEvent.change(screen.getByLabelText("근원의 속삭임 시세"), { target: { value: "406억 3738만" } });
    expect(total()).toContain("필요한 메소 1000억");
    expect(total()).toContain("1억 메소당 +0.077%");                             // 77.24% ÷ 1000억
    // 2026-11-26 사용자 결정: '잠재 없는 템만'과 '잠재까지 맞추면'을 같이 보여 준다(큐브를 처음부터 돌리는 평균 = 위쪽 한계)
    expect(total()).toContain("잠재·에디까지 지금 수준으로 큐브로 맞추면 평균 28억 6672만이 더 들어요");
    expect(total()).toContain("합계 1028억 6672만");
    expect(total()).toContain("계산하지 못한 템 1개는 빠져 있어요");
    const buy = screen.getByRole("list", { name: "살 템" });
    expect(buy).toHaveTextContent("잠재·에디까지 맞추면 평균 +28억 6672만");
    expect(buy).toHaveTextContent("잠재 맞추는 비용은 계산하지 못했어요");
  });

  it("가진 메소를 넣으면 장신구만 · 방어구만 · 둘 다 중 어디까지 되는지 알려 준다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    const rows = () => within(screen.getByRole("table", { name: "나눠서 한다면" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    // 메소를 안 넣었을 때: 아는 비용(강화 평균)과 시세가 필요한 템 수
    expect(rows()).toEqual(["장신구만+49.5%강화 0 + 살 템 2개 시세", "방어구만+22.7%563억 6262만", "둘 다+77.2%강화 563억 6262만 + 살 템 2개 시세"]);
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "600억" } });
    expect(rows()).toEqual(["장신구만+49.5%살 템 2개에 600억까지 쓸 수 있어요", "방어구만+22.7%돼요 · 36억 3738만 남아요",
                            "둘 다+77.2%살 템 2개에 36억 3738만까지 쓸 수 있어요"]);
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "100억" } });
    expect(rows()[1]).toBe("방어구만+22.7%463억 6262만 모자라요");
    fireEvent.change(screen.getByLabelText("커맨더 포스 이어링 시세"), { target: { value: "30억" } });
    fireEvent.change(screen.getByLabelText("근원의 속삭임 시세"), { target: { value: "50억" } });
    expect(rows()[0]).toBe("장신구만+49.5%돼요 · 20억 남아요");
  });

  it("성을 바꾸면 그 성의 세팅으로 바뀐다(17성은 강화할 템이 없다)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    fireEvent.click(await screen.findByRole("tab", { name: /17성/ }));
    expect(screen.getByText("17성 세팅으로 갈아타면 보스 실딜")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "살 템 2개 · 강화할 템 0개 보기" }));
    expect(screen.queryByRole("list", { name: "강화할 템" })).toBeNull();
    expect(document.querySelector(".consult-total").textContent).toContain("시세를 넣으면");
  });

  it("잠재 목표를 고르면 그 잠재를 낀 실딜과, 큐브 비용이 들어간 합계를 보여 준다", async () => {
    // 실제 서버 응답 모양(2026-11-26): 성 × 잠재 목표, 각 줄에 potential·potential_label·cube
    const same = (st, d) => build(st, d, { potential: "same", potential_label: "지금 그대로", cube: [], cube_cost: 0, cube_cost_text: null, cube_unknown: 0 });
    const three = (st, d) => build(st, d, {
      potential: "legend3", potential_label: "레전드리 3줄", match_cost: 4000000000, match_cost_text: "40억", match_unknown: 0,
      buy: [{ slot: "귀고리", name: "커맨더 포스 이어링", starforce: st, group: "장신구", set: "칠흑의 보스 세트", level: 200,
              target: ["INT +12%", "INT +9%", "INT +9%"], match_cost: 4000000000, match_text: "40억",
              goal: { gain_pct: 2.5, cost: 2358260000, per_100m: 0.106, cost_text: "23억 5826만" },
              match_parts: { 잠재: { cost: 2358260000, text: "23억 5826만" }, 에디: { cost: 1641740000, text: "16억 4174만" } } }],
      cube: [{ slot: "장갑", name: "에테르넬 메이지글러브", group: "방어구", from_grade: "유니크", target: ["크리티컬 데미지 +8%", "INT +10%", "INT +10%"],
               cost: 11560000000, cost_text: "115억 6000만", gain_pct: 1.2, per_100m: 0.0104 }],
      cube_cost: 11560000000, cube_cost_text: "115억 6000만", cube_unknown: 0,
    });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, builds: [same(21, 60.77), three(21, 90.5), same(22, 77.24), three(22, 110.31)] }));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    const stars = await screen.findByRole("tablist", { name: "목표 스타포스" });
    const pots = screen.getByRole("tablist", { name: "잠재 목표" });
    expect(within(stars).getAllByRole("tab").map((t) => t.textContent)).toEqual(["21성 +60.8%", "22성 +77.2%"]);   // 기본은 지금 그대로
    expect(within(pots).getAllByRole("tab").map((t) => t.textContent)).toEqual(["지금 그대로 +77.2%", "레전드리 3줄 +110.3%"]);
    expect(within(pots).getByRole("tab", { name: /지금 그대로/ })).toHaveAttribute("aria-selected", "true");
    fireEvent.click(within(pots).getByRole("tab", { name: /레전드리 3줄/ }));
    expect(within(stars).getAllByRole("tab").map((t) => t.textContent)).toEqual(["21성 +90.5%", "22성 +110.3%"]);
    expect(screen.getByText("22성 · 잠재 레전드리 3줄 세팅으로 갈아타면 보스 실딜")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "살 템 1개 · 강화할 템 1개 · 잠재 올릴 템 1개 보기" }));
    expect(screen.getByRole("list", { name: "살 템" })).toHaveTextContent("목표 잠재 INT +12% · INT +9% · INT +9% — 에디(지금 수준)까지 합치면 평균 40억");
    expect(screen.getByRole("list", { name: "잠재 올릴 템" })).toHaveTextContent("에테르넬 메이지글러브 유니크 → 레전드리보스 실딜 +1.2% · 100억당 +1.04%목표 잠재 크리티컬 데미지 +8% · INT +10% · INT +10%115억 6000만");
    const total = () => document.querySelector(".consult-total").textContent;
    // 강화 563억 6262만 + 큐브(살 템 40억 + 지금 템 115억 6000만) = 719억 2262만
    expect(total()).toContain("필요한 메소 719억 2262만");
    expect(total()).toContain("잠재를 레전드리 3줄로 맞추는 큐브 평균 155억 6000만이 들어 있어요");
    expect(total()).toContain("에디·추옵은 지금 그대로로 봤어요");
    const rows = within(screen.getByRole("table", { name: "나눠서 한다면" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["장신구만+49.5%강화·큐브 40억 + 살 템 1개 시세", "방어구만+22.7%679억 2262만", "둘 다+110.3%강화·큐브 719억 2262만 + 살 템 1개 시세"]);
    // 칸마다 그 칸 잠재 목표의 몫과 1억당 효율 — 효율이 낮은 칸(장갑: 115억에 +1.2%)은 체크를 풀어 뺀다
    expect(screen.getByRole("list", { name: "살 템" })).toHaveTextContent("잠재를 목표로 +2.5% · 100억당 +10.60% · 큐브 평균 23억 5826만");
    expect(screen.getByRole("list", { name: "잠재 올릴 템" })).toHaveTextContent("보스 실딜 +1.2% · 100억당 +1.04%");
    fireEvent.click(screen.getByLabelText("에테르넬 메이지글러브 잠재 목표 넣기"));
    expect(total()).toContain("필요한 메소 603억 6262만");                       // 719억 2262만 − 115억 6000만
    expect(total()).toContain("잠재 목표에서 뺀 칸 1개는 지금 잠재 그대로예요");
    expect(total()).toContain("큐브 평균 40억이 들어 있어요 (살 템 40억 · 지금 템 0)");   // 뺀 칸은 안쪽 내역에서도 빠진다
    expect(document.querySelector(".consult-gain").textContent).toBe("약 +109.1%");   // 110.31 − 1.2
    const after = within(screen.getByRole("table", { name: "나눠서 한다면" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(after).toEqual(["장신구만약 +49.5%강화·큐브 40억 + 살 템 1개 시세", "방어구만약 +21.5%563억 6262만", "둘 다약 +109.1%강화·큐브 603억 6262만 + 살 템 1개 시세"]);
    fireEvent.click(screen.getByLabelText("에테르넬 메이지글러브 잠재 목표 넣기"));
    expect(document.querySelector(".consult-gain").textContent).toBe("+110.3%");
  });

  it("에디 목표를 고르면 에디까지 얹은 실딜과 칸별 목표·큐브 비용을 보여 주고, 칸을 뺄 수 있다", async () => {
    // 실제 서버 응답 모양(2026-11-26): 세팅마다 additional_options(에디까지 얹은 실딜·칸별 목표)
    const opts = (d) => [{
      key: "legend2", label: "레전드리 2줄", delta_pct: d + 10, armor_delta_pct: 26.67, accessory_delta_pct: 55.01, cost: 59000000000,
      cost_text: "590억", unknown: 0,
      slots: [{ slot: "귀고리", name: "커맨더 포스 이어링", group: "장신구", kept: false, from_grade: null, target: ["INT +8%", "INT +6%"],
                cost: 28100000000, cost_text: "281억", gain_pct: 6, per_100m: 0.02131 },
              { slot: "모자", name: "에테르넬 메이지햇", group: "방어구", kept: true, from_grade: "에픽", target: ["INT +9%", "INT +7%"],
                cost: 30900000000, cost_text: "309억", gain_pct: 4, per_100m: 0.01294 }],
    }];
    const same = (st, d) => build(st, d, { potential: "same", potential_label: "지금 그대로", cube: [], cube_cost: 0, cube_cost_text: null, cube_unknown: 0,
                                           match_unknown: 0, additional_options: opts(d),
                                           buy: [{ slot: "귀고리", name: "커맨더 포스 이어링", starforce: st, group: "장신구", set: "칠흑의 보스 세트", level: 200,
                                                   target: null, goal: null, match_cost: 2866720000, match_text: "28억 6672만",
                                                   match_parts: { 잠재: { cost: 1224980000, text: "12억 2498만" }, 에디: { cost: 1641740000, text: "16억 4174만" } } }] });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, builds: [same(21, 60.77), same(22, 77.24)] }));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    const tabs = await screen.findByRole("tablist", { name: "에디 목표" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["지금 그대로 +77.2%", "레전드리 2줄 +87.2%"]);
    fireEvent.click(within(tabs).getByRole("tab", { name: /레전드리 2줄/ }));
    expect(within(screen.getByRole("tablist", { name: "목표 스타포스" })).getAllByRole("tab").map((t) => t.textContent)).toEqual(["21성 +70.8%", "22성 +87.2%"]);
    expect(screen.getByText("22성 · 에디 레전드리 2줄 세팅으로 갈아타면 보스 실딜")).toBeInTheDocument();
    expect(document.querySelector(".consult-headline").textContent).toContain("방어구 에테르넬 7 +26.7% · 장신구 칠흑 6 · 보스 장신구 2 · 광휘 3 +55.0% · 살 템은 지금 수준 잠재가 붙은 매물 기준");
    fireEvent.click(screen.getByRole("button", { name: "살 템 1개 · 강화할 템 1개 · 에디 올릴 템 2개 보기" }));
    const list = screen.getByRole("list", { name: "에디 올릴 템" });
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "귀고리커맨더 포스 이어링 살 템 · 레어에서보스 실딜 +6.0% · 100억당 +2.13%목표 에디 INT +8% · INT +6%281억",
      "모자에테르넬 메이지햇 에픽 → 레전드리보스 실딜 +4.0% · 100억당 +1.29%목표 에디 INT +9% · INT +7%309억"]);
    const total = () => document.querySelector(".consult-total").textContent;
    // 강화 563억 6262만 + 살 템(잠재 지금 수준 12억 2498만 + 에디 목표 281억) + 지금 템 에디 309억 = 1165억 8760만
    expect(total()).toContain("필요한 메소 1165억 8760만");
    expect(total()).toContain("에디를 레전드리 2줄로 맞추는 큐브 평균 602억 2498만이 들어 있어요 (살 템 293억 2498만 · 지금 템 309억)");
    expect(screen.getByRole("list", { name: "살 템" })).toHaveTextContent("잠재를 지금 수준으로 맞추면 평균 +12억 2498만");
    // 살 템의 에디 목표를 빼면: 에디는 지금 수준으로 맞추는 비용(16억 4174만)으로 돌아간다
    fireEvent.click(screen.getByLabelText("커맨더 포스 이어링 에디 목표 넣기"));
    expect(total()).toContain("필요한 메소 901억 2934만");
    expect(document.querySelector(".consult-gain").textContent).toBe("약 +81.2%");
    expect(screen.getByRole("list", { name: "살 템" })).toHaveTextContent("잠재·에디까지 맞추면 평균 +28억 6672만");
    fireEvent.click(screen.getByLabelText("에테르넬 메이지햇 에디 목표 넣기"));
    expect(total()).toContain("필요한 메소 592억 2934만");
    const rows = within(screen.getByRole("table", { name: "나눠서 한다면" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["장신구만약 +49.0%강화·큐브 28억 6672만 + 살 템 1개 시세", "방어구만약 +22.7%563억 6262만", "둘 다약 +77.2%강화·큐브 592억 2934만 + 살 템 1개 시세"]);
  });

  it("가진 메소를 넣으면 강화를 먼저 빼고 남는 메소로 효율 높은 목표 칸부터 골라 주고, 그대로 체크할 수 있다", async () => {
    const pot = (st, d) => build(st, d, {
      potential: "legend3", potential_label: "레전드리 3줄", match_cost: 4000000000, match_cost_text: "40억", match_unknown: 0, additional_options: [],
      buy: [{ slot: "귀고리", name: "커맨더 포스 이어링", starforce: st, group: "장신구", set: "칠흑의 보스 세트", level: 200,
              target: ["INT +12%", "INT +9%", "INT +9%"], goal: { gain_pct: 2.5, cost: 2358260000, per_100m: 0.106, cost_text: "23억 5826만" },
              match_cost: 4000000000, match_text: "40억", match_parts: { 잠재: { cost: 2358260000, text: "23억 5826만" }, 에디: { cost: 1641740000, text: "16억 4174만" } } }],
      cube: [{ slot: "장갑", name: "에테르넬 메이지글러브", group: "방어구", from_grade: "유니크", target: ["INT +10%", "INT +10%", "INT +10%"],
               cost: 11560000000, cost_text: "115억 6000만", gain_pct: 1.2, per_100m: 0.0104 },
             { slot: "모자", name: "에테르넬 메이지햇", group: "방어구", from_grade: "레전드리", target: ["스킬 재사용 대기시간 -2초", "INT +10%", "INT +10%"],
               cost: 80000000000, cost_text: "800억", gain_pct: 1.6, per_100m: 0.002 }],
      cube_cost: 91560000000, cube_cost_text: "915억 6000만", cube_unknown: 0,
    });
    const same = (st, d) => build(st, d, { potential: "same", potential_label: "지금 그대로", cube: [], cube_cost: 0, additional_options: [] });
    const body = { ...DATA, builds: [same(22, 77.24), pot(22, 82.0)] };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? MIX : body));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "잠재 목표" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "700억" } });
    fireEvent.click(within(screen.getByRole("tablist", { name: "잠재 목표" })).getByRole("tab", { name: /레전드리 3줄/ }));
    // 강화 563억 6262만 + 살 템 에디(지금 수준) 16억 4174만 = 580억 436만이 먼저 — 남는 119억 9564만으로 귀고리(23억)·장갑(115억) 중 효율 순
    const fit = () => screen.getByLabelText("가진 메소로 고른 칸").textContent;
    expect(fit()).toContain("700억이면 목표 칸 1/3개까지(큐브 평균 23억 5826만)");
    expect(fit()).toContain("보스 실딜 약 +79.2%");                                   // 82.0 − 장갑 1.2 − 모자 1.6
    fireEvent.click(screen.getByRole("button", { name: "이대로 체크하기" }));
    expect(screen.queryByRole("button", { name: "이대로 체크하기" })).toBeNull();          // 이미 그대로면 버튼 대신 안내
    expect(fit()).toContain("아래 체크가 이대로예요");
    expect(screen.getByLabelText("에테르넬 메이지글러브 잠재 목표 넣기")).not.toBeChecked();
    expect(screen.getByLabelText("에테르넬 메이지햇 잠재 목표 넣기")).not.toBeChecked();
    expect(screen.getByLabelText("커맨더 포스 이어링 잠재 목표 넣기")).toBeChecked();
    expect(document.querySelector(".consult-total").textContent).toContain("필요한 메소 603억 6262만");   // 563억 6262만 + 40억
    expect(document.querySelector(".consult-gain").textContent).toBe("약 +79.2%");
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "500억" } });
    expect(fit()).toContain("강화만으로 80억 436만 모자라요");
  });

  it("무기류 잠재는 '둘 다 + 무기류'에만 들어가고, 칸을 빼면 서버가 나눈 몫(share_pct)을 뺀다 — 다 빼면 '지금 그대로'와 같다", async () => {
    const three = build(22, 100, {
      potential: "legend3", potential_label: "레전드리 3줄", match_cost: 0, match_cost_text: null, match_unknown: 0, additional_options: [], buy: [],
      cube: [{ slot: "보조무기", name: "녹스 마법깃펜", group: "무기", from_grade: "레전드리", target: ["몬스터 방어율 무시 +40%", "마력 +9%", "보스 몬스터 데미지 +30%"],
               cost: 10600000000, cost_text: "106억", gain_pct: 10.7, share_pct: 9.6, per_100m: 0.1009 },
             { slot: "장갑", name: "에테르넬 메이지글러브", group: "방어구", from_grade: "유니크", target: ["INT +10%", "INT +10%", "INT +10%"],
               cost: 11560000000, cost_text: "115억 6000만", gain_pct: 13.4, share_pct: 13.16, per_100m: 0.1159 }],
      cube_cost: 22160000000, cube_cost_text: "221억 6000만", cube_unknown: 0,
    });
    const same = build(22, 77.24, { potential: "same", potential_label: "지금 그대로", cube: [], cube_cost: 0, additional_options: [], buy: [], match_cost: 0, match_unknown: 0 });
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, builds: [same, three] }));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    fireEvent.click(within(await screen.findByRole("tablist", { name: "잠재 목표" })).getByRole("tab", { name: /레전드리 3줄/ }));
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    const rows = () => within(screen.getByRole("table", { name: "나눠서 한다면" })).getAllByRole("row").slice(1).map((r) => r.cells[0].textContent);
    expect(rows()).toEqual(["방어구만", "둘 다 + 무기류"]);                     // 이 목업엔 장신구 칸이 없다
    expect(screen.getByRole("list", { name: "잠재 올릴 템" })).toHaveTextContent("녹스 마법깃펜 레전드리 · 줄만 바꿈보스 실딜 +10.7% · 100억당 +10.09%");
    fireEvent.click(screen.getByLabelText("녹스 마법깃펜 잠재 목표 넣기"));
    expect(document.querySelector(".consult-gain").textContent).toBe("약 +90.4%");       // 100 − 9.6(share), 10.7(칸만의 몫)이 아니다
    fireEvent.click(screen.getByLabelText("에테르넬 메이지글러브 잠재 목표 넣기"));
    expect(document.querySelector(".consult-gain").textContent).toBe("약 +77.2%");       // 다 빼면 '지금 그대로'(77.24)와 같다
  });

  it("메소가 적어 갈아타면 약해질 때는 '지금 템 그대로' 추천을 성 이름 없이 보여 준다(2026-11-29)", async () => {
    // 서버가 고른 성이 0이면 템을 사지도 강화하지도 않는 조합이다 — '0성'이라고 쓰지 않고, 살 템 시세·세팅 보기 버튼도 붙이지 않는다
    const stay = { ...BEST, total: 3000000000, best: 0,
                   stars: [{ starforce: 0, raise_cost: 0, raise_cost_text: "0", cube_budget: 3000000000, cube_budget_text: "30억", short: 0, short_text: null, delta_pct: 1.23, cost: 2500000000, cost_text: "25억" },
                           { ...BEST.stars[0], delta_pct: -7.2 }, ...BEST.stars.slice(1).map((x) => ({ ...x, delta_pct: null, short: x.raise_cost, short_text: x.raise_cost_text }))],
                   mix: { ...MIX, starforce: 0, delta_pct: 1.23, cost: 2500000000, cost_text: "25억" } };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? stay : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "30억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(box.textContent).toContain("30억이면 지금 템을 그대로 쓰는 쪽이 가장 많이 올라요 — 템을 사거나 강화하지 않고 + 큐브");
    expect(box.textContent).toContain("보스 실딜 +1.2%");
    expect(box.textContent).not.toContain("0성");
    expect(screen.queryByRole("button", { name: /성 세팅 보기/ })).toBeNull();
    expect(document.querySelector(".consult-headline").textContent).toContain("30억이면 지금 템을 그대로 쓰는 추천 조합으로 보스 실딜+1.2%");
    fireEvent.click(screen.getByRole("button", { name: "성별 비교" }));
    const rows = within(screen.getByRole("table", { name: "성별 비교" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows[0]).toBe("지금 템 그대로강화 없음+ 큐브 25억+1.2%");
    expect(rows[1]).toContain("17성");
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const steps = within(screen.getByRole("list", { name: "할 일 순서" })).getAllByRole("listitem").map((li) => li.textContent);
    expect(steps.some((t) => t.startsWith("경매장에서 살 템"))).toBe(false);
    expect(steps.at(-1)).toContain("보스 실딜 +1.2% — 강화 없음 + 큐브");
    expect(steps.at(-1)).not.toContain("시세를 안 넣은");
  });

  // 2026-12-01 사용자 결정: 살 템 시세를 안 넣었으면 "값이 다 매겨진 값(안 사는 쪽)"을 큰 숫자로. 갈아타는 답(템 값이 빠진 숫자)은 아래에 따로
  it("살 템 시세를 안 넣었으면 값이 다 매겨진 답(지금 템 그대로)이 결론이고, 갈아타는 답은 '시세를 넣으면'으로 따로 적는다", async () => {
    try { localStorage.clear(); } catch { /* 없으면 넘어간다 */ }
    const stayMix = { ...MIX, starforce: 0, delta_pct: 31.4, cost: 70000000000, cost_text: "700억", main_stat: 20500.4 };
    const withStay = { ...BEST, stay: stayMix,
                       stars: [{ starforce: 0, raise_cost: 0, raise_cost_text: "0", cube_budget: 73000000000, cube_budget_text: "730억", short: 0, short_text: null, delta_pct: 31.4, cost: 70000000000, cost_text: "700억" }, ...BEST.stars] };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? withStay : DATA));
    render(<ConsultPanel name="시세시험" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    // 큰 숫자 = 지금 템 그대로(+31.4%), 21성 갈아타기(+95.3%)가 아니다
    expect(document.querySelector(".consult-headline").textContent).toContain("730억이면 지금 템을 그대로 쓰는 추천 조합으로 보스 실딜+31.4%");
    expect(document.querySelector(".consult-headline").textContent).toContain("값이 다 매겨진 답이에요 — 템을 사지 않고 지금 템에만 쓴 값");
    expect(box.textContent).toContain("730억이면 지금 템을 그대로 쓰는 쪽이 가장 많이 올라요");
    expect(box.querySelector(".consult-mix-gain").textContent).toBe("+31.4%");
    expect(within(box).getByRole("note").textContent).toBe("템을 사서 21성으로 갈아타면 보스 실딜 +95.3%까지 올라요 — 다만 살 템 2개 값이 이 730억에 들어 있지 않아요. 아래 목록에 시세를 넣으면 그 값을 빼고 다시 골라요. 21성 세팅 보기");
    // 시세를 다 넣으면 서버가 고른 답(21성)이 결론으로 돌아온다
    fireEvent.change(screen.getByLabelText("커맨더 포스 이어링 시세"), { target: { value: "30억" } });
    fireEvent.change(screen.getByLabelText("근원의 속삭임 시세"), { target: { value: "50억" } });
    await waitFor(() => expect(within(screen.getByLabelText("추천 조합")).queryByRole("note")).toBeNull());
    expect(screen.getByLabelText("추천 조합").textContent).toContain("730억이면 21성이 가장 많이 올라요");
    expect(screen.getByLabelText("추천 조합").querySelector(".consult-mix-gain").textContent).toBe("+95.3%");
  });

  it("메소를 넣기 전에는 '내 메소로는?' 금액 버튼이 있고, 누르면 그 메소의 추천 조합을 묻는다(2026-12-01 화면 평가)", async () => {
    try { localStorage.clear(); } catch { /* 없으면 넘어간다 */ }
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    render(<ConsultPanel name="버튼시험" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    const quick = screen.getByLabelText("자주 쓰는 금액");
    expect(within(quick).getAllByRole("button").map((b) => b.textContent)).toEqual(["100억", "500억", "3000억", "1조"]);
    fireEvent.click(within(quick).getByRole("button", { name: "3000억" }));
    expect(screen.getByLabelText("컨설팅에 쓸 메소")).toHaveValue("3000억");
    await screen.findByLabelText("추천 조합");
    expect(String(f.mock.calls.at(-1)[0])).toContain("total=300000000000");
    expect(screen.queryByLabelText("자주 쓰는 금액")).toBeNull();                 // 넣은 뒤에는 버튼 자리에 설명
    expect(screen.queryByText(/아직 열지 않은 HEXA 코어/)).toBeNull();           // 없으면 적지 않는다
  });

  it("아직 열지 않은 HEXA 코어는 추천에 못 넣었다고 이름과 함께 적는다(2026-12-01 직업별 대조)", async () => {
    try { localStorage.clear(); } catch { /* 없으면 넘어간다 */ }
    const body = { ...BEST, hexa_unopened: ["릴리즈 파일 벙커 VI", "매그넘 펀치 VI/더블 팡 VI", "벙커 버스터", "발칸 펀치"] };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? body : DATA));
    render(<ConsultPanel name="코어시험" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(box.textContent).toContain("아직 열지 않은 HEXA 코어 4개(릴리즈 파일 벙커 VI, 매그넘 펀치 VI/더블 팡 VI, 벙커 버스터 등)는 추천에 넣지 못했어요 — 여는 값은 계산할 자료가 없어요. 주력 스킬 코어라면 여는 것이 먼저일 수 있어요.");
  });

  it("낮은 구간 캐릭터는 서버가 준 처음 탭(12성)이 열리고, 직접 고른 뒤에는 그대로 둔다(2026-12-01 화면 평가 2회차)", async () => {
    const low = { ...DATA, default_star: 12, builds: DATA.builds.map((b) => ({ ...b, starforce: { 17: 10, 18: 12, 21: 15, 22: 17 }[b.starforce] ?? b.starforce })) };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(low));
    render(<ConsultPanel name="저레벨" defense={100} />);
    const tabs = await screen.findByRole("tablist", { name: "목표 스타포스" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent.slice(0, 3))).toEqual(["10성", "12성", "15성", "17성"]);
    expect(within(tabs).getByRole("tab", { name: /^12성/ })).toHaveAttribute("aria-selected", "true");
    expect(document.querySelector(".consult-headline").textContent).toContain("12성 세팅으로 갈아타면");
    fireEvent.click(within(tabs).getByRole("tab", { name: /^17성/ }));
    expect(within(tabs).getByRole("tab", { name: /^17성/ })).toHaveAttribute("aria-selected", "true");
  });

  it("가진 메소를 넣으면 성까지 같이 고른 '추천 조합'을 서버에 물어 정확한 실딜과 성별 비교를 보여 준다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    fireEvent.change(screen.getByLabelText("커맨더 포스 이어링 시세"), { target: { value: "30억" } });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(String(f.mock.calls.at(-1)[0])).toContain("/consult/mix?boss_defense=300&total=73000000000&prices=3000000000");
    expect(box.textContent).toContain("730억이면 21성이 가장 많이 올라요 — 강화 342억 + 살 템 30억 + 큐브·심볼 130억, 보스 실딜 +95.3%");
    expect(box.textContent).toContain("시세를 안 넣은 살 템 1개는 계산에 없어요");
    expect(screen.queryByText(/값은 이 730억에 들어 있지 않아요/)).toBeNull();          // '지금 템 그대로' 줄이 없는 응답이면 비교를 붙이지 않는다
    expect(box.textContent).toContain("살 템은 잠재·에디 없는 매물을 사서 큐브로 맞춘다고 봤어요(지금 템 수준 잠재가 이미 붙은 매물을 사면 큐브 전에 +77.2%부터 시작해요)");
    fireEvent.click(screen.getByRole("button", { name: "성별 비교" }));
    const rows = within(screen.getByRole("table", { name: "성별 비교" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(rows).toEqual(["17성강화 없음+ 큐브 5억+60.0%", "18성42억+ 큐브 20억+70.0%", "21성342억+ 큐브 130억+95.3%", "22성606억—248억 모자라요"]);
    fireEvent.click(screen.getByRole("button", { name: "칸별 목표 4개 보기" }));
    const picks = within(screen.getByRole("table", { name: "추천 조합 칸별 목표" })).getAllByRole("row").slice(1).map((r) => r.textContent);
    expect(picks).toEqual(["무기 제네시스 카르타에디 레전드리 2줄 마력 +12% · 마력 +9%+4.1%110억", "귀고리 커맨더 포스 이어링잠재 레전드리 2줄 INT +12% · INT +9%+1.1%20억",
                           "귀고리 커맨더 포스 이어링에디 지금 템 수준 INT +4%+0.2%5억", "심볼 어센틱심볼 : 아르크스심볼 7→8레벨 +2.2%44억"]);
    // 할 일 순서: 살 템(경매장) → 강화 → 큐브 — 고른 성(21)의 세팅에서 꺼낸다
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const steps = within(screen.getByRole("list", { name: "할 일 순서" })).getAllByRole("listitem").map((li) => li.textContent);
    expect(steps).toEqual([
      "경매장에서 살 템 2개 — 21성 이상, 잠재·에디 없는 매물 기준이에요(필요한 잠재·에디는 아래 큐브 칸에 들어 있어요)커맨더 포스 이어링 (30억) · 근원의 속삭임",
      "강화 1개 — 평균 563억 6262만에테르넬 메이지햇 18→21성",
      "큐브 2칸 — 평균 86억, 효율 높은 칸부터제네시스 카르타 에디 레전드리 2줄 · 커맨더 포스 이어링 잠재 레전드리 2줄 + 에디 지금 템 수준",
      "심볼 1개 — 강화 메소 44억, 지금 모은 심볼로 할 수 있는 만큼만아르크스 7→8레벨",
      "보스 실딜 +95.3% — 강화 342억 + 살 템 30억 + 큐브·심볼 130억 + 시세를 안 넣은 살 템 1개"]);
    fireEvent.click(screen.getByRole("button", { name: "21성 세팅 보기" }));                      // 위 탭이 그 성으로
    expect(within(screen.getByRole("tablist", { name: "목표 스타포스" })).getByRole("tab", { name: /21성/ })).toHaveAttribute("aria-selected", "true");
    // 가장 싼 성의 강화도 못 하면
    f.mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? { ...BEST, best: null, mix: null,
      stars: BEST.stars.map((x) => ({ ...x, delta_pct: null, short: x.raise_cost || 1200000000, short_text: x.raise_cost ? x.raise_cost_text : "12억" })) } : DATA));
    // (넣은 시세 30억이 5억보다 커서 강화가 없는 17성도 모자란다)
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "5억" } });
    expect(await screen.findByText(/강화·살 템만으로 12억 모자라요/)).toBeInTheDocument();
    expect(screen.queryByLabelText("추천 조합")).toBeNull();
  });

  it("할 일의 살 템 [찾기]는 화면 공유 평가에 '찾는 템'(부위·템·성)을 넘긴다", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    const onEvaluate = vi.fn();
    render(<ConsultPanel name="내신부레테" defense={300} onEvaluate={onEvaluate} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    fireEvent.click(await screen.findByRole("button", { name: "할 일 순서로 보기" }));
    fireEvent.click(screen.getByRole("button", { name: "근원의 속삭임 경매장에서 찾기" }));
    // 계획 비용 = 강화 342억 + 큐브 130억 + 넣은 다른 살 템 시세 0 — 이 템 값을 더하면 합계가 된다
    expect(onEvaluate).toHaveBeenCalledWith({ slot: "반지1", item: "근원의 속삭임", kind: "스타포스", grade: "21성 이상", target: [], star: 21,
                                              plan: { cost: 47200000000, gain: 95.31, missing: 1 } });
  });

  it("스타포스 이벤트를 켜면 그 조건으로 컨설팅·추천 조합을 다시 부른다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST
      : { ...DATA, events_label: String(u).includes("sf=") ? "스타포스 30% 할인 · 파괴 30% 감소" : "이벤트 없음" }));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    expect(document.querySelector(".consult-events legend").textContent).toContain("— 없음");
    fireEvent.click(screen.getByRole("button", { name: "샤이닝 스타포스" }));
    await screen.findByText(/— 스타포스 30% 할인 · 파괴 30% 감소/);
    expect(String(f.mock.calls.at(-1)[0])).toContain("/consult?boss_defense=300&sf=discount30,destroy_down30");
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    await screen.findByLabelText("추천 조합");
    expect(String(f.mock.calls.at(-1)[0])).toContain("&total=73000000000&prices=0&sf=discount30,destroy_down30");
  });

  it("가진 메소 칸은 목록을 펴지 않아도 결론 바로 아래에 있고, 넣으면 결론이 추천 조합으로 바뀐다(탭 결론은 비교로)", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    const head = () => document.querySelector(".consult-headline").textContent;
    expect(head()).toContain("22성 세팅으로 갈아타면 보스 실딜+77.2%");
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });     // 접힌 채로
    await screen.findByLabelText("추천 조합");
    expect(head()).toContain("730억이면 21성 추천 조합으로 보스 실딜+95.3%");
    expect(head()).toContain("비교: 21성 탭 결론 +77.2%(살 템에 지금 수준 잠재가 붙은 매물, 큐브 전)");   // 추천과 같은 성끼리
  });

  it("가진 메소는 이 브라우저에 캐릭터별로 기억한다", async () => {
    localStorage.clear();
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    const first = render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    first.unmount();
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    expect(screen.getByLabelText("컨설팅에 쓸 메소")).toHaveValue("730억");
    cleanup();
    render(<ConsultPanel name="다른캐릭터" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    expect(screen.getByLabelText("컨설팅에 쓸 메소")).toHaveValue("");
    localStorage.clear();
  });

  it("살 템에 화면 공유로 읽은 관측 매물이 있으면 건수·최저가를 보여 주고, 최저가를 시세 칸에 넣을 수 있다", async () => {
    // 실제 서버 응답 모양(2026-11-27): buy[*].observed
    const obs = { count: 3, min: 3000000000, min_text: "30억", min_star: 22, median: 4000000000, median_text: "40억", latest_day: "2026-11-25" };
    const data = { ...DATA, builds: DATA.builds.map((b) => ({ ...b, buy: b.buy.map((x, i) => ({ ...x, observed: i === 0 ? obs : null })) })) };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : data));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.click(screen.getByRole("button", { name: /보기$/ }));
    const o = screen.getByLabelText("커맨더 포스 이어링 관측 시세");
    expect(o.textContent).toBe("관측 매물 3건 · 최저 30억(22성) · 가운데 40억 · 마지막 2026-11-25 최저가 넣기");
    expect(screen.queryByLabelText("근원의 속삭임 관측 시세")).toBeNull();
    fireEvent.click(within(o).getByRole("button", { name: "최저가 넣기" }));
    expect(screen.getByLabelText("커맨더 포스 이어링 시세")).toHaveValue("30억");
    expect(within(screen.getByLabelText("커맨더 포스 이어링 관측 시세")).queryByRole("button")).toBeNull();   // 넣은 뒤엔 버튼이 없다
  });

  it("추천 조합에 HEXA 코어를 넣는다 — 조각 값(기본 700만)을 서버에 보내고, 바꾸면 그 값으로 다시 묻는다", async () => {
    const withHexa = { ...BEST, hexa: "ok", mix: { ...BEST.mix, hexa_source: "직업 기준값(연무장 상위 기록 중앙값)", picks: [...BEST.mix.picks,
      { slot: "헥사", kind: "헥사", name: "앱솔루트 레인", group: "헥사", kept: true, label: "1→2레벨", target: [], cost: 2.1e8, cost_text: "2억 1000만", gain_pct: 0.45, fragments: 30, erda: 1 }] } };
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? withHexa : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(String(f.mock.calls.at(-1)[0])).toContain("&fragment_price=7000000");
    expect(within(box).getByLabelText("메소 배분").textContent).toContain("헥사 2억");
    expect(box.textContent).toContain("이 값은 솔 에르다 1개가 있을 때예요");
    expect(String(f.mock.calls.at(-1)[0])).not.toContain("erda=");
    fireEvent.change(screen.getByLabelText("가진 솔 에르다 개수"), { target: { value: "40" } });
    await waitFor(() => expect(String(f.mock.calls.at(-1)[0])).toContain("&erda=40"));
    expect(box.textContent).toContain("가진 솔 에르다 40개 안에서 골랐어요 — 1개를 써요");
    fireEvent.change(screen.getByLabelText("가진 솔 에르다 개수"), { target: { value: "" } });
    await waitFor(() => expect(String(f.mock.calls.at(-1)[0])).not.toContain("erda="));
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const plan = screen.getByRole("list", { name: "할 일 순서" }).textContent;
    expect(plan).toContain("HEXA 코어 1개 — 조각 30개 × 700만 = 2억 1000만, 솔 에르다 1개도 필요해요(거래 불가 — 모자라면 그만큼 못 올려요)");
    expect(plan).toContain("앱솔루트 레인 1→2레벨");
    fireEvent.change(screen.getByLabelText("솔 에르다 조각 1개 값(만 메소)"), { target: { value: "900" } });
    await waitFor(() => expect(String(f.mock.calls.at(-1)[0])).toContain("&fragment_price=9000000"));
  });

  it("가진 메소를 읽지 못하면 그렇다고 알려 준다 — 조 단위는 읽는다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? BEST : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    const input = screen.getByLabelText("컨설팅에 쓸 메소");
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.change(input, { target: { value: "3000억원" } });
    expect(screen.getByRole("alert").textContent).toContain("읽지 못했어요");
    fireEvent.change(input, { target: { value: "1조 2000억" } });
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() => expect(String(f.mock.calls.at(-1)[0])).toContain("total=1200000000000"));
  });

  it("HEXA 스탯 코어는 헥사 비용에 같이 넣고, 할 일에는 평균값이라고 따로 적는다", async () => {
    const withStat = { ...BEST, hexa: "ok", mix: { ...BEST.mix, picks: [...BEST.mix.picks,
      { slot: "헥사", kind: "헥사스탯", name: "HEXA 스탯", group: "헥사", kept: true, label: "코어 II 메인 크리티컬 데미지 초기화 → 5레벨 이상", target: [], cost: 3.1e8, cost_text: "3억 1000만", gain_pct: 0.3, fragments: 30.4, reset_meso: 1e8 }] } };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? withStat : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(within(box).getByLabelText("메소 배분").textContent).toContain("헥사 3억");
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const plan = screen.getByRole("list", { name: "할 일 순서" }).textContent;
    expect(plan).toContain("HEXA 스탯 1개 — 조각 평균 30개 × 700만 + 초기화 메소 = 3억 1000만. 확률이라 조각 개수와 실딜 모두 평균이에요");
    expect(plan).toContain("코어 II 메인 크리티컬 데미지 초기화 → 5레벨 이상");
  });

  it("HEXA 스탯 종류 바꾸기는 헥사 비용에 넣고, 할 일에 바뀌는 종류를 적는다", async () => {
    const withType = { ...BEST, hexa: "ok", mix: { ...BEST.mix, picks: [...BEST.mix.picks,
      { slot: "헥사", kind: "헥사종류", name: "HEXA 스탯 종류 바꾸기", group: "헥사", kept: true, cores: 2, target: [], cost: 2e8, cost_text: "2억", gain_pct: 0.31, now_pct: -0.037,
        label: "코어 I: 주스탯(메인) 7·크뎀 6·마력 7 → 주스탯(메인) 7·마력 6·크뎀 7 / 코어 II: 크뎀(메인) 4·주스탯 10·마력 6 → 마력(메인) 4·주스탯 10·방무 6" }] } };
    vi.spyOn(globalThis, "fetch").mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? withType : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    const box = await screen.findByLabelText("추천 조합");
    expect(within(box).getByLabelText("메소 배분").textContent).toContain("헥사 2억");
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const plan = screen.getByRole("list", { name: "할 일 순서" }).textContent;
    expect(plan).toContain("HEXA 스탯 종류 바꾸기 — 코어 2개 × 1억 = 2억");
    expect(plan).toContain("레벨은 그대로고 종류만 바꿔요");
    // 2026-11-29 사용자: "환산주스탯에서 최적화하면 그냥 똑같이 나오던데" — 지금 템에서는 지금 배치가 맞고, 갈아탄 뒤에만 이득이라는 걸 적는다
    expect(plan).toContain("이 조합대로 템을 다 맞춘 뒤 기준이에요");
    expect(plan).toContain("지금 템 그대로면 오르지 않아서(−0.04%) 지금 배치가 맞아요");
    // 운영의 내신부레테는 지금 템에서도 +0.15%였다(2026-11-29) — 그때는 그 값을 그대로 적는다
    cleanup();
    const some = { ...withType, mix: { ...withType.mix, picks: withType.mix.picks.map((p) => (p.kind === "헥사종류" ? { ...p, now_pct: 0.151 } : p)) } };
    globalThis.fetch.mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? some : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    await screen.findByLabelText("추천 조합");
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const plan2 = screen.getByRole("list", { name: "할 일 순서" }).textContent;
    expect(plan2).toContain("지금 템 그대로면 +0.15%뿐이라 템을 맞춘 다음 마지막에 바꾸세요");
    expect(plan2).not.toContain("지금 배치가 맞아요");
    // 운영의 아델(2026-11-29): 갈아탄 뒤 +0.6%, 지금 템에서도 +0.56% — "뿐이라 마지막에"가 아니라 먼저 바꿔도 된다고 적는다
    cleanup();
    const early = { ...withType, mix: { ...withType.mix, picks: withType.mix.picks.map((p) => (p.kind === "헥사종류" ? { ...p, gain_pct: 0.6, now_pct: 0.561 } : p)) } };
    globalThis.fetch.mockImplementation(async (u) => ok(String(u).includes("/consult/mix") ? early : DATA));
    render(<ConsultPanel name="내신부레테" defense={300} />);
    await screen.findByRole("tablist", { name: "목표 스타포스" });
    fireEvent.change(screen.getByLabelText("컨설팅에 쓸 메소"), { target: { value: "730억" } });
    await screen.findByLabelText("추천 조합");
    fireEvent.click(screen.getByRole("button", { name: "할 일 순서로 보기" }));
    const plan3 = screen.getByRole("list", { name: "할 일 순서" }).textContent;
    expect(plan3).toContain("지금 템 그대로여도 +0.56% 올라서 먼저 바꿔도 돼요");
    expect(plan3).not.toContain("뿐이라");
    expect(plan).toContain("코어 II: 크뎀(메인) 4·주스탯 10·마력 6 → 마력(메인) 4·주스탯 10·방무 6");
  });
});
