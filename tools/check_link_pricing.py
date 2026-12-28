# -*- coding: utf-8 -*-
"""5.12.119: طريقتا التسعير في رابط المدير = البرنامج — «حرة» و«تلقائية».

    python3 tools/check_link_pricing.py

المبيعات والمشتريات الضريبية من متصفّحٍ حقيقي بعرض جوال: يُكتب في الصفحة ما
يُكتب في شاشة البرنامج حرفاً حرفاً (الإجمالي · سعر الجرام · العيار · الوزن أو
الأجر أو المبلغ شاملاً)، ثم يُقارَن ما ظهر في الخانات والبطاقات، وما رُحّل:
الأوزان والأسعار والأجور والضريبة والإجمالي وأسطر القيد — بين الاثنين. يدوياً ومن
الخزنة وإليها، ومع 0010 (فاتورتان)، وبأعدادٍ عشوائية. وبلا متصفّح يبقى فحص الترحيل.
"""
import datetime
import json
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import threading

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="linkprice_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import set_purchases as sp, tax_free, tax_invoices as tx  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import manager_web as mweb, models_web as mw, tax_web  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
rnd = random.Random(119)
with db() as c:
    def ent(n, k, v):
        x = add_entity(c, n, k, username="t", vat_number=v)
        return x if isinstance(x, int) else x["id"]
    CUS = ent("شركة الريان", "customer", "300000000000003")
    SUP = ent("مورد الذهب", "supplier", "311111111111113")
    # طقمان متطابقان لكل رقم: واحدٌ يُباع من الرابط وواحدٌ من البرنامج
    SETS = {f"{i:03d}": (round(rnd.uniform(4, 60), 3), rnd.choice((8, 12.5, 21.37))) for i in range(12)}
    dest = [a for a in sp.dest_accounts(c) if a["code"] == "1200"][0]["id"]
    sp.create_purchase(c, SUP, D, "S-0", [
        {"wo_no": p + n, "model_no": "", "pieces": 1, "registered": w, "standing": w, "karat": 18, "wage": g,
         "piece_price": 0, "gold_price": 0} for p in "LP" for n, (w, g) in SETS.items()]
        + [{"wo_no": "0010", "model_no": "", "pieces": 1, "registered": 900, "standing": 900, "karat": 18,
            "wage": 5, "piece_price": 0, "gold_price": 0}],
        "t", "wage", 0, 0, "", dest_account_id=dest, mode="vault")
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
    mweb.set_ops_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
    STOCK = c.execute("SELECT id FROM accounts WHERE code='1230'").fetchone()[0]


def lines_of(kind, n, style):
    """أسطرٌ عشوائية: `w` وزن · `r` أجر/جم · `n` المبلغ شاملاً (حرة)."""
    out = []
    for j in range(n):
        by = style if j == n - 1 else "w"
        out.append({"no": f"A{j}", "k": rnd.choice((18, 21, 22, 24)), "by": by})
    return out


def scenario(head, mode, src="free", style="w", n=None, total=None, gp=None):
    n = n or rnd.randint(1, 3)
    s = {"head": head, "mode": mode, "src": src, "disc": 0, "gk": rnd.choice((18, 21, 24)),
         "gp": gp or round(rnd.uniform(220, 420), 2), "total": total or round(rnd.uniform(4000, 400000), 2)}
    g18 = s["gp"] * 18 / s["gk"]
    room = s["total"] / 1.15 / (g18 + rnd.uniform(5, 60))
    s["lines"] = lines_of(head, n, style)
    for li in s["lines"]:
        w = round(room / n * rnd.uniform(.5, .95) * 18 / li["k"], 2)
        li["w"] = f"{w:.2f}"
        li["v"] = {"w": f"{w:.2f}", "r": f"{rnd.uniform(4, 60):.2f}", "n": f"{rnd.uniform(50, 9000):.2f}"}[li["by"]]
        if mode == "wage" and li["by"] != "n":       # حرة: الوزن والأجر معاً
            li["by"], li["v"] = "wr", f"{rnd.uniform(4, 60):.2f}"
    if mode == "wage" and rnd.random() < .5:
        s["disc"] = round(rnd.uniform(1, 9), 2)
    return s


