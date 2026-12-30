// الرابط يُفتح وجهاز البرنامج مطفأ (5.12.135) — البرنامج الحقيقي + موقع Cloudflare الحقيقي (على هذا الجهاز) + متصفحٌ بحجم الجوال
//   node tools/offline/e2e_cloud.cjs [مجلد-مؤقت] [new|swap|pin|old]      (بلا الثالث: كلها)
const { chromium } = require('playwright');
const { spawn, spawnSync } = require('child_process');
const fs = require('fs'), path = require('path');
const ROOT = path.resolve(__dirname, '..', '..');
const TMP = process.argv[2] || fs.mkdtempSync('/tmp/linkcloud_');
fs.mkdirSync(TMP, { recursive: true });
const PART = process.argv[3] || 'all', SHOTS = process.env.SHOTS;
const HOST = 'fac.tail1.ts.net', CFG = path.join(TMP, 'srv.json');
let ok = 0, bad = 0;
const nap = ms => new Promise(r => setTimeout(r, ms));
function check(name, cond, info) { cond ? ok++ : bad++; console.log((cond ? '  ✔ ' : '  ✘ ') + name + (cond || info === undefined ? '' : '  [' + JSON.stringify(info).slice(0, 700) + ']')); }
async function until(fn, ms = 15000, every = 200) { const end = Date.now() + ms; let v; while (Date.now() < end) { try { v = await fn(); } catch (e) { v = 0; } if (v) return v; await nap(every); } return v; }
function run(cmd, args, env, mark) { return new Promise((res, rej) => { const p = spawn(cmd, args, { cwd: ROOT, env: { ...process.env, QT_QPA_PLATFORM: 'offscreen', ...env } }); let out = '';
  p.stdout.on('data', d => { out += d; if (mark.test(out)) res({ p, out }); }); p.stderr.on('data', d => { out += d; }); p.on('exit', c => rej(new Error('exit ' + c + ' ' + out.slice(-800)))); setTimeout(() => rej(new Error('timeout ' + out.slice(-500))), 90000); }); }
const kill = p => new Promise(r => { p.on('exit', () => r()); p.kill('SIGKILL'); });

