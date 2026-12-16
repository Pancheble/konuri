"""나눠 읽기(ADR-0015): 여러 에이전트가 같은 작업 폴더에 같이 써도 조각, 후보, 메모리, 요약 마디가 덮이지 않는다.

런타임의 공개 인터페이스에서 본다. 이름은 모두 가짜다(실제 시청자 아이디나 닉네임을 넣지 않는다).
"""

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_candidates import BODY, cand
from test_memory import person, source
from test_runtime import FakeEngine, StreamEngine, runtime, wait_done

import konuri.runtime
from konuri.contract import LineRange, MemoryDoc, MemoryKind, MemoryPlace, Reading, SummaryNode
from konuri.materials import FileFetcher
from konuri.mcp import build_server
from konuri.runtime import Runtime

SOURCE = MemoryPlace.SOURCE
PIECES = 6  # 여섯 줄을 한 줄씩 자른다


def split(tmp_path: Path, sample: Path) -> tuple[Runtime, str]:
    rt = runtime(tmp_path, FakeEngine(PIECES), piece_tokens=1)
    return rt, source(rt, sample)


def together[T](jobs: list[Callable[[], T]]) -> list[T]:
    """여러 에이전트가 같은 때에 부르는 것처럼, 모두 같은 순간에 출발시킨다."""
    gate = threading.Barrier(len(jobs))

    def run(job: Callable[[], T]) -> T:
        gate.wait(5)
        return job()

    with ThreadPoolExecutor(len(jobs)) as pool:
        return list(pool.map(run, jobs))


def node(n: int) -> SummaryNode:
    return SummaryNode(f"p{n}", f"조각 {n}", LineRange(n, n))


def thread(name: str, now: str) -> MemoryDoc:
    body = (
        f"## 무슨 이야기인가\n내기\n## 지금 어디까지 왔나\n{now}\n## 아직 안 풀린 것\n누가 이길지"
    )
    return MemoryDoc(name, MemoryKind.THREAD, "이어지는 내기", body)


