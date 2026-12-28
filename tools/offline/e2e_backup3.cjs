// «نسخة احتياطية» (5.12.123) — ما يُنزَّل هو ما على الجهاز هذه اللحظة، بكل تفاصيله:
//   node tools/offline/e2e_backup3.cjs [مجلد البرنامج]
// عمليةٌ وصورةٌ ثم «تنزيل» فوراً · عاملُ الرابط يأخذها وحده حين يهدأ العمل ·
// أُطفئ الجهاز والصفحة مفتوحة: يُنزَّل المحفوظ ويُقال ذلك · ويُقرأ ما في الملف نفسه
const { chromium } = require('playwright');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(process.argv[2] || path.join(__dirname, '..', '..'));
const TMP = fs.mkdtempSync('/tmp/bak3_'), CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0, OUT = '', srv = null;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info) + ']' : '')); }
}
process.on('exit', () => { try { srv.kill('SIGKILL'); } catch (_) {} fs.rmSync(TMP, { recursive: true, force: true });
  try { const d = JSON.parse(CFGTXT).data; if (/offline_e2e_/.test(d)) fs.rmSync(d, { recursive: true, force: true }); } catch (_) {} });
let CFGTXT = '';
const nap = ms => new Promise(r => setTimeout(r, ms));
async function until(fn, ms) { const end = performance.now() + ms; let v;
  while (performance.now() < end) { try { v = await fn(); if (v) return v; } catch (_) {} await nap(300); } return v; }
