"""إشعار مرتجع المشتريات (5.12.145): ممن اشترينا الطقم، ومتى، وكم له.

    python3 tools/check_purchase_return_note.py

طلب صاحب النظام: «عندما أرجع مشتريات لأي جهة يظهر الشعار مثل حق المبيعات».
من الشاشة نفسها: المورد وفاتورته وتاريخها ومدته وأجره، وتنبيهٌ إن كان
المختار غير من اشترينا منه، والمشتراة من شاشة الضريبية، وما دخل بالتوريد،
وما اشتُري في سنةٍ سابقة ودخل هذه رصيداً — ويُغلق بإضافة السطر، ولا يظهر
في فاتورة الشراء، وشاشة المبيعات كما كانت.
"""
import datetime
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="purnote_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import main  # noqa: E402
from PyQt5 import QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import (inventory as inv, invoices, set_purchases,  # noqa: E402
                    wo_moves)
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, work_year, year_db  # noqa: E402

tenant_db.set_active_tenant("factory-P-8080")
for _l, _f in main.prepare_steps():
    _f()
login_flow.bootstrap_tenant_db()
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import kit  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402

OK, BAD, SEEN, ERR = [], [], [], []
_notify = kit.notify


def spy(w, text, level="info", *a, **k):
    SEEN.append((text, level, k.get("title", ""), k.get("ms")))
    return _notify(w, text, level, *a, **k)


kit.notify = spy
ss.err = lambda w, e, *a, **k: ERR.append(str(e))
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
TODAY = datetime.date.today()
Y = TODAY.year


def ago(n):
    return max(TODAY - datetime.timedelta(days=n),
               datetime.date(Y, 1, 1)).isoformat()


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def pump(s=.05):
    e = time.time() + s
    while time.time() < e:
        app.processEvents()
        time.sleep(.005)


def pick(cb, v):
    i = cb.findData(v)
    assert i >= 0, v
    cb.setCurrentIndex(i)


def scan(scr, no):
    """الباركود كما يُمسح في الشاشة — ويعيد ما ظهر من إشعار."""
    scr._clear_entry()
    SEEN.clear()
    scr.barcode.setText(no)
    scr._wo_lookup()
    pump()
    return [s for s in SEEN if s[2] == "مدة بقاء الطقم"]


