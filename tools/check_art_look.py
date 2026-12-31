# -*- coding: utf-8 -*-
"""الواجهة الفنية كاملةً (5.12.148): فاتحةٌ صافية بلا سوادٍ ولا إطار.

    python3 tools/check_art_look.py

من النافذة نفسها، على كل شاشاتها: «فنية» لا يبقى فيها سطحٌ داكن ولا حدٌّ
حول لوحةٍ أو جدولٍ أو عمود، وكل كتابةٍ بتباينٍ عالٍ على أرضيتها، ولا يتغيّر
مقاسٌ في أي شاشة — و«عادية» تعيد كل شيءٍ كما كان قبلها بكسلاً ببكسل.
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
os.environ["JADEITE_GATE3D"] = "0"          # الدخول العادي بمقطعه لا بمحرّكه
T = tempfile.mkdtemp(prefix="artl_")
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
from ui.widgets import art_look, art_strip, op_tone  # noqa: E402
from ui.widgets import title_plaque  # noqa: E402
from ui.widgets.common import (fill, group_colors, make_table,  # noqa: E402
                               total_colors)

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
    """عدد الأسطر المختلفة (صفرٌ = الصورتان واحدة)."""
    if a.size() != b.size():
        return (a.width(), a.height(), b.width(), b.height())
    if a == b:
        return 0
    n = 0
    for y in range(a.height()):
        p, q = a.constScanLine(y), b.constScanLine(y)
        p.setsize(a.bytesPerLine())
        q.setsize(b.bytesPerLine())
        n += bytes(p) != bytes(q)
    return f"{n} سطر"


def lum(c):
    """السطوع النسبي (WCAG) — ومنه نسبة التباين."""
    out = 0.0
    for v, k in ((c.red(), .2126), (c.green(), .7152), (c.blue(), .0722)):
        v /= 255.0
        out += k * (v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4)
    return out


def ratio(a, b):
    a, b = lum(QtGui.QColor(a)), lum(QtGui.QColor(b))
    return (max(a, b) + .05) / (min(a, b) + .05)


def dark_blocks(im, n=16, least=150):
    """مربّعاتٌ داكنة (متوسط سطوعها دون `least`): سطحٌ داكن لا حروف —
    فالسطر المكتوب يبقى متوسّطه فاتحاً."""
    small = im.scaled(max(1, im.width() // n), max(1, im.height() // n),
                      QtCore.Qt.IgnoreAspectRatio,
                      QtCore.Qt.SmoothTransformation)
    got = {(x, y) for y in range(small.height())
           for x in range(small.width())
           if QtGui.qGray(small.pixel(x, y)) < least}
    # مربّعٌ وحيد رقمٌ كبير أو علامةُ اختيار — والسطح مربّعاتٌ متجاورة
    return [(x * n, y * n) for x, y in sorted(got)
            if sum(q in got for q in ((x + 1, y), (x - 1, y), (x, y + 1),
                                      (x, y - 1))) > 1]


print("── التباين: حروفٌ غامقة على كل أرضيةٍ فاتحة ──")
C = theme.CLEAR
pairs = [(f, b) for b in ("surface", "surface2", "bg", "hover", "goldSoft",
                          "goldSel", "goldPale", "sumBg", "hdrBg", "totBg")
         for f in ("ink", "hdrFg", "goldDim", "muted")]
pairs += [("barFg", "barBg"), ("barFg", "barBtnHi"), ("tipFg", "tipBg"),
          ("totFg", "totBg"), ("sumInk", "sumBg2"), ("green", "surface"),
          ("redText", "surface"), ("red", "surface"), ("amber", "surface")]
low = [(f, b, round(ratio(C[f], C[b]), 1)) for f, b in pairs
       if ratio(C[f], C[b]) < 7]
check("كل كتابةٍ على أرضيتها 7 إلى 1 فأكثر", not low, low)
low = [(b, round(ratio(C["disFg"], C[b]), 1)) for b in
       ("disBg", "disField", "surface") if ratio(C["disFg"], C[b]) < 4.5]
check("وحتى المعطّل ونصّ الإرشاد يُقرأ (4.5 فأكثر)", not low, low)
light = ("bg", "surface", "surface2", "hover", "focusBg", "line", "line2",
         "grid", "goldSoft", "goldSoft2", "goldSel", "goldEdge", "goldPale",
         "disBg", "disField", "barBg", "barBtn", "barBtnHi", "barEdge",
         "hdrBg", "hdrLine2", "sideItem", "tipBg", "sumBg",
         "sumBg2", "sumEdge", "totBg", "scroll")
low = [k for k in light if QtGui.QColor(C[k]).lightness() < 200]
check("وكل أرضيةٍ وحدٍّ في اللوحة فاتح", not low, low)
# 5.12.149: «ابغا اللون الأبيض يكتسح … وتفاصيل صغيره ب الأصفر»
white = ("surface", "surface2", "focusBg", "hdrBg", "barBg", "barBtn",
         "sideItem", "sumBg")
low = [k for k in white if C[k] != "#FFFFFF"]
check("والأسطح كلها بيضاء: الجداول ورؤوسها والأشرطة والأزرار", not low, low)


def warm(c):
    """كم في اللون من صفرة: الفرق بين أحمره وأزرقه."""
    q = QtGui.QColor(c)
    return q.red() - q.blue()


low = [(k, warm(C[k])) for k in ("bg", "totBg", "sumBg2", "goldSoft2",
                                 "disBg", "tipBg", "line", "scroll")
       if warm(C[k]) > 14]
check("وما ليس أبيض منها فمحايدٌ لا يصفرّ", not low, low)
check("ولا لونَ نُسي من ألوان المظهر", set(C) >= set(theme.LIGHT))
L = art_strip.LIGHT
ground = "#FBF1D8"
low = [k for k in ("title", "sub") if ratio(L[k], ground) < 7] + \
    [c for c in L["digits"] if ratio(c, ground) < 7]
check("والأرقام والعناوين على اللوحات كذلك", not low, low)
low = [k for k, (a, b, f) in art_strip.ToneBadge.COLORS.items()
       if ratio(f, b) < 6.5 or QtGui.QColor(b).lightness() < 200]
check("وشارة العملية خضراء وحمراء فاتحتان بحبرٍ غامق", not low, low)

art_strip.set_art(False)
w = MainWindow({"id": 1, "username": "admin", "full_name": "م",
                "role": "admin", "role_local": "accountant"})
w.resize(1366, 768)
w.show()
pump(1)

print("── «عادية»: لا شيء من هذا ──")
ROWS = (2, 7, 12, 20, 35, 39)          # تعود بكسلاً ببكسل
MORE = (0, 1, 3, 4, 5, 6, 8, 9, 10, 11, 13, 15, 16, 17, 18, 19, 21, 22, 23,
        24, 27, 30, 31, 33, 34, 36, 37, 38, 41, 42)


def shoot(rows, wait=.3):
    out = {}
    for r in rows:
        if r >= w.stack.count():
            continue
        w.switch(r)
        pump(wait)
        f = w.focusWidget()
        if f is not None:
            f.clearFocus()
        pump(.03)
        out[r] = (img(w.stack.currentWidget()), w.size(), img(w._subbar))
    return out


def salaries():
    """قسما «إنتاج العمال» و«ملخص قسم التصنيع» من شاشة الرواتب: ألوان
    صفوفهما وأوراق جداولهما توضع بالشيفرة، والتبديل يقع والشاشة مخفيّة."""
    w.switch(35)
    pump(.3)
    page = w.stack.currentWidget()
    tabs = next(t for t in page.findChildren(QtWidgets.QTabWidget)
                if t.isVisible() and t.count() >= 5)
    out = []
    for i in (0, 4):
        tabs.setCurrentIndex(i)
        pump(.25)
        f = w.focusWidget()
        if f is not None:
            f.clearFocus()
        pump(.03)
        out.append(img(tabs.currentWidget()))
    tabs.setCurrentIndex(0)
    pump(.05)
    w.switch(0)
    pump(.1)
    return out


shoot(ROWS)                      # كل شاشةٍ بُنيت وحُمّلت
salaries()
pay0 = salaries()
before = shoot(ROWS)
sizes = {r: v[0].size() for r, v in shoot(MORE, .12).items()}
qss = app.styleSheet()
tot0, grp0 = total_colors(), group_colors(1)
check("الألوان ألوان المظهر نفسه", theme.palette("light") is theme.LIGHT
      and not art_look.on())


def hint(edit):
    return edit.palette().color(QtGui.QPalette.PlaceholderText).name(
        QtGui.QColor.HexArgb)


def hints():
    """ألوان نصوص الإرشاد الظاهرة في السندات (الخانات الفارغة)."""
    w.switch(12)
    pump(.3)
    return [hint(e) for e in w.stack.currentWidget().findChildren(
        QtWidgets.QLineEdit) if e.isVisible() and e.placeholderText()
        and not e.text()]


hints0 = hints()
w.switch(0)
pump(.1)

# أزرار النوافذ العادية بكل أسمائها: مقاسها لا يتغيّر مع حافتها الرقيقة
row = QtWidgets.QWidget()
btns = {}
for name in ("", "ghost", "danger", "dangerBtn", "closeBtn", "homeBtn",
             "startGo", "startOpen", "homeRow", "statusLink", "dashPanel",
             "updateReady", "segBtn", ":mini", ":dense", "ghost:mini",
             "ghost:dense"):
    btns[name] = QtWidgets.QPushButton("حفظ السند", row)
    if ":" in name:
        btns[name].setObjectName(name.split(":")[0])
        btns[name].setProperty(name.split(":")[1], True)
    else:
        btns[name].setObjectName(name)


def hints_of():
    for x in btns.values():
        x.ensurePolished()
    return {k: (x.sizeHint().width(), x.sizeHint().height())
            for k, x in btns.items()}


sizes0 = hints_of()

print("── «فنية» ──")
size, nav0 = w.size(), w.side_panel.nav_w
t0 = time.perf_counter()
w._set_art(True)
app.processEvents()
took = time.perf_counter() - t0
pump(.5)
check("التبديل في لحظته", took < 6, f"{took:.1f} ث")
check("النافذة بمقاسها — لا تمدّد", w.size() == size, w.size())
check("الألوان صارت الصافية", theme.palette("light") is theme.CLEAR)
check("وصفوف الإجمالي والمجموعات معها", total_colors()[0].name().upper()
      == C["totBg"] and ratio(*group_colors(1)) > 7, total_colors()[0].name())
got = hints()
check("نصّ الإرشاد في الخانات يُقرأ", got and all(
    h.upper().endswith(C["disFg"][1:]) for h in got), got)
art = shoot(ROWS)
art.update(shoot(MORE, .2))
sizes.update({r: before[r][0].size() for r in ROWS})
# العرض نفسه تماماً، والرئيسية وحدها يعلو شريط اسمها 11 بكسلاً (من 5.12.146)
grew = [r for r in art if sizes[r].width() != art[r][0].width() or not 0 <= sizes[r].height() - art[r][0].height() <= (r == 0) * 12]
check(f"{len(art)} شاشة: مقاس كلٍّ كما في «عادية»", not grew, grew)


def shares(im):
    """(نسبة الأبيض، نسبة الأصفر) في ما يُرى من الشاشة."""
    im = im.convertToFormat(QtGui.QImage.Format_RGB888)
    p = im.constBits()
    p.setsize(im.byteCount())
    raw, step = bytes(p), im.bytesPerLine()
    n = white = gold = 0
    for y in range(0, im.height(), 4):
        line = raw[y * step:y * step + im.width() * 3]
        for r, g, b in zip(line[0::12], line[1::12], line[2::12]):
            n += 1
            if r - b > 14:
                gold += 1
            elif min(r, g, b) >= 246:
                white += 1
    return round(100 * white / n), round(100 * gold / n)


got = {r: shares(x[0]) for r, x in art.items()}
low = {r: v for r, v in got.items() if v[0] < 84 or v[1] > 7}
check("الأبيض يغطّي كل شاشة والأصفر تفاصيلُ صغيرة"
      f" (أقلّها بياضاً {min(v[0] for v in got.values())}٪ وأكثرها صفرةً"
      f" {max(v[1] for v in got.values())}٪)", not low, low)
# المشاهد ثلاثية الأبعاد صورٌ لا أسطح: تُستثنى مواضعها في السندات والفواتير
dark = {}
for r, (im, _s, _b) in art.items():
    w.switch(r)
    pump(.05)
    page = w.stack.currentWidget()
    holes = [QtCore.QRect(m.mapTo(page, QtCore.QPoint(0, 0)), m.size())
             for m in page.findChildren((art_strip.Meter, art_strip.ArtStrip))
             if m.isVisible()]
    # والموديلات صورُ أطقم
    holes += [QtCore.QRect(m.mapTo(page, QtCore.QPoint(0, 0)), m.size())
              for m in page.findChildren(QtWidgets.QLabel)
              if m.isVisible() and m.pixmap() is not None]
    got = [q for q in dark_blocks(im)
           if not any(h.adjusted(-16, -16, 16, 16).contains(*q)
                      for h in holes)]
    if got:
        dark[r] = got[:4]
check("لا سطحَ داكناً في أي شاشة", not dark, dark)
got = [dark_blocks(x)[:4] for x in salaries()]
check("ولا في قسمَي إنتاج العمال وملخص التصنيع (صفّ الإجمالي كان أسود)",
      not any(got), got)
head = w.findChild(QtWidgets.QFrame, "header")
side = w.findChild(QtWidgets.QTreeWidget, "sidebar")
for name, x in (("الشريط العلوي", head), ("شريط الحالة", w.statusBar())):
    got = dark_blocks(img(x)) if x is not None else ["غائب"]
    check(f"و{name} فاتح", not got, got[:4])

now = hints_of()
low = {k: (sizes0[k], now[k]) for k in now if now[k] != sizes0[k]}
check("ومقاس كل زرٍّ كما هو", not low, low)

print("── القائمة الجانبية: كما هي في «عادية» ──")
from ui.widgets import nav_icons  # noqa: E402
one = next(it for it, _p in w._iter_nav() if it.text(0) == "كشف حساب")


def side_same():
    return (side.iconSize() == QtCore.QSize(20, 20)
            and nav_icons.icon_for("كشف حساب").cacheKey()
            == one.icon(0).cacheKey() and w.side_panel.nav_w == nav0)


check("أيقوناتها ومقاسها وعرضها لم تتغيّر", side_same(),
      (side.iconSize(), w.side_panel.nav_w, nav0))

print("── بلا إطارات ──")
box = QtWidgets.QWidget()
box.setStyleSheet("")
lay = QtWidgets.QVBoxLayout(box)
t = make_table()
fill(t, ["أ", "ب", "ج", "د"], [[f"{i}", "1.00", "2.00", "3.00"] for i in range(5)])
grp = QtWidgets.QGroupBox("قسم")
QtWidgets.QVBoxLayout(grp).addWidget(QtWidgets.QLabel("نصّ"))
card = QtWidgets.QFrame()
card.setObjectName("card")
card.setFixedHeight(60)
tree = QtWidgets.QTreeView()
for x in (t, grp, card, tree):
    lay.addWidget(x)
box.resize(760, 640)
box.show()
pump(.3)


def edge(x):
    """أغمق نقطةٍ على محيط القطعة — إطارٌ مرسوم يظهر هنا."""
    im = img(box)
    r = QtCore.QRect(x.mapTo(box, QtCore.QPoint(0, 0)), x.size())
    pts = []
    for d in (0, 1):
        for y in range(r.top() + 24, r.bottom() - 14, 3):
            pts += [im.pixel(r.left() + d, y), im.pixel(r.right() - d, y)]
        for xx in range(r.left() + 14, r.right() - 14, 3):
            pts.append(im.pixel(xx, r.bottom() - d))
    return min(QtGui.qGray(v) for v in pts)      # وخيطُ ما بين الصفوف يبلغها


for name, x in (("الجدول", t), ("القسم", grp), ("البطاقة", card),
                ("الشجرة", tree)):
    check(f"{name}: لا حدَّ مرسوماً حوله", edge(x) >= 230, edge(x))
im = img(t.viewport())
got = {im.pixelColor(im.width() - 14, t.rowViewportPosition(i) + 6).name()
       for i in range(5)}
check("وصفوفه كلها بيضاء (لا صفَّ مظلَّلاً بين صفّين)", got == {"#ffffff"}, got)
hh = t.horizontalHeader()
im = img(hh)
top = {im.pixel(x, 4) for x in range(12, im.width() - 12)}
check("رأس الجدول سطحٌ واحد: لا خطَّ بين الأعمدة", len(top) == 1, len(top))
check("ولونه أبيض", QtGui.QColor(im.pixel(20, 4)).name() == "#ffffff")
dpr = 1.0
pl = art_strip.plate(QtCore.QSize(700, 90), dpr).toImage()
mid = [pl.pixelColor(x, y) for x, y in ((0, 45), (1, 45), (350, 0),
                                         (350, 89), (698, 45))]
check("ولوحة الذهب والنقد بلا إطارٍ ولا ركنٍ منقوش",
      all(c.lightness() > 230 for c in mid),
      [c.name(QtGui.QColor.HexArgb) for c in mid])
check("وهي شفافة على ما تحتها", all(c.alpha() < 255 for c in mid))
box.close()

print("── نوافذ وأزرار ──")
d = QtWidgets.QDialog(w)
dl = QtWidgets.QVBoxLayout(d)
b1, b2, b3 = (kit.PushButton(x) for x in ("حفظ", "إلغاء", "حذف"))
b2.setObjectName("ghost")
b3.setObjectName("danger")
c1 = QtWidgets.QCheckBox("خيار")
for x in (kit.LineEdit(), c1, b1, b2, b3):
    dl.addWidget(x)
d.resize(420, 300)
d.show()
pump(.3)
im = img(d)
check("النافذة وأزرارها بلا سواد", not dark_blocks(im, 12), dark_blocks(im, 12))


def ink_on(btn):
    """(أغمق نقطةٍ في الزرّ، أرضيته): حروفه غامقة على لونٍ فاتح."""
    q = img(btn)
    px = [q.pixel(x, y) for x in range(8, q.width() - 8, 2)
          for y in range(6, q.height() - 6)]
    return min(QtGui.qGray(v) for v in px), QtGui.qGray(q.pixel(10, 8))


for name, b in (("أساسي", b1), ("ثانوي", b2), ("حذف", b3)):
    a, g = ink_on(b)
    check(f"زرّ {name}: كتابته غامقة على أرضيةٍ فاتحة", a < 90 and g > 200,
          (a, g))
d.close()
for tone, n in ((op_tone.IN, "القبض والبيع"), (op_tone.OUT, "الصرف والمرتجع")):
    fg, bg, ed = op_tone.colors(tone)
    check(f"لون {n} فاتحٌ وحبرُه غامق", ratio(fg, bg) > 7
          and QtGui.QColor(bg).lightness() > 235
          and QtGui.QColor(ed).lightness() > 180, (fg, bg, ed))
css = title_plaque.bar_css(C) + title_plaque.heads(C)
check("وشريط الشاشة وعناوين الأقسام من اللوحة نفسها",
      C["goldBright"] in css and C["surface"] in css
      and "border-image" not in css)

print("── شاشة الدخول ──")
from ui import gate_window as gw  # noqa: E402
from ui.widgets import cinema_stage as cs  # noqa: E402
from ui.widgets.cinema_stage import CinemaStage, LightStage  # noqa: E402


def gate():
    g = gw.GateWindow()
    g.setFixedSize(1366, 768)
    g.show()
    g.prepare([])
    for _ in range(60):
        pump(.05)
        if g.card is not None and g.card.isVisible() and g._phase == "show":
            break
    pump(1.2)
    return g


g = gate()
im = img(g)
check("مع «فنية» فاتحةٌ من أول رسمة", type(g.stage) is LightStage and g.light)
half = im.copy(im.width() * 55 // 100, 0, im.width() * 45 // 100, im.height())
check("لا سوادَ خلف الحقول، والأرضية بيضاء صافية",
      not dark_blocks(half) and QtGui.QColor(im.pixel(1300, 30)).lightness()
      > 250 and QtGui.QColor(im.pixel(20, 750)).lightness() > 235
      and warm(im.pixel(20, 750)) < 10,
      dark_blocks(half)[:3])
low = [t for t in ("hello", "title", "ask", "sub")
       if ratio(g._ink(t), LightStage.NIGHT) < 7]
css = gw.gate_qss(True)
gone = [a for a, _b in gw._LIGHT_INK if a not in gw.GATE_QSS]
check("وحروفها كلها بتباينٍ عالٍ", not low and not gone
      and "#17120C" not in css and "#A2916A" not in css, (low, gone[:2]))
g.fail("تجربة")
pump(.1)
check("ورسالة الخطأ فيها مقروءة", "#A11313" in g.state.styleSheet()
      and ratio("#A11313", LightStage.NIGHT) > 7, g.state.styleSheet())

print("── الذهب والخيوط المتحركة فيها ──")
from ui.widgets import gold_threads as gt  # noqa: E402
from ui.widgets.gold_sway import BOX, PERIOD, GoldSway  # noqa: E402
st = g.stage


def wait_for(ready, most):
    end = time.monotonic() + most
    while not ready() and time.monotonic() < end:
        pump(.02)


def text_rects():
    """مواضع الكتابة والخانات كما هي على النافذة الآن."""
    out = []
    for x in g.findChildren(QtWidgets.QWidget):
        if x.objectName() in ("gateWelcome", "gateHello", "gateAsk",
                              "gateNote", "gateInput", "gateEnter",
                              "gateState", "gateRemember", "gateQuit",
                              "gateRestore") and x.isVisible():
            r = QtCore.QRect(x.mapTo(g, QtCore.QPoint()), x.size())
            if isinstance(x, QtWidgets.QLabel):
                if not x.text():
                    continue            # والنصّ في وسط سطره لا يملؤه
                n = x.fontMetrics().boundingRect(x.text()).width() + 24
                r = QtCore.QRect(r.center().x() - n // 2, r.y(), n,
                                 r.height())
            out.append(r)
    return out


cross, under = [], []
gold = GoldSway(cs.asset(cs.LIGHT_SWAY))
gold._load()
for size_ in ((1366, 768), (1280, 1024), (1280, 680), (1920, 1080),
              (2560, 1440), (1024, 768), (900, 1440), (768, 1024)):
    g.setFixedSize(*size_)
    pump(.15)
    rects = text_rects()
    x, y, bw, bh = gold.box
    corner = st._place(x + bw * .02, y)     # أول الذهب وآخره في مستطيله
    end = st._place(x + bw * .985, y + bh)
    pile_at = QtCore.QRectF(QtCore.QPointF(*corner),
                            QtCore.QPointF(*end)).toRect()
    if corner[0] < 0 or end[0] > size_[0] or end[1] > size_[1] \
            or pile_at.width() < 200 \
            or any(pile_at.intersects(r) for r in rects):
        under.append((size_, corner, end))
    threads = gt.GoldThreads(*size_)
    for sec in range(0, 120, 3):
        for k, rib in enumerate(threads.ribbons):
            for pts in rib.lines(sec):
                if any(r.contains(q.toPoint()) for q in pts for r in rects):
                    cross.append((size_, sec, k))
check("لا يمرّ خيطٌ خلف الكتابة أو الخانات (8 مقاسات · دقيقتان)",
      len(rects) > 6 and not cross, (len(rects), cross[:4]))
check("ولا الذهب، ولا تقطعه حافة الشاشة", not under, under)
check("وموضعه في الملف هو المعتمد في الرسم", tuple(gold.box) == BOX, gold.box)
g.setFixedSize(1366, 768)
pump(.2)
check("ومن أطفأ الحركة في جهازه يراها ساكنةً مكتملة",
      not st._animate and not st._beat.isActive()
      and st._threads is not None and st._threads.region.rects() != [])
was, then = [], []
for keep_, sec in ((was, 5.0), (then, 6.0)):
    pic = QtGui.QImage(1366, 768, QtGui.QImage.Format_RGB32)
    pic.fill(QtCore.Qt.white)
    pt = QtGui.QPainter(pic)
    st._threads.paint(pt, sec)
    keep_.append(pic)
    pt.end()
moved = sum(was[0].pixel(x, y) != then[0].pixel(x, y)
            for x in range(0, 1366, 3) for y in range(0, 768, 3))
check("وتتحرّك من ثانيةٍ إلى أخرى", moved > 400, moved)
check("وهي قليلةٌ بسيطة", sum(r.count for r in st._threads.ribbons) <= 9
      and all(abs(r.speed) < .25 for r in st._threads.ribbons))
check("ولا لونَ داكناً فيها", not dark_blocks(then[0]),
      dark_blocks(then[0]))
share = sum(r.width() * r.height() for r in st._threads.region.rects()) \
    / (1366 * 768)
check("ويُعاد رسم مواضعها وحدها لا الشاشة", 0 < share < .3, round(share, 2))
pace = gt.Pace()
waits = [pace.next(ms) for ms in [2] * 50 + [30] * 60 + [200] * 60]
check("والجهاز الضعيف يأخذ إطاراتٍ أقلّ ثم تسكن",
      waits[40] == gt.FRAME == 16 and 60 < waits[105] <= 75
      and waits[-1] is None, (waits[40], waits[105], waits[-1]))
live = LightStage(animate=True)
live.resize(1366, 768)
live.show()
live.start()
sway = live._sway
wait_for(lambda: sway._shown is not None, 8)
box = sway.box
part = QtCore.QRect(*(round(v * 1366 / 1920) for v in box))


def pile(sec):
    """الذهب وحده كما يُرسم عند الثانية المطلوبة."""
    for _ in range(100):
        pic = QtGui.QImage(1366, 768, QtGui.QImage.Format_RGB32)
        pic.fill(QtCore.Qt.white)
        pt = QtGui.QPainter(pic)
        sway._shown, sway._since = None, -9.0
        spot = sway.paint(pt, sec, live._place, 1.0)
        pt.end()
        if spot is not None:
            return pic, spot
        time.sleep(.03)
    return pic, None


def differ(a, b, r, step=3):
    """متوسّط الفرق بين صورتين في هذا الموضع (من 255)."""
    d = [abs(QtGui.qGray(a.pixel(x, y)) - QtGui.qGray(b.pixel(x, y)))
         for x in range(r.x(), r.right(), step)
         for y in range(r.y(), r.bottom(), step)]
    return sum(d) / len(d)


live._beat.stop()
still = live._scaled.toImage()
first, spot = pile(0.0)
apart = differ(first, still, part)
check("الذهب يبدأ من صورته الساكنة نفسها — بلا قفزة",
      spot is not None and apart < 3, (spot, round(apart, 1)))
far1, far2 = pile(PERIOD / 4)[0], pile(PERIOD * 3 / 4)[0]
check("ثم يتأرجح بزواياه", differ(far1, far2, part) > 12,
      differ(far1, far2, part))
steps = [(lambda a, b: abs((a[0] + a[1]) - (b[0] + b[1])))(
    sway.at(s / 60), sway.at((s + 1) / 60)) for s in range(60 * 30)]
check("سلساً: لا خطوةَ بين إطارين تبلغ نصف زاوية", max(steps) < .5,
      max(steps))
wide = [x for x in range(part.x(), part.right())
        if any(QtGui.QColor(first.pixel(x, y)).hsvSaturation() > 90
               for y in range(part.y(), part.bottom(), 4))]
check("وأصغر مما كان (كان أكثر من نصف الشاشة)",
      .28 < (wide[-1] - wide[0]) / 1366 < .42, (wide[-1] - wide[0]) / 1366)
rim = [QtGui.qGray(p_.pixel(x, y)) for p_ in (first, far1, far2)
       for x, y in [(x, y) for x in range(spot.x() + 1, spot.right() - 1, 5)
                    for y in (spot.y() + 1, spot.bottom() - 2)]
       + [(x, y) for y in range(spot.y() + 1, spot.bottom() - 1, 5)
          for x in (spot.x() + 1, spot.right() - 2)]]
check("ولا يُرى حدٌّ حوله: حوافّه بيضاء كالأرض", min(rim) >= 254, min(rim))
check("ولا يبقى في الذاكرة إلا الظاهر وما بعده", len(sway._ready) <= 4,
      len(sway._ready))
live._beat.start(0)
wait_for(lambda: live._pace.seen > 6, 5)
ran = live._pace.seen
live.stop()
pump(.15)
halt = live._pace.seen
pump(.3)
check("وتدور ما دامت ظاهرة، وتقف عند الدخول", ran > 4
      and live._pace.seen == halt, (ran, halt, live._pace.seen))
live.close()
g.close()

print("── المظهر الليلي ──")
theme.apply(app, theme="dark")
pump(.3)
tr = QtWidgets.QTreeView()
m = QtGui.QStandardItemModel(6, 1, tr)
tr.setModel(m)
tr.setAlternatingRowColors(True)
tr.resize(300, 260)
tr.show()
pump(.2)
q = img(tr.viewport())
rows = [q.pixelColor(250, tr.visualRect(m.index(i, 0)).center().y())
        for i in range(6)]
check("صفوف دليل الحسابات كلها داكنة (كان كل ثانٍ منها أبيض)",
      all(c.lightness() < 70 for c in rows), [c.name() for c in rows])
check("وحروف اللوحات فيه بتباينٍ عالٍ",
      ratio(art_strip.DARK["title"], "#232019") > 7)
tr.close()
theme.apply(app, theme="light")

print("── التبديل والشاشة مفتوحة ──")
w.switch(2)
pump(.3)
models = next(x for x in app.allWidgets()
              if type(x).__name__ == "ModelsScreen")
face = models._face
models.set_face("photos", save=False)
seen = []
for on in (False, True):
    w._set_art(on)
    pump(.3)
    seen.append((models.grid._ground.upper(), models._styles()["soft"]))
models.set_face(face, save=False)
check("معرض الموديلات وصفوف دليله يتبعان الاختيار في الحال", seen == [
    ("#F7F3EA", False), (theme.CLEAR["bg"].upper(), True)], seen)

print("── العودة إلى «عادية» ──")
w.switch(0)
pump(.1)
w._set_art(False)
pump(.5)
got = [diff(a, b) for a, b in zip(pay0, salaries())]
check("وقسما الرواتب كما كانا بالضبط (التبديل وهما مخفيّان)",
      got == [0, 0], got)
after = shoot(ROWS)              # بعد الرئيسية — كما في اللقطة الأولى
check("ورقة الأنماط هي هي", app.styleSheet() == qss)
check("والقائمة الجانبية بأيقوناتها الأولى ومقاسها", side_same(),
      (side.iconSize(), w.side_panel.nav_w))
g = gate()
check("وشاشة الدخول بمشهدها الأول", type(g.stage) is CinemaStage
      and not g.light and g.styleSheet() == gw.GATE_QSS, type(g.stage))
check("وبلا خيوطٍ ولا زخرفة", not hasattr(g.stage, "_threads")
      and len(g.findChildren(QtWidgets.QFrame, "gateRule")) == 2)
g.close()
check("وألوان الإجمالي والمجموعات", (total_colors(), group_colors(1))
      == (tot0, grp0))
got = hints()
check("ونصّ الإرشاد كما كان", got == hints0, (got, hints0))
for r in ROWS:
    a, b = diff(before[r][0], after[r][0]), diff(before[r][2], after[r][2])
    check(f"الشاشة {r} وشريطها كما كانا بالضبط", a == 0 and b == 0, (a, b))

print(f"\n{'✔' if not BAD else '✘'} {len(OK)} سليم · {len(BAD)} خلل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
