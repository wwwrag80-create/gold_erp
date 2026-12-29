"""زاحف الشاشات (5.12.115): يفتح **كل شاشة** ويضغط **كل زرٍّ وتبويبٍ وقائمة** فيها.

    python3 tools/check_crawl_ui.py [--part 1/4] [--yes] [--seed N]
                                    [--new factory|shop|customer]

`--new`: **حسابٌ جديد** أول دخوله — دفترٌ فارغ وصلاحيات نوعه وشاشاته هو (لا
المدير العام ولا دفترٌ مليء): ما يراه العميل الجديد أول يوم.

النافذة الرئيسية الحقيقية على دفترٍ فيه كل نوعٍ من العمليات. في كل شاشة:
التبويبات كلها، وكل قائمةٍ بخياراتها، وكل خانة اختيار، وكل زرّ (والنوافذ
التي يفتحها تُزحف أزرارها كذلك)، والنقر المزدوج على أول سطرٍ في كل جدول.

الذي يُحسب خطأً: ما ليس رسالة تحقّقٍ للمستخدم — خطأ برمجيّ (AttributeError ·
KeyError · TypeError · خطأ قاعدة بيانات …) ظهر في رسالة أو أفلت إلى Qt، **أو
ابتلعه `except` بصمت** (يُلتقط من المفسّر نفسه حيث يدعمه: Python 3.12+).
`--yes` يوافق على كل تأكيد (على القاعدة المؤقتة وحدها).
"""
import argparse
import collections
import os
import pathlib
import random
import sys
import tempfile
import time
import traceback

ap = argparse.ArgumentParser()
ap.add_argument("--part", default="")
ap.add_argument("--yes", action="store_true")
ap.add_argument("--seed", type=int, default=1)
ap.add_argument("--only", default="")
ap.add_argument("--new", default="", choices=("", "factory", "shop",
                                              "customer"))
ap.add_argument("--budget", type=float, default=0, help="ثوانٍ لكل شاشة")
A = ap.parse_args()

ROOT = pathlib.Path(__file__).resolve().parents[1]
if not A.part:                       # أربعة أجزاءٍ معاً، ونتيجةٌ واحدة
    import subprocess
    n = 4
    ps = [subprocess.Popen(
        [sys.executable, __file__, "--part", f"{i + 1}/{n}", "--seed",
         str(A.seed)] + (["--yes"] if A.yes else [])
        + (["--only", A.only] if A.only else [])
        + (["--new", A.new] if A.new else [])
        + ["--budget", str(A.budget or 12)],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        encoding="utf-8", errors="replace") for i in range(n)]
    rc = 0
    for p in ps:
        out, _ = p.communicate()
        print(out, end="")
        rc = rc or p.returncode
    print("\nالنتيجة:", "✔ كل الشاشات بلا خطأ" if not rc else "✘ في الشاشات أخطاء")
    sys.exit(1 if rc else 0)

