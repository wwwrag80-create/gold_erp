// «تسجيل العمليات» من جوال المدير بالأصابع (5.12.94): خادم البرنامج الحقيقي + Chromium
//   node tools/offline/e2e_ops.cjs <مجلد-مؤقت> [مجلد-الصور]
// سند قبض بحساب ذهبٍ مختار ← سطرٌ لم يُضَف ← تعديل ← والجهاز مطفأ ← رفضٌ ثم «أعد الإرسال»
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/ops_e2e_');
const SHOTS = process.argv[3] || '';
const CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
function check(name, cond, info) {
  if (cond) { ok++; console.log('  ✔ ' + name); }
  else { bad++; console.log('  ✘ ' + name + (info !== undefined ? '  [' + JSON.stringify(info) + ']' : '')); }
}
const nap = ms => new Promise(r => setTimeout(r, ms));
function start(port) {
  return new Promise((res, rej) => {
    const args = [path.join(ROOT, 'tools/offline/server.py'), CFG];
    if (port) args.push(String(port));
    const p = spawn('python3', args, { cwd: ROOT, env: Object.assign({}, process.env, { QT_QPA_PLATFORM: 'offscreen' }) });
    let out = ''; p.stdout.on('data', d => { out += d; if (/ready /.test(out)) res(p); }); p.stderr.on('data', () => {});
    p.on('exit', c => rej(new Error('server exited ' + c + ' ' + out)));
    setTimeout(() => rej(new Error('server timeout')), 120000);
  });
}
const stop = p => new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); });
async function cmd(what) { fs.writeFileSync(CFG + '.cmd~', what); fs.renameSync(CFG + '.cmd~', CFG + '.cmd');
  for (let i = 0; i < 100 && fs.existsSync(CFG + '.cmd'); i++) await nap(100); await nap(400); }
async function last() { try { fs.unlinkSync(CFG + '.last'); } catch (_) {} await cmd('last');
  for (let i = 0; i < 50 && !fs.existsSync(CFG + '.last'); i++) await nap(100);
  return JSON.parse(fs.readFileSync(CFG + '.last', 'utf8')); }

