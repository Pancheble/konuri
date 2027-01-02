"""웹의 채팅: editor의 말 한마디마다 깔린 Claude Code를 화면 없이 띄워 묻고 거르고 고치게 한다(ADR-0023, ADR-0026).

editor가 말을 보냈을 때만 띄운다. 방송의 글이 작업 폴더 밖에 남지 않게 Claude Code의 대화 저장을 끄고, 이어지는 말은
작업 폴더에 둔 지난 대화를 표준 입력으로 다시 넘겨 잇는다(그래서 konuri web을 껐다 켜도 이어진다). 화면에서 온 값은
명령 인자에 넣지 않는다. 주소와 값은 docs/web-chat.md에 있다.
"""

import contextlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any, cast

from konuri.contract.workspace import CHATS_DIR, TRASH_DIR
from konuri.mcp.chat import GUIDE
from konuri.runtime import CandidateChanged, Runtime
from konuri.runtime.changes import Changes
from konuri.web.claude import (
    Launched,
    Refused,
    hold,
    konuri_only,
    kill_group,
    launch,
    out_of_limit,
    program,
    write_json,
)

# 별명(opus, sonnet)은 깔린 Claude Code의 판마다 다른 모델이 된다. 화면에 적은 이름과 어긋나지 않게 id로 적는다.
MODELS = [
    {"id": "claude-fable-5-2", "name": "Fable 5.2", "about": "가장 어려운 일에"},
    {"id": "claude-opus-5-6", "name": "Opus 5.6", "about": "복잡한 일에"},
    {"id": "claude-sonnet-5-6", "name": "Sonnet 5.6", "about": "평소에 쓰기 좋아요"},
    {"id": "claude-haiku-5-5", "name": "Haiku 5.5", "about": "가장 빨라요"},
]
EFFORTS = [
    {"id": "low", "name": "낮음"},
    {"id": "medium", "name": "중간"},
    {"id": "high", "name": "높음"},
    {"id": "xhigh", "name": "엑스트라"},
    {"id": "max", "name": "최대"},
]
FIRST = {"model": "claude-sonnet-5-6", "effort": "medium"}

LONGEST = 20_000
"""말 한마디의 글자 수."""
PAST = 40_000
"""다시 넘기는 지난 대화의 글자 수. 넘으면 앞의 것부터 뺀다."""
FENCE = re.compile(r"<(?=\s*/?\s*(지난 대화|지금 보는 곳|editor의 말)\s*>)")
"""넘기는 글의 칸을 가르는 표시."""
WAIT = 20.0
"""화면이 물어 둔 채 새 글을 기다리는 시간(초)."""


@dataclass(kw_only=True)
class _Run(Launched):
    chat: dict[str, Any]
    err: IO[bytes]
    solid: str = ""
    """다 나온 글. 뒤에 흘러나오는 중인 글(live)이 붙는다."""
    live: str = ""
    asked: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    """부른 show_filter 가운데 아직 답이 안 온 것."""
    result: dict[str, Any] = field(default_factory=dict[str, Any])
    limit: dict[str, Any] = field(default_factory=dict[str, Any])

    @property
    def answer(self) -> dict[str, Any]:
        return self.chat["messages"][-1]


