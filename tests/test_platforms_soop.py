"""숲 클라이언트. 녹화한 응답만 쓰고 네트워크를 타지 않는다."""

import json
from pathlib import Path

import pytest

from konuri_platforms.errors import ChatUnavailable, LoginRequired, VideoNotFound
from konuri_platforms.soop import Soop, parse_chats, parse_video, video_no

REC = Path(__file__).parent / "platforms" / "soop"
NO = "214664709"
ROW = "https://videoimg.sooplive.com/php/ChatLoadSplit.php?rowKey=20261207_{}_299133795_{}_c"


def rec(name: str) -> str:
    return (REC / name).read_text()


def make(view: str, chats: dict[str, str] | None = None) -> tuple[Soop, list[tuple[str, ...]]]:
    """`view`는 원고 정보 응답, `chats`는 채팅 주소 -> XML. 그 밖의 채팅 주소는 404."""
    calls: list[tuple[str, ...]] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append((url, ""))
        return (200, chats[url]) if chats and url in chats else (404, "")

    def post(url: str, form: dict[str, str]) -> tuple[int, str]:
        calls.append((url, json.dumps(form)))
        return 200, rec(view)

    return Soop(interval=0, fetch=fetch, post=post), calls


def test_video_info_from_url_or_number() -> None:
    client, calls = make("view.json")
    for ref in (NO, f"https://vod.sooplive.com/player/{NO}", f"vod.sooplive.com/player/{NO}?x=1"):
        video = client.video(ref)
        assert (video.id, video.title, video.channel.id) == (NO, "템빨 하스터 서버", "ioioiobb")
        assert video.channel.name == "정윤종.."
        assert video.kind == "replay" and video.has_chat and not video.login_required
        assert video.duration == 39083.49
        assert video.started_at.isoformat() == "2026-12-07T08:10:49+09:00"
        assert video.published_at.isoformat() == "2026-12-07T19:02:17+09:00"
        assert video.category == "템빨: 오버기어드"
    assert calls[0][0] == "https://api.m.sooplive.com/station/video/a/view"
    assert json.loads(calls[0][1])["nTitleNo"] == NO


def test_parts_offsets_are_summed() -> None:
    video = make("view.json")[0].video(NO)
    assert [p.order for p in video.parts] == [1, 2, 3, 4, 5]
    assert video.parts[0].offset == 0.0 and video.parts[1].offset == 72.05
    assert sum(p.duration for p in video.parts) == pytest.approx(video.duration)
    assert video.parts[1].chat_key == ROW.format(
        "B5AFADFC", 2
    )  # rowKey를 스스로 구하지 않고 주소를 쓴다


def test_bad_ref() -> None:
    for ref in (
        "https://example.com/player/1",
        "https://chzzk.naver.com/video/1",
        "https://www.youtube.com/watch?v=123",
        "https://chzzk.naver.com/live/8a59b34b46271960c1bf172bb0fac758",
        "abc",
    ):
        with pytest.raises(ValueError):
            video_no(ref)


def test_old_domains_are_accepted() -> None:
    for ref in (
        "vod.sooplive.co.kr/player/1",
        "https://vod.afreecatv.com/player/1",
    ):
        assert video_no(ref) == "1"


def test_missing_video() -> None:
    with pytest.raises(VideoNotFound):
        make("view-missing.json")[0].video("1")


def test_login_required_only_when_playable() -> None:
    client, _ = make("view-adult-logged-out.json")
    assert client.video("214625573").login_required
    with pytest.raises(LoginRequired):
        client.video("214625573", playable=True)


def test_clip() -> None:
    video = make("view-clip.json")[0].video("214373437")
    assert video.kind == "clip" and video.channel.id == "ioioiobb"  # 만든 시청자가 아니라 스트리머
    assert video.clipped_from == "214382727" and video.clipped_at == 27761.0


def test_clip_of_login_only_broadcast_has_no_files() -> None:
    # 실제 응답(2026-12-11, 클립 214607401)의 모양: 파일 목록이 비고 방송 시작이 없다.
    data = json.loads(rec("view-clip.json"))["data"]
    data |= {"files": [], "broad_start": None, "adult_status": "notLogin", "grade": 19}
    video = parse_video(data)
    assert video.login_required and video.parts == [] and video.started_at == video.published_at


def test_chats_add_file_offsets_and_page_through_each_file() -> None:
    client, calls = make(
        "view.json",
        {
            ROW.format("68A80B8E", 1) + "&startTime=0": rec("chat-1-0.xml"),
            ROW.format("B5AFADFC", 2) + "&startTime=0": rec("chat-2-0.xml"),
            ROW.format("B5AFADFC", 2) + "&startTime=300": rec("chat-2-300.xml"),
        },
    )
    chats = list(client.chats(NO))
    assert chats[0].text == "ㅂㅇㅂ" and chats[0].time == 33.287 and chats[0].user_id == "viewer1"
    n1 = len(list(parse_chats(rec("chat-1-0.xml"), 0)))
    # 파일 2의 채팅은 파일 1의 길이(72.05초)만큼 밀린다
    first2 = next(parse_chats(rec("chat-2-0.xml"), 0)).time
    assert chats[n1].time == pytest.approx(72.05 + first2)
    assert [c.time for c in chats] == sorted(c.time for c in chats)
    assert {c.kind for c in chats} >= {"chat", "emoticon"}
    # 파일 2는 18,002초 -> 0..18000을 300씩 61번. 404인 구간은 오류가 아니다
    assert sum("B5AFADFC" in u for u, _ in calls) == 61


def test_chat_tags_and_user_suffix() -> None:
    xml = (
        "<root><chat><m><![CDATA[hi]]></m><u>a(2)</u><n><![CDATA[닉]]></n><t>1.5</t></chat>"
        "<balloon><u>b</u><n>후원</n><c>10</c><bj>x</bj><t>2</t></balloon>"
        "<ogq><m/><s>c</s><sn>이모</sn><t>3</t></ogq><new><t>4</t></new></root>"
    )
    chat, balloon, ogq = list(parse_chats(xml, 100.0))
    assert (chat.time, chat.user_id, chat.nickname) == (101.5, "a", "닉")
    assert (balloon.kind, balloon.amount, balloon.text) == ("donation", 10, "")
    assert (ogq.kind, ogq.user_id, ogq.nickname, ogq.amount) == ("emoticon", "c", "이모", None)


def test_no_chat_video() -> None:
    client, calls = make("view-no-chat.json")
    with pytest.raises(ChatUnavailable):
        list(client.chats("210583739"))
    assert len(calls) == 1


def test_missing_video_chats() -> None:
    with pytest.raises(VideoNotFound):
        list(make("view-missing.json")[0].chats("1"))
