"""런타임의 공개 인터페이스. MCP 도구는 이것을 그대로 내보낸다(PRD "런타임의 공개 인터페이스").

런타임은 모델을 부르지 않는다(ADR-0001). 아직 만들지 않은 동작은 NotYetImplemented를 낸다.
"""

from collections.abc import Sequence
from pathlib import Path

from konuri.contract import (
    ChatMessage,
    Digest,
    Job,
    LineRange,
    NotYetImplemented,
    Piece,
    SearchResult,
    StreamerMemo,
    SummaryNode,
)
from konuri.contract.plugins import MaterialExtractor, ReferenceSource, SourceFetcher
from konuri.contract.workspace import Workspace


class Runtime:
    def __init__(
        self,
        workspace: Path,
        fetchers: Sequence[SourceFetcher] = (),
        extractor: MaterialExtractor | None = None,
        references: Sequence[ReferenceSource] = (),
    ) -> None:
        self.workspace = Workspace(workspace)
        self.fetchers = list(fetchers)
        self.extractor = extractor
        self.references = list(references)

    # 원고와 작업

    def add_source(self, location: str, streamer: str | None = None) -> Job:
        """원고 넣기: 주소 또는 파일 경로. 바로 돌아오고 처리는 작업으로 뒤에서 돈다."""
        raise NotYetImplemented("원고 넣기")

    def job_status(self, job_id: str) -> Job:
        """작업 상태 보기."""
        raise NotYetImplemented("작업 상태 보기")

    # 재료

    def read_piece(self, source_id: str, number: int) -> Piece:
        """조각 읽기(순서대로). number는 1부터 센다."""
        raise NotYetImplemented("조각 읽기")

    def read_lines(self, source_id: str, lines: LineRange) -> Piece:
        """조각 읽기(줄 범위로)."""
        raise NotYetImplemented("조각 읽기(줄 범위)")

    def search(self, source_id: str, query: str) -> SearchResult:
        """재료 검색: 받아쓰기와 채팅에서 낱말 찾기."""
        raise NotYetImplemented("재료 검색")

    def read_chat(self, source_id: str, start: float, end: float) -> list[ChatMessage]:
        """원문 채팅 읽기(시간 구간, 초)."""
        raise NotYetImplemented("원문 채팅 읽기")

    def capture(self, source_id: str, lines: LineRange) -> Path:
        """화면 캡처 꺼내기: 장면의 캡처를 한 장에 모은 이미지 파일."""
        raise NotYetImplemented("화면 캡처 꺼내기")

    # 요약 나무

    def write_node(self, source_id: str, node: SummaryNode) -> None:
        """요약 나무 마디 쓰기. 같은 id면 덮어쓴다."""
        raise NotYetImplemented("요약 나무 마디 쓰기")

    def read_node(self, source_id: str, node_id: str) -> SummaryNode:
        """요약 나무 마디 읽기."""
        raise NotYetImplemented("요약 나무 마디 읽기")

    def descend(self, source_id: str, node_id: str | None = None) -> list[SummaryNode]:
        """아래로 내려가기: 자식 마디. node_id가 None이면 맨 위 마디들.

        맨 아래 마디 밑은 read_lines(node.lines)로 원문 줄을 읽는다.
        """
        raise NotYetImplemented("요약 나무 아래로 내려가기")

    # 정리와 스트리머 메모

    def read_digest(self, source_id: str) -> Digest:
        """정리 읽기."""
        raise NotYetImplemented("정리 읽기")

    def write_digest(self, source_id: str, digest: Digest) -> Path:
        """정리 쓰기. 줄 번호를 시각과 링크로 바꾸고 인용을 맞춰 본 뒤 마크다운 파일로 둔다."""
        raise NotYetImplemented("정리 쓰기")

    def read_memo(self, streamer: str) -> StreamerMemo:
        """스트리머 메모 읽기. 없으면 빈 메모."""
        raise NotYetImplemented("스트리머 메모 읽기")

    def write_memo(self, memo: StreamerMemo) -> Path:
        """스트리머 메모 쓰기."""
        raise NotYetImplemented("스트리머 메모 쓰기")
