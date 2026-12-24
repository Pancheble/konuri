# konuri

editor가 source에서 highlight를 찾도록 돕는 runtime과 MCP. 무엇을 만드는지는 `docs/prd/`, 말은 `GLOSSARY.md`에 있어요.

## 되는 곳과 드는 양

- **되는 곳**: 맥에서 써 봤어요. 리눅스는 테스트만 돌려 봤고 실제 source로는 써 보지 않았어요. **윈도우는 아직 안 돼요.** 파일 잠금에 `fcntl`을 쓰는데 맥과 리눅스에만 있어서요.
- **드는 양**: 방송 하나에 Claude 사용량이 API 정가로 13~28달러어치쯤 들어요(Opus 5.5로 잰 값, 받아쓰기는 컴퓨터가 해서 빼고). 길이보다 방송에 따라 달라요. 7.8시간짜리가 13.08달러, 5.3시간짜리가 28.08달러였어요. 구독이면 돈이 따로 나가지 않고 사용 한도에서 빠져요. 한도(5시간)에 걸려 끊긴 실행도 있었어요.
- **시간과 디스크**: 받아쓰기 시간과 모델 크기는 아래 "터미널에서 MCP로 찾기"의 목록에 있어요.

## 웹에서 찾기(`konuri web`)

방송 링크나 영상 파일을 넣고 `찾기`를 누르면 이 컴퓨터에 깔린 Claude Code가 찾아 줘요. 찾은 것(raw)은 JSON 그대로 보이고, filter를 걸어 원하는 것만 남겨요. 먼저 두 가지가 있어야 해요.

- [uv](https://docs.astral.sh/uv/)
- [Claude Code](https://code.claude.com/docs). 깐 뒤 터미널에서 `claude auth login`으로 로그인해 두세요. konuri는 로그인 정보를 읽지 않아요.

```bash
uvx --from git+https://github.com/Pancheble/konuri konuri web --workspace ~/konuri
```

레포를 클론해 두었다면 `uv run konuri web --workspace ~/konuri`. 브라우저가 `http://127.0.0.1:8130/`으로 열려요(다른 포트는 `--port`). 이 컴퓨터에서만 뜨고, 다른 곳에서 온 요청은 받지 않아요. 끄려면 Ctrl+C.

### 찾기

1. 방송 링크를 붙여 넣거나 `파일 고르기`로 영상을 골라요. 파일은 복사하지 않고 그 자리에서 읽어요. 파일 고르는 창은 맥에서만 떠요. 링크 칸에 파일의 전체 경로를 붙여 넣어도 돼요.
2. 제목과 길이가 맞는지 보고 `찾기`를 눌러요. 누르기 전에는 사용량이 들지 않아요.
3. 영상 받기, 받아쓰기, 읽고 고르기가 차례로 나와요. 찾은 것은 그때그때 JSON에 늘어나고, 그동안에도 보고 거르고 가져갈 수 있어요.

- 한 번에 source 하나만 찾아요. 다른 source는 맨 위 제목을 누르고 `+ source 넣기`로 넣어요.
- 브라우저 창을 닫아도 계속 찾아요. `konuri web`이나 컴퓨터를 끄면 멈춰요.
- 직접 멈췄든 한도가 다 됐든 찾은 것은 남아요. `이어서 찾기`를 누르면 읽던 데부터 이어 가요. 저절로 이어지지는 않아요.

### 보고 거르기

JSON 줄에 마우스를 올리면 옆의 영상과 자막이 그 장면으로 따라가요.

- **source**: 맨 위 제목을 누르면 다른 source로 바꿔요. 웹에서 찾은 것이 최근 것부터 먼저, 그다음이 MCP로 넣은 것이에요. 처음에는 목록의 첫 source가 열려요. MCP로 넣었는데 raw가 아직 없으면 `이어서 찾기`가 보여요.
- **JSON**: `raw.json`의 글자 그대로예요. 화살표를 눌러 접고 펴요. candidate의 `transcript`와 `chat`을 펴면 줄 범위 대신 그 구간의 대화가 나와요(파일은 그대로예요).
- **영상과 자막**: candidate나 대화 줄의 글을 누르면 그 장면이 재생되고, 다시 누르면 멈춰요. 재생 중인 줄은 파랗게 보여요. `start`, `end` 옆의 시각을 눌러도 거기부터 재생돼요. 틀어 둔 동안에는 마우스를 올려도 영상이 옮겨 가지 않아요. 치지직과 파일 source는 호버를 따라오고, 숲과 유튜브는 눌렀을 때 그 시각에 열려요. 화면 안에서 틀 수 없는 영상은 새 탭에서 열어요.
- **filter**: `raw` 옆의 `+`로 탭을 만들어요. 탭마다 남은 수가 보이고, `raw`를 누르면 전체로 돌아와요. source를 바꿔도 탭은 그대로예요.
  - 알약("조건 2개, 정렬")을 누르면 왼쪽에 조건, 오른쪽에 그것을 합친 SQL이 나와요. 어느 쪽을 고쳐도 다른 쪽이 따라 바뀌어요. 받을 key는 SQL의 `SELECT` 뒤에서 골라요.
  - 값을 안 채운 조건은 걸리지 않아요. "그리고"와 "또는"을 섞으려면 "+ 논리"로 괄호를 만들어요.
  - 조건으로 나타낼 수 없는 SQL(다른 표와 묶기, 셈해서 만든 열, 주석)은 SQL로만 고쳐요. SQL이 틀리면 까닭이 빨갛게 나오고, 마지막으로 맞았던 결과가 흐리게 남아요.
  - 맞는 filter를 고치면 저절로 `filters/<이름>.sql`에 저장돼요. 이름은 조건으로 저절로 붙고(조건을 고치면 파일 이름도 바뀌어요), 탭을 두 번 누르면 직접 지어요. 직접 지은 이름은 그대로 남아요.
  - `×`는 탭만 닫아요. 닫은 filter와 agent가 만든 filter는 `+`에서 다시 열어요. 열기만 해서는 파일이 바뀌지 않아요. 그사이 agent가 같은 filter를 고쳤으면 덮어쓰지 않고 물어봐요.
- **가져가기**: "복사"는 지금 탭의 JSON 전체를, "파일로 저장"은 결과를 source 폴더의 `filtered/<이름>.json`에 써요.

## 터미널에서 MCP로 찾기

웹을 쓰지 않고 Claude Code에 직접 붙여 말로 시키는 길이에요. 다른 agent에도 붙일 수 있어요. 여기서 넣은 source도 웹의 목록에 나와요.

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
