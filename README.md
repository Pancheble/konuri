# konuri

긴 방송을 대신 읽고, 쓸 만한 장면을 찾아 줘요.

![konuri 웹 화면: 지어낸 방송에서 찾은 장면](docs/design/195-no-scores/raw.jpg)

konuri는 방송 다시보기(source)에서 편집에 쓸 장면(highlight)을 찾아 줘요. 찾은 것은 source마다 JSON 파일 하나(raw)로 남아요. 화면에서 보고 거르거나, Claude Code에 말로 시켜 원하는 것만 받을 수 있어요. 위 그림은 지어낸 방송이에요.

무엇을 만드는지는 `docs/prd/`, 말은 `GLOSSARY.md`에 있어요.

## 되는 곳과 드는 양

- **되는 곳**: 맥에서 써 봤어요. 리눅스는 테스트만 돌려 봤고 실제 source로는 써 보지 않았어요. **윈도우는 아직 안 돼요.** 파일 잠금에 `fcntl`을 쓰는데 맥과 리눅스에만 있어서요.
- **드는 양**: 방송 하나에 Claude 사용량이 API 정가로 13~28달러어치쯤 들어요(Opus 5.5로 잰 값, 받아쓰기는 컴퓨터가 해서 빼고). 길이보다 방송에 따라 달라요. 7.8시간짜리가 13.08달러, 5.3시간짜리가 28.08달러였어요. 구독이면 돈이 따로 나가지 않고 사용 한도에서 빠져요. 한도(5시간)에 걸려 끊긴 실행도 있었어요.
- **시간과 디스크**: 받아쓰기 시간과 모델 크기는 아래 "터미널에서 MCP로 찾기"의 목록에 있어요.

## 웹에서 찾기(`konuri web`)

치지직이나 숲의 다시보기 링크를 넣고 `찾기`를 누르면 이 컴퓨터에 깔린 Claude Code가 찾아 줘요. 찾은 것(raw)은 JSON 그대로 보이고, filter를 걸어 원하는 것만 남겨요. 먼저 두 가지가 있어야 해요.

