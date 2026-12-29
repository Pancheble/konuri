"""신호와 줄인 채팅. 런타임이 조각 머리말과 조각의 채팅을 만들 때 쓴다(PRD "신호").

신호는 말로 적는 힌트다. 조각을 건너뛰거나 순위를 매기지 않고, 점수 하나로 합치지 않는다(ADR-0007).
문턱값은 모두 조사에서 들은 값이나 감이다. 측정대가 고친다.

채팅 급증, 후원, 소리 크기는 30초 창마다 잰 값을 그 근처의 평소값과 견준다(ADR-0013). 평소값은 앞뒤
10분의 움직이는 중앙값, 흩어진 정도는 중앙값 절대 편차(MAD)이고, 수정 z 점수가 3.5를 넘으면 튄 곳이다
(Hampel 식별자, Iglewicz·Hoaglin). 잰 숫자는 `measures`로 꺼내 원고 폴더에 남긴다.
"""

import bisect
import math
import re
import wave
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path
from statistics import median

import numpy as np

from konuri.contract import ChatMessage, CondensedChat, RepeatedChat, TranscriptLine

SURGE = "surge"
"""채팅 급증: 근처의 평소 대비 채팅을 올린 사람 수(30초 안에 한 사람은 한 번)."""
DONATION = "donation"
"""후원: 근처의 평소 대비 후원의 수와 크기."""
LOUDNESS = "loudness"
"""소리 크기: 근처의 평소 대비 크게 튄 곳과 갑자기 조용해진 곳."""
REACTION = "reaction"
"""반응 종류: 웃음(ㅋ), 놀람(ㄷㄷ), 슬픔(ㅠ), 물음(?)의 비율."""
BURST = "burst"
"""낱말 버스트: 그 구간에만 튀는 낱말."""
COHESION = "cohesion"
"""채팅 응집도: 메시지끼리 비슷한 정도에서 양의 영향을 뺀 값."""
READBACK = "readback"
"""되읽기·호명: 스트리머가 채팅을 읽거나 닉네임을 부른 곳."""
STRUCTURE = "structure"
"""말 구조: 긴 침묵, 쉬지 않고 길게 말한 구간."""
SIGNALS = (SURGE, DONATION, LOUDNESS, REACTION, BURST, COHESION, READBACK, STRUCTURE)

LAG = 25.0
"""채팅 꼭대기는 장면보다 20~27초 늦다(Lightor). 장면에 붙이는 신호는 채팅 시각에서 이만큼 뺀다."""
WINDOW = 30.0
"""급증, 후원, 소리 크기, 반응 종류, 응집도를 재는 창(초)."""
NEARBY = 600.0
"""평소값을 재는 앞뒤 범위(초). 원고 전체의 평균이 아니라 근처의 움직이는 중앙값이다."""
Z = 3.5
"""튄 곳의 문턱: 수정 z 점수(Iglewicz·Hoaglin이 권하는 값)."""
SILENT_DB = -100.0
"""소리가 없을 때의 크기(dBFS). log(0)을 피한다."""
BURST_WINDOW = 60.0
SAMPLE_WINDOW = 120.0
"""대표 채팅을 고르는 구간(초)."""
SAMPLES = 2
"""구간마다 대표 채팅 수."""
REPEATS = 10
BURST_WORDS = 5
CAP = 8
"""조각 머리말에 신호 하나가 적는 곳의 수. 넘치면 "그 밖에 n곳"."""
SILENCE = 10.0
"""긴 침묵(초). 조각을 자를 때와 머리말에 쓴다."""
MONOLOGUE = 180.0
"""쉬지 않고 이만큼(초) 넘게 말하면 적는다."""
READBACK_AHEAD = 60.0
"""스트리머는 채팅이 올라온 뒤 1분 안에 되읽는다(LiveChat)."""
NAME_RECENT = 600.0
"""호명은 앞 10분 안에 채팅한 닉네임만 찾는다."""

