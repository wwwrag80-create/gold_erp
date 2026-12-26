// 5.12.4: التسجيل والجهاز مطفأ ولو كانت اللوحات مقفلة برمز — من طرفٍ لطرف
//   node tools/offline/e2e_locked.cjs <مجلد-مؤقت>
// رمز اللوحات ← افتح برمزه ← احفظ ← أطفئ «الجهاز الرئيسي» ← سجّل (سند قبض +
// مشتريات نقدية ضريبية) ← انتهاء الفتح على الجوال ← أعد الجهاز ← تُرحَّل مرةً واحدة
const { chromium } = require('playwright');
const { spawn, spawnSync } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/offlock_');
const CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info).slice(0, 400) + ']' : '')); }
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
function cmd(what) { fs.writeFileSync(CFG + '.cmd', what); }
const sleep = ms => new Promise(r => setTimeout(r, ms));
const today = () => { const d = new Date(), z = n => (n < 10 ? '0' : '') + n; return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()); };
function sql(q) {
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const r = spawnSync('python3', ['-c', 'import sqlite3,sys,json;c=sqlite3.connect(sys.argv[1]);print(json.dumps(c.execute(sys.argv[2]).fetchall()))',
    path.join(cfg.data, 't.db'), q], { encoding: 'utf8' });
  try { return JSON.parse(r.stdout); } catch (e) { return [[-1]]; }
}

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const base = cfg.url;
  cmd('panel');
  await sleep(1500);
  const browser = await chromium.launch();
  const ctx = await browser.newContext();
  const page = await ctx.newPage();
  page.on('dialog', d => d.accept());
  console.log('── 1) اللوحات مقفلة برمزها — والجوال يفتحها');
  await page.goto(base);
  await page.waitForFunction(() => navigator.serviceWorker && navigator.serviceWorker.controller, null, { timeout: 30000 }).catch(() => {});
  if (!(await page.evaluate(() => !!navigator.serviceWorker.controller))) { await page.reload(); await sleep(1000); }
  await page.goto(base + '/ops/receipt');
  const lockedTxt = await page.content();
  check('لوحة التسجيل المقفلة تطلب الرمز: «هذه اللوحة مقفلة، يرجى إدخال الرمز»',
    /هذه اللوحة مقفلة، يرجى إدخال الرمز/.test(lockedTxt) && await page.locator('input[name=pin]').count() === 1);
  await page.fill('input[name=pin]', '4321');
  await Promise.all([page.waitForNavigation({ timeout: 30000 }).catch(() => {}), page.locator('input[name=pin]').press('Enter')]);
  await sleep(800);
  check('بالرمز تُفتح', await page.locator('#post').count() === 1);
  // الحفظ في الخلفية — كما يفعل العامل وحده كل دقيقتين
  await page.evaluate(() => navigator.serviceWorker.controller.postMessage('mw-bg'));
  const want = [base + '/ops/receipt', base + '/taxp?tab=cash', base + '/taxs?tab=inv', base + '/offline/tax', base + '/offline/wo'];
  let saved = false;
  for (let i = 0; i < 180 && !saved; i++) {
    saved = await page.evaluate(async w => { const c = await caches.open('mw-pages-v1');
      for (const u of w) if (!(await c.match(u))) return false; return true; }, want).catch(() => false);
    if (!saved) await sleep(1000);
  }
  const hdr = await page.evaluate(async u => { const r = await (await caches.open('mw-pages-v1')).match(u);
    return r ? { lock: r.headers.get('X-MW-Lock'), until: +(r.headers.get('X-MW-Until') || 0) } : null; }, base + '/ops/receipt');
  check('الجوال المفتوح يحفظ لوحة التسجيل والضريبية وبياناتهما — ومعها متى ينتهي فتحها',
    saved && hdr && hdr.lock === 'ops' && hdr.until > Date.now() + 11 * 3600e3, { saved, hdr });

  // 5.12.5: جولة الحفظ تكتمل (100%) — والخطّ محفوظٌ على الجوال مرةً
  const endMsg = await page.evaluate(() => new Promise(res => {
    const t = setTimeout(() => res(null), 90000);
    navigator.serviceWorker.addEventListener('message', e => { const d = e.data || {};
      if (d.mw === 'sync' && d.end) { clearTimeout(t); res(d); } });
    navigator.serviceWorker.controller.postMessage('mw-bg'); }));
  const fontSaved = await page.evaluate(async b => !!(await (await caches.open('mw-img-v1')).match(b + '/font/IBMPlexSansArabic-Regular.ttf')), base);
  check('جولة الحفظ تكتمل 100% (لا تبقى معلّقة)', endMsg && endMsg.ok === true, endMsg);
  check('وخطّ المستندات محفوظٌ على الجوال مرةً (لا داخل كل مستند)', fontSaved);
  console.log('── 2) الجهاز الرئيسي مطفأ — التسجيل يعمل');
  await stop(srv);
  await page.goto(base + '/taxp?tab=cash');
  check('المشتريات النقدية الضريبية تُفتح والجهاز مطفأ', await page.locator('#mwoff').count() === 1 && await page.locator('#post').count() === 1);
  const pr = await page.evaluate(async b => (await (await fetch(b + '/tax/api/party?q=' + encodeURIComponent('عميل'))).json()), base);
  check('البحث عن الحساب في النموذج الضريبي يعمل بلا جهاز', Array.isArray(pr) && pr.length > 0 && pr[0].id, pr);
  const NONCE = 'lk' + Date.now().toString(36) + 'cash';
  const sendCash = () => page.evaluate(async a => { const r = await fetch(a.b + '/tax/post/cash_pur', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ csrf: MW.csrf, nonce: a.n, op: 'buy', party: a.p, supinv: 'OFF-1', date: a.d, itype: 'standard', pay: 'credit',
      kind: 'expense', treat: 'unregistered', life: 0, notes: 'قرطاسية من الجوال والجهاز مطفأ', lines: [{ acc: '5500', qty: 1, price: 210, disc: 0 }] }) });
    return r.json(); }, { b: base, n: NONCE, p: pr[0].id, d: today() });
  const c1 = await sendCash(), c2 = await sendCash();     // الضغط مرتين
  check('مشتريات نقدية والجهاز مطفأ: تُحفظ على الجوال برسالةٍ واضحة', c1.ok && c1.queued && /حين يعود الجهاز الرئيسي/.test(c1.msg) && c2.queued, c1);
  await page.goto(base + '/taxs?tab=inv');
  check('الفاتورة الضريبية تُفتح والجهاز مطفأ', await page.locator('#post').count() === 1 && await page.locator('#mwoff').count() === 1);
  await page.goto(base + '/ops/receipt');
  check('لوحة التسجيل المقفلة تُفتح والجهاز مطفأ (ما دام فتحها سارياً)', await page.locator('#post').count() === 1 && await page.locator('#mwoff').count() === 1);
  const prt = await page.evaluate(async b => (await (await fetch(b + '/api/party?q=' + encodeURIComponent('عميل النسخة'))).json()), base);
  const rc = await page.evaluate(async a => { const r = await fetch(a.b + '/api/post/receipt', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ csrf: MW.csrf, nonce: 'lk' + Date.now().toString(36) + 'rc', party: a.p, box: '1400', date: a.d, rows: [{ kind: 'cash', amount: 444 }], notes: 'قبض من الجوال' }) });
    return r.json(); }, { b: base, p: prt[0] && prt[0].id, d: today() });
  check('سند قبضٍ من اللوحة المقفلة والجهاز مطفأ: يُحفظ على الجوال', rc.ok && rc.queued, rc);
  // انتهاء الفتح على الجوال (12 ساعة) — يُحاكى بتقديم وقت انتهائه
  await page.evaluate(async u => { const c = await caches.open('mw-pages-v1'); const r = await c.match(u);
    const h = new Headers(r.headers); h.set('X-MW-Until', '1'); await c.put(u, new Response(await r.blob(), { status: 200, headers: h })); }, base + '/ops/journal');
  await page.goto(base + '/ops/journal');
  check('انتهى فتح اللوحة على الجوال ⇒ «هذه اللوحة مقفلة، يرجى إدخال الرمز» (لا تُفتح)',
    /هذه اللوحة مقفلة، يرجى إدخال الرمز/.test(await page.content()) && await page.locator('#post').count() === 0);

  console.log('── 3) عاد الجهاز الرئيسي — تُرحَّل مرةً واحدة بلا أخطاء');
  srv = await start(cfg.port);
  await page.goto(base + '/ops/receipt');
  await page.evaluate(() => navigator.serviceWorker.controller && navigator.serviceWorker.controller.postMessage('mw-flush'));
  let emptied = false;
  for (let i = 0; i < 90 && !emptied; i++) {
    emptied = await page.evaluate(() => new Promise(okk => { const q = indexedDB.open('mw-out', 1); q.onsuccess = () => {
      const g = q.result.transaction('q', 'readonly').objectStore('q').getAll(); g.onsuccess = () => okk(g.result.length === 0); }; q.onerror = () => okk(false); })).catch(() => false);
    if (!emptied) await sleep(1000);
  }
  await sleep(1000);
  const nCash = sql("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0 AND description LIKE '%قرطاسية من الجوال والجهاز مطفأ%'")[0][0];
  const nRc = sql("SELECT COUNT(*) FROM journal_entries e WHERE e.is_deleted=0 AND e.source_table='vouchers' AND EXISTS (SELECT 1 FROM journal_lines l WHERE l.entry_id=e.id AND ABS(l.cash_debit-444)<0.001)")[0][0];
  const bal = sql("SELECT ROUND(SUM(cash_debit)-SUM(cash_credit),2), ROUND(SUM(gold_debit)-SUM(gold_credit),3) FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0")[0];
  check('عاد الجهاز: أُرسل كل ما حُفظ على الجوال', emptied, emptied);
  check('المشتريات النقدية رُحّلت مرةً واحدة (رغم الضغط مرتين)', nCash === 1, nCash);
  check('وسند القبض رُحّل مرةً واحدة', nRc === 1, nRc);
  check('والدفاتر متوازنة (مدين = دائن نقداً وذهباً)', Math.abs(bal[0]) < 0.005 && Math.abs(bal[1]) < 0.0005, bal);
  const regResp = await page.goto(base + '/taxp?tab=reg');
  const regTxt = await regResp.text();
  check('ويظهر في سجلّ المشتريات الضريبية (برقمه وقيمته)', /P-\d+/.test(regTxt) && /210\.00/.test(regTxt));
  await stop(srv);
  const docs = await page.evaluate(async () => (await (await caches.open('mw-pages-v1')).keys()).map(k => k.url).filter(u => /\/doc\//.test(u)));
  if (docs.length) {
    await page.goto(docs[0]);
    const fam = await page.evaluate(() => document.fonts && [...document.fonts].some(f => /IBM Plex Sans Arabic/.test(f.family) && f.status === 'loaded'));
    check('مستندٌ محفوظ يُفتح والجهاز مطفأ — بخطّه من نسخة الجوال', /<table|<div/.test(await page.content()) && fam !== false, { fam });
  }
  srv = await start(cfg.port);
  await browser.close();
  await stop(srv);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
