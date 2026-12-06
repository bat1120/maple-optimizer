import { useState } from "react";
import { getTargetRoadmap } from "./api.js";
import { clipboardText } from "./scouter.js";
import { HowTo, PanelHead } from "./ui/Guide.jsx";

// 목표 실딜 로드맵(2026-12-04 사용자: 우리 계산값으로): 지금 보스 실딜을 100으로 놓고 목표(+30% 등)까지 억당 효율 순으로.
// 전에는 MapleScouter 효율·보스컷의 배율(예: 34.52%)을 사람이 옮겨 넣었다 — 다른 사이트 계산 결과를 입력으로 쓰지 않는다.
// 보스는 페이지 위쪽에서 고른 보스(defense: 방어율 숫자 또는 보스 id)로 계산한다.
const gainText = (ratio) => `${ratio >= 100 ? "+" : ""}${(ratio - 100).toFixed(2)}%`;

function stepLabel(s) {
  if (s.path === "스타포스") return `${s.name} ${s.from_star}→${s.to_star}성`;
  if (s.path === "큐브") return `${s.name || s.slot} ${s.kind} ${s.grade} ${s.lines_good}줄`;
  if (s.path === "심볼") return `${s.name} ${s.from_level}→${s.to_level}레벨${s.remaining_symbols > 0 ? ` (심볼 ${s.remaining_symbols.toLocaleString("ko-KR")}개 더)` : ""}`;
  if (s.path === "HEXA 코어" && s.from_level != null) return `${s.name} ${s.from_level}→${s.to_level}레벨`;
  return s.name;
}

export default function TargetRoadmapPanel({ name, defense }) {
  const [gain, setGain] = useState("30");
  const [fragMan, setFragMan] = useState("");
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(clipboardText(data.scouter)); setCopied(true); } catch { setCopied(false); }
  };

  const load = async () => {
    setBusy(true); setError(null); setCopied(false);  // 새 로드맵은 아직 복사 안 함
    try {
      setData(await getTargetRoadmap(name, defense, { gain: Number(gain), fragmentMan: fragMan }));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <PanelHead title="목표 실딜 로드맵" icon="trend"
                 subtitle="지금 보스 실딜을 100으로 놓고, 목표만큼 올리려면 무엇을 어떤 순서로 하면 되는지 억당 효율 순으로 쌓아 보여 줘요." />
      <HowTo steps={[
        <>올리고 싶은 보스 실딜(기본 <strong>+30%</strong>)을 넣어요 — 보스는 페이지 위쪽에서 고른 보스예요.</>,
        <>HEXA까지 보려면 조각 1개 값을 넣고 <strong>로드맵 만들기</strong>.</>,
      ]} />
      <div className="inline wrap">
        <label className="inline">목표 실딜(+%) <input aria-label="목표 실딜(+%)" inputMode="decimal" value={gain}
          onChange={(e) => setGain(e.target.value)} style={{ width: "5em" }} /></label>
        <label className="inline">조각 1개 값(만 메소) <input aria-label="로드맵 조각 값(만 메소)" inputMode="decimal" value={fragMan}
          placeholder="넣으면 HEXA 포함" onChange={(e) => setFragMan(e.target.value)} style={{ width: "8em" }} /></label>
        <button type="button" onClick={load} disabled={!name || busy || !(Number(gain) > 0)}>{busy ? "계산 중…" : "로드맵 만들기"}</button>
      </div>
      {!(Number(gain) > 0) && <p className="muted small" role="note">목표 실딜을 0보다 크게 넣으면 단추가 눌려요.</p>}
      <p className="muted small">숫자는 우리 계산값이에요(지금 실딜 = 100) — 다른 계산기의 보스 배율과는 다른 기준이에요.</p>
      {error && <p role="alert" className="error">{error.message}</p>}
      {data && (
        <>
          <p>
            목표 <strong>{gainText(data.target_ratio)}</strong> · 로드맵 끝 <strong>{gainText(data.final_ratio)}</strong>
            {data.reached ? " (목표 도달)" : data.stopped_at_max_steps ? " (단계 수 상한에서 멈췄어요 — 더 쌓으면 갈 수 있어요)" : " (이 계산으로는 목표에 못 미쳐요)"} · 누적 <strong>{data.total_cost_text}</strong>
          </p>
          <table aria-label="목표 실딜 로드맵">
            <thead><tr><th>#</th><th>단계</th><th className="num">실딜</th><th className="num">비용</th><th className="num">누적 실딜</th><th className="num">누적 비용</th></tr></thead>
            <tbody>
              {data.steps.map((s, i) => (
                <tr key={i}>
                  <td>{i + 1}</td><td>{s.path} · {stepLabel(s)}</td><td className="num">+{s.delta_pct.toFixed(2)}%</td>
                  <td className="num">{s.cost_text}</td><td className="num">{gainText(s.ratio_after)}</td><td className="num">{s.total_cost_text}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {data.scouter && (
            <p>
              <button type="button" className="ghost small" onClick={copy}>변화량 복사</button>{" "}
              <span className="muted small">{copied ? "복사했어요" : "장비 변화(큐브·스타포스·HEXA 스탯·심볼)를 글로 — 다른 계산기와 손으로 비교할 때"}</span>
            </p>
          )}
          {data.basis_warning && <p role="note" className="error small">{data.basis_warning}</p>}
          <details className="note"><summary>계산 기준 보기</summary><p className="muted small">{data.note}</p></details>
        </>
      )}
    </section>
  );
}
