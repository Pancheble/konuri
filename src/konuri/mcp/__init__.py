"""런타임에 붙는 MCP 창구와 raw 만드는 절차."""

import argparse
import functools
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from konuri.contract import Job, JobState, LineRange
from konuri.materials import FileFetcher
from konuri.materials.asr import MODELS, SpeechEngine
from konuri.materials.url import ChzzkFetcher, SoopFetcher, UrlFetcher
from konuri.runtime import CAPTURE_LIMIT, PAST_CLIPS, PIECE_TOKENS, Runtime

STATUS_WAIT = 60.0
"""소리를 받는 동안 job_status가 답을 미루는 시간(초)."""

# 아직 런타임에 없는 동작. 절차는 "도구 목록에 있으면 쓰고 없으면 건너뛴다"로 말한다.
NOT_YET: tuple[str, ...] = ()

# 절차는 MCP 도구만 쓴다. 조각을 나눠 읽는 것만 에이전트의 기능(하위 에이전트)에 기대고, 그것을 못 하는
# 에이전트는 차례로 읽는다(ADR-0015). 조각을 맡은 에이전트의 절차는 도구(piece_guide)로 내준다.
# 사람이 뽑는 방법을 흉내 낸다(ADR-0010): 어디가 재미있는지는 사람의 반응이, 왜 재미있는지는 메모리가 알려 준다.
_HOW = """사람이 장면을 뽑는 방법을 따라 한다.
- 어디가 재미있는지는 사람의 반응이 알려 준다: 채팅, 후원, 소리, 스트리머가 직접 짚은 말.
- 왜 재미있는지는 메모리가 알려 준다: 밈, 사람, 이어지는 이야기, 이 채널에서 클립이 되는 것.
- 반응은 있는데 까닭을 모르는 곳이 메모리가 자랄 자리다. 더 읽어서 알아내고 메모리에 적는다.
- 까닭은 있는데 반응이 없는 곳이 조용한 하이라이트다(공지와 당부, 시청자만 아는 농담, 이야기). 시끄러운 곳만 고르지 않는다.
"""


