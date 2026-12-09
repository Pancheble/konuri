import pytest

from konuri.bench.asr import (
    cer,
    invented,
    line_errors,
    normalize,
    noun_recall,
    number_words,
    onset_error,
    resplit,
)


def test_띄어쓰기와_문장_부호는_오류로_세지_않는다() -> None:
    assert normalize("아, 안 돼! OK?") == "아안돼ok"
    assert cer("오늘도 방송 켰습니다.", "오늘도방송 켰습니다") == 0


def test_글자_오류율은_바꾸기_빼기_넣기를_정답_길이로_나눈다() -> None:
    assert cer("감자 삶았던 거", "감자 살았던 거요") == pytest.approx(2 / 6)  # pyright: ignore[reportUnknownMemberType]
    assert cer("감자", "") == 1
    with pytest.raises(ValueError):
        cer("...", "감자")


def test_말이_없는_구간에서_지어낸_글자를_센다() -> None:
    assert invented("") == 0
    assert invented(" 시청해 주셔서 감사합니다. ") == 11


def test_고유명사는_나온_횟수로_맞힌_비율을_센다() -> None:
    reference = "감자님 오셨네요. 감자님 보셨어요? 김치볶음밥님 감사합니다."
    assert (
        noun_recall(
            reference,
            "감자님 오셨네요. 강자님 보셨어요? 김치 볶음밥님",
            ["감자", "김치볶음밥", "님"],  # 한 글자짜리 "님"은 세지 않는다
        )
        == 2 / 3
    )
    with pytest.raises(ValueError):
        noun_recall(reference, reference, ["고구마"])


def test_틀린_줄의_오류_비율이_높게_나온다() -> None:
    errors = line_errors(
        "오늘은 점프 맵 합니다. 숨 참고.", ["오늘은 점프 맵 합니다", "구독과 좋아요", "숨 참고"]
    )
    assert errors[0] == 0 and errors[2] == 0
    assert errors[1] > 0.8


def test_타임스탬프_오차는_가장_가까운_줄_시작과의_차이의_중앙값이다() -> None:
    assert onset_error([10.0, 20.0, 30.0], [10.2, 19.5, 33.0, 50.0]) == 0.5


def test_줄은_쉼과_화자_바뀜과_길이에서_더_자른다() -> None:
    def word(start: float, text: str, speaker: str = "가") -> dict[str, object]:
        return {"start": start, "end": start + 0.4, "text": text, "speaker": speaker}

    words = [
        word(0.0, "올릴까요?"),
        word(0.5, "내려", "나"),
        word(1.0, "내려", "나"),
        word(3.0, "그냥", "나"),
        word(3.5, "초록색", "나"),
    ]
    lines = [" ".join(str(w["text"]) for w in line) for line in resplit(words)]
    assert lines == ["올릴까요?", "내려 내려", "그냥 초록색"]
    assert len(resplit([word(i * 0.5, "아") for i in range(10)], longest=2.0)) == 3
    assert resplit([]) == []


def test_엔진_줄의_경계는_그대로_둔다() -> None:
    lines = [{"text": "하나, 둘."}, {"text": "셋"}]
    words: list[dict[str, object]] = [
        {"start": 0.0, "end": 0.4, "text": "하나"},
        {"start": 0.5, "end": 0.9, "text": "둘"},
        {"start": 1.0, "end": 1.4, "text": "셋"},
    ]
    number_words(lines, words)
    assert [w["line"] for w in words] == [0, 0, 1]
    assert [len(line) for line in resplit(words)] == [2, 1]