(async () => {
  const site = path.join(TMP, 'site');
  const b = spawnSync('python3', ['mobile/tools/build_site.py', site], { cwd: ROOT }); if (b.status) throw new Error(String(b.stderr));
  const cl = await run('node', ['--no-warnings', 'mobile/tests/cloud_host.mjs', site], {}, /cloud (http\S+)/);
  const CLOUD = cl.out.match(/cloud (http\S+)/)[1];
  const env = { MW_DNS: HOST, MANAGER_CLOUD_URL: CLOUD };
  let pc = await run('python3', ['tools/offline/server.py', CFG], env, /ready /), cfg = JSON.parse(fs.readFileSync(CFG));
  let reach = true;                                     // أيصل هذا الجوال إلى الجهاز؟ (افتراضاً: كما تصله السحابة)
  const T = async (q, body) => { const m = /up=([01])/.exec(q || ''); if (m) reach = m[1] === '1'; return (await fetch(CLOUD + '/_t?' + (q || ''), body ? { method: 'POST', body } : {})).json(); };
  const cmd = async (c) => { fs.rmSync(CFG + '.last', { force: true }); fs.writeFileSync(CFG + '.cmd', c); await until(() => !fs.existsSync(CFG + '.cmd')); await nap(200); };
  const push = async () => { await cmd('cloud'); await until(() => fs.existsSync(CFG + '.last'), 30000); return JSON.parse(fs.readFileSync(CFG + '.last')); };
  const pcOn = async () => { if (!pc) pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /); await T('up=1&pc=' + cfg.port); };
  const pcOff = async () => { await T('up=0'); if (pc) await kill(pc.p); pc = null; };
  const TOK = cfg.url.split('/m/')[1], LIVE = `https://${HOST}/m/${TOK}`;
  const browser = await chromium.launch(), errs = [];
  // جوالٌ جديد: ts.net يصل جهاز البرنامج إن كان يعمل
  const phone = async () => { const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: SHOTS ? 2 : 1 });
    await ctx.route(`https://${HOST}/**`, async r => { if (!pc || !reach) return r.abort('connectionrefused'); const u = new URL(r.request().url());
      if (/sw\.js$/.test(u.pathname)) return r.abort();
      try { const x = await ctx.request.fetch(`http://127.0.0.1:${cfg.port}${u.pathname}${u.search}`, { method: r.request().method(), headers: { ...r.request().headers(), host: HOST }, maxRedirects: 0, timeout: 40000 }); await r.fulfill({ response: x }); } catch (e) { await r.abort().catch(() => {}); } });
    const pg = await ctx.newPage(); pg.on('pageerror', e => errs.push(String(e))); return { ctx, pg }; };
  const shot = async (pg, n) => { if (SHOTS) { fs.mkdirSync(SHOTS, { recursive: true }); await pg.screenshot({ path: path.join(SHOTS, n + '.png') }); } };
  const poke = pg => pg.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); });
  const txt = pg => pg.evaluate(() => document.body.innerText), at = (pg, re, ms) => until(async () => re.test(pg.url()), ms || 15000);
  const COPY = new RegExp('/m/c/[0-9a-f]{32}');
  // ما على الجوال من قطع النسخة (بلا الإشارة إليها) — ومجموع حجمها في السحابة
  const mine = pg => pg.evaluate(async () => (await (await caches.open('mc-v2')).keys()).map(k => k.url.split('/.q/')[1]).filter(k => k !== 'copy'));
  const pics = pg => pg.evaluate(() => { const L = [].filter.call(document.images, i => /\/(img|\.p)\//.test(i.src)); return { n: L.length, bad: L.filter(i => i.complete && i.naturalWidth < 10).map(i => i.src) }; });
  try {
    if (PART === 'all' || PART === 'new') {
      console.log('── جوالٌ جديد لم يفتح الرابط من قبل');
      let { ctx, pg } = await phone();
      const s1 = await push(), link = s1.link;
      check('رُفعت أول نسخة، والرابط الدائم صار جاهزاً', s1.did === 'up' && link === `${CLOUD}/m/#${HOST}/${TOK}`, s1);
      let d = await T('', TOK);
      check('نسخةٌ واحدة في السحابة، ولا رمز الرابط فيها', d.copies.length === 1 && d.blobs.length > 5 && !d.parts.length && d.found === false, d);
      check('ولا اسمٌ مقروء فيها', !(await T('', 'عميل النسخة')).found && !(await T('', Buffer.from('عميل النسخة').toString('base64').slice(0, 20))).found);
      await pcOn(); await pg.goto(link);
      check('الجهاز يعمل: يُفتح منه مباشرةً', await at(pg, new RegExp('^' + LIVE)), pg.url());
      const s1b = await push(); check('وصور الموديلات والفواتير تلحقها وحدها، ثم تهدأ', s1b.did === 'up' && !s1b.state.more && (await push()).did !== 'up', s1b.state);
      await pcOff(); ({ ctx, pg } = await phone());
      const t0 = Date.now(); await pg.goto(link); await at(pg, COPY);
      await until(async () => /آخر نسخة/.test(await txt(pg)));
      const sec = (Date.now() - t0) / 1000;
      check(`الجهاز مطفأ: فُتحت آخر نسخة (${sec.toFixed(1)} ث)`, COPY.test(pg.url()) && /☁ آخر نسخة · \d{4}-/.test(await txt(pg)) && /جهاز البرنامج مطفأ/.test(await txt(pg)) && !/● مباشر/.test(await txt(pg)), { u: pg.url(), t: (await txt(pg)).slice(0, 300) });
      check('ورمز الرابط لا يظهر في عنوان الموقع', !pg.url().includes(TOK)); await shot(pg, '1-home');
      const base = pg.url();
      const see = async (p) => { await pg.goto(base + p); return txt(pg); };
      check('الصناديق', /رصيد|الصناديق/.test(await see('/boxes'))); await shot(pg, '2-boxes');
      check('كشف العميل بحركاته', /قيد 50|50\.00/.test(await see('/stmt?acc=' + cfg.acc + '&per=all')) && /عميل النسخة/.test(await txt(pg)), (await txt(pg)).slice(0, 400)); await shot(pg, '3-statement');
      check('الدليل: بلا صورٍ معطوبة', /OF1/.test(await see('?tab=guide')) && await pg.evaluate(() => [].every.call(document.images, i => !i.complete || i.naturalWidth > 0))); await shot(pg, '4-guide');
      check('والصور تظهر فيه', await until(async () => { const x = await pics(pg); return x.n > 0 && !x.bad.length; }), await pics(pg));
      { // النقر على صورة: تكبر فوق الصفحة نفسها، والرجوع يعيد إليها
        const u0 = pg.url(), sel = 'a[href*="/img/OF2"]'; await pg.locator(sel).first().click(); await nap(700);
        const big = await pg.evaluate(() => { const i = document.querySelector('#mwbig img'); return i && { w: i.naturalWidth, h: i.getBoundingClientRect().width, vw: innerWidth }; });
        check('والنقر على الصورة يكبّرها في مكانها', big && big.w > 600 && big.h > big.vw * 0.7 && pg.url() === u0, { big, u: pg.url() }); await shot(pg, '4b-photo');
        await pg.goBack(); await nap(300); check('وزرّ الرجوع يغلقها ويبقى في الصفحة نفسها', pg.url() === u0 && !(await pg.locator('#mwbig').count()) && /OF1/.test(await txt(pg)), pg.url());
        await pg.locator(sel).first().click(); await pg.locator('#mwbig button').click(); await nap(300); check('وكذلك زرّ الإغلاق', pg.url() === u0 && !(await pg.locator('#mwbig').count()), pg.url());
        const img = await pg.locator(sel).first().getAttribute('href'); const r = await pg.goto(new URL(img, u0).href);
        check('وفتح الصورة بعنوانها يعرضها هي لا الرئيسية', /^image\//.test(r.headers()['content-type'] || ''), r.headers()); }
      { // المستندات بصورها، وكل لوحة
        const idx = await pg.evaluate(async b => { const c = await caches.open('mc-v2'); return (await c.keys()).length; }, base); void idx;
        const st = base + '/stmt?acc=' + cfg.acc + '&per=all'; await pg.goto(st);
        const docs = [...new Set(await pg.evaluate(() => [].map.call(document.querySelectorAll('a[href*="/doc/"]'), a => a.href)))]; const miss = []; let withPic = 0;
        for (const h of docs.slice(0, 12)) { await pg.goto(h); const x = await until(async () => { const y = await pics(pg); return !y.bad.length && y; }, 5000) || await pics(pg); if (x.n) withPic++; if (x.bad.length || /ليست في النسخة|لا يوجد اتصال/.test(await txt(pg))) miss.push([decodeURIComponent(h.slice(base.length)), x]); }
        check(`والمستندات من كشف العميل (${docs.length}) تُفتح بصورها (${withPic} فيها صور)`, docs.length > 5 && withPic > 2 && !miss.length, { miss, docs: docs.length });
        await pg.goto(docs.find(h => /invoice_models/.test(h))); await shot(pg, '4c-invoice'); }
      const side = await pg.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      check('ولا سحب جانبي', side <= 0, side);
      // 5.12.142: قسما «تحليل المبيعات» — البحث بالاسم واختيار الجهة والجهاز مطفأ
      for (const [p, q, name, weight, sec] of [['/analytics', 'عميل النس', 'عميل النسخة', 'إجمالي المبيعات', 'المبيعات'], ['/analytics/buy', 'مورد', 'مورد النسخة', '7.25', 'المشتريات']]) {
        await see(p); const on = await pg.locator('.anseg a.on').innerText(); await pg.locator('#ancust').pressSequentially(q);
        const it = pg.locator('.ac.cust').getByText(name).last(); const seen = await until(() => it.isVisible(), 6000); if (seen) await it.click();
        const got = await until(async () => { const x = await txt(pg); return x.includes(weight) && x.includes('إجمالي') && (await pg.locator('.ancol').count()) === 4; }, 6000);
        check(`تحليل المبيعات — قسم «${sec}»: اختيار «${name}» يفتح لوحاته الأربع`, on.trim() === sec && seen && got, { on, seen, u: pg.url(), t: (await txt(pg)).slice(0, 300) });
        await shot(pg, sec === 'المبيعات' ? '4d-an' : '4e-an-buy'); }
      const links = await pg.evaluate(() => [].map.call(document.querySelectorAll('a[href]'), a => a.href)); let dead = [];
      await pg.goto(base); const nav = await pg.evaluate(() => [...new Set([].map.call(document.querySelectorAll('a[href]'), a => a.href))].filter(h => h.startsWith(location.origin) && !/logout/.test(h)));
      for (const h of nav) { await pg.goto(h); if (!/آخر نسخة|نسخةٌ للعرض|للعرض|الجوال/.test(await txt(pg))) dead.push(h); }
      check(`كل روابط الرئيسية (${nav.length}) تفتح صفحةً`, nav.length > 5 && !dead.length, dead);
      check('التسجيل: رسالةٌ واضحة لا خطأ', /يحتاجان جهاز البرنامج/.test(await see('/ops/receipt'))); await shot(pg, '5-ops');
      await see('/stmt'); const f = await pg.evaluate(async () => (await fetch(document.documentElement.dataset.base + '/api/acc?q=' + encodeURIComponent('عميل النس'))).json());
      check('والبحث عن الأسماء يعمل', f.length && /عميل النسخة/.test(f[0].label), f);
      const po = await pg.evaluate(async () => (await fetch(document.documentElement.dataset.base + '/api/post/receipt', { method: 'POST', body: '{}' })).json());
      check('والإرسال يُرفض بلطف', po.ok === false && /للعرض/.test(po.error));
      check('ولا يسأل الصفحةُ جهازاً (لا ‎/ver)', await pg.evaluate(() => !performance.getEntriesByType('resource').some(r => /\/ver|imgver/.test(r.name))));
      { // 5.12.140: رابطٌ آخر على الجوال نفسه يُفتح مباشرةً بلا سؤال، ولا يمسّ المحفوظ
        const other = new URL(pg.url()).origin + '/m/#second.tail9.ts.net/abcdefgh12345678', ids = () => pg.evaluate(() => new Promise(ok => { const q = indexedDB.open('mc', 1); q.onsuccess = () => { const r = q.result.transaction('l').objectStore('l').getAllKeys(); r.onsuccess = () => ok(r.result.length); }; }));
        await pg.goto('about:blank'); await pg.goto(other);
        check('رابطٌ ثانٍ على الجوال نفسه: يُفتح بلا سؤال', await until(async () => await ids() === 2, 8000) && !/رابطٌ جديد على هذا الجوال/.test(await txt(pg)), await txt(pg));
        await pg.goto('about:blank'); await pg.goto(link); check('والرابط الأول يبقى يُفتح كما هو', await at(pg, COPY, 20000), await txt(pg)); }
      await ctx.close();

    }
    if (PART === 'all' || PART === 'swap') {
      console.log('── تغيّرت الدفاتر: الجديدة تحلّ محل القديمة');
      if (pc) await kill(pc.p); pc = null; let d; const { ctx, pg } = await phone(); pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /);
      const s1 = await push(), link = s1.link; await push(); await T('up=0'); await pg.goto(link); await at(pg, COPY); const base = pg.url();
      await kill(pc.p); pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /);
      check('بعد إعادة تشغيل البرنامج بلا تغيير: لا يُرفع شيء', (await push()).did !== 'up' && !(await T()).log.includes('add'));
      await pg.goto(base + '/stmt?acc=' + cfg.acc + '&per=all'); await cmd('post'); const s2 = await push(); d = await T();
      check('رُفعت الجديدة وحُذفت السابقة', s2.did === 'up' && s2.state.gen !== s1.state.gen && d.copies[0].gen === s2.state.gen && d.blobs.some(b => b.h === s2.state.gen) && !d.blobs.some(b => b.h === s1.state.gen) && d.copies[0].size === d.blobs.reduce((z, b) => z + b.n, 0), { s2, c: d.copies });
      check('والنسخة المفتوحة على الجوال تجدّدت وحدها', await until(async () => { await poke(pg); return /777/.test(await txt(pg)); }, 60000), (await txt(pg)).slice(0, 300));
      check('ولا يبقى على الجوال إلا قطع النسخة الأخيرة', await until(async () => { await poke(pg); const m = await mine(pg), b = (await T()).blobs.map(x => x.h); return m.includes(s2.state.gen) && m.every(h => b.includes(h)); }, 40000), { m: (await mine(pg)).length, b: d.blobs.length });
      await cmd('post'); await T('cut=0'); const s3 = await push(); d = await T('cut=-1');
      check('انقطع الرفع في منتصفه: السابقة باقيةٌ كاملة', s3.did === '' && s3.err && d.copies[0].gen === s2.state.gen, { s3 });
      const s4 = await push(); check('ثم تُرفع في المحاولة التالية', s4.did === 'up' && (await T()).copies[0].gen === s4.state.gen, s4);

      console.log('── بلا إنترنت · عاد الجهاز');
      await T('net=off'); await pg.goto(base + '/boxes'); check('انقطع إنترنت الجوال: النسخة التي عليه تبقى تُفتح', /آخر نسخة/.test(await txt(pg))); await T('net=on');
      await pg.goto(base + '/boxes'); await T('up=1&pc=' + cfg.port);
      check('عاد جهاز البرنامج: ينتقل وحده إلى الصفحة نفسها منه', await until(async () => { if (pg.url().startsWith(LIVE + '/boxes')) return 1; await poke(pg); }, 60000), pg.url()); await shot(pg, '6-live');
      await pg.goto(link); check('والرابط الدائم بعدها مباشرةً يفتح الجهاز ثانيةً', await at(pg, new RegExp('^' + LIVE)), pg.url());

      console.log('── الجهاز يعمل وشبكة هذا الجوال لا تصل إليه (أو عنوانه لم ينتشر بعد)');
      reach = false; await pg.goto('about:blank'); const tn = Date.now(); await pg.goto(link);
      check('تُفتح النسخة لا صفحةُ خطأ', await at(pg, COPY) && await until(async () => /آخر نسخة/.test(await txt(pg))), pg.url());
      console.log(`   (${((Date.now() - tn) / 1000).toFixed(1)} ث)`);
      check('وفوقها بابٌ إلى الجهاز بلا تحويلٍ من نفسه', await until(async () => { await poke(pg); return pg.isVisible('#mcup'); }, 40000) && (await nap(5000), COPY.test(pg.url())), pg.url()); await shot(pg, '6b-bar');
      reach = true; check('ثم وصل: ينتقل إليه وحده', await until(async () => { if (pg.url().startsWith(LIVE)) return 1; await poke(pg); }, 90000), pg.url());
      await T('up=0'); reach = true; await pg.goto('about:blank'); await pg.goto(link);
      check('والسحابة لا تراه والجوال يصله: يُفتح منه', await at(pg, new RegExp('^' + LIVE)), pg.url());

      console.log('── أُوقف الرابط من البرنامج');
      await cmd('link off'); const s5 = await push(); d = await T('up=0');
      check('حُذفت نسخته من السحابة', s5.did === 'del' && !d.copies.length && !d.parts.length && !d.blobs.length, { s5, d });
      await pg.goto(base + '/boxes'); await until(async () => !COPY.test(pg.url()) || !/آخر نسخة/.test(await txt(pg)), 40000);
      check('ومن الجوال كذلك', !(await mine(pg)).length, (await txt(pg)).slice(0, 200));
      check('ورسالةٌ تقول السبب', await until(async () => /جهاز البرنامج مطفأ/.test(await txt(pg)) && /ولا توجد له نسخة/.test(await txt(pg)), 20000), (await txt(pg)).slice(0, 300)); await shot(pg, '7-none');
      // جهازٌ يعمل ولا نسخة له (إصدارٌ أقدم: لا يردّ على سؤال الجوال نفسه): يُفتح منه في كل مرة
      await cmd('link on'); await T('up=1&pc=' + cfg.port); await ctx.route(`https://${HOST}/m/up`, r => r.abort());
      const old = []; for (let i = 0; i < 2; i++) { await pg.goto('about:blank'); await pg.goto(link); old.push(await at(pg, new RegExp('^' + LIVE))); }
      check('وجهازٌ يعمل بلا نسخة: يُفتح منه ولو أُعيد الفتح في الحال', old.every(Boolean), pg.url());
      await push(); await ctx.close();
    }
    if (PART === 'all' || PART === 'pin') {
      console.log('── رابطٌ عليه رمز دخول');
      if (!pc) await pcOn(); await cmd('pin 4826'); await cmd('panel'); const s = await push(); const lp = s.link; await pcOff();
      const { ctx, pg } = await phone(); await pg.goto(lp);
      check('يُطلب الرمز', await until(() => pg.isVisible('#pin'), 20000)); await shot(pg, '8-pin');
      await pg.fill('#pin', '1111'); await pg.click('#pf button');
      check('والخاطئ يُرفض', await until(async () => /الرمز غير صحيح/.test(await txt(pg)), 20000), await txt(pg));
      await pg.fill('#pin', '4826'); await pg.click('#pf button');
      check('والصحيح يفتح النسخة', await at(pg, COPY, 20000) && await until(async () => /آخر نسخة/.test(await txt(pg)))); const base = pg.url();
      await pg.goto(lp); check('ولا يُطلب ثانيةً على الجوال نفسه', await at(pg, COPY, 20000), await txt(pg));
      const inCopy = await pg.evaluate(async () => { const c = await caches.open('mc-v2'), q = location.pathname.split('/').slice(0, 4).join('/') + '/.q/', m = await (await c.match(q + 'copy')).json();
        const h = JSON.parse(await new Response((await c.match(q + m.gen)).body.pipeThrough(new DecompressionStream('deflate'))).text()); return h.u.map(x => x[0]); });
      check(`واللوحات المقفلة لا تدخل النسخة (${inCopy.length} صفحة)`, inCopy.length > 50 && !inCopy.some(u => /^\/ops|^\/codes|^\/backup|tab=(sale|new)/.test(u)), inCopy.filter(u => /ops|codes|backup/.test(u)));
      pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /); await cmd('pin 9753'); const s2 = await push(); await pcOff();
      check('تغيّر الرمز: نسخةٌ جديدة بمفتاحٍ جديد', s2.did === 'up' && s2.state.kh !== s.state.kh);
      await pg.goto(lp); check('فيُطلب الرمز الجديد', await until(() => pg.isVisible('#pin'), 20000), await txt(pg));
      await pg.fill('#pin', '9753'); await pg.click('#pf button'); check('ويفتح به', await at(pg, COPY, 20000));
      await pg.goto(base + '/logout'); check('و«خروج» يمسحها من الجوال ويطلب الرمز', await until(async () => await pg.isVisible('#pin') && !(await mine(pg)).length, 20000)); await ctx.close();
      pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /); await cmd('pin -'); await push();
    }
    if (PART === 'all' || PART === 'old') {
      console.log('── جوالٌ فتح الرابط من قبل (نسخته عليه)، ثم تغيّرت الدفاتر وهو مغلق، ثم انطفأ الجهاز');
      if (!pc) await pcOn(); await push();
      const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, deviceScaleFactor: SHOTS ? 2 : 1 }), pg = await ctx.newPage(); pg.on('pageerror', e => errs.push(String(e)));
      const st = cfg.url + '/stmt?acc=' + cfg.acc + '&per=all';
      await pg.goto(cfg.url); await until(() => pg.evaluate(async b => !!(await (await caches.open('mw-pages-v1')).match(b + '/offline/cloud')) && !!navigator.serviceWorker.controller, cfg.url), 40000);
      check('مفتاح النسخة وصل الجوال مع قائمة صفحاته', await pg.evaluate(async b => !!(await (await caches.open('mw-pages-v1')).match(b + '/offline/cloud')), cfg.url));
      await until(() => pg.evaluate(async u => !!(await (await caches.open('mw-pages-v1')).match(u)), cfg.url + '/stmt?acc=' + cfg.acc), 40000);
      await pg.goto(st); const n0 = ((await txt(pg)).match(/777/g) || []).length;
      await pg.goto('about:blank'); await until(() => new Date().getSeconds() < 3 || true, 10); await nap(61000 - (Date.now() % 60000));   // دقيقةٌ جديدة: الوقت بالدقائق
      await cmd('acc cash صندوق الليل'); await cmd('post'); const s = await push(); await pcOff();
      check('رُفعت الجديدة والرابط مغلق على الجوال', s.did === 'up', s);
      await pg.goto(st); const t0 = Date.now();
      check('تُعرض صفحةٌ فوراً', /عميل النسخة/.test(await txt(pg)));
      check('ثم آخر ما في الدفاتر من السحابة — وحدها', await until(async () => ((await txt(pg)).match(/777/g) || []).length > n0, 30000), { n0, t: (await txt(pg)).slice(0, 300) });
      console.log(`   (${((Date.now() - t0) / 1000).toFixed(1)} ث)`); await shot(pg, '9-known');
      check('بعلامة «آخر تحديث» ووقتها', /آخر تحديث · \d{4}-/.test(await txt(pg)) && !/● مباشر/.test(await txt(pg)));
      { // صور الفاتورة وتقرير العميل: لم تُفتح على هذا الجوال من قبل — من النسخة السحابية، بصورها
        const L = [...new Set(await pg.evaluate(() => [].map.call(document.querySelectorAll('a[href*="/doc/"]'), a => a.href)))].filter(h => /_models|panel_photos|customer_analytics/.test(h)); const miss = []; let n = 0;
        for (const h of L) { await pg.goto(h); const x = await until(async () => { const y = await pics(pg); return y.n && !y.bad.length && y; }, 4000) || await pics(pg); n += x.n; if (x.bad.length || /لم تُحفظ|غير متاح|مطفأ الآن/.test(await txt(pg))) miss.push([h, x, (await txt(pg)).slice(0, 90)]); }
        check(`وصور الفواتير وتقرير العميل (${L.length}) تُفتح بصورها (${n}) ولو لم تُفتح من قبل`, L.length > 2 && n > 1 && !miss.length, miss); await shot(pg, '9b-models');
        await pg.goto(cfg.url + '?tab=guide'); const u0 = pg.url(); await pg.locator('a[href*="/img/OF2"]').first().click(); await nap(700);
        check('والنقر على صورة في الدليل يكبّرها في مكانها', await pg.evaluate(() => { const i = document.querySelector('#mwbig img'); return !!i && i.naturalWidth > 300; }) && pg.url() === u0); await pg.goBack(); await nap(300);
        check('والرجوع يبقى في الدليل', pg.url() === u0 && !(await pg.locator('#mwbig').count()) && /OF1/.test(await txt(pg)), pg.url()); }
      check('والتسجيل من نسخته كما كان', await (async () => { await pg.goto(cfg.url + '/ops/receipt'); return /سند قبض|قبض/.test(await txt(pg)) && !/نسخةٌ للعرض/.test(await txt(pg)); })());
      const f = await pg.evaluate(async b => (await fetch(b + '/api/acc?q=' + encodeURIComponent('صندوق الليل'))).json(), cfg.url);
      check('وحسابٌ أُنشئ بعد آخر فتحٍ يُعثر عليه', f.length === 1, f);
      await pg.goto(st); pc = await run('python3', ['tools/offline/server.py', CFG, String(cfg.port)], env, /ready /);
      check('وعاد الجهاز: «● مباشر» وحدها', await until(async () => /● مباشر/.test(await txt(pg)), 30000)); await ctx.close();
    }
    check('بلا أي خطأ في الصفحات', !errs.length, errs.slice(0, 5));
  } finally { await browser.close().catch(() => {}); if (pc) pc.p.kill('SIGKILL'); cl.p.kill('SIGKILL'); }
  console.log(`\n${ok} ✔  ${bad} ✘`); process.exit(bad ? 1 : 0);
})().catch(e => { console.log('✘', e.stack || e); process.exit(1); });
