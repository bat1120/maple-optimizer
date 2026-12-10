// 경매장 판매 완료 시세 수집기(주 1회, docs/AUCTION_SOLD.md) — 로그인한 크롬의 웹 경매장 '시세' 탭에서 실행한다.
// 화면에 보이는 판매 완료 카드와 툴팁만 읽는다(직접 API 호출 없음). 검색 횟수(하루 100회)가 줄면 스스로 멈춘다.
// 카드의 아이템 이름만 저장한다 — 툴팁의 제작자 이름 등 사람 이름은 저장하지 않는다.
window.__sleep = ms => new Promise(res => { const end = performance.now() + ms; const ch = new MessageChannel(); ch.port1.onmessage = () => { if (performance.now() >= end) { ch.port1.close(); res(); } else ch.port2.postMessage(0); }; ch.port2.postMessage(0); });
window.__stop = false; window.__phase = 'name';
window.__limit = () => (document.body.innerText.match(/검색 횟수\s*(\d+)\s*\/\s*100/) || [])[1];
window.__save = (key, rows) => { const k = 'mo_' + key; let cur = []; try { cur = JSON.parse(localStorage.getItem(k) || '[]'); } catch (e) {} cur.push(...rows); try { localStorage.setItem(k, JSON.stringify(cur)); } catch (e) { window.__lsFull = String(e); } };
window.__count = () => Object.keys(localStorage).filter(k => k.startsWith('mo_')).reduce((a, k) => a + JSON.parse(localStorage.getItem(k)).length, 0);
window.__card = function (img) {
  const meso = s => { s = s.replace(/\s/g, ''); let v = 0, m; if ((m = s.match(/(\d+)조/))) v += +m[1] * 1e12; if ((m = s.match(/(\d+)억/))) v += +m[1] * 1e8; if ((m = s.match(/(\d+)만/))) v += +m[1] * 1e4; if ((m = s.match(/(?:만|억|조|^)(\d+)$/))) v += +m[1]; return v; };
  let c = img; while (c && !/20\d\d-\d\d-\d\d/.test(c.textContent || '')) c = c.parentElement;
  const L = (c ? c.innerText : '').split('\n').map(x => x.trim()).filter(Boolean);
  const mi = L.indexOf('메소'); const head = L.slice(1, L.indexOf('전투력증가량'));
  return { p: mi > 0 ? meso(L[mi - 1]) : 0, d: (L.find(x => /^20\d\d-\d\d-\d\d$/.test(x)) || ''), s: +(head.find(x => /^\d{1,2}$/.test(x)) || 0), cg: head.filter(x => /^(레어|에픽|유니크|레전드리)$/.test(x)).join('/'), nm: L[0] };
};
window.__page = async function (q) {
  const sleep = window.__sleep;
  const fire = (el, types) => types.forEach(t => el.dispatchEvent(new MouseEvent(t, { bubbles: true })));
  const inCard = i => { let c = i; for (let k = 0; k < 9 && c; k++) { if (/20\d\d-\d\d-\d\d/.test(c.textContent || '') && /메소/.test(c.textContent || '')) return (c.textContent.match(/20\d\d-\d\d-\d\d/g) || []).length === 1; c = c.parentElement; } return false; };
  const pick = () => [...new Set([...document.querySelectorAll('main img')].filter(inCard))];
  let imgs = pick(); for (let w = 0; w < 25 && imgs.length < 20; w++) { await sleep(200); imgs = pick(); }
  const rows = [];
  for (const img of imgs) {
    const rec = window.__card(img);
    const tipf = () => [...document.querySelectorAll('div')].find(d => String(d.className).startsWith('rounded-[8px] text-white/90'));
    fire(img, ['pointerover', 'mouseover', 'mouseenter']); await sleep(250); let t = tipf();
    if (!t) { fire(img, ['pointerout', 'mouseout', 'mouseleave']); await sleep(100); fire(img, ['pointerover', 'mouseover', 'mouseenter']); await sleep(600); t = tipf(); }
    if (t) {
      const lines = t.innerText.split('\n').map(x => x.trim()).filter(Boolean);
      rec.n = 1; const f = {}, sc = {};
      for (const lab of [...t.querySelectorAll('*')].filter(e => e.children.length === 0 && /^(STR|DEX|INT|LUK|최대 HP|최대 MP|공격력|마력|올스탯|보스 몬스터 데미지|데미지|방어력|이동속도|점프력|착용 레벨 감소|몬스터 방어율 무시)$/.test(e.textContent.trim()))) {
        const k = lab.textContent.trim();
        for (const x of [...lab.parentElement.querySelectorAll('*')].filter(x => x.children.length === 0)) {
          const c = String(x.className), v = parseFloat(x.textContent.replace(/[^0-9.]/g, ''));
          if (/green-mint/.test(c)) f[k] = v; else if (/tooltip-option/.test(c) && !/yellow-orange/.test(c)) sc[k] = (sc[k] || 0) + v;
        }
      }
      rec.f = f; rec.sc = sc;
      const pi = lines.findIndex(l => /^잠재능력 : /.test(l)), ai = lines.findIndex(l => /^에디셔널 잠재능력 : /.test(l));
      if (pi >= 0) { rec.pg = lines[pi].split(': ')[1]; rec.pl = lines.slice(pi + 1, ai > pi ? ai : pi + 5).filter(l => /[+-]\d/.test(l) && l.length < 50).slice(0, 3); }
      if (ai >= 0) { rec.ag = lines[ai].split(': ')[1]; rec.al = lines.slice(ai + 1, ai + 6).filter(l => /[+-]\d/.test(l) && l.length < 50).slice(0, 3); }
      const up = lines.find(l => /주문서 강화 \d+회/.test(l)); if (up) rec.up = +(up.match(/(\d+)회/) || [])[1];
      const lv = lines.find(l => /^Lv\. \d+|REQ LEV|착용 레벨|레벨 \d+/.test(l)); if (lv) rec.lv = +(lv.match(/\d+/) || [])[0];
    }
    fire(img, ['pointerout', 'mouseout', 'mouseleave']); await sleep(60);
    rows.push(rec);
  }
  rows.forEach(x => x.q = q);
  window.__save(window.__phase + '_' + q, rows);
  return { n: rows.length, last: rows.map(x => x.d).filter(Boolean).sort()[0] };
};
window.__crawl = async function (q, maxPages) {
  const sleep = window.__sleep; const start = window.__limit(); const log = [];
  for (let i = 0; i < maxPages; i++) {
    if (i > 0) {
      const btns = [...document.querySelectorAll('main button')].filter(b => /^\d+$/.test(b.textContent.trim()));
      const curN = +(new URL(location.href).searchParams.get('page') || 1);
      const next = btns.find(b => +b.textContent.trim() === curN + 1) || (() => { const last = btns[btns.length - 1]; if (!last) return null; const all = [...last.parentElement.parentElement.querySelectorAll('button')]; const b = all[all.length - 2]; return b && !b.disabled && !b.textContent.trim() ? b : null; })();
      if (!next) { log.push('end'); break; }
      const before = document.querySelector('main').innerText.slice(0, 2000);
      next.click(); let changed = false;
      for (let w = 0; w < 40; w++) { await sleep(200); if (document.querySelector('main').innerText.slice(0, 2000) !== before) { changed = true; break; } }
      if (!changed) { log.push('stuck'); break; }
      await sleep(400);
    }
    if (location.pathname !== '/price') { log.push('LEFT'); window.__stop = true; break; }
    let r = await window.__page(q); for (let k = 0; k < 3 && r.n === 0; k++) { await sleep(2000); r = await window.__page(q); }
    log.push(r.n);
    // 이미 모은 날짜보다 오래된 판매만 남았으면 이 검색어는 여기까지(2026-12-10 사용자: 이미 수집된 것은 빼기) — 최근 판매순이라 뒤쪽은 더 오래됐다.
    // __since(YYYY-MM-DD)는 지난 수집의 마지막 판매일: 그날은 덜 읽혔을 수 있어 그날까지는 다시 읽고, 겹친 줄은 변환 도구가 한 번만 남긴다
    if (window.__since && r.last && r.last < window.__since) { log.push('old'); break; }
    if (window.__limit() !== start) { log.push('LIMIT'); window.__stop = true; break; }
    if (window.__stop || r.n === 0) break;
  }
  return log;
};
window.__search = async function (kw) {
  const sleep = window.__sleep;
  const inp = document.querySelector('input[placeholder^="아이템명"]');
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  const before = document.querySelector('main').innerText.slice(0, 1500);
  inp.focus(); set.call(inp, kw); inp.dispatchEvent(new Event('input', { bubbles: true }));
  await sleep(300);
  inp.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, bubbles: true }));
  for (let w = 0; w < 50; w++) { await sleep(200); const t = document.querySelector('main').innerText; if (t.slice(0, 1500) !== before && t.includes(kw) && /검색 결과 \d+건/.test(t)) break; }
  await sleep(800);
  return (document.querySelector('main').innerText.match(/검색 결과 (\d+)건/) || [])[1];
};
window.__runQueue = async function (list) {
  window.__prog = [];
  for (const kw of list) {
    if (window.__stop) break;
    const n = await window.__search(kw);
    if (!/^\d+$/.test(String(n))) { window.__prog.push([kw, n]); continue; }
    const log = +n > 0 ? await window.__crawl(kw, 25) : [];
    window.__prog.push([kw, n, log.length, log.slice(-1)[0], window.__limit()]);
  }
  window.__prog.push('DONE');
};
// 모은 줄을 이 PC의 받는 쪽(tools/auction_sold_receiver.py, 127.0.0.1:8765)으로 넘긴다 — 다른 곳으로는 보내지 않는다.
// 경매장 페이지에서 127.0.0.1로 fetch는 브라우저가 막는다(2026-12-10 확인) — 받는 쪽 페이지를 새 창으로 열고 postMessage로 넘긴다.
// 새 창은 사용자 클릭이 있어야 열린다: __openButton()이 만든 버튼을 한 번 누른다.
window.__ready = false; window.__acks = {}; window.__sent = 0; window.__flushed = [];
window.addEventListener('message', e => { if (e.origin !== 'http://127.0.0.1:8765') return; if (e.data.ready) window.__ready = true; if (e.data.ack !== undefined) window.__acks[e.data.ack] = e.data.total; });
window.__openButton = function () {
  const b = document.createElement('button'); b.id = 'mo_open'; b.textContent = 'OPEN RECEIVER';
  b.style.cssText = 'position:fixed;left:20px;top:300px;z-index:99999;padding:30px 40px;background:#fd0;font-size:20px';
  b.onclick = () => { window.__recv = window.open('http://127.0.0.1:8765/', 'mo_recv'); b.remove(); };
  document.body.appendChild(b);
};
window.__flushKey = async function (k) {
  const rows = JSON.parse(localStorage.getItem(k) || '[]');
  for (let i = 0; i < rows.length; i += 100) {
    const id = k + '#' + i; window.__recv.postMessage({ id, q: k, rows: rows.slice(i, i + 100) }, 'http://127.0.0.1:8765');
    let ok = false; for (let w = 0; w < 100; w++) { await window.__sleep(100); if (window.__acks[id] !== undefined) { ok = true; break; } }
    if (!ok) throw new Error('no ack ' + id);
  }
  window.__sent += rows.length; localStorage.removeItem(k); window.__flushed.push(k + ':' + rows.length);
};
// 검색어 하나가 끝날 때마다 넘기고 지운다(localStorage 5MB 한도). 다 끝나면 q='__DONE__' 한 줄을 보낸다.
window.__watch = async function () {
  for (;;) {
    const done = (window.__prog || []).filter(p => Array.isArray(p)).map(p => 'mo_name_' + p[0]);
    for (const k of done) if (localStorage.getItem(k)) { try { await window.__flushKey(k); } catch (e) { window.__flushErr = String(e); } }
    if ((window.__prog || []).includes('DONE') && !Object.keys(localStorage).some(k => k.startsWith('mo_'))) break;
    await window.__sleep(5000);
  }
  window.__recv.postMessage({ id: 'final', q: '__DONE__', rows: [{ done: 1, prog: window.__prog, sent: window.__sent, limit: window.__limit(), err: window.__flushErr || null }] }, 'http://127.0.0.1:8765');
};
// 주 1회 검색어(2026-12-10): 이름 검색은 최근 판매 500건(25쪽)까지만 읽힌다. 실측 표(engine/data/item_bases.json)에 있는 이름만 변환된다.
window.__QUEUE = ['에테르넬', '아케인셰이드', '앱솔랩스', '하이네스', '이글아이', '트릭스터', '도전자의', '분노한 자쿰의 벨트', '몽환의 벨트', '도미네이터 펜던트',
  '데이브레이크 펜던트', '고통의 근원', '죽음의 맹세', '트와일라이트 마크', '루즈 컨트롤 머신 마크', '에스텔라 이어링', '커맨더 포스 이어링', '마력이 깃든 안대',
  '파풀라투스 마크', '블랙빈 마크', '거대한 공포', '가디언 엔젤 링', '근원의 속삭임', '황홀한 악몽', '마이스터링', '컴플리트 언더컨트롤'];
'ok'
