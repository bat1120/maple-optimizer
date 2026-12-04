import { afterEach, describe, expect, it } from "vitest";
import { hrefFor, navigate, parseHash, parsePath, upgradeLegacyHash } from "./router.js";

afterEach(() => { window.history.replaceState(null, "", "/"); });

describe("주소 라우터(2026-12-02 사용자: URL에 # 쓰지 말 것)", () => {
  it("캐릭터 주소: 한글 닉네임과 탭", () => {
    expect(parsePath("/c/%EB%A0%88%ED%85%8C", "?tab=upgrade")).toEqual({ page: "character", name: "레테", tab: "upgrade" });
  });
  it("탭이 없거나 잘못되면 summary, 잘못된 % 표기에도 죽지 않는다", () => {
    expect(parsePath("/c/abc").tab).toBe("summary");
    expect(parsePath("/c/abc", "?tab=hack").tab).toBe("summary");
    expect(parsePath("/c/%E0%A4%A").name).toBe("%E0%A4%A");
  });
  it("계산기·관리자·첫 화면, 모르는 주소는 첫 화면", () => {
    expect(parsePath("/calc").page).toBe("calc");
    expect(parsePath("/admin").page).toBe("admin");
    expect(parsePath("/privacy").page).toBe("privacy");
    expect(parsePath("/scouter").page).toBe("home");  // 환산 채우기 안내 화면은 뺐다(2026-10-13)
    expect(parsePath("/").page).toBe("home");
    expect(parsePath("/c/").page).toBe("home");
  });
  it("hrefFor는 #이 없고 parsePath와 왕복한다(공백·특수문자 닉네임 포함)", () => {
    for (const r of [{ page: "character", name: "내 신부 레테", tab: "calc" }, { page: "calc" }, { page: "home" }, { page: "admin" }, { page: "privacy" }]) {
      const href = hrefFor(r);
      expect(href).not.toContain("#");
      const [path, search = ""] = href.split("?");
      const back = parsePath(path, search);
      expect(back.page).toBe(r.page);
      if (r.name) expect(back).toEqual(r);
    }
  });
  it("예전 '#/c/…' 주소(북마크·공유 링크)는 열 때 같은 화면의 새 주소로 바뀐다", () => {
    expect(parseHash("#/c/%EB%A0%88%ED%85%8C?tab=upgrade")).toEqual({ page: "character", name: "레테", tab: "upgrade" });
    window.history.replaceState(null, "", `/#/c/${encodeURIComponent("레테")}?tab=upgrade`);
    upgradeLegacyHash();
    expect(window.location.hash).toBe("");
    expect(decodeURIComponent(window.location.pathname) + window.location.search).toBe("/c/레테?tab=upgrade");
  });
  it("navigate는 주소를 바꾼다", () => {
    navigate({ page: "character", name: "레테", tab: "calc" });
    expect(decodeURIComponent(window.location.pathname) + window.location.search).toBe("/c/레테?tab=calc");
  });
});
