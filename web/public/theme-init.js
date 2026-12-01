// 첫 그리기 전에 저장된 테마를 적용해 깜빡임을 막는다(theme.js와 같은 키).
// index.html 안에 두지 않고 파일로 — 보안 정책(CSP)이 이 사이트의 스크립트 파일만 허용한다(2026-12-02)
try { var t = localStorage.getItem("maple-optimizer:theme"); if (t === "light" || t === "dark") document.documentElement.dataset.theme = t; } catch (e) {}
