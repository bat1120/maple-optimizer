import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import Privacy from "./Privacy.jsx";

describe("개인정보처리방침(2026-12-05 광고 심사 준비)", () => {
  it("처리 항목·위탁·광고 쿠키·문의 방법을 적는다", () => {
    render(<Privacy />);
    expect(screen.getByRole("heading", { level: 1, name: "개인정보처리방침" })).toBeTruthy();
    const text = document.body.textContent;
    for (const s of ["접속 IP", "의견 글", "OpenAI", "Langfuse", "Google AdSense", "localStorage", "의견 보내기"]) expect(text).toContain(s);
    expect(screen.getByRole("link", { name: "Google 광고 설정" }).getAttribute("href")).toBe("https://adssettings.google.com");
  });
});
