# PRD: 웹에서 candidate를 이슈처럼 다루기

이 문서의 말은 `GLOSSARY.md`를, 결정의 이유는 `docs/adr/`(특히 [ADR-0026](../adr/0026-web-handles-candidates-like-issues.md))를 따른다. 2026-12-30과 31일에 주인과 이야기하고 그릴링으로 정한 것을 옮겼고, 31일에 주인이 확정했다(#203). 이슈 트래커에는 #205로 올라가 있다. 6단계와 따로 가는 일이라 단계 번호를 붙이지 않는다.

## 문제

editor는 웹에서 찾은 것을 볼 수만 있다. 거르려면 조건이나 SQL을 적어야 하고, 고치려면 Claude 앱으로 가야 한다. candidate를 짧게 가리킬 방법이 없어 "그 내기 진 scene"처럼 길게 말해야 한다. 쓸지 말지 정한 것과 그 까닭을 적어 둘 곳이 없고, 여러 source의 scene을 모아 영상 하나를 짤 곳도 없다.

## 해결

candidate마다 `#2.3` 같은 number가 붙고, 누르면 GitHub의 이슈처럼 그 candidate의 화면이 열린다. editor는 거기서 영상을 보고, 닫고, comment를 단다. 여러 source의 scene은 마크다운으로 쓰는 page에 모은다. 옆의 채팅에서 Claude에게 말하면 거르고, 고치고, 더 찾고, page에 적어 준다. `/makeClip`을 부르면 완성된 영상이라 생각하고 편집점을 짚어 준다.

## 사용자 이야기

number와 candidate의 화면

1. editor로서, candidate를 `#2.3`으로 짧게 가리키고 싶다.
2. editor로서, 한번 본 number가 늘 같은 scene이기를 바란다. 더 찾거나 고친 뒤에도.
3. editor로서, 망설인 candidate도 number로 가리키고 싶다. 왜 망설였는지 물어볼 수 있도록.
4. editor로서, 전에 찾아 둔 source에서도 number를 쓰고 싶다.
5. editor로서, number를 누르면 영상, 무슨 일인지, 왜 재미있는지를 한 화면에서 보고 싶다.
6. editor로서, 다 본 candidate를 썼는지 안 쓰는지 골라 닫고 싶다. 남은 것만 보도록.
7. editor로서, 닫은 것을 다시 열고 싶다. 잘못 닫아도 잃지 않도록.
8. editor로서, open인지 닫았는지를 색과 모양으로 바로 알고 싶다.
9. editor로서, candidate와 source에 comment를 달고 고치고 지우고 싶다.
10. editor로서, comment를 누가 썼는지와 언제 무엇이 바뀌었는지 시간 순으로 보고 싶다.
11. editor로서, 이 candidate가 어느 page에 적혀 있는지 알고 싶다.
12. editor로서, group, 나오는 사람, 이어지는 candidate를 옆에서 보고 싶다.

page

13. editor로서, 여러 source의 scene을 한 page에 모아 영상 하나를 짜고 싶다.
14. editor로서, page를 내 마음대로 쓰고 아래에 다른 page를 두고 싶다.
15. editor로서, 처음 쓸 때 템플릿을 골라 쓰는 법을 자연스럽게 알고 싶다.
16. editor로서, page에 적은 number 옆에서 title과 상태를 보고 싶다.
17. editor로서, source의 number만 적어도 몇 개를 닫았는지 보고 싶다. 진척도를 따로 세지 않도록.
18. editor로서, `#`을 치면 목록에서 골라 넣고 싶다. number를 외우지 않도록.
19. editor로서, page를 복사해 다른 곳에 붙이면 받은 사람이 영상 링크를 누를 수 있기를 바란다.
20. editor로서, 웹을 열면 마지막에 보던 것이 바로 나오기를 바란다.

채팅

21. editor로서, "노래만 보여 줘"라고 말해서 거르고 싶다.
22. editor로서, "`#12`는 왜 망설였어?", "`#3`이랑 `#7` 비교해 줘"라고 묻고 싶다.
23. editor로서, "`#12` 안 쓸래, 너무 길어서"라고 말하면 닫히고 까닭이 comment로 남기를 바란다.
24. editor로서, 제목을 고치거나 망설인 것을 highlight로 올려 달라고 말하고 싶다.
25. editor로서, Claude가 바꾼 것을 되돌리고 싶다.
26. editor로서, "`#4.` `#6.` 더 뽑아 봐"라고 말하면 그 source만 다시 읽기를 바란다.
27. editor로서, 더 찾은 것을 카드에서 영상으로 보고 골라 넣고 싶다.
28. editor로서, 더 찾는 동안 어디까지 했는지 보고 멈추고 싶다.
29. editor로서, "내기 장면 다 모아서 여기 넣어 줘"라고 말하면 page에 적히기를 바란다.
30. editor로서, Claude가 내가 직접 적은 글을 시키지 않았는데 고치지 않기를 바란다.
31. editor로서, source와 page마다 하던 대화가 남아 있고, 새 대화를 열 수 있기를 바란다.
32. editor로서, 채팅의 model과 effort를 고르고 싶다.
33. editor로서, 내가 말하지 않았는데 사용량이 나가지 않기를 바란다.

plugin과 makeClip

34. editor로서, `/makeClip #2.3 #5.7 복수전 느낌으로`라고 부르면 편집점을 받고 싶다.
35. editor로서, 구간마다 왜 넣거나 덜어내는지 알고 싶다.
36. editor로서, 짚어 준 구간을 이어서 틀어 보고 싶다. 영상을 만들지 않고도 느낌을 알도록.
37. editor로서, makeClip이 하는 말을 열어 고치고, 나만의 plugin을 파일 하나로 더하고 싶다.
38. editor로서, 남에게 받은 plugin이 내 컴퓨터의 다른 것을 건드리지 못하기를 바란다.

체험판

39. 처음 보는 사람으로서, 설치하기 전에 number, 닫기, page를 눌러 보고 싶다.
40. 처음 보는 사람으로서, 채팅은 설치하면 쓸 수 있다는 것을 알고 싶다.

## 구현 결정

### 주인이 정한 것 (2026-12-30, 2026-12-31)

ADR-0026의 "정한 것"이다. 그 가운데 number를 붙이는 때, 채팅의 처음 값, comment에 남길 것과 남기지 않을 것, 미리 보기를 어느 플랫폼부터 할지는 세션이 권하고 주인이 받아들인 것이다.

### 세션이 기본값으로 채운 것

주인이 써 보면 느껴질 것 다섯을 따로 보고 명세를 확정했다.

number

- source의 number는 넣은 순서로 붙고 source 정보에 남는다. candidate의 number는 candidate 파일의 머리에 남는다. source마다 마지막으로 준 number를 따로 적어 두어, 지운 것의 number도 다시 쓰지 않는다.
- "다 찾은 뒤"는 piece를 다 읽고 거르기까지 마친 때다. 전에 찾은 source는 piece를 다 읽었고 찾는 중이 아니면 웹에서 처음 열 때 붙인다. 찾다 멈춘 source에는 붙이지 않고, 다 찾으면 붙는다고 알린다.
- raw의 candidate와 source에 `number`를 더하고 filter의 열로도 쓴다. `CONTRACT_VERSION`을 올린다. open / closed는 지금 있는 `used`를 그대로 쓰고 이름을 바꾸지 않는다.
- comment, page, 채팅은 raw에 넣지 않고 받는 쪽과의 약속으로 두지 않는다.

comment와 page

- comment와 바뀐 기록은 source 폴더에, page와 plugin은 작업 폴더에 파일로 둔다. page는 마크다운 파일 하나이고 아래 page는 폴더로 나뉜다.
- 화면이 마지막으로 본 뒤에 page가 바뀌었으면 덮어쓰지 않고 알린다. 지금 filter와 같다.
- page를 옮기거나 이름을 바꿔도 number는 그대로라 깨지지 않는다. 없는 number는 글자 그대로 보인다.
- `#2.`처럼 문장 끝의 점은 number에 넣지 않는다. 코드 칸 안의 `#2`는 number로 읽지 않는다.

채팅

- 채팅에 쓰는 도구는 채팅으로 띄운 Claude Code에만 준다. 찾는 절차가 받는 도구와 글은 바꾸지 않는다. 도구의 설명도 찾는 동안 읽혀서 찾는 힘이 달라질 수 있다(ADR-0007, ADR-0012).
- 고치는 일마다 고치기 전의 것을 남겨 되돌린다. 그 뒤에 editor가 또 고쳤으면 덮어쓰지 않고 알린다.
- 더 찾은 것은 candidate로 바로 쓰지 않고 카드의 자료로만 둔다. editor가 고르면 그때 runtime이 candidate로 쓰고 number를 붙인다. 이미 있는 candidate와 겹치는 것은 카드에 내지 않는다.
- 더 찾기는 찾기와 같은 잠금을 써서 한 번에 하나만 돈다. 그동안에도 묻기와 거르기는 된다. 한 대화에서 답은 한 번에 하나다.
- model과 effort는 서버가 정해 둔 목록에서만 고른다. 화면이 보낸 글은 명령 인자에 넣지 않는다.
- Claude Code가 없거나 로그인이 안 됐거나 한도가 다 됐을 때는 찾기 화면과 같은 말로 알린다. 채팅이 안 돼도 나머지는 된다.
- 대화의 기록에는 방송의 글이 들어 있다. 작업 폴더 밖에 남기지 않는다.

plugin

- plugin 파일의 글은 editor가 부른 때만 agent에게 넘긴다. 이름은 filter의 이름과 같은 규칙으로 받는다.
- makeClip의 결과는 candidate 하나로 불렀으면 그 candidate의 comment로, page에서 불렀으면 page로 간다. 표에는 차례, source와 시각, 넣기나 덜어내기, 까닭이 있다. 미리 보기는 이 표의 시각을 읽어 이어 튼다.

### 안전

PRD 0005의 "안전"을 그대로 지킨다. 더해서:

- 채팅으로 띄운 agent는 남이 쓴 chat과 plugin을 읽으면서 candidate와 page를 고칠 수 있다. konuri 도구 밖의 것은 주지 않고, 지우는 도구도 주지 않으며, 고친 것은 모두 기록에 남기고 되돌릴 수 있게 한다.
- page와 comment의 마크다운은 화면에서 스크립트로 돌지 않는다. 남에게 받은 글일 수 있다.

### 차례

1. 화면(candidate의 화면, page, 채팅의 자리)을 주인과 시안을 눌러 보며 정한다. 정보 칸과 채팅이 자리를 어떻게 나눌지가 여기서 정해진다.
2. number, open / closed, candidate의 화면, comment.
3. page.
4. 채팅.
5. makeClip.

## 테스트 결정

- 바깥에서 보이는 동작만 본다. 새 이음매를 만들지 않고 지금 있는 것을 쓴다.
- `Runtime`의 공개 동작: number가 붙는 때와 다시 쓰지 않는 것, 전에 찾은 source, 닫고 다시 열기, comment, page, 되돌리기, 밖으로 복사할 글. `tests/test_candidates.py`, `tests/test_raw.py`, `tests/test_filter.py`의 방식이다.
- 웹 서버와 가짜 `claude`: 채팅을 띄우고 답이 흘러오고 멈추는 것, 넘기는 도구와 값, 카드에서 골라 넣기, 다른 사이트의 요청 거절. `tests/test_web_find.py`의 방식이다.
- 창 없는 Chrome: number를 눌러 candidate의 화면이 열리는 것, 닫기, page에 number 넣기, 카드. `tests/test_web_page.py`의 방식이다. 체험판은 `tests/test_site.py`로 본다.
- 찾는 절차가 받는 도구 목록과 글이 바뀌지 않았는지 본다.
- 진짜 Claude Code로는 채팅과 makeClip에서 한 번씩만 돌린다. 시작하기 전에 주인에게 묻는다.
- 실제 이름, 제목, 방송과 chat의 글은 테스트와 문서에 넣지 않는다.

## 먼저 확인할 것

돌려 보지 않아 모르는 것이다. 채팅을 만드는 이슈가 맨 먼저 본다.

- 대화를 잇는 법. 지금은 방송의 글을 작업 폴더 밖에 남기지 않으려고 Claude Code의 대화 저장을 끄고 띄운다. 이것을 지키면서 다음 말로 이어지는지, `konuri web`을 껐다 켠 뒤에는 무엇을 넘겨야 하는지.
- 말 한마디와 더 찾기 한 번에 드는 양.
- 치지직 영상을 구간마다 옮겨 틀 때 끊기는 정도.

## 측정

찾는 절차를 바꾸지 않으니 찾는 힘은 재지 않는다. 더 찾기는 source를 다시 읽을 뿐이고, 처음 찾기보다 잘 찾는다고 말하지 않는다.

## 범위 밖

- 대시보드와 숫자를 보여 주는 화면. page와 채팅으로 한다.
- 표, 데이터베이스, 끌어다 놓는 블록을 갖춘 편집기. page는 마크다운까지다.
- 라벨, 담당자, 마일스톤, 여럿이 같이 쓰기.
- 영상 파일이나 섬네일 만들기(#179는 주인이 버렸다).
- 숲과 유튜브 source의 미리 보기. 그쪽 재생기를 빌려 써서 이어 틀기가 까다롭다.
- 진짜 GitHub나 Notion에 올리기. 복사해서 붙이는 것까지다.
- Claude 앱에 MCP로 붙인 agent에게 comment와 page의 도구를 주기. 찾는 절차가 받는 도구가 달라진다.
- Claude Code가 아닌 agent로 채팅하기.
- 찾는 방법이나 모델을 바꾸는 plugin.

## 끝난 모습

주인이 방송 두 편의 candidate를 number로 가리켜 말하고, 안 쓸 것을 말로 닫고, page 하나에 scene을 모아 `/makeClip`으로 편집점을 받고, 이어서 틀어 본 뒤 복사해 남에게 건넨다. Claude 앱도 SQL도 열지 않았다.

## 이슈

| 이슈 | 무엇 | 크기 | 막는 이슈 | 사람 |
|---|---|---|---|---|
| #206 | number, page, 채팅의 화면을 눌러 보며 정하기 | size:l | 없음 | @Pancheble과 주고받는다 |
| #207 | source와 candidate에 number 붙이기 | size:l | 없음 | `ready-for-agent` |
| #208 | candidate의 화면과 열고 닫기 | size:m | #206, #207 | 화면을 본다 |
| #209 | candidate와 source에 comment와 바뀐 기록 남기기 | size:m | #208 | 화면을 본다 |
| #210 | page 쓰기: 마크다운, 아래 page, number | size:l | #206, #207 | 화면을 본다 |
| #211 | page의 템플릿과 밖으로 복사하기 | size:m | #208, #210 | 화면을 본다 |
| #212 | 웹의 채팅에서 묻고 거르기 | size:l | #206, #207 | 화면을 본다. 진짜 Claude Code를 돌리기 전에 묻는다 |
| #213 | 채팅에서 말로 고치고 되돌리기 | size:l | #209, #210, #212 | 화면을 본다 |
| #214 | 채팅에서 더 찾고 카드에서 고르기 | size:l | #212 | 화면을 본다. 진짜 Claude Code를 돌리기 전에 묻는다 |
| #215 | plugin 자리와 기본 plugin makeClip | size:l | #213 | 편집점을 본다. 진짜 Claude Code를 돌리기 전에 묻는다 |
| #216 | makeClip의 구간을 이어서 미리 보기 | size:m | #215 | 화면을 본다 |
| #217 | 체험판에 number, 닫기, comment, page 넣기 | size:m | #209, #211, #212 | 화면을 본다 |
