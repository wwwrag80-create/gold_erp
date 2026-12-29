// «نسخة احتياطية» (5.12.121) — الأحوال الصعبة، في متصفحٍ حقيقي:
//   node tools/offline/e2e_backup2.cjs <مجلد-مؤقت>
// رابط الشبكة الداخلية (http بلا عامل) · لوحةٌ برمز · انقطاعٌ في منتصف التنزيل ·
// نسخةٌ تلفت على الجوال · مساحةٌ ضيقة · تبقى آخر خمس نسخ
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/bak2_');
const CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info) + ']' : '')); }
}
function start() {
  return new Promise((res, rej) => {
    const p = spawn('python3', [path.join(ROOT, 'tools/offline/server.py'), CFG], { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    let out = '';
    SRVS.push(p);
    p.stdout.on('data', d => { out += d; OUT += d; if (/ready /.test(out)) res(p); });
    p.stderr.on('data', () => {});
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out)));
    setTimeout(() => rej(new Error('server timeout')), 120000);
  });
}
// تعثّرت التجربة؟ لا يبقى خادمها يعمل بعدها
const SRVS = [];
process.on('exit', () => SRVS.forEach(p => { try { p.kill('SIGKILL'); } catch (_) {} }));
// ينتظر أن ينفّذه الخادم فعلاً (يطبع سطراً بعد كل أمر)
let OUT = '';
async function cmd(what) { const n = OUT.split('\n').length; fs.writeFileSync(CFG + '.cmd', what);
  if (!await until(async () => OUT.split('\n').length > n, 15000)) throw new Error('cmd ' + what); }
async function until(fn, ms) { const end = Date.now() + ms; let v;
  while (Date.now() < end) { try { v = await fn(); if (v) return v; } catch (_) {} await new Promise(r => setTimeout(r, 300)); } return v; }
const L = pg => pg.evaluate(() => MWB.list());
const M = pg => pg.evaluate(() => MWB.get('mt', 'on:' + MW.base));

