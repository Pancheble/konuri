"""체험판 자료 만들기: scenes.txt(전부 지어낸 것) -> 작업 폴더 -> demo/에 실을 파일. 제품의 코드로 raw를 만든다."""
import json, random, re, shutil, sys, zipfile
from pathlib import Path
from konuri.contract import Candidate, ChatMessage, LineRange, MemoryDoc, MemoryKind, MemoryPlace, SummaryNode, TranscriptLine
from konuri.materials import FileFetcher
from konuri.runtime import Runtime
from konuri.web.conditions import columns
import konuri, dataclasses, wave, time

here = Path(__file__).parent; out = here.parent
rng = random.Random(6)
sec = lambda t: sum(int(x) * 60 ** i for i, x in enumerate(reversed(t.split(":"))))
scenes = []
for row in (here / "scenes.txt").read_text().splitlines():
    if row.startswith("#") or not row: continue
    if row[0] == "@":
        t, name, tags, people, scores, quote = [x.strip() for x in row[1:].split("|")]
        scenes.append(dict(t=sec(t), name=name, tags=tags.split(","), people=people.split(","), quote=int(quote),
            scores={k: int(v) for k, v in (s.split("=") for s in scores.split(";"))}, why="", say=[], chat=[]))
    elif row[0] == "?": scenes[-1]["why"] = row[2:]
    elif row[0] == ">": scenes[-1]["chat"].append(row[2:])
    else: scenes[-1]["say"].append(row)
END = 3 * 3600 - 240
FILL = ["음 잠깐만요", "채팅 좀 볼게요", "이거 다음에 뭐 하기로 했죠", "물 좀 마시고 올게요", "아 그렇구나", "네 맞아요 맞아요", "그건 이따가 얘기해요",
        "오늘 와 주셔서 고마워요", "이건 좀 어렵네", "다시 해 볼게요", "아니 왜 안 되지", "그럴 수 있죠", "거의 다 왔어요", "잠깐 설정 좀 바꿀게요"]
TALK = ["ㅋㅋㅋ", "ㅋㅋㅋㅋㅋ", "안녕하세요", "오늘 길게 하나요", "귀엽다", "ㄷㄷ", "맞아요", "저도요", "가보자", "ㅋㅋ", "좋다", "헉"]
WHO = [f"지어낸시청자{i}" for i in range(1, 61)]
rows, chat = [], []   # (start, end, text, scene)
for k, s in enumerate(scenes):
    t = float(s["t"])
    for text in s["say"]:
        d = 2.2 + len(text) * .13
        rows.append((t, round(t + d, 1), text, k)); t = round(t + d + rng.uniform(.4, 1.6), 1)
    s["end"] = t
    many = 14 + 9 * max(s["scores"].values())
    chat += [(round(rng.uniform(s["t"], t) + 25, 1), rng.choice(WHO), rng.choice(TALK[:2]), None) for _ in range(many)]
    chat += [(round(s["t"] + 25 + 4 * i + rng.random(), 1), rng.choice(WHO), c, None) for i, c in enumerate(s["chat"], 1)]
t = 8.0
while t < END:
    if not any(s["t"] - 9 < t < s["end"] + 4 for s in scenes):
        text = rng.choice(FILL); rows.append((round(t, 1), round(t + 2.4, 1), text, None))
    t += rng.uniform(9, 24)
chat += [(round(x, 1), rng.choice(WHO), rng.choice(TALK), None) for x in (rng.uniform(0, END) for _ in range(1500))]
chat += [(float(s["t"] + 12), rng.choice(WHO), "잘 보고 있어요", a) for s, a in zip(scenes[2::3], [1000, 5000, 2000, 10000, 3000])]
rows.sort(); chat.sort(key=lambda c: c[0])

class Engine:
    def transcribe(self, media, hints, progress=None, note=None, lines=None):
        return [TranscriptLine(0, a, b, x) for a, b, x, _ in rows]
