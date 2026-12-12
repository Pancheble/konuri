"""받아쓰기 엔진(ADR-0008): Whisper large-v3-turbo를 말 덩어리마다 돌린다.

음성 구간 검출로 말만 이어 붙여 30초씩 채운 덩어리를 따로 받아쓰고, 엔진이 준 줄을 단어 시각으로 더 자른다.
받아쓰기 원문은 고치지 않는다(ADR-0006). 자신 없는 줄은 표시만 한다.
"""

import json
import platform
import sys
import wave
from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict
from importlib import import_module
from itertools import accumulate
from pathlib import Path
from statistics import mean
from typing import Any

import numpy as np

from konuri.contract import TranscriptLine

RATE = 16000
PACK = 30.0
"""덩어리 하나에 채우는 말의 길이(초)."""
GAP = 1.0
"""줄을 끊는 쉼(초)."""
LONGEST = 15.0
"""줄 하나의 가장 긴 길이(초)."""
LOW_PROB = 0.6
"""줄 안 단어 확률의 평균이 이보다 낮으면 자신 없는 줄."""
HIGH_COMPRESSION = 2.4
"""엔진 줄의 압축비가 이보다 높으면 자신 없는 줄(같은 글자를 되풀이해 지어낸 줄)."""
CACHE_LIMIT = 1 << 30
"""맥에서 mlx가 쥐고 있는 메모리 캐시의 상한(바이트). 없으면 긴 원고에서 13GB까지 오른다."""
VAD_WINDOW = 600 * RATE
"""음성 구간 검출에 한 번에 넘기는 소리(샘플). 10시간을 통째로 올리지 않으려고 나눈다."""

MODELS = {
    "mlx-whisper": "mlx-community/whisper-large-v3-turbo",
    "faster-whisper": "large-v3-turbo",
}

Speech = dict[str, int]
"""말이 있는 구간 하나(샘플 위치 start, end)."""
Segment = Mapping[str, Any]
"""엔진이 준 줄 하나: compression_ratio와 words(start, end, word, probability. 시각은 넘긴 소리 기준)."""
Backend = Callable[[np.ndarray, str | None], list[Segment]]
"""소리와 힌트(initial_prompt)를 받아 엔진 줄을 돌려준다. 언어는 한국어로 못 박는다."""
Vad = Callable[[np.ndarray], list[Speech]]
Diarizer = Callable[[Path], list[tuple[float, float, str]]]
"""소리 파일을 받아 (시작, 끝, 화자)를 돌려준다. 어느 때든 화자 하나다."""


def default_engine() -> str:
    """애플 실리콘 맥이면 mlx-whisper, 그 밖에서는 faster-whisper(같은 모델이다)."""
    mac = sys.platform == "darwin" and platform.machine() == "arm64"
    return "mlx-whisper" if mac else "faster-whisper"


def silero(samples: np.ndarray) -> list[Speech]:
    vad: Any = import_module("faster_whisper.vad")
    # 덩어리가 30초를 넘지 않도록 긴 말은 30초 안에서 끊는다(BatchedInferencePipeline과 같다).
    found: list[dict[str, int]] = vad.get_speech_timestamps(samples, max_speech_duration_s=PACK)
    return [{"start": int(c["start"]), "end": int(c["end"])} for c in found]


def mlx_backend(model: str) -> Backend:
    # 무거운 엔진은 쓸 때만 불러온다(mlx는 애플 실리콘 맥에만 깔린다).
    mx: Any = import_module("mlx.core")
    mlx_whisper: Any = import_module("mlx_whisper")
    mx.set_cache_limit(CACHE_LIMIT)

    def run(samples: np.ndarray, prompt: str | None) -> list[Segment]:
        result: dict[str, Any] = mlx_whisper.transcribe(
            samples,
            path_or_hf_repo=model,
            language="ko",
            initial_prompt=prompt,
            word_timestamps=True,
            verbose=None,
        )
        return result["segments"]

    return run


