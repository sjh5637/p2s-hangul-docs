"""실행 입구: python -X utf8 -m p2s_mcp (표준 입출력 MCP 서버)."""

from p2s_mcp.preview_layout import warm_up
from p2s_mcp.server import build_server


def main():
    server = build_server()
    warm_up()  # 표준 입력을 읽기 전에 표 찾기의 C 확장을 미리 불러 둔다(Windows 첫 미리보기 멈춤 방지)
    server.run()


if __name__ == "__main__":
    main()
