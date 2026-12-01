// «النسخة على جوال المدير» من طرفٍ لطرف (5.11.5): خادم البرنامج الحقيقي + Chromium
//   node tools/offline/e2e.cjs <مجلد-مؤقت>
// احفظ كل شيء ← أطفئ «جهاز المصنع» ← تصفّح من الجوال ← أعده ← غيّر البيانات ← اخرج
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/offline_');
const CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info) + ']' : '')); }
}
function start(port) {
  return new Promise((res, rej) => {
    const args = [path.join(ROOT, 'tools/offline/server.py'), CFG];
    if (port) args.push(String(port));
    const p = spawn('python3', args, { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    let out = '';
    p.stdout.on('data', d => { out += d; if (/ready /.test(out)) res(p); });
    p.stderr.on('data', () => {});
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out)));
    setTimeout(() => rej(new Error('server timeout')), 120000);
  });
}
function stop(p) { return new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); }); }
const cacheCount = page => page.evaluate(async () => {
  const c = await caches.open('mw-pages-v1'); return (await c.keys()).length; });

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const base = cfg.url;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  console.log('── 1) جهاز المصنع يعمل: يحفظ الجوال كل شيء وحده');
  await page.goto(base);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  check('عامل الخدمة يعمل على الجوال', await page.evaluate(() => !!navigator.serviceWorker.controller));
  check('الرابط نظيف: لا لوحة ولا زرّ للنسخة', await page.locator('#mwoffp, #mwsave, #mwwipe, .mwnew').count() === 0);
  const list = await page.evaluate(async b => (await (await fetch(b + '/offline/list')).json()), base);
  const total = list.pages.length;
  await page.waitForFunction(n => { try { return Object.keys(JSON.parse(localStorage.getItem('mw_sync_map') || '{}')).length >= n; } catch (_) { return false; } }, total, { timeout: 180000 }).catch(() => {});
  const n = await cacheCount(page);
  check('حفظ كل الصفحات وحده بلا نقر (الرئيسية · الصناديق · الكشوف · التحليل · الدليل…)', n >= total && total >= 12, { n, total });
  const stmtUrl = base + '/stmt?acc=' + cfg.acc;
  check('كشف كل عميلٍ فيها وبصمةُ حسابه', list.pages.some(p => p.u.endsWith('/stmt?acc=' + cfg.acc) && p.f));
  await page.goto(stmtUrl);
  const liveRows = await page.locator('#stmtbox tr[data-s]').count();
  check('والصفحة حيّة: «● مباشر»', /● مباشر/.test(await page.locator('.live').textContent()));
  console.log('── 2) أُطفئ جهاز المصنع');
  await stop(srv);
  await page.goto(stmtUrl);
  check('الكشف يفتح من الجوال والجهاز مطفأ', await page.locator('#stmtbox tr[data-s]').count() === liveRows && liveRows > 0, { liveRows });
  const lbl = await page.locator('.live').textContent();
  check('بلا شريطٍ ولا شرح: «● مباشر» صار «● آخر تحديث» بوقت النسخة', /● آخر تحديث · \d{4}-/.test(lbl) && !/مباشر/.test(lbl) && await page.locator('#mwoff').count() === 1 && !(await page.isVisible('#mwoff')), lbl);
  check('ويُفتح على آخر العمليات كعادته', await page.evaluate(() => { const b = document.getElementById('stmtbox'); return Math.abs(b.scrollTop + b.clientHeight - b.scrollHeight) < 3 && !!b.querySelector('tr.last'); }));
  await page.goto(base + '/boxes');
  check('والصناديق كذلك', /الصناديق/.test(await page.title()) && await page.locator('#mwoff').count() === 1);
  await page.goto(base + '?tab=guide');
  check('ودليل الموديلات', await page.locator('#mwoff').count() === 1);
  await page.goto(stmtUrl + '&per=month');
  check('صفحةٌ لم تُحفظ بعينها: أقرب محفوظ (الكشف نفسه) بلا رسائل', await page.locator('#stmtbox tr[data-s]').count() === liveRows);
  await page.goto(stmtUrl);
  const post = await page.evaluate(async b => { const r = await fetch(b + '/api/post/receipt', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } }); return { s: r.status, j: await r.json() }; }, base);
  check('التسجيل والجهاز مطفأ: رسالة قصيرة لا تعليق', post.s === 503 && /جهاز المصنع/.test(post.j.error), post);
  console.log('── 3) عاد جهاز المصنع');
  srv = await start(cfg.port);
  await page.waitForFunction(() => !document.getElementById('mwoff'), null, { timeout: 90000 }).catch(() => {});
  check('الرابط يعود حيّاً وحده («● مباشر»)', await page.locator('#mwoff').count() === 0 && /● مباشر/.test(await page.locator('.live').textContent()));
  console.log('── 4) تغيّرت البيانات على جهاز المصنع');
  const map0 = await page.evaluate(() => JSON.parse(localStorage.getItem('mw_sync_map') || '{}'));
  const before = await page.locator('#stmtbox tr[data-s]').count();
  fs.writeFileSync(CFG + '.cmd', 'post');
  const t0 = Date.now();
  await page.waitForFunction(n => document.querySelectorAll('#stmtbox tr[data-s]').length > n, before, { timeout: 100000 }).catch(() => {});
  const after = await page.locator('#stmtbox tr[data-s]').count();
  check('الصفحة تتحدّث وحدها خلال دقيقة تقريباً بلا زرّ (القيد الجديد ظاهر)', after === before + 1 && /777/.test(await page.content()) && await page.locator('.mwnew').count() === 0, { before, after, sec: Math.round((Date.now() - t0) / 1000) });
  await page.waitForTimeout(12000);
  const map1 = await page.evaluate(() => JSON.parse(localStorage.getItem('mw_sync_map') || '{}'));
  const mine = Object.keys(map1).find(u => u.endsWith('/stmt?acc=' + cfg.acc));
  const others = Object.keys(map0).filter(u => /\/stmt\?acc=/.test(u) && u !== mine);
  const refetched = others.filter(u => map1[u] && map0[u] && map1[u].t !== map0[u].t);
  check('ولا يُنزَّل من جديد إلا ما تغيّر: كشف الحساب الذي تحرّك وحده', map1[mine] && map0[mine] && map1[mine].f !== map0[mine].f && refetched.length === 0, { mine: !!mine, others: others.length, refetched: refetched.length });
  console.log('── 5) الخروج يمسح النسخة');
  await page.goto(base + '/logout');
  await page.waitForTimeout(500);
  const left = await page.evaluate(async u => { const c = await caches.open('mw-pages-v1');
    return { n: (await c.keys()).length, stmt: !!(await c.match(u)) }; }, stmtUrl);
  check('«خروج» يمسح ما حُفظ', !left.stmt && left.n <= 1, left);
  await browser.close();
  await stop(srv);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
