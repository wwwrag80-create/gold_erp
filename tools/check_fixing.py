"""شاشة التسكير بقسمين (5.12.38) — الأثر المحاسبي والتعديل والواجهة والطباعة.

    python3 tools/check_fixing.py

مثال المدير نفسه: عاملٌ عليه 10 جرام ذهب وله 1000 ريال أجور.
* **تسكير نقداً** 4 جرام × 250 ← أجوره صفر، وذهبه 10 كما هو.
* **تسكير ذهب** 4 جرام ← ذهبه 6، وأجوره كما هي (بسعرٍ للعلم أو بلا سعر).
* الوزن بعياره (18/21/22/24) ← المكافئ بعيار 18 في القيد.
* **التعديل** (كان لا يعمل: الشاشة تقرأ عموداً غير موجود) يحفظ برقم العملية
  نفسه، ولا يبقى أثرٌ للقديم.
* العملية القديمة «ذهب ونقد معاً» تُفتح وتُعدَّل كما رُحِّلت.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="fixing_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["GOLD_ERP_DATA_DIR"] = str(T)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import config  # noqa: E402

config.DB_PATH = T / "data" / "gold_erp.db"
config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
from database.database import (create_tables, db, migrate_schema,  # noqa: E402
                               run_migrations_files)
from database.seed import seed_initial_data  # noqa: E402

create_tables()
migrate_schema()
run_migrations_files()
seed_initial_data()

from models import entities, fixing  # noqa: E402
from services import karat_view as kv  # noqa: E402

kv.reset_cache()


def bal(eid):
    with db() as conn:
        g, c = entities.balances(conn, eid)
    return round(g, 3), round(c, 2)


def balanced(conn, entry_id):
    r = conn.execute("SELECT ROUND(SUM(gold_debit-gold_credit),3) g,"
                     " ROUND(SUM(cash_debit-cash_credit),2) c"
                     " FROM journal_lines WHERE entry_id=?",
                     (entry_id,)).fetchone()
    return abs(r["g"] or 0) < 1e-6 and abs(r["c"] or 0) < 1e-6


with db() as conn:
    W = entities.add_entity(conn, "عامل الفحص", "worker", username="t",
                            basic_salary=3000.0)
    from models.accounts import acc_id
    from services.accounting_engine import post_entry
    wacc = entities.get_entity(conn, W)["account_id"]
    post_entry(conn, "2026-11-30", "رصيد الفحص: ذهب على العامل وأجور له", [
        {"account_id": wacc, "gold_debit": 10.0},
        {"account_id": acc_id(conn, "6100"), "gold_credit": 10.0},
        {"account_id": acc_id(conn, "6100"), "cash_debit": 1000.0},
        {"account_id": wacc, "cash_credit": 1000.0}],
        source_table="manual", username="t")
    C = entities.add_entity(conn, "عميل الفحص", "customer", username="t",
                            open_gold=20.0, open_cash=5000.0)
g0, c0 = bal(W)
print(f"العامل: ذهب {g0} · نقد {c0}")
check("البداية: على العامل 10 جم وله 1000 ريال أجور", g0 == 10.0
      and c0 == -1000.0, (g0, c0))

print("── 1) تسكير نقداً (مثال المدير)")
with db() as conn:
    r1 = fixing.create_fixing(conn, W, 4.0, 250.0, "2026-12-01", "t",
                              kind="cash", karat=18, orig_weight=4.0)
    ok1 = balanced(conn, r1["entry_id"])
g1, c1 = bal(W)
check("4 جم × 250: أجوره صفر، وذهبه 10 كما هو", (g1, c1) == (10.0, 0.0)
      and r1["amount"] == 1000.0 and r1["kind"] == "cash", (g1, c1, r1))
check("القيد متوازن (ذهباً ونقداً)", ok1)
try:
    with db() as conn:
        fixing.create_fixing(conn, W, 4.0, 0, "2026-12-01", "t", kind="cash")
    e = ""
except ValueError as ex:
    e = str(ex)
check("تسكير نقداً بلا سعر: يُرفض", "سعر" in e, e)

print("── 2) تسكير ذهب")
with db() as conn:
    r2 = fixing.create_fixing(conn, W, 4.0, 0, "2026-12-02", "t",
                              kind="gold", karat=18, orig_weight=4.0)
g2, c2 = bal(W)
check("4 جم بلا سعر: ذهبه 6، ونقده كما هو", (g2, c2) == (6.0, 0.0),
      (g2, c2))
with db() as conn:
    r3 = fixing.create_fixing(conn, W, 2.0, 250.0, "2026-12-02", "t",
                              kind="gold", karat=18, orig_weight=2.0)
g3, c3 = bal(W)
check("بسعرٍ مفعَّل (للعلم): ذهبه 4، ونقده كما هو، والقيمة محفوظة",
      (g3, c3) == (4.0, 0.0) and r3["amount"] == 500.0, (g3, c3, r3))

print("── 3) الوزن بعياره ← المكافئ")
with db() as conn:
    eq21 = round(7.0 * 21 / 18, 3)
    r4 = fixing.create_fixing(conn, C, eq21, 300.0 * 18 / 21, "2026-12-03",
                              "t", kind="cash", karat=21, orig_weight=7.0)
    row4 = dict(conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                             (r4["id"],)).fetchone())
gc, cc = bal(C)
check("7 جم عيار 21 بسعر 300 لجرام 21: يُخصم 2100 ريال بالضبط",
      r4["amount"] == 2100.0 and cc == round(5000 + 2100, 2)
      and gc == 20.0, (r4, gc, cc))
check("يُحفظ الوزن كما أُدخل وعياره والنوع", row4["orig_weight"] == 7.0
      and row4["karat"] == 21 and row4["kind"] == "cash"
      and abs(row4["weight"] - eq21) < 1e-6, row4)

print("── 4) التعديل برقم العملية نفسه")
with db() as conn:
    no2 = conn.execute("SELECT op_no FROM fixing_ops WHERE id=?",
                       (r2["id"],)).fetchone()["op_no"]
    r5 = fixing.edit_fixing(conn, r2["id"], "t", W, 5.0, 0, "2026-12-02",
                            kind="gold", karat=18, orig_weight=5.0)
    new = conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                       (r5["id"],)).fetchone()
    old = conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                       (r2["id"],)).fetchone()
    ok5 = balanced(conn, r5["entry_id"])
    live = conn.execute("SELECT COUNT(*) n FROM fixing_ops WHERE op_no=?"
                        " AND is_deleted=0", (no2,)).fetchone()["n"]
g5, c5 = bal(W)
check("الوزن 4 ← 5: ذهبه 3 (لا أثر للقديم)، ونقده كما هو",
      (g5, c5) == (3.0, 0.0), (g5, c5))
check(f"الرقم نفسه {no2} للعملية المعدَّلة، والقديمة ملغاة باسمٍ «محذوف»",
      new["op_no"] == no2 and old["is_deleted"] == 1 and live == 1
      and "محذوف" in (old["op_no"] or ""), (new["op_no"], old["op_no"]))
check("قيد التعديل متوازن", ok5)
with db() as conn:
    r6 = fixing.edit_fixing(conn, r5["id"], "t", W, 5.0, 200.0, "2026-12-02",
                            kind="cash", karat=18, orig_weight=5.0)
g6, c6 = bal(W)
check("تعديلٌ إلى «نقداً»: يعود الذهب 8 ويُخصم 1000", (g6, c6) == (8.0, 1000.0)
      and r6["op_no"] == no2, (g6, c6, r6["op_no"]))

print("── 5) العملية القديمة «ذهب ونقد معاً»")
with db() as conn:
    r7 = fixing.create_fixing(conn, C, 3.0, 200.0, "2026-11-01", "t")
    conn.execute("UPDATE fixing_ops SET kind=NULL, karat=NULL,"
                 " orig_weight=NULL WHERE id=?", (r7["id"],))
    legacy = dict(conn.execute("SELECT * FROM fixing_ops WHERE id=?",
                               (r7["id"],)).fetchone())
check("بلا نوع (قبل 5.12.38) وبمبلغ: «both»", fixing.kind_of(legacy) == "both"
      and r7["kind"] == "both")
check("وبلا مبلغ: «gold»", fixing.kind_of(dict(legacy, amount=0)) == "gold")

print("── 6) الشاشة")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.fixing_screen as fs  # noqa: E402

MSG = []
fs.confirm_post = lambda *a, **k: True
POST = []
fs.posted = lambda w, m, *a, **k: (MSG.append(("info", m)),
                                   POST.append((a, k)))[0]
fs.err = lambda *a, **k: MSG.append(("err", str(a[1])))
scr = fs.FixingScreen({"username": "t"})
scr.refresh()
check("قسمان بزرّين: «تسكير ذهب» و«تسكير نقداً»",
      "تسكير ذهب" in scr.gold.box.title() and "تسكير نقداً"
      in scr.cash.box.title() and scr.gold.btn is not scr.cash.btn)
check("في كل قسم: الوزن والعيار والوزن المكافئ",
      scr.gold.karat.count() == 4 and scr.cash.karat.count() == 4
      and scr.gold.equiv is not None)
scr.customer.setCurrentIndex(scr.customer.findData(W))
scr.cash.weight.setValue(4.0)
scr.cash.karat.setCurrentIndex(scr.cash.karat.findData(21))
scr.cash.price.setValue(300.0)          # لجرام عيار المصنع (18 هنا)
check("المكافئ يُحسب من العيار: 4 جم عيار 21 = 4.67 بعيار 18 × 300 = 1,400.00",
      "4.67" in scr.cash.equiv.text() and "1,400.00" in scr.cash.amount.text(),
      (scr.cash.equiv.text(), scr.cash.amount.text()))
gb, cb = bal(W)
MSG.clear()
res = scr.save("cash")
ga, ca = bal(W)
check("زرّ «تنفيذ تسكير النقد»: يُخصم 1400 بالضبط والذهب كما هو",
      res and ga == gb and round(ca - cb, 2) == 1400.0 and MSG[-1][0] == "info",
      (gb, cb, ga, ca, MSG))
check("5.12.103: بعد الترحيل «معاينة وطباعة» على سند العملية نفسها",
      POST and POST[-1] == (("fixing_ops", res["id"]), {"editing": False}),
      POST[-1:])
check("السعر الاختياري في قسم الذهب مُعطَّل حتى يُفعَّل",
      not scr.gold.price.isEnabled())
scr.gold.weight.setValue(1.0)
MSG.clear()
scr.save("gold")
g7, c7 = bal(W)
check("زرّ «تنفيذ تسكير الذهب»: ينقص الذهب 1 والنقد كما هو",
      g7 == round(ga - 1.0, 3) and c7 == ca, (g7, c7))

# التعديل — كان يفشل («entity_id»)
MSG.clear()
ok = scr.load_document(r1["id"])
check("«تعديل» عملية نقداً: تُفتح في قسمها (كان يفشل بخطأ)",
      ok and scr.is_editing and scr.cash.weight.value() == 4.0
      and scr.cash.price.value() == 250.0 and scr.cash.box.isEnabled()
      and not scr.gold.box.isEnabled() and not MSG, MSG)
check("زرّ القسم: «حفظ تعديل … برقم العملية نفسه»",
      "حفظ تعديل" in scr.cash.btn.text())
with db() as conn:
    no1 = conn.execute("SELECT op_no FROM fixing_ops WHERE id=?",
                       (r1["id"],)).fetchone()["op_no"]
gb, cb = bal(W)
scr.cash.weight.setValue(2.0)
MSG.clear()
res8 = scr.save("cash")
ga, ca = bal(W)
check("حفظ التعديل: يُخصم 500 بدل 1000 (الفرق يعود 500)، والذهب كما هو",
      res8 and round(ca - cb, 2) == -500.0 and ga == gb
      and "تم حفظ التعديل" in MSG[-1][1], (cb, ca, MSG))
check("والتعديل كسائر الشاشات: رسالةٌ بلا سؤال الطباعة",
      POST[-1] == (("fixing_ops", res8["id"]), {"editing": True}), POST[-1:])
check("برقمها نفسه", res8 and res8["op_no"] == no1, (res8, no1))
check("بعد الحفظ تخرج الشاشة من وضع التعديل", not scr.is_editing
      and scr.gold.box.isEnabled())
ok = scr.load_document(r3["id"])
check("«تعديل» تسكير ذهب بسعرٍ للعلم: علامة السعر مفعَّلة والوزن 2",
      ok and scr.gold.use_price.isChecked() and scr.gold.weight.value() == 2.0
      and not scr.cash.box.isEnabled())
scr.cancel_edit()
check("إلغاء التعديل يعيد القسمين", not scr.is_editing
      and scr.cash.box.isEnabled() and scr.gold.weight.value() == 0)
ok = scr.load_document(r7["id"])
check("العملية القديمة (ذهب ونقد): في قسم الذهب مع «خصم القيمة نقداً» مفعَّلة",
      ok and scr.gold.legacy and scr.gold.legacy_both.isChecked() and scr.gold.kind_to_post() == "both"
      and abs(scr.gold.weight.value() - kv.g(3.0)) < 0.01, scr.gold.weight.value())
gb, cb = bal(C)
scr.gold.weight.setValue(kv.g(2.0))
res9 = scr.save("gold")
ga, ca = bal(C)
check("تُحفظ كما رُحِّلت (ذهب ونقد): 3←2 جم يعيد 1 جم و200 ريال",
      res9 and res9["kind"] == "both" and round(ga - gb, 3) == 1.0
      and round(ca - cb, 2) == -200.0, (gb, cb, ga, ca, res9))

print("── 7) الطباعة")
from services import print_manager as pm  # noqa: E402

with db() as conn:
    h_cash = pm._tpl_fixing(conn, r4["id"])
    h_gold = pm._tpl_fixing(conn, r2["id"])
    h_leg = pm._tpl_fixing(conn, res9["id"])
check("سند تسكير نقداً: النوع والعيار 21 والوزن 7 والتفقيط",
      "تسكير نقداً" in h_cash and ">21<" in h_cash and "7.00" in h_cash
      and "فقط" in h_cash)
check("سند تسكير ذهب (ملغى بالتعديل لا يُعرض خطأ) يُطبع بنوعه",
      "تسكير ذهب" in h_gold and "ينقص رصيد الذهب" in h_gold)
check("العملية القديمة تُطبع «تسكير بسعر»", "تسكير بسعر" in h_leg)

print("── 8) مشتريات · مبيعات تسكير ذهب (5.12.58) — مثال أحمد بالضبط")


def lines_of(entry_id):
    with db() as conn:
        return conn.execute(
            "SELECT a.code, l.gold_debit gd, l.gold_credit gc,"
            " l.cash_debit cd, l.cash_credit cc, l.line_desc ld"
            " FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
            " WHERE l.entry_id=? ORDER BY l.id", (entry_id,)).fetchall()


def touches_pnl(entry_id):
    """هل مسّ القيدُ حساب إيرادٍ أو مصروف (4xxx · 5xxx)؟"""
    return any(str(r["code"])[:1] in ("4", "5") for r in lines_of(entry_id))


with db() as conn:
    AH = entities.add_entity(conn, "التاجر أحمد", "supplier", username="t",
                             vat_number="300000000000003")
g0, c0 = bal(AH)
with db() as conn:
    rb = fixing.create_fixing(conn, AH, 100.0, 300.0, "2026-12-01", "t",
                              "تسكير شراء", kind="buy", karat=18,
                              orig_weight=100.0, wage_rate=2.0)
g1, c1 = bal(AH)
check("مشتريات التسكير: قيمة الذهب 30,000 والأجور 200 (الإجمالي 30,200)",
      rb["value"] == 30000.0 and rb["wages"] == 200.0
      and rb["total"] == 30200.0, rb)
check("على أحمد: الذهب مدين +100 جم — وله قيمة الذهب والأجور (دائن −30,200)",
      round(g1 - g0, 3) == 100.0 and round(c1 - c0, 2) == -30200.0,
      (g1 - g0, c1 - c0))
with db() as conn:
    ok_bal = balanced(conn, rb["entry_id"])
lb = lines_of(rb["entry_id"])
party = [r for r in lb if r["code"] != "6100"]
check("القيد متوازن في الميزانين — والمقابل «مركز التسكير» 6100 وحده",
      ok_bal and all(r["code"] in ("6100",) or r in party for r in lb)
      and {r["code"] for r in lb if r not in party} == {"6100"})
check("ثلاثة أسطر على الجهة كلٌّ ببيانه: الذهب · قيمة الذهب · الأجور",
      len(party) == 3 and party[0]["gd"] == 100.0
      and "ذهب" in party[0]["ld"] and party[1]["cc"] == 30000.0
      and "قيمة الذهب" in party[1]["ld"] and party[2]["cc"] == 200.0
      and "الأجور" in party[2]["ld"], [dict(r) for r in party])
check("لا ربح ولا إيراد تلقائياً: لا حساب إيرادٍ أو مصروف في القيد",
      not touches_pnl(rb["entry_id"]))
with db() as conn:
    rs = fixing.create_fixing(conn, AH, 100.0, 300.0, "2026-12-02", "t",
                              kind="sell", karat=18, orig_weight=100.0,
                              wage_rate=2.0)
g2, c2 = bal(AH)
check("مبيعات التسكير عكسها تماماً: الذهب دائن −100 وقيمته والأجور مدين"
      " +30,200", round(g2 - g1, 3) == -100.0 and round(c2 - c1, 2) == 30200.0
      and not touches_pnl(rs["entry_id"]), (g2 - g1, c2 - c1))
ls = [r for r in lines_of(rs["entry_id"]) if r["code"] != "6100"]
check("وأسطرها على الجهة: ذهب دائن · قيمة مدين · أجور مدين",
      ls[0]["gc"] == 100.0 and ls[1]["cd"] == 30000.0
      and ls[2]["cd"] == 200.0)
for wr, label in ((None, "فارغة"), (0, "صفراً")):
    with db() as conn:
        rn = fixing.create_fixing(conn, AH, 100.0, 300.0, "2026-12-03", "t",
                                  kind="buy", karat=18, orig_weight=100.0,
                                  wage_rate=wr)
    ln = [r for r in lines_of(rn["entry_id"]) if r["code"] != "6100"]
    check(f"الأجور {label}: تُحفظ وتُرحَّل بالذهب وقيمته وحدهما",
          rn["wages"] == 0.0 and len(ln) == 2 and ln[0]["gd"] == 100.0
          and ln[1]["cc"] == 30000.0, [dict(r) for r in ln])
# 5.12.67: بلا سعرٍ ولا أجور — ذهبٌ فقط
with db() as conn:
    r0 = fixing.create_fixing(conn, AH, 100.0, 0, "2026-12-03", "t",
                              kind="sell", karat=18, orig_weight=100.0)
l0 = [r for r in lines_of(r0["entry_id"]) if r["code"] != "6100"]
check("وبلا سعرٍ ولا أجور: ذهبٌ فقط (سطرٌ واحد على الجهة)",
      r0["amount"] == 0.0 and len(l0) == 1 and l0[0]["gc"] == 100.0,
      [dict(r) for r in l0])
with db() as conn:
    r21 = fixing.create_fixing(conn, AH, round(7 * 21 / 18, 3), 300.0,
                               "2026-12-04", "t", kind="sell", karat=21,
                               orig_weight=7.0, wage_rate=10.0)
check("عيار 21: 7 جم = 8.167 مكافئ — القيمة 2,450 والأجور 81.67 من الوزن"
      " كما أُدخل", r21["value"] == 2450.0 and r21["wages"] == 81.67
      and r21["weight"] == 8.167, r21)

print("── 9) الشاشة الجديدة")
MSG.clear()
scr2 = fs.FixingScreen({"username": "t"})
scr2.refresh()
check("قسمان رئيسيان: «مشتريات تسكير ذهب» و«مبيعات تسكير ذهب»",
      "مشتريات تسكير ذهب" in scr2.buy.box.title()
      and "مبيعات تسكير ذهب" in scr2.sell.box.title()
      and not scr2.buy.box.isHidden() and not scr2.sell.box.isHidden())
_tabs = [scr2.sections.tabText(i) for i in range(scr2.sections.count())]
_sub = [scr2.buy_tabs.tabText(i) for i in range(scr2.buy_tabs.count())]
check("5.12.71: قسمان في تبويبين — «مبيعات تسكير» ثم «مشتريات تسكير»",
      len(_tabs) == 2 and "مبيعات تسكير" in _tabs[0]
      and "مشتريات تسكير" in _tabs[1], _tabs)
check("وفي المشتريات: مشتريات تسكير ذهب · تسكير ذهب · تسكير نقد",
      _sub == ["مشتريات تسكير ذهب", "تسكير ذهب", "تسكير نقد"], _sub)
check("لوحةٌ واحدة ظاهرة في كل مرة (الشاشة قصيرة مرتّبة)",
      scr2.sell.box.isVisibleTo(scr2.sections.widget(0))
      and scr2.sections.currentIndex() == 0)
scr2.show_section("cash")
check("وكل لوحةٍ في تبويبها (تسكير نقد ← المشتريات/الثالث)",
      scr2.sections.currentIndex() == 1 and scr2.buy_tabs.currentIndex() == 2)
scr2.show_section("sell")
scr2.customer.setCurrentIndex(scr2.customer.findData(AH))
scr2.buy.weight.setValue(100.0)
scr2.buy.price.setValue(300.0)
scr2.buy.wage.setValue(2.0)
check("الحساب التلقائي: قيمة الذهب 30,000 · الأجور 200 · الإجمالي 30,200",
      "30,000.00" in scr2.buy.value_lbl.text()
      and "200.00" in scr2.buy.wages_lbl.text()
      and "30,200.00" in scr2.buy.total_lbl.text())
check("وأثرها على الجهة يُعرض قبل التنفيذ (ذهب مدين · قيمة وأجور دائن)",
      "مدين" in scr2.buy.effect.text() and "قيمة الذهب" in
      scr2.buy.effect.text() and "الأجور" in scr2.buy.effect.text())
gb0, cb0 = bal(AH)
r_ui = scr2.save("buy")
gb1, cb1 = bal(AH)
check("«تنفيذ مشتريات التسكير» يرحّل كما في المثال",
      r_ui and r_ui["kind"] == "buy" and round(gb1 - gb0, 3) == 100.0
      and round(cb1 - cb0, 2) == -30200.0 and not [m for m in MSG
                                                    if m[0] == "err"], MSG)
scr2.sell.weight.setValue(50.0)
scr2.sell.price.setValue(300.0)
scr2.sell.wage.setValue(0)
r_ui2 = scr2.save("sell")
gb2, cb2 = bal(AH)
check("مبيعات التسكير بلا أجور من الشاشة: تُحفظ (−50 جم · +15,000 ريال)",
      r_ui2 and r_ui2["wages"] == 0.0 and round(gb2 - gb1, 3) == -50.0
      and round(cb2 - cb1, 2) == 15000.0, (r_ui2, MSG))
ok = scr2.load_document(r_ui["id"])
check("تعديل مشتريات التسكير يفتحها في قسمها (تبويبها) بسعرها وأجرها",
      ok and scr2.is_editing and scr2.sections.currentIndex() == 1
      and scr2.buy_tabs.currentIndex() == 0
      and scr2.buy.weight.value() == 100.0
      and scr2.buy.price.value() == 300.0 and scr2.buy.wage.value() == 2.0
      and not scr2.sell.box.isEnabled())
scr2.buy.wage.setValue(3.0)
r_ed = scr2.save("buy")
check("ويُحفظ برقمه نفسه بالأجور الجديدة (300)",
      r_ed and r_ed["op_no"] == r_ui["op_no"] and r_ed["wages"] == 300.0,
      r_ed)
ok = scr2.load_document(r3["id"])
check("و«تسكير ذهب» السابقة تفتح تبويبها (المشتريات/تسكير ذهب) وتُعدَّل",
      ok and scr2.sections.currentIndex() == 1
      and scr2.buy_tabs.currentIndex() == 1
      and scr2.gold.box.isEnabled() and not scr2.buy.box.isEnabled())
scr2.cancel_edit()
with db() as conn:
    h_buy = pm._tpl_fixing(conn, r_ed["id"])
    h_sell = pm._tpl_fixing(conn, r_ui2["id"])
check("سند «مشتريات تسكير» (5.12.66): بسيط — الجهة والوزن والسعر وقيمة"
      " الذهب والأجور والإجمالي",
      ">مشتريات تسكير<" in h_buy.replace("\n", "").replace("  ", "")
      or "مشتريات تسكير" in h_buy)
check("وأرقامه: 30,000 قيمة · 300 أجور · 30,300 إجمالي · والجهة",
      "30,000.00" in h_buy and "300.00" in h_buy and "30,300.00" in h_buy
      and "قيمة الذهب" in h_buy and "الإجمالي" in h_buy
      and "أحمد" in h_buy, h_buy[-1500:])
check("بلا تفاصيل زائدة: لا جدول أثرٍ (مدين/دائن) ولا تفقيط ولا أرصدة بعده",
      "دائن" not in h_buy and "مدين" not in h_buy and "فقط:" not in h_buy
      and "على حساب الجهة" not in h_buy and "مشتريات تسكير ذهب" not in h_buy)
with db() as conn:
    _n = fixing.create_fixing(conn, AH, 1.0, 250.0, "2026-12-05", "t",
                              "بيان النقد هنا", kind="cash", karat=18,
                              orig_weight=1.0)
    h_note = pm._tpl_fixing(conn, _n["id"])
check("5.12.103: «البيان» يُطبع في تسكير الذهب والنقد أيضاً",
      "بيان النقد هنا" in h_note and "البيان" in h_note)
check("و«مشتريات» و«مبيعات» من الشاشة: معاينة سند كلٍّ منهما",
      [p[0] for p in POST if p[0][1] in (r_ui["id"], r_ui2["id"])]
      == [("fixing_ops", r_ui["id"]), ("fixing_ops", r_ui2["id"])], POST)
check("وسند «مبيعات تسكير» بلا أجور: لا سطر أجور",
      "مبيعات تسكير" in h_sell and "الأجور" not in h_sell
      and "15,000.00" in h_sell)
with db() as conn:
    from models import journal as _jr
    _rows = _jr.statement(conn, entities.get_entity(conn, AH)["account_id"])
_ops = {r["op"] for r in _rows}
check("الكشف: نوع العملية «مشتريات تسكير» و«مبيعات تسكير» بحسب لوحتها",
      {"مشتريات تسكير", "مبيعات تسكير"} <= _ops, _ops)
check("ومرشّح «تسكير» يلتقطهما، و«مشتريات»/«مبيعات» لا يلتقطانهما",
      _jr.op_matches("تسكير", "مشتريات تسكير")
      and _jr.op_matches("مبيعات تسكير", "مبيعات تسكير")
      and not _jr.op_matches("مشتريات", "مشتريات تسكير")
      and not _jr.op_matches("مبيعات", "مبيعات تسكير")
      and not _jr.op_matches("مشتريات تسكير", "مبيعات تسكير")
      and _jr.op_matches("مبيعات", "مبيعات ضريبية"))
from models import movement as _mv  # noqa: E402
with db() as conn:
    _br = _mv.analyze(conn, entities.get_entity(conn, AH)["account_id"],
                      "2026-01-01", "2026-12-31")
_labels = {b["label"] for b in _br["buckets"]}
check("وجسر الحركة يجمعهما بنداً واحداً «تسكير» (لا «أخرى»)",
      "تسكير" in _labels and "مشتريات تسكير" not in _labels, _labels)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
