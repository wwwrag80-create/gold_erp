"""الأشرطة الفنية (5.12.145): السندات، والمبيعات والمشتريات ومرتجعاتها.

    python3 tools/check_art_strips.py [مجلد_الصور]

من الشاشات نفسها: الشريط يعرض ما في الخانات وما سُجّل في السند بالضبط،
والسبيكة بعيارها، ولونه يتبع العملية، والصور موجودةٌ في البرنامج — ولا
يفرض عرضاً على الشاشة (لا تمدّد ولا سحب)، ولا تُقصّ كتابته في أي مقاسٍ،
ويُرسم مرةً واحدة ثم من الذاكرة، ويسكت مع إطفاء التأثيرات.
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
    for w, h in ((300, 60), (420, 60), (520, 72), (640, 78), (940, 96)):
        b, pm = clipped(m, w, h)
        check(f"{title} {w}×{h}: كل سطرٍ في مكانه", not b, b)
        if OUT:
            pm.save(str(OUT / f"meter_{tone}_{w}.png"))
check("ارتفاعه بحسب الشاشة", [art.meter_height(x) for x in
                              (600, 700, 800, 1000)] == [60, 72, 84, 96])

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
        check(f"{cls.PARTY} · {s.kind.currentText()}: لون الشريط وإطار الإدخال",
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

print("\n" + (f"✔ {len(OK)} فحصاً" if not BAD else
              f"✘ {len(BAD)} من {len(OK) + len(BAD)}: {BAD}"))
os._exit(1 if BAD else 0)
