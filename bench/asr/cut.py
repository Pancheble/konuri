"""16kHz 모노 wav에서 샘플 구간을 잘라 낸다.

python3 bench/asr/cut.py 원고.wav 시작(초) 길이(초) 샘플.wav
"""

import sys
import wave

src, start, seconds, out = sys.argv[1], float(sys.argv[2]), float(sys.argv[3]), sys.argv[4]
with wave.open(src) as f, wave.open(out, "wb") as g:
    rate = f.getframerate()
    f.setpos(int(start * rate))
    g.setparams(f.getparams())
    g.writeframes(f.readframes(int(seconds * rate)))
