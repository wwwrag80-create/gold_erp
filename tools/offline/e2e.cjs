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
  console.log('── 1) جهاز المصنع يعمل: الحفظ على الجوال');
  await page.goto(base);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  const ctl = await page.evaluate(() => !!navigator.serviceWorker.controller);
  check('عامل الخدمة يعمل على الجوال', ctl);
  check('لوحة «📲 النسخة على جوالي» في الرئيسية', await page.isVisible('#mwoffp'));
  await page.click('#mwsave');
  await page.waitForFunction(() => /حُفظ كل شيء/.test(document.getElementById('mwprog').textContent), null, { timeout: 120000 });
  const n = await cacheCount(page);
  const listed = await page.evaluate(async b => (await (await fetch(b + '/offline/list')).json()).urls.length, base);
  check('«حفظ كل شيء» حفظ كل الصفحات (الرئيسية · الصناديق · الكشوف · التحليل · الدليل…)', n >= listed && listed >= 12, { n, listed });
  const stmtUrl = base + '/stmt?acc=' + cfg.acc;
  const inList = await page.evaluate(async b => (await (await fetch(b + '/offline/list')).json()).urls, base);
  check('كشف كل عميلٍ في قائمة «حفظ كل شيء»', inList.some(u => u.endsWith('/stmt?acc=' + cfg.acc)));
  await page.goto(stmtUrl);
  const liveRows = await page.locator('#stmtbox tr[data-s]').count();
  console.log('── 2) أُطفئ جهاز المصنع');
  await stop(srv);
  await page.goto(stmtUrl);
  check('الكشف يفتح من الجوال والجهاز مطفأ', await page.locator('#stmtbox tr[data-s]').count() === liveRows && liveRows > 0, { liveRows });
  check('وشريطٌ أحمر يقول إنها آخر نسخةٍ محفوظة وبتاريخها', /آخر نسخةٍ محفوظة على جوالك \(\d{4}-/.test(await page.locator('#mwoff').textContent()));
  check('ويُفتح على آخر العمليات كعادته', await page.evaluate(() => { const b = document.getElementById('stmtbox'); return Math.abs(b.scrollTop + b.clientHeight - b.scrollHeight) < 3 && !!b.querySelector('tr.last'); }));
  await page.goto(base + '/boxes');
  check('والصناديق كذلك', await page.isVisible('#mwoff') && /الصناديق/.test(await page.title()));
  await page.goto(base + '?tab=guide');
  check('ودليل الموديلات', await page.isVisible('#mwoff'));
  await page.goto(base + '/stmt?acc=987654');
  check('صفحةٌ لم تُحفظ: قائمة الصفحات المحفوظة', /لم تُحفظ على جوالك بعد/.test(await page.content()) && await page.locator('li a').count() >= 10);
  await page.goto(stmtUrl);
  const post = await page.evaluate(async b => { const r = await fetch(b + '/api/post/receipt', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } }); return { s: r.status, j: await r.json() }; }, base);
  check('التسجيل والجهاز مطفأ: رسالة واضحة لا تعليق', post.s === 503 && /جهاز المصنع مغلق/.test(post.j.error), post);
  console.log('── 3) عاد جهاز المصنع');
  srv = await start(cfg.port);
  await page.waitForFunction(() => !document.getElementById('mwoff'), null, { timeout: 30000 }).catch(() => {});
  check('الرابط يعود حيّاً وحده (يختفي الشريط الأحمر)', !(await page.isVisible('#mwoff')));
  console.log('── 4) تغيّرت البيانات على جهاز المصنع');
  const before = await page.locator('#stmtbox tr[data-s]').count();
  fs.writeFileSync(CFG + '.cmd', 'post');
  const t0 = Date.now();
  await page.waitForFunction(n => document.querySelectorAll('#stmtbox tr[data-s]').length > n, before, { timeout: 100000 }).catch(() => {});
  const after = await page.locator('#stmtbox tr[data-s]').count();
  if (after === before) console.log('    diag', JSON.stringify(await page.evaluate(async b => ({
    bar: !!document.querySelector('.mwnew'), off: !!document.getElementById('mwoff'), url: location.href,
    pv: document.documentElement.getAttribute('data-ver'), live: document.body.getAttribute('data-live'),
    sv: (await (await fetch(b + '/ver', { cache: 'no-store' })).json()).v }), base)));
  check('الصفحة تتحدّث وحدها خلال دقيقة تقريباً (القيد الجديد ظاهر)', after === before + 1 && /777/.test(await page.content()), { before, after, sec: Math.round((Date.now() - t0) / 1000) });
  console.log('── 5) المسح والخروج');
  await page.goto(base);
  await page.click('#mwwipe');
  await page.waitForFunction(() => /مُسحت النسخة/.test(document.getElementById('mwprog').textContent));
  check('«🗑 مسح النسخة من هذا الجوال» يمسحها كلها', await cacheCount(page) === 0);
  await page.goto(stmtUrl);
  check('ثم تُحفظ الصفحة من جديد حين تُفتح', await cacheCount(page) === 1);
  await page.goto(base + '/logout');
  await page.waitForTimeout(500);
  const left = await page.evaluate(async u => { const c = await caches.open('mw-pages-v1');
    return { n: (await c.keys()).length, stmt: !!(await c.match(u)) }; }, stmtUrl);
  check('«خروج» يمسح ما حُفظ (يبقى ما فُتح بعده فقط)', !left.stmt && left.n <= 1, left);
  await browser.close();
  await stop(srv);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
