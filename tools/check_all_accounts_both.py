# -*- coding: utf-8 -*-
"""5.12.106 — كل حسابٍ في كل فرعٍ من الدليل يُتعامل معه ذهباً ونقداً.

طلب المستخدم: «ابغا اي حساب ف دليل الحسابات بكل حساب بكل فرع التعامل يكون مع
الكل ذهب و نقد لان سويت صرف ذهب ل موظف رفض». يُفحص: الدليل كله مفتوح (الجديد
والقديم بعد الترقية)، وسند صرف وقبض ذهبٍ ونقدٍ لكل نوع جهة ولكل حسابٍ فرعي،
والشاشة لا تُقفل خانة، والميزان متزنٌ في النهاية، والرواتب كما كانت.

    python3 tools/check_all_accounts_both.py
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="both_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database import seed  # noqa: E402
from database.database import db  # noqa: E402
from models import (coa, entities, entity_types, purchases, reports,  # noqa: E402
                    vouchers)
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def closed(c):
    return [r["code"] for r in c.execute(
        "SELECT code FROM accounts WHERE COALESCE(balance_type,'')<>'both'")]


print("── 1) الدليل")
with db(readonly=True) as c:
    check("كل حسابات الدليل الجديد مفتوحة للذهب والنقد", not closed(c), closed(c))
with db() as c:
    c.execute("UPDATE accounts SET balance_type='cash' WHERE code LIKE '1%'")
    c.execute("UPDATE accounts SET balance_type='gold' WHERE code LIKE '5%'")
seed.ensure_new_accounts()
with db(readonly=True) as c:
    check("وقاعدةٌ قديمة تُفتح كلها عند أول تشغيل بعد التحديث", not closed(c),
          closed(c)[:5])

print("── 2) كل جهةٍ من كل نوع: صرف وقبض ذهباً ونقداً")
E = {}
with db() as c:
    X = entity_types.create(c, "شركات الشحن", side="liability",
                            balance_type="cash", username="t")
    for t, kw in (("customer", {}), ("supplier", {"vat_number": "300000000000003"}),
                  ("other", {}),
                  ("employee", {"basic_salary": 3000}),
                  ("worker", {"basic_salary": 2000}),
                  ("partner", {}),
                  (X, {})):
        E[t] = entities.add_entity(c, f"اسم {t}", t, username="t", **kw)
    c.execute("UPDATE entities SET direct_pay=1 WHERE id=?", (E["worker"],))
    sub_id = coa.add_sub_account(c, acc_id(c, "1500"), "بنك الراجحي", "t",
                                 "cash")["id"]
    exp_id = coa.add_sub_account(c, acc_id(c, "5900"), "عمولات", "t")["id"]
    check("وكل ما أُنشئ مفتوحٌ للاثنين", not closed(c), closed(c))
for t, e in E.items():
    try:
        with db() as c:
            a = entities.get_entity(c, e)["account_id"]
            g0, c0 = account_balance(c, a)
            vouchers.create_voucher(c, "payment", D, "t", entity_id=e, rows=[
                {"kind": "gold", "karat": 18, "weight": 10},
                {"kind": "cash", "amount": 500}], expense_account_id=0)
            g1, c1 = account_balance(c, a)
            vouchers.create_voucher(c, "receipt", D, "t", entity_id=e, rows=[
                {"kind": "gold", "karat": 21, "weight": 3},
                {"kind": "cash", "amount": 100}])
            g2, c2 = account_balance(c, a)
        good = (abs(g1 - g0 - 10) < 0.001 and abs(c1 - c0 - 500) < 0.01
                and abs(g2 - g1 + 3.5) < 0.001 and abs(c2 - c1 + 100) < 0.01)
        info = (g0, c0, g1, c1, g2, c2)
    except Exception as x:                           # noqa: BLE001
        good, info = False, x
    check(f"سند صرف ثم قبض ذهباً ونقداً: {entities.TYPE_LABELS.get(t, t)}",
          good, info)

print("── 3) وأي حسابٍ من الشجرة")
for name, aid in (("فرعٌ من البنك", sub_id), ("مصروفٌ جديد", exp_id)):
    try:
        with db() as c:
            vouchers.create_voucher(c, "payment", D, "t", account_id=aid,
                                    rows=[
                {"kind": "gold", "karat": 18, "weight": 2},
                {"kind": "cash", "amount": 50}])
            b = account_balance(c, aid)
        good, info = abs(b[0] - 2) < 0.001 and abs(b[1] - 50) < 0.01, b
    except Exception as x:                           # noqa: BLE001
        good, info = False, x
    check(f"سند صرفٍ ذهباً ونقداً: {name}", good, info)

print("── 3ب) الصرف المحمَّل على المصروف: عاملٌ يُصرف له مباشرةً ذهباً")
try:
    with db() as c:
        a = entities.get_entity(c, E["worker"])["account_id"]
        x_acc = vouchers.expense_default_account(c, E["worker"])
        g0, x0 = account_balance(c, a)[0], account_balance(c, x_acc)[0]
        vouchers.create_voucher(c, "payment", D, "t", entity_id=E["worker"],
                                rows=[{"kind": "gold", "karat": 18,
                                       "weight": 1.5}])
        g1, x1 = account_balance(c, a)[0], account_balance(c, x_acc)[0]
    check("الذهب على حساب المصروف، وحساب العامل كما كان",
          abs(x1 - x0 - 1.5) < 0.001 and abs(g1 - g0) < 0.001,
          (g0, g1, x0, x1))
except Exception as x:                               # noqa: BLE001
    check("الذهب على حساب المصروف، وحساب العامل كما كان", False, x)

print("── 4) رصيدٌ افتتاحي ذهب لموظف")
try:
    with db() as c:
        n = entities.add_entity(c, "موظف بعهدة", "employee", username="t",
                                basic_salary=1500, open_gold=4, open_cash=200)
        a = entities.get_entity(c, n)["account_id"]
        b = account_balance(c, a)
    check("يُقبل ويُقيَّد", abs(b[0] - 4) < 0.001 and abs(b[1] - 200) < 0.01, b)
except Exception as x:                               # noqa: BLE001
    check("يُقبل ويُقيَّد", False, x)

print("── 5) الشاشة: لا خانة مقفلة ولا رسالة رفض")
from ui.vouchers_screen import VouchersScreen  # noqa: E402

U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
s = VouchersScreen(U)
s.refresh()
i = s.entity_combo.findData(E["employee"])
s.entity_combo.setCurrentIndex(i)
app.processEvents()
off = [w for w in ("g_weight", "g_karat", "c_amount")
       if not getattr(s, w).isEnabled()]
check("الموظف في سند الصرف: كل خانات الذهب والنقد مفتوحة", i >= 0 and not off,
      (i, off))
check("ولا شيء باقٍ من رسالة «حساب نقدي لا يقبل الذهب»",
      not hasattr(s, "measure_note"))
from ui.coa_screen import CoaScreen  # noqa: E402

t = CoaScreen(U)
t.refresh()
with db(readonly=True) as c:
    txt = [x.text() for r in c.execute("SELECT * FROM accounts").fetchall()
           for x in t._row_items(r)]
check("دليل الحسابات: «ذهب ونقد» أمام كل حساب", "ذهب ونقد" in txt
      and "CASH_ONLY" not in txt and "GOLD_ONLY" not in txt, txt[:12])

print("── 6) لا أثر على غيرها")
with db(readonly=True) as c:
    pur = {a["code"] for a in purchases.purchase_accounts(c, "expense")}
    check("قائمة المشتريات العامة بلا حسابات الفواقد — كما كانت",
          len(pur) > 5 and not pur & set(seed.WEIGHT_CODES), sorted(pur)[:8])
    r = c.execute("SELECT ROUND(SUM(l.gold_debit-l.gold_credit),3) g,"
                  " ROUND(SUM(l.cash_debit-l.cash_credit),2) c FROM"
                  " journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
                  " AND e.is_deleted=0").fetchone()
    check("كل القيود متزنة ذهباً ونقداً", not r["g"] and not r["c"], tuple(r))
    bs = reports.balance_sheet(c)
    check("والميزانية متزنة", bs["balanced_cash"] and bs["balanced_gold"],
          (bs["diff_cash"], bs["diff_gold"]))
    from models import self_audit
    au = [a for a in self_audit.scan(c, deep=True) if a[0] != "تنبيه"]
    check("والمراجع الذاتي بلا خطأ", not au, au[:3])
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
