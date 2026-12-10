"""런타임의 공개 인터페이스. MCP 도구는 이것을 그대로 내보낸다(PRD "런타임의 공개 인터페이스").

런타임은 모델을 부르지 않는다(ADR-0001). 아직 만들지 않은 동작은 NotYetImplemented를 낸다.
"""

import dataclasses
import fcntl
import hashlib
import json
import math
import re
import threading
from collections.abc import Collection, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from konuri.contract import (
    Candidate,
    Capture,
    ChatMessage,
    Digest,
    Highlight,
    Job,
    JobState,
    LineRange,
    Piece,
    QueryResult,
    RubricItem,
    SearchResult,
    Source,
    SourceKind,
    MemoryDoc,
    MemoryEntry,
    MemoryKind,
    MemoryPlace,
    SummaryNode,
    TagCount,
    Topic,
    TranscriptLine,
)
from konuri.contract.plugins import (
    LocatedVideo,
    MaterialExtractor,
    ReferenceSource,
    SourceFetcher,
    VideoLocator,
)
from konuri.contract.workspace import (
    AUDIO_FILE,
    CAPTIONS_FILE,
    CAPTURES_DIR,
    CHAT_FILE,
    DIGEST_FILE,
    DIGEST_SEEN,
    JOB_FILE,
    JOB_LOCK,
    MEASURES_FILE,
    MEDIA_DIR,
    SOURCE_FILE,
    TRANSCRIPT_FILE,
    Workspace,
    file_name,
    source_id,
)
from konuri.materials import extract_audio
from konuri.materials.capture import montage, scene_changes, write_png
from konuri.materials.signals import SIGNALS, Analysis, loudness, split_pieces
from konuri.runtime.query import query

PIECE_TOKENS = 8000
"""조각 하나에 넣는 받아쓰기 토큰 수의 기본값."""
CAPTURE_LIMIT = 12
"""한 번에 돌려주는 화면 캡처 장수의 기본값."""
QUERY_LIMIT = 200
"""재료에 묻는 SQL이 한 번에 돌려주는 줄 수의 기본값."""


