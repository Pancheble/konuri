"""#145 시안을 가짜 자료로 띄운다. 제품 코드가 아니다. 내용은 모두 가짜다.

    uv run python docs/design/145-raw-view/serve.py

임시 폴더에 가짜 작업 폴더를 만들고 진짜 runtime과 web 서버를 붙인다. 그래서 filter, SQL 오류, 저장, 결과 파일은
진짜로 돈다. 시안이 더한 주소는 raw(파일 글 그대로), result(결과 파일과 같은 모양), at(그 시각의 영상 자리)이다.
"""

import json
import random
import sys
import tempfile
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from konuri.contract import (
    CONTRACT_VERSION,
    Candidate,
    LineRange,
    MemoryDoc,
    MemoryKind,
    MemoryPlace,
    SummaryNode,
)
from konuri.contract.workspace import source_id
from konuri.runtime import Runtime
from konuri.web import server as web

HERE = Path(__file__).parent
LINES = 5000
STEP = 3.84  # 줄 하나의 길이(초). 5000줄이면 약 5.3시간

FAKE = "가짜로 지어낸 글이에요. 길이만 실제와 비슷하게 맞췄어요. "
BODY = (
    f"## 무슨 일\n{FAKE * 4}\n## 왜 재미있나\n{FAKE * 4}[[가짜 인물 {{p}}]]\n"
    f"## 근거\n{FAKE * 3}\n## 앞뒤\n{FAKE * 2}"
)
PERSON = (
    "## 누구인가\n가짜 인물\n## 스트리머와 어떤 사이인가\n가짜 사이\n"
    "## 같이 나오면 뭐가 웃긴가\n가짜 까닭\n## 받아쓰기에서 이렇게도 적힌다\n없음"
)


def add_source(rt: Runtime, location: str, kind: str, streamer: str, lines: int) -> str:
    sid = source_id(location)
    folder = rt.workspace.source_dir(sid)
    folder.mkdir(parents=True)
    url = (
        {"platform": "chzzk", "channel": "fake", "channel_name": streamer} if kind == "url" else {}
    )
    source = {"id": sid, "kind": kind, "location": location, "streamer": streamer, **url}
    (folder / "source.json").write_text(json.dumps(source, ensure_ascii=False))
    if lines:
        said = (
            {"number": n, "start": round((n - 1) * STEP, 2), "end": round(n * STEP - 0.4, 2)}
            | {"text": f"가짜 말 {n}", "speaker": None, "uncertain": False}
            for n in range(1, lines + 1)
        )
        (folder / "transcript.jsonl").write_text(
            "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in said)
        )
    return sid


def fill(rt: Runtime, sid: str, lines: int, count: int, rng: random.Random) -> None:
    chat = [
        {"time": round(t, 1), "author": f"가짜{rng.randrange(300)}", "text": "가짜 반응"}
        | {"amount": rng.choice([1000, 5000]) if rng.random() < 0.01 else None}
        for t in sorted(rng.uniform(0, lines * STEP) for _ in range(lines * 3))
    ]
    folder = rt.workspace.source_dir(sid)
    (folder / "chat.jsonl").write_text(
        "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in chat)
    )
    for i in range(1, 38):
        rt.write_memory(
            sid,
            MemoryPlace.SOURCE,
            MemoryDoc(f"가짜 인물 {i}", MemoryKind.PERSON, "가짜 한 줄 설명", PERSON),
        )
    leaves = 24
    size = lines // leaves
    ids = [f"n{i + 1}" for i in range(leaves)]
    for i, node in enumerate(ids):
        last = lines if i == leaves - 1 else (i + 1) * size
        rt.write_node(sid, SummaryNode(node, FAKE * 3, LineRange(i * size + 1, last)))
    top = "가짜 방송의 흐름이에요. 앞은 이야기, 가운데는 여럿이 하는 게임, 끝은 벌칙과 노래예요."
    rt.write_node(sid, SummaryNode("top", top, LineRange(1, lines), ids))
    rubric = [f"{i.category}/{i.name}" for i in rt.read_rubric()]
    tags = ["게임", "벌칙", "노래", "합방", "먹방", "리액션", "사고", "썰", "콜라보", "내기"]
    gap = lines // count
    made: list[str] = []
    for i in range(count):
        first = i * gap + rng.randrange(1, 12)
        last = first + rng.randrange(4, 30)
        people = [f"가짜 인물 {rng.randrange(1, 38)}" for _ in range(rng.randrange(0, 4))]
        kind = rng.random()
        extra = (
            {"no_match": "맞는 항목 없음(가짜 까닭)"}
            if kind < 0.05
            else {
                "scores": {k: rng.randrange(1, 4) for k in rng.sample(rubric, rng.randrange(1, 5))}
            }
        )
        name = f"가짜 scene {i + 1}"
        made.append(name)
        rt.write_candidate(
            sid,
            Candidate(
                name,
                LineRange(first, last),
                BODY.format(p=rng.randrange(1, 38)),
                tags=rng.sample(tags, rng.randrange(1, 6)),
                quote=f"가짜 말 {first + 1}",
                people=list(dict.fromkeys(people)),
                **extra,
            ),
        )
    rng.shuffle(made)
    rt.rank_candidates(sid, made[:20])
    rt.mark_used(sid, used=made[:6], dropped=made[20:24])
    rt.write_raw(sid)


