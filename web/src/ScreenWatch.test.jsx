import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import ScreenWatch, { frameSize, withTipImages } from "./ScreenWatch.jsx";

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

const ok = (body) => ({ ok: true, status: 200, json: async () => body });
// 툴팁 칸 해시 흉내: 화면 전체가 툴팁 칸이고 밝기만 v
const tipFrame = (v) => ({ dark: new Array(1024).fill(1), lum: new Array(1024).fill(v) });

describe("screen watch panel", () => {
  it("화면 공유를 지원하지 않으면 안내한다", async () => {
    render(<ScreenWatch name="x" defense={300} capture={null} />);
    fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("화면 공유");
  });

  it("화면이 바뀌어 안정되면 분석을 보내고, 평가 결과와 중복 지문을 이어서 보낸다", async () => {
    vi.useFakeTimers();
    const hashes = [100, 100, 100, 180, 180];
    let k = 0;
    const capture = { start: async () => ({
      hash: () => tipFrame(hashes[Math.min(k++, hashes.length - 1)]),
      image: () => "data:image/jpeg;base64,AAA",
      stop: vi.fn(),
    }) };
    const item = { signature: "sig1", evaluated: true, slot: "반지4", delta_pct: 1.234, per_100m: 0.041, main_stat_gain: 712,
                   read: { name: "센 반지", price: 3e9, potentials: ["INT +12%"], starforce: 17 }, excluded: [],
                   // 실제 서버 응답 모양(2026-11-26): 개수가 달라지는 세트와 사라지거나 켜지는 단계의 효과
                   set_change: [{ set: "여명의 보스 세트", before: 3, after: 2, lost: ["올스탯 +10, 최대 HP +250, 공격력 +10, 마력 +10"], gained: [] },
                                { set: "보스 장신구 세트", before: 7, after: 8, lost: [], gained: [] }] };
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [item] }))
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [{ ...item, evaluated: false }] }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={capture} refreshMs={null} intervalMs={1500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 6; i++) await act(async () => { vi.advanceTimersByTime(1500); });
    expect(f).toHaveBeenCalledTimes(2);
    expect(JSON.parse(f.mock.calls[0][1].body)).toMatchObject({ name: "내신부레테", boss_defense: 300, seen: [] });
    expect(JSON.parse(f.mock.calls[1][1].body).seen).toEqual(["sig1"]);
    const cards = () => within(screen.getByRole("list", { name: "읽은 매물(억당 순)" }));
    expect(cards().getByText(/센 반지/)).toBeInTheDocument();
    // 카드: 이름 아래 '반지4 자리', 오른쪽 위 '보스 세팅 대비' 실딜(2026-11-26: 전부 보스 기준 — 전에는 '지금 템 대비')(2026-10-17 순위 카드 문법)
    const card = screen.getByRole("list", { name: "읽은 매물(억당 순)" }).firstElementChild;
    expect(card).toHaveTextContent("반지4 자리");
    expect(card).toHaveTextContent("보스 세팅 대비+1.234%");
    // 2026-11-26 실사용: 옵션은 좋은데 실딜이 낮게 나오는 까닭(세트 효과가 깨짐)을 카드에 적는다. 효과가 안 바뀌는 세트는 적지 않는다
    const setsNote = within(card).getByRole("list", { name: "세트 효과 변화" });
    expect(setsNote).toHaveTextContent("여명의 보스 세트 3→2개 · 사라지는 효과: 올스탯 +10, 최대 HP +250, 공격력 +10, 마력 +10");
    expect(setsNote).not.toHaveTextContent("보스 장신구 세트");
    // 2026-11-25: 게임 툴팁의 '전투력 증가량'과 기준이 다르다는 안내
    expect(screen.getByText(/게임 툴팁의 ‘전투력 증가량’은 지금 게임에서 끼고 있는 템 기준/)).toBeInTheDocument();
    expect(cards().getAllByText(/센 반지/)).toHaveLength(1);   // 같은 매물은 한 번만 표시
  });
});

