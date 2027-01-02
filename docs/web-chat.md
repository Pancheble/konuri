# 웹의 채팅: 주소와 값

`konuri web`의 채팅([PRD 0008](prd/0008-handle-candidates-in-the-web.md)의 "채팅")이 쓰는 주소와 값이다. 화면(`index.html`)만 쓰고, 받는 쪽과의 약속이 아니다. 코드는 `src/konuri/web/chat.py`(대화), `claude.py`(찾기와 같이 쓰는, Claude Code를 띄우고 끄는 것), `src/konuri/mcp/chat.py`(채팅의 도구와 글), `src/konuri/runtime/changes.py`(바꾼 것을 적고 되돌리기)다.

## 주소

POST는 [찾기](web-find.md)와 같이 `application/json`만 받는다.

| 주소 | 보내는 것 | 받는 것 |
|---|---|---|
| GET `/api/chats` | | `{chats, folders, models, efforts, first}`. `chats`는 모든 대화 `{id, name, source나 page, at, running, pinned, folder}`, 최근 것부터. `folders`는 `{id, name}`이고 적힌 차례가 보이는 차례다. 나머지는 고를 수 있는 model과 effort, 처음 값 |
| GET `/api/chat?id=&v=` | | 대화 하나. `v`가 지금과 같으면 달라질 때까지 20초쯤 기다렸다 답한다 |
| POST `/api/chat/send` | `{id?, source나 page, text, model, effort, candidate?, filter?}` | 대화 하나. 띄우고 바로 돌아온다. `id`가 없으면 새 대화다. `candidate`(number)와 `filter`(SQL)는 editor가 보고 있는 것 |
| POST `/api/chat/stop` | `{id}` | 대화 하나. 자식까지 다 꺼진 뒤에 돌아온다 |
| POST `/api/chat/undo` | `{id, change}` | 대화 하나. `change`(바꾼 것의 id)를 되돌린 뒤에 돌아온다 |
| POST `/api/chat/edit` | `{id, name?, pinned?, folder?}` | `{id}`. 보낸 것만 바꾼다. `folder`는 폴더의 id나 `null` |
| POST `/api/chat/delete` | `{id}` | `{id}`. 답이 나오는 중이면 `busy` |
| POST `/api/chat/restore` | `{id}` | `{id}`. 지운 대화를 되돌린다 |
| POST `/api/chat/folders` | `{folders}` | `{folders}`. 폴더 목록을 통째로 바꾼다. `id`가 없는 것은 새 폴더 |

- `text`는 2만 자까지다. `model`과 `effort`는 목록에 있는 것만 받는다.
- 지금 할 수 없으면 409와 `{error, code}`다. `code`: `busy`(이 대화의 답이 나오는 중), `missing`, `logged_out`, `not_running`, `closed`, `changed`(그 뒤에 또 바뀌어서 되돌리지 않았다). 대화가 다르면 답이 같이 나올 수 있고, 찾는 중에도 된다.

## 대화 하나

`{id, source나 page, name, model, effort, messages, v}`. `page`는 page의 자리(`영상 하나/자막`)이고 웹에서 이름을 바꾸면 따라간다. `name`은 처음 한 말이다. `v`는 달라진 것을 아는 표시이고 파일에는 없다.

- editor의 말: `{by: "editor", text, at}`
- 답: `{by: "agent", text, at, state, filters, changes}`. `state`는 `running`, `done`, `stopped`. `filters`는 답이 연 filter `{source, sql}`(source는 number)이고, 탭을 열고 저장하는 것은 화면이 한다.
- `changes`는 그 답이 바꾼 것 `{id, text, page?, undone?, kept?}`이다. 대화의 파일이 아니라 옆의 `<대화 id>.changes.jsonl`에서 읽어 붙인다. `text`는 무엇을 바꿨는지 한 줄, `page`는 바꾼 page, `kept`는 되돌리면서 editor가 고쳐 둔 comment를 남겼다는 뜻이다. 답이 나오는 중에도 바꾸는 대로 늘어난다.
- `stopped`면 `reason`(`user`, `closed`, `limit`, `failed`)과, 있으면 `error`, `resets_at`이 더 있다. 뜻은 찾기와 같다.

## 지난 대화

