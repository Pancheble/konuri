"""런타임의 공개 인터페이스. MCP 도구는 이것을 그대로 내보낸다(PRD "런타임의 공개 인터페이스").

런타임은 모델을 부르지 않는다(ADR-0001). 아직 만들지 않은 동작은 NotYetImplemented를 낸다.
"""

import contextlib
import dataclasses
import fcntl
import glob
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
import wave
from datetime import UTC, datetime
from itertools import takewhile
from collections.abc import Callable, Collection, Generator, Iterable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from konuri.contract import (
    CONTRACT_VERSION,
    Candidate,
    Capture,
    ChatMessage,
    Claim,
    CondensedChat,
    Filtered,
    FilteredFile,
    Job,
    JobState,
    LineRange,
    PastClip,
    PastClips,
    Piece,
    Progress,
    QueryResult,
    RawFile,
    Reading,
    SearchResult,
    Source,
    SourceKind,
    MemoryDoc,
    MemoryEntry,
    MemoryKind,
    MemoryPlace,
    SummaryNode,
    TranscriptLine,
)
from konuri.contract.plugins import (
    ClipSource,
    LocatedVideo,
    Looked,
    MaterialExtractor,
    ReferenceSource,
    SourceFetcher,
    SourceLooker,
    VideoLocator,
)
from konuri.contract.workspace import (
    AUDIO_FILE,
    CAPTIONS_FILE,
    CAPTURES_DIR,
    CHAT_FILE,
    CLIPS_FILE,
    COMMENTS_FILE,
    FILTERS_DIR,
    JOB_FILE,
    JOB_LOCK,
    ABOUT_FILE,
    HISTORY_SUFFIX,
    LAST_NUMBER_FILE,
    MEASURES_FILE,
    MEDIA_DIR,
    MEMORY_DIR,
    PAGES_DIR,
    PAST_CLIPS_FILE,
    RAW_FILE,
    SOURCE_FILE,
    TRANSCRIPT_FILE,
    TRANSCRIPT_PARTIAL,
    TRASH_DIR,
    WRITE_LOCK,
    Workspace,
    file_name,
    source_id,
)
from konuri.materials import extract_audio
from konuri.materials.capture import montage, scene_changes, write_png
from konuri.materials.signals import LAG, NEARBY, SIGNALS, Analysis, loudness, split_pieces
from konuri.runtime.query import query

NOT_A_REPLAY = (
    "치지직과 숲의 다시보기 링크만 넣을 수 있어요. 다른 곳에서는 chat과 후원을 가져올 수 없어요."
)
"""받지 않는 것을 넣었을 때의 까닭(ADR-0027). 웹과 MCP가 같은 글을 보여 준다."""
PIECE_TOKENS = 8000
"""조각 하나에 넣는 받아쓰기 토큰 수의 기본값."""
CAPTURE_LIMIT = 12
"""한 번에 돌려주는 화면 캡처 장수의 기본값."""
QUERY_LIMIT = 200
"""재료에 묻는 SQL이 한 번에 돌려주는 줄 수의 기본값."""
PAST_CLIPS = (50, 50)
"""그 스트리머의 지난 클립을 읽은 적이 없을 때 받는 지난 클립 수의 기본값: (인기순, 최근순)."""
READY_MARGIN = NEARBY
"""받아쓰는 동안 조각이 준비됐다고 치려면 받아쓰기가 조각 끝에서 이만큼(초) 더 가 있어야 한다.

조각 머리말의 신호 가운데 받아쓰기 끝자락을 넘어 이어지는 것(채팅이 몰린 줄 범위, 길게 말한 구간)이
받아쓰기가 끝난 뒤와 같게 적히도록 둔 여유다(2026-12-12 주인 결정, #77).
"""
PIECE_WAIT = 300.0
"""read_piece가 준비되지 않은 조각을 기다리는 가장 긴 시간(초). 넘으면 다시 부르라고 알려 준다."""


class PageChanged(ValueError):
    """화면이 마지막으로 본 뒤에 page가 다른 곳에서 바뀌었다. 덮어쓰지 않는다. md는 지금의 글이고, 없어졌으면 None이다."""

    def __init__(self, md: str | None, v: str) -> None:
        super().__init__(
            "이 page가 다른 곳에서 바뀌었어요"
            if md is not None
            else "이 page가 다른 곳에서 없어졌어요"
        )
        self.md, self.v = md, v


class CandidateChanged(ValueError):
    """후보의 칸이 마지막으로 본 것과 다르다. 아무것도 바꾸지 않았다."""


class _ClipsFetch(threading.Thread):
    """지난 클립을 받는 스레드. 작업 상태는 쓰지 않고(받아쓰기 진행률을 덮지 않는다) 결과만 남긴다."""

    def __init__(self, fetch: Callable[[], str]) -> None:
        super().__init__(name="past-clips", daemon=True)
        self._fetch = fetch
        self.note = ""
        self.error: BaseException | None = None

    def run(self) -> None:
        try:
            self.note = self._fetch()
        except BaseException as e:
            self.error = e


