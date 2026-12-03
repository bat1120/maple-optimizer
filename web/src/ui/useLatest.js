import { useCallback, useEffect, useRef } from "react";

// 늦게 도착한 옛 응답 버리기(2026-12-03 프론트엔드 점검: 보스·방어율을 빠르게 바꾸면 이전 보스 결과가 새 결과를 덮었다).
// const begin = useLatest(); 요청마다 const current = begin(); 응답을 반영하기 전에 current()로 아직 최신인지 본다.
// 화면을 떠난 뒤 온 응답도 버린다.
export function useLatest() {
  const seq = useRef(0);
  useEffect(() => () => { seq.current += 1; }, []);
  return useCallback(() => {
    const mine = ++seq.current;
    return () => mine === seq.current;
  }, []);
}
