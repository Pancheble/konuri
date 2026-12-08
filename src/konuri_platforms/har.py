"""HAR에서 쿠키, 토큰, 인증 헤더를 지우고 시청자를 가짜로 바꾼다.

원본 HAR은 커밋하지 않고 이것을 거친 것만 커밋한다.

    python -m konuri_platforms.har har [--keep 스트리머.txt] 원본.har 지운.har 남길_주소_정규식 [버릴_주소_정규식]
    python -m konuri_platforms.har responses [--keep 스트리머.txt] 나갈_폴더 녹화_응답...

값만 `REDACTED`로 바꾸고 이름은 남긴다(어느 요청이 쿠키를 보냈는지는 API 정리에 필요하다).
`scrub`과 `leaks`, `pseudonymize`와 `viewers_left`는 같은 걸음을 쓴다: 찾는 것은 바꿀 곳 전부다.
`--keep` 파일에는 남겨도 되는 사람(녹화한 채널의 스트리머)의 아이디와 닉네임을 한 줄에 하나씩 적는다.
"""

import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

REDACTED = "REDACTED"

# 값이 비밀인 이름(헤더, 쿠키, 쿼리, JSON 키). `author`, `:authority`, `rowKey`는 걸리지 않는다.
# 둘째 줄부터는 비밀은 아니지만 녹화한 브라우저나 그때의 접속에 묶였을 수 있는 값이다:
# 요청마다 달라지고 무엇으로 만드는지 모른다.
_NAME = (
    r"cookie|auth(?!or|[-_]?no)|token|tkn|secret|passw|signature|credential|csrf|xsrf|ticket"
    r"|api[-_]?key|inkey|hdnts|__gda__|_lsu_sa_|session[-_]?(?:id|key)|nid_(?:aut|ses|jkl)"
    r"|device[-_]?id|apigw-uuid|colony_content|unique_path_key|campaign_flow_id"
)
_SENSITIVE = re.compile(rf"(?i)(?:{_NAME})|^(?:key|dt|recId|contentLineage)$")
# 글 안에 든 `이름=값`(주소의 쿼리, 폼 본문, 쿠키 글자열)
_PAIR = re.compile(
    rf"(?i)((?:\b|_)(?:[\w.-]*(?:{_NAME})[\w.-]*|key|dt)=)(?!{REDACTED})[^&;#\s\"'<>]+"
)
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


def _scalar(value: Any) -> bool:
    return isinstance(value, (str, int, float)) and not isinstance(value, bool)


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
        secret = (
            (named and key == "value")
            or _SENSITIVE.search(key)
            or (key == "id" and path.endswith(".session"))  # `session: {id: …}`
        )
        if secret and _scalar(value):
            if value not in (REDACTED, ""):
                found.append(here)
                value = REDACTED
            out[key] = value
        elif secret and isinstance(value, list) and all(_scalar(v) for v in value):  # pyright: ignore[reportUnknownVariableType]
            if any(v not in (REDACTED, "") for v in value):  # pyright: ignore[reportUnknownVariableType]
                found.append(here)
            out[key] = [v if v == "" else REDACTED for v in value]  # pyright: ignore[reportUnknownVariableType]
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


# 사람을 가리키는 값: JSON의 키(글자열 안의 JSON, 작은따옴표로 적힌 후원 순위 포함), 숲 채팅 XML의 태그,
# 주소에 든 `user_id=…`.
# 숲은 스트리머와 시청자가 같은 키를 쓴다(`userId`, `bj_id`, `writer_id`는 글쓴이, 클립을 만든 사람,
# 열혈팬일 수 있다). 그래서 남겨도 되는 사람을 `keep`으로 받고 나머지는 모두 바꾼다.
_HASH = "userIdHash|editorId"
_ID = "userId|user_id|bj_id|writer_id|original_user_id|copyright_id"
_NICK = "nick[nN]ame|editorName|userNick|user_nick|bj_nick|writer_nick|original_user_nick|copyright_nickname"
_IMAGE = "profileImageUrl|profileImage|profile_img|user_profile_img"
_VIEWER = re.compile(
    rf"""(\\*["']({_HASH}|{_ID}|{_NICK}|{_IMAGE})\\*["']:\s*\\*["'])([^"'\\]+)"""
    r"|(<(u|n|s|sn)>(?:<!\[CDATA\[)?)([^<\]]+)"
    rf"""|(\b({_ID})=)([^&"'\\\s<]+)"""  # 주소 안의 `user_id=…`
)
_FAKE = re.compile(r"viewer\d+|시청자\d*")
_FAKE_HASHES = frozenset(hashlib.md5(str(n).encode()).hexdigest() for n in range(1, 10000))


