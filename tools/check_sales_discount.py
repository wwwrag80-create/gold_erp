"""خصم فاتورة المبيعات والمرتجع — نقداً أو وزناً (5.12.66).

    python3 tools/check_sales_discount.py

في شاشة المبيعات والمرتجعات لوحة «الخصم»: تُنقر فيُختار خصم نقدي (ريال)
أو خصم وزن (جرام)، ويُطبع في القالب تحت «إجمالي الأجور». القيد كخصم السند:
النقدي على «خصم مسموح به نقداً» (5200) والوزن على «خصم مسموح به وزناً»
(5300) — والمرتجع صورته. يُفحص الترحيل والتعديل والتحويل والعكس والدمج
والحذف، وأن الفاتورة = قيدها (`doc_check`) في كل خطوة.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="sales_disc_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (inventory as inv, entities, invoices, doc_check,  # noqa
                    operations as ops, doc_delete, reversal)
from models.accounts import acc_id  # noqa: E402
from services import karat_view as kv, plan  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = "2026-12-10"


def row(no, g):
    return {"wo_no": no, "gold": g, "small_stones": 0, "big_stones": 0,
            "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}


with db() as c:
    inv.create_work_orders_batch(
        c, [row("00010", 200)] + [row(f"81{i}", 10 * i) for i in range(1, 8)],
        D, "t")
    C = entities.add_entity(c, "عميل الخصم", "customer", username="t")
    C2 = entities.add_entity(c, "عميل ثانٍ", "customer", username="t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}


def _b(c, a):
    return tuple(c.execute(
        "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
        " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone())


def eb(e):
    with db() as c:
        return _b(c, entities.get_entity(c, e)["account_id"])


def bal(code):
    with db() as c:
        return _b(c, acc_id(c, code))


def clean():
    with db() as c:
        return doc_check.mismatches(c)


def cart_of(iid):
    with db() as c:
        return [{"work_order_id": r[0], "weight": r[1], "wage_override": r[2]}
                for r in c.execute(
                    "SELECT work_order_id, registered_weight, wage_per_gram"
                    " FROM invoice_items WHERE invoice_id=? ORDER BY id",
                    (iid,))]


print("── 1) بيعٌ بخصمٍ نقدي ووزني (أطقم + 00010 تنقسم فاتورتين)")
with db() as c:
    r = invoices.create_sale(
        c, C, [{"work_order_id": W["811"]}, {"work_order_id": W["812"]},
               {"work_order_id": W["00010"], "weight": 10}], D, "t",
        apply_vat=False, discount={"cash": 50, "gold": 1.5})
SID = r["id"]
check("الخصم على فاتورة الأطقم وحدها (والايطالي بلا خصم)",
      r["disc_cash"] == 50.0 and r["disc_gold"] == 1.5
      and r["split"]["disc_cash"] == 0.0, (r["disc_cash"], r["split"]))
# أطقم 30 جم × 20 = 600 · ايطالي 10 × 20 = 200
check("العميل: 40 − 1.5 = 38.50 جم · 800 − 50 = 750 ريال",
      eb(C) == (38.5, 750.0), eb(C))
check("الخصم النقدي على 5200 والوزن على 5300 (كخصم السند)",
      bal("5200") == (0.0, 50.0) and bal("5300") == (1.5, 0.0),
      (bal("5200"), bal("5300")))
check("والفاتورة = قيدها", clean() == [], clean())

print("── 2) تعديل الخصم وحده · وتعديل البنود يُبقيه")
with db() as c:
    invoices.update_invoice(c, SID, cart_of(SID), "t",
                            discount={"cash": 80})
check("الخصم صار 80 نقداً بلا وزن: العميل 40 جم و720",
      eb(C) == (40.0, 720.0) and bal("5300") == (0.0, 0.0)
      and clean() == [], (eb(C), bal("5300"), clean()))
with db() as c:
    invoices.update_invoice(c, SID, [{"work_order_id": W["811"]}], "t")
check("حذف طقمٍ من الفاتورة يُبقي خصمها: 20 جم و320",
      eb(C) == (20.0, 320.0) and clean() == [], (eb(C), clean()))
_e = ""
try:
    with db() as c:
        invoices.update_invoice(c, SID, [{"work_order_id": W["811"]}], "t",
                                discount={"cash": 5000})
except ValueError as e:
    _e = str(e)
check("خصمٌ أكبر من الأجور يُرفض برسالة", "أكبر من إجمالي" in _e, _e)

print("── 3) التحويل لطرفٍ آخر · مرتجعٌ بخصم · العكس")
with db() as c:
    t = ops.transfer_invoice(c, SID, C2, "t")
check("التحويل ينقل الفاتورة بخصمها: الثاني 10 جم و120",
      eb(C2) == (10.0, 120.0) and clean() == [], (eb(C2), clean()))
with db() as c:
    rr = invoices.create_sale_return(c, C2, [{"work_order_id": W["811"]}], D,
                                     "t", apply_vat=False,
                                     discount={"cash": 80})
check("المرتجع يردّ الخصم: الثاني صفر · و5200 صفر",
      eb(C2) == (0.0, 0.0) and bal("5200") == (0.0, 0.0) and clean() == [],
      (eb(C2), bal("5200"), clean()))
with db() as c:
    e = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                  (rr["id"],)).fetchone()[0]
    reversal.reverse(c, e, "t")
check("عكس المرتجع بمستندٍ مقابل يُعيد الخصم كما كان",
      eb(C2) == (10.0, 120.0) and bal("5200") == (0.0, 80.0)
      and clean() == [], (eb(C2), bal("5200")))

print("── 4) الدمج يجمع الخصومات · الحذف يعكسها · الضريبة")
with db() as c:
    a = invoices.create_sale(c, C, [{"work_order_id": W["813"]}], D, "t",
                             apply_vat=False, discount={"cash": 10})
    b = invoices.create_sale(c, C, [{"work_order_id": W["814"]}], D, "t",
                             apply_vat=False, discount={"gold": 2})
    ops.merge_invoices(c, [a["id"], b["id"]], "t")
    k = tuple(c.execute("SELECT disc_cash, disc_gold FROM invoices WHERE"
                        " id=?", (a["id"],)).fetchone())
check("الباقية تحمل الخصمين (10 ريال · 2 جم) والقيد يطابقها",
      k == (10.0, 2.0) and clean() == [], (k, clean()))
_e = ""
try:
    with db() as c:
        invoices.create_sale(c, C, [{"work_order_id": W["815"]}], D, "t",
                             apply_vat=True, discount={"cash": 10})
except ValueError as e:
    _e = str(e)
check("خصمٌ نقدي في فاتورةٍ بضريبة يُرفض (له شاشة الضريبة)",
      "بلا ضريبة" in _e, _e)
g0 = bal("5300")
with db() as c:
    x = invoices.create_sale(c, C, [{"work_order_id": W["815"]}], D, "t",
                             apply_vat=False, discount={"gold": 1})
    e = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                  (x["id"],)).fetchone()[0]
doc_delete.delete_document(e, "t")
check("حذف فاتورةٍ بخصم وزنٍ يعكسه من 5300", bal("5300") == g0
      and clean() == [], (bal("5300"), g0))
# 5.12.71: تشغيل الضريبة في تعديل فاتورةٍ محفوظة — كان يُتجاهَل بصمت أو
# يفشل برسالة «قيمة سالبة في cash_credit» (ضريبةٌ سالبة)
with db() as c:
    before = tuple(c.execute("SELECT total_wages, vat_amount, vat_applied,"
                             " disc_cash FROM invoices WHERE id=?",
                             (a["id"],)).fetchone())
    full_cart = cart_of(a["id"])
errs = []
for cart in (full_cart, full_cart[:1]):
    try:
        with db() as c:
            invoices.update_invoice(c, a["id"], cart, "t", apply_vat=True)
        errs.append("")
    except ValueError as e:
        errs.append(str(e))
with db() as c:
    after = tuple(c.execute("SELECT total_wages, vat_amount, vat_applied,"
                            " disc_cash FROM invoices WHERE id=?",
                            (a["id"],)).fetchone())
check("فاتورةٌ بخصمٍ نقدي: تشغيل الضريبة يُرفض برسالة الخصم الواضحة",
      len(errs) == 2 and all("بلا ضريبة" in x and "cash_credit" not in x
                             for x in errs), errs)
check("والفاتورة كما هي وقيدها يطابقها", after == before and clean() == [],
      (before, after, clean()))


def vat_row(iid):
    with db() as c:
        return tuple(c.execute(
            "SELECT total_wages, vat_amount, grand_total, vat_applied,"
            " qr_base64 <> '' FROM invoices WHERE id=?", (iid,)).fetchone())


with db() as c:
    v = invoices.create_sale(c, C, [{"work_order_id": W["816"]},
                                    {"work_order_id": W["817"]}], D, "t",
                             apply_vat=False)["id"]
w0 = vat_row(v)
with db() as c:
    invoices.update_invoice(c, v, cart_of(v), "t", apply_vat=True)
w1 = vat_row(v)
check("تشغيل الضريبة في التعديل (البنود نفسها): ضريبة 15% ورمزٌ ضريبي",
      w1[3] == 1 and w1[1] == round(w0[0] * 0.15, 2)
      and w1[2] == round(w0[0] * 1.15, 2) and w1[4] and clean() == [],
      (w0, w1, clean()))
with db() as c:
    invoices.update_invoice(c, v, cart_of(v)[:1], "t", apply_vat=True)
w2 = vat_row(v)
check("وحذف بندٍ بعدها: الضريبة تتبع الأجور (لا سالبة)",
      w2[1] == round(w2[0] * 0.15, 2) and w2[1] > 0 and clean() == [],
      (w2, clean()))
with db() as c:
    invoices.update_invoice(c, v, cart_of(v) + [{"work_order_id": W["817"]}],
                            "t", apply_vat=False)
w3 = vat_row(v)
check("إلغاء الضريبة مع إضافة بند: صفرٌ بلا رمز · والقيد يطابق",
      w3[3] == 0 and w3[1] == 0 and w3[2] == w3[0] and not w3[4]
      and clean() == [], (w3, clean()))
with db() as c:
    v_ent = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                      (v,)).fetchone()[0]
    vat_lines = c.execute(
        "SELECT COUNT(*) FROM journal_lines jl JOIN accounts a ON"
        " a.id=jl.account_id WHERE jl.entry_id=? AND a.name LIKE '%ضريب%'",
        (v_ent,)).fetchone()[0]
check("ولا سطر ضريبةٍ في قيدها بعد الإلغاء", vat_lines == 0, vat_lines)
from services.fatoora import profile as _pf  # noqa: E402
with db() as c:
    _pf.save(c, {"enabled": True})
_e = ""
try:
    with db() as c:
        invoices.update_invoice(c, v, cart_of(v), "t", apply_vat=True)
except ValueError as e:
    _e = str(e)
with db() as c:
    _pf.save(c, {"enabled": False})
check("والفوترة الإلكترونية مفعّلة: لا تصير ضريبيةً بالتعديل (تصدر بمستندها)",
      "الفوترة الإلكترونية مفعّلة" in _e and vat_row(v)[3] == 0, _e)
doc_delete.delete_document(v_ent, "t")

print("── 5) القالب: الخصم تحت «إجمالي الأجور» ثم الصافي")
from services import print_manager as pm  # noqa: E402
with db() as c:
    z = invoices.create_sale(c, C, [{"work_order_id": W["816"]}], D, "t",
                             apply_vat=False, discount={"cash": 100})
    zg = invoices.create_sale(c, C, [{"work_order_id": W["817"]}], D, "t",
                              apply_vat=False, discount={"gold": 3})
    nod = invoices.create_sale(c, C2, [{"work_order_id": W["812"]}], D, "t",
                               apply_vat=False)
h = pm.build_html("invoices", z["id"])
i_w, i_d = h.find("إجمالي الأجور</th>"), h.find("الخصم (نقدي)")
check("سطر «الخصم (نقدي)» بعد «إجمالي الأجور» مباشرةً",
      0 < i_w < i_d and "100.00" in h, (i_w, i_d))
check("ثم «الصافي بعد الخصم» = 1,200 − 100 = 1,100",
      "الصافي بعد الخصم" in h and "1,100.00" in h)
hg = pm.build_html("invoices", zg["id"])
check("خصم الوزن: «الخصم (وزن)» و«الوزن الصافي بعد الخصم»",
      "الخصم (وزن)" in hg and "الوزن الصافي بعد الخصم" in hg
      and "67.00" in hg, hg[-1800:])
hn = pm.build_html("invoices", nod["id"])
check("وفاتورةٌ بلا خصم: لا سطر خصم", "الخصم (" not in hn)

print("── 6) الشاشة: لوحة «الخصم» تُنقر — نقدي أو وزن")
import services.invoice_share as _ish  # noqa: E402
_ish.ensure_published = lambda *a, **k: None
import ui.sales_screen as ss  # noqa: E402
ss.confirm_post = lambda *a, **k: True
MSGS = []
ss.err = lambda parent, e, *a, **k: MSGS.append(("err", str(e)))
ss.info = lambda parent, t, *a, **k: MSGS.append(("info", str(t)))
ss.ask = lambda *a, **k: True
ss.posted = lambda *a, **k: MSGS.append(("posted", ""))
plan.set_current(None)
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
scr = ss.SalesScreen(USER)
scr.refresh()
check("لوحة «الخصم» بجوار «إجمالي الأجور»",
      isinstance(scr.p_disc, ss._ClickPanel)
      and scr.p_disc.parent() is scr.p_wages.parent())
scr.load_invoice(z["id"])
check("فتح فاتورةٍ للتعديل يُظهر خصمها (100 ريال)",
      "100.00" in scr.p_disc.value.text() and scr._disc == {"cash": 100.0},
      (scr.p_disc.value.text(), scr._disc))

_pick = {"text": None, "value": None}


class _M(QtWidgets.QMenu):
    def exec_(self, *a):
        for act in self.actions():
            if _pick["text"] and _pick["text"] in act.text():
                return act
        return None


ss.QtWidgets.QMenu = _M
ss.QtWidgets.QInputDialog.getDouble = staticmethod(
    lambda *a, **k: (_pick["value"], True))
_pick.update(text="خصم وزن", value=2.0)
scr._discount_menu()
check("النقر ← «خصم وزن» ← 2: اللوحة تعرض الوزن والنقدي يزول",
      scr._disc_values() == (0.0, round(kv.store(2.0), 3))
      and kv.unit() in scr.p_disc.value.text(),
      (scr._disc, scr.p_disc.value.text()))
MSGS.clear()
scr.save()
with db() as c:
    dz = tuple(c.execute("SELECT disc_cash, disc_gold FROM invoices"
                         " WHERE id=?", (z["id"],)).fetchone())
check("حفظ التعديل: الفاتورة بخصم وزنٍ 2 بلا نقد — وتطابق قيدها",
      dz == (0.0, round(kv.store(2.0), 3)) and clean() == []
      and not [m for m in MSGS if m[0] == "err"], (dz, MSGS, clean()))
check("وبعد الحفظ: فاتورةٌ جديدة بلا خصم", scr._disc == {}
      and scr.p_disc.value.text() == "—", (scr._disc,))
_pick.update(text="خصم نقدي", value=25.0)
scr._discount_menu()
check("خصم نقدي 25 من اللوحة", scr._disc == {"cash": 25.0}, scr._disc)
_pick.update(text="إلغاء الخصم")
scr._discount_menu()
check("و«إلغاء الخصم» يمحوه", scr._disc == {}, scr._disc)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
