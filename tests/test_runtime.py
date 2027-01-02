import asyncio
import faulthandler
import dataclasses
import json
import threading
import time
import wave
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client

from konuri.contract import Job, JobState, LineRange, Source, TranscriptLine
from konuri.contract.plugins import Fetched
from konuri.contract.workspace import (
    AUDIO_FILE,
    JOB_FILE,
    MEDIA_DIR,
    SOURCE_FILE,
    TRANSCRIPT_FILE,
    TRANSCRIPT_PARTIAL,
)
from konuri.mcp import build_server
import konuri.mcp
import konuri.runtime
from konuri.runtime import Runtime
from local import LocalFetcher


class FakeEngine:
    """정해진 줄을 돌려주는 가짜 받아쓰기 엔진. gate를 주면 열릴 때까지 받아쓰기 중에 멈춘다."""

    def __init__(self, count: int = 5, gate: threading.Event | None = None) -> None:
        self.count = count
        self.gate = gate
        self.calls = 0

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
        lines: Callable[[list[TranscriptLine]], None] | None = None,
    ) -> list[TranscriptLine]:
        assert media.name == AUDIO_FILE
        self.calls += 1
        if progress:
            progress(0.5)
        if self.gate:
            self.gate.wait(WAIT)
        # 엔진이 매긴 번호는 런타임이 다시 매긴다.
        return [TranscriptLine(99, i * 2.0, i * 2.0 + 1.5, f"말 {i}") for i in range(self.count)]


def runtime(
    tmp_path: Path, engine: "FakeEngine | StreamEngine", piece_tokens: int = 8000
) -> Runtime:
    return Runtime(
        tmp_path / "ws", fetchers=[LocalFetcher()], extractor=engine, piece_tokens=piece_tokens
    )


WAIT = 60.0
"""뒤에서 도는 것을 기다리는 가장 긴 시간(초). 되면 바로 넘어가고, 느린 CI에서만 오래 기다린다(#273)."""


def wait_for(rt: Runtime, job_id: str, ready: Callable[[Job], object]) -> Job:
    end = time.monotonic() + WAIT
    while True:
        job = rt.job_status(job_id)
        if ready(job):
            return job
        if time.monotonic() > end:
            faulthandler.dump_traceback()  # 멈춘 것이면 어디서인지 남긴다
            raise AssertionError(f"작업을 기다렸지만 안 됐어요: {job}")
        time.sleep(0.01)


def wait_done(rt: Runtime, job_id: str) -> Job:
    return wait_for(rt, job_id, lambda j: j.state not in (JobState.QUEUED, JobState.RUNNING))


def test_file_source_becomes_pieces(tmp_path: Path, sample: Path) -> None:
    gate = threading.Event()
    rt = runtime(tmp_path, FakeEngine(gate=gate))
    job = rt.add_source(str(sample), streamer="스트리머")
    assert job.state in (JobState.QUEUED, JobState.RUNNING)  # 바로 돌아온다
    wait_for(rt, job.id, lambda j: j.step == "받아쓰기 50%")
    # 줄을 굳는 대로 넘기지 않는 엔진(화자 분리)이면 끝날 때까지 읽을 조각이 없다.
    assert (rt.job_status(job.id).pieces_ready, rt.job_status(job.id).pieces) == (0, None)
    gate.set()
    done = wait_done(rt, job.id)
    assert done.state is JobState.DONE, done.error
    assert done.step == "끝: 받아쓰기 5줄, 조각 1개"

    piece = rt.read_piece(job.source_id, 1)
    assert [line.number for line in piece.lines] == [1, 2, 3, 4, 5]
    assert (piece.lines[1].start, piece.lines[1].end) == (2.0, 3.5)

    folder = tmp_path / "ws" / "sources" / job.source_id
    for name in [SOURCE_FILE, JOB_FILE, TRANSCRIPT_FILE, f"{MEDIA_DIR}/{AUDIO_FILE}"]:
        assert (folder / name).is_file(), name
    with wave.open(str(folder / MEDIA_DIR / AUDIO_FILE)) as audio:
        assert (audio.getnchannels(), audio.getframerate()) == (1, 16000)
    assert json.loads((folder / SOURCE_FILE).read_text())["streamer"] == "스트리머"


