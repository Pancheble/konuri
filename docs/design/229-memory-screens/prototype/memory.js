// memory, 흐름, 알림, source 넣기의 시안(#229). 이름과 글은 모두 지어낸 것이다. 화면을 그리는 틀은 app.js에 있다.
const FIELDS = {
  person: ["누구인가", "스트리머와 어떤 사이인가", "같이 나오면 뭐가 웃긴가", "받아쓰기에서 이렇게도 적힌다"],
  term: ["뜻", "어디서 생겼나", "언제 나오면 웃긴가", "받아쓰기에서 이렇게도 적힌다"],
  criteria: ["무엇을 넣거나 빼나", "왜", "본보기가 된 장면"],
  thread: ["무슨 이야기인가", "지금 어디까지 왔나", "아직 안 풀린 것"],
};
const streamers = [{ id: "1", name: "두부", on: "치지직" }, { id: "2", name: "콩자반", on: "숲" }, { id: "3", name: "무말랭이", on: "치지직" }];
/* 자리: streamer의 id, me(editor memory), s2(source memory). 칸의 글은 [내가 쓴 것, Claude가 쓴 것] */
const docs = [];
let did = 0;
const doc = (place, kind, name, desc, vals, from, when = "어제") => { const d = { id: `d${++did}`, place, kind, name, desc, rev: 0, from, when, f: FIELDS[kind].map((_, i) => { const v = vals[i] || ""; return Array.isArray(v) ? { me: v[0], ai: v[1] || "" } : { me: "", ai: v }; }) }; docs.push(d); return d; };
doc("1", "person", "두부", "방송하는 사람. 웃기다가 갑자기 진지해진다", ["방송하는 사람. 노래와 요리 게임을 자주 한다.", "본인", "화가 날수록 존댓말이 공손해진다.", "두브"], 1, "지난주");
doc("1", "person", "콩자반", "두부의 사촌. 들어오자마자 떡볶이 빚부터 찾는다", ["자주 오는 손님", ["두부의 사촌"], ["둘이 내기하면 거의 두부가 진다.", "인사보다 [[떡볶이 빚]] 얘기가 먼저 나온다. 두부가 말을 못 끝낸다."], "콩자만, 콩잡안"], 2, "오늘");
doc("1", "person", "무말랭이", "편의점에서 일했던 손님. 본인만 모르는 실수를 한다", ["새벽 편의점에서 일했던 손님", "[[콩자반]]이 데려왔다.", "방송을 켜 둔 채 들어와 메아리가 친다. 본인만 모른다.", ""], 2, "오늘");
doc("1", "term", "두부 부장님", "존댓말 벌칙 끝에 붙은 별명", ["채팅이 두부를 부르는 별명", "존댓말로만 화내는 벌칙(#2.7)", "두부가 화를 참을 때 채팅이 결재를 올린다. 두부는 반려로 받는다.", "두부 부장"], 2, "오늘");
doc("1", "term", "장보기 송", "가사를 잊고 냉장고에 있는 것을 부른 노래", ["가사를 모를 때 음식 이름으로 채워 부르는 것", "심야 노래방의 첫 곡(#1.1)", "진지한 노래에서 갑자기 대파가 나올 때", ""], 1, "지난주");
doc("1", "term", "퇴근", "무서운 게임을 끄자는 말", ["무서워서 그만하자는 뜻", "", "무섭다고는 끝까지 안 하고 퇴근 시간이라고 우긴다.", ""], 1, "지난주");
doc("1", "criteria", "뒤늦게 이어지는 이야기", "앞에서 나온 것이 한참 뒤에 돌아오면 넣는다", ["앞에서 흘린 말이 한 시간 넘게 지나 돌아오는 것을 넣는다.", "채팅이 앞의 일을 떠올리며 한꺼번에 올라온다.", "#2.2 #2.14"], 2);
doc("1", "thread", "떡볶이 빚", "두부가 콩자반에게 진 떡볶이 내기", ["내기에 진 두부가 [[콩자반]]에게 떡볶이를 사야 한다.", "석 달이 지나 이자로 튀김이 붙었고, 양말 서른 켤레로 이어졌다.", "떡볶이는 아직 안 샀다."], 3, "오늘");
doc("1", "thread", "다음 합방의 볶음밥", "셋이 진짜로 볶음밥을 만들기로 했다", ["게임에서 태운 볶음밥을 진짜로 만들기로 했다.", "소화기 담당만 정했다.", "언제 하는지, 불은 누가 끄는지"], 2, "오늘");
doc("2", "person", "두부", "떡볶이를 사야 하는 사람", ["자주 전화를 받는 방송인", "[[콩자반]]의 사촌", "콩자반의 전화를 받자마자 끊는다.", ""], 3);
doc("2", "person", "콩자반", "방송하는 사람. 받을 빚은 잊지 않는다", ["방송하는 사람", "본인", "사 준다는 떡볶이 말고는 안 먹는다.", ""], 3);
doc("2", "thread", "떡볶이 빚", "두부에게 받을 떡볶이", ["가위바위보 한 판에 떡볶이를 걸었고 콩자반이 이겼다.", "기다리다 못해 이자라며 두부 집에 양말 서른 켤레를 보냈다. #2.14", "떡볶이는 아직 못 받았다."], 3, "오늘");
doc("3", "term", "점장님", "새벽마다 오던 손님의 정체", ["새벽 손님이 사실 점장이었던 이야기", "편의점에서 일하던 때", "", ""], 2);
doc("me", "criteria", "소리가 없는 scene은 뺀다", "자막만으로 웃겨야 하면 안 쓴다", ["소리가 없거나 거의 안 들리는 것은 뺀다.", "자막만으로는 심심하다.", "#2.1"], 2, "오늘");
doc("me", "criteria", "첫마디에서 바로 시작한다", "손님 소개나 인사는 잘라 낸다", [["소개와 인사를 빼고 첫 웃긴 말에서 시작한다.", "콩자반이 나오는 scene에서 세 번 그렇게 했다."], ["보는 사람이 기다리지 않게"], "#2.3"], 2);
doc("me", "criteria", "예고로 끝나는 것은 뺀다", "다음에 하자는 말만 있으면 안 쓴다", ["다음 방송 이야기만 하는 것은 뺀다.", "그 자리에서 끝나는 일이 없다.", "#2.15"], 2);
doc("s2", "thread", "떡볶이 빚", "빚의 이자가 양말로 돌아온다", ["처음에 온 양말과 떡볶이 빚이 같은 이야기다.", "[[콩자반]]이 양말을 시킨 사람이었다.", "없음"], 2);
doc("s2", "term", "회의", "문을 열기 전에 셋이 하는 말", ["무서워서 시간을 끄는 것", "문 하나 앞에서 10분(#2.10)", "아무 일도 없었는데 지쳐 있을 때", ""], 2);
doc("s2", "person", "점장님", "무말랭이 이야기에 나오는 새벽 손님", ["새벽마다 오던 손님", "[[무말랭이]]가 일하던 가게의 점장", "", ""], 2);
/* streamer를 소개하는 글. 제목은 streamer마다 다르고 정해 둔 항목이 없다. 첫 문단은 제목이 없다. */
const part = (h, ai, me = "") => ({ h, me, ai });
const wikis = {
  1: { when: "오늘", rev: 0, parts: [
    part("", "두부는 치지직에서 방송하는 사람이다. 노래로 시작해서 지금은 요리 게임과 합방을 더 자주 한다. 웃기다가 갑자기 진지해지고, 화가 날수록 존댓말이 공손해진다."),
    part("이름이 두부인 까닭", "", "첫 방송 날 저녁이 두부조림이었다. 이름을 못 정한 채 방송을 켰다가 채팅이 부르는 대로 굳었다. 본인은 지금도 임시 이름이라고 우긴다."),
    part("노래만 하던 2년", "처음 2년은 노래 방송만 했다. 가사를 자주 잊어서 생각나는 음식 이름으로 채워 불렀고, 그 버릇이 지금의 [[장보기 송]]이 됐다. #1.1 마이크가 꺼진 줄 모르고 한 시간을 부른 날도 있다. 오래 본 사람들은 그날을 무성 콘서트라고 부른다."),
    part("사촌과 내기", "사촌 [[콩자반]]이 가장 자주 온다. 어릴 때부터 무엇이든 내기로 정했고 거의 두부가 졌다. 석 달 전에 진 [[떡볶이 빚]]은 아직 남아 있다. [[무말랭이]]는 콩자반이 데려온 뒤로 같이 나온다.", ""),
    part("요즘", "벌칙으로 존댓말만 쓰다가 [[두부 부장님]]이라는 별명이 붙었다. #2.7 셋이 약속한 [[다음 합방의 볶음밥]]은 소화기 담당만 정했고 날짜는 없다.")] },
  2: { when: "오늘", rev: 0, parts: [
    part("", "콩자반은 숲에서 방송하는 사람이고 [[두부]]의 사촌이다. 받을 빚은 절대 잊지 않는다."),
    part("떡볶이를 받으러 다니는 중", "가위바위보 한 판으로 딴 [[떡볶이 빚]]을 아직 못 받았다. 두부에게 전화를 걸면 바로 끊긴다. #3.1 기다리다 못해 이자라며 두부 집에 양말 서른 켤레를 보냈다. #2.14")] },
};
/* 지어낸 위키 글과, Claude가 그것을 나눠 담은 모양 */
const SAMPLE = { text: `단무지(스트리머)
1. 개요[편집]
치지직에서 활동하는 스트리머. 분식집에서 일하며 방송을 시작했다.[1]
2. 방송 역사[편집]
2.1. 옥상 방송 시절[편집]
처음에는 옥탑방 옥상에서 휴대폰으로 방송했다. 비가 오면 방송이 끝났기 때문에 시청자들은 일기예보를 먼저 보고 들어왔다. 이때부터 본 시청자를 '우비단'이라고 부른다.
2.2. 분식집 이후[편집]
사장의 허락을 받고 가게 문을 닫은 뒤에 방송한다. 사장은 '큰무'라는 이름으로 가끔 나온다.
3. 인간관계[편집]
두부: 동네 친구. 내기를 하면 거의 두부가 진다.
큰무: 분식집 사장. 단무지가 지각한 날을 모두 적어 둔다.
4. 사건[편집]
4.1. 튀김 삼백 개 사건[편집]
주문서의 30을 300으로 읽고 튀김 삼백 개를 튀겼다. 밤새 방송을 켜고 이웃에게 나눠 줬다. 사장은 아직 튀김값을 받지 못했다고 한다.
5. 여담[편집]
매운 것을 못 먹는다. 본인은 인정하지 않는다.
[1] 첫 방송에서 직접 말했다.`,
  parts: [
    part("", "단무지는 분식집에서 일하면서 치지직에서 방송하는 사람이다. 가게 문을 닫은 뒤에 방송을 켠다. 매운 것을 못 먹는데 본인은 인정하지 않는다."),
    part("옥상에서 방송하던 때", "처음에는 옥탑방 옥상에서 휴대폰으로 방송했다. 비가 오면 그날 방송이 끝나서, 보는 사람들은 일기예보부터 확인하고 들어왔다. 그때부터 본 사람들을 [[우비단]]이라고 부른다."),
    part("가게 사장과 동네 친구", "일하는 가게의 사장 [[큰무]]가 가끔 나온다. [[두부]]와는 동네 친구이고, 내기하면 거의 두부가 진다."),
    part("튀김 삼백 개", "주문서의 30을 300으로 읽고 튀김 삼백 개를 튀겼다. 그대로 밤새 방송을 켜고 이웃에게 나눠 줬다. [[튀김값]]은 아직 못 갚았다.")],
  docs: [
    ["person", "큰무", "분식집 사장. 단무지가 지각한 날을 모두 적어 둔다", ["단무지가 일하는 분식집의 사장", "사장과 직원", "", ""]],
    ["person", "두부", "동네 친구. 내기하면 거의 진다", ["방송하는 사람", "동네 친구", "내기하면 거의 두부가 진다.", ""]],
    ["term", "우비단", "옥상에서 방송하던 때부터 본 사람들", ["옥상에서 방송하던 때부터 본 시청자", "비가 오면 방송이 끝나던 때", "", ""]],
    ["thread", "튀김값", "튀김 삼백 개의 값을 아직 안 갚았다", ["주문서를 잘못 읽고 튀김 삼백 개를 튀겼다.", "사장이 값을 아직 못 받았다고 한다.", ""]]] };
