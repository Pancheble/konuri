# 작업 폴더 구조

runtime은 editor 컴퓨터에서 돌고 materials, candidate, memory, raw, filter를 작업 폴더에 파일로 둔다(ADR-0002). 데이터베이스는 쓰지 않는다. 코드에서는 `konuri.contract.workspace`가 이 구조를 따른다. 여기를 바꾸면 그쪽도 같이 고친다.

```text
<작업 폴더>/
  sources/
    last_number           마지막으로 준 source number. 다시 쓰지 않으려고 둔다
    .lock                 source number를 붙이는 동안 잡는 잠금
    <source id>/            source마다 폴더 하나
      source.json         source 정보(`number`, 알면 방송 제목 `title`, 다시보기 링크, streamer, 플랫폼과 채널. streamer는 말해 주지 않으면 채널 이름)
      job.json            작업 상태
      job.lock            작업을 돌리는 프로세스가 잡는 잠금
      media/              가져온 영상과 소리
        audio.wav         뽑은 소리(16kHz 모노)
        audio.wav.asr.jsonl  받아쓰는 동안 덩어리마다 받아쓴 단어(끊겼다 다시 돌면 여기서 잇는다. 다 쓰면 지운다)
      transcript.jsonl    transcript 줄, 한 줄에 하나
      transcript.partial.jsonl  받아쓰는 동안 굳은 줄(번호와 내용은 끝난 transcript.jsonl과 같다. 끝나면 지운다)
      captions.jsonl      전에 넣은 유튜브 source에만 있는 한국어 captions, 한 줄에 하나(`start`, `end`, `text`). 이제 새로 만들지 않는다(ADR-0027). 있던 파일은 지우지 않고 raw가 계속 가리킨다
      chat.jsonl          chat, 한 줄에 하나(source의 재생 시각이 붙는다. chat이 없는 source는 없다)
      measures.jsonl      runtime이 30초마다 잰 숫자, 한 줄에 하나(아래 "잰 숫자". `query` 도구가 있으면 `measures` 표로 올린다)
      summary/            summary tree 마디, 마디마다 <마디 id>.json
      captures/           화면 캡처 모음(<첫 줄>-<끝 줄>-<장수 상한>.png와 시각 .json)
      clips.jsonl         지난 clip, 한 줄에 하나(제목, 만든 날, 길이, 그 구간의 chat. 그 streamer의 지난 clip을 읽은 적이 없을 때 받아 둔다. 이 source에서 나온 clip은 없다)
      raw.json            raw: 찾은 것을 빠짐없이 닿게 하는 JSON 하나. 이 폴더의 다른 파일은 베끼지 않고 가리킨다(runtime이 write_raw로 통째로 다시 만든다. 모양은 docs/raw.md)
      filtered/           filter 결과, filter마다 <filter 이름>.json 하나(runtime이 run_filter로 raw와 함께 통째로 다시 만든다. 모양은 docs/filter.md)
      memory/             source memory, 문서마다 <이름>.md 하나
      candidates/         candidate, candidate마다 <이름>.md 하나(옆에 <이름>.md.seen, 나눠 읽으면 <이름>.md.seen.<reader>도)
      comments.jsonl      comment와 바뀐 기록, 한 줄에 하나(시간 순). `id`, `on`(candidate 이름, source에 단 것은 null), `by`(editor, agent), `at`, comment면 `md`(고쳤으면 `edited`), 닫기와 다시 열기면 `used`. raw에 넣지 않고 받는 쪽과의 약속이 아니다
      .lock               comments.jsonl을 고치는 동안 잡는 잠금
      last_number         마지막으로 준 candidate number. 다 찾은 source에만 있다
      claims/             맡은 piece, piece마다 <piece 번호> 하나(안에 맡은 agent의 이름. 여러 agent가 나눠 읽을 때만 생긴다)
  streamers/
    <플랫폼>-<채널 id>/   채널마다 폴더 하나(예: `chzzk-<채널 id>`)
      memory/             streamer memory, 문서마다 <이름>.md 하나
      past_clips.json     이 streamer의 지난 clip을 읽은 기록(`source`, `read`)
      about.md            streamer를 소개하는 글(about). 처음 적을 때 생긴다
      about.md.history    about이 바뀐 기록
  editor/                 editor memory, 문서마다 <이름>.md 하나. streamer마다 두지 않고 작업 폴더에 하나다(ADR-0028)
  templates/
    memory/               memory 문서의 종류마다 템플릿 하나(person.md, term.md, criteria.md, thread.md)
    candidate.md          candidate 템플릿(기본 칸: 무슨 일, 왜 재미있나, 근거, 앞뒤)
    page/<이름>.md        빈 page의 "시작하기"에서 고르는 템플릿. `page/`가 없을 때만 기본 셋(영상 기획, 진척도, source 하나 정리)을 넣는다. editor가 고치고 더하고 지운 것은 덮어쓰지 않는다
  filters/
    <이름>.sql            filter: SQL SELECT 문 하나(source나 streamer에 묶이지 않는다. 쓰는 법은 docs/filter.md)
  chat_folders.json       지난 대화를 넣는 폴더의 이름과 차례(아래 "chats/")
  find/                   웹에서 시킨 찾기(ADR-0023). 받는 쪽과의 약속이 아니다
    <source id>.json      찾기의 상태(docs/web-find.md)
    <source id>.jsonl     마지막으로 띄운 Claude Code의 기록(stream-json). transcript와 chat의 글이 들어 있으니 밖으로 내보내지 않는다
    <source id>.err       그때의 표준 오류
    <source id>           전에 영상 파일을 넣었을 때 생긴 심볼릭 링크. 이제 만들지 않는다
    .lock                 찾기가 도는 동안 잡는 잠금(한 번에 하나만)
  chats/                  웹의 채팅. 받는 쪽과의 약속이 아니다
    <대화 id>.json        대화 하나(docs/web-chat.md). 방송의 글이 섞여 있으니 밖으로 내보내지 않는다
    .trash/               지운 대화와 그 바꾼 기록. 화면의 되돌리기가 여기서 가져온다
    <대화 id>.changes.jsonl  그 대화에서 agent가 바꾼 것, 한 줄에 하나(아래 "chats/"). 바꾼 것이 있을 때만 생긴다
    <대화 id>.lock        답이 나오는 동안과 되돌리는 동안 잡는 잠금
  notices.json            웹에서 알림을 어디까지 봤는지(`seen`, `closed`). 지워도 알림이 다시 뜰 뿐이다
  side_folders.json       웹 사이드바에서 source와 page를 넣는 폴더와 순서(아래). 받는 쪽과의 약속이 아니다
  pages/                  editor가 웹에서 쓰는 page. 받는 쪽과의 약속이 아니다
    <이름>.md             page 하나. 마크다운이고 number(`#2`, `#2.3`, `#2 1:12:05`)만 적는다. title과 상태는 넣지 않는다
    <이름>/<아래 이름>.md  그 아래에 둔 page. 위 page와 이름이 같은 폴더에 있고, 몇 겹이든 된다
    .trash/<지운 번호>/   지운 page. 있던 자리(`where`), 글(`page.md`), 아래 page(`page/`)
    .lock                 page를 고치는 동안 잡는 잠금