describe("매물 카드의 툴팁 캡처(2026-12-02 사용자: 이름만 말고 캡처도)", () => {
  it("판독의 툴팁 번호에 맞는 상자를 보낸 화면에서 잘라 카드에 붙이고, 접힌 '툴팁 보기'로 보여 준다", async () => {
    vi.useFakeTimers();
    const hashes = [100, 100, 100, 180, 180];
    let k = 0;
    const crop = vi.fn(async (_image, box) => `data:image/jpeg;base64,TIP${box[0]}`);
    const capture = { start: async () => ({
      hash: () => tipFrame(hashes[Math.min(k++, hashes.length - 1)]),
      image: () => "data:image/jpeg;base64,FRAME",
      crop,
      stop: vi.fn(),
    }) };
    const item = { signature: "sig1", evaluated: true, slot: "반지4", delta_pct: 1, per_100m: 0.04, main_stat_gain: 700, excluded: [],
                   set_change: [], read: { name: "센 반지", price: 3e9, potentials: [], starforce: 17, tooltip: 1 } };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: true, items: [item], tip_boxes: [[10, 10, 50, 90], [400, 120, 720, 800]] }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={capture} refreshMs={null} intervalMs={1500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 6; i++) await act(async () => { vi.advanceTimersByTime(1500); });
    expect(crop).toHaveBeenCalledWith("data:image/jpeg;base64,FRAME", [400, 120, 720, 800]);   // tooltip 1번 상자
    const img = screen.getByRole("img", { name: "센 반지 툴팁 캡처" });
    expect(img).toHaveAttribute("src", "data:image/jpeg;base64,TIP400");
    expect(screen.getByText("화면에서 가져온 툴팁 보기")).toBeInTheDocument();
  });

  it("툴팁 번호나 상자가 없거나 자를 수 없으면 그림 없이 둔다", async () => {
    const a = { signature: "a", read: { tooltip: 0 } }, b = { signature: "b", read: {} }, c = { signature: "c", read: { tooltip: 5 } };
    const out = await withTipImages([a, b, c], "F", [[0, 0, 10, 10]], async () => null);
    expect(out.map((x) => x.tipImage)).toEqual([undefined, undefined, undefined]);
    expect(await withTipImages([a], "F", [], async () => "X")).toEqual([a]);
    expect((await withTipImages([a], "F", [[0, 0, 10, 10]], async () => "X"))[0].tipImage).toBe("X");
  });
});

describe("screen watch rows", () => {
  const base = { signature: "s2", evaluated: true, slot: "모자", setting: { equipment: 2, hyper: 3, ability: 2 },
                 delta_pct: 0.8, per_100m: null, main_stat_gain: 300, excluded: [],
                 read: { name: "에테르넬 메이지햇", category: "모자", part: "모자", starforce: 22,
                         total: { INT: 120, MATK: 60 }, potentials: ["INT +12%"], price: null } };

  it("읽은 총 옵션을 보여주고, 가격을 못 읽으면 입력해서 억당을 계산한다", async () => {
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      { ok: true, status: 200, json: async () => ({ ranking: [{ per_100m: 0.0178, main_stat_gain_per_100m: 6.7 }] }) });
    render(<ScreenWatch name="내신부레테" defense={300} capture={null} initialItems={[base]} />);
    expect(screen.getByText(/총옵션 INT 120 · 마력 60/)).toBeInTheDocument();
    expect(screen.getByText(/가격 못 읽음/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("에테르넬 메이지햇 가격"), { target: { value: "45억" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "억당 계산" })); });
    const body = JSON.parse(f.mock.calls[0][1].body);
    expect(f.mock.calls[0][0]).toBe(`/api/character/${encodeURIComponent("내신부레테")}/listings`);
    expect(body).toMatchObject({ setting: base.setting, boss_defense: 300,
                                 listings: [{ slot: "모자", name: "에테르넬 메이지햇", total: { INT: 120, MATK: 60 }, price: 4_500_000_000 }] });
    expect(await screen.findByText("+0.018%")).toBeInTheDocument();
    expect(screen.getByText("+0.018%").closest(".eff-value")).toHaveTextContent("1억 메소당 +0.018%");
  });

  it("평가를 보류한 이유를 보여준다", () => {
    const pending = { signature: "s3", evaluated: false, reason: "총 옵션을 읽지 못했어요", read: { name: "모자", potentials: ["LUK +13%"] } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[pending]} />);
    expect(screen.getByText(/총 옵션을 읽지 못했어요/)).toBeInTheDocument();
  });
});

describe("screen watch share target", () => {
  it("게임 창이나 웹 경매장 탭을 공유하라고 안내한다", () => {
    render(<ScreenWatch name="x" defense={300} capture={null} />);
    expect(screen.getByText(/게임 창/)).toHaveTextContent("창 모드");
  });
});

describe("screen watch pending rows", () => {
  const pen = { name: "이볼빙 녹스 마법깃펜", category: "보조무기", part: "보조무기", starforce: 0,
                total: { INT: 10 }, potentials: ["마력 +12%"], price: 32_799_999_999 };
  it("캐릭터 조회 전에 읽은 매물은 조회하면 다시 평가한다", async () => {
    const pending = { signature: "p1", evaluated: false, reason: "캐릭터를 먼저 조회해 주세요", read: pen };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ items: [
      { signature: "p1", evaluated: true, slot: "보조무기", delta_pct: -2.381, per_100m: -0.007, main_stat_gain: -900, excluded: [], read: pen }] }));
    const { rerender } = render(<ScreenWatch name="" defense={300} capture={null} initialItems={[pending]} />);
    expect(f).not.toHaveBeenCalled();
    await act(async () => { rerender(<ScreenWatch name="내신부레테" defense={300} capture={null} initialItems={[pending]} />); });
    expect(f.mock.calls[0][0]).toBe("/api/vision/evaluate");
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ name: "내신부레테", boss_defense: 300, listings: [pen] });
    const card = (await screen.findByText(/보조무기 자리/)).closest("li");
    expect(card).toHaveTextContent("보스 세팅 대비-2.381%");
  });

  it("목록에서만 본 매물(총옵션·잠재 없음)은 한 줄로 접는다", () => {
    const listOnly = (sig, price) => ({ signature: sig, evaluated: false, reason: "총 옵션을 읽지 못했어요",
      read: { name: "미트라의 분노 : 마법사", total: {}, potentials: [], price } });
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[listOnly("a", 9e9), listOnly("b", 1e10)]} />);
    expect(screen.getByText("목록에서 본 매물 2개 (툴팁을 띄우면 평가해요)")).toBeInTheDocument();
    expect(screen.queryAllByRole("listitem").filter((li) => !li.closest(".howto"))).toHaveLength(0); // 사용 방법 단계는 빼고 센다
  });
});

