/* ÀUR — إحصاءات الاستخدام: خادمٌ صغير يعمل مع الموقع نفسه على Cloudflare، وقاعدةٌ مستقلة
 * (D1 باسم الربط STATS) — لا علاقة له بسحابة Supabase ولا يستهلك شيئاً من مساحتها.
 *
 *   POST /api/p        ← التطبيق يرسل في الخلفية رسالةً صغيرة: معرّفٌ عشوائي للتثبيت (لا يدلّ على
 *                        صاحبه)، الإصدار، المنصة، عدد مرات الفتح منذ آخر رسالة، وهل ينتظره تحديث.
 *                        لا أسماء ولا أرقام ولا فواتير ولا موقع، ولا يُحفظ عنوان IP.
 *   GET  /stats        ← لوحة المالك (كلمة مرور) · /stats/data أرقامها · /stats/login · /stats/logout ·
 *                        /stats/pass (تغيير كلمة المرور).
 *   /api/m و/m/        ← رابط المدير في برنامج الكمبيوتر: نسخةٌ واحدة مشفّرة (انظر mcCopy أدناه).
 * وكل مسارٍ غير هذه لا يصل إلى هنا أصلاً (_routes.json) فيبقى الموقع ملفاتٍ ثابتة كما كان.
 * الأيام بتوقيت الرياض.
 */

const TZ_MS = 3 * 3600 * 1000;                  // الرياض UTC+3 (بلا توقيت صيفي)
const DAY_MS = 86400000;
const PLATS = ["android", "play", "ios", "web", "trial"];
const PING_MAX = 600;
const COOKIE = "aur_s";
const SESSION_DAYS = 30;
const MAX_FAILS = 10;                           // محاولات دخولٍ خاطئة لكل عنوانٍ في اليوم
const ITER = 10000;
// كلمة المرور الأولى أُعطيت للمالك وحده؛ هنا بصمتها فقط. وتغييرها من اللوحة يحفظ بصمةً جديدة في القاعدة.
const INITIAL_PASS = "p2$10000$0PFcXXwpmlXWSbGzBrY7Xg==$4E9FUn40wh2o2QhvbCSFv/2K+LwV83dJq5L22zKC1XM=";

// نصّ اللوحة في المتصفح (mobile/site/stats_dash.js) — يضعه build_site.py هنا عند بناء الموقع
const DASH_JS = "/*DASH_JS*/";

const SCHEMA = [
  `CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY, plat TEXT, fresh INTEGER, first_day TEXT,
     last_day TEXT, first_ver TEXT, ver TEXT, opens INTEGER DEFAULT 0, updates INTEGER DEFAULT 0,
     waiting INTEGER DEFAULT 0, last_ts INTEGER)`,
  `CREATE TABLE IF NOT EXISTS daily(day TEXT PRIMARY KEY, active INTEGER DEFAULT 0, opens INTEGER DEFAULT 0,
     new INTEGER DEFAULT 0, upd INTEGER DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS act(p TEXT, id TEXT, PRIMARY KEY(p, id)) WITHOUT ROWID`,
  `CREATE TABLE IF NOT EXISTS updates(id TEXT, day TEXT, from_ver TEXT, to_ver TEXT)`,
  `CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT)`,
  `CREATE TABLE IF NOT EXISTS sess(h TEXT PRIMARY KEY, exp INTEGER)`,
  `CREATE TABLE IF NOT EXISTS fails(k TEXT PRIMARY KEY, n INTEGER, exp INTEGER)`,
];

// ── أيام وأسابيع (الأسبوع يبدأ الأحد) وإصدارات ──
const dayOf = (ms) => new Date(ms + TZ_MS).toISOString().slice(0, 10);
const addDays = (d, n) => new Date(Date.parse(d + "T00:00:00Z") + n * DAY_MS).toISOString().slice(0, 10);
function weekKey(d) {
  const t = Date.parse(d + "T00:00:00Z");
  return new Date(t - new Date(t).getUTCDay() * DAY_MS).toISOString().slice(0, 10);
}
function verCmp(a, b) {
  const x = String(a || "").split(".").map((n) => parseInt(n, 10) || 0);
  const y = String(b || "").split(".").map((n) => parseInt(n, 10) || 0);
  for (let i = 0; i < Math.max(x.length, y.length); i++) {
    const d = (x[i] || 0) - (y[i] || 0);
    if (d) return d > 0 ? 1 : -1;
  }
  return 0;
}

async function withSchema(db, fn) {
  try {
    return await fn();
  } catch (e) {
    if (!/no such table/i.test(String(e && e.message))) throw e;
    await db.batch([...SCHEMA, ...MC_SCHEMA].map((s) => db.prepare(s)));
    return await fn();
  }
}

// ── الاستقبال من التطبيق ──
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
  "Access-Control-Max-Age": "86400",
};

