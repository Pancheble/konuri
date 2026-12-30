"""웹에서 시킨 찾기: 이 컴퓨터에 깔린 Claude Code를 화면 없이 띄우고, 멈추고, 이어 간다(ADR-0023, PRD 0005).

사람이 눌렀을 때만 띄우고 한 번에 하나만 돈다. 어디까지 했는지는 작업 폴더의 source에 있어서, 이어서 찾기는
지난 대화를 잇지 않고 같은 절차로 새로 띄운다. 로그인 정보는 읽지도 적지도 않는다. 상태는 화면의 글이 아니라
이름과 값으로 준다.

작업 폴더의 find/에 source마다 <source id>.json(상태), <source id>.jsonl(Claude Code의 기록, 방송의 글이 들어
있다), <source id>.err, 파일 source면 <source id>(그 영상을 가리키는 심볼릭 링크)를 둔다.
"""

import contextlib
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, Any

from konuri.contract.workspace import (
    AUDIO_FILE,
    CANDIDATES_DIR,
    FIND_DIR,
    JOB_FILE,
    MEDIA_DIR,
    RAW_FILE,
    TRANSCRIPT_FILE,
    file_name,
    source_id,
)
from konuri.mcp import raw_prompt
from konuri.runtime import Runtime

TICK = 3.0
"""찾는 동안 candidate가 바뀌었는지 보고 raw를 다시 만드는 간격(초)."""
STREAMER_LONGEST = 50
ENV = {
    *("HOME", "PATH", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "TZ"),
    *("CLAUDE_CONFIG_DIR", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "HF_HOME"),
    *("HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"),
    *("SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS"),
}
"""넘기는 환경 변수. 적은 것만 넘겨서, 로그인보다 먼저 쓰이는 API 키와 토큰이 자식에게 가지 않는다."""


