# filter 쓰는 법과 결과의 모양

filter는 editor가 raw에서 원하는 것만 받으려고 적어 두는 SQL SELECT 문 하나다(ADR-0020, ADR-0021). 어떤 candidate를 받을지는 `WHERE`, 어떤 key를 받을지는 `SELECT` 뒤의 이름, 순서는 `ORDER BY`다. runtime이 filter와 raw를 보고 결과 JSON을 쓴다. 모델을 부르지 않아 몇 번을 돌려도 돈이 들지 않고 같은 raw에서 같은 결과가 나온다.

이 문서가 filter의 열 이름, 함수, 결과 모양의 맞는 글이다. 바뀌면 `CONTRACT_VERSION`을 올린다(아래 "약속").

## 저장하고 돌리기

- filter 하나는 작업 폴더의 `filters/<이름>.sql`이다(`docs/workspace.md`). source나 streamer에 묶이지 않아서 이름으로 어느 source에든 돌린다. 남이 준 filter는 이 폴더에 파일을 넣으면 그대로 돈다.
- 이름은 파일 이름이 되므로 `/`, `\`, `..`를 받지 않는다. 같은 이름으로 저장하면 덮어쓴다.
- 결과는 source 폴더의 `filtered/<filter 이름>.json`이다. 부를 때마다 통째로 다시 쓰고, 2칸 들여써서 쓴다. 직접 고친 결과는 지키지 않는다.
- 돌릴 때 runtime이 raw(`raw.json`)부터 다시 만든다. candidate를 고치거나 씀·뺌을 남긴 뒤 raw를 따로 만들지 않아도 결과가 따라 바뀐다.
- 읽기만 된다. 고치는 SQL(`INSERT`, `UPDATE`, `DELETE`, `DROP`, `CREATE`, `ATTACH`, `PRAGMA` 등)은 거절하고, 남이 준 filter를 돌려도 작업 폴더가 바뀌지 않는다. 5초 안에 끝나지 않으면 끊는다. 없는 열이나 잘못된 SQL은 무엇이 틀렸는지 SQLite의 말 그대로 알려 준다(예: `SQL 오류: no such column: nope`). 없어진 열을 부르면 대신 쓸 것을 알려 준다(아래 "없어진 열").

| 하는 일 | runtime(`konuri.runtime.Runtime`) | MCP 도구 |
|---|---|---|
| 저장하기 | `write_filter(name, sql)` | `write_filter` |
| 읽기 | `read_filter(name)` | `read_filter` |
| 목록 보기 | `list_filters()` | `list_filters` |
| 이름 바꾸기 | `rename_filter(name, new)`: 다른 filter의 이름이면 거절한다. 이미 쓴 결과 파일은 옮기지 않는다 | 없음 |
| 돌려 결과 파일 쓰기 | `run_filter(source_id, name)`: 결과 파일의 자리와 개수(`path`, `candidates`, `total`)만 돌려준다 | `run_filter` |
| 저장하지 않고 돌려 보기 | `filter_candidates(source_id, sql)`: 파일을 쓰지 않고 걸러진 candidate(`candidates`)와 전체 수(`total`)를 돌려준다. `preview_filter(source_id, name, sql)`: 결과 파일이 될 글을 그대로 돌려준다. 웹이 쓴다 | 없음 |

agent에게 말로 하면("하이라이트만, 시각이랑 인용만") agent가 SQL로 적어 저장하고 돌린다.

## 표

| 표 | 무엇 |
|---|---|
| `candidates` | raw의 candidate 하나에 한 줄. 아래 "candidates의 열" |
| `transcript`, `chat`, `measures` | 그 source의 materials. `query` 도구와 같은 표다: `transcript`(`number`, `start`, `end`, `text`, `speaker`, `uncertain`), `chat`(`time`, `author`, `text`, `amount`), `measures`(30초 창마다 잰 숫자, `docs/workspace.md`의 "잰 숫자"). chat이 없는 source는 `chat`이 빈 표이고, 잰 숫자 파일이 없으면 `measures` 표가 없다 |

시각은 모두 source 처음부터 센 초다. chat은 scene보다 늦어서 runtime은 chat 시각에서 25초 당긴 것을 scene 시각으로 본다(`docs/raw.md`).

## candidates의 열

열 이름은 raw의 candidate key 이름이다(`docs/raw.md`의 "candidate"). 뜻도 raw와 같다.

### 값이 하나인 열

| 열 | 값 |
|---|---|
| `name`, `title`, `group`, `link`, `quote`, `node`, `file` | 글. 없으면 `NULL`. `group`은 SQL의 낱말이라 `"group"`으로 감싼다 |
| `number` | candidate의 number(`#2.3`의 3). 아직 다 찾지 않은 source면 `NULL`. `CONTRACT_VERSION` 10부터 있다. `transcript` 표에도 `number`(줄 번호)가 있으니, 두 표를 묶을 때는 `candidates.number`, `transcript.number`로 적는다 |
| `start`, `end` | 초. `end`는 SQL의 낱말이라 `"end"`로 감싼다 |
| `used` | editor의 판정: 1 씀, 0 뺌, `NULL` 판정 없음 |
| `highlight`, `unknown` | 1이나 0. `highlight`는 넣을지 망설인 candidate면 0이다(ADR-0025). 조건을 적지 않으면 망설인 것도 같이 나온다 |

