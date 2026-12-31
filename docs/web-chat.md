# 웹의 채팅: 주소와 값

`konuri web`의 채팅([PRD 0008](prd/0008-handle-candidates-in-the-web.md)의 "채팅")이 쓰는 주소와 값이다. 화면(`index.html`)만 쓰고, 받는 쪽과의 약속이 아니다. 코드는 `src/konuri/web/chat.py`(대화), `claude.py`(찾기와 같이 쓰는, Claude Code를 띄우고 끄는 것), `src/konuri/mcp/chat.py`(채팅의 도구와 글)다.

## 주소

POST는 [찾기](web-find.md)와 같이 `application/json`만 받는다.

| 주소 | 보내는 것 | 받는 것 |
|---|---|---|
| GET `/api/chats?source=` | | `{chats, models, efforts, first}`. `chats`는 그 source의 대화 `{id, name, at, running}`, 최근 것부터. 나머지는 고를 수 있는 model과 effort, 처음 값 |
| GET `/api/chat?id=&v=` | | 대화 하나. `v`가 지금과 같으면 달라질 때까지 20초쯤 기다렸다 답한다 |
| POST `/api/chat/send` | `{id?, source, text, model, effort, candidate?, filter?}` | 대화 하나. 띄우고 바로 돌아온다. `id`가 없으면 새 대화다. `candidate`(number)와 `filter`(SQL)는 editor가 보고 있는 것 |
| POST `/api/chat/stop` | `{id}` | 대화 하나. 자식까지 다 꺼진 뒤에 돌아온다 |

- `text`는 2만 자까지다. `model`과 `effort`는 목록에 있는 것만 받는다.
- 지금 할 수 없으면 409와 `{error, code}`다. `code`: `busy`(이 대화의 답이 나오는 중), `missing`, `logged_out`, `not_running`, `closed`. 대화가 다르면 답이 같이 나올 수 있고, 찾는 중에도 된다.

## 대화 하나

`{id, source, name, model, effort, messages, v}`. `name`은 처음 한 말이다. `v`는 달라진 것을 아는 표시이고 파일에는 없다.

- editor의 말: `{by: "editor", text, at}`
- 답: `{by: "agent", text, at, state, filters}`. `state`는 `running`, `done`, `stopped`. `filters`는 답이 연 filter `{source, sql}`(source는 number)이고, 탭을 열고 저장하는 것은 화면이 한다.
- `stopped`면 `reason`(`user`, `closed`, `limit`, `failed`)과, 있으면 `error`, `resets_at`이 더 있다. 뜻은 찾기와 같다.

## 띄우는 법

- editor가 말을 보냈을 때만 띄우고 답이 끝나면 꺼진다. `konuri web`이 꺼지거나 강제로 죽으면 같이 꺼진다(`guard.py`).
- Claude Code의 대화 저장을 끄고, 지난 말을 표준 입력으로 다시 넘긴다. 화면에서 온 글은 명령 인자에 넣지 않는다. 글의 `@`는 파일을 끌어오지 않게 `＠`로 바꾼다.
- 도구는 `list_sources`, `list_candidates`, `read_candidate`, `query`, `read_flow`, `show_filter` 여섯뿐이고 모두 읽기만 한다. Claude Code의 다른 도구는 주지 않는다. 찾는 절차의 서버(`mcp/server.py`)와 따로라서 그쪽 도구와 글은 그대로다.
- 도구의 결과는 2만 자에서 자른다. 5만 자가 넘으면 Claude Code가 작업 폴더 밖에 파일로 둔다.