with db() as c:
    S = add_entity(c, "مورد الأطقم", "supplier", username="t",
                   vat_number="300000000000003")
    S2 = add_entity(c, "ورشة الشرق", "supplier", username="t",
                    vat_number="300000000000013")
    A = add_entity(c, "عميل النور", "customer", username="t")
    inv.create_work_orders_batch(c, [
        {"wo_no": n, "gold": 20 + i, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 9} for i, n in enumerate(("Q1", "Q2", "Q3"))],
        ago(60), "t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}
    P1 = inv.create_return_stub(c, "P1", 12, 0, 0, .5, 7, "t")["id"]
    d1 = invoices.create_purchase(
        c, S, [{"work_order_id": P1, "wage_override": 7}], ago(47), "t")
    # Q1: بِيع ثم اشتُري من مورد
    invoices.create_sale(c, A, [{"work_order_id": W["Q1"]}], ago(40), "t")
    d2 = invoices.create_purchase(
        c, S2, [{"work_order_id": W["Q1"], "wage_override": 5}], ago(2), "t")
    d3 = set_purchases.create_purchase(c, S, TODAY.isoformat(), "77", [
        {"wo_no": "T1", "model_no": "", "pieces": 1, "registered": 4,
         "standing": 4, "karat": 18, "wage": 6}], "t")
    invoices.create_sale(c, A, [{"work_order_id": W["Q3"]}], ago(9), "t")

N2 = (TODAY - datetime.date.fromisoformat(ago(2))).days
N47 = (TODAY - datetime.date.fromisoformat(ago(47))).days
print("── 1) مرتجع المشتريات من شاشته")
P = pis.PurchaseInvoicesScreen(USER)
P.resize(1200, 700)
P.show()
pump(.2)
P.refresh()
pick(P.kind, "sale")
pick(P.customer, S)
g = scan(P, "P1")
t = g[0][0] if g else ""

check("يظهر الإشعار: المورد والفاتورة والتاريخ والمدة والأجر", len(g) == 1
      and "اشتريناه من «مورد الأطقم»" in t and d1["invoice_no"] in t
      and ago(47) in t and (wo_moves.days_ar(N47) if N47 else "اليوم نفسه") in t and "بأجر 7.00" in t,
      g)
check("ثابتٌ حتى إضافة السطر وبلا تحذير — المورد هو المختار",
      g and g[0][1] == "info" and g[0][3] == -1 and P._held_shown(), g)
P.line_wage.setValue(7)
P.add_item()
pump()
check("ويُغلق بإضافة السطر", not ERR and not P._held_shown(), ERR)
g = scan(P, "Q1")
t = g[0][0] if g else ""
check("طقمٌ اشتُري من غير المورد المختار: تحذيرٌ باسمه", len(g) == 1
      and g[0][1] == "warning" and "ورشة الشرق" in t
      and "لا من المورد المختار" in t and d2["invoice_no"] in t, g)
pick(P.customer, S2)
g = scan(P, "Q1")
check("ومعه هو: بلا تحذير، وبآخر شراءٍ لا بغيره", g and g[0][1] == "info"
      and (wo_moves.days_ar(N2) if N2 else "اليوم نفسه") in g[0][0], g)
pick(P.customer, S)
g = scan(P, "T1")
check("المشترى من «المشتريات الضريبية» — اليوم نفسه", g
      and "اليوم نفسه" in g[0][0] and d3["doc_no"] in g[0][0]
      and g[0][1] == "info", g)
g = scan(P, "Q2")
check("ما دخل بالتوريد: يُقال إنه لم يُشترَ وتاريخ دخوله", g
      and "لم يُشترَ من جهة" in g[0][0] and ago(60) in g[0][0], g)
P._clear_held()
SEEN.clear()
P._wo_lookup()
check("إعادة إدخال الطقم نفسه تعيد الإشعار",
      any("Q2" in s[0] for s in SEEN), SEEN)
P.hide()
pump()
check("ومغادرة الشاشة تغلقه", not P._held_shown())
P.show()
pump()
pick(P.kind, "sale_return")
check("فاتورة المشتريات نفسها بلا إشعار", not scan(P, "P1"), SEEN)
P.hide()

print("── 2) شاشة المبيعات كما كانت")
V = ss.SalesScreen(USER)
V.resize(1200, 700)
V.show()
pump(.2)
V.refresh()
pick(V.kind, "sale_return")
pick(V.customer, A)
g = scan(V, "Q3")
# أول يومٍ في السنة: لا يومَ قبله يُباع فيه الطقم، فالإشعار «في يوم بيعه»
_same = TODAY == datetime.date(Y, 1, 1)
check("مرتجع البيع: «جلس عند»", g and (
    "أُرجع في يوم بيعه نفسه" if _same else "جلس عند «عميل النور»") in g[0][0]
      and g[0][1] == "info", g)
pick(V.kind, "sale")
check("والبيع بلا إشعار", not scan(V, "Q2"), SEEN)
V.hide()

print("── 3) سنةٌ جديدة: طقمٌ اشتُري في السابقة ودخل رصيداً")
year_db.start_fresh_year(Y + 1, "t", start=f"{Y + 1}-01-01")
year_db.activate(Y + 1)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", Y + 1)
    r = inv.create_work_orders_batch(c, [
        {"wo_no": "P1", "gold": 12, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 7}], f"{Y + 1}-01-01", "t")
    wo = inv.get_wo_by_no(c, "P1")
    h = wo_moves.last_buy(c, wo, f"{Y + 1}-02-01")
check("ممن اشتُري في سنته السابقة", h and h["party"] == "مورد الأطقم"
      and h["invoice_no"] == d1["invoice_no"] and h["date"] == ago(47), h)

print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
