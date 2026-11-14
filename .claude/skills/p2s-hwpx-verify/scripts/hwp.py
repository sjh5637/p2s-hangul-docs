"""사용자 한글과 분리된 새 한글로 문서를 열어 변환·검증한다(같은 폴더 hwp_com.py 사용).

usage: python hwp.py convert <src.hwp>   <new_workdir>   # -> <workdir>/converted.hwpx
       python hwp.py verify  <doc.hwpx>  <new_workdir>   # -> pages, <workdir>/result.pdf, result.txt (UTF-16)
workdir 는 아직 없는 새 폴더여야 한다. 그 부모 폴더가 작업 허용 위치가 된다.
원본 파일은 바뀌지 않는다. 보안 승인 모듈은 작업하는 동안에만 등록된다.
출력 JSON 의 status 가 COM_OK 이고 module_registered_after 가 false 여야 성공이다.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import hwp_com as hc  # noqa: E402

mode, source, workdir = sys.argv[1], sys.argv[2], Path(sys.argv[3]).resolve()
workdir.parent.mkdir(parents=True, exist_ok=True)
hc.RUNTIME = workdir.parent
try:
    res = hc.run(mode, source, str(workdir), timeout=300)
except hc.HwpComError as exc:
    print(json.dumps({"error": str(exc)}, ensure_ascii=False))
    sys.exit(2)
print(json.dumps({k: res[k] for k in ("status", "pages", "text_exact", "error", "source_unchanged",
                                      "existing_hwp_preserved", "module_registered_after", "outputs")},
                 ensure_ascii=False))
sys.exit(0 if res["status"] == "COM_OK" and res["source_unchanged"] else 1)
