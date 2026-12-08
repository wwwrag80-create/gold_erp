// تحديث الرابط في الخلفية بطرقة جهاز المصنع (5.12.28) — من طرفٍ لطرف في Chromium
//   xvfb-run -a node tools/offline/e2e_push.cjs <مجلد-مؤقت>
// (بشاشةٍ — ولو افتراضية: Chromium بلا شاشة لا يعرض الإشعارات أبداً)
// الرابط مغلق ← حركةٌ في المصنع ← طرقة ← أطفئ «جهاز المصنع» ← افتح الرابط:
// الحركة الجديدة فيه. وطرقةٌ والجهاز مطفأ ← ينتظر ← يعود الجهاز ← يُكمل وحده.
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/push_');
const CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info) + ']' : '')); }
}
let OUT = '';
function start(port) {
  return new Promise((res, rej) => {
    const args = [path.join(ROOT, 'tools/offline/server.py'), CFG];
    if (port) args.push(String(port));
    const p = spawn('python3', args, { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    let out = '';
    p.stdout.on('data', d => { out += d; OUT += d; if (/ready /.test(out)) res(p); });
    p.stderr.on('data', () => {});
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out)));
    setTimeout(() => rej(new Error('server timeout')), 120000);
  });
}
function stop(p) { return new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); }); }
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function post() { const n = (OUT.match(/posted/g) || []).length; fs.writeFileSync(CFG + '.cmd', 'post');
  for (let i = 0; i < 60 && (OUT.match(/posted/g) || []).length === n; i++) await sleep(200); }
