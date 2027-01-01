"""editor가 쓴 memory와 about을 지키고 되돌리기(ADR-0028, #232). 런타임의 공개 동작에서 본다.

이름과 글은 모두 가짜다.
"""

import dataclasses
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from test_killed import killed_at
from test_memory import EDITOR, SOURCE, STREAMER, TERM_BODY, person, source, term
from test_runtime import FakeEngine, runtime

from konuri.contract import MemoryDoc, MemoryKind
from konuri.runtime import MemoryChanged, Runtime

KEY = "chzzk-c1"
MEANING = "## 뜻\n밥 먹으러 간다는 말"
MINE = "사실은 집에 간다는 말"
BLOCKED = "빼거나 바꿀 수 없어서"


@pytest.fixture
def rt(tmp_path: Path) -> Runtime:
    return runtime(tmp_path, FakeEngine())


@pytest.fixture
def sid(rt: Runtime, sample: Path) -> str:
    return source(rt, sample)


def fixed(body: str = TERM_BODY) -> str:
    """editor가 뜻 칸을 고친 글."""
    return body.replace(MEANING, f"## 뜻\n{MINE}")


def edit(rt: Runtime, body: str, name: str = "밥 하", to: str | None = None) -> str:
    """editor가 화면에서 본 것을 고쳐 저장한다. 바뀐 기록의 id를 준다."""
    seen = rt.see_memory(STREAMER, KEY, name)
    doc = MemoryDoc(to or name, seen["kind"], seen["description"], body)
    return rt.edit_memory(STREAMER, KEY, name, doc, seen["version"])["changes"][-1]["id"]


def text_of(rt: Runtime, name: str = "밥 하") -> str:
    return rt.see_memory(STREAMER, KEY, name)["body"]


def test_agent_can_only_append_to_what_the_editor_wrote(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term())
    edit(rt, fixed())
    with pytest.raises(ValueError, match="직접 고쳤어요"):  # 아직 다시 읽지 않았다
        rt.write_memory(sid, STREAMER, term())
    for _ in range(2):  # 몇 번을 다시 읽어도 같다
        rt.read_memory(sid, STREAMER, "밥 하")
        for body in (
            TERM_BODY,  # 바꾼다
            fixed().replace(MINE, "모름"),  # 뺀다
            fixed().replace(MINE, f"앞에 끼운 말\n{MINE}"),
            fixed().replace(MINE, f"{MINE}이 아니다"),  # 줄 안에서 뜻을 뒤집는다
            fixed().replace("## 뜻", "## 뜻풀이") + "\n## 뜻\n딴말",
        ):
            with pytest.raises(ValueError, match=BLOCKED) as e:
                rt.write_memory(sid, STREAMER, term(body=body))
            assert MINE in str(e.value)
        with pytest.raises(ValueError, match="편집자가 쓴 글이 있는"):
            rt.delete_memory(sid, STREAMER, "밥 하")
    # 그 칸 뒤에 덧붙이고, agent가 쓴 다른 칸은 고친다
    body = fixed().replace(MINE, f"{MINE}\n요즘은 끝인사로도 쓴다").replace("갑자기", "문득")
    rt.write_memory(sid, STREAMER, term(body=body))
    seen = rt.see_memory(STREAMER, KEY, "밥 하")
    assert seen["body"] == body and seen["mine"] == {"## 뜻": MINE}
    # 덧붙인 글은 agent의 것이라 다시 고친다
    rt.write_memory(sid, STREAMER, term(body=body.replace("끝인사", "첫인사")))
    # editor가 그 칸을 다시 고쳐 저장하면 덧붙은 글까지 editor의 것이다
    edit(rt, body.replace("끝인사로도 쓴다", "안 쓴다"))
    assert rt.see_memory(STREAMER, KEY, "밥 하")["mine"] == {"## 뜻": f"{MINE}\n요즘은 안 쓴다"}


