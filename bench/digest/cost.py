"""에이전트 기록(stream-json) 하나에서 시간과 토큰이 어디에 드는지 센다(#74). 숫자만 낸다.

    uv run --locked python bench/digest/cost.py <기록 파일>...

기록 파일 대신 재료 뽑기 로그(`bench/digest/add.py`의 출력, 확장자 .log)를 주면 단계마다 걸린 시간을 센다.

턴은 API 호출 하나다(같은 message id의 블록을 묶는다. 한 턴에 도구를 여러 개 부른다).
기록의 usage는 입력, 캐시 쓰기, 캐시 읽기만 믿을 수 있다. 출력 토큰은 스트림 시작 때 값이라 턴마다 맞지 않아서,
도구 입력과 글자 수에 비례해 나눈 어림이다(합은 result의 출력 토큰에 맞춘다). 도구 결과 토큰은 다음 턴의 컨텍스트가
늘어난 만큼에서 앞 턴의 출력을 뺀 어림이다(컴팩트 앞의 턴은 글자 수 비율로 어림한다).
"""

import collections
import json
import re
import statistics
import sys
from datetime import datetime
from typing import Any

import numpy

# 달러/백만 토큰. 기록 12개의 modelUsage와 costUSD에 정확히 맞게 거꾸로 푼 값이다(Opus 5.5).
PRICE = {"write": 8.0, "read": 0.2, "out": 20.0}
READ_TOOLS = {"query", "read_chat", "read_lines", "search", "capture", "read_progress", "read_node"}
MEMORY_TOOLS = {"write_memory", "read_memory", "delete_memory", "promote_memory", "read_memory_index"}
CANDIDATE_TOOLS = {"write_candidate", "read_candidate", "delete_candidate"}


def _t(s: str) -> float:
    return datetime.fromisoformat(s).timestamp()


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "".join(b.get("text", "") for b in content if isinstance(b, dict))


def _fields(parts: collections.Counter[str], name: str, args: dict[str, Any]) -> None:
    """쓰기 도구의 입력이 무엇으로 이뤄졌는지 글자로 센다(후보, 문서, 마디 안의 칸마다)."""
    for key, value in args.items():
        for sub, inner in value.items() if isinstance(value, dict) else [("", value)]:
            parts[f"{name}.{key}.{sub}"] += len(json.dumps(inner, ensure_ascii=False))
            if sub == "body":
                parts[f"{name}.{key}.body 안의 ## 칸 이름 줄"] += sum(
                    len(x) + 1 for x in inner.splitlines() if x.startswith("## ")
                )


def _piece(parts: collections.Counter[str], raw: str) -> None:
    """read_piece 결과가 무엇으로 이뤄졌는지 글자로 센다."""
    try:
        piece = json.loads(raw)
    except ValueError:
        return
    parts["read_piece.전체"] += len(raw)
    parts["read_piece.줄 전체"] += len(json.dumps(piece["lines"], ensure_ascii=False, separators=(",", ":")))
    parts["read_piece.줄의 text"] += sum(len(x["text"]) for x in piece["lines"])
    parts["read_piece.줄 수"] += len(piece["lines"])
    parts["read_piece.chat"] += len(json.dumps(piece["chat"], ensure_ascii=False, separators=(",", ":")))
    parts["read_piece.signals"] += len(json.dumps(piece["signals"], ensure_ascii=False, separators=(",", ":")))


