"""사이트 만들기: 소개 페이지와 체험판(ADR-0024)을 올릴 폴더 하나로 모은다.

    uv run --locked python site/build.py [폴더, 기본 _site]
    python3 -m http.server --bind 127.0.0.1 --directory _site

체험판의 화면과 파이썬은 src/의 것을 그대로 싣고, 자료는 scenes.txt(전부 지어낸 것)를 제품의 코드로 써서 만든다.
"""

import dataclasses
import json
import random
import shutil
import sys
import tempfile
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import konuri
from konuri.contract import (
    Candidate,
    ChatMessage,
    LineRange,
    MemoryDoc,
    MemoryKind,
    MemoryPlace,
    Source,
    SourceKind,
    SummaryNode,
    TranscriptLine,
)
from konuri.contract.workspace import CHAT_FILE, RAW_FILE, SOURCE_FILE, TRANSCRIPT_FILE, source_id
from konuri.materials.url import ChzzkFetcher
from konuri.runtime import Runtime
from konuri.web.conditions import columns
from konuri.web.server import ROUTES

HERE = Path(__file__).parent
SRC = Path(konuri.__file__).parent.parent
LOCATION = "https://chzzk.naver.com/video/0"  # 없는 번호다. 체험판은 플랫폼에 묻지 않는다
TITLE = "지어낸 방송: 떡볶이 내기"
STREAMER = "두부 (지어낸 방송)"
END = 2 * 3600 + 56 * 60
LAG = 25  # 채팅은 장면보다 이만큼 늦다(docs/raw.md)
PEOPLE = {
    "두부": ("방송 주인. 놀리면 더 크게 받아 준다", "본인", "하지 말라면서 다 받아 준다"),
    "콩자반": ("지난 내기의 떡볶이를 아직 못 받았다", "자주 오는 친구", "말수는 적은데 늘 이긴다"),
    "무말랭이": ("조용하다가 썰이 길다", "콩자반이 데려온 친구", "혼자 침착해서 더 웃긴다"),
}
LAUGHS = ["ㅋㅋㅋ", "ㅋㅋㅋㅋㅋ", "ㅋㅋㅋㅋㅋㅋㅋㅋ", "ㅋㅋ", "아 ㅋㅋㅋㅋ"]
TALK = [
    *LAUGHS,
    *(
        "안녕하세요",
        "오늘 길게 하나요",
        "귀엽다",
        "ㄷㄷ",
        "맞아요",
        "저도요",
        "가보자",
        "좋다",
        "헉",
    ),
    *(
        "방금 왔어요",
        "뭐 하는 중이에요?",
        "오 좋은데",
        "그건 인정",
        "아니 왜",
        "ㅇㅇ",
        "ㄴㄴ",
        "오늘 재밌다",
    ),
    *(
        "저녁 먹으면서 보는 중",
        "귤 맛있겠다",
        "잘한다",
        "아깝다",
        "다음엔 되겠지",
        "소리 딱 좋아요",
    ),
    *(
        "셋이 있으니까 좋네요",
        "이걸 이렇게 한다고",
        "집중",
        "화이팅",
        "부럽다",
        "그럴 수 있지",
        "대박",
    ),
]


@dataclass
class Part:
    """방송의 한 부분(요약 마디 하나)."""

    start: int
    summary: str
    fill: list[str] = field(default_factory=list[str])


@dataclass
class Scene:
    start: int
    name: str
    group: str
    people: list[str]
    heat: int
    quote: int
    what: str = ""
    why: str = ""
    doubt: str = ""
    around: str = ""
    say: list[str] = field(default_factory=list[str])
    chat: list[str] = field(default_factory=list[str])