async function until(fn, ms, every) { const end = Date.now() + ms; let v;
  while (Date.now() < end) { v = await fn(); if (v) return v; await sleep(every || 500); } return v; }

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const base = cfg.url, origin = new URL(base).origin, stmtUrl = base + '/stmt?acc=' + cfg.acc;
  const browser = await chromium.launch({ headless: !process.env.DISPLAY });

  console.log('── 1) بلا بطاقةٍ ولا زرّ: الجوال يسأل مع أول لمسة');
  const c0 = await browser.newContext({ viewport: { width: 390, height: 800 } });
  // سؤال الجوال نفسه (نافذة النظام) لا يُرى في الفحص — يُسجَّل متى طُلب
  await c0.addInitScript(() => { window.__asked = 0; const f = () => { window.__asked++; return Promise.resolve('default'); };
    try { Notification.requestPermission = f; } catch (_) {} });
  const p0 = await c0.newPage();
  await p0.goto(base); await p0.evaluate(() => navigator.serviceWorker.ready); await p0.reload();
  await sleep(3200);
  check('لا بطاقة ولا زرّ «تفعيل» في الرابط', (await p0.locator('#mwpush, button:has-text("تفعيل")').count()) === 0);
  check('ولا يسأل الجوال قبل أن يلمس المستخدم شيئاً', (await p0.evaluate(() => window.__asked)) === 0);
  const link = p0.locator('a[href*="/boxes"]').first();
  const to = await link.evaluate(a => a.href);
  await link.click();
  await p0.waitForURL(u => String(u).indexOf('/boxes') >= 0, { timeout: 10000 }).catch(() => {});
  check('أول لمسة (ولو على رابط) تُظهر سؤال الجوال «السماح بالإشعارات؟» — ثم ينتقل إلى ما لمسه',
    p0.url() === to, { url: p0.url(), to });
  const asked1 = await p0.evaluate(() => +(localStorage.getItem('mw_push_n') || 0));
  check('سُئل مرةً واحدة', asked1 === 1, asked1);
  await c0.close();

  console.log('── 2) جوالٌ فعّل التحديث: الرابط مغلق والشاشة مطفأة');
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  await ctx.grantPermissions(['notifications'], { origin });
  const page = await ctx.newPage();
  await page.goto(base); await page.evaluate(() => navigator.serviceWorker.ready); await page.reload();
  await sleep(3200);
  // النسخة الأولى كاملة
  const full = await until(async () => page.evaluate(async b => {
    const L = (await (await fetch(b + '/offline/list', { cache: 'no-store' })).json()).pages;
    const P = await caches.open('mw-pages-v1'); let miss = 0;
    for (const it of L) if (!it.img && !(await P.match(new URL(it.u, location.href).href))) miss++;
    return miss === 0; }, base), 120000, 1500);
  check('النسخة محفوظة على الجوال', !!full);
  const n777 = () => page.evaluate(() => [].filter.call(document.querySelectorAll('#stmtbox tr[data-s]'),
    r => /777\.00/.test(r.textContent)).length);
  await page.goto(stmtUrl);
  const before = await n777();
  const cdp = await ctx.newCDPSession(page);
  let regs = [];
  cdp.on('ServiceWorker.workerRegistrationUpdated', e => { regs = regs.concat(e.registrations); });
  await cdp.send('ServiceWorker.enable');
  const reg = await until(async () => regs.find(r => r.scopeURL.indexOf(base) === 0 && !r.isDeleted), 5000);
  check('عامل الرابط مسجَّل على الجوال', !!reg, regs);
  // الرابط مفتوحٌ ظاهر: طرقةٌ (إن وصلت) تحفظ بلا أي إشعار
  await cdp.send('ServiceWorker.deliverPushMessage', { origin, registrationId: reg.registrationId, data: '' });
  let seenNote = 0;
  for (let k = 0; k < 40; k++) { seenNote += await page.evaluate(async b => (await (await navigator.serviceWorker.getRegistration(b + '/'))
    .getNotifications({ tag: 'mw-sync' })).length, base); await sleep(100); }
  check('والرابط مفتوحٌ أمامه: لا إشعار أبداً', seenNote === 0, seenNote);
  await page.goto('about:blank');                       // الرابط مغلق
  await cdp.send('ServiceWorker.stopAllWorkers');        // والعامل نائم (الشاشة مطفأة)
  await post();                                          // حركةٌ جديدة في المصنع
  // صفحةٌ من الموقع نفسه خارج الرابط — تقرأ ما على الجوال (النسخة والإشعارات) ولا تفتح الرابط
  const probe = await ctx.newPage();
  await probe.goto(origin + '/__probe').catch(() => {});
  const SWE = (fn, arg) => probe.evaluate(fn, arg).catch(e => 'ERR ' + e.message);
  const NOTES = () => SWE(async b => { const r = await navigator.serviceWorker.getRegistration(b + '/');
    if (!r) return 'no-reg'; return (await r.getNotifications({ tag: 'mw-sync' })).map(n => ({ t: n.title, b: n.body, s: n.silent })); }, base);
  const runs0 = await SWE(() => 0);
  await cdp.send('ServiceWorker.deliverPushMessage', { origin, registrationId: reg.registrationId, data: '' });
  const t0 = Date.now();
  const woke = await until(async () => { const L = await NOTES(); return Array.isArray(L) && L.length ? L : null; }, 20000, 100);
  const tShown = Date.now();
  const goneAt = await until(async () => { const L = await NOTES(); return Array.isArray(L) && !L.length ? Date.now() : null; }, 10000, 100);
  check('الطرقة توقظ عامل الرابط وهو نائم والرابط مغلق', !!woke && runs0 === 0, woke);
  const saved = await until(async () => SWE(async u => {
    const r = await (await caches.open('mw-pages-v1')).match(u); if (!r) return false;
    const t = await r.text(); return (t.match(/777\.00/g) || []).length > 0; }, stmtUrl), 20000);
  check('فيأخذ الحركة الجديدة من جهاز المصنع ويحفظها على الجوال — بلا فتح الرابط', saved === true, saved);
  const notes = woke;
  check('والرابط مغلق: إشعارٌ صامت (يشترطه الجوال لكل تحديثٍ في الخلفية)', Array.isArray(notes) && notes.length === 1
    && notes[0].t === 'الرابط محدَّث ✓' && notes[0].s === true, notes);
  check('ويُغلق وحده بعد لحظةٍ ونصف', goneAt && goneAt - tShown <= 2600, { ms: goneAt ? goneAt - tShown : null });

  console.log('── 3) أُطفئ جهاز المصنع: الرابط يُفتح على آخر حركة');
  await stop(srv);
  await page.goto(stmtUrl);
  const off = await page.evaluate(() => !!document.getElementById('mwoff'));
  const after = await n777();
  check('الكشف من الجوال (الجهاز مطفأ) وفيه الحركة التي حدثت والرابط مغلق', off && after === before + 1, { off, before, after });

  console.log('── 4) طرقةٌ والطريق مقطوع ← يُكمل وحده حين يعود');
  await page.goto('about:blank');
  await cdp.send('ServiceWorker.stopAllWorkers');
  await cdp.send('ServiceWorker.deliverPushMessage', { origin, registrationId: reg.registrationId, data: '' });
  const n2 = await until(async () => { const L = await NOTES(); return Array.isArray(L) && L.length ? L[0].t : ''; }, 40000, 1000);
  check('لم يصل جهاز المصنع: «الرابط ينتظر الاتصال» — بلا خطأ ولا مسحٍ للنسخة', n2 === 'الرابط ينتظر الاتصال', n2);
  srv = await start(cfg.port);                           // عاد الجهاز
  await post();                                          // وحركةٌ أخرى
  await cdp.send('ServiceWorker.dispatchSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-pages', lastChance: false });
  const got2 = await until(async () => (await SWE(async u => {
    const r = await (await caches.open('mw-pages-v1')).match(u); if (!r) return 0;
    return ((await r.text()).match(/777\.00/g) || []).length; }, stmtUrl)) >= 2 ? true : false, 30000, 1000);
  check('عاد الاتصال (مزامنة الخلفية): يُكمل الحفظ وحده بلا فتح الرابط ولا زر', got2 === true, got2);

  await browser.close();
  await stop(srv);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
