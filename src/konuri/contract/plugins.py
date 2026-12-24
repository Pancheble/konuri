"""플러그인 자리 세 가지: 원고 가져오기, 재료 뽑기, 참고 자료.

1단계에서는 konuri에 들어 있는 것만 끼운다.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from konuri.contract import ChatMessage, Source, TranscriptLine


@dataclass(frozen=True)
class Fetched:
    """가져온 원고. 채팅이 없는 사이트나 파일은 chat이 None이다."""

    media: Path
    chat: list[ChatMessage] | None = None
    streamer: str | None = None
    """플랫폼 주소면 채널에서 알아낸 스트리머."""
    title: str | None = None
    platform: str | None = None
    """플랫폼 주소면 "chzzk"나 "soop"."""
    channel: str | None = None
    """플랫폼 채널 id. 스트리머 메모리가 이것으로 스트리머를 알아낸다."""
    channel_name: str | None = None
    captions: list[TranscriptLine] | None = None
    """유튜브가 영상에 붙여 둔 한국어 자막. 없거나 못 받았으면 None. 줄 번호는 런타임이 매긴다."""
    captions_kind: str | None = None
    """"manual"(사람이 올린 것)이나 "auto"(자동)."""


class SourceFetcher(Protocol):
    """원고 가져오기. 플랫폼마다 어댑터 하나다."""

    def can_fetch(self, location: str) -> bool: ...

    def fetch(self, source: Source, folder: Path) -> Fetched:
        """원고를 folder(원고 폴더의 media/)에 받는다. 막히면 이유와 대안을 담은 오류를 낸다."""
        ...


@dataclass(frozen=True)
class LocatedVideo:
    """화면을 읽을 영상. media는 PyAV가 여는 파일 경로나 주소이고, offset은 그 영상의 0초가 원고의 몇 초인지다."""

    media: str
    offset: float = 0.0


@runtime_checkable
class VideoLocator(Protocol):
    """영상 찾기. 주소 원고는 소리만 받아 두니, 화면 캡처 때 영상의 주소를 찾아 그 구간만 읽는다."""

    def locate_video(self, source: Source, start: float) -> LocatedVideo:
        """원고의 start초가 든 영상을 찾는다(내려받지 않는다). 막히면 이유와 대안을 담은 오류를 낸다."""
        ...


@dataclass(frozen=True)
class Looked:
    """넣기 전에 살펴본 source. 아무것도 내려받지 않고 안다."""

    title: str
    """파일이면 파일 이름."""
    duration: float | None = None
    """길이(초). 사이트가 알려 주지 않으면 None."""
    streamer: str | None = None
    """플랫폼 주소면 채널 이름."""


@runtime_checkable
class SourceLooker(Protocol):
    """source 살펴보기. 웹에서 넣은 것이 맞는 방송인지 editor가 확인한다."""

    def look(self, location: str) -> Looked:
        """내려받지 않고 제목과 길이를 본다. 넣을 수 없으면 까닭을 담은 오류를 낸다."""
        ...


@dataclass(frozen=True)
class FetchedClip:
    """채널의 지난 클립 하나. chat의 time은 클립 처음부터 센 초이고, 받을 수 없으면 비어 있다."""

    title: str
    created: str
    """만든 날(YYYY-MM-DD)."""
    duration: float
    chat: list[ChatMessage]


@runtime_checkable
class ClipSource(Protocol):
    """지난 클립 받기. 채널이 있는 플랫폼의 어댑터만 한다."""

    def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
        """채널의 클립을 인기순 popular개와 최근순 recent개 받는다(겹치면 한 번).

        source에서 나온 클립은 뺀다(ADR-0009). 나온 곳을 알 수 없는 클립도 그 방송이 시작한 뒤에 만든 것이면 뺀다.
        """
        ...


class MaterialExtractor(Protocol):
    """재료 뽑기. 1단계에서 갈아 끼우는 것은 받아쓰기 엔진이다."""

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
        lines: Callable[[list[TranscriptLine]], None] | None = None,
    ) -> list[TranscriptLine]:
        """hints는 스트리머 메모리의 고유명사(`term`, `person` 이름)다(힌트를 끄면 비어 있다). 자신 없는 줄은 uncertain으로 표시한다.

        progress가 있으면 진행 정도(0~1)를 알려 준다. note가 있으면 편집자가 알아야 할 것(예: 화자 분리를
        못 했다)을 알려 주고, 런타임이 작업 상태에 붙인다. 줄 번호는 런타임이 다시 매긴다.
        lines가 있으면 받아쓴 줄을 굳는 대로 차례로 넘긴다. 넘긴 줄은 나중에 바뀌지 않고, 다 이으면 돌려주는 줄과
        같다. 그래서 에이전트가 받아쓰기가 끝나기 전에 앞 조각을 읽는다. 줄이 끝에서야 굳는 엔진은 부르지 않는다.
        """
        ...


class ReferenceSource(Protocol):
    """참고 자료. 원고 밖에서 가져와 후보를 쓸 때 같이 읽는 정보."""

    def gather(self, source: Source) -> str:
        """마크다운으로 돌려준다. 없으면 빈 문자열."""
        ...
