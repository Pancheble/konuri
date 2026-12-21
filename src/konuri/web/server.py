"""konuri web: editor 컴퓨터에서만 뜨는 화면(ADR-0022). runtime의 공개 인터페이스만 부른다.

파이썬에 든 서버와 정적 페이지 하나(index.html)다. 127.0.0.1에만 묶고, 요청의 Host와 Origin이 이 서버가
아니면 거절한다(다른 사이트가 브라우저를 시켜 filter를 저장하지 못하게). 화면에 주는 주소는 약속이 아니다.
"""

import argparse
import json
import threading
import webbrowser
from collections.abc import Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from konuri.contract.workspace import RAW_FILE
from konuri.runtime import Runtime
from konuri.web.conditions import columns, from_sql, to_sql

PORT = 8130
TIME_COLUMNS = ("start", "end")
"""시:분:초로 보이고 눌러서 source 영상을 여는 열."""


def make_server(runtime: Runtime, port: int = PORT) -> ThreadingHTTPServer:
    """127.0.0.1:<port>에 묶은 서버. port가 0이면 빈 자리를 고른다. serve_forever로 돌린다."""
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
                route = ROUTES.get((method, url.path))
                if route is None:
                    return self._send(404, {"error": "없는 주소예요"})
                if method == "POST":
                    if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                        return self._send(415, {"error": "JSON으로 보내 주세요"})
                    body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                else:
                    body = {k: v[0] for k, v in parse_qs(url.query).items()}
                with lock:
                    self._send(200, route(runtime, body))
            except (ValueError, KeyError, TypeError) as e:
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

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)

    def port_now() -> int:
        return server.server_address[1]

    return server


def _sources(rt: Runtime, _: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for s in rt.list_sources():
        raw_path = rt.workspace.source_dir(s.id) / RAW_FILE
        raw = json.loads(raw_path.read_text(encoding="utf-8")) if raw_path.exists() else None
        out.append(
            {
                "id": s.id,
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
    return {"name": q["name"], "path": str(rt.write_filter(q["name"], q["sql"]))}


def _preview(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    got = rt.filter_candidates(q["source"], q["sql"])
    links = [
        {
            k: rt.time_link(q["source"], c[k])
            for k in TIME_COLUMNS
            if isinstance(c.get(k), int | float)
        }
        for c in got.candidates
    ]
    return {"candidates": got.candidates, "total": got.total, "links": links}


def _columns(rt: Runtime, q: dict[str, Any]) -> list[dict[str, Any]]:
    raw = json.loads(rt.write_raw(q["source"]).path.read_text(encoding="utf-8"))
    return columns(raw)


def _to_sql(_: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"sql": to_sql(q["tree"])}


def _from_sql(_: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    return {"tree": from_sql(q["sql"])}


def _run(rt: Runtime, q: dict[str, Any]) -> dict[str, Any]:
    got = rt.run_filter(q["source"], q["name"])
    return {"path": str(got.path), "candidates": got.candidates, "total": got.total}


ROUTES = {
    ("GET", "/api/sources"): _sources,
    ("GET", "/api/filters"): _filters,
    ("GET", "/api/filter"): _read_filter,
    ("POST", "/api/filter"): _write_filter,
    ("POST", "/api/preview"): _preview,
    ("POST", "/api/run"): _run,
    ("GET", "/api/columns"): _columns,
    ("POST", "/api/sql"): _to_sql,
    ("POST", "/api/tree"): _from_sql,
}


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="konuri web", description="konuri 화면을 이 컴퓨터에서 띄운다(127.0.0.1)"
    )
    parser.add_argument("--workspace", type=Path, default=Path.home() / "konuri", help="작업 폴더")
    parser.add_argument("--port", type=int, default=PORT, help="포트")
    args = parser.parse_args(argv)
    server = make_server(Runtime(args.workspace), args.port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"konuri web: {url} (끄려면 Ctrl+C)", flush=True)
    webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
