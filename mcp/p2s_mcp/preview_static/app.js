/* 미리보기 창(p2s_mcp). 같은 폴더의 state.js를 2초마다 다시 읽는다.
   file:// 쪽이라 <script> 태그로 다시 읽는다. 바깥 라이브러리와 네트워크 요청은 쓰지 않는다.
   창을 스스로 앞으로 가져오거나 새 창을 열지 않는다(사용자 화면을 조작하지 않는다).
   위쪽 함수들은 문서(document) 없이도 돈다. 시험이 node로 복사 글 모양을 확인한다. */
'use strict';

const TEXT_LIMIT = 600;  // 끌어 고른 글은 600자까지
const BIG_AREA = 0.6;    // 쪽 넓이의 60% 이상을 고르면 글 대신 요약
const POLL_MS = 2000;

// ---- 복사할 글 만들기 ----

function clip(t, n) {
  t = t == null ? '' : String(t);
  return t.length > n ? t.slice(0, n) + '…' : t;
}

function headLine(s) { return `[미리보기 ${s.label || '-'} · ${s.title || ''}]`; }

// 한글 파일과 같은 문서 전체 표 번호. 못 맞췄으면 쪽 안 순서를 쓰고 그렇다고 적는다
function tableName(t) { return t.doc ? `표${t.doc}` : `표${t.t}(쪽 안 순서)`; }

function tableOf(p, ti) {
  return p.tables.find(t => t.t === ti) || { t: ti, doc: null, rows: [], cols: [], head: '', col_names: [] };
}

function colName(t, c) {
  const n = (t.col_names || [])[c - 1];
  return n ? String(n) : '';
}

function colLabel(t, c) {
  const n = colName(t, c);
  return n ? `${c}칸(${n})` : `${c}칸`;
}

function headNote(t) { return t.head ? `  (표 첫 줄: ${t.head})` : ''; }

function range(a, b, unit) { return a === b ? `${a}${unit}` : `${a}~${b}${unit}`; }

function pageHeight(p) { return p.h_mm || 297; }

function refFor(s, p, kind, o) {
  const top = `${headLine(s)}\n${p.no}쪽 `;
  if (kind === 'table') return top + `${tableName(o)} 전체 (${o.rows.length}줄)` + headNote(o);
  if (kind === 'cell') {
    const t = tableOf(p, o.t);
    return top + `${tableName(t)} ${o.r}줄 ${colLabel(t, o.c)}` + headNote(t) +
      `\n칸 글: "${clip(o.x || '(빈 칸)', 300)}"`;
  }
  if (kind === 'line') return top + `글 줄 (위에서 ${o.top}mm)\n글: "${clip(o.x, 300)}"`;
  if (kind === 'pic') {
    return top + `그림 (가로 ${o.w}mm × 세로 ${o.h}mm, 위에서 ${o.top}mm · 왼쪽에서 ${o.left}mm)` +
      (o.near ? `\n옆 글: "${o.near}"` : '');
  }
  return '';
}

function overlaps(r, b) { return r[0] < b[2] && r[2] > b[0] && r[1] < b[3] && r[3] > b[1]; }

function centerIn(r, b) {
  const cx = (r[0] + r[2]) / 2, cy = (r[1] + r[3]) / 2;
  return cx >= b[0] && cx <= b[2] && cy >= b[1] && cy <= b[3];
}

// 끈 곳에 걸친 표마다 "표3 2~5줄 2~4칸(수업 내용, 외부 기관명, 대상)"
function dragWhere(p, b) {
  const out = [];
  p.tables.forEach(t => {
    const rows = [];
    t.rows.forEach((rb, i) => { if (overlaps(rb, b)) rows.push(i + 1); });
    if (!rows.length) return;
    let s = `${tableName(t)} ${range(rows[0], rows[rows.length - 1], '줄')}`;
    const cols = [];
    (t.cols || []).forEach((cb, i) => { if (cb && cb[0] < b[2] && cb[1] > b[0]) cols.push(i + 1); });
    if (cols.length) {
      const c1 = cols[0], c2 = cols[cols.length - 1], names = [];
      for (let c = c1; c <= c2; c++) {
        const n = colName(t, c);
        if (n) names.push(clip(n, 20));
      }
      s += ` ${range(c1, c2, '칸')}` + (names.length ? `(${names.join(', ')})` : '');
    }
    out.push(s);
  });
  return out;
}

