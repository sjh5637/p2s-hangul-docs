import os

import pytest

from p2s_mcp import paths
from p2s_mcp.guards import GuardError, Snapshot, check_output, is_in_original, original_dirs


def test_refuse_original(kit_tmp):
    with pytest.raises(GuardError, match="원본"):
        check_output(kit_tmp.job / "원본" / "새.hwpx")


def test_refuse_original_case_and_dots(kit_tmp):
    p = str(kit_tmp.job / "결과" / ".." / "원본" / "x.hwpx").upper()
    with pytest.raises(GuardError):
        check_output(p)


def test_refuse_original_forward_slashes_and_missing_subfolder(kit_tmp):
    p = str(kit_tmp.job / "원본" / "새 폴더" / "깊은·곳" / "x.hwpx").replace("\\", "/")
    with pytest.raises(GuardError, match="원본"):
        check_output(p)


def test_refuse_original_trailing_dot(kit_tmp):
    with pytest.raises(GuardError, match="원본"):
        check_output(str(kit_tmp.job) + "/원본./x.hwpx")


def test_refuse_original_when_folder_missing(kit_tmp):
    other = kit_tmp.jobs / "02_다른 작업"  # 원본 폴더가 아직 없는 작업
    assert is_in_original(other / "원본" / "x.hwpx")
    assert not is_in_original(other / "결과" / "x.hwpx")


def test_refuse_existing(kit_tmp):
    f = kit_tmp.job / "결과" / "a.hwpx"
    f.write_bytes(b"x")
    with pytest.raises(GuardError, match="덮어쓰지") as e:
        check_output(f)
    assert "next_version_path" in str(e.value)


def test_allow_new_in_result(kit_tmp):
    out = kit_tmp.job / "결과" / "새 폴더" / "b.hwpx"
    assert check_output(out).name == "b.hwpx"


def test_allow_new_outside_jobs(tmp_path):
    assert check_output(tmp_path / "제출 폴더" / "새·파일.hwpx").name == "새·파일.hwpx"


def test_check_output_returns_absolute(kit_tmp):
    assert check_output(kit_tmp.job / "결과" / "c.hwpx").is_absolute()


def test_is_in_original_not_confused_by_prefix(kit_tmp):
    assert not is_in_original(kit_tmp.job / "원본2" / "x.hwpx")
    assert not is_in_original(kit_tmp.job / "결과" / "원본" / "x.hwpx")
    assert is_in_original(kit_tmp.job / "원본")


def test_original_dirs(kit_tmp):
    assert [p.name for p in original_dirs()] == ["원본"]
    assert original_dirs()[0].parent == kit_tmp.job


def test_original_dirs_without_jobs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("P2S_JOBS_DIR", str(tmp_path / "없음"))
    assert original_dirs() == []


def test_job_of_differently_cased_path(kit_tmp):
    f = str(kit_tmp.job / "결과" / "A.hwpx").upper()
    assert paths.job_of(f) == "01_시험 작업·가"


def test_snapshot_detects_original_change(kit_tmp):
    f = kit_tmp.job / "원본" / "양식.hwpx"
    f.write_bytes(b"a")
    before = Snapshot.take()
    f.write_bytes(b"b")
    [c] = before.diff(Snapshot.take())
    assert c.kind == "changed" and c.in_original


def test_snapshot_ignores_touch_without_content_change(kit_tmp):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_bytes(b"a")
    before = Snapshot.take()
    os.utime(f, None)
    assert before.diff(Snapshot.take()) == []


def test_snapshot_same_size_content_change(kit_tmp):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_bytes(b"a")
    st = f.stat()
    before = Snapshot.take()
    f.write_bytes(b"b")
    os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    [c] = before.diff(Snapshot.take())
    assert c.kind == "changed" and not c.in_original


def test_snapshot_removed_and_new_files(kit_tmp):
    f = kit_tmp.job / "원본" / "양식.hwpx"
    f.write_bytes(b"a")
    before = Snapshot.take()
    f.unlink()
    (kit_tmp.job / "결과" / "새.txt").write_bytes(b"n")
    [c] = before.diff(Snapshot.take())
    assert c.kind == "removed" and c.in_original and c.path.name == "양식.hwpx"