describe("screen watch fee", () => {
  it("화면에서 판매 수수료를 읽으면 알려준다", async () => {
    vi.useFakeTimers();
    const hashes = [100, 100, 100];
    let k = 0;
    const capture = { start: async () => ({ hash: () => tipFrame(hashes[Math.min(k++, 2)]),
                                            image: () => "data:image/jpeg;base64,AAA", stop: vi.fn() }) };
    vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: false, fee_rate: 0.03, items: [] }));
    const onFeeRate = vi.fn();
    render(<ScreenWatch name="x" defense={300} capture={capture} intervalMs={1500} onFeeRate={onFeeRate} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 4; i++) await act(async () => { vi.advanceTimersByTime(1500); });
    expect(onFeeRate).toHaveBeenCalledWith(0.03);
  });
});

describe("screen watch needs-check lines", () => {
  it("공식 옵션표에 없는 줄은 확인 필요로 표시한다", () => {
    const row = { signature: "u1", evaluated: true, slot: "장갑", delta_pct: 0.5, excluded: [],
                  unverified_lines: ["HP 회복 아이템 및 회복 스킬 +30%"],
                  read: { name: "에테르넬 나이트글러브", total: { STR: 253 }, potentials: ["크리티컬 데미지 +8%"], price: 1e10 } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[row]} />);
    expect(screen.getByText(/확인 필요: HP 회복 아이템 및 회복 스킬 \+30%/)).toBeInTheDocument();
  });
});

describe("screen watch corrections", () => {
  const row = { signature: "c1", frame_id: "1-abcdef12", evaluated: true, slot: "모자", delta_pct: 0.8, excluded: [],
                read: { name: "에테르넬 메이지햇", starforce: 25, total: { INT: 150 }, potential_lines: ["INT +13%"],
                        additional: ["마력 +10"], potentials: ["INT +13%", "마력 +10"], price: 5e9 } };

  it("잘못 읽은 값을 고치면 정답으로 보내고, 다시 평가된 줄로 바꾸고, 학습 데이터 수를 보여준다", async () => {
    const fixed = { ...row, signature: "c2", read: { ...row.read, starforce: 21, corrected: true } };
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(ok({ item: fixed }))
      .mockResolvedValueOnce(ok({ enabled: true, frames: 3, corrected: 1 }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={null} initialItems={[row]} />);
    fireEvent.click(screen.getByRole("button", { name: "고치기" }));
    fireEvent.change(screen.getByLabelText("스타포스"), { target: { value: "21" } });
    fireEvent.change(screen.getByLabelText("윗잠 (한 줄에 하나)"), { target: { value: "INT +13%" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "저장" })); });
    expect(f.mock.calls[0][0]).toBe("/api/vision/correct");
    const body = JSON.parse(f.mock.calls[0][1].body);
    expect(body).toMatchObject({ frame_id: "1-abcdef12", signature: "c1", name: "내신부레테", boss_defense: 300 });
    expect(body.fields).toEqual({ name: "에테르넬 메이지햇", starforce: 21, potentials: ["INT +13%"], additional: ["마력 +10"], price: 5e9 });
    expect(await screen.findByText(/21성/)).toBeInTheDocument();
    expect(screen.getByText(/고친 값/)).toBeInTheDocument();
    expect(screen.getByText("학습 데이터: 프레임 3장 · 고친 것 1건")).toBeInTheDocument();
  });

  it("학습 데이터가 꺼져 있으면(frame_id 없음) 고치기 버튼이 없다", () => {
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[{ ...row, frame_id: null }]} />);
    expect(screen.queryByRole("button", { name: "고치기" })).toBeNull();
  });
});