function start(port) {
  OUT = '';
  return new Promise((res, rej) => {
    srv = spawn('python3', [path.join(ROOT, 'tools/offline/server.py'), CFG].concat(port ? [String(port)] : []), { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    srv.stdout.on('data', d => { OUT += d; if (/ready /.test(OUT)) res(); }); srv.stderr.on('data', () => {});
    srv.on('exit', c => rej(new Error('server exited ' + c))); setTimeout(() => rej(new Error('server timeout')), 60000); });
}
async function change(kind, val) { const f = CFG + '.last'; try { fs.unlinkSync(f); } catch (_) {}
  fs.writeFileSync(CFG + '.cmd', `fresh ${kind} ${val || ''}`);
  if (!await until(async () => fs.existsSync(f), 15000)) throw new Error('fresh ' + kind); }
// ما في الملف المنزَّل نفسه: مبالغ السندات، وأسماء الصور
function inside(f) {
  return JSON.parse(execFileSync('python3', ['-I', '-c', `
import json,sqlite3,sys,tempfile,zipfile,os
z=zipfile.ZipFile(sys.argv[1]);assert z.testzip() is None
n=[x for x in z.namelist() if x.endswith('.db')][0]
t=tempfile.mkstemp()[1];open(t,'wb').write(z.read(n));c=sqlite3.connect(t)
print(json.dumps({'v':[r[0] for r in c.execute('SELECT cash_amount FROM vouchers WHERE is_deleted=0 ORDER BY id')],
 'ph':sorted(x.rsplit('/',1)[-1] for x in z.namelist() if '/model_images/' in x and not x.endswith('.json'))}));os.unlink(t)`, f], { encoding: 'utf8' })); }
const KEY = () => new URL(base).pathname.replace(/\/$/, '');      // مفتاح الحال: مسار الرابط وحده
const STATE = pg => pg.evaluate(b => new Promise(ok => { const q = indexedDB.open('mw-bak', 1); q.onsuccess = () => { const d = q.result, t = d.transaction(['cp', 'mt'], 'readonly');
  const a = t.objectStore('cp').getAll(), m = t.objectStore('mt').get('on:' + b); t.oncomplete = () => { d.close(); ok({ cp: a.result.sort((x, y) => (y.rc || 0) - (x.rc || 0) || y.at - x.at), m: m.result || {} }); }; }; }), KEY());
const MARK = (pg, x) => pg.evaluate(([b, x]) => new Promise(ok => { const q = indexedDB.open('mw-bak', 1); q.onsuccess = () => { const d = q.result, t = d.transaction(['mt'], 'readwrite'), s = t.objectStore('mt'), g = s.get('on:' + b);
  g.onsuccess = () => s.put(Object.assign(g.result, x)); t.oncomplete = t.onabort = () => { d.close(); ok(); }; }; }), [KEY(), x]);
let base = '';

(async () => {
  await start(); CFGTXT = fs.readFileSync(CFG, 'utf8'); base = JSON.parse(CFGTXT).url;
  const browser = await chromium.launch(), ctx = await browser.newContext({ viewport: { width: 390, height: 800 }, acceptDownloads: true });
  const page = await ctx.newPage(), errs = []; page.on('pageerror', e => errs.push(String(e)));
  let toast = '';
  const down = async n => { const [d] = await Promise.all([page.waitForEvent('download', { timeout: 30000 }), page.click('#bkdl')]);
    const f = path.join(TMP, n); await d.saveAs(f); toast = await until(async () => { const t = await page.textContent('body'); const m = t.match(/[^\n]*نُزّل «[^\n]*/); return m && m[0]; }, 3000) || ''; return inside(f); };
  await page.goto(base); await page.evaluate(() => navigator.serviceWorker.ready); await page.reload();
  await page.goto(base + '/backup'); await page.waitForSelector('#bkh');
  await until(async () => { const s = await STATE(page); return s.cp.length && s.m.phok; }, 20000);

  console.log('── 1) سندٌ وصورةٌ الآن، ثم «تنزيل» فوراً');
  await change('receipt', '611'); await change('photo', '');
  let t0 = performance.now(), z = await down('a.zip');
  check(`السند الذي سُجّل قبل لحظةٍ في الملف (${((performance.now() - t0) / 1000).toFixed(1)} ث)`, z.v.includes(611), z);
  check('والصورة التي أضيفت قبل لحظة', z.ph.some(x => /^OF1\./.test(x)), z);
  check('وتقول الصفحة إن فيه آخر ما على الجهاز', /آخر ما على الجهاز الرئيسي الآن/.test(toast), toast);
  await change('note', 'بيانٌ جديد فقط'); const n0 = (await STATE(page)).cp.length; await nap(1100);
  await down('a2.zip'); const s2 = await STATE(page);
  check('وتعديلٌ لا يغيّر عدداً ولا مبلغاً يدخله كذلك', s2.cp.length === n0 + 1, [n0, s2.cp.length]);

  console.log('── 2) فتحُ اللوحة وحده يأخذ الجديد');
  await page.goto(base); await change('receipt', '622'); await page.goto(base + '/backup');
  const s3 = await until(async () => { const s = await STATE(page); return s.cp[0].n === s2.cp[0].n + 1 && s; }, 10000);
  check('بلا ضغطةٍ ولا انتظار الدقائق الثلاث', !!s3, (await STATE(page)).cp.map(x => [x.id, x.n]));

  console.log('── 3) الرابط مفتوحٌ على أي صفحة: تُؤخذ حين يهدأ العمل');
  await page.goto(base); await until(async () => (await STATE(page)).m.fin, 8000); await nap(1000);
  await MARK(page, { soon: 5 });       // دقيقةٌ بين نسختين في العمل، وخمس ثوانٍ في هذا الفحص
  t0 = performance.now(); await change('receipt', '633');
  const s4 = await until(async () => { const s = await STATE(page); return s.cp[0].n >= s3.cp[0].n + 1 && s; }, 50000);
  check(`وصلت وحدها بعد ${Math.round((performance.now() - t0) / 1000)} ث وموعدها التالي بعد دقائق`, !!s4, (await STATE(page)).m);

  console.log('── 4) «تنزيل» والجوال في وسط حفظ مئات الصور');
  const dir = n => { for (const f of fs.readdirSync(n, { withFileTypes: true })) { const p = path.join(n, f.name);
    if (f.isDirectory()) { const r = dir(p); if (r) return r; } else if (/^OF1\./.test(f.name) && path.basename(n) === 'model_images') return p; } return null; };
  const one = dir(JSON.parse(CFGTXT).data), N = 400;
  for (let i = 0; i < N; i++) fs.copyFileSync(one, path.join(path.dirname(one), `ZZ${i}${path.extname(one)}`));
  await page.goto(base + '/backup'); await page.waitForSelector('#bkh'); await page.click('#bknow');
  const mid = await until(async () => { const m = (await STATE(page)).m; return m.pg && m.pg.w === 'ph' && m.pg.d > 0 && m.pg.d < m.pg.n && m.pg; }, 20000);
  await change('receipt', '644'); t0 = performance.now(); z = await down('c.zip');
  check(`السند الجديد والصور كلها في الملف (${((performance.now() - t0) / 1000).toFixed(1)} ث)`, !!mid && z.v.includes(644) && z.ph.filter(x => /^ZZ/.test(x)).length === N, [mid, z.v, z.ph.length]);

  // صورٌ ضاعت من ذاكرة الجوال، وأخرى بقي منها بعضها: تُطلب ثانيةً ويكتمل الملف
  await page.evaluate(() => new Promise(ok => { const q = indexedDB.open('mw-bak', 1); q.onsuccess = () => { const d = q.result, t = d.transaction(['ph'], 'readwrite'), s = t.objectStore('ph'), g = s.getAllKeys();
    g.onsuccess = () => g.result.slice(0, 7).forEach(k => s.delete(k)); t.oncomplete = () => { d.close(); ok(); }; }; }));
  z = await down('c2.zip'); check('وصورٌ ضاعت من ذاكرة الجوال تُطلب ثانيةً ويكتمل الملف', z.ph.filter(x => /^ZZ/.test(x)).length === N && z.ph.length === N + 2, z.ph.length);

  console.log('── 5) انقطع الجهاز والصفحة مفتوحة');
  await page.goto(base + '/backup'); await page.waitForSelector('#bkh'); await nap(1500);
  srv.removeAllListeners('exit'); srv.kill('SIGKILL'); await nap(300);
  t0 = performance.now(); z = await down('b.zip'); const w = (performance.now() - t0) / 1000;
  check(`يُنزَّل المحفوظ بعد ${w.toFixed(1)} ث وفيه كل ما سُجّل قبل الانقطاع`, [611, 622, 633, 644].every(x => z.v.includes(x)) && w < 16, [z, w]);
  check('ويُقال إن الجهاز لا يردّ، ووقت النسخة', /لا يردّ|نسخة اليوم/.test(toast), toast);

  console.log('── 6) سندٌ سُجّل على الجوال والجهاز مطفأ');
  await page.goto(base + '/ops/receipt');
  await page.locator('#party').pressSequentially('عميل النسخة', { delay: 20 });
  await page.locator('.ac .list [data-i], .list [data-i]').first().dispatchEvent('mousedown');
  await page.selectOption('#lk', 'cash'); await page.fill('#la', '655'); await page.click('#post'); await nap(300);
  await page.locator('#dlg .yes').click({ timeout: 8000 }); await nap(1200);
  await page.goto(base + '/backup'); await page.waitForSelector('#bkh'); await nap(800);
  await MARK(page, { pht: 900 });      // كأن صوراً لم تصل بعد
  z = await down('d.zip'); await nap(700);
  const note = () => page.textContent('#bkm');
  check('والجهاز مطفأ: ليس في الملف، ويُقال ذلك ساعة تنزيله — وما بقي من الصور', !z.v.includes(655) && /1 عملية سجّلتها هنا/.test(await note()) && /بقيت \d+ صورة لم تصل/.test(await note()), [z.v, await note()]);
  await start(JSON.parse(CFGTXT).port);
  await page.goto(base + '/backup'); await page.waitForSelector('#bkh'); z = await down('e.zip'); await nap(700);
  check('عاد الجهاز: «تنزيل» يُرسله أولاً فيدخل الملف — بلا تنبيه', z.v.includes(655) && !/⚠/.test(await note()), [z.v, await note()]);
  check('ولا خطأ في الصفحات', errs.length === 0, errs);
  await browser.close(); console.log(`\n${ok} ✔  ${bad} ✘`); process.exit(bad ? 1 : 0);
})().catch(e => { console.log('  ✘ ' + e.stack); process.exit(1); });