def test_a_doc_the_editor_wrote_keeps_its_head(rt: Runtime, sid: str) -> None:
    """빈 칸이 있어도 받는다. 빈 칸은 agent가 채우고, 이름과 종류와 한 줄 설명은 바꾸지 못한다."""
    doc = MemoryDoc("집 가", MemoryKind.TERM, "", f"## 뜻\n{MINE}")
    seen = rt.edit_memory(STREAMER, KEY, None, doc, None)
    assert (seen["description"], seen["body"]) == ("", f"## 뜻\n{MINE}")
    rt.read_memory(sid, STREAMER, "집 가")
    full = MemoryDoc("집 가", MemoryKind.TERM, "방송 끝", fixed())
    with pytest.raises(ValueError, match="고칠 것"):  # agent는 지금처럼 다 채워야 한다
        rt.write_memory(sid, STREAMER, dataclasses.replace(doc, description="방송 끝"))
    with pytest.raises(ValueError, match=BLOCKED):
        rt.write_memory(sid, STREAMER, full)
    with pytest.raises(ValueError, match="이름"):
        rt.edit_memory(STREAMER, KEY, None, dataclasses.replace(doc, name=" "), None)
    with pytest.raises(MemoryChanged):  # 있는 이름으로 새로 적으면 덮지 않는다
        rt.edit_memory(STREAMER, KEY, None, dataclasses.replace(doc, body="딴 글"), None)


def test_editing_the_file_by_hand_is_guarded_too(rt: Runtime, sid: str) -> None:
    path = rt.write_memory(sid, STREAMER, term())
    path.write_text(fixed(path.read_text(encoding="utf-8")), encoding="utf-8")
    got = rt.read_memory(sid, STREAMER, "밥 하")
    with pytest.raises(ValueError, match=BLOCKED):
        rt.write_memory(sid, STREAMER, term())
    rt.write_memory(sid, STREAMER, got)
    (made, by_hand) = rt.see_memory(STREAMER, KEY, "밥 하")["changes"]
    assert (made["by"], by_hand["by"]) == ("agent", "editor")
    assert MINE not in by_hand["before"] and MINE in by_hand["after"]
    rt.undo_memory(STREAMER, KEY, "밥 하", by_hand["id"])
    assert text_of(rt) == TERM_BODY
    # 머리를 깨뜨린 파일도 잃지 않는다. 화면에서 고쳐 쓰면 다시 읽힌다
    broken = f"머리가 없는 글\n## 뜻\n{MINE}\n"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ValueError, match="머리"):
        rt.read_memory(sid, STREAMER, "밥 하")
    with pytest.raises(ValueError):
        rt.write_memory(sid, STREAMER, term())
    assert path.read_text(encoding="utf-8") == broken


def test_docs_from_before_the_marks(rt: Runtime, sid: str) -> None:
    """기록이 없던 때의 문서: agent가 쓴 그대로면 agent의 것, 고쳐져 있으면 모두 editor의 것으로 본다."""

    def forget(path: Path) -> None:
        path.with_name(path.name + ".history").unlink()

    same = rt.write_memory(sid, STREAMER, term("그대로"))
    changed = rt.write_memory(sid, STREAMER, term("고침"))
    gone = rt.write_memory(sid, STREAMER, term("지움"))
    changed.write_text(fixed(changed.read_text(encoding="utf-8")), encoding="utf-8")
    gone.unlink()
    for p in (same, changed, gone):
        forget(p)
    rt.write_memory(sid, STREAMER, term("그대로", fixed()))
    assert rt.see_memory(STREAMER, KEY, "그대로")["mine"] == {}
    for name, why in (("고침", BLOCKED), ("지움", "지웠어요")):
        try:
            rt.read_memory(sid, STREAMER, name)
        except ValueError:
            assert name == "지움"
        with pytest.raises(ValueError, match=why):
            rt.write_memory(sid, STREAMER, term(name))
    assert rt.see_memory(STREAMER, KEY, "고침")["changes"] == []  # 전의 글을 몰라 되돌릴 것이 없다