describe("screen watch queue", () => {
  it("읽는 중에도 다음 화면을 동시에 보낸다(최대 6개) — AI 한 장 7~10초라 한 장씩이면 훑는 속도를 못 따라간다", async () => {
    vi.useFakeTimers();
    const seq = [];
    for (let v = 0; v < 8; v++) seq.push(20 * v + 10, 20 * v + 10);
    let k = 0;
    const capture = { start: async () => ({
      hash: () => tipFrame(seq[Math.min(k++, seq.length - 1)]),
      image: () => `data:image/jpeg;base64,${Math.min(k, seq.length)}`,
      stop: vi.fn(),
    }) };
    const waiting = [];
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise((r) => waiting.push(r)));
    render(<ScreenWatch name="x" defense={300} capture={capture} refreshMs={null} intervalMs={500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 18; i++) await act(async () => { vi.advanceTimersByTime(500); });
    expect(f).toHaveBeenCalledTimes(6);                       // 여섯은 동시에, 나머지 둘은 줄에서 대기
    await act(async () => { waiting.splice(0).forEach((r) => r(ok({ tooltip_visible: true, items: [] }))); });
    for (let i = 0; i < 4; i++) await act(async () => { vi.advanceTimersByTime(500); });
    expect(f).toHaveBeenCalledTimes(8);
    const sent = f.mock.calls.map((c) => JSON.parse(c[1].body).image);
    expect(new Set(sent).size).toBe(8);
  });

  it("1초씩 10개를 훑어도 하나도 버리지 않는다(줄 40장)", async () => {
    vi.useFakeTimers();
    const seq = [];
    for (let v = 0; v < 10; v++) seq.push(20 * v + 10, 20 * v + 10);
    let k = 0;
    const capture = { start: async () => ({
      hash: () => tipFrame(seq[Math.min(k++, seq.length - 1)]),
      image: () => `data:image/jpeg;base64,${Math.min(k, seq.length)}`,
      stop: vi.fn(),
    }) };
    const waiting = [];
    const f = vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise((r) => waiting.push(r)));
    render(<ScreenWatch name="x" defense={300} capture={capture} refreshMs={null} intervalMs={500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 22; i++) await act(async () => { vi.advanceTimersByTime(500); });
    for (let round = 0; round < 6; round++) {
      await act(async () => { waiting.splice(0).forEach((r) => r(ok({ tooltip_visible: true, items: [] }))); });
      await act(async () => { vi.advanceTimersByTime(500); });
    }
    expect(f).toHaveBeenCalledTimes(10);
  });
});

describe("screen watch quick hover", () => {
  it("템마다 0.5초만 마우스를 대도 전부 보낸다(기본 0.25초 간격) — 2026-10-06 실측 재현: 0.5초 간격이면 0/20", async () => {
    vi.useFakeTimers();
    const t0 = Date.now();
    const capture = { start: async () => ({
      hash: () => tipFrame(10 + 20 * (Math.floor((Date.now() - t0) / 500) % 10)), // 0.5초마다 다른 템
      image: () => `data:image/jpeg;base64,${Math.floor((Date.now() - t0) / 500)}`,
      stop: vi.fn(),
    }) };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: true, items: [] }));
    render(<ScreenWatch name="x" defense={300} capture={capture} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 20; i++) await act(async () => { vi.advanceTimersByTime(250); });   // 5초 = 템 10개
    const sent = new Set(f.mock.calls.filter((c) => c[0] === "/api/vision/listings").map((c) => JSON.parse(c[1].body).image));
    expect(sent.size).toBeGreaterThanOrEqual(9);
  });
});

describe("screen watch equipment scoring", () => {
  it("읽은 툴팁을 넥슨 API 착용 템과 채점해 정확도와 틀린 항목을 보여준다", async () => {
    const row = { signature: "e1", evaluated: false, read: { name: "에테르넬 메이지글러브", starforce: 22, total: { INT: 100 },
                  potential_lines: ["크리티컬 데미지 +8%"], additional: [], potentials: ["크리티컬 데미지 +8%"] } };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({
      matched: 1, unmatched: [], fields_ok: 12, fields: 13, accuracy: 0.9231,
      items: [{ name: "에테르넬 메이지글러브", ok: 12, n: 13, miss: ["스타포스: 정답 22 / 읽음 21"] }] }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={null} initialItems={[row]} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "장비창 채점" })); });
    expect(f.mock.calls[0][0]).toBe("/api/vision/score");
    expect(JSON.parse(f.mock.calls[0][1].body)).toMatchObject({ name: "내신부레테", reads: [{ name: "에테르넬 메이지글러브", starforce: 22 }] });
    expect(screen.getByText(/착용 템 1개 채점 · 항목 정확도 92.3% \(12\/13\)/)).toBeInTheDocument();
    expect(screen.getByText(/스타포스: 정답 22 \/ 읽음 21/)).toBeInTheDocument();
  });
});

