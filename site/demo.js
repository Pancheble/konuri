// 체험판: konuri web의 화면(index.html)은 그대로 두고, 서버에 묻는 fetch만 여기서 대신 답한다.
// 보기는 미리 만든 파일로, filter는 브라우저 안의 파이썬(제품의 코드 그대로)으로 답한다.
(() => {  // index.html과 이름이 겹치지 않게 가둔다
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const real = window.fetch.bind(window), data = real("data.json").then((r) => r.json());
const say = (body, status = 200) => new Response(typeof body === "string" ? body : JSON.stringify(body), { status });

let python = null;
function wake() {  // filter를 처음 만들 때만 받는다. 못 받으면 까닭을 알리고, 다음에 다시 받아 본다
  return python ??= (async () => {
    const note = document.getElementById("demowait");
    note.hidden = false;
    try {
      const file = (name) => real(name).then((r) => { if (!r.ok) throw new Error(name); return r; });
      await new Promise((onload, onerror) => document.head.append(Object.assign(document.createElement("script"), { src: PYODIDE + "pyodide.js", onload, onerror })));
      const [py, app, boot] = await Promise.all([loadPyodide({ indexURL: PYODIDE }), file("app.zip").then((r) => r.arrayBuffer()), file("boot.py").then((r) => r.text())]);
      py.unpackArchive(app, "zip");
      py.runPython(boot);
      return py.globals.get("ask");
    } catch (e) {
      python = null;
      console.error(e);
      throw new Error("filter를 준비하지 못했어요. 인터넷 연결을 확인해 주세요.");
    } finally { note.hidden = true; }
  })();
}

const FILES = {
  "/api/sources": async () => [(await data).source],
  "/api/finds": async () => [],
  "/api/notices": async () => ({ batches: [], dot: false, notices: [], upto: null }),  // memory는 #240에서 넣는다
  "/api/cards": async () => ({ places: [] }),
  "/api/raw": () => real("raw.json").then((r) => r.text()),
  "/api/columns": async () => (await data).columns,
  "/api/video": async () => ({ kind: "none", error: "지어낸 방송이라 영상은 없어요." }),
  "/api/filters": async () => python ? null : [],
  "/api/comments": async () => python ? null : [],  // 화면을 열 때마다 묻는다. 파이썬을 받게 하지 않는다
  "/api/pages": async () => python ? null : [],
  "/api/marks": async () => python ? null : [],
  "/api/side": async () => python ? null : Object.fromEntries(["source", "page"].map((k) => [k, { folders: [], folder: {}, order: [] }])),
  "/api/lines": async (q) => {
    const rows = (await data)[q.file];
    return q.ranges ? q.ranges.split(",").flatMap((r) => { const [a, b] = r.split("-"); return rows.slice(a - 1, b); }) : rows;
  },
};
window.fetch = async (path, init = {}) => {
  if (typeof path !== "string" || !path.startsWith("/api/")) return real(path, init);  // Pyodide도 fetch를 쓴다
  const url = new URL(path, "http://x"), method = init.method ?? "GET", q = Object.fromEntries(url.searchParams);
  const known = method === "GET" && FILES[url.pathname] && await FILES[url.pathname](q);
  if (known) return say(known);
  try {
    const ask = await wake();
    const [status, text] = JSON.parse(ask(method, url.pathname, init.body ?? JSON.stringify(q)));
    return say(text, status);
  } catch (e) { return say({ error: e.message }, 400); }
};

document.head.append(Object.assign(document.createElement("style"), { textContent: `
  #fab, #askfilter { display: none; }  /* 채팅은 editor의 Claude Code가 있어야 한다 */
  .sfoot { display: none; }  /* 설정의 memory는 아직 싣지 않았다(#240) */
  #demowait { position: fixed; left: 50%; bottom: 24px; transform: translateX(-50%); padding: 8px 16px; border-radius: 16px; background: var(--ink); color: #fff; z-index: 9; }
  #demoask { max-width: 360px; padding: 24px; border: 0; border-radius: 16px; box-shadow: 0 12px 40px rgba(0,0,0,.18); }
  #demoask::backdrop { background: rgba(0,0,0,.2); }
  #demoask b { font-size: 17px; font-weight: 600; } #demoask p { margin: 6px 0 20px; color: #515154; word-break: keep-all; }
  #demoask div { display: flex; align-items: center; gap: 16px; }
  #demoask a { padding: 10px 20px; border-radius: 20px; background: var(--blue); color: #fff; text-decoration: none; }` }));

// index.html의 script가 다 돈 뒤에 부른다.
window.demoReady = () => {
  const add = (html) => document.body.insertAdjacentHTML("beforeend", html);
  add('<div id="demowait" role="status" hidden>filter를 준비하고 있어요. 처음 한 번만 걸려요.</div>');
  add(`<dialog id="demoask"><b>찾기는 내 컴퓨터에서 해요</b><p>여기는 이미 다 찾은 지어낸 방송을 눌러 보는 곳이에요. 내 방송을 찾으려면 konuri를 설치해 주세요.</p><div><a href="../#install" target="_top">설치 방법</a><button class="link" onclick="this.closest('dialog').close()">닫기</button></div></dialog>`);
  openNew = () => document.getElementById("demoask").showModal();
  // 저장할 컴퓨터의 폴더가 없다. 결과를 내려받게 한다
  document.getElementById("write").onclick = async () => {
    const t = at; await settle(t); if (t.err || !t.good) return;
    const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(new Blob([t.good.text], { type: "application/json" })), download: `${labelOf(t)}.json` });
    a.click(); URL.revokeObjectURL(a.href);
  };
  onbeforeunload = null;  // 여기서 만든 filter는 남지 않는다
};
})();
