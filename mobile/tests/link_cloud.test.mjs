// النسخة السحابية لرابط المدير (/api/m): منطق الخادم وحده — نسخةٌ واحدة تحلّ محل السابقة، ولا يُفتح ولا يُكتب بلا مفتاح.
//   node --no-warnings mobile/tests/link_cloud.test.mjs
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { FakeD1, loadWorker } from "./cloud_host.mjs";

const SRC = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "site", "_worker.js");
let NOW = Date.parse("2026-12-29T09:00:00Z");
Date.now = () => NOW;
let pc = null;
globalThis.fetch = async (u) => { if (!pc) throw new Error("down"); return pc(String(u)); };
const W = await loadWorker(SRC), DB = new FakeD1();
const env = { STATS: DB, ASSETS: { fetch: async (r) => new Response("page " + new URL(r.url).pathname) } };
let ok = 0, bad = 0;
const check = (n, c, i) => { c ? ok++ : bad++; console.log((c ? "  ✔ " : "  ✘ ") + n + (c ? "" : "  [" + JSON.stringify(i) + "]")); };
const hex = (s, n = 64) => createHash("sha256").update(s).digest("hex").slice(0, n);
const call = async (a, { q = {}, wk, body = "", ip = "1.1.1.1", method = "POST" } = {}) => {
  const r = await W.fetch(new Request("https://x.dev/api/m?" + new URLSearchParams({ a, ...q }), { method, body: method === "POST" ? (typeof body === "string" ? body : JSON.stringify(body)) : undefined, headers: { "CF-Connecting-IP": ip, ...(wk ? { "X-WK": wk } : {}) } }), env, { waitUntil() {} });
  const t = await r.text(); let j = null; try { j = JSON.parse(t); } catch { }
  return { s: r.status, t, j: j || {}, h: r.headers };
};
const n = (sql) => Object.values(DB.db.prepare(sql).get())[0];
const id = hex("id", 32), wk = hex("wk"), p = hex("proof"), share = hex("share");
const put = async (gen, parts, o = {}) => { let r; for (let i = 0; i < parts.length; i++) r = await call("put", { q: { id: o.id || id, gen, i }, wk: o.wk || wk, body: parts[i], ip: o.ip }); return r; };
const commit = (gen, parts, o = {}) => call("commit", { wk: o.wk || wk, body: { id: o.id || id, gen, n: parts.length, size: parts.join("").length, p: o.p || p, share, salt: o.salt || "", v: "v1", at: 1 } });
const G = (c) => c.repeat(16);

console.log("── الرفع: الجديدة كاملةً ثم تحلّ محل السابقة");
check("لا نسخة بعد", (await call("open", { body: { id, p } })).j.e === "none");
let P1 = ["AAAA", "BBBB", "CC=="], P2 = ["DDDD", "EEE="];
await put(G("a"), P1);
check("ولم تُعتمد: لا تُفتح", (await call("open", { body: { id, p } })).j.e === "none");
check("واعتمادٌ ناقص الأجزاء يُرفض", (await commit(G("a"), [...P1, "FFFF"])).j.e === "short");
check("تُعتمد", (await commit(G("a"), P1)).j.ok === true);
let o = await call("open", { body: { id, p } });
check("وتُفتح بإثباتها ونصف مفتاحها", o.j.ok && o.j.n === 3 && o.j.gen === G("a") && o.j.share === share, o.j);
check("وأجزاؤها كما رُفعت", (await Promise.all(P1.map((x, i) => call("part", { body: { id, p, gen: G("a"), i } })))).map((r) => r.t).join() === P1.join());
await put(G("b"), ["DDDD"]);
check("رفعٌ انقطع في منتصفه: السابقة باقيةٌ تُفتح", (await call("part", { body: { id, p, gen: G("a"), i: 2 } })).t === "CC==");
await put(G("c"), P2); 
check("ورفعٌ جديد يُزيل بقايا المنقطع", n("SELECT COUNT(*) FROM mc_part WHERE gen='" + G("b") + "'") === 0);
await commit(G("c"), P2);
check("وبعد اعتماد الجديدة: نسخةٌ واحدة فقط في السحابة", n("SELECT COUNT(DISTINCT gen) FROM mc_part") === 1 && n("SELECT COUNT(*) FROM mc_part") === 2 && n("SELECT COUNT(*) FROM mc_copy") === 1);
check("وجوالٌ كان يُنزّل السابقة يُقال له «استُبدلت»", (await call("part", { body: { id, p, gen: G("a"), i: 0 } })).j.e === "gen");
for (let i = 0; i < 30; i++) { const g = hex("g" + i, 16); await put(g, P1); await commit(g, P1); }
check("وثلاثون نسخةً بعدها: تبقى واحدة", n("SELECT COUNT(*) FROM mc_part") === 3 && n("SELECT SUM(LENGTH(d)) FROM mc_part") === 12);

