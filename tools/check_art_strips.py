"""الأشرطة الفنية (5.12.145): السندات، والمبيعات والمشتريات ومرتجعاتها.

    python3 tools/check_art_strips.py [مجلد_الصور]

من الشاشات نفسها: الشريط يعرض ما في الخانات وما سُجّل في السند بالضبط،
والسبيكة بعيارها، ولونه يتبع العملية، والصور موجودةٌ في البرنامج — ولا
يفرض عرضاً على الشاشة (لا تمدّد ولا سحب)، ولا تُقصّ كتابته في أي مقاسٍ،
ويُرسم مرةً واحدة ثم من الذاكرة، ويسكت مع إطفاء التأثيرات. وهو اختيارٌ من
«⚙ عرض ← 🖼 اللوحات والأشرطة»: فنية لمن يفعّلها، أو عادية كما كانت — والتبديل
في الحال يعيد الشاشة نقطةً بنقطة ولا يمسّ ما كُتب.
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
T = tempfile.mkdtemp(prefix="art_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
app.setStyle("Fusion")
import main  # noqa: E402

for _l, _f in main.prepare_steps():
    _f()
from ui import styles, theme  # noqa: E402

styles.apply(app)
from database.database import db  # noqa: E402
from models import inventory  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import gold_math, numfmt as nf  # noqa: E402
from ui.widgets import art_strip as art, effects  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402
import ui.vouchers_screen as vs  # noqa: E402

OK, BAD, ERR = [], [], []
for m in (ss, vs):
    m.err = lambda w, e, *a, **k: ERR.append(str(e))
USER = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
        "role_local": "accountant"}
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else None
if OUT:
    OUT.mkdir(parents=True, exist_ok=True)


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def pump(s=.05):
    e = time.time() + s
    while time.time() < e:
        app.processEvents()
        time.sleep(.004)


check("الافتراضي عادية كما كانت — والفنية لمن يفعّلها", not art.art_on())
art.set_art(True)


def pick(cb, v):
    i = cb.findData(v)
    assert i >= 0, v
    cb.setCurrentIndex(i)


with db() as c:
    A = add_entity(c, "عميل النور", "customer", username="t",
                   open_gold=1250.5, open_cash=98765.4,
                   opening_date="2020-01-01")
    S = add_entity(c, "مورد الأطقم", "supplier", username="t",
                   vat_number="300000000000003")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"K{i}", "gold": 20 + i, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 9} for i in range(4)],
        "2020-02-01", "t")

print("── 1) الصور في البرنامج نفسه")
names = ["gold18", "gold21", "gold22", "gold24", "cash", "sale", "buy"]
sz = {n: (art.scene(n).width(), art.scene(n).height())
      if art.scene(n) is not None else None for n in names}
check("سبع صورٍ بنسبتها", all(v and abs(v[0] / v[1] - art.RATIO) < .02
                              for v in sz.values()), sz)
tot = sum((art.ART / f"{n}.webp").stat().st_size for n in names)
check(f"وخفيفة ({tot // 1024} ك.ب كلها)", tot < 900 * 1024, tot)
im = art.scene("gold21").toImage()
check("وخلفيتها شفافة", im.pixelColor(2, 2).alpha() < 40,
      im.pixelColor(2, 2).alpha())

print("── 2) سندات القبض والصرف")
V = vs.VouchersScreen(USER)
V.resize(1330, 700)
V.show()
V.refresh()
pump(.2)
g, k = V.g_strip, V.c_strip
V.g_weight.setValue(18.75)
pick(V.g_karat, 21)
V.c_amount.setValue(3200)
eq = nf.f2(gold_math.to_base_karat(18.75, 21))
check("الذهب المكتوب في شريطه بعياره ومكافئه", g.state["value"] == "18.75"
      and "21" in g.state["unit"] and eq in g.state["sub"]
      and not g.state["empty"], g.state)
check("والسبيكة بالعيار المختار", g._art == "gold21", g._art)
for kt in (18, 22, 24):
    pick(V.g_karat, kt)
    check(f"عيار {kt} ← سبيكته", g._art == f"gold{kt}", g._art)
check("والنقد في شريطه وصندوقه", k.state["value"] == "3,200.00"
      and k.state["sub"] == V.c_target.currentText(), k.state)
pick(V.g_karat, 21)
V.add_gold_row()
V.add_cash_row()
V.g_weight.setValue(10)
pick(V.g_karat, 18)
V.add_gold_row()
want = nf.f2(gold_math.to_base_karat(18.75, 21) + 10)
check("المسجّل في السند = مجموع أسطره", g.state["total"] == want
      and g.state["total_sub"] == "سطران" and k.state["total"] == "3,200.00"
      and k.state["total_sub"] == "سطرٌ واحد", (g.state, k.state, want))
check("وما كُتب عاد صفراً بعد الإضافة", g.state["empty"]
      and g.state["value"] == "0.00" and k.state["empty"], g.state)
check("وهو ما في إجمالي السند تحت الجدول", want in V.rows_total.text()
      and "3,200.00" in V.rows_total.text(), V.rows_total.text())
V.rows_table.setCurrentCell(0, 0)
V.del_row()
check("وحذف السطر ينقصه", g.state["total"] == "10.00", g.state)
V.rows = []
V.render_rows()
check("وبعد إفراغ السند: صفر", g.state["total"] == "0.00"
      and k.state["total_sub"] == "بلا أسطر", (g.state, k.state))
check("لا خطأ في الشاشة", not ERR, ERR)

print("── 3) المقاسات: لا تمدّد ولا قصّ")
need = V.minimumSizeHint().width()
check("الشريط لا يفرض عرضاً", g.minimumSizeHint().width() <= 120
      and g.sizePolicy().horizontalPolicy() == QtWidgets.QSizePolicy.Ignored,
      need)




def clipped(m, w, h):
    """أسطر الشريط التي لا يسعها مكانها — بمقاس الخط الذي تُرسم به."""
    m.setFixedSize(w, h)
    bad, real = [], art.fit_font

    def spy(font, text, width, least=9):
        f = real(font, text, width, least)
        if text and QtGui.QFontMetricsF(f).horizontalAdvance(text) \
                > width + 1.5:
            bad.append((text, round(width)))
        return f
    art.fit_font = spy
    try:
        m._key = None
        pm = QtGui.QPixmap(w, h)
        m.render(pm)
    finally:
        art.fit_font = real
    return bad, pm


def cut(lb):
    """أيُقصّ شيءٌ من حروف السطر أعلاه أو أسفله؟ (حدود الحبر نفسه)"""
    f = art.less(lb.font(), lb.less)
    dy = art.ink_shift(f, lb.height(), art.NUM_INK if isinstance(
        lb, art.Digits) else art.TEXT_INK)
    f = art.fit_font(f, lb.text(), lb.width() - 1,
                     9 if isinstance(lb, art.Digits) else
                     max(9, lb.fontInfo().pixelSize() - 3))
    fm = QtGui.QFontMetricsF(f)
    r = fm.tightBoundingRect(lb.text())
    base = lb.height() / 2 + (fm.ascent() - fm.descent()) / 2 + dy
    return base + r.top() < -1.2 or base + r.bottom() > lb.height() + 1.2


for tone, title, pic, st in (
        ("gold", "الوزن المكتوب", "gold21", dict(
            value="12,345.67", unit="جم عيار 21",
            sub="المكافئ بعيار 18: 14,403.28 جم", total="123,456.78",
            total_unit="جم 18", total_sub="12 سطراً", empty=False)),
        ("cash", "المبلغ المكتوب", "cash", dict(
            value="1,234,567.89", unit="ريال", sub="الصندوق الرئيسي (صندوق)",
            total="9,876,543.21", total_unit="ريال", total_sub="3 أسطر",
            empty=False))):
    m = art.Meter(tone, title, pic)
    m.set_state(**st)
    for w, h in ((300, 63), (420, 63), (520, 76), (640, 88), (940, 100)):
        b, pm = clipped(m, w, h)
        check(f"{title} {w}×{h}: كل سطرٍ في مكانه", not b, b)
        if OUT:
            pm.save(str(OUT / f"meter_{tone}_{w}.png"))
print("── زخرفة الأركان والرخام (5.12.147)")
lost = [n for n in ("orn", "stone", "marble")
        if art.scene(f"frame/{n}") is None]
check("صور الأركان والرخام في البرنامج وتُقرأ", not lost
      and (art.ART / "frame" / "chip.png").is_file(), lost)


def alpha(px, x, y):
    return px.toImage().pixelColor(x, y).alpha()


def ink(im, x0, y0, x1, y1):
    """كم من المستطيل مرسومٌ فيه نقش (0…1)."""
    pts = [(x, y) for x in range(int(x0), int(x1)) for y in
           range(int(y0), int(y1))]
    return sum(im.pixelColor(x, y).alpha() > 60 for x, y in pts) \
        / float(max(1, len(pts)))


odd = []
for w_, h_, dpr_ in ((1270, 80, 1.0), (300, 50, 1.25), (120, 22, 1.0),
                     (660, 100, 2.0), (90, 30, 1.5), (60, 24, 1.0)):
    px = QtGui.QPixmap(int(w_ * dpr_), int(h_ * dpr_))
    px.setDevicePixelRatio(dpr_)
    px.fill(QtCore.Qt.transparent)
    p_ = QtGui.QPainter(px)
    art.corners(p_, QtCore.QRectF(0, 0, w_, h_), dpr_)
    p_.end()
    im = px.toImage()
    s_, g_ = (v * dpr_ for v in art.corner_of(h_))
    W_, H_ = im.width(), im.height()
    four = [ink(im, x, y, x + s_, y + s_) for x in (g_, W_ - g_ - s_)
            for y in (g_, H_ - g_ - s_)]
    e = max(1, int(g_) - 1)
    ring = (ink(im, 0, 0, W_, e) + ink(im, 0, H_ - e, W_, H_)
            + ink(im, s_ + 2 * g_, 0, W_ - s_ - 2 * g_, H_))
    if min(four) < .2 or ring > 0:
        odd.append((w_, h_, dpr_, [round(v, 2) for v in four], ring))
check("نقشٌ في الأركان الأربعة وحدها — بلا إطارٍ على الأضلاع", not odd, odd)
low = [h for h in range(24, 121) if art.text_edge(h)
       < sum(art.corner_of(h)) + 2 or 2 * sum(art.corner_of(h)) > h - 2]
check("والكتابة تبدأ بعد الركن، والركنان لا يتلامسان", not low, low)
t0 = time.perf_counter()
for i in range(10):
    art.plate(QtCore.QSize(1270 - i, 80), 2.0, "in", "sale", art_w=180)
ms = (time.perf_counter() - t0) * 100
check("واللوحة تُركَّب في أجزاءٍ من الثانية (تكبير 200%)", ms < 120,
      f"{ms:.0f}ms")
real = art.ART
art.ART = pathlib.Path(T) / "none"
keep, art._pix = art._pix, {}
pm = art.plate(QtCore.QSize(500, 80), 1.0, "gold", "gold18", art_w=150)
check("وإن غابت الصور رُسمت الأركان بالخطوط بلا خطأ",
      not pm.isNull() and alpha(pm, 250, 1) > 200)
art.ART, art._pix = real, keep

check("ارتفاعه بحسب الشاشة", [art.meter_height(x) for x in
                              (600, 700, 800, 1000)] == [63, 76, 88, 100])

print("── 4) المبيعات والمشتريات ومرتجعاتها")
for cls, ent, pic, kinds in (
        (ss.SalesScreen, A, "sale", (("sale", "in"), ("sale_return", "out"))),
        (pis.PurchaseInvoicesScreen, S, "buy",
         (("sale_return", "in"), ("sale", "out")))):
    s = cls(USER)
    s.resize(1330, 700)
    s.show()
    s.refresh()
    for kd, tone in kinds:
        pick(s.kind, kd)
        check(f"{cls.PARTY} · {s.kind.currentText()}: لون الشريط ولوحة الإدخال",
              s.strip._tone == tone and s.entry_box._tone == tone
              and s.strip._art == pic, (s.strip._tone, s.strip._art))
    pick(s.kind, kinds[0][0])
    pick(s.customer, ent)
    pump(.2)
    st = s.strip
    check("خمس خاناتٍ في شريطٍ واحد", all(
        p.parent() is st for p in (s.p_weight, s.p_wages, s.p_disc,
                                   s.p_gold_bal, s.p_cash_bal)))
    check("وصورة الطقم في طرفه على الشاشة العادية", st.art_width() > 80,
          (st.width(), st.art_width()))
    cells = [s.p_weight, s.p_wages, s.p_disc, s.p_gold_bal, s.p_cash_bal]
    s.p_weight.set_value("123,456.78 جم 18", "250 طقم — وهو وعاء الأجور")
    s.p_cash_bal.set_value("(12,345,678.90) ريال",
                           "كان 12,000,000.00 ريال قبل هذه الفاتورة")
    for w in (1330, 1060, 940):
        s.resize(w, 640)
        pump(.05)
        small = [(p.title.text(), x.text()) for p in cells
                 for x in (p.title, p.value, p.sub) if x.isVisible()
                 and (cut(x) or (x is not p.sub and x.width() < 60))]
        xs = [st.mapFromGlobal(p.mapToGlobal(QtCore.QPoint(0, 0))).x()
              for p in cells]
        check(f"بعرض {w}: الأرقام كلها ظاهرة داخل الشريط", not small
              and min(xs) >= st.art_width() and max(
                  x + p.width() for x, p in zip(xs, cells)) <= st.width(),
              (small, xs, st.width()))
    check("ولا يفرض الشريط عرضاً على الشاشة",
          st.minimumSizeHint().width() < 560, st.minimumSizeHint().width())
    tb, got = s.items_table, []
    for h in (560, 600, 640, 700, 800, 1000):
        s.resize(1330, h)
        pump(.08)
        got.append((h, st.cells()[0]._mode, st.height(), tb.viewport()
                    .height() / tb.verticalHeader().defaultSectionSize()))
    check("على الشاشة القصيرة يتراصّ الشريط ولا يُنقص الجدول، وعلى الطويلة"
          " يأخذ راحته", got[0][1] == "row" and got[0][2] <= 44
          and got[-1][1] == "full" and got[-1][2] >= 90
          and [g[2] for g in got] == sorted(g[2] for g in got)
          and all(g[1] == "row" or g[3] >= 5 for g in got), got)
    if OUT:
        s.resize(1330, 700)
        pump(.1)
        s.grab().save(str(OUT / f"{pic}.png"))
    s.hide()

print("── 5) الكلفة: يُرسم مرةً ثم من الذاكرة")
calls, plate = [], art.plate


def counted(*a, **kw):
    calls.append(1)
    return plate(*a, **kw)


art.plate = counted
m = art.Meter("gold", "الوزن", "gold21")
m.resize(640, 84)
t0 = time.perf_counter()
m.grab()
first = (time.perf_counter() - t0) * 1000
for i in range(20):
    m.set_state(value=f"{i}.00", empty=False)
    m.grab()
t0 = time.perf_counter()
for _ in range(20):
    m.grab()
each = (time.perf_counter() - t0) * 1000 / 20
art.plate = plate
check(f"تغيّر الرقم لا يعيد رسم اللوحة (أول رسم {first:.0f} م.ث، ثم"
      f" {each:.1f})", len(calls) == 1 and first < 400 and each < 25,
      (len(calls), first, each))
effects.set_enabled(False)
m.show()
m.shine.go()
check("التأثيرات مطفأة ⇒ لا لمعة", m.shine.an.state() ==
      QtCore.QAbstractAnimation.Stopped)
effects.set_enabled(True)
m.shine.go()
pump(1.0)
check("ومع تشغيلها تمرّ مرةً وتنتهي", m.shine.at is None
      and m.shine.an.state() == QtCore.QAbstractAnimation.Stopped)
m.hide()

print("── 6) شارة العملية في الرأس")
b = art.ToneBadge()
for tone, label in (("in", "فاتورة مشتريات"), ("out", "مرتجع مشتريات")):
    b.show_tone(tone, label)
    b.resize(b.sizeHint())
    im = b.grab().toImage()
    q = im.pixelColor(im.width() // 2, int(im.height() * .82))
    check(f"{label}: لونها ونصّها", b.text() == label and
          (q.green() > q.red()) == (tone == "in"), q.name())
for name in ("dark", "light"):
    theme.apply(app, theme=name)
    pump(.1)
    V.grab()
check("المظهران بلا خطأ", not ERR, ERR)

print("── 7) «⚙ عرض ← 🖼 اللوحات والأشرطة»: فنية أو عادية، في الحال")
from database.database import db as _db  # noqa: E402
from models import fiscal  # noqa: E402
from ui import main_window as mwin  # noqa: E402

for n in ("info", "warn", "err", "ask"):
    if hasattr(mwin, n):
        setattr(mwin, n, lambda *a, _n=n, **k: ERR.append((_n, a)) or True)
mwin.MainWindow._warn_guard_off = lambda self, *a, **k: None
effects.set_enabled(False)
win = mwin.MainWindow(dict(USER, is_super=True))
win.resize(1366, 768)
win.show()
pump(.4)
menu = next(b.menu() for b in win.findChildren(QtWidgets.QToolButton)
            if b.text() == "⚙ عرض" and b.menu())
sub = {a.text(): a.menu() for a in menu.actions() if a.menu()}.get(
    "🖼 اللوحات والأشرطة")
acts = {a.text().split(" —")[0]: a for a in (sub.actions() if sub else [])}
check("الخيار في القائمة: عادية · فنية", sorted(acts) == ["عادية", "فنية"],
      list(acts))


def shot():
    pump(.15)
    app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
    pump(.15)
    return win.grab().toImage().convertToFormat(QtGui.QImage.Format_RGB32)


tops = lambda: len([w for w in app.topLevelWidgets() if w.isVisible()])  # noqa
base = tops()
for name in ("سندات قبض/صرف", "مبيعات/مرتجعات", "المشتريات/مرتجع المشتريات"):
    ok = win.goto_by_name(name)
    pump(.4)
    scr = win.screens[win._current_row]
    scr = getattr(scr, "real", scr)
    if hasattr(scr, "g_weight"):
        scr.g_weight.setValue(18.75)
        scr.c_amount.setValue(3200)
    else:
        scr.p_weight.set_value("67.05 جم 18", "3 طقم")
    win.setFocus()
    seen = []
    for key in ("فنية", "عادية", "فنية", "عادية"):
        acts[key].trigger()
        seen.append(shot())
    check(f"{name}: الفنية غير العادية، وكلٌّ يعود كما كان", ok
          and seen[0] != seen[1] and seen[0] == seen[2]
          and seen[1] == seen[3])
    parts = ([scr.gold_box, scr.cash_box] if hasattr(scr, "gold_box")
             else [scr.entry_box, scr.strip])
    check(f"{name}: عادية كما كانت (بلا شريطٍ ولا نقش)",
          all(p.plain for p in parts) and win.tone_badge.plain
          and (not scr.g_strip.isVisible() and scr.g_equiv.isVisible()
               and scr.gold_box.title() == "🟡 الذهب"
               and scr.g_weight.value() == 18.75
               and scr.c_amount.value() == 3200
               if hasattr(scr, "gold_box") else
               scr.p_weight.objectName() == "chip"
               and scr.p_weight.value.text() == "67.05 جم 18"
               and not any(x.isVisible() for x in
                           scr.strip.findChildren(art.GoldLine))))
    if OUT:
        seen[0].save(str(OUT / f"win_{len(OK)}_art.png"))
        seen[1].save(str(OUT / f"win_{len(OK)}_plain.png"))
sub.aboutToShow.emit()
check("والعلامة على المختار وحده", acts["عادية"].isChecked()
      and not acts["فنية"].isChecked())
acts["فنية"].trigger()
with _db(readonly=True) as c:
    kept = fiscal.get_setting(c, art.PREF, None)
check("ويُحفظ فيبقى بعد إعادة التشغيل", kept == "1" and
      acts["فنية"].isChecked() and not acts["عادية"].isChecked(), kept)
fresh = vs.VouchersScreen(USER)
check("والشاشة التي تُفتح بعده تتبعه", not fresh.gold_box.plain
      and fresh.gold_box.title() == "الذهب")
check("ولا نافذةَ تظهر مع التبديل، ولا خطأ", tops() == base and not ERR,
      (base, tops(), ERR))

print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
