"""لوحة اسم الشاشة (5.12.146): لكل شاشةٍ لوحتها، و«عادية» تعيد كل شيءٍ كما كان.

    python3 tools/check_title_plaque.py [مجلد_الصور]

يمرّ على كل شاشات القائمة: لكلٍّ مجسّمها وصورته في البرنامج، والاسم كاملٌ
داخل اللوحة لا يقع على جاره في أي عرض، والشريط بارتفاعه نفسه وعدد أسطره،
ولا يدور حسابه بلا توقّف. ثم «عادية»: كل شاشةٍ نقطةً بنقطة كما كانت، وأوراق
تنسيق الخانات (التاريخ وغيره) لم تُمسّ.
"""
import os
import pathlib
import re
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="plaque_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from ui import kit, styles  # noqa: E402

styles.apply(app)
from ui.main_window import NAV_KEY_ROLE, MainWindow  # noqa: E402
from ui import theme  # noqa: E402
from ui.widgets import art_strip as art  # noqa: E402
from ui.widgets import title_plaque as tp  # noqa: E402

OK, BAD = [], []
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
if OUT:
    OUT.mkdir(parents=True, exist_ok=True)


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


def pump(s=.05):
    e = time.time() + s
    while time.time() < e:
        app.processEvents()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        time.sleep(.003)


win = MainWindow({"id": 1, "username": "admin", "full_name": "المدير",
                  "role": "admin", "role_local": "accountant"})
win.resize(1366, 768)
win.show()
pump(.4)
plaque, bar = win.title_plaque, win._subbar
rows = [i for i, s in enumerate(win.screens) if win._items.get(s) is not None]
node = lambda i: win._items[win.screens[i]]  # noqa: E731
key = lambda i: node(i).data(0, NAV_KEY_ROLE)  # noqa: E731

print("── لكل شاشةٍ مجسّمها ──")
lost = [key(i) for i in rows if key(i) not in tp.SCREENS]
check(f"كل شاشات القائمة ({len(rows)}) لها لوحة", not lost, lost)
arts = [tp.SCREENS[key(i)] for i in rows if key(i) in tp.SCREENS]
check("ولكل شاشةٍ مجسّمٌ لا يشاركها فيه غيرها",
      len(set(arts)) == len(arts), [a for a in arts if arts.count(a) > 1])
need = set(tp.SCREENS.values()) | {tp.OTHER}
bad = [n for n in need if tp.emblem(n, 42, 1.0) is None]
check(f"وصوره ({len(need)}) في البرنامج وتُقرأ", not bad, bad)
from ui.widgets import nav_icons  # noqa: E402
check("وكل ما له أيقونةٌ في القائمة له لوحة (ومنه الإدارة العليا)",
      not [k for k in nav_icons.ICONS if k not in tp.SCREENS
           and k not in ("الإدارة والتقارير", "الإدارة العليا")],
      [k for k in nav_icons.ICONS if k not in tp.SCREENS])


def visit(row, wait=.12, clean=False):
    if clean:
        win.switch(0)            # بلا شاشةٍ سابقة يذكرها زرّ «رجوع»
    win.switch(row)
    pump(wait)


def shot():
    win.setFocus()
    pump(.12)
    return win.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)


def two():
    return win._subbar_fit._two


print("── عادية: الافتراضي كما كان ──")
SAMPLE = [r for r in rows if key(r) in (
    "مبيعات/مرتجعات", "سندات قبض/صرف", "رواتب العمال والإدارة",
    "الإقفال السنوي", "الجرد الفعلي", "المبيعات الضريبية",
    "تسوية فواقد الورشة", "تحليل مبيعات العملاء")]
sheet0 = win.stack.styleSheet()
high, lines = {}, {}
for r in rows:
    visit(r, .03)
    high[r] = bar.height()
check("الاسم والمسار والأيقونة ظاهرة، واللوحة مخفية",
      win.crumb.isVisible() and win.page_path.isVisible()
      and win.page_icon.isVisible() and not plaque.isVisible())
before = {}
for r in SAMPLE:
    visit(r, .25, True)
    before[r] = shot()
