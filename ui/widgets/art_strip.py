# -*- coding: utf-8 -*-
"""الأشرطة الفنية: لوحةٌ زجاجية فاتحة صافية ومعها مشهدٌ ثلاثي الأبعاد.

طلب صاحب النظام (5.12.145): شريطٌ رسومي عالي الجودة يُسجَّل فيه الذهب والنقد
في سندات القبض والصرف، ورفعُ شريط المبيعات والمشتريات ومرتجعاتها إلى شريطٍ
فنيٍّ تقني. ثم (5.12.148): «اللوحات لا تجعلهم لوناً غامضاً أو أسود أو داكناً،
الأفضل فاتحٌ واضح بلونٍ موحّد — ولا إطارات — والخطوط ذات تباينٍ عالٍ».

* **لونٌ واحد لكل اللوحات**: زجاجٌ أبيض يميل إلى العاجي، شفافٌ على ما تحته،
  بلا إطارٍ ولا زخرفة، والأرقام والعناوين حبرٌ غامق فوقه (`glass` و`ink`).
* **الصور** في `assets/art` مشاهدُ ثلاثية الأبعاد رُسمت لنا (سبائك مختومة
  بعيارها، رزمٌ وعملات، أطقم) — جاهزةٌ في البرنامج، فلا مكتبةَ تُثبَّت على
  الجهاز ولا بطاقةَ رسومٍ تُطلب. وتُركَّب اللوحة مرةً لكل مقاسٍ ثم تُحفظ
  صورةً. واللمعة تمرّ مرةً واحدة عند تغيّر العملية أو إضافة سطر، وتُطفأ مع
  «التأثيرات الحديثة».
* **اختيارٌ لمن يريده** (`art_on` — «⚙ عرض ← 🖼 اللوحات والأشرطة»): «فنية»
  أو «عادية» كما كانت الشاشات قبلها، والمفتوح منها يتحوّل في الحال
  (`set_plain` في كل قطعة).
* **الحجم ثابتٌ من العرض المتاح**: لا يفرض عرضاً على شاشته، فلا تمدّد ولا
  سحبٌ يميناً ويساراً؛ وما ضاق عنه المكان (الصورة أولاً) يختفي.
"""
import pathlib

from PyQt5 import QtCore, QtGui, QtWidgets

ART = pathlib.Path(__file__).resolve().parents[2] / "assets" / "art"
RATIO = 2.4                      # عرض صور المشاهد إلى ارتفاعها

# (أعلى الزجاج، أسفله، حبر العنوان، حبر الشرح، تدرّج الأرقام، الوهج، الفاصل)
# «الأبيض يكتسح» (5.12.149): الزجاج واللوحات بيضاءُ، والذهبيّ خيطٌ وفاصل
LIGHT = dict(top=(255, 255, 255, 250), low=(255, 255, 255, 250),
             title="#2A2008", sub="#403B30",
             digits=("#4A3706", "#2E2204", "#171003"),
             glow="#F0C95A", halo=0, line="#D9BC6A", tag=("#FFFFFF", "#FFFFFF"),
             under="#D6B24A",
             box=("#FFFFFF", "#FFFFFF"), shine=(236, 196, 92, 70))
DARK = dict(top=(255, 255, 255, 22), low=(255, 236, 190, 30),
            title="#F6EBCB", sub="#D8CDB2",
            digits=("#FFF6D8", "#F9E3A0", "#EBC562"),
            glow="#D9A92E", halo=60, line="#8F7738",
            tag=("#4A3F26", "#3C331F"), under="",
            box=("#232019", "#1E1C17"), shine=(255, 236, 180, 70))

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
        im = QtGui.QImage(str(ART / f"{name}.webp"))
        _pix[name] = None if im.isNull() else \
            QtGui.QPixmap.fromImage(_soften(im))
    return _pix[name]


def _soften(im):
    """يُذيب حوافّ المشهد: ظلُّه يبلغ طرف الصورة، فيُرى على الأرضية الفاتحة
    مستطيلاً رمادياً إن لم يذب."""
    im = im.convertToFormat(QtGui.QImage.Format_ARGB32_Premultiplied)
    w, h = im.width(), im.height()
    p = QtGui.QPainter(im)
    p.setCompositionMode(QtGui.QPainter.CompositionMode_DestinationIn)
    for a, b, at in (((0, 0), (w, 0), .10), ((0, 0), (0, h), .12)):
        g = QtGui.QLinearGradient(*a, *b)
        for x, v in ((0, 0), (at, 255), (1 - at, 255), (1, 0)):
            g.setColorAt(x, QtGui.QColor(0, 0, 0, v))
        p.fillRect(im.rect(), g)
    p.end()
    return im


