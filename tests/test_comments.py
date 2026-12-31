"""comment와 바뀐 기록: runtime의 공개 인터페이스와 웹 서버의 주소에서 본다. 내용은 모두 가짜다."""

from pathlib import Path

import pytest
from test_filter import make
from test_web import call, web

__all__ = ["web"]

JSON = {"Content-Type": "application/json"}


def test_comments_and_closing_are_kept_in_order(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)  # a를 쓰고 b를 뺀 것이 이미 기록에 있다
    assert [(e["on"], e["by"], e["used"]) for e in rt.read_comments(sid)] == [
        ("a 벌칙", "agent", True),
        ("b 노래", "agent", False),
    ]
    first = rt.add_comment(sid, "c 게임", "앞이 길어요\u2028 둘째 줄", by="editor")
    second = rt.add_comment(sid, None, "방송 전체에 단 것")
    rt.mark_used(sid, used=["c 게임"], by="editor")
    rt.mark_used(sid, used=["c 게임"])  # 달라진 것이 없으면 남기지 않는다
    rt.mark_used(sid, unmarked=["c 게임"])
    got = rt.read_comments(sid)[2:]
    assert [e["on"] for e in got] == ["c 게임", None, "c 게임", "c 게임"]
    assert [e["by"] for e in got] == ["editor", "agent", "editor", "agent"]
    assert [e["used"] for e in got[2:]] == [True, None]
    assert got[0] == first and got[1] == second and first["at"]

    edited = rt.edit_comment(sid, first["id"], "고친 글")
    assert (edited["md"], edited["by"], edited["at"]) == ("고친 글", "editor", first["at"])
    assert edited["edited"]
    rt.delete_comment(sid, second["id"])
    assert [e.get("md") for e in rt.read_comments(sid)[2:]] == ["고친 글", None, None]

    rt.write_raw(sid)  # raw에는 들어가지 않는다
    raw = (rt.workspace.source_dir(sid) / "raw.json").read_text(encoding="utf-8")
    assert "고친 글" not in raw
    assert got[0]["id"] not in raw

    for bad in (
        lambda: rt.add_comment(sid, "c 게임", "  \n"),
        lambda: rt.add_comment(sid, "없음", "글"),
        lambda: rt.add_comment(sid, None, "글", by="시청자"),
        lambda: rt.edit_comment(sid, second["id"], "지운 것"),
        lambda: rt.delete_comment(sid, got[2]["id"]),  # 바뀐 기록은 지우지 못한다
        lambda: rt.read_comments("없는source"),
    ):
        with pytest.raises(ValueError):
            bad()
    assert len(rt.read_comments(sid)) == 5


def test_editor_comments_from_the_web(web: tuple[object, str, int]) -> None:
    _, sid, port = web
    body = {"source": sid, "name": "c 게임", "md": "가짜 글", "by": "agent"}
    status, made = call(port, "POST", "/api/comment", body, JSON)
    assert status == 200 and made["by"] == "editor"  # 누가 썼는지는 화면이 정하지 못한다
    one = {"source": sid, "id": made["id"]}
    assert call(port, "POST", "/api/comment/edit", {**one, "md": "고침"}, JSON)[0] == 200
    call(port, "POST", "/api/used", {"source": sid, "name": "c 게임", "used": True}, JSON)
    status, got = call(port, "GET", f"/api/comments?source={sid}")
    assert [(e["by"], e.get("md"), e.get("used")) for e in got[-2:]] == [
        ("editor", "고침", None),
        ("editor", None, True),
    ]
    assert call(port, "POST", "/api/comment/delete", one, JSON)[0] == 200
    assert call(port, "POST", "/api/comment/delete", one, JSON)[0] == 400
    assert (
        call(port, "POST", "/api/comment", {"source": sid, "md": "source"}, JSON)[1]["on"] is None
    )
    other = {**JSON, "Origin": "http://example.com"}
    assert call(port, "POST", "/api/comment", body, other)[0] == 403