class Refused(ValueError):
    """지금은 할 수 없다. code: busy(다른 찾기가 돈다), missing, logged_out(Claude Code), not_running."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass
class _Run:
    source: str
    proc: subprocess.Popen[bytes]
    lifeline: int
    """guard와 이어진 파이프의 쓰는 쪽. 닫으면 찾기가 묶음째 꺼진다."""
    lock: IO[str]
    start: int = 0
    """이번 구간이 기록(jsonl)에서 시작하는 바이트. 앞 구간의 줄은 이 앞에 남는다."""
    err_start: int = 0
    """이번 구간이 .err에서 시작하는 바이트."""
    why: str | None = None
    """멈추라고 한 까닭(user, closed)."""
    thread: threading.Thread | None = None
    cut: threading.Lock = field(default_factory=threading.Lock)

    def end(self, why: str) -> None:
        with self.cut:
            if self.why is None:
                self.why = why
                os.close(self.lifeline)


class Finder:
    def __init__(self, runtime: Runtime) -> None:
        self._asked = runtime  # 살펴보기만 한다
        root = runtime.workspace.root.resolve()
        # raw를 만드는 동안 화면의 다른 요청이 기다리지 않게 따로 둔다. job_status와 add_source는 작업을
        # 돌리니 부르지 않는다(받아쓰기는 띄운 Claude Code에 붙은 konuri가 한다).
        self._runtime = Runtime(root, piece_tokens=runtime.piece_tokens)
        self.folder = root / FIND_DIR
        self._lock = threading.Lock()
        self._picking = threading.Lock()
        self._run: _Run | None = None
        self._looked: dict[str, dict[str, Any]] = {}
        for path in self.folder.glob("*.json"):  # 제목을 source에 남기지 않던 때 찾은 것
            with contextlib.suppress(ValueError, KeyError, OSError):
                self._keep_title(json.loads(path.read_text(encoding="utf-8")))

    # 준비와 넣기

    def ready(self) -> dict[str, Any]:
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

    def look(self, location: str) -> dict[str, Any]:
        """넣은 것이 무엇인지. 아무것도 띄우거나 내려받지 않는다. 넣을 수 없으면 까닭을 담은 ValueError."""
        kind, place = _place(location)
        got = self._asked.look(place)
        looked: dict[str, Any] = {
            "source": source_id(place),
            "kind": kind,
            "location": place,
            "title": got.title,
            "duration": got.duration,
            "streamer": got.streamer,
        }
        self._looked[looked["source"]] = looked
        return looked

    def pick(self) -> dict[str, Any]:
        """맥의 파일 고르는 창. 고른 경로만 주고 영상을 복사하지 않는다. 취소하면 path가 None."""
        osascript = shutil.which("osascript")
        if osascript is None:
            raise Refused("unsupported", "파일 고르는 창은 맥에서만 떠요. 파일 경로를 넣어 주세요")
        if not self._picking.acquire(blocking=False):
            raise Refused("busy", "파일 고르는 창이 이미 떠 있어요")
        try:
            script = ["-e", "activate", "-e", "POSIX path of (choose file)"]
            got = subprocess.run([osascript, *script], capture_output=True, text=True)
        finally:
            self._picking.release()
        if got.returncode == 0:
            return {"path": got.stdout.removesuffix("\n")}
        if "-128" in got.stderr:  # 취소
            return {"path": None}
        raise ValueError(f"파일 고르는 창을 띄우지 못했어요: {got.stderr.strip()[:300]}")

    # 찾기

    def start(self, location: str, streamer: str) -> dict[str, Any]:
        """찾기. 띄우고 바로 돌아온다."""
        _, place = _place(location)
        streamer = _streamer(streamer)
        looked = self._looked.get(source_id(place)) or self.look(place)
        return self._launch({**looked, "streamer": streamer or None, "channel": looked["streamer"]})

    def resume(self, source: str) -> dict[str, Any]:
        """이어서 찾기. 웹에서 찾은 적이 없고 MCP로 넣은 source도 된다."""
        record = self._read(source)
        if record is None:
            known = self._runtime.read_source(source)
            record = {
                "source": source,
                "title": None,
                "duration": None,
                "streamer": None,  # source.json에 있는 이름을 runtime이 그대로 쓴다
                "channel": known.channel_name,
                "location": known.location,
            }
        kind, place = _place(record["location"])
        if source_id(place) != source:
            raise ValueError(f"source의 주소가 달라졌어요: {place}")
        return self._launch({**record, "kind": kind, "location": place})

    def stop(self, source: str) -> dict[str, Any]:
        """멈추기. 띄운 것이 자식까지 다 꺼진 뒤에 돌아온다."""
        run = self._run
        if run is None or run.source != source:
            raise Refused("not_running", "여기서 돌고 있는 찾기가 아니에요")
        run.end("user")
        assert run.thread
        run.thread.join()
        return self.find(source)

    def close(self) -> None:
        """konuri web이 꺼질 때 부른다."""
        with self._lock:
            run = self._run
        if run and run.thread:
            run.end("closed")
            run.thread.join()

    def finds(self) -> list[dict[str, Any]]:
        """웹에서 시킨 찾기 전부, 나중에 시작한 것부터. 진행은 find로 하나씩 본다."""
        self._settle()
        found = [r for p in self.folder.glob("*.json") if (r := self._read(p.stem))]
        return sorted(found, key=lambda r: r["started_at"], reverse=True)

    def find(self, source: str) -> dict[str, Any]:
        """찾기 하나의 상태와 진행. 값의 뜻은 docs/web-find.md에 있다."""
        self._settle()
        record = self._read(source)
        if record is None:
            raise ValueError(f"웹에서 찾은 적이 없는 source예요: {source}")
        return {**record, **self._progress(source)}

    def number(self, source: str) -> dict[str, Any]:
        """화면이 연 source에 number를 붙이고 raw를 맞춘다. 찾는 중이거나 찾다 멈춘 source에는 붙이지 않는다."""
        self._settle()
        path = self._runtime.workspace.source_dir(source) / RAW_FILE
        # MCP로 찾는 중인지는 적혀 있지 않다. 절차가 맨 끝에 raw를 만드니 raw가 있으면 다 찾은 것으로 본다.
        if not path.exists():
            raise ValueError("이 source는 raw가 아직 없어요")
        find = self._read(source)
        numbered = self._runtime.number_candidates(source, find is None or find["state"] == "done")
        known = json.loads(path.read_text(encoding="utf-8"))["source"].get("number")
        if numbered or known is None:
            self._runtime.write_raw(source)
        return {"numbered": numbered}

    # 안쪽

    def _launch(self, record: dict[str, Any]) -> dict[str, Any]:
        source, place = record["source"], record["location"]
        with self._lock:
            lock = self._hold()
            if self._run or lock is None:
                raise Refused("busy", "이미 찾고 있어요. 한 번에 하나만 찾아요")
            ends: list[int] = []
            try:
                state = self.ready()["state"]
                claude = shutil.which("claude")
                if state != "ready" or claude is None:
                    raise Refused(state, "Claude Code가 없거나 로그인이 안 됐어요")
                if record["kind"] == "file":
                    # 파일 이름은 절차에 넣지 않는다. add_source가 링크를 따라가 원래 경로를 적으니 source id도 같다.
                    link = self.folder / source
                    link.unlink(missing_ok=True)
                    link.symlink_to(place)
                    place = str(link)
                record = {
                    **record,
                    "state": "running",
                    "reason": None,
                    "error": None,
                    "resets_at": None,
                    "started_at": _now(),
                    "ended_at": None,
                }
                self._write(record)  # 띄우기 전에 적는다. 띄운 뒤에 실패해서 혼자 도는 찾기가 없게.
                log = self.folder / f"{source}.jsonl"
                errlog = log.with_suffix(".err")
                start, err_start = _append_from(log), _append_from(errlog)
                ends.extend(os.pipe())  # 다른 자식에게 물려주지 않는다(파이썬의 기본)
                with (
                    tempfile.TemporaryFile() as prompt,
                    open(log, "ab") as out,
                    open(errlog, "ab") as err,
                ):
                    prompt.write(raw_prompt(place, record["streamer"] or "").encode())
                    prompt.seek(0)
                    guard = str(Path(__file__).with_name("guard.py"))
                    proc = subprocess.Popen(
                        [sys.executable, "-I", guard, str(ends[0]), *self._command(claude)],
                        stdin=prompt,
                        stdout=out,
                        stderr=err,
                        cwd=self.folder,
                        env=_env(),
                        # 잠금도 쥐여 준다. konuri web이 죽어도 찾기가 다 꺼져야 다음 찾기가 시작된다.
                        pass_fds=(ends[0], lock.fileno()),
                        start_new_session=True,
                    )
                run = _Run(source, proc, ends.pop(), lock, start, err_start)
            except BaseException:
                lock.close()
                raise
            finally:
                for fd in ends:
                    os.close(fd)
            run.thread = threading.Thread(target=self._watch, args=(run, record), daemon=True)
            self._run = run
            run.thread.start()
        return {**record, **self._progress(source)}

    def _command(self, claude: str) -> list[str]:
        """띄우는 명령. 화면에서 온 값은 하나도 들어가지 않는다."""
        konuri = {
            "command": sys.executable,
            "args": [
                *("-P", "-c", "from konuri.mcp import main; main()"),
                *("--workspace", str(self._runtime.workspace.root)),
                *("--piece-tokens", str(self._runtime.piece_tokens)),
            ],
        }
        return [
            *(claude, "-p", "--model", "opus", "--output-format", "stream-json", "--verbose"),
            *("--setting-sources", "", "--tools", "Agent", "--permission-mode", "dontAsk"),
            *(
                "--strict-mcp-config",
                "--mcp-config",
                json.dumps({"mcpServers": {"konuri": konuri}}),
            ),
            *("--allowedTools", "mcp__konuri", "Agent"),
            "--no-session-persistence",  # 방송의 글이 든 대화를 작업 폴더 밖(~/.claude)에 남기지 않는다
        ]

    def _watch(self, run: _Run, record: dict[str, Any]) -> None:
        seen: object = None
        while True:
            try:
                code = run.proc.wait(TICK)
                break
            except subprocess.TimeoutExpired:
                seen = self._grow(run.source, seen)
        _kill_group(run.proc.pid)
        with contextlib.suppress(ValueError, OSError):  # source를 넣기도 전에 꺼졌다
            self._keep_title(record)
        self._grow(run.source, None)
        try:
            ended = self._ended(run, code)
        except Exception as e:  # 기록의 모양이 달라져도 상태는 남긴다
            ended = {"state": "stopped", "reason": run.why or "failed", "error": str(e)}
        with self._lock:
            run.end("")  # 스스로 끝났으면 파이프를 여기서 닫는다
            self._write({**record, **ended, "ended_at": _now()})
            self._run = None
            run.lock.close()

    def _keep_title(self, record: dict[str, Any]) -> None:
        """살펴볼 때 안 제목을 source에 남긴다. 파일의 것은 파일 이름이라 제목이 아니다."""
        if record["title"] and record["kind"] != "file":
            self._runtime.title_source(record["source"], record["title"])

    def _grow(self, source: str, seen: object) -> object:
        """candidate가 바뀌었으면 raw를 다시 만든다(모델을 부르지 않는다)."""
        try:
            folder = self._runtime.workspace.source_dir(source) / CANDIDATES_DIR
            now = sorted((p.name, p.stat().st_mtime_ns) for p in folder.glob("*.md"))
            if now and now != seen:
                self._runtime.write_raw(source)
            return now
        except Exception:  # 받아쓰기 전이거나 쓰는 중에 파일이 바뀌었다. 다음 번에 다시 한다.
            return seen

    def _ended(self, run: _Run, code: int) -> dict[str, Any]:
        """끝난 까닭. 끝값 0만으로 됐다고 하지 않는다: 마지막 result와 다 읽었는지를 같이 본다."""
        result, limit = _read_log(self.folder / f"{run.source}.jsonl", run.start)
        now = self._progress(run.source)
        pieces = now["pieces"]
        read_all = pieces is not None and pieces["total"] == pieces["read"]
        if code == 0 and result and not result.get("is_error") and read_all:
            return {"state": "done"}
        if run.why:
            return {"state": "stopped", "reason": run.why}
        # rate_limit_event는 공식 문서에 없는 줄이다. 없으면 result의 429로만 알고, 풀리는 때는 모른다.
        full = limit.get("status") == "rejected"
        if full or (not limit and result.get("api_error_status") == 429):
            return {"state": "stopped", "reason": "limit", "resets_at": limit.get("resetsAt")}
        said = result.get("result") if result.get("is_error") else None
        err = _read_from(self.folder / f"{run.source}.err", run.err_start)
        why = said or self._job(run.source).get("error") or err.strip()[-300:]
        # agent가 할 일이 남았는데 스스로 끝냈다(끝값 0). 이어서 찾으면 된다.
        why = why or (
            f"Claude Code가 도중에 꺼졌어요(끝값 {code})."
            if code
            else "Claude Code가 다 찾기 전에 끝냈어요."
        )
        return {"state": "stopped", "reason": "failed", "error": str(why)[:300]}

    def _progress(self, source: str) -> dict[str, Any]:
        """지금 단계(fetch, transcribe, read)와 진행. 작업을 돌리지 않고 파일만 본다."""
        job = self._job(source)
        try:
            p = self._runtime.read_progress(source)
        except ValueError:  # 받아쓴 줄이 아직 없다
            p = None
        said = re.search(r"받아쓰기 (\d+)%", job.get("step") or "")
        final = self._transcribed(source)
        out: dict[str, Any] = {
            "stage": "read" if final else "transcribe" if said or p else "fetch",
            "fetched": None if final or said or p else self._fetched(source),
            "transcribed": 1.0 if final else int(said[1]) / 100 if said else None,
            "pieces": None,
            "candidates": p.candidates if p else 0,
        }
        if p and final:
            # 요약 마디가 덮지 않은 조각은 맡지 않은 것(unread)이나 맡고 못 끝낸 것(reading)이다
            left = len(p.unread) + len(p.reading)
            out["pieces"] = {"read": p.pieces - left, "total": p.pieces}
        return out

    def _fetched(self, source: str) -> int | None:
        """지금까지 받은 소리의 크기(바이트). 전체 크기는 모른다. 파일 source는 받지 않으니 None."""
        folder = self._runtime.workspace.source_dir(source) / MEDIA_DIR
        try:
            sizes = [
                p.stat().st_size for p in folder.iterdir() if not p.name.startswith(AUDIO_FILE)
            ]
        except OSError:  # 아직 없거나, 보는 사이에 이름이 바뀌었다
            return None
        return sum(sizes) or None

    def _transcribed(self, source: str) -> bool:
        return (self._runtime.workspace.source_dir(source) / TRANSCRIPT_FILE).exists()

    def _job(self, source: str) -> dict[str, Any]:
        path = self._runtime.workspace.source_dir(source) / JOB_FILE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def _hold(self) -> IO[str] | None:
        """이 작업 폴더의 찾기 잠금. 다른 konuri web이나 아직 꺼지는 중인 찾기가 쥐고 있으면 None."""
        self.folder.mkdir(parents=True, exist_ok=True)
        lock = open(self.folder / ".lock", "w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return None
        return lock

    def _settle(self) -> None:
        """돌고 있다고 적혀 있는데 아무도 잠금을 쥐고 있지 않으면 konuri web이 죽은 것이다. 다시 시작하지 않는다."""
        with self._lock:
            if self._run or not self.folder.exists():
                return
            left = [
                r
                for p in self.folder.glob("*.json")
                if (r := self._read(p.stem)) and r["state"] == "running"
            ]
            if left and (lock := self._hold()):
                with lock:
                    for r in left:
                        ended = {"state": "stopped", "reason": "closed", "ended_at": _now()}
                        self._write({**r, **ended})

    def _read(self, source: str) -> dict[str, Any] | None:
        path = self._runtime.workspace.find_path(source)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def _write(self, record: dict[str, Any]) -> None:
        path = self._runtime.workspace.find_path(record["source"])
        part = path.with_suffix(".part")
        part.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        part.replace(path)


def _place(location: Any) -> tuple[str, str]:
    """화면에서 온 source를 (kind, 주소나 경로)로. 영상 주소나 있는 파일이 아니면 거절한다."""
    if not isinstance(location, str) or _control(location):
        raise ValueError("줄바꿈이나 제어 문자가 든 것은 넣을 수 없어요")
    if re.match(r"https?://", location.strip()):
        url = location.strip()
        # 주소는 절차의 끝에 그대로 들어간다. 빈칸이나 따옴표, 한글로 말을 이어 붙이지 못하게 한다.
        if len(url) > 2000 or not re.fullmatch(r"https?://[!#-&(-;=?-\[\]_a-z~]+", url):
            raise ValueError("주소에 쓸 수 없는 글자가 있어요")
        return "url", url
    path = Path(location).expanduser()
    if not path.is_absolute():
        raise ValueError("http(s) 영상 주소나 파일의 전체 경로를 넣어 주세요")
    if not path.is_file():
        raise ValueError(f"파일이 없어요: {location}")
    return "file", str(path.resolve())


def _streamer(name: Any) -> str:
    if not isinstance(name, str) or _control(name) or len(name.strip()) > STREAMER_LONGEST:
        raise ValueError(f"streamer 이름은 {STREAMER_LONGEST}자 안쪽의 한 줄로 적어 주세요")
    name = name.strip()
    if name:
        file_name(name)  # 폴더 이름으로 쓸 수 없는 것(..)
    return name


def _control(text: str) -> bool:
    return any(unicodedata.category(c) in ("Cc", "Zl", "Zp", "Cs") for c in text)


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k in ENV or k.startswith("LC_")}
    # 안 그러면 10분 뒤에 나눠 읽던 agent를 끊는다
    return {**env, "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0"}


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


def _kill_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except OSError:  # 남은 것이 없다
        pass


def _append_from(path: Path) -> int:
    """이어 쓸 자리(바이트 수). 쓰다 끊긴 줄이 남았으면 줄바꿈을 넣어 새 구간이 새 줄에서 시작하게 한다."""
    with path.open("a+b") as f:
        size = f.seek(0, os.SEEK_END)
        if size:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":
                f.write(b"\n")
                size += 1
    return size


def _read_from(path: Path, start: int) -> str:
    """파일을 start 바이트부터 끝까지. 이번 구간이 쓴 것만 읽는다."""
    with path.open("rb") as f:
        f.seek(start)
        return f.read().decode("utf-8", errors="replace")


def _read_log(path: Path, start: int) -> tuple[dict[str, Any], dict[str, Any]]:
    """이번 구간(start 바이트부터)의 마지막 result와 마지막 rate_limit_info. 한 구간에서도 result가 여러 번 나온다."""
    result: dict[str, Any] = {}
    limit: dict[str, Any] = {}
    with path.open("rb") as f:
        f.seek(start)
        for line in f:
            try:
                row = json.loads(line)
            except ValueError:  # 끊길 때 쓰다 만 줄
                continue
            if row.get("type") == "result":
                result = row
            elif row.get("type") == "rate_limit_event":
                limit = row.get("rate_limit_info") or {}
    return result, limit


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
