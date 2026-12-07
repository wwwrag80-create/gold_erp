"""تصفير الذهب · تصفير النقد حتى 0.00 — وعدد الجهات يحاكي الشاشة (5.12.22).

    python3 tools/check_zero_balances.py

* «⚖ تصفير الكسور» في كشف الحساب وفي الأرصدة المساعدة: نافذةٌ فيها
  «تصفير الذهب» و«تصفير النقد» — يُصفَّر المختار وحده تماماً (0.00).
* الحدّ بعيار العرض: «0.10» بعيار 21 (0.117 بمكافئ 18) كسرٌ يُصفَّر — كان
  يُرفض لأن الحدّ كان بمكافئ 18.
* سطر الأستاذ المساعد بكل حساباته (الجاري ورأس المال · السلف والمستحقات)
  والفرعُ بحساباته — كان يُصفَّر الحساب الأول وحده فيبقى 0.01.
* ما فوق السقف رصيدٌ حقيقي لا يُمسّ.
* «عدد الجهات» والإجماليات = ما في الجدول (بعد الإخفاء والبحث).
* ميزان المراجعة متزن بالمنزلة الأخيرة، وفحوص الصحة الجديدة سليمة.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="zerobal_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import coa, entities, fractions as fr  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from services import health, karat_view as kv  # noqa: E402
from services.accounting_engine import account_balance, post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()


def exact(conn):
    r = conn.execute("SELECT SUM(CAST(ROUND(gold_debit*1000) AS INTEGER)) gd,"
                     " SUM(CAST(ROUND(gold_credit*1000) AS INTEGER)) gc,"
                     " SUM(CAST(ROUND(cash_debit*100) AS INTEGER)) cd,"
                     " SUM(CAST(ROUND(cash_credit*100) AS INTEGER)) cc"
                     " FROM journal_lines l JOIN journal_entries e ON"
                     " e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    return (r["gd"] or 0) - (r["gc"] or 0), (r["cd"] or 0) - (r["cc"] or 0)


def put(c, aid, gold=0.0, cash=0.0):
    """رصيدٌ مدين على الحساب (أو دائن إن كان سالباً) مقابل الصندوق والتشغيل."""
    lines = []
    if gold:
        a, o = {"account_id": aid}, {"account_id": acc_id(c, "1100")}
        if gold > 0:
            a["gold_debit"], o["gold_credit"] = gold, gold
        else:
            a["gold_credit"], o["gold_debit"] = -gold, -gold
        lines += [a, o]
    if cash:
        a, o = {"account_id": aid}, {"account_id": acc_id(c, "1400")}
        if cash > 0:
            a["cash_debit"], o["cash_credit"] = cash, cash
        else:
            a["cash_credit"], o["cash_debit"] = -cash, -cash
        lines += [a, o]
    post_entry(c, D, "رصيد", lines, username="t")


kv.set_active(21, "t")
check("عيار العرض 21 (كما عند المستخدم)", kv.active() == 21)

# ── 1) الحساب الواحد: الذهب وحده ثم النقد وحده ──
with db() as c:
    A = entities.add_entity(c, "عميل كسور 21", "customer", username="t")
    aA = entities.get_entity(c, A)["account_id"]
    put(c, aA, gold=0.117, cash=0.75)
    g, cash = account_balance(c, aA)
    check("الرصيد يظهر «0.10» بعيار 21 (0.117 مكافئ 18) و0.75 ريال",
          round(kv.g(g), 2) == 0.10 and cash == 0.75, (g, kv.g(g), cash))
    check("الطريقة القديمة كانت ترفض ذهبه (ليس «كسراً» بمكافئ 18)",
          fr.residual(c, aA)[0] == 0.0, fr.residual(c, aA))

from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.widgets import zero_fractions as zf  # noqa: E402
ASKED, ERRS = [], []
zf.ask = lambda _p, msg, *a, **k: (ASKED.append(msg), True)[1]
zf.info = lambda *a, **k: None
zf.err = lambda _p, e, *a, **k: ERRS.append(str(e))

dlg = zf.ZeroFractionsDialog(None, {"username": "t"}, [aA], "عميل")
check("النافذة: زرّا «تصفير الذهب» و«تصفير النقد» مفعّلان",
      dlg.b_gold.isEnabled() and dlg.b_cash.isEnabled()
      and "الذهب" in dlg.b_gold.text() and "النقد" in dlg.b_cash.text())
check("وجدولها بعيار العرض: 0.10 و0.75",
      dlg.table.rowCount() == 1 and dlg.table.item(0, 1).text() == "0.10"
      and dlg.table.item(0, 2).text() == "0.75",
      [dlg.table.item(0, i).text() for i in range(3)])
dlg.zero("gold")
with db(readonly=True) as c:
    g, cash = account_balance(c, aA)
check("«تصفير الذهب»: الذهب 0.000 تماماً — والنقد كما هو 0.75",
      g == 0.0 and cash == 0.75 and not ERRS, (g, cash, ERRS))
check("وزرّ الذهب يتعطّل بعدها (لا ذهب يُصفَّر)",
      not dlg.b_gold.isEnabled() and dlg.b_cash.isEnabled() and dlg.changed)
dlg.zero("cash")
with db(readonly=True) as c:
    check("«تصفير النقد»: الرصيد 0.00 تماماً بكل منازله",
          account_balance(c, aA) == (0.0, 0.0), account_balance(c, aA))
check("والنافذة تقول: كل الأرصدة صفر", dlg.table.rowCount() == 0
      and "0.00" in dlg.total.text(), dlg.total.text())

# ── 2) أكبر من كسر (تحذير) وفوق السقف (لا يُمسّ) ──
with db() as c:
    B = entities.add_entity(c, "عميل 5 جم", "customer", username="t")
    aB = entities.get_entity(c, B)["account_id"]
    put(c, aB, gold=kv.store(5.0), cash=-250.0)
    Cx = entities.add_entity(c, "عميل رصيد حقيقي", "customer", username="t")
    aC = entities.get_entity(c, Cx)["account_id"]
    put(c, aC, gold=kv.store(40.0), cash=5000.0)
ASKED.clear()
dlg = zf.ZeroFractionsDialog(None, {"username": "t"}, [aB, aC], "اثنان")
dlg.zero("gold")
with db(readonly=True) as c:
    gb, cb = account_balance(c, aB)
    gc_, cc_ = account_balance(c, aC)
check("5 جم: يُصفَّر بعد تحذيرٍ صريح «أكبر من كسر»",
      gb == 0.0 and cb == -250.0 and ASKED and "أكبر من كسر" in ASKED[-1],
      (gb, cb, ASKED[-1:]))
check("40 جم (فوق السقف 10): لا يُمسّ — ويُذكر في التأكيد",
      round(kv.g(gc_), 2) == 40.0 and cc_ == 5000.0 and "فوق السقف" in ASKED[-1],
      (gc_, cc_))
dlg.zero("cash")
with db(readonly=True) as c:
    check("النقد −250: يُصفَّر — و5000 ريال لا تُمسّ",
          account_balance(c, aB) == (0.0, 0.0)
          and account_balance(c, aC)[1] == 5000.0,
          (account_balance(c, aB), account_balance(c, aC)))
with db() as c:
    r = fr.zero_balances(c, [aC], "t", gold=True, cash=True,
                         max_gold=kv.store(10.005), max_cash=1000)
    check("النموذج نفسه: ما فوق السقف يُعاد «متروكاً» بلا قيد",
          r["done"] == [] and {d for _a, d, _v in r["skipped"]} ==
          {"gold", "cash"}, r)
    try:
        fr.zero_balances(c, [aC], "t")
        ok = False
    except ValueError:
        ok = True
    check("وبلا اختيار ذهبٍ أو نقد: يرفض", ok)
    rid = fr.rounding_account(c)
    check("وحساب «فروقات التقريب» نفسه لا يُصفَّر أبداً",
          fr.postable_ids(c, [rid, aB]) == [aB], fr.postable_ids(c, [rid, aB]))

# ── 3) الشريك: الجاري ورأس المال في سطرٍ واحد ──
with db() as c:
    P = entities.add_entity(c, "شريك كسور", "partner", username="t",
                            share_percent=10)
    pe = entities.get_entity(c, P)
    put(c, pe["account_id"], gold=-0.006, cash=-0.01)
    put(c, pe["capital_account_id"], gold=-0.012, cash=-0.03)
    _s, rows = entities.subledger_summary(c, "partner")
    row = next(d for d in rows if d["name"] == "شريك كسور")
check("سطر الشريك يحمل حساباته كلها (الجاري ورأس المال)",
      set(row.get("account_ids") or []) == {pe["account_id"],
                                            pe["capital_account_id"]}, row)
check("والسطر يجمع كسور الحسابين (−0.018 ذهب · −0.04 نقد)",
      round(row["gold"] + row["cap_gold"], 3) == -0.018
      and round(row["cash"] + row["cap_cash"], 2) == -0.04, row)
dlg = zf.ZeroFractionsDialog(None, {"username": "t"}, row["account_ids"], "ش")
dlg.zero("gold")
dlg.zero("cash")
with db(readonly=True) as c:
    b1 = account_balance(c, pe["account_id"])
    b2 = account_balance(c, pe["capital_account_id"])
check("التصفير: الحسابان كلاهما 0.00 (كان الأول وحده)",
      b1 == (0.0, 0.0) and b2 == (0.0, 0.0), (b1, b2))

# ── 4) الموظف: السلف والمستحقات في سطرٍ واحد ──
with db() as c:
    E = entities.add_entity(c, "موظف كسور", "employee", username="t",
                            basic_salary=3000)
    _s, rows = entities.subledger_summary(c, "employee")
    erow = next(d for d in rows if d["name"] == "موظف كسور")
    ids = erow.get("account_ids") or []
    for i, aid in enumerate(ids):
        put(c, aid, cash=0.02 * (i + 1))
    _s, rows = entities.subledger_summary(c, "employee")
    erow = next(d for d in rows if d["name"] == "موظف كسور")
ee = entities.get_entity(c, E)
check("سطر الموظف يحمل حساباته (السلف والمستحقات)",
      {ee["account_id"], ee["capital_account_id"]} <= set(
          erow.get("account_ids") or []), erow)
with db() as c:
    fr.zero_balances(c, erow["account_ids"], "t", cash=True)
    check("وتصفير نقده: كل حساباته 0.00",
          all(account_balance(c, a)[1] == 0.0 for a in erow["account_ids"]),
          [account_balance(c, a) for a in erow["account_ids"]])

# ── 5) شركةٌ بفروعها: الفرع يُوسَّع إلى حساباته ──
with db() as c:
    par = c.execute("SELECT parent_id FROM accounts WHERE code='1600'"
                    ).fetchone()[0]
    CO = coa.add_sub_account(c, par, "شركة الكسور", "t")
    CO = CO if isinstance(CO, int) else CO["id"]
    c.execute("UPDATE accounts SET is_postable=0 WHERE id=?", (CO,))
    br = []
    for nm, gv, cv in (("فرع الكسر أ", 0.004, 0.06), ("فرع الكسر ب", -0.009,
                                                      0.5)):
        x = coa.add_sub_account(c, CO, nm, "t")
        x = x if isinstance(x, int) else x["id"]
        put(c, x, gold=gv, cash=cv)
        br.append(x)
    check("المجموعة تُوسَّع إلى حسابات الحركة تحتها",
          sorted(fr.postable_ids(c, [CO])) == sorted(br),
          (fr.postable_ids(c, [CO]), br))
    fr.zero_balances(c, [CO], "t", gold=True, cash=True)
    check("وتصفيرها: كل فرعٍ 0.00 تماماً",
          all(account_balance(c, x) == (0.0, 0.0) for x in br),
          [account_balance(c, x) for x in br])

# ── 6) الميزان والفحوص ──
with db() as c:
    put(c, aB, gold=0.003)          # كسرٌ باقٍ يراه فحص الصحة
    check("الميزان متزنٌ بالمنزلة الأخيرة بعد كل التصفير", exact(c) == (0, 0),
          exact(c))
    check("فحص الصحة «ميزان المراجعة»: سليم", health.check_trial_balance(c) == [],
          health.check_trial_balance(c))
    check("«دليل الحسابات»: لا رقم مكرّر ولا أبٌ مفقود",
          health.check_chart(c) == [], health.check_chart(c))
    check("«قيود تصفير الكسور» كلها على «فروقات التقريب»",
          health.check_rounding_entries(c) == [],
          health.check_rounding_entries(c))
    res = health.check_fraction_residues(c)
    check("«كسورٌ باقية في الأرصدة» يرى الكسر الباقي",
          any("عميل 5 جم" in str(x) for x in res), res)
    fr.zero_balances(c, [aB], "t", gold=True)
    check("وبعد تصفيره يختفي من التقرير",
          not any("عميل 5 جم" in str(x) for x in health.check_fraction_residues(c)))
    n = c.execute("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0 AND"
                  " source_table='rounding'").fetchone()[0]
    check("كل تصفيرٍ قيدٌ ظاهر (لا تعديل صامت)", n >= 8, n)
with db(readonly=True) as c:
    h = health.full_health(c)
check("تقرير الصحة الكامل فيه الفحوص الجديدة",
      all(k in h for k in ("trial_balance", "chart", "group_postings",
                           "rounding", "fractions")), sorted(h))

# ── 7) كشف الحساب: الزر يفتح النافذة بحساب الكشف ──
from PyQt5 import QtCore  # noqa: E402
from ui import general_ledger_screen as _gl  # noqa: E402
_gl.err = lambda *a, **k: ERRS.append(str(a[1:]))
got = []
zf_open = zf.open_dialog
zf.open_dialog = lambda p, u, ids, title="": (got.append((ids, title)), True)[1]
gl = _gl.GeneralLedgerScreen({"username": "t", "role": "accountant"})
gl.refresh()
with db(readonly=True) as c:
    code_a = c.execute("SELECT code FROM accounts WHERE id=?",
                       (aA,)).fetchone()[0]
gl.account.setCurrentIndex(gl.account.findData(code_a))
gl.d_to.setDate(QtCore.QDate.currentDate().addDays(-3))
gl.zero_fractions()
check("كشف الحساب: «⚖ تصفير الكسور» يفتح نافذة الحساب نفسه",
      got and got[-1][0] == [aA] and code_a in got[-1][1], got)
check("وبعد التصفير يمتد الكشف إلى اليوم (فيُرى قيد التصفير)",
      gl.d_to.date() == QtCore.QDate.currentDate())
zf.open_dialog = zf_open

# ── 8) الأرصدة المساعدة: «عدد الجهات» = أسطر الجدول ──
from ui.subledger_screen import SubLedgerScreen  # noqa: E402
import ui.subledger_screen as _sls  # noqa: E402
_sls.err = lambda *a, **k: ERRS.append(str(a[1:]))
scr = SubLedgerScreen({"username": "t", "role": "admin"})
scr.category.setCurrentIndex(scr.category.findData("customer"))
scr.hide_zero.setChecked(False)
scr.refresh()


def card(c):
    return c.value_lbl.text(), c.sub_lbl.text()


n_all = scr.table.rowCount()
check("«عدد الجهات» = أسطر الجدول (الكل)",
      card(scr.c_count)[0] == str(n_all) and n_all >= 3, (card(scr.c_count),
                                                         n_all))
scr.hide_zero.setChecked(True)
n_nz = scr.table.rowCount()
check("ومع «إخفاء الصفرية»: العدد = الظاهر «من أصل» الكل",
      card(scr.c_count)[0] == str(n_nz) and n_nz < n_all
      and f"من أصل {n_all}" in card(scr.c_count)[1],
      (card(scr.c_count), n_nz, n_all))
with db(readonly=True) as c:
    tot = round(sum(account_balance(c, d["account_id"])[1]
                    for d in scr._visible_rows()), 2)
check("والإجمالي النقدي = مجموع الظاهر",
      card(scr.c_cash)[0].replace(",", "") == f"{tot:.2f}"
      and "الظاهر" in card(scr.c_cash)[1], (card(scr.c_cash), tot))
scr.search.setText("رصيد حقيقي")
scr.render()
check("ومع البحث: العدد 1 والإجمالي رصيده وحده",
      scr.table.rowCount() == 1 and card(scr.c_count)[0] == "1"
      and card(scr.c_cash)[0].replace(",", "") == "5000.00",
      (scr.table.rowCount(), card(scr.c_count), card(scr.c_cash)))
got = []
zf.open_dialog = lambda p, u, ids, title="": (got.append((ids, title)), False)[1]
scr.zero_fractions()
check("و«تصفير الكسور» فيها يأخذ الظاهر وحده", got and got[-1][0] == [aC], got)
scr.search.setText("")
scr.hide_zero.setChecked(False)
scr.render()
check("ومسح البحث يعيد العدد كاملاً", card(scr.c_count)[0] == str(n_all)
      and "من أصل" not in card(scr.c_count)[1], card(scr.c_count))
scr.category.setCurrentIndex(scr.category.findData("partner"))
scr.refresh()
pr = next(d for d in scr._visible_rows() if d["name"] == "شريك كسور")
scr.table.selectRow(scr._visible_rows().index(pr))
scr.zero_fractions()
check("وسطر الشريك المحدّد: يُرسل حساباته كلها",
      set(got[-1][0]) == {pe["account_id"], pe["capital_account_id"]}, got[-1])
zf.open_dialog = zf_open
check("بلا رسائل خطأ", not ERRS, ERRS)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
