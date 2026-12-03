import { useState } from "react";
import { bossBody, postCraft, postCube, postOptimize, postStarforce } from "./api.js";
import { formatMeso, formatPct, parsePrice, settingLabel } from "./format.js";
import { PanelHead } from "./ui/Guide.jsx";

// 강화·직작·최적화 패널. 계산은 전부 서버(engine)가 하고, 여기서는 입력 검증과 표시만 한다.

function Alert({ error }) {
  return error ? <p role="alert" className="error">{error.message}</p> : null;
}

function Num({ label, value, onChange, placeholder }) {
  return (
    <label className="field">{label}
      <input value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </label>
  );
}

function Dist({ d, unit = "meso" }) {
  const f = unit === "meso" ? formatMeso : (x) => `${Math.round(x)}회`;
  return (
    // 통계 말(p75·p90) 대신 유저 말로(2026-12-02 화면 평가 15회차)
    <p className="dist">절반은 {f(d.median)} 안에 · 4명 중 3명은 {f(d.p75)} 안에 · 10명 중 9명은 {f(d.p90)} 안에</p>
  );
}

const CONDITIONS = [
  ["discount30", "30% 할인"],
  ["destroy_down30", "21성 이하 파괴 30% 감소"],   // 컨설팅·경로 비교와 같은 말로(2026-11-27)
  ["guarantee_5_10_15", "5·10·15성 100%"],
  ["protect", "파괴 방지(15~17성)"],
];

function useAsync() {
  const [error, setError] = useState(null);
  const [result, setResult] = useState(null);
  const run = async (fn) => {
    setError(null);
    try {
      setResult(await fn());
    } catch (e) {
      setResult(null);
      setError(e);
    }
  };
  return { error, setError, result, run };
}

// 내 장비로 채울 때의 목표 성: 22성 아래면 22성, 이미 22성 이상이면 한 성 위(최대 30성)
export const starTarget = (star) => (star < 22 ? 22 : Math.min(star + 1, 30));

export function StarforcePanel({ items = null }) {
  const [f, setF] = useState({ level: "200", start: "0", target: "22", destroy: "30억", basic: false });
  // 캐릭터 화면 계산기 탭: 낀 장비 중 스타포스가 붙은 것(레벨을 아는 것)만 — 칸을 직접 옮겨 적지 않게
  const mine = (items || []).filter((x) => x.level > 0 && x.starforce > 0);
  const [picked, setPicked] = useState("");
  const pick = (slot) => {
    setPicked(slot);
    const it = mine.find((x) => x.slot === slot);
    if (it) setF((x) => ({ ...x, level: String(it.level), start: String(it.starforce), target: String(starTarget(it.starforce)) }));
  };
  const [cond, setCond] = useState({});
  const { error, setError, result, run } = useAsync();
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const submit = (e) => {
    e.preventDefault();
    const start = Number(f.start), target = Number(f.target), level = Number(f.level);
    const destroy = parsePrice(f.destroy) ?? 0;
    if (!(target > start)) return setError({ message: "목표 성은 시작 성보다 커야 합니다." });
    run(() => postStarforce({ level, start, target, destroy_cost: destroy,
                              conditions: { ...cond, restore: f.basic ? "basic" : "full" } }));
  };
  return (
    <form onSubmit={submit} className="panel">
      <PanelHead title="스타포스 비용" icon="star" subtitle="목표 성까지 드는 평균 메소와 분포를 정확히 계산해요." />
      {mine.length > 0 && (
        <label className="field">내 장비로 채우기
          <select value={picked} onChange={(e) => pick(e.target.value)}>
            <option value="">직접 입력</option>
            {mine.map((x) => <option key={x.slot} value={x.slot}>{x.slot} · {x.name} ({x.level}제 {x.starforce}성)</option>)}
          </select>
        </label>
      )}
      <div className="field-grid">
        <Num label="장비 레벨" value={f.level} onChange={set("level")} />
        <Num label="시작 성" value={f.start} onChange={set("start")} />
        <Num label="목표 성" value={f.target} onChange={set("target")} />
        <Num label="파괴 시 비용" value={f.destroy} onChange={set("destroy")} placeholder="스페어 시세 + 복구 메소" />
      </div>
      <p className="field-hint muted small">메소는 200억, 30억 5000만처럼 적어도 돼요.</p>
      <div className="check-grid" role="group" aria-label="이벤트·옵션">
      {CONDITIONS.map(([k, label]) => (
        <label key={k} className="check">
          <input type="checkbox" aria-label={label} checked={!!cond[k]} onChange={(e) => setCond((c) => ({ ...c, [k]: e.target.checked }))} />{label}
        </label>
      ))}
      <label className="check">
        <input type="checkbox" aria-label="기본 복구(12성)" checked={f.basic} onChange={(e) => set("basic")(e.target.checked)} />기본 복구(12성)
      </label>
      </div>
      <button type="submit" className="block">스타포스 계산</button>
      <Alert error={error} />
      {result && (
        <div className="result">
          <p className="result-kpi"><strong>평균 {formatMeso(result.exact_mean)}</strong></p>
          <Dist d={result.distribution} />
          <p className="muted">{result.note}</p>
        </div>
      )}
    </form>
  );
}

