"""HAR에서 쿠키, 토큰, 인증 헤더를 지운다. 원본 HAR은 커밋하지 않고 이것을 거친 것만 커밋한다.

    python -m konuri_platforms.har har 원본.har 지운.har 남길_주소_정규식 [버릴_주소_정규식]
    python -m konuri_platforms.har responses 나갈_폴더 녹화_응답...

값만 `REDACTED`로 바꾸고 이름은 남긴다(어느 요청이 쿠키를 보냈는지는 API 정리에 필요하다).
`scrub`과 `leaks`는 같은 걸음을 쓴다: `leaks`가 찾는 것은 `scrub`이 바꿀 곳 전부다.
"""

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REDACTED = "REDACTED"

# 값이 비밀인 이름(헤더, 쿠키, 쿼리, JSON 키). `author`, `:authority`, `rowKey`는 걸리지 않는다.
_NAME = (
    r"cookie|auth(?!or|[-_]?no)|token|tkn|secret|passw|signature|credential|csrf|xsrf|ticket"
    r"|api[-_]?key|inkey|hdnts|__gda__|_lsu_sa_|session[-_]?(?:id|key)|nid_(?:aut|ses|jkl)"
)
_SENSITIVE = re.compile(rf"(?i)(?:{_NAME})|^key$")
# 글 안에 든 `이름=값`(주소의 쿼리, 폼 본문, 쿠키 글자열)
_PAIR = re.compile(rf"(?i)((?:\b|_)(?:[\w.-]*(?:{_NAME})[\w.-]*|key)=)(?!{REDACTED})[^&;#\s\"'<>]+")
# 이름과 상관없이 값만 봐도 비밀이거나 남의 것인 것: JWT, Bearer 값, 메일 주소
_VALUE = re.compile(
    r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*|(?i:bearer)\s+(?!REDACTED)[\w.~+/=-]{8,}"
    r"|[\w.+-]+@[\w-]+\.[a-z]{2,}(?:\.[a-z]{2,})?"
)


def _text(text: str, path: str, found: list[str]) -> str:
    if text[:1] in "{[":  # JSON이 글자열로 든 것(응답 본문, 보낸 본문, 웹소켓 메시지)
        try:
            inner = json.loads(text)
        except ValueError:
            pass
        else:
            before = len(found)
            inner = _walk(inner, path, found)
            return json.dumps(inner, ensure_ascii=False) if len(found) > before else text
    cleaned = _VALUE.sub(REDACTED, _PAIR.sub(rf"\1{REDACTED}", text))
    if cleaned != text:
        found.append(path)
    return cleaned


def _walk(node: Any, path: str, found: list[str], in_cookies: bool = False) -> Any:
    if isinstance(node, str):
        return _text(node, path, found)
    if isinstance(node, list):
        return [_walk(v, f"{path}[{i}]", found, in_cookies) for i, v in enumerate(node)]  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]
    if not isinstance(node, dict):
        return node
    name = node.get("name")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    named = isinstance(name, str) and "value" in node and (in_cookies or _SENSITIVE.search(name))
    out: dict[str, Any] = {}
    for key, value in node.items():  # pyright: ignore[reportUnknownVariableType]
        key = str(key)  # pyright: ignore[reportUnknownArgumentType]
        here = f"{path}.{key}"
        secret = (named and key == "value") or _SENSITIVE.search(key)
        if secret and isinstance(value, (str, int, float)) and not isinstance(value, bool):
            if value not in (REDACTED, ""):
                found.append(here)
                value = REDACTED
            out[key] = value
        else:
            out[key] = _walk(value, here, found, in_cookies or key == "cookies")
    return out


def scrub(har: Any) -> Any:
    """쿠키, 토큰, 인증 헤더의 값을 지운 HAR을 돌려준다."""
    return _walk(har, "har", [])


def leaks(har: Any) -> list[str]:
    """아직 지워지지 않은 곳의 경로. 비어 있으면 커밋해도 된다."""
    found: list[str] = []
    _walk(har, "har", found)
    return found


def _first(node: Any, n: int) -> Any:
    if isinstance(node, list):
        return [_first(v, n) for v in node[:n]]  # pyright: ignore[reportUnknownVariableType]
    if isinstance(node, dict):
        return {k: _first(v, n) for k, v in node.items()}  # pyright: ignore[reportUnknownVariableType]
    return node


