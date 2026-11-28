import json
import time

import pytest
from pathlib import Path

from conftest import edited_copy_of
from p2s_mcp import preview
from p2s_mcp.preview import ensure_page, label_of, preview_dir, publish, set_status


def test_publish_marks_changed_page(kit_tmp, sample_pdf, tmp_path):
    publish("01", sample_pdf, None, "v1", "시험")
    st = publish("01", edited_copy_of(sample_pdf, page=2, tmp=tmp_path), None, "v2", "시험")
    assert st["marks"] == ["", "changed"] and st["prev_label"] == "v1"
    assert st["prev_count"] == 2 and st["pub_seq"] == 2 and st["title"] == "시험"


def test_first_publish_no_marks_and_js_file(kit_tmp, sample_pdf):
    st = publish("01", sample_pdf, None, "v1", "시험")
    assert st["marks"] == ["", ""] and st["prev_label"] is None
    assert st["pages"][0]["src"] == "s001/p1.png" and st["pages"][0]["room_mm"] is None
    d = preview_dir("01")
    assert (d / "s001" / "p2.png").is_file()
    js = (d / "state.js").read_text(encoding="utf-8")
    assert js.startswith("window.__previewState = ") and js.endswith(";")
    assert json.loads(js[len("window.__previewState = "):-1]) == st


def test_publish_with_hwpx_gives_room_and_doc_numbers(kit_tmp, sample_pdf, sample_hwpx):
    st = publish("01", sample_pdf, sample_hwpx, "v1", "시험")
    assert all(isinstance(p["room_mm"], float) for p in st["pages"])
    assert st["pages"][1]["tables"][0]["doc"] == 1


def test_status_keeps_pages(kit_tmp, sample_pdf):
    publish("01", sample_pdf, None, "v1", "시험")
    set_status("01", "한글로 열어 확인 중", "2쪽 표 고친 판", timer=True)
    st = json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))
    assert st["pub_seq"] == 1 and st["seq"] == 2 and st["status_since"] and st["pages"]
    set_status("01", "끝")
    st = json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))
    assert st["note"] == "2쪽 표 고친 판" and st["status_since"] is None and st["seq"] == 3
    st2 = publish("01", sample_pdf, None, "v2", "시험")
    assert st2["status"] == "끝" and st2["note"] == "2쪽 표 고친 판"


def test_status_before_any_publish(kit_tmp):
    set_status("01", "준비 중")
    assert json.loads((preview_dir("01") / "state.json").read_text(encoding="utf-8"))["status"] == "준비 중"


def test_keeps_only_newest_10(kit_tmp, sample_pdf):
    for i in range(12):
        publish("01", sample_pdf, None, f"v{i}", "시험")
    names = sorted(p.name for p in preview_dir("01").iterdir() if p.is_dir())
    assert names == [f"s{n:03d}" for n in range(3, 13)]


def test_publish_40_pages_under_60s(kit_tmp, long_pdf):
    t = time.time()
    publish("01", long_pdf, None, "v1", "긴 문서")
    assert time.time() - t < 60


def test_ensure_page_without_static_folder(kit_tmp, tmp_path, monkeypatch):
    monkeypatch.setattr(preview, "STATIC_DIR", tmp_path / "없는 폴더")
    assert ensure_page("01").name == "index.html"
    assert not (preview_dir("01") / "app.js").exists()


def test_label_of():
    assert label_of(Path("20261128_계획서_v13.hwpx")) == "v13"
    long = "가나다라마바사아자차" * 3
    assert label_of(Path(long + ".hwpx")) == long[:20]


def test_publish_with_corrupt_hwpx_falls_back_to_no_room(kit_tmp, sample_pdf, tmp_path):
    bad = tmp_path / "bad.hwpx"
    bad.write_bytes(b"not a zip")
    st = publish("01", sample_pdf, bad, "v1", "시험")
    assert [p["room_mm"] for p in st["pages"]] == [None, None]
    assert (preview_dir("01") / "s001" / "p1.png").is_file()


def test_first_publish_after_status_only(kit_tmp, sample_pdf):
    set_status("01", "한글로 여는 중", "메모")
    st = publish("01", sample_pdf, None, "v1", "시험")
    assert st["marks"] == ["", ""] and st["prev_label"] is None and st["prev_count"] is None
    assert st["status"] == "한글로 여는 중" and st["note"] == "메모" and st["pub_seq"] == 1


def test_failed_publish_leaves_no_folder_and_state_untouched(kit_tmp, sample_pdf, tmp_path):
    publish("01", sample_pdf, None, "v1", "시험")
    before = (preview_dir("01") / "state.json").read_bytes()
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf")
    with pytest.raises(Exception):
        publish("01", bad, None, "v2", "시험")
    names = sorted(p.name for p in preview_dir("01").iterdir() if p.is_dir())
    assert names == ["s001"]
    assert (preview_dir("01") / "state.json").read_bytes() == before
