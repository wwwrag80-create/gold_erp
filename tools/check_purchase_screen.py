# -*- coding: utf-8 -*-
"""شاشة «المشتريات ومرتجع المشتريات» كما يستعملها صاحبها (5.12.133).

`check_purchase_invoices` يفحص القيود من تحت؛ وهذا يقود **الشاشة نفسها**:
يكتب السطر ويضيفه ويرحّل ويعدّل ويحذف ويستعيد ويعلّق، ويقرأ ما تقوله له
رسائلها — وبعد كل خطوةٍ: لا خطأ ظهر، والدفتر متوازن، والذهب المشغول يساوي
أوزان الأطقم في الخزنة، ورصيد المورد كما يُحسب باليد.

ما كان يقع وأُصلح:
  · فاتورةٌ ضريبية تقول «غير ضريبية»، و«من حساب» والذهب داخلٌ إليه.
  · تعديلٌ ينقل الفاتورة لموردٍ آخر أو يشغّل ضريبتها يقول «لا تغيير ·
    الوزن 0.00»، وتعديل الأجر يقول «للأطقم حركات أحدث» ولا حركة لها.
  · وزنٌ كُتب خطأً ثم صُحِّح قبل الترحيل: يبقى الفرق «خارجاً عند الجهات».
  · سطرٌ حُذف قبل ترحيله أو فاتورةٌ حُذفت: يبقى طقمٌ «خارج الخزنة» لم يوجد.
  · رفضٌ بكلام المبيعات، أو بلا ذكر المستند الذي يمنع.

    python tools/check_purchase_screen.py            المصنع
    python tools/check_purchase_screen.py numeric    «محلات» و«عميل»
"""
import datetime
import os
import pathlib
import sys
import tempfile
import traceback

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="purscr_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = "on"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from database.database import db  # noqa: E402
from models import (doc_check, doc_delete, doc_restore,  # noqa: E402
                    inventory, invoices, models_catalog, pending,
                    stock_guard, wo_moves)
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity, get_entity  # noqa: E402
import services.invoice_share as ish  # noqa: E402
from services import plan  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402

ish.ensure_published = lambda *a, **k: None
NUM = "numeric" in sys.argv
if NUM:
    plan.free_sets = lambda *a, **k: True

OK, BAD = [], []
MSG, ERR, INFO, ASK = [], [], [], []
ss.confirm_post = lambda *a, **k: True
ss.ask = lambda s, t, *a, **k: ASK.append(t) or True
ss.err = lambda w, e, *a, **k: ERR.append(str(e))
ss.info = lambda w, t, *a, **k: INFO.append(t)
ss.posted = lambda s, t, *a, **k: MSG.append(t)
NOTE = ["", True]
QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: tuple(NOTE))
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
D = datetime.date.today().isoformat()
BUY, RET = "sale_return", "sale"

with db() as c:
    S1 = add_entity(c, "مورد أول", "supplier", username="t",
                    vat_number="311111111111113")
    S2 = add_entity(c, "مورد ثان", "supplier", username="t",
                    vat_number="311111111111123")
    A = add_entity(c, "عميل", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "K", "gold": g, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 10}
        for n, g in (("V1", 30), ("V2", 40), ("00010", 100), ("0010", 50))],
        D, "t")
P = pis.PurchaseInvoicesScreen(USER)


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def q1(sql, *a):
    with db(readonly=True) as c:
        r = c.execute(sql, a).fetchone()
        return r[0] if r else None