```

- source id는 넣은 링크에서 만든다(`source_id`). 같은 source를 다시 넣으면 같은 폴더를 쓰고, 이미 뽑은 materials를 다시 쓴다.
- 어느 streamer memory를 쓸지는 `source.json`의 `platform`과 `channel`(채널 id)로 정한다(ADR-0027). 채널 이름이 바뀌어도 이어지고, 이름이 같은 다른 채널이나 다른 플랫폼의 같은 id와 섞이지 않는다. `streamer`는 보여 주는 이름일 뿐이라 editor가 말한 이름도 memory를 바꾸지 않는다.
- 채널은 방송을 받으면서 알게 된다. 그 전에는 목차와 raw에 streamer memory가 나오지 않고, streamer memory를 읽거나 쓰거나 올리려고 하면 runtime이 까닭을 알려 주며 멈춘다. source memory와 editor memory는 그때도 쓴다. 전에 넣은 파일과 유튜브 source는 채널이 없어서 늘 이렇다.
- 전에는 streamer의 이름으로 폴더를 만들고 그 안에 editor memory도 두었다(`streamers/<streamer 이름>/memory/`, `streamers/<streamer 이름>/editor/`). runtime은 이것들을 읽지도 옮기지도 지우지도 않는다(#231).
- candidate와 memory는 마크다운이라 editor가 직접 열어 고친다. raw는 runtime이 candidate에서 만든 것이라, 남길 것은 candidate 파일에서 고친다(raw를 직접 고쳐도 다음에 만들 때 덮어쓴다).
- 받는 쪽(raw로 무언가를 만드는 사람, 웹)은 source 폴더를 통째로 받는다(ADR-0019). raw가 가리키는 파일(`transcript.jsonl`, `chat.jsonl`, `measures.jsonl`, `clips.jsonl`, `captions.jsonl`, `media/audio.wav`, `captures/`, `candidates/`)의 모양과 줄 순서는 받는 쪽과의 약속이라, 바꾸면 `CONTRACT_VERSION`을 올리고 docs/raw.md도 고친다. 나머지 파일은 약속이 아니다.
- 1단계에서 만든 작업 폴더에는 정리 파일(`digest.md`, `digest.seen`)과 정리 템플릿(`templates/digest.md`)이 남아 있을 수 있다. runtime은 이것들을 지우지도 읽지도 않는다(#114).
- transcript 원문(`transcript.jsonl`)은 자동으로 고치지 않는다(ADR-0006).
- memory 문서는 머리(`---` 사이)에 `name`, `kind`, `description`이 있고, streamer memory와 editor memory의 문서는 `source`(그 문서를 처음 적은 source id. source memory에서 올린 문서면 원래 source)가 더 있다. 본문은 종류의 템플릿에 있는 칸(`## 칸 이름`)을 다 채운다. runtime은 템플릿 파일에서 칸을 읽어 검사하니, editor가 템플릿을 고치면 검사가 따라 바뀐다. 템플릿이 없으면 runtime이 기본 파일을 넣는다.
- memory 문서 옆의 `<이름>.md.seen`은 runtime이 마지막으로 쓰거나 읽은 문서의 sha256이다. editor가 직접 고치거나 지운 문서를 덮어쓰지 않으려고 둔다. 쓰는 동안에는 두 줄(쓰기 전의 것, 없었으면 `-`, 그리고 쓸 것)이고 다 쓰면 한 줄이 된다. 그 사이에 강제로 꺼져도 runtime이 쓴 것을 editor가 고친 것으로 보지 않는다(candidate의 `.seen`도 같다). 문서를 올리거나 합치면서 지울 때는 먼저 두 줄(지우기 전의 것, `-`)을 적는다. 그 사이에 꺼져도 다시 부르면 마저 끝낸다.
- memory 문서와 about 옆의 `<이름>.md.history`는 바뀐 기록이다(ADR-0028). 바뀔 때마다 한 줄이고 `id`, `by`(editor, agent), `at`, `text`(바뀐 뒤의 글 전체, 지웠으면 null), `mine`(그때 editor의 글)이 있다. 전의 글은 앞줄의 `text`다. 되돌린 것이면 `undo`(되돌린 기록의 id), 이름을 고친 것이면 `from`이나 `to`(다른 쪽 파일 이름), 이 기록이 생기기 전부터 있던 글이면 `base`가 더 있다. 쓰는 동안에는 `pending`이 붙어 있어서, 그 사이에 꺼져도 다음에 읽을 때 쓰기 전인지 뒤인지 가려진다. 지운 문서의 것도 남는다. 이 파일을 지우면 editor의 글이라는 표시와 되돌릴 것을 잃는다. raw에 넣지 않고 받는 쪽과의 약속이 아니다.
  - `mine`은 editor의 글을 단위마다 적은 것이다. memory 문서는 `name`, `kind`, `description`과 칸(`## 칸 이름`)마다, about은 문단(제목 하나와 그 아래 글, 첫 제목 앞의 글은 `""`)마다 하나다. editor가 고친 칸은 통째로 editor의 것이 된다. 칸은 늘 editor의 글로 시작하고 그 뒤가 agent가 덧붙인 글이다.
  - agent는 `mine`에 든 글을 빼거나 바꾸지 못하고 그 칸 뒤에 덧붙이기만 한다. 다시 읽은 뒤에도 같다. `mine`이 있는 문서는 지우지 못한다. 합치거나 올리면 `mine`도 따라간다.
  - 마지막 줄이 editor가 지운 것이면 agent는 그 이름을 다시 쓰지 못한다. editor가 다시 적거나 되돌리면 풀린다.
  - 파일을 직접 고치거나 지운 것은 runtime이 다음에 그 문서를 읽거나 쓸 때 마지막 `text`와 견주어 알아보고 editor가 한 것으로 적는다. 기록이 없던 때의 문서는 `.seen`과 견준다. 고쳐져 있으면 어디를 고쳤는지 알 수 없어서 모두 editor의 글로 본다.