def test_removed_names_stay_removed(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term())
    rt.remove_memory(STREAMER, KEY, "밥 하", rt.see_memory(STREAMER, KEY, "밥 하")["version"])
    rt.write_memory(sid, SOURCE, term())
    for _ in range(2):
        with pytest.raises(ValueError, match="없는 문서"):
            rt.read_memory(sid, STREAMER, "밥 하")
        with pytest.raises(ValueError, match="지웠어요"):
            rt.write_memory(sid, STREAMER, term())
        with pytest.raises(ValueError, match="지웠어요"):  # 올려서 되살리지도 못한다
            rt.promote_memory(sid, "밥 하")
    assert [e.name for e in rt.read_memory_index(sid, SOURCE)] == ["밥 하"]
    removed = rt.memory_changes(STREAMER, KEY)[-1]
    assert (removed["name"], removed["by"], removed["after"]) == ("밥 하", "editor", None)
    rt.undo_memory(STREAMER, KEY, "밥 하", removed["id"])
    assert text_of(rt) == TERM_BODY
    rt.read_memory(sid, STREAMER, "밥 하")
    rt.write_memory(sid, STREAMER, term(body=fixed()))  # 되돌리면 전처럼 agent의 문서다
    # source memory에서 지운 이름도 add_memory로 되살리지 못하고, editor가 다시 적으면 풀린다
    rt.remove_memory(SOURCE, sid, "밥 하", rt.see_memory(SOURCE, sid, "밥 하")["version"])
    with pytest.raises(ValueError, match="지웠어요"):
        rt.add_memory(sid, term())
    rt.edit_memory(SOURCE, sid, None, term(body=f"## 뜻\n{MINE}"), None)
    rt.add_memory(sid, term())
    seen = rt.see_memory(SOURCE, sid, "밥 하")
    assert seen["mine"]["## 뜻"] == MINE and seen["body"].startswith(f"## 뜻\n{MINE}\n밥 먹으러")


def test_agent_docs_are_still_free(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term())
    rt.write_memory(sid, STREAMER, term(body=fixed()))
    rt.delete_memory(sid, STREAMER, "밥 하")
    rt.write_memory(sid, STREAMER, term())  # agent가 지운 이름은 다시 쓴다
    assert [c["by"] for c in rt.memory_changes(STREAMER, KEY)] == ["agent"] * 4


def own(rt: Runtime, sid: str, name: str, line: str) -> None:
    """source memory의 문서에서 editor가 '누구인가'를 고친다."""
    seen = rt.see_memory(SOURCE, sid, name)
    doc = MemoryDoc(
        name, seen["kind"], seen["description"], seen["body"].replace("고정 시청자", line)
    )
    rt.edit_memory(SOURCE, sid, name, doc, seen["version"])
    rt.read_memory(sid, SOURCE, name)


def test_merge_and_promote_keep_what_the_editor_wrote(rt: Runtime, sid: str) -> None:
    for name in ("콩", "콩콩", "콩님"):
        rt.write_memory(sid, SOURCE, person(name))
    own(rt, sid, "콩콩", "하루의 친구 [[콩님]]")
    rt.add_memory(sid, person("콩콩", "## 누구인가\n뒤에 덧붙인 줄"))
    own(rt, sid, "콩님", "노래를 하는 사람")
    rt.merge_memory(sid, "콩", ["콩콩", "콩님"])
    seen = rt.see_memory(SOURCE, sid, "콩")
    mine = "하루의 친구 [[콩]]\n노래를 하는 사람"
    assert seen["mine"] == {"## 누구인가": mine}
    assert seen["body"].startswith(f"## 누구인가\n{mine}\n고정 시청자\n뒤에 덧붙인 줄\n")
    path = rt.promote_memory(sid, "콩")
    assert rt.see_memory(STREAMER, KEY, "콩")["mine"] == {"## 누구인가": mine}
    with pytest.raises(ValueError, match=BLOCKED):
        rt.write_memory(sid, STREAMER, person("콩"))
    assert mine in path.read_text(encoding="utf-8")