def test_snapshot_reports_new_file_only_in_original(kit_tmp):
    (kit_tmp.job / "원본" / "하위").mkdir()
    before = Snapshot.take()
    (kit_tmp.job / "원본" / "하위" / "새.txt").write_bytes(b"n")
    (kit_tmp.job / "결과" / "새.txt").write_bytes(b"n")  # 원본 밖의 새 파일은 보고하지 않는다
    [c] = before.diff(Snapshot.take())
    assert (c.path.name, c.kind, c.in_original) == ("새.txt", "added", True)
    assert c.path.parent.name == "하위"


def test_snapshot_without_jobs_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("P2S_JOBS_DIR", str(tmp_path / "없음"))
    snap = Snapshot.take()
    assert snap.diff(Snapshot.take()) == []


def test_snapshot_extra_outside_jobs_and_missing(kit_tmp, tmp_path):
    outside = tmp_path / "드라이브 밖" / "제출.hwpx"
    outside.parent.mkdir()
    outside.write_bytes(b"a")
    missing = tmp_path / "없는 파일.hwpx"
    before = Snapshot.take([outside, missing])
    outside.write_bytes(b"bb")
    missing.write_bytes(b"new")  # 새로 생긴 파일은 보고하지 않는다
    [c] = before.diff(Snapshot.take([outside, missing]))
    assert c.path.name == "제출.hwpx" and c.kind == "changed" and not c.in_original


def test_snapshot_records_unreadable(kit_tmp, monkeypatch):
    f = kit_tmp.job / "결과" / "잠김.bin"
    f.write_bytes(b"a")
    real_open = open

    def fake_open(file, *a, **k):
        if str(file).endswith("잠김.bin"):
            raise PermissionError("locked")
        return real_open(file, *a, **k)

    with monkeypatch.context() as m:
        m.setattr("p2s_mcp.guards.open", fake_open, raising=False)
        snap = Snapshot.take()
    assert [p.name for p in snap.unreadable] == ["잠김.bin"]
    f.write_bytes(b"bbb")
    [c] = snap.diff(Snapshot.take())  # 해시를 못 구했으면 크기·시각 차이만으로 바뀐 것으로 본다
    assert c.kind == "changed"


def test_second_take_does_not_rehash(kit_tmp, monkeypatch):
    from p2s_mcp import guards

    (kit_tmp.job / "결과" / "a.txt").write_bytes(b"a")
    (kit_tmp.job / "원본" / "b.txt").write_bytes(b"b")
    calls = []
    real = guards._sha256
    monkeypatch.setattr(guards, "_sha256", lambda p: calls.append(p) or real(p))
    Snapshot.take()
    assert len(calls) == 2
    Snapshot.take()
    assert len(calls) == 2  # 안 바뀐 파일은 캐시를 쓴다
    (kit_tmp.job / "결과" / "a.txt").write_bytes(b"aa")
    Snapshot.take()
    assert len(calls) == 3  # 바뀐 것만 다시 구한다
    assert (kit_tmp.runtime / "mcp" / "hash_cache.json").is_file()


def test_corrupt_cache_is_tolerated(kit_tmp):
    f = kit_tmp.job / "결과" / "a.txt"
    f.write_bytes(b"a")
    cache = paths.mcp_dir() / "hash_cache.json"
    for bad in ("{깨진", "[1, 2]", ""):
        cache.write_text(bad, encoding="utf-8")
        before = Snapshot.take()
        f.write_bytes(b"b" + bad.encode("utf-8"))
        [c] = before.diff(Snapshot.take())
        assert c.kind == "changed"


def test_cache_write_failure_does_not_raise(kit_tmp, monkeypatch):
    (kit_tmp.job / "결과" / "a.txt").write_bytes(b"a")

    def boom(*a, **k):
        raise PermissionError("locked")

    monkeypatch.setattr("p2s_mcp.guards.os.replace", boom)
    assert Snapshot.take().files
    assert list((kit_tmp.runtime / "mcp").glob("*.tmp")) == []


def _junction(link, target):
    import subprocess
    r = subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)],
                       capture_output=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        pytest.skip("junction을 만들 수 없어요")


def test_refuse_extended_prefix_forms(kit_tmp):
    p = str(kit_tmp.job / "원본" / "x.hwpx")
    ext = "\\\\?\\"
    with pytest.raises(GuardError, match="원본"):
        check_output(ext + p)
    assert is_in_original(ext + p)
    assert paths.job_of(ext + str(kit_tmp.job / "결과" / "a.hwpx")) == "01_시험 작업·가"