// 낱말은 state에서 이미 위→아래, 왼쪽→오른쪽 순이다. 줄이 바뀌면 새 줄, 같은 줄에서 덩어리(표 칸 등)가 바뀌면 " | "
function wordsText(ws) {
  const mid = o => (o.b[1] + o.b[3]) / 2;
  const hs = ws.map(o => o.b[3] - o.b[1]).sort((a, b) => a - b);
  const med = hs.length ? hs[Math.floor(hs.length / 2)] : 0;
  let out = '', prev = null;
  ws.forEach(o => {
    if (prev) {
      const newLine = o.b[0] < prev.b[0] || Math.abs(mid(o) - mid(prev)) > med;
      out += newLine ? '\n' : (o.k !== prev.k ? ' | ' : ' ');
    }
    out += o.x;
    prev = o;
  });
  return out;
}

function dragText(s, p, b) {
  const ws = p.words.filter(o => centerIn(o.b, b));
  const pics = p.imgs.filter(o => centerIn(o.b, b));
  if (!ws.length && !pics.length) return null;
  const H = pageHeight(p);
  const where = [`위에서 ${Math.round(b[1] * H)}~${Math.round(b[3] * H)}mm`].concat(dragWhere(p, b));
  const text = `${headLine(s)}\n${p.no}쪽 끌어 고른 곳 (${where.join(', ')})\n`;
  if ((b[2] - b[0]) * (b[3] - b[1]) >= BIG_AREA) {
    const tabs = p.tables.filter(t => overlaps(t.b, b));
    const lines = p.lines.filter(o => centerIn(o.b, b));
    const heads = tabs.map(t => `${tableName(t)}: ${clip(t.head || '(첫 줄 글 없음)', 40)}`);
    return text + `요약: 표 ${tabs.length}개` + (heads.length ? `(첫 줄 ${heads.join(' / ')})` : '') +
      `, 글 줄 ${lines.length}개, 그림 ${pics.length}개`;
  }
  return text + '글:\n' + (ws.length ? clip(wordsText(ws), TEXT_LIMIT) : '(글 없음)');
}

function elapsedText(since, now) {
  const sec = Math.max(0, Math.floor((now - since) / 1000));
  const m = Math.floor(sec / 60), r = sec % 60;
  return m ? `(${m}분 ${r}초째)` : `(${r}초째)`;
}

// ---- 화면 ----

let S = null;          // 지금 그린 상태
let shownPub = null;   // 지금 그린 판(pub_seq). 이것이 바뀔 때만 쪽을 다시 그린다
let shownSeq = null;   // 지금 보여 주는 머리줄(seq)
let REG = {};          // id -> {div, p, kind, o}
let panelPage = 1;
let lastText = '';
let drag = null;       // 끄는 중: {w, p, start, box, b}
let flashTimer = null;

const $ = id => document.getElementById(id);

function setText(id, t) { $(id).textContent = t; }

function box(b) {
  return `left:${b[0] * 100}%;top:${b[1] * 100}%;width:${(b[2] - b[0]) * 100}%;height:${(b[3] - b[1]) * 100}%`;
}

function hasPages() { return !!(S && S.pub_seq && S.pages.length); }

function showNow() {
  setText('status', (S && S.status) || '대기 중');
  setText('elapsed', S && S.status_since ? elapsedText(S.status_since, Date.now()) : '');
  setText('note', (S && S.note) || '');
}

function showInfo() {
  const n = S.pages.length, pub = hasPages();
  setText('ver', pub ? S.label || '' : '');
  setText('title', pub ? S.title || '' : '');
  setText('time', pub && S.time ? S.time + ' 갱신' : '');
  const c = $('count');
  c.className = '';
  if (!pub) c.textContent = '';
  else if (S.prev_count == null) c.textContent = '쪽수 ' + n;
  else {
    const diff = S.prev_count !== n;
    c.textContent = `쪽수 ${S.prev_count} → ${n}` + (diff ? '  (쪽수가 바뀜)' : '');
    if (diff) c.className = 'warn';
  }
  const ch = (S.marks || []).map((m, i) => (m ? (i + 1) + '쪽' : null)).filter(Boolean);
  setText('changed', !pub || S.prev_label == null ? ''
    : (ch.length ? `바뀐 쪽: ${ch.join(', ')}  (${S.prev_label}와 비교)` : '바뀐 쪽 없음'));
  document.title = pub ? `미리보기 ${S.label || ''} · ${S.title || ''}` : '미리보기';
}

