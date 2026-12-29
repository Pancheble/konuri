"""측정대: 후보를 그 원고에서 나온 클립에 대 본다(ADR-0009, #16).

    uv run python -m konuri.bench.clips fetch <작업 폴더> <원고 id> <클립 파일>
    uv run python -m konuri.bench.clips copy <작업 폴더> <새 작업 폴더>
    uv run python -m konuri.bench.clips compare <작업 폴더> <원고 id> <클립 파일> [--names]

클립 파일은 작업 폴더 밖에 둔다. 에이전트는 작업 폴더만 보니 그 원고의 클립을 볼 수 없다.
돌릴 때마다 `copy`로 작업 폴더를 복사해 같은 메모리에서 시작한다. 결과는 docs/bench/에 숫자만 적는다.

후보의 자리는 구간 전체가 아니라 인용한 줄의 앞뒤 1분으로 본다(#17). 후보 구간은 몇 분씩이라 원고의 대부분을 덮어서,
구간 전체로 대면 잡은 비율이 우연과 같았다. 구간 전체로 센 표도 같이 낸다.

점수별로 세던 것(#16~#177의 기록)은 v0.7.0의 코드로 센다. 지금은 하이라이트와 전체로만 센다(ADR-0025).
"""

import argparse
import bisect
import dataclasses
import json
import os
import re
import shutil
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median
from typing import Any

from konuri.contract import Candidate, TranscriptLine
from konuri.contract.workspace import (
    CLIPS_FILE,
    MEDIA_DIR,
    TRANSCRIPT_FILE,
    Workspace,
)
from konuri.runtime import Runtime, _squash  # pyright: ignore[reportPrivateUsage]
from konuri_platforms.chzzk import Chzzk
from konuri_platforms.http import Fetch, Post, urllib_fetch, urllib_post
from konuri_platforms.soop import Soop
from konuri_platforms.types import Clip

AROUND = 30.0
"""인용한 줄의 앞뒤로 이만큼(초)을 그 후보의 자리로 본다(2026-12-11 주인 결정, #17)."""
SHIFTS = 200
"""우연히 잡을 비율을 잴 때 후보를 통째로 밀어 보는 횟수."""
POINTED = re.compile(r"편집자|클립|하이라이트|쇼츠|썸네일")
"""스트리머가 짚음: 구간의 받아쓰기에 이 말이 있으면 친다.

ponytail: 낱말 목록으로 어림한다. 틀리게 받아쓴 말과 다른 뜻으로 쓴 말은 못 가른다. 숫자가 이상하면 주인이 본 것으로 고친다.
"""


@dataclass(frozen=True)
class Span:
    """원고의 한 구간(초). label은 사람이 볼 이름이고(클립 제목, 후보 이름) 레포에는 적지 않는다."""

    start: float
    end: float
    label: str = ""


def overlap(a: Span, b: Span) -> float:
    return min(a.end, b.end) - max(a.start, b.start)


def group_clips(clips: Iterable[Span]) -> list[list[Span]]:
    """같은 곳을 자른 클립을 하나로 묶는다.

    묶음의 구간과 겹친 길이가 둘 중 짧은 쪽의 절반을 넘으면 같은 곳이다. 끝만 살짝 걸친 클립은 다른 장면으로 둔다.
    """
    groups: list[list[Span]] = []
    for clip in sorted(clips, key=lambda c: (c.start, c.end)):
        if groups:
            whole = _whole(groups[-1])
            if overlap(whole, clip) >= min(clip.end - clip.start, whole.end - whole.start) / 2:
                groups[-1].append(clip)
                continue
        groups.append([clip])
    return groups


def _whole(spans: Sequence[Span]) -> Span:
    return Span(min(s.start for s in spans), max(s.end for s in spans), spans[0].label)


def _hit(span: Span, others: Iterable[Span]) -> bool:
    """조금이라도 겹치면 잡은 것으로 친다(ADR-0009)."""
    return any(overlap(span, o) > 0 for o in others)


