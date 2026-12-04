// 주소 ↔ 화면(2026-12-02 사용자: URL에 # 쓰지 말 것). /c/<닉네임>?tab=, /calc, /admin, /privacy, /.
// 서버는 이 주소들에 index.html을 준다(server/app.py). 예전 '#/c/…' 주소(북마크·공유 링크)는 열 때 새 주소로 바꾼다.
import { useEffect, useState } from "react";

export const TABS = ["summary", "upgrade", "calc"];

function routeOf(path, query) {
  const parts = (path || "").split("/").filter(Boolean);
  if (parts[0] === "c" && parts[1]) {
    const tab = new URLSearchParams(query || "").get("tab");
    let name = parts[1];
    try { name = decodeURIComponent(parts[1]); } catch { /* 잘못된 % 표기는 그대로 */ }
    return { page: "character", name, tab: TABS.includes(tab) ? tab : "summary" };
  }
  if (parts[0] === "calc") return { page: "calc" };
  if (parts[0] === "admin") return { page: "admin" };
  if (parts[0] === "privacy") return { page: "privacy" };
  return { page: "home" };
}

// 지금 주소(pathname + search) → 화면
export function parsePath(pathname, search = "") {
  return routeOf(pathname, String(search).replace(/^\?/, ""));
}

// 예전 해시 주소('#/c/레테?tab=upgrade') → 화면. 새 주소로 바꿀 때만 쓴다
export function parseHash(hash) {
  const raw = (hash || "").replace(/^#/, "");
  const [path, query = ""] = raw.split("?");
  return routeOf(path, query);
}

export function hrefFor(route) {
  if (route.page === "character") {
    const tab = route.tab && route.tab !== "summary" ? `?tab=${route.tab}` : "";
    return `/c/${encodeURIComponent(route.name)}${tab}`;
  }
  if (route.page === "calc") return "/calc";
  if (route.page === "admin") return "/admin";
  if (route.page === "privacy") return "/privacy";
  return "/";
}

const CHANGE = "maple-route";

export function navigate(route) {
  const href = typeof route === "string" ? route : hrefFor(route);
  if (href !== window.location.pathname + window.location.search) window.history.pushState(null, "", href);
  window.dispatchEvent(new Event(CHANGE));
}

// 예전 '#/…' 주소로 들어오면 같은 화면의 새 주소로 바꾼다(기록은 하나로)
export function upgradeLegacyHash() {
  const h = window.location.hash;
  if (!h.startsWith("#/")) return;
  window.history.replaceState(null, "", hrefFor(parseHash(h)));
}

// 같은 사이트 안의 링크(<a href="/c/…">)는 새로 불러오지 않고 화면만 바꾼다
function onLinkClick(e) {
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest?.("a[href]");
  if (!a || a.target || a.hasAttribute("download")) return;
  const href = a.getAttribute("href");
  if (!href || !href.startsWith("/") || href.startsWith("//") || href.startsWith("/api/")) return;
  e.preventDefault();
  navigate(href);
}

export function useRoute() {
  const read = () => parsePath(window.location.pathname, window.location.search);
  const [route, setRoute] = useState(() => { upgradeLegacyHash(); return read(); });
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener("popstate", on);
    window.addEventListener(CHANGE, on);
    document.addEventListener("click", onLinkClick);
    return () => {
      window.removeEventListener("popstate", on);
      window.removeEventListener(CHANGE, on);
      document.removeEventListener("click", onLinkClick);
    };
  }, []);
  return route;
}