def read(path: str) -> dict[str, Any]:
    turns: list[dict[str, Any]] = []
    by_id: dict[str, dict[str, Any]] = {}
    results: dict[str, tuple[float, int, bool]] = {}
    compacts: list[dict[str, Any]] = []
    result: dict[str, Any] = {}
    start = None
    pending_think = 0
    names: dict[str, str] = {}
    seen: set[tuple[str, str]] = set()
    parts: collections.Counter[str] = collections.Counter()
    for line in open(path, encoding="utf-8"):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        kind = e.get("type")
        if e.get("parent_tool_use_id"):
            continue  # 하위 에이전트의 메시지. 나눠 읽은 기록은 split.py가 센다(여기서는 메인만 센다).
        if kind == "system":
            sub = e.get("subtype")
            if sub == "init":
                start = start or (_t(e["written_at"]) if e.get("written_at") else None)
            elif sub == "thinking_tokens":
                pending_think += e.get("estimated_tokens_delta", 0)
            elif sub == "compact_boundary":
                meta = e["compact_metadata"]
                compacts.append(
                    dict(after=len(turns), ts=_t(e["written_at"]), pre=meta["pre_tokens"],
                         post=meta["post_tokens"], ms=meta["duration_ms"])
                )  # fmt: skip
        elif kind == "assistant":
            m = e["message"]
            ts = _t(e["timestamp"])
            if m["id"] not in by_id:
                u = m["usage"]
                turn = dict(
                    first=ts, last=ts, tools=[], text=0, think=pending_think,
                    read=u["cache_read_input_tokens"], write=u["cache_creation_input_tokens"],
                    ctx=u["input_tokens"] + u["cache_read_input_tokens"] + u["cache_creation_input_tokens"],
                )  # fmt: skip
                pending_think = 0
                by_id[m["id"]] = turn
                turns.append(turn)
            turn = by_id[m["id"]]
            turn["last"] = ts
            for b in m["content"]:
                if b.get("type") == "tool_use":
                    name = b["name"].removeprefix("mcp__konuri__")
                    names[b["id"]] = name
                    if name in ("write_candidate", "write_memory", "write_node"):
                        _fields(parts, name, b["input"])
                        label = next((v.get("name") or v.get("id") for v in b["input"].values() if isinstance(v, dict)), "")
                        if (name, label) in seen:
                            parts[f"{name} 같은 이름을 다시 쓴 호출"] += 1
                        seen.add((name, label))
                    turn["tools"].append((name, len(json.dumps(b["input"], ensure_ascii=False)), b["id"], b["input"]))
                elif b.get("type") == "text":
                    turn["text"] += len(b["text"])
        elif kind == "user" and isinstance(e["message"]["content"], list):
            for b in e["message"]["content"]:
                if b.get("type") == "tool_result":
                    if names.get(b["tool_use_id"]) == "read_piece":
                        _piece(parts, _text(b["content"]))
                    results[b["tool_use_id"]] = (_t(e["timestamp"]), len(_text(b["content"])), bool(b.get("is_error")))
        elif kind == "result":
            result = e
    return dict(turns=turns, results=results, compacts=compacts, result=result, start=start, parts=parts)


def phases(turns: list[dict[str, Any]]) -> list[str]:
    """턴마다 단계 이름. 도구를 보고 정한다. 조각마다 읽고 쓰는 turn과 다 읽은 뒤의 turn을 나눈다."""
    names = [{t[0] for t in turn["tools"]} for turn in turns]
    firsts = [i for i, n in enumerate(names) if "read_piece" in n]
    if not firsts:
        return ["조각 읽기 없음"] * len(turns)
    # 마지막 조각의 마디(자식 없는 write_node)를 쓴 턴까지가 조각 안이다.
    last_piece = max(
        i for i, turn in enumerate(turns)
        if any(t[0] == "write_node" and not t[3].get("node", {}).get("children") for t in turn["tools"])
    )  # fmt: skip
    # 점수를 매기던 때(#191 전)의 기록에서는 list_candidates가 둘씩 견주려고 부른 것이다.
    after = "둘씩 견주기" if any("rank_candidates" in n for n in names) else "거르기, group, 제목"
    out: list[str] = []
    for i, n in enumerate(names):
        if i < firsts[0]:
            out.append("준비(지난 클립 읽기와 메모리)")
        elif i <= last_piece:
            if "read_piece" in n:
                out.append("조각 읽기(+앞 조각의 요약 마디)")
            elif n & CANDIDATE_TOOLS:
                out.append("후보(+메모리)" if n & MEMORY_TOOLS else "후보")
            elif n & MEMORY_TOOLS:
                out.append("메모리")
            elif "write_node" in n:
                out.append("요약 마디")
            else:
                out.append("확인(query, read_chat 따위)")
        elif n & {"write_raw", "write_digest"}:  # write_digest는 정리를 없애기(#114) 전의 기록이다
            out.append("raw 만들기")
        elif n & {"list_candidates", "rank_candidates", "sift_candidates", "group_candidates", "title_candidates"}:
            out.append(after)
        elif n & {"write_node", "descend"}:
            out.append("요약 나무 올리기")
        elif n & MEMORY_TOOLS:
            out.append("메모리 정리")
        elif n & READ_TOOLS:
            out.append("끝: 확인(read_progress 따위)")
        else:
            out.append("raw 만들기")
    return out


