"""كشف الحساب لفترةٍ محدّدة يبدأ بسطر «رصيد سابق» (5.12.20 — عاد كما كان
قبل 5.12.5 بطلب المستخدم)، بلا خانة «رصيد الفترة فقط».

    python3 tools/check_period_only.py
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="perio_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402
from database.database import db  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


T = datetime.date.today()
d = lambda n: (T - datetime.timedelta(days=n)).isoformat()  # noqa: E731
with db() as c:
    box, other = acc_id(c, "1400"), acc_id(c, "3900")
    code = c.execute("SELECT code FROM accounts WHERE id=?", (box,)).fetchone()[0]
    # قبل الفترة: 1000 ريال و 50 جم — وفي الفترة: +200 −30 ريال و +5 −2 جم
    post_entry(c, d(60), "رصيد قديم", [
        {"account_id": box, "cash_debit": 1000, "gold_debit": 50},
        {"account_id": other, "cash_credit": 1000, "gold_credit": 50}],
        username="t")
    post_entry(c, d(5), "قبض في الفترة", [
        {"account_id": box, "cash_debit": 200, "gold_debit": 5},
        {"account_id": other, "cash_credit": 200, "gold_credit": 5}],
        username="t")
    post_entry(c, d(3), "صرف في الفترة", [
        {"account_id": other, "cash_debit": 30, "gold_debit": 2},
        {"account_id": box, "cash_credit": 30, "gold_credit": 2}],
        username="t")

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.general_ledger_screen as _gl  # noqa: E402
from ui.general_ledger_screen import GeneralLedgerScreen  # noqa: E402
_gl.err = lambda *a, **k: print("   رسالة خطأ:", *[str(x)[:200] for x in a[1:]])
_gl.info = lambda *a, **k: None
scr = GeneralLedgerScreen({"username": "t", "role": "accountant"})
scr.refresh()
i = scr.account.findData(code)
scr.account.setCurrentIndex(i)
scr.d_from.setDate(QtCore.QDate.fromString(d(10), "yyyy-MM-dd"))
scr.d_to.setDate(QtCore.QDate.fromString(d(0), "yyyy-MM-dd"))
scr.load()
ops = [r["op"] for r in scr.rows]
check("لا خانة «رصيد الفترة فقط» (لا تعرّض رأس الكشف)",
      not hasattr(scr, "period_only"))
check("الفترة المحدّدة تبدأ بسطر «رصيد سابق»: 1000 ريال · 50 جم",
      ops and ops[0] == "رصيد سابق"
      and abs(scr.rows[0]["cbal"] - 1000) < 1e-6
      and abs(scr.rows[0]["gbal"] - 50) < 1e-6,
      [(r["op"], r["gbal"], r["cbal"]) for r in scr.rows])
check("والرصيد التراكمي يكمل منه: نقد 1200 ثم 1170 — ذهب 55 ثم 53",
      [r["cbal"] for r in scr.rows[1:]] == [1200.0, 1170.0]
      and [round(r["gbal"], 3) for r in scr.rows[1:]] == [55.0, 53.0],
      [(r["gbal"], r["cbal"]) for r in scr.rows])
last = scr.table.rowCount() - 1
check("صف الإجمالي: رصيد الحساب آخر الفترة (1,170 ريال)", "1,170" in (
    scr.table.item(last, 10).text() if scr.table.item(last, 10) else ""),
    scr.table.item(last, 10).text() if scr.table.item(last, 10) else "")
check("وبطاقة الرصيد كذلك", "1,170" in scr.c_bal.value_lbl.text(),
      scr.c_bal.value_lbl.text())
aid, kw = scr._print_args()
check("والطباعة بالأسطر نفسها ومعها الرصيد السابق",
      [r["cbal"] for r in kw["rows"]] == [1000.0, 1200.0, 1170.0])
from services import print_manager as pm  # noqa: E402
with db(readonly=True) as c:
    html = pm._tpl_statement(c, aid, **kw)
check("ورقة الطباعة فيها «رصيد سابق»", "رصيد سابق" in html)
scr.op_kind.setCurrentIndex(scr.op_kind.findData("قيد يومي"))
scr.load()
check("ومع ترشيح العملية: يبقى «رصيد سابق» ويكمل الرصيد منه",
      [r["op"] for r in scr.rows][0] == "رصيد سابق"
      and [r["cbal"] for r in scr.rows] == [1000.0, 1200.0, 1170.0],
      [(r["op"], r["cbal"]) for r in scr.rows])
scr.op_kind.setCurrentIndex(scr.op_kind.findData("مبيعات"))
scr.load()
check("ونوعٌ لا حركة له في الفترة: «رصيد سابق» وحده",
      [r["op"] for r in scr.rows] == ["رصيد سابق"]
      and abs(scr.rows[0]["cbal"] - 1000) < 1e-6,
      [(r["op"], r["cbal"]) for r in scr.rows])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
