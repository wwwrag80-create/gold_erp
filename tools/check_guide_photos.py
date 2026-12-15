"""دليل الموديلات بوجهين (دليل · صور) + التاريخ بعد منتصف الليل (5.12.47).

    python3 tools/check_guide_photos.py [مجلدٌ لحفظ لقطة الشاشة]

* «🖼 صور»: بطاقة لكل موديلٍ بصورته وبالمرشّحات نفسها (العرض · أحجار فقط ·
  البحث)، و4/5/6 في الصف، والنقر يفتح الموديل في «📋 دليل» موسَّعاً.
* التاريخ: خانة «اليوم» تنتقل وحدها إلى اليوم الجديد بعد الساعة 12 — إلا ما
  غيّره المستخدم، أو مستنداً مفتوحاً للتعديل، أو خانةً داخل نافذة حوار.
"""
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="guide_photos_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["GOLD_ERP_DATA_DIR"] = str(T)
SHOT = sys.argv[1] if len(sys.argv) > 1 else ""

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import config  # noqa: E402

config.DB_PATH = T / "data" / "gold_erp.db"
config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
from database.database import create_tables, db, migrate_schema  # noqa: E402

create_tables()
migrate_schema()
from models import models_catalog as mc  # noqa: E402

WOS = [("W1", "16091", "in_stock", 20.96, 0, 0), ("W2", "16064", "in_stock",
                                                    20.75, 1, 0.5),
       ("W3", "16064", "sold", 21.0, 1, 0.5), ("W4", "A9", "in_stock", 7, 0, 0),
       ("W5", "A9", "in_stock", 7.52, 0, 0), ("W6", "15988", "sold", 31.34,
                                                0, 0)]
with db() as conn:
    for wo, m, st, g, big, sad in WOS:
        conn.execute(
            "INSERT INTO work_orders(work_order_no, model_no, status,"
            " gross_weight, gold_weight, big_stones, stones_after_discount,"
            " registered_weight, remaining_weight) VALUES(?,?,?,?,?,?,?,?,?)",
            (wo, m, st, g + big, g, big, sad, g + sad, g + sad))

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setLayoutDirection(QtCore.Qt.RightToLeft)
try:
    from ui import styles
    styles.apply(app)
except Exception:
    pass
d = mc.images_dir()
for i, m in enumerate(("16091", "16064", "A9")):
    img = QtGui.QImage(600, 450, QtGui.QImage.Format_RGB32)
    img.fill(QtGui.QColor("#FFFFFF"))
    p = QtGui.QPainter(img)
    p.setPen(QtGui.QPen(QtGui.QColor("#555"), 6))
    p.drawEllipse(120 + i * 20, 60, 360, 320)
    p.drawLine(300, 380, 300, 440)
    p.end()
    img.save(str(d / f"{mc._safe_name(m)}.png"), "PNG")
mc._IDX["key"] = None

import ui.models_screen as ms  # noqa: E402

scr = ms.ModelsScreen({"username": "t", "role": "admin"})
scr.resize(1300, 820)
scr.show()
app.processEvents()
print("── 1) الوجهان")
check("زرّا «📋 دليل» و«🖼 صور» — والدليل هو الافتراضي",
      scr.btn_vguide.isChecked() and not scr.btn_vphotos.isChecked()
      and scr.stack.currentWidget() is scr.tree)
scr.btn_vphotos.click()
app.processEvents()
check("«صور» تقلب الشاشة إلى البطاقات وتخفي «توسيع الكل»",
      scr.stack.currentWidget() is scr.grid and scr.btn_fold.isHidden())
check("بطاقة لكل موديل", sorted(scr.grid.models()) ==
      sorted(["16091", "16064", "A9", "15988"]), scr.grid.models())
deadline = time.time() + 10
while time.time() < deadline and len(scr.grid.pix) < 4:
    app.processEvents()
    time.sleep(0.05)
check("الصور تُحمَّل في الخلفية (وموديلٌ بلا صورة: «لا صورة»)",
      not scr.grid.pix["16091"].isNull() and scr.grid.pix["15988"].isNull(),
      {k: v.isNull() for k, v in scr.grid.pix.items()})
scr.view_mode.setCurrentIndex(scr.view_mode.findData("in_stock"))
app.processEvents()
cards = {scr.grid.view.item(i).data(QtCore.Qt.UserRole)["model"]:
         scr.grid.view.item(i).data(QtCore.Qt.UserRole)
         for i in range(scr.grid.view.count())}
check("«المتاح للبيع»: بطاقات المتاح وحدها وفيها «بالخزنة n · الوزن»",
      set(cards) == {"16091", "16064", "A9"}
      and cards["A9"]["pill"] == "بالخزنة 2 · 14.52"
      and cards["A9"]["n"] == 2, cards)
if SHOT:
    for _ in range(20):
        app.processEvents()
        time.sleep(0.03)
    scr.grab().save(str(pathlib.Path(SHOT) / "guide_photos.png"))
