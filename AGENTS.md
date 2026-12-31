# konuri

## 프로젝트

konuri는 editor를 위한 AX 툴이다. source에서 editor에게 필요한 highlight를 찾아 준다. 찾은 것은 source마다 raw(JSON 파일 하나)로 내고, editor는 filter로 raw에서 원하는 것만 받는다. runtime의 일은 그 결과 JSON까지이고, 사람이 보는 것은 결과를 받는 쪽인 웹이다(ADR-0018, ADR-0020, ADR-0022).

무엇을 만드는지는 `docs/prd/`에, 말은 `GLOSSARY.md`에, 결정의 이유는 `docs/adr/`에 있다. 용어집의 말은 영어이고 코드와 raw의 이름과 같다. 지난 문서와 MCP 절차의 글에 남은 옛 한국어 말은 `GLOSSARY.md`의 "옛 말"로 읽는다.

## 기획과 찾기

그릴링, 찾기, 명세는 깔린 스킬(grill-with-docs, grill-me, to-spec, to-tickets)의 방식을 따른다.

## 작업 방식

메인 세션은 허브다. 실제 작업은 이슈마다 따로 띄운 하위 세션에서 한다.

- 메인 세션은 구현하지 않는다. 다음 이슈를 고르고, 하위 세션을 띄우고, 결과를 확인한다. 화면 시안과 그릴링, PRD, 티켓 작업도 하위 세션에서 한다.
- 하위 세션은 이슈마다 새 워크트리에서 연다. 이슈 번호만 넘긴다(맥락은 이슈, PRD, ADR, AGENTS.md에 있다). PR을 여는 데서 끝난다.
- 메인 세션은 하위 세션의 보고를 믿지 않고 CI 결과와 변경 내용을 직접 확인한다. 직접 확인한 것과 보고로만 들은 것을 나눠 말한다.
- 확인에서 걸리는 것이 없으면(필수 검사 통과, 완료 조건 채움, 범위 안, 충돌 없음) 메인 세션이 묻지 않고 스쿼시 머지하고, 머지한 것과 확인한 결과를 주인에게 알린다(2026-12-08 주인 결정). 걸리는 것이 있으면 머지하지 않고 알린다.
- 확인하다 찾은 작은 버그나 자잘한 것은 걸리는 것으로 치지 않는다. 뒤따르는 이슈를 막지 않으면 묻지 않고 머지한 뒤 이슈에 적어 두고(있던 이슈에 덧붙이거나 새로 만든다), 무엇을 어디에 적었는지 알린다(2026-12-08 주인 결정). 뒤따르는 이슈를 막거나 자료를 잃게 하는 버그는 머지하지 않고 알린다.
- 머지되면 하위 세션은 지우지 않고 보관하고, 워크트리와 로컬 브랜치는 지운다. 남은 워크트리와 브랜치가 있으면 알린다.
- 화면을 사람이 확인해야 하는 이슈나 사람과 주고받는 일(그릴링, 시안)은 결과만 돌려주는 하위 에이전트가 아니라 말을 걸 수 있는 별도 세션으로 연다.
- 메인 세션도 마일스톤이 끝나거나 길어지면 `/handoff`하고 새로 연다.
- PR 전에 포맷 검사, 타입 검사, 테스트를 전부 통과시킨다. 화면 작업은 DESIGN.md가 있으면 먼저 읽는다.
- git-guardrails 훅은 명령 글자 전체를 본다. 막힌 문자열(강제 push, 하드 리셋 등)이 든 PR 본문이나 예시는 `--body-file`이나 파일로 넘긴다.

### 하위 세션의 모델과 effort

메인 세션은 Opus 5.6으로 연다. 하위 세션은 메인 세션보다 높은 모델로 띄울 수 없어서, 그래야 size:l과 올리기가 된다.

하위 세션을 띄울 때 이슈의 size 라벨을 보고 아래 표대로 모델과 effort를 지정한다. 지정하지 않으면 메인 세션의 모델과 effort를 그대로 물려받는다.

