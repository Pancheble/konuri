/* filter 만들기. src/konuri/web/index.html과 web/conditions.py에 있는 것을 그대로 옮겼다.
   달라진 것은 넷이다. "상태" 항목이 늘었고, SQL은 접혀 있고, Claude에게 시키는 단추가 있고,
   + 단추는 채워 넣을 빈 줄만 더하고 목록을 저절로 열지 않는다.
   시안에는 서버가 없어서 SQL은 보기만 한다. */
const Flt = (() => {
  const LIVE = ["empty", "not_empty"], LIKE_OPS = [["empty", "비어 있음"], ["not_empty", "비어 있지 않음"]];
  const OPS = {
    state: [["=", "같음"], ["!=", "같지 않음"]],
    text: [["contains", "포함"], ["not_contains", "포함하지 않음"], ["=", "같음"], ["!=", "같지 않음"], ["starts", "시작하는 글"], ["ends", "끝나는 글"], ...LIKE_OPS],
    number: [["=", "="], ["!=", "≠"], [">", ">"], ["<", "<"], [">=", "≥"], ["<=", "≤"], ...LIKE_OPS],
    list: [["has", "포함"], ["not_has", "포함하지 않음"], ...LIKE_OPS],
    bool: [["=", "같음"], ["!=", "같지 않음"], ...LIKE_OPS],
  };
  const ANY = ["any", "다음 중 하나"];  // 값이 정해진 항목(상태, group)에서 여럿을 한 줄로 고른다
  const FIRST = { state: "=", text: "contains", number: ">=", list: "has", bool: "=" };
  /* 지금 raw의 key 전부(CONTRACT_VERSION 10, 점수와 tag는 ADR-0025에서 없어졌다). used는 "상태"로 보인다.
     화면에서 고르는 것(number, title)이 앞이고, 파일을 가리키는 것(name, node, file)은 뒤다 */
  const M = ["chatters", "chat_surge", "donations", "donation_amount", "loudness", "loudness_surge"];
  const COLS = [
    ["상태", "state", c => st(c), () => ["open", "used", "dropped"]], ["number", "number", c => c.n], ["title", "text", c => c.title], ["group", "text", c => c.group, s => uniq(s, c => [c.group])],
    ["people", "list", c => c.people, s => uniq(s, c => c.people)], ["highlight", "bool", c => !c.unsure], ["start", "number", c => c.start], ["end", "number", c => c.end], ["quote", "text", c => c.quote],
    ["sections.무슨 일", "text", c => c.what], ["sections.왜 재미있나", "text", c => c.why], ["sections.근거", "text", c => c.basis], ["sections.앞뒤", "text", c => c.around],
    ...M.map(m => [`measures.${m}`, "number", c => c.measures[m]]),
    ["unknown", "bool", () => false], ["candidate_links", "list", c => c.next], ["memory", "list", c => c.people], ["name", "text", c => c.name], ["link", "text", () => null], ["node", "text", c => `n${c.n}`], ["file", "text", c => `candidates/${c.name}.md`], ["lines.first", "number", c => c.first], ["lines.last", "number", c => c.last],
  ].map(([name, kind, of, values]) => ({ name, kind, of, values }));
  const short = n => n.startsWith("lines.") ? n : n.replace(/^[a-z]+\./, "");
  const uniq = (s, f) => [...new Set(src(s).cands.flatMap(f))], col = n => COLS.find(c => c.name === n), kindOf = c => col(c.column).kind;
  const BLANK = () => ({ column: null, op: "=", value: "" }), sorts = t => t.order.filter(o => o.column);
  const newTree = () => ({ where: { op: "and", items: [] }, order: [] });
  function clean(node) {  // 값을 아직 안 채운 조건과 빈 묶음은 걸지 않는다
    if (node.items) { const items = node.items.map(clean).filter(Boolean); return items.length ? { op: node.op, items } : null; }
    if (LIVE.includes(node.op)) return { column: node.column, op: node.op };
    const v = node.value; return v == null || v === "" || (Array.isArray(v) && !v.length) || (typeof v === "number" && !isFinite(v)) ? null : { ...node };
  }
  const opsOf = c => { const k = kindOf(c), o = OPS[k]; return k !== "list" && col(c.column).values ? o.flatMap(x => x[0] === "!=" ? [x, ANY] : [x]) : o; };
  const size = n => n ? n.items ? n.items.reduce((k, x) => k + size(x), 0) : 1 : 0;

  function hit(node, c) {
    if (node.items) return node.items[node.op === "or" ? "some" : "every"](x => hit(x, c));
    const v = col(node.column).of(c), w = node.value, t = String(v).toLowerCase(), q = String(w).toLowerCase(), none = v == null || v === "" || (Array.isArray(v) && !v.length);
    if (v == null && !/empty$/.test(node.op)) return false;
    return { empty: () => none, not_empty: () => !none, contains: () => t.includes(q), not_contains: () => !t.includes(q), starts: () => t.startsWith(q), ends: () => t.endsWith(q), has: () => w.some(x => v.includes(x)), not_has: () => !w.some(x => v.includes(x)),
      any: () => w.includes(v), "=": () => v === w, "!=": () => v !== w, ">": () => v > w, "<": () => v < w, ">=": () => v >= w, "<=": () => v <= w }[node.op]();
  }
  function run(tree, cands) {
    const w = clean(tree.where), out = cands.filter(c => !w || hit(w, c));
    return sorts(tree).length ? out.sort((a, b) => { for (const o of sorts(tree)) { const f = col(o.column).of, x = f(a), y = f(b), d = typeof x === "number" ? x - y : String(x).localeCompare(String(y)); if (d) return o.desc ? -d : d; } return 0; }) : out;
  }

  const lit = v => typeof v === "string" ? `'${v.replaceAll("'", "''")}'` : v === true ? "TRUE" : v === false ? "FALSE" : String(v), ident = n => /^[a-z_]+$/.test(n) && !["group", "end"].includes(n) ? n : `"${n}"`;
  function condSql({ column, op, value }) {
    const k = ident(column), no = op.startsWith("not_") ? "NOT " : "";
    if (op === "any") return column === "상태" ? `(${value.map(v => condSql({ column, op: "=", value: v })).join(" OR ")})` : `${k} IN (${value.map(lit).join(", ")})`;
    if (column === "상태") return op === "=" ? { open: "used IS NULL", used: "used = TRUE", dropped: "used = FALSE" }[value] : { open: "used IS NOT NULL", used: "used IS NOT TRUE", dropped: "used IS NOT FALSE" }[value];
    if (op.endsWith("empty")) return `${no}is_empty(${k})`;
    if (op.endsWith("has")) { const p = value.map(v => `${no}has(${k}, ${lit(v)})`).join(no ? " AND " : " OR "); return value.length > 1 ? `(${p})` : p; }
    const like = { contains: "%{}%", not_contains: "%{}%", starts: "{}%", ends: "%{}" }[op];
    if (like) return `${k} ${no}LIKE ${lit(like.replace("{}", () => value.replace(/[\\%_]/g, "\\$&")))} ESCAPE '\\'`;
    return op === "!=" && typeof value === "boolean" ? `${k} IS NOT ${lit(value)}` : `${k} ${op} ${lit(value)}`;
  }
  const groupSql = (g, root) => { const t = g.items.map(x => x.items ? groupSql(x) : condSql(x)).join(root ? `\n  ${g.op.toUpperCase()} ` : ` ${g.op.toUpperCase()} `); return root ? t : `(${t})`; };
  const sql = tree => { const w = clean(tree.where); return "SELECT *\nFROM candidates" + (w ? "\nWHERE " + groupSql(w, true) : "") + (sorts(tree).length ? "\nORDER BY " + sorts(tree).map(o => ident(o.column) + (o.desc ? " DESC" : "")).join(", ") : ""); };

  function sayCond(c) {
    const kind = kindOf(c), v = Array.isArray(c.value) ? c.value.join(c.op === "any" ? " 또는 " : ", ") : String(c.value), word = opsOf(c).find(([o]) => o === c.op)[1];
    if (LIVE.includes(c.op)) return `${short(c.column)}: ${word}`;
    if (kind === "number") return `${short(c.column)} ${word} ${v}`;
    return `${kind === "state" ? "" : short(c.column) + ": "}${v}${{ not_has: " 제외", not_contains: " 제외", "!=": " 아님", starts: "…" }[c.op] ?? ""}`;
  }
  function label(tree) {
    const say = x => x.items ? `(${x.items.map(say).join(x.op === "or" ? " 또는 " : ", ")})` : sayCond(x), long = t => [...t].length > 30;
    let w = clean(tree.where); if (w?.items.length === 1 && w.items[0].items) w = w.items[0];
    const all = w ? w.items.map(say) : [sorts(tree).length ? "정렬: " + sorts(tree).map(o => short(o.column)).join(", ") : "새 filter"], by = w?.op === "or" ? " 또는 " : ", ";
    let n = all.length; while (n > 1 && long(all.slice(0, n).join(by))) n--;  // 길면 괄호 중간이 아니라 조건 단위로 줄인다
    const t = all.slice(0, n).join(by); return long(t) ? [...t].slice(0, 29).join("") + "…" : n < all.length ? t + " …" : t;
  }
  const pill = tree => { const n = size(clean(tree.where)); return [n && `조건 ${n}개`, sorts(tree).length && "정렬"].filter(Boolean).join(", "); };

  /* 화면 */
  function el(tag, attrs = {}, ...kids) { const e = document.createElement(tag); for (const [k, v] of Object.entries(attrs)) k.includes("-") || k === "role" ? e.setAttribute(k, v) : e[k] = v; e.append(...kids); return e; }
  const icon = (n, z) => { const t = document.createElement("template"); t.innerHTML = ic(n, z); return t.content.firstElementChild; };
  function menuOn(button, fill, width = 220) {
    const menu = el("div", { className: "mn", popover: "auto" }); menu.style.width = width + "px";
    menu.onbeforetoggle = e => { if (e.newState !== "open") return; menu.replaceChildren(); fill(menu); const r = button.getBoundingClientRect(), under = innerHeight - r.bottom - 22, up = under < 220 && r.top > under;
      menu.style.left = Math.max(8, Math.min(r.left, innerWidth - width - 8)) + "px"; menu.style.top = up ? "auto" : r.bottom + 6 + "px"; menu.style.bottom = up ? innerHeight - r.top + 6 + "px" : "auto"; menu.style.maxHeight = (up ? r.top - 22 : under) + "px"; };
    menu.ontoggle = e => { if (e.newState === "open" && !menu.querySelector(".look")) menu.querySelector('.mi[aria-checked="true"], .mi')?.focus(); };  // 찾기가 없는 목록도 위아래 키로 고른다
    button.popoverTargetElement = menu; return menu;
  }
  function choices(menu, items, { find, many = false } = {}) {
    const box = el("div");
    const draw = (word = "") => box.replaceChildren(...items.filter(i => i.label.toLowerCase().includes(word.toLowerCase())).map(i => {
      const b = el("button", { className: "mi", role: many ? "checkbox" : "menuitemradio", "aria-checked": !!i.on });
      if (many) b.append(el("div", { className: "tick" }, icon("check", 14)));
      if (i.state) { const t = el("span", { className: "dotbox" }); t.innerHTML = dot(i.label); b.append(t); }
      b.append(el("span", { className: "lb" }, i.label)); if (i.sub) b.append(el("small", {}, i.sub)); if (!many) b.append(icon("check", 16));
      b.onclick = () => { if (many) { i.on = !i.on; b.setAttribute("aria-checked", i.on); } else menu.hidePopover(); i.pick(i.on); };
      return b;
    }));
    if (find && items.length > 8) menu.append(el("label", { className: "look" }, icon("find", 16), el("input", { placeholder: find, autofocus: true, "aria-label": find, oninput: e => { draw(e.target.value); if (!box.children.length) box.append(el("p", {}, "맞는 것이 없어요")); } })));
    menu.onkeydown = e => {
      const all = [...box.querySelectorAll(".mi")], at = all.indexOf(document.activeElement), step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
      if (step) { e.preventDefault(); all[at < 0 ? step > 0 ? 0 : all.length - 1 : (at + step + all.length) % all.length]?.focus(); }
      else if (e.key === "Enter" && !e.isComposing && at < 0) { e.preventDefault(); all[0]?.click(); }
    };
    menu.append(box); draw();
  }

  let tree, change, box, sqlOpen = false;
  const edit = (f, focus) => { f(); paint(); if (focus) box.querySelector(`[data-id="${focus}"]`)?.focus(); change(); };
  const cell = (id, text, cls, fill, width) => { const b = el("button", { className: "cb " + cls, "data-id": id }, el("span", { className: "cut" }, text), icon("down", 14)); return [b, menuOn(b, fill, width)]; };
  const columnItems = (pick, now, sortable) => COLS.filter(c => !sortable || c.kind !== "list" && c.kind !== "state").map(c => ({ label: short(c.name), sub: c.name === short(c.name) ? "" : c.name.split(".")[0], on: c.name === now, pick: () => pick(c.name) }));
  const valuesOf = c => col(c).values?.(here().s);
  const blankCond = column => { const kind = col(column).kind; return { column, op: kind === "text" && valuesOf(column)?.length ? "=" : FIRST[kind], value: kind === "list" ? [] : "" }; };
  const cross = (name, onclick) => el("button", { className: "ic", "aria-label": name, onclick }, icon("x", 16));
  function valueCell(cond, id) {
    const kind = kindOf(cond), none = " none", known = valuesOf(cond.column); if (LIVE.includes(cond.op)) return [];
    const one = (all, opt) => cell(id, cond.value === "" ? "값 고르기" : String(cond.value), "val" + (cond.value === "" ? none : ""), m => choices(m, all.map(v => ({ label: String(v), state: kind === "state", on: cond.value === v, pick: () => edit(() => cond.value = v, id) })), opt));
    if (kind === "bool") return one([true, false]);
    if ((kind === "list" || cond.op === "any") && known) {
      const text = () => { const v = cond.value, t = v.join(", "); return t.length > 10 && v.length > 1 ? `${v[0]} 외 ${v.length - 1}` : t || "값 고르기"; };
      const [b, m] = cell(id, text(), "val" + (cond.value.length ? "" : none), menu => choices(menu, [...new Set([...known ?? [], ...cond.value])].map(v => ({ label: v, state: kind === "state", on: cond.value.includes(v), pick: on => { cond.value = on ? [...cond.value, v] : cond.value.filter(x => x !== v); b.firstChild.textContent = text(); b.classList.toggle("none", !cond.value.length); change(); } })), { find: "값 찾기", many: true }));
      return [b, m];
    }
    if (kind === "state") return one(known);
    if (kind === "text" && /^!?=$/.test(cond.op) && known?.length) return one([...new Set([...known, cond.value])].filter(Boolean), { find: "값 찾기" });
    const nums = kind === "number" ? src(here().s).cands.map(col(cond.column).of).filter(v => v != null) : [], span = nums.length ? `${Math.min(...nums)}~${Math.max(...nums)}` : "값";
    const input = el("input", { className: "cb val", type: kind === "number" ? "number" : "text", step: "any", placeholder: span, "aria-label": "값", "data-id": id, value: Array.isArray(cond.value) ? cond.value[0] ?? "" : cond.value });
    input.oninput = () => { cond.value = kind === "list" ? input.value ? [input.value] : [] : kind === "number" && input.value !== "" ? Number(input.value) : input.value; change(); };
    return [input];
  }
  // 첫 줄 말고는 어디서나 바꿀 수 있다. 한 블록은 그리고와 또는 가운데 하나만 쓰므로 하나를 바꾸면 같은 블록이 다 바뀐다
  const joiner = (g, i, id) => !i ? [el("span", {}, "조건")]
    : cell(id, g.op === "or" ? "또는" : "그리고", "join", m => choices(m, [["and", "그리고"], ["or", "또는"]].map(([op, t]) => ({ label: t, on: g.op === op, pick: () => edit(() => g.op = op, id) }))), 120);
  const locked = (text, cls) => el("button", { className: "cb none " + cls, disabled: true }, el("span", { className: "cut" }, text), icon("down", 14));
  function groupRows(g, path, gone, wipe) {
    const out = g.items.flatMap((item, i) => {
      const id = path + i, drop = () => edit(() => { g.items.splice(i, 1); if (!g.items.length) gone?.(); });
      if (item.items) return [el("div", { className: "rw gr" }, ...joiner(g, i, id + "j"), el("div", { className: "group" }, ...groupRows(item, id + ".", () => g.items.splice(i, 1), drop)))];
      const pickCol = c => edit(() => Object.assign(item, blankCond(c)), id + "v"), kind = item.column && kindOf(item);
      return [el("div", { className: "rw" }, ...joiner(g, i, id + "j"),
        ...cell(id + "c", item.column ? short(item.column) : "항목 고르기", item.column ? "" : "none", m => choices(m, columnItems(pickCol, item.column), { find: "항목 찾기" }), 240),
        ...(kind ? [...cell(id + "o", opsOf(item).find(([o]) => o === item.op)[1], "op", m => choices(m, opsOf(item).map(([op, t]) => ({ label: t, on: op === item.op, pick: () => edit(() => { item.op = op; const v = [item.value ?? []].flat(); item.value = kind === "list" || op === "any" ? v.filter(x => x !== "") : v[0] ?? ""; }, id + "v") })))), ...valueCell(item, id + "v")]
          : [locked("같음", "op"), locked("값 고르기", "val")]), cross("조건 지우기", drop))];
    });
    const row = el("div", { className: "rw" }, el("button", { className: "ad", "data-id": path + "add", onclick: () => edit(() => g.items.push(BLANK()), `${path}${g.items.length}c`) }, "+ 조건"));
    if (wipe) row.append(el("button", { className: "ad wipe", onclick: wipe }, "논리 지우기"));  // ×는 언제나 그 줄 하나만 지운다
    // 논리는 둘 이상을 묶는 괄호라 빈 줄 둘로 시작한다. 그래야 안쪽의 "또는"이 처음부터 보인다
    if (!path) row.append(el("button", { className: "ad", "data-id": "logic", onclick: () => edit(() => g.items.push({ op: g.op === "or" ? "and" : "or", items: [BLANK(), BLANK()] }), `${g.items.length}.0c`) }, "+ 논리"),
      el("button", { className: "ic ai", "data-do": "askflt", "aria-label": "Claude에게 말로 시키기", title: "말로 시키기" }, icon("ai", 16)));
    return [...out, row];
  }
  function orderRows(order) {
    const rows = order.map((o, i) => el("div", { className: "rw" }, el("span", {}, i ? "그다음" : "정렬"),
      ...cell(`s${i}c`, o.column ? short(o.column) : "항목 고르기", o.column ? "" : "none", m => choices(m, columnItems(c => edit(() => o.column = c, `s${i}c`), o.column, true), { find: "항목 찾기" }), 240),
      ...cell(`s${i}d`, o.desc ? "내림차순" : "오름차순", "op", m => choices(m, [[false, "오름차순"], [true, "내림차순"]].map(([d, t]) => ({ label: t, on: o.desc === d, pick: () => edit(() => o.desc = d, `s${i}d`) })))),
      cross("정렬 지우기", () => edit(() => order.splice(i, 1)))));
    return [...rows, el("div", { className: "rw" }, el("button", { className: "ad", "data-id": "sadd", onclick: () => edit(() => order.push({ column: null, desc: false }), `s${order.length}c`) }, "+ 정렬"))];
  }
  function paint() {
    const fold = el("button", { className: "ad sql", "aria-expanded": sqlOpen, onclick: () => { sqlOpen = !sqlOpen; paint(); box.querySelector(".sql").focus(); box.querySelector("pre")?.scrollIntoView({ block: "nearest" }); } }, "SQL", el("span", { className: "ch" }, icon("fold", 14)));
    box.replaceChildren(el("div", {}, ...groupRows(tree.where, "")), el("div", { className: "order" }, ...orderRows(tree.order)), el("div", { className: "order" }, fold, ...(sqlOpen ? [el("pre", {}, sql(tree))] : [])));
  }
  return {
    newTree, clean, size, run, label, pill, sql,
    mount(slot, t, onchange) { tree = t; change = () => { onchange(); const p = box.querySelector("pre"); if (p) p.textContent = sql(tree); }; box = el("div", { className: "fpanel", role: "dialog", "aria-label": "filter 조건" }); paint(); slot.replaceWith(box); },
  };
})();