def _rules(split: bool) -> str:
    """조각 하나를 읽고 쓰는 법. split이면 여러 에이전트가 나눠 읽을 때 조각을 맡은 에이전트의 것이다."""
    if split:
        memory = """후보가 [[이름]]으로 가리킬 사람과 말, 조각을 넘어 이어질 thread만
add_memory로 원고 메모리에 덧붙인다(차례로 읽으면 조각 하나에 0~2개쯤 새로 쓴다)"""
        verify = "반응이 도배나 투표, 인사로 보여 정말 의심스러울 때만 query로 직접 센다"
        brief = " 몇 줄로 짧게"
        existing = """- 같은 때에 다른 에이전트들도 원고 메모리에 쓰고 있다. write_memory, delete_memory, promote_memory는 쓰지 않는다
  (남이 쓴 것을 덮는다). add_memory는 같은 이름의 문서가 있으면 칸마다 뒤에 이어 붙이고, 그때는 더할 칸만 써도 된다.
  쓰기 전에 read_memory_index를 다시 보고 같은 사람, 말, 이야기의 문서가 있으면 그 이름으로 덧붙인다.
- thread는 이 조각에서 본 만큼만 줄 번호와 함께 적는다. 앞 조각에서 이어진 것 같으면 "지금 어디까지 왔나"에 그렇다고 적고,
  이 조각 안에서 끝나지 않았으면 "아직 안 풀린 것"에 적는다. 앞뒤 조각과 잇는 것은 메인이 한다."""
        channel = "term 문서로 원고 메모리에 덧붙인다(메인이 스트리머 메모리로 올린다)"
        cut_off = """옆 조각을 맡은 쪽도 같은 이야기를 적을 수 있지만
  그래도 다 담아 적는다. 겹친 것은 메인이 하나만 남긴다"""
        naming = """- name: 장면이 드러나게 구체적으로 짓는다. 다른 조각의 후보와 이름이 같으면 거절되니 이름을 바꿔 다시 쓴다.
"""
        node = "id는 p와 조각 번호다(3번 조각이면 p3). 줄 범위는 그 조각의 첫 줄~끝 줄"
    else:
        memory = "조각마다 새로 나온 것을 찾아 write_memory로 원고 메모리(place가 source)에 적는다"
        verify = "반응을 근거로 적기 전에 의심스러우면 query로 직접 센다"
        brief = ""
        existing = """- 쓰기 전에 목차에서 있는 문서를 찾는다. 있으면 read_memory로 읽고 그 위에 고친다. 앞에서 적은 thread가
  이 조각에서 나아갔거나 풀렸으면 "지금 어디까지 왔나"를 고쳐 쓴다."""
        channel = "term 문서로 스트리머 메모리에 적어 다음에 쓴다"
        cut_off = "다음 조각을 읽을 때 그 이야기를 또 쓰지 않는다"
        naming = ""
        node = "id 예: p1, 줄 범위는 그 조각의 첫 줄~끝 줄"
    return f"""### 메모리
{memory}. 문서 하나에 사실 하나다.
body에 종류마다 정해진 칸을 `## 칸 이름`으로 쓰고 비우지 않는다(빠지면 도구가 알려 준다).
- person(이름이 불린 사람, 같이 방송하는 사람, 자주 나오는 시청자):
  누구인가 / 스트리머와 어떤 사이인가 / 같이 나오면 뭐가 웃긴가 / 받아쓰기에서 이렇게도 적힌다
- term(그 방송에서만 쓰는 말, 밈, 설명 없이는 못 알아들을 말):
  뜻 / 어디서 생겼나 / 언제 나오면 웃긴가 / 받아쓰기에서 이렇게도 적힌다
- thread(이 원고에서 이어지는 것: 복선, 내기, 되풀이되는 농담, 아직 안 풀린 이야기):
  무슨 이야기인가 / 지금 어디까지 왔나 / 아직 안 풀린 것
- criteria(무엇이 하이라이트인지): 무엇을 넣거나 빼나 / 왜 / 본보기가 된 장면
{existing}
- 뜻풀이가 아니라 "왜, 언제 터지는지"로 쓴다. 다른 문서는 [[이름]]으로 가리킨다.
- 받아쓰기가 틀리게 적은 고유명사를 알아보면 그 문서의 "받아쓰기에서 이렇게도 적힌다"에 적는다.
  받아쓰기 원문은 고칠 수 없다. 나중에 search로 찾을 때는 그 꼴로도 찾는다.
- 후보의 까닭이 될 사람, 말, 이어지는 이야기가 메모리에 없으면 후보보다 먼저 그 문서를 쓴다.

### 후보
따로 잘라도 될 장면은 write_candidate로 그냥 넣는다. 볼 만한 구석이 있는데 따로 잘라도 될지 망설인 장면도 버리지 않고
unsure를 true로 해서 넣는다. 빼 버리면 편집자는 그런 장면이 있었는지도 모른다.
- 표시(unsure)가 없는 후보가 하이라이트다. 기본은 하이라이트다. 망설인 까닭을 그 장면에 대해 구체적으로 댈 수 있을 때만
  표시하고, "왜 재미있나" 칸의 끝에 한 줄로 적는다. 예: 망설인 까닭: 결말이 안 나오고 끊김 /
  망설인 까닭: 말은 웃긴데 채팅도 출연자도 반응이 없음
- "애매함", "약함"처럼 어느 장면에나 붙는 말은 까닭이 아니다. 그런 말밖에 없으면 표시하지 않고 넣는다.
- 조용한 이야기라는 것이나 채팅이 적다는 것 하나만으로는 표시하지 않는다.
- 표시는 쓸 때 한 번 정한다. 얼마나 좋은지 매기는 점수가 아니다.
- 살펴본 곳을 다 적는 목록이 아니다. 볼 만한 구석이 없으면 넣지 않는다.
- 반응은 큰데 끝내 까닭을 모르는 장면은 표시해서 넣고, 망설인 까닭에 무엇을 모르겠는지 적는다. 반응도 크지 않으면 넣지 않는다.
- 같은 일이 되풀이돼도(게임에서 또 떨어짐, 같은 밈) 채팅이 몰린 회차는 회차마다 그냥 넣는다. 앞 회차와 똑같아서
  그 회차만 따로 자르면 볼 것이 없을 때만 표시한다.

body에는 칸 넷(무슨 일, 왜 재미있나, 근거, 앞뒤)을 `## 칸 이름`으로 쓴다.
{naming}- 넣을지 말지는 그 채널의 criteria 문서를 본보기로 본다.
- lines: 받아쓰기 줄 번호로만 가리킨다. 터지는 순간만 자르지 말고 빌드업부터 이야기가 끝나는 줄까지 잡는다.
- 이야기가 조각의 처음이나 끝에서 잘렸으면 그 이야기가 시작하거나 끝나는 데까지 read_lines로 옆 조각의 줄을 더 읽고,
  구간도 거기까지 잡는다. 잘리지 않았으면 더 읽지 않는다. {cut_off}.
  몇 시간 뒤에 다시 나오는 것은 구간을 늘이지 않고 따로 적어 "앞뒤"와 thread 문서로 서로 잇는다.
- 무슨 일: 있는 그대로 한두 문장. 누가 한 말인지를 글과 메모리(person의 말투, 호칭)로 짐작해 적는다.
- 왜 재미있나: 까닭과, 그 까닭이 되는 메모리 문서를 [[이름]]으로 가리킨다. 돌려준 missing_links에 이름이 있으면
  가리킨 문서가 아직 없는 것이니 그 문서를 쓴다.
- 근거: 사람의 반응을 적는다. 채팅(무슨 말이 몰렸나), 후원, 소리, 스트리머가 편집자나 클립을 직접 짚은 말
  ("편집자님 여기", "이거 클립 따 줘"). 반응이 없는 조용한 장면이면 그렇다고 적는다. 편집자 메모리의 기준에 맞으면 그것도 적는다.
- 앞뒤: 이 장면을 쓰려면 같이 봐야 하는 곳(복선, 다른 후보, thread 문서).
- people: 이 장면에 나오는 사람의 person 문서 이름 목록. 글과 메모리로 짐작되면 적고, 모르면 비운다. 없는 문서는 거절되니 먼저 쓴다.
- tags: 무엇에 대한 장면인지(벌칙, 노래, 게임 이름). read_tags에 있는 것을 먼저 쓴다. body의 칸이 아니다.
- {verify}(그 구간에 채팅을 올린 사람 수, 많이 나온 말,
  한 사람의 도배인지, 투표나 인사인지). 그 채널에서만 통하는 것(웃음으로 쓰는 이모티콘, 투표 방식)은
  {channel}.
- 반응은 있는데 까닭을 모르면 read_chat으로 그 시각 앞뒤의 원문 채팅을(채팅은 장면보다 20~30초 늦다),
  read_lines로 앞뒤 줄을 더 읽는다. 그래도 맥락을 모를 때만 capture로 화면을 본다. 끝내 모르면 "왜 재미있나"를
  "모름"으로 시작하고, 그 뒤에 짐작 가는 것을 [[이름]]으로 열어 둔다.
- 조각 머리말에 채팅이 몰렸다고 적힌 곳과 소리가 커졌다고 적힌 곳은 하나도 빠뜨리지 않고 후보로 넣을지 따진다.
  소리만 커진 곳은 비명이나 큰 리액션처럼 글에 안 보이는 장면일 수 있으니 그 앞뒤의 줄과 채팅을 읽고 정한다.
  그 자리에 받아쓰기 줄이 없거나
  뜻 모를 글자뿐이면(게임 화면, 노래, 흥얼거림) read_chat으로 무슨 일인지 읽고 가장 가까운 줄로 구간을 잡는다.
- 인용(quote)은 꼭 넣는다. 그 장면이 터지는 순간의 말을 받아쓰기에 있는 그대로 옮긴다. 틀린 것이 오면 그대로 고쳐 다시 쓴다.
  비명이나 노래처럼 옮길 말이 없는 장면만 비운다.

### 요약 마디
- 마지막에 write_node로 그 조각의 요약 마디를 쓴다({node}).
  이 마디가 있어야 그 조각을 읽은 것으로 친다. 그래서 메모리와 후보를 다 쓴 뒤에 쓴다.
- 줄거리만{brief} 적는다. 후보와 이어지는 것은 마디에 적지 않는다(후보는 후보로, 이어지는 것은 thread로).
"""


