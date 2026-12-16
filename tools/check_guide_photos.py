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
# 5.12.50: نقرةٌ واحدة على الصورة تحدّدها فقط؛ والتفاصيل بنقرتين على
# الصورة أو بنقرةٍ واحدة على زرّ «📋 التفاصيل» في البطاقة
from PyQt5.QtTest import QTest  # noqa: E402

vp = scr.grid.view.viewport()
scr.grid.view.scrollToItem(it)
app.processEvents()
vr = scr.grid.view.visualItemRect(it)
img_pt = QtCore.QPoint(vr.center().x(), vr.top() + 40)
br, _t, _f = mg._CardDelegate.details_rect(
    vr, scr.grid.view.font(), it.data(QtCore.Qt.UserRole)["n"])
QTest.mouseClick(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, img_pt)
for _ in range(5):
    app.processEvents()
check("نقرةٌ واحدة على الصورة: لا تفتح التفاصيل (تحدّدها فقط)",
      not SHOWN, len(SHOWN))
QTest.mouseClick(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier,
                 br.center())
for _ in range(5):
    app.processEvents()
check("نقرةٌ واحدة على «📋 التفاصيل»: تفتح التفاصيل",
      len(SHOWN) == 1 and SHOWN[-1].model == "A9", len(SHOWN))
QTest.mouseDClick(vp, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, img_pt)
for _ in range(5):
    app.processEvents()
dlg = SHOWN[-1] if SHOWN else None
check("نقرتان على الصورة: نافذة تفاصيل فوق الصور (لا انتقال إلى الدليل)",
      len(SHOWN) == 2 and dlg.model == "A9"
      and scr.stack.currentWidget() is scr.grid, len(SHOWN))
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

print("── 1أ) إضافة الصور ووضع الصور (5.12.52)")
NEW_IMG = T / "new_15988.png"
_im = QtGui.QImage(300, 220, QtGui.QImage.Format_RGB32)
_im.fill(QtGui.QColor("#5d6d7e"))
_im.save(str(NEW_IMG), "PNG")
NEW_IMG2 = T / "new2_15988.png"
_im.fill(QtGui.QColor("#a04000"))
_im.save(str(NEW_IMG2), "PNG")
ms.info = lambda *a, **k: None
ms.err = lambda *a, **k: print("   (err)", a[1:])
scr._enhance = lambda m: ""
QtWidgets.QFileDialog.getOpenFileName = staticmethod(
    lambda *a, **k: (str(NEW_IMG), ""))


def _wait_pix(model, cond, secs=8):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        pm_ = scr.grid.pix.get(model)
        if pm_ is not None and cond(pm_):
            return pm_
        time.sleep(0.05)
    return scr.grid.pix.get(model)


scr.set_face("photos")
_wait_pix("15988", lambda p: True)
check("قبلها: الموديل 15988 «لا صورة» في وضع الصور",
      scr.grid.pix.get("15988") is not None
      and scr.grid.pix["15988"].isNull())
scr.set_face("guide")
app.processEvents()
check("إضافة الصورة من الدليل تنجح", scr.add_image("15988") is True
      and mc.image_path("15988") is not None)
scr.set_face("photos")
p1 = _wait_pix("15988", lambda p: not p.isNull())
check("وتظهر في وضع الصور فوراً (لا «لا صورة» القديمة)",
      p1 is not None and not p1.isNull())
