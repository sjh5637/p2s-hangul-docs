"""실행 입구: python -X utf8 -m p2s_mcp (표준 입출력 MCP 서버)."""

from p2s_mcp.server import build_server


def main():
    build_server().run()


if __name__ == "__main__":
    main()
