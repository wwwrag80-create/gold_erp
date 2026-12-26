# -*- coding: utf-8 -*-
"""«عميل» و«محلات»: الوزن المعدَّل عند البيع يصحّح الطقم ويُباع به (5.12.99).

طلب صاحب النظام: «أي وارد أدخله يدخل الخزنة ويظهر وزنه تلقائياً (من التوريد
أو المشتريات)، ويمكن تعديل وزنه عند بيعه — إذا عدّلته يتعدّل ويُباع بالوزن
الجديد». ومعه: أبيع وأشتري تلقائياً، والطقم غير المسجّل يُباع بلا وارد.

يُفحص كما يكتب المستخدم في الشاشة، والحارس يعمل (on):
  1) الوزن يظهر تلقائياً للطقم الوارد/المشترى، ويُباع بلا تعديل كما هو.
  2) وزنٌ أكبر: البطاقة تصير به ويخرج كلّه (لا رفض) — بتسوية 1250.
  3) وزنٌ أصغر: البطاقة تصير به ويخرج كلّه (لا باقي في الخزنة).
  4) من نافذة «تعديل السطر» كذلك.
  5) حذف الفاتورة: الطقم يعود للخزنة بوزنه الجديد · الحارس سليم.
  6) الطقم غير المسجّل يُباع مباشرةً · والشراء يُدخل الخزنة.
  7) المصنع كما هو: الأكبر يُرفض والأصغر بيعٌ جزئي.

    python tools/check_shop_reweigh.py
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
T = tempfile.mkdtemp(prefix="reweigh_")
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
from models import doc_delete, inventory, stock_guard  # noqa: E402
from models import wo_moves as wm  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import plan  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402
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
ss.posted = lambda *a, **k: None
ss.confirm_post = lambda *a, **k: True
EDIT_REG = []          # وزنٌ تكتبه «نافذة تعديل السطر» حين تُفتح


def _exec(dlg):
    if EDIT_REG and "تعديل السطر" in dlg.windowTitle():
        form = dlg.findChild(QtWidgets.QFormLayout)
        for r in range(form.rowCount()):
            lab = form.itemAt(r, QtWidgets.QFormLayout.LabelRole)
            if lab and lab.widget() and lab.widget().text() == "الوزن المقيد:":
                form.itemAt(r, QtWidgets.QFormLayout.FieldRole).widget(
                ).setValue(EDIT_REG.pop())
        return QtWidgets.QDialog.Accepted
    return 0


QtWidgets.QDialog.exec_ = _exec
D = "2026-12-01"
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
with db() as c:
    CUS = add_entity(c, "زبون", "customer", username="t")
    SUP = add_entity(c, "مورد", "supplier", vat_number="300000000000003",
                     username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}
        for n in ("5501", "5502", "5503", "5504", "6601", "6602")], D, "t")


def card(no):
    with db(readonly=True) as c:
        wo = inventory.get_wo_by_no(c, no)
        if not wo:
            return None
        s = wm.state(c, wo)
        return (wo["status"], round(wo["registered_weight"], 3),
                round(s["rem"], 3))


def gbal(code):
    with db(readonly=True) as c:
        return round(account_balance(c, acc_id(c, code))[0], 3)


def guard_ok():
    with db(readonly=True) as c:
        r = stock_guard.report(c)
        led = c.execute(
            "SELECT ROUND(SUM(gold_debit-gold_credit),3) FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0"
            ).fetchone()[0]
    w = r["worked"] or {}
    return abs(w.get("diff", 0)) < 0.001 and not r["broken"] and not led


s = ss.SalesScreen(U)
s.show()
s.refresh()


def sale(no, reg=0.0, kind="sale", edit_to=None, day=D):
    E.clear()
    s.kind.setCurrentIndex(s.kind.findData(kind))
    s.customer.setCurrentIndex(s.customer.findData(CUS))
    s.date.setDate(s.date.date().fromString(day, "yyyy-MM-dd"))
    s.items = []
    s.render_items()
    s.barcode.setText(no)
    if reg:
        s.line_reg.setValue(reg)
    s.add_item()
    app.processEvents()
    shown = s.items[-1]["weight"] if s.items else None
    if edit_to is not None and s.items:
        EDIT_REG.append(edit_to)
        s.edit_item(0)
        shown = s.items[0]["weight"]
    s.save()
    app.processEvents()
    with db(readonly=True) as c:
        iid = c.execute("SELECT MAX(id) FROM invoices WHERE is_deleted=0"
                        ).fetchone()[0]
    return shown, iid


for kind in ("shop", "customer"):
    plan.set_current({"plan_type": kind,
                      "screens": list(plan.PRESETS[plan.CUSTOMER])})
    a, b, cc, d = (("5501", "5502", "5503", "5504") if kind == "shop"
                   else ("6601", "6602", "9301", "9302"))
    print(f"── «{plan.TYPE_LABEL[kind]}»")
    w, _ = sale(a)
    check("1) الوزن يظهر تلقائياً (10) ويُباع كما هو",
          w == 10 and card(a) == ("sold", 10.0, 0.0) and not E, (w, card(a), E))
    if kind == "customer":
        # «عميل»: أطقمٌ غير مسجّلة بيعت مباشرةً ثم رُدّت (قبل أيام)، فهي
        # في الخزنة بتاريخها — ثم تُباع اليوم بوزنٍ معدَّل
        for n in (cc, d):
            sale(n, 10, day="2026-11-20")
            sale(n, 0, "sale_return", day="2026-11-25")
        check("   (طقمان غير مسجّلين بيعا مباشرةً ثم رجعا للخزنة)",
              card(cc) == ("in_stock", 10.0, 10.0)
              and card(d) == ("in_stock", 10.0, 10.0), (card(cc), card(d)))
    v0, a0 = gbal("1200"), gbal("1250")
    w, iid = sale(b, 12)
    check("2) وزنٌ أكبر (12 لطقم 10): يُباع بـ12 وبطاقته صارت 12 — بلا رفض",
          w == 12 and card(b) == ("sold", 12.0, 0.0) and not E,
          (w, card(b), E))
    check("   والفرق 2 جم في «تسويات أوزان الطقوم» 1250 · الخزنة −10 فقط",
          round(gbal("1250") - a0, 3) == -2.0
          and round(gbal("1200") - v0, 3) == -10.0,
          (gbal("1250") - a0, gbal("1200") - v0))
    check("   الحارس سليم والدفتر متوازن", guard_ok())
    with db(readonly=True) as c:
        it = c.execute("SELECT registered_weight FROM invoice_items"
                       " WHERE invoice_id=?", (iid,)).fetchone()
    check("   سطر الفاتورة بـ12", it and round(it[0], 3) == 12.0, it)
    with db() as c:
        ent = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                        (iid,)).fetchone()[0]
        doc_delete.delete(c, ent, "t")
    check("5) حذف الفاتورة: يعود للخزنة بوزنه الجديد 12 · الحارس سليم",
          card(b) == ("in_stock", 12.0, 12.0) and guard_ok(), card(b))
    w, _ = sale(cc, 8)
    check("3) وزنٌ أصغر (8 لطقم 10): يُباع كلّه بـ8 — لا باقي في الخزنة",
          w == 8 and card(cc) == ("sold", 8.0, 0.0) and not E,
          (w, card(cc), E))
    check("   الحارس سليم", guard_ok())
    w, _ = sale(d, 0, edit_to=11.5)
    check("4) من نافذة «تعديل السطر» (10 → 11.5): يُباع بـ11.5",
          w == 11.5 and card(d) == ("sold", 11.5, 0.0) and not E,
          (w, card(d), E))
    check("   الحارس سليم", guard_ok())

print("── 6) البيع المباشر والشراء («محلات»)")
plan.set_current({"plan_type": "shop",
                  "screens": list(plan.PRESETS[plan.CUSTOMER])})
w, _ = sale("9100", 4)
check("طقمٌ غير مسجّل يُباع مباشرةً بوزنه", card("9100") == ("sold", 4.0, 0.0)
      and not E, (card("9100"), E))
p = pis.PurchaseInvoicesScreen(U)
p.show()
p.refresh()
buy = next(p.kind.itemData(i) for i in range(p.kind.count())
           if p.kind.itemText(i) == "فاتورة مشتريات")
p.kind.setCurrentIndex(p.kind.findData(buy))
p.customer.setCurrentIndex(p.customer.findData(SUP))
p.date.setDate(p.date.date().fromString(D, "yyyy-MM-dd"))
p.items = []
p.barcode.setText("8801")
p.line_reg.setValue(6)
p.line_gold.setValue(6)
E.clear()
p.add_item()
p.save()
app.processEvents()
check("الشراء يُدخل الطقم الخزنة بوزنه", card("8801") == ("in_stock", 6.0, 6.0)
      and not E, (card("8801"), E))
w, _ = sale("8801")
check("ويظهر وزنه تلقائياً عند بيعه (6)", w == 6
      and card("8801") == ("sold", 6.0, 0.0), (w, card("8801")))
check("الحارس سليم", guard_ok())

print("── 7) المصنع كما هو")
plan.set_current(None)
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for n in ("7701", "7702")],
        D, "t")
sale("7701", 12)
check("الأكبر من وزن الطقم يُرفض (الحارس)", card("7701") == (
    "in_stock", 10.0, 10.0) and E and "رُفضت" in E[-1], (card("7701"), E))
sale("7702", 8)
check("والأصغر بيعٌ جزئي يبقى باقيه في الخزنة",
      card("7702") == ("in_stock", 10.0, 2.0), card("7702"))
check("الحارس سليم", guard_ok())

print("── 8) «تسوية وزن طقم» لطقمٍ بِيع ثم رُدّ (كان يرفضها الحارس)")
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "7703", "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], "2026-11-10", "t")
sale("7703", 0, day="2026-11-20")
sale("7703", 0, "sale_return", day="2026-11-25")
try:
    with db() as c:
        wo = inventory.get_wo_by_no(c, "7703")
        inventory.adjust_or_delete_wo(c, wo["id"], "t", new_gold=9,
                                      adjust_date=D)
    check("تُقبل: الطقم في الخزنة بـ9 · الحارس سليم",
          card("7703") == ("in_stock", 9.0, 9.0) and guard_ok(),
          card("7703"))
except Exception as e:
    check("تُقبل: الطقم في الخزنة بـ9 · الحارس سليم", False, e)
sale("7703", 0)
check("ثم يُباع بوزنه الجديد 9 كلّه", card("7703") == ("sold", 9.0, 0.0)
      and guard_ok(), (card("7703"), E))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
os._exit(1 if BAD else 0)
