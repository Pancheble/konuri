"""조건의 나무와 filter의 SQL을 서로 바꾸기(ADR-0021, ADR-0022). runtime 안쪽을 부르지 않고 docs/filter.md의 열과
함수만 쓴다. 나무는 화면과 주고받는 값일 뿐 저장하지 않고, 받는 쪽과의 약속도 아니다.

나무의 모양(JSON):

    {
      "where": {"op": "and" | "or", "items": [조건이나 묶음, ...]},
      "order": [{"column": "start", "desc": false}, ...],
      "columns": ["name", "start", ...] | null      # null이면 전부(SELECT *)
    }

조건은 {"column": 열, "op": 조건, "value": 값}이다. "empty", "not_empty"에는 "value"가 없다.

| 종류 | op |
|---|---|
| 글 | "=", "!=", "contains", "not_contains", "starts", "ends" |
| 숫자 | "=", "!=", ">", "<", ">=", "<=" |
| 참·거짓 | "=", "!=" (값이 true나 false. "!="는 `IS NOT`이라 값이 없는 것(NULL)도 남긴다) |
| 상태(used) | "=", "!=", "in" (값이 "open", "used", "dropped") |
| group | 글의 조건과 "in" |
| 여러 값 | "has", "not_has" |
| 모두 | "empty", "not_empty" |

상태는 raw와 SQL의 `used`다. open은 `used IS NULL`, used는 `used = TRUE`, dropped는 `used = FALSE`로 적고 다시 읽을 때
상태로 보인다. "!="는 `IS NOT`이라 "dropped가 아닌 것"에 open이 든다. `is_empty(used)`, `used IS NOT 0`처럼 전에 적은 모양도
상태로 읽는다.

"in"("다음 중 하나")의 값은 글의 목록이다. group은 `"group" IN ('a', 'b')`, 상태는 `(used IS NULL OR used = TRUE)`로 적고
괄호로 묶인 이 모양을 다시 "in"으로 읽는다.

숫자·참·거짓 열의 `IS NULL`, `IS NOT NULL`은 "empty", "not_empty"로 읽는다. 글·여러 값 열의 `IS NULL`은 없는 값만
잡고, 화면이 쓰는 `is_empty`는 빈 글과 빈 목록도 잡는다. 그래서 `IS NULL`을 `is_empty`로 바꿔 적으면 뜻이 달라지니
화면은 읽지 않는다(SQL 전체가 None, "코드로만"). 참·거짓 열의 1과 0은 true와 false로 읽는다.
참·거짓 열의 `!= 0`, `<> 1`처럼 값을 뒤집는 `!=`는 "="로 읽는다(`used != 0`은 `used = 1`과 같다).

"has"와 "not_has"의 값은 여러 개(글의 목록)여도 된다. "has"는 하나라도 있으면, "not_has"는 하나도 없으면 맞는다.
SQL로는 `(has(people, 'a') OR has(people, 'b'))`, `(NOT has(people, 'a') AND NOT has(people, 'b'))`이고, 괄호로 묶인 이 모양은
값이 여럿인 조건 하나로 읽는다.

묶음은 겹쳐 쓴다. 조건이 하나뿐인 묶음은 "그리고"와 "또는"이 같은 뜻이라 SQL에서 되돌리면 "and"로 나온다.
"""

import math
import re
from collections import Counter
from typing import Any, cast

TEXT, NUMBER, BOOL, LIST, STATE = "text", "number", "bool", "list", "state"
_STATES = ("open", "used", "dropped")

_COMPARE = ("=", "!=", ">", "<", ">=", "<=")
_LIKE = {"contains": "%{}%", "not_contains": "%{}%", "starts": "{}%", "ends": "%{}"}
_FUNCS = ("has", "not_has", "empty", "not_empty")
_KEYWORDS = {
    "SELECT", "FROM", "WHERE", "AND", "OR", "NOT", "LIKE", "ESCAPE",
    "ORDER", "BY", "ASC", "DESC", "TRUE", "FALSE", "IS", "NULL", "IN",
}  # fmt: skip
_TOKEN = re.compile(
    r"""\s*(?:
      (?P<ident>"(?:[^"]|"")*")
    | (?P<string>'(?:[^']|'')*')
    | (?P<number>-?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)
    | (?P<word>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<op>!=|<>|>=|<=|[=<>(),*])
    )""",
    re.X,
)