def look():
    """ألوان اللوحات للمظهر الحالي — واحدةٌ لكل لوحةٍ في البرنامج."""
    try:
        from ui import theme
        return DARK if theme.is_dark() else LIGHT
    except Exception:                            # noqa: BLE001
        return LIGHT


def ink(name):
    return QtGui.QColor(look()[name])


def rounded(rect, rad):
    p = QtGui.QPainterPath()
    p.addRoundedRect(QtCore.QRectF(rect), rad, rad)
    return p


def glass(p, r, rad):
    """أرضيةُ كل لوحة: زجاجٌ فاتح شفاف — بلا إطارٍ ولا ظلٍّ ولا زخرفة."""
    r = QtCore.QRectF(r)
    c = look()
    g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
    g.setColorAt(0, QtGui.QColor(*c["top"]))
    g.setColorAt(1, QtGui.QColor(*c["low"]))
    p.fillPath(rounded(r, rad), g)


EDGE = 14                        # من حافة اللوحة إلى أول الكتابة


def plate(size, dpr, art=None, rad=10.0, art_w=0):
    """لوحة الشريط كاملةً بلا أرقامها — صورةٌ واحدة تُحفظ."""
    w, h = size.width(), size.height()
    pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
    pm.setDevicePixelRatio(dpr)
    pm.fill(QtCore.Qt.transparent)
    r = QtCore.QRectF(0, 0, w, h)
    p = QtGui.QPainter(pm)
    p.setRenderHints(QtGui.QPainter.Antialiasing
                     | QtGui.QPainter.SmoothPixmapTransform, True)
    glass(p, r, rad)
    if art_w:
        p.setClipPath(rounded(r, rad))
        # وهجٌ خافت خلف المشهد ثم المشهد نفسه — في الطرف الأيسر
        c = QtCore.QPointF(art_w * .52, h * .62)
        rg = QtGui.QRadialGradient(c, art_w * .62)
        c_ = look()
        if c_["halo"]:
            rg.setColorAt(0, _c(c_["glow"], c_["halo"]))
            rg.setColorAt(1, _c(c_["glow"], 0))
            p.fillRect(r, rg)
        px = scene(art) if art else None
        if px is not None:
            ah = h - 6.0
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
    p.end()
    return pm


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
        c = look()["shine"]
        g.setColorAt(0, QtGui.QColor(*c[:3], 0))
        g.setColorAt(.5, QtGui.QColor(*c))
        g.setColorAt(1, QtGui.QColor(*c[:3], 0))
        p.fillPath(rounded(r, rad), g)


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
        self.shine.go()                 # العملية تغيّرت: لمعةٌ واحدة

    def art_width(self):
        if not self._art or self.width() < self._art_min \
                or scene(self._art) is None:
            return 0
        return int((self.height() - 7) * RATIO) + 12

    def _margins(self):
        if self.plain:
            self.lay.setContentsMargins(0, 0, 0, 0)
            return
        self.lay.setContentsMargins(max(EDGE, 8 + self.art_width()),
                                    self._pad, EDGE, self._pad)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._margins()

    def paintEvent(self, _e):
        if self.plain:
            return
        dpr = self.devicePixelRatioF()
        aw = self.art_width()
        key = (self.width(), self.height(), dpr, self._art, aw, id(look()))
        if key != self._key:
            self._cache = plate(self.size(), dpr, self._art, art_w=aw)
            self._key = key
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        self.shine.paint(p, self.rect(), 10.0)
        p.end()