ALL = []
for head in ("taxs", "taxp"):
    ALL += [dict(scenario(head, "auto", n=2, total=10450, gp=250), gk=18, name="10,450 بسعر 250"),
            dict(scenario(head, "auto", style="r", n=1, total=11500, gp=238), gk=18, name="الأجر 12 ← الوزن 40"),
            dict(scenario(head, "auto", n=1, total=1000, gp=100), gk=18, name="1000 لا يُبلغ بالهللة")]
    for s_, ln in zip(ALL[-3:], ([("18", "w", "10"), ("18", "w", "20")], [("18", "r", "12")], [("18", "w", "5")])):
        s_["lines"] = [{"no": f"X{i}", "k": int(k), "by": b, "v": v, "w": v} for i, (k, b, v) in enumerate(ln)]
    for i in range(7):
        ALL.append(scenario(head, "auto", style="wr"[i % 2]))
    for i in range(6):
        ALL.append(scenario(head, "wage", style="wn"[i % 2]))
s_ = dict(scenario("taxp", "auto", src="vault", style="r", n=2), name="إلى الخزنة")
for li in s_["lines"]:
    li["no"] = "@V" + li["no"]                       # رقمٌ جديد لكل جهة
ALL.append(s_)
# بيع أطقم الخزنة: الوزن من الباركود — والأجر يُكتب فيُحسب الوزن — ومع 0010
nos = list(SETS)


def from_vault(ns, bulk=None, rate=None, mode="auto", over=1.0):
    w = sum(SETS[n][0] for n in ns) + (bulk or 0)
    gp = round(rnd.uniform(220, 420), 2)
    s = {"head": "taxs", "mode": mode, "src": "vault", "disc": 0, "gk": 18, "gp": gp,
         "total": round(w * (gp + rnd.uniform(6, 60)) * 1.15 * over, 2), "lines": []}
    for n in ns:
        s["lines"].append({"no": "@" + n, "k": rnd.choice((18, 21, 22)), "by": "", "v": "", "w": ""})
    if rate:
        s["lines"][-1].update(by="r", v=rate)
    if bulk:
        s["lines"].append({"no": "0010", "k": 18, "by": "w", "v": f"{bulk:.2f}", "w": f"{bulk:.2f}"})
    return s


ALL += [dict(from_vault(nos[:1]), name="طقم"), dict(from_vault(nos[1:3]), name="طقمان"),
        dict(from_vault(nos[3:4], rate="55.00", over=.8), name="طقم والأجر مكتوب"),
        dict(from_vault(nos[4:6], bulk=7.25), name="طقمان و0010 = فاتورتان"),
        dict(from_vault(nos[6:7], bulk=3.5, mode="wage"), name="حرة: طقم و0010"),
        dict(from_vault(nos[7:9], mode="wage"), name="حرة: طقمان")]
for i, s in enumerate(ALL):
    s["i"] = i
    s.setdefault("name", "عشوائي")

