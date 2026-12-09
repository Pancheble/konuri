# /// script
# requires-python = ">=3.13"
# dependencies = ["demucs", "av", "numpy"]
# ///
"""목소리만 뽑는 전처리(Demucs htdemucs)를 원고의 한 구간에 돌려 16kHz 모노 wav로 적는다.

    uv run --no-project bench/asr/vocals.py 원고.m4a 시작(초) 길이(초) 목소리.wav

Demucs는 44.1kHz 스테레오로 배운 모델이라 줄인 소리가 아니라 원고의 원래 소리에서 자른다.
"""

import sys
import time
import wave
from pathlib import Path

import av
import numpy as np
import torch
from demucs.apply import apply_model
from demucs.pretrained import get_model

sys.path.insert(0, str(Path(__file__).parent))
from transcribe import RATE, peak_memory

src, start, seconds, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
model = get_model("htdemucs").eval()
rate = model.samplerate

with av.open(src) as container:
    stream = container.streams.audio[0]
    container.seek(int(max(start - 1, 0) / stream.time_base), stream=stream)
    resampler = av.AudioResampler(format="fltp", layout="stereo", rate=rate)
    chunks: list[np.ndarray] = []
    first = None
    for frame in container.decode(stream):
        if first is None:
            first = frame.time
        if frame.time > start + seconds + 1:
            break
        chunks += [f.to_ndarray() for f in resampler.resample(frame)]
skip = int((start - (first or 0.0)) * rate)
mix = torch.from_numpy(np.concatenate(chunks, axis=1)[:, skip : skip + int(seconds * rate)])

t = time.perf_counter()
device = "mps" if torch.backends.mps.is_available() else "cpu"
ref = mix.mean(0)
with torch.no_grad():
    stems = apply_model(model, ((mix - ref.mean()) / ref.std())[None], device=device)[0]
vocals = stems[model.sources.index("vocals")].cpu() * ref.std() + ref.mean()
took = time.perf_counter() - t

frame = av.AudioFrame.from_ndarray(vocals.clamp(-1, 1).numpy(), format="fltp", layout="stereo")
frame.sample_rate = rate
down = av.AudioResampler(format="s16", layout="mono", rate=RATE)
pcm = b"".join(f.to_ndarray().tobytes() for f in [*down.resample(frame), *down.resample(None)])
with wave.open(out, "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(RATE)
    f.writeframes(pcm)
print(f"{took:.1f}초({seconds / took:.1f}배속), 메모리 {peak_memory() / 2**30:.1f}GB")