- 지난 clip은 streamer마다 한 번 읽는다(ADR-0028). memory에 문서가 있는지는 보지 않는다. `past_clips.json`의 `source`는 clip을 맡은 source id이고(받지 못했거나 clip이 없으면 null) `read`는 끝까지 넘겨 읽었는지다.
  - `read`이고 그 source의 piece를 읽기 시작했거나 그 source에서 적은 streamer memory가 있으면 다음 source에서는 받지도 읽지도 않는다. 그 전에 멈췄으면 이어서 찾을 때나 다음 source를 찾을 때 읽는다.
  - 이 파일이 없던 때에 찾은 streamer도 다음에 찾을 때 한 번 읽는다. streamer memory의 자리가 바뀌어 빈 memory로 시작하기 때문이다.
- about은 memory 문서가 아니다. 머리와 정해 둔 칸이 없고, 목차와 raw와 MCP 도구에 나오지 않는다.
- candidate 파일은 머리(`---` 사이)에 `name`, `lines`(transcript 줄 범위, 예: `12~15`)가 있고, 있으면 `title`(제목 한 줄. 다 찾은 뒤에 `title_candidates`로 붙이고 candidate를 고쳐 써도 남는다. 칸이 없는 옛 candidate도 읽힌다), `group`(비슷한 candidate끼리 묶은 이름 한 줄. 다 찾은 뒤에 `group_candidates`로 붙이고 고쳐 써도 남는다), `unsure`(넣을지 망설였으면 `망설임`. 이 줄이 없는 candidate가 highlight다. 처음 쓸 때 정해지고 고쳐 써도 남는다. 다 찾은 뒤 `sift_candidates`가 다시 정하고, editor가 넣어 달라고 하면 `accept_candidates`로 지운다. editor가 줄을 지워도 된다), `sifted`(방송 전체에 놓고 걸렀거나 editor가 받아들였으면 `정함`. 거르기가 다시 돌리지 않는다), `quote`(인용), `people`(나오는 사람: memory `person` 문서 이름, 쉼표로 가른다. 짐작이라 모르면 비운다. 칸이 없는 옛 candidate도 읽힌다. `merge_memory`로 문서를 합치면 이 이름도 바뀐다), `used`(editor의 판정: `씀`이나 `뺌`)가 있다. 전에(`CONTRACT_VERSION` 8까지) 찾은 candidate에는 `tags`, `scores`, `no_match`, `rank`가 남아 있을 수 있다. runtime은 이것을 읽지 않고, 파일을 고쳐 쓸 때 그 줄을 그대로 옮겨 적는다(ADR-0025). `time`과 `link`는 runtime이 줄 범위에서 채워 보여 주려고 적을 뿐 읽지 않는다. 본문은 candidate 템플릿의 칸(`## 칸 이름`)을 다 채운다. memory처럼 템플릿 파일에서 칸을 읽어 검사하고, 옆의 `.seen`으로 editor가 고친 파일을 덮어쓰지 않는다. 나눠 읽을 때 `reader`를 준 agent의 읽은 표시는 `.seen.<reader>`로 따로 두어서, 다른 agent가 쓰거나 고친 candidate를 읽지 않고 덮지 못한다(ADR-0015). `.seen-runtime`은 그런 candidate의 칸이나 링크를 runtime이 고쳤을 때의 표시이고, `.seen-edited`는 editor가 직접 고친 것을 agent가 다시 읽었다는 표시다. 어느 표시와도 맞지 않거나 `.seen-edited`가 있으면 editor가 고친 것으로 보고 거르기가 바꾸지 않는다. candidate 이름에는 `.md.seen`을 넣지 않는다(읽은 표시 파일과 이름이 겹친다). candidate 폴더에서 이름에 `.md.seen`이 든 파일은 읽은 표시로 보고 candidate 목록에 넣지 않는다. 이름이 같은 candidate가 이미 있는데 줄 범위가 겹치지 않으면 다른 scene으로 보고 쓰지 않는다(여러 agent가 다른 scene에 같은 이름을 붙였을 때 앞 candidate를 잃지 않도록). 머리를 읽을 수 없게 된 candidate 파일은 건너뛰고, 어느 파일인지를 진행 상황(`read_progress`)과 raw의 `broken`에 알려 준다.
- number(ADR-0026)는 runtime이 붙이고 파일에 적는다. MCP 도구가 주고받는 것에는 나오지 않는다.
  - source number는 `source.json`의 `number`다. 넣은 순서로 붙는다. number가 없던 때 넣은 source는 폴더가 생긴 순서로 붙인다.
  - candidate number는 candidate 파일의 머리 끝에 있는 `number: 3` 줄이다. piece를 다 읽고 모든 candidate를 거르면(`sift_candidates`) 시간 순으로 한 번에 붙고, 고쳐 써도 남는다. 그 뒤에 더한 것은 맨 뒤 number를 받는다. 전에 다 찾은 source는 웹에서 처음 열 때 붙는다.
  - 마지막으로 준 number는 `last_number`에 있다(숫자 하나). candidate나 source를 지워도 그 number를 다시 쓰지 않는다. 이 파일을 지우면 남아 있는 것 중 가장 큰 number부터 다시 센다.
