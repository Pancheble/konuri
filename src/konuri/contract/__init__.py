"""런타임의 공개 인터페이스가 주고받는 타입과 작업 폴더 구조.

말은 GLOSSARY.md를 따른다. 시각은 원고 처음부터 센 초(float)다.
공개 인터페이스(동작)는 `konuri.runtime.Runtime`, 플러그인 자리는 `konuri.contract.plugins`,
작업 폴더 구조는 `konuri.contract.workspace`와 docs/workspace.md에 있다.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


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
    """원고. 영상 주소나 영상 파일 하나."""

    id: str
    kind: SourceKind
    location: str
    streamer: str | None = None
    platform: str | None = None
    """플랫폼 주소면 "chzzk"나 "soop". 가져온 뒤에 채워진다."""
    channel: str | None = None
    """플랫폼 채널 id. 가져온 뒤에 채워진다."""
    channel_name: str | None = None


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
    """실패한 이유와 대안(예: "파일로 넘겨 주세요")."""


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


@dataclass(frozen=True)
class Highlight:
    """하이라이트. 에이전트는 줄 번호로 쓰고, 런타임이 시각과 링크를 채운다(ADR-0007)."""

    lines: LineRange
    description: str
    """한 줄 설명."""
    reason: str
    """고른 이유."""
    quote: str | None = None
    """인용한 말. 런타임이 원문에 있는지 맞춰 본다."""
    start: float | None = None
    end: float | None = None
    link: str | None = None
    """원고의 그 시각으로 가는 링크(플랫폼 주소일 때)."""
    used: bool = False
    """편집자가 최종 편집에 썼다고 알려 줬다."""


@dataclass(frozen=True)
class Topic:
    title: str
    highlights: list[Highlight]


@dataclass(frozen=True)
class Digest:
    """정리: 주제마다 하이라이트를 묶고 번외를 따로 둔 마크다운 문서."""

    topics: list[Topic]
    extras: list[Highlight] = field(default_factory=list[Highlight])
    """번외: 어느 주제에도 들지 않는 하이라이트."""


class MemoryPlace(StrEnum):
    """메모리의 자리. 스트리머 메모리와 편집자 메모리는 원고의 스트리머마다 따로 있다."""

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
    """원고 메모리에서 올린 문서면 원래 원고 id."""
    linked_from: list[MemoryEntry] = field(default_factory=list[MemoryEntry])
    """이 문서를 `[[이름]]`으로 가리키는 문서들. 읽을 때 런타임이 채우고, 쓸 때는 보지 않는다."""
