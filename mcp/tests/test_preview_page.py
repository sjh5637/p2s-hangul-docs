"""미리보기 화면(preview_static)·도구(tools_preview)·한글 확인 훅 시험."""

import asyncio
import html
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import JOB_NAME, edge_dump_dom, tool_names
from p2s_mcp import preview, tools_verify
from p2s_mcp.preview import ensure_page, preview_dir, publish, set_status
from p2s_mcp.server import build_server
from p2s_mcp.tools_preview import preview_open, preview_status
from p2s_mcp.tools_verify import hangul_verify
from test_tools_verify import fake_kit  # noqa: F401  가짜 키트(한글 없이 hangul_verify를 돌린다)

STATIC = Path(preview.__file__).parent / "preview_static"
NO_PAGES = "아직 확인한 판이 없어요"


def _state(job: str = "01") -> dict:
    return json.loads((preview_dir(job) / "state.json").read_text(encoding="utf-8"))


def _node() -> str:
    """node 실행 파일. Node.js는 선택 설치라 없으면 그 시험을 건너뛴다."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js가 없어 자바스크립트 시험은 건너뛰어요(선택 설치)")
    return node


def _node_eval(state: dict, expr: str, tmp: Path):
    """app.js를 문서 없이(node) 읽고 expr을 돌린 값을 돌려준다. expr 안에서 S는 state, P는 쪽 목록."""
    data = tmp / "state.json"
    data.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    code = tmp / "expr.js"
    code.write_text(expr, encoding="utf-8")
    script = tmp / "eval.js"
    script.write_text(
        "const fs = require('fs'), vm = require('vm');\n"
        "const read = i => fs.readFileSync(process.argv[i], 'utf8');\n"
        "const ctx = vm.createContext({console});\n"
        "vm.runInContext(read(2), ctx);\n"
        "const state = JSON.parse(read(3));\n"
        "const fn = vm.runInContext('(function (S, P) { return ' + read(4) + '; })', ctx);\n"
        "process.stdout.write(JSON.stringify(fn(state, state.pages)));\n",
        encoding="utf-8")
    run = subprocess.run([_node(), str(script), str(STATIC / "app.js"), str(data), str(code)],
                         capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
    assert run.returncode == 0, run.stderr.decode("utf-8", errors="replace")
    return json.loads(run.stdout.decode("utf-8"))


def test_node_tests_skip_without_node(monkeypatch):
    """Node.js는 선택 설치다. 없는 PC에서는 자바스크립트 시험을 실패 대신 건너뛴다."""
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(pytest.skip.Exception, match="Node.js"):
        _node()


# ---- 계획서의 시험 ----

def test_js_syntax():
    assert subprocess.run([_node(), "--check", str(STATIC / "app.js")]).returncode == 0


def test_copy_formats_in_js():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for s in ["끌어 고른 곳", "표 첫 줄:", "전체 (", "옆 글:", "요약: 표"]:
        assert s in js


def test_preview_open_prepares_files(kit_tmp, sample_pdf, monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(p))
    r = preview_open("01")
    assert (preview_dir("01") / "index.html").exists() and (preview_dir("01") / "app.js").exists()
    assert r["ok"] and opened == [str(preview_dir("01") / "index.html")]


@pytest.mark.browser
def test_page_renders_headless(kit_tmp, sample_pdf):
    publish("01", sample_pdf, None, "v1", "시험")
    console = []
    dom = edge_dump_dom(preview_dir("01") / "index.html", console)
    assert dom.count("<figure") == 2 and 'class="el cell"' in dom and 'id="panel"' in dom
    assert console == []


@pytest.mark.hangul
def test_verify_updates_preview(kit_tmp, sample_hwpx):
    f = kit_tmp.job / "결과" / "20261128_시험_v1.hwpx"
    shutil.copy(sample_hwpx, f)
    hangul_verify(str(f))
    st = json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))
    assert st["label"] == "v1" and st["status"].startswith("확인 끝")


# ---- 더한 시험: 화면 ----

def test_js_never_pulls_window_or_uses_network():
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    for bad in ["fetch(", "window.open", ".focus(", "XMLHttpRequest", "http://", "https://"]:
        assert bad not in js, bad
    for es2018_plus in ["?.", "??"]:  # ES2017까지만 쓴다
        assert es2018_plus not in js, es2018_plus
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert '<script src="app.js"></script>' in html and "http" not in html


def test_copy_texts_follow_brief(kit_tmp, sample_pdf, sample_hwpx, tmp_path):
    st = publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    p2 = st["pages"][1]
    cell = next(i for i, c in enumerate(p2["cells"]) if c["r"] == 2 and c["c"] == 3)
    texts = _node_eval(st, f"""[
        refFor(S, P[1], 'cell', P[1].cells[{cell}]),
        refFor(S, P[1], 'table', P[1].tables[0]),
        refFor(S, P[0], 'line', P[0].lines[0]),
        refFor(S, P[0], 'pic', {{b: [0, 0, .1, .1], w: 12, h: 10, top: 25, left: 20, near: '옆에 있는 글'}}),
        dragText(S, P[1], [0.1, 0.13, 0.8, 0.3]),
        dragText(S, P[1], [0, 0, 1, 1]),
        dragText(S, P[1], [0.9, 0.9, 0.95, 0.95]),
    ]""", tmp_path)
    cell_t, table_t, line_t, pic_t, drag_t, big_t, nothing = texts
    first = "[미리보기 v1 · 시험]\n"
    assert cell_t == first + '2쪽 표1 2줄 3칸(칸13)  (표 첫 줄: 칸11 | 칸12 | 칸13)\n칸 글: "칸23"'
    assert table_t == first + "2쪽 표1 전체 (3줄)  (표 첫 줄: 칸11 | 칸12 | 칸13)"
    assert line_t == first + '1쪽 글 줄 (위에서 ' + str(st["pages"][0]["lines"][0]["top"]) + 'mm)\n글: "첫 쪽 첫 줄입니다."'
    assert pic_t == first + ('1쪽 그림 (가로 12mm × 세로 10mm, 위에서 25mm · 왼쪽에서 20mm)\n'
                             '옆 글: "옆에 있는 글"')
    head, where, body = drag_t.split("\n", 2)
    assert p2["w_mm"] == 209.9 and p2["h_mm"] == 297.0
    assert head == first.strip() and where == "2쪽 끌어 고른 곳 (위에서 39~89mm, 표1 1~3줄 1~3칸(칸11, 칸12, 칸13))"
    assert body.startswith("글:\n") and body.index("칸11") < body.index("칸21") < body.index("칸33")
    assert "요약: 표 1개(첫 줄 표1: 칸11 | 칸12 | 칸13), 글 줄 1개, 그림 0개" in big_t
    assert "칸22" not in big_t.split("\n", 2)[2]  # 넓게 고르면 글 대신 요약
    assert nothing is None


def test_copy_texts_without_doc_number_and_column_range(kit_tmp, sample_pdf, tmp_path):
    st = publish("01", sample_pdf, None, "v1", "시험")  # hwpx가 없으면 문서 전체 표 번호가 없다
    cell = next(i for i, c in enumerate(st["pages"][1]["cells"]) if c["r"] == 3 and c["c"] == 2)
    b = st["pages"][1]["cells"][cell]["b"]
    d = 0.005  # 칸 안쪽만 끈다
    one, cell_t = _node_eval(st, f"""[
        dragText(S, P[1], [{b[0] + d}, {b[1] + d}, {b[2] - d}, {b[3] - d}]),
        refFor(S, P[1], 'cell', P[1].cells[{cell}]),
    ]""", tmp_path)
    assert "표1(쪽 안 순서) 3줄 2칸(칸12)" in one
    assert cell_t.split("\n")[1].startswith("2쪽 표1(쪽 안 순서) 3줄 2칸(칸12)")


def test_drag_text_is_capped_and_sorted(tmp_path):
    words = [{"b": [0.1, 0.1 + i * 0.004, 0.2, 0.103 + i * 0.004], "x": f"낱말{i:03d}", "k": f"0.{i}"}
             for i in range(200)]
    st = {"seq": 1, "pub_seq": 1, "label": "v2", "title": "긴 글", "marks": [""],
          "pages": [{"no": 1, "src": "s001/p1.png", "room_mm": 3.0, "tables": [], "cells": [], "lines": [],
                     "words": words, "imgs": []}]}
    text = _node_eval(st, "dragText(S, P[0], [0.05, 0.05, 0.5, 0.95])", tmp_path)
    body = text.split("\n", 3)[3]
    assert body.startswith("낱말000\n낱말001\n") and body.endswith("…") and len(body) == 601


def test_zoom_math(tmp_path):
    """배율 100% = 실제 종이 크기(96dpi). 맞춤·배율 칸·Ctrl+휠 계산은 단계 없이 아무 값이나 된다."""
    r = _node_eval({"seq": 1, "pages": []}, """[
        Math.round(pctToPx(100, 210)), Math.round(pxToPct(pctToPx(137, 210), 210)), clampPct(5), clampPct(900),
        Math.round(fitHeightPx(891, 210, 297)), fitWidthPx(1000), fitWidthPx(-5),
        parsePct('150%'), parsePct(' 87.5 '), parsePct('87,5'), parsePct('abc'), parsePct(null),
        wheelFactor(-100, 0) > 1, wheelFactor(100, 0) < 1, Math.round(wheelFactor(-100, 0) * wheelFactor(100, 0) * 1000),
        wheelFactor(-3, 1) > 1,
    ]""", tmp_path)
    assert r == [794, 137, 20, 600, 630, 1000, 50, 150, 87.5, 87.5, None, None, True, True, 1000, True]


ZOOM_HARNESS = """<script>
// 시험용: 가로 맞춤·세로 맞춤·배율 칸·Ctrl+휠·+ 버튼을 차례로 눌러 쪽 그림 크기를 #result에 적는다
setTimeout(() => {
  const img = () => document.querySelector('.wrap img').getBoundingClientRect();
  const z = document.getElementById('zpct'), out = {};
  out.autoPct = z.value;
  document.getElementById('fitw').click();
  out.fitw = [Math.round(img().width), Math.round(availWidth()), document.getElementById('fitw').className];
  document.getElementById('fith').click();
  out.fith = [Math.round(img().height), Math.round(availHeight()), Math.round(img().top - headerBottom()),
              document.getElementById('fith').className, document.getElementById('fitw').className];
  z.value = '200';
  z.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}));
  out.typed = [Math.round(img().width), Math.round(pctToPx(200, firstPage().w_mm)), z.value,
               document.getElementById('fith').className];
  const before = img().width;
  const wheel = new WheelEvent('wheel', {deltaY: -100, ctrlKey: true, clientX: 200, clientY: 300, cancelable: true});
  window.dispatchEvent(wheel);
  out.wheel = [img().width > before, wheel.defaultPrevented];
  const w2 = img().width;
  window.dispatchEvent(new WheelEvent('wheel', {deltaY: 100, cancelable: true}));  // Ctrl 없는 휠은 확대하지 않는다
  out.plainWheel = img().width === w2;
  document.getElementById('zin').click();
  out.plus = Math.round(img().width / w2 * 100);
  const sel = document.querySelector('.el.cell').getBoundingClientRect(), pic = img();
  out.cellInside = sel.left >= pic.left && sel.right <= pic.right;  // 고르기 칸이 그림과 함께 커진다
  const r = document.createElement('pre'); r.id = 'result'; r.textContent = JSON.stringify(out);
  document.body.appendChild(r);
}, 1500);
</script>
</body>"""


@pytest.mark.browser
def test_zoom_fit_and_free_in_browser(kit_tmp, sample_pdf, sample_hwpx):
    publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    page = preview_dir("01") / "index.html"
    harness = page.with_name("harness.html")
    harness.write_text(page.read_text(encoding="utf-8").replace("</body>", ZOOM_HARNESS), encoding="utf-8")
    console = []
    dom = edge_dump_dom(harness, console)
    m = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert m, (console, dom[-1500:])
    r = json.loads(html.unescape(m.group(1)))
    assert r["autoPct"].endswith("%")
    w, avail, cls = r["fitw"]
    assert abs(w - avail) <= 1 and cls == "on"
    h, avail_h, gap, fith_cls, fitw_cls = r["fith"]
    assert abs(h - avail_h) <= 1 and 0 <= gap <= 30 and fith_cls == "on" and fitw_cls == ""
    tw, want, label, fith_after = r["typed"]
    assert abs(tw - want) <= 1 and label == "200%" and fith_after == ""
    assert r["wheel"] == [True, True] and r["plainWheel"] is True
    assert r["plus"] == 120 and r["cellInside"] is True
    assert console == []


def test_elapsed_text(tmp_path):
    st = {"seq": 1, "pages": []}
    assert _node_eval(st, "[elapsedText(0, 5400), elapsedText(0, 80000), elapsedText(1000, 0)]",
                      tmp_path) == ["(5초째)", "(1분 20초째)", "(0초째)"]


@pytest.mark.browser
def test_status_only_page_headless(kit_tmp):
    set_status("01", "한글로 열어 확인 중", note="2쪽 표 고친 판", timer=True)
    console = []
    dom = edge_dump_dom(ensure_page("01"), console)
    assert "<figure" not in dom and NO_PAGES in dom
    assert "한글로 열어 확인 중" in dom and "초째)" in dom and "2쪽 표 고친 판" in dom
    assert console == []


@pytest.mark.browser
def test_page_shows_room_marks_and_header(kit_tmp, sample_pdf, sample_hwpx, tmp_path):
    from conftest import edited_copy_of
    publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    publish("01", edited_copy_of(sample_pdf, page=2, tmp=tmp_path), sample_hwpx, "v2", "시험")
    set_status("01", "확인 끝 — v2 · 쪽수 2")
    console = []
    dom = edge_dump_dom(preview_dir("01") / "index.html", console)
    assert dom.count("<figure") == 2 and 'class="changed"' in dom and "바뀐 쪽: 2쪽" in dom
    assert re.search(r"남은 곳 -?\d+\.\d mm", dom) and "확인 끝 — v2 · 쪽수 2" in dom and NO_PAGES not in dom
    assert console == []


HARNESS = """<script>
// 시험용: 그려진 쪽에서 누르기·끌기·두 번 누르기·요소 목록 누르기를 흉내 내고 클립보드에 간 글을 #result에 적는다.
// 헤드리스 Edge의 클립보드는 실제 시간으로 늦게 답하므로 navigator.clipboard를 바꿔 끼운다.
const copied = [];
let refuse = false;
Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {
  writeText: t => refuse ? Promise.reject(new Error('막힘')) : (copied.push(t), Promise.resolve())}});