- candidate 구간에서 잰 숫자(`measures.jsonl`에서 모은 것)는 파일에 적지 않고 읽을 때 runtime이 낸다. 옛 작업 폴더에 있는 `templates/rubric/`은 이제 만들지도 읽지도 지우지도 않는다.
- 목차는 파일로 두지 않고 읽을 때마다 문서의 머리에서 만든다.
- 여러 agent가 piece를 나눠 읽을 때(ADR-0015) piece는 `claims/<piece 번호>` 파일을 없을 때만 만들어서 맡는다. 그래서 같은 piece를 둘이 맡지 못한다. 맡은 piece는 summary tree의 맨 아래 마디가 그 줄을 다 덮으면 읽은 것이고, 그 전에는 읽는 중으로 본다. 맡은 agent가 죽어도 파일은 남고, 다른 agent가 번호를 줘서 넘겨받으면 이름이 바뀐다.
- candidate 폴더, memory 폴더(source, streamer, editor), about이 있는 streamer 폴더에는 잠금 파일 `.lock`이 생긴다. runtime이 문서를 읽고 고쳐 쓰는 동안 잡아서, 여러 agent(스레드든, agent마다 따로 띄운 runtime이든)의 쓰기가 섞이지 않게 한다. 도는 중이 아닐 때만 지워도 된다(도는 중에 지우면 잠금이 둘로 갈려 쓰기가 섞일 수 있다).
- runtime은 파일을 `<이름>.<프로세스>.<스레드>.part`에 다 쓴 뒤 바꿔 끼운다. 쓰다 죽으면 `.part` 파일이 남을 수 있고, 지워도 된다.
- filter는 파일 하나라 복사해서 남에게 건넨다. 받은 것을 `filters/`에 넣으면 그대로 돈다. 1·2단계에서 만든 작업 폴더에는 `filters/`와 `filtered/`가 없고, 처음 저장하거나 돌릴 때 생긴다.
- `find/`는 웹에서 찾기를 시켰을 때만 생긴다. 도는 중이 아니면 지워도 찾은 것은 그대로고, 멈춘 까닭과 제목만 잃는다.
- `chat_folders.json`은 지난 대화를 넣는 폴더의 `{id, name}` 목록이고 적힌 차례가 보이는 차례다. 폴더를 만들었을 때만 생긴다. 지워도 대화는 남는다. 대화가 어느 폴더에 있고 고정됐는지는 대화 파일의 `folder`, `pinned`다.
- `chats/`는 웹에서 채팅을 했을 때만 생긴다. 답이 나오는 중이 아니면 지워도 되고, 그 대화와 되돌릴 것만 잃는다. `<대화 id>.changes.jsonl`의 한 줄은 바꾼 것 하나이고 `id`, `turn`(대화의 몇 번째 말이 바꿨나, 0부터), `text`(무엇을 바꿨는지 한 줄), 되돌렸으면 `undone`이 있다. candidate면 `source`, `was`와 `to`(candidate 이름마다 바꾼 칸의 전과 뒤), `comments`(같이 남긴 comment의 id), page면 `page`, `was`(새로 만든 page면 없다), `to`(글 전체)가 더 있다.
- `pages/`는 웹에서 page를 만들었을 때 생긴다. 파일을 직접 고치거나 넣어도 웹에 보인다. 웹은 마지막으로 본 글과 파일이 다르면 덮어쓰지 않고 알린다. 지운 page는 `.trash/`로 옮겨지고 저절로 비우지 않는다. 되살리려면 `page.md`를 `pages/`로 옮기고, 다 필요 없으면 `.trash/`를 지워도 된다. MCP 도구에는 page가 나오지 않는다.
- page 이름의 `/`와 `\`는 `∕`(U+2215)와 `＼`(U+FF3C)로 바꿔 파일 이름에 쓴다. 점으로 시작하는 이름과 `pages/` 밖을 가리키는 심볼릭 링크는 받지 않는다.
- `side_folders.json`은 `{source, page}`이고 저마다 `{folders, folder, order}`다. `folders`는 폴더의 `{id, name}` 목록이고 적힌 차례가 보이는 차례다. `folder`는 source id나 page의 자리마다 들어 있는 폴더의 id이고(맨 위 page만), `order`는 순서다. 폴더를 만들거나 순서를 바꿨을 때만 생긴다. number, raw, source와 page의 파일에는 폴더와 순서를 적지 않는다. 적힌 source나 page가 없어졌으면 건너뛰고, 이 파일이 깨졌으면 폴더 없이 보이며 덮어쓰지 않는다. 지우면 폴더와 순서만 없어진다. 접은 것은 브라우저에 둔다.
- source id와 summary tree 마디 id는 파일 이름이 되므로 `/`, `\`, `..`를 받지 않는다. filter 이름도 그렇다. 채널 id로 만든 폴더 이름과 memory 문서 이름은 `/`를 `∕`(U+2215)로, `\`를 `＼`(U+FF3C)로 바꿔 파일 이름에 쓴다(`..`와 빈 이름은 받지 않는다).

## chat의 열

`chat.jsonl` 한 줄은 `time`(source의 재생 시각, 초), `author`(닉네임, 없으면 시청자 id), `text`, `amount`다. `amount`는 후원 크기이고 후원이 아니면 `null`이다. 단위가 플랫폼마다 달라서 치지직은 원, 숲은 별풍선 개수다(`docs/platforms/names.md`). `amount`가 없는 옛 파일도 그대로 읽는다.

## 잰 숫자

`measures.jsonl`은 runtime이 transcript를 마칠 때와 transcript, chat, 소리 파일이 바뀐 뒤 signal을 다시 계산할 때 쓴다(`konuri.materials.signals`). 한 줄이 30초 창 하나다. 평소값은 앞뒤 10분의 움직이는 중앙값이다(ADR-0013).

| 열 | 뜻 |
|---|---|
| `start`, `end` | 창의 scene 시각(초). chat은 scene보다 늦으니 chat 시각에서 25초 당겨 센다. 후원은 scene의 원인이라 당기지 않는다 |
| `chatters`, `chatters_usual` | chat을 올린 사람 수(창 안에서 한 사람은 한 번)와 그 평소값 |
| `donations`, `donations_usual` | 후원 건수와 그 평소값 |
| `donation_amount` | 창 안 후원 크기의 합. 단위는 `chat.jsonl`의 `amount`와 같다 |
| `donation_size_usual` | 창 앞뒤 10분 안 후원 하나의 보통 크기(중앙값). 근처에 후원이 없으면 `null` |
| `loudness`, `loudness_usual` | 창에서 가장 큰 1초의 크기(dBFS, 소리가 없으면 -100)와 그 평소값 |

chat이 없는 source는 chat과 후원 열이 `null`이고, 소리가 끝난 뒤의 창은 소리 열이 `null`이다.
