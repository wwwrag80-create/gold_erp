# -*- coding: utf-8 -*-
"""رواتب العمال والإدارة: كل شهرٍ بأرقامه المسجَّلة، والراتب الجديد من شهره
وما بعده (5.12.145) — بالشاشة الحقيقية.

بلاغ صاحب النظام: «أحياناً الشهر الماضي تختلف الأرقام في الأعمدة… تأكد أن كل
شهر يكون بأرقامه وبياناته المسجَّلة ولا يكون فيه أي تلاعب»، وطلبه: «عندما
أغيّر راتب حساب يُعتمد راتبه من الشهر المغيَّر وباقي الأشهر القادمة».

    python3 tools/check_salary_months.py
"""
import datetime as dt
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="salmonths_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import coa, entities, mfg_costs  # noqa: E402
from models import worker_production as wp  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402
from ui import mfg_costs_screen as mcs  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def month(k, base=None):
    d = base or dt.date.today()
    y, m = d.year, d.month + k
    while m < 1:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return f"{y:04d}-{m:02d}"


def run(fn):
    with db() as conn:
        return fn(conn)


CASH = "1400"                    # الصندوق النقدي
P2, P1, P0, N1 = month(-2), month(-1), month(0), month(1)
U = {"username": "t", "role": "admin"}
errors = []
mcs.err = lambda _p, e: errors.append(str(e))
mcs.info = lambda *_a, **_k: None
mcs.ask = lambda *_a, **_k: True
mcs.posted = lambda *_a, **_k: None

A = run(lambda c: entities.add_entity(c, "أحمد علي", "worker", username="t",
                                      basic_salary=3000))
B = run(lambda c: entities.add_entity(c, "سالم", "worker", username="t",
                                      basic_salary=2500))
C = run(lambda c: entities.add_entity(c, "محاسب المكتب", "employee",
                                      username="t", basic_salary=4000))


def ent(eid):
    return run(lambda c: dict(c.execute(
        "SELECT * FROM entities WHERE id=?", (eid,)).fetchone()))


def eid_of(x):
    return x if isinstance(x, int) else (x["id"] if "id" in x.keys() else x)


A, B, C = eid_of(A), eid_of(B), eid_of(C)
EA, EB, EC = (ent(x)["employee_id"] for x in (A, B, C))
run(lambda c: [c.execute(f"UPDATE {t} SET created_at='2020-01-01 08:00:00'")
               for t in ("employees",)])

scr = mcs.MfgCostsScreen(U)
scr.resize(1300, 700)
scr.show()
app.processEvents()


def go(per):
    y, m = (int(x) for x in per.split("-"))
    scr.year.blockSignals(True)
    scr.year.setValue(y)
    scr.year.blockSignals(False)
    if scr.month.currentData() == m:
        scr._period_changed()
    else:
        scr.month.setCurrentIndex(m - 1)
    app.processEvents()


KEYS = [c[0] for c in mcs.SALARY_COLS]


def cell(name, key):
    """نصّ الخانة كما يراها المستخدم."""
    for i, r in enumerate(scr.salary_rows):
        if r["name"] == name:
            it = scr.s_table.item(i, KEYS.index(key))
            return it.text() if it else ""
    return None


def table(t=None, keys=None):
    """{الاسم: أرقام صفّه المعروضة} — والإجمالي معها."""
    t = t or scr.s_table
    out = {}
    for i in range(t.rowCount()):
        row = [t.item(i, c).text() if t.item(i, c) else ""
               for c in range(t.columnCount())]
        out[row[0]] = row[1:]
    return out


def write(name, key, text):
    """يكتب في خانةٍ من جدول الرواتب كما يكتب المستخدم."""
    for i, r in enumerate(scr.salary_rows):
        if r["name"] == name:
            c = KEYS.index(key)
            scr.s_table.setCurrentCell(i, c)
            it = scr.s_table.item(i, c)
            if not it.flags() & QtCore.Qt.ItemIsEditable:
                return False
            it.setText(text)
            app.processEvents()
            return True
    return None


