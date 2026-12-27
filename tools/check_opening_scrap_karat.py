"""5.12.111: الرصيد الافتتاحي لصندوق الكسر يظهر في لوحة التحكم بعياره.

    python3 tools/check_opening_scrap_karat.py

شاشة «أرصدة أول المدة» ← «عيارات»: 10 جم في خانة عيار 21 على صندوق الكسر
تظهر في لوحة صندوق الكسر تحت «عيار 21» بـ10 جم كما أُدخلت (لا 11.667 جم
عيار 18). وكذلك 24 و22 و18 معاً، و«وزن وأجور» بعيار النظام المختار.
- الرصيد المحاسبي (مكافئ 18) لا يتغيّر بحال — التوزيع على الأعيرة عرضٌ.
- حذف القيد الافتتاحي يُخرج أعياره من اللوحة (ومجموعها = رصيد الحساب).
- قيدٌ افتتاحي قديم (قبل 5.12.111) يُصحَّح مرةً واحدة من تفصيله المكتوب.
- غير صندوق الكسر لا يُكتب له شيء بالأعيرة.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="osk_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

QtWidgets.QDialog.exec_ = lambda self, *a, **k: 0
QtWidgets.QMessageBox.exec_ = lambda self, *a, **k: 0
for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import closing, dash_panels, stock_guard  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import karat_view as kv  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402
import ui.opening_stock_screen as oss  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def box():
    with db(readonly=True) as c:
        return {r["karat"]: r["actual"] for r in dash_panels.scrap_rows(c)}


def ledger():
    with db(readonly=True) as c:
        return account_balance(c, acc_id(c, "1310"))[0]


USER = {"username": "admin", "role": "super_admin", "is_super": True}
oss.posted = lambda *a, **k: None
oss.ask = lambda *a, **k: True
scr = oss.OpeningStockScreen(USER)
scr.refresh()


def pick(code):
    for i in range(scr.party.count()):
        if scr.party.itemData(i) == code:
            scr.party.setCurrentIndex(i)
            return True
    return False


print("— «عيارات» على صندوق الكسر —")
check("صندوق الكسر في قائمة الجهات", pick("1310"))
scr.set_method(oss.M_KARAT)
scr.k_spins[21].setValue(10)
scr.add_karat()
check("السطر يحمل وزن كل عيار", scr.lines and scr.lines[-1].get("karats") == {21: 10.0},
      scr.lines[-1:] if scr.lines else "")
scr.post()
b = box()
check("عيار 21 = 10 جم كما أُدخل", abs(b[21] - 10) < 0.001, b)
check("عيار 18 لا يأخذ شيئاً", abs(b[18]) < 0.001, b)
check("الرصيد المحاسبي مكافئ 18 = 11.667", abs(ledger() - 11.667) < 0.001, ledger())

pick("1310")
scr.set_method(oss.M_KARAT)
scr.k_spins[24].setValue(5)
scr.k_spins[22].setValue(2.5)
scr.k_spins[18].setValue(1.25)
scr.add_karat()
scr.post()
b = box()
check("عيار 24 = 5 · 22 = 2.5 · 18 = 1.25 · و21 باقٍ 10",
      [round(b[k], 3) for k in (24, 22, 18, 21)] == [5, 2.5, 1.25, 10], b)

print("— «وزن وأجور» بعيار النظام المختار —")
kv.set_active(21, "admin")
pick("1310")
scr.set_method(oss.M_WEIGHT)
scr.w_gold.setValue(3)
scr.add_weight()
scr.post()
b = box()
check("3 جم بعيار النظام (21) تظهر تحت عيار 21", abs(b[21] - 13) < 0.001, b)
kv.set_active(18, "admin")

print("— دائن (سالب) —")
pick("1310")
scr.set_method(oss.M_KARAT)
scr.k_side.sign = lambda: -1
scr.k_spins[21].setValue(4)
scr.add_karat()
scr.post()
del scr.k_side.sign
b = box()
check("الدائن ينقص عياره: 21 = 9", abs(b[21] - 9) < 0.001, b)

print("— لوحة التحكم نفسها —")
from ui.dashboard_screen import DashboardScreen  # noqa: E402
d = DashboardScreen(USER)
panels = dash_panels.load_panels()
sp = [p for p in panels if p.get("kind") == "scrap"]
if sp:
    with db(readonly=True) as c:
        d._render_scrap(c, sp[0])
    t = d.table
    cells = {t.item(i, 0).text(): t.item(i, 1).text() for i in range(t.rowCount())
             if t.item(i, 0) and t.item(i, 1)}
    check("جدول لوحة صندوق الكسر: «عيار 21» = 9.00", cells.get("عيار 21") in ("9.00", "9"), cells)
else:
    check("جدول لوحة صندوق الكسر موجود", False, [p.get("kind") for p in panels])

print("— الحذف والاستعادة —")
with db(readonly=True) as c:
    eid = c.execute("SELECT MAX(id) i FROM journal_entries WHERE"
                    " source_table='opening_entry' AND is_deleted=0").fetchone()["i"]
from services import audit  # noqa: E402
print("   ", audit.soft_delete_entry(eid, "admin"))
b = box()
check("حذف القيد الدائن يعيد 21 إلى 13", abs(b[21] - 13) < 0.001, b)
from services import gold_math  # noqa: E402


def same():
    b = box()
    return abs(round(sum(gold_math.to_base_karat(w, k) for k, w in b.items()), 3)
               - ledger()) < 0.002, (b, ledger())


check("مجموع الأعيرة (مكافئ 18) = رصيد الحساب بعد الحذف", *same())

print("— غير صندوق الكسر —")
with db() as c:
    n0 = c.execute("SELECT COUNT(*) n FROM scrap_moves").fetchone()["n"]
    closing.create_opening_entry(c, [{"code": "1100", "gold": 5, "cash": 0,
                                      "karats": {21: 4.286}}], "2026-01-01", "admin")
    n1 = c.execute("SELECT COUNT(*) n FROM scrap_moves").fetchone()["n"]
check("حسابٌ آخر لا تُكتب له حركة عيار", n0 == n1, (n0, n1))

print("— قيدٌ قديم قبل 5.12.111 —")
with db() as c:
    r = closing.create_opening_entry(c, [{
        "code": "1310", "gold": 11.667, "cash": 0,
        "desc": "رصيد افتتاحي بالعيارات — عيار 21: 10.00"}], "2026-01-01", "admin")
    # كما كان قبل الإصلاح: بلا حركة عيار
    c.execute("DELETE FROM scrap_moves WHERE ref_table='journal_entries'"
              " AND ref_id=?", (r["entry_id"],))
    # وسطرٌ لا يفسّره بيانه (مجموعٌ لا يطابق) — لا يُخمَّن له
    r2 = closing.create_opening_entry(c, [{
        "code": "1310", "gold": 50, "cash": 0,
        "desc": "رصيد افتتاحي بالعيارات — عيار 21: 10.00"}], "2026-01-01", "admin")
    c.execute("DELETE FROM scrap_moves WHERE ref_table='journal_entries'"
              " AND ref_id=?", (r2["entry_id"],))
b0 = box()
with db() as c:
    n = closing.backfill_opening_scrap(c)
    again = closing.backfill_opening_scrap(c)
b1 = box()
check("التصحيح يكتب القيد المطابق وحده", n == 1, n)
check("ولا يتكرر", again == 0, again)
check("القيد القديم صار تحت عيار 21 (+10)", abs(b1[21] - b0[21] - 10) < 0.001, (b0, b1))
check("مجموع الأعيرة = رصيد الحساب بعد التصحيح", *same())
check("parse: عياران", closing.parse_opening_karats(
    "رصيد افتتاحي بالعيارات — عيار 24: 1,234.50 · عيار 21: 10.00") == {24: 1234.5, 21: 10.0})
check("parse: بيانٌ آخر لا يُقرأ", closing.parse_opening_karats("رصيد افتتاحي") == {})

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
