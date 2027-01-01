# raw의 모양

raw는 source 하나에서 찾은 것을 빠짐없이 닿게 하는 JSON 파일 하나다(ADR-0018, ADR-0019). source 폴더의 `raw.json`에 있다(`docs/workspace.md`).

- 묶음의 단위는 source 폴더(`sources/<source id>/`)다. 받는 사람(raw로 무언가를 만드는 사람)은 raw 하나가 아니라 source 폴더를 통째로 받는다. 원하는 것만 받으려면 filter를 건다(ADR-0020, [PRD 0003](prd/0003-stage-3-filter-and-web.md)).
- source 폴더에 파일로 있는 materials(transcript, chat, 30초 창, 지난 clip, captions, 캡처, 소리)는 베끼지 않고 가리킨다. 어느 파일인지는 맨 위 `files`에, candidate마다 구간에 든 줄은 그 파일의 줄 번호 범위로 적는다. 아래 "가리키는 법".
- runtime이 `write_raw`로 만들고 모델을 부르지 않는다(ADR-0001). 만드는 데 쓰는 것은 candidate 파일, summary tree, 잰 숫자, transcript, chat, memory다.
- 부를 때마다 통째로 다시 쓴다. 직접 고친 raw는 지키지 않는다. 고칠 것은 candidate 파일에서 고치고 다시 만든다. transcript나 chat을 다시 받으면 raw도 다시 만든다(가리키는 줄이 달라진다).
- 2칸 들여써서 쓴다. 사람이 열어 볼 수 있다. 합방 source(5.3시간, candidate 99개)의 raw는 380,429바이트, 7,961줄이다.
- MCP 도구 `write_raw`는 파일의 자리와 개수(`path`, `candidates`, `highlights`, 망설인 수 `unsure`)만 돌려준다.
- raw의 모양과 raw가 가리키는 파일의 모양이 바뀌면 `CONTRACT_VERSION`을 올린다. raw의 `version`이 그 숫자다. 아래 "약속".
- 시각은 모두 source 처음부터 센 초다. 없는 값은 `null`이다.
- 줄 세우기는 받는 쪽이 한다. candidate는 시작 시각 순이다. 비슷한 것끼리 묶은 이름은 candidate의 `group`에 있다.
- highlight는 넣을지 망설였다는 표시가 없는 candidate다(ADR-0025). 망설인 것도 빠짐없이 들어 있고 `highlight`가 `false`다. 표시가 없던 때 찾은 candidate는 모두 highlight다.
- 점수와 tag는 없다(ADR-0025). `CONTRACT_VERSION` 8까지 있던 맨 위의 `tags`, `rubric`과 candidate의 `tags`, `scores`, `categories`, `no_match`, `rank`가 9에서 빠졌다. 전에 찾은 source도 `write_raw`를 다시 부르면 새 모양이 된다. 대신 쓸 것은 `docs/filter.md`의 "없어진 열"에 있다.

## 맨 위

| 열 | 뜻 |
|---|---|
| `version` | raw의 판(`CONTRACT_VERSION`, 지금 11) |
| `made_at` | 만든 시각(UTC, ISO 8601) |
| `source` | source의 정보. 아래 "source" |
| `counts` | `candidates`(candidate 수), `highlights`(highlight 수. `candidates`에서 빼면 망설인 수다), `unknown`(까닭 모름 수: "왜 재미있나" 칸이 "모름"으로 시작한다) |
| `flow` | 방송의 흐름(summary tree). 아래 "흐름" |
| `files` | source 폴더에서 raw가 가리키는 파일. 아래 "가리키는 파일" |
| `candidates` | candidate 전부(까닭 모름도). 시작 시각 순. 아래 "candidate" |
| `memory` | memory 문서 전부(source, streamer, editor 자리). 아래 "memory" |
| `missing_memory` | candidate가 `[[이름]]`으로 가리켰지만 memory에도 candidate에도 그 이름이 없는 것 |
| `broken` | 머리가 깨져 읽지 못한 candidate 파일의 이름(예: `깨진.md`). 이 candidate들은 `candidates`에 없다 |