work = Path(sys.argv[1]); shutil.rmtree(work, ignore_errors=True); work.mkdir(parents=True)
wav = work / "지어낸 방송.wav"
with wave.open(str(wav), "wb") as f: f.setnchannels(1); f.setsampwidth(2); f.setframerate(16000); f.writeframes(b"\0\0" * 8000)
rt = Runtime(work / "ws", fetchers=[FileFetcher()], extractor=Engine())
job = rt.add_source(str(wav), streamer="두부 (지어낸 방송)")
while rt.job_status(job.id).state.value in ("queued", "running"): time.sleep(.05)
print(rt.job_status(job.id))
sid = job.source_id; folder = work / "ws/sources" / sid
shutil.rmtree(folder / "media")   # 소리는 없다. 길이는 마지막 줄의 끝이 된다
meta = json.loads((folder / "source.json").read_text()); meta["location"] = "지어낸 방송.mp4"; (folder / "source.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
(folder / "chat.jsonl").write_text("".join(json.dumps(dataclasses.asdict(ChatMessage(*c)), ensure_ascii=False) + "\n" for c in chat))
for who, what in {"두부": "방송 주인. 놀리면 더 크게 받아 준다", "콩자반": "지난 내기의 떡볶이를 아직 못 받았다", "무말랭이": "조용하다가 썰이 길다"}.items():
    rt.write_memory(sid, MemoryPlace.SOURCE, MemoryDoc(who, MemoryKind.PERSON, what,
        f"## 누구인가\n{what}\n## 스트리머와 어떤 사이인가\n지어낸 사이\n## 같이 나오면 뭐가 웃긴가\n서로 말을 끊는다\n## 받아쓰기에서 이렇게도 적힌다\n없음"))
at = {}
for n, (_, _, _, k) in enumerate(rows, 1):
    if k is not None: at.setdefault(k, []).append(n)
bounds = [0, 4, 9, 12, len(scenes)]
sums = ["방송을 켜고 근황을 얘기하다 손님 둘이 들어온다", "셋이 요리 게임을 하고, 진 두부가 벌칙을 받는다", "공포 게임에서 문 하나를 두고 회의를 한다", "노래를 부르고, 양말의 주인이 밝혀지고, 다음 합방을 알린다"]
first = 1; ids = []
for i, text in enumerate(sums):
    last = len(rows) if i == 3 else at[bounds[i + 1]][0] - 1
    rt.write_node(sid, SummaryNode(f"{i+1}", text, LineRange(first, last))); ids.append(str(i + 1)); first = last + 1
for k, s in enumerate(scenes):
    ev = f"채팅: {' / '.join(s['chat'][:2])}"
    rt.write_candidate(sid, Candidate(s["name"], LineRange(at[k][0], at[k][-1]),
        f"## 무슨 일\n{s['why']}\n## 왜 재미있나\n{s['why']}\n## 근거\n{ev}\n## 앞뒤\n[[{s['people'][0]}]]", tags=s["tags"], scores=s["scores"], people=s["people"], quote=s["say"][s["quote"] - 1]))
rt.rank_candidates(sid, [scenes[i]["name"] for i in (14, 4, 12, 8)])
raw = rt.write_raw(sid); print(raw)
demo = out / "demo"; shutil.rmtree(demo, ignore_errors=True); demo.mkdir(parents=True)
text = (folder / "raw.json").read_text(); (demo / "raw.json").write_text(text)
j = json.loads(text)
def lines(name): return [json.loads(x) for x in (folder / name).read_text().splitlines()]
json.dump({"source": {"id": sid, "streamer": meta["streamer"], "location": meta["location"], "kind": "file", "raw": True, "duration": j["source"]["duration"], "candidates": len(j["candidates"])},
    "columns": columns(j), "transcript": lines("transcript.jsonl"), "chat": lines("chat.jsonl")}, (demo / "data.json").open("w"), ensure_ascii=False)
pkg = Path(konuri.__file__).parent.parent
with zipfile.ZipFile(demo / "app.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for p in sorted(pkg.rglob("*.py")):
        if "bench" not in p.parts: z.write(p, "src/" + str(p.relative_to(pkg)))
    for p in sorted((work / "ws").rglob("*")):
        if p.is_file() and p.name not in ('job.json', 'job.lock', '.lock', 'raw.json'): z.write(p, "ws/" + str(p.relative_to(work / "ws")))
page = (pkg / "konuri/web/index.html").read_text()
assert page.count("<script>") == 1
(demo / "index.html").write_text(page.replace("<script>", '<script src="demo.js"></script>\n<script>', 1).replace("</body>", '<script>demoReady()</script>\n</body>'))
shutil.copy(here / "demo.js", demo); shutil.copy(here / "boot.py", demo); shutil.copy(here / "index.html", out)
print({p.name: p.stat().st_size for p in demo.iterdir()})
