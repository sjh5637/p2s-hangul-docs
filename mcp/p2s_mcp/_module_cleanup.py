"""남은 보안 승인 모듈 값을 키트의 hwp_com으로 지운다. MCP 서버가 아니라 runner가 띄운 하위 프로세스 안에서 돈다.

한글 잠금을 쥔 서버가, 한글 작업이 시간 초과로 끊겼거나 hwp.py가 모듈이 남았다고 알렸을 때만 부른다
(잠금을 쥐고 있으니 다른 작업이 도는 중이 아니다). hwp_com은 runner가 PYTHONPATH에 넣어 준 검증 스크립트 폴더에서 읽는다.
"""

import json

import hwp_com

was_registered = hwp_com.module_registered()
if was_registered:
    hwp_com.unregister_module()
print(json.dumps({"was_registered": was_registered, "registered_after": hwp_com.module_registered()}))
