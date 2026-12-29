"""كشف الحساب: زرّ «🗑 حذف» يحذف العملية — كل نوعٍ من العمليات (5.12.107).

    python3 tools/check_statement_delete.py

يُنفّذ كل عمليةٍ بدالّتها، ثم يفتح كشف حسابها ويحدّد سطرها ويضغط زرّ
«حذف» نفسه، ويقارن **صورة الدفاتر كاملةً** قبل العملية وبعد حذفها: أرصدة
كل حساب، وحالة كل طقمٍ ووزنه، وصناديق الكسر بأعيرتها، وسجلات المستندات.
أي فرقٍ يعني أثراً باقياً. ثم: رمز المدير يُسأل لكل حذف، والرفض بسببه،
والكشف يبقى في موضعه بعد الحذف، واليومية (كل الحسابات) تحذف كذلك.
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
GUARD = "off" if "--off" in sys.argv else "on"
T = tempfile.mkdtemp(prefix="stdel_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = GUARD
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import (assets, closing, doc_restore, fixing, fractions,  # noqa
                    inventory, invoices, journal, melting, payroll,
                    period_end, purchases, set_purchases, stocktake, vouchers,
                    workshop_losses as wl)
from models import tax_free as tf  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import desk_guard, manager_web as mweb  # noqa: E402

OK, BAD = [], []
R = random.Random(5107)


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D0 = datetime.date.today().isoformat()
PER = D0[:7]
U = "t"
DOCS = ("invoices", "vouchers", "fixing_ops", "melting_ops", "shrinkage_ops",
        "purchases", "workshop_losses", "fixed_assets", "prepaid_items",
        "set_purchases", "tax_sales", "stocktakes", "payroll_ledger")


def snap():
    """صورة الدفاتر: كل ما قد يبقى أثره بعد حذفٍ ناقص."""
    with db(readonly=True) as c:
        s = {"أرصدة": {r[0]: (r[1] or 0, r[2] or 0) for r in c.execute(
            "SELECT a.code, ROUND(SUM(l.gold_debit-l.gold_credit),3),"
            " ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            " JOIN accounts a ON a.id=l.account_id GROUP BY a.code")
            if r[1] or r[2]}}
        # بطاقاتٌ أنشأتها العملية وحُذفت معها لا تُقارن — والحية كلها
        s["أطقم"] = [tuple(r) for r in c.execute(
            "SELECT work_order_no, status, ROUND(gold_weight,3),"
            " ROUND(small_stones,3), ROUND(big_stones,3),"
            " ROUND(registered_weight,3),"
            " ROUND(COALESCE(remaining_weight, registered_weight),3)"
            " FROM work_orders WHERE is_deleted=0 ORDER BY id")]
        s["كسر"] = [tuple(r) for r in c.execute(
            "SELECT karat, ROUND(SUM(actual_delta),3) w FROM scrap_moves"
            " WHERE is_deleted=0 GROUP BY karat HAVING w<>0")]
        for t in DOCS:
            try:
                s[t] = c.execute(f"SELECT COUNT(*) FROM {t} WHERE"
                                 " is_deleted=0").fetchone()[0]
            except Exception:                             # noqa: BLE001
                s[t] = 0
        for t in ("depreciation_runs", "depreciation_lines"):
            try:
                s[t] = c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except Exception:                             # noqa: BLE001
                s[t] = 0
        s["رواتب مرحّلة"] = c.execute(
            "SELECT COUNT(*) FROM mfg_salaries WHERE is_posted=1"
        ).fetchone()[0]
    return s


def diff(a, b):
    out = {}
    for k in a:
        if a[k] == b[k]:
            continue
        if isinstance(a[k], dict):
            out[k] = {x: (a[k].get(x), b[k].get(x))
                      for x in {*a[k], *b[k]} if a[k].get(x) != b[k].get(x)}
        elif isinstance(a[k], list):
            out[k] = ([x for x in a[k] if x not in b[k]],
                      [x for x in b[k] if x not in a[k]])
        else:
            out[k] = (a[k], b[k])
    return out


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.general_ledger_screen as gls  # noqa: E402

ASKED, SAID, ERRS = [], [], []
YES = [True]
gls.ask = lambda p, t, *a, **k: (ASKED.append(str(t)), YES[0])[1]
gls.info = lambda p, t, *a, **k: SAID.append(str(t))
gls.err = lambda p, t, *a, **k: ERRS.append(str(t))


def pump(ms=0):
    end = QtCore.QTime.currentTime().addMSecs(ms)
    app.processEvents()
    while QtCore.QTime.currentTime() < end:
        app.processEvents(QtCore.QEventLoop.AllEvents, 20)


with db() as c:
    A = add_entity(c, "محل الياسمين", "customer", username=U)
    SUP = add_entity(c, "مورد الفضي", "supplier", username=U,
                     vat_number="300000000000003")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{800 + i}", "model_no": "M1",
         "gold": round(R.uniform(5, 30), 2),
         "small_stones": round(R.uniform(0, .5), 2),
         "big_stones": round(R.uniform(0, 1), 2), "wage_per_gram": 12}
        for i in range(14)], D0, U)
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    journal.manual_entry(c, D0, "تمويل", [
        {"account_id": acc_id(c, "1400"), "cash_debit": 90000},
        {"account_id": acc_id(c, "3110"), "cash_credit": 90000}], U)
    vouchers.create_voucher(c, "receipt", D0, U, entity_id=A, rows=[
        {"kind": "gold", "weight": 50, "karat": 21},
        {"kind": "gold", "weight": 60, "karat": 18}])
    invoices.create_sale(c, A, [{"work_order_id": W["812"]},
                                {"work_order_id": W["813"]}], D0, U,
                         apply_vat=False)
    EMP = payroll.add_employee(c, "موظف الإدارة", 4000, U)
    EMP = EMP["id"] if isinstance(EMP, dict) else EMP

gl = gls.GeneralLedgerScreen({"username": U, "role_local": "accountant",
                              "role": "accountant"})
gl.resize(1300, 760)
gl.show()
gl.refresh()
pump(50)
DEL = [b for b in gl.findChildren(QtWidgets.QPushButton) if "حذف" in b.text()]


def entry_code(eid):
    with db(readonly=True) as c:
        return c.execute(
            "SELECT a.code FROM journal_lines l JOIN accounts a ON"
            " a.id=l.account_id WHERE l.entry_id=? ORDER BY l.id LIMIT 1",
            (eid,)).fetchone()[0]


def pick(eid, wait=0):
    """يفتح كشف حساب القيد ويحدّد سطره — كما يفعل المستخدم."""
    gl.refresh()
    # رصيد الجهة الافتتاحي مؤرَّخ 2000، والإهلاك بآخر الشهر
    gl.d_from.setDate(QtCore.QDate(1999, 1, 1))
    # حتى بعد نهاية السنة التالية: افتتاحها مؤرَّخ أول يناير منها، أيّاً
    # كان اليوم (في يناير كان الفحص يفشل وحده)
    gl.d_to.setDate(QtCore.QDate.currentDate().addMonths(14))
    gl.open_for_code(entry_code(eid))
    pump(wait)
    for i, r in enumerate(gl.rows):
        if r.get("eid") == eid:
            gl.table.setCurrentCell(i, 0)
            return i
    return -1


def last_entry():
    with db(readonly=True) as c:
        return c.execute("SELECT MAX(id) FROM journal_entries WHERE"
                         " is_deleted=0").fetchone()[0]


def press(eid, wait=0):
    del ASKED[:], SAID[:], ERRS[:]
    at = pick(eid, wait)
    DEL[0].click()
    return at


def case(name, make, before=None, eid=None):
    """عمليةٌ ثم حذفها من الكشف: الدفاتر كما كانت قبلها بالضبط."""
    try:
        if before:
            with db() as c:
                before(c)
        s0 = snap()
        with db() as c:
            got = make(c)
    except Exception as e:                                # noqa: BLE001
        check(f"{name}: تُنفَّذ", False, f"{type(e).__name__}: {e}"[:300])
        return
    e = (eid(got) if eid else None) or last_entry()
    changed = bool(diff(s0, snap()))
    at = press(e)
    d = diff(s0, snap())
    check(f"{name}: حُذفت والدفاتر كما كانت قبلها",
          at >= 0 and changed and not ERRS and len(SAID) == 1 and not d,
          (at, changed, ERRS, SAID, d))


print(f"── 1) زرّ «حذف» في كشف الحساب (حارس المخزون {GUARD})")
check("زرٌّ واحد «🗑 حذف» — ولا أثر لـ«عكس بمستند جديد»",
      len(DEL) == 1 and DEL[0].text().strip() == "🗑 حذف"
      and not any("بمستند" in b.text()
                  for b in gl.findChildren(QtWidgets.QPushButton)),
      [b.text() for b in DEL])

print("── 2) كل نوع عملية: قبلها = بعد حذفها")
case("مبيعات", lambda c: invoices.create_sale(
    c, A, [{"work_order_id": W["800"]}, {"work_order_id": W["801"]}], D0, U,
    apply_vat=False))
case("مبيعات بخصم", lambda c: invoices.create_sale(
    c, A, [{"work_order_id": W["800"]}], D0, U, apply_vat=False,
    discount={"cash": 5}))
case("مرتجع مبيعات", lambda c: invoices.create_sale_return(
    c, A, [{"work_order_id": W["812"]}], D0, U, apply_vat=False))
case("مشتريات (شاشة المشتريات والمرتجع)", lambda c: invoices.create_purchase(
    c, SUP, [{"work_order_id": W["813"], "wage_override": 9}], D0, U,
    apply_vat=False))
case("سند قبض ذهب ونقد", lambda c: vouchers.create_voucher(
    c, "receipt", D0, U, entity_id=A, rows=[
        {"kind": "gold", "weight": 7.35, "karat": 21},
        {"kind": "gold", "weight": 3.2, "karat": 22},
        {"kind": "cash", "amount": 120.5}]))
case("سند صرف ذهب ونقد", lambda c: vouchers.create_voucher(
    c, "payment", D0, U, entity_id=SUP, rows=[
        {"kind": "gold", "weight": 4.1, "karat": 18},
        {"kind": "cash", "amount": 300}]))
case("قيد يومي", lambda c: journal.manual_entry(c, D0, "إيجار", [
    {"account_id": acc_id(c, "5810"), "cash_debit": 250},
    {"account_id": acc_id(c, "1400"), "cash_credit": 250}], U))
for k, ar in (("gold", "ذهب"), ("cash", "نقد"), ("both", "ذهب ونقد")):
    case(f"تسكير {ar}", lambda c, k=k: fixing.create_fixing(
        c, A, 3.5, 210, D0, U, kind=k))
case("توريد", lambda c: inventory.create_work_orders_batch(c, [
    {"wo_no": "900", "model_no": "M1", "gold": 5.5, "small_stones": .1,
     "big_stones": .4, "wage_per_gram": 10},
    {"wo_no": "901", "model_no": "M2", "gold": 8, "small_stones": 0,
     "big_stones": 0, "wage_per_gram": 10}], D0, U))
case("توريد إيطالي (رقمٌ تجميعي)", lambda c: inventory.create_work_orders_batch(
    c, [{"wo_no": "0010", "model_no": "", "gold": 40, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 3}], D0, U),
     before=lambda c: inventory.create_work_orders_batch(c, [
         {"wo_no": "0010", "model_no": "", "gold": 25, "small_stones": 0,
          "big_stones": 0, "wage_per_gram": 3}], D0, U))
case("زيادة وزن طقم", lambda c: inventory.adjust_or_delete_wo(
    c, W["802"], U, new_gold=31.25, new_small=.05, new_big=.9))
check("   والتأكيد يسمّيها تسويةً باسم الطقم لا «توريد»",
      ASKED and "زيادة في الباركود 802" in ASKED[0]
      and "توريد" not in ASKED[0], ASKED)
case("نقص وزن طقم", lambda c: inventory.adjust_or_delete_wo(
    c, W["803"], U, new_gold=4.1, new_small=.02, new_big=0))
case("حذف طقمٍ من بطاقته", lambda c: inventory.adjust_or_delete_wo(
    c, W["804"], U, delete=True))


def sold_back(c):
    invoices.create_sale(c, A, [{"work_order_id": W["805"]}], D0, U,
                         apply_vat=False)
    invoices.create_sale_return(c, A, [{"work_order_id": W["805"]}], D0, U,
                                apply_vat=False)


case("تسوية وزن طقمٍ بِيع ثم رُدّ", lambda c: inventory.adjust_or_delete_wo(
    c, W["805"], U, new_gold=33, new_small=.1, new_big=.2), before=sold_back)
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "980", "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 1}], D0, U)
    adj = inventory.adjust_or_delete_wo(c, c.execute(
        "SELECT id FROM work_orders WHERE work_order_no='980'"
        ).fetchone()[0], U, new_gold=12)["entry_id"]
    be = c.execute("SELECT entry_id FROM work_orders WHERE"
                   " work_order_no='980'").fetchone()[0]
    inventory.update_supply_batch(c, be, [
        {"id": c.execute("SELECT id FROM work_orders WHERE work_order_no="
                         "'980'").fetchone()[0], "wo_no": "980",
         "model_no": "M1", "gold": 13, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 1}], D0, U)
press(adj)
with db(readonly=True) as c:
    from models import stock_guard
    g980 = c.execute("SELECT registered_weight FROM work_orders WHERE"
                     " work_order_no='980'").fetchone()[0]
    gap = stock_guard.worked(c)["diff"]
# توريده 10 ← زيادة 2 (12) ← عُدّل توريده إلى 13 (15) ← حُذفت الزيادة: 13
check("تسويةٌ عُدّل التوريد بعدها: يُنزَع فرقها وحده فيعود وزن توريده (13)",
      not ERRS and abs(g980 - 13) < .001 and abs(gap) < .001,
      (ERRS, g980, gap))
case("صرف للصب", lambda c: melting.create_disbursement(
    c, [{"karat": 21, "weight": 10}, {"karat": 18, "weight": 4}],
    D0, U))
case("قبض من الصب", lambda c: melting.create_receipt(
    c, [{"karat": 18, "weight": 6}], D0, U),
    before=lambda c: melting.create_disbursement(
        c, [{"karat": 18, "weight": 8}], D0, U))
case("جرد صندوق الكسر (عجز)", lambda c: stocktake.create_bulk_stocktake(
    c, "1310", 60, D0, U))
case("جرد الأطقم بالباركود (طقمان مفقودان)",
     lambda c: stocktake.create_itemized_reconcile(
         c, [r[0] for r in c.execute(
             "SELECT work_order_no FROM work_orders WHERE is_deleted=0 AND"
             " status='in_stock' AND work_order_no NOT IN ('806','807')")],
         D0, U))
LOSS_ACC = None
with db(readonly=True) as c:
    for a in wl.accounts(c):
        if a["code"] not in ("1200", "1210"):
            LOSS_ACC = a["id"]
            break
for kind, ar in (("payment", "قبض"), ("receipt", "صرف")):
    case(f"فواقد الورشة ({ar})", lambda c, kind=kind: wl.create_loss(
        c, LOSS_ACC, 0, D0, U, kind=kind, karat=21, actual_weight=1.75))
with db(readonly=True) as c:
    _del = [r for r in doc_restore.deleted_docs(c)
            if "فواقد" in str(dict(r)) or "WL-" in str(dict(r))]
check("   وسند الفاقد المحذوف في «المحذوفة» ليُستعاد", bool(_del), _del)
case("مشتريات ومصروفات آجلة", lambda c: purchases.create_purchase(
    c, "expense", SUP, "صيانة", 400, 60, D0, U, supplier_invoice_no="N-1",
    account_code="5830"))
case("مشتريات نقداً", lambda c: purchases.create_purchase(
    c, "expense", SUP, "ضيافة", 100, 15, D0, U, supplier_invoice_no="N-2",
    account_code="5850", pay_mode="cash"))
case("مرتجع مصروفات", lambda c: purchases.create_purchase(
    c, "expense", SUP, "صيانة", 50, 7.5, D0, U, supplier_invoice_no="N-3",
    account_code="5830", is_return=True))
case("مشتريات ضريبية بلا ضريبة (إدخال يدوي)",
     lambda c: set_purchases.create_purchase(
         c, SUP, D0, "P-9", [{"wo_no": "X1", "weight": 5, "registered": 5,
                              "karat": 18, "wage": 10}], U, mode="free",
         vat=False))
case("مبيعات عادية (شاشة المبيعات الضريبية)", lambda c: tf.create_sale(
    c, A, [{"wo_no": "X1", "weight": 3, "karat": 18, "wage": 10}], D0, U,
    "wage", vat=False))
case("سلفة موظف", lambda c: payroll.give_advance(c, EMP, 500, "1400", D0, U))
case("استحقاق رواتب الإدارة", lambda c: payroll.run_accrual(c, PER, U, D0))
case("صرف رواتب الإدارة", lambda c: payroll.pay_salaries(
    c, PER, "1400", D0, U),
    before=lambda c: payroll.run_accrual(c, PER, U, D0))
case("مصروف مقدّم", lambda c: period_end.prepaid_add(
    c, "إيجار", "5810", 1200, D0, 12, U, mode="paid"))
case("إطفاء مصروف مقدّم", lambda c: period_end.prepaid_amortize(c, D0, U),
     before=lambda c: period_end.prepaid_add(
         c, "تأمين", "5810", 2400, f"{int(D0[:4])}-01-01", 24, U,
         mode="paid"))
case("إهلاك شهر", lambda c: assets.run_depreciation(c, PER, U),
     before=lambda c: assets.add_asset(
         c, "مكينة ليزر", acc_id(c, "1740"), 60000, 60,
         f"{int(D0[:4]) - 1}-01-01", salvage=6000, username=U))
with db() as c:
    again = assets.run_depreciation(c, PER, U)
check("   وبعد حذفه يُحسب الشهر من جديد (كان يبقى «سبق إهلاكه»)",
      bool(again), again)
case("رصيد افتتاحي لجهةٍ جديدة", lambda c: add_entity(
    c, "عميل جديد", "customer", username=U, open_cash=500, open_gold=3),
    eid=lambda r: last_entry())


def accrue(c):
    period_end.accrue_expense(c, "5810", 777, D0, U)
    return c.execute("SELECT id FROM journal_entries WHERE is_deleted=0 AND"
                     " source_table='accrual' ORDER BY id DESC").fetchone()[0]


def live(src):
    with db(readonly=True) as c:
        return c.execute("SELECT COUNT(*) FROM journal_entries WHERE"
                         " source_table=? AND is_deleted=0",
                         (src,)).fetchone()[0]


with db() as c:
    ae = accrue(c)
rev = live("accrual_rev")
press(ae)
check("استحقاق: يُحذف ومعه عكسُه في الشهر التالي",
      not ERRS and rev == 1 and live("accrual") == live("accrual_rev") == 0,
      (ERRS, rev, live("accrual"), live("accrual_rev")))


def frac(c):
    journal.manual_entry(c, D0, "كسر", [
        {"account_id": acc_id(c, "1500"), "cash_debit": .01},
        {"account_id": acc_id(c, "3110"), "cash_credit": .01}], U)


case("تصفير كسور", lambda c: fractions.zero_account(
    c, acc_id(c, "1500"), U), before=frac)

Y = int(D0[:4])
s0 = snap()
with db() as c:
    ye = closing.run_year_end_closing(c, Y, U, open_next_year=True)
mid = snap()
press(ye["opening_entry"])
check("افتتاح السنة الجديدة: يُحذف ومعه قيد إغلاقها الدفتري (متعاكسان)",
      not ERRS and mid["أرصدة"] == snap()["أرصدة"] != s0["أرصدة"]
      and live("year_open") == 0 and live("year_close") == 1,
      (ERRS, diff(mid, snap()), live("year_open"), live("year_close")))
press(ye["close_entry"])
check("ثم قيد إقفال النتيجة: الدفاتر كما كانت قبل الإقفال",
      not ERRS and not diff(s0, snap()), (ERRS, diff(s0, snap())))

print("── 3) ما لا يُحذف: يُقال سببه ولا يُمسّ شيء")
with db() as c:
    ap = purchases.create_purchase(
        c, "asset", SUP, "خزنة حديد", 12000, 1800, D0, U,
        supplier_invoice_no="N-7", account_code="1740", life_months=60)
    ape = c.execute("SELECT id FROM journal_entries WHERE source_table="
                    "'purchases' AND is_deleted=0 ORDER BY id DESC"
                    ).fetchone()[0]
    assets.run_depreciation(
        c, (datetime.date.today() + datetime.timedelta(days=45)
            ).isoformat()[:7], U)
s0 = snap()
press(ape)
check("شراء أصلٍ أُهلك منه: «احذف قيود إهلاكه أولاً»",
      len(ERRS) == 1 and "إهلاكه أولاً" in ERRS[0] and snap() == s0,
      (ERRS, SAID, diff(s0, snap())))
with db() as c:
    period_end.prepaid_add(c, "صيانة سنوية", "5810", 1200,
                           f"{int(D0[:4])}-01-01", 12, U, mode="paid")
    pe = c.execute("SELECT id FROM journal_entries WHERE source_table="
                   "'prepaid' AND is_deleted=0 ORDER BY id DESC").fetchone()[0]
    period_end.prepaid_amortize(c, D0, U)
s0 = snap()
press(pe)
check("مصروفٌ مقدّم أُطفئ منه: «احذف قيود إطفائه أولاً»",
      len(ERRS) == 1 and "إطفائه أولاً" in ERRS[0] and snap() == s0,
      (ERRS, SAID))
with db() as c:
    r = inventory.adjust_or_delete_wo(c, W["808"], U, new_gold=40)
    invoices.create_sale(c, A, [{"work_order_id": W["808"]}], D0, U,
                         apply_vat=False)
s0 = snap()
press(r["entry_id"])
check("تسوية طقمٍ بِيع بعدها: تُرفض ولا يختلّ الحساب",
      len(ERRS) == 1 and "808" in ERRS[0] and snap() == s0, (ERRS, SAID))
with db(readonly=True) as c:
    sup_e = c.execute("SELECT entry_id FROM work_orders WHERE id=?",
                      (W["808"],)).fetchone()[0]
press(sup_e)
check("توريدٌ بِيع من أطقمه: يُرفض بأرقامه", len(ERRS) == 1
      and "808" in ERRS[0] and snap() == s0, (ERRS, SAID))
gl.open_for_code("1400")
pump()
del ERRS[:], ASKED[:]
gl.table.setCurrentCell(len(gl.rows), 0)           # سطر الإجمالي
DEL[0].click()
check("سطر الإجمالي (لا عملية): «اختر سطر العملية»",
      len(ERRS) == 1 and "اختر" in ERRS[0] and not ASKED, (ERRS, ASKED))
YES[0] = False
with db() as c:
    vouchers.create_voucher(c, "receipt", D0, U, entity_id=A, rows=[
        {"kind": "cash", "amount": 64}])
e = last_entry()
s0 = snap()
press(e)
check("«لا» في التأكيد: لا شيء يُحذف", ASKED and not SAID and snap() == s0,
      (ASKED, SAID))
check("والتأكيد يقول أي عملية: التاريخ والرقم والجهة والمبلغ",
      D0 in ASKED[0] and "الياسمين" in ASKED[0] and "64" in ASKED[0]
      and "حذف" in ASKED[0], ASKED)
YES[0] = True

print("── 4) الكشف يبقى في موضعه، واليومية تحذف كذلك")
with db() as c:
    ids = []
    for i in range(40):
        journal.manual_entry(c, D0, f"حركة {i}", [
            {"account_id": acc_id(c, "1500"), "cash_debit": 10 + i},
            {"account_id": acc_id(c, "3110"), "cash_credit": 10 + i}], U)
        ids.append(c.execute("SELECT MAX(id) FROM journal_entries"
                             ).fetchone()[0])
at = press(ids[12], 600)       # بعد أن يستقرّ الكشف على آخره
pump(600)
check("بعد الحذف يُحدَّد ما يليها لا آخر الكشف",
      gl.table.currentRow() == at
      and gl.rows[gl.table.currentRow()]["eid"] == ids[13],
      (at, gl.table.currentRow(), len(gl.rows)))
at = press(ids[-1], 600)
pump(600)
check("وحذف آخر عمليةٍ يحدّد التي قبلها",
      gl.rows[min(gl.table.currentRow(), len(gl.rows) - 1)].get("eid")
      == ids[-2] and gl.table.currentRow() < len(gl.rows),
      (at, gl.table.currentRow(), len(gl.rows)))
gl.open_for_code("1500")
pump(600)
check("وفتحُ حسابٍ من جديد ينزل إلى آخره كما كان",
      gl.table.currentRow() == gl.table.rowCount() - 1,
      (gl.table.currentRow(), gl.table.rowCount()))
gl.table.setCurrentCell(8, 0)
gl.table.verticalScrollBar().setValue(0)
gl.refresh()                      # العودة بـ«رجوع» بعد تعديل مستند
pump(600)
check("والعودة من تعديل مستندٍ تُبقي الموضع (كانت تقفز إلى آخره)",
      gl.table.currentRow() == 8 and gl.rows[8]["eid"], gl.table.currentRow())
gl.account.setCurrentIndex(0)                       # ★ كل الحسابات
gl.load()
pump(600)
i = next((i for i, r in enumerate(gl.rows) if r.get("eid") == ids[20]), -1)
if i >= 0:
    gl.table.setCurrentCell(i, 0)
del ASKED[:], SAID[:], ERRS[:]
DEL[0].click()
with db(readonly=True) as c:
    gone = c.execute("SELECT is_deleted FROM journal_entries WHERE id=?",
                     (ids[20],)).fetchone()[0]
check("اليومية (كل الحسابات): الزرّ نفسه يحذف العملية المحددة",
      i >= 0 and gone == 1 and not ERRS, (i, gone, ERRS, gl.account.currentData()))

print("── 5) رمز المدير لكل حذف")
prompts = []
with db() as c:
    mweb.set_desk_pin(c, "2580", U)
    inventory.create_work_orders_batch(c, [
        {"wo_no": "950", "model_no": "M9", "gold": 5, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 1}], D0, U)
e = last_entry()
for ans, want in ((None, False), ("1111", False), ("2580", True)):
    desk_guard.set_prompt(lambda a, ans=ans: (prompts.append(a), ans)[1])
    desk_guard.reset()
    s0, n = snap(), len(prompts)
    press(e)
    ok = (snap() != s0) == want and len(prompts) == n + 1 \
        and bool(ERRS) != want
    check(f"توريد — الرمز {ans or 'أُلغي'}: "
          + ("يُحذف" if want else "لا يُحذف"), ok, (prompts, ERRS, SAID))
desk_guard.set_prompt(None)
with db() as c:
    mweb.set_desk_pin(c, "", U)

print("── 6) في الآخر: الدفتر متوازن والخزنة = أطقمها")
with db(readonly=True) as c:
    t = c.execute(
        "SELECT ROUND(SUM(l.gold_debit-l.gold_credit),3),"
        " ROUND(SUM(l.cash_debit-l.cash_credit),2) FROM journal_lines l JOIN"
        " journal_entries e ON e.id=l.entry_id AND e.is_deleted=0").fetchone()
    w = stock_guard.worked(c)
check("مجموع المدين = الدائن ذهباً ونقداً", (t[0], t[1]) == (0, 0), tuple(t))
print("   ", w)

if os.environ.get("SHOT"):
    gl.open_for_code("1500")
    pump(600)
    gl.table.setCurrentCell(12, 0)
    pump(100)
    gl.grab().save(os.environ["SHOT"])
if GUARD == "on":
    # وكلها ثانيةً وحارس المخزون موقوف (حسابات «محل» و«عميل»)
    import subprocess
    r = subprocess.run([sys.executable, __file__, "--off"],
                       capture_output=True, text=True, encoding="utf-8")
    check("وكل ما سبق كذلك وحارس المخزون موقوف", r.returncode == 0,
          [x for x in r.stdout.splitlines() if "✘" in x][:6]
          or r.stderr[-400:])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