class GoldLine(QtWidgets.QWidget):
    """فاصلٌ ذهبي رفيع يذوب طرفاه — بين خانات الشريط."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(9)

    def paintEvent(self, _e):
        h = self.height()
        g = QtGui.QLinearGradient(0, 0, 0, h)
        c = look()["line"]
        g.setColorAt(0, _c(c, 0))
        g.setColorAt(.5, _c(c, 170))
        g.setColorAt(1, _c(c, 0))
        p = QtGui.QPainter(self)
        p.fillRect(QtCore.QRectF(4, 0, 1.1, h), g)
        p.end()


class Digits(QtWidgets.QLabel):
    """رقمٌ بحبرٍ ذهبيٍّ غامق على الشريط — نصُّه نصُّ `QLabel` كما هو."""

    def __init__(self, text=""):
        super().__init__(text)
        self.plain = False
        self.less = 0                # كم يصغر خطّه حين يتراصّ الشريط
        self.setAttribute(QtCore.Qt.WA_StyledBackground, False)

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        digits(p, QtCore.QRectF(self.contentsRect()), self.text(),
               less(self.font(), self.less),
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


def digits(p, rect, text, font, align=None, dim=False):
    """نصٌّ بحبرٍ ذهبيٍّ غامق عالي التباين — يصغر إن ضاق ولا يُقصّ."""
    if not text:
        return
    align = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter \
        if align is None else align
    align = int(align) | QtCore.Qt.TextDontClip
    rect = rect.translated(0, ink_shift(font, rect.height(), NUM_INK))
    f = fit_font(font, text, rect.width() - 1)
    p.setFont(f)
    m = QtGui.QFontMetricsF(f)
    mid = rect.center().y()
    g = QtGui.QLinearGradient(0, mid - m.ascent() * .62,
                              0, mid + m.ascent() * .48)
    a, b, c = look()["digits"]
    g.setColorAt(0, QtGui.QColor(a))
    g.setColorAt(.5, QtGui.QColor(b))
    g.setColorAt(1, QtGui.QColor(c))
    p.save()
    if dim:
        p.setOpacity(.55)
    p.setPen(QtGui.QPen(QtGui.QBrush(g), 1))
    p.drawText(rect, int(align), text)
    p.restore()


class Meter(QtWidgets.QWidget):
    """شريط الذهب أو النقد في السند: ما يُكتب الآن كبيراً، وما سُجّل في
    السند بجانبه، والسبيكة بعيارها (أو النقد) في طرفه.

    الرسم كله من `state` — فيُقرأ في الفحص وفي قارئ الشاشة كما يُرى."""

    def __init__(self, title, art, parent=None):
        super().__init__(parent)
        self.setObjectName("artMeter")
        self._art = art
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
        key = (w, h, dpr, self._art, aw, id(look()))
        if key != self._key:
            self._cache = plate(self.size(), dpr, self._art, art_w=aw)
            self._key = key
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        s = self.state
        R = QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
        left, right = 14.0 + aw, w - float(EDGE)
        room = right - left
        big_w = room * .56
        k, y0 = (h - 4) / 78.0, 2.0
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

        soft, faint = ink("title"), ink("sub")
        # ── ما يُكتب الآن ──
        x = right - big_w
        line(x, 7 * k, big_w, 16 * k, s["title"], 12.5 * k, soft, True)
        unit = s["unit"]
        uf = font(12.5 * k, True)
        uw = min(big_w * .42,
                 QtGui.QFontMetricsF(uf).horizontalAdvance(unit) + 6)
        digits(p, QtCore.QRectF(x + uw, y0 + 22 * k, big_w - uw, 33 * k),
               s["value"], font(27 * k, True), dim=s["empty"])
        line(x, 27 * k, uw, 28 * k, unit, 12.5 * k, faint, True)
        line(x, 55 * k, big_w, 16 * k, s["sub"], 12 * k, faint)
        # ── فاصلٌ خفيف ثم المسجّل في السند ──
        sx = x - 9
        g = QtGui.QLinearGradient(0, 10 * k, 0, h - 10 * k)
        c = look()["line"]
        g.setColorAt(0, _c(c, 0))
        g.setColorAt(.5, _c(c, 170))
        g.setColorAt(1, _c(c, 0))
        p.fillRect(QtCore.QRectF(sx, 10 * k, 1.1, h - 20 * k), g)
        tw = sx - 9 - left
        line(left, 7 * k, tw, 16 * k, "المسجّل في السند", 12 * k, soft)
        digits(p, QtCore.QRectF(left, y0 + 23 * k, tw, 28 * k),
               s["total"], font(20 * k, True),
               dim=s["total"] in ("0.00", ""))
        line(left, 52 * k, tw, 18 * k,
             " · ".join(v for v in (s["total_unit"], s["total_sub"]) if v),
             11.5 * k, faint)
        self.shine.paint(p, self.rect(), 10.0)
        p.end()


def meter_height(screen_h):
    """ارتفاع الشريط بحسب ارتفاع الشاشة — فلا يأكل من الجدول تحته."""
    return 100 if screen_h >= 860 else 88 if screen_h >= 760 else \
        76 if screen_h >= 660 else 63


class ArtGroup(QtWidgets.QGroupBox):
    """قسمٌ أبيض صافٍ بلا إطار — وعنوانه فوق خيطٍ ذهبيٍّ قصير.

    مقاسه وحشوه كالحاوية العادية تماماً؛ الذي تغيّر رسمُه وحده."""

    def __init__(self, title="", parent=None):
        super().__init__(title, parent)
        self.plain = False
        self._cache, self._key = None, None

    def set_plain(self, on):
        """حاويةٌ عادية يرسمها التنسيق نفسه — كما كانت."""
        if on != self.plain:
            self.plain = on
            self._cache = self._key = None
            self.update()

    def _draw(self, dpr):
        w, h = self.width(), self.height()
        pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtCore.Qt.transparent)
        p = QtGui.QPainter(pm)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        f = QtGui.QFont(self.font())
        f.setBold(True)
        c = look()
        top = min(20.0, max(12.0, float(self.contentsRect().top())))
        r = QtCore.QRectF(0, top - 6, w, h - top + 6)
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QtGui.QColor(c["box"][0]))
        g.setColorAt(1, QtGui.QColor(c["box"][1]))
        p.fillPath(rounded(r, 10), g)
        t = self.title()
        if t:
            tw = QtGui.QFontMetricsF(f).horizontalAdvance(t) + 30
            q = QtCore.QRectF(w - tw - 18, r.top() - 9.0, tw, 22)
            g = QtGui.QLinearGradient(q.topLeft(), q.bottomLeft())
            g.setColorAt(0, QtGui.QColor(c["tag"][0]))
            g.setColorAt(1, QtGui.QColor(c["tag"][1]))
            p.fillPath(rounded(q, 6), g)
            if c["under"]:                   # خيطٌ ذهبيٌّ قصير تحت العنوان
                p.fillPath(rounded(QtCore.QRectF(
                    q.left() + 12, q.bottom() - 1.6, q.width() - 24, 2.2),
                    1.1), QtGui.QColor(c["under"]))
            digits(p, q.adjusted(8, -1, -8, 0), t, f, QtCore.Qt.AlignCenter)
        p.end()
        return pm

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, id(look()),
               self.title(), self.font().key(),
               self.contentsRect().top())
        if key != self._key:
            self._cache, self._key = self._draw(dpr), key
        p = QtGui.QPainter(self)
        p.drawPixmap(0, 0, self._cache)
        p.end()


class ToneBadge(QtWidgets.QLabel):
    """شارة العملية في رأس الشاشة: «فاتورة بيع» على أخضرَ فاتح و«مرتجع بيع»
    على أحمرَ فاتح — بحروفٍ غامقة من اللون نفسه، وسهمٌ لاتجاه الذهب."""

    # (أعلى الأرضية، أسفلها، الحبر) — ثم للمظهر الليلي
    COLORS = {"in": ("#F0FBF3", "#D6F1DE", "#0B5526"),
              "out": ("#FEF4F3", "#FBDDDA", "#8F1414")}
    NIGHT = {"in": ("#1F4A2F", "#183A25", "#C9F5D6"),
             "out": ("#552625", "#431D1C", "#FFD3CF")}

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
        a, b, fg = (self.NIGHT if look() is DARK else self.COLORS)[self._t]
        fg = QtGui.QColor(fg)
        g = QtGui.QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QtGui.QColor(a))
        g.setColorAt(1, QtGui.QColor(b))
        p.fillPath(rounded(r, 9), g)
        # السهم في قرصٍ صافٍ على اليمين
        d = min(24.0, hh - 14)
        cx, cy = r.right() - 10 - d / 2, r.center().y()
        p.setPen(QtCore.Qt.NoPen)
        p.setBrush(QtGui.QColor(255, 255, 255, 40 if look() is DARK else 215))
        p.drawEllipse(QtCore.QRectF(cx - d / 2, cy - d / 2, d, d))
        s = d * .24
        up = -1 if self._t == "out" else 1
        p.setPen(QtGui.QPen(fg, 2.0, QtCore.Qt.SolidLine,
                            QtCore.Qt.RoundCap, QtCore.Qt.RoundJoin))
        p.setBrush(QtCore.Qt.NoBrush)
        p.drawLine(QtCore.QPointF(cx, cy - s * up),
                   QtCore.QPointF(cx, cy + s * up))
        p.drawPolyline(QtGui.QPolygonF([
            QtCore.QPointF(cx - s * .8, cy + s * .2 * up),
            QtCore.QPointF(cx, cy + s * up),
            QtCore.QPointF(cx + s * .8, cy + s * .2 * up)]))
        p.setFont(fit_font(self._font(), self.text(), w - d - 34))
        p.setPen(fg)
        p.drawText(QtCore.QRectF(12, 0, w - d - 32, h),
                   int(QtCore.Qt.AlignCenter), self.text())
        p.end()
        return pm

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        dpr = self.devicePixelRatioF()
        key = (self.width(), self.height(), dpr, self._t, self.text(),
               self.font().key(), id(look()))
        if key != self._key:
            self._cache, self._key = self._draw(dpr), key
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.Antialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        self.shine.paint(p, self.rect(), 9.0)
        p.end()
