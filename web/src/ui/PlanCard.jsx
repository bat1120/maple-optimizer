// AI 답변 옆에 그리는 계획 카드(2026-12-07 사용자: 'AI 답변도 가독성 좋게 — JSON 형식으로 뿌려 주던가').
// 서버(agent/tools.plan_card)가 도구 결과에서 그대로 만든 JSON이라, 부위별 할 일·비용을 모델이 옮겨 쓰다 빼먹거나 바꾸지 않는다.
// 모델은 요약만 쓰고, 표는 여기서 그린다. 좁은 화면에서도 읽히게 표 대신 부위마다 한 덩어리로 쌓는다.

const STATUS = { reached: "목표 도달", short: "목표 못 감", budget: "예산 안" };
const FIRST = 8; // 처음엔 앞(효율 순) 8개 템만 펼친다 — 실측 계획은 24개 템까지 나왔다

// do: [{text, cost_text}] — 예전 모양(문자열 목록·' + '로 이은 문장)도 받는다
const tasks = (d) => (Array.isArray(d) ? d : String(d || "").split(" + ")).map((x) => (typeof x === "string" ? { text: x } : x));

function Row({ r }) {
  return (
    <li>
      <div className="plan-card-item">
        <span className="plan-card-slot">{r.slot}</span>
        <span className="plan-card-name">{r.name && r.name !== r.slot ? r.name : ""}</span>
        {r.cost_text && <span className="plan-card-cost">{r.cost_text}</span>}
      </div>
      <ul className="plan-card-do">
        {tasks(r.do).map((d, k) => (
          <li key={k}><span>{d.text}</span>{d.cost_text && <span className="plan-card-do-cost">{d.cost_text}</span>}</li>
        ))}
      </ul>
    </li>
  );
}

export default function PlanCard({ card }) {
  if (!card) return null;
  const rows = card.rows || [];
  const notes = card.notes || [];
  return (
    <section className={`plan-card plan-card-${card.status || "budget"}`} aria-label={card.title}>
      <header className="plan-card-head">
        <strong>{card.title}</strong>
        {STATUS[card.status] && <span className="plan-card-status">{STATUS[card.status]}</span>}
      </header>
      {card.kpis?.length > 0 && (
        <dl className="plan-card-kpis">
          {card.kpis.map((k) => (
            <div key={k.label}><dt>{k.label}</dt><dd>{k.value}</dd></div>
          ))}
        </dl>
      )}
      {card.work && <p className="plan-card-work muted small">{card.work}</p>}
      {rows.length > 0 && (
        <ol className="plan-card-rows" aria-label="부위별 할 일">
          {rows.slice(0, FIRST).map((r, i) => <Row key={`${r.slot}-${r.name}-${i}`} r={r} />)}
        </ol>
      )}
      {rows.length > FIRST && (
        <details className="plan-card-more">
          <summary>나머지 {rows.length - FIRST}개 템 더 보기</summary>
          <ol className="plan-card-rows" aria-label="부위별 할 일(나머지)">
            {rows.slice(FIRST).map((r, i) => <Row key={`${r.slot}-${r.name}-${i}`} r={r} />)}
          </ol>
        </details>
      )}
      {notes.length > 0 && (
        <details className="plan-card-notes">
          <summary>가정·참고 {notes.length}개</summary>
          <ul>{notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </details>
      )}
    </section>
  );
}
