import pymupdf

from p2s_mcp.preview_layout import assign_doc_numbers, hwpx_table_heads, page_layout


def test_layout_finds_table_and_cells(sample_pdf):
    lay = page_layout(pymupdf.open(sample_pdf)[1])
    assert len(lay["tables"]) == 1 and len(lay["cells"]) == 9
    assert all(0 <= v <= 1 for c in lay["cells"] for v in c["b"])
    t = lay["tables"][0]
    assert t["col_names"] == ["칸11", "칸12", "칸13"] and t["head"] == "칸11 | 칸12 | 칸13"
    assert len(t["rows"]) == 3 and len(t["cols"]) == 3 and t["doc"] is None


def test_words_sorted_top_to_bottom(sample_pdf):
    ws = page_layout(pymupdf.open(sample_pdf)[0])["words"]
    assert ws
    assert [w["b"][1] for w in ws] == sorted(w["b"][1] for w in ws)


def test_words_sorted_left_to_right_within_line(sample_pdf):
    ws = page_layout(pymupdf.open(sample_pdf)[1])["words"]
    row = [w for w in ws if w["x"] in ("칸11", "칸12", "칸13")]
    assert [w["x"] for w in row] == ["칸11", "칸12", "칸13"]


def test_doc_numbers_with_repeated_header():
    pages = [{"tables": [{"head": "가나"}, {"head": "순내용"}]}, {"tables": [{"head": "순내용"}, {"head": "다라"}]}]
    assign_doc_numbers(pages, ["가나", "순내용", "다라"])
    assert [t["doc"] for p in pages for t in p["tables"]] == [1, 2, 2, 3]


def test_doc_numbers_unmatched_is_none_and_does_not_advance():
    pages = [{"tables": [{"head": "없는표"}, {"head": "가 | 나"}]}]
    assign_doc_numbers(pages, ["가나"])
    assert [t["doc"] for t in pages[0]["tables"]] == [None, 1]


def test_hwpx_table_heads(sample_hwpx):
    assert hwpx_table_heads(sample_hwpx) == ["칸11칸12칸13"]