def targets(per, rows):
    run(lambda c: mfg_costs.save_targets(c, per, rows, "t"))


def t_row(eid, name, target, ot=0, absence=0, actual=0):
    r = {"employee_id": eid, "name": name, "month_days": 26, "hours": 10,
         "overtime_hours": ot, "absence": absence, "target_amount": target,
         "actual_output": actual}
    r.update(mfg_costs.compute_target_row(r))
    return r


def produce(per, work):
    run(lambda c: wp.save(c, per, "maker", [
        {"name": "أحمد علي", "issued": 100, "received": 20, "work1": work,
         "wire": 12, "karat": 750}], 8, 4, 750))


def pay(eid, amount, day):
    acc = ent(eid)["account_id"]
    run(lambda c: post_entry(c, day, "سند صرف", [
        {"account_id": acc, "cash_debit": amount},
        {"account_id": acc_id(c, CASH), "cash_credit": amount}], username="t"))


def last_day(per):
    return mfg_costs._period_range(per)[1]


def post(per, only=None):
    """إنزال الرواتب من الشاشة نفسها."""
    go(per)
    scr._ask_post = lambda pending: (
        setattr(scr, "_post_only", only or [r["employee_id"]
                                            for r in pending])
        or last_day(per))
    scr.post_salaries()
    app.processEvents()


print("── شهران ماضيان: يُسجَّلان وتُنزَل رواتبهما")
targets(P2, [t_row(EA, "أحمد علي", 750, ot=20, absence=2, actual=900),
             t_row(EB, "سالم", 600, ot=5, actual=650)])
produce(P2, 900)
go(P2)
write("أحمد علي", "bonus", "150")
pay(A, 1000, f"{P2}-15")
post(P2)
targets(P1, [t_row(EA, "أحمد علي", 750, ot=10, absence=1, actual=800),
             t_row(EB, "سالم", 600, ot=8, actual=700)])
produce(P1, 820)
pay(B, 700, f"{P1}-10")
post(P1, only=[EA, EB])                   # والمحاسب يبقى معلّقاً في شهره
check("لا خطأ في التسجيل والإنزال", not errors, errors)
go(P2)
two = table()
two_t = table(scr.t_table)
go(P1)
one = table()
one_t = table(scr.t_table)
check("الشهر المرحّل: ثلاثة أشخاص ورواتبهم",
      set(two) == {"أحمد علي", "سالم", "محاسب المكتب", "الإجمالي"}, two)
sal2 = {r["name"]: r for r in run(
    lambda c: mfg_costs.list_salaries(c, P2))}
check("صافي كل راتبٍ = قيده في الدفتر", all(
    abs(r["net_salary"] - run(lambda c, e=r["employee_id"]: c.execute(
        "SELECT SUM(l.cash_debit) v FROM journal_lines l JOIN mfg_salaries s"
        " ON s.entry_id=l.entry_id WHERE s.period=? AND s.employee_id=?",
        (P2, e)).fetchone()["v"])) < 0.01 for r in sal2.values()))

print("── ثم يتغيّر كل شيءٍ بعدهما")


def same(title, two_=None, one_=None):
    go(P2)
    a, at = table(), table(scr.t_table)
    go(P1)
    b, bt = table(), table(scr.t_table)
    d = [(k, x, y) for w, g in ((two_ or two, a), (one_ or one, b))
         for k in set(w) | set(g) for x, y in ((w.get(k), g.get(k)),)
         if x != y]
    check(f"{title}: الشهران الماضيان كما هما", not d, d[:2])
    return at, bt


pay(A, 2500, dt.date.today().isoformat())
pay(B, 900, dt.date.today().isoformat())
same("بعد سندات صرفٍ في هذا الشهر")
targets(P0, [t_row(EA, "أحمد علي", 750, actual=760),
             t_row(EB, "سالم", 600, actual=600)])
