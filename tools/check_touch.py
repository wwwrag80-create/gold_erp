# -*- coding: utf-8 -*-
"""اللمس بالإصبع (5.12.97): سحبٌ يمرّر · نقرة · نقرتان · ضغطةٌ مطوّلة ·
لوحة المفاتيح ترفع الخانة — والفأرة كما هي.

أحداث اللمس هنا هي نفسها التي يرسلها ويندوز إلى Qt (من `QWindowSystemInterface`)
لا نداءاتٌ على دوالّنا.
"""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["JADEITE_FORCE_TOUCH"] = "1"
os.environ.setdefault("JADEITE_DATA_DIR", tempfile.mkdtemp())
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5 import QtCore, QtGui, QtTest, QtWidgets   # noqa: E402

bad = []


def ck(name, ok, extra=""):
    print(("  ✔ " if ok else "  ✘ ") + name + (f"  [{extra}]" if extra else ""))
    if not ok:
        bad.append(name)


app = QtWidgets.QApplication([])
from services import osk                              # noqa: E402
from ui.widgets import touch                          # noqa: E402

helper = touch.install(app)
ck("يُركَّب على جهازٍ له شاشة لمس", helper is not None and touch.active())

dev = QtGui.QTouchDevice()
dev.setType(QtGui.QTouchDevice.TouchScreen)
dev.setCapabilities(QtGui.QTouchDevice.Position)


def _register(device):
    """Qt يرفض لمساً من جهازٍ غير مسجّل — ويندوز يسجّله، وهنا نسجّله نحن."""
    import ctypes
    import glob
    from PyQt5 import sip
    root = Path(QtCore.__file__).parent / "Qt5"
    names = {"linux": (str(root / "lib" / "libQt5Gui.so.5"),
                       "_ZN22QWindowSystemInterface19registerTouchDevice"
                       "EPK12QTouchDevice")}
    if sys.platform == "win32":
        f = glob.glob(str(root / "bin" / "Qt5Gui.dll"))[0]
        import struct
        q = "PEB" if struct.calcsize("P") == 8 else "PB"
        sym = ("?registerTouchDevice@QWindowSystemInterface@@"
               f"SAX{q}VQTouchDevice@@@Z")
    else:
        f, sym = names["linux"]
    fn = getattr(ctypes.CDLL(f), sym)
    fn.argtypes, fn.restype = [ctypes.c_void_p], None
    fn(sip.unwrapinstance(device))


_register(dev)


def pump(ms=30):
    t = time.time()
    while time.time() - t < ms / 1000.0:
        app.processEvents()
        time.sleep(0.002)


def finger(w, pts, step_ms=10, up=True):
    """إصبعٌ على العنصر `w` يمرّ بالنقاط ثم يُرفع."""
    QtTest.QTest.touchEvent(w, dev).press(0, pts[0], w).commit()
    pump(step_ms)
    for p in pts[1:]:
        QtTest.QTest.touchEvent(w, dev).move(0, p, w).commit()
        pump(step_ms)
    if up:
        QtTest.QTest.touchEvent(w, dev).release(0, pts[-1], w).commit()
        pump(40)


def line(a, b, n=8):
    return [QtCore.QPoint(int(a[0] + (b[0] - a[0]) * i / n),
                          int(a[1] + (b[1] - a[1]) * i / n))
            for i in range(n + 1)]


