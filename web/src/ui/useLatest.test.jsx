import { describe, expect, it } from "vitest";
import { renderHook } from "@testing-library/react";
import { useLatest } from "./useLatest.js";

describe("useLatest — 늦게 온 옛 응답 버리기", () => {
  it("새 요청을 시작하면 이전 요청은 더 이상 최신이 아니다", () => {
    const { result } = renderHook(() => useLatest());
    const first = result.current();
    expect(first()).toBe(true);
    const second = result.current();
    expect(first()).toBe(false);
    expect(second()).toBe(true);
  });

  it("화면을 떠나면 진행 중이던 요청도 버린다", () => {
    const { result, unmount } = renderHook(() => useLatest());
    const pending = result.current();
    unmount();
    expect(pending()).toBe(false);
  });
});