JS = r"""
const { chromium, devices } = require('playwright'); const fs = require('fs');
(async () => {
  const J = JSON.parse(fs.readFileSync(process.argv[2], 'utf8')), out = { errs: [], docs: {}, pages: {} };
  const b = await chromium.launch();
  const run = async (head, tag) => {
    const ctx = await b.newContext({ ...devices['Pixel 7'], serviceWorkers: 'block' });
    const p = await ctx.newPage(); let cur = head;
    p.on('pageerror', e => out.errs.push(cur + ': ' + String(e)));
    p.on('dialog', d => d.accept().catch(() => {}));
    await p.goto(J.base + '/' + head);
    const V = id => p.$eval('#' + id, e => e.value), vis = id => p.isVisible('#' + id);
    out.pages[head] = { modes: await p.$$eval('#pricing option', o => o.map(x => [x.value, x.textContent])),
      free: { net: await vis('enet'), gp: await vis('egp'), tot: await vis('etot'), disc: await vis('disc') } };
    await p.selectOption('#pricing', 'auto');
    out.pages[head].auto = { net: await vis('enet'), gp: await vis('egp'), tot: await vis('etot'), disc: await vis('disc') };
    out.pages[head].wide = await p.evaluate(() => { let m = 0; for (const x of [-9999, 9999]) { scrollTo(x, 0); m = Math.max(m, Math.abs(scrollX)); } scrollTo(0, 0); return m; });
    // كل خيارٍ وعنوانٍ يُقرأ كاملاً — ولو على جوالٍ ضيق
    out.pages[head].cut = [];
    for (const wd of [412, 360, 320]) {
      await p.setViewportSize({ width: wd, height: 800 });
      out.pages[head].cut.push(...await p.$$eval('.seg', (x, w) => x.filter(e => e.offsetWidth && e.scrollWidth > e.clientWidth + 1).map(e => w + ': ' + e.textContent.trim()), wd));
      if (await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) out.pages[head].cut.push(wd + ': الصفحة أعرض من الشاشة');
      if (J.shots) await p.screenshot({ path: J.shots + '/link_' + head + '_w' + wd + '.png', fullPage: true });
    }
    await p.setViewportSize({ width: 412, height: 839 });
    await p.fill('#party', head === 'taxs' ? 'شركة' : 'مورد');
    await p.click('.list [data-i="0"]');
    for (const s of J.all.filter(x => x.head === head)) {
      cur = s.i + ' ' + s.name; const seen = [];
      try {
      await p.check('input[name="src"][value="' + s.src + '"]', { force: true });
      await p.selectOption('#pricing', s.mode);
      if (head === 'taxp') await p.fill('#supinv', 'L-' + s.i);
      const auto = s.mode === 'auto';
      if (auto) { await p.selectOption('#ek', String(s.gk)); await p.fill('#egp', String(s.gp)); await p.fill('#etot', String(s.total)); }
      for (const l of s.lines) {
        const no = l.no.replace('@', 'L'); await p.fill('#eno', no);
        if (s.src === 'vault' && head === 'taxs') {
          const w = p.waitForResponse(r => r.url().includes('/tax/api/wo')); await p.press('#eno', 'Enter'); await w; await p.waitForTimeout(40); }
        await p.selectOption('#ek', String(l.k));
        if (l.by === 'w') await p.fill('#ew', l.v);
        if (l.by === 'r') await p.fill('#erate', l.v);
        if (l.by === 'wr') { await p.fill('#ew', l.w); await p.fill('#erate', l.v); }
        if (l.by === 'n') { await p.fill('#ew', l.w); await p.fill('#enet', l.v); }
        seen.push([await V('ew'), await V('erate'), auto ? await V('egp') : await V('enet')]);
        const n0 = await p.$$eval('#lines tr', x => x.length); await p.click('#eadd');
        await p.waitForFunction(n => document.querySelectorAll('#lines tr').length > n, n0, { timeout: 3000 });
      }
      if (s.disc) await p.fill('#disc', String(s.disc));
      const kp = await p.$$eval('#tot .v', x => x.map(e => e.textContent)), hint = await p.$eval('#hint', e => e.textContent);
      const rows = await p.$$eval('#lines tr', x => x.slice(1).map(r => [...r.cells].slice(3, 9).map(c => c.textContent)));
      if (J.shots && (s.i === 0 || s.name.includes('فاتورتان'))) await p.screenshot({ path: J.shots + '/link_' + head + '_' + s.i + '.png', fullPage: true });
      await p.click('#post'); await p.click('#dlg .yes');
      await p.waitForFunction(() => { const t = document.getElementById('toast'); return t && t.style.display === 'block'; });
      const ok = await p.$eval('#toast', e => e.className.includes('ok')), msg = await p.$eval('#toast', e => e.textContent);
      const ids = ok ? await p.$$eval('#okbox a', a => a.map(x => +x.getAttribute('href').split('/').pop())) : [];
      out.docs[s.i] = { ok, msg, ids, seen, kp, hint, rows, box: ok ? await p.$eval('#okbox', e => e.textContent) : '' };
      await p.evaluate(() => { document.getElementById('toast').style.display = 'none'; });
      } catch (e) { out.docs[s.i] = { ok: false, msg: String(e).slice(0, 300) + ' | ' + await p.$eval('#toast', e => e.textContent).catch(() => ''), ids: [], seen, kp: [], hint: '', rows: [] };
        await p.goto(J.base + '/' + head); await p.fill('#party', head === 'taxs' ? 'شركة' : 'مورد'); await p.click('.list [data-i="0"]'); }
    }
    await ctx.close();
  };
  await Promise.all([run('taxs'), run('taxp')]);
  await b.close(); fs.writeFileSync(process.argv[3], JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def browser():
    from services import photo_server
    mw.register()
    srv = photo_server._bind(0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    d = pathlib.Path(T)
    shots = os.environ.get("SHOTS") or ""
    (d / "j.json").write_text(json.dumps({
        "base": f"http://localhost:{srv.server_address[1]}/{mw.PREFIX}/{TOK}", "all": ALL, "shots": shots}),
        encoding="utf-8")
    (d / "c.cjs").write_text(JS, encoding="utf-8")
    try:
        p = subprocess.run(["node", str(d / "c.cjs"), str(d / "j.json"), str(d / "o.json")], capture_output=True,
                           text=True, timeout=240, cwd=str(ROOT))
    except FileNotFoundError:
        return None
    if (d / "o.json").exists():
        return json.loads((d / "o.json").read_text("utf-8"))
    if "Cannot find module 'playwright'" in p.stderr or "Executable doesn't exist" in p.stderr:
        return None
    check("المتصفّح يعمل", False, p.stderr[-600:])
    return None


def by_post(s):
    """بلا متصفّح: ما ترسله الصفحة نفسه إلى الخادم."""
    from services import karat_view as kv
    k0 = [li["k"] for li in s["lines"]]
    lines = []
    for li in s["lines"]:
        no, k = li["no"].replace("@", "L"), li["k"]
        w = float(li["w"] or 0) if li["w"] else kv.g(SETS[li["no"][1:]][0], k)
        x = {"no": no, "pieces": 1, "karat": k, "w18": kv.store(w, k), "wage18": 0, "aw": 0}
        if li["by"] in ("r", "wr"):
            x["wage18"] = round(float(li["v"]) * 18 / k, 6)
            x["aw"] = int(li["by"] == "r" and s["mode"] == "auto")
        elif li["by"] == "n":
            x["wage18"] = round(tx.incl_doc_net(float(li["v"])) / x["w18"], 6)
        elif s["mode"] == "wage":
            with db(readonly=True) as c:             # أجر بطاقته — كما تقرؤه الصفحة (0010 كذلك)
                r = c.execute("SELECT wage_per_gram FROM work_orders WHERE work_order_no=? AND is_deleted=0",
                              (no,)).fetchone()
            x["wage18"] = float(r[0]) if r else 5
        lines.append(x)
    raw = {"party": CUS if s["head"] == "taxs" else SUP, "subtype": "standard", "date": D, "pay": "credit",
           "pricing": s["mode"], "src": s["src"], "stock": STOCK if s["src"] == "free" else dest,
           "supinv": f"L-{s['i']}", "total": s["total"], "gp": s["gp"], "gk": s["gk"], "disc": s["disc"],
           "lines": lines, "csrf": mw._csrf(TOK, SECRET), "nonce": f"n-{s['i']:07d}"}
    r = tax_web.post("tax_sale" if s["head"] == "taxs" else "tax_pur", raw)
    return {"ok": bool(r.get("ok")), "msg": r.get("error") or r.get("msg"), "k": k0,
            "ids": [int(u.split("/")[-1]) for _t, u in r.get("links") or []]}


# ══════════ شاشة البرنامج بالإدخال نفسه ══════════
USER = {"username": "t", "role": "admin"}
import ui.tax_purchases_screen as ps  # noqa: E402
import ui.tax_sets_sales as ss  # noqa: E402

ERRS, DONE = [], []
for m_ in (ps, ss):
    m_.err = lambda *a, **k: ERRS.append(str(a[1:]))
    m_.confirm_post = lambda *a, **k: True
    m_.posted = lambda _p, _msg, doc, did, **k: DONE.append(did)


def typed(wd, s):
    wd.setFocus()
    wd.selectAll()
    QtTest.QTest.keyClicks(wd, s)


def karat(t, k):
    t.e_karat.setCurrentIndex(t.e_karat.findData(int(k)))


TABS = {}


def desk(s):
    sale = s["head"] == "taxs"
    t = TABS.get(s["head"])
    if t is None:
        t = TABS[s["head"]] = (ss.SetsInvoiceTab if sale else ps.PurchaseInvoiceTab)(USER)
        t.reload()
        t.show()
        t.vat_kind.set_plain(False)
    t.clear()
    t.reload()
    t.src_mode.set_mode(s["src"])
    t.pricing.mode.setCurrentIndex(t.pricing.mode.findData(s["mode"]))
    app.processEvents()
    cb = t.customer if sale else t.supplier
    cb.setCurrentIndex(cb.findData(CUS if sale else SUP))
    if not sale:
        t.sup_inv.setText(f"P-{s['i']}")
    auto, seen = s["mode"] == "auto", []
    if auto:
        karat(t, s["gk"])
        typed(t.e_gp, str(s["gp"]))
        typed(t.e_total, str(s["total"]))
    n0 = len(ERRS)
    for li in s["lines"]:
        t.e_wo.setText(li["no"].replace("@", "P"))
        if s["src"] == "vault" and sale:
            t._lookup()
        karat(t, li["k"])
        if li["by"] in ("w", "wr", "n"):
            typed(t.e_reg, li["w"])
        if li["by"] in ("r", "wr"):
            typed(t.e_rate, li["v"])
        if li["by"] == "n":
            typed(t.e_net, li["v"])
        seen.append([t.e_reg.value(), t.e_rate.value(), t.e_gp.value() if auto else t.e_net.text()])
        if not t.add_item():
            return {"ok": False, "msg": ERRS[-1:], "ids": [], "seen": seen}
    if s["disc"]:
        t.disc.setValue(s["disc"])
    kp = [t.totals.text(x) for x in (t.totals.c_gv, t.totals.c_net, t.totals.c_vat, t.totals.c_total)]
    d0 = len(DONE)
    t.post()
    app.processEvents()
    ids = []
    if len(DONE) > d0:
        ids = [DONE[-1]]
        if sale and any(li["no"] == "0010" for li in s["lines"]) and len(s["lines"]) > 1:
            with db(readonly=True) as c:
                ids = [r[0] for r in c.execute("SELECT id FROM invoices ORDER BY id DESC LIMIT 2")][::-1]
    return {"ok": bool(ids), "msg": ERRS[n0:], "ids": ids, "seen": seen, "kp": kp}


def facts(head, ids):
    """كل ما في المستندات المرحَّلة إلا أرقامها ووقتها."""
    out = []
    with db(readonly=True) as c:
        for i in sorted(ids):
            if head == "taxs":
                h = c.execute("SELECT pricing, tax_subtype, total_weight, total_wages, vat_amount, grand_total,"
                              " entry_id FROM invoices WHERE id=?", (i,)).fetchone()
                it = c.execute("SELECT * FROM invoice_items WHERE invoice_id=? ORDER BY id", (i,)).fetchall()
            else:
                h = c.execute("SELECT * FROM set_purchases WHERE id=?", (i,)).fetchone()
                it = c.execute("SELECT * FROM set_purchase_lines WHERE doc_id=? ORDER BY id", (i,)).fetchall()
            skip = ("id", "invoice_id", "doc_id", "src_line_id", "work_order_id", "wo_no", "doc_no", "supplier_inv_no", "note",
                    "entry_id", "created_at", "created_by", "item_name", "free_name", "name", "photo", "wo_id")

            def flat(r):
                return {k: round(r[k], 6) if isinstance(r[k], float) else r[k] for k in r.keys() if k not in skip}
            jl = sorted(tuple(round(float(x or 0), 3) for x in r) for r in c.execute(
                "SELECT account_id, gold_debit, gold_credit, cash_debit, cash_credit FROM journal_lines"
                " WHERE entry_id=?", (h["entry_id"],)))
            out.append((flat(h), [flat(x) for x in it], jl))
    return out


print("── 1) الصفحتان في المتصفّح")
B = None if os.environ.get("NO_BROWSER") else browser()   # NO_BROWSER=1: كجهازٍ بلا متصفّح
if B is None:
    print("  · المتصفّح غير مثبّت على هذا الجهاز — يُفحص الترحيل وحده")
else:
    check("بلا خطأ في الصفحة", not B["errs"], B["errs"][:3])
    want = [list(x) for x in tx.SALES_PRICING]
    for h in ("taxs", "taxp"):
        g = B["pages"][h]
        n = tax_web.PAGES[h]
        check(f"{n}: «حرة» و«تلقائية» فقط وبأسماء البرنامج", g["modes"] == want, g["modes"])
        check(f"{n}: «حرة» بخانة «شامل الضريبة» والخصم — و«تلقائية» بالإجمالي وسعر الجرام",
              g["free"] == {"net": True, "gp": False, "tot": False, "disc": True}
              and g["auto"] == {"net": False, "gp": True, "tot": True, "disc": False}, (g["free"], g["auto"]))
        check(f"{n}: لا تتمدّد عن شاشة الجوال، ولا خيار مقصوص (412 · 360 · 320)", g["wide"] <= 2 and not g["cut"],
              (g["wide"], g["cut"]))

print("── 2) الإدخال نفسه في الجوال والبرنامج")
num = lambda x: float(str(x or 0).replace(",", "") or 0)  # noqa: E731
bad = {"seen": [], "kp": [], "doc": [], "fail": []}
n_auto = 0
for s in ALL:
    got = B["docs"].get(str(s["i"])) if B else by_post(s)
    d = desk(s)
    tag = f"{s['i']} {tax_web.PAGES[s['head']]} {s['mode']} {s['src']} «{s['name']}»"
    if not got or not got["ok"] or not d or not d["ok"]:
        bad["fail"].append((tag, got and got["msg"], d and d["msg"]))
        continue
    n_auto += s["mode"] == "auto"
    if B:
        a = [[num(x) for x in r] for r in got["seen"]]
        b = [[num(x) for x in r] for r in d["seen"]]
        if any(abs(x - y) > 0.0101 for r, q in zip(a, b) for x, y in zip(r, q)):
            bad["seen"].append((tag, a, b, s))
        ka, kb = [num(x) if x != "—" else 0 for x in got["kp"][1:5]], [num(x) if x != "—" else 0 for x in d["kp"]]
        if any(abs(x - y) > 0.0051 for x, y in zip(ka, kb)):
            bad["kp"].append((tag, ka, kb))
        with db(readonly=True) as c:
            q = "SELECT SUM(grand_total) FROM invoices" if s["head"] == "taxs" else "SELECT SUM(total) FROM set_purchases"
            tot = c.execute(q + f" WHERE id IN ({','.join(map(str, got['ids']))})").fetchone()[0]
        if abs(tot - ka[3]) > 0.004:
            bad["kp"].append((tag, "المعروض", ka[3], "المرحَّل", tot))
    fa, fb = facts(s["head"], got["ids"]), facts(s["head"], d["ids"])
    if fa != fb:
        bad["doc"].append((tag, fa, fb))
check(f"كل الفواتير رُحّلت من الجهتين ({len(ALL)} في كلٍّ منهما، {n_auto} منها «تلقائية»)", not bad["fail"], bad["fail"][:3])
if B:
    check("ما يظهر في خانات السطر (الوزن · الأجر · سعر الجرام · شامل الضريبة) واحد", not bad["seen"], bad["seen"][:2])
    check("والبطاقات (الذهب · قبل الضريبة · الضريبة · الإجمالي) واحدة، وهي المرحَّلة", not bad["kp"], bad["kp"][:3])
check("والمستند نفسه وأسطره وقيده — حرفاً حرفاً", not bad["doc"], bad["doc"][:1])
if B:
    g = B["docs"]
    x = g["0"]
    check("10,450 ⇒ الذهب 7,500.00 · قبل الضريبة 9,086.96 · الضريبة 1,363.04 · الإجمالي 10,450.00",
          x["kp"][1:5] == ["7,500.00", "9,086.96", "1,363.04", "10,450.00"], x["kp"])
    check("الأجر 12 ⇒ الوزن 40.00", g["1"]["seen"][0][:2] == ["40.00", "12"], g["1"]["seen"])
    two = next(s for s in ALL if "فاتورتان" in s["name"])
    x = g[str(two["i"])]
    check("الأطقم و0010: فاتورتان ومجموعهما الإجمالي المكتوب — ويُقال قبل الترحيل", len(x["ids"]) == 2
          and "فاتورتين" in x["hint"] and abs(num(x["kp"][4]) - two["total"]) <= 0.02
          and x["kp"][4] in x["box"], (x["ids"], x["hint"], x["kp"], two["total"], x.get("box")))

print("── 3) الحماية في الخادم")


def srv(**kw):
    s = dict({"party": CUS, "subtype": "standard", "date": D, "pay": "credit", "pricing": "auto", "src": "free",
              "stock": STOCK, "total": 1150, "gp": 100, "gk": 18, "supinv": "Z", "csrf": mw._csrf(TOK, SECRET),
              "lines": [{"no": "Z", "karat": 18, "w18": 5, "wage18": 0}]}, **kw)
    s["nonce"] = f"guard-{len(OK) + len(BAD):05d}-{rnd.random()}"
    return tax_web.post("tax_sale", s)


for name, kw, word in (("بلا إجمالي", {"total": 0}, "الإجمالي"), ("بلا سعر الجرام", {"gp": 0}, "سعر الجرام"),
                       ("الإجمالي لا يغطي الذهب", {"total": 500}, "لا يغطي قيمة الذهب"),
                       ("قيمةٌ ليست رقماً", {"total": "nan"}, ""), ("وزنٌ سالب", {"lines": [
                           {"no": "Z", "karat": 18, "w18": -5, "wage18": 0}]}, "")):
    r = srv(**kw)
    check(f"{name}: لا يُرحَّل وبرسالةٍ واضحة", not r.get("ok") and word in (r.get("error") or "")
          and bool(r.get("error")), r)
r = srv(src="vault", total=100000, lines=[{"no": "L" + nos[10], "karat": 18, "w18": 1, "wage18": 10, "aw": 1}])
check("الأجر المكتوب يحتاج وزناً أكبر من الباقي في الخزنة: يُقال", not r.get("ok")
      and "أكبر من الباقي في الخزنة" in (r.get("error") or ""), r)
r = srv(pricing="wage_incl", lines=[{"no": "OLD", "karat": 18, "weight": 8, "incl": 1150}])
check("عمليةٌ كُتبت بالصفحة القديمة والجهاز مطفأ تُقبل كما كُتبت", r.get("ok"), r)
with db(readonly=True) as c:
    gd, cd = c.execute("SELECT ROUND(SUM(gold_debit-gold_credit),3), ROUND(SUM(cash_debit-cash_credit),2) FROM"
                       " journal_lines l JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
check("والدفتر متوازن", not gd and not cd, (gd, cd))
assert tax_free
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
