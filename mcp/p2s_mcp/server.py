"""MCP 서버. 도구 모듈마다 register(server)로 도구를 단다.

키트 스크립트는 import하지 않고 공통 실행 통로(runner)가 .venv 파이썬 하위 프로세스로 돌린다
(원본 보호, 덮어쓰기 금지, 하위 프로세스 입력 비우기). 키트 위치는 paths.kit_root()가 정한다.
서버는 stdout에 MCP 통신 말고는 아무것도 쓰지 않는다.
"""

from mcp.server.fastmcp import FastMCP

from . import jobs, tools_docs, tools_hwpx, tools_preview, tools_verify


def build_server() -> FastMCP:
    server = FastMCP("p2s-hangul")
    jobs.register(server)
    tools_verify.register(server)
    tools_preview.register(server)
    tools_docs.register(server)
    tools_hwpx.register(server)
    return server
