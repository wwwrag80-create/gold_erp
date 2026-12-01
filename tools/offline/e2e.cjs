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
  let n = 0; for (const k of ['mw-pages-v1', 'mw-img-v1']) n += (await (await caches.open(k)).keys()).length; return n; });
// ما يُقارن من الكشف: الأسطر (بلا الأزرار) والبطاقات والفترة المختارة والتاريخان
const GRAB = `(function(doc){return {rows:[].map.call(doc.querySelectorAll('#stmtbox tr[data-s]'),function(r){
  return [].slice.call(r.children,0,10).map(function(td){return td.textContent.replace(/\\s+/g,' ').trim();});}),
  kpis:[].map.call(doc.querySelectorAll('.kpis .kpi'),function(k){return k.textContent.replace(/\\s+/g,' ').trim();}),
  chip:[].map.call(doc.querySelectorAll('.chips a.chip.on'),function(c){return c.textContent.trim();}),
  from:(doc.querySelector('input[name=from]')||{}).value||'',to:(doc.querySelector('input[name=to]')||{}).value||''};})`;
const gz = u => new Promise(r => require('http').get(u, { headers: { 'Accept-Encoding': 'gzip' } },
  res => { res.resume(); r(res.headers['content-encoding'] || ''); }).on('error', () => r('')));
function day(n) { const d = new Date(); d.setDate(d.getDate() - n); const z = x => (x < 10 ? '0' : '') + x;
  return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()); }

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
  check('حفظ كل الصفحات وحده بلا نقر (الرئيسية · الصناديق · الكشوف · التحليل · الدليل · الأطقم · الصور · فهرس البحث)', n >= total && total >= 12
    && list.pages.some(p => /\/sets\?by=no&q=8100$/.test(p.u)) && list.pages.some(p => p.img) && list.pages.some(p => /\/offline\/index$/.test(p.u)), { n, total });
  check('الصفحات تصل مضغوطة (أقلّ استهلاكاً لباقة الجوال)', (await gz(base)) === 'gzip');
  const stmtUrl = base + '/stmt?acc=' + cfg.acc;
  check('كشف كل عميلٍ فيها وبصمةُ حسابه', list.pages.some(p => p.u.endsWith('/stmt?acc=' + cfg.acc) && p.f));
  await page.goto(stmtUrl);
  const liveRows = await page.locator('#stmtbox tr[data-s]').count();
  check('والصفحة حيّة: «● مباشر»', /● مباشر/.test(await page.locator('.live').textContent()));
  // ما يعرضه الجهاز نفسه لكل فترة (بلا حفظ) — يُقارن به ما يعرضه الجوال والجهاز مطفأ
  const PERS = ['&per=today', '&per=yesterday', '&per=week', '&per=month', '&per=prev_month', '&per=year',
    '&from=' + day(45) + '&to=' + day(30), '&from=' + day(7)];
  const truth = {};
  for (const q of PERS) truth[q] = await page.evaluate(`(async()=>{const h=await (await fetch(${JSON.stringify(stmtUrl + q)})).text();
    return (${GRAB})(new DOMParser().parseFromString(h,'text/html'));})()`);
  const QS = ['/api/acc?q=' + encodeURIComponent('عميل'), '/api/acc?q=14&p=1', '/api/party?q=' + encodeURIComponent('عمي'),
    '/api/cust?q=' + encodeURIComponent('عميل'), '/api/models?q=of'];
  const apiTruth = {};
  for (const q of QS) apiTruth[q] = await page.evaluate(async u => (await fetch(u)).json(), base + q);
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
  const diff = [];
  for (const q of PERS) { await page.goto(stmtUrl + q);
    const got = await page.evaluate(`(${GRAB})(document)`);
    if (JSON.stringify(got) !== JSON.stringify(truth[q])) diff.push({ q, got, want: truth[q] }); }
  check('كل فترةٍ (اليوم · أمس · الأسبوع · الشهر · الماضي · السنة · من/إلى) تُعرض والجهاز مطفأ كما يعرضها الجهاز تماماً: الأسطر والرصيد السابق والبطاقات', diff.length === 0, diff.slice(0, 1));
  const apiDiff = [];
  for (const q of QS) { const got = await page.evaluate(async u => (await fetch(u)).json(), base + q);
    if (JSON.stringify(got) !== JSON.stringify(apiTruth[q])) apiDiff.push({ q, got, want: apiTruth[q] }); }
  check('البحث عن حسابٍ أو جهةٍ أو عميلٍ أو موديل يعمل والجهاز مطفأ — بنتائج الجهاز نفسها', apiDiff.length === 0 && apiTruth[QS[0]].length > 0, apiDiff.slice(0, 1));
  await page.goto(base + '/sets?by=no&q=8100');
  check('وحركة أي طقمٍ برقمه', /8100/.test(await page.content()) && await page.locator('#mwoff').count() === 1);
  await page.goto(base + '?tab=guide');
  const img = await page.evaluate(async () => { const i = document.querySelector('img[src*="/img/"]'); if (!i) return -1;
    i.loading = 'eager'; i.scrollIntoView(); await new Promise(r => setTimeout(r, 800)); return i.naturalWidth; });
  check('وصور الدليل محفوظةٌ تظهر بلا جهاز', img > 0, img);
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
  const needless = refetched.filter(u => map1[u].f === map0[u].f);
  const still = others.filter(u => map1[u] && map0[u] && map1[u].f === map0[u].f);
  check('ولا يُنزَّل من جديد إلا ما تغيّر: كشفا الحسابين اللذين تحرّكا وحدهما', map1[mine] && map0[mine] && map1[mine].f !== map0[mine].f
    && needless.length === 0 && refetched.length <= 1 && still.length >= 3, { mine: !!mine, others: others.length, refetched: refetched.length, needless: needless.length, still: still.length });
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