def read_scenes(path: Path) -> tuple[list[Part], list[Scene]]:
    parts: list[Part] = []
    scenes: list[Scene] = []

    def seconds(clock: str) -> int:
        h, m, s = map(int, clock.split(":"))
        return h * 3600 + m * 60 + s

    for row in path.read_text(encoding="utf-8").splitlines():
        mark, rest = row[:1], row[2:]
        if mark in ("", "#"):
            continue
        if mark == "=":
            start, summary = rest.split(" | ")
            parts.append(Part(seconds(start), summary))
        elif mark == "@":
            start, name, group, people, heat, quote = rest.split(" | ")
            scenes.append(
                Scene(seconds(start), name, group, people.split(","), int(heat), int(quote) - 1)
            )
        elif mark == "?":
            scenes[-1].what = rest
        elif mark == "!":
            scenes[-1].why = rest
        elif mark == "-":
            scenes[-1].doubt = rest
        elif mark == "~":
            scenes[-1].around = rest
        elif mark == ">":
            scenes[-1].chat.append(rest)
        else:
            (scenes[-1].say if scenes else parts[-1].fill).append(row)
    return parts, scenes


def make_source(rt: Runtime) -> str:
    """지어낸 방송 하나를 작업 폴더에 쓴다. 이미 다 찾은 source와 같은 파일이 생긴다."""
    rng = random.Random(6)  # 만들 때마다 같은 방송이 나온다
    parts, scenes = read_scenes(HERE / "scenes.txt")
    said: list[tuple[float, float, str, int | None]] = []  # 시작, 끝, 말, 몇 번째 장면
    chat: list[ChatMessage] = []

    def write_chat(time: float, text: str, amount: int | None = None) -> None:
        chat.append(ChatMessage(round(time, 1), f"지어낸시청자{rng.randint(1, 60)}", text, amount))

    busy: list[tuple[float, float]] = []
    for k, s in enumerate(scenes):
        t = float(s.start)
        for text in s.say:
            end = round(t + 2.2 + len(text) * 0.13, 1)
            said.append((t, end, text, k))
            t = round(end + rng.uniform(0.4, 1.6), 1)
        busy.append((s.start - 9, t + 4))
        for _ in range(14 + 9 * s.heat):
            write_chat(rng.uniform(s.start, t) + LAG, rng.choice(LAUGHS))
        for i, text in enumerate(s.chat, 1):
            write_chat(s.start + LAG + 4 * i + rng.random(), text)
    for part, until in zip(parts, [*(p.start for p in parts[1:]), END], strict=True):
        t, left = part.start + 8.0, list[str]()
        while t < until - 8:
            if not any(a < t < b for a, b in busy):
                left = left or rng.sample(part.fill, len(part.fill))  # 다 쓴 뒤에야 되풀이한다
                text = left.pop()
                said.append((round(t, 1), round(t + 1.6 + len(text) * 0.13, 1), text, None))
            t += rng.uniform(12, 44)
    for _ in range(1500):
        write_chat(rng.uniform(0, END), rng.choice(TALK))
    for s, amount in zip(scenes[2::5], (1000, 5000, 2000, 10000, 3000, 1000), strict=True):
        write_chat(s.start + LAG + 3, "잘 보고 있어요", amount)
    said.sort(key=lambda x: x[0])
    chat.sort(key=lambda m: m.time)

    sid = source_id(LOCATION)
    folder = rt.workspace.source_dir(sid)
    folder.mkdir(parents=True)

    def write_rows(name: str, rows: Iterable[Any]) -> None:
        text = "".join(json.dumps(dataclasses.asdict(r), ensure_ascii=False) + "\n" for r in rows)
        (folder / name).write_text(text, encoding="utf-8")

    # add_source를 부르면 플랫폼에 물으러 간다. 받아쓰기까지 끝난 모습을 바로 쓴다.
    who = Source(sid, SourceKind.URL, LOCATION, STREAMER, "chzzk", "made-up", STREAMER)
    write_rows(SOURCE_FILE, [who])
    rt.title_source(sid, TITLE)
    write_rows(
        TRANSCRIPT_FILE, [TranscriptLine(n, a, b, x) for n, (a, b, x, _) in enumerate(said, 1)]
    )
    write_rows(CHAT_FILE, chat)

    for name, (what, who, fun) in PEOPLE.items():
        body = (
            f"## 누구인가\n{what}\n## 스트리머와 어떤 사이인가\n{who}\n"
            f"## 같이 나오면 뭐가 웃긴가\n{fun}\n## 받아쓰기에서 이렇게도 적힌다\n없음"
        )
        doc = MemoryDoc(name, MemoryKind.PERSON, what, body)
        rt.write_memory(sid, MemoryPlace.SOURCE, doc)
    first = [next(n for n, x in enumerate(said, 1) if x[0] >= p.start) for p in parts]
    last = [*(n - 1 for n in first[1:]), len(said)]
    for n, part in enumerate(parts):
        rt.write_node(sid, SummaryNode(str(n + 1), part.summary, LineRange(first[n], last[n])))
    for k, s in enumerate(scenes):
        numbers = [n for n, x in enumerate(said, 1) if x[3] == k]
        around = s.around or "나온 사람: " + ", ".join(f"[[{p}]]" for p in s.people)
        body = (
            f"## 무슨 일\n{s.what}\n## 왜 재미있나\n{s.why}\n"
            f"## 근거\n채팅: {' / '.join(s.chat[:2])}\n## 앞뒤\n{around}"
        )
        rt.write_candidate(
            sid,
            Candidate(
                s.name,
                LineRange(numbers[0], numbers[-1]),
                body,
                people=s.people,
                quote=s.say[s.quote],
            ),
        )
    # 다 찾은 뒤처럼 거르고 group을 붙인다.
    rt.sift_candidates(
        sid, [s.name for s in scenes if not s.doubt], {s.name: s.doubt for s in scenes if s.doubt}
    )
    groups: dict[str, list[str]] = {}
    for s in scenes:
        groups.setdefault(s.group, []).append(s.name)
    rt.group_candidates(sid, groups)
    rt.write_raw(sid)
    return sid