PROCEDURE = f"""# konuri로 raw 만드는 절차

너는 편집자를 돕는 에이전트다. 원고를 처음부터 끝까지 읽어 편집자가 쓸 만한 장면을 후보로 쌓는다.
판단은 에이전트가 하고, 런타임(konuri 도구)은 재료를 내주고, 재고, 검사하고, 보관한다. raw는 런타임이 후보에서 만든다.

{_HOW}
## 0. 끊겨도 이어 가기
- 대화에 남은 것에 기대지 않는다. 읽은 것은 그 자리에서 도구로 적어 두고, 적어 둔 것만 믿는다.
- 세션을 새로 열었거나, 대화가 줄었거나(컴팩트), 어디까지 했는지 확실하지 않으면 셋만 다시 읽고 이어 간다:
  read_progress(어디까지 했는지), read_memory_index(메모리의 목차), 원고 메모리의 thread 문서(read_memory).
  원고의 id를 모르면 같은 주소나 파일로 add_source를 다시 부른다. 이미 뽑은 재료를 그대로 쓴다.
- read_progress의 next_piece가 아직 안 읽은 첫 조각이다. next_candidates는 그 조각에 이미 적어 둔 후보이니
  같은 장면을 다른 이름으로 또 쓰지 않는다. next_piece가 없으면 다 읽은 것이니 3단계에서 안 된 일부터 한다
  (sifted, grouped, titled가 candidates보다 적으면 거르기, group, 제목이 남은 것이다).
- 나눠 읽다 끊겼으면 read_progress의 unread(아무도 안 맡은 조각)와 reading(맡았는데 다 못 읽은 조각)을 보고
  2단계의 "나눠 읽기"를 이어 간다.
- konuri 도구만 쓴다. 다른 도구는 조각을 나눠 맡길 에이전트를 띄울 때만 쓴다.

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
- read_tags로 이미 쓴 태그를 읽는다.
- 목차에서 criteria 문서는 모두, 나머지는 필요한 것을 read_memory로 읽어 무엇을 눈여겨볼지 정한다.

## 2. 조각을 1번부터 끝까지 읽기
한 조각도 건너뛰지 않는다. 받아쓰기가 끝나기 전에도 준비된 조각부터 읽는다(job_status의 pieces_ready까지).
마지막 조각은 job_status의 pieces다(받아쓰기가 끝나야 정해진다).
다른 에이전트(하위 에이전트)를 띄워 일을 맡길 수 있으면 조각을 나눠 맡긴다(가). 띄울 수 없거나 편집자가 차례로
읽으라고 했으면 혼자 차례로 읽는다(나).

### 가. 나눠 읽기
조각을 읽고 쓰는 것이 가장 오래 걸려서 여럿이 같은 때에 읽는다. 너(메인)는 조각을 읽지 않는다. 나눠 맡기고, 모으고, 확인한다.
조각을 맡은 에이전트는 메모리에서 맥락을 얻으니, 1단계의 준비(지난 클립, 스트리머 메모리)를 먼저 끝낸다.
- read_progress의 unread가 지금 맡길 수 있는 조각이다. 그 수만큼 에이전트를 한 번에 같이 띄운다. 조각마다 하나이고,
  너와 같은 모델로 띄운다. 에이전트마다 이 말만 전한다(절차를 풀어 쓰지 않는다. 네가 쓰는 만큼 느려진다):
  "konuri의 piece_guide 도구를 부르고 그 절차대로 조각 하나를 읽어 줘. 원고 id는 <원고 id>, 네 이름은 <r1, r2처럼 서로 다르게>."
  에이전트는 claim_piece로 조각을 맡는다. 같은 조각을 둘이 받지 않으니 번호를 나눠 줄 필요가 없다.
- 편집자가 갈래 수를 말했으면("4갈래로") 그 수만 띄우고 "맡을 조각이 없을 때까지 되풀이해 줘"를 덧붙인다.
- 에이전트들이 돌아오면 돌려준 말은 믿지 않고 read_progress와 job_status로 확인한다.
  - unread가 있으면(받아쓰는 동안 조각이 더 나온다) 그 수만큼 다시 띄운다.
  - reading은 누가 맡아 읽고 있는 조각이다. 네가 띄운 에이전트가 아직 돌고 있으면 그 에이전트의 조각이니 그대로 둔다.
    띄운 에이전트가 다 돌아온 뒤에도 reading에 남은 조각만 읽다 끊긴 것이다. 그 조각마다 에이전트를 띄우고 위 말에
    "<번호>번 조각을 넘겨받아 읽어 줘"를 덧붙인다.
  - 둘 다 비었는데 받아쓰기가 안 끝났으면(job_status의 pieces가 없다) 에이전트를 하나 띄운다. 다음 조각이 준비될 때까지
    기다렸다가 받는다.
- job_status의 pieces가 정해졌고 unread와 reading이 비었고 next_piece가 없으면 다 읽은 것이다. 3단계로 간다.

### 나. 차례로 읽기
read_piece로 1번부터 하나씩 읽는다. 받아쓰기를 따라잡으면 read_piece가 그 조각이 준비될 때까지 기다렸다가 준다.
오래 걸려 다시 부르라고 오면 같은 조각을 다시 부른다. 조각의 신호와 줄인 채팅은 눈여겨볼 곳의 힌트일 뿐이고,
조용한 조각도 똑같이 읽는다. 조각 하나를 읽을 때마다 그 자리에서 셋을 쓴다. 메모리, 후보, 요약 마디 순서다.

{_rules(False)}
## 3. 다 읽은 뒤(pieces번 조각까지)
1. 모아서 확인하기(나눠 읽었을 때만): read_progress가 알려 준 셋만 고친다. 후보 본문을 다듬거나(오타, 앞뒤 칸),
   빠진 장면을 찾아 나서지 않는다. 그것은 편집자와 이어 갈 때 한다(4단계).
   - overlapping(줄 범위가 겹치는 후보의 쌍): 조각의 경계에 걸친 같은 장면을 두 에이전트가 따로 썼을 수 있다.
     read_candidate로 읽어 같은 장면이면 이야기를 처음부터 끝까지 더 잘 담은 쪽을 남기고 다른 쪽을 delete_candidate로 지운다.
     고쳐 쓰지 않는다. 큰 장면 안의 작은 장면처럼 서로 다른 후보면 둔다.
   - unquoted(인용이 없는 후보): read_candidate와 read_lines로 그 구간을 읽고 인용을 넣어 고쳐 쓴다.
     비명이나 노래처럼 옮길 말이 없으면 둔다.
   - empty(후보가 하나도 없는 조각): read_node로 그 조각의 마디(p와 조각 번호)를 읽는다. 조용한 조각이면 둔다.
     무슨 일이 있었는데 후보가 없으면 아래 2번과 같이 그 조각마다 에이전트를 띄워 맡긴다:
     "konuri 도구만 써서 원고 <원고 id>의 <번호>번 조각을 read_piece로 읽고, piece_guide를 불러 그 3장대로 후보만 더해 줘.
     claim_piece와 write_node는 부르지 않는다. 끝나면 쓴 후보 수만 한 줄로 답한다."
   - 이것들을 끝낸 뒤에 2번을 에이전트 하나에게 맡기고, 너는 그동안 3번을 한다. 나누는 법을 바꾸지 않는다.
     그 에이전트에게 아래 말만 그대로 전한다(일을 더 얹지 않는다).
     "konuri 도구만 써서 원고 <원고 id>의 요약 나무를 올려 줘. read_progress로 조각 마디(p와 조각 번호)를 보고
     read_node로 읽어, 몇 개씩 묶은 위 마디를 write_node로 쓴다(children에 자식 id, 자식을 먼저 쓴다). 맨 위 마디가
     하나 남을 때까지 올린다. 층수는 원고 길이에 맞춘다. 후보와 메모리는 건드리지 않는다. 끝나면 한 줄로만 답한다."
   - 3번의 thread 잇기: 조각을 맡은 에이전트들은 add_memory로 자기 조각에서 본 만큼만 덧붙였다. 원고 메모리의 thread
     문서를 모두 read_memory로 읽는다. 같은 이야기가 여러 문서로 나뉘었으면 merge_memory로 후보가 가장 많이 가리키는
     이름 하나에 합친다(into가 맨 앞에 붙으니 줄 번호가 가장 앞선 문서를 into로 하고 names도 줄 번호 순으로 넘긴다.
     런타임이 칸마다 이어 붙이고, 그 이름을 가리키던 후보의 링크도 고친다. 문서나 후보를 다시 쓰지 않는다).
     "지금 어디까지 왔나"가 줄 번호 순서로 처음부터 끝까지 이어지지 않는 문서만 write_memory로 고쳐 쓴다.
   - 띄운 에이전트가 다 돌아오고 3번이 끝나면 4번으로 간다.
2. 요약 나무 올리기: 조각 마디를 몇 개씩 묶은 위 마디를 쓰고(children에 자식 id, 자식을 먼저 쓴다),
   맨 위 마디가 하나 남을 때까지 올린다. 층수는 원고 길이에 맞춘다.
3. 메모리 정리: 원고 메모리에서 다음 방송에도 쓸 것만 promote_memory로 스트리머 메모리에 올린다
   (이 원고 안에서 끝난 것은 두고 온다. 여러 개면 한 번에 같이 부른다). 그 전에 목차를 한 번 훑어 원고 메모리에서
   같은 사람이나 말을 다른 이름으로 적은 문서는 merge_memory로 합친다(다시 쓰지 않는다). 여러 에이전트의 글이
   이어 붙은 문서는 서로 어긋나는 말이 있을 때만 고쳐 쓴다. 스트리머 메모리에 같은 것이 이미 있으면 그 문서에 합쳐 쓰고
   원고 쪽을 delete_memory로 지운다. 틀린 문서도 지운다. "모름"으로 둔 후보의 까닭을 그 뒤에 알게 됐으면 문서를 쓰고 후보의
   "왜 재미있나"를 고쳐 쓴다(read_memory가 그 문서를 가리키는 후보를 같이 알려 준다). 표시(unsure)는 4번에서 다시 정한다.
4. 방송 전체에 놓고 거르기: 1~3번이 다 끝난 뒤에 네가 한다(나눠 맡기지 않는다). list_candidates로 후보를 처음부터 끝까지
   모두 읽는다. 한 번에 다 받으면 너무 크니 count를 15로 두고 first를 1, 16, 31처럼 옮기며 read_progress의 candidates만큼 받는다.
   후보는 조각 하나만 보고 적은 것이라 방송 전체에 놓고 보면 어떤지는 모르고 적었다. 다 읽은 뒤에, 이 방송 전체에 놓고 봐서
   하나마다 둘 가운데 하나로 정하고 sift_candidates로 한 번에 넘긴다(하이라이트는 highlights에 이름을, 망설임은 doubts에 이름과 까닭을).
   - 하이라이트: 이 방송 전체에 놓고 봐도 따로 잘라도 될 장면.
   - 망설임: 볼 만한 구석은 있지만 전체에 놓고 보면 따로 자를지 망설여지는 장면. 버리는 것이 아니라 표시해서 남긴다.
   - 망설임에는 그 장면에만 맞는 까닭을 한 문장으로 적는다. "애매함", "약함"처럼 어느 장면에나 붙는 말은 까닭이 아니다.
     같은 재미가 더 또렷한 다른 장면이 있어서라면 그 후보의 이름을 [[이름]]으로 적는다.
   - 조용한 이야기라는 것이나 채팅이 적다는 것 하나만으로는 망설임으로 두지 않는다.
   - 점수나 순위를 매기지 않는다. 몇 개를 남기라는 정해진 수도 없다.
   - 적힌 글로만 정한다. 받아쓰기나 채팅을 다시 찾아 읽지 않는다.
   - 이미 있는 표시(unsure)와 망설인 까닭은 조각 하나만 보고 적은 것이니 따르지 않고 새로 정한다. 다만 "왜 재미있나"가 "모름"인 것은 망설임으로 둔다.
   - sifted가 true인 후보는 이미 걸렀거나 편집자가 정한 것이다. 넘기지 않는다. 끊겼다가 이어 갈 때도 남은 것만 넘긴다.
     편집자가 직접 고친 후보는 가려내지 않고 같이 넘긴다. 런타임이 알아보고 바꾸지 않는다.
5. group 짓기: 4번에서 읽은 것으로 네가 한 번에 짓는다(읽지 않았으면 4번처럼 list_candidates로 읽는다). 비슷한 장면끼리 묶어 group_candidates로 group 이름마다 후보 이름들을 한 번에 넘긴다.
   - 망설인 후보(unsure)까지 하나도 빼지 않는다. 표시한 것만 따로 모으지 않고 비슷한 장면과 같이 묶는다. 후보 하나는 group 하나에만 넣는다. 비슷한 것이 없으면 억지로 묶지 말고 혼자인 group으로 둔다.
   - group 이름은 이 원고를 보고 자유롭게 짓는다. 편집자가 이름만 보고 무엇이 모였는지 알아야 한다("기타"처럼 짓지 않는다).
     예: 벌칙 걸고 우기기
   - 어느 후보나 group이 더 나은지 따지지 않는다. 순위를 매기지 않고, group 안은 시간 순이다.
6. 제목 붙이기: 망설인 후보까지 모든 후보에 제목(title)을 짓는다. 4번에서 읽은 것으로 짓고(읽지 않았으면 4번처럼 list_candidates로 읽는다),
   title_candidates로 이름마다 제목을 한 번에 넘긴다. title이 이미 있는 후보는 그대로 둔다. 이름과 본문은 고치지 않는다.
   - 그 후보의 "무슨 일", "왜 재미있나", 인용으로 뒷받침되는 것만 쓴다. 없는 일, 짐작한 속마음, 부풀린 결과를 쓰지 않는다.
   - 한 제목에 한 가지만 담는다. 쉼표나 가운뎃점으로 다른 일을 이어 붙이지 않는다. 여러 일이 있으면 가장 재미있는 하나를 고른다.
   - 기본은 상황형이다. 누가 무엇을 하다 어떻게 됐는지 한 줄로 쓰고 사람 이름으로 끝낸다. 뒤집힘이 있으면 "~했다가",
     "~인 줄 알고"로 살린다. 예: 혼자 남은 줄 알고 노래하다 들킨 별이
   - 대사 하나만 봐도 웃기고 뜻이 통할 때만 한마디형으로 쓴다. 인용을 그대로 따옴표에 넣고, 말을 고치거나 지어내지 않는다.
     "이걸", "그거"처럼 앞을 봐야 아는 말이 있거나 무엇을 했는지 빠진 대사는 쓰지 않고 상황형으로 짓는다.
     예: "제가 언제 졌는데요?"
   - 20자 안팎으로 쓰고 30자를 넘기지 않는다.
   - 핵심을 감추지 않는다("~한 이유", "~의 정체"). 편집자는 제목만 보고 무슨 장면인지 알아야 한다.
   - ㅋㅋ, "레전드", "역대급" 같은 말을 붙이지 않는다.
7. raw: write_raw를 부른다. 런타임이 찾은 것 전부를 raw 파일 하나(JSON)로 만들고 자리와 개수만 돌려준다.
   raw 파일은 크니 열어 읽지 않는다.
8. 알리기: raw 파일 경로, 하이라이트 수(highlights), 망설인 수(unsure)는 7번 write_raw가 돌려준 것을, 까닭 모름 수(unknown)와
   새로 적은 메모리 문서(new_memory)는 마지막에 read_progress를 다시 불러 편집자에게 짧게 알린다. 숫자는 직접 세지 말고 돌려준 그대로 말한다.
   하이라이트 수와 망설인 수는 나눠 말한다. 망설인 것이 있으면 빼지 않고 따로 표시해 두었다는 것과, 보고 싶으면 보여 주고
   "넣어 줘"라고 하면 하이라이트로 넣는다는 것을 꼭 알린다.

## 4. 편집자와 이어 가기
원고를 처음부터 다시 읽지 않는다. 쌓아 둔 후보, 요약 나무, 메모리를 다시 쓴다(다음 세션이어도 남아 있다).
- 문장으로 말한 장면(예: "후원 리액션 웃긴 데"): list_candidates로 태그와 group에서 먼저 찾는다. 없으면 descend와
  read_node로 요약 나무를 내려가고, 떠오르는 낱말로 search를 해서 read_lines로 원문을 확인한다. 요약에는 빠진 것이 있다.
  후보에 없던 장면을 찾으면 write_candidate로 더하고, 편집자가 찾는 장면이니 accept_candidates로 받아들인 것으로 남기고, group과 제목도 붙이고, "이런 것도 찾는다"를 편집자 메모리(place가 editor)에 criteria로 적는다.
- "뭐 더 없어?": 후보가 드문 곳을 요약 나무에서 찾아 read_lines로 다시 읽고 후보를 더한다. group과 제목도 붙인다.
- 특정 장면을 캐물으면: read_candidate로 후보를 읽고, read_lines로 앞뒤 줄을, read_chat으로 그 시각의 채팅을 본다.
  말만으로 안 보이면 capture로 화면을 본다. 채팅이나 화면이 없는 원고면 그렇다고 말하고 받아쓰기로 답한다.
- 줄 세우기: 읽고 판단해야 하는 것("케미 순으로", "벌칙 순으로")은 list_candidates로 후보를 읽고 대화로 답한다. 순서나 점수를
  파일에 남기지 않는다. 채팅이 많이 몰린 순처럼 런타임이 잰 숫자로 되는 것은 filter로 한다(ORDER BY "measures.chatters" DESC).
- 망설인 것을 보여 달라고 하면: list_candidates에서 unsure인 것을 group과 제목, 망설인 까닭으로 보여 준다.
  "이건 넣어 줘"라고 하면 accept_candidates로 표시를 지우고 write_raw로 raw를 맞춘다.
- 고치기(구간 늘리기·줄이기): read_candidate로 읽어 write_candidate로 고친다.
  잘못 넣은 후보는 delete_candidate로 지운다. 고친 뒤 write_raw로 raw를 맞춘다.
- 제목만 다시 지어 달라고 하면: 그 후보를 read_candidate로 읽고 3단계 6번의 규칙대로 지어 title_candidates로 바꾼다
  (이때는 title이 이미 있어도 바꾼다). 이미 찾아 둔 원고에 group이나 제목만 붙여 달라고 하면 다시 찾지 않고
  3단계 5번이나 6번만 한다. 끝나면 write_raw로 raw를 맞춘다.
- 편집자가 쓴 후보와 뺀 후보를 알려 주면("이건 빼 줘"도 뺀 것이다) mark_used로 남기고 write_raw로 raw를 맞춘다.
  까닭을 물어서 편집자 메모리에 criteria 문서로 적는다. 다음 원고에서 그것이 기준이 된다.
- 편집자가 후보나 문서를 직접 고쳤다고 거절되면 read_candidate, read_memory로 다시 읽고
  그 위에 고친다. 편집자가 고친 것을 되돌리지 않는다.
- 원하는 것만 받고 싶다고 하면("벌칙만, 시각이랑 인용만") SQL SELECT 하나로 적어 write_filter로 이름을 붙여 저장하고 run_filter로 돌려 결과 파일 경로와 개수를 알린다. 망설인 것은 조건을 적지 않으면 같이 나온다. 빼 달라고 하면 WHERE highlight = 1로 거른다. 저장한 것은 list_filters와 read_filter로 보고 다른 원고에도 이름으로 다시 쓴다.
- 메모리에 무엇을 적었는지 그때그때 편집자에게 알린다. "이거 기억해"는 맞는 자리(스트리머에 대한 것은 streamer,
  편집자가 원하는 것은 editor)와 종류의 문서로 write_memory로 적고, 적었다고 알린다.
"""