def test_each_piece_is_claimed_once_and_none_is_skipped(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    assert rt.read_progress(sid).unread == [1, 2, 3, 4, 5, 6]
    # 여럿이 같이 불러도 같은 조각을 둘이 받지 않고, 조각보다 많이 부르면 남은 쪽은 빈손이다.
    got = together([lambda n=n: rt.claim_piece(sid, f"r{n}") for n in range(PIECES + 2)])
    numbers = [c.piece.number for c in got if c.piece]
    assert sorted(numbers) == [1, 2, 3, 4, 5, 6] and sum(c.piece is None for c in got) == 2
    mine = next(c.piece for c in got if c.piece and c.piece.number == 3)
    assert [x.number for x in mine.lines] == [3]  # 조각 읽기와 같은 조각이다
    assert mine == rt.read_piece(sid, 3)

    # 누가 어느 조각을 읽는지, 무엇이 끝났는지를 도구로 안다. 요약 마디를 써야 읽은 것이다.
    progress = rt.read_progress(sid)
    assert progress.unread == [] and [r.piece for r in progress.reading] == [1, 2, 3, 4, 5, 6]
    assert {r.reader for r in progress.reading} <= {f"r{n}" for n in range(PIECES + 2)}
    for n in (1, 2, 4, 5, 6):
        rt.write_node(sid, node(n))
    progress = rt.read_progress(sid)
    assert [r.piece for r in progress.reading] == [3] and progress.next_piece == 3
    assert rt.claim_piece(sid, "늦게 온 쪽").piece is None  # 남은 조각은 누가 맡고 있다


def test_stopped_piece_is_taken_over(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    assert [rt.claim_piece(sid, "r1").piece.number for _ in range(2)] == [1, 2]  # pyright: ignore[reportOptionalMemberAccess]
    rt.write_node(sid, node(1))
    rt.write_candidate(sid, cand("읽다 만 장면", 2, 2))
    # 끊긴 뒤 새 런타임(새 세션)에서도 남아 있다. 번호를 주면 그 조각을 넘겨받고, 써 둔 후보를 알려 준다.
    again = Runtime(tmp_path / "ws", fetchers=[FileFetcher()], piece_tokens=1)
    assert again.read_progress(sid).reading == [Reading(2, "r1")]
    taken = again.claim_piece(sid, "r9", 2)
    assert taken.piece and taken.piece.number == 2 and taken.candidates == ["읽다 만 장면"]
    assert again.read_progress(sid).reading == [Reading(2, "r9")]
    assert again.claim_piece(sid, "r9").piece.number == 3  # pyright: ignore[reportOptionalMemberAccess]
    with pytest.raises(ValueError, match="1번 조각은 맡을 수 없어요"):
        again.claim_piece(sid, "r9", 1)  # 이미 읽은 조각


def test_claim_waits_for_the_next_piece_while_transcribing(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engine = StreamEngine()
    rt = runtime(tmp_path, engine, piece_tokens=30)
    sid = rt.add_source(str(sample)).id
    for _ in range(8):  # 조각 셋이 준비된다(test_reads_early_pieces_while_transcribing과 같다)
        engine.steps.release()
    for _ in range(500):
        if rt.job_status(sid).pieces_ready == 3:
            break
        time.sleep(0.01)
    assert [rt.claim_piece(sid).piece.number for _ in range(3)] == [1, 2, 3]  # pyright: ignore[reportOptionalMemberAccess]
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", 0.3)
    with pytest.raises(ValueError, match="다음 조각은 아직 받아쓰는 중"):
        rt.claim_piece(sid)
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", 5.0)
    got: dict[str, Any] = {}
    waiter = threading.Thread(target=lambda: got.update(claim=rt.claim_piece(sid, "기다린 쪽")))
    waiter.start()
    time.sleep(0.3)
    assert waiter.is_alive() and rt.read_progress(sid).unread == []
    engine.steps.release()  # 조각 4가 준비된다
    waiter.join(5)
    assert got["claim"].piece.number == 4
    engine.steps.release()
    wait_done(rt, sid)
    assert rt.read_progress(sid).unread == [5, 6, 7, 8, 9, 10]


def test_memory_added_together_is_all_kept(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    # 같은 문서에 여럿이 같이 덧붙여도 다 남는다. 이름과 한 줄 설명은 먼저 쓴 것이 남는다.
    together(
        [lambda n=n: rt.add_memory(sid, thread("내기", f"줄 {n}에서 한 판 더")) for n in range(8)]
    )
    doc = rt.read_memory(sid, SOURCE, "내기")
    assert all(f"줄 {n}에서 한 판 더" in doc.body for n in range(8))
    assert doc.body.count("## 지금 어디까지 왔나") == 1 and doc.body.count("누가 이길지") == 1
    # 있는 문서에는 더할 칸만 써도 된다. 없는 문서는 칸을 다 채워야 한다.
    only = "## 지금 어디까지 왔나\n줄 11에서 끝남"
    rt.add_memory(sid, MemoryDoc("내기", MemoryKind.THREAD, "다른 설명", only))
    doc = rt.read_memory(sid, SOURCE, "내기")
    assert doc.body.rstrip().endswith("누가 이길지") and "줄 11에서 끝남" in doc.body
    assert doc.description == "이어지는 내기"
    with pytest.raises(ValueError, match="'## 무슨 이야기인가' 칸이 빠졌거나"):
        rt.add_memory(sid, MemoryDoc("새 내기", MemoryKind.THREAD, "설명", only))
    with pytest.raises(ValueError, match="종류가 thread인 문서로 이미 있어요"):
        rt.add_memory(sid, person("내기"))
    with pytest.raises(ValueError, match="덧붙일 글이 없어요"):
        rt.add_memory(sid, MemoryDoc("내기", MemoryKind.THREAD, "설명", "말만"))
    # 편집자가 직접 고친 문서에 덧붙여도 고친 것이 남고, 통째로 바꾸는 쓰기는 여전히 다시 읽어야 한다.
    path = tmp_path / "ws" / "sources" / sid / "memory" / "내기.md"
    path.write_text(path.read_text(encoding="utf-8") + "편집자가 적은 줄\n", encoding="utf-8")
    rt.add_memory(sid, MemoryDoc("내기", MemoryKind.THREAD, "설명", "## 아직 안 풀린 것\n벌칙"))
    assert "편집자가 적은 줄" in path.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="편집자가 이 파일을 직접 고쳤어요"):
        rt.write_memory(sid, SOURCE, thread("내기", "덮어쓰기"))


def test_same_thing_under_two_names_is_merged_without_rewriting(
    tmp_path: Path, sample: Path
) -> None:
    rt, sid = split(tmp_path, sample)
    # 조각을 읽은 쪽들이 같은 이야기를 다른 이름으로 적었다. 후보와 다른 문서가 옛 이름을 가리킨다.
    rt.add_memory(sid, thread("내기", "줄 1에서 시작"))
    rt.add_memory(sid, thread("벌칙 내기", "줄 4에서 한 판 더"))
    rt.add_memory(sid, person("가짜A"))
    rt.add_memory(sid, person("가짜A", "## 누구인가\n[[ 벌칙 내기 ]]를 건 사람"))
    rt.write_candidate(sid, cand("진 사람", 2, 3, body=BODY.replace("[[가짜A]]", "[[벌칙 내기]]")))
    rt.merge_memory(sid, "내기", ["벌칙 내기"])
    doc = rt.read_memory(sid, SOURCE, "내기")
    assert "줄 1에서 시작\n줄 4에서 한 판 더" in doc.body and doc.candidates == ["진 사람"]
    assert [e.name for e in doc.linked_from] == ["가짜A"]
    assert [e.name for e in rt.read_memory_index(sid, SOURCE)] == ["가짜A", "내기"]
    assert rt.read_candidate(sid, "진 사람").missing_links == []
    rt.write_candidate(sid, cand("진 사람", 2, 4))  # 런타임이 고친 후보는 다시 읽지 않고 고쳐 쓴다
    with pytest.raises(ValueError, match="종류가 달라서 합치지 않았어요"):
        rt.merge_memory(sid, "내기", ["가짜A"])
    with pytest.raises(ValueError, match="원고 메모리에 없는 문서예요: 벌칙 내기"):
        rt.merge_memory(sid, "내기", ["벌칙 내기"])
    assert rt.read_memory(sid, SOURCE, "내기").body == doc.body  # 거절되면 아무것도 안 바뀐다


def test_names_for_the_same_file_are_not_merged(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    # /와 ∕는 같은 파일이 된다(대소문자를 안 가리는 디스크의 GG와 gg도 그렇다). 합치고 지우면 문서가 사라진다.
    rt.add_memory(sid, thread("내기", "줄 1에서 시작"))
    path = rt.add_memory(sid, thread("내기/벌칙", "줄 4에서 한 판 더"))
    kept = path.read_text(encoding="utf-8")
    for into, names in [("내기/벌칙", ["내기∕벌칙"]), ("내기", ["내기/벌칙", "내기∕벌칙"])]:
        with pytest.raises(ValueError, match="같은 문서를 가리키는 이름이라 합치지 않았어요"):
            rt.merge_memory(sid, into, names)
    assert path.read_text(encoding="utf-8") == kept
    assert [e.name for e in rt.read_memory_index(sid, SOURCE)] == ["내기", "내기/벌칙"]


def test_candidates_written_together_are_all_kept(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    together([lambda n=n: rt.write_candidate(sid, cand(f"장면 {n}", n, n)) for n in range(1, 7)])
    assert sorted(c.lines.first for c in rt.list_candidates(sid)) == list(range(1, 7))
    # 다른 조각을 읽은 쪽이 같은 이름을 붙이면 덮지 않고 돌려보낸다. 같은 장면을 고쳐 쓰는 것은 된다.
    with pytest.raises(ValueError, match="이름이 같은 다른 후보가 있어요\\(줄 1~1\\)"):
        rt.write_candidate(sid, cand("장면 1", 5, 6))
    assert rt.write_candidate(sid, cand("장면 1", 1, 2)).lines == LineRange(1, 2)

    # 이름 하나를 여럿이 같이 처음 쓰면 한 쪽만 남고, 줄 범위가 다른 나머지는 거절된다.
    def write(n: int) -> bool:
        try:
            rt.write_candidate(sid, cand("같은 이름", n, n))
        except ValueError:
            return False
        return True

    assert sum(together([lambda n=n: write(n) for n in (3, 4, 5, 6)])) == 1


def test_main_sees_what_to_check_and_raises_scores_without_rewriting(
    tmp_path: Path, sample: Path
) -> None:
    rt, sid = split(tmp_path, sample)
    for n in range(1, PIECES + 1):
        assert rt.claim_piece(sid, f"r{n}").piece
    rt.write_candidate(sid, cand("경계 앞", 2, 3, scores={"웃김/수위": 2}, quote="말 2"))
    rt.write_candidate(sid, cand("경계 뒤", 3, 3, scores={"웃김/수위": 2}))
    rt.write_candidate(sid, cand("따로", 5, 5, no_match="맞는 항목 없음: 잔잔함"))
    for n in range(1, PIECES + 1):
        rt.write_node(sid, node(n))
    progress = rt.read_progress(sid)
    assert (progress.unread, progress.reading, progress.next_piece) == ([], [], None)
    assert progress.empty == [1, 4, 6]  # 후보가 없는 조각
    assert progress.overlapping == [["경계 앞", "경계 뒤"]]  # 조각의 경계에 걸친 후보
    assert progress.unquoted == ["경계 뒤"]

    # 3점은 메인이 모은 뒤에 점수만 고쳐 올린다. 본문, 인용, 다른 항목의 점수는 그대로다.
    before = rt.read_candidate(sid, "경계 앞")
    rt.score_candidates(
        sid, {"경계 앞": {"웃김/수위": 3, "케미/합방 티키타카": 1}, "따로": {"임시/잔잔": 2}}
    )
    after = rt.read_candidate(sid, "경계 앞")
    assert after.scores == {"웃김/수위": 3, "케미/합방 티키타카": 1}
    assert (after.body, after.quote, after.lines) == (before.body, before.quote, before.lines)
    quiet = rt.read_candidate(sid, "따로")
    assert quiet.scores == {"임시/잔잔": 2} and quiet.no_match is None
    assert rt.read_progress(sid).highlights == 2
    with pytest.raises(ValueError) as e:
        rt.score_candidates(
            sid, {"경계 뒤": {"웃김/수위": 3}, "없음": {"웃김/수위": 1}, "따로": {"없는/항목": 4}}
        )
    assert "없는 후보예요: 없음" in str(e.value) and "따로: 채점 기준에 없는 항목" in str(e.value)
    assert rt.read_candidate(sid, "경계 뒤").scores == {"웃김/수위": 2}  # 하나라도 틀리면 안 바꾼다


def test_waiting_call_does_not_block_other_agents(
    tmp_path: Path, sample: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """한 에이전트가 준비되지 않은 조각을 기다리는 동안에도 같은 MCP 서버가 다른 에이전트의 호출을 받는다."""
    engine = StreamEngine()
    rt = runtime(tmp_path, engine, piece_tokens=30)
    sid = rt.add_source(str(sample)).id
    for _ in range(8):
        engine.steps.release()
    for _ in range(500):
        if rt.job_status(sid).pieces_ready == 3:
            break
        time.sleep(0.01)
    monkeypatch.setattr(konuri.runtime, "PIECE_WAIT", 5.0)

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            waiting = asyncio.create_task(
                client.call_tool("read_piece", {"source_id": sid, "number": 4})
            )
            await asyncio.sleep(0.2)
            began = time.monotonic()
            got = await client.call_tool("claim_piece", {"source_id": sid, "reader": "r1"})
            assert not got.is_error and got.structured_content["piece"]["number"] == 1
            body = {
                "name": "가짜A",
                "kind": "person",
                "description": "가짜 시청자",
                "body": person("가짜A").body,
            }
            assert not (
                await client.call_tool("add_memory", {"source_id": sid, "doc": body})
            ).is_error
            assert time.monotonic() - began < 2 and not waiting.done()
            engine.steps.release()  # 조각 4가 준비되면 기다리던 호출이 돌아온다
            piece = await asyncio.wait_for(waiting, 5)
            assert piece.structured_content["number"] == 4
            engine.steps.release()

    asyncio.run(go())
    wait_done(rt, sid)


def test_separate_runtimes_share_one_workspace(tmp_path: Path, sample: Path) -> None:
    """에이전트마다 서버를 따로 띄워도(런타임이 여럿이어도) 같은 작업 폴더에서 조각이 겹치지 않는다."""
    rt, sid = split(tmp_path, sample)
    others = [
        Runtime(tmp_path / "ws", fetchers=[FileFetcher()], piece_tokens=1) for _ in range(PIECES)
    ]
    got = together([lambda r=r: r.claim_piece(sid) for r in others])
    assert sorted(c.piece.number for c in got if c.piece) == [1, 2, 3, 4, 5, 6]
    together(
        [
            lambda r=r, n=n: r.add_memory(sid, thread("내기", f"런타임 {n}"))
            for n, r in enumerate(others)
        ]
    )
    assert all(f"런타임 {n}" in rt.read_memory(sid, SOURCE, "내기").body for n in range(PIECES))


def test_add_memory_keeps_every_line_it_is_given(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    rt.add_memory(sid, thread("내기", "줄 120~130에서 한 판"))
    # 같은 칸 머리가 두 번 와도, 있던 글에 부분 문자열로 들어 있어도, 첫 칸 앞의 글도 버리지 않는다.
    body = "앞말\n## 지금 어디까지 왔나\n줄 12\n## 아직 안 풀린 것\n벌칙\n## 지금 어디까지 왔나\n줄 140"
    rt.add_memory(sid, MemoryDoc("내기", MemoryKind.THREAD, "설명", body))
    text = rt.read_memory(sid, SOURCE, "내기").body
    assert "\n줄 12\n" in text and "줄 140" in text and "벌칙" in text and "앞말" in text
    # 그대로 다시 덧붙이면(다시 시도) 중복되지 않는다.
    rt.add_memory(sid, MemoryDoc("내기", MemoryKind.THREAD, "설명", body))
    assert rt.read_memory(sid, SOURCE, "내기").body == text


def test_reads_and_checks_do_not_race_with_deletes(tmp_path: Path, sample: Path) -> None:
    rt, sid = split(tmp_path, sample)
    rt.add_memory(sid, person("가짜A"))
    # 잠금 안에서 확인하니, 없는 문서를 지우거나 올리려 하면 확인된 말로 거절된다.
    rt.delete_memory(sid, SOURCE, "가짜A")
    with pytest.raises(ValueError, match="없는 문서예요"):
        rt.delete_memory(sid, SOURCE, "가짜A")
    with pytest.raises(ValueError, match="원고 메모리에 없는 문서예요"):
        rt.promote_memory(sid, "가짜A")
    # 목록을 읽다가 파일이 사라져도(glob 뒤 삭제) 멈추지 않고 건너뛴다.
    rt.write_candidate(sid, cand("장면", 1, 1))
    real = Path.read_text

    def vanishing(self: Path, *a: Any, **k: Any) -> str:
        if self.name == "장면.md":
            raise FileNotFoundError(self)
        return real(self, *a, **k)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(Path, "read_text", vanishing)
        assert rt.list_candidates(sid) == []


def test_merge_fixes_candidate_links_before_removing_the_old_docs(
    tmp_path: Path, sample: Path
) -> None:
    rt, sid = split(tmp_path, sample)
    rt.add_memory(sid, thread("내기", "줄 1"))
    rt.add_memory(sid, thread("벌칙 내기", "줄 4"))
    rt.write_candidate(sid, cand("진 사람", 2, 3, body=BODY.replace("[[가짜A]]", "[[벌칙 내기]]")))

    def died(*_: object) -> None:
        raise RuntimeError("죽음")

    # 후보의 링크를 고치는 중에 죽었다고 치자. 합치기가 아직 안 끝났으니 다시 불러서 끝낼 수 있어야 한다.
    with pytest.MonkeyPatch.context() as m:
        m.setattr(Runtime, "_relink", died)
        with pytest.raises(RuntimeError):
            rt.merge_memory(sid, "내기", ["벌칙 내기"])
    assert "벌칙 내기" in [e.name for e in rt.read_memory_index(sid, SOURCE)]
    rt.merge_memory(sid, "내기", ["벌칙 내기"])
    assert rt.read_candidate(sid, "진 사람").missing_links == []


def test_small_claim_and_score_edges(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, StreamEngine(), piece_tokens=30)
    sid = rt.add_source(str(sample)).id
    with pytest.raises(ValueError, match="받아쓰기를 시작하지 않았어요"):
        rt.claim_piece(sid)  # 받아쓰기가 아직 없어요, 가 아니라 준비를 먼저 하라고 안내한다
    rt, sid = split(tmp_path / "b", sample)
    rt.write_candidate(sid, cand("맞는 것 없음", 5, 5, no_match="맞는 항목 없음: 잔잔함"))
    rt.score_candidates(sid, {"맞는 것 없음": {}})  # 점수가 없으면 아무것도 바꾸지 않는다
    assert rt.read_candidate(sid, "맞는 것 없음").no_match == "맞는 항목 없음: 잔잔함"


def test_each_reader_keeps_what_others_wrote(tmp_path: Path, sample: Path) -> None:
    """후보의 읽은 표시는 쓰는 에이전트(reader)마다 따로다. 남이 쓰거나 고친 것을 안 읽고는 덮지 못한다(#87)."""
    rt, sid = split(tmp_path, sample)
    rt.write_candidate(sid, cand("노래", 1, 3, scores={"웃김/수위": 2}), "r1")
    # 옆 조각을 맡은 쪽이 경계에 걸친 같은 이름을 쓰면 앞 후보를 덮지 않는다.
    with pytest.raises(ValueError, match="다른 에이전트가 썼을 수도.*이름을 바꿔"):
        rt.write_candidate(sid, cand("노래", 3, 6), "r2")
    with pytest.raises(ValueError, match="다른 에이전트"):
        rt.delete_candidate(sid, "노래", "r2")
    assert rt.read_candidate(sid, "노래").lines == LineRange(1, 3)
    # 자기가 쓴 후보는 다시 읽지 않고 고쳐 쓸 수 있다.
    rt.write_candidate(sid, cand("노래", 1, 4, scores={"웃김/수위": 2}), "r1")

    # r1이 읽은 뒤 메인이 3점으로 올리면, r1이 읽은 것으로 고쳐 써서 2점으로 되돌리지 못한다.
    seen = rt.read_candidate(sid, "노래", "r1")
    rt.score_candidates(sid, {"노래": {"웃김/수위": 3}})
    with pytest.raises(ValueError, match="직접 고쳤어요.*read_candidate"):
        rt.write_candidate(sid, seen, "r1")
    again = rt.read_candidate(sid, "노래", "r1")
    assert rt.write_candidate(sid, again, "r1").scores == {"웃김/수위": 3}

    # 다시 읽으면 고치거나 지울 수 있고, 지우면 읽은 표시도 다 지운다.
    rt.read_candidate(sid, "노래", "r2")
    rt.delete_candidate(sid, "노래", "r2")
    folder = tmp_path / "ws"
    assert not [p for p in folder.rglob("노래.md*")]

    # 혼자 차례로 읽는 길(reader 없음)은 전과 같다: 쓰고, 점수를 고치고, 다시 써도 된다.
    rt.write_candidate(sid, cand("혼자", 2, 2, scores={"웃김/수위": 2}))
    rt.score_candidates(sid, {"혼자": {"웃김/수위": 3}})
    rt.write_candidate(sid, cand("혼자", 2, 3, scores={"웃김/수위": 3}))
    with pytest.raises(ValueError, match="한 줄로"):
        rt.write_candidate(sid, cand("혼자", 2, 3), "r\n1")


def test_reader_named_like_a_file_does_not_make_a_candidate(tmp_path: Path, sample: Path) -> None:
    """reader 이름이 .md로 끝나도 읽은 표시(노래.md.seen.a.md)는 깨진 후보로 잡히지 않는다(#92)."""
    rt, sid = split(tmp_path, sample)
    rt.write_candidate(sid, cand("노래", 1, 3, scores={"웃김/수위": 2}), "a.md")
    rt.read_candidate(sid, "노래", "a.md")
    assert [c.name for c in rt.list_candidates(sid)] == ["노래"]
    assert rt.read_progress(sid).broken == []


def test_candidate_name_cannot_overlap_a_seen_mark(tmp_path: Path, sample: Path) -> None:
    """후보 이름에 .md.seen이 들어가면 그 후보를 지울 때 다른 후보 파일이 같이 지워진다. 그래서 쓰지 못하게 한다(#92)."""
    rt, sid = split(tmp_path, sample)
    rt.write_candidate(sid, cand("노래", 1, 3, scores={"웃김/수위": 2}), "r1")
    with pytest.raises(ValueError, match="\\.md\\.seen"):
        rt.write_candidate(sid, cand("노래.md.seen.r1", 5, 6), "r2")
    rt.delete_candidate(sid, "노래", "r1")
    assert [c.name for c in rt.list_candidates(sid)] == []


def test_reading_does_not_make_folders_and_empty_docs_are_broken(
    tmp_path: Path, sample: Path
) -> None:
    rt, sid = split(tmp_path, sample)
    before = sorted(p for p in (tmp_path / "ws").rglob("*"))
    with pytest.raises(ValueError, match="없는 후보예요"):
        rt.read_candidate(sid, "없음")
    with pytest.raises(ValueError, match="없는 문서예요"):
        rt.read_memory(sid, SOURCE, "없음")
    assert sorted(p for p in (tmp_path / "ws").rglob("*")) == before
    # 빈 문서 파일은 지워진 것으로 건너뛰지 않고 깨진 문서로 알린다.
    path = rt.add_memory(sid, person("가짜A"))
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="머리"):
        rt.read_memory_index(sid, SOURCE)
