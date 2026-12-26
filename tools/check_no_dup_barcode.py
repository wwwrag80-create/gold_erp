# -*- coding: utf-8 -*-
"""رقم التشغيل (الباركود) لا يتكرّر في جدول الفاتورة — إلا 0010 و00010.

طلب صاحب المحل (5.12.99): في «المبيعات والمرتجعات» و«المشتريات
والمرتجعات» لا يظهر الرقم نفسه مرتين في الجدول، والرقمان التجميعيان
0010 و00010 يتكرّران كالعادة (رصيدٌ وزني يُباع منه مراراً).

يُفحص كما يكتب المستخدم: بالرقم نفسه، وبمسافات، وبأرقامٍ عربية، وعند
تعديل فاتورة، وفي نوعي «عميل» و«محلات» (البيع المباشر بلا وارد)، وفي
المرتجع لرقمٍ غير مسجّل — ثم الحارس الأخير عند الحفظ نفسه.

    python tools/check_no_dup_barcode.py
"""
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="nodup_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = "on"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import plan  # noqa: E402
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
D = "2026-12-01"
with db() as c:
    cus = add_entity(c, "عميل", "customer", username="t")
    sup = add_entity(c, "مورد", "supplier", vat_number="300000000000003",
                     username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}
        for n in ("5501", "5502", "5503")], D, "t")
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}


def nos(scr):
    return [i["wo"]["work_order_no"] for i in scr.items
            if not i.get("wage_only")]


def add(scr, no, reg=0.0):
    scr.barcode.setText(no)
    if reg:
        scr.line_reg.setValue(reg)
        scr.line_gold.setValue(reg)
    scr.add_item()
    app.processEvents()


def reset(scr):
    scr.items = []
    scr.render_items()
    E.clear()


def rows_in_table(scr):
    """صفوف البنود في الجدول — بلا صفّ «الإجمالي» الأخير."""
    t = scr.items_table
    return sum(1 for r in range(t.rowCount())
               if "الإجمالي" not in " ".join(
                   (t.item(r, c).text() if t.item(r, c) else "")
                   for c in range(t.columnCount())))


s = ss.SalesScreen(U)
s.show()
s.date.setDate(s.date.date().fromString(D, "yyyy-MM-dd"))
s.customer.setCurrentIndex(s.customer.findData(cus))

print("── 1) المبيعات والمرتجعات — بيع")
s.kind.setCurrentIndex(s.kind.findData("sale"))
reset(s)
add(s, "5501")
add(s, "5501")
check("الرقم نفسه مرتين: سطرٌ واحد ورسالةٌ «مضاف مسبقاً»",
      nos(s) == ["5501"] and E and "مضاف مسبقاً" in E[-1], (nos(s), E))
add(s, " 5501 ")
add(s, "٥٥٠١")
check("وبمسافاتٍ أو بأرقامٍ عربية: لا يتكرّر", nos(s) == ["5501"], nos(s))
add(s, "5502")
check("ورقمٌ آخر يُضاف عادي", nos(s) == ["5501", "5502"], nos(s))
check("الجدول يعرض سطرين فقط (ثم صفّ الإجمالي)", rows_in_table(s) == 2, rows_in_table(s))
reset(s)
for _ in range(3):
    add(s, "0010", 2)
for _ in range(2):
    add(s, "00010", 1.5)
check("0010 و00010 يتكرّران كالعادة (3 + 2)",
      nos(s) == ["0010"] * 3 + ["00010"] * 2 and not E, (nos(s), E))

print("── 2) المبيعات والمرتجعات — مرتجع")
s.kind.setCurrentIndex(s.kind.findData("sale_return"))
reset(s)
add(s, "7777", 5)
add(s, "7777", 5)
check("مرتجع رقمٍ غير مسجّل مرتين: سطرٌ واحد", nos(s) == ["7777"], nos(s))
for _ in range(2):
    add(s, "0010", 1)