def build(out: Path) -> None:
    demo = out / "demo"
    demo.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "index.html", out)
    for name in ("demo.js", "boot.py"):
        shutil.copy(HERE / name, demo)
    shutil.copy(SRC / "konuri/web/lucide-license.txt", demo)

    page = (SRC / "konuri/web/index.html").read_text(encoding="utf-8")
    for old, new in (
        ("<script>", '<script src="demo.js"></script>\n<script>'),
        ("</body>", "<script>demoReady()</script>\n</body>"),
    ):
        if page.count(old) != 1:
            raise SystemExit(f"index.html에 {old}가 하나가 아니에요. 체험판을 끼울 수 없어요")
        page = page.replace(old, new)
    (demo / "index.html").write_text(page, encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        ws = Path(tmp)
        rt = Runtime(ws, fetchers=[ChzzkFetcher()])  # 받는 링크인지 가를 때만 쓴다
        sid = make_source(rt)
        folder = rt.workspace.source_dir(sid)
        text = (folder / RAW_FILE).read_text(encoding="utf-8")
        raw = json.loads(text)
        if raw["missing_memory"] or raw["broken"]:
            raise SystemExit(f"없는 이름을 가리켜요: {raw['missing_memory']} {raw['broken']}")
        (demo / "raw.json").write_text(text, encoding="utf-8")

        def rows(name: str) -> list[Any]:
            return [json.loads(x) for x in (folder / name).read_text(encoding="utf-8").splitlines()]

        sources: Any = ROUTES["GET", "/api/sources"](rt, {})
        data = {
            "source": sources[0],
            "columns": columns(raw),
            "transcript": rows(TRANSCRIPT_FILE),
            "chat": rows(CHAT_FILE),
        }
        (demo / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        with zipfile.ZipFile(demo / "app.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(SRC.glob("konuri*/**/*.py")):
                z.write(p, Path("src") / p.relative_to(SRC))
            for p in sorted(ws.rglob("*")):
                if p.is_file() and p.name != RAW_FILE:
                    z.write(p, Path("ws") / p.relative_to(ws))


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "_site")
    build(target)
    print(f"만들었어요: {target}")