async function ping(request, env) {
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: CORS });
  if (request.method !== "POST") return new Response("", { status: 405, headers: CORS });
  const db = env.STATS;
  if (!db) return new Response("", { status: 503, headers: CORS });
  const raw = await request.text();
  if (raw.length > PING_MAX) return new Response("", { status: 413, headers: CORS });
  let b;
  try { b = JSON.parse(raw) || {}; } catch (e) { return new Response("", { status: 400, headers: CORS }); }
  const id = String(b.i || ""), ver = String(b.v || ""), plat = String(b.p || "");
  if (!/^[a-z0-9-]{16,40}$/i.test(id) || !/^[0-9]{1,4}(\.[0-9]{1,5}){0,3}$/.test(ver) || !PLATS.includes(plat)) {
    return new Response("", { status: 400, headers: CORS });
  }
  const opens = Math.max(0, Math.min(200, parseInt(b.o, 10) || 0));
  const fresh = b.n ? 1 : 0, wait = b.r ? 1 : 0;
  const now = Date.now(), d = dayOf(now), w = "W" + weekKey(d), m = "M" + d.slice(0, 7);
  await withSchema(db, async () => {
    const row = await db.prepare("SELECT ver, last_day FROM devices WHERE id=?").bind(id).first();
    const daily = (active, nw, upd) => db.prepare(
      "INSERT INTO daily(day,active,opens,new,upd) VALUES(?,?,?,?,?) ON CONFLICT(day) DO UPDATE SET " +
      "active=active+excluded.active, opens=opens+excluded.opens, new=new+excluded.new, upd=upd+excluded.upd",
    ).bind(d, active, opens, nw, upd);
    const act = (p) => db.prepare("INSERT OR IGNORE INTO act(p,id) VALUES(?,?)").bind(p, id);
    const st = [];
    if (!row) {
      st.push(db.prepare(
        "INSERT INTO devices(id,plat,fresh,first_day,last_day,first_ver,ver,opens,updates,waiting,last_ts) " +
        "VALUES(?,?,?,?,?,?,?,?,0,?,?) ON CONFLICT(id) DO NOTHING",
      ).bind(id, plat, fresh, d, d, ver, ver, opens, wait, now));
      st.push(daily(1, fresh, 0), act(w), act(m));
    } else {
      const last = String(row.last_day || "");
      const upd = verCmp(ver, row.ver) > 0 ? 1 : 0;
      if (upd) {
        st.push(db.prepare("INSERT INTO updates(id,day,from_ver,to_ver) VALUES(?,?,?,?)").bind(id, d, row.ver, ver));
      }
      st.push(db.prepare(
        "UPDATE devices SET plat=?, last_day=?, ver=?, opens=opens+?, updates=updates+?, waiting=?, last_ts=? WHERE id=?",
      ).bind(plat, d, ver, opens, upd, wait, now, id));
      st.push(daily(last === d ? 0 : 1, 0, upd));
      if (!last || "W" + weekKey(last) !== w) st.push(act(w));
      if (last.slice(0, 7) !== d.slice(0, 7)) st.push(act(m));
    }
    await db.batch(st);
  });
  return new Response('{"ok":1}', {
    status: 200, headers: { ...CORS, "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

// ── كلمة المرور والجلسة ──
const enc = new TextEncoder();
const b64 = (u8) => btoa(String.fromCharCode(...u8));
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const hex = (u8) => [...u8].map((x) => x.toString(16).padStart(2, "0")).join("");
const randHex = (n) => hex(crypto.getRandomValues(new Uint8Array(n)));
async function sha256hex(s) { return hex(new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(s)))); }
async function pbkdf2(pw, salt, iter) {
  const k = await crypto.subtle.importKey("raw", enc.encode(pw), "PBKDF2", false, ["deriveBits"]);
  return new Uint8Array(await crypto.subtle.deriveBits({ name: "PBKDF2", hash: "SHA-256", salt, iterations: iter }, k, 256));
}
function same(a, b) {
  if (a.length !== b.length) return false;
  let r = 0;
  for (let i = 0; i < a.length; i++) r |= a[i] ^ b[i];
  return r === 0;
}
async function checkPass(pw, stored) {
  const [tag, it, s, h] = String(stored || "").split("$");
  if (tag !== "p2" || !(+it > 0)) return false;
  try { return same(await pbkdf2(pw, unb64(s), +it), unb64(h)); } catch (e) { return false; }
}
async function makePass(pw) {
  const salt = crypto.getRandomValues(new Uint8Array(16));
  return `p2$${ITER}$${b64(salt)}$${b64(await pbkdf2(pw, salt, ITER))}`;
}
async function storedPass(db) {
  const r = await db.prepare("SELECT v FROM meta WHERE k='pw'").first();
  return (r && r.v) || INITIAL_PASS;
}
function cookieOf(request, name) {
  for (const p of (request.headers.get("Cookie") || "").split(/;\s*/)) {
    const i = p.indexOf("=");
    if (i > 0 && p.slice(0, i) === name) return p.slice(i + 1);
  }
  return "";
}
async function session(request, db) {
  const t = cookieOf(request, COOKIE);
  if (!/^[0-9a-f]{64}$/.test(t)) return null;
  const h = await sha256hex(t);
  const r = await db.prepare("SELECT exp FROM sess WHERE h=?").bind(h).first();
  return r && r.exp > Date.now() ? h : null;
}
function sameOrigin(request, url) {
  const o = request.headers.get("Origin"), site = request.headers.get("Sec-Fetch-Site");
  if (site && site !== "same-origin" && site !== "none") return false;
  // «null»: متصفحٌ يُخفي الأصل — يُقبل فقط إن شهد المتصفح نفسه أن الطلب من الصفحة ذاتها
  if (o === "null") return site === "same-origin";
  return !o || o === url.origin;
}

// ── الصفحات ──
const NOCACHE = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow" };
function page(html, status, nonce, extra) {
  return new Response(html, {
    status: status || 200,
    headers: {
      "Content-Type": "text/html; charset=utf-8", ...NOCACHE,
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:; connect-src 'self'; " +
        "form-action 'self'; base-uri 'none'; frame-ancestors 'none'" + (nonce ? `; script-src 'nonce-${nonce}'` : ""),
      "X-Frame-Options": "DENY", "Referrer-Policy": "same-origin", "X-Content-Type-Options": "nosniff",
      ...(extra || {}),
    },
  });
}
function json(obj, status, extra) {
  return new Response(JSON.stringify(obj), {
    status: status || 200, headers: { "Content-Type": "application/json; charset=utf-8", ...NOCACHE, ...(extra || {}) },
  });
}
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const CSS = `
:root{color-scheme:light;--bg:#f4f3ef;--surface:#fcfcfb;--line:#e4e3de;--grid:#ebeae6;--text:#0b0b0b;--text2:#52514e;
--muted:#77766f;--accent:#2a78d6;--accent-wash:rgba(42,120,214,.10);--danger:#d03b3b;--ok:#0a7d0a;--chip:#efeee9}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--bg:#121211;--surface:#1a1a19;
--line:#2e2e2b;--grid:#272725;--text:#f0efec;--text2:#c3c2b7;--muted:#9b9a92;--accent:#3987e5;
--accent-wash:rgba(57,135,229,.14);--danger:#e66767;--ok:#3ec43e;--chip:#262624}}
:root[data-theme="dark"]{color-scheme:dark;--bg:#121211;--surface:#1a1a19;--line:#2e2e2b;--grid:#272725;--text:#f0efec;
--text2:#c3c2b7;--muted:#9b9a92;--accent:#3987e5;--accent-wash:rgba(57,135,229,.14);--danger:#e66767;--ok:#3ec43e;--chip:#262624}
*{box-sizing:border-box}html,body{margin:0}
body{background:var(--bg);color:var(--text);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif}
button,input{font:inherit;color:inherit}
.wrap{max-width:1180px;margin:0 auto;padding:16px}
.top{display:flex;gap:12px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-bottom:14px}
.top h1{font-size:20px;margin:0}.sub{margin:2px 0 0;color:var(--muted);font-size:13px}
.acts{display:flex;gap:8px;flex-wrap:wrap}.acts form{margin:0}
.btn{border:1px solid var(--line);background:var(--surface);border-radius:10px;padding:7px 12px;cursor:pointer}
.btn:hover{border-color:var(--muted)}.btn.pri{background:var(--accent);border-color:var(--accent);color:#fff}
h2{font-size:15px;margin:22px 0 10px;color:var(--text2);font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}
.tile{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:12px 14px;min-width:0}
.tile .l{color:var(--text2);font-size:13px}.tile .v{font-size:26px;font-weight:650;margin-top:2px;font-variant-numeric:tabular-nums}
.tile .h{color:var(--muted);font-size:12px;margin-top:2px}
.tag{display:inline-block;font-size:11px;color:var(--text2);background:var(--chip);border-radius:6px;padding:0 6px;margin-inline-start:6px;vertical-align:1px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,520px),1fr));gap:12px}
.card{background:var(--surface);border:1px solid var(--line);border-radius:14px;padding:14px;min-width:0}
.card .hd{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;margin-bottom:6px}
.card h3{font-size:15px;margin:0}.card .note{color:var(--muted);font-size:12px;margin:0 0 6px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:9px;overflow:hidden}
.seg button{border:0;background:transparent;padding:4px 10px;cursor:pointer;color:var(--text2);font-size:13px}
.seg button[aria-pressed="true"]{background:var(--chip);color:var(--text);font-weight:600}
.chart{position:relative;min-height:60px}.chart svg{display:block;width:100%;overflow:visible}
.chart .empty{color:var(--muted);font-size:13px;padding:28px 0;text-align:center}
.tip{position:absolute;pointer-events:none;background:var(--surface);border:1px solid var(--line);border-radius:9px;
padding:6px 9px;font-size:12px;box-shadow:0 4px 14px rgba(0,0,0,.12);white-space:nowrap;z-index:2;display:none}
.tip b{font-size:14px}
.hb{display:grid;grid-template-columns:minmax(90px,auto) 1fr auto;gap:6px 10px;align-items:center;font-size:13px}
.hb .k{color:var(--text2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hb .tr{height:16px;position:relative}.hb .bar{position:absolute;inset-block:0;inset-inline-start:0;background:var(--accent);
border-start-end-radius:4px;border-end-end-radius:4px;min-width:2px}
.hb .n{font-variant-numeric:tabular-nums;color:var(--text)}
details.tbl{margin-top:8px}details.tbl summary{cursor:pointer;color:var(--muted);font-size:12px}
table{border-collapse:collapse;width:100%;font-size:13px;margin-top:6px}
td,th{border-bottom:1px solid var(--grid);padding:4px 6px;text-align:start}th{color:var(--text2);font-weight:600}
td.num,th.num{text-align:end;font-variant-numeric:tabular-nums}
.tblwrap{max-height:260px;overflow:auto}
.muted{color:var(--muted)}.err{color:var(--danger)}.okm{color:var(--ok)}
.login{max-width:360px;margin:12vh auto;background:var(--surface);border:1px solid var(--line);border-radius:16px;padding:22px}
.login h1{font-size:19px;margin:0 0 4px}.login p{margin:0 0 14px;color:var(--muted);font-size:13px}
.fld{display:block;margin-bottom:10px}.fld span{display:block;font-size:13px;color:var(--text2);margin-bottom:4px}
.fld input{width:100%;padding:9px 11px;border:1px solid var(--line);border-radius:10px;background:var(--bg)}
dialog{border:1px solid var(--line);border-radius:16px;background:var(--surface);color:var(--text);padding:18px;width:min(92vw,380px)}
dialog::backdrop{background:rgba(0,0,0,.35)}
.foot{color:var(--muted);font-size:12px;margin:22px 0 8px;line-height:1.7}
`;

function shell(title, body, nonce, script) {
  return `<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">` +
    `<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">` +
    `<meta name="color-scheme" content="light dark"><title>${esc(title)}</title><style>${CSS}</style></head>` +
    `<body>${body}${script ? `<script nonce="${nonce}">${script}</script>` : ""}</body></html>`;
}

function loginPage(msg, status) {
  const body = `<form class="login" method="post" action="/stats/login" autocomplete="on">
<h1>لوحة إحصاءات ÀUR</h1><p>للمالك فقط.</p>
<label class="fld"><span>كلمة المرور</span><input type="password" name="pw" autocomplete="current-password" required autofocus></label>
${msg ? `<p class="err" role="alert">${esc(msg)}</p>` : ""}
<button class="btn pri" type="submit" style="width:100%">دخول</button></form>`;
  return page(shell("إحصاءات ÀUR", body), status || 200);
}

function dashPage() {
  const nonce = randHex(16);
  const body = `<div class="wrap">
<header class="top"><div><h1>إحصاءات ÀUR</h1><p class="sub" id="asof">جارٍ التحميل…</p></div>
<div class="acts"><button class="btn" id="reload" type="button">تحديث</button>
<button class="btn" id="pwbtn" type="button">كلمة المرور</button>
<form method="post" action="/stats/logout"><button class="btn" type="submit">خروج</button></form></div></header>
<main id="app"></main>
<p class="foot">كل جهازٍ يُعرَف برقمٍ عشوائي يصنعه التطبيق عند أول فتح، بلا اسمٍ ولا رقم هاتف ولا بيانات عملاء.
الأيام بتوقيت الرياض. «غادروا» و«توقفوا» تقديرٌ من آخر استخدام: لا يُبلَّغ أي تطبيقٍ عند حذفه.</p>
</div>
<dialog id="pwdlg"><form id="pwform" method="dialog">
<h3 style="margin:0 0 12px">تغيير كلمة المرور</h3>
<label class="fld"><span>الحالية</span><input type="password" name="cur" autocomplete="current-password" required></label>
<label class="fld"><span>الجديدة (8 أحرف على الأقل)</span><input type="password" name="pw" autocomplete="new-password" minlength="8" required></label>
<label class="fld"><span>تأكيد الجديدة</span><input type="password" name="pw2" autocomplete="new-password" minlength="8" required></label>
<p id="pwmsg" role="status" style="min-height:1.5em;margin:0 0 8px"></p>
<div style="display:flex;gap:8px"><button class="btn pri" type="submit">حفظ</button>
<button class="btn" type="button" id="pwcancel">إغلاق</button></div></form></dialog>`;
  return page(shell("إحصاءات ÀUR", body, nonce, DASH_JS), 200, nonce);
}

// ── أرقام اللوحة ──
async function data(db) {
  const d = dayOf(Date.now());
  const c7 = addDays(d, -6), c30 = addDays(d, -29);
  const q = (sql, ...p) => db.prepare(sql).bind(...p);
  const r = await db.batch([
    q(`SELECT plat, COUNT(*) n, SUM(fresh) fresh, SUM(last_day=?) a1, SUM(last_day>=?) a7, SUM(last_day>=?) a30,
        SUM(fresh=1 AND first_day=?) n1, SUM(fresh=1 AND first_day>=?) n7, SUM(fresh=1 AND first_day>=?) n30,
        SUM(last_day<? AND last_day>=?) paused, SUM(last_day<?) gone, SUM(opens) opens, SUM(updates) upd,
        SUM(waiting=1 AND last_day>=?) waiting FROM devices GROUP BY plat`,
      d, c7, c30, d, c7, c30, c7, c30, c30, c30),
    q("SELECT day, active, opens, new, upd FROM daily WHERE day>=? ORDER BY day", addDays(d, -400)),
    q("SELECT first_day d, COUNT(*) n, SUM(fresh) f FROM devices GROUP BY first_day ORDER BY first_day"),
    q("SELECT substr(p,2) k, COUNT(*) n FROM act WHERE p>=? AND p<'X' GROUP BY p ORDER BY p", "W" + addDays(d, -26 * 7)),
    q("SELECT substr(p,2) k, COUNT(*) n FROM act WHERE p>=? AND p<'N' GROUP BY p ORDER BY p", "M" + addDays(d, -370).slice(0, 7)),
    q("SELECT plat, ver, COUNT(*) n FROM devices WHERE last_day>=? GROUP BY plat, ver", c30),
    q("SELECT substr(last_day,1,7) m, COUNT(*) n FROM devices WHERE last_day<? GROUP BY m ORDER BY m", c30),
    q("SELECT to_ver v, COUNT(*) n FROM updates GROUP BY to_ver"),
  ]);
  const rows = (i) => (r[i] && r[i].results) || [];
  const vers = rows(5);
  const latest = {};
  for (const v of vers) if (!latest[v.plat] || verCmp(v.ver, latest[v.plat]) > 0) latest[v.plat] = v.ver;
  const behind = {};
  for (const v of vers) if (verCmp(v.ver, latest[v.plat]) < 0) behind[v.plat] = (behind[v.plat] || 0) + v.n;
  return {
    today: d, at: Date.now(),
    plats: rows(0), daily: rows(1), growth: rows(2), weeks: rows(3), months: rows(4),
    versions: vers, latest, behind, left: rows(6), updVers: rows(7).sort((a, b) => verCmp(b.v, a.v)),
  };
}

async function stats(request, env, url) {
  const db = env.STATS;
  const p = url.pathname.replace(/\/+$/, "") || "/stats";
  if (!db) {
    return p === "/stats/data" ? json({ error: "not_configured" }, 503)
      : page(shell("إحصاءات ÀUR", `<div class="login"><h1>لوحة إحصاءات ÀUR</h1><p>قاعدة الإحصاء لم تُربط بعد.</p></div>`), 503);
  }
  return withSchema(db, async () => {
    if (p === "/stats/login") {
      if (request.method !== "POST") return Response.redirect(url.origin + "/stats", 303);
      if (!sameOrigin(request, url)) return loginPage("طلبٌ غير مسموح", 403);
      const ip = request.headers.get("CF-Connecting-IP") || "-";
      const now = Date.now();
      // عدّاد المحاولات الخاطئة لكل عنوانٍ في اليوم — ببصمةٍ مملّحة بسرٍّ عشوائي، لا العنوان نفسه
      let salt = await db.prepare("SELECT v FROM meta WHERE k='salt'").first();
      if (!salt) {
        await db.prepare("INSERT OR IGNORE INTO meta(k,v) VALUES('salt',?)").bind(randHex(16)).run();
        salt = await db.prepare("SELECT v FROM meta WHERE k='salt'").first();
      }
      const fk = await sha256hex(salt.v + "|" + ip + "|" + dayOf(now));
      const f = await db.prepare("SELECT n FROM fails WHERE k=?").bind(fk).first();
      if (f && f.n >= MAX_FAILS) return loginPage("محاولاتٌ خاطئة كثيرة — جرّب غداً", 429);
      let pw = "";
      try { pw = String((await request.formData()).get("pw") || "").slice(0, 200); } catch (e) { /* */ }
      if (!pw || !(await checkPass(pw, await storedPass(db)))) {
        await db.prepare("INSERT INTO fails(k,n,exp) VALUES(?,1,?) ON CONFLICT(k) DO UPDATE SET n=n+1")
          .bind(fk, now + 2 * DAY_MS).run();
        return loginPage("كلمة المرور غير صحيحة", 401);
      }
      const tok = randHex(32);
      await db.batch([
        db.prepare("INSERT INTO sess(h,exp) VALUES(?,?)").bind(await sha256hex(tok), now + SESSION_DAYS * DAY_MS),
        db.prepare("DELETE FROM sess WHERE exp<?").bind(now),
        db.prepare("DELETE FROM fails WHERE k=? OR exp<?").bind(fk, now),
      ]);
      return new Response(null, {
        status: 303,
        headers: {
          Location: "/stats", ...NOCACHE,
          "Set-Cookie": `${COOKIE}=${tok}; Path=/stats; Max-Age=${SESSION_DAYS * 86400}; HttpOnly; Secure; SameSite=Strict`,
        },
      });
    }
    const sh = await session(request, db);
    if (p === "/stats/logout") {
      if (request.method === "POST" && sameOrigin(request, url) && sh) {
        await db.prepare("DELETE FROM sess WHERE h=?").bind(sh).run();
      }
      return new Response(null, {
        status: 303,
        headers: { Location: "/stats", ...NOCACHE, "Set-Cookie": `${COOKIE}=; Path=/stats; Max-Age=0; HttpOnly; Secure; SameSite=Strict` },
      });
    }
    if (!sh) return p === "/stats/data" || p === "/stats/pass" ? json({ error: "login" }, 401) : loginPage("");
    if (p === "/stats/data") return json(await data(db));
    if (p === "/stats/pass") {
      if (request.method !== "POST" || !sameOrigin(request, url)) return json({ ok: false, error: "طلبٌ غير مسموح" }, 403);
      let b = {};
      try { b = await request.json(); } catch (e) { /* */ }
      const cur = String(b.cur || ""), pw = String(b.pw || ""), pw2 = String(b.pw2 || "");
      if (!(await checkPass(cur, await storedPass(db)))) return json({ ok: false, error: "كلمة المرور الحالية غير صحيحة" });
      if (pw.length < 8 || pw.length > 200) return json({ ok: false, error: "الجديدة 8 أحرف على الأقل" });
      if (pw !== pw2) return json({ ok: false, error: "الجديدة وتأكيدها غير متطابقتين" });
      await db.batch([
        db.prepare("INSERT INTO meta(k,v) VALUES('pw',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v").bind(await makePass(pw)),
        db.prepare("DELETE FROM sess WHERE h<>?").bind(sh),
      ]);
      return json({ ok: true });
    }
    if (p === "/stats") return dashPage();
    return new Response("Not found", { status: 404, headers: NOCACHE });
  });
}

// ── رابط المدير في برنامج الكمبيوتر: نسخةٌ واحدة مشفّرة تُفتح وجهاز البرنامج مطفأ ──
//   POST /api/m?a=have|add|commit|seen|del   ← البرنامج (بمفتاح كتابته X-WK)
//   POST /api/m?a=open|get|head              ← جوال المدير (بإثبات رمزه p)
//   (و‎put · part للنسخة الواحدة المتصلة: برامج 5.12.135 – 5.12.137)
//   GET  /api/m?a=up&h=الجهاز.ts.net     ← هل يعمل جهاز البرنامج الآن؟
//   /m/ و/m/c/*                          ← صفحة الفتح (mobile/site/link)
// ما يُحفظ هنا غير مقروء: مفتاحه في الرابط نفسه (بعد «#») ولا يصل إلى هنا. والنسخة قطعٌ (5.12.138) اسمُ
// كلٍّ منها بصمتها: يُرفع ما تغيّر، ثم تحلّ الجديدة محل السابقة ويُحذف ما لم يعد فيها في عمليةٍ واحدة —
// فلا يبقى لكل رابطٍ إلا نسخةٌ واحدة.
const MC = {
  PART: 1000000, PARTS: 14, NEW_PER_IP: 12, NEW_PER_DAY: 200, TOTAL: 400e6, BAD: 10, BAD_MS: 15 * 60000,
  LINK: 110e6, PAGES: 460e6,                       // أكبر نسخةٍ لرابط · وبعد TOTAL لا صور، وبعد هذه لا شيء
  OLD_MS: 60 * DAY_MS, FULL_MS: 7 * DAY_MS,
  // 5.12.139 — القاعدة المجانية تكتب 100 ألف سطرٍ في اليوم (UTC) ثم تتوقف حتى الغد: تتباعد النسخ قبل أن
  // تبلغها [أسطرٌ كُتبت اليوم، ثوانٍ بين نسختين]، وما بعد ROWS يُؤجَّل
  PACE: [[85000, 3600], [70000, 1800], [50000, 900]], ROWS: 92000, DAY_ROWS: 100000,
  // نسخٌ عمرها أقل من أسبوع لا تأخذ مجتمعةً إلا نصيباً — فلا يملأ عابثٌ مساحة من سبق ولا يومه
  YOUNG_MS: 7 * DAY_MS, YOUNG: 300e6, YOUNG_ROWS: 60000,
  PER_MIN: 240,                                    // طلبات رفعٍ في الدقيقة من عنوانٍ واحد
};
// محاولاتٌ خاطئة متتالية ← كم يُقفل بعدها: رمزٌ من أربع خاناتٍ لا يُخمَّن ولو في سنين
const MC_WAIT = [[40, 24 * 3600000], [30, 6 * 3600000], [20, 3600000], [MC.BAD, MC.BAD_MS]];
const mcWait = (bad) => (MC_WAIT.find((x) => bad >= x[0]) || [0, 0])[1];
const MC_SCHEMA = [
  `CREATE TABLE IF NOT EXISTS mc_copy(id TEXT PRIMARY KEY, wk TEXT, p TEXT, share TEXT, salt TEXT, gen TEXT,
     n INTEGER DEFAULT 0, size INTEGER DEFAULT 0, v TEXT, at INTEGER DEFAULT 0, seen INTEGER, born INTEGER,
     bad INTEGER DEFAULT 0, bad_at INTEGER DEFAULT 0)`,
  `CREATE TABLE IF NOT EXISTS mc_part(id TEXT, gen TEXT, i INTEGER, d TEXT, t INTEGER, PRIMARY KEY(id, gen, i))`,
  `CREATE TABLE IF NOT EXISTS mc_blob(id TEXT, h TEXT, z INTEGER, t INTEGER, d TEXT, PRIMARY KEY(id, h))`,
  `CREATE TABLE IF NOT EXISTS mc_up(id TEXT PRIMARY KEY, z INTEGER)`,
  // 5.12.139: القطعة سطرٌ واحد لا سطران (بلا فهرسٍ منفصل) — نصف الكتابة. وما في mc_blob يُقرأ حتى يُستبدل
  `CREATE TABLE IF NOT EXISTS mc_piece(id TEXT, h TEXT, z INTEGER, t INTEGER, d TEXT, PRIMARY KEY(id, h)) WITHOUT ROWID`,
];
// عمودٌ من القطعة ?2/اسمها — من أيّ الجدولين
const mcCol = (c) => `COALESCE((SELECT ${c} FROM mc_piece WHERE id=?2 AND h=j.value), (SELECT ${c} FROM mc_blob WHERE id=?2 AND h=j.value))`;
// ما كُتب اليوم من نسخ الروابط (all) ومن الجديدة منها (new) — تقديرٌ أعلى قليلاً من الواقع
const mcDay = (now) => new Date(now).toISOString().slice(0, 10);
async function mcRows(db, now) {
  const d = mcDay(now), r = await db.prepare("SELECT k, n FROM fails WHERE k IN (?,?)").bind("mc|w|" + d, "mc|wn|" + d).all();
  const o = { all: 0, young: 0 };
  for (const x of r.results) o[x.k.startsWith("mc|wn|") ? "young" : "all"] = x.n;
  return o;
}
const mcWrote = (db, now, n, young) => (young ? ["mc|w|", "mc|wn|"] : ["mc|w|"]).map((k) =>
  db.prepare("INSERT INTO fails(k,n,exp) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET n=n+excluded.n").bind(k + mcDay(now), n, now + 2 * DAY_MS));
const mcGap = (w) => (MC.PACE.find((x) => w >= x[0]) || [0, 0])[1];
// طلباتُ رفعٍ متلاحقة من عنوانٍ واحد — تُردّ قبل أن تمسّ القاعدة
const mcHits = new Map();
function mcFlood(ip, now) {
  const m = Math.floor(now / 60000);
  if (mcHits.size > 5000) mcHits.clear();
  const x = mcHits.get(ip);
  if (!x || x.m !== m) { mcHits.set(ip, { m, n: 1 }); return false; }
  return ++x.n > MC.PER_MIN;
}
const MC_CORS = {
  "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Max-Age": "86400",
};
const mcJson = (o, status) => json(o, status, MC_CORS);
const mcNo = (e, status, more) => mcJson({ ok: false, e, ...(more || {}) }, status || 200);
const HEX32 = /^[0-9a-f]{32}$/, HEX64 = /^[0-9a-f]{64}$/, GEN = /^[0-9a-f]{16}$/;

async function mcUp(h) {
  if (!/^[a-z0-9][a-z0-9-]*(\.[a-z0-9-]+)*\.ts\.net$/.test(h) || h.length > 200) return mcNo("host", 400);
  try {
    const r = await fetch("https://" + h + "/m/up", { redirect: "manual", signal: AbortSignal.timeout(6000) });
    return mcJson({ ok: true, up: r.headers.get("X-MW") === "1" });
  } catch (e) { return mcJson({ ok: true, up: false }); }
}

// ما تستهلكه نسخ الروابط كلها معاً
const mcUsed = async (db) => ((await db.prepare("SELECT SUM(size) s FROM mc_copy").first()) || {}).s || 0;

async function mcCopy(request, env, url) {
  if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: MC_CORS });
  const q = url.searchParams, a = q.get("a") || "";
  if (a === "up" && request.method === "GET") return mcUp(String(q.get("h") || "").toLowerCase());
  if (request.method !== "POST") return mcNo("method", 405);
  const db = env.STATS;
  if (!db) return mcNo("off", 503);
  const id = String(q.get("id") || "");
  const now = Date.now();
  if (+(request.headers.get("Content-Length") || 0) > 4 * MC.PART) return mcNo("big", 413);
  if ((a === "add" || a === "put") && mcFlood(request.headers.get("CF-Connecting-IP") || "-", now)) return mcNo("busy", 429);
  const one = (sql, ...p) => db.prepare(sql).bind(...p).first();
  const st = (sql, ...p) => db.prepare(sql).bind(...p);
  const raw = await request.text();
  if (raw.length > MC.PART + 1000) return mcNo("big", 413);
  let b = {};
  if (a !== "put" && raw) { try { b = JSON.parse(raw) || {}; } catch (e) { return mcNo("json", 400); } }
  const key = HEX32.test(id) ? id : String(b.id || "");
  if (!HEX32.test(key)) return mcNo("id", 400);
  const row = await one("SELECT * FROM mc_copy WHERE id=?", key);

  // ── من جوال المدير ──
  if (a === "head") return row && row.gen ? mcJson({ ok: true, salt: row.salt || "", at: row.at, seen: row.seen }) : mcNo("none");
  if (a === "open" || a === "part" || a === "get") {
    if (!row || !row.gen) return mcNo("none");
    const bad = now - row.bad_at < MC.FULL_MS ? row.bad : 0, left = row.bad_at + mcWait(bad) - now;
    if (bad >= MC.BAD && left > 0) return mcNo("wait", 200, { left });
    if (!HEX64.test(String(b.p || "")) || !same(await sha256hex(b.p), row.p)) {
      // الخطأ نفسه لا يُعدّ مرتين: جوالٌ يحمل الرمز القديم يسأل كل ربع دقيقة — والمخمِّن يحتاج كل مرةٍ رمزاً آخر
      const fresh = await one("INSERT OR IGNORE INTO fails(k,n,exp) VALUES(?,1,?) RETURNING k",
        "mcb|" + key + "|" + (await sha256hex(String(b.p || "").slice(0, 80))).slice(0, 20), now + MC.FULL_MS);
      if (fresh) await st("UPDATE mc_copy SET bad=?, bad_at=? WHERE id=?", bad + 1, now, key).run();
      return mcNo("pin", 200, { salt: row.salt || "" });
    }
    if (row.bad) await st("UPDATE mc_copy SET bad=0 WHERE id=?", key).run();
    if (!row.n && b.f !== 2) return mcNo("none");       // عاملٌ قديم على الجوال لا يقرأ القطع
    if (a === "get") {
      const L = (Array.isArray(b.hs) ? b.hs : []).slice(0, 200);
      const r = await st("SELECT h, d FROM (SELECT j.value h, " + mcCol("d") + " d FROM json_each(?1) j) WHERE d IS NOT NULL", JSON.stringify(L), key).all();
      return new Response(r.results.map((x) => x.h + " " + x.d).join("\n"), { status: 200, headers: { ...MC_CORS, ...NOCACHE, "Content-Type": "text/plain; charset=utf-8", "X-MC": "1" } });
    }
    if (a === "open") {
      return mcJson({ ok: true, gen: row.gen, n: row.n, size: row.size, share: row.share, v: row.v, at: row.at, seen: row.seen, now });
    }
    if (b.gen !== row.gen) return mcNo("gen");          // استُبدلت أثناء التنزيل: يبدأ من الجديدة
    const x = await one("SELECT d FROM mc_part WHERE id=? AND gen=? AND i=?", key, row.gen, b.i | 0);
    if (!x) return mcNo("part");
    return new Response(x.d, { status: 200, headers: { ...MC_CORS, ...NOCACHE, "Content-Type": "text/plain; charset=utf-8", "X-MC": "1" } });
  }

  // ── من البرنامج ──
  const wk = String(request.headers.get("X-WK") || "");
  if (!HEX64.test(wk)) return mcNo("wk", 403);
  const wh = await sha256hex(wk);
  if (row && !same(wh, row.wk)) return mcNo("wk", 403);
  if (a === "del") {
    if (!row) return mcNo("none");
    await db.batch(["mc_part", "mc_blob", "mc_piece", "mc_up", "mc_copy"].map((t) => st("DELETE FROM " + t + " WHERE id=?", key)));
    return mcJson({ ok: true });
  }
  if (a === "seen") {
    if (!row || !row.gen) return mcNo("none");
    await st("UPDATE mc_copy SET seen=? WHERE id=?", now, key).run();
    const w = (await mcRows(db, now)).all;
    return mcJson({ ok: true, gen: row.gen, size: row.size, used: await mcUsed(db), gap: mcGap(w), day: Math.round(w / MC.DAY_ROWS * 100) });
  }
  const young = !row || now - (row.born || 0) < MC.YOUNG_MS;
  // ── النسخة قطعاً (5.12.138) ──
  const names = (L) => Array.isArray(L) && L.length <= 12000 && L.every((h) => HEX32.test(h));
  if (a === "have") {
    if (!names(b.hs)) return mcNo("have", 400);
    if (!row) return mcJson({ ok: true, no: b.hs });
    const r = await st("SELECT j.value h FROM json_each(?1) j WHERE NOT EXISTS (SELECT 1 FROM mc_piece WHERE id=?2 AND h=j.value) " +
      "AND NOT EXISTS (SELECT 1 FROM mc_blob WHERE id=?2 AND h=j.value)", JSON.stringify(b.hs), key).all();
    return mcJson({ ok: true, no: r.results.map((x) => x.h) });
  }
  if (a === "add") {
    if (raw[0] !== "[" || !Array.isArray(b)) return mcNo("part", 400);
    const w = await mcRows(db, now);
    if (w.all + b.length > MC.ROWS || (young && w.young + b.length > MC.YOUNG_ROWS)) return mcNo("busy", 429);
    if (!row) {
      const no = await mcNew(request, db, now);
      if (no) return mcNo(no, no === "full" ? 507 : 429);
      await st("INSERT OR IGNORE INTO mc_copy(id,wk,gen,seen,born) VALUES(?,?,'',?,?)", key, wh, now, now).run();
    }
    const u = await one("SELECT (SELECT SUM(size) FROM mc_copy) a, (SELECT SUM(z) FROM mc_up) b, (SELECT z FROM mc_up WHERE id=?1) me, " +
      "(SELECT SUM(c.size + COALESCE(u.z, 0)) FROM mc_copy c LEFT JOIN mc_up u ON u.id=c.id WHERE c.born>?2) y", key, now - MC.YOUNG_MS);
    if ((u.a || 0) + (u.b || 0) > (q.get("k") === "p" ? MC.TOTAL : MC.PAGES) || (u.me || 0) > MC.LINK || (young && (u.y || 0) > MC.YOUNG)) return mcNo("full", 507);
    await db.batch([
      st("INSERT OR REPLACE INTO mc_piece(id,h,z,t,d) SELECT ?1, json_extract(value,'$[0]'), length(json_extract(value,'$[1]')), ?3, json_extract(value,'$[1]') " +
        "FROM json_each(?2) WHERE length(json_extract(value,'$[0]'))=32 AND json_extract(value,'$[0]') NOT GLOB '*[^0-9a-f]*'", key, raw, now),
      st("INSERT INTO mc_up(id,z) VALUES(?,?) ON CONFLICT(id) DO UPDATE SET z=z+excluded.z", key, raw.length),
      ...mcWrote(db, now, b.length + 4, young),
    ]);
    return mcJson({ ok: true });
  }
  if (a === "commit" && HEX32.test(String(b.gen || ""))) {
    const L = b.all || b.add, drop = b.all ? [] : b.drop || [];
    if (!row || !HEX64.test(String(b.p || "")) || !HEX64.test(String(b.share || "")) || !/^[0-9a-f]{0,64}$/.test(String(b.salt || "")) ||
        !names(L) || !names(drop) || !L.includes(b.gen)) return mcNo("commit", 400);
    if (!b.all && (row.n || !row.gen || row.gen !== b.base)) return mcNo("base", 409);
    const sum = (H) => one("SELECT COUNT(z) n, SUM(z) s FROM (SELECT " + mcCol("z") + " z FROM json_each(?1) j)", JSON.stringify(H), key);
    const got = await sum(L);
    if (got.n !== L.length) return mcNo("short", 409);
    const size = (got.s || 0) + (b.all ? 0 : row.size - ((await sum(drop)).s || 0));
    if (size > MC.LINK) return mcNo("full", 507);
    // المحاولات الخاطئة لا تُصفَّر مع كل نسخة (كل خمس دقائق) — إلا إن تغيّر الرمز نفسه
    const ph = await sha256hex(b.p);
    await db.batch([
      st("UPDATE mc_copy SET gen=?1, n=0, size=?2, bad=CASE WHEN p IS ?3 THEN bad ELSE 0 END, p=?3, share=?4, salt=?5, v=?6, at=?7, seen=?7 WHERE id=?8",
        b.gen, size, ph, b.share, String(b.salt || ""), String(b.v || "").slice(0, 60), now, key),
      ...["mc_piece", "mc_blob"].map((t) => st("DELETE FROM " + t + " WHERE id=? AND h " + (b.all ? "NOT " : "") + "IN (SELECT value FROM json_each(?))", key, JSON.stringify(b.all || drop))),
      st("DELETE FROM mc_part WHERE id=?", key), st("DELETE FROM mc_up WHERE id=?", key),
      ...mcWrote(db, now, drop.length + 6, young),
    ]);
    await mcClean(db, now, MC.OLD_MS);
    const w = (await mcRows(db, now)).all;
    return mcJson({ ok: true, gen: b.gen, size, used: await mcUsed(db), gap: mcGap(w), day: Math.round(w / MC.DAY_ROWS * 100) });
  }
  if (a === "put") {
    const gen = String(q.get("gen") || ""), i = +(q.get("i") || 0);
    if (!GEN.test(gen) || !(i >= 0 && i < MC.PARTS) || i !== (i | 0) || !/^[A-Za-z0-9+/]*={0,2}$/.test(raw)) return mcNo("part", 400);
    if (!row) {
      const no = await mcNew(request, db, now);
      if (no) return mcNo(no, no === "full" ? 507 : 429);
      await st("INSERT OR IGNORE INTO mc_copy(id,wk,gen,seen,born) VALUES(?,?,'',?,?)", key, wh, now, now).run();
    }
    if ((await mcRows(db, now)).all > MC.ROWS) return mcNo("busy", 429);
    const batch = mcWrote(db, now, 6, young);
    // رفعٌ انقطع من قبل: تُزال بقاياه — وتبقى النسخة المعتمدة
    if (i === 0) batch.push(st("DELETE FROM mc_part WHERE id=? AND gen<>? AND gen<>?", key, (row && row.gen) || "", gen));
    batch.push(st("INSERT OR REPLACE INTO mc_part(id,gen,i,d,t) VALUES(?,?,?,?,?)", key, gen, i, raw, now));
    await db.batch(batch);
    return mcJson({ ok: true });
  }
  if (a === "commit") {
    const gen = String(b.gen || ""), n = b.n | 0, size = b.size | 0;
    if (!row || !GEN.test(gen) || !HEX64.test(String(b.p || "")) || !HEX64.test(String(b.share || "")) ||
        !/^[0-9a-f]{0,64}$/.test(String(b.salt || "")) || !(n > 0 && n <= MC.PARTS)) return mcNo("commit", 400);
    const got = await one("SELECT COUNT(*) n, SUM(LENGTH(d)) s FROM mc_part WHERE id=? AND gen=? AND i<?", key, gen, n);
    if (!got || got.n !== n || got.s !== size) return mcNo("short", 409);
    await db.batch([
      st("UPDATE mc_copy SET gen=?1, n=?2, size=?3, bad=CASE WHEN p IS ?4 THEN bad ELSE 0 END, p=?4, share=?5, salt=?6, v=?7, at=?8, seen=?8 WHERE id=?9",
        gen, n, size, await sha256hex(b.p), b.share, String(b.salt || ""), String(b.v || "").slice(0, 60), now, key),
      st("DELETE FROM mc_part WHERE id=? AND (gen<>? OR i>=?)", key, gen, n),
      st("DELETE FROM mc_blob WHERE id=?", key), st("DELETE FROM mc_piece WHERE id=?", key),
    ]);
    await mcClean(db, now, MC.OLD_MS);
    return mcJson({ ok: true, gen });
  }
  return mcNo("action", 400);
}

