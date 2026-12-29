# konuri

**editor**가 **source**에서 쓸 만한 **scene**을 빨리 찾도록 돕는 도구의 말. 말은 영어이고 코드와 raw의 이름과 같다. 설명하는 글은 한국어다(2026-12-18 주인 결정, #115).

## Language

### 사람

**editor**:
**source**를 편집해 영상을 만드는 사람. konuri를 쓰는 사람이다.
_Avoid_: 편집자, 사용자, 유저

**streamer**:
**source**가 방송일 때 그 방송을 한 사람.
_Avoid_: 스트리머, BJ, 방송인, 크리에이터

### source와 raw

**source**:
**editor**가 konuri에 넘기는 편집할 원본. 영상 주소나 영상 파일 하나이고, 방송 다시보기에 한정되지 않는다.
_Avoid_: 원고, 다시보기, 영상, VOD

**scene**:
시작 시각과 끝 시각이 있는 **source**의 한 구간.
_Avoid_: 장면, 클립, 구간, 컷

**topic**:
**source** 안에서 한 가지 이야기가 이어지는 덩어리.
_Avoid_: 주제, 챕터, 토픽, 코너

**raw**:
konuri가 **source** 하나에서 찾은 것을 빠짐없이 닿게 하는 값이고, konuri의 일은 여기까지다. source마다 JSON 파일 하나이고 **runtime**이 **candidate** 파일에서 만든다. **candidate** 전부, 방송의 흐름(**summary tree**), **memory** 문서가 들어가고, source 폴더에 이미 있는 **transcript**, **chat**, **runtime**이 잰 숫자, 캡처, 소리는 베끼지 않고 가리킨다. 받는 쪽은 source 폴더를 통째로 받는다. 사람이 읽는 문서가 아니다. 원하는 것만 받으려면 **filter**를 건다(ADR-0018, ADR-0019, ADR-0020).
_Avoid_: 정리, 요약, 리포트, 하이라이트 목록

**filter**:
**editor**가 **raw**에서 원하는 것만 받으려고 적어 두는 것. SQL SELECT 문 하나이고 **raw**의 key 이름을 그대로 쓴다. 어떤 **candidate**를, 어떤 key만, 어떤 순서로 받을지를 정한다. **runtime**이 filter와 **raw**를 보고 결과 JSON을 쓰고, konuri의 **runtime**이 하는 일은 거기까지다. 고르는 것은 filter이고 konuri는 추려 주지 않는다. **plugin**이 아니다(ADR-0020, ADR-0021).
_Avoid_: 필터, 형식, 뷰, 쿼리, 템플릿

**candidate**:
**agent**가 **source**를 읽으면서 쓸 만할 수 있다고 따로 적어 둔 **scene**. 하나에 파일 하나이고, 무슨 일인지, 왜 재미있는지, **evidence**, 앞뒤를 정해진 칸에 적는다. 누가 나오는지는 짐작해 적고, 적지 않았으면 비어 있다(아무도 안 나오는 것과 짐작하지 못한 것을 가르지 않는다). 따로 잘라도 될지 망설인 것도 버리지 않고, 망설였다는 표시(`unsure`)와 그 까닭을 적어 넣는다.
_Avoid_: 후보, 하이라이트 후보, 픽

**highlight**:
따로 잘라도 될 **scene**. 망설였다는 표시(`unsure`)가 없는 **candidate**다. **source**를 다 읽은 뒤 **agent**가 전체에 놓고 다시 정한다(ADR-0025). **editor**가 넣어 달라고 하면 표시를 지워 highlight로 만든다. 전에는 **rubric**의 큰 갈래(category) **score**가 2 이상인 것만이었다.
_Avoid_: 하이라이트, 클립, 명장면

**group**:
한 **source**에서 비슷한 **candidate**끼리 묶은 것. 망설인 것도 같이 묶는다. 이름은 **agent**가 그 **source**를 보고 자유롭게 짓는다. 안에서는 시간 순이고 group끼리 순위가 없다(ADR-0025).
_Avoid_: 묶음, 갈래, 종류, category

**title**:
**candidate**에 붙이는 짧은 한 줄. 망설인 것에도 붙인다. **editor**가 이것만 보고 무슨 **scene**인지 알고 고른다. **agent**가 **source**를 다 읽은 뒤에 짓는다. **candidate**의 이름(`name`)은 따로 있고 그대로 둔다. 이름은 candidate를 가리는 말이라 겹치지 않고, title은 겹칠 수 있다(`docs/bench/titles.md`).
_Avoid_: 제목, 이름, 헤드라인

**evidence**:
**candidate**가 재미있다고 볼 사람의 반응. **chat**, 후원, 소리, **streamer**가 직접 짚은 말, **editor**의 기준이 있다. **runtime**이 그 구간에서 잰 숫자가 같이 붙는다.
_Avoid_: 근거, 증거, 이유

**tag**:
**candidate**가 무엇에 대한 **scene**인지 적은 짧은 말(벌칙, 노래, 게임 이름). **agent**가 자유롭게 만들어 붙인다. 어떻게 재미있는지는 **rubric**이 맡는다.
_Avoid_: 태그, 라벨, 카테고리

**rubric**:
**candidate**가 어떻게, 얼마나 재미있는지 매기는 기준. 큰 갈래(category: 웃김, 사건, 케미, 이야기) 아래에 작은 항목(item)이 있고, 항목 하나에 파일 하나다. **editor**가 파일을 더하거나 고친다. 새 기준에서는 없어진다(ADR-0025).
_Avoid_: 채점 기준, 루브릭, 테스크, 평가 지표

**score**:
**agent**가 **rubric**의 항목마다 **candidate**에 매기는 0~3. 큰 갈래의 score는 작은 항목 가운데 가장 높은 것이다. **runtime**이 잰 숫자와 합치지 않는다. **piece**를 나눠 읽을 때 3점은 다 모은 뒤에 **main agent**가 매긴다. 새 기준에서는 없어진다(ADR-0025).
_Avoid_: 점수, 스코어, 등급, 순위

**clip**:
플랫폼에서 시청자나 **streamer**가 방송의 한 구간을 잘라 올린 짧은 영상. konuri가 만드는 것이 아니다. 그 **source**에서 나온 clip은 **candidate**가 **scene**을 얼마나 잡는지 잴 때 정답으로 쓰고, 다른 날 방송의 clip은 **memory**를 채우는 데 쓴다. **scene**이나 **highlight**를 이렇게 부르지 않는다.
_Avoid_: 클립

**memory**:
**agent**가 **scene**이 왜 재미있는지 설명할 수 있도록 쌓아 두는 문서 모음. 문서 하나에 사실 하나이고, 종류(`person`, `term`, `criteria`, `thread`)와 한 줄 설명이 붙으며, 문서끼리 `[[이름]]`으로 이어진다. **agent**가 읽으면서 쓰고 고친다. 자리가 셋이다.
_Avoid_: 메모리, 스트리머 메모, 위키, 백그라운드, 프로필

**streamer memory**:
**streamer** 한 명에 대한 **memory**. 사람, 그 방송에서만 쓰는 말, 그 채널에서 **clip**이 되는 것, 방송을 넘어 이어지는 이야기가 쌓인다.
_Avoid_: 스트리머 메모리

**editor memory**:
**editor**가 원하는 것을 적은 **memory**. **editor**가 쓴 **candidate**와 뺀 **candidate**, 그 까닭이 쌓인다. **streamer**마다 따로 둔다.
_Avoid_: 편집자 메모리

**source memory**:
**source** 하나를 읽는 동안만 이어지는 것을 적은 **memory**. 다 읽으면 다음 방송에도 쓸 것만 **streamer memory**로 올린다.
_Avoid_: 원고 메모리

### materials

**materials**:
**runtime**이 **source**에서 뽑아낸 것. **transcript**, **chat**, 화면 캡처, 소리를 말로 적은 것이 있고 모두 source의 시각이 붙는다.
_Avoid_: 재료, 데이터, 소스

**transcript**:
**source**의 말을 시각과 함께 글로 옮긴 **materials**.
_Avoid_: 받아쓰기, STT, 스크립트, 대본

**captions**:
플랫폼이 영상에 붙여 둔 글(사람이 올린 것, 자동으로 만든 것). **transcript**가 아니라 가져온 것이고, 유튜브 source만 받는다. 켜면 **transcript** 대신 쓴다.
_Avoid_: 자막, 트랜스크립트

**chat**:
**source**가 방송일 때 시청자가 남긴 글. source의 재생 시각이 붙은 **materials**다.
_Avoid_: 채팅, 댓글, 챗

**reference**:
**source** 밖에서 가져와 **candidate**를 쓸 때 같이 읽는 정보. 예: **streamer**가 X에 올린 글.
_Avoid_: 참고 자료, 외부 데이터, 컨텍스트

**piece**:
**agent**가 한 번에 읽는 **materials**의 한 덩어리. 번호 붙은 **transcript** 줄, 줄인 **chat**, **signal**이 들어 있다.
_Avoid_: 조각, 청크, 세그먼트

**signal**:
**runtime**이 **materials**에서 계산해 **piece**에 붙이는 힌트. 사람이 반응한 흔적(chat이 몰림, 후원, 소리가 커짐)을 알려 줄 뿐 **highlight**를 정하지 않는다.
_Avoid_: 신호, 점수, 지표, 피처

**summary tree**:
**agent**가 **piece**를 읽으며 쌓는 층층의 요약. 마디(node)마다 덮는 **transcript** 줄 범위가 있어 원문까지 내려갈 수 있다. **candidate**는 여기에 적지 않고 따로 쌓는다. **raw**에서는 방송의 흐름(`flow`)이다.
_Avoid_: 요약 나무, 색인, 메모, 요약본

### konuri의 부분

**runtime**:
**source**를 처리하고 **candidate**, **memory**, **raw**를 보관하고 **filter**를 돌리는 konuri의 본체. MCP 같은 창구와 웹이 여기에 붙는다.
_Avoid_: 런타임, 서버, 백엔드, 코어

**agent**:
**editor**가 konuri에 연결해 쓰는 AI. **materials**를 읽고 **candidate**를 쓰는 판단을 맡는다. **editor**가 직접 켜거나, 웹이 **editor**의 컴퓨터에 깔린 것을 대신 켠다(ADR-0023).
_Avoid_: 에이전트, AI, 모델, 봇, 어시스턴트

**main agent**:
**piece**를 여럿이 나눠 읽을 때 **editor**와 말하며 일을 나눠 맡기고 모으는 **agent**.
_Avoid_: 메인 에이전트, 메인

**piece agent**:
**main agent**가 띄워 **piece**를 읽게 한 **agent**.
_Avoid_: 조각을 맡은 에이전트, 서브 에이전트

**plugin**:
konuri에 끼우는 확장. **raw**를 뽑는 쪽의 자리는 **source** 가져오기, **materials** 뽑기, **reference** 세 가지다. 읽고 판단해야 해서 **filter**의 SQL로 못 하는 줄 세우기도 plugin의 일이고, 그 자리는 아직 없다(2026-12-29 주인 결정). **raw**를 받아 보여 주는 쪽(**filter**, 웹)은 plugin이 아니다(ADR-0020).
_Avoid_: 플러그인, 확장, 애드온, 모듈

## 옛 말

2026-12-18 전의 문서(PRD, ADR, `docs/bench/`)와 MCP 절차의 글(에이전트가 읽는 프롬프트, candidate 템플릿, rubric 항목 이름), 코드의 주석은 옛 한국어 말을 그대로 쓴다. 절차의 글을 바꾸면 찾는 것이 달라질 수 있어서다(ADR-0007). 옛 말을 만나면 이 짝으로 읽는다.

| 옛 말 | 새 말 |
|---|---|
| 편집자 | editor |
| 스트리머 | streamer |
| 원고 | source |
| 장면 | scene |
| 주제 | topic |
| 후보 | candidate |
| 하이라이트 | highlight |
| 제목 | title |
| 근거 | evidence |
| 태그 | tag |
| 채점 기준 | rubric |
| 점수 | score |
| 클립 | clip |
| 메모리 | memory |
| 스트리머 메모리 | streamer memory |
| 편집자 메모리 | editor memory |
| 원고 메모리 | source memory |
| 재료 | materials |
| 받아쓰기 | transcript |
| 자막 | captions |
| 채팅 | chat |
| 참고 자료 | reference |
| 조각 | piece |
| 신호 | signal |
| 요약 나무 | summary tree |
| 런타임 | runtime |
| 에이전트 | agent |
| 메인 에이전트 | main agent |
| 조각을 맡은 에이전트 | piece agent |
| 플러그인 | plugin |
| 정리 | (없어졌다. 지금은 raw) |