def covered(spans: Iterable[Span]) -> float:
    """구간들이 덮은 길이(초). 겹친 곳은 한 번만 센다."""
    total, edge = 0.0, float("-inf")
    for s in sorted(spans, key=lambda s: s.start):
        total += max(0.0, s.end - max(s.start, edge))
        edge = max(edge, s.end)
    return total


def chance(candidates: Sequence[Span], clips: Sequence[Span], duration: float) -> float:
    """후보를 아무 데나 놓아도 잡힐 클립의 비율: 후보를 통째로 밀어(원고 끝에서 처음으로 돈다) 다시 센 평균.

    후보가 원고의 절반을 덮으면 가만히 있어도 클립의 절반은 잡힌다. 잡은 비율은 이 값과 견줘 읽는다.
    """
    if not candidates or not clips or duration <= 0:
        return 0.0
    caught = 0
    for k in range(1, SHIFTS):
        by = duration * k / SHIFTS
        moved = [
            Span((c.start + by) % duration, (c.start + by) % duration + c.end - c.start)
            for c in candidates
        ]
        moved += [Span(m.start - duration, m.end - duration) for m in moved if m.end > duration]
        caught += sum(_hit(clip, moved) for clip in clips)
    return caught / ((SHIFTS - 1) * len(clips))


def quote_spot(c: Candidate, lines: Sequence[TranscriptLine]) -> Span | None:
    """후보가 인용한 줄의 앞뒤 AROUND초. 인용이 없으면(또는 줄 범위에서 못 찾으면) None이다.

    에이전트가 그 장면에서 한 줄을 골라 옮긴 것이 인용이라, 후보 구간 안에서 가장 터지는 곳으로 본다.
    """
    if not c.quote:
        return None
    text, begins = "", list[int]()
    span = lines[c.lines.first - 1 : c.lines.last]
    for x in span:
        begins.append(len(text))
        text += _squash(x.text)
    at = text.find(_squash(c.quote))
    if at < 0:
        return None
    first = span[bisect.bisect_right(begins, at) - 1]
    last = span[bisect.bisect_right(begins, at + len(_squash(c.quote)) - 1) - 1]
    middle = (first.start + last.end) / 2
    return Span(max(0.0, middle - AROUND), middle + AROUND, c.name)


def spotted(candidates: Iterable[Candidate], lines: Sequence[TranscriptLine]) -> list[Candidate]:
    """후보의 구간을 인용한 줄의 앞뒤로 바꾼 것. 인용이 없는 후보는 빠진다."""
    return [
        dataclasses.replace(c, start=s.start, end=s.end)
        for c in candidates
        if (s := quote_spot(c, lines)) is not None
    ]


def _span(c: Candidate) -> Span:
    assert c.start is not None and c.end is not None, f"줄 범위가 받아쓰기 밖이에요: {c.name}"
    return Span(c.start, c.end, c.name)


@dataclass(frozen=True)
class Tier:
    name: str
    candidates: int
    hitting: int
    """클립과 겹치는 후보 수."""
    caught: int
    """잡은 클립 묶음 수."""
    coverage: float
    """후보가 덮은 원고의 비율."""
    chance: float


@dataclass(frozen=True)
class Comparison:
    clips: int
    groups: list[Span]
    duration: float
    tiers: list[Tier]
    caught: list[tuple[Span, bool]]
    """잡은 클립 묶음과, 하이라이트가 잡았는지(아니면 망설인 후보만 잡았다)."""
    missed: list[Span]
    only: list[Candidate]
    """어느 클립과도 겹치지 않는 하이라이트."""
    evidence: dict[str, tuple[tuple[int, int], tuple[int, int]]]
    """근거의 종류마다 그 근거가 있는 후보와 없는 후보의 (클립과 겹친 후보 수, 후보 수)."""