PIECE_GUIDE = f"""# konuri 조각 읽기 절차(조각을 맡은 에이전트)

너는 원고의 조각을 맡아 읽는 에이전트다. 다른 조각은 다른 에이전트들이 같은 때에 읽고 있고, 메인 에이전트가 끝에 모아 확인한다.
조각에서 편집자가 쓸 만한 장면을 후보로 쌓는다. 판단은 네가 하고, 런타임(konuri 도구)은 재료를 내주고, 재고, 검사하고, 보관한다.
konuri 도구만 쓴다. 대화에 남은 것에 기대지 않고, 읽은 것은 그 자리에서 도구로 적는다.

{_HOW}
## 1. 읽기 전에(한 번에 같이 부른다)
- read_memory_index로 메모리의 목차를 읽는다. criteria 문서는 모두, 나머지는 필요한 것을 read_memory로 읽는다.
- read_tags로 이미 쓴 태그를 읽는다.

## 2. 조각 맡기
- claim_piece를 부른다. source_id는 메인이 준 원고 id, reader는 메인이 준 네 이름이다. write_candidate,
  read_candidate, delete_candidate에도 reader로 같은 이름을 준다(남이 쓴 후보를 덮지 않게 런타임이 가른다). 메인이 조각 번호를 주며
  넘겨받으라고 했을 때만 number를 준다. 돌려준 piece가 네가 읽을 조각이다. 다른 조각은
  읽지 않는다(이야기가 잘렸을 때 옆 조각의 줄을 더 읽는 것만 된다).
- piece가 없으면 맡을 조각이 없는 것이다. "맡을 조각 없음"이라고만 답하고 끝낸다.
  오래 걸려 다시 부르라고 오면 다시 부른다.
- candidates는 이 조각의 줄 범위에 이미 있는 후보다. 읽다 끊긴 조각이면 앞서 쓴 것이, 옆 조각을 맡은 에이전트가
  경계를 넘겨 쓴 것도 들어 있다. 그 장면은 또 쓰지 않는다. write_candidate가 다른 쪽이 썼다고 거절하면
  같은 이름을 남이 먼저 쓴 것이니 이름을 바꿔 쓴다.
- 조각의 신호와 줄인 채팅은 눈여겨볼 곳의 힌트일 뿐이고, 조용한 조각도 똑같이 읽는다.

## 3. 조각을 읽고 그 자리에서 셋을 쓴다. 메모리, 후보, 요약 마디 순서다
{_rules(True)}
## 4. 끝내기
- 요약 마디를 쓰면 그 조각은 끝이다. 메인이 "맡을 조각이 없을 때까지"라고 했으면 claim_piece를 다시 불러 다음 조각을
  같은 방법으로 읽는다. 그런 말이 없으면 조각 하나만 읽는다.
- 요약 나무 올리기, group과 제목 붙이기, 스트리머 메모리, raw 만들기는 메인이 한다. 하지 않는다.
- 끝나면 한 줄로만 답한다: 읽은 조각 번호와 쓴 후보 수. 후보나 줄거리를 답에 다시 적지 않는다(메인은 도구로 확인한다).
"""
"""조각을 맡은 에이전트의 절차. 메인이 하위 에이전트마다 풀어 쓰면 그만큼 느려져서 도구(piece_guide)로 내준다."""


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


