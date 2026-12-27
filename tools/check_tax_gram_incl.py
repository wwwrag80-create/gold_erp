"""5.12.110: المبيعات الضريبية — «سعر الجرام + الأجر شامل الضريبة».

    python3 tools/check_tax_gram_incl.py

يُكتب إجمالي السطر شاملاً الضريبة وسعر الجرام — والنظام يُظهر الوزن (من
الباركود) وقيمة الذهب والأجور والأجر للجرام تلقائياً، فيطابق السطر الإجمالي
المكتوب بالهللة. والإجمالي ثابتٌ كما كُتب: تغيير سعر الجرام أو الوزن يُعيد
حساب الأجور لا الإجمالي، وبأي ترتيبٍ كُتبا.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="gramincl_")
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
        {"wo_no": "G101", "gold": 20, "small_stones": 0, "big_stones": 0, "wage_per_gram": 12}], D, "t")

USER = {"username": "t", "role": "admin"}
import ui.tax_sets_sales as _ss  # noqa: E402
import ui.tax_purchases_screen as _ps  # noqa: E402
from ui import tax_trade_kit as tk  # noqa: E402
ERRS, INFOS = [], []
_ss.err = lambda *a, **k: ERRS.append(str(a[1:]))
for nm in ("info", "posted", "ask", "confirm_post"):
    if hasattr(_ss, nm):
        setattr(_ss, nm, lambda *a, **k: INFOS.append(a[1:]) or True)

tab = _ss.SetsInvoiceTab(USER)
tab.reload()
tab.resize(1300, 800)
tab.show()
app.processEvents()
modes = [tab.pricing.mode.itemData(i) for i in range(tab.pricing.mode.count())]
check("المبيعات الضريبية: «سعر الجرام + الأجر شامل الضريبة» في طرق التسعير", "gram_incl" in modes, modes)
labels = [tab.pricing.mode.itemText(i) for i in range(tab.pricing.mode.count())]
check("واسمها واضح", "سعر الجرام + الأجر شامل الضريبة — بالريال" in labels, labels)
pt = _ps.PurchaseInvoiceTab(USER)
pmodes = [pt.pricing.mode.itemData(i) for i in range(pt.pricing.mode.count())]
check("المشتريات الضريبية كما هي (بلا الطريقة الجديدة)", "gram_incl" not in pmodes, pmodes)

tab.src_mode.set_mode("vault")
app.processEvents()
tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("gram_incl"))
app.processEvents()
check("الطريقة: بالريال وسعر الجرام ظاهر", tab.pricing.is_riyal() and tab.e_gp.isVisibleTo(tab)
      and tab.pricing.pricing() == "gram")


def put_wo(no):
    tab.e_wo.setText(no)
    tab._lookup()
    app.processEvents()


def type_total(s):
    tab.e_net.setFocus()
    tab.e_net.selectAll()
    QtTest.QTest.keyClicks(tab.e_net, s)
    app.processEvents()
    tab.e_rate.setFocus()          # يخرج من الخانة
    app.processEvents()


print("── 1) الإجمالي أولاً ثم سعر الجرام")
tk.set_karat(tab.e_karat, 18)
put_wo("G100")
check("الوزن من الباركود تلقائياً: 10", abs(tab.e_reg.value() - 10) < 0.001, tab.e_reg.value())
type_total("3450")
check("بلا سعر جرامٍ بعد: تنبيهٌ بكتابته", "سعر الجرام" in tab.e_net.toolTip(), tab.e_net.toolTip())
tab.e_gp.setValue(250)
app.processEvents()
# 3450 ÷ 1.15 = 3000 · الذهب 10 × 250 = 2500 · الأجور 500 = 50/جم
check("سعر الجرام 250 ⇒ الأجر 50/جم تلقائياً", abs(tab.e_rate.value() - 50) < 0.001, tab.e_rate.value())
check("والإجمالي باقٍ كما كُتب 3,450.00 والضريبة 450.00",
      tab.e_net.text() == "3,450.00" and tab.e_vat.text() == "450.00", (tab.e_net.text(), tab.e_vat.text()))
check("والتوضيح: قيمة الذهب 2,500.00 + الأجور 500.00", "2,500.00" in tab.e_net.toolTip()
      and "500.00" in tab.e_net.toolTip(), tab.e_net.toolTip())
tab.e_gp.setValue(260)
app.processEvents()
check("تغيير سعر الجرام 260 ⇒ الأجر 40/جم والإجمالي ثابت", abs(tab.e_rate.value() - 40) < 0.001
      and tab.e_net.text() == "3,450.00", (tab.e_rate.value(), tab.e_net.text()))
check("أُضيف السطر", tab.add_item() and len(tab.items) == 1, ERRS)
row = [tab.tbl.item(0, c).text() for c in (tab.C_GP, tab.C_RATE, tab.C_GV, tab.C_NET, tab.C_VAT, tab.C_INCL)]
check("الجدول: سعر الجرام 260 · الأجر 40 · الذهب 2,600 · قبل الضريبة 3,000 · 450 · 3,450",
      row == ["260.00", "40.00", "2,600.00", "3,000.00", "450.00", "3,450.00"], row)

print("── 2) سعر الجرام أولاً ثم الإجمالي — بعيار 21")
tk.set_karat(tab.e_karat, 21)
put_wo("G101")
tab.e_gp.setValue(300)
app.processEvents()
type_total("7000")
# الوزن 20 (مكافئ 18) = 17.142857 بعيار 21 · الذهب 17.142857 × 300 = 5142.86
# 7000 ÷ 1.15 = 6086.96 ⇒ الأجور 944.10
net = tx.incl_doc_net(7000)
gv = round(20 * 18 / 21 * 300, 2)
check("الأجر للجرام = (قبل الضريبة − قيمة الذهب) ÷ الوزن", abs(tab._wage18 * 20 - (net - gv)) < 0.01,
      (tab._wage18, net, gv))
check("أُضيف السطر الثاني", tab.add_item() and len(tab.items) == 2, ERRS)
check("مجموع الأسطر شاملاً الضريبة = 10,450.00 بالهللة",
      abs(tab.totals.__dict__.get("_grand", 0) - 10450) < 0.001 or
      abs(sum(float(it["incl"]) for it in tab.items) - 10450) < 0.001)

print("── 3) مبلغٌ لا يغطي قيمة الذهب")
tk.set_karat(tab.e_karat, 18)
tab.e_wo.setText("Z-9")
tab._wo = {"id": None, "work_order_no": "Z-9", "bulk": False}
tab._avail18 = 0.0
tab.e_reg.setValue(10)
tab.e_gp.setValue(250)
app.processEvents()
type_total("1000")
check("تنبيه: المبلغ أقل من قيمة الذهب — لا أجرٌ سالب", "أقل من قيمة الذهب" in tab.e_net.toolTip(),
      tab.e_net.toolTip())
n0 = len(ERRS)
check("ولا يُضاف", not tab.add_item() and len(tab.items) == 2 and len(ERRS) == n0 + 1, ERRS)
tab._clear_entry()

print("── 4) الترحيل — الفاتورة = المكتوب")
i = tab.customer.findData(B)
tab.customer.setCurrentIndex(i)
app.processEvents()
n_err = len(ERRS)
tab.post()
app.processEvents()
check("رُحّلت بلا خطأ", len(ERRS) == n_err, ERRS[n_err:])
with db(readonly=True) as c:
    r = c.execute("SELECT * FROM invoices WHERE is_deleted=0 ORDER BY id DESC LIMIT 1").fetchone()
    check("إجمالي الفاتورة = 10,450.00 بالهللة", r is not None and abs(float(r["grand_total"]) - 10450) < 0.005,
          dict(r) if r else None)
    check("وضريبتها = 15% من صافيها", r is not None and abs(float(r["vat_amount"]) - tx.doc_vat(
        round(float(r["grand_total"]) - float(r["vat_amount"]), 2))) < 0.005, dict(r) if r else None)
    sold = {x["work_order_no"]: x["status"] for x in c.execute(
        "SELECT work_order_no, status FROM work_orders WHERE work_order_no IN ('G100','G101')")}
    check("والطقمان خرجا من الخزنة", sold == {"G100": "sold", "G101": "sold"}, sold)
    g = c.execute("SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3) g, ROUND(SUM(cash_debit)-SUM(cash_credit),2) m"
                  " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    check("الدفتر متوازن ذهباً ونقداً", abs(g["g"] or 0) < 0.001 and abs(g["m"] or 0) < 0.01, dict(g))

print("── 5) التبديل بين الطرق لا يُفسد الأجر")
tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("wage"))
app.processEvents()
put_wo("G100")
w_wage = tab._wage18
tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("gram_incl"))
app.processEvents()
check("«الأجر فقط» ← «سعر الجرام + الأجر شامل»: الأجر للجرام صافٍ كما هو", abs(tab._wage18 - w_wage) < 1e-6,
      (tab._wage18, w_wage))
tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("wage_incl"))
app.processEvents()
check("← «الأجر شامل الضريبة»: يصير شاملاً (× 1.15)", abs(tab._wage18 - w_wage * 1.15) < 1e-6,
      (tab._wage18, w_wage))
tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("gram_incl"))
app.processEvents()
check("← «سعر الجرام + الأجر شامل»: يعود صافياً", abs(tab._wage18 - w_wage) < 1e-6, (tab._wage18, w_wage))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
