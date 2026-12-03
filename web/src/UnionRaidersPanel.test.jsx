import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import UnionRaidersPanel from "./UnionRaidersPanel.jsx";
import { resetIconsForTest } from "./icons.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); resetIconsForTest(); });

const ok = (body) => ({ ok: true, status: 200, json: async () => body });
const DATA = {
  raiders: 49, known: 34, note: "나무위키 표",
  links: [{ name: "퍼미에이트", jobs: ["루미너스"], level: 2, to_level: 3, max: 3, now: "방어율 무시 6% 증가", after: "방어율 무시 9% 증가", delta_pct: 3.11 }],
  rows: [
    { kind: "raise", id: "IED", label: "방어율 무시", jobs: ["블래스터"], from_rank: "SS", to_rank: "SSS", level: 250, count: 1,
      now: "방어율 무시 5% 증가", after: "방어율 무시 6% 증가", delta_pct: 0.36, delta_all_pct: 0.36 },
    { kind: "raise", id: "INT", label: "INT", jobs: ["아크메이지(썬,콜)", "비숍", "플레임위자드", "루미너스"], from_rank: "SS",
      to_rank: "SSS", level: 250, count: 4, now: "INT 80 증가", after: "INT 100 증가", delta_pct: 0.06, delta_all_pct: 0.24 },
    { kind: "new", id: "ALL", label: "올스탯", jobs: ["레테"], from_rank: null, to_rank: "SS", level: 200, count: 1,
      now: null, after: "ALLSTAT 40, 최대 HP 2000 증가", delta_pct: 0.12, delta_all_pct: 0.12 },
  ],
};

