import { useEffect, useState } from "react";
import { getUnionRaiders } from "./api.js";
import { useLatest } from "./ui/useLatest.js";
import { formatPct } from "./format.js";
import { WithIcon, useIcons } from "./icons.jsx";
import { ErrorState, HowTo, PanelHead, RowsSkeleton } from "./ui/Guide.jsx";

// 다음에 키울 유니온 공격대원(2026-12-01 사용자: 유니온·링크 추천도 넣어 봐). 계산은 서버 engine/market/union_paths.py.
const FIRST = 8;

function who(r) {
  // 효과가 같은 직업이 여럿이면 어느 캐릭터인지 모른다 — 'STR 직업 하나(히어로·팔라딘 …)'
  const jobs = r.jobs.length > 3 ? `${r.jobs.slice(0, 3).join("·")} 등` : r.jobs.join("·");
  return r.jobs.length > 1 ? `${r.label} 직업 하나 (${jobs})` : `${jobs} (${r.label})`;
}

function linkWho(jobs) {
  return jobs.length > 3 ? `${jobs.slice(0, 3).join("·")} 등 ${jobs.length}개` : jobs.join("·");
}

function what(r) {
  if (r.kind === "new") return `새로 ${r.level}레벨(${r.to_rank})까지 키워 배치`;
  const many = r.count > 1 ? ` · 지금 ${r.from_rank} ${r.count}명` : "";
  return `${r.from_rank} → ${r.to_rank} (${r.level}레벨)${many}`;
}

export default function UnionRaidersPanel({ name, defense, autoLoad = false }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const begin = useLatest();
  const icons = useIcons();
  const [more, setMore] = useState(false);

  const load = async () => {
    const current = begin();
    setBusy(true);
    setError(null);
    try {
      const got = await getUnionRaiders(name, defense);
      if (current()) setData(got);
    } catch (e) {
      if (current()) setError(e);
    } finally {
      if (current()) setBusy(false);
    }
  };
  useEffect(() => { if (autoLoad && name) load(); }, [autoLoad, name, defense]); // eslint-disable-line react-hooks/exhaustive-deps

  const all = data?.rows || [];
  const rows = more ? all : all.slice(0, FIRST);
  const links = data?.links || [];

  return (
    <section className="panel">
      <PanelHead title="다음에 키울 유니온 공격대원·링크 스킬" icon="user"
                 subtitle="공격대원 등급을 올리거나 없는 효과의 직업을 새로 키울 때, 낀 링크 스킬을 다음 레벨로 올릴 때 보스 실딜이 얼마나 오르는지예요.">
        <button type="button" className={autoLoad ? "ghost small" : undefined} onClick={() => load()} disabled={!name || busy}>
          {autoLoad ? (busy ? "계산 중…" : "다시 계산") : "공격대원 계산"}
        </button>
      </PanelHead>
      <HowTo steps={[
        <>등급 레벨: <strong>B 60 · A 100 · S 140 · SS 200 · SSS 250</strong>. 레벨업에 드는 시간은 계산하지 않아요.</>,
        <>새로 배치하려면 공격대 칸이 남아 있어야 해요(칸 수는 유니온 등급마다 달라요).</>,
      ]} />
      {busy && !data && <RowsSkeleton rows={4} />}
      {error && <ErrorState message={error.message} onRetry={() => load()} />}
      {data && data.raiders === 0 && (
        <p className="small">넥슨 API가 이 캐릭터의 유니온 공격대 정보를 주지 않아 공격대원 추천은 할 수 없어요. 링크 스킬만 봐요.</p>
      )}
      {data && data.raiders > 0 && (
        <p className="small">
          배치된 공격대원 효과 {data.raiders}줄 중 실딜 효과 {data.known}줄을 읽었어요.
          {all.length === 0 && " 더 올릴 실딜 효과가 없어요 — 실딜 효과가 다 최고 등급이에요."}
        </p>
      )}
      {/* 표 대신 카드(2026-12-02 화면 평가 9회차: 375px에서 표가 잘려 실딜 칸이 안 보였다) */}
      {rows.length > 0 && (
        <ol aria-label="다음에 키울 유니온 공격대원" className="union-list">
          {rows.map((r) => (
            <li key={`${r.kind}-${r.id}-${r.to_rank}-${r.from_rank}`} className="union-item">
              <div className="union-item-head">
                <strong>{who(r)}</strong>
                <span className="num pos">{formatPct(r.delta_pct)}</span>
              </div>
              <div className="small">{what(r)}</div>
              <div className="small muted">{r.now ? `${r.now} → ${r.after}` : r.after}</div>
              {r.count > 1 && <div className="small">{r.count}명 다 올리면 <strong className="pos">{formatPct(r.delta_all_pct)}</strong></div>}
            </li>
          ))}
        </ol>
      )}
      {all.length > FIRST && (
        <button type="button" className="ghost small" onClick={() => setMore((v) => !v)}>
          {more ? `위 ${FIRST}개만 보기` : `${all.length - FIRST}개 더 보기`}
        </button>
      )}
      {data && (
        <>
          <h4 className="small">링크 스킬 다음 레벨</h4>
          {links.length === 0
            ? <p className="small muted">낀 링크 중 다음 레벨에서 실딜이 오르는 링크가 없어요(다 최고 레벨이거나 조건부 효과만 남았어요).</p>
            : (
              <ol aria-label="링크 스킬 다음 레벨" className="union-list">
                {links.map((r) => (
                  <li key={r.name} className="union-item">
                    <div className="union-item-head">
                      {/* 링크 이름만으로는 무슨 링크인지 알기 어려워 넥슨 아이콘을 붙인다(2026-12-03 화면 평가 27회차) */}
                      <strong><WithIcon icons={[icons[`링크:${r.name}`]]}>{r.name}</WithIcon></strong>
                      <span className="num pos">{formatPct(r.delta_pct)}</span>
                    </div>
                    <div className="small">{r.level} → {r.to_level}레벨{r.max ? ` (최고 ${r.max})` : ""}</div>
                    {/* 어느 직업 캐릭터의 링크인지(2026-12-03 화면 평가 30회차). 여러 직업이 합쳐지는 링크의 레벨 규칙은 확인하지 않아 직업만 적는다 */}
                    {r.jobs?.length > 0 && <div className="small">링크를 주는 직업: {linkWho(r.jobs)}</div>}
                    <div className="small muted">{r.now} → {r.after}</div>
                  </li>
                ))}
              </ol>
            )}
        </>
      )}
      {data?.note && (
        <details className="union-note">
          <summary className="small">계산 기준·넣지 않은 것</summary>
          <p className="muted small">{data.note}</p>
        </details>
      )}
    </section>
  );
}
