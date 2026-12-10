"""두 플랫폼이 같이 쓰는 타입. 이름과 뜻은 docs/platforms/names.md를 따른다.

시각과 길이는 초(소수). 날짜는 시간대가 붙은 datetime. 번호와 아이디는 글자열.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

Platform = Literal["chzzk", "soop"]
VideoKind = Literal["replay", "upload", "clip"]
ChatKind = Literal["chat", "donation", "subscription", "emoticon"]
ClipOrder = Literal["popular", "recent"]


@dataclass(frozen=True)
class Channel:
    id: str
    name: str
    image_url: str | None = None


@dataclass(frozen=True)
class VideoPart:
    order: int
    offset: float
    duration: float
    started_at: datetime | None
    chat_key: str | None


@dataclass(frozen=True)
class Video:
    platform: Platform
    id: str
    title: str
    kind: VideoKind
    channel: Channel
    duration: float
    started_at: datetime
    published_at: datetime
    category: str | None
    thumbnail_url: str | None
    adult: bool
    login_required: bool
    has_chat: bool
    parts: list[VideoPart]
    clipped_from: str | None = None
    clipped_at: float | None = None


@dataclass(frozen=True)
class Clip:
    """클립 하나. `clipped_from`과 `clipped_at`은 다시보기가 아직 없거나 연결이 비어 있으면 None."""

    platform: Platform
    id: str
    title: str
    duration: float
    created_at: datetime
    clipped_from: str | None
    clipped_at: float | None


@dataclass(frozen=True)
class ChatMessage:
    time: float
    kind: ChatKind
    text: str
    sent_at: datetime | None = None
    user_id: str | None = None
    nickname: str | None = None
    amount: int | None = None
    hidden: bool = False
