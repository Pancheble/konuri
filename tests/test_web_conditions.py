"""web: 조건의 나무와 filter의 SQL을 서로 바꾸기. 바꾼 SQL은 runtime의 filter로 돌려 본다.

내용은 모두 가짜다(실제 시청자, 스트리머, 받아쓰기·채팅의 글을 넣지 않는다).
"""

from pathlib import Path
from typing import Any

import pytest
from test_filter import make
from test_raw import raw

from konuri.web.conditions import columns, from_sql, to_sql


def cond(column: str, op: str, value: Any = None) -> dict[str, Any]:
    return {"column": column, "op": op} | ({} if value is None else {"value": value})


def tree(*items: dict[str, Any], op: str = "and") -> dict[str, Any]:
    return {
        "where": {"op": op, "items": list(items)},
        "order": [{"column": "start", "desc": False}],
        "columns": ["name"],
    }


# make()의 candidate(시작 순): d 인사(0초, 까닭 모름), a 벌칙(2초, 씀), c 게임(8초), b 노래(10초, 뺌)
@pytest.mark.parametrize(
    ("condition", "expected"),
    [
        # 글
        (cond("name", "=", "a 벌칙"), ["a 벌칙"]),
        (cond("name", "!=", "a 벌칙"), ["d 인사", "c 게임", "b 노래"]),
        (cond("name", "contains", "노"), ["b 노래"]),
        (cond("name", "not_contains", "노"), ["d 인사", "a 벌칙", "c 게임"]),
        (cond("name", "starts", "c"), ["c 게임"]),
        (cond("name", "ends", "인사"), ["d 인사"]),
        (cond("quote", "empty"), ["d 인사", "c 게임"]),
        (cond("group", "=", "없는 묶음"), []),  # group은 SQL의 낱말이라 감싸야 돈다
        (cond("group", "empty"), ["d 인사", "a 벌칙", "c 게임", "b 노래"]),
        (cond("quote", "not_empty"), ["a 벌칙", "b 노래"]),
        # 숫자
        (cond("lines.last", "=", 3), ["a 벌칙"]),
        (cond("lines.last", "!=", 3), ["d 인사", "c 게임", "b 노래"]),
        (cond("start", ">", 8), ["b 노래"]),
        (cond("start", "<", 2), ["d 인사"]),
        (cond("lines.first", ">=", 5), ["c 게임", "b 노래"]),
        (cond("end", "<=", 5.5), ["d 인사", "a 벌칙"]),
        (cond("start", "empty"), []),
        (cond("start", "not_empty"), ["d 인사", "a 벌칙", "c 게임", "b 노래"]),
        # 참·거짓
        (cond("highlight", "=", True), ["a 벌칙", "c 게임", "b 노래"]),
        (cond("unknown", "!=", False), ["d 인사"]),
        # 상태(used)
        (cond("used", "=", "open"), ["d 인사", "c 게임"]),
        (cond("used", "=", "used"), ["a 벌칙"]),
        (cond("used", "=", "dropped"), ["b 노래"]),
        (cond("used", "!=", "open"), ["a 벌칙", "b 노래"]),
        (cond("used", "!=", "used"), ["d 인사", "c 게임", "b 노래"]),
        (cond("used", "!=", "dropped"), ["d 인사", "a 벌칙", "c 게임"]),
        (cond("used", "in", ["open", "dropped"]), ["d 인사", "c 게임", "b 노래"]),
        # 다음 중 하나
        (cond("group", "in", ["없는 묶음", "it's"]), []),
        # 여러 값
        (cond("people", "has", "가짜B"), ["b 노래"]),
        (cond("people", "not_has", "가짜B"), ["d 인사", "a 벌칙", "c 게임"]),
        (cond("people", "has", ["가짜A", "가짜B"]), ["a 벌칙", "b 노래"]),
        (cond("people", "not_has", ["가짜A", "가짜B"]), ["d 인사", "c 게임"]),
        (cond("people", "empty"), ["d 인사", "c 게임"]),
        (cond("people", "not_empty"), ["a 벌칙", "b 노래"]),
    ],
)
def test_each_condition_filters_and_comes_back(
    tmp_path: Path, sample: Path, condition: dict[str, Any], expected: list[str]
) -> None:
    rt, sid = make(tmp_path, sample)
    sql = to_sql(tree(condition))
    assert [c["name"] for c in rt.filter_candidates(sid, sql).candidates] == expected
    assert from_sql(sql) == tree(condition)


