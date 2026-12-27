# -*- coding: utf-8 -*-
"""أي جهاز ويندوز وأي شاشة: المقاس · التكبير · النوافذ · مكان البيانات (5.12.97).

    python3 tools/check_any_device.py

* شاشة الكمبيوتر العادية: لا تكبير ولا تغيير — كما كانت.
* اللوحي والشاشة الكثيفة: معاملٌ واحد تتسع له الشاشة، ولا يصغُر شيء.
* كل شاشات النظام على مقاساتٍ حقيقية (محمول صغير · لوحي عرضاً وطولاً):
  النافذة لا تخرج عن الشاشة، وشريط الأزرار ظاهرٌ كله.
* النافذة الحوارية الكبيرة على شاشةٍ صغيرة: زرّ «حفظ» ظاهرٌ يُضغط.
* فلاشة باسم D على جهازٍ بقرصٍ واحد: البيانات في مكانها لا قاعدةٌ فارغة.
"""
import concurrent.futures as cf
import os
import pathlib
import random
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
OK, BAD = [], []
BARS = ("header", "subbar")


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


def child(factor):
    """كل الشاشات على جهازٍ واحد — في عمليةٍ وحدها بمقاسه."""
    os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="anydev_")
    import main
    for _l, f in main.prepare_steps():
        f()
    from PyQt5 import QtCore, QtWidgets
    app = QtWidgets.QApplication([])
    from ui import styles
    from ui.widgets import fit_screen
    from ui.widgets.table_fit import apply_screen_scale
    apply_screen_scale(app)
    styles.apply(app)
    fit_screen.install()
    from services import photo_server
    from ui.main_window import MainWindow
    # عدّة نسخٍ معاً في الفحص: كلٌّ منها كانت تأخذ منفذاً من عشرة خادم الصور،
    # فلا يبقى لفحصٍ آخر يعمل في الوقت نفسه منفذ
    photo_server.ensure_running = lambda *a, **k: None
    w = MainWindow({"id": 1, "username": "admin", "role": "admin",
                    "full_name": "المدير"})
    g = app.primaryScreen().availableGeometry()

    def pump(n):
        for _ in range(n):
            app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
            app.processEvents()
    w.setGeometry(g)
    w.show()
    pump(15)
    names = []
    it = QtWidgets.QTreeWidgetItemIterator(w.sidebar)
    while it.value():
        v = it.value().data(0, QtCore.Qt.UserRole)
        if v is not None and v >= 0:
            names.append(it.value().text(0))
        it += 1
    big, cut, seen_btn = [], [], 0
    for n in names:
        w.goto_by_name(n)
        pump(4)
        w.setGeometry(g)
        pump(3)
        if w.width() > g.width() or w.height() > g.height():
            big.append((n, w.width(), w.height()))
        for b in [b for bar in BARS for box in w.findChildren(
                QtWidgets.QWidget, bar)
                for b in box.findChildren(QtWidgets.QAbstractButton)]:
            if b.window() is not w or not b.isVisible():
                continue
            seen_btn += 1
            r = QtCore.QRect(b.mapTo(w, QtCore.QPoint(0, 0)), b.size())
            if r.left() < -1 or r.right() > w.width() + 1:
                cut.append((n, b.text(), r.left(), r.right()))
    print(f"SCREENS {len(names)} on {g.width()}x{g.height()}")
    print("BIG", big[:6] if big else "none")
    print("CUT", cut[:6] if cut else ("none" if seen_btn > 100 else
                                      f"only {seen_btn} buttons seen"))

    # نافذةٌ أكبر من الشاشة: حفظ ظاهرٌ يُضغط
    class D(QtWidgets.QDialog):
        def __init__(self):
            super().__init__(w)
            self.setMinimumSize(1500, 1100)
            lay = QtWidgets.QVBoxLayout(self)
            lay.addWidget(QtWidgets.QTableWidget(30, 12))
            row = QtWidgets.QHBoxLayout()
            self.b = QtWidgets.QPushButton("حفظ")
            row.addStretch(1)
            row.addWidget(self.b)
            lay.addLayout(row)
            self.b.clicked.connect(self.accept)
    d = D()
    seen = []

    def look():
        p = d.b.mapToGlobal(QtCore.QPoint(4, 4))
        seen.append(g.contains(p) and d.b.isVisible()
                    and d.width() <= g.width() and d.height() <= g.height())
        d.b.click()
    QtCore.QTimer.singleShot(150, look)
    r = d.exec_()
    small = QtWidgets.QDialog(w)
    small.setMinimumSize(300, 200)
    QtWidgets.QVBoxLayout(small).addWidget(QtWidgets.QLabel("—"))
    QtCore.QTimer.singleShot(60, small.accept)
    small.exec_()
    print("DIALOG", bool(seen and seen[0] and r == 1),
          not small.property("screenFit"))
    sys.stdout.flush()
    os._exit(0)


if "--child" in sys.argv:
    child(sys.argv[-1])

print("── 1) المعامل: أي جهاز بأي كثافة")
from services import device  # noqa: E402