console.log("── المفاتيح");
check("لا يكتب إلا جهازه", (await put(G("d"), P1, { wk: hex("other") })).j.e === "wk" && (await call("del", { q: { id }, wk: hex("other") })).j.e === "wk" && (await call("seen", { q: { id }, wk: hex("other") })).j.e === "wk");
check("ولا يُحفظ مفتاح الكتابة ولا الإثبات كما هما", !JSON.stringify(DB.db.prepare("SELECT * FROM mc_copy").all()).includes(wk) && !JSON.stringify(DB.db.prepare("SELECT * FROM mc_copy").all()).includes(p));
let e; for (let i = 0; i < 10; i++) e = await call("open", { body: { id, p: hex("guess" + i) } });
check("إثباتٌ خاطئ: لا نصف مفتاحٍ ولا بيانات", e.j.e === "pin" && !e.j.share && !e.t.includes(share));
check("وبعد عشرٍ يُقفل — ولو جاء الصحيح", (await call("open", { body: { id, p } })).j.e === "wait");
NOW += 16 * 60000;
check("ويعود بعد ربع ساعة", (await call("open", { body: { id, p } })).j.ok === true);
{ // 5.12.139: نسخةٌ جديدة لا تُصفّر المحاولات، والقفل يطول، والرمز القديم على جوالٍ يسأل وحده لا يقفله
  const g = hex("g29", 16), guess = (x) => call("open", { body: { id, p: hex("try" + x) } });
  for (let i = 0; i < 6; i++) await guess(i);
  await commit(g, P1);
  for (let i = 6; i < 10; i++) await guess(i);
  check("ونسخةٌ جديدة بين المحاولات لا تُصفّرها", (await guess(10)).j.e === "wait");
  let tries = 10, t0 = NOW; while (NOW - t0 < 30 * 864e5) { NOW += 60000 * 5; if ((await guess("n" + NOW)).j.e === "pin") tries++; }
  check("ومن يخمّن شهراً كاملاً لا يبلغ مئة محاولة (رمزٌ من أربع خانات: عشرة آلاف)", tries < 100, tries);
  NOW += 25 * 3600e3;
  check("والصحيح بعد انقضاء القفل يفتح ويبدأ العدّ من جديد", (await call("open", { body: { id, p } })).j.ok === true && n("SELECT bad FROM mc_copy") === 0);
  for (let i = 0; i < 300; i++) await call("open", { body: { id, p: hex("oldpin") } });
  check("وجوالٌ يحمل رمزاً قديماً يسأل 300 مرة: لا يقفل الرابط على غيره", (await call("open", { body: { id, p } })).j.ok === true);
}
check("والجزء كذلك يُطلب بالإثبات", (await call("part", { body: { id, p: hex("x"), gen: hex("g29", 16), i: 0 } })).j.e === "pin");
await commit(hex("g29", 16), P1, { p: hex("proof2"), salt: "ab12" });
check("تغيّر الرمز: القديم لا يفتح", (await call("open", { body: { id, p } })).j.e === "pin" && (await call("open", { body: { id, p } })).j.salt === "ab12" && (await call("open", { body: { id, p: hex("proof2") } })).j.ok);

console.log("── «ما زلت هنا» والحذف والمهملة");
NOW += 3600e3; await call("seen", { q: { id }, wk });
check("يُجدَّد وقتها بلا رفع", (await call("open", { body: { id, p: hex("proof2") } })).j.seen === NOW);
const id2 = hex("id2", 32); await put(G("e"), P1, { id: id2, wk: hex("w2") }); await commit(G("e"), P1, { id: id2, wk: hex("w2") });
NOW += 61 * 864e5; await put(G("f"), P1); await commit(G("f"), P1);
check("نسخة جهازٍ تُرك شهرين تُحذف وحدها", n("SELECT COUNT(*) FROM mc_copy") === 1 && n("SELECT COUNT(DISTINCT id) FROM mc_part") === 1);
await call("del", { q: { id }, wk });
check("وإيقاف الرابط يحذفها كلها", n("SELECT COUNT(*) FROM mc_copy") === 0 && n("SELECT COUNT(*) FROM mc_part") === 0);

