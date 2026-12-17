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

// ---- 확대 계산(문서 없이 돈다) ----
// 배율 100% = 실제 종이 크기(화면 96dpi 기준). 단계 없이 아무 배율이나 된다

const Z_MIN = 20, Z_MAX = 600;  // %
const PX_PER_MM = 96 / 25.4;

function clampPct(v) { return Math.min(Z_MAX, Math.max(Z_MIN, v)); }

function pctToPx(pct, wmm) { return (wmm || 210) * PX_PER_MM * pct / 100; }

function pxToPct(px, wmm) { return px / ((wmm || 210) * PX_PER_MM) * 100; }

// 가로 맞춤: 쪽 그림이 쓸 수 있는 너비 전부. 세로 맞춤: 쪽 하나가 화면 높이에 다 들어가는 너비
function fitWidthPx(availW) { return Math.max(50, availW); }

function fitHeightPx(availH, wmm, hmm) { return Math.max(50, availH * (wmm || 210) / (hmm || 297)); }

// 배율 칸에 적은 글("150%", " 87.5 ")을 숫자로. 숫자가 없으면 null
function parsePct(s) {
  const m = String(s == null ? '' : s).replace(',', '.').match(/\d+(\.\d+)?/);
  return m ? clampPct(parseFloat(m[0])) : null;
}

// Ctrl+휠 한 번에 곱할 값. 마우스 휠 한 칸(100)이면 약 1.16배, 터치패드는 작은 값이 자주 와서 부드럽게 바뀐다
function wheelFactor(deltaY, deltaMode) {
  const d = deltaMode === 1 ? deltaY * 33 : deltaMode === 2 ? deltaY * 400 : deltaY;
  return Math.exp(-d * 0.0015);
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

// ---- 확대 ----
// Z.mode: auto(처음 모양, 두 쪽씩) · width(가로 맞춤) · height(세로 맞춤) · free(배율 Z.pct)
// 맞춤은 창 크기가 바뀌거나 요소 목록을 여닫으면 다시 맞춘다. 고른 칸·끌기는 비율로 그려져 있어 배율과 상관없다

const FIG_EXTRA = 16;   // figure 안쪽 여백 6px×2 + 테두리 2px×2
const ZOOM_KEY = 'p2s-preview-zoom';
let Z = { mode: 'auto', pct: null };

function firstPage() { return S && S.pages && S.pages[0] ? S.pages[0] : { w_mm: 210, h_mm: 297 }; }

function headerBottom() { return document.querySelector('header').getBoundingClientRect().bottom; }

function availWidth() {
  const cs = getComputedStyle($('pages'));
  return document.documentElement.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight) - FIG_EXTRA;
}

function availHeight() {
  const cap = document.querySelector('figcaption');
  const capH = cap ? cap.getBoundingClientRect().height : 22;
  return window.innerHeight - document.querySelector('header').getBoundingClientRect().height
    - 16 - 12 - FIG_EXTRA - capH;  // main 위 여백 16, 아래 숨 12
}

function imgPx() {
  const im = document.querySelector('.wrap img');
  const w = im ? im.getBoundingClientRect().width : 0;
  return w > 0 ? w : null;
}

function currentPct() {
  if (Z.mode === 'free') return Z.pct;
  const w = imgPx();
  return w ? pxToPct(w, firstPage().w_mm) : 80;
}

function viewCenter() {
  const h = headerBottom();
  return { x: document.documentElement.clientWidth / 2, y: (h + window.innerHeight) / 2 };
}

// 확대 전후로 같은 자리가 화면의 같은 곳에 남게: 그 점이 든 쪽(없으면 가장 가까운 쪽)과 쪽 안 비율을 기억한다
function anchorOf(pt) {
  let w = null, best = Infinity;
  document.querySelectorAll('.wrap').forEach(x => {
    const r = x.getBoundingClientRect();
    const d = Math.hypot(Math.max(r.left - pt.x, 0, pt.x - r.right), Math.max(r.top - pt.y, 0, pt.y - r.bottom));
    if (d < best) { best = d; w = x; }
  });
  if (!w) return null;
  const r = w.getBoundingClientRect();
  return { w: w, pt: pt, fx: (pt.x - r.left) / r.width, fy: (pt.y - r.top) / r.height };
}

function restoreAnchor(a) {
  const r = a.w.getBoundingClientRect();
  window.scrollBy(r.left + a.fx * r.width - a.pt.x, r.top + a.fy * r.height - a.pt.y);
}

function saveZoom() {
  try { localStorage.setItem(ZOOM_KEY, JSON.stringify(Z)); } catch (e) { /* 저장이 막혀도 화면은 그대로 */ }
}

