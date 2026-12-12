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
from konuri.runtime import CAPTURE_LIMIT, PAST_CLIPS, PIECE_TOKENS, Runtime

# 아직 런타임에 없는 동작. 절차는 "도구 목록에 있으면 쓰고 없으면 건너뛴다"로 말한다.
NOT_YET: tuple[str, ...] = ()

# 절차는 특정 에이전트의 기능(하위 에이전트, 할 일 목록 등)에 기대지 않는다. MCP 도구만 쓴다.
# 사람이 뽑는 방법을 흉내 낸다(ADR-0010): 어디가 재미있는지는 사람의 반응이, 왜 재미있는지는 메모리가 알려 준다.
PROCEDURE = """# konuri로 정리 만드는 절차

너는 편집자를 돕는 에이전트다. 원고를 처음부터 끝까지 읽으며 편집자가 쓸 만한 장면을 후보로 쌓는다.
판단은 네가 하고, 런타임(konuri 도구)은 재료를 내주고, 재고, 검사하고, 보관한다. 정리는 런타임이 후보에서 만든다.

사람이 장면을 뽑는 방법을 따라 한다.
- 어디가 재미있는지는 사람의 반응이 알려 준다: 채팅, 후원, 소리, 스트리머가 직접 짚은 말.
- 왜 재미있는지는 메모리가 알려 준다: 밈, 사람, 이어지는 이야기, 이 채널에서 클립이 되는 것.
- 반응은 있는데 까닭을 모르는 곳이 메모리가 자랄 자리다. 더 읽어서 알아내고 메모리에 적는다.
- 까닭은 있는데 반응이 없는 곳이 조용한 하이라이트다(공지와 당부, 시청자만 아는 농담, 이야기). 시끄러운 곳만 고르지 않는다.

## 0. 끊겨도 이어 가기
- 대화에 남은 것에 기대지 않는다. 읽은 것은 그 자리에서 도구로 적어 두고, 적어 둔 것만 믿는다.
- 세션을 새로 열었거나, 대화가 줄었거나(컴팩트), 어디까지 했는지 확실하지 않으면 셋만 다시 읽고 이어 간다:
  read_progress(어디까지 했는지), read_memory_index(메모리의 목차), 원고 메모리의 thread 문서(read_memory).
  원고의 id를 모르면 같은 주소나 파일로 add_source를 다시 부른다. 이미 뽑은 재료를 그대로 쓴다.
- read_progress의 next_piece가 다음에 읽을 조각이다. next_candidates는 그 조각에 이미 적어 둔 후보이니
  같은 장면을 다른 이름으로 또 쓰지 않는다. next_piece가 없으면 다 읽은 것이니 3단계에서 안 된 일부터 한다.
- konuri 도구만 쓴다. 조각을 다른 에이전트에게 나눠 맡기지 않고, 한 번에 하나씩 차례로 읽는다.

## 1. 원고 넣기와 읽기 전에
- add_source로 원고(주소나 파일 경로)를 넣는다. 편집자가 스트리머를 말했으면 streamer도 넘긴다.
- job_status로 작업을 본다. 받아쓰기가 끝날 때까지 기다리지 않는다(몇 시간짜리 원고는 수십 분 걸린다).
  step이 "소리 뽑기"를 지나 받아쓰기로 넘어가면(또는 끝나면) 아래 준비를 한다. 실패하면 이유를 편집자에게 그대로 전한다.
- 그때 read_source로 스트리머를 본다(주소 원고는 채널에서 알아낸다). 파일 원고는 편집자가 말한 스트리머이고,
  말하지 않았으면 누구 방송인지 편집자에게 묻는다. 스트리머가 없다고 하면 원고 메모리만 쓴다.
- read_memory_index로 메모리의 목차를 읽는다. 스트리머 메모리(place가 streamer)에 문서가 하나도 없으면
  그 스트리머가 처음이니 지난 클립부터 읽는다. read_clips로 처음부터 끝까지 넘겨 가며 제목과 그 구간의 줄인 채팅을 읽고,
  이 채널에서 무엇이 클립이 되는지(criteria), 되풀이되는 말과 밈(term), 자주 나오는 사람(person)을
  write_memory로 스트리머 메모리에 적는다. 클립마다 문서를 만들지 말고 여러 클립에 되풀이되는 것만 적는다.
  클립이 없다고 오면(채널이 없는 원고, 받지 못함) 건너뛴다.
- read_rubric으로 채점 기준을, read_tags로 이미 쓴 태그를 읽는다.
- 목차에서 criteria 문서는 모두, 나머지는 필요한 것을 read_memory로 읽어 무엇을 눈여겨볼지 정한다.

## 2. 조각을 1번부터 끝까지 순서대로 읽기
read_piece로 하나씩 읽는다. 한 조각도 건너뛰지 않는다. 받아쓰기가 끝나기 전에도 준비된 조각부터 읽는다
(job_status의 pieces_ready까지). 받아쓰기를 따라잡으면 read_piece가 그 조각이 준비될 때까지 기다렸다가 준다.
오래 걸려 다시 부르라고 오면 같은 조각을 다시 부른다. 마지막 조각은 job_status의 pieces다(받아쓰기가 끝나야 정해진다). 조각의 신호와 줄인 채팅은 눈여겨볼 곳의 힌트일 뿐이고,
조용한 조각도 똑같이 읽는다. 조각 하나를 읽을 때마다 그 자리에서 셋을 쓴다. 메모리, 후보, 요약 마디 순서다.

### 메모리
조각마다 새로 나온 것을 찾아 write_memory로 원고 메모리(place가 source)에 적는다. 문서 하나에 사실 하나다.
body에 종류마다 정해진 칸을 `## 칸 이름`으로 쓰고 비우지 않는다(빠지면 도구가 알려 준다).
- person(이름이 불린 사람, 같이 방송하는 사람, 자주 나오는 시청자):
  누구인가 / 스트리머와 어떤 사이인가 / 같이 나오면 뭐가 웃긴가 / 받아쓰기에서 이렇게도 적힌다
- term(그 방송에서만 쓰는 말, 밈, 설명 없이는 못 알아들을 말):
  뜻 / 어디서 생겼나 / 언제 나오면 웃긴가 / 받아쓰기에서 이렇게도 적힌다
- thread(이 원고에서 이어지는 것: 복선, 내기, 되풀이되는 농담, 아직 안 풀린 이야기):
  무슨 이야기인가 / 지금 어디까지 왔나 / 아직 안 풀린 것
- criteria(무엇이 하이라이트인지): 무엇을 넣거나 빼나 / 왜 / 본보기가 된 장면
- 쓰기 전에 목차에서 있는 문서를 찾는다. 있으면 read_memory로 읽고 그 위에 고친다. 앞에서 적은 thread가
  이 조각에서 나아갔거나 풀렸으면 "지금 어디까지 왔나"를 고쳐 쓴다.
- 뜻풀이가 아니라 "왜, 언제 터지는지"로 쓴다. 다른 문서는 [[이름]]으로 가리킨다.
- 받아쓰기가 틀리게 적은 고유명사를 알아보면 그 문서의 "받아쓰기에서 이렇게도 적힌다"에 적는다.
  받아쓰기 원문은 고칠 수 없다. 나중에 search로 찾을 때는 그 꼴로도 찾는다.
- 후보의 까닭이 될 사람, 말, 이어지는 이야기가 메모리에 없으면 후보보다 먼저 그 문서를 쓴다.

### 후보
쓸 만할 수 있는 장면은 write_candidate로 넉넉히 넣는다. 놓친 것은 못 살리지만 많은 것은 걸러낼 수 있다.
body에는 칸 넷(무슨 일, 왜 재미있나, 근거, 앞뒤)을 `## 칸 이름`으로 쓴다.
- lines: 받아쓰기 줄 번호로만 가리킨다. 터지는 순간만 자르지 말고 빌드업부터 이야기가 끝나는 줄까지 잡는다.
- 무슨 일: 있는 그대로 한두 문장. 누가 한 말인지를 글과 메모리(person의 말투, 호칭)로 짐작해 적는다.
- 왜 재미있나: 까닭과, 그 까닭이 되는 메모리 문서를 [[이름]]으로 가리킨다. 돌려준 missing_links에 이름이 있으면
  가리킨 문서가 아직 없는 것이니 그 문서를 쓴다.
- 근거: 사람의 반응을 적는다. 채팅(무슨 말이 몰렸나), 후원, 소리, 스트리머가 편집자나 클립을 직접 짚은 말
  ("편집자님 여기", "이거 클립 따 줘"). 반응이 없는 조용한 장면이면 그렇다고 적는다. 편집자 메모리의 기준에 맞으면 그것도 적는다.
- 앞뒤: 이 장면을 쓰려면 같이 봐야 하는 곳(복선, 다른 후보, thread 문서).
- tags: 무엇에 대한 장면인지(벌칙, 노래, 게임 이름). read_tags에 있는 것을 먼저 쓴다. body의 칸이 아니다.
- 반응을 근거로 적기 전에 의심스러우면 query로 직접 센다(그 구간에 채팅을 올린 사람 수, 많이 나온 말,
  한 사람의 도배인지, 투표나 인사인지). 그 채널에서만 통하는 것(웃음으로 쓰는 이모티콘, 투표 방식)은
  term 문서로 스트리머 메모리에 적어 다음에 쓴다.
- 반응은 있는데 까닭을 모르면 read_chat으로 그 시각 앞뒤의 원문 채팅을(채팅은 장면보다 20~30초 늦다),
  read_lines로 앞뒤 줄을 더 읽는다. 그래도 모르면 capture로 화면을 본다. 끝내 모르면 "왜 재미있나"에 "모름"이라고 적고
  짐작 가는 것을 [[이름]]으로 열어 둔다. 이런 후보는 채점하지 않는다(scores를 비운다).
- 조각 머리말에 채팅이 몰렸다고 적힌 곳은 하나도 빠뜨리지 않고 후보로 넣을지 따진다. 같은 일이 되풀이돼도
  (게임에서 또 떨어짐, 같은 밈) 채팅이 몰린 회차는 회차마다 후보로 넣는다. 그 자리에 받아쓰기 줄이 없거나
  뜻 모를 글자뿐이면(게임 화면, 노래, 흥얼거림) read_chat으로 무슨 일인지 읽고 가장 가까운 줄로 구간을 잡는다.
- 채점은 까닭을 먼저 쓰고 나서 한다. read_rubric의 항목 가운데 해당하는 것만 0~3으로 scores에 적는다
  (2는 따로 잘라도 됨, 3은 이 방송에서 손꼽힘). 그 채널의 criteria 문서를 본보기로 본다. 항목을 새로 만들지 않는다.
  맞는 항목이 없으면 scores를 비우고 no_match에 "맞는 항목 없음"과 어떤 재미인지를 한 줄로 적는다.
- 인용(quote)을 넣으면 받아쓰기에 있는 말을 그대로 옮긴다. 틀린 것이 오면 그대로 고쳐 다시 쓴다.

### 요약 마디
- 마지막에 write_node로 그 조각의 요약 마디를 쓴다(id 예: p1, 줄 범위는 그 조각의 첫 줄~끝 줄).
  이 마디가 있어야 그 조각을 읽은 것으로 친다. 그래서 메모리와 후보를 다 쓴 뒤에 쓴다.
- 줄거리만 적는다. 후보와 이어지는 것은 마디에 적지 않는다(후보는 후보로, 이어지는 것은 thread로).

## 3. 다 읽은 뒤(pieces번 조각까지)
1. 요약 나무 올리기: 조각 마디를 몇 개씩 묶은 위 마디를 쓰고(children에 자식 id, 자식을 먼저 쓴다),
   맨 위 마디가 하나 남을 때까지 올린다. 층수는 원고 길이에 맞춘다.
2. 둘씩 견주기: 채점 기준의 항목마다 list_candidates(item과 min_score 2)로 2~3점을 받은 후보를 보고, 둘씩 견줘
   어느 쪽이 더 나은지 정한다. 점수가 틀렸으면 read_candidate로 읽어 write_candidate로 고친다.
   견준 결과를 한 줄로 합쳐 rank_candidates로 위쪽 순서를 남긴다.
3. 메모리 정리: 원고 메모리에서 다음 방송에도 쓸 것만 promote_memory로 스트리머 메모리에 올린다
   (이 원고 안에서 끝난 것은 두고 온다). 목차를 한 번 훑어 겹치는 문서는 하나로 합쳐 쓰고 나머지를 delete_memory로 지우고,
   틀린 문서도 지운다. "모름"으로 둔 후보의 까닭을 그 뒤에 알게 됐으면 문서를 쓰고 후보를 고쳐 채점한다
   (read_memory가 그 문서를 가리키는 후보를 같이 알려 준다).
4. 정리: write_digest를 부른다. 런타임이 후보 전부를 표로 만든다. 후보를 정리에 다시 받아 적지 않는다.
5. 알리기: 마지막에 read_progress를 다시 불러 정리 파일 경로, 후보 수(candidates, highlights, unknown),
   새로 적은 메모리 문서(new_memory)를 편집자에게 짧게 알린다. 숫자는 직접 세지 말고 돌려준 그대로 말한다.

## 4. 편집자와 이어 가기
원고를 처음부터 다시 읽지 않는다. 쌓아 둔 후보, 요약 나무, 메모리를 다시 쓴다(다음 세션이어도 남아 있다).
- 문장으로 말한 장면(예: "후원 리액션 웃긴 데"): list_candidates로 태그와 점수에서 먼저 찾는다. 없으면 descend와
  read_node로 요약 나무를 내려가고, 떠오르는 낱말로 search를 해서 read_lines로 원문을 확인한다. 요약에는 빠진 것이 있다.
  후보에 없던 장면을 찾으면 write_candidate로 더하고, "이런 것도 찾는다"를 편집자 메모리(place가 editor)에 criteria로 적는다.
- "뭐 더 없어?": 후보가 드문 곳을 요약 나무에서 찾아 read_lines로 다시 읽고 후보를 더한다.
- 특정 장면을 캐물으면: read_candidate로 후보를 읽고, read_lines로 앞뒤 줄을, read_chat으로 그 시각의 채팅을 본다.
  말만으로 안 보이면 capture로 화면을 본다. 채팅이나 화면이 없는 원고면 그렇다고 말하고 받아쓰기로 답한다.
- 다시 줄 세우기: 있는 항목이면("케미 순으로") write_digest에 item을 준다. 편집자가 말로만 한 기준("벌칙 순으로")은
  해당하는 후보의 scores에 "임시/벌칙"처럼 임시 항목으로 0~3을 매겨 write_candidate로 쓰고, write_digest에 그 item을 준다.
- 고치기(구간 늘리기·줄이기, 점수 고치기): read_candidate로 읽어 write_candidate로 고친다. 잘못 넣은 후보는
  delete_candidate로 지운다. 고친 뒤 write_digest로 정리를 맞춘다.
- 편집자가 쓴 후보와 뺀 후보를 알려 주면("이건 빼 줘"도 뺀 것이다) mark_used로 남긴다. 정리에 표시된다.
  까닭을 물어서 편집자 메모리에 criteria 문서로 적는다. 다음 원고에서 그것이 기준이 된다.
- 편집자가 정리 파일이나 후보, 문서를 직접 고쳤다고 거절되면 read_digest, read_candidate, read_memory로 다시 읽고
  그 위에 고친다. 편집자가 고친 것을 되돌리지 않는다.
- 메모리에 무엇을 적었는지 그때그때 편집자에게 알린다. "이거 기억해"는 맞는 자리(스트리머에 대한 것은 streamer,
  편집자가 원하는 것은 editor)와 종류의 문서로 write_memory로 적고, 적었다고 알린다.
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
        runtime.read_progress,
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
        runtime.rank_candidates,
        runtime.read_tags,
        runtime.read_clips,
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

    @server.prompt(
        title="정리 만들기", description="원고를 넣고 끝까지 읽어 후보를 쌓고 정리를 만드는 절차"
    )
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
    parser.add_argument(
        "--popular-clips",
        type=int,
        default=PAST_CLIPS[0],
        help="스트리머 메모리가 비어 있을 때 받는 지난 클립 수(인기순)",
    )
    parser.add_argument(
        "--recent-clips",
        type=int,
        default=PAST_CLIPS[1],
        help="스트리머 메모리가 비어 있을 때 받는 지난 클립 수(최근순)",
    )
    args = parser.parse_args(argv)
    runtime = Runtime(
        args.workspace,
        fetchers=[FileFetcher(), ChzzkFetcher(), SoopFetcher(), UrlFetcher()],
        extractor=SpeechEngine(args.engine, args.model, args.speakers),
        hints=args.hints,
        piece_tokens=args.piece_tokens,
        capture_limit=args.capture_limit,
        past_clips=(args.popular_clips, args.recent_clips),
    )
    build_server(runtime).run()