def test_refuse_unc_admin_share_form(kit_tmp):
    p = str(kit_tmp.job / "원본" / "x.hwpx")
    drive, rest = os.path.splitdrive(p)
    if not drive or drive.startswith("\\\\"):
        pytest.skip("드라이브 문자 경로가 아니에요")
    unc = "\\\\localhost\\" + drive[0] + "$" + rest
    if not os.path.isdir(os.path.dirname(unc)):
        pytest.skip("관리 공유에 접근할 수 없어요")
    with pytest.raises(GuardError, match="원본"):
        check_output(unc)


def test_original_is_junction_to_outside(kit_tmp, tmp_path):
    import shutil
    real = tmp_path / "밖의 원본"
    real.mkdir()
    (real / "양식.hwpx").write_bytes(b"a")
    job = kit_tmp.jobs / "02_링크 작업"
    job.mkdir()
    link = job / "원본"
    _junction(link, real)
    try:
        assert real in original_dirs() or any(os.path.samefile(d, real) for d in original_dirs())
        with pytest.raises(GuardError, match="원본"):
            check_output(link / "새.hwpx")
        with pytest.raises(GuardError, match="원본"):
            check_output(real / "새.hwpx")  # 링크 대상을 직접 가리켜도 막는다
        before = Snapshot.take()
        (real / "양식.hwpx").write_bytes(b"bb")
        changes = before.diff(Snapshot.take())
        assert [(c.path.name, c.kind, c.in_original) for c in changes] == [("양식.hwpx", "changed", True)]
    finally:
        os.rmdir(link)
    assert (real / "양식.hwpx").is_file()


def test_junction_into_original_is_refused(kit_tmp, tmp_path):
    link = kit_tmp.job / "결과" / "바로가기"
    _junction(link, kit_tmp.job / "원본")
    try:
        with pytest.raises(GuardError, match="원본"):
            check_output(link / "새.hwpx")
    finally:
        os.rmdir(link)


def _volume_guid_path(drive: str) -> str | None:
    import ctypes
    buf = ctypes.create_unicode_buffer(260)
    ok = ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive + "\\", buf, 260)
    return buf.value if ok else None  # 예: \\?\Volume{GUID}\


def test_refuse_volume_guid_form(kit_tmp):
    p = str(kit_tmp.job / "원본" / "x.hwpx")
    drive, rest = os.path.splitdrive(p)
    vol = _volume_guid_path(drive) if drive and not drive.startswith("\\\\") else None
    if not vol:
        pytest.skip("볼륨 GUID를 얻을 수 없어요")
    guid_path = vol + rest.lstrip("\\")
    assert os.path.exists(os.path.dirname(guid_path))  # 진짜로 같은 곳을 가리키는지 확인
    with pytest.raises(GuardError):
        check_output(guid_path)
    assert is_in_original(guid_path)  # 형식을 몰라도 같은 폴더 비교로 걸린다


def test_refuse_device_name_form_without_drive(tmp_path):
    with pytest.raises(GuardError, match="형식"):
        check_output("\\\\?\\GLOBALROOT\\Device\\x\\새.hwpx")


def test_dot_prefix_with_drive_still_works(tmp_path):
    out = check_output("\\\\.\\" + str(tmp_path / "새.hwpx"))
    assert out.name == "새.hwpx"


def test_refuse_unc_when_original_folder_missing(kit_tmp):
    job = kit_tmp.jobs / "02_원본없음"
    job.mkdir()
    p = str(job / "원본" / "x.hwpx")
    drive, rest = os.path.splitdrive(p)
    if not drive or drive.startswith("\\\\"):
        pytest.skip("드라이브 문자 경로가 아니에요")
    unc = "\\\\localhost\\" + drive[0] + "$" + rest
    if not os.path.isdir(os.path.dirname(os.path.dirname(unc))):
        pytest.skip("관리 공유에 접근할 수 없어요")
    assert not (job / "원본").exists()
    with pytest.raises(GuardError, match="원본"):
        check_output(unc)
    assert is_in_original(unc)
    assert not is_in_original("\\\\localhost\\" + drive[0] + "$" + os.path.splitdrive(str(job / "결과" / "x.hwpx"))[1])
