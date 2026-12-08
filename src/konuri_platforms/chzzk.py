"""치지직 원고 정보와 다시보기 채팅(docs/platforms/chzzk.md)."""

import json
import re
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from typing import Any

from konuri_platforms.errors import ChatUnavailable, LoginRequired, PlatformError, VideoNotFound
from konuri_platforms.http import DEFAULT_INTERVAL, Fetch, Http, urllib_fetch
from konuri_platforms.types import Channel, ChatKind, ChatMessage, Video, VideoPart

API = "https://api.chzzk.naver.com/service"
PLAY = "https://play.vod.naver.com/v3/playback"
KST = timezone(timedelta(hours=9))
_REF = re.compile(r"(?:(?:https?://)?chzzk\.naver\.com/video/)?(\d+)(?:[/?#].*)?")
_KINDS: dict[int, ChatKind] = {1: "chat", 10: "donation", 11: "subscription"}


def video_no(ref: str) -> str:
    """다시보기 주소나 번호에서 번호를 꺼낸다."""
    match = _REF.fullmatch(ref.strip())
    if not match:
        raise ValueError(f"치지직 다시보기 주소나 번호가 아니다: {ref}")
    return match.group(1)


def _kst(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def parse_video(content: dict[str, Any]) -> Video:
    duration = float(content["duration"])
    published = datetime.fromtimestamp(content["publishDateAt"] / 1000, KST)
    # 올린 영상은 liveOpenDate가 null이다(docs/platforms/chzzk.md). 그러면 올린 시각으로 채운다(soop과 같다)
    live_open = content.get("liveOpenDate")
    started = _kst(live_open) if live_open else None
    channel = content["channel"]
    return Video(
        platform="chzzk",
        id=str(content["videoNo"]),
        title=content["videoTitle"],
        kind="replay" if content["videoType"] == "REPLAY" else "upload",
        channel=Channel(
            channel["channelId"], channel["channelName"], channel.get("channelImageUrl")
        ),
        duration=duration,
        started_at=started or published,
        published_at=published,
        category=content.get("videoCategoryValue"),
        thumbnail_url=content.get("thumbnailImageUrl"),
        adult=content["adult"],
        login_required=content.get("userAdultStatus") == "NOT_LOGIN_USER",
        has_chat=content["videoChatEnabled"],
        parts=[VideoPart(1, 0.0, duration, started, str(content["videoNo"]))],
    )


def parse_chat(raw: dict[str, Any]) -> ChatMessage | None:
    """채팅 하나. 모르는 종류(`messageTypeCode`)는 None(건너뛴다)."""
    kind = _KINDS.get(raw["messageTypeCode"])
    if kind is None:
        return None
    # 익명 후원은 profile이 null. 둘 다 JSON이 글자열로 든 것
    profile: dict[str, Any] = json.loads(raw["profile"]) if raw.get("profile") else {}
    extras: dict[str, Any] = json.loads(raw["extras"]) if raw.get("extras") else {}
    return ChatMessage(
        time=raw["playerMessageTime"] / 1000,
        sent_at=datetime.fromtimestamp(raw["messageTime"] / 1000, KST),
        kind=kind,
        text=raw.get("content") or "",
        user_id=raw.get("userIdHash"),
        nickname=profile.get("nickname"),
        amount=extras.get("payAmount"),
        hidden=raw.get("messageStatusType") != "NORMAL",
    )


class Chzzk:
    def __init__(self, interval: float = DEFAULT_INTERVAL, fetch: Fetch = urllib_fetch) -> None:
        self._http = Http(interval, fetch)
        self._info: tuple[str, dict[str, Any]] | None = None  # video가 받은 원고 정보, 한 번만 쓴다

    def _content(self, url: str) -> dict[str, Any]:
        status, body = self._http.get(url)
        if status == 404:
            raise VideoNotFound(body.get("message", url))
        if status != 200:
            raise PlatformError(f"HTTP {status}: {body.get('message')} ({url})")
        return body["content"]

    def video(self, ref: str, *, playable: bool = False) -> Video:
        """원고 정보. `playable`이면 로그인해야 재생되는 원고에 LoginRequired를 낸다."""
        content = self._content(f"{API}/v3/videos/{video_no(ref)}")
        self._info = (video_no(ref), content)
        video = parse_video(content)
        if playable and video.login_required:
            raise LoginRequired(f"로그인해야 재생할 수 있다: {video.id}")
        return video

    def _representations(self, ref: str, mime: str) -> list[dict[str, Any]]:
        """재생 목록(DASH)에서 mimeType이 mime인 Representation들. 로그인해야 재생되면 LoginRequired."""
        no = video_no(ref)
        info, self._info = self._info, None  # 방금 video로 받은 것이면 다시 부르지 않는다
        content = info[1] if info and info[0] == no else self._content(f"{API}/v3/videos/{no}")
        video_id, in_key = content.get("videoId"), content.get("inKey")
        if not video_id or not in_key:
            raise LoginRequired(f"로그인해야 재생할 수 있다: {content['videoNo']}")
        status, body = self._http.get(f"{PLAY}/{video_id}?key={in_key}")
        if status != 200:
            raise PlatformError(f"재생 목록: HTTP {status}")
        try:
            sets = body["MPD"][0]["Period"][0]["AdaptationSet"]
            return [r for a in sets if a.get("@mimeType") == mime for r in a["Representation"]]
        except (KeyError, IndexError):
            raise PlatformError("재생 목록을 읽지 못했다") from None

    def audio_url(self, ref: str) -> str:
        """소리만 든 m4a 파일 주소(서명돼 하루쯤 뒤 만료). yt-dlp나 HTTP로 받는다.

        yt-dlp의 치지직 추출기는 재생 목록(DASH)을 못 읽어서(2026-12-08 `KeyError: 'sourceURL'`)
        재생 목록에서 직접 꺼낸다. 같은 목록의 `nvod:m3u`(HLS)는 조각 주소에 서명이 안 붙어서
        yt-dlp가 못 받는다. 로그인해야 재생되는 원고는 LoginRequired.
        """
        try:
            audio = self._representations(ref, "audio/mp4")
            return max(audio, key=lambda r: int(r["@bandwidth"]))["BaseURL"][0]
        except (KeyError, IndexError, ValueError):
            raise PlatformError("재생 목록에서 소리 주소를 찾지 못했다") from None

    def video_url(self, ref: str, min_height: int = 480) -> str:
        """영상 mp4 파일 주소(서명돼 하루쯤 뒤 만료). 높이가 min_height 이상인 것 중 가장 낮은 화질이다.

        없으면 가장 높은 화질. 한 파일이고 HTTP 범위 요청이 돼서, 원하는 구간만 읽을 수 있다
        (2026-12-08 4.5시간짜리 720p에서 20분 지점부터 30초를 5초에 읽었다). ffmpeg 계열(PyAV)이 열 수 있다.
        """
        try:
            reps = self._representations(ref, "video/mp4")
            tall = [r for r in reps if int(r["@height"]) >= min_height]
            pick = (
                min(tall, key=lambda r: int(r["@height"]))
                if tall
                else max(reps, key=lambda r: int(r["@height"]))
            )
            return pick["BaseURL"][0]
        except (KeyError, IndexError, ValueError):
            raise PlatformError("재생 목록에서 영상 주소를 찾지 못했다") from None

    def chats(self, ref: str, video: Video | None = None) -> Iterator[ChatMessage]:
        """다시보기 채팅 전체를 재생 시각 순서로, 끝까지 넘겨 가며 준다. `video`를 주면 원고 정보를 다시 받지 않는다.

        채팅이 없는 원고(`has_chat`이 거짓, 2024-09-12 이전 방송)는 ChatUnavailable.
        """
        video = video or self.video(ref)
        if not video.has_chat:
            raise ChatUnavailable(f"다시보기 채팅이 없다: {video.id}")
        cursor = 0
        while True:
            content = self._content(f"{API}/v1/videos/{video.id}/chats?playerMessageTime={cursor}")
            for raw in content["videoChats"]:
                message = parse_chat(raw)
                if message:
                    yield message
            next_time = content["nextPlayerMessageTime"]
            if next_time is None:
                return
            # ponytail: 한 밀리초에 쪽 전체가 걸치면 next == cursor라 1ms 건너뛴다. 실제로 본 적 없다
            cursor = max(next_time, cursor + 1)
