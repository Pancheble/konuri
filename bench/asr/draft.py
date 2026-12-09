"""정답 받아쓰기 초안: 엔진 둘의 결과를 겹쳐, 서로 다르게 들은 곳을 {가|나}로 표시한다.

    python3 bench/asr/draft.py 가.json 나.json 초안.txt

줄과 시각은 '가'의 것을 쓴다. 사람이 소리를 들으며 {가|나}를 하나로 고치고 나머지도 고친다.
한 엔진의 결과만 보고 고치면 정답이 그 엔진 쪽으로 기울어서 둘을 같이 보여 준다.
"""

import json
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path


def key(word: str) -> str:
    """글자와 숫자만 남긴다. 띄어쓰기와 문장부호만 다른 곳은 표시하지 않는다(오류율도 안 센다)."""
    return "".join(c for c in word.lower() if unicodedata.category(c)[0] in "LN")


a, b = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[1:3])
lines = [(line["start"], line["text"].split()) for line in a["lines"] if line["text"].strip()]
ours = [w for _, words in lines for w in words]
theirs = " ".join(line["text"] for line in b["lines"]).split()

# '가'의 낱말마다 초안에 적을 글. 다르게 들은 곳은 첫 낱말에 {가|나}를 몰아 적는다.
shown = list(ours)
tail = ""  # '가'가 끝난 뒤에 '나'만 들은 말
matcher = SequenceMatcher(None, [key(w) for w in ours], [key(w) for w in theirs], autojunk=False)
for op, i, j, k, m in matcher.get_opcodes():
    if op == "equal" or key("".join(ours[i:j])) == key("".join(theirs[k:m])):
        continue
    mark = "{" + " ".join(ours[i:j]) + "|" + " ".join(theirs[k:m]) + "}"
    if i == len(ours):
        tail = mark
    elif i == j:  # '나'만 들은 말은 다음 낱말 앞에 붙인다
        shown[i] = mark + " " + shown[i]
    else:
        shown[i:j] = [mark] + [""] * (j - i - 1)

out: list[str] = []
at = 0
for start, words in lines:
    text = " ".join(w for w in shown[at : at + len(words)] if w)
    at += len(words)
    if text:
        out.append(f"[{int(start) // 60:02d}:{start % 60:04.1f}] {text}")
if tail:
    out.append(f"[--:--] {tail}")
Path(sys.argv[3]).write_text("\n".join(out) + "\n", encoding="utf-8")
