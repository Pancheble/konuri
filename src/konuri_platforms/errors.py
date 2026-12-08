"""두 플랫폼이 같이 쓰는 오류(docs/platforms/names.md)."""


class PlatformError(Exception):
    """플랫폼이 예상 밖으로 답했다(HTTP 상태, 깨진 응답)."""


class VideoNotFound(PlatformError):
    """없는 영상."""


class ChatUnavailable(PlatformError):
    """영상은 있는데 다시보기 채팅이 없다."""


class LoginRequired(PlatformError):
    """로그인해야 볼 수 있다."""
