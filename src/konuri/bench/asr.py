"""받아쓰기 엔진 재기: 정답 받아쓰기와 엔진 결과를 견주는 계산.

엔진을 돌리는 스크립트는 bench/asr/에 있다(무거운 의존성은 거기서만 깐다). 결과는 docs/bench/에 적는다.
"""

import unicodedata
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher
from statistics import median
from typing import Any


def normalize(text: str) -> str:
    """견주기 전에 띄어쓰기, 문장 부호, 대소문자 차이를 없앤다. 한국어 띄어쓰기는 정답도 흔들려서 세지 않는다."""
    text = unicodedata.normalize("NFC", text).lower()
    return "".join(c for c in text if unicodedata.category(c)[0] in "LN")


def edit_distance(a: str, b: str) -> int:
    """글자 단위 편집 거리(바꾸기, 빼기, 넣기)."""
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, cb in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (ca != cb))
    return row[-1]


def cer(reference: str, hypothesis: str) -> float:
    """글자 오류율. 정답이 비어 있으면 잴 수 없다(지어낸 글자 수는 `invented`로 센다)."""
    ref = normalize(reference)
    if not ref:
        raise ValueError("정답이 비어 있어요")
    return edit_distance(ref, normalize(hypothesis)) / len(ref)


def invented(hypothesis: str) -> int:
    """말이 없는 구간(무음, 음악)에서 엔진이 지어낸 글자 수."""
    return len(normalize(hypothesis))


def noun_recall(reference: str, hypothesis: str, nouns: Sequence[str]) -> float:
    """정답에 나온 고유명사 가운데 엔진이 맞힌 비율. 나온 횟수로 센다.

    한 글자짜리는 세지 않는다(다른 낱말 속 글자와 겹친다).
    """
    ref, hyp = normalize(reference), normalize(hypothesis)
    said = hit = 0
    for noun in {normalize(n) for n in nouns if len(normalize(n)) > 1}:
        said += ref.count(noun)
        hit += min(ref.count(noun), hyp.count(noun))
    if not said:
        raise ValueError("정답에 고유명사가 하나도 없어요")
    return hit / said


def line_errors(reference: str, lines: Sequence[str]) -> list[float]:
    """엔진 줄마다 정답과 어긋난 글자의 비율. 자신 없다는 표시가 틀린 줄을 가리키는지 볼 때 쓴다.

    ponytail: difflib로 맞춘 근사다(편집 거리의 정확한 역추적이 아니다). 줄끼리 견주는 데는 충분하다.
    """
    parts = [normalize(line) for line in lines]
    hyp = "".join(parts)
    matched = [False] * len(hyp)
    blocks = SequenceMatcher(None, normalize(reference), hyp, autojunk=False).get_matching_blocks()
    for block in blocks:
        matched[block.b : block.b + block.size] = [True] * block.size
    errors: list[float] = []
    at = 0
    for part in parts:
        wrong = matched[at : at + len(part)].count(False)
        errors.append(wrong / len(part) if part else 0.0)
        at += len(part)
    return errors


def onset_error(reference: Sequence[float], starts: Sequence[float]) -> float:
    """타임스탬프 오차(초): 말이 시작된 시각(정답)마다 가장 가까운 엔진 줄 시작과의 차이의 중앙값."""
    if not reference or not starts:
        raise ValueError("견줄 시각이 없어요")
    return median(min(abs(s - r) for s in starts) for r in reference)


def resplit[W: Mapping[str, Any]](
    words: Sequence[W], gap: float = 1.0, longest: float = 15.0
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


def number_words(lines: Sequence[Mapping[str, Any]], words: Sequence[dict[str, Any]]) -> None:
    """단어마다 그 단어가 든 엔진 줄의 번호(line)를 붙인다.

    엔진은 줄과 단어를 같은 순서로 주므로, 줄의 글자 수만큼 단어를 차례로 가져간다.
    시각으로 맞추면 길이가 0인 줄이나 줄 밖으로 삐져나온 단어에서 어긋난다.
    """
    at = 0
    for number, line in enumerate(lines):
        left = len(normalize(line["text"]))
        while at < len(words) and left > 0:
            left -= len(normalize(words[at]["text"]))
            words[at]["line"] = number
            at += 1
    for word in words[at:]:
        word["line"] = len(lines) - 1
