# -*- coding: utf-8 -*-
"""الوارد من التصنيع: «نوع الإدخال: عادي · تفصيلي» (5.12.100).

    python3 tools/check_supply_entry_kind.py [مجلد_الصور]

طلب صاحب النظام: «في شاشة الوارد من التصنيع سوِّ نوع الإدخال عادي أو
تفصيلي — العادي يكون الباركود والوزن فقط، والوزن يُعتبر الوزن المقيد»،
وآخر اختيارٍ يُحفظ.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="supkind_")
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
from services import karat_view as kv  # noqa: E402
import ui.production_screen as ps  # noqa: E402
import ui.widgets.common as common  # noqa: E402

OK, BAD, MSGS, DLG = [], [], [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


ps.err = lambda _w, m, *a, **k: MSGS.append(f"ERR {m}")
ps.ask = lambda *a, **k: True
ps.confirm_post = lambda *a, **k: True
ps.posted = lambda _w, m, *a, **k: MSGS.append(f"OK {m}")
common.err = ps.err


def _dlg(self):
    DLG.append([x.text() for x in self.findChildren(QtWidgets.QLabel)
                if not x.isHidden()])
    return 0


QtWidgets.QDialog.exec_ = _dlg
USER = {"id": 1, "username": "admin", "role": "admin", "full_name": "admin"}


def make():
    w = ps.ProductionScreen(USER)
    w.resize(1366, 860)
    w.show()
    app.processEvents()
    return w


def shown(w):
    return [lab for lab, wid, _s, cap in w._entry_cols
            if wid.isVisibleTo(w) and cap.isVisibleTo(w)]


def cols(w):
    return [w.COLS[c] for c in range(w.grid.columnCount())
            if not w.grid.isColumnHidden(c)]


print("— الافتراضي «تفصيلي» كما كان")
s = make()
check("«تفصيلي» مختارٌ أول مرة", s.b_detail.isChecked() and not s.is_normal())
check("وكل خانات السطر ظاهرة (11 خانة)", len(shown(s)) == 11, shown(s))
w_detail = s.wo_no.width()
if OUT:
    s.grab().save(f"{OUT}/sup_detail.png")

print("— «عادي»: الباركود والوزن فقط")
s.model_no.setEditText("A12")              # موديلٌ باقٍ من «تفصيلي»
s.small.setValue(3)
s.b_normal.setChecked(True)
app.processEvents()
check("الظاهر: الباركود و«الوزن» فقط",
      shown(s) == ["الباركود", "الذهب"]
      and s._entry_cols[2][3].text() == "الوزن", shown(s))
check("والمكوّنات المخفيّة صُفّرت (لا يُضاف شيءٌ صامت)",
      s.small.value() == 0 and s.big.value() == 0
      and s.diamond.value() == 0 and s.notes.text() == "")
check("وعرض خانة الرقم لم يتمدّد", abs(s.wo_no.width() - w_detail) <= 12,
      (w_detail, s.wo_no.width()))
with db(readonly=True) as c:
    pref = c.execute("SELECT value FROM app_settings WHERE key=?",
                     (ps.ENTRY_KIND_PREF,)).fetchone()
check("الاختيار محفوظ", pref and pref[0] == "normal", pref)
s.wo_no.setText("N-1")
s.gold.setValue(12.5)
check("Enter: يُضاف السطر بعد الوزن مباشرة (السلسلة تتخطّى المخفيّ)",
      s._add_from_enter() is s.wo_no and len(s.batch) == 1, MSGS[-1:])
b = s.batch[0]
check("السطر: الوزن = الوزن المقيد · بلا فصوص/أحجار/ماس/ملاحظة",
      b["gold"] == 12.5 and b["small_stones"] == 0 and b["big_stones"] == 0
      and b["diamond"] == 0 and b["notes"] == ""
      and b["karat"] == kv.active(), b)
check("والموديل الباقي في الخانة المخفيّة لا يلتصق بالطقم",
      (b["model_no"] or "") == "", b["model_no"])
check("الجدول: الباركود والوزن فقط — بكلمة «الوزن» (5.12.106)",
      cols(s) == ["", "الباركود", "الوزن المقيد"]
      and s.grid.horizontalHeaderItem(
          s.COLS.index("الوزن المقيد")).text() == "الوزن"
      and "المقيد" not in s.totals.text(), (cols(s), s.totals.text()))
s.wo_no.setText("N-2")
s.gold.setValue(0)
check("وزنٌ فارغ يُرفض", not s.add_row() and "أدخل الوزن" in MSGS[-1],
      MSGS[-1:])
s.gold.setValue(7.25)
s.add_row()
s.edit_row(0)
check("تعديل السطر في «عادي»: الرقم والوزن فقط",
      DLG and DLG[-1] == ["الباركود:", "الوزن:"], DLG[-1:])
if OUT:
    s.grab().save(f"{OUT}/sup_normal.png")

print("— الترحيل: الوزن هو المقيد")
s.post_batch()
app.processEvents()
with db(readonly=True) as c:
    r = {x["work_order_no"]: x for x in c.execute(
        "SELECT work_order_no, registered_weight, small_stones, big_stones,"
        " status FROM work_orders WHERE work_order_no IN ('N-1','N-2')")}
check("رُحّلت الدفعة", MSGS and MSGS[-1].startswith("OK"), MSGS[-1:])
check("N-1: الوزن المقيد 12.5 = الذهب، بلا مكوّنات",
      r.get("N-1") and abs(r["N-1"]["registered_weight"]
                           - kv.store(12.5, kv.active())) < 1e-6
      and r["N-1"]["small_stones"] == 0 and r["N-1"]["big_stones"] == 0,
      dict(r.get("N-1") or {}))
check("N-2: الوزن المقيد 7.25", r.get("N-2") and abs(
    r["N-2"]["registered_weight"] - kv.store(7.25, kv.active())) < 1e-6)

print("— آخر اختيارٍ يعود عند فتح الشاشة")
common._prefs().clear() if hasattr(common, "_prefs") else None
s2 = make()
check("«عادي» يعود محفوظاً", s2.is_normal() and shown(s2) == [
    "الباركود", "الذهب"], shown(s2))
s2.b_detail.setChecked(True)
app.processEvents()
check("والعودة إلى «تفصيلي» تُظهر السطر كاملاً وعنوان «الذهب»",
      len(shown(s2)) == 11 and s2._entry_cols[2][3].text() == "الذهب")
s2.model_no.setEditText("B7")
s2.wo_no.setText("D-1")
s2.gold.setValue(5)
s2.small.setValue(1)
s2.add_row()
check("«تفصيلي» كما كان: الموديل والفصوص محفوظة",
      s2.batch and s2.batch[0]["model_no"] == "B7"
      and s2.batch[0]["small_stones"] == 1, s2.batch[:1])
s2.b_normal.setChecked(True)
app.processEvents()
check("سطرٌ تفصيليٌّ في الدفعة ثم «عادي»: الأعمدة كلها تبقى ظاهرة",
      len(cols(s2)) == len(s2.COLS), cols(s2))
s2.edit_row(0)
check("وتعديله يفتح السطر كاملاً", DLG and "الفصوص:" in DLG[-1], DLG[-1:])

errs = [m for m in MSGS if m.startswith("ERR") and "أدخل الوزن" not in m]
check("لا أخطاء", not errs, errs)
print(f"\n{len(OK)} ✔ · {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
