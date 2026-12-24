"""المراجع الآلي وتحويل الجهات ورابط المدير والرواتب (5.12.82).

    python3 tools/check_self_audit.py

1) جهةٌ «أخرى» تُنقل إلى موظف (والعكس) ببنيتها كاملة — وتخرج من أستاذ
   «الأخرى» وتدخل أستاذ الموظفين وشاشة الرواتب؛ ونقل حسابها في الدليل تحت
   «سلف الموظفين» يحوّلها آلياً.
2) المراجع الآلي: يُصلح بنفسه ما لا يمسّ قيداً (نوع الجهة · بنية الموظف ·
   نوع الحساب · بادئ الاسم) وينبّه إلى ما يحتاج المحاسب (قيدٌ غير متوازن ·
   ميزانية لا تتوازن · سطرٌ على حسابٍ مفقود) — وقاعدةٌ سليمة بلا ملاحظات.
3) الشارة والنافذة والمراقبة: بعد تغيير البيانات وسكونٍ قصير يراجع وحده.
4) رابط المدير: وزن دفعة التوريد = المقيد في الدفعة (لا رصيد الرقم
   التجميعي التراكمي)، وسند القبض بفرق الصافي والخصم المسموح بتفصيله.
5) الرواتب: إنزال راتب شخصٍ واحد أو بعضهم، والباقون معلّقون.
6) «مخزون الذهب» اسم حساب 1230 · وشاشة المشتريات/مرتجعها في القائمة (5.12.96).
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="selfaudit_")
os.environ["JADEITE_STOCK_GUARD"] = "on"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (coa, entities, inventory, mfg_costs, payroll,  # noqa: E402
                    self_audit, vouchers)
from models.accounts import acc_id  # noqa: E402
from services import desk_guard  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

desk_guard.require = lambda *a, **k: None
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def names(c, cat):
    return [d["name"] for d in entities.subledger_summary(c, cat)[1]]


def parent_code(c, aid):
    return c.execute("SELECT p.code FROM accounts a JOIN accounts p"
                     " ON p.id=a.parent_id WHERE a.id=?", (aid,)).fetchone()[0]


# ══ 1) تحويل الجهات ══
print("── 1) «أخرى» ← موظف ← «أخرى»")
with db() as c:
    SALEM = entities.add_entity(c, "سالم", "other", username="t",
                                open_cash=500)
    entities.change_entity_type(c, SALEM, "employee", "t")
    e = entities.get_entity(c, SALEM)
    bal = account_balance(c, e["account_id"])
    emps = [r["name"] for r in payroll.list_employees(c, active_only=True,
                                                      kind="employee")]
    other, emp = names(c, "other"), names(c, "employee")
    pc, cap_pc = parent_code(c, e["account_id"]), parent_code(
        c, e["capital_account_id"])
    aname = c.execute("SELECT name FROM accounts WHERE id=?",
                      (e["account_id"],)).fetchone()[0]
check("صار موظفاً: حسابه بقيوده ورصيده تحت سلف الموظفين 1950",
      e["entity_type"] == "employee" and pc == "1950"
      and abs(bal[1] - 500) < 0.01 and aname == "موظف: سالم", (pc, bal, aname))
check("وله حساب مستحقات تحت 2200 وبطاقة مسيرٍ واحدة",
      cap_pc == "2200" and emps.count("سالم") == 1, (cap_pc, emps))
check("خرج من أستاذ «الأخرى» ودخل أستاذ الموظفين مرةً واحدة",
      "سالم" not in other and emp.count("سالم") == 1, (other, emp))
with db() as c:
    entities.change_entity_type(c, SALEM, "other", "t")
    e = entities.get_entity(c, SALEM)
    emps = [r["name"] for r in payroll.list_employees(c, active_only=True,
                                                      kind="employee")]
    other, emp = names(c, "other"), names(c, "employee")
    pc = parent_code(c, e["account_id"])
check("وعاد «أخرى»: حسابه تحت 1650 وخرج من الرواتب وأستاذ الموظفين",
      e["entity_type"] == "other" and pc == "1650" and "سالم" not in emps
      and other.count("سالم") == 1 and "سالم" not in emp, (pc, emps, emp))

with db() as c:
    W = entities.add_entity(c, "عامل المستحقات", "worker", username="t",
                            basic_salary=2000)
    we = entities.get_entity(c, W)
    from services.accounting_engine import post_entry
    post_entry(c, D, "استحقاق", [
        {"account_id": acc_id(c, "5700"), "cash_debit": 300},
        {"account_id": we["capital_account_id"], "cash_credit": 300}],
        username="t")
try:
    with db() as c:
        entities.change_entity_type(c, W, "other", "t")
    blocked = False
except ValueError as ex:
    blocked = "مستحقات" in str(ex)
check("عاملٌ له مستحقاتٌ لم تُصرف لا يُنقل — برسالةٍ تقول ما يُفعل", blocked)

with db() as c:
    FAHD = entities.add_entity(c, "فهد", "other", username="t")
    fe = entities.get_entity(c, FAHD)
    coa.move_account(c, fe["account_id"], acc_id(c, "1950"), "t")
    fe = entities.get_entity(c, FAHD)
check("نقل حسابه في الدليل تحت «سلف الموظفين» يجعله موظفاً ببنيته آلياً",
      fe["entity_type"] == "employee" and fe["capital_account_id"]
      and fe["employee_id"], dict(fe))

# ══ 2) المراجع الآلي ══
print("── 2) المراجع الآلي")
with db() as c:
    r0 = self_audit.run(c, deep=True)
check("قاعدةٌ سليمة: لا أخطاء ولا إصلاح (وتنبيه الرصيد الافتتاحي 3900"
      " وحده — صحيح محاسبياً)",
      r0["ok"] and not r0["errors"] and not r0["fixed"]
      and {x[1] for x in r0["items"] if x[0] == self_audit.WARN}
      <= {"حساب وسيط برصيد: 3900 الأرصدة الافتتاحية للتسوية"},
      ([x[:2] for x in r0["items"]], r0["fixed"]))
with db() as c:
    CUST = entities.add_entity(c, "عميل التجربة", "customer", username="t")
    ce = entities.get_entity(c, CUST)
    # أعطالٌ متعمّدة كما قد تُحدثها نسخةٌ قديمة أو تعديلٌ مباشر
    c.execute("UPDATE entities SET entity_type='supplier' WHERE id=?", (CUST,))
    c.execute("UPDATE accounts SET type='expense' WHERE id=?",
              (ce["account_id"],))
    se = entities.get_entity(c, FAHD)
    c.execute("UPDATE entities SET capital_account_id=NULL WHERE id=?",
              (FAHD,))
    c.execute("UPDATE accounts SET name='أخرى: فهد' WHERE id=?",
              (se["account_id"],))
with db() as c:
    r1 = self_audit.run(c)
    ce = entities.get_entity(c, CUST)
    t = c.execute("SELECT type FROM accounts WHERE id=?",
                  (ce["account_id"],)).fetchone()[0]
    se = entities.get_entity(c, FAHD)
    sname = c.execute("SELECT name FROM accounts WHERE id=?",
                      (se["account_id"],)).fetchone()[0]
    r1b = self_audit.run(c)
titles = {x[0] for x in r1["fixed"]}
check("أصلح نوع الجهة ليتبع مكان حسابها (مورد ← عميل)",
      ce["entity_type"] == "customer"
      and "نوع جهة يتبع مكان حسابها في الدليل" in titles, r1["fixed"])
check("وأصلح نوع الحساب ليتبع جذره (مصروف ← أصل)",
      t == "asset" and "نوع حسابٍ يخالف جذره" in titles, (t, r1["fixed"]))
check("وأكمل بنية الموظف (حساب المستحقات)",
      se["capital_account_id"] and "بنية موظفٍ أو عامل ناقصة" in titles,
      r1["fixed"])
check("وصحّح اسم حسابه («أخرى: فهد» ← «موظف: فهد»)",
      sname == "موظف: فهد", sname)
check("وأعاد ربط حساب مستحقاته القائم — لا حساب مكرّر",
      not any(x[1] == "أسماء مكرّرة تحت الأب نفسه" for x in r1b["items"]),
      r1b["items"])
check("والمراجعة بعدها سليمة ولا تُصلح شيئاً مرتين",
      r1b["ok"] and not r1b["fixed"], (r1b["items"][:3], r1b["fixed"]))

with db() as c:
    eid = c.execute("INSERT INTO journal_entries(entry_date,description,"
                    "created_by) VALUES(?,?,?)",
                    (D, "قيدٌ معطوب للتجربة", "t")).lastrowid
    c.execute("INSERT INTO journal_lines(entry_id,account_id,cash_debit,"
              "cash_credit,gold_debit,gold_credit) VALUES(?,?,100,0,0,0)",
              (eid, acc_id(c, "1400")))
    c.execute("INSERT INTO journal_lines(entry_id,account_id,cash_debit,"
              "cash_credit,gold_debit,gold_credit) VALUES(?,?,0,40,0,0)",
              (eid, acc_id(c, "5700")))
with db(readonly=True) as c:
    r2 = self_audit.run(c, fix=False)
t2 = {x[1] for x in r2["items"] if x[0] == self_audit.ERROR}
check("ينبّه: قيدٌ غير متوازن", "قيود غير متوازنة (مدين ≠ دائن)" in t2, t2)
check("والميزانية لا تتوازن", "قائمة المركز المالي لا تتوازن" in t2, t2)
with db() as c:
    c.execute("UPDATE journal_entries SET is_deleted=1 WHERE id=?", (eid,))

# ══ 3) الشارة والمراقبة ══
print("── 3) المراقبة والشارة")
import ui.self_audit_ui as sau  # noqa: E402
w = sau.SelfAuditWatcher(start=False)
badge = sau.SelfAuditBadge(w)
w.run_now(wait=True)
check("بعد المراجعة: «الحسابات سليمة» في الشريط (لا أخطاء)",
      "سليمة" in badge.text() and w.result["ok"], badge.text())
sau.IDLE, sau.MIN_GAP = 0.0, 0.0
ran = []
orig = w.run_now
w.run_now = lambda deep=False, wait=False: ran.append(1) or orig(wait=True)
w._tick()                                   # خط الأساس
with db() as c:
    c.execute("UPDATE entities SET entity_type='supplier' WHERE id=?", (CUST,))
w._tick()                                   # رأى التغيير
w._tick()                                   # سكن ← يراجع
with db(readonly=True) as c:
    fixed_type = entities.get_entity(c, CUST)["entity_type"]
check("تغييرٌ في البيانات ← يراجع وحده ويُصلح، ويُسجَّل ما أصلحه",
      ran and fixed_type == "customer"
      and any("نوع جهة" in x[1] for x in w.fixed_log),
      (ran, fixed_type, w.fixed_log))
w._tick()
w._tick()
check("ولا يعيد المراجعة بلا تغييرٍ جديد", len(ran) == 1, len(ran))
dlg = sau.SelfAuditDialog(None, w)
check("نافذة التفصيل: العنوان وما أُصلح", "سليمة" in dlg.head.text()
      and dlg.fixes.rowCount() >= 1, (dlg.head.text(), dlg.fixes.rowCount()))

# ══ 4) رابط المدير ══
print("── 4) رابط المدير")
from models import day_feed  # noqa: E402
from services import manager_web as mw  # noqa: E402
with db() as c:
    b1 = inventory.create_work_orders_batch(c, [
        {"wo_no": "B100", "gold": 20, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 10},
        {"wo_no": "0010", "gold": 30, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 5}], D, "t")
    b2 = inventory.create_work_orders_batch(c, [
        {"wo_no": "B101", "gold": 10, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 10},
        {"wo_no": "0010", "gold": 40, "small_stones": 0, "big_stones": 0,
         "wage_per_gram": 5}], D, "t")
    s1 = day_feed._supply(c, b1["entry_id"])
    s2 = day_feed._supply(c, b2["entry_id"])
check("وزن الدفعة الأولى = المقيد فيها (50) لا رصيد الإيطالي التراكمي",
      abs(s1["weight"] - 50) < 0.001, s1["weight"])
check("والدفعة الثانية تحمل نصيبها من الإيطالي (50)",
      abs(s2["weight"] - 50) < 0.001
      and any(i["wo"] == "0010" for i in s2["italian"]), s2)
with db() as c:
    CU2 = entities.add_entity(c, "مصنع الفرق", "customer", username="t")
    rv = vouchers.create_voucher(c, "receipt", D, "t", entity_id=CU2,
                                 net_diff=-25, disc_cash=10, disc_gold=1.5)
    det = day_feed._voucher(c, rv["id"])
txt = mw._amount_txt({"group": "receipt", "detail": det, "cash": 0})
check("سند قبضٍ بفرق الصافي والخصم المسموح وحدهما يظهر بتفصيله لا «—»",
      "فرق الصافي 25.00 ريال (تخفيض)" in txt and "خصم مسموح 10.00 ريال"
      in txt and "خصم مسموح وزناً" in txt, txt)

# ══ 5) الرواتب ══
print("── 5) إنزال راتب شخصٍ واحد")
PER = D[:7]
with db() as c:
    A = entities.add_entity(c, "عامل أ", "worker", username="t",
                            basic_salary=3000)
    B = entities.add_entity(c, "عامل ب", "worker", username="t",
                            basic_salary=2500)
    ea = entities.get_entity(c, A)["employee_id"]
    eb = entities.get_entity(c, B)["employee_id"]
    rows = mfg_costs.list_salaries(c, PER)
    for r in rows:
        r.update(mfg_costs.compute_salary_row(r))
    mfg_costs.save_salaries(c, PER, rows, "t")
    res = mfg_costs.post_salaries(c, PER, "t", entry_date=D, rows=rows,
                                  only=[ea])
    after = {r["employee_id"]: r for r in mfg_costs.list_salaries(c, PER)}
    mfg_costs.refresh_posted(c, PER, list(after.values()))
check("أُنزل راتب «عامل أ» وحده — قيدٌ واحد",
      res["count"] == 1 and after[ea].get("is_posted")
      and not after[eb].get("is_posted"), (res, after[ea].get("is_posted"),
                                           after[eb].get("is_posted")))
try:
    with db() as c:
        mfg_costs.post_salaries(c, PER, "t", entry_date=D, only=[])
    empty_ok = False
except ValueError:
    empty_ok = True
check("وبلا اختيار أحدٍ يُرفض برسالة", empty_ok)
with db() as c:
    res2 = mfg_costs.post_salaries(c, PER, "t", entry_date=D)
check("ثم البقية متى شئت (عامل ب)", res2["count"] >= 1, res2)

import ui.mfg_costs_screen as mcs  # noqa: E402
scr = mcs.MfgCostsScreen({"username": "t", "role": "admin"})
pend = [{"employee_id": 1, "name": "س", "net_salary": 100},
        {"employee_id": 2, "name": "ص", "net_salary": 200}]


def _pick_one():
    dlg, _d, t = scr._post_dlg
    t.item(1, 0).setCheckState(QtCore.Qt.Unchecked)
    ok_btn = [b for b in dlg.findChildren(QtWidgets.QPushButton)
              if "إنزال" in b.text()][0]
    LABEL.append(ok_btn.text())
    dlg.accept()


LABEL = []
QtCore.QTimer.singleShot(0, _pick_one)
got = scr._ask_post(pend)
check("نافذة الإنزال: مربّعٌ عند كل اسم — والمحدَّد وحده يُنزَل",
      got and scr._post_only == [1] and "(1)" in LABEL[0],
      (got, scr._post_only, LABEL))

# ══ 6) الأسماء والقائمة ══
print("── 6) الأسماء والقائمة")
with db(readonly=True) as c:
    n1230 = c.execute("SELECT name FROM accounts WHERE code='1230'"
                      ).fetchone()[0]
check("حساب 1230 اسمه «مخزون الذهب»", n1230 == "مخزون الذهب", n1230)
from ui.main_window import MainWindow  # noqa: E402
mw_ = MainWindow({"username": "admin", "role": "admin",
                  "full_name": "admin"})
top = []
it = QtWidgets.QTreeWidgetItemIterator(mw_.sidebar)
while it.value():
    top.append(it.value().text(0))
    it += 1
PUR = "المشتريات/مرتجع المشتريات"
check("«المشتريات/مرتجع المشتريات» في القائمة بعد «مبيعات/مرتجعات» مباشرة",
      PUR in top and top.index(PUR) == top.index("مبيعات/مرتجعات") + 1
      and top.count(PUR) == 1, top[:12])
check("ومرّةً واحدة بين الشاشات (لا نسخة خفية معها)",
      mw_.screens.count(mw_.purchase_inv_screen) == 1)
from ui.widgets import shortcuts as sc_  # noqa: E402
check("وفي شريطها «سند صرف» لسداد المورد لا «سند قبض»",
      [b.text() for b in mw_.purchase_inv_screen.toolbar_widgets()]
      == [r[0] for r in sc_.PURCHASES]
      and any("سند صرف" in r[0] for r in sc_.PURCHASES),
      [b.text() for b in mw_.purchase_inv_screen.toolbar_widgets()])
check("وفي الشريط السفلي شارة المراجع الآلي",
      hasattr(mw_, "self_audit") and hasattr(mw_, "_sb_audit"))

# ══ 7) 5.12.85: تنبيها 3900 و6100 ══
print("── 7) الأرصدة الافتتاحية 3900 · ومركز التسكير 6100")
from models import closing, coa_audit, fixing, reports  # noqa: E402
from ui import self_audit_ui as sau  # noqa: E402
with db(readonly=True) as c:
    PRE = closing.opening_suspense(c)          # ما أدخلته الأقسام السابقة
with db() as c:
    closing.create_opening_entry(c, [
        {"code": "1400", "cash": 430000.55},
        {"code": "1230", "gold": 39255.125}], D, "t")
    FX = entities.add_entity(c, "عميل التسكير", "customer", username="t")
    fixing.create_fixing(c, FX, 10, 300, D, "t", kind="gold")


def _items(c):
    return {x[1]: x for x in coa_audit.audit(c)}


with db(readonly=True) as c:
    it0 = _items(c)
    bs0 = reports.balance_sheet(c)
    s0 = closing.opening_suspense(c)
w39 = it0.get("حساب وسيط برصيد: 3900 الأرصدة الافتتاحية للتسوية")
check("3900 برصيدٍ: تنبيهٌ يشرح أنه رأس المال الافتتاحي ويدلّ على زرّ التسوية",
      w39 and w39[0] == coa_audit.WARN and "رأس المال" in w39[2]
      and "⚖ تسوية الأرصدة الافتتاحية" in w39[2], w39)
p61 = [x for k, x in it0.items() if "6100" in k]
check("مركز التسكير 6100 برصيده: ملاحظةٌ تشرحه لا تنبيهٌ يطلب تصفيره",
      len(p61) == 1 and p61[0][0] == coa_audit.INFO
      and "لا يُصفَّر" in p61[0][2]
      and not any("6100" in k for k, x in it0.items()
                  if x[0] == coa_audit.WARN), p61)
check("رصيد 3900 يُقرأ كما في الدفاتر",
      abs(s0["cash"] - PRE["cash"] + 430000.55) < 0.01
      and abs(s0["gold"] - PRE["gold"] + 39255.125) < 0.0005,
      (s0["cash"], s0["gold"], PRE["cash"], PRE["gold"]))
dlg_ = sau.SelfAuditDialog(mw_, mw_.self_audit)
dlg_.check_now()
check("زرّ «⚖ تسوية الأرصدة الافتتاحية» يظهر للمحاسب مع التنبيه",
      not dlg_.btn_settle.isHidden())
od = sau.OpeningSettleDialog(dlg_, s0, __import__("services.numfmt",
                                                  fromlist=["x"]))
check("ونافذته تعرض المبلغين وتقترح رأس مال الشركاء",
      od.target() == "3110" and od.combo.count() == 2)
with db() as c:
    r = closing.settle_opening(c, od.target(), "t")
with db(readonly=True) as c:
    s1 = closing.opening_suspense(c)
    it1 = _items(c)
    bs1 = reports.balance_sheet(c)
    cap = account_balance(c, acc_id(c, "3110"))
    unbal = c.execute(
        "SELECT ROUND(SUM(cash_debit-cash_credit),2),"
        " ROUND(SUM(gold_debit-gold_credit),3) FROM journal_lines"
        " WHERE entry_id=?", (r["entry_id"],)).fetchone()
check("بعد التسوية: 3900 صفر · ورأس المال يحمل الرصيد نفسه · والقيد متوازن",
      not s1["rows"] and r["cash"] == s0["cash"] and r["gold"] == s0["gold"]
      and tuple(unbal) == (0.0, 0.0), (s1, r, tuple(unbal), cap))
check("والتنبيه زال",
      not any("3900" in k for k in it1), list(it1))
check("ومجموع الميزانية لم يتغيّر — متوازنةٌ قبل وبعد (ورواتب العمال المستحقة"
      " 2250 داخلها) — وبند «الأرصدة الافتتاحية» صار صفراً",
      bs1["total_equity"] == bs0["total_equity"]
      and bs0["balanced_cash"] and bs0["balanced_gold"]
      and bs1["balanced_cash"] and bs1["balanced_gold"]
      and dict((x[0], x[1:]) for x in bs1["equity"])["الأرصدة الافتتاحية"]
      == (0.0, 0.0),
      (bs0["total_equity"], bs1["total_equity"], bs0["diff_cash"],
       bs1["diff_cash"]))
from models import date_drift  # noqa: E402
check("وقيد التسوية من القيود النظامية (لا يُعدّ «مستنداً بتاريخٍ مغاير»)",
      "opening_settle" in date_drift.SYSTEM_SOURCES)
try:
    with db() as c:
        closing.settle_opening(c, "3110", "t")
    again = ""
except ValueError as e:
    again = str(e)
check("ولا تسويةَ ثانية لحسابٍ مصفَّر", "مصفَّر" in again, again)
dlg_.check_now()
check("والزرّ يختفي بعد التسوية", dlg_.btn_settle.isHidden())
mw_.user = {"username": "s", "role": "sales"}
with db() as c:
    closing.create_opening_entry(c, [{"code": "1400", "cash": 5}], D, "t")
dlg_.check_now()
check("وموظف المبيعات لا يرى زرّ التسوية", dlg_.btn_settle.isHidden())
dlg_.close()

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