class Runtime:
    def __init__(
        self,
        workspace: Path,
        fetchers: Sequence[SourceFetcher] = (),
        extractor: MaterialExtractor | None = None,
        references: Sequence[ReferenceSource] = (),
        piece_tokens: int = PIECE_TOKENS,
        capture_limit: int = CAPTURE_LIMIT,
        query_limit: int = QUERY_LIMIT,
        signals: Collection[str] = SIGNALS,
        hints: bool = False,
    ) -> None:
        """signals: 조각 머리말에 붙일 신호(`konuri.materials.signals.SIGNALS`에서 고른다).

        hints: 스트리머 메모리의 고유명사(`term`, `person` 이름)를 받아쓰기 엔진에 힌트로 준다. 재 보니 없는 말을 지어내서 기본은 끈다(ADR-0008).
        """
        Analysis([], [], signals)  # 없는 신호 이름은 여기서 알린다
        self.workspace = Workspace(workspace)
        self.fetchers = list(fetchers)
        self.extractor = extractor
        self.references = list(references)
        self.piece_tokens = piece_tokens
        self.capture_limit = capture_limit
        self.query_limit = query_limit
        self.signals = tuple(signals)
        self.hints = hints
        self._analyses: dict[str, tuple[tuple[int | None, ...], Analysis]] = {}
        self._threads: dict[str, threading.Thread] = {}
        for kind in MemoryKind:  # 편집자가 고칠 수 있게 기본 템플릿을 미리 넣어 둔다.
            self._template(kind)
        self._candidate_template()
        self.read_rubric()

    # 원고와 작업

    def add_source(
        self,
        location: str,
        streamer: str | None = None,
        captions_as_transcript: bool | None = None,
    ) -> Job:
        """원고 넣기: 주소 또는 파일 경로. 바로 돌아오고 처리는 작업으로 뒤에서 돈다.

        돌려준 작업의 id로 작업 상태를 본다. 같은 원고를 다시 넣으면 이미 뽑은 재료를 쓴다.
        유튜브 주소는 한국어 자막(사람이 올린 것 먼저, 없으면 자동)이 있으면 받아 둔다(captions.jsonl).
        captions_as_transcript를 true로 주면 받아쓰기 엔진 대신 그 자막을 받아쓰기로 쓴다(기본은 끔).
        자막이 없으면 엔진을 돌리고 작업 상태에 적는다. 이미 받아쓴 원고는 다시 쓰지 않는다.
        """
        path = Path(location).expanduser()
        if path.is_file():
            source = Source("", SourceKind.FILE, str(path.resolve()), streamer)
        else:
            source = Source("", SourceKind.URL, location.strip(), streamer)
        source = dataclasses.replace(
            source,
            id=source_id(source.location),
            captions_as_transcript=bool(captions_as_transcript),
        )
        if not any(f.can_fetch(source.location) for f in self.fetchers):
            raise ValueError(
                f"가져올 수 없는 원고예요(파일이 없거나 받을 수 없는 주소): {location}"
            )
        folder = self.workspace.source_dir(source.id)
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / SOURCE_FILE).exists():
            # 다시 넣어도 가져오기로 알아낸 플랫폼과 채널은 그대로 둔다. 스트리머도 새로 안 주면 그대로 둔다.
            saved = _read_json(folder / SOURCE_FILE)
            source = dataclasses.replace(
                source,
                streamer=streamer or saved.get("streamer"),
                platform=saved.get("platform"),
                channel=saved.get("channel"),
                channel_name=saved.get("channel_name"),
                captions=saved.get("captions"),
                captions_as_transcript=saved.get("captions_as_transcript", False)
                if captions_as_transcript is None
                else captions_as_transcript,
            )
        _write_json(folder / SOURCE_FILE, dataclasses.asdict(source))
        job = self._read_job(source.id)
        if job is None or job.state is JobState.FAILED:
            self._save_job(Job(source.id, source.id, JobState.QUEUED, "기다리는 중"))
        return self.job_status(source.id)

    def job_status(self, job_id: str) -> Job:
        """작업 상태 보기: 지금 단계와 진행 정도. 끝나면 줄 수와 조각 수를 알려 준다.

        세션이 끊겨 멈춘 작업은 여기서 하던 단계부터 다시 돈다.
        """
        job = self._read_job(job_id)
        if job is None:
            raise ValueError(f"없는 작업이에요: {job_id}")
        running = self._threads.get(job_id)
        if job.state in (JobState.QUEUED, JobState.RUNNING) and not (
            running and running.is_alive()
        ):
            # MCP 클라이언트는 세션이 끝나면 런타임 프로세스를 죽인다. 그래서 작업은 끊긴 단계부터
            # 다시 붙은 런타임이 이어서 돌린다. 뽑아 둔 소리는 다시 뽑지 않는다.
            thread = threading.Thread(
                target=self._run, args=(job_id,), name=f"job-{job_id}", daemon=True
            )
            self._threads[job_id] = thread
            thread.start()
        return job

    # 재료

    def read_piece(self, source_id: str, number: int) -> Piece:
        """조각 읽기(순서대로). number는 1부터 센다."""
        pieces = self._pieces(source_id)
        if not 1 <= number <= len(pieces):
            raise ValueError(f"조각은 1~{len(pieces)}번까지 있어요: {number}")
        return self._piece(source_id, number, pieces[number - 1])

    def read_lines(self, source_id: str, lines: LineRange) -> Piece:
        """조각 읽기(줄 범위로). 돌려준 조각의 번호는 0이다. 끝 줄이 넘치면 마지막 줄까지 준다."""
        all_lines = self._transcript(source_id)
        if lines.first > len(all_lines):
            raise ValueError(f"줄은 1~{len(all_lines)}번까지 있어요: {lines.first}")
        return self._piece(source_id, 0, all_lines[lines.first - 1 : lines.last])

    def search(self, source_id: str, query: str) -> SearchResult:
        """재료 검색: 받아쓰기와 채팅에서 낱말 찾기. 띄어쓰기와 대소문자는 가리지 않는다.

        받아쓰기는 줄 번호와 함께, 채팅은 원고 시각과 함께 돌려준다.
        """
        key = _squash(query).casefold()
        if not key:
            raise ValueError("찾을 낱말을 주세요")
        lines = [x for x in self._transcript(source_id) if key in _squash(x.text).casefold()]
        chat: list[ChatMessage] = []
        path = self.workspace.source_dir(source_id) / CHAT_FILE
        if path.exists():
            with open(path, encoding="utf-8") as f:
                chat = [ChatMessage(**json.loads(row)) for row in f]
            chat = [m for m in chat if key in _squash(m.text).casefold()]
        return SearchResult(lines, chat)

    def read_chat(self, source_id: str, start: float, end: float) -> list[ChatMessage]:
        """원문 채팅 읽기(시간 구간, 초). 처음과 끝 시각을 모두 포함한다. 채팅이 없는 원고는 빈 목록."""
        if end < start:
            raise ValueError(f"시간 구간이 잘못됐어요: {start}~{end}")
        path = self.workspace.source_dir(source_id) / CHAT_FILE
        if not path.exists():
            return []
        with open(path, encoding="utf-8") as f:
            chat = [ChatMessage(**json.loads(row)) for row in f]
        return [m for m in chat if start <= m.time <= end]

    def query(self, source_id: str, sql: str) -> QueryResult:
        """재료에 읽기 전용 SQL로 묻기: 채팅과 받아쓰기를 직접 세고 뽑는다. SELECT 하나만 된다.

        반응을 근거로 적기 전에 의심스러우면 이걸로 직접 센다(예: 구간의 채팅을 올린 사람 수, 많이 나온 말).
        오류는 그대로 돌려주니 읽고 고쳐 다시 묻는다. 줄 수에 상한이 있고 잘렸으면 truncated가 True다.

        표(시각은 모두 원고 처음부터 센 초):
        - chat: time(재생 시각), kind(늘 NULL. 후원은 amount IS NOT NULL로 가른다),
          author(올린 사람을 가르는 값), text(글), amount(후원 크기. 후원이 아니면 NULL.
          치지직은 원, 숲은 별풍선 개수)
        - transcript: number(줄 번호), start, end, text, speaker(없으면 NULL), uncertain(자신 없는 줄이면 1)
        - measures: 런타임이 30초 창마다 잰 숫자. 잰 숫자 파일이 있는 원고에만 있다. *_usual은 앞뒤 10분의
          중앙값(평소값)이다. start, end(창의 장면 시각. 채팅은 25초 당겨 세고 후원은 당기지 않는다),
          chatters(채팅을 올린 사람 수, 창 안에서 한 사람은 한 번), chatters_usual,
          donations(후원 건수), donations_usual, donation_amount(창 안 후원 크기의 합),
          donation_size_usual(앞뒤 10분 안 후원 하나의 보통 크기, 근처에 후원이 없으면 NULL),
          loudness(창에서 가장 큰 1초의 크기, dBFS, 소리가 없으면 -100), loudness_usual.
          채팅이 없는 원고는 채팅·후원 열이, 소리가 끝난 뒤의 창은 소리 열이 NULL이다.
        함수: SQLite 기본 함수에 median(x)를 더했다. 집계로도, 움직이는 창으로도 쓴다.
        움직이는 평균은 avg(x) OVER (ORDER BY ... ROWS BETWEEN 5 PRECEDING AND CURRENT ROW).
        """
        folder = self.workspace.source_dir(source_id)
        return query(
            self._transcript(source_id),
            folder / CHAT_FILE,
            folder / MEASURES_FILE,
            sql,
            self.query_limit,
        )

    def capture(self, source_id: str, lines: LineRange) -> Capture:
        """화면 캡처 꺼내기: 장면(받아쓰기 줄 범위)에서 화면이 바뀐 곳을 뽑아 한 장에 모은다.

        캡처마다 원고의 시각이 times로 붙는다. 장수는 capture_limit까지다. 주소 원고는 영상을 내려받지 않고
        그 구간만 스트림에서 읽는다. 같은 장면은 다시 뽑지 않는다.
        """
        all_lines = self._transcript(source_id)
        if lines.first > len(all_lines):
            raise ValueError(f"줄은 1~{len(all_lines)}번까지 있어요: {lines.first}")
        start = all_lines[lines.first - 1].start
        end = all_lines[min(lines.last, len(all_lines)) - 1].end
        folder = self.workspace.source_dir(source_id)
        name = f"{lines.first}-{lines.last}-{self.capture_limit}"
        image, info = folder / CAPTURES_DIR / f"{name}.png", folder / CAPTURES_DIR / f"{name}.json"
        if image.exists() and info.exists():
            return Capture(image, _read_json(info))
        source = self.read_source(source_id)
        if source.kind is SourceKind.FILE:
            video = LocatedVideo(source.location)
        else:
            locator = next(
                (
                    f
                    for f in self.fetchers
                    if f.can_fetch(source.location) and isinstance(f, VideoLocator)
                ),
                None,
            )
            if locator is None:
                raise ValueError(
                    "이 주소는 영상을 찾을 수 없어서 화면 캡처가 없어요. "
                    "영상 파일을 직접 받아 파일로 넘기면 캡처를 볼 수 있어요."
                )
            try:
                video = locator.locate_video(source, start)
            except Exception as e:
                raise ValueError(str(e)) from e
        # 영상은 내려받지 않고 그 구간만 읽는다. 영상의 0초가 원고의 offset초라서 시각을 되돌린다.
        offset = video.offset
        shots = scene_changes(video.media, start - offset, end - offset, self.capture_limit)
        if not shots:
            raise ValueError(f"그 장면({start:.0f}~{end:.0f}초)에서 화면을 뽑지 못했어요")
        times = [round(t + offset, 1) for t, _ in shots]
        write_png(image, montage([m for _, m in shots]))
        _write_json(info, times)
        return Capture(image, times)

    # 요약 나무

    def write_node(self, source_id: str, node: SummaryNode) -> None:
        """요약 나무 마디 쓰기. 같은 id면 덮어쓴다. 층수는 정해져 있지 않다.

        자식 마디를 먼저 쓰고(아래에서 위로), 자식의 줄 범위는 이 마디의 범위 안에 있어야 한다.
        원고 폴더에 남아 다음 세션에서도 읽힌다.
        """
        total = len(self._transcript(source_id))
        if node.lines.last > total:
            raise ValueError(f"줄은 1~{total}번까지 있어요: 마디 {node.id}의 {_span(node.lines)}")
        for child_id in node.children:
            if child_id == node.id:
                raise ValueError(f"마디가 자기 자신을 자식으로 둘 수 없어요: {node.id}")
            child = self.read_node(source_id, child_id)
            if node.id in self._below(source_id, child_id):
                raise ValueError(
                    f"마디 {node.id}가 자기 자식 {child_id}의 아래에 이미 있어서 "
                    "자식으로 두면 서로를 가리키게 돼요"
                )
            if not node.lines.first <= child.lines.first <= child.lines.last <= node.lines.last:
                raise ValueError(
                    f"자식 마디 {child.id}({_span(child.lines)})가 "
                    f"마디 {node.id}({_span(node.lines)}) 밖에 있어요"
                )
        path = self.workspace.node_path(source_id, node.id)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(path, dataclasses.asdict(node))

    def _below(self, source_id: str, node_id: str) -> set[str]:
        """마디 아래에 있는 모든 마디의 id(자식, 손자, ...)."""
        found: set[str] = set()
        todo = [node_id]
        while todo:
            for c in self.read_node(source_id, todo.pop()).children:
                if c not in found:
                    found.add(c)
                    todo.append(c)
        return found

    def read_node(self, source_id: str, node_id: str) -> SummaryNode:
        """요약 나무 마디 읽기."""
        path = self.workspace.node_path(source_id, node_id)
        if not path.exists():
            raise ValueError(f"없는 마디예요: {node_id}")
        data: dict[str, Any] = _read_json(path)
        data["lines"] = LineRange(**data["lines"])
        return SummaryNode(**data)

    def descend(self, source_id: str, node_id: str | None = None) -> list[SummaryNode]:
        """아래로 내려가기: 자식 마디. node_id가 None이면 맨 위 마디들(줄 순서).

        맨 아래 마디(자식이 없다) 밑은 read_lines(node.lines)로 원문 줄을 읽는다.
        """
        if node_id is not None:
            node = self.read_node(source_id, node_id)
            return [self.read_node(source_id, c) for c in node.children]
        folder = self.workspace.node_path(source_id, "_").parent
        nodes = [self.read_node(source_id, p.stem) for p in folder.glob("*.json")]
        below = {c for n in nodes for c in n.children}
        top = [n for n in nodes if n.id not in below]
        return sorted(top, key=lambda n: (n.lines.first, -n.lines.last, n.id))

    # 정리

    def read_digest(self, source_id: str) -> Digest:
        """정리 읽기. 편집자가 직접 고친 파일이면 고친 그대로 읽는다.

        고치기(하이라이트 빼기, 줄 범위 바꾸기, 번외로 옮기기)는 읽은 정리를 바꿔 write_digest로 쓴다.
        """
        folder = self.workspace.source_dir(source_id)
        path = folder / DIGEST_FILE
        if not path.exists():
            raise ValueError(f"정리가 아직 없어요: {source_id}")
        text = path.read_text(encoding="utf-8")
        digest = _parse_digest(text)
        _write_text(folder / DIGEST_SEEN, _sha(text))  # 읽었으니 이 위에 써도 된다.
        return digest

    def write_digest(self, source_id: str, digest: Digest) -> Path:
        """정리 쓰기. 줄 번호를 시각과 링크로 바꾸고 인용을 맞춰 본 뒤 마크다운 파일로 둔다.

        하이라이트는 줄 번호로만 가리킨다. 넘긴 start, end, link는 쓰지 않고 줄 번호에서 다시 채운다.
        틀린 줄 번호나 원문에 없는 인용이 있으면 아무것도 쓰지 않고 틀린 것을 모두 알려 준다.
        편집자가 정리 파일을 직접 고쳤으면 덮어쓰지 않는다. read_digest로 다시 읽은 뒤 쓴다.
        """
        lines = self._transcript(source_id)
        folder = self.workspace.source_dir(source_id)
        source = self.read_source(source_id)
        errors: list[str] = []

        def resolve(h: Highlight, where: str) -> Highlight:
            if h.quote is not None and not h.quote.strip():
                h = dataclasses.replace(h, quote=None)  # 빈 인용은 인용 없음. 파일에 못 쓴다.
            where = f"{where} 하이라이트 '{h.description}'"
            for name, value in [("설명", h.description), ("고른 이유", h.reason)]:
                if not value.strip():
                    errors.append(f"{where}: {name}이 비어 있어요")
            for value in [h.description, h.reason, h.quote or ""]:
                if "\n" in value:
                    errors.append(f"{where}: 줄바꿈 없이 한 줄로 써 주세요")
            told = _check_span(lines, h.lines, h.quote)
            errors.extend(f"{where}: {x}" for x in told)
            if h.lines.last > len(lines):
                return h
            start, end = lines[h.lines.first - 1].start, lines[h.lines.last - 1].end
            return dataclasses.replace(h, start=start, end=end, link=_time_link(source, start))

        resolved = Digest(
            [
                Topic(t.title, [resolve(h, f"주제 '{t.title}'") for h in t.highlights])
                for t in digest.topics
            ],
            [resolve(h, "번외") for h in digest.extras],
        )
        for t in digest.topics:
            if not t.title.strip() or "\n" in t.title:
                errors.append(f"주제 이름은 비우지 말고 한 줄로 써 주세요: {t.title!r}")
        if errors:
            raise ValueError("정리를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))

        path = folder / DIGEST_FILE
        seen = folder / DIGEST_SEEN
        if path.exists() and (
            not seen.exists() or _sha(path.read_text(encoding="utf-8")) != seen.read_text()
        ):
            raise ValueError(
                "편집자가 정리 파일을 직접 고쳤어요. 덮어쓰지 않으려고 멈췄어요. "
                "read_digest로 다시 읽고 그 위에 고쳐 써 주세요."
            )
        text = _render_digest(resolved)
        _write_text(path, text)
        _write_text(seen, _sha(text))
        return path

    def mark_used(self, source_id: str, lines: list[LineRange]) -> Digest:
        """편집자가 최종 편집에 쓴 하이라이트를 알리기. 줄 범위가 정리의 하이라이트와 같아야 한다.

        정리에 "최종 편집에 씀"을 표시한다.
        """
        digest = self.read_digest(source_id)
        every = [h for t in digest.topics for h in t.highlights] + digest.extras
        missing = [_span(r) for r in lines if not any(h.lines == r for h in every)]
        if missing:
            raise ValueError(
                f"정리에 없는 하이라이트예요(줄 범위가 같아야 해요): {', '.join(missing)}"
            )
        picked = [h for h in every if h.lines in lines]

        def mark(h: Highlight) -> Highlight:
            return dataclasses.replace(h, used=True) if h in picked else h

        digest = Digest(
            [Topic(t.title, [mark(h) for h in t.highlights]) for t in digest.topics],
            [mark(h) for h in digest.extras],
        )
        # write_digest가 줄 번호에서 시각과 링크를 다시 채우니, 파일에서 읽은 값과 같다.
        self.write_digest(source_id, digest)
        return digest

    def read_source(self, source_id: str) -> Source:
        """원고 정보 읽기: 스트리머(주소 원고는 가져온 뒤 채널에서 알아낸다), 플랫폼, 채널."""
        path = self.workspace.source_dir(source_id) / SOURCE_FILE
        if not path.exists():
            raise ValueError(f"없는 원고예요: {source_id}")
        return _source(_read_json(path))

    # 메모리(ADR-0011)

    def read_memory_index(
        self, source_id: str, place: MemoryPlace | None = None
    ) -> list[MemoryEntry]:
        """메모리의 목차: 문서마다 한 줄(이름, 종류, 한 줄 설명). 자리를 안 주면 이 원고가 쓰는 자리 전부.

        스트리머가 없는 원고는 원고 메모리만 쓴다.
        """
        places = [place] if place else self._places(source_id)
        return [e for p in places for e, _ in self._docs(self._memory_dir(source_id, p), p)]

    def read_memory(self, source_id: str, place: MemoryPlace, name: str) -> MemoryDoc:
        """메모리 문서 읽기. 이 문서를 `[[이름]]`으로 가리키는 문서들(어느 자리든)이 linked_from에 같이 온다.

        읽었으니 이 위에 써도 된다. 편집자가 직접 고친 문서도 고친 그대로 읽는다.
        """
        path = self._memory_path(source_id, place, name)
        if not path.exists():
            _seen_path(path).unlink(missing_ok=True)  # 편집자가 지운 것을 봤으니 다시 써도 된다.
            raise ValueError(f"없는 문서예요: {name}")
        text = path.read_text(encoding="utf-8")
        doc = _parse_memory(text, path)
        _write_text(_seen_path(path), _sha(text))
        linked = [
            e
            for p in self._places(source_id)
            for e, d in self._docs(self._memory_dir(source_id, p), p)
            if name in _links(d.body) and (p, e.name) != (place, doc.name)
        ]
        return dataclasses.replace(doc, linked_from=linked)

    def write_memory(self, source_id: str, place: MemoryPlace, doc: MemoryDoc) -> Path:
        """메모리 문서 쓰기(새로 쓰거나 고치기). 이름이 같은 문서를 통째로 바꾼다.

        종류의 템플릿(작업 폴더 templates/memory/<종류>.md)에 있는 칸(`## 칸 이름`)이 body에 다 있고
        비어 있지 않아야 한다. 빠진 것이 있으면 쓰지 않고 무엇이 빠졌는지 알려 준다.
        다른 문서는 `[[이름]]`으로 가리킨다. 아직 없는 이름이나 다른 자리의 문서도 된다.
        편집자가 문서를 직접 고치거나 지웠으면 덮어쓰지 않는다. read_memory로 다시 읽은 뒤 쓴다.
        """
        errors = self._check_memory(doc)
        if errors:
            raise ValueError("문서를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
        path = self._memory_path(source_id, place, doc.name)
        self._guard(path)
        text = _render_memory(doc)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_text(path, text)
        _write_text(_seen_path(path), _sha(text))
        return path

    def delete_memory(self, source_id: str, place: MemoryPlace, name: str) -> None:
        """메모리 문서 지우기(틀린 문서). 편집자가 직접 고친 문서는 read_memory로 다시 읽은 뒤 지운다."""
        path = self._memory_path(source_id, place, name)
        if not path.exists():
            raise ValueError(f"없는 문서예요: {name}")
        self._guard(path)
        path.unlink()
        _seen_path(path).unlink(missing_ok=True)

    def promote_memory(self, source_id: str, name: str) -> Path:
        """원고 메모리의 문서를 스트리머 메모리로 올리기. 올린 문서의 source에 원래 원고가 남는다.

        스트리머 메모리에 같은 이름이 있으면 올리지 않는다. 그 문서를 고쳐 합친 뒤 원고 쪽을 지운다.
        """
        here = self._memory_path(source_id, MemoryPlace.SOURCE, name)
        there = self._memory_path(source_id, MemoryPlace.STREAMER, name)
        if not here.exists():
            raise ValueError(f"원고 메모리에 없는 문서예요: {name}")
        if there.exists():
            raise ValueError(
                f"스트리머 메모리에 이미 '{name}'이 있어요. read_memory로 읽고 합쳐 쓴 뒤 "
                "원고 메모리의 것은 delete_memory로 지워 주세요."
            )
        doc = _parse_memory(here.read_text(encoding="utf-8"), here)
        text = _render_memory(dataclasses.replace(doc, source=source_id))
        there.parent.mkdir(parents=True, exist_ok=True)
        _write_text(there, text)
        _write_text(_seen_path(there), _sha(text))
        here.unlink()
        _seen_path(here).unlink(missing_ok=True)
        return there

    def _places(self, source_id: str) -> list[MemoryPlace]:
        if self.read_source(source_id).streamer:
            return list(MemoryPlace)
        return [MemoryPlace.SOURCE]

    def _memory_dir(self, source_id: str, place: MemoryPlace) -> Path:
        streamer = self.read_source(source_id).streamer
        return self.workspace.memory_dir(MemoryPlace(place), source_id, streamer)

    def _memory_path(self, source_id: str, place: MemoryPlace, name: str) -> Path:
        return self._memory_dir(source_id, place) / f"{file_name(name)}.md"

    def _docs(self, folder: Path, place: MemoryPlace) -> list[tuple[MemoryEntry, MemoryDoc]]:
        docs = [_parse_memory(p.read_text(encoding="utf-8"), p) for p in folder.glob("*.md")]
        return sorted(
            ((MemoryEntry(place, d.name, d.kind, d.description), d) for d in docs),
            key=lambda x: (x[0].kind, x[0].name),
        )

    def _guard(self, path: Path, reread: str = "read_memory") -> None:
        """편집자가 파일을 직접 고치거나 지웠으면 멈춘다. reread는 다시 읽는 도구 이름."""
        seen = _seen_path(path)
        known = seen.read_text() if seen.exists() else None
        current = _sha(path.read_text(encoding="utf-8")) if path.exists() else None
        if current != known:
            what = "지웠어요" if current is None else "직접 고쳤어요"
            raise ValueError(
                f"편집자가 이 파일을 {what}. 덮어쓰지 않으려고 멈췄어요. "
                f"{reread}로 다시 읽고 그 위에 고쳐 써 주세요."
            )

    def _check_memory(self, doc: MemoryDoc) -> list[str]:
        errors: list[str] = []
        for what, value in [("이름", doc.name), ("한 줄 설명", doc.description)]:
            if not value.strip() or "\n" in value:
                errors.append(f"{what}은 비우지 말고 한 줄로 써 주세요: {value!r}")
        if "[[" in doc.name or "]]" in doc.name:
            errors.append(f"이름에 [[ ]]를 쓸 수 없어요: {doc.name}")
        try:
            kind = MemoryKind(doc.kind)
        except ValueError:
            kinds = ", ".join(MemoryKind)
            return [*errors, f"종류는 {kinds} 중 하나예요: {doc.kind}"]
        sections = _sections(doc.body)
        for name in _sections(self._template(kind)):
            if not sections.get(name, "").strip():
                errors.append(f"'## {name}' 칸이 빠졌거나 비어 있어요")
        return errors

    def _template(self, kind: MemoryKind) -> str:
        """종류의 템플릿. 작업 폴더에 없으면 기본 파일을 넣어 준다. 편집자가 고친 것을 따른다."""
        path = self.workspace.template_path(kind)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_text(path, MEMORY_TEMPLATES[kind])
        return path.read_text(encoding="utf-8")

    # 후보와 채점(ADR-0012)

    def read_rubric(self) -> list[RubricItem]:
        """채점 기준 읽기: 큰 갈래 폴더 아래 작은 항목마다 파일 하나(뜻과 0~3 단계마다 한 문장).

        작업 폴더 templates/rubric/에 없으면 기본 파일을 넣어 주고, 그 뒤로는 편집자가 더하거나 고친 것을 따른다.
        후보의 scores에는 "큰 갈래/항목"(예: "웃김/수위")으로 쓴다. 맞는 항목이 없으면 새로 만들지 않는다.
        """
        folder = self.workspace.rubric_dir()
        if not folder.exists():
            for category, items in RUBRIC.items():
                for name, (meaning, levels) in items.items():
                    path = folder / category / f"{name}.md"
                    path.parent.mkdir(parents=True, exist_ok=True)
                    _write_text(path, _rubric_text(name, meaning, levels))
        items = [
            RubricItem(p.parent.name, p.stem, p.read_text(encoding="utf-8"))
            for p in folder.glob("*/*.md")
        ]
        return sorted(items, key=lambda i: (i.category, i.name))

    def write_candidate(self, source_id: str, candidate: Candidate) -> Candidate:
        """후보 쓰기(새로 쓰거나 고치기). 이름이 같은 후보를 통째로 바꾼다. 줄 번호로만 가리킨다.

        검사: 후보 템플릿(작업 폴더 templates/candidate.md)의 칸(`## 칸 이름`)이 body에 다 있고 비어 있지
        않은가(까닭을 못 대면 "모름"), 줄 범위가 받아쓰기에 있는가, 인용이 그 원문에 있는가,
        점수의 항목이 채점 기준에 있고 0~3인가. 틀리면 쓰지 않고 틀린 것을 모두 알려 준다.
        `[[이름]]`이 가리키는 메모리 문서나 후보가 없으면 받되 missing_links로 알려 준다.
        까닭을 못 댄 후보는 scores를 비우고, 맞는 항목이 없으면 no_match에 그 말을 적는다.
        돌려준 후보에는 시각, 링크, 큰 갈래의 점수, 구간에서 잰 숫자가 채워져 있다.
        편집자가 파일을 직접 고치거나 지웠으면 덮어쓰지 않는다. read_candidate로 다시 읽은 뒤 쓴다.
        """
        lines = self._transcript(source_id)
        if candidate.quote is not None and not candidate.quote.strip():
            candidate = dataclasses.replace(candidate, quote=None)
        errors = self._check_candidate(candidate) + _check_span(
            lines, candidate.lines, candidate.quote
        )
        if errors:
            raise ValueError("후보를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
        path = self.workspace.candidate_path(source_id, candidate.name)
        self._guard(path, "read_candidate")
        known = {c.name for c in self._candidates(source_id)} | {candidate.name}
        filled = self._fill(source_id, candidate, lines, known)
        text = _render_candidate(filled)
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_text(path, text)
        _write_text(_seen_path(path), _sha(text))
        return filled

    def read_candidate(self, source_id: str, name: str) -> Candidate:
        """후보 읽기. 편집자가 직접 고친 파일도 고친 그대로 읽는다. 읽었으니 이 위에 써도 된다."""
        path = self.workspace.candidate_path(source_id, name)
        if not path.exists():
            _seen_path(path).unlink(missing_ok=True)  # 편집자가 지운 것을 봤으니 다시 써도 된다.
            raise ValueError(f"없는 후보예요: {name}")
        text = path.read_text(encoding="utf-8")
        candidate = _parse_candidate(text, path)
        _write_text(_seen_path(path), _sha(text))
        known = {c.name for c in self._candidates(source_id)}
        return self._fill(source_id, candidate, self._transcript(source_id), known)

    def delete_candidate(self, source_id: str, name: str) -> None:
        """후보 지우기. 편집자가 직접 고친 후보는 read_candidate로 다시 읽은 뒤 지운다."""
        path = self.workspace.candidate_path(source_id, name)
        if not path.exists():
            raise ValueError(f"없는 후보예요: {name}")
        self._guard(path, "read_candidate")
        path.unlink()
        _seen_path(path).unlink(missing_ok=True)

    def list_candidates(
        self,
        source_id: str,
        tag: str | None = None,
        item: str | None = None,
        min_score: int | None = None,
        by: str = "chat_surge",
    ) -> list[Candidate]:
        """후보 목록: 태그, 항목, 점수로 거르고 줄 세운다.

        item은 큰 갈래("웃김")나 작은 항목("웃김/수위")이다. 주면 그 점수가 있는 후보만, 안 주면 가장 높은
        큰 갈래 점수로 본다. min_score는 그 점수의 아래 끝이다. 점수가 높은 순이고, 같은 점수 안에서는
        잰 숫자 by(measures의 이름, 기본 chat_surge)가 큰 순이다. 점수가 없는 후보(까닭 모름, 맞는 항목 없음)는
        item과 min_score를 안 줄 때만 맨 뒤에 줄 순서로 온다.
        """
        if by not in MEASURES:
            raise ValueError(f"잰 숫자는 {', '.join(MEASURES)} 중 하나예요: {by}")
        lines = self._transcript(source_id)
        raw = self._candidates(source_id)
        known = {c.name for c in raw}
        found = [self._fill(source_id, c, lines, known) for c in raw]

        def score(c: Candidate) -> int | None:
            if item is None:
                return max(c.categories.values(), default=None)
            return c.scores.get(item) if "/" in item else c.categories.get(item)

        def keep(c: Candidate) -> bool:
            got = score(c)
            if tag is not None and tag not in c.tags:
                return False
            if item is None and min_score is None:
                return True
            return got is not None and (min_score is None or got >= min_score)

        found = [c for c in found if keep(c)]

        def order(c: Candidate) -> tuple[float, float, int]:
            measure = c.measures.get(by)
            got = score(c)
            return (
                -(got if got is not None else -1),
                -(measure if measure is not None else -math.inf),
                c.lines.first,
            )

        return sorted(found, key=order)

    def read_tags(self, source_id: str) -> list[TagCount]:
        """태그 목록: 이 원고와 같은 스트리머의 지난 원고에서 쓴 태그와 개수. 많이 쓴 순이다.

        태그를 붙이기 전에 보고, 있는 태그를 다시 쓴다.
        """
        here = [t for c in self._candidates(source_id) for t in c.tags]
        past: list[str] = []
        streamer = self.read_source(source_id).streamer
        folders = (self.workspace.root / "sources").glob("*")
        for folder in folders if streamer else ():
            if folder.name == source_id or not (folder / SOURCE_FILE).exists():
                continue
            if _read_json(folder / SOURCE_FILE).get("streamer") == streamer:
                past += [t for c in self._candidates(folder.name) for t in c.tags]
        counts = [TagCount(t, here.count(t), past.count(t)) for t in {*here, *past}]
        return sorted(counts, key=lambda x: (-x.here - x.past, x.tag))

    def _candidates(self, source_id: str) -> list[Candidate]:
        """원고의 후보 파일을 그대로 읽는다(런타임이 채우는 칸은 비어 있다)."""
        folder = self.workspace.candidate_path(source_id, "_").parent
        return [_parse_candidate(p.read_text(encoding="utf-8"), p) for p in folder.glob("*.md")]

    def _check_candidate(self, c: Candidate) -> list[str]:
        errors: list[str] = []
        if not c.name.strip() or "\n" in c.name or "[[" in c.name or "]]" in c.name:
            errors.append(f"이름은 비우지 말고 [[ ]] 없이 한 줄로 써 주세요: {c.name!r}")
        for t in c.tags:
            if not t.strip() or "," in t or "\n" in t:
                errors.append(f"태그는 비우지 말고 쉼표 없이 한 줄로 써 주세요: {t!r}")
        for what, value in [("맞는 항목 없음", c.no_match), ("인용", c.quote)]:
            if value is not None and (not value.strip() or "\n" in value):
                errors.append(f"{what}은 비우지 말고 한 줄로 써 주세요: {value!r}")
        if c.no_match is not None and c.scores:
            errors.append("맞는 항목 없음을 적었으면 점수를 비워 주세요")
        rubric = {f"{i.category}/{i.name}" for i in self.read_rubric()}
        for key, value in c.scores.items():
            if key not in rubric:
                errors.append(
                    f"채점 기준에 없는 항목이에요: {key}. 있는 항목은 read_rubric으로 봐요"
                )
            if type(value) is not int or not 0 <= value <= 3:
                errors.append(f"점수는 0~3이에요: {key} {value}")
        sections = _sections(c.body)
        for name in _sections(self._candidate_template()):
            if not sections.get(name, "").strip():
                errors.append(f"'## {name}' 칸이 빠졌거나 비어 있어요(못 대면 \"모름\")")
        return errors

    def _candidate_template(self) -> str:
        """후보 템플릿. 작업 폴더에 없으면 기본 파일을 넣어 준다. 편집자가 고친 것을 따른다."""
        path = self.workspace.candidate_template_path()
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_text(path, CANDIDATE_TEMPLATE)
        return path.read_text(encoding="utf-8")

    def _fill(
        self, source_id: str, c: Candidate, lines: list[TranscriptLine], known: set[str]
    ) -> Candidate:
        """런타임이 채우는 칸: 시각, 링크, 큰 갈래의 점수, 잰 숫자, 없는 연결."""
        if c.lines.last > len(lines):  # 편집자가 파일을 고쳐 줄 범위가 틀렸으면 시각을 비운다.
            start = end = link = None
            measures: dict[str, float | None] = {}
        else:
            start, end = lines[c.lines.first - 1].start, lines[c.lines.last - 1].end
            link = _time_link(self.read_source(source_id), start)
            measures = self._measures(source_id, start, end)
        categories: dict[str, int] = {}
        for key, value in c.scores.items():
            category = key.split("/", 1)[0]
            categories[category] = max(categories.get(category, value), value)
        known = known | {e.name for e in self.read_memory_index(source_id)}
        return dataclasses.replace(
            c,
            start=start,
            end=end,
            link=link,
            categories=categories,
            measures=measures,
            missing_links=sorted(_links(c.body) - known),
        )

    def _measures(self, source_id: str, start: float, end: float) -> dict[str, float | None]:
        """구간과 겹치는 30초 창의 잰 숫자(measures.jsonl)를 모은다. 점수와 합치지 않는다."""
        path = self.workspace.source_dir(source_id) / MEASURES_FILE
        if not path.exists():
            self._analysis(source_id)  # 잰 숫자 파일을 남긴다
        with open(path, encoding="utf-8") as f:
            rows = [r for r in map(json.loads, f) if r["start"] < end and r["end"] > start]

        def peak(values: list[float | None]) -> float | None:
            got = [v for v in values if v is not None]
            return max(got) if got else None

        def total(key: str) -> float | None:
            got = [r[key] for r in rows if r[key] is not None]
            return sum(got) if got else None

        return {
            "chatters": peak([r["chatters"] for r in rows]),
            "chat_surge": peak(
                [
                    None
                    if r["chatters"] is None
                    else round(r["chatters"] / max(r["chatters_usual"], 1.0), 1)
                    for r in rows
                ]
            ),
            "donations": total("donations"),
            "donation_amount": total("donation_amount"),
            "loudness": peak([r["loudness"] for r in rows]),
            "loudness_surge": peak(
                [
                    None if r["loudness"] is None else round(r["loudness"] - r["loudness_usual"], 1)
                    for r in rows
                ]
            ),
        }

    # 작업 돌리기

    def _run(self, job_id: str) -> None:
        folder = self.workspace.source_dir(job_id)
        with open(folder / JOB_LOCK, "w") as lock:
            # ponytail: fcntl이라 맥·리눅스만. 윈도우를 받으면 msvcrt.locking을 더한다.
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return  # 다른 프로세스(앞 세션의 런타임)가 돌리고 있다.
            try:
                self._steps(job_id)
            except Exception as e:
                self._save_job(Job(job_id, job_id, JobState.FAILED, error=str(e)))

    def _steps(self, job_id: str) -> None:
        folder = self.workspace.source_dir(job_id)
        source = _source(_read_json(folder / SOURCE_FILE))
        transcript = folder / TRANSCRIPT_FILE
        audio = folder / MEDIA_DIR / AUDIO_FILE
        if not transcript.exists():
            if self.extractor is None and not source.captions_as_transcript:
                raise RuntimeError("받아쓰기 엔진이 끼워져 있지 않아요")
            if not audio.exists():
                self._save_job(Job(job_id, job_id, JobState.RUNNING, "소리 뽑기"))
                fetcher = next((f for f in self.fetchers if f.can_fetch(source.location)), None)
                if fetcher is None:
                    raise RuntimeError(
                        f"원고를 가져올 수 없어요(파일이 사라졌거나 받을 수 없는 주소): "
                        f"{source.location}. 원고 파일이 그대로 있는지 확인하고 다시 넣어 주세요."
                    )
                fetched = fetcher.fetch(source, folder / MEDIA_DIR)
                # 채팅과 플랫폼 정보는 소리를 뽑기 전에 남긴다. 소리가 있으면 가져오기를 건너뛰기 때문이다.
                if fetched.chat is not None:
                    _write_text(
                        folder / CHAT_FILE,
                        "".join(
                            json.dumps(dataclasses.asdict(m), ensure_ascii=False) + "\n"
                            for m in fetched.chat
                        ),
                    )
                if (
                    fetched.platform
                ):  # 파일 원고는 알아낼 것이 없다(add_source와 같은 파일을 안 건드린다)
                    # 작업 도중 add_source가 스트리머를 바꿨을 수 있어서 지금 파일을 읽어 그 위에 더한다.
                    now = _read_json(folder / SOURCE_FILE)
                    now.update(
                        platform=fetched.platform,
                        channel=fetched.channel,
                        channel_name=fetched.channel_name,
                    )
                    # 편집자가 스트리머를 말하지 않았으면 채널에서 알아낸 이름으로 메모리를 잇는다.
                    # ponytail: 채널 이름이 바뀌면 새 메모리가 생긴다. 필요해지면 채널 id로 잇는다.
                    now["streamer"] = (
                        now.get("streamer") or fetched.streamer or fetched.channel_name
                    )
                    _write_json(folder / SOURCE_FILE, now)
                if fetched.captions:
                    _write_text(
                        folder / CAPTIONS_FILE,
                        "".join(
                            json.dumps(
                                {"start": c.start, "end": c.end, "text": c.text}, ensure_ascii=False
                            )
                            + "\n"
                            for c in fetched.captions
                        ),
                    )
                    now = _read_json(folder / SOURCE_FILE)
                    _write_json(folder / SOURCE_FILE, {**now, "captions": fetched.captions_kind})
                extract_audio(fetched.media, audio)

            captions = folder / CAPTIONS_FILE
            use_captions = source.captions_as_transcript and captions.exists()
            fallback = (
                "자막이 없어 받아쓰기 엔진으로 했어요"
                if source.captions_as_transcript and not use_captions
                else ""
            )
            last = ""

            def progress(done: float) -> None:
                nonlocal last
                step = f"받아쓰기 {done:.0%}" + (f"({fallback})" if fallback else "")
                if step != last:
                    last = step
                    self._save_job(Job(job_id, job_id, JobState.RUNNING, step))

            notes: list[str] = [fallback] if fallback else []
            if use_captions:
                kind = (
                    "사람이 올린"
                    if _read_json(folder / SOURCE_FILE).get("captions") == "manual"
                    else "자동"
                )
                notes.append(f"{kind} 자막을 받아쓰기로 썼어요")
                with open(captions, encoding="utf-8") as f:
                    lines = [
                        TranscriptLine(0, r["start"], r["end"], r["text"])
                        for r in map(json.loads, f)
                    ]
            else:
                if self.extractor is None:
                    raise RuntimeError("받아쓰기 엔진이 끼워져 있지 않아요")
                progress(0)
                hints = self._hints(job_id)
                lines = self.extractor.transcribe(audio, hints, progress, notes.append)
            part = transcript.with_name(transcript.name + ".part")
            with open(part, "w", encoding="utf-8") as f:
                for n, line in enumerate(lines, 1):
                    row = dataclasses.asdict(dataclasses.replace(line, number=n))
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            part.replace(transcript)
        else:
            notes = []
        lines = self._transcript(job_id)
        pieces = len(self._pieces(job_id))
        self._analysis(job_id)  # 잰 숫자(measures.jsonl)를 남긴다
        done = ". ".join([f"끝: 받아쓰기 {len(lines)}줄, 조각 {pieces}개", *notes])
        self._save_job(Job(job_id, job_id, JobState.DONE, done))

    def _hints(self, source_id: str) -> list[str]:
        """스트리머 메모리의 고유명사: `term`과 `person` 문서의 이름(ADR-0011).

        힌트를 껐거나 스트리머가 없는 원고면 비어 있다.
        """
        if not self.hints or MemoryPlace.STREAMER not in self._places(source_id):
            return []
        entries = self.read_memory_index(source_id, MemoryPlace.STREAMER)
        return [e.name for e in entries if e.kind in (MemoryKind.TERM, MemoryKind.PERSON)]

    def _read_job(self, job_id: str) -> Job | None:
        path = self.workspace.source_dir(job_id) / JOB_FILE
        if not path.exists():
            return None
        data = _read_json(path)
        return Job(**{**data, "state": JobState(data["state"])})

    def _save_job(self, job: Job) -> None:
        _write_json(self.workspace.source_dir(job.id) / JOB_FILE, dataclasses.asdict(job))

    # 재료 읽기

    def _transcript(self, source_id: str) -> list[TranscriptLine]:
        path = self.workspace.source_dir(source_id) / TRANSCRIPT_FILE
        if not path.exists():
            raise ValueError(f"받아쓰기가 아직 없어요. 작업 상태를 확인해 주세요: {source_id}")
        with open(path, encoding="utf-8") as f:
            return [TranscriptLine(**json.loads(row)) for row in f]

    def _pieces(self, source_id: str) -> list[list[TranscriptLine]]:
        return split_pieces(self._transcript(source_id), self.piece_tokens)

    def _piece(self, source_id: str, number: int, lines: list[TranscriptLine]) -> Piece:
        """받아쓰기 줄에 줄인 채팅과 신호 머리말을 붙인다."""
        found = self._analysis(source_id)
        first, last = lines[0].number, lines[-1].number
        return Piece(number, lines, found.condensed(first, last), found.header(first, last))

    def _analysis(self, source_id: str) -> Analysis:
        """원고 전체의 신호와 잰 숫자. 받아쓰기, 채팅, 소리 파일이 바뀌지 않으면 한 번 계산한 것을 다시 쓴다.

        다시 계산하면 잰 숫자를 원고 폴더의 measures.jsonl에 남긴다.
        """
        folder = self.workspace.source_dir(source_id)
        chat = folder / CHAT_FILE
        audio = folder / MEDIA_DIR / AUDIO_FILE
        key = tuple(
            p.stat().st_mtime_ns if p.exists() else None
            for p in (folder / TRANSCRIPT_FILE, chat, audio)
        )
        cached = self._analyses.get(source_id)
        if cached is None or cached[0] != key:
            found = Analysis(
                self._transcript(source_id),
                self.read_chat(source_id, -math.inf, math.inf),
                self.signals,
                loudness(audio) if audio.exists() else (),
            )
            _write_text(
                folder / MEASURES_FILE,
                "".join(json.dumps(row) + "\n" for row in found.measures),
            )
            cached = self._analyses[source_id] = (key, found)
        return cached[1]


MEMORY_TEMPLATES: dict[MemoryKind, str] = {
    MemoryKind.PERSON: """# person: 스트리머, 자주 나오는 사람, 팬 애칭. 누군지 알아본다.
## 누구인가
## 스트리머와 어떤 사이인가
## 같이 나오면 뭐가 웃긴가
## 받아쓰기에서 이렇게도 적힌다
""",
    MemoryKind.TERM: """# term: 그 방송에서만 쓰는 낱말, 밈. 무슨 뜻인지 알아듣는다.
## 뜻
## 어디서 생겼나
## 언제 나오면 웃긴가
## 받아쓰기에서 이렇게도 적힌다
""",
    MemoryKind.CRITERIA: """# criteria: 무엇이 하이라이트인지. 고른다.
## 무엇을 넣거나 빼나
## 왜
## 본보기가 된 장면
""",
    MemoryKind.THREAD: """# thread: 이어지는 이야기, 아직 안 풀린 복선, 내기. 앞뒤를 잇는다.
## 무슨 이야기인가
## 지금 어디까지 왔나
## 아직 안 풀린 것
""",
}
"""메모리 문서 종류마다 기본 템플릿. `## ` 줄이 칸이고, 작업 폴더에 넣어 준 뒤에는 편집자가 고친 파일을 따른다."""

CANDIDATE_TEMPLATE = """# 후보: 이 구간을 정리에 넣자는 제안. 칸을 다 채우고, 못 대면 "모름"이라고 적는다.
## 무슨 일
## 왜 재미있나
## 근거
## 앞뒤
"""
"""후보의 기본 템플릿(ADR-0012). `## ` 줄이 칸이고, 작업 폴더에 넣어 준 뒤에는 편집자가 고친 파일을 따른다.

칸마다 적는 것: 무슨 일(있는 그대로 한두 문장), 왜 재미있나(까닭과 그 까닭이 되는 메모리 문서 `[[이름]]`),
근거(채팅, 후원, 소리, 스트리머가 짚음, 편집자 기준), 앞뒤(같이 봐야 하는 곳: 복선, 다른 후보).
"""

RUBRIC: dict[str, dict[str, tuple[str, tuple[str, str, str, str]]]] = {
    "웃김": {
        "리액션·귀여움": (
            "무언가에 크게 반응하거나 귀엽게 구는 모습 자체가 웃긴 장면",
            (
                "이 면이 없다.",
                "반응이 조금 있지만 앞뒤를 같이 봐야 웃긴다.",
                "반응만으로 따로 잘라도 웃기거나 귀엽다.",
                "이 방송에서 손꼽히는 반응이다. 채팅이 확 몰린다.",
            ),
        ),
        "밈·유행어·콜백": (
            "그 채널에서 쌓인 말이나 앞에 나온 말을 다시 꺼내 웃기는 장면",
            (
                "이 면이 없다.",
                "익숙한 말이 나오지만 모르면 안 웃길 수 있다.",
                "밈을 모르는 사람도 웃을 만큼 맥락이 드러난다.",
                "새 밈이 태어나거나 오래된 밈이 터지는 순간이다.",
            ),
        ),
        "상황극·연기·성대모사": (
            "역할을 맡아 연기하거나 누군가를 흉내 내고 노래를 개사·랩하는 장면",
            (
                "이 면이 없다.",
                "잠깐 흉내를 내지만 짧고 가볍다.",
                "연기나 흉내가 이어져 따로 잘라도 웃긴다.",
                "완성도가 높아 다시 돌려 볼 만하다.",
            ),
        ),
        "수위": (
            "아슬아슬하거나 선을 넘는 말과 행동이 웃긴 장면",
            (
                "이 면이 없다.",
                "살짝 아슬아슬한 말이 지나간다.",
                "선을 넘는 말이나 행동이 분명하고 웃음이 된다.",
                "이 방송에서 손꼽히게 아슬아슬하고 채팅이 터진다.",
            ),
        ),
        "놀림·혼나기": (
            "누군가를 놀리거나 혼나는 모습, 말싸움에서 이기는 장면",
            (
                "이 면이 없다.",
                "가볍게 놀리거나 한마디 듣는다.",
                "놀림이나 혼나는 흐름이 이어져 따로 잘라도 웃기다.",
                "말싸움을 압도하거나 여럿이 몰아가 장면이 손꼽힌다.",
            ),
        ),
    },
    "사건": {
        "게임 명장면·대참사": (
            "게임에서 잘하거나 극적으로 이기는 장면, 크게 망하거나 어이없이 지는 장면",
            (
                "이 면이 없다.",
                "게임에서 작은 일이 있었지만 평범하다.",
                "잘하거나 망한 순간이 분명해 따로 잘라도 된다.",
                "이 방송에서 손꼽히는 플레이나 참사다.",
            ),
        ),
        "공지·발표·모집": (
            "앞으로의 계획, 모집, 데뷔, 방종 같은 소식을 알리는 장면",
            (
                "이 면이 없다.",
                "소식을 지나가듯 말한다.",
                "소식이 분명하게 전해져 따로 잘라도 된다.",
                "큰 소식이라 시청자 반응이 크게 터진다.",
            ),
        ),
        "폭로·논란·사과": (
            "유출, 고소, 사과, 회사 얘기처럼 방송 밖에서도 말이 될 만한 일을 다루는 장면",
            (
                "이 면이 없다.",
                "논란이나 회사 얘기가 살짝 비친다.",
                "일의 내용과 입장이 분명해 따로 잘라도 된다.",
                "큰 논란이거나 사과라 이 방송의 핵심이다.",
            ),
        ),
        "방송 사고·버그": (
            "마이크, 화면, 알람 같은 방송 자체가 꼬이는 장면",
            (
                "이 면이 없다.",
                "작은 문제가 생겼다가 바로 고쳐진다.",
                "사고가 분명해 따로 잘라도 된다.",
                "방송이 크게 꼬여 이 방송에서 손꼽힌다.",
            ),
        ),
    },
    "케미": {
        "합방 티키타카": (
            "같이 하는 사람과 말을 주고받는 재미가 있는 장면",
            (
                "이 면이 없다.",
                "주고받지만 평범한 대화다.",
                "주고받는 호흡이 좋아 따로 잘라도 된다.",
                "둘의 관계가 드러나 이 방송에서 손꼽힌다.",
            ),
        ),
        "같이 보기·반응": (
            "영상이나 무대를 같이 보며 시청자나 출연자와 반응을 나누는 장면",
            (
                "이 면이 없다.",
                "같이 보지만 반응이 평범하다.",
                "반응과 대화가 살아 있어 따로 잘라도 된다.",
                "함께 보는 즐거움이 크게 느껴져 손꼽힌다.",
            ),
        ),
    },
    "이야기": {
        "썰·경험담": (
            "겪은 일이나 사연을 풀어 들려주는 장면",
            (
                "이 면이 없다.",
                "이야기가 조각으로만 나온다.",
                "이야기에 시작과 끝이 있어 따로 잘라도 된다.",
                "이야기가 잘 풀려 이 방송에서 손꼽힌다.",
            ),
        ),
        "노래·감동": (
            "노래나 공연, 진심 어린 말로 보는 사람이 뭉클해지는 장면",
            (
                "이 면이 없다.",
                "노래나 진심이 잠깐 나온다.",
                "한 곡이나 한 번의 이야기가 이어져 따로 잘라도 된다.",
                "보는 사람이 크게 뭉클해져 손꼽힌다.",
            ),
        ),
    },
}
"""기본 채점 기준: 큰 갈래 넷과 작은 항목. 항목마다 (뜻, 0~3 단계의 문장 넷). 실제 클립을 묶어 만들었다(#55, docs/bench/rubric.md)."""

MEASURES = (
    "chatters",
    "chat_surge",
    "donations",
    "donation_amount",
    "loudness",
    "loudness_surge",
)
"""후보에 붙이는 잰 숫자의 이름(`Candidate.measures`)."""


def _rubric_text(name: str, meaning: str, levels: tuple[str, str, str, str]) -> str:
    return f"# {name}\n\n{meaning}.\n\n" + "".join(
        f"## {i}\n{text}\n" for i, text in enumerate(levels)
    )


# 후보 파일의 모양. 편집자가 직접 고쳐도 읽을 수 있게 단순하게 둔다. time과 link는 보여 주려고만 적는다.
#
# ---
# name: <이름>
# lines: 12~15
# time: 0:01:02~0:01:30
# link: <주소>                    (플랫폼 주소일 때)
# tags: 벌칙, 마크                (있을 때)
# scores: 웃김/수위=2, 사건/사고=1  (있을 때)
# no_match: <맞는 항목 없음의 말>  (있을 때)
# quote: <인용>                   (있을 때)
# ---
#
# <템플릿의 칸>


def _render_candidate(c: Candidate) -> str:
    head = [f"name: {c.name}", f"lines: {c.lines.first}~{c.lines.last}"]
    if c.start is not None and c.end is not None:
        head.append(f"time: {_clock(c.start)}~{_clock(math.ceil(c.end))}")
    if c.link:
        head.append(f"link: {c.link}")
    if c.tags:
        head.append("tags: " + ", ".join(c.tags))
    if c.scores:
        head.append("scores: " + ", ".join(f"{k}={v}" for k, v in c.scores.items()))
    if c.no_match is not None:
        head.append(f"no_match: {c.no_match}")
    if c.quote is not None:
        head.append(f"quote: {c.quote}")
    return "---\n" + "\n".join(head) + "\n---\n\n" + c.body.strip("\n") + "\n"


def _parse_candidate(text: str, path: Path) -> Candidate:
    lines = text.split("\n")
    try:
        end = lines.index("---", 1) if lines[0] == "---" else -1
        head = dict(line.split(": ", 1) for line in lines[1:end] if line.strip())
        first, last = head["lines"].split("~")
        scores: dict[str, int] = {}
        for pair in filter(None, map(str.strip, head.get("scores", "").split(","))):
            key, value = pair.rsplit("=", 1)
            scores[key.strip()] = int(value)
        return Candidate(
            name=head["name"],
            lines=LineRange(int(first), int(last)),
            body="\n".join(lines[end + 1 :]).strip("\n"),
            tags=[t.strip() for t in head.get("tags", "").split(",") if t.strip()],
            scores=scores,
            no_match=head.get("no_match"),
            quote=head.get("quote"),
        )
    except (ValueError, KeyError) as e:
        raise ValueError(
            f"후보 파일의 머리(name, lines, tags, scores)를 읽을 수 없어요: {path}"
        ) from e


_LINK = re.compile(r"\[\[([^\[\]\n]+)\]\]")


def _links(body: str) -> set[str]:
    return {m.strip() for m in _LINK.findall(body)}


def _sections(text: str) -> dict[str, str]:
    """`## 칸 이름` 아래 글을 칸마다 모은다."""
    out: dict[str, str] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            out[current] = ""
        elif current is not None:
            out[current] += line + "\n"
    return out


def _render_memory(doc: MemoryDoc) -> str:
    head = [f"name: {doc.name}", f"kind: {doc.kind}", f"description: {doc.description}"]
    if doc.source:
        head.append(f"source: {doc.source}")
    return "---\n" + "\n".join(head) + "\n---\n\n" + doc.body.strip("\n") + "\n"


def _parse_memory(text: str, path: Path) -> MemoryDoc:
    lines = text.split("\n")
    try:
        end = lines.index("---", 1) if lines[0] == "---" else -1
        head = dict(line.split(": ", 1) for line in lines[1:end] if line.strip())
        return MemoryDoc(
            name=head["name"],
            kind=MemoryKind(head["kind"]),
            description=head["description"],
            body="\n".join(lines[end + 1 :]).strip("\n"),
            source=head.get("source"),
        )
    except (ValueError, KeyError) as e:
        raise ValueError(
            f"메모리 문서의 머리(name, kind, description)를 읽을 수 없어요: {path}"
        ) from e


def _seen_path(path: Path) -> Path:
    return path.with_name(path.name + ".seen")


def _check_span(lines: list[TranscriptLine], span: LineRange, quote: str | None) -> list[str]:
    """줄 범위가 받아쓰기에 있고 인용이 그 범위의 원문에 있는지(ADR-0007). 틀린 것을 말로 돌려준다."""
    if span.last > len(lines):
        return [f"줄은 1~{len(lines)}번까지 있어요({_span(span)})"]
    picked = "".join(x.text for x in lines[span.first - 1 : span.last])
    if quote is None or _squash(quote) in _squash(picked):
        return []
    found = [str(x.number) for x in lines if _squash(quote) in _squash(x.text)]
    hint = f" 그 말은 줄 {', '.join(found)}에 있어요." if found else ""
    return [f"인용이 {_span(span)} 원문에 없어요: {quote}.{hint}"]


def _squash(text: str) -> str:
    """띄어쓰기를 지운다. 받아쓰기의 띄어쓰기는 믿을 수 없어서 맞춰 볼 때 무시한다."""
    return "".join(text.split())


def _span(lines: LineRange) -> str:
    return f"줄 {lines.first}~{lines.last}"


# 플랫폼 다시보기 주소에서 시각을 넣는 쿼리 이름.
# ponytail: 이름은 손으로 적었다. 실제 주소로 확인하는 것은 플랫폼 원고를 가져오는 #8에서.
_TIME_PARAMS = {
    "chzzk.naver.com": "currentTime",
    "vod.sooplive.com": "change_second",
    "vod.afreecatv.com": "change_second",
}


def _time_link(source: Source, start: float) -> str | None:
    """원고의 그 시각으로 가는 링크. 플랫폼 주소가 아니면 None."""
    if source.kind is not SourceKind.URL:
        return None
    url = urlsplit(source.location)
    param = _TIME_PARAMS.get(url.hostname or "")
    if param is None:
        return None
    query = [(k, v) for k, v in parse_qsl(url.query) if k != param]
    query.append((param, str(int(start))))
    return urlunsplit(url._replace(query=urlencode(query)))


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def _seconds(clock: str) -> float:
    h, m, s = clock.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


# 정리 파일의 모양. 편집자가 직접 고쳐도 읽을 수 있게 단순하게 둔다.
#
# # 정리
#
# ## 주제: <주제>
#
# - 0:01:02~0:01:30 <한 줄 설명>
#   - 줄: 12~15
#   - 고른 이유: <이유>
#   - 인용: <인용>            (있을 때)
#   - 링크: <주소>            (플랫폼 주소일 때)
#   - 최종 편집에 씀          (썼을 때)
#
# ## 번외
_DIGEST_TITLE = "# 정리"
_TOPIC = "## 주제: "
_EXTRAS = "## 번외"


def _render_digest(digest: Digest) -> str:
    out = [_DIGEST_TITLE, ""]

    def section(heading: str, highlights: list[Highlight]) -> None:
        out.extend([heading, ""])
        for h in highlights:
            assert h.start is not None and h.end is not None
            out.append(f"- {_clock(h.start)}~{_clock(math.ceil(h.end))} {h.description}")
            out.append(f"  - 줄: {h.lines.first}~{h.lines.last}")
            out.append(f"  - 고른 이유: {h.reason}")
            if h.quote is not None:
                out.append(f"  - 인용: {h.quote}")
            if h.link is not None:
                out.append(f"  - 링크: {h.link}")
            if h.used:
                out.append("  - 최종 편집에 씀")
        if highlights:
            out.append("")

    for topic in digest.topics:
        section(_TOPIC + topic.title, topic.highlights)
    section(_EXTRAS, digest.extras)
    return "\n".join(out).rstrip() + "\n"


def _parse_digest(text: str) -> Digest:
    sections: list[tuple[str | None, list[dict[str, Any]]]] = []  # None이면 번외
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        current = sections[-1][1] if sections else None
        if not line.strip() or line == _DIGEST_TITLE:
            continue
        if line.startswith(_TOPIC) and line[len(_TOPIC) :].strip():
            sections.append((line[len(_TOPIC) :].strip(), []))
        elif line == _EXTRAS:
            sections.append((None, []))
        elif (m := re.fullmatch(r"- (\d+:\d\d:\d\d)~(\d+:\d\d:\d\d) (.+)", line)) and (
            current is not None
        ):
            current.append({"description": m[3], "start": _seconds(m[1]), "end": _seconds(m[2])})
        elif (m := re.fullmatch(r"  - 줄: (\d+)~(\d+)", line)) and current:
            current[-1]["lines"] = (int(m[1]), int(m[2]))
        elif (m := re.fullmatch(r"  - (고른 이유|인용|링크): (.+)", line)) and current:
            key = {"고른 이유": "reason", "인용": "quote", "링크": "link"}[m[1]]
            current[-1][key] = m[2]
        elif line == "  - 최종 편집에 씀" and current:
            current[-1]["used"] = True
        else:
            raise ValueError(f"정리 파일 {n}번째 줄을 읽지 못했어요: {raw}")

    def build(row: dict[str, Any]) -> Highlight:
        for key, name in [("lines", "줄"), ("reason", "고른 이유")]:
            if key not in row:
                raise ValueError(f"정리 파일의 하이라이트 '{row['description']}'에 {name}이 없어요")
        try:
            lines = LineRange(*row.pop("lines"))
        except ValueError as e:
            raise ValueError(f"정리 파일의 하이라이트 '{row['description']}': {e}") from None
        return Highlight(lines=lines, **row)

    topics = [Topic(title, [build(r) for r in rows]) for title, rows in sections if title]
    extras = [build(r) for title, rows in sections if title is None for r in rows]
    return Digest(topics, extras)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _source(data: dict[str, Any]) -> Source:
    kwargs: dict[str, Any] = {**data, "kind": SourceKind(data["kind"])}
    return Source(**kwargs)


def _write_text(path: Path, text: str) -> None:
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: object) -> None:
    # 다 쓴 뒤 바꿔 끼워서, 다른 쪽이 반쯤 쓴 파일을 읽지 않게 한다.
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
