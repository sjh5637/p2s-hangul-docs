import hashlib
import json
import os
import re
from pathlib import Path

from p2s_mcp import guards, paths
from p2s_mcp.jobs import (job_files, job_list, job_new, next_version_path, open_for_user, read_handoff,
                          resolve_job)
from p2s_mcp.server import build_server
from conftest import tool_names


def test_job_new_numbers_and_cleans(kit_tmp):
    r = job_new('학교 "폭력" 예방 계획서.')
    assert Path(r["path"]).name == "02_학교 폭력 예방 계획서"
    assert {p.name for p in Path(r["path"]).iterdir()} == {"원본", "결과", "참고"}


def test_job_new_empty_name(kit_tmp):
    assert not job_new(' :*? ')["ok"]


def test_job_new_uses_max_plus_one(kit_tmp):
    (kit_tmp.jobs / "07_다른 작업").mkdir()
    assert Path(job_new("새 일")["path"]).name == "08_새 일"


def test_next_version_across_dates(kit_tmp):
    d = kit_tmp.job / "결과"
    (d / "20261124_계획서_v1.hwpx").write_bytes(b"x")
    (d / "20261125_계획서_v3_최종.hwpx").write_bytes(b"x")
    assert next_version_path("01", "계획서", date="20261128")["path"].endswith("20261128_계획서_v4.hwpx")


def test_next_version_fresh_and_ext_dot(kit_tmp):
    r = next_version_path("1", "a/b 계획", ext=".MD", date="20261128")
    assert r["ok"] and r["version"] == 1 and r["path"].endswith("20261128_ab 계획_v1.MD")
    assert re.fullmatch(r"\d{8}_x_v1\.hwpx", Path(next_version_path("1", "x")["path"]).name)


def test_next_version_ignores_other_titles_and_case(kit_tmp):
    d = kit_tmp.job / "결과"
    (d / "20261120_계획서2_v9.hwpx").write_bytes(b"x")
    (d / "20261120_ABC_V2.HWPX").write_bytes(b"x")
    assert next_version_path("01", "계획서", date="20261128")["version"] == 1
    assert next_version_path("01", "abc", date="20261128")["version"] == 3


def test_resolve_job_by_number(kit_tmp):
    assert resolve_job("1").name == "01_시험 작업·가"
    assert resolve_job("01").name == "01_시험 작업·가"
    assert resolve_job("01_시험 작업·가").name == "01_시험 작업·가"
    assert resolve_job(str(kit_tmp.job)).name == "01_시험 작업·가"
    assert resolve_job(str(kit_tmp.job / "결과")).name == "01_시험 작업·가"


def test_resolve_job_missing_lists_names(kit_tmp):
    try:
        resolve_job("9")
    except FileNotFoundError as e:
        assert "01_시험 작업·가" in str(e)
    else:
        raise AssertionError("not raised")


def test_resolve_job_ambiguous(kit_tmp):
    (kit_tmp.jobs / "1_중복").mkdir()
    try:
        resolve_job("1")
    except FileNotFoundError as e:
        assert "1_중복" in str(e)
    else:
        raise AssertionError("not raised")


def test_job_files_lists_hash(kit_tmp):
    (kit_tmp.job / "원본" / "양식.hwpx").write_bytes(b"abc")
    [f] = job_files("01")["원본"]
    assert f["sha12"] == hashlib.sha256(b"abc").hexdigest()[:12]


def test_job_files_uses_cache(kit_tmp, monkeypatch):
    f = kit_tmp.job / "참고" / "a.txt"
    f.write_bytes(b"abc")
    job_files("01")
    monkeypatch.setattr(guards, "_sha256", lambda p: (_ for _ in ()).throw(AssertionError("rehash")))
    assert job_files("01")["참고"][0]["sha12"] == hashlib.sha256(b"abc").hexdigest()[:12]
    cache = json.loads((paths.mcp_dir() / "hash_cache.json").read_text(encoding="utf-8"))
    assert cache


def test_job_files_newest_first(kit_tmp):
    a, b = kit_tmp.job / "결과" / "a.txt", kit_tmp.job / "결과" / "b.txt"
    a.write_bytes(b"1"); b.write_bytes(b"2")
    os.utime(a, (2_000_000_000, 2_000_000_000)); os.utime(b, (1_000_000_000, 1_000_000_000))
    assert [f["name"] for f in job_files("01")["결과"]] == ["a.txt", "b.txt"]


def test_job_files_looks_into_subfolders(kit_tmp):
    ref = kit_tmp.job / "참고"
    (ref / "01_지난해 자료" / "안쪽").mkdir(parents=True)
    (ref / "01_지난해 자료" / "a.pdf").write_bytes(b"a")
    (ref / "01_지난해 자료" / "안쪽" / "b.pdf").write_bytes(b"b")
    (ref / "c.txt").write_bytes(b"c")
    r = job_files("01")
    names = {f["name"]: f["sha12"] for f in r["참고"]}
    assert names == {"01_지난해 자료/a.pdf": hashlib.sha256(b"a").hexdigest()[:12],
                     "01_지난해 자료/안쪽/b.pdf": hashlib.sha256(b"b").hexdigest()[:12],
                     "c.txt": hashlib.sha256(b"c").hexdigest()[:12]}
    assert r["folders"] == {"참고": {"01_지난해 자료": 2}}
    assert "파일 3개" in r["summary"]


