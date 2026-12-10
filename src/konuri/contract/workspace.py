"""작업 폴더 구조(ADR-0002). 사람이 읽는 설명은 docs/workspace.md에 있다.

<작업 폴더>/
  sources/<원고 id>/      원고마다 폴더 하나
  streamers/<스트리머>.md  스트리머마다 메모 하나
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

# 원고 폴더 안의 파일 이름. 바꾸면 docs/workspace.md도 고친다.
SOURCE_FILE = "source.json"
JOB_FILE = "job.json"
JOB_LOCK = "job.lock"
AUDIO_FILE = "audio.wav"
"""media/ 안의 뽑은 소리(16kHz 모노)."""
MEDIA_DIR = "media"
TRANSCRIPT_FILE = "transcript.jsonl"
CHAT_FILE = "chat.jsonl"
MEASURES_FILE = "measures.jsonl"
"""런타임이 30초마다 잰 숫자(채팅을 올린 사람 수, 후원, 소리 크기와 그 평소값). 재료에 묻는 도구가 읽는다."""
SUMMARY_DIR = "summary"
CAPTURES_DIR = "captures"
DIGEST_FILE = "digest.md"
DIGEST_SEEN = "digest.seen"
"""런타임이 마지막으로 쓰거나 읽은 정리의 sha256. 편집자가 직접 고친 것을 덮어쓰지 않으려고 둔다."""


def source_id(location: str) -> str:
    """원고 주소나 파일 경로에서 원고 id를 만든다. 같은 원고는 같은 id라서 재료를 다시 쓴다."""
    return hashlib.sha256(location.strip().encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Workspace:
    root: Path

    def source_dir(self, source_id: str) -> Path:
        return self.root / "sources" / _safe_name(source_id)

    def node_path(self, source_id: str, node_id: str) -> Path:
        return self.source_dir(source_id) / SUMMARY_DIR / f"{_safe_name(node_id)}.json"

    def memo_path(self, streamer: str) -> Path:
        # 채널 이름에 /나 \\가 있을 수 있어서, 모양이 비슷한 다른 글자로 바꿔 파일 이름으로 쓴다(서로 다른 이름은 계속 다른 파일).
        name = streamer.replace("/", "\u2215").replace("\\", "\uff3c")
        return self.root / "streamers" / f"{_safe_name(name)}.md"


def _safe_name(name: str) -> str:
    # 이름이 작업 폴더 밖을 가리키지 못하게 막는다.
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
        raise ValueError(f"파일 이름으로 쓸 수 없어요: {name!r}")
    return name
