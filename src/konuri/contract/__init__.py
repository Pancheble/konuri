"""런타임의 공개 인터페이스가 주고받는 타입과 작업 폴더 구조.

말은 GLOSSARY.md를 따른다. 시각은 원고 처음부터 센 초(float)다.
공개 인터페이스(동작)는 `konuri.runtime.Runtime`, 플러그인 자리는 `konuri.contract.plugins`,
작업 폴더 구조는 `konuri.contract.workspace`와 docs/workspace.md에 있다.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

CONTRACT_VERSION = 11
"""공개 인터페이스(타입, 도구, 작업 폴더 파일)의 모양이 바뀔 때마다 올리는 숫자. 1단계(v0.2.0)까지는 상수가 없었고 1로 친다.

2: 후보에 나오는 사람(`Candidate.people`)이 더해졌다.
3: raw(`Runtime.write_raw`, 원고 폴더의 raw.json, `RawFile`)가 더해졌다.
4: 정리(`Runtime.read_digest`, `Runtime.write_digest`, `Progress.digest`, digest.md, digest.seen, 정리 템플릿)가 빠졌다.
   `Runtime.mark_used`는 아무것도 돌려주지 않는다. MCP 프롬프트 make_digest는 make_raw가 됐다.
5: raw가 원고 폴더의 파일을 베끼지 않고 가리킨다(ADR-0019). 후보의 `transcript`, `windows`, `chat`은 그 파일의
   줄 번호 범위 목록이 됐고 `body`는 빠지고 `file`이 들어왔다. 맨 위에 `files`가 들어왔고 `memory`는 문서 전부다.
   raw가 가리키는 원고 폴더의 파일(transcript.jsonl, chat.jsonl, measures.jsonl, clips.jsonl, captions.jsonl,
   media/audio.wav, captures/, candidates/)의 모양과 줄 순서도 이 숫자에 든다.
6: filter(ADR-0021)가 더해졌다. 작업 폴더의 filters/<이름>.sql, source 폴더의 filtered/<이름>.json(`FilteredFile`),
   filter가 쓰는 `candidates` 표의 열 이름과 함수(has, is_empty)가 이 숫자에 든다. 모양은 docs/filter.md에 있다.
7: candidate에 제목(`Candidate.title`)이 더해졌다. candidate 파일의 머리, raw의 candidate, filter의 `candidates` 표에
   `title`이 나온다. 있던 이름은 그대로다. `Runtime.title_candidates`로만 바뀐다.
8: 점수 없이 찾는다(ADR-0025). candidate에 `group`이 더해졌고(파일의 머리, raw, filter의 표) `Runtime.group_candidates`로만
   바뀐다. 넣을지 망설인 candidate에는 `unsure`가 붙고(파일의 머리), 다 찾은 뒤 `Runtime.sift_candidates`가 방송 전체에 놓고 다시 정한다.
   그렇게 정했거나 `Runtime.accept_candidates`로 받아들인 candidate에는 `sifted`가 붙어 거르기가 다시 돌리지 않는다. highlight는 그 표시가
   없는 candidate이고 raw와 filter의 `highlight`가 이것을 말한다. `RawFile.unsure`가 더해졌다. 까닭 모름(`unknown`)은 "왜 재미있나" 칸의 "모름"으로 센다.
   `Runtime.list_candidates`는 시작 순이고 group으로 거르며 나눠 받는다(item, min_score, by가 빠졌다).
   `Progress`에서 `highlights`와 `ranked`가 빠지고 `grouped`, `titled`, `sifted`가 들어왔다. MCP 도구에서 read_rubric, score_candidates,
   rank_candidates가 빠졌다. raw와 filter의 점수 열은 그대로 있다.
9: 점수와 태그가 빠졌다(ADR-0025). candidate와 raw와 filter의 표에서 `tags`, `scores`, `categories`, `no_match`, `rank`가, raw의 맨 위에서
   `tags`와 `rubric`이 빠졌다. candidate 파일의 머리에 적혀 있던 `tags`, `scores`, `no_match`, `rank`는 읽지 않지만 고쳐 써도 지우지 않는다.
   없어진 열을 부르는 filter는 돌지 않고 대신 쓸 것을 알린다. `Runtime.read_rubric`, `score_candidates`, `rank_candidates`, `read_tags`,
   `RubricItem`, `TagCount`, `list_candidates`의 tag, 작업 폴더의 templates/rubric/이 빠졌다(있던 폴더는 그대로 둔다).