- 어디서 했는지 가르고(여기서, 다른 곳에서) 이름과 source, page 이름으로 찾는 것은 화면이 한다. 대화 속 글은 찾지 않는다.
- 목록에 없는 source(ADR-0027)와 지운 page의 대화는 화면에서 숨긴다. 파일은 남고, page를 되돌리면 다시 보인다.
- 고정, 이름, 폴더는 대화 파일의 `pinned`, `name`, `folder`에 적는다. 폴더의 이름과 차례는 작업 폴더의 `chat_folders.json`이다. 폴더를 지우면 대화의 `folder`는 그대로 두고, 없는 폴더의 대화는 폴더 밖으로 본다.
- 지운 대화는 바꾼 기록(`changes`)과 함께 `chats/.trash/`로 옮긴다.
- 말을 보내기 전의 새 대화는 파일이 없어서 빈 대화가 쌓이지 않는다.

## 띄우는 법

- editor가 말을 보냈을 때만 띄우고 답이 끝나면 꺼진다. `konuri web`이 꺼지거나 강제로 죽으면 같이 꺼진다(`guard.py`).
- Claude Code의 대화 저장을 끄고, 지난 말을 표준 입력으로 다시 넘긴다. 화면에서 온 글은 명령 인자에 넣지 않는다. 글의 `@`는 파일을 끌어오지 않게 `＠`로 바꾼다.
- 읽는 도구는 `list_sources`, `list_candidates`, `read_candidate`, `query`, `read_flow`, `show_filter`, `list_pages`, `read_page`, 고치는 도구는 아래의 것뿐이다. Claude Code의 다른 도구와 지우는 도구는 주지 않는다. 찾는 절차의 서버(`mcp/__init__.py`)와 따로라서 그쪽 도구와 글은 그대로다.
- 지시로 읽을 것은 `<editor의 말>` 칸뿐이라고 안내 글에 적는다. 방송 제목이나 지난 답에 든 글이 그 칸인 척하지 못하게, 넘기는 글 속의 같은 표시는 `＜`로 바꾼다.
- 도구의 결과는 2만 자에서 자른다. 5만 자가 넘으면 Claude Code가 작업 폴더 밖에 파일로 둔다.

## 고치기와 되돌리기

| 도구 | 바꾸는 것 | 남기는 것 |
|---|---|---|
| `close_candidates` | 상태(`used`). 여럿을 한 번에 | 바뀐 기록(`by`는 agent). 까닭을 말했으면 comment |
| `raise_highlights` | 망설였다는 표시(`unsure`)를 지운다. 여럿을 한 번에 | comment |
| `edit_title` | `title` | 전과 뒤의 title을 적은 comment |
| `edit_text` | 본문의 칸 하나에서 적어 준 글만 | comment |
| `add_comment` | 없음. 정한 것과 까닭을 적는다 | comment |
| `add_to_page` | page의 끝에 더한다. 있던 글은 못 바꾼다 | 없음 |
| `edit_page` | page에서 적어 준 글만 | 없음 |
| `add_page` | 새 page | 없음 |

- 도구 한 번이 바꾼 것 하나이고, 되돌리기도 하나다. 바꾸기 전에 전의 것을 먼저 적어 두어서 도중에 멈춰도 되돌릴 수 있다.
- 되돌리기는 바꾼 칸(상태, title, 본문의 칸 하나, page의 글 전체)이 agent가 바꾼 그대로일 때만 한다. 다르면 아무것도 바꾸지 않고 알린다. 다른 칸을 고친 것은 막지 않고 그 글도 남는다. 여럿을 한 번에 바꿨으면 하나만 달라도 모두 그대로 둔다.
- 같이 남긴 comment는 되돌릴 때 지운다. editor가 고쳤으면 남긴다. 상태를 되돌린 것은 바뀐 기록에 editor가 한 것으로 남는다.
- 새로 만든 page를 되돌리면 `pages/.trash/`로 간다. 글을 고쳤거나 아래에 page를 뒀으면 되돌리지 않는다. 이름만 바꿨으면 글이 그대로인 page를 찾아 되돌린다.
- 답이 나오는 중에는 되돌릴 수 없다(`busy`). 되돌린 것을 다시 하는 단추는 없다. 다시 말하면 된다.
- 채팅에서 고친 본문은 editor가 직접 고친 글처럼 다룬다. 찾는 agent가 덮어쓰지 못한다.
