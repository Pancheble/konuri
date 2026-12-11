#!/bin/sh
# konuri MCP만 붙인 화면 없는 Claude Code에게 정리를 만들게 하거나(digest) 후보만 다시 채점하게 한다(rescore).
#
#     sh bench/digest/agent.sh digest|rescore <작업 폴더> <원고 주소> <모델> <기록 파일> [절차 파일]
#
# 다른 도구와 설정은 모두 끈다. digest의 프롬프트는 make_digest가 주는 글(절차 + 원고 주소) 그대로다.
# 절차의 문장을 바꿔 볼 때는(#17) 바꾼 절차를 파일로 넘긴다. 안 넘기면 레포의 PROCEDURE다.
# rescore는 `python -m konuri.bench.clips strip`으로 점수를 지운 복사본에서 돌린다.
# 기록(stream-json)에는 받아쓰기와 채팅 글이 들어 있으니 레포 밖에 둔다. 든 토큰과 시간은 usage.py로 센다.
repo=$(cd "$(dirname "$0")/../.." && pwd)
kind=$1 ws=$(cd "$2" && pwd) url=$3 model=$4 log=$5 procedure=${6:-}
py() { uv run --locked --directory "$repo" python -c "$@"; }
case $kind in
  digest) prompt="$(if [ -n "$procedure" ]; then cat "$procedure"; else py 'from konuri.mcp import PROCEDURE; print(PROCEDURE)'; fi)
이 원고로 정리를 만들어 줘: $url" ;;
  rescore) prompt="$(py 'import sys; from konuri.bench.clips import RESCORE; print(RESCORE.format(location=sys.argv[1]))' "$url")" ;;
  *) echo "digest나 rescore예요: $kind" >&2; exit 2 ;;
esac
config="{\"mcpServers\":{\"konuri\":{\"command\":\"uv\",\"args\":[\"run\",\"--locked\",\"--directory\",\"$repo\",\"konuri\",\"--workspace\",\"$ws\"]}}}"
claude -p "$prompt" --setting-sources "" --tools "" --strict-mcp-config --mcp-config "$config" \
  --allowedTools mcp__konuri --model "$model" --output-format stream-json --verbose \
  < /dev/null > "$log" 2> "$log.err"
