// موقع Cloudflare الحقيقي (mobile/site) على هذا الجهاز للفحص: خادمه _worker.js كما هو، وقاعدة D1 من SQLite في الذاكرة،
// وملفاته الثابتة بعد بنائها.
//   node --no-warnings mobile/tests/cloud_host.mjs <مجلد-الموقع> [منفذ]
//   /_t?up=1&pc=<منفذ البرنامج>  «جهاز البرنامج يعمل»    /_t?adv=<ملّي ثانية>  يمضي الوقت
//   /_t?net=off|on               تُقطع السحابة            /_t?cut=<n>         ينقطع الرفع بعد n جزء
//   /_t?dump=1                   ما في القاعدة            /_t (POST)          أيوجد هذا النصّ فيها؟
import { DatabaseSync } from "node:sqlite";
import { createServer } from "node:http";
import { readFileSync, existsSync } from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

export class FakeD1 {
  constructor() { this.db = new DatabaseSync(":memory:"); this.writes = 0; }
  prepare(sql) {
    const db = this.db, self = this;
    const mk = (args) => ({
      _sql: sql, _args: args,
      bind: (...a) => mk(a),
      first: async () => db.prepare(sql).get(...args) ?? null,
      all: async () => ({ results: db.prepare(sql).all(...args) }),
      run: async () => { self.writes++; db.prepare(sql).run(...args); return { success: true }; },
    });
    return mk([]);
  }
  async batch(stmts) {
    this.db.exec("BEGIN");
    try {
      const out = stmts.map((s) => {
        if (!/^\s*SELECT/i.test(s._sql)) this.writes++;
        return { results: this.db.prepare(s._sql).all(...s._args), success: true };
      });
      this.db.exec("COMMIT");
      return out;
    } catch (e) { this.db.exec("ROLLBACK"); throw e; }
  }
}
export async function loadWorker(file) {
  return (await import("data:text/javascript;base64," + readFileSync(file).toString("base64"))).default;
}

const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".json": "application/json", ".png": "image/png" };

async function main(dir, port) {
  let adv = 0, up = false, pc = 0, net = true, cut = -1;
  const real = Date.now, rf = globalThis.fetch;
  Date.now = () => real() + adv;
  // جهاز البرنامج على الإنترنت (ts.net) هو منفذه على هذا الجهاز
  globalThis.fetch = (u, o) => {
    const m = String(u.url || u).match(/^https:\/\/[^/]+\.ts\.net(\/.*)$/);
    if (!m) return rf(u, o);
    return up ? rf("http://127.0.0.1:" + pc + m[1], o) : Promise.reject(new Error("down"));
  };
  const W = await loadWorker(path.join(dir, "_worker.js"));
  const DB = new FakeD1();
  const inc = JSON.parse(readFileSync(path.join(dir, "_routes.json"), "utf8")).include;
  const routed = (p) => inc.some((r) => (r.endsWith("/*") ? p.startsWith(r.slice(0, -1)) : p === r));
  const asset = (req) => {
    let p = new URL(req.url).pathname;
    if (p.endsWith("/")) p += "index.html";
    const f = path.join(dir, path.normalize(p));
    if (!f.startsWith(dir) || !existsSync(f) || path.basename(f).startsWith("_")) return new Response("404", { status: 404 });
    return new Response(readFileSync(f), { headers: { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream", "Cache-Control": "no-cache" } });
  };
  const env = { STATS: DB, ASSETS: { fetch: async (r) => asset(r) } };
  const log = [];
  const srv = createServer(async (q, s) => {
    const chunks = []; for await (const c of q) chunks.push(c);
    const body = Buffer.concat(chunks), url = new URL(q.url, "http://" + q.headers.host), P = url.searchParams;
    if (url.pathname === "/_t") {
      if (P.has("up")) up = P.get("up") === "1";
      if (P.has("pc")) pc = +P.get("pc");
      if (P.has("adv")) adv += +P.get("adv");
      if (P.has("net")) net = P.get("net") === "on";
      if (P.has("cut")) cut = +P.get("cut");
      const all = (t) => { try { return DB.db.prepare(t).all(); } catch { return []; } };
      const copies = all("SELECT * FROM mc_copy"), parts = all("SELECT id,gen,i,LENGTH(d) n FROM mc_part"), blobs = all("SELECT id,h,z,LENGTH(d) n FROM mc_blob").concat(all("SELECT id,h,z,LENGTH(d) n FROM mc_piece"));
      const text = body.length ? all("SELECT * FROM mc_part").concat(all("SELECT * FROM mc_blob"), all("SELECT * FROM mc_piece"), copies).some((r) => Object.values(r).some((v) => String(v).includes(body.toString()))) : null;
      s.writeHead(200, { "Content-Type": "application/json" });
      return s.end(JSON.stringify({ copies, parts, blobs, found: text, log: log.splice(0), writes: DB.writes }));
    }
    if (!net) return q.socket.destroy();
    const a = P.get("a") || "";
    if (url.pathname === "/api/m") {
      const up1 = a === "put" || a === "add";
      if (up1 && cut === 0) return q.socket.destroy();
      if (up1 && cut > 0) cut--;
      log.push(a);
    }
    const req = new Request(url, { method: q.method, headers: Object.entries(q.headers).filter(([k]) => !/^(host|connection|content-length|transfer-encoding)$/.test(k)), body: /^(GET|HEAD)$/.test(q.method) ? undefined : body });
    const r = routed(url.pathname) ? await W.fetch(req, env, { waitUntil() {} }) : asset(req);
    s.writeHead(r.status, Object.fromEntries(r.headers));
    s.end(Buffer.from(await r.arrayBuffer()));
  });
  srv.listen(port || 0, "127.0.0.1", () => console.log("cloud http://127.0.0.1:" + srv.address().port));
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) await main(path.resolve(process.argv[2]), +(process.argv[3] || 0));
