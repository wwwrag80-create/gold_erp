# -*- coding: utf-8 -*-
"""زرّ «✎ تعديل» يعمل لكل عمليةٍ في النظام (5.12.144).

    python3 tools/check_edit_everywhere.py

شكوى صاحب النظام: «في العمليات عندما أسوي تعديل يقول هذا لا يُعدَّل من
شاشته». كان ما لا شاشة تعديلٍ له (رصيد افتتاحي · جرد · استحقاق · راتب …)
يُفتح قيده في «القيود اليومية» ثم يُرفض حفظه.

هنا عمليةٌ من **كل نوع**، تُفتح من سطرها في «كشف حساب» داخل النافذة الرئيسية
الحقيقية كما يضغطها المستخدم، ثم:

  · تُحفظ بلا تغيير: لا يتغيّر سطرٌ ولا رقمٌ ولا وقتٌ ولا بيانٌ ولا رصيد.
  · ويُغيَّر مبلغها: يتغيّر في مكانه، ويتبعه مستنده المرتبط به.
  · والفاتورة الضريبية وإقفال السنة: السبب وطريق التصحيح — قبل فتحها.
"""
import datetime
import os
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = pathlib.Path(tempfile.mkdtemp(prefix="editall_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["JADEITE_STOCK_GUARD"] = "off"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import config  # noqa: E402

config.DB_PATH = T / "t.db"
import faulthandler
faulthandler.dump_traceback_later(170, exit=True)     # نافذةٌ علقت: أين؟
import main  # noqa: E402
for _l, _f in main.prepare_steps():
    _f()

from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (assets, closing, entry_edit, fixing,  # noqa: E402
                    fractions, inventory, invoices, journal, melting,
                    mfg_costs, payroll, period_end, purchases,
                    set_purchases, shrinkage, stocktake, vouchers,
                    workshop_losses)
from models import tax_free, tax_invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402

D0 = datetime.date.today()
DAY = lambda n: (D0 - datetime.timedelta(days=n)).isoformat()   # noqa: E731
TODAY, U = D0.isoformat(), "المحاسب"
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {info}"))


# ══ النافذة الرئيسية الحقيقية — والرسائل تُجمع ولا تُعرض ══
import services.invoice_share as ish  # noqa: E402

ish.ensure_published = lambda *a, **k: None
from ui import kit  # noqa: E402

ERR, SAID = [], []
kit.message = lambda *a, **k: "ok"
from ui import (doc_host_dialog, fixing_screen, general_ledger_screen,  # noqa
                journal_screen, main_window, melting_screen,
                mfg_costs_screen, operations_screen, production_screen,
                purchase_invoices_screen, purchases_screen, sales_screen,
                shrinkage_screen, tax_purchases_screen, tax_sets_sales,
                transaction_log_screen, vouchers_screen, wo_adjust_dialog,
                workshop_losses_screen)

for m in (doc_host_dialog, fixing_screen, general_ledger_screen,
          journal_screen, main_window, melting_screen, mfg_costs_screen,
          operations_screen, production_screen, purchase_invoices_screen,
          purchases_screen, sales_screen, shrinkage_screen,
          tax_purchases_screen, tax_sets_sales, transaction_log_screen,
          vouchers_screen, wo_adjust_dialog, workshop_losses_screen):
    for n in ("confirm_post", "ask", "confirm_doc_date"):
        if hasattr(m, n):
            setattr(m, n, lambda *a, **k: True)
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: ERR.append(str(e))
    if hasattr(m, "info"):
        m.info = lambda w, t, *a, **k: SAID.append(str(t))
    if hasattr(m, "posted"):
        m.posted = lambda w, t, *a, **k: SAID.append(str(t))

win = main_window.MainWindow(
    {"id": 1, "username": U, "full_name": "م", "role": "admin",
     "role_local": "accountant"})
win.show()


def settle(ms=120):
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.004)


# ══ عمليةٌ من كل نوع ══
E = {}                                   # الاسم ← رقم القيد


def entry(c, src, sid=None):
    q = " AND source_id=?" if sid else ""
    return c.execute("SELECT id FROM journal_entries WHERE source_table=? AND"
                     f" is_deleted=0{q} ORDER BY id DESC LIMIT 1",
                     (src, sid) if sid else (src,)).fetchone()[0]


def add(name, src, fn, sid=None):
    """ينفّذ العملية ويحفظ رقم قيدها."""
    with db() as c:
        r = fn(c)
        E[name] = (r.get("entry_id") if hasattr(r, "get") else None) \
            or entry(c, src, sid(c, r) if sid else None)
    return r


item = lambda no, **k: {"work_order_id": WO[no], **k}           # noqa: E731
G = lambda w, k: {"kind": "gold", "weight": w, "karat": k}      # noqa: E731
C = lambda a: {"kind": "cash", "amount": a}                     # noqa: E731
with db() as c:
    CUST = add_entity(c, "محل الياسمين", "customer", username=U,
                      vat_number="300000000000003")
    SUP = add_entity(c, "مورد الأحجار", "supplier", username=U,
                     vat_number="311111111111113")
    add_entity(c, "عامل الجلي", "worker", username=U, basic_salary=2000)
    EMP = payroll.add_employee(c, "موظف الإدارة", 5000, U)
add("الوارد من التصنيع", "work_orders", lambda c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{700 + i}", "model_no": "", "gold": 9 + i,
         "small_stones": .2, "big_stones": .3, "wage_per_gram": 12}
        for i in range(12)], DAY(20), U))
