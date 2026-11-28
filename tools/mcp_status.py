"""MCP 서버가 켜지는지만 본다(setup.ps1이 부른다).

작업 폴더와 작업 상태 폴더를 임시 폴더로 돌려 두므로 진짜 작업/ 폴더는 읽지 않는다.
"""

import asyncio
import os
import tempfile

with tempfile.TemporaryDirectory() as tmp:
    os.environ["P2S_JOBS_DIR"] = os.path.join(tmp, "jobs")
    os.environ["P2S_RUNTIME_DIR"] = os.path.join(tmp, "runtime")
    os.makedirs(os.environ["P2S_JOBS_DIR"])
    os.makedirs(os.environ["P2S_RUNTIME_DIR"])
    import p2s_mcp.server as server

    names = sorted(t.name for t in asyncio.run(server.build_server().list_tools()))
    print(f"MCP 도구 {len(names)}개")
