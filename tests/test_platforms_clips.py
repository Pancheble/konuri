"""클립: 원고에서 나온 클립, 채널의 지난 클립, 클립 구간의 채팅(#47). 녹화한 응답만 쓴다."""

import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from konuri_platforms import chzzk as chzzk_module
from konuri_platforms.chzzk import CARD, Chzzk, parse_clip_card
from konuri_platforms.soop import Soop
from konuri_platforms.types import Clip

REC = Path(__file__).parent / "platforms"
API = "https://api.chzzk.naver.com/service"
CHANNEL = "8a59b34b46271960c1bf172bb0fac758"
REPLAY = "16581620"  # 2026-12-09 11:42:51에 시작한 방송
CLIPS = f"{API}/v1/channels/{CHANNEL}/clips?filterType=ALL"


def rec(name: str) -> str:
    return (REC / name).read_text()


def chzzk(routes: dict[str, tuple[int, str]]) -> tuple[Chzzk, list[str]]:
    """`routes`는 주소 -> 응답. 클립 카드는 녹화한 목록의 `videoId`로 알아서 찾는다."""
    cards = {
        raw["videoId"]: raw["clipUID"]
        for name in ("clips-recent.json", "clips-popular.json")
        for raw in json.loads(rec(f"chzzk/{name}"))["content"]["data"]
    }
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        if url.startswith(CARD):
            return 200, rec(f"chzzk/clip-cards/{cards[url.removeprefix(CARD)]}.json")
        return routes[url]

    return Chzzk(interval=0, fetch=fetch), calls


def test_chzzk_clip_card() -> None:
    def card(uid: str) -> tuple[dict[str, Any], str]:
        body = json.loads(rec(f"chzzk/clip-cards/{uid}.json"))
        return body, body["body"]["card"]["content"]["mediaId"]

    old = json.loads(rec("chzzk/clip-card.json"))
    assert parse_clip_card(old, "A0A5BEAC009AB6FCCE37FF1A3199CF0B8398") == ("11276041", 11583.0)
    assert parse_clip_card(old, "다른것") == (None, None)  # 없는 클립이면 추천 카드가 온다
    assert parse_clip_card(*card("Twvl9EcunP")) == (None, None)  # 방송 중: 라이브로 간다
    assert parse_clip_card(*card("bqMgzivPq5")) == (None, None)  # 링크가 아예 없다


def test_chzzk_video_clips_stop_before_the_broadcast() -> None:
    client, calls = chzzk(
        {
            f"{API}/v3/videos/{REPLAY}": (200, rec("chzzk/video-16581620.json")),
            f"{CLIPS}&orderType=RECENT&size=50": (200, rec("chzzk/clips-recent.json")),
        }
    )
    clips = client.video_clips(REPLAY)
    # 방송 뒤 다시보기에서 만든 클립(3txOnUqWPe)도 든다. 다른 다시보기와 라이브의 클립은 빠진다
    assert [c.id for c in clips] == [
        "3txOnUqWPe",
        "yGk5STB25S",
        "VmCtINvFdy",
        "BV09N5tf5X",
        "1hc6R5P0VJ",
        "8SSq03GeBc",
    ]
    assert all(c.clipped_from == REPLAY for c in clips)
    assert (clips[-1].clipped_at, clips[-1].duration) == (505.0, 60.0)
    # 방송 시작(11:42:51) 전에 만든 MyubiNYZ8d에서 멈춘다: 카드는 그 앞의 14개만
    assert sum(u.startswith(CARD) for u in calls) == 14


def test_chzzk_video_clips_empty_when_not_linked_yet() -> None:
    client, calls = chzzk(
        {f"{CLIPS}&orderType=RECENT&size=50": (200, rec("chzzk/clips-recent.json"))}
    )
    video = Chzzk(interval=0, fetch=lambda _: (200, rec("chzzk/video-16581620.json"))).video(REPLAY)
    # 방송 중인 클립 셋만 보이는 때: 다시보기와의 연결이 비어 있다
    live = replace(video, started_at=datetime.fromisoformat("2026-12-10T11:00:00+09:00"))
    assert client.video_clips(REPLAY, live) == []
    assert sum(u.startswith(CARD) for u in calls) == 3


def test_chzzk_channel_clips_popular() -> None:
    client, _ = chzzk({f"{CLIPS}&orderType=POPULAR&size=3": (200, rec("chzzk/clips-popular.json"))})
    clips = client.clips(CHANNEL, "popular", 3)
    assert [(c.id, c.clipped_from, c.clipped_at) for c in clips] == [
        ("gY6rr1queB", "11276041", 11583.0),
        ("rANYyW5VBJ", "10500032", 62.0),
        ("Y7FbgggBjH", "16268519", 6238.0),
    ]
    assert clips[0].title == "ㅋㅋㅋㅋㅋㅋ" and clips[0].platform == "chzzk"


