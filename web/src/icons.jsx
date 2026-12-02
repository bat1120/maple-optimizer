// 템·심볼 아이콘(2026-12-02 사용자: 글자만 말고 그림으로 직관적이게). 서버의 /api/item-icons(넥슨 API의 item_icon을 모은 표)를
// 한 번만 받아 두고, 추천 줄의 템 이름 앞에 그림을 붙인다. 못 받거나 표에 없으면 그림 없이 글자만
import { useEffect, useState } from "react";
import { getItemIcons } from "./api.js";

let cache = null;
let pending = null;

export function loadIcons() {
  if (cache) return Promise.resolve(cache);
  if (!pending) {
    pending = getItemIcons().then((d) => { cache = d?.icons || {}; return cache; }).catch(() => { cache = {}; return cache; });
  }
  return pending;
}

export function useIcons() {
  const [map, setMap] = useState(cache || {});
  useEffect(() => { let stop = false; loadIcons().then((m) => { if (!stop) setMap(m); }); return () => { stop = true; }; }, []);
  return map;
}

// 이름에서 아이콘 찾기: 정확히 같은 이름 → 아니면 이름 앞부분이 표의 이름인 것("앱솔랩스 시프슈즈 18→22성" 같은 줄 글자)
export function iconOf(map, name) {
  if (!map || !name) return null;
  if (map[name]) return map[name];
  let best = null;
  for (const k of Object.keys(map)) if (name.startsWith(k) && (!best || k.length > best.length)) best = k;
  return best ? map[best] : null;
}

export function resetIconsForTest() { cache = null; pending = null; }

// 넥슨 아이콘 그림. 장식이라 alt는 비운다(바로 옆에 이름이 글자로 있다)
export function ItemIcon({ src, size = 28 }) {
  if (!src) return null;
  return <img className="item-icon" src={src} alt="" width={size} height={size} loading="lazy" />;
}
