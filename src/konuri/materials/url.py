"""주소 원고 가져오기: 소리는 yt-dlp로, 치지직과 숲의 채팅은 platforms 라이브러리로(ADR-0003)."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from konuri.contract import ChatMessage, Source, TranscriptLine
from konuri.contract.plugins import Fetched, FetchedClip, LocatedVideo, Looked
from konuri.materials.captions import parse_json3
from konuri_platforms.chzzk import Chzzk
from konuri_platforms.chzzk import video_no as chzzk_no
from konuri_platforms.errors import ChatUnavailable, LoginRequired, PlatformError, VideoNotFound
from konuri_platforms.soop import Soop
from konuri_platforms.soop import video_no as soop_no
from konuri_platforms.types import ChatMessage as PlatformChat
from konuri_platforms.types import Clip, ClipOrder, Video

ALTERNATIVE = "영상 파일을 직접 받아 파일로 넘겨 주세요."

# (주소, 받을 폴더) -> 받은 파일. 테스트는 이것을 바꿔 끼운다.
Download = Callable[[str, Path], Path]
# (주소, 원고의 시작 초) -> 영상. 테스트는 이것을 바꿔 끼운다.
Locate = Callable[[str, float], LocatedVideo]
# (주소, 받을 폴더) -> (자막 줄, "manual"|"auto"), 자막이 없으면 None. 테스트는 이것을 바꿔 끼운다.
Captions = Callable[[str, Path], tuple[list[TranscriptLine], str] | None]


# 주소 -> 제목과 길이. 테스트는 이것을 바꿔 끼운다.
Look = Callable[[str], Looked]


class FetchFailed(Exception):
    """가져오지 못했다. 메시지에 이유와 대안(파일로 넘기기)이 들어 있다."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"{reason} {ALTERNATIVE}")


def ytdlp_download(url: str, folder: Path) -> Path:
    """소리만 받는다(없으면 영상째). 여러 파일로 쪼개진 원고는 순서대로 이어 한 wav로 돌려준다."""
    from konuri.materials import extract_audio

    import yt_dlp  # pyright: ignore[reportMissingTypeStubs]

    folder.mkdir(parents=True, exist_ok=True)
    options: Any = {
        "format": "bestaudio/worst",  # 소리만 든 형식이 없으면(숲) 가장 작은 영상
        "noplaylist": True,
        "outtmpl": str(folder / "source.%(id)s.%(ext)s"),
        "quiet": True,
        "noprogress": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:  # pyright: ignore[reportUnknownVariableType]
            info: Any = ydl.extract_info(url, download=True)  # pyright: ignore[reportUnknownMemberType]
        # multi_video(숲의 긴 다시보기)는 항목마다 requested_downloads가 있고, 위에는 없다.
        entries = info.get("entries") or [info]
        parts = [Path(d["filepath"]) for e in entries for d in e["requested_downloads"]]
        if len(parts) == 1:
            return parts[0]
        # 숲은 받은 소리가 API 길이(채팅 시각의 기준)보다 몇 초 짧을 수 있어서(12초 항목이 10초로 왔다), 파일마다 API 길이에 맞춘다.
        durations = [e.get("duration") for e in entries for _ in e["requested_downloads"]]
        joined = folder / "source.wav"
        extract_audio(parts, joined, durations)
        for part in parts:  # 이어 붙인 뒤에는 항목 파일(수 GB)이 필요 없다
            part.unlink(missing_ok=True)
        return joined
    except Exception as e:  # yt-dlp는 사이트마다 다른 예외를 낸다
        raise FetchFailed(f"yt-dlp가 받지 못했어요: {str(e).strip()[:300]}") from e


def ytdlp_captions(url: str, folder: Path) -> tuple[list[TranscriptLine], str] | None:
    """한국어 자막을 받는다(사람이 올린 것이 있으면 그것, 없으면 자동). json3 파일을 줄로 바꾸고 파일은 지운다."""
    import yt_dlp  # pyright: ignore[reportMissingTypeStubs]

    options: Any = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["ko"],
        "subtitlesformat": "json3",
        "outtmpl": str(folder / "captions.%(id)s"),
        "noplaylist": True,
        "quiet": True,
        "noprogress": True,
    }
    with yt_dlp.YoutubeDL(options) as ydl:  # pyright: ignore[reportUnknownVariableType]
        info: Any = ydl.extract_info(url, download=True)  # pyright: ignore[reportUnknownMemberType]
    subs: Any = info.get("requested_subtitles") or {}
    ko: Any = subs.get("ko") or {}
    if not ko.get("filepath"):
        return None
    path = Path(ko["filepath"])
    manual: Any = info.get("subtitles") or {}
    try:
        lines = parse_json3(json.loads(path.read_text(encoding="utf-8")))
    finally:
        path.unlink(missing_ok=True)
    return (lines, "manual" if "ko" in manual else "auto") if lines else None


def _is_youtube(location: str) -> bool:
    host = _host(location)
    return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")


