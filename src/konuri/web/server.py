"""konuri web: editor 컴퓨터에서만 뜨는 화면(ADR-0022). runtime의 공개 인터페이스만 부른다.

파이썬에 든 서버와 정적 페이지 하나(index.html)다. 127.0.0.1에만 묶고, 요청의 Host와 Origin이 이 서버가
아니면 거절한다(다른 사이트가 브라우저를 시켜 filter를 저장하거나 찾기를 시키지 못하게). 화면에 주는 주소는
약속이 아니다. Claude Code를 띄우는 찾기는 find.py에, 채팅은 chat.py에 있다(ADR-0023).
"""

import argparse
import json
import re
import threading
import webbrowser
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from konuri.contract import MemoryDoc, MemoryKind, MemoryPlace, Source
from konuri.contract.workspace import (
    ABOUT_FILE,
    CHAT_FILE,
    MEMORY_DIR,
    RAW_FILE,
    TRANSCRIPT_FILE,
    TRANSCRIPT_PARTIAL,
    file_name,
)
from konuri.materials.url import ChzzkFetcher, SoopFetcher
from konuri.runtime import MemoryChanged, PageChanged, Runtime
from konuri.web.chat import Chats
from konuri.web.claude import Refused, ready
from konuri.web.conditions import columns, from_sql, to_sql
from konuri.web.find import Finder
from konuri_platforms.soop import video_no as soop_no

PORT = 8130


class Conflict(ValueError):
    """화면이 마지막으로 본 뒤에 다른 곳(agent, 다른 창)에서 filter가 바뀌었다. 덮어쓰지 않는다."""

    def __init__(self, name: str, sql: str) -> None:
        super().__init__(f"'{name}' filter가 다른 곳에서 바뀌었어요")
        self.sql = sql


class Server(ThreadingHTTPServer):
    finder: Finder | None = None  # 포트를 못 잡으면 없는 채로 닫힌다
    chats: Chats | None = None

    def server_close(self) -> None:
        if self.finder:
            self.finder.close()  # 서버가 꺼지면 찾기도 끈다. 강제로 죽었을 때는 guard.py가 한다.
        if self.chats:
            self.chats.close()
        super().server_close()


