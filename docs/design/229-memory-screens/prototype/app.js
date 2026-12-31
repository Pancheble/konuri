// 눌러 보는 시안. 제품에 옮겨 쓰는 코드가 아니다. 채팅은 정해 둔 말만 알아듣는다.
const $ = (q, el = document) => el.querySelector(q), app = $("#app");
const esc = s => String(s).replace(/[&<>"']/g, c => `&#${c.charCodeAt()};`);
// 아이콘: Lucide 1.97.0, ISC License, Copyright (c) 2026 Lucide Icons and Contributors. 전문은 lucide-license.txt
const P = {
  fold: `<path d="m9 18 6-6-6-6"/>`,
  down: `<path d="m6 9 6 6 6-6"/>`,
  side: `<rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/>`,
  chat: `<path d="M22 17a2 2 0 0 1-2 2H6.828a2 2 0 0 0-1.414.586l-2.202 2.202A.71.71 0 0 1 2 21.286V5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2z"/>`,
  plus: `<path d="M5 12h14"/><path d="M12 5v14"/>`,
  x: `<path d="M18 6 6 18"/><path d="m6 6 12 12"/>`,
  up: `<path d="m5 12 7-7 7 7"/><path d="M12 19V5"/>`,
  prev: `<path d="m15 18-6-6 6-6"/>`,
  page: `<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>`,
  film: `<path d="m16 13 5.223 3.482a.5.5 0 0 0 .777-.416V7.87a.5.5 0 0 0-.752-.432L16 10.5"/><rect x="2" y="6" width="14" height="12" rx="2"/>`,
  folder: `<path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z"/>`,
  find: `<path d="m21 21-4.34-4.34"/><circle cx="11" cy="11" r="8"/>`,
  more: `<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>`,
  pen: `<path d="M21.174 6.812a1 1 0 0 0-3.986-3.987L3.842 16.174a2 2 0 0 0-.5.83l-1.321 4.352a.5.5 0 0 0 .623.622l4.353-1.32a2 2 0 0 0 .83-.497z"/><path d="m15 5 4 4"/>`,
  cut: `<circle cx="6" cy="6" r="3"/><path d="M8.12 8.12 12 12"/><path d="M20 4 8.12 15.88"/><circle cx="6" cy="18" r="3"/><path d="M14.8 14.8 20 20"/>`,
  ai: `<path d="M11.017 2.814a1 1 0 0 1 1.966 0l1.051 5.558a2 2 0 0 0 1.594 1.594l5.558 1.051a1 1 0 0 1 0 1.966l-5.558 1.051a2 2 0 0 0-1.594 1.594l-1.051 5.558a1 1 0 0 1-1.966 0l-1.051-5.558a2 2 0 0 0-1.594-1.594l-5.558-1.051a1 1 0 0 1 0-1.966l5.558-1.051a2 2 0 0 0 1.594-1.594z"/><path d="M20 2v4"/><path d="M22 4h-4"/><circle cx="4" cy="20" r="2"/>`,
  gear: `<path d="M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915"/><circle cx="12" cy="12" r="3"/>`,
  user: `<path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/>`,
  check: `<path d="M20 6 9 17l-5-5"/>`,
  play: `<path d="M5 5a2 2 0 0 1 3.008-1.728l11.997 6.998a2 2 0 0 1 .003 3.458l-12 7A2 2 0 0 1 5 19z"/>`,
  pause: `<rect x="14" y="3" width="5" height="18" rx="1"/><rect x="5" y="3" width="5" height="18" rx="1"/>`,
};
/* 칸은 16(화살표 14, 채팅 단추 24). 그림마다 칸을 채우는 정도가 달라 눈에 보이는 크기를 맞춘다 */
const FIT = { page: "-1 -1 26 26", folder: "-1 -1.5 26 26", film: "1 1 22 22", x: "2 2 20 20" };
const ic = (n, z = 16) => `<svg width="${z}" height="${z}" viewBox="${FIT[n] || "0 0 24 24"}" aria-hidden="true">${P[n]}</svg>`;
const playIcon = on => `<svg class="solid" width="20" height="20" viewBox="0 0 24 24" aria-hidden="true">${P[on ? "pause" : "play"]}</svg>`;
const ST = { open: ["open", `<circle cx="12" cy="12" r="1"/><circle cx="12" cy="12" r="10"/>`], used: ["used", `<circle cx="12" cy="12" r="10"/><path d="m16 9-5.5 5.5L8 12"/>`], dropped: ["dropped", `<circle cx="12" cy="12" r="10"/><path d="m15 9-6 6"/><path d="m9 9 6 6"/>`] };
const st = c => c.used === null ? "open" : c.used ? "used" : "dropped";
const dot = (s, z = 16) => `<svg class="st ${s}" width="${z}" height="${z}" viewBox="0 0 24 24" role="img" aria-label="${ST[s][0]}">${ST[s][1]}</svg>`;

const S = { side: innerWidth > 900, chat: false, phone: false, tab: {}, open: new Set(["", "/candidates"]), hover: null, play: null, at: 0, edit: null, menu: null, conv: {}, filters: { 2: [] }, clip: null, cmEdit: null,
  memo: null, md: {}, mo: new Set(), mw: {}, wait: [], just: [], fo: new Set(["2/0"]), ft: null, notes: [], add: { link: "", say: "" }, learn: true };
let nid = 0;
const src = n => sources[n - 1], cand = (s, n) => src(s)?.cands[n - 1], pg = id => pages.find(p => p.id === id);
const key = c => `${c.s}.${c.n}`, byKey = k => cand(...k.split(".").map(Number));
const shut = s => s.cands.filter(c => c.used !== null).length;
const last = v => { try { return v ? localStorage.konuriLast229 = v : localStorage.konuriLast229; } catch {} };
const here = () => { const [k, a, b] = (location.hash.slice(1) || last() || "s-2").split("-"); return k === "memo" ? { k, a } : k === "add" ? { k } : k === "c" && cand(+a, +b) ? { k, s: +a, c: cand(+a, +b) } : k === "p" && pg(a) ? { k, p: pg(a) } : { k: "s", s: src(+a) ? +a : 2 }; };
const go = h => { location.hash = h.replace(/\//g, "-"); };

/* 글: number와 `코드`, **굵게** */
const sref = s => `<a class="ref" href="#s-${s.n}"><b>#${s.n}</b> ${esc(s.name)} <small>${s.finding ? s.finding : `${s.cands.length}개 중 ${shut(s)}개 closed`}</small></a>`;
const cref = (c, short) => `<a class="ref" href="#c-${c.s}-${c.n}" title="${esc(c.title)}">${dot(st(c))} <b>#${key(c)}</b>${short ? "" : ` ${esc(c.title)}`}</a>`;
const text = (md, short) => md.split(/(`[^`]*`)/).map(t => t[0] === "`" && t.length > 1 ? `<code>${esc(t.slice(1, -1))}</code>` : esc(t).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/\[\[(.+?)\]\]([가-힣]*[.,]?)/g, (_, n, tail) => tail ? `<span class="nb">${memName(n)}${tail}</span>` : memName(n)).replace(/(^|[^\w&#])#(\d+)(?:\.(\d+))?/g, (all, pre, a, b) => { const x = b ? cand(+a, +b) : src(+a); return x ? pre + (b ? cref(x, short) : sref(x)) : all; })).join("");

/* 왼쪽 목록 */
const more3 = (v, name) => `<button class="ic" data-do="itemmenu" data-v="${v}" aria-label="${esc(name)} 메뉴" title="더 보기">${ic("more")}</button>`;
const ord = l => [...l].sort((a, b) => (a.o ?? 1e9) - (b.o ?? 1e9));
const kids = p => ord(pages.filter(x => x.up === p.id));
const nameBox = (v, icon, name) => `<span class="nm">${ic(icon)}<input id="fname" value="${esc(name)}" aria-label="이름" data-v="${v}"></span>`;
const frow = (f, rows, q) => `<div class="si fo" ${q ? "" : `draggable="true" data-drag="f/${f.id}"`}>${S.name === `f/${f.id}` ? nameBox(`f/${f.id}`, "folder", f.name) : `<button class="grow" data-do="folder" data-v="${f.id}" aria-expanded="${f.open}">${ic("folder")}<span class="cut">${esc(f.name)}</span><span class="ch">${ic("fold", 14)}</span></button>${more3(`f/${f.id}`, f.name)}`}</div>${f.open ? rows.join("") || `<p class="none" data-in="${f.id}">비어 있어요. 끌어다 놓으면 들어가요</p>` : ""}`;
function lists(at) {
  const q = (S.q || "").trim().toLowerCase(), hit = t => t.toLowerCase().includes(q), grab = v => q ? "" : `draggable="true" data-drag="${v}"`;
  const item = (v, href, icon, name, on, extra, d, fold) => `<div class="si ${on ? "on" : ""}" style="padding-left:${Math.min(d, 4) * 24}px" ${grab(v)}>${S.name === v ? nameBox(v, icon, name) : `<a class="${fold ? "fit" : ""}" href="${href}" draggable="false" ${on ? `aria-current="page"` : ""}>${ic(icon)}<span class="cut ${fold ? "" : "grow"}">${esc(name || "제목 없음")}</span>${extra}</a>${fold}${more3(v, name)}`}</div>`;
  const srow = (s, d) => item(`s/${s.n}`, `#s-${s.n}`, "film", s.name, at.s === s.n, `<small>${s.finding ? "찾는 중" : `#${s.n}`}</small>`, d, "");
  const prow = (p, d) => { const l = q ? [] : kids(p); return item(`p/${p.id}`, `#p-${p.id}`, "page", p.title, at.p === p, "", d, l.length ? `<button class="ch" data-do="pfold" data-v="${p.id}" aria-expanded="${!p.shut}" aria-label="${esc(p.title)} 아래 page 접고 펴기">${ic("fold", 14)}</button>` : "") + (p.shut ? "" : l.map(x => prow(x, d + 1)).join("")); };
  const part = (k, title, all, row) => `<section data-part="${k}"><h2>${title}<button class="ic" data-do="add" data-v="${k}" aria-label="${title} 더하기" title="더하기">${ic("plus")}</button></h2>${q ? "" : ord(folders.filter(f => f.k === k)).map(f => frow(f, all.filter(x => x.f === f.id).map(x => row(x, 1)))).join("")}${all.filter(x => q || !x.f).map(x => row(x, 0)).join("") || (q ? `<p class="none">없어요</p>` : "")}</section>`;
  return part("s", "source", ord(sources.filter(s => !q || hit(`#${s.n} ${s.name} ${s.who}`))), srow) + part("p", "page", ord(pages.filter(p => q ? hit(p.title) : !p.up)), prow);
}
function side(at) {
  return `<nav id="side" aria-label="source와 page"><div class="hd"><label class="find">${ic("find")}<input id="find" type="search" placeholder="검색" aria-label="source와 page 검색" value="${esc(S.q || "")}"></label><button class="ic" data-do="side" aria-label="목록 접기" title="목록 접기 (⌘\\)">${ic("side")}</button></div><div id="list">${lists(at)}</div><div class="sfoot"><div class="si ${at.k === "memo" ? "on" : ""}"><a href="#memo" ${at.k === "memo" ? `aria-current="page"` : ""}>${ic("gear")}<span class="grow">설정</span>${unseen().length ? `<i class="dotn" role="img" aria-label="새로 적은 것이 있어요"></i>` : ""}</a></div></div></nav><div id="shade" data-do="side"></div>`;
}
function topbar(at) {
  let crumb;
  if (at.k === "s") crumb = `<b class="cut" style="font-size:16px"><span class="dim" style="font-weight:400">#${at.s}</span> ${esc(src(at.s).name)}</b><span class="dim wide">${hms(src(at.s).length)}</span>`;
  else if (at.k === "c") { const l = shown(at.s), i = l.indexOf(at.c), b = (d, n, t) => `<button class="ic" ${l[i + d] ? `data-go="c/${at.s}/${l[i + d].n}"` : "disabled"} aria-label="${t}" title="${t}">${ic(n)}</button>`; crumb = `<a class="cut" href="#s-${at.s}">#${at.s} ${esc(src(at.s).name)}</a><span class="dim">/</span><span>#${key(at.c)}</span><span style="display:flex">${b(-1, "prev", "앞 candidate")}${b(1, "fold", "다음 candidate")}</span>`; }
  else if (at.k === "add") crumb = "<span>source 넣기</span>";
  else if (at.k === "memo") crumb = at.a ? `<a href="#memo">설정</a><span class="dim">/</span><span class="cut">${at.a === "new" ? "새로 적은 것" : at.a === "me" ? "editor memory" : esc(streamers.find(s => s.id === at.a)?.name)}</span>` : "<span>설정</span>";
  else { const up = []; for (let p = at.p; p.up; ) { p = pg(p.up); up.unshift(`<a class="cut" href="#p-${p.id}">${esc(p.title || "제목 없음")}</a><span class="dim">/</span>`); } crumb = up.join("") + `<span class="cut">${esc(at.p.title || "제목 없음")}</span>`; }
  return `<header id="top"><button class="ic tg" data-do="side" aria-label="목록 펴기" title="목록 펴기 (⌘\\)">${ic("side")}</button><div class="crumb">${crumb}</div>${"sp".includes(at.k) ? `<button class="ad" data-do="copy">복사</button>${at.k === "s" && flt(at.s).some(x => x.id === tabOf(at.s)) ? `<button class="ad" data-do="write">파일로 저장</button>` : ""}` : ""}${at.k === "p" ? more3(`p/${at.p.id}`, at.p.title) : ""}</header>`;
}

/* source: JSON */
const tabOf = s => S.tab[s] || "raw";
const flt = s => (S.filters[s] || []).map(x => ({ ...x, on: Flt.size(Flt.clean(x.tree.where)), name: x.named || Flt.label(x.tree), run: () => Flt.run(x.tree, src(s).cands) }));
/* 새 filter를 더하거나, 채팅이 맡은 filter나 빈 filter에 조건을 넣는다 */
const addFlt = (s, op, ...conds) => { const l = S.filters[s] ??= []; let x = l.find(x => x.id === conv(here()).flt) || l.find(x => x.id === S.tab[s] && !Flt.clean(x.tree.where));
  if (!x || !conds.length) { l.push(x = { id: S.born = "x" + ++nid, tree: Flt.newTree() }); setTimeout(() => S.born = null); }
  if (conds.length) { const w = x.tree.where, has = Flt.clean(w)?.items || [], more = op === "or" && has.length ? [{ op, items: conds }] : conds; x.tree.where = has.length && w.op === "or" ? { op: "and", items: [{ op: "or", items: has }, ...more] } : { op: has.length ? "and" : op, items: [...has, ...more] }; }
  S.tab[s] = x.id; return x.id; };
/* 시안의 Claude가 알아듣는 말: 상태, group, 사람 */
const hear = (t, s) => { const no = /빼|말고|제외/.test(t), all = src(s).cands, out = [], put = (column, value) => out.push({ column, op: no ? column === "people" ? "not_has" : "!=" : column === "people" ? "has" : "=", value });
  for (const [k, re] of [["open", /안 정한|open/], ["dropped", /안 쓰|dropped/], ["used", /(^|[^안] )쓴|used/]]) if (re.test(t)) put("상태", k);
  for (const g of new Set(all.map(c => c.group))) if (t.includes(g) || g.split(" ").some(w => w.length > 1 && !/방송|같이|게임/.test(w) && t.includes(w))) put("group", g);
  const who = [...new Set(all.flatMap(c => c.people))].filter(p => t.includes(p)); if (who.length) put("people", who); return out; };
function panel(s) {
  const x = flt(s).find(x => x.id === tabOf(s)), p = x && Flt.pill(x.tree); if (!x) return "";
  return `<div class="fbar"><button class="pill ${p ? "set" : ""}" data-do="fpanel" aria-expanded="${!!S.fp}"><span>${p || "조건 없음"}</span>${ic("down", 14)}</button>${S.fp ? `<i id="fslot"></i>` : ""}</div>`;
}
/* 조건을 만지는 동안은 조건 창을 두고 나머지만 다시 그린다 */
function refilter() { const at = here(), t = document.createElement("template"), c = focusCand(at); t.innerHTML = source(at); $(".json").replaceWith(t.content.querySelector(".json")); $("#tabs").outerHTML = tabs(at.s); const p = Flt.pill(curFlt().tree); $(".fbar .pill span").textContent = p || "조건 없음"; $(".fbar .pill").classList.toggle("set", !!p); $("#right").innerHTML = `${player(c, 1)}<div class="cues">${cueRows(c)}</div>`; }
const shown = s => flt(s).find(f => f.id === tabOf(s))?.run() || src(s).cands;
const jobj = c => ({ name: c.name, number: c.n, title: c.title, group: c.group, start: c.start, end: c.end, people: c.people, used: c.used, quote: c.quote, measures: c.measures, sections: { "무슨 일": c.what, "왜 재미있나": c.why, "근거": c.basis, "앞뒤": c.around }, highlight: !c.unsure, transcript: c.say.map(l => l[1]), chat: c.chat });
function jrow(path, k, v, d, last, c) {
  const o = v && typeof v === "object", arr = Array.isArray(v), open = S.open.has(path), name = k === null ? "" : `<i>"${esc(k)}": </i>`, end = last ? "" : "<i>,</i>";
  const row = (inner, fold, cls = "", extra = "") => `<div class="jl ${cls}" style="--d:${d}" ${extra}>${fold ? `<button class="fold" data-do="fold" data-v="${esc(path)}" aria-expanded="${open}" aria-label="접고 펴기">${ic("fold", 14)}</button>` : `<span class="fold"></span>`}${inner}</div>`;
  const num = c ? `<a class="num" href="#c-${c.s}-${c.n}">${dot(st(c))}#${key(c)}</a>` : "", ex = c ? `data-hover="${key(c)}"` : "", cl = c ? "tall" + (c.used === null ? "" : " shut") : "";
  if (!o) return row(`<span class="tx all">${name}${esc(JSON.stringify(v))}${end}</span>${k === "start" || k === "end" ? `<span class="link">&nbsp; ${hms(v)}</span>` : ""}`, false);
  const [a, b] = arr ? "[]" : "{}";
  if (!open && c) return row(`${num}<a class="tx" href="#c-${c.s}-${c.n}" tabindex="-1"><span class="cut">${esc(c.title)}</span><small>${esc(c.group)}</small></a>`, true, cl, ex);
  if (!open) return row(`<button class="tx" data-do="fold" data-v="${esc(path)}">${name}<i>${a} … ${b}${last ? "" : ","}</i></button>`, true, cl, ex);
  const es = arr ? v.map((x, i) => [null, x, i]) : Object.entries(v).map(([x, y]) => [x, y, x]);
  return row(`${num}<button class="tx" data-do="fold" data-v="${esc(path)}">${name}<i>${a}</i></button>`, true, cl, ex) + es.map(([x, y, i], n) => { const cc = y?.__c; return jrow(cc ? `c${key(cc)}` : `${path}/${i}`, x, cc ? jobj(cc) : y, d + 1, n === es.length - 1, cc); }).join("") + row(`<i>${b}</i>${end}`, false);
}
function source(at) {
  const s = src(at.s), t = tabOf(s.n), tabs = [["raw", "raw", s.cands.length], ...flt(s.n).map(f => [f.id, f.name, f.run().length])];
  if (t === "flow") return `<div id="main">${flow(s)}</div>`;
  if (s.finding) return `<div id="main"><div style="padding:16px 24px"><b>${s.finding}</b><div class="run"><i style="--w:53%"></i></div><p class="dim" style="margin-top:12px">다 찾으면 number가 붙어요. 그 전에는 지금처럼 JSON으로 봐요.</p></div></div>`;
  const list = shown(s.n), raw = { version: 10, source: { number: s.n, streamer: s.who, title: s.name, duration: s.length }, counts: { candidates: list.length }, candidates: list.map(c => ({ __c: c })) };
  return `<div id="main">${t === "comment" ? `<div class="doc">${log(s.notes, `s${s.n}`)}${write(`s${s.n}`)}</div>` : `${panel(s.n)}<div class="json">${jrow("", null, raw, 0, true)}</div>`}</div>`;
}
const tabs = s => src(s).finding ? `<div id="tabs">${[["raw", "raw"], ["flow", "흐름"]].map(([id, n]) => `<button class="tab ${tabOf(s) === id ? "on" : ""}" data-do="tab" data-v="${id}">${n}</button>`).join(`<span class="grow"></span>`)}</div>` : `<div id="tabs">${[["raw", "raw", src(s).cands.length], ...flt(s).map(f => [f.id, f.name, f.run().length])].map(([id, n, k]) => S.tname === id ? `<input id="tname" value="${esc(n)}" aria-label="filter 이름">` : `<button class="tab ${tabOf(s) === id ? "on" : ""} ${S.born === id ? "born" : ""}" data-do="tab" data-v="${id}">${esc(n)}<small>${k}</small></button>${id !== "raw" && tabOf(s) === id ? `<button class="ic tx0" data-do="rmflt" data-v="${id}" aria-label="이 filter 닫기" title="닫기">${ic("x", 12)}</button>` : ""}`).join("")}<button class="ic" data-do="addflt" data-v="${s}" aria-label="filter 만들기" title="filter 만들기">${ic("plus")}</button><span class="grow"></span><button class="tab ${tabOf(s) === "flow" ? "on" : ""}" data-do="tab" data-v="flow">흐름</button><button class="tab ${tabOf(s) === "comment" ? "on" : ""}" data-do="tab" data-v="comment">comment<small>${src(s).notes.length}</small></button></div>`;
const focusCand = at => at.k === "c" ? at.c : (S.hover && shown(at.s).includes(S.hover) ? S.hover : shown(at.s)[0] || src(at.s).cands[0]);
function player(c, cues) {
  const len = src(c.s).length, on = S.play === key(c), t = on ? S.at : c.start;
  return `<div class="screen"><button data-do="play" data-v="${key(c)}" aria-label="${on ? "멈추기" : "여기부터 재생"}">${playIcon(on)}</button></div><div class="spot"><span style="left:${t / len * 100}%"></span></div><div class="times"><b>${hms(t)}</b><span>${cues ? hms(len) : `${hms(c.end)}까지`}</span></div>${cues ? `<a class="cgo" href="#c-${c.s}-${c.n}"><span>${dot(st(c))}#${key(c)}</span><b>${esc(c.title)}</b>${ic("fold", 14)}</a>` : ""}`;
}
const cueRows = c => { const t = S.play === key(c) ? S.at : c.start; return c.say.map(([a, x], i) => `<button class="cu ${t >= a && (!c.say[i + 1] || t < c.say[i + 1][0]) ? "on" : ""}" data-do="play" data-v="${key(c)}" data-at="${a}"><span>${hms(a)}</span><span>${esc(x)}</span></button>`).join(""); };

/* candidate */
const where = c => pages.filter(p => p.body.some(b => new RegExp(`#${c.s}\\.${c.n}(?!\\d)`).test(b)));
const nexts = c => [...new Set([...c.next, ...sources.flatMap(s => s.cands.filter(x => x.next.includes(key(c))).map(key))])].map(byKey);
function info(c) {
  const box = (h, x) => x ? `<section class="inf"><h3>${h}</h3>${x}</section>` : "";
  return box("group", `<button class="ref" data-do="group" data-v="${key(c)}">${esc(c.group)} <small>${src(c.s).cands.filter(x => x.group === c.group).length}개</small></button>`) + box("나오는 사람", c.people.map(memName).join(", ")) + box("이어지는 candidate", nexts(c).map(x => `<div>${cref(x)}</div>`).join("")) + box("적힌 page", where(c).map(p => `<div><a class="ref" href="#p-${p.id}">${esc(p.title)}</a></div>`).join(""));
}
const strip = c => `<div class="strip nar"><span>${esc(c.group)}</span><span>${c.people.map(memName).join(", ")}</span>${nexts(c).length ? `<span><span class="dim">이어지는</span>${nexts(c).map(x => cref(x, 1)).join(" ")}</span>` : ""}${where(c).map(p => `<a class="ref" href="#p-${p.id}">${esc(p.title)}</a>`).join("")}</div>`;
const log = (l, k) => l.map((e, i) => e.ev ? `<div class="ev">${ic("pen")}<span><b>${e.who}</b> ${text(e.ev, 1)} · ${e.at}${e.undo ? ` · <button class="link" data-do="undo" data-v="${e.undo}">되돌리기</button>` : ""}</span></div>`
  : S.cmEdit === e ? `<div>${`<textarea class="field hash" data-cm="${k}/${i}" rows="3" aria-label="comment 고치기">${esc(e.md)}</textarea>`}<div class="acts"><button class="ad" data-do="cmno">그만두기</button><button class="big" data-do="cmsave" data-v="${k}/${i}">저장</button></div></div>`
  : `<article class="cm"><div><b>${e.who}</b><span class="grow">${e.at}</span><button class="ad" data-do="cmedit" data-v="${k}/${i}">고치기</button><button class="ad" data-do="cmdel" data-v="${k}/${i}">지우기</button></div><div class="txt">${e.table ? clip(e.table, `${k}/${i}`) : text(e.md)}</div></article>`).join("");
const write = k => { const c = k[0] === "s" ? null : byKey(k); return `<div style="margin-top:16px"><textarea class="field hash" id="say" rows="2" placeholder="comment 적기" aria-label="comment 적기"></textarea><div class="acts">${!c ? "" : c.used === null ? `<button class="ad" data-do="set" data-v="used">${dot("used")}used</button><button class="ad" data-do="set" data-v="dropped">${dot("dropped")}dropped</button>` : `<button class="ad" data-do="set" data-v="open">${dot("open")}다시 열기</button>`}<button class="big" data-do="say" data-v="${k}">남기기</button></div></div>`; };
function issue(at) {
  const c = at.c;
  return `<div id="main"><article class="doc"><h1>${esc(c.title)} <span>#${key(c)}</span></h1><div class="meta"><button class="pill" data-do="state">${dot(st(c))}${ST[st(c)][0]}${ic("down", 14)}</button>${c.unsure ? `<span class="maybe">망설였어요</span>` : ""}<span>${hms(c.start)} ~ ${hms(c.end)}</span></div>${strip(c)}
  ${player(c)}<div class="part"><h3>무슨 일</h3><p>${text(c.what)}</p></div><div class="part"><h3>왜 재미있나</h3><p>${text(c.why)}${c.unsure ? "<br>망설인 까닭: 앞뒤를 모르면 심심할 수 있어요." : ""}</p></div>
  <div class="part"><h3>근거</h3><p>${c.chat.map(x => `"${esc(x)}"`).join(" ")}</p></div><details ontoggle="S.say=this.open" ${S.say ? "open" : ""}><summary>대사 ${c.say.length}줄</summary>${cueRows(c)}</details><details><summary>JSON</summary><pre>${esc(JSON.stringify(jobj(c), null, 2))}</pre></details>
  <section class="log" aria-label="comment와 바뀐 기록">${log(c.log, key(c))}${write(key(c))}</section></article></div>`;
}

/* page */
function block(b, i) {
  if (S.edit === i) return `<textarea class="bl hash" data-i="${i}" rows="1" aria-label="page 글">${esc(b)}</textarea>`;
  const a = `data-do="edit" data-v="${i}"`; let m;
  if (b.startsWith("| 차례")) return clip(b, `p${here().p.id}/${i}`);
  if (m = b.match(/^#{1,3} (.*)/)) return `<div class="bl h" ${a}>${text(m[1])}</div>`;
  if (m = b.match(/^- \[( |x)\] (.*)/)) return `<div class="bl li ${m[1] === "x" ? "did" : ""}" ${a}><input type="checkbox" data-do="tick" data-v="${i}" ${m[1] === "x" ? "checked" : ""} aria-label="다 했어요"><span>${text(m[2])}</span></div>`;
  if (m = b.match(/^- (.*)/)) return `<div class="bl li" ${a}><span>•</span><span>${text(m[1])}</span></div>`;
  return `<div class="bl" ${a}>${text(b) || (here().p.body.length === 1 ? `<span class="dim">글을 쓰거나 #으로 scene을 넣어요</span>` : "")}</div>`;
}
function page(at) {
  const p = at.p, under = kids(p), blank = p.body.length === 1 && !p.body[0];
  return `<div id="main"><article class="doc page"><input class="name" value="${esc(p.title)}" placeholder="제목 없음" aria-label="page 제목">${p.body.map(block).join("")}
  ${blank ? `<div class="tpl"><h3>시작하기</h3>${Object.keys(templates).map(t => `<button data-do="tpl" data-v="${t}">${ic("page")}${t}</button>`).join("")}</div>` : `<div style="min-height:60px;cursor:text" data-do="tail"></div>`}
  ${under.length ? `<div class="kids">${under.map(k => `<a href="#p-${k.id}">${ic("page")}${esc(k.title || "제목 없음")}</a>`).join("")}</div>` : ""}</article></div>`;
}

/* makeClip의 표와 미리 보기 */
const rows = md => md.split("\n").slice(2).map(l => { const [n, w, d, why] = l.split("|").slice(1, -1).map(x => x.trim()), m = w.match(/^#(\S+) (\S+)~(\S+)/); return { n, c: byKey(m[1]), a: sec(m[2]), b: sec(m[3]), keep: d === "넣기", why }; });
function clip(md, k) {
  const r = rows(md), use = r.filter(x => x.keep), sum = use.reduce((t, x) => t + x.b - x.a, 0), on = S.clip?.k === k, now = on ? use[S.clip.i] : null;
  return `<div class="clip"><div style="display:flex;align-items:center;gap:8px"><b class="grow">편집점 ${r.length}곳 <span class="dim" style="font-weight:400">· 이으면 ${sum}초</span></b><button class="ad out" data-do="${on ? "clipoff" : "clip"}" data-v="${k}">${on ? "닫기" : "이어서 보기"}</button></div>
  ${on ? `<div class="screen" style="margin-top:12px"><button data-do="clipgo" aria-label="${S.clip.on ? "멈추기" : "재생"}">${playIcon(S.clip.on)}</button></div><div class="segs">${use.map((x, i) => `<button style="flex:${x.b - x.a}" class="${i < S.clip.i ? "was" : i === S.clip.i ? "now" : ""}" data-do="clipat" data-v="${i}" aria-label="${x.n}번 구간"></button>`).join("")}</div><div class="times"><b>${hms(now.a + S.clip.t)}</b><span class="cut">#${key(now.c)} ${esc(now.c.title)}</span></div>` : ""}
  <table><thead><tr><th></th><th>어디</th><th></th><th>까닭</th></tr></thead><tbody>${r.map(x => `<tr class="${x.keep ? "" : "cutout"} ${x === now ? "now" : ""}"><td>${x.n}</td><td class="t">${cref(x.c, 1)}<br>${hms(x.a)} ~ ${hms(x.b)}</td><td class="do">${ic(x.keep ? "check" : "cut")}${x.keep ? "넣기" : "덜어내기"}<span class="why" style="white-space:normal">${esc(x.why)}</span></td><td>${esc(x.why)}</td></tr>`).join("")}</tbody></table></div>`;
}

/* 채팅 */
const ctx = at => at.k === "p" ? `p${at.p.id}` : at.s ? `s${at.s}` : "m";
const blank = l => ({ name: "새 대화", msgs: [], model: l?.model || "Sonnet 5.6", effort: l?.effort || "중간" });
for (const k in pastTalks) S.conv[k] = { i: pastTalks[k].length, list: [...pastTalks[k].map(c => ({ ...blank(), ...c })), blank()] };
const convs = at => S.conv[ctx(at)] ??= { i: 0, list: [blank()] };
const conv = at => { const v = convs(at); return v.list[v.i]; };
/* 지난 대화: 고정한 것, 여기서 한 것, 다른 곳에서 한 것 */
const placeOf = k => k === "m" ? { icon: "gear", name: "설정", go: "memo" } : k[0] === "p" ? (pg(k.slice(1)) ? { icon: "page", name: pg(k.slice(1)).title || "제목 없음", go: `p/${k.slice(1)}` } : null) : { icon: "film", name: `#${k.slice(1)} ${src(+k.slice(1)).name}`, go: `s/${k.slice(1)}` };
const talk = v => { const [k, i] = v.split("/"); return S.conv[k].list[+i]; };
function past(at) {
  const q = (S.pq || "").trim().toLowerCase(), cur = ctx(at), all = Object.entries(S.conv).flatMap(([k, c]) => placeOf(k) ? c.list.map((t, i) => ({ t, k, v: `${k}/${i}`, now: k === cur && i === c.i, p: placeOf(k) })) : []).filter(x => x.t.msgs.length && (!q || `${x.t.name} ${x.p.name}`.toLowerCase().includes(q))).sort((a, b) => b.t.o - a.t.o);
  const row = (x, d) => S.cname === x.v ? `<div class="cv"><input id="cname" data-v="${x.v}" value="${esc(x.t.name)}" aria-label="대화 이름"></div>` : `<div class="cv ${x.now ? "on" : ""} ${d ? "sunk" : ""}" ${q ? "" : `draggable="true" data-drag="t/${x.v}"`}><button class="go" data-do="conv" data-v="${x.v}" ${x.now ? `aria-current="true"` : ""}><span class="cut">${esc(x.t.name)}</span><small class="cut">${x.k === cur && !d && !x.t.pin ? "" : `${esc(x.p.name)} · `}${x.t.msgs.some(m => m.run) ? "하는 중" : x.t.when}</small></button><button class="ic" data-do="convmenu" data-v="${x.v}" aria-label="${esc(x.t.name)} 메뉴" title="더 보기">${ic("more")}</button></div>`;
  const part = (t, l) => l.length ? `<h3>${t}</h3>${l.map(x => row(x)).join("")}` : "";
  const free = x => !x.t.pin && (q || !x.t.f), dirs = ord(folders.filter(f => f.k === "t"));
  const dirPart = q ? "" : `<h3>폴더<button class="ic" data-do="mkfolder" data-v="t" aria-label="새 폴더" title="새 폴더">${ic("plus")}</button></h3>${dirs.map(f => frow(f, all.filter(x => x.t.f === f.id && !x.t.pin).map(x => row(x, 1)))).join("")}`;
  return part("고정", all.filter(x => x.t.pin)) + dirPart + part("여기서 한 대화", all.filter(x => free(x) && x.k === cur)) + part("다른 곳에서 한 대화", all.filter(x => free(x) && x.k !== cur)) + (all.length ? "" : `<p class="hint">${q ? "찾는 대화가 없어요" : "아직 한 대화가 없어요"}</p>`);
}
const cnamed = () => { const t = $("#cname"); if (!t || !S.cname) return; const c = talk(S.cname); c.name = t.value.trim() || c.name; S.cname = null; render(); };
const samples = at => !at.s && at.k !== "p" ? ["콩자반은 사촌이 아니라 이웃이야"] : at.k === "p" ? ["떡볶이 빚 scene 다 모아서 여기 넣어 줘", "/makeClip #3.2 #2.3 #3.1 #2.14 복수전 느낌으로"] : at.k === "c" ? [`#${key(at.c)} 안 쓸래, 너무 길어서`, `#${key(at.c)}은 왜 재미있어?`, `/makeClip #${key(at.c)}`] : ["노래만 보여 줘", `#${at.s}. 더 뽑아 봐`, "#2.4는 왜 망설였어?", "#2.1 안 쓸래, 소리가 없어서"];
function msg(m, i) {
  if (m.me) return `<div class="mine">${text(m.me, 1)}</div>`;
  if (m.run) return `<div class="run" role="status"><div><span>${m.run}</span><button class="ad" data-do="stop">멈추기</button></div><i style="--w:${m.w}%"></i></div>`;
  const cards = m.cards ? `<div style="margin-top:8px">${m.cards.map((c, j) => `<div class="card ${m.put && !c.on ? "gone" : ""}"><div class="screen"><button data-do="tell" data-v="카드 안에서 ${c.t}부터 ${c.d} 동안 틀어요" aria-label="재생">${playIcon(0)}</button></div><div class="grow"><b>${esc(c.title)}</b><small class="dim">${c.t} · ${c.d}</small><div class="dim">${esc(c.why)}</div>${m.put ? (c.no ? `<a class="link" href="#c-${c.no.replace(".", "-")}">#${c.no}로 넣었어요</a>` : "") : `<label><input type="checkbox" data-do="pick" data-v="${i}/${j}" ${c.on ? "checked" : ""}>넣기</label>`}</div></div>`).join("")}${m.put ? "" : `<div class="acts"><button class="big" data-do="put" data-v="${i}" ${m.cards.some(c => c.on) ? "" : "disabled"}>${m.cards.filter(c => c.on).length || ""}${m.cards.some(c => c.on) ? "개 넣기" : "고른 것 넣기"}</button></div>`}</div>` : "";
  return `<div class="ans">${text(m.ai, m.short)}${m.table ? clip(m.table, `m${i}`) : ""}${cards}${m.btn ? `<div><button class="link" data-do="${m.btn[1]}" data-v="${m.btn[2]}">${m.btn[0]}</button></div>` : ""}${m.undo ? `<div><button class="link" data-do="undo" data-v="${m.undo}">되돌리기</button></div>` : m.undone ? `<div class="dim">되돌렸어요</div>` : ""}</div>`;
}
function chat(at) {
  const v = conv(at);
  return `<div class="chead"><button class="ad" data-do="convs" aria-expanded="${!!S.past}" title="지난 대화"><b class="cut" style="max-width:220px;font-weight:600">${S.past ? "지난 대화" : esc(v.name)}</b><span class="ch">${ic("fold", 14)}</span></button><span class="grow"></span><button class="ic" data-do="newconv" aria-label="새 대화" title="새 대화">${ic("plus")}</button><button class="ic" data-do="chat" aria-label="채팅 닫기" title="닫기">${ic("x")}</button></div>${S.past ? `<label class="find pfind">${ic("find")}<input id="pfind" type="search" placeholder="검색" aria-label="지난 대화 검색" value="${esc(S.pq || "")}"></label><div id="past" data-part="t">${past(at)}</div>` : `
  <div class="msgs" id="msgs">${v.msgs.length ? v.msgs.map(msg).join("") : v.flt ? "" : `<p class="hint">이렇게 말해 보세요</p>${samples(at).map(t => `<button class="say" data-do="try">${esc(t)}</button>`).join("")}`}</div>
  <div class="box"><textarea id="ask" class="hash" rows="2" placeholder="말로 시켜요. #은 scene, /는 plugin" aria-label="채팅">${esc(v.draft || "")}</textarea><div><span class="grow"></span><button class="ad" data-do="model" aria-label="모델: ${v.model} ${v.effort}">${v.model} <span class="dim">${v.effort}</span></button><button class="send" data-do="send" aria-label="보내기" ${v.msgs.some(m => m.run) ? "disabled" : ""}>${ic("up")}</button></div></div>`}`;
}

const opened = () => { app.className = `${S.phone ? "phone" : ""} ${S.side ? "" : "noside"} ${S.chat ? "chatting" : ""}`; };
function render() {
  const at = here(), keep = ["#main", "#msgs", "#list", "#past", ".cues"].map(q => [q, $(q)?.scrollTop, $(q)?.dataset.at]), say = $("#say")?.value, id = location.hash;
  const v = document.activeElement?.id, pos = document.activeElement?.selectionStart, c = !at.s || src(at.s).finding ? null : focusCand(at);
  let right = "";
  if (at.k === "s" && c && tabOf(at.s) === "flow") right = `<aside id="right" class="video">${flowSide(src(at.s))}</aside>`;
  else if (at.k === "s" && c) right = `<aside id="right" class="video">${player(c, 1)}<div class="cues">${cueRows(c)}</div></aside>`;
  else if (at.k === "c") right = `<aside id="right" class="info" aria-label="정보">${info(c)}</aside>`;
  const float = `<button id="fab" data-do="chat" aria-label="채팅 열기" title="채팅">${ic("chat", 24)}</button><aside id="drawer" aria-label="채팅">${chat(at)}</aside>`;
  opened();
  app.innerHTML = side(at) + `<div id="mid">${topbar(at)}${at.k === "s" ? tabs(at.s) : ""}<div id="body">${at.k === "s" ? source(at) : at.k === "c" ? issue(at) : at.k === "memo" ? memo(at) : at.k === "add" ? adding() : page(at)}${right}</div></div>${float}${memoCard()}<div id="pop"></div>${noteBox()}<div id="told" role="status" ${S.told ? "" : "hidden"}>${S.told || ""}</div>`;
  $("#main").dataset.at = id;
  for (const [q, y, a] of keep) if ($(q) && y !== undefined && (q !== "#main" || a === id)) $(q).scrollTop = y;
  if ($("#msgs") && S.down) { const m = [...document.querySelectorAll(".mine")].at(-1); $("#msgs").scrollTop = m ? m.offsetTop - $("#msgs").offsetTop - 8 : 0; S.down = 0; }
  if (say && $("#say")) $("#say").value = say;
  if (v && $("#" + v) && v !== "msgs") { $("#" + v).focus(); try { $("#" + v).setSelectionRange(pos, pos); } catch {} }
  const t = $("textarea.bl"); if (t) { fit(t); if (S.caret !== null) { t.focus(); const n = S.caret < 0 ? t.value.length : S.caret; t.setSelectionRange(n, n); S.caret = null; } }
  const cue = `${id}/${at.k === "s" ? tabOf(at.s) : ""}/${S.phone}`; if (S.cue !== cue) { S.cue = cue; S.seek = 1; }
  fitMemo(); if (S.seek && $(".cues .on")) { S.seek = 0; const q = $(".cues"), o = $(".cues .on"); q.scrollTop += o.getBoundingClientRect().top - q.getBoundingClientRect().top - 40; }
  if ($("#fslot")) Flt.mount($("#fslot"), curFlt().tree, refilter);
  only(at);
}
const fit = t => { t.style.height = "auto"; t.style.height = t.scrollHeight + "px"; };
function only(at) {
  const b = (n, d, v, on) => `<button class="${on ? "on" : ""}" data-do="${d}" data-v="${v}">${n}</button>`;
  $("#only").innerHTML = `시안에서만 보여요<span>보러 가기</span>${b("설정", "jump", "memo")}${b("두부", "jump", "memo/1")}${b("글이 없을 때", "jump", "memo/3")}${b("candidate", "jump", "c/2/3")}${b("흐름", "dflow", "")}<span>알림</span>${b("묶음", "dbundle", "")}${b("하나", "done", "")}<span>source 넣기</span>${b("위키 글", "dwiki", "")}${b("처음 보는 streamer", "dlink", "first")}${b("합방에서 본 streamer", "dlater", "")}${b("아는 streamer", "dlink", "known")}${b("유튜브", "dlink", "tube")}<span>때</span>${b("고치는 사이 바뀜", "dclash", "")}${b("Claude Code 없음", "dcc", "", S.nocc)}<span>창</span>${b("넓게", "phone", "", !S.phone)}${b("좁게", "phone", "1", S.phone)}`;
}

/* 떠 있는 메뉴 */
function menu(el, html, up, cls = "") {
  const a = app.getBoundingClientRect(), r = el.getBoundingClientRect(); $("#pop").innerHTML = `<div class="mn ${cls}" role="menu">${html}</div>`;
  const m = $(".mn"), h = m.offsetHeight, w = m.offsetWidth, below = r.bottom - a.top + 4; m.style.left = Math.max(8, Math.min(r.left - a.left, a.width - w - 8)) + "px"; m.style.top = (up || below + h > a.height ? Math.max(8, r.top - a.top - h - 4) : below) + "px"; S.menu = el;
  if (m.offsetLeft + w + 250 > a.width) m.classList.add("flip"); if (up) m.classList.add("rise");
}
const shutMenu = () => { if ($("#pop")) $("#pop").innerHTML = ""; S.menu = null; S.hash = null; document.querySelector(".hot")?.classList.remove("hot"); };
const mi = (d, v, x, on) => `<button class="mi" role="menuitem" data-do="${d}" data-v="${esc(v)}" ${on ? `aria-current="true"` : ""}>${x}${on ? `<span class="ck">${ic("check")}</span>` : ""}</button>`;
const tell = (t, undo) => { S.told = esc(t) + (undo ? ` <button data-do="undo" data-v="${undo}">되돌리기</button>` : ""); const e = $("#told"); e.innerHTML = S.told; e.hidden = false; clearTimeout(tell.t); tell.t = setTimeout(() => { S.told = null; $("#told").hidden = true; }, undo ? 6000 : 2600); };

/* #을 치면 목록, 채팅 맨 앞의 /는 plugin */
function hash(el) {
  const left = el.value.slice(0, el.selectionStart), at = here();
  if (el.id === "ask" && /^\/\S*$/.test(left)) { S.hash = { el, from: 0, i: 0, list: ["/makeClip"].filter(x => x.toLowerCase().startsWith(left.toLowerCase())) }; if (S.hash.list.length) return hashShow(); }
  const m = left.match(/(?:^|[\s(])#([^\s#]*)$/); if (!m || (el.dataset.i && left === "#" + m[1] && /^#+$/.test(left) && left.length > 1)) return shutMenu();
  const q = m[1], hit = x => /^[\d.]*$/.test(q) ? x.startsWith(q) : false, all = sources.flatMap(s => s.cands), cs = at.s ? [...src(at.s).cands, ...all.filter(c => c.s !== at.s)] : all;
  const list = [...sources.filter(s => !q || hit(String(s.n)) || s.name.includes(q)).map(s => ({ s })), ...cs.filter(c => hit(key(c)) || c.title.includes(q) || c.group.includes(q)).sort((a, b) => (a.used !== null) - (b.used !== null)).map(c => ({ c }))].slice(0, 30);
  S.hash = { el, from: left.length - q.length - 1, i: 0, list }; list.length ? hashShow() : shutMenu();
}
function hashShow() {
  const h = S.hash; menu(h.el, h.list.map((x, i) => mi("hash", i, typeof x === "string" ? `<b>${x}</b><small>편집점을 표로 적어 줘요</small>` : x.s ? `<span class="dim">#${x.s.n}</span><span class="cut grow">${esc(x.s.name)}</span><small>${x.s.finding ? "찾는 중" : `source · ${shut(x.s)}/${x.s.cands.length}`}</small>` : `${dot(st(x.c))}<span class="dim">#${key(x.c)}</span><span class="cut grow">${esc(x.c.title)}</span>`)).join(""), h.el.id === "ask");
  document.querySelectorAll(".mn .mi")[h.i]?.classList.add("on"); $(".mi.on")?.scrollIntoView({ block: "nearest" });
}
function hashPick(i) {
  const { el, from, list } = S.hash, x = list[i], put = (typeof x === "string" ? x : "#" + (x.s ? x.s.n : key(x.c))) + " ", end = el.selectionStart; shutMenu();
  el.focus(); el.setRangeText(put, from, end, "end"); el.dispatchEvent(new Event("input", { bubbles: true })); shutMenu();
}

/* 바꾸고 되돌리기 */
const undos = {}; const undoable = f => { undos[++nid] = f; return nid; };
const now = () => "방금";
function close(c, to, who, why) {
  const was = c.used, e = { who, at: now(), ev: { used: "used로 닫았어요", dropped: "dropped로 닫았어요", open: "다시 열었어요" }[to] }, more = why ? [{ who, at: now(), md: why }] : [];
  c.used = { open: null, used: true, dropped: false }[to]; c.log.push(e, ...more);
  return undoable(() => { c.used = was; c.log = c.log.filter(x => x !== e && !more.includes(x)); });
}
/* 정해 둔 말 알아듣기 */
const clipFor = refs => { const l = clipTable.split("\n"), all = l.slice(2), r = all.filter(x => refs.some(c => x.includes(`#${key(c)} `))); return [...l.slice(0, 2), ...(r.length ? r : all).map((x, i) => x.replace(/\d+/, i + 1))].join("\n"); };  // 부른 scene의 줄만
function send(t) {
  const at = here(), v = conv(at), say = m => { v.msgs.push(m); S.down = 1; }; if (!t.trim() || v.msgs.some(m => m.run)) return;
  if (!v.msgs.length) v.name = t.length > 18 ? t.slice(0, 18) + "…" : t; v.draft = ""; v.o = ++nid; v.when = "방금"; say({ me: t });
  const refs = [...t.matchAll(/#(\d+)\.(\d+)/g)].map(m => cand(+m[1], +m[2])).filter(Boolean), one = refs[0] || (at.k === "c" ? at.c : null), why = t.split(/[,，]/).slice(1).join(",").trim();
  const later = (label, f) => { const m = { run: label[0], w: 8 }; say(m); let i = 0; m.timer = setInterval(() => { if (++i < 6) { m.w = i * 18; m.run = label[Math.min(label.length - 1, i / 3 | 0)]; } else { clearInterval(m.timer); v.msgs.splice(v.msgs.indexOf(m), 1); f(); } S.down = 1; render(); }, 450); };
  if (/^\/makeclip/i.test(t)) later(["scene을 다시 읽는 중", "편집점을 짚는 중"], () => { const tb = clipFor(refs), n = rows(tb).length;
    if (at.k === "p") { const add = ["## makeClip", tb, ""], was = at.p.body.slice(); at.p.body.push(...add); say({ ai: `편집점 ${n}곳을 이 page 아래에 적었어요.${tb.includes("덜어내기") ? " 손님 소개는 덜어냈어요." : ""}`, undo: undoable(() => at.p.body = was) }); }
    else if (refs.length > 1) say({ ai: `편집점 ${n}곳이에요.`, table: tb, btn: ["새 page로 만들기", "topage", v.msgs.length] });
    else { const c = one || cand(2, 3), a = c.start, b = c.end, m = (a + b) / 2 | 0, e = { who: ai, at: now(), table: `| 차례 | 어디 | 무엇 | 까닭 |\n|---|---|---|---|\n| 1 | #${key(c)} ${hms(a)}~${hms(a + 4)} | 덜어내기 | 본론 앞의 말이라 없어도 알아요 |\n| 2 | #${key(c)} ${hms(a + 4)}~${hms(m)} | 넣기 | 여기서 바로 시작하면 빨라요 |\n| 3 | #${key(c)} ${hms(m)}~${hms(b)} | 넣기 | 마지막 말에서 끊어요 |` }; c.log.push(e); say({ ai: `편집점 3곳을 #${key(c)}의 comment로 남겼어요.`, short: 1, undo: undoable(() => c.log = c.log.filter(x => x !== e)) }); }
  });
  else if (one && /안 ?쓸|안 ?써|닫아/.test(t)) say({ ai: `#${key(one)} dropped로 닫았어요.${why ? " 까닭은 comment로 남겼어요." : ""}`, short: 1, undo: close(one, "dropped", ai, why && `안 쓰기로 했어요. ${why}예요.`.replace("서예요", "서예요")) });
  else if (one && /썼|닫을/.test(t)) say({ ai: `#${key(one)} used로 닫았어요.`, short: 1, undo: close(one, "used", ai, why) });
  else if (/더 ?(뽑|찾)/.test(t)) later(["대사를 다시 읽는 중 3/17", "대사를 다시 읽는 중 11/17"], () => say({ ai: "3개 더 찾았어요. 넣을 것만 골라 주세요.", cards: more.map(c => ({ ...c })), s: at.s || 2 }));
  else if (/콩자반.*(아니라|말고)/.test(t)) { const d = byName("1", "콩자반"), x = t.match(/(?:아니라|말고) (.+?)(?:이야|야|예요|이에요)?$/)?.[1] || "이웃"; say({ ai: `콩자반의 "스트리머와 어떤 사이인가"를 "두부의 ${x}"으로 고쳤어요.`, undo: change(d, d => { d.f[1] = { me: `두부의 ${x}`, ai: "" }; d.desc = d.desc.replace("사촌", x); }) }); }
  else if (at.k === "p" && /모아|넣어/.test(t)) { const got = [cand(3, 2), cand(3, 1), cand(2, 3), cand(2, 14)], was = at.p.body.slice(); at.p.body = [...was.filter((b, i) => b || i < was.length - 1), ...got.map(c => `- #${key(c)}`)]; say({ ai: "떡볶이 빚 scene 4개를 page 아래에 넣었어요.", undo: undoable(() => at.p.body = was) }); }
  else if (v.flt && /filter:\s*$/.test(t)) say({ ai: "어떤 것만 볼지 이어서 적어 주세요." });
  else if (at.s && (v.flt || /만( |$)|보여/.test(t)) && hear(t, at.s).length) { const id = addFlt(at.s, /또는|거나|이나/.test(t) ? "or" : "and", ...hear(t, at.s)), x = flt(at.s).find(x => x.id === id); say({ ai: `${esc(x.name)}: ${x.run().length}개만 남겼어요.`, btn: at.k === "c" ? ["탭 열기", "opentab", id] : null }); }
  else if (v.flt) say({ ai: "이 시안은 상태, group, 사람 이름만 알아들어요." });
  else if (one && /망설/.test(t)) say({ ai: `#${key(one)}은 ${one.unsure ? "앞뒤를 모르면 심심할 수 있어서 망설였어요. 메아리가 웃긴데, 무말랭이가 누군지 먼저 알아야 해요." : "망설이지 않았어요. highlight예요."}`, short: 1 });
  else if (one && /왜|재미|비교/.test(t)) say({ ai: `#${key(one)}: ${one.why}`, short: 1 });
  else say({ ai: "시안이라 정해 둔 말만 알아들어요. 새 대화(+)를 누르면 할 수 있는 말이 보여요." });
  render();
}

const list = k => k[0] === "s" ? src(+k.slice(1)).notes : byKey(k).log;
const pickEntry = v => { const [k, i] = v.split("/"); return [list(k), +i]; };
const stopClip = () => { clearInterval(S.clip?.timer); };
const runClip = () => { stopClip(); S.clip.timer = setInterval(() => { const q = S.clip, r = q.rows[q.i]; q.t += 2; if (q.t >= r.b - r.a) { if (q.i + 1 < q.rows.length) { q.i++; q.t = 0; } else { q.on = false; q.i = q.t = 0; stopClip(); } } render(); }, 400); };
const clipMd = k => { const [a, i] = k[0] === "m" ? [] : k.split("/"); return k[0] === "m" ? conv(here()).msgs[+k.slice(1)].table : k[0] === "p" ? pg(a.slice(1)).body[+i] : list(a)[+i].table; };
const itemOf = v => { const [k, id] = v.split("/"); return k === "s" ? src(+id) : k === "t" ? talk(v.slice(2)) : k === "p" ? pg(id) : folders.find(f => f.id === id); };
const rename = v => { S.name = v; setTimeout(() => { $("#fname")?.focus(); $("#fname")?.select(); }); };
const newFolder = k => { const f = { id: "g" + ++nid, k, name: "새 폴더", open: true }; folders.push(f); rename(`f/${f.id}`); return f; };
const named = () => { const t = $("#fname"); if (!t || !S.name) return; const x = itemOf(t.dataset.v), n = t.value.trim(); if (x && n) x[t.dataset.v[0] === "f" ? "name" : "title"] = n; S.name = null; render(); };
const below = (p, id) => { for (; p; p = pg(p.up)) if (p.id === id) return true; return false; };
const same = (v, x) => ord(v[0] === "f" ? folders.filter(f => f.k === x.k) : v[0] === "s" ? sources.filter(s => (s.f || null) === (x.f || null)) : pages.filter(p => (p.f || null) === (x.f || null) && p.up === x.up));
/* v를 to(폴더 f, 위 page up) 안의 ref 앞이나 뒤로. ref가 없으면 맨 끝 */
function place(v, to, ref, after) {
  const x = itemOf(v); if (v[0] !== "f") x.f = to.f || null;
  if (v[0] === "t") { x.pin = false; if (x.f) folders.find(f => f.id === x.f).open = true; return; } /* 대화는 늘 최근 순 */
  if (v[0] === "p") x.up = to.up || null;
  const l = same(v, x).filter(y => y !== x); l.splice(ref ? l.indexOf(ref) + (after ? 1 : 0) : l.length, 0, x); l.forEach((y, i) => y.o = i);
  const f = folders.find(f => f.id === x.f); if (f) f.open = true; if (x.up) pg(x.up).shut = false;
}
const MODELS = [["Fable 5.2", "가장 어려운 일에"], ["Opus 5.6", "복잡한 일에"], ["Sonnet 5.6", "평소에 쓰기 좋아요"], ["Haiku 5.5", "가장 빨라요"]], EFFORT = ["낮음", "중간", "높음", "엑스트라", "최대"];
const moveMenu = v => { const x = itemOf(v), mine = ord(folders.filter(f => f.k === v[0])); return `<div class="sub"><button class="mi" role="menuitem" aria-haspopup="menu">폴더로 옮기기<span class="ck">${ic("fold", 14)}</span></button><div class="mn" role="menu">${mine.map(f => mi("move", `${v}/${f.id}`, `<span class="cut">${esc(f.name)}</span>`, x.f === f.id)).join("")}${mine.length ? "<hr>" : ""}${mi("move", `${v}/new`, "새 폴더")}${x.f || x.up ? mi("move", `${v}/`, "밖으로 빼기") : ""}</div></div>`; };
/* 탭을 두 번 누르거나 F2로 이름을 바꾼다 */
const tnamed = keep => { const t = $("#tname"), id = S.tname; if (!t || !id) return; S.tname = null; if (keep) curFlt().named = t.value.trim() || null; render(); };
const tname = e => { const b = e.target.closest?.("#tabs .tab"), v = b?.dataset.v; if (!b || !(S.filters[here().s] || []).some(x => x.id === v)) return; e.preventDefault(); e.stopPropagation(); S.tab[here().s] = S.tname = v; S.fp = false; render(); $("#tname").focus(); $("#tname").select(); };
document.addEventListener("click", e => { if (e.detail === 2) tname(e); }, true);
const curFlt = () => S.filters[here().s].find(x => x.id === tabOf(here().s));
const act = {
  folder(v) { const f = folders.find(f => f.id === v); f.open = !f.open; },
  add(v, el) { menu(el, (v === "s" ? mi("jump", "add", "source 넣기") : mi("newpage", "", "새 page")) + mi("mkfolder", v, "새 폴더")); return 1; },
  mkfolder(v) { newFolder(v); },
  itemmenu(v, el) { const [k, id] = v.split("/"), move = () => moveMenu(v);
    menu(el, k === "f" ? mi("rename", v, "이름 바꾸기") + mi("rmfolder", id, "폴더 지우기") : k === "s" ? move() : mi("newpage", id, "아래에 page 만들기") + mi("rename", v, "이름 바꾸기") + move() + "<hr>" + mi("rmpage", id, "지우기"));
    document.querySelector(`[data-do=itemmenu][data-v="${v}"]`)?.closest(".si").classList.add("hot"); return 1; },
  pfold(v) { pg(v).shut = !pg(v).shut; },
  move(v) { const i = v.lastIndexOf("/"), f = v.slice(i + 1); place(v.slice(0, i), { f: f === "new" ? newFolder(v[0]).id : f }); },
  rename(v) { if (here().k === "p" && v === `p/${here().p.id}`) { $(".name").focus(); $(".name").select(); return 1; } rename(v); },
  rmpage(v) { const gone = pages.filter(p => below(p, v)), was = pages.slice(), at = here(); pages.splice(0, pages.length, ...was.filter(p => !gone.includes(p)));
    tell(gone.length > 1 ? `아래 page까지 ${gone.length}개를 지웠어요` : "page를 지웠어요", undoable(() => { pages.splice(0, pages.length, ...was, ...pages.filter(p => !was.includes(p))); }));
    if (gone.includes(at.p)) { const up = gone.find(p => p.id === v).up; go(up ? `p/${up}` : "s/2"); } },
  rmfolder(v) { for (const x of [...sources, ...pages, ...Object.values(S.conv).flatMap(c => c.list)]) if (x.f === v) x.f = null; folders.splice(folders.findIndex(f => f.id === v), 1); tell("폴더를 지웠어요. 안에 있던 것은 밖에 있어요"); },
  side() { S.side = !S.side; opened(); $(S.side ? "#side [data-do=side]" : "#top .tg").focus({ preventScroll: true, focusVisible: false }); return 1; },
  chat() { S.chat = !S.chat; opened(); $(S.chat ? "#ask" : "#fab").focus({ preventScroll: true, focusVisible: false }); return 1; }, phone(v) { S.phone = !!v; S.side = !v; },
  jump(v) { S.chat = false; go(v); }, tell(v) { tell(v); return 1; }, tab(v) { S.tab[here().s] = v; S.fp = false; }, fold(v) { S.open.has(v) ? S.open.delete(v) : S.open.add(v); },
  opentab(v) { S.tab[here().s] = v; go(`s/${here().s}`); },
  addflt(v, el) { S.fp = false; if (!S.shut?.length) return void addFlt(v, "and"); menu(el, mi("newflt", v, "새 filter") + "<hr>" + S.shut.map(x => mi("openflt", x.id, esc(x.named || Flt.label(x.tree)))).join("")); return 1; },
  newflt(v) { addFlt(v, "and"); }, openflt(v) { const s = here().s, x = S.shut.find(x => x.id === v); S.shut = S.shut.filter(y => y !== x); (S.filters[s] ??= []).push(x); S.tab[s] = x.id; },
  write() { tell("이 filter의 결과를 JSON 파일로 저장했어요"); return 1; }, fpanel() { S.fp = !S.fp; },
  rmflt(v) { const s = here().s, x = S.filters[s].find(x => x.id === v); if (Flt.pill(x.tree)) (S.shut ??= []).unshift(x); S.filters[s] = S.filters[s].filter(x => x.id !== v); S.tab[s] = "raw"; S.fp = false; },
  askflt() { const id = curFlt().id, w = Flt.clean(curFlt().tree.where); act.newconv(); const v = conv(here()); v.flt = id; v.draft = w ? "이 조건에 더해서 거르는 filter: " : "이런 것만 보여 주는 filter: "; if (!S.chat) { S.chat = true; opened(); } setTimeout(() => { const a = $("#ask"); a.focus(); a.setSelectionRange(a.value.length, a.value.length); }, 10); },
  group(v) { const c = byKey(v); S.tab[c.s] = "raw"; addFlt(c.s, "and", { column: "group", op: "=", value: c.group }); go(`s/${c.s}`); },
  play(v, el) { const c = byKey(v); clearInterval(S.timer); const from = el.dataset.at; if (S.play === v && !from) S.play = null; else { S.play = v; S.at = from ? +from : c.start; S.timer = setInterval(() => { S.at++; if (S.at > c.end) { S.play = null; clearInterval(S.timer); } render(); }, 1000); } },
  state(v, el) { const c = here().c; menu(el, ["open", "used", "dropped"].map(x => mi("set", x, `${dot(x)}<span>${ST[x][0]}</span>`, st(c) === x)).join("")); return 1; },
  set(v) { const c = here().c, t = $("#say")?.value.trim(); if (st(c) !== v) { close(c, v, me, t); if (t) $("#say").value = ""; } },
  say(v) { const t = $("#say").value.trim(); if (t) { list(v).push({ who: me, at: now(), md: t }); $("#say").value = ""; } },
  cmedit(v) { const [l, i] = pickEntry(v); S.cmEdit = l[i]; }, cmno() { S.cmEdit = null; }, cmsave(v) { const [l, i] = pickEntry(v); l[i].md = $("[data-cm]").value; S.cmEdit = null; }, cmdel(v) { const [l, i] = pickEntry(v); l.splice(i, 1); tell("지웠어요"); },
  undo(v) { undos[v]?.(); S.told = null; for (const k in S.conv) for (const q of S.conv[k].list) for (const m of q.msgs) if (m.undo == v) { m.undo = null; m.undone = 1; } },
  newpage(v) { const p = { id: "n" + ++nid, up: v || null, title: "", body: [""] }; pages.push(p); S.edit = null; go("p/" + p.id); setTimeout(() => $(".name")?.focus(), 50); }, tpl(v) { const p = here().p; p.body = templates[v].slice(); p.title ||= v; S.edit = null; },
  edit(v, el, e) { if (e.target.closest("a")) return 1; S.edit = +v; S.caret = -1; }, tail() { const b = here().p.body; if (b.at(-1)) b.push(""); S.edit = b.length - 1; S.caret = -1; },
  tick(v) { const b = here().p.body; b[v] = b[v].replace(/\[( |x)\]/, (_, x) => x === "x" ? "[ ]" : "[x]"); },
  clip(v) { stopClip(); S.clip = { k: v, i: 0, t: 0, on: true, rows: rows(clipMd(v)).filter(x => x.keep) }; runClip(); }, clipoff() { stopClip(); S.clip = null; }, clipgo() { S.clip.on = !S.clip.on; S.clip.on ? runClip() : stopClip(); }, clipat(v) { S.clip.i = +v; S.clip.t = 0; S.clip.on = true; runClip(); },
  topage(v) { const m = conv(here()).msgs[v], p = { id: "n" + ++nid, up: null, title: "makeClip", body: [m.table, ""] }; pages.push(p); go("p/" + p.id); },
  convs() { S.past = !S.past; S.pq = ""; S.cname = null; if (S.past) setTimeout(() => $("#pfind")?.focus()); },
  conv(v) { const [k, i] = v.split("/"); S.conv[k].i = +i; S.past = false; S.down = 1; if (k !== ctx(here())) { go(placeOf(k).go); return 1; } },
  newconv() { delete conv(here()).flt; const q = convs(here()), l = conv(here()), i = q.list.findIndex(c => !c.msgs.length); S.past = false; if (i >= 0) { delete q.list[i].flt; q.list[i].draft = ""; } if (i >= 0) q.i = i; else { q.list.push(blank(l)); q.i = q.list.length - 1; } setTimeout(() => $("#ask")?.focus()); },
  convmenu(v, el) { const c = talk(v); menu(el, mi("convpin", v, c.pin ? "고정 풀기" : "고정하기") + mi("convname", v, "이름 바꾸기") + moveMenu(`t/${v}`) + "<hr>" + mi("convdel", v, "지우기")); return 1; },
  convpin(v) { talk(v).pin = !talk(v).pin; }, convname(v) { S.cname = v; setTimeout(() => { $("#cname")?.focus(); $("#cname")?.select(); }); },
  convdel(v) { const [k, n] = v.split("/"), q = S.conv[k], was = { i: q.i, list: q.list.slice() }, gone = q.list[+n], now = q.list[q.i]; q.list.splice(+n, 1); for (const m of gone.msgs) if (m.run) { clearInterval(m.timer); m.run = null; m.ai = "멈췄어요. 바뀐 것은 없어요."; }
    if (now === gone) { if (!q.list.some(c => !c.msgs.length)) q.list.push(blank(gone)); q.i = q.list.findIndex(c => !c.msgs.length); } else q.i = q.list.indexOf(now);
    tell("대화를 지웠어요", undoable(() => { q.list = [...was.list, ...q.list.filter(c => !was.list.includes(c) && c.msgs.length)]; q.i = was.i; })); },
  model(v, el) { const c = conv(here());
    menu(el, MODELS.map(([n, d]) => mi("setmodel", n, `<span>${n}<small>${d}</small></span>`, c.model === n)).join("") + `<hr><div class="sub"><button class="mi" role="menuitem" aria-haspopup="menu">노력<span class="ck">${c.effort}${ic("fold", 14)}</span></button><div class="mn" role="menu"><p>높을수록 꼼꼼하지만, 오래 걸리고 사용량이 더 들어요</p>${EFFORT.map(x => mi("seteffort", x, x + (x === "중간" ? `<small class="tip">추천</small>` : ""), c.effort === x)).join("")}</div></div>`, 1, "models"); return 1; },
  setmodel(v) { conv(here()).model = v; }, seteffort(v) { conv(here()).effort = v; },
  try(v, el) { const c = conv(here()); c.draft = el.textContent; setTimeout(() => { const a = $("#ask"); a.focus(); a.setSelectionRange(1e4, 1e4); }); }, send() { send($("#ask").value); return 1; }, stop() { const c = conv(here()), m = c.msgs.find(x => x.run); clearInterval(m.timer); c.msgs[c.msgs.indexOf(m)] = { ai: "멈췄어요. 바뀐 것은 없어요." }; },
  pick(v) { const [i, j] = v.split("/"), c = conv(here()).msgs[i].cards[j]; c.on = !c.on; }, put(v) { const m = conv(here()).msgs[v], s = src(m.s); m.put = 1; for (const c of m.cards.filter(c => c.on)) { const a = sec(c.t); s.cands.push({ s: s.n, n: s.cands.length + 1, start: a, end: a + 25, title: c.title, group: "더 찾은 것", people: ["두부"], used: null, unsure: false, next: [], what: c.why, why: c.why, say: [[a, "지어낸 대사 1"], [a + 8, "지어낸 대사 2"]], chat: ["ㅋㅋㅋ"], log: [{ who: ai, at: now(), ev: "더 찾아서 넣었어요" }] }); c.no = `${s.n}.${s.cands.length}`; } },
  copy() { const at = here(); if (at.k === "s") tell("JSON을 복사했어요"); else { const link = c => `${c.title} (${hms(c.start)}) https://example.com/${c.s}?t=${c.start}`; const out = `# ${at.p.title}\n\n` + at.p.body.join("\n").replace(/#(\d+)(?:\.(\d+))?/g, (all, a, b) => b && cand(+a, +b) ? link(cand(+a, +b)) : !b && src(+a) ? src(+a).name : all); navigator.clipboard?.writeText(out).catch(() => {}); tell("복사했어요. number는 영상 링크로 바꿨어요"); } return 1; },
  hash(v) { hashPick(+v); return 1; },
  demo(v) { S.chat = true; if (v === "more") { go("s/2"); setTimeout(() => { act.newconv(); send("#2. 더 뽑아 봐"); }, 80); } else { go("p/a"); setTimeout(() => { act.newconv(); send("/makeClip #3.2 #2.3 #3.1 #2.14 복수전 느낌으로"); }, 80); } },
};
Object.assign(act, memAct, { dflow() { S.tab[2] = "flow"; S.chat = false; go("s/2"); } });
document.addEventListener("click", e => {
  const g = e.target.closest("[data-go]"), el = e.target.closest("[data-do]");
  if (S.menu && !e.target.closest(".mn")) shutMenu();
  if (g) return go(g.dataset.go); if (!el || e.target.closest("a.ref")) return;
  if (S.menu && el.closest(".mn") && el.dataset.do !== "hash") shutMenu();
  if (!act[el.dataset.do](el.dataset.v, el, e)) render();
});
document.addEventListener("mouseover", e => { const h = e.target.closest?.("[data-hover]"); if (!h || S.play) return; clearTimeout(S.wait); S.wait = setTimeout(() => { const c = byKey(h.dataset.hover); if (S.hover !== c && h.isConnected) { S.hover = c; const k = $(".keep") || $("#right.video"); if (k) k.innerHTML = player(c, 1) + (k.id ? `<div class="cues">${cueRows(c)}</div>` : ""); } }, 90); });
/* 누르기 시작할 때 본다. click까지 기다리면 그사이 다시 그려져서 어디를 눌렀는지 알 수 없다 */
/* 바깥을 누르면 조건 창만 닫힌다. 그 밑에 있던 candidate나 영상까지 눌리지 않는다 */
let eat = null;
document.addEventListener("click", e => { if (eat?.contains(e.target)) { e.preventDefault(); e.stopPropagation(); } eat = null; }, true);
document.addEventListener("pointerdown", e => { eat = null; if (S.memo && !e.target.closest("#memo, [data-do=memo], #told, #notes, #only") && !lookup(S.memo.name).some(d => S.md[d.id])) shutMemo(); if (S.fp && !e.target.closest(".fpanel, [data-do=fpanel], #drawer")) { eat = e.target.closest(".json, #right"); S.fp = false; $(".fpanel")?.remove(); $("[data-do=fpanel]")?.setAttribute("aria-expanded", "false"); } }, true);
let drag = null, spot = null;
const MARK = ["bef", "aft", "over"], unmark = () => MARK.forEach(m => document.querySelectorAll("." + m).forEach(e => e.classList.remove(m)));
/* 어디에 놓이는지: 줄 사이(bef, aft)나 안(over) */
function dropAt(e) {
  const part = e.target.closest?.("[data-part]")?.dataset.part; if (!drag || !part) return null;
  const [k] = drag, x = itemOf(drag); if ((k === "f" ? x.k : k) !== part) return null;
  if (k === "t") { const f = e.target.closest("[data-in]")?.dataset.in || e.target.closest(".fo")?.dataset.drag?.slice(2) || itemOf(e.target.closest(".cv")?.dataset.drag || drag).f;
    if (!e.target.closest(".cv, .fo, [data-in]") || !f) return x.f ? { to: {} } : null; return f === x.f ? null : { el: document.querySelector(`#past [data-drag="f/${f}"]`), m: "over", to: { f } }; }
  const el = e.target.closest(".si"), empty = e.target.closest("[data-in]"), v = el?.dataset.drag;
  if (empty) return k === "f" ? null : { el: empty, m: "over", to: { f: empty.dataset.in } };
  if (!v) return k === "f" ? null : { to: {} };
  const y = itemOf(v), b = el.getBoundingClientRect(), at = (e.clientY - b.top) / b.height, half = at < .5 ? "bef" : "aft"; if (y === x) return null;
  if (k === "f") return v[0] === "f" ? { el, m: half, to: {}, ref: y } : null;
  if (v[0] === "f") return { el, m: "over", to: { f: y.id } };
  if (k === "p" && below(y, x.id)) return null;
  if (k === "p" && at > .3 && (at < .7 || kids(y).length && !y.shut)) return { el, m: "over", to: { up: y.id } };
  return { el, m: half, to: { f: y.f, up: y.up }, ref: y };
}
document.addEventListener("dragstart", e => { const el = e.target.closest?.("[data-drag]"); drag = el?.dataset.drag || null; if (!drag) return; shutMenu(); e.dataTransfer.setData("text/plain", drag); e.dataTransfer.effectAllowed = "move"; setTimeout(() => el.classList.add("lift")); });
for (const t of ["dragenter", "dragover"]) document.addEventListener(t, e => { if (!drag) return; unmark(); spot = dropAt(e); if (spot) { e.preventDefault(); e.dataTransfer.dropEffect = "move"; spot.el?.classList.add(spot.m); } });
document.addEventListener("drop", e => { if (!drag) return; e.preventDefault(); if (spot) { place(drag, spot.to, spot.ref, spot.m === "aft"); render(); } });
document.addEventListener("dragend", () => { drag = spot = null; unmark(); document.querySelector(".lift")?.classList.remove("lift"); });
document.addEventListener("input", e => {
  const t = e.target; if (t.dataset.md) { const [id, k] = t.dataset.md.split("/"), m = S.md[id]; k in m ? m[k] = t.value : m.f[k] = t.value; return fit(t); }
  if (t.id === "mw") { S.mw[here().a] = t.value; return; } if (t.id === "tellw") { S.add.say = t.value; return; } if (t.id === "wk") { S.wk.t = t.value; return; } if (t.id === "link" || t.id === "mq") { if (t.id === "link") S.add.link = t.value; else S.mq = t.value; if (!e.isComposing) render(); return; }
  if (t.id === "pfind") { S.pq = t.value; $("#past").innerHTML = past(here()); return; } if (t.id === "find") { S.q = t.value; $("#list").innerHTML = lists(here()); return; } if (t.matches(".name")) { here().p.title = t.value; $("#list .si.on .cut").textContent = t.value || "제목 없음"; return; }
  if (t.matches("textarea.bl")) { here().p.body[t.dataset.i] = t.value; fit(t); } if (t.id === "ask") conv(here()).draft = t.value; if (t.matches(".hash")) hash(t);
});
document.addEventListener("focusout", e => { if (e.target.id === "fname") setTimeout(named); if (e.target.id === "cname") setTimeout(cnamed); if (e.target.id === "tname") setTimeout(() => tnamed(true)); if (e.target.matches?.("textarea.bl")) setTimeout(() => { if (S.hash || document.activeElement?.matches("textarea.bl") || S.edit === null) return; S.edit = null; render(); }, 160); });
document.addEventListener("contextmenu", e => { const b = e.target.closest?.(".si, .cv")?.querySelector("[data-do=itemmenu], [data-do=convmenu]"); if (!b) return; e.preventDefault(); shutMenu(); act[b.dataset.do](b.dataset.v, { getBoundingClientRect: () => new DOMRect(e.clientX, e.clientY, 0, 0) }); });
document.addEventListener("keydown", e => {
  if ((e.metaKey || e.ctrlKey) && e.key === "\\") { e.preventDefault(); if (!act.side()) render(); return; }
  if (e.isComposing) return; const t = e.target;
  if (e.altKey && /^Arrow(Up|Down)$/.test(e.key) && t.closest?.("#list [data-drag]") && t.id !== "fname") { e.preventDefault(); const v = t.closest("[data-drag]").dataset.drag, x = itemOf(v), l = same(v, x), d = e.key === "ArrowUp" ? -1 : 1, y = l[l.indexOf(x) + d]; if (y) { place(v, x, y, d > 0); render(); document.querySelector(`[data-drag="${v}"] > :first-child`).focus(); } return; }
  if (S.hash) { const h = S.hash, d = { ArrowDown: 1, ArrowUp: -1 }[e.key]; if (d) { e.preventDefault(); h.i = (h.i + d + h.list.length) % h.list.length; return hashShow(); } if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); return hashPick(h.i); } }
  if (t.id === "fname" && (e.key === "Enter" || e.key === "Escape")) { if (e.key === "Escape") t.value = ""; return named(); }
  if (t.id === "cname" && (e.key === "Enter" || e.key === "Escape")) { if (e.key === "Escape") t.value = ""; return cnamed(); }
  if (e.key === "F2") return tname(e); if (t.id === "tname") { if (e.key === "Enter" || e.key === "Escape") tnamed(e.key === "Enter"); return; }
  if (t.id === "find" && e.key === "Escape") { S.q = ""; return render(); }
  if (e.key === "Escape") { if ($(".fpanel :popover-open")) return; if (S.menu) return shutMenu(); if (S.memo) { const d = lookup(S.memo.name).find(d => S.md[d.id]); if (d) { delete S.md[d.id]; return render(); } return shutMemo(1); } if (S.edit !== null) { S.edit = null; return render(); } if (S.fp) { S.fp = false; return render(); } if (S.chat && S.past) { S.past = false; render(); return $("#ask").focus(); } if (S.chat) return act.chat(); }
  if (t.id === "ask" && e.key === "Enter" && !e.shiftKey) { e.preventDefault(); return send(t.value); }
  if (t.matches(".name") && e.key === "Enter") { e.preventDefault(); S.edit = 0; S.caret = 0; return render(); }
  if (!t.matches("textarea.bl")) return; const b = here().p.body, i = +t.dataset.i, p = t.selectionStart;
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); const lead = b[i].match(/^- (\[[ x]\] )?/)?.[0] || ""; if (lead && b[i] === lead) { b[i] = ""; S.caret = 0; } else { const rest = b[i].slice(p), l = lead.replace("x", " "); b[i] = b[i].slice(0, p); b.splice(i + 1, 0, l + rest); S.edit = i + 1; S.caret = l.length; } render(); }
  else if (e.key === "Backspace" && !p && !t.selectionEnd && i && !b[i - 1].startsWith("|")) { e.preventDefault(); S.caret = b[i - 1].length; b[i - 1] += b[i]; b.splice(i, 1); S.edit = i - 1; render(); }
  else if (e.key === "ArrowUp" && i && !b[i - 1].startsWith("|")) { e.preventDefault(); S.edit--; S.caret = -1; render(); }
  else if (e.key === "ArrowDown" && i < b.length - 1 && !b[i + 1].startsWith("|")) { e.preventDefault(); S.edit++; S.caret = -1; render(); }
});
addEventListener("hashchange", () => { last(location.hash.slice(1)); S.edit = null; S.memo = null; S.mq = ""; S.just = []; S.wk = null; if (S.ft?.on) { S.ft.on = false; clearInterval(S.timer); } if (here().k === "memo" && here().a === "new") news.forEach(n => n.seen = true), S.notes = S.notes.filter(n => n.one); shutMenu(); if (S.phone || innerWidth < 900) S.side = false; if (S.play && here().k !== "s") act.play(S.play, { dataset: {} }); render(); });
S.caret = null; bundle(); render();
