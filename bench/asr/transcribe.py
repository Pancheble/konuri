# /// script
# requires-python = ">=3.13"
# dependencies = ["mlx-whisper", "mlx-qwen3-asr[aligner]", "faster-whisper", "numpy"]
# ///
"""받아쓰기 후보 엔진 하나를 샘플 하나에 돌려 같은 모양의 JSON으로 적는다(애플 실리콘 맥).

    uv run bench/asr/transcribe.py --engine mlx-whisper --model mlx-community/whisper-large-v3-mlx \
        샘플.wav 결과.json

샘플은 16kHz 모노 wav다. 무거운 의존성은 이 스크립트의 환경에만 깔리고 konuri에는 들어가지 않는다.
설정 하나에 프로세스 하나로 돌린다(메모리 꼭대기를 프로세스 단위로 재기 때문에).
"""

import argparse
import ctypes
import json
import os
import time
import wave
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

RATE = 16000
Engine = Callable[[np.ndarray], dict[str, Any]]


def peak_memory() -> int:
    """이 프로세스가 가장 많이 쓴 메모리(바이트). GPU가 쓴 통합 메모리까지 든 값이다(macOS phys_footprint)."""
    info = (ctypes.c_uint64 * 64)()  # rusage_info_v4: uuid 16바이트 뒤로 uint64가 이어진다
    ctypes.CDLL("/usr/lib/libproc.dylib").proc_pid_rusage(os.getpid(), 4, ctypes.byref(info))
    return int(info[2 + 28])  # ri_lifetime_max_phys_footprint


def load(path: Path) -> np.ndarray:
    with wave.open(str(path)) as f:
        assert f.getframerate() == RATE and f.getnchannels() == 1, "16kHz 모노 wav가 아니에요"
        pcm = f.readframes(f.getnframes())
    return np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768


Speech = dict[str, int]  # 말이 있는 구간 하나(샘플 위치 start, end)


def groups(
    samples: np.ndarray, how: str, longest: float = 30.0, gap: float = 2.0
) -> list[list[Speech]]:
    """엔진에 한 번에 넘길 묶음들. 묶음 하나는 이어 붙여 넘길 구간들이다.

    whole은 소리 전체, vad는 말이 있는 곳 전부를 한 묶음으로 넘긴다.
    chunks는 말이 있는 곳을 `longest`초 안쪽 덩어리로 묶되 `gap`초 넘게 쉬면 끊고, 덩어리 안의 쉼은 남긴다.
    packed는 말이 있는 곳만 이어 붙여 `longest`초씩 채운다(쉼은 버린다).
    """
    if how == "whole":
        return [[{"start": 0, "end": len(samples)}]]
    from faster_whisper.vad import get_speech_timestamps

    speech: list[Speech] = [
        {"start": c["start"], "end": c["end"]} for c in get_speech_timestamps(samples)
    ]
    if how == "vad":
        return [speech] if speech else []
    found: list[list[Speech]] = []
    filled = 0  # 지금 묶음에 든 말의 길이(packed)
    for c in speech:
        last = found[-1][-1] if found else None
        if how == "chunks":
            first = found[-1][0] if found else c
            if (
                last
                and c["start"] - last["end"] <= gap * RATE
                and c["end"] - first["start"] <= longest * RATE
            ):
                last["end"] = c["end"]
            else:
                found.append([c])
        else:
            if last and filled + c["end"] - c["start"] <= longest * RATE:
                found[-1].append(c)
            else:
                found.append([c])
                filled = 0
            filled += c["end"] - c["start"]
    return found