// رابطٌ جديد: حدٌّ يومي لكل عنوانٍ وللكل، وحدٌّ للمساحة — فلا يملؤها عابث
async function mcNew(request, db, now) {
  const day = dayOf(now), ip = request.headers.get("CF-Connecting-IP") || "-";
  let salt = await db.prepare("SELECT v FROM meta WHERE k='salt'").first();
  if (!salt) {
    await db.prepare("INSERT OR IGNORE INTO meta(k,v) VALUES('salt',?)").bind(randHex(16)).run();
    salt = await db.prepare("SELECT v FROM meta WHERE k='salt'").first();
  }
  for (const [k, max] of [["mc|" + await sha256hex(salt.v + "|" + ip + "|" + day), MC.NEW_PER_IP], ["mc|all|" + day, MC.NEW_PER_DAY]]) {
    const f = await db.prepare("SELECT n FROM fails WHERE k=?").bind(k).first();
    if (f && f.n >= max) return "limit";
    await db.prepare("INSERT INTO fails(k,n,exp) VALUES(?,1,?) ON CONFLICT(k) DO UPDATE SET n=n+1").bind(k, now + 2 * DAY_MS).run();
  }
  const used = async () => ((await db.prepare("SELECT SUM(size) s FROM mc_copy").first()) || {}).s || 0;
  if (await used() > MC.TOTAL) {
    await mcClean(db, now, MC.FULL_MS, true);
    if (await used() > MC.TOTAL) return "full";
  }
  return "";
}
// نسخةٌ لم يسأل عنها برنامجها شهرين (جهازٌ تُرك) تُحذف — مرةً في اليوم
async function mcClean(db, now, age, force) {
  const day = dayOf(now), last = await db.prepare("SELECT v FROM meta WHERE k='mc_clean'").first();
  if (!force && last && last.v === day) return;
  await db.batch([
    db.prepare("INSERT INTO meta(k,v) VALUES('mc_clean',?) ON CONFLICT(k) DO UPDATE SET v=excluded.v").bind(day),
    db.prepare("DELETE FROM mc_part WHERE id IN (SELECT id FROM mc_copy WHERE seen<?)").bind(now - age),
    db.prepare("DELETE FROM mc_blob WHERE id IN (SELECT id FROM mc_copy WHERE seen<?)").bind(now - age),
    db.prepare("DELETE FROM mc_piece WHERE id IN (SELECT id FROM mc_copy WHERE seen<?)").bind(now - age),
    db.prepare("DELETE FROM mc_up WHERE id IN (SELECT id FROM mc_copy WHERE seen<?)").bind(now - age),
    db.prepare("DELETE FROM mc_copy WHERE seen<?").bind(now - age),
    db.prepare("DELETE FROM mc_part WHERE t<? AND NOT EXISTS (SELECT 1 FROM mc_copy c WHERE c.id=mc_part.id AND c.gen=mc_part.gen)").bind(now - DAY_MS),
    db.prepare("DELETE FROM fails WHERE exp<?").bind(now),
  ]);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const p = url.pathname;
    try {
      if (p === "/api/p") return await ping(request, env);
      if (p === "/api/m") return await withSchema(env.STATS, () => mcCopy(request.clone(), env, url));
      if (p.startsWith("/m/c/")) return await env.ASSETS.fetch(new Request(url.origin + "/m/", request));
      if (p === "/stats" || p.startsWith("/stats/")) return await stats(request, env, url);
    } catch (e) {
      return new Response("", { status: 500, headers: { ...CORS, ...NOCACHE } });
    }
    return env.ASSETS.fetch(request);
  },
};