def analyze(path: str) -> dict[str, Any]:
    run = read(path)
    if not run["turns"]:
        return {}
    turns, results, compacts, res = run["turns"], run["results"], run["compacts"], run["result"]
    usage = res.get("usage", {})
    # 출력 토큰: 글자 수에 비례해 나누고, 생각 토큰은 따로 나눈다.
    think_total = usage.get("output_tokens_details", {}).get("thinking_tokens", 0)
    think_est = sum(t["think"] for t in turns) or 1
    chars = sum(c for t in turns for _, c, _, _ in t["tools"]) + sum(t["text"] for t in turns)
    k = (usage.get("output_tokens", 0) - think_total) / max(chars, 1)
    for t in turns:
        t["think_out"] = t["think"] * think_total / think_est
        t["out"] = (sum(c for _, c, _, _ in t["tools"]) + t["text"]) * k + t["think_out"]
    # 도구 결과 토큰: 턴마다 컨텍스트가 늘어난 만큼(Δ)을 출력 글자 수, 결과 글자 수, 상수로 회귀해 결과 글자당 토큰을 얻는다.
    cut = {c["after"] for c in compacts}
    rows: list[list[float]] = []
    delta: list[float] = []
    for i, t in enumerate(turns):
        t["res_chars"] = sum(results.get(tid, (0, 0, False))[1] for _, _, tid, _ in t["tools"])
        t["out_chars"] = sum(c for _, c, _, _ in t["tools"]) + t["text"]
        if i + 1 < len(turns) and (i + 1) not in cut:
            rows.append([t["out_chars"], t["res_chars"], 1])
            delta.append(turns[i + 1]["ctx"] - t["ctx"])
    ratio = float(numpy.linalg.lstsq(numpy.array(rows, float), numpy.array(delta, float), rcond=None)[0][1]) if rows else 0.0
    grown = 0.0
    for i, t in enumerate(turns):
        t["res_tokens"] = t["res_chars"] * ratio
        if i + 1 < len(turns) and (i + 1) not in cut:
            grown += turns[i + 1]["ctx"] - t["ctx"]
    # 컨텍스트에 들어간 토큰은 한 번 쓰이고(다음 턴), 컴팩트나 끝까지 남은 턴 수만큼 읽힌다.
    epoch_end: list[int] = []
    for i in range(len(turns)):
        j = i
        while j + 1 < len(turns) and (j + 1) not in cut:
            j += 1
        epoch_end.append(j)
    for i, t in enumerate(turns):
        stays = i + 1 < len(turns) and (i + 1) not in cut
        t["keep"] = (PRICE["write"] + PRICE["read"] * max(epoch_end[i] - i - 1, 0)) / 1e6 if stays else 0.0
    # 캐시 쓰기는 다음 턴에 일어나지만 그 토큰은 이 턴이 낸 것이다. 낸 턴에 붙인다.
    for i, t in enumerate(turns):
        t["paid"] = turns[i + 1]["write"] if i + 1 < len(turns) and (i + 1) not in cut else 0
    turns[0]["paid"] += turns[0]["write"]
    # 시간: 턴의 말 시간(앞 일이 끝난 때부터 마지막 블록까지)과 도구를 기다린 시간.
    labels = phases(turns)
    prev_end = run["start"] or (turns[0]["first"] if turns else 0)
    for i, t in enumerate(turns):
        for c in compacts:
            if c["after"] == i:
                prev_end = max(prev_end, c["ts"])
        t["llm"] = max(t["last"] - prev_end, 0)
        done = [(results[tid][0], name) for name, _, tid, _ in t["tools"] if tid in results]
        t["wait"], t["slow"] = (max(done)[0] - t["last"], max(done)[1]) if done else (0.0, "")
        t["wait"] = max(t["wait"], 0)
        prev_end = max([t["last"], *[d[0] for d in done]])
        t["label"] = labels[i]
    tools: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for t in turns:
        extra = t["text"] * k + t["think_out"]
        tools["(도구 아님: 글과 생각)"]["out"] += extra
        tools["(도구 아님: 글과 생각)"]["usd"] += extra * (PRICE["out"] / 1e6 + t["keep"])
        for name, c, tid, _ in t["tools"]:
            r = results.get(tid, (0, 0, False))
            row = tools[name]
            row["calls"] += 1
            row["errors"] += r[2]
            row["out"] += c * k
            row["result_chars"] += r[1]
            row["result_tokens"] += r[1] * ratio
            row["usd"] += c * k * (PRICE["out"] / 1e6 + t["keep"]) + r[1] * ratio * t["keep"]
        if t["slow"]:
            tools[t["slow"]]["wait"] += t["wait"]
    phase: dict[str, collections.Counter[str]] = collections.defaultdict(collections.Counter)
    for c in compacts:
        if c["after"] < len(turns):
            phase["컴팩트 뒤 다시 쓴 캐시"]["write"] += turns[c["after"]]["write"]
    for t in turns:
        row = phase[t["label"]]
        row["turns"] += 1
        row["llm"] += t["llm"]
        row["wait"] += t["wait"]
        row["write"] += t["paid"]
        row["read"] += t["read"]
        row["out"] += t["out"]
    for row in phase.values():
        row["usd"] = (row["write"] * PRICE["write"] + row["read"] * PRICE["read"] + row["out"] * PRICE["out"]) / 1e6
    return dict(
        path=path, turns=turns, compacts=compacts, result=res, tools=tools, phase=phase, k=k, ratio=ratio,
        grown=grown, start=run["start"], parts=run["parts"],
    )  # fmt: skip


