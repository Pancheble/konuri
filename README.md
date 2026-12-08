# konuri

편집자가 원고에서 하이라이트를 찾도록 돕는 런타임과 MCP. 무엇을 만드는지는 `docs/prd/`, 말은 `GLOSSARY.md`에 있어요.

## Claude Code에 연결하기

런타임은 편집자 컴퓨터에서 돌고, Claude Code가 MCP(stdio)로 띄워요. [uv](https://docs.astral.sh/uv/)가 있어야 해요.

```bash
claude mcp add --scope user konuri -- uvx --from git+https://github.com/Pancheble/konuri konuri --workspace ~/konuri
```

레포를 클론해 두었다면 그 폴더에서 바로 띄워도 돼요.

```bash
claude mcp add --scope user konuri -- uv run --directory /path/to/konuri konuri --workspace ~/konuri
```

연결한 뒤 Claude Code에 "이 영상 원고로 넣어 줘: /path/to/video.mp4"처럼 말하면 돼요. 에이전트가 `add_source`로 넣고, `job_status`로 끝날 때까지 기다린 뒤, `read_piece`로 조각을 1번부터 읽어요.

| 옵션 | 기본값 | 하는 일 |
|---|---|---|
| `--workspace` | `~/konuri` | 작업 폴더. 재료가 여기에 파일로 남아요(`docs/workspace.md`) |
| `--piece-tokens` | `8000` | 조각 하나에 넣는 받아쓰기 토큰 수(글자 수로 어림) |
| `--whisper-model` | `small` | faster-whisper 모델 이름 |

- 처음 받아쓰기할 때 받아쓰기 모델을 내려받아요(`small`은 약 500MB).
- Claude Code 세션이 끝나면 런타임도 꺼져요. 다시 붙어서 작업 상태를 물으면 끊긴 단계부터 이어서 돌아요.
- 같은 원고를 다시 넣으면 이미 뽑은 재료를 그대로 써요.
