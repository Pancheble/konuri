# konuri

editor가 source에서 highlight를 찾도록 돕는 runtime과 MCP. 무엇을 만드는지는 `docs/prd/`, 말은 `GLOSSARY.md`에 있어요.

## Claude Code에 연결하기

runtime은 editor 컴퓨터에서 돌고, Claude Code가 MCP(stdio)로 띄워요. [uv](https://docs.astral.sh/uv/)가 있어야 해요.

```bash
claude mcp add --scope user konuri -- uvx --from git+https://github.com/Pancheble/konuri konuri --workspace ~/konuri
```

레포를 클론해 두었다면 그 폴더에서 바로 띄워도 돼요.

```bash
claude mcp add --scope user konuri -- uv run --directory /path/to/konuri konuri --workspace ~/konuri
```

연결한 뒤 Claude Code에서 raw 만드는 절차(MCP 프롬프트 `make_raw`)를 부르면 돼요. 2단계에서 `make_digest`가 `make_raw`로 바뀌었어요.

```text
/mcp__konuri__make_raw /path/to/video.mp4
```

agent가 source를 넣고, 그 streamer가 처음이면 지난 clip으로 memory를 채운 뒤, piece를 1번부터 끝까지 읽으며 piece마다 memory, candidate, 요약 마디를 써요. 다 읽으면 candidate를 둘씩 견줘 순서를 정하고, runtime이 찾은 것을 빠짐없이 닿게 하는 raw(source마다 JSON 파일 하나, `raw.json`, 모양은 `docs/raw.md`)를 만들어요. raw는 source 폴더의 transcript, chat, 캡처, 소리를 베끼지 않고 가리키니, 넘길 때는 source 폴더를 통째로 넘겨요. raw는 사람이 읽는 문서가 아니에요. 원하는 것만 받으려면 filter를 걸어요(아래). 1단계의 정리 파일(`digest.md`)은 더 만들지 않아요. 읽다가 세션이 끊겨도 "이어서 해 줘"라고 하면 읽던 piece부터 이어 가요. 그다음은 말로 이어 가요: "뭐 더 없어?", "이 scene 앞뒤에 뭐라고 했어?", "후원 리액션 웃긴 데 찾아 줘", "벌칙 순으로 줄 세워 줘", "이건 빼 줘". 프롬프트를 못 부르는 agent도 같은 절차를 서버 안내로 받으니, "이 영상으로 raw 만들어 줘: /path/to/video.mp4"라고 말해도 돼요.

### filter로 원하는 것만 받기

agent에게 말하면("케미 2점 이상만, 시각이랑 인용만") agent가 그것을 filter로 저장하고 돌려요. 결과는 source 폴더의 `filtered/<filter 이름>.json`이에요. filter는 작업 폴더의 `filters/<이름>.sql`에 있는 SQL SELECT 문 하나라, 직접 써도 되고 파일을 복사해 남에게 줘도 돼요. 이름으로 다른 source에도 그대로 써요. 돌릴 때마다 raw부터 다시 만드니 candidate를 고친 뒤에 raw를 따로 만들 필요가 없고, 모델을 부르지 않아 돈이 들지 않아요. 쓸 수 있는 열과 함수, 결과의 모양, 예시는 `docs/filter.md`에 있어요.

```sql
SELECT name, start, "end", link, quote, people
FROM candidates
WHERE "categories.케미" >= 2 AND used IS NOT 0 AND NOT is_empty(people)
ORDER BY start
```

| 옵션 | 기본값 | 하는 일 |
|---|---|---|
| `--workspace` | `~/konuri` | 작업 폴더. materials가 여기에 파일로 남아요(`docs/workspace.md`) |
| `--piece-tokens` | `8000` | piece 하나에 넣는 transcript 토큰 수(글자 수로 어림) |
| `--popular-clips`, `--recent-clips` | `50`, `50` | streamer memory가 비어 있을 때 받는 지난 clip 수(인기순, 최근순) |
| `--engine` | 기계에 맞춰 | transcript 엔진. 애플 실리콘 맥은 `mlx-whisper`, 그 밖은 `faster-whisper` |
| `--model` | Whisper large-v3-turbo | transcript 모델 |
| `--speakers` | 꺼짐 | 화자 분리(pyannote community-1). `konuri[speakers]`로 깔고 Hugging Face에서 약관에 동의한 뒤 로그인해야 해요. 모델을 못 받으면 화자 없이 받아쓰고 작업 상태에 알려 줘요 |
| `--hints` | 꺼짐 | streamer memory의 고유명사(`term`, `person` 문서 이름)를 transcript에 힌트로 줘요. 재 보니 없는 말을 지어내서 기본은 꺼 뒀어요(ADR-0008) |

- 처음 받아쓸 때 transcript 모델을 내려받아요(약 1.6GB).
- transcript는 말이 있는 곳만 30초씩 묶어 돌리고, 끊기면 하던 덩어리부터 이어서 돌아요. 맥에서 5시간 source에 약 30분, RAM 약 3.5GB가 들어요(`docs/bench/asr.md`).
- Claude Code 세션이 끝나면 runtime도 꺼져요. 다시 붙어서 작업 상태를 물으면 끊긴 단계부터 이어서 돌아요.
- 같은 source를 다시 넣으면 이미 뽑은 materials를 그대로 써요.

## 화면으로 보기(`konuri web`)

코드를 안 짜도 화면에서 source를 고르고 filter를 돌려 결과를 봐요. 이 컴퓨터에서만 뜨고(127.0.0.1), 다른 곳에서 온 요청은 받지 않아요. 작업 폴더 옵션은 MCP와 같아요.

```bash
uvx --from git+https://github.com/Pancheble/konuri konuri web --workspace ~/konuri
```

레포를 클론해 두었다면 `uv run konuri web --workspace ~/konuri`. 브라우저가 `http://127.0.0.1:8130/`으로 열려요(다른 포트는 `--port`). 끄려면 Ctrl+C.

- 왼쪽에서 source를 고르면 streamer, 주소나 파일, 길이, candidate 수가 보여요. raw가 아직 없으면 그렇다고 보여요.
- source를 고르면 filter를 Notion의 필터처럼 눌러서 만들어요. 바꾸면 결과 표가 바로 바뀌어요(파일은 쓰지 않아요).
  - **조건**: "+ 조건"으로 key를 고르면 그 key에 맞는 조건만 나와요(글: 같다·들어 있다·시작한다·끝난다…, 숫자: = ≠ > < ≥ ≤, 참·거짓: 이다·아니다, 여러 값: 들어 있다·들어 있지 않다, 모두: 비어 있다·비어 있지 않다). `tags`, `people`, 큰 갈래 점수는 그 source에 있는 값에서 골라요. 값을 안 채운 조건은 걸리지 않아요.
  - **묶음**: 묶음마다 "모두 맞는 것(그리고)"이나 "하나라도 맞는 것(또는)"을 고르고, "+ 묶음"으로 묶음 안에 묶음을 넣어요.
  - **정렬**: "+ 정렬"로 여러 key에 오름차순·내림차순을 걸어요. 위에 있는 것이 먼저예요.
  - **볼 key**: 고른 순서대로 보여요. ‹ ›로 자리를 옮기고 ×로 빼요. "전부"는 `SELECT *`예요.
- "SQL 보기"를 펴면 지금 filter의 SQL이 보여요. 고쳐서 "SQL로 돌려 보기"(⌘/Ctrl+Enter)를 누르면 돌고, 조건으로 보일 수 있는 SQL이면 조건도 따라 바뀌어요. SQL이 틀리면 runtime이 준 말이 그대로 보여요.
- 다른 표와 묶거나 셈해서 만든 열처럼 화면의 조건으로 보일 수 없는 SQL은 "코드로만 고치는 filter"라고 알리고 SQL 칸만 보여 줘요. 저장한 filter를 열 때도 같아요(agent가 저장한 것도).
- "저장"은 `filters/<이름>.sql`로 둬요. agent가 저장한 filter와 같은 폴더라 서로 그대로 써요. "결과 파일로 쓰기"는 source 폴더의 `filtered/<이름>.json`을 써요.
- 시각(`start`, `end`)은 시:분:초로 보이고, 플랫폼 주소인 source는 누르면 영상이 그 시각에 새 탭으로 열려요.
