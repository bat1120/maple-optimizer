import { useEffect, useRef, useState } from "react";
import { hrefFor, navigate } from "../router.js";
import { addRecent, clearRecent, closeHint, hintClosed, loadRecent } from "../recent.js";
import { getMarketStats } from "../api.js";
import Icon from "../ui/icons.jsx";
import { FLOW } from "../flow.js";

// 처음 온 사람용 안내 — 업그레이드 탭과 같은 4단계(flow.js). 실제 있는 기능만 적는다.
export const FIRST_STEPS = FLOW.map((s) => ({ title: s.title, text: s.home }));

export default function Home() {
  const [q, setQ] = useState("");
  const [recent, setRecent] = useState(loadRecent);
  const [showHint, setShowHint] = useState(() => !hintClosed());
  const box = useRef(null);
  const [stats, setStats] = useState(null); // 모인 경매장 관측 수(공개 통계) — 못 불러와도 화면은 그대로
  useEffect(() => { getMarketStats().then(setStats).catch(() => {}); }, []);
  useEffect(() => {
    const on = (e) => {
      // 다른 입력 칸(의견 보내기 글 칸 등)에 '/'를 칠 때는 가로채지 않는다(2026-12-03 프론트 리뷰: '1/2' 같은 글자가 안 써지고 검색 칸으로 튀었다)
      const t = e.target;
      const typing = t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
      if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) { e.preventDefault(); box.current?.focus(); }
    };
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);
  const submit = (e) => {
    e.preventDefault();
    const name = q.trim();
    if (!name) { box.current?.focus(); return; }
    addRecent(name);
    navigate({ page: "character", name });
  };
  const hideHint = () => { closeHint(); setShowHint(false); };
  return (
    <div className="home">
      <section className="hero" aria-labelledby="home-title">
        <h1 id="home-title">내 장비, 어디부터 바꿀까?</h1>
        {/* 2026-11-27: 홈 설명에 '메소를 모아 한 번에 갈아타기'(목표 세팅 컨설팅)가 없었다 — 이 사이트의 맨 위 답이다 */}
        <p className="hero-sub">닉네임으로 스펙을 불러와 보스 세팅 기준으로, 가진 메소로 어떤 템·몇 성으로 갈아탈지와 무엇부터 올릴지 알려 드려요.</p>
        <form role="search" className="hero-search" onSubmit={submit}>
          <div className="search-field">
            <Icon name="search" size={18} className="field-icon" />
            <input ref={box} type="search" name="nickname" autoComplete="off" spellCheck={false} aria-label="캐릭터 닉네임" placeholder="캐릭터 닉네임…"
                   value={q} onChange={(e) => setQ(e.target.value)} autoFocus />
            <kbd className="kbd" title="/ 키를 누르면 검색창으로 바로 가요">/</kbd>
          </div>
          <button type="submit" className="btn-lg">검색</button>
        </form>
        {recent.length > 0 && (
          <div className="recent" aria-label="최근 검색">
            <span className="recent-label">최근 검색</span>
            {recent.map((n) => <a key={n} className="chip chip-link" href={hrefFor({ page: "character", name: n })}>{n}</a>)}
            <button type="button" className="link-button" onClick={() => setRecent(clearRecent())}>지우기</button>
          </div>
        )}
        <p className="hero-foot muted small">
          {recent.length > 0 ? "최근 검색은 이 브라우저에만 저장돼요." : "닉네임만 정확히 넣으면 돼요 — 월드는 고르지 않아도 돼요."}
        </p>
      </section>

      <div className="home-below">
        {showHint && (
          <section className="first-visit" aria-labelledby="first-visit-title">
            <div className="first-visit-head">
              <h2 id="first-visit-title">처음이신가요? 닉네임을 검색하면 이렇게 진행해요</h2>
              <button type="button" className="icon-button" onClick={hideHint} aria-label="안내 닫기"><Icon name="close" size={16} /></button>
            </div>
            <ol className="step-list">
              {FIRST_STEPS.map((s) => (
                <li key={s.title}><strong>{s.title}</strong><span className="muted">{s.text}</span></li>
              ))}
            </ol>
          </section>
        )}

        <section className="home-index" aria-label="바로가기">
          <h2 className="index-title">캐릭터 없이 쓰는 도구</h2>
          <a className="index-row" href="/calc">
            <strong>스타포스·큐브 계산기</strong>
            <span className="muted small">기대 비용·파괴 횟수, 잠재 재설정 기대비용, 매물 vs 직작 — 캐릭터 없이도 돼요</span>
            <Icon name="chevron" size={16} className="index-go" />
          </a>
          <h2 className="index-title">계산 기준</h2>
          <dl className="basis">
            <div><dt>데이터</dt><dd>넥슨 Open API(약 15분 지연)</dd></div>
            <div><dt>실딜</dt><dd>언제나 보스 세팅 기준</dd></div>
            {/* 2026-12-02 유저 조사 20: 다른 계산기는 도핑 체크·서버 설정이 많아 헷갈린다 — 우리는 고정이라고 첫 화면에서 밝힌다 */}
            <div><dt>버프</dt><dd>늘 켜는 버프는 켬 · 도핑은 뺌(설정할 것 없음)</dd></div>
            <div><dt>큐브</dt><dd>공식 확률표</dd></div>
            {stats?.total > 0 && (
              <div><dt>경매장</dt><dd className="stat-inline">지금까지 모인 경매장 관측 {stats.total.toLocaleString("ko-KR")}건{stats.first_day ? ` (${stats.first_day}부터)` : ""}</dd></div>
            )}
          </dl>
        </section>
      </div>
    </div>
  );
}
