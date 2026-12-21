# filter는 SQL SELECT 문 하나로 적는다

filter([ADR-0020](0020-konuri-stops-at-the-filter-result.md))를 무엇으로 적을지 정해야 했다. 주인이 바란 것은 셋이다(2026-12-21 주인 결정): raw의 key를 그대로 써서 거른다, Notion의 필터에 있는 조건을 다 쓸 수 있다, 화면에서 만든 필터를 코드로 보고 고칠 수 있다. 조건을 작게 시작해 모자랄 때 늘리는 안은 주인이 거뒀다.

그래서 filter는 SQL SELECT 문 하나다. 저장하는 것은 SQL 글 하나뿐이고, 화면은 그 SQL을 Notion의 필터처럼 보여 주고 고친다.

## 정한 것

- filter 하나는 작업 폴더의 `filters/<이름>.sql` 파일 하나이고, SELECT 문 하나가 들어 있다. 어떤 candidate를 받을지는 `WHERE`, 어떤 key를 받을지는 `SELECT` 뒤의 이름, 순서는 `ORDER BY`다. 남길 key를 적는 목록을 따로 두지 않는다.
- runtime은 raw의 candidate를 `candidates` 표로 올리고, 지금 agent가 쓰는 읽기 전용 SQL([ADR-0013](0013-agent-queries-materials-directly.md))과 같은 방식으로 돌린다. 파이썬에 든 SQLite이고, 읽기만 되고, 시간 제한이 있다. 그 source의 `chat`, `transcript`, `measures` 표도 같이 쓸 수 있다.
- 열 이름은 raw의 candidate key 이름이다. 안에 값이 든 key(`categories`, `scores`, `measures`, `sections`)는 `categories.케미`처럼 점으로 이은 이름으로 닿는다. 여러 값이 든 key(`tags`, `people`)에 어떤 값이 들어 있는지와 값이 비었는지는 함수로 묻는다. 이름과 함수는 `docs/filter.md`에 적고, 받는 쪽과의 약속(`CONTRACT_VERSION`)에 든다.
- 결과에서 raw의 key와 이름이 같은 열은 raw의 값 그대로(목록은 목록으로) 돌려준다. 셈해서 새로 만든 열은 붙인 이름 그대로 들어간다.
- 화면이 Notion의 필터처럼 보여 줄 수 있는 것은 화면이 읽을 수 있는 모양의 SQL뿐이다(조건, "그리고·또는" 묶음, 정렬). 손으로 그 밖의 것(다른 표와 묶기, 셈)을 쓴 SQL은 그대로 돌지만 화면에서는 코드로만 보이고 코드로만 고친다.
- Notion의 필터에 있는 것 가운데 날짜 조건은 넣지 않는다. raw에 날짜가 없고 시각은 초라서 숫자 조건으로 다룬다.

## Considered Options

- filter를 JSON으로 적기(조건, 남길 key, 순서를 정해진 열에): 주인이 처음에 낸 안이다. 조건의 말을 konuri가 새로 만들고 지켜야 하고, 조건을 늘릴 때마다 runtime을 고쳐야 한다. 주인은 조건을 나중에 늘리는 것을 바라지 않았다.
- JSON 조건과 SQL 둘 다 저장하기(JSON을 SQL로 바꿔 돌린다): 세션이 권했지만 주인이 SQL 하나로 줄였다. 같은 필터가 두 모양으로 있으면 맞춰 둘 것이 둘이다.
- 화면에서만 걸러 보여 주고 저장하지 않기: agent와 코드가 같은 필터를 쓸 수 없고 다음 source에 다시 쓸 수 없다.
- 파이썬 식이나 다른 질의 말(jq, JMESPath): 남이 준 필터를 돌리기에 파이썬 식은 안전하지 않고, 다른 말은 새 의존성이다. SQLite는 이미 들어 있고 읽기 전용으로 막는 장치도 이미 있다.

## Consequences

- 남이 만든 filter는 파일 하나를 복사하면 그대로 돈다. 읽기만 되고 시간 제한이 있어 받은 것을 돌려도 작업 폴더가 바뀌지 않는다.
- agent는 editor가 말로 한 것("케미 2점 이상만, 시각이랑 인용만")을 SQL로 적어 저장한다. 코드를 안 짜는 editor는 화면에서 만든다.
- 열 이름과 함수가 약속이 된다. raw의 key 이름을 바꾸면 저장해 둔 filter가 깨지므로 `CONTRACT_VERSION`을 올리고 알린다.
- rubric의 큰 갈래나 candidate 템플릿의 칸을 editor가 바꾸면 열 이름도 따라 바뀐다. 없는 열을 부른 filter는 SQL 오류로 알려 준다.
- SQL을 화면의 조건으로 되돌리는 것은 화면이 쓰는 모양에서만 된다. 그 밖의 SQL은 코드로만 보인다는 것을 화면이 알려 준다.
