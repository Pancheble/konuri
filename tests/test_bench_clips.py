"""측정대: 후보를 클립에 대 보기(#16). 재료와 클립은 모두 지어낸 것이고 네트워크를 타지 않는다."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from test_candidates import BODY
from test_memory import source
from test_platforms_clips import API, CARD, REPLAY, rec
from test_runtime import FakeEngine, runtime

from konuri.bench import clips as bench
from konuri.bench.clips import Span
from konuri.contract import Candidate, ChatMessage, LineRange, TranscriptLine
from konuri.contract.workspace import CHAT_FILE, CLIPS_FILE, MEDIA_DIR


def cand(name: str, start: float, end: float, unsure: bool = False) -> Candidate:
    return Candidate(name, LineRange(1, 1), BODY, start=start, end=end, unsure=unsure)


def test_clips_cut_at_the_same_place_are_one() -> None:
    clips = [Span(100, 160), Span(110, 170), Span(165, 225), Span(400, 430), Span(410, 425)]
    groups = bench.group_clips(reversed(clips))
    # 100~160과 110~170은 같은 곳이다. 165~225는 끝만 5초 걸쳐서 다른 장면이다.
    assert [[(c.start, c.end) for c in g] for g in groups] == [
        [(100, 160), (110, 170)],
        [(165, 225)],
        [(400, 430), (410, 425)],
    ]


def test_compare_counts_highlights_and_all() -> None:
    candidates = [
        cand("셋", 90, 120),
        cand("둘", 420, 500),
        cand("망설임", 700, 760, unsure=True),
        cand("조용한 것", 1000, 1100),
        cand("조용한 망설임", 1500, 1600, unsure=True),
    ]
    clips = [
        Span(100, 160, "제목 1"),
        Span(110, 170, "제목 2"),
        Span(400, 430, "제목 3"),
        Span(720, 750, "제목 4"),
    ]
    clips.append(Span(1900, 1960, "제목 5"))
    kinds = {"셋": ["채팅", "소리"], "둘": ["채팅"]}
    found = bench.compare(candidates, clips, 2000.0, lambda c: kinds.get(c.name, []))

    assert (found.clips, len(found.groups)) == (5, 4)
    assert [(t.name, t.candidates, t.caught, t.hitting) for t in found.tiers] == [
        ("하이라이트", 3, 2, 2),
        ("전체", 5, 3, 3),
    ]
    assert found.tiers[1].coverage == pytest.approx((30 + 80 + 60 + 100 + 100) / 2000)  # pyright: ignore[reportUnknownMemberType]
    assert [(g.start, sure) for g, sure in found.caught] == [(100, True), (400, True), (720, False)]
    assert [g.start for g in found.missed] == [1900]
    assert [c.name for c in found.only] == ["조용한 것"]  # 하이라이트인데 클립이 없는 것만
    # 근거마다 (있는 후보, 없는 후보)의 (클립과 겹친 후보, 후보)
    assert found.evidence == {"소리": ((1, 1), (2, 4)), "채팅": ((2, 2), (1, 3))}

    public = bench.report(found)
    assert "| 하이라이트 | 3 | 2/4 (50%) |" in public
    assert "- 1900~1960초 (0:31:40)" in public
    assert "조용한 것" not in public and "제목" not in public  # 레포에 넣는 쪽에는 이름이 없다
    assert "1000~1100초 (0:16:40) 조용한 것" in bench.report(found, names=True)


def test_a_candidate_stands_where_its_quote_is() -> None:
    # 후보 구간은 몇 분씩이라 원고를 거의 다 덮는다. 인용한 줄의 앞뒤 30초만 그 후보의 자리로 본다(#17).
    lines = [
        TranscriptLine(n, n * 100.0, n * 100.0 + 10, text)
        for n, text in enumerate(["첫 줄", "빌드업이 길다", "여기서 터진", "다 웃는다", "끝"], 1)
    ]
    long = dataclasses.replace(cand("긴 후보", 100, 510), lines=LineRange(1, 5))
    spot = bench.quote_spot(
        dataclasses.replace(long, quote="터진다 웃는다"), lines
    )  # 두 줄에 걸친 인용
    assert spot is not None and (spot.start, spot.end) == (
        325.0,
        385.0,
    )  # 300~410초의 한가운데 앞뒤 30초
    assert bench.quote_spot(long, lines) is None  # 인용이 없다
    assert bench.quote_spot(dataclasses.replace(long, quote="없는 말"), lines) is None

    quoted = dataclasses.replace(long, quote="여기서 터진")  # 300~310초
    candidates = [quoted, dataclasses.replace(long, name="인용 없는 후보")]
    clips = [
        Span(120, 180, "빌드업을 자른 클립"),
        Span(290, 320, "터진 곳"),
        Span(900, 930, "먼 곳"),
    ]
    wide = bench.compare(candidates, clips, 1000.0)
    found = bench.compare(bench.spotted(candidates, lines), clips, 1000.0)
    assert [(t.candidates, t.caught) for t in wide.tiers][0] == (2, 2)
    assert [(t.candidates, t.caught) for t in found.tiers][0] == (1, 1)

    public = bench.report(found, wide=wide)
    assert "| 하이라이트 | 1 | 1/3 (33%) |" in public and "| 하이라이트 | 2 | 2/3 (67%) |" in public
    assert "## 후보 구간에만 걸린 클립 (1곳)\n\n- 120~180초 (0:02:00): 하이라이트가 잡음" in public
    assert "## 후보가 없는 클립 (1곳)\n\n- 900~930초" in public
    assert "## 클립과 겹치지 않는 highlight (0개)" in public  # 구간 전체로 본다


def test_chance_is_what_random_candidates_would_catch() -> None:
    clips = [Span(100, 130), Span(900, 930)]
    assert bench.chance([Span(0, 1000)], clips, 1000.0) == 1.0  # 다 덮으면 무엇이든 잡는다
    assert bench.chance([], clips, 1000.0) == 0.0
    half = bench.chance([Span(0, 500)], clips, 1000.0)
    assert 0.45 < half < 0.6  # 절반을 덮으면 절반쯤 잡힌다(클립 길이만큼 더)


def clip_rows(*spans: tuple[float, float, str]) -> list[dict[str, Any]]:
    return [{"id": str(n), "title": t, "start": a, "end": b} for n, (a, b, t) in enumerate(spans)]


def test_workspace_is_compared_and_copied(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())  # 줄 1~5: 0~1.5초, 2~3.5초, ...
    sid = source(rt, sample)
    folder = tmp_path / "ws" / "sources" / sid
    folder.joinpath(CHAT_FILE).write_text(
        json.dumps({"time": 27.0, "author": "가짜A", "text": "ㅋㅋ", "amount": 1000}) + "\n",
        encoding="utf-8",
    )
    body = BODY.replace("[[가짜A]]", "가짜A").replace("[[내기]]", "내기")
    rt.write_candidate(sid, Candidate("둘", LineRange(1, 2), body))
    rt.write_candidate(sid, Candidate("하나", LineRange(4, 5), body, quote="말 4", unsure=True))
    assert rt.read_chat(sid, 0, 100) == [ChatMessage(27.0, "가짜A", "ㅋㅋ", 1000)]

    rows = clip_rows((8.0, 9.0, "뒤쪽 클립"), (100.0, 130.0, "원고 밖"))
    found, wide = bench.compare_workspace(tmp_path / "ws", sid, rows)
    assert wide.duration == 9.5
    assert [(t.name, t.candidates, t.caught) for t in wide.tiers] == [
        ("하이라이트", 1, 0),
        ("전체", 2, 1),
    ]
    assert [c.name for c in wide.only] == ["둘"]
    assert not wide.evidence  # 두 후보가 같은 30초 창에 있어 잰 숫자가 같다. 위쪽 절반이 없다

    # 인용한 줄의 앞뒤로 세면 인용이 없는 후보("둘")는 빠진다.
    assert [(t.name, t.candidates, t.caught) for t in found.tiers][1] == ("전체", 1, 1)

    # 지난 클립에 이 원고의 클립이 섞였는지는 제목과 길이로 본다.
    past = [{"title": "뒤쪽 클립", "duration": 1.0}, {"title": "다른 날", "duration": 30.0}]
    folder.joinpath(CLIPS_FILE).write_text("".join(json.dumps(p) + "\n" for p in past))
    assert bench.leaked(tmp_path / "ws", sid, rows) == 1

    # 복사본은 있던 폴더를 덮어쓰지 않고, 큰 매체 파일은 같은 파일을 가리킨다.
    bench.copy_workspace(tmp_path / "ws", tmp_path / "again")
    with pytest.raises(ValueError, match="덮어쓰지"):
        bench.copy_workspace(tmp_path / "ws", tmp_path / "again")
    media = Path("sources") / sid / MEDIA_DIR
    for name in (p.name for p in (tmp_path / "ws" / media).iterdir()):
        assert (tmp_path / "again" / media / name).samefile(tmp_path / "ws" / media / name)


def test_fetch_counts_requests() -> None:
    cards = {
        raw["videoId"]: raw["clipUID"]
        for raw in json.loads(rec("chzzk/clips-recent.json"))["content"]["data"]
    }
    calls: list[str] = []

    def fetch(url: str) -> tuple[int, str]:
        calls.append(url)
        if url.startswith(CARD):
            return 200, rec(f"chzzk/clip-cards/{cards[url.removeprefix(CARD)]}.json")
        name = "video-16581620" if url == f"{API}/v3/videos/{REPLAY}" else "clips-recent"
        return 200, rec(f"chzzk/{name}.json")

    found, count, _ = bench.fetch_clips(f"https://chzzk.naver.com/video/{REPLAY}", fetch=fetch)
    assert count == len(calls) > 2  # 원고 정보, 목록, 클립마다 카드
    assert found and all(c.clipped_from == REPLAY for c in found)


def test_fetch_refuses_a_clip_file_inside_the_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 에이전트는 작업 폴더를 본다. 그 안에 정답을 두지 않는다. 거절은 플랫폼에 닿기 전이다.
    def never(location: str) -> None:
        pytest.fail("받으러 갔어요")

    monkeypatch.setattr(bench, "fetch_clips", never)
    with pytest.raises(SystemExit, match="작업 폴더 밖"):
        bench.main(["fetch", str(tmp_path), "abc", str(tmp_path / "sources" / "clips.json")])
    assert not (tmp_path / "sources").exists()
