"""«ملخص قسم التصنيع» في سهم «الوارد من التصنيع» — يفتح الملخص وحده
(5.12.21).

    python3 tools/check_dept_nav.py
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="deptnav_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402
from PyQt5.QtTest import QTest  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import theme  # noqa: E402
theme.apply(app)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


from ui import main_window as mw  # noqa: E402
from ui.mfg_dept_summary_tab import MfgDeptSummaryScreen  # noqa: E402

USER = {"id": 1, "username": "admin", "full_name": "المحاسب",
        "role": "admin", "role_local": "accountant"}
NAME, PARENT = "ملخص قسم التصنيع", "الوارد من التصنيع"


def find(win, text, top_only=False):
    out = []
    for it, par in win._iter_nav():
        if it.text(0) == text and (not top_only or not it.data(
                0, mw.NAV_SUB_ROLE)):
            out.append(it)
    return out


def real_of(win):
    scr = win.screens[win._current_row]
    return getattr(scr, "real", scr)


def run(win, label):
    print(f"── {label}")
    prod = find(win, PARENT)
    check("«الوارد من التصنيع» في القائمة", len(prod) == 1, len(prod))
    kids = [prod[0].child(i) for i in range(prod[0].childCount())] if prod \
        else []
    names = [k.text(0) for k in kids]
    check("وتحت سهمها «ملخص قسم التصنيع» وحده", names == [NAME], names)
    check("ولا يظهر الملخص بنداً مستقلاً في القائمة",
          not [i for i in find(win, NAME, top_only=True)
               if not i.data(0, mw.NAV_SUB_ROLE)],
          [(i.text(0), i.data(0, mw.NAV_SUB_ROLE)) for i in find(win, NAME)])
    # النقر على القسم (كما يفعل السهم ونافذته الجانبية)
    win._nav_now(kids[0])
    QTest.qWait(150)
    real = real_of(win)
    check("النقر عليه يفتح الملخص وحده (شاشته المستقلة)",
          isinstance(real, MfgDeptSummaryScreen), type(real).__name__)
    check("بلا أقسامٍ أخرى (لا تبويبات الرواتب والتارجت والإنتاج)",
          not real.findChildren(QtWidgets.QTabWidget)
          and not any(isinstance(w, QtWidgets.QTabBar) and w.isVisible()
                      for w in real.findChildren(QtWidgets.QTabBar)))
    check("وفيه الملخص كاملاً: فواقد الدفتر ورصيد الخزينة",
          real.tab.p_wl.isVisible() and real.tab.p_bal.isVisible()
          and real.tab.t_bal.rowCount() == 3)
    check("وعنوانه ومساره: «ملخص قسم التصنيع» · الرئيسية ‹ الوارد من التصنيع",
          win.crumb.text() == NAME
          and PARENT in getattr(win, "page_path").text(),
          (win.crumb.text(), getattr(win, "page_path").text()))
    check("وله أيقونته في رأس الصفحة", getattr(win, "page_icon").isVisible())
    # شهرٌ آخر يعيد التحميل بشهره
    per0 = real.period()
    real.month.setCurrentIndex((real.month.currentIndex() + 1) % 12)
    QTest.qWait(50)
    check("وله شهره: تبديل الشهر يعرض فترته",
          real.period() != per0 and real.tab.range()[0].startswith(
              real.period()), (per0, real.period(), real.tab.range()))
    cap = []
    from services import print_manager as pm
    old = pm.preview_document
    pm.preview_document = lambda *a, **k: cap.append((a, k)) or True
    try:
        real.print_current()
    finally:
        pm.preview_document = old
    check("وطباعته طباعة الملخص", cap and cap[-1][0][1] == "mfg_dept_summary")
    # «الوارد من التصنيع» نفسها كما هي
    win._nav_now(prod[0])
    QTest.qWait(100)
    check("والنقر على «الوارد من التصنيع» نفسها يفتح شاشتها كما كانت",
          type(real_of(win)).__name__ == "ProductionScreen",
          type(real_of(win)).__name__)
    # نافذة السهم الجانبية
    from ui.widgets import nav_flyout
    fly = nav_flyout.open_for(win.sidebar, prod[0])
    btns = [b.text() for b in (fly.findChildren(QtWidgets.QAbstractButton)
                               if fly else [])]
    check("ونافذة السهم الجانبية تعرضه", any(NAME in t for t in btns), btns)
    if fly is not None:
        fly.close()


win = mw.MainWindow(USER)
win.resize(1366, 768)
win.show()
QTest.qWait(200)
run(win, "أول تشغيل")
# ترتيبٌ محفوظ ثم تشغيلٌ جديد: لا يُلحق الملخص بالقائمة بنداً مستقلاً
win._save_nav_layout()
win.close()
QTest.qWait(50)
win2 = mw.MainWindow(USER)
win2.resize(1366, 768)
win2.show()
QTest.qWait(200)
run(win2, "بعد ترتيبٍ محفوظ")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