def test_groups_order_and_columns(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    # (start > 1 AND (people에 가짜B OR 이름이 c 게임)) OR 까닭 모름
    nested = {
        "op": "and",
        "items": [
            cond("start", ">", 1),
            {"op": "or", "items": [cond("people", "has", "가짜B"), cond("name", "=", "c 게임")]},
        ],
    }
    t = tree(nested, cond("unknown", "=", True), op="or")
    sql = to_sql(t)
    assert "(" in sql and from_sql(sql) == t
    assert [c["name"] for c in rt.filter_candidates(sid, sql).candidates] == [
        "d 인사",
        "c 게임",
        "b 노래",
    ]

    # 여러 열로 정렬: 판정 내림(씀, 뺌, 판정 없음), 같으면 시작 오름. 볼 key는 고른 순서대로.
    t: dict[str, Any] = {
        "where": {"op": "and", "items": []},
        "order": [{"column": "used", "desc": True}, {"column": "start", "desc": False}],
        "columns": ["start", "name", "end"],
    }
    sql = to_sql(t)
    assert "WHERE" not in sql and from_sql(sql) == t
    got = rt.filter_candidates(sid, sql).candidates
    assert [c["name"] for c in got] == ["a 벌칙", "b 노래", "d 인사", "c 게임"]
    assert list(got[0]) == ["start", "name", "end"]

    # 전부 보기
    t = {"where": {"op": "and", "items": []}, "order": [], "columns": None}
    sql = to_sql(t)
    assert sql == "SELECT *\nFROM candidates" and from_sql(sql) == t
    assert "sections" in rt.filter_candidates(sid, sql).candidates[0]


def test_sql_reads_well_and_keeps_groups() -> None:
    t = tree(cond("people", "has", ["a", "b"]), cond("lines.first", ">=", 2), cond("end", "<", 9))
    assert to_sql(t) == (
        "SELECT name\nFROM candidates\nWHERE (has(people, 'a') OR has(people, 'b'))\n"
        '  AND "lines.first" >= 2\n  AND "end" < 9\nORDER BY start'
    )
    # 열이나 잇는 말이 다르면 값이 여럿인 조건이 아니라 묶음이다
    for where in (
        "(has(people, 'a') AND has(people, 'b'))",
        "(has(people, 'a') OR has(memory, 'b'))",
    ):
        got = from_sql(f"SELECT * FROM candidates WHERE {where}")
        assert got is not None and len(got["where"]["items"][0]["items"]) == 2


def test_state_and_one_of_read_well(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    rt.group_candidates(sid, {"노래 자랑": ["b 노래"], "벌칙 받기": ["a 벌칙", "c 게임"]})
    t = tree(cond("used", "in", ["open", "used"]), cond("group", "in", ["벌칙 받기", "노래 자랑"]))
    sql = to_sql(t)
    assert (
        "(used IS NULL OR used = TRUE)" in sql and "\"group\" IN ('벌칙 받기', '노래 자랑')" in sql
    )
    assert from_sql(sql) == t
    got = rt.filter_candidates(sid, sql).candidates
    assert [c["name"] for c in got] == ["a 벌칙", "c 게임"]
    # 하나만 고른 상태는 "같음"과 같은 SQL이다
    assert from_sql(to_sql(tree(cond("used", "in", ["used"])))) == tree(cond("used", "=", "used"))


@pytest.mark.parametrize(
    ("saved", "state"),
    [
        ("used = 1", ("=", "used")),
        ("used = FALSE", ("=", "dropped")),
        ("used IS NULL", ("=", "open")),
        ("used IS NOT NULL", ("!=", "open")),
        ("is_empty(used)", ("=", "open")),
        ("NOT is_empty(used)", ("!=", "open")),
        ("used IS NOT TRUE", ("!=", "used")),
        ("used IS NOT 0", ("!=", "dropped")),
    ],
)
def test_filters_saved_before_open_as_state(
    tmp_path: Path, sample: Path, saved: str, state: tuple[str, str]
) -> None:
    rt, sid = make(tmp_path, sample)
    sql = f"SELECT name FROM candidates WHERE {saved}"
    t = from_sql(sql)
    assert t is not None and t["where"]["items"] == [cond("used", *state)]
    assert (
        rt.filter_candidates(sid, to_sql(t)).candidates == rt.filter_candidates(sid, sql).candidates
    )


def test_values_stay_values(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    for value in ["a 벌칙' OR '1'='1", "'); DROP TABLE candidates; --", "%", "_", "\\", '"']:
        for op in ["=", "contains", "starts", "ends"]:
            t = tree(cond("name", op, value))
            sql = to_sql(t)
            assert rt.filter_candidates(sid, sql).candidates == []
            assert from_sql(sql) == t
        t = tree(cond("people", "has", value))
        assert rt.filter_candidates(sid, to_sql(t)).candidates == []
        assert from_sql(to_sql(t)) == t
    # 이름에 큰따옴표가 든 열도 열 이름으로만 들어간다
    t = tree(cond('sections.a"b', "empty"))
    assert from_sql(to_sql(t)) == t
    # 글자 그대로의 %가 든 값을 찾는다
    t = tree(cond("name", "contains", " "), cond("name", "not_contains", "%"))
    assert len(rt.filter_candidates(sid, to_sql(t)).candidates) == 4


def test_reads_hand_written_shapes() -> None:
    sql = (
        'SELECT name, start, "end" FROM candidates '
        "WHERE \"measures.chatters\" >= 2 and not is_empty(people) AND quote LIKE '%벌칙%' "
        "AND name <> 'x' AND start = -1.5 ORDER BY start DESC, name ASC;"
    )
    assert from_sql(sql) == {
        "where": {
            "op": "and",
            "items": [
                cond("measures.chatters", ">=", 2),
                cond("people", "not_empty"),
                cond("quote", "contains", "벌칙"),
                cond("name", "!=", "x"),
                cond("start", "=", -1.5),
            ],
        },
        "order": [{"column": "start", "desc": True}, {"column": "name", "desc": False}],
        "columns": ["name", "start", "end"],
    }


def test_reads_is_and_bool_numbers(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    # docs/filter.md의 첫 예시 filter
    sql = (
        'SELECT name, start, "end", link, quote, people\nFROM candidates\n'
        "WHERE highlight = 1 AND used IS NOT 0 AND NOT is_empty(people)\nORDER BY start"
    )
    t = from_sql(sql)
    assert t is not None and t["where"]["items"][1] == cond("used", "!=", "dropped")
    assert (
        rt.filter_candidates(sid, to_sql(t)).candidates == rt.filter_candidates(sid, sql).candidates
    )
    assert from_sql(
        "SELECT * FROM candidates WHERE start IS NULL AND highlight = 1 AND used IS 1"
    ) == {
        "where": {
            "op": "and",
            "items": [
                cond("start", "empty"),
                cond("highlight", "=", True),
                cond("used", "=", "used"),
            ],
        },
        "order": [],
        "columns": None,
    }
    assert from_sql("SELECT * FROM candidates WHERE used IS NULL")["where"]["items"] == [  # pyright: ignore[reportOptionalSubscript]
        cond("used", "=", "open")
    ]
    # 글·여러 값 열의 IS NULL은 없는 값만 잡는다. 화면이 쓰는 is_empty와 뜻이 달라 화면이 읽지 않는다(코드로만)
    for sql in (
        "SELECT * FROM candidates WHERE quote IS NOT NULL",
        "SELECT * FROM candidates WHERE quote IS NULL",
        "SELECT * FROM candidates WHERE people IS NULL",
        "SELECT * FROM candidates WHERE people IS NOT NULL",
        "SELECT * FROM candidates WHERE sections.a IS NULL",
    ):
        assert from_sql(sql) is None, sql


@pytest.mark.parametrize(
    ("hand", "value", "expected"),
    [
        ("used != 0", True, ["a 벌칙"]),
        ("used <> 0", True, ["a 벌칙"]),
        ("used != FALSE", True, ["a 벌칙"]),
        ("used != 1", False, ["b 노래"]),
        ("used <> 1", False, ["b 노래"]),
        ("used != TRUE", False, ["b 노래"]),
    ],
)
def test_hand_written_not_equal_on_bool_keeps_meaning(
    tmp_path: Path, sample: Path, hand: str, value: bool, expected: list[str]
) -> None:
    rt, sid = make(tmp_path, sample)  # 판정 없는 d, c는 두 SQL 모두에서 빠진다
    sql = f"SELECT name FROM candidates WHERE {hand}"
    t = from_sql(sql)
    assert t == {
        "where": {"op": "and", "items": [cond("used", "=", "used" if value else "dropped")]},
        "order": [],
        "columns": ["name"],
    }
    assert [c["name"] for c in rt.filter_candidates(sid, sql).candidates] == expected
    assert t is not None
    assert [c["name"] for c in rt.filter_candidates(sid, to_sql(t)).candidates] == expected


@pytest.mark.parametrize(
    "sql",
    [
        # 다른 표와 묶기
        "SELECT c.name FROM candidates c JOIN chat ON 1",
        "SELECT name FROM candidates WHERE start IN (SELECT time FROM chat)",
        "SELECT * FROM chat",
        # 셈해서 만든 열
        'SELECT "end" - start AS length FROM candidates',
        'SELECT name FROM candidates WHERE "end" - start > 60',
        "SELECT count(*) FROM candidates",
        # 모르는 함수
        "SELECT name FROM candidates WHERE instr(quote, '50%') > 0",
        "SELECT name FROM candidates WHERE json_array_length(people) > 1",
        'SELECT name FROM candidates WHERE 3 IN ("lines.first")',
        # 화면이 쓰지 않는 모양
        "SELECT name FROM candidates WHERE a = 1 AND b = 2 OR c = 3",
        "SELECT name FROM candidates WHERE name IS NOT 'x'",
        "SELECT name FROM candidates WHERE name LIKE '%a_b%'",
        "SELECT name FROM candidates WHERE name NOT LIKE 'a%'",
        "SELECT name FROM candidates WHERE NOT start > 1",
        "SELECT name FROM candidates ORDER BY start LIMIT 3",
        # 상태와 "다음 중 하나"로 못 읽는 것
        "SELECT name FROM candidates WHERE used = 2",
        "SELECT name FROM candidates WHERE used > 0",
        "SELECT name FROM candidates WHERE name IN ('x')",
        "SELECT name FROM candidates WHERE \"group\" NOT IN ('x')",
        'SELECT name FROM candidates WHERE "group" IN ()',
        'SELECT name FROM candidates WHERE "group" IN (1)',
        # 틀린 SQL
        "SELEC name FROM candidates",
        "SELECT name FROM candidates WHERE (start > 1",
        "SELECT FROM candidates",
        "DELETE FROM candidates",
        "",
        "SELECT name FROM candidates; SELECT 1",
    ],
)
def test_other_shapes_are_code_only(sql: str) -> None:
    assert from_sql(sql) is None


def test_bad_tree_is_refused() -> None:
    bad: dict[str, Any]
    for bad in [
        tree(cond("name", "~", "x")),
        tree(cond("name", "contains", 1)),
        tree(cond("people", "has", 1)),
        tree(cond("people", "has", [])),
        tree(cond("people", "has", ["가짜A", 1])),
        tree(cond("start", ">", float("inf"))),
        tree(cond("start", ">", None) | {"value": None}),
        tree({"op": "xor", "items": [cond("start", "empty")]}),
        tree({"op": "or", "items": []}),
        tree(cond("used", "=", True)),
        tree(cond("used", "in", [])),
        tree(cond("group", "in", [])),
        tree(cond("group", "in", [1])),
        tree(cond("name", "in", ["a"])),
        tree() | {"columns": list[str]()},
    ]:
        with pytest.raises(ValueError):
            to_sql(bad)


def test_columns_from_raw(tmp_path: Path, sample: Path) -> None:
    rt, sid = make(tmp_path, sample)
    rt.group_candidates(sid, {"노래 자랑": ["b 노래"], "벌칙 받기": ["a 벌칙", "c 게임"]})
    got = {c["name"]: c for c in columns(raw(rt, sid))}
    kinds = {name: c["kind"] for name, c in got.items()}
    assert {k: kinds[k] for k in ["name", "start", "end", "used", "people", "lines.first"]} == {
        "name": "text",
        "start": "number",
        "end": "number",
        "used": "state",
        "people": "list",
        "lines.first": "number",
    }
    assert kinds["measures.chatters"] == "number" and kinds["group"] == "text"
    assert not {"tags", "scores", "categories", "no_match", "rank"} & {n.split(".")[0] for n in got}
    assert kinds["sections.무슨 일"] == "text"
    assert got["people"]["values"] == ["가짜A", "가짜B"]  # 많은 순, 같으면 가나다순
    assert got["group"]["values"] == ["벌칙 받기", "노래 자랑"]  # 먼저 나온 순
    assert "values" not in got["name"]
    assert got["used"]["values"] == ["open", "used", "dropped"]
    assert got["start"]["range"] == [0, 10] and "range" not in got["name"]
    # 화면이 고를 수 있는 열은 runtime의 filter에도 있다
    sql = "SELECT " + ", ".join(f'"{n}"' for n in got) + " FROM candidates"
    assert len(rt.filter_candidates(sid, sql).candidates) == 4