function hideTip() { $('tip').style.display = 'none'; }

function clearSel() {
  document.querySelectorAll('.sel').forEach(e => e.classList.remove('sel'));
  document.querySelectorAll('.wsel').forEach(e => e.remove());
}

function hitAt(w, e, cls) {
  return document.elementsFromPoint(e.clientX, e.clientY)
    .find(x => x.classList && x.classList.contains(cls) && w.contains(x));
}

function posIn(w, e) {
  const r = w.getBoundingClientRect();
  const c = v => Math.min(1, Math.max(0, v));
  return [c((e.clientX - r.left) / r.width), c((e.clientY - r.top) / r.height)];
}

function copyByTextarea(text) {
  const ta = document.createElement('textarea');
  ta.value = text;
  ta.setAttribute('readonly', '');
  ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (e) { ok = false; }
  ta.remove();
  return !!ok;
}

function showTray(text, ok) {
  $('tray').style.display = 'block';
  const h = $('trayhead');
  h.textContent = ok ? '복사했어요' : '복사가 막혔어요 — 아래 글을 직접 골라 복사해 주세요';
  h.className = ok ? 'ok' : 'no';
  setText('traysub', ok ? '대화창에 붙여 넣고 "이거 고쳐 줘"처럼 말하면 돼요' : '');
  const pre = $('traytext');
  pre.textContent = text;
  if (!ok && window.getSelection) window.getSelection().selectAllChildren(pre);
}

async function copyText(text) {
  lastText = text;
  let ok = false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
      ok = true;
    }
  } catch (e) {
    ok = false;
  }
  if (!ok) ok = copyByTextarea(text);
  showTray(text, ok);
}

function selectId(id, scroll) {
  const r = REG[id];
  if (!r) return;
  clearSel();
  r.div.classList.add('sel');
  if (scroll) r.div.scrollIntoView({ block: 'center', behavior: 'smooth' });
  copyText(refFor(S, r.p, r.kind, r.o));
}

function buildPage(p, mark, onImg) {
  const f = document.createElement('figure');
  if (mark) f.className = mark;
  f.dataset.page = p.no;
  const w = document.createElement('div');
  w.className = 'wrap';
  const img = document.createElement('img');
  img.onload = onImg;
  img.onerror = onImg;
  img.draggable = false;
  img.alt = p.no + '쪽';
  img.src = p.src + '?v=' + S.pub_seq + '-' + encodeURIComponent(S.time || '');
  w.appendChild(img);
  const add = (kind, o, cls, tip, id) => {
    const d = document.createElement('div');
    d.className = cls;
    d.style.cssText = box(o.b);
    d.dataset.tip = tip;
    d.dataset.id = id;
    w.appendChild(d);
    REG[id] = { div: d, p: p, kind: kind, o: o };
    o._id = id;
  };
  p.tables.forEach(t => add('table', t, 'tbl', `${tableName(t)} 전체`, `p${p.no}-t${t.t}`));
  p.cells.forEach((c, i) => {
    const t = tableOf(p, c.t);
    add('cell', c, 'el cell', `${tableName(t)} ${c.r}줄 ${colLabel(t, c.c)}`, `p${p.no}-c${i}`);
  });
  p.lines.forEach((o, i) => add('line', o, 'el line', '글 줄', `p${p.no}-l${i}`));
  p.imgs.forEach((o, i) => add('pic', o, 'el pic', `그림 ${o.w}×${o.h}mm`, `p${p.no}-i${i}`));

  w.addEventListener('mousedown', e => {
    if (e.button !== 0) return;
    drag = { w: w, p: p, start: posIn(w, e), box: null, b: null };
    e.preventDefault();
  });
  w.addEventListener('dblclick', e => {
    const t = hitAt(w, e, 'cell');
    if (t && REG[t.dataset.id]) selectId(`p${p.no}-t${REG[t.dataset.id].o.t}`, false);
  });
  w.addEventListener('mousemove', e => {
    const t = e.target.closest ? e.target.closest('.el') : null;
    const tip = $('tip');
    if (t && !drag) {
      tip.textContent = t.dataset.tip;
      tip.style.display = 'block';
      tip.style.left = (e.clientX + 12) + 'px';
      tip.style.top = (e.clientY + 14) + 'px';
    } else {
      tip.style.display = 'none';
    }
  });
  w.addEventListener('mouseleave', hideTip);

  const cap = document.createElement('figcaption');
  const no = document.createElement('span');
  no.textContent = p.no + '쪽';
  const room = document.createElement('span');
  room.className = 'room';
  if (p.room_mm != null) {
    room.textContent = `남은 곳 ${Number(p.room_mm).toFixed(1)} mm`;
    room.title = '본문 아래 끝까지 남은 곳이에요. 음수면 조금 넘쳤어요';
  }
  const badge = document.createElement('span');
  badge.className = 'badge';
  badge.textContent = mark === 'new' ? '새로 생긴 쪽' : (mark ? '바뀜' : '');
  cap.appendChild(no);
  cap.appendChild(room);
  cap.appendChild(badge);
  f.appendChild(w);
  f.appendChild(cap);
  return f;
}

