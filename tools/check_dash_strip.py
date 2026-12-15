"""شريط لوحات «لوحة التحكم» يُمرَّر أفقياً (5.12.49).

    python3 tools/check_dash_strip.py [مسار-صورة.png]

كانت اللوحات الكثيرة تُدفع خارج الشاشة يساراً ولا يُوصل إليها. الآن:
* الشاشة لا تطلب عرضاً أكبر بزيادة اللوحات.
* يظهر تحتها شريطٌ يُسحب حين تزيد عن العرض، ويختفي حين تتّسع.
* اللوحة المختارة (أو المُضافة أو المحرَّكة) تبقى ظاهرة.
* عجلة الفأرة فوق اللوحات تحرّكها.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="dash_strip_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setLayoutDirection(QtCore.Qt.RightToLeft)
from ui import styles  # noqa: E402

styles.apply(app)
from models import dash_panels as dp  # noqa: E402
from ui import dashboard_screen as ds  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def settle():
    for _ in range(6):
        app.processEvents()
        QtCore.QCoreApplication.sendPostedEvents()


def visible_in_strip(s, i):
    b = s.buttons[i]
    vp = s.panel_strip.viewport()
    tl = b.mapTo(vp, QtCore.QPoint(0, 0))
    r = QtCore.QRect(tl, b.size())
    return vp.rect().contains(r)


base = dp.load_panels()
many = [dict(base[0], key=f"p{i}", title=f"لوحة تجريبية {i}")
        for i in range(1, 19)]
dp.save_panels(base + many)

USER = {"username": "admin", "role": "admin", "id": 1}
win = QtWidgets.QWidget()
win.setLayoutDirection(QtCore.Qt.RightToLeft)
lay = QtWidgets.QVBoxLayout(win)
s = ds.DashboardScreen(USER)
lay.addWidget(s)
win.resize(1200, 760)
win.show()
settle()

n = len(s.buttons)
check(f"كل اللوحات بُنيت ({n})", n == len(base) + 18, n)
need = sum(b.sizeHint().width() for b in s.buttons)
check("الشاشة لا تطلب عرض اللوحات كلها (لا تُدفع خارجها)",
      s.minimumSizeHint().width() < 1200 < need,
      (s.minimumSizeHint().width(), need))
check("النافذة بقيت بعرضها 1200", win.width() == 1200, win.width())
bar = s.panel_strip.horizontalScrollBar()
check("الشريط تحت اللوحات ظاهر ويُسحب", bar.maximum() > 0 and
      bar.isVisible(), (bar.maximum(), bar.isVisible()))
check("الشريط باسمه الظاهر (مسار ذهبي)",
      bar.objectName() == "panelStripBar")
ph = s.buttons[0].height()
check("ارتفاع الصفّ = اللوحات + الشريط (لا يُقصّ شيء)",
      s.panel_strip.height() >= ph + bar.height(),
      (s.panel_strip.height(), ph, bar.height()))
check("أول لوحة ظاهرة عند الفتح", visible_in_strip(s, 0))
check("آخر لوحة مخفية قبل التمرير", not visible_in_strip(s, n - 1))

s.select(n - 1)
settle()
check("اختيار آخر لوحة يمرّر إليها فتظهر", visible_in_strip(s, n - 1),
      bar.value())
s._select_soon(0)
settle()
check("والعودة لأولها تُظهرها", visible_in_strip(s, 0), bar.value())

v0 = bar.value()
ev = QtGui.QWheelEvent(QtCore.QPointF(20, 20), QtCore.QPointF(20, 20),
                       QtCore.QPoint(0, 0), QtCore.QPoint(0, -120),
                       QtCore.Qt.NoButton, QtCore.Qt.NoModifier,
                       QtCore.Qt.NoScrollPhase, False)
app.sendEvent(s.panel_strip.viewport(), ev)   # كما تصل العجلة فعلاً
settle()
check("عجلة الفأرة فوق اللوحات تحرّكها", bar.value() != v0,
      (v0, bar.value()))

s.current = n - 1
s.move_panel(-1)
settle()
check("تحريك لوحة: المختارة تبقى ظاهرة", visible_in_strip(s, s.current),
      s.current)
check("الترتيب الجديد محفوظ", dp.load_panels()[n - 2]["title"]
      == f"لوحة تجريبية 18")

shot = sys.argv[1] if len(sys.argv) > 1 else ""
if shot:
    s.select(0)
    settle()
    win.grab().save(shot)

# ── لوحات قليلة: لا شريط ولا فراغ ──
dp.save_panels(base[:3])
win2 = QtWidgets.QWidget()
win2.setLayoutDirection(QtCore.Qt.RightToLeft)
l2 = QtWidgets.QVBoxLayout(win2)
s2 = ds.DashboardScreen(USER)
l2.addWidget(s2)
win2.resize(1200, 760)
win2.show()
settle()
b2 = s2.panel_strip.horizontalScrollBar()
check("لوحات قليلة: لا شريط", b2.maximum() == 0 and not b2.isVisible(),
      (b2.maximum(), b2.isVisible()))
check("لوحات قليلة: ارتفاع الصفّ بقدر اللوحات (بلا فراغ للشريط)",
      s2.panel_strip.height() <= s2.panel_box.sizeHint().height() + 1,
      (s2.panel_strip.height(), s2.panel_box.sizeHint().height()))
r0 = s2.buttons[0].mapTo(win2, QtCore.QPoint(0, 0)).x() \
    + s2.buttons[0].width()
check("اللوحات من جهة البداية (اليمين) متلاصقة",
      r0 > win2.width() - 60 and all(
          abs((s2.buttons[i].x() - s2.buttons[i + 1].x())
              - s2.buttons[i + 1].width() - 8) <= 2 for i in range(2)),
      (r0, [b.x() for b in s2.buttons]))

print(f"\n{len(OK)} نجح · {len(BAD)} فشل")
sys.exit(1 if BAD else 0)
