"""page의 템플릿, 밖으로 복사할 글, candidate를 적은 page. 내용은 모두 가짜다."""

from pathlib import Path

import json
from typing import Any

from test_numbers import read_all
from test_web import URL, call, web

from konuri.runtime import Runtime

__all__ = ["web"]


def clock(s: float) -> str:
    return f"{int(s) // 3600}:{int(s) // 60 % 60:02}:{int(s) % 60:02}"


def numbers(rt: Runtime, sid: str) -> None:
    read_all(rt, sid)
    assert rt.number_candidates(sid, unsifted=True)
    rt.write_raw(sid)


def candidates(rt: Runtime, sid: str) -> list[dict[str, Any]]:
    return json.loads(rt.write_raw(sid).path.read_text(encoding="utf-8"))["candidates"]


def test_templates_are_files_and_never_overwritten(tmp_path: Path) -> None:
    rt = Runtime(tmp_path / "ws")
    assert [t["name"] for t in rt.page_templates()] == ["영상 기획", "진척도", "source 하나 정리"]
    folder = tmp_path / "ws/templates/page"
    (folder / "영상 기획.md").write_text("고친 글")
    (folder / "진척도.md").unlink()
    (folder / "내 것.md").write_text("더한 글")
    got = Runtime(tmp_path / "ws").page_templates()
    assert got[0] == {"name": "영상 기획", "md": "고친 글"}
    assert [t["name"] for t in got] == ["영상 기획", "source 하나 정리", "내 것"]


def test_copy_turns_numbers_into_timed_links(web: tuple[Runtime, str, int]) -> None:
    rt, sid, port = web
    numbers(rt, sid)
    rt.title_source(sid, "가짜 [첫] 방송")
    md = (
        "- #1.2 여기부터. 끝은 #1.\n"
        "#1 1:02:03 / `#1.1` / #1.99 / #9 / [보기](https://example.com/#1)\n"
        "```\n#1.1\n```\n"
        "#1.1번"
    )
    rt.add_page()
    rt.write_page("제목 없음", md, rt.read_page("제목 없음")[1])
    status, got = call(port, "POST", "/api/page/copy", {"md": md})
    assert status == 200
    c = {x["number"]: x for x in candidates(rt, sid)}
    assert got["text"] == (
        f"- [{c[2]['title'] or c[2]['name']} ({clock(c[2]['start'])})]"
        f"({URL}?currentTime={int(c[2]['start'])}) 여기부터. 끝은 [가짜 \\[첫\\] 방송]({URL}).\n"
        f"[가짜 \\[첫\\] 방송 (1:02:03)]({URL}?currentTime=3723) / `#1.1` / #1.99 / #9 / "
        "[보기](https://example.com/#1)\n"
        "```\n#1.1\n```\n"
        f"[{c[1]['title'] or c[1]['name']} ({clock(c[1]['start'])})]"
        f"({URL}?currentTime={int(c[1]['start'])})번"
    )
    assert rt.read_page("제목 없음")[0] == md  # page는 그대로다

    assert call(port, "GET", f"/api/mentions?source={sid}&number=2") == (200, ["제목 없음"])
    assert call(port, "GET", f"/api/mentions?source={sid}&number=3") == (200, [])