def workspace(root: Path) -> Runtime:
    rt = Runtime(root)
    rng = random.Random(145)
    fill(
        rt,
        add_source(rt, "https://chzzk.naver.com/video/1", "url", "가짜 streamer 가", LINES),
        LINES,
        99,
        rng,
    )
    fill(
        rt,
        add_source(rt, "/가짜 폴더/가짜 영상.mp4", "file", "가짜 streamer 나", 900),
        900,
        14,
        rng,
    )
    add_source(rt, "https://chzzk.naver.com/video/2", "url", "가짜 streamer 다", 0)
    rt.write_filter(
        "케미 2점 이상",
        'SELECT name, start, "end", link, quote, people\nFROM candidates\n'
        'WHERE "categories.케미" >= 2\nORDER BY start',
    )
    rt.write_filter(
        "chat 많은 순(코드로만)",
        'SELECT c.name, c.start, c."end", c."end" - c.start AS length,\n'
        '       (SELECT count(*) FROM chat WHERE time - 25 BETWEEN c.start AND c."end") AS chat_count\n'
        "FROM candidates c\nORDER BY chat_count DESC",
    )
    rt.write_filter("틀린 filter", "SELECT name, nope\nFROM candidates")
    return rt


def raw_text(rt: Runtime, sid: str) -> str:
    return (rt.workspace.source_dir(sid) / "raw.json").read_text(encoding="utf-8")


def sources(rt: Runtime) -> list[dict[str, object]]:
    """web의 목록에 마우스를 올렸을 때 보일 것(raw에 있는 값)을 더한다."""
    out = web.ROUTES["GET", "/api/sources"](rt, {})
    for s in out:
        if s["raw"]:
            raw = json.loads(raw_text(rt, s["id"]))
            tops = [n["summary"] for n in raw["flow"]["nodes"] if n["id"] in raw["flow"]["top"]]
            s |= {"counts": raw["counts"], "tags": list(raw["tags"].items())[:6], "flow": tops}
    return sorted(out, key=lambda s: -(s["candidates"] or 0))


def result_text(rt: Runtime, q: dict[str, str]) -> str:
    got = rt.filter_candidates(q["source"], q["sql"])
    result = {
        "version": CONTRACT_VERSION,
        "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "source": json.loads(raw_text(rt, q["source"]))["source"],
        "filter": {"name": q["name"] or None, "sql": q["sql"].strip() + "\n"},
        "counts": {"kept": len(got.candidates), "total": got.total},
        "candidates": got.candidates,
    }
    return json.dumps(result, ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8145
    with tempfile.TemporaryDirectory() as tmp:
        rt = workspace(Path(tmp))
        server = web.make_server(rt, port)
        base = server.RequestHandlerClass

        class Handler(base):  # type: ignore[misc, valid-type]
            def _handle(self, method: str) -> None:
                url = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if not self._local():
                    return super()._handle(method)
                if url.path == "/":
                    page = (HERE / "index.html").read_bytes()
                    return self._send(200, page, "text/html; charset=utf-8")
                if url.path == "/api/sources":
                    return self._send(200, sources(rt))
                if url.path == "/api/raw":
                    return self._send(200, raw_text(rt, q["source"]).encode())
                if url.path == "/api/at":  # 제품에서는 runtime의 time_link로 간다
                    link = rt.time_link(q["source"], float(q["t"]))
                    page = f"<meta charset=utf-8><title>영상 자리</title><h2>여기서 영상이 열려요</h2><p>{escape(str(link))}"
                    return self._send(200, page.encode(), "text/html; charset=utf-8")
                if url.path == "/api/result":
                    body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                    try:
                        return self._send(200, result_text(rt, body).encode())
                    except ValueError as e:
                        return self._send(400, {"error": str(e)})
                super()._handle(method)

        server.RequestHandlerClass = Handler
        big = max(sources(rt), key=lambda s: s["candidates"] or 0)
        text = raw_text(rt, str(big["id"]))
        print(f"가짜 raw: {len(text.splitlines())}줄, candidate {big['candidates']}개")
        print(f"시안: http://127.0.0.1:{port}/ (끄려면 Ctrl+C)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
