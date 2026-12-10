"""줄인 채팅과 신호. 손으로 만든 작은 받아쓰기와 채팅을 런타임에 넣고 조각을 본다.

닉네임은 지어낸 것이다.
"""

import random
import re
from collections.abc import Callable, Sequence
from pathlib import Path

import pytest

from konuri.contract import ChatMessage, LineRange, Piece, Source, TranscriptLine
from konuri.contract.plugins import Fetched
from konuri.materials.signals import SIGNALS, STRUCTURE, normalize, split_reactions
from konuri.runtime import Runtime
from test_runtime import wait_done

SILENT_AFTER = 120  # 이 줄 뒤에 20초 침묵


def transcript() -> list[TranscriptLine]:
    """2시간, 3초마다 한 줄. 줄 120 뒤에 20초 말이 없다."""
    lines: list[TranscriptLine] = []
    for n in range(1, 2401):
        start = (n - 1) * 3.0 + (20 if n > SILENT_AFTER else 0)
        text = {51: "치킨 먹을까 고민이에요 라고 하시네", 81: "토끼구름님 반가워요"}.get(
            n, f"말 {n}"
        )
        lines.append(TranscriptLine(n, start, start + 2.5, text))
    return lines


def scene_line(t: float) -> int:
    """장면 시각 t에 걸린 줄."""
    return max(n for n, x in enumerate(transcript(), 1) if x.start <= t)


def chat() -> list[ChatMessage]:
    rng = random.Random(14)
    syllables = "가나다라마바사아자차카타파하거너더러머버서어저처커터퍼허고노도로모보소오조초"

    def babble() -> str:
        return "".join(rng.choice(syllables) for _ in range(rng.randint(3, 6)))

    # 평소: 2초마다 낱말 300개 가운데 하나
    words = [babble() for _ in range(300)]
    msgs = [ChatMessage(t * 2.0, f"시청자{t % 40}", rng.choice(words)) for t in range(3600)]
    # 채팅 시각은 장면보다 25초 늦다.
    # 장면 300~325초: 웃음이 몰린다
    msgs += [ChatMessage(325 + i * 0.3, f"웃는사람{i}", "ㅋㅋㅋㅋㅋ") for i in range(80)]
    # 장면 400~420초: 양은 평소와 비슷한데 다들 비슷한 말을 한다
    msgs += [
        ChatMessage(425 + i * 2, f"팬{i}", f"오늘 방송 레전드다{'!' * (i % 3)}") for i in range(10)
    ]
    # 장면 480~540초: 낱말 하나가 튄다(말은 제각각)
    msgs += [ChatMessage(505 + i * 8, f"집사{i}", f"고양이 {rng.choice(words)}") for i in range(6)]
    # 되읽기와 호명
    msgs.append(ChatMessage(140, "치킨러버", "치킨 먹을까 고민이에요"))
    msgs.append(ChatMessage(200, "토끼구름", "안녕하세요 처음 왔어요"))
    return sorted(msgs, key=lambda m: m.time)


class Engine:
    def __init__(self, lines: list[TranscriptLine]) -> None:
        self.lines = lines

    def transcribe(
        self,
        media: Path,
        hints: Sequence[str],
        progress: Callable[[float], None] | None = None,
        note: Callable[[str], None] | None = None,
    ) -> list[TranscriptLine]:
        return self.lines


class Fetcher:
    def __init__(self, chat: list[ChatMessage] | None) -> None:
        self.chat = chat

    def can_fetch(self, location: str) -> bool:
        return Path(location).is_file()

    def fetch(self, source: Source, folder: Path) -> Fetched:
        return Fetched(media=Path(source.location), chat=self.chat)


def loaded(
    tmp_path: Path,
    sample: Path,
    chat: list[ChatMessage] | None,
    signals: Sequence[str] = SIGNALS,
) -> tuple[Runtime, str]:
    rt = Runtime(
        tmp_path / "ws",
        fetchers=[Fetcher(chat)],
        extractor=Engine(transcript()),
        piece_tokens=2000,
        signals=signals,
    )
    job = rt.add_source(str(sample))
    assert wait_done(rt, job.id).error is None
    return rt, job.source_id