def make_server(runtime: Runtime, port: int = PORT) -> Server:
    """127.0.0.1:<port>에 묶은 서버. port가 0이면 빈 자리를 고른다. serve_forever로 돌리고 server_close로 닫는다."""
    finder = Finder(runtime)
    chats = Chats(runtime)
    finds: dict[tuple[str, str], Callable[[dict[str, Any]], Any]] = {
        ("POST", "/api/ready"): lambda _: ready(),  # 프로그램을 띄우니 GET으로 받지 않는다
        ("POST", "/api/look"): lambda q: finder.look(q["location"]),
        ("GET", "/api/finds"): lambda _: finder.finds(),
        ("GET", "/api/notices"): lambda _: _notices(runtime, finder.finds()),
        ("GET", "/api/find"): lambda q: finder.find(q["source"]),
        ("POST", "/api/find/start"): lambda q: finder.start(q["location"]),
        ("POST", "/api/find/resume"): lambda q: finder.resume(q["source"]),
        ("POST", "/api/find/stop"): lambda q: finder.stop(q["source"]),
        ("POST", "/api/number"): lambda q: finder.number(q["source"]),
        ("GET", "/api/chats"): lambda q: chats.listing(),
        ("GET", "/api/chat"): lambda q: chats.read(q["id"], q.get("v", "")),
        ("POST", "/api/chat/send"): lambda q: chats.send(q),
        ("POST", "/api/chat/stop"): lambda q: chats.stop(q["id"]),
        ("POST", "/api/chat/undo"): lambda q: chats.undo(q["id"], q["change"]),
        ("POST", "/api/chat/edit"): lambda q: chats.edit(q),
        ("POST", "/api/chat/delete"): lambda q: chats.delete(q["id"]),
        ("POST", "/api/chat/restore"): lambda q: chats.restore(q["id"]),
        ("POST", "/api/chat/folders"): lambda q: chats.save_folders(q),
    }
    lock = threading.Lock()  # ponytail: 요청 하나씩 runtime을 부른다. 혼자 쓰는 화면이라 충분하다.

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            pass

        def do_GET(self) -> None:
            self._handle("GET")

        def do_POST(self) -> None:
            self._handle("POST")

        def _handle(self, method: str) -> None:
            if not self._local():
                return self._send(403, {"error": "이 컴퓨터의 화면에서 온 요청만 받아요"})
            url = urlsplit(self.path)
            body: Any
            got: Any
            try:
                if method == "GET" and url.path == "/":
                    page = files("konuri.web").joinpath("index.html").read_bytes()
                    return self._send(200, page, "text/html; charset=utf-8")
                route = ROUTES.get((method, url.path))
                find = finds.get((method, url.path))
                if route is None and find is None:
                    return self._send(404, {"error": "없는 주소예요"})
                if method == "POST":
                    if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                        return self._send(415, {"error": "JSON으로 보내 주세요"})
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                else:
                    body = {k: v[0] for k, v in parse_qs(url.query).items()}
                if route is None:
                    assert find
                    got = find(body)  # 스스로 잠근다
                elif route in UNLOCKED:
                    got = route(runtime, body)
                else:
                    with lock:
                        got = route(runtime, body)
                if route is _rename_page:
                    chats.moved(body["page"], got["page"])
                self._send(200, got)
            except Conflict as e:
                self._send(409, {"error": str(e), "sql": e.sql})
            except PageChanged as e:
                self._send(409, {"error": str(e), "md": e.md, "v": e.v})
            except MemoryChanged as e:
                self._send(409, {"error": str(e), "code": "memory_changed"})
            except Refused as e:
                self._send(409, {"error": str(e), "code": e.code})
            except ConnectionError:  # 받던 창이 닫혔다
                self.close_connection = True
            except (ValueError, KeyError, TypeError, OSError) as e:
                self._send(400, {"error": str(e)})

        def _local(self) -> bool:
            here = {f"127.0.0.1:{port_now()}", f"localhost:{port_now()}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in here and (
                origin is None or origin in {f"http://{h}" for h in here}
            )

        def _send(self, status: int, body: Any, kind: str = "application/json") -> None:
            data = (
                body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
            )
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

    server = Server(("127.0.0.1", port), Handler)
    server.finder = finder
    server.chats = chats

    def port_now() -> int:
        return server.server_address[1]

    return server


def _sources(rt: Runtime, _: dict[str, Any]) -> list[dict[str, Any]]:
    """목록에 보일 source. 전에 넣은 영상 파일과 유튜브는 파일을 그대로 두고 여기서만 뺀다(ADR-0027)."""
    out: list[dict[str, Any]] = []
    for s in rt.list_sources():
        if not rt.accepts(s.location):
            continue
        raw_path = rt.workspace.source_dir(s.id) / RAW_FILE
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else None
        number, title = rt.label_source(s.id)
        out.append(
            {
                "id": s.id,
                "number": number,
                "title": title,
                "streamer": s.streamer,
                "location": s.location,
                "raw": raw is not None,
                "duration": raw["source"]["duration"] if raw else None,
                "candidates": raw["counts"]["candidates"] if raw else None,
            }
        )
    return out


def _filters(rt: Runtime, _: dict[str, Any]) -> list[str]:
    return rt.list_filters()


def _read_filter(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"name": q["name"], "sql": rt.read_filter(q["name"])}


