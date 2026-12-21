# 웹은 filter 결과를 받는 쪽이고 editor 컴퓨터에서만 뜬다

[ADR-0016](0016-konuri-stops-at-the-digest-document.md)은 웹 화면을 만들지 않기로 했다. 그때는 보여 줄 내용과 모양이 정해지지 않은 채 화면부터 만들게 된다는 것이 까닭이었다. 3단계에서 보여 줄 것이 정해졌다. filter의 결과다([ADR-0020](0020-konuri-stops-at-the-filter-result.md)). 주인이 filter 다음에 konuri의 GUI 같은 간단한 웹을 하나 만들기로 했다(2026-12-21 주인 결정). filter만 하고 끝내면 코드를 안 짜는 editor는 여전히 볼 것이 없다.

웹은 runtime 안이 아니라 결과를 받는 쪽이다. 구성 요소 `web`으로 따로 두고, runtime의 공개 인터페이스만 부른다.

## 정한 것

- 웹은 editor 컴퓨터에서만 뜬다(`konuri web`). 작업 폴더의 파일을 그대로 읽는다([ADR-0002](0002-runtime-runs-on-editors-machine-with-files.md)). 이 컴퓨터에서 온 요청만 받는다.
- 하는 것: source 고르기, filter를 Notion의 필터처럼 만들고 고치고 저장하기, 그 filter를 SQL로 보고 고치기([ADR-0021](0021-a-filter-is-one-sql-select.md)), 결과 보기, 시각을 누르면 source 영상이 그 시각에 열리기.
- 안 하는 것: source를 넣고 찾기를 돌리기(찾는 것은 editor의 agent다, [ADR-0001](0001-agent-judges-runtime-calls-no-model.md)), candidate를 고치거나 씀·뺌을 표시하기, 영상 재생기를 넣기, 남에게 서비스로 열기([ADR-0003](0003-unofficial-access-behind-adapters.md)).
- 빌드 없이 만든다. 파이썬에 든 서버와 정적 페이지 하나다. 새 의존성을 더하지 않는다.
- 화면이 걸러 보여 주는 것과 runtime이 쓰는 결과 JSON은 같은 filter에서 나온다. 화면이 따로 거르지 않는다.
- 웹이 화면에 주려고 여는 주소는 받는 쪽과의 약속이 아니다. 약속은 filter와 결과 JSON이다.

## Considered Options

- 웹을 4단계로 미루기: 3단계가 끝나도 JSON만 남는다. 주인이 아닌 editor가 쓰게 한다는 3단계의 목표에 닿지 않는다.
- 웹에서 source를 넣고 찾기까지 돌리기: runtime이 모델을 직접 불러야 한다. ADR-0001을 다시 정해야 하는 일이고 API·봇과 같이 본다.
- 웹에서 candidate를 고치고 판정하기: 고치는 길이 agent와 웹 둘이 된다. 지금은 agent에게 말로 한다. 쓰다가 모자라면 그때 본다.
- 프런트엔드 프레임워크와 빌드를 쓰기: 화면이 하나이고 쓰는 사람의 컴퓨터에서 `uvx`로 바로 떠야 한다. 빌드한 것을 패키지에 싣는 일이 새로 생긴다.
- 데스크톱 앱: 깔 것이 하나 더 는다. 브라우저면 된다.
- 조건과 SQL을 서로 바꾸는 일을 화면(자바스크립트)에 두기: 이 레포의 테스트는 파이썬뿐이다. 바꾸는 일을 파이썬 쪽에 두면 지금 있는 테스트로 본다.

## Consequences

- ADR-0016의 "웹 화면을 만들지 않는다"는 거둔다. 영상을 자르지 않는 것은 그대로다.
- 구성 요소가 일곱이 된다(`web`이 더해진다). 커밋의 범위 이름과 `area:web` 라벨이 생긴다.
- 화면의 모양은 시안을 그려 고르지 않는다(#100에서 두 번 안 됐다). 돌아가는 화면을 만들어 주인이 보고 고칠 것을 말한다.
- 결과에 든 candidate의 글과 인용이 화면에 뜬다. editor 컴퓨터 밖으로 나가지 않는다.
- API와 봇은 여전히 뒤 단계다.
