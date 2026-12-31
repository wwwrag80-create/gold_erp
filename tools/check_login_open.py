# -*- coding: utf-8 -*-
"""فتح البرنامج: شاشة الدخول أول ما يُرى — لا نافذةَ سوداء قبلها (5.12.149).

    python tools/check_login_open.py

الطلب: عند النقر على البرنامج كانت تظهر نافذةٌ سوداء عليها «مرحباً بك في نظام
إدارة حسابات الذهب» ثم شاشة الدخول. هنا يُفتح كما يفتحه `main` بالمشاهد
الثلاثة (الفاتح · المقطع · الحيّ) وتُقاس أول لقطةٍ يراها المستخدم: كاملةً
بصورتها وحقولها، وهي نفسها بعد أن تبدأ الحركة.
"""
import os
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = \
    tempfile.mkdtemp(prefix="login_open_")
os.environ["GOLD_ERP_FORCE_ANIM"] = "1"
os.environ["JADEITE_GATE3D"] = "0"

from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication([])
import main  # noqa: E402
from ui import gate_window as gw  # noqa: E402
from ui.widgets import cinema_stage as cs  # noqa: E402
from ui.widgets import gate3d_stage as g3  # noqa: E402

gw.animations_on = lambda: True
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + (f" — {info}" if info != "" and not cond else ""), flush=True)


def wait(sec, until=lambda: False):
    t = time.monotonic()
    while time.monotonic() - t < sec and not until():
        app.processEvents()
        time.sleep(.004)
    return time.monotonic() - t


def look(g):
    """النافذة 32×18 نقطة: ما تراه العين جملةً."""
    im = g.grab().toImage().scaled(32, 18, QtCore.Qt.IgnoreAspectRatio,
                                   QtCore.Qt.SmoothTransformation)
    return [QtGui.qGray(im.pixel(x, y)) for y in range(18) for x in range(32)]


def gold(px):
    """أسطع ما في ناحية الذهب — صفرٌ إن كانت سوداء."""
    return max(px[y * 32 + x] for y in range(8, 15) for x in range(2, 16))


def apart(a, b):
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def open_gate(light):
    keep, gw.light = getattr(gw, "light", None), lambda: light
    g3_light, g3.light = g3.light, lambda: light
    g = gw.GateWindow()
    if keep is not None:
        gw.light = keep
    g3.light = g3_light
    g.on_signed_in = lambda s: None
    g.showFullScreen = lambda: (g.setGeometry(0, 0, 1366, 768), g.show())
    return g


def opening(name, light):
    print(f"── {name}")
    g = open_gate(light)
    first, during = [], []
    g.painted.connect(lambda: first.append(look(g)) if not first else None)
    main.show_gate(g)
    check("أول لقطة: الترحيب والحقول والزر معاً",
          g.hero.isVisible() and g.card.isVisible()
          and g.username.isVisible() and g.btn.isEnabled())
    check("والذهب ظاهرٌ فيها — لا نافذةَ سوداء",
          first and gold(first[0]) > 60, first and gold(first[0]))
    g.prepare([(f"خطوة {i}", lambda: (time.sleep(.05),
                                      during.append(look(g))))
               for i in range(3)])
    wait(5, lambda: g._phase == "show")
    check("والتجهيز يجري خلفها وهي كما هي",
          len(during) == 3 and max(apart(first[0], d) for d in during) < 3,
          [round(apart(first[0], d), 1) for d in during])
    return g, first[0]


g, was = opening("المشهد الفاتح (فنية)", True)
check("أرضه بيضاء", isinstance(g.stage, cs.LightStage) and min(was) > 90
      and sum(was) / len(was) > 225, sum(was) / len(was))
wait(.5)
check("وتبدأ الحركة بلا ومضةٍ ولا قفزة", apart(was, look(g)) < 3)
g.finish()