def _write_filter(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """filter 저장하고, 이름이 달라졌으면 파일 이름도 바꾼다. 화면이 보지 못한 내용은 덮어쓰지 않는다.

    from은 지금 파일의 이름, base는 화면이 마지막으로 본 그 파일의 SQL이다(새 filter면 둘 다 없다). 파일이 base와
    다르면 Conflict. name이 이미 다른 filter의 이름이면 거절하고, unique면 뒤에 숫자를 붙인다.
    """
    name, sql, old = q["name"], q["sql"], q.get("from")
    here = rt.workspace.filter_path(old) if old else None
    now = rt.read_filter(old) if old and here and here.exists() else None  # 지워졌으면 새로 쓴다
    if now is not None and now.strip() != (q.get("base") or "").strip():
        raise Conflict(q["from"], now)

    def taken(n: str) -> bool:
        path = rt.workspace.filter_path(n)
        return path.exists() and not (now is not None and here and path.samefile(here))

    if taken(name):
        if not q.get("unique"):
            raise ValueError(f"이미 있는 filter 이름이에요: {name}")
        name = next(n for i in range(2, 10_000) if not taken(n := f"{name} {i}"))
    if old and now is not None and name != old:
        rt.rename_filter(old, name)
    if now is None or now.strip() != sql.strip():
        rt.write_filter(name, sql)
    return {"name": name, "sql": rt.read_filter(name)}


def _raw(rt: Runtime, q: dict[str, Any]) -> bytes:
    """raw.json을 글자 그대로. 보기만 하고 다시 만들지 않는다."""
    path = rt.workspace.source_dir(q["source"]) / RAW_FILE
    if not path.exists():
        raise ValueError("이 source는 raw가 아직 없어요")
    return path.read_bytes()


def _lines(rt: Runtime, q: dict[str, Any]) -> bytes:
    """transcript나 chat의 줄을 파일 그대로 목록 하나로. ranges("3-9,12-20")가 없으면 전부.

    그 source의 정해진 두 파일만 읽는다. raw에 적힌 경로를 따라가지 않는다.
    """
    folder = rt.workspace.source_dir(q["source"])
    names = {"transcript": (TRANSCRIPT_FILE, TRANSCRIPT_PARTIAL), "chat": (CHAT_FILE,)}
    path = next((p for n in names[q["file"]] if (p := folder / n).exists()), None)
    rows = path.read_bytes().split(b"\n") if path else []
    if "ranges" in q:
        pairs = [[int(n) for n in r.split("-")] for r in q["ranges"].split(",")]
        rows = [row for first, last in pairs for row in rows[max(first, 1) - 1 : last]]
    return b"[" + b",\n".join(r for r in rows if r.strip()) + b"]"


def _video(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """영상을 트는 법: video(<video>에 넣을 주소), embed(<iframe>, 끝에 초를 붙인다), link(새 탭), none."""
    source = rt.read_source(q["source"])
    if urlsplit(source.location).hostname == "chzzk.naver.com":
        try:
            return {"kind": "video", "url": rt.locate_video(source.id, 0).media}
        except ValueError as e:
            return {"kind": "link", "error": str(e)}
    try:
        base = f"https://vod.sooplive.com/player/{soop_no(source.location)}/embed"
        return {"kind": "embed", "url": f"{base}?change_second="}
    except ValueError:
        return {"kind": "link"}


def _link(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    source = rt.read_source(q["source"])
    return {"url": rt.time_link(source.id, float(q["at"])) or source.location}


def _preview(rt: Runtime, q: dict[str, Any]) -> bytes:
    """결과 파일이 될 글 그대로. 파일은 쓰지 않는다."""
    return rt.preview_filter(q["source"], q["name"], q["sql"]).encode()


def _columns(rt: Runtime, q: dict[str, Any]) -> list[dict[str, Any]]:
    return columns(json.loads(_raw(rt, q)))


def _to_sql(_: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"sql": to_sql(q["tree"])}


def _from_sql(_: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"tree": from_sql(q["sql"])}


def _run(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """결과 파일로 쓰기. 파일의 filter가 화면에 보이는 sql과 다르면 쓰지 않는다."""
    now = rt.read_filter(q["name"])
    if now.strip() != q["sql"].strip():
        raise Conflict(q["name"], now)
    got = rt.run_filter(q["source"], q["name"])
    return {"path": str(got.path), "candidates": got.candidates, "total": got.total}


def _used(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """candidate 닫고 다시 열기: used(true 씀, false 뺌, null open)를 남기고 raw를 맞춘다."""
    source, name, mark = q["source"], q["name"], q["used"]
    if not (mark is None or isinstance(mark, bool)):
        raise ValueError("used는 true, false, null 가운데 하나예요")
    rt.mark_used(
        source,
        used=[name] if mark is True else None,
        dropped=[name] if mark is False else None,
        unmarked=[name] if mark is None else None,
        by="editor",
    )
    rt.write_raw(source)
    return {}


def _comments(rt: Runtime, q: dict[str, Any]) -> list[dict[str, Any]]:
    return rt.read_comments(q["source"])


def _comment(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """editor가 화면에서 쓴 것. 누가 썼는지는 화면이 보낸 값을 받지 않는다."""
    return rt.add_comment(q["source"], q.get("name"), q["md"], by="editor")


def _edit_comment(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return rt.edit_comment(q["source"], q["id"], q["md"])


def _delete_comment(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    rt.delete_comment(q["source"], q["id"])
    return {}


def _marks(rt: Runtime, _: dict[str, Any]) -> list[dict[str, Any]]:
    """page에 적은 number 옆에 보일 것: source마다 number가 붙은 candidate의 title, group, 상태."""
    # ponytail: 부를 때마다 raw를 다 읽는다. source가 아주 많아 느려지면 파일의 시각으로 기억해 둔다
    out: list[dict[str, Any]] = []
    for s in rt.list_sources():
        path = rt.workspace.source_dir(s.id) / RAW_FILE
        found: list[dict[str, Any]] = (
            json.loads(path.read_bytes())["candidates"] if path.exists() else []
        )
        cands: list[dict[str, Any]] = [
            {
                "number": c["number"],
                "title": c.get("title") or c["name"],
                "group": c.get("group"),
                "used": c.get("used"),
            }
            for c in found
            if c.get("number") is not None
        ]
        out.append({"id": s.id, "candidates": cands})
    return out


def _pages(rt: Runtime, _: dict[str, Any]) -> list[str]:
    return rt.list_pages()


def _page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    md, v = rt.read_page(q["page"])
    return {"md": md, "v": v}


def _write_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"v": rt.write_page(q["page"], q["md"], q["v"])}


def _add_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    page = rt.add_page(q.get("under"))
    return {"page": page, "v": rt.read_page(page)[1]}


def _rename_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """이름 바꾸기와 옮기기. under는 그 아래에 둘 page이고, 빈 글이면 맨 위다."""
    return {"page": rt.rename_page(q["page"], q.get("name"), q.get("under"))}


def _side(rt: Runtime, _: dict[str, Any]) -> dict[str, Any]:
    return rt.read_side()


def _side_folders(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return rt.save_side_folders(q["kind"], q["folders"])


def _side_put(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return rt.arrange_side(q["kind"], q["id"], q["folder"], q["order"])


def _delete_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"gone": rt.delete_page(q["page"])}


def _restore_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"page": rt.restore_page(q["gone"])}


def _templates(rt: Runtime, _: dict[str, Any]) -> list[dict[str, str]]:
    return rt.page_templates()


def _copy_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"text": rt.export_page(q["md"])}


def _mentions(rt: Runtime, q: dict[str, Any]) -> list[str]:
    return rt.pages_with(q["source"], int(q["number"]))


# 설정의 streamer memory와 editor memory(ADR-0028, #233). key는 streamer 폴더의 이름이고 editor memory면 "editor"다.

EDITOR = "editor"
SOURCE_KEY = "source:"  # 작은 창(#235)의 source memory


def _streamers(rt: Runtime) -> dict[str, list[Source]]:
    """넣은 적이 있는 streamer의 폴더 이름과 그 source들. 채널을 아직 모르는 source는 뺀다."""
    out: dict[str, list[Source]] = {}
    for s in sorted(rt.list_sources(), key=lambda s: rt.label_source(s.id)[0]):
        if s.platform and s.channel and rt.accepts(s.location):
            out.setdefault(rt.workspace.streamer_dir(s.platform, s.channel).name, []).append(s)
    return out


def _spot(rt: Runtime, key: str) -> tuple[MemoryPlace, str, Path]:
    """화면의 key가 가리키는 자리: runtime에 줄 place와 key, 문서가 있는 폴더."""
    if key == EDITOR:
        return MemoryPlace.EDITOR, "", rt.workspace.editor_memory_dir()
    if key.startswith(SOURCE_KEY):
        sid = rt.read_source(key.removeprefix(SOURCE_KEY)).id
        return MemoryPlace.SOURCE, sid, rt.workspace.source_dir(sid) / MEMORY_DIR
    if key not in _streamers(rt):
        raise ValueError("없는 streamer예요")
    return MemoryPlace.STREAMER, key, rt.workspace.streamer_folder(key) / MEMORY_DIR


def _memories(rt: Runtime, _: dict[str, Any]) -> dict[str, Any]:
    """설정의 첫 화면: 자리마다 문서의 수. 이름은 나중에 넣은 source의 것이다."""

    def count(key: str) -> int:
        return len(list(_spot(rt, key)[2].glob("*.md")))

    return {
        "editor": count(EDITOR),
        "streamers": [
            {"key": key, "name": _name(all_), "platform": all_[-1].platform, "count": count(key)}
            for key, all_ in _streamers(rt).items()
        ],
    }


def _name(sources: list[Source]) -> str:
    return next((s.streamer for s in reversed(sources) if s.streamer), "이름 모름")


def _memory(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """한 자리의 문서 전부와 지운 것, 이름을 고친 것(옛 이름에서 새 이름으로), streamer면 소개하는 글."""
    place, key, folder = _spot(rt, q["key"])
    docs: list[dict[str, Any]] = []
    broken: list[str] = []
    for path in sorted(folder.glob("*.md")):
        try:
            seen = rt.see_memory(place, key, path.stem)
        except ValueError:  # 직접 고치다 머리가 깨진 문서 하나 때문에 나머지를 못 보면 안 된다
            broken.append(path.stem)
            continue
        docs.append({"stem": path.stem, **_shown(seen, path)})
    last = {c["name"]: c for c in rt.memory_changes(place, key)}
    here = {d["stem"] for d in docs} | set(broken)
    moved = {n: c["to"] for n, c in last.items() if "to" in c and n not in here}
    gone = [
        {"stem": n, "id": c["id"], "at": c["at"], **_head_of(c["before"] or "", n)}
        for n, c in last.items()
        if c["after"] is None and c["by"] == "editor" and c["can_undo"]
    ]
    streamer = place == MemoryPlace.STREAMER
    if streamer:
        sources = _streamers(rt)[key]
    else:
        sources = [rt.read_source(key)] if key else rt.list_sources()
    _add_scenes(rt, docs, moved, sources)
    about = rt.see_about(key) if streamer else None
    if streamer:
        name = _name(sources)
    else:
        name = "source memory" if key else "editor memory"
    return {
        "name": name,
        "platform": sources[-1].platform if streamer else None,
        "docs": docs,
        "broken": broken,
        "moved": moved,
        "gone": sorted(gone, key=lambda g: g["at"], reverse=True),
        "about": about and _shown(about, folder.parent / ABOUT_FILE),
    }


def _cards(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """candidate와 흐름 화면의 작은 창: 이 source가 쓰는 자리마다의 문서. 앞 자리를 먼저 보인다."""
    s = rt.read_source(q["source"])
    keys = [SOURCE_KEY + s.id, EDITOR]
    if s.platform and s.channel and rt.accepts(s.location):
        keys.insert(0, rt.workspace.streamer_dir(s.platform, s.channel).name)
    return {"places": [{"key": k, **_memory(rt, {"key": k})} for k in keys]}


def _shown(seen: dict[str, Any], path: Path) -> dict[str, Any]:
    """화면에 줄 글. 기록은 마지막 것만 주고, 그것이 editor가 고친 것이면 되돌릴 수 있게 undo에 id를 준다."""
    changes = seen.pop("changes")
    last = changes[-1] if changes else None
    fixed = last and last["by"] == "editor" and "undo" not in last
    return {
        **seen,
        "at": last["at"] if last else path.stat().st_mtime * 1000,
        "by": last["by"] if last else None,
        "change": last["id"] if last else None,
        "undo": last["id"] if last and fixed and (last["before"] or "from" in last) else None,
    }


def _head_of(text: str, stem: str) -> dict[str, str]:
    """지운 문서의 이름과 한 줄 설명. 머리가 깨졌으면 파일 이름을 쓴다."""
    found = dict(re.findall(r"^(name|description): ?(.*)$", text.split("\n---", 1)[0], re.M))
    return {"name": found.get("name", stem), "description": found.get("description", "")}


def _add_scenes(
    rt: Runtime, docs: list[dict[str, Any]], moved: dict[str, str], sources: list[Source]
) -> None:
    """문서마다 그 말이 나온 scene: 나오는 사람, group, 글 속의 `[[이름]]`이 그 문서인 candidate.

    이름을 고친 문서는 옛 이름으로도 찾는다. criteria는 말이 아니라 취향이라 찾지 않는다.
    """
    scenes: dict[str, list[dict[str, Any]]] = {d["stem"]: [] for d in docs}
    for s in sources:
        path = rt.workspace.source_dir(s.id) / RAW_FILE
        if not path.exists() or not rt.accepts(s.location):
            continue
        number = rt.label_source(s.id)[0]
        for c in json.loads(path.read_bytes())["candidates"]:
            if c.get("number") is None:
                continue
            text = "\n".join(c.get("sections", {}).values())
            names = {
                *c.get("people", []),
                c.get("group"),
                *re.findall(r"\[\[([^\[\]\n]+)\]\]", text),
            }
            for stem in {_now_at(n, scenes, moved) for n in names if n and n.strip()}:
                if stem:
                    scenes[stem].append(
                        {"source": number, "number": c["number"], "used": c.get("used")}
                    )
    for d in docs:
        found = [] if d["kind"] == MemoryKind.CRITERIA else scenes[d["stem"]]
        d["scenes"] = sorted(found, key=lambda x: (x["source"], x["number"]))


def _now_at(name: str, here: dict[str, Any], moved: dict[str, str]) -> str | None:
    """이름이 가리키는 문서. 이름을 고쳤으면 새 이름을 따라간다."""
    try:
        stem = file_name(name.strip())
    except ValueError:
        return None
    for _ in range(len(moved) + 1):
        if stem in here or stem not in moved:
            break
        stem = moved[stem]
    return stem if stem in here else None


def _edit_memory(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """고친 뒤의 그 자리 전부를 준다. stem은 고친 문서의 지금 파일 이름이다."""
    place, key, _ = _spot(rt, q["key"])
    doc = MemoryDoc(q["name"], MemoryKind(q["kind"]), q["description"], q["body"])
    rt.edit_memory(place, key, q.get("stem"), doc, q.get("was"))
    got, stem = _memory(rt, q), file_name(doc.name)
    # 대소문자만 고치면 디스크에 따라 파일 이름이 그대로다
    return {"stem": stem if any(d["stem"] == stem for d in got["docs"]) else q.get("stem"), **got}


def _remove_memory(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    place, key, _ = _spot(rt, q["key"])
    rt.remove_memory(place, key, q["stem"], q["was"])
    return _memory(rt, q)


def _undo_memory(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    place, key, _ = _spot(rt, q["key"])
    rt.undo_memory(place, key, q["stem"], q["change"], q.get("since"))
    return _memory(rt, q)


def _write_about(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    _, key, _ = _spot(rt, q["key"])
    rt.write_about(key, q["text"], q.get("was"))
    return _memory(rt, q)


def _undo_about(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    _, key, _ = _spot(rt, q["key"])
    rt.undo_about(key, q["change"])
    return _memory(rt, q)


# 새로 적은 것(#237). 따로 적어 두지 않고 memory가 바뀐 기록(agent가 한 것)에서 뽑는다. 그래서 끝까지 남는다.
# 찾기 하나가 적은 것은 사이가 GAP보다 뜨지 않는 것끼리 묶는다.

GAP = 30 * 60


def _when(at: str) -> float:
    return datetime.fromisoformat(at).timestamp()


def _batches(rt: Runtime, finds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """새것부터. 줄마다 문서 하나: 그 묶음에서 agent가 바꾼 것을 한꺼번에 보이고 되돌린다."""
    spots = [(EDITOR, MemoryPlace.EDITOR, "", "editor memory")]
    for key, sources in _streamers(rt).items():
        spots.append((key, MemoryPlace.STREAMER, key, _name(sources)))
    out: list[dict[str, Any]] = []
    for key, place, at_key, who in spots:
        changes = rt.memory_changes(place, at_key)
        latest = {c["name"]: c for c in changes}
        groups: list[list[dict[str, Any]]] = []
        for c in (c for c in changes if c["by"] == "agent"):
            if not groups or _when(c["at"]) - _when(groups[-1][-1]["at"]) > GAP:
                groups.append([])
            groups[-1].append(c)
        for group in groups:
            docs: dict[str, list[dict[str, Any]]] = {}
            for c in group:
                docs.setdefault(c["name"], []).append(c)
            rows = [
                _row(_since_editor(mine, changes), latest[stem])
                for stem, mine in docs.items()
                if mine[-1]["after"]
            ]
            if not rows:  # 합치면서 지운 것만 있다
                continue
            start = _when(group[0]["at"])
            title = next(
                (
                    f["title"]
                    for f in finds
                    if _when(f["started_at"]) <= start
                    and start <= (_when(f["ended_at"]) if f["ended_at"] else float("inf"))
                ),
                None,
            )
            out.append(
                {
                    "key": key,
                    "who": who,
                    "at": group[-1]["at"],
                    "title": title,
                    "rows": rows,
                }
            )
    return sorted(out, key=lambda b: _when(b["at"]), reverse=True)


def _since_editor(
    mine: list[dict[str, Any]], changes: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """그 문서를 editor가 마지막으로 고친 뒤의 것만. 되돌리기가 editor의 글을 넘어가지 않는다."""
    log = [c for c in changes if c["name"] == mine[-1]["name"]]
    last = log.index(mine[-1])
    edited = max((i for i in range(last) if log[i]["by"] == "editor"), default=-1)
    return [c for c in mine if log.index(c) > edited]


def _row(changes: list[dict[str, Any]], latest: dict[str, Any]) -> dict[str, Any]:
    first, last = changes[0], changes[-1]
    if first["before"] is None:
        kind = "새로"
    else:
        after = iter(last["after"].splitlines())
        kept = all(line in after for line in first["before"].splitlines() if line.strip())
        kind = "덧붙임" if kept else "바뀜"
    state, redo = "", None
    if latest["id"] == last["id"] and latest["can_undo"]:
        state = "can"
    elif latest.get("undo") == last["id"] and latest["can_undo"]:
        state, redo = "undone", latest["id"]
    return {
        "stem": first["name"],
        **_head_of(last["after"], first["name"]),
        "kind": kind,
        "since": first["id"],
        "change": last["id"],
        "state": state,
        "redo": redo,
    }


def _noted(rt: Runtime) -> dict[str, str]:
    path = rt.workspace.notices_path()
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
        return {"seen": str(got["seen"]), "closed": str(got["closed"])}
    except (OSError, ValueError, KeyError, TypeError):
        never = datetime.fromtimestamp(0, UTC).isoformat()
        return {"seen": never, "closed": never}


def _notices(rt: Runtime, finds: list[dict[str, Any]]) -> dict[str, Any]:
    """알림, 설정의 파란 점, `새로 적은 것`. 찾는 중에는 알림을 띄우지 않는다(끝나면 하나로 뜬다)."""
    batches, marks = _batches(rt, finds), _noted(rt)
    seen, closed = _when(marks["seen"]), _when(marks["closed"])
    new: dict[str, dict[str, dict[str, Any]]] = {}
    who: dict[str, str] = {}
    for b in batches:
        if _when(b["at"]) > closed:
            who[b["key"]] = b["who"]
            for row in b["rows"]:
                if row["state"] == "can":
                    new.setdefault(b["key"], {}).setdefault(row["stem"], row)
    busy = any(f["state"] == "running" for f in finds)
    return {
        "batches": batches,
        "dot": any(_when(b["at"]) > seen for b in batches),
        "upto": batches[0]["at"] if batches else None,
        "notices": []
        if busy
        else [
            {
                "key": key,
                "who": who[key],
                "count": len(rows),
                "row": next(iter(rows.values())) if len(rows) == 1 else None,
            }
            for key, rows in new.items()
        ],
    }


def _saw(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    """upto까지의 알림을 닫았다. seen이면 본 것이기도 해서 파란 점도 없앤다."""
    marks = _noted(rt)
    for key in ("closed", "seen") if q.get("seen") else ("closed",):
        marks[key] = max(marks[key], q["upto"], key=_when)
    path = rt.workspace.notices_path()
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(marks), encoding="utf-8")
    temp.replace(path)
    return {}


ROUTES = {
    ("GET", "/api/sources"): _sources,
    ("GET", "/api/filters"): _filters,
    ("GET", "/api/filter"): _read_filter,
    ("POST", "/api/filter"): _write_filter,
    ("POST", "/api/preview"): _preview,
    ("POST", "/api/run"): _run,
    ("POST", "/api/used"): _used,
    ("GET", "/api/comments"): _comments,
    ("POST", "/api/comment"): _comment,
    ("POST", "/api/comment/edit"): _edit_comment,
    ("POST", "/api/comment/delete"): _delete_comment,
    ("GET", "/api/marks"): _marks,
    ("GET", "/api/pages"): _pages,
    ("GET", "/api/page"): _page,
    ("POST", "/api/page"): _write_page,
    ("POST", "/api/page/add"): _add_page,
    ("POST", "/api/page/rename"): _rename_page,
    ("POST", "/api/page/delete"): _delete_page,
    ("POST", "/api/page/restore"): _restore_page,
    ("GET", "/api/templates"): _templates,
    ("GET", "/api/side"): _side,
    ("POST", "/api/side/folders"): _side_folders,
    ("POST", "/api/side/put"): _side_put,
    ("POST", "/api/page/copy"): _copy_page,
    ("GET", "/api/mentions"): _mentions,
    ("GET", "/api/memories"): _memories,
    ("GET", "/api/memory"): _memory,
    ("GET", "/api/cards"): _cards,
    ("POST", "/api/memory"): _edit_memory,
    ("POST", "/api/memory/remove"): _remove_memory,
    ("POST", "/api/memory/undo"): _undo_memory,
    ("POST", "/api/about"): _write_about,
    ("POST", "/api/about/undo"): _undo_about,
    ("POST", "/api/notices/seen"): _saw,
    ("GET", "/api/raw"): _raw,
    ("GET", "/api/lines"): _lines,
    ("GET", "/api/video"): _video,
    ("GET", "/api/link"): _link,
    ("GET", "/api/columns"): _columns,
    ("POST", "/api/sql"): _to_sql,
    ("POST", "/api/tree"): _from_sql,
}
UNLOCKED = (_raw, _lines, _video, _link)
"""읽기만 하는 주소. 영상 주소를 받는 동안(바깥 요청) 다른 요청이 기다리지 않게 한다."""


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="konuri web", description="konuri 화면을 이 컴퓨터에서 띄운다(127.0.0.1)"
    )
    parser.add_argument("--workspace", type=Path, default=Path.home() / "konuri", help="작업 폴더")
    parser.add_argument("--port", type=int, default=PORT, help="포트")
    args = parser.parse_args(argv)
    fetchers = [ChzzkFetcher(), SoopFetcher()]
    server = make_server(Runtime(args.workspace, fetchers=fetchers), args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"konuri web: {url} (끄려면 Ctrl+C)", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
