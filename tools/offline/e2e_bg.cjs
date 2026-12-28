// الرابط يتحدّث في الخلفية بصمت — بلا إشعاراتٍ ولا سؤالٍ أبداً (5.12.30) — Chromium حقيقي
//   xvfb-run -a node tools/offline/e2e_bg.cjs <مجلد-مؤقت>
// (بشاشةٍ ولو افتراضية: فيها يستطيع Chromium إظهار الإشعارات — فيُثبت الفحص أنه لا يُظهر شيئاً)
// يُفتح الرابط فيتفعّل وحده ← يُغلق والحفظ لم يكتمل ← يُكمله المتصفح وحده ← حركةٌ والرابط
// مغلق ← تحديثٌ دوري صامت ← طرقةٌ متأخرة من التحديث السابق تُحفظ بلا إشعار ← يُطفأ الجهاز.
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/bg_');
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
  // إذن الإشعارات ممنوحٌ في الفحص — فلو حاول الرابط إظهار إشعارٍ لظهر وكُشف.
  // ومزامنة الخلفية مسموحةٌ كما هي في Chrome افتراضاً (منح إذنٍ واحد هنا يرفض غيره)
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  await ctx.grantPermissions(['notifications', 'background-sync'], { origin });
  await ctx.addInitScript(() => { window.__asked = 0; try { Notification.requestPermission = () => { window.__asked++; return Promise.resolve('default'); }; } catch (_) {}
    // ما يطلبه الرابط من «مزامنة الخلفية» (والطلب يمضي إلى المتصفح كما هو)
    window.__syncs = []; try { const f = SyncManager.prototype.register;
      SyncManager.prototype.register = function (t) { window.__syncs.push(t); return f.apply(this, arguments).then(r => { window.__syncs.push('ok:' + t); return r; }, e => { window.__syncs.push('err:' + e.message); throw e; }); }; } catch (_) {} });
  const page = await ctx.newPage();
  const probe = await ctx.newPage();                    // صفحةٌ من الموقع خارج الرابط — تقرأ ما على الجوال
  await probe.goto(origin + '/__probe').catch(() => {});
  const P = (fn, arg) => probe.evaluate(fn, arg).catch(e => 'ERR ' + e.message);
  const REG = `navigator.serviceWorker.getRegistration(${JSON.stringify(base + '/')})`;
  const notes = () => P(new Function(`return ${REG}.then(r => r ? r.getNotifications() : []).then(L => L.length);`));
  const missing = () => P(async b => { const L = (await (await fetch(b + '/offline/list', { cache: 'no-store' })).json()).pages;
    const C = await caches.open('mw-pages-v1'); let m = 0;
    for (const it of L) if (!it.img && !(await C.match(new URL(it.u, location.href).href))) m++; return m; }, base);
  const n777 = u => P(async u => { const r = await (await caches.open('mw-pages-v1')).match(u); if (!r) return -1;
    return ((await r.text()).match(/777\.00/g) || []).length; }, u);
  let maxNotes = 0;
  const watch = setInterval(async () => { const n = await notes(); if (typeof n === 'number') maxNotes = Math.max(maxNotes, n); }, 150);

  console.log('── 1) يُفتح الرابط فيتفعّل وحده — بلا سؤالٍ ولا بطاقة');
  await page.goto(base); await page.evaluate(() => navigator.serviceWorker.ready);
  const cdp = await ctx.newCDPSession(page);
  let regs = [];
  cdp.on('ServiceWorker.workerRegistrationUpdated', e => { regs = regs.concat(e.registrations); });
  await cdp.send('ServiceWorker.enable');
  const reg = await until(async () => regs.find(r => r.scopeURL.indexOf(base) === 0 && !r.isDeleted), 5000);
  check('عامل الرابط يعمل وحده بمجرد الفتح', !!reg);
  for (const sel of ['a[href*="/boxes"]', 'a[href$="' + new URL(base).pathname + '"]']) {
    const a = page.locator(sel).first(); if (await a.count()) { await a.click().catch(() => {}); await sleep(800); } }
  await page.reload(); await sleep(1500);
  check('لا يسأل عن الإشعارات أبداً (ولا بعد اللمس والتنقّل)', (await page.evaluate(() => window.__asked)) === 0);
  check('ولا بطاقة ولا زرّ تفعيل', (await page.locator('#mwpush, button:has-text("تفعيل")').count()) === 0);
  check('ولا اشتراك إشعارات على الجوال', (await P(new Function(`return ${REG}.then(r => r.pushManager.getSubscription()).then(x => !!x);`))) === false);

  console.log('── 2) أُغلق الرابط قبل اكتمال الحفظ: يُكمله المتصفح وحده');
  await page.goto(base);
  const reg2 = await until(async () => (await page.evaluate(() => window.__syncs)).indexOf('ok:mw-pages') >= 0, 8000, 200);
  check('فتح الرابط يطلب من المتصفح «احفظ في الخلفية» ويقبله (مزامنةٌ صامتة لا تحتاج إذناً — تستمرّ ولو أُغلق الرابط)',
    !!reg2, await page.evaluate(() => window.__syncs));
  await page.goto('about:blank');                        // أُغلق الرابط (الحفظ جارٍ)
  await cdp.send('ServiceWorker.stopAllWorkers');         // وانطفأت الشاشة: توقف العامل في منتصفه
  await cdp.send('ServiceWorker.dispatchSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-pages', lastChance: false });
  const done = await until(async () => (await missing()) === 0, 120000, 1500);
  check('فيُكمل الحفظ كله والرابط مغلق — بلا فتحه ولا زر', done === true, { left: await missing() });

  console.log('── 3) حركةٌ والرابط مغلق: تحديثٌ دوري صامت');
  const before = await n777(stmtUrl);
  await post();
  await cdp.send('ServiceWorker.stopAllWorkers');
  await cdp.send('ServiceWorker.dispatchPeriodicSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-pages' });
  const got = await until(async () => (await n777(stmtUrl)) === before + 1, 30000, 1000);
  check('التحديث الدوري (للرابط المثبّت) يأخذ الحركة الجديدة بصمت', got === true, { before, now: await n777(stmtUrl) });

  console.log('── 4) طرقةٌ متأخرة من التحديث السابق: تُحفظ بلا إشعار');
  await post();
  await cdp.send('ServiceWorker.stopAllWorkers');
  await cdp.send('ServiceWorker.deliverPushMessage', { origin, registrationId: reg.registrationId, data: '' });
  const got2 = await until(async () => (await n777(stmtUrl)) === before + 2, 30000, 1000);
  check('الطرقة القديمة تحفظ الجديد ولا تُظهر شيئاً', got2 === true, { now: await n777(stmtUrl) });
  await sleep(2500);
  clearInterval(watch);
  check('لم يظهر أي إشعارٍ طوال الفحص', maxNotes === 0, maxNotes);

  console.log('── 5) اللابتوب: الرابط مفتوحٌ في تبويبٍ خلفيّ أو نافذةٍ مصغّرة');
  // (5.12.122: صفحةٌ تخصّها الحركة — فما لا يتغيّر فيه شيءٌ لا يُعاد)
  await page.goto(base + '/moves?per=all&g=all');
  await sleep(2500);
  // نافذةٌ مصغّرة / تبويبٌ آخر: حالة «مخفيّ» كما يضعها المتصفح (Playwright يُبقي كل
  // تبويباته «ظاهرة» فتُضبط هنا بنفسها) — والعلامة تكشف إن تجدّدت الصفحة بعدها
  const setHidden = h => page.evaluate(h => { window.__mark = window.__mark || 'kept';
    Object.defineProperty(Document.prototype, 'hidden', { configurable: true, get() { return h; } });
    Object.defineProperty(Document.prototype, 'visibilityState', { configurable: true, get() { return h ? 'hidden' : 'visible'; } });
    document.dispatchEvent(new Event('visibilitychange')); }, h);
  await setHidden(true);
  const hidden = await page.evaluate(() => document.hidden && window.__mark === 'kept');
  check('الرابط مخفيّ (نافذةٌ مصغّرة أو تبويبٌ آخر)', hidden === true);
  let ok2 = true; const seq = [];
  for (let k = 3; k <= 5; k++) {                                       // ثلاث حركاتٍ متتالية
    await post();
    const g = await until(async () => (await n777(stmtUrl)) === before + k, 45000, 1000);
    seq.push(await n777(stmtUrl)); if (g !== true) { ok2 = false; break; }
  }
  check('كل حركةٍ تُحفظ لحظتها والرابط في الخلفية — بلا الرجوع إليه', ok2, { before, seq });
  // سكونٌ أطول من السؤال المعلّق (25 ثانية) ثم حركة: تُحفظ خلال ثوانٍ لا نصف دقيقة
  await sleep(27000);
  const tq = Date.now(); await post();
  const g6 = await until(async () => (await n777(stmtUrl)) === before + 6, 45000, 250);
  const lag = Date.now() - tq;
  check('وبعد سكونٍ طويل: الحركة تُحفظ خلال ثوانٍ (لحظةً بلحظة) والرابط مخفيّ', g6 === true && lag < 8000, { lag });
  const stillHidden = await page.evaluate(() => document.hidden && window.__mark === 'kept');
  await setHidden(false);                                              // عاد إلى الرابط
  const fresh = await until(async () => page.evaluate(() => window.__mark === undefined).catch(() => false), 8000, 300);
  await page.goto(stmtUrl);
  const rowsStmt = await page.evaluate(() => [].filter.call(document.querySelectorAll('#stmtbox tr[data-s]'), r => /777\.00/.test(r.textContent)).length);
  check('وحين يعود إليه يتجدّد وحده ويجده محدَّثاً', stillHidden && fresh === true && rowsStmt === before + 6, { stillHidden, fresh, rowsStmt });

  console.log('── 6) أُطفئ الجهاز الرئيسي: الرابط يُفتح على آخر حركة');
  await stop(srv);
  await page.goto(stmtUrl);
  const off = await page.evaluate(() => !!document.getElementById('mwoff'));
  const rows = await page.evaluate(() => [].filter.call(document.querySelectorAll('#stmtbox tr[data-s]'), r => /777\.00/.test(r.textContent)).length);
  check('الكشف من الجوال (الجهاز مطفأ) وفيه كل الحركات التي حدثت والرابط مغلقٌ أو في الخلفية', off && rows === before + 6, { off, rows, before });

  await browser.close();
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