def report(a: dict[str, Any]) -> None:
    turns, res = a["turns"], a["result"]
    usage, model = res.get("usage", {}), next(iter(res.get("modelUsage", {}).values()), {})
    print(a["path"])
    calls = sum(len(t["tools"]) for t in turns)
    print(f"  턴(API 호출) {len(turns)}번, 도구 호출 {calls}번, 컴팩트 {len(a['compacts'])}번, 출력 1글자 {a['k']:.2f}토큰, 결과 1글자 {a['ratio']:.2f}토큰")
    if model:
        print(
            f"  컴팩트가 쓴 것(modelUsage - usage): 입력 {model['inputTokens'] - usage['input_tokens']:,}, "
            f"캐시 쓰기 {model['cacheCreationInputTokens'] - usage['cache_creation_input_tokens']:,}, "
            f"캐시 읽기 {model['cacheReadInputTokens'] - usage['cache_read_input_tokens']:,}, "
            f"출력 {model['outputTokens'] - usage['output_tokens']:,} 토큰"
        )
    print("  도구: 이름 | 호출 | 거절 | 결과 토큰(어림) | 낸 출력 토큰(어림) | 기다린 초 | 정가 어림(달러)")
    for name, row in sorted(a["tools"].items(), key=lambda kv: -kv[1]["usd"]):
        print(
            f"    {name} | {row['calls']:.0f} | {row['errors']:.0f} | {row['result_tokens']:,.0f} | "
            f"{row['out']:,.0f} | {row['wait']:.0f} | {row['usd']:.2f}"
        )
    shared = sum(row["usd"] for row in a["tools"].values())
    print(f"  도구에 나눈 정가 어림 {shared:.2f}달러(전체 {res.get('total_cost_usd', 0):.2f}달러. 나머지는 처음 프롬프트, 호출 틀, 컴팩트)")
    print("  단계: 이름 | 턴 | 말한 초 | 도구 기다린 초 | 캐시 쓰기 | 캐시 읽기 | 출력 토큰(어림) | 정가 어림(달러)")
    for name, row in a["phase"].items():
        print(
            f"    {name} | {row['turns']:.0f} | {row['llm']:.0f} | {row['wait']:.0f} | "
            f"{row['write']:,.0f} | {row['read']:,.0f} | {row['out']:,.0f} | {row['usd']:.2f}"
        )
    for key, n in sorted(a["parts"].items()):
        print(f"  {key}: {n:,}{'번' if '호출' in key else '글자'}")
    for c in a["compacts"]:
        nxt = turns[c["after"]] if c["after"] < len(turns) else None
        print(
            f"  컴팩트: {c['after']}번째 턴 뒤, 앞 {c['pre']:,} → 뒤 {c['post']:,} 토큰, {c['ms'] / 1000:.0f}초"
            + (f", 다음 턴 캐시 쓰기 {nxt['write']:,}, 캐시 읽기 {nxt['read']:,}" if nxt else "")
        )
    out_all = sum(t["out"] for t in turns)
    res_all = sum(t["res_tokens"] for t in turns)
    print(
        f"  컨텍스트가 컴팩트 아닌 턴에서 는 합 {a['grown']:,.0f} = 출력 어림 {out_all:,.0f} + 결과 어림 {res_all:,.0f} + 나머지(호출 틀, 시스템 알림 따위) {a['grown'] - out_all - res_all:,.0f}"
    )
    ctx = [t["ctx"] for t in turns]
    reads = sum(t["read"] for t in turns)
    cut = {c["after"] for c in a["compacts"]}
    same = sum(ctx[i - 1] for i in range(1, len(ctx)) if i not in cut)
    same_read = sum(turns[i]["read"] for i in range(1, len(ctx)) if i not in cut)
    print(
        f"  컨텍스트: 처음 {ctx[0]:,}, 마지막 {ctx[-1]:,}, 가장 큰 것 {max(ctx):,}, 평균 {sum(ctx) // len(ctx):,}; "
        f"캐시 읽기 합 {reads:,}; 컴팩트 아닌 턴의 캐시 읽기 {same_read:,} 대 앞 턴 컨텍스트 {same:,}"
    )
    llm = [t["llm"] for t in turns]
    out = [t["out"] for t in turns]
    wait = sum(t["wait"] for t in turns)
    compact = sum(c["ms"] for c in a["compacts"]) / 1000
    print(
        f"  시간: 말한 {sum(llm):.0f}초, 도구 기다림 {wait:.0f}초, 컴팩트 {compact:.0f}초, "
        f"전체 {res.get('duration_ms', 0) / 1000:.0f}초, API {res.get('duration_api_ms', 0) / 1000:.0f}초"
    )
    small = [t["llm"] for t in turns if t["out"] < 500]
    if small:
        print(f"  출력 500토큰 아래 턴 {len(small)}개의 말한 시간: 중앙값 {statistics.median(small):.1f}초, 가장 긴 것 {max(small):.0f}초")
    # 조각 하나: read_piece를 부른 턴부터 다음 read_piece를 부른 턴 앞까지(마지막 조각은 끝까지의 조각 안 턴)
    starts = [i for i, t in enumerate(turns) if any(x[0] == "read_piece" for x in t["tools"])]
    if starts:
        last = max((i for i, t in enumerate(turns) if t["label"] != "조각 읽기 없음" and t["label"].split("(")[0] not in ("요약 나무 올리기", "둘씩 견주기", "메모리 정리", "raw 만들기", "끝: 확인")), default=len(turns) - 1)
        ends = [*starts[1:], last + 1]
        secs = [sum(t["llm"] + t["wait"] for t in turns[i:j]) for i, j in zip(starts, ends)]
        outs = [sum(t["out"] for t in turns[i:j]) for i, j in zip(starts, ends)]
        print(
            f"  조각 하나(읽기부터 다음 읽기 앞까지): {len(secs)}개, 중앙값 {statistics.median(secs):.0f}초, "
            f"가장 짧은 {min(secs):.0f}초, 가장 긴 {max(secs):.0f}초, 출력 중앙값 {statistics.median(outs):,.0f}토큰"
        )
        print("  조각마다 초: " + " ".join(f"{x:.0f}" for x in secs))
    if len(turns) > 2:
        fit = statistics.linear_regression(out, llm)
        r = statistics.correlation(out, llm)
        # 출력 1000토큰당 초와 출력이 없을 때의 초
        print(f"  말한 시간 ~ 출력 토큰: 출력 1000토큰마다 {fit.slope * 1000:.1f}초, 바탕 {fit.intercept:.1f}초, 상관 {r:.2f}")
        r2 = statistics.correlation(ctx, llm)
        print(f"  말한 시간 ~ 컨텍스트 크기: 상관 {r2:.2f}")


def materials(path: str) -> None:
    """add.py의 로그("  261.5s running 받아쓰기 0%")에서 단계마다 걸린 시간을 센다. 단계는 하나씩 차례로 적힌다."""
    steps: list[tuple[float, str]] = []
    for line in open(path, encoding="utf-8"):
        m = re.match(r"\s*([\d.]+)s (running|done) (.*)", line)
        if m:
            steps.append((float(m[1]), re.sub(r" \d+%.*", "", m[3]) if m[2] == "running" else "끝"))
    print(path)
    for (began, name), (ended, _) in zip(steps, steps[1:]):
        print(f"  {name} | 시작 {began:.0f}초 | 걸린 {ended - began:.0f}초")
    print(f"  전체 {steps[-1][0]:.0f}초")


def main(paths: list[str]) -> None:
    for path in paths:
        if path.endswith(".log"):
            materials(path)
        elif a := analyze(path):
            report(a)
        else:
            print(f"{path}\n  턴이 없다")


if __name__ == "__main__":
    main(sys.argv[1:])
