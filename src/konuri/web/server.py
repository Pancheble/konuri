"""konuri web: editor 컴퓨터에서만 뜨는 화면(ADR-0022). runtime의 공개 인터페이스만 부른다.

파이썬에 든 서버와 정적 페이지 하나(index.html)다. 127.0.0.1에만 묶고, 요청의 Host와 Origin이 이 서버가
아니면 거절한다(다른 사이트가 브라우저를 시켜 filter를 저장하거나 찾기를 시키지 못하게). 화면에 주는 주소는
약속이 아니다. Claude Code를 띄우는 찾기는 find.py에, 채팅은 chat.py에 있다(ADR-0023).
"""

import argparse
import json
import mimetypes
import re
import threading
import webbrowser
from collections.abc import Callable, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlsplit

from konuri.contract import SourceKind
from konuri.contract.workspace import CHAT_FILE, RAW_FILE, TRANSCRIPT_FILE, TRANSCRIPT_PARTIAL
from konuri.materials import FileFetcher
from konuri.materials.url import ChzzkFetcher, SoopFetcher, UrlFetcher
from konuri.runtime import PageChanged, Runtime
from konuri.web.chat import Chats
from konuri.web.claude import Refused, ready
from konuri.web.conditions import columns, from_sql, to_sql
from konuri.web.find import Finder
from konuri_platforms.soop import video_no as soop_no

PORT = 8130
CHUNK = 1 << 18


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
        ("POST", "/api/pick"): lambda _: finder.pick(),
        ("GET", "/api/finds"): lambda _: finder.finds(),
        ("GET", "/api/find"): lambda q: finder.find(q["source"]),
        ("POST", "/api/find/start"): lambda q: finder.start(q["location"], q.get("streamer") or ""),
        ("POST", "/api/find/resume"): lambda q: finder.resume(q["source"]),
        ("POST", "/api/find/stop"): lambda q: finder.stop(q["source"]),
        ("POST", "/api/number"): lambda q: finder.number(q["source"]),
        ("GET", "/api/chats"): lambda q: chats.listing(q["source"]),
        ("GET", "/api/chat"): lambda q: chats.read(q["id"], q.get("v", "")),
        ("POST", "/api/chat/send"): lambda q: chats.send(q),
        ("POST", "/api/chat/stop"): lambda q: chats.stop(q["id"]),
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
            try:
                if method == "GET" and url.path == "/":
                    page = files("konuri.web").joinpath("index.html").read_bytes()
                    return self._send(200, page, "text/html; charset=utf-8")
                if method == "GET" and url.path == "/api/media":
                    return self._media(parse_qs(url.query)["source"][0])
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
                self._send(200, got)
            except Conflict as e:
                self._send(409, {"error": str(e), "sql": e.sql})
            except PageChanged as e:
                self._send(409, {"error": str(e), "md": e.md, "v": e.v})
            except Refused as e:
                self._send(409, {"error": str(e), "code": e.code})
            except ConnectionError:  # 영상을 옮기면 브라우저가 받던 것을 끊는다
                self.close_connection = True
            except (ValueError, KeyError, TypeError, OSError) as e:
                self._send(400, {"error": str(e)})

        def _media(self, source_id: str) -> None:
            """파일 source의 영상. source.json에 적힌 그 파일 하나만 준다. 건너뛰어 틀도록 범위 요청을 받는다."""
            source = runtime.read_source(source_id)
            if source.kind is not SourceKind.FILE:
                raise ValueError("파일 source가 아니에요")
            with open(source.location, "rb") as f:
                size = f.seek(0, 2)
                first, last = 0, size - 1
                asked = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                ranged = asked is not None and asked.group(0) != "bytes=-"
                if asked and ranged:
                    a, b = asked.groups()
                    first = int(a) if a else max(0, size - int(b))
                    last = min(int(b), last) if a and b else last
                self.send_response(416 if first > last and ranged else 206 if ranged else 200)
                if first > last:
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    return self.end_headers()
                if ranged:
                    self.send_header("Content-Range", f"bytes {first}-{last}/{size}")
                kind = mimetypes.guess_type(source.location)[0] or "video/mp4"
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(last - first + 1))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                f.seek(first)
                left = last - first + 1
                while left and (data := f.read(min(CHUNK, left))):
                    self.wfile.write(data)
                    left -= len(data)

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
    out: list[dict[str, Any]] = []
    for s in rt.list_sources():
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
                "kind": s.kind.value,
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
    if source.kind is SourceKind.FILE:
        if not Path(source.location).is_file():
            return {"kind": "none", "error": f"영상 파일이 없어요: {source.location}"}
        return {"kind": "video", "url": f"/api/media?source={quote(source.id)}"}
    url = urlsplit(source.location)
    host = url.hostname or ""
    if host == "chzzk.naver.com":
        try:
            return {"kind": "video", "url": rt.locate_video(source.id, 0).media}
        except ValueError as e:
            return {"kind": "link", "error": str(e)}
    if host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com"):
        found = parse_qs(url.query).get("v") or [url.path.rstrip("/").split("/")[-1]]
        if re.fullmatch(r"[\w-]{11}", found[0]):
            base = f"https://www.youtube.com/embed/{found[0]}"
            return {"kind": "embed", "url": f"{base}?autoplay=1&start="}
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
    return {"page": rt.rename_page(q["page"], q["name"])}


def _delete_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"gone": rt.delete_page(q["page"])}


def _restore_page(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"page": rt.restore_page(q["gone"])}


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
    fetchers = [FileFetcher(), ChzzkFetcher(), SoopFetcher(), UrlFetcher()]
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
