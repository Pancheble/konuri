# memory는 웹에서 보고 고치고, 취향은 하나로 모은다

memory([ADR-0011](0011-memory-is-an-agent-maintained-wiki.md))는 쌓이기만 하고 보이지 않았다. 웹에서는 raw의 JSON 맨 아래를 펴야 글로 나오고, 틀린 것을 고치려면 작업 폴더의 파일을 열어야 했다. 방송의 흐름(summary tree)도 JSON 안에만 있었다.

주인은 Claude의 메모리처럼 되기를 바란다(2026-12-31): 스스로 적고, 적으면 알리고, 사람이 직접 고치거나 말로 고치게 한다.

## 정한 것

**자리**

- streamer memory는 그 streamer에 대한 지식이고, editor memory는 editor의 취향이다. editor memory는 streamer마다 두지 않고 **하나**로 둔다. clip을 고르는 취향은 사람마다 다르지 streamer마다 다른 일은 드물다. 한 streamer에게만 맞는 취향은 글에 그 이름을 넣어 적는다.
- 종류(`person`, `term`, `criteria`, `thread`)와 종류마다의 칸은 그대로 쓴다. 왜, 언제 웃긴지가 칸에 있어야 agent가 알아본다.

**보기**

- streamer memory와 editor memory는 설정에서 모아 본다. candidate의 화면에서 memory의 이름을 누르면 그 자리에 작은 창이 뜬다.
- source 화면에 흐름 탭을 둔다. 방송의 흐름이 있고 줄을 누르면 그 시각이 재생된다. 그 아래에 source memory가 있다.
- 화면 캡처, 지난 clip, 30초마다 잰 숫자는 보여 주지 않는다. 캡처는 같은 자리에 영상이 있다.

**적기와 고치기**

- editor는 편하게 한두 줄로 적고, 종류를 고르고 칸을 채우는 것은 agent가 한다. 적지 않은 것은 지어내지 않고 "모름"으로 둔다. editor가 칸을 직접 고칠 수도 있고, 채팅에서 말로 시킬 수도 있다.
- editor가 직접 쓴 글에는 agent가 뒤에 덧붙이기만 한다. 채팅에서 시켰을 때만 고친다. agent가 혼자 쓴 문서는 지금처럼 스스로 고치고 합친다.
- editor가 지운 것은 agent가 저절로 다시 적지 않는다. 지운 것과 고친 것은 되돌릴 수 있다.
- 방송 링크를 넣는 화면에 그 streamer에 대해 알려 줄 것을 적는 칸을 둔다. 처음 넣는 streamer도 알고 찾기 시작한다.

**저절로 배우기와 알림**

- editor가 닫은 candidate(used, dropped)와 comment를 agent가 저절로 훑어 editor memory에 적는다. 끌 수 있다.
- 적으면 알림이 뜨고, 알림에서 보고 되돌린다. 찾는 동안 적은 것은 찾기가 끝날 때 하나로 묶는다. source memory는 알리지 않는다.

## Considered Options

- editor memory를 streamer마다 두기(ADR-0011): 새 streamer를 넣을 때마다 취향을 처음부터 배운다.
- 직접 적을 때 칸을 없애기: agent가 그 scene을 알아보는 단서("언제 나오면 웃긴가")를 버린다.
- 사람이 칸을 다 채우기: 귀찮아서 쓰지 않게 된다.
- 직접 쓴 글을 agent가 아예 못 건드리게 하기: 이어지는 이야기가 옛날에 멈춘다. 마음대로 고치게 하면 쓴 글이 모르는 새 사라진다.
- 취향을 시킬 때만 배우기: 세션은 사용량과 잘못 짚는 것 때문에 이쪽을 권했다. 주인은 저절로 하되 알림을 띄우는 쪽을 골랐다.

## Consequences

- [ADR-0023](0023-web-launches-the-editors-claude-code.md)의 "editor가 말을 보냈을 때만 띄운다"에 예외가 생긴다. 취향을 배울 때는 editor가 시키지 않아도 Claude Code가 뜨고 구독 한도를 쓴다. 얼마나 쓰는지는 재지 않았다.
- runtime은 여전히 모델을 부르지 않는다([ADR-0001](0001-agent-judges-runtime-calls-no-model.md)). 칸을 채우고 취향을 읽는 것은 웹이 띄운 agent가 한다.
- 찾는 절차의 글과 도구 목록은 바뀌지 않는다. 다만 찾는 agent가 읽는 editor memory의 내용은 다른 streamer에서 배운 것까지 늘어난다.
- 찾는 agent에게는 지운 이름이 막히는 것과 덧붙이기만 되는 것이 도구의 거절로 보인다. 다른 이름으로 같은 내용을 다시 적는 것까지는 runtime이 막지 못한다.
- 웹이 띄운 agent는 남이 쓴 chat에서 나온 글을 읽고 memory를 쓴다. 잘못 배운 것이 다음 방송까지 이어질 수 있어서 알림과 되돌리기가 꼭 있어야 한다.