def test_pieces_in_order_and_by_line_range(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine(count=10), piece_tokens=30)  # 줄 하나가 어림 13토큰
    job = wait_done(rt, rt.add_source(str(sample)).id)
    assert job.step == "끝: 받아쓰기 10줄, 조각 5개"
    pieces = [rt.read_piece(job.source_id, n) for n in range(1, 6)]
    assert [p.number for p in pieces] == [1, 2, 3, 4, 5]
    assert [line.number for p in pieces for line in p.lines] == list(range(1, 11))
    with pytest.raises(ValueError, match="1~5"):
        rt.read_piece(job.source_id, 6)

    assert [line.number for line in rt.read_lines(job.source_id, LineRange(4, 6)).lines] == [
        4,
        5,
        6,
    ]
    assert len(rt.read_lines(job.source_id, LineRange(9, 50)).lines) == 2
    with pytest.raises(ValueError, match="1~10"):
        rt.read_lines(job.source_id, LineRange(11, 12))


def test_same_source_reuses_materials(tmp_path: Path, sample: Path) -> None:
    engine = FakeEngine()
    job = wait_done(runtime(tmp_path, engine), runtime(tmp_path, engine).add_source(str(sample)).id)
    again = runtime(tmp_path, engine).add_source(str(sample))  # 다음 세션에서 다시 넣기
    assert (again.id, again.state) == (job.id, JobState.DONE)
    assert engine.calls == 1


def test_resumes_where_it_stopped(tmp_path: Path, sample: Path) -> None:
    engine = FakeEngine()
    job = wait_done(runtime(tmp_path, engine), runtime(tmp_path, engine).add_source(str(sample)).id)
    # 받아쓰기 도중 세션이 끊긴 모습: 소리는 뽑혔고 받아쓰기는 없다. 원고 파일도 치웠다.
    folder = tmp_path / "ws" / "sources" / job.source_id
    (folder / TRANSCRIPT_FILE).unlink()
    stale = {"id": job.id, "source_id": job.id, "state": "running", "step": "받아쓰기 30%"}
    (folder / JOB_FILE).write_text(json.dumps(stale))
    sample.unlink()

    resumed = wait_done(runtime(tmp_path, engine), job.id)
    assert resumed.state is JobState.DONE, resumed.error  # 소리 뽑기를 건너뛰었다
    assert engine.calls == 2


def count_runs(rt: Runtime, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """작업이 실제로 돈 횟수를 적는다."""
    runs: list[str] = []
    steps = rt._steps  # pyright: ignore[reportPrivateUsage]
    monkeypatch.setattr(rt, "_steps", lambda job_id: (runs.append(job_id), steps(job_id)))  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    return runs


def join_jobs() -> None:
    for thread in threading.enumerate():
        if thread.name.startswith("job-") and thread.is_alive():
            thread.join(WAIT)


@pytest.mark.parametrize("fails", [False, True])
def test_job_ending_right_after_the_read_is_not_run_again(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch, fails: bool
) -> None:
    """상태를 읽고 스레드를 보기 전에 작업이 끝난 순간을 만든다(#261)."""
    gate = threading.Event()
    engine = FakeEngine(count=0 if fails else 5, gate=gate)
    rt = runtime(tmp_path, engine)
    if fails:
        monkeypatch.setattr(rt, "_transcript", lambda _id: 1 / 0)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    runs = count_runs(rt, monkeypatch)
    sid = rt.add_source(str(sample)).id
    read, asking = rt._read_job, threading.current_thread()  # pyright: ignore[reportPrivateUsage]

    def read_then_end(job_id: str) -> Job | None:
        job = read(job_id)
        if threading.current_thread() is asking and not gate.is_set():
            gate.set()
            join_jobs()
        return job

    monkeypatch.setattr(rt, "_read_job", read_then_end)
    assert rt.job_status(sid).state in (JobState.QUEUED, JobState.RUNNING)  # 끝나기 전에 읽은 것
    join_jobs()
    assert runs == [sid]
    assert rt.job_status(sid).state is (JobState.FAILED if fails else JobState.DONE)


def test_asking_together_runs_a_stopped_job_once(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """끊긴 작업의 상태를 여럿이 같은 때에 물어도, 이어서 도는 것은 하나다."""
    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample)).id).id
    join_jobs()
    path = rt.workspace.source_dir(sid) / JOB_FILE
    path.write_text(json.dumps({**json.loads(path.read_text()), "state": "running"}))
    rt = runtime(tmp_path, FakeEngine())
    runs = count_runs(rt, monkeypatch)
    read, together = rt._read_job, threading.Barrier(6)  # pyright: ignore[reportPrivateUsage]

    def read_together(job_id: str) -> Job | None:
        job = read(job_id)
        if threading.current_thread().name.startswith("asks"):
            # 모두 "도는 중"을 읽은 뒤에, 하나가 먼저 돌려 끝낸 다음 나머지가 스레드를 본다
            if together.wait(WAIT):
                while not runs:
                    time.sleep(0.01)
                join_jobs()
        return job

    monkeypatch.setattr(rt, "_read_job", read_together)
    askers = [threading.Thread(target=rt.job_status, args=(sid,), name="asks") for _ in range(6)]
    for t in askers:
        t.start()
    for t in askers:
        t.join(WAIT)
    join_jobs()
    assert runs == [sid]
    assert rt.job_status(sid).state is JobState.DONE