const OPTIONS = [["BOSS", "보공"], ["IED", "방무"], ["MATK", "마력%"], ["ATK", "공격력%"], ["INT", "INT%"], ["STR", "STR%"],
                 ["DEX", "DEX%"], ["LUK", "LUK%"], ["DMG", "데미지%"], ["CD", "크리티컬 데미지%"], ["CR", "크리티컬 확률%"]];
// 부위(2026-12-03 화면 평가 31회차: 무기 200제만 계산돼 장갑·모자 잠재는 못 봤다). 공식 확률표가 있는 레전드리 부위 — engine/data/cube_tables.json
export const CUBE_PARTS = ["무기", "보조무기", "엠블렘", "모자", "상의", "하의", "신발", "장갑", "망토", "벨트", "어깨장식",
                           "얼굴장식", "눈장식", "귀고리", "반지", "펜던트"];

export function CubePanel({ onResult }) {
  const [f, setF] = useState({ pot: "잠재", part: "무기", level: "200", key: "BOSS", kind: "lines", value: "2" });
  const { error, setError, result, run } = useAsync();
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const submit = async (e) => {
    e.preventDefault();
    const value = Number(f.value);
    if (!(value > 0)) return setError({ message: "목표 값을 입력해 주세요." });
    const level = Number(f.level);
    if (!(level >= 1 && level <= 300)) return setError({ message: "장비 레벨을 1~300으로 넣어 주세요." });
    // 공식 확률표 구간: 200 = 장비 레벨 200 이하, 250 = 201 이상. 재설정 비용도 이 레벨로 정해진다
    // 에디셔널(2026-12-03 화면 평가 32회차): 같은 공식 확률 페이지의 에디셔널 표, 재설정 비용은 에디셔널 비용표
    const prefix = f.pot === "에디" ? "에디/" : "";
    const body = { table: `${prefix}레전드리/${f.part}/${level <= 200 ? 200 : 250}`, level, grade: "레전드리",
                   ...(f.kind === "lines" ? { lines_at_least: { [f.key]: value } }
                                          : { sum_at_least: [{ key: f.key, percent: true, value }] }) };
    await run(async () => {
      const r = await postCube(body);
      onResult?.({ probability: r.probability, cost: r.cost_per_reset });
      return r;
    });
  };
  return (
    <form onSubmit={submit} className="panel">
      <PanelHead title="잠재 재설정" icon="spark" subtitle="레전드리 잠재 공식 확률표로 목표 옵션이 나올 확률과 평균 횟수를 계산해요. 부위·장비 레벨에 맞는 표를 써요." />
      <div className="field-grid">
      <label className="field">종류
        <select value={f.pot} onChange={(e) => set("pot")(e.target.value)}>
          <option value="잠재">잠재능력</option>
          <option value="에디">에디셔널 잠재능력</option>
        </select>
      </label>
      <label className="field">부위
        <select value={f.part} onChange={(e) => set("part")(e.target.value)}>
          {CUBE_PARTS.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <Num label="장비 레벨" value={f.level} onChange={set("level")} />
      <label className="field">옵션
        <select value={f.key} onChange={(e) => set("key")(e.target.value)}>
          {OPTIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </label>
      <label className="field">조건
        <select value={f.kind} onChange={(e) => set("kind")(e.target.value)}>
          <option value="lines">줄 수 이상</option>
          <option value="sum">% 합 이상</option>
        </select>
      </label>
      <Num label="값" value={f.value} onChange={set("value")} />
      </div>
      <p className="field-hint muted small">줄 수 이상: 옵션이 % 줄로 몇 줄 이상(공격력 +32 같은 고정 수치 줄은 세지 않아요) · % 합 이상: 같은 옵션 % 합계가 얼마 이상</p>
      <p className="field-hint muted small">확률은 공식 확률 페이지 · 1회 비용은 메소 재설정 기준({f.pot === "에디" ? "화이트 에디셔널 큐브와 같은 기능, 나무위키 2026-10-04 조회" : "블랙 큐브와 같은 기능, 나무위키 2026-09-29 편집본"}) — 바뀌었을 수 있어요.</p>
      <button type="submit" className="block">큐브 계산</button>
      <Alert error={error} />
      {result && (
        <div className="result">
          <p className="result-kpi"><strong>1회 성공 확률 {(result.probability * 100).toFixed(3)}%</strong> · 재설정 1번에 {formatMeso(result.cost_per_reset)}</p>
          {result.cubes ? (
            <>
              <p>평균 {result.cubes.mean.toFixed(1)}회 ({formatMeso(result.meso.mean)})</p>
              <Dist d={result.cubes} unit="count" />
            </>
          ) : <p>이 조건은 나올 수 없습니다.</p>}
        </div>
      )}
    </form>
  );
}

// 잠재 재설정 결과를 칸에 옮길 때 읽을 수 있게(2026-12-03 화면 평가 31회차: '0.25799957132470…'이 그대로 들어갔다).
// 칸을 고치지 않으면 계산에는 원래 값을 그대로 쓴다 — 보여 주기만 줄인다
const shownCubeP = (c) => (c ? String(Number((c.probability * 100).toPrecision(4))) : "");
const shownCubeCost = (c) => (c ? formatMeso(c.cost) : "");

export function CraftPanel({ initialCube }) {
  const [f, setF] = useState({ price: "", base: "", level: "200", start: "0", target: "22", destroy: "30억",
                               cubeP: shownCubeP(initialCube), cubeCost: shownCubeCost(initialCube) });
  const { error, setError, result, run } = useAsync();
  const set = (k) => (v) => setF((x) => ({ ...x, [k]: v }));
  const submit = (e) => {
    e.preventDefault();
    const price = parsePrice(f.price), base = parsePrice(f.base) ?? 0;
    if (!price) return setError({ message: "매물 가격을 입력해 주세요 (예: 200억)." });
    run(() => postCraft({ price, base_price: base, level: Number(f.level), start_star: Number(f.start),
                          target_star: Number(f.target), destroy_cost: parsePrice(f.destroy) ?? 0,
                          cube_p: initialCube && f.cubeP === shownCubeP(initialCube) ? initialCube.probability
                            : f.cubeP ? Number(f.cubeP) / 100 : 0,
                          cube_cost: initialCube && f.cubeCost === shownCubeCost(initialCube) ? initialCube.cost
                            : parsePrice(f.cubeCost) ?? 0 }));
  };
  return (
    <form onSubmit={submit} className="panel">
      <PanelHead title="매물 vs 직작" icon="layers" subtitle="경매장 매물 가격이 직접 만들 때(스타포스+큐브) 비용 분포의 어디쯤인지 알려 드려요." />
      <div className="field-grid">
        <Num label="매물 가격" value={f.price} onChange={set("price")} placeholder="예: 200억" />
        <Num label="베이스 템 가격" value={f.base} onChange={set("base")} placeholder="노작 시세" />
        <Num label="장비 레벨" value={f.level} onChange={set("level")} />
        <Num label="시작 성" value={f.start} onChange={set("start")} />
        <Num label="목표 성" value={f.target} onChange={set("target")} />
        <Num label="파괴 시 비용" value={f.destroy} onChange={set("destroy")} />
        <Num label="목표 잠재 1회 확률(%)" value={f.cubeP} onChange={set("cubeP")} placeholder="예: 2.5" />
        <Num label="재설정 1회 가격" value={f.cubeCost} onChange={set("cubeCost")} placeholder="예: 4500만" />
      </div>
      {initialCube ? <p className="field-hint muted small">잠재 재설정 결과에서 확률·1회 가격을 가져왔어요.</p>
        : <p className="field-hint muted small">잠재 칸 두 개는 위 '잠재 재설정'에서 계산하면 자동으로 채워져요. 비워 두면 큐브 없이 스타포스만 견줘요.</p>}
      <button type="submit" className="block">직작 비교</button>
      <Alert error={error} />
      {result && (
        <div className="result">
          <p className="result-kpi"><strong>매물은 직작 평균의 {(result.ratio_to_mean * 100).toFixed(1)}%</strong> (직작 평균 {formatMeso(result.craft_mean)})</p>
          <p>직작하면 {(result.prob_craft_costs_more * 100).toFixed(1)}% 확률로 이 가격보다 더 듭니다.</p>
          <Dist d={result.distribution} />
          {/* 베이스 템 가격을 비우면 0으로 계산한다 — 그만큼 직작이 싸 보인다(2026-12-03 현실 검증: 그 말이 화면에 없었다) */}
          {!parsePrice(f.base) && <p className="muted small" role="note">베이스 템 가격을 비워 0으로 계산했어요 — 직작 평균에 노작 시세만큼 더해서 보세요.</p>}
          <p className="muted">{result.note}</p>
        </div>
      )}
    </form>
  );
}

export function OptimizePanel({ name, listings, defense, feeRate = 0.05 }) {
  const [budget, setBudget] = useState("");
  const { error, setError, result, run } = useAsync();
  const submit = (e) => {
    e.preventDefault();
    if (!listings.length) return setError({ message: "먼저 매물을 추가해 주세요." });
    const b = parsePrice(budget);
    if (b == null) return setError({ message: "예산을 입력해 주세요 (예: 50억)." });
    run(() => postOptimize(name, { budget: b, ...bossBody(defense), fee_rate: feeRate, candidates: listings }));
  };
  return (
    <form onSubmit={submit} className="panel">
      <PanelHead title="예산 최적화 (매물 목록 기준)" subtitle="예산 안에서 부위당 1개씩 골라 실딜이 가장 오르는 조합을 찾아요." />
      <Num label="예산" value={budget} onChange={setBudget} placeholder="50억" />
      <button type="submit">최적화</button>
      <Alert error={error} />
      {result && (
        <div className="result">
          <p className="result-kpi"><strong>실딜 {formatPct(result.gain_pct)}</strong> · {formatMeso(result.spent)} 사용 ({settingLabel(result.setting)} 기준)</p>
          {result.actions.length ? (
            <ol className="plain">
              {result.actions.map((a, i) => <li key={i}>{i + 1}. {a.slot} · {a.name} · {formatMeso(a.cost)}</li>)}
            </ol>
          ) : <p>예산 안에서 실딜을 올리는 조합이 없습니다.</p>}
        </div>
      )}
    </form>
  );
}
