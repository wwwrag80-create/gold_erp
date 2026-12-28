// «كل صفحةٍ في الرابط بآخر ما في الجهاز» (5.12.122): خادم البرنامج الحقيقي + Chromium
//   node tools/offline/e2e_fresh.cjs [live|sweep|off|gold|upgrade <مجلد-النسخة-القديمة>]
// الحَكَم واحدٌ لكل صفحة: بصمة ما تعرضه (data-h) = بصمة ما يرسمه الجهاز الآن
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const http = require('http'), fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const PART = process.argv[2] || 'live', OLD = process.argv[3] || '';
const TMP = fs.mkdtempSync('/tmp/fresh_'), CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info).slice(0, 900) + ']' : '')); }
}
const now = () => performance.now();
const day0 = () => { const d = new Date(), z = x => (x < 10 ? '0' : '') + x; return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()); };
const nap = ms => new Promise(r => setTimeout(r, ms));
function start(port, root) {
  return new Promise((res, rej) => {
    const args = [path.join(root || ROOT, 'tools/offline/server.py'), CFG]; if (port) args.push(String(port));
    const p = spawn('python3', args, { cwd: root || ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    let out = ''; p.stdout.on('data', d => { out += d; if (/ready /.test(out)) res(p); }); p.stderr.on('data', d => { if (process.env.DBG) process.stderr.write(d); });
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out))); setTimeout(() => rej(new Error('server timeout')), 90000);
  });
}
const stop = p => new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); });
async function change(kind, val) {
  try { fs.unlinkSync(CFG + '.last'); } catch (_) {}
  fs.writeFileSync(CFG + '.cmd', 'fresh ' + kind + ' ' + (val || ''));
  for (let i = 0; i < 150 && !fs.existsSync(CFG + '.last'); i++) await nap(100);
  return JSON.parse(fs.readFileSync(CFG + '.last', 'utf8'));
}
// ما يرسمه الجهاز نفسه الآن (بلا متصفحٍ ولا نسخة) — بصمته ونصّه
const truth = u => new Promise(r => http.get(u, { headers: { Accept: 'text/html,image/webp' } }, res => { let b = ''; res.setEncoding('utf8');
  res.on('data', d => { b += d; }); res.on('end', () => r({ h: res.headers['x-mw-h'] || '', b })); }).on('error', () => r({ h: 'x', b: '' })));
const shown = pg => pg.evaluate(() => document.documentElement.getAttribute('data-h') || '').catch(() => '');
async function until(fn, ms) { const t = now(); while (now() - t < ms) { const v = await fn(); if (v) return now() - t || 1; await nap(200); } return 0; }
// كم ثانيةً حتى تعرض الصفحة ما في الجهاز؟ (0 = لم تفعل)
const settle = (pg, u, ms) => until(async () => { const a = await shown(pg), t = await truth(u);
  return t.h ? a === t.h : pg.evaluate(() => /حُذف هذا المستند/.test(document.body.textContent)).catch(() => false); }, ms || 15000);
const inCache = (pg, base) => pg.evaluate(async b => {
  const j = await (await fetch(b + '/offline/list', { cache: 'no-store' })).json(), P = await caches.open('mw-pages-v1'); let miss = 0;
  for (const it of j.pages) { if (it.img) continue; const x = await P.match(new URL(it.u, location.href).href);
    if (!x || (it.f && x.headers.get('X-MW-F') !== encodeURIComponent(it.f))) miss++; } return miss; }, base).catch(() => 999);

