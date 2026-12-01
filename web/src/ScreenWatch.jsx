import { useEffect, useRef, useState } from "react";
import { bossBody, getVisionDataset, postListings, postVision, postVisionCorrect, postVisionEvaluate, postVisionScore, postVisionScoreReset } from "./api.js";
import { clipboardText } from "./scouter.js";
import { SCOUTER_DIFF_NOTE, formatMeso, formatPct, formatStat, parsePrice } from "./format.js";
import { createWatcher, tipHash, tipSame } from "./watch.js";

// 공유한 게임 창(또는 웹 경매장 탭)을 1.5초마다 작게 캡처해 변화를 보고, 화면이 바뀌어 안정되면 서버(GPT 비전)로 보내 평가한다.
// 넥슨 서버에는 아무 요청도 하지 않는다 — 사용자 화면에 보이는 픽셀만 읽는다.

// 공유 화면을 줄이지 않는 최대 가로. 줄이면 툴팁 숫자를 잘못 읽고(2026-10-04 측정: 255→2550),
// 2560×1080 화면을 1920으로(0.75배) 줄이면 경매장 목록 가격·전투력 줄을 하나도 못 읽는다(2026-11-13 실측) — 2560까지는 원본 그대로.
const MAX_FRAME_WIDTH = 2560;

export function frameSize(w, h) {
  const width = w || 1920;
  const height = h || 900;
  const scale = Math.min(1, MAX_FRAME_WIDTH / width);
  return { width: Math.round(width * scale), height: Math.round(height * scale) };
}

// 보낸 화면(data URL)에서 툴팁 상자([x0, y0, x1, y1], 화면 픽셀)만 잘라 카드에 붙일 그림으로(2026-12-02 사용자: 이름만 말고 캡처도).
// 그림은 이 브라우저 화면에만 있다 — 서버에 따로 저장하지 않는다. 자를 수 없으면 null
export async function cropTip(dataUrl, box) {
  try {
    const img = new Image();
    img.src = dataUrl;
    await img.decode();
    const [x0, y0, x1, y1] = box;
    const w = Math.max(1, x1 - x0), h = Math.max(1, y1 - y0);
    const c = document.createElement("canvas");
    c.width = w;
    c.height = h;
    const ctx = c.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(img, x0, y0, w, h, 0, 0, w, h);
    return c.toDataURL("image/jpeg", 0.85);
  } catch {
    return null;
  }
}

// 판독(read.tooltip 번호)마다 그 툴팁 그림을 붙인다. 번호·상자가 없거나 자를 수 없으면 그대로
export async function withTipImages(items, image, boxes, crop) {
  if (!crop || !boxes?.length) return items;
  return Promise.all(items.map(async (it) => {
    const i = it.read?.tooltip;
    if (!Number.isInteger(i) || !boxes[i]) return it;
    const tipImage = await crop(image, boxes[i]);
    return tipImage ? { ...it, tipImage } : it;
  }));
}

export const browserCapture =
  typeof navigator !== "undefined" && navigator.mediaDevices?.getDisplayMedia
    ? {
        async start() {
          const stream = await navigator.mediaDevices.getDisplayMedia({ video: { displaySurface: "window" }, audio: false });
          const video = document.createElement("video");
          video.srcObject = stream;
          video.muted = true;
          await video.play();
          const small = document.createElement("canvas");
          small.width = 256; // 툴팁 칸 비교용(32×32 칸에 가로 8px·세로 4.5px)
          small.height = 144;
          const big = document.createElement("canvas");
          return {
            hash() {
              const c = small.getContext("2d");
              c.drawImage(video, 0, 0, 256, 144);
              return tipHash(c.getImageData(0, 0, 256, 144)); // 남회색(툴팁) 칸만 비교 — 소환수·이펙트 움직임은 무시
            },
            image() {
              const size = frameSize(video.videoWidth, video.videoHeight);
              big.width = size.width;
              big.height = size.height;
              big.getContext("2d").drawImage(video, 0, 0, big.width, big.height);
              return big.toDataURL("image/jpeg", 0.85);
            },
            crop: cropTip,
            stop() { stream.getTracks().forEach((t) => t.stop()); },
          };
        },
      }
    : null;

