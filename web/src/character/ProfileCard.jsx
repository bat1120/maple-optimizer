import { formatBig, settingLabel } from "../format.js";
import Icon from "../ui/icons.jsx";
import BossPicker, { ForceNote } from "./BossPicker.jsx";

// 넥슨이 막혀 서버가 전에 받아 둔 값으로 답할 때(stale_minutes) 얼마나 된 데이터인지
const ago = (m) => (m < 60 ? `${Math.max(m, 1)}분` : m < 1440 ? `${Math.floor(m / 60)}시간` : `${Math.floor(m / 1440)}일`);

// 요약 카드: 아바타 · 이름 · 월드 · 길드 · 직업 · 레벨 + 큰 숫자. 이미지는 넥슨 Open API 주소 그대로(저장하지 않는다).
// defense: 보스 id(보스 목록) 또는 방어율 숫자(직접 입력). force: 서버가 계산한 포스 보정(요구·지금·피해 %)
// power: 보스 세팅을 끼고 있던 날의 인게임 전투력({ status: "found", value, date } · "none" · "pending") — 지금 낀 세팅이 보스 세팅과 다를 때만 쓴다
const dayText = (iso) => { const [, m, d] = String(iso).split("-").map(Number); return `${m}월 ${d}일`; };

export default function ProfileCard({ name, summary, best = null, pending = false, defense, onDefense, onRefresh, busy, bosses = [], force = null, power = null }) {
  const p = summary.profile || {};
  const same = (a, b) => a.equipment === b.equipment && a.hyper === b.hyper && a.ability === b.ability;
  return (
    <section className="card profile">
      <div className="avatar">
        {p.image ? <img src={p.image} alt={`${p.name || name} 캐릭터`} />
          : <span data-testid="avatar-fallback" aria-hidden="true">{(summary.character_class || "?").slice(0, 1)}</span>}
      </div>
      <div className="profile-main">
        <div className="profile-chips">
          {p.world && <span className="badge">{p.world}</span>}
          <span className="badge badge-quiet">{summary.character_class}</span>
        </div>
        {/* 캐릭터 화면의 제목은 닉네임 하나(2026-12-03 프론트 리뷰: 이 화면에만 h1이 없어 화면 읽기 제목 목록이 h2부터 시작했다) */}
        <h1 className="profile-name">{p.name || name}</h1>
        <p className="profile-meta">
          <span className="meta-strong">Lv.{summary.level}</span>
          {p.guild && <><span className="dot" aria-hidden="true" /><span>길드 {p.guild}</span></>}
        </p>
        {/* 숫자 칸: 레퍼런스(환산주스탯·츄츄지지)처럼 세로선으로 나눈 칸, 핵심 숫자는 주황 */}
        <dl className="kpi-strip">
          {/* 기본은 보스 세팅(2026-10-17 사용자). 세팅 순위가 오기 전에는 '계산 중'(2026-11-26: 지금 착용 = 사냥용 세팅을 먼저 보여 주지 않는다).
              세팅 순위를 못 받았을 때만 지금 착용 값 */}
          {/* 큰 숫자는 넥슨이 준 전투력 그대로(2026-11-07 사용자). 세팅별 전투력은 API에 없고 계산하지 않는다 */}
          {/* 큰 숫자도 보스 세팅 기준(2026-11-26 사용자). 인게임 전투력은 게임에서 마지막으로 낀 세팅의 기록이라, 사냥용을 끼고 나오면
              보스 세팅보다 훨씬 낮다(실사용: 하루 사이 1억 9,301만 → 1억 409만). 보스 세팅의 전투력은 넥슨이 주지 않으므로,
              지금 낀 세팅이 보스 세팅과 다를 때는 보스 세팅의 스탯공격력(계산값)을 보여 준다. 같을 때는 인게임 전투력 그대로(2026-11-07) */}
          {/* 2026-11-30 사용자: 큰 숫자는 '보스 세팅 전투력'이어야 한다(스탯공격력 1억 3,342만이 나와 있었다). 세팅별 전투력은 넥슨이 주지 않고
              공식으로 계산하면 실제 기록과 7~15% 어긋나서, 넥슨 기록에서 보스 세팅(장비·하이퍼·어빌 프리셋)을 끼고 있던 가장 최근 날의 전투력을 찾아 보여 준다.
              장비·하이퍼·어빌이 지금과 같으면 지금 기록 그대로. 최근 30일에 그런 날이 없을 때만 스탯공격력(계산값)으로 남긴다 */}
          {/* 2026-12-07 사용자: '검색하면 그 캐릭 정보를 다 불러오잖아 — 전투력도 오늘 거에서'. 그 세팅을 끼고 있던 예전 날의 기록은 그 뒤 오른 스펙이
              빠진다(12월 1일 6470만 vs 오늘 7185만) — 오늘 낀 세팅의 전투력 × 두 세팅의 전투력 공식 값 비율(오늘 장비·스탯)을 크게, 예전 기록은 작게 */}
          {best && best.stat_attack != null && !same(best.setting, summary.active_setting) ? (
            best.power_estimate ? (
              <div className="kpi kpi-primary"><dt>전투력(보스 세팅)</dt><dd>{formatBig(best.power_estimate)}
                <span className="kpi-sub">오늘 추정 — 지금 낀 세팅 기록 {formatBig(summary.combat_power_reference)} × 전투력 공식 비율(보스 세팅 ÷ 지금 세팅)
                  {power?.status === "found" ? ` · ${dayText(power.date)} 실제 기록 ${formatBig(power.value)}` : ""}</span></dd></div>
            ) : power?.status === "found" ? (
              <div className="kpi kpi-primary"><dt>전투력(보스 세팅)</dt><dd>{formatBig(power.value)}
                <span className="kpi-sub">{dayText(power.date)} 보스 세팅일 때의 게임 기록이에요</span></dd></div>
            ) : power?.status === "none" ? (
              <div className="kpi kpi-primary"><dt>스탯공격력(보스 세팅)</dt><dd>{formatBig(best.stat_attack)}
                <span className="kpi-sub">최근 30일에 보스 세팅 전투력 기록이 없어 계산값이에요</span></dd></div>
            ) : (
              <div className="kpi kpi-primary"><dt>전투력(보스 세팅)</dt><dd>찾는 중…
                <span className="kpi-sub">게임 기록에서 찾고 있어요</span></dd></div>
            )
          ) : (
            <div className="kpi kpi-primary"><dt>전투력(인게임 기록)</dt><dd>{pending && !best ? "계산 중…" : formatBig(summary.combat_power_reference)}
              {/* 장비·하이퍼·어빌은 같고 유니온·링크만 다를 때(2026-12-01 화면 평가 7회차) — 기록이 보스 세팅 값과 조금 다를 수 있다고 적는다 */}
              {best && (best.setting.union !== summary.active_setting.union || best.setting.link !== summary.active_setting.link) && (
                <span className="kpi-sub">지금 낀 유니온·링크 프리셋이 보스 세팅과 달라 보스 세팅 전투력과 조금 다를 수 있어요</span>)}</dd></div>
          )}
          <div className="kpi"><dt>{best || pending ? "보스 세팅" : "지금 착용 중인 세팅"}</dt>
            <dd className="kpi-text">{pending && !best ? "계산 중…" : settingLabel(best ? best.setting : summary.active_setting)}</dd></div>
        </dl>
      </div>
      <div className="profile-side">
        <BossPicker value={defense} bosses={bosses} onChange={onDefense} />
        <ForceNote force={force} />
        <button type="button" className="ghost" onClick={onRefresh} disabled={busy}>
          <Icon name="refresh" size={16} className={busy ? "spin" : ""} />정보 갱신
        </button>
        <span className="muted small updated"><Icon name="clock" size={13} />{summary.date ? `${summary.date} 기준` : summary.stale_minutes != null ? `넥슨 조회가 잠시 막혀 ${ago(summary.stale_minutes)} 전 데이터를 보여 드려요` : "약 15분 전 데이터"}</span>
      </div>
    </section>
  );
}