## source

`source`는 `source.json`의 열에 길이를 더한 것이다. 열은 `id`, `number`, `title`부터 나온다.

| 열 | 뜻 |
|---|---|
| `id` | source id |
| `number` | source의 number(`#2`의 2). 작업 폴더에 넣은 순서로 붙고 바뀌지 않는다. 그 작업 폴더 안에서만 통한다 |
| `title` | 방송 제목. 플랫폼에서 받거나 웹에서 찾을 때 안 것이다. 모르면 `null`(제목을 남기지 않던 때 넣은 source). `CONTRACT_VERSION` 11부터 있다 |
| `kind` | `url`(주소) 또는 `file`(파일) |
| `location` | 다시보기 링크. 전에 넣은 source면 영상 파일의 경로나 유튜브 주소일 수 있다 |
| `streamer` | streamer. 모르면 `null` |
| `platform` | 플랫폼 주소면 `chzzk`나 `soop` |
| `channel`, `channel_name` | 플랫폼 채널 id와 이름 |
| `captions_as_transcript`, `captions` | 전에 넣은 유튜브 source의 값: captions를 transcript로 쓰라고 했는지, 받아 둔 captions의 종류. 이제 captions를 받지 않아서 새 source의 `captions`는 `null`이다(ADR-0027) |
| `duration` | source 길이(초). 뽑은 소리의 길이이고, 소리 파일이 없으면 마지막 transcript 줄의 끝 |

## 흐름

`flow.top`은 맨 위 마디의 id(줄 순서)이고, `flow.nodes`는 summary tree의 마디 전부(줄 순서, 같은 줄에서 시작하면 넓은 마디가 먼저)다. 위 마디를 아직 올리지 않은 source면 맨 아래 마디들이 맨 위다. summary tree가 없으면 둘 다 빈 목록이다.

| 열 | 뜻 |
|---|---|
| `id` | 마디 id |
| `summary` | 요약 |
| `lines` | transcript 줄 범위 `{first, last}` |
| `start`, `end` | 첫 줄의 시작과 끝 줄의 끝 시각 |
| `children` | 아래 마디의 id. 비어 있으면 맨 아래 마디다 |

## 가리키는 법

경로는 모두 source 폴더에서 센 상대 경로(`/`로 가른다)다. 줄 번호 범위는 `{first, last}`이고 1부터 세며 처음과 끝을 모두 포함한다. 파일의 N번째 줄이 N이다(`.jsonl`은 한 줄에 값 하나). 범위 목록은 줄 순서이고 서로 겹치지 않는다.

```python
rows = (source_dir / raw["files"]["chat"]["path"]).read_text(encoding="utf-8").splitlines()
chat = [json.loads(rows[n - 1]) for r in candidate["chat"] for n in range(r["first"], r["last"] + 1)]
```

candidate 구간 밖의 앞뒤 맥락은 같은 파일의 앞뒤 줄을 읽는다.

## 가리키는 파일

`files`의 열마다 `{path, count}`이다. `count`는 줄 수(소리는 `null`)다. source에 그 파일이 없으면 열의 값이 `null`이다.

| 열 | 파일 | 모양 |
|---|---|---|
| `transcript` | `transcript.jsonl`(받는 동안 만들면 `transcript.partial.jsonl`) | transcript 줄: `number`(줄 번호와 같다), `start`, `end`, `text`, `speaker`(화자 분리를 안 했으면 `null`), `uncertain`(엔진이 자신 없어 한 줄) |
| `chat` | `chat.jsonl` | chat: `docs/workspace.md`의 "chat의 열". 시각 순이다 |
| `measures` | `measures.jsonl` | 30초 창: `docs/workspace.md`의 "잰 숫자". 시각 순이다. `write_raw`가 부를 때 다시 잴 수 있어 raw와 같이 맞춰진다 |
| `clips` | `clips.jsonl` | 지난 clip: 제목, 만든 날, 길이, 그 구간의 chat(`docs/workspace.md`). 이 source에서 나온 clip은 없다 |
| `captions` | `captions.jsonl` | 전에 넣은 유튜브 source의 captions: `start`, `end`, `text`. 새 source에는 없다 |
| `audio` | `media/audio.wav` | 뽑은 소리(16kHz 모노) |
| `captures` | `captures/` | 아래 |

