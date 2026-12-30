# konuri는 filter 결과 JSON까지 내고, 형식을 만드는 plugin 자리는 두지 않는다

> 2026-12-29 바뀜: plugin의 뜻을 읽고 판단해야 하는 줄 세우기까지 넓혔다(주인 결정). 어떤 순서로 줄지를 모두 filter가 정한다고 했지만, "속마음이 드러나는 scene 먼저"는 SQL로 적을 수 없고 [group](0025-find-without-scores-or-order.md)의 이름도 source마다 달라서다. 자리는 아직 만들지 않는다. runtime이 모델을 부르지 않는 것([ADR-0001](0001-agent-judges-runtime-calls-no-model.md))과 형식을 만드는 plugin 자리를 두지 않는 것은 그대로다.

> 2026-12-31 바뀜: 찾은 것을 쓰는 쪽에도 plugin 자리를 둔다(주인 결정). 웹의 채팅에서 `/이름`으로 부르고, 기본은 편집점을 찾는 makeClip이다([ADR-0026](0026-web-handles-candidates-like-issues.md)). 위의 줄 세우기는 plugin이 아니라 채팅에서 말로 한다. runtime이 결과 JSON까지 내는 것은 그대로다.

[ADR-0018](0018-output-is-raw-and-formats-are-plugins.md)은 raw를 사람이 읽는 형식으로 바꾸는 일을 "뒤 단계의 plugin 자리"로 미뤘다. 3단계 기획에서 그 자리와 첫 형식을 정하려고 했는데, 주인이 둘을 바로잡았다(2026-12-19, 2026-12-21 주인 결정).

- konuri는 scene을 몇 개로 추려 주지 않는다. candidate는 넉넉히 전부 낸다.
- 형식은 한 사람의 편집 방식에 맞추지 않는다. editor마다 다르고, 그래서 raw로 갈랐다.
- 주인이 말한 plugin은 raw를 뽑는 알고리즘 쪽의 확장이다(알고리즘을 고치거나 기본 모델을 바꾸는 것). 형식을 만드는 것은 plugin이 아니다.

그래서 이렇게 정했다: editor는 **filter**로 raw에서 원하는 것만 받는다. konuri의 일은 filter와 raw를 보고 결과 JSON을 주는 데까지다. 그 뒤(문서, 표, 화면으로 보여 주기)는 konuri의 runtime이 하는 일이 아니고 결과를 받는 쪽의 일이다.

## 정한 것

- runtime은 filter 하나와 source 하나를 받아 결과 JSON 파일 하나를 쓴다. 모델을 부르지 않는다([ADR-0001](0001-agent-judges-runtime-calls-no-model.md)).
- 결과에는 걸러진 candidate와 source의 정보, 쓴 filter만 담는다. candidate 하나하나의 key 이름과 값은 raw 그대로다. 방송의 흐름, memory, rubric은 같은 source 폴더의 raw에 있으니 또 넣지 않는다([ADR-0019](0019-raw-points-to-files-in-the-source-folder.md)와 같은 생각이다).
- 어떤 candidate를 남길지, 어떤 key를 남길지, 어떤 순서로 줄지는 모두 editor의 filter가 정한다. runtime은 기본으로 추리거나 꾸미지 않는다.
- filter를 돌릴 때 runtime이 raw부터 다시 만든다. raw가 candidate 파일이나 materials와 어긋난 채로 걸러지지 않게 하려는 것이고, agent가 판정을 남긴 뒤 raw를 다시 맞추는 것을 잊어도 결과가 맞는다.
- 빈 값은 빈 값일 뿐이다. `people`이 비었으면 "적지 않았다"이고, 아무도 안 나오는 것과 짐작하지 못한 것을 가르지 않는다. 피하고 싶으면 filter에서 "비어 있지 않다"로 거른다.
- 형식을 만드는 plugin 자리는 만들지 않는다. plugin 자리는 raw를 만드는 쪽의 셋(source 가져오기, materials 뽑기, reference) 그대로다. filter는 plugin이라고 부르지 않는다.
- filter와 결과의 모양은 받는 쪽과의 약속이라 `CONTRACT_VERSION`을 올린다.

## Considered Options

- 형식 plugin 자리를 코드로 만들고 konuri에 든 형식 하나를 끼우기: 형식 하나를 konuri가 정해야 한다. 정리 문서의 모양을 정하려던 #100이 두 번 안 됐고, 주인은 형식이 plugin이 아니라고 했다.
- 고른 scene만 적은 목록을 첫 형식으로 내기(3점만 먼저 올리기): 세션이 권했지만 주인이 거뒀다. 몇 개만 뽑아 주는 것은 konuri에 없고, 한 사람의 편집 방식에 맞춘 것이다.
- editor가 형식을 글로 적어 두면 agent가 raw를 읽고 그대로 써 주기: 매번 모델이 쓰고 결과가 흔들린다. filter는 같은 raw에서 같은 결과를 낸다.
- 결과를 마크다운으로도 내기: 주인이 거뒀다. konuri는 결과 JSON까지다.
- 빈 `people`을 "아무도 안 나온다"와 "짐작 못 했다"로 가르기: agent가 읽는 절차의 글을 바꿔야 하고, 효과를 보려면 source를 다시 돌려야 하는데 한 번 돌린 차이는 흔들림과 가르지 못한다([ADR-0009](0009-platform-clips-as-answer-key.md)). filter의 조건으로 풀린다.

## Consequences

- ADR-0018의 "raw를 받아 형식으로 바꾸는 plugin 자리는 뒤 단계에서 만든다"와 "plugin 자리가 뒤 단계에서 넷이 된다"는 거둔다. 나머지(출력은 raw다, 통째로 다시 만든다, 모델을 부르지 않는다)는 그대로다.
- 사람이 읽는 것은 runtime에서 나오지 않는다. 3단계에서 사람이 보는 것은 결과를 받는 쪽인 웹이다([ADR-0022](0022-web-is-a-local-receiver.md)).
- 이야기처럼 풀어 쓴 글은 filter로 만들 수 없다. 모델이 써야 하는 일이라 runtime 밖이다.
- filter의 글은 [ADR-0021](0021-a-filter-is-one-sql-select.md)에 있다.
