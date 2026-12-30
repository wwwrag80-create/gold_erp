# -*- coding: utf-8 -*-
"""الأشرطة الفنية (5.12.145): لوحةٌ داكنة مصقولة في إطارٍ ذهبيٍّ معدني.

طلب صاحب النظام: شريطٌ أو نموذجٌ رسومي عالي الجودة يُسجَّل فيه الذهب
والنقد في سندات القبض والصرف، ورفعُ شريط المبيعات والمشتريات ومرتجعاتها
إلى شريطٍ فنيٍّ تقني.

* **الصور** في `assets/art` مشاهدُ ثلاثية الأبعاد رُسمت لنا (سبائك مختومة
  بعيارها، رزمٌ وعملات، أطقم) — جاهزةٌ في البرنامج، فلا مكتبةَ تُثبَّت على
  الجهاز ولا بطاقةَ رسومٍ تُطلب.
* **الإطار** (5.12.146) حليةٌ ذهبية مصوَّرة ثلاثية الأبعاد — حبّاتٌ وأركانٌ
  منقوشة — تُركَّب على أي مقاس (`framed`)، والأرضية رخامٌ بعروقٍ ذهبية
  (`stone`). تُركَّب مرةً لكل مقاسٍ ثم تُحفظ صورةً — فلا كلفةَ بعد أول رسم،
  وإن غابت صورها رُسم إطارٌ بالخطوط (`frame`). واللمعة تمرّ مرةً
  واحدة عند تغيّر العملية أو إضافة سطر، وتُطفأ مع «التأثيرات الحديثة».
* **اختيارٌ لمن يريده** (`art_on` — «⚙ عرض ← 🖼 اللوحات والأشرطة»): «فنية»
  أو «عادية» كما كانت الشاشات قبلها، والمفتوح منها يتحوّل في الحال
  (`set_plain` في كل قطعة).
* **الحجم ثابتٌ من العرض المتاح**: لا يفرض عرضاً على شاشته، فلا تمدّد ولا
  سحبٌ يميناً ويساراً؛ وما ضاق عنه المكان (الصورة أولاً) يختفي.
"""
import math
import pathlib

from PyQt5 import QtCore, QtGui, QtWidgets

ART = pathlib.Path(__file__).resolve().parents[2] / "assets" / "art"
RATIO = 2.4                      # عرض صور المشاهد إلى ارتفاعها

# لكل شريطٍ: (تدرّج الأرضية من أعلى لأسفل، لون الوهج خلف الصورة، الأرقام)
TONES = {
    "gold": (("#2B2110", "#171107", "#0D0A05"), "#D9A92E",
             ("#FFF9E0", "#F9DE86", "#DDAE3E")),
    "cash": (("#0E2C1F", "#081B13", "#04100B"), "#3FBF86",
             ("#F0FFF7", "#A9EBCB", "#4DBE8E")),
    "in": (("#122A1C", "#0C1911", "#070E0A"), "#D9A92E",
           ("#FFF9E0", "#F9DE86", "#DDAE3E")),
    "out": (("#341414", "#1F0C0C", "#120707"), "#D98A2E",
            ("#FFF9E0", "#F9DE86", "#DDAE3E")),
}
METAL = ((0.00, "#7A5A12"), (0.10, "#F6E3A0"), (0.22, "#B98E25"),
         (0.38, "#FFF6D2"), (0.52, "#A97C18"), (0.66, "#F3DB8C"),
         (0.80, "#8C6714"), (0.92, "#FBEDB9"), (1.00, "#7A5A12"))

_pix = {}


def _c(name, a=255):
    q = QtGui.QColor(name)
    q.setAlpha(int(a))
    return q


# ══ فنية أو عادية كما كانت (من «⚙ عرض») ══
PREF = "ui_art_strips"


class _Bus(QtCore.QObject):
    changed = QtCore.pyqtSignal()


_BUS = []


def bus():
    """إشارة «تغيّر شكل اللوحات» — تسمعها الشاشات المفتوحة."""
    if not _BUS:
        _BUS.append(_Bus())
    return _BUS[0]


def art_on():
    """اللوحات الفنية لمن يفعّلها — والافتراضي العادية كما كانت."""
    from ui.widgets.common import load_pref
    return str(load_pref(PREF, "0")).strip() == "1"


def set_art(on, username=None):
    from ui.widgets.common import save_pref
    ok = save_pref(PREF, "1" if on else "0", username)
    bus().changed.emit()
    return ok


def repolish(*widgets):
    """يعيد قراءة قواعد التنسيق بعد تغيّر اسم القطعة أو خاصيّتها."""
    for w in widgets:
        w.style().unpolish(w)
        w.style().polish(w)
        w.updateGeometry()
        w.update()


def scene(name):
    """صورة المشهد من `assets/art` — مرةً ثم من الذاكرة."""
    if name not in _pix:
        p = QtGui.QPixmap(str(ART / f"{name}.webp"))
        _pix[name] = p if not p.isNull() else None
    return _pix[name]


def metal(rect, flip=False):
    """تدرّجٌ معدني مائل بعرض المستطيل — لحدّ الإطار."""
    r = QtCore.QRectF(rect)
    a, b = r.topLeft(), r.bottomRight()
    if flip:
        a, b = r.topRight(), r.bottomLeft()
    g = QtGui.QLinearGradient(a, b)
    for at, col in METAL:
        g.setColorAt(at, QtGui.QColor(col))
    return QtGui.QBrush(g)