g, was = opening("المقطع الداكن (عادية)", False)
lows = []
wait(1.2, lambda: lows.append(gold(look(g))) or False)
check("والحلقة تبدأ من الصورة نفسها — لا عتمةَ بينهما",
      type(g.stage) is cs.CinemaStage and min(lows) > .8 * gold(was),
      (min(lows), gold(was)))
g.finish()


# ══ المشهد الحيّ: محرّك العرض هنا بديلٌ أسود يُعلن جاهزيته حين يُطلب
class View(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.Window, QtCore.Qt.black)
        self.setPalette(pal)

    def setPage(self, _p): pass

    def load(self, _u): pass

    def setUrl(self, _u): pass

    def setContextMenuPolicy(self, _p): pass


class Page(QtCore.QObject):
    said = QtCore.pyqtSignal(str)
    loadFinished = QtCore.pyqtSignal(bool)
    renderProcessTerminated = QtCore.pyqtSignal(int, int)

    def setBackgroundColor(self, _c): pass

    def settings(self):
        return types.SimpleNamespace(setAttribute=lambda *_a: None)

    def runJavaScript(self, _c): pass


keep = (g3._web, getattr(g3, "_Page", None), g3.why_not)
g3._web = types.SimpleNamespace(QWebEngineView=View,
                                QWebEngineSettings=object)
g3._Page, g3.why_not = Page, lambda *a, **k: ""
g, was = opening("المشهد الحيّ", False)
st = g.stage
check("محرّك العرض يعمل تحت الصورة", type(st) is g3.Gate3DStage
      and st.cover.isVisible())
st.page.said.emit("built")
app.processEvents()
check("والصفحة السوداء لا تُرى وهو يُبنى", apart(was, look(g)) < 3,
      apart(was, look(g)))
st.page.said.emit("ready 1")
wait(gw.COVER_MS / 1000 - .4)
check("ولا وهو يضيء من عتمته", apart(was, look(g)) < 3)
wait(4, lambda: not st.cover.isVisible())
check("ثم تذوب الصورة عنه وحدها", not st.cover.isVisible()
      and g.card.isVisible() and g._logo3d
      and g.logo.pixmap().toImage().pixelColor(
          g.logo.pixmap().width() // 2,
          g.logo.pixmap().height() // 2).alpha() == 0)
g.finish()

g, was = opening("المشهد الحيّ يتعذّر", False)
g.stage.page.said.emit("fail اختبار")
lows = []
wait(.6, lambda: lows.append(gold(look(g))) or False)
check("فيحلّ المقطع محلّه بلا عتمة", type(g.stage) is cs.CinemaStage
      and min(lows) > .8 * gold(was), (min(lows), gold(was)))
g.finish()
g3._web, g3._Page, g3.why_not = keep

print("── من يدخل قبل أن يكتمل التجهيز")
g = open_gate(True)
main.show_gate(g)
asked = []
gw.login_flow.sign_in = lambda u, p, **k: asked.append((u, g._ready)) or {}
g._login_ok = lambda s: asked.append("دخل")
g.username.setText("ali")
g.password.setText("x")
g.prepare([("خطوة", g.try_login), ("أخرى", lambda: time.sleep(.05))])
check("الطلب لا يسبق التجهيز", not asked)
wait(4, lambda: "دخل" in asked)
check("ويبدأ وحده فور اكتماله", asked == [("ali", True), "دخل"], asked)
g.user = None
g._busy = False
g.finish()

print("── ملف البرنامج")
build = (ROOT / "core" / "build.py").read_text("utf-8")
check("يُبنى بلا بطاقة بدء", '"--splash"' not in build)
from services import crash_guard  # noqa: E402
shut = []
sys.modules["pyi_splash"] = types.SimpleNamespace(
    close=lambda: shut.append(1))
hook = sys.excepthook
crash_guard.install()
check("ولا تُمسّ إن لم تكن", not shut)
os.environ["_PYI_SPLASH_IPC"] = "1"
crash_guard.install()
sys.excepthook = hook
check("وبطاقة الملفّات الأقدم تُغلق من أول لحظة", shut == [1])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
