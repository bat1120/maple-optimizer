import { useEffect, useState } from "react";
import { HWANSAN_EVENT, HWANSAN_KINDS, hwansanAfter, loadHwansan, parseHwansan, saveHwansan } from "./hwansan.js";

const NOTE = "환산 사이트 점수는 실딜에 비례하지 않아요 — 실딜이 2배가 돼도 점수는 약 1.3배예요(maplescouter 직접입력으로 잰 관계, 직업마다 몇 % 달라요). "
  + "넣은 값은 이 브라우저에 저장되고, AI에게 물어볼 때 질문에 함께 보내요. 사이트의 보스 방어율과 위 보스 방어율이 다르면 조금 달라져요.";

// 실딜 상승(gainPct %) 옆에 '헥사환산 40,477 → 약 65,041'. 아직 안 넣었으면 '내 환산 넣기'.
export default function HwansanEq({ name, gainPct }) {
  const [values, setValues] = useState(() => (name ? loadHwansan(name) : {}));
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState({});
  useEffect(() => {
    setValues(name ? loadHwansan(name) : {});
    const on = (e) => { if (e.detail?.name === name) setValues(loadHwansan(name)); };
    window.addEventListener(HWANSAN_EVENT, on);
    return () => window.removeEventListener(HWANSAN_EVENT, on);
  }, [name]);
  if (!name || !Number.isFinite(gainPct)) return null;
  const have = HWANSAN_KINDS.filter(([k]) => values[k]);

  if (editing) {
    const save = (e) => {
      e.preventDefault();
      const next = {};
      for (const [k] of HWANSAN_KINDS) {
        const v = parseHwansan(draft[k]);
        if (v) next[k] = v;
      }
      saveHwansan(name, next);
      setEditing(false);
    };
    return (
      <form className="hwansan-form muted small" onSubmit={save} aria-label="내 환산 넣기">
        {HWANSAN_KINDS.map(([k, label]) => (
          <label key={k}>{label}{" "}
            <input inputMode="numeric" size={8} placeholder="예: 40,477" value={draft[k] ?? ""}
                   onChange={(e) => setDraft((d) => ({ ...d, [k]: e.target.value }))} />
          </label>
        ))}
        <button type="submit" className="ghost small">저장</button>
      </form>
    );
  }
  const edit = () => { setDraft(Object.fromEntries(have.map(([k]) => [k, values[k].toLocaleString()]))); setEditing(true); };
  return (
    <span className="muted small hwansan-eq" title={NOTE}>
      {have.map(([k, label], i) => (
        <span key={k}>{i ? " · " : ""}{label} {values[k].toLocaleString()} → 약 {hwansanAfter(values[k], gainPct).toLocaleString()}</span>
      ))}
      <button type="button" className="link-button small" onClick={edit}>{have.length ? "바꾸기" : "내 환산 넣기"}</button>
    </span>
  );
}
