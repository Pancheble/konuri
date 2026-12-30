# 웹은 editor의 Claude Code를 대신 켤 수 있다

> 2026-12-31 바뀜: 찾기만이 아니라 채팅에도 같은 길로 Claude Code를 띄운다(주인 결정, [ADR-0026](0026-web-handles-candidates-like-issues.md)). editor가 말을 보냈을 때만 띄운다.

> 2026-12-31 바뀜: 닫은 candidate를 보고 취향을 배울 때는 editor가 말을 보내지 않아도 띄운다. 끌 수 있다(주인 결정, [ADR-0028](0028-memory-is-seen-and-edited-in-the-web.md)). 영상 파일은 받지 않는다([ADR-0027](0027-source-is-a-replay-link.md)).

웹에서 source를 넣으면 raw까지 나오게 한다(2026-12-24 주인 결정, #150). 판단하는 모델은 konuri가 API로 부르지 않고, editor의 컴퓨터에 깔려 있고 editor가 로그인해 둔 Claude Code를 `konuri web`이 화면 없이 띄워 쓴다. [ADR-0001](0001-agent-judges-runtime-calls-no-model.md)의 "runtime은 모델을 부르지 않는다"는 그대로다. 달라지는 것은 agent를 켜는 손이 editor의 터미널에서 웹의 단추로 하나 더 느는 것뿐이고, 켜진 agent는 지금처럼 MCP로 붙어 같은 절차를 따른다. [ADR-0022](0022-web-is-a-local-receiver.md)의 "웹에서 찾기를 돌리지 않는다"는 거둔다.

## 정한 것

- 띄우는 일은 `web`이 한다. `runtime`과 `mcp`는 누가 agent를 켰는지 모른다.
- editor가 `찾기`나 `이어서 찾기`를 눌렀을 때만 띄운다. 저절로 시작하거나 이어 가지 않는다. `konuri web`이 꺼지면 같이 꺼진다.
- 띄운 Claude Code에는 konuri 도구와 하위 agent를 띄우는 도구만 준다. 로컬 페이지가 프로그램을 띄우는 길이고, 남이 쓴 chat을 읽는 agent이기 때문이다.
- 로그인은 editor가 Claude Code에서 한다. konuri는 로그인 정보를 읽거나 저장하지 않는다.
- 이어서 찾기는 지난 대화가 아니라 작업 폴더를 보고 새로 시작한다. 2026-12-24에 돌려 보니 멈춘 뒤 새로 띄워도 찾은 것을 잃지 않고 끝까지 갔다([PRD 0005](../prd/0005-stage-5-find-from-the-web.md)의 "돌려 본 것").

## Considered Options

- runtime이 API 키로 모델을 직접 부르기: 터미널도 Claude Code도 필요 없지만, editor가 키를 만들고 source마다 돈을 낸다. ADR-0001에서 고르지 않은 까닭 그대로다.
- 웹에는 "Claude Code에 이 말을 붙여 넣으세요"만 보여 주기: 만들 것이 거의 없지만 터미널과 MCP 붙이기라는 문턱이 그대로 남는다.
- Agent SDK로 띄우기: 새 의존성이 는다. 깔린 `claude`를 띄우는 것으로 된다.
- 여러 agent(Codex 등)를 고르게 하기: 쓰려는 사람이 아직 없다.

## Consequences

- 웹에서 찾으려면 Claude Code가 깔려 있고 로그인돼 있어야 한다. MCP로 붙이는 길은 다른 agent에도 그대로 열려 있다.
- Claude Code의 플래그와 기록의 모양에 기댄다. 바뀌면 웹에서 찾기가 깨질 수 있다. 문서에 없는 줄(`rate_limit_event`)은 없어도 돌아가게 한다.
- Claude의 약관은 깔린 Claude Code를 다른 프로그램이 띄우는 경우를 딱 집어 말하지 않는다. 남에게 널리 알리기 전에 Anthropic에 물어본다.
- 로컬 서버가 할 수 있는 일이 커져서 `Host`와 `Origin` 확인이 전보다 중요하다. 막을 것의 목록은 PRD 0005의 "안전"에 있다.