console.log("── النسخة قطعاً (5.12.138): يُرفع ما تغيّر وحده، والقديم يُحذف معها");
{
  const id = hex("v2", 32), H = (s) => hex(s, 32), blob = (s) => Buffer.from(s).toString("base64");
  const add = (hs, o = {}) => call("add", { q: { id: o.id || id, k: o.k || "" }, wk: o.wk || wk, body: hs.map((h) => [H(h), blob(h)]) });
  const com = (gen, o) => call("commit", { wk: o.wk || wk, body: { id, gen: H(gen), p: o.p || p, share, salt: "", v: "v", ...o.b } });
  const op = (b = {}) => call("open", { body: { id, p, f: 2, ...b } }), get = async (hs, pp = p) => (await call("get", { body: { id, p: pp, f: 2, hs: hs.map(H) } }));
  const blobs = () => DB.db.prepare("SELECT h FROM mc_blob WHERE id=?1 UNION ALL SELECT h FROM mc_piece WHERE id=?1 ORDER BY h").all(id).map((r) => r.h).join() , is = (...L) => blobs() === L.map(H).sort().join();
  check("قبل أي رفع: كلها ناقصة", (await call("have", { wk, body: { id, hs: [H("a"), H("b")] } })).j.no?.length === 2);
  await add(["r1", "a", "b"]); await add(["pic"], { k: "p" });
  check("ولم تُعتمد: لا تُفتح", (await op()).j.e === "none");
  check("واعتمادٌ ينقصه قطعة يُرفض", (await com("r1", { b: { all: ["r1", "a", "b", "pic", "zz"].map(H) } })).j.e === "short");
  const c1 = await com("r1", { b: { all: ["r1", "a", "b", "pic"].map(H) } });
  check("تُعتمد ويُعرف حجمها", c1.j.ok && c1.j.size === ["r1", "a", "b", "pic"].reduce((z, x) => z + blob(x).length, 0), c1.j);
  let o = await op();
  check("وتُفتح بإثباتها", o.j.ok && o.j.n === 0 && o.j.gen === H("r1") && o.j.share === share, o.j);
  check("وعاملٌ قديم على الجوال لا يعرفها: «لا نسخة» لا خطأ", (await call("open", { body: { id, p } })).j.e === "none");
  let g = await get(["a", "pic", "nope"]);
  check("وقطعها كما رُفعت", g.t.split("\n").sort().join() === [H("a") + " " + blob("a"), H("pic") + " " + blob("pic")].sort().join(), g.t);
  check("ولا تُعطى بلا إثبات", (await get(["a"], hex("x"))).j.e === "pin");
  check("ويُسأل عن الموجود: الناقص وحده", (await call("have", { wk, body: { id, hs: [H("a"), H("c")] } })).j.no?.join() === H("c"));
  await add(["r2", "c"]);
  check("رفعٌ لم يُعتمد: السابقة تُفتح كاملة", (await op()).j.gen === H("r1") && (await get(["a", "b", "pic"])).t.split("\n").length === 3);
  const c2 = await com("r2", { b: { base: H("r1"), add: [H("r2"), H("c")], drop: [H("r1"), H("b")] } });
  check("الجديدة تُعتمد بالفرق ويُحذف ما لم يعد فيها في الحال", c2.j.ok && is("r2", "a", "c", "pic") && n("SELECT COUNT(*) FROM mc_up WHERE id='" + id + "'") === 0, [c2.j, blobs()]);
  check("وحجمها مضبوط", c2.j.size === ["r2", "a", "c", "pic"].reduce((z, x) => z + blob(x).length, 0), c2.j);
  check("وفرقٌ على نسخةٍ ليست الحالية يُرفض", (await com("r3", { b: { base: H("r1"), add: [H("r3")], drop: [] } })).j.e === "base");
  for (let i = 0; i < 288; i++) { NOW += 5 * 60000; await add(["m" + i, "x" + i]); const prev = i ? ["m" + (i - 1), "x" + (i - 1)] : ["r2", "c"]; await com("m" + i, { b: { base: H(prev[0]), add: [H("m" + i), H("x" + i)], drop: prev.map(H) } }); }
  check("ويومٌ كامل كل خمس دقائق (288 نسخة): تبقى واحدة بحجمها", is("m287", "x287", "a", "pic") && (await op()).j.size === ["m287", "x287", "a", "pic"].reduce((z, x) => z + blob(x).length, 0), blobs());
  await add(["lost"]); await com("m287", { b: { all: ["m287", "x287", "a", "pic"].map(H) } });
  check("ومطابقة اليوم تُزيل ما انقطع رفعه", is("m287", "x287", "a", "pic"));
  check("ولا يكتب إلا جهازه", (await add(["q"], { wk: hex("other") })).j.e === "wk" && (await com("m287", { wk: hex("other"), b: { all: [H("m287")] } })).j.e === "wk");
  check("وأسماءٌ مختلقة لا تُحفظ", (await call("add", { q: { id }, wk, body: [["../x", "AA"], ["Z".repeat(32), "AA"]] })).j.ok && is("m287", "x287", "a", "pic") && (await com("m287", { b: { all: ["x"] } })).j.e === "commit");
  DB.db.prepare("UPDATE mc_copy SET size=420000000, born=1 WHERE id=?").run(id);
  check("السحابة تكاد تمتلئ: الصور تقف والصفحات تُرفع", (await add(["p2"], { k: "p" })).j.e === "full" && (await add(["s2"])).j.ok);
  DB.db.prepare("UPDATE mc_copy SET size=100 WHERE id=?").run(id);
  await put(G("7"), P1, { id }); await commit(G("7"), P1, { id });
  check("وعاد البرنامج إلى إصدارٍ أقدم: نسخته تحلّ محل القطع", blobs() === "" && (await op()).j.n === 3);
  await add(["r9"]); await com("r9", { b: { all: [H("r9")] } });
  check("ثم الأحدث: القطع محلّ المتصلة", is("r9") && n("SELECT COUNT(*) FROM mc_part WHERE id='" + id + "'") === 0 && (await op()).j.n === 0);
  await call("del", { q: { id }, wk });
  check("والحذف يمحوها كلها", blobs() === "" && (await op()).j.e === "none");
}

