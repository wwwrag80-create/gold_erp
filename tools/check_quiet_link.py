# -*- coding: utf-8 -*-
"""5.12.99: الرابط الهادئ — لون اسم الحساب حاله، وثلاث نقرات تفتح «فحص · تفعيل».

طلب صاحب المحل (يتابع محلّه من جواله):
  * لا بند «رابط المدير» في الشريط السفلي — **اسم الحساب** أخضر إن كان الرابط
    يعمل، وأحمر إن انقطع، وبلونه العادي إن لم يُضبط رابط.
  * النقر عليه ثلاث مرات يفتح نافذةً بزرّين «فحص» و«تفعيل» — يعملان وحدهما
    عند الفتح، وما يُصلَح بلا إذنٍ يُصلَح وحده (إعادة التفعيل).
  * لا زرّ «رابط المدير» في دليل الموديلات، ولا نصوص شرحٍ عنه في الشاشات.
  * عند الإغلاق والرابط يعمل: «التطبيق يعمل في الخلفية» فقط — وعند العودة
    لا شعار.

    python tools/check_quiet_link.py
"""
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="quiet_link_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import link_keeper, models_web as mw  # noqa: E402
from ui import main_window as mwin  # noqa: E402

mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
win = mwin.MainWindow({"id": 1, "username": "admin", "full_name": "المدير",
                       "role": "admin", "is_super": True})
win.resize(1366, 768)
win.show()
for _ in range(8):
    app.processEvents()

print("── 1) الشريط السفلي")
lab = win._sb_user
strip = lab.parent()
check("لا بند «رابط المدير» في الشريط", "link" not in strip._items
      and not hasattr(win, "_sb_link"), list(strip._items))
STATE = {}
link_keeper.route_state = lambda: dict(STATE)
win._tick_link()
check("بلا رابطٍ مضبوط: اسم الحساب بلونه العادي", lab.styleSheet() == "",
      lab.styleSheet())
STATE.update(ok=True, title="يعمل", detail="")
win._tick_link()
check("الرابط يعمل: اسم الحساب أخضر", win.LINK_OK in lab.styleSheet(),
      lab.styleSheet())
STATE.update(ok=False, title="منقطع")
win._tick_link()
check("الرابط منقطع: اسم الحساب أحمر", win.LINK_BAD in lab.styleSheet(),
      lab.styleSheet())
check("ولا نصّ ولا تلميح عن الرابط في الشريط",
      not any("رابط" in (w.text() + w.toolTip())
              for w in strip.findChildren(QtWidgets.QWidget)
              if hasattr(w, "text") and w.isVisible()),
      [w.toolTip() for w in strip.findChildren(QtWidgets.QLabel)])

print("── 2) ثلاث نقرات")
OPENED = []
win._open_link_quick = lambda: OPENED.append(1)
from ui.link_quick_dialog import TripleClick  # noqa: E402
lab2 = QtWidgets.QLabel("👤 المدير")
TripleClick(lab2, lambda: OPENED.append("x"))
lab2.show()
for _ in range(2):
    QtTest.QTest.mouseClick(lab2, QtCore.Qt.LeftButton)
app.processEvents()
check("نقرتان لا تفتحان شيئاً", OPENED == [], OPENED)
QtTest.QTest.mouseClick(lab2, QtCore.Qt.LeftButton)
app.processEvents()
check("الثالثة تفتح النافذة", OPENED == ["x"], OPENED)
OPENED.clear()
QtTest.QTest.mouseClick(lab2, QtCore.Qt.LeftButton)
QtTest.QTest.qWait(TripleClick.GAP + 150)
QtTest.QTest.mouseClick(lab2, QtCore.Qt.LeftButton)
QtTest.QTest.mouseClick(lab2, QtCore.Qt.LeftButton)
app.processEvents()
check("نقراتٌ متباعدة لا تُحسب ثلاثاً", OPENED == [], OPENED)
check("واسم الحساب في الشريط مربوطٌ بها",
      any(isinstance(f, TripleClick) for f in lab.children()))
src = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
check("وتفتح «فحص · تفعيل» (برمز المدير إن ضُبط)",
      "LinkQuickDialog(self, self.user).exec_()" in src
      and "ModelsLinkDialog.allowed(self, self.user)" in src)

print("── 3) نافذة «فحص · تفعيل» تعمل وحدها")
from ui.link_quick_dialog import LinkQuickDialog  # noqa: E402

CALLS = []
DIAG = []


def _act(u=None):
    CALLS.append("activate")
    return {"ok": True, "url": "https://x.ts.net/m/t", "lan": "", "mode": "funnel"}


def _diag():
    CALLS.append("diagnose")
    return DIAG.pop(0) if DIAG else [
        {"key": "public", "ok": True, "title": "يُفتح من الإنترنت",
         "detail": "", "fix": ""}]


mw.activate = _act
mw.diagnose = _diag
link_keeper.check_route = lambda fix=True, full=False: {}


