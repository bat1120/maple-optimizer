import { useEffect, useRef, useState } from "react";
import { postFeedback } from "./api.js";

// 의견 보내기(2026-12-02 사용자: 의견 창을 만들어 하루에 한 번 종합해 반영). 글과 보낸 화면(요약·업그레이드 등)만 보낸다 —
// 닉네임·이메일은 묻지 않는다. 서버는 IP 대신 날짜별 해시로만 하루 10개까지 받는다
export const MAX_FEEDBACK = 1000;

export default function FeedbackBox({ page }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState(null);
  // 닫으면 초점을 '의견 보내기' 버튼으로 되돌린다 — 닫기 버튼이 사라지며 초점이 body로 떨어져 키보드로는 맨 위부터 다시 가야 했다(2026-12-03 프론트 리뷰)
  const opener = useRef(null);
  const closed = useRef(false);
  useEffect(() => { if (!open && closed.current) { closed.current = false; opener.current?.focus(); } }, [open]);

  const send = async (e) => {
    e.preventDefault();
    if (!text.trim()) return setError("의견을 적어 주세요.");
    setBusy(true);
    setError(null);
    try {
      await postFeedback(text.trim(), page);
      setDone(true);
      setText("");
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  if (!open) {
    return (
      <button ref={opener} type="button" className="ghost small feedback-open" onClick={() => { setOpen(true); setDone(false); }}>
        의견 보내기
      </button>
    );
  }
  return (
    <form className="feedback-box" onSubmit={send} aria-label="의견 보내기">
      {done ? (
        <p className="small" role="status">고마워요! 받은 의견은 하루에 한 번 모아 보고 고쳐요.</p>
      ) : (
        <>
          <label htmlFor="feedback-text" className="small">불편한 점, 이상한 숫자, 있었으면 하는 기능을 적어 주세요</label>
          {/* 열면 바로 글 칸으로(2026-12-03 화면 평가 28회차: 휴대폰에서 '의견 보내기'를 누른 뒤 칸을 한 번 더 눌러야 키보드가 떴다) */}
          <textarea id="feedback-text" rows={4} maxLength={MAX_FEEDBACK} value={text} onChange={(e) => setText(e.target.value)} autoFocus
                    placeholder="예: 업그레이드 탭에서 22성 비용이 너무 크게 나와요" />
          <p className="muted small">닉네임·연락처는 받지 않아요. 캐릭터 이야기라면 글에 닉네임을 적어 주시면 확인이 빨라요. ({text.length}/{MAX_FEEDBACK})</p>
          {error && <p className="error small" role="alert">{error}</p>}
        </>
      )}
      <div className="feedback-actions">
        {!done && <button type="submit" disabled={busy}>{busy ? "보내는 중…" : "보내기"}</button>}
        <button type="button" className="ghost" onClick={() => { closed.current = true; setOpen(false); }}>닫기</button>
      </div>
    </form>
  );
}