def test_unknown_source_and_job(tmp_path: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    with pytest.raises(ValueError, match="다시보기 링크만"):
        rt.add_source(str(tmp_path / "없는 파일.mp4"))
    with pytest.raises(ValueError, match="없는 작업"):
        rt.job_status("0123456789abcdef")


def test_failed_job_says_why(tmp_path: Path) -> None:
    broken = tmp_path / "깨진.mp4"
    broken.write_bytes(b"not a video")
    rt = runtime(tmp_path, FakeEngine())
    job = wait_done(rt, rt.add_source(str(broken)).id)
    assert job.state is JobState.FAILED and job.error


def test_job_status_tool_waits_while_fetching(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """소리를 받는 동안 바로 답하면 agent가 되풀이해 묻다가 끝내 버린다. 도구는 단계가 바뀔 때까지 기다린다."""
    fetching = threading.Event()

    class Slow(LocalFetcher):
        def fetch(self, source: Source, folder: Path) -> Fetched:
            fetching.wait(WAIT)
            return super().fetch(source, folder)

    rt = Runtime(tmp_path / "ws", fetchers=[Slow()], extractor=FakeEngine())
    job_id = rt.add_source(str(sample)).id

    async def ask() -> dict[str, Any]:
        async with Client(build_server(rt)) as client:
            got = await client.call_tool("job_status", {"job_id": job_id})
            assert not got.is_error and got.structured_content
            return got.structured_content

    monkeypatch.setattr(konuri.mcp, "STATUS_WAIT", 0.2)
    assert asyncio.run(ask())["step"] == "소리 뽑기"  # 너무 오래면 지금 단계로 답한다
    monkeypatch.setattr(konuri.mcp, "STATUS_WAIT", 10.0)
    timer = threading.Timer(0.5, fetching.set)
    timer.start()
    assert asyncio.run(ask())["step"] != "소리 뽑기"


def test_mcp_tools_are_wired(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())

    def content(result: Any) -> dict[str, Any]:
        assert not result.is_error, result
        return result.structured_content

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            tools = {t.name for t in (await client.list_tools()).tools}
            assert tools == {
                "add_source",
                "job_status",
                "read_piece",
                "read_lines",
                "search",
                "read_chat",
                "query",
                "capture",
                "write_node",
                "read_node",
                "descend",
                "write_raw",
                "read_source",
                "read_progress",
                "mark_used",
                "read_memory_index",
                "read_memory",
                "write_memory",
                "delete_memory",
                "promote_memory",
                "write_candidate",
                "read_candidate",
                "delete_candidate",
                "list_candidates",
                "read_clips",
                "claim_piece",
                "add_memory",
                "merge_memory",
                "accept_candidates",
                "sift_candidates",
                "group_candidates",
                "title_candidates",
                "piece_guide",
                "write_filter",
                "read_filter",
                "list_filters",
                "run_filter",
            }
            added = await client.call_tool("add_source", {"location": str(sample)})
            job_id: str = content(added)["id"]
            wait_done(rt, job_id)
            piece = await client.call_tool("read_piece", {"source_id": job_id, "number": 1})
            assert content(piece)["number"] == 1
            lines = await client.call_tool(
                "read_lines", {"source_id": job_id, "lines": {"first": 2, "last": 3}}
            )
            got: list[dict[str, Any]] = content(lines)["lines"]
            assert [x["number"] for x in got] == [2, 3]
            node = {"id": "n1", "summary": "인사", "lines": {"first": 1, "last": 2}}
            content(await client.call_tool("write_node", {"source_id": job_id, "node": node}))
            top = await client.call_tool("descend", {"source_id": job_id})
            assert [n["id"] for n in content(top)["result"]] == ["n1"]
            # 조각마다 메모리, 후보, 요약 마디를 쓰고, raw는 런타임이 후보에서 만든다.
            progress = content(await client.call_tool("read_progress", {"source_id": job_id}))
            assert (progress["pieces"], progress["next_piece"]) == (1, 1)
            body = "## 무슨 일\n인사함\n## 왜 재미있나\n모름\n## 근거\n반응 없음\n## 앞뒤\n없음"
            candidate = {"name": "인사", "lines": {"first": 2, "last": 2}, "body": body}
            args = {"source_id": job_id, "candidate": candidate}
            assert content(await client.call_tool("write_candidate", args))["start"] == 2.0
            node = {"id": "p1", "summary": "전체", "lines": {"first": 1, "last": 5}}
            content(await client.call_tool("write_node", {"source_id": job_id, "node": node}))
            progress = content(await client.call_tool("read_progress", {"source_id": job_id}))
            assert (progress["next_piece"], progress["candidates"]) == (None, 1)
            grouped = await client.call_tool(
                "group_candidates", {"source_id": job_id, "groups": {"첫인사": ["인사"]}}
            )
            assert not grouped.is_error
            titles = {"인사": "인사하다 넘어진 별이"}
            titled = await client.call_tool(
                "title_candidates", {"source_id": job_id, "titles": titles}
            )
            assert not titled.is_error
            assert rt.read_candidate(job_id, "인사").title == "인사하다 넘어진 별이"
            marked = await client.call_tool("mark_used", {"source_id": job_id, "used": ["인사"]})
            assert not marked.is_error
            raw = content(await client.call_tool("write_raw", {"source_id": job_id}))
            assert raw["candidates"] == 1
            clips = content(await client.call_tool("read_clips", {"source_id": job_id}))
            assert clips["total"] == 0 and "채널이 없는 원고" in clips["note"]
            found = content(
                await client.call_tool("search", {"source_id": job_id, "query": "말 3"})
            )
            assert [x["number"] for x in found["lines"]] == [4]

    asyncio.run(go())


def test_mcp_procedure_prompt(tmp_path: Path) -> None:
    import re

    from mcp.types import TextContent

    from konuri import contract
    from konuri.mcp import NOT_YET, PIECE_GUIDE, PROCEDURE

    async def go() -> None:
        async with Client(build_server(runtime(tmp_path, FakeEngine()))) as client:
            assert [p.name for p in (await client.list_prompts()).prompts] == ["make_raw"]
            got = await client.get_prompt("make_raw", {"location": "/a.mp4", "streamer": "곰"})
            content = got.messages[0].content
            assert isinstance(content, TextContent)
            text = content.text
            assert text.startswith(PROCEDURE) and "/a.mp4" in text and "곰" in text
            # 절차는 붙은 도구를 모두 말하고, 붙지 않은 도구는 "있으면 쓴다"는 것만 말한다.
            # 도구가 아닌 밑줄 낱말은 도구가 받는 인자나 돌려주는 칸의 이름이어야 한다.
            listed = (await client.list_tools()).tools
            tools = {t.name for t in listed}
            fields = {f for t in listed for f in t.input_schema.get("properties", {})}
            for cls in vars(contract).values():
                if dataclasses.is_dataclass(cls):
                    fields |= {f.name for f in dataclasses.fields(cls)}
            word = r"[a-z]+(?:_[a-z]+)+|search|descend|capture|query"
            named = set(re.findall(word, PROCEDURE))
            assert tools <= named and named - tools - fields <= set(NOT_YET)
            # 조각을 맡은 에이전트의 절차는 도구로 내주고, 거기 나오는 이름도 있는 도구와 칸이다.
            guide = await client.call_tool("piece_guide", {})
            assert guide.structured_content == {"result": PIECE_GUIDE}
            assert set(re.findall(word, PIECE_GUIDE)) <= tools | fields
            assert {"claim_piece", "add_memory", "write_candidate", "write_node"} <= set(
                re.findall(word, PIECE_GUIDE)
            )
            # 점수 매기기, 3점 고르기, 둘씩 견주기를 시키지 않는다(ADR-0025). 찾는 동안 읽히는 도구 설명도 같다.
            told = [t.description or "" for t in listed if t.name in ("claim_piece", "read_piece")]
            for text in (PROCEDURE, PIECE_GUIDE, *told):
                for gone in (
                    "채점",
                    "rubric",
                    "scores",
                    "견주",
                    "3점",
                    "2점",
                    "no_match",
                    "tag",
                    "태그",
                ):
                    assert gone not in text, gone
            # 다 찾은 뒤 메인이 방송 전체에 놓고 거르고, 그때 읽은 것으로 group과 제목을 짓는다. 조각을 맡은 쪽은 거르지 않는다.
            steps = ("4. 방송 전체에 놓고 거르기", "5. group 짓기", "6. 제목", "7. raw")
            at = [PROCEDURE.index(step) for step in steps]
            assert at == sorted(at) and at[0] > PROCEDURE.index("### 나. 차례로 읽기")
            assert "sift_candidates" not in PIECE_GUIDE and "거르기" not in PIECE_GUIDE
            # 나눠 읽을 때와 차례로 읽을 때 모두 망설인 장면을 버리지 않고 표시해서 넣는다.
            for text in (PROCEDURE, PIECE_GUIDE):
                assert "망설인 장면도 버리지 않고\nunsure를 true로" in text
                # 기본은 highlight다. 아끼게 만드는 말도, 정해 준 개수도 없다.
                assert "기본은 하이라이트다" in text
                for gone in ("엄격", "확실한 것만", "아껴", "2~4개"):
                    assert gone not in text, gone

    asyncio.run(go())
    # 절차는 기본 템플릿의 칸 이름을 다 말한다. 안 그러면 에이전트가 칸마다 한 번씩 거절당하며 배운다.
    from konuri.runtime import CANDIDATE_TEMPLATE, MEMORY_TEMPLATES

    for template in (CANDIDATE_TEMPLATE, *MEMORY_TEMPLATES.values()):
        for line in template.splitlines():
            assert not line.startswith("## ") or line[3:] in PROCEDURE
            assert not line.startswith("## ") or line[3:] in PIECE_GUIDE


def test_mcp_tells_agent_what_to_fix(tmp_path: Path, sample: Path) -> None:
    from mcp.types import TextContent

    rt = runtime(tmp_path, FakeEngine())
    sid = wait_done(rt, rt.add_source(str(sample)).id).source_id
    bad = {"name": "x", "lines": {"first": 9, "last": 9}, "body": ""}

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            got = await client.call_tool("write_candidate", {"source_id": sid, "candidate": bad})
            assert got.is_error and isinstance(got.content[0], TextContent)
            assert "줄은 1~5번까지 있어요" in got.content[0].text
            assert "'## 왜 재미있나' 칸이 빠졌거나" in got.content[0].text

    asyncio.run(go())


def test_re_adding_without_streamer_keeps_it(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = rt.add_source(str(sample), "가나").id
    path = tmp_path / "ws" / "sources" / sid / SOURCE_FILE
    rt.add_source(str(sample))
    assert json.loads(path.read_text(encoding="utf-8"))["streamer"] == "가나"
    rt.add_source(str(sample), "다라")
    assert json.loads(path.read_text(encoding="utf-8"))["streamer"] == "다라"


def test_vanished_file_fails_with_reason(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    job = wait_done(rt, rt.add_source(str(sample)).id)
    folder = tmp_path / "ws" / "sources" / job.source_id
    (folder / TRANSCRIPT_FILE).unlink()
    (folder / MEDIA_DIR / AUDIO_FILE).unlink()
    rt.fetchers = []  # 원고 파일이 사라져 가져올 곳이 없다.
    rt._save_job(Job(job.id, job.source_id, JobState.QUEUED, "기다리는 중"))  # pyright: ignore[reportPrivateUsage]
    failed = wait_done(rt, job.id)
    assert failed.state is JobState.FAILED
    assert failed.error and "다시보기 링크만" in failed.error


class StreamEngine:
    """줄을 두 줄씩 덩어리마다 굳는 대로 넘기는 느린 가짜 엔진. 덩어리마다 steps에서 허락을 한 번 받는다.

    줄은 1분마다 하나이고 줄 사이에 10초씩 쉰다. 조각 크기 30토큰이면 조각 하나가 두 줄(2분)이다.
    """

    def __init__(self, count: int = 20) -> None:
        self.count = count
        self.steps = threading.Semaphore(0)

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
        lines: Callable[[list[TranscriptLine]], None] | None = None,
    ) -> list[TranscriptLine]:
        out = [TranscriptLine(99, i * 60.0, i * 60.0 + 50, f"말 {i}") for i in range(self.count)]
        for at in range(0, self.count, 2):
            assert self.steps.acquire(timeout=WAIT)
            if progress:
                progress(at / self.count)
            if lines:
                lines(out[at : at + 2])
        return out


def test_reads_early_pieces_while_transcribing(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_candidates import cand

    engine = StreamEngine()
    rt = runtime(tmp_path, engine, piece_tokens=30)
    sid = rt.add_source(str(sample)).id
    folder = tmp_path / "ws" / "sources" / sid
    # 받아쓰기를 시작하기 전(소리 뽑기)에는 기다리지 않고 준비부터 하라고 한다.
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", 0.05)
    with pytest.raises(ValueError, match="준비를 먼저|받아쓰는 중") as told:
        rt.read_piece(sid, 1)
    assert "준비를 먼저" in str(told.value)  # 작은 파일이라도 소리 뽑기가 이 호출보다 길다
    for _ in range(8):  # 20줄 가운데 16줄(0~950초)을 받아썼다
        engine.steps.release()
    wait_for(rt, sid, lambda j: j.pieces_ready == 3)
    # 조각 3(줄 5~6)은 350초에 끝나고 받아쓰기가 그 뒤로 10분 더 갔다. 조각 4는 아직이다.
    job = rt.job_status(sid)
    assert (job.state, job.pieces_ready, job.pieces) == (JobState.RUNNING, 3, None)
    assert not (folder / TRANSCRIPT_FILE).exists()

    # 받아쓰기가 끝나기 전에 앞 조각을 읽고 후보를 쓴다.
    early = [rt.read_piece(sid, n) for n in (1, 2, 3)]
    assert [x.number for x in early[0].lines] == [1, 2] and early[0].signals
    assert rt.write_candidate(sid, cand(first=1, last=2)).start == 0.0
    assert rt.read_progress(sid).next_piece == 1

    # 따라잡으면 기다린다. 오래 걸리면 어디까지 준비됐는지 알려 준다.
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", 0.3)
    with pytest.raises(ValueError, match="3번까지 준비"):
        rt.read_piece(sid, 4)
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", WAIT)
    got: dict[str, Any] = {}
    reader = threading.Thread(target=lambda: got.update(piece=rt.read_piece(sid, 4)))
    reader.start()
    time.sleep(0.3)
    assert reader.is_alive()
    engine.steps.release()  # 18줄: 조각 4가 준비된다
    reader.join(WAIT)
    assert got["piece"].number == 4 and not reader.is_alive()

    partial = (folder / TRANSCRIPT_PARTIAL).read_text(encoding="utf-8")
    engine.steps.release()
    done = wait_done(rt, sid)
    assert (done.state, done.pieces_ready, done.pieces) == (JobState.DONE, 10, 10)
    # 받아쓰는 동안 남긴 줄은 끝난 받아쓰기의 앞부분 그대로이고, 준비됐던 조각도 그대로다.
    final = (folder / TRANSCRIPT_FILE).read_text(encoding="utf-8")
    assert final.startswith(partial) and len(final.splitlines()) == 20
    assert not (folder / TRANSCRIPT_PARTIAL).exists()
    assert [rt.read_piece(sid, n) for n in (1, 2, 3, 4)] == [*early, got["piece"]]