| 크기 | 어떤 이슈 | 시작 모델 | 시작 effort |
|---|---|---|---|
| size:s | 문서, 설정, 한 파일 안의 분명한 수정 | Haiku 5.5 (`claude-haiku-5-5`) | medium |
| size:m | 한 구성 요소 안의 기능이나 버그 | Sonnet 5.6 (`claude-sonnet-5-6`) | medium |
| size:l | 계약, 여러 구성 요소에 걸치는 것, 설계 판단이 필요한 것 | Opus 5.6 (`claude-opus-5-6`) | medium |

size:x(Fable 5.2)는 지금 쓰지 않는다. size:l의 Opus 5.6보다 성능이 낮다고 봐서다(2026-12-23 주인 결정). l보다 큰 일은 l 여럿으로 쪼갠다.

- size 라벨이 없으면 이슈를 읽고 크기를 정해 라벨을 붙인 뒤 띄운다. 애매하면 한 단계 큰 쪽으로 한다.
- 올릴지는 객관적 검사로 정한다: 포맷 검사, 타입 검사, 테스트, CI, 이슈의 완료 조건. 하위 세션이 "됐다"고 한 말이나 변경이 그럴듯해 보이는 것은 근거가 아니다.
- 검사에 떨어지면 같은 설정으로 다시 하지 말고 올려서 다시 띄운다. 먼저 effort를 한 칸 올리고, 그래도 떨어지면 모델을 한 단계 올린다(s→Sonnet, m→Opus). size:l은 더 높은 모델이 없으니 effort만 올린다. 두 번 올려도 떨어지면 더 올리지 말고 사람에게 알린다(이슈가 잘못 쪼개졌거나 명세가 비어 있을 수 있다).
- 근거: 작은 모델로 시작해서 검사에 떨어지면 올린다(캐스케이드). Anthropic의 [effort](https://platform.claude.com/docs/en/build-with-claude/effort)와 [모델 고르기](https://platform.claude.com/docs/en/about-claude/models/choosing-a-model) 문서대로 effort를 모델보다 먼저 조절하고, effort 수준은 모델끼리 비교하지 않는다(2026-12-07 확인).
- PR 본문 끝에 "## 하위 세션 기록"을 두고 한 줄로 남긴다: 크기, 실제로 돌린 모델과 effort, 시도 횟수, 올렸는지.
- 마일스톤이 끝나면 이 기록을 모아 표를 고칠지 제안한다. 어떤 크기가 자주 올라갔으면 그 줄의 시작값을 올리고, 한 번도 안 올라갔으면 내릴 수 있는지 본다. 바꾸는 것은 사람이 정한다.

## 다음 할 일 알려 주기

한 단계가 끝나면 보고 마지막에 "다음:"으로 시작하는 줄을 두고, 사람이 할 일과 부를 말을 그대로 복사해 쓸 수 있게 적는다. 다음 이슈 번호는 추측하지 말고 이슈 목록에서 찾는다. "다음 뭐 해?"라고 물으면 docs/NEXT.md와 이슈 상태를 보고 답한다.

| 끝난 것 | 다음 |
|---|---|
| project-bootstrap | Claude Code를 Opus 5.6으로 다시 열고, docs/idea.md에 첫 안을 쓴 뒤 메인 세션에 "기획 하위 세션으로 해 줘" |
| 기획 하위 세션(`/grill-with-docs` → `/to-spec` → `/to-tickets`) | 용어집, ADR, PRD를 확인해 합치기 → "이슈 #<첫 번호> 하위 세션으로 해 줘" |
| 이슈 구현 | 결과를 확인해 걸리는 것이 없으면 머지하고 알리기(작은 버그는 머지한 뒤 이슈에 적기, 걸리면 머지하지 않고 알리기) → 머지되면 하위 세션 보관, 워크트리·브랜치 지우기 → "이슈 #<다음 ready-for-agent 번호> 하위 세션으로 해 줘" |
| 쓰는 사람에게 달라진 것 하나가 완성됨 | "릴리즈 해 줘"를 제안한다(버전 규칙). 주인이 하라고 하면 낸다 |
| 단계의 이슈가 다 닫힘 | "다음 단계 기획 하위 세션으로 해 줘". 릴리즈는 위 행을 따른다 |
| 세션이 길어짐 | `/handoff` → 새 세션 |

## Git 규칙

| 항목 | 규칙 |
|---|---|
| 접두사 | Conventional Commits: feat, fix, docs, refactor, test, chore, ci, perf |
| 커밋 제목 | `접두사(범위): 요약`. 범위는 선택(소문자, 숫자, 하이픈). 요약은 한국어, 50자 안쪽(글자 수로 셈), 끝 마침표 없음 |
| 범위 이름 | 구성 요소 이름(PRD의 "구성 요소"): `contract`, `platforms`, `runtime`, `materials`, `mcp`, `bench`, `web` |
| 커밋 본문 | 왜 바꿨는지. 마지막 줄에 `Refs #이슈` |
| 깨지는 변경 | 제목에 `!`, 본문에 `BREAKING CHANGE:` |
| 브랜치 이름 | `접두사/이슈번호-짧은-영문-설명` |
| 작업 단위 | 이슈 하나 = 세션 하나 = 브랜치 하나 = PR 하나 |
| 강제 push | 하지 않는다. git-guardrails 훅(`.claude/hooks/block-dangerous-git.sh`)이 막고, dev와 main의 브랜치 규칙도 막는다 |

커밋 훅(`.githooks/commit-msg`)과 PR 제목 검사(`.github/workflows/pr-title.yml`)가 접두사, 범위 형식, `!`, 요약 길이, 끝 마침표를 검사한다. `Merge `, `Revert `, `fixup! `, `squash! `로 시작하는 제목은 통과시킨다.

## GitHub 규칙

| 항목 | 규칙 |
|---|---|
| 저장소 | `Pancheble/konuri`, 공개, MIT |
| 브랜치 | dev(기본 브랜치, PR이 들어감) + main(릴리즈 때만 빨리 감기로 올림) |
| 머지 방식 | 스쿼시 머지만. 머지하면 브랜치 삭제. 스쿼시 커밋의 제목은 PR 제목, 본문은 PR 본문 |
| 비밀 값 검사 | secret scanning과 push 보호를 켠다 |
| PR | 제목은 커밋 제목 형식. 본문은 템플릿(무엇을 바꿨나 / 왜(`Closes #`) / 확인한 방법 / 남긴 결정). 작업 중이면 초안 PR. 제목 접두사에 맞는 `type:*` 라벨을 붙인다(릴리즈 노트가 이 라벨로 묶인다) |
| 라벨 | `type:*`(접두사마다), `size:s`·`size:m`·`size:l`(이슈마다), `ready-for-agent`(사람 없이 에이전트가 바로 할 수 있는 이슈에만), `area:*`(범위 이름마다), `stage:1`·`stage:2`·`stage:3`·`stage:4`·`stage:5`·`stage:6`(단계마다) |
| 프로젝트 보드 | [konuri](https://github.com/users/Pancheble/projects/13): Todo, In Progress, In Review, Done. 이슈 자동 추가, 닫히거나 머지되면 Done |
| 브랜치 규칙 | dev: 삭제·강제 push 금지, PR 필수(승인 0명), 한 줄 기록, 필수 검사 `pr-title`과 CI(포맷·타입·테스트). main: 삭제·강제 push 금지, 한 줄 기록 |

CI(`.github/workflows/ci.yml`)가 PR마다 포맷 검사(`format`), 타입 검사(`types`), 테스트(`test`)를 돌린다. 세 검사는 `pr-title`과 함께 dev 브랜치 규칙의 필수 검사다.

## 검사 명령

uv로 돌린다. 처음 한 번 `uv sync`로 개발 도구를 깐다.

| 검사 | 명령 |
|---|---|
| 포맷 검사 | `uv run --locked ruff format --check` (고치기: `uv run ruff format`) |
| 타입 검사 | `uv run --locked pyright` |
| 테스트 | `uv run --locked pytest` |

코드는 `src/konuri/`(contract, runtime, materials, mcp, bench)와 `src/konuri_platforms/`(platforms, konuri의 다른 코드를 불러오지 않는다, ADR-0004)에 있다. 소개 페이지와 체험판의 원본은 `site/`에 있고 `uv run --locked python site/build.py`가 올릴 폴더(`_site/`, 커밋하지 않는다)를 만든다(ADR-0024). 작업 폴더 구조는 `docs/workspace.md`에 있다. 치지직·숲 내부 API 정리와 통일된 이름은 `docs/platforms/`에, 녹화 응답은 `tests/platforms/`에 있다.

## 버전 규칙

| 항목 | 규칙 |
|---|---|
| 방식 | 유의적 버전 태그 `vX.Y.Z` |
| 올리는 법 | feat는 Y, fix는 Z, 깨지는 변경은 X. 1.0 전에는 깨지는 변경도 Y |
| 언제 | 쓰는 사람에게 달라진 것 하나가 완성되면 끊는다. 이슈 수나 날짜로 끊지 않는다. 낼 때는 주인이 "릴리즈 해 줘"라고 할 때만 한다. 낼 것이 생기면 제안만 한다 |
| 끊는 곳 | 달라진 것 하나의 마지막 커밋이다. dev에 다음 일이 섞여 있으면 그 커밋까지만 main을 올린다. 이미 낸 태그는 옮기거나 다시 찍지 않는다 |
| 바로 내는 것 | 앞 릴리즈의 고장(보안 문제와 심각한 버그 포함)을 고친 것은 다음 기능을 기다리지 않고 Z를 올려 그것 하나로 낸다 |
| 깨지는 변경 | 달라진 것 하나로 보고 같은 기준으로 낸다. 따로 모아 두지 않는다 |
| 버전 계획 | 어느 버전에 무엇이 들어가는지는 `docs/NEXT.md`의 "버전 계획" 표에 적는다 |
| 릴리즈 노트 | `gh release create vX.Y.Z --generate-notes`. `.github/release.yml`이 `type:*` 라벨로 묶는다(기능, 수정, 문서, 그 밖에) |
| 패키지 파일의 버전 | 건드리지 않는다 |

"릴리즈 해 줘"를 받으면:

1. 마지막 태그 뒤에 머지된 PR을 보고 쓰는 사람에게 달라진 것(feat나 fix)이 완성됐는지 본다. 하나도 없으면 낼 것이 없다고 알리고 멈춘다. 있으면 `docs/NEXT.md`의 "버전 계획" 표에서 올릴 자리를 정하고, 끊을 커밋을 고른다. 그 달라진 것의 마지막 커밋이다. dev 끝에 다음 일이 섞였으면 끊을 커밋은 dev 끝이 아니다.
2. 릴리즈 노트를 미리 만들어 보여 주고 확정을 받는다.
3. `git push origin "<커밋>:refs/heads/main"`으로 main을 끊을 커밋까지 빨리 감기한다. 빨리 감기가 안 되면 멈추고 알린다.
4. `git ls-remote origin refs/heads/main`으로 main이 그 커밋을 가리키는 것을 확인한 뒤에 그 커밋에 `vX.Y.Z` 태그를 찍어 push한다(`git tag vX.Y.Z <커밋>`, `git push origin vX.Y.Z`). 그다음 `gh release create vX.Y.Z --generate-notes`. 태그를 먼저 찍는다. 태그가 없으면 `gh release create`가 dev 끝에 태그를 만든다.

## 규칙 바꾸기와 훅

Git 규칙을 바꾸면 같은 변경에서 .githooks/commit-msg와 PR 제목 검사도 새 규칙에서 다시 만들고, 맞는 예와 틀린 예로 확인한다.

이 레포를 새로 클론하면 `git config core.hooksPath .githooks`를 한 번 실행한다. 세션을 시작할 때 이 설정이 꺼져 있으면 켠다.

## Agent skills

### Issue tracker

이슈와 명세는 `Pancheble/konuri`의 GitHub 이슈에 둔다(`gh` CLI). See `docs/agents/issue-tracker.md`.

### Domain docs

single-context: 루트의 `GLOSSARY.md`와 `docs/adr/`. See `docs/agents/domain.md`.