def covering(piece: Piece, text: str, line: int) -> list[str]:
    """머리말 가운데 text가 들어 있고 줄 범위가 line을 덮는 것."""
    found: list[str] = []
    for s in piece.signals:
        m = re.match(r"줄 (\d+)(?:~(\d+))?", s)
        assert m, s
        first, last = int(m[1]), int(m[2] or m[1])
        if text in s and first <= line <= last:
            found.append(s)
    return found


def test_normalize_and_reactions() -> None:
    assert normalize("ㅋㅋㅋㅋㅋ  아니  ????") == "ㅋㅋ 아니 ??"
    assert split_reactions("ㅋㅋ 이게 뭐야?? ㄷㄷ ㅠㅠ") == (
        {"웃음", "물음", "놀람", "슬픔"},
        "이게 뭐야",
    )
    assert split_reactions("하하 ㅎ") == (set(), "하하 ㅎ")


def test_pieces_cut_at_long_silence(tmp_path: Path, sample: Path) -> None:
    rt, sid = loaded(tmp_path, sample, chat())
    first = rt.read_piece(sid, 1)
    assert first.lines[-1].number == SILENT_AFTER  # 가득 차기 전이라도 긴 침묵에서 자른다
    assert rt.read_piece(sid, 2).lines[0].number == SILENT_AFTER + 1
    assert "줄 120~121 사이에 20초 말이 없음" in first.signals


def test_signals_point_at_the_scenes(tmp_path: Path, sample: Path) -> None:
    rt, sid = loaded(tmp_path, sample, chat())
    one, two = rt.read_piece(sid, 1), rt.read_piece(sid, 2)

    # 급증과 반응 종류는 채팅 시각에서 25초 당긴 장면(300~325초)을 가리킨다.
    assert covering(one, "채팅이 몰림", scene_line(310))
    assert not covering(one, "채팅이 몰림", scene_line(335))
    assert covering(one, "웃음 반응이 많음", scene_line(310))
    # 양은 평소와 같아도 비슷한 말이 몰리면 응집도가 그 구간을 가리킨다.
    assert covering(two, "비슷한 채팅이 몰림", scene_line(410))
    assert len([s for s in one.signals + two.signals if "비슷한 채팅이 몰림" in s]) == 1
    assert covering(two, "튀는 낱말: 고양이", scene_line(500))
    assert '줄 51에 채팅을 되읽은 듯함("치킨 먹을까 고민이에요")' in one.signals
    assert "줄 81에 닉네임을 부름(토끼구름님)" in one.signals
    # 신호는 줄마다 숫자를 붙이지 않고 말로 적는다.
    assert all(s.startswith("줄 ") for s in one.signals + two.signals)


def test_condensed_chat(tmp_path: Path, sample: Path) -> None:
    rt, sid = loaded(tmp_path, sample, chat())
    one = rt.read_piece(sid, 1)
    assert one.chat.repeats[0].text == "ㅋㅋ" and one.chat.repeats[0].count == 80
    assert one.chat.samples and all("ㅋ" not in m.text for m in one.chat.samples)
    assert one.chat.samples == sorted(one.chat.samples, key=lambda m: m.time)
    near = rt.read_lines(sid, LineRange(scene_line(480), scene_line(540)))
    assert near.chat.burst_words == ["고양이"]


def test_signals_can_be_switched(tmp_path: Path, sample: Path) -> None:
    rt, sid = loaded(tmp_path, sample, chat(), signals=[STRUCTURE])
    piece = rt.read_piece(sid, 1)
    assert piece.signals and all("말이 없음" in s or "말함" in s for s in piece.signals)
    assert piece.chat.repeats  # 줄인 채팅은 신호가 아니라 그대로 붙는다
    with pytest.raises(ValueError, match="없는 신호"):
        Runtime(tmp_path, signals=["loudness"])


def test_source_without_chat_gets_only_structure(tmp_path: Path, sample: Path) -> None:
    rt, sid = loaded(tmp_path, sample, None)
    piece = rt.read_piece(sid, 1)
    assert piece.signals == [
        "줄 1~120에 쉬지 않고 6분 동안 말함(공지나 이야기일 수 있음)",
        "줄 120~121 사이에 20초 말이 없음",
    ]
    assert piece.chat.repeats == [] and piece.chat.samples == []
