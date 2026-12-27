"""5.12.110: مرشّح «العملية» في كشف حساب أي جهة — المشتريات ثلاثة.

    python3 tools/check_statement_ops.py

«مشتريات» = شراء الذهب (شاشة المشتريات ومرتجعها، والضريبية) · «مرتجع
مشتريات» = مرتجعه · «مشتريات نقدية» = مصروفاتٌ وأصولٌ بالريال ومرتجعها —
وسطور الكشف بأسمائها نفسها. و«مرتجع» وحده مرتجع المبيعات.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="stops_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import inventory, invoices, journal, purchases  # noqa: E402
from models.entities import add_entity  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


m = journal.op_matches
print("── 1) المطابقة بالأسماء")
check("«مشتريات» = مشتريات الذهب والضريبية والعادية — لا مرتجعها ولا النقدية ولا التسكير",
      all(m("مشتريات", x) for x in ("مشتريات", "مشتريات ضريبية", "مشتريات عادية"))
      and not any(m("مشتريات", x) for x in ("مرتجع مشتريات", "مشتريات نقدية", "مرتجع مشتريات نقدية",
                                            "مشتريات تسكير", "مرتجع مشتريات ضريبي")))
check("«مرتجع مشتريات» = مرتجع الذهب (العادي والضريبي) — لا مرتجع النقدية",
      all(m("مرتجع مشتريات", x) for x in ("مرتجع مشتريات", "مرتجع مشتريات ضريبي", "مرتجع مشتريات عادي"))
      and not any(m("مرتجع مشتريات", x) for x in ("مشتريات", "مرتجع مشتريات نقدية", "مرتجع")))
check("«مشتريات نقدية» = النقدية ومرتجعها فقط",
      m("مشتريات نقدية", "مشتريات نقدية") and m("مشتريات نقدية", "مرتجع مشتريات نقدية")
      and not any(m("مشتريات نقدية", x) for x in ("مشتريات", "مرتجع مشتريات", "مشتريات ضريبية")))
check("«مرتجع» = مرتجع المبيعات (ومنه الضريبي) — لا مرتجع المشتريات",
      m("مرتجع", "مرتجع") and m("مرتجع", "مرتجع مبيعات ضريبي (إشعار دائن)")
      and not m("مرتجع", "مرتجع مشتريات") and not m("مرتجع", "مرتجع مشتريات نقدية"))
check("والتسكير كما كان", m("تسكير", "مشتريات تسكير") and m("مشتريات تسكير", "مشتريات تسكير")
      and not m("مبيعات", "مبيعات تسكير") and m("مبيعات", "مبيعات ضريبية") and m("قبض", "قبض"))

D = datetime.date.today().isoformat()
U = "t"
with db() as c:
    A = add_entity(c, "محل الياسمين", "customer", username=U)
    SUP = add_entity(c, "مورد الفضي", "supplier", username=U, vat_number="300000000000003")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{900 + i}", "gold": 10 + i, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 12} for i in range(4)], D, U)
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM work_orders")}
    invoices.create_sale(c, A, [{"work_order_id": W["900"]}, {"work_order_id": W["901"]}], D, U,
                         apply_vat=False)
    invoices.create_sale_return(c, A, [{"work_order_id": W["900"]}], D, U, apply_vat=False)
    invoices.create_purchase(c, SUP, [{"work_order_id": W["901"], "wage_override": 9}], D, U,
                             apply_vat=False)
    invoices.create_purchase_return(c, SUP, [{"work_order_id": W["901"]}], D, U, apply_vat=False)
    purchases.create_purchase(c, "expense", SUP, "قرطاسية", 100, 15, D, U, supplier_invoice_no="Q-1")
    purchases.create_purchase(c, "expense", SUP, "قرطاسية", 40, 6, D, U, supplier_invoice_no="Q-2",
                              is_return=True)
    code = c.execute("SELECT a.code FROM entities e JOIN accounts a ON a.id=e.account_id WHERE e.id=?",
                     (SUP,)).fetchone()[0]

import ui.general_ledger_screen as gls  # noqa: E402
gl = gls.GeneralLedgerScreen({"username": U, "role": "admin", "role_local": "admin"})
gl.resize(1300, 760)
gl.show()
gl.refresh()
gl.d_from.setDate(QtCore.QDate(1999, 1, 1))
gl.d_to.setDate(QtCore.QDate.currentDate().addMonths(1))
app.processEvents()

print("── 2) قائمة «العملية» في كشف الحساب")
items = [gl.op_kind.itemText(i) for i in range(gl.op_kind.count())]
check("فيها «مشتريات» و«مرتجع مشتريات» و«مشتريات نقدية» متجاورة",
      items[items.index("مشتريات"):items.index("مشتريات") + 3]
      == ["مشتريات", "مرتجع مشتريات", "مشتريات نقدية"] if "مشتريات" in items else False, items)


def ops(kind):
    gl.op_kind.setCurrentIndex(gl.op_kind.findData(kind))
    gl.open_for_code(code)
    app.processEvents()
    return sorted(r["op"] for r in gl.rows if r.get("op") != "رصيد سابق")


print("── 3) كشف المورد")
every = ops("")
check("سطور الكشف بأسمائها: مشتريات · مرتجع مشتريات · مشتريات نقدية · مرتجع مشتريات نقدية",
      {"مشتريات", "مرتجع مشتريات", "مشتريات نقدية", "مرتجع مشتريات نقدية"} <= set(every), every)
check("«مشتريات»: فاتورة شراء الذهب وحدها", ops("مشتريات") == ["مشتريات"], ops("مشتريات"))
check("«مرتجع مشتريات»: مرتجعها وحده", ops("مرتجع مشتريات") == ["مرتجع مشتريات"], ops("مرتجع مشتريات"))
check("«مشتريات نقدية»: النقدية ومرتجعها", ops("مشتريات نقدية")
      == ["مرتجع مشتريات نقدية", "مشتريات نقدية"], ops("مشتريات نقدية"))
check("«مرتجع» في كشف المورد: لا شيء (لا مرتجع مبيعاتٍ عنده)", ops("مرتجع") == [], ops("مرتجع"))
gl.op_kind.setCurrentIndex(gl.op_kind.findData("مشتريات نقدية"))
gl.load()
app.processEvents()
last = [r for r in gl.rows if r.get("op") != "رصيد سابق"]
check("والرصيد التراكمي للمعروض وحده (115 − 46 = 69 دائن)",
      last and abs(abs(float(last[-1]["cbal"])) - 69) < 0.01, [r.get("cbal") for r in last])
print("── 4) كشف العميل ودفتر اليومية")
with db(readonly=True) as c:
    acode = c.execute("SELECT a.code FROM entities e JOIN accounts a ON a.id=e.account_id WHERE e.id=?",
                      (A,)).fetchone()[0]
code_sup = code
code = acode
check("«مرتجع» في كشف العميل: مرتجع المبيعات", ops("مرتجع") == ["مرتجع"], ops("مرتجع"))
with db(readonly=True) as c:
    book = [r["op"] for r in journal.day_book(c, kind="مشتريات نقدية")]
    book2 = [r["op"] for r in journal.day_book(c, kind="مشتريات")]
check("دفتر اليومية (كل الحسابات) يرشّح كذلك", sorted(book) == ["مرتجع مشتريات نقدية", "مشتريات نقدية"]
      and book2 == ["مشتريات"], (book, book2))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