/* 등록하기 전에 다른 streamer의 방송에서 알게 된 것. 앞은 두부의 memory, 뒤는 단무지를 넣은 뒤 단무지 쪽에서 다시 쓴 것 */
const BEFORE = [["person", "단무지", "분식집에서 일하는 동네 친구", ["분식집에서 일하는 사람", "두부의 동네 친구", "순대 외상 이야기가 나오면 두부가 존댓말로 말을 돌린다.", "단무디"]], ["thread", "순대 외상", "두부가 단무지네 가게에서 외상으로 먹은 순대", ["[[단무지]]가 일하는 가게에서 순대를 외상으로 먹었다.", "세 접시까지 늘었다.", "아직 안 갚았다."]]];
const AFTER = [["person", "두부", "동네 친구. 순대를 외상으로 먹는다", ["방송하는 사람", "단무지의 동네 친구", "일부러 순대 외상을 물으면 두부가 존댓말로 말을 돌린다.", ""]], ["thread", "순대 외상", "두부에게 받을 순대 세 접시 값", ["가게에 온 [[두부]]에게 순대를 외상으로 줬다.", "세 접시까지 늘었다. 두부의 방송에 나갈 때마다 값을 묻는다.", "아직 못 받았다."]]];
const elsewhere = n => docs.filter(d => d.kind === "person" && d.name === n && /^\d/.test(d.place) && !d.gone && !d.apart);
/* scene의 글에서 memory를 가리키는 자리. 소화기 담당은 아직 memory에 없다 */
for (const s of sources) for (const c of s.cands) for (const k of ["what", "why"]) for (const n of ["콩자반", "무말랭이", "떡볶이 빚", "소화기 담당", "회의"]) c[k] = c[k].replace(n, `[[${n}]]`);

