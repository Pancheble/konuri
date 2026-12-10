"""런타임에 붙는 MCP 창구와 정리 만드는 절차."""

import argparse
import functools
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from konuri.contract import LineRange
from konuri.materials import FileFetcher
from konuri.materials.asr import MODELS, SpeechEngine
from konuri.materials.url import ChzzkFetcher, SoopFetcher, UrlFetcher
from konuri.runtime import CAPTURE_LIMIT, PIECE_TOKENS, Runtime

# 아직 런타임에 없는 동작. 절차는 "도구 목록에 있으면 쓰고 없으면 건너뛴다"로 말한다.
NOT_YET: tuple[str, ...] = ()

# 특정 에이전트의 기능(하위 에이전트, 할 일 목록 등)에 기대지 않는다. MCP 도구만 쓴다.
PROCEDURE = """# konuri로 정리 만드는 절차

너는 편집자를 돕는 에이전트다. 원고에서 편집자가 쓸 장면을 찾아 정리를 쓴다.
판단은 네가 하고, 런타임(konuri 도구)은 재료를 내주고 정리를 보관할 뿐이다.

## 1. 원고 넣기
- add_source로 원고(주소나 파일 경로)를 넣는다. 편집자가 스트리머를 말했으면 streamer도 넘긴다.
- job_status를 끝날 때까지 물어본다. 실패하면 이유를 편집자에게 그대로 전한다.
- 끝나면 read_source로 스트리머를 본다(주소 원고는 채널에서 알아낸다). 파일 원고는 편집자가 말한 스트리머이고,
  말하지 않았으면 누구 방송인지 편집자에게 묻는다. 스트리머가 없다고 하면 원고 메모리만 쓴다.
- 조각을 읽기 전에 read_memory_index로 메모리의 목차를 읽고, 필요한 문서를 read_memory로 읽어
  무엇을 눈여겨볼지 정한다.

## 2. 조각을 1번부터 끝까지 순서대로 읽기
- read_piece로 1번부터 "조각은 1~N번까지 있어요"가 나올 때까지 하나씩 읽는다. 한 조각도 건너뛰지 않는다.
- 조각의 신호와 줄인 채팅은 눈여겨볼 곳의 힌트일 뿐이다. 신호가 없거나 조용한 조각도 똑같이 읽는다.
- 조각 하나를 읽을 때마다 write_node로 그 조각의 요약 마디를 쓴다(id 예: p1, 줄 범위는 그 조각의 첫 줄~끝 줄).
  요약에는 무슨 이야기였는지, 하이라이트 후보와 그 줄 번호, 앞 조각에서 이어지는 것을 적는다.
- 쓸 만할 수 있는 장면은 write_candidate로 후보 파일로도 남긴다. 태그는 read_tags로 이미 쓴 것을 보고 붙이고,
  점수는 read_rubric의 항목으로만 매긴다. 후보는 read_candidate와 list_candidates로 보고 delete_candidate로 지운다.
- 조각을 넘어 이어지는 것(복선, 되풀이되는 농담, 나중에 풀리는 이야기)은 다음 조각 마디에 "이어지는 것: ..."으로
  적어 넘긴다. 뒤에서 풀리면 앞의 장면까지 하나의 하이라이트로 묶을지 본다.
- 다 읽으면 조각 마디를 몇 개씩 묶은 위 마디를 쓰고(children에 자식 id, 자식을 먼저 쓴다),
  맨 위 마디가 하나 남을 때까지 올린다. 층수는 원고 길이에 맞춘다.

## 3. 정리 쓰기
- 요약 나무를 보며 주제를 나누고, 주제마다 하이라이트를 묶는다. 어느 주제에도 안 드는 것은 번외에 둔다.
- 요약에는 빠진 것이 있을 수 있다. 확신이 없으면 descend와 read_node로 마디를 따라 내려가고
  read_lines로 원문 줄을 확인한 뒤 정한다.
- 하이라이트는 받아쓰기 줄 번호(lines)로만 가리킨다. 시각과 링크는 쓰지 않는다. 런타임이 줄 번호로 채운다.
- 하이라이트는 빌드업부터 잡는다. 터지는 순간만 자르지 말고, 그 장면을 이해하는 데 필요한 앞 줄부터
  이야기가 끝나는 줄까지 잡는다. 고정 길이로 자르지 않는다.
- 시끄러운 장면(채팅이 몰린 곳)만 고르지 않는다. 조용한 하이라이트도 찾는다:
  공지와 당부, 시청자만 아는 농담(되풀이되는 말, 별명, 밈), 흥미로운 이야기(경험담, 고백, 정보).
- 하이라이트마다 한 줄 설명(description)과 고른 이유(reason)를 쓴다. 인용(quote)을 넣으면
  받아쓰기에 있는 말을 그대로 옮긴다. 확실하지 않으면 인용을 빼도 된다.
- write_digest로 쓴다. 틀린 것이 오면 그대로 고쳐 다시 쓴다.
- 끝나면 정리 파일 경로와 주제·하이라이트 수를 편집자에게 짧게 알린다.

## 4. 편집자와 이어 가기
원고를 처음부터 다시 읽지 않는다. 쌓아 둔 요약 나무를 다시 쓴다(다음 세션이어도 descend로 남아 있다).
- "뭐 더 없어?": read_digest로 정리에 오른 줄 범위를 보고, descend로 요약 나무를 내려가며 정리에 없는 후보를
  찾는다. read_lines로 원문을 확인해 새 하이라이트를 정리에 더한다.
- 특정 장면을 캐물으면: 그 하이라이트의 줄 범위 앞뒤를 read_lines로 읽어 무슨 말이 오갔는지 답한다.
  read_chat으로 그 시각 앞뒤의 원문 채팅을 같이 본다(채팅은 장면보다 20~30초 늦게 반응한다).
  채팅이 없는 원고면 빈 목록이 오고, 이때는 받아쓰기만으로 답한다고 말한다.
  말만으로 장면이 안 보이면(화면을 가리키는 말, 웃음 뒤 침묵) capture로 그 줄 범위의 화면을 본다.
  장면 전환에서 뽑은 캡처를 한 장에 모아 주고, times가 왼쪽에서 오른쪽, 위에서 아래 순서의 원고 시각이다.
  소리만 있는 원고는 캡처가 없다는 이유가 오니, 그대로 알리고 받아쓰기로 답한다.
- 반응을 근거로 적기 전에 의심스러우면 query로 직접 센다(그 구간을 올린 사람 수로 다시 세기, 많이 나온 말 뽑기).
  채널에서만 통하는 것(웃음 이모티콘, 투표 방식)은 write_memory로 스트리머 메모리에 term 문서로 적어 둔다.
- 문장으로 말한 장면(예: "후원 리액션 웃긴 데"): 요약 나무에서 그런 장면을 찾고, 떠오르는 낱말(예: 후원, 감사)로
  search를 해서 줄 번호를 얻은 뒤 read_lines로 확인해 답한다.
- 정리 고치기(빼기, 구간 늘리기·줄이기, 번외로 옮기기, 주제 바꾸기): read_digest로 읽고 바꿔서 write_digest로 쓴다.
  편집자가 파일을 직접 고쳤다고 거절되면 read_digest로 다시 읽은 뒤 그 위에 고친다.
- 편집자가 최종 편집에 쓴 하이라이트를 알려 주면 mark_used로 그 줄 범위를 넘긴다. 정리에 표시된다.
- 새로 알게 된 스트리머의 배경(밈, 고정 시청자, 말버릇)은 필요해 보이면 바로 메모리에 적는다.
  write_memory로 문서 하나에 사실 하나를 쓰고(있는 문서는 read_memory로 읽어 고친다), 무엇을 적었는지 편집자에게 알린다.
  편집자가 문서를 직접 고쳤다고 거절되면 read_memory로 다시 읽은 뒤 그 위에 고친다.
- 편집자가 "이거 기억해"라고 하면 그 내용을 write_memory로 적고 적었다고 알린다.
- 틀린 문서는 delete_memory로 지운다. 원고를 다 읽으면 원고 메모리에서 다음 방송에도 쓸 것만
  promote_memory로 스트리머 메모리에 올린다.
"""


