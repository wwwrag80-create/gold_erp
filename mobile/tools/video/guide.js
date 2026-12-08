// فيديو «شرح التطبيق» (2026-12): لقطات التطبيق الحالي بترتيب المالك —
//   node mobile/tools/video/guide.js OUT_DIR
// المقدّمة ← شريط الأونصة ← إنشاء الحسابات (النوع: عميل أو مورد · العيار) ←
// اللوحات لوحةً لوحة ← كشف الحساب ← الممتلكات ← الختام.
// تُعبّأ بياناتٌ تجريبية واقعية أولاً (حسابات · فواتير · سندات · مصروف) فلا
// تظهر شاشةٌ فارغة، وسعر الذهب ثابتٌ للتصوير. ثم يكمل tts.py و render.js و
// music.py كالمعتاد (README).
const http = require("http");
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const WEB = path.join(__dirname, "../../web");
const OUT = path.resolve(process.argv[2] || "guide-shots");
fs.mkdirSync(OUT, { recursive: true });
const TYPES = { ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
  ".css": "text/css", ".ttf": "font/ttf", ".json": "application/json", ".png": "image/png",
  ".svg": "image/svg+xml", ".webmanifest": "application/json" };

function serve() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      let p = decodeURIComponent(req.url.split("?")[0]);
      if (p === "/") p = "/index.html";
      const f = path.join(WEB, p);
      if (!f.startsWith(WEB) || !fs.existsSync(f) || fs.statSync(f).isDirectory()) { res.writeHead(404); res.end(); return; }
      res.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "application/octet-stream" });
      fs.createReadStream(f).pipe(res);
    });
    srv.listen(0, "127.0.0.1", () => resolve(srv));
  });
}

const day = (n) => { const d = new Date(); d.setDate(d.getDate() - n); return d.toISOString().slice(0, 10); };

