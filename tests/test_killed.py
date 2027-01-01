"""쓰는 도중 강제로 꺼진 뒤(#186): 우리가 쓴 것은 이어서 다시 쓰고, 편집자가 고친 것은 그대로 지킨다.

runtime이 파일 하나를 쓰거나 지우는 자리를 차례로 하나씩 끊고, 새 runtime으로 이어 본다. 내용은 모두 가짜다.
"""

from collections.abc import Callable
from pathlib import Path

import pytest
from test_candidates import cand
from test_memory import SOURCE, person, source
from test_runtime import FakeEngine, runtime

import konuri.runtime
from konuri.contract import MemoryPlace
from konuri.runtime import Runtime


class Killed(BaseException):
    """강제 종료. except Exception에 잡히지 않는다."""


def killed_at(monkeypatch: pytest.MonkeyPatch, nth: int, act: Callable[[], object]) -> bool:
    """act를 하다가 nth번째 파일 쓰기나 지우기 바로 앞에서 끊는다. 그만큼 없었으면 False."""
    real = konuri.runtime._write_text  # pyright: ignore[reportPrivateUsage]
    real_unlink = Path.unlink
    count = 0

    def step() -> None:
        nonlocal count
        count += 1
        if count == nth:
            raise Killed

    def write(path: Path, text: str) -> None:
        step()
        real(path, text)

    def unlink(path: Path, missing_ok: bool = False) -> None:
        step()
        real_unlink(path, missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(konuri.runtime, "_write_text", write)
        patch.setattr(Path, "unlink", unlink)
        try:
            act()
        except Killed:
            return True
    return False


# 쓰기마다: (앞서 한 것, 끊기는 쓰기, 쓰인 파일)
Write = Callable[[Runtime, str], object]
WRITES: dict[str, tuple[Write, Write]] = {
    "새 후보": (
        lambda rt, sid: rt.read_memory_index(sid),
        lambda rt, sid: rt.write_candidate(sid, cand("장면", 1, 2)),
    ),
    "고친 후보": (
        lambda rt, sid: rt.write_candidate(sid, cand("장면", 1, 2)),
        lambda rt, sid: rt.write_candidate(sid, cand("장면", 1, 3)),
    ),
    "새 문서": (
        lambda rt, sid: rt.read_memory_index(sid),
        lambda rt, sid: rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜 곰")),
    ),
    "덧붙인 문서": (
        lambda rt, sid: rt.add_memory(sid, person("가짜 곰")),
        lambda rt, sid: rt.add_memory(sid, person("가짜 곰")),
    ),
}


@pytest.mark.parametrize("name", WRITES)
def test_resumes_after_killed_mid_write(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    before, write = WRITES[name]
    nth = 0
    for nth in range(1, 20):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        before(rt, sid)
        if not killed_at(monkeypatch, nth, lambda: write(rt, sid)):
            break
        again = runtime(ws, FakeEngine())
        write(again, sid)  # 편집자가 고쳤다고 하며 멈추면 안 된다
        if name == "덧붙인 문서":  # add_memory는 멈추지 않고 읽지 않은 채로 두니, 고쳐 써 봐야 안다
            again.write_memory(sid, MemoryPlace.SOURCE, person("가짜 곰"))
    assert nth > 2, "끊어 본 자리가 없다"


@pytest.mark.parametrize("name", WRITES)
def test_still_guards_an_edit_after_killed(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    before, write = WRITES[name]
    for nth in range(1, 20):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        before(rt, sid)
        if not killed_at(monkeypatch, nth, lambda: write(rt, sid)):
            break
        root = ws / "ws"
        folders = [root / "sources" / sid / "candidates", root / "sources" / sid / "memory"]
        files = [p for folder in folders for p in folder.glob("*.md")]
        for p in files:  # 꺼진 뒤에 편집자가 고친다
            p.write_text(p.read_text(encoding="utf-8") + "\n편집자가 덧붙인 줄\n", encoding="utf-8")
        edited = {p: p.read_bytes() for p in files}
        if not files:  # 파일이 아직 없으면 고칠 것도 없다
            continue
        again = runtime(ws, FakeEngine())
        if name == "덧붙인 문서":  # 덧붙이기는 고친 글 뒤에 잇되, 읽지 않은 채로 둔다
            write(again, sid)
            with pytest.raises(ValueError, match="직접 고쳤어요"):
                again.write_memory(sid, MemoryPlace.SOURCE, person("가짜 곰"))
            assert all("편집자가 덧붙인 줄" in p.read_text(encoding="utf-8") for p in files)
        else:
            with pytest.raises(ValueError, match="직접 고쳤어요"):
                write(again, sid)
            assert {p: p.read_bytes() for p in files} == edited


# 올리기와 합치기(#188): 옮긴 뒤 옛 것을 지우기까지 가야 끝난다
MOVES: dict[str, Write] = {
    "올리기": lambda rt, sid: rt.promote_memory(sid, "가짜 곰"),
    "합치기": lambda rt, sid: rt.merge_memory(sid, "가짜 곰", ["곰곰", "곰님"]),
}


def before_move(rt: Runtime, sid: str) -> None:
    for name in ("가짜 곰", "곰곰", "곰님"):
        rt.write_memory(sid, SOURCE, person(name, body=person(name).body + f"\n{name}의 줄"))
    rt.write_candidate(sid, cand("장면", 1, 2, body=cand("장면", 1, 2).body + "\n[[곰곰]]"))


def memory_files(ws: Path) -> dict[str, str]:
    """메모리와 후보 폴더의 파일. 읽은 표시와 바뀐 기록은 있는지만 본다(끊긴 자리의 두 줄짜리 표시는 남아도 된다)."""
    return {
        str(p.relative_to(ws)): ""
        if ".seen" in p.name or p.suffix == ".history"
        else p.read_text(encoding="utf-8")
        for p in ws.rglob("*")
        if p.parent.name in ("memory", "candidates") and p.name != ".lock" and p.suffix != ".part"
    }


@pytest.mark.parametrize("name", MOVES)
def test_move_finishes_after_killed(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    move = MOVES[name]
    clean = runtime(tmp_path / "clean", FakeEngine())
    sid = source(clean, sample)
    before_move(clean, sid)
    move(clean, sid)
    done = memory_files(tmp_path / "clean" / "ws")
    nth = 0
    for nth in range(1, 100):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        source(rt, sample)
        before_move(rt, sid)
        if not killed_at(monkeypatch, nth, lambda: move(rt, sid)):
            break
        move(runtime(ws, FakeEngine()), sid)  # 다시 부르면 끝까지 간다
        assert memory_files(ws / "ws") == done, f"{nth}번째에서 끊음"
    assert nth > 4, "끊어 본 자리가 없다"


@pytest.mark.parametrize("name", MOVES)
def test_move_keeps_edit_after_killed(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    move = MOVES[name]
    for nth in range(1, 100):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        before_move(rt, sid)
        if not killed_at(monkeypatch, nth, lambda: move(rt, sid)):
            break
        docs = list((ws / "ws").rglob("memory/*.md"))
        for i, p in enumerate(docs):  # 꺼진 뒤에 편집자가 고친다
            p.write_text(p.read_text(encoding="utf-8") + f"편집자 {i}\n", encoding="utf-8")
        edited = {p: p.read_bytes() for p in docs}
        try:
            move(runtime(ws, FakeEngine()), sid)
        except ValueError:
            assert {p: p.read_bytes() for p in docs} == edited, f"{nth}번째에서 끊음"
        else:
            left = "".join(p.read_text(encoding="utf-8") for p in (ws / "ws").rglob("memory/*.md"))
            assert all(f"편집자 {i}\n" in left for i in range(len(docs))), f"{nth}번째에서 끊음"


def test_killed_promote_does_not_mark_an_edit_as_read(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    nth = 0
    for nth in range(1, 20):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        path = rt.write_memory(sid, SOURCE, person("가짜 곰"))
        path.write_text(path.read_text(encoding="utf-8") + "편집자의 줄\n", encoding="utf-8")
        if not killed_at(monkeypatch, nth, lambda: rt.promote_memory(sid, "가짜 곰")):
            break
        if not path.exists():
            continue
        with pytest.raises(ValueError, match="직접 고쳤어요"):
            runtime(ws, FakeEngine()).write_memory(sid, SOURCE, person("가짜 곰"))
    assert nth > 3, "끊어 본 자리가 없다"
