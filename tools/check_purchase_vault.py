"""5.12.110: شاشة المشتريات ومرتجعها — الطقم يدخل الخزنة ببياناته ويخرج.

    python3 tools/check_purchase_vault.py

كما يعمل المستخدم في الشاشة نفسها: باركودٌ جديد في «فاتورة مشتريات» بوزنه
وفصوصه وأحجاره وأجره وموديله ⇐ بعد الحفظ في الخزنة بهذه البيانات كلها، وحساب
الذهب المشغول = الخزنة. ثم «مرتجع مشتريات» بالباركود نفسه ⇐ تظهر بياناته
وحدها في سطر الإدخال، وبعد الحفظ يخرج من الخزنة. وطقمٌ بِعناه ثم اشتريناه
يعود للخزنة ببياناته.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="purvault_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices, stock_guard  # noqa: E402
from models.entities import add_entity  # noqa: E402
import ui.sales_screen as ss  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


E = []
ss.err = lambda p, e, *a, **k: E.append(str(e))
ss.ask = lambda *a, **k: True
ss.info = lambda *a, **k: None
ss.confirm_post = lambda *a, **k: True
ss.posted = lambda *a, **k: None
D = "2026-12-01"
with db() as c:
    cus = add_entity(c, "محل الياسمين", "customer", username="t")
    sup = add_entity(c, "مورد الأطقم", "supplier", vat_number="300000000000003", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "7001", "model_no": "M-5", "gold": 8, "small_stones": 0.4, "big_stones": 0.6,
         "wage_per_gram": 11}], D, "t")
    invoices.create_sale(c, cus, [{"work_order_id": inventory.get_wo_by_no(c, "7001")["id"]}], D, "t",
                         apply_vat=False)
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin", "role_local": "accountant"}


def wo(no):
    with db(readonly=True) as c:
        return dict(inventory.get_wo_by_no(c, no) or {})


def vault():
    with db(readonly=True) as c:
        return stock_guard.worked(c)


p = pis.PurchaseInvoicesScreen(U)
p.resize(1400, 860)
p.show()
p.refresh()
app.processEvents()
p.date.setDate(p.date.date().fromString(D, "yyyy-MM-dd"))
p.customer.setCurrentIndex(p.customer.findData(sup))
BUY = p.kind.findData("sale_return")
RET = p.kind.findData("sale")
for i in range(p.line_karat.count()):
    if int(p.line_karat.itemData(i) or 0) == 18:
        p.line_karat.setCurrentIndex(i)


def type_no(no):
    p.barcode.setFocus()
    p.barcode.setText(no)
    p._wo_lookup()
    app.processEvents()


def save():
    n = len(E)
    p.customer.setCurrentIndex(p.customer.findData(sup))
    p.save()
    app.processEvents()
    return E[n:]


print("── 1) فاتورة مشتريات بباركودٍ جديد")
v0 = vault()
p.kind.setCurrentIndex(BUY)
app.processEvents()
type_no("P-900")
p.model_no.setCurrentText("M-77")
p.line_gold.setValue(12)
p.line_small.setValue(0.5)
p.line_big.setValue(1)
p.line_wage.setValue(20)
app.processEvents()
REG = round(p.line_reg.value(), 3)          # المقيد كما تحسبه الشاشة من مكوّناته
check("المقيد يُحسب من المكوّنات (12 + الفصوص والأحجار بنسبة الخصم)", REG > 12, REG)
p.add_item()
app.processEvents()
check("أُضيف السطر", len(p.items) == 1 and not E, E)
errs = save()
check("حُفظت بلا خطأ", not errs, errs)
w = wo("P-900")
check("الطقم في الخزنة", w.get("status") == "in_stock", w.get("status"))
check(f"ببياناته: الذهب 12 · فصوص 0.5 · أحجار 1 · المقيد {REG}",
      (round(w.get("gold_weight", 0), 3), round(w.get("small_stones", 0), 3), round(w.get("big_stones", 0), 3),
       round(w.get("registered_weight", 0), 3)) == (12, 0.5, 1, REG), w)
check("وأجره 20 للجرام وموديله M-77", abs(float(w.get("wage_per_gram") or 0) - 20) < 0.001
      and w.get("model_no") == "M-77", (w.get("wage_per_gram"), w.get("model_no")))
v1 = vault()
check(f"الخزنة زادت {REG} والذهب المشغول = الخزنة", abs(v1["stock"] - v0["stock"] - REG) < 0.001
      and abs(v1["diff"]) < 0.001, (v0, v1))

print("── 2) مرتجع مشتريات بالباركود نفسه")
p.kind.setCurrentIndex(RET)
app.processEvents()
type_no("P-900")
check(f"تظهر بياناته في سطر الإدخال: 12 · 0.5 · 1 · {REG} · M-77",
      (round(p.line_gold.value(), 3), round(p.line_small.value(), 3), round(p.line_big.value(), 3),
       round(p.line_reg.value(), 3), p.model_no.currentText()) == (12, 0.5, 1, REG, "M-77"),
      (p.line_gold.value(), p.line_small.value(), p.line_big.value(), p.line_reg.value(),
       p.model_no.currentText()))
p.add_item()
app.processEvents()
check("أُضيف السطر بوزنه", len(p.items) == 1 and abs(float(p.items[0].get("weight") or 0) - REG) < 0.001,
      (p.items, E))
errs = save()
check("حُفظ المرتجع بلا خطأ", not errs, errs)
w = wo("P-900")
check("الطقم خرج من الخزنة", w.get("status") != "in_stock", w.get("status"))
v2 = vault()
check("والخزنة عادت كما كانت والذهب المشغول = الخزنة", abs(v2["stock"] - v0["stock"]) < 0.001
      and abs(v2["diff"]) < 0.001, (v0, v2))

print("── 3) طقمٌ بِعناه ثم اشتريناه من مورد")
p.kind.setCurrentIndex(BUY)
app.processEvents()
type_no("7001")
check("تظهر بياناته: 8 · 0.4 · 0.6 · M-5",
      (round(p.line_gold.value(), 3), round(p.line_small.value(), 3), round(p.line_big.value(), 3),
       p.model_no.currentText()) == (8, 0.4, 0.6, "M-5"),
      (p.line_gold.value(), p.line_small.value(), p.line_big.value(), p.model_no.currentText()))
p.add_item()
app.processEvents()
errs = save()
check("حُفظت", not errs, errs)
w = wo("7001")
check("عاد للخزنة بوزنه 8.7 وموديله", w.get("status") == "in_stock"
      and abs(float(w.get("registered_weight") or 0) - 8.7) < 0.001 and w.get("model_no") == "M-5", w)
v3 = vault()
check("الذهب المشغول = الخزنة", abs(v3["diff"]) < 0.001, v3)

print("── 4) المشتريات الضريبية ومرتجعها (شاشة المشتريات الضريبية)")
from models import set_purchases  # noqa: E402
with db() as c:
    sp = set_purchases.create_purchase(c, sup, D, "SUP-77", [
        {"wo_no": "T-500", "model_no": "M-9", "registered": 7.5, "standing": 7.5, "karat": 18,
         "wage": 6}], "t")
w = wo("T-500")
check("الطقم T-500 دخل الخزنة بوزنه 7.5 وموديله M-9", w.get("status") == "in_stock"
      and abs(float(w.get("registered_weight") or 0) - 7.5) < 0.001 and w.get("model_no") == "M-9", w)
with db(readonly=True) as c:
    lines = set_purchases.returnable(c, sp["id"] if isinstance(sp, dict) else sp)
check("ويظهر في مرتجعها ببياناته", any(str(x.get("wo_no") or x.get("work_order_no")) == "T-500"
                                      for x in lines), lines)
with db() as c:
    set_purchases.create_return(c, sp["id"] if isinstance(sp, dict) else sp, D,
                                [{"line_id": lines[0]["line_id"]}], "تالف", "t")
w = wo("T-500")
check("ومرتجعها يُخرجه من الخزنة", w.get("status") != "in_stock", w.get("status"))
check("الذهب المشغول = الخزنة", abs(vault()["diff"]) < 0.001, vault())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