post(P0, only=[EB])
same("بعد إنزال راتب هذا الشهر")
now_b = run(lambda c: mfg_costs.balance_now(c, EB))
go(P0)
row_b = next(r for r in scr.salary_rows if r["employee_id"] == EB)
check("ورصيد الشهر الجاري هو رصيد الكشف الآن",
      abs(row_b["owed"] - now_b) < 0.01, (row_b["owed"], now_b))

targets(P2, [t_row(EA, "أحمد علي", 750, ot=99, absence=9, actual=100),
             t_row(EB, "سالم", 600, ot=50, actual=10)])
produce(P2, 333)
same("بعد تعديل تارجت وإنتاج شهرٍ مرحّل")
targets(P2, [t_row(EA, "أحمد علي", 750, ot=20, absence=2, actual=900),
             t_row(EB, "سالم", 600, ot=5, actual=650)])
produce(P2, 900)

run(lambda c: entities.update_entity(c, A, "t", basic_salary=5000))
run(lambda c: entities.update_entity(c, C, "t", basic_salary=4800))
same("بعد تغيير الراتب في بطاقة الجهة (ومنهم معلّقٌ لم يُنزَل)")
go(P0)
check("والشهر الجاري بالراتب الجديد", cell("أحمد علي", "basic_salary")
      in ("5,000.00", "5000.00"), cell("أحمد علي", "basic_salary"))

print("── الأسماء: أهلُ الشهر لا أهلُ اليوم")
D = eid_of(run(lambda c: entities.add_entity(
    c, "عامل جديد", "worker", username="t", basic_salary=2000)))
same("بعد إضافة عاملٍ جديد")
go(P0)
check("والجديد في شهره", cell("عامل جديد", "basic_salary") is not None)
for i, r in enumerate(scr.salary_rows):
    if r["name"] == "محاسب المكتب":
        scr.tabs.setCurrentWidget(scr._w_salary)
        scr.s_table.setCurrentCell(i, 0)
scr.drop_staff()
app.processEvents()
check("أُزيل من الشهر الجاري", cell("محاسب المكتب", "basic_salary") is None,
      errors[-1:])
same("بعد إزالة موظفٍ من جدول هذا الشهر")
go(N1)
check("ولا يظهر في الشهر القادم",
      cell("محاسب المكتب", "basic_salary") is None)
run(lambda c: mfg_costs.add_person(c, "salary", EC, "t", period=N1))
go(N1)
back = cell("محاسب المكتب", "basic_salary")
go(P0)
check("وإعادته من شهرٍ لا تعيده إلى ما قبله",
      back is not None and cell("محاسب المكتب", "basic_salary") is None)
run(lambda c: mfg_costs.add_person(c, "salary", EC, "t", period=P0))

run(lambda c: coa.rename_account(c, ent(A)["account_id"], "أحمد علي حسن",
                                 "t"))


def ren(d):
    return {("أحمد علي حسن" if k == "أحمد علي" else k): v
            for k, v in d.items()}


at, bt = same("بعد إعادة تسمية العامل (بالاسم الجديد)", ren(two), ren(one))
check("وإنتاجُه المسجَّل يتبع اسمه في التارجت", at == ren(two_t)
      and bt == ren(one_t), [(k, at.get(k), v) for k, v in ren(two_t).items()
                             if at.get(k) != v][:1])
two, one = ren(two), ren(one)
run(lambda c: entities.update_entity(c, B, "t", name="سالم ناصر"))
two["سالم ناصر"], one["سالم ناصر"] = two.pop("سالم"), one.pop("سالم")
same("وبعد تسميةٍ من بطاقة الجهة")

run(lambda c: c.execute("UPDATE employees SET is_active=0 WHERE id=?", (EB,)))
same("بعد أن ترك عاملٌ العمل")
run(lambda c: c.execute("UPDATE employees SET is_active=1 WHERE id=?", (EB,)))

print("── الراتب الجديد من شهره وما بعده")
errors.clear()
go(P0)
scr.tabs.setCurrentWidget(scr._w_salary)
check("راتبٌ معلّق يُكتب أساسيّه في الجدول",
      write("أحمد علي حسن", "basic_salary", "5600"))