def test_merge_does_not_drop_a_description_the_editor_wrote(rt: Runtime, sid: str) -> None:
    def describe(name: str, line: str) -> None:
        seen = rt.see_memory(SOURCE, sid, name)
        doc = MemoryDoc(name, seen["kind"], line, seen["body"])
        rt.edit_memory(SOURCE, sid, name, doc, seen["version"])
        rt.read_memory(sid, SOURCE, name)

    for name in ("콩", "콩콩", "콩님"):
        rt.write_memory(sid, SOURCE, person(name))
    describe("콩콩", "하루의 친구")
    rt.merge_memory(sid, "콩", ["콩콩"])
    assert rt.see_memory(SOURCE, sid, "콩")["description"] == "하루의 친구"
    describe("콩님", "하루의 동생")
    rt.read_memory(sid, SOURCE, "콩")
    with pytest.raises(ValueError, match="한 줄 설명이 서로 달라서"):
        rt.merge_memory(sid, "콩", ["콩님"])
    assert rt.see_memory(SOURCE, sid, "콩님")["description"] == "하루의 동생"


def test_undo_and_stale_screens(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term())
    old = rt.see_memory(STREAMER, KEY, "밥 하")
    change = edit(rt, fixed())
    with pytest.raises(MemoryChanged):  # 화면이 본 뒤에 바뀌었다
        rt.edit_memory(STREAMER, KEY, "밥 하", term(body="늦은 글"), old["version"])
    with pytest.raises(MemoryChanged):
        rt.remove_memory(STREAMER, KEY, "밥 하", old["version"])
    with pytest.raises(MemoryChanged):  # 바로 앞의 것만 되돌린다
        rt.undo_memory(STREAMER, KEY, "밥 하", old["changes"][-1]["id"])
    rt.read_memory(sid, STREAMER, "밥 하")
    appended = fixed().replace(MINE, f"{MINE}\n덧붙임")
    rt.write_memory(sid, STREAMER, term(body=appended))
    with pytest.raises(MemoryChanged):  # 되돌리기 전에 agent가 덧붙였다
        rt.undo_memory(STREAMER, KEY, "밥 하", change)
    assert text_of(rt) == appended
    last = rt.see_memory(STREAMER, KEY, "밥 하")["changes"][-1]
    assert (last["by"], last["can_undo"]) == ("agent", True)
    rt.undo_memory(STREAMER, KEY, "밥 하", last["id"])
    seen = rt.see_memory(STREAMER, KEY, "밥 하")
    assert seen["body"] == fixed() and seen["mine"] == {"## 뜻": MINE}  # 표시도 같이 돌아온다
    rt.undo_memory(STREAMER, KEY, "밥 하", seen["changes"][-1]["id"])  # 다시 적기
    assert text_of(rt) == appended
    # agent가 새로 적은 것을 되돌리면 지운 것과 같다
    rt.write_memory(sid, STREAMER, term("새것"))
    rt.undo_memory(STREAMER, KEY, "새것", rt.memory_changes(STREAMER, KEY)[-1]["id"])
    with pytest.raises(ValueError, match="지웠어요"):
        rt.write_memory(sid, STREAMER, term("새것"))