(async () => {
  let srv = await start(0);
  const cfg = JSON.parse(fs.readFileSync(CFG, 'utf8')), base = cfg.url;
  await cmd('acc gold الأمانات'); await cmd('acc cash بنك الراجحي');
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: SHOTS ? 2 : 1, hasTouch: true, isMobile: true });
  const page = await ctx.newPage(); const errs = [];
  page.on('pageerror', e => errs.push(String(e)));
  const shot = async n => { if (SHOTS) await page.screenshot({ path: path.join(SHOTS, n + '.png'), fullPage: true }); };
  const party = async (sel, q) => { await page.locator(sel).pressSequentially(q, { delay: 20 }); await page.locator('.ac .list [data-i], .list [data-i]').first().dispatchEvent('mousedown'); };
  const yes = () => page.locator('#dlg .yes').click({ timeout: 8000 });
  console.log('── 1) سند قبض ذهب «إلى حساب»');
  await page.goto(base); await page.evaluate(() => navigator.serviceWorker.ready); await page.goto(base + '/ops/receipt');
  const opts = await page.$$eval('#gacc option', o => o.map(x => x.textContent));
  const boxes = await page.$$eval('#box option', o => o.map(x => x.textContent));
  check('خانة «إلى حساب» فيها حسابات الذهب كلها وصندوق الكسر أولها', opts.length >= 2 && /الأمانات/.test(opts.join()) && !/الأمانات/.test(opts[0]), opts);
  check('والصناديق والبنوك كلها', /بنك الراجحي \(بنك\)/.test(boxes.join('|')) && boxes.length >= 3, boxes);
  await party('#party', 'عميل النسخة');
  await page.selectOption('#gacc', { label: opts.find(o => /الأمانات/.test(o)) });
  check('ورصيد الحساب تحته', /رصيده/.test(await page.textContent('#gbal')), await page.textContent('#gbal'));
  await page.fill('#lw', '25.5'); await page.selectOption('#lkar', '21'); await page.click('#ladd');
  await page.fill('#lw', '4');                                   // كُتب ولم يُضَف
  await page.selectOption('#lk', 'cash'); await page.fill('#la', '150');   // ونقدٌ كذلك
  await page.selectOption('#box', { label: boxes.find(b => /الراجحي/.test(b)) });
  check('خانة حساب الذهب تختفي مع سطر النقد', !(await page.locator('#gacc').isVisible()));
  await page.selectOption('#lk', 'gold'); await page.fill('#notes', 'دفعة أولى'); await shot('ops_receipt');
  await page.click('#post');
  const rows = await page.locator('#lines tr').count() - 1;
  check('ما كُتب ولم يُضَف أُضيف أسطراً قبل الترحيل (3 أسطر)', rows === 3, rows);
  await nap(300); await shot('ops_confirm');
  const ask = await page.evaluate(() => document.body.innerText);
  check('والتأكيد يذكر الذهب وحسابه والنقد وبنكه', /25\.50 عيار 21/.test(ask) && /إلى «.*الأمانات/.test(ask) && /150\.00 ريال — إلى «بنك الراجحي/.test(ask), ask.slice(-500));
  await yes();
  await page.waitForFunction(() => { const b = document.getElementById('okbox'); return b && b.style.display === 'block'; }, null, { timeout: 15000 });
  await shot('ops_done');
  const blank = () => page.evaluate(() => ({ n: document.getElementById('notes').value, l: document.getElementById('ln').value, r: document.getElementById('lines').rows.length - 1 }));
  let B = await blank(); check('وبعد الترحيل لا يبقى بيانٌ ولا سطرٌ للسند التالي (5.12.114)', !B.n && !B.l && B.r === 0, B);
  let L = await last(); const by = n => L.lines.find(x => x[0].includes(n)) || [];
  check('في الدفاتر: الأمانات مدينةٌ بالذهب (29.75 + 4.667 مكافئ 18) والراجحي بالنقد', L.v.kind === 'receipt' && Math.abs(L.lines.filter(x => /الأمانات/.test(x[0])).reduce((a, x) => a + x[1], 0) - 34.417) < 0.01 && by('الراجحي')[3] === 150 && !by('كسر').length, L);
  console.log('── 2) تعديله من الرابط');
  await page.goto(base + '/ops/receipt?edit=' + L.v.entry_id);
  const cur = await page.evaluate(() => ({ g: document.getElementById('gacc').selectedOptions[0].textContent, b: document.getElementById('box').selectedOptions[0].textContent }));
  check('يفتح بحساب ذهبه وبنكه كما سُجّل', /الأمانات/.test(cur.g) && /الراجحي/.test(cur.b), cur);
  await page.selectOption('#gacc', { index: 0 });
  await page.fill('#notes', 'دفعة معدّلة'); await page.locator('#lines .lnote').first().fill('كسر 21');
  await page.selectOption('#lk', 'cash'); await page.fill('#ln', 'شيك');          // بيانٌ بلا مبلغ
  await shot('ops_edit');
  await page.click('#post'); await nap(300); await yes(); await nap(2500);
  L = await last();
  check('وبيان السند وبيان سطره المعدَّلان في الكشف بلا القديم — وما كُتب بلا مبلغٍ وصل سطر النقد', L.v.un === 'دفعة معدّلة  —  كسر 21 · شيك', L.v.un);
  B = await blank(); check('وبعد حفظ التعديل لا يبقى بيانٌ معلَّق', !B.n && !B.l && B.r === 0, B);
  check('وتغيير حساب الذهب إلى صندوق الكسر يصل القيد', !!by('كسر').length && !by('الأمانات').length && by('الراجحي')[3] === 150 && L.n === 1, L);
  console.log('── 3) والجهاز مطفأ');
  await cmd('acc gold ذهب الورشة');
  let seen = false;
  for (let i = 0; i < 40 && !seen; i++) { await nap(1500); await page.goto(base + (i % 2 ? '/boxes' : ''));
    seen = await page.evaluate(async b => { const c = await caches.open('mw-pages-v1'), x = await c.match(b + '/ops/payment'); return !!x && /ذهب الورشة/.test(await x.text()); }, base); }
  check('حساب ذهبٍ أُضيف في البرنامج يصل نموذج الجوال المحفوظ وحده', seen);
  await stop(srv);
  await page.goto(base + '/ops/payment');
  await party('#party', 'عميل النسخة');
  await page.selectOption('#gacc', { label: (await page.$$eval('#gacc option', o => o.map(x => x.textContent))).find(o => /الورشة/.test(o)) });
  await page.fill('#lw', '7'); await page.click('#post'); await nap(300); await yes(); await nap(1500);
  check('سند صرفٍ والجهاز مطفأ يُحفظ على الجوال', /محفوظة على الجوال/.test(await page.textContent('#mwq').catch(() => '')), await page.textContent('body').then(t => t.slice(0, 300)));
  srv = await start(cfg.port); await cmd('ops off');
  await page.goto(base).catch(() => {});
  const barHas = async (re, ms) => { for (let e = Date.now() + ms; Date.now() < e;) { if (re.test(await page.textContent('#mwq', { timeout: 500 }).catch(() => ''))) return true; await nap(700); if (Math.random() < .2) await page.goto(base).catch(() => {}); } return false; };
  let st = await last();
  if (st.n === 1) {
    check('رفضه الجهاز (التسجيل موقوف): لا يضيع — «أعد الإرسال» و«إزالة»', await barHas(/أعد الإرسال/, 60000), await page.textContent('#mwq').catch(() => ''));
    await shot('ops_resend');
    await cmd('ops on');
    await page.locator('#mwq button[data-r]').first().click();
  } else check('وصل قبل الإيقاف (السباق مع الأمر) — يُعاد الفحص', false, st);
  for (let i = 0; i < 30 && st.n === 1; i++) { await nap(1000); st = await last(); }
  L = st;
  check('وبعد زوال السبب يُسجَّل بضغطة: 7 جم من «ذهب الورشة»', st.n === 2 && L.v.kind === 'payment' && Math.abs(by('الورشة')[2] - 7) < 0.01, st);
  await nap(1200); check('ويختفي الشريط', await page.locator('#mwq').count() === 0);
  check('ولا خطأ في الصفحات', errs.length === 0, errs.slice(0, 4));
  await browser.close(); await stop(srv).catch(() => {});
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  process.exit(bad ? 1 : 0);
})().catch(e => { console.error(String(e).slice(0, 900)); process.exit(2); });