class Chats:
    def __init__(self, runtime: Runtime) -> None:
        self._runtime = Runtime(runtime.workspace.root.resolve())
        self.folder = self._runtime.workspace.root / CHATS_DIR
        self._changed = threading.Condition(threading.RLock())
        self._runs: dict[str, _Run] = {}
        self._closed = False
        # 달라질 때마다 하나씩 는다. 껐다 켠 뒤에 화면이 쥐고 있던 값과 겹치지 않게 시각에서 시작한다.
        self._version = self._start = time.time_ns() // 1_000_000
        self._versions: dict[str, int] = {}

    def listing(self) -> dict[str, Any]:
        """모든 대화(최근 것부터)와 폴더, 고를 수 있는 model, effort. 어디서 한 것인지 가르고 찾는 것은 화면이 한다."""
        # ponytail: 부를 때마다 다 읽는다. 대화가 수천 개가 되면 목록을 따로 둔다.
        found: list[dict[str, Any]] = []
        for path in self.folder.glob("*.json"):
            with contextlib.suppress(ValueError, KeyError, OSError):  # 깨진 파일 하나가 막지 않게
                chat = self._load(path.stem)
                last = chat["messages"][-1]
                found.append(
                    {
                        **{k: chat[k] for k in ("id", "name", "source", "page") if k in chat},
                        "at": last["at"],
                        "running": last.get("state") == "running",
                        "pinned": chat.get("pinned", False),
                        "folder": chat.get("folder"),
                    }
                )
        found.sort(key=lambda c: c["at"], reverse=True)
        return {
            "chats": found,
            "folders": self._folders(),
            "models": MODELS,
            "efforts": EFFORTS,
            "first": FIRST,
        }

    # 정리

    def edit(self, q: dict[str, Any]) -> dict[str, Any]:
        """대화 하나의 name, pinned, folder를 바꾼다. 보낸 것만 바뀐다."""
        with self._changed:
            chat = self._load(q["id"])  # 답이 나오는 중이면 그 답이 쥔 것이라 같이 저장된다
            new: dict[str, Any] = {}
            if "name" in q:
                new["name"] = " ".join(_text(q["name"], "이름").split())[:40]
            if "pinned" in q:
                if not isinstance(q["pinned"], bool):
                    raise ValueError("pinned는 참이나 거짓이에요")
                new["pinned"] = q["pinned"]
            if "folder" in q:
                if q["folder"] is not None and q["folder"] not in [
                    f["id"] for f in self._folders()
                ]:
                    raise ValueError("없는 폴더예요")
                new["folder"] = q["folder"]
            chat.update(new)
            write_json(self._runtime.workspace.chat_path(chat["id"]), chat)
            self._touch(chat["id"])
            return {"id": chat["id"]}

    def delete(self, chat_id: str) -> dict[str, Any]:
        """대화와 바꾼 기록을 chats/.trash/로 옮긴다. restore로 되돌린다."""
        with self._changed:
            path = self._runtime.workspace.chat_path(chat_id)
            self._load(chat_id)
            lock = None if chat_id in self._runs else hold(path.with_suffix(".lock"))
            if lock is None:
                raise Refused("busy", "답이 다 나온 뒤에 지울 수 있어요")
            with lock:
                self._move(chat_id, self.folder, self.folder / TRASH_DIR)
        return {"id": chat_id}

    def restore(self, chat_id: str) -> dict[str, Any]:
        with self._changed:
            path = self._runtime.workspace.chat_path(chat_id)
            if not (self.folder / TRASH_DIR / path.name).exists():
                raise ValueError("되돌릴 대화가 없어요")
            self._move(chat_id, self.folder / TRASH_DIR, self.folder)
        return {"id": chat_id}

    def _move(self, chat_id: str, was: Path, to: Path) -> None:
        to.mkdir(parents=True, exist_ok=True)
        workspace = self._runtime.workspace
        # 대화 파일을 마지막에 옮긴다. 도중에 멈춰도 목록에 있는 대화의 바꾼 기록이 없어지지 않는다
        for path in (workspace.changes_path(chat_id), workspace.chat_path(chat_id)):
            if (was / path.name).exists():
                os.replace(was / path.name, to / path.name)

    def save_folders(self, q: dict[str, Any]) -> dict[str, Any]:
        """폴더의 목록을 통째로 바꾼다(만들기, 이름, 차례, 지우기). id가 없는 것은 새 폴더다.

        지운 폴더의 대화는 폴더 밖의 것으로 보인다.
        """
        # ponytail: 통째로 덮는다. 두 창에서 같이 고치면 나중 것이 남는다
        given = cast(list[dict[str, Any]], q["folders"])
        if type(given) is not list or len(given) > 100:
            raise ValueError("폴더를 읽을 수 없어요")
        with self._changed:
            known = {f["id"] for f in self._folders()}
            folders = [
                {
                    "id": f["id"] if f.get("id") in known else uuid.uuid4().hex,
                    "name": " ".join(_text(f.get("name"), "폴더 이름").split())[:40],
                }
                for f in given
            ]
            write_json(self._runtime.workspace.chat_folders_path(), {"folders": folders})
        return {"folders": folders}

    def _folders(self) -> list[dict[str, str]]:
        try:
            text = self._runtime.workspace.chat_folders_path().read_text(encoding="utf-8")
            return [{"id": f["id"], "name": f["name"]} for f in json.loads(text)["folders"]]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def read(self, chat_id: str, seen: str = "") -> dict[str, Any]:
        """대화 하나. 답이 나오는 중이고 seen이 지금 판이면 달라질 때까지(길어도 WAIT) 기다린다."""
        with self._changed:
            chat = self._load(chat_id)

            def fresh() -> bool:
                return (
                    self._closed or chat_id not in self._runs or str(self._now_at(chat_id)) != seen
                )

            if not fresh():
                self._changed.wait_for(fresh, WAIT)
                chat = self._load(chat_id)
            # 잠금을 쥔 동안 글로 굳혀 보낸다. 밖에서 굳히면 그 사이에 답이 자란다.
            got = json.loads(json.dumps({**chat, "v": str(self._now_at(chat_id))}))
            for m in got["messages"]:
                if m["by"] == "agent":
                    m["changes"] = []
            for change in Changes(self._runtime, chat_id).listing():
                got["messages"][change.pop("turn")]["changes"].append(change)
            return got

    def send(self, q: dict[str, Any]) -> dict[str, Any]:
        """말 보내기. 띄우고 바로 돌아온다. id가 없으면 새 대화다."""
        text = _text(q.get("text"), "말")
        model, effort = q.get("model"), q.get("effort")
        if model not in [m["id"] for m in MODELS] or effort not in [e["id"] for e in EFFORTS]:
            raise ValueError("고를 수 없는 model이나 effort예요")
        claude = program()
        with self._changed:
            if self._closed:
                raise Refused("closed", "konuri web이 꺼지는 중이에요")
            chat: dict[str, Any]
            if q.get("id"):
                chat = self._load(q["id"])
            else:
                kind, here = _place(q)
                # 없는 곳이면 여기서 알린다
                (self._runtime.read_source if kind == "source" else self._runtime.read_page)(here)
                name = " ".join(text.split())[:40]
                chat = {"id": uuid.uuid4().hex, kind: here, "name": name, "messages": []}
            chat_id: str = chat["id"]
            path = self._runtime.workspace.chat_path(chat_id)
            lock = None if chat_id in self._runs else hold(path.with_suffix(".lock"))
            if lock is None:
                raise Refused("busy", "앞의 답이 아직 나오는 중이에요")
            err = tempfile.TemporaryFile()
            try:
                prompt = self._prompt(chat, text, q)
                proc, lifeline = launch(
                    self._command(claude, model, effort, chat_id, len(chat["messages"]) + 1),
                    prompt,
                    lock,
                    self.folder,
                    subprocess.PIPE,
                    err,
                    CLAUDE_CODE_SKIP_PROMPT_HISTORY="1",
                    CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
                    ENABLE_TOOL_SEARCH="false",  # 도구가 몇 개뿐이라 처음부터 다 준다
                )
            except BaseException:
                lock.close()
                err.close()
                raise
            chat.update(model=model, effort=effort)
            chat["messages"] += [
                {"by": "editor", "text": text, "at": _now()},
                {"by": "agent", "text": "", "at": _now(), "state": "running", "filters": []},
            ]
            run = _Run(proc=proc, lifeline=lifeline, lock=lock, chat=chat, err=err)
            self._runs[chat_id] = run
            run.thread = threading.Thread(target=self._watch, args=(run,), daemon=True)
            run.thread.start()
            self._save(run)
            return self.read(chat_id)

    def stop(self, chat_id: str) -> dict[str, Any]:
        """멈추기. 띄운 것이 자식까지 다 꺼진 뒤에 돌아온다. 그때까지 나온 글은 남는다."""
        run = self._runs.get(chat_id)
        if run is None or run.thread is None:
            raise Refused("not_running", "여기서 나오고 있는 답이 아니에요")
        run.end("user")
        run.thread.join()
        return self.read(chat_id)

    def undo(self, chat_id: str, change: str) -> dict[str, Any]:
        """agent가 바꾼 것 하나를 되돌린다. 그 뒤에 또 바뀌었으면 덮어쓰지 않고 알린다."""
        with self._changed:
            self._load(chat_id)
            path = self._runtime.workspace.chat_path(chat_id)
            # 답이 나오는 동안에는 그 답도 바꾼 것을 적고 있다
            lock = None if chat_id in self._runs else hold(path.with_suffix(".lock"))
            if lock is None:
                raise Refused("busy", "답이 다 나온 뒤에 되돌릴 수 있어요")
            with lock:
                try:
                    Changes(self._runtime, chat_id).undo(change)
                except CandidateChanged as e:
                    raise Refused("changed", str(e)) from e
            self._touch(chat_id)
            return self.read(chat_id)

    def moved(self, page: str, to: str) -> None:
        """page의 이름이 바뀌었다. 그 page와 아래 page에서 한 대화가 따라간다."""
        with self._changed:
            for path in self.folder.glob("*.json"):
                with contextlib.suppress(ValueError, KeyError, OSError):
                    chat = self._load(path.stem)
                    was = chat.get("page") or ""
                    if was == page or was.startswith(f"{page}/"):
                        chat["page"] = to + was[len(page) :]
                        write_json(path, chat)

    def close(self) -> None:
        """konuri web이 꺼질 때 부른다."""
        with self._changed:
            self._closed = True
            self._changed.notify_all()
            runs = list(self._runs.values())
        for run in runs:
            run.end("closed")
        for run in runs:
            if run.thread:
                run.thread.join()

    # 띄우기

    def _command(self, claude: str, model: str, effort: str, chat_id: str, turn: int) -> list[str]:
        """띄우는 명령. model과 effort는 위의 목록에 있는 것뿐이고, 화면이 보낸 글은 들어가지 않는다."""
        return [
            *(claude, "-p", "--model", model, "--effort", effort),
            *("--output-format", "stream-json", "--verbose", "--include-partial-messages"),
            *("--setting-sources", "", "--tools", "", "--permission-mode", "dontAsk"),
            *konuri_only(
                "from konuri.mcp.chat import main; main()",
                *("--workspace", str(self._runtime.workspace.root)),
                *("--chat", chat_id, "--turn", str(turn)),
            ),
            *("--allowedTools", "mcp__konuri", "--disable-slash-commands"),
            *("--system-prompt", GUIDE),
            "--no-session-persistence",  # 방송의 글이 든 대화를 작업 폴더 밖(~/.claude)에 남기지 않는다
        ]

    def _prompt(self, chat: dict[str, Any], text: str, q: dict[str, Any]) -> str:
        """지난 대화, 지금 보는 곳, editor의 말."""
        if "page" in chat:
            here = [f"page {chat['page']}"]
        else:
            number, title = self._runtime.label_source(chat["source"])
            here = [f"source #{number}" + (f" ({title})" if title else "")]
        if (candidate := q.get("candidate")) is not None:
            if type(candidate) is not int or "page" in chat:
                raise ValueError("candidate는 number예요")
            here.append(f"candidate #{self._runtime.label_source(chat['source'])[0]}.{candidate}")
        if q.get("filter") is not None:
            here.append(f"열려 있는 filter: {_text(q['filter'], 'filter')}")
        parts = [("지금 보는 곳", "\n".join(here)), ("editor의 말", text)]
        if past := _past(chat["messages"], Changes(self._runtime, chat["id"]).listing()):
            parts.insert(0, ("지난 대화", past))
        # 방송 제목이나 지난 답에 든 방송의 글이 editor의 말인 척하지 못하게, 글 속의 같은 표시를 바꾼다.
        parts = [(k, FENCE.sub("＜", v)) for k, v in parts]
        # Claude Code는 글 속의 @경로를 파일로 읽어 붙인다. 방송의 글이나 붙여 넣은 글이 파일을 끌어오지 못하게 바꾼다.
        return "\n\n".join(f"<{k}>\n{v}\n</{k}>" for k, v in parts).replace("@", "＠")

    # 읽기

    def _watch(self, run: _Run) -> None:
        reader = threading.Thread(target=self._listen, args=(run,), daemon=True)
        reader.start()
        code = run.proc.wait()
        kill_group(run.proc.pid)  # 남은 자식이 파이프를 쥐고 있으면 읽기가 끝나지 않는다
        reader.join()
        with self._changed:
            run.end("")  # 스스로 끝났으면 파이프를 여기서 닫는다
            self._solidify(run, run.live)
            run.answer.update(self._ended(run, code), at=_now())
            try:
                self._save(run)
            finally:
                del self._runs[run.chat["id"]]
                run.lock.close()
                run.err.close()

    def _listen(self, run: _Run) -> None:
        assert run.proc.stdout
        with run.proc.stdout as lines:
            for line in lines:
                # 모르는 줄이나 반쯤 쓰다 꺼진 줄은 건너뛴다
                with contextlib.suppress(ValueError, KeyError, TypeError, AttributeError):
                    row = json.loads(line)
                    with self._changed:
                        self._take(run, row)

    def _take(self, run: _Run, row: dict[str, Any]) -> None:
        kind = row.get("type")
        if kind == "stream_event":
            delta: dict[str, Any] = row["event"].get("delta") or {}
            if delta.get("type") == "text_delta":
                run.live += delta["text"]
                run.answer["text"] = _joined(run.solid, run.live)
                self._touch(run.chat["id"])
        elif kind == "assistant":
            # 한도나 오류의 글도 답처럼 온다. 답으로 보여 주지 않고 끝난 까닭으로만 쓴다.
            if row.get("error") or row["message"].get("model") == "<synthetic>":
                run.live = ""
                return
            for block in row["message"]["content"]:
                if block["type"] == "text":
                    self._solidify(run, block["text"])
                    self._save(run)
                elif block["type"] == "tool_use" and block["name"] == "mcp__konuri__show_filter":
                    run.asked[block["id"]] = block["input"]
        elif kind == "user":
            for block in row["message"]["content"]:
                asked = run.asked.pop(block.get("tool_use_id"), None)
                if asked and not block.get("is_error"):
                    shown = {"source": int(asked["source"]), "sql": str(asked["sql"])}
                    run.answer["filters"].append(shown)
                    self._save(run)
            self._touch(run.chat["id"])  # 고치는 도구가 바꾼 것이 늘었을 수 있다
        elif kind == "result":
            run.result = row
        elif kind == "rate_limit_event":
            run.limit = row["rate_limit_info"]

    def _solidify(self, run: _Run, text: str) -> None:
        run.solid, run.live = _joined(run.solid, text), ""
        run.answer["text"] = run.solid

    def _ended(self, run: _Run, code: int) -> dict[str, Any]:
        """끝난 까닭. 값은 찾기의 상태와 같은 말을 쓴다(docs/web-find.md)."""
        failed = run.result.get("is_error")
        if code == 0 and run.result and not failed:
            return {"state": "done"}
        if run.why:
            return {"state": "stopped", "reason": run.why}
        if full := out_of_limit(run.result, run.limit):
            return full
        run.err.seek(0)
        said = run.result.get("result") if failed else None
        why = said or run.err.read().decode(errors="replace").strip()[-300:]
        why = why or f"Claude Code가 도중에 꺼졌어요(끝값 {code})."
        return {"state": "stopped", "reason": "failed", "error": str(why)[:300]}

    # 파일

    def _load(self, chat_id: Any) -> dict[str, Any]:
        path = self._runtime.workspace.chat_path(str(chat_id))
        with self._changed:
            if run := self._runs.get(path.stem):
                return run.chat
            if not path.exists():
                raise ValueError("없는 대화예요")
            chat = json.loads(path.read_text(encoding="utf-8"))
            last = chat["messages"][-1]
            # 나오는 중이라고 적혀 있는데 아무도 잠금을 쥐고 있지 않으면 konuri web이 죽은 것이다
            if last.get("state") == "running" and (lock := hold(path.with_suffix(".lock"))):
                with lock:
                    last.update(state="stopped", reason="closed")
                    write_json(path, chat)
            return chat

    def _save(self, run: _Run) -> None:
        write_json(self._runtime.workspace.chat_path(run.chat["id"]), run.chat)
        self._touch(run.chat["id"])

    def _touch(self, chat_id: str) -> None:
        self._version += 1
        self._versions[chat_id] = self._version
        self._changed.notify_all()

    def _now_at(self, chat_id: str) -> int:
        return self._versions.get(chat_id, self._start)


