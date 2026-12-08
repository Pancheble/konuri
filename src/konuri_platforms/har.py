"""HAR에서 쿠키, 토큰, 인증 헤더를 지운다. 원본 HAR은 커밋하지 않고 이것을 거친 것만 커밋한다.

    python -m konuri_platforms.har 원본.har 지운.har [남길 호스트 ...]

값만 `REDACTED`로 바꾸고 이름은 남긴다(어느 요청이 쿠키를 보냈는지는 API 정리에 필요하다).
`scrub`과 `leaks`는 같은 걸음을 쓴다: `leaks`가 찾는 것은 `scrub`이 바꿀 곳 전부다.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

REDACTED = "REDACTED"

# 값이 비밀인 이름(헤더, 쿠키, 쿼리, JSON 키). `author`, `:authority`, `rowKey`는 걸리지 않는다.
_NAME = (
    r"cookie|auth(?!or)|token|tkn|secret|passw|signature|credential|csrf|xsrf|ticket"
    r"|api[-_]?key|inkey|hdnts|session[-_]?(?:id|key)|nid_(?:aut|ses|jkl)"
)
_SENSITIVE = re.compile(rf"(?i)(?:{_NAME})|^key$")
# 글 안에 든 `이름=값`(주소의 쿼리, 폼 본문, 쿠키 글자열)
_PAIR = re.compile(rf"(?i)((?:\b|_)(?:[\w.-]*(?:{_NAME})[\w.-]*|key)=)(?!{REDACTED})[^&;#\s\"'<>]+")
# 이름과 상관없이 값만 봐도 비밀인 것
_VALUE = re.compile(r"eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]*|(?i:bearer)\s+(?!REDACTED)[\w.~+/=-]{8,}")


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


def keep_hosts(har: Any, hosts: list[str]) -> Any:
    """주소의 호스트가 `hosts` 중 하나로 끝나는 요청만 남긴다(광고, 통계, 정적 파일을 버린다)."""
    entries = har["log"]["entries"]
    kept = [
        e
        for e in entries
        if re.sub(r"^\w+://([^/:?#]+).*", r"\1", e["request"]["url"]).endswith(tuple(hosts))
    ]
    return {**har, "log": {**har["log"], "entries": kept}}


def main() -> None:
    src, dst, *hosts = sys.argv[1:]
    har = json.loads(Path(src).read_text())
    har = scrub(keep_hosts(har, hosts) if hosts else har)
    assert leaks(har) == [], leaks(har)
    Path(dst).write_text(json.dumps(har, ensure_ascii=False, indent=1) + "\n")
    print(f"{dst}: 요청 {len(har['log']['entries'])}개")


if __name__ == "__main__":
    main()