const at = (el, dx, dy) => { el.scrollIntoView({block: 'center'}); const r = el.getBoundingClientRect();
  return {x: r.left + r.width * dx, y: r.top + r.height * dy}; };
const ev = (target, type, p) => target.dispatchEvent(new MouseEvent(type, {bubbles: true, button: 0,
  clientX: p.x, clientY: p.y}));
const steps = [
  () => { const cell = document.querySelector('.el.cell'), c = at(cell, .5, .5);
          ev(cell.parentElement, 'mousedown', c); ev(cell.parentElement, 'mouseup', c); },
  () => { const t = document.querySelector('.tbl'), a = at(t, .01, .01), b = at(t, .99, .99);
          ev(t.parentElement, 'mousedown', a); ev(window, 'mousemove', b); ev(window, 'mouseup', b); },
  () => { const cell = document.querySelector('.el.cell'); ev(cell.parentElement, 'dblclick', at(cell, .5, .5)); },
  () => { document.querySelectorAll('#ptabs button')[1].click();  // 요소 목록 2쪽
          document.querySelector('#plist .it.sub').click(); },
  () => { refuse = true; document.execCommand = () => false; document.getElementById('recopy').click(); },
];
const run = i => {
  if (i === steps.length) {
    const r = document.createElement('pre'); r.id = 'result';
    r.textContent = JSON.stringify({copied: copied, head: document.getElementById('trayhead').textContent,
                                    tray: document.getElementById('traytext').textContent});
    document.body.appendChild(r);
    return;
  }
  steps[i](); setTimeout(() => run(i + 1), 200);
};
setTimeout(() => run(0), 1500);
</script>
</body>"""


@pytest.mark.browser
def test_click_drag_double_click_and_list_copy_in_browser(kit_tmp, sample_pdf, sample_hwpx):
    publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    page = preview_dir("01") / "index.html"
    harness = page.with_name("harness.html")
    harness.write_text(page.read_text(encoding="utf-8").replace("</body>", HARNESS), encoding="utf-8")
    console = []
    dom = edge_dump_dom(harness, console)
    m = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert m, (console, dom[-1500:])
    result = json.loads(html.unescape(m.group(1)))
    click, dragged, double, listed = result["copied"]
    first = "[미리보기 v1 · 시험]\n"
    assert click == first + '2쪽 표1 1줄 1칸(칸11)  (표 첫 줄: 칸11 | 칸12 | 칸13)\n칸 글: "칸11"'
    assert dragged.startswith(first + "2쪽 끌어 고른 곳 (위에서 ")
    assert "표1 1~3줄 1~3칸(칸11, 칸12, 칸13))\n글:\n칸11 | 칸12 | 칸13\n칸21 | 칸22 | 칸23\n칸31" in dragged
    assert double == first + "2쪽 표1 전체 (3줄)  (표 첫 줄: 칸11 | 칸12 | 칸13)"
    assert listed == click  # 요소 목록의 첫 칸 = 같은 칸
    # 클립보드도 execCommand도 막히면 띠에 글을 보여 주고 직접 골라 복사하라고 한다
    assert "직접 골라 복사해 주세요" in result["head"] and result["tray"] == listed
    assert console == []


CLOSE_HARNESS = """<script>
// 시험용: 칸을 누르고·영역을 끈 뒤 띠의 X를 눌러 띠가 꺼지고 고른 표시가 지워지는지 #result에 적는다
Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: () => Promise.resolve()}});
const at = (el, dx, dy) => { el.scrollIntoView({block: 'center'}); const r = el.getBoundingClientRect();
  return {x: r.left + r.width * dx, y: r.top + r.height * dy}; };
