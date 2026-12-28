// «نسخة احتياطية» في رابط المدير (5.12.121) — خادم البرنامج الحقيقي + Chromium
//   node tools/offline/e2e_backup.cjs <مجلد-مؤقت> [مجلد-الصور]
// يفتح اللوحة مرةً ← تُحفظ النسخة وحدها ← بيانات جديدة ← تُحفظ ثانيةً ← أُطفئ
// جهاز المصنع ← تُنزَّل من الجوال ← تغيّر الرابط ← تُنزَّل كذلك. ويكتب ما
// نُزّل في <المجلد>/dl فيستعيده البرنامج على «جهازٍ جديد» (check_link_backup.py).
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/bak_');
const SHOTS = process.argv[3] || '';
const CFG = path.join(TMP, 'srv.json'), DL = path.join(TMP, 'dl');
fs.mkdirSync(DL, { recursive: true });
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
    SRVS.push(p);
    p.stdout.on('data', d => { out += d; OUT += d; if (/ready /.test(out)) res(p); });
    p.stderr.on('data', () => {});
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out)));
    setTimeout(() => rej(new Error('server timeout')), 120000);
  });
}
const stop = p => new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); });
// تعثّرت التجربة؟ لا يبقى خادمها يعمل بعدها
const SRVS = [];
process.on('exit', () => SRVS.forEach(p => { try { p.kill('SIGKILL'); } catch (_) {} }));
// ينتظر أن ينفّذه الخادم فعلاً (يطبع سطراً بعد كل أمر)
let OUT = '';
async function cmd(what) { const n = OUT.split('\n').length; fs.writeFileSync(CFG + '.cmd', what);
  if (!await until(async () => OUT.split('\n').length > n, 15000)) throw new Error('cmd ' + what); }
async function until(fn, ms) { const end = Date.now() + ms; let v;
  while (Date.now() < end) { try { v = await fn(); if (v) return v; } catch (_) {} await new Promise(r => setTimeout(r, 400)); } return v; }
// ما على الجوال: النسخ وحال الحفظ
const STATE = pg => pg.evaluate(() => new Promise(ok => { const q = indexedDB.open('mw-bak', 1);
  q.onerror = () => ok(null); q.onupgradeneeded = () => { q.transaction.abort(); };
  q.onsuccess = () => { const d = q.result, t = d.transaction(['cp', 'mt', 'ph', 'pt'], 'readonly');
    const a = t.objectStore('cp').getAll(), m = t.objectStore('mt').getAll(), p = t.objectStore('ph').count(), x = t.objectStore('pt').count();
    t.oncomplete = () => { d.close(); ok({ cp: a.result.sort((x, y) => y.at - x.at), mt: m.result, ph: p.result, pt: x.result }); }; }; })).catch(() => null);
