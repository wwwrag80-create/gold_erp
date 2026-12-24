# -*- coding: utf-8 -*-
"""طلبات الموديلات: من ينتظر الموديل يظهر اسمه، ومن أخذه خرج (5.12.97).

    python3 tools/check_model_orders.py

طلب صاحب النظام: «أول ما أضيف السطر في الوارد أو المبيعات أو المرتجع يظهر
إشعارٌ بسيط أصفر بالأعلى: هذا طلب، باسم الشخص — وإن كانوا أكثر من واحد
يظهرون كلهم — وإذا أخذ الموديل الذي طلبه لا يظهر ويُعتبر تم تسليمه».
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="orders_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import datetime  # noqa: E402
import sqlite3  # noqa: E402

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import doc_delete, entities, inventory as inv, invoices  # noqa
from models import model_orders as mo  # noqa: E402

OK, BAD = [], []
ASKED = []                       # رسالةٌ معترضة تُسجَّل ولا توقف الفحص


def _box(self, *a):
    ASKED.append(self.text())
    return QtWidgets.QMessageBox.Ok


QtWidgets.QMessageBox.exec_ = _box
QtWidgets.QDialog.exec_ = lambda self: (ASKED.append(self.windowTitle()), 0)[1]


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def row(no, model, g=10):
    return {"wo_no": no, "model_no": model, "gold": g, "small_stones": 0,
            "big_stones": 0, "discount_rate": 0.5, "wage_per_gram": 20,
            "karat": 18}


def names(c, model, **kw):
    return [(p["name"], p["left"]) for p in mo.waiting(c, model, **kw)]


def st(oid):
    with db() as c:
        o = mo.get_order(c, oid)
        return o["status"], o["delivered"]


def sale(ent, *nos):
    with db() as c:
        return invoices.create_sale(
            c, ent, [{"work_order_id": W[n]} for n in nos], D, "t",
            apply_vat=False)["id"]


with db() as c:
    inv.create_work_orders_batch(
        c, [row(f"9{i:02d}", "A12" if i < 9 else "b7") for i in range(1, 13)],
        D, "t")
    ALI = entities.add_entity(c, "أحمد العلي", "customer", username="t")
    SAL = entities.add_entity(c, "سالم", "customer", username="t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}

print("── 1) من ينتظر الموديل")
old = sale(ALI, "901")                       # أخذه قبل أن يطلب شيئاً
with db() as c:
    O1 = mo.save_order(c, "أحمد العلي", [{"model": "A12", "qty": 2},
                                         {"model": "B7", "qty": 1}], "t",
                       entity_id=ALI)["id"]
    O2 = mo.save_order(c, "سالم ", [{"model": "a١٢", "qty": 1}], "t")["id"]
    check("الاثنان ينتظرانه — بأي شكلٍ كُتب رقمه، والأقدم طلباً أولاً",
          names(c, "A12") == [("أحمد العلي", 2), ("سالم", 1)],
          names(c, "A12"))
    check("النص: «هذا طلب» بأسمائهم وعدد كلٍّ والموديل",
          mo.waiting_text("A12", mo.waiting(c, "A12"))
          == "هذا طلب: أحمد العلي (2) · سالم — الموديل A12",
          mo.waiting_text("A12", mo.waiting(c, "A12")))
    check("موديلٌ لم يطلبه أحد أو بلا موديل: لا شيء",
          names(c, "Z9") == [] and names(c, "") == []
          and mo.waiting_text("Z9", []) == "")
check("ما أخذه قبل الطلب ليس تسليماً له", st(O1) == ("open", 0), st(O1))

print("── 2) أخذ ما طلب ← خرج اسمه وصار الطلب مُسلَّماً وحده")
s1 = sale(ALI, "902")
with db() as c:
    check("أخذ واحدةً من اثنتين: يبقى له واحدة",
          names(c, "A12") == [("أحمد العلي", 1), ("سالم", 1)],
          names(c, "A12"))
s2 = sale(SAL, "903")
with db() as c:
    check("وسالم أخذ طلبه (اسمه مكتوبٌ باليد بلا بطاقة): خرج من الإشعار",
          names(c, "A12") == [("أحمد العلي", 1)], names(c, "A12"))
check("وطلبه «مُسلَّم» وحده", st(O2) == ("done", 1), st(O2))
s3 = sale(ALI, "904", "909")
with db() as c:
    check("وأحمد أخذ باقي طلبه كلّه: لا إشعار لأحد",
          names(c, "A12") == [] and names(c, "B7") == [])
    check("قائمة «مفتوح» فارغة و«مُسلَّم» فيها الاثنان، والعدد على الزر صفر",
          mo.list_orders(c, "open") == [] and mo.count_open(c) == 0
          and {r["id"] for r in mo.list_orders(c, "done")} == {O1, O2}
          and mo.production(c) == [] and mo.open_for_customer(c, ALI) == [])

print("── 3) تعديل الفاتورة وحذفها ومرتجعها")
with db() as c:
    doc_delete.delete(c, c.execute("SELECT entry_id FROM invoices WHERE id=?",
                                   (s3,)).fetchone()[0], "t")
    check("حُذفت فاتورته: عاد ينتظر", names(c, "A12") == [("أحمد العلي", 1)]
          and names(c, "B7") == [("أحمد العلي", 1)], names(c, "A12"))
check("والطلب مفتوحٌ من جديد", st(O1) == ("open", 1), st(O1))
with db() as c:
    cart = [{"work_order_id": W["902"]}, {"work_order_id": W["904"]},
            {"work_order_id": W["909"]}]
    invoices.update_invoice(c, s1, cart, "t")
check("أُضيف الباقي إلى فاتورةٍ قائمة بالتعديل: مُسلَّم",
      st(O1) == ("done", 3), st(O1))
with db() as c:
    invoices.create_sale_return(c, ALI, [{"work_order_id": W["904"]}], D,
                                "t", apply_vat=False)
check("أرجع قطعةً بعد تسلّمها: طلبه يبقى مُسلَّماً", st(O1) == ("done", 3))
with db() as c:
    O3 = mo.save_order(c, "سالم", [{"model": "A12", "qty": 1}], "t",
                       entity_id=SAL)["id"]
    check("دخلت القطعة بالمرتجع وسالم طلب من جديد: يظهر اسمه",
          names(c, "A12") == [("سالم", 1)], names(c, "A12"))
    check("سطرٌ سابقٌ له في الفاتورة نفسها يُحسب فلا يُنبَّه عمّا في يده",
          names(c, "A12", entity_id=SAL, taking=1) == []
          and names(c, "A12", entity_id=ALI, taking=1) == [("سالم", 1)])

print("── 4) التسليم باليد · إعادة الفتح · الإلغاء · التعديل")
with db() as c:
    mo.set_status(c, O3, "done", "t")
    check("«تم التسليم» باليد يُسكت الإشعار", names(c, "A12") == [])
    mo.set_status(c, O3, "open", "t")
    check("و«إعادة فتح» تعيده", names(c, "A12") == [("سالم", 1)])
    mo.set_status(c, O3, "cancelled", "t")
    check("والملغى لا يُنبَّه عنه", names(c, "A12") == [])
    mo.set_status(c, O1, "open", "t")
    check("طلبٌ سُلِّم كلّه وأُعيد فتحه يُطلب من جديد",
          names(c, "A12") == [("أحمد العلي", 2)]
          and mo.get_order(c, O1)["delivered"] == 0, names(c, "A12"))
s5 = sale(ALI, "905")
with db() as c:
    mo.save_order(c, "أحمد العلي", [{"model": "A12", "qty": 3},
                                    {"model": "C1", "qty": 1}], "t",
                  order_id=O1, entity_id=ALI)
    o = mo.get_order(c, O1)
    check("تعديل الطلب (2 ← 3) يُبقي ما سُلِّم محسوباً",
          [(x["model"], x["done"], x["left"]) for x in o["lines"]]
          == [("A12", 1, 2), ("C1", 0, 1)], o["lines"])
    check("«للتصنيع» مما بقي لا مما طُلب",
          {p["model"]: p["qty"] for p in mo.production(c)}
          == {"A12": 2, "C1": 1}, mo.production(c))

print("── 5) الإشعار الأصفر على الشاشات لحظة إضافة السطر")
from ui import main_window as mw  # noqa: E402

U = {"id": 1, "username": "admin", "full_name": "المدير", "role": "admin"}
win = mw.MainWindow(U)
win.resize(1366, 728)
win.show()
app.processEvents()


def bars():
    app.processEvents()
    return [b.content for b in win.findChildren(QtWidgets.QWidget, "kitNotify")
            if b.isVisible() and b.property("orderNotice")]


def close():
    for b in win.findChildren(QtWidgets.QWidget, "kitNotify"):
        b.close()
    app.processEvents()
    QtCore.QCoreApplication.sendPostedEvents(None,
                                             QtCore.QEvent.DeferredDelete)
    app.processEvents()


WANT = "هذا طلب: أحمد العلي (2) — الموديل A12"
from ui.production_screen import ProductionScreen  # noqa: E402

win.goto_by_name("الوارد من التصنيع")
app.processEvents()
sup = win.findChild(ProductionScreen)
sup.model_no.setEditText("A12")
sup.wo_no.setText("950")
sup.gold.setValue(11)
sup.add_row()
b = bars()
check("الوارد: يظهر فور إضافة السطر باسم من طلبه", len(b) == 1
      and WANT in b[0], b)
check("والسطر أُضيف والمؤشر عاد إلى رقم التشغيل (لا يوقف العمل)",
      len(sup.batch) == 1 and sup.wo_no.text() == "")
sup.wo_no.setText("951")
sup.gold.setValue(11)
sup.add_row()
check("سطرٌ ثانٍ من الموديل نفسه: شريطٌ واحد يتجدّد لا اثنان",
      len(bars()) == 1, bars())
close()
sup.model_no.setEditText("NOBODY")
sup.wo_no.setText("952")
sup.gold.setValue(11)
sup.add_row()
check("وموديلٌ لم يطلبه أحد: لا إشعار", bars() == [], bars())
sup.batch.clear()
sup.render_batch()

from ui.sales_screen import SalesScreen  # noqa: E402


def try_sales(cls, kind, ent, no):
    scr = cls(U)
    scr.setParent(win)
    scr.refresh()
    scr.show()
    close()
    scr.kind.setCurrentIndex(scr.kind.findData(kind))
    scr.customer.setCurrentIndex(scr.customer.findData(ent))
    out = []
    for n in no if isinstance(no, tuple) else (no,):
        scr.barcode.setText(n)
        scr._wo_lookup()
        scr.add_item()
        out.append(list(bars()))
        close()
    scr.items = []
    scr.hide()
    scr.deleteLater()
    return out


r = try_sales(SalesScreen, "sale", SAL, "906")
check("المبيعات: يخرج لغير من طلبه — يظهر اسم صاحب الطلب",
      len(r[0]) == 1 and WANT in r[0][0], r)
r = try_sales(SalesScreen, "sale", ALI, ("906", "907", "908"))
check("المبيعات لصاحبه: يظهر ما بقي له ثم لا يظهر بعد اكتمال طلبه",
      "(2)" in r[0][0] and "أحمد العلي — " in r[1][0] and r[2] == [], r)
r = try_sales(SalesScreen, "sale_return", ALI, "905")
check("المرتجع: دخل الموديل — يظهر الإشعار", len(r[0]) == 1
      and WANT in r[0][0], r)

from ui.tax_sets_sales import SetsInvoiceTab  # noqa: E402

scr = SetsInvoiceTab(U)
scr.setParent(win)
scr.reload()
scr.show()
close()
scr.customer.setCurrentIndex(scr.customer.findData(SAL))
scr.src_mode.set_mode("vault")
scr.e_wo.setText("907")
scr._lookup()
added = scr.add_item()
check("المبيعات الضريبية: يظهر كذلك", added and len(bars()) == 1
      and WANT in bars()[0], (added, bars(), ASKED))
check("ولا رسالة اعترضت العمل في كل ذلك", not ASKED, ASKED)
close()
scr.items = []
scr.hide()

print("── 6) السنة الجديدة: ما لم يُسلَّم ينتقل برقمه وبالباقي وحده")
from services import year_db  # noqa: E402

with db() as c:
    no1 = mo.get_order(c, O1)["order_no"]
    path = c.execute("PRAGMA database_list").fetchone()[2]
cp = os.path.join(T, "copy_year.db")
src = sqlite3.connect(path)
dst = sqlite3.connect(cp)
src.backup(dst)
src.close()
dst.close()
year_db.purge(cp, "t", 2027)
c = sqlite3.connect(cp)
c.row_factory = sqlite3.Row
got = [(r["order_no"], r["model_no"], r["qty"]) for r in c.execute(
    "SELECT o.order_no, l.model_no, l.qty FROM model_orders o JOIN"
    " model_order_lines l ON l.order_id=o.id ORDER BY l.seq")]
check("الطلب المفتوح وحده بالباقي منه (3 سُلِّم منها 1 ← 2)",
      got == [(no1, "A12", 2), (no1, "C1", 1)], got)
check("ولا فاتورة ولا طقم انتقل معه",
      c.execute("SELECT (SELECT COUNT(*) FROM invoices)+"
                "(SELECT COUNT(*) FROM work_orders)+"
                "(SELECT COUNT(*) FROM journal_entries)").fetchone()[0] == 0)
check("وينتظره صاحبه في السنة الجديدة",
      [(p["name"], p["left"]) for p in mo.waiting(c, "A12")]
      == [("أحمد العلي", 2)])
c.close()

print(f"\nالنتيجة: {len(OK)} ناجحة · {len(BAD)} فاشلة")
sys.stdout.flush()
os._exit(1 if BAD else 0)
