// «النسخة على جوال المدير» من طرفٍ لطرف (5.11.5): خادم البرنامج الحقيقي + Chromium
//   node tools/offline/e2e.cjs <مجلد-مؤقت>
// احفظ كل شيء ← أطفئ «الجهاز الرئيسي» ← تصفّح من الجوال ← أعده ← غيّر البيانات ← اخرج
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
function start(port, extra) {
  return new Promise((res, rej) => {
    const args = [path.join(ROOT, 'tools/offline/server.py'), CFG];
    if (port) args.push(String(port));
    const p = spawn('python3', args, { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }, extra || {}) });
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
// ما حُفظ على الجوال من قائمة الجهاز: الناقص، وتاريخ حفظ كل صفحةٍ وبصمتها
const STATE = async (pg, b) => pg.evaluate(async b => {
  const L = (await (await fetch(b + '/offline/list', { cache: 'no-store' })).json()).pages;
  const P = await caches.open('mw-pages-v1'), I = await caches.open('mw-img-v1');
  let miss = 0, tagged = 0, pages = 0; const saved = {}, fp = {};
  for (const it of L) { const u = new URL(it.u, location.href).href; const x = await (it.img ? I : P).match(u);
    if (!it.img) pages++;
    if (!x) miss++; else if (!it.img) { if (x.headers.get('X-MW-F') !== null) tagged++; saved[u] = x.headers.get('X-MW-Saved'); fp[u] = x.headers.get('X-MW-F'); } }
  return { total: L.length, pages, miss, tagged, saved, fp };
}, b);
async function until(fn, ms, every) { const end = Date.now() + ms; let v;
  while (Date.now() < end) { v = await fn(); if (v.done) return v; await new Promise(r => setTimeout(r, every || 1500)); } return v; }
function day(n) { const d = new Date(); d.setDate(d.getDate() - n); const z = x => (x < 10 ? '0' : '') + x;
  return d.getFullYear() + '-' + z(d.getMonth() + 1) + '-' + z(d.getDate()); }

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8'));
  const base = cfg.url;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 800 } });
  const page = await ctx.newPage();
  console.log('── 1) الجهاز الرئيسي يعمل: يحفظ الجوال كل شيء وحده');
  await page.goto(base);
  await page.evaluate(() => navigator.serviceWorker.ready);
  await page.reload();
  check('عامل الخدمة يعمل على الجوال', await page.evaluate(() => !!navigator.serviceWorker.controller));
  check('الرابط نظيف: لا لوحة ولا زرّ للنسخة', await page.locator('#mwoffp, #mwsave, #mwwipe, .mwnew').count() === 0);
  const list = await page.evaluate(async b => (await (await fetch(b + '/offline/list')).json()), base);
  const total = list.pages.length;
  const t1 = Date.now();
  let hop = 0;   // يتنقّل المستخدم بين الصفحات أثناء الحفظ
  const st1 = await until(async () => { await page.goto(hop++ % 2 ? base + '/boxes' : base);
    const x = await STATE(page, base); x.done = x.miss === 0; return x; }, 180000);
  const n = await cacheCount(page);
  check('الحفظ في عامل الخدمة بحُزَمٍ من الجهاز — يكتمل وحده ولو تنقّل المستخدم', st1.miss === 0, { miss: st1.miss, sec: Math.round((Date.now() - t1) / 1000) });
  check('ومستندات آخر العمليات (الفواتير والسندات) محفوظةٌ كذلك', list.pages.some(p => /\/doc\/invoices\//.test(p.u)) && list.pages.some(p => /\/doc\/(vouchers|manual)\//.test(p.u)));
  check('حفظ كل الصفحات وحده بلا نقر (الرئيسية · الصناديق · الكشوف · التحليل · الدليل · الأطقم · الصور · فهرس البحث)', n >= total && total >= 12
    && list.pages.some(p => /\/sets\?by=no&q=8100$/.test(p.u)) && list.pages.some(p => p.img) && list.pages.some(p => /\/offline\/index$/.test(p.u)), { n, total });
  check('الصفحات تصل مضغوطة (أقلّ استهلاكاً لباقة الجوال)', (await gz(base)) === 'gzip');
  // 5.11.17: صور أخفّ ومعاينةٌ فورية وفرزٌ على الجوال
  const im5 = await page.evaluate(async b => { const h = await (await fetch(b + '?tab=guide', { cache: 'no-store' })).text();
    const m = h.match(/<img[^>]+src="([^"]+\/img\/OF2[^"]+)"/); if (!m) return { none: 1 };
    return { u: new URL(m[1].replace(/&amp;/g, '&'), location.href).href,
      blur: /class="ph"[^>]*background-image:url\(data:image\/webp;base64,/.test(h) }; }, base);
  // من الجهاز الرئيسي مباشرةً (لا من نسخة الجوال)
  const raw = (u, acc) => new Promise(r => require('http').get(u, { headers: { Accept: acc, Cookie: '' } }, res => {
    let n = 0; res.on('data', d => { n += d.length; }); res.on('end', () => r({ t: res.headers['content-type'], n })); }).on('error', () => r({})));
  if (im5.u) { const w = await raw(im5.u, 'image/webp,image/*'), j = await raw(im5.u, 'image/jpeg');
    Object.assign(im5, { webp: w.t, wn: w.n, jpg: j.t, jn: j.n }); }
  check('صور الدليل بصيغة WebP لمن يعرضها (أخفّ من JPEG)', im5.webp === 'image/webp' && im5.wn > 0 && im5.wn < im5.jn, im5);
  check('ومعاينةٌ ضبابية صغيرة داخل الصفحة لكل صورة — تظهر فوراً ولو تأخّرت الصورة', im5.blur, im5);
  await page.goto(base + '?tab=guide');
  const srt = await page.evaluate(() => { window.__same = 1; const s = document.querySelector('select[name=sort]'); const ks = () => [].map.call(document.querySelectorAll('section.grid article.card'), c => +c.getAttribute('data-k'));
    if (!s) return null; const a = ks(); s.value = 'za'; s.dispatchEvent(new Event('change')); const b = ks();
    s.value = 'most'; s.dispatchEvent(new Event('change'));
    const c = [].map.call(document.querySelectorAll('section.grid article.card'), x => +x.getAttribute('data-c'));
    return { a, b, c, url: location.search }; });
  await page.waitForTimeout(600);
  const same = await page.evaluate(() => window.__same === 1);
  check('فرز الدليل فوريٌّ على الجوال نفسه (بلا إعادة تحميلٍ ولا طلبٍ من الجهاز)', srt && srt.a.length >= 3 && srt.b[0] === Math.max(...srt.a)
    && srt.c.every((v, i, a) => !i || a[i - 1] >= v) && /sort=most/.test(srt.url) && same, { srt, same });
  const stmtUrl = base + '/stmt?acc=' + cfg.acc;
  check('كشف كل عميلٍ فيها وبصمةُ حسابه', list.pages.some(p => p.u.endsWith('/stmt?acc=' + cfg.acc) && p.f));
  await page.goto(stmtUrl);
  const liveRows = await page.locator('#stmtbox tr[data-s]').count();
  check('والصفحة حيّة: «● مباشر»', /● مباشر/.test(await page.locator('.live').textContent()));
  await page.goto(base + '/moves?g=all');
  const mt = await page.evaluate(() => { const t = document.querySelector('table.tbl'); const r = t && t.rows[t.rows.length - 1];
    return r ? { cls: r.className, first: r.cells[0].textContent, w: [].slice.call(r.cells, 1).map(c => c.textContent).join(' ') } : null; });
  check('«الفواتير والحركة»: صفٌّ أخير بالإجمالي (مجموع الأوزان) في كل قسم', mt && /mwtot/.test(mt.cls) && mt.first === 'الإجمالي' && /\d/.test(mt.w || ''), mt);
  await page.goto(stmtUrl);
  const tot = await page.evaluate(() => { const t = document.querySelector('#stmtbox table'); const r = t && t.rows[t.rows.length - 1];
    return r ? { cls: r.className, first: r.cells[0].textContent, nums: [].filter.call(r.cells, c => /\d/.test(c.textContent)).length } : null; });
  check('صفٌّ أخير بالإجمالي في الكشف (مجموع كل عمودٍ والرصيد الأخير) — كالبرنامج المكتبي', tot && /mwtot/.test(tot.cls) && tot.first === 'الإجمالي' && tot.nums >= 2, tot);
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
  console.log('── 2) أُطفئ الجهاز الرئيسي');
  await stop(srv);
  await page.goto(stmtUrl);
  await page.waitForSelector('#mwoff', { state: 'attached', timeout: 10000 }).catch(() => {});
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
  await page.goto(base + '?tab=guide&view=all&sort=most');
  const offSort = await page.evaluate(() => { const c = [].map.call(document.querySelectorAll('section.grid article.card'), x => +x.getAttribute('data-c'));
    return { c, sel: (document.querySelector('select[name=sort]') || {}).value, off: !!document.getElementById('mwoff') }; });
  check('وأي فرزٍ للدليل والجهاز مطفأ (من النسخة الواحدة المحفوظة)', offSort.off && offSort.sel === 'most'
    && offSort.c.every((v, i, a) => !i || a[i - 1] >= v), offSort);
  await page.goto(base + '/sets?by=no&q=8100');
  check('وحركة أي طقمٍ برقمه', /8100/.test(await page.content()) && await page.locator('#mwoff').count() === 1);
  await page.goto(base + '?tab=guide');
  const img = await page.evaluate(async () => { const i = document.querySelector('img[src*="/img/"]'); if (!i) return -1;
    i.loading = 'eager'; i.scrollIntoView(); await new Promise(r => setTimeout(r, 800)); return i.naturalWidth; });
  check('وصور الدليل محفوظةٌ تظهر بلا جهاز', img > 0, img);
  const docU = (list.pages.find(p => /\/doc\/invoices\//.test(p.u)) || {}).u;
  await page.goto(new URL(docU, base).href);
  check('والفاتورة نفسها (المستند) تُفتح والجهاز مطفأ', /طباعة \/ PDF/.test(await page.content()), docU);
  await page.goto(base + '?tab=guide');
  const full = await page.evaluate(async () => { const i = document.querySelector('img[src*="/img/"]'); if (!i) return { s: -1 };
    const u = new URL(i.getAttribute('src'), location.href); u.searchParams.set('full', '1');
    const r = await fetch(u.href); return { s: r.status, t: r.headers.get('Content-Type'), n: (await r.blob()).size }; });
  check('والصورة الكاملة بلا جهاز: تُعرض المصغّرة المحفوظة بدلها', full.s === 200 && /^image\//.test(full.t || '') && full.n > 0, full);
  const retry = await page.evaluate(async () => { const i = document.querySelector('img[src*="/img/"]'); if (!i) return { s: -1 };
    const u = new URL(i.getAttribute('src'), location.href); const out = {};
    u.searchParams.set('r', '3'); let r = await fetch(u.href); out.retry = r.status + ' ' + (await r.blob()).size;
    u.searchParams.delete('r'); u.searchParams.set('v', 'older-or-newer'); r = await fetch(u.href); out.other = r.status + ' ' + (await r.blob()).size;
    return out; });
  check('صورة الدليل لا تختفي أبداً: إعادة المحاولة تجد المحفوظة، وإصدارٌ آخر يُعرض بالمحفوظ منها', /^200 [1-9]/.test(retry.retry || '') && /^200 [1-9]/.test(retry.other || ''), retry);
  await page.goto(stmtUrl);
  const post = await page.evaluate(async b => { const r = await fetch(b + '/api/post/receipt', { method: 'POST', body: '{}', headers: { 'Content-Type': 'application/json' } }); return { s: r.status, j: await r.json() }; }, base);
  check('طلبٌ ناقص والجهاز مطفأ: رسالة قصيرة لا تعليق', !post.j.ok && /الجهاز الرئيسي/.test(post.j.error), post);
  console.log('── 2ب) التسجيل والتعديل والجهاز مطفأ — يُحفظ على الجوال');
  await page.goto(base + '/ops/receipt');
  check('صفحة التسجيل تفتح والجهاز مطفأ', await page.locator('#mwoff').count() === 1 && await page.locator('#post').count() === 1);
  const party = await page.evaluate(async b => (await (await fetch(b + '/api/party?q=' + encodeURIComponent('عميل النسخة'))).json()), base);
  const pid = party[0] && party[0].id;
  const NON = 'e2e' + Date.now().toString(36) + 'rc';
  const sendRc = () => page.evaluate(async a => { const r = await fetch(a.b + '/api/post/receipt', { method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ csrf: MW.csrf, nonce: a.n, party: a.p, box: '1400', date: a.d, rows: [{ kind: 'cash', amount: 333 }], notes: 'من الجوال' }) }); return r.json(); },
    { b: base, n: NON, p: pid, d: day(0) });
  const q1 = await sendRc();
  const q1b = await sendRc();                       // الضغط مرتين
  check('سند قبضٍ والجهاز مطفأ: يُحفظ على الجوال برسالةٍ واضحة', pid && q1.ok && q1.queued && /حين يعود الجهاز الرئيسي/.test(q1.msg) && q1b.queued, { pid, q1 });
  await page.goto(base + '/ops/sale');
  const wo = await page.evaluate(async b => (await (await fetch(b + '/api/wo?no=8103&mode=sale')).json()), base);
  check('بيانات الطقم للبيع تكتمل بلا جهاز (كما يردّها الجهاز)', wo.ok && wo.no === '8103' && wo.avail > 0, wo);
  const sale = await page.evaluate(async a => { const src = (document.getElementById('src') || {}).value;
    const r = await fetch(a.b + '/api/post/sale', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ csrf: MW.csrf, nonce: 'e2e' + Date.now().toString(36) + 'sl', party: a.p, src: +src, date: a.d,
        lines: [{ no: '8103', weight: a.w, karat: 18, wage: 5 }] }) }); return r.json(); }, { b: base, p: pid, d: day(0), w: wo.avail });
  const wo2 = await page.evaluate(async b => (await (await fetch(b + '/api/wo?no=8103&mode=sale')).json()), base);
  check('بيع طقمٍ والجهاز مطفأ يُحفظ، ولا يُعرض الطقم نفسه للبيع ثانيةً', sale.queued && !wo2.ok && /محفوظة على الجوال/.test(wo2.error), { sale, wo2 });
  await page.goto(base + '/no-such-page');
  check('صفحةٌ لم تُحفظ والجهاز مطفأ: تُعرض صفحةٌ محفوظة لا صفحةٌ فارغة', await page.locator('#mwoff').count() === 1
    && !/غير متصل الآن/.test(await page.content()));
  await page.goto(base + '/ops/sale?edit=999999');
  check('تعديل مستندٍ لم يُحفظ: سطرٌ واضح لا نموذج تسجيلٍ جديد', /يحتاج الجهاز الرئيسي/.test(await page.content()) && await page.locator('#post').count() === 0);
  await page.goto(stmtUrl);
  await page.waitForTimeout(900);
  check('شريطٌ صغير يذكر ما ينتظر الإرسال', /2 عملية محفوظة على الجوال/.test(await page.locator('#mwq').textContent().catch(() => '')));
  // 5.11.22: جوالٌ بلا نسخةٍ محفوظة والجهاز لا يصل — صفحة الانتظار تقول السبب
  await page.evaluate(async () => { for (const k of await caches.keys()) await caches.delete(k); });
  await page.goto(stmtUrl);
  await page.waitForFunction(() => { const w = document.getElementById('why'); return w && w.textContent.length > 5; }, null, { timeout: 15000 }).catch(() => {});
  const why = await page.evaluate(() => (document.getElementById('why') || {}).textContent || '');
  check('بلا نسخةٍ والجهاز لا يصل: صفحة الانتظار تقول السبب وتعيد المحاولة وحدها', /لا يصل الجوال إلى الجهاز الرئيسي/.test(why)
    && await page.locator('#again').count() === 1 && await page.locator('#direct').count() === 1, why);
  console.log('── 3) عاد الجهاز الرئيسي');
  srv = await start(cfg.port);
  await page.waitForFunction(() => !document.getElementById('mwoff') && !!document.querySelector('.live'), null, { timeout: 90000 }).catch(() => {});
  check('الرابط يعود حيّاً وحده («● مباشر») — ومن صفحة الانتظار تُفتح الصفحة وحدها', await page.locator('#mwoff').count() === 0 && /● مباشر/.test(await page.locator('.live').textContent().catch(() => '')));
  await page.waitForFunction(() => new Promise(ok => { const q = indexedDB.open('mw-out', 1); q.onsuccess = () => {
    const g = q.result.transaction('q', 'readonly').objectStore('q').getAll(); g.onsuccess = () => ok(g.result.length === 0); }; q.onerror = () => ok(false); }),
    null, { timeout: 90000, polling: 1000 }).catch(() => {});
  await page.goto(stmtUrl);
  const html = await page.content();
  // أسطر الكشف وحدها (صف الإجمالي قد يحمل المبلغ نفسه)
  const rows333 = () => page.evaluate(() => [].filter.call(document.querySelectorAll('#stmtbox tr[data-s]'), r => /333\.00/.test(r.textContent)).length);
  const n333 = await rows333();
  check('عاد الجهاز: سُجّل ما حُفظ على الجوال وحده (السند والبيع) في الدفاتر', n333 >= 1 && /8103|S-/.test(html) && await page.locator('#mwq').count() === 0, { n333 });
  const again = await sendRc();
  await page.goto(stmtUrl);
  const n333b = await rows333();
  check('ولا يُرحَّل مرتين أبداً (ولو أُعيد الإرسال بعد إعادة تشغيل الجهاز)', again.ok && again.again && n333b === n333, { again, n333, n333b });
  console.log('── 4) تغيّرت البيانات على الجهاز الرئيسي');
  await until(async () => ({ done: (await STATE(page, base)).miss === 0 }), 120000);
  const s40 = await STATE(page, base);
  const before = await page.locator('#stmtbox tr[data-s]').count();
  fs.writeFileSync(CFG + '.cmd', 'post');
  const t0 = Date.now();
  await page.waitForFunction(n => document.querySelectorAll('#stmtbox tr[data-s]').length > n, before, { timeout: 100000 }).catch(() => {});
  const after = await page.locator('#stmtbox tr[data-s]').count();
  const sec4 = (Date.now() - t0) / 1000;
  check('الجهاز الرئيسي يدفع الجديد: الصفحة المفتوحة تتحدّث وحدها خلال ثوانٍ بلا زرّ (القيد الجديد ظاهر)', after === before + 1 && /777/.test(await page.content()) && await page.locator('.mwnew').count() === 0 && sec4 < 12, { before, after, sec: Math.round(sec4) });
  const mine = Object.keys(s40.saved).find(u => u.endsWith('/stmt?acc=' + cfg.acc));
  const s41 = await until(async () => { const x = await STATE(page, base); x.done = x.miss === 0 && x.fp[mine] !== s40.fp[mine]; return x; }, 60000);
  const others = Object.keys(s40.saved).filter(u => /\/stmt\?acc=/.test(u) && u !== mine);
  const needless = others.filter(u => s41.fp[u] === s40.fp[u] && s41.saved[u] !== s40.saved[u]);
  const still = others.filter(u => s41.fp[u] === s40.fp[u] && s41.saved[u] === s40.saved[u]);
  check('ونسخة الجوال تتحدّث معها فوراً — ولا يُنزَّل إلا ما تغيّر (كشف الحساب الذي تحرّك وحده)', mine && s41.fp[mine] !== s40.fp[mine]
    && needless.length === 0 && still.length >= 1, { mine: !!mine, others: others.length, needless: needless.length, still: still.length });
  const tn = Date.now();
  const rn = await page.goto(base + '/boxes');
  const tb = Date.now() - tn;
  const rs = await page.goto(stmtUrl);
  check('والصفحة المحفوظة الحاليّة تُفتح فوراً من الجوال (بلا انتظار الجهاز) وبأرقامه نفسها', rs.headers()['x-mw-from'] === 'cache'
    && await page.locator('#stmtbox tr[data-s]').count() === after && /● مباشر/.test(await page.locator('.live').textContent()),
    { stmt: rs.headers()['x-mw-from'], boxes: rn.headers()['x-mw-from'], ms: tb });
  console.log('── 4ج) والرابط مغلق: العامل يحدّث النسخة ويرسل المحفوظ في الخلفية');
  const v0 = (await page.evaluate(async b => (await (await fetch(b + '/ver', { cache: 'no-store' })).json()), base)).v;
  const ctx2 = await browser.newContext({ viewport: { width: 390, height: 800 } });
  // جوالٌ ثانٍ لا تُزامن صفحتُه شيئاً (كأن الرابط مغلق) — العامل وحده يعمل
  await ctx2.addInitScript(() => { try { const o = ServiceWorker.prototype.postMessage;
    ServiceWorker.prototype.postMessage = function (m) { if (!localStorage.getItem('e2e_free') && m && (m === 'mw-bg' || m.t === 'bg')) return;
      return o.apply(this, arguments); }; } catch (_) {} });
  const p2 = await ctx2.newPage();
  await p2.goto(base);
  await p2.evaluate(() => navigator.serviceWorker.ready);
  const csrf2 = await p2.evaluate(() => MW.csrf);
  await p2.goto(base + '/sw.js');
  const cdp = await ctx2.newCDPSession(p2);
  const regs = {};
  cdp.on('ServiceWorker.workerRegistrationUpdated', e => e.registrations.forEach(r => { regs[r.registrationId] = r; }));
  await cdp.send('ServiceWorker.enable');
  await p2.waitForTimeout(600);
  const reg = Object.values(regs).find(r => !r.isDeleted);
  const origin = new URL(base).origin;
  const state = () => STATE(p2, base);
  const s0 = await state();
  await cdp.send('ServiceWorker.dispatchPeriodicSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-pages' });
  let s1 = s0;
  for (let k = 0; k < 60; k++) { await p2.waitForTimeout(2000); s1 = await state(); if (!s1.miss) break; }
  check('والرابط مغلق: العامل ينزّل النسخة كلها في الخلفية (تحديثٌ دوري) — كل صفحةٍ ببصمتها', reg && s0.miss > 0 && s1.miss === 0 && s1.tagged >= s1.pages - 2,
    { reg: !!reg, before: s0.miss, after: s1.miss, tagged: s1.tagged, pages: s1.pages });
  const NON2 = 'e2e' + Date.now().toString(36) + 'bg';
  await p2.evaluate(a => new Promise((ok, no) => { const q = indexedDB.open('mw-out', 1);
    q.onupgradeneeded = () => { const d = q.result; if (!d.objectStoreNames.contains('q')) d.createObjectStore('q', { keyPath: 'k' }); };
    q.onsuccess = () => { const t = q.result.transaction('q', 'readwrite');
      t.objectStore('q').put({ k: a.n, u: a.b + '/api/post/receipt', t: Date.now(), st: 'wait', lb: 'سند قبض',
        b: JSON.stringify({ csrf: a.c, nonce: a.n, party: a.p, box: '1400', date: a.d, rows: [{ kind: 'cash', amount: 444 }], notes: 'في الخلفية' }) });
      t.oncomplete = () => ok(); t.onerror = () => no(t.error); }; q.onerror = () => no(q.error); }),
    { b: base, n: NON2, c: csrf2, p: pid, d: day(0) });
  await cdp.send('ServiceWorker.dispatchSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-out', lastChance: false });
  const emptied = await p2.waitForFunction(() => new Promise(ok => { const q = indexedDB.open('mw-out', 1); q.onsuccess = () => {
    const g = q.result.transaction('q', 'readonly').objectStore('q').getAll(); g.onsuccess = () => ok(g.result.length === 0); }; q.onerror = () => ok(false); }),
    null, { timeout: 30000, polling: 500 }).then(() => true).catch(() => false);
  await cdp.send('ServiceWorker.dispatchSyncEvent', { origin, registrationId: reg.registrationId, tag: 'mw-out', lastChance: true });
  await p2.waitForTimeout(800);
  const n444 = ((await (await page.goto(stmtUrl)).text()).match(/444\.00/g) || []).length;
  check('عمليةٌ محفوظة على الجوال تُرسل وحدها حين يعود الاتصال والرابط مغلق — مرةً واحدة', emptied && n444 >= 1, { emptied, n444 });
  await ctx2.close();
  console.log('── 4ب) رمز دخول الرابط عبر الجوال');
  fs.writeFileSync(CFG + '.cmd', 'pin');
  await page.waitForTimeout(1500);
  await page.goto(base);
  const askPin = await page.locator('input[name=pin]').count();
  if (askPin) { await page.fill('input[name=pin]', '1234'); await Promise.all([page.waitForNavigation({ timeout: 30000 }).catch(() => {}), page.locator('input[name=pin]').press('Enter')]); }
  await page.waitForTimeout(800);
  const afterPin = await page.content();
  check('الدخول برمز الرابط يمرّ (لا رسالة «غير متصل»)', askPin === 1 && /● مباشر/.test(afterPin) && !/غير متصل/.test(afterPin), { askPin });
  console.log('── 4د) تحديث البرنامج على الجهاز يصل الجوال وحده (5.12.2)');
  await page.goto(stmtUrl);
  await page.waitForTimeout(1500);
  const appBefore = await page.evaluate(() => document.documentElement.getAttribute('data-app'));
  await stop(srv);
  srv = await start(cfg.port, { MW_FAKE_VERSION: '99.9.9' });
  const switched = await page.waitForFunction(() => document.documentElement.getAttribute('data-app') === '99.9.9'
    && !document.getElementById('mwoff'), null, { timeout: 60000, polling: 500 }).then(() => true).catch(() => false);
  const foot = await page.locator('.mfoot').textContent().catch(() => '');
  const swv = await page.evaluate(async () => { const r = await navigator.serviceWorker.getRegistration(document.documentElement.getAttribute('data-base'));
    const w = r && (r.active || r.waiting); if (!w) return ''; return (await (await fetch(w.scriptURL, { cache: 'no-store' })).text()).match(/jadeite ([\d.]+)/) ? 'ok' : ''; });
  check('الجهاز تحدّث ⇒ الصفحة المفتوحة على الجوال تتجدّد وحدها بالإصدار الجديد (بلا نقر)',
    switched && /99\.9\.9/.test(foot) && appBefore !== '99.9.9', { appBefore, foot, swv });
  console.log('── 5) الخروج يمسح النسخة');
  await page.goto(base + '/logout').catch(async () => { await page.waitForTimeout(1500); await page.goto(base + '/logout'); });
  await page.waitForTimeout(500);
  const left = await page.evaluate(async u => { const c = await caches.open('mw-pages-v1');
    return { n: (await c.keys()).length, stmt: !!(await c.match(u)) }; }, stmtUrl);
  check('«خروج» يمسح ما حُفظ', !left.stmt && left.n <= 1, left);
  await browser.close();
  await stop(srv);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