/* 방송의 흐름: 시각, 요약, 안의 것 */
const flows = {
  1: [["0:00:00", "가사를 지어 부르며 시작한다", [["0:06:20", "냉장고에 있는 것으로 첫 곡을 채운다"], ["0:31:05", "고음 앞에서 물을 마시러 간다"]]], ["0:50:00", "신청곡을 받는데 모두 같은 노래다", []], ["1:20:15", "장난 없이 자장가를 부르고 마친다", []]],
  2: [
    ["0:00:00", "혼자 인사하다가 양말 상자를 연다", [["0:04:10", "마이크가 꺼진 채 5분을 떠든다"], ["0:11:30", "한 켤레를 시켰는데 서른 켤레가 와서 색깔별로 세운다"]]],
    ["0:24:05", "손님 둘이 들어온다", [["0:24:05", "콩자반이 인사 대신 떡볶이 빚을 찾는다"], ["0:31:20", "무말랭이의 말이 메아리친다"]]],
    ["0:42:40", "셋이 요리 게임을 하다 가게를 태운다", [["0:42:40", "서로 불을 껐다고 믿는다"], ["0:50:15", "콩자반이 접시만 건넨다"], ["1:02:30", "진 두부가 존댓말로만 화를 내고 부장님이라는 별명을 얻는다"]]],
    ["1:18:00", "쉬면서 옛날이야기를 한다", [["1:18:00", "무말랭이가 새벽 편의점 이야기를 한다"]]],
    ["1:31:10", "공포 게임을 한다", [["1:31:10", "문 하나 앞에서 10분을 회의한다"], ["1:43:25", "콩자반이 자기 그림자에 놀란다"]]],
    ["2:08:20", "노래로 마무리한다", [["2:08:20", "셋이 다 다른 노래를 시작한다"], ["2:21:00", "두부가 마지막 곡을 진지하게 부른다"]]],
    ["2:34:30", "양말을 시킨 사람이 콩자반이었던 것이 드러난다", [["2:34:30", "떡볶이 빚의 이자가 양말이었다"], ["2:46:10", "다음에는 진짜로 볶음밥을 만들기로 한다"]]]],
  3: [["0:00:00", "떡볶이 가게 앞에서 두부에게 전화한다", []], ["0:41:50", "지난 내기를 다시 이야기한다", []], ["1:22:00", "떡볶이는 두고 어묵만 먹는다", []]],
};

/* 새로 적은 것. was는 바뀌기 전 */
const byName = (place, name) => docs.find(d => d.place === place && d.name === name);
const shot = d => structuredClone({ name: d.name, desc: d.desc, f: d.f, when: d.when });
const news = [
  { id: "n1", who: "1", src: 2, why: "을 찾으며", when: "오늘 14:02", seen: false, items: [["콩자반", "덧붙임"], ["무말랭이", "새로"], ["두부 부장님", "새로"], ["떡볶이 빚", "바뀜"], ["다음 합방의 볶음밥", "새로"], ["뒤늦게 이어지는 이야기", "새로"]].map(([n, how]) => ({ d: byName("1", n), how })) },
  { id: "n1b", who: "2", src: 2, why: "에 나온 것을 보고", when: "오늘 14:02", seen: false, items: [{ d: byName("2", "떡볶이 빚"), how: "바뀜" }] },
  { id: "n2", who: "me", why: "dropped로 닫은 것을 보고", when: "어제 21:10", seen: true, items: [{ d: byName("me", "예고로 끝나는 것은 뺀다"), how: "새로" }] }];
{ const was = (i, f) => { const it = news[0].items[i]; it.was = shot(it.d); f(it.was); }; was(0, w => w.f[2].ai = ""); was(3, w => { w.f[1].ai = "두부가 전화를 끊는다."; }); const x = news[1].items[0]; x.was = shot(x.d); x.was.f[1].ai = "두부가 전화를 끊는다."; x.was.when = "어제"; }

/* 말 */
const jo = (w, a, b) => { const c = (w.charCodeAt(w.length - 1) - 44032) % 28; return w + (c > 0 ? a : b); };
const placeName = p => p === "me" ? "editor memory" : p[0] === "s" ? "source memory" : `${streamers.find(s => s.id === p).name} memory`;
const alive = p => docs.filter(d => d.place === p && !d.gone);
const byId = id => docs.find(d => d.id === id);
/* 그 화면에서 보이는 자리들. source의 streamer, editor, source의 차례 */
const placesAt = at => at.k === "memo" ? [streamers.some(s => s.id === at.a) ? at.a : "me"] : at.s ? [streamers.find(x => x.name === src(at.s).who)?.id, `s${at.s}`, "me"] : ["1", "2", "3"];
const lookup = n => placesAt(here()).flatMap(p => docs.filter(d => d.place === p && d.name === n && !d.gone));
const memName = n => lookup(n).length ? `<button class="mm" data-do="memo" data-v="${n}">${n}</button>` : n;
const scenesOf = d => d.kind === "criteria" ? [] : sources.flatMap(s => s.cands).filter(c => (d.place[0] !== "s" || d.place === `s${c.s}`) && (c.people.includes(d.name) || c.group === d.name || (c.what + c.why).includes(`[[${d.name}]]`)));

