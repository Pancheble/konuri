"""사이드바의 폴더와 순서, page를 다른 page 아래로 옮기기. 옮기다 잃는 것이 없는지를 먼저 본다. 내용은 모두 가짜다."""

import json
from pathlib import Path
from typing import Any

import pytest
from test_pages import put
from test_web import call, web

from konuri.runtime import CandidateChanged, Runtime
from konuri.runtime.changes import Changes

__all__ = ["web"]


def pages(rt: Runtime) -> dict[str, str]:
    return {p: rt.read_page(p)[0] for p in rt.list_pages()}


@pytest.fixture
def rt(tmp_path: Path) -> Runtime:
    """가(가/나, 가/나/다), 라."""
    rt = Runtime(tmp_path / "ws")
    for under, name in ((None, "가"), ("가", "나"), ("가/나", "다"), (None, "라")):
        put(rt, rt.rename_page(rt.add_page(under), name), f"{name}의 글")
    return rt


def test_move_under_another_and_back(rt: Runtime) -> None:
    assert rt.rename_page("가/나", under="라") == "라/나"
    assert pages(rt) == {
        "가": "가의 글",
        "라": "라의 글",
        "라/나": "나의 글",
        "라/나/다": "다의 글",
    }
    assert not (rt.workspace.root / "pages/가").exists()  # 빈 폴더가 남지 않는다
    assert rt.rename_page("라/나", under="") == "나"
    assert rt.rename_page("나", under="") == "나"
    assert list(pages(rt)) == ["가", "나", "나/다", "라"]


def test_refused_moves_change_nothing(rt: Runtime) -> None:
    put(rt, rt.rename_page(rt.add_page("라"), "가"), "다른 가")
    before = pages(rt)
    for under in ("가", "가/나", "가/나/다", "라", "없는 page", "..", "/"):
        with pytest.raises(ValueError):
            rt.rename_page("가", under=under)
        assert pages(rt) == before
    deep = "긴" * 60  # 겹겹이 쌓아 읽을 수 없게 되는 자리로는 가지 않는다
    top = rt.rename_page(rt.add_page(), deep)
    with pytest.raises(ValueError, match="여러 겹"):
        for _ in range(10):
            new = rt.rename_page(rt.add_page(), deep + "끝")
            top = rt.rename_page(new, under=top)
    assert deep + "끝" in rt.list_pages()


def test_stopped_while_moving(rt: Runtime, monkeypatch: pytest.MonkeyPatch) -> None:
    before = pages(rt)
    rename = Path.rename

    def broken(error: BaseException) -> None:
        def act(self: Path, to: Path) -> Path:
            if self.name == "가.md":
                raise error
            return rename(self, to)

        monkeypatch.setattr(Path, "rename", act)

    broken(PermissionError("가짜"))
    with pytest.raises(OSError):
        rt.rename_page("가", under="라")
    assert pages(rt) == before  # 글을 못 옮기면 아래 page도 제자리다

    broken(KeyboardInterrupt())  # 아래 page만 옮기고 꺼졌다
    with pytest.raises(KeyboardInterrupt):
        rt.rename_page("가", under="라")
    monkeypatch.setattr(Path, "rename", rename)
    assert sorted(t for t in pages(rt).values() if t) == sorted(before.values())
    assert rt.rename_page("가", under="라") == "라/가"  # 다시 하면 마저 옮긴다
    assert sorted(pages(rt).values()) == sorted(before.values())
    assert "라/가/나/다" in rt.list_pages()


def test_place_follows_the_page(rt: Runtime) -> None:
    [f] = rt.save_side_folders("page", [{"name": " 12월  영상 "}])["page"]["folders"]
    assert f["name"] == "12월 영상"
    rt.arrange_side("page", "가", f["id"], ["가"])
    rt.arrange_side("page", "라", None, ["라"])
    rt.arrange_side("page", "가/나", None, ["가/나"])
    assert rt.rename_page("가", "마") == "마"
    side = rt.read_side()["page"]
    assert side["folder"] == {"마": f["id"]} and side["order"] == ["마", "라", "마/나"]
    gone = rt.delete_page("마")  # 되살리면 있던 폴더로 돌아간다
    assert rt.restore_page(gone) == "마" and rt.read_side()["page"] == side
    rt.rename_page("마", under="라")  # 아래 page는 폴더에 들지 않는다
    side = rt.read_side()["page"]
    assert side["folder"] == {} and side["order"] == ["라/마", "라", "라/마/나"]

    new = rt.add_page()
    rt.arrange_side("page", new, f["id"], [new])
    rt.delete_page(new)
    assert rt.add_page() == new  # 이름이 같은 새 page는 지운 page의 폴더에 들지 않는다
    assert rt.read_side()["page"]["folder"] == {}