c1 = p1.toImage().pixelColor(p1.width() // 2, p1.height() // 2).name() \
    if p1 is not None and not p1.isNull() else ""
# صورةٌ استُبدلت من خارج الشاشة (شاشة المبيعات أو الرابط): تُقرأ ثانيةً
time.sleep(0.02)
mc.set_image("15988", str(NEW_IMG2), "t")
mc._IDX["key"] = None
scr.set_face("guide")
scr.set_face("photos")
p2 = _wait_pix("15988", lambda p: not p.isNull() and p.toImage().pixelColor(
    p.width() // 2, p.height() // 2).name() != c1)
c2 = p2.toImage().pixelColor(p2.width() // 2, p2.height() // 2).name() \
    if p2 is not None and not p2.isNull() else ""
check("وصورةٌ استُبدلت من شاشةٍ أخرى: تتجدّد في وضع الصور",
      c1 and c2 and c1 != c2, (c1, c2))

ACTS = []
_orig_exec = QtWidgets.QMenu.exec_
QtWidgets.QMenu.exec_ = lambda self, *a, **k: ACTS.append(
    [x.text() for x in self.actions() if x.text()])
EMIT = []
scr.grid.model_menu.connect(lambda m, p: EMIT.append(m))
it88 = [scr.grid.view.item(i) for i in range(scr.grid.view.count())
        if scr.grid.view.item(i).data(QtCore.Qt.UserRole)["model"]
        == "15988"][0]
scr.grid.view.scrollToItem(it88)
app.processEvents()
scr.grid._ctx(scr.grid.view.visualItemRect(it88).center())
app.processEvents()
check("الزر الأيمن على بطاقة: قائمة لموديلها",
      "15988" in EMIT and ACTS, (EMIT, ACTS))
acts = ACTS[-1] if ACTS else []
check("فيها «➕ إضافة/استبدال الصورة» كما في الدليل · و«📋 التفاصيل»",
      "➕ إضافة/استبدال الصورة" in acts and "📋 التفاصيل" in acts
      and "🗑 حذف الصورة" in acts and any("استوديو" in a for a in acts),
      acts)
QtWidgets.QMenu.exec_ = _orig_exec
check("تلميح البطاقة يدلّ على الزر الأيمن",
      "الزر الأيمن" in it88.toolTip(), it88.toolTip())

mc.remove_image("15988")
mc._IDX["key"] = None
scr._images_changed("15988")
SHOWN.clear()
dlg88 = scr.open_model_card("15988")
check("نافذة التفاصيل لموديلٍ بلا صورة: زرّ «➕ إضافة صورة»",
      dlg88 is not None and not dlg88.btn_add_img.isHidden()
      and dlg88.btn_add_img.text() == "➕ إضافة صورة",
      dlg88 and dlg88.btn_add_img.text())
dlg88._add_image()
app.processEvents()
check("ومنه تُضاف — فتظهر في النافذة وتصير «🖼 تغيير الصورة»",
      mc.image_path("15988") is not None
      and dlg88.img.pixmap() is not None and not dlg88.img.pixmap().isNull()
      and dlg88.btn_add_img.text() == "🖼 تغيير الصورة")
p3 = _wait_pix("15988", lambda p: not p.isNull())
check("وتظهر في بطاقته خلفها", p3 is not None and not p3.isNull())

print("── 1ب) الترتيب: الأوامر في الشريط العلوي والصور أكبر (5.12.50)")
tw = scr.title_widgets()
check("«📋 دليل · 🖼 صور» تُعرض بجوار اسم الشاشة (title_widgets)",
      tw == [scr.face_box] and scr.btn_vguide.parent() is scr.face_box
      and scr.btn_vphotos.parent() is scr.face_box)
check("«طباعة · الطلبات · رابط المدير · 🪄» بجوار «رجوع» (toolbar_widgets)",
      scr.toolbar_widgets() == [scr.btn_print_menu, scr.btn_orders,
                                scr.btn_link, scr.btn_cutout])
check("ولا يبقى في الشاشة صفٌّ لها",
      not any(scr.isAncestorOf(w) for w in scr.toolbar_widgets() + tw))
scr.set_face("photos")
app.processEvents()
check("«الصور في الصف» في صفّ المرشّحات مع الصور وحدها",
      scr.isAncestorOf(scr.grid.top_bar) and not scr.grid.top_bar.isHidden()
      and scr.grid.top_bar.parent() is not scr.grid)
scr.set_face("guide")
app.processEvents()
check("ويختفي في الدليل", scr.grid.top_bar.isHidden())
check("سطر التاريخ مخفيّ حتى يُختار «البضاعة الواردة بتاريخ»",
      scr.date_box.isHidden() and scr.isAncestorOf(scr.by_date))
scr.by_date.setChecked(True)
app.processEvents()
check("ويظهر حين يُختار", not scr.date_box.isHidden())
scr.by_date.setChecked(False)
app.processEvents()
check("الملخّص أسفل الشاشة أصغر (≤ 70 بكسلاً)",
      scr.summary.sizeHint().height() <= 70, scr.summary.sizeHint().height())

print("── 1ج) في النافذة الرئيسية")
from ui import main_window as mwin  # noqa: E402

mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
win = mwin.MainWindow({"id": 1, "username": "admin", "full_name": "المدير",
                       "role": "admin", "role_local": "accountant"})
win.resize(1366, 768)
win.show()
for _ in range(10):
    app.processEvents()
win.goto_by_name("دليل الموديلات")
for _ in range(20):
    app.processEvents()
    time.sleep(0.02)
real = getattr(win.screens[win._index_of("دليل الموديلات")], "real", None)
check("الوجهان بجوار اسم الشاشة في الشريط العلوي",
      real is not None and real.face_box.parent() is win.title_tools
      and win.title_tools.isVisible())
check("والأوامر بجوار «رجوع»",
      real is not None and real.btn_link.parent() is win.screen_tools
      and real.btn_orders.parent() is win.screen_tools
      and real.btn_print_menu.parent() is win.screen_tools
      and win.screen_tools.isVisible())
x_title = win.crumb.mapTo(win, QtCore.QPoint(0, 0)).x()
x_face = real.face_box.mapTo(win, QtCore.QPoint(0, 0)).x()
x_back = win.btn_close.mapTo(win, QtCore.QPoint(0, 0)).x()
x_link = real.btn_link.mapTo(win, QtCore.QPoint(0, 0)).x()
check("الترتيب من اليمين: الاسم ثم الوجهان … ثم الأوامر ثم «رجوع»",
      x_title > x_face > x_link > x_back, (x_title, x_face, x_link, x_back))
win._close_screen()
for _ in range(10):
    app.processEvents()
check("وعند الرجوع تختفي من الشريط العلوي",
      win.title_tools.isHidden() and real.face_box.parent() is not
      win.title_tools)
win.close()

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
