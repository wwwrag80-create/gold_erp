"""الأستاذ المساعد يتبع شجرة الحسابات (5.11.15).

    python3 tools/check_subledger_tree.py

* حسابٌ يُنقل في الدليل من العملاء إلى مجموعةٍ أخرى يخرج من أستاذ العملاء
  ويدخل أستاذ مجموعته الجديدة — ومجموع كل أستاذ = رصيد حسابه الرقابي في
  الدليل = صفّه في لوحة التحكم.
* نوع الجهة يتبع مكانها: خرج من العملاء إلى مجموعةٍ بلا نوع ← «جهة أخرى».
* ما نُقل قبل هذا الإصدار يُصحَّح عند التشغيل.
* ▲▼ في لوحة التحكم يحرّكان الصف الصحيح ولو غاب حسابٌ من الجدول، وكود
  الحساب المعاد ترقيمه يتبعه في اللوحات.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="subledger_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import coa, entities  # noqa: E402
from models import dash_panels as dp  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def bal(conn, code):
    r = dp.account_rows(conn, [code])[0]
    return round(r["cash_balance"], 2), round(r["gold_balance"], 3)


def led(conn, cat):
    s, d = entities.subledger_summary(conn, cat)
    return round(s["total_cash"], 2), round(s["total_gold"], 3), d


with db() as c:
    A = entities.add_entity(c, "عميل أ", "customer", username="t")
    B = entities.add_entity(c, "عميل ب", "customer", username="t")
    C = entities.add_entity(c, "عميل ج", "customer", username="t")
    for e, cash, gold in ((A, 1000, 5), (B, 250, 0), (C, 40, 1.5)):
        aid = entities.get_entity(c, e)["account_id"]
        post_entry(c, D, "رصيد", [
            {"account_id": aid, "cash_debit": cash, "gold_debit": gold},
            {"account_id": acc_id(c, "1400"), "cash_credit": cash},
            {"account_id": acc_id(c, "1100"), "gold_credit": gold}],
            username="t")
    cust0 = bal(c, "1600")
    # مجموعةٌ جديدة في الدليل (أنشأها المحاسب) بجوار العملاء
    par = c.execute("SELECT parent_id FROM accounts WHERE code='1600'").fetchone()[0]
    G = coa.add_sub_account(c, par, "أرصدة جهات أخرى", "t")
    G = G if isinstance(G, int) else G["id"]
    c.execute("UPDATE accounts SET is_postable=0 WHERE id=?", (G,))
    aA = entities.get_entity(c, A)["account_id"]
    coa.move_account(c, aA, G, "t")
    aB = entities.get_entity(c, B)["account_id"]
    coa.move_account(c, aB, acc_id(c, "1650"), "t")

with db(readonly=True) as c:
    gcode = c.execute("SELECT code FROM accounts WHERE id=?", (G,)).fetchone()[0]
    lc, lg, dc = led(c, "customer")
    check("حسابٌ نُقل من العملاء يخرج من أستاذ العملاء",
          not any(d["account_id"] in (aA, aB) for d in dc), [d["name"] for d in dc])
    check("ومجموع أستاذ العملاء = رصيد «إجمالي العملاء» في الدليل ولوحة التحكم",
          (lc, lg) == bal(c, "1600") and bal(c, "1600") != cust0,
          ((lc, lg), bal(c, "1600"), cust0))
    oc, og, do = led(c, "other")
    check("والجهات الأخرى: دخلها ما نُقل إليها، ومجموعها = لوحة التحكم",
          any(d["account_id"] == aB for d in do) and (oc, og) == bal(c, "1650"),
          ((oc, og), bal(c, "1650")))
    groups = entities.extra_ledger_groups(c)
    key = f"acc:{G}"
    check("المجموعة الجديدة في الدليل لها أستاذٌ مساعد في الشاشة",
          any(k == key for _l, k in groups), groups)
    xc, xg, dx = led(c, key)
    check("وفيه حسابها المنقول ومجموعه = رصيد المجموعة",
          [d["account_id"] for d in dx] == [aA] and (xc, xg) == bal(c, gcode),
          ((xc, xg), bal(c, gcode)))
    tA = entities.get_entity(c, A)["entity_type"]
    tB = entities.get_entity(c, B)["entity_type"]
    check("نوع الجهة يتبع مكانها: خرج من العملاء ← «جهة أخرى»", tA == "other"
          and tB == "other", (tA, tB))

# بياناتٌ نُقلت قبل هذا الإصدار: النوع بقي «عميل»
with db() as c:
    c.execute("UPDATE entities SET entity_type='customer' WHERE id=?", (A,))
with db() as c:
    fixed = entities.resync_all_types(c, "system")
with db(readonly=True) as c:
    check("ما نُقل قبل هذا الإصدار يُصحَّح عند التشغيل",
          entities.get_entity(c, A)["entity_type"] == "other" and fixed, fixed)

# ▲▼ في لوحة التحكم ورقم الحساب المعاد ترقيمه
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import dashboard_screen as ds  # noqa: E402
panels = dp.load_panels()
panels.append({"key": "t", "title": "تجربة", "accounts": ["9999", "1400", "1500", "1100"],
               "kind": "accounts", "ratios": [], "date_from": "", "date_to": "",
               "period": "", "unit": "gold", "start": ""})
dp.save_panels(panels)
s = ds.DashboardScreen({"username": "admin", "role": "admin", "id": 1})
s.panels = dp.load_panels()
s.current = len(s.panels) - 1
s.refresh()
names = [s.table.item(r, 0).text()[:4] for r in range(s.table.rowCount() - 1)]
s.table.setCurrentCell(1, 0)          # 1500 (والكود 9999 غير موجود فلا صفّ له)
s.move_row(-1)
after = [s.table.item(r, 0).text()[:4] for r in range(s.table.rowCount() - 1)]
check("▲ يحرّك الصف المحدد ولو غاب حسابٌ من الجدول", names == ["1400", "1500", "1100"]
      and after == ["1500", "1400", "1100"] and s.table.currentRow() == 0, (names, after))
s.move_row(1)
after2 = [s.table.item(r, 0).text()[:4] for r in range(s.table.rowCount() - 1)]
check("و▼ يعيده", after2 == ["1400", "1500", "1100"], after2)
with db() as c:
    aC = entities.get_entity(c, C)["account_id"]
    oldc = c.execute("SELECT code FROM accounts WHERE id=?", (aC,)).fetchone()[0]
    p2 = dp.load_panels()
    p2[-1]["accounts"].append(oldc)
    dp.save_panels(p2)
    r = coa.move_account(c, aC, G, "t", recode=True)
check("حسابٌ نُقل بإعادة ترقيم: كوده الجديد يتبعه في اللوحات (فلا يختفي صفّه)",
      r["code"] != oldc and r["code"] in dp.load_panels()[-1]["accounts"]
      and oldc not in dp.load_panels()[-1]["accounts"], (oldc, r["code"]))
with db(readonly=True) as c:
    xc, xg, dx = led(c, key)
    check("وأستاذ المجموعة يضمّه ومجموعه = رصيدها", aC in [d["account_id"] for d in dx]
          and (xc, xg) == bal(c, gcode), ((xc, xg), bal(c, gcode)))

# إخفاء الحسابات الصفرية (5.11.16) — في الجدول والطباعة
with db() as c:
    Z = entities.add_entity(c, "عميل صفري", "customer", username="t")
    Y = entities.add_entity(c, "عميل عليه رصيد", "customer", username="t")
    post_entry(c, D, "رصيد", [
        {"account_id": entities.get_entity(c, Y)["account_id"], "cash_debit": 75},
        {"account_id": acc_id(c, "1400"), "cash_credit": 75}], username="t")
from ui import subledger_screen as sls  # noqa: E402
scr = sls.SubLedgerScreen({"username": "admin", "role": "admin", "id": 1})
scr.category.setCurrentIndex(scr.category.findData("customer"))
scr.hide_zero.setChecked(False)
scr.refresh()
allr = [d["name"] for d in scr._visible_rows()]
scr.hide_zero.setChecked(True)
nz = [d["name"] for d in scr._visible_rows()]
check("«إخفاء الحسابات الصفرية»: لا يظهر في الجدول ولا في الطباعة إلا ما عليه رصيد",
      "عميل صفري" in allr and "عميل صفري" not in nz and nz
      and scr.table.rowCount() == len(nz), (allr, nz))
scr.hide_zero.setChecked(False)

# الذهب وحده أو النقد وحده أو كلاهما — في الجدول والطباعة (5.11.18)
def heads():
    return [scr.table.horizontalHeaderItem(i).text()
            for i in range(scr.table.columnCount())]
scr.dims.setCurrentIndex(scr.dims.findData("gold"))
hg = heads()
scr.dims.setCurrentIndex(scr.dims.findData("cash"))
hc = heads()
scr.dims.setCurrentIndex(scr.dims.findData("both"))
hb = heads()
from services import print_manager as pm  # noqa: E402
pg = pm.build_body("balances", "customer", rows=scr._visible_rows(), show="gold")
pc = pm.build_body("balances", "customer", rows=scr._visible_rows(), show="cash")
check("الأستاذ المساعد: «الذهب فقط» و«النقد فقط» و«كلاهما» — في الجدول والطباعة",
      not any("النقد" in h for h in hg) and any("الذهب" in h for h in hg)
      and not any("الذهب" in h for h in hc) and any("النقد" in h for h in hc)
      and len(hb) == len(hg) + 2 and "الأجور (ريال)" not in pg and "ذهب (" not in pc,
      (hg, hc, hb))
scr.dims.setCurrentIndex(scr.dims.findData("both"))

# طباعة لوحة التحكم: تفصيلي أو تقرير (5.11.18)
det = pm.build_body("dash_panel", 0, title="الصناديق", codes=["1400", "1500"],
                    mode="detail")
sm = pm.build_body("dash_panel", 0, title="الصناديق", codes=["1400", "1500"],
                   mode="summary")
check("طباعة لوحة التحكم: «تفصيلي» مدين ودائن ورصيد، و«تقرير» الرصيد وحده",
      "مدين ذهب" in det and "دائن نقد" in det and "مدين ذهب" not in sm
      and "رصيد الذهب" in sm and "الرصيد النقدي" in sm)

# أي حسابٍ رئيسي في الدليل — شركةٌ وفروعها (5.11.19)
with db() as c:
    p1650 = acc_id(c, "1650")
    def sub(parent, name):
        r = coa.add_sub_account(c, parent, name, "t")
        return r if isinstance(r, int) else r["id"]
    CO = sub(p1650, "شركة الأمل")
    BR1, BR2 = sub(CO, "فرع الرياض"), sub(CO, "فرع جدة")
    leaves = [sub(BR1, "الرياض — نقدي"), sub(BR1, "الرياض — ذهب"), sub(BR2, "جدة — عام")]
    for i, L in enumerate(leaves):
        post_entry(c, D, "فرع", [
            {"account_id": L, "cash_debit": 100 * (i + 1), "gold_debit": i + 1},
            {"account_id": acc_id(c, "1400"), "cash_credit": 100 * (i + 1)},
            {"account_id": acc_id(c, "1100"), "gold_credit": i + 1}], username="t")
with db(readonly=True) as c:
    gt = {r["id"]: r for r in entities.group_tree(c)}
    co_code = c.execute("SELECT code FROM accounts WHERE id=?", (CO,)).fetchone()[0]
    co_bal = bal(c, co_code)
    check("شجرة الحسابات الرئيسية بأرصدتها: الشركة وفرعاها وعدد حساباتها",
          CO in gt and BR1 in gt and BR2 in gt and gt[CO]["n"] == 3
          and (gt[CO]["cash"], gt[CO]["gold"]) == co_bal, (gt.get(CO), co_bal))
    s1, d1 = entities.branch_ledger(c, CO)
    check("«تجميع بالفروع»: كل فرعٍ سطرٌ برصيده المجمّع، ومجموعها = رصيد الشركة",
          [d["account_id"] for d in d1] == [BR1, BR2] and all(d["branch"] for d in d1)
          and (s1["total_cash"], s1["total_gold"]) == co_bal
          and d1[0]["cash"] == 300 and d1[1]["cash"] == 300, (d1, co_bal))
    s2, d2 = entities.subledger_summary(c, f"acc:{CO}")
    check("وبلا تجميع: كل حسابات الشركة في كل فروعها، ومجموعها = رصيدها",
          sorted(d["account_id"] for d in d2) == sorted(leaves)
          and (s2["total_cash"], s2["total_gold"]) == co_bal, (len(d2), co_bal))
scr.open_group(CO, push=True)
scr.by_branch.setChecked(True)
rows_b = [d["name"] for d in scr._visible_rows()]
scr._open_row(scr._visible_rows()[0])
inside = [d["account_id"] for d in scr._visible_rows()]
path_txt = scr.path.text()
scr.go_back()
back = scr.category.currentData()
scr.by_branch.setChecked(False)
check("في الشاشة: الشركة بفروعها، والفرع يُفتح بحساباته، و«⬆ رجوع» يعود",
      rows_b == ["📁 فرع الرياض", "📁 فرع جدة"] and sorted(inside) == sorted(leaves[:2])
      and "فرع الرياض" in path_txt and back == f"acc:{CO}", (rows_b, inside, path_txt, back))

# ترتيب العملاء: الأعلى رصيداً أو الأعلى سداداً (5.11.18)
from ui import customers_screen as cs  # noqa: E402
cust = cs.CustomersScreen({"username": "admin", "role": "admin", "id": 1}) \
    if hasattr(cs, "CustomersScreen") else None
if cust is not None:
    rows = [{"name": "أ", "gold": {"paid": 1, "remaining": 9, "sales": 1},
             "cash": {"paid": 0, "remaining": 0, "sales": 0}},
            {"name": "ب", "gold": {"paid": 8, "remaining": 2, "sales": 5},
             "cash": {"paid": 0, "remaining": 0, "sales": 0}}]
    cust.sort_by.setCurrentIndex(cust.sort_by.findData("remaining"))
    a = [r["name"] for r in cust._sorted(rows, "gold")]
    cust.sort_by.setCurrentIndex(cust.sort_by.findData("paid"))
    b = [r["name"] for r in cust._sorted(rows, "gold")]
    check("العملاء — المبيعات والسداد: الترتيب بالأعلى رصيداً أو الأعلى سداداً",
          a == ["أ", "ب"] and b == ["ب", "أ"], (a, b))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
