"""تنبيه العملاء المتأخرين في السداد (5.11.19).

    python3 tools/check_late_payers.py
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="late_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import customer_board as cb, entities, inventory, invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


T = datetime.date.today()
d = lambda n: (T - datetime.timedelta(days=n)).isoformat()  # noqa: E731
with db() as c:
    A = entities.add_entity(c, "عميل متأخر", "customer", username="t")
    B = entities.add_entity(c, "عميل منتظم", "customer", username="t")
    C = entities.add_entity(c, "عميل لم يسدّد أبداً", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{9300 + i}", "model_no": "L1", "gold": 10,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}
        for i in range(3)], d(90), "t")
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM work_orders")}
    for e, no, day in ((A, "9300", 80), (B, "9301", 70), (C, "9302", 45)):
        invoices.create_sale(c, e, [{"work_order_id": W[no]}], d(day), "t",
                             apply_vat=False)
    acc = lambda e: entities.get_entity(c, e)["account_id"]  # noqa: E731
    # A سدّد قليلاً قبل 50 يوماً · B سدّد قبل 5 أيام · C لم يسدّد
    for e, day in ((A, 50), (B, 5)):
        post_entry(c, d(day), "سداد", [
            {"account_id": acc_id(c, "1400"), "cash_debit": 10},
            {"account_id": acc(e), "cash_credit": 10}], username="t")
with db(readonly=True) as c:
    check("المدة الافتراضية 30 يوماً", cb.late_days(c) == 30)
    late = {x["name"]: x for x in cb.late_payers(c)}
check("متأخر: عليه رصيد وآخر سدادٍ قبل أكثر من 30 يوماً",
      "عميل متأخر" in late and late["عميل متأخر"]["days"] == 50
      and not late["عميل متأخر"]["never"], late.keys())
check("ولم يسدّد أبداً وآخر بيعٍ له قبل أكثر من 30 يوماً",
      "عميل لم يسدّد أبداً" in late and late["عميل لم يسدّد أبداً"]["never"])
check("والمنتظم (سدّد قبل 5 أيام) ليس فيها", "عميل منتظم" not in late)
check("الأطول تأخراً أولاً", list(late)[0] == "عميل متأخر", list(late))
with db() as c:
    cb.set_late_days(c, 60, "t")
with db(readonly=True) as c:
    late60 = [x["name"] for x in cb.late_payers(c)]
check("المدة يحددها المدير وتُحفظ (60 يوماً: لا أحد)", late60 == [], late60)
with db() as c:
    cb.set_late_days(c, 30, "t")

from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import customers_screen as cs  # noqa: E402
scr = cs.CustomersScreen({"username": "admin", "role": "admin", "id": 1})
scr.refresh()
check("شريط التنبيه في شاشة العملاء بعددهم ومدتهم",
      not scr.late_bar.isHidden() and "2 عميلاً" in scr.late_bar.text()
      and "30 يوماً" in scr.late_bar.text(), scr.late_bar.text())
dlg = cs.LatePayersDialog(scr, scr.user)
check("وقائمتهم: الاسم وآخر سداد والأيام وما عليهم",
      dlg.table.rowCount() == 2 and dlg.table.item(0, 0).text() == "عميل متأخر"
      and "لم يسدّد أبداً" in dlg.table.item(1, 2).text())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