/* memory 하나: 펴면 칸이 보이고 그 자리에서 고친다 */
const fieldsOf = d => d.f.map((v, i) => `<div class="mf"><h4>${FIELDS[d.kind][i]}</h4>${v.me ? `<p>${text(v.me, 1)}</p>` : ""}${v.ai ? (v.me ? `<div class="plus"><small>Claude가 덧붙였어요</small><p>${text(v.ai, 1)}</p></div>` : `<p>${text(v.ai, 1)}</p>`) : ""}${v.me || v.ai ? "" : `<p class="dim">모름</p>`}</div>`).join("");
const byline = d => { const me = d.f.some(v => v.me), ai = d.f.some(v => v.ai); return `${me ? (ai ? "나와 Claude가 적었어요" : "내가 적었어요") : "Claude가 적었어요"} · ${d.when}`; };
/* 다른 streamer와 같은 사람이면 합방에서 안 것이 그 streamer의 memory에도 간다 */
const sameAs = d => d.kind === "person" && !d.apart && /^\d/.test(d.place) && streamers.find(s => s.name === d.name && s.id !== d.place);
function docBody(d, tail = "") {
  if (S.md[d.id]) return docForm(d);
  const sc = scenesOf(d), who = sameAs(d);
  return `${fieldsOf(d)}${who ? `<div class="mf"><h4>같은 사람</h4><p>${who.on}에서 방송하는 <a class="link" href="#memo-${who.id}">${esc(who.name)}</a></p><button class="link apart" data-do="mapart" data-v="${d.id}">다른 사람이에요</button></div>` : ""}${sc.length ? `<div class="mf"><h4>나온 scene</h4><p class="scs">${sc.slice(0, 8).map(c => cref(c, 1)).join("")}${sc.length > 8 ? `<span class="dim">외 ${sc.length - 8}개</span>` : ""}</p></div>` : ""}
  <div class="mfoot"><span class="grow dim">${byline(d)}${d.was ? ` · <button class="link" data-do="mback" data-v="${d.id}">고친 것 되돌리기</button>` : ""}</span>${tail}<button class="ad" data-do="medit" data-v="${d.id}">고치기</button><button class="ad" data-do="mdel" data-v="${d.id}">지우기</button></div>`;
}
function docForm(d) {
  const e = S.md[d.id], area = (k, label, v) => `<label class="mf"><h4>${label}</h4><textarea class="field slim" id="mf-${d.id}-${k}" data-md="${d.id}/${k}" rows="1">${esc(v)}</textarea></label>`;
  return `${area("name", "이름", e.name)}${area("desc", "한 줄 설명", e.desc)}${e.f.map((v, i) => area(i, FIELDS[d.kind][i], v)).join("")}
  ${e.clash ? `<div class="clash" role="alert"><p>고치는 동안 Claude가 이 글을 바꿨어요. 아직 저장하지 않았어요.</p><div class="now">${e.clash.map(([k, v]) => `<h4>지금 ${k}</h4><p>${text(v, 1)}</p>`).join("")}</div></div>` : ""}
  <div class="acts"><button class="ad" data-do="mno" data-v="${d.id}">그만두기</button><button class="big" data-do="msave" data-v="${d.id}">${e.clash ? "내 글로 저장" : "저장"}</button></div>`;
}
const joined = v => [v.me, v.ai].filter(Boolean).join("\n");
function mrow(d, it) {
  const open = S.mo.has(d.id) || S.md[d.id];
  return `<div class="mrow ${open ? "open" : ""} ${it?.off ? "off" : ""}"><div class="mh"><button class="grow" data-do="mopen" data-v="${d.id}" aria-expanded="${!!open}"><span class="ch">${ic("fold", 14)}</span><b>${esc(d.name)}</b><span class="cut dim">${esc(d.desc)}</span></button>${it ? `<small class="dim">${it.off ? "되돌렸어요" : it.how}</small><button class="ad" data-do="nback" data-v="${it.key}">${it.off ? "다시 적기" : "되돌리기"}</button>` : ""}</div>${open ? `<div class="mb">${docBody(d)}</div>` : ""}</div>`;
}

/* 소개하는 글: 읽는 것이 먼저다. 고치면 ## 줄이 제목이다 */
const wikiText = w => (w?.parts || []).map(x => (x.h ? `## ${x.h}\n` : "") + joined(x)).join("\n\n");
function wiki(p) {
  const w = wikis[p], n = streamers.find(s => s.id === p).name;
  if (S.wk?.p === p) return `<section class="wiki"><textarea class="field" id="wk" aria-label="${esc(n)}를 소개하는 글">${esc(S.wk.t)}</textarea><p class="lead">줄 앞에 ##을 붙이면 제목이 돼요. [[이름]]은 누르면 뜨는 말이 돼요.</p><div class="acts"><button class="ad" data-do="wno">그만두기</button><button class="big" data-do="wsave">저장</button></div></section>`;
  if (!w?.parts.length) return `<section class="wiki"><p class="lead">${esc(jo(n, "이", "가"))} 어떤 사람인지 적힌 글이 아직 없어요. 위키 글을 붙여 넣으면 Claude가 정리해요.</p></section>`;
  const me = w.parts.some(x => x.me);
  return `<section class="wiki">${w.parts.map(x => `${x.h ? `<h3>${esc(x.h)}</h3>` : ""}${x.me ? `<p>${text(x.me, 1)}</p>` : ""}${x.ai ? (x.me ? `<div class="plus"><small>Claude가 덧붙였어요</small><p>${text(x.ai, 1)}</p></div>` : `<p>${text(x.ai, 1)}</p>`) : ""}`).join("")}
  <div class="mfoot"><span class="grow dim">${me ? (w.parts.some(x => x.ai) ? "나와 Claude가 적었어요" : "내가 적었어요") : "Claude가 적었어요"} · ${w.when}</span><button class="ad" data-do="wedit" data-v="${p}">고치기</button></div></section>`;
}