def run(dlg, n=60):
    for _ in range(n):
        app.processEvents()
        QtTest.QTest.qWait(30)
        if dlg._job is None and len(CALLS) >= 2 and not dlg._timer.isActive():
            pass


d = LinkQuickDialog(win, {"username": "admin", "is_super": True})
d.show()
run(d)
check("تفعيلٌ ثم فحصٌ وحدهما عند الفتح", CALLS == ["activate", "diagnose"],
      CALLS)
check("والنتيجة «✔ يعمل» خضراء", d.state.text() == "✔ يعمل"
      and "#0F5A24" in d.state.styleSheet(), d.state.text())
btns = [b.text() for b in d.findChildren(QtWidgets.QPushButton)
        if b.isVisible()]
check("زرّا «فحص» و«تفعيل» (و«⋯» للإعدادات) فقط",
      btns == ["🔎 فحص", "✔ تفعيل", "⋯"], btns)
check("ولا شرح عن الرابط في النافذة",
      "رابط" not in d.windowTitle() and not any(
          "رابط" in w.text() for w in d.findChildren(QtWidgets.QLabel)))
d.close()

CALLS.clear()
DIAG[:] = [[{"key": "public", "ok": False, "title": "لا يصل من الإنترنت",
             "detail": "", "fix": "activate"}]]
d = LinkQuickDialog(win, {"username": "admin", "is_super": True})
d.show()
run(d, 100)
check("انقطاعٌ يُصلَح بإعادة التفعيل: يُعاد التفعيل والفحص وحدهما",
      CALLS == ["activate", "diagnose", "activate", "diagnose"]
      and d.state.text() == "✔ يعمل", (CALLS, d.state.text()))
d.close()

CALLS.clear()
DIAG[:] = [[{"key": "fw", "ok": False, "title": "جدار الحماية يمنع",
             "detail": "", "fix": "firewall"}]]
d = LinkQuickDialog(win, {"username": "admin", "is_super": True})
d.show()
run(d)
check("ما يحتاج إذن ويندوز: زرٌّ واحد «🛡 سماح» والحال أحمر",
      d.btn_fix.isVisible() and d.btn_fix.text() == "🛡 سماح"
      and "#9A1414" in d.state.styleSheet(), d.btn_fix.text())
d.close()

print("── 4) الخلفية")
TOLD = []


class _Tray:
    def __init__(self):
        self.tip = ""
        self.menu = None

    def setToolTip(self, t):
        self.tip = t

    def show(self):
        pass

    def isVisible(self):
        return True

    def showMessage(self, *a):
        TOLD.append(a)


win.__dict__.pop("_tray", None)
real = win._ensure_tray()
acts = [a.text() for a in real.contextMenu().actions() if a.text()]
check("أيقونة الساعة: «التطبيق يعمل في الخلفية» بلا ذكر الرابط",
      real.toolTip() == "التطبيق يعمل في الخلفية"
      and not any("رابط" in a for a in acts), (real.toolTip(), acts))
win._tray = _Tray()
win.__dict__.pop("_tray_told", None)
win._hide_to_tray()
check("إشعار الإغلاق: «التطبيق يعمل في الخلفية» وحده",
      len(TOLD) == 1 and TOLD[0][1] == "التطبيق يعمل في الخلفية"
      and not any("رابط" in str(x) for x in TOLD[0]), TOLD)
TOASTS = []
win.toast = lambda *a, **k: TOASTS.append(a)
from services import single_instance  # noqa: E402
single_instance._TARGET[:] = [lambda: win]
win.hide()
single_instance._bring_up()
app.processEvents()
check("العودة من الخلفية بلا شعار", TOASTS == [] and win.isVisible(), TOASTS)

print("── 5) لا زرّ ولا شرحٌ عن الرابط في الشاشات")
ms = (ROOT / "ui" / "models_screen.py").read_text(encoding="utf-8")
check("دليل الموديلات بلا زرّ «رابط المدير»",
      'PushButton("🔗 رابط المدير")' not in ms and "btn_link" not in ms)
from services import onboarding  # noqa: E402
check("قائمة الانطلاق بلا خطوة «رابط المدير»",
      all(k != "link" for k, _t, _h in onboarding.STEPS))
for rel in ("ui/year_dialog.py", "ui/dashboard_screen.py",
            "ui/widgets/phone_capture_dialog.py", "services/phone_capture.py",
            "services/single_instance.py"):
    code = (ROOT / rel).read_text(encoding="utf-8")
    lines = [ln for ln in code.splitlines()
             if "رابط المدير" in ln and not ln.strip().startswith("#")
             and '"""' not in ln]
    # النصوص الظاهرة وحدها (لا التعليقات ولا الوثائق)
    shown = [ln for ln in lines if ln.strip().startswith(('"', "f\"", "(\"",
                                                          "toast("))
             or "setText(" in ln or "QLabel(" in ln]
    check(f"{rel}: لا نصّ ظاهر «رابط المدير»", not shown, shown)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
win.close()
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