- [uv](https://docs.astral.sh/uv/)
- [Claude Code](https://code.claude.com/docs). 깐 뒤 터미널에서 `claude auth login`으로 로그인해 두세요. konuri는 로그인 정보를 읽지 않아요.

```bash
uvx --from https://github.com/Pancheble/konuri/archive/refs/heads/main.zip konuri web
```

레포를 클론해 두었다면 `uv run konuri web --workspace ~/konuri`. 브라우저가 `http://127.0.0.1:8130/`으로 열려요(다른 포트는 `--port`). 이 컴퓨터에서만 뜨고, 다른 곳에서 온 요청은 받지 않아요. 끄려면 Ctrl+C.

화면에서 찾고, 보고, 거르는 법은 [docs/web.md](docs/web.md)에 있어요.

## 터미널에서 MCP로 찾기

웹을 쓰지 않고 Claude Code에 직접 붙여 말로 시키는 길이에요. 다른 agent에도 붙일 수 있어요. 여기서 넣은 source도 웹의 목록에 나와요.

runtime은 editor 컴퓨터에서 돌고, Claude Code가 MCP(stdio)로 띄워요. [uv](https://docs.astral.sh/uv/)가 있어야 해요.

```bash
claude mcp add --scope user konuri -- uvx --from https://github.com/Pancheble/konuri/archive/refs/heads/main.zip konuri --workspace ~/konuri
```

레포를 클론해 두었다면 그 폴더에서 바로 띄워도 돼요.

```bash
claude mcp add --scope user konuri -- uv run --directory /path/to/konuri konuri --workspace ~/konuri
```

연결한 뒤 Claude Code에서 raw 만드는 절차(MCP 프롬프트 `make_raw`)를 부르면 돼요. 2단계에서 `make_digest`가 `make_raw`로 바뀌었어요.

```text
/mcp__konuri__make_raw https://chzzk.naver.com/video/<번호>
```

source로는 치지직과 숲의 다시보기 링크만 들어가요. 다른 곳에서는 chat과 후원을 가져올 수 없어요.

agent가 source를 넣고, 그 streamer가 처음이면 지난 clip으로 memory를 채운 뒤, piece를 1번부터 끝까지 읽으며 piece마다 memory, candidate, 요약 마디를 써요. 다 읽으면 candidate 전체를 놓고 보며 highlight와 망설인 것을 나누고, 비슷한 것끼리 group으로 묶고 title을 지은 뒤, runtime이 찾은 것을 빠짐없이 닿게 하는 raw(source마다 JSON 파일 하나, `raw.json`, 모양은 `docs/raw.md`)를 만들어요. raw는 source 폴더의 transcript, chat, 캡처, 소리를 베끼지 않고 가리키니, 넘길 때는 source 폴더를 통째로 넘겨요. raw는 사람이 읽는 문서가 아니에요. 원하는 것만 받으려면 filter를 걸어요(아래). 1단계의 정리 파일(`digest.md`)은 더 만들지 않아요. 읽다가 세션이 끊겨도 "이어서 해 줘"라고 하면 읽던 piece부터 이어 가요. 그다음은 말로 이어 가요: "뭐 더 없어?", "이 scene 앞뒤에 뭐라고 했어?", "후원 리액션 웃긴 데 찾아 줘", "벌칙 순으로 줄 세워 줘", "이건 빼 줘". 프롬프트를 못 부르는 agent도 같은 절차를 서버 안내로 받으니, "이 방송으로 raw 만들어 줘: https://chzzk.naver.com/video/<번호>"라고 말해도 돼요.

### filter로 원하는 것만 받기

agent에게 말하면("사람이 나오는 highlight만, 시각이랑 인용만") agent가 그것을 filter로 저장하고 돌려요. 결과는 source 폴더의 `filtered/<filter 이름>.json`이에요. filter는 작업 폴더의 `filters/<이름>.sql`에 있는 SQL SELECT 문 하나라, 직접 써도 되고 파일을 복사해 남에게 줘도 돼요. 이름으로 다른 source에도 그대로 써요. 돌릴 때마다 raw부터 다시 만드니 candidate를 고친 뒤에 raw를 따로 만들 필요가 없고, 모델을 부르지 않아 돈이 들지 않아요. 쓸 수 있는 열과 함수, 결과의 모양, 예시는 `docs/filter.md`에 있어요.

```sql
SELECT name, start, "end", link, quote, people
FROM candidates
WHERE highlight AND used IS NOT 0 AND NOT is_empty(people)
ORDER BY start
```

| 옵션 | 기본값 | 하는 일 |
|---|---|---|
| `--workspace` | `~/konuri` | 작업 폴더. materials가 여기에 파일로 남아요(`docs/workspace.md`) |
| `--piece-tokens` | `8000` | piece 하나에 넣는 transcript 토큰 수(글자 수로 어림) |
| `--popular-clips`, `--recent-clips` | `50`, `50` | 그 streamer의 지난 clip을 읽은 적이 없을 때 받는 지난 clip 수(인기순, 최근순) |
| `--engine` | 기계에 맞춰 | transcript 엔진. 애플 실리콘 맥은 `mlx-whisper`, 그 밖은 `faster-whisper` |
| `--model` | Whisper large-v3-turbo | transcript 모델 |
| `--speakers` | 꺼짐 | 화자 분리(pyannote community-1). `konuri[speakers]`로 깔고 Hugging Face에서 약관에 동의한 뒤 로그인해야 해요. 모델을 못 받으면 화자 없이 받아쓰고 작업 상태에 알려 줘요 |
| `--hints` | 꺼짐 | streamer memory의 고유명사(`term`, `person` 문서 이름)를 transcript에 힌트로 줘요. 재 보니 없는 말을 지어내서 기본은 꺼 뒀어요(ADR-0008) |

- 처음 받아쓸 때 transcript 모델을 내려받아요(약 1.6GB).
- transcript는 말이 있는 곳만 30초씩 묶어 돌리고, 끊기면 하던 덩어리부터 이어서 돌아요. 맥에서 5시간 source에 약 30분, RAM 약 3.5GB가 들어요(`docs/bench/asr.md`).
- Claude Code 세션이 끝나면 runtime도 꺼져요. 다시 붙어서 작업 상태를 물으면 끊긴 단계부터 이어서 돌아요.
- 같은 source를 다시 넣으면 이미 뽑은 materials를 그대로 써요.