`captures`는 runtime이 만든 화면 캡처 모음마다 하나이고 transcript 줄 순이다(없으면 빈 목록).

| 열 | 뜻 |
|---|---|
| `lines` | 캡처한 scene의 transcript 줄 범위 `{first, last}` |
| `image` | 한 장에 모은 그림(`captures/<첫 줄>-<끝 줄>-<장수 상한>.png`) |
| `times` | 그림 안 캡처마다의 source 시각 목록(JSON) |

## 약속

받는 쪽과의 약속(`CONTRACT_VERSION`)에는 raw의 모양과, 위 "가리키는 파일"과 candidate 파일(`candidates/<이름>.md`)의 모양과 줄 순서가 든다. 이것들이 바뀌면 숫자를 올린다. source 폴더의 나머지(`job.json`, `job.lock`, `claims/`, `summary/`, `memory/`, `.seen`, `.lock`, `.part`, 받는 동안의 파일)는 runtime이 일하려고 두는 것이라 약속이 아니다. summary tree와 source memory는 raw의 `flow`와 `memory`에 담겨 있다.

filter(ADR-0021)도 약속에 든다(`CONTRACT_VERSION` 6부터): filter 파일(`filters/<이름>.sql`)과 결과 파일(`filtered/<이름>.json`)의 자리와 모양, filter가 쓰는 `candidates` 표의 열 이름(raw의 candidate key 이름과 `"measures.chatters"`처럼 점으로 이은 이름), 함수 `has`와 `is_empty`다. candidate의 `title`은 `CONTRACT_VERSION` 7부터, `group`은 8부터, `number`는 10부터 있다. 점수와 tag의 열은 9에서 빠졌다. 그 전의 `raw.json`에는 그 key가 없고, `write_raw`를 다시 부르면 `null`로 들어온다. 그래서 raw의 candidate key 이름을 바꾸면 저장해 둔 filter도 깨진다. 모양은 `docs/filter.md`에 있다.

## candidate

candidate 파일의 머리와 본문 칸 전부에 runtime이 계산한 것과 구간의 materials를 가리키는 범위가 붙는다.

