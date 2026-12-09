# /// script
# requires-python = ">=3.13"
# dependencies = ["pyannote.audio>=4", "numpy"]
# ///
"""화자 분리 후보(pyannote community-1)를 소리 하나에 돌려 누가 언제 말했는지 JSON으로 적는다.

    uv run --no-project bench/asr/diarize.py 소리.wav 결과.json [화자수]

소리는 16kHz 모노 wav다. 모델은 약관에 동의하고 `hf auth login`을 한 뒤에 받아진다.
"""

import json
import sys
import time
import wave
from pathlib import Path

import numpy as np
import torch
from pyannote.audio import Pipeline

sys.path.insert(0, str(Path(__file__).parent))
from transcribe import peak_memory

with wave.open(sys.argv[1]) as f:
    rate = f.getframerate()
    pcm = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16).astype(np.float32) / 32768

t = time.perf_counter()
pipeline = Pipeline.from_pretrained("pyannote/speaker-diarization-community-1")
pipeline.to(torch.device("mps" if torch.backends.mps.is_available() else "cpu"))
loaded = time.perf_counter() - t
t = time.perf_counter()
# 파일 이름 대신 소리 자체를 넘긴다(pyannote가 파일을 읽으려면 ffmpeg가 있어야 한다).
# 셋째 인자로 화자 수를 알려 줄 수 있다(합방은 누가 나오는지 미리 안다).
count = int(sys.argv[3]) if len(sys.argv) > 3 else None
found = pipeline({"waveform": torch.from_numpy(pcm)[None], "sample_rate": rate}, num_speakers=count)
seconds = time.perf_counter() - t


def turns(annotation) -> list[dict]:
    return [
        {"start": round(turn.start, 2), "end": round(turn.end, 2), "speaker": speaker}
        for turn, _, speaker in annotation.itertracks(yield_label=True)
    ]


result = {
    "turns": turns(found.speaker_diarization),  # 겹쳐 말한 곳은 여러 화자가 겹친다
    "exclusive": turns(found.exclusive_speaker_diarization),  # 어느 때든 화자 하나
    "load": loaded,
    "seconds": seconds,
    "audio_seconds": len(pcm) / rate,
    "peak_memory": peak_memory(),
}
Path(sys.argv[2]).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
speakers = sorted({x["speaker"] for x in result["turns"]})
print(f"{seconds:.1f}초, 메모리 {result['peak_memory'] / 2**30:.1f}GB, 화자 {len(speakers)}명")
