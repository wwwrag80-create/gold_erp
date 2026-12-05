// شريط تمرير أقسام رابط المدير على الجوال (5.12.7):
//   python3 tools/check_nav_bar.py   (يبني الصفحة ثم يشغّل هذا)
// يظهر حين تزيد الأقسام عن عرض الشاشة · سحب المقبض ينقل الأقسام ·
// النقر على طرفه يرجع للبداية · سحب الأقسام بالإصبع يحرّك المقبض.
const { chromium, devices } = require('playwright');
(async () => {
  const dir = process.argv[2];
  const b = await chromium.launch();
  const ctx = await b.newContext({ ...devices['Pixel 7'] });
  const p = await ctx.newPage();
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.route('**/*', r => r.request().url().startsWith('file:') ? r.continue() : r.abort());
  await p.goto('file://' + dir + '/page.html');
  await p.waitForTimeout(300);
  let ok = 0, bad = 0;
  const check = (name, cond, info) => { cond ? ok++ : bad++;
    console.log((cond ? '  ✔ ' : '  ✘ ') + name + (cond ? '' : '  [' + JSON.stringify(info) + ']')); };
  const st = () => p.evaluate(() => { const n = document.querySelector('.mnav'), bar = document.querySelector('.mnavbar'), th = bar.querySelector('i');
    const r = th.getBoundingClientRect(), t = bar.querySelector('b').getBoundingClientRect();
    return { sl: n.scrollLeft, max: n.scrollWidth - n.clientWidth, hidden: bar.hidden, h: Math.round(bar.getBoundingClientRect().height),
      thumbW: Math.round(r.width), off: Math.round(t.right - r.right), track: Math.round(t.width) }; });
  const s0 = await st();
  check('الشريط ظاهر تحت الأقسام على الجوال، ومقبضه عند البداية',
        !s0.hidden && s0.max > 0 && s0.off === 0 && s0.thumbW < s0.track && s0.h <= 24, s0);
  const th = await p.$('.mnavbar i'); const bb = await th.boundingBox();
  await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2); await p.mouse.down();
  await p.mouse.move(bb.x - 500, bb.y + bb.height / 2, { steps: 8 }); await p.mouse.up();
  await p.waitForTimeout(150);
  const s1 = await st();
  check('سحب المقبض يُظهر آخر الأقسام', Math.abs(s1.sl) >= s1.max - 1
        && s1.off >= s1.track - s1.thumbW - 1, s1);
  const tb = await (await p.$('.mnavbar b')).boundingBox();
  await p.mouse.click(tb.x + tb.width - 2, tb.y + 2); await p.waitForTimeout(150);
  const s2 = await st();
  check('النقر على طرف الشريط يرجع لأولها', s2.sl === 0 && s2.off === 0, s2);
  await p.evaluate(() => { const n = document.querySelector('.mnav'); n.scrollLeft = -(n.scrollWidth - n.clientWidth) / 2; });
  await p.waitForTimeout(150);
  const s3 = await st();
  check('وسحب الأقسام بالإصبع يحرّك المقبض معها',
        Math.abs(s3.off - (s3.track - s3.thumbW) / 2) <= 2, s3);
  await p.setViewportSize({ width: 3000, height: 900 });
  await p.evaluate(() => { document.querySelector('.mnav').style.maxWidth = 'none'; dispatchEvent(new Event('resize')); });
  await p.waitForTimeout(200);
  const s4 = await st();
  check('شاشةٌ تتسع الأقسام كلها: لا شريط', s4.hidden === true, s4);
  check('بلا أخطاء في الصفحة', errs.length === 0, errs);
  console.log(`\nالنتيجة: ${ok} ✔   ${bad} ✘`);
  await b.close();
  process.exit(bad ? 1 : 0);
})();
