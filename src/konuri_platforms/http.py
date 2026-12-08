"""요청 사이에 간격을 두고 JSON을 받는다. 두 플랫폼이 같이 쓴다."""

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from konuri_platforms.errors import PlatformError

# 치지직은 브라우저 User-Agent가 없으면 연결을 끊는다(docs/platforms/chzzk.md)
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)

# (주소) -> (HTTP 상태, 본문). HTTP 오류도 예외 없이 상태로 돌려준다.
Fetch = Callable[[str], tuple[int, str]]

DEFAULT_INTERVAL = 0.5  # 초


def urllib_fetch(url: str) -> tuple[int, str]:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


class Http:
    """`interval`초보다 가깝게 요청을 보내지 않는다. 테스트는 `fetch`를 바꿔 끼운다."""

    def __init__(
        self,
        interval: float = DEFAULT_INTERVAL,
        fetch: Fetch = urllib_fetch,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval = interval
        self._fetch, self._sleep, self._clock = fetch, sleep, clock
        self._last: float | None = None

    def get(self, url: str) -> tuple[int, Any]:
        """(HTTP 상태, 해석한 JSON). 본문이 JSON이 아니면 PlatformError."""
        if self._last is not None:
            wait = self._last + self.interval - self._clock()
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()
        status, body = self._fetch(url)
        try:
            return status, json.loads(body)
        except ValueError:
            raise PlatformError(f"JSON이 아닌 응답(HTTP {status}): {url}") from None