def compare(
    candidates: Sequence[Candidate],
    clips: Sequence[Span],
    duration: float,
    evidence: Callable[[Candidate], Iterable[str]] = lambda c: (),
) -> Comparison:
    groups = [_whole(g) for g in group_clips(clips)]
    hits = {c.name: _hit(_span(c), groups) for c in candidates}
    tiers: list[Tier] = []
    # 후보를 넉넉히 넣으므로 망설인 것(unsure)을 뺀 하이라이트와 전체로 나눠 센다(ADR-0025).
    for name, picked in (
        ("하이라이트", [c for c in candidates if not c.unsure]),
        ("전체", candidates),
    ):
        spans = [_span(c) for c in picked]
        tiers.append(
            Tier(
                name,
                len(spans),
                sum(hits[s.label] for s in spans),
                sum(_hit(g, spans) for g in groups),
                covered(spans) / duration if duration else 0.0,
                chance(spans, groups, duration),
            )
        )
    by = [[c for c in candidates if overlap(_span(c), g) > 0] for g in groups]
    kinds = {c.name: set(evidence(c)) for c in candidates}
    return Comparison(
        clips=len(clips),
        groups=groups,
        duration=duration,
        tiers=tiers,
        caught=[(g, any(not c.unsure for c in got)) for g, got in zip(groups, by) if got],
        missed=[g for g, got in zip(groups, by) if not got],
        only=sorted(
            (c for c in candidates if not c.unsure and not hits[c.name]),
            key=lambda c: c.start or 0.0,
        ),
        evidence={
            kind: (
                _count(hits[c.name] for c in candidates if kind in kinds[c.name]),
                _count(hits[c.name] for c in candidates if kind not in kinds[c.name]),
            )
            for kind in sorted(set[str]().union(*kinds.values()))
        },
    )


def _count(hits: Iterable[bool]) -> tuple[int, int]:
    got = list(hits)
    return sum(got), len(got)


def _ratio(hit: int, total: int) -> str:
    return f"{hit}/{total} ({hit / total:.0%})" if total else "-"


def _clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _tier_table(found: Comparison, candidates: str, hitting: str) -> list[str]:
    total = len(found.groups)
    return [
        f"| 무엇 | {candidates} | 잡은 클립 | 우연히 잡힐 비율 | 덮은 원고 | {hitting} |",
        "|---|---|---|---|---|---|",
        *(
            f"| {t.name} | {t.candidates} | {_ratio(t.caught, total)} | {t.chance:.0%} | {t.coverage:.0%} "
            f"| {_ratio(t.hitting, t.candidates)} |"
            for t in found.tiers
        ),
    ]