console.log("── الكتابة اليومية المجانية (5.12.139): تتباعد النسخ قبل أن تبلغ الحد، ولا تتوقف");
{
  const id = hex("pace", 32), H = (s) => hex(s, 32), day = new Date(NOW).toISOString().slice(0, 10);
  const add = (hs, o = {}) => call("add", { q: { id: o.id || id }, wk: o.wk || wk, ip: o.ip || "4.4.4.4", body: hs.map((h) => [H(h), "AAAA"]) });
  const com = (gen, b, o = {}) => call("commit", { wk: o.wk || wk, body: { id: o.id || id, gen: H(gen), p, share, salt: "", v: "v", ...b } });
  const set = (x, y = 0) => { DB.db.prepare("DELETE FROM fails WHERE k LIKE 'mc|w%'").run(); for (const [k, v] of [["mc|w|", x], ["mc|wn|", y]]) DB.db.prepare("INSERT INTO fails(k,n,exp) VALUES(?,?,?)").run(k + day, v, NOW + 1e9); };
  await add(["r1", "a", "b"]); let c = await com("r1", { all: ["r1", "a", "b"].map(H) });
  check("في اليوم العادي: كل خمس دقائق", c.j.ok && c.j.gap === 0 && c.j.day < 5, c.j);
  const w0 = n("SELECT n FROM fails WHERE k='mc|w|" + day + "'");
  await add(["r2", "c"]); await com("r2", { base: H("r1"), add: ["r2", "c"].map(H), drop: ["r1", "b"].map(H) });
  check("وما يُكتب يُعدّ", n("SELECT n FROM fails WHERE k='mc|w|" + day + "'") > w0 + 3);
  const gaps = []; for (const x of [49000, 55000, 75000, 90000]) { set(x); gaps.push((await call("seen", { q: { id }, wk })).j.gap); }
  check("وكلما اقترب من الحد تباعدت: 15 دقيقة ثم 30 ثم ساعة", gaps.join() === "0,900,1800,3600", gaps);
  set(99000); check("وعند الحد تُؤجَّل إلى الغد — والنسخة الموجودة تُفتح", (await add(["r3"])).j.e === "busy" && (await call("open", { body: { id, p, f: 2 } })).j.ok);
  set(60000, 60000); check("ونسخٌ جديدة كثيرة لا تستهلك يوم من سبق", (await add(["r3"])).j.e === "busy");
  DB.db.prepare("UPDATE mc_copy SET born=? WHERE id=?").run(NOW - 30 * 864e5, id);
  check("ومن مضى عليه أسبوع يُكمل", (await add(["r3"])).j.ok);
  set(0); const id3 = hex("flood", 32); let last; for (let i = 0; i < 260; i++) last = await add(["f"], { id: id3, wk: hex("fw"), ip: "6.6.6.6" });
  check("وسيلٌ من عنوانٍ واحد يُردّ، وغيره يعمل", last.j.e === "busy" && (await add(["f2"], { ip: "7.7.7.7" })).j.ok);
  DB.db.prepare("UPDATE mc_copy SET size=310000000 WHERE id=?").run(id3); NOW += 60000;
  check("ومساحة الجديدة لا تتجاوز نصيبها", (await add(["g"], { id: id3, wk: hex("fw") })).j.e === "full" && (await add(["g"])).j.ok);
  DB.db.exec("INSERT INTO mc_blob(id,h,z,t,d) SELECT id,h,z,t,d FROM mc_piece WHERE id='" + id + "'; DELETE FROM mc_piece WHERE id='" + id + "'");
  await add(["r4"]); c = await com("r4", { base: H("r2"), add: [H("r4")], drop: [H("r2")] });
  check("ونسخةٌ رُفعت قبل التحديث تُقرأ وتُكمَّل كما هي", c.j.ok && (await call("get", { body: { id, p, f: 2, hs: ["a", "c", "r4"].map(H) } })).t.split("\n").length === 3 && (await call("have", { wk, body: { id, hs: ["a", "r2", "r4"].map(H) } })).j.no.join() === H("r2"), c.j);
  for (const [i, k] of [[id, wk], [id3, hex("fw")]]) await call("del", { q: { id: i }, wk: k });
  NOW += 864e5;
}