with db() as c:
    WO = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
add("رصيد افتتاحي", "opening_entry", lambda c: closing.create_opening_entry(
    c, [{"code": "1400", "cash": 90000},
        {"code": "1310", "gold": 330.0, "karats": {18: 120.0, 21: 180.0}}],
    DAY(20), U))
add("رصيد افتتاحي لجهة", "entities", lambda c: add_entity(
    c, "محل النخبة", "customer", username=U, open_cash=750.0, open_gold=12.5,
    opening_date=DAY(20)))
add("مبيعات", "invoices", lambda c: invoices.create_sale(
    c, CUST, [item("700"), item("701")], DAY(9), U, apply_vat=False))
add("مرتجع مبيعات", "invoices", lambda c: invoices.create_sale_return(
    c, CUST, [item("701")], DAY(8), U, apply_vat=False))
add("مرتجع مشتريات", "invoices", lambda c: invoices.create_purchase_return(
    c, SUP, [item("702")], DAY(8), U))
add("مشتريات", "invoices", lambda c: invoices.create_purchase(
    c, SUP, [item("702", wage_override=9)], DAY(7), U))
add("سند قبض", "vouchers", lambda c: vouchers.create_voucher(
    c, "receipt", DAY(7), U, entity_id=CUST, rows=[G(7.35, 21), C(120.5)]))
add("سند صرف", "vouchers", lambda c: vouchers.create_voucher(
    c, "payment", DAY(7), U, entity_id=SUP, rows=[G(4.1, 18), C(300)]))
add("قيد يومي", "manual", lambda c: {"entry_id": journal.manual_entry(
    c, DAY(6), "إيجار", [
        {"account_id": acc_id(c, "5810"), "cash_debit": 250},
        {"account_id": acc_id(c, "1400"), "cash_credit": 250}], U)})
add("تسكير", "fixing_ops", lambda c: fixing.create_fixing(
    c, CUST, 3.5, 210, DAY(6), U, kind="cash"))
add("زيادة وزن طقم", "work_orders", lambda c: inventory.adjust_or_delete_wo(
    c, WO["703"], U, new_gold=31.25, new_small=.05, new_big=.9))
add("مشتريات نقدية", "purchases", lambda c: purchases.create_purchase(
    c, "expense", SUP, "ضيافة", 100, 15, DAY(5), U, supplier_invoice_no="N-2",
    account_code="5850", pay_mode="cash"))
add("مشتريات أطقم عادية", "set_purchases", lambda c:
    set_purchases.create_purchase(c, SUP, DAY(5), "P-9", [
        {"wo_no": "X1", "weight": 5, "registered": 5, "karat": 18,
         "wage": 10}], U, mode="free", vat=False))
add("مبيعات عادية", "invoices", lambda c: tax_free.create_sale(
    c, CUST, [{"wo_no": "X1", "weight": 3, "karat": 18, "wage": 10}],
    DAY(4), U, "wage", vat=False))
with db(readonly=True) as c:
    LOSS = next(a["id"] for a in workshop_losses.accounts(c)
                if a["code"] not in ("1200", "1210"))
add("فواقد الورشة", "workshop_losses", lambda c: workshop_losses.create_loss(
    c, LOSS, 0, DAY(4), U, kind="payment", karat=21, actual_weight=1.75))
add("صرف للصب", "melting_ops", lambda c: melting.create_disbursement(
    c, [{"karat": 21, "weight": 10}, {"karat": 18, "weight": 4}], DAY(4), U))
add("قبض من الصب", "melting_ops", lambda c: melting.create_receipt(
    c, [{"karat": 18, "weight": 12}], DAY(3), U))