for nm, a, want in (
        ("مكتبي 1080 (100%)", (1920, 1040, 1.0, False), 1.0),
        ("محمول صغير (100%)", (1366, 728, 1.0, False), 1.0),
        ("محمول 1080 بكثافة 125%", (1920, 1032, 1.25, False), 1.0),
        ("محمول 1080 بكثافة 150%", (1920, 1008, 1.5, False), 1.0),
        ("ومن كبّر الخط بنفسه لا يُضاعَف", (3840, 2088, 2.0, False, 1.25),
         1.0)):
    check(f"{nm}: كما هو — لا تمدّد", device.factor(*a) == want,
          device.factor(*a))
bad = []
for w_, h_ in ((1024, 720), (1280, 752), (1366, 720), (1920, 1160),
               (2160, 1392), (2736, 1776), (2880, 1872), (3840, 2088)):
    for d_ in (1.0, 1.25, 1.5, 1.75, 2.0, 2.25, 2.5, 3.0):
        for sl in (False, True):
            for x, y in ((w_, h_), (h_, w_)):
                f = device.factor(x, y, d_, sl)
                if not 1.0 <= f <= max(1.0, d_) or f > 3:
                    bad.append((x, y, d_, sl, f))
                elif f > 1 and (x / f < (800 if y > x else 1279) - 1
                                or y / f < 699) and sl:
                    bad.append((x, y, d_, sl, f))
check("256 جهازاً: لا يصغُر شيء، ولا يكبر عن شاشته أبداً", not bad, bad[:4])
check("لوحي سيرفس (2736×1824 بكثافة 200%): مكبَّرٌ ليُضغط بالإصبع",
      1.9 <= device.factor(2736, 1776, 2.0, True) <= 2.0,
      device.factor(2736, 1776, 2.0, True))
check("وقيمٌ غير مفهومة ⇐ كما هو",
      device.factor(None, "x", None, True) == 1.0
      and device.factor(0, 0, 2, True) == 1.0)

print("── 2) مكان البيانات")
from core import config as cc  # noqa: E402

for nm, a, want in (
        ("مكتبي بقرص D: كما كان", (True, 3, True, False), "D"),
        ("جهازٌ جديد وD قرصٌ ثابت: D", (True, 3, False, False), "D"),
        ("لوحي بقرصٍ واحد وُصلت به فلاشة باسم D: بياناته حيث هي",
         (True, 2, False, True), "C"),
        ("وجهازٌ جديد وفيه فلاشة: لا تُبنى قاعدته عليها",
         (True, 2, False, False), "C"),
        ("ومن بياناته على D خارجي: تُتبع بياناته", (True, 2, True, False),
         "D"),
        ("وD لا يُكتب عليه: C", (False, 3, True, True), "C")):
    check(nm, cc.choose_data_drive(*a) == want, cc.choose_data_drive(*a))

print("── 3) كل الشاشات على أجهزةٍ حقيقية المقاس")
DEV = [("محمول صغير 1366×728", 1366, 728, "1"),
       ("لوحي 10 بوصات عرضاً 1280×752", 1280, 752, "1"),
       ("لوحي يُمسك طولياً 800×1232", 800, 1232, "1"),
       ("لوحي كثيف 2736×1776 مكبَّرٌ مرتين", 2736, 1776, "1.95")]
if not sys.platform.startswith("linux"):
    DEV = [("شاشة 800×800", 800, 800, "1")]       # منصّة الفحص على ويندوز


def run(dev):
    nm, x, y, f = dev
    env = dict(os.environ, QT_SCALE_FACTOR=f, QT_FONT_DPI="96",
               QT_LOGGING_RULES="*=false", PYTHONUTF8="1",
               PYTHONIOENCODING="utf-8", QT_QPA_PLATFORM="offscreen")
    if sys.platform.startswith("linux"):
        env["QT_QPA_PLATFORM"] = \
            f"vnc:size={x}x{y}:port={random.randint(20000, 60000)}"
    r = subprocess.run([sys.executable, __file__, "--child", f], env=env,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                       timeout=400)
    return nm, r.returncode, r.stdout.decode("utf-8", "replace")


with cf.ThreadPoolExecutor(2) as ex:
    for nm, rc, out in ex.map(run, DEV):
        got = {ln.split(" ", 1)[0]: ln for ln in out.splitlines()
               if ln.split(" ", 1)[0] in ("SCREENS", "BIG", "CUT", "DIALOG")}
        tail = out[-600:]
        check(f"{nm}: كل الشاشات داخلها", rc == 0
              and got.get("BIG") == "BIG none", got.get("BIG") or tail)
        check("  وأزرار الشريطين ظاهرةٌ كلها", got.get("CUT") == "CUT none",
              got.get("CUT"))
        check("  ونافذةٌ أكبر منها: «حفظ» ظاهرٌ يُضغط — وما اتسعت له لا يُمسّ",
              got.get("DIALOG") == "DIALOG True True", got.get("DIALOG"))
        print("   ", got.get("SCREENS"))

print(f"\nالنتيجة: {len(OK)} ناجحة · {len(BAD)} فاشلة")
sys.exit(1 if BAD else 0)