### 안에 값이 든 열

점으로 이은 이름의 열로 닿는다. 이름에 점이나 띄어쓰기가 있으니 늘 큰따옴표로 감싼다(`"sections.무슨 일"`). 감싸지 않으면 SQLite가 다른 표의 열로 읽는다.

| 열 | 안의 이름 | 값 |
|---|---|---|
| `"measures.<이름>"` | `chatters`, `chat_surge`, `donations`, `donation_amount`, `loudness`, `loudness_surge` | 숫자. 잴 수 없었으면 `NULL` |
| `"sections.<칸>"` | candidate 템플릿의 칸(기본: 무슨 일, 왜 재미있나, 근거, 앞뒤) | 글. 없는 칸은 빈 글 |
| `"lines.first"`, `"lines.last"` | transcript 줄 범위 | 줄 번호 |

candidate 템플릿의 칸을 editor가 바꾸면 열도 따라 바뀐다. 없는 열을 부르면 `no such column`으로 알려 준다.

`measures`, `sections`, `lines`를 그대로 고르면 raw처럼 묶음 하나가 들어간다.

### 여러 값이 든 열

`people`, `memory`, `candidate_links`는 목록이다(`transcript`, `windows`, `chat`의 줄 번호 범위 목록도 같다). 아래 함수로 묻는다.

| 함수 | 뜻 |
|---|---|
| `has(people, '별이')` | 목록에 그 값이 있으면 1 |
| `is_empty(people)` | 비었으면 1. 빈 목록뿐 아니라 `NULL`, 빈 글, 빈 묶음에도 쓴다(`is_empty(quote)`, `is_empty("group")`) |
| `json_array_length(people)` | 목록의 개수(SQLite 기본 함수) |

`people`이 비었으면 "적지 않았다"이고 아무도 안 나오는 것과 짐작하지 못한 것을 가르지 않는다. 나오는 사람이 칸이 없던 옛 candidate도 빈 목록이다. 넣을지 뺄지는 `is_empty(people)`로 정한다.

### 함수

SQLite 기본 함수(`count`, `sum`, `avg`, `min`, `max`, `abs`, `round`, `instr`, `substr`, `lower`, `ifnull`, `json_*` 등)와 `has`, `is_empty`, `median`(중앙값, 집계와 움직이는 창)을 쓴다.

`max(a, b)`처럼 값을 여럿 받는 `max`와 `min`은 하나라도 `NULL`이면 `NULL`이다.

### 없어진 열

점수와 tag를 빼면서(ADR-0025) `CONTRACT_VERSION` 9에서 없어졌다. 이 열을 부르는 filter는 0개를 내지 않고 멈추며, 없어진 열과 대신 쓸 것을 알려 준다. 저장해 둔 filter 파일은 runtime이 고치거나 지우지 않으니 editor나 agent가 고친다.

| 없어진 열 | 대신 쓸 것 |
|---|---|
| `tags` | `"group"`, `title`, `"sections.무슨 일"`의 글: `"group" LIKE '%벌칙%' OR title LIKE '%벌칙%' OR "sections.무슨 일" LIKE '%벌칙%'` |
| `scores`, `categories` | 따로 잘라도 될 것만 보려면 `highlight = 1`, 비슷한 것끼리 보려면 `"group"` |
| `no_match` | 까닭을 모르는 것은 `unknown = 1` |
| `rank` | 나온 순서는 `start`, 반응이 큰 순서는 `"measures.chat_surge" DESC` |