10: source와 candidate에 number가 붙는다(ADR-0026). source.json과 candidate 파일의 머리, raw의 source와 candidate, filter의 `candidates` 표에
   `number`가 더해졌다. 있던 이름은 그대로다. `Source`와 `Candidate`에는 이 칸이 없다: 이 타입은 agent가 받는 도구의 모양이 되고,
   찾는 절차가 받는 것은 바꾸지 않는다(ADR-0007, ADR-0012). `Runtime.number_candidates`가 더해졌다(MCP 도구가 아니다).
11: source에 방송 제목이 붙는다. source.json과 raw의 source에 `title`이 더해졌다(모르면 raw에서 null). 있던 이름은 그대로다. number처럼
   `Source`에는 이 칸이 없다. `Runtime.label_source`, `Runtime.title_source`가 더해졌다(MCP 도구가 아니다).
"""


class NotYetImplemented(NotImplementedError):
    """아직 만들지 않은 동작을 불렀다."""

    def __init__(self, action: str) -> None:
        super().__init__(f"아직 없음: {action}")
        self.action = action


@dataclass(frozen=True)
class LineRange:
    """받아쓰기 줄 번호 범위. 처음과 끝을 모두 포함한다."""

    first: int
    last: int

    def __post_init__(self) -> None:
        if self.first < 1 or self.last < self.first:
            raise ValueError(f"줄 범위가 잘못됐어요: {self.first}~{self.last}")


class SourceKind(StrEnum):
    URL = "url"
    FILE = "file"


@dataclass(frozen=True)
class Source:
    """원고. 치지직이나 숲의 다시보기 링크 하나(ADR-0027). 전에 넣은 영상 파일과 유튜브도 그대로 읽힌다."""

    id: str
    kind: SourceKind
    location: str
    streamer: str | None = None
    platform: str | None = None
    """플랫폼 주소면 "chzzk"나 "soop". 가져온 뒤에 채워진다."""
    channel: str | None = None
    """플랫폼 채널 id. 가져온 뒤에 채워진다."""
    channel_name: str | None = None
    captions_as_transcript: bool = False
    """자막을 받아쓰기로 써 달라고 했는지. 이제 자막을 받지 않아서 켜도 엔진이 돈다."""
    captions: str | None = None
    """전에 유튜브에서 받아 둔 한국어 자막의 종류: "manual"(사람이 올린 것)이나 "auto"(자동). 새 원고는 None이다."""


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class Job:
    """원고 하나를 처리하는 작업. 원고 넣기는 바로 돌아오고, 에이전트가 상태를 물어본다."""

    id: str
    source_id: str
    state: JobState
    step: str = ""
    """지금 하는 일(예: "받아쓰기 40%")."""
    error: str | None = None
    """실패한 이유."""
    pieces_ready: int = 0
    """지금 읽을 수 있는 조각: 1번부터 이 번호까지. 받아쓰는 동안 늘어난다. 한 번 준비된 조각은 끝까지 그대로다."""
    pieces: int | None = None
    """조각 수. 받아쓰기가 끝나야 정해진다. None이면 아직 받아쓰는 중이다."""


@dataclass(frozen=True)
class TranscriptLine:
    """받아쓰기 한 줄. 원문은 자동으로 고치지 않는다(ADR-0006)."""

    number: int
    start: float
    end: float
    text: str
    speaker: str | None = None
    """화자 분리를 못 하면 None."""
    uncertain: bool = False
    """받아쓰기 엔진이 자신 없어 한 줄."""


@dataclass(frozen=True)
class ChatMessage:
    """채팅 한 개. time은 원고의 재생 시각이다."""

    time: float
    author: str
    text: str
    amount: int | None = None
    """후원 크기. 치지직은 원, 숲은 별풍선 개수라 단위가 다르다. 후원이 아니면 None."""


@dataclass(frozen=True)
class RepeatedChat:
    """같은 말을 묶어 센 채팅(예: "ㅋㅋ" × 132)."""

    text: str
    count: int


@dataclass(frozen=True)
class CondensedChat:
    """조각에 넣는 줄인 채팅. 원문 채팅은 `Runtime.read_chat`으로 꺼낸다.

    채팅은 장면보다 늦으니 채팅 시각에서 25초 당긴 장면 시각으로 조각에 붙인다.
    samples의 time은 당기지 않은 원문 채팅 시각이다.
    """

    repeats: list[RepeatedChat] = field(default_factory=list[RepeatedChat])
    samples: list[ChatMessage] = field(default_factory=list[ChatMessage])
    """구간의 대표 채팅."""
    burst_words: list[str] = field(default_factory=list[str])
    """그 구간에만 튀는 낱말."""


@dataclass(frozen=True)
class Piece:
    """조각: 에이전트가 한 번에 읽는 재료 덩어리."""

    number: int
    lines: list[TranscriptLine]
    chat: CondensedChat
    signals: list[str] = field(default_factory=list[str])
    """신호 머리말. 말로 적는다(예: "줄 120~135에 채팅이 몰림"). 점수로 합치지 않는다(ADR-0007)."""


@dataclass(frozen=True)
class Claim:
    """맡은 조각. 여러 에이전트가 나눠 읽을 때 `Runtime.claim_piece`가 돌려준다(ADR-0015)."""

    piece: Piece | None
    """맡은 조각. 맡을 조각이 없으면(남은 조각을 다 맡았거나 읽었다) None이다."""
    candidates: list[str] = field(default_factory=list[str])
    """이 조각의 줄 범위에 이미 있는 후보 이름. 읽다 끊긴 조각을 다시 맡았으면 여기 남아 있다."""


@dataclass(frozen=True)
class Reading:
    """누가 맡아 읽고 있는 조각. 맡았는데 아직 요약 마디가 없는 조각이다."""

    piece: int
    reader: str
    """맡은 에이전트의 이름(`Runtime.claim_piece`에 준 reader). 이 조각은 번호를 줘서 불러야 넘겨받는다."""


@dataclass(frozen=True)
class SearchResult:
    """재료 검색 결과: 낱말이 나온 받아쓰기 줄과 채팅."""

    lines: list[TranscriptLine]
    chat: list[ChatMessage]


@dataclass(frozen=True)
class QueryResult:
    """재료에 읽기 전용 SQL로 물은 결과."""

    columns: list[str]
    rows: list[list[Any]]
    truncated: bool
    """줄 수 상한 때문에 뒤가 잘렸으면 True. 구간을 좁히거나 집계해서 다시 묻는다."""


@dataclass(frozen=True)
class Capture:
    """화면 캡처 모음. 캡처 여러 장을 한 장에 모은 이미지 하나다."""

    image: Path
    """모음 이미지 파일(PNG)."""
    times: list[float]
    """캡처마다 원고의 시각(초). 이미지에서 왼쪽에서 오른쪽, 위에서 아래 순서와 같다."""


@dataclass(frozen=True)
class SummaryNode:
    """요약 나무 마디. 요약은 에이전트가 쓰고 런타임이 보관한다.

    children이 비어 있으면 맨 아래 요약이고, 그 아래는 lines 범위의 받아쓰기 줄이다.
    """

    id: str
    summary: str
    lines: LineRange
    children: list[str] = field(default_factory=list[str])
    """자식 마디의 id."""


class MemoryPlace(StrEnum):
    """메모리의 자리. 스트리머 메모리와 편집자 메모리는 원고의 스트리머마다 따로 있다."""

    # 위의 글은 찾는 agent가 읽는 도구의 설명에 들어가서 그대로 둔다(#231). 지금 편집자 메모리는 작업 폴더에 하나다(ADR-0028).

    STREAMER = "streamer"
    EDITOR = "editor"
    SOURCE = "source"


class MemoryKind(StrEnum):
    """메모리 문서의 종류. 읽을 때 어떻게 쓰이나로만 나눈다(ADR-0011)."""

    PERSON = "person"
    TERM = "term"
    CRITERIA = "criteria"
    THREAD = "thread"


@dataclass(frozen=True)
class MemoryEntry:
    """목차 한 줄: 메모리 문서 하나의 이름, 종류, 한 줄 설명."""

    place: MemoryPlace
    name: str
    kind: MemoryKind
    description: str


@dataclass(frozen=True)
class MemoryDoc:
    """메모리 문서. 문서 하나에 사실 하나이고 마크다운 파일 하나다.

    body는 종류의 템플릿에 있는 칸(`## 칸 이름`)을 다 채운다. 다른 문서는 `[[이름]]`으로 가리킨다.
    """

    name: str
    kind: MemoryKind
    description: str
    """한 줄 설명."""
    body: str
    source: str | None = None
    """이 문서를 처음 적은 원고 id. 스트리머·편집자 메모리의 문서에 런타임이 붙이고, 고쳐 써도 남는다."""
    linked_from: list[MemoryEntry] = field(default_factory=list[MemoryEntry])
    """이 문서를 `[[이름]]`으로 가리키는 문서들. 읽을 때 런타임이 채우고, 쓸 때는 보지 않는다."""
    candidates: list[str] = field(default_factory=list[str])
    """이 문서를 `[[이름]]`으로 가리키는 이 원고의 후보 이름. 읽을 때 런타임이 채운다."""


@dataclass(frozen=True)
class Candidate:
    """후보: 쓸 만할 수 있다고 따로 적어 둔 장면. 하나에 마크다운 파일 하나다(ADR-0012).

    body는 후보 템플릿에 있는 칸(`## 칸 이름`)을 다 채운다. 까닭을 못 대면 그 칸에 "모름"이라고 적는다.
    에이전트는 줄 번호로 쓰고, sifted부터 아래는 런타임이 채운다(쓸 때 넘긴 값은 보지 않는다).
    """

    name: str
    lines: LineRange
    body: str
    quote: str | None = None
    """인용한 말. 런타임이 줄 범위의 원문에 있는지 맞춰 본다."""
    people: list[str] = field(default_factory=list[str])
    """이 장면에 나오는 사람: 메모리의 person 문서 이름. 글과 메모리로 짐작해 적고 모르면 비운다(화자 분리는 끈 채다).

    없는 person 문서를 가리키면 `Runtime.write_candidate`가 거절한다. `merge_memory`로 문서를 합치면 이름도 따라 바뀐다.
    """
    unsure: bool = False
    """따로 잘라도 될지 망설이며 넣었으면 True. 표시가 없는 후보가 하이라이트다(ADR-0025). 무엇 때문에 망설였는지는 body에 적는다.

    고쳐 써도 그대로다. `Runtime.sift_candidates`가 다시 정하고, 편집자가 넣어 달라고 하면 `Runtime.accept_candidates`로 지운다.
    """
    sifted: bool = False
    """하이라이트인지 다 정했으면 True: 방송 전체에 놓고 걸렀거나 편집자가 받아들였다. 거르기가 다시 돌리지 않는다."""
    used: bool | None = None
    """편집자의 판정: 최종 편집에 썼으면 True, 뺐으면 False. `Runtime.mark_used`로만 바뀐다."""
    title: str | None = None
    """후보의 제목. 다 찾은 뒤에 붙인다. `Runtime.title_candidates`로만 바뀐다. 이름과 달리 겹칠 수 있다."""
    group: str | None = None
    """비슷한 후보끼리 묶은 것의 이름. 다 찾은 뒤에 붙인다. `Runtime.group_candidates`로만 바뀐다."""
    start: float | None = None
    end: float | None = None
    link: str | None = None
    """원고의 그 시각으로 가는 링크(플랫폼 주소일 때)."""
    measures: dict[str, float | None] = field(default_factory=dict[str, float | None])
    """런타임이 구간에서 잰 숫자. 재료에 없는 것은 None.

    chatters(30초 창에서 채팅을 올린 사람 수의 최대), chat_surge(그 사람 수가 근처 평소의 몇 배인지, 최대),
    donations(후원 건수의 합), donation_amount(후원 크기의 합), loudness(가장 큰 1초의 크기, dBFS),
    loudness_surge(소리가 근처 평소보다 몇 dB 큰지, 최대).
    """
    missing_links: list[str] = field(default_factory=list[str])
    """`[[이름]]`으로 가리켰지만 아직 없는 메모리 문서나 후보. 받아 두지만 나중에 적을 것이다."""


@dataclass(frozen=True)
class RawFile:
    """만든 raw 파일의 자리와 개수. raw 전체는 돌려주지 않는다(모양은 docs/raw.md)."""

    path: Path
    candidates: int
    highlights: int
    """하이라이트(망설였다는 표시가 없는 후보) 수."""
    unsure: int
    """넣을지 망설인 후보 수. highlights와 더하면 candidates다."""


@dataclass(frozen=True)
class Filtered:
    """source 하나에 filter의 SQL을 돌려 걸러진 candidate. 파일을 쓰지 않는다(모양은 docs/filter.md)."""

    candidates: list[dict[str, Any]]
    """SELECT가 고른 열만, SELECT가 정한 순서로. raw의 key와 이름이 같은 열은 raw의 값 그대로다."""
    total: int
    """거르기 전 candidate 수."""


@dataclass(frozen=True)
class FilteredFile:
    """filter를 돌려 쓴 결과 파일의 자리와 개수. 결과 전체는 돌려주지 않는다(모양은 docs/filter.md)."""

    path: Path
    candidates: int
    """남은 candidate 수."""
    total: int
    """거르기 전 candidate 수."""


@dataclass(frozen=True)
class PastClip:
    """지난 클립 하나: 다른 날 방송에서 시청자나 스트리머가 잘라 올린 것. 메모리를 채울 때 읽는다(ADR-0011)."""

    number: int
    title: str
    created: str
    """만든 날(YYYY-MM-DD)."""
    duration: float
    chat: CondensedChat
    """그 구간의 줄인 채팅. samples의 time은 클립 처음부터 센 초다. 채팅을 받을 수 없으면 비어 있다."""


@dataclass(frozen=True)
class PastClips:
    """지난 클립 한 쪽. total이 전체 개수이고 clips는 그 가운데 물은 만큼이다."""

    total: int
    clips: list[PastClip]
    note: str = ""
    """클립이 없는 까닭(채널이 없는 원고, 받지 못함). 있으면 이 단계를 건너뛴다."""


@dataclass(frozen=True)
class Progress:
    """어디까지 했는지. 끊긴 뒤에는 이것과 메모리의 목차, 원고 메모리만 다시 읽고 이어 간다(ADR-0011)."""

    pieces: int
    """조각 수. 받아쓰는 동안은 지금까지 나온 조각 수라 늘어난다(끝났는지는 job_status의 pieces)."""
    next_piece: int | None
    """다음에 읽을 조각. 맨 아래 요약 마디가 덮지 않은 첫 조각이다. 다 읽었으면 None."""
    next_candidates: list[str]
    """다음 조각의 줄 범위에 이미 있는 후보 이름(읽다 끊겼으면 여기 남아 있다)."""
    candidates: int
    unknown: int
    """까닭 모름("왜 재미있나"를 "모름"으로 시작한 후보) 수."""
    sifted: int
    """방송 전체에 놓고 거르기까지 끝난 후보 수."""
    grouped: int
    """group을 붙인 후보 수."""
    titled: int
    """제목을 붙인 후보 수."""
    top_node: str | None
    """요약 나무가 맨 위 마디 하나로 모였으면 그 id."""
    new_memory: list[MemoryEntry]
    """이 원고에서 새로 적은 메모리 문서: 원고 메모리의 문서와, 이 원고가 처음 적은 스트리머·편집자 메모리의 문서."""
    broken: list[str]
    """머리를 읽을 수 없어 건너뛴 후보 파일. 편집자가 직접 고치다 깨진 것이다."""
    unread: list[int] = field(default_factory=list[int])
    """아직 아무도 맡지 않았고 요약 마디도 없는 조각. 받아쓰는 동안은 지금까지 나온 조각 가운데서다."""
    reading: list[Reading] = field(default_factory=list[Reading])
    """누가 맡았는데 아직 요약 마디가 없는 조각(읽는 중이거나 읽다 끊겼다)."""
    empty: list[int] = field(default_factory=list[int])
    """다 읽었는데(요약 마디가 있다) 그 줄 범위에 후보가 하나도 없는 조각."""
    overlapping: list[list[str]] = field(default_factory=list[list[str]])
    """줄 범위가 겹치는 후보 이름의 쌍. 조각의 경계에 걸친 같은 장면을 두 에이전트가 따로 썼을 수 있다."""
    unquoted: list[str] = field(default_factory=list[str])
    """인용이 없는 후보 이름. 옮길 말이 없는 장면(비명, 노래)이면 없어도 된다."""