console.log("── الحدود");
let lim = null; for (let i = 0; i < 14; i++) { const r = await put(G("a"), ["AAAA"], { id: hex("n" + i, 32), wk, ip: "9.9.9.9" }); if (r.j.e) lim = lim ?? [i, r.j.e]; }
check("روابط جديدة كثيرة من عنوانٍ واحد تُوقف", lim && lim[0] === 12 && lim[1] === "limit", lim);
check("وجزءٌ أكبر من حدّه أو بغير أحرفه يُرفض", (await put(G("a"), ["A".repeat(1001001)], { id: hex("n0", 32) })).j.e === "big" && (await put(G("a"), ["<script>"], { id: hex("n0", 32) })).j.e === "part");
check("وعددها محدود", (await call("put", { q: { id: hex("n0", 32), gen: G("a"), i: 14 }, wk, body: "AAAA" })).j.e === "part");
DB.db.prepare("UPDATE mc_copy SET size=500000000 WHERE id=?").run(hex("n0", 32));
check("والمساحة ممتلئة: لا رابط جديد (والقائمة تتجدّد)", (await put(G("a"), ["AAAA"], { id: hex("z", 32), ip: "8.8.8.8" })).j.e === "full" && (await put(G("a"), ["AAAA"], { id: hex("n1", 32) })).j.ok);
check("ومعرّفٌ مختلق يُرفض", (await call("open", { body: { id: "x' OR 1=1", p } })).j.e === "id");

console.log("── «هل يعمل جهاز البرنامج؟»");
const up = (h) => call("up", { q: { h }, method: "GET" });
check("مطفأ", (await up("fac.tail1.ts.net")).j.up === false);
let asked = ""; pc = (u) => { asked = u; return new Response("{}", { headers: { "X-MW": "1" } }); };
check("يعمل", (await up("fac.tail1.ts.net")).j.up === true && asked === "https://fac.tail1.ts.net/m/up", asked);
pc = () => new Response("bad gateway", { status: 502 });
check("والوسيط يردّ بدله: مطفأ", (await up("fac.tail1.ts.net")).j.up === false);
check("ولا يُسأل غير ts.net", (await up("evil.com")).s === 400 && (await up("evil.com/x.ts.net")).s === 400 && (await up("a.ts.net:8080")).s === 400);
check("والصفحات تُقرأ من مواقع أخرى (الجوال على ts.net)", (await up("fac.tail1.ts.net")).h.get("Access-Control-Allow-Origin") === "*");
const rt = await W.fetch(new Request("https://x.dev/m/c/" + id + "/boxes?b=1"), env, {});
check("و/m/c/* تُفتح من صفحة الرابط نفسها", (await rt.text()) === "page /m/");
console.log(`\n${ok} ✔  ${bad} ✘`); process.exit(bad ? 1 : 0);
