// 템 줄임말(2026-12-01): 유저는 템을 줄임말(루컨마·고근·커포 등)로 부른다(인벤 제목 조사). 서버의 /api/item-abbr(나무위키 '메이플스토리/용어')를
// 한 번만 받아 두고, 화면의 템 이름 옆에 작게 적는다. 못 받으면 아무것도 적지 않는다
import { useEffect, useState } from "react";
import { getItemAbbr } from "./api.js";

let cache = null;
let pending = null;

export function loadAbbr() {
  if (cache) return Promise.resolve(cache);
  if (!pending) {
    pending = getItemAbbr().then((d) => { cache = d?.abbr || {}; return cache; }).catch(() => { cache = {}; return cache; });
  }
  return pending;
}

export function useAbbr() {
  const [map, setMap] = useState(cache || {});
  useEffect(() => { let stop = false; loadAbbr().then((m) => { if (!stop) setMap(m); }); return () => { stop = true; }; }, []);
  return map;
}

// 템 이름 옆에 붙일 줄임말 글자(없으면 빈 글자)
export const abbrOf = (map, name) => (map && map[name] ? map[name] : "");

export function resetAbbrForTest() { cache = null; pending = null; }