describe("다음에 키울 유니온 공격대원", () => {
  it("공격대원·할 일·효과·실딜을 보여 주고, 같은 등급이 여럿이면 다 올렸을 때도 적는다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok(DATA));
    render(<UnionRaidersPanel name="행복누림공익" defense={300} autoLoad />);
    const table = await screen.findByRole("list", { name: "다음에 키울 유니온 공격대원" });
    // 아이콘 표(/api/item-icons)도 한 번 받으므로 첫 요청이 아닐 수 있다 — 목록에서 찾는다
    expect(f.mock.calls.map(([u]) => String(u))).toContain(`/api/character/${encodeURIComponent("행복누림공익")}/union-raiders?boss_defense=300`);
    expect(table.textContent).toContain("블래스터 (방어율 무시)");
    expect(table.textContent).toContain("SS → SSS (250레벨)");
    expect(table.textContent).toContain("INT 직업 하나 (아크메이지(썬,콜)·비숍·플레임위자드 등)");
    expect(table.textContent).toContain("지금 SS 4명");
    expect(table.textContent).toContain("4명 다 올리면");
    expect(table.textContent).toContain("새로 200레벨(SS)까지 키워 배치");
    expect(screen.getByText(/효과 49줄 중 실딜 효과 34줄/)).toBeTruthy();
    // 375px에서도 실딜이 이름 바로 옆에 보이게 — 카드 머리에 이름과 실딜이 같이 있다
    const first = table.querySelector(".union-item-head");
    expect(first.textContent).toContain("블래스터 (방어율 무시)");
    expect(first.textContent).toContain("+0.360%");
    const links = screen.getByRole("list", { name: "링크 스킬 다음 레벨" });
    expect(links.textContent).toContain("퍼미에이트");
    expect(links.textContent).toContain("2 → 3레벨 (최고 3)");
    expect(links.textContent).toContain("방어율 무시 6% 증가 → 방어율 무시 9% 증가");
  });

  it("올릴 효과가 없으면 그렇다고 말한다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, rows: [], links: [] }));
    render(<UnionRaidersPanel name="x" defense={300} autoLoad />);
    expect(await screen.findByText(/더 올릴 실딜 효과가 없어요/)).toBeTruthy();
    expect(screen.getByText(/다음 레벨에서 실딜이 오르는 링크가 없어요/)).toBeTruthy();
  });

  it("공격대 정보가 비어 오면 공격대원 추천 대신 그렇다고 말한다", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, raiders: 0, known: 0, rows: [] }));
    render(<UnionRaidersPanel name="x" defense={300} autoLoad />);
    expect(await screen.findByText(/유니온 공격대 정보를 주지 않아/)).toBeTruthy();
    expect(screen.queryByText(/더 올릴 실딜 효과가 없어요/)).toBeNull();
  });

  it("링크 줄에 넥슨 링크 아이콘을 붙이고, 표에 없으면 글자만(2026-12-03 화면 평가 27회차)", async () => {
    const ICON = "https://open.api.nexon.com/static/maplestory/skill/icon/PERM";
    const body = { ...DATA, links: [...DATA.links, { ...DATA.links[0], name: "노블레스", delta_pct: 0.2 }] };
    // '노블레스' 링크 아이콘이 없으면 템 '노블레스 로브' 아이콘이 붙으면 안 된다 — 링크는 '링크:이름'으로만 찾는다
    vi.spyOn(globalThis, "fetch").mockImplementation(async (url) => ok(String(url).includes("/item-icons")
      ? { icons: { "링크:퍼미에이트": ICON, "퍼미에이트": "https://wrong", "노블레스 로브": "https://wrong2" } } : body));
    render(<UnionRaidersPanel name="x" defense={300} autoLoad />);
    const links = await screen.findByRole("list", { name: "링크 스킬 다음 레벨" });
    const [perm, noble] = links.querySelectorAll("li");
    await waitFor(() => expect(perm.querySelector("img.item-icon")).toHaveAttribute("src", ICON));
    expect(perm.textContent).toContain("퍼미에이트");
    expect(noble.querySelector("img")).toBeNull();
    expect(noble.textContent).toContain("노블레스");
  });

  it("링크를 주는 직업을 적고, 여러 직업이면 셋까지만 보여 준다(2026-12-03 화면 평가 30회차)", async () => {
    const cyg = { ...DATA.links[0], name: "시그너스 블레스", jobs: ["나이트워커", "소울마스터", "스트라이커", "윈드브레이커", "플레임위자드"] };
    const none = { ...DATA.links[0], name: "모르는 링크", jobs: [] };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ ...DATA, links: [DATA.links[0], cyg, none] }));
    render(<UnionRaidersPanel name="x" defense={300} autoLoad />);
    const [perm, c, n] = (await screen.findByRole("list", { name: "링크 스킬 다음 레벨" })).querySelectorAll("li");
    expect(perm.textContent).toContain("링크를 주는 직업: 루미너스");
    expect(c.textContent).toContain("링크를 주는 직업: 나이트워커·소울마스터·스트라이커 등 5개");
    expect(n.textContent).not.toContain("링크를 주는 직업");   // 표에 없으면 줄을 만들지 않는다
  });

  it("보스를 빨리 바꾸면 늦게 온 이전 보스 결과가 새 결과를 덮지 않는다(2026-12-03 프론트엔드 점검)", async () => {
    const OLD = { ...DATA, rows: [{ ...DATA.rows[0], jobs: ["이전보스직업"] }] };
    let releaseOld;
    vi.spyOn(globalThis, "fetch").mockImplementation((u) => {
      const url = String(u);
      if (url.includes("boss_defense=300")) return new Promise((res) => { releaseOld = () => res(ok(OLD)); });
      if (url.includes("boss_defense=380")) return Promise.resolve(ok(DATA));
      return Promise.resolve(ok({}));
    });
    const view = render(<UnionRaidersPanel name="행복누림공익" defense={300} autoLoad />);
    view.rerender(<UnionRaidersPanel name="행복누림공익" defense={380} autoLoad />);
    const list = await screen.findByRole("list", { name: "다음에 키울 유니온 공격대원" });
    expect(list.textContent).toContain("블래스터 (방어율 무시)");
    await act(async () => { releaseOld(); });
    expect(screen.getByRole("list", { name: "다음에 키울 유니온 공격대원" }).textContent).not.toContain("이전보스직업");
    expect(screen.getByRole("button", { name: "다시 계산" })).toBeTruthy();   // 옛 요청이 끝나도 '계산 중'이 꼬이지 않는다
  });
});
