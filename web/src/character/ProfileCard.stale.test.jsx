import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import ProfileCard from "./ProfileCard.jsx";

afterEach(cleanup);
const summary = { character_class: "히어로", level: 280, date: null, profile: { name: "가" }, active_setting: { equipment: 1, hyper: 1, ability: 1 }, combat_power_reference: 1 };
const card = (extra) => render(<ProfileCard name="가" summary={{ ...summary, ...extra }} defense={300} onDefense={() => {}} onRefresh={() => {}} busy={false} />);

describe("데이터 시각 표시", () => {
  it("평소에는 약 15분 전 데이터", () => {
    card({ stale_minutes: null });
    expect(screen.getByText("약 15분 전 데이터")).toBeInTheDocument();
  });

  // 2026-11-25: 넥슨이 막히면 서버가 전에 받아 둔 값으로 답한다 — 얼마나 된 데이터인지 알려야 한다
  it("넥슨이 막혀 오래된 값을 보여 줄 때는 그 사실과 시간을 적는다", () => {
    card({ stale_minutes: 130 });
    expect(screen.getByText("넥슨 조회가 잠시 막혀 2시간 전 데이터를 보여 드려요")).toBeInTheDocument();
  });
});


describe("보스 세팅과 유니온·링크만 다를 때(2026-12-01)", () => {
  const best = (u, l) => ({ setting: { equipment: 1, hyper: 1, ability: 1, union: u, link: l }, stat_attack: 5 });
  it("인게임 기록을 보여 주되 조금 다를 수 있다고 적는다", () => {
    render(<ProfileCard name="가" summary={{ ...summary, active_setting: { equipment: 1, hyper: 1, ability: 1, union: 1, link: 1 } }} best={best(3, 1)}
                        defense={300} onDefense={() => {}} onRefresh={() => {}} busy={false} />);
    expect(screen.getByText("전투력(인게임 기록)")).toBeInTheDocument();
    expect(screen.getByText("지금 낀 유니온·링크 프리셋이 보스 세팅과 달라 보스 세팅 전투력과 조금 다를 수 있어요")).toBeInTheDocument();
  });
  it("모두 같으면 적지 않는다", () => {
    render(<ProfileCard name="가" summary={{ ...summary, active_setting: { equipment: 1, hyper: 1, ability: 1, union: 3, link: 1 } }} best={best(3, 1)}
                        defense={300} onDefense={() => {}} onRefresh={() => {}} busy={false} />);
    expect(screen.queryByText(/유니온·링크 프리셋이 보스 세팅과 달라/)).toBeNull();
  });
});

describe("보스 세팅 전투력은 오늘 정보로(2026-12-07)", () => {
  // 사용자: '검색하면 그 캐릭 정보를 다 불러오잖아 — 전투력도 오늘 거에서'. 예전 날의 기록은 그 뒤 오른 스펙이 빠져 작게만
  const best = { setting: { equipment: 1, hyper: 3, ability: 1, union: 1, link: 1 }, stat_attack: 5, power_estimate: 71856655 };
  const worn = { ...summary, active_setting: { equipment: 2, hyper: 1, ability: 2, union: 1, link: 1 }, combat_power_reference: 53610000 };
  it("오늘 추정을 크게, 그 세팅을 끼고 있던 날의 기록은 옆에 작게", () => {
    render(<ProfileCard name="가" summary={worn} best={best} power={{ status: "found", value: 64700000, date: "2026-12-01" }}
                        defense={300} onDefense={() => {}} onRefresh={() => {}} busy={false} />);
    expect(screen.getByText("전투력(보스 세팅)")).toBeInTheDocument();
    expect(screen.getByText("7,185만")).toBeInTheDocument();
    expect(screen.getByText(/오늘 추정 — 지금 낀 세팅 기록 5,361만 × 전투력 공식 비율\(보스 세팅 ÷ 지금 세팅\) · 12월 1일 실제 기록 6,470만/)).toBeInTheDocument();
    expect(screen.queryByText(/보스 세팅일 때의 게임 기록이에요/)).toBeNull();
  });
  it("예전 기록을 못 찾아도 오늘 추정은 바로 보여 준다", () => {
    render(<ProfileCard name="가" summary={worn} best={best} power={null} defense={300} onDefense={() => {}} onRefresh={() => {}} busy={false} />);
    expect(screen.getByText("7,185만")).toBeInTheDocument();
    expect(screen.queryByText("찾는 중…")).toBeNull();
  });
});

describe("제목", () => {
  it("캐릭터 화면의 h1은 닉네임 하나(2026-12-03 프론트 리뷰)", () => {
    card({});
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("가");
  });
});
