# -*- coding: utf-8 -*-
"""لا سحب إلى اليمين أو اليسار في أي شاشة (5.12.116).

    python3 tools/check_no_sideways.py            كل المقاسات معاً (~دقيقة)
    python3 tools/check_no_sideways.py 1366 728 1/2     جزءٌ واحد

طلب صاحب النظام: «أبغى الواجهة تكون مرتبة قدامي، ما فيها لا يمين ولا يسار».
يفتح كل شاشةٍ وكل تبويبٍ فيها والقائمة الجانبية مفتوحة — على أصغر الشاشات
الشائعة — ويتأكد أن لا شريط سحبٍ أفقي في الصفحة ولا في أي جدول، وأن أسماء
الأعمدة ظاهرةٌ كاملة، وأن النافذة لم تتمدد خارج الشاشة.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
SIZES = [("1280", "680"), ("1366", "728")]
PARTS = 2


def run_all():
    procs = []
    for w, h in SIZES:
        for i in range(1, PARTS + 1):
            procs.append(((w, h, i), subprocess.Popen(
                [sys.executable, "-u", os.path.abspath(__file__), w, h,
                 f"{i}/{PARTS}"], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                env=dict(os.environ, PYTHONIOENCODING="utf-8"))))
    bad = 0
    for (w, h, i), p in procs:
        try:
            out, _e = p.communicate(timeout=420)
        except subprocess.TimeoutExpired:
            p.kill()
            out = p.communicate()[0] + "\n  ✘ توقّف قبل أن يكتمل"
        lines = [x for x in out.splitlines() if x.startswith(("  ✘", "  ✔"))]
        ok = p.returncode == 0 and lines and not any(
            x.startswith("  ✘") for x in lines)
        bad += not ok
        print(f"── {w}×{h} · الجزء {i}/{PARTS}")
        print("\n".join(lines) or "  ✘ لم يعمل", flush=True)
    print(f"\nالنتيجة: {len(procs) - bad} ✔   {bad} ✘")
    return 1 if bad else 0


def one(W, H, part):
    import random
    os.environ["QT_QPA_PLATFORM"] = \
        f"vnc:size={W}x{H}:port={random.randint(20000, 60000)}"
    os.environ["QT_FONT_DPI"] = "96"
    os.environ["QT_LOGGING_RULES"] = "*=false"
    os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="side_")
    os.environ.pop("GOLD_ERP_DATA_DIR", None)
    sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
    os.chdir(ROOT)
    import main
    for _l, f in main.prepare_steps():
        f()
    import full_seed
    from database.database import db
    with db() as c:
        full_seed.seed(c)
    from PyQt5 import QtCore, QtWidgets
    app = QtWidgets.QApplication([])
    QtWidgets.QDialog.exec_ = lambda *a: 0
    QtWidgets.QMenu.exec_ = lambda *a: None
    for n in ("information", "warning", "critical", "question"):
        setattr(QtWidgets.QMessageBox, n,
                staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
    from ui import styles
    from ui.widgets import fit_screen
    from ui.widgets.table_fit import apply_screen_scale, header_text_need
    apply_screen_scale(app)
    styles.apply(app)
    fit_screen.install()
    from ui.main_window import MainWindow
    win = MainWindow({"id": 1, "username": "admin", "role": "admin",
                      "full_name": "المدير"})
    geo = app.primaryScreen().availableGeometry()

    def pump(n):
        for _ in range(n):
            app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
            app.processEvents()

    win.setGeometry(geo)
    win.show()
    pump(15)
    names, it = [], QtWidgets.QTreeWidgetItemIterator(win.sidebar)
    while it.value():
        v = it.value().data(0, QtCore.Qt.UserRole)
        if v is not None and v >= 0:
            names.append(it.value().text(0))
        it += 1
    drag, cut, wide, seen = [], [], [], [0]

    def look(n, tab):
        end = time.time() + 0.22          # ملاءمة الأعمدة تأتي بعد الظهور
        while time.time() < end:
            pump(1)
            time.sleep(.01)
        seen[0] += 1
        if win.width() > geo.width() + 2:
            wide.append((n, tab, win.width()))
        for a in win.findChildren(QtWidgets.QAbstractScrollArea):
            if a.window() is not win or not a.isVisible() or isinstance(
                    a, (QtWidgets.QAbstractSpinBox,
                        QtWidgets.QPlainTextEdit)):
                continue
            b = a.horizontalScrollBar()
            if b.maximum() > b.minimum():
                drag.append((n, tab, type(a).__name__,
                             b.maximum() - b.minimum()))
            if isinstance(a, QtWidgets.QTableView) and a.model() \
                    and a.model().columnCount():
                cut.extend((n, tab, a.model().headerData(c, 1))
                           for c, need in header_text_need(a, 4).items()
                           if a.columnWidth(c) < need)

    def tabs(root, n, path="", depth=0):
        tw = [t for t in root.findChildren(QtWidgets.QTabWidget)
              if t.isVisible()]
        if not tw:
            return look(n, path)
        t = tw[0]
        for i in range(t.count()):
            if not t.isTabEnabled(i):
                continue
            t.setCurrentIndex(i)
            pump(4)
            p, cur = path + "/" + t.tabText(i), t.currentWidget()
            if depth < 2 and cur and any(
                    x.isVisible()
                    for x in cur.findChildren(QtWidgets.QTabWidget)):
                tabs(cur, n, p, depth + 1)
            else:
                look(n, p)

    a, b = map(int, part.split("/"))
    todo = names[a - 1::b]
    for n in todo:
        win.goto_by_name(n)
        pump(6)
        win.setGeometry(geo)
        win._toggle_nav(True)
        pump(4)
        tabs(win.stack.currentWidget(), n)

    def check(name, bad):
        print(("  ✘ " if bad else "  ✔ ") + name
              + (f"   ← {bad[:6]}" if bad else ""), flush=True)

    check(f"لا سحب يميناً أو يساراً ({len(todo)} شاشة · {seen[0]} صفحة)",
          drag)
    check("أسماء الأعمدة ظاهرةٌ كاملة", cut)
    check("النافذة لا تتمدد خارج الشاشة", wide)
    check("فُتحت الشاشات كلها", [] if len(todo) > 10 and
          seen[0] >= len(todo) else [(len(todo), seen[0])])
    sys.stdout.flush()
    os._exit(1 if drag or cut or wide else 0)


if __name__ == "__main__":
    if len(sys.argv) >= 4:
        one(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
    sys.exit(run_all())