add("إقفال دورة الصب", "melting_ops", lambda c: melting.close_cycle(
    c, DAY(3), U))
# تسوية الفاقد القديمة: رُحّلت يوم كان «فواقد قسم التصنيع» يقبل القيود
OPEN = "UPDATE accounts SET is_postable=? WHERE code='5110'"
with db() as c:
    c.execute(OPEN, (1,))
add("تسوية فاقد", "shrinkage_ops", lambda c: shrinkage.create_shrinkage(
    c, 1.2, DAY(3), DAY(3)[:7], U))
add("جرد صندوق الكسر", "stocktakes", lambda c:
    stocktake.create_bulk_stocktake(c, "1310", 60, DAY(3), U))
add("جرد بالباركود", "stocktakes", lambda c:
    stocktake.create_itemized_reconcile(c, [r[0] for r in c.execute(
        "SELECT work_order_no FROM work_orders WHERE is_deleted=0 AND"
        " status='in_stock' AND work_order_no<>'711'")], DAY(3), U))
PER = DAY(20)[:7]


def wages(c):
    rows = mfg_costs.list_salaries(c, PER)
    mfg_costs.save_salaries(c, PER, rows, U)      # كما تفعل الشاشة
    mfg_costs.post_salaries(c, PER, U, entry_date=DAY(3), rows=rows)


with db() as c:
    mfg_costs.ensure_schema(c)
add("راتب عامل", "mfg_salaries", wages)
add("سلفة موظف", "payroll_ledger", lambda c: payroll.give_advance(
    c, EMP, 500, "1400", DAY(3), U))
add("استحقاق رواتب", "payroll_ledger", lambda c: payroll.run_accrual(
    c, PER, U, DAY(2)))
add("صرف رواتب", "payroll_ledger", lambda c: payroll.pay_salaries(
    c, PER, "1400", DAY(2), U))
add("مصروف مقدّم", "prepaid", lambda c: period_end.prepaid_add(
    c, "إيجار المعرض", "5810", 1200, DAY(75), 12, U, mode="paid"))
add("إطفاء مصروف مقدّم", "prepaid_amort", lambda c:
    period_end.prepaid_amortize(c, DAY(2), U))
with db() as c:
    assets.add_asset(c, "مكينة ليزر", acc_id(c, "1740"), 60000, 60,
                     f"{D0.year - 2}-01-01", salvage=6000, username=U)
    assets.add_asset(c, "خزنة", acc_id(c, "1740"), 12000, 60,
                     f"{D0.year - 2}-01-01", salvage=0, username=U)
add("إهلاك شهر", "depreciation", lambda c: assets.run_depreciation(
    c, PER, U))
add("مصروف مستحق", "accrual", lambda c: period_end.accrue_expense(
    c, "5810", 777, DAY(2), U, note="كهرباء"))
with db(readonly=True) as c:
    E["عكس المستحق"] = entry(c, "accrual_rev")
add("مخصص نهاية الخدمة", "eosb", lambda c: {"entry_id":
    period_end._post_diff(c, DAY(2), "تسوية مخصص مكافأة نهاية الخدمة", "5870",
                          "2600", 900, "eosb", U, note="مكافأة")})
add("مخصص الزكاة", "zakat", lambda c: {"entry_id": period_end._post_diff(
    c, DAY(2), "تسوية مخصص الزكاة", "5890" if c.execute(
        "SELECT 1 FROM accounts WHERE code='5890'").fetchone() else "5870",
    "2600", 400, "zakat", U, note="زكاة")})
with db() as c:
    journal.manual_entry(c, DAY(2), "كسر", [
        {"account_id": acc_id(c, "1500"), "cash_debit": .01},
        {"account_id": acc_id(c, "1400"), "cash_credit": .01}], U)
add("تصفير كسور", "rounding", lambda c: fractions.zero_account(
    c, acc_id(c, "1500"), U, DAY(1)))
with db(readonly=True) as c:
    KINDS = {r[0] for r in c.execute("SELECT DISTINCT source_table FROM"
                                     " journal_entries WHERE is_deleted=0")}
print(f"  {len(E)} عملية من {len(KINDS)} مصدراً: {', '.join(sorted(KINDS))}")

# ══ الفتح من كشف الحساب ══
gls = win._find_screen("كشف حساب")
GL = getattr(gls, "real", gls)


