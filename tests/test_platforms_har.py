"""커밋된 HAR과 녹화 응답에 쿠키, 토큰, 인증 헤더나 시청자가 남아 있으면 떨어진다."""

import json
from pathlib import Path
from typing import Any

import pytest

from konuri_platforms.har import REDACTED, leaks, pseudonymize, scrub, slim, viewers_left

RECORDED = Path(__file__).parent / "platforms"
# 남겨도 되는 사람: 녹화한 채널의 스트리머
STREAMERS = frozenset((RECORDED / "streamers.txt").read_text().splitlines())
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJl"


def dirty() -> Any:
    body = {
        "content": {
            "accessToken": "someone1",
            "rowKey": "20261208_AB12CD34_1_c",
            "author": "글쓴이",
        }
    }
    return {
        "log": {
            "entries": [
                {
                    "request": {
                        "url": "https://api.example.com/v1/videos/1?key=sig123&playerMessageTime=0",
                        "headers": [
                            {"name": "Cookie", "value": "NID_AUT=aaa; NID_SES=bbb"},
                            {"name": "Authorization", "value": "Bearer abcdefgh12345"},
                            {"name": ":authority", "value": "api.example.com"},
                            {"name": "Referer", "value": "https://example.com/?token=zzz"},
                        ],
                        "cookies": [{"name": "NNB", "value": "ccc"}],
                        "queryString": [
                            {"name": "key", "value": "sig123"},
                            {"name": "playerMessageTime", "value": "0"},
                        ],
                        "postData": {"text": "szPassword=hunter2&szWork=login"},
                    },
                    "response": {
                        "headers": [{"name": "Set-Cookie", "value": "AuthTicket=ddd; Path=/"}],
                        "cookies": [{"name": "AuthTicket", "value": "ddd"}],
                        "content": {"mimeType": "application/json", "text": json.dumps(body)},
                    },
                    "_webSocketMessages": [{"data": json.dumps({"bdy": {"accTkn": JWT}})}],
                },
                {"request": {"url": "https://ads.example.net/pixel"}, "response": {}},
            ]
        }
    }


def test_leaks_finds_every_secret_and_scrub_removes_them() -> None:
    assert len(leaks(dirty())) == 11
    clean = scrub(dirty())
    assert leaks(clean) == []
    text = json.dumps(clean, ensure_ascii=False)
    for secret in [
        "aaa",
        "bbb",
        "ccc",
        "ddd",
        "zzz",
        "sig123",
        "someone1",
        "hunter2",
        "abcdefgh12345",
        JWT,
    ]:
        assert secret not in text
    # 비밀이 아닌 것과 이름은 그대로 남는다
    for kept in [
        "rowKey",
        "20261208_AB12CD34_1_c",
        "글쓴이",
        "playerMessageTime=0",
        "Cookie",
        "NNB",
    ]:
        assert kept in text
    assert clean["log"]["entries"][0]["request"]["headers"][2]["value"] == "api.example.com"
    assert clean["log"]["entries"][0]["request"]["cookies"] == [{"name": "NNB", "value": REDACTED}]


def test_slim_keeps_two_json_responses_per_endpoint() -> None:
    def entry(url: str, text: str, method: str = "GET") -> Any:
        return {"request": {"method": method, "url": url}, "response": {"content": {"text": text}}}

    api = "https://api.example.com/v1/videos"
    har = {
        "log": {
            "entries": [
                entry(f"{api}/1?page=0", json.dumps({"data": [1, 2, 3, 4, 5]})),
                entry(f"{api}/2?page=1", "{}"),
                entry(f"{api}/3?page=2", "{}"),
                entry(f"{api}/1/chats", "{}"),
                entry(f"{api}/1", "{}", "OPTIONS"),
                entry("https://api.example.com/app.js", "let a = 1"),
                entry("https://ads.example.net/pixel", "{}"),
            ]
        }
    }
    kept = slim(har, r"//api\.example\.com/", "/chats")["log"]["entries"]
    assert [e["request"]["url"][-8:] for e in kept] == ["1?page=0", "2?page=1"]
    assert kept[0]["response"]["content"]["text"] == '{"data": [1, 2, 3]}'