def rounded(rect, rad):
    p = QtGui.QPainterPath()
    p.addRoundedRect(QtCore.QRectF(rect), rad, rad)
    return p


def guilloche(p, rect, color, alpha, lines=11, waves=2.6):
    """نقشٌ متموّج متشابك — كنقش علب الساعات والوثائق الثمينة."""
    r = QtCore.QRectF(rect)
    if r.width() < 8 or r.height() < 8:
        return
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    p.setBrush(QtCore.Qt.NoBrush)
    p.setPen(QtGui.QPen(_c(color, alpha), 0.7))
    step = 5.0
    n = int(r.width() / step) + 2
    k = 2 * math.pi * waves / max(420.0, r.width())
    for i in range(lines):
        f = i / float(lines - 1)
        for sg in (1, -1):
            path = QtGui.QPainterPath()
            for j in range(n):
                x = j * step
                env = 0.5 + 0.42 * math.cos(k * x * 0.5 + f * 1.4)
                y = (0.5 + sg * env * (0.12 + 0.40 * f)
                     * math.sin(k * x * 2 + f * math.pi * 1.7))
                pt = QtCore.QPointF(r.left() + x, r.top() + y * r.height())
                path.moveTo(pt) if j == 0 else path.lineTo(pt)
            p.drawPath(path)
    p.restore()


def _corner(p, x, y, sx, sy, s, brush):
    """ركنٌ مزخرف: قوسان وحبّة — يُعاد في الأركان الأربعة بالانعكاس."""
    p.save()
    p.translate(x, y)
    p.scale(sx, sy)
    p.setPen(QtGui.QPen(brush, 1.15, QtCore.Qt.SolidLine,
                        QtCore.Qt.RoundCap))
    path = QtGui.QPainterPath(QtCore.QPointF(0, s))
    path.cubicTo(s * .10, s * .35, s * .35, s * .10, s, 0)
    p.drawPath(path)
    path = QtGui.QPainterPath(QtCore.QPointF(0, s * .56))
    path.cubicTo(s * .30, s * .52, s * .52, s * .30, s * .56, 0)
    p.drawPath(path)
    p.setPen(QtCore.Qt.NoPen)
    p.setBrush(brush)
    p.drawEllipse(QtCore.QPointF(s * .20, s * .20), s * .10, s * .10)
    p.restore()


def frame(p, rect, rad=11.0, gap=4.0, corners=True, width=1.8):
    """إطارٌ ذهبي معدني مزدوج: حدٌّ مصقول، وخيطٌ رفيع داخله، وأركان."""
    r = QtCore.QRectF(rect)
    p.save()
    p.setRenderHint(QtGui.QPainter.Antialiasing, True)
    p.setBrush(QtCore.Qt.NoBrush)
    h = width / 2.0
    p.setPen(QtGui.QPen(metal(r), width))
    p.drawPath(rounded(r.adjusted(h, h, -h, -h), rad))
    inner = r.adjusted(gap, gap, -gap, -gap)
    ln = metal(r, flip=True)
    p.setOpacity(.55)
    p.setPen(QtGui.QPen(ln, 0.8))
    p.drawPath(rounded(inner, max(2.0, rad - gap)))
    p.setOpacity(.95)
    if corners and r.height() >= 44 and r.width() >= 420:
        s = min(13.0, r.height() * .17)
        q = inner.adjusted(3.2, 3.2, -3.2, -3.2)
        for x, y, sx, sy in ((q.left(), q.top(), 1, 1),
                             (q.right(), q.top(), -1, 1),
                             (q.left(), q.bottom(), 1, -1),
                             (q.right(), q.bottom(), -1, -1)):
            _corner(p, x, y, sx, sy, s, QtGui.QBrush(QtGui.QColor("#E7C766")))
    p.restore()


# ══ الحلية المجسّمة (5.12.146): إطارٌ مصوَّر لا خطوطٌ مرسومة ══
# `assets/art/frame/*.webp` مربّعٌ 12×12 وحدة (الوحدة = سماكة الإطار) يُقطَّع
# تسع قطع: الأركان كما هي، ووسط كل ضلعٍ يُكرَّر بعددٍ صحيح فلا تُمطّ حبّة
ORN_MIN_H = 56                   # دونه بلا نقشٍ في الأركان


def _tile(kind, k):
    """صورة الإطار بمقاسٍ ضلعُ كل قطعةٍ منه `k` بكسل."""
    key = ("frame", kind, k)
    if key not in _pix:
        src = scene(f"frame/{kind}")
        if len(_pix) > 160:
            for old in [q for q in _pix if isinstance(q, tuple)]:
                del _pix[old]
        _pix[key] = None if src is None else src.toImage().scaled(
            3 * k, 3 * k, QtCore.Qt.IgnoreAspectRatio,
            QtCore.Qt.SmoothTransformation)
    return _pix[key]


