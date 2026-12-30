# source는 치지직과 숲의 다시보기 링크만 받는다

konuri는 영상 주소와 영상 파일이면 무엇이든 받았다. 그런데 파일과 유튜브에서는 chat도 후원도 지난 clip도 가져오지 못한다. 사람이 반응한 흔적 없이 말만 읽고 찾게 된다. 누구의 방송인지도 저절로 알 수 없어 streamer memory가 이어지지 않는다.

그래서 치지직과 숲의 다시보기 링크만 받는다(2026-12-31 주인 결정). 넣는 source마다 streamer가 채널에서 정해지고, streamer마다 memory를 모아 볼 수 있다([ADR-0028](0028-memory-is-seen-and-edited-in-the-web.md)).

## 정한 것

- 영상 파일, 유튜브, 그 밖의 주소는 받지 않는다. 웹에서도 Claude 앱(MCP)에서도 같다.
- 전에 넣은 파일과 유튜브 source는 웹의 목록에서 뺀다. 아직 쓰는 사람이 없어서 옮기거나 계속 보게 하는 기능은 만들지 않는다. 작업 폴더의 파일은 지우지 않는다.
- streamer는 플랫폼과 채널 id로 가른다. 채널 이름이 바뀌어도 memory가 이어진다. 화면에는 채널 이름을 보여 준다.

## Considered Options

- 파일을 두고 streamer를 꼭 고르게 하기: 내려간 방송도 넣을 수 있다. 그래도 chat과 후원과 clip이 없는 것은 그대로다.
- 파일만 빼고 유튜브는 두기: 유튜브도 chat, 후원, clip, streamer가 없는 것이 파일과 같다.

## Consequences

- 플랫폼에서 내려간 방송과 로그인해야 하는 방송은 넣을 길이 없다. 못 가져올 때 "파일로 넘겨 주세요"라고 하던 안내를 바꾼다.
- 유튜브에서만 받던 captions를 쓸 일이 없어진다.
- [ADR-0026](0026-web-handles-candidates-like-issues.md)의 구간 이어 틀기는 치지직에서만 된다.
- 체험판은 영상 파일을 넣은 것처럼 꾸며 두었다. 지어낸 방송 링크로 바꾼다.
- MCP 도구 `add_source`의 인자와 설명에는 파일과 captions가 남는다. 찾는 agent가 읽는 글이라 여기서는 바꾸지 않고([ADR-0007](0007-agent-reads-everything-signals-only-hint.md)), 받지 않는 것을 넣으면 runtime이 까닭을 알려 준다.