# 열의 종류(docs/filter.md의 "candidates의 열"). 안에 값이 든 열은 점 앞의 이름으로 정한다.
_KINDS = {
    **dict.fromkeys(("name", "title", "group", "link", "quote", "node", "file", "sections"), TEXT),
    **dict.fromkeys(("number", "start", "end", "lines", "measures"), NUMBER),
    **dict.fromkeys(("highlight", "unknown"), BOOL),
    "used": STATE,
    **dict.fromkeys(("people", "memory", "candidate_links"), LIST),
}
_NESTED = ("lines", "measures", "sections")


def columns(raw: dict[str, Any]) -> list[dict[str, Any]]:
    """source의 raw(raw.json의 내용)에서 filter에 쓸 열과 그 종류(text, number, bool, list, state)를 알아낸다.

    값이 정해진 열(used, group, people)은 고를 값의 목록("values")도 준다. group은 먼저 나온 순, people은 많은 순(같으면
    가나다순)이다. 숫자 열은 그 source의 가장 작은 값과 큰 값("range")을 준다.
    """
    found: list[dict[str, Any]] = raw.get("candidates", [])
    inner: dict[str, list[str]] = {
        "lines": ["first", "last"],
        "measures": [],
        "sections": [],
    }
    for key, names in inner.items():
        for c in found:
            names.extend(_inner(c, key))
        inner[key] = list(dict.fromkeys(names))

    people = Counter(p for c in found for p in c.get("people", []))
    values = {
        "used": list(_STATES),
        "group": list(dict.fromkeys(g for c in found if (g := c.get("group")))),
        "people": sorted(people, key=lambda p: (-people[p], p)),
    }
    out: list[dict[str, Any]] = []
    for key, kind in _KINDS.items():
        if key not in _NESTED:
            more = {"values": values[key]} if key in values else {}
            out.append({"name": key, "kind": kind, **more})
    for key in _NESTED:
        for name in inner[key]:
            out.append({"name": f"{key}.{name}", "kind": _KINDS[key]})
    for column in out:
        if column["kind"] == NUMBER:
            key, _, name = column["name"].partition(".")
            got = [_inner(c, key).get(name) if name else c.get(key) for c in found]
            if nums := [n for n in got if isinstance(n, int | float)]:
                column["range"] = [min(nums), max(nums)]
    return out


def _inner(candidate: dict[str, Any], key: str) -> dict[str, Any]:
    return candidate.get(key) or {}


# 나무에서 SQL로


def to_sql(tree: dict[str, Any]) -> str:
    """조건의 나무를 filter의 SQL로 바꾼다. 늘 된다. 나무가 모양에 맞지 않으면 ValueError.

    값은 SQL 글로 감싸 넣어서 따옴표나 SQL로 읽힐 글자가 들어 있어도 값으로만 들어간다.
    """
    picked = tree.get("columns")
    select = "*" if picked is None else ", ".join(_ident(c) for c in picked)
    if picked is not None and not picked:
        raise ValueError("볼 key가 비었어요. 전부 보려면 null로 둬요")
    sql = f"SELECT {select}\nFROM candidates"
    where: dict[str, Any] = tree.get("where") or {"op": "and", "items": []}
    if where["items"]:
        sql += f"\nWHERE {_group(where, root=True)}"
    order: list[dict[str, Any]] = tree.get("order") or []
    if order:
        sql += "\nORDER BY " + ", ".join(
            _ident(o["column"]) + (" DESC" if o.get("desc") else "") for o in order
        )
    return sql


def _group(group: dict[str, Any], root: bool = False) -> str:
    op = group.get("op")
    if op not in ("and", "or"):
        raise ValueError(f"묶음은 and나 or예요: {op}")
    items = group["items"]
    if not items:
        raise ValueError("빈 묶음이에요")
    joint = f"\n  {op.upper()} " if root else f" {op.upper()} "
    text = joint.join(_group(i) if "items" in i else _condition(i) for i in items)
    return text if root else f"({text})"