describe("screen watch scoring button visibility", () => {
  it("캐릭터를 조회했으면 채점 버튼이 항상 보인다(서버가 읽은 판독을 기억한다)", () => {
    render(<ScreenWatch name="내신부레테" defense={300} capture={null} />);
    expect(screen.getByRole("button", { name: "장비창 채점" })).toBeEnabled();
  });

  it("채점 결과는 모든 템을 ✓/✗로 보여주고, 초기화하면 서버 기억도 지운다", async () => {
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(ok({ matched: 2, unmatched: [], fields_ok: 32, fields: 33, accuracy: 0.97, note: "",
        items: [{ name: "도전자의 신발", ok: 15, n: 15, miss: [] },
                { name: "에테르넬 메이지글러브", ok: 14, n: 15, miss: ["레벨: 정답 250 / 읽음 225"] }] }))
      .mockResolvedValueOnce(ok({ cleared: true }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={null} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "장비창 채점" })); });
    expect(screen.getByText("✓ 도전자의 신발 15/15")).toBeInTheDocument();
    expect(screen.getByText(/✗ 에테르넬 메이지글러브 14\/15 — 레벨: 정답 250 \/ 읽음 225/)).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "채점 초기화" })); });
    expect(f.mock.calls[1][0]).toBe("/api/vision/score/reset");
    expect(screen.queryByText("✓ 도전자의 신발 15/15")).toBeNull();
  });
});

describe("screen watch equipped reads", () => {
  it("장비창에서 읽은 착용 템도 모아서 보여주고 채점에 넣는다", async () => {
    vi.useFakeTimers();
    const seq = [10, 10, 60, 60, 60, 60];
    let k = 0;
    const capture = { start: async () => ({ hash: () => tipFrame(seq[Math.min(k++, 5)]),
                                            image: () => `data:image/jpeg;base64,${k}`, stop: vi.fn() }) };
    const ring = { name: "여명의 가디언 엔젤 링", starforce: 18, potential_lines: ["INT +9%"], additional: [], total: { INT: 50 } };
    const pendant = { name: "데이브레이크 펜던트", starforce: 22, potential_lines: ["INT +9%"], additional: [], total: { INT: 80 } };
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [], equipped_items: [ring] }))
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [], equipped_items: [pendant, ring] }))
      .mockResolvedValueOnce(ok({ matched: 2, unmatched: [], fields_ok: 10, fields: 10, accuracy: 1, items: [], note: "" }));
    render(<ScreenWatch name="내신부레테" defense={300} capture={capture} refreshMs={null} intervalMs={500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 6; i++) await act(async () => { vi.advanceTimersByTime(500); });
    expect(screen.getByText(/착용 템 2개: 여명의 가디언 엔젤 링, 데이브레이크 펜던트/)).toBeInTheDocument();
    vi.useRealTimers();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "장비창 채점" })); });
    const body = JSON.parse(f.mock.calls[2][1].body);
    expect(body.reads.map((r) => r.name).sort()).toEqual(["데이브레이크 펜던트", "여명의 가디언 엔젤 링"]);
  });
});

describe("screen watch tooltips only", () => {
  it("기본은 툴팁 있는 화면만 읽고, 목록 화면도 읽기를 켜면 함께 보낸다", async () => {
    vi.useFakeTimers();
    let k = 0;
    const seq = [10, 10, 60, 60, 60];
    const capture = { start: async () => ({ hash: () => tipFrame(seq[Math.min(k++, 4)]),
                                            image: () => "data:image/jpeg;base64,A", stop: vi.fn() }) };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: false, items: [] }));
    render(<ScreenWatch name="x" defense={300} capture={capture} intervalMs={500} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 2; i++) await act(async () => { vi.advanceTimersByTime(500); });
    expect(JSON.parse(f.mock.calls[0][1].body).tooltips_only).toBe(true);
    fireEvent.click(screen.getByLabelText(/목록 화면도 읽기/));
    for (let i = 0; i < 3; i++) await act(async () => { vi.advanceTimersByTime(500); });
    expect(JSON.parse(f.mock.calls.at(-1)[1].body).tooltips_only).toBe(false);
  });
});

describe("screen watch special ring", () => {
  it("특수 반지 매물에는 효과 미반영·레벨 비교 안내를 보여준다", () => {
    const row = { signature: "r", evaluated: true, slot: "반지3", delta_pct: -0.1, per_100m: null, main_stat_gain: -20, excluded: [],
                  special_ring_note: "특수 반지 스킬 효과는 실딜 계산에 없어요 — 스탯만 계산했어요. 이 매물 4레벨 · 지금 낀 컨티뉴어스 링 3레벨",
                  read: { name: "컨티뉴어스 링", total: { INT: 3 }, potentials: [], price: 5e9 } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[row]} />);
    expect(screen.getByText(/이 매물 4레벨 · 지금 낀 컨티뉴어스 링 3레벨/)).toBeInTheDocument();
  });
});