def test_renaming_and_undoing_it(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term())
    rt.write_memory(sid, STREAMER, term("국 하"))
    with pytest.raises(ValueError, match="이미 있어요"):
        edit(rt, TERM_BODY, to="국 하")
    change = edit(rt, TERM_BODY, to="집 가")
    seen = rt.see_memory(STREAMER, KEY, "집 가")
    assert (seen["mine"], seen["source"]) == ({"name": "집 가"}, sid)  # 고친 것은 이름뿐이다
    assert sorted(e.name for e in rt.read_memory_index(sid)) == ["국 하", "집 가"]
    with pytest.raises(ValueError, match="지웠어요"):  # 옛 이름으로 또 만들지 않는다
        rt.write_memory(sid, STREAMER, term())
    for now, before in (("집 가", "밥 하"), ("밥 하", "집 가")):  # 되돌리고, 그것을 또 되돌린다
        rt.undo_memory(STREAMER, KEY, now, change)
        assert text_of(rt, before) == TERM_BODY
        with pytest.raises(ValueError, match="없는 문서"):
            rt.see_memory(STREAMER, KEY, now)
        change = rt.see_memory(STREAMER, KEY, before)["changes"][-1]["id"]
    # 대소문자만 고쳐도 문서가 사라지지 않는다(같은 파일로 보는 디스크가 있다)
    rt.write_memory(sid, STREAMER, term("gg"))
    edit(rt, TERM_BODY, "gg", to="GG")
    assert "GG" in [e.name for e in rt.read_memory_index(sid)]


def test_about_is_guarded_by_paragraph(rt: Runtime, sid: str, tmp_path: Path) -> None:
    first = "두부는 노래를 한다.\n\n## 노래만 하던 2년\n매일 불렀다.\n\n## 요즘\n게임도 한다.\n"
    assert rt.see_about(KEY) is None and rt.about_changes(KEY) == []
    rt.write_about(KEY, first, None, by="agent")
    seen = rt.see_about(KEY)
    assert seen and seen["text"] == first and seen["mine"] == {}
    mine = first.replace("매일 불렀다.", "주말에만 불렀다.")
    rt.write_about(KEY, mine, seen["version"])
    seen = rt.see_about(KEY)
    assert seen and seen["mine"] == {"## 노래만 하던 2년": "주말에만 불렀다."}
    with pytest.raises(MemoryChanged):
        rt.write_about(KEY, "늦은 글", None)
    for text in (first, mine.replace("## 노래만 하던 2년", "## 옛날"), "다 새로 쓴 글"):
        with pytest.raises(ValueError, match=BLOCKED):
            rt.write_about(KEY, text, seen["version"], by="agent")
    more = mine.replace("주말에만 불렀다.", "주말에만 불렀다.\n그만둔 적도 있다.").replace(
        "게임도 한다.", "요리도 한다."
    )
    rt.write_about(KEY, more, seen["version"], by="agent")
    rt.undo_about(KEY, rt.about_changes(KEY)[-1]["id"])
    seen = rt.see_about(KEY)
    assert seen and seen["text"] == mine
    # 찾는 agent에게도 raw에도 보이지 않는다
    assert rt.read_memory_index(sid) == []
    assert "주말에만" not in rt.write_raw(sid).path.read_text(encoding="utf-8")
    for name in ("about", "../about"):
        with pytest.raises(ValueError, match="없는 문서"):
            rt.read_memory(sid, STREAMER, name)
    # 파일을 직접 고친 것도 지킨다
    path = tmp_path / "ws" / "streamers" / KEY / "about.md"
    path.write_text(mine.replace("게임도 한다.", "낚시도 한다."), encoding="utf-8")
    seen = rt.see_about(KEY)
    assert seen and seen["mine"]["## 요즘"] == "낚시도 한다."
    rt.remove_about(KEY, seen["version"])
    with pytest.raises(ValueError, match="지웠어요"):
        rt.write_about(KEY, first, None, by="agent")
    rt.undo_about(KEY, rt.about_changes(KEY)[-1]["id"])
    assert rt.see_about(KEY)
    # memory 문서의 이름이 about이어도 서로 다른 것이다
    rt.write_memory(sid, STREAMER, term("about"))
    assert text_of(rt, "about") == TERM_BODY


def test_keys_stay_inside_the_workspace(rt: Runtime) -> None:
    for key in ("..", "../..", "a/b", "", "a\\b"):
        with pytest.raises(ValueError):
            rt.edit_memory(STREAMER, key, None, term(), None)
        with pytest.raises(ValueError):
            rt.write_about(key, "글", None)
    with pytest.raises(ValueError, match="없는 원고"):
        rt.edit_memory(SOURCE, "없음", None, term(), None)