function renderPages() {
  const main = $('pages');
  const y = window.scrollY;
  main.style.minHeight = main.offsetHeight + 'px';  // 새 그림이 뜰 때까지 높이를 잡아 읽던 자리를 지킨다
  main.textContent = '';
  REG = {};
  drag = null;
  hideTip();
  if (!hasPages()) {
    const e = document.createElement('p');
    e.id = 'empty';
    e.textContent = '아직 확인한 판이 없어요';
    main.appendChild(e);
    main.style.minHeight = '';
    return;
  }
  let left = S.pages.length;
  const release = () => { main.style.minHeight = ''; };
  const onImg = () => { left -= 1; if (left <= 0) release(); };
  S.pages.forEach((p, i) => main.appendChild(buildPage(p, (S.marks || [])[i] || '', onImg)));
  setTimeout(release, 5000);
  window.scrollTo(window.scrollX, y);
}

function item(id, kind, k, s, sub) {
  const d = document.createElement('div');
  d.className = 'it' + (kind === 'pic' ? ' pic' : '') + (sub ? ' sub' : '');
  const a = document.createElement('span');
  a.className = 'k';
  a.textContent = k;
  const b = document.createElement('span');
  b.className = 's';
  b.textContent = s;
  d.appendChild(a);
  d.appendChild(b);
  d.onmouseenter = () => { if (REG[id]) REG[id].div.classList.add('hl'); };
  d.onmouseleave = () => { if (REG[id]) REG[id].div.classList.remove('hl'); };
  d.onclick = () => selectId(id, true);
  return d;
}

function buildPanel(no) {
  const tabs = $('ptabs'), L = $('plist');
  tabs.textContent = '';
  L.textContent = '';
  if (!hasPages()) {
    setText('pcount', '');
    const e = document.createElement('p');
    e.className = 'none';
    e.textContent = '아직 확인한 판이 없어요';
    L.appendChild(e);
    return;
  }
  panelPage = Math.max(1, Math.min(no, S.pages.length));
  S.pages.forEach(p => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = p.no + '쪽';
    if (p.no === panelPage) b.className = 'on';
    b.onclick = () => {
      buildPanel(p.no);
      const f = document.querySelector(`figure[data-page="${p.no}"]`);
      if (f) f.scrollIntoView({ behavior: 'smooth' });
    };
    tabs.appendChild(b);
  });
  const p = S.pages[panelPage - 1];
  setText('pcount', `표 ${p.tables.length} · 그림 ${p.imgs.length} · 글 줄 ${p.lines.length}`);
  const h = t => { const e = document.createElement('h4'); e.textContent = t; L.appendChild(e); };
  if (p.tables.length) h('표 (누르면 표 전체, ▸ 칸 보기)');
  p.tables.forEach(t => {
    const cells = p.cells.filter(c => c.t === t.t);
    L.appendChild(item(t._id, 'table', tableName(t), `${t.rows.length}줄 · ${t.head || '(첫 줄 글 없음)'}`));
    const det = document.createElement('details');
    const sm = document.createElement('summary');
    sm.className = 'tog';
    const label = () => { sm.textContent = det.open ? '▾ 칸 숨기기' : `▸ 칸 ${cells.length}개 보기`; };
    label();
    det.appendChild(sm);
    det.addEventListener('toggle', label);
    cells.forEach(c => det.appendChild(item(c._id, 'cell', `${c.r}줄 ${colLabel(t, c.c)}`, clip(c.x || '(빈 칸)', 40), true)));
    L.appendChild(det);
  });
  if (p.imgs.length) h('그림');
  p.imgs.forEach((o, i) => L.appendChild(item(o._id, 'pic', `그림${i + 1}`,
    `${o.w}×${o.h}mm · 위에서 ${o.top}mm` + (o.near ? ` · ${clip(o.near, 20)}` : ''))));
  if (p.lines.length) h('글 줄 (표 밖)');
  p.lines.forEach(o => L.appendChild(item(o._id, 'line', `${o.top}mm`, clip(o.x, 40))));
}

