# 웹에서 시킨 찾기: 주소와 상태

`konuri web`이 깔린 Claude Code를 띄우는 찾기([ADR-0023](adr/0023-web-launches-the-editors-claude-code.md), [PRD 0005](prd/0005-stage-5-find-from-the-web.md))의 주소와 값이다. 화면(`index.html`)만 쓰고, 받는 쪽과의 약속이 아니다. 코드는 `src/konuri/web/find.py`(찾기)와 `guard.py`(같이 꺼지게 지키는 프로세스)다.

## 주소

POST는 `Content-Type: application/json`이어야 하고 보낼 것이 없어도 `{}`를 보낸다.

| 주소 | 보내는 것 | 받는 것 |
|---|---|---|
| POST `/api/ready` | `{}` | `{state, version}`. `state`: `missing`(Claude Code가 없거나 돌지 않는다), `logged_out`, `ready`. 1초쯤 걸리고 토큰을 쓰지 않는다 |
| POST `/api/look` | `{location}` | `{source, kind, location, title, duration, streamer}`. 넣을 수 없으면 400과 까닭(`error`) |
| POST `/api/pick` | `{}` | `{path}`. 맥의 파일 고르는 창에서 고를 때까지 기다린다. 취소하면 `path`가 `null` |
| POST `/api/find/start` | `{location, streamer?}` | 찾기 하나. 띄우고 바로 돌아온다 |
| POST `/api/find/resume` | `{source}` | 찾기 하나. MCP로 넣어 둔 source도 된다 |
| POST `/api/find/stop` | `{source}` | 찾기 하나. 자식까지 다 꺼진 뒤에 돌아온다(길면 5초쯤) |
| GET `/api/find?source=` | | 찾기 하나 |
| GET `/api/finds` | | 웹에서 시킨 찾기 전부(진행은 없다), 나중에 시작한 것부터 |
| POST `/api/number` | `{source}` | `{numbered}`. 다 찾은 source의 candidate에 number를 붙이고 raw를 다시 만든다. 찾는 중이거나 멈춘 source면 붙이지 않고 `false`다. raw가 없으면 400 |

- `location`은 `http(s)` 영상 주소이거나 있는 영상 파일의 전체 경로다. `streamer`는 50자 안쪽의 한 줄이고 비워도 된다.
- 지금 할 수 없으면 409와 `{error, code}`다. `code`: `busy`(다른 찾기가 돈다), `missing`, `logged_out`, `not_running`(멈출 것이 여기서 돌지 않는다), `unsupported`(맥이 아니라 파일 고르는 창이 없다).

## 찾기 하나

| 값 | 뜻 |
|---|---|
| `source`, `kind`, `location`, `title`, `duration` | 무엇을 찾나. MCP로 넣은 source를 이어서 찾으면 `title`과 `duration`은 `null` |
| `streamer`, `channel` | editor가 적은 streamer 이름과 플랫폼에서 알아낸 채널 이름. 없으면 `null` |
| `state` | `running`, `stopped`, `done` |
| `reason` | `stopped`일 때 까닭: `user`(직접 멈춤), `limit`(한도), `failed`(실패), `closed`(`konuri web`이 꺼짐). 아니면 `null` |
| `error` | `failed`일 때 까닭의 글. 아니면 `null` |
| `resets_at` | `limit`일 때 풀리는 때(유닉스 초). 모르면 `null` |
| `started_at`, `ended_at` | 이번에 시작하고 끝난 때(ISO 8601, UTC) |
| `stage` | `fetch`(영상 받기), `transcribe`(받아쓰기), `read`(읽고 고르기) |
| `fetched` | `fetch`일 때 지금까지 받은 크기(바이트). 전체 크기는 모른다. 파일 source이거나 아직 받은 것이 없으면 `null` |
| `transcribed` | 받아쓰기 진행 0~1. 시작 전이면 `null`. 이어서 찾은 직후에는 잠깐 0으로 보였다가 하던 자리로 돌아올 수 있다 |
| `pieces` | `{read, total}`: 다 읽은 piece와 전체. 받아쓰기가 끝나야 나온다(그 전에는 `null`) |
| `candidates` | 지금까지 쌓인 candidate 수. 받아쓰는 동안에도 늘어난다 |

- `done`은 끝값이 0이고, 마지막 `result`가 오류가 아니고, piece를 다 읽었을 때만이다.
- `pieces`가 다 찬 뒤에도 요약 나무, 견주기, memory 정리가 남아 몇 분 더 `running`이다.
- candidate가 바뀌면 3초 안에 `raw.json`을 다시 만든다. 화면은 `/api/raw`로 읽는다.
- `konuri web`이 강제로 죽었다 켜지면 돌던 찾기는 `stopped`, `closed`로 바뀐다. 저절로 다시 시작하지 않는다.

## 기록과 끝난 까닭

- `find/<source id>.jsonl`(Claude Code의 기록)과 `.err`(까닭의 글)는 띄울 때마다 뒤에 이어 쓴다. 이어서 찾아도 앞 구간의 줄을 지우지 않는다. 그래서 파일은 계속 커진다.
- 구간은 한 번 띄운 것이고, 구간을 가르는 것은 `session_id`다. 한 구간의 모든 줄(`init`, `result` 등)은 같은 `session_id`를 가지고, 따로 띄운 구간은 서로 다르다. `{"type": "system", "subtype": "init"}` 줄은 한 구간에도 여러 번 나온다(실제 기록 셋에서 2번, 3번, 12번 이상). 그래서 `init`으로 나누면 한 구간이 여럿으로 쪼개지니 `init`으로 나누지 않는다. 실제 기록 셋에서 확인했다.
- 끝난 까닭(`state`, `reason`, `error`)은 이번 구간의 줄만 본다: 마지막 `result`, 마지막 `rate_limit_event`, `.err`에서 이번 구간이 쓴 부분. 앞 구간의 한도나 오류가 이번 찾기의 `reason`이나 `error`가 되지 않는다.
- 정가는 `result` 줄의 `total_cost_usd`다. 한 구간에 `result`가 여러 번 나와도 `total_cost_usd`는 같은 누적값이라, 그 구간의 값은 마지막 `result`에서 읽는다. 전체 정가는 `session_id`마다 마지막 `result`의 `total_cost_usd`를 더해서 구한다.
- 한계: 끝까지 가지 못한 기록에는 `result`가 없었다(실제 기록 셋에서 두 개 확인). 그런 구간은 정가가 안 남는다. 그 구간의 값은 0이 아니라 모르는 값이다.