/* 설정 */
const unseen = () => news.filter(n => !n.seen);
const newsTitle = n => `${n.who === "me" ? "editor memory" + "에" : streamers.find(s => s.id === n.who).name + "에 대해"} 새로 ${n.items.length}개`;
const newsSum = l => l.length > 1 ? `${l.map(n => n.who === "me" ? "editor memory" : streamers.find(s => s.id === n.who).name).reduce((a, b) => `${jo(a, "과", "와")} ${b}`)}에 대해 새로 ${l.reduce((k, n) => k + n.items.length, 0)}개` : newsTitle(l[0]);
function memo(at) {
  const wrap = x => `<div id="main"><article class="doc memo">${x}</article></div>`, p = at.a;
  if (!p) {
    const row = (href, icon, name, sub, n) => `<a class="mgo" href="#${href}">${ic(icon)}<span class="grow"><b>${name}</b><small>${sub}</small></span><span class="dim">${n}</span>${ic("fold", 14)}</a>`;
    return wrap(`<h1>설정</h1><h2>memory</h2><p class="lead">Claude가 scene을 찾을 때 읽는 것이에요.</p>${row("memo-me", "pen", "editor memory", "내 취향. 모든 streamer에 같이 써요", `${alive("me").length}개`)}${row("memo-new", "ai", "새로 적은 것", unseen().length ? newsSum(unseen()) : "다 봤어요", unseen().length ? `<i class="dotn"></i>` : "")}
    <h2>streamer</h2>${streamers.map(s => row(`memo-${s.id}`, "user", s.name, s.on, `${alive(s.id).length}개`)).join("")}`);
  }
  if (p === "new") return wrap(`<h1>새로 적은 것</h1>${news.map((n, i) => `<section class="nw"><h2>${newsTitle(n)}<small>${n.src ? `<a class="link" href="#s-${n.src}">${esc(src(n.src).name)}</a>` : ""}${n.why} · ${n.when}</small></h2>${n.items.map((it, j) => { it.key = `${i}/${j}`; return mrow(it.d, it); }).join("")}</section>`).join("")}`);
  const all = alive(p), q = (S.mq || "").trim(), just = S.just.filter(id => all.some(d => d.id === id)), hit = d => !q || (d.name + d.desc + d.f.map(joined).join()).includes(q), gone = docs.filter(d => d.place === p && d.gone), st = streamers.find(s => s.id === p);
  const groups = Object.keys(FIELDS).map(k => [k, all.filter(d => d.kind === k && !just.includes(d.id) && hit(d))]).filter(([, l]) => l.length);
  return wrap(`<h1>${p === "me" ? "editor memory" : `${esc(st.name)}<small>${st.on}</small>`}</h1>
  ${p === "me" ? `<p class="lead">내가 무엇을 쓰고 무엇을 빼는지예요. 모든 streamer에 같이 써요.</p>` : wiki(p)}
  <div class="mw"><textarea class="field" id="mw" rows="2" aria-label="아는 것 적기" placeholder="${p === "me" ? "예: 먹방은 웬만하면 빼 줘, 소리가 커서" : `${esc(st.name)}에 대해 아는 것을 편하게 적어요. 위키 글을 통째로 붙여 넣어도 돼요`}">${esc(S.mw[p] || "")}</textarea><div class="acts"><button class="big" data-do="mwrite" data-v="${p}">적기</button></div></div>
  ${S.wait.filter(w => w.place === p).map(w => `<div class="wt"><p class="${isLong(w.text) ? "clip3" : ""}">${esc(w.text)}</p>${w.stuck ? `<div class="mfoot"><span class="grow dim">적어 뒀어요. 지금은 Claude Code를 쓸 수 없어서, 될 때 ${isLong(w.text) ? "나눠 담아요" : "칸을 채워요"}.</span><button class="ad" data-do="mretry" data-v="${w.id}">다시 해 보기</button><button class="ad" data-do="mdrop" data-v="${w.id}">지우기</button></div>` : `<div class="run" role="status"><span>${isLong(w.text) ? "나눠 담는 중" : "칸을 채우는 중"}</span><i style="--w:${w.w}%"></i></div>`}</div>`).join("")}
  ${just.map(id => mrow(byId(id))).join("")}
  ${all.length > 8 ? `<label class="find mq">${ic("find")}<input id="mq" type="search" placeholder="검색" aria-label="memory 검색" value="${esc(S.mq || "")}"></label>` : ""}
  ${groups.map(([k, l]) => `<h2>${k}<small>${l.length}</small></h2>${l.map(d => mrow(d)).join("")}`).join("") || (q ? `<p class="lead">없어요</p>` : all.length ? "" : `<p class="lead">아직 아는 것이 없어요.</p>`)}
  ${p === "me" ? `<div class="sw"><span class="grow">닫은 candidate를 보고 저절로 배우기<small>used와 dropped, comment를 보고 적어요. 적으면 알려요. Claude 사용량이 들어요.</small></span><button role="switch" aria-checked="${S.learn}" aria-label="저절로 배우기" data-do="learn"><i></i></button></div>` : ""}
  ${gone.length ? `<details ontoggle="S.goneOpen=this.open" ${S.goneOpen ? "open" : ""}><summary>지운 것 ${gone.length}</summary><p class="lead">Claude가 저절로 다시 적지 않아요.</p>${gone.map(d => `<div class="mh gn"><b>${esc(d.name)}</b><span class="cut dim grow">${esc(d.desc)}</span><button class="ad" data-do="mlive" data-v="${d.id}">되돌리기</button></div>`).join("")}</details>` : ""}`);
}

/* 작은 창 */
function memoCard() {
  const m = S.memo; if (!m) return ""; const l = lookup(m.name), d = l[m.i] || l[0]; if (!d) return "";
  return `<div id="memo" role="dialog" aria-label="${esc(d.name)}" tabindex="-1" style="left:${m.x}px;top:${m.y}px"><div class="mch"><b>${esc(d.name)}</b><small>${d.kind}</small><span class="grow"></span><button class="ic" data-do="mclose" aria-label="닫기" title="닫기">${ic("x")}</button></div>
  <div class="mpl">${l.length > 1 ? l.map((x, i) => `<button class="${x === d ? "on" : ""}" aria-pressed="${x === d}" data-do="mplace" data-v="${i}">${placeName(x.place)}</button>`).join("") : `<span>${placeName(d.place)}</span>`}</div>
  <div class="mcb">${docBody(d, d.place[0] === "s" ? "" : `<a class="ad" href="#memo-${d.place}" data-do="mall" data-v="${d.id}">다 보기</a>`)}</div></div>`;
}
function fitMemo() {
  document.querySelectorAll(".slim").forEach(fit); const e = $("#memo"); if (!e) return; const m = S.memo, w = app.clientWidth, h = app.clientHeight;
  e.style.left = Math.max(8, Math.min(m.x, w - e.offsetWidth - 8)) + "px"; const under = h - m.y - 8, over = m.top - 12, up = e.offsetHeight > under && over > under;
  e.style.maxHeight = Math.min(480, Math.max(200, up ? over : under)) + "px"; e.style.top = Math.max(8, up ? m.top - 4 - e.offsetHeight : Math.min(m.y, h - e.offsetHeight - 8)) + "px";
}
const shutMemo = back => { const n = S.memo?.name; S.memo = null; $("#memo")?.remove(); if (back) document.querySelector(`[data-do=memo][data-v="${n}"]`)?.focus(); };