def bal(ent=None, code=None):
    """(ذهب، نقد) — المدين موجب."""
    with db(readonly=True) as c:
        a = acc_id(c, code) if code else get_entity(c, ent)["account_id"]
        r = c.execute(
            "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),2),"
            " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
            " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
            " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone()
        return tuple(r)


def card(no):
    """(في الخزنة، خارجها، وزن البطاقة) — أو None إن لم يعد للباركود بطاقة."""
    with db(readonly=True) as c:
        w = inventory.get_wo_by_no(c, no)
        if not w:
            return None
        s = wo_moves.state(c, w)
        return (round(s["rem"], 2), round(s["out"], 2), round(s["full"], 2))


def bulk(no):
    with db(readonly=True) as c:
        return round(inventory.get_wo_by_no(c, no)["registered_weight"], 2)


def last():
    return q1("SELECT MAX(id) FROM invoices")


def eid(i):
    return q1("SELECT entry_id FROM invoices WHERE id=?", i)


def in_db(fn):
    """عمليةٌ من خارج الشاشة (الحذف والاستعادة من الكشوف) — بخطئها."""
    try:
        with db() as c:
            return fn(c)
    except ValueError as e:
        ERR.append(str(e))


def dele(i):
    return in_db(lambda c: doc_delete.delete(c, eid(i), "t"))


def rest(i):
    return in_db(lambda c: doc_restore.restore(c, eid(i), "t"))


def health():
    """الدفتر والخزنة بعد الخطوة — [] إن سلمت."""
    out = []
    with db() as c:
        m = doc_check.mismatches(c)
        if m:
            out.append(f"مستندٌ يخالف قيده: {str(m)[:200]}")
        if c.execute(
                "SELECT 1 FROM journal_lines l JOIN journal_entries e"
                " ON e.id=l.entry_id WHERE e.is_deleted=0 GROUP BY entry_id"
                " HAVING ABS(SUM(gold_debit-gold_credit))>.0005"
                " OR ABS(SUM(cash_debit-cash_credit))>.005").fetchone():
            out.append("قيدٌ غير متوازن")
        if not NUM:
            if wo_moves.irregular(c, limit=5):
                out.append("حركة طقمٍ غير منتظمة")
            r = stock_guard.report(c)
            for k in ("worked", "italian"):
                if abs((r.get(k) or {}).get("diff") or 0) > 0.005:
                    out.append(f"{k}: {r[k]}")
    return out


def step(name, fn, want=True, info=""):
    """خطوةٌ يجب أن تمرّ بلا خطأ — و`want` شرطها بعدها (قيمةٌ أو دالة)."""
    for x in (MSG, ERR, INFO, ASK):
        x.clear()
    try:
        fn()
    except Exception:                              # noqa: BLE001
        ERR.append("انهيار: " + traceback.format_exc()[-400:])
    h = health()
    w = want() if callable(want) else want
    check(name, not ERR and not h and w,
          f"خطأ={ERR} دفتر={h} رسالة={MSG} {info() if callable(info) else ''}")


def refused(name, fn, *words):
    """خطوةٌ تُرفض بسببٍ يُذكر فيه ما يلزم — ولا تُغيّر شيئاً."""
    for x in (MSG, ERR, INFO, ASK):
        x.clear()
    was = (bal(S1), bal(S2), bal(code="1200"), last())
    try:
        fn()
    except Exception:                              # noqa: BLE001
        ERR.append("انهيار: " + traceback.format_exc()[-400:])
    now = (bal(S1), bal(S2), bal(code="1200"), last())
    t = "\n".join(ERR)
    check(name, ERR and "انهيار" not in t and was == now
          and all(w in t for w in words) and not health(), t or "لم يُرفض")


def pick(cb, v):
    i = cb.findData(v)
    assert i >= 0, v
    cb.setCurrentIndex(i)


def line(no="", reg=0, wage=10, gold=0, small=0, big=0, k=None):
    P._clear_entry()
    if k:
        pick(P.line_karat, k)
    P.barcode.setText(no)
    P._wo_lookup()
    for w, v in ((P.line_gold, gold), (P.line_small, small),
                 (P.line_big, big), (P.line_reg, reg)):
        if v:
            w.setValue(v)
    P.line_wage.setValue(wage)
    return P.add_item()


def new(kind, ent, lines, vat=False, post=True):
    if P.editing_id is not None:
        P.cancel_edit()
    P.refresh()
    P.clear_items()
    pick(P.kind, kind)
    pick(P.customer, ent)
    P.vat_check.setChecked(vat)
    for x in lines:
        line(**x)
    if post:
        P.save()


def edit_row(row, weight=None, wage=None):
    """نافذة «تعديل السطر» كما يملؤها المستخدم."""
    real = QtWidgets.QDialog.exec_

    def fill(d):
        for f in d.findChildren(QtWidgets.QFormLayout):
            for r in range(f.rowCount()):
                a, b = f.itemAt(r, 0), f.itemAt(r, 1)
                t = a.widget().text() if a and a.widget() else ""
                if t in ("الوزن المقيد:", "الوزن:") and weight:
                    b.widget().setValue(weight)
                if t.startswith("الأجر/جم") and wage is not None:
                    b.widget().setValue(wage)
        return QtWidgets.QDialog.Accepted
    QtWidgets.QDialog.exec_ = fill
    try:
        P.edit_item(row)
    finally:
        QtWidgets.QDialog.exec_ = real


def edit(i, *fns):
    if P.editing_id is not None:
        P.cancel_edit()
    P.load_invoice(i)
    for f in fns:
        f()
    P.save()


def done():
    print(f"\n── {'محلات/عميل' if NUM else 'المصنع'}: {len(OK)} ✔ ·"
          f" {len(BAD)} ✘")
    sys.stdout.flush()
    os._exit(1 if BAD else 0)


if NUM:
    print("── «محلات» و«عميل»: الخزنة بالأرقام")
    step("شراء باركود جديد", lambda: new(BUY, S1, [dict(no="X1", reg=20)]),
         lambda: bal(S1) == (-20, -200) and card("X1")[0] == 20)
    R1 = last()
    step("شراء بالوزن بلا باركود", lambda: new(
        BUY, S1, [dict(gold=10, small=2, wage=5)]),
        lambda: bal(S1) == (-32, -260))
    R2 = last()
    step("تعديل وزنه: «عُدّل» لا «أُضيف وحُذف»، ولا يظهر رقمه الداخلي",
         lambda: edit(R2, lambda: edit_row(0, weight=15)),
         lambda: bal(S1) == (-35, -275) and "عُدّل 1" in MSG[0]
         and "أُضيف" not in MSG[0] and "⚖" not in MSG[0]
         and "بالوزن" in MSG[0])
    step("حذفه ثم استعادته", lambda: (dele(R2), rest(R2)),
         lambda: bal(S1) == (-35, -275))
    step("شراء الباركود نفسه وهو في الخزنة", lambda: new(
        BUY, S1, [dict(no="X1", reg=22)]), lambda: bal(S1) == (-57, -495))
    R3 = last()
    step("مرتجع باركودٍ لا وجود له", lambda: new(
        RET, S1, [dict(no="Y1", reg=5)]), lambda: bal(S1) == (-52, -445))
    R4 = last()
    step("تعديله", lambda: edit(R4, lambda: edit_row(0, weight=6)),
         lambda: bal(S1) == (-51, -435))
    step("حذفه ثم استعادته", lambda: (dele(R4), rest(R4)),
         lambda: bal(S1) == (-51, -435))
    step("سطرٌ جديد حُذف قبل ترحيله: لا بطاقة تبقى له", lambda: (
        new(BUY, S1, [dict(no="X9", reg=9)], post=False), P.remove_item(0)),
        lambda: card("X9") is None)
    step("حذف الكل يعيد كل شيء كما كان", lambda: [
        dele(i) for i in (R4, R3, R2, R1)],
        lambda: bal(S1) == (0, 0) and bal(code="1200") == (70, 0)
        and card("X1") is None and card("Y1") is None)
    done()

print("── 1) التسجيل والترحيل")
step("طقمان جديدان بلا ضريبة", lambda: new(BUY, S1, [
    dict(no="N1", gold=20, small=1, big=2), dict(no="N2", gold=30, wage=12)]),
    lambda: bal(S1) == (-52, -580) and card("N1") == (22, 0, 22)
    and card("N2") == (30, 0, 30) and "(غير ضريبية)" in MSG[0]
    and "إلى حساب" in MSG[0])
PA = last()
step("فاتورةٌ ضريبية: يُقال إنها ضريبية وتُذكر ضريبتها", lambda: new(
    BUY, S1, [dict(no="N3", gold=10)], vat=True),
    lambda: bal(S1) == (-62, -695) and bal(code="1900") == (0, 15)
    and "(ضريبية)" in MSG[0] and "15.00" in MSG[0] and "115.00" in MSG[0])
step("سطرٌ بعيار 21: يُقيَّد بمكافئ 18", lambda: new(
    BUY, S1, [dict(no="K21", reg=21, k=21)]),
    lambda: card("K21") == (24.5, 0, 24.5))
dele(last())
pick(P.line_karat, 18)
step("وزنٌ خطأ حُذف سطره وأُعيد بالصحيح: لا فرق يبقى «خارج الخزنة»",
     lambda: (new(BUY, S1, [dict(no="N5", reg=60, wage=5)], post=False),
              P.remove_item(0), line(no="N5", reg=50, wage=5), P.save()),
     lambda: card("N5") == (50, 0, 50) and not ASK)
step("تعديل وزن السطر زيادةً قبل الترحيل: بلا سؤالٍ ولا فرق", lambda: (
    new(BUY, S1, [dict(no="N6", reg=50, wage=5)], post=False),
    edit_row(0, weight=55), P.save()),
    lambda: card("N6") == (55, 0, 55) and not ASK and not INFO)
step("ونقصاناً كذلك", lambda: (
    new(BUY, S1, [dict(no="N7", reg=50, wage=5)], post=False),
    edit_row(0, weight=45), P.save()),
    lambda: card("N7") == (45, 0, 45) and not ASK and not INFO)
step("سطرٌ جديد حُذف قبل ترحيله: لا طقم وهمي", lambda: (
    new(BUY, S1, [dict(no="G1", reg=33)], post=False), P.remove_item(0)),
    lambda: card("G1") is None)
step("وتغيير نوع العملية يفرغ السلة بلا أثر", lambda: (
    new(BUY, S1, [dict(no="G3", reg=33)], post=False), pick(P.kind, RET)),
    lambda: card("G3") is None and not P.items)
refused("شراء ما هو في الخزنة يُرفض بكلام الشراء", lambda: new(
    BUY, S1, [dict(no="V1")], post=False), "V1", "في الخزنة أصلاً")
refused("بلا بنود", lambda: (P.clear_items(), P.save()), "أضف طقماً")

print("── 2) تعديل المرحّلة")
S0 = bal(S1)
step("زيادة وزن طقم", lambda: edit(PA, lambda: edit_row(1, weight=33)),
     lambda: card("N2") == (33, 0, 33) and "تأثّر المخزون: N2" in MSG[0]
     and "حركات أحدث" not in MSG[0] and not ASK
     and bal(S1)[0] == round(S0[0] - 3, 2))
step("إنقاصه", lambda: edit(PA, lambda: edit_row(1, weight=30)),
     lambda: card("N2") == (30, 0, 30) and not INFO and bal(S1) == S0)
step("الأجر وحده: لا يُذكر المخزون ولا «حركات أحدث»", lambda: edit(
    PA, lambda: edit_row(0, wage=20)),
    lambda: bal(S1)[1] == round(S0[1] - 220, 2)
    and "المخزون" not in MSG[0] and "عُدّل 1" in MSG[0])
step("نقلها لموردٍ آخر: يُسمّى الطرفان ويظهر الوزن والأجور", lambda: edit(
    PA, lambda: pick(P.customer, S2)),
    lambda: bal(S2) == (-52, -800) and "مورد ثان" in MSG[0]
    and "لا تغيير" not in MSG[0] and "52.00" in MSG[0]
    and "800.00" in MSG[0])
step("تشغيل ضريبتها: يُقال، والإجمالي معها", lambda: edit(
    PA, lambda: P.vat_check.setChecked(True)),
    lambda: bal(S2) == (-52, -920) and "تشغيل الضريبة" in MSG[0]
    and "920.00" in MSG[0])
step("وإلغاؤها", lambda: edit(PA, lambda: P.vat_check.setChecked(False)),
     lambda: bal(S2) == (-52, -800) and "إلغاء الضريبة" in MSG[0])
step("تاريخها", lambda: edit(PA, lambda: P.date.setDate(
    P.date.date().addDays(-2))), lambda: "التاريخ" in MSG[0]
    and q1("SELECT e.entry_date FROM invoices i JOIN journal_entries e ON"
           " e.id=i.entry_id WHERE i.id=?", PA) == (
        datetime.date.today() - datetime.timedelta(2)).isoformat())
step("إضافة طقمٍ جديد إليها", lambda: edit(
    PA, lambda: line(no="N8", reg=11, wage=3)),
    lambda: bal(S2) == (-63, -833) and card("N8") == (11, 0, 11))
step("حذف سطرٍ منها: بطاقته تذهب معه", lambda: edit(
    PA, lambda: P.remove_item(1)),
    lambda: bal(S2) == (-33, -473) and card("N2") is None)

print("── 3) الحذف والاستعادة")
step("حذف الفاتورة: لا طقم وهمي بعدها", lambda: dele(PA),
     lambda: bal(S2) == (0, 0) and card("N1") is None and card("N8") is None)
with db(readonly=True) as c:
    ghosts = [r["model"] for r in models_catalog.list_models(c)
              if r["out_count"]]
check("ودليل الموديلات لا يعدّ طقماً «خارجاً» لم يوجد", not ghosts, ghosts)
step("استعادتها كما كانت", lambda: rest(PA),
     lambda: bal(S2) == (-33, -473) and card("N1") == (22, 0, 22)
     and card("N8") == (11, 0, 11))
step("شراءٌ حُذف ثم أُعيد بوزنٍ آخر", lambda: (
    new(BUY, S2, [dict(no="T1", reg=60)]), dele(last()),
    new(BUY, S2, [dict(no="T1", reg=55)])),
    lambda: card("T1") == (55, 0, 55))
T2 = last()
T1 = q1("SELECT MAX(i.id) FROM invoices i WHERE i.is_deleted=1 AND"
        " i.total_weight=60")
refused("استعادة الأول والثاني قائم: يُرفض بسببه", lambda: rest(T1),
        "T1", "لا يدخل مرتين")
step("وبعد حذف الثاني يُستعاد الأول", lambda: (dele(T2), rest(T1)),
     lambda: card("T1") == (60, 0, 60))
dele(T1)

print("── 4) بعد أن بِيع الطقم")


def sell(no, w=None):
    with db() as c:
        x = inventory.get_wo_by_no(c, no)
        return invoices.create_sale(c, A, [{
            "work_order_id": x["id"], "wage_override": 20,
            "weight": w or x["registered_weight"]}], D, "t", False)


SL = sell("N1")
step("يُعدَّل أجر شرائه", lambda: edit(PA, lambda: edit_row(0, wage=33)),
     lambda: bal(S2)[1] == -(22 * 33 + 33) and card("N1")[0] == 0)
refused("إنقاص وزنه عمّا بِيع يُرفض ويُسمّى البيع", lambda: edit(
    PA, lambda: edit_row(0, weight=18)), "N1", SL["invoice_no"], "عميل")
refused("وحذف سطره كذلك", lambda: edit(PA, lambda: P.remove_item(0)),
        "N1", SL["invoice_no"])
P.cancel_edit()
refused("وحذف الفاتورة كلها كذلك", lambda: dele(PA), "N1", SL["invoice_no"],
        "احذف تلك الحركة أولاً")
step("ويُحذف البيع فتُحذف", lambda: (dele(SL["id"]), dele(PA)),
     lambda: bal(S2) == (0, 0))

print("── 5) مرتجع المشتريات")
new(BUY, S2, [dict(no="M1", reg=40), dict(no="M2", reg=30)])
PB = last()
step("طقمٌ كامل", lambda: new(RET, S2, [dict(no="M2")]),
     lambda: bal(S2) == (-40, -400) and card("M2")[0] == 0
     and "من حساب" in MSG[0])
step("جزءٌ من طقم", lambda: new(RET, S2, [dict(no="M1", reg=15)]),
     lambda: bal(S2) == (-25, -250) and card("M1")[:2] == (25, 15))
RB = last()
step("تعديل وزنه إلى ما كان متاحاً قبله: بلا سؤال", lambda: edit(
    RB, lambda: edit_row(0, weight=30)),
    lambda: bal(S2) == (-10, -100) and card("M1")[:2] == (10, 30)
    and not ASK)
step("حذفه", lambda: dele(RB),
     lambda: bal(S2) == (-40, -400) and card("M1")[:2] == (40, 0))
step("استعادته", lambda: rest(RB),
     lambda: bal(S2) == (-10, -100) and card("M1")[:2] == (10, 30))
refused("ما ليس في الخزنة لا يُرجع", lambda: new(
    RET, S2, [dict(no="M2")], post=False), "M2", "ليس في الخزنة")
refused("وما لا وجود له", lambda: new(
    RET, S2, [dict(no="ZZ9")], post=False), "ZZ9", "تحقق من الرقم")
refused("وأكثر من الباقي", lambda: new(
    RET, S2, [dict(no="M1", reg=99)]), "M1", "10.00")
step("وما أُرجع يُشترى من جديد", lambda: new(
    BUY, S2, [dict(no="M2", reg=31)]),
    lambda: card("M2")[0] == 31 and bal(S2) == (-41, -410))

PM = last()
SM = sell("M2")
new(BUY, S2, [dict(no="M2", reg=20)])
refused("شراءٌ بوزنٍ آخر بِيع به ثم اشتُري ثانيةً: يُسمّى البيع لا «رصيد"
        " الحساب»", lambda: dele(PM), "M2", SM["invoice_no"], "عميل",
        "احذف تلك الحركة")
check("ولا كلام عن الحساب في الرفض", "1200" not in ERR[0], ERR)

print("── 6) الرقم التجميعي وفصل الإيطاليات")
B0, F0, G0 = bulk("00010"), bulk("0010"), bal(S1)
step("شراء 00010", lambda: new(BUY, S1, [dict(no="00010", reg=25, wage=4)]),
     lambda: bulk("00010") == B0 + 25 and "1210" in MSG[0])
dele(last())
step("طقمٌ و0010 معاً: فاتورتان ورسالتان", lambda: new(BUY, S1, [
    dict(no="E1", reg=12), dict(no="0010", reg=8, wage=4),
    dict(no="0010", reg=2, wage=4)]),
    lambda: bulk("0010") == F0 + 10 and len(MSG) == 2
    and "فُصلت الإيطاليات" in MSG[1]
    and bal(S1) == (round(G0[0] - 22, 2), round(G0[1] - 160, 2)))
E2 = last()
step("تعديل الإيطالية", lambda: edit(E2, lambda: edit_row(0, weight=13)),
     lambda: bulk("0010") == F0 + 15)
step("حذفها واستعادتها", lambda: (dele(E2), rest(E2)),
     lambda: bulk("0010") == F0 + 15)

print("── 7) الأجر فقط والخصم")
S0 = bal(S1)


def wage_only():
    new(BUY, S1, [], post=False)
    P._append_wage_only(150, "تلميع")
    P.save()


step("سطر أجرٍ فقط", wage_only,
     lambda: bal(S1) == (S0[0], round(S0[1] - 150, 2)))
W1 = last()
step("تعديله وحذفه واستعادته", lambda: (
    edit(W1, lambda: P.items[0].update(amount=175)), dele(W1), rest(W1)),
    lambda: bal(S1) == (S0[0], round(S0[1] - 175, 2)))


def disc(no, d):
    new(BUY, S1, [dict(no=no, reg=20)], post=False)
    P._disc = dict(d)
    P.save()


S0 = bal(S1)
step("خصمٌ نقدي: الرسالة تقول الصافي", lambda: disc("D1", {"cash": 50}),
     lambda: bal(S1) == (round(S0[0] - 20, 2), round(S0[1] - 150, 2))
     and "بعد الخصم 50.00: 150.00" in MSG[0])
D1 = last()
step("تعديله", lambda: edit(D1, lambda: P.__dict__.update(
    _disc={"cash": 70})), lambda: "الخصم" in MSG[0]
    and bal(S1)[1] == round(S0[1] - 130, 2))
step("خصمٌ وزني", lambda: disc("D2", {"gold": 1.5}),
     lambda: bal(S1)[0] == round(S0[0] - 38.5, 2))

print("── 8) المعلّقة والمسوّدة")


def held():
    with db(readonly=True) as c:
        return pending.list_held(c, "purchase")


def open_held():
    h = held()[0]
    P._held_selected = lambda: h
    P.open_held()


step("تعليق فاتورةٍ بطقمٍ جديد", lambda: (
    new(BUY, S1, [dict(no="H1", reg=14, wage=6)], post=False),
    P.hold_invoice()), lambda: len(held()) == 1 and card("H1"))
step("فتحها وترحيلها", lambda: (open_held(), P.save()),
     lambda: not held() and card("H1") == (14, 0, 14))
step("كتابة باركود المعلّقة في غيرها وحذفه لا يمسّها", lambda: (
    new(BUY, S1, [dict(no="H2", reg=14, wage=6)], post=False),
    P.hold_invoice(), line(no="H2", reg=10), P.remove_item(0)),
    lambda: card("H2") is not None)


def drop():
    h = held()[0]
    P._held_selected = lambda: h
    P.drop_held()


step("وإلغاؤها لا يترك طقماً وهمياً", drop,
     lambda: not held() and card("H2") is None)


def draft():
    global P
    new(BUY, S1, [dict(no="DR1", reg=17, wage=6)], post=False)
    P._save_draft()
    P = pis.PurchaseInvoicesScreen(USER)
    P.refresh()
    P.save()


step("فاتورةٌ لم تُرحَّل تعود بعد إغلاق الشاشة وتُرحَّل", draft,
     lambda: card("DR1") == (17, 0, 17))



def two():
    """الباركود نفسه في نافذتين: تُفرغ إحداهما وترحّل الأخرى."""
    global P
    one, P = P, pis.PurchaseInvoicesScreen(USER)
    new(BUY, S1, [dict(no="W1", reg=12)], post=False)
    P, other = one, P
    new(BUY, S1, [dict(no="W1", reg=10)], post=False)
    P, one = other, P
    P.remove_item(0)
    P = one
    P.save()


step("باركودٌ في نافذتين حُذف من إحداهما: ترحّله الأخرى بوزنها", two,
     lambda: card("W1") == (10, 0, 10))

print("── 9) شاشة المبيعات: البطاقة نفسها في المرتجع")
SC = ss.SalesScreen(USER)
P = SC
step("مرتجعٌ غير مسجّل صُحِّح وزنه قبل الترحيل", lambda: (
    new(BUY, A, [dict(no="RT1", reg=50)], post=False),
    edit_row(0, weight=48), P.save()),
    lambda: card("RT1") == (48, 0, 48) and "إلى حساب" in MSG[0])
refused("ومرتجعُ ما هو في الخزنة بكلام المبيعات", lambda: new(
    BUY, A, [dict(no="V1")], post=False), "V1", "يُرتجع")
done()