class Win(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.log = []
        body = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(body)
        self.btn = QtWidgets.QPushButton("زر")
        self.btn.clicked.connect(lambda: self.log.append("click"))
        lay.addWidget(self.btn)
        self.table = QtWidgets.QTableWidget(200, 30)
        self.table.setFixedHeight(260)
        self.table.setEditTriggers(self.table.NoEditTriggers)
        self.table.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(
            lambda p: self.log.append(("menu", self.table.rowAt(p.y()))))
        self.table.cellClicked.connect(
            lambda r, c: self.log.append(("cell", r)))
        self.table.cellDoubleClicked.connect(
            lambda r, c: self.log.append(("dbl", r)))
        for r in range(200):
            self.table.setItem(r, 0, QtWidgets.QTableWidgetItem(str(r)))
        lay.addWidget(self.table)
        self.small = QtWidgets.QTableWidget(2, 2)
        self.small.setFixedHeight(160)
        lay.addWidget(self.small)
        self.combo = QtWidgets.QComboBox()
        self.combo.addItems([f"عميل {i}" for i in range(300)])
        self.combo.setMaxVisibleItems(8)
        lay.addWidget(self.combo)
        for i in range(12):
            lay.addWidget(QtWidgets.QLabel(f"سطر {i}"))
        self.edit = QtWidgets.QLineEdit()
        lay.addWidget(self.edit)
        self.area = QtWidgets.QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setWidget(body)
        c = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(c)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(self.area)
        self.setCentralWidget(c)
        self.resize(600, 520)


w = Win()
w.show()
helper.watch()
pump(100)
vp = w.table.viewport()

print("\n— السحب بالإصبع —")
BOT = vp.height() - 12
finger(vp, line((200, BOT), (200, 15)))
b = w.table.verticalScrollBar()
pump(700)
ck("سحبٌ إلى أعلى ينزل بالجدول", b.value() >= 120, b.value())
ck("ولم يُحسب نقرة ولا تحديداً",
   not w.log and not w.table.selectedIndexes(), w.log)
ck("والشاشة نفسها لم تتحرك", w.area.verticalScrollBar().value() == 0)
v0 = b.value()
finger(vp, line((200, 20), (200, BOT)), step_ms=25)
pump(700)
ck("وسحبٌ إلى أسفل يرجع به", b.value() < v0, (v0, b.value()))
h = w.table.horizontalScrollBar()
h0 = h.value()
finger(vp, line((100, 100), (330, 100)))
pump(600)
ck("وسحبٌ إلى اليمين يكشف الأعمدة اليسرى", h.value() > h0,
   (h0, h.value(), h.maximum()))
col = w.table.columnAt(300)
ck("(الأعمدة التالية ظهرت فعلاً)", col > 0, col)

print("\n— جدولٌ لا يُمرَّر داخل شاشةٍ تُمرَّر —")
s0 = w.area.verticalScrollBar().value()
finger(w.small.viewport(), line((150, 110), (150, 10)))
pump(600)
ck("السحب عليه يمرّر الشاشة", w.area.verticalScrollBar().value() > s0,
   w.area.verticalScrollBar().value())
w.area.verticalScrollBar().setValue(0)
pump(30)

print("\n— النقر —")
w.log.clear()
c = w.btn.rect().center()
finger(w.btn, [c])
pump(60)
ck("نقرة على زر = ضغطة واحدة", w.log == ["click"], w.log)
w.log.clear()
b.setValue(0)
h.setValue(0)
pump(30)
cell = w.table.visualItemRect(w.table.item(2, 0)).center()
pump(500)
finger(vp, [cell])
pump(60)
ck("نقرة على سطر تختاره", ("cell", 2) in w.log
   and w.table.currentRow() == 2, w.log)
pump(500)
w.log.clear()
finger(vp, [cell])
finger(vp, [cell])
pump(80)
ck("نقرتان = نقرٌ مزدوج يفتح السطر", ("dbl", 2) in w.log, w.log)

print("\n— الضغطة المطوّلة —")
pump(500)
w.log.clear()
cell4 = w.table.visualItemRect(w.table.item(4, 0)).center()
QtTest.QTest.touchEvent(vp, dev).press(0, cell4, vp).commit()
pump(touch.HOLD_MS + 120)
ck("تفتح قائمة النقر الأيمن على السطر نفسه",
   [x for x in w.log if x[0] == "menu"] == [("menu", 4)], w.log)
QtTest.QTest.touchEvent(vp, dev).release(0, cell4, vp).commit()
pump(120)
ck("ورفع الإصبع بعدها لا ينقر", not [x for x in w.log if x[0] == "cell"],
   w.log)
w.log.clear()
QtTest.QTest.touchEvent(w.btn, dev).press(0, c, w.btn).commit()
pump(touch.HOLD_MS + 120)
QtTest.QTest.touchEvent(w.btn, dev).release(0, c, w.btn).commit()
pump(120)
ck("وعلى زرٍّ لا تضغطه", "click" not in w.log, w.log)

print("\n— القائمة المنسدلة —")
finger(w.combo, [w.combo.rect().center()])
pump(400)
view = w.combo.view()
ck("نقرة تفتحها", view.isVisible())
if view.isVisible():
    lv = view.viewport()
    finger(lv, line((60, lv.height() - 12), (60, 12)))
    pump(600)
    ck("والسحب يمرّر أسماءها ولا يختار",
       view.verticalScrollBar().value() > 0 and view.isVisible()
       and w.combo.currentIndex() == 0,
       (view.verticalScrollBar().value(), w.combo.currentIndex()))
    pos = QtCore.QPoint(60, 40)
    while helper._fling.isActive():
        pump(50)
    pump(300)
    want = view.indexAt(pos).row()
    finger(lv, [pos])
    pump(200)
    ck("ونقرة على اسمٍ تختاره وتغلقها",
       w.combo.currentIndex() == want and not view.isVisible(),
       (want, w.combo.currentIndex()))
    w.combo.hidePopup()

print("\n— لوحة المفاتيح —")
# (مكان اللوحة يُملى هنا؛ على ويندوز تعطيه `services/osk.py`)
w.area.ensureWidgetVisible(w.edit)
pump(50)
asked = []
kb = {"on": None}
osk.area = lambda: kb["on"]
osk.show = lambda: asked.append(1) or kb.update(on=(
    0, w.mapToGlobal(QtCore.QPoint(0, 260)).y(), 3000, 3000)) or True
osk.wanted = lambda pref="auto": True
finger(w.edit, [w.edit.rect().center()])
pump(1100)
ck("لمس خانة كتابة يُظهرها", asked == [1] and w.edit.hasFocus(), asked)


def edit_bottom():
    return w.edit.mapTo(w, QtCore.QPoint(0, w.edit.height())).y()


# جهازٌ مزدحم يتأخّر مؤقّته: ننتظر الرفع نفسه لا مدةً ثابتة
for _ in range(40):
    if edit_bottom() <= 260:
        break
    pump(100)
bot = edit_bottom()
ck("والخانة تُرفع فوقها", bot <= 260, bot)
kb["on"] = None
pump(800)
ck("وحين تختفي تعود النافذة كما كانت",
   w.centralWidget().layout().contentsMargins().bottom() == 0)


class D(QtWidgets.QDialog):
    def __init__(self):
        super().__init__()
        self.resize(400, 400)
        v = QtWidgets.QVBoxLayout(self)
        v.addStretch(1)
        self.e = QtWidgets.QLineEdit()
        v.addWidget(self.e)


d = D()
d.move(50, 100)
d.show()
helper.watch()
pump(80)
osk.show = lambda: kb.update(on=(0, 380, 3000, 3000)) or True
y0 = d.y()
finger(d.e, [d.e.rect().center()])
pump(1100)
bot = d.e.mapToGlobal(QtCore.QPoint(0, d.e.height())).y()
ck("وفي نافذةٍ حوارية تُزاح النافذة إلى أعلى", bot <= 380 and d.y() < y0,
   (bot, y0, d.y()))
kb["on"] = None
pump(800)
ck("ثم تعود إلى مكانها", d.y() == y0, (y0, d.y()))
d.close()
finger(w.btn, [w.btn.rect().center()])

print("\n— نقرة ويندوز التي تلحق اللمسة —")


def windows_echo(wd, pt, button=QtCore.Qt.LeftButton):
    """ما يرسله ويندوز بعد رفع الإصبع: ضغطٌ ورفعٌ مصدرهما النظام."""
    win = wd.window().windowHandle()
    p = QtCore.QPointF(wd.mapTo(wd.window(), pt))
    g = QtCore.QPointF(wd.mapToGlobal(pt))
    for kind, held in ((QtCore.QEvent.MouseButtonPress, button),
                       (QtCore.QEvent.MouseButtonRelease,
                        QtCore.Qt.NoButton)):
        app.sendEvent(win, QtGui.QMouseEvent(
            kind, p, p, g, button, held, QtCore.Qt.NoModifier,
            QtCore.Qt.MouseEventSynthesizedBySystem))
    pump(30)


w.area.verticalScrollBar().setValue(0)
w.table.verticalScrollBar().setValue(0)
pump(700)
w.log.clear()
one = w.table.visualItemRect(w.table.item(1, 0)).center()
finger(vp, [one])
windows_echo(vp, one)
ck("لمسةٌ على خانة ثم صداها: نقرةٌ واحدة لا نقرتان",
   w.log == [("cell", 1)], w.log)
w.log.clear()
finger(vp, line((60, 200), (60, 60)))
windows_echo(vp, QtCore.QPoint(60, 60))
ck("وصدى السحب لا ينقر شيئاً", not w.log, w.log)
pump(1200)                      # حتى يقف التمرير الذي يكمل بعد رفع الإصبع
helper._reset()
w.table.verticalScrollBar().setValue(0)
pump(60)
w.log.clear()
QtTest.QTest.touchEvent(vp, dev).press(0, one, vp).commit()
pump(touch.HOLD_MS + 120)
QtTest.QTest.touchEvent(vp, dev).release(0, one, vp).commit()
windows_echo(vp, one, QtCore.Qt.RightButton)
ck("وصدى الضغطة المطوّلة: قائمةٌ واحدة", w.log == [("menu", 1)], w.log)
pump(1100)
w.log.clear()
windows_echo(vp, one)
ck("والقلم (بلا لمسةٍ منّا) ينقر كالمعتاد", w.log == [("cell", 1)], w.log)

print("\n— الفأرة كما هي —")
w.area.verticalScrollBar().setValue(0)
pump(50)
w.log.clear()
QtTest.QTest.mouseClick(w.btn, QtCore.Qt.LeftButton)
QtTest.QTest.mouseClick(vp, QtCore.Qt.LeftButton,
                        pos=w.table.visualItemRect(
                            w.table.item(1, 0)).center())
pump(50)
ck("نقر الفأرة يعمل كما كان", w.log == ["click", ("cell", 1)], w.log)

print()
if bad:
    print(f"✘ فشل {len(bad)}: {bad}")
    sys.exit(1)
print("✔ اللمس سليم")
sys.stdout.flush()
os._exit(0)
