# -*- coding: utf-8 -*-
"""وزن المستند يُعرض مرةً واحدة في كل شاشة، وأزرار الرموز ظاهرة (5.12.131).

    python3 tools/check_doc_weight.py

قيد الفاتورة يحمل وزنها مرتين (المخزون · المبيعات ومقابلها)، فكان «الإغلاق
اليومي» و«كل الحسابات» و«بتاريخٍ مغاير» وسجل التعديلات تعرض ضعف الوزن.
"""
import datetime
import os
import pathlib
import re
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="docw_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

from database.database import db  # noqa: E402
from models import (date_drift, day_close, doc_edits, invoices,  # noqa: E402
                    journal, operations, set_purchases, vouchers)
from models import inventory as inv  # noqa: E402
from models.entities import add_entity  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:600]}]"), flush=True)


TODAY = datetime.date.today()
D, OLD = TODAY.isoformat(), (TODAY - datetime.timedelta(5)).isoformat()


def rows(c, *no, gold=60):
    return [{"wo_no": str(n), "gold": gold, "small_stones": 0,
             "big_stones": 0, "wage_per_gram": 10} for n in no]


print("── 1) كل نوعٍ من الفواتير: وزنها في دفتر اليوم = وزنها فيها")
with db() as c:
    A = add_entity(c, "عميل", "customer", username="t")
    M = add_entity(c, "مورد", "supplier", username="t",
                   vat_number="300123456700003")
    inv.create_work_orders_batch(c, rows(c, 1, 2, 3, 4), D, "t")
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM"
                                       " work_orders")}
    s1 = invoices.create_sale(c, A, [{"work_order_id": W["1"]}], D, "t",
                              apply_vat=False)
    s2 = invoices.create_sale(c, A, [{"work_order_id": W["2"]},
                                     {"work_order_id": W["3"]}], D, "t",
                              apply_vat=True)
    invoices.create_sale_return(c, A, [{"work_order_id": W["2"]}], D, "t",
                           apply_vat=True)
    set_purchases.create_purchase(c, M, D, "SP-1", [
        {"wo_no": n, "model_no": "M1", "pieces": 1, "registered": 60,
         "standing": 60, "karat": 18, "wage": 10} for n in ("P1", "P2")], "t")
    vouchers.create_voucher(c, "receipt", D, "t", entity_id=A,
                            rows=[{"kind": "cash", "amount": 500}])
    book = journal.day_book(c, D, D)
    want = {}
    for r in c.execute("SELECT entry_id, total_weight w FROM invoices"):
        want[r["entry_id"]] = round(r["w"], 3)
    for r in c.execute("SELECT entry_id, total_weight w FROM set_purchases"):
        want[r["entry_id"]] = round(r["w"], 3)
    got = {d["eid"]: round(d["gold"], 3) for d in book if d["eid"] in want}
    full = {e: round(c.execute("SELECT SUM(gold_debit) FROM journal_lines"
                               " WHERE entry_id=?", (e,)).fetchone()[0], 3)
            for e in want}
    check("بيع بضريبة وبلا ضريبة ومرتجع ومشتريات أطقم", got == want
          and len(want) == 4, (got, want))
    check("(والقيد نفسه يحمله مرتين كما كان — لم يُمسّ)",
          all(full[e] == round(2 * want[e], 3) for e in want), (full, want))
    k = {x["op"]: x for x in day_close.summary(c, D)["kinds"]}
    check("«الإغلاق اليومي»: المبيعات 180 جم لا 360",
          abs(k["مبيعات"]["gold"] - 180) < .001
          and abs(sum(x["cash"] for x in k.values() if x["op"] == "مبيعات")
                  - (600 + 1200 * 1.15)) < .01, k)
    sup = [x for x in book if x["src"] == "work_orders"]
    check("والتوريد كما هو", sup and abs(sup[0]["gold"] - 240) < .001, sup)