(async () => {
  const srv = await start();
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8')), base = cfg.url, lan = base.replace('localhost', 'lan.test');
  const browser = await chromium.launch({ args: ['--host-resolver-rules=MAP lan.test 127.0.0.1'] });
  const errs = [];
  const open = async () => { const c = await browser.newContext({ viewport: { width: 390, height: 800 }, acceptDownloads: true });
    const p = await c.newPage(); p.on('pageerror', e => errs.push(String(e))); return p; };
  console.log('── 1) رابط الشبكة الداخلية (http)');
  let page = await open();
  await page.goto(lan + '/backup'); await page.waitForSelector('#bkh');
  check('المتصفح لا يسمح فيه بالعمل بلا جهاز', await page.evaluate(() => !window.isSecureContext));
  check('والصفحة تقول ذلك صراحةً', await page.isVisible('#bklan'));
  const l1 = await until(async () => { const x = await L(page), m = await M(page); return x.length === 1 && m.phok && x; }, 20000);
  check('ومع ذلك تُحفظ النسخة وحدها من الصفحة نفسها', l1 && l1.length === 1, l1);
  const [d] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), page.click('#bkdl')]);
  check('وتُنزَّل', /\.zip$/.test(d.suggestedFilename()));
  check('ولا يُذكر الآيفون على غيره', !(await page.isVisible('#bkios')));
  const ic = await browser.newContext({ viewport: { width: 390, height: 800 }, userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.5 Mobile/15E148 Safari/604.1' }), ip = await ic.newPage();
  await ip.goto(base + '/backup'); await ip.waitForSelector('#bkh');
  check('والآيفون يُقال له: ضعه على الشاشة الرئيسية كي لا يمسحه سفاري', await ip.isVisible('#bkios') && await ip.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
  await ic.close();
  await cmd('post'); await page.goto(lan); await page.waitForSelector('.tile[data-k="backup"]');
  await page.evaluate(async () => { const m = await MWB.get('mt', 'on:' + MW.base); m.next = 0; await MWB.mark(m, {}); });
  const l2 = await until(async () => { const x = await L(page); return x.length === 2 && x; }, 12000);
  check('والرئيسية وحدها تكفي لحفظ الجديد', l2 && l2.length === 2, l2 && l2.length);
  console.log('── 2) انقطاعٌ في منتصف التنزيل');
  page = await open();
  let cuts = 0, corrupt = 0;
  await page.route('**/backup/part*', async r => { if (cuts < 3) { cuts++; return r.abort(); } return r.continue(); });
  await page.goto(lan + '/backup'); await page.waitForSelector('#bkh');
  const m1 = await until(async () => { const m = await M(page); return m.err && m; }, 20000);
  check('لا تُعتمد نسخةٌ ناقصة', m1 && (await L(page)).length === 0 && cuts === 3, m1);
  await page.click('#bknow');
  const l3 = await until(async () => { const x = await L(page); return x.length === 1 && x; }, 15000);
  check('وتكتمل حين يعود الاتصال', l3 && l3.length === 1 && !(await M(page)).err, await M(page));
  await page.unroute('**/backup/part*');
  await page.route('**/backup/part*', async r => { const x = await r.fetch({ url: r.request().url().replace('lan.test', 'localhost') }), b = await x.body();
    if (!corrupt) { corrupt = 1; b[b.length >> 1] ^= 0xff; } return r.fulfill({ response: x, body: b }); });
  await cmd('post'); await page.click('#bknow');
  const m2 = await until(async () => { const m = await M(page); return m.err === 'bad' && m; }, 15000);
  check('ونسخةٌ تلفت في الطريق لا تُعتمد — والسابقة باقية', m2 && corrupt === 1 && (await L(page)).length === 1, m2);
  await page.click('#bknow');
  check('وتُعاد سليمة', await until(async () => (await L(page)).length === 2, 15000));
  console.log('── 3) نسخةٌ تلفت على الجوال نفسه · المساحة · الاحتفاظ');
  const rot = await page.evaluate(async () => { const x = (await MWB.list())[0]; const q = indexedDB.open('mw-bak', 1);
    const db = await new Promise(r => { q.onsuccess = () => r(q.result); });
    await new Promise(r => { const t = db.transaction(['bl'], 'readwrite'), s = t.objectStore('bl'), g = s.get(x.id);
      g.onsuccess = () => { const v = g.result; v.b[5000] ^= 0xff; s.put(v); }; t.oncomplete = r; }); db.close();
    try { await MWB.file(x.id, true); return 'ok'; } catch (e) { return e.why; } });
  check('تُعرف التالفة ولا تُسلَّم كأنها سليمة', rot === 'bad', rot);
  const kept = await page.evaluate(async () => {   // 40 نسخةً على 12 يوماً، وتهيئةٌ في آخرها
    const top = (await MWB.list())[0], q = indexedDB.open('mw-bak', 1), db = await new Promise(r => { q.onsuccess = () => r(q.result); });
    await new Promise(r => { const t = db.transaction(['cp', 'bl'], 'readwrite');
      for (let i = 1; i <= 40; i++) { const at = top.at - i * 26000, dt = new Date(at * 1000), z = n => (n < 10 ? '0' : '') + n;
        const id = 'old' + i; t.objectStore('cp').put(Object.assign({}, top, { id, at, h: 'h' + i, n: 900 - i, ats: dt.getFullYear() + '-' + z(dt.getMonth() + 1) + '-' + z(dt.getDate()) + ' ' + z(dt.getHours()) + ':' + z(dt.getMinutes()) }));
        t.objectStore('bl').put({ id, b: new Uint8Array(10) }); }
      const s = t.objectStore('cp'); s.put(Object.assign({}, top, { n: 900, h: 'big' })); t.oncomplete = r; }); db.close(); return top.id; });
  await page.unroute('**/backup/part*'); await cmd('post'); await page.click('#bknow');
  const l5 = await until(async () => { const x = await L(page); return x.length < 30 && x; }, 15000);
  check('تبقى آخر خمس نسخٍ وحدها، والأقدم حُذف تلقائياً (5.12.129)', l5 && l5.length === 5 && l5[0].id !== kept && l5[1].id === kept, l5 && l5.map(x => x.ats));
  const blobs = await page.evaluate(() => new Promise(r => { const q = indexedDB.open('mw-bak', 1); q.onsuccess = () => { const g = q.result.transaction('bl', 'readonly').objectStore('bl').getAllKeys(); g.onsuccess = () => { q.result.close(); r(g.result.length); }; }; }));
  check('ومعها ملفاتها — لا يبقى من المحذوف شيء', blobs <= 5, blobs);
  console.log('── 4) لوحةٌ قفلها المدير برمز');
  await cmd('bklock'); await page.goto(lan + '/backup'); await page.waitForTimeout(500);
  check('الرمز الجديد يُطلب من كل جوالٍ مرةً', await page.locator('input[name=pin]').count() === 1);
  await page.goto(lan); await page.evaluate(async () => { const m = await MWB.get('mt', 'on:' + MW.base); m.next = 0; m.wait = 0; await MWB.mark(m, {}); await MWB.sync(MW.base, { force: 1 }); });
  await page.waitForTimeout(400); await page.reload(); await page.waitForTimeout(700);
  check('والرئيسية تقول إن الحفظ توقّف حتى يُدخل', /توقّف الحفظ/.test(await page.textContent('.tile[data-k="backup"] small')), await page.textContent('.tile[data-k="backup"] small'));
  await page.goto(lan + '/backup'); await page.fill('input[name=pin]', '4321'); await page.click('.btn:has-text("فتح اللوحة")');
  await page.waitForSelector('#bkh');
  check('وبإدخاله يعود الحفظ وحده', await until(async () => { const m = await M(page); return m && !m.err && m.ok > Date.now() - 20000; }, 15000), await M(page));
  console.log('── 5) تغيّر الرابط على الشبكة الداخلية');
  await cmd('newlink'); await page.goto(lan); await page.waitForSelector('#bkresb', { timeout: 8000 }).catch(() => {});
  const [d9] = await Promise.all([page.waitForEvent('download', { timeout: 15000 }), page.click('#bkresb')]);
  const f9 = path.join(TMP, 'lan.zip'); await d9.saveAs(f9);
  check('النسخة تُنزَّل من صفحة الرابط القديم نفسها', fs.statSync(f9).size > 20000 && await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
  check('ولا خطأ في الصفحات', errs.length === 0, errs);
  await browser.close(); srv.kill('SIGKILL');
  console.log(`\n${ok} ✔  ${bad} ✘`); process.exit(bad ? 1 : 0);
})().catch(e => { console.log('  ✘ ' + e.stack); process.exit(1); });
