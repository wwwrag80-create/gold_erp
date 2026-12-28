# -*- coding: utf-8 -*-
"""5.12.118: المشتريات الضريبية بطريقتي تسعير المبيعات — «حرة» و«تلقائية».

    python3 tools/check_buy_auto.py

الطريقتان نفسهما بالاسم والحساب: «حرة» الأجر فقط والذهب وزناً للمورد، و«تلقائية»
يُكتب إجمالي فاتورة المورد شاملاً الضريبة وسعر الجرام، والضريبة وقيمة الذهب
والأجور تُحسب — والأجر/جم يُكتب فيظهر الوزن أو العكس. والمرحَّل = المكتوب بالهللة
مهما كبر الوزن، بكل العيارات، يدوياً أو إلى الخزنة (ومعها 0010 · 00010)، ضريبيةً أو
عادية، والمرتجع يردّ المبلغ نفسه، والفواتير السابقة بطرقها تُفتح وتُعدَّل.
"""
import datetime
import os
import pathlib
import random
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="buyauto_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, set_purchases as sp, tax_invoices as tx  # noqa: E402
from services import print_manager as pm  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def eid(x):
    return x if isinstance(x, int) else x["id"]


with db() as c:
    SUP = eid(entities.add_entity(c, "مصنع الريان", "supplier", username="t", vat_number="300000000000003"))
    CUS = eid(entities.add_entity(c, "محل النور", "customer", username="t", vat_number="310000000000003"))

USER = {"username": "t", "role": "admin"}
import ui.tax_purchases_screen as ps  # noqa: E402
import ui.tax_sets_sales as ss  # noqa: E402

ERRS, DONE = [], []
for m in (ps, ss):
    m.err = lambda *a, **k: ERRS.append(str(a[1:]))
    m.confirm_post = lambda *a, **k: True
    m.posted = lambda _p, _msg, doc, did, **k: DONE.append((doc, did))


def key(t):
    return "reg18" if isinstance(t, ps.PurchaseInvoiceTab) else "w18"


def new(cls=ps.PurchaseInvoiceTab, src="free", mode="auto", plain=False, ret=False):
    t = cls(USER, ret=ret)
    t.reload()
    t.resize(1300, 800)
    t.show()
    app.processEvents()
    if not ret:
        t.vat_kind.set_plain(plain)
        t.src_mode.set_mode(src)
    app.processEvents()
    pick(t, mode)
    return t


def pick(t, k):
    t.pricing.mode.setCurrentIndex(t.pricing.mode.findData(k))
    app.processEvents()


def modes(t):
    return [t.pricing.mode.itemData(i) for i in range(t.pricing.mode.count())]


def typed(wd, s):
    wd.setFocus()
    wd.selectAll()
    QtTest.QTest.keyClicks(wd, s)
    app.processEvents()


def karat(t, k):
    t.e_karat.setCurrentIndex(t.e_karat.findData(int(k)))
    app.processEvents()


def vals(t):
    return t.e_reg.value(), t.e_rate.value(), t.e_gp.value()


def add(t, no, w=None, rate=None):
    t.e_wo.setText(no)
    if w is not None:
        typed(t.e_reg, str(w))
    if rate is not None:
        typed(t.e_rate, str(rate))
    return t.add_item()


N = [0]


def post(t, party=None):
    cb = t.supplier if hasattr(t, "supplier") else t.customer
    cb.setCurrentIndex(cb.findData(party or (SUP if hasattr(t, "supplier") else CUS)))
    if hasattr(t, "sup_inv"):
        N[0] += 1
        t.sup_inv.setText(f"INV-{N[0]}")
    n, d = len(ERRS), len(DONE)
    t.post()
    app.processEvents()
    return ERRS[n:], (DONE[-1][1] if len(DONE) > d else None)


def doc(i):
    with db(readonly=True) as c:
        return sp.get(c, i)