def slim(har: Any, keep: str, drop: str = "^$") -> Any:
    """커밋할 만큼만 남긴다.

    주소가 `keep`에 맞고 `drop`에 맞지 않는 JSON·XML 응답을 엔드포인트마다 둘까지 남기고(본문 있는 것 먼저),
    JSON 본문의 목록은 앞의 셋만 남긴다(모양은 남고 크기와 남의 글은 줄어든다).
    """
    seen: dict[str, int] = {}
    kept: list[Any] = []
    # 본문이 담긴 것을 먼저 세어야 본문 없는 것이 자리를 차지하지 않는다
    entries = sorted(
        har["log"]["entries"], key=lambda e: not e["response"].get("content", {}).get("text")
    )
    for entry in entries:
        request, content = entry["request"], entry["response"].get("content", {})
        url, text = request["url"], content.get("text") or ""
        if request["method"] == "OPTIONS" or not re.search(keep, url) or re.search(drop, url):
            continue
        path, _, query = url.partition("?")
        names = sorted(pair.split("=")[0] for pair in query.split("&"))
        key = f"{request['method']} {re.sub(r'[0-9a-f]{32}|[0-9]+', 'N', path)} {names}"
        if text.startswith("<?xml") or (
            not text and re.search("json|xml", content.get("mimeType", ""))
        ):
            body = text  # 본문이 안 담긴 요청도 어떤 요청이 있었는지는 남긴다
        else:
            try:
                body = json.dumps(_first(json.loads(text), 3), ensure_ascii=False)
            except ValueError:
                continue
        seen[key] = seen.get(key, 0) + 1
        if seen[key] <= 2:
            content = {**content, "text": body, "size": len(body.encode())}
            kept.append({**entry, "response": {**entry["response"], "content": content}})
    return {**har, "log": {**har["log"], "entries": kept}}


# 시청자를 가리키는 값: 치지직 JSON의 키(글자열 안의 JSON, 작은따옴표로 적힌 후원 순위 포함)와
# 숲 채팅 XML의 태그
_VIEWER = re.compile(
    r"""(\\*["'](userIdHash|nick[nN]ame|profileImageUrl)\\*["']:\s*\\*["'])([^"'\\]+)"""
    r"|(<(u|n|s|sn)>(?:<!\[CDATA\[)?)([^<\]]+)"
)


def pseudonymize(text: str, viewers: dict[str, int]) -> str:
    """녹화 응답에서 시청자의 아이디와 닉네임을 가짜로 바꾼다. 같은 시청자는 같은 가짜를 받는다."""

    def fake(match: re.Match[str]) -> str:
        prefix, kind, value = match.group(1, 2, 3) if match.group(1) else match.group(4, 5, 6)
        number = viewers.setdefault(value, len(viewers) + 1)
        if kind == "userIdHash":
            return prefix + hashlib.md5(str(number).encode()).hexdigest()
        if kind == "profileImageUrl":
            return prefix
        return prefix + (
            f"시청자{number}" if kind in ("nickname", "nickName", "n", "sn") else f"viewer{number}"
        )

    return _VIEWER.sub(fake, text)


def main() -> None:
    mode, *args = sys.argv[1:]
    if mode == "har":
        src, dst, *patterns = args
        har = scrub(slim(json.loads(Path(src).read_text()), *patterns))
        assert leaks(har) == [], leaks(har)
        Path(dst).write_text(json.dumps(har, ensure_ascii=False, indent=1) + "\n")
        print(f"{dst}: 요청 {len(har['log']['entries'])}개")
    elif mode == "responses":
        out, *sources = args
        viewers: dict[str, int] = {}
        for src in sources:
            text = Path(src).read_text()
            try:
                text = json.dumps(scrub(json.loads(text)), ensure_ascii=False)
            except ValueError:
                text = scrub(text)
            assert leaks(text) == [], leaks(text)
            (Path(out) / Path(src).name).write_text(pseudonymize(text, viewers) + "\n")
        print(f"{out}: 녹화 응답 {len(sources)}개, 시청자 {len(viewers)}명")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