def framed(w, h, dpr, t, kind="thin", orn=False):
    """إطارٌ بسماكة `t` لمستطيلٍ `w`×`h` — صورةٌ شفافة الوسط، أو None."""
    k = max(4, int(round(4 * t * dpr)))
    im = _tile(kind, k)
    if im is None:
        return None
    W, H = max(2, int(round(w * dpr))), max(2, int(round(h * dpr)))
    out = QtGui.QImage(W, H, QtGui.QImage.Format_ARGB32_Premultiplied)
    out.fill(0)
    cx, cy, z, R = min(k, W // 2), min(k, H // 2), 3 * k, QtCore.QRect
    p = QtGui.QPainter(out)
    p.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)
    for a, far in ((W - 2 * cx, 0), (W - 2 * cx, 1)):
        n = max(1, int(round(a / float(k))))
        for i in range(n if a > 0 else 0):
            x0, x1 = cx + a * i // n, cx + a * (i + 1) // n
            p.drawImage(R(x0, (H - cy) * far, x1 - x0, cy), im,
                        R(k, (z - cy) * far, k, cy))
    for a, far in ((H - 2 * cy, 0), (H - 2 * cy, 1)):
        n = max(1, int(round(a / float(k))))
        for i in range(n if a > 0 else 0):
            y0, y1 = cy + a * i // n, cy + a * (i + 1) // n
            p.drawImage(R((W - cx) * far, y0, cx, y1 - y0), im,
                        R((z - cx) * far, k, cx, k))
    for src in (im, _tile("orn", k) if orn else None):
        for fx, fy in ((0, 0), (1, 0), (0, 1), (1, 1)) if src else ():
            p.drawImage(R((W - cx) * fx, (H - cy) * fy, cx, cy), src,
                        R((z - cx) * fx, (z - cy) * fy, cx, cy))
    # لمعةُ المعدن على طول الإطار: ضوءٌ وظلٌّ يتناوبان — كحليةٍ تحت مصباح
    p.setCompositionMode(QtGui.QPainter.CompositionMode_SourceAtop)
    g = QtGui.QLinearGradient(0, 0, W, H)
    for at, ink, a in ((0, 0, 34), (.10, 255, 74), (.20, 255, 0),
                       (.34, 0, 52), (.47, 255, 92), (.58, 255, 0),
                       (.74, 0, 56), (.88, 255, 66), (1, 0, 40)):
        g.setColorAt(at, QtGui.QColor(ink, ink, ink, a))
    p.fillRect(0, 0, W, H, g)
    p.end()
    px = QtGui.QPixmap.fromImage(out)
    px.setDevicePixelRatio(dpr)
    return px


def stone(p, r, dpr, name="stone", at=0.0, dense=.5, alpha=1.0):
    """رخامٌ بعروقٍ ذهبية يملأ المستطيل — `at` (0…1) موضع القصّ منه."""
    src = scene(f"frame/{name}")
    if src is None:
        return False
    r = QtCore.QRectF(r)
    sw, sh = src.width(), src.height()
    f = max(r.width() / sw, r.height() / sh, dense * 1600.0 / sw)
    w, h = min(sw, int(r.width() / f)), min(sh, int(r.height() / f))
    cut = src.copy(int((sw - w) * at), int((sh - h) * ((at * 3.7 + .35) % 1)),
                   max(1, w), max(1, h)).scaled(
        max(1, int(r.width() * dpr)), max(1, int(r.height() * dpr)),
        QtCore.Qt.IgnoreAspectRatio, QtCore.Qt.SmoothTransformation)
    p.save()
    p.setOpacity(p.opacity() * alpha)
    p.drawPixmap(r, cut, QtCore.QRectF(cut.rect()))
    p.restore()
    return True


# موضع القصّ لكل لون — فلا تتطابق عروق لوحتين متجاورتين
AT = {"gold": .04, "cash": .46, "in": .22, "out": .71, "navy": .60,
      "slate": .33, "wine": .87}


def inlay(p, r, tone, dpr, rad, dense=.5, veins=1.0):
    """أرضية اللوحة الداكنة: لونُها ثم عروق الرخام ثم ظلُّ حافتها."""
    r = QtCore.QRectF(r)
    g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
    for at, col in zip((0.0, .55, 1.0), TONES[tone][0]):
        g.setColorAt(at, QtGui.QColor(col))
    p.fillRect(r, g)
    if not stone(p, r, dpr, "stone", AT.get(tone, .1), dense, veins):
        guilloche(p, r.adjusted(0, 2, 0, -2), "#F4D98A", 26)