(async () => {
  const srv = await serve();
  const url = `http://127.0.0.1:${srv.address().port}/`;
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 393, height: 851 }, deviceScaleFactor: 2,
    hasTouch: true, isMobile: true, locale: "ar" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => console.log("pageerror:", e.message));
  // لا إعلانات راعٍ، وسعرٌ ثابت للأونصة (بلا إنترنت)
  await page.route("https://raw.githubusercontent.com/**", (r) => r.fulfill({ status: 404, body: "" }));
  await page.route("https://api.gold-api.com/**", (r) => r.fulfill({ status: 200, contentType: "application/json",
    body: JSON.stringify({ price: 2654.3 }) }));
  await page.route(/metalpriceapi|goldprice\.org/, (r) => r.fulfill({ status: 404, body: "" }));
  // التطبيق المثبَّت: بلا بطاقات نسخة الويب ولا شاشة الترحيب
  await page.addInitScript(() => {
    try { localStorage.setItem("welcomed", "1"); } catch (e) { /* */ }
    document.addEventListener("DOMContentLoaded", () => {
      const st = document.createElement("style");
      st.textContent = ".install-card, #view > .note-bar.info.tap, .web-bk, .note-bar.warn.tap { display: none !important; }";
      document.head.appendChild(st);
    });
  });

  const wait = (ms) => page.waitForTimeout(ms);
  await page.goto(url);
  await page.waitForSelector("#tabs");

  // ══ البيانات التجريبية ══
  await page.evaluate(async (d) => {
    const D = window.Domain, S = window.Store;
    const st = D.newState();
    Object.assign(st.settings, window.App.state.settings || {}, { name: "مجوهرات النخبة" });
    const c1 = D.saveShop(st, { type: "shop", name: "محل الأمانة للذهب", phone: "0551234567", karat: 21, agreedWage18: 18 });
    const c2 = D.saveShop(st, { type: "shop", name: "مجوهرات الفجر", karat: 18 });
    const f1 = D.saveShop(st, { type: "factory", name: "الريان للذهب", karat: 21 });
    D.saveOpenHold(st, { date: d[0], gold: { 21: 120, 18: 35 }, cash: 4000, sets: [{ name: "طقم الورد", karat: 21, weight: 38.5 }] });
    const L = (o) => D.buildLine(o);
    D.saveInvoice(st, { kind: "purchase", shopId: f1.id, date: d[1], lines: [
      L({ wo: "طقم الياسمين", reg: 42.35, karat: 21, wages: 850 }), L({ reg: 60, karat: 21, wages: 1200 })] });
    D.saveInvoice(st, { kind: "sale", shopId: c1.id, date: d[2], lines: [
      L({ reg: 25.6, karat: 21, wages: 640 }), L({ reg: 18.2, karat: 21, wages: 455 })] });
    D.saveInvoice(st, { kind: "sale", shopId: c2.id, date: d[2], lines: [L({ reg: 30, karat: 18, wages: 540 })] });
    D.saveInvoice(st, { kind: "sale_return", shopId: c1.id, date: d[3], lines: [L({ reg: 5.1, karat: 21, wages: 128 })] });
    D.saveVoucher(st, { kind: "receipt", shopId: c1.id, date: d[4], rows: [{ kind: "gold", weight: 20, karat: 21 }, { kind: "cash", amount: 600 }] });
    D.saveVoucher(st, { kind: "payment", shopId: f1.id, date: d[4], rows: [{ kind: "gold", weight: 50, karat: 21 }, { kind: "cash", amount: 1000 }] });
    D.saveInvoice(st, { kind: "sale", shopId: c1.id, date: d[5], lines: [L({ reg: 12.4, karat: 21, wages: 310 })] });
    D.saveExpense(st, { name: "كهرباء", amount: 150, date: d[5] });
    await S.replaceAll(st);
  }, [day(12), day(9), day(7), day(5), day(3), day(0)]);
  await page.reload();
  await page.waitForSelector("#tabs");
  await wait(900);

  const shots = [];
  let chapter = null;
  const chap = (title, desc, say) => {
    chapter = shots.filter((s) => s.type === "chapter").length + 1;
    shots.push({ type: "chapter", n: chapter, title, desc, say });
  };
  // لقطةٌ بما يُشرح فيها: `target` يُبرَز (ويُلمس إن كان `press`)، و`say` نصّ الصوت مشكولاً
  async function snap(id, title, say, target, opts) {
    const o = opts || {};
    await page.evaluate(() => { const t = document.getElementById("toast"); if (t) t.style.display = "none"; });
    if (o.blur !== false) await page.evaluate(() => document.activeElement && document.activeElement.blur && document.activeElement.blur());
    let box = null;
    if (target) {
      await target.scrollIntoViewIfNeeded();
      for (const more of o.union || []) await more.scrollIntoViewIfNeeded();
      if (o.top) await target.evaluate((el) => window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 66));
      await wait(250);
      box = await target.boundingBox();
      for (const more of o.union || []) {
        const b = await more.boundingBox();
        if (!b || !box) continue;
        const x = Math.min(box.x, b.x), y = Math.min(box.y, b.y);
        box = { x, y, width: Math.max(box.x + box.width, b.x + b.width) - x, height: Math.max(box.y + box.height, b.y + b.height) - y };
      }
    }
    await wait(o.settle || 350);
    const file = `${String(shots.length + 1).padStart(2, "0")}_${id}.png`;
    await page.screenshot({ path: path.join(OUT, file) });
    shots.push({ type: "shot", id, file, title, say, tap: box, press: !!(target && o.press), chapter,
      focus: o.zoom === false ? null : o.focus || (box ? { x: box.x + box.width / 2, y: box.y + box.height / 2, s: o.s || 1.4 } : null) });
    if (target && o.press) { await target.click(); await wait(o.after || 600); }
    console.log("  ✔", file);
  }
  const tile = (t) => page.locator(".op-tile", { hasText: t }).first();
  const wide = (t) => page.locator(".wide-tile", { hasText: t }).first();
  const tab = (t) => page.locator(`#tabs button[data-tab=${t}]`);
  const label = (t) => page.locator("label.f", { hasText: t }).first();
  const field = (t) => label(t).locator("input,select").first();
  const footerBtn = (t) => page.locator(".footer-bar .btn", { hasText: t }).first();
  const sheetItem = (t) => page.locator(".sheet .list-item", { hasText: t }).first();
  const homeNow = async () => { await page.goto(url + "#/home"); await wait(700); };

  const meta = {
    intro: "أَهْلًا بِكَ فِي تَطْبِيقِ «أُورْ» لِحِسَابَاتِ الذَّهَبِ. فِي دَقَائِقَ قَلِيلَةٍ، نَشْرَحُ لَكَ أَهَمَّ مَا فِيهِ.",
    introSub: "حسابات الذهب",
    introChip: "شرحٌ سريع وواضح",
    outro: "هَذَا كُلُّ مَا تَحْتَاجُهُ لِتَبْدَأَ. حِسَابَاتُكَ كُلُّهَا فِي جَوَّالِكَ: وَاضِحَةٌ، وَمَحْفُوظَةٌ.",
    outroTitle: "ابدأ الآن",
    outroLines: ["أضف حساباتك: عميل أو مورد — ولكلٍّ عياره",
      "سجّل من اللوحات: بيع · مرتجع · مشتريات · تحصيل · سداد",
      "راجع كشف الحساب وممتلكاتك في أي وقت"],
  };

  // ══ 1. شريط الأونصة ══
  chap("شريط الأونصة", "سعر الذهب لحظةً بلحظة", "أَوَّلًا: شَرِيطُ الْأُونْصَةِ.");
  await homeNow();
  await snap("gp_strip", "سعر الأونصة وجرام كل عيار",
    "فِي أَعْلَى الشَّاشَةِ الرَّئِيسِيَّةِ شَرِيطُ سِعْرِ الذَّهَبِ: سِعْرُ الْأُونْصَةِ بِالدُّولَارِ، وَسِعْرُ الْجِرَامِ لِكُلِّ عِيَارٍ بِالرِّيَالِ.",
    page.locator("#gp-strip"), { s: 1.7 });
  await snap("gp_live", "يتحدّث وحده كل خمس ثوانٍ",
    "يَتَحَدَّثُ وَحْدَهُ كُلَّ خَمْسِ ثَوَانٍ مَا دُمْتَ مُتَّصِلًا، وَبِلَمْسَةٍ عَلَيْهِ تَرَى التَّفَاصِيلَ.",
    page.locator("#gp-strip .gp-cell.oz"), { press: true, s: 1.9, after: 900 });
  await snap("gp_sheet", "تفاصيل السعر",
    "وَهَذِهِ تَفَاصِيلُ السِّعْرِ لِكُلِّ عِيَارٍ، وَوَقْتُ آخِرِ تَحْدِيثٍ.", page.locator(".sheet"), { s: 1.15 });
  await page.keyboard.press("Escape").catch(() => {});
  await page.goBack().catch(() => {});

  // ══ 2. إنشاء الحسابات ══
  chap("إنشاء الحسابات", "عميل أو مورد — ولكل حسابٍ عياره", "ثَانِيًا: إِنْشَاءُ الْحِسَابَاتِ.");
  await homeNow();
  await snap("tab_accounts", "«الحسابات» في الأسفل",
    "لِإِضَافَةِ حِسَابٍ جَدِيدٍ، اُنْقُرْ عَلَى «الْحِسَابَاتِ» فِي أَسْفَلِ الشَّاشَةِ،", tab("customers"), { press: true, after: 800 });
  await snap("add_btn", "ثم «+ عميل»",
    "ثُمَّ عَلَى زِرِّ «زَائِدْ» فِي الْأَعْلَى.", page.locator("#bar .icon-btn", { hasText: "عميل" }), { press: true, after: 800 });
  await snap("acc_type", "نوع الحساب: عميل أو مورد",
    "اِخْتَرْ نَوْعَ الْحِسَابِ: «عَمِيلٌ» تَبِيعُ لَهُ، أَوْ «مُورِدٌ» تَشْتَرِي مِنْهُ الْبِضَاعَةَ.", label("نوع الجهة"), { s: 1.5 });
  await field("اسم العميل").fill("محل اللؤلؤ");
  await field("الجوال").fill("0509876543");
  await snap("acc_name", "اسمه وجواله",
    "وَاكْتُبِ اسْمَهُ وَجَوَّالَهُ،", field("اسم العميل"), { union: [field("الجوال")], s: 1.4 });
  await field("عيار الحساب").selectOption("21");
  await snap("acc_karat", "عيار الحساب",
    "ثُمَّ اخْتَرْ عِيَارَ الْحِسَابِ؛ بِهِ يَظْهَرُ رَصِيدُهُ، وَكَشْفُهُ، وَأَسْطُرُ فَوَاتِيرِهِ.", label("عيار الحساب"), { s: 1.5 });
  await snap("acc_save", "ثم «حفظ»", "ثُمَّ اُنْقُرْ «حِفْظ».", footerBtn("حفظ"), { press: true, after: 900 });
  await page.goto(url + "#/customers");
  await wait(800);
  await snap("acc_list", "حساباتك بأرصدتها",
    "فَتَظْهَرُ حِسَابَاتُكَ بِأَرْصِدَتِهَا: الْعُمَلَاءُ هُنَا، وَالْمُورِدُونَ فِي قِسْمِهِمْ.",
    page.locator("#view .seg").first(), { s: 1.2, focus: { x: 196, y: 330, s: 1.15 } });

  // ══ 3. اللوحات ══
  chap("اللوحات", "لكل عمليةٍ لوحتها", "ثَالِثًا: لَوْحَاتُ الشَّاشَةِ الرَّئِيسِيَّةِ.");
  await homeNow();
  await snap("tiles", "لكل عمليةٍ لوحة",
    "فِي الشَّاشَةِ الرَّئِيسِيَّةِ لَوْحَاتٌ، لِكُلِّ عَمَلِيَّةٍ لَوْحَتُهَا، وَتَصْلُحُ لِأَيِّ حِسَابٍ.",
    page.locator(".op-grid"), { s: 1.05, top: true });
  const TILES = [
    ["t_sale", "بيع إلى العميل", "«بيع إلى العميل»", "«بَيْعٌ إِلَى الْعَمِيلِ»: مَا تَبِيعُهُ لَهُ، ذَهَبًا بِوَزْنِهِ وَأُجُورِهِ."],
    ["t_ret", "مرتجع من العميل", "«مرتجع من العميل»", "وَ«مُرْتَجَعٌ مِنَ الْعَمِيلِ»: مَا يُرْجِعُهُ لَكَ، فَيَعُودُ إِلَى يَدِكَ."],
    ["t_pur", "مشتريات بضاعة", "«مشتريات بضاعة من الموردين»", "وَ«مُشْتَرَيَاتُ بِضَاعَةٍ مِنَ الْمُورِدِينَ»: الْبِضَاعَةُ الَّتِي تَسْتَلِمُهَا، فَتَدْخُلُ يَدَكَ."],
    ["t_pret", "مرتجع بضاعة", "«مرتجع بضاعة إلى الموردين»", "وَ«مُرْتَجَعُ بِضَاعَةٍ إِلَى الْمُورِدِينَ»: مَا تُعِيدُهُ لِلْمُورِدِ، فَيَخْرُجُ مِنْ يَدِكَ."],
    ["t_rec", "تحصيل", "«تحصيل (قبض)»", "وَ«التَّحْصِيلُ»: مَا تَقْبِضُهُ مِنَ الْعُمَلَاءِ أَوِ الْمُورِدِينَ، ذَهَبًا بِعِيَارِهِ أَوْ نَقْدًا."],
    ["t_pay", "سداد", "«سداد (دفع)»", "وَ«السَّدَادُ»: مَا تَدْفَعُهُ لَهُمْ، ذَهَبًا أَوْ نَقْدًا."],
  ];
  for (const [id, t, title, say] of TILES) await snap(id, title, say, tile(t), { s: 1.45 });
  await snap("t_exp", "«المصروفات النقدية»",
    "وَ«الْمَصْرُوفَاتُ النَّقْدِيَّةُ»: اِخْتَرِ الْمَصْرُوفَ، وَاكْتُبْ مَبْلَغَهُ، فَيُحْفَظُ فَوْرًا.",
    page.locator(".op-tile.wide.exp"), { s: 1.35 });
  // مثالٌ واحد من الداخل: كل لوحةٍ تفتح شاشتها
  await snap("t_open", "كل لوحةٍ تفتح شاشتها",
    "وَكُلُّ لَوْحَةٍ تَفْتَحُ شَاشَتَهَا؛ مِثْلَ الْبَيْعِ:", tile("بيع إلى العميل"), { press: true, s: 1.45, after: 900 });
  if (await page.locator(".sheet").count()) {
    await snap("inv_pick", "اختر الحساب",
      "اِخْتَرِ الْحِسَابَ،", sheetItem("محل الأمانة للذهب"), { press: true, s: 1.3, after: 900 });
  }
  await field("الوزن (جم)").fill("15.5").catch(() => {});
  await field("الأجور").fill("390").catch(() => {});
  await snap("inv_form", "الوزن والأجور، ثم «حفظ الفاتورة»",
    "ثُمَّ اكْتُبِ الْوَزْنَ وَالْأُجُورَ، وَاحْفَظِ الْفَاتُورَةَ.", label("الوزن (جم)"),
    { union: [label("الأجور")], s: 1.35 });
  await page.goto(url + "#/home");
  await wait(800);
  // الأسطر العريضة تحت اللوحات
  await snap("wides", "وتحت اللوحات",
    "وَتَحْتَ اللَّوْحَاتِ: كَشْفُ الْمَصْرُوفَاتِ، وَالْبَحْثُ عَنْ طَقْمٍ، وَالْأَطْقُمُ الَّتِي مَعَكَ، وَعَمَلِيَّاتُ الْيَوْمِ.",
    wide("كشف المصروفات"), { union: [wide("عمليات اليوم")], top: true, s: 1.05 });

  // ══ 4. كشف الحساب ══
  chap("كشف الحساب", "كل حركة الحساب ورصيده", "رَابِعًا: كَشْفُ الْحِسَابِ.");
  await homeNow();
  await snap("st_tile", "«كشف حساب»",
    "اُنْقُرْ «كَشْفُ حِسَابٍ» فِي الرَّئِيسِيَّةِ،", wide("كشف حساب"), { press: true, after: 800, top: true });
  await page.waitForSelector(".sheet");
  await snap("st_pick", "اختر العميل أو المورد",
    "ثُمَّ اخْتَرِ الْعَمِيلَ أَوِ الْمُورِدَ.", sheetItem("محل الأمانة للذهب"), { press: true, after: 1000, s: 1.3 });
  await page.waitForURL(/#\/statement\//);
  await wait(700);
  await snap("st_bal", "الرصيد: «عليه» و«له»",
    "فِي أَعْلَاهُ الرَّصِيدُ: «عَلَيْهِ» مَا عَلَى الْعَمِيلِ لَكَ، وَ«لَهُ» مَا لَهُ عِنْدَكَ.", page.locator(".st-bal"), { s: 1.5 });
  await snap("st_table", "كل عمليةٍ ورصيدها بعدها",
    "وَفِي الْجَدْوَلِ كُلُّ عَمَلِيَّةٍ بِتَارِيخِهَا، وَالرَّصِيدُ بَعْدَهَا: الذَّهَبُ، وَتَحْتَهُ النَّقْدُ.",
    page.locator(".st-table"), { s: 1.3 });
  await snap("st_total", "الإجمالي: كم عليه · كم له · الباقي",
    "وَفِي آخِرِهِ الْإِجْمَالِيُّ: كَمْ عَلَيْهِ، وَكَمْ لَهُ، وَكَمِ الْبَاقِي.", page.locator(".st-table tr.tot"), { s: 1.5 });
  await snap("st_filter", "فرز: المبيعات · المرتجعات · التحصيل",
    "وَتَفْرِزُهُ إِنْ شِئْتَ: الْمَبِيعَاتُ وَحْدَهَا، أَوِ الْمُرْتَجَعَاتُ، أَوِ التَّحْصِيلُ.", page.locator(".st-kinds"), { s: 1.4 });
  await snap("st_share", "أرسله صورةً عبر واتساب",
    "وَتُرْسِلُهُ لِلْعَمِيلِ صُورَةً عَبْرَ وَاتْسَابْ بِلَمْسَةٍ وَاحِدَةٍ.",
    page.locator("#bar .icon-btn[aria-label='مشاركة صورة']"), { s: 1.6 });

  // ══ 5. الممتلكات ══
  chap("الممتلكات", "ما معك · ما لك · ما عليك", "وَأَخِيرًا: الْمُمْتَلَكَاتُ.");
  await homeNow();
  await snap("h_tab", "«الممتلكات» في الأسفل",
    "اُنْقُرْ «الْمُمْتَلَكَاتِ» فِي أَسْفَلِ الشَّاشَةِ.", tab("holdings"), { press: true, after: 900 });
  await snap("h_debt", "لكل عيار: معي · لي · عليّ",
    "لِكُلِّ عِيَارٍ: مَا مَعَكَ، وَمَا لَكَ عِنْدَ الْعُمَلَاءِ، وَمَا عَلَيْكَ لِلْمُورِدِينَ — وَتَحْتَهَا النَّقْدُ.",
    page.locator(".debt-card"), { top: true, s: 1.1 });
  await snap("h_boxes", "«معي الآن»",
    "وَ«مَعِي الْآنَ»: ذَهَبُكَ فِي صُنْدُوقٍ لِكُلِّ عِيَارٍ، وَنَقْدُكَ.", page.locator(".boxes"), { top: true, s: 1.1 });
  await snap("h_acc", "«حساباتي»",
    "وَ«حِسَابَاتِي»: مَا لَكَ عِنْدَ الْعُمَلَاءِ، وَمَا عَلَيْكَ لِلْمُورِدِينَ؛ وَبِلَمْسَةٍ تَرَى كُلَّ حِسَابٍ بِعِيَارِهِ.",
    page.locator(".wide-tile.cus"), { union: [page.locator(".wide-tile.fac")], top: true, s: 1.15 });
  await snap("h_open", "ابدأ بما معك الآن",
    "وَفِي أَوَّلِ اسْتِخْدَامٍ، سَجِّلْ مَا مَعَكَ الْآنَ مَرَّةً وَاحِدَةً: ذَهَبًا بِعِيَارِهِ، وَنَقْدًا، وَأَطْقُمًا.",
    page.locator("#view .quick button", { hasText: "الرصيد الافتتاحي" }).first(), { s: 1.5 });

  fs.writeFileSync(path.join(OUT, "manifest.json"), JSON.stringify({ viewport: { w: 393, h: 851, dpr: 2 }, meta, shots }, null, 1));
  console.log(`✔ ${shots.filter((s) => s.type === "shot").length} لقطة في ${OUT}`);
  await browser.close();
  srv.close();
})().catch((e) => { console.error(e); process.exit(1); });
