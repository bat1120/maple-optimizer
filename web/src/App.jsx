import { useEffect } from "react";
import { useRoute } from "./router.js";
import { postHit } from "./api.js";
import TopBar from "./layout/TopBar.jsx";
import Home from "./pages/Home.jsx";
import Character from "./pages/Character.jsx";
import Calc from "./pages/Calc.jsx";
import Admin from "./pages/Admin.jsx";
import FeedbackBox from "./FeedbackBox.jsx";

// 주소(/, /c/<닉네임>?tab=, /calc, /admin) → 화면. 관리자 화면은 메뉴에 두지 않는다.
const SITE = "메이플 장비 최적화";
const TAB_LABEL = { summary: "요약", upgrade: "업그레이드", calc: "계산기" };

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
  // 방문자 세기(2026-12-02): 화면이 바뀔 때 화면 이름만. 관리자 화면은 세지 않는다(서버도 모르는 이름은 버린다)
  const hitKey = route.page === "character" ? `character:${route.tab}` : route.page;
  useEffect(() => { if (hitKey !== "admin") postHit(hitKey); }, [hitKey, route.name]);
  return (
    <>
      <a className="skip-link" href="#main"
         onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>본문으로 건너뛰기</a>
      <TopBar route={route} />
      <main id="main" tabIndex={-1} className={`page page-${route.page}`}>
        {route.page === "home" && <Home />}
        {route.page === "character" && <Character key={route.name} route={route} />}
        {route.page === "calc" && <Calc />}
        {route.page === "admin" && <Admin />}
      </main>
      <footer className="footer muted small">
        <FeedbackBox page={route.page === "character" ? `character:${route.tab}` : route.page} />
        {/* 넥슨 Open API 이용 조건의 출처 표기 문구(2026-11-27) */}
        <p>Data based on NEXON Open API · 약 15분 지연 · 이 사이트는 넥슨과 관계없는 개인 프로젝트예요</p>
        <p>최근 검색·테마 설정은 이 브라우저에만 저장돼요</p>
      </footer>
    </>
  );
}
