"""page: runtime의 공개 인터페이스와 웹 서버의 주소에서 본다. 화면은 test_page_editor.py에서 본다. 내용은 모두 가짜다."""

from pathlib import Path

import pytest
from test_web import call, web

from konuri.contract import LineRange, SummaryNode
from konuri.runtime import PageChanged, Runtime

__all__ = ["web"]

JSON = {"Content-Type": "application/json"}


def put(rt: Runtime, page: str, md: str) -> None:
    rt.write_page(page, md, rt.read_page(page)[1])


def test_make_nest_rename(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    assert (
        rt.list_pages() == [] and not (tmp_path / "ws/pages").exists()
    )  # 보기만 해서는 만들지 않는다
    assert rt.add_page() == "제목 없음"
    assert rt.add_page() == "제목 없음 2"
    video = rt.rename_page("제목 없음", " 영상 1.5화/완결 ")
    assert video == "영상 1.5화∕완결"  # /는 자리를 나누지 않는다
    under = rt.add_page(video)
    put(rt, video, "- #2.3 여기부터\n")
    put(rt, under, "아래 글")
    assert (tmp_path / "ws/pages" / f"{video}.md").read_text() == "- #2.3 여기부터\n"
    assert (tmp_path / "ws/pages" / video / "제목 없음.md").read_text() == "아래 글"
    with pytest.raises(ValueError, match="이미 있는"):
        rt.rename_page(video, "제목 없음 2")
    assert rt.rename_page(video, "abc") == "abc"
    assert rt.rename_page("abc", "ABC") == "ABC"  # 대소문자만 바꿔도 된다
    assert rt.list_pages() == ["ABC", "ABC/제목 없음", "제목 없음 2"]
    assert rt.read_page("ABC/제목 없음")[0] == "아래 글"
    (tmp_path / "ws/pages/ABC.md").unlink()  # 손으로 위 page만 지워도 아래 page에 닿는다
    assert rt.list_pages()[:2] == ["ABC", "ABC/제목 없음"]
    put(rt, "ABC", "다시")
    assert rt.read_page("ABC")[0] == "다시"


def test_does_not_overwrite_what_it_has_not_seen(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    page = rt.add_page()
    _, seen = rt.read_page(page)
    path = tmp_path / "ws/pages/제목 없음.md"
    path.write_text("다른 데서 쓴 글")
    with pytest.raises(PageChanged) as e:
        rt.write_page(page, "내 글", seen)
    assert e.value.md == path.read_text() == "다른 데서 쓴 글"
    seen = rt.write_page(page, "내 글", e.value.v)  # 보고 나서는 쓸 수 있다
    path.unlink()
    with pytest.raises(PageChanged) as e:
        rt.write_page(page, "또", seen)
    assert e.value.md is None and not path.exists()
    rt.write_page(page, "또", e.value.v)
    assert path.read_text() == "또"


def test_delete_and_restore_keep_every_word(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    top = rt.rename_page(rt.add_page(), "위")
    under = rt.rename_page(rt.add_page(top), "아래")
    put(rt, top, "위 글")
    put(rt, under, "아래 글")

    gone = rt.delete_page(top)
    assert rt.list_pages() == []
    rt.rename_page(rt.add_page(), "위")  # 그사이 같은 이름이 생겨도 덮지 않는다
    put(rt, "위", "새 글")
    assert rt.restore_page(gone) == "위 2"
    read = {p: rt.read_page(p)[0] for p in rt.list_pages()}
    assert read == {"위": "새 글", "위 2": "위 글", "위 2/아래": "아래 글"}
    with pytest.raises(ValueError):
        rt.restore_page(gone)  # 두 번은 없다

    gone = rt.delete_page("위 2/아래")
    rt.delete_page("위 2")
    assert rt.restore_page(gone) == "아래"  # 위 page가 없으면 맨 위로
    assert rt.read_page("아래")[0] == "아래 글"


BAD = [
    "..",
    "../밖",
    "가/../../밖",
    "/밖",
    "가//나",
    "",
    ".",
    ".trash",
    ".lock",
    "가\\..\\밖",
    "가\0",
    "가\n나",
]


def test_names_and_places_stay_inside(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    page = rt.rename_page(rt.add_page(), "가")
    outside = tmp_path / "ws/밖.md"
    outside.write_text("밖의 글")
    for bad in BAD:
        for act, more in (
            (rt.read_page, ()),
            (rt.write_page, ("x", "")),
            (rt.rename_page, ("x",)),
            (rt.delete_page, ()),
            (rt.add_page, ()),
            (rt.restore_page, ()),
        ):
            with pytest.raises(ValueError):
                act(bad, *more)
    for name in ("..", "../../밖", ".", "", ".숨김", "가\n나", "긴" * 100):
        with pytest.raises(ValueError):
            rt.rename_page(page, name)
    assert rt.rename_page(page, "가/../밖") == "가∕..∕밖"
    assert outside.read_text() == "밖의 글"


def test_links_do_not_reach_outside(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    rt.rename_page(rt.add_page(), "가")
    folder, outside = tmp_path / "ws/pages", tmp_path / "밖"
    outside.mkdir()
    (outside / "비밀.md").write_text("밖의 글")
    (folder / "파일.md").symlink_to(outside / "비밀.md")
    (folder / "가").symlink_to(outside)
    assert rt.list_pages() == ["가"]
    for page in ("파일", "가/비밀"):
        for act, more in ((rt.read_page, ()), (rt.write_page, ("x", "")), (rt.delete_page, ())):
            with pytest.raises(ValueError):
                act(page, *more)
    with pytest.raises(ValueError):
        rt.add_page("가")
    assert [p.name for p in outside.iterdir()] == ["비밀.md"]
    assert (outside / "비밀.md").read_text() == "밖의 글"


def test_pages_from_the_web(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    page = call(port, "POST", "/api/page/add", {}, JSON)[1]["page"]
    page = call(port, "POST", "/api/page/rename", {"page": page, "name": "모음"}, JSON)[1]["page"]
    under = call(port, "POST", "/api/page/add", {"under": page}, JSON)[1]["page"]
    assert call(port, "GET", "/api/pages") == (200, ["모음", under])
    status, one = call(port, "GET", "/api/page?page=%EB%AA%A8%EC%9D%8C")
    assert (status, one["md"]) == (200, "")
    body = {"page": page, "md": "- #1.1", "v": one["v"]}
    assert call(port, "POST", "/api/page", body, JSON)[0] == 200
    status, clash = call(port, "POST", "/api/page", {**body, "md": "덮기"}, JSON)
    assert status == 409 and clash["md"] == "- #1.1" and clash["v"]
    gone = call(port, "POST", "/api/page/delete", {"page": page}, JSON)[1]["gone"]
    assert call(port, "GET", "/api/pages") == (200, [])
    assert call(port, "POST", "/api/page/restore", {"gone": gone}, JSON)[1] == {"page": "모음"}
    assert rt.read_page("모음")[0] == "- #1.1"

    evil = {**JSON, "Origin": "http://example.com"}
    assert call(port, "POST", "/api/page/delete", {"page": page}, evil)[0] == 403
    assert call(port, "GET", "/api/page?page=../sources")[0] == 400

    assert call(port, "GET", "/api/marks") == (200, [{"id": sid, "candidates": []}])
    rt.write_node(sid, SummaryNode("p1", "가짜", LineRange(1, 10)))
    rt.title_candidates(sid, {"a 벌칙": "가짜 제목"})
    rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)
    [one] = call(port, "GET", "/api/marks")[1]
    assert one["candidates"][1] == {"number": 2, "title": "가짜 제목", "group": None, "used": True}
    assert [c["number"] for c in one["candidates"]] == [1, 2, 3, 4]