이제 못 하는 것:

- 여러 source를 같은 낱말로 정확히 거르기. `group`의 이름은 source마다 새로 지으므로 `"group" = '벌칙 받기'`는 다른 source에 맞지 않는다. 글에서 찾는 `LIKE`는 적힌 말이 다르면 놓친다.
- 재미의 큰 갈래(웃김, 사건, 케미, 이야기)로 거르기.
- 얼마나 재미있는지로 거르거나 줄 세우기. 잰 숫자는 반응의 크기일 뿐이다. 읽고 판단해야 하는 것은 agent에게 말로 시킨다.

## 조건 쓰는 법

Notion의 필터에 있는 조건을 다 쓴다. 날짜 조건은 없다(시각은 초라서 숫자 조건이다).

| 종류 | 조건 | SQL |
|---|---|---|
| 글 | 같다 | `name = '첫 벌칙'` |
| | 같지 않다 | `name != '첫 벌칙'` |
| | 들어 있다 | `quote LIKE '%벌칙%'` |
| | 들어 있지 않다 | `quote NOT LIKE '%벌칙%'` |
| | 시작한다 | `name LIKE '첫%'` |
| | 끝난다 | `name LIKE '%벌칙'` |
| 숫자 | 같다, 같지 않다 | `"measures.donations" = 0`, `"measures.donations" != 0` |
| | 크다, 작다 | `start > 600`, `start < 600` |
| | 크거나 같다, 작거나 같다 | `"measures.chat_surge" >= 2`, `"end" - start <= 60` |
| 참·거짓 | 참, 거짓 | `highlight = 1`, `highlight = 0` |
| | 판정 | `used = 1`(씀), `used = 0`(뺌), `used IS NULL`(판정 없음), `used IS NOT 0`(뺀 것만 빼기). 웹에서는 상태(open은 `used IS NULL`, used는 `used = TRUE`, dropped는 `used = FALSE`)이고 "같지 않음"은 `IS NOT`이라 판정 없는 것을 남긴다 |
| 다음 중 하나 | group, 상태 | `"group" IN ('벌칙 받기', '노래 자랑')`, `(used IS NULL OR used = TRUE)` |
| 여러 값 | 들어 있다 | `has(people, '별이')` |
| | 들어 있지 않다 | `NOT has(people, '별이')` |
| 모두 | 비어 있다 | `is_empty(people)`, `used IS NULL` |
| | 비어 있지 않다 | `NOT is_empty(people)`, `used IS NOT NULL` |
| 묶음 | 그리고, 또는 | `a AND b`, `a OR b`. 괄호로 겹쳐 쓴다: `(a AND b) OR (c AND (d OR e))` |
| 정렬 | 여러 열로 | `ORDER BY highlight DESC, "measures.chat_surge" DESC, start` |

- `LIKE`는 영어 대소문자를 가리지 않고 `%`와 `_`를 아무 글자로 읽는다. 글자 그대로 찾으려면 `instr(quote, '50%') > 0`을 쓴다.
- 빈 값(`NULL`)은 `=`, `>`로 견주면 참도 거짓도 아니라 걸러진다. `used != 0`은 판정 없는 candidate도 뺀다. 남기려면 `used IS NOT 0`을 쓴다.
- 웹의 조건은 숫자·참·거짓 열의 `IS NULL`과 `IS NOT NULL`을 "비어 있다"와 "비어 있지 않다"로 읽는다(`used`는 상태 open과 "open이 아님"이다). 다시 저장하면 `is_empty(highlight)`처럼 적히는데, 숫자·참·거짓 열에는 빈 글이 없어서 뜻이 같다. 글·여러 값 열(`quote`, `people`)의 `IS NULL`은 없는 값만 잡고 `is_empty`는 빈 글과 빈 목록도 잡으니 뜻이 다르다. 웹은 `IS NULL`을 읽지 않는다("코드로만", `is_empty(quote)`를 쓴다).
- `title`과 `group`은 다 찾은 뒤에 붙는다. 제목이 없으면 이름으로 받으려면 `ifnull(title, name) AS label`처럼 쓴다.

## 결과의 모양

`filtered/<filter 이름>.json`의 맨 위:

