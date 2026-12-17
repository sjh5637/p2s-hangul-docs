"""도구 모듈이 함께 쓰는 작은 도구들: 경로 풀기, 스크립트 실행, 결과 정리."""

from pathlib import Path

from . import guards, paths, runner
from .guards import GuardError
from .results import from_run

TRIMMED_NOTE = "내용이 길어서 일부만 보여요. 전체는 full_output 파일에 있어요"


def resolve_path(value: str) -> Path:
    """상대 경로는 키트 맨 위 기준으로 푼다(서버를 띄운 위치와 상관없게)."""
    if paths.is_unsupported_extended(value):
        raise GuardError(f"이런 형식의 경로는 쓸 수 없어요: {value}")
    p = paths.strip_extended(value)
    return (p if p.is_absolute() else paths.kit_root() / p).resolve()


def input_path(value: str, kinds: tuple[str, ...] = (), wrong_kind: str = "") -> Path:
    """있는 파일만 받는다. kinds를 주면 그 확장자만 받는다."""
    p = resolve_path(value)
    if not p.is_file():
        raise FileNotFoundError(f"파일이 없어요: {p}")
    if kinds and p.suffix.lower() not in kinds:
        raise ValueError(wrong_kind)
    return p


def output_path(value: str) -> Path:
    """새로 만들 파일 경로. 키트 기준으로 푼 경로에 원본/·덮어쓰기 검사를 한다."""
    return guards.check_output(resolve_path(value))


def run_kit(rel: str, args, **kwargs) -> runner.RunResult:
    """skills_dir() 기준 스크립트를 키트 맨 위에서 돌린다."""
    return runner.run_script(paths.script(rel), [str(a) for a in args], cwd=paths.kit_root(), **kwargs)


def tail(run_result: runner.RunResult) -> str:
    """실패 이유로 보여 줄 오류 마지막 줄."""
    lines = run_result.stderr.strip().splitlines()
    return lines[-1] if lines else ""


def finish(run_result: runner.RunResult, done: str, failed: str, outs: list[Path], **extra) -> dict:
    """출력 파일이 다 생겼고 스크립트가 잘 끝났을 때만 성공으로 본다. 길어서 잘린 출력은 full_output으로 알린다."""
    ok = run_result.ok and all(p.is_file() for p in outs)
    summary = done if ok else failed + (f": {tail(run_result)}" if tail(run_result) else "")
    if run_result.stdout_file:
        extra["full_output"] = run_result.stdout_file
        summary = f"{summary}. {TRIMMED_NOTE}"
    result = from_run(run_result, summary, outputs=outs, **extra)
    result["ok"] = ok
    return result