def whisper_lines(
    segments: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    lines = [
        {
            "start": s["start"],
            "end": s["end"],
            "text": s["text"].strip(),
            "logprob": s["avg_logprob"],
            "no_speech": s["no_speech_prob"],
            "compression": s["compression_ratio"],
        }
        for s in segments
    ]
    words = [
        {"start": w["start"], "end": w["end"], "text": w["word"].strip(), "prob": w["probability"]}
        for s in segments
        for w in s.get("words") or []
    ]
    return lines, words


def mlx_whisper_engine(a: argparse.Namespace) -> Engine:
    import mlx.core as mx
    import mlx_whisper
    from mlx_whisper.transcribe import ModelHolder

    ModelHolder.get_model(a.model, mx.float16)
    if a.cache_limit:  # mlx는 쓰고 난 메모리를 캐시로 쥐고 있어서, 상한이 없으면 원고가 길수록 는다
        mx.set_cache_limit(int(a.cache_limit * 2**30))

    def run(samples: np.ndarray) -> dict[str, Any]:
        result = mlx_whisper.transcribe(
            samples,
            path_or_hf_repo=a.model,
            language=a.language,  # None이면 처음 30초로 한 번 알아맞힌다
            initial_prompt=a.hints or None,
            word_timestamps=True,
            condition_on_previous_text=a.condition,
            hallucination_silence_threshold=a.silence_threshold,
            verbose=None,
        )
        lines, words = whisper_lines(result["segments"])
        return {"lines": lines, "words": words}

    return run


def faster_whisper_engine(a: argparse.Namespace) -> Engine:
    from dataclasses import asdict

    from faster_whisper import WhisperModel

    model = WhisperModel(a.model, device="auto", compute_type=a.compute_type)

    def run(samples: np.ndarray) -> dict[str, Any]:
        found, _ = model.transcribe(
            samples,
            language=a.language,
            multilingual=a.language is None,  # 줄마다 언어를 다시 알아맞힌다
            initial_prompt=a.hints or None,
            word_timestamps=True,
            condition_on_previous_text=a.condition,
            hallucination_silence_threshold=a.silence_threshold,
        )
        lines, words = whisper_lines([asdict(s) for s in found])
        return {"lines": lines, "words": words}

    return run


def qwen_engine(a: argparse.Namespace) -> Engine:
    import mlx.core as mx
    from mlx_qwen3_asr import Session, generate

    # 포트는 자신 없는 정도를 내주지 않는다. 고른 토큰의 로그 확률을 여기서 모아 둔다.
    logprobs: list[float] = []
    sample = generate._sample  # pyright: ignore[reportPrivateUsage]

    def recording(logits: Any, temperature: float) -> int:
        token = sample(logits, temperature)
        last = logits.reshape(-1, logits.shape[-1])[-1].astype(mx.float32)
        logprobs.append(float(last[token] - mx.logsumexp(last)))
        return token

    generate._sample = recording  # pyright: ignore[reportPrivateUsage]
    session = Session(model=a.model)

    def run(samples: np.ndarray) -> dict[str, Any]:
        logprobs.clear()
        marks: list[int] = []  # 30초쯤 되는 덩어리마다 토큰이 어디까지 나왔는지
        result = session.transcribe(
            (samples, RATE),
            language="Korean" if a.language else None,
            context=a.hints,
            return_timestamps=True,
            return_chunks=True,
            on_progress=lambda e: marks.append(len(logprobs)),
        )
        return {
            "text": result.text,
            "lines": [
                {"start": c["start"], "end": c["end"], "text": c["text"].strip()}
                for c in result.chunks or []
            ],
            "words": [
                {"start": w["start"], "end": w["end"], "text": w["text"]}
                for w in result.segments or []
            ],
            "token_logprobs": list(logprobs),
            "progress_marks": marks,
            "finish_reason": result.finish_reason,
        }

    return run


ENGINES = {
    "mlx-whisper": mlx_whisper_engine,
    "faster-whisper": faster_whisper_engine,
    "qwen": qwen_engine,
}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("audio", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--engine", choices=list(ENGINES), required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--hints", default="", help="고유명사 힌트(쉼표로 이은 글)")
    p.add_argument("--hints-file", type=Path, help="고유명사 힌트 파일(한 줄에 하나)")
    p.add_argument(
        "--auto-language", dest="language", action="store_const", const=None, default="ko"
    )
    p.add_argument("--vad", action="store_true", help="말 없는 곳을 Silero VAD로 잘라 내고 돌린다")
    p.add_argument(
        "--chunks",
        action="store_true",
        help="말 덩어리(30초 안쪽)마다 따로 돌린다. 앞 문맥은 안 물려받고 힌트는 덩어리마다 들어간다",
    )
    p.add_argument("--packed", action="store_true", help="말만 이어 붙여 30초씩 채워 따로 돌린다")
    p.add_argument(
        "--no-condition", dest="condition", action="store_false", help="앞 문맥을 물려주지 않는다"
    )
    p.add_argument("--silence-threshold", type=float, help="Whisper의 무음 환각 임계값(초)")
    p.add_argument("--cache-limit", type=float, help="mlx-whisper: 메모리 캐시 상한(GB)")
    p.add_argument("--compute-type", default="int8", help="faster-whisper 계산 방식")
    a = p.parse_args()
    if a.hints_file:
        a.hints = ", ".join(a.hints_file.read_text(encoding="utf-8").split("\n")).strip(", ")

    from faster_whisper.vad import SpeechTimestampsMap

    samples = load(a.audio)
    how = "chunks" if a.chunks else "packed" if a.packed else "vad" if a.vad else "whole"
    found = groups(samples, how)
    feeds = [np.concatenate([samples[c["start"] : c["end"]] for c in group]) for group in found]
    result: dict[str, Any] = {"load": 0.0, "seconds": 0.0, "lines": [], "words": []}
    if sum(len(f) for f in feeds) >= RATE // 10:  # VAD가 말을 하나도 못 찾으면 돌리지 않는다
        t = time.perf_counter()
        run = ENGINES[a.engine](a)
        run(feeds[0][: 2 * RATE])  # 처음 한 번은 준비에 시간이 든다. 처리 시간에서 뺀다
        result["load"] = time.perf_counter() - t
        t = time.perf_counter()
        for group, fed in zip(found, feeds, strict=True):
            got = run(fed)
            restore = SpeechTimestampsMap(group, RATE)
            for item in got["lines"] + got["words"]:
                item["start"] = restore.get_original_time(item["start"])
                item["end"] = restore.get_original_time(item["end"], is_end=True)
            result["lines"] += got.pop("lines")
            result["words"] += got.pop("words")
            if len(found) == 1:  # 통째로 넘겼을 때만 엔진이 준 나머지(글 전체, 토큰 확률)를 남긴다
                result |= got
        result["seconds"] = time.perf_counter() - t

    options = {k: str(v) if isinstance(v, Path) else v for k, v in vars(a).items()}
    result |= {
        "options": options,
        "audio_seconds": len(samples) / RATE,
        "fed_seconds": sum(len(f) for f in feeds) / RATE,
        "peak_memory": peak_memory(),
    }
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    text = result.get("text") or " ".join(line["text"] for line in result["lines"])
    print(f"{result['seconds']:.1f}초, 메모리 {result['peak_memory'] / 2**30:.1f}GB: {text[:200]}")


if __name__ == "__main__":
    main()
