"""재료 뽑기: 원고 가져오기, 받아쓰기, 채팅, 신호, 화면 캡처."""

import wave
from collections.abc import Sequence
from itertools import chain
from pathlib import Path

import av
import av.error

from konuri.contract import Source
from konuri.contract.plugins import Fetched, Looked

SAMPLE_RATE = 16000


class FileFetcher:
    """파일 원고. 큰 영상을 복사하지 않고 그 자리에서 읽는다."""

    def can_fetch(self, location: str) -> bool:
        return Path(location).is_file()

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=Path(source.location))

    def look(self, location: str) -> Looked:
        path = Path(location)
        try:
            with av.open(str(path)) as media:
                if not media.streams.video:
                    raise ValueError(f"영상 파일이 아니에요: {path.name}")
                if not media.streams.audio:
                    raise ValueError(f"소리가 없는 파일이에요: {path.name}")
                duration = media.duration / av.time_base if media.duration else None
        except av.error.FFmpegError as e:
            raise ValueError(f"영상 파일로 열 수 없어요: {path.name}") from e
        return Looked(path.name, duration)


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