def faster_whisper_backend(model: str) -> Backend:
    loaded: Any = import_module("faster_whisper").WhisperModel(
        model, device="auto", compute_type="int8"
    )

    def run(samples: np.ndarray, prompt: str | None) -> list[Segment]:
        found, _ = loaded.transcribe(
            samples, language="ko", initial_prompt=prompt, word_timestamps=True
        )
        return [asdict(s) for s in found]

    return run


def pyannote(media: Path) -> list[tuple[float, float, str]]:
    """pyannote community-1. 받으려면 Hugging Face에서 약관에 동의하고 로그인해야 한다."""
    torch: Any = import_module("torch")
    audio: Any = import_module("pyannote.audio")
    pipeline: Any = audio.Pipeline.from_pretrained("pyannote/speaker-diarization-community-1")
    if pipeline is None:  # 토큰이 없거나 약관에 동의하지 않았으면 None을 돌려준다
        raise RuntimeError("화자 분리 모델을 받지 못했어요(Hugging Face 로그인과 약관 동의 필요)")
    pipeline.to(torch.device("mps" if torch.backends.mps.is_available() else "cpu"))
    # ponytail: 소리를 통째로 올린다(10시간이면 2.3GB). 화자 분리는 기본으로 꺼져 있어 그대로 둔다.
    pcm = _read(media, 0, None)
    found = pipeline({"waveform": torch.from_numpy(pcm)[None], "sample_rate": RATE})
    return [
        (float(turn.start), float(turn.end), str(speaker))
        for turn, _, speaker in found.exclusive_speaker_diarization.itertracks(yield_label=True)
    ]


