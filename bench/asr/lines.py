"""엔진이 준 줄이 얼마나 뭉쳐 있는지 세고, 단어 시각과 화자 분리로 더 잘라 본다.

    uv run --locked python bench/asr/lines.py 결과.json [화자분리.json] [--show 시작 끝]

엔진이 준 줄과 더 자른 줄을 견줘 적는다: 줄 수, 줄 길이(중앙값, 가장 긴 것),
안에 2초 넘는 쉼이 있는 줄, 화자가 둘 넘게 섞인 줄. --show는 그 구간의 더 자른 줄을 보여 준다.
"""

import json
import sys
from itertools import pairwise
from pathlib import Path
from statistics import median
from typing import Any

from konuri.bench.asr import number_words, resplit

SHORT = 0.5  # 이보다 짧게 끼어든 화자는 화자 바뀜으로 치지 않는다(초)

Word = dict[str, Any]


def speakers(words: list[Word], turns: list[dict[str, Any]]) -> None:
    """단어마다 가운데 시각이 든 차례의 화자를 붙인다. 짧게 끼어든 것은 앞 화자에 붙인다."""
    turns = [t for t in turns if t["end"] - t["start"] >= SHORT]
    last = None
    for w in words:
        mid = (w["start"] + w["end"]) / 2
        last = next((t["speaker"] for t in turns if t["start"] <= mid < t["end"]), last)
        w["speaker"] = last


def report(name: str, lines: list[list[Word]]) -> None:
    lines = [line for line in lines if line]
    spans = [line[-1]["end"] - line[0]["start"] for line in lines]
    paused = sum(any(b["start"] - a["end"] > 2 for a, b in pairwise(line)) for line in lines)
    mixed = sum(len({w.get("speaker") for w in line}) > 1 for line in lines)
    print(
        f"{name}: {len(lines)}줄, 길이 중앙값 {median(spans):.1f}초, 가장 긴 줄 {max(spans):.1f}초,"
        f" 쉼을 삼킨 줄 {paused}, 화자가 섞인 줄 {mixed}"
    )


def main() -> None:
    args = sys.argv[1:]
    show = None
    if "--show" in args:
        i = args.index("--show")
        show = float(args[i + 1]), float(args[i + 2])
        del args[i : i + 3]
    run = json.loads(Path(args[0]).read_text(encoding="utf-8"))
    words: list[Word] = run["words"]
    if len(args) > 1:
        speakers(words, json.loads(Path(args[1]).read_text(encoding="utf-8"))["exclusive"])
    number_words(run["lines"], words)
    given = [[w for w in words if w["line"] == i] for i in range(len(run["lines"]))]
    again = resplit(words)
    report("엔진이 준 줄", given)
    report("더 자른 줄", again)
    for line in again if show else []:
        if show[0] <= line[0]["start"] < show[1]:
            who = line[0].get("speaker") or ""
            print(f"[{line[0]['start']:6.1f}] {who} {' '.join(w['text'] for w in line)}")


main()