async function save(page, sel, name) {
  const [d] = await Promise.all([page.waitForEvent('download', { timeout: 20000 }), page.click(sel)]);
  const f = path.join(DL, name); await d.saveAs(f); return { f, n: d.suggestedFilename(), size: fs.statSync(f).size }; }

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8')), base = cfg.url;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 }, acceptDownloads: true, deviceScaleFactor: 2 });
  const page = await ctx.newPage();
  const errs = []; page.on('pageerror', e => errs.push(String(e)));
  const wide = () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  // الصفحة قد تُعيد نفسها لحظة الانتقال (عاد الجهاز) — يُعاد حتى تُفتح الرئيسية
  const home = () => until(async () => { await page.goto(base); await page.waitForTimeout(150); return page.url().split('?')[0] === base; }, 9000);
  const shot = n => SHOTS ? page.screenshot({ path: path.join(SHOTS, n + '.png'), fullPage: true }) : null;
  console.log('── 1) جوالٌ لم يفتح اللوحة بعد');
  await page.goto(base);
  await page.evaluate(() => navigator.serviceWorker.ready); await page.reload(); await page.waitForTimeout(1500);
  const s0 = await STATE(page);
  check('لا تُنزَّل بيانات المصنع إلى جوالٍ لم يفتح «نسخة احتياطية»', !s0 || s0.cp.length === 0, s0);
  const deny = await page.evaluate(async b => (await fetch(b + '/backup/new')).status, base);
  check('والجهاز نفسه يرفضه', deny === 403, deny);
  check('لوحتها في الرئيسية', await page.locator('.tile[data-k="backup"]').count() === 1);
  console.log('── 2) فتحها مرةً واحدة: تُحفظ وحدها');
  await page.click('.tile[data-k="backup"]'); await page.waitForSelector('#bkh');
  const s1 = await until(async () => { const s = await STATE(page); return s && s.cp.length && s.mt.some(m => m.phok) && s; }, 40000);
  check('النسخة والصور حُفظت على الجوال بلا أي ضغطة', s1 && s1.cp.length === 1 && s1.ph === 2 && s1.pt === 0, s1);
  await page.waitForTimeout(1700);
  check('والصفحة تقول ذلك: وقتها وعدد القيود والصور', /آخر نسخة: اليوم/.test(await page.textContent('#bkh')) && /قيداً/.test(await page.textContent('#bks')) && /2 صورة/.test(await page.textContent('#bks')), await page.textContent('#bks'));
  check('لا تتمدّد الصفحة عرضاً', await wide() <= 0); await shot('1_محفوظة');
  const d1 = await save(page, '#bkdl', 'live.zip');
  check('تنزيل النسخة والجهاز يعمل', /^TreeSoft_Backup_\d{4}-\d\d-\d\d_\d{4}\.zip$/.test(d1.n) && d1.size > 20000, d1);
  await page.goto(base); await page.waitForTimeout(700);
  check('والرئيسية تذكر آخر نسخةٍ على هذا الجهاز', /آخر نسخةٍ على هذا الجهاز: \d{4}-/.test(await page.textContent('.tile[data-k="backup"] small')));
  await shot('2_الرئيسية');
  console.log('── 3) عملٌ جديد في المصنع');
  await cmd('post');
  await page.goto(base + '/backup'); await page.waitForSelector('#bknow');
  await page.click('#bknow');
  const s2 = await until(async () => { const s = await STATE(page); return s && s.cp.length === 2 && s; }, 30000);
  check('نسخةٌ جديدة، والسابقة باقية معها', s2 && s2.cp[0].n === s2.cp[1].n + 1, s2 && s2.cp.map(x => [x.ats, x.n]));
  await page.click('#bknow'); await page.waitForTimeout(2500);
  check('ولا تتكرّر إن لم يتغيّر شيء', (await STATE(page)).cp.length === 2);
  await page.goto(base); await page.waitForTimeout(1200);
  console.log('── 4) تعطّل جهاز المصنع');
  await stop(srv);
  await page.goto(base);
  check('الرابط يفتح والجهاز مطفأ', await page.locator('.tile[data-k="backup"]').count() === 1);
  await page.click('.tile[data-k="backup"]'); await page.waitForSelector('#bkh'); await page.waitForTimeout(1800);
  check('ولوحة النسخة كذلك، وتقول إن الجهاز غير متصل', /آخر نسخة/.test(await page.textContent('#bkh')) && /غير متصل/.test(await page.textContent('#bks')), await page.textContent('#bks'));
  check('والنسخة الأقدم معروضةٌ تحتها', await page.locator('#bkol button').count() === 1);
  await shot('3_الجهاز_مطفأ');
  const d2 = await save(page, '#bkdl', 'dead.zip');
  check('وتُنزَّل من الجوال والجهاز مطفأ', d2.size > 20000, d2);
  const d3 = await save(page, '#bkol button', 'older.zip');
  check('وكذلك النسخة الأقدم', d3.size > 20000 && d3.n !== undefined, d3);
  await page.uncheck('#bkph'); await page.waitForTimeout(400);
  const d4 = await save(page, '#bkdl', 'nophoto.zip');
  check('وبلا الصور إن أراد (ملفٌّ أصغر)', d4.size < d2.size, [d4.size, d2.size]);
  await page.check('#bkph');
  console.log('── 5) الخروج والجهاز مطفأ لا يمحوها');
  await page.goto(base + '/logout').catch(() => {}); await page.waitForTimeout(1000);
  await home(); await page.waitForTimeout(800);
  const link = page.locator('a[href$="/backup"]').first();
  check('بعد مسح صفحات الرابط يبقى بابٌ إلى النسخة', await link.count() === 1, (await page.content()).slice(0, 300));
  await page.click('#direct').catch(() => {}); await page.waitForTimeout(1500);
  await home();
  check('و«فتح مباشرةً من الجهاز» والجهاز مطفأ لا يضيّع الوصول إليها', await until(async () => await link.count() === 1, 5000));
  await link.click(); await page.waitForSelector('#bkh'); await page.waitForTimeout(1200);
  check('والنسخ كلها باقية', (await STATE(page)).cp.length === 2 && !(await page.isDisabled('#bkdl')));
  console.log('── 6) عاد الجهاز وتغيّر الرابط');
  srv = await start(cfg.port); await cmd('newlink');
  await home(); await page.waitForTimeout(600);
  check('الرابط القديم موقوف — وفيه بابٌ إلى النسخة', /موقوف|أُوقف/.test(await page.content()) && await page.locator('a[href$="/backup"]').count() === 1, (await page.content()).slice(-900));
  await shot('4_الرابط_تغيّر');
  await page.click('a[href$="/backup"]'); await page.waitForSelector('#bkh');
  let loads = 0; page.on('load', () => loads++); await page.waitForTimeout(4000);
  check('وتفتح ساكنةً (لا تُعيد نفسها بلا نهاية)', loads === 0, loads);
  await shot('5_بعد_تغيّر_الرابط');
  const d5 = await save(page, '#bkdl', 'moved.zip');
  check('وتُنزَّل كاملة ولو تغيّر الرابط', d5.size === d2.size, [d5.size, d2.size]);
  await page.evaluate(async () => { for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister(); });
  await page.goto(base); await page.waitForSelector('#bkresb', { timeout: 8000 }).catch(() => {});
  const d6 = await save(page, '#bkresb', 'rescue.zip');
  check('ولو أُزيل عامل الرابط من المتصفح: تُنزَّل من صفحة «الرابط موقوف»', d6.size === d2.size, [d6.size, d2.size]);
  await shot('6_من_صفحة_موقوف');
  console.log('── 7) الحذف من الجوال بطلبه وحده');
  await cmd('oldlink'); await page.goto(base + '/backup'); await page.waitForSelector('#bkrm');
  await page.click('#bkrm'); await page.click('#dlg .no'); await page.waitForTimeout(300);
  check('«إلغاء» لا يحذف', (await STATE(page)).cp.length >= 2);
  await page.click('#bkrm'); await page.click('#dlg .yes'); await page.waitForTimeout(1200);
  const s9 = await STATE(page);
  check('والتأكيد يحذفها من هذا الجوال', !s9 || s9.cp.length === 0, s9);
  check('ولا خطأ في الصفحات', errs.length === 0, errs);
  await browser.close(); await stop(srv);
  console.log(`\n${ok} ✔  ${bad} ✘`); process.exit(bad ? 1 : 0);
})().catch(e => { console.log('  ✘ ' + e.stack); process.exit(1); });
