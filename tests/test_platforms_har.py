"""커밋된 HAR과 녹화 응답에 쿠키, 토큰, 인증 헤더가 남아 있으면 떨어진다."""

import json
from pathlib import Path
from typing import Any

import pytest

from konuri_platforms.har import REDACTED, keep_hosts, leaks, scrub

RECORDED = Path(__file__).parent / "platforms"
JWT = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJl"


def dirty() -> Any:
    body = {
        "content": {"accessToken": "abc123", "rowKey": "20261208_AB12CD34_1_c", "author": "글쓴이"}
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
        "abc123",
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


def test_keep_hosts_drops_other_hosts() -> None:
    kept = keep_hosts(dirty(), ["example.com"])
    assert [e["request"]["url"][:23] for e in kept["log"]["entries"]] == ["https://api.example.com"]


@pytest.mark.parametrize("path", sorted(RECORDED.rglob("*.*")), ids=lambda p: p.name)
def test_recorded_files_have_no_secrets(path: Path) -> None:
    text = path.read_text()
    assert leaks(json.loads(text) if path.suffix in {".har", ".json"} else text) == []