def test_only_its_own_file(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    put(rt, rt.add_page(), "글")
    files = [p for p in rt.workspace.root.rglob("*") if p.is_file() and p.name != ".lock"]
    before = {p: p.read_bytes() for p in files}
    empty: dict[str, Any] = {"folders": [], "folder": {}, "order": []}
    assert call(port, "GET", "/api/side") == (200, {"source": empty, "page": empty})
    assert not rt.workspace.side_folders_path().exists()

    def folders(*given: dict[str, str]) -> tuple[int, dict[str, dict[str, object]]]:
        return call(port, "POST", "/api/side/folders", {"kind": "source", "folders": list(given)})

    status, got = folders({"name": "하나"}, {"name": "둘"})
    assert status == 200
    a, b = rt.read_side()["source"]["folders"]
    assert got["source"]["folders"] == [a, b] and got["page"] == empty
    move = {"kind": "source", "id": sid, "folder": a["id"], "order": ["없어진 것", sid]}
    assert call(port, "POST", "/api/side/put", move)[0] == 200
    assert folders(b, {**a, "name": "새 이름"})[0] == 200
    side = rt.read_side()["source"]
    assert [f["name"] for f in side["folders"]] == ["둘", "새 이름"]
    assert side["folder"] == {sid: a["id"]} and side["order"] == ["없어진 것", sid]

    for wrong in ({"folder": "x"}, {"kind": "chat"}, {"order": "x"}, {"order": [1]}, {"id": 1}):
        assert call(port, "POST", "/api/side/put", {**move, **wrong})[0] == 400
    assert folders({"name": " "})[0] == 400
    assert rt.read_side()["source"] == side
    assert folders(b)[0] == 200  # 지운 폴더에 있던 것은 밖으로 나온다
    assert rt.read_side()["source"]["folder"] == {}
    assert {p: p.read_bytes() for p in files} == before

    path = rt.workspace.side_folders_path()
    path.write_text("{깨진 것")
    assert rt.read_side()["source"] == empty  # 목록은 뜬다
    assert folders({"name": "새"})[0] == 400 and path.read_text() == "{깨진 것"  # 덮지 않는다
    assert rt.rename_page("제목 없음", "이름") == "이름"
    odds: tuple[Any, ...] = ([], {"source": {"folders": [{"name": "x"}]}}, {"page": {"order": 3}})
    for odd in odds:
        path.write_text(json.dumps(odd))
        assert rt.read_side()["page"] == empty


def test_undo_the_chat_after_moving(rt: Runtime) -> None:
    """채팅이 고친 page를 폴더에 넣고, 이름을 바꾸고, 다른 page 아래로 옮긴 뒤에 되돌려도 글을 잃지 않는다."""
    log = Changes(rt, "a" * 32)
    [f] = rt.save_side_folders("page", [{"name": "폴더"}])["page"]["folders"]

    def last() -> str:
        return log.listing()[-1]["id"]

    log.write_page("라", *rt.read_page("라"), "채팅이 고친 글", "고쳤어요")
    rt.arrange_side("page", "라", f["id"], ["라"])
    assert rt.rename_page("라", "마") == "마" and rt.rename_page("마", under="가") == "가/마"
    log.undo(last())
    assert rt.read_page("가/마")[0] == "라의 글"

    log.write_page("가/마", *rt.read_page("가/마"), "또 고친 글", "고쳤어요")
    rt.rename_page("가/마", under="")
    put(rt, rt.rename_page(rt.add_page("가"), "마"), "그 자리에 새로 쓴 글")
    with pytest.raises(CandidateChanged):  # 옮긴 자리에 생긴 딴 page를 덮지 않는다
        log.undo(last())
    assert rt.read_page("가/마")[0] == "그 자리에 새로 쓴 글"
    assert rt.read_page("마")[0] == "또 고친 글"

    new = log.add_page(None, "채팅이 만든 것", "만든 글")
    rt.rename_page("가/나/다", under=new)
    with pytest.raises(CandidateChanged):  # 아래로 옮겨 넣은 page까지 지우지 않는다
        log.undo(last())
    assert rt.read_page(f"{new}/다")[0] == "다의 글"
    rt.rename_page(f"{new}/다", under="")
    assert rt.rename_page(new, under="가") == f"가/{new}"
    log.undo(last())
    assert f"가/{new}" not in rt.list_pages() and "다" in rt.list_pages()