WIDTHS = (1920, 1366, 1280, 1100, 1024, 800)
for w in WIDTHS:
    win.resize(w, 768)
    for r in SAMPLE:
        visit(r, .12)
        lines[w, r] = two()
win.resize(1366, 768)
tops = lambda: len([w for w in app.topLevelWidgets() if w.isVisible()])  # noqa
base = tops()

print("── فنية: كل شاشة ──")
win._set_art(True)
pump(.2)


def inside():
    """اللوحة داخل الشريط ولا تقع على جارٍ، والاسم كاملٌ فيها."""
    out = []
    me = plaque.geometry()
    if not bar.rect().contains(me):
        out.append(("خارج", me.getRect(), bar.rect().getRect()))
    for w in bar.findChildren(QtWidgets.QWidget,
                              options=QtCore.Qt.FindDirectChildrenOnly):
        if w is not plaque and w.isVisible() and w.geometry().intersects(me):
            out.append(("فوق", type(w).__name__, w.geometry().getRect()))
    big, _s = plaque._fonts()
    room = plaque.width() - 30 - (plaque._art_w(plaque.tight)
                                  if plaque.width() >= plaque.width_for(
                                      False, tp.SNUG) - 2 else 0)
    f = art.fit_font(big, plaque.text(), room - 1)
    if f.pixelSize() < 11 or QtGui.QFontMetricsF(f).horizontalAdvance(
            plaque.text()) > room:
        out.append(("الاسم", f.pixelSize(), room))
    return out


drawn = []          # كل رسمةٍ ظهرت: (الاسم، عرض المجسّم فيها)
_raw_paint = tp.TitlePlaque.paintEvent


def _paint(self, ev):
    _raw_paint(self, ev)
    drawn.append((self.text(), self._key[-1]))


tp.TitlePlaque.paintEvent = _paint
wrong, tall, hidden = [], [], []
for r in rows:
    visit(r, .05)
    if (not plaque.isVisible() or plaque.text() != node(r).text(0)
            or plaque._art != tp.SCREENS[key(r)]
            or win.crumb.isVisible() or win.page_icon.isVisible()
            or win.page_path.isVisible()):
        wrong.append((key(r), plaque.text(), plaque._art))
    if bar.height() != high[r]:
        tall.append((key(r), high[r], bar.height()))
    if not drawn or drawn[-1][0] != plaque.text() or not drawn[-1][1]:
        hidden.append((key(r), drawn[-1:]))
    p = inside()
    if p:
        wrong.append((key(r), p))
    if OUT:
        bar.grab().save(str(OUT / f"bar_{r:02d}.png"))
check("كل شاشةٍ باسمها ومجسّمها، والاسم كامل لا يقع على جاره", not wrong,
      wrong[:4])
check("وارتفاع الشريط لم يتغيّر في أي شاشة", not tall, tall[:4])
check("والمجسّم ظاهرٌ في كل الشاشات على 1366", not hidden, hidden)
blink = []
for a in SAMPLE[:4]:
    for r in SAMPLE:
        visit(a, .3)
        drawn.clear()
        visit(r, .3)
        if not all(w for _n, w in drawn):
            blink.append((key(a), key(r), drawn[:6]))
check("ولا يغيب لحظةً عند الدخول ثم يعود (لا رمشة)", not blink, blink[:3])
bad, more = [], []
for w in WIDTHS:
    win.resize(w, 768)
    for r in SAMPLE:
        visit(r, .12)
        p = inside()
        if p:
            bad.append((w, key(r), p))
        if two() and not lines[w, r]:
            more.append((w, key(r)))
check("وعلى كل عرض (1920 → 800) الاسم كاملٌ في مكانه", not bad, bad[:3])
check("ولا ينقسم الشريط سطرين حيث كان سطراً", not more, more)
check("ولا تفرض اللوحة عرضاً على النافذة", win.minimumSizeHint().width() <= 800
      or win.width() == 800, (win.width(), win.minimumSizeHint().width()))

