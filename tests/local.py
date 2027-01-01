"""테스트가 쓰는 가져오기: 컴퓨터의 파일을 source로 넣는다. 제품은 치지직과 숲의 다시보기 링크만 받는다(ADR-0027)."""

from pathlib import Path

from konuri.contract import Source
from konuri.contract.plugins import Fetched, LocatedVideo


class LocalFetcher:
    """location이 파일 경로인 source. 다운로드와 네트워크 없이 runtime을 시험할 때 쓴다. 모두 치지직의 channel에서 온 것으로 친다."""

    def __init__(self, channel: str | None = "c1", name: str | None = None) -> None:
        self.channel, self.name = channel, name

    def can_fetch(self, location: str) -> bool:
        return Path(location).is_file()

    def fetch(self, source: Source, folder: Path) -> Fetched:
        media = Path(source.location)
        if self.channel is None:
            return Fetched(media=media)
        return Fetched(media=media, platform="chzzk", channel=self.channel, channel_name=self.name)

    def locate_video(self, source: Source, start: float) -> LocatedVideo:
        return LocatedVideo(source.location)


class LinkFetcher:
    """어떤 링크든 받아서 소리로 media를 준다."""

    def __init__(self, media: Path) -> None:
        self.media = media

    def can_fetch(self, location: str) -> bool:
        return location.startswith("https://")

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=self.media)