PART, NP = map(int, A.part.split("/"))
R = random.Random(A.seed * 100 + PART)
T = pathlib.Path(tempfile.mkdtemp(prefix="crawl_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["JADEITE_STOCK_GUARD"] = "off"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy"):
    os.environ.pop(k, None)
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import socket  # noqa: E402

_conn = socket.socket.connect


def _no_net(self, addr):             # الشبكة مقطوعة: المحليّ وحده
    if isinstance(addr, tuple) and str(addr[0]) not in (
            "127.0.0.1", "localhost", "::1"):
        raise OSError("لا شبكة في الفحص")
    return _conn(self, addr)


socket.socket.connect = _no_net
socket.getaddrinfo = (lambda f: lambda h, *a, **k: f(h, *a, **k) if h in (
    None, "", "127.0.0.1", "localhost", "0.0.0.0", socket.gethostname())
    else (_ for _ in ()).throw(socket.gaierror(-2, "لا شبكة")))(
        socket.getaddrinfo)
import config  # noqa: E402

config.DB_PATH = T / "t.db"
import main  # noqa: E402
for _l, _f in main.prepare_steps():
    _f()

import sqlite3  # noqa: E402

BUGS = (AttributeError, NameError, TypeError, KeyError, IndexError,
        UnboundLocalError, ZeroDivisionError, sqlite3.Error, RecursionError,
        AssertionError, RuntimeError, ImportError)
FOUND = collections.OrderedDict()    # (أين رُفع) ← (نوعه، النصّ، الشاشة/الزرّ)
QUIET = collections.OrderedDict()
WHERE = [""]


def _spot(tb):
    """آخر سطرٍ من كود البرنامج في التتبّع."""
    at = ""
    for f in traceback.extract_tb(tb):
        if f.filename.startswith(str(ROOT)) and "/tools/" not in f.filename:
            at = f"{os.path.relpath(f.filename, ROOT)}:{f.lineno}"
    return at


def caught(tp, ex, tb, how):
    if tp is None or not issubclass(tp, BUGS):
        return
    FOUND.setdefault((_spot(tb), tp.__name__), (str(ex)[:160], WHERE[0], how))




def _hook(tp, ex, tb):
    caught(tp, ex, tb, "أفلت إلى Qt")
    if not WHERE[0]:                 # قبل بدء الزحف: الفحص نفسه تعثّر
        traceback.print_exception(tp, ex, tb)


sys.excepthook = _hook
import threading  # noqa: E402

threading.excepthook = lambda a: caught(
    a.exc_type, a.exc_value, a.exc_traceback, "في الخلفية")

# ما يبتلعه `except` بصمت — من المفسّر نفسه
if hasattr(sys, "monitoring"):
    M = sys.monitoring
    M.use_tool_id(4, "crawl")
    SEEN = collections.deque(maxlen=64)
    ROOTS = str(ROOT) + "/"

    def _raised(code, off, ex):
        fn = code.co_filename
        if not fn.startswith(ROOTS) or "/tools/" in fn:
            return None
        if not isinstance(ex, BUGS) or id(ex) in SEEN:
            return None
        SEEN.append(id(ex))
        ln = ex.__traceback__.tb_lineno if ex.__traceback__ else 0
        tb = ex.__traceback__
        while tb is not None:
            ln = tb.tb_lineno if tb.tb_frame.f_code is code else ln
            tb = tb.tb_next
        QUIET.setdefault((f"{fn[len(ROOTS):]}:{ln}", type(ex).__name__),
                         (str(ex)[:140], WHERE[0], code.co_name))
        return None
    M.register_callback(4, M.events.RAISE, _raised)
    if os.environ.get("CRAWL_QUIET"):
        M.set_events(4, M.events.RAISE)

from PyQt5 import QtCore, QtGui, QtPrintSupport, QtWidgets  # noqa: E402

for _n in ("QPageSetupDialog", "QPrintDialog", "QPrintPreviewDialog"):
    _d = getattr(QtPrintSupport, _n)      # نوافذ النظام: لا تُفتح في الفحص
    _d.exec_ = _d.exec = lambda self, *a, **k: 0
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
import full_seed  # noqa: E402
import faulthandler  # noqa: E402

faulthandler.enable()

USER = {"id": 1, "username": "admin", "full_name": "المدير",
        "role": "admin", "role_local": "accountant", "is_super": True}
SEED = {"skipped": []}
if A.new:
    from services import plan
    plan.set_current({"type": A.new, "screens": plan.pack_screens(
        plan.PRESETS[A.new], plan.preset_subs(A.new))})
    USER = {"id": 1, "username": "newuser", "full_name": "حسابٌ جديد",
            "role": "factory", "role_local": "accountant",
            "is_super": False}
else:
    with db() as c:
        SEED = full_seed.seed(c)
if SEED["skipped"]:
    print("  ✘ الدفتر التجريبي:", SEED["skipped"])

# ══ ما لا يصحّ في فحص: فتح برامج، طباعة، إغلاق، إعادة تشغيل ══
import subprocess  # noqa: E402
import webbrowser  # noqa: E402

subprocess.Popen = type("P", (), {
    "__init__": lambda s, *a, **k: None, "poll": lambda s: 0,
    "wait": lambda s, *a, **k: 0, "pid": 1, "returncode": 0, "args": [],
    "communicate": lambda s, *a, **k: (b"", b""), "stdout": None,
    "stderr": None, "stdin": None, "kill": lambda s: None,
    "terminate": lambda s: None, "__enter__": lambda s: s,
    "__exit__": lambda s, *a: None})
webbrowser.open = lambda *a, **k: True
os.startfile = lambda *a, **k: None
_exit = os._exit
os._exit = lambda *a: None
QtGui.QDesktopServices.openUrl = staticmethod(lambda *a, **k: True)
QtCore.QProcess.startDetached = staticmethod(lambda *a, **k: (True, 1))
QtWidgets.QApplication.quit = staticmethod(lambda *a: None)
QtWidgets.QApplication.exit = staticmethod(lambda *a: None)
for n in ("getSaveFileName", "getOpenFileName", "getOpenFileNames"):
    setattr(QtWidgets.QFileDialog, n, staticmethod(lambda *a, **k: ("", "")))
QtWidgets.QFileDialog.getExistingDirectory = staticmethod(
    lambda *a, **k: "")
QtWidgets.QInputDialog.getText = staticmethod(
    lambda *a, **k: ("نص", True) if A.yes else ("", False))
QtWidgets.QInputDialog.getItem = staticmethod(
    lambda p, t, l, items=(), *a, **k: ((list(items) or [""])[0], A.yes))
for n in ("getInt", "getDouble"):
    setattr(QtWidgets.QInputDialog, n, staticmethod(lambda *a, **k: (1, A.yes)))
MENU_LEFT = [0]


def _menu(self, *a, **k):
    """قائمةٌ تنبثق: خياراتها ذات الفعل تُضغط كلها، وما يُنتظر جوابه
    (`act = menu.exec_()`) يُعاد خيارٌ لم يُجرَّب، ويُضغط الزرّ مرةً أخرى."""
    todo, mine = [], (WHERE[0], "قائمة منبثقة")
    subs = [self] + self.findChildren(QtWidgets.QMenu)
    for a_ in [x for m_ in subs for x in m_.actions()]:
        tx = a_.text()
        if tx and a_.isEnabled() and not a_.menu() \
                and not any(x in tx for x in SKIP) and not DONE[mine + (tx,)]:
            todo.append((a_, tx))
    MENU_LEFT[0] = max(0, len(todo) - 1)
    if not todo:
        return None
    a_, tx = todo[0]
    DONE[mine + (tx,)] += 1
    keep = WHERE[0]
    WHERE[0] = f"{keep} ‹ خيار «{tx[:30]}»"
    try:
        a_.trigger()                 # المربوط بفعلٍ يعمل · وغيره يُعاد جوابه
    finally:
        WHERE[0] = keep
    return a_


def press(name, fn, obj):
    """يضغط، وما يفتح قائمةً يُضغط ثانيةً لكل خيارٍ لم يُجرَّب."""
    for _ in range(25):
        MENU_LEFT[0] = 0
        act(name, fn)
        if not MENU_LEFT[0] or not alive(obj):
            return


QtWidgets.QMenu.exec_ = QtWidgets.QMenu.exec = _menu

from ui import kit  # noqa: E402


def books():
    """عيوب الدفتر الآن: قيدٌ غير متوازن · مستندٌ يخالف قيده · أخطاء
    المدقّق المحاسبي — تُقارَن قبل الزحف وبعده."""
    from models import doc_check, self_audit
    with db(readonly=True) as c:
        bad = {f"قيد {r[0]} غير متوازن" for r in c.execute(
            "SELECT e.id FROM journal_entries e JOIN journal_lines l"
            " ON l.entry_id=e.id WHERE e.is_deleted=0 GROUP BY e.id HAVING"
            " ABS(SUM(l.cash_debit-l.cash_credit))>0.005"
            " OR ABS(SUM(l.gold_debit-l.gold_credit))>0.0005")}
        bad |= {f"{m['kind']} {m['doc']}: {m['problems'][0]}"
                for m in doc_check.mismatches(c, limit=200)}
        bad |= {f"{t}: {d}"[:300] for s_, t, d, _ in self_audit.scan(c)
                if s_ == self_audit.ERROR}
    return bad


BOOKS0 = books()
if BOOKS0:
    print("  ✘ الدفتر التجريبي قبل الزحف:", *sorted(BOOKS0), sep="\n      ")
SAID = collections.Counter()


def _message(parent, text, title="", kind="info",
             buttons=(("ok", "موافق", "primary"),), detail="", default=None):
    tp, ex, tb = sys.exc_info()
    if tp is not None:
        caught(tp, ex, tb, "ظهر للمستخدم")
    SAID[(kind, str(text)[:90])] += 1
    keys = [b[0] for b in buttons]
    if A.yes:
        return keys[0]
    return default if default is not None else (
        next((k for k in keys if k in ("no", "cancel", "later")), keys[-1]))


kit.message = _message
for n in ("information", "warning", "critical", "about"):
    setattr(QtWidgets.QMessageBox, n,
            staticmethod(lambda *a, **k: QtWidgets.QMessageBox.Ok))
QtWidgets.QMessageBox.question = staticmethod(
    lambda *a, **k: QtWidgets.QMessageBox.Yes if A.yes
    else QtWidgets.QMessageBox.No)
try:
    from services import browser_print, print_viewer
    browser_print.open_document = lambda *a, **k: None
    for n in ("open_html", "show", "open_viewer"):
        if hasattr(print_viewer, n):
            setattr(print_viewer, n, lambda *a, **k: None)
except Exception:                                    # noqa: BLE001
    pass
try:
    kit.apply(app)
except Exception:                                    # noqa: BLE001
    pass

DEPTH = [0]
END = [0.0]
WINS = collections.Counter()
DONE = collections.Counter()
# أزرارٌ تُغلق البرنامج أو تمسح القاعدة كلها — لها فحوصها وحدها
SKIP = ("خروج", "تسجيل الخروج", "إغلاق البرنامج", "إعادة التشغيل",
        "تصفير النظام", "مسح كل", "استعادة", "بدء سنة", "حذف كل")


def pump(n=2):
    for _ in range(n):
        app.processEvents()


def _exec(self, *a, **k):
    """نافذةٌ فُتحت: تُعرض وتُزحف أزرارها (مستوىً واحداً) ثم تُغلق."""
    if DEPTH[0] >= 2 or time.time() > END[0]:
        return QtWidgets.QDialog.Rejected
    DEPTH[0] += 1
    keep = WHERE[0]
    WINS[type(self).__name__ + " " + self.windowTitle()[:40]] += 1
    try:
        WHERE[0] = f"{keep} ‹ نافذة {type(self).__name__}"
        self.show()
        pump()
        crawl(self)
        self.hide()
    finally:
        DEPTH[0] -= 1
        WHERE[0] = keep
    return QtWidgets.QDialog.Accepted if A.yes else QtWidgets.QDialog.Rejected


QtWidgets.QDialog.exec_ = QtWidgets.QDialog.exec = _exec


def alive(w):
    try:
        return w.isVisible() and w.isEnabled()
    except RuntimeError:
        return False


def label(b):
    try:
        return (b.text() or b.toolTip() or b.objectName()
                or type(b).__name__).replace("\n", " ")[:40]
    except RuntimeError:
        return "?"


class Left(Exception):
    """زرٌّ نقل إلى شاشةٍ أخرى — يُعاد إلى الشاشة ويُكمل من حيث وقف."""


HOME = [None]
TRAIL = open(T / "trail.txt", "w", encoding="utf-8") \
    if os.environ.get("CRAWL_TRAIL") else None


def act(name, fn, once=False):
    keep = WHERE[0]
    if once:                         # تبويبٌ أو قائمةٌ أو زرٌّ جُرّب من قبل
        if DONE[(keep, name)]:
            return
        DONE[(keep, name)] += 1
    WHERE[0] = f"{keep} › {name}"
    if TRAIL is not None:            # آخر ضغطةٍ قبل انهيارٍ أصليّ إن وقع
        TRAIL.write(WHERE[0] + "\n")
        TRAIL.flush()
    try:
        fn()
        pump(1)
    except Left:
        raise
    except BaseException as e:                       # noqa: BLE001
        caught(type(e), e, e.__traceback__, "أفلت")
        if isinstance(e, KeyboardInterrupt):
            raise
    WHERE[0] = keep
    if DEPTH[0] == 0 and HOME[0] is not None \
            and win._current_row != HOME[0]:
        raise Left()


def fill(root):
    for sp in root.findChildren(QtWidgets.QAbstractSpinBox):
        if alive(sp) and hasattr(sp, "setValue") and not sp.isReadOnly():
            act("ملء رقم", lambda sp=sp: sp.setValue(type(sp.value())(
                R.choice((1, 2, 5, 18, 250)))))
    for le in root.findChildren(QtWidgets.QLineEdit):
        if alive(le) and not le.isReadOnly() and not le.text() \
                and not isinstance(le.parent(), (QtWidgets.QAbstractSpinBox,
                                                 QtWidgets.QComboBox)):
            act("ملء نصّ", lambda le=le: le.setText(R.choice(
                ("712", "713", "0010", "نصّ تجريبي", "9001"))))


def crawl(root, tabs=True):
    if tabs:
        for tw in root.findChildren(QtWidgets.QTabWidget):
            if not alive(tw) or tw.count() < 2:
                continue
            for i in range(tw.count()):
                if time.time() > END[0]:
                    return
                act(f"تبويب {tw.tabText(i)}", lambda i=i: tw.setCurrentIndex(i))
                keep = WHERE[0]
                WHERE[0] = f"{keep} › {tw.tabText(i)}"
                try:
                    crawl(tw.widget(i), tabs=False)
                finally:
                    WHERE[0] = keep
    for cb in root.findChildren(QtWidgets.QComboBox):
        if time.time() > END[0]:
            return
        if not alive(cb) or cb.count() < 2:
            continue
        was = cb.currentIndex()
        idx = list(range(cb.count()))
        if len(idx) > 8:
            idx = R.sample(idx, 8 if len(idx) <= 40 else 3)
        if was < 0:                      # خانة بحثٍ فارغة: تبقى على اختيار
            was = idx[-1]
        for i in idx:
            act(f"قائمة «{cb.itemText(i)[:24]}»",
                lambda i=i: cb.setCurrentIndex(i), once=True)
        act("قائمة", lambda: cb.setCurrentIndex(was))
    for ck in root.findChildren(QtWidgets.QCheckBox) \
            + root.findChildren(QtWidgets.QRadioButton):
        if alive(ck):
            lb = label(ck)
            act(f"خانة «{lb}»", ck.click, once=True)
            act(f"خانة «{lb}» ثانيةً", lambda: alive(ck) and ck.click(),
                once=True)
    for nt, t in enumerate(root.findChildren(QtWidgets.QAbstractItemView)):
        if time.time() > END[0]:
            return
        try:
            m = t.model()
            if not alive(t) or m is None or not m.rowCount():
                continue
            ix = m.index(0, 1)
            ix = ix if ix.isValid() else m.index(0, 0)
        except RuntimeError:
            continue

        def dbl(t=t, ix=ix):
            t.setCurrentIndex(ix)
            t.clicked.emit(ix)
            t.doubleClicked.emit(ix)
            if hasattr(t, "cellDoubleClicked"):
                t.cellDoubleClicked.emit(ix.row(), ix.column())
            if hasattr(t, "itemDoubleClicked") and hasattr(t, "item") \
                    and isinstance(t, QtWidgets.QTableWidget) \
                    and t.item(ix.row(), ix.column()):
                t.itemDoubleClicked.emit(t.item(ix.row(), ix.column()))
        act(f"نقرتان على أول سطر {nt}", dbl, once=True)

        def ctx(t=t, ix=ix):
            if t.contextMenuPolicy() == QtCore.Qt.CustomContextMenu:
                t.customContextMenuRequested.emit(t.visualRect(ix).center())
        if not DONE[(WHERE[0], f"أيمن {nt}")]:
            DONE[(WHERE[0], f"أيمن {nt}")] += 1
            press(f"الزرّ الأيمن على سطر {nt}", ctx, t)
    if A.yes:                            # خاناتٌ مملوءة فيُرحَّل فعلاً
        fill(root)
    btns = [b for b in root.findChildren(QtWidgets.QAbstractButton)
            if not isinstance(b, (QtWidgets.QCheckBox,
                                  QtWidgets.QRadioButton))]
    if A.seed > 1:
        R.shuffle(btns)
    for b in btns:
        if time.time() > END[0]:
            return
        if not alive(b):
            continue
        lb = label(b)
        key = (WHERE[0], lb)
        if any(x in lb for x in SKIP) or DONE[key] >= 2:
            continue
        DONE[key] += 1
        try:
            menu = b.menu() if hasattr(b, "menu") else None
        except RuntimeError:
            continue
        if menu is None:
            press(f"زرّ «{lb}»", b.click, b)
            continue
        for a in list(menu.actions()):       # قائمةٌ منسدلة: كل خيارٍ فيها
            try:
                tx = a.text()
            except RuntimeError:
                break
            if tx and a.isEnabled() and not any(x in tx for x in SKIP):
                act(f"زرّ «{lb}» ‹ {tx[:30]}", a.trigger, once=True)


import ui.main_window as mw  # noqa: E402

t0 = time.time()
win = mw.MainWindow(USER)
win.close = lambda *a: True
win.resize(1366, 768)
win.show()
pump(4)
titles = {}
for w, it in win._items.items():
    if it is not None:
        titles[id(w)] = it.text(0)
rows = [i for i in range(len(win.screens)) if i % NP == PART - 1]
n_ok = 0
for row in rows:
    s = win.screens[row]
    name = titles.get(id(s), f"شاشة {row}")
    if A.only and A.only not in name:
        continue
    WHERE[0] = name
    END[0] = time.time() + (A.budget or 60)
    t1 = time.time()
    # شاشةٌ تتجمّد: يُطبع أين وقفت ويُنهى الفحص — لا ينتظر بلا نهاية
    faulthandler.dump_traceback_later((A.budget or 60) + 45, exit=True)
    back = 0
    while back < 60 and time.time() < END[0]:
        HOME[0] = None
        WHERE[0], DEPTH[0] = name, 0
        act("فتح", lambda: win.switch(row))
        pump(2)
        w = getattr(win.screens[row], "real", None) or win.screens[row]
        if back == 0:
            act("تحديث", lambda: getattr(w, "refresh", lambda: None)())
        HOME[0] = row
        try:
            crawl(w)
            break
        except (Left, RuntimeError):     # انتقل إلى شاشةٍ أخرى: يعود
            back += 1
        except Exception:                # noqa: BLE001 — عيبٌ في الفحص نفسه
            traceback.print_exc()
            back += 1
    HOME[0] = None
    for tw in QtWidgets.QApplication.topLevelWidgets():
        if tw is not win and isinstance(tw, QtWidgets.QDialog) \
                and tw.isVisible():
            tw.hide()
    n_ok += 1
    if os.environ.get("CRAWL_TIMES"):
        print(f"    {time.time() - t1:5.1f}s {name} · عاد {back}")
# القائمة العلوية وشريط الحالة: أزرار النافذة الرئيسية نفسها
if PART == 1 and not A.only:
    WHERE[0], HOME[0], DEPTH[0] = "النافذة الرئيسية", None, 0
    END[0] = time.time() + 2 * (A.budget or 60)
    stack = getattr(win, "stack", None)
    for b in win.findChildren(QtWidgets.QAbstractButton):
        try:
            if stack is not None and stack.isAncestorOf(b):
                continue
        except RuntimeError:
            continue
        if alive(b) and not any(x in label(b) for x in SKIP):
            menu = b.menu() if hasattr(b, "menu") else None
            if menu is None:
                press(f"زرّ «{label(b)}»", b.click, b)
    for a_ in win.findChildren(QtWidgets.QAction):
        try:
            tx, on = a_.text(), a_.isEnabled() and not a_.menu()
            up = a_.parent()
            while up is not None:        # معاينة Qt الأصلية لم تُعرض هنا
                on = on and not isinstance(
                    up, QtPrintSupport.QPrintPreviewDialog)
                up = up.parent()
        except (RuntimeError, AttributeError):
            continue
        if tx and on and not any(x in tx for x in SKIP):
            act(f"خيار «{tx[:40]}»", a_.trigger, once=True)
if hasattr(sys, "monitoring"):
    sys.monitoring.set_events(4, 0)

# ما هو مقصود: «جرّب ثم انصرف» في مواضع معروفة لا خطأ فيها
OKAY = ()
print(f"── الجزء {A.part}: {n_ok} شاشة · {sum(DONE.values())} ضغطة"
      f" · {len(WINS)} نافذة · {time.time() - t0:.0f}ث")
if os.environ.get("CRAWL_WINS"):
    print("   ", " | ".join(WINS))
for (at, tp), (msg, where, how) in FOUND.items():
    print(f"  ✘ {tp} في {at}: {msg}\n      {where} ({how})")
HURT = sorted(books() - BOOKS0)
for x in HURT:
    print(f"  ✘ الدفتر بعد الزحف: {x}")
if os.environ.get("CRAWL_QUIET"):
    for (at, tp), (msg, where, fn) in QUIET.items():
        print(f"  · {tp} في {at} {fn}: {msg}  ← {where}")
if os.environ.get("CRAWL_SAID"):
    for (k, tx), n in SAID.most_common():
        if k == "error":
            print(f"  ! ×{n} {tx!r}")
sys.stdout.flush()
_exit(1 if FOUND or HURT or BOOKS0 or SEED["skipped"] else 0)