class SpeechEngine:
    """받아쓰기 엔진 자리에 끼우는 기본 엔진. media는 extract_audio가 뽑은 16kHz 모노 wav다.

    engine은 "mlx-whisper"나 "faster-whisper"이고 None이면 기계에 맞춰 고른다. speakers를 켜면 화자 분리를 한다.
    덩어리를 받아쓸 때마다 `<media>.asr.jsonl`에 적어 두어, 끊겼다 다시 돌면 하던 곳부터 잇는다.
    backend, vad, diarizer는 테스트가 가짜로 바꿔 끼운다.
    """

    def __init__(
        self,
        engine: str | None = None,
        model: str | None = None,
        speakers: bool = False,
        backend: Backend | None = None,
        vad: Vad = silero,
        diarizer: Diarizer = pyannote,
    ) -> None:
        self.engine = engine or default_engine()
        if self.engine not in MODELS:
            raise ValueError(f"모르는 받아쓰기 엔진이에요: {self.engine} ({', '.join(MODELS)})")
        self.model = model or MODELS[self.engine]
        self.speakers = speakers
        self.vad = vad
        self.diarizer = diarizer
        self._backend = backend

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
        lines: Callable[[list[TranscriptLine]], None] | None = None,
    ) -> list[TranscriptLine]:
        """lines가 있으면 덩어리를 받아쓸 때마다 그 덩어리의 줄을 넘긴다. 줄은 덩어리를 넘지 않아서 넘긴 줄은
        나중에 바뀌지 않는다. 화자 분리를 켜면 끝에서 화자로 줄을 다시 자르므로 넘기지 않는다."""
        groups = pack(self._speech(media))
        prompt = ", ".join(hints) or None
        sent = 0

        def emit(group: list[dict[str, Any]]) -> None:
            nonlocal sent
            found = _lines(group, sent + 1)
            sent += len(found)
            if lines and found:
                lines(found)

        words = self._words(media, groups, prompt, progress, None if self.speakers else emit)
        if self.speakers:
            try:
                assign_speakers(words, self.diarizer(media))
            except Exception as e:  # 모델을 못 받아도 받아쓰기는 끝까지 낸다
                if note:
                    note(f"화자 분리를 못 해서 화자 없이 받아썼어요: {e}")
        found = _lines(words, 1)
        _checkpoint(media).unlink(missing_ok=True)
        return found

    def _speech(self, media: Path) -> list[Speech]:
        with wave.open(str(media)) as f:
            total = f.getnframes()
        found: list[Speech] = []
        # ponytail: 창 경계에 걸친 말은 둘로 갈린다. 덩어리 안에서 이어 붙으니 받아쓰기에는 거의 안 걸린다.
        for at in range(0, total, VAD_WINDOW):
            found += [
                {"start": at + c["start"], "end": at + c["end"]}
                for c in self.vad(_read(media, at, VAD_WINDOW))
            ]
        return found

    def _words(
        self,
        media: Path,
        groups: list[list[Speech]],
        prompt: str | None,
        progress: Callable[[float], None] | None,
        each: Callable[[list[dict[str, Any]]], None] | None = None,
    ) -> list[dict[str, Any]]:
        """덩어리마다 받아쓴 단어. 시각은 원고 기준이고, 끝 시각은 그 단어가 든 말 구간 안으로 자른다.

        each가 있으면 덩어리마다(이어 도는 앞 덩어리도) 그 덩어리의 단어를 차례로 넘긴다.
        """
        path = _checkpoint(media)
        header = {"engine": self.engine, "model": self.model, "prompt": prompt}
        done = _resume(path, header, len(groups)) if path.exists() else []
        # 깨진 줄과 그 뒤는 버리고, 남은 줄만 다시 적은 뒤 이어 쓴다.
        path.write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in [header, *done]),
            encoding="utf-8",
        )
        if each:
            for got in done:
                each(got)
        total = sum(c["end"] - c["start"] for g in groups for c in g) or 1
        fed = sum(c["end"] - c["start"] for g in groups[: len(done)] for c in g)
        with open(path, "a", encoding="utf-8") as out:
            for i in range(len(done), len(groups)):
                if progress:
                    progress(fed / total)
                group = groups[i]
                samples = np.concatenate(
                    [_read(media, c["start"], c["end"] - c["start"]) for c in group]
                )
                if self._backend is None:
                    make = mlx_backend if self.engine == "mlx-whisper" else faster_whisper_backend
                    self._backend = make(self.model)
                got = place(group, self._backend(samples, prompt), i)
                out.write(json.dumps(got, ensure_ascii=False) + "\n")
                out.flush()
                done.append(got)
                if each:
                    each(got)
                fed += len(samples)
        if progress:
            progress(1.0)
        return [w for got in done for w in got]


def _lines(words: Sequence[dict[str, Any]], first: int) -> list[TranscriptLine]:
    """단어를 줄로 묶는다. 번호는 first부터 센다."""
    return [
        TranscriptLine(
            number=n,
            start=line[0]["start"],
            end=max(w["end"] for w in line),
            text="".join(w["text"] for w in line).strip(),
            speaker=line[0].get("speaker"),
            uncertain=mean(w["prob"] for w in line) < LOW_PROB
            or max(w["compression"] for w in line) > HIGH_COMPRESSION,
        )
        for n, line in enumerate(resplit(words), first)
    ]


def pack(speech: Sequence[Speech]) -> list[list[Speech]]:
    """말이 있는 구간만 이어 붙여 30초씩 채운 덩어리들(쉼은 버린다)."""
    groups: list[list[Speech]] = []
    filled = 0
    for c in speech:
        size = c["end"] - c["start"]
        if groups and filled + size <= PACK * RATE:
            groups[-1].append(c)
            filled += size
        else:
            groups.append([c])
            filled = size
    return groups