scr.sort_mode.setCurrentIndex(scr.sort_mode.findData("stones"))
app.processEvents()
check("«💎 أحجار فقط» تسري على البطاقات أيضاً", scr.grid.models() == ["16064"],
      scr.grid.models())
scr.sort_mode.setCurrentIndex(scr.sort_mode.findData("az"))
scr.view_mode.setCurrentIndex(scr.view_mode.findData("all"))
app.processEvents()
scr.search.setText("A9")
scr.apply_filter("A9")
app.processEvents()
check("البحث يُرشّح البطاقات", scr.grid.models() == ["A9"], scr.grid.models())
scr.search.setText("")
scr.apply_filter("")
w4 = scr.grid.cell_size().width()
scr.grid.col_btns[6].click()
app.processEvents()
check("«6 في الصف»: بطاقات أصغر، ويُحفظ الاختيار",
      scr.grid.cell_size().width() < w4 and scr.grid.cols == 6
      and ms.load_pref("models_grid_cols", "") == "6")
check("ويُحفظ الوجه المختار", ms.load_pref("models_face", "") == "photos")
import ui.models_grid as mg  # noqa: E402

SHOWN = []
mg.ModelDetailsDialog.exec_ = lambda self: SHOWN.append(self) or 0
it = [scr.grid.view.item(i) for i in range(scr.grid.view.count())
      if scr.grid.view.item(i).data(QtCore.Qt.UserRole)["model"] == "A9"][0]
scr.grid.view.itemClicked.emit(it)
app.processEvents()
dlg = SHOWN[-1] if SHOWN else None
check("النقر على البطاقة: نافذة تفاصيل فوق الصور (لا انتقال إلى الدليل)",
      dlg is not None and dlg.model == "A9"
      and scr.stack.currentWidget() is scr.grid)
rows = [[dlg.table.item(r, c).text() for c in range(4)]
        for r in range(dlg.table.rowCount())] if dlg else []
check("فيها أرقام التشغيل ووزنها ومكانها", sorted(r[0] for r in rows)
      == ["W4", "W5"] and all(r[2] == "بالخزنة" for r in rows)
      and {r[1] for r in rows} == {"7.00", "7.52"}, rows)
check("وصورته الكبيرة", dlg is not None and dlg.img.pixmap() is not None
      and not dlg.img.pixmap().isNull())
OPENED = []
scr._open_wo_movement = lambda wo: OPENED.append(wo)
dlg.on_wo = scr._open_wo_movement
dlg._open_wo(0)
check("النقر المزدوج على رقم: يفتحه في «حركة الطقم»", OPENED
      and OPENED[0] in ("W4", "W5"), OPENED)
scr.open_model_card("A9")
SHOWN[-1]._guide()
app.processEvents()
cur = scr.tree.currentIndex()
check("«📋 فتح في الدليل» (اختياري): الموديل موسَّعٌ بأطقمه",
      scr.stack.currentWidget() is scr.tree and cur.isValid()
      and cur.data(QtCore.Qt.UserRole)[1] == "A9"
      and scr.tree.isExpanded(cur))
if SHOT:
    scr.set_face("photos")
    d2 = scr.open_model_card("16064")
    d2.show()
    for _ in range(10):
        app.processEvents()
        time.sleep(0.03)
    d2.grab().save(str(pathlib.Path(SHOT) / "model_card.png"))

print("── 2) التاريخ بعد منتصف الليل")
from ui.widgets import common as cm  # noqa: E402

today = QtCore.QDate.currentDate()
tomorrow = today.addDays(1)
host = QtWidgets.QWidget()
a = cm.date_edit()
a.setParent(host)
b = cm.date_edit()
b.setParent(host)
b.setDate(today.addDays(-3))                 # غيّرها المستخدم


class Editing(QtWidgets.QWidget):
    is_editing = True


ed = Editing()
c = cm.date_edit()
c.setParent(ed)
dlg = QtWidgets.QDialog()
e = cm.date_edit()
e.setParent(dlg)
real = cm._default_qdate
cm._ROLL["day"] = today
cm._default_qdate = lambda: tomorrow
n = cm.roll_dates(tomorrow)
cm._default_qdate = real
check("خانة «اليوم» تنتقل وحدها إلى اليوم الجديد", a.date() == tomorrow,
      a.date().toString())
check("خانةٌ غيّرها المستخدم لا تُمسّ", b.date() == today.addDays(-3))
check("مستندٌ مفتوحٌ للتعديل لا يتغيّر تاريخه", c.date() == today)
check("خانةٌ داخل نافذة حوار لا تُمسّ", e.date() == today)
check("مرةً واحدة في اليوم (وتاريخ «إلى» في الشاشات المفتوحة يتبع أيضاً)",
      n >= 1 and cm.roll_dates(tomorrow) == 0, n)
check("مؤقّت المراقبة يعمل", cm._ROLL["timer"] is not None
      and cm._ROLL["timer"].isActive())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