def plate(size, dpr, tone, art=None, rad=11.0, art_w=0):
    """لوحة الشريط كاملةً بلا أرقامها — صورةٌ واحدة تُحفظ."""
    w, h = size.width(), size.height()
    pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QtCore.Qt.transparent)
    glow = TONES[tone][1]
    r = QtCore.QRectF(0, 0, w, h)
    t = strip_edge(h)
    fr = framed(w, h, dpr, t, "bead" if h >= 48 else "thin",
                h >= ORN_MIN_H and w >= 420)
    if fr is not None:
        rad = 1.62 * t
    p = QtGui.QPainter(pm)
    p.setRenderHints(QtGui.QPainter.Antialiasing
                     | QtGui.QPainter.SmoothPixmapTransform, True)
    p.setClipPath(rounded(r.adjusted(1, 1, -1, -1), rad))
    inlay(p, r, tone, dpr, rad)
    if art_w:
        # وهجٌ خافت خلف المشهد ثم المشهد نفسه — في الطرف الأيسر
        c = QtCore.QPointF(art_w * .52, h * .62)
        rg = QtGui.QRadialGradient(c, art_w * .62)
        rg.setColorAt(0, _c(glow, 78))
        rg.setColorAt(1, _c(glow, 0))
        p.fillRect(r, rg)
        px = scene(art) if art else None
        if px is not None:
            ah = h - 2 * t + 1.0
            aw = ah * px.width() / max(1.0, float(px.height()))
            if aw > art_w - 6:
                aw = art_w - 6.0
                ah = aw * px.height() / max(1.0, float(px.width()))
            box = QtCore.QRectF(7 + (art_w - 6 - aw) / 2.0,
                                (h - ah) / 2.0, aw, ah)
            big = px.scaled(int(aw * dpr), int(ah * dpr),
                            QtCore.Qt.IgnoreAspectRatio,
                            QtCore.Qt.SmoothTransformation)
            p.drawPixmap(box, big, QtCore.QRectF(big.rect()))
    # لمعةُ زجاجٍ ساكنة في النصف الأعلى
    gl = QtGui.QLinearGradient(0, 0, 0, h * .5)
    gl.setColorAt(0, QtGui.QColor(255, 255, 255, 30))
    gl.setColorAt(1, QtGui.QColor(255, 255, 255, 4))
    p.fillRect(QtCore.QRectF(0, 0, w, h * .5), gl)
    p.setClipping(False)
    if fr is not None:
        p.drawPixmap(0, 0, fr)
    else:
        frame(p, r, rad)
    p.end()
    return pm


def strip_edge(h):
    """سماكة إطار الشريط من ارتفاعه."""
    return min(8.0, max(3.2, h * .09))


def effects_on():
    try:
        from ui.widgets import effects
        return effects.enabled()
    except Exception:                            # noqa: BLE001
        return False


class _Shine(QtCore.QObject):
    """لمعةٌ تعبر الشريط مرةً واحدة — ثم لا مؤقّت ولا إعادة رسم."""

    def __init__(self, w):
        super().__init__(w)
        self.w, self.at = w, None
        self.an = QtCore.QVariantAnimation(self)
        self.an.setDuration(750)
        self.an.setStartValue(0.0)
        self.an.setEndValue(1.0)
        self.an.setEasingCurve(QtCore.QEasingCurve.InOutQuad)
        self.an.valueChanged.connect(self._step)
        self.an.finished.connect(self._end)

    def go(self):
        if not getattr(self.w, "plain", False) and self.w.isVisible() \
                and effects_on():
            self.an.stop()
            self.an.start()

    def _step(self, v):
        self.at = float(v)
        self.w.update()

    def _end(self):
        self.at = None
        self.w.update()

    def paint(self, p, rect, rad):
        if self.at is None:
            return
        r = QtCore.QRectF(rect)
        band = max(60.0, r.width() * .16)
        x = r.right() + band - self.at * (r.width() + 2 * band)
        g = QtGui.QLinearGradient(x - band / 2, 0, x + band / 2, band * .35)
        g.setColorAt(0, QtGui.QColor(255, 244, 206, 0))
        g.setColorAt(.5, QtGui.QColor(255, 244, 206, 92))
        g.setColorAt(1, QtGui.QColor(255, 244, 206, 0))
        p.fillPath(rounded(r.adjusted(2, 2, -2, -2), rad), g)


TITLE_INK, SUB_INK = "#F6E9C6", "#CDBE97"      # كتابةٌ على الشريط الداكن