def place(group: Sequence[Speech], segments: Sequence[Segment], at: int) -> list[dict[str, Any]]:
    """덩어리 하나의 엔진 줄을 원고 시각의 단어로 바꾼다.

    단어는 시작 시각이 든 말 구간에 두고, 끝 시각은 그 구간 안으로, 시작에서 15초 안으로 자른다.
    쉼을 건너 걸친 단어 하나가 수십 초짜리 줄이 되지 않게 하려는 것이다.
    """
    # 말 구간마다 넘긴 소리에서 시작하는 샘플 위치
    starts = list(accumulate((c["end"] - c["start"] for c in group[:-1]), initial=0))
    words: list[dict[str, Any]] = []
    for n, seg in enumerate(segments):
        found: list[Mapping[str, Any]] = seg.get("words") or []
        for w in found:
            if not str(w["word"]).strip():
                continue
            k = max(bisect_right(starts, round(w["start"] * RATE)) - 1, 0)
            c = group[k]
            start = (c["start"] + w["start"] * RATE - starts[k]) / RATE
            end = min((c["start"] + w["end"] * RATE - starts[k]) / RATE, c["end"] / RATE)
            end = min(max(end, start), start + LONGEST)
            words.append(
                {
                    "start": round(float(start), 3),
                    "end": round(float(end), 3),
                    "text": str(w["word"]),
                    "prob": float(w["probability"]),
                    "compression": float(seg["compression_ratio"]),
                    "line": [at, n],
                }
            )
    return words


def assign_speakers(words: list[dict[str, Any]], turns: Sequence[tuple[float, float, str]]) -> None:
    """단어마다 가장 많이 겹치는 화자를 붙인다. 겹치는 화자가 없으면 붙이지 않는다."""
    turns = sorted(turns)
    starts = [t[0] for t in turns]
    for w in words:
        start, end = w["start"], max(w["end"], w["start"] + 0.001)  # 길이가 0인 단어도 겹치게
        best, most = None, 0.0
        i = max(bisect_right(starts, start) - 1, 0)
        while i < len(turns) and turns[i][0] < end:
            overlap = min(turns[i][1], end) - max(turns[i][0], start)
            if overlap > most:
                best, most = turns[i][2], overlap
            i += 1
        if best is not None:
            w["speaker"] = best


def resplit[W: Mapping[str, Any]](
    words: Sequence[W], gap: float = GAP, longest: float = LONGEST
) -> list[list[W]]:
    """엔진이 준 줄을 단어 시각으로 더 자른다: 쉼(`gap`초), 화자 바뀜, 길이(`longest`초)에서 끊는다.

    엔진에 따라 줄이 쉼과 화자를 넘어 뭉쳐 있어서(Qwen은 15~30초 덩어리로 준다) 그대로 쓰지 않는다.
    단어는 start, end가 있고, 엔진 줄 번호(line)와 화자(speaker)는 있으면 그 경계에서도 끊는다.
    """
    lines: list[list[W]] = []
    for word in words:
        line = lines[-1] if lines else None
        if (
            line is None
            or word["start"] - line[-1]["end"] > gap
            or word.get("line") != line[-1].get("line")
            or word.get("speaker") != line[-1].get("speaker")
            or word["end"] - line[0]["start"] > longest
        ):
            lines.append([])
        lines[-1].append(word)
    return lines


def _resume(path: Path, header: dict[str, Any], groups: int) -> list[list[dict[str, Any]]]:
    """이어 돌 덩어리들. 머리 줄이 다르거나 깨졌으면 없고, 깨진 줄부터 뒤는 버린다."""
    done: list[list[dict[str, Any]]] = []
    for n, row in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()):
        try:
            value = json.loads(row)
        except json.JSONDecodeError:  # 쓰다가 죽어 반만 남은 줄
            break
        if n == 0:
            if value != header:  # 설정이 바뀌었으면 처음부터
                break
        elif n > groups:
            break
        else:
            done.append(value)
    return done


def _checkpoint(media: Path) -> Path:
    return media.with_name(media.name + ".asr.jsonl")


def _read(media: Path, start: int, count: int | None) -> np.ndarray:
    with wave.open(str(media)) as f:
        f.setpos(min(start, f.getnframes()))
        pcm = f.readframes(f.getnframes() if count is None else count)
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