check("ومرتجع 0010 يتكرّر", nos(s) == ["7777", "0010", "0010"], nos(s))
reset(s)

print("── 3) تعديل فاتورةٍ قائمة")
s.kind.setCurrentIndex(s.kind.findData("sale"))
reset(s)
add(s, "5501")
add(s, "5502")
s.save()
app.processEvents()
with db(readonly=True) as c:
    iid = c.execute("SELECT MAX(id) FROM invoices WHERE is_deleted=0"
                    ).fetchone()[0]
s.load_invoice(iid)
app.processEvents()
n0 = list(nos(s))
add(s, "5502")
check("رقمٌ في الفاتورة المفتوحة للتعديل لا يُضاف ثانيةً",
      nos(s) == n0 and sorted(n0) == ["5501", "5502"], (n0, nos(s)))
s.clear_items()
s.editing_id = None
reset(s)

print("── 4) «عميل» و«محلات»: البيع المباشر بلا وارد")
for kind in ("customer", "shop"):
    plan.set_current({"plan_type": kind,
                      "screens": list(plan.PRESETS[plan.CUSTOMER])})
    s.kind.setCurrentIndex(s.kind.findData("sale"))
    reset(s)
    no = "9100" if kind == "customer" else "9200"
    add(s, no, 4)
    add(s, no, 4)
    check(f"«{kind}»: رقمٌ جديد يُكتب مرتين — سطرٌ واحد",
          nos(s) == [no], (nos(s), E))
    reset(s)
plan.set_current(None)

print("── 5) المشتريات والمرتجعات")
p = pis.PurchaseInvoicesScreen(U)
p.show()
p.date.setDate(p.date.date().fromString(D, "yyyy-MM-dd"))
p.customer.setCurrentIndex(p.customer.findData(sup))
buy = next(p.kind.itemData(i) for i in range(p.kind.count())
           if p.kind.itemText(i) == "فاتورة مشتريات")
ret = next(p.kind.itemData(i) for i in range(p.kind.count())
           if p.kind.itemText(i) == "مرتجع مشتريات")
p.kind.setCurrentIndex(p.kind.findData(buy))
reset(p)
add(p, "8801", 6)
add(p, "8801", 6)
add(p, "٨٨٠١", 6)
check("شراء رقمٍ مرتين (وبأرقامٍ عربية): سطرٌ واحد",
      nos(p) == ["8801"], (nos(p), E))
for _ in range(2):
    add(p, "00010", 3)
check("و00010 يتكرّر في الشراء", nos(p) == ["8801", "00010", "00010"],
      nos(p))
p.kind.setCurrentIndex(p.kind.findData(ret))
reset(p)
add(p, "5503")
add(p, "5503")
check("مرتجع مشتريات لرقمٍ في الخزنة مرتين: سطرٌ واحد",
      nos(p) == ["5503"], (nos(p), E))
reset(p)

print("── 6) الحارس الأخير عند الحفظ")
with db() as c:
    wo = inventory.get_wo_by_no(c, "5503")
    try:
        invoices.create_sale(c, cus, [
            {"work_order_id": wo["id"], "weight": 5, "wage": 1},
            {"work_order_id": wo["id"], "weight": 5, "wage": 1}], D, "t")
        check("فاتورةٌ فيها الطقم نفسه مرتين تُرفض", False)
    except ValueError as e:
        check("فاتورةٌ فيها الطقم نفسه مرتين تُرفض", "مكرّر" in str(e), e)
    b = inventory.get_or_create_bulk_wo(c, "t", "0010")
    try:
        invoices.create_sale(c, cus, [
            {"work_order_id": b["id"], "weight": 1, "wage": 1},
            {"work_order_id": b["id"], "weight": 1, "wage": 1}], D, "t")
        check("و0010 مرتين في فاتورةٍ واحدة يُقبل", True)
    except ValueError as e:
        check("و0010 مرتين في فاتورةٍ واحدة يُقبل", False, e)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
os._exit(1 if BAD else 0)
