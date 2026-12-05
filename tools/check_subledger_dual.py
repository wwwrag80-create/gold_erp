"""أرصدة المساعد: الشركاء والموظفون والعمال يتبعون الدليل (5.12.7).

    python3 tools/check_subledger_dual.py

* كل حساب شريكٍ في الدليل يظهر في «الشركاء» — المسجّل جهةً، وما أُنشئ في
  الدليل مباشرةً (جاري ورأس مال باسمه يُجمعان في سطرٍ واحد).
* حسابٌ نُقل إلى «حقوق الشركاء» يظهر فيها، وحساب شريكٍ نُقل منها إلى
  العملاء يظهر في العملاء ويخرج من الشركاء.
* الموظفون والعمال كذلك: السلف بصاحبها والمستحقات بمكانها.
* مجموع كل أستاذ = رصيد حساباته في الدليل.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="subdual_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import coa, entities  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def put(c, aid, cash=0.0, gold=0.0):
    """رصيدٌ دائن على الحساب (حقوق ملكية/مستحقات) أو مدين إن كان سالباً."""
    ln = {"account_id": aid}
    other = {"account_id": acc_id(c, "1400")}
    if cash >= 0:
        ln["cash_credit"], other["cash_debit"] = cash, cash
    else:
        ln["cash_debit"], other["cash_credit"] = -cash, -cash
    lines = [ln, other]
    if gold:
        lines.append({"account_id": aid, "gold_credit": gold})
        lines.append({"account_id": acc_id(c, "1100"), "gold_debit": gold})
    post_entry(c, D, "رصيد", lines, username="t")


def acc_new(c, parent_code, name):
    r = coa.add_sub_account(c, acc_id(c, parent_code), name, "t")
    return r if isinstance(r, int) else r["id"]


with db() as c:
    P1 = entities.add_entity(c, "شريك مسجّل", "partner", username="t",
                             share_percent=50)
    e1 = entities.get_entity(c, P1)
    put(c, e1["account_id"], 300)            # جاري
    put(c, e1["capital_account_id"], 5000, 2)  # رأس مال
    # شريكٌ أُنشئ في الدليل مباشرةً (بلا جهة): جاري ورأس مال باسمه
    j2 = acc_new(c, "3120", "جاري الشريك: سالم")
    r2 = acc_new(c, "3110", "رأس مال الشريك: سالم")
    put(c, j2, 120)
    put(c, r2, 8000)
    # شريكٌ برأس مالٍ وحده في الدليل
    r3 = acc_new(c, "3110", "خالد")
    put(c, r3, 1000)
    # عميلٌ نُقل حسابه إلى جاري الشركاء
    C1 = entities.add_entity(c, "عميل صار شريكاً", "customer", username="t")
    cacc = entities.get_entity(c, C1)["account_id"]
    put(c, cacc, -40)
    coa.move_account(c, cacc, acc_id(c, "3120"), "t", entity_ok=True)
    # شريكٌ نُقل حسابه الجاري إلى العملاء
    P4 = entities.add_entity(c, "شريك نُقل", "partner", username="t")
    e4 = entities.get_entity(c, P4)
    put(c, e4["account_id"], 77)
    coa.move_account(c, e4["account_id"], acc_id(c, "1600"), "t",
                     entity_ok=True)
    # موظف وعامل (السلف تحت 1950 لكليهما كما تُنشأ) — ومستحقات
    E1 = entities.add_entity(c, "موظف أ", "employee", username="t",
                             basic_salary=3000)
    W1 = entities.add_entity(c, "عامل ب", "worker", username="t",
                             basic_salary=2000)
    ee, ww = entities.get_entity(c, E1), entities.get_entity(c, W1)
    put(c, ee["account_id"], -500)            # سلفة الموظف
    put(c, ee["capital_account_id"], 3000)    # مستحقاته
    put(c, ww["account_id"], -200)
    put(c, ww["capital_account_id"], 2000)
    # مستحقاتٌ أُنشئت في الدليل تحت العمال بلا جهة
    wa = acc_new(c, "2250", "مستحقات العامل: ناصر")
    put(c, wa, 900)

with db(readonly=True) as c:
    s, d = entities.subledger_summary(c, "partner")
    by = {x["name"]: x for x in d}
    check("الشريك المسجّل: الجاري ورأس المال في سطره",
          by.get("شريك مسجّل", {}).get("cash") == -300
          and by["شريك مسجّل"]["cap_cash"] == -5000
          and by["شريك مسجّل"]["cap_gold"] == -2, by.get("شريك مسجّل"))
    check("شريكٌ أُنشئ في الدليل بلا جهة يظهر — وحساباه في سطرٍ واحد",
          by.get("سالم", {}).get("cash") == -120
          and by["سالم"]["cap_cash"] == -8000, sorted(by))
    check("وشريكٌ برأس مالٍ وحده يظهر", by.get("خالد", {}).get("cap_cash")
          == -1000 and by["خالد"]["account_id"] == r3, by.get("خالد"))
    check("حسابٌ نُقل إلى جاري الشركاء يظهر في الشركاء",
          by.get("عميل صار شريكاً", {}).get("cash") == 40)
    check("وحساب شريكٍ نُقل إلى العملاء يخرج من الشركاء",
          by.get("شريك نُقل", {}).get("cash", 0) == 0
          and by.get("شريك نُقل", {}).get("cap_cash", 0) == 0)
    _cs, cd = entities.subledger_summary(c, "customer")
    check("ويظهر في العملاء", any(x["account_id"] == e4["account_id"]
                                  for x in cd))
    g, cash = 0.0, 0.0
    for code in ("3110", "3120"):
        from models.accounts import subtree_ids
        for i in subtree_ids(c, acc_id(c, code)):
            from services.accounting_engine import account_balance
            bg, bc = account_balance(c, i)
            g, cash = g + bg, cash + bc
    check("مجموع أستاذ الشركاء = رصيد حقوق الشركاء في الدليل",
          abs(s["total_cash"] - cash) < 0.01 and abs(s["total_gold"] - g)
          < 0.001, (s, cash, g))
    check("بلا سطرٍ لحسابَي «رأس مال الشركاء» و«جاري الشركاء» الرقابيين",
          not any(x["name"].startswith(("رأس مال الشركاء", "جاري الشركاء"))
                  for x in d), [x["name"] for x in d])

    se, de = entities.subledger_summary(c, "employee")
    sw, dw = entities.subledger_summary(c, "worker")
    be, bw = {x["name"]: x for x in de}, {x["name"]: x for x in dw}
    check("الموظف: سلفته ومستحقاته في سطره، بلا العامل",
          be.get("موظف أ", {}).get("cash") == 500
          and be["موظف أ"]["cap_cash"] == -3000 and "عامل ب" not in be,
          sorted(be))
    check("العامل: سلفته (تحت 1950) ومستحقاته في سطره",
          bw.get("عامل ب", {}).get("cash") == 200
          and bw["عامل ب"]["cap_cash"] == -2000, sorted(bw))
    check("ومستحقاتٌ أُنشئت في الدليل تحت العمال تظهر",
          bw.get("ناصر", {}).get("cap_cash") == -900, sorted(bw))

# الشاشة نفسها
from PyQt5 import QtCore, QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.subledger_screen import SubLedgerScreen  # noqa: E402
scr = SubLedgerScreen({"username": "t", "role": "admin"})
scr.hide_zero.setChecked(False)
scr.category.setCurrentIndex(scr.category.findData("partner"))
scr.refresh()
names = [scr.table.item(i, 0).text() for i in range(scr.table.rowCount())]
check("شاشة أرصدة المساعد «الشركاء»: كل شركاء الدليل",
      {"شريك مسجّل", "سالم", "خالد", "عميل صار شريكاً"} <= set(names), names)

# ── لوحة التحكم: حسابٌ تحته حسابات ← أرصدة أستاذه المساعد ──
with db() as c:
    par = c.execute("SELECT parent_id FROM accounts WHERE code='1600'").fetchone()[0]
    CO = coa.add_sub_account(c, par, "شركة بفروعها", "t")
    CO = CO if isinstance(CO, int) else CO["id"]
    c.execute("UPDATE accounts SET is_postable=0 WHERE id=?", (CO,))
    acc_new_id = coa.add_sub_account(c, CO, "فرع جدة", "t")
    co_code = c.execute("SELECT code FROM accounts WHERE id=?", (CO,)).fetchone()[0]
with db(readonly=True) as c:
    k = {code: entities.subledger_key(c, acc_id(c, code))
         for code in ("1600", "2300", "1650", "3120", "3110", "2200", "2250",
                      "1400")}
    kco = entities.subledger_key(c, CO)
check("مفتاح الأستاذ المساعد: العملاء والموردون والجهات والشركاء والموظفون"
      " والعمال", k["1600"] == "customer" and k["2300"] == "supplier"
      and k["1650"] == "other" and k["3120"] == "partner"
      and k["3110"] == "partner" and k["2200"] == "employee"
      and k["2250"] == "worker", k)
check("وأي حسابٍ رئيسي آخر في الدليل ← حساباته الفرعية", kco == f"acc:{CO}")
check("وحساب الحركة بلا فروع ← كشفه (لا أستاذ مساعد)", k["1400"] is None)

from ui.dashboard_screen import DashboardScreen  # noqa: E402
opened, drilled = [], []
dash = DashboardScreen({"username": "t", "role": "admin"},
                       on_drill_code=drilled.append,
                       on_open_subledger=opened.append)
for code, want in (("1600", "customer"), (co_code, f"acc:{CO}"),
                   ("3120", "partner")):
    dash._rows = [{"code": code}]
    dash.table.setRowCount(1)
    dash.table.setColumnCount(1)
    dash.table.setItem(0, 0, QtWidgets.QTableWidgetItem("x"))
    dash.table.setCurrentCell(0, 0)
    dash.panels = [{"kind": "accounts"}]
    dash.current = 0
    dash._drill_row()
    check(f"لوحة التحكم: النقر على {code} يفتح أرصدة أستاذه المساعد",
          opened[-1:] == [want] and not drilled, (opened, drilled))
dash._rows = [{"code": "1400"}]
dash._drill_row()
check("والنقر على حساب حركة يفتح كشفه كما كان", drilled == ["1400"], drilled)
dash._rows = [{"code": "1600"}]
acts = [a for a, _f in dash._row_actions(QtCore.QPoint(1, 1))]
check("والزر الأيمن: الأستاذ المساعد أو كشف الحساب نفسه",
      any("الأستاذ المساعد" in a for a in acts)
      and any("كشف حساب" in a for a in acts), acts)

scr.open_key(f"acc:{CO}")
names2 = [scr.table.item(i, 0).text() for i in range(scr.table.rowCount())]
check("وشاشة الأرصدة تُفتح على الحساب الرئيسي بفروعه", "فرع جدة" in names2
      and scr.category.currentData() == f"acc:{CO}", names2)
scr.open_key("partner")
check("وعلى الفئة (ولو كانت المعروضة نفسها تُحدَّث)",
      scr.category.currentData() == "partner" and scr.table.rowCount() >= 4)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
