"""채팅의 agent가 바꾼 것을 대화마다 적어 두고 되돌린다(ADR-0026). 파일은 docs/workspace.md의 chats/에 있다.

바꾸기 전에 먼저 적는다. 바꾸는 도중에 멈추기를 눌러도(MCP 서버째 죽는다) 되돌릴 것이 남는다. 되돌리기는 바꾼 칸이
바꾼 그대로일 때만 하고, 이미 전의 것이면 그대로 둬서 여러 번 불러도 같다.
"""

import json
import uuid
from collections.abc import Callable
from typing import Any

from konuri.runtime import (
    CandidateChanged,
    PageChanged,
    Runtime,
    _page_mark,  # pyright: ignore[reportPrivateUsage]
    _write_text,  # pyright: ignore[reportPrivateUsage]
    candidate_field,
)

Fields = dict[str, dict[str, Any]]
"""{후보 이름: {칸: 값}}. 칸은 Runtime.swap_candidates의 것이다."""


class Changes:
    """대화 하나에서 바꾼 것. turn은 지금 나오는 답이 대화의 몇 번째 말인지다.

    잠그지 않는다. 쓰는 것은 답이 나오는 동안에는 그 답의 MCP 서버뿐이고, 되돌리기는 답이 나오지 않을 때만 부른다
    (부르는 쪽이 대화의 잠금을 쥔다).
    """

    def __init__(self, runtime: Runtime, chat_id: str, turn: int = 0) -> None:
        self._rt = runtime
        self._path = runtime.workspace.changes_path(chat_id)
        self._turn = turn

    def listing(self) -> list[dict[str, Any]]:
        """바꾼 것을 차례대로: id, turn, text(무엇을 바꿨는지 한 줄), page(page를 바꿨으면), undone, kept."""
        keys = ("id", "turn", "text", "page", "undone", "kept")
        return [{k: c[k] for k in keys if k in c} for c in self._read()]

    def candidates(self, source_id: str, to: Fields, said: dict[str, str], text: str) -> None:
        """후보들의 칸을 바꾸고, said({후보 이름: 글})를 comment로 남기고, raw를 맞춘다."""
        found = {c.name: c for c in self._rt.list_candidates(source_id)}
        was = {n: {k: candidate_field(found[n], k) for k in fields} for n, fields in to.items()}
        change = self._new(text, source=source_id, was=was, to=to, comments=[])
        self._do(change, lambda: self._rt.swap_candidates(source_id, was, to))
        for name, md in said.items():
            self._say(change, name, md)
        self._rt.write_raw(source_id)

    def comment(self, source_id: str, name: str | None, md: str, text: str) -> None:
        self._say(self._new(text, source=source_id, was={}, to={}, comments=[]), name, md)

    def write_page(self, page: str, was: str, seen: str, md: str, text: str) -> None:
        """page의 글을 바꾼다. was와 seen은 read_page가 준 것이다."""
        change = self._new(text, page=page, was=was, to=md)
        self._do(change, lambda: self._rt.write_page(page, md, seen))

    def add_page(self, under: str | None, name: str, md: str) -> str:
        # ponytail: 이름은 만들어야 정해져서 만든 뒤에 적는다. 그 사이에 죽으면 되돌리기 없이 새 page만 남는다
        page = self._rt.add_page(under, name, md)
        self._save(self._new(f"'{page}' page를 만들었어요", page=page, to=md))
        return page

    def undo(self, change_id: str) -> None:
        """되돌린다. 그 뒤에 또 바뀌었으면 아무것도 바꾸지 않고 ValueError로 까닭을 알린다."""
        change = next((c for c in self._read() if c["id"] == change_id), None)
        if change is None:
            raise ValueError("되돌릴 것이 없어요")
        if change.get("undone"):
            return
        if "page" in change:
            self._undo_page(change)
        else:
            self._undo_candidates(change)
        self._save({**change, "undone": True})

    def _undo_candidates(self, change: dict[str, Any]) -> None:
        source = change["source"]
        log = {e["id"]: e for e in self._rt.read_comments(source)}
        # editor가 지운 comment는 이미 없고, 고친 것은 editor의 글이라 지우지 않는다
        mine = [c for c in change["comments"] if c in log]
        edited = [i for i in mine if "edited" in log[i]]
        if edited and not change["to"]:
            raise CandidateChanged("그 뒤에 comment를 고쳐서 되돌리지 않았어요")
        try:
            self._rt.swap_candidates(source, change["to"], change["was"], by="editor")
        except CandidateChanged as e:
            raise CandidateChanged("그 뒤에 또 바뀌어서 되돌리지 않았어요") from e
        for comment in mine:
            if comment not in edited:
                self._rt.delete_comment(source, comment)
        if edited:
            change["kept"] = True
        if change["to"]:
            self._rt.write_raw(source)

    def _undo_page(self, change: dict[str, Any]) -> None:
        was, to = change.get("was"), change["to"]
        page = self._where(change["page"], to)
        try:
            if was is None:
                self._rt.delete_page(page, _page_mark(to.encode()))
            else:
                self._rt.write_page(page, was, _page_mark(to.encode()))
        except PageChanged as e:
            if was is None or e.md != was:
                raise CandidateChanged("그 뒤에 page가 또 바뀌어서 되돌리지 않았어요") from e

    def _where(self, page: str, text: str) -> str:
        """바꾼 page의 지금 자리. 이름이 바뀌었으면 글이 바꾼 그대로인 하나뿐인 page를 찾는다."""
        pages = self._rt.list_pages()
        if page in pages:
            return page
        same = [p for p in pages if self._rt.read_page(p)[0] == text]
        if len(same) != 1:
            raise CandidateChanged("page를 찾을 수 없어요. 그 뒤에 이름이 바뀌었거나 지워졌어요")
        return same[0]

    def _say(self, change: dict[str, Any], name: str | None, md: str) -> None:
        change["comments"].append(self._rt.add_comment(change["source"], name, md)["id"])
        self._save(change)

    def _new(self, text: str, **more: Any) -> dict[str, Any]:
        return {"id": uuid.uuid4().hex[:12], "turn": self._turn, "text": text, **more}

    def _do(self, change: dict[str, Any], work: Callable[[], object]) -> None:
        """먼저 적고 바꾼다. 거절되면(ValueError) 아무것도 안 바뀐 것이라 적은 것을 지운다."""
        before = self._read()
        self._save(change)
        try:
            work()
        except ValueError:
            self._write(before)
            raise

    def _save(self, change: dict[str, Any]) -> None:
        every = {c["id"]: c for c in self._read()}
        self._write([*({**every, change["id"]: change}).values()])

    def _read(self) -> list[dict[str, Any]]:
        if not self._path.exists():
            return []
        return [json.loads(x) for x in self._path.read_text("utf-8").split("\n") if x]

    def _write(self, changes: list[dict[str, Any]]) -> None:
        # ponytail: 바꿀 때마다 통째로 다시 쓴다. page의 글이 앞뒤로 들어 있어, 한 대화에서 수천 번 바꾸면 느려진다
        self._path.parent.mkdir(parents=True, exist_ok=True)
        _write_text(self._path, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in changes))