def hint_words(entries: Iterable[MemoryEntry]) -> list[str]:
    """받아쓰기 엔진에 줄 낱말: `term`과 `person` 문서 이름에서 붙임표 앞만(ADR-0011, #72).

    문서 이름은 `이름-설명` 꼴이라, 통째로 주면 받아쓰기가 붙임표와 쉼표를 따라 한다.
    """
    words = (
        e.name.split("-")[0] for e in entries if e.kind in (MemoryKind.TERM, MemoryKind.PERSON)
    )
    return list(dict.fromkeys(w for w in words if w))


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
        past_clips: tuple[int, int] = PAST_CLIPS,
    ) -> None:
        """signals: 조각 머리말에 붙일 신호(`konuri.materials.signals.SIGNALS`에서 고른다).

        hints: 스트리머 메모리의 고유명사(`term`, `person` 이름)를 받아쓰기 엔진에 힌트로 준다. 재 보니 없는 말을 지어내서 기본은 끈다(ADR-0008).

        past_clips: 그 스트리머의 지난 클립을 읽은 적이 없을 때 받는 지난 클립 수(인기순, 최근순).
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
        self.past_clips = past_clips
        self._analyses: dict[str, tuple[tuple[int | None, ...], Analysis]] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._clips: dict[str, _ClipsFetch] = {}
        self._loud: dict[Path, tuple[int, list[float]]] = {}
        for kind in MemoryKind:  # 편집자가 고칠 수 있게 기본 템플릿을 미리 넣어 둔다.
            self._template(kind)
        self._candidate_template()

    # 원고와 작업

    def accepts(self, location: str) -> bool:
        """넣을 수 있는 source인지. 전에 넣은 영상 파일과 유튜브를 웹의 목록에서 뺄 때도 이것으로 가른다(ADR-0027)."""
        return any(f.can_fetch(location) for f in self.fetchers)

    def look(self, location: str) -> Looked:
        """넣기 전에 살펴보기: 제목, 길이, 채널. 작업 폴더에 아무것도 쓰지 않고 내려받지 않는다.

        넣을 수 없으면(다시보기 링크가 아닌 것, 없는 영상, 로그인해야 하는 영상) 까닭을 담은 ValueError.
        """
        for f in self.fetchers:
            if f.can_fetch(location) and isinstance(f, SourceLooker):
                try:
                    return f.look(location)
                except Exception as e:
                    raise ValueError(str(e)) from e
        raise ValueError(NOT_A_REPLAY)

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
        # 위의 글은 찾는 agent가 읽는 도구의 설명이라, 파일과 captions를 받지 않게 된 뒤에도 그대로 둔다(ADR-0027).
        location = location.strip()
        if not self.accepts(location):
            raise ValueError(NOT_A_REPLAY)
        source = Source(
            source_id(location),
            SourceKind.URL,
            location,
            streamer,
            captions_as_transcript=bool(captions_as_transcript),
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
        self._write_source(source.id, dataclasses.asdict(source))
        job = self._read_job(source.id)
        if job is None or job.state is JobState.FAILED:
            self._save_job(Job(source.id, source.id, JobState.QUEUED, "기다리는 중"))
        return self.job_status(source.id)

    def job_status(self, job_id: str) -> Job:
        """작업 상태 보기: 지금 단계와 진행 정도. 끝나면 줄 수와 조각 수를 알려 준다.

        받아쓰는 동안에도 앞 조각부터 읽을 수 있다. pieces_ready가 지금 읽을 수 있는 조각(1번부터 그 번호까지)이고,
        pieces는 받아쓰기가 끝나야 정해지는 조각 수다(None이면 아직 받아쓰는 중).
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
        now = self._lines_now(job_id)
        if now is None:
            return job
        lines, final = now
        ready = self._ready(lines, final)
        return dataclasses.replace(job, pieces_ready=ready, pieces=ready if final else None)

    # 재료

    def read_piece(self, source_id: str, number: int) -> Piece:
        """조각 읽기(순서대로). number는 1부터 센다.

        받아쓰는 동안에도 준비된 조각(job_status의 pieces_ready까지)은 읽는다. 아직 준비되지 않은 조각이면
        준비될 때까지 기다렸다가 준다. 몇 분 넘게 걸리면 지금 어디까지 준비됐는지 알려 주니 다시 부른다.
        """
        deadline = time.monotonic() + PIECE_WAIT
        while True:
            job = self.job_status(source_id)
            if job.pieces is not None or number <= job.pieces_ready:
                break
            self._wait_piece(job, f"{number}번 조각", deadline)
        pieces = self._pieces(source_id)
        if not 1 <= number <= len(pieces):
            raise ValueError(f"조각은 1~{len(pieces)}번까지 있어요: {number}")
        return self._piece(source_id, number, pieces[number - 1])

    def _wait_piece(self, job: Job, what: str, deadline: float) -> None:
        """준비되지 않은 조각을 1초 기다린다. 기다려도 안 되는 때(실패, 받아쓰기 전, 너무 오래)는 까닭을 알린다."""
        if job.state is JobState.FAILED:
            raise ValueError(f"작업이 실패해서 {what}을 읽을 수 없어요: {job.error}")
        if self._lines_now(job.source_id) is None:
            # 소리를 뽑는 동안 기다리면 그 사이에 할 준비(지난 클립, 메모리)가 밀린다.
            raise ValueError(
                f"아직 받아쓰기를 시작하지 않았어요(지금: {job.step}). "
                "지난 클립과 메모리를 읽는 준비를 먼저 하고 다시 불러 주세요."
            )
        if time.monotonic() >= deadline:
            raise ValueError(
                f"{what}은 아직 받아쓰는 중이에요. 지금 {job.pieces_ready}번까지 준비됐어요"
                f"({job.step}). 잠시 뒤 다시 불러 주세요."
            )
        time.sleep(1)

    def claim_piece(self, source_id: str, reader: str = "", number: int | None = None) -> Claim:
        """조각 맡기: 여러 에이전트가 나눠 읽을 때, 준비됐고 아직 아무도 맡지 않은 가장 앞 조각을 맡아서 받는다.

        한 조각은 한 번만 내준다. 그래서 여럿이 같이 불러도 같은 조각을 둘이 받지 않고, 빠지는 조각도 없다.
        맡은 조각은 요약 마디를 써야 읽은 것이 된다(read_progress의 reading에 있다가 빠진다).
        맡을 조각이 없으면 piece가 None이다(남은 조각을 다 맡았거나 읽었다). 받아쓰는 중이라 다음 조각이 아직
        준비되지 않았으면 준비될 때까지 기다렸다가 준다. 몇 분 넘게 걸리면 알려 주니 다시 부른다.
        reader는 맡은 에이전트의 이름이다(누가 맡았는지 read_progress에 나온다. 안 줘도 된다).
        number는 읽다 끊긴 조각(read_progress의 reading)을 다시 맡을 때만 준다. 그 조각을 넘겨받는다.
        돌려준 candidates는 그 조각에 이미 적혀 있는 후보이니 같은 장면을 또 쓰지 않는다.
        """
        reader = _reader(reader)
        deadline = time.monotonic() + PIECE_WAIT
        while True:
            job = self.job_status(source_id)
            if self._lines_now(source_id) is None:  # 받아쓰기 전이면 _wait_piece가 안내한다
                self._wait_piece(job, "다음 조각", deadline)
            got = self._claim(source_id, reader, number, job.pieces_ready)
            if got is not None:
                break
            if job.pieces is not None:
                return Claim(None)
            self._wait_piece(job, "다음 조각" if number is None else f"{number}번 조각", deadline)
        lines = self._pieces(source_id)[got - 1]
        first, last = lines[0].number, lines[-1].number
        written = sorted(
            c.name
            for c in self._candidates(source_id)
            if c.lines.first <= last and c.lines.last >= first
        )
        return Claim(self._piece(source_id, got, lines), written)

    def _claim(self, source_id: str, reader: str, number: int | None, ready: int) -> int | None:
        """준비된 조각(1~ready번) 가운데 하나를 맡는다. 맡을 것이 없으면 None."""
        done = self._read_pieces(source_id)
        if number is not None:
            if number < 1 or number in done:
                raise ValueError(f"{number}번 조각은 맡을 수 없어요(없는 번호이거나 이미 읽었어요)")
            if number > ready:
                return None
            path = self.workspace.claim_path(source_id, number)
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_text(path, reader)  # 읽다 끊긴 조각을 넘겨받는다
            return number
        for n in range(1, ready + 1):
            path = self.workspace.claim_path(source_id, n)
            if n in done or path.exists():
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                # 없을 때만 만든다. 스레드든 다른 프로세스든 한 쪽만 성공한다.
                with open(path, "x", encoding="utf-8") as f:
                    f.write(reader)
            except FileExistsError:
                continue
            return n
        return None

    def _claims(self, source_id: str) -> dict[int, str]:
        """맡은 조각과 맡은 에이전트의 이름."""
        folder = self.workspace.claim_path(source_id, 0).parent
        return {
            int(p.name): p.read_text(encoding="utf-8") for p in folder.glob("*") if p.name.isdigit()
        }

    def _covered(self, source_id: str) -> set[int]:
        """맨 아래 요약 마디(자식이 없는 마디)가 덮은 줄 번호."""
        folder = self.workspace.node_path(source_id, "_").parent
        covered: set[int] = set()
        for p in folder.glob("*.json"):
            node = self.read_node(source_id, p.stem)
            if not node.children:
                covered.update(range(node.lines.first, node.lines.last + 1))
        return covered

    def _read_pieces(self, source_id: str) -> set[int]:
        """다 읽은 조각의 번호: 맨 아래 요약 마디가 그 줄을 다 덮은 조각."""
        covered = self._covered(source_id)
        return {
            n
            for n, p in enumerate(self._pieces(source_id), 1)
            if all(x.number in covered for x in p)
        }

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
        - chat: time(재생 시각), author(올린 사람을 가르는 값), text(글), amount(후원 크기. 후원이 아니면
          NULL이라 후원은 amount IS NOT NULL로 가른다. 치지직은 원, 숲은 별풍선 개수)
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
        video = self.locate_video(source_id, start)
        # 영상은 내려받지 않고 그 구간만 읽는다. 영상의 0초가 원고의 offset초라서 시각을 되돌린다.
        offset = video.offset
        shots = scene_changes(video.media, start - offset, end - offset, self.capture_limit)
        if not shots:
            raise ValueError(f"그 장면({start:.0f}~{end:.0f}초)에서 화면을 뽑지 못했어요")
        times = [round(t + offset, 1) for t, _ in shots]
        write_png(image, montage([m for _, m in shots]))
        _write_json(info, times)
        return Capture(image, times)

    def locate_video(self, source_id: str, start: float) -> LocatedVideo:
        """source의 start초가 든 영상의 자리(서명된 주소). 내려받지 않는다.

        주소는 하루쯤 뒤에 만료되니 적어 두지 않는다. 찾지 못하면 까닭을 담은 ValueError.
        """
        source = self.read_source(source_id)
        locator = next(
            (
                f
                for f in self.fetchers
                if f.can_fetch(source.location) and isinstance(f, VideoLocator)
            ),
            None,
        )
        if locator is None:
            raise ValueError("이 주소는 영상을 찾을 수 없어서 화면 캡처가 없어요.")
        try:
            return locator.locate_video(source, start)
        except Exception as e:
            raise ValueError(str(e)) from e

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

    def mark_used(
        self,
        source_id: str,
        used: list[str] | None = None,
        dropped: list[str] | None = None,
        unmarked: list[str] | None = None,
        by: str = "agent",
    ) -> None:
        """편집자의 판정 남기기: 최종 편집에 쓴 후보(used)와 뺀 후보(dropped)의 이름. unmarked는 표시를 지운다.

        후보 파일에 남는다(raw에도 들어간다). 판정이 달라진 것은 누가(by) 바꿨는지와 함께 바뀐 기록에 남는다.
        까닭은 여기 적지 않는다. 편집자 메모리에 criteria 문서로 적는다.
        """
        marks = {
            name: mark
            for names, mark in [(used, True), (dropped, False), (unmarked, None)]
            for name in names or []
        }
        _check_by(by)
        with self._candidates_locked(source_id):
            self._mark_used(source_id, marks, by)

    def _mark_used(self, source_id: str, marks: dict[str, bool | None], by: str) -> None:
        """mark_used의 안쪽. candidate 폴더의 잠금을 잡고 부른다."""
        found = {c.name: c for c in self._candidates(source_id)}
        missing = sorted(set(marks) - set(found))
        if missing:
            raise ValueError(f"없는 후보예요: {', '.join(missing)}. list_candidates로 이름을 봐요")
        for name, mark in marks.items():
            self._save_candidate(source_id, dataclasses.replace(found[name], used=mark), False)
        changed = [(n, m) for n, m in marks.items() if found[n].used is not m]
        if changed:
            with self._comments_locked(source_id) as entries:
                entries.extend(_entry(name, by, used=mark) for name, mark in changed)

    def swap_candidates(
        self,
        source_id: str,
        was: dict[str, dict[str, Any]],
        to: dict[str, dict[str, Any]],
        by: str = "agent",
    ) -> None:
        """후보의 칸이 was 그대로일 때만 to로 바꾼다. 채팅에서 고치기와 되돌리기가 쓴다.

        둘 다 {후보 이름: {칸: 값}}이고, 칸은 title, used, unsure, sifted나 본문의 칸("## 왜 재미있나")이다.
        이미 to인 칸은 그대로 둔다(바꾸다 꺼진 것을 마저 하거나 되돌릴 수 있다). 하나라도 was도 to도 아니면 아무것도
        바꾸지 않고 CandidateChanged를 낸다. 적지 않은 칸은 보지도 바꾸지도 않는다.
        """
        _check_by(by)
        with self._candidates_locked(source_id):
            found = {c.name: c for c in self._candidates(source_id)}
            new: list[Candidate] = []
            for name, fields in to.items():
                if name not in found:
                    raise CandidateChanged(f"없는 후보예요: {name}")
                c = found[name]
                for key, value in fields.items():
                    if (now := candidate_field(c, key)) == value:
                        continue
                    if now != was[name][key]:
                        raise CandidateChanged(f"그사이 바뀌었어요: {name}의 {key}")
                    if key.startswith("## "):
                        c = dataclasses.replace(c, body=_with_section(c.body, key, value))
                    elif key != "used":  # 판정은 기록과 함께 아래에서 바꾼다
                        c = dataclasses.replace(c, **{key: value})
                new.append(c)
            for c in new:
                old = found[c.name]
                if c.body != old.body:
                    # editor가 시켜서 고친 글이다. 읽은 표시를 고치지 않아, 직접 고친 글처럼 찾는 agent가 덮지 못한다
                    path = self.workspace.candidate_path(source_id, c.name)
                    text = _render_candidate(self._filled(source_id, c)[0], _kept_head(path))
                    _write_text(path, text)
                elif c != old:
                    self._save_candidate(source_id, c, False)
            marks = {name: fields["used"] for name, fields in to.items() if "used" in fields}
            if marks:
                self._mark_used(source_id, marks, by)

    def read_comments(self, source_id: str) -> list[dict[str, Any]]:
        """source와 그 candidate들의 comment와 바뀐 기록 전부, 시간 순.

        on은 candidate 이름이고 None이면 source에 단 것이다. comment에는 md(마크다운)가 있고 고쳤으면 edited가 있다.
        바뀐 기록에는 md 대신 used(mark_used가 남긴 값)가 있다. by는 "editor"나 "agent"다.
        """
        self.read_source(source_id)
        return _read_comments(self.workspace.source_dir(source_id) / COMMENTS_FILE)

    def add_comment(
        self, source_id: str, name: str | None, md: str, by: str = "agent"
    ) -> dict[str, Any]:
        """candidate(name)나 source(name이 None)에 comment 달기."""
        _check_by(by)
        _check_comment(md)
        self.read_source(source_id)
        if name is not None and not self.workspace.candidate_path(source_id, name).is_file():
            raise ValueError(f"없는 후보예요: {name}")
        with self._comments_locked(source_id) as entries:
            entries.append(entry := _entry(name, by, md=md))
        return entry

    def edit_comment(self, source_id: str, comment_id: str, md: str) -> dict[str, Any]:
        """comment의 글 고치기. 쓴 사람과 쓴 때는 그대로고 고친 때(edited)가 남는다."""
        _check_comment(md)
        self.read_source(source_id)
        with self._comments_locked(source_id) as entries:
            entry = _comment(entries, comment_id)
            entry.update(md=md, edited=_now())
        return entry

    def delete_comment(self, source_id: str, comment_id: str) -> None:
        """comment 지우기. 바뀐 기록은 지우지 못한다."""
        self.read_source(source_id)
        with self._comments_locked(source_id) as entries:
            entries.remove(_comment(entries, comment_id))

    @contextlib.contextmanager
    def _comments_locked(self, source_id: str) -> Generator[list[dict[str, Any]]]:
        """잠그고 읽은 목록을 준다. 안에서 고치면 나갈 때 통째로 다시 쓴다(candidate 잠금보다 뒤에 잡는다)."""
        folder = self.workspace.source_dir(source_id)
        with _locked(folder):
            entries = _read_comments(folder / COMMENTS_FILE)
            yield entries
            text = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries)
            _write_text(folder / COMMENTS_FILE, text)

    def write_raw(self, source_id: str) -> RawFile:
        """raw 만들기: 원고 하나에서 찾은 것을 빠짐없이 JSON 파일 하나(원고 폴더의 raw.json)로 둔다(ADR-0018, ADR-0019).

        후보 전부(시작 시각 순), 요약 나무, 메모리 문서 전부가 들어간다. 원고 폴더에
        이미 있는 파일(받아쓰기, 채팅, 30초 창, 지난 클립, 캡처, 소리)은 베끼지 않고 가리킨다: 후보마다 구간에 든
        줄을 파일의 줄 번호 범위로 적는다. 모양은 docs/raw.md에 있다. 모델을 부르지 않는다.
        부를 때마다 통째로 다시 쓴다(사람이 열어 보게 들여쓴다). 고칠 것은 후보 파일에서 고친다.
        돌려주는 것은 파일의 자리와 개수뿐이다.
        """
        raw = self._raw(source_id)
        path = self.workspace.source_dir(source_id) / RAW_FILE
        _write_text(path, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
        total, highlights = raw["counts"]["candidates"], raw["counts"]["highlights"]
        return RawFile(path, total, highlights, total - highlights)

    def _raw(self, source_id: str) -> dict[str, Any]:
        """raw의 내용. 파일은 쓰지 않는다(write_raw가 쓴다)."""
        folder = self.workspace.source_dir(source_id)
        source = self.read_source(source_id)
        lines = self._transcript(source_id)
        said_in = TRANSCRIPT_FILE if (folder / TRANSCRIPT_FILE).exists() else TRANSCRIPT_PARTIAL
        rows: list[dict[str, Any]] = self._analysis(source_id).measures
        chat = self.read_chat(source_id, -math.inf, math.inf)
        found = sorted(
            self._filled(source_id), key=lambda c: (_or(c.start, math.inf), c.lines.first, c.name)
        )
        files, broken = self._candidate_files(source_id)
        numbers = {c.name: _number_in(text) for _, text, c in files}
        nodes = [
            self.read_node(source_id, p.stem)
            for p in self.workspace.node_path(source_id, "_").parent.glob("*.json")
        ]
        nodes.sort(key=lambda n: (n.lines.first, -n.lines.last, n.id))
        leaves = [n for n in nodes if not n.children]
        names = {c.name for c in found}
        docs = [
            (p, d)
            for p in self._places(source_id)
            for _, d in self._docs(self._memory_dir(source_id, p), p)
        ]
        sections = list(_sections(self._candidate_template()))

        def when(n: SummaryNode) -> dict[str, Any]:
            first, last = lines[n.lines.first - 1], lines[min(n.lines.last, len(lines)) - 1]
            return {**dataclasses.asdict(n), "start": first.start, "end": last.end}

        def entry(c: Candidate) -> dict[str, Any]:
            links = _links(c.body)
            body = _sections(c.body)
            spoken: list[dict[str, int]] = []
            windows: list[dict[str, int]] = []
            said: list[dict[str, int]] = []
            if c.start is not None and c.end is not None:  # 줄 범위가 틀린 후보는 시각이 없다
                start, end = c.start, c.end
                spoken = [dataclasses.asdict(c.lines)]
                windows = _runs(
                    i for i, r in enumerate(rows, 1) if r["start"] < end and r["end"] > start
                )
                said = _runs(i for i, m in enumerate(chat, 1) if start <= _scene_time(m) <= end)
            return {
                "name": c.name,
                "number": numbers.get(c.name),
                "title": c.title,
                "group": c.group,
                "lines": dataclasses.asdict(c.lines),
                "start": c.start,
                "end": c.end,
                "link": c.link,
                "quote": c.quote,
                "people": c.people,
                "used": c.used,
                "file": self.workspace.candidate_path(source_id, c.name)
                .relative_to(folder)
                .as_posix(),
                "sections": {k: body.get(k, "").strip() for k in sections},
                "highlight": not c.unsure,
                "unknown": _unknown(c),
                "measures": c.measures,
                "node": next(
                    (n.id for n in leaves if n.lines.first <= c.lines.first <= n.lines.last), None
                ),
                "transcript": spoken,
                "windows": windows,
                "chat": said,
                "memory": sorted(links - names),
                "candidate_links": sorted(links & names),
            }

        entries = [entry(c) for c in found]
        wanted = {n for e in entries for n in e["memory"]}
        # 메모리는 스트리머·편집자 자리가 원고 폴더 밖이라 가리키지 않고 담는다. 가리켜지지 않은 문서도 담는다.
        # ponytail: 스트리머 메모리가 원고를 거듭하며 커지면 raw도 같이 커진다. 문제가 되면 그때 가른다.
        memory = [{"place": str(p), **dataclasses.asdict(d, dict_factory=_plain)} for p, d in docs]

        def file(name: str, count: int | None = None) -> dict[str, Any] | None:
            if not (folder / name).exists():
                return None
            if count is None:
                count = sum(1 for _ in open(folder / name, encoding="utf-8"))
            return {"path": name, "count": count}

        audio = f"{MEDIA_DIR}/{AUDIO_FILE}"
        # 캡처 이름은 <첫 줄>-<끝 줄>-<장수 상한>이다(capture). 다른 이름의 파일은 런타임이 만든 것이 아니다.
        captures = sorted(
            ([int(x) for x in p.stem.split("-")], p)
            for p in (folder / CAPTURES_DIR).glob("*.png")
            if re.fullmatch(r"\d+-\d+-\d+", p.stem)
        )
        number, title = self.label_source(source_id)
        raw = {
            "version": CONTRACT_VERSION,
            "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": {
                "id": source.id,
                "number": number,
                "title": title,
                **dataclasses.asdict(source),
                "duration": _duration(folder / MEDIA_DIR / AUDIO_FILE, lines),
            },
            "counts": {
                "candidates": len(found),
                "highlights": sum(not c.unsure for c in found),
                "unknown": sum(_unknown(c) for c in found),
            },
            "flow": {
                "top": [n.id for n in self.descend(source_id)],
                "nodes": [when(n) for n in nodes],
            },
            "files": {
                "transcript": file(said_in, len(lines)),
                "chat": file(CHAT_FILE, len(chat)),
                "measures": file(MEASURES_FILE, len(rows)),
                "clips": file(CLIPS_FILE),
                "captions": file(CAPTIONS_FILE),
                "audio": {"path": audio, "count": None} if (folder / audio).exists() else None,
                "captures": [
                    {
                        "lines": {"first": first, "last": last},
                        "image": p.relative_to(folder).as_posix(),
                        "times": p.with_suffix(".json").relative_to(folder).as_posix(),
                    }
                    for (first, last, _), p in captures
                ],
            },
            "candidates": entries,
            "memory": memory,
            "missing_memory": sorted(wanted - {d.name for _, d in docs}),
            "broken": broken,
        }
        return raw

    # filter(ADR-0020, ADR-0021). 모양은 docs/filter.md에 있다.

    def write_filter(self, name: str, sql: str) -> Path:
        """filter 저장하기: SQL SELECT 문 하나를 작업 폴더의 filters/<name>.sql로 둔다. 같은 이름이면 덮어쓴다.

        editor가 말로 한 것("별이 나오는 것만, 시각이랑 인용만")을 SQL로 적는다. 어떤 candidate를 받을지는 WHERE,
        어떤 key를 받을지는 SELECT 뒤의 이름, 순서는 ORDER BY다. 표는 candidates(candidate 하나에 한 줄)이고
        그 source의 chat, transcript, measures 표도 같이 쓸 수 있다(query와 같다).
        - 열 이름은 raw의 candidate key 이름이다: name, title, "group", start, "end", link, quote, used, highlight, unknown,
          node, file. 참·거짓은 1과 0, 없는 값은 NULL이다(used IS NULL은 판정 없음).
        - 안에 값이 든 key는 점으로 이은 이름을 큰따옴표로 감싼다: "measures.chat_surge",
          "sections.왜 재미있나", "lines.first". 그 칸이 없는 candidate는 NULL이다.
        - 여러 값이 든 key(people, memory, candidate_links)는 has(people, '별이')로 값이 있는지,
          is_empty(people)로 비었는지 묻는다(NOT을 붙이면 반대). is_empty는 빈 글과 NULL에도 쓴다.
        - 무엇에 대한 장면인지("벌칙만")는 "group", title, "sections.무슨 일"의 글에서 LIKE로 찾는다. group 이름은 원고마다 다르다.
        - 글: = , != , LIKE '%말%'(들어 있다), LIKE '말%'(시작한다), LIKE '%말'(끝난다).
        예: SELECT name, start, "end", link, quote FROM candidates
            WHERE has(people, '별이') AND highlight = 1 ORDER BY start
        이름에 /, \\, ..는 쓸 수 없다. 저장할 때 SQL을 돌려 보지는 않으니 run_filter로 돌려 확인한다.
        """
        path = self.workspace.filter_path(name)
        if not sql.strip():
            raise ValueError("빈 filter예요. SELECT 문 하나를 적어 주세요")
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_text(path, sql.strip() + "\n")
        return path

    def read_filter(self, name: str) -> str:
        """filter 읽기: 저장한 filter의 SQL."""
        path = self.workspace.filter_path(name)
        if not path.exists():
            raise ValueError(f"없는 filter예요: {name}. list_filters로 이름을 봐요")
        return path.read_text(encoding="utf-8")

    def list_filters(self) -> list[str]:
        """filter 목록: 작업 폴더에 저장한 filter의 이름(가나다순)."""
        folder = self.workspace.root / FILTERS_DIR
        return sorted(p.stem for p in folder.glob("*.sql"))

    def rename_filter(self, name: str, new: str) -> Path:
        """filter 이름 바꾸기: filters/<name>.sql을 filters/<new>.sql로 옮긴다. 다른 filter의 이름이면 바꾸지 않는다.

        이미 쓴 결과 파일(filtered/<name>.json)은 그대로 둔다.
        """
        path, to = self.workspace.filter_path(name), self.workspace.filter_path(new)
        if not path.exists():
            raise ValueError(f"없는 filter예요: {name}. list_filters로 이름을 봐요")
        if to.exists() and not to.samefile(path):
            raise ValueError(f"이미 있는 filter 이름이에요: {new}")
        return path.rename(to)

    def filter_candidates(self, source_id: str, sql: str) -> Filtered:
        """source 하나에 SQL을 돌려 걸러진 candidate를 받는다. 파일을 쓰지 않는다(저장 전에 미리 보기).

        raw를 candidate 파일에서 다시 만들어 거른다. 모델을 부르지 않는다.
        """
        return self._filter(source_id, self._raw(source_id), sql)

    def run_filter(self, source_id: str, name: str) -> FilteredFile:
        """filter 돌리기: 저장한 filter를 source 하나에 돌려 source 폴더의 filtered/<name>.json으로 쓴다.

        raw부터 다시 만들어(raw.json도 다시 쓴다) 거르므로, candidate를 고치거나 판정을 남긴 뒤 write_raw를 따로
        부르지 않아도 된다. 부를 때마다 통째로 다시 쓴다. 돌려주는 것은 파일의 자리와 개수뿐이다.
        SQL이 틀렸거나 없어진 열을 부르면 무엇이 틀렸는지 알려 주니 write_filter로 고쳐 다시 돌린다.
        """
        sql = self.read_filter(name)
        path = self.workspace.filtered_path(source_id, name)
        raw = self._raw(source_id)
        result = self._result(source_id, raw, name, sql)
        folder = self.workspace.source_dir(source_id)
        _write_text(folder / RAW_FILE, json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
        path.parent.mkdir(exist_ok=True)
        _write_text(path, json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        return FilteredFile(path, result["counts"]["kept"], result["counts"]["total"])

    def preview_filter(self, source_id: str, name: str, sql: str) -> str:
        """저장하지 않고 돌려 보기: run_filter가 쓸 결과 파일의 글을 그대로 돌려준다. 파일은 쓰지 않는다."""
        result = self._result(source_id, self._raw(source_id), name, sql.strip() + "\n")
        return json.dumps(result, ensure_ascii=False, indent=2) + "\n"

    def _result(self, source_id: str, raw: dict[str, Any], name: str, sql: str) -> dict[str, Any]:
        """결과 파일의 내용(docs/filter.md의 "결과의 모양")."""
        got = self._filter(source_id, raw, sql)
        return {
            "version": CONTRACT_VERSION,
            "made_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": raw["source"],
            "filter": {"name": name, "sql": sql},
            "counts": {"kept": len(got.candidates), "total": got.total},
            "candidates": got.candidates,
        }

    def _filter(self, source_id: str, raw: dict[str, Any], sql: str) -> Filtered:
        found: list[dict[str, Any]] = raw["candidates"]
        # 점으로 이은 열은 잰 숫자와 candidate 템플릿에서 정한다. candidate가 하나도 없어도 filter가 돈다.
        known = {
            "lines": ["first", "last"],
            "measures": list(_measures([], 0.0, 0.0)),
            "sections": list(_sections(self._candidate_template())),
        }
        inner = {
            k: list(dict.fromkeys([*v, *(x for c in found for x in c[k])]))
            for k, v in known.items()
        }
        columns = [*_FILTER_KEYS, *(f"{k}.{x}" for k, v in inner.items() for x in v)]

        def row(c: dict[str, Any]) -> list[Any]:
            plain = [
                json.dumps(c[k], ensure_ascii=False) if isinstance(c[k], list | dict) else c[k]
                for k in _FILTER_KEYS
            ]
            return [*plain, *(c[k].get(x) for k, v in inner.items() for x in v)]

        folder = self.workspace.source_dir(source_id)
        try:
            got = query(
                self._transcript(source_id),
                folder / CHAT_FILE,
                folder / MEASURES_FILE,
                sql,
                None,
                {"candidates": (columns, [row(c) for c in found])},
            )
        except ValueError as e:
            raise ValueError(_explain_dropped(str(e))) from e
        return Filtered([_unfold(got.columns, r) for r in got.rows], len(found))

    def read_progress(self, source_id: str) -> Progress:
        """어디까지 했는지 보기: 다음에 읽을 조각, 쌓인 후보와 메모리, 요약 나무가 됐는지.

        세션이 끊기거나 대화가 줄어든 뒤에는 이것과 메모리의 목차, 원고 메모리만 다시 읽고 이어 간다.
        조각은 맨 아래 요약 마디(자식이 없는 마디)가 그 줄을 다 덮어야 읽은 것으로 친다. 그래서 조각을 읽으면
        메모리와 후보를 먼저 쓰고 요약 마디를 마지막에 쓴다.
        """
        lines = self._transcript(source_id)
        final = (self.workspace.source_dir(source_id) / TRANSCRIPT_FILE).exists()
        pieces = self._pieces(source_id)
        top = self.descend(source_id)
        done = self._read_pieces(source_id)
        next_piece = next((n for n in range(1, len(pieces) + 1) if n not in done), None)
        if next_piece is None and not final:  # 받아쓰는 동안 마지막 조각은 아직 자라는 중이다
            next_piece = len(pieces) or 1
        files, broken = self._candidate_files(source_id)
        found = [c for _, _, c in files]
        waiting: list[str] = []
        if next_piece is not None and next_piece <= len(pieces):
            first, last = pieces[next_piece - 1][0].number, pieces[next_piece - 1][-1].number
            waiting = sorted(
                c.name for c in found if c.lines.first <= last and c.lines.last >= first
            )
        whole = (
            final
            and len(top) == 1
            and next_piece is None
            and top[0].lines == LineRange(1, len(lines))
        )
        claims = self._claims(source_id)

        def bare(n: int) -> bool:
            first, last = pieces[n - 1][0].number, pieces[n - 1][-1].number
            return not any(c.lines.first <= last and c.lines.last >= first for c in found)

        by_line = sorted(found, key=lambda c: (c.lines.first, c.lines.last, c.name))
        return Progress(
            pieces=len(pieces),
            next_piece=next_piece,
            next_candidates=waiting,
            candidates=len(found),
            unknown=sum(_unknown(c) for c in found),
            sifted=sum(c.sifted for c in found),
            grouped=sum(c.group is not None for c in found),
            titled=sum(c.title is not None for c in found),
            top_node=top[0].id if whole else None,
            new_memory=[
                e
                for p in self._places(source_id)
                for e, d in self._docs(self._memory_dir(source_id, p), p)
                if p is MemoryPlace.SOURCE or d.source == source_id
            ],
            broken=broken,
            unread=[
                n
                for n in range(1, self._ready(lines, final) + 1)
                if n not in done and n not in claims
            ],
            reading=[Reading(n, claims[n]) for n in sorted(claims) if n not in done],
            empty=[n for n in sorted(done) if bare(n)],
            overlapping=[
                [a.name, b.name]
                for i, a in enumerate(by_line)
                for b in takewhile(lambda b: b.lines.first <= a.lines.last, by_line[i + 1 :])
            ],
            unquoted=sorted(c.name for c in found if c.quote is None),
        )

    def read_source(self, source_id: str) -> Source:
        """원고 정보 읽기: 스트리머(주소 원고는 가져온 뒤 채널에서 알아낸다), 플랫폼, 채널."""
        path = self.workspace.source_dir(source_id) / SOURCE_FILE
        if not path.exists():
            raise ValueError(f"없는 원고예요: {source_id}")
        return _source(_read_json(path))

    def list_sources(self) -> list[Source]:
        """작업 폴더의 source 전부(id순)."""
        paths = sorted(self.workspace.sources_dir().glob(f"*/{SOURCE_FILE}"))
        return [_source(_read_json(p)) for p in paths]

    # page(ADR-0026): editor가 쓰는 마크다운. agent가 받는 도구에는 없다. page는 "위 page/아래 page"처럼 적은 자리다.

    def list_pages(self) -> list[str]:
        """page 전부의 자리. 위 page 바로 뒤에 그 아래 page가 온다(가나다순)."""
        root = self.workspace.root / PAGES_DIR
        found: set[tuple[str, ...]] = set()
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".")]
            above = Path(folder).relative_to(root).parts
            for name in names:
                if name.startswith(".") or not name.endswith(".md"):
                    continue
                parts = (*above, name.removesuffix(".md"))
                with contextlib.suppress(
                    ValueError
                ):  # 손으로 넣은 파일의 이름이 page 이름이 못 되면 뺀다
                    self.workspace.page_path("/".join(parts))
                    # 위 page의 파일이 없어도(손으로 지웠다) 아래 page에 닿게 한다
                    found.update(parts[:i] for i in range(1, len(parts) + 1))
        return ["/".join(p) for p in sorted(found)]

    def read_page(self, page: str) -> tuple[str, str]:
        """page의 글과, 그 글을 알아보는 표시(write_page의 seen)."""
        path = self.workspace.page_path(page)
        if (data := _bytes_or_none(path)) is not None:
            return data.decode(), _page_mark(data)
        if not path.with_suffix("").is_dir():
            raise ValueError(f"없는 page예요: {page}")
        return "", _page_mark(None)  # 아래 page만 남았다

    def write_page(self, page: str, md: str, seen: str) -> str:
        """page의 글을 통째로 쓴다. 파일이 seen(마지막으로 본 표시)과 다르면 쓰지 않고 PageChanged를 낸다."""
        path = self.workspace.page_path(page)
        with self._pages_locked():
            data = _bytes_or_none(path)
            if _page_mark(data) != seen:
                raise PageChanged(None if data is None else data.decode(), _page_mark(data))
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_text(path, md)
        return _page_mark(md.encode())

    def add_page(self, under: str | None = None, name: str = "제목 없음", md: str = "") -> str:
        """page를 만든다. under를 주면 그 아래에 둔다. 같은 이름이 있으면 뒤에 숫자가 붙는다."""
        name = _page_title(name)
        with self._pages_locked():
            if under is not None:
                self._check_page(under)
            page = self._free_page(under, name)
            self._rekey_side(None, page)  # 지운 page가 있던 폴더에 들어가지 않는다
            path = self.workspace.page_path(page)
            path.parent.mkdir(parents=True, exist_ok=True)
            _write_text(path, md)
        return page

    def rename_page(self, page: str, name: str | None = None, under: str | None = None) -> str:
        """page의 이름을 바꾸거나 다른 page 아래로 옮긴다(under, 맨 위로 꺼내려면 빈 글). 아래 page도 따라간다.
        그 자리에 같은 이름이 있으면 바꾸지 않는다."""
        with self._pages_locked():
            path = self._check_page(page)
            above, _, last = page.rpartition("/")
            if under is not None:
                if under:
                    self._check_page(under)
                if f"{under}/".startswith(f"{page}/"):
                    raise ValueError("page를 자기 아래로 옮길 수 없어요")
                above = under
            if name is not None:
                last = _page_title(name)
            new = f"{above}/{last}" if above else last
            if new == page:
                return page
            if under is not None:
                # 겹겹이 옮기다 자리가 너무 길어지면 아래 page를 읽을 수 없게 된다(맥의 경로는 1024바이트까지다)
                kids = (p for p in self.list_pages() if f"{p}/".startswith(f"{page}/"))
                if any(
                    len(os.fsencode(self.workspace.root / PAGES_DIR / f"{new}{p[len(page) :]}"))
                    > 950
                    for p in kids
                ):
                    raise ValueError("page가 너무 여러 겹이라 여기로 옮길 수 없어요")
            to = self.workspace.page_path(new)
            # 옮기다 꺼져서 아래 page만 먼저 가 있으면(_move_page) 마저 옮긴다. 덮어쓰는 글은 없다
            half = path.exists() and not path.with_suffix("").exists() and not to.exists()
            for a, b in ((path, to), (path.with_suffix(""), to.with_suffix(""))):
                if (
                    b.exists() and not half and not (a.exists() and b.samefile(a))
                ):  # 대소문자만 바꾸는 것은 된다
                    raise ValueError(f"이미 있는 page 이름이에요: {last}")
            if under is not None:
                to.parent.mkdir(exist_ok=True)
            _move_page(path, to)
            with contextlib.suppress(OSError):  # 비었을 때만 지워진다
                path.parent.rmdir()
            self._rekey_side(page, new)
        return new

    def delete_page(self, page: str, seen: str | None = None) -> str:
        """page와 그 아래 page를 pages/.trash/로 옮긴다. 돌려주는 것을 restore_page에 주면 되돌린다.

        seen을 주면 글이 그 표시 그대로이고 아래 page가 없을 때만 옮긴다. 아니면 PageChanged를 낸다.
        """
        with self._pages_locked():
            path = self._check_page(page)
            if seen is not None:
                data = _bytes_or_none(path)
                if _page_mark(data) != seen or any(
                    p.startswith(f"{page}/") for p in self.list_pages()
                ):
                    raise PageChanged(None if data is None else data.decode(), _page_mark(data))
            gone = uuid.uuid4().hex
            folder = self.workspace.root / PAGES_DIR / TRASH_DIR / gone
            folder.mkdir(parents=True)
            _write_text(folder / "where", page)
            _move_page(path, folder / "page.md")
            with contextlib.suppress(OSError):  # 비었을 때만 지워진다
                path.parent.rmdir()
        return gone

    def restore_page(self, gone: str) -> str:
        """지운 page를 있던 자리로 되돌린다. 그사이 같은 이름이 생겼으면 뒤에 숫자를 붙이고, 위 page가 없어졌으면 맨 위에 둔다."""
        if not re.fullmatch(r"[0-9a-f]{32}", gone):
            raise ValueError("되돌릴 page가 없어요")
        folder = self.workspace.root / PAGES_DIR / TRASH_DIR / gone
        with self._pages_locked():
            if not (folder / "where").is_file():
                raise ValueError("되돌릴 page가 없어요")
            above, _, name = (folder / "where").read_text(encoding="utf-8").rpartition("/")
            page = self._free_page(above if above in self.list_pages() else None, name)
            path = self.workspace.page_path(page)
            path.parent.mkdir(parents=True, exist_ok=True)
            _move_page(folder / "page.md", path)
            (folder / "where").unlink()
            folder.rmdir()
        return page

    def page_templates(self) -> list[dict[str, str]]:
        """빈 page에서 고르는 템플릿(작업 폴더 templates/page/<이름>.md). 폴더가 없을 때만 기본 셋을 넣어서,
        editor가 고치거나 지운 것은 그대로다."""
        folder = self.workspace.page_templates_dir()
        if not folder.exists():
            with self._pages_locked():
                if not folder.exists():
                    folder.mkdir(parents=True)
                    for name, md in PAGE_TEMPLATES.items():
                        _write_text(folder / f"{name}.md", md)
        order = list(PAGE_TEMPLATES)
        found = sorted(
            (p for p in folder.glob("*.md") if not p.name.startswith(".")),
            key=lambda p: (order.index(p.stem) if p.stem in order else len(order), p.stem),
        )
        return [
            {"name": p.stem, "md": p.read_text(encoding="utf-8", errors="replace")} for p in found
        ]

    def pages_with(self, source_id: str, number: int) -> list[str]:
        """candidate(`#<source number>.<number>`)를 적은 page. 코드 칸 안의 것은 세지 않는다."""
        want = (self.label_source(source_id)[0], number)
        found: list[str] = []
        for page in self.list_pages():
            md = self.read_page(page)[0]
            if any(
                m["cand"] and (int(m["source"]), int(m["cand"])) == want
                for m in _PAGE_NUMBER.finditer(md)
            ):
                found.append(page)
        return found

    def export_page(self, md: str) -> str:
        """밖으로 복사할 글: number를 title과 시각이 붙은 영상 링크로 바꾼다. 링크를 만들 수 없는 것,
        없는 number, 코드 칸 안의 것은 그대로 둔다. page 파일은 건드리지 않는다."""
        sources = {self.label_source(s.id)[0]: s for s in self.list_sources()}
        raws: dict[str, dict[int, dict[str, Any]]] = {}

        def candidates(source_id: str) -> dict[int, dict[str, Any]]:
            if source_id not in raws:
                path = self.workspace.source_dir(source_id) / RAW_FILE
                found: list[dict[str, Any]] = (
                    _read_json(path)["candidates"] if path.exists() else []
                )
                raws[source_id] = {c["number"]: c for c in found if c.get("number") is not None}
            return raws[source_id]

        def swap(m: re.Match[str]) -> str:
            source = m["source"] and sources.get(int(m["source"]))
            if not source:
                return m[0]
            start: float | None = None
            if m["cand"]:
                c = candidates(source.id).get(int(m["cand"]))
                if c is None:
                    return m[0]
                title, start = c.get("title") or c["name"], c["start"]
            else:
                title = self.label_source(source.id)[1]
                if not title:
                    last = urlsplit(source.location).path.rstrip("/").split("/")[-1]
                    title = f"{source.streamer} · {last}" if source.streamer else last
                if m["time"]:
                    start = 0
                    for part in m["time"].split(":"):
                        start = start * 60 + int(part)
            link = _time_link(source, start or 0)
            if link is None:
                return m[0]
            if start is None:
                link = source.location
            else:
                title = f"{title} ({_clock(start)})"
            return f"[{re.sub(r'([\\\[\]])', r'\\\1', title)}]({link})"

        return _PAGE_NUMBER.sub(swap, md)

    # 사이드바의 폴더와 순서(#221). 화면의 정리라 raw, source, page의 파일에는 넣지 않는다.

    def read_side(self) -> dict[str, dict[str, Any]]:
        """source와 page의 폴더와 순서: 저마다 folders({id, name}, 보이는 차례), folder(무엇이 어느 폴더에 있는지),
        order(순서). 없어진 것이 적혀 있을 수 있다. 파일을 읽을 수 없으면 빈 것이다."""
        try:
            return self._side()
        except ValueError:
            return _side_of({})

    def save_side_folders(self, kind: str, folders: list[dict[str, Any]]) -> dict[str, Any]:
        """폴더의 목록을 통째로 바꾼다(만들기, 이름, 차례, 지우기). id가 없는 것은 새 폴더다.
        지운 폴더에 있던 것은 폴더 밖으로 나온다."""
        # ponytail: 통째로 덮는다. 두 창에서 같이 고치면 나중 것이 남는다
        if type(folders) is not list or len(folders) > 100:
            raise ValueError("폴더를 읽을 수 없어요")
        with _locked(self.workspace.sources_dir()):
            side = self._side()
            mine = _side_kind(side, kind)
            known = {f["id"] for f in mine["folders"]}
            new: list[dict[str, str]] = []
            for f in folders:
                name = f.get("name")
                if not isinstance(name, str) or not name.strip():
                    raise ValueError("폴더 이름이 비어 있어요")
                new.append(
                    {
                        "id": f["id"] if f.get("id") in known else uuid.uuid4().hex,
                        "name": " ".join(name.split())[:40],
                    }
                )
            ids = {f["id"] for f in new}
            mine["folders"] = new
            mine["folder"] = {k: f for k, f in mine["folder"].items() if f in ids}
            _write_json(self.workspace.side_folders_path(), side)
        return side

    def arrange_side(
        self, kind: str, key: str, folder: str | None, order: list[str]
    ) -> dict[str, Any]:
        """source(id)나 page(자리) 하나를 폴더에 넣거나 뺀다. order는 같은 자리에 있는 것 전부의 새 순서다."""
        if type(order) is not list or not all(type(k) is str for k in [key, *order]):
            raise ValueError("순서를 읽을 수 없어요")
        with _locked(self.workspace.sources_dir()):
            side = self._side()
            mine = _side_kind(side, kind)
            if folder is not None and folder not in {f["id"] for f in mine["folders"]}:
                raise ValueError("없는 폴더예요")
            mine["folder"].pop(key, None)
            if folder is not None and not (kind == "page" and "/" in key):
                mine["folder"][key] = folder
            order = list(dict.fromkeys(order))
            given = set(order)
            # 자리가 다른 것끼리의 앞뒤는 뜻이 없어서, 받은 것을 뒤에 모아도 된다
            mine["order"] = [k for k in mine["order"] if k not in given] + order
            _write_json(self.workspace.side_folders_path(), side)
        return side

    def _side(self) -> dict[str, dict[str, Any]]:
        path = self.workspace.side_folders_path()
        if not path.exists():
            return _side_of({})
        try:
            return _side_of(_read_json(path))
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise ValueError(
                f"폴더와 순서를 적은 파일을 읽을 수 없어요. 고치거나 지워 주세요: {path.name}"
            ) from e

    def _rekey_side(self, old: str | None, new: str) -> None:
        """page의 자리가 바뀌면 폴더와 순서도 따라간다. new에 남아 있던 지난 page의 것은 버린다."""
        if not self.workspace.side_folders_path().exists():
            return

        def moved(key: str) -> str | None:
            if old is not None and f"{key}/".startswith(f"{old}/"):
                return new + key[len(old) :]
            return None if f"{key}/".startswith(f"{new}/") else key

        # 정리가 안 따라가도 page는 옮겨졌다. 여기서 멈추면 화면이 안 옮겨진 줄 안다
        with (
            contextlib.suppress(ValueError, OSError),
            _locked(self.workspace.sources_dir()),
        ):
            side = self._side()
            mine = side["page"]
            mine["folder"] = {
                to: f for k, f in mine["folder"].items() if (to := moved(k)) and "/" not in to
            }
            mine["order"] = [to for k in mine["order"] if (to := moved(k))]
            _write_json(self.workspace.side_folders_path(), side)

    def _check_page(self, page: str) -> Path:
        path = self.workspace.page_path(page)
        if page not in self.list_pages():
            raise ValueError(f"없는 page예요: {page}")
        return path

    def _free_page(self, under: str | None, name: str) -> str:
        for i in range(1, 10_000):
            page = "/".join([*([under] if under else []), name if i == 1 else f"{name} {i}"])
            path = self.workspace.page_path(page)
            if not path.exists() and not path.with_suffix("").exists():
                return page
        raise ValueError(f"같은 이름의 page가 너무 많아요: {name}")

    def _pages_locked(self) -> contextlib.AbstractContextManager[None]:
        return _locked(self.workspace.root / PAGES_DIR)

    # number(ADR-0026)와 방송 제목. agent가 받는 도구와 타입에는 나오지 않는다. 파일과 raw, filter에만 있다.

    def label_source(self, source_id: str) -> tuple[int, str | None]:
        """사람이 source를 알아보는 것: number와 방송 제목. 제목은 플랫폼이나 웹에서 알아낸 것이고, 모르면 None이다."""
        number = self._source_number(source_id)
        return number, _read_json(self.workspace.source_dir(source_id) / SOURCE_FILE).get("title")

    def title_source(self, source_id: str, title: str) -> None:
        """source에 방송 제목을 남긴다. 이미 있으면 그대로 둔다."""
        self.read_source(source_id)  # 없는 source면 여기서 알린다
        path = self.workspace.source_dir(source_id) / SOURCE_FILE
        with _locked(self.workspace.sources_dir()):
            data = _read_json(path)
            if not data.get("title"):
                _write_json(path, {**data, "title": title})

    def _write_source(self, source_id: str, data: dict[str, Any]) -> None:
        """source.json을 쓴다. 있던 number와 제목, 알아낸 채널은 그대로 두고, number가 없으면 새로 붙인다."""
        path = self.workspace.source_dir(source_id) / SOURCE_FILE
        with _locked(self.workspace.sources_dir()):
            had: dict[str, Any] = _read_json(path) if path.exists() else {}
            kept = {k: had[k] for k in ("number", "title") if had.get(k) is not None}
            # 소리를 받는 동안 같은 source를 다시 넣어도, 그사이 알아낸 채널을 잃지 않는다. 잃으면 streamer memory가 끊긴다.
            for k in ("streamer", "platform", "channel", "channel_name"):
                if data.get(k) is None and had.get(k) is not None:
                    kept[k] = had[k]
            _write_json(path, {**data, **kept})
            self._number_sources()

    def _source_number(self, source_id: str) -> int:
        path = self.workspace.source_dir(source_id) / SOURCE_FILE
        if (number := _read_json(path).get("number")) is None:  # number가 없던 때 넣은 source다
            with _locked(self.workspace.sources_dir()):
                self._number_sources()
            number = _read_json(path)["number"]
        return number

    def _number_sources(self) -> None:
        """number가 없는 source에 넣은 순서로 붙인다. sources/의 잠금을 잡고 부른다."""
        folder = self.workspace.sources_dir()
        found: list[tuple[Path, dict[str, Any]]] = []
        for path in folder.glob(f"*/{SOURCE_FILE}"):
            with contextlib.suppress(ValueError):  # 깨진 파일 하나가 다른 source를 막지 않게 한다
                found.append((path, _read_json(path)))
        last = max([_last_number(folder) or 0, *(d.get("number") or 0 for _, d in found)])
        bare = [x for x in found if x[1].get("number") is None]
        for path, data in sorted(bare, key=lambda x: (_born(x[0].parent), x[0])):
            last += 1
            _write_json(path, {**data, "number": last})
        if last != _last_number(folder):
            _write_text(folder / LAST_NUMBER_FILE, str(last))

    def number_candidates(self, source_id: str, unsifted: bool = False) -> bool:
        """다 찾은 source의 candidate에 시간 순으로 number를 붙인다. 이미 붙은 것은 그대로 두고 없는 것만 맨 뒤 number를 받는다.

        처음에는 piece를 다 읽었고 모든 candidate를 걸렀을 때만 붙인다. 거르기가 없던 때 찾은 source는 unsifted를 켠다
        (찾는 중이 아닌 것은 부르는 쪽이 안다). 아직 붙일 때가 아니면 아무것도 바꾸지 않고 False를 돌려준다.
        """
        with self._candidates_locked(source_id):
            return self._number_candidates(source_id, unsifted)

    def _number_candidates(self, source_id: str, unsifted: bool = False) -> bool:
        """number_candidates의 안쪽. candidate 폴더의 잠금을 잡고 부른다."""
        folder = self.workspace.source_dir(source_id)
        files = self._candidate_files(source_id)[0]
        last = _last_number(folder)
        if last is None and not (
            self._all_read(source_id) and (unsifted or all(c.sifted for _, _, c in files))
        ):
            return False
        # 붙이다 꺼지면 last_number가 없다. 시간 순으로 쓰니 다음에 남은 것부터 이어 붙이면 된다.
        now = max([last or 0, *(_number_in(text) or 0 for _, text, _ in files)])
        bare = [x for x in files if _number_in(x[1]) is None]
        for path, text, _ in sorted(bare, key=lambda x: (x[2].lines.first, x[2].name)):
            now += 1
            _write_kept(path, _with_number(text, now))
        if now != last:
            _write_text(folder / LAST_NUMBER_FILE, str(now))
        return True

    def _all_read(self, source_id: str) -> bool:
        """받아쓰기가 끝났고 맨 아래 요약 마디가 모든 줄을 덮었나."""
        now = self._lines_now(source_id)
        if now is None or not now[1]:
            return False
        covered = self._covered(source_id)
        return all(x.number in covered for x in now[0])

    def time_link(self, source_id: str, seconds: float) -> str | None:
        """source 영상의 그 시각으로 가는 링크(raw의 `link`와 같은 모양). 플랫폼 주소가 아니면 None."""
        return _time_link(self.read_source(source_id), seconds)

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
        """메모리 문서 읽기. 이 문서를 `[[이름]]`으로 가리키는 문서들(어느 자리든)이 linked_from에,
        이 원고의 후보들이 candidates에 같이 온다.

        읽었으니 이 위에 써도 된다. 편집자가 직접 고친 문서도 고친 그대로 읽는다.
        """
        path = self._memory_path(source_id, place, name)
        if not path.parent.is_dir():  # 읽기만 하는데 폴더를 만들지 않는다
            raise ValueError(f"없는 문서예요: {name}")
        with _locked(path.parent):  # 읽은 것을 적는 사이에 다른 쓰기가 끼어들면 안 된다
            _history(path)  # 읽은 표시를 고치기 전에, 편집자가 직접 고치거나 지운 것을 남긴다
            if not path.exists():
                _seen_path(path).unlink(missing_ok=True)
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
        pointing = sorted(c.name for c in self._candidates(source_id) if name in _links(c.body))
        return dataclasses.replace(doc, linked_from=linked, candidates=pointing)

    def write_memory(self, source_id: str, place: MemoryPlace, doc: MemoryDoc) -> Path:
        """메모리 문서 쓰기(새로 쓰거나 고치기). 이름이 같은 문서를 통째로 바꾼다.

        종류의 템플릿(작업 폴더 templates/memory/<종류>.md)에 있는 칸(`## 칸 이름`)이 body에 다 있고
        비어 있지 않아야 한다. 빠진 것이 있으면 쓰지 않고 무엇이 빠졌는지 알려 준다.
        다른 문서는 `[[이름]]`으로 가리킨다. 아직 없는 이름이나 다른 자리의 문서도 된다.
        스트리머·편집자 메모리에 새로 쓰는 문서에는 이 원고가 source로 남는다(넘기지 않아도 된다).
        편집자가 문서를 직접 고치거나 지웠으면 덮어쓰지 않는다. read_memory로 다시 읽은 뒤 쓴다.
        """
        errors = self._check_memory(doc)
        if errors:
            raise ValueError("문서를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
        path = self._memory_path(source_id, place, doc.name)
        # 위의 글은 도구의 설명이라 그대로 둔다. 다시 읽은 뒤에도 편집자의 글은 빼거나 바꾸지 못하고,
        # 편집자가 지운 이름은 다시 쓰지 못한다(ADR-0028, #232).
        with _locked(path.parent):
            log = _history(path)
            _check_removed(log, doc.name)
            self._guard(path)
            if MemoryPlace(place) is not MemoryPlace.SOURCE and doc.source is None:
                # 처음 적은 원고를 남긴다. 고쳐 쓸 때 빠뜨려도 있던 것을 지킨다.
                first = (
                    _parse_memory(path.read_text(encoding="utf-8"), path).source
                    if path.exists()
                    else source_id
                )
                doc = dataclasses.replace(doc, source=first)
            text = _render_memory(doc)
            _check_mine(_mine(log), _parts(path, text))
            with _recorded(path, text, "agent", _mine(log)):
                _write_seen(path, text)
        return path

    def add_memory(self, source_id: str, doc: MemoryDoc) -> Path:
        """원고 메모리에 덧붙이기: 여러 에이전트가 나눠 읽을 때 조각을 읽는 쪽이 write_memory 대신 쓴다.

        같은 이름의 문서가 없으면 새로 쓴다(write_memory처럼 종류의 칸을 다 채운다). 있으면 덮어쓰지 않고,
        body의 칸마다 그 문서의 같은 칸 뒤에 이어 붙인다. 그때는 더할 칸만 써도 된다. 이름, 한 줄 설명은 먼저 쓴
        것이 남는다. 종류가 다르면 붙이지 않고 알려 주니 다른 이름으로 쓴다. 여럿이 같은 문서에 같이 덧붙여도
        다 남는다. 이어 붙은 글을 다듬고 스트리머 메모리로 올리는 것은 다 읽은 뒤에 메인이 한다.
        """
        path = self._memory_path(source_id, MemoryPlace.SOURCE, doc.name)
        with _locked(path.parent):
            log = _history(path)
            if not path.exists():
                _check_removed(log, doc.name)
                errors = self._check_memory(doc)
                if errors:
                    raise ValueError("문서를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
                self._guard(path)  # 편집자가 지운 문서를 모르고 되살리지 않는다
                text, clean = _render_memory(doc), True
            else:
                was = path.read_text(encoding="utf-8")
                old = _parse_memory(was, path)
                if old.kind != doc.kind:
                    raise ValueError(
                        f"'{doc.name}'은 종류가 {old.kind}인 문서로 이미 있어요. "
                        f"같은 것이면 {old.kind}의 칸으로 덧붙이고, 다른 것이면 다른 이름으로 써 주세요."
                    )
                if not any(v.strip() for v in _sections(doc.body).values()):
                    raise ValueError(
                        "덧붙일 글이 없어요. body에 `## 칸 이름`과 그 아래 글을 써 주세요"
                    )
                body, _ = _merged(old.body, _mine(log), doc.body, {})
                text = _render_memory(dataclasses.replace(old, body=body))
                # 편집자가 직접 고친 문서면 읽지 않은 채로 둔다. 덧붙이기는 고친 것을 덮지 않는다.
                clean = _is_seen(path)
            with _recorded(path, text, "agent", _mine(log)):
                (_write_seen if clean else _write_text)(path, text)
        return path

    def merge_memory(self, source_id: str, into: str, names: list[str]) -> Path:
        """원고 메모리의 문서 합치기: 같은 것을 여러 이름으로 적은 문서를 `into` 하나로 모은다. 글을 다시 쓰지 않는다.

        `names`의 문서를 넘긴 순서대로 `into`의 칸마다 뒤에 이어 붙이고 지운다. 그 이름을 `[[이름]]`으로 가리키던
        이 원고의 후보와 원고 메모리 문서는 `into`를 가리키게 고친다. 종류가 같아야 한다.
        편집자가 직접 고친 문서가 끼어 있으면 합치지 않는다. read_memory로 다시 읽은 뒤 합친다.
        """
        gone = [n for n in dict.fromkeys(names) if n != into]
        if not gone:
            raise ValueError("합칠 문서가 없어요. names에 into와 다른 이름을 넣어 주세요")
        folder = self._memory_dir(source_id, MemoryPlace.SOURCE)
        with _locked(folder):
            marked = [self._memory_path(source_id, MemoryPlace.SOURCE, n) for n in gone]
            target = self._memory_path(source_id, MemoryPlace.SOURCE, into)
            # 전에 합치다 지우는 중에 꺼졌으면, 이미 지운 문서의 글은 into에 다 붙어 있다. 남은 것만 마저 한다(#188).
            if target.exists() and any(map(_is_removing, marked)):
                for q in marked:
                    if not q.exists():
                        _seen_path(q).unlink(missing_ok=True)
                gone = [n for n, q in zip(gone, marked) if q.exists()]
                if not gone:
                    return target
            paths = [self._memory_path(source_id, MemoryPlace.SOURCE, n) for n in [into, *gone]]
            missing = [n for n, p in zip([into, *gone], paths) if not p.exists()]
            if missing:
                raise ValueError(f"원고 메모리에 없는 문서예요: {', '.join(missing)}")
            # 이름이 달라도 같은 파일일 수 있다(대소문자를 안 가리는 디스크, /와 ∕). 합친 뒤 지우면 문서가 사라진다.
            files: dict[tuple[int, int], str] = {}
            for n, q in zip([into, *gone], paths):
                first = files.setdefault((q.stat().st_dev, q.stat().st_ino), n)
                if first != n:
                    raise ValueError(f"같은 문서를 가리키는 이름이라 합치지 않았어요: {first}, {n}")
            docs = [_parse_memory(p.read_text(encoding="utf-8"), p) for p in paths]
            other = [d.name for d in docs if d.kind != docs[0].kind]
            if other:
                raise ValueError(
                    f"종류가 달라서 합치지 않았어요({docs[0].kind}가 아닌 문서: {', '.join(other)})"
                )
            for p in paths:
                self._guard(p)
            # 한 줄 설명은 이어 붙일 수 없다. 편집자가 쓴 것이 둘이면 하나를 잃게 되니 합치지 않는다.
            told = {d for p in paths if (d := _mine(_history(p)).get("description")) is not None}
            if len(told) > 1:
                raise ValueError(
                    "편집자가 쓴 한 줄 설명이 서로 달라서 합치지 않았어요: "
                    + ", ".join(sorted(map(repr, told)))
                )
            # 링크부터 고친다. 중간에 죽어도 새 이름은 있는 문서고 옛 문서도 그대로라 다시 불러 끝낼 수 있다.
            # 메모리 → 후보 순서로만 잡는다(후보 잠금 안에서 메모리 잠금을 잡는 곳은 없다).
            # ponytail: 원고 메모리와 이 원고의 후보만 고친다. 스트리머·편집자 메모리의 링크는 다른 원고의 것일 수 있다.
            with self._candidates_locked(source_id):
                cands = self.workspace.candidate_path(source_id, "_").parent
                self._relink(cands, set(gone), into)
                self._rename_people(cands, set(gone), into)
            self._relink_memory(folder, set(gone), into)
            docs = [_parse_memory(p.read_text(encoding="utf-8"), p) for p in paths]
            body, mine = docs[0].body, _mine(_history(paths[0]))
            for p, d in zip(paths[1:], docs[1:]):
                body, mine = _merged(body, mine, d.body, _mine(_history(p)))
            description = mine.get("description", docs[0].description)
            text = _render_memory(dataclasses.replace(docs[0], description=description, body=body))
            with _recorded(paths[0], text, "agent", mine):
                _write_seen(paths[0], text)
            # 지우기 전에 다 표시하고, 표시는 문서를 다 지운 뒤에 지운다. 어디서 꺼져도 표시가 하나는 남는다.
            for p in paths[1:]:
                _mark_removing(p)
            for p in paths[1:]:
                with _recorded(p, None, "agent", {}):
                    p.unlink()
            for p in paths[1:]:
                _seen_path(p).unlink(missing_ok=True)
        return paths[0]

    def _relink(self, folder: Path, old: set[str], new: str) -> None:
        """폴더의 문서에서 `[[옛 이름]]`을 `[[새 이름]]`으로 바꾼다. 편집자가 고친 파일은 읽지 않은 채로 둔다."""
        for path in folder.glob("*.md"):
            was = path.read_text(encoding="utf-8")
            text = _LINK.sub(lambda m: f"[[{new}]]" if m[1].strip() in old else m[0], was)
            if text != was:
                _write_kept(path, text)

    def _relink_memory(self, folder: Path, old: set[str], new: str) -> None:
        """`_relink`와 같되 메모리 폴더의 것. 편집자의 글 안의 링크도 고치고, 어디까지가 편집자의 글인지도 따라 고친다."""

        def fix(text: str) -> str:
            return _LINK.sub(lambda m: f"[[{new}]]" if m[1].strip() in old else m[0], text)

        for path in folder.glob("*.md"):
            was = path.read_text(encoding="utf-8")
            text = fix(was)
            if text != was:
                mine = {fix(k): fix(v) for k, v in _mine(_history(path)).items()}
                with _recorded(path, text, "agent", mine):
                    _write_kept(path, text)

    def _rename_people(self, folder: Path, old: set[str], new: str) -> None:
        """후보 파일 머리의 people 칸에서 옛 이름을 새 이름으로 바꾼다(겹치면 하나만). 편집자가 고친 파일은 읽지 않은 채로 둔다."""
        for path in folder.glob("*.md"):
            was = path.read_text(encoding="utf-8")
            lines = was.split("\n")
            end = lines.index("---", 1) if lines[0] == "---" and "---" in lines[1:] else 0
            for i, line in enumerate(lines[:end]):
                if line.startswith("people: "):
                    names = [n.strip() for n in line[8:].split(",")]
                    names = [new if n in old else n for n in names]
                    lines[i] = "people: " + ", ".join(dict.fromkeys(names))
            text = "\n".join(lines)
            if text != was:
                _write_kept(path, text)

    def delete_memory(self, source_id: str, place: MemoryPlace, name: str) -> None:
        """메모리 문서 지우기(틀린 문서). 편집자가 직접 고친 문서는 read_memory로 다시 읽은 뒤 지운다."""
        path = self._memory_path(source_id, place, name)
        with _locked(path.parent):
            if not path.exists():
                raise ValueError(f"없는 문서예요: {name}")
            log = _history(path)
            self._guard(path)
            if _mine(log):
                raise ValueError(
                    f"편집자가 쓴 글이 있는 문서라 지우지 않았어요: {name}. "
                    "틀린 곳이 있으면 그 글은 그대로 두고 뒤에 덧붙이거나 편집자에게 알려 주세요."
                )
            _mark_removing(path)  # 지운 뒤에 꺼져도 편집자가 지운 것으로 보지 않는다
            with _recorded(path, None, "agent", {}):
                path.unlink()
            _seen_path(path).unlink(missing_ok=True)

    def promote_memory(self, source_id: str, name: str) -> Path:
        """원고 메모리의 문서를 스트리머 메모리로 올리기. 올린 문서의 source에 원래 원고가 남는다.

        스트리머 메모리에 같은 이름이 있으면 올리지 않는다. 그 문서를 고쳐 합친 뒤 원고 쪽을 지운다.
        """
        here = self._memory_path(source_id, MemoryPlace.SOURCE, name)
        there = self._memory_path(source_id, MemoryPlace.STREAMER, name)
        with _locked(here.parent), _locked(there.parent):  # 원고 → 스트리머 순서로 잡는다
            # 전에 올리다 꺼졌으면 원고 쪽에 지우는 중이라는 표시가 남아 있다(#188).
            resumed = _is_removing(here) and there.exists()
            if not here.exists():
                if resumed:
                    _seen_path(here).unlink()
                    return there
                raise ValueError(f"원고 메모리에 없는 문서예요: {name}")
            _check_removed(_history(there), name)
            mine = _mine(_history(here))
            doc = _parse_memory(here.read_text(encoding="utf-8"), here)
            text = _render_memory(dataclasses.replace(doc, source=source_id))
            # 올린 것이 그대로일 때만 마저 한다. 그 뒤에 누가 고쳤으면 덮지 않는다.
            if there.exists() and not (resumed and there.read_text(encoding="utf-8") == text):
                raise ValueError(
                    f"스트리머 메모리에 이미 '{name}'이 있어요. read_memory로 읽고 합쳐 쓴 뒤 "
                    "원고 메모리의 것은 delete_memory로 지워 주세요."
                )
            _mark_removing(here)
            with _recorded(there, text, "agent", mine):
                _write_seen(there, text)
            with _recorded(here, None, "agent", {}):
                here.unlink()
            _seen_path(here).unlink(missing_ok=True)
        return there

    # 편집자가 웹에서 메모리와 about을 보고, 적고, 고치고, 지우고, 되돌리기(ADR-0028, #232). MCP의 도구로 내보내지 않는다.
    # 자리는 place와 key로 가리킨다: 스트리머 메모리의 key는 스트리머 폴더의 이름, 원고 메모리는 원고 id, 편집자 메모리는 "".

    def see_memory(self, place: MemoryPlace, key: str, name: str) -> dict[str, Any]:
        """문서 하나를 화면에 보여 줄 것과 함께 읽는다. 에이전트가 읽은 것으로 치지 않는다.

        version은 고칠 때 돌려줄 것이고, parts는 지키는 단위마다 지금의 글(`_parts`), mine은 그 가운데 편집자의
        글이다(같은 이름으로 들어 있다. 칸의 글이 이것으로 시작하고, 그 뒤는 에이전트가 덧붙인 것이다). changes는 이 문서가 바뀐 기록이다(`memory_changes`).
        """
        path = self._spot(place, key) / f"{file_name(name)}.md"
        with _reading(path):
            log = _history(path)
            doc = _parse_memory(path.read_text(encoding="utf-8"), path)
        return {
            "name": doc.name,
            "kind": doc.kind,
            "description": doc.description,
            "body": doc.body,
            "source": doc.source,
            **_shown(path, log),
        }

    def memory_changes(self, place: MemoryPlace, key: str) -> list[dict[str, Any]]:
        """이 자리의 문서들이 바뀐 기록 전부, 시간 순. 지운 문서의 것도 있다.

        name은 문서의 파일 이름(.md를 뺀 것), by는 "editor"나 "agent", before와 after는 바뀌기 전과 뒤의 글이다
        (없었거나 지웠으면 None). 이름을 고친 것이면 새 문서에 from, 옛 문서에 to가 있다. can_undo면 지금 되돌릴 수 있다.
        """
        folder = self._spot(place, key)
        if not folder.is_dir():
            return []
        with _locked(folder):
            found = {p for p in folder.glob("*.md")}
            found |= {
                p.with_name(p.name.removesuffix(HISTORY_SUFFIX))
                for p in folder.glob(f"*.md{HISTORY_SUFFIX}")
            }
            changes = [c for p in sorted(found) for c in _changes(p, _history(p))]
        return sorted(changes, key=lambda c: c["at"])

    def edit_memory(
        self, place: MemoryPlace, key: str, name: str | None, doc: MemoryDoc, was: str | None
    ) -> dict[str, Any]:
        """편집자가 새로 적거나(name이 None) 고친다. 빈 칸이 있어도 받는다. 바뀐 칸은 편집자의 글이 된다.

        was는 화면이 마지막으로 본 version(새로 적으면 None)이다. 그 뒤에 바뀌었으면 쓰지 않고 MemoryChanged로 알린다.
        doc.name이 name과 다르면 이름도 고친다. 다른 글의 `[[옛 이름]]`은 고치지 않는다.
        """
        if errors := self._check_memory(doc, blanks=True):
            raise ValueError("문서를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
        folder = self._spot(place, key)
        path = folder / f"{file_name(doc.name)}.md"
        old = path if name is None else folder / f"{file_name(name)}.md"
        with _locked(folder):
            # 대소문자만 고쳤으면 디스크에 따라 같은 파일이다. 옮기고 지우면 문서가 사라진다.
            if old != path and old.exists() and path.exists() and old.samefile(path):
                path = old
            now, log = _text_or_none(old), _history(old)
            if doc.source is None and now is not None:
                with contextlib.suppress(ValueError):  # 머리가 깨진 파일도 고쳐 쓸 수 있다
                    doc = dataclasses.replace(doc, source=_parse_memory(now, old).source)
            text = _render_memory(doc)
            if old == path:
                if now != text:  # 같으면 쓰다 꺼진 뒤에 다시 부른 것이다
                    _check_version(old, was)
                    with _recorded(path, text, "editor", _edited(path, log, text)):
                        _write_text(path, text)
            else:
                # 새 이름으로 다 쓴 뒤에 옛것을 지운다. 그 사이에 꺼져도 다시 부르면 마저 한다.
                there = _history(path)
                moved = bool(there) and there[-1].get("from") == old.stem
                if not (moved and there[-1]["text"] == text):
                    _check_version(old, was)
                    if now is None:
                        raise ValueError(f"없는 문서예요: {name}")
                    if path.exists():
                        raise ValueError(f"'{doc.name}'이 이미 있어요. 다른 이름으로 적어 주세요.")
                    with _recorded(
                        path, text, "editor", _edited(old, log, text), **{"from": old.stem}
                    ):
                        _write_text(path, text)
                if now is not None:
                    _check_version(old, was)
                    with _recorded(old, None, "editor", {}, to=path.stem):
                        old.unlink()
        return self.see_memory(place, key, path.stem)

    def remove_memory(self, place: MemoryPlace, key: str, name: str, was: str) -> None:
        """편집자가 지운다. 에이전트는 이 이름을 다시 쓰지 못하고, 편집자가 다시 적거나 되돌리면 풀린다."""
        _remove(self._spot(place, key) / f"{file_name(name)}.md", was)

    def undo_memory(
        self, place: MemoryPlace, key: str, name: str, change: str, since: str | None = None
    ) -> None:
        """바뀐 것 하나를 되돌린다(change는 기록의 id). 되돌린 것도 기록이라 다시 되돌릴 수 있다.

        그 뒤에 또 바뀌었으면 덮어쓰지 않고 MemoryChanged로 알린다. 이름을 고친 것이면 옛 이름으로 돌아간다.
        since를 주면 그 기록부터 change까지를 한꺼번에 되돌린다(찾기 하나가 여러 번 고친 문서). 그 사이에
        editor의 기록이 있으면 MemoryChanged로 알린다.
        """
        _undo(self._spot(place, key) / f"{file_name(name)}.md", change, since)

    def see_about(self, streamer: str) -> dict[str, Any] | None:
        """streamer(스트리머 폴더의 이름)를 소개하는 글. text 말고는 `see_memory`와 같다. 글이 없으면 None."""
        path = self.workspace.streamer_folder(streamer) / ABOUT_FILE
        if not path.exists():
            return None
        with _reading(path):
            log = _history(path)
            return {"text": path.read_text(encoding="utf-8"), **_shown(path, log)}

    def about_changes(self, streamer: str) -> list[dict[str, Any]]:
        """소개하는 글이 바뀐 기록. 모양은 `memory_changes`와 같고, 지운 뒤에도 남는다."""
        path = self.workspace.streamer_folder(streamer) / ABOUT_FILE
        if not path.parent.is_dir():
            return []
        with _locked(path.parent):
            return _changes(path, _history(path))

    def write_about(self, streamer: str, text: str, was: str | None, by: str = "editor") -> None:
        """소개하는 글을 통째로 쓴다. was는 마지막으로 본 version이고, 그 뒤에 바뀌었으면 MemoryChanged로 알린다.

        by가 "editor"면 바뀐 문단(제목 하나와 그 아래 글)이 편집자의 글이 된다. "agent"면 편집자의 글을 빼거나
        바꾸지 못하고 문단 뒤에 덧붙이기만 한다.
        """
        _check_by(by)
        if not text.strip():
            raise ValueError("글이 비어 있어요")
        text = _plain_lines(text).strip("\n") + "\n"
        path = self.workspace.streamer_folder(streamer) / ABOUT_FILE
        with _locked(path.parent):
            log = _history(path)
            if _text_or_none(path) == text:
                return
            if by == "agent":
                _check_removed(log, "about")
                _check_mine(_mine(log), _parts(path, text))
            _check_version(path, was)
            mine = _mine(log) if by == "agent" else _edited(path, log, text)
            with _recorded(path, text, by, mine):
                _write_text(path, text)

    def remove_about(self, streamer: str, was: str) -> None:
        """편집자가 소개하는 글을 지운다."""
        _remove(self.workspace.streamer_folder(streamer) / ABOUT_FILE, was)

    def undo_about(self, streamer: str, change: str) -> None:
        """소개하는 글이 바뀐 것 하나를 되돌린다. `undo_memory`와 같다."""
        _undo(self.workspace.streamer_folder(streamer) / ABOUT_FILE, change)

    def _spot(self, place: MemoryPlace, key: str) -> Path:
        match MemoryPlace(place):
            case MemoryPlace.STREAMER:
                return self.workspace.streamer_folder(key) / MEMORY_DIR
            case MemoryPlace.EDITOR:
                return self.workspace.editor_memory_dir()
            case MemoryPlace.SOURCE:
                return self._memory_dir(key, MemoryPlace.SOURCE)

    def _places(self, source_id: str) -> list[MemoryPlace]:
        """이 원고가 쓰는 자리. 채널을 모르면(소리를 받는 중이거나 전에 넣은 파일과 유튜브) 스트리머 메모리가 없다."""
        source = self.read_source(source_id)
        known = source.platform and source.channel
        return [p for p in MemoryPlace if known or p is not MemoryPlace.STREAMER]

    def _memory_dir(self, source_id: str, place: MemoryPlace) -> Path:
        source = self.read_source(source_id)
        match MemoryPlace(place):
            case MemoryPlace.SOURCE:
                return self.workspace.source_dir(source_id) / MEMORY_DIR
            case MemoryPlace.EDITOR:
                return self.workspace.editor_memory_dir()
            case MemoryPlace.STREAMER:
                if not source.platform or not source.channel:
                    raise ValueError(
                        "아직 채널을 모르는 원고라 스트리머 메모리를 쓸 수 없어요. "
                        "방송을 받는 중이면 다 받은 뒤에 다시 해 주세요."
                    )
                return self.workspace.streamer_dir(source.platform, source.channel) / MEMORY_DIR

    def _memory_path(self, source_id: str, place: MemoryPlace, name: str) -> Path:
        return self._memory_dir(source_id, place) / f"{file_name(name)}.md"

    def _docs(self, folder: Path, place: MemoryPlace) -> list[tuple[MemoryEntry, MemoryDoc]]:
        docs = [
            _parse_memory(t, p) for p in folder.glob("*.md") if (t := _text_or_none(p)) is not None
        ]
        return sorted(
            ((MemoryEntry(place, d.name, d.kind, d.description), d) for d in docs),
            key=lambda x: (x[0].kind, x[0].name),
        )

    def _guard(self, path: Path, reread: str = "read_memory", reader: str = "") -> None:
        """reader가 마지막으로 읽거나 쓴 뒤에 파일이 바뀌었거나 지워졌으면 멈춘다. reread는 다시 읽는 도구 이름.

        편집자가 직접 고친 것도, 다른 에이전트가 쓴 것도(후보는 reader마다 따로 본다, ADR-0015) 여기서 걸린다.
        """
        if not _is_seen(path, reader):
            what = "직접 고쳤어요" if path.exists() else "지웠어요"
            raise ValueError(
                f"편집자가 이 파일을 {what}(나눠 읽으면 다른 에이전트가 썼을 수도 있어요). "
                "덮어쓰지 않으려고 멈췄어요. 다른 것이면 이름을 바꿔 쓰고, "
                f"이것을 고치는 것이면 {reread}로 다시 읽고 그 위에 고쳐 써 주세요."
            )

    def _check_memory(self, doc: MemoryDoc, blanks: bool = False) -> list[str]:
        """고칠 것을 말로 돌려준다. blanks면 한 줄 설명과 칸이 비어 있어도 된다(편집자가 쓸 때)."""
        errors: list[str] = []
        for what, value in [("이름", doc.name), ("한 줄 설명", doc.description)]:
            empty = not value.strip() and not (blanks and what == "한 줄 설명")
            if empty or len(value.splitlines()) > 1 or value.endswith(("\n", "\r")):
                errors.append(f"{what}은 비우지 말고 한 줄로 써 주세요: {value!r}")
        if "[[" in doc.name or "]]" in doc.name:
            errors.append(f"이름에 [[ ]]를 쓸 수 없어요: {doc.name}")
        try:
            kind = MemoryKind(doc.kind)
        except ValueError:
            kinds = ", ".join(MemoryKind)
            return [*errors, f"종류는 {kinds} 중 하나예요: {doc.kind}"]
        if blanks:
            return errors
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

    # 후보(ADR-0012, ADR-0025)

    def write_candidate(self, source_id: str, candidate: Candidate, reader: str = "") -> Candidate:
        """후보 쓰기(새로 쓰거나 고치기). 이름이 같은 후보를 통째로 바꾼다. 줄 번호로만 가리킨다.

        검사: 후보 템플릿(작업 폴더 templates/candidate.md)의 칸(`## 칸 이름`)이 body에 다 있고 비어 있지
        않은가(까닭을 못 대면 "모름"), 줄 범위가 받아쓰기에 있는가, 인용이 그 원문에 있는가.
        틀리면 쓰지 않고 틀린 것을 모두 알려 준다.
        `[[이름]]`이 가리키는 메모리 문서나 후보가 없으면 받되 missing_links로 알려 준다.
        넣을지 망설인 장면이면 unsure를 true로 준다. 처음 쓸 때 정한 것이 고쳐 써도 남는다.
        편집자의 판정(used)은 여기서 바뀌지 않는다. mark_used로 남긴다.
        돌려준 후보에는 시각, 링크, 구간에서 잰 숫자가 채워져 있다.
        편집자가 파일을 직접 고치거나 지웠으면 덮어쓰지 않는다. read_candidate로 다시 읽은 뒤 쓴다.
        reader는 쓰는 에이전트의 이름이다(나눠 읽을 때 claim_piece에 준 이름. 혼자 읽으면 안 준다).
        다른 reader가 쓴 후보나, 읽은 뒤에 남이 고친 후보는 덮지 않는다. read_candidate로 읽은 뒤 쓴다.
        """
        reader = _reader(reader)
        lines = self._transcript(source_id)
        if candidate.quote is not None and not candidate.quote.strip():
            candidate = dataclasses.replace(candidate, quote=None)
        people = list(dict.fromkeys(candidate.people))
        candidate = dataclasses.replace(candidate, people=people)
        persons = {e.name for e in self.read_memory_index(source_id) if e.kind == MemoryKind.PERSON}
        errors = [
            f"나오는 사람 {p!r}의 person 문서가 메모리에 없어요. 있는 이름만 쓰거나, 모르면 비워 두세요"
            for p in people
            if p not in persons or "," in p
        ]
        errors += self._check_candidate(candidate) + _check_span(
            lines, candidate.lines, candidate.quote
        )
        if errors:
            raise ValueError("후보를 쓰지 않았어요. 고칠 것:\n" + "\n".join(errors))
        path = self.workspace.candidate_path(source_id, candidate.name)
        with _locked(path.parent):
            kept = (
                _parse_candidate(path.read_text(encoding="utf-8"), path) if path.exists() else None
            )
            if kept and (
                kept.lines.last < candidate.lines.first or candidate.lines.last < kept.lines.first
            ):
                # 여러 에이전트가 나눠 읽으면 다른 장면에 같은 이름을 붙일 수 있다. 덮어쓰면 앞 후보를 잃는다.
                raise ValueError(
                    f"이름이 같은 다른 후보가 있어요({_span(kept.lines)}). 다른 장면이면 이름을 바꿔 쓰고, "
                    "이 후보의 구간을 옮기는 것이면 delete_candidate로 지운 뒤 다시 써 주세요."
                )
            self._guard(path, "read_candidate", reader)
            # 제목과 group도 여기서 바뀌지 않는다. 도구 설명은 찾는 동안 읽히니 거기에는 적지 않는다(ADR-0012).
            candidate = dataclasses.replace(
                candidate,
                unsure=kept.unsure if kept else candidate.unsure,
                sifted=kept.sifted if kept else False,
                used=kept.used if kept else None,
                title=kept.title if kept else None,
                group=kept.group if kept else None,
            )
            number = None
            last = _last_number(self.workspace.source_dir(source_id))
            if last is not None and _number_in(_text_or_none(path) or "") is None:
                # 다 찾은 뒤에 더했다. 쓰다 꺼져도 같은 number를 두 번 주지 않게 먼저 적는다.
                number = last + 1
                _write_text(self.workspace.source_dir(source_id) / LAST_NUMBER_FILE, str(number))
            return self._save_candidate(source_id, candidate, True, reader, number)

    def _save_candidate(
        self,
        source_id: str,
        candidate: Candidate,
        seen: bool,
        reader: str = "",
        number: int | None = None,
    ) -> Candidate:
        """후보 파일을 쓴다. seen이 False면(제목, group, 판정처럼 칸 하나만 바꿀 때) 편집자가 고쳐 둔 파일은 읽지 않은 채로 둔다.

        읽은 표시는 reader의 것만 고친다. 다른 reader는 다시 읽어야 이 후보를 고쳐 쓸 수 있다.
        파일에 적혀 있던 number와 옛 칸(_KEPT_HEAD)은 그대로 옮겨 적는다. number를 주면 새로 붙인다.
        """
        path = self.workspace.candidate_path(source_id, candidate.name)
        clean = seen or not path.exists()
        filled = self._filled(source_id, candidate)[0]
        text = _render_candidate(filled, _kept_head(path))
        if number is not None:
            text = _with_number(text, number)
        path.parent.mkdir(parents=True, exist_ok=True)
        if clean:
            _write_seen(path, text, reader)
        else:
            _write_kept(path, text)
        return filled

    def read_candidate(self, source_id: str, name: str, reader: str = "") -> Candidate:
        """후보 읽기. 편집자가 직접 고친 파일도 고친 그대로 읽는다. 읽었으니 이 위에 써도 된다.

        reader는 write_candidate에 줄 이름과 같게 준다(나눠 읽을 때만). 그 reader가 읽은 것으로 남는다.
        """
        reader = _reader(reader)
        path = self.workspace.candidate_path(source_id, name)
        if not path.parent.is_dir():  # 읽기만 하는데 폴더를 만들지 않는다
            raise ValueError(f"없는 후보예요: {name}")
        with _locked(path.parent):
            if not path.exists():
                # 지운 것을 봤으니 다시 써도 된다.
                _seen_path(path, reader).unlink(missing_ok=True)
                raise ValueError(f"없는 후보예요: {name}")
            text = path.read_text(encoding="utf-8")
            candidate = _parse_candidate(text, path)
            if _is_edited(path):  # 읽은 표시를 새로 적으면 고쳤다는 것을 알 수 없게 된다
                _write_text(_edited_path(path), "")
            _write_text(_seen_path(path, reader), _sha(text))
        return self._filled(source_id, candidate)[0]

    def delete_candidate(self, source_id: str, name: str, reader: str = "") -> None:
        """후보 지우기. 편집자나 다른 에이전트가 고친 후보는 read_candidate로 다시 읽은 뒤 지운다.

        reader는 write_candidate에 준 이름과 같게 준다(나눠 읽을 때만).
        """
        reader = _reader(reader)
        path = self.workspace.candidate_path(source_id, name)
        if not path.exists():
            raise ValueError(f"없는 후보예요: {name}")
        with _locked(path.parent):
            self._guard(path, "read_candidate", reader)
            path.unlink()
            for mark in path.parent.glob(glob.escape(path.name) + ".seen*"):
                mark.unlink(missing_ok=True)

    def list_candidates(
        self,
        source_id: str,
        group: str | None = None,
        first: int = 1,
        count: int | None = None,
    ) -> list[Candidate]:
        """후보 목록: 원고에 나온 순서(시작 줄)대로. group을 주면 거기에 든 후보만 준다.

        first번째(1부터)부터 count개를 준다. count를 안 주면 끝까지 다 준다. 후보가 많으면 나눠 받는다.
        머리가 깨진 후보 파일은 건너뛴다(read_progress의 broken과 raw의 broken에 나온다).
        """
        if first < 1 or (count is not None and count < 1):
            raise ValueError(f"first와 count는 1부터예요: {first}, {count}")
        found = [c for c in self._filled(source_id) if group is None or c.group == group]
        found.sort(key=lambda c: (c.lines.first, c.lines.last, c.name))
        return found[first - 1 : None if count is None else first - 1 + count]

    def title_candidates(self, source_id: str, titles: dict[str, str]) -> None:
        """title 칸만 적기: 후보 이름마다 title을 넘긴다. 이름과 본문은 바뀌지 않고, 넘기지 않은 후보는 그대로다.

        원고를 다 읽고 정리까지 끝난 뒤에만 쓴다. 조각을 읽고 후보를 쓰는 동안에는 쓰지 않는다.
        하나라도 틀리면(없는 후보, 빈 글, 줄바꿈) 아무것도 바꾸지 않고 틀린 것을 모두 알려 준다.
        """
        with self._candidates_locked(source_id):
            found = {c.name: c for c in self._candidates(source_id)}
            errors = [f"없는 후보예요: {name}" for name in sorted(set(titles) - set(found))]
            for name, title in titles.items():
                if len(title.strip().splitlines()) != 1:
                    errors.append(f"{name}: 제목은 비우지 말고 한 줄로 써 주세요: {title!r}")
            if errors:
                raise ValueError("제목을 적지 않았어요. 고칠 것:\n" + "\n".join(errors))
            for name, title in titles.items():
                c = dataclasses.replace(found[name], title=title.strip())
                self._save_candidate(source_id, c, False)

    def accept_candidates(self, source_id: str, names: list[str]) -> None:
        """망설였다는 표시(unsure) 지우기: 넘긴 후보가 하이라이트가 된다. 후보의 다른 것은 바뀌지 않는다.

        편집자가 넣어 달라고 했을 때 쓴다. 거르기(sift_candidates)가 다시 돌리지 않는다. 없는 후보가 있으면 아무것도 바꾸지 않고 알려 준다.
        """
        with self._candidates_locked(source_id):
            found = {c.name: c for c in self._candidates(source_id)}
            missing = sorted(set(names) - set(found))
            if missing:
                raise ValueError(
                    f"없는 후보예요: {', '.join(missing)}. list_candidates로 이름을 봐요"
                )
            for name in dict.fromkeys(names):
                self._save_candidate(
                    source_id, dataclasses.replace(found[name], unsure=False, sifted=True), False
                )

    def sift_candidates(
        self, source_id: str, highlights: list[str], doubts: dict[str, str]
    ) -> list[str]:
        """방송 전체에 놓고 거르기: 후보를 끝까지 다 읽은 뒤 하이라이트로 둘 이름(highlights)과 망설인 것의 이름과 까닭(doubts)을 한 번에 넘긴다.

        망설인 것에는 표시(unsure)와 까닭이 남고, 하이라이트로 둔 것은 표시와 까닭이 지워진다. 지우는 후보는 없다.
        이미 거른 후보(sifted)와 편집자가 받아들이거나 직접 고치거나 판정한 후보는 바꾸지 않고 그 이름을 돌려준다.
        넘기지 않은 후보는 그대로다. 하나라도 틀리면(없는 후보, 양쪽에 든 후보, 빈 까닭) 아무것도 바꾸지 않고 모두 알려 준다.
        """
        with self._candidates_locked(source_id):
            found = {c.name: c for c in self._candidates(source_id)}
            names = [*dict.fromkeys([*highlights, *doubts])]
            errors = [f"없는 후보예요: {n}" for n in names if n not in found]
            errors += [f"한쪽에만 넣어 주세요: {n}" for n in doubts if n in set(highlights)]
            errors += [
                f"{n}: 망설인 까닭은 비우지 말고 한 줄로 써 주세요: {why!r}"
                for n, why in doubts.items()
                if len(why.strip().splitlines()) != 1
            ]
            if errors:
                raise ValueError("거르지 않았어요. 고칠 것:\n" + "\n".join(errors))
            kept: list[str] = []
            for name in names:
                c = found[name]
                edited = _is_edited(self.workspace.candidate_path(source_id, name))
                if c.sifted or c.used is not None or edited:
                    kept.append(name)
                else:
                    body = _with_doubt(c.body, doubts.get(name))
                    c = dataclasses.replace(c, unsure=name in doubts, body=body)
                if not c.sifted:
                    self._save_candidate(source_id, dataclasses.replace(c, sifted=True), False)
            self._number_candidates(
                source_id
            )  # 다 거른 때 붙는다. 도구 설명에는 적지 않는다(ADR-0012).
            return kept

    def group_candidates(self, source_id: str, groups: dict[str, list[str]]) -> None:
        """group 붙이기: group 이름마다 거기에 드는 후보 이름들을 한 번에 넘긴다. 후보의 다른 것은 바뀌지 않는다.

        후보 하나는 group 하나에만 든다. 넘기지 않은 후보의 group은 그대로다. 원고를 다 읽은 뒤에만 쓴다.
        하나라도 틀리면(없는 후보, 두 group에 든 후보, 빈 이름) 아무것도 바꾸지 않고 틀린 것을 모두 알려 준다.
        """
        with self._candidates_locked(source_id):
            found = {c.name: c for c in self._candidates(source_id)}
            errors: list[str] = []
            of: dict[str, str] = {}
            for group, names in groups.items():
                if len(group.strip().splitlines()) != 1:
                    errors.append(f"group 이름은 비우지 말고 한 줄로 써 주세요: {group!r}")
                for name in names:
                    if name not in found:
                        errors.append(f"없는 후보예요: {name}")
                    elif of.setdefault(name, group) != group:
                        errors.append(f"group 하나에만 넣어 주세요: {name} ({of[name]}, {group})")
            if errors:
                raise ValueError("group을 붙이지 않았어요. 고칠 것:\n" + "\n".join(errors))
            for name, group in of.items():
                c = dataclasses.replace(found[name], group=group.strip())
                self._save_candidate(source_id, c, False)

    def _candidates_locked(self, source_id: str) -> contextlib.AbstractContextManager[None]:
        return _locked(self.workspace.candidate_path(source_id, "_").parent)

    def _candidate_files(
        self, source_id: str
    ) -> tuple[list[tuple[Path, str, Candidate]], list[str]]:
        """원고의 후보 파일(자리, 글, 후보)을 그대로 읽는다(런타임이 채우는 칸은 비어 있다). 머리가 깨진 파일은 이름만 모은다."""
        found: list[tuple[Path, str, Candidate]] = []
        broken: list[str] = []
        folder = self.workspace.candidate_path(source_id, "_").parent
        for path in sorted(folder.glob("*.md")):
            # 읽은 표시 파일이다(reader 이름이 .md로 끝나도 후보가 아니다)
            if ".md.seen" in path.name:
                continue
            if (text := _text_or_none(path)) is None:  # 읽기 전에 지워졌다
                continue
            try:
                found.append((path, text, _parse_candidate(text, path)))
            except ValueError:
                broken.append(path.name)
        return found, broken

    def _candidates(self, source_id: str) -> list[Candidate]:
        return [c for _, _, c in self._candidate_files(source_id)[0]]

    def _check_candidate(self, c: Candidate) -> list[str]:
        errors: list[str] = []
        if not c.name.strip() or "\n" in c.name or "[[" in c.name or "]]" in c.name:
            errors.append(f"이름은 비우지 말고 [[ ]] 없이 한 줄로 써 주세요: {c.name!r}")
        # 읽은 표시 파일(<이름>.md.seen…)과 이름이 겹치면 지울 때 남의 후보가 같이 지워진다
        if ".md.seen" in c.name:
            errors.append(f"이름에 '.md.seen'을 넣지 마세요(읽은 표시 파일과 겹쳐요): {c.name!r}")
        if c.quote is not None and (not c.quote.strip() or "\n" in c.quote):
            errors.append(f"인용은 비우지 말고 한 줄로 써 주세요: {c.quote!r}")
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

    def _filled(self, source_id: str, only: Candidate | None = None) -> list[Candidate]:
        """런타임이 채우는 칸을 채운다: 시각, 링크, 잰 숫자, 없는 연결. only를 안 주면 후보 전부."""
        every = self._candidates(source_id)
        lines = self._transcript(source_id)
        source = self.read_source(source_id)
        rows = self._analysis(source_id).measures  # 재료가 바뀌었으면 다시 잰다
        known = {c.name for c in every} | {e.name for e in self.read_memory_index(source_id)}
        if only is not None:
            known.add(only.name)

        def fill(c: Candidate) -> Candidate:
            if c.lines.last > len(lines):  # 편집자가 파일을 고쳐 줄 범위가 틀렸으면 시각을 비운다.
                start = end = link = None
                measures: dict[str, float | None] = {}
            else:
                start, end = lines[c.lines.first - 1].start, lines[c.lines.last - 1].end
                link = _time_link(source, start)
                measures = _measures(rows, start, end)
            return dataclasses.replace(
                c,
                start=start,
                end=end,
                link=link,
                measures=measures,
                missing_links=sorted(_links(c.body) - known),
            )

        return [fill(c) for c in ([only] if only is not None else every)]

    # 지난 클립(ADR-0011)

    def read_clips(self, source_id: str, first: int = 1, count: int = 20) -> PastClips:
        """지난 클립 읽기: 그 채널의 다른 날 방송에서 나온 클립의 제목과 그 구간의 줄인 채팅.

        메모리를 채울 때 읽는다. 스트리머 메모리가 비어 있을 때(그 스트리머의 원고를 처음 넣을 때) 끝까지 읽고,
        그 채널에서 무엇이 클립이 되는지와 되풀이되는 말, 사람을 메모리 문서로 정리한다.
        first번부터 count개씩 준다. total이 전체 개수다. 인기순과 최근순에서 받아 두고(기본 50개씩),
        이 원고에서 나온 클립은 런타임이 빼고 준다. 채널이 없는 원고(파일, 어댑터가 없는 사이트)나 받지 못한 때는
        total이 0이고 note에 까닭이 있다. 그러면 이 단계를 건너뛴다.
        """
        # 위의 글은 도구의 설명이라 그대로 둔다. 읽을지는 메모리가 비었나가 아니라 읽은 적이 있나로 정한다(#246).
        if first < 1 or count < 1:
            raise ValueError(f"first와 count는 1부터예요: {first}, {count}")
        with self._clips_state(source_id) as state:
            if state is not None and self._clips_read(source_id, state):
                note = "이 스트리머의 지난 클립은 전에 읽었어요. 이 단계는 건너뛰어요."
                return PastClips(0, [], note)
        running = self._clips.get(source_id)
        if running:
            running.join()  # 작업이 뒤에서 받는 중이면 같이 받지 않고 기다린다
        path = self.workspace.source_dir(source_id) / CLIPS_FILE
        if not path.exists():
            note = self._fetch_clips(source_id)
            if note:
                return PastClips(0, [], note)
        with open(path, encoding="utf-8") as f:
            rows = [json.loads(row) for row in f]
        if not rows:
            return PastClips(0, [], "이 채널에는 지난 클립이 없어요. 이 단계는 건너뛰어요.")
        if first + count > len(rows):
            with self._clips_state(source_id) as state:
                if state is not None:
                    state.update(source=source_id, read=True)
        clips = [
            PastClip(
                n,
                r["title"],
                r["created"],
                r["duration"],
                _condense([ChatMessage(**m) for m in r["chat"]], r["duration"]),
            )
            for n, r in enumerate(rows, 1)
            if first <= n < first + count
        ]
        return PastClips(len(rows), clips)

    @contextlib.contextmanager
    def _clips_state(self, source_id: str) -> Generator[dict[str, Any] | None]:
        """그 스트리머의 지난 클립을 읽은 기록을 잠그고 준다. 안에서 고치면 나갈 때 쓴다. 채널이 없거나 아직 모르면 None."""
        source = self.read_source(source_id)
        if not (source.platform and source.channel and self._clip_source(source)):
            yield None
            return
        path = self.workspace.streamer_dir(source.platform, source.channel) / PAST_CLIPS_FILE
        with _locked(path.parent):
            saved = _read_json(path) if path.exists() else None
            state: dict[str, Any] = dict(saved or {"source": None, "read": False})
            yield state
            if state != saved:
                _write_json(path, state)

    def _clips_read(self, source_id: str, state: dict[str, Any]) -> bool:
        """이 원고에서 지난 클립을 읽지 않아도 되나. 끝까지 넘겨 보기만 하고 적기 전에 멈춘 것은 읽은 것으로 치지 않는다."""
        by = state["source"]
        if not state["read"] or by is None:
            return False
        if any(self.workspace.node_path(by, "_").parent.glob("*.json")):  # 조각을 읽기 시작했다
            return True
        docs = self._docs(self._memory_dir(source_id, MemoryPlace.STREAMER), MemoryPlace.STREAMER)
        return by != source_id and any(d.source == by for _, d in docs)

    def _clip_source(self, source: Source) -> ClipSource | None:
        return next(
            (
                f
                for f in self.fetchers
                if f.can_fetch(source.location) and isinstance(f, ClipSource)
            ),
            None,
        )

    def _fetch_clips(self, source_id: str) -> str:
        """지난 클립을 받아 원고 폴더에 둔다. 받지 못했으면 파일을 두지 않고 까닭을 돌려준다."""
        source = self.read_source(source_id)
        fetcher = self._clip_source(source)
        if fetcher is None:
            return "채널이 없는 원고라 지난 클립이 없어요. 이 단계는 건너뛰어요."
        try:
            clips = fetcher.past_clips(source, *self.past_clips)
        except Exception as e:  # 클립을 못 받아도 원고는 읽을 수 있다
            return f"지난 클립을 받지 못했어요({str(e).strip()[:200]}). 이 단계는 건너뛰어요."
        _write_text(
            self.workspace.source_dir(source_id) / CLIPS_FILE,
            "".join(json.dumps(dataclasses.asdict(c), ensure_ascii=False) + "\n" for c in clips),
        )
        return ""

    # 작업 돌리기

    def _run(self, job_id: str) -> None:
        folder = self.workspace.source_dir(job_id)
        with open(folder / JOB_LOCK, "w") as lock:
            # ponytail: fcntl이라 맥·리눅스만. 윈도우를 받으면 msvcrt.locking을 더한다.
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return  # 다른 프로세스(앞 세션의 런타임)가 돌리고 있다.
            # job_status가 상태를 읽은 뒤 여기까지 오는 사이에 끝났을 수 있다. 잠근 채로 다시 본다(#261).
            job = self._read_job(job_id)
            if job is None or job.state not in (JobState.QUEUED, JobState.RUNNING):
                return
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
            if self.extractor is None:
                raise RuntimeError("받아쓰기 엔진이 끼워져 있지 않아요")
            if not audio.exists():
                self._save_job(Job(job_id, job_id, JobState.RUNNING, "소리 뽑기"))
                fetcher = next((f for f in self.fetchers if f.can_fetch(source.location)), None)
                if fetcher is None:
                    raise RuntimeError(NOT_A_REPLAY)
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
                if fetched.platform:
                    # 작업 도중 add_source가 스트리머를 바꿨을 수 있어서 지금 파일을 읽어 그 위에 더한다.
                    now = _read_json(folder / SOURCE_FILE)
                    now.update(
                        platform=fetched.platform,
                        channel=fetched.channel,
                        channel_name=fetched.channel_name,
                        title=fetched.title,
                    )
                    # streamer는 보여 주는 이름이다. 메모리는 플랫폼과 채널 id로 잇는다(_memory_dir).
                    now["streamer"] = (
                        now.get("streamer") or fetched.streamer or fetched.channel_name
                    )
                    self._write_source(job_id, now)
                extract_audio(fetched.media, audio)

            clips = self._start_clips(job_id)  # 받아쓰기와 겹쳐 받는다
            last = ""

            def progress(done: float) -> None:
                nonlocal last
                step = f"받아쓰기 {done:.0%}"
                if clips and clips.is_alive():
                    step += ", 지난 클립 받기"
                if step != last:
                    last = step
                    self._save_job(Job(job_id, job_id, JobState.RUNNING, step))

            notes: list[str] = []
            if (
                source.captions_as_transcript
            ):  # 도구의 설명대로 알린다. 다시보기에는 captions가 없다
                notes.append("자막이 없어 받아쓰기 엔진으로 했어요")
            progress(0)
            hints = self._hints(job_id)
            # 굳은 줄은 받아쓰는 대로 남겨, 에이전트가 끝나기 전에 앞 조각부터 읽는다(#77).
            with open(folder / TRANSCRIPT_PARTIAL, "w", encoding="utf-8") as out:
                count = 0

                def keep(found: list[TranscriptLine]) -> None:
                    nonlocal count
                    out.write(_rows(found, count + 1))
                    out.flush()
                    count += len(found)

                lines = self.extractor.transcribe(audio, hints, progress, notes.append, keep)
            _write_text(transcript, _rows(lines, 1))
            (folder / TRANSCRIPT_PARTIAL).unlink(missing_ok=True)
        else:
            notes = []
            clips = self._start_clips(job_id)
        lines = self._transcript(job_id)
        pieces = len(self._pieces(job_id))
        self._analysis(job_id)  # 잰 숫자(measures.jsonl)를 남긴다
        if clips:
            if clips.is_alive():
                self._save_job(Job(job_id, job_id, JobState.RUNNING, "지난 클립 받기"))
            clips.join()
            if clips.error:
                raise clips.error
            if clips.note:
                notes.append(clips.note)
        done = ". ".join([f"끝: 받아쓰기 {len(lines)}줄, 조각 {pieces}개", *notes])
        self._save_job(Job(job_id, job_id, JobState.DONE, done))

    def _start_clips(self, job_id: str) -> _ClipsFetch | None:
        """그 스트리머의 지난 클립을 읽은 적이 없으면 뒤에서 받기 시작한다(ADR-0011, ADR-0028).

        같은 스트리머의 다른 원고가 이미 받아 두었거나 받는 중이면 받지 않는다. 그쪽이 끝까지 읽지 않으면
        이 원고를 찾을 때 read_clips가 받는다.
        """
        path = self.workspace.source_dir(job_id) / CLIPS_FILE
        with self._clips_state(job_id) as state:
            if state is None or path.exists() or self._clips_read(job_id, state):
                return None
            if state["source"] not in (None, job_id):
                return None
            state["source"] = job_id

        def run() -> str:
            note = self._fetch_clips(job_id)
            if (
                note or not path.stat().st_size
            ):  # 읽을 것이 없으니 다음 원고가 다시 받아 보게 내놓는다
                with self._clips_state(job_id) as state:
                    if state and state["source"] == job_id:
                        state["source"] = None
            return note

        fetch = _ClipsFetch(run)
        self._clips[job_id] = fetch
        fetch.start()
        return fetch

    def _hints(self, source_id: str) -> list[str]:
        """힌트를 껐거나 채널을 모르는 원고면 비어 있다."""
        if not self.hints or MemoryPlace.STREAMER not in self._places(source_id):
            return []
        return hint_words(self.read_memory_index(source_id, MemoryPlace.STREAMER))

    def _read_job(self, job_id: str) -> Job | None:
        path = self.workspace.source_dir(job_id) / JOB_FILE
        if not path.exists():
            return None
        data: dict[str, Any] = _read_json(path)
        data["state"] = JobState(data["state"])
        return Job(**data)

    def _save_job(self, job: Job) -> None:
        _write_json(self.workspace.source_dir(job.id) / JOB_FILE, dataclasses.asdict(job))

    # 재료 읽기

    def _transcript(self, source_id: str) -> list[TranscriptLine]:
        """받아쓰기 줄. 받아쓰는 동안은 지금까지 굳은 줄이다(번호와 내용은 끝난 뒤에도 같다)."""
        now = self._lines_now(source_id)
        if now is None:
            raise ValueError(f"받아쓰기가 아직 없어요. 작업 상태를 확인해 주세요: {source_id}")
        return now[0]

    def _lines_now(self, source_id: str) -> tuple[list[TranscriptLine], bool] | None:
        """지금 있는 받아쓰기 줄과 받아쓰기가 끝났는지. 받아쓰기를 시작하기 전이면 None."""
        folder = self.workspace.source_dir(source_id)
        # 끝나는 순간 받는 중 파일이 지워질 수 있어서 끝난 파일을 한 번 더 본다.
        for name, final in [
            (TRANSCRIPT_FILE, True),
            (TRANSCRIPT_PARTIAL, False),
            (TRANSCRIPT_FILE, True),
        ]:
            try:
                text = (folder / name).read_text(encoding="utf-8")
            except FileNotFoundError:
                continue
            # 받아쓰는 동안은 마지막 줄을 쓰는 중일 수 있어서 줄바꿈으로 끝난 줄만 읽는다.
            rows = [r for r in text.splitlines(keepends=True) if r.endswith("\n")]
            return [TranscriptLine(**json.loads(r)) for r in rows], final
        return None

    def _ready(self, lines: list[TranscriptLine], final: bool) -> int:
        """읽을 수 있는 조각 수. 받아쓰는 동안은 뒤에 다음 조각이 시작됐고 받아쓰기가 그 끝에서
        READY_MARGIN초 더 간 조각까지다. 조각은 앞에서부터 잘라서 뒤 줄이 와도 앞 조각의 경계는 바뀌지 않는다."""
        pieces = split_pieces(lines, self.piece_tokens)
        if final:
            return len(pieces)
        end = lines[-1].end if lines else 0.0
        return sum(1 for _ in takewhile(lambda p: p[-1].end + READY_MARGIN <= end, pieces[:-1]))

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
        now = self._lines_now(source_id)
        if now is None:
            raise ValueError(f"받아쓰기가 아직 없어요. 작업 상태를 확인해 주세요: {source_id}")
        lines, final = now
        # 받아쓰는 동안은 준비된 조각이 늘 때만 다시 잰다. 줄이 늘 때마다 재면 후보를 쓸 때마다 느려진다.
        stage = (
            (folder / TRANSCRIPT_FILE).stat().st_mtime_ns if final else -self._ready(lines, False)
        )
        key = (stage, *(p.stat().st_mtime_ns if p.exists() else None for p in (chat, audio)))
        cached = self._analyses.get(source_id)
        if cached is None or cached[0] != key:
            found = Analysis(
                lines,
                self.read_chat(source_id, -math.inf, math.inf),
                self.signals,
                self._loudness(audio),
            )
            _write_text(
                folder / MEASURES_FILE,
                "".join(json.dumps(row) + "\n" for row in found.measures),
            )
            cached = self._analyses[source_id] = (key, found)
        return cached[1]

    def _loudness(self, audio: Path) -> list[float]:
        """소리 크기. 소리 파일이 그대로면 한 번 잰 것을 다시 쓴다(받아쓰는 동안 신호를 여러 번 다시 잰다)."""
        if not audio.exists():
            return []
        mtime = audio.stat().st_mtime_ns
        cached = self._loud.get(audio)
        if cached is None or cached[0] != mtime:
            cached = self._loud[audio] = (mtime, loudness(audio))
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

CANDIDATE_TEMPLATE = """# 후보: 이 구간을 쓸 만할 수 있는 장면으로 따로 적은 것. 칸을 다 채우고, 못 대면 "모름"이라고 적는다.
## 무슨 일
## 왜 재미있나
## 근거
## 앞뒤
"""
"""후보의 기본 템플릿(ADR-0012). `## ` 줄이 칸이고, 작업 폴더에 넣어 준 뒤에는 편집자가 고친 파일을 따른다.

칸마다 적는 것: 무슨 일(있는 그대로 한두 문장), 왜 재미있나(까닭과 그 까닭이 되는 메모리 문서 `[[이름]]`),
근거(채팅, 후원, 소리, 스트리머가 짚음, 편집자 기준), 앞뒤(같이 봐야 하는 곳: 복선, 다른 후보).
"""

_FILTER_KEYS = (
    "name",
    "number",
    "title",
    "group",
    "lines",
    "start",
    "end",
    "link",
    "quote",
    "people",
    "used",
    "file",
    "sections",
    "highlight",
    "unknown",
    "measures",
    "node",
    "transcript",
    "windows",
    "chat",
    "memory",
    "candidate_links",
)
"""filter의 candidates 표에 그대로 올리는 raw의 candidate key. 목록과 묶음은 JSON 글로 올린다."""
_NESTED = ("lines", "measures", "sections")
"""안에 값이 든 key. "measures.chatters"처럼 점으로 이은 열로도 닿는다."""
_LISTS = ("people", "memory", "candidate_links", "transcript", "windows", "chat")
"""여러 값이 든 key. has(people, '별이')와 is_empty(people)로 묻는다."""
_BOOLS = ("used", "highlight", "unknown")
_ABOUT = '"group", title, "sections.무슨 일"의 글(예: "group" LIKE \'%벌칙%\')'
_GOOD = 'highlight(1이면 따로 잘라도 될 장면)나 "group"'
_DROPPED = {
    "tags": _ABOUT,
    "scores": _GOOD,
    "categories": _GOOD,
    "no_match": "unknown(1이면 까닭 모름)",
    "rank": 'start(나온 순서)나 "measures.chat_surge"(채팅이 몰린 정도)',
}
"""CONTRACT_VERSION 9에서 없어진 열과 대신 쓸 것. 옛 filter가 조용히 0개를 내지 않고 이것을 알린다(PRD 0007)."""


def _explain_dropped(error: str) -> str:
    """SQL의 오류가 없어진 열 때문이면 대신 쓸 것을 알리는 글로 바꾼다. 다른 오류는 그대로 둔다."""
    named = re.search(r'no such column: "?([^"]+)', error)
    # c.tags, categories.케미, c.categories.케미처럼 앞에 표의 이름이나 뒤에 안쪽 이름이 붙는다.
    parts = named.group(1).split(" - ")[0].split(".")[:2] if named else []
    gone = next((x for x in parts if x in _DROPPED), None)
    if gone is None or parts[0] in _NESTED:  # "sections.tags"는 템플릿에 없는 칸이다
        return error
    return (
        f"이제 없는 열이에요: {gone}. 대신 쓸 것: {_DROPPED[gone]}. "
        "없어진 다른 열은 docs/filter.md에 있어요."
    )


def _unfold(columns: list[str], values: list[Any]) -> dict[str, Any]:
    """SQL이 돌려준 줄을 raw의 모양으로 되돌린다. raw의 key와 이름이 같은 열은 raw의 값 그대로,
    점으로 이은 열은 안쪽에, 셈해서 만든 열은 붙인 이름 그대로 둔다."""
    out: dict[str, Any] = {}
    whole = set(columns)  # 묶음을 통째로 골랐으면 그 값이 raw 그대로다(SELECT *)
    for column, value in zip(columns, values, strict=True):
        key, dot, inner = column.partition(".")
        if dot and key in _NESTED:
            if key not in whole:
                out.setdefault(key, {})[inner] = value
        elif column in (*_LISTS, *_NESTED) and isinstance(value, str):
            with contextlib.suppress(ValueError):  # 같은 이름으로 셈한 글이면 그대로 둔다
                value = json.loads(value)
            out[column] = value
        elif column in _BOOLS and value in (0, 1):
            out[column] = bool(value)
        else:
            out[column] = value
    return out


def _or[T](value: T | None, default: T) -> T:
    return default if value is None else value


def _scene_time(m: ChatMessage) -> float:
    """채팅의 장면 시각. 잰 숫자와 같은 기준이다: 채팅은 25초(LAG) 당기고 후원은 장면의 원인이라 당기지 않는다."""
    return m.time if m.amount is not None else m.time - LAG


def _runs(numbers: Iterable[int]) -> list[dict[str, int]]:
    """늘어나는 줄 번호들을 이어진 범위 `{first, last}`의 목록으로 묶는다."""
    out: list[dict[str, int]] = []
    for n in numbers:
        if out and out[-1]["last"] == n - 1:
            out[-1]["last"] = n
        else:
            out.append({"first": n, "last": n})
    return out


def _plain(items: list[tuple[str, Any]]) -> dict[str, Any]:
    """메모리 문서를 raw에 넣을 때 읽을 때만 채우는 칸(linked_from, candidates)을 뺀다."""
    return {k: v for k, v in items if k not in {"linked_from", "candidates"}}


def _duration(audio: Path, lines: Sequence[TranscriptLine]) -> float | None:
    """원고 길이(초): 뽑은 소리의 길이. 소리 파일이 없으면 마지막 받아쓰기 줄의 끝, 줄도 없으면 None."""
    if audio.exists():
        with wave.open(str(audio), "rb") as w:
            return w.getnframes() / w.getframerate()
    return lines[-1].end if lines else None


def _unknown(c: Candidate) -> bool:
    """까닭 모름: 까닭 칸을 "모름"으로 시작한 후보. "모름" 뒤에 짐작을 적어 둘 수 있다."""
    return re.match(r"\W*모름(?!\w)", _sections(c.body).get("왜 재미있나", "")) is not None


def _measures(rows: list[dict[str, Any]], start: float, end: float) -> dict[str, float | None]:
    """구간과 겹치는 30초 창의 잰 숫자를 모은다."""
    rows = [r for r in rows if r["start"] < end and r["end"] > start]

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


def _condense(chat: list[ChatMessage], duration: float) -> CondensedChat:
    """클립 하나의 채팅을 조각의 채팅처럼 줄인다(같은 말 묶기, 대표 채팅)."""
    whole = TranscriptLine(1, 0.0, max(duration, 1.0), "")
    return Analysis([whole], chat, ()).condensed(1, 1)


# 후보 파일의 모양. 편집자가 직접 고쳐도 읽을 수 있게 단순하게 둔다. time과 link는 보여 주려고만 적는다.
#
# ---
# name: <이름>
# title: <제목>                   (찾은 뒤에 붙였을 때)
# group: <group 이름>             (찾은 뒤에 붙였을 때)
# lines: 12~15
# time: 0:01:02~0:01:30
# link: <주소>                    (플랫폼 주소일 때)
# quote: <인용>                   (있을 때)
# people: 가짜A, 가짜B            (나오는 사람, 메모리 person 문서 이름. 있을 때)
# unsure: 망설임                  (넣을지 망설였을 때. 줄을 지우면 하이라이트다)
# sifted: 정함                    (방송 전체에 놓고 걸렀거나 편집자가 받아들였을 때. 거르기가 다시 돌리지 않는다)
# used: 씀                        (편집자가 썼으면 "씀", 뺐으면 "뺌")
# ---
#
# <템플릿의 칸>
#
# 머리의 끝에는 number(다 찾은 뒤에 붙는다)와, 전에 찾은 후보면 옛 칸이 더 있을 수 있다. `Candidate`로 읽지 않고,
# 고쳐 쓸 때 그대로 옮겨 적는다(_KEPT_HEAD). number를 `Candidate`에 두면 agent가 받는 도구의 모양이 바뀐다.

_KEPT_HEAD = ("tags", "scores", "no_match", "rank", "number")


def _head(text: str) -> list[str]:
    return text.split("\n---", 1)[0].split("\n")


def _kept_head(path: Path) -> list[str]:
    """후보 파일의 머리에서 그대로 옮겨 적을 줄들. 파일이 없으면 빈 목록이다."""
    return [x for x in _head(_text_or_none(path) or "") if x.split(":", 1)[0] in _KEPT_HEAD]


def _number_in(text: str) -> int | None:
    """후보 파일의 머리에 적힌 number. 없거나 숫자가 아니면 None."""
    found = (re.fullmatch(r"number: *([1-9][0-9]*) *", x) for x in _head(text))
    return next((int(m[1]) for m in found if m), None)


def _with_number(text: str, number: int) -> str:
    """머리의 끝에 number를 적는다. 다른 글은 한 글자도 바꾸지 않는다(편집자가 고친 파일일 수 있다)."""
    head, rest = text.split("\n---", 1)
    lines = [x for x in head.split("\n") if not x.startswith("number:")]
    return "\n".join([*lines, f"number: {number}"]) + "\n---" + rest


def _last_number(folder: Path) -> int | None:
    """폴더에서 마지막으로 준 number. 아직 준 적이 없으면 None."""
    text = _text_or_none(folder / LAST_NUMBER_FILE)
    return None if text is None else int(text)


def _born(folder: Path) -> float:
    """source를 넣은 때: 폴더가 생긴 시각. number가 없던 때 넣은 source의 순서를 정할 때만 쓴다."""
    # ponytail: 리눅스에는 생긴 시각이 없어 바뀐 시각으로 어림한다. 넣은 때를 적어 두지 않아서 이보다 정확할 수 없다.
    stat = folder.stat()
    return getattr(stat, "st_birthtime", stat.st_mtime)


def _render_candidate(c: Candidate, old: Sequence[str] = ()) -> str:
    head = [f"name: {c.name}"]
    if c.title is not None:
        head.append(f"title: {c.title}")
    if c.group is not None:
        head.append(f"group: {c.group}")
    head.append(f"lines: {c.lines.first}~{c.lines.last}")
    if c.start is not None and c.end is not None:
        head.append(f"time: {_clock(c.start)}~{_clock(math.ceil(c.end))}")
    if c.link:
        head.append(f"link: {c.link}")
    if c.quote is not None:
        head.append(f"quote: {c.quote}")
    if c.people:
        head.append("people: " + ", ".join(c.people))
    if c.unsure:
        head.append(f"unsure: {_UNSURE}")
    if c.sifted:
        head.append(f"sifted: {_SIFTED}")
    if c.used is not None:
        head.append(f"used: {_USED[c.used]}")
    return "---\n" + "\n".join([*head, *old]) + "\n---\n\n" + c.body.strip("\n") + "\n"


_USED = {True: "씀", False: "뺌"}
_UNSURE = "망설임"
_SIFTED = "정함"


def _parse_candidate(text: str, path: Path) -> Candidate:
    lines = text.split("\n")
    try:
        end = lines.index("---", 1) if lines[0] == "---" else -1
        head = dict(line.split(": ", 1) for line in lines[1:end] if line.strip())
        first, last = head["lines"].split("~")
        return Candidate(
            name=head["name"],
            lines=LineRange(int(first), int(last)),
            body="\n".join(lines[end + 1 :]).strip("\n"),
            quote=head.get("quote"),
            people=[n.strip() for n in head.get("people", "").split(",") if n.strip()],
            unsure={_UNSURE: True}[head["unsure"].strip()] if "unsure" in head else False,
            sifted={_SIFTED: True}[head["sifted"].strip()] if "sifted" in head else False,
            used={v: k for k, v in _USED.items()}[head["used"].strip()] if "used" in head else None,
            title=head.get("title", "").strip() or None,
            group=head.get("group", "").strip() or None,
        )
    except (ValueError, KeyError) as e:
        raise ValueError(f"후보 파일의 머리(name, lines)를 읽을 수 없어요: {path}") from e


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
            out.setdefault(current, "")
        elif current is not None:
            out[current] += line + "\n"
    return out


def candidate_field(c: Candidate, key: str) -> Any:
    """swap_candidates의 칸 하나의 값. 본문에 없는 칸이면 None."""
    if not key.startswith("## "):
        return getattr(c, key)
    lines, at, end = _section_span(c.body, key)
    return None if at is None else "\n".join(lines[at:end])


def _section_span(body: str, head: str) -> tuple[list[str], int | None, int]:
    """본문의 줄들과, head("## 칸 이름") 아래 글의 자리. 앞뒤의 빈 줄은 뺀다. 칸이 없으면 자리는 None이다."""
    lines = body.split("\n")
    at = next((i for i, x in enumerate(lines, 1) if x.strip() == head), None)
    if at is None:
        return lines, None, 0
    end = next((i for i in range(at, len(lines)) if lines[i].startswith("## ")), len(lines))
    while at < end and not lines[at].strip():
        at += 1
    while end > at and not lines[end - 1].strip():
        end -= 1
    return lines, at, end


def _with_section(body: str, head: str, text: str) -> str:
    """칸 하나의 글만 바꾼다. 다른 글은 한 글자도 바꾸지 않는다."""
    lines, at, end = _section_span(body, head)
    if at is None:
        raise ValueError(f"없는 칸이에요: {head}")
    if not text.strip() or any(x.startswith("## ") for x in text.split("\n")):
        raise ValueError(f"'{head}' 칸은 비우지 말고 '## ' 줄 없이 써 주세요")
    return "\n".join([*lines[:at], *text.split("\n"), *lines[end:]])


def _with_doubt(body: str, why: str | None) -> str:
    """본문의 "망설인 까닭:" 줄을 지우고, why가 있으면 "왜 재미있나" 칸의 끝에 새로 적는다. 그 칸이 없으면 본문 끝에 적는다."""
    lines = re.sub(r"\s*망설인 까닭:[^\n]*", "", body).split("\n")
    if why is None:
        return "\n".join(lines)
    at = next((i for i, x in enumerate(lines) if x.strip() == "## 왜 재미있나"), len(lines))
    end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    while end and not lines[end - 1].strip():
        end -= 1
    return "\n".join([*lines[:end], f"망설인 까닭: {why.strip()}", *lines[end:]])


def _render_memory(doc: MemoryDoc) -> str:
    head = [f"name: {doc.name}", f"kind: {doc.kind}", f"description: {doc.description}"]
    if doc.source:
        head.append(f"source: {doc.source}")
    return "---\n" + "\n".join(head) + "\n---\n\n" + _plain_lines(doc.body).strip("\n") + "\n"


def _plain_lines(text: str) -> str:
    """줄바꿈을 \\n으로 맞춘다. 파일에서 읽으면 \\r이 \\n으로 바뀌어서, 두면 쓴 것과 읽은 것이 달라 보인다."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _parse_memory(text: str, path: Path) -> MemoryDoc:
    lines = text.split("\n")
    try:
        end = lines.index("---", 1) if lines[0] == "---" else -1
        # 한 줄 설명이 비면 "description:"만 남을 수 있다
        pairs = (line.split(":", 1) for line in lines[1:end] if line.strip())
        head = {k: v.removeprefix(" ") for k, v in pairs}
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


def _titled(body: str) -> dict[str, str]:
    """본문을 제목 하나와 그 아래 글로 나눈다. 이름은 `## 제목`이고, 첫 제목 앞의 글은 ""다."""
    first = "\n".join(takewhile(lambda x: not x.startswith("## "), body.splitlines())).strip("\n")
    parts = {"": first} if first else {}
    return parts | {f"## {k}": v.strip("\n") for k, v in _sections(body).items()}


def _appended(a: str, b: str) -> str:
    # 줄 경계에서 비교한다(줄 120에 줄 12가 들어 있지 않다)
    if not b.strip() or f"\n{b}\n" in f"\n{a}\n":
        return a
    return f"{a}\n{b}" if a.strip() else b


def _merged(
    old: str, old_mine: dict[str, str], new: str, new_mine: dict[str, str]
) -> tuple[str, dict[str, str]]:
    """본문의 칸마다 새 글을 뒤에 이어 붙인다(첫 칸 앞의 글도). 줄째로 이미 그대로 있는 글은 다시 붙이지 않는다.

    편집자의 글은 칸의 맨 앞에 모은다. 그래야 어디까지가 편집자의 글인지 하나로 말할 수 있다.
    """
    was, add = _titled(old), _titled(new)
    out: list[str] = []
    mine = new_mine | old_mine
    for k in sorted(was | add, key=bool):  # 첫 제목 앞의 글이 맨 앞이다
        a, b = old_mine.get(k, ""), new_mine.get(k, "")
        text = owned = _appended(a, b)
        for rest in (was.get(k, "").removeprefix(a), add.get(k, "").removeprefix(b)):
            text = _appended(text, rest.strip("\n"))
        if k in mine:
            mine[k] = owned
        out.append(f"{k}\n{text}" if k else text)
    if "name" in mine and "name" not in old_mine:
        del mine["name"]  # 합쳐서 없어진 문서의 이름이다
    return "\n".join(out), mine


# 메모리 문서와 about의 바뀐 기록(ADR-0028). 문서 옆의 `<이름>.md.history`에 바뀐 것마다 한 줄이다:
# id, by, at, text(바뀐 뒤의 글, 지웠으면 null), mine(그때 편집자의 글, `_parts`의 이름마다). 전의 글은 앞줄의 text다.
# 아래 것들은 모두 폴더의 잠금을 잡고 부른다.
# ponytail: 바뀔 때마다 기록을 통째로 다시 쓰고 줄이지 않는다. 문서가 작아서다. 커지면 옛 줄을 덜어 낸다.


class MemoryChanged(ValueError):
    """마지막으로 본 뒤에 문서가 또 바뀌어서 덮어쓰지 않았다."""

    def __init__(self) -> None:
        super().__init__("그 뒤에 글이 또 바뀌어서 덮어쓰지 않았어요. 지금 글을 다시 봐 주세요.")


def _history_path(path: Path) -> Path:
    return path.with_name(path.name + HISTORY_SUFFIX)


def _write_history(path: Path, log: list[dict[str, Any]]) -> None:
    rows = "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in log)
    _write_text(_history_path(path), rows)


def _change(by: str, text: str | None, mine: dict[str, str], **more: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex[:12], "by": by, "at": _now(), "text": text, "mine": mine, **more}


def _history(path: Path) -> list[dict[str, Any]]:
    """바뀐 기록. 런타임 밖에서 바뀐 것이 있으면 편집자가 직접 고친 것으로 더해 남긴다."""
    log = saved = _read_comments(_history_path(path))
    now = _text_or_none(path)
    if log and log[-1].get("pending"):  # 쓰다 꺼졌다. 쓰기 전이면 없던 일이고, 아니면 쓴 것이다
        before = log[-2]["text"] if len(log) > 1 else None
        last = {k: v for k, v in log[-1].items() if k != "pending"}
        log = log[:-1] if now == before != last["text"] else [*log[:-1], last]
    if not log:
        # 기록이 없던 때의 문서. 읽은 표시와 다르면 편집자가 고쳤는데 어디인지는 모르니, 모두 편집자의 글로 본다.
        if not _is_seen(path):
            log = [_change("editor", now, _parts(path, now), base=True)]
        elif now is not None:
            log = [_change("agent", now, {}, base=True)]
    elif log[-1]["text"] != now:
        log = [*log, _change("editor", now, _edited(path, log, now))]
    if log != saved:
        if now is not None and (not saved or len(log) > len(saved)):
            log[-1]["at"] = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(
                timespec="seconds"
            )
        _write_history(path, log)
    return log


def _mine(log: list[dict[str, Any]]) -> dict[str, str]:
    return log[-1]["mine"] if log else {}


def _parts(path: Path, text: str | None) -> dict[str, str]:
    """글을 지키는 단위로 나눈다: 메모리 문서는 머리의 세 줄과 칸마다, about은 문단마다."""
    if text is None:
        return {}
    if path.name == ABOUT_FILE and path.parent.name != MEMORY_DIR:
        return _titled(text)
    try:
        doc = _parse_memory(text, path)
    except ValueError:  # 편집자가 머리를 깨뜨린 문서도 지킨다
        return _titled(text)
    head = {"name": doc.name, "kind": str(doc.kind), "description": doc.description}
    return head | _titled(doc.body)


def _edited(path: Path, log: list[dict[str, Any]], text: str | None) -> dict[str, str]:
    """편집자가 text로 고친 뒤의 편집자의 글. 바뀐 칸은 통째로 편집자의 것이 되고 안 바뀐 칸은 그대로다."""
    was, mine = _parts(path, log[-1]["text"] if log else None), _mine(log)
    now = _parts(path, text)
    return {
        k: v if was.get(k) != v else mine[k] for k, v in now.items() if was.get(k) != v or k in mine
    }


def _check_mine(mine: dict[str, str], new: dict[str, str]) -> None:
    """에이전트가 쓸 글에 편집자의 글이 그대로 있는지 본다. 칸과 문단은 뒤에 덧붙일 수 있고 머리는 그대로여야 한다."""

    def kept(k: str, v: str) -> bool:
        if k and not k.startswith("## "):
            return new.get(k) == v
        return k in new and (not v or f"{new[k]}\n".startswith(f"{v}\n")) or (not k and not v)

    if lost := [f"{k or '첫머리'}: {v}" for k, v in mine.items() if not kept(k, v)]:
        raise ValueError(
            "편집자가 쓴 글은 빼거나 바꿀 수 없어서 쓰지 않았어요. "
            "아래 글을 그대로 두고, 더할 것은 그 칸에서 이 글 바로 뒤에 덧붙여 주세요:\n"
            + "\n".join(lost)
        )


def _check_removed(log: list[dict[str, Any]], name: str) -> None:
    if log and log[-1]["text"] is None and log[-1]["by"] == "editor":
        raise ValueError(
            f"편집자가 '{name}'을 지웠어요. 다시 적지 않아요. 꼭 있어야 하면 편집자에게 물어봐 주세요."
        )


def _check_version(path: Path, was: str | None) -> None:
    if (None if (now := _text_or_none(path)) is None else _sha(now)) != was:
        raise MemoryChanged


@contextlib.contextmanager
def _recorded(
    path: Path, text: str | None, by: str, mine: dict[str, str], **more: Any
) -> Generator[None]:
    """안에서 path를 text로 바꾼다(None이면 지운다). 바꾸기 전에 기록부터 해서, 어디서 꺼져도 전의 글과 표시가 남는다."""
    log = _history(path)
    if (log[-1]["text"] if log else None) == text and _mine(log) == mine:
        yield
        return
    change = _change(by, text, mine, **more)
    _write_history(path, [*log, {**change, "pending": True}])
    yield
    _write_history(path, [*log, change])


@contextlib.contextmanager
def _reading(path: Path) -> Generator[None]:
    """있는 문서를 잠그고 읽는다. 읽기만 하는데 폴더를 만들지 않는다."""
    if not path.parent.is_dir():
        raise ValueError(f"없는 문서예요: {path.stem}")
    with _locked(path.parent):
        if not path.exists():
            _history(path)
            raise ValueError(f"없는 문서예요: {path.stem}")
        yield


def _shown(path: Path, log: list[dict[str, Any]]) -> dict[str, Any]:
    text = log[-1]["text"]
    return {
        "version": _sha(text),
        "parts": _parts(path, text),
        "mine": _mine(log),
        "changes": _changes(path, log),
    }


def _changes(path: Path, log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """화면에 줄 기록. 기록이 없던 때부터 있던 글은 바뀐 것이 아니라 뺀다."""
    return [
        {
            "id": e["id"],
            "name": path.stem,
            "by": e["by"],
            "at": e["at"],
            "before": log[n - 1]["text"] if n else None,
            "after": e["text"],
            "can_undo": n == len(log) - 1 and "to" not in e,
            **{k: e[k] for k in ("from", "to", "undo") if k in e},
        }
        for n, e in enumerate(log)
        if not e.get("base")
    ]


def _remove(path: Path, was: str) -> None:
    with _reading(path):
        _history(path)
        _check_version(path, was)
        with _recorded(path, None, "editor", {}):
            path.unlink()


def _undo(path: Path, change: str, since: str | None = None) -> None:
    if not path.parent.is_dir():
        raise ValueError(f"없는 문서예요: {path.stem}")
    with _locked(path.parent):
        log = _history(path)
        if not any(e["id"] == change and not e.get("base") for e in log):
            raise ValueError("없는 기록이에요")
        last = log[-1]
        if last.get("undo") == change:
            return  # 되돌리다 꺼진 뒤에 다시 부른 것이다
        if last["id"] != change:
            raise MemoryChanged
        if "to" in last:
            raise ValueError(f"이름을 고친 문서예요. '{last['to']}'에서 되돌려 주세요.")
        if "from" in last:
            # 이름을 되돌린다. 옛 이름으로 다 쓴 뒤에 지금 것을 지운다.
            old = path.with_name(f"{last['from']}.md")
            there = _history(old)
            if not (there and there[-1].get("undo") == change):
                if not there or there[-1].get("to") != path.stem:
                    raise MemoryChanged
                back: str = there[-2]["text"]
                with _recorded(
                    old, back, "editor", _mine(there[:-1]), undo=change, **{"from": path.stem}
                ):
                    _write_text(old, back)
            with _recorded(path, None, "editor", {}, undo=change, to=old.stem):
                path.unlink()
            return
        at = len(log) - 1
        if since is not None:
            at = next((i for i, e in enumerate(log) if e["id"] == since), -1)
            if at < 0:
                raise ValueError("없는 기록이에요")
            # editor의 글을 넘어서는 한꺼번에 되돌리지 않는다
            if any(e["by"] == "editor" for e in log[at:]):
                raise MemoryChanged
        text: str | None = log[at - 1]["text"] if at else None
        with _recorded(path, text, "editor", _mine(log[:at]), undo=change):
            if text is None:
                path.unlink()
            else:
                _write_text(path, text)


@contextlib.contextmanager
def _locked(folder: Path) -> Generator[None]:
    """폴더의 쓰기 잠금을 잡는다. 읽고 고쳐 쓰는 동안 다른 스레드나 다른 프로세스(에이전트마다 따로 띄운
    런타임)의 쓰기가 끼어들지 못한다. 겹쳐 잡지 않는다(같은 폴더를 안에서 또 잡으면 멈춘다)."""
    folder.mkdir(parents=True, exist_ok=True)
    # ponytail: fcntl이라 맥·리눅스만(작업 잠금과 같다). 폴더 하나에 잠금 하나라 쓰기가 한 줄로 선다.
    with open(folder / WRITE_LOCK, "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _read_comments(path: Path) -> list[dict[str, Any]]:
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    # 글 안의 U+2028에서 끊기지 않게 splitlines를 쓰지 않는다.
    return [json.loads(line) for line in text.split("\n") if line]


PAGE_TEMPLATES = {
    "영상 기획": """무슨 영상인지 한 줄로 적어요.

## 넣을 scene

- `#`을 치면 scene을 골라 넣을 수 있어요

## 남은 일

- [ ] 편집점 정하기
""",
    "진척도": """source의 number만 적으면 몇 개를 닫았는지 보여요. `#`을 쳐서 source를 골라 넣어요.

- 
""",
    "source 하나 정리": """어떤 방송인지(`#`을 쳐서 source를 골라요):

## 쓸 것

- 

## 안 쓸 것과 까닭

- 
""",
}

# page에 적은 number. 화면의 refs()와 같은 모양이고, 코드와 링크 안의 것은 건너뛴다(source 그룹이 빈 match).
_PAGE_NUMBER = re.compile(
    r"^[ \t]{0,3}```.*?(?:\n[ \t]{0,3}```|\Z)|`[^`\n]+`|\[[^\[\]\n]*\]\([^()\s]+\)|https?://[^\s<>()]+"
    r"|(?<![\w&#/.])#(?P<source>\d+)"
    r"(?:\.(?P<cand>\d+)| (?P<time>\d{1,3}:\d{2}(?::\d{2})?)(?![\d:]))?(?!\w)",
    re.ASCII | re.MULTILINE | re.DOTALL,
)


def _bytes_or_none(path: Path) -> bytes | None:
    return path.read_bytes() if path.is_file() else None


def _page_title(name: str) -> str:
    """사람이 지은 page 이름을 파일 이름으로."""
    name = name.strip().removesuffix(".md")  # "가.md"의 폴더와 "가"의 파일은 이름이 같아진다
    if len(name.encode()) > 200:  # 쓰는 동안 뒤에 붙는 글자(.part)까지 파일 이름에 들어가야 한다
        raise ValueError("page 이름이 너무 길어요")
    return file_name(name)


def _page_mark(data: bytes | None) -> str:
    return "" if data is None else hashlib.sha256(data).hexdigest()


def _move_page(path: Path, to: Path) -> None:
    """page의 파일과 아래 page의 폴더를 함께 옮긴다. 사이에 꺼져도 둘 다 어딘가에 남는다."""
    folder, there = path.with_suffix(""), to.with_suffix("")
    if had := folder.exists():
        folder.rename(there)
    try:
        if path.exists():
            path.rename(to)
    except OSError:
        if had:  # 글을 못 옮겼으면 아래 page도 제자리로
            there.rename(folder)
        raise


def _side_of(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """side_folders.json의 모양으로. 다르면 KeyError나 TypeError."""
    out: dict[str, dict[str, Any]] = {}
    for kind in ("source", "page"):
        mine: dict[str, Any] = data.get(kind, {})
        folders: list[dict[str, Any]] = mine.get("folders", [])
        folder: dict[str, Any] = mine.get("folder", {})
        order: list[Any] = mine.get("order", [])
        out[kind] = {
            "folders": [{"id": str(f["id"]), "name": str(f["name"])} for f in folders],
            "folder": {k: str(f) for k, f in folder.items()},
            "order": [str(k) for k in order],
        }
    return out


def _side_kind(side: dict[str, dict[str, Any]], kind: str) -> dict[str, Any]:
    if kind not in ("source", "page"):
        raise ValueError('kind는 "source"나 "page"예요')
    return side[kind]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _entry(on: str | None, by: str, **more: Any) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex[:12], "on": on, "by": by, "at": _now(), **more}


def _comment(entries: list[dict[str, Any]], comment_id: str) -> dict[str, Any]:
    for e in entries:
        if e["id"] == comment_id and "md" in e:
            return e
    raise ValueError("없는 comment예요. 다른 데서 지웠을 수 있어요.")


def _check_by(by: str) -> None:
    if by not in ("editor", "agent"):
        raise ValueError(f'by는 "editor"나 "agent"예요: {by!r}')


def _check_comment(md: str) -> None:
    if not md.strip():
        raise ValueError("comment가 비어 있어요")


def _text_or_none(path: Path) -> str | None:
    """glob으로 찾은 파일을 읽는다. 그 사이 다른 에이전트가 지웠으면 None."""
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None


def _seen_path(path: Path, reader: str = "") -> Path:
    """런타임이 마지막으로 읽거나 쓴 파일의 sha256을 적는 곳. 후보는 reader마다 따로 둔다(ADR-0015)."""
    return path.with_name(path.name + ".seen" + (f".{file_name(reader)}" if reader else ""))


_GONE = "-"
"""본 기록에 '파일이 없다'를 적는 말."""


def _now_sha(path: Path) -> str:
    return _sha(path.read_text(encoding="utf-8")) if path.exists() else _GONE


def _is_seen(path: Path, reader: str = "") -> bool:
    """파일이 런타임이 읽거나 쓴 그대로인가. 본 기록이 없으면 파일도 없어야 그대로다."""
    mark = _seen_path(path, reader)
    return _now_sha(path) in (mark.read_text().split() if mark.exists() else [_GONE])


def _write_seen(path: Path, text: str, reader: str = "") -> None:
    """파일을 쓰고 본 것으로 적는다.

    둘 사이에서 강제로 꺼져도 우리가 쓴 것을 편집자가 고친 것으로 보지 않게, 쓰기 전에 지금 것과 새것을 함께
    적어 둔다(#186). 부르는 쪽은 지금 것이 본 그대로인지(_is_seen) 먼저 확인한다.
    """
    _write_marked(path, text, _seen_path(path, reader))


def _write_marked(path: Path, text: str, mark: Path) -> None:
    new = _sha(text)
    _write_text(mark, f"{_now_sha(path)}\n{new}")
    _write_text(path, text)
    _write_text(mark, new)


def _mark_removing(path: Path) -> None:
    """옮기고 지울 문서에 지우는 중이라고 적는다. 지운 뒤에 꺼져도 편집자가 지운 것으로 보지 않는다.

    편집자가 고쳐서 읽지 않은 문서는 읽지 않은 채로 둔다.
    """
    mark = _seen_path(path)
    seen = mark.read_text().split() if mark.exists() else [_GONE]
    now = _now_sha(path)
    _write_text(mark, f"{now if now in seen else seen[0]}\n{_GONE}")


def _is_removing(path: Path) -> bool:
    mark = _seen_path(path)
    return mark.exists() and mark.read_text().split()[1:] == [_GONE]


def _marks(path: Path) -> list[Path]:
    """지금 파일을 본 그대로로 적어 둔 읽은 표시들(reader마다 하나)."""
    now = _now_sha(path)
    found = path.parent.glob(glob.escape(path.name) + ".seen*")
    return [m for m in found if now in (_text_or_none(m) or "").split()]


def _edited_path(path: Path) -> Path:
    """편집자가 직접 고친 후보라고 적어 두는 곳. 에이전트가 다시 읽은 뒤에도 남는다."""
    return path.with_name(path.name + ".seen-edited")


def _is_edited(path: Path) -> bool:
    """편집자가 직접 고친 적이 있는 후보인가: 런타임이 쓰거나 읽은 어느 것과도 다르거나, 전에 그랬다."""
    return _edited_path(path).exists() or not _marks(path)


def _write_kept(path: Path, text: str) -> None:
    """런타임이 칸이나 링크만 고쳐 쓴다. 지금 것을 본 reader(메인)에게만 새것도 본 것으로 적는다.

    다른 reader만 본 파일이면 `.seen-runtime`에 적는다. 그 reader는 다시 읽어야 고쳐 쓸 수 있지만(ADR-0015),
    편집자가 고친 것으로 보지는 않는다. 편집자가 고친 파일은 맞는 표시가 없으니 그대로 읽지 않은 채로 남는다.
    """
    if _is_seen(path):
        _write_seen(path, text)
    elif _marks(path):
        _write_marked(path, text, path.with_name(path.name + ".seen-runtime"))
    else:
        _write_text(path, text)


def _reader(reader: str) -> str:
    """에이전트의 이름(claim_piece와 후보 도구의 reader). 한 줄이어야 하고 앞뒤 빈칸은 뗀다."""
    if "\n" in reader:
        raise ValueError(f"이름은 한 줄로 써 주세요: {reader!r}")
    return reader.strip()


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


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _source(data: dict[str, Any]) -> Source:
    # `Source`는 agent가 받는 도구의 모양이라 number와 제목을 두지 않는다. 뒤에 생긴 칸도 여기서 걸러진다
    names = {f.name for f in dataclasses.fields(Source)}
    kwargs: dict[str, Any] = {k: v for k, v in data.items() if k in names}
    kwargs["kind"] = SourceKind(data["kind"])
    return Source(**kwargs)


def _rows(lines: Sequence[TranscriptLine], first: int) -> str:
    """받아쓰기 줄을 first부터 번호를 다시 매겨 transcript.jsonl의 줄로."""
    return "".join(
        json.dumps(dataclasses.asdict(dataclasses.replace(x, number=n)), ensure_ascii=False) + "\n"
        for n, x in enumerate(lines, first)
    )


def _write_text(path: Path, text: str) -> None:
    # 작업 스레드와 도구가, 또는 에이전트마다 따로 띄운 런타임이 같은 파일을 함께 쓸 수 있어서
    # 프로세스와 스레드마다 따로 쓴다.
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: object) -> None:
    # 다 쓴 뒤 바꿔 끼워서, 다른 쪽이 반쯤 쓴 파일을 읽지 않게 한다.
    _write_text(path, json.dumps(data, ensure_ascii=False, indent=2))