describe("screen watch corrected name", () => {
  it("이름을 아는 템 이름으로 맞췄으면 읽은 글자와 함께 알려 준다 — 2026-11-13 '캐먼더 포스 이어링'", () => {
    const row = { signature: "n", evaluated: true, slot: "귀고리", delta_pct: 0.1, per_100m: null, main_stat_gain: 5, excluded: [],
                  read: { name: "커맨더 포스 이어링", name_read: "캐먼더 포스 이어링", total: { INT: 3 }, potentials: [], price: 5e9 } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[row]} />);
    expect(screen.getByText(/'캐먼더 포스 이어링'로 읽어 '커맨더 포스 이어링'로 맞췄어요/)).toBeInTheDocument();
  });

  it("툴팁이 가린 가격을 목록에서 읽어 붙였으면 알려 준다 — 2026-11-13", () => {
    const row = { signature: "p", evaluated: true, slot: "귀고리", delta_pct: 0.02, per_100m: 0.0002, main_stat_gain: 5, excluded: [],
                  read: { name: "커맨더 포스 이어링", total: { INT: 92 }, potentials: [], price: 8079999999, price_source: "목록" } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[row]} />);
    expect(screen.getByText(/가격은 경매장 목록 줄에서 읽었어요/)).toBeInTheDocument();
  });

  it("읽은 이름 그대로면(서버가 name_read를 늘 채운다) 안내하지 않는다", () => {
    const row = { signature: "m", evaluated: true, slot: "귀고리", delta_pct: 0.1, per_100m: null, main_stat_gain: 5, excluded: [],
                  read: { name: "커맨더 포스 이어링", name_read: "커맨더 포스 이어링", total: { INT: 3 }, potentials: [], price: 5e9 } };
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[row]} />);
    expect(screen.queryByText(/로 맞췄어요/)).not.toBeInTheDocument();
  });
});

describe("screen watch twinkling tooltip", () => {
  it("별 반짝이 때문에 툴팁이 한 번도 '멈춘' 적이 없어도 0.5초마다 보낸다 — 2026-10-06: 마우스를 다 댔는데 5개만 인식", async () => {
    vi.useFakeTimers();
    let k = 0;
    const capture = { start: async () => ({
      hash: () => tipFrame(k++ % 2 ? 100 : 120),   // 0.25초마다 반짝임(매번 바뀜)
      image: () => `data:image/jpeg;base64,${k}`,
      stop: vi.fn(),
    }) };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: true, items: [] }));
    render(<ScreenWatch name="x" defense={300} capture={capture} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 12; i++) await act(async () => { vi.advanceTimersByTime(250); });   // 3초
    const n = f.mock.calls.filter((c) => c[0] === "/api/vision/listings").length;
    expect(n).toBeGreaterThanOrEqual(4);
    expect(n).toBeLessThanOrEqual(7);   // 0.5초 간격 상한
  });
});


describe("screen watch public mode (일반 유저, 2026-10-07)", () => {
  it("관리자 기능(채점·학습 데이터·목록 읽기)은 숨기고 오늘 남은 분석 횟수를 보여준다", async () => {
    vi.useFakeTimers();
    let k = 0;
    const capture = { start: async () => ({ hash: () => tipFrame(k++ < 2 ? 10 : 90), image: () => "data:image/jpeg;base64,AAAA", stop: vi.fn() }) };
    const f = vi.spyOn(globalThis, "fetch").mockResolvedValue(ok({ tooltip_visible: true, items: [], ai_remaining: 19 }));
    render(<ScreenWatch name="x" defense={300} capture={capture} admin={false} />);
    expect(screen.getByRole("heading", { name: "경매장 화면 평가" })).toBeInTheDocument();
    expect(screen.getByText(/익명 시세 데이터로 쌓여요/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "장비창 채점" })).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 4; i++) await act(async () => { vi.advanceTimersByTime(250); });
    expect(screen.getByText(/오늘 남은 분석 19회/)).toBeInTheDocument();
    const urls = f.mock.calls.map((c) => c[0]);
    expect(urls.every((u) => u === "/api/vision/listings")).toBe(true);   // 학습 데이터 조회(관리자 API)를 부르지 않는다
  });

  it("한도가 끝나면 서버 문구를 그대로 보여준다", async () => {
    vi.useFakeTimers();
    let k = 0;
    const capture = { start: async () => ({ hash: () => tipFrame(k++ < 2 ? 10 : 90), image: () => "data:image/jpeg;base64,AAAA", stop: vi.fn() }) };
    vi.spyOn(globalThis, "fetch").mockResolvedValue({ ok: false, status: 429, json: async () => ({ code: "VISION_QUOTA", message: "오늘 화면 평가 한도(20회)를 다 썼어요. 내일 다시 써 주세요." }) });
    render(<ScreenWatch name="x" defense={300} capture={capture} admin={false} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    for (let i = 0; i < 4; i++) await act(async () => { vi.advanceTimersByTime(250); });
    expect(screen.getByRole("alert")).toHaveTextContent("오늘 화면 평가 한도(20회)를 다 썼어요");
  });
});

