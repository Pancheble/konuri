"""숲 원고 정보와 다시보기 채팅(docs/platforms/soop.md)."""

import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from itertools import islice
from typing import Any

from konuri_platforms.errors import ChatUnavailable, LoginRequired, PlatformError, VideoNotFound
from konuri_platforms.http import DEFAULT_INTERVAL, Fetch, Http, Post, urllib_fetch, urllib_post
from konuri_platforms.types import (
    Channel,
    ChatKind,
    ChatMessage,
    Clip,
    ClipOrder,
    Video,
    VideoKind,
    VideoPart,
)

VIEW = "https://api.m.sooplive.com/station/video/a/view"
CLIPS = "https://api-channel.sooplive.com/v1.3/channel/{}/vod/clip"
CLIP_PAGE = 20  # 되는 값이 정해져 있다(20, 30, 60은 되고 3, 5, 10은 CHA0002)
_ORDERS: dict[ClipOrder, str] = {"popular": "read_cnt", "recent": "reg_date"}
KST = timezone(timedelta(hours=9))
CHAT_SPAN = 300  # 채팅 한 구간의 길이(초). 원고 정보의 chat_duration이 늘 300이었다
_REF = re.compile(
    r"(?:(?:https?://)?vod\.(?:sooplive\.com|sooplive\.co\.kr|afreecatv\.com)/player/)?(\d+)(?:[/?#].*)?"
)
_KINDS: dict[str, VideoKind] = {"REVIEW": "replay", "CLIP": "clip"}
_TAGS: dict[str, ChatKind] = {"chat": "chat", "balloon": "donation", "ogq": "emoticon"}


def video_no(ref: str) -> str:
    """다시보기 주소나 번호에서 번호를 꺼낸다."""
    match = _REF.fullmatch(ref.strip())
    if not match:
        raise ValueError(f"숲 다시보기 주소나 번호가 아니다: {ref}")
    return match.group(1)