def report(found: Comparison, names: bool = False, wide: Comparison | None = None) -> str:
    """대 본 결과를 마크다운으로. names를 켜면 클립 제목과 후보 이름도 적는다(레포에는 끈 것만 넣는다).

    wide를 주면 found는 인용한 줄의 앞뒤로 센 것이고 wide는 후보 구간 전체로 센 것이다. 구간 전체의 표를 같이 적고,
    놓친 클립을 후보 구간에만 걸린 것과 후보가 없는 것으로 나누고, 클립과 겹치지 않는 highlight는 구간 전체로 본다.
    """

    def where(s: Span) -> str:
        label = f" {s.label}" if names and s.label else ""
        return f"{s.start:.0f}~{s.end:.0f}초 ({_clock(s.start)}){label}"

    total = len(found.groups)
    who = {True: "하이라이트가 잡음", False: "망설인 후보만 잡음"}
    out = [
        f"클립 {found.clips}개를 같은 곳끼리 묶어 {total}곳. 원고 {found.duration / 3600:.1f}시간.",
        "",
    ]
    if wide is None:
        out += _tier_table(found, "후보", "클립과 겹친 후보")
    else:
        out += [
            f"인용한 줄의 앞뒤 {AROUND:.0f}초를 후보의 자리로 본다. 인용이 없는 후보는 세지 않는다.",
            "",
        ]
        out += _tier_table(found, "인용이 있는 후보", "인용이 클립과 겹친 후보")
        out += ["", "후보 구간 전체로 대면(#16의 세는 방법):", ""]
        out += _tier_table(wide, "후보", "클립과 겹친 후보")
    out += [
        "",
        "## 근거의 종류마다 클립을 맞힌 비율",
        "",
        "| 근거 | 있는 후보 가운데 클립과 겹친 것 | 없는 후보 가운데 |",
        "|---|---|---|",
    ]
    out += [f"| {k} | {_ratio(*had)} | {_ratio(*no)} |" for k, (had, no) in found.evidence.items()]
    out += ["", f"## 잡은 클립 ({len(found.caught)}곳)", ""]
    out += [f"- {where(g)}: {who[sure]}" for g, sure in found.caught]
    if wide is None:
        out += ["", f"## 놓친 클립 ({len(found.missed)}곳)", ""]
        out += [f"- {where(g)}" for g in found.missed]
    else:
        inside = dict(wide.caught)
        near = [g for g in found.missed if g in inside]
        out += ["", f"## 후보 구간에만 걸린 클립 ({len(near)}곳)", ""]
        out += [f"- {where(g)}: {who[inside[g]]}" for g in near]
        none = [g for g in found.missed if g not in inside]
        out += ["", f"## 후보가 없는 클립 ({len(none)}곳)", ""]
        out += [f"- {where(g)}" for g in none]
    only = (wide or found).only
    out += ["", f"## 클립과 겹치지 않는 highlight ({len(only)}개)", ""]
    out += [f"- {where(_span(c))}" + (f" {c.link}" if names and c.link else "") for c in only]
    return "\n".join(out) + "\n"


# 작업 폴더와 플랫폼에 닿는 곳


def fetch_clips(
    location: str, fetch: Fetch = urllib_fetch, post: Post = urllib_post
) -> tuple[list[Clip], int, float]:
    """그 원고에서 나온 클립을 받는다. (클립, 보낸 요청 수, 걸린 초)."""
    calls = 0

    def get(url: str) -> tuple[int, str]:
        nonlocal calls
        calls += 1
        return fetch(url)

    def send(url: str, form: dict[str, str]) -> tuple[int, str]:
        nonlocal calls
        calls += 1
        return post(url, form)

    chzzk = "chzzk.naver.com" in location
    client = Chzzk(fetch=get) if chzzk else Soop(fetch=get, post=send)
    began = time.monotonic()
    clips = client.video_clips(location)
    return clips, calls, time.monotonic() - began


def leaked(workspace: Path, source_id: str, clips: Sequence[dict[str, Any]]) -> int:
    """에이전트가 읽는 지난 클립에 이 원고의 클립이 몇 개 섞였는지. 제목과 길이가 같으면 같은 클립으로 본다."""
    path = Workspace(workspace).source_dir(source_id) / CLIPS_FILE
    if not path.exists():
        return 0
    mine = {(c["title"], round(c["end"] - c["start"])) for c in clips}
    with open(path, encoding="utf-8") as f:
        past = [json.loads(row) for row in f]
    return sum((p["title"], round(p["duration"])) in mine for p in past)


def copy_workspace(src: Path, dst: Path) -> None:
    """작업 폴더를 복사한다. 받아 둔 영상과 소리는 하드 링크로 건다(런타임이 고치지 않는 파일이다)."""
    if dst.exists():
        raise ValueError(f"이미 있는 폴더예요. 덮어쓰지 않아요: {dst}")

    def link(a: str, b: str) -> None:
        if Path(a).parent.name == MEDIA_DIR:
            os.link(a, b)
        else:
            shutil.copy2(a, b)

    shutil.copytree(src, dst, copy_function=link)


def _lines(workspace: Path, source_id: str) -> list[TranscriptLine]:
    path = Workspace(workspace).source_dir(source_id) / TRANSCRIPT_FILE
    with open(path, encoding="utf-8") as f:
        return [TranscriptLine(**json.loads(row)) for row in f]


