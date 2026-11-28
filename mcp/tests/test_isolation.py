"""시험 격리 자체를 본다. 모듈·세션 범위 픽스처는 함수 범위 격리(isolated_kit_dirs, housekeeping_calls)보다
먼저 만들어진다. 그때도 진짜 작업/·.runtime/·docs/와 서버를 켤 때 도는 정리 스레드에 닿지 않아야 한다."""

from types import SimpleNamespace

import pytest

from conftest import KIT
from p2s_mcp import paths, server
from p2s_mcp.server import start_housekeeping as REAL_START_HOUSEKEEPING


@pytest.fixture(scope="module")
def module_scope_state():
    return SimpleNamespace(start=server.start_housekeeping,
                           dirs=[paths.jobs_dir(), paths.runtime_dir(), paths.docs_dir()])


def test_module_scope_fixtures_do_not_start_real_housekeeping(module_scope_state):
    assert module_scope_state.start is not REAL_START_HOUSEKEEPING


@pytest.mark.parametrize("index,real", [(0, "작업"), (1, ".runtime"), (2, "docs")])
def test_module_scope_fixtures_do_not_see_real_kit_dirs(module_scope_state, index, real):
    assert paths.norm_parts(module_scope_state.dirs[index]) != paths.norm_parts(KIT / real)