def _viewers(text: str, keep: frozenset[str]) -> list[tuple[re.Match[str], str, str, str]]:
    """아직 진짜인 시청자 값마다 (찾은 자리, 앞부분, 키, 값). 가짜로 바뀐 것과 `keep`의 사람은 뺀다."""
    found: list[tuple[re.Match[str], str, str, str]] = []
    for match in _VIEWER.finditer(text):
        groups = match.groups()
        first = 0 if groups[0] else 3 if groups[3] else 6
        prefix, kind, value = groups[first : first + 3]
        kept = any(k in value for k in keep) if re.fullmatch(_IMAGE, kind) else value in keep
        if not (kept or _FAKE.fullmatch(value) or value in _FAKE_HASHES):
            found.append((match, prefix, kind, value))
    return found


def pseudonymize(text: str, viewers: dict[str, int], keep: frozenset[str] = frozenset()) -> str:
    """시청자의 아이디와 닉네임을 가짜로 바꾼다. 같은 시청자는 같은 가짜를 받는다.

    녹화 응답과 HAR을 글자로 받는다. `keep`에 든 아이디와 닉네임, 이미 가짜인 값은 그대로 둔다.
    """
    out: list[str] = []
    end = 0
    for match, prefix, kind, value in _viewers(text, keep):
        number = viewers.setdefault(value, len(viewers) + 1)
        if re.fullmatch(_HASH, kind):
            fake = hashlib.md5(str(number).encode()).hexdigest()
        elif re.fullmatch(_IMAGE, kind):
            fake = ""
        else:
            fake = f"시청자{number}" if re.fullmatch(f"{_NICK}|n|sn", kind) else f"viewer{number}"
        out += [text[end : match.start()], prefix, fake]
        end = match.end()
    return "".join(out) + text[end:]


def viewers_left(text: str, keep: frozenset[str] = frozenset()) -> list[str]:
    """아직 가짜로 바뀌지 않은 시청자 값. 비어 있으면 커밋해도 된다."""
    return [f"{kind}: {value}" for _, _, kind, value in _viewers(text, keep)]


def main() -> None:
    mode, *args = sys.argv[1:]
    keep: frozenset[str] = frozenset()
    if args[:1] == ["--keep"]:
        keep, args = frozenset(Path(args[1]).read_text().splitlines()), args[2:]
    viewers: dict[str, int] = {}
    if mode == "har":
        src, dst, *patterns = args
        har = scrub(slim(json.loads(Path(src).read_text()), *patterns))
        assert leaks(har) == [], leaks(har)
        text = pseudonymize(json.dumps(har, ensure_ascii=False, indent=1), viewers, keep)
        assert viewers_left(text, keep) == [], viewers_left(text, keep)
        Path(dst).write_text(text + "\n")
        print(f"{dst}: 요청 {len(har['log']['entries'])}개, 시청자 {len(viewers)}명")
    elif mode == "responses":
        out, *sources = args
        for src in sources:
            text = Path(src).read_text()
            try:
                text = json.dumps(scrub(json.loads(text)), ensure_ascii=False)
            except ValueError:
                text = scrub(text)
            assert leaks(text) == [], leaks(text)
            text = pseudonymize(text, viewers, keep)
            assert viewers_left(text, keep) == [], viewers_left(text, keep)
            (Path(out) / Path(src).name).write_text(text + "\n")
        print(f"{out}: 녹화 응답 {len(sources)}개, 시청자 {len(viewers)}명")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