def test_line_endings_are_not_taken_for_an_edit(rt: Runtime, sid: str) -> None:
    rt.write_memory(sid, STREAMER, term(body=TERM_BODY.replace("\n", "\r\n")))
    rt.write_memory(sid, STREAMER, term(body=fixed()))
    assert [c["by"] for c in rt.memory_changes(STREAMER, KEY)] == ["agent", "agent"]


def test_many_writers_lose_nothing(tmp_path: Path, rt: Runtime, sid: str) -> None:
    """agent 다섯이 덧붙이는 동안 editor가 고친다. 어느 쪽의 글도 사라지지 않고 기록도 다 남는다."""
    rt.add_memory(sid, person("콩"))
    rts = [runtime(tmp_path, FakeEngine()) for _ in range(6)]

    def agent(n: int) -> None:
        rts[n % 5].add_memory(sid, person("콩", f"## 누구인가\n덧붙인 줄 {n:02}"))

    def editor(n: int) -> None:
        while True:
            seen = rts[5].see_memory(SOURCE, sid, "콩")
            body = seen["body"].replace("## 누구인가\n", f"## 누구인가\n내가 쓴 줄 {n:02}\n")
            doc = MemoryDoc("콩", seen["kind"], seen["description"], body)
            try:
                rts[5].edit_memory(SOURCE, sid, "콩", doc, seen["version"])
                return
            except MemoryChanged:
                continue

    with ThreadPoolExecutor(6) as pool:
        jobs = [pool.submit(agent, n) for n in range(30)]
        for n in range(5):
            editor(n)
        for j in jobs:
            j.result()
    seen = rt.see_memory(SOURCE, sid, "콩")
    lines = seen["body"].split("\n")
    assert all(f"덧붙인 줄 {n:02}" in lines for n in range(30))
    assert all(f"내가 쓴 줄 {n:02}" in lines for n in range(5))
    assert all(f"내가 쓴 줄 {n:02}" in seen["mine"]["## 누구인가"] for n in range(5))
    changes = seen["changes"]
    assert [c["by"] for c in changes].count("editor") == 5 and len(changes) == 36
    assert all(a["after"] == b["before"] for a, b in zip(changes, changes[1:]))


# 쓰다 꺼진 경우: 어느 파일 쓰기에서 끊겨도, 다시 부르면 끝나고 editor의 글과 표시가 남는다
def _version(rt: Runtime, name: str = "밥 하") -> str:
    return rt.see_memory(STREAMER, KEY, name)["version"]


Act = Callable[[Runtime, str], object]


def _again(act: Act) -> Act:
    """다시 부른다. 꺼지기 전에 이미 끝난 것이면 그렇다고 알리는 것도 괜찮다."""

    def run(rt: Runtime, sid: str) -> None:
        try:
            act(rt, sid)
        except ValueError as e:
            assert "없는 문서" in str(e) or isinstance(e, MemoryChanged)

    return run


def _undo_last(rt: Runtime, _sid: str) -> None:
    rt.undo_memory(STREAMER, KEY, "밥 하", _ids[str(rt.workspace.root)])


_ids: dict[str, str] = {}
_seen: dict[str, str] = {}


def _editing(body: str, to: str = "밥 하") -> Act:
    return lambda rt, _: rt.edit_memory(
        STREAMER, KEY, "밥 하", term(to, body), _seen[str(rt.workspace.root)]
    )


KILLED: dict[str, tuple[Act, str, str | None]] = {
    # 이름: (하는 것, 남아야 할 문서, 거기 있어야 할 글)
    "고치기": (_editing(fixed() + "\n더 쓴 줄"), "밥 하", "더 쓴 줄"),
    "이름 고치기": (_editing(fixed(), "집 가"), "집 가", MINE),
    "지우기": (
        lambda rt, _: rt.remove_memory(STREAMER, KEY, "밥 하", _seen[str(rt.workspace.root)]),
        "밥 하",
        None,
    ),
    "되돌리기": (_undo_last, "밥 하", MEANING),
    "덧붙이기": (
        lambda rt, sid: rt.write_memory(
            sid, STREAMER, term(body=fixed().replace(MINE, f"{MINE}\n덧붙임"))
        ),
        "밥 하",
        f"{MINE}\n덧붙임",
    ),
}