go(N1)
check("الشهر القادم بالراتب الجديد", cell("أحمد علي حسن", "basic_salary")
      in ("5,600.00", "5600.00"), cell("أحمد علي حسن", "basic_salary"))
go(month(6))
check("وبعد ستة أشهر كذلك", cell("أحمد علي حسن", "basic_salary")
      in ("5,600.00", "5600.00"))
check("وبطاقته بالراتب الجديد", ent(A)["basic_salary"] == 5600
      and run(lambda c: c.execute("SELECT basic_salary v FROM employees WHERE"
                                  " id=?", (EA,)).fetchone()["v"]) == 5600)
same("والأشهر الماضية براتبها")
go(N1)
write("أحمد علي حسن", "basic_salary", "6000")
go(P0)
check("تغييرٌ في شهرٍ قادم لا يمسّ الشهر الذي قبله",
      cell("أحمد علي حسن", "basic_salary") in ("5,600.00", "5600.00"),
      cell("أحمد علي حسن", "basic_salary"))
write("أحمد علي حسن", "basic_salary", "5700")
go(N1)
check("وما كُتب صراحةً لشهرٍ يبقى له", cell("أحمد علي حسن", "basic_salary")
      in ("6,000.00", "6000.00"))
go(P0)
write("سالم ناصر", "basic_salary", "9999")
check("راتبٌ مرحّل لا يُكتب فوقه في الجدول",
      cell("سالم ناصر", "basic_salary") in ("2,500.00", "2500.00"))
write("أحمد علي حسن", "basic_salary", "0")
go(N1)
go(P0)
check("شهرٌ بلا راتب (إجازة) يخصّ شهره", cell("أحمد علي حسن", "basic_salary")
      == "0.00" and run(lambda c: mfg_costs.salary_rates.at(
          c, EA, month(1))) == 6000)
write("أحمد علي حسن", "basic_salary", "5700")

print("── الخصم المكتوب بيد المستخدم")
write("عامل جديد", "deduction", "120")
write("أحمد علي حسن", "basic_salary", "5750")
check("تغيير أساسيّ عاملٍ لا يمسح خصم غيره",
      cell("عامل جديد", "deduction") == "120.00",
      cell("عامل جديد", "deduction"))
write("عامل جديد", "target_amount", "0")
targets(P0, [t_row(EA, "أحمد علي حسن", 750, actual=760),
             t_row(ent(D)["employee_id"], "عامل جديد", 100, actual=180)])
go(P1)
go(P0)
check("والتارجت غير المكتوب باليد يتبع شاشة التارجت",
      cell("عامل جديد", "target_amount") not in ("0.00", None),
      cell("عامل جديد", "target_amount"))
write("عامل جديد", "target_amount", "33")
go(P1)
go(P0)
check("والمكتوب باليد يبقى", cell("عامل جديد", "target_amount") == "33.00")

print("── تعديل المرحّل: بنافذته وحدها")
errors.clear()
row = next(r for r in run(lambda c: mfg_costs.list_salaries(c, P2))
           if r["employee_id"] == EA)
dlg = mcs.SalaryEditDialog(scr, row, last_day(P2))
check("النافذة تعرض الصافي المسجَّل بلا تغيير",
      f"{row['net_salary']:,.2f}" in dlg.net.text() and not dlg.values(),
      (dlg.net.text(), dlg.values()))
dlg.spins["overtime_hours"].setValue(row["overtime_hours"] + 4)
want = row["net_salary"] + 4 * row["overtime_rate"]
check("وساعات الإضافي تُعدَّل فيها", f"{want:,.2f}" in dlg.net.text(),
      dlg.net.text())
res = run(lambda c: mfg_costs.edit_posted_salary(
    c, P2, EA, dlg.values(), "t", entry_date=dlg.date()))
row2 = next(r for r in run(lambda c: mfg_costs.list_salaries(c, P2))
            if r["employee_id"] == EA)