def _condition(cond: dict[str, Any]) -> str:
    column, op = _ident(cond["column"]), cond.get("op")
    if column == "used":
        return _state_sql(op, cond.get("value"))
    if op == "in":
        values = cond.get("value")
        if cond["column"] != "group" or not isinstance(values, list) or not values:
            raise ValueError(f"in은 group에 고른 값의 목록이에요: {values!r}")
        if not all(isinstance(v, str) for v in cast(list[Any], values)):
            raise ValueError(f"in의 값은 글이에요: {values!r}")
        return f"{column} IN ({', '.join(_literal(v) for v in cast(list[Any], values))})"
    if op in _FUNCS:
        no = "NOT " if op.startswith("not_") else ""
        if op.endswith("empty"):
            return f"{no}is_empty({column})"
        value = cond.get("value")
        values = cast(list[Any], value) if isinstance(value, list) else [value]
        if not values or not all(isinstance(v, str) for v in values):
            raise ValueError(f"{op}의 값은 글이에요: {value!r}")
        parts = [f"{no}has({column}, {_literal(v)})" for v in values]
        text = (" AND " if no else " OR ").join(parts)
        return f"({text})" if len(parts) > 1 else text
    if op in _LIKE:
        value = cond["value"]
        if not isinstance(value, str):
            raise ValueError(f"{op}의 값은 글이에요: {value!r}")
        escaped = value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = _literal(_LIKE[op].format(escaped))
        return f"{column} {'NOT ' if op == 'not_contains' else ''}LIKE {pattern} ESCAPE '\\'"
    if op in _COMPARE:
        value = cond["value"]
        if op == "!=" and isinstance(value, bool):  # 판정 없는 것(NULL)도 "거짓이 아니다"에 든다
            return f"{column} IS NOT {_literal(value)}"
        return f"{column} {op} {_literal(value)}"
    raise ValueError(f"모르는 조건이에요: {op}")


def _state_sql(op: Any, value: Any) -> str:
    if op == "in" and isinstance(value, list) and value:
        parts = [_state_sql("=", v) for v in cast(list[Any], value)]
        return f"({' OR '.join(parts)})" if len(parts) > 1 else parts[0]
    if op not in ("=", "!=") or value not in _STATES:
        raise ValueError(f"상태는 open, used, dropped예요: {op} {value!r}")
    no = "NOT " if op == "!=" else ""
    if value == "open":
        return f"used IS {no}NULL"
    literal = _literal(value == "used")
    return f"used IS NOT {literal}" if no else f"used = {literal}"


def _ident(name: Any) -> str:
    if not isinstance(name, str) or not name:
        raise ValueError(f"열 이름은 글이에요: {name!r}")
    # 그대로 써도 되는 이름은 감싸지 않는다(end와 group은 SQL의 낱말)
    if name in _KINDS and name not in ("end", "group"):
        return name
    return '"' + name.replace('"', '""') + '"'


def _literal(value: Any) -> str:
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, int | float):
        if not math.isfinite(value):
            raise ValueError(f"셀 수 없는 숫자예요: {value}")
        return repr(value)
    if isinstance(value, str):
        return "'" + value.replace("'", "''") + "'"
    raise ValueError(f"값으로 쓸 수 없어요: {value!r}")


# SQL에서 나무로


class _CodeOnly(Exception):
    """화면이 쓰지 않는 모양의 SQL."""


def from_sql(sql: str) -> dict[str, Any] | None:
    """filter의 SQL을 조건의 나무로 되돌린다. 화면이 쓰지 않는 모양(다른 표와 묶기, 셈해서 만든 열, 모르는 함수,
    틀린 SQL)이면 None: "코드로만 고치는 filter"다. 틀렸는지는 돌릴 때 알린다.
    """
    try:
        return _Parser(sql).select()
    except _CodeOnly:
        return None