function loadZoom() {
  try {
    const z = JSON.parse(localStorage.getItem(ZOOM_KEY) || 'null');
    if (z && ['auto', 'width', 'height', 'free'].indexOf(z.mode) >= 0) {
      Z = { mode: z.mode, pct: z.mode === 'free' ? clampPct(Number(z.pct) || 100) : null };
    }
  } catch (e) { /* 처음 모양으로 */ }
}

function showZoom() {
  const z = $('zpct');
  if (document.activeElement !== z) {
    const w = imgPx();
    const pct = Z.mode === 'free' ? Z.pct : (w ? pxToPct(w, firstPage().w_mm) : null);
    z.value = pct == null ? '' : Math.round(pct) + '%';
  }
  $('fitw').classList.toggle('on', Z.mode === 'width');
  $('fith').classList.toggle('on', Z.mode === 'height');
}

function applyZoom(anchor) {
  const p = firstPage();
  let px = null;
  if (Z.mode === 'width') px = fitWidthPx(availWidth());
  else if (Z.mode === 'height') px = fitHeightPx(availHeight(), p.w_mm, p.h_mm);
  else if (Z.mode === 'free') px = pctToPx(Z.pct, p.w_mm);
  const keep = anchor ? anchorOf(anchor) : null;
  document.body.classList.toggle('zauto', Z.mode === 'auto');
  if (px == null) document.body.style.removeProperty('--fw');
  else document.body.style.setProperty('--fw', Math.round(px + FIG_EXTRA) + 'px');
  if (keep) restoreAnchor(keep);
  showZoom();
  saveZoom();
}

function setZoom(mode, pct, anchor) {
  Z = { mode: mode, pct: mode === 'free' ? clampPct(pct) : null };
  applyZoom(anchor || viewCenter());
}

// 세로 맞춤 뒤에는 보던 쪽의 위 끝을 머리띠 바로 아래로 올려 한 쪽이 통째로 보이게 한다
function fitHeight() {
  const a = anchorOf(viewCenter());
  setZoom('height');
  if (a) window.scrollBy(0, a.w.closest('figure').getBoundingClientRect().top - headerBottom() - 8);
}

function refit() { if (Z.mode === 'width' || Z.mode === 'height') applyZoom(viewCenter()); }

function onWheel(e) {
  if (!e.ctrlKey) return;  // Ctrl 없는 휠은 평소처럼 쪽을 넘긴다
  e.preventDefault();       // 브라우저 전체 확대 대신 쪽만 확대
  setZoom('free', currentPct() * wheelFactor(e.deltaY, e.deltaMode), { x: e.clientX, y: e.clientY });
}

function onKey(e) {
  if (!(e.ctrlKey || e.metaKey)) return;
  if (e.key === '+' || e.key === '=') setZoom('free', currentPct() * 1.2);
  else if (e.key === '-') setZoom('free', currentPct() / 1.2);
  else if (e.key === '0') setZoom('free', 100);
  else return;
  e.preventDefault();
}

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

function closeTray() {
  $('tray').style.display = 'none';
  clearSel();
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
  const release = () => { main.style.minHeight = ''; showZoom(); };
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
    applyZoom(null);  // 새 판의 쪽 크기로 배율을 다시 잡는다(보던 자리는 renderPages가 지킨다)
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
  loadZoom();
  applyZoom(null);
  $('fitw').onclick = () => setZoom('width');
  $('fith').onclick = fitHeight;
  $('zin').onclick = () => setZoom('free', currentPct() * 1.2);
  $('zout').onclick = () => setZoom('free', currentPct() / 1.2);
  $('zpct').addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    const v = parsePct($('zpct').value);
    $('zpct').blur();
    if (v != null) setZoom('free', v);
    else showZoom();
  });
  $('zpct').addEventListener('blur', showZoom);
  $('zpct').addEventListener('focus', () => $('zpct').select());
  window.addEventListener('wheel', onWheel, { passive: false });
  window.addEventListener('keydown', onKey);
  window.addEventListener('resize', refit);
  $('listbtn').onclick = () => { document.body.classList.toggle('panel'); refit(); };
  $('pclose').onclick = () => { document.body.classList.remove('panel'); refit(); };
  $('recopy').onclick = () => { if (lastText) copyText(lastText); };
  $('trayclose').onclick = closeTray;
  window.addEventListener('mousemove', onMove);
  window.addEventListener('mouseup', onUp);
  poll();
  setInterval(poll, POLL_MS);
  setInterval(() => { if (S && S.status_since) showNow(); }, 1000);
}

if (typeof document !== 'undefined') start();