def _host(location: str) -> str:
    parts = urlsplit(location.strip())
    return (parts.hostname or "") if parts.scheme in ("http", "https") else ""


def ytdlp_locate(url: str, start: float) -> LocatedVideo:
    """영상 주소를 찾는다(내려받지 않는다). 480p 안쪽 화질. 여러 파일로 쪼개진 원고는 start가 든 파일이다."""
    import yt_dlp  # pyright: ignore[reportMissingTypeStubs]

    options: Any = {
        "format": "best[height<=480]/best[height<=720]/worst",
        "quiet": True,
        "noprogress": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:  # pyright: ignore[reportUnknownVariableType]
            info: Any = ydl.extract_info(url, download=False)  # pyright: ignore[reportUnknownMemberType]
        offset = 0.0
        parts = info.get("entries") or [info]
        for n, part in enumerate(parts):
            duration = float(part.get("duration") or 0)
            if start < offset + duration or n == len(parts) - 1:
                return LocatedVideo(part["url"], offset)
            offset += duration
    except Exception as e:  # yt-dlp는 사이트마다 다른 예외를 낸다
        raise FetchFailed(f"yt-dlp가 영상 주소를 찾지 못했어요: {str(e).strip()[:300]}") from e
    raise FetchFailed("영상 주소를 찾지 못했어요.")


def ytdlp_look(url: str) -> Looked:
    """제목과 길이만 본다(내려받지 않는다). 영상 하나의 주소가 아니면 거절한다."""
    import yt_dlp  # pyright: ignore[reportMissingTypeStubs]

    options: Any = {
        "noplaylist": True,
        "extract_flat": "in_playlist",  # 채널이나 재생목록이면 안의 영상을 하나하나 열지 않는다
        "playlist_items": "1",
        "quiet": True,
        "noprogress": True,
    }
    try:
        with yt_dlp.YoutubeDL(options) as ydl:  # pyright: ignore[reportUnknownVariableType]
            info: Any = ydl.extract_info(url, download=False)  # pyright: ignore[reportUnknownMemberType]
    except Exception as e:  # yt-dlp는 사이트마다 다른 예외를 낸다
        raise FetchFailed(f"영상 주소로 열 수 없어요: {str(e).strip()[:300]}") from e
    if info.get("_type") == "playlist":
        raise FetchFailed("영상 하나의 주소가 아니에요(채널이나 재생목록).")
    if info.get("is_live"):
        raise FetchFailed("아직 방송 중이에요. 끝난 뒤 다시보기 주소를 넣어 주세요.")
    duration = info.get("duration")
    return Looked(info.get("title") or url, float(duration) if duration else None)


class UrlFetcher:
    """어댑터가 없는 사이트: yt-dlp가 받는 만큼 받고 채팅 없이 처리한다."""

    def __init__(
        self,
        download: Download = ytdlp_download,
        locate: Locate = ytdlp_locate,
        captions: Captions = ytdlp_captions,
        look: Look = ytdlp_look,
    ) -> None:
        self._look = look
        self._download = download
        self._locate = locate
        self._captions = captions

    def _media_url(self, location: str) -> str:
        """yt-dlp에 넘길 주소. 기본은 원고 주소 그대로."""
        return location

    def locate_video(self, source: Source, start: float) -> LocatedVideo:
        return self._locate(self._media_url(source.location), start)

    def look(self, location: str) -> Looked:
        return self._look(location)

    def can_fetch(self, location: str) -> bool:
        return bool(_host(location))

    def fetch(self, source: Source, folder: Path) -> Fetched:
        media = self._download(source.location, folder)
        if not _is_youtube(source.location):
            return Fetched(media=media)
        try:  # 자막은 덤이라서 못 받아도 원고 가져오기는 실패하지 않는다
            got = self._captions(source.location, folder)
        except Exception:
            got = None
        return Fetched(
            media=media, captions=got[0] if got else None, captions_kind=got[1] if got else None
        )


class _PlatformFetcher(UrlFetcher):
    """플랫폼 주소: 원고 정보를 먼저 보고(로그인, 없는 영상), 채팅을 가져온 뒤, 소리를 받는다."""

    hosts: tuple[str, ...] = ()
    name = ""

    def can_fetch(self, location: str) -> bool:
        host = _host(location)
        if not any(host == h or host.endswith("." + h) for h in self.hosts):
            return False
        try:
            self._no(location)
        except ValueError:
            return False
        return True

    def _no(self, location: str) -> str:
        raise NotImplementedError

    def _video(self, location: str) -> Video:
        raise NotImplementedError

    def _chats(self, location: str, video: Video) -> list[PlatformChat]:
        raise NotImplementedError

    def _clips(self) -> Chzzk | Soop:
        raise NotImplementedError

    def _info(self, location: str) -> Video:
        """원고 정보. 볼 수 없는 원고면 까닭을 알린다."""
        try:
            return self._video(location)
        except LoginRequired:
            raise FetchFailed(f"{self.name} 원고가 로그인해야 볼 수 있어요.") from None
        except VideoNotFound:
            raise FetchFailed(f"{self.name}에 없는 원고예요.") from None
        except PlatformError as e:
            raise FetchFailed(f"{self.name} 원고 정보를 받지 못했어요: {e}") from e

    def look(self, location: str) -> Looked:
        video = self._info(location)
        return Looked(video.title, video.duration, video.channel.name)

    def fetch(self, source: Source, folder: Path) -> Fetched:
        video = self._info(source.location)
        try:
            url = self._media_url(source.location)
        except LoginRequired:
            raise FetchFailed(f"{self.name} 원고가 로그인해야 볼 수 있어요.") from None
        except PlatformError as e:
            raise FetchFailed(f"{self.name} 소리 주소를 찾지 못했어요: {e}") from e
        chat: list[ChatMessage] | None = None
        if video.has_chat:
            try:
                chat = [
                    ChatMessage(
                        m.time,
                        m.nickname or m.user_id or "",
                        m.text,
                        m.amount if m.kind == "donation" else None,
                    )
                    for m in self._chats(source.location, video)
                    if (m.text or m.kind == "donation") and not m.hidden
                ]
            except ChatUnavailable:
                pass
            except PlatformError as e:
                raise FetchFailed(f"{self.name} 채팅을 받지 못했어요: {e}") from e
        media = self._download(url, folder)  # 채팅이 실패해도 소리를 헛받지 않게 마지막에
        return Fetched(
            media=media,
            chat=chat,
            title=video.title,
            platform=video.platform,
            channel=video.channel.id,
            channel_name=video.channel.name,
        )

    def past_clips(self, source: Source, popular: int, recent: int) -> list[FetchedClip]:
        """채널의 지난 클립과 그 구간의 채팅. 이 원고에서 나온 클립은 뺀다(ADR-0009)."""
        video = self._video(source.location)
        orders: list[tuple[ClipOrder, int]] = [("popular", popular), ("recent", recent)]
        found: dict[str, Clip] = {}
        for order, count in orders:
            for clip in self._clips().clips(video.channel.id, order, count) if count else ():
                # 방송 중에 만든 클립은 나온 곳이 며칠 뒤에야 채워진다. 이 방송이 시작한 뒤에 만든 것은 빼 둔다.
                unknown = clip.clipped_from is None and clip.created_at >= video.started_at
                if clip.clipped_from != video.id and not unknown:
                    found.setdefault(clip.id, clip)
        return [
            FetchedClip(
                clip.title,
                clip.created_at.date().isoformat(),
                clip.duration,
                [
                    ChatMessage(m.time, m.nickname or m.user_id or "", m.text)
                    for m in self._clips().clip_chats(clip)
                    if m.text and not m.hidden
                ],
            )
            for clip in found.values()
        ]


class ChzzkFetcher(_PlatformFetcher):
    hosts = ("chzzk.naver.com",)
    name = "치지직"

    def __init__(
        self,
        download: Download = ytdlp_download,
        client: Chzzk | None = None,
        locate: Locate = ytdlp_locate,
    ) -> None:
        super().__init__(download, locate)
        self._client = client or Chzzk()

    def locate_video(self, source: Source, start: float) -> LocatedVideo:
        # yt-dlp의 치지직 추출기가 막혀 있어서 재생 목록에서 영상 mp4 주소를 직접 꺼낸다.
        try:
            return LocatedVideo(self._client.video_url(source.location))
        except LoginRequired:
            raise FetchFailed("치지직 원고가 로그인해야 볼 수 있어요.") from None
        except PlatformError as e:
            raise FetchFailed(f"치지직 영상 주소를 찾지 못했어요: {e}") from e

    def _no(self, location: str) -> str:
        return chzzk_no(location)

    def _video(self, location: str) -> Video:
        return self._client.video(location, playable=True)

    def _chats(self, location: str, video: Video) -> list[PlatformChat]:
        return list(self._client.chats(location, video))

    def _clips(self) -> Chzzk:
        return self._client

    def _media_url(self, location: str) -> str:
        # yt-dlp의 치지직 추출기가 막혀 있어서 소리만 든 m4a 파일 주소(`BaseURL`)를 직접 꺼내 넘긴다.
        return self._client.audio_url(location)


class SoopFetcher(_PlatformFetcher):
    hosts = ("vod.sooplive.com", "vod.sooplive.co.kr", "vod.afreecatv.com")
    name = "숲"

    def __init__(
        self,
        download: Download = ytdlp_download,
        client: Soop | None = None,
        locate: Locate = ytdlp_locate,
    ) -> None:
        super().__init__(download, locate)
        self._client = client or Soop()

    def _no(self, location: str) -> str:
        return soop_no(location)

    def _video(self, location: str) -> Video:
        return self._client.video(location, playable=True)

    def _chats(self, location: str, video: Video) -> list[PlatformChat]:
        return list(self._client.chats(location))

    def _clips(self) -> Soop:
        return self._client