class _Parser:
    def __init__(self, sql: str) -> None:
        text = sql.strip().removesuffix(";")
        self.tokens: list[tuple[str, str]] = []
        at = 0
        while (m := _TOKEN.match(text, at)) and m.end() > at:
            kind = m.lastgroup or ""
            self.tokens.append((kind, m.group(kind)))
            at = m.end()
        if text[at:].strip():
            raise _CodeOnly
        self.at = 0

    def peek(self, ahead: int = 0) -> tuple[str, str]:
        at = self.at + ahead
        return self.tokens[at] if at < len(self.tokens) else ("end", "")

    def take(self) -> tuple[str, str]:
        token = self.peek()
        if token[0] == "end":
            raise _CodeOnly
        self.at += 1
        return token

    def word(self, *words: str) -> str | None:
        """다음이 그 낱말(대소문자 가리지 않음)이면 먹고 돌려준다."""
        kind, text = self.peek()
        if kind == "word" and text.upper() in words:
            self.at += 1
            return text.upper()
        return None

    def expect(self, kind: str, text: str) -> None:
        got = self.take()
        if got[0] != kind or (got[1].upper() if kind == "word" else got[1]) != text:
            raise _CodeOnly

    def select(self) -> dict[str, Any]:
        self.expect("word", "SELECT")
        picked: list[str] | None = None
        if self.peek() == ("op", "*"):
            self.at += 1
        else:
            picked = [self.column()]
            while self.peek() == ("op", ","):
                self.at += 1
                picked.append(self.column())
        self.expect("word", "FROM")
        if self.take() != ("word", "candidates"):
            raise _CodeOnly
        where: dict[str, Any] = {"op": "and", "items": []}
        if self.word("WHERE"):
            where = self.expr()
        order: list[dict[str, Any]] = []
        if self.word("ORDER"):
            self.expect("word", "BY")
            while True:
                column = self.column()
                order.append({"column": column, "desc": self.word("ASC", "DESC") == "DESC"})
                if self.peek() != ("op", ","):
                    break
                self.at += 1
        if self.peek()[0] != "end":
            raise _CodeOnly
        return {"where": where, "order": order, "columns": picked}

    def column(self) -> str:
        kind, text = self.take()
        if kind == "ident" and len(text) > 2:
            return text[1:-1].replace('""', '"')
        if kind == "word" and text.upper() not in _KEYWORDS and self.peek() != ("op", "("):
            return text
        raise _CodeOnly

    def expr(self) -> dict[str, Any]:
        items = [self.term()]
        op: str | None = None
        while joined := self.word("AND", "OR"):
            if op not in (None, joined):  # 괄호 없이 AND와 OR을 섞은 것은 화면이 쓰지 않는다
                raise _CodeOnly
            op = joined
            items.append(self.term())
        return {"op": (op or "AND").lower(), "items": items}

    def term(self) -> dict[str, Any]:
        got = self.one()
        return _state(got) if got.get("column") == "used" else got

    def one(self) -> dict[str, Any]:
        if self.peek() == ("op", "("):
            self.at += 1
            group = self.expr()
            self.expect("op", ")")
            return _several(group)
        negated = self.word("NOT") is not None
        kind, text = self.peek()
        if kind == "word" and self.peek(1) == ("op", "("):
            return self.function(text, negated)
        if negated:
            raise _CodeOnly
        column = self.column()
        if self.word("IS"):
            is_not = self.word("NOT") is not None
            if self.word("NULL"):
                # 글·여러 값 열의 IS NULL은 없는 값만 잡는다. 화면이 쓰는 is_empty와 뜻이 달라 화면이 못 읽는다
                if _KINDS.get(column.split(".")[0]) in (TEXT, LIST):
                    raise _CodeOnly
                return {"column": column, "op": "not_empty" if is_not else "empty"}
            got = _compare(column, "!=" if is_not else "=", self.literal())
            if not isinstance(
                got["value"], bool
            ):  # 참·거짓 밖의 IS는 !=와 뜻이 달라 화면이 쓰지 않는다
                raise _CodeOnly
            return got
        if self.word("IN"):
            return self.among(column)
        not_like = self.word("NOT") is not None
        if self.word("LIKE"):
            return self.like(column, not_like)
        if not_like:
            raise _CodeOnly
        kind, op = self.take()
        if kind != "op" or op not in (*_COMPARE, "<>"):
            raise _CodeOnly
        got = _compare(column, "!=" if op == "<>" else op, self.literal())
        if (
            got["op"] == "!="
            and _KINDS.get(column.split(".")[0]) in (BOOL, STATE)
            and isinstance(got["value"], bool)
        ):
            # 참·거짓 열의 값은 1, 0, NULL뿐이라 "!= 0"은 "이다 참"이다(판정 없는 것을 뺀다, docs/filter.md)
            return {"column": column, "op": "=", "value": not got["value"]}
        return got

    def function(self, name: str, negated: bool) -> dict[str, Any]:
        self.at += 2  # 이름과 (
        prefix = "not_" if negated else ""
        if name == "has":
            column = self.column()
            self.expect("op", ",")
            kind, text = self.take()
            if kind != "string":
                raise _CodeOnly
            self.expect("op", ")")
            return {"column": column, "op": prefix + "has", "value": _unquote(text)}
        if name == "is_empty":
            column = self.column()
            self.expect("op", ")")
            return {"column": column, "op": prefix + "empty"}
        raise _CodeOnly

    def among(self, column: str) -> dict[str, Any]:
        if column != "group":  # 화면의 "다음 중 하나"는 group과 상태뿐이다
            raise _CodeOnly
        self.expect("op", "(")
        values: list[str] = []
        while True:
            kind, text = self.take()
            if kind != "string":
                raise _CodeOnly
            values.append(_unquote(text))
            if self.peek() != ("op", ","):
                break
            self.at += 1
        self.expect("op", ")")
        return {"column": column, "op": "in", "value": values}

    def literal(self) -> Any:
        kind, text = self.take()
        if kind == "string":
            return _unquote(text)
        if kind == "number":
            return float(text) if any(c in text for c in ".eE") else int(text)
        if kind == "word" and text.upper() in ("TRUE", "FALSE"):
            return text.upper() == "TRUE"
        raise _CodeOnly

    def like(self, column: str, negated: bool) -> dict[str, Any]:
        kind, text = self.take()
        if kind != "string":
            raise _CodeOnly
        pattern = _unquote(text)
        escape = False
        if self.word("ESCAPE"):
            kind, text = self.take()
            if (kind, text) != ("string", "'\\'"):
                raise _CodeOnly
            escape = True
        chars: list[tuple[str, bool]] = []  # (글자, 글자 그대로인지)
        i = 0
        while i < len(pattern):
            if escape and pattern[i] == "\\":
                if i + 1 == len(pattern):
                    raise _CodeOnly
                chars.append((pattern[i + 1], True))
                i += 2
            else:
                chars.append((pattern[i], False))
                i += 1
        lead, trail = chars[:1] == [("%", False)], chars[-1:] == [("%", False)]
        if lead and trail and len(chars) >= 2:
            op, body = "contains", chars[1:-1]
        elif trail:
            op, body = "starts", chars[:-1]
        elif lead:
            op, body = "ends", chars[1:]
        else:
            raise _CodeOnly
        if any(c in "%_" and not plain for c, plain in body):
            raise _CodeOnly
        if negated:
            if op != "contains":
                raise _CodeOnly
            op = "not_contains"
        return {"column": column, "op": op, "value": "".join(c for c, _ in body)}