_REPEAT = re.compile(r"(.)\1{2,}")
_REACTIONS = {"웃음": "ㅋㅋ", "놀람": "ㄷㄷ", "슬픔": "ㅠㅠ", "물음": "?"}
_REACTION = re.compile(r"(?P<웃음>ㅋ+|ㅎ{2,})|(?P<놀람>ㄷ{2,})|(?P<슬픔>[ㅠㅜ]+)|(?P<물음>\?+)")
_NAMES = {
    SURGE: "채팅 급증",
    DONATION: "후원",
    LOUDNESS: "소리 크기",
    REACTION: "반응 종류",
    BURST: "낱말 버스트",
    COHESION: "채팅 응집도",
    READBACK: "되읽기·호명",
    STRUCTURE: "말 구조",
}


def normalize(text: str) -> str:
    """되풀이 글자를 둘로 접고("ㅋㅋㅋㅋ" → "ㅋㅋ") 띄어쓰기를 하나로."""
    return " ".join(_REPEAT.sub(r"\1\1", text).split())


def split_reactions(text: str) -> tuple[set[str], str]:
    """반응 낱말(ㅋ, ㅠ, ㄷㄷ, ?)을 내용과 나눈다. 반응 종류의 이름들과 남은 내용을 돌려준다."""
    kinds = {m.lastgroup for m in _REACTION.finditer(text) if m.lastgroup}
    return kinds, " ".join(_REACTION.sub(" ", text).split())


def split_pieces(lines: Sequence[TranscriptLine], budget: int) -> list[list[TranscriptLine]]:
    """받아쓰기를 조각으로 자른다. 조각이 차면 뒤쪽 30% 안에서 가장 긴 침묵 앞에서 자른다."""
    pieces: list[list[TranscriptLine]] = []
    current: list[TranscriptLine] = []
    size = 0
    for line in lines:
        if current and size + _tokens(line) > budget:
            candidates = current + [line]
            best, best_gap, before = len(current), -1.0, 0
            for i in range(1, len(candidates)):
                before += _tokens(candidates[i - 1])
                gap = candidates[i].start - candidates[i - 1].end
                if before >= budget * 0.7 and gap >= best_gap:  # 같으면 뒤쪽(조각을 크게)
                    best, best_gap = i, gap
            pieces.append(candidates[:best])
            current = candidates[best:]
            size = sum(_tokens(x) for x in current)
        else:
            current.append(line)
            size += _tokens(line)
    if current:
        pieces.append(current)
    return pieces


def _tokens(line: TranscriptLine) -> int:
    # ponytail: 글자 수로 토큰을 어림한다(번호와 시각 몫 10). 측정대가 틀렸다고 하면 토크나이저로.
    return len(line.text) + 10


def loudness(path: Path) -> list[float]:
    """뽑은 소리(16비트 wav)에서 30초 창마다 가장 큰 1초의 크기(dBFS). 모델을 쓰지 않는다.

    창의 평균이 아니라 가장 큰 1초를 쓴다: 몇 초짜리 웃음이나 고함이 30초 평균에 묻히지 않고,
    가장 큰 1초마저 작으면 그 30초가 통째로 조용했다는 뜻이다.
    """
    out: list[float] = []
    with wave.open(str(path)) as f:
        rate, channels = f.getframerate(), f.getnchannels()
        while chunk := f.readframes(int(rate * WINDOW)):
            x = np.frombuffer(chunk, dtype="<i2").reshape(-1, channels).mean(axis=1) / 32768
            seconds = np.array_split(x, math.ceil(len(x) / rate))
            rms = max(float(np.sqrt(np.mean(np.square(s)))) for s in seconds)
            out.append(max(SILENT_DB, 20 * math.log10(rms)) if rms else SILENT_DB)
    return out


@dataclass(frozen=True)
class Event:
    """신호 하나가 짚은 곳. text는 머리말에 그대로 들어가는 말이다."""

    signal: str
    first: int
    last: int
    text: str