def press_edit(eid, scr=None):
    """«✎ تعديل» على سطر العملية في الكشف. يعيد الشاشة التي فُتحت فيها."""
    ERR.clear()
    SAID.clear()
    with db(readonly=True) as c:
        e = dict(c.execute("SELECT * FROM journal_entries WHERE id=?",
                           (eid,)).fetchone())
    GL._selected = lambda: {"src": e["source_table"], "sid": e["source_id"],
                            "eid": eid, "desc": e["user_note"]}
    GL.edit_doc()
    settle()
    now = win._current_page()
    if isinstance(now, QtWidgets.QScrollArea):
        now = now.widget()
    return getattr(now, "real", now)


NO = {}                              # الاسم ← رقم المستند (هويّته)
with db(readonly=True) as c:
    for _n, _e in E.items():
        NO[_e] = tuple(c.execute("SELECT doc_no, source_table FROM"
                                 " journal_entries WHERE id=?",
                                 (_e,)).fetchone())


def living(eid):
    """قيد المستند القائم برقمه — ما يُعاد ترحيله يبقى برقمه ووقته."""
    with db(readonly=True) as c:
        r = c.execute("SELECT id FROM journal_entries WHERE doc_no=? AND"
                      " source_table=? AND is_deleted=0", NO[eid]).fetchall()
        if len(r) != 1:
            r = c.execute("SELECT id, doc_no, is_deleted, deleted_by,"
                          " user_note FROM journal_entries WHERE"
                          " source_table=?", (NO[eid][1],)).fetchall()
            raise AssertionError((NO[eid], [tuple(x) for x in r]))
    return r[0][0]


def state(eid):
    """القيد وأسطره ومستنده — كل ما قد يتغيّر بالحفظ."""
    eid = living(eid) if eid in NO else eid
    with db(readonly=True) as c:
        e = dict(c.execute("SELECT * FROM journal_entries WHERE id=?",
                           (eid,)).fetchone())
        same = e["source_table"] not in ("manual", "melting_ops",
                                         "fixing_ops", "purchases",
                                         "set_purchases", "invoices")
        for k in ("row_hash", "prev_hash", "entry_hash", "updated_at", "hash",
                  "sort_key") + (() if same else ("id", "source_id")):
            e.pop(k, None)
        e.setdefault("source_id", None)
        doc_id = c.execute("SELECT source_id FROM journal_entries WHERE id=?",
                           (eid,)).fetchone()[0]
        ln = [tuple(r) for r in c.execute(
            "SELECT account_id, gold_debit, gold_credit, cash_debit,"
            " cash_credit, COALESCE(line_desc,'') FROM journal_lines WHERE"
            " entry_id=? ORDER BY account_id, id", (eid,))]
        ln.sort()                       # ترتيب العيارات في السند لا يهمّ
        d = {}
        if doc_id and e["source_table"] not in (
                "accrual_rev", "opening_entry", "depreciation"):
            try:
                d = dict(c.execute(f"SELECT * FROM {e['source_table']} WHERE"
                                   " id=?", (doc_id,)).fetchone()
                         or {})
            except Exception:                        # noqa: BLE001
                d = {}
        for k in ("updated_at",) + (() if same else ("id", "entry_id")):
            d.pop(k, None)
        sc = [tuple(r) for r in c.execute(
            "SELECT karat, ROUND(SUM(actual_delta),3) FROM scrap_moves WHERE"
            " is_deleted=0 GROUP BY karat ORDER BY karat")]
    return {"قيد": e, "أسطر": ln, "مستند": d, "كسر": sc}