| 열 | 뜻 |
|---|---|
| `version` | 결과의 판(`CONTRACT_VERSION`, 지금 11) |
| `made_at` | 만든 시각(UTC, ISO 8601) |
| `source` | source의 정보. raw의 `source` 그대로(`docs/raw.md`의 "source") |
| `filter` | 쓴 filter: `name`(이름), `sql`(파일 그대로의 SQL) |
| `counts` | `kept`(남은 candidate 수), `total`(전체 candidate 수) |
| `candidates` | 걸러진 candidate 목록. SELECT가 고른 열만, SELECT가 정한 순서로 |

candidate 하나는 SELECT의 열마다 key 하나다.

- raw의 key와 이름이 같은 열은 raw의 값 그대로다. 목록은 목록, 묶음은 묶음, `used`·`highlight`·`unknown`은 `true`·`false`, 없는 값은 `null`이다. raw를 읽는 코드로 결과도 읽는다.
- 점으로 이은 열은 raw처럼 안쪽에 들어간다: `"measures.chatters"`를 고르면 `"measures": {"chatters": 41}`. 묶음을 통째로도 골랐으면 통째의 값이 들어간다.
- 셈해서 만든 열은 붙인 이름 그대로 들어간다: `"end" - start AS length`는 `"length"`. 이름을 붙이지 않으면 SQL 글이 이름이 된다.
- `SELECT *`는 raw의 candidate key 전부(와 점으로 이은 열)를 고른다.
- 방송의 흐름, memory, 가리키는 파일(`files`)은 넣지 않는다. 같은 source 폴더의 `raw.json`에 있다. candidate의 `file`, `transcript`, `windows`, `chat`처럼 결과에 든 경로와 줄 번호 범위는 raw처럼 source 폴더에서 센다.
- candidate가 아닌 줄을 고르는 SQL(`SELECT count(*) FROM candidates`)도 돈다. 그때 `candidates`에는 그 줄이 들어가고 `kept`는 줄 수다.

```json
{
  "version": 10,
  "made_at": "2026-12-21T09:00:00+00:00",
  "source": {"id": "0123456789abcdef", "number": 2, "kind": "url", "location": "https://...", "streamer": "...", "duration": 19207.0},
  "filter": {"name": "노래", "sql": "SELECT name, start, \"end\", link, quote FROM candidates WHERE \"group\" LIKE '%노래%' ORDER BY start\n"},
  "counts": {"kept": 2, "total": 99},
  "candidates": [
    {"name": "가짜 scene 1", "start": 812.4, "end": 905.0, "link": "https://...?t=812", "quote": "가짜 인용"},
    {"name": "가짜 scene 2", "start": 2410.0, "end": 2533.5, "link": "https://...?t=2410", "quote": "가짜 인용"}
  ]
}
```

(`source`는 줄였다. 실제로는 raw의 `source` 열이 다 들어 있다.)

## 예시 filter

konuri는 filter를 미리 넣어 두지 않는다. 아래를 `filters/<이름>.sql`로 저장하거나 agent에게 말로 한다.

highlight이고 나오는 사람이 적혀 있고 빼지 않은 것, 시각과 인용만, 시간순:

```sql
SELECT name, start, "end", link, quote, people
FROM candidates
WHERE highlight = 1 AND used IS NOT 0 AND NOT is_empty(people)
ORDER BY start
```

벌칙이 나오는 것, group끼리 모아 시간순:

```sql
SELECT name, title, "group", start, "end", link
FROM candidates
WHERE "group" LIKE '%벌칙%' OR title LIKE '%벌칙%' OR "sections.무슨 일" LIKE '%벌칙%'
ORDER BY "group", start
```

60초 넘는 것 가운데 구간에 chat이 많은 순(화면의 조건으로는 안 되고 SQL로만 쓰는 것):

```sql
SELECT c.name, c.start, c."end", c."end" - c.start AS length,
       (SELECT count(*) FROM chat WHERE time - 25 BETWEEN c.start AND c."end") AS chat_count
FROM candidates c
WHERE c."end" - c.start > 60
ORDER BY chat_count DESC
```

## 약속

filter 파일(`filters/<이름>.sql`)의 자리, 결과 파일(`filtered/<이름>.json`)의 자리와 모양, `candidates` 표의 열 이름, 함수 `has`와 `is_empty`는 받는 쪽과의 약속(`CONTRACT_VERSION`)이다. raw의 candidate key 이름이 바뀌면 저장해 둔 filter가 깨지므로 같이 숫자를 올린다. `transcript`, `chat`, `measures` 표는 `query` 도구와 같은 것이다.