class ArtStrip(QtWidgets.QFrame):
    """شريطٌ فني يحمل ما يوضع فيه من لوحات الأرقام — والمشهد في طرفه.

    `art_min`: أدنى عرضٍ للشريط تظهر معه الصورة؛ وما دونه للأرقام وحدها."""

    def __init__(self, tone="gold", art="", art_min=1080, parent=None):
        super().__init__(parent)
        self.setObjectName("artStrip")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, False)
        self.plain = False
        self._tone, self._art, self._art_min = tone, art, art_min
        self._cache, self._key = None, None
        self._table, self._fitted, self._pad = None, None, 6
        self.shine = _Shine(self)
        self.lay = QtWidgets.QHBoxLayout(self)
        self.lay.setSpacing(0)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Fixed)
        self._margins()

    # ── عادية: اللوحات في صفّها بلا إطارٍ ولا شريط ──────────────
    def set_plain(self, on):
        if on == self.plain:
            return
        self.plain, self._fitted = on, None
        for i in range(self.lay.count()):
            w = self.lay.itemAt(i).widget()
            if isinstance(w, GoldLine):
                w.setVisible(not on)
        for c in self.cells():
            c.set_mode("plain" if on else "full")
        self.lay.setSpacing(5 if on else 0)
        self.setMinimumHeight(0)
        self.setMaximumHeight(16777215)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Maximum if on
                           else QtWidgets.QSizePolicy.Fixed)
        self._margins()
        self.updateGeometry()
        self.update()
        if self._table is not None:
            self._fit()

    # ── مكانه بجوار الجدول ───────────────────────────────────────
    def beside(self, table):
        """يأخذ ارتفاعه مما يزيد عن حاجة `table`: طويلٌ حيث يتّسع المكان،
        وعلى الشاشة القصيرة يتراصّ فلا يُنقص الجدول عن أسطره."""
        self._table = table
        table.viewport().installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Resize:
            self._fit()
        return False

    def cells(self):
        got = (self.lay.itemAt(i).widget() for i in range(self.lay.count()))
        return [w for w in got if hasattr(w, "set_mode")]

    def _fit(self):
        cells = self.cells()
        if self.plain or not cells or not self.height():
            return
        row = self._table.verticalHeader().defaultSectionSize()
        # ما للجدول والشريط معاً ثابتٌ في المقاس الواحد — فلا يتأرجح القرار
        room = self._table.viewport().height() + self.height()
        full, tight, two = (max(c.need(m) for c in cells)
                            for m in ("full", "tight", "row"))
        for mode, h, rows in (("full", full + 36, 10), ("full", full + 17, 6),
                              ("tight", tight + 12, 5), ("row", two + 8, 0)):
            if room - h >= rows * row:
                break
        if (mode, h) != self._fitted:
            self._fitted = (mode, h)
            pad = {"full": 8, "tight": 5}.get(mode, 3)   # داخل الإطار
            self._pad = pad
            for c in cells:
                c.set_mode(mode)
            self._margins()
            self.setFixedHeight(h)

    # ── ما يُعرض ─────────────────────────────────────────────────
    def set_tone(self, tone, art=None):
        if art is None:
            art = self._art
        if (tone, art) == (self._tone, self._art):
            return
        self._tone, self._art = tone, art
        self.update()
        self.shine.go()

    def art_width(self):
        if not self._art or self.width() < self._art_min \
                or scene(self._art) is None:
            return 0
        return int((self.height() - 7) * RATIO) + 12

    def _margins(self):
        if self.plain:
            self.lay.setContentsMargins(0, 0, 0, 0)
            return
        # ركنا الإطار المزخرفان لا تقع عليهما كتابة
        x = 29 if self.height() >= ORN_MIN_H and self.width() >= 420 else 20
        self.lay.setContentsMargins(x + self.art_width(), self._pad,
                                    x, self._pad)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._margins()

    def paintEvent(self, _e):
        if self.plain:
            return
        dpr = self.devicePixelRatioF()
        aw = self.art_width()
        key = (self.width(), self.height(), dpr, self._tone, self._art, aw)
        if key != self._key:
            self._cache = plate(self.size(), dpr, self._tone, self._art,
                                art_w=aw)
            self._key = key
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        self.shine.paint(p, self.rect(), 11.0)
        p.end()


