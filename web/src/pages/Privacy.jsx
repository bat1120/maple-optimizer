// 개인정보처리방침(2026-12-05 사용자: 광고 심사 신청 전에 만들 것). 내용은 서버 코드가 실제로 하는 일 그대로 —
// server/visits.py(날짜별 해시), server/feedback.py, 화면 분석·AI 상담(OpenAI, Langfuse), 브라우저 저장(localStorage).
// 저장 방식이 바뀌면 이 글도 같이 고친다.
import { navigate } from "../router.js";

export const PRIVACY_DATE = "2026-12-05";

export default function Privacy() {
  return (
    <article className="privacy-page">
      <header className="page-head">
        <div>
          <h1>개인정보처리방침</h1>
          <p className="page-sub">시행일 {PRIVACY_DATE} · 메이플 장비 최적화(maple-optimizer.com)는 넥슨과 관계없는 개인 프로젝트예요.</p>
        </div>
      </header>

      <section>
        <h2>1. 회원가입 없이 쓰는 사이트예요</h2>
        <p>이름·이메일·전화번호 같은 정보를 받지 않아요. 캐릭터 검색은 넥슨 Open API가 공개하는 게임 정보만 불러와요.</p>
      </section>

      <section>
        <h2>2. 처리하는 정보와 목적</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>정보</th><th>언제</th><th>목적</th><th>저장 방식</th></tr></thead>
            <tbody>
              <tr><td>검색한 캐릭터 닉네임과 그 캐릭터의 공개 게임 정보</td><td>캐릭터를 검색할 때</td><td>장비 계산 결과 보여 주기</td><td>넥슨 호출을 줄이려고 서버 캐시에 저장. 방문 통계에는 닉네임 대신 날짜가 들어간 해시만 남겨요</td></tr>
              <tr><td>접속 IP</td><td>사이트를 쓸 때</td><td>방문자 수 세기, 과도한 호출 막기</td><td>통계와 하루 한도에는 IP 대신 날짜가 들어간 해시만 저장해요. 서버 접속 기록(로그)에는 IP가 남을 수 있어요</td></tr>
              <tr><td>의견 글</td><td>[의견 보내기]를 쓸 때</td><td>사이트 개선</td><td>글·보낸 화면 이름·시각·날짜별 해시. 글에 직접 적은 내용 외의 개인정보는 받지 않아요</td></tr>
              <tr><td>공유한 화면의 캡처</td><td>화면 분석 기능을 켤 때만</td><td>툴팁·경매장 숫자 읽기</td><td>판독을 위해 OpenAI로 보내요. 화면 이미지는 이 사이트 서버에 저장하지 않고, 읽어 낸 경매장 매물의 이름·옵션·가격만 시세 기록으로 남겨요</td></tr>
              <tr><td>AI 상담에 적은 글</td><td>AI 상담을 쓸 때만</td><td>답변 만들기, 답변 품질 점검</td><td>OpenAI로 보내고, 대화 기록은 Langfuse(EU)에 남아요. IP는 남기지 않아요</td></tr>
              <tr><td>최근 검색·테마 설정</td><td>항상</td><td>편의 기능</td><td>여러분 브라우저(localStorage)에만 저장돼요. 브라우저에서 지우면 사라져요</td></tr>
            </tbody>
          </table>
        </div>
      </section>

      <section>
        <h2>3. 처리를 맡기는 곳(위탁·국외 이전)</h2>
        <ul>
          <li>Amazon Web Services(서울 리전) — 서버 운영</li>
          <li>NEXON Open API — 캐릭터 정보 조회(닉네임 전달)</li>
          <li>OpenAI(미국) — 화면 분석·AI 상담을 쓸 때만, 그 화면·글 전달</li>
          <li>Langfuse(EU) — AI 상담 기록</li>
          <li>jsDelivr — 글꼴 파일 제공(브라우저가 직접 받아요)</li>
        </ul>
        <p>위 목적 외에 다른 곳에 팔거나 넘기지 않아요.</p>
      </section>

      <section>
        <h2>4. 광고와 쿠키</h2>
        <p>이 사이트는 Google AdSense 광고를 붙일 수 있어요. 광고가 붙으면 Google 등 제3자 광고 업체가 쿠키를 써서
          이 사이트와 다른 사이트 방문 기록을 바탕으로 광고를 보여 줄 수 있어요.</p>
        <ul>
          <li>맞춤 광고는 <a href="https://adssettings.google.com" target="_blank" rel="noreferrer">Google 광고 설정</a>에서 끌 수 있어요.</li>
          <li>Google이 광고 쿠키를 쓰는 방식: <a href="https://policies.google.com/technologies/ads" target="_blank" rel="noreferrer">Google 광고 정책</a></li>
          <li>브라우저 설정에서 쿠키를 막을 수도 있어요. 막아도 이 사이트의 계산 기능은 그대로 쓸 수 있어요.</li>
        </ul>
        <p>이 사이트 자체는 관리자 로그인 외에는 쿠키를 쓰지 않아요.</p>
      </section>

      <section>
        <h2>5. 보관 기간과 삭제</h2>
        <p>캐릭터 캐시는 다시 불러오면 새 정보로 바뀌어요. 의견 글과 방문 통계는 사이트를 운영하는 동안 보관하고,
          요청하면 지워요. 해시는 날짜가 섞여 있어 다른 날의 기록과 이어 붙일 수 없어요.</p>
      </section>

      <section>
        <h2>6. 문의·삭제 요청</h2>
        <p>화면 아래 [의견 보내기]로 남겨 주세요. 삭제를 원하면 언제 무엇을 적었는지 함께 적어 주시면 찾아서 지울게요.</p>
      </section>

      <p className="muted small"><a href="/" onClick={(e) => { e.preventDefault(); navigate({ page: "home" }); }}>첫 화면으로</a></p>
    </article>
  );
}
