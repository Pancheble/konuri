"""깔린 Claude Code를 화면 없이 띄우는 길(ADR-0023). 찾기(find.py)와 채팅(chat.py)이 같이 쓴다.

사람이 눌렀을 때만 띄운다. 로그인 정보는 읽지도 적지도 않는다. 화면에서 온 값은 명령 인자에 넣지 않고 표준 입력으로만 준다.
"""

import fcntl
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

PASSED = {
    *("HOME", "PATH", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "TZ"),
    *("CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HF_HOME"),
    *("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS"),
}
"""넘기는 환경 변수. 적은 것만 넘겨서, 로그인보다 먼저 쓰이는 API 키와 토큰이 자식에게 가지 않는다."""


class Refused(ValueError):
    """지금은 할 수 없다. code: busy(이미 도는 것이 있다), missing, logged_out(Claude Code), not_running."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(kw_only=True)
class Launched:
    """띄운 Claude Code 하나."""

    proc: subprocess.Popen[bytes]
    lifeline: int
    """guard와 이어진 파이프의 쓰는 쪽. 닫으면 묶음째 꺼진다."""
    lock: IO[str]
    why: str | None = None
    """멈추라고 한 까닭(user, closed)."""
    thread: threading.Thread | None = None
    cut: threading.Lock = field(default_factory=threading.Lock)

    def end(self, why: str) -> None:
        with self.cut:
            if self.why is None:
                self.why = why
                os.close(self.lifeline)


def ready() -> dict[str, Any]:
    """Claude Code의 상태(토큰을 쓰지 않는다). state: missing, logged_out, ready."""
    claude = shutil.which("claude")
    version = _output([claude, "--version"]) if claude else None
    if not claude or not version or version[0] != 0:
        return {"state": "missing", "version": None}
    code, text = _output([claude, "auth", "status"]) or (1, "")
    try:
        logged_in = json.loads(text)["loggedIn"] is True
    except (ValueError, KeyError, TypeError):
        logged_in = code == 0
    state = "ready" if logged_in and code == 0 else "logged_out"
    return {"state": state, "version": version[1].strip()}


def program() -> str:
    """띄울 수 있는 claude의 자리. 없거나 로그인이 안 됐으면 Refused."""
    state = ready()["state"]
    claude = shutil.which("claude")
    if state != "ready" or claude is None:
        raise Refused(state, "Claude Code가 없거나 로그인이 안 됐어요")
    return claude


def konuri_only(code: str, *args: str) -> list[str]:
    """붙는 MCP 서버를 konuri 하나로 묶는 인자. code는 그 서버를 띄우는 파이썬 한 줄이다."""
    konuri = {"command": sys.executable, "args": ["-P", "-c", code, *args]}
    return ["--strict-mcp-config", "--mcp-config", json.dumps({"mcpServers": {"konuri": konuri}})]


def launch(
    command: list[str],
    prompt: str,
    lock: IO[str],
    folder: Path,
    out: IO[bytes] | int,
    err: IO[bytes],
    **more: str,
) -> tuple[subprocess.Popen[bytes], int]:
    """띄우고 (프로세스, lifeline)을 준다. more는 더 넘길 환경 변수다."""
    heard, lifeline = os.pipe()  # 다른 자식에게 물려주지 않는다(파이썬의 기본)
    try:
        with tempfile.TemporaryFile() as typed:
            typed.write(prompt.encode())
            typed.seek(0)
            guard = str(Path(__file__).with_name("guard.py"))
            proc = subprocess.Popen(
                [sys.executable, "-I", guard, str(heard), *command],
                stdin=typed,
                stdout=out,
                stderr=err,
                cwd=folder,
                env={**_env(), **more},
                # 잠금도 쥐여 준다. konuri web이 죽어도 띄운 것이 다 꺼져야 다음 것이 시작된다.
                pass_fds=(heard, lock.fileno()),
                start_new_session=True,
            )
    except BaseException:
        os.close(lifeline)
        raise
    finally:
        os.close(heard)
    return proc, lifeline


def hold(path: Path) -> IO[str] | None:
    """잠금 파일을 쥔다. 다른 konuri web이나 아직 꺼지는 중인 것이 쥐고 있으면 None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = open(path, "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close()
        return None
    return lock


def out_of_limit(result: dict[str, Any], limit: dict[str, Any]) -> dict[str, Any] | None:
    """한도가 다 돼서 멈췄으면 그 상태. result는 마지막 result 줄, limit은 마지막 rate_limit_info."""
    # rate_limit_event는 공식 문서에 없는 줄이다. 없으면 result의 429로만 알고, 풀리는 때는 모른다.
    full = limit.get("status") == "rejected"
    if full or (not limit and result.get("api_error_status") == 429):
        return {"state": "stopped", "reason": "limit", "resets_at": limit.get("resetsAt")}
    return None


def kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:  # 남은 것이 없다
        pass


def write_json(path: Path, data: Any) -> None:
    part = path.with_suffix(".part")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    part.replace(path)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k in PASSED or k.startswith("LC_")}


def _output(command: list[str]) -> tuple[int, str] | None:
    try:
        got = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=20,
            env=_env(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return got.returncode, got.stdout
