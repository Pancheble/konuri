"""화면 캡처 뽑기: 장면이 바뀌는 곳에서 뽑고, 거의 같은 것은 버리고, 한 장에 모은다."""

import io
import math
from pathlib import Path
from typing import Any

import av
import numpy as np

SAMPLE_FPS = 2.0
"""화면을 살펴보는 간격(초당 장). 캡처를 이만큼 뽑는 게 아니라 바뀌었는지 보는 간격이다."""
CHANGE = 0.04
"""작은 그림(64x36 흑백)의 평균 밝기 차이가 이 비율 이상이면 장면이 바뀐 것으로 본다."""
THUMB_WIDTH = 480
# ponytail: 화면 전체의 평균 차이라서 화면 한구석의 작은 움직임은 못 잡는다(참고한 저장소도 같다).
# 놓치는 장면이 나오면 구역별 차이의 최댓값으로 바꾼다.


def scene_changes(
    media: str | Path, start: float, end: float, limit: int
) -> list[tuple[float, np.ndarray]]:
    """start~end초에서 화면이 바뀐 곳의 (원고 시각, RGB 그림). 처음 화면은 항상 든다.

    limit보다 많으면 고르게 솎아 limit장만 남긴다. 영상이 없으면 ValueError.
    """
    out: list[tuple[float, np.ndarray]] = []
    with av.open(str(media)) as container:
        if not container.streams.video:
            raise ValueError("영상이 없는 원고라 화면 캡처가 없어요(소리만 있어요).")
        stream = container.streams.video[0]
        if start > 0:
            container.seek(int(start * av.time_base))
        prev: np.ndarray | None = None
        next_look = start
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            t = float(frame.pts * stream.time_base)
            if t > end:
                break
            if t < next_look:
                continue
            next_look = t + 1 / SAMPLE_FPS
            small = frame.reformat(width=64, height=36, format="gray").to_ndarray().astype(float)
            if prev is not None and np.abs(small - prev).mean() / 255 < CHANGE:
                continue
            prev = small
            height = round(THUMB_WIDTH * frame.height / frame.width / 2) * 2
            thumb = frame.reformat(width=THUMB_WIDTH, height=height, format="rgb24")
            out.append((t, thumb.to_ndarray()))
    if len(out) > limit:
        keep = np.linspace(0, len(out) - 1, limit).round().astype(int)
        out = [out[i] for i in keep]
    return out


def montage(images: list[np.ndarray]) -> np.ndarray:
    """그림을 왼쪽에서 오른쪽, 위에서 아래 순서로 격자에 모은다. 모자란 칸은 검게 둔다."""
    cols = math.ceil(math.sqrt(len(images)))
    rows = math.ceil(len(images) / cols)
    h, w, _ = images[0].shape
    sheet = np.zeros((rows * h, cols * w, 3), dtype=np.uint8)
    for i, image in enumerate(images):
        r, c = divmod(i, cols)
        sheet[r * h : (r + 1) * h, c * w : (c + 1) * w] = image
    return sheet


def write_png(path: Path, image: np.ndarray) -> None:
    """RGB 배열을 PNG로 쓴다. 다 쓴 뒤에야 path가 생긴다."""
    buffer = io.BytesIO()
    container: Any
    with av.open(buffer, "w", format="image2pipe") as container:
        stream: Any = container.add_stream("png")
        stream.width, stream.height, stream.pix_fmt = image.shape[1], image.shape[0], "rgb24"
        frame = av.VideoFrame.from_ndarray(image, format="rgb24")
        for packet in [*stream.encode(frame), *stream.encode()]:
            container.mux(packet)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(buffer.getvalue())
    part.replace(path)