/* 흐름 탭 */
const flowEnd = (l, i, end) => l[i + 1] ? sec(l[i + 1][0]) : end;
function flow(s) {
  if (s.finding) return `<div class="fl0">아직 찾는 중이에요. 다 찾으면 흐름이 나와요.</div>`;
  const l = flows[s.n]; if (!l) return `<div class="fl0">이 source에는 흐름이 없어요.</div>`;
  const t = S.ft?.s === s.n ? S.ft.at : -1, inn = (a, b) => t >= a && t < b;
  const row = (at, x, kid, on, open, k) => `<div class="fl ${kid ? "kid" : ""} ${on ? "on" : ""}">${open === null ? `<span class="fold"></span>` : `<button class="fold" data-do="ffold" data-v="${k}" aria-expanded="${open}" aria-label="안의 것 펴고 접기">${ic("fold", 14)}</button>`}<button class="grow" data-do="fplay" data-v="${s.n}/${sec(at)}"><span>${at}</span><span>${esc(x)}</span></button></div>`;
  const mem = alive(`s${s.n}`);
  return `<div class="flow">${l.map(([at, x, kids], i) => { const k = `${s.n}/${i}`, end = flowEnd(l, i, s.length), open = S.fo.has(k), here = inn(sec(at), end), sub = kids.map(([a, y], j) => [a, y, here && inn(sec(a), flowEnd(kids, j, end))]);
    return row(at, x, 0, here && !(open && sub.some(z => z[2])), kids.length ? open : null, k) + (open ? sub.map(([a, y, on]) => row(a, y, 1, on, null)).join("") : ""); }).join("")}
  <h2>source memory</h2><p class="lead">이 방송에서만 이어지는 것이에요.</p>${mem.map(d => `<div class="mrow"><div class="mh"><button class="grow" data-do="memo" data-v="${esc(d.name)}" data-place="${d.place}"><b>${esc(d.name)}</b><span class="cut dim">${esc(d.desc)}</span></button></div></div>`).join("") || `<p class="lead">없어요</p>`}</div>`;
}
function flowSide(s) {
  const t = S.ft?.s === s.n ? S.ft.at : 0, on = S.ft?.s === s.n && S.ft.on, c = s.cands.find(c => t >= c.start && t <= c.end), lines = s.cands.flatMap(c => c.say), cur = lines.filter(l => l[0] <= t).length - 1;
  return `<div class="screen"><button data-do="fplay" data-v="${s.n}" aria-label="${on ? "멈추기" : "재생"}">${playIcon(on)}</button></div><div class="spot"><span style="left:${t / s.length * 100}%"></span></div><div class="times"><b>${hms(t)}</b><span>${hms(s.length)}</span></div>${c ? `<a class="cgo" href="#c-${c.s}-${c.n}"><span>${dot(st(c))}#${key(c)}</span><b>${esc(c.title)}</b>${ic("fold", 14)}</a>` : `<div class="cgo" style="visibility:hidden"></div>`}<div class="cues">${lines.map(([a, x], i) => `<button class="cu ${i === cur ? "on" : ""}" data-do="fplay" data-v="${s.n}/${a}"><span>${hms(a)}</span><span>${esc(x)}</span></button>`).join("")}</div>`;
}

/* source 넣기 */
const LINKS = { first: "https://chzzk.naver.com/video/1000001", known: "https://vod.sooplive.co.kr/player/1000002", tube: "https://www.youtube.com/watch?v=example" };
function looked(link) {
  if (!link.trim()) return null; if (/chzzk\.naver\.com\/video\/\d/.test(link)) return { name: "분식집 첫 출근", who: "단무지", on: "치지직", length: "4:12:30" }; if (/sooplive\.\S+\/player\/\d/.test(link)) return { name: "떡볶이 받으러 가는 길", who: "콩자반", on: "숲", length: "3:05:10" };
  return { err: /^https?:\/\/\S+\.\S+/.test(link) ? "치지직과 숲의 다시보기 링크만 넣을 수 있어요. 다른 곳에서는 chat과 후원을 가져올 수 없어요." : "방송 링크가 아니에요. 주소를 통째로 붙여 넣어 주세요." };
}
function adding() {
  const a = S.add, x = looked(a.link), was = x && !x.err ? elsewhere(x.who)[0] : null, st = x && streamers.find(s => s.name === x.who), n = st ? alive(st.id).length : 0;
  return `<div id="main"><article class="doc memo"><h1>source 넣기</h1><input class="field" id="link" value="${esc(a.link)}" placeholder="치지직이나 숲의 다시보기 링크" aria-label="방송 링크">${x?.err ? `<p class="bad" role="alert">${x.err}</p>` : ""}
  ${x && !x.err ? `<div class="got"><div class="screen"></div><div><b>${esc(x.name)}</b><div class="dim">${esc(x.who)} · ${x.on} · ${x.length}</div></div></div>
  <div class="tellw"><label for="tellw">${esc(x.who)}에 대해 알려 줄 것 <span>비워도 돼요</span></label><textarea class="field" id="tellw" rows="3" placeholder="아는 것을 편하게 적거나, 위키 글을 통째로 붙여 넣어요">${esc(a.say)}</textarea><p class="dim">${n ? `Claude가 이미 ${n}개를 알아요. <a class="link" href="#memo-${st.id}">보기</a>` : was ? `${streamers.find(s => s.id === was.place).name}의 방송에서 본 적이 있어요. 그때 안 것도 알고 찾기 시작해요. <button class="link" data-do="mall" data-v="${was.id}">보기</button>` : "처음 보는 streamer예요. 위키 글을 붙여 넣으면 옛날 일까지 알고 찾기 시작해요."}</p></div>
  <div class="gof"><span class="dim grow">방송 하나에 Claude 사용량이 13~28달러어치쯤 들어요. 구독이면 한도에서 빠져요.</span><button class="big" data-do="find">찾기</button></div>` : ""}</article></div>`;
}

/* 알림. 하나짜리는 8초, 묶은 것은 닫거나 볼 때까지 */
const noteBox = () => `<div id="notes" role="status">${S.notes.map(n => `<div class="note"><span>${n.text}</span><button data-do="nsee" data-v="${n.id}">보기</button>${n.one ? `<button data-do="nundo" data-v="${n.id}">되돌리기</button>` : ""}<button class="nx" data-do="nshut" data-v="${n.id}" aria-label="닫기" title="닫기">${ic("x")}</button></div>`).join("")}</div>`;
function notify(n) { S.notes = S.notes.filter(x => x.id !== n.id).concat(n); if (n.one) { const go = () => setTimeout(() => { if (!S.notes.includes(n)) return; if ($("#notes:hover, #notes:focus-within")) return go(); S.notes = S.notes.filter(x => x !== n); $("#notes").outerHTML = noteBox(); }, 8000); go(); } }
const bundle = () => { const l = news.filter(n => n.src === 2); l.forEach(n => n.seen = false); notify({ id: "n1", text: `${newsSum(l)}를 알았어요` }); };

