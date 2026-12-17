"""한글 COM 작업을 한 번에 하나만 돌리는 프로세스 사이 잠금.
Claude Code와 Codex가 각자 서버를 띄워도 한글은 하나씩만 쓴다. 프로세스가 죽으면 운영체제가 잠금을 푼다.

한글(HWPFrame.HwpObject)은 Windows에만 있다. 다른 운영체제(리눅스 서버 등)에서는 잠금을 fcntl로 걸고,
한글로 여는 도구는 require_hangul()이 HangulUnavailable을 낸다."""

import os
from contextlib import contextmanager

from . import paths

IS_WINDOWS = os.name == "nt"
if IS_WINDOWS:
    import msvcrt
else:
    import fcntl

BUSY_MESSAGE = "다른 한글 작업이 돌고 있어요. 끝난 뒤 다시 불러 주세요"
UNAVAILABLE_MESSAGE = ("이 컴퓨터는 Windows가 아니라 한글이 없어요. 한글로 열기·쪽수·쪽 그림·PDF 글자 검사는 "
                       "하지 못했어요(미확인). 파일을 PC로 옮겨 한글에서 열어 확인해 주세요")


class HangulBusy(Exception):
    """다른 프로세스가 한글 잠금을 쥐고 있다. 메시지는 사용자에게 그대로 보여 줄 한국어."""


class HangulUnavailable(Exception):
    """이 컴퓨터에 한글이 없다(Windows가 아니다). 메시지는 사용자에게 그대로 보여 줄 한국어."""


def require_hangul() -> None:
    """한글로 여는 일을 시작하기 전에 부른다. Windows가 아니면 HangulUnavailable."""
    if not IS_WINDOWS:
        raise HangulUnavailable(UNAVAILABLE_MESSAGE)


def _lock(fd: int) -> None:
    if IS_WINDOWS:
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd: int) -> None:
    if IS_WINDOWS:
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextmanager
def hangul_lock():
    fd = os.open(paths.mcp_dir() / "hangul.lock", os.O_RDWR | os.O_CREAT)
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            _lock(fd)
        except OSError:
            raise HangulBusy(BUSY_MESSAGE) from None
        try:
            yield
        finally:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                _unlock(fd)
            except OSError:
                pass  # 닫으면 어차피 풀린다
    finally:
        os.close(fd)
