import { Suspense, lazy, useEffect, useRef } from "react";
import { useRoute } from "./router.js";
import { postHit } from "./api.js";
import TopBar from "./layout/TopBar.jsx";
import Home from "./pages/Home.jsx";
// 홈만 첫 묶음에 두고 나머지 화면은 들어갈 때 받는다(2026-12-03 프론트 리뷰: JS 355KB 한 덩어리 — 홈 첫 화면에 관리자·계산기 코드까지 받았다)
const Character = lazy(() => import("./pages/Character.jsx"));
const Calc = lazy(() => import("./pages/Calc.jsx"));
const Admin = lazy(() => import("./pages/Admin.jsx"));
const Privacy = lazy(() => import("./pages/Privacy.jsx"));
import FeedbackBox from "./FeedbackBox.jsx";
import { TAB_LABEL } from "./layout/BottomTabs.jsx";   // 탭 이름은 한 곳에서(전엔 여기 따로 적혀 있었다)

// 주소(/, /c/<닉네임>?tab=, /calc, /admin) → 화면. 관리자 화면은 메뉴에 두지 않는다.
const SITE = "메이플 장비 최적화";

// 탭 제목(2026-12-02 검색 등록): 화면마다 달라야 검색 결과·브라우저 탭에서 구분된다
export function titleFor(route) {
  if (route.page === "character") return `${route.name} ${TAB_LABEL[route.tab] || ""} — ${SITE}`.replace("  ", " ");
  if (route.page === "calc") return `스타포스·큐브 계산기 — ${SITE}`;
  if (route.page === "admin") return `관리자 — ${SITE}`;
  return SITE;
}

export default function App() {
  const route = useRoute();
  useEffect(() => { document.title = titleFor(route); }, [route]);
  // 화면이 바뀌면 키보드 초점을 본문 처음으로(2026-12-03 프론트 리뷰: 링크를 누른 뒤 초점이 사라진 링크에 남아 Tab이 페이지 맨 위부터 다시 돌았다).
  // 첫 화면은 건드리지 않는다. 스크롤은 그대로 둔다
  const first = useRef(true);
  const place = `${route.page}/${route.name || ""}/${route.tab || ""}`;
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    document.getElementById("main")?.focus({ preventScroll: true });
  }, [place]);
  // 방문자 세기(2026-12-02): 화면이 바뀔 때 화면 이름만. 관리자 화면은 세지 않는다(서버도 모르는 이름은 버린다)
  const hitKey = route.page === "character" ? `character:${route.tab}` : route.page;
  useEffect(() => { if (hitKey !== "admin") postHit(hitKey); }, [hitKey, route.name]);
  return (
    <>
      <a className="skip-link" href="#main"
         onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>본문으로 건너뛰기</a>
      <TopBar route={route} />
      <main id="main" tabIndex={-1} className={`page page-${route.page}`}>
        <Suspense fallback={<p className="muted page-loading" role="status">화면을 불러오는 중…</p>}>
          {route.page === "home" && <Home />}
          {route.page === "character" && <Character key={route.name} route={route} />}
          {route.page === "calc" && <Calc />}
          {route.page === "admin" && <Admin />}
          {route.page === "privacy" && <Privacy />}
        </Suspense>
      </main>
      <footer className="footer muted small">
        <FeedbackBox page={route.page === "character" ? `character:${route.tab}` : route.page} />
        {/* 넥슨 Open API 이용 조건의 출처 표기 문구(2026-11-27) */}
        <p>Data based on NEXON Open API · 약 15분 지연 · 이 사이트는 넥슨과 관계없는 개인 프로젝트예요</p>
        <p>최근 검색·테마 설정은 이 브라우저에만 저장돼요 · <a href="/privacy">개인정보처리방침</a></p>
      </footer>
    </>
  );
}