class _Msg:
    __slots__ = ("raw", "time", "line", "text", "kinds", "content", "fresh")

    def __init__(self, raw: ChatMessage, line: int) -> None:
        self.raw = raw
        # 장면 시각. 원고 처음보다 앞이면 줄 1에 붙는다. 후원은 장면의 반응이 아니라 원인이라 당기지 않는다.
        self.time = raw.time if raw.amount is not None else raw.time - LAG
        self.line = line
        self.text = normalize(raw.text)
        self.kinds, self.content = split_reactions(self.text)
        self.fresh: list[str] = []
        """같은 글쓴이가 같은 낱말 창에서 처음 쓴 낱말. 도배 한 사람이 낱말을 튀게 하지 않도록."""


class Analysis:
    """원고 하나의 신호와 줄인 채팅. 원고 전체를 한 번 훑어 두고 조각마다 잘라 쓴다."""

    def __init__(
        self,
        lines: Sequence[TranscriptLine],
        chat: Sequence[ChatMessage],
        signals: Collection[str] = SIGNALS,
        loud: Sequence[float] = (),
    ) -> None:
        """loud: 30초 창마다 소리 크기(`loudness`). 없으면 소리 크기 신호를 내지 않는다."""
        unknown = set(signals) - set(SIGNALS)
        if unknown:
            raise ValueError(f"없는 신호예요: {', '.join(sorted(unknown))}. 있는 것: {SIGNALS}")
        self.lines = list(lines)
        self._starts = [x.start for x in self.lines]
        self.events: dict[str, list[Event]] = {s: [] for s in SIGNALS}
        if not self.lines:
            chat, loud = [], []
        msgs = [_Msg(m, 0) for m in chat]
        for m in msgs:
            m.line = self._line_at(m.time)
        msgs.sort(key=lambda m: m.time)
        self.msgs = msgs
        self._msg_lines = [m.line for m in msgs]

        seen: set[tuple[int, str, str]] = set()
        self._background: Counter[str] = Counter()
        self._windows: dict[int, Counter[str]] = defaultdict(Counter)
        for m in msgs:
            w = _window(m.time, BURST_WINDOW)
            for word in {x.casefold() for x in m.content.split() if len(x) >= 2}:
                if (w, m.raw.author, word) not in seen:
                    seen.add((w, m.raw.author, word))
                    m.fresh.append(word)
                    self._background[word] += 1
                    self._windows[w][word] += 1
        self._background_n = sum(self._background.values())

        self._measure(loud)
        if LOUDNESS in signals:
            self._loudness()
        if msgs:
            for name, find in [
                (SURGE, self._surge),
                (DONATION, self._donation),
                (REACTION, self._reaction),
                (BURST, self._burst),
                (COHESION, self._cohesion),
                (READBACK, self._readback),
            ]:
                if name in signals:
                    find()
        if STRUCTURE in signals and self.lines:
            self._structure()
        for events in self.events.values():
            events.sort(key=lambda e: (e.first, e.last))

    # 조각에 붙이기

    def header(self, first: int, last: int) -> list[str]:
        """줄 first~last에 걸친 신호를 말로. 신호 순서대로, 신호마다 줄 순서대로."""
        out: list[str] = []
        for name in SIGNALS:
            hits = [e.text for e in self.events[name] if e.first <= last and e.last >= first]
            # 채팅이 몰린 곳과 소리가 커진 곳은 agent가 빠짐없이 따지니 줄이지 않는다(ADR-0025).
            if name in (SURGE, LOUDNESS):
                out += hits
                continue
            out += hits[:CAP]
            if len(hits) > CAP:
                out.append(f"{_NAMES[name]}: 그 밖에 {len(hits) - CAP}곳 더")
        return out

    def condensed(self, first: int, last: int) -> CondensedChat:
        """줄 first~last에 붙는 채팅(장면 시각 기준)을 줄인다."""
        lo = bisect.bisect_left(self._msg_lines, first)
        hi = bisect.bisect_right(self._msg_lines, last)
        msgs = self.msgs[lo:hi]
        repeats = [
            RepeatedChat(text, n)
            for text, n in Counter(m.text for m in msgs if m.text).most_common(REPEATS)
            if n >= 3
        ]
        buckets: dict[int, list[_Msg]] = defaultdict(list)
        for m in msgs:
            if len(_squash(m.content)) >= 2:
                buckets[_window(m.time, SAMPLE_WINDOW)].append(m)
        samples: list[ChatMessage] = []
        for bucket in buckets.values():
            unique = list({m.text: m for m in bucket}.values())
            sims = _similarities([_grams(m.content) for m in unique])
            ranked = sorted(zip(sims, range(len(unique))), reverse=True)[:SAMPLES]
            samples += [unique[i].raw for _, i in sorted(ranked, key=lambda x: x[1])]
        words = Counter(w for m in msgs for w in m.fresh)
        burst = [w for _, w in self._bursting(words)[:BURST_WORDS]]
        return CondensedChat(repeats, sorted(samples, key=lambda m: m.time), burst)

    # 신호 찾기

    def _measure(self, loud: Sequence[float]) -> None:
        """30초 창마다 사람 수, 후원, 소리 크기를 재고 근처의 평소값과 수정 z 점수를 붙인다."""
        last = max([self.lines[-1].end if self.lines else 0.0, *(m.time for m in self.msgs)])
        n = max(int(last // WINDOW) + 1, len(loud)) if self.lines else 0
        people: list[set[str]] = [set() for _ in range(n)]
        donations, amounts = [0] * n, [0] * n
        for m in self.msgs:
            w = max(0, _window(m.time, WINDOW))
            people[w].add(m.raw.author)  # 도배해도 한 사람은 한 번
            if m.raw.amount is not None:
                donations[w] += 1
                amounts[w] += m.raw.amount

        # 사람 수와 후원 건수는 셈이라, 흩어진 정도가 0으로 무너지면 푸아송 잡음(√평소값)을 바닥으로 둔다.
        def poisson(usual: float) -> float:
            return math.sqrt(max(usual, 1.0))

        self._chatters = _robust([len(p) for p in people], poisson)
        self._donations = _robust(donations, poisson)
        # 후원 크기는 창의 합이 아니라 후원 하나하나를 근처(앞뒤 NEARBY)의 다른 후원과 견준다. 후원이 드물면
        # 창의 평소값이 0이 되어 모든 후원이 크다고 나오기 때문이다. 단위(원, 별풍선)가 달라도 비율로 보도록 log로
        # 재고, 흩어진 정도의 바닥 0.5는 약 1.6배다. 근처에 후원이 하나둘뿐이면 수정 z가 3.5를 넘을 수 없다.
        gifts = sorted((m.time, math.log(m.raw.amount)) for m in self.msgs if m.raw.amount)
        times = [t for t, _ in gifts]
        self._size_z = [0.0] * n
        size_usual: list[float | None] = [None] * n
        for w in range(n):
            lo = bisect.bisect_left(times, (w + 0.5) * WINDOW - NEARBY)
            hi = bisect.bisect_right(times, (w + 0.5) * WINDOW + NEARBY)
            if lo < hi:
                size_usual[w] = round(math.exp(median(x for _, x in gifts[lo:hi])))
        for t, x in gifts:
            lo = bisect.bisect_left(times, t - NEARBY)
            near = [v for _, v in gifts[lo : bisect.bisect_right(times, t + NEARBY)]]
            usual = median(near)
            z = (x - usual) / max(1.4826 * median(abs(v - usual) for v in near), 0.5)
            w = max(0, _window(t, WINDOW))
            self._size_z[w] = max(self._size_z[w], z)
        self._loud_values = list(loud)
        self._loud = _robust(self._loud_values, lambda b: 1.0)  # 1dB보다 작은 흔들림은 보지 않는다
        self.measures = [
            # 원고 폴더의 measures.jsonl 한 줄. 바꾸면 docs/workspace.md도 고친다.
            {
                "start": w * WINDOW,
                "end": (w + 1) * WINDOW,
                "chatters": len(people[w]) if self.msgs else None,
                "chatters_usual": self._chatters[w][0] if self.msgs else None,
                "donations": donations[w] if self.msgs else None,
                "donations_usual": self._donations[w][0] if self.msgs else None,
                "donation_amount": amounts[w] if self.msgs else None,
                "donation_size_usual": size_usual[w],
                "loudness": round(loud[w], 1) if w < len(loud) else None,
                "loudness_usual": round(self._loud[w][0], 1) if w < len(loud) else None,
            }
            for w in range(n)
        ]
        self._people = [len(p) for p in people]
        self._donation_n = donations

    def _surge(self) -> None:
        hot = [w for w, (_, z) in enumerate(self._chatters) if z >= Z]
        for run in _runs(hot):
            peak = max(self._people[w] / max(self._chatters[w][0], 1.0) for w in run)
            a, b = self._span_of(run, WINDOW)
            self._add(SURGE, a, b, f"에 채팅이 몰림(근처 평소의 {peak:.0f}배 사람)")

    def _donation(self) -> None:
        many = {w for w, (_, z) in enumerate(self._donations) if z >= Z}
        big = {w for w, z in enumerate(self._size_z) if z >= Z}
        for run in _runs(sorted(many | big)):
            more, bigger = any(w in many for w in run), any(w in big for w in run)
            what = "많고 큰" if more and bigger else "많은" if more else "큰"
            count = sum(self._donation_n[w] for w in run)
            a, b = self._span_of(run, WINDOW)
            self._add(DONATION, a, b, f"에 근처 평소보다 {what} 후원({count}건)")

    def _loudness(self) -> None:
        for sign, what in [(1, "커짐"), (-1, "갑자기 작아짐")]:
            hot = [w for w, (_, z) in enumerate(self._loud) if sign * z >= Z]
            for run in _runs(hot):
                gap = max(abs(self._loud_values[w] - self._loud[w][0]) for w in run)
                a, b = self._span_of(run, WINDOW)
                self._add(LOUDNESS, a, b, f"에 소리가 {what}(근처 평소보다 {gap:.0f}dB)")

    def _reaction(self) -> None:
        total: Counter[int] = Counter()
        kinds: dict[str, Counter[int]] = {k: Counter() for k in _REACTIONS}
        for m in self.msgs:
            w = _window(m.time, WINDOW)
            total[w] += 1
            for k in m.kinds:
                kinds[k][w] += 1
        for kind, symbol in _REACTIONS.items():
            usual = sum(kinds[kind].values()) / len(self.msgs)
            hot = [
                w
                for w in sorted(kinds[kind])
                if kinds[kind][w] >= 5 and kinds[kind][w] / total[w] >= usual + 0.3
            ]
            for run in _runs(hot):
                share = sum(kinds[kind][w] for w in run) / sum(total[w] for w in run)
                a, b = self._span_of(run, WINDOW)
                self._add(REACTION, a, b, f"에 {kind} 반응이 많음({symbol}, 채팅의 {share:.0%})")

    def _burst(self) -> None:
        hot = {w: self._bursting(c) for w, c in self._windows.items()}
        for run in _runs(sorted(w for w, found in hot.items() if found)):
            best: dict[str, float] = {}
            for w in run:
                for z, word in hot[w]:
                    best[word] = max(best.get(word, 0), z)
            words = sorted(best, key=lambda x: -best[x])[:3]
            a, b = self._span_of(run, BURST_WINDOW)
            self._add(BURST, a, b, f"에 튀는 낱말: {', '.join(words)}")

    def _bursting(self, counts: Counter[str]) -> list[tuple[float, str]]:
        """그 구간에서 원고 전체보다 튀는 낱말(log-odds z > 3, 글쓴이 3명 이상), 큰 순서.

        Monroe의 log-odds에 고른 사전(낱말마다 0.5)을 둔다.
        ponytail: 기준선이 원고 전체다. 화제가 천천히 바뀌는 방송이면 앞뒤 10~15분 기준선이 나을 수 있다.
        """
        alpha = 0.5
        alpha0 = alpha * (len(self._background) + 1)
        n1 = sum(counts.values())
        n2 = self._background_n - n1
        found: list[tuple[float, str]] = []
        for word, y1 in counts.items():
            if y1 < 3:
                continue
            y2 = self._background[word] - y1
            delta = math.log((y1 + alpha) / (n1 + alpha0 - y1 - alpha)) - math.log(
                (y2 + alpha) / (n2 + alpha0 - y2 - alpha)
            )
            z = delta / math.sqrt(1 / (y1 + alpha) + 1 / (y2 + alpha))
            if z > 3:
                found.append((z, word))
        return sorted(found, reverse=True)

    def _cohesion(self) -> None:
        buckets: dict[int, dict[str, _Msg]] = defaultdict(dict)
        for m in self.msgs:
            if _squash(m.content):
                buckets[_window(m.time, WINDOW)].setdefault(m.raw.author, m)  # 글쓴이마다 하나
        rows: list[tuple[int, int, float, str]] = []  # 창, 글쓴이 수, 비슷한 정도, 예
        for w, by_author in buckets.items():
            if len(by_author) < 2:
                continue
            msgs = list(by_author.values())
            sims = _similarities([_grams(m.content) for m in msgs])
            example = msgs[max(range(len(msgs)), key=lambda i: sims[i])].content
            rows.append((w, len(msgs), sum(sims) / len(sims), example))
        if len(rows) < 3:
            return
        # 채팅이 많아지면 메시지가 저절로 짧고 비슷해진다. log(수)로 맞춘 직선을 빼고 남은 만큼만 본다.
        xs = [math.log(r[1]) for r in rows]
        ys = [r[2] for r in rows]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        var = sum((x - mx) ** 2 for x in xs)
        slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var if var else 0.0
        residuals = [y - my - slope * (x - mx) for x, y in zip(xs, ys)]
        sd = math.sqrt(sum(r * r for r in residuals) / len(residuals))
        if not sd:
            return
        hot = {row[0]: row[3] for row, r in zip(rows, residuals) if r >= 2.5 * sd and row[1] >= 5}
        for run in _runs(sorted(hot)):
            a, b = self._span_of(run, WINDOW)
            self._add(COHESION, a, b, f'에 비슷한 채팅이 몰림(예: "{hot[run[0]]}")')

    def _readback(self) -> None:
        line_grams = [_grams(x.text) for x in self.lines]
        done: set[int] = set()
        for m in self.msgs:
            grams = _grams(m.content)
            # ponytail: 다섯 글자 미만은 인사·감탄과 겹치기 쉬워 건너뛴다.
            if len(_squash(m.content)) < 5:
                continue
            lo = bisect.bisect_left(self._starts, m.raw.time)
            hi = bisect.bisect_right(self._starts, m.raw.time + READBACK_AHEAD)
            for i in range(lo, hi):
                if i not in done and len(grams & line_grams[i]) >= 0.6 * len(grams):
                    done.add(i)
                    n = self.lines[i].number
                    self._add(READBACK, n, n, f'에 채팅을 되읽은 듯함("{m.content}")')
                    break

        times: dict[str, list[float]] = defaultdict(list)
        for m in sorted(self.msgs, key=lambda m: m.raw.time):
            if len(_squash(m.raw.author)) >= 2:
                times[_squash(m.raw.author)].append(m.raw.time)
        for line in self.lines:
            text = _squash(line.text)
            for at in (i for i, c in enumerate(text) if c == "님"):
                # ponytail: "닉네임님"만 찾는다. 님 없이 부르는 것은 받아쓰기 오류와 섞여 아직 안 잡는다.
                for size in range(min(at, 20), 1, -1):
                    seen = times.get(text[at - size : at])
                    if seen and _any_between(seen, line.start - NAME_RECENT, line.end):
                        name = text[at - size : at]
                        self._add(READBACK, line.number, line.number, f"에 닉네임을 부름({name}님)")
                        break

    def _structure(self) -> None:
        for before, after in zip(self.lines, self.lines[1:]):
            gap = after.start - before.end
            if gap >= SILENCE:
                self._add(STRUCTURE, before.number, after.number, f" 사이에 {gap:.0f}초 말이 없음")
        runs: list[list[TranscriptLine]] = []
        for line in self.lines:
            last = runs[-1][-1] if runs else None
            if last and line.start - last.end < 2 and line.speaker == last.speaker:
                runs[-1].append(line)
            else:
                runs.append([line])
        for run in runs:
            seconds = run[-1].end - run[0].start
            if seconds >= MONOLOGUE:
                who = f"{run[0].speaker}가 " if run[0].speaker else ""
                self._add(
                    STRUCTURE,
                    run[0].number,
                    run[-1].number,
                    f"에 {who}쉬지 않고 {seconds / 60:.0f}분 동안 말함(공지나 이야기일 수 있음)",
                )

    # 거들기

    def _add(self, signal: str, first: int, last: int, tail: str) -> None:
        span = f"줄 {first}" if first == last else f"줄 {first}~{last}"
        self.events[signal].append(Event(signal, first, last, span + tail))

    def _line_at(self, t: float) -> int:
        """시각 t에 걸린 받아쓰기 줄의 번호(그 시각 앞에서 가장 가까이 시작한 줄)."""
        i = max(0, bisect.bisect_right(self._starts, t) - 1)
        return self.lines[i].number if self.lines else 0

    def _span_of(self, run: list[int], size: float) -> tuple[int, int]:
        a = self._line_at(run[0] * size)
        return a, max(a, self._line_at((run[-1] + 1) * size - 1e-3))


def _robust(values: Sequence[float], floor: Callable[[float], float]) -> list[tuple[float, float]]:
    """값마다 (평소값, 수정 z 점수). 평소값은 앞뒤 NEARBY 안의 중앙값, 흩어진 정도는 1.4826 × MAD.

    흩어진 정도가 floor(평소값)보다 작으면 floor를 쓴다(조용한 곳에서 0으로 나누지 않으려고).
    """
    r = int(NEARBY // WINDOW)
    out: list[tuple[float, float]] = []
    for i, x in enumerate(values):
        near = values[max(0, i - r) : i + r + 1]
        usual = median(near)
        spread = max(1.4826 * median(abs(v - usual) for v in near), floor(usual))
        out.append((usual, (x - usual) / spread))
    return out


def _window(t: float, size: float) -> int:
    return int(t // size)


def _runs(sorted_windows: list[int]) -> list[list[int]]:
    """이어진 창끼리 묶는다: [1, 2, 5] → [[1, 2], [5]]."""
    runs: list[list[int]] = []
    for w in sorted_windows:
        if runs and runs[-1][-1] == w - 1:
            runs[-1].append(w)
        else:
            runs.append([w])
    return runs


def _squash(text: str) -> str:
    return "".join(text.split())


def _grams(text: str) -> set[str]:
    """띄어쓰기를 지운 글자 두 개씩(한 글자면 그 글자). 채팅의 띄어쓰기는 믿을 수 없다."""
    s = _squash(text).casefold()
    return {s[i : i + 2] for i in range(len(s) - 1)} or ({s} if s else set())


def _similarities(grams: list[set[str]]) -> list[float]:
    """메시지마다 모든 메시지의 중심과의 코사인 비슷한 정도(Lightor의 유사도)."""
    center = Counter(g for gs in grams for g in gs)
    norm = math.sqrt(sum(v * v for v in center.values()))
    return [
        sum(center[g] for g in gs) / (math.sqrt(len(gs)) * norm) if gs and norm else 0.0
        for gs in grams
    ]


def _any_between(sorted_times: list[float], start: float, end: float) -> bool:
    i = bisect.bisect_left(sorted_times, start)
    return i < len(sorted_times) and sorted_times[i] <= end
