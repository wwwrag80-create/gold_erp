# -*- coding: utf-8 -*-
"""الواجهة الفنية كاملةً (5.12.148): البرواز والجداول في كل شاشة.

    python3 tools/check_art_frame.py

من النافذة نفسها: «فنية» تلبس النافذة وجداولها وأشجارها ونوافذها البرواز
والرخام، لا تمدّ الشاشة ولا تقصّ صفّاً، والتمرير يرسم ما يرسمه الرسم الكامل
نقطةً بنقطة — و«عادية» تعيد كل شيءٍ كما كان قبلها بكسلاً ببكسل.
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
T = tempfile.mkdtemp(prefix="artf_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
from ui import styles, theme  # noqa: E402

styles.apply(app)
from ui import kit  # noqa: E402

kit.message = lambda *a, **k: "ok"
from ui.main_window import MainWindow  # noqa: E402
from ui.widgets import art_frame as AF, art_strip  # noqa: E402
from ui.widgets.common import fill, make_table  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def pump(s=.05):
    end = time.time() + s
    while time.time() < end:
        app.processEvents()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        time.sleep(.005)


def img(w):
    return w.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)


def diff(a, b):
    """عدد النقاط المختلفة (صفرٌ = الصورتان واحدة)."""
    if a.size() != b.size():
        return (a.width(), a.height(), b.width(), b.height())
    if a == b:
        return 0
    n = 0
    for y in range(a.height()):
        p = a.constScanLine(y)
        q = b.constScanLine(y)
        p.setsize(a.bytesPerLine())
        q.setsize(b.bytesPerLine())
        if bytes(p) != bytes(q):
            n += 1
    return f"{n} سطر"


art_strip.set_art(False)
w = MainWindow({"id": 1, "username": "admin", "full_name": "م",
                "role": "admin", "role_local": "accountant"})
w.resize(1366, 768)
w.show()
pump(1)

print("── الصور ──")
for n in ("mould", "rod", "crest"):
    check(f"صورة «{n}» في البرنامج", AF._asset(n) is not None)
u = AF.publish("jadeart_probe.png", AF.mould(AF.BAND, 1.0))
got = QtGui.QImage(u)
check("صور التنسيق تُقرأ من الذاكرة (لا ملفّات على القرص)",
      not got.isNull() and got.width() == 12 * AF.BAND, u)

print("── «عادية»: لا شيء من هذا ──")
# الشاشات التي تغطّي كل نوع: لوحة · شجرة · فاتورة · سندات · جدولٌ بورقته
ROWS = (2, 7, 12, 20, 35, 42)


def shoot():
    out = {}
    for r in ROWS:
        w.switch(r)
        pump(.35)
        f = w.focusWidget()
        if f is not None:
            f.clearFocus()
        pump(.05)
        out[r] = img(w.stack.currentWidget())
    return out


shoot()                          # كل شاشةٍ بُنيت وحُمّلت
before = shoot()
qss = app.styleSheet()
check("النمط بلا أثرٍ للفنية", "jadeart" not in qss and not AF.on())
check("لا برواز على النافذة", getattr(w, "_art_frame", None) is None)
check("هامش النافذة صفر", w.contentsMargins().left() == 0)

print("── «فنية» ──")
size = w.size()
t0 = time.perf_counter()
w._set_art(True)
app.processEvents()
took = time.perf_counter() - t0
pump(.6)
check("التبديل في لحظته", took < 6, f"{took:.1f} ث")
check("النافذة بمقاسها — لا تمدّد", w.size() == size, w.size())
check("برواز النافذة ظاهر وتاجه", w._art_frame.isVisible()
      and w._art_frame.crest)
check("البرواز لا يأخذ نقرة", w._art_frame.testAttribute(
    QtCore.Qt.WA_TransparentForMouseEvents))
check("البرواز لا يغطّي ما داخله",
      not w._art_frame.mask().contains(w.rect().center()))
check("النمط فيه البرواز والرخام", "jadeart_mould" in app.styleSheet()
      and "jadeart_strip" in app.styleSheet())
art = shoot()
for r in ROWS:
    a, b = art[r], before[r]
    check(f"الشاشة {r}: لبست الفنية ولم تتمدّد",
          a != b and abs(a.width() - b.width()) <= 2 * AF.WINDOW
          and a.width() <= b.width(), (a.size(), b.size()))
w.resize(1100, 700)
pump(.3)
check("البرواز يتبع مقاس النافذة", w._art_frame.size() == w.size())
w.resize(1366, 768)
pump(.3)

print("── الجداول ──")
box = QtWidgets.QWidget()
box.resize(900, 420)
lay = QtWidgets.QVBoxLayout(box)
t = make_table(["الاسم", "الوزن", "النقد", "البيان"])
fill(t, ["الاسم", "الوزن", "النقد", "البيان"],
     [[f"حساب {i}", f"{i}.25", f"{i * 7}.00", "—"] for i in range(80)])
lay.addWidget(t)
box.show()
pump(.4)
b = AF.BAND
vp = t.viewport()
o = vp.mapTo(t, QtCore.QPoint(0, 0))
hd = t.horizontalHeader()
check("الجدول داخل بروازه من الجهات الأربع",
      o.x() >= b - 1 and t.height() - o.y() - vp.height() >= b - 1
      and hd.mapTo(t, QtCore.QPoint(0, 0)).y() >= b - 1,
      (o.x(), o.y(), vp.width(), t.width()))
ti = img(t)


def dark(c):
    return QtGui.QColor(c).lightness() < 90


check("إطارٌ داكن على الحواف", all(dark(ti.pixel(x, y)) for x, y in (
    (4, 210), (ti.width() - 5, 210), (450, 4), (450, ti.height() - 5))))
hi = img(hd)
check("رأس الجدول رخامٌ داكن", sum(dark(hi.pixel(x, 6)) for x in range(
    0, hi.width(), 9)) > hi.width() / 9 * .7)
xs = AF.edges(hd, hd.viewport().width())
check("قضيبٌ بين كل عمودين", len(xs) == 3, xs)
gold = 0
for x in xs:
    col = [QtGui.QColor(hi.pixel(x + d, y)) for d in (-1, 0, 1)
           for y in range(4, hi.height() - 4)]
    gold += max(c.saturation() * (c.value() > 150) for c in col) > 70
check("والقضيب ذهبي", gold == 3, gold)

print("── التمرير يساوي الرسم الكامل ──")


def screen(wid):
    """ما على الشاشة فعلاً (بعد التمرير) — لا رسمٌ جديد."""
    return app.primaryScreen().grabWindow(wid.winId()).toImage() \
        .convertToFormat(QtGui.QImage.Format_RGB32)


for v in (3, 7, 26, 25, 60):
    t.verticalScrollBar().setValue(v)
    pump(.12)
a = screen(box)
check("صورة الشاشة تُقرأ", a.width() == box.width(), a.size())
t.viewport().update()
t.horizontalHeader().viewport().update()
pump(.2)
check("لا أثر يبقى بعد التمرير", diff(a, screen(box)) == 0,
      diff(a, screen(box)))

print("── الأشجار والجداول ذات الورقة الخاصة ──")
tree = AF.TreeWidget()
tree.setHeaderLabels(["الحساب", "الكود"])
for i in range(30):
    QtWidgets.QTreeWidgetItem(tree, [f"حساب {i}", str(i)])
own = AF.PlainTable(3, 2)
AF.own_style(own, "QHeaderView::section{background:#F3EAD3;color:#5A4318}")
AF.fit_height(own, 160)
for x in (tree, own):
    lay.addWidget(x)
box.resize(900, 900)
pump(.3)
check("شجرةٌ برأس الرخام", isinstance(tree.header(), AF.Header)
      and dark(img(tree.header()).pixel(30, 6)))
check("جدولٌ له ورقته يلبس الرخام", dark(
    img(own.horizontalHeader()).pixel(30, 6)))
check("جدولٌ على قدر صفوفه زِيد عرضَ بروازه", own.height() == 160 + 2 * b,
      own.height())

print("── النوافذ التي تُفتح ──")
d = QtWidgets.QDialog(w)
QtWidgets.QVBoxLayout(d).addWidget(QtWidgets.QLabel("نافذة"))
d.resize(300, 200)
d.show()
pump(.2)
check("النافذة تلبس البرواز", getattr(d, "_art_frame", None) is not None
      and d._art_frame.isVisible())
m = d.contentsMargins().left() + d.layout().contentsMargins().left()
check("ومحتواها بعيدٌ عنه", m >= AF.DIALOG + 4, m)
d.close()
if kit.ACTIVE:
    msg = kit.MessageDialog(w, "تنبيه", "تم حفظ السند بنجاح", "info",
                            (("ok", "موافق", "primary"),
                             ("no", "إلغاء", "ghost")))
    msg.show()
    pump(.5)
    mi = img(msg.widget)
    check("رسالة البرنامج بطاقتُها في البرواز",
          msg._art_frame.parentWidget() is msg.widget
          and dark(mi.pixel(mi.width() // 2, 4))
          and dark(mi.pixel(4, mi.height() // 2)))
    if len(sys.argv) > 1:
        msg.grab().save(sys.argv[1])
    msg.close()
fl = QtWidgets.QDialog(w, QtCore.Qt.FramelessWindowHint)
fl.show()
pump(.1)
check("والنافذة بلا إطار (الإشعار) تُترك", not getattr(
    fl, "_art_frame", None))
fl.close()

print("── المظهر الداكن ──")
theme.set_theme("dark")
theme.apply(app)
pump(.4)
check("الداكن له صوره", "jadeart_card_d" in app.styleSheet())
check("صفوف الأشجار تُقرأ في الداكن", all(
    QtGui.QColor(tree.viewport().grab().toImage().pixel(
        4, tree.visualItemRect(tree.topLevelItem(i)).center().y()))
    .lightness() < 110 for i in range(1, 4)))
theme.set_theme("light")
theme.apply(app)
pump(.4)

pump(.2)
check("والعودة إلى الفاتح لا تترك أثراً", all(
    diff(shot, art[r]) == 0 for r, shot in shoot().items()))

print("── العودة إلى «عادية» ──")
kept = QtWidgets.QDialog(w)
QtWidgets.QVBoxLayout(kept).setContentsMargins(0, 0, 0, 0)
kept.resize(320, 210)
kept.show()
pump(.1)
wide = kept.width()
kept.hide()
w._set_art(False)
pump(.6)
check("النمط عاد كما كان حرفاً بحرف", app.styleSheet() == qss)
check("النافذة بلا برواز ولا هامش", getattr(w, "_art_frame", None) is None
      and w.contentsMargins().left() == 0)
check("جدولٌ على قدر صفوفه عاد لارتفاعه", own.height() == 160, own.height())
check("وورقته كما كتبتها شاشته", "Header" in own.styleSheet()
      and "transparent" not in own.styleSheet())
d2 = QtWidgets.QDialog(w)
d2.show()
pump(.1)
check("النوافذ تُفتح بلا برواز", getattr(d2, "_art_frame", None) is None)
d2.close()
kept.show()
pump(.1)
check("ونافذةٌ لبسته تعود لمقاسها", wide > 320 and kept.width() == 320
      and kept.contentsMargins().left() == 0, (wide, kept.width()))
kept.close()
after = shoot()
for r in ROWS:
    n = diff(after[r], before[r])
    check(f"الشاشة {r} كما كانت نقطةً بنقطة", n == 0, n)

print(f"\n══ الواجهة الفنية: {len(OK)} ✔ · {len(BAD)} ✘ ══")
sys.stdout.flush()
os._exit(1 if BAD else 0)