class GoldLine(QtWidgets.QWidget):
    """فاصلٌ ذهبي رفيع يذوب طرفاه — بين خانات الشريط."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(9)

    def paintEvent(self, _e):
        h = self.height()
        g = QtGui.QLinearGradient(0, 0, 0, h)
        g.setColorAt(0, _c("#F3DB8C", 0))
        g.setColorAt(.5, _c("#F3DB8C", 165))
        g.setColorAt(1, _c("#F3DB8C", 0))
        p = QtGui.QPainter(self)
        p.fillRect(QtCore.QRectF(4, 0, 1.1, h), g)
        p.end()


class Digits(QtWidgets.QLabel):
    """رقمٌ بذهبٍ مصقول على الشريط — نصُّه نصُّ `QLabel` كما هو."""

    def __init__(self, text="", tone="gold"):
        super().__init__(text)
        self._tone = tone
        self.plain = False
        self.less = 0                # كم يصغر خطّه حين يتراصّ الشريط
        self.setAttribute(QtCore.Qt.WA_StyledBackground, False)

    def set_tone(self, tone):
        self._tone = tone
        self.update()

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        digits(p, QtCore.QRectF(self.contentsRect()), self.text(),
               less(self.font(), self.less), self._tone,
               self.alignment() | QtCore.Qt.AlignVCenter)
        p.end()


TEXT_INK, NUM_INK = "أإجمالي", "(0,) ريال جم"   # أعلى الحروف وأنزلها


def less(font, px):
    """الخط نفسه أصغر بـ`px`."""
    if not px:
        return font
    f = QtGui.QFont(font)
    f.setPixelSize(max(8, QtGui.QFontInfo(font).pixelSize() - px))
    return f


def ink_height(font, ref=TEXT_INK):
    """ارتفاع الحروف نفسها — أقلّ من ارتفاع السطر بفراغيه."""
    r = QtGui.QFontMetricsF(font).tightBoundingRect(ref)
    return int(-(-r.height() // 1))


def ink_shift(font, height, ref=TEXT_INK):
    """كم يُزاح السطر ليقع حبرُه كاملاً في مكانٍ أقصر من سطره (فلا تُقصّ
    نقطتا الياء) — وصفرٌ إن اتّسع المكان للسطر."""
    m = QtGui.QFontMetricsF(font)
    if m.height() <= height:
        return 0.0
    r = m.tightBoundingRect(ref)
    return -(r.top() + r.bottom()) / 2 - (m.ascent() - m.descent()) / 2


def fit_font(font, text, width, least=9):
    """الخط نفسه، يصغر قليلاً إن ضاق العرض عن النص كاملاً."""
    f = QtGui.QFont(font)
    size = f.pixelSize() if f.pixelSize() > 0 else \
        QtGui.QFontInfo(f).pixelSize()
    while size > least:
        f.setPixelSize(int(size))
        if QtGui.QFontMetricsF(f).horizontalAdvance(text) <= width:
            break
        size -= 1
    return f


def digits(p, rect, text, font, tone="gold", align=None, dim=False):
    """نصٌّ بتدرّجٍ معدني وظلٍّ تحته — يصغر إن ضاق المكان ولا يُقصّ."""
    if not text:
        return
    align = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter \
        if align is None else align
    align = int(align) | QtCore.Qt.TextDontClip
    rect = rect.translated(0, ink_shift(font, rect.height(), NUM_INK))
    f = fit_font(font, text, rect.width() - 1)
    p.setFont(f)
    p.setPen(QtGui.QColor(0, 0, 0, 190))
    p.drawText(rect.translated(0, 1.3), int(align), text)
    m = QtGui.QFontMetricsF(f)
    mid = rect.center().y()
    g = QtGui.QLinearGradient(0, mid - m.ascent() * .62,
                              0, mid + m.ascent() * .48)
    a, b, c = TONES[tone][2]
    g.setColorAt(0, QtGui.QColor(a))
    g.setColorAt(.5, QtGui.QColor(b))
    g.setColorAt(1, QtGui.QColor(c))
    p.save()
    if dim:
        p.setOpacity(.45)
    p.setPen(QtGui.QPen(QtGui.QBrush(g), 1))
    p.drawText(rect, int(align), text)
    p.restore()


class Meter(QtWidgets.QWidget):
    """شريط الذهب أو النقد في السند: ما يُكتب الآن كبيراً، وما سُجّل في
    السند بجانبه، والسبيكة بعيارها (أو النقد) في طرفه.

    الرسم كله من `state` — فيُقرأ في الفحص وفي قارئ الشاشة كما يُرى."""

    def __init__(self, tone, title, art, parent=None):
        super().__init__(parent)
        self.setObjectName("artMeter")
        self._tone, self._art = tone, art
        self.state = {"title": title, "value": "0.00", "unit": "",
                      "sub": "", "total": "0.00", "total_unit": "",
                      "total_sub": "", "empty": True}
        self._cache, self._key = None, None
        self.shine = _Shine(self)
        self._h = 78
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                           QtWidgets.QSizePolicy.Fixed)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)

    def sizeHint(self):
        return QtCore.QSize(420, self._h)

    def minimumSizeHint(self):
        return QtCore.QSize(120, self._h)

    def set_height(self, h):
        if h != self._h:
            self._h = h
            self.updateGeometry()

    def set_state(self, art=None, shine=False, **kw):
        new = dict(self.state, **kw)
        if new == self.state and art in (None, self._art):
            return
        self.state = new
        self._art = art or self._art
        self.setAccessibleName(
            f"{new['title']}: {new['value']} {new['unit']} — {new['sub']}")
        self.setToolTip(
            f"{new['title']}: {new['value']} {new['unit']}\n{new['sub']}\n"
            f"المسجّل في السند: {new['total']} {new['total_unit']}"
            f" {new['total_sub']}".strip())
        self.update()
        if shine:
            self.shine.go()

    def _art_w(self):
        w = int((self.height() - 7) * RATIO) + 10
        # الأرقام أولاً: الصورة تصغر حتى نصفها ثم تختفي
        room = self.width() - 330
        return min(w, room) if room >= w * .5 else 0

    def paintEvent(self, _e):
        w, h = self.width(), self.height()
        dpr = self.devicePixelRatioF()
        aw = self._art_w()
        key = (w, h, dpr, self._tone, self._art, aw)
        if key != self._key:
            self._cache = plate(self.size(), dpr, self._tone, self._art,
                                art_w=aw)
            self._key = key
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        s = self.state
        R = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
        left, right = 14.0 + aw, w - (30.0 if w >= 420 else 16.0)
        room = right - left
        big_w = room * .56
        k, y0 = (h - 4) / 78.0, 2.0        # الأسطر داخل الإطار المجسّم
        base = self.font()

        def font(px, bold=False):
            f = QtGui.QFont(base)
            f.setPixelSize(max(9, int(round(px))))
            f.setBold(bold)
            return f

        def line(x, y, ww, hh, txt, px, col, bold=False):
            r = QtCore.QRectF(x, y0 + y, ww, hh)
            f = font(px, bold)
            r.translate(0, ink_shift(f, hh))
            p.setFont(fit_font(f, txt, ww, 8))
            p.setPen(col)
            p.drawText(r, int(R) | QtCore.Qt.TextDontClip, txt)

        soft, faint = _c("#F6E9C6", 235), _c("#E8DAB4", 185)
        if self._tone == "cash":
            soft, faint = _c("#DDF7EA", 235), _c("#BFE4D2", 190)
        # ── ما يُكتب الآن ──
        x = right - big_w
        line(x, 7 * k, big_w, 16 * k, s["title"], 12.5 * k, soft, True)
        unit = s["unit"]
        uf = font(12.5 * k, True)
        uw = min(big_w * .42,
                 QtGui.QFontMetricsF(uf).horizontalAdvance(unit) + 6)
        digits(p, QtCore.QRectF(x + uw, y0 + 22 * k, big_w - uw, 33 * k),
               s["value"], font(27 * k, True), self._tone, dim=s["empty"])
        line(x, 27 * k, uw, 28 * k, unit, 12.5 * k, faint, True)
        line(x, 55 * k, big_w, 16 * k, s["sub"], 12 * k, faint)
        # ── فاصلٌ ذهبي ثم المسجّل في السند ──
        sx = x - 9
        g = QtGui.QLinearGradient(0, 10 * k, 0, h - 10 * k)
        g.setColorAt(0, _c("#F3DB8C", 0))
        g.setColorAt(.5, _c("#F3DB8C", 170))
        g.setColorAt(1, _c("#F3DB8C", 0))
        p.fillRect(QtCore.QRectF(sx, 10 * k, 1.1, h - 20 * k), g)
        tw = sx - 9 - left
        line(left, 7 * k, tw, 16 * k, "المسجّل في السند", 12 * k, soft)
        digits(p, QtCore.QRectF(left, y0 + 23 * k, tw, 28 * k),
               s["total"], font(20 * k, True), self._tone,
               dim=s["total"] in ("0.00", ""))
        line(left, 52 * k, tw, 18 * k,
             " · ".join(v for v in (s["total_unit"], s["total_sub"]) if v),
             11.5 * k, faint)
        self.shine.paint(p, self.rect(), 11.0)
        p.end()


def meter_height(screen_h):
    """ارتفاع الشريط بحسب ارتفاع الشاشة — فلا يأكل من الجدول تحته."""
    return 100 if screen_h >= 860 else 88 if screen_h >= 760 else \
        76 if screen_h >= 660 else 63


class ArtGroup(QtWidgets.QGroupBox):
    """حاويةٌ بإطارٍ ذهبي معدني ونقشٍ خافت — وعنوانها على لوحةٍ منقوشة.

    مقاسها وحشوها كالحاوية العادية تماماً؛ الذي تغيّر رسمُها وحده."""

    def __init__(self, title="", tone="gold", parent=None):
        super().__init__(title, parent)
        self._tone, self.plain = tone, False
        self._cache, self._key = None, None

    def set_plain(self, on):
        """حاويةٌ عادية يرسمها التنسيق نفسه — كما كانت."""
        if on != self.plain:
            self.plain = on
            self._cache = self._key = None
            self.update()

    def set_tone(self, tone):
        if tone != self._tone:
            self._tone = tone
            self.update()

    def _dark(self):
        try:
            from ui import theme
            return theme.is_dark()
        except Exception:                        # noqa: BLE001
            return False

    def _draw(self, dpr, dark):
        w, h = self.width(), self.height()
        pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        f = QtGui.QFont(self.font())
        f.setBold(True)
        fm = QtGui.QFontMetricsF(f)
        top = min(20.0, max(12.0, float(self.contentsRect().top())))
        r = QtCore.QRectF(0, top - 6, w, h - top + 6)
        t = 5.4
        fr = framed(r.width(), r.height(), dpr, t, "thin")
        body = rounded(r.adjusted(1, 1, -1, -1),
                       1.62 * t if fr is not None else 11)
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        a, b = (("#262117", "#1B1811") if dark else ("#FFFEFB", "#FBF5E6"))
        g.setColorAt(0, QtGui.QColor(a))
        g.setColorAt(1, QtGui.QColor(b))
        p.fillPath(body, g)
        p.save()
        p.setClipPath(body)
        at = AT.get(self._tone, .1)
        if not (stone(p, r, dpr, "stone", at, .7, .45) if dark
                else stone(p, r, dpr, "marble", at, .7)):
            guilloche(p, r, "#D9B24A" if dark else "#B08E2A",
                      22 if dark else 26)
        p.restore()
        if fr is not None:
            p.drawPixmap(r.topLeft(), fr)
        else:
            frame(p, r, 11, 3.6, corners=False, width=1.7)
        # لوحة العنوان: معدنٌ منقوش على حدّ الإطار الأعلى
        t = self.title()
        if t:
            stops, _gl, _d = TONES[self._tone]
            tw = fm.horizontalAdvance(t) + 30
            q = QtCore.QRectF(w - tw - 18, r.top() - 9.0, tw, 22)
            chip = framed(q.width(), q.height(), dpr, 2.4, "thin")
            g = QtGui.QLinearGradient(q.topLeft(), q.bottomLeft())
            g.setColorAt(0, QtGui.QColor(stops[0]).lighter(135))
            g.setColorAt(1, QtGui.QColor(stops[1]))
            p.fillPath(rounded(q.adjusted(.5, .5, -.5, -.5),
                               3.9 if chip is not None else 9), g)
            if chip is not None:
                p.drawPixmap(q.topLeft(), chip)
            else:
                p.setPen(QtGui.QPen(metal(q), 1.3))
                p.setBrush(QtCore.Qt.NoBrush)
                p.drawPath(rounded(q.adjusted(.6, .6, -.6, -.6), 9))
            digits(p, q.adjusted(8, -1, -8, 0), t, f, "gold",
                   QtCore.Qt.AlignCenter)
        p.end()
        return pm

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        dpr, dark = self.devicePixelRatioF(), self._dark()
        key = (self.width(), self.height(), dpr, dark, self._tone,
               self.title(), self.font().key(),
               self.contentsRect().top())
        if key != self._key:
            self._cache, self._key = self._draw(dpr, dark), key
        p = QtGui.QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()


class ToneBadge(QtWidgets.QLabel):
    """شارة العملية في رأس الشاشة: مينا ملوّن في إطارٍ ذهبي — «فاتورة بيع»
    أخضر و«مرتجع بيع» أحمر — وسهمٌ مرسوم لاتجاه الذهب."""

    COLORS = {"in": ("#36B56C", "#167A40", "#0C5A2C"),
              "out": ("#E06055", "#B02E24", "#7E1A14")}

    def __init__(self, parent=None):
        super().__init__("", parent)
        self._t, self.plain = "in", False
        self._cache, self._key = None, None
        self.shine = _Shine(self)
        self.setAlignment(QtCore.Qt.AlignCenter)

    def show_plain(self, tone, label, edge):
        """الشارة العادية: لونٌ واحد وسهمٌ من الحروف — كما كانت."""
        self.plain, self._t = True, tone
        self.setText(("⬇  " if tone == "in" else "⬆  ") + label)
        self.setStyleSheet(
            f"QLabel#toneBadge {{ background: {edge}; color: #FFFFFF;"
            " font-weight: bold; font-size: 14px; border-radius: 12px;"
            " padding: 3px 14px; }")
        self.updateGeometry()

    def show_tone(self, tone, label):
        if self.plain:
            self.plain = False
            self.setStyleSheet("")
            self.setText("")
        new = (tone, label) != (self._t, self.text())
        self._t = tone if tone in self.COLORS else "in"
        self.setText(label)
        if new:
            self.update()
            self.shine.go()

    def sizeHint(self):
        if self.plain:
            return super().sizeHint()
        fm = QtGui.QFontMetrics(self._font())
        return QtCore.QSize(fm.horizontalAdvance(self.text()) + 66,
                            max(38, fm.height() + 12))

    minimumSizeHint = sizeHint

    def _font(self):
        f = QtGui.QFont(self.font())
        f.setBold(True)
        return f

    def _draw(self, dpr):
        w, h = self.width(), self.height()
        pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        hh = min(h - 2.0, 44.0)
        r = QtCore.QRectF(1, (h - hh) / 2.0, w - 2, hh)
        t = 4.0
        fr = framed(r.width(), r.height(), dpr, t, "thin")
        rad = 1.62 * t if fr is not None else min(13.0, hh / 2.0)
        a, b, c = self.COLORS[self._t]
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QtGui.QColor(a))
        g.setColorAt(.52, QtGui.QColor(b))
        g.setColorAt(1, QtGui.QColor(c))
        body = rounded(r.adjusted(.8, .8, -.8, -.8), rad)
        p.fillPath(body, g)
        p.save()
        p.setClipPath(body)
        guilloche(p, r, "#FFFFFF", 26, lines=7, waves=1.6)
        gl = QtGui.QLinearGradient(0, r.top(), 0, r.center().y())
        gl.setColorAt(0, QtGui.QColor(255, 255, 255, 88))
        gl.setColorAt(1, QtGui.QColor(255, 255, 255, 10))
        p.fillRect(QtCore.QRectF(r.left(), r.top(), r.width(), hh * .5), gl)
        p.restore()
        if fr is not None:
            p.drawPixmap(r.topLeft(), fr)
        else:
            p.setPen(QtGui.QPen(metal(r), 1.9))
            p.drawPath(rounded(r.adjusted(.9, .9, -.9, -.9), rad))
        # السهم في قرصٍ ذهبي على اليمين
        d = min(24.0, hh - 14)
        cx, cy = r.right() - 10 - d / 2, r.center().y()
        disc = QtCore.QRectF(cx - d / 2, cy - d / 2, d, d)
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(metal(disc))
        p.drawEllipse(disc)
        p.setBrush(QtGui.QColor(b))
        p.drawEllipse(disc.adjusted(1.8, 1.8, -1.8, -1.8))
        s = d * .24
        up = -1 if self._t == "out" else 1
        pen = QtGui.QPen(QtGui.QColor("#FFF6D2"), 2.0, QtCore.Qt.SolidLine,
                         QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawLine(QtCore.QPointF(cx, cy - s * up), QtCore.QPointF(cx, cy + s * up))
        p.drawPolyline(QtGui.QPolygonF([
            QtCore.QPointF(cx - s * .8, cy + s * .2 * up),
            QtCore.QPointF(cx, cy + s * up),
            QtCore.QPointF(cx + s * .8, cy + s * .2 * up)]))
        f = fit_font(self._font(), self.text(), w - d - 34)
        p.setFont(f)
        q = QtCore.QRectF(12, 0, w - d - 32, h)
        p.setPen(QtGui.QColor(0, 0, 0, 110))
        p.drawText(q.translated(0, 1.2), int(QtCore.Qt.AlignCenter),
                   self.text())
        p.setPen(QtGui.QColor("#FFFFFF"))
        p.drawText(q, int(QtCore.Qt.AlignCenter), self.text())
        p.end()
        return pm

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, self._t, self.text(),
               self.font().key())
        if key != self._key:
            self._cache, self._key = self._draw(dpr), key
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        self.shine.paint(p, self.rect(), 12.0)
        p.end()