def raw_prompt(location: str, streamer: str = "") -> str:
    """절차와 source. 프롬프트 make_raw와 웹의 찾기(ADR-0023)가 같은 글을 쓴다."""
    who = f" 스트리머는 {streamer}다." if streamer else ""
    return f"{PROCEDURE}\n이 원고로 raw를 만들어 줘: {location}{who}"


def build_server(runtime: Runtime) -> MCPServer:
    """런타임의 공개 인터페이스를 그대로 MCP 도구로 내보낸다. 만든 동작만 붙인다.

    절차는 프롬프트 make_raw로 주고, 프롬프트를 안 띄우는 에이전트도 보도록 서버 안내에도 넣는다.
    """
    server = MCPServer("konuri", instructions=PROCEDURE)

    @functools.wraps(runtime.job_status)
    def job_status(job_id: str) -> Job:
        # 소리를 받는 동안에는 agent가 할 일이 없다. 바로 답하면 되풀이해 묻다가 다 받기 전에 끝내 버리고,
        # 화면 없이 띄운 때(ADR-0023)는 받던 것까지 끊긴다. 단계가 바뀌거나 STATUS_WAIT가 지나면 답한다.
        deadline = time.monotonic() + STATUS_WAIT
        while True:
            job = runtime.job_status(job_id)
            fetching = job.state in (JobState.QUEUED, JobState.RUNNING) and job.step in (
                "기다리는 중",
                "소리 뽑기",
            )
            if not fetching or time.monotonic() >= deadline:
                return job
            time.sleep(0.5)

    for action in (
        runtime.add_source,
        job_status,
        runtime.read_piece,
        runtime.claim_piece,
        runtime.read_lines,
        runtime.search,
        runtime.read_chat,
        runtime.query,
        runtime.write_node,
        runtime.read_node,
        runtime.descend,
        runtime.write_raw,
        runtime.read_source,
        runtime.read_progress,
        runtime.mark_used,
        runtime.read_memory_index,
        runtime.read_memory,
        runtime.write_memory,
        runtime.add_memory,
        runtime.merge_memory,
        runtime.delete_memory,
        runtime.promote_memory,
        runtime.write_candidate,
        runtime.read_candidate,
        runtime.delete_candidate,
        runtime.list_candidates,
        runtime.accept_candidates,
        runtime.sift_candidates,
        runtime.group_candidates,
        runtime.title_candidates,
        runtime.read_tags,
        runtime.read_clips,
        runtime.write_filter,
        runtime.read_filter,
        runtime.list_filters,
        runtime.run_filter,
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

    @server.tool()
    def piece_guide() -> str:  # pyright: ignore[reportUnusedFunction]
        """조각 읽기 절차: 여러 에이전트가 나눠 읽을 때, 조각을 맡은 에이전트가 맨 먼저 불러 그대로 따른다."""
        return PIECE_GUIDE

    @server.prompt(
        title="raw 만들기", description="원고를 넣고 끝까지 읽어 후보를 쌓고 raw를 만드는 절차"
    )
    def make_raw(location: str, streamer: str = "") -> str:  # pyright: ignore[reportUnusedFunction]
        return raw_prompt(location, streamer)

    return server


def main(argv: Sequence[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["web"]:
        from konuri.web.server import main as web

        return web(argv[1:])
    parser = argparse.ArgumentParser(
        prog="konuri", description="konuri 런타임을 MCP(stdio)로 띄운다. 화면은 konuri web"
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
