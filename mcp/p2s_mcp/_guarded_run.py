"""쓰기 감시를 걸고 키트 스크립트를 돌린다. MCP 서버가 아니라 runner가 띄운 하위 프로세스 안에서 돈다.

    python -X utf8 _guarded_run.py <정책.json> <스크립트> [인자...]

정책을 읽고 감사 훅(sys.addaudithook)을 건 뒤 스크립트를 __main__으로 돌린다(sys.argv는 스크립트 기준).
막는 것: 어느 작업의 원본/ 안에 쓰기·만들기·지우기·옮기기, 이미 있던 파일 덮어쓰기·지우기·옮기기.
허용 출력(outputs, runner가 실행 전에 없던 것만 넘긴다), 이번 실행이 새로 만든 파일, 맡긴 폴더(owned_dirs)
안은 덮어써도 된다. 원본은 늘 막는다.
막을 때는 stderr에 "P2S-GUARD …" 한 줄을 남기고 PermissionError를 낸다(스크립트가 잡아도 runner가 본다).
손자 프로세스나 C 수준 쓰기는 여기서 못 본다. runner가 실행 전후 대조로 잡는다.
"""

import json
import os
import pkgutil  # noqa: F401  runpy.run_path가 안에서 쓴다. 훅을 걸기 전에 읽어 둔다
import runpy
import sys
import threading

TAG = "P2S-GUARD"
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
_DEVNULL = {os.path.normcase(os.devnull), os.path.normcase("\\\\.\\" + os.devnull)}


def _load_guard_modules():
    """이 파일과 같은 p2s_mcp 패키지를 읽는다(서버와 같은 판단을 쓰려고)."""
    here = os.path.dirname(os.path.abspath(__file__))
    if sys.flags.safe_path:  # PYTHONSAFEPATH면 스크립트 폴더 자리가 없다. 자리를 만든다
        sys.path.insert(0, here)
    sys.path[0] = os.path.dirname(here)  # 지금 sys.path[0]은 p2s_mcp 폴더 자신이다. 패키지가 있는 곳으로 바꾼다
    from p2s_mcp import guards, paths
    return guards, paths


