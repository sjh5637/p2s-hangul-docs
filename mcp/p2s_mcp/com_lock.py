"""한글 COM 작업을 한 번에 하나만 돌리는 프로세스 사이 잠금.
Claude Code와 Codex가 각자 서버를 띄워도 한글은 하나씩만 쓴다. 프로세스가 죽으면 운영체제가 잠금을 푼다."""

import msvcrt
import os
from contextlib import contextmanager

from . import paths

BUSY_MESSAGE = "다른 한글 작업이 돌고 있어요. 끝난 뒤 다시 불러 주세요"


class HangulBusy(Exception):
    """다른 프로세스가 한글 잠금을 쥐고 있다. 메시지는 사용자에게 그대로 보여 줄 한국어."""


@contextmanager
def hangul_lock():
    fd = os.open(paths.mcp_dir() / "hangul.lock", os.O_RDWR | os.O_CREAT)
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            raise HangulBusy(BUSY_MESSAGE) from None
        try:
            yield
        finally:
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            except OSError:
                pass  # 닫으면 어차피 풀린다
    finally:
        os.close(fd)
