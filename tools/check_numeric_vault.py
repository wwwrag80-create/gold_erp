# -*- coding: utf-8 -*-
"""«محلات» و«عميل»: الخزنة بالأرقام وحدها (5.12.100).

طلب صاحب النظام: «حارس الحسابات في نوع حساب محل أو عميل … يقبل عادي سواء
بعت واشتريت — حارس الحسابات لا يكون شغّالاً، لأن أساساً بيكون في الخزنة
بالسالب ولا يوجد باركود فيه، أو يكون رصيد الخزنة 100 ومعي طقمٌ واحد وزن 8
… الحساب يتأثّر رقمياً فقط بالوزن الذي يدخل ويخرج — الباركود ما يكون وزنه
مربوطاً بالخزنة … سواء كان عندي الرقم أو لا يوجد أشتري وأبيع، والطقم الذي
أشتريه ويدخل الخزنة يحفظ وزنه وقت البيع».

يُفحص كما يكتب المستخدم في الشاشة، والحارس مُشغَّل (on):
  1) طقمٌ في الخزنة يُباع بوزنه — والخزنة −وزنه.
  2) ويُباع مرةً ثانية وهو مباع: يُقبل، والخزنة −وزنه مرةً أخرى (سالبة).
  3) رقمٌ غير موجود يُباع بوزنه: يُقبل بلا رصيدٍ افتتاحي (لا 3900).
  4) وزنٌ معدَّل عند البيع يُباع به كما هو — بلا تسوية 1250.
  5) نافذة «تعديل السطر» لا تسأل عن المتاح.
  6) الشراء: طقمٌ في الخزنة · ومباع · وغير موجود — كلها تُقبل، والخزنة
     +الوزن، وكل طقمٍ يحفظ وزن شرائه ويظهر وحده عند بيعه.
  7) مرتجع المبيعات لطقمٍ في الخزنة يُقبل.
  8) حذف الفاتورة يُقبل · والدفتر متوازن دائماً.
  9) الطقم لا يتكرّر في الفاتورة الواحدة (كما كان).
 10) المصنع كما هو: المباع لا يُباع، والأكبر يُرفض.

    python tools/check_numeric_vault.py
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
T = tempfile.mkdtemp(prefix="numvault_")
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


E, ASKED = [], []
ss.err = lambda p, e, *a, **k: E.append(str(e))
ss.ask = lambda *a, **k: (ASKED.append(a[1] if len(a) > 1 else ""), True)[1]
ss.info = lambda *a, **k: ASKED.append("info")
ss.posted = lambda *a, **k: None
ss.confirm_post = lambda *a, **k: True
EDIT_REG = []          # وزنٌ تكتبه «نافذة تعديل السطر» حين تُفتح


def _exec(dlg):
    if EDIT_REG and "تعديل السطر" in dlg.windowTitle():
        form = dlg.findChild(QtWidgets.QFormLayout)
        for r in range(form.rowCount()):
            lab = form.itemAt(r, QtWidgets.QFormLayout.LabelRole)
            if lab and lab.widget() and lab.widget().text() in (
                    "الوزن المقيد:", "الوزن:"):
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
        for n in ("5501", "5502", "5503", "5504", "5505",
                  "6601", "6602", "6603", "6604", "6605")], D, "t")


def card(no):
    with db(readonly=True) as c:
        wo = inventory.get_wo_by_no(c, no)
        if not wo:
            return None
        return (wo["status"], round(wo["registered_weight"], 3))


def gbal(code):
    with db(readonly=True) as c:
        return round(account_balance(c, acc_id(c, code))[0], 3)


def n3900():
    with db(readonly=True) as c:
        return c.execute(
            "SELECT COUNT(*) FROM journal_lines l JOIN journal_entries e"
            " ON e.id=l.entry_id JOIN accounts a ON a.id=l.account_id"
            " WHERE e.is_deleted=0 AND a.code IN ('3900','1250')"
            " AND e.entry_date>=?", (D,)).fetchone()[0]


def balanced():
    with db(readonly=True) as c:
        return not c.execute(
            "SELECT ROUND(SUM(gold_debit-gold_credit),3) FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0"
        ).fetchone()[0]


s = ss.SalesScreen(U)
s.show()
s.refresh()
p = pis.PurchaseInvoicesScreen(U)
p.show()
p.refresh()
BUY = next(p.kind.itemData(i) for i in range(p.kind.count())
           if p.kind.itemText(i) == "فاتورة مشتريات")


def doc(scr, party, kind, lines, edit_to=None, day=D):
    """[(رقم، وزن مكتوب)] — وزنٌ 0 = ما تقترحه الشاشة. يعيد (الأوزان، الفاتورة)."""
    E.clear()
    scr.kind.setCurrentIndex(scr.kind.findData(kind))
    scr.customer.setCurrentIndex(scr.customer.findData(party))
    scr.date.setDate(scr.date.date().fromString(day, "yyyy-MM-dd"))
    scr.items = []
    scr.render_items()
    for no, reg in lines:
        scr.barcode.setText(no)
        scr._wo_lookup()
        if reg:
            scr.line_reg.setValue(reg)
            scr.line_gold.setValue(reg)
        scr.add_item()
        app.processEvents()
    shown = [it["weight"] for it in scr.items]
    if edit_to is not None and scr.items:
        EDIT_REG.append(edit_to)
        scr.edit_item(0)
        shown = [it["weight"] for it in scr.items]
    n0 = len(E)
    with db(readonly=True) as c:
        before = c.execute("SELECT COALESCE(MAX(id),0) FROM invoices"
                           ).fetchone()[0]
    if scr.items:
        scr.save()
    app.processEvents()
    with db(readonly=True) as c:
        iid = c.execute("SELECT MAX(id) FROM invoices WHERE is_deleted=0"
                        ).fetchone()[0]
    return shown, (iid if iid and iid > before and len(E) == n0 else None)


def sale(lines, **kw):
    return doc(s, CUS, "sale", lines, **kw)


def buy(lines, **kw):
    return doc(p, SUP, BUY, lines, **kw)


for kind in ("shop", "customer"):
    plan.set_current({"plan_type": kind,
                      "screens": list(plan.PRESETS[plan.CUSTOMER])})
    a, b, c3, d4, e5 = ((("5501", "5502", "5503", "5504", "5505"))
                        if kind == "shop" else
                        ("6601", "6602", "6603", "6604", "6605"))
    x = "9" + a                                   # رقمٌ غير موجود
    y = "8" + a                                   # رقمٌ يُشترى أول مرة
    print(f"── «{plan.TYPE_LABEL[kind]}» — الخزنة بالأرقام: {wm.numeric()}")
    v0 = gbal("1200")
    w, iid = sale([(a, 0)])
    check("1) طقمٌ في الخزنة يُباع بوزنه المقترح (10) · الخزنة −10",
          w == [10] and iid and card(a)[0] == "sold"
          and round(gbal("1200") - v0, 3) == -10, (w, iid, card(a), E))
    v0 = gbal("1200")
    w, iid = sale([(a, 0)])
    check("2) ويُباع وهو مباع: يُقبل بوزنه المحفوظ · الخزنة −10 مرةً أخرى",
          w == [10] and iid and round(gbal("1200") - v0, 3) == -10,
          (w, iid, E))
    v0, j0 = gbal("1200"), n3900()
    w, iid = sale([(x, 8)])
    check("3) رقمٌ غير موجود يُباع بوزنه 8: يُقبل · الخزنة −8",
          iid and round(gbal("1200") - v0, 3) == -8
          and card(x) == ("sold", 8.0), (iid, card(x), E))
    check("   بلا رصيدٍ افتتاحي (3900) ولا تسوية (1250)", n3900() == j0,
          (n3900(), j0))
    v0, j0 = gbal("1200"), n3900()
    w, iid = sale([(b, 12)])
    check("4) وزنٌ أكبر (12 لطقم 10): يُباع بـ12 كما هو · الخزنة −12",
          w == [12] and iid and round(gbal("1200") - v0, 3) == -12
          and n3900() == j0, (w, iid, gbal("1200") - v0, E))
    ASKED.clear()
    w, iid = sale([(c3, 0)], edit_to=11.5)
    check("5) «تعديل السطر» (10 → 11.5): يُباع بـ11.5 بلا سؤال",
          w == [11.5] and iid and not ASKED, (w, iid, ASKED, E))
    print("   — الشراء")
    v0 = gbal("1200")
    w, iid = buy([(d4, 7)])
    check("6) شراء طقمٍ وهو في الخزنة (بوزن 7): يُقبل · الخزنة +7",
          iid and round(gbal("1200") - v0, 3) == 7 and card(d4)[1] == 7.0,
          (iid, card(d4), E))
    v0 = gbal("1200")
    w, iid = buy([(a, 9.5)])
    check("   شراء طقمٍ مباع (بوزن 9.5): يُقبل · الخزنة +9.5 · في الخزنة",
          iid and round(gbal("1200") - v0, 3) == 9.5
          and card(a) == ("in_stock", 9.5), (iid, card(a), E))
    v0 = gbal("1200")
    w, iid = buy([(y, 6)])
    check("   شراء رقمٍ غير موجود (بوزن 6): يُقبل · الخزنة +6",
          iid and round(gbal("1200") - v0, 3) == 6
          and card(y) == ("in_stock", 6.0), (iid, card(y), E))
    w, iid = sale([(d4, 0), (a, 0), (y, 0)])
    check("   وكلٌّ يظهر وزن شرائه وحده عند بيعه (7 · 9.5 · 6)",
          w == [7, 9.5, 6] and iid, (w, iid, E))
    w, iid = doc(s, CUS, "sale_return", [(e5, 0)])
    check("7) مرتجع مبيعات لطقمٍ وهو في الخزنة: يُقبل",
          w == [10] and iid, (w, iid, E))
    with db() as c:
        ent = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                        (iid,)).fetchone()[0]
        doc_delete.delete(c, ent, "t")
    with db(readonly=True) as c:
        gone = c.execute("SELECT is_deleted FROM invoices WHERE id=?",
                         (iid,)).fetchone()[0]
    check("8) حذف الفاتورة يُقبل · والدفتر متوازن", gone and balanced())
    E.clear()
    w, iid = sale([(e5, 0), (e5, 0)])
    check("9) الطقم لا يتكرّر في الفاتورة الواحدة (كما كان)",
          len(w) == 1 and any("مضاف مسبقاً" in m for m in E), (w, E))

print("── الخزنة سالبة ولا رفض")
check("رصيد الخزنة يُقبل سالباً والحارس لا يرفض شيئاً",
      gbal("1200") < 0 and balanced(), gbal("1200"))
with db(readonly=True) as c:
    rep = stock_guard.report(c)
check("وتقرير الحارس لا يعرض «حركة غير منتظمة» في الخزنة الرقمية",
      not rep["broken"], rep["broken"])

print("── 10) المصنع كما هو")
plan.set_current(None)
check("الخزنة بالأرقام متوقّفة", not wm.numeric())
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for n in ("7701", "7702")],
        D, "t")
w, iid = sale([("7701", 0)])
check("يُباع الطقم في الخزنة", iid and card("7701")[0] == "sold", E)
w, iid = sale([("7701", 0)])
check("والمباع لا يُباع ثانيةً", not iid and E, (iid, E))
w, iid = sale([("7702", 12)])
check("والأكبر من وزنه يُرفض", not iid and E, (iid, E))
w, iid = sale([("9999", 3)])
check("والرقم غير الموجود لا يُباع", not iid and E
      and card("9999") is None, (iid, E))

print("── 11) المصنع: «تسوية وزن طقم» لطقمٍ بِيع ثم رُدّ (5.12.99)")


def guard_ok():
    """الحارس لم يرفض (وإلا لم تُحفظ) · والدفتر متوازن. (فرق الخزنة عن
    الأطقم وحركاتها في قسم «محلات» صارت خطَّ أساسٍ بصمت — فلا تُرفض في
    المصنع بما جرى قبله.)"""
    return balanced()


with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "7703", "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], "2026-11-10", "t")
sale([("7703", 0)], day="2026-11-20")
doc(s, CUS, "sale_return", [("7703", 0)], day="2026-11-25")
try:
    with db() as c:
        wo = inventory.get_wo_by_no(c, "7703")
        inventory.adjust_or_delete_wo(c, wo["id"], "t", new_gold=9,
                                      adjust_date=D)
    check("تُقبل: الطقم في الخزنة بـ9 · الحارس سليم",
          card("7703") == ("in_stock", 9.0) and guard_ok(), card("7703"))
except Exception as e:
    check("تُقبل: الطقم في الخزنة بـ9 · الحارس سليم", False, e)
w, iid = sale([("7703", 0)])
check("ثم يُباع بوزنه الجديد 9 كلّه", w == [9] and iid
      and card("7703")[0] == "sold" and guard_ok(), (w, card("7703"), E))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
os._exit(1 if BAD else 0)