class Guard:
    def __init__(self, policy: dict, guards, paths) -> None:
        self.guards = guards
        self.paths = paths
        self.forbidden = self._keys(policy.get("forbidden_dirs", ()))
        self.outputs = set(self._keys(policy.get("outputs", ())))
        self.owned = self._keys(policy.get("owned_dirs", ()))
        self.created: set[tuple[str, ...]] = set()
        self.local = threading.local()
        self.handlers = {
            "open": self._on_open,
            "os.remove": lambda a: self.judge(a[0]),
            "os.rmdir": lambda a: self.judge(a[0]),
            "shutil.rmtree": lambda a: self.judge(a[0]),
            "os.truncate": lambda a: self.judge(a[0]),
            "os.rename": lambda a: (self.judge(a[0]), self.judge(a[1])),  # os.replace도 이 이벤트를 낸다
            "shutil.copyfile": lambda a: self.judge(a[1]),
            # 옮길 곳이 폴더일 수 있어 원본만 본다. 실제 옮기기는 os.rename이나 복사+지우기로 다시 걸린다
            "shutil.move": lambda a: (self.forbid(a[0]), self.forbid(a[1])),
            "os.mkdir": self._on_mkdir,
            "os.link": lambda a: (self.forbid(a[0]), self.judge(a[1])),  # 원본 파일에 하드 링크를 걸면 내용을 바꿀 수 있다
            "os.symlink": lambda a: self.judge(a[1]),
            "_winapi.CopyFile2": lambda a: self.judge(a[1]),  # 3.12부터 shutil.copy2가 open 없이 복사한다
        }

    # ---- 경로 ----

    def _key(self, path: str) -> tuple[str, ...] | None:
        try:
            return self.paths.norm_parts(path)
        except (OSError, ValueError):
            return None

    def _keys(self, items) -> list[tuple[str, ...]]:
        keys = []
        for item in items:
            key = self._key(item) if isinstance(item, str) and item else None
            if key is not None:
                keys.append(key)
        return keys

    @staticmethod
    def _under(key: tuple[str, ...], bases) -> bool:
        return any(key[: len(b)] == b for b in bases)

    @staticmethod
    def _text(raw) -> str | None:
        if isinstance(raw, int):  # 파일 번호(fd)
            return None
        try:
            return os.fsdecode(raw)
        except TypeError:
            return None

    def _in_original(self, path: str, key) -> bool:
        if key is not None and self._under(key, self.forbidden):
            return True
        try:
            return self.guards.is_in_original(path)
        except (OSError, ValueError):
            return True  # 판단하지 못하면 막는다

    # ---- 판정 ----

    def _refuse(self, message: str) -> None:
        try:
            if sys.__stderr__ is not None:
                sys.__stderr__.write(message + "\n")
                sys.__stderr__.flush()
        except Exception:  # noqa: BLE001  알리기에 실패해도 막는 것은 막는다
            pass
        raise PermissionError(message)

    def forbid(self, raw) -> None:
        """원본 폴더 안이면 막는다."""
        path = self._text(raw)
        if path is None or os.path.normcase(path) in _DEVNULL:
            return
        if self._in_original(path, self._key(path)):
            self._refuse(f"{TAG} 원본 폴더 쓰기 거절: {path}")

    def judge(self, raw) -> None:
        """원본 폴더 안이면 막고, 이미 있는 파일이면 허용 출력·이번에 만든 것·맡긴 폴더 안일 때만 둔다."""
        path = self._text(raw)
        if path is None or os.path.normcase(path) in _DEVNULL:
            return
        key = self._key(path)
        if self._in_original(path, key):
            self._refuse(f"{TAG} 원본 폴더 쓰기 거절: {path}")
        if os.path.exists(path):
            if key is None or not (key in self.outputs or key in self.created or self._under(key, self.owned)):
                self._refuse(f"{TAG} 이미 있는 파일 덮어쓰기 거절: {path}")
        elif key is not None:
            self.created.add(key)

    def _on_open(self, args) -> None:
        raw, mode, flags = (*args, None, None, None)[:3]
        if isinstance(mode, str):
            writes = any(c in mode for c in "wax+")
        elif mode is None:
            writes = bool((flags or 0) & _WRITE_FLAGS)
        else:
            writes = False
        if writes:
            self.judge(raw)

    def _on_mkdir(self, args) -> None:
        path = self._text(args[0])
        if path is None or os.path.exists(path):
            return  # 이미 있으면 운영체제가 FileExistsError를 낸다. 스크립트의 exist_ok 처리를 바꾸지 않는다
        self.forbid(path)
        key = self._key(path)
        if key is not None:
            self.created.add(key)

    def hook(self, event: str, args: tuple) -> None:
        handler = self.handlers.get(event)
        if handler is None or getattr(self.local, "busy", False):
            return
        self.local.busy = True  # 판정하다 생기는 이벤트(폴더 읽기 등)는 다시 보지 않는다
        try:
            handler(args)
        finally:
            self.local.busy = False


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        sys.stderr.write("사용법: _guarded_run.py <정책.json> <스크립트> [인자...]\n")
        return 2
    policy_path, script, *args = argv
    with open(policy_path, encoding="utf-8") as f:
        policy = json.load(f)
    guards, paths = _load_guard_modules()
    script = os.path.abspath(script)
    if not os.path.isfile(script):
        sys.stderr.write(f"스크립트가 없어요: {script}\n")
        return 2
    guard = Guard(policy, guards, paths)
    sys.dont_write_bytecode = True  # 낡은 __pycache__ 파일을 다시 쓰다가 덮어쓰기 거절로 잡히지 않게
    sys.argv = [script, *args]
    sys.path[0] = os.path.dirname(script)  # "python 스크립트.py"로 돌릴 때와 같게
    sys.addaudithook(guard.hook)
    runpy.run_path(script, run_name="__main__")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
