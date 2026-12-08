"""런타임의 공개 인터페이스. MCP 도구는 이것을 그대로 내보낸다(PRD "런타임의 공개 인터페이스").

런타임은 모델을 부르지 않는다(ADR-0001). 아직 만들지 않은 동작은 NotYetImplemented를 낸다.
"""

import dataclasses
import fcntl
import json
import threading
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from konuri.contract import (
    ChatMessage,
    CondensedChat,
    Digest,
    Job,
    JobState,
    LineRange,
    NotYetImplemented,
    Piece,
    SearchResult,
    Source,
    SourceKind,
    StreamerMemo,
    SummaryNode,
    TranscriptLine,
)
from konuri.contract.plugins import MaterialExtractor, ReferenceSource, SourceFetcher
from konuri.contract.workspace import (
    AUDIO_FILE,
    JOB_FILE,
    JOB_LOCK,
    MEDIA_DIR,
    SOURCE_FILE,
    TRANSCRIPT_FILE,
    Workspace,
    source_id,
)
from konuri.materials import extract_audio

PIECE_TOKENS = 8000
"""조각 하나에 넣는 받아쓰기 토큰 수의 기본값."""


class Runtime:
    def __init__(
        self,
        workspace: Path,
        fetchers: Sequence[SourceFetcher] = (),
        extractor: MaterialExtractor | None = None,
        references: Sequence[ReferenceSource] = (),
        piece_tokens: int = PIECE_TOKENS,
    ) -> None:
        self.workspace = Workspace(workspace)
        self.fetchers = list(fetchers)
        self.extractor = extractor
        self.references = list(references)
        self.piece_tokens = piece_tokens
        self._threads: dict[str, threading.Thread] = {}

    # 원고와 작업

    def add_source(self, location: str, streamer: str | None = None) -> Job:
        """원고 넣기: 주소 또는 파일 경로. 바로 돌아오고 처리는 작업으로 뒤에서 돈다.

        돌려준 작업의 id로 작업 상태를 본다. 같은 원고를 다시 넣으면 이미 뽑은 재료를 쓴다.
        """
        path = Path(location).expanduser()
        if path.is_file():
            source = Source("", SourceKind.FILE, str(path.resolve()), streamer)
        else:
            source = Source("", SourceKind.URL, location.strip(), streamer)
        source = dataclasses.replace(source, id=source_id(source.location))
        if not any(f.can_fetch(source.location) for f in self.fetchers):
            raise ValueError(
                f"가져올 수 없는 원고예요(파일이 없거나 받을 수 없는 주소): {location}"
            )
        folder = self.workspace.source_dir(source.id)
        folder.mkdir(parents=True, exist_ok=True)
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
        return Piece(number, pieces[number - 1], CondensedChat())

    def read_lines(self, source_id: str, lines: LineRange) -> Piece:
        """조각 읽기(줄 범위로). 돌려준 조각의 번호는 0이다. 끝 줄이 넘치면 마지막 줄까지 준다."""
        all_lines = self._transcript(source_id)
        if lines.first > len(all_lines):
            raise ValueError(f"줄은 1~{len(all_lines)}번까지 있어요: {lines.first}")
        return Piece(0, all_lines[lines.first - 1 : lines.last], CondensedChat())

    def search(self, source_id: str, query: str) -> SearchResult:
        """재료 검색: 받아쓰기와 채팅에서 낱말 찾기."""
        raise NotYetImplemented("재료 검색")

    def read_chat(self, source_id: str, start: float, end: float) -> list[ChatMessage]:
        """원문 채팅 읽기(시간 구간, 초)."""
        raise NotYetImplemented("원문 채팅 읽기")

    def capture(self, source_id: str, lines: LineRange) -> Path:
        """화면 캡처 꺼내기: 장면의 캡처를 한 장에 모은 이미지 파일."""
        raise NotYetImplemented("화면 캡처 꺼내기")

    # 요약 나무

    def write_node(self, source_id: str, node: SummaryNode) -> None:
        """요약 나무 마디 쓰기. 같은 id면 덮어쓴다."""
        raise NotYetImplemented("요약 나무 마디 쓰기")

    def read_node(self, source_id: str, node_id: str) -> SummaryNode:
        """요약 나무 마디 읽기."""
        raise NotYetImplemented("요약 나무 마디 읽기")

    def descend(self, source_id: str, node_id: str | None = None) -> list[SummaryNode]:
        """아래로 내려가기: 자식 마디. node_id가 None이면 맨 위 마디들.

        맨 아래 마디 밑은 read_lines(node.lines)로 원문 줄을 읽는다.
        """
        raise NotYetImplemented("요약 나무 아래로 내려가기")

    # 정리와 스트리머 메모

    def read_digest(self, source_id: str) -> Digest:
        """정리 읽기."""
        raise NotYetImplemented("정리 읽기")

    def write_digest(self, source_id: str, digest: Digest) -> Path:
        """정리 쓰기. 줄 번호를 시각과 링크로 바꾸고 인용을 맞춰 본 뒤 마크다운 파일로 둔다."""
        raise NotYetImplemented("정리 쓰기")

    def read_memo(self, streamer: str) -> StreamerMemo:
        """스트리머 메모 읽기. 없으면 빈 메모."""
        raise NotYetImplemented("스트리머 메모 읽기")

    def write_memo(self, memo: StreamerMemo) -> Path:
        """스트리머 메모 쓰기."""
        raise NotYetImplemented("스트리머 메모 쓰기")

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
        data = _read_json(folder / SOURCE_FILE)
        source = Source(**{**data, "kind": SourceKind(data["kind"])})
        transcript = folder / TRANSCRIPT_FILE
        audio = folder / MEDIA_DIR / AUDIO_FILE
        if not transcript.exists():
            if self.extractor is None:
                raise RuntimeError("받아쓰기 엔진이 끼워져 있지 않아요")
            if not audio.exists():
                self._save_job(Job(job_id, job_id, JobState.RUNNING, "소리 뽑기"))
                fetcher = next(f for f in self.fetchers if f.can_fetch(source.location))
                extract_audio(fetcher.fetch(source, folder / MEDIA_DIR).media, audio)

            last = ""

            def progress(done: float) -> None:
                nonlocal last
                step = f"받아쓰기 {done:.0%}"
                if step != last:
                    last = step
                    self._save_job(Job(job_id, job_id, JobState.RUNNING, step))

            progress(0)
            lines = self.extractor.transcribe(audio, (), progress)
            part = transcript.with_name(transcript.name + ".part")
            with open(part, "w", encoding="utf-8") as f:
                for n, line in enumerate(lines, 1):
                    row = dataclasses.asdict(dataclasses.replace(line, number=n))
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            part.replace(transcript)
        lines = self._transcript(job_id)
        pieces = len(self._pieces(job_id))
        self._save_job(
            Job(job_id, job_id, JobState.DONE, f"끝: 받아쓰기 {len(lines)}줄, 조각 {pieces}개")
        )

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
        pieces: list[list[TranscriptLine]] = []
        size = self.piece_tokens
        for line in self._transcript(source_id):
            # ponytail: 글자 수로 토큰을 어림한다(번호와 시각 몫 10). 측정대가 틀렸다고 하면 토크나이저로.
            tokens = len(line.text) + 10
            if size + tokens > self.piece_tokens:
                pieces.append([])
                size = 0
            pieces[-1].append(line)
            size += tokens
        return pieces


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: object) -> None:
    # 다 쓴 뒤 바꿔 끼워서, 다른 쪽이 반쯤 쓴 파일을 읽지 않게 한다.
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    part.replace(path)