const TOTAL_LABEL = { HP: "HP", ATK: "공격력", MATK: "마력", "ALL%": "올스탯", BOSS: "보공", IED: "방무", DMG: "데미지" };
const PCT = new Set(["ALL%", "BOSS", "IED", "DMG"]);

export function formatTotals(total) {
  const parts = Object.entries(total || {}).map(([k, v]) => `${TOTAL_LABEL[k] ?? k} ${v}${PCT.has(k) ? "%" : ""}`);
  return parts.length ? `총옵션 ${parts.join(" · ")}` : "총옵션 못 읽음";
}

const lines = (t) => t.split("\n").map((s) => s.trim()).filter(Boolean);

// 잘못 읽은 값 고치기: 정답으로 저장(내 PC 학습 데이터)하고 고친 값으로 다시 평가한다
function EditForm({ item, name, defense, onSaved, onCancel }) {
  const r = item.read || {};
  const [f, setF] = useState({
    name: r.name || "", starforce: String(r.starforce ?? ""), price: r.price ? String(r.price) : "",
    potentials: (r.potential_lines || r.potentials || []).join("\n"), additional: (r.additional || []).join("\n"),
  });
  const [error, setError] = useState(null);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value });
  const save = async () => {
    const price = /^\d+$/.test(f.price) ? Number(f.price) : parsePrice(f.price);
    const fields = { name: f.name.trim(), starforce: f.starforce === "" ? null : Number(f.starforce),
                     potentials: lines(f.potentials), additional: lines(f.additional), price: price ?? null };
    try {
      const res = await postVisionCorrect({ frame_id: item.frame_id, signature: item.signature, name, ...bossBody(defense), fields });
      onSaved(res.item);
    } catch (e) {
      setError(e.message);
    }
  };
  return (
    <span className="inline">
      <label>이름<input value={f.name} onChange={set("name")} /></label>
      <label>스타포스<input inputMode="numeric" value={f.starforce} onChange={set("starforce")} /></label>
      <label>윗잠 (한 줄에 하나)<textarea rows={3} value={f.potentials} onChange={set("potentials")} /></label>
      <label>에디 (한 줄에 하나)<textarea rows={3} value={f.additional} onChange={set("additional")} /></label>
      <label>가격<input value={f.price} onChange={set("price")} /></label>
      <button type="button" onClick={save}>저장</button> <button type="button" onClick={onCancel}>취소</button>
      {error && <span className="error"> {error}</span>}
    </span>
  );
}

// 화면에서 읽은 내용을 그대로 보여 준다(잘못 읽었는지 사용자가 확인할 수 있게). 가격을 못 읽었으면 직접 넣는다.
// 템 교체 변화량을 사람이 읽는 글로 복사 — 다른 계산기와 손으로 비교할 때 쓴다.
// MapleScouter에 자동으로 넣던 북마크·확장은 뺐다(2026-10-13, 운영자 연동 불가 — CLAUDE.md 금지 조항)
function CopyScouter({ item, label = "변화량 복사" }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(clipboardText(item.scouter, { price: item.read?.price, delta_pct: item.delta_pct }));
      setDone(true);
    } catch {
      setDone(false);
    }
  };
  return (
    <span className="inline">
      <button type="button" className="ghost small" onClick={copy}>{label}</button>
      {done && <span className="muted small">복사했어요</span>}
    </span>
  );
}