(async () => {
  let srv = await start(0, OLD);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8')), base = cfg.url, org = new URL(base).origin;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  const list = async () => (JSON.parse((await truth(base + '/offline/list')).b)).pages.filter(p => !p.img && !/\/offline\//.test(p.u)).map(p => org + p.u);
  fs.writeFileSync(CFG + '.cmd', 'ops on'); await until(() => !fs.existsSync(CFG + '.cmd'), 5000); await nap(300);
  await page.goto(base); await page.evaluate(() => navigator.serviceWorker.ready); await page.reload();

  if (PART === 'live') {
    const v = await change('receipt', '321'), W = v.acc;
    console.log('── كل صفحةٍ مفتوحةٍ الآن: التغيير في البرنامج يظهر عليها وحده');
    const U = { 'الدليل': '?tab=guide', 'الجهات': '?tab=customers&party=customer', 'الصناديق': '/boxes', 'الحركة': '/moves?per=all&g=all',
      'كشف العميل': '/stmt?acc=' + W, 'كشف مفروز': '/stmt?acc=' + W + '&per=all', 'ورقة السند': '/doc/vouchers/' + v.voucher,
      'سجل الضريبية': '/taxs?tab=reg', 'سند قبض': '/ops/receipt', 'سند يُكتب فيه': '/ops/payment' };
    const T = {}; for (const k of Object.keys(U)) { T[k] = await ctx.newPage(); await T[k].goto(base + U[k]); }
    const fl = await T['كشف مفروز'].evaluate(() => { const q = document.querySelector('#q,#lgq,#mq'); if (!q) return ''; q.value = 'سند'; q.dispatchEvent(new Event('input', { bubbles: true })); return '#' + q.id; });
    await T['سند يُكتب فيه'].evaluate(() => { const i = [].find.call(document.querySelectorAll('textarea,input'), x => /^(text|textarea)$/.test(x.type) && !x.readOnly && !x.disabled); i.id = i.id || 'mine'; window.__mine = 1; i.scrollIntoView({ block: 'center' }); i.setAttribute('data-mine', '1'); });
    await T['سند يُكتب فيه'].locator('[data-mine]').pressSequentially('أكتب الآن');
    const steps = [['receipt', '55', 'سندٌ جديد'], ['note', 'بيانٌ معدّل', 'بيان السند وحده'], ['date', new Date(Date.now() - 864e5 * 2).toISOString().slice(0, 10), 'تاريخ السند وحده'],
      ['split', '', 'مبلغان بدل مبلغ والمجموع كما هو'], ['name', 'عميل باسمٍ جديد', 'اسم العميل'], ['box', 'صندوقٌ باسمٍ جديد', 'اسم الصندوق'],
      ['weight', '8.25', 'وزن طقم'], ['photo', '', 'صورة موديل'], ['tax', 'T-5', 'فاتورة ضريبية'], ['delete', '', 'حذف العملية الأخيرة']];
    const live = Object.keys(U).filter(k => k !== 'سند يُكتب فيه');
    for (const [k, val, nm] of steps) {
      if (k === 'note') { const w = await change('who'); U['ورقة السند'] = '/doc/vouchers/' + w.last; await T['ورقة السند'].goto(base + U['ورقة السند']); await settle(T['ورقة السند'], base + U['ورقة السند']); }
      const was = {}; for (const n of live) was[n] = await shown(T[n]);
      await change(k, val);
      const sec = await Promise.all(live.map(n => settle(T[n], base + U[n], 14000)));
      const moved = []; for (const n of live) if (await shown(T[n]) !== was[n]) moved.push(n);
      const late = live.filter((n, i) => !sec[i]);
      if (late.length && process.env.DBG) for (const n of late) console.log('   ··', n, await T[n].evaluate(async () => { const c = await (await caches.open('mw-pages-v1')).match(location.href);
        return { url: location.href, h: document.documentElement.dataset.h, ver: document.documentElement.dataset.ver, off: !!document.getElementById('mwoff'), chk: !!document.getElementById('mwchk'), live: (document.querySelector('.live') || {}).textContent,
          c: c && [c.headers.get('X-MW-H'), c.headers.get('X-MW-V'), c.headers.get('X-MW-F')], v: await (await fetch(document.documentElement.dataset.base + '/ver')).text() }; }), (await truth(base + U[n])).h);
      check(`${nm}: كل الصفحات المفتوحة (${live.length}) كما في الجهاز خلال ${(Math.max(...sec) / 1000).toFixed(1)} ث — وتغيّر منها ${moved.length}`, !late.length && moved.length > 0, { late, moved });
    }
    check('والبحث الذي كتبه في الكشف باقٍ بعد كل تجدّد', fl && await T['كشف مفروز'].evaluate(s => document.querySelector(s).value, fl) === 'سند', fl);
    check('والسند الذي يكتب فيه لم يُمسّ', await T['سند يُكتب فيه'].evaluate(() => window.__mine === 1 && [].some.call(document.querySelectorAll('textarea,input'), i => i.value === 'أكتب الآن')));
    await T['ورقة السند'].goto(base + '/doc/vouchers/' + v.voucher);
    check('وورقة السند بالبيان الذي حُفظ له', (await T['ورقة السند'].textContent('body')).includes('بيان أول'));
  }

  if (PART === 'sweep' || PART === 'upgrade') {
    const full = await until(async () => (await inCache(page, base)) === 0, 45000);
    if (process.env.DBG) console.log('   ·· حُفظ خلال', full, await inCache(page, base));
    if (PART === 'sweep') {
      console.log('── كل صفحات الرابط محفوظة على الجوال، ثم تغيّر كل شيءٍ في الجهاز والرابط مغلق');
      await page.goto('about:blank'); await nap(500);
      for (const [k, v] of [['receipt', '99'], ['note', 'بعد الإغلاق'], ['name', 'اسمٌ بعد الإغلاق'], ['box', 'صندوقٌ بعد الإغلاق'], ['weight', '6.5'], ['photo', '']]) await change(k, v);
    } else {
      console.log('── الجوال محفوظٌ عليه من إصدارٍ سابق، ثم تحدّث البرنامج على الجهاز');
      await page.goto('about:blank'); await stop(srv); srv = await start(cfg.port); await change('receipt', '44'); await change('name', 'اسمٌ بعد التحديث');
    }
    const L = await list(), P = [page]; for (let i = 0; i < 4; i++) P.push(await ctx.newPage());
    const wrong = []; let next = 0, slow = 0; const t0 = now();
    await Promise.all(P.map(async pg => { while (next < L.length && now() - t0 < 60000) { const u = L[next++]; await pg.goto(u, { timeout: 15000 }).catch(() => {});
      const s = await settle(pg, u, 12000); if (!s) wrong.push(u.slice(base.length)); else slow = Math.max(slow, s); } }));
    check(`${L.length} صفحة فُتحت واحدةً واحدة: كلٌّ تعرض ما في الجهاز الآن (أبطؤها ${(slow / 1000).toFixed(1)} ث · الكل ${Math.round((now() - t0) / 1000)} ث)`, !wrong.length && next >= L.length, { n: wrong.length, wrong: wrong.slice(0, 8), next });
  }

  if (PART === 'off') {
    console.log('── الرابط مفتوح، تغيّر كل شيء، ثم انطفأ الجهاز: آخر ما كان فيه');
    await until(async () => (await inCache(page, base)) === 0, 60000);
    const extra = ['/moves?per=week&g=all', '/stmt?acc=' + cfg.acc + '&per=month'].map(x => base + x);   // فتراتٌ زارها بنفسه
    for (const u of extra) await page.goto(u);
    const gone = base + '/doc/vouchers/' + (await change('receipt', '12')).voucher; await page.goto(gone); const had = await shown(page);
    await page.goto(base); await change('delete');                       // مستندٌ زاره ثم حُذف
    for (const [k, v] of [['receipt', '99'], ['note', 'قبل الانطفاء'], ['name', 'اسمٌ قبل الانطفاء'], ['weight', '6.5'], ['photo', '']]) await change(k, v);
    const L = (await list()).concat(extra), want = {}; for (const u of L) want[u] = (await truth(u)).h;
    // لا يفتح شيئاً: الرابط على صفحته وحدها — والصفحات كلها تُجدَّد وراءه
    const st = async () => page.evaluate(async w => { const c = await caches.open('mw-pages-v1'); const out = [];
      for (const u of Object.keys(w)) { const x = await c.match(u); if (!x || x.headers.get('X-MW-H') !== w[u]) out.push(u); } return out; }, want).catch(() => ['?']);
    let left = await st(); const t0 = now(); while (left.length && now() - t0 < 110000) { await nap(1000); left = await st(); }
    check(`${L.length} صفحة على الجوال كلها بآخر ما في الجهاز خلال ${Math.round((now() - t0) / 1000)} ث وبلا فتح أيٍّ منها (ومعها الفترات التي زارها)`, !left.length, { n: left.length, left: left.slice(0, 8).map(u => u.slice(base.length)) });
    check('ومستندٌ حُذف في الجهاز أُزيل من الجوال', !!had && await until(() => page.evaluate(async u => !(await (await caches.open('mw-pages-v1')).match(u)), gone), 30000), { had });
    await stop(srv);
    const wrong = []; for (const u of L.filter((_, i) => i % 5 === 0).concat(extra)) { await page.goto(u); if (await shown(page) !== want[u]) wrong.push(u.slice(base.length)); }
    check('والجهاز مطفأ: ما يُفتح هو آخر ما كان فيه', !wrong.length, wrong);
    const no = base + '/stmt?acc=999999'; await page.goto(no);
    check('وصفحةٌ ليست محفوظة لا تُعرض مكانها صفحةُ حسابٍ آخر', !(await page.locator('#stmtbox').count()), page.url());
  }
  if (PART === 'gold') {
    console.log('── «الذهب المشغول» من لوحة الصناديق (بلاغ المستخدم: آخر حركةٍ فيه قديمة)');
    // كما يفتحه المدير: الصناديق ← قسمه ← ينقر اسم الحساب
    const tap = async () => { await page.goto(base + '/boxes'); const at = () => page.evaluate(() => { const a = [].find.call(document.querySelectorAll('a[href*="/stmt?"]'), x => /الذهب المشغول/.test((x.closest('tr') || x).textContent)); return a ? a.href : ''; });
      let h = await at(); if (!h) for (const t of await page.evaluate(() => [].map.call(document.querySelectorAll('.btiles a[href]'), x => x.href))) { await page.goto(t); h = await at(); if (h) break; }
      if (!h) return { h: '' }; await page.goto(h); await nap(400);
      return page.evaluate(h => { const r = [].slice.call(document.querySelectorAll('#stmtbox tr[data-s]')).pop(); return { h: h.replace(/.*\/stmt/, '/stmt'), n: document.querySelectorAll('#stmtbox tr[data-s]').length,
        date: r ? r.cells[0].textContent.trim() : '', op: r ? r.cells[1].textContent.trim() : '', live: (document.querySelector('.live') || {}).textContent.trim().slice(0, 32) }; }, h); };
    await change('pin', '1200'); await page.goto(base);
    await until(async () => (await inCache(page, base)) === 0, 45000);
    const a = await tap(); await page.goto(base);
    await change('sale', '8103');                                       // بيعُ طقمٍ في البرنامج اليوم
    await nap(1500); const want = ((await truth(base + a.h)).b.match(/<tr data-s=/g) || []).length || 0;
    await nap(32000); await stop(srv);                                  // ثم أُطفئ الجهاز
    const b = await tap(), today = day0();
    check(`الكشف قبل البيع ${a.n} حركات آخرها ${a.date}، وبعده ${b.n} آخرها ${b.date}`, a.n > 0 && b.n === a.n + 1 && b.date === today, { a, b, want });
  }
  await browser.close(); try { srv.kill('SIGKILL'); } catch (_) {}
  console.log(`\n${ok} ✔ · ${bad} ✘`); process.exit(bad ? 1 : 0);
})().catch(e => { console.log('  ✘ ' + (e && e.stack || e)); process.exit(1); });
