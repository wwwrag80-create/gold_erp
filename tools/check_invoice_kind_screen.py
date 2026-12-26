# -*- coding: utf-8 -*-
"""المبيعات والمرتجع · المشتريات والمرتجع: «نوع الفاتورة: عادية · تفصيلية»
يغيّر الشاشة نفسها، وآخر اختيارٍ يُحفظ (5.12.100).

    python3 tools/check_invoice_kind_screen.py [مجلد_الصور]

طلب صاحب النظام: «ونوع الفاتورة عادية أو تفصيلية في شاشة المبيعات والمرتجع
والمشتريات والمرتجع ويحفظ آخر اختيار». العادية: رقم التشغيل والوزن المقيد
والأجر (كقالبها المطبوع)، والتفصيلية: كل الخانات والأعمدة. بلا تمدّد.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="invkind_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import inventory  # noqa: E402
from models.entities import add_entity  # noqa: E402
import ui.sales_screen as ss  # noqa: E402
import ui.widgets.common as common  # noqa: E402
from ui.purchase_invoices_screen import PurchaseInvoicesScreen  # noqa: E402

OK, BAD, MSGS, DLG = [], [], [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


ss.err = lambda _w, m, *a, **k: MSGS.append(f"ERR {m}")
ss.ask = lambda *a, **k: True
ss.info = lambda *a, **k: None
ss.posted = lambda *a, **k: MSGS.append("OK")
ss.confirm_post = lambda *a, **k: True


def _dlg(self):
    form = self.findChild(QtWidgets.QFormLayout)
    labs = []
    if form is not None:
        for r in range(form.rowCount()):
            it = form.itemAt(r, QtWidgets.QFormLayout.LabelRole)
            if it and it.widget():
                labs.append(it.widget().text())
    DLG.append(labs)
    return 0


QtWidgets.QDialog.exec_ = _dlg
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
D = "2026-12-01"
with db() as c:
    CUS = add_entity(c, "زبون", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": n, "model_no": "M1", "gold": 10, "small_stones": 1,
         "big_stones": 2, "wage_per_gram": 5} for n in ("K1", "K2")], D, "t")


def make(cls):
    w = cls(U)
    w.resize(1366, 860)
    w.show()
    w.refresh()
    app.processEvents()
    return w


def shown(scr):
    return [w for w, box_w, _s, cap in scr._entry_cols
            if box_w.isVisibleTo(scr) and cap.isVisibleTo(scr)]


def cols(scr):
    return [scr.COLS[c] for c in range(scr.items_table.columnCount())
            if not scr.items_table.isColumnHidden(c)]


def pref(key):
    with db(readonly=True) as c:
        r = c.execute("SELECT value FROM app_settings WHERE key=?",
                      (key,)).fetchone()
    return r[0] if r else None


print("── المبيعات")
s = make(ss.SalesScreen)
b = s.inv_layout
check("«عادية · تفصيلية» (عادية أولاً) والمختارة تفصيلية كما كانت",
      [b.b_simple.text(), b.b_full.text()] == ["عادية", "تفصيلية"]
      and b.b_full.isChecked() and not s.is_simple_kind())
check("تفصيلية: كل خانات السطر ظاهرة (11)", len(shown(s)) == 11,
      len(shown(s)))
w_bar = s.barcode.width()
s.customer.setCurrentIndex(s.customer.findData(CUS))
s.barcode.setText("K1")
s._wo_lookup()
s.add_item()
app.processEvents()
check("تفصيلية: الجدول بكل أعمدته", len(cols(s)) == len(s.COLS), cols(s))
if OUT:
    s.grab().save(f"{OUT}/sale_full.png")
b.b_simple.click()
app.processEvents()
check("عادية: رقم التشغيل والوزن المقيد والأجر فقط",
      shown(s) == [s.barcode, s.line_reg, s.line_wage],
      [c[3].text() for c in s._entry_cols if c[1].isVisibleTo(s)])
check("والجدول: رقم التشغيل والوزن المقيد والأجر/جم والأجرة",
      cols(s) == list(s.SIMPLE_COLS), cols(s))
check("وعرض خانة رقم التشغيل لم يتمدّد", abs(s.barcode.width() - w_bar)
      <= 14, (w_bar, s.barcode.width()))
check("والاختيار محفوظ", pref(b.key) == "simple", pref(b.key))
s.edit_item(0)
check("تعديل السطر في «عادية»: الرقم والوزن والأجر فقط",
      DLG and DLG[-1] == ["رقم التشغيل:", "الوزن المقيد:", "الأجر/جم:"],
      DLG[-1:])
s.barcode.setText("K2")
s._wo_lookup()
nav = next(n for n in s._enter_navs if s.barcode in n.chain)
i0 = nav.chain.index(s.barcode)
j1 = nav._step(i0, 1)
j2 = nav._step(j1, 1) if j1 is not None else None
check("Enter: الرقم ← الوزن ← الأجر (السلسلة تتخطّى المخفيّ)",
      j1 is not None and nav.chain[j1] is s.line_reg
      and j2 is not None and nav.chain[j2] is s.line_wage,
      (j1, j2))
s.add_item()
check("الإضافة في «عادية» بوزن البطاقة كاملاً",
      len(s.items) == 2 and abs(s.items[1]["weight"] - 12.0) < 0.01,
      [i["weight"] for i in s.items])
if OUT:
    s.grab().save(f"{OUT}/sale_simple.png")
s.date.setDate(s.date.date().fromString(D, "yyyy-MM-dd"))
s.save()
app.processEvents()
with db(readonly=True) as c:
    inv = c.execute("SELECT id, total_weight FROM invoices WHERE"
                    " is_deleted=0 ORDER BY id DESC").fetchone()
check("ترحيل الفاتورة في «عادية»: القيد بالوزن نفسه (24)",
      inv and abs(inv["total_weight"] - 24.0) < 0.01 and "OK" in MSGS,
      (inv and dict(inv), MSGS[-2:]))
from services import print_manager as pm  # noqa: E402

with db(readonly=True) as c:
    check("والطباعة تُفتح عادية", pm.invoice_layout(c, "sale") == "s"
          and pm.invoice_layout(c, "purchase") == "f")

print("── آخر اختيارٍ يعود · والمشتريات وحدها")
common._prefs().clear() if hasattr(common, "_prefs") else None
s2 = make(ss.SalesScreen)
check("شاشة مبيعات جديدة: «عادية» محفوظة", s2.is_simple_kind()
      and shown(s2) == [s2.barcode, s2.line_reg, s2.line_wage])
p = make(PurchaseInvoicesScreen)
check("المشتريات باختيارها هي (تفصيلية كما كانت)",
      not p.is_simple_kind() and len(shown(p)) == 11)
p.inv_layout.b_simple.click()
app.processEvents()
check("والمشتريات «عادية» حين تُختار",
      shown(p) == [p.barcode, p.line_reg, p.line_wage]
      and cols(p) == list(p.SIMPLE_COLS), cols(p))
common._prefs().clear() if hasattr(common, "_prefs") else None
p2 = make(PurchaseInvoicesScreen)
check("وتعود محفوظة", p2.is_simple_kind())
p2.inv_layout.b_full.click()
app.processEvents()
check("والعودة إلى «تفصيلية» تُظهر كل شيء", len(shown(p2)) == 11
      and len(cols(p2)) == len(p2.COLS))
if OUT:
    p.grab().save(f"{OUT}/pur_simple.png")

errs = [m for m in MSGS if m.startswith("ERR")]
check("لا أخطاء", not errs, errs)
print(f"\n{len(OK)} ✔ · {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
