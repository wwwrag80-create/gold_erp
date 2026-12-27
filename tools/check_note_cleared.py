"""البيان لا يبقى معلَّقاً (5.12.114).

    python3 tools/check_note_cleared.py

الشكوى: بعد تعديل سندٍ أو تسجيل سندٍ جديد يبقى البيان نفسه في خانته فيُكتب
على السند التالي. يُجرَّب كل مسارٍ من **شاشات البرنامج الحقيقية**:

  · تسجيل · تعديل ثم حفظ · تعديل ثم إلغاء ← خانات البيان والأسطر فارغة.
  · المستند التالي لا يحمل بيان الذي قبله — في الدفتر لا في الشاشة وحدها.
  · تعديل البيان يغيّره في كشف الحساب ولا يبقى القديم معه.
  · بيانٌ كُتب بلا وزنٍ أو مبلغ يصل سطره بدل أن يُهمَل ويبقى في خانته.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = pathlib.Path(tempfile.mkdtemp(prefix="noteclr_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["JADEITE_STOCK_GUARD"] = "off"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import config  # noqa: E402

config.DB_PATH = T / "t.db"
import main  # noqa: E402
for _l, _f in main.prepare_steps():
    _f()

from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import inventory  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {info}"))


import services.invoice_share as ish  # noqa: E402

ish.ensure_published = lambda *a, **k: None
from ui import (fixing_screen, journal_screen, melting_screen,  # noqa: E402
                production_screen, purchases_screen, sales_screen,
                shrinkage_screen, tax_purchases_screen, tax_sets_sales,
                vouchers_screen)

USER = {"id": 1, "username": "المحاسب", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
ERR, ASKED = [], []
for m in (fixing_screen, journal_screen, melting_screen, production_screen,
          purchases_screen, sales_screen, shrinkage_screen,
          tax_purchases_screen, tax_sets_sales, vouchers_screen):
    for n in ("confirm_post", "ask", "confirm_doc_date"):
        if hasattr(m, n):
            setattr(m, n, lambda w, t="", *a, **k: ASKED.append(str(t))
                    or True)
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: ERR.append(str(e))
    for n in ("info", "posted"):
        if hasattr(m, n):
            setattr(m, n, lambda *a, **k: None)
sales_screen.QRDialog = lambda *a, **k: type("Q", (), {
    "exec_": lambda s: 0})()

IDS = {}
with db() as c:
    for k, name, typ in (("A", "محل الياسمين", "customer"),
                         ("B", "محل النخبة", "customer"),
                         ("S", "مورد الأحجار", "supplier")):
        IDS[k] = add_entity(c, name, typ, username="t", **(
            {"vat_number": "311111111111113"} if k == "S" else {}))
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{700 + i}", "model_no": "K1", "gold": 9 + i,
         "small_stones": .2, "big_stones": .3, "wage_per_gram": 12}
        for i in range(8)], "2026-01-05", "t")

pick = lambda cb, d: cb.setCurrentIndex(cb.findData(d))          # noqa: E731
TEXTS = ("notes", "note", "desc", "description", "reference", "g_note",
         "c_note", "adj_note", "inv_no", "sup_inv")


def left(s):
    """ما بقي مكتوباً في خانات البيان في الشاشة."""
    out = {}
    for n in TEXTS:
        w = getattr(s, n, None)
        if isinstance(w, QtWidgets.QLineEdit) and w.text().strip():
            out[n] = w.text()
    return out


def last(table="vouchers"):
    with db(readonly=True) as c:
        return c.execute(f"SELECT MAX(id) FROM {table} WHERE is_deleted=0"
                         ).fetchone()[0]


def note_of(table, rid):
    """البيان كما يقرؤه كشف الحساب — من القيد."""
    with db(readonly=True) as c:
        e = c.execute(f"SELECT entry_id FROM {table} WHERE id=?",
                      (rid,)).fetchone()[0]
        return (c.execute("SELECT user_note FROM journal_entries WHERE id=?",
                          (e,)).fetchone()[0] or "").strip()


# ══════════════ 1) سندات القبض والصرف ══════════════
print("── 1) سندات القبض والصرف")
V = vouchers_screen.VouchersScreen(USER)


def party(k):
    pick(V.account_combo, next(a for a, e in V._acc_ent.items()
                               if e == IDS[k]))


def v_new(kind="receipt", who="A", notes="", g=None, c=None):
    ERR.clear()
    pick(V.kind, kind)
    party(who)
    if g:
        V.g_weight.setValue(g[0])
        V.g_note.setText(g[1])
        V.add_gold_row()
    if c:
        V.c_amount.setValue(c[0])
        V.c_note.setText(c[1])
        V.add_cash_row()
    if notes:
        V.notes.setText(notes)


V.refresh()
v_new(notes="دفعة أولى", g=(6, "كسر"), c=(200, "نقداً"))
V.save()
V1 = last()
check("سند جديد: بيانه في الكشف كما كُتب",
      not ERR and note_of("vouchers", V1) == "دفعة أولى  —  كسر · نقداً",
      (ERR, note_of("vouchers", V1)))
check("وبعده الخانات والأسطر فارغة", not left(V) and not V.rows, left(V))
check("والبيان ظاهرٌ في تأكيد الترحيل قبل الحفظ",
      any("البيان: دفعة أولى" in t for t in ASKED), ASKED[-1:])

ERR.clear()
V.load_document(V1)
check("فُتح للتعديل: بيانه في خانته وأسطره ببياناتها",
      V.notes.text() == "دفعة أولى"
      and [r["notes"] for r in V.rows] == ["كسر", "نقداً"],
      (V.notes.text(), V.rows))
V.notes.setText("دفعة معدّلة")
V.save()
check("حُفظ التعديل: البيان الجديد في الكشف وحده",
      not ERR and note_of("vouchers", V1) == "دفعة معدّلة  —  كسر · نقداً",
      (ERR, note_of("vouchers", V1)))
check("وبعد التعديل لا يبقى بيانٌ ولا سطرٌ ولا وضع تعديل",
      not left(V) and not V.rows and V.editing_source_id is None,
      (left(V), V.rows))
v_new(kind="payment", who="B", c=(75, ""))
V.save()
check("والسند التالي بلا بيان الذي قبله — في الدفتر",
      not ERR and last() != V1 and note_of("vouchers", last()) == "",
      (ERR, note_of("vouchers", last())))

ERR.clear()
V.load_document(V1)
V.disc_cash.setValue(3)
V.cancel_edit()
check("«إلغاء التعديل»: لا بيان ولا أسطر ولا خصم من السند الملغى تعديله",
      not left(V) and not V.rows and not V.adj_enable.isChecked()
      and V.rows_table.rowCount() == 0, (left(V), V.rows))
check("والسند نفسه كما هو",
      note_of("vouchers", V1) == "دفعة معدّلة  —  كسر · نقداً",
      note_of("vouchers", V1))

# بيانٌ في اللوحة كُتب ولم يُضف، ثم فُتح سندٌ للتعديل
V.g_note.setText("بقايا")
V.load_document(V1)
check("فتحُ سندٍ للتعديل يمسح ما بقي في لوحتي الذهب والنقد",
      not V.g_note.text() and not V.c_note.text(), left(V))

# تغيير بيان السطر نفسه بنقرتين في الجدول
V.resize(1200, 800)
V.show()
app.processEvents()
t = V.rows_table
it = t.item(0, vouchers_screen.NOTE_COL)
t.scrollToItem(it)
QtTest.QTest.mouseClick(t.viewport(), QtCore.Qt.LeftButton,
                        pos=t.visualItemRect(it).center())
QtTest.QTest.mouseDClick(t.viewport(), QtCore.Qt.LeftButton,
                         pos=t.visualItemRect(it).center())
app.processEvents()
ed = next((w for w in t.viewport().findChildren(QtWidgets.QLineEdit)
           if w.isVisible()), None)
check("نقرتان على البيان تفتحانه للكتابة", ed is not None)
if ed is not None:
    ed.selectAll()
    QtTest.QTest.keyClicks(ed, "broken 21")
    QtTest.QTest.keyClick(ed, QtCore.Qt.Key_Return)
    app.processEvents()
check("ويُحفظ في سطره وحده",
      [r["notes"] for r in V.rows] == ["broken 21", "نقداً"], V.rows)
check("وبقية الأعمدة لا يُكتب فيها",
      not any(t.item(0, k).flags() & QtCore.Qt.ItemIsEditable
              for k in range(vouchers_screen.NOTE_COL)))
V.save()
check("والكشف يحمل بيان السطر الجديد بلا القديم",
      not ERR and note_of("vouchers", V1)
      == "دفعة معدّلة  —  broken 21 · نقداً", note_of("vouchers", V1))

# بيانٌ كُتب في اللوحة بلا وزن: يصل سطره
V.load_document(V1)
V.g_note.setText("كسر عيار 21")
V.save()
check("بيانٌ كُتب في لوحة الذهب أثناء التعديل بلا وزن يصل سطر الذهب",
      not ERR and note_of("vouchers", V1)
      == "دفعة معدّلة  —  كسر عيار 21 · نقداً" and not left(V),
      (ERR, note_of("vouchers", V1), left(V)))
v_new(who="B", c=(40, ""))
V.c_note.setText("عربون")
V.save()
check("وكذلك في سندٍ جديد كُتب بيانه بعد إضافة السطر",
      not ERR and note_of("vouchers", last()) == "عربون" and not left(V),
      (ERR, note_of("vouchers", last()), left(V)))

# السطر الذي يحمل بيان السند نفسه يتبعه
v_new(who="A", notes="سداد", c=(90, "سداد"))
V.save()
V3 = last()
V.load_document(V3)
V.notes.setText("سداد شهر 3")
V.save()
check("سطرٌ يحمل بيان السند نفسه يتبعه إذا غُيّر — لا بيانان",
      not ERR and note_of("vouchers", V3) == "سداد شهر 3",
      (ERR, note_of("vouchers", V3)))
V.load_document(V3)
V.notes.clear()
V.save()
check("ومسحُ البيان يمسحه من الكشف",
      not ERR and note_of("vouchers", V3) == "", note_of("vouchers", V3))
V.hide()

# ══════════════ 2) بقية شاشات الإدخال ══════════════
print("── 2) بقية الشاشات: حفظ التعديل وإلغاؤه")


def both(label, s, load, save, empty):
    """يُفتح للتعديل فيُحفظ، ثم يُفتح فيُلغى — والشاشة فارغة في الحالين."""
    ERR.clear()
    load()
    had = left(s)
    save()
    check(f"{label}: بعد حفظ التعديل لا بيان ولا أسطر",
          had and not ERR and not left(s) and empty(),
          (ERR, "كان", had, "بقي", left(s)))
    load()
    s.cancel_edit()
    check(f"{label}: وبعد إلغاء التعديل كذلك",
          not ERR and not left(s) and empty(), (ERR, left(s)))


P = purchases_screen.PurchasesScreen(USER)
P.refresh()
pick(P.supplier, IDS["S"])
P.inv_no.setText("مورد-77")
P.desc.setText("كهرباء")
P.account.setCurrentIndex(1)
P.l_qty.setValue(1)
P.l_price.setValue(400)
P.add_line()
P.save_purchase()
both("المشتريات النقدية", P, lambda: P.load_document(last("purchases")),
     P.save_purchase, lambda: not P.p_lines)

# تسوية الفاقد القديمة: مستنداتها من نسخٍ سابقة (حسابها صار تجميعياً) —
# تُفحص الشاشة نفسها بلا ترحيل
H = shrinkage_screen.ShrinkageScreen(USER)
H.weight.setValue(2)
H.notes.setText("فاقد يناير")
H.period.setText("2020-01")
H.begin_edit(1, 1)
H.cancel_edit()
check("تسوية الفاقد: إلغاء التعديل يمسح بيانها ووزنها",
      not left(H) and H.weight.value() == 0 and H.period.text() != "2020-01",
      left(H))

J = journal_screen.JournalScreen(USER)
J.refresh()
J.lines.setRowCount(0)
J.desc.setText("قيدٌ تجريبي")
with db(readonly=True) as c:
    ACS = [acc_id(c, "1400"), acc_id(c, "5600")]
for a, col in zip(ACS, (4, 3)):
    r = J.add_row()
    pick(J.lines.cellWidget(r, 0), a)
    J.lines.cellWidget(r, col).setValue(120)
J.post()
with db(readonly=True) as c:
    JID = c.execute("SELECT MAX(id) FROM journal_entries WHERE source_table="
                    "'manual' AND is_deleted=0").fetchone()[0]
JD = [JID]


def j_load():
    with db(readonly=True) as c:
        JD[0] = c.execute("SELECT MAX(id) FROM journal_entries WHERE"
                          " source_table='manual' AND is_deleted=0"
                          ).fetchone()[0]
    J.load_document(JD[0])


both("القيد اليومي", J, j_load, J.post, lambda: True)

F = fixing_screen.FixingScreen(USER)
F.refresh()
pick(F.customer, IDS["B"])
F.show_section("sell")
F.sell.weight.setValue(10)
F.sell.price.setValue(300)
F.notes.setText("تسكير أول")
F.save("sell")
both("التسكير", F, lambda: F.load_document(last("fixing_ops")),
     lambda: F.save("sell"), lambda: F.sell.weight.value() == 0)

M = melting_screen.MeltingScreen(USER)
if hasattr(M, "lines"):
    from models import melting
    with db() as c:
        melting.create_disbursement(
            c, [{"karat": 21, "weight": 5}], "2026-02-01", "t", "صبّة أولى")
    both("الصب والتصفية", M, lambda: M.load_document(last("melting_ops")),
         M.save, lambda: not M.lines)

S = sales_screen.SalesScreen(USER)
S.refresh()
pick(S.kind, "sale")
pick(S.customer, IDS["A"])
S.barcode.setText("700")
S.on_barcode() if hasattr(S, "on_barcode") else None
S.line_reg.setValue(5)
S.line_wage.setValue(12)
S.add_item()
S.description.setText("بيع أول")
S.save()
both("المبيعات", S, lambda: S.load_invoice(last("invoices")), S.save,
     lambda: not S.items)

W = production_screen.ProductionScreen(USER)
W.refresh()
W.wo_no.setText("880")
W.gold.setValue(8)
W.add_row()
W.reference.setText("ورقة 12")
W.post_batch()
both("الوارد", W, lambda: W.load_document(last("work_orders")),
     W.post_batch, lambda: not W.batch)

print()
print(f"نجح {len(OK)} · فشل {len(BAD)}")
for b in BAD:
    print("  ✘", b)
sys.stdout.flush()
os._exit(1 if BAD else 0)