def compare_workspace(
    workspace: Path, source_id: str, clips: Sequence[dict[str, Any]]
) -> tuple[Comparison, Comparison]:
    """작업 폴더의 후보를 클립 파일에 대 본다. (인용한 줄의 앞뒤로 센 것, 후보 구간 전체로 센 것).

    근거의 종류는 에이전트가 적은 말이 아니라 런타임이 후보 구간에서 잰 숫자와 받아쓰기로 가른다. 실제 후보의
    근거 칸에는 거의 모두 "채팅"이 적혀 있어서 그 말로는 갈리지 않았다. 문턱값을 감으로 정하지 않으려고
    채팅, 소리, 후원은 이 원고의 후보 가운데 위쪽 절반인지로 본다(후보가 길어서 후원이 하나라도 있는 후보가 거의 전부다).
    """
    candidates = [c for c in Runtime(workspace).list_candidates(source_id) if c.start is not None]
    lines = _lines(workspace, source_id)

    def above(measure: str) -> set[str]:
        got = {c.name: v for c in candidates if (v := c.measures.get(measure)) is not None}
        middle = median(got.values()) if got else 0.0
        return {name for name, v in got.items() if v > middle}

    chat, loud, gifts = above("chat_surge"), above("loudness_surge"), above("donations")

    def evidence(c: Candidate) -> list[str]:
        return [
            kind
            for kind, has in [
                ("채팅이 몰림(후보 가운데 위쪽 절반)", c.name in chat),
                ("소리가 커짐(후보 가운데 위쪽 절반)", c.name in loud),
                ("후원이 많음(후보 가운데 위쪽 절반)", c.name in gifts),
                (
                    "스트리머가 짚음(편집자, 클립 같은 말)",
                    any(POINTED.search(x.text) for x in lines[c.lines.first - 1 : c.lines.last]),
                ),
            ]
            if has
        ]

    spans = [Span(c["start"], c["end"], c["title"]) for c in clips]
    duration = lines[-1].end if lines else 0.0
    return (
        compare(spotted(candidates, lines), spans, duration, evidence),
        compare(candidates, spans, duration, evidence),
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="konuri.bench.clips", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, args in {
        "fetch": ("workspace", "source_id", "clips"),
        "copy": ("workspace", "to"),
        "compare": ("workspace", "source_id", "clips"),
    }.items():
        command = commands.add_parser(name)
        for arg in args:
            command.add_argument(arg, type=str if arg == "source_id" else Path)
    commands.choices["compare"].add_argument(
        "--names", action="store_true", help="클립 제목과 후보 이름도 적는다(레포에 넣지 않는다)"
    )
    a = parser.parse_args(argv)
    if a.command == "fetch":
        if a.clips.resolve().is_relative_to(a.workspace.resolve()):
            sys.exit("클립 파일은 작업 폴더 밖에 둬요. 에이전트가 보면 안 돼요.")
        location = Runtime(a.workspace).read_source(a.source_id).location
        clips, calls, seconds = fetch_clips(location)
        rows = [
            {
                "id": c.id,
                "title": c.title,
                "start": c.clipped_at,
                "end": c.clipped_at + c.duration,
                "created": c.created_at.isoformat(),
            }
            for c in clips
            if c.clipped_at is not None
        ]
        a.clips.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"클립 {len(rows)}개, 요청 {calls}번, {seconds:.0f}초")
        print(f"지난 클립에 섞인 이 원고의 클립: {leaked(a.workspace, a.source_id, rows)}개")
    elif a.command == "copy":
        copy_workspace(a.workspace, a.to)
    else:
        clips = json.loads(a.clips.read_text(encoding="utf-8"))
        print(f"지난 클립에 섞인 이 원고의 클립: {leaked(a.workspace, a.source_id, clips)}개\n")
        found, wide = compare_workspace(a.workspace, a.source_id, clips)
        print(report(found, a.names, wide))


if __name__ == "__main__":
    main()
