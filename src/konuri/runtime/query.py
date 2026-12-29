"""재료에 읽기 전용 SQL로 묻기(ADR-0013). 저장은 계속 파일이고, 물을 때만 메모리 SQLite에 올린다."""

import json
import sqlite3
import statistics
import threading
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


def _items(values: Any) -> list[Any]:
    """여러 값이 든 열(JSON 목록 글)의 값들. 목록이 아니면 그 값 하나로 본다."""
    try:
        got = json.loads(values)
    except (TypeError, ValueError):
        return [] if values is None else [values]
    return got if isinstance(got, list) else [got]  # pyright: ignore[reportUnknownVariableType]


def _has(values: Any, value: Any) -> int:
    """has(people, '별이'): 여러 값이 든 열에 그 값이 있으면 1."""
    return int(value in _items(values))


def _is_empty(value: Any) -> int:
    """is_empty(people): 없는 값(NULL), 빈 글, 빈 목록, 빈 묶음이면 1."""
    return int(value is None or value in ("", "[]", "{}"))


def _table(
    db: sqlite3.Connection, name: str, columns: list[str], rows: Iterable[list[Any]]
) -> None:
    cols = ", ".join('"' + c.replace('"', '""') + '"' for c in columns)
    db.execute(f"CREATE TABLE {name} ({cols})")
    db.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(columns))})", rows)


def _jsonl(path: Path) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(row) for row in f]


_images: dict[Path, tuple[Any, bytes]] = {}
"""원고마다 표를 올려 둔 SQLite 한 벌(재료가 바뀌면 다시 올린다)."""
_images_lock = threading.Lock()


def _image(lines: list[TranscriptLine], chat: Path, measures: Path) -> bytes:
    """표 셋을 올린 SQLite를 통째로 떠 둔 것. 물을 때마다 올리면 채팅이 10만 줄인 원고에서 0.3초가 들고,
    여러 에이전트가 같이 물으면 서로 막혀 하나에 1분이 넘게 걸렸다(#78). 한 번 올리고 재료가 바뀔 때만 다시 올린다."""
    files = [p.stat().st_mtime_ns if p.exists() else None for p in (chat, measures)]
    stamp = (len(lines), lines[-1:], files)
    # ponytail: 잠금 하나라 원고가 달라도 올리는 동안은 줄을 선다. 원고마다 한 번이다.
    with _images_lock:
        if chat in _images and _images[chat][0] == stamp:
            return _images[chat][1]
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
                ["time", "author", "text", "amount"],
                ([r["time"], r["author"], r["text"], r.get("amount")] for r in rows),
            )
            if measures.exists():  # 잰 숫자 파일은 있을 때만 올린다.
                rows = _jsonl(measures)
                columns = list(dict.fromkeys(k for r in rows for k in r))
                _table(db, "measures", columns, ([r.get(c) for c in columns] for r in rows))
            db.commit()
            _images[chat] = (stamp, db.serialize())
        finally:
            db.close()
        return _images[chat][1]


Table = tuple[list[str], list[list[Any]]]
"""더 올릴 표 하나: 열 이름과 줄들."""


def query(
    lines: list[TranscriptLine],
    chat: Path,
    measures: Path,
    sql: str,
    limit: int | None,
    tables: dict[str, Table] | None = None,
) -> QueryResult:
    """sql을 읽기 전용으로 돌려 최대 limit줄(None이면 전부)을 돌려준다. SQL의 오류는 ValueError로 그대로 알린다.

    tables는 재료의 표 셋 옆에 더 올릴 표다(filter의 candidates).
    """
    image = _image(lines, chat, measures)
    db = sqlite3.connect(":memory:")
    try:
        db.deserialize(image)
        for name, (columns, rows) in (tables or {}).items():
            _table(db, name, columns, rows)
        if tables:
            # 큰따옴표로 감싼 없는 열("categories.없는 갈래")을 글로 읽지 않고 없는 열이라고 알린다.
            db.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
        db.create_window_function("median", 1, _Median)
        db.create_function("has", 2, _has, deterministic=True)
        db.create_function("is_empty", 1, _is_empty, deterministic=True)
        db.set_authorizer(_deny)  # 올린 뒤부터 읽기만 허락한다.
        deadline = time.monotonic() + TIME_LIMIT
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        cursor = db.execute(sql)
        got = cursor.fetchall() if limit is None else cursor.fetchmany(limit + 1)
        columns = [c[0] for c in cursor.description or []]
        cut = limit is not None and len(got) > limit
        return QueryResult(columns, [list(r) for r in got[:limit]], cut)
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