def _told(action: Callable[..., Any]) -> Callable[..., Any]:
    """런타임이 ValueError로 알려 주는 것(틀린 줄 번호, 고칠 것)을 에이전트가 읽도록 넘긴다.

    MCP 서버는 ToolError가 아닌 예외의 글을 감추고 "Error executing tool"만 보낸다.
    """

    @functools.wraps(action)
    def told(*args: Any, **kwargs: Any) -> Any:
        try:
            return action(*args, **kwargs)
        except ValueError as e:
            raise ToolError(str(e)) from e

    return told


def build_server(runtime: Runtime) -> MCPServer:
    """런타임의 공개 인터페이스를 그대로 MCP 도구로 내보낸다. 만든 동작만 붙인다.

    절차는 프롬프트 make_digest로 주고, 프롬프트를 안 띄우는 에이전트도 보도록 서버 안내에도 넣는다.
    """
    server = MCPServer("konuri", instructions=PROCEDURE)
    for action in (
        runtime.add_source,
        runtime.job_status,
        runtime.read_piece,
        runtime.read_lines,
        runtime.search,
        runtime.read_chat,
        runtime.query,
        runtime.write_node,
        runtime.read_node,
        runtime.descend,
        runtime.read_digest,
        runtime.write_digest,
        runtime.read_source,
        runtime.mark_used,
        runtime.read_memory_index,
        runtime.read_memory,
        runtime.write_memory,
        runtime.delete_memory,
        runtime.promote_memory,
        runtime.read_rubric,
        runtime.write_candidate,
        runtime.read_candidate,
        runtime.delete_candidate,
        runtime.list_candidates,
        runtime.read_tags,
    ):
        server.add_tool(_told(action))

    @server.tool()
    @_told
    def capture(source_id: str, lines: LineRange) -> list[Image | str]:  # pyright: ignore[reportUnusedFunction]
        """화면 캡처 꺼내기: 장면(받아쓰기 줄 범위)의 화면을 이미지 한 장에 모아 돌려준다.

        이미지의 칸은 왼쪽에서 오른쪽, 위에서 아래 순서이고 글의 times가 칸마다 원고의 시각(초)이다.
        """
        got = runtime.capture(source_id, lines)
        times = ", ".join(f"{t:g}" for t in got.times)
        return [Image(path=got.image), f"캡처 {len(got.times)}장, 원고 시각(초): {times}"]

    @server.prompt(title="정리 만들기", description="원고를 넣고 끝까지 읽어 정리를 쓰는 절차")
    def make_digest(location: str, streamer: str = "") -> str:  # pyright: ignore[reportUnusedFunction]
        who = f" 스트리머는 {streamer}다." if streamer else ""
        return f"{PROCEDURE}\n이 원고로 정리를 만들어 줘: {location}{who}"

    return server


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="konuri", description="konuri 런타임을 MCP(stdio)로 띄운다"
    )
    parser.add_argument("--workspace", type=Path, default=Path.home() / "konuri", help="작업 폴더")
    parser.add_argument("--piece-tokens", type=int, default=PIECE_TOKENS, help="조각 크기(토큰)")
    parser.add_argument(
        "--capture-limit",
        type=int,
        default=CAPTURE_LIMIT,
        help="화면 캡처를 한 번에 돌려주는 장수 상한",
    )
    parser.add_argument(
        "--engine",
        choices=list(MODELS),
        help="받아쓰기 엔진(기본: 애플 실리콘 맥은 mlx-whisper, 그 밖은 faster-whisper)",
    )
    parser.add_argument("--model", help="받아쓰기 모델(기본: Whisper large-v3-turbo)")
    parser.add_argument(
        "--speakers",
        action="store_true",
        help="화자 분리를 켠다(pyannote community-1, konuri[speakers]와 Hugging Face 로그인 필요)",
    )
    parser.add_argument(
        "--hints",
        action="store_true",
        help="스트리머 메모리의 고유명사(term, person 이름)를 받아쓰기에 힌트로 준다",
    )
    args = parser.parse_args(argv)
    runtime = Runtime(
        args.workspace,
        fetchers=[FileFetcher(), ChzzkFetcher(), SoopFetcher(), UrlFetcher()],
        extractor=SpeechEngine(args.engine, args.model, args.speakers),
        hints=args.hints,
        piece_tokens=args.piece_tokens,
        capture_limit=args.capture_limit,
    )
    build_server(runtime).run()
