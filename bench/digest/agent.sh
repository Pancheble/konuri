#!/bin/sh
# konuri MCP만 붙인 화면 없는 Claude Code에게 raw를 만들게 하거나(digest, split) 후보만 다시 채점하게 한다(rescore).
#
#     sh bench/digest/agent.sh digest|split|rescore <작업 폴더> <원고 주소> <모델> <기록 파일> [절차 파일] [덧붙일 말]
#
# 다른 도구와 설정은 모두 끈다. digest의 프롬프트는 make_raw가 주는 글(절차 + 원고 주소) 그대로다.
# split은 digest에 하위 에이전트를 띄우는 도구(Agent) 하나만 더 준다. 그러면 절차대로 조각을 나눠 맡긴다(ADR-0015).
# digest는 그 도구가 없으니 하위 에이전트를 못 띄우는 에이전트처럼 차례로 읽는다.
# 절차의 문장을 바꿔 볼 때는(#17) 바꾼 절차를 파일로 넘긴다. 안 넘기면(또는 ""이면) 레포의 PROCEDURE다.
# 덧붙일 말은 편집자가 하는 말처럼 프롬프트 끝에 붙는다(예: "4갈래로 나눠 읽어 줘").
# rescore는 `python -m konuri.bench.clips strip`으로 점수를 지운 복사본에서 돌린다.
# BUDGET=26처럼 주면 정가가 거기 닿을 때 멈춘다. 하위 에이전트 몫도 세고, 돌던 요청만큼은 조금 넘을 수 있다.
# 기록(stream-json)에는 받아쓰기와 채팅 글이 들어 있으니 레포 밖에 둔다. 든 토큰과 시간은 usage.py와 cost.py로 센다.
repo=$(cd "$(dirname "$0")/../.." && pwd)
kind=$1 ws=$(cd "$2" && pwd) url=$3 model=$4 log=$5 procedure=${6:-} more=${7:-}
py() { uv run --locked --directory "$repo" python -c "$@"; }
tools=
case $kind in
  digest|split) prompt="$(if [ -n "$procedure" ]; then cat "$procedure"; else py 'from konuri.mcp import PROCEDURE; print(PROCEDURE)'; fi)
이 원고로 raw를 만들어 줘: $url${more:+ $more}"
    [ "$kind" = split ] && tools=Agent ;;
  rescore) prompt="$(py 'import sys; from konuri.bench.clips import RESCORE; print(RESCORE.format(location=sys.argv[1]))' "$url")" ;;
  *) echo "digest, split, rescore 가운데 하나예요: $kind" >&2; exit 2 ;;
esac
config="{\"mcpServers\":{\"konuri\":{\"command\":\"uv\",\"args\":[\"run\",\"--locked\",\"--directory\",\"$repo\",\"konuri\",\"--workspace\",\"$ws\"]}}}"
# 화면 없는 Claude Code는 메인의 마지막 턴에서 10분이 지나면 뒤에서 도는 하위 에이전트를 끊는다(4갈래로 읽다가
# 조각 17개 가운데 12개에서 끊겼다, #78). 끝까지 기다리게 한다. 풀리는지는 10분 넘게 도는 실행으로 확인하지 못했다.
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 claude -p "$prompt" --setting-sources "" --tools "$tools" --strict-mcp-config --mcp-config "$config" \
  ${BUDGET:+--max-budget-usd "$BUDGET"} --allowedTools mcp__konuri $tools --model "$model" --output-format stream-json --verbose \
  < /dev/null > "$log" 2> "$log.err"
