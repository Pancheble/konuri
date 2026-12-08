"""런타임에 붙는 MCP 창구와 정리 만드는 절차."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from konuri.materials import FileFetcher, WhisperEngine
from konuri.runtime import PIECE_TOKENS, Runtime

INSTRUCTIONS = """konuri는 원고(영상 파일)에서 재료를 뽑아 조각으로 내준다.
add_source로 원고를 넣고, job_status로 끝날 때까지 상태를 물어본 뒤,
read_piece로 조각을 1번부터 순서대로 읽는다. 특정 줄은 read_lines로 읽는다."""


def build_server(runtime: Runtime) -> MCPServer:
    """런타임의 공개 인터페이스를 그대로 MCP 도구로 내보낸다. 만든 동작만 붙인다."""
    server = MCPServer("konuri", instructions=INSTRUCTIONS)
    for action in (runtime.add_source, runtime.job_status, runtime.read_piece, runtime.read_lines):
        server.add_tool(action)
    return server


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="konuri", description="konuri 런타임을 MCP(stdio)로 띄운다"
    )
    parser.add_argument("--workspace", type=Path, default=Path.home() / "konuri", help="작업 폴더")
    parser.add_argument("--piece-tokens", type=int, default=PIECE_TOKENS, help="조각 크기(토큰)")
    parser.add_argument("--whisper-model", default="small", help="faster-whisper 모델 이름")
    args = parser.parse_args(argv)
    runtime = Runtime(
        args.workspace,
        fetchers=[FileFetcher()],
        extractor=WhisperEngine(args.whisper_model),
        piece_tokens=args.piece_tokens,
    )
    build_server(runtime).run()