function flash() {
  const f = $('flash');
  f.classList.add('on');
  clearTimeout(flashTimer);
  flashTimer = setTimeout(() => f.classList.remove('on'), 2500);
}

function onState(s) {
  if (!s || typeof s !== 'object') return;
  if (!Array.isArray(s.pages)) s.pages = [];
  const pub = s.pub_seq || 0;
  if (S === null || pub !== shownPub) {  // 새 판: 쪽을 다시 그린다
    const hadPub = !!shownPub;
    S = s;
    showNow();
    showInfo();
    renderPages();
    buildPanel(panelPage);
    shownPub = pub;
    shownSeq = s.seq;
    if (hadPub && pub) flash();
    return;
  }
  if (s.seq !== shownSeq) {  // 지금 하는 일만 바뀜: 머리 두 줄만 바꾼다(쪽·고른 것·읽던 자리는 그대로)
    S.status = s.status;
    S.note = s.note;
    S.status_since = s.status_since;
    S.seq = s.seq;
    shownSeq = s.seq;
    showNow();
  }
}

function onMove(e) {
  if (!drag) return;
  const q = posIn(drag.w, e), r = drag.w.getBoundingClientRect(), a = drag.start;
  if (!drag.box && Math.hypot((q[0] - a[0]) * r.width, (q[1] - a[1]) * r.height) < 6) return;
  if (!drag.box) {
    drag.box = document.createElement('div');
    drag.box.className = 'drag';
    drag.w.appendChild(drag.box);
    hideTip();
  }
  drag.b = [Math.min(a[0], q[0]), Math.min(a[1], q[1]), Math.max(a[0], q[0]), Math.max(a[1], q[1])];
  drag.box.style.cssText = box(drag.b);
}

function onUp(e) {
  if (!drag) return;
  const d = drag;
  drag = null;
  if (d.box) {
    d.box.remove();
    clearSel();
    const text = dragText(S, d.p, d.b);
    if (!text) return;
    d.p.words.forEach(o => {
      if (!centerIn(o.b, d.b)) return;
      const m = document.createElement('div');
      m.className = 'wsel';
      m.style.cssText = box(o.b);
      d.w.appendChild(m);
    });
    copyText(text);
    return;
  }
  const t = hitAt(d.w, e, 'el');
  if (t) selectId(t.dataset.id, false);
}

function poll() {
  const el = document.createElement('script');
  el.src = 'state.js?t=' + Date.now();
  el.onload = () => { el.remove(); onState(window.__previewState); };
  el.onerror = () => { el.remove(); };
  document.body.appendChild(el);
}

function start() {
  $('zoombtn').onclick = () => {
    document.body.classList.toggle('zoom');
    setText('zoombtn', document.body.classList.contains('zoom') ? '작게 보기' : '크게 보기');
  };
  $('listbtn').onclick = () => document.body.classList.toggle('panel');
  $('pclose').onclick = () => document.body.classList.remove('panel');
  $('recopy').onclick = () => { if (lastText) copyText(lastText); };
  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
  poll();
  setInterval(poll, POLL_MS);
  setInterval(() => { if (S && S.status_since) showNow(); }, 1000);
}

if (typeof document !== 'undefined') start();