def _kst(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%d %H:%M:%S").replace(tzinfo=KST)


def parse_video(data: dict[str, Any]) -> Video:
    parts: list[VideoPart] = []
    offset = 0.0
    for f in sorted(data["files"], key=lambda f: f["file_order"]):
        duration = f["duration"] / 1000
        started = None if f["file_start"].startswith("0000") else _kst(f["file_start"])
        parts.append(VideoPart(f["file_order"], offset, duration, started, f.get("chat") or None))
        offset += duration
    kind = _KINDS.get(data["file_type"], "upload")
    # 클립은 bj_id가 만든 시청자라서 스트리머는 copyright_id
    if kind == "clip" and data.get("copyright_id"):
        channel = Channel(data["copyright_id"], data["copyright_nickname"])
    else:
        channel = Channel(data["bj_id"], data["writer_nick"])
    started_at = data.get("broad_start")
    # 로그인해야 보는 방송의 클립은 로그인 없이 받으면 파일도 방송 시작도 없다.
    started = _kst(started_at) if started_at else parts[0].started_at if parts else None
    original = data.get("original_vod")
    seek = data.get("clip_seek_time")
    return Video(
        platform="soop",
        id=str(data["title_no"]),
        title=data["title"],
        kind=kind,
        channel=channel,
        duration=data["total_file_duration"] / 1000,
        started_at=started or datetime.fromtimestamp(data["write_timestamp"], KST),
        published_at=datetime.fromtimestamp(data["write_timestamp"], KST),
        category=data.get("cate_name") or None,
        thumbnail_url=data.get("thumb") or None,
        adult=data["grade"] == 19,
        login_required=data.get("adult_status") == "notLogin",
        has_chat=data["show_chat"] == "Y",
        parts=parts,
        clipped_from=str(original) if original else None,
        clipped_at=float(seek) if seek is not None else None,
    )


def _text(node: ET.Element, tag: str) -> str | None:
    child = node.find(tag)
    return child.text if child is not None and child.text else None


def parse_chats(xml: str, offset: float) -> Iterator[ChatMessage]:
    """XML 한 쪽의 채팅. 모르는 태그는 건너뛴다. `offset`은 그 파일의 시작 시각(초)."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError:
        raise PlatformError("채팅 XML을 읽지 못했다") from None
    for node in root:
        kind = _TAGS.get(node.tag)
        if kind is None:
            continue
        user, nick = ("s", "sn") if node.tag == "ogq" else ("u", "n")
        user_id = _text(node, user)
        yield ChatMessage(
            time=offset + float(node.findtext("t") or 0),
            kind=kind,
            text=_text(node, "m") or "",
            user_id=re.sub(r"\(\d+\)$", "", user_id) if user_id else None,  # 같은 사람의 여러 창
            nickname=_text(node, nick),
            amount=int(node.findtext("c") or 0) if kind == "donation" else None,
        )


class Soop:
    def __init__(
        self,
        interval: float = DEFAULT_INTERVAL,
        fetch: Fetch = urllib_fetch,
        post: Post = urllib_post,
    ) -> None:
        self._http = Http(interval, fetch, post)

    def video(self, ref: str, *, playable: bool = False) -> Video:
        """원고 정보. `playable`이면 로그인해야 재생되는 원고에 LoginRequired를 낸다."""
        form = {"nTitleNo": video_no(ref), "nApiLevel": "11", "nPlaylistIdx": "0"}
        status, body = self._http.get(VIEW, form)
        if status != 200:
            raise PlatformError(f"HTTP {status} ({VIEW})")
        if body["result"] != 1:
            if body["data"].get("code") == -6221:
                raise VideoNotFound(body["data"]["message"])
            raise PlatformError(f"숲이 오류로 답했다: {body['data']}")
        video = parse_video(body["data"])
        if playable and video.login_required:
            raise LoginRequired(f"로그인해야 재생할 수 있다: {video.id}")
        return video

    def chats(self, ref: str) -> Iterator[ChatMessage]:
        """다시보기 채팅 전체를 재생 시각 순서로, 파일마다 구간을 넘겨 가며 준다.

        채팅이 없는 원고(`has_chat`이 거짓)는 ChatUnavailable.
        """
        video = self.video(ref)
        if not video.has_chat:
            raise ChatUnavailable(f"다시보기 채팅이 없다: {video.id}")
        for part in video.parts:
            if part.chat_key is None:
                continue
            if "ChatLoadSplit" not in part.chat_key:  # 클립: 통째로 든 XML 하나
                yield from self._page(part.chat_key, part.offset)
                continue
            for start in range(0, int(part.duration) + 1, CHAT_SPAN):
                yield from self._page(f"{part.chat_key}&startTime={start}", part.offset)

    def _page(self, url: str, offset: float) -> Iterator[ChatMessage]:
        status, body = self._http.request(url)
        if status == 404:  # 채팅이 없는 구간이나 파일 끝 너머
            return
        if status != 200:
            raise PlatformError(f"HTTP {status} ({url})")
        yield from parse_chats(body, offset)

    def _clip_pages(self, channel_id: str, order: ClipOrder) -> Iterator[dict[str, Any]]:
        """채널의 클립 목록 항목을 플랫폼이 주는 순서대로, 끝까지 넘겨 가며 준다."""
        page = 1
        while True:
            url = f"{CLIPS.format(channel_id)}?orderBy={_ORDERS[order]}&perPage={CLIP_PAGE}&page={page}"
            status, body = self._http.get(url)
            if status != 200 or "contents" not in body:
                raise PlatformError(f"HTTP {status}: {body} ({url})")
            yield from body["contents"]
            if body["meta"]["currentPage"] >= body["meta"]["totalPages"]:
                return
            page += 1

    def _clip(self, raw: dict[str, Any]) -> Clip:
        """목록에는 나온 곳이 없어서 클립마다 원고 정보(`original_vod`, `clip_seek_time`)를 받는다."""
        video = self.video(str(raw["titleNo"]))
        return Clip(
            platform="soop",
            id=video.id,
            title=video.title,
            duration=video.duration,
            created_at=_kst(raw["regDate"]),
            clipped_from=video.clipped_from,
            clipped_at=video.clipped_at,
        )

    def clips(self, channel_id: str, order: ClipOrder = "popular", count: int = 20) -> list[Clip]:
        """채널의 클립을 인기순(조회수)이나 최신순으로 `count`개."""
        return [self._clip(raw) for raw in islice(self._clip_pages(channel_id, order), count)]

    def video_clips(self, ref: str, video: Video | None = None) -> list[Clip]:
        """그 원고에서 나온 클립, 최신순. 채널의 클립을 최신순으로 넘기다 방송 시작 전에 만든 클립에서 멈춘다."""
        video = video or self.video(ref)
        found: list[Clip] = []
        for raw in self._clip_pages(video.channel.id, "recent"):
            if _kst(raw["regDate"]) < video.started_at:
                break
            clip = self._clip(raw)
            if clip.clipped_from == video.id:
                found.append(clip)
        return found

    def clip_chats(self, clip: Clip) -> list[ChatMessage]:
        """클립이 갖고 있는 채팅. `time`은 클립 처음부터 센 초. 채팅이 없는 클립은 빈 목록."""
        try:
            return list(self.chats(clip.id))
        except ChatUnavailable:
            return []