print("── 2) بتاريخٍ مغاير، وسجل التعديلات — الجديد والقديم")
with db() as c:
    inv.create_work_orders_batch(c, rows(c, 9), OLD, "t")
    w9 = c.execute("SELECT id FROM work_orders WHERE work_order_no='9'"
                   ).fetchone()[0]
    invoices.create_sale(c, A, [{"work_order_id": w9}], OLD, "t",
                         apply_vat=False)
    dr = [r for r in date_drift.drifted(c) if r["src"] == "invoices"]
    check("«بتاريخٍ مغاير»: 60 لا 120", [r["gold"] for r in dr] == [60.0], dr)
    e, i = c.execute("SELECT entry_id, id FROM invoices ORDER BY id LIMIT 1"
                     ).fetchone()
    doc_edits.record(c, "invoices", i, "t", (50.0, 500.0), entry_id=e,
                     doc_no="S-1")
    # سطرٌ من إصدارٍ أقدم: وزنه مضاعفٌ في السجل، وعلامته صفر
    c.execute("INSERT INTO doc_edits(source_table,source_id,doc_no,entry_id,"
              "username,kind,old_gold,new_gold,old_cash,new_cash)"
              " VALUES('invoices',?,'S-OLD',?,'t','inplace',100,120,500,600)",
              (i, e))
    c.execute("INSERT INTO doc_edits(source_table,source_id,doc_no,entry_id,"
              "username,kind,old_gold,new_gold,old_cash,new_cash)"
              " VALUES('vouchers',1,'RV-OLD',NULL,'t','inplace',10,12,0,0)")
    r = {x["doc_no"]: (x["old_gold"], x["new_gold"], x["d_gold"])
         for x in doc_edits.report(c)}
    check("التعديل الجديد بوزنه، والقديم يُردّ إلى وزنه، والسند كما هو",
          r.get("S-1") == (50.0, 60.0, 10.0)
          and r.get("S-OLD") == (50.0, 60.0, 10.0)
          and r.get("RV-OLD") == (10.0, 12.0, 2.0), r)
    a = operations.audit_trail(c)
    t = " ".join(f"{x['table']} {x['action']} {x['details']}" for x in a)
    check("سجل التدقيق بلا أسماءٍ برمجية",
          not any(w in t for w in ("invoices", "work_orders", "vouchers",
                                   "reg=", "vat=", "total=")),
          [f"{x['table']} {x['details']}" for x in a
           if re.search(r"[a-z_]{3,}", f"{x['table']} {x['details']}")])

    from models import doc_delete, doc_restore
    set_purchases.create_purchase(c, M, D, "", [
        {"wo_no": "P9", "model_no": "M1", "pieces": 1, "registered": 45,
         "standing": 45, "karat": 18, "wage": 10}], "t", vat=False)
    for tb, col in (("set_purchases", "المشتريات"), ("invoices", "المبيعات")):
        rid = c.execute(f"SELECT MAX(id) FROM {tb} WHERE is_deleted=0"
                        ).fetchone()[0]
        ent = c.execute(f"SELECT entry_id, total_weight FROM {tb} WHERE id=?",
                        (rid,)).fetchone()
        doc_delete.delete(c, ent[0], "t", "فحص")
        x = [d for d in doc_restore.deleted_docs(c) if d["eid"] == ent[0]]
        check(f"«المستندات المحذوفة»: وزن {col} مرةً واحدة",
              x and abs(x[0]["gold"] - ent[1]) < .001, (x, ent[1]))

print("── 3) الشاشات: زرّ الرمز ظاهر، وعناوين القوائم من اليمين، والجرد")
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import theme  # noqa: E402

theme.apply(app)
from ui.main_window import MainWindow  # noqa: E402

win = MainWindow({"id": 1, "username": "admin", "full_name": "م",
                  "role": "admin", "role_local": "accountant"})
win.resize(1366, 768)
win.show()


def settle(n=12):
    for _ in range(n):
        app.processEvents()
        QtCore.QThread.msleep(10)


KEY = {v: k for k, v in win._screen_keys.items()}
win.switch(KEY["لوحة التحكم"])
settle()


def ink(b):
    """فرق السطوع داخل الزرّ: صفرٌ = زرٌّ فارغ."""
    im = b.grab().toImage()
    w, h = im.width(), im.height()
    v = [im.pixelColor(x, y).lightness() for y in range(h // 4, 3 * h // 4)
         for x in range(w // 5, 4 * w // 5)]
    return max(v) - min(v)


ar = {b.text(): ink(b) for b in win.findChildren(QtWidgets.QPushButton)
      if b.isVisible() and b.text() in ("◄", "►", "▲", "▼")}
check("أسهم «لوحة التحكم» الأربعة مرسومة", len(ar) == 4
      and min(ar.values()) > 60, ar)
win.switch(KEY["القوائم المالية"])
settle()
flag = int(QtCore.Qt.AlignRight | QtCore.Qt.AlignAbsolute)
scr = win.stack.currentWidget()
tabs = [x for x in scr.findChildren(QtWidgets.QTabWidget) if x.isVisible()][0]
bad, seen = [], 0
for i in range(5):
    tabs.setCurrentIndex(i)
    settle()
    for tb in tabs.widget(i).findChildren(QtWidgets.QTableWidget):
        for y in range(tb.rowCount()):
            if tb.columnSpan(y, 0) > 1 and tb.item(y, 0):
                seen += 1
                if int(tb.item(y, 0).textAlignment()) & flag != flag:
                    bad.append(tb.item(y, 0).text())
check("عناوين أقسام القوائم المالية من اليمين", seen >= 6 and not bad,
      (seen, bad))

from ui.journal_screen import JournalScreen  # noqa: E402

js = JournalScreen({"username": "t"})
js._load_log()
src = {js.entries.item(y, 3).text() for y in range(js.entries.rowCount())}
check("سجل القيود: المصدر بالعربية", src and not any(
    re.search("[a-z]", x) for x in src), src)

from ui import stocktake_screen as ss  # noqa: E402

asked, st = [], ss.StocktakeScreen({"username": "t"})
ss.ask = lambda p, text, *a: asked.append(text) or False
ss.info = ss.err = lambda *a, **k: None


def n_st():
    with db(readonly=True) as c:
        return c.execute("SELECT COUNT(*) FROM stocktakes").fetchone()[0]


st.show_ledger()
st.save_bulk()
check("الجرد بخانةٍ فارغة يسأل ولا يقيّد", len(asked) == 1 and n_st() == 0,
      (asked, n_st()))
ss.ask = lambda *a: True
st.save_bulk()
check("ومن أكّد أن الحساب فارغ يُقيَّد له", n_st() == 1, n_st())

print(f"\n{'✅' if not BAD else '❌'} {len(OK)} ناجح · {len(BAD)} فشل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
