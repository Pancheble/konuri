"""조각을 나눠 읽은 에이전트 기록(stream-json)에서 메인과 하위 에이전트의 시간을 나눠 센다(#78). 숫자만 낸다.

    python bench/digest/split.py <기록 파일>...

하위 에이전트의 메시지는 `parent_tool_use_id`가 붙어 나온다. 붙지 않은 것이 메인이다.
하위 에이전트는 뒤에서 돌고, 메인의 턴은 하나가 끝났다고 알릴 때마다 새로 시작한다. 그래서 result 줄이 여러 개이고
`duration_ms`는 턴 하나의 것이다. 전체 시간은 기록의 처음부터 마지막 줄까지로 센다(`usage.py`의 시간은 마지막 턴이다).
전체 토큰과 정가는 `usage.py`가 센다(마지막 result의 modelUsage에 하위 에이전트 몫이 들어 있다).
"""

import collections
import json
import statistics
import sys
from datetime import datetime
from typing import Any


def _t(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def read(path: str) -> dict[str, Any]:
    start = end = None
    spawned: dict[str, float] = {}  # 하위 에이전트마다 메인이 띄운 때
    span: dict[str, float] = {}  # 하위 에이전트마다 마지막 메시지의 때
    readers: collections.Counter[str] = collections.Counter()  # 조각을 맡은 하위 에이전트와 맡은 횟수
    calls: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    refused: collections.Counter[str] = collections.Counter()
    for line in open(path, encoding="utf-8"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind, parent = e.get("type"), e.get("parent_tool_use_id")
        stamp = e.get("timestamp") or e.get("written_at")
        ts = _t(stamp) if stamp else None
        if ts:
            start, end = start or ts, ts
            if parent:
                span[parent] = ts
        if kind == "assistant":
            for b in e["message"]["content"]:
                if b.get("type") == "tool_use":
                    name = b["name"].removeprefix("mcp__konuri__")
                    calls[parent or ""][name] += 1
                    if name in ("Agent", "Task") and ts:
                        spawned[b["id"]] = ts
                    if name == "claim_piece" and parent:
                        readers[parent] += 1
        elif kind == "user" and isinstance(e["message"]["content"], list):
            refused[parent or ""] += sum(
                b.get("type") == "tool_result" and bool(b.get("is_error")) for b in e["message"]["content"]
            )
    return dict(start=start, end=end, spawned=spawned, span=span, readers=readers, calls=calls, refused=refused)


def _secs(label: str, secs: list[float]) -> str:
    return (
        f"  {label} {len(secs)}개: 중앙값 {statistics.median(secs):.0f}초, 가장 짧은 {min(secs):.0f}초, "
        f"가장 긴 {max(secs):.0f}초, 합 {sum(secs):.0f}초"
    )


def report(path: str) -> None:
    r = read(path)
    print(path)
    readers = [a for a in r["span"] if a in r["readers"] and a in r["spawned"]]
    if not readers:
        print("  조각을 맡은 하위 에이전트가 없다")
        return
    others = [a for a in r["span"] if a not in r["readers"] and a in r["spawned"]]
    first = min(r["spawned"][a] for a in readers)
    last = max(r["span"][a] for a in readers)
    print(
        f"  시간: 준비(처음~첫 띄우기) {first - r['start']:.0f}초, 조각 읽기(첫 띄우기~조각을 맡은 마지막 에이전트의 끝) "
        f"{last - first:.0f}초, 끝(그 뒤) {r['end'] - last:.0f}초, 전체 {r['end'] - r['start']:.0f}초"
    )
    print(
        f"  조각을 맡은 호출(claim_piece) {sum(r['readers'].values())}번, "
        f"띄우는 데 {max(r['spawned'][a] for a in readers) - first:.0f}초"
    )
    print(_secs("조각을 맡은 에이전트", [r["span"][a] - r["spawned"][a] for a in readers]))
    if others:
        print(_secs("끝 단계를 맡은 에이전트", [r["span"][a] - r["spawned"][a] for a in others]))
    groups = [("메인", [""]), ("조각을 맡은 에이전트", readers), ("끝 단계를 맡은 에이전트", others)]
    for who, ids in groups:
        c: collections.Counter[str] = collections.Counter()
        for a in ids:
            c.update(r["calls"][a])
        if c:
            print(
                f"  {who}: 도구 호출 {sum(c.values())}번(거절 {sum(r['refused'][a] for a in ids)}번): "
                + ", ".join(f"{n} {k}" for n, k in c.most_common())
            )


if __name__ == "__main__":
    for p in sys.argv[1:]:
        report(p)