def test_pseudonymize_replaces_viewers_consistently() -> None:
    viewers: dict[str, int] = {}
    viewer = {"userIdHash": "a" * 32, "nickname": "지어낸닉", "profileImageUrl": "https://x/y"}
    profile = json.dumps(viewer, ensure_ascii=False)
    rank = "[{'userIdHash': '" + "a" * 32 + "', 'nickName': '지어낸닉', 'ranking': 1}]"
    extras = json.dumps({"weeklyRankList": rank}, ensure_ascii=False)
    chat = {"userIdHash": "a" * 32, "content": "밥 하", "profile": profile, "extras": extras}
    chzzk = json.dumps(chat, ensure_ascii=False)
    soop = (
        "<chat><m><![CDATA[hihi]]></m><u>someone1</u><n><![CDATA[꾸며낸닉]]></n><t>15.3</t></chat>"
    )
    out = pseudonymize(chzzk, viewers) + pseudonymize(soop + soop, viewers)
    for gone in ["a" * 32, "지어낸닉", "https://x/y", "someone1", "꾸며낸닉"]:
        assert gone not in out
    assert out.count("c4ca4238a0b923820dcc509a6f75849b") == 3  # 같은 시청자는 같은 가짜
    assert out.count("<u>viewer4</u>") == 2 and "밥 하" in out and "hihi" in out and "15.3" in out


def test_scrub_hides_values_tied_to_the_recording_session() -> None:
    body = {
        "colony_content": ".A32.abc",
        "unique_path_key": "0123abcd_214664709_1796705514",
        "campaign_flow_id": "6475fd98",
        "liveTokenList": ["TX9ZKRJk", "XsKZ6IZx"],
        "recId": json.dumps({"recommendRecId": "H4sIAAAA"}),
        "session": {"id": "bc3248b1-fd4b-436f-ab85-01e07bcf1a33", "pageSize": 18},
        "file_info_key": "20261207_B5AFADFC_299133795_2",
        "width": 1920,
    }
    request = {
        "url": "https://api.example.com/v3.1/videos/1?dt=1db87",
        "headers": [{"name": "deviceId", "value": "586d6392-fa8a-462c-8089-ca16e29565a6"}],
        "postData": {"text": json.dumps({"client": {"device_id": "586d6392", "os_name": "macos"}})},
    }
    assert len(leaks({"request": request, "body": body})) == 9
    clean = scrub({"request": request, "body": body})
    assert leaks(clean) == []
    text = json.dumps(clean)
    for gone in [
        ".A32",
        "0123abcd",
        "6475fd98",
        "TX9Z",
        "XsKZ",
        "H4sI",
        "bc3248b1",
        "1db87",
        "586d",
    ]:
        assert gone not in text
    kept = clean["body"]
    assert kept["liveTokenList"] == [REDACTED, REDACTED] and kept["session"]["pageSize"] == 18
    assert kept["file_info_key"] == body["file_info_key"] and kept["width"] == 1920
    assert "macos" in clean["request"]["postData"]["text"]


def test_pseudonymize_keeps_streamers_and_replaces_everyone_else() -> None:
    keep = frozenset({"ioioiobb", "정윤종.."})
    logo = "https://profile.img.sooplive.com/LOGO"
    fan = {
        "userId": "fan0001",
        "userNick": "열혈팬닉",
        "profileImage": f"{logo}/fa/fan0001/x.jpg",
    }
    scheme = "sooplive://player/catch?title_no=1&user_id=maker001&type=CATCH"
    catch = {"bj_id": "maker001", "writer_nick": "캐치만든닉", "scheme": scheme}
    owner = {
        "userId": "ioioiobb",
        "userNick": "정윤종..",
        "profileImage": f"{logo}/io/ioioiobb/x.jpg",
    }
    owner_url = "https://adballoon.sooplive.com/support.php?bj_id=ioioiobb&mode=send"
    clip = {"editorId": "a" * 32, "editorName": "지어낸닉"}
    body = {"topfans": [fan], "list": [catch], "station": owner, "url": owner_url, "channel": clip}
    # HAR처럼 본문이 글자열로 든 것
    har = json.dumps(
        {"content": {"text": json.dumps(body, ensure_ascii=False)}}, ensure_ascii=False
    )
    assert len(viewers_left(har, keep)) == 8
    assert len(viewers_left(har)) == 12  # 남길 사람을 주지 않으면 스트리머도 걸린다
    out = pseudonymize(har, {}, keep)
    assert viewers_left(out, keep) == []
    for gone in ["fan0001", "열혈팬닉", "maker001", "캐치만든닉", "a" * 32, "지어낸닉"]:
        assert gone not in out
    inner = json.loads(json.loads(out)["content"]["text"])
    assert inner["station"] == owner and inner["url"] == owner_url
    assert inner["topfans"][0] == {"userId": "viewer1", "userNick": "시청자2", "profileImage": ""}
    assert (
        inner["list"][0]["bj_id"] == "viewer4" and "user_id=viewer4&" in inner["list"][0]["scheme"]
    )
    assert pseudonymize(out, {}, keep) == out  # 이미 가짜인 것은 다시 바꾸지 않는다


@pytest.mark.parametrize("path", sorted(RECORDED.rglob("*.*")), ids=lambda p: p.name)
def test_recorded_files_have_no_secrets(path: Path) -> None:
    text = path.read_text()
    assert leaks(json.loads(text) if path.suffix in {".har", ".json"} else text) == []
    assert viewers_left(text, STREAMERS) == []