def test_chzzk_channel_clips_follow_the_next_cursor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chzzk_module, "CLIP_PAGE", 3)
    first = f"{CLIPS}&orderType=RECENT&size=3"
    client, calls = chzzk(
        {
            first: (200, rec("chzzk/clips-recent-3.json")),
            f"{first}&clipUID=wLDLCMZghI": (200, rec("chzzk/clips-recent-3-next.json")),
        }
    )
    clips = client.clips(CHANNEL, "recent", 5)
    assert [c.id for c in clips] == [
        "Twvl9EcunP",
        "bqMgzivPq5",
        "wLDLCMZghI",
        "Q1URVG4pYk",
        "R3WBsrOK1W",
    ]
    assert clips[0].clipped_from is None and clips[3].clipped_from == "16331960"
    assert sum(u.startswith(CARD) for u in calls) == 5  # 개수만큼만


def chzzk_clip(**changes: object) -> Clip:
    clip = Clip("chzzk", "8SSq03GeBc", "제목", 60.0, datetime.now().astimezone(), REPLAY, 505.0)
    return replace(clip, **changes)  # type: ignore[arg-type]


def test_chzzk_clip_chats_come_from_the_replay() -> None:
    url = f"{API}/v1/videos/{REPLAY}/chats?playerMessageTime=505000"
    client, calls = chzzk({url: (200, rec("chzzk/chats-clip.json"))})
    chats = client.clip_chats(chzzk_clip())
    assert calls == [url]  # 클립 끝을 넘긴 채팅이 보이면 다음 쪽을 받지 않는다
    assert len(chats) == 23
    assert all(0 <= c.time <= 60 for c in chats)  # 클립 처음부터 센 초
    assert chats[0].time == pytest.approx(509.815 - 505)


def test_chzzk_clip_chats_empty_when_replay_is_gone_or_unlinked() -> None:
    url = f"{API}/v1/videos/{REPLAY}/chats?playerMessageTime=505000"
    client, calls = chzzk({url: (404, rec("chzzk/video-missing.json"))})
    assert client.clip_chats(chzzk_clip()) == []
    assert client.clip_chats(chzzk_clip(clipped_from=None, clipped_at=None)) == []
    assert calls == [url]


SOOP_LIST = "https://api-channel.sooplive.com/v1.3/channel/ioioiobb/vod/clip?perPage=20&page=1"


def soop(lists: dict[str, str], chats: dict[str, str] | None = None) -> tuple[Soop, list[str]]:
    """`lists`는 orderBy -> 녹화한 목록. 원고 정보는 번호로 찾는다(214664709는 다시보기)."""
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        for order, name in lists.items():
            if url == SOOP_LIST.replace("?", f"?orderBy={order}&"):
                return 200, rec(f"soop/{name}")
        return (200, chats[url]) if chats and url in chats else (404, "")

    def post(url: str, form: dict[str, str]) -> tuple[int, str]:
        no = form["nTitleNo"]
        calls.append(no)
        if no == "214664709":
            return 200, rec("soop/view.json")
        if no == "210583739":
            return 200, rec("soop/view-no-chat.json")
        return 200, rec(f"soop/clip-views/{no}.json")

    return Soop(interval=0, fetch=fetch, post=post), calls


def test_soop_video_clips_stop_before_the_broadcast() -> None:
    client, calls = soop({"reg_date": "clips-recent.json"})
    clips = client.video_clips("214664709")
    assert [(c.id, c.clipped_at, c.duration) for c in clips] == [
        ("214640645", 12178.0, 126.021),
        ("214638507", 8641.0, 26.02),
    ]
    # 방송 시작(12-07 08:10:49) 전에 만든 214533471에서 멈춘다. 다른 다시보기(214737433)의 클립은 빠진다
    assert "214533471" not in calls
    assert sum(c.isdigit() for c in calls) == 11  # 다시보기 하나 + 클립 열


def test_soop_channel_clips() -> None:
    client, _ = soop({"read_cnt": "clips-popular.json", "reg_date": "clips-recent.json"})
    popular = client.clips("ioioiobb", "popular", 2)
    assert [(c.id, c.clipped_from) for c in popular] == [
        ("74387944", "74362134"),
        ("74385324", "74362134"),
    ]
    assert popular[0].title.startswith("[클립]가장 친한 bj")
    recent = client.clips("ioioiobb", "recent", 3)
    assert [c.id for c in recent] == ["214909871", "214737583", "214736089"]
    assert recent[0].clipped_from is None and recent[0].clipped_at is None  # 다시보기가 아직 없다
    assert recent[1].created_at.isoformat() == "2026-12-08T16:02:07+09:00"


def test_soop_clip_chats_read_the_clip_itself() -> None:
    url = json.loads(rec("soop/clip-views/214640645.json"))["data"]["files"][0]["chat"]
    client, _ = soop({}, {url: rec("soop/clip-chat.xml")})
    clip = Clip("soop", "214640645", "", 126.021, datetime.now().astimezone(), "214664709", 0)
    chats = client.clip_chats(clip)
    assert len(chats) > 100
    assert all(0 <= c.time <= clip.duration for c in chats)  # 클립 처음부터 센 초
    no_chat = replace(clip, id="210583739")
    assert client.clip_chats(no_chat) == []
