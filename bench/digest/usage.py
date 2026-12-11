"""에이전트 기록(stream-json)에서 든 토큰, 시간, 도구 호출 수를 센다.

    python bench/digest/usage.py <기록 파일>...
"""

import collections
import json
import sys

for path in sys.argv[1:]:
    calls: collections.Counter[str] = collections.Counter()
    refused = compacts = 0
    result = None
    for line in open(path, encoding="utf-8"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type")
        if kind == "assistant":
            for block in event["message"]["content"]:
                if block.get("type") == "tool_use":
                    calls[block["name"].removeprefix("mcp__konuri__")] += 1
        elif kind == "user" and isinstance(event["message"]["content"], list):
            refused += sum(
                block.get("type") == "tool_result" and bool(block.get("is_error"))
                for block in event["message"]["content"]
            )
        elif kind == "system" and "compact" in str(event.get("subtype")):
            compacts += 1
        elif kind == "result":
            result = event
    print(path)
    print(f"  도구 호출 {sum(calls.values())}번(거절 {refused}번), 컴팩트 {compacts}번")
    print("  " + ", ".join(f"{name} {n}" for name, n in calls.most_common()))
    if result:
        for model, used in result.get("modelUsage", {}).items():
            print(
                f"  {model}: 입력 {used['inputTokens']:,}, 캐시 쓰기 {used['cacheCreationInputTokens']:,}, "
                f"캐시 읽기 {used['cacheReadInputTokens']:,}, 출력 {used['outputTokens']:,} 토큰"
            )
        print(
            f"  {result['duration_ms'] / 1000:.0f}초, 정가 {result['total_cost_usd']:.2f}달러, "
            f"끝난 모양 {result.get('subtype')}"
        )