check("فيتغيّر راتبه وقيده وحده", abs(row2["net_salary"] - want) < 0.01
      and abs(res["net"] - want) < 0.01 and row2["is_posted"],
      (row2["net_salary"], want))
go(P2)
got = table()
check("وبقية الصفوف كما هي", all(got[k] == two[k] for k in two
                                 if k not in ("أحمد علي حسن", "الإجمالي")))

print("── ما رُحّل قبل هذا الإصدار")
run(lambda c: (c.execute(
    "UPDATE mfg_salaries SET snap=0, hours=NULL, overtime_hours=NULL,"
    " absence=NULL, deduction=NULL, staff_kind=NULL, target_manual=NULL")))
want_net = {r["employee_id"]: r["net_salary"] for r in run(
    lambda c: mfg_costs.list_salaries(c, P2))}
go(P2)
g2 = table()
check("بلا تغييرٍ في التارجت: بنودُه كما كانت", g2["سالم ناصر"]
      == two["سالم ناصر"], (g2["سالم ناصر"], two["سالم ناصر"]))
run(lambda c: c.execute("UPDATE mfg_salaries SET snap=0"))
targets(P2, [t_row(EA, "أحمد علي حسن", 750, ot=77, absence=5, actual=1),
             t_row(EB, "سالم ناصر", 600, ot=40, actual=3)])
rows = run(lambda c: mfg_costs.list_salaries(c, P2))
bad = []
for r in rows:
    s = (r["basic_salary"] + r["overtime"] + r["target_amount"] + r["bonus"]
         - r["deduction"] - r["gold_deduction"])
    if abs(s - r["net_salary"]) > 0.011 or \
            abs(r["net_salary"] - want_net[r["employee_id"]]) > 0.011:
        bad.append((r["name"], s, r["net_salary"],
                    want_net[r["employee_id"]]))
check("وإن عُدّل تارجته بعد الإنزال: الصافي قيدُه، والبنود تجمعه", not bad,
      bad)

print("── شهرٌ من سنةٍ مضت بعد الانتقال إلى سنةٍ مستقلة")
from services import tenant_db, work_year, year_db  # noqa: E402
go(P0)
scr.autosave()
yr = dt.date.today().year
last = f"{yr}-12" if P0 <= f"{yr}-12" else P0
go(P0)
before = table()
year_db.start_fresh_year(yr + 1, "t")
year_db.activate(yr + 1)
for _l, f in main.prepare_steps():
    f()
run(lambda c: work_year.set_year(c, "t", yr + 1))
scr2 = mcs.MfgCostsScreen(U)
scr, old = scr2, scr
app.processEvents()
check("الشاشة تبدأ بشهر السنة المفتوحة", scr.period().startswith(
    str(yr + 1)), scr.period())
go(P0)
check("شهر السنة الماضية بأرقامه كما هي", table() == before,
      [(k, v, before.get(k)) for k, v in table().items()
       if v != before.get(k)][:2])
check("وللاطلاع وحده", write("أحمد علي حسن", "bonus", "5") is False
      and not scr._write_btns[0].isEnabled()
      and str(yr) in scr.save_state.text(), scr.save_state.text())
go(f"{yr + 1}-02")
check("والسنة الجديدة براتبه الأخير", cell("أحمد علي حسن", "basic_salary")
      in ("6,000.00", "6000.00"), cell("أحمد علي حسن", "basic_salary"))
check("وتُكتب فيها", scr._write_btns[0].isEnabled())
year_db.activate(yr)
run(lambda c: entities.update_entity(c, D, "t", basic_salary=2750))
year_db.activate(yr + 1)
check("وراتبٌ تغيّر في السنة السابقة يصل إلى التي بعدها",
      ent(D)["basic_salary"] == 2750, ent(D)["basic_salary"])
check("لا خطأ ظهر للمستخدم", not errors, errors)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
if BAD:
    print("فشل:", *BAD, sep="\n  - ")
sys.stdout.flush()
os._exit(1 if BAD else 0)
