"""5.12.111: شاشة المبيعات الضريبية — طريقتا تسعيرٍ فقط: «حرة» و«تلقائية».

    python3 tools/check_tax_auto.py

«حرة» هي الطريقة الأولى «الأجر فقط» كما هي. و«تلقائية»: يكتب المستخدم إجمالي
الفاتورة شاملاً الضريبة وسعر جرام الذهب بالعيار المختار فقط — والنظام يستخرج
الضريبة وقبلها، وقيمة الذهب (الوزن × سعر الجرام)، والوزن من الباركود، والأجور =
قبل الضريبة − قيمة الذهب، موزّعةً على الأسطر. والإجمالي المرحَّل هو المكتوب
بالهللة، بكل العيارات، ولو انقسمت الفاتورة (الأطقم والإيطالي). والمشتريات كما
هي، والفواتير القديمة بطرقها السابقة تُفتح وتُعدَّل.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="taxauto_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, inventory, tax_invoices as tx  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
with db() as c:
    from services.fatoora import profile as pf
    pf.save(c, {"vat": "399999999900003", "name": "مصنع الاختبار"}, "t")
    B = entities.add_entity(c, "محل النور", "customer", username="t", vat_number="300000000000003")
    B = B if isinstance(B, int) else B["id"]
    inventory.create_work_orders_batch(c, [
        {"wo_no": "G100", "gold": 10, "small_stones": 0, "big_stones": 0, "wage_per_gram": 12},
        {"wo_no": "G101", "gold": 20, "small_stones": 0, "big_stones": 0, "wage_per_gram": 12},
        {"wo_no": "G102", "gold": 7.5, "small_stones": 0, "big_stones": 0, "wage_per_gram": 12},
        {"wo_no": "G103", "gold": 12, "small_stones": 0, "big_stones": 0, "wage_per_gram": 9},
        {"wo_no": "00010", "gold": 50, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}], D, "t")

USER = {"username": "t", "role": "admin"}
import ui.tax_sets_sales as _ss  # noqa: E402
import ui.tax_purchases_screen as _ps  # noqa: E402
from ui import tax_trade_kit as tk  # noqa: E402
ERRS, INFOS = [], []
_ss.err = lambda *a, **k: ERRS.append(str(a[1:]))
for nm in ("info", "posted", "ask", "confirm_post"):
    if hasattr(_ss, nm):
        setattr(_ss, nm, lambda *a, **k: INFOS.append(a[1:]) or True)


def last_docs(n=1):
    with db(readonly=True) as c:
        return [dict(r) for r in c.execute(
            "SELECT * FROM invoices WHERE is_deleted=0 ORDER BY id DESC LIMIT ?", (n,))]


def balanced():
    with db(readonly=True) as c:
        g = c.execute("SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3) g,"
                      " ROUND(SUM(cash_debit)-SUM(cash_credit),2) m FROM journal_lines l"
                      " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    return abs(g["g"] or 0) < 0.001 and abs(g["m"] or 0) < 0.01


def new_tab(src="vault"):
    t = _ss.SetsInvoiceTab(USER)
    t.reload()
    t.resize(1300, 800)
    t.show()
    app.processEvents()
    t.src_mode.set_mode(src)
    app.processEvents()
    return t


def pick(t, key):
    t.pricing.mode.setCurrentIndex(t.pricing.mode.findData(key))
    app.processEvents()


def put_wo(t, no):
    t.e_wo.setText(no)
    t._lookup()
    app.processEvents()


def type_total(t, s):
    t.e_total.setFocus()
    t.e_total.selectAll()
    QtTest.QTest.keyClicks(t.e_total, s)
    app.processEvents()


def set_k(t, k):
    """اختيار العيار كما يختاره المستخدم (بإشارته)."""
    t.e_karat.setCurrentIndex(t.e_karat.findData(int(k)))
    app.processEvents()


def type_gp(t, v):
    t.e_gp.setValue(v)
    app.processEvents()


def post(t):
    t.customer.setCurrentIndex(t.customer.findData(B))
    app.processEvents()
    n = len(ERRS)
    t.post()
    app.processEvents()
    return ERRS[n:]


tab = new_tab()
print("── 1) القائمة: «حرة» و«تلقائية» فقط — والمشتريات كما هي")
modes = [tab.pricing.mode.itemData(i) for i in range(tab.pricing.mode.count())]
labels = [tab.pricing.mode.itemText(i) for i in range(tab.pricing.mode.count())]
check("طرق التسعير في المبيعات طريقتان: حرة · تلقائية", modes == ["wage", "auto"], modes)
check("بأسمائهما", labels[0].startswith("حرة") and labels[1].startswith("تلقائية"), labels)
check("والافتراضي «حرة» (الطريقة الأولى)", tab.pricing.choice() == "wage")
pt = _ps.PurchaseInvoiceTab(USER)
pmodes = [pt.pricing.mode.itemData(i) for i in range(pt.pricing.mode.count())]
check("المشتريات الضريبية بطرقها كما كانت", pmodes[:3] == ["wage", "gram", "piece"] and "wage_incl" in pmodes
      and "auto" not in pmodes, pmodes)
w_wage = tab.minimumSizeHint().width()

print("── 2) «حرة» كما كانت: الأجر فقط والذهب بالوزن")
put_wo(tab, "G100")
check("الأجر/جم من الطقم 12 والوزن 10", abs(tab.e_rate.value() - 12) < 0.001 and abs(tab.e_reg.value() - 10) < 0.001,
      (tab.e_rate.value(), tab.e_reg.value()))
check("وخانات «الأجر/جم» و«شامل الضريبة» ظاهرة", tab.e_rate.isVisibleTo(tab) and tab.e_net.isVisibleTo(tab))
check("شامل الضريبة 138.00 (120 + 18)", tab.e_net.text() == "138.00", tab.e_net.text())
check("أُضيف", tab.add_item() and len(tab.items) == 1, ERRS)
row = [tab.tbl.item(0, c).text() for c in (tab.C_RATE, tab.C_NET, tab.C_VAT, tab.C_INCL)]
check("الجدول: 12.00 · الأجور 120.00 · 18.00 · 138.00", row == ["12.00", "120.00", "18.00", "138.00"], row)
tab.clear()

print("── 3) «تلقائية»: الإجمالي وسعر الجرام فقط")
pick(tab, "auto")
check("خانة «الإجمالي شامل الضريبة» ظاهرة مكان الخصم", tab.total_field.isVisibleTo(tab)
      and not tab.disc_field.isVisibleTo(tab))
check("سعر الجرام والأجر/جم ظاهران (5.12.113) — ولا مبلغ في السطر (محسوب)", tab.e_gp.isVisibleTo(tab)
      and tab.e_rate.isVisibleTo(tab) and tab.l_rate.isVisibleTo(tab) and not tab.e_net.isVisibleTo(tab) and not tab.e_vat.isVisibleTo(tab))
check("الشاشة لا تتّسع بالطريقة الجديدة", tab.minimumSizeHint().width() <= w_wage,
      (tab.minimumSizeHint().width(), w_wage))
set_k(tab, 18)
put_wo(tab, "G100")
check("الوزن من الباركود تلقائياً: 10", abs(tab.e_reg.value() - 10) < 0.001, tab.e_reg.value())
type_gp(tab, 250)
check("بلا إجماليٍّ: الأجر فارغ والتوضيح يطلب الإجمالي", tab.e_rate.value() == 0
      and "الإجمالي" in tab.hint.text(), (tab.e_rate.value(), tab.hint.text()))
n0 = len(ERRS)
check("أُضيف G100", tab.add_item() and len(tab.items) == 1 and len(ERRS) == n0, ERRS[n0:])
put_wo(tab, "G101")
check("أُضيف G101 (وسعر الجرام باقٍ 250)", tab.add_item() and len(tab.items) == 2, ERRS[n0:])
check("بلا إجماليٍّ بعد: تنبيهٌ بكتابته", "اكتب إجمالي الفاتورة" in tab.hint.text(), tab.hint.text())
type_total(tab, "10450")
# 10450 ÷ 1.15 = 9086.96 · الضريبة 1363.04 · الذهب 30 × 250 = 7500 · الأجور 1586.96
r = tab._auto_res
check("قبل الضريبة 9,086.96 والضريبة 1,363.04", (r["net"], r["vat"]) == (9086.96, 1363.04), r)
check("قيمة الذهب 7,500.00 والأجور = الفرق 1,586.96", (r["gold"], r["wages"]) == (7500.0, 1586.96), r)
rows = [[tab.tbl.item(i, c).text() for c in (tab.C_GP, tab.C_GV, tab.C_NET)] for i in range(2)]
wsum = round(sum(round(it["wage18"] * it["w18"], 2) for it in tab.items), 2)
check("الأجور على الأسطر بأوزانها ومجموعها 1,586.96", wsum == 1586.96 and all(it["wage18"] > 0 for it in tab.items),
      (wsum, [it["wage18"] for it in tab.items]))
check("الجدول: سعر الجرام 250 · قيمة الذهب 2,500 / 5,000",
      [x[:2] for x in rows] == [["250.00", "2,500.00"], ["250.00", "5,000.00"]], rows)
check("الإجمالي في البطاقات 10,450.00 مطابقٌ للمكتوب", tab.totals.text(tab.totals.c_total) == "10,450.00",
      tab.totals.text(tab.totals.c_total))
check("والتوضيح يذكر الحساب", "الأجور 1,586.96" in tab.hint.text() and "قيمة الذهب 7,500.00" in tab.hint.text(),
      tab.hint.text())
type_gp(tab, 260)
r = tab._auto_res
check("تغيير سعر الجرام 260 ⇒ يسري على الأسطر كلها والإجمالي ثابت",
      all(abs(it["gold_price"] - 260) < 1e-9 for it in tab.items) and r["gold"] == 7800.0
      and r["wages"] == 1286.96 and r["total"] == 10450.0, r)

print("── 4) عيارٌ آخر: سعر الجرام بالعيار المختار")
set_k(tab, 21)
app.processEvents()
check("العيار 21 ⇒ سعر الجرام 303.33 (260 × 21 ÷ 18)", abs(tab.e_gp.value() - 303.33) < 0.006, tab.e_gp.value())
put_wo(tab, "G102")                      # 7.5 مكافئ 18
check("أُضيف G102 بعيار 21", tab.add_item() and len(tab.items) == 3, ERRS[n0:])
it3 = tab.items[2]
gv3 = tx.gold_value(it3["w18"], tk.line_pricing("gram", it3["gold_price"], 21))
check("قيمة ذهبه = وزنه بعيار 21 × سعره = 1,950.00", abs(gv3 - 1950.0) < 0.011, gv3)
type_total(tab, "13000")
r = tab._auto_res
check("الإجمالي 13,000.00 بالهللة والأجور موجبة", r["total"] == 13000.0 and r["wages"] > 0 and not r["why"], r)

print("── 5) إجماليٌّ لا يغطي قيمة الذهب")
type_total(tab, "9000")
check("تنبيه: لا تبقى أجور", "لا تبقى أجور" in tab.hint.text(), tab.hint.text())
check("ولا يُرحَّل", any("لا تبقى أجور" in e for e in post(tab)), ERRS[-1:])

print("── 6) الترحيل — الفاتورة = المكتوب")
type_total(tab, "13000")
e = post(tab)
check("رُحّلت بلا خطأ", e == [], e)
d = last_docs()[0]
check("إجمالي الفاتورة 13,000.00 بالهللة", abs(float(d["grand_total"]) - 13000) < 0.005, d)
check("بطريقة «سعر الجرام + الأجر» وبسعر الجرام", d["pricing"] == "gram" and float(d["gold_price"]) > 0, d)
with db(readonly=True) as c:
    its = [dict(x) for x in c.execute("SELECT * FROM invoice_items WHERE invoice_id=?", (d["id"],))]
    gvt = round(sum(float(x["gold_value"] or 0) for x in its), 2)
    wgt = round(sum(float(x["wages"] or 0) for x in its), 2)
    net = round(float(d["grand_total"]) - float(d["vat_amount"]), 2)
    check("قيمة الذهب + الأجور = قبل الضريبة", abs(gvt + wgt - net) < 0.005, (gvt, wgt, net))
    check("الأجور موجودةٌ في كل سطر", all(float(x["wages"] or 0) > 0 for x in its), [x["wages"] for x in its])
    check("الضريبة 15% من قبلها", abs(float(d["vat_amount"]) - tx.doc_vat(net)) < 0.005, d)
    sold = {x["work_order_no"]: x["status"] for x in c.execute(
        "SELECT work_order_no, status FROM work_orders WHERE work_order_no IN ('G100','G101','G102')")}
    check("والأطقم خرجت من الخزنة", set(sold.values()) == {"sold"}, sold)
check("الدفتر متوازن", balanced())
check("والشاشة فرغت (والإجمالي معها)", not tab.items and tab.e_total.text() == "" and tab._auto_T == 0)

print("── 7) إجماليٌّ لا يُبلغ بالهللة (الضريبة تُقرَّب مرةً على الفاتورة)")
put_wo(tab, "G103")
set_k(tab, 18)
type_gp(tab, 50)
tab.add_item()
type_total(tab, "1000")
r = tab._auto_res
check("1,000.00 ⇒ الأقرب 999.99 والتنبيه يوضح السبب", r["total"] == 999.99 and "لا يُبلغ بالهللة" in tab.hint.text(),
      (r, tab.hint.text()))
tab.clear()

print("── 8) فاتورتان (الأطقم والإيطالي في وضع «فصل»): المجموع = المكتوب")
put_wo(tab, "G103")
type_gp(tab, 250)
tab.add_item()
put_wo(tab, "00010")
tab.e_reg.setValue(8.25)
app.processEvents()
tab.add_item()
type_total(tab, "7777.77")
check("التوضيح: تصدر فاتورتين", "فاتورتين" in tab.hint.text(), tab.hint.text())
e = post(tab)
check("رُحّلتا بلا خطأ", e == [], e)
dd = last_docs(2)
tot = round(sum(float(x["grand_total"]) for x in dd), 2)
exp = tx.auto_split(7777.77, [(12.0, 3000.0), (8.25, round(8.25 * 250, 2))], groups=["s", "i"])["total"]
check(f"مجموع الفاتورتين = {exp:,.2f} (المكتوب أو أقرب ما يُبلغ)", tot == exp and abs(tot - 7777.77) <= 0.01,
      (tot, exp, [x["grand_total"] for x in dd]))
check("الدفتر متوازن", balanced())

print("── 9) الإدخال اليدوي الحر بوزنٍ كبير وعيار 22 — بالهللة")
tf = new_tab("free")
pick(tf, "auto")
set_k(tf, 22)
tf.e_wo.setText("F-1")
tf.e_reg.setValue(1234.567)
type_gp(tf, 333.33)
check("أُضيف F-1", tf.add_item(), ERRS[-1:])
tf.e_wo.setText("F-2")
set_k(tf, 24)
tf.e_reg.setValue(3.21)
app.processEvents()
check("العيار 24 ⇒ سعر الجرام 363.63", abs(tf.e_gp.value() - 363.63) < 0.006, tf.e_gp.value())
check("أُضيف F-2", tf.add_item(), ERRS[-1:])
type_total(tf, "600000")
r = tf._auto_res
check("الإجمالي 600,000.00", r["total"] == 600000.0 and not r["why"], r)
e = post(tf)
check("رُحّلت بلا خطأ", e == [], e)
d = last_docs()[0]
check("إجمالي الفاتورة المرحّلة 600,000.00 بالهللة", abs(float(d["grand_total"]) - 600000) < 0.005, d)
check("الدفتر متوازن", balanced())

print("── 10) الفاتورة العادية (بلا ضريبة) بالطريقة نفسها")
tp = new_tab("free")
tp.vat_kind.set_plain(True)
app.processEvents()
modes_p = [tp.pricing.mode.itemData(i) for i in range(tp.pricing.mode.count())]
check("العادية: حرة · تلقائية", modes_p == ["wage", "auto"], modes_p)
pick(tp, "auto")
check("عنوان الخانة «إجمالي الفاتورة»",
      tp.total_field.findChild(QtWidgets.QLabel).text() == "إجمالي الفاتورة")
set_k(tp, 18)
tp.e_wo.setText("P-1")
tp.e_reg.setValue(10)
type_gp(tp, 250)
tp.add_item()
type_total(tp, "3000")
r = tp._auto_res
check("بلا ضريبة: الذهب 2,500 والأجور 500 والإجمالي 3,000", (r["gold"], r["wages"], r["vat"], r["total"])
      == (2500.0, 500.0, 0.0, 3000.0), r)
e = post(tp)
d = last_docs()[0]
check("رُحّلت العادية بـ3,000.00", e == [] and abs(float(d["grand_total"]) - 3000) < 0.005
      and float(d["vat_amount"] or 0) == 0, (e, d))

print("── 11) فاتورةٌ قديمة بطريقةٍ حُذفت من القائمة: تُفتح وتُعدَّل")
with db() as c:
    old = tx.create_invoice(c, B, [{"wage_only": False, "work_order_id": None}][:0] or [
        {"work_order_id": c.execute("SELECT id FROM work_orders WHERE work_order_no='00010'").fetchone()[0],
         "weight": 2.0, "gold_price": 200, "karat": 18, "wage_override": 10}],
        D, "t", "gram", gold_price=200, price_karat=18, vat=False)
to = new_tab()
to.load_plain(old["id"])
app.processEvents()
m2 = [to.pricing.mode.itemData(i) for i in range(to.pricing.mode.count())]
check("تُفتح بطريقتها «سعر الجرام + الأجر»", to.pricing.choice() == "gram" and "gram" in m2, m2)
row = [to.tbl.item(0, c).text() for c in (to.C_GP, to.C_RATE, to.C_GV, to.C_NET)]
check("وسطرها كما صدر: 200 · 10 · 400 · 420", row == ["200.00", "10.00", "400.00", "420.00"], row)
to.cancel_edit()
app.processEvents()
m3 = [to.pricing.mode.itemData(i) for i in range(to.pricing.mode.count())]
check("بعد التعديل تعود القائمة: حرة · تلقائية", m3 == ["wage", "auto"], m3)

print("── 12) 5.12.113: الأجر يُكتب فيظهر الوزن — والوزن يُكتب فيظهر الأجر")


def type_rate(t, s):
    t.e_rate.setFocus()
    t.e_rate.selectAll()
    QtTest.QTest.keyClicks(t.e_rate, s)
    app.processEvents()


def type_w(t, s):
    t.e_reg.setFocus()
    t.e_reg.selectAll()
    QtTest.QTest.keyClicks(t.e_reg, s)
    app.processEvents()


a = new_tab("free")
pick(a, "auto")
set_k(a, 18)
a.e_wo.setText("A-1")
type_total(a, "11500")
type_gp(a, 238)
type_rate(a, "12")
# 11500 ÷ 1.15 = 10000 · 10000 ÷ (238 + 12) = 40.00 جم
check("الأجر 12 ⇒ الوزن 40.00 تلقائياً", a.e_reg.value() == 40.0 and a.e_rate.value() == 12.0,
      (a.e_reg.value(), a.e_rate.value()))
check("والتوضيح يبيّن الحساب قبل الإضافة", all(x in a.hint.text() for x in ("10,000.00", "9,520.00", "480.00", "40.00")),
      a.hint.text())
type_rate(a, "17")
check("تغيير الأجر 17 ⇒ الوزن 39.22", a.e_reg.value() == 39.22, a.e_reg.value())
type_gp(a, 233)
check("تغيير سعر الجرام 233 ⇒ الوزن 40.00 والأجر باقٍ", a.e_reg.value() == 40.0 and a.e_rate.value() == 17.0,
      (a.e_reg.value(), a.e_rate.value()))
type_total(a, "5750")
check("تغيير الإجمالي 5,750 ⇒ الوزن 20.00", a.e_reg.value() == 20.0 and a.e_rate.value() == 17.0, a.e_reg.value())
type_w(a, "18")
check("كتابة الوزن 18 ⇒ الأجر 44.78 تلقائياً", a.e_rate.value() == 44.78 and a.e_reg.value() == 18.0,
      (a.e_rate.value(), a.e_reg.value()))
type_rate(a, "17")
set_k(a, 21)
check("العيار 21: الوزن نفسه بعياره 17.14 والأجر 19.83 وسعر الجرام 271.83",
      (a.e_reg.value(), a.e_rate.value(), a.e_gp.value()) == (17.14, 19.83, 271.83),
      (a.e_reg.value(), a.e_rate.value(), a.e_gp.value()))
set_k(a, 18)
check("والعودة إلى 18 كما كان", (a.e_reg.value(), a.e_rate.value(), a.e_gp.value()) == (20.0, 17.0, 233.0),
      (a.e_reg.value(), a.e_rate.value(), a.e_gp.value()))
type_total(a, "7777.77")
check("أُضيف السطر", a.add_item() and len(a.items) == 1, ERRS[-1:])
r = a._auto_res
row = [a.tbl.item(0, c).text() for c in (a.C_RATE, a.C_INCL)]
check("الجدول: الأجر 17.00 كما كُتب والإجمالي 7,777.77 بالهللة", row[0] == "17.00" and r["total"] == 7777.77
      and a.totals.text(a.totals.c_total) == "7,777.77", (row, r))
type_total(a, "11500")
check("تغيير الإجمالي بعد الإضافة ⇒ وزن السطر يتبعه والأجر ثابت", abs(a.items[0]["w18"] - 40) < 1e-6
      and abs(a.items[0]["wage18"] - 17) < 1e-6, a.items)
a.e_wo.setText("A-2")
type_w(a, "15")
check("سطرٌ ثانٍ بوزنه 15: أجره أجر الفاتورة 17", a.e_rate.value() == 17.0, a.e_rate.value())
a.add_item()
check("والأول صار 25 (المجموع 40) والإجمالي باقٍ", [round(x["w18"], 2) for x in a.items] == [25.0, 15.0]
      and a._auto_res["total"] == 11500.0 and all(abs(x["wage18"] - 17) < 1e-6 for x in a.items), a.items)
a.e_wo.setText("A-3")
type_rate(a, "17")
n0 = len(ERRS)
check("ولا يُضاف سطرٌ بلا وزنٍ باقٍ — برسالةٍ واضحة", not a.add_item() and "تستوعب الإجمالي" in ERRS[-1], ERRS[n0:])
a._clear_entry()
a._edit(0)
check("تصحيح السطر المحسوب: يعود أجره ووزنه", (a.e_reg.value(), a.e_rate.value()) == (25.0, 17.0),
      (a.e_reg.value(), a.e_rate.value()))
type_rate(a, "12")                        # 10000 ÷ 245 = 40.8163 − 15
check("وتغيير أجره ⇒ وزنه 25.82", a.e_reg.value() == 25.82, a.e_reg.value())
a.add_item()
e = post(a)
d = last_docs()[0]
with db(readonly=True) as c:
    its = [dict(x) for x in c.execute("SELECT * FROM tax_free_lines WHERE invoice_id=?", (d["id"],))]
check("رُحّلت بالإجمالي المكتوب 11,500.00", e == [] and abs(float(d["grand_total"]) - 11500) < 0.005, (e, d))
check("وقيمة الذهب + الأجور = قبل الضريبة 10,000.00", abs(sum(float(x["gold_value"] or 0) + float(x["wages"] or 0)
      for x in its) - 10000) < 0.005, its)
check("والدفتر متوازن", balanced())
check("والشاشة فرغت", a.e_reg.value() == 0 and a.e_rate.value() == 0 and a._auto_by == "" and not a.items)

type_rate(a, "20")
check("الأجر قبل الإجمالي: ينتظره", a.e_reg.value() == 0 and a.e_rate.value() == 20.0, a.e_reg.value())
type_gp(a, 230)
type_total(a, "2875")
check("ثم يظهر الوزن 10.00 فور كتابته", a.e_reg.value() == 10.0, a.e_reg.value())
a.clear()

v = new_tab("vault")
pick(v, "auto")
set_k(v, 18)
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "G200", "gold": 10, "small_stones": 0, "big_stones": 0, "wage_per_gram": 12}], D, "t")
type_gp(v, 250)
type_total(v, "3105")                     # 2700 قبل الضريبة
put_wo(v, "G200")
check("من الخزنة: وزن الباركود 10 ⇒ الأجر 20.00", (v.e_reg.value(), v.e_rate.value()) == (10.0, 20.0),
      (v.e_reg.value(), v.e_rate.value()))
type_rate(v, "12")
n0 = len(ERRS)
check("أجرٌ أقل ⇒ وزنٌ يزيد على الطقم: لا يُضاف وبرسالةٍ واضحة", v.e_reg.value() == 10.31
      and not v.add_item() and "المحسوب من الأجر" in ERRS[-1], (v.e_reg.value(), ERRS[n0:]))
type_rate(v, "50")
check("وأجرٌ أعلى ⇒ جزءٌ من الطقم 9.00", v.e_reg.value() == 9.0 and v.add_item(), v.e_reg.value())
e = post(v)
d = last_docs()[0]
check("رُحّلت 3,105.00 وبقي في الطقم 1 جم", e == [] and abs(float(d["grand_total"]) - 3105) < 0.005 and balanced(),
      (e, d))
put_wo(v, "00010")
type_gp(v, 250)
type_total(v, "2990")                     # 2600 ÷ 260
type_rate(v, "10")
check("00010 بلا وزن: الأجر 10 ⇒ الوزن 10.00", v.e_reg.value() == 10.0 and v.add_item(), (v.e_reg.value(), ERRS[-1:]))
e = post(v)
check("رُحّلت", e == [] and abs(float(last_docs()[0]["grand_total"]) - 2990) < 0.005, e)
pick(v, "wage")
check("و«حرة» كما هي: الوزن والأجر لا يتبع أحدهما الآخر", v.e_net.isVisibleTo(v) and v.disc_field.isVisibleTo(v))
put_wo(v, "G200")
type_rate(v, "33")
check("كتابة الأجر في «حرة» لا تغيّر الوزن", v.e_reg.value() == 1.0, v.e_reg.value())
v.clear()

import random  # noqa: E402

rnd = random.Random(113)
bad = []
z = new_tab("free")
pick(z, "auto")
for n in range(120):
    z.clear()
    k = rnd.choice((18, 21, 22, 24))
    set_k(z, k)
    T = round(rnd.uniform(300, 90000), 2)
    type_gp(z, round(rnd.uniform(200, 520), 2))
    z.e_total.setText(str(T))
    z._total_edited(str(T))
    z.e_wo.setText("R")
    rate = round(rnd.uniform(3, 60), 2)
    z.e_rate.setValue(rate)
    if not z.add_item():
        bad.append((T, k, rate, ERRS[-1]))
        continue
    r = z._auto_res
    want = tx.incl_doc_net(T)
    want = round(want + tx.doc_vat(want), 2)
    got = float(z.tbl.item(0, z.C_RATE).text().replace(",", ""))
    if r["why"] or r["total"] != want or abs(got - rate) > 0.0101:
        bad.append((T, k, rate, got, r))
check("120 فاتورة عشوائية: الإجمالي بالهللة والأجر كما كُتب", not bad, bad[:3])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