def books():
    with db(readonly=True) as c:
        return {r[0]: (r[1], r[2]) for r in c.execute(
            "SELECT a.code, ROUND(SUM(l.gold_debit-l.gold_credit),3),"
            " ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            " JOIN accounts a ON a.id=l.account_id GROUP BY a.code")
            if r[1] or r[2]}


def diff(a, b):
    out = {}
    for k in {*a, *b}:
        if a.get(k) == b.get(k):
            continue
        x, y = a.get(k), b.get(k)
        out[k] = {i: (x.get(i), y.get(i)) for i in {*x, *y}
                  if x.get(i) != y.get(i)} if isinstance(x, dict) else (x, y)
    return out


def editor(scr):
    """الشاشة التي فُتح فيها المستند: (هي، أهي في وضع التعديل؟، الحفظ)."""
    if isinstance(scr, fixing_screen.FixingScreen):
        return scr, lambda: scr.is_editing, \
            lambda: scr.save(scr._edit_kind)
    if hasattr(scr, "editing_id"):                  # المبيعات والمشتريات
        return scr, lambda: scr.editing_id is not None, scr.save
    if hasattr(scr, "_lazy"):                       # الشاشات الضريبية
        w = scr._lazy.current()
        if hasattr(w, "_editing"):
            return w, lambda: bool(w._editing), w.post
        scr = w
    return scr, lambda: bool(getattr(scr, "is_editing", False)), \
        lambda: scr._save_btn.click()


def guard():
    """ميزانٌ متوازن · سلسلة النزاهة سليمة · صندوق الكسر يطابق دفتره."""
    from models import integrity
    with db(readonly=True) as c:
        off = c.execute(
            "SELECT e.id FROM journal_lines l JOIN journal_entries e ON"
            " e.id=l.entry_id AND e.is_deleted=0 GROUP BY e.id HAVING"
            " ABS(SUM(l.gold_debit-l.gold_credit))>.002 OR"
            " ABS(SUM(l.cash_debit-l.cash_credit))>.005").fetchall()
        tmp = c.execute("SELECT COUNT(*) FROM journal_entries WHERE doc_no"
                        " LIKE '~TMP%'").fetchone()[0]
        orphan = c.execute(
            "SELECT COUNT(*) FROM journal_lines WHERE entry_id NOT IN"
            " (SELECT id FROM journal_entries)").fetchone()[0]
        bad = integrity.verify(c) if hasattr(integrity, "verify") else None
    return [tuple(r) for r in off], tmp, orphan, bad


print("── 1) كل عملية: «تعديل» يفتحها، والحفظ بلا تغيير لا يغيّر شيئاً")
SCREEN_OF, PAYDLG = {}, []
mfg_costs_screen.SalaryEditDialog.exec_ = lambda s: (
    PAYDLG.append(s.windowTitle()), QtWidgets.QDialog.Accepted)[1]
ENTRY_KIND = []
for name, eid in E.items():
    if name in ("عكس المستحق", "زيادة وزن طقم"):
        continue
    dlg = []
    doc_host_dialog.DocHostDialog.exec_ = lambda s: dlg.append(s) or 0
    a, b0 = state(eid), books()
    scr = press_edit(living(eid))
    if dlg:
        scr = dlg[0].screen
    if isinstance(scr, mfg_costs_screen.MfgCostsScreen):
        check(f"{name}: يفتح نافذة تعديل راتبه في شهره ويُحفظ كما هو",
              not ERR and PAYDLG and scr.period() == PER
              and not diff(a, state(eid)) and books() == b0,
              (ERR, PAYDLG, scr.period(), diff(a, state(eid))))
        continue
    if isinstance(scr, QtWidgets.QScrollArea):
        scr = scr.widget()
    if isinstance(scr, wo_adjust_dialog.QtWidgets.QDialog):
        continue
    scr, on, save = editor(scr)
    if not on():
        check(f"{name}: يُفتح للتعديل", False, (ERR, type(scr).__name__))
        continue
    SCREEN_OF[name] = type(scr).__name__
    if scr is getattr(win.journal_screen, "real", None) and \
            name != "قيد يومي":
        ENTRY_KIND.append(name)
    ERR.clear()
    save()
    settle(40)
    z, b1 = state(eid), books()
    check(f"{name}: يُفتح في شاشته ويُحفظ بلا أي تغيير", not ERR
          and SAID and not on() and not diff(a, z) and b0 == b1,
          (ERR, SAID, on(), diff(a, z), diff(b0, b1)))
print("  · تُعدَّل في «القيود اليومية» بقيدها نفسه: "
      + " · ".join(ENTRY_KIND))
check("ولا قيد مؤقت ولا سطر يتيم ولا قيد غير متوازن",
      guard()[:3] == ([], 0, 0), guard())

print("── 2) تغيير المبلغ: في مكانه — ويتبعه مستنده")
J = win.journal_screen.real


def change(eid, fn, note=None):
    """يفتح القيد ويغيّر خلاياه بـ fn(الأسطر) ثم يحفظ."""
    scr = press_edit(eid)
    assert scr is J, (ERR, type(scr))
    fn([[J.lines.cellWidget(r, c) for c in range(5)]
        for r in range(J.lines.rowCount())])
    if note is not None:
        J.desc.setText(note)
    ERR.clear()
    J._save_btn.click()
    settle(40)
    if ERR:
        J.cancel_edit()
    return list(ERR)


def scale(f):
    """كل المبالغ مضروبةً — فيبقى القيد متوازناً."""
    def go(rows):
        for r in rows:
            for w in r[1:]:
                w.setValue(round(w.value() * f, 3))
    return go


def keeps(a, z):
    k = ("id", "doc_no", "created_at", "source_table", "source_id",
         "created_by")
    return all(a["قيد"].get(x) == z["قيد"].get(x) for x in k)


for name in ("رصيد افتتاحي لجهة", "مصروف مستحق", "مصروف مقدّم", "سلفة موظف",
             "مخصص نهاية الخدمة", "مخصص الزكاة", "إطفاء مصروف مقدّم",
             "جرد صندوق الكسر", "تصفير كسور"):
    a = state(E[name])
    e = change(E[name], scale(2), note="صُحّح المبلغ")
    z = state(E[name])
    dbl = all(abs(x[i] * 2 - y[i]) < .011 for x, y in zip(a["أسطر"],
                                                         z["أسطر"])
              for i in (1, 2, 3, 4))
    check(f"{name}: المبلغ ضِعفه، والرقم والوقت والمصدر كما هي",
          not e and dbl and keeps(a, z)
          and z["قيد"]["user_note"] == "صُحّح المبلغ", (e, diff(a, z)))
with db(readonly=True) as c:
    rv = state(E["عكس المستحق"])["أسطر"]
    pp = c.execute("SELECT amount FROM prepaid_items").fetchone()[0]
    adv = c.execute("SELECT amount FROM payroll_ledger WHERE kind='advance'"
                    " AND is_deleted=0").fetchone()[0]
    st = dict(c.execute("SELECT * FROM stocktakes WHERE mode='bulk' OR"
                        " mode<>'itemized' ORDER BY id").fetchone())
check("عكسُ المستحق في اليوم التالي تبع مبلغه الجديد (1554)",
      {x[3] + x[4] for x in rv} == {1554.0}, rv)
check("وسجلّ المصروف المقدّم صار 2400", pp == 2400, pp)
check("وسلفة الموظف في سجلّ الرواتب 1000", adv == 1000, adv)
check("وفرق الجرد وقيمته الفعلية في سجلّ الجرد",
      abs(st["ledger_value"] + st["diff"] - st["actual_value"]) < .002, st)
txt = [x[5] for x in state(E["جرد صندوق الكسر"])["أسطر"] if x[5]]
check("وبيان سطره بالوزن الفعلي الجديد لا القديم",
      len(txt) == 1 and txt[0].endswith(f"فعلي {st['actual_value']:.2f}"),
      txt)

a = state(E["رصيد افتتاحي"])


def bump(rows):
    """النقد 90,000 ← 95,000 والكسر +10 جم، ومقابلهما في رأس المال."""
    done = set()
    for r in rows:
        if r[3].value() == 90000:
            r[3].setValue(95000)
            done.add("ن")
        if r[1].value() == 330:
            r[1].setValue(340)
            done.add("ذ")
        if r[4].value() == 90000:
            r[4].setValue(95000)
            done.add("م")
        if r[2].value() == 330:
            r[2].setValue(340)
            done.add("ر")
    assert done == set("نذمر"), done


e = change(E["رصيد افتتاحي"], bump)
z = state(E["رصيد افتتاحي"])
check("رصيد افتتاحي جامع: نقدُه وكسرُه يتغيّران بعيارهما، والرقم والوقت كما هما",
      not e and keeps(a, z) and
      round(sum(k * w / 18 for k, w in z["كسر"])
            - sum(k * w / 18 for k, w in a["كسر"]), 1) == 10.0,
      (e, a["كسر"], z["كسر"]))
a = state(E["إهلاك شهر"])
e = change(E["إهلاك شهر"], scale(1.5))
with db(readonly=True) as c:
    run = c.execute("SELECT id, total FROM depreciation_runs WHERE entry_id=?",
                    (E["إهلاك شهر"],)).fetchone()
    parts = [r[0] for r in c.execute("SELECT amount FROM depreciation_lines"
                                     " WHERE run_id=? ORDER BY amount DESC",
                                     (run[0],))]
tot = sum(x[3] for x in state(E["إهلاك شهر"])["أسطر"])
check("إهلاك: مجموعه وسطرُ كل أصلٍ في سجلّ الأصول يتبعان قيده", not e
      and abs(run[1] - tot) < .011 and abs(sum(parts) - tot) < .011
      and len(parts) == 2 and all(p > 0 for p in parts), (e, run[1], parts))


a = state(E["إقفال دورة الصب"])
e = change(E["إقفال دورة الصب"], scale(2))
z = state(E["إقفال دورة الصب"])
check("إقفال دورة الصب: وزنه في سجلّ الصب يتبع قيده", not e and keeps(a, z)
      and abs(z["مستند"]["equiv18"] - 2 * a["مستند"]["equiv18"]) < .011,
      (e, a["مستند"], z["مستند"]))
with db() as c:
    c.execute(OPEN, (0,))
    LOSS5130 = acc_id(c, "5130")


def other(rows):
    for r in rows:
        if r[1].value():
            r[0].setCurrentIndex(r[0].findData(LOSS5130))
        for w in r[1:3]:
            w.setValue(w.value() * 2)


e = change(E["تسوية فاقد"], scale(1))
check("تسوية فاقدٍ على حسابٍ صار رئيسياً: يُقال أن يُختار حسابٌ فرعي",
      e and "اختر حساباً فرعياً" in e[0], e)
a = state(E["تسوية فاقد"])
e = change(E["تسوية فاقد"], other)
z = state(E["تسوية فاقد"])
check("ثم تُحفظ على الحساب الفرعي ووزنها في سجلّها",
      not e and keeps(a, z) and z["مستند"]["weight"] == 2.4,
      (e, z["مستند"]))


def out_of_books(rows):
    for r in rows:
        for w in r[1:3]:
            w.setValue(round(w.value() * 2, 3))


b0 = books()
e = change(E["جرد بالباركود"], out_of_books)
check("جردٌ بالباركود: وزنه وزنُ أطقمه فلا يُكتب باليد — يُقال السبب والطريق",
      e and "الأطقم المفقودة" in e[0] and "أعد الجرد" in e[0]
      and books() == b0, e)

print("── 3) الشاشات التي لم يكن لها تعديل")
eid = E["فواقد الورشة"]
a = state(eid)
W_ = press_edit(eid)
check("فواقد الورشة: السند معبّأً بوزنه وعياره", W_.is_editing
      and W_.weight.value() == 1.75 and W_.karat.currentData() == 21,
      (ERR, type(W_).__name__))
W_.weight.setValue(2.1)
W_._save_btn.click()
settle(40)
z = state(eid)
check("ويُحفظ بوزنه الجديد برقمه ووقته", not ERR and keeps(a, z)
      and z["مستند"]["actual_weight"] == 2.1
      and z["مستند"]["doc_no"] == a["مستند"]["doc_no"]
      and max(x[1] for x in z["أسطر"]) == 2.45, (ERR, diff(a, z)))
from ui.wo_adjust_dialog import WorkOrderAdjustDialog  # noqa: E402

opened = []
_ex = WorkOrderAdjustDialog.exec_
WorkOrderAdjustDialog.exec_ = lambda s: opened.append(s) or 0
press_edit(E["زيادة وزن طقم"])
scr_now = win._current_page()
check("تسوية وزن الطقم: تُفتح بوزن طقمها (لا التوريد ولا القيد)",
      not ERR and not getattr(win.production_screen.real, "is_editing",
                              False) and not J.is_editing,
      (ERR, opened))
WorkOrderAdjustDialog.exec_ = _ex
press_edit(E["عكس المستحق"])
check("عكسُ المستحق: يُفتح المستحق نفسه — فيتغيّران معاً",
      J.is_editing and J.editing_entry_id == E["مصروف مستحق"],
      (ERR, J.editing_entry_id))
J.cancel_edit()
check("«إلغاء التعديل» يعيد شاشة القيود كما كانت", not J.is_editing
      and not J._entry_name and "«" not in J._save_btn.text(),
      J._save_btn.text())

print("── 4) من الشاشات الأخرى: سجل العمليات · البحث · المشتريات")
from ui.operations_screen import OperationsScreen  # noqa: E402
from ui.transaction_log_screen import TransactionLogScreen  # noqa: E402

for cls, row, want in (
        (OperationsScreen, ("vouchers", "سند قبض"), "vouchers_screen"),
        (OperationsScreen, ("invoices", "مبيعات"), "sales_screen")):
    s = cls({"id": 1, "username": U, "role": "admin", "role_local": "admin"})
    with db(readonly=True) as c:
        sid = c.execute("SELECT source_id FROM journal_entries WHERE id=?",
                        (living(E[row[1]]),)).fetchone()[0]
    s._selected = lambda: {"src": row[0], "id": sid}
    s.window = lambda: win
    ERR.clear()
    s.do_edit()
    settle()
    t = getattr(getattr(win, want, None), "real", None)
    check(f"البحث في العمليات: «{row[1]}» يُفتح في شاشته",
          not ERR and t is not None and editor(t)[1](), (ERR, t))
    if t is not None:
        t.cancel_edit()
s = TransactionLogScreen({"id": 1, "username": U, "role": "admin",
                          "role_local": "admin"})
s.window = lambda: win
for name in ("رصيد افتتاحي لجهة", "سند صرف"):
    s._entry = lambda n=name: E[n]
    ERR.clear()
    s.edit_selected()
    settle()
    t = J if name != "سند صرف" else win.vouchers_screen.real
    check(f"سجل العمليات: «{name}» يُفتح للتعديل", not ERR and t.is_editing,
          ERR)
    t.cancel_edit()

print("── 5) ما لا يُعدَّل: السبب وطريق التصحيح — ولا تُفتح شاشة")
with db() as c:
    t1 = tax_invoices.create_invoice(c, CUST, [item("705")], TODAY, U, "wage")
    p1 = set_purchases.create_purchase(c, SUP, TODAY, "SP-1", [
        {"wo_no": "X9", "registered": 4, "standing": 4, "karat": 18,
         "wage": 5}], U)
    te, pe = t1["entry_id"], p1["entry_id"]
    ye = closing.run_year_end_closing(c, D0.year, U, open_next_year=True)
    mid = c.execute("SELECT ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM"
                    " journal_lines l JOIN journal_entries e ON e.id="
                    "l.entry_id AND e.is_deleted=0 JOIN accounts a ON a.id="
                    "l.account_id WHERE a.code='6100' AND e.entry_date<=?",
                    (f"{D0.year}-12-31",)).fetchone()[0]
check("إقفال سنةٍ فيها تسكيرٌ نقدي مع افتتاح التالية: يتمّ ومركز التسكير"
      " يُدوَّر معها", ye["opening_entry"] and not mid
      and books().get("6100", (0, 0))[1] != 0, (ye, mid))
b0 = books()
for name, eid, say in (
        ("فاتورة مبيعات ضريبية", te, ("ضريبي", "مرتجع")),
        ("فاتورة مشتريات ضريبية", pe, ("ضريبية", "مرتجع مشتريات")),
        ("إقفال السنة", ye["close_entry"], ("إقفال السنة", "أعد الإقفال")),
        ("افتتاح السنة", ye["opening_entry"], ("افتتاح", "أعد الإقفال"))):
    press_edit(eid)
    check(f"{name}: رسالةٌ واحدة بالسبب والطريق",
          len(ERR) == 1 and all(x in ERR[0] for x in say)
          and "من شاشته" not in ERR[0] and not J.is_editing
          and books() == b0, ERR)
from models import doc_delete  # noqa: E402

with db() as c:
    doc_delete.delete(c, E["سند صرف"], U, "تجربة")
press_edit(E["سند صرف"])
check("عمليةٌ حُذفت: «حدّث الكشف» لا شاشةٌ فارغة",
      len(ERR) == 1 and "محذوف" in ERR[0], ERR)
was = win.screens.copy()
real = win.edit_targets["vouchers"]
win.edit_targets["vouchers"] = (object(), "load_document")
press_edit(E["سند قبض"])
check("شاشةٌ غير مفعّلة في الحساب: يُقال اسمها ومن يفعّلها",
      len(ERR) == 1 and "سندات قبض/صرف" in ERR[0]
      and "الحسابات والإيقاف" in ERR[0], ERR)
win.edit_targets["vouchers"] = real

print("── 6) لا أحد يعدّل من غير الجهاز المأذون، ولا في سنةٍ مقفلة")
from services import desk_guard  # noqa: E402

orig = desk_guard.require


def _no(conn, what=""):
    raise ValueError("قراءة فقط")


desk_guard.require = _no
b0 = books()
with db(readonly=True) as c:
    ls = entry_edit._lines(c, E["مصروف مستحق"])
try:
    with db() as c:
        entry_edit.save(c, E["مصروف مستحق"], DAY(2), ls, "", U)
    got = ""
except ValueError as ex:
    got = str(ex)
desk_guard.require = orig
check("حارسُ الجهاز يعمل على هذا الحفظ كغيره", got == "قراءة فقط"
      and books() == b0, got)
bad = [dict(x) for x in ls]
bad[0]["cash_debit"] = 5
try:
    with db() as c:
        entry_edit.save(c, E["مصروف مستحق"], DAY(2), bad, "", U)
    got = ""
except ValueError as ex:
    got = str(ex)
check("قيدٌ غير متوازن يُرفض ولا يبقى منه شيء", got and books() == b0, got)
from models import fiscal  # noqa: E402

with db() as c:
    fiscal.set_lock(c, DAY(1), U)
press_edit(E["رصيد افتتاحي لجهة"])
check("فترةٌ مقفلة: يُقال ذلك قبل الفتح", len(ERR) == 1 and "مقفلة" in ERR[0]
      and not J.is_editing, ERR)
with db() as c:
    fiscal.set_lock(c, "", U)
check("وفي النهاية: لا قيد مؤقت ولا يتيم ولا غير متوازن",
      guard()[:3] == ([], 0, 0), guard())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
