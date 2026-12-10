"""재료에 읽기 전용 SQL로 묻기(ADR-0013). 저장은 계속 파일이고, 물을 때만 메모리 SQLite에 올린다."""

import json
import sqlite3
import statistics
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from konuri.contract import QueryResult, TranscriptLine

TIME_LIMIT = 5.0
"""질문 하나가 돌 수 있는 시간(초). 끝없이 도는 SQL을 끊는다."""

# 읽기만 하는 동작. ATTACH, PRAGMA, INSERT, DROP 등 나머지는 모두 거절한다.
_ALLOWED = {
    sqlite3.SQLITE_SELECT,
    sqlite3.SQLITE_READ,
    sqlite3.SQLITE_FUNCTION,
    sqlite3.SQLITE_RECURSIVE,
}


class _Median:
    """중앙값. 집계로도, 움직이는 창(`median(x) OVER (ORDER BY ... ROWS ...)`)으로도 쓴다."""

    def __init__(self) -> None:
        self.values: list[float] = []

    def step(self, value: float | None) -> None:
        if value is not None:
            self.values.append(value)

    def inverse(self, value: float | None) -> None:
        if value is not None:
            self.values.remove(value)

    def value(self) -> float | None:
        return statistics.median(self.values) if self.values else None

    def finalize(self) -> float | None:
        return self.value()


def _deny(action: int, *_: Any) -> int:
    return sqlite3.SQLITE_OK if action in _ALLOWED else sqlite3.SQLITE_DENY


def _table(
    db: sqlite3.Connection, name: str, columns: list[str], rows: Iterable[list[Any]]
) -> None:
    cols = ", ".join(f'"{c}"' for c in columns)
    db.execute(f"CREATE TABLE {name} ({cols})")
    db.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})", rows)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(row) for row in f]


def query(
    lines: list[TranscriptLine], chat: Path, measures: Path, sql: str, limit: int
) -> QueryResult:
    """sql을 읽기 전용으로 돌려 최대 limit줄을 돌려준다. SQL의 오류는 ValueError로 그대로 알린다."""
    db = sqlite3.connect(":memory:")
    try:
        _table(
            db,
            "transcript",
            ["number", "start", "end", "text", "speaker", "uncertain"],
            ([x.number, x.start, x.end, x.text, x.speaker, int(x.uncertain)] for x in lines),
        )
        rows = _jsonl(chat) if chat.exists() else []
        _table(
            db,
            "chat",
            ["time", "kind", "author", "text", "amount"],
            ([r["time"], r.get("kind"), r["author"], r["text"], r.get("amount")] for r in rows),
        )
        if measures.exists():  # 잰 숫자 파일은 있을 때만 올린다.
            rows = _jsonl(measures)
            columns = list(dict.fromkeys(k for r in rows for k in r))
            _table(db, "measures", columns, ([r.get(c) for c in columns] for r in rows))
        db.create_window_function("median", 1, _Median)
        db.set_authorizer(_deny)  # 올린 뒤부터 읽기만 허락한다.
        deadline = time.monotonic() + TIME_LIMIT
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        cursor = db.execute(sql)
        got = cursor.fetchmany(limit + 1)
        columns = [c[0] for c in cursor.description or []]
        return QueryResult(columns, [list(r) for r in got[:limit]], len(got) > limit)
    except sqlite3.Error as e:
        raise ValueError(_explain(e)) from e
    finally:
        db.close()


def _explain(e: sqlite3.Error) -> str:
    text = str(e)
    if "not authorized" in text:
        return "읽기 전용이에요. SELECT만 쓸 수 있어요(고치기, 지우기, ATTACH, PRAGMA는 안 돼요)."
    if "interrupted" in text:
        return f"{TIME_LIMIT:g}초 안에 끝나지 않았어요. 구간을 좁혀 다시 물어 주세요."
    return f"SQL 오류: {text}"