/* 긴 글을 나눠 담는 시늉. 준비해 둔 글이 아니면 제목 줄로 자르고 따옴표 안의 말을 줍는다 */
const isLong = t => t.length > 200;
function cut(t) {
  const parts = [part("", "")], docs = [], clean = t.replace(/\[편집\]|\[\d+\]/g, "").split("\n").map(x => x.trim()).filter(Boolean); if (clean[0].length < 30 && !/[.다요]$/.test(clean[0])) clean.shift();
  for (const l of clean) { const h = l.match(/^(?:(?:\d+\.)+\s*|#+\s*|=+\s*)(.{1,40}?)\s*=*$/); if (h) parts.push(part(h[1], "")); else { const x = parts.at(-1); if (x.ai.length < 300) x.ai += (x.ai ? " " : "") + l; } }
  for (const x of parts) if (x.ai.length > 400) x.ai = x.ai.slice(0, 400).replace(/[^.]*$/, "") || x.ai.slice(0, 400); const l = parts.filter(x => x.ai); if (l[0]?.h && /개요|소개/.test(l[0].h)) l[0].h = "";
  for (const m of t.matchAll(/['"‘“]([^'"’”\n]{2,12})['"’”]/g)) if (docs.length < 4 && !docs.some(d => d[1] === m[1])) { const s = t.slice(0, m.index).split(/[.\n]/).pop().trim() + t.slice(m.index).split(/[.\n]/)[0]; docs.push(["term", m[1], s, [s, "", "", ""]]); }
  for (const [, n] of docs) { const x = l.find(x => x.ai.includes(n)); if (x) x.ai = x.ai.replace(new RegExp(`['"‘“]${n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}['"’”]`), `[[${n}]]`); }
  return { parts: l.slice(0, 6), docs };
}
function split(w) {
  const { parts, docs: l } = w.text.trim() === SAMPLE.text ? SAMPLE : cut(w.text), old = wikis[w.place], p = w.place, name = streamers.find(s => s.id === p).name;
  wikis[p] = { when: "방금", rev: 0, parts: [...(old?.parts || []), ...structuredClone(parts)] };
  const made = l.filter(([, n]) => !byName(p, n) || byName(p, n).gone).map(([k, n, d, v]) => doc(p, k, n, d, v, null, "방금")); S.just.unshift(...made.map(d => d.id));
  const said = made.length ? `소개하는 글과 작은 memory ${made.length}개로 나눠 담았어요` : "소개하는 글에 담았어요";
  if (here().k === "memo" && here().a === p) { $("#main").scrollTop = 0; tell(said, undoable(() => { wikis[p] = old; made.forEach(d => docs.splice(docs.indexOf(d), 1)); })); }
  else notify({ id: `w${p}`, to: `memo/${p}`, text: `붙여 넣은 글을 보고 ${jo(name, "을", "를")} 소개하는 글을 적었어요` });
}

/* 적은 글을 칸에 나눠 담는 시늉 */
function fillDoc(t, place) {
  const old = alive(place).filter(d => t.startsWith(d.name))[0];
  const parts = t.split(/(?<=인데|는데|고|서|지만),?\s+|[.,\n]\s*/).filter(Boolean), kind = old?.kind || (place === "me" ? "criteria" : streamers.some(s => t.startsWith(s.name)) || /친구|동생|언니|누나|손님|매니저|엄마|아빠|사촌|이웃/.test(t) ? "person" : /내기|빚|아직|약속/.test(t) ? "thread" : "term");
  const first = t.split(/\s/)[0].replace(/["']/g, ""), name = old?.name || (place === "me" ? parts[0].slice(0, 24) : first.replace(/(이란|란|은|는|이|가)$/, "") || first), body = (kind === "criteria" ? parts[0] : parts[0].slice(parts[0].indexOf(name) + name.length).replace(/^(이란|란|은|는|이|가)?\s*/, "") || parts[0]).replace(/(이고|인데|인데요)$/, ""), at = kind === "person" && !streamers.some(s => s.name === name) ? 1 : 0, more = parts.slice(1).join(", ");
  if (old) { change(old, d => { const i = kind === "person" ? 2 : at, v = d.f[i]; v.me = [v.me, t.slice(name.length).replace(/^(은|는|이|가)?\s*/, "")].filter(Boolean).join("\n"); }); return old; }
  const vals = FIELDS[kind].map(() => ""); vals[at] = [body]; if (more) vals[kind === "person" ? 2 : kind === "term" ? 2 : 1] = [more]; return doc(place, kind, name, t.slice(0, 60), vals, null, "방금");
}
function change(d, f) { const was = shot(d); f(d); d.when = "방금"; d.rev++; d.was = was; return undoable(() => putBack(d)); }
function putBack(d) { if (!d.was) return; Object.assign(d, d.was); d.was = null; d.rev++; }
function startFill(w) { w.stuck = S.nocc; w.w = 10; if (w.stuck) return; const go = setInterval(() => { w.w += 30; if (w.w > 100) { clearInterval(go); S.wait = S.wait.filter(x => x !== w); if (w.place !== "me" && isLong(w.text)) split(w); else { const d = fillDoc(w.text, w.place); S.just.unshift(d.id); S.mo.add(d.id); } } render(); }, 500); }
const write1 = (place, t) => { const w = { id: ++nid, place, text: t }; S.wait.unshift(w); startFill(w); };

const memAct = {
  mopen(v) { S.mo.has(v) ? S.mo.delete(v) : S.mo.add(v); },
  medit(v) { const d = byId(v); S.md[v] = { rev: d.rev, name: d.name, desc: d.desc, f: d.f.map(joined) }; setTimeout(() => $(`#mf-${v}-desc`)?.focus()); }, mno(v) { delete S.md[v]; },
  msave(v) { const d = byId(v), e = S.md[v]; if (e.rev !== d.rev) { e.rev = d.rev; e.clash = d.f.map((x, i) => [FIELDS[d.kind][i], joined(x), e.f[i]]).filter(([, a, b]) => a !== b).map(([k, a]) => [k, a]); return; }
    const old = d.name; delete S.md[v]; const u = change(d, d => { d.name = e.name.trim() || d.name; d.desc = e.desc.trim(); d.f = d.f.map((x, i) => joined(x) === e.f[i].trim() ? x : { me: e.f[i].trim() === "모름" ? "" : e.f[i].trim(), ai: "" }); }); if (old !== d.name && S.memo) S.memo.name = d.name; tell("고쳤어요", u); },
  mapart(v) { const d = byId(v); d.apart = true; tell("이제 다른 사람으로 봐요", undoable(() => d.apart = false)); },
  mdel(v) { const d = byId(v); d.gone = true; S.memo = null; S.mo.delete(v); tell(`${jo(d.name, "을", "를")} 지웠어요`, undoable(() => d.gone = false)); }, mlive(v) { byId(v).gone = false; tell("되돌렸어요"); }, mback(v) { putBack(byId(v)); tell("되돌렸어요"); },
  mwrite(v) { const t = $("#mw").value.trim(); if (!t) return 1; S.mw[v] = ""; $("#mw").value = ""; write1(v, t); }, mretry(v) { startFill(S.wait.find(w => w.id == v)); if (S.nocc) tell("아직 Claude Code를 쓸 수 없어요"); }, mdrop(v) { S.wait = S.wait.filter(w => w.id != v); },
  learn() { S.learn = !S.learn; },
  memo(v, el) { if (!el.closest("#memo")) { const a = app.getBoundingClientRect(), r = el.getBoundingClientRect(); S.memo = { x: r.left - a.left, y: r.bottom - a.top + 4, top: r.top - a.top }; } Object.assign(S.memo, { name: v, i: Math.max(0, lookup(v).findIndex(d => d.place === el.dataset.place)) }); setTimeout(() => $("#memo")?.focus({ preventScroll: true })); },
  mclose() { shutMemo(1); return 1; }, mplace(v) { S.memo.i = +v; }, mall(v) { S.mo.add(v); S.memo = null; go(`memo/${byId(v).place}`); setTimeout(() => document.querySelector(`[data-do=mopen][data-v="${v}"]`)?.scrollIntoView({ block: "center" }), 60); },
  wedit(v) { S.wk = { p: v, t: wikiText(wikis[v]) }; }, wno() { S.wk = null; },
  wsave() { const { p, t } = S.wk, old = wikis[p], l = t.split(/\n(?=## )/).map(x => { const h = x.match(/^## (.*)/), b = x.replace(/^## .*/, "").trim(); return { h: h ? h[1].trim() : "", b }; }).filter(x => x.h || x.b);
    wikis[p] = { ...old, when: "방금", parts: l.map(x => old.parts.find(y => y.h === x.h && joined(y) === x.b) || part(x.h, "", x.b)) }; S.wk = null; tell("고쳤어요", undoable(() => wikis[p] = old)); },
  ffold(v) { S.fo.has(v) ? S.fo.delete(v) : S.fo.add(v); },
  fplay(v) { const [s, at] = v.split("/").map(Number); clearInterval(S.timer); S.play = null; const same = S.ft?.s === s; S.ft = { s, at: at ?? (same ? S.ft.at : 0), on: at !== undefined || !(same && S.ft.on) }; S.seek = 1; if (S.ft.on) S.timer = setInterval(() => { S.ft.at++; render(); }, 1000); },
  find() { const x = looked(S.add.link), t = S.add.say.trim(); let s = streamers.find(s => s.name === x.who); if (!s) { const was = elsewhere(x.who)[0]; streamers.push(s = { id: String(streamers.length + 1), name: x.who, on: x.on });
      if (was) setTimeout(() => { const made = AFTER.filter(a => !byName(s.id, a[1])).map(a => doc(s.id, ...a, null, "방금")); S.just.unshift(...made.map(d => d.id)); notify({ id: `c${s.id}`, to: `memo/${s.id}`, text: `${streamers.find(x => x.id === was.place).name}의 방송에서 안 것 ${made.length}개를 ${x.who}의 memory에도 적었어요` }); render(); }, 1200); } if (t) write1(s.id, isLong(t) || t.startsWith(x.who) ? t : `${jo(x.who, "은", "는")} ${t}`); const n = sources.length + 1; sources.push({ n, who: x.who, name: x.name, length: sec(x.length), finding: "영상 받기", notes: [], cands: [] }); S.add = { link: "", say: "" }; go(`s/${n}`); },
  nsee(v) { const n = S.notes.find(n => n.id === v); S.notes = S.notes.filter(x => x !== n); if (n.to) go(n.to); else if (n.one) { S.mo.add(n.one); go("memo/me"); } else go("memo/new"); }, nshut(v) { S.notes = S.notes.filter(n => n.id !== v); }, nundo(v) { const n = S.notes.find(n => n.id === v); byId(n.one).gone = true; S.notes = S.notes.filter(x => x !== n); tell("되돌렸어요"); },
  nback(v) { const [i, j] = v.split("/"), it = news[i].items[j], d = it.d; if (!it.off) { it.kept = shot(d); it.was ? Object.assign(d, structuredClone(it.was)) : d.gone = true; } else { d.gone = false; Object.assign(d, it.kept); } d.rev++; it.off = !it.off; },
  /* 시안에서만 */
  dbundle() { bundle(); }, done() { const d = byName("me", "먹방은 짧게 쓴다") || doc("me", "criteria", "먹방은 짧게 쓴다", "먹는 것만 나오면 뺀다", ["먹는 모습만 이어지면 뺀다.", "말이 없으면 세 번 다 dropped로 닫았다.", "#3.3"], 3, "방금"); d.gone = false; notify({ id: "one", one: d.id, text: `취향을 하나 적었어요: ${d.name}` }); },
  dclash() { const d = byName("1", "콩자반"); d.gone = false; S.mo.add(d.id); memAct.medit(d.id); if (!d.f[2].ai.includes("튀김")) d.f[2].ai += " 이제 튀김까지 달라고 한다."; d.rev++; go("memo/1"); setTimeout(() => $(`#mf-${d.id}-2`)?.scrollIntoView({ block: "center" }), 80); },
  dlater() { const i = streamers.findIndex(s => s.name === "단무지"); if (i >= 0) { docs.filter(d => d.place === streamers[i].id).forEach(d => docs.splice(docs.indexOf(d), 1)); delete wikis[streamers[i].id]; streamers.splice(i, 1); for (let j = sources.length; j--;) if (sources[j].who === "단무지") sources.splice(j, 1); }
    if (!byName("1", "단무지")) BEFORE.forEach(a => doc("1", ...a)); S.add = { link: LINKS.first, say: "" }; go("add"); },
  dlink(v) { S.add.link = LINKS[v]; go("add"); }, dwiki() { S.add = { link: LINKS.first, say: SAMPLE.text }; go("add"); }, dcc() { S.nocc = !S.nocc; },
};
