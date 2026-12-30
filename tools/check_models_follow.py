# -*- coding: utf-8 -*-
"""تعديلُ دفعةٍ مرحّلة يظهر في شاشة الموديلات وفي كل مكان (5.12.144).

    python3 tools/check_models_follow.py

شكوى صاحب النظام: رُحّلت دفعةٌ بلا أرقام موديل، ثم فُتحت للتعديل وكُتبت
أرقام الموديل — ولم تتغيّر أرقام الباركود في شاشة الموديلات. وسببه أن الشاشة
كانت لا تُعيد القراءة إلا إن تغيّر **عدد** الأطقم أو ما بِيع منها.

كل خطوةٍ هنا من الشاشات الحقيقية داخل النافذة الرئيسية: يُرحَّل من «الوارد»،
تُفتح شاشة الموديلات، يُعدَّل من الشاشة نفسها، ثم يُرجع إليها كما يرجع
المستخدم — بلا «تحديث». ويُفحص: الدليل · الوارد بالتاريخ · الأعمار والربحية ·
حركة الطقم · رابط المدير — وموديلٌ يُغيَّر أو يُمحى، ووزنٌ يُعدَّل، وطقمٌ مباع.
"""
import os
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = pathlib.Path(tempfile.mkdtemp(prefix="modfollow_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import config  # noqa: E402

config.DB_PATH = T / "t.db"
import main  # noqa: E402
for _l, _f in main.prepare_steps():
    _f()

from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (invoices, model_profit, models_catalog as mc,  # noqa: E402
                    set_lookup)
from models.entities import add_entity  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {info}"))


ERR = []
from ui import kit, production_screen as PS  # noqa: E402

kit.message = lambda *a, **k: "ok"
PS.err = lambda w, e, *a, **k: ERR.append(str(e))
PS.ask = PS.confirm_post = lambda *a, **k: True
from ui.main_window import MainWindow  # noqa: E402

win = MainWindow({"id": 1, "username": "admin", "full_name": "م",
                  "role": "admin", "role_local": "accountant"})
win.show()


def settle(ms=160):
    """يترك مؤقّتات النافذة تعمل (تحديث الشاشة بعد التنقّل بلحظة)."""
    end = time.monotonic() + ms / 1000
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.005)


def go(scr):
    win._goto(scr)
    settle()
    return getattr(scr, "real", scr)


MODELS = win._find_screen("دليل الموديلات")


def tree():
    """شجرة شاشة الموديلات كما تُعرض: {الموديل: [باركوداته]}."""
    s = go(MODELS)
    out, root = {}, s.model.invisibleRootItem()
    for i in range(root.rowCount()):
        node = root.child(i)
        name = node.data(QtCore.Qt.UserRole)[1]
        was = s.tree.isExpanded(node.index())
        s._build_model(node)
        nos = []

        def walk(it):
            for r in range(it.rowCount()):
                c = it.child(r)
                d = c.data(QtCore.Qt.UserRole)
                if d and d[0] == "wo":
                    nos.append(c.text().strip())
                walk(c)
        walk(node)
        out[name] = sorted(nos)
        s.tree.setExpanded(node.index(), was)
    return out


def grid():
    """والبطاقات بالصور: {الموديل: عدد أطقمه}."""
    s = go(MODELS)
    return {m: len(d.get("in_stock") or []) + len(d.get("sold") or [])
            for m, d in s._grid_details.items()}


P = go(win.production_screen)
P.batch = [{"model_no": "", "wo_no": no, "gold": g, "small_stones": 0.2,
            "big_stones": 0.3, "discount_rate": .1, "diamond": 0.0,
            "wage18": 12.0, "karat": 18, "notes": ""}
           for no, g in (("801", 10), ("802", 11), ("803", 12), ("804", 13))]
P.render_batch()
P.post_batch()
settle()
with db(readonly=True) as c:
    EID = c.execute("SELECT entry_id FROM work_orders WHERE"
                    " work_order_no='801'").fetchone()[0]
    FIRST = c.execute("SELECT id FROM work_orders WHERE"
                      " work_order_no='801'").fetchone()[0]
check("دفعةٌ من أربعة أطقم تُرحَّل بلا أرقام موديل", not ERR and EID, ERR)
t = tree()
check("وتظهر أولاً «بلا موديل»", t == {mc.BARE: ["801", "802", "803", "804"]},
      t)


def edit(change, **kw):
    """يفتح الدفعة من «تعديل» كما في كشف الحساب، ويغيّر أسطرها ويحفظ."""
    ERR.clear()
    win.open_document_for_edit("work_orders", FIRST, EID)
    settle()
    s = win.production_screen.real
    assert s.is_editing, ERR
    for b in s.batch:
        if b["wo_no"] in change:
            b.update(change[b["wo_no"]])
    s.render_batch()
    s.post_batch()
    settle()
    return not ERR


print("── 1) إضافة أرقام الموديل بعد الترحيل")
ok = edit({"801": {"model_no": "A1"}, "802": {"model_no": "A1"},
           "803": {"model_no": "B7"}})
check("التعديل يُحفظ", ok, ERR)
t = tree()
check("شاشة الموديلات عند الرجوع إليها: كل باركودٍ تحت موديله الجديد",
      t == {"A1": ["801", "802"], "B7": ["803"], mc.BARE: ["804"]}, t)
check("وبطاقات الصور كذلك", grid() == {"A1": 2, "B7": 1, mc.BARE: 1}, grid())


def everywhere(no, model):
    """الباركود بموديله في كل ما يقرؤه."""
    bad = []
    with db(readonly=True) as c:
        w = c.execute("SELECT * FROM work_orders WHERE work_order_no=? AND"
                      " is_deleted=0", (no,)).fetchone()
        ln = c.execute("SELECT model_no FROM wo_batch_lines WHERE"
                       " work_order_id=?", (w["id"],)).fetchone()[0]
        want = model or mc.BARE
        cat = mc.full_catalog(c)
        for what, got in (
                ("البطاقة", w["model_no"] or mc.BARE),
                ("سطر الدفعة", ln or mc.BARE),
                ("الدليل", next((m for m, g in cat.items() for i in
                                 g["sold"] + g["in_stock"]
                                 if i["wo"] == no), None)),
                ("الوارد بالتاريخ", next(
                    (m["model"] for m in mc.received(
                        c, "2000-01-01", "2100-01-01")["models"]
                     for i in m["items"] if i["wo"] == no), None)),
                ("البحث عن الطقم", set_lookup.details(c, w)["model_no"]
                 or mc.BARE),
                ("الربحية والأعمار", next(
                    (r["model"] for r in model_profit.by_stock(c)
                     if mc.canon_model(r["model"]) == mc.canon_model(want)),
                    None))):
            if got != want:
                bad.append((what, got))
    return bad


for no, m in (("801", "A1"), ("802", "A1"), ("803", "B7"), ("804", "")):
    b = everywhere(no, m)
    check(f"الباركود {no} موديله «{m or 'بلا موديل'}» في كل مكان", not b, b)

with db(readonly=True) as c:
    from services import models_web
    page = "".join(str(x) for x in models_web._guide(
        c, "/x", "all", "az", {}, "", ""))
check("ورابط المدير: الدليل بالموديلات الجديدة", "A1" in page and "B7" in page
      , page[:200])

print("── 2) تغيير الموديل ومحوه والوزن — والشاشة مفتوحةٌ على موديل")
s = go(MODELS)
root = s.model.invisibleRootItem()
for i in range(root.rowCount()):
    if root.child(i).data(QtCore.Qt.UserRole)[1] == "B7":
        s.tree.expand(root.child(i).index())
ok = edit({"801": {"model_no": "C3"}, "802": {"model_no": ""},
           "804": {"model_no": "B7"}})
s = go(MODELS)
check("الموديل الذي كان مفتوحاً يبقى مفتوحاً بعد التحديث",
      s._expanded_models() == ["B7"], s._expanded_models())
t = tree()
check("تغيّر موديلٌ ومُحي آخر وأُضيف ثالث",
      ok and t == {"C3": ["801"], mc.BARE: ["802"], "B7": ["803", "804"]},
      (ERR, t))


def head(model):
    s = go(MODELS)
    root = s.model.invisibleRootItem()
    for i in range(root.rowCount()):
        if root.child(i).data(QtCore.Qt.UserRole)[1] == model:
            return root.child(i, 2).text()
    return None


w0 = head("C3")
edit({"801": {"gold": 20.0}})
check("ووزنٌ عُدّل في الدفعة يظهر في رأس الموديل",
      w0 != head("C3") and head("C3") == f"{20.0 + .2 + .27:.2f}",
      (w0, head("C3")))

print("── 3) الوارد بالتاريخ — والشاشة على وضع التاريخ")
s = go(MODELS)
s.by_date.setChecked(True)
settle()


def dated():
    s = go(MODELS)
    root = s.model.invisibleRootItem()
    return {root.child(i).data(QtCore.Qt.UserRole)[1]: sorted(
        root.child(i).child(j).text() for j in range(
            root.child(i).rowCount())) for i in range(root.rowCount())}


check("الوارد اليوم بموديلاته", dated() == {
    "C3": ["801"], mc.BARE: ["802"], "B7": ["803", "804"]}, dated())
edit({"802": {"model_no": "D9"}})
check("وتعديل الدفعة يظهر فيه عند الرجوع", dated() == {
    "C3": ["801"], "D9": ["802"], "B7": ["803", "804"]}, dated())
P = go(win.production_screen)
P.batch = [{"model_no": "D9", "wo_no": "805", "gold": 9, "small_stones": 0.0,
            "big_stones": 0.0, "discount_rate": .1, "diamond": 0.0,
            "wage18": 12.0, "karat": 18, "notes": ""}]
P.render_batch()
P.post_batch()
settle()
s = go(MODELS)
check("ودفعةٌ جديدة في اليوم نفسه: قائمة الأيام بعددها الجديد",
      "5 طقم" in s.day.itemText(0) and dated()["D9"] == ["802", "805"],
      (s.day.itemText(0), dated()))
s.by_date.setChecked(False)
settle()

print("── 4) طقمٌ مباع: موديله يتبع التعديل عند صاحبه")
with db() as c:
    A = add_entity(c, "محل الياسمين", "customer", username="t")
    w = c.execute("SELECT * FROM work_orders WHERE work_order_no='803'"
                  ).fetchone()
    invoices.create_sale(c, A, [{
        "work_order_id": w["id"], "weight": w["registered_weight"]}],
        c.execute("SELECT entry_date FROM journal_entries WHERE id=?",
                  (EID,)).fetchone()[0], "t")
ok = edit({"803": {"model_no": "Z5"}})
t = tree()
check("المباع يظهر تحت موديله الجديد «عند المناديب»",
      ok and t.get("Z5") == ["803"] and "803" not in t.get("B7", []),
      (ERR, t))
b = everywhere("803", "Z5")
check("وفي كل مكان", not b, b)

print("── 5) بيان الدفعة بعد التعديل")


def batch_entry():
    with db(readonly=True) as c:
        from models import journal
        r = c.execute("SELECT doc_no, user_note FROM journal_entries WHERE"
                      " id=?", (EID,)).fetchone()
        a = c.execute("SELECT account_id FROM journal_lines WHERE entry_id=?"
                      " ORDER BY gold_debit DESC", (EID,)).fetchone()[0]
        d = next(x["desc"] for x in journal.statement(c, a)
                 if x["eid"] == EID)
    return r[0], r[1] or "", d


check("دفعةٌ بلا مرجع: لا يُكتب في بيانها رقمُ قيدها الآلي",
      batch_entry() == ("PRD-00001", "", ""), batch_entry())
s = go(win.production_screen)


def with_ref(text):
    win.open_document_for_edit("work_orders", FIRST, EID)
    settle()
    was = s.reference.text()
    s.reference.setText(text)
    s.post_batch()
    settle()
    return was


w1 = with_ref("طلب 55")
check("ومرجعٌ كُتب عند التعديل يظهر في البيان",
      w1 == "" and batch_entry() == ("طلب 55", "مرجع: طلب 55",
                                     "مرجع: طلب 55"), (w1, batch_entry()))
w1 = with_ref("")
check("ومرجعٌ مُحي: يعود الرقم الآلي ولا تبقى بلا رقم",
      w1 == "طلب 55" and batch_entry()[0].startswith("PRD-")
      and batch_entry()[1:] == ("", ""), (w1, batch_entry()))
with db() as c:
    c.execute("UPDATE journal_entries SET user_note='مرجع: PRD-00001  —  هدية'"
              " WHERE id=?", (EID,))
check("وما كتبته النسخ السابقة لا يُعرض منه إلا نصّ المستخدم",
      batch_entry()[2] == "هدية", batch_entry())

print("── 6) حفظٌ لا يمسّ الموديلات لا يعيد رسم الشاشة")
s = go(MODELS)
n = []
draw = s._render
s._render = lambda *a: (n.append(1), draw(*a))
with db() as c:
    add_entity(c, "محل النخبة", "customer", username="t")
go(win.production_screen)
go(MODELS)
check("إضافة عميل: الشجرة لا تُرسم من جديد", not n, n)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
