# 웹은 candidate를 GitHub 이슈처럼 다루는 곳이다

> 2026-12-31 바뀜: source는 치지직과 숲의 다시보기 링크만 받는다(주인 결정, [ADR-0027](0027-source-is-a-replay-link.md)). 아래의 영상 파일 source 이야기는 거둔다. 구간을 이어 틀어 보는 것은 치지직에서만 된다.

지금 웹은 찾은 것을 보는 화면이다([ADR-0022](0022-web-is-a-local-receiver.md)). 거르려면 조건이나 SQL을 적어야 하고, 고치려면 Claude 앱으로 가야 하고, 여러 source의 scene을 한데 모을 곳이 없다. 주인이 웹에서 Claude와 말하며 거르고, 고치고, 모으고 싶어 했다(2026-12-30). 무엇을 보여 줄지 konuri가 정한 대시보드와 정리 문서(#100)는 번번이 주인이 원한 것이 아니었다.

그래서 모양을 새로 짓지 않고 editor가 이미 아는 것을 빌린다. candidate는 GitHub의 이슈처럼 번호로 가리키고 열고 닫고 댓글을 달고, 모으는 곳은 Notion의 페이지처럼 editor가 마음대로 쓴다(2026-12-31 주인 결정). 진짜 GitHub나 Notion에 올리는 것이 아니다. 모두 editor 컴퓨터의 작업 폴더에 있다.

## 정한 것

**number와 candidate의 화면**

- `#2`는 source, `#2.3`은 그 source의 candidate다. 망설인 것에도 붙는다. source를 다 찾은 뒤 시간 순으로 한 번에 붙이고, 그 뒤에 더한 것은 맨 뒤 number를 받는다. 다시 쓰지 않는다. 전에 찾은 source에도 시간 순으로 붙인다.
- 처음에는 모두 open이고, 썼는지 안 쓰는지를 골라 닫는다. 다시 열 수 있다. 지금 raw의 `used`(`null`, `true`, `false`)와 같은 셋이다. 초록 동그라미, 체크, 빨간 엑스로 보여 주고, 색만으로 가르지 않는다.
- `#2.3`을 누르면 그 candidate의 화면이 열린다. 배치는 GitHub의 이슈 화면을 따른다: 제목과 number, 상태, 본문(영상과 candidate의 칸), 그 아래 comment와 바뀐 기록, 옆에 group, 나오는 사람, 이어지는 candidate, 이것을 적은 page. 담당자, 마일스톤, 프로젝트, 타입, 라벨은 두지 않는다. 라벨은 이름만 바뀐 tag가 된다(#195). 색과 느낌은 지금 웹 그대로다.
- comment는 기본으로 agent가 적는다. editor가 채팅에서 말한 것 가운데 정한 것과 그 까닭, 고친 것, makeClip의 결과를 남기고, 그냥 물어본 것은 남기지 않는다. editor가 직접 적을 수도 있고 그때는 agent를 부르지 않는다. 누가 썼는지 보이고, editor가 고치거나 지울 수 있다. source에도 달 수 있다. source의 본문은 지금의 JSON 화면이다.

**page**

- 대시보드를 따로 만들지 않는다. 옆에 source와 page의 목록이 있고, 마지막에 보던 것이 열린다.
- page는 마크다운이고 아래에 다른 page를 둘 수 있다. number를 적으면 제목과 상태가, source의 number면 몇 개를 닫았는지가 보인다. 파일에는 number만 남는다. 진척도를 보는 화면을 따로 만들지 않아도 된다.
- 새 page는 비어 있고 "시작하기"에서 템플릿(영상 기획, 진척도, source 하나 정리)을 고른다. 사용법은 템플릿 안에 짧게 적는다.
- 밖으로 복사하면 number를 title과 시각이 붙은 영상 링크로 바꾼다. 영상 파일 source는 링크가 없으니 title과 시각만 적는다.

**채팅**

- source와 page마다 Claude 세션처럼 여러 개를 둔다. model과 effort를 editor가 채팅에서 고른다. 처음 값은 Sonnet, medium이다. 더 찾기와 plugin도 고른 것으로 돈다.
- 거르기, 묻기, 고치기, 줄 세우기, 더 찾기를 자연어로 한다. 거른 결과는 filter 탭으로 연다. 고치기와 page에 쓰기는 시킨 때 바로 하고 되돌릴 수 있다. editor가 직접 적은 글은 말하지 않으면 건드리지 않는다.
- 더 찾기는 number로 적은 source만, 적지 않았으면 열어 둔 source만 다시 읽는다. 전부 다시 읽으라고 하면 몇 개인지 알리고 한 번 묻는다. 찾은 것은 카드로 보여 주고 editor가 고른 것만 candidate가 된다.
- 띄우는 법은 [ADR-0023](0023-web-launches-the-editors-claude-code.md)과 같다. editor 컴퓨터의 Claude Code를 쓰고 konuri 도구만 준다.

**plugin과 makeClip**

- 채팅에서 `/이름`으로 부르는 plugin을 둔다. agent에게 할 일을 적은 마크다운 파일 하나다. 폴더에 넣으면 된다. 남이 쓴 글일 수 있으니 konuri 도구 밖의 일은 할 수 없다.
- 기본 plugin은 makeClip 하나다. candidate 여럿과 하고 싶은 말을 받아, 완성된 영상이라 생각하고 편집점을 표로 적는다. 영상 파일은 만들지 않는다. 적힌 구간을 이어 틀어 보는 것은 화면이 직접 트는 치지직과 영상 파일부터 한다.

**체험판과 순서**

- 체험판([ADR-0024](0024-demo-runs-the-real-screen-and-code.md))에는 채팅을 넣지 않고, 설치하면 쓸 수 있다고 적는다.
- number·open/closed·candidate의 화면·comment → page → 채팅 → makeClip 순서로 만든다. agent가 comment를 적는 것은 채팅과 같이 들어온다.

## Considered Options

- 고정된 대시보드(하던 일, streamer별로 쌓인 것, 숫자): 주인이 원한 것이 아니었다. 무엇을 볼지는 editor마다 다르다.
- Notion처럼 표와 블록을 갖춘 편집기: 끝없이 커진다. 마크다운으로 그대로 보낼 수 있는 데까지만 한다.
- number를 GitHub처럼 source와 candidate를 섞어 한 줄로 세기: source 하나에 candidate가 100개쯤이라 금세 네 자리가 되고, 어느 source의 것인지 안 보인다.
- source를 이름으로 가리키기(`월요일노래방송#3`): 길고, 이름은 바뀔 수 있다.
- candidate를 "뺀다"고 하고 지우기: 되돌릴 수 없고 "넣다"와도 짝이 맞지 않는다.
- 더 찾은 것을 바로 넣기: editor가 카드에서 고르는 쪽이 깔끔하다고 했다.
- 섬네일 추천을 기본 plugin으로 넣기: 주인이 버렸다(#179).
- makeClip이 영상 파일까지 만들기: 편집점을 찾아 주는 것이 목적이다. 영상을 자르지 않는 것은 그대로다.

## Consequences

- ADR-0022의 "candidate를 웹에서 고치지 않는다"를 거둔다. editor 컴퓨터에서만 뜨고 빌드와 새 의존성이 없는 것은 그대로다.
- ADR-0020의 plugin의 뜻이 넓어진다. 찾은 것을 쓰는 쪽에도 자리가 생긴다. 줄 세우기는 plugin이 아니라 채팅에서 말로 한다.
- runtime의 결과는 여전히 raw와 filter의 결과 JSON이다([ADR-0018](0018-output-is-raw-and-formats-are-plugins.md), [ADR-0020](0020-konuri-stops-at-the-filter-result.md)). page는 konuri가 만들어 내는 문서가 아니라 editor가 쓰는 글이다. runtime이 모델을 부르지 않는 것([ADR-0001](0001-agent-judges-runtime-calls-no-model.md))도 그대로다.
- candidate에 number가 붙으므로 `CONTRACT_VERSION`이 오른다. 작업 폴더에 comment, page, plugin, 채팅의 자리가 생긴다.
- 띄운 Claude Code가 candidate를 고칠 수 있게 된다. 남이 쓴 chat을 읽는 agent이므로 줄 도구를 다시 봐야 한다.
- 채팅과 더 찾기는 editor의 구독 한도를 쓴다. 얼마나 쓰는지는 재지 않았다.
- 정보 칸과 채팅을 같이 두면 본문이 좁다. 그래서 채팅은 동그란 단추로 열고 오른쪽에서 밀려 나와 덮는다(2026-12-31에 시안을 눌러 보고 정했다, [#206의 화면](../design/206-issue-screens/README.md)).