def test_job_files_shows_newest_only_when_many(kit_tmp, monkeypatch):
    from p2s_mcp import jobs as jobs_mod
    d = kit_tmp.job / "참고" / "자료"
    d.mkdir()
    for i in range(jobs_mod.SHOW_LIMIT + 5):
        f = d / f"{i:02d}.txt"
        f.write_bytes(str(i).encode())
        os.utime(f, (1_000_000_000 + i, 1_000_000_000 + i))
    hashed = []
    real = guards._sha256
    monkeypatch.setattr(guards, "_sha256", lambda p: hashed.append(p) or real(p))
    r = job_files("01")
    assert len(r["참고"]) == jobs_mod.SHOW_LIMIT and len(hashed) == jobs_mod.SHOW_LIMIT
    assert r["참고"][0]["name"] == f"자료/{jobs_mod.SHOW_LIMIT + 4:02d}.txt"
    assert r["counts"]["참고"] == jobs_mod.SHOW_LIMIT + 5 and r["folders"] == {"참고": {"자료": jobs_mod.SHOW_LIMIT + 5}}
    assert "show_all" in r["summary"]
    assert len(job_files("01", show_all=True)["참고"]) == jobs_mod.SHOW_LIMIT + 5


def test_job_list_and_handoff(kit_tmp):
    assert read_handoff("01")["ok"] is False
    assert "아직 없어요" in read_handoff("01")["summary"]
    (kit_tmp.job / "HANDOFF.md").write_text("\n".join(f"줄{i}" for i in range(10)), encoding="utf-8")
    assert read_handoff("01")["text"].startswith("줄0")
    [j] = job_list()["jobs"]
    assert j["name"] == "01_시험 작업·가" and j["handoff_head"].splitlines() == [f"줄{i}" for i in range(5)]


def test_open_for_user_middle_dot_copies(kit_tmp, monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    f = kit_tmp.job / "결과" / "신청서·계획서_v2.hwpx"
    f.write_bytes(b"x")
    r = open_for_user(str(f))
    assert "·" not in Path(opened[0]).name and "사본" in r["summary"]
    assert Path(opened[0]).name == "01_v2.hwpx"
    open_for_user(str(f))
    assert Path(opened[1]).name == "01_v2_2.hwpx"
    assert f.read_bytes() == b"x"


def test_open_for_user_plain_and_missing(kit_tmp, monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    f = kit_tmp.job / "결과" / "a.hwpx"
    f.write_bytes(b"x")
    assert open_for_user(str(f))["ok"] and opened == [str(f)]
    assert not open_for_user(str(f) + "없음")["ok"]


def test_registered(kit_tmp):
    assert {"job_list", "job_new", "job_files", "next_version_path", "read_handoff",
            "open_for_user"} <= tool_names(build_server())


def test_job_new_stale_scan_does_not_merge(kit_tmp, monkeypatch):
    from p2s_mcp import jobs as jobs_mod
    (kit_tmp.job / "원본" / "남의.txt").write_bytes(b"x")
    monkeypatch.setattr(jobs_mod, "_job_dirs", lambda: [])  # 오래된 목록: 01이 없다고 본다
    r = job_new("시험 작업·가")
    assert Path(r["path"]).name == "02_시험 작업·가"
    assert not (Path(r["path"]) / "원본" / "남의.txt").exists()


def test_job_new_existing_same_number_folder(kit_tmp):
    from p2s_mcp import jobs as jobs_mod
    (kit_tmp.jobs / "02_새 일").mkdir()
    real = jobs_mod._job_dirs
    seen = []
    # 첫 훑기에서는 02가 아직 없던 것처럼 보이게 한다
    monkeypatch_dirs = lambda: seen.append(1) or [d for d in real() if not d.name.startswith("02")]
    jobs_mod._job_dirs = monkeypatch_dirs
    try:
        r = job_new("새 일")
    finally:
        jobs_mod._job_dirs = real
    assert Path(r["path"]).name == "03_새 일"


def test_open_for_user_refuses_executables(kit_tmp, monkeypatch):
    opened = []
    monkeypatch.setattr(os, "startfile", opened.append, raising=False)
    for name in ("x.bat", "y.lnk", "z.exe", "w.ps1"):
        f = kit_tmp.job / "결과" / name
        f.write_bytes(b"x")
        r = open_for_user(str(f))
        assert not r["ok"] and "열 수 없어요" in r["summary"]
    assert opened == []


def test_open_copy_never_overwrites(kit_tmp, monkeypatch):
    monkeypatch.setattr(os, "startfile", lambda p: None, raising=False)
    f = kit_tmp.job / "결과" / "가·나_v1.hwpx"
    f.write_bytes(b"x")
    pre = paths.mcp_dir() / "open"
    pre.mkdir()
    (pre / "01_v1.hwpx").write_bytes(b"keep")
    open_for_user(str(f))
    assert (pre / "01_v1.hwpx").read_bytes() == b"keep" and (pre / "01_v1_2.hwpx").read_bytes() == b"x"