function Row({ item, name, defense, onUpdate, onReplace, target = null }) {
  const r = item.read || {};
  // 컨설팅 '할 일'의 [찾기]로 넘어온 찾는 템과 같은 템이면: 성이 계획 이상인지, 이 값이면 계획 합계가 얼마인지(2026-11-26)
  const wanted = target?.item && r.name === target.item ? target : null;
  const [price, setPrice] = useState("");
  const [error, setError] = useState(null);
  const [editing, setEditing] = useState(false);
  const calc = async () => {
    const p = parsePrice(price);
    if (!p) return setError("가격을 예: 45억 3000만 처럼 입력해 주세요.");
    try {
      const res = await postListings(name, { setting: item.setting, ...bossBody(defense), listings: [{
        slot: item.slot, part: r.part || r.category || item.slot, name: r.name || "?", total: r.total || {},
        potentials: r.potentials || [], starforce: r.starforce || 0, price: p }] });
      const top = res.ranking[0];
      onUpdate({ ...item, read: { ...r, price: p }, per_100m: top.per_100m, main_stat_gain_per_100m: top.main_stat_gain_per_100m });
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  };
  // 카드 = 업그레이드 순위 카드와 같은 문법(2026-10-17 사용자): 오른쪽 위 실딜%, 아래 억당·가격, 옵션은 칩
  return (
    <li className={`rank-card watch-card${item.evaluated ? "" : " pending"}`}>
      <div className="rank-top">
        <span className="rank-slot">
          <strong>{r.name}</strong>
          <span className="muted">
            {item.slot ? `${item.slot} 자리` : r.part || r.category || ""}
            {r.starforce ? <span title={item.starforce_note}> · {r.starforce}성{r.starforce_source === "별 세기" ? "" : "(확인 필요)"}</span> : ""}
          </span>
        </span>
        {item.evaluated && (
          <span className="rank-eff" title="보스 세팅의 그 자리 템 대신 끼면 오르는 보스 실딜">
            <span className="rank-eff-k">보스 세팅 대비</span>
            <strong className={`num${item.delta_pct < 0 ? " neg" : ""}`}>{formatPct(item.delta_pct)}</strong></span>
        )}
      </div>
      {wanted && (
        <p className={`watch-note small ${wanted.star && Number(r.starforce) < wanted.star ? "error" : "pos"}`} aria-label="찾는 템">
          <strong>찾는 템이에요</strong>
          {wanted.star ? (Number(r.starforce) >= wanted.star ? ` · ${r.starforce}성 — 계획(${wanted.star}성 이상)에 맞아요` : ` · ${r.starforce || "?"}성 — 계획은 ${wanted.star}성 이상이에요`) : ""}
          {wanted.plan && r.price ? ` · 이 값이면 계획 합계 ${formatMeso(wanted.plan.cost + r.price)}${wanted.plan.missing ? `(시세 모르는 살 템 ${wanted.plan.missing}개 빼고)` : ""}, 보스 실딜 ${formatPct(wanted.plan.gain).replace(/(\.\d)\d+%$/, "$1%")}` : ""}
          {r.potentials?.length ? " · 붙은 잠재는 계획에 없던 덤이에요(계획은 잠재 없는 매물 기준)" : ""}
        </p>
      )}
      {item.tipImage && (
        // 화면에서 잘라 온 툴팁 그대로(2026-12-02 사용자) — 읽은 값이 맞는지 그림과 바로 견준다. 누르면 크게
        <details className="watch-tip">
          <summary className="small">화면에서 가져온 툴팁 보기</summary>
          <img src={item.tipImage} alt={`${r.name || "매물"} 툴팁 캡처`} />
        </details>
      )}
      <ul className="rank-cond" aria-label="읽은 옵션">
        <li>{formatTotals(r.total)}</li>
        {(r.potentials || []).map((t, k) => <li key={k}>{t}</li>)}
      </ul>
      {item.unverified_lines?.length ? (
        // 공식 큐브 옵션표에 없는 줄: 화면 글자와 다르게 읽었을 수 있다 — 툴팁과 대조해 달라고 알린다
        <p className="error small watch-note">확인 필요: {item.unverified_lines.join(" / ")}</p>
      ) : null}
      {item.evaluated ? (
        <div className="rank-cost">
          <span className="eff-value">{item.per_100m != null ? <>1억 메소당 <strong className="num">{formatPct(item.per_100m)}</strong></> : "억당 —"}</span>
          <span className="muted">{r.price ? <>가격 <strong className="num">{formatMeso(r.price)}</strong></> : "가격 못 읽음"}</span>
        </div>
      ) : (
        <p className="muted small watch-note">{r.price ? `가격 ${formatMeso(r.price)} · ` : "가격 못 읽음 · "}{item.reason || "목록만 보여요 — 툴팁을 띄우면 평가해요"}</p>
      )}
      {/* 세트 효과 변화(2026-11-26 실사용): 옵션은 좋아 보이는데 실딜이 낮게 나오는 까닭을 숫자 옆에 적는다 */}
      {item.evaluated && item.set_change?.some((c) => c.lost.length || c.gained.length) ? (
        <ul className="small watch-note watch-sets" aria-label="세트 효과 변화">
          {item.set_change.filter((c) => c.lost.length || c.gained.length).map((c) => (
            <li key={c.set}>
              <strong>{c.set} {c.before}→{c.after}개</strong>
              {c.lost.length ? <span className="neg"> · 사라지는 효과: {c.lost.join(" / ")}</span> : null}
              {c.gained.length ? <span className="pos"> · 새로 켜지는 효과: {c.gained.join(" / ")}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {item.evaluated && (item.main_stat_gain != null || item.excluded?.length) ? (
        <p className="muted small watch-note">
          {item.main_stat_gain != null ? <span title={SCOUTER_DIFF_NOTE}>환산 {formatStat(item.main_stat_gain)}</span> : null}
          {item.excluded?.length ? <span>{item.main_stat_gain != null ? " · " : ""}계산 제외: {item.excluded.join(", ")}</span> : null}
        </p>
      ) : null}
      {r.price && r.price_source === "목록" ? (
        // 툴팁이 가격 칸을 가린다 — 툴팁 전 목록 화면에서 같은 전투력 증가량 줄의 가격을 읽어 붙였다(2026-11-13)
        <p className="muted small watch-note">가격은 경매장 목록 줄에서 읽었어요(전투력 증가량이 같은 줄) — 다르면 알려 주세요</p>
      ) : null}
      {r.name_read && r.name_read !== r.name ? (
        // 서버가 잘못 읽은 이름을 아는 템 이름으로 맞췄다(2026-11-13 '캐먼더 포스 이어링') — 툴팁과 다르면 알 수 있게
        <p className="muted small watch-note">이름을 '{r.name_read}'로 읽어 '{r.name}'로 맞췄어요 — 툴팁과 다르면 알려 주세요</p>
      ) : null}
      {item.special_ring_note ? <p className="error small watch-note">{item.special_ring_note}</p> : null}
      {item.secondary_note ? <p className="error small watch-note">{item.secondary_note}</p> : null}
      <div className="rank-foot">
        {item.evaluated && !r.price && name && (
          <span className="inline">
            <input aria-label={`${r.name} 가격`} value={price} placeholder="45억" onChange={(e) => setPrice(e.target.value)} />
            <button type="button" className="ghost small" onClick={calc}>억당 계산</button>
          </span>
        )}
        {item.evaluated && item.scouter && <CopyScouter item={item} />}
        {r.corrected && <span className="muted small">고친 값</span>}
        {item.frame_id && name && !editing && <button type="button" className="ghost small" onClick={() => setEditing(true)}>고치기</button>}
      </div>
      {editing && <EditForm item={item} name={name} defense={defense} onCancel={() => setEditing(false)}
                            onSaved={(u) => { setEditing(false); onReplace(item.signature, u); }} />}
      {error && <span className="error"> {error}</span>}
    </li>
  );
}

// admin=false: 일반 유저 화면(2026-10-07) — 채점·학습 데이터·목록 읽기 같은 관리자 기능을 숨기고 오늘 남은 분석 횟수를 보여준다
// target: 업그레이드 순위 카드에서 넘어온 찾는 조건(부위·등급·줄) — 게임에서 이대로 찾으라고 위에 보여 준다
export default function ScreenWatch({ name, job, level, defense, capture, intervalMs = 250, refreshMs = 1500, initialItems = [], onItems, onFeeRate, admin = true, target = null }) {
  const cap = capture === undefined ? browserCapture : capture;
  const [session, setSession] = useState(null);
  const [items, setItems] = useState(initialItems); // signature 기준 중복 없는 목록
  useEffect(() => { onItems?.(items); }, [items, onItems]);
  // 인식한 매물·분석 중 수(서버가 화면에서 툴팁을 찾는 즉시 센다 — AI와 상관없이). 카드는 분석이 다 끝나면 한 번에(2026-11-14 요청)
  const [scan, setScan] = useState({ recognized: 0, analyzing: 0 });
  const scanId = useRef(null);
  const [stats, setStats] = useState(null); // 내 PC 학습 데이터(켜졌을 때만)
  const refreshStats = () => (admin ? getVisionDataset().then((s) => s.enabled && setStats(s)).catch(() => {}) : null);
  const [remaining, setRemaining] = useState(null); // 일반 유저: 오늘 남은 AI 분석 횟수(서버가 센다)
  const [error, setError] = useState(null);
  const [score, setScore] = useState(null); // 장비창 훑기 채점 결과(정답 = 넥슨 API 착용 템)
  // 장비창 툴팁은 '착용 템'으로 분류돼 매물 목록에서 빠진다 — 채점용으로 이름별 마지막 판독을 따로 모은다
  const [equipped, setEquipped] = useState(new Map());
  const reads = [...items.map((i) => i.read || {}), ...equipped.values()];
  const resetScore = async () => {
    try {
      await postVisionScoreReset();
      setEquipped(new Map());
      setScore(null);
    } catch (e) {
      setError(e);
    }
  };
  const scoreReads = async () => {
    try {
      setScore(await postVisionScore({ name, reads }));
    } catch (e) {
      setError(e);
    }
  };
  // 0.25초마다 보고 두 번 연속 같으면 툴팁이 뜬 것으로 본다(0.5초 간격이면 1초 미만으로 훑은 템을 놓친다 — 실측 0.7초 8/20). 툴팁끼리 바뀌면 화면 일부만 바뀌므로 바뀐 칸 비율(3%)도 본다
  // (2026-10-06: 1~2초씩 훑은 착용 템 중 일부만 읽힘 — 평균 차이로는 툴팁 전환을 놓치고, 한 장씩 보내 줄이 넘쳤다)
  // 2026-10-06 2차: 이펙트가 움직이면 화면 전체 비교로는 툴팁을 띄워도 안 멈춘 것으로 봐서 거의 안 보냈다 → 툴팁 칸만 비교
  // 2026-10-06 3차: 별 반짝이 때문에 툴팁이 '멈춘' 적이 없어 별 있는 템을 거의 안 보냈다(25개 대고 5개 인식).
  // 멈춤을 기다리지 않고 바뀌면 0.5초마다 보낸다 — 툴팁 찾기·같은 툴팁 재사용·툴팁 없는 화면 건너뛰기는 서버가 AI 없이 한다.
  const watcher = useRef(createWatcher({ stableFrames: 1, cooldownMs: 500, same: tipSame, refreshMs }));
  const queue = useRef([]); // 읽는 중에 바뀐 화면은 버리지 않고 줄 세운다(최대 120장). 같은 툴팁·툴팁 없는 화면은 서버가 AI 없이 거른다
  // 기본은 툴팁이 뜬 화면만 AI에 보낸다(실측: 툴팁 없는 화면 67%, 판독 0). 가격만 보이는 목록 화면도 읽으려면 켠다
  const [readLists, setReadLists] = useState(false);
  const seen = useRef(new Set());
  const inflight = useRef(0); // AI 판독은 한 장 7~10초 — 동시에 6장까지 보낸다(건너뛸 화면이 AI 판독 뒤에 밀리지 않게)

  // 캐릭터 조회 전에 읽은 매물: 조회되면 이미 읽은 내용으로 다시 평가한다(비전 재호출 없음)
  useEffect(() => {
    if (!name) return;
    const pending = items.filter((it) => !it.evaluated && it.reason?.startsWith("캐릭터를 먼저"));
    if (!pending.length) return;
    postVisionEvaluate({ name, ...bossBody(defense), listings: pending.map((p) => p.read) })
      .then((r) => {
        const bySig = new Map(r.items.map((x, i) => [pending[i].signature, { ...x, signature: pending[i].signature }]));
        bySig.forEach((x, sig) => { if (x.evaluated) seen.current.add(sig); });
        setItems((prev) => prev.map((p) => bySig.get(p.signature) || p));
      })
      .catch((e) => setError(e));
  }, [name, defense]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!session) return undefined;
    const timer = setInterval(() => {
      if (watcher.current.step(session.hash(), Date.now())) {
        queue.current.push(session.image());
        if (queue.current.length > 120) queue.current.shift();
      }
      while (inflight.current < 6 && queue.current.length) send(queue.current.shift());
    }, intervalMs);
    const send = (image) => {
      inflight.current += 1;
      (async () => {
        try {
          const r = await postVision({ image, name: name || null, ...bossBody(defense), seen: [...seen.current],
                                       tooltips_only: !readLists, scan_id: scanId.current });
          if (r.recognized != null) setScan({ recognized: r.recognized, analyzing: r.analyzing || 0 });
          // 진단 기록(화면에는 안 보인다): 서버가 왜 새 툴팁으로 봤는지·왜 AI로 넘어갔는지 — 실사용 문제를 볼 때 콘솔에서 꺼내 본다
          if (r.diag) (window.__visionDiag ||= []).push({ at: Date.now(), ...r.diag, items: r.items?.length || 0 });
          if (r.frame_id) refreshStats();
          if (r.ai_remaining != null) setRemaining(r.ai_remaining);
          if (r.fee_rate != null) onFeeRate?.(r.fee_rate); // 판매 등록 창 등에서 읽은 수수료
          if (r.equipped_items?.length) {
            setEquipped((prev) => {
              const next = new Map(prev);
              r.equipped_items.forEach((x) => x.name && next.set(x.name, x));
              return next;
            });
          }
          const fresh = await withTipImages(r.items.filter((it) => !seen.current.has(it.signature)), image, r.tip_boxes, session.crop);
          fresh.filter((it) => it.evaluated).forEach((it) => seen.current.add(it.signature));
          if (fresh.length) {
            setItems((prev) => {
              const known = new Set(prev.map((p) => p.signature));
              const before = new Map(prev.map((p) => [p.signature, p.tipImage]));
              return [...prev.filter((p) => !fresh.some((f) => f.signature === p.signature && f.evaluated)),
                      ...fresh.filter((f) => !known.has(f.signature) || f.evaluated)
                        .map((f) => (f.tipImage || !before.get(f.signature) ? f : { ...f, tipImage: before.get(f.signature) }))];
            });
          }
          setError(null);
        } catch (e) {
          setError(e);
        } finally {
          inflight.current -= 1;
        }
      })();
    };
    return () => clearInterval(timer);
  }, [session, name, defense, intervalMs, onFeeRate, readLists]);

  const connect = async () => {
    setError(null);
    if (!cap) return setError({ message: "이 브라우저는 화면 공유를 지원하지 않아요. PC 크롬·엣지에서 열어 주세요." });
    try {
      scanId.current = Math.random().toString(36).slice(2, 12); // 연결마다 새로 센다
      setScan({ recognized: 0, analyzing: 0 });
      setItems([]); // 이전 스캔 카드도 지운다 — 인식 개수(연결마다 0부터)와 카드 수를 맞춘다(2026-11-14)
      seen.current = new Set();
      setSession(await cap.start());
    } catch (e) {
      setError({ message: `화면 공유를 시작하지 못했어요: ${e.message || e}` });
    }
  };
  const disconnect = () => {
    session?.stop();
    setSession(null);
  };

  // 툴팁 없이 목록 행만 읽은 매물은 평가할 수 없으니 한 줄로 접는다
  const isListOnly = (it) => !it.evaluated && !Object.keys(it.read?.total || {}).length && !(it.read?.potentials || []).length;
  const listOnly = items.filter(isListOnly);
  // 억당 높은 순(가격을 못 읽었으면 실딜 순), 평가 못 한 매물은 맨 뒤 — 2026-10-17: 읽은 순서대로 쌓여 비교가 어려웠다
  const rankOf = (it) => (!it.evaluated ? -Infinity : it.per_100m ?? (it.delta_pct ?? -1e9) / 1e6);
  const detailed = items.filter((it) => !isListOnly(it)).sort((a, b) => rankOf(b) - rankOf(a));

  return (
    <section className="panel">
      <h3>{admin ? "경매장 화면 평가 (관리자)" : "경매장 화면 평가"}</h3>
      {target && (
        <div className={`watch-target${target.item ? " from-consult" : ""}`} role="note" aria-label="찾는 조건">
          <span className="cond-head">게임 경매장 › 상세 검색에서 이 조건으로 찾으세요</span>
          <ul className="rank-cond">
            <li className="cond-slot"><span className="cond-k">부위</span>{target.slot}</li>
            {target.item && <li><span className="cond-k">템</span>{target.item}</li>}
            <li><span className="cond-k">{target.kind}</span>{target.grade}</li>
            {target.target.map((t, k) => <li key={k}><span className="cond-k">{k + 1}줄</span>{t} 이상</li>)}
          </ul>
        </div>
      )}
      <p className="muted">
        공유 창에서 '창' 탭을 골라 게임 창을 공유하세요(게임은 창 모드 권장 — 전체 화면은 검게 잡힐 수 있어요). 웹 경매장 탭도 돼요.
        화면이 바뀔 때마다 매물을 읽어 평가하고, 공유한 화면은 분석을 위해 OpenAI로 전송돼요 — 경매장 화면만 공유해 주세요.
      </p>
      {!admin && (
        <p className="muted small">
          게임 경매장(또는 장비창)에서 매물에 마우스를 0.5초씩 대면, 툴팁을 읽어 내 캐릭터 기준 실딜·억당 효율로 평가해요.
          {" "}읽은 매물의 가격·옵션은 익명 시세 데이터로 쌓여요(IP·화면 이미지는 저장하지 않아요).
          {remaining != null ? <strong> 오늘 남은 분석 {remaining}회</strong> : null}
        </p>
      )}
      <details className="howto">
        <summary>사용 방법</summary>
        <ol>
          <li><strong>PC 크롬·엣지</strong>로 이 화면을 여세요. 휴대폰 브라우저는 화면 공유를 지원하지 않아요.</li>
          <li>메이플을 <strong>창 모드</strong>(또는 창 모드 전체화면)로 두세요. 전체화면이면 공유 화면이 검게 잡힐 수 있어요.</li>
          <li>[경매장 화면 연결]을 누르고, 뜨는 창에서 <strong>'창' 탭 → MapleStory</strong>를 골라 [공유]를 누르세요. 다른 창·전체 화면은 고르지 마세요(개인 정보가 같이 전송돼요).</li>
          <li>게임에서 경매장(또는 장비창)을 열고, 볼 매물에 <strong>마우스를 0.5초쯤</strong> 대세요. 툴팁이 뜬 화면만 읽고, 같은 툴팁은 다시 읽지 않아요.</li>
          <li>아래 목록에 매물이 쌓여요: 내 캐릭터 기준 <strong>실딜 상승·억당 효율</strong>, 들어갈 자리. 위에서 캐릭터를 조회해 둬야 평가돼요.</li>
          <li>다 봤으면 [연결 끊기]. 브라우저 위쪽의 '공유 중지'를 눌러도 돼요.</li>
        </ol>
        <p className="muted small">
          잘 안 될 때: 화면이 검게 나오면 창 모드로 · 툴팁이 화면 밖으로 잘리면 매물 위치를 바꿔서 · 숫자가 틀려 보이면 게임 해상도를 1366×768 이상으로 ·
          스타포스는 툴팁 위 별을 세서 맞추고, 못 세면 '확인 필요'로 표시돼요. 공유한 화면은 판독을 위해 OpenAI로 전송되고 저장하지 않아요.
        </p>
      </details>
      {session ? (
        <p role="status" aria-live="polite">
          연결됨 · 인식한 매물 {scan.recognized}개{scan.analyzing ? ` · 분석 중 ${scan.analyzing}개` : ""}{" "}
          <button type="button" onClick={disconnect}>연결 끊기</button>
        </p>
      ) : (
        <button type="button" onClick={connect}>경매장 화면 연결</button>
      )}
      {admin && <label className="muted">
        <input type="checkbox" checked={readLists} onChange={(e) => setReadLists(e.target.checked)} />
        {" "}목록 화면도 읽기 (툴팁 없이 가격만 보이는 화면 — AI 토큰을 더 써요)
      </label>}
      {error && <p role="alert" className="error">{error.message}</p>}
      {stats && <p className="muted">학습 데이터: 프레임 {stats.frames}장 · 고친 것 {stats.corrected}건</p>}
      {admin && name && (
        <p className="muted">
          장비창 채점: 게임에서 장비창을 열고 착용 템 위로 마우스를 한 칸에 1초씩 훑은 뒤 누르면, 읽은 값을 넥슨 API의 착용 템(정답)과 비교해요.
          {reads.length ? ` (이 화면에서 읽은 툴팁 ${reads.length}개 — 서버가 기억한 판독도 함께 채점해요)` : " (서버가 기억한 판독으로 채점해요)"}{" "}
          <button type="button" onClick={scoreReads}>장비창 채점</button>{" "}
          <button type="button" onClick={resetScore}>채점 초기화</button>
        </p>
      )}
      {equipped.size > 0 && <p className="muted">착용 템 {equipped.size}개: {[...equipped.keys()].join(", ")}</p>}
      {score && (
        <div>
          <p>착용 템 {score.matched}개 채점 · 항목 정확도 {score.accuracy == null ? "—" : `${(score.accuracy * 100).toFixed(1)}%`} ({score.fields_ok}/{score.fields})
            {score.unmatched.length ? <span className="muted"> · 착용 템과 못 맞춘 판독 {score.unmatched.length}개</span> : null}</p>
          <ul className="plain">
            {score.items.map((it) => (
              <li key={it.name} className={it.miss.length ? "error" : "muted"}>
                {it.miss.length ? `✗ ${it.name} ${it.ok}/${it.n} — ${it.miss.join(" / ")}` : `✓ ${it.name} ${it.ok}/${it.n}`}
              </li>
            ))}
          </ul>
          <p className="muted">{score.note}</p>
        </div>
      )}
      {listOnly.length > 0 && (
        <details>
          <summary>목록에서 본 매물 {listOnly.length}개 (툴팁을 띄우면 평가해요)</summary>
          <p className="muted">{listOnly.map((it) => `${it.read?.name}${it.read?.price ? ` ${formatMeso(it.read.price)}` : ""}`).join(" · ")}</p>
        </details>
      )}
      {session && scan.analyzing > 0 && (
        <p className="muted">분석이 끝나면 한 번에 보여 드려요 ({scan.recognized - scan.analyzing}/{scan.recognized} 완료)</p>
      )}
      {/* 2026-11-25 실사용: 게임에서는 사냥용 귀고리를 끼고 있었고(툴팁의 전투력 증가량 +530만), 사이트는 보스 세팅 귀고리와 비교해
          -3.3%가 나왔다 — 두 숫자의 기준이 다르다는 것을 알려 준다 */}
      {detailed.length > 0 && !(session && scan.analyzing > 0) && (
        <p className="muted small watch-basis">‘보스 세팅 대비’는 보스 세팅의 그 자리 템과 비교한 보스 실딜이에요. 게임 툴팁의 ‘전투력 증가량’은 지금 게임에서 끼고 있는 템 기준이라, 사냥용 템을 끼고 있으면 숫자가 다르게 보여요.</p>
      )}
      {detailed.length > 0 && !(session && scan.analyzing > 0) && (
        <ol className="rank-cards watch-cards" aria-label="읽은 매물(억당 순)">
          {detailed.map((it) => (
            <Row key={it.signature} item={it} name={name} defense={defense} target={target}
                 onUpdate={(u) => setItems((prev) => prev.map((p) => (p.signature === u.signature ? u : p)))}
                 onReplace={(old, u) => { setItems((prev) => prev.map((p) => (p.signature === old ? u : p))); refreshStats(); }} />
          ))}
        </ol>
      )}
    </section>
  );
}
