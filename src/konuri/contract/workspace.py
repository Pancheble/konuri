"""작업 폴더 구조(ADR-0002). 사람이 읽는 설명은 docs/workspace.md에 있다.

<작업 폴더>/
  sources/<원고 id>/      원고마다 폴더 하나
  streamers/<플랫폼>-<채널 id>/memory/   스트리머 메모리
  streamers/<플랫폼>-<채널 id>/about.md  스트리머를 소개하는 글(about)
  editor/                 편집자 메모리. 작업 폴더에 하나다(ADR-0028)
  templates/memory/       메모리 문서의 종류마다 템플릿 하나
  templates/candidate.md  후보 템플릿
  templates/page/         빈 page에서 고르는 템플릿, 하나마다 <이름>.md
  filters/<이름>.sql      filter(SELECT 문 하나, ADR-0021)
  find/<원고 id>.json     웹에서 시킨 찾기의 상태(ADR-0023)
  chats/<대화 id>.json    웹의 채팅에서 한 대화
  pages/<이름>.md         editor가 쓰는 page. 아래 page는 pages/<이름>/<아래 이름>.md
"""

import hashlib
import re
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
TRANSCRIPT_PARTIAL = "transcript.partial.jsonl"
"""받아쓰는 동안 굳은 줄. 받아쓰기가 끝나면 transcript.jsonl이 생기고 지운다."""
CHAT_FILE = "chat.jsonl"
CAPTIONS_FILE = "captions.jsonl"
"""전에 넣은 유튜브 원고의 한국어 자막(`start`, `end`, `text`). 이제 만들지 않고 raw가 가리키기만 한다(ADR-0027)."""
MEASURES_FILE = "measures.jsonl"
"""런타임이 30초마다 잰 숫자(채팅을 올린 사람 수, 후원, 소리 크기와 그 평소값). 재료에 묻는 도구가 읽는다."""
SUMMARY_DIR = "summary"
CAPTURES_DIR = "captures"
RAW_FILE = "raw.json"
"""raw: 원고 하나에서 찾은 것을 빠짐없이 담은 JSON 하나(ADR-0018, 모양은 docs/raw.md). 런타임이 통째로 다시 쓴다."""
CLIPS_FILE = "clips.jsonl"
"""지난 클립(제목과 그 구간의 채팅). 그 스트리머의 지난 클립을 읽은 적이 없을 때 받아 둔다. 이 원고에서 나온 클립은 없다."""
MEMORY_DIR = "memory"
"""원고 폴더 안의 원고 메모리, 스트리머 폴더 안의 스트리머 메모리."""
EDITOR_MEMORY_DIR = "editor"
"""작업 폴더 안의 편집자 메모리."""
PAST_CLIPS_FILE = "past_clips.json"
"""스트리머 폴더 안의 지난 클립을 읽은 기록: `source`(맡은 원고 id)와 `read`(끝까지 읽었나)."""
ABOUT_FILE = "about.md"
"""스트리머 폴더 안의 소개하는 글(ADR-0028). 메모리 문서가 아니라서 목차와 raw에 나오지 않는다."""
HISTORY_SUFFIX = ".history"
"""메모리 문서와 about 옆의 바뀐 기록. 문서의 파일 이름 뒤에 붙는다. 편집자의 글이 어디까지인지도 여기에 있다."""
CANDIDATES_DIR = "candidates"
"""원고 폴더 안의 후보, 후보마다 <이름>.md 하나."""
FILTERS_DIR = "filters"
"""작업 폴더 안의 filter, filter마다 <이름>.sql 하나."""
FILTERED_DIR = "filtered"
"""원고 폴더 안의 filter 결과, filter마다 <이름>.json 하나. 런타임이 통째로 다시 쓴다."""
FIND_DIR = "find"
"""작업 폴더 안의 웹에서 시킨 찾기(ADR-0023). 받는 쪽과의 약속이 아니다."""
CHATS_DIR = "chats"
"""작업 폴더 안의 웹 채팅, 대화마다 <대화 id>.json 하나. 받는 쪽과의 약속이 아니다."""
PAGES_DIR = "pages"
"""작업 폴더 안의 page, page마다 <이름>.md 하나. 아래 page는 같은 이름의 폴더에 있다. 받는 쪽과의 약속이 아니다."""
TRASH_DIR = ".trash"
"""pages/ 안의 지운 page. 되돌리려고 둔다."""
CLAIMS_DIR = "claims"
"""원고 폴더 안의 맡은 조각, 조각마다 <조각 번호> 하나(안에 맡은 에이전트의 이름). 나눠 읽을 때만 생긴다."""
COMMENTS_FILE = "comments.jsonl"
"""원고 폴더 안의 comment와 바뀐 기록, 한 줄에 하나(시간 순). raw에 넣지 않고 받는 쪽과의 약속이 아니다."""
LAST_NUMBER_FILE = "last_number"
"""마지막으로 준 number. 원고 폴더 안의 것은 후보의, sources/ 안의 것은 원고의 것이다. 지운 것의 number를 다시 쓰지 않으려고 둔다."""
WRITE_LOCK = ".lock"
"""후보 폴더와 메모리 폴더, sources/ 안의 잠금 파일. 읽고 고쳐 쓰는 동안 잡아서 여러 에이전트의 쓰기가 섞이지 않게 한다."""