describe("screen watch how-to", () => {
  it("사용 방법을 펼쳐 볼 수 있다(PC 브라우저·창 공유·마우스 0.5초·문제 해결)", () => {
    render(<ScreenWatch name="x" defense={300} capture={null} admin={false} />);
    const how = screen.getByText("사용 방법").closest("details");
    expect(how).toHaveTextContent("크롬");
    expect(how).toHaveTextContent("창");
    expect(how).toHaveTextContent("0.5초");
    expect(how).toHaveTextContent("검게");
  });
});

// 2026-10-13: 환산주스탯(MapleScouter) 운영자가 연동은 어렵다고 답함 → 그 사이트에 자동으로 접근하는 북마크·확장은 뺐다.
// 사람이 손으로 비교할 수 있게 '변화량 복사'(읽는 글)만 남긴다.
const ROW = { signature: "s1", evaluated: true, slot: "장갑", delta_pct: 0.84, per_100m: 0.084, main_stat_gain: 480, excluded: [],
              read: { name: "에테르넬 메이지글러브", total: { INT: 100 }, potentials: ["INT +12%"], price: 1e10 },
              scouter: { v: 1, slot: "장갑", from: "도전자의 장갑", to: "에테르넬 메이지글러브", name: "내신부레테",
                         rows: { main: ["INT"], sub: ["LUK"], attack: "마력" }, fields: { "INT|기본": 30, "보스 데미지": 10 },
                         ied_add: [], ied_remove: [] } };

describe("screen watch 변화량 복사", () => {
  afterEach(() => { document.documentElement.removeAttribute("data-mapleopt-ext"); });
  it("평가된 매물에 [변화량 복사] — 사람이 읽는 요약만 넣고, 자동 채우기 줄·북마크 안내는 없다", async () => {
    const writeText = vi.fn().mockResolvedValue();
    Object.assign(navigator, { clipboard: { writeText } });
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[ROW]} admin={false} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "변화량 복사" })); });
    const text = writeText.mock.calls[0][0];
    expect(text).toContain("장갑: 도전자의 장갑 → 에테르넬 메이지글러브");
    expect(text).toContain("INT +30");
    expect(text).toContain("보스 데미지 +10%");
    expect(text).not.toContain("MAPLEOPT1");
    expect(text).not.toContain("북마크");
    expect(screen.getByText(/복사했어요/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /환산 채우기 설치/ })).toBeNull();
  });
  it("확장이 깔려 있어도 [MapleScouter에 넣기] 버튼은 없다", () => {
    document.documentElement.setAttribute("data-mapleopt-ext", "0.1.0");
    render(<ScreenWatch name="x" defense={300} capture={null} initialItems={[ROW]} admin={false} />);
    expect(screen.queryByRole("button", { name: "MapleScouter에 넣기" })).toBeNull();
    expect(screen.queryByRole("button", { name: "환산용 복사" })).toBeNull();
  });
});

// 2026-10-17: 읽은 순서대로 쌓여 비교가 어려웠다 → 억당 높은 순, 평가 못 한 매물은 맨 뒤
describe("screen watch cards order", () => {
  it("읽은 매물 카드를 억당 높은 순으로 놓고, 평가 못 한 매물은 뒤로 보낸다", () => {
    const mk = (sig, name, per, evaluated = true) => ({ signature: sig, evaluated, slot: "모자", delta_pct: 1, per_100m: per,
                                                         read: { name, price: 1e9, total: { INT: 10 }, potentials: ["INT +9%"] } });
    render(<ScreenWatch name="내신부레테" capture={null} admin={false}
                        initialItems={[mk("a", "느린 모자", 0.01), mk("c", "못 본 모자", null, false), mk("b", "빠른 모자", 0.05)]} />);
    const names = [...screen.getByRole("list", { name: "읽은 매물(억당 순)" }).children].map((li) => li.querySelector("strong").textContent);
    expect(names).toEqual(["빠른 모자", "느린 모자", "못 본 모자"]);
  });
});

describe("frameSize", () => {
  it("2560(울트라와이드·QHD)까지는 줄이지 않는다 — 0.75배로 줄이면 경매장 목록 숫자를 못 읽는다(2026-11-13 실측)", () => {
    expect(frameSize(2560, 1080)).toEqual({ width: 2560, height: 1080 });
    expect(frameSize(1920, 1080)).toEqual({ width: 1920, height: 1080 });
    expect(frameSize(3840, 2160)).toEqual({ width: 2560, height: 1440 });
    expect(frameSize(0, 0)).toEqual({ width: 1920, height: 900 });
  });
});

