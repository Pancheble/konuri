"""재료 뽑기: 원고 가져오기, 받아쓰기, 채팅, 신호, 화면 캡처."""

import wave
from collections.abc import Callable, Sequence
from itertools import chain
from pathlib import Path
from typing import Any

import av
import numpy as np

from konuri.contract import Source, TranscriptLine
from konuri.contract.plugins import Fetched

SAMPLE_RATE = 16000


class FileFetcher:
    """파일 원고. 큰 영상을 복사하지 않고 그 자리에서 읽는다."""

    def can_fetch(self, location: str) -> bool:
        return Path(location).is_file()

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=Path(source.location))


def extract_audio(
    media: Path | Sequence[Path], out: Path, durations: Sequence[float | None] | None = None
) -> None:
    """소리 뽑기: 영상이나 소리 파일을 16kHz 모노 wav로. 여러 파일이면 순서대로 이어 붙인다. 다 쓴 뒤에야 out이 생긴다.

    durations(파일마다 원고가 말하는 길이, 초)를 주면 파일마다 그 길이에 맞춘다: 모자라면 조용한 소리를 채우고 넘치면 자른다.
    None이면 그 파일은 받은 그대로 둔다.
    """
    files = [media] if isinstance(media, Path) else list(media)
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    with wave.open(str(part), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(SAMPLE_RATE)
        for n, file in enumerate(files):
            seconds = durations[n] if durations is not None else None
            target = None if seconds is None else round(seconds * SAMPLE_RATE)
            written = 0
            resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            with av.open(str(file)) as src:
                if not src.streams.audio:
                    raise ValueError(f"소리가 없는 파일이에요: {file}")
                frames = chain(src.decode(audio=0), [None])  # None으로 리샘플러를 비운다
                for frame in frames:
                    for chunk in resampler.resample(frame):
                        pcm = chunk.to_ndarray().tobytes()
                        if target is not None:
                            pcm = pcm[: 2 * max(0, target - written)]
                        dst.writeframes(pcm)
                        written += len(pcm) // 2
            if target is not None and written < target:
                dst.writeframes(bytes(2 * (target - written)))
    part.replace(out)


class WhisperEngine:
    """로컬에서 도는 받아쓰기 엔진(faster-whisper). media는 extract_audio가 뽑은 wav다.

    기본 엔진과 설정은 받아쓰기 엔진 재기 이슈가 정한다. 여기서는 가장 단순하게 쓴다.
    """

    def __init__(self, model: str = "small") -> None:
        self.model = model
        self._loaded: Any = None

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
    ) -> list[TranscriptLine]:
        from faster_whisper import WhisperModel  # pyright: ignore[reportMissingTypeStubs]

        if self._loaded is None:
            self._loaded = WhisperModel(self.model, device="auto", compute_type="int8")
        # faster-whisper 1.2의 디코딩은 PyAV 19와 안 맞아서, 뽑아 둔 16kHz wav를 직접 읽어 넘긴다.
        # ponytail: 소리를 통째로 메모리에 올린다(10시간이면 약 2.3GB). 모자라면 구간으로 나눠 넘긴다.
        with wave.open(str(media)) as f:
            pcm = f.readframes(f.getnframes())
        samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768
        segments, info = self._loaded.transcribe(
            samples,
            language="ko",
            vad_filter=True,
            initial_prompt=", ".join(hints) or None,
        )
        lines: list[TranscriptLine] = []
        for seg in segments:
            lines.append(
                TranscriptLine(
                    number=len(lines) + 1,
                    start=float(seg.start),
                    end=float(seg.end),
                    text=str(seg.text).strip(),
                    # ponytail: 문턱값은 감이다. 엔진 재기 이슈에서 다시 정한다.
                    uncertain=float(seg.avg_logprob) < -1.0,
                )
            )
            if progress and info.duration:
                progress(min(float(seg.end) / float(info.duration), 1.0))
        return lines