print("── لون العملية · الاسم المعدَّل · الرئيسية ──")
win.resize(1366, 768)
sale = next(r for r in rows if key(r) == "مبيعات/مرتجعات")
visit(sale, .3)
scr = getattr(win.screens[sale], "real", win.screens[sale])


def bar_tone():
    """لون خيط الشريط كما يُرى: أخضر أو أحمر — وأرضيته بيضاء (5.12.149)."""
    pump(.05)
    im = bar.grab().toImage()
    q = im.pixelColor(bar.width() // 2, bar.height() - 9)
    if q.name() != "#ffffff":
        return "أرضيته " + q.name()
    q = im.pixelColor(bar.width() // 2, bar.height() - 2)
    if q.lightness() < 190:
        return "داكن " + q.name()
    return "in" if q.green() > q.red() else "out"


t1 = bar_tone()
win.set_page_tone("out", "مرتجع بيع")
t2 = bar_tone()
win.set_page_tone("in", "فاتورة بيع")
t3 = bar_tone()
check("أخضر فاتح للبيع وأحمر فاتح للمرتجع", (t1, t2, t3)
      == ("in", "out", "in"), (t1, t2, t3))
old = node(sale).text(0)
node(sale).setText(0, "مبيعات المحل")
visit(rows[0])
visit(sale)
check("واسمٌ غيّره المستخدم يظهر باسمه مع مجسّم الشاشة نفسه",
      plaque.text() == "مبيعات المحل" and plaque._art == "sale",
      (plaque.text(), plaque._art))
node(sale).setText(0, old)
visit(0)
check("والرئيسية بلوحتها (اسم المنشأة أو «الرئيسية»)",
      plaque.isVisible() and plaque._art == "home" and plaque.text(),
      plaque.text())

print("── لا حساب يدور بلا توقّف ──")
n = [0]
fit = win._subbar_fit
raw = fit.fit


def counted():
    n[0] += 1
    raw()


fit._timer.timeout.disconnect()
fit._timer.timeout.connect(counted)
busy = []
for on in (True, False):
    win._set_art(on)
    for w in (1280, 1024):
        win.resize(w, 768)
        for r in (rows[0], sale):
            visit(r, .45)
            n[0] = 0
            pump(.35)
            if n[0] > 2:
                busy.append((on, w, key(r), n[0]))
check("الشريط ساكنٌ بعد أن يستقرّ (كان 46 حساباً في الثانية)", not busy, busy)

print("── عادية من جديد: كل شيءٍ كما كان ──")
win.resize(1366, 768)
win._set_art(True)
pump(.2)
rules = lambda q: re.sub(r"#[0-9A-Fa-f]{6}|rgba?\([^)]*\)", "·", q)  # noqa
check("عناوين الأقسام لوحاتٌ **فوق** أوراق الخانات لا مكانها",
      rules(win.stack.styleSheet()).startswith(rules(sheet0.rstrip())[:4000])
      and (not kit.ACTIVE or "QGroupBox::title" in win.stack.styleSheet()),
      (len(sheet0), len(win.stack.styleSheet())))
win._set_art(False)
pump(.3)
check("وأوراق تنسيق الخانات عادت حرفاً بحرف",
      win.stack.styleSheet().rstrip() == sheet0.rstrip(),
      (len(sheet0), len(win.stack.styleSheet())))
diff = []
for r in SAMPLE:
    visit(r, .25, True)
    now = shot()
    if now != before[r]:
        diff.append(key(r))
        if OUT:
            before[r].save(str(OUT / f"was_{r}.png"))
            now.save(str(OUT / f"now_{r}.png"))
check(f"و{len(SAMPLE)} شاشاتٍ نقطةً بنقطة كما كانت قبل «فنية»", not diff, diff)
check("ولا نافذةَ تظهر مع التبديل", tops() == base, (base, tops()))
win._set_art(True)
visit(sale)
win._set_theme("dark")
pump(.3)
dark = plaque.isVisible() and theme.DARK["goldPale"] in bar.styleSheet()
win._set_theme("light")
pump(.3)
check("والمظهر الداكن يُبقيها", dark and plaque.isVisible())

print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
