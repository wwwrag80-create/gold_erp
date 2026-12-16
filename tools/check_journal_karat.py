"""عيار الذهب في القيد اليومي (5.12.59).

    python3 tools/check_journal_karat.py

مثال المدير: قيد من محمد إلى سالم 100 جرام **عيار 24**.
* يُكتب الوزن بعياره (100) ويدخل الحسابات بمكافئ عيار المصنع
  (100 × 24 ÷ 18 = 133.333 بمصنعٍ على 18).
* يُحفظ العيار مع القيد: يُطبع ويُفتح للتعديل بعياره كما أُدخل.
* فرق التقريب بين سطرٍ و سطرين (100 مقابل 50 + 50) لا يُخلّ الميزان.
* القالب: البيان في المربع، وأعمدة العيار المُدخل ومكافئه، ولوحة
  الإجماليات، و«الرصيد بعد القيد» للحسابين.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="jkarat_"))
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

from models import entities, journal  # noqa: E402
from services import karat_view as kv  # noqa: E402
from services import print_manager as pm  # noqa: E402

kv.reset_cache()


def bal(eid):
    with db() as conn:
        g, c = entities.balances(conn, eid)
    return round(g, 3), round(c, 2)


def gold_sums(entry_id):
    with db() as conn:
        r = conn.execute("SELECT ROUND(SUM(gold_debit),3) d,"
                         " ROUND(SUM(gold_credit),3) c FROM journal_lines"
                         " WHERE entry_id=?", (entry_id,)).fetchone()
    return r["d"], r["c"]


with db() as conn:
    M = entities.add_entity(conn, "محمد الفحص", "customer", username="t")
    S = entities.add_entity(conn, "سالم الفحص", "customer", username="t")
    N = entities.add_entity(conn, "ناصر الفحص", "customer", username="t")
    macc = entities.get_entity(conn, M)["account_id"]
    sacc = entities.get_entity(conn, S)["account_id"]
    nacc = entities.get_entity(conn, N)["account_id"]

print("── 1) النموذج: العيار يُحفظ مع القيد")
with db() as conn:
    e0 = journal.manual_entry(conn, "2026-12-01", "قيد بلا عيار", [
        {"account_id": macc, "gold_debit": 5.0},
        {"account_id": sacc, "gold_credit": 5.0}], "t")
    check("قيدٌ بلا عيار (رابط المدير مثلاً) يُرحَّل كما كان — بلا عيار محفوظ",
          journal.entry_karat(conn, e0) is None)
    journal.set_entry_karat(conn, e0, 22)
    check("حفظ العيار وقراءته", journal.entry_karat(conn, e0) == 22)
    journal.set_entry_karat(conn, e0, None)
    check("ومسحه يعيده لعيار المصنع", journal.entry_karat(conn, e0) is None)
    # قراءةٌ من قاعدة لا جدول فيها (سنة قديمة) لا تكسر شيئاً
    conn.execute("DROP TABLE entry_karats")
    check("قاعدة بلا الجدول: القراءة تعيد None بلا خطأ",
          journal.entry_karat(conn, e0) is None)

print("── 2) الشاشة: محمد ← سالم 100 جم عيار 24")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.journal_screen as js  # noqa: E402

MSG = []
js.confirm_post = lambda *a, **k: MSG.append(("confirm", a[1])) or True
js.posted = lambda *a, **k: MSG.append(("posted", a[1]))
js.err = lambda *a, **k: MSG.append(("err", str(a[1])))
js.info = lambda *a, **k: MSG.append(("info", a[1]))
js.drafts.load = lambda *a, **k: None
js.drafts.save = lambda *a, **k: None
js.drafts.clear = lambda *a, **k: None

scr = js.JournalScreen({"username": "t"})
scr.refresh()
check("خانة «عيار الذهب المُدخل» بالعيارات 18 · 21 · 22 · 24 وتبدأ بعيار المصنع",
      [scr.karat.itemData(i) for i in range(scr.karat.count())]
      == [18, 21, 22, 24] and scr.cur_karat() == kv.active() == 18)


def put(r, acc, gd=0.0, gc=0.0, cd=0.0, cc=0.0):
    while scr.lines.rowCount() <= r:
        scr.add_row()
    w = scr.lines.cellWidget(r, 0)
    w.setCurrentIndex(w.findData(acc))
    for col, v in zip((1, 2, 3, 4), (gd, gc, cd, cc)):
        scr.lines.cellWidget(r, col).setValue(v)


scr._set_karat(24)
hdr = [scr.lines.horizontalHeaderItem(i).text() for i in range(5)]
check("العناوين تتبع العيار المختار: «مدين ذهب 24» · «دائن ذهب 24»",
      hdr[1] == "مدين ذهب 24" and hdr[2] == "دائن ذهب 24", hdr)
check("وتلميحٌ يشرح التحويل لعيار المصنع",
      "عيار 18" in scr.karat_hint.text() and "24" in scr.karat_hint.text(),
      scr.karat_hint.text())
scr.desc.setText("تحويل ذهب عيار 24 من محمد إلى سالم")
put(0, sacc, gd=100.0)
put(1, macc, gc=100.0)
t = scr.totals.text()
check("الإجمالي بعيار القيد ومكافئه: «ذهب 24: 100.00 / 100.00 (= 133.33 …"
      " عيار 18)»", "ذهب 24: 100.00 / 100.00" in t and "133.33" in t
      and "متوازن ✔" in t, t)
gm0, gs0 = bal(M), bal(S)
MSG.clear()
scr.post()
ent = [m for m in MSG if m[0] == "posted"]
check("الترحيل بلا خطأ، والتأكيد يذكر الوزن بعياره ومكافئه",
      ent and not [m for m in MSG if m[0] == "err"]
      and any("100.00 جم عيار 24 = 133.33" in str(m[1]) for m in MSG
              if m[0] == "confirm"), MSG)
with db() as conn:
    E1 = conn.execute("SELECT MAX(id) FROM journal_entries"
                      " WHERE source_table='manual'").fetchone()[0]
    k1 = journal.entry_karat(conn, E1)
gm1, gs1 = bal(M), bal(S)
check("يدخل الحسابات بمكافئ عيار 18: سالم +133.333 · محمد −133.333",
      round(gs1[0] - gs0[0], 3) == 133.333
      and round(gm1[0] - gm0[0], 3) == -133.333, (gm0, gm1, gs0, gs1))
check("والعيار 24 محفوظ مع القيد", k1 == 24, k1)
check("بعد الترحيل يعود العيار لعيار المصنع (لا يرثه القيد التالي سهواً)",
      scr.cur_karat() == 18)

print("── 3) فرق التقريب لا يُخلّ الميزان")
scr._set_karat(24)
scr.desc.setText("قيد بثلاثة أسطر")
scr.lines.setRowCount(0)
put(0, nacc, gd=100.0)
put(1, macc, gc=50.0)
put(2, sacc, gc=50.0)
lines = scr.collect()
d = round(sum(x["gold_debit"] for x in lines), 3)
c = round(sum(x["gold_credit"] for x in lines), 3)
check("100 مقابل 50 + 50 بعيار 24: المكافئ متوازن تماماً (133.333 = 133.333)",
      d == c == 133.333, (d, c, lines))
MSG.clear()
scr.post()
with db() as conn:
    E2 = conn.execute("SELECT MAX(id) FROM journal_entries"
                      " WHERE source_table='manual'").fetchone()[0]
check("ويُرحَّل وميزانه في الدفتر صفرٌ تام",
      gold_sums(E2)[0] == gold_sums(E2)[1] and not [
          m for m in MSG if m[0] == "err"], (gold_sums(E2), MSG))

print("── 4) القالب المطبوع")
with db() as conn:
    h = pm._tpl_journal(conn, E1)
check("البيان في مربع البيانات تحت التاريخ، ومعه «عيار الذهب المُدخل: عيار 24»",
      "تحويل ذهب عيار 24 من محمد إلى سالم" in h and "عيار الذهب المُدخل" in h
      and "<b>عيار 24</b>" in h and "ملاحظات:" not in h)
check("أعمدة الذهب كما أُدخل (عيار 24) وبجانبها المرحَّل للحسابات",
      "الذهب عيار 24 (كما أُدخل)" in h and "المرحَّل للحسابات" in h
      and "100.00" in h and "133.33" in h)
check("لوحة الإجماليات أسفل القيد: بعيار 24 · المرحَّل · الحالة",
      "إجمالي الذهب بعيار 24" in h and "حالة القيد" in h
      and "متوازن ✔" in h)
check("وشرح المكافئ: الوزن × 24 ÷ 18 — تقييمٌ لا ذهبٌ إضافي",
      "الوزن × 24 ÷ 18" in h and "ليس ذهباً إضافياً" in h)
check("«الرصيد بعد القيد» للحسابين: محمد وسالم بذهبهما ونقدهما وجانب كلٍّ",
      "الرصيد بعد القيد" in h and "محمد الفحص" in h and "سالم الفحص" in h
      and "جانب الذهب" in h and "رصيد النقد" in h
      and "مدين — عليه" in h and "دائن — له" in h
      and "بعيار القيد 24" in h)
# رصيد سالم بعد القيد = 5 (القيد الأول) + 133.333 — لا رصيد اليوم
# سالم: −5 (القيد الأول) + 133.333 = 128.333 — ثم قيد التقريب يُنقصه
check("الرصيد حتى هذا القيد بعينه لا رصيد اليوم (سالم 128.33 لا 61.67)",
      "128.33" in h.split("الرصيد بعد القيد")[1]
      and "61.67" not in h.split("الرصيد بعد القيد")[1])
with db() as conn:
    e_cash = journal.manual_entry(conn, "2026-12-05", "نقد فقط", [
        {"account_id": macc, "cash_debit": 250.0},
        {"account_id": sacc, "cash_credit": 250.0}], "t", karat=24)
    hc = pm._tpl_journal(conn, e_cash)
    h18 = pm._tpl_journal(conn, e0)
check("قيدٌ نقدي فقط: لا أعمدة ذهب ولا خانة عيار",
      "النقد (ريال)" in hc and ">الذهب (" not in hc
      and "عيار الذهب المُدخل" not in hc and "250.00" in hc)
check("قيدٌ بعيار المصنع: عمود الذهب كما كان بلا «كما أُدخل»",
      "كما أُدخل" not in h18 and ">الذهب (" in h18 and "5.00" in h18)

print("── 5) التعديل يفتح القيد بعياره")
scr.load_document(E1)
check("يُفتح بعيار 24 والأوزان كما أُدخلت (100)",
      scr.cur_karat() == 24 and scr.lines.cellWidget(0, 1).value() == 100.0
      and scr.lines.cellWidget(1, 2).value() == 100.0 and scr.is_editing)
gs_pre = bal(S)
scr.lines.cellWidget(0, 1).setValue(120.0)
scr.lines.cellWidget(1, 2).setValue(120.0)
MSG.clear()
scr.post()
with db() as conn:
    # المعدَّل يُرحَّل بمعرّفٍ داخلي جديد ويحمل رقم السند نفسه
    E1n = conn.execute("SELECT MAX(id) FROM journal_entries"
                       " WHERE source_table='manual'").fetchone()[0]
    k2 = journal.entry_karat(conn, E1n)
    _o, _n = [conn.execute("SELECT doc_no FROM journal_entries WHERE id=?",
                           (i,)).fetchone()[0] for i in (E1, E1n)]
    same_no = bool(_n) and E1n != E1 and str(_o).startswith(_n)
gs2 = bal(S)
check("ويُحفظ برقمه نفسه بعياره: سالم 160 مكافئ بدل 133.333 (+26.667)",
      k2 == 24 and same_no and round(gs2[0] - gs_pre[0], 3) == 26.667
      and not [m for m in MSG if m[0] == "err"], (k2, gs2, MSG))
dlg = js.EntryLinesDialog(None, E1n)
tbl = dlg.findChild(QtWidgets.QTableWidget)
hd = [tbl.horizontalHeaderItem(i).text() for i in range(tbl.columnCount())]
_cells = [(tbl.item(r, 1).text() if tbl.item(r, 1) else "")
          for r in range(tbl.rowCount())]
check("نافذة «أسطر القيد» بعيار القيد (مدين ذهب 24 = 120)",
      hd[1] == "مدين ذهب 24" and any("120" in c for c in _cells),
      (hd, _cells))

print("── 6) المسوّدة تحفظ العيار")
scr.cancel_edit() if scr.is_editing else None
scr._set_karat(22)
scr.lines.setRowCount(0)
put(0, macc, gd=10.0)
put(1, sacc, gc=10.0)
st = scr.draft_state()
check("المسوّدة تحمل عيار القيد", st and st.get("entry_karat") == 22, st)
scr._set_karat(18)
scr.lines.setRowCount(0)
ok = scr.apply_draft(st)
check("واستعادتها تعيد العيار والأوزان كما كُتبت",
      ok and scr.cur_karat() == 22
      and scr.lines.cellWidget(0, 1).value() == 10.0)

print("── 7) مصنعٌ على عيار 21 وقيدٌ بعيار 24")
kv.set_active(21, "t")
try:
    scr.lines.setRowCount(0)
    scr._set_karat(24)
    scr.desc.setText("قيد 24 بمصنع 21")
    put(0, sacc, gd=21.0)
    put(1, macc, gc=21.0)
    t = scr.totals.text()
    check("الإجمالي: 21 جم عيار 24 = 24 جم عيار 21",
          "ذهب 24: 21.00 / 21.00" in t and "24.00 / 24.00 عيار 21" in t, t)
    MSG.clear()
    scr.post()
    with db() as conn:
        E3 = conn.execute("SELECT MAX(id) FROM journal_entries"
                          " WHERE source_table='manual'").fetchone()[0]
        h21 = pm._tpl_journal(conn, E3)
    check("الدفتر بمكافئ 18 دائماً: 21 × 24 ÷ 18 = 28",
          gold_sums(E3) == (28.0, 28.0), gold_sums(E3))
    check("والقالب: كما أُدخل 21.00 عيار 24 · المرحَّل 24.00 عيار 21",
          "الذهب عيار 24 (كما أُدخل)" in h21 and "21.00" in h21
          and "24.00" in h21 and "الوزن × 24 ÷ 21" in h21)
finally:
    kv.set_active(18, "t")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