def balanced():
    with db(readonly=True) as c:
        g = c.execute("SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3) g,"
                      " ROUND(SUM(cash_debit)-SUM(cash_credit),2) m FROM journal_lines l"
                      " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    return abs(g["g"] or 0) < 0.001 and abs(g["m"] or 0) < 0.01


def supplier_side(entry_id):
    with db(readonly=True) as c:
        acc = c.execute("SELECT account_id FROM entities WHERE id=?", (SUP,)).fetchone()[0]
        r = c.execute("SELECT ROUND(SUM(cash_credit)-SUM(cash_debit),2) m, ROUND(SUM(gold_credit)-SUM(gold_debit),3) g"
                      " FROM journal_lines WHERE entry_id=? AND account_id=?", (entry_id, acc)).fetchone()
    return float(r["m"] or 0), float(r["g"] or 0)


print("── 1) القائمة نفسها في الشاشتين")
b = new(mode="wage")
s = new(ss.SetsInvoiceTab, mode="wage")
lab = [[x.pricing.mode.itemText(i) for i in range(x.pricing.mode.count())] for x in (b, s)]
check("المشتريات: حرة · تلقائية — بالأسماء نفسها", modes(b) == modes(s) == ["wage", "auto"] and lab[0] == lab[1], lab)
check("والتوضيح: الذهب للمورد وزناً", "للمورد وزناً" in b.pricing.mode.toolTip() and "المشتري" not in
      b.pricing.mode.toolTip(), b.pricing.mode.toolTip())
check("وفي العادية والمرتجع العادي كذلك", modes(new(plain=True)) == modes(new(ret=True)) == ["wage", "auto"])

print("── 2) «حرة» كما كانت: الأجر فقط")
b.vat_kind.set_plain(False)
app.processEvents()
karat(b, 18)
typed(b.e_reg, "10")
typed(b.e_rate, "12")
check("10 جم × 12 = 120 + 18 = 138.00 شامل الضريبة", b.e_net.text() == "138.00", b.e_net.text())
check("والوزن لا يتبع الأجر، والخصم ظاهر ولا خانة إجمالي", b.e_reg.value() == 10 and b.disc_field.isVisibleTo(b)
      and not b.total_field.isVisibleTo(b))
w_free = b.minimumSizeHint().width()
b._clear_entry()

print("── 3) «تلقائية»: الأرقام نفسها في المبيعات والمشتريات")
b.disc.setValue(5)
res = []
for t in (b, s):
    pick(t, "auto")
    karat(t, 18)
    typed(t.e_gp, "250")
    add(t, "A-1", 10)
    add(t, "A-2", 20)
    typed(t.e_total, "10450")
    r = t._auto_res
    res.append(((r["net"], r["vat"], r["total"], r["gold"], r["wages"]),
                [[t.tbl.item(i, c).text() for c in range(3, 13)] for i in range(2)], t.hint.text(),
                [t.totals.text(x) for x in (t.totals.c_gv, t.totals.c_net, t.totals.c_vat, t.totals.c_total)]))
check("10,450 ⇒ قبل الضريبة 9,086.96 · الضريبة 1,363.04 · الذهب 7,500 · الأجور 1,586.96",
      res[0][0] == (9086.96, 1363.04, 10450.0, 7500.0, 1586.96), res[0][0])
check("والنتيجة والجدول والبطاقات والتوضيح مطابقة للمبيعات حرفاً حرفاً", res[0] == res[1], res)
check("خانة «الإجمالي شامل الضريبة» مكان الخصم (والخصم صُفِّر)", b.total_field.isVisibleTo(b)
      and not b.disc_field.isVisibleTo(b) and b.disc.value() == 0)
check("ولا مبلغ ولا ضريبة في السطر — وسعر الجرام والأجر ظاهران", b.e_gp.isVisibleTo(b) and b.e_rate.isVisibleTo(b)
      and not b.e_net.isVisibleTo(b) and not b.e_vat.isVisibleTo(b))
check("ولا تتّسع الشاشة بالطريقة الجديدة", b.minimumSizeHint().width() <= w_free, (b.minimumSizeHint().width(), w_free))
typed(b.e_total, "7000")
e, i = post(b)
check("إجماليٌّ لا يغطي الذهب: لا يُرحَّل وبرسالةٍ واضحة", i is None and "لا تبقى أجور" in e[-1], e)
typed(b.e_total, "10450")
e, i = post(b)
d = doc(i) if i else {}
check("رُحّلت بلا خطأ — 10,450.00 بالهللة", not e and abs(d["total"] - 10450) < 0.005 and abs(d["vat"] - 1363.04) < 0.005,
      (e, d))
check("بطريقة «سعر الجرام + الأجر»: الذهب 7,500 والأجور 1,586.96", d["pricing"] == "gram"
      and (d["gold_value"], d["wages"]) == (7500.0, 1586.96), d)
check("للمورد 10,450.00 ريال بلا ذهب، والدفتر متوازن", supplier_side(d["entry_id"]) == (10450.0, 0.0) and balanced(),
      supplier_side(d["entry_id"]))
html = pm.build_body("set_purchase", i)
check("والطباعة بالأرقام نفسها", all(x in html for x in ("10,450.00", "1,363.04", "7,500.00", "250.00")), html[:400])
check("والشاشة فرغت (والإجمالي معها) والطريقة باقية", not b.items and b.e_total.text() == "" and b._auto_T == 0
      and b.pricing.auto())

print("── 4) الأجر يُكتب فيظهر الوزن — والوزن يُكتب فيظهر الأجر")
typed(b.e_total, "11500")
b.e_wo.setText("B-1")
typed(b.e_gp, "238")
typed(b.e_rate, "12")
check("الأجر 12 ⇒ الوزن 40.00", vals(b)[:2] == (40.0, 12.0), vals(b))
typed(b.e_reg, "39")
check("الوزن 39 ⇒ الأجر 18.41", vals(b)[:2] == (39.0, 18.41), vals(b))
typed(b.e_rate, "12")
typed(b.e_total, "5750")
check("تغيير الإجمالي 5,750 ⇒ الوزن 20.00 والأجر كما كُتب", vals(b)[:2] == (20.0, 12.0), vals(b))
b.add_item()
add(b, "B-2", 5)
check("سطرٌ ثانٍ بوزنه 5 ⇒ الأول 15 والأجر 12 في الاثنين", [round(x["reg18"], 3) for x in b.items] == [15.0, 5.0]
      and all(abs(x["wage18"] - 12) < 1e-6 for x in b.items), b.items)
b._edit(0)
check("تصحيح السطر: يعود وزنه 15 وأجره 12", vals(b)[:2] == (15.0, 12.0), vals(b))
b.add_item()
n = len(ERRS)
b.e_wo.setText("B-3")
typed(b.e_rate, "12")
check("ولا يُضاف سطرٌ بلا وزنٍ باقٍ", not b.add_item() and "تستوعب الإجمالي" in ERRS[-1], ERRS[n:])
b.clear()
b.e_wo.setText("B-4")
typed(b.e_rate, "12")
check("أجرٌ بلا إجمالي: الرسالة تطلبه", not b.add_item() and "اكتب الإجمالي" in ERRS[-1], ERRS[-1])
b.clear()

print("── 5) العيار: ما كُتب يبقى كما كُتب، وسعر الجرام يتحوّل إليه")
karat(b, 18)
typed(b.e_gp, "300")
typed(b.e_total, "4600")
typed(b.e_reg, "10")
karat(b, 21)
check("10 جم صارت عيار 21 كما كُتبت، وسعر الجرام 350، والأجر 50", vals(b)[::2] == (10.0, 350.0)
      and abs(b.e_rate.value() - 50) <= 0.011, vals(b))
typed(b.e_rate, "50")
karat(b, 24)
check("الأجر 50 باقٍ لعيار 24 وسعره 400 ⇒ الوزن 8.89", vals(b) == (8.89, 50.0, 400.0), vals(b))
b.clear()
pick(b, "wage")
karat(b, 21)
pick(b, "auto")
check("تغيير العيار في «حرة» ثم العودة: سعر الجرام بالعيار الظاهر", vals(b)[2] == 350.0
      and b._ref_price(21) == 350.0, (vals(b), b._gp_ref))

print("── 6) إلى الخزنة: طقمٌ و0010 في فاتورةٍ واحدة")
v = new(src="vault")
karat(v, 18)
typed(v.e_gp, "250")
typed(v.e_total, "7777.77")
check("أُضيف الطقم", add(v, "9001", 12), ERRS[-1:])
check("وأُضيف 0010", add(v, "0010", 8.25), ERRS[-1:])
e, i = post(v)
d = doc(i) if i else {}
want = tx.incl_doc_net(7777.77)
want = round(want + tx.doc_vat(want), 2)
check(f"مستندٌ واحد بإجمالي {want:,.2f} (المكتوب أو أقرب ما يُبلغ)", not e and abs(d["total"] - want) < 0.005
      and len(d["lines"]) == 2 and abs(want - 7777.77) <= 0.011 and balanced(), (e, d))
with db(readonly=True) as c:
    w = c.execute("SELECT status, registered_weight, wage_per_gram FROM work_orders WHERE work_order_no='9001'"
                  " AND is_deleted=0").fetchone()
check("والطقم في الخزنة بوزنه وأجره المحسوب", w and w["status"] == "in_stock" and w["registered_weight"] == 12
      and abs(round(w["wage_per_gram"] * 12, 2) - d["lines"][0]["wages"]) < 0.005, dict(w) if w else None)

print("── 7) المرتجع يردّ المبلغ نفسه")
with db() as c:
    r = sp.create_return(c, d["id"], D, [{"line_id": x["id"]} for x in d["lines"]], "إرجاع الفاتورة كاملة", "t")
check("مرتجع الفاتورة كاملةً = إجماليها وضريبتها بالهللة", (r["total"], r["vat"]) == (d["total"], d["vat"])
      and balanced(), (r, d["total"], d["vat"]))

print("── 8) الأوزان الكبيرة وكل العيارات: المرحَّل = المكتوب بالهللة")
f = new()
karat(f, 22)
typed(f.e_gp, "333.33")
add(f, "F-1", 12345.67)
karat(f, 24)
add(f, "F-2", 3.21)
typed(f.e_total, "6000000")
e, i = post(f)
d = doc(i) if i else {}
check("12,345.67 جم بـ6,000,000.00", not e and abs(d["total"] - 6000000) < 0.005 and balanced(), (e, d.get("total")))
rnd = random.Random(118)
bad = []
for n in range(40):
    f.clear()
    T = round(rnd.uniform(3000, 900000), 2)
    gp = round(rnd.uniform(200, 420), 2)
    karat(f, 18)
    f.e_gp.setValue(gp)
    f.e_total.setText(str(T))
    f._total_edited(str(T))
    room = T / 1.15 / (gp + rnd.uniform(4, 60))      # أوزانٌ تترك أجوراً
    parts = rnd.randint(1, 4)
    for j in range(parts):
        k = rnd.choice((18, 21, 22, 24))
        karat(f, k)
        f.e_wo.setText(f"R{j}")
        if n % 2 and j == parts - 1:
            f.e_rate.setValue(round(rnd.uniform(4, 60), 2))
        else:
            f.e_reg.setValue(round(room / parts * rnd.uniform(0.5, 0.95) * 18 / k, 2))
        if not f.add_item():
            bad.append((n, T, ERRS[-1]))
    e, i = post(f)
    want = tx.incl_doc_net(T)
    want = round(want + tx.doc_vat(want), 2)
    d = doc(i) if i else {}
    if e or abs(d["total"] - want) > 0.004 or abs(d["gold_value"] + d["wages"] - d["net"]) > 0.004 \
            or any(x["wages"] < 0 for x in d["lines"]):
        bad.append((n, T, want, e, d.get("total")))
check("40 فاتورة عشوائية بعدة أسطر وعيارات: كلها بالهللة والأجور موجبة", not bad, bad[:3])
check("والدفتر متوازن", balanced())

print("── 9) العادية ومرتجعها")
p = new(plain=True)
karat(p, 18)
check("عنوان الخانة «إجمالي الفاتورة»", p.total_field.findChild(QtWidgets.QLabel).text() == "إجمالي الفاتورة")
typed(p.e_gp, "250")
typed(p.e_total, "3000")
add(p, "", 10)
e, i = post(p)
d = doc(i) if i else {}
check("10 جم بـ3,000 بلا ضريبة: الذهب 2,500 والأجور 500", not e and (d["total"], d["vat"], d["gold_value"], d["wages"])
      == (3000.0, 0.0, 2500.0, 500.0), (e, d))
p.load_plain(i)
app.processEvents()
check("تعديلها: تُفتح بأسطرها ومبلغها", p._editing and p.pricing.choice() == "gram" and len(p.items) == 1
      and p.totals.text(p.totals.c_total) == "3,000.00", (modes(p), p.totals.text(p.totals.c_total)))
pick(p, "auto")
typed(p.e_total, "3100")
e, j = post(p)
d2 = doc(j) if j else {}
check("وتُحفظ «تلقائية» بإجماليٍّ جديد 3,100 وبرقمها", not e and d2["total"] == 3100.0 and d2["doc_no"] == d["doc_no"],
      (e, d2))
check("وتعود القائمة: حرة · تلقائية", modes(p) == ["wage", "auto"], modes(p))
q = new(plain=True, ret=True)
karat(q, 18)
typed(q.e_gp, "250")
typed(q.e_total, "1500")
add(q, "", 5)
e, i = post(q)
d = doc(i) if i else {}
check("مرتجع مشتريات عادي «تلقائي» 1,500: الذهب 1,250 والأجور 250", not e and d["kind"] == "purchase_return"
      and (d["total"], d["gold_value"], d["wages"]) == (1500.0, 1250.0, 250.0) and balanced(), (e, d))

print("── 10) فواتير سابقة بطرقٍ حُذفت من القائمة: تُفتح وتُعدَّل")
for way, extra, total in (("gram", {"wage": 10, "gold_price": 200}, 420.0), ("piece", {"piece_price": 900,
                                                                                    "gold_price": 200}, 900.0)):
    with db() as c:
        old = sp.create_purchase(c, SUP, D, "", [{"wo_no": "O-1", "registered": 2, "karat": 18, **extra}], "t",
                                 pricing=way, gold_price=200, price_karat=18, mode="free", vat=False)
    p.load_plain(old["id"])
    app.processEvents()
    got = p.pricing.choice(), p.totals.text(p.totals.c_total)
    p.notes.setText("ملاحظة")
    e, i = post(p)
    d = doc(i) if i else {}
    check(f"«{tx.PRICING_LABEL[way]}»: تُفتح بطريقتها وتُحفظ بمبلغها {total:,.2f}", got == (way, f"{total:,.2f}")
          and not e and d["pricing"] == way and d["total"] == total and modes(p) == ["wage", "auto"], (got, e, d))
check("والدفتر متوازن", balanced())
check("بلا أخطاء غير متوقّعة", len(ERRS) == 3, ERRS)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