describe("screen watch recognized count", () => {
  it("인식 개수는 AI와 상관없이 서버가 센 값을 바로 보여 주고, 분석이 다 끝나면 카드를 한 번에 띄운다(2026-11-14 요청)", async () => {
    vi.useFakeTimers();
    let k = 0;
    const seq = [10, 10, 60, 60];
    const capture = { start: async () => ({ hash: () => tipFrame(seq[Math.min(k++, 3)]),
                                            image: () => `data:image/jpeg;base64,${k}`, stop: vi.fn() }) };
    const item = { signature: "s1", evaluated: true, delta_pct: 0.1, per_100m: 0.01, price: 8_079_999_999,
                   read: { name: "커맨더 포스 이어링", starforce: 18, total: { INT: 92 }, potentials: ["INT +9%"],
                           price: 8_079_999_999, price_source: "목록" } };
    const f = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [], recognized: 1, analyzing: 1 }))
      .mockResolvedValueOnce(ok({ tooltip_visible: true, items: [item], recognized: 2, analyzing: 1 }))
      .mockResolvedValue(ok({ tooltip_visible: true, items: [], recognized: 2, analyzing: 0 }));
    render(<ScreenWatch name="x" defense={300} capture={capture} refreshMs={null} />);
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    await act(async () => { vi.advanceTimersByTime(250); });
    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("인식한 매물 1개");
    expect(status).toHaveTextContent("분석 중 1개");
    const scanId = JSON.parse(f.mock.calls[0][1].body).scan_id;
    expect(scanId).toBeTruthy();
    await act(async () => { vi.advanceTimersByTime(500); });
    expect(screen.getByRole("status")).toHaveTextContent("인식한 매물 2개");
    expect(screen.queryByText(/커맨더 포스 이어링/)).toBeNull();          // 하나 끝났어도 분석 중이 남으면 카드는 아직
    expect(screen.getByText(/분석이 끝나면 한 번에 보여 드려요/)).toBeInTheDocument();
    k = 0;
    for (let i = 0; i < 3; i++) await act(async () => { vi.advanceTimersByTime(250); });
    expect(screen.getByRole("status")).not.toHaveTextContent("분석 중");
    expect(screen.getByText(/커맨더 포스 이어링/)).toBeInTheDocument(); // 다 끝나면 한 번에
    expect(f.mock.calls.every((c) => JSON.parse(c[1].body).scan_id === scanId)).toBe(true);
  });
});

describe("screen watch new scan", () => {
  it("다시 연결하면 이전 스캔 카드를 지운다 — 인식 개수(연결마다 0부터)와 카드 수가 어긋났다(2026-11-14: 4개 인식에 카드 7~8장)", async () => {
    const old = { signature: "old", evaluated: true, delta_pct: 0.1, per_100m: 0.01, price: 1e9,
                  read: { name: "센 반지", starforce: 0, total: { INT: 5 }, potentials: ["INT +12%"], price: 1e9 } };
    const capture = { start: async () => ({ hash: () => tipFrame(10), image: () => "data:image/jpeg;base64,1", stop: vi.fn() }) };
    vi.spyOn(globalThis, "fetch").mockImplementation(() => new Promise(() => {}));
    render(<ScreenWatch name="x" defense={300} capture={capture} initialItems={[old]} refreshMs={null} />);
    expect(screen.getByText(/센 반지/)).toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "경매장 화면 연결" })); });
    expect(screen.queryByText(/센 반지/)).toBeNull();
  });

  it("컨설팅 '할 일'에서 넘어온 찾는 템(부위·템 이름·성)을 위에 보여 준다", () => {
    render(<ScreenWatch name="x" defense={300} capture={null} admin={false}
                        target={{ slot: "반지1", item: "근원의 속삭임", kind: "스타포스", grade: "21성 이상", target: [] }} />);
    expect(screen.getByRole("note", { name: "찾는 조건" })).toHaveTextContent("부위반지1템근원의 속삭임스타포스21성 이상");
  });

  it("읽은 매물이 찾는 템이면 성이 계획에 맞는지와 그 값이면 계획 합계가 얼마인지 카드에 적는다", () => {
    const listing = (star, price, potentials = []) => ({ signature: `s${star}${price}`, evaluated: true, slot: "반지1", delta_pct: 3.2, per_100m: 0.01,
      read: { name: "근원의 속삭임", starforce: star, starforce_source: "별 세기", price, potentials, total: {} } });
    const target = { slot: "반지1", item: "근원의 속삭임", kind: "스타포스", grade: "21성 이상", target: [], star: 21,
                     plan: { cost: 47200000000, gain: 95.31, missing: 1 } };
    render(<ScreenWatch name="x" defense={300} capture={null} admin={false} target={target}
                        initialItems={[listing(22, 30000000000, ["INT +9%"]), listing(17, 5000000000)]} />);
    const notes = screen.getAllByLabelText("찾는 템").map((n) => n.textContent);
    expect(notes).toEqual([
      "찾는 템이에요 · 22성 — 계획(21성 이상)에 맞아요 · 이 값이면 계획 합계 772억(시세 모르는 살 템 1개 빼고), 보스 실딜 +95.3% · 붙은 잠재는 계획에 없던 덤이에요(계획은 잠재 없는 매물 기준)",
      "찾는 템이에요 · 17성 — 계획은 21성 이상이에요 · 이 값이면 계획 합계 522억(시세 모르는 살 템 1개 빼고), 보스 실딜 +95.3%"]);
  });
});
