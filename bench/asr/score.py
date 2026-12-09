"""엔진 결과를 정답 받아쓰기와 견줘 표(마크다운)로 적는다.

    uv run python bench/asr/score.py 자료폴더 > 표.md

자료폴더에는 samples/이름.wav, truth/이름.txt, runs/이름.설정.json이 있다. nouns.txt(고유명사, 한 줄에
하나)는 없어도 된다. 정답 파일이 비어 있으면 말이 없는 구간으로 보고 지어낸 글자를 센다. 정답 파일이 없는 샘플은 건너뛴다.

정답 줄은 `[분:초] 글` 또는 `[분:초] 화자: 글`이다. `{가|나}`는 둘 다 맞는 표기(10년/십년)라서
엔진마다 유리한 쪽으로 견준다.
"""

import json
import re
import sys
import wave
from itertools import pairwise
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np
from faster_whisper.vad import VadOptions, get_speech_timestamps

from konuri.bench.asr import (
    cer,
    invented,
    line_errors,
    noun_recall,
    number_words,
    onset_error,
    resplit,
)

LINE = re.compile(r"\[[\d:.\-]+\]\s*(?:([^\s:]{1,8}):\s+)?(.*)")
EITHER = re.compile(r"\{([^|}]*)\|([^}]*)\}")
WRONG = 0.3  # 줄의 글자 가운데 이만큼 넘게 어긋나면 틀린 줄로 본다

data = Path(sys.argv[1])
listed = data / "nouns.txt"  # 없으면 고유명사 칸을 비운다
nouns = (
    [n for n in listed.read_text(encoding="utf-8").split("\n") if n.strip()]
    if listed.exists()
    else []
)


def readings(name: str) -> list[str] | None:
    """정답의 두 읽기({가|나}에서 앞쪽만, 뒤쪽만 고른 것). 정답 파일이 없으면 None."""
    path = data / "truth" / f"{name}.txt"
    if not path.exists():
        return None
    found = (LINE.match(line) for line in path.read_text(encoding="utf-8").splitlines())
    text = " ".join(m.group(2) for m in found if m)
    return [EITHER.sub(r"\1", text), EITHER.sub(r"\2", text)]


def onsets(name: str) -> list[float]:
    """말이 시작된 시각. 엔진과 따로 노는 기준이 필요해서 Silero VAD로 0.5초 넘게 쉰 뒤의 시작을 쓴다."""
    with wave.open(str(data / "samples" / f"{name}.wav")) as f:
        pcm = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    options = VadOptions(speech_pad_ms=0, min_silence_duration_ms=500)
    return [c["start"] / 16000 for c in get_speech_timestamps(pcm, options)]


def doubts(run: dict[str, Any]) -> list[float]:
    """줄마다 엔진이 자신 없는 정도(클수록 자신 없다): 고른 토큰의 평균 로그 확률에 음수를 붙인 것."""
    if "token_logprobs" not in run:
        return [-line["logprob"] for line in run["lines"] if "logprob" in line]
    marks = sorted(set(run["progress_marks"]))
    logs = run["token_logprobs"]
    return [-mean(logs[a:b]) for a, b in pairwise(marks)]


def auc(scores: list[float], wrong: list[bool]) -> float | None:
    """틀린 줄이 맞은 줄보다 자신 없다고 나올 확률. 0.5면 쓸모없고 1이면 완벽하다."""
    bad = [s for s, w in zip(scores, wrong, strict=True) if w]
    good = [s for s, w in zip(scores, wrong, strict=True) if not w]
    if not bad or not good:
        return None
    return mean((b > g) + 0.5 * (b == g) for b in bad for g in good)


def cell(value: float | None, form: str = ".1%") -> str:
    return "-" if value is None else format(value, form)


runs: dict[str, dict[str, dict[str, Any]]] = {}  # 설정 → 샘플 → 결과
for path in sorted((data / "runs").glob("*.json")):
    name, config = path.stem.split(".", 1)
    runs.setdefault(config, {})[name] = json.loads(path.read_text(encoding="utf-8"))
names = sorted({name for by in runs.values() for name in by})
truth = {name: r for name in names if (r := readings(name)) is not None}
spoken = [n for n in names if truth.get(n, [""])[0].strip()]
silent = [n for n in names if n in truth and n not in spoken]
starts = {name: onsets(name) for name in spoken}


def text_of(run: dict[str, Any]) -> str:
    return run.get("text") or " ".join(line["text"] for line in run["lines"])


def score(name: str, run: dict[str, Any]) -> float:
    return min(cer(reading, text_of(run)) for reading in truth[name])


print(
    "| 설정 | " + " | ".join(spoken) + " | " + " | ".join(f"{n} 지어낸 글자" for n in silent) + " |"
)
print("|---" * (1 + len(spoken) + len(silent)) + "|")
for config, by in sorted(runs.items()):
    cells = [cell(score(n, by[n]) if n in by else None) for n in spoken]
    cells += [cell(invented(text_of(by[n])) if n in by else None, "d") for n in silent]
    print(f"| {config} | " + " | ".join(cells) + " |")

print(
    "\n| 설정 | 고유명사 맞힌 비율 | 타임스탬프 오차(초) | 배속 | 메모리(GB)"
    " | 자신 없음 AUC(엔진 줄) | 자신 없음 AUC(단어 확률) |"
)
print("|---|---|---|---|---|---|---|")
for config, by in sorted(runs.items()):
    said = [by[n] for n in spoken if n in by]
    if not said:
        continue
    ref = " ".join(truth[n][0] for n in spoken if n in by)
    hyp = " ".join(text_of(r) for r in said)
    errors = [
        onset_error(starts[n], [w["start"] for w in by[n]["words"] or by[n]["lines"]])
        for n in spoken
        if n in by and starts[n] and by[n]["lines"]
    ]
    scores: list[float] = []
    wrong: list[bool] = []
    for n in spoken:
        if n in by and by[n]["lines"] and len(doubts(by[n])) == len(by[n]["lines"]):
            scores += doubts(by[n])
            wrong += [
                e > WRONG for e in line_errors(truth[n][0], [x["text"] for x in by[n]["lines"]])
            ]
    # 더 자른 줄에서는 단어 확률의 평균을 본다(단어 확률을 주는 엔진만)
    scores2: list[float] = []
    wrong2: list[bool] = []
    for n in spoken:
        if n in by and all("prob" in w for w in by[n]["words"]):
            number_words(by[n]["lines"], by[n]["words"])
            again = resplit(by[n]["words"])
            scores2 += [1 - mean(w["prob"] for w in line) for line in again]
            texts = [" ".join(w["text"] for w in line) for line in again]
            wrong2 += [e > WRONG for e in line_errors(truth[n][0], texts)]
    said_nouns = any(n.strip() in ref for n in nouns)
    speed = sum(r["audio_seconds"] for r in said) / sum(r["seconds"] for r in said)
    memory = max(r["peak_memory"] for r in by.values()) / 2**30
    print(
        f"| {config} | {cell(noun_recall(ref, hyp, nouns) if said_nouns else None)} | {cell(mean(errors) if errors else None, '.2f')}"
        f" | {speed:.1f} | {memory:.1f} | {cell(auc(scores, wrong), '.2f')}"
        f" | {cell(auc(scores2, wrong2), '.2f')} |"
    )