def source_id(location: str) -> str:
    """원고 주소나 파일 경로에서 원고 id를 만든다. 같은 원고는 같은 id라서 재료를 다시 쓴다."""
    return hashlib.sha256(location.strip().encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Workspace:
    root: Path

    def notices_path(self) -> Path:
        """웹에서 editor가 알림을 어디까지 봤는지(#237)."""
        return self.root / "notices.json"

    def source_dir(self, source_id: str) -> Path:
        return self.sources_dir() / _safe_name(source_id)

    def sources_dir(self) -> Path:
        return self.root / "sources"

    def node_path(self, source_id: str, node_id: str) -> Path:
        return self.source_dir(source_id) / SUMMARY_DIR / f"{_safe_name(node_id)}.json"

    def streamer_dir(self, platform: str, channel: str) -> Path:
        """채널 이름은 바뀌고 겹치기도 해서 플랫폼과 채널 id로 가른다(ADR-0027). id도 밖에서 온 글이라 파일 이름으로 바꿔 쓴다."""
        if not platform or not channel:
            raise ValueError("채널을 모르면 스트리머 폴더가 없어요")
        return self.streamer_folder(file_name(f"{platform}-{channel}"))

    def streamer_folder(self, key: str) -> Path:
        """폴더 이름(`streamer_dir`의 끝)으로 찾는 스트리머 폴더. 웹이 streamer를 가리킬 때 쓴다."""
        return self.root / "streamers" / _safe_name(key)

    def editor_memory_dir(self) -> Path:
        return self.root / EDITOR_MEMORY_DIR

    def template_path(self, kind: str) -> Path:
        return self.root / "templates" / MEMORY_DIR / f"{_safe_name(kind)}.md"

    def candidate_path(self, source_id: str, name: str) -> Path:
        return self.source_dir(source_id) / CANDIDATES_DIR / f"{file_name(name)}.md"

    def claim_path(self, source_id: str, piece: int) -> Path:
        return self.source_dir(source_id) / CLAIMS_DIR / str(piece)

    def page_templates_dir(self) -> Path:
        return self.root / "templates" / "page"

    def candidate_template_path(self) -> Path:
        return self.root / "templates" / "candidate.md"

    def side_folders_path(self) -> Path:
        """사이드바의 source와 page를 넣는 폴더와 순서. 받는 쪽과의 약속이 아니다."""
        return self.root / "side_folders.json"

    def filter_path(self, name: str) -> Path:
        return self.root / FILTERS_DIR / f"{_filter_name(name)}.sql"

    def find_path(self, source_id: str) -> Path:
        return self.root / FIND_DIR / f"{_safe_name(source_id)}.json"

    def chat_path(self, chat_id: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{32}", chat_id):
            raise ValueError("없는 대화예요")
        return self.root / CHATS_DIR / f"{chat_id}.json"

    def chat_folders_path(self) -> Path:
        """대화를 넣는 폴더의 이름과 차례. 대화 파일들 밖에 둔다."""
        return self.root / "chat_folders.json"

    def changes_path(self, chat_id: str) -> Path:
        """그 대화에서 agent가 바꾼 것과 바꾸기 전의 것. 되돌리려고 둔다."""
        return self.chat_path(chat_id).with_suffix(".changes.jsonl")

    def page_path(self, page: str) -> Path:
        """page의 파일. page는 이름들을 위에서부터 /로 이은 자리다("영상 하나/자막")."""
        folder = self.root / PAGES_DIR
        path = folder.joinpath(*map(_page_name, page.split("/")))
        path = path.with_name(f"{path.name}.md")
        # pages/ 폴더 자체는 다른 곳을 가리켜도 되지만, 그 안의 심볼릭 링크로 밖에 닿지는 못한다
        if path.resolve() != folder.resolve() / path.relative_to(folder):
            raise ValueError(f"작업 폴더 밖을 가리키는 page예요: {page!r}")
        return path

    def filtered_path(self, source_id: str, name: str) -> Path:
        return self.source_dir(source_id) / FILTERED_DIR / f"{_filter_name(name)}.json"


def _filter_name(name: str) -> str:
    # filter 이름은 파일 이름이 된다. 남이 준 filter도 받으니 바꿔 쓰지 않고 막는다.
    if any(x in name for x in ("/", "\\", "..")):
        raise ValueError(f"filter 이름에 /, \\, ..는 쓸 수 없어요: {name!r}")
    return _safe_name(name)


def _page_name(name: str) -> str:
    # 점으로 시작하는 것은 잠금과 지운 page의 자리다.
    if name.startswith(".") or any(c < " " or c == "\x7f" for c in name):
        raise ValueError(f"page 이름으로 쓸 수 없어요: {name!r}")
    return _safe_name(name)


def file_name(name: str) -> str:
    """이름을 파일 이름으로 바꾼다. /는 ∕(U+2215)로, \\는 ＼(U+FF3C)로 바꾸고 ..와 빈 이름은 받지 않는다."""
    return _safe_name(name.replace("/", "\u2215").replace("\\", "\uff3c"))


def _safe_name(name: str) -> str:
    # 이름이 작업 폴더 밖을 가리키지 못하게 막는다.
    if not name or name in {".", ".."} or "/" in name or "\\" in name or "\0" in name:
        raise ValueError(f"파일 이름으로 쓸 수 없어요: {name!r}")
    return name
