"""후보 저장소: 템플릿 검사, 줄 범위와 인용, 채점 기준과 점수, 태그, 잰 숫자, 목록. 런타임의 공개 인터페이스에서 본다.

이름은 모두 가짜다(실제 시청자 아이디나 닉네임을 넣지 않는다).
"""

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from mcp.client import Client
from test_memory import person, source
from test_runtime import FakeEngine, runtime

from konuri.contract import Candidate, ChatMessage, LineRange, MemoryPlace, TagCount
from konuri.contract.workspace import CHAT_FILE, MEASURES_FILE
from konuri.mcp import build_server
from konuri.runtime import Runtime

BODY = """## 무슨 일
벌칙으로 노래를 부름
## 왜 재미있나
[[가짜A]]가 계속 놀림
## 근거
채팅이 몰림
## 앞뒤
[[내기]]에서 이어짐"""


def cand(name: str = "벌칙 노래", first: int = 2, last: int = 3, **kw: Any) -> Candidate:
    return Candidate(name, LineRange(first, last), kw.pop("body", BODY), **kw)


def test_write_and_read_candidate(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜A"))
    got = rt.write_candidate(
        sid, cand(tags=["벌칙"], scores={"웃김/수위": 1, "웃김/리액션·귀여움": 2}, quote="말 1")
    )
    assert (got.start, got.end) == (2.0, 5.5)  # 줄 번호를 시각으로 바꾼다
    assert got.categories == {"웃김": 2}  # 큰 갈래는 작은 항목 가운데 가장 높은 것
    assert got.missing_links == ["내기"]  # 없는 문서는 받되 알려 준다
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "벌칙 노래.md"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("---\nname: 벌칙 노래\nlines: 2~3\ntime: 0:00:02~0:00:06\n")
    assert "scores: 웃김/수위=1, 웃김/리액션·귀여움=2" in text
    assert rt.read_candidate(sid, "벌칙 노래") == got
    # 다른 후보를 가리키는 것도 연결이다.
    other = rt.write_candidate(sid, cand("내기", 4, 4))
    assert rt.read_candidate(sid, "벌칙 노래").missing_links == []
    assert other.missing_links == []


def test_candidate_is_checked(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    with pytest.raises(ValueError) as e:
        rt.write_candidate(
            sid,
            cand(
                body="## 무슨 일\n노래\n## 왜 재미있나\n\n## 근거\n채팅",
                last=9,
                scores={"웃김/없는 항목": 2, "사건/방송 사고·버그": 4},
            ),
        )
    told = str(e.value)
    assert "'## 왜 재미있나'" in told and "'## 앞뒤'" in told and "'## 무슨 일'" not in told
    assert "줄은 1~5번까지" in told
    assert "채점 기준에 없는 항목이에요: 웃김/없는 항목" in told
    assert "점수는 0~3이에요: 사건/방송 사고·버그 4" in told
    with pytest.raises(ValueError, match="인용이 줄 2~3 원문에 없어요: 말 4. 그 말은 줄 5에"):
        rt.write_candidate(sid, cand(quote="말 4"))
    with pytest.raises(ValueError, match="점수를 비워"):
        rt.write_candidate(sid, cand(scores={"웃김/수위": 1}, no_match="노래 실력"))
    with pytest.raises(ValueError, match="태그"):
        rt.write_candidate(sid, cand(tags=["벌칙, 노래"]))
    assert rt.list_candidates(sid) == []
    # "모름"이면 받고, 까닭 모름은 점수 없이, 맞는 항목이 없으면 그 말을 적는다.
    unknown = BODY.replace("[[가짜A]]가 계속 놀림", "모름")
    assert rt.write_candidate(sid, cand("a", body=unknown)).categories == {}
    assert rt.write_candidate(sid, cand("b", no_match="노래 실력")).no_match == "노래 실력"


def test_template_and_rubric_are_files_the_editor_changes(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    templates = tmp_path / "ws" / "templates"
    assert (templates / "candidate.md").read_text(encoding="utf-8").count("\n## ") == 4
    (templates / "candidate.md").write_text("## 한 줄\n", encoding="utf-8")
    rt.write_candidate(sid, cand(body="## 한 줄\n노래"))
    with pytest.raises(ValueError, match="'## 한 줄'"):
        rt.write_candidate(sid, cand("x"))
    # 기본 채점 기준: 큰 갈래 넷 아래 항목마다 파일 하나. 편집자가 더하면 항목이 는다.
    rubric = rt.read_rubric()
    assert {i.category for i in rubric} == {"웃김", "사건", "케미", "이야기"}
    수위 = (templates / "rubric" / "웃김" / "수위.md").read_text(encoding="utf-8")
    assert all(f"## {n}" in 수위 for n in range(4))
    # 0~3 단계의 문장은 항목마다 다르다
    리액션 = (templates / "rubric" / "웃김" / "리액션·귀여움.md").read_text(encoding="utf-8")
    assert 수위.split("## 2")[1] != 리액션.split("## 2")[1]
    (templates / "rubric" / "웃김" / "벌칙.md").write_text("# 벌칙\n", encoding="utf-8")
    (templates / "rubric" / "사건" / "방송 사고·버그.md").unlink()
    rt.write_candidate(sid, cand("y", body="## 한 줄\n노래", scores={"웃김/벌칙": 3}))
    with pytest.raises(ValueError, match="채점 기준에 없는 항목"):
        rt.write_candidate(sid, cand("z", body="## 한 줄\n노래", scores={"사건/방송 사고·버그": 1}))
    assert "웃김/벌칙" in {f"{i.category}/{i.name}" for i in Runtime(tmp_path / "ws").read_rubric()}


def test_list_in_source_order_by_tag_group_and_page(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    # 잰 숫자: 런타임이 재료에서 30초 창마다 잰 것 가운데 후보 구간과 겹치는 창을 모은다.
    folder = tmp_path / "ws" / "sources" / sid
    chat = [ChatMessage(26.0 + i / 10, f"가짜{i}", "ㅋㅋ") for i in range(30)]
    chat.append(ChatMessage(3.0, "가짜 후원", "받아라", 1000))

    def write_chat(messages: list[ChatMessage]) -> None:
        rows = "".join(
            json.dumps(dataclasses.asdict(m), ensure_ascii=False) + "\n" for m in messages
        )
        (folder / CHAT_FILE).write_text(rows, encoding="utf-8")

    write_chat(chat)
    a = rt.write_candidate(sid, cand("a", 1, 1, tags=["노래"], scores={"웃김/수위": 2}))
    assert (a.measures["chatters"], a.measures["donations"]) == (31, 1)
    assert (a.measures["donation_amount"], a.measures["chat_surge"]) == (1000, 1.0)
    # 잰 숫자 파일이 지워지거나 채팅이 바뀌면 다시 잰다.
    (folder / MEASURES_FILE).unlink()
    assert rt.read_candidate(sid, "a").measures == a.measures
    write_chat(chat[:10])
    assert rt.read_candidate(sid, "a").measures["chatters"] == 10
    rt.write_candidate(sid, cand("d", 4, 4, tags=["벌칙"]))
    rt.write_candidate(sid, cand("b", 2, 2, tags=["벌칙"], scores={"케미/합방 티키타카": 3}))
    rt.write_candidate(sid, cand("c", 3, 3, tags=["벌칙", "노래"]))
    rt.group_candidates(sid, {"벌칙 받기": ["d", "b"]})

    def names(**kw: Any) -> list[str]:
        return [c.name for c in rt.list_candidates(sid, **kw)]

    assert names() == ["a", "b", "c", "d"]  # 옛 점수와 상관없이 원고에 나온 순서
    assert names(tag="벌칙") == ["b", "c", "d"]
    assert names(group="벌칙 받기") == ["b", "d"]
    # 나눠 받아도 빠지거나 겹치지 않는다.
    assert [names(first=n, count=3) for n in (1, 4, 7)] == [["a", "b", "c"], ["d"], []]
    with pytest.raises(ValueError, match="1부터"):
        rt.list_candidates(sid, first=0)


def test_old_rank_is_kept(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    for n, name in enumerate("abc", 1):
        rt.write_candidate(sid, cand(name, n, n, scores={"웃김/수위": 2}))
    rt.rank_candidates(sid, ["c", "a"])
    assert rt.read_candidate(sid, "c").rank == 1
    assert (
        rt.write_candidate(sid, cand("c", 3, 3, scores={"웃김/수위": 2})).rank == 1
    )  # 고쳐도 남는다
    rt.rank_candidates(sid, ["b"])  # 부를 때마다 통째로 바꾼다
    assert [c.rank for c in rt.list_candidates(sid)] == [None, 1, None]
    with pytest.raises(ValueError, match="없는 후보: 없음"):
        rt.rank_candidates(sid, ["a", "없음"])
    with pytest.raises(ValueError, match="겹친 이름"):
        rt.rank_candidates(sid, ["a", "a"])


def test_title_is_put_on_after_finding(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "a.md"
    # 쓸 때 넘긴 제목은 보지 않는다. 제목이 없으면 파일의 모양이 전과 같다(옛 candidate 파일이다).
    a = rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 2}, title="미리 지은 제목"))
    rt.write_candidate(sid, cand("b", 2, 2))
    assert a.title is None and "title" not in path.read_text(encoding="utf-8")
    assert rt.read_candidate(sid, "a").title is None

    title = '"제가: 언제 졌는데요?"'
    rt.title_candidates(sid, {"a": f" {title} "})
    assert f"\ntitle: {title}\n" in path.read_text(encoding="utf-8")
    assert [c.title for c in rt.list_candidates(sid)] == [title, None]
    assert rt.read_candidate(sid, "a") == dataclasses.replace(a, title=title)  # 제목만 바뀐다

    # 고쳐 쓰고, 점수와 순서와 판정을 고치고, 메모리를 합쳐도 남는다.
    body = BODY.replace("[[가짜A]]", "[[가짜B]]")
    assert rt.write_candidate(sid, cand("a", 1, 2, body=body)).title == title
    rt.score_candidates(sid, {"a": {"웃김/수위": 3}})
    rt.rank_candidates(sid, ["a"])
    rt.mark_used(sid, used=["a"])
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜A"))
    rt.write_memory(sid, MemoryPlace.SOURCE, person("가짜B"))
    rt.merge_memory(sid, "가짜A", ["가짜B"])
    got = rt.read_candidate(sid, "a")
    assert "[[가짜A]]" in got.body
    assert (got.title, got.rank, got.used, got.scores) == (title, 1, True, {"웃김/수위": 3})

    # 하나라도 틀리면 아무것도 바꾸지 않고 틀린 것을 모두 알려 준다.
    with pytest.raises(ValueError) as e:
        rt.title_candidates(sid, {"a": "새 제목", "없음": "제목", "b": "  "})
    assert "없는 후보예요: 없음" in str(e.value) and "b: 제목은" in str(e.value)
    for bad in ["두\n줄", "두\r줄", "두\u2028줄"]:
        with pytest.raises(ValueError, match="한 줄로"):
            rt.title_candidates(sid, {"b": bad})
    assert [c.title for c in rt.list_candidates(sid)] == [title, None]

    # editor가 고친 파일은 읽지 않은 채로 둔다. 비운 제목은 없는 것이다.
    path.write_text(path.read_text(encoding="utf-8").replace(title, ""), encoding="utf-8")
    assert [c.title for c in rt.list_candidates(sid)] == [None, None]
    rt.title_candidates(sid, {"a": "다시 지은 제목"})
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.write_candidate(sid, cand("a", 1, 2))


def test_group_is_put_on_after_finding(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    # 쓸 때 넘긴 group은 보지 않는다.
    a = rt.write_candidate(sid, cand("a", 1, 1, group="미리 지은 묶음"))
    for n, name in enumerate("bc", 2):
        rt.write_candidate(sid, cand(name, n, n))
    assert a.group is None
    rt.group_candidates(sid, {" 벌칙: 걸고 우기기 ": ["a", "c"], "혼자": ["b"]})
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "a.md"
    assert "\ngroup: 벌칙: 걸고 우기기\n" in path.read_text(encoding="utf-8")
    assert rt.read_candidate(sid, "a") == dataclasses.replace(a, group="벌칙: 걸고 우기기")
    got = rt.read_progress(sid)
    assert (got.candidates, got.grouped, got.titled) == (3, 3, 0)

    # 고쳐 써도 남고, 넘긴 후보만 옮긴다.
    assert rt.write_candidate(sid, cand("a", 1, 2)).group == "벌칙: 걸고 우기기"
    rt.group_candidates(sid, {"혼자": ["a"]})
    assert [c.group for c in rt.list_candidates(sid)] == ["혼자", "혼자", "벌칙: 걸고 우기기"]

    # 하나라도 틀리면 아무것도 바꾸지 않고 틀린 것을 모두 알려 준다.
    with pytest.raises(ValueError) as e:
        rt.group_candidates(
            sid, {"새": ["a", "b", "없음"], "다른": ["b"], " ": ["c"], "두\n줄": []}
        )
    told = str(e.value)
    assert "없는 후보예요: 없음" in told and "하나에만 넣어 주세요: b (새, 다른)" in told
    assert told.count("group 이름은") == 2
    assert [c.group for c in rt.list_candidates(sid)] == ["혼자", "혼자", "벌칙: 걸고 우기기"]


def test_sifting_decides_again_over_the_whole_source(tmp_path: Path, sample: Path) -> None:
    """방송 전체에 놓고 거르기: 표시와 까닭이 남고, 편집자가 정한 것과 이미 거른 것은 다시 돌리지 않는다(ADR-0025)."""
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    for i, name in enumerate("abcdefg"):
        why = "웃김\n망설인 까닭: 짧음" if name in "bc" else "웃김"
        body = f"## 무슨 일\n일\n## 왜 재미있나\n{why}\n## 근거\n채팅\n## 앞뒤\n없음"
        line = 1 + i % 5
        rt.write_candidate(sid, cand(name, line, line, body=body, unsure=name in "bc"), "r1")
    folder = tmp_path / "ws" / "sources" / sid / "candidates"
    rt.accept_candidates(sid, ["c"])  # 편집자가 넣어 달라고 한 것
    rt.mark_used(sid, used=["d"])
    for name in "ef":  # 편집자가 직접 고친 것
        path = folder / f"{name}.md"
        path.write_text(path.read_text(encoding="utf-8") + "\n편집자의 말\n", encoding="utf-8")
    rt.read_candidate(sid, "f")  # 에이전트가 다시 읽어도 고쳤다는 것이 남는다
    # 런타임이 칸만 고쳐 쓴 것은 편집자가 고친 것이 아니다.
    rt.group_candidates(sid, {"벌칙": list("abcdefg")})

    with pytest.raises(ValueError) as e:
        rt.sift_candidates(sid, ["a", "없음"], {"a": "겹침", "b": " "})
    for told in ("없는 후보예요: 없음", "한쪽에만 넣어 주세요: a", "b: 망설인 까닭은"):
        assert told in str(e.value)
    assert rt.read_progress(sid).sifted == 1

    # g를 넘기기 전에 끊겼다.
    doubts = {n: "[[b]]가 더 또렷함" for n in "acdef"}
    assert rt.sift_candidates(sid, ["b"], doubts) == ["c", "d", "e", "f"]
    again = runtime(tmp_path, FakeEngine())
    got = {c.name: c for c in again.list_candidates(sid)}
    assert (again.read_progress(sid).sifted, got["g"].sifted) == (6, False)
    assert [n for n in sorted(got) if got[n].unsure] == ["a"]
    a = got["a"].body
    assert a.index("망설인 까닭: [[b]]가 더 또렷함") < a.index("## 근거")
    assert "망설인 까닭" not in got["b"].body  # 다시 highlight로 올렸다
    assert "편집자의 말" in got["e"].body and "편집자의 말" in got["f"].body

    # 이어서 할 때도 다시 돌릴 때도 정해진 것은 그대로다.
    again.accept_candidates(sid, ["a"])
    assert again.sift_candidates(sid, [], {n: "겹침" for n in "abcdefg"}) == list("abcdef")
    assert [c.name for c in again.list_candidates(sid) if c.unsure] == ["g"]
    assert again.read_progress(sid).sifted == 7


def test_unsure_is_told_once_and_only_accepting_clears_it(tmp_path: Path, sample: Path) -> None:
    """망설인 후보의 표시: 처음 쓸 때 정하고, 고쳐 써도 남고, accept_candidates로만 지운다(ADR-0025)."""
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    a = rt.write_candidate(sid, cand("a", 1, 1, unsure=True))
    rt.write_candidate(sid, cand("b", 2, 2))
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "a.md"
    assert "\nunsure: 망설임\n" in path.read_text(encoding="utf-8")
    assert a.unsure and rt.read_candidate(sid, "a") == a
    assert "unsure" not in path.with_name("b.md").read_text(encoding="utf-8")

    # 인용이나 구간을 고치며 표시를 빠뜨려도 highlight로 섞이지 않는다. 뒤늦게 붙지도 않는다.
    assert rt.write_candidate(sid, cand("a", 1, 2)).unsure
    assert not rt.write_candidate(sid, cand("b", 2, 3, unsure=True)).unsure
    rt.group_candidates(sid, {"벌칙": ["a", "b"]})
    rt.title_candidates(sid, {"a": "노래하다 들킨 별이"})

    with pytest.raises(ValueError, match="없는 후보예요: 없음"):
        rt.accept_candidates(sid, ["a", "없음"])
    before = rt.read_candidate(sid, "a")
    assert before.unsure
    rt.accept_candidates(sid, ["a", "b"])
    assert rt.read_candidate(sid, "a") == dataclasses.replace(before, unsure=False, sifted=True)

    # editor가 파일에 모르는 말을 적으면 짐작하지 않고 알려 준다.
    path.write_text(
        path.read_text(encoding="utf-8").replace("---\n", "---\nunsure: 글쎄\n", 1),
        encoding="utf-8",
    )
    assert rt.read_progress(sid).broken == ["a.md"]


def test_old_scores_are_kept_and_unknown_is_told_by_the_reason(
    tmp_path: Path, sample: Path
) -> None:
    """점수를 매기던 때 찾은 후보: 그대로 열리고, 점수 없이 고쳐 써도 적혀 있던 것이 남는다(PRD 0007)."""
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    folder = tmp_path / "ws" / "sources" / sid / "candidates"
    folder.mkdir(parents=True)
    for name, line, head in [
        ("옛 1점", 1, "scores: 웃김/수위=1\nrank: 2"),
        ("옛 것", 2, "no_match: 잔잔함"),
    ]:
        text = f"---\nname: {name}\nlines: {line}~{line}\n{head}\n---\n\n{BODY}\n"
        (folder / f"{name}.md").write_text(text, encoding="utf-8")
    first, second = rt.list_candidates(sid)
    assert (first.scores, first.rank, first.group, first.title) == ({"웃김/수위": 1}, 2, None, None)
    assert not first.unsure  # 표시가 없던 때의 후보는 하이라이트다
    rt.read_candidate(sid, "옛 1점")
    rt.read_candidate(sid, "옛 것")
    assert rt.write_candidate(sid, cand("옛 1점", 1, 2)).scores == {"웃김/수위": 1}
    assert rt.write_candidate(sid, cand("옛 것", 2, 3)).no_match == second.no_match == "잔잔함"
    assert rt.read_progress(sid).unknown == 0

    # 까닭 모름은 점수가 아니라 까닭 칸이 "모름"으로 시작하는지로 센다.
    def why(text: str) -> str:
        return BODY.replace("[[가짜A]]가 계속 놀림", text)

    for text, unknown in [
        ("모름", 1),
        ('"모름". [[내기]] 때문일 수도', 1),
        ("뜻을 모름 채로 웃어서 웃김", 0),
        ("모름지기 벌칙은 받아야 한다고 우김", 0),
    ]:
        rt.write_candidate(sid, cand("새 것", 4, 4, body=why(text)))
        assert rt.read_progress(sid).unknown == unknown, text


def test_temporary_item_for_what_the_editor_only_said(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    # 전에 찾은 source에 남아 있는 임시 항목("임시/벌칙")은 채점 기준에 파일이 없어도 받는다.
    rt.write_candidate(sid, cand("a", 1, 1, scores={"웃김/수위": 3, "임시/벌칙": 1}))
    b = rt.write_candidate(sid, cand("b", 2, 2, no_match="맞는 항목 없음", scores={"임시/벌칙": 3}))
    assert b.categories == {}  # 임시 항목은 큰 갈래의 점수에 들지 않는다
    with pytest.raises(ValueError, match="채점 기준에 없는 항목"):
        rt.write_candidate(sid, cand("c", 3, 3, scores={"임시/": 1}))


def test_broken_candidate_file_is_skipped_and_told(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_candidate(sid, cand("a", tags=["벌칙"]))
    broken = tmp_path / "ws" / "sources" / sid / "candidates" / "깨진.md"
    broken.write_text("머리가 없는 파일\n", encoding="utf-8")
    # 깨진 파일 하나가 다른 후보를 막지 않는다. 어느 파일인지는 알려 준다.
    assert [c.name for c in rt.list_candidates(sid)] == ["a"]
    assert [t.tag for t in rt.read_tags(sid)] == ["벌칙"]
    rt.write_candidate(sid, cand("b", 4, 4))
    assert rt.read_progress(sid).broken == ["깨진.md"]
    with pytest.raises(ValueError, match="머리.*깨진.md"):
        rt.read_candidate(sid, "깨진")


def test_memory_doc_tells_which_candidates_point_at_it(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_candidate(sid, cand("a"))  # 본문이 [[가짜A]]와 [[내기]]를 가리킨다
    rt.write_candidate(sid, cand("b", 4, 4, body=BODY.replace("[[가짜A]]", "누군가")))
    rt.write_memory(sid, MemoryPlace.STREAMER, person("가짜A"))
    assert rt.read_memory(sid, MemoryPlace.STREAMER, "가짜A").candidates == ["a"]


def test_tags_count_here_and_past_sources(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    old = source(rt, sample)
    rt.write_candidate(old, cand("a", tags=["벌칙", "마크"]))
    copy = tmp_path / f"copy{sample.suffix}"
    copy.write_bytes(sample.read_bytes())
    sid = source(rt, copy)
    rt.write_candidate(sid, cand("b", tags=["벌칙"]))
    rt.write_candidate(sid, cand("c", tags=["벌칙", "노래"]))
    assert rt.read_tags(sid) == [
        TagCount("벌칙", 2, 1),
        TagCount("노래", 1, 0),
        TagCount("마크", 0, 1),
    ]
    copy2 = tmp_path / f"copy2{sample.suffix}"
    copy2.write_bytes(sample.read_bytes())
    stranger = source(rt, copy2, "다른 사람")  # 다른 스트리머의 태그는 안 센다
    assert rt.read_tags(stranger) == []


def test_editor_edits_are_not_overwritten(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    rt.write_candidate(sid, cand(tags=["벌칙"]))
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "벌칙 노래.md"
    path.write_text(
        path.read_text(encoding="utf-8").replace("tags: 벌칙", "tags: 벌칙, 편집자"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="직접 고쳤어요.*read_candidate"):
        rt.write_candidate(sid, cand())
    with pytest.raises(ValueError, match="직접 고쳤어요"):
        rt.delete_candidate(sid, "벌칙 노래")
    got = rt.read_candidate(sid, "벌칙 노래")
    assert got.tags == ["벌칙", "편집자"]
    rt.write_candidate(sid, got)  # 다시 읽은 뒤에는 쓸 수 있다
    rt.delete_candidate(sid, "벌칙 노래")
    with pytest.raises(ValueError, match="없는 후보"):
        rt.read_candidate(sid, "벌칙 노래")


def test_candidates_through_mcp(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)

    async def go() -> None:
        async with Client(build_server(rt)) as client:
            c = {"name": "a", "lines": {"first": 2, "last": 3}, "body": BODY}
            got = await client.call_tool("write_candidate", {"source_id": sid, "candidate": c})
            assert not got.is_error, got
            bad = await client.call_tool(
                "write_candidate", {"source_id": sid, "candidate": {**c, "tags": [""]}}
            )
            assert bad.is_error and "태그는" in str(bad.content)
            grouped = {"source_id": sid, "groups": {"벌칙 받기": ["a"]}}
            assert not (await client.call_tool("group_candidates", grouped)).is_error
            page = {"source_id": sid, "group": "벌칙 받기", "count": 15}
            listed = await client.call_tool("list_candidates", page)
            assert not listed.is_error and '"벌칙 받기"' in str(listed.content)
            for tool in ("read_tags", "read_candidate", "delete_candidate"):
                args: dict[str, Any] = {"source_id": sid}
                if tool in ("read_candidate", "delete_candidate"):
                    args["name"] = "a"
                assert not (await client.call_tool(tool, args)).is_error, tool

    asyncio.run(go())


def test_people_roundtrip_reject_merge_and_old_file(tmp_path: Path, sample: Path) -> None:
    rt = runtime(tmp_path, FakeEngine())
    sid = source(rt, sample)
    for n in ("가짜A", "가짜B"):
        rt.write_memory(sid, MemoryPlace.SOURCE, person(n))
    with pytest.raises(ValueError, match="가짜C"):
        rt.write_candidate(sid, cand(people=["가짜A", "가짜C"]))
    assert rt.list_candidates(sid) == []
    got = rt.write_candidate(sid, cand(people=["가짜A", "가짜B", "가짜A"]))
    assert got.people == ["가짜A", "가짜B"]
    assert rt.read_candidate(sid, "벌칙 노래").people == ["가짜A", "가짜B"]
    assert [c.people for c in rt.list_candidates(sid)] == [["가짜A", "가짜B"]]
    rt.merge_memory(sid, "가짜A", ["가짜B"])
    assert rt.read_candidate(sid, "벌칙 노래").people == ["가짜A"]
    # 칸이 없는 옛 후보도 읽히고, 비워 써도 된다.
    rt.write_candidate(sid, cand())
    path = tmp_path / "ws" / "sources" / sid / "candidates" / "벌칙 노래.md"
    assert "people:" not in path.read_text(encoding="utf-8")
    assert rt.read_candidate(sid, "벌칙 노래").people == []