@pytest.mark.parametrize("name", KILLED)
def test_nothing_is_lost_when_killed(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    act, left, want = KILLED[name]
    nth = 0
    for nth in range(1, 30):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        rt.write_memory(sid, STREAMER, term())
        _ids[str(ws / "ws")] = edit(rt, fixed())
        _seen[str(ws / "ws")] = _version(rt)
        rt.read_memory(sid, STREAMER, "밥 하")
        if not killed_at(monkeypatch, nth, lambda: act(rt, sid)):
            break
        again = runtime(ws, FakeEngine())
        texts = [c["after"] or "" for c in again.memory_changes(STREAMER, KEY)]
        assert any(MINE in t for t in texts), f"{nth}번째에서 끊음"
        assert [c["by"] for c in again.memory_changes(STREAMER, KEY)][:2] == ["agent", "editor"]
        _again(act)(again, sid)
        names = [e.name for e in again.read_memory_index(sid, STREAMER)]
        assert names == ([left] if want else []), f"{nth}번째에서 끊음"
        if want:
            assert want in text_of(again, left), f"{nth}번째에서 끊음"
        changes = again.memory_changes(STREAMER, KEY)
        extra = 2 if name == "이름 고치기" else 1  # 다시 불러도 두 번 적히지 않는다
        assert len(changes) == 2 + extra, f"{nth}번째에서 끊음"
        with pytest.raises(ValueError):  # 꺼졌다 와도 editor의 글은 지켜진다
            again.write_memory(sid, STREAMER, term(left, "## 뜻\n딴말"))
    assert 3 < nth < 29, "끊어 본 자리가 없다"


@pytest.mark.parametrize("how", ["합치기", "올리기", "지우기"])
def test_moving_agent_docs_keeps_marks_when_killed(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    acts: dict[str, Act] = {
        "합치기": lambda rt, sid: rt.merge_memory(sid, "콩", ["콩콩", "콩님"]),
        "올리기": lambda rt, sid: rt.promote_memory(sid, "콩콩"),
        "지우기": lambda rt, sid: rt.delete_memory(sid, SOURCE, "콩"),
    }
    nth = 0
    for nth in range(1, 80):
        ws = tmp_path / str(nth)
        rt = runtime(ws, FakeEngine())
        sid = source(rt, sample)
        for name in ("콩", "콩콩", "콩님"):
            rt.write_memory(sid, SOURCE, person(name))
        own(rt, sid, "콩콩", "하루의 친구 [[콩님]]")
        if not killed_at(monkeypatch, nth, lambda: acts[how](rt, sid)):
            break
        again = runtime(ws, FakeEngine())
        _again(acts[how])(again, sid)
        if how == "지우기":  # agent가 지우다 꺼진 이름은 다시 쓸 수 있다
            again.write_memory(sid, SOURCE, person("콩"))
            continue
        place, key, name = (SOURCE, sid, "콩") if how == "합치기" else (STREAMER, KEY, "콩콩")
        line = "하루의 친구 [[콩]]" if how == "합치기" else "하루의 친구 [[콩님]]"
        assert again.see_memory(place, key, name)["mine"] == {"## 누구인가": line}, nth
    assert 3 < nth < 79, "끊어 본 자리가 없다"


def test_history_is_not_a_document(rt: Runtime, sid: str) -> None:
    rt.edit_memory(EDITOR, "", None, term(), None)
    assert [e.name for e in rt.read_memory_index(sid)] == ["밥 하"]
    raw = json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))
    assert [d["name"] for d in raw["memory"]] == ["밥 하"]
    assert not {"mine", "version", "history"} & set(raw["memory"][0])
