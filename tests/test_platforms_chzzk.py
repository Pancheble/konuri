"""치지직 클라이언트. 녹화한 응답만 쓰고 네트워크를 타지 않는다."""

import json
from pathlib import Path

import pytest

from konuri_platforms.chzzk import Chzzk, video_no
from konuri_platforms.errors import ChatUnavailable, LoginRequired, VideoNotFound
from konuri_platforms.http import Http

REC = Path(__file__).parent / "platforms" / "chzzk"
NO, MISSING, ADULT, OLD = "16549826", "1", "16552825", "2"


def rec(name: str) -> str:
    return (REC / name).read_text()


def make(routes: dict[str, tuple[int, str]]) -> tuple[Chzzk, list[str]]:
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        return routes[url.split("api.chzzk.naver.com/service/")[1]]

    return Chzzk(interval=0, fetch=fetch), calls


def test_video_info_from_url_or_number() -> None:
    client, _ = make({f"v3/videos/{NO}": (200, rec("video.json"))})
    for ref in (NO, f"https://chzzk.naver.com/video/{NO}", f"chzzk.naver.com/video/{NO}?t=5"):
        video = client.video(ref)
        assert (video.id, video.title, video.channel.name) == (NO, "ㅎㅇ..", "앰비션")
        assert video.duration == 16196.0
        assert video.started_at.isoformat() == "2026-12-07T11:16:49+09:00"
        assert video.kind == "replay" and video.has_chat and not video.login_required
        assert video.parts[0].chat_key == NO


def test_bad_ref() -> None:
    for ref in (
        "https://example.com/",
        "https://vod.sooplive.com/player/214664709",
        "https://www.youtube.com/watch?v=123",
        "https://chzzk.naver.com/live/8a59b34b46271960c1bf172bb0fac758",
    ):
        with pytest.raises(ValueError):
            video_no(ref)


def test_upload_without_live_open_date() -> None:
    from konuri_platforms.chzzk import parse_video

    content = {**json.loads(rec("video.json"))["content"], "videoType": "UPLOAD"}
    content["liveOpenDate"] = None
    video = parse_video(content)
    assert video.kind == "upload"
    assert video.started_at == video.published_at  # 올린 시각으로 채운다
    assert video.parts[0].started_at is None


def test_missing_video() -> None:
    client, _ = make({f"v3/videos/{MISSING}": (404, rec("video-missing.json"))})
    with pytest.raises(VideoNotFound):
        client.video(MISSING)


def test_login_required_only_when_playable() -> None:
    client, _ = make({f"v3/videos/{ADULT}": (200, rec("video-adult-logged-out.json"))})
    assert client.video(ADULT).login_required
    with pytest.raises(LoginRequired):
        client.video(ADULT, playable=True)


def test_chats_follow_pages_to_the_end() -> None:
    nxt = json.loads(rec("chats-0.json"))["content"]["nextPlayerMessageTime"]
    client, calls = make(
        {
            f"v3/videos/{NO}": (200, rec("video.json")),
            f"v1/videos/{NO}/chats?playerMessageTime=0": (200, rec("chats-0.json")),
            f"v1/videos/{NO}/chats?playerMessageTime={nxt}": (200, rec("chats-last.json")),
        }
    )
    chats = list(client.chats(NO))
    assert len(calls) == 3
    assert [c.time for c in chats] == sorted(c.time for c in chats)
    assert chats[0].time == 28.756 and chats[0].text == "밥 하" and chats[0].kind == "chat"
    assert {c.kind for c in chats} >= {"chat"}
    assert any(c.hidden for c in chats) and any(not c.hidden for c in chats)


def test_chat_kinds_and_anonymous_donation() -> None:
    from konuri_platforms.chzzk import parse_chat

    raws = [
        m
        for f in ("chats-0.json", "chats-1.json", "chats-last.json")
        for m in json.loads(rec(f))["content"]["videoChats"]
    ]
    donations = [parse_chat(m) for m in raws if m["messageTypeCode"] == 10]
    assert donations and all(d and d.kind == "donation" and d.amount for d in donations)
    assert parse_chat({**raws[0], "messageTypeCode": 99}) is None
    assert parse_chat({**raws[0], "profile": None}).nickname is None  # type: ignore[union-attr]


def test_no_chat_video() -> None:
    client, calls = make({f"v3/videos/{OLD}": (200, rec("video-no-chat.json"))})
    with pytest.raises(ChatUnavailable):
        list(client.chats(OLD))
    assert len(calls) == 1


def test_missing_video_chats() -> None:
    client, _ = make({f"v3/videos/{MISSING}": (404, rec("video-missing.json"))})
    with pytest.raises(VideoNotFound):
        list(client.chats(MISSING))


def test_interval_between_requests() -> None:
    now: list[float] = [0.0]
    slept: list[float] = []
    http = Http(
        2.0,
        fetch=lambda _: (200, "{}"),
        sleep=lambda s: (slept.append(s), now.__setitem__(0, now[0] + s))[0],
        clock=lambda: now[0],
    )
    for _ in range(3):
        http.get("x")
    assert slept == [2.0, 2.0]
    http.interval = 0  # 설정으로 바꿀 수 있다
    http.get("x")
    assert slept == [2.0, 2.0]


def test_audio_url_picks_the_best_audio_only_stream() -> None:
    play = (
        "https://play.vod.naver.com/v3/playback/590621A7B0F81E08FFFE33A14280BD357DB7?key=REDACTED"
    )
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        return (200, rec("playback.json")) if url == play else (200, rec("video.json"))

    url = Chzzk(interval=0, fetch=fetch).audio_url(NO)
    assert url.endswith("a0369ffddc0c.m4a?_lsu_sa_=REDACTED")  # 64kbps가 아니라 128kbps
    assert len(calls) == 2


def test_video_url_picks_the_lowest_quality_that_is_still_readable() -> None:
    play = (
        "https://play.vod.naver.com/v3/playback/590621A7B0F81E08FFFE33A14280BD357DB7?key=REDACTED"
    )

    def fetch(url: str) -> tuple[int, str]:
        return (200, rec("playback.json")) if url == play else (200, rec("video.json"))

    client = Chzzk(interval=0, fetch=fetch)
    assert "9f2eb94" in client.video_url(NO)  # 144p(너무 작다)도 1080p도 아니고 720p
    assert "9f2fa3a" in client.video_url(NO, min_height=100)  # 144p
    assert "/pd/" in client.video_url(NO, min_height=5000)  # 없으면 가장 높은 화질


def test_audio_url_needs_login_for_adult() -> None:
    client, _ = make({f"v3/videos/{ADULT}": (200, rec("video-adult-logged-out.json"))})
    with pytest.raises(LoginRequired):
        client.audio_url(ADULT)
