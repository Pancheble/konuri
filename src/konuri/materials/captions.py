"""유튜브 json3 자막을 받아쓰기 줄로 바꾼다. 자동 자막은 글자가 끝나기 전에 같은 말이 한 번 더 나오는 줄이 있다."""

from typing import Any

from konuri.contract import TranscriptLine


def parse_json3(data: dict[str, Any]) -> list[TranscriptLine]:
    """줄 번호는 0이다(런타임이 매긴다). 겹친 시간은 다음 줄의 시작에서 끊고, 앞 줄에 든 말이 그대로 또 나오면 버린다."""
    rows: list[tuple[float, float, str]] = []
    for event in data.get("events", []):
        # aAppend는 줄바꿈만 든 이벤트라 text가 비어 걸러진다.
        text = " ".join("".join(s.get("utf8", "") for s in event.get("segs", [])).split())
        if not text:
            continue
        start = event["tStartMs"] / 1000
        end = start + event.get("dDurationMs", 0) / 1000
        if rows and start < rows[-1][1]:
            prev = rows[-1][2]
            if text in prev:
                continue
            if text.startswith(prev):  # 앞 줄에 한 줄을 더 이어 붙인 모양이면 새 말만 남긴다
                text = text[len(prev) :].strip()
            rows[-1] = (rows[-1][0], start, prev)
        rows.append((start, end, text))
    return [TranscriptLine(0, a, max(a, b), t) for a, b, t in rows]
