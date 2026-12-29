"""고른 후보 구간만 메모리의 낱말을 힌트로 다시 받아써 본다(#17, ADR-0008).

    uv run --locked python bench/digest/hints.py <raw를 만든 작업 폴더> <원고 id> [가장 낮은 점수=3]

raw를 만든 작업 폴더의 스트리머 메모리에서 `term`과 `person` 문서의 이름을 힌트로 쓴다(런타임의 --hints와 같다).
점수가 그 이상인 후보의 구간을 잘라 힌트 없이 한 번, 힌트를 주고 한 번 받아쓰고, 메모리 문서의 이름(바른 표기)과
"받아쓰기에서 이렇게도 적힌다"에 적힌 틀린 표기가 몇 번 나오는지 센다. 숫자만 낸다. 작업 폴더는 고치지 않는다.
"""

import re
import sys
import tempfile
import time
import wave
from pathlib import Path

from konuri.contract import MemoryKind, MemoryPlace
from konuri.contract.workspace import AUDIO_FILE, MEDIA_DIR
from konuri.materials.asr import SpeechEngine
from konuri.runtime import Runtime, hint_words

VARIANTS = "받아쓰기에서 이렇게도 적힌다"
REPEATED = 5
"""한 줄에 같은 힌트가 이만큼 나오면 지어낸 줄로 센다(ADR-0008: 힌트의 이름을 한 줄에 56번 되풀이했다)."""


def spellings(rt: Runtime, source_id: str) -> dict[str, list[str]]:
    """문서 이름(바른 표기)마다 틀린 표기. 이름에 든 표기와 이름을 품은 표기는 뺀다."""
    found: dict[str, list[str]] = {}
    for e in rt.read_memory_index(source_id, MemoryPlace.STREAMER):
        if e.kind not in (MemoryKind.TERM, MemoryKind.PERSON):
            continue
        body = rt.read_memory(source_id, MemoryPlace.STREAMER, e.name).body
        section = re.search(rf"## {VARIANTS}\n(.*?)(\n## |\Z)", body, re.S)
        wrong = [w.strip() for w in re.split(r"[,\n]", section.group(1))] if section else []
        found[e.name] = [w for w in wrong if w and w not in e.name and e.name not in w]
    return found


def count(text: str, names: dict[str, list[str]]) -> tuple[int, int]:
    """(바른 표기가 나온 횟수, 틀린 표기가 나온 횟수)."""
    right = sum(text.count(name) for name in names)
    wrong = sum(text.count(w) for ws in names.values() for w in set(ws))
    return right, wrong


def main(workspace: str, source_id: str, least: str = "3") -> None:
    rt = Runtime(Path(workspace), hints=True)
    hints = hint_words(rt.read_memory_index(source_id, MemoryPlace.STREAMER))
    names = spellings(rt, source_id)
    picked = [
        c
        for c in rt.list_candidates(source_id)
        if max(c.categories.values(), default=0) >= int(least)
        and c.start is not None and c.end is not None
    ]
    audio = rt.workspace.source_dir(source_id) / MEDIA_DIR / AUDIO_FILE
    engine = SpeechEngine()
    totals = {
        False: [0, 0, 0, 0, 0],
        True: [0, 0, 0, 0, 0],
    }  # 줄, 자신 없는 줄, 바른, 틀린, 지어낸 줄
    seconds = {False: 0.0, True: 0.0}
    length = 0.0
    with tempfile.TemporaryDirectory() as tmp, wave.open(str(audio)) as f:
        for n, c in enumerate(picked):
            assert c.start is not None and c.end is not None
            cut = Path(tmp) / f"{n}.wav"
            f.setpos(int(c.start * f.getframerate()))
            with wave.open(str(cut), "wb") as out:
                out.setparams(f.getparams())
                out.writeframes(f.readframes(int((c.end - c.start) * f.getframerate())))
            length += c.end - c.start
            for on in (False, True):
                began = time.monotonic()
                lines = engine.transcribe(cut, hints if on else [])
                seconds[on] += time.monotonic() - began
                right, wrong = count(" ".join(x.text for x in lines), names)
                made_up = sum(any(x.text.count(h) >= REPEATED for h in hints) for x in lines)
                got = [len(lines), sum(x.uncertain for x in lines), right, wrong, made_up]
                totals[on] = [a + b for a, b in zip(totals[on], got)]
            print(f"후보 {n + 1}/{len(picked)}", file=sys.stderr, flush=True)
    print(
        f"후보 {len(picked)}개({least}점 이상), {length / 60:.0f}분. 힌트 {len(hints)}개, 표기를 센 문서 {len(names)}개."
    )
    print()
    print(
        "| 받아쓰기 | 줄 | 자신 없는 줄 | 바른 표기 | 틀린 표기 | 힌트를 되풀이해 지어낸 줄 | 걸린 시간 |"
    )
    print("|---|---|---|---|---|---|---|")
    for on, label in ((False, "힌트 없이"), (True, "힌트를 주고")):
        lines, unsure, right, wrong, made_up = totals[on]
        print(
            f"| {label} | {lines} | {unsure} ({unsure / max(lines, 1):.0%}) | {right} | {wrong} | {made_up} | {seconds[on]:.0f}초 |"
        )


main(*sys.argv[1:])