const ev = (target, type, p) => target.dispatchEvent(new MouseEvent(type, {bubbles: true, button: 0,
  clientX: p.x, clientY: p.y}));
const look = () => ({tray: getComputedStyle(document.getElementById('tray')).display,
                     sel: document.querySelectorAll('.sel').length, wsel: document.querySelectorAll('.wsel').length});
const out = {};
const steps = [
  () => { const cell = document.querySelector('.el.cell'), c = at(cell, .5, .5);
          ev(cell.parentElement, 'mousedown', c); ev(cell.parentElement, 'mouseup', c); },
  () => { out.clicked = look(); document.getElementById('trayclose').click(); },
  () => { out.closed1 = look();
          const t = document.querySelector('.tbl'), a = at(t, .01, .01), b = at(t, .99, .99);
          ev(t.parentElement, 'mousedown', a); ev(window, 'mousemove', b); ev(window, 'mouseup', b); },
  () => { out.dragged = look(); document.getElementById('trayclose').click(); },
  () => { out.closed2 = look(); },
];
const run = i => {
  if (i === steps.length) {
    const r = document.createElement('pre'); r.id = 'result'; r.textContent = JSON.stringify(out);
    document.body.appendChild(r);
    return;
  }
  steps[i](); setTimeout(() => run(i + 1), 200);
};
setTimeout(() => run(0), 1500);
</script>
</body>"""


@pytest.mark.browser
def test_tray_close_button_hides_tray_and_clears_selection_in_browser(kit_tmp, sample_pdf, sample_hwpx):
    publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    page = preview_dir("01") / "index.html"
    harness = page.with_name("harness.html")
    harness.write_text(page.read_text(encoding="utf-8").replace("</body>", CLOSE_HARNESS), encoding="utf-8")
    console = []
    dom = edge_dump_dom(harness, console)
    m = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert m, (console, dom[-1500:])
    r = json.loads(html.unescape(m.group(1)))
    assert r["clicked"]["tray"] == "block" and r["clicked"]["sel"] == 1
    assert r["closed1"] == {"tray": "none", "sel": 0, "wsel": 0}
    assert r["dragged"]["tray"] == "block" and r["dragged"]["wsel"] > 0
    assert r["closed2"] == {"tray": "none", "sel": 0, "wsel": 0}
    assert console == []


UPDATE_HARNESS = """<script>
// 시험용: 지금 하는 일만 바뀐 상태와 새 판 상태를 차례로 넣어 보고 화면이 어떻게 바뀌는지 #result에 적는다
setTimeout(() => {
  const fig = document.querySelector('figure'), cell = document.querySelector('.el.cell');
  cell.classList.add('sel');
  const y0 = window.scrollY;
  onState(Object.assign({}, S, {seq: S.seq + 1, status: '바뀐 일', note: '둘째 줄', status_since: Date.now() - 65000}));
  const same = {kept: document.querySelector('figure') === fig, sel: cell.classList.contains('sel'),
                status: document.getElementById('status').textContent,
                elapsed: document.getElementById('elapsed').textContent,
                note: document.getElementById('note').textContent, y: window.scrollY === y0};
  onState(Object.assign({}, S, {seq: S.seq + 1, pub_seq: S.pub_seq + 1, label: 'v9'}));
  const fresh = {kept: document.querySelector('figure') === fig, ver: document.getElementById('ver').textContent,
                 flash: document.getElementById('flash').className};
  const r = document.createElement('pre'); r.id = 'result'; r.textContent = JSON.stringify({same: same, fresh: fresh});
  document.body.appendChild(r);
}, 1500);
</script>
</body>"""


@pytest.mark.browser
def test_status_only_change_keeps_pages_and_new_version_redraws(kit_tmp, sample_pdf):
    publish("01", sample_pdf, None, "v1", "시험")
    page = preview_dir("01") / "index.html"
    harness = page.with_name("harness.html")
    harness.write_text(page.read_text(encoding="utf-8").replace("</body>", UPDATE_HARNESS), encoding="utf-8")
    console = []
    dom = edge_dump_dom(harness, console)
    m = re.search(r'<pre id="result">(.*?)</pre>', dom, re.S)
    assert m, (console, dom[-1500:])
    r = json.loads(html.unescape(m.group(1)))
    assert r["same"] == {"kept": True, "sel": True, "status": "바뀐 일", "elapsed": "(1분 5초째)",
                         "note": "둘째 줄", "y": True}
    assert r["fresh"] == {"kept": False, "ver": "v9", "flash": "on"}
    assert console == []


# ---- 더한 시험: 도구 ----

def test_preview_open_writes_waiting_state_once(kit_tmp, monkeypatch):
    monkeypatch.setattr(os, "startfile", lambda p: None)
    preview_open("1")
    assert _state()["status"] == "대기 중" and (preview_dir("01") / "state.js").is_file()
    set_status("01", "새 판 만드는 중")
    preview_open("01")  # 이미 상태가 있으면 그대로 둔다
    assert _state()["status"] == "새 판 만드는 중"


def test_preview_open_resets_stale_timer(kit_tmp, monkeypatch):
    """확인 중에 세션이 끊기면 끝 훅이 돌지 않아 "확인 중 (N분째)"가 멈추지 않는다. 한글 확인은 길어야 420초이므로
    600초보다 오래된 시계는 미리보기를 켤 때 "대기 중"으로 되돌린다. 아직 도는 시계는 그대로 둔다."""
    monkeypatch.setattr(os, "startfile", lambda p: None)
    set_status("01", "한글로 열어 확인 중", note="2쪽 표 고친 판", timer=True)
    st = _state()
    preview._write_state(preview_dir("01"), {**st, "status_since": st["status_since"] - 601_000})
    r = preview_open("01")
    st = _state()
    assert r["ok"] and st["status"] == "대기 중" and st["status_since"] is None and st["note"] == "2쪽 표 고친 판"
    assert "대기 중" in r["summary"]
    set_status("01", "한글로 열어 확인 중", timer=True)
    st = _state()
    preview._write_state(preview_dir("01"), {**st, "status_since": st["status_since"] - 300_000})
    r = preview_open("01")
    assert _state()["status"] == "한글로 열어 확인 중" and _state()["status_since"] and "대기 중" not in r["summary"]


def test_preview_open_unknown_job_is_polite(kit_tmp, monkeypatch):
    monkeypatch.setattr(os, "startfile", lambda p: pytest.fail("열면 안 돼요"))
    r = preview_open("99")
    assert r["ok"] is False and "작업" in r["summary"]


def test_preview_status_sets_lines(kit_tmp):
    r = preview_status("01", "2쪽 '추진 일정' 표 고치는 중", "선생님 확인 기다리는 중")
    st = _state()
    assert r["ok"] and st["status"] == "2쪽 '추진 일정' 표 고치는 중" and st["note"] == "선생님 확인 기다리는 중"
    assert st["status_since"] is None and st["pages"] == []
    preview_status("01", "다른 일")
    assert _state()["note"] == "선생님 확인 기다리는 중"  # note를 주지 않으면 그대로
    preview_status("01", "또 다른 일", "")
    assert _state()["note"] == ""
    assert preview_status("01", "  ")["ok"] is False


def test_server_registers_preview_tools():
    server = build_server()
    assert {"preview_open", "preview_status"} <= tool_names(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert "켜 달라고 할 때만" in tools["preview_open"].description


# ---- 더한 시험: 한글 확인 훅 ----

def test_hooks_start_and_success(kit_tmp, sample_pdf, sample_hwpx):
    f = kit_tmp.job / "결과" / "20261128_계획서_v3.hwpx"
    shutil.copy(sample_hwpx, f)
    set_status("01", "새 판 만드는 중", note="2쪽 표 고친 판")
    tools_verify.on_verify_start(JOB_NAME, f)
    st = _state()
    assert st["status"] == "한글로 열어 확인 중" and st["status_since"] and st["note"] == "2쪽 표 고친 판"
    tools_verify.on_verify_done(JOB_NAME, f, {"ok": True, "pdf": str(sample_pdf), "pages": 2})
    st = _state()
    assert st["label"] == "v3" and st["title"] == "시험 작업·가" and st["pub_seq"] == 1
    assert st["status"] == "확인 끝 — v3 · 쪽수 2" and st["status_since"] is None
    assert st["note"] == "2쪽 표 고친 판" and st["pages"][0]["room_mm"] is not None


def test_hook_failure_status(kit_tmp, sample_hwpx):
    f = kit_tmp.job / "결과" / "20261128_계획서_v3.hwpx"
    shutil.copy(sample_hwpx, f)
    tools_verify.on_verify_start(JOB_NAME, f)
    tools_verify.on_verify_done(JOB_NAME, f, {"ok": False, "summary": "⚠ 한글 확인에 실패했어요(COM_FAILED): 못 엶"})
    st = _state()
    assert st["status"] == "실패 — 한글 확인에 실패했어요(COM_FAILED): 못 엶" and st["status_since"] is None
    assert "pub_seq" not in st or not st["pub_seq"]


def test_hook_publish_error_sets_failure_and_warns(kit_tmp, sample_hwpx, tmp_path):
    f = kit_tmp.job / "결과" / "20261128_계획서_v3.hwpx"
    shutil.copy(sample_hwpx, f)
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    tools_verify.on_verify_start(JOB_NAME, f)
    with pytest.raises(Exception):
        tools_verify.on_verify_done(JOB_NAME, f, {"ok": True, "pdf": str(bad), "pages": 2})
    assert _state()["status"].startswith("실패 — ") and _state()["status_since"] is None


def test_hangul_verify_updates_preview_with_fake_hangul(fake_kit, kit_tmp, sample_hwpx):  # noqa: F811
    f = kit_tmp.job / "결과" / "20261128_시험_v1.hwpx"
    shutil.copy(sample_hwpx, f)
    r = hangul_verify(str(f))
    st = _state()
    assert r["ok"] and not r["warnings"]
    assert st["label"] == "v1" and st["status"] == "확인 끝 — v1 · 쪽수 2" and len(st["pages"]) == 2
    assert (preview_dir("01") / "index.html").is_file() and (preview_dir("01") / "app.js").is_file()
    hangul_verify(str(sample_hwpx))  # 작업 밖 파일은 미리보기를 바꾸지 않는다
    assert _state()["seq"] == st["seq"]


def test_hangul_verify_failure_shows_in_preview(fake_kit, kit_tmp, sample_hwpx, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_HWP", "left")
    f = kit_tmp.job / "결과" / "20261128_시험_v1.hwpx"
    shutil.copy(sample_hwpx, f)
    r = hangul_verify(str(f))
    assert r["ok"] is False and _state()["status"].startswith("실패 — 한글 확인에 실패했어요")