def _several(group: dict[str, Any]) -> dict[str, Any]:
    """같은 열의 has를 OR로(NOT has를 AND로), 상태의 "="를 OR로 묶은 것은 값이 여럿인 조건 하나다."""
    items: list[dict[str, Any]] = group["items"]
    states = all(i.get("column") == "used" and i.get("op") == "=" for i in items)
    if len(items) > 1 and group["op"] == "or" and states:
        return {"column": "used", "op": "in", "value": [i["value"] for i in items]}
    op = "has" if group["op"] == "or" else "not_has"
    same = all(
        i.get("op") == op and i.get("column") == items[0]["column"] and isinstance(i["value"], str)
        for i in items
    )
    if len(items) < 2 or not same:
        return group
    return {"column": items[0]["column"], "op": op, "value": [i["value"] for i in items]}


def _state(cond: dict[str, Any]) -> dict[str, Any]:
    """used의 조건을 상태의 조건으로. "in"은 이미 상태다."""
    op, value = cond["op"], cond.get("value")
    if op == "in":
        return cond
    if op in ("empty", "not_empty"):
        return {"column": "used", "op": "=" if op == "empty" else "!=", "value": "open"}
    if op in ("=", "!=") and isinstance(value, bool):
        return {"column": "used", "op": op, "value": "used" if value else "dropped"}
    raise _CodeOnly


def _compare(column: str, op: str, value: Any) -> dict[str, Any]:
    if (
        _KINDS.get(column.split(".")[0]) in (BOOL, STATE)
        and value in (0, 1)
        and not isinstance(value, float)
    ):
        value = bool(value)
    return {"column": column, "op": op, "value": value}


def _unquote(text: str) -> str:
    return text[1:-1].replace("''", "'")