def _now() -> str:
    """찾기의 now()보다 잘게 적는다. 초까지만 적으면 같은 초에 끝난 대화들의 순서가 뒤섞인다."""
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _text(value: Any, what: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{what}이 비어 있어요")
    if len(value) > LONGEST:
        raise ValueError(f"{what}이 너무 길어요({LONGEST:,}자까지)")
    try:
        value.encode()
    except UnicodeEncodeError as e:
        raise ValueError(f"{what}에 읽을 수 없는 글자가 있어요") from e
    return value.strip()


def _place(q: dict[str, Any]) -> tuple[str, str]:
    """대화가 붙는 곳: ("source", id)나 ("page", 자리). 화면은 둘 가운데 하나만 보낸다."""
    kind = "page" if q.get("page") is not None else "source"
    if not isinstance(here := q[kind], str):
        raise ValueError(f"{kind}를 읽을 수 없어요")
    return kind, here


def _past(messages: list[dict[str, Any]], changes: list[dict[str, Any]]) -> str:
    """지난 대화를 글로. 뒤에서부터 PAST까지만 넣는다."""
    out: list[str] = []
    left = PAST
    for i, m in reversed([*enumerate(messages)]):
        text = m["text"]
        for f in cast(list[dict[str, Any]], m.get("filters") or []):
            text += f"\n(연 filter, #{f['source']}: {f['sql']})"
        for c in changes:
            if c["turn"] == i:
                text += (
                    f"\n(바꾼 것: {c['text']}{', editor가 되돌렸다' if c.get('undone') else ''})"
                )
        if m.get("state") == "stopped":
            text += "\n(답이 도중에 끊겼다)"
        said = f"{'editor' if m['by'] == 'editor' else '너'}: {text.strip()}"
        left -= len(said)
        if left < 0:
            out.append("(앞의 대화는 길어서 뺐다)")
            break
        out.append(said)
    return "\n\n".join(reversed(out))


def _joined(solid: str, more: str) -> str:
    return re.sub(r"\s+$", "", solid) + "\n\n" + more if solid.strip() and more else solid or more
