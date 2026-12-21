# PRD: 3단계 - filter와 웹

이 문서의 말은 `GLOSSARY.md`를, 결정의 이유는 `docs/adr/`를 따른다. 2026-12-18~21 그릴링에서 주인이 정한 것을 옮겼다. 이슈 트래커에는 #128로 올라가 있고, 하위 이슈는 "이슈"에 있다. 2단계는 [PRD 0002](0002-stage-2-digest-document-and-cloud-transcription.md)에 있고 `v0.3.0`으로 냈다(2026-12-18).

## 문제

2단계가 끝나 source 하나에서 찾은 것이 raw(JSON 파일 하나)로 나온다. 그런데 raw를 받아 쓰는 길이 없다.

- **주인이 아닌 editor가 깔면 볼 것이 없다.** 나오는 것은 JSON 하나와 "agent에게 말로 묻기"뿐이다. 합방 source(5.3시간)의 raw에는 candidate가 99개 있고 방송의 68%를 덮는다. 이 가운데 무엇을 볼지는 editor마다 다른데, 원하는 것만 받는 길이 없다.
- **raw로 무언가를 만들어 본 적이 한 번도 없다.** 2단계는 raw에 담긴 것을 보고 "쓸 만하다"고 했을 뿐이다([기록](../bench/raw.md)의 "하지 않은 것").
- **2단계가 뒤로 미룬 "형식 plugin 자리와 첫 형식"이 정해지지 않았다.** 정리 문서의 모양을 시안으로 정하려던 것은 두 번 안 됐다(#100).

그릴링에서 세션은 처음에 주인의 편집 방식을 물어 형식 하나를 짜려고 했고, 3점만 먼저 올리는 목록을 권했다. 주인이 둘 다 거뒀다(2026-12-19): konuri는 scene을 몇 개로 추려 주지 않고, 한 사람의 편집 방식에 맞추지 않는다. 다른 사람도 써야 하고, 그래서 raw를 만들었다. 주인이 말한 plugin도 형식을 만드는 것이 아니라 raw를 뽑는 알고리즘 쪽의 확장이었다(2026-12-21).

## 해결

1. **filter.** editor가 raw에서 원하는 것만 받는다. filter는 SQL SELECT 문 하나이고 raw의 key 이름을 그대로 쓴다. 어떤 candidate를, 어떤 key만, 어떤 순서로 받을지를 적는다. runtime이 filter와 raw를 보고 결과 JSON을 쓴다. konuri의 runtime이 하는 일은 여기까지다([ADR-0020](../adr/0020-konuri-stops-at-the-filter-result.md), [ADR-0021](../adr/0021-a-filter-is-one-sql-select.md)).
2. **웹.** editor 컴퓨터에서만 뜨는 화면 하나다. source를 고르고, filter를 Notion의 필터처럼 만들고, SQL로 보고 고치고, 결과를 본다. 웹은 runtime 안이 아니라 결과를 받는 쪽이다([ADR-0022](../adr/0022-web-is-a-local-receiver.md)).

konuri는 형식을 정해 주지 않고 scene을 추려 주지 않는다. 고르는 것은 editor의 filter다.

## 사용자 이야기

"받는 사람"은 결과 JSON을 받아 무언가를 만드는 사람이다(자기 도구, 봇, 화면을 코드로 짜는 사람). "editor"는 코드를 짜지 않고 agent나 웹을 쓰는 사람이다.

### filter

1. editor로서, raw에서 내가 원하는 candidate만 받고 싶다. 99개를 다 읽지 않도록.
2. editor로서, candidate마다 내가 원하는 key만 받고 싶다(예: 시각, 링크, 인용). 쓰지 않는 것이 섞이지 않도록.
3. editor로서, 받는 순서를 내가 정하고 싶다(시간순, score순, 잰 숫자순).
4. editor로서, Notion의 필터에 있는 조건을 다 쓰고 싶다: 글(같다, 들어 있다, 시작한다, 끝난다), 숫자(같다, 크다, 작다), 참·거짓, 여러 값(들어 있다, 들어 있지 않다), 비어 있다·비어 있지 않다. 조건이 모자라서 기다리지 않도록.
5. editor로서, 조건을 "그리고"와 "또는"으로 묶고 묶음을 겹쳐 쓰고 싶다.
6. editor로서, agent에게 말로 하면("케미 2점 이상만, 시각이랑 인용만") agent가 filter로 적어 저장해 주기를 바란다. SQL을 내가 쓰지 않도록.
7. editor로서, 저장한 filter를 이름으로 불러 다른 source에도 그대로 쓰고 싶다. 같은 말을 다시 하지 않도록.
8. editor로서, 다른 editor가 만든 filter 파일을 받아 내 작업 폴더에 넣으면 그대로 돌기를 바란다.
9. editor로서, 남이 준 filter를 돌려도 내 작업 폴더가 바뀌지 않기를 바란다.
10. editor로서, filter가 틀렸으면(없는 열, 잘못된 SQL) 무엇이 틀렸는지 알고 싶다. 고쳐서 다시 돌리도록.
11. editor로서, candidate를 고치거나 씀·뺌을 남긴 뒤 filter를 돌리면 그것이 결과에 들어 있기를 바란다. raw를 다시 만들라고 따로 말하지 않도록.
12. editor로서, 나오는 사람이 비어 있는 candidate를 넣을지 뺄지를 조건으로 정하고 싶다.
13. editor로서, 화면의 조건으로 안 되는 것(구간이 60초 넘는 것, 구간의 chat에 어떤 말이 많이 나온 것)은 SQL로 쓰고 싶다.
14. editor로서, filter를 돌리는 데 모델을 부르지 않기를 바란다. 몇 번을 돌려도 돈이 들지 않고 같은 결과가 나오도록.
15. 받는 사람으로서, 결과를 JSON 파일 하나로 받고 싶다. 내 코드가 읽도록.
16. 받는 사람으로서, 결과의 candidate가 raw와 같은 key 이름과 값을 쓰기를 바란다. raw를 읽는 코드로 결과도 읽도록.
17. 받는 사람으로서, 결과에 어느 source의 무엇을 어떤 filter로 거른 것인지, 전체 candidate 가운데 몇 개가 남았는지가 적혀 있기를 바란다.
18. 받는 사람으로서, 결과에 없는 것(방송의 흐름, memory, rubric, 구간의 transcript와 chat)은 같은 source 폴더에서 닿기를 바란다.
19. 받는 사람으로서, filter에 쓸 수 있는 열과 함수를 문서 하나에서 읽고 싶다. 예시 filter와 함께.
20. 주인으로서, konuri가 scene을 기본으로 추리지 않기를 바란다. 고르는 것은 editor의 filter이도록.

### 웹

21. editor로서, 명령 하나로 내 컴퓨터에서 화면을 띄우고 싶다. 따로 깔거나 빌드하지 않도록.
22. editor로서, 작업 폴더의 source를 목록에서 고르고 싶다(streamer, 주소, 길이, candidate 수가 보인다).
23. editor로서, 화면에서 조건을 하나씩 더해 filter를 만들고 싶다. key를 고르면 그 key의 종류에 맞는 조건이 나온다.
24. editor로서, tag나 나오는 사람처럼 값이 정해진 key는 그 source에 있는 값 가운데서 고르고 싶다. 글자를 틀리지 않도록.
25. editor로서, 어떤 key를 볼지와 순서를 화면에서 고르고 싶다.
26. editor로서, 조건을 바꾸면 결과를 바로 보고 싶다. 저장하기 전에 맞는지 알도록.
27. editor로서, 만든 filter를 이름을 붙여 저장하고 다음에 골라 쓰고 싶다.
28. editor로서, 지금 filter가 어떤 SQL인지 보고, 그 SQL을 고쳐 돌리고 저장하고 싶다.
29. editor로서, 손으로 고친 SQL이 화면의 조건으로 보일 수 없는 모양이면 그렇다고 알고 싶다. 조건이 사라진 줄 알지 않도록.
30. editor로서, 결과의 시각을 누르면 source 영상이 그 시각에 열리기를 바란다. 읽고 나서 여는 것은 source 영상이라서.
31. editor로서, 화면에서 본 결과를 JSON 파일로 받고 싶다. 다른 도구에 넘기도록.
32. editor로서, 화면이 내 컴퓨터 밖에서는 열리지 않기를 바란다. candidate의 글과 인용이 밖으로 나가지 않도록.
33. editor로서, agent가 저장한 filter를 화면에서 열고, 화면에서 저장한 filter를 agent가 쓰기를 바란다. 둘이 같은 것이도록.

### 확인

34. 주인으로서, 합방 source에서 예시 filter를 돌린 결과와 화면을 직접 보고 싶다. 주인이 아닌 editor가 쓸 만한지 내가 판단하도록.
35. 주인으로서, README만 보고 filter를 돌리고 화면을 띄울 수 있는지 보고 싶다. 다른 사람이 따라 할 수 있도록.

## 구현 결정

### 구성 요소

`web`이 새로 생겨 일곱이 된다.

| 이름 | 3단계에서 바뀌는 것 |
|---|---|
| contract | filter와 결과 JSON의 모양이 더해진다. `CONTRACT_VERSION`을 6으로 올린다 |
| runtime | candidate를 SQL로 묻는 표, filter를 저장하고 읽는 것, filter를 돌려 결과를 쓰는 것 |
| mcp | filter를 저장하고, 읽고, 돌리는 도구. 절차의 "editor와 이어 가기"에 filter를 한 줄 더한다 |
| web | 새로 생긴다. editor 컴퓨터에서 뜨는 서버와 화면 하나, 조건과 SQL을 서로 바꾸는 것 |
| materials, platforms, bench | 바뀌지 않는다 |

### filter

ADR-0020과 ADR-0021에 까닭이 있다. 주인이 정한 것과 세션이 기본값으로 채운 것을 나눠 적는다.

주인이 정한 것:

- filter는 raw의 key에 건다. 저장하는 것은 SQL 하나뿐이다. 화면은 그것을 Notion의 필터처럼 보여 준다.
- Notion의 필터에 있는 조건을 처음부터 다 쓸 수 있게 한다. 모자랄 때 늘리지 않는다.
- konuri는 filter와 raw를 보고 결과 JSON을 주는 데까지다. 마크다운으로 내지 않는다.
- 빈 값은 빈 값일 뿐이다. 피하고 싶으면 조건으로 거른다.

세션이 기본값으로 채운 것(주인이 한꺼번에 듣고 그대로 하라고 했다):

- filter 하나는 작업 폴더의 `filters/<이름>.sql`이고 SELECT 문 하나다. source나 streamer에 묶이지 않는다.
- runtime이 raw의 candidate 하나를 `candidates` 표의 한 줄로 올린다. 지금 agent가 쓰는 읽기 전용 SQL(ADR-0013)의 장치를 그대로 쓴다: SELECT만 되고, 시간 제한이 있다. 그 source의 `chat`, `transcript`, `measures` 표도 같이 쓸 수 있다.
- 열 이름은 raw의 candidate key 이름이다.
  - 값이 하나인 key(`name`, `start`, `end`, `link`, `quote`, `rank`, `used`, `highlight`, `unknown`, `node`, `file`, `no_match`)는 그대로다. 참·거짓은 1과 0, 없는 값은 `NULL`이다.
  - 안에 값이 든 key(`categories`, `scores`, `measures`, `sections`, `lines`)는 `categories.케미`, `measures.chat_surge`처럼 점으로 이은 이름의 열로 닿는다.
  - 여러 값이 든 key(`tags`, `people`, `memory`, `candidate_links`)는 어떤 값이 들어 있는지 묻는 함수와 비었는지 묻는 함수로 다룬다.
  - 이름과 함수는 구현하면서 정하고 `docs/filter.md`에 적는다. 그 문서가 맞는 글이다.
- 아래는 모양을 보이려는 예다. 함수 이름은 구현에서 바뀔 수 있다.

```sql
SELECT name, start, "end", link, quote, people
FROM candidates
WHERE "categories.케미" >= 2 AND used IS NOT 0 AND NOT is_empty(people)
ORDER BY start
```

- 결과는 source 폴더의 `filtered/<filter 이름>.json`이다. 2칸 들여써서 쓴다. 담는 것:
  - 결과의 판(`CONTRACT_VERSION`), 만든 시각, source의 정보(raw의 `source` 그대로)
  - 쓴 filter의 이름과 SQL
  - 남은 candidate 수와 전체 candidate 수
  - 걸러진 candidate 목록. SELECT가 고른 열만, SELECT가 정한 순서로
- 결과에서 raw의 key와 이름이 같은 열은 raw의 값 그대로다(목록은 목록, 묶음은 묶음). 점으로 이은 열은 raw처럼 안쪽에 넣는다. 셈해서 만든 열은 붙인 이름 그대로 들어간다.
- 방송의 흐름, memory, rubric, 가리키는 파일은 결과에 넣지 않는다. 같은 source 폴더의 `raw.json`에 있고, 결과에 적힌 경로는 raw처럼 source 폴더에서 센다.
- filter를 돌릴 때 runtime이 raw부터 다시 만든다(모델을 부르지 않는다). 2단계에서 넘어온 둘이 이것으로 풀린다: agent가 판정을 남긴 뒤 raw를 다시 맞추는지에 기대지 않고, transcript나 chat을 다시 받은 뒤에도 결과가 맞는다.
- 결과 파일은 부를 때마다 통째로 다시 쓴다. 직접 고친 결과를 지키지 않는다.
- runtime의 공개 인터페이스에 더하는 것: filter 저장하기, 읽기, 목록 보기, source 하나에 SQL을 돌려 걸러진 candidate 받기(파일을 쓰지 않는다. 화면이 저장 전에 미리 본다), 저장한 filter를 돌려 결과 파일 쓰기.
- MCP에서는 결과 파일의 자리와 개수만 돌려준다. 결과 전체를 agent에게 돌려주지 않는다.
- filter 이름은 파일 이름이 되므로 `/`, `\`, `..`를 받지 않는다. 같은 이름으로 저장하면 덮어쓴다.
- agent가 읽는 절차의 글은 "editor와 이어 가기"에만 한 줄 더한다. 찾는 단계의 글과 `query` 도구의 글은 건드리지 않는다. 글을 바꾸면 찾는 것이 달라질 수 있어서다(ADR-0007).
- konuri는 filter를 미리 넣어 두지 않는다. 예시 filter 두세 개는 `docs/filter.md`에 적는다.

### 웹

ADR-0022에 까닭이 있다.

주인이 정한 것:

- filter 다음에 konuri의 GUI 같은 간단한 웹을 하나 만든다. 3단계에 넣는다.
- 하는 것은 source 고르기, filter를 화면에서 만들고 고치고 저장하기, SQL로 보고 고치기, 결과 보기, 시각을 누르면 source 영상이 열리기다.
- 안 하는 것은 source를 넣고 찾기를 돌리기, candidate를 고치거나 씀·뺌 표시하기, 영상 재생기 넣기, 남에게 서비스로 열기다.

세션이 기본값으로 채운 것:

- `konuri web`으로 띄운다. 지금의 `konuri`(MCP를 띄운다)는 그대로 돈다. 작업 폴더 옵션은 같다.
- 파이썬에 든 서버와 정적 페이지 하나다. 빌드, 프레임워크, 바깥에서 받아 오는 스크립트를 쓰지 않는다. 새 의존성이 없다.
- 이 컴퓨터의 주소(127.0.0.1)에만 묶고, 다른 곳에서 온 요청은 받지 않는다(요청의 `Host`와 `Origin`을 본다). filter를 저장하는 요청이 있어서다.
- 웹은 runtime의 공개 인터페이스만 부른다. 화면이 따로 거르지 않는다.
- 조건의 나무(조건, 묶음, 정렬, 볼 key)와 SQL을 서로 바꾸는 일은 파이썬 쪽에 둔다. 화면은 나무를 그리고 고칠 뿐이다. 그래야 지금 있는 테스트로 본다.
  - 조건에서 SQL로는 늘 된다.
  - SQL에서 조건으로는 화면이 쓰는 모양일 때만 된다. 안 되면 "코드로만 고치는 filter"라고 돌려주고, 화면은 SQL 칸만 보여 준다.
- 조건의 종류는 key의 값에서 정한다: 글, 숫자, 참·거짓, 여러 값. 날짜 조건은 없다(시각은 초라서 숫자다).
- 값이 정해진 key(`tags`, `people`, rubric의 큰 갈래)는 그 source의 raw에 있는 값을 고르게 한다.
- 시각은 `link`가 있으면 그 링크로 연다(플랫폼 주소인 source). 파일 source는 시각만 보여 준다.
- 화면의 모양은 시안으로 고르지 않는다. 돌아가는 화면을 만들어 주인이 보고 고칠 것을 말한다. `DESIGN.md`는 없다. 꾸밈은 읽히는 만큼만 한다.
- 웹이 화면에 주려고 여는 주소는 약속이 아니다.

### 문서

- `GLOSSARY.md`에 **filter**를 올리고 **plugin**의 뜻을 고친다(이 PRD와 같은 PR).
- `docs/raw.md`에 빈 `people`의 뜻을 적는다(같은 PR).
- `docs/filter.md`를 새로 쓴다: 열, 함수, 결과의 모양, 예시 filter. `docs/workspace.md`의 폴더 그림에 `filters/`와 `filtered/`를 더한다. README에 filter와 `konuri web`을 적는다.
- `AGENTS.md`의 범위 이름에 `web`을, 라벨에 `area:web`과 `stage:3`을 더한다(같은 PR).

## 테스트 결정

- 1·2단계와 같다. 좋은 테스트는 밖에서 보이는 동작만 본다. 이음새는 runtime의 공개 인터페이스다.
- filter: candidate 파일, summary tree, transcript, chat, 잰 숫자를 넣고 filter를 돌려 나온 결과 파일을 본다. 볼 것:
  - 조건마다(글, 숫자, 참·거짓, 여러 값, 비어 있다) 맞는 candidate만 남는지
  - "그리고·또는" 묶음과 정렬이 맞는지
  - 고른 열만, raw와 같은 값으로 들어가는지(목록과 묶음도)
  - 점으로 이은 열과 셈해서 만든 열이 들어가는지
  - candidate를 고친 뒤 돌리면 따라 바뀌는지(raw를 따로 만들지 않아도)
  - 고치는 SQL이 거절되는지, 없는 열과 잘못된 SQL이 무엇이 틀렸는지 알려 주는지
  - 나오는 사람이 없는 옛 candidate와 chat이 없는 source에서도 되는지
  - 본뜰 것은 지금의 raw 테스트와 `query` 테스트다.
- 조건과 SQL 바꾸기: 조건의 나무를 SQL로 바꿨다가 되돌리면 같은 나무가 나오는지, 그 SQL을 돌리면 조건대로 걸러지는지, 화면이 쓰지 않는 모양의 SQL이 "코드로만"으로 나오는지 본다.
- 웹: 서버를 테스트 안에서 띄워 주소마다 runtime의 결과와 같은 것을 돌려주는지, 다른 곳에서 온 요청을 거절하는지 본다. 화면(자바스크립트)은 테스트하지 않는다. 주인이 본다.
- 테스트와 문서에 실제 시청자 아이디, 닉네임, streamer 이름, 나오는 사람 이름, transcript·captions·chat·댓글의 글, 실제 candidate의 이름과 인용을 넣지 않는다.

## 측정

- 돈 드는 실행은 3단계에 없다. filter와 웹은 모델을 부르지 않는다.
- 확인은 이미 있는 합방 source 폴더(`~/konuri/bench/` 아래)의 복사본에서 한다. 원본은 읽기만 한다.
- 찾는 힘은 3단계에서 재지 않는다. 찾는 단계의 글과 코드를 건드리지 않는다.

## 범위 밖

미루면 무엇을 잃는지를 따져 넣지 않은 것이다.

- **scene을 몇 개로 추려 주는 것, 기본으로 보여 줄 수를 줄이는 것.** konuri에 없다(2026-12-19 주인 결정). 고르는 것은 editor의 filter다.
- **한 사람의 편집 방식에 맞춘 형식, 정리 문서, 마크다운으로 내기, 이야기처럼 풀어 쓴 글.** konuri는 결과 JSON까지다(ADR-0020). 풀어 쓴 글은 모델이 써야 한다.
- **형식을 만드는 plugin 자리.** 만들지 않는다. 주인이 말한 plugin은 raw를 뽑는 알고리즘 쪽의 확장이다.
- **알고리즘을 바꿔 끼우는 새 plugin 자리.** 지금 바꿔 끼우려는 사람이 없다. 미뤄도 지금 있는 자리 셋과 transcript 엔진·모델 옵션은 그대로다.
- **API와 봇, 웹에서 source를 넣고 찾기를 돌리는 것.** runtime이 모델을 직접 불러야 해서 ADR-0001을 다시 정해야 한다. 웹은 그것 없이 된다.
- **남이 만든 plugin을 설치하는 방식.** filter는 파일 복사로 나눠 쓴다.
- **reference plugin(streamer의 X 글 등).** 효과를 clip에 대 봐야 하는데 한 번 돌리는 데 정가 28달러쯤이고, 차이가 clip 네댓 곳 안이면 흔들림과 가르지 못한다(ADR-0009).
- **#120과 #125로 바꾼 글이 찾는 것에 미치는지 재기.** 같은 까닭이다.
- **빈 `people`을 "아무도 안 나온다"와 "짐작 못 했다"로 가르기.** 절차의 글을 바꿔야 하고 효과를 가르지 못한다. filter의 조건으로 다룬다.
- **웹에서 candidate를 고치고 씀·뺌을 표시하기.** 고치는 길이 둘이 된다. 지금은 agent에게 말로 한다.
- **영상 재생기, 영상을 자르거나 편집 프로그램으로 넘기는 파일.** ADR-0016 그대로다.
- **날짜 조건.** raw에 날짜가 없다.
- **여러 source를 한 번에 거르기.** filter는 source 하나에 돌린다. 여러 source에 쓰려면 source마다 돌린다. 쓰다가 필요해지면 본다.
- **같은 소리의 transcript 시간이 날마다 흔들리는 것, streamer memory가 쌓여 raw가 커지는 것.** 2단계에서 두기로 했고 바뀐 것이 없다(ADR-0017, ADR-0019).
- **치지직 댓글의 `totalCount`가 받은 수보다 큰 남은 까닭.** 댓글을 쓰지 않기로 해서 알아도 바뀌는 것이 없다.
- **클라우드 transcript.** 2단계에서 하지 않기로 했다(ADR-0017).
- 1·2단계 PRD의 "범위 밖" 가운데 여기서 다시 꺼내지 않은 것은 그대로 범위 밖이다.

## 3단계가 끝난 모습

주인이 아닌 editor가 README를 보고 konuri를 붙여 raw를 받는다. agent에게 말로 하거나 `konuri web`의 화면에서 조건을 더해 자기 filter를 만들고, 원하는 candidate와 key만 든 결과 JSON을 받는다. 화면에서 결과의 시각을 누르면 source 영상이 열린다. 같은 filter를 다음 source에 이름으로 다시 쓰고, 파일로 남에게 건넨다. 합방 source에서 주인이 예시 filter의 결과와 화면을 보고 쓸 만하다고 한다.

## 이슈

| 이슈 | 무엇 | 크기 | 막는 이슈 |
|---|---|---|---|
| #129 | filter를 저장하고 돌려 결과 JSON 받기 | size:l | 없음 |
| #130 | 조건과 SQL을 서로 바꾸기 | size:l | #129 |
| #131 | `konuri web`: source를 고르고 SQL로 걸러 결과 보기 | size:l | #129 |
| #132 | 화면에서 Notion의 필터처럼 filter 만들기 | size:l | #130, #131 |
| #133 | 합방 source에서 filter와 웹을 주인이 확인하기 | size:m | #132 |

#129와 #130에는 `ready-for-agent`가 붙는다. #131, #132, #133은 주인이 화면을 보거나 답해야 해서 붙이지 않는다. 말을 걸 수 있는 세션으로 연다.

## 그 밖에

### 그릴링에서 거둔 것

- 세션의 첫 묶음: 주인이 마지막으로 만든 영상의 길이와 scene 수, 편집점을 넘기는 방식을 물었고, "씀이거나 3점인 candidate만 적은 편집점 목록"을 첫 형식으로 권했다. 주인이 "이 그릴링은 뭘 위해 존재하는 그릴링이야"라고 되물었다. 그 뒤로는 무엇이 konuri의 일이고 어디부터 남의 일인지를 물었다.
- filter는 주인이 낸 생각이다("raw에서 필터 형식으로 정해서 쓸 수 있게 하면 되는 거 아님? 원하는 것만 싹싹으로 받을 수 있잖아").
- filter를 JSON으로 적는 안(주인), JSON 조건과 SQL 둘 다 저장하는 안(세션)을 거쳐 SQL 하나로 정했다.

### 합방 source의 raw(2026-12-19, 숫자만)

#119 뒤의 raw(`~/konuri/bench/raw-119/` 아래)에서 셌다.

- candidate 99개. 구간의 합은 13,049초, 겹침을 걷으면 13,021초로 source 19,207초의 68%다. 구간 하나의 가운데 값은 120초(47~347초)다.
- 큰 갈래 score가 3인 candidate는 14개, 구간의 합은 1,807초다.
- `rank`가 있는 candidate 71개, `used`가 있는 candidate 0개, `people`이 빈 candidate 35개.

### 열린 것

- 열 이름과 함수의 정확한 이름. #129에서 정하고 `docs/filter.md`에 적는다.
- 결과에 구간의 transcript 글이나 chat을 넣어 달라는 쓰임이 나오는지. 지금은 raw처럼 가리킨다. SQL로 `transcript` 표와 묶어 받을 수는 있다.
- 웹에서 candidate를 고치고 판정하는 것이 필요한지. #133에서 주인이 쓰면서 본다.
- 알고리즘 쪽 plugin(찾는 절차, 기본 모델)을 어떻게 열지. 바꿔 끼우려는 사람이 생기면 기획한다.