| 열 | 뜻 |
|---|---|
| `name` | 이름. source 안에서 겹치지 않는다. 같은 candidate인지는 이것으로 가린다 |
| `number` | candidate의 number(`#2.3`의 3). source를 다 찾은 뒤 시간 순으로 한 번에 붙고(망설인 것도), 그 뒤에 더한 것은 맨 뒤 number를 받는다. 고쳐 써도 바뀌지 않고, 지운 것의 number는 다시 쓰지 않아 빈 자리가 생길 수 있다. 순위가 아니다. 아직 다 찾지 않았으면 `null` |
| `title` | candidate의 제목. 상황을 짧게 적은 한 줄이고 다 찾은 뒤에 붙인다. 붙이지 않았으면 `null`(전에 찾은 source에는 제목이 없는 것이 있다). 제목끼리는 겹칠 수 있다 |
| `group` | 비슷한 scene끼리 묶은 group의 이름. agent가 source마다 자유롭게 짓고, candidate 하나는 group 하나에만 든다. 순위는 없다. 붙이지 않았으면 `null`(group이 없던 때 찾은 source) |
| `lines` | transcript 줄 범위 `{first, last}` |
| `start`, `end` | 구간의 시작과 끝 시각. 줄 범위가 transcript 밖이면(editor가 고치다 틀렸다) `null`이고, 그때는 구간의 materials가 빈 목록이다 |
| `link` | source의 그 시각으로 가는 링크(플랫폼 주소일 때) |
| `quote` | 인용 |
| `people` | 나오는 사람(memory `person` 문서 이름). agent의 짐작이고, 칸이 없던 옛 candidate는 빈 목록. 빈 목록은 "적지 않았다"이고 아무도 안 나오는 것과 짐작하지 못한 것을 가르지 않는다. 피하려면 받는 쪽이 거른다(ADR-0020) |
| `used` | editor의 판정: `true` 씀, `false` 뺌, `null` 판정 없음 |
| `file` | candidate 파일(`candidates/<이름>.md`). 본문 그대로(템플릿에 없는 칸도)는 여기서 읽는다 |
| `sections` | 본문의 칸. 열 이름은 candidate 템플릿(`templates/candidate.md`)의 칸 이름이라 템플릿을 바꾸면 따라 바뀐다. candidate에 없는 칸은 빈 글 |
| `highlight` | highlight인지. 넣을지 망설인 candidate면 `false`다. 무엇 때문에 망설였는지는 `sections`의 "왜 재미있나" 끝에 있다 |
| `unknown` | 까닭 모름인지: "왜 재미있나" 칸이 "모름"으로 시작한다 |
| `measures` | 구간 전체에서 잰 숫자. 아래 "잰 숫자" |
| `node` | 속한 맨 아래 마디의 id: candidate의 첫 줄을 덮는 맨 아래 마디. 없으면 `null` |
| `transcript` | 구간의 transcript 줄: `files.transcript`의 줄 번호 범위 목록. `lines`와 같은 범위 하나다 |
| `windows` | 구간에 걸친 30초 창: `files.measures`의 줄 번호 범위 목록 |
| `chat` | 구간의 chat: `files.chat`의 줄 번호 범위 목록. runtime이 잰 숫자와 같은 기준으로 고른 줄이라 받는 쪽은 다시 셈하지 않는다: chat은 시각에서 25초 당긴 scene 시각이, 후원은 시각 그대로가 구간 안이면 넣는다. 그래서 구간 머리의 이른 chat이나 꼬리의 늦은 후원이 빠지면 범위가 여럿이 된다. chat이 없는 source는 빈 목록 |
| `memory` | 본문이 `[[이름]]`으로 가리키는 memory 문서의 이름. 내용은 맨 위 `memory`에, 찾지 못한 이름은 `missing_memory`에 있다 |
| `candidate_links` | 본문이 `[[이름]]`으로 가리키는 다른 candidate의 이름 |

### 잰 숫자

`measures`는 구간과 겹치는 30초 창에서 모은 것이다.

| 열 | 뜻 |
|---|---|
| `chatters` | 30초 창에서 chat을 올린 사람 수의 최대 |
| `chat_surge` | 그 사람 수가 근처 평소의 몇 배인지, 최대 |
| `donations`, `donation_amount` | 후원 건수와 크기의 합. 크기의 단위는 플랫폼마다 다르다(치지직은 원, 숲은 별풍선 개수) |
| `loudness` | 가장 큰 1초의 크기(dBFS) |
| `loudness_surge` | 소리가 근처 평소보다 몇 dB 큰지, 최대 |

## memory

`memory`는 source memory, streamer memory, editor memory의 문서마다 하나다. candidate가 가리키지 않은 문서도 들어간다. candidate는 `memory`에 이름으로 가리킨다. 같은 이름의 문서가 여러 자리에 있으면 자리마다 들어간다. streamer·editor memory는 source 폴더 밖(`streamers/<streamer>/`)에 있어 가리키지 않고 내용을 담고, source memory도 같은 모양으로 담는다(ADR-0019).

| 열 | 뜻 |
|---|---|
| `place` | 자리: `source`(source memory), `streamer`(streamer memory), `editor`(editor memory) |
| `name` | 이름 |
| `kind` | 종류: `person`, `term`, `criteria`, `thread` |
| `description` | 한 줄 설명 |
| `body` | 본문 |
| `source` | 그 문서를 처음 적은 source id(streamer·editor memory의 문서). 없으면 `null` |
