# -*- coding: utf-8 -*-
"""لوحة اسم الشاشة (5.12.146): لكل شاشةٍ لوحتُها الفنية في الشريط العلوي.

طلب صاحب النظام: «لوحه فنيه لكل اسم شاشه … عاليه الدقه والاطار نفس اللوحات».

* الإطار الذهبي والنقش من `art_strip` نفسه، واسم الشاشة بحروفٍ ذهبية، ومعه
  **مجسّمٌ يخصّ الشاشة** (ميزانٌ للفواقد، خزنةٌ لخزينة التصنيع، طابعةٌ
  للأرشيف…) من `assets/art/screens` — رُسمت لنا ثلاثية الأبعاد وتُحفظ جاهزة.
* **جزءٌ من خيار «فنية»**: «⚙ عرض ← 🖼 اللوحات والأشرطة». و«عادية» تُعيد
  الأيقونة والمسار والاسم كما كانت تماماً.
* لا يزيد ارتفاع الشريط ولا يفرض عرضاً: إن ضاق المكان اختفى المجسّم أولاً،
  ثم صغر الخطّ — ولا يُقصّ الاسم ولا تتمدّد النافذة.
* الصورة تُقرأ بمقاس عرضها فقط (نحو 50 كيلوبايت في الذاكرة) لا بأصلها.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui.widgets import art_strip as A

DIR = A.ART / "screens"
HOME = "::home::"
HEIGHT, RATIO = 50, 1.5          # ارتفاع اللوحة · عرض المجسّم إلى ارتفاعه
EDGE = 4.6                       # سماكة إطار اللوحة
NAME, SNUG = 19, 15              # خطّ الاسم · وأصغره قبل أن يختفي المجسّم

A.TONES.update({
    "navy": (("#142A4E", "#0B1930", "#060E1C"), "#6E9BE0",
             ("#FFF9E0", "#F9DE86", "#DDAE3E")),
    "slate": (("#2C2D33", "#191A1E", "#0D0D10"), "#C9CDD8",
              ("#FFF9E0", "#F9DE86", "#DDAE3E")),
    "wine": (("#3A1420", "#220B13", "#13060A"), "#E08C7A",
             ("#FFF9E0", "#F9DE86", "#DDAE3E")),
})

# الاسم الافتراضي للشاشة (`NAV_KEY_ROLE`) → (المجسّم، أرضية اللوحة)
SCREENS = {
    HOME: ("home", "gold"),
    # ── العمل اليومي ──
    "لوحة التحكم": ("dashboard", "slate"),
    "دليل الموديلات": ("models", "gold"),
    "حركة الطقم": ("setmove", "gold"),
    "كشف حساب": ("statement", "navy"),
    "الحركة اليومية": ("daily", "slate"),
    "الوارد من التصنيع": ("incoming", "gold"),
    "ملخص قسم التصنيع": ("factory", "gold"),
    "مبيعات/مرتجعات": ("sale", "in"),
    "المبيعات والمرتجعات": ("sale", "in"),
    "المشتريات/مرتجع المشتريات": ("buy", "in"),
    "المشتريات": ("buy", "in"),
    "المبيعات": ("posted", "cash"),
    "المبيعات الضريبية": ("taxsale", "cash"),
    "المشتريات الضريبية": ("taxbuy", "navy"),
    "سندات قبض/صرف": ("vouchers", "in"),
    "العملاء — المبيعات والسداد": ("customers", "navy"),
    "مجموعات العملاء": ("groups", "navy"),
    "التسكيرات": ("fixing", "gold"),
    "القيود اليومية": ("journal", "slate"),
    "تقارير المبيعات والإنتاج": ("reports", "cash"),
    "التحليل والدراسات": ("analysis", "slate"),
    # ── الإدارة والتقارير ──
    "الإغلاق اليومي": ("close", "slate"),
    "دليل الحسابات (شجرة الحسابات)": ("tree", "slate"),
    "التكويد الموحّد لجهات التعامل": ("coding", "gold"),
    "أرصدة الأستاذ المساعد": ("subledger", "slate"),
    "الأرصدة الافتتاحية المخزنية": ("opening", "gold"),
    "تسوية فواقد الورشة": ("losses", "wine"),
    "حسابات الورشة": ("workshop", "gold"),
    "الجرد الفعلي": ("stocktake", "cash"),
    "إدارة وتحويل العمليات": ("transfer", "slate"),
    "سجل العمليات": ("log", "wine"),
    "سلامة السجل (بصمة القيود)": ("integrity", "navy"),
    "صحة النظام": ("health", "slate"),
    "مطابقة كشف البنك": ("bank", "navy"),
    "أرشيف المستندات والطباعة": ("archive", "slate"),
    "من عدّل ماذا بعد الترحيل": ("edits", "slate"),
    "المستندات المحذوفة": ("deleted", "wine"),
    "رواتب العمال والإدارة": ("payroll", "cash"),
    "الإقرار الضريبي (VAT)": ("vat", "navy"),
    "القوائم المالية": ("finance", "slate"),
    "تحليل مبيعات العملاء": ("pie", "slate"),
    "إنتاج خزينة التصنيع (مطابقة)": ("vault", "gold"),
    "تهيئة أرصدة أول المدة (تاريخ القطع)": ("start", "cash"),
    "الإقفال السنوي": ("yearend", "gold"),
    # ── الإدارة العليا ──
    "الحسابات والإيقاف": ("access", "slate"),
}
OTHER = ("ledger", "slate")

_small = {}


def emblem(name, h, dpr):
    """المجسّم بارتفاع `h` على هذه الشاشة — يُقرأ مصغَّراً ويُحفظ مصغَّراً."""
    key = (name, h, dpr)
    if key not in _small:
        rd = QtGui.QImageReader(str(DIR / f"{name}.webp"))
        im = rd.read()
        px = None
        if not im.isNull():
            im = im.scaled(int(h * RATIO * dpr), int(h * dpr),
                           QtCore.Qt.KeepAspectRatio,
                           QtCore.Qt.SmoothTransformation)
            px = QtGui.QPixmap.fromImage(im)
            px.setDevicePixelRatio(dpr)
        _small[key] = px
    return _small[key]


class TitlePlaque(QtWidgets.QWidget):
    """[المجسّم | المسار صغيراً فوق اسم الشاشة] في إطارٍ ذهبي."""

    def __init__(self, title, path, parent=None):
        """`title` و`path`: ملصقا الشريط العاديّان — منهما الخطّ والنصّ."""
        super().__init__(parent)
        self.setObjectName("titlePlaque")
        self._title, self._path = title, path
        self._art, self._base = SCREENS[HOME]
        self._op, self._sub, self._name = None, "", ""
        self.tight, self._room = False, 0
        self._cache, self._key = None, None
        self.shine = A._Shine(self)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Fixed)
        self.setFixedHeight(HEIGHT)

    # ── ما يُعرض ─────────────────────────────────────────────────
    def show_screen(self, key, name, sub=""):
        art, tone = SCREENS.get(str(key or ""), OTHER)
        new = (art, name, sub) != (self._art, self._name, self._sub)
        self._art, self._base = art, tone
        self._name, self._sub = name, sub
        self.setAccessibleName(name)
        self.updateGeometry()
        self.update()
        if new:
            self.shine.go()

    def set_op(self, tone):
        """أخضر للبيع والقبض، أحمر للمرتجع والصرف — كلون العملية."""
        if tone != self._op:
            self._op = tone
            self.update()

    def text(self):
        return self._name

    def tone(self):
        return self._op if self._op in ("in", "out") else self._base

    # ── المقاس ───────────────────────────────────────────────────
    def _fonts(self, name=NAME):
        out = []
        for lbl, px in ((self._title, name), (self._path, 12)):
            lbl.ensurePolished()
            f = QtGui.QFont(lbl.font())
            f.setPixelSize(min(px, QtGui.QFontInfo(f).pixelSize()))
            out.append(f)
        return out

    def _art_w(self, tight):
        if tight or emblem(self._art, HEIGHT - 8, self.devicePixelRatioF()) \
                is None:
            return 0
        return int((HEIGHT - 8) * RATIO) + 8

    def width_for(self, tight, name=NAME):
        big, small = self._fonts(name)
        w = max(QtGui.QFontMetricsF(big).horizontalAdvance(self._name),
                QtGui.QFontMetricsF(small).horizontalAdvance(self._sub))
        return int(w) + 4 + 32 + self._art_w(tight)

    def give_way(self, over):
        """كم تنقص اللوحة ليتّسع الشريط لأدوات الشاشة وقد زاد `over`: يصغر
        خطّ الاسم قليلاً، فإن لم يكفِ اختفى المجسّم. (الشريط يحسب بـ
        `spare` أولاً ثم يناديها **مرةً**: كل تغييرٍ هنا يطلب حساباً جديداً)"""
        wide, room, tight = self.width_for(False), 0, False
        if over > 0:
            if over <= wide - self.width_for(False, SNUG):
                room = wide - int(over)
            else:
                tight = True
        if (tight, room) != (self.tight, self._room):
            self.tight, self._room = tight, room
            self.updateGeometry()
            self.update()

    def spare(self):
        """أقصى ما تتنازل عنه من عرضها: مجسّمها."""
        return self.width_for(False) - self.width_for(True)

    def sizeHint(self):
        return QtCore.QSize(self._room or self.width_for(self.tight), HEIGHT)

    def minimumSizeHint(self):
        return QtCore.QSize(110, HEIGHT)

    # ── الرسم ────────────────────────────────────────────────────
    def _draw(self, dpr, aw):
        w, h = self.width(), self.height()
        pm = QtGui.QPixmap(max(1, int(w * dpr)), max(1, int(h * dpr)))
        pm.setDevicePixelRatio(dpr)
        pm.fill(QtCore.Qt.transparent)
        glow = A.TONES[self.tone()][1]
        r = QtCore.QRectF(0, 0, w, h)
        fr = A.framed(w, h, dpr, EDGE, "bead")
        p = QtGui.QPainter(pm)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.SmoothPixmapTransform, True)
        p.save()
        p.setClipPath(A.rounded(r.adjusted(1, 1, -1, -1), 1.62 * EDGE))
        A.inlay(p, r, self.tone(), dpr, 0, .34)
        if aw:
            c = QtCore.QPointF(w - 8 - aw / 2.0, h * .58)
            rg = QtGui.QRadialGradient(c, aw * .72)
            rg.setColorAt(0, A._c(glow, 96))
            rg.setColorAt(1, A._c(glow, 0))
            p.fillRect(r, rg)
        gl = QtGui.QLinearGradient(0, 0, 0, h * .5)
        gl.setColorAt(0, QtGui.QColor(255, 255, 255, 34))
        gl.setColorAt(1, QtGui.QColor(255, 255, 255, 4))
        p.fillRect(QtCore.QRectF(0, 0, w, h * .5), gl)
        p.restore()
        if fr is not None:
            p.drawPixmap(0, 0, fr)
        else:
            A.frame(p, r, 10.0, gap=3.4, corners=False, width=1.8)
        if aw:                   # المجسّم أمام الإطار — يبرز منه قليلاً
            px = emblem(self._art, HEIGHT - 8, dpr)
            iw, ih = px.width() / dpr, px.height() / dpr
            p.drawPixmap(QtCore.QPointF(c.x() - iw / 2, (h - ih) / 2), px)
        p.end()
        return pm

    def paintEvent(self, _e):
        dpr = self.devicePixelRatioF()
        # ضاق عن المجسّم والاسم معاً: الاسم أولاً
        aw = self._art_w(self.tight)
        if aw and self.width() < self.width_for(False, SNUG) - 2:
            aw = 0
        key = (self.width(), self.height(), dpr, self.tone(), self._art, aw)
        if key != self._key:
            self._cache, self._key = self._draw(dpr, aw), key
        p = QtGui.QPainter(self)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.TextAntialiasing, True)
        p.drawPixmap(0, 0, self._cache)
        big, small = self._fonts()
        box = QtCore.QRectF(self.rect()).adjusted(14, 0, -(16 + aw), 0)
        al = QtCore.Qt.AlignRight | QtCore.Qt.AlignAbsolute
        if self._sub:
            top = QtCore.QRectF(box.left(), 5, box.width(), 16)
            f = A.fit_font(small, self._sub, box.width(), 8)
            p.setFont(f)
            p.setPen(QtGui.QColor(A.SUB_INK))
            p.drawText(top.translated(0, A.ink_shift(f, top.height())),
                       int(al | QtCore.Qt.AlignVCenter
                           | QtCore.Qt.TextDontClip), self._sub)
            low = QtCore.QRectF(box.left(), 19, box.width(), 26)
        else:
            low = QtCore.QRectF(box.left(), 5, box.width(), HEIGHT - 10)
        A.digits(p, low, self._name, big, "gold",
                 al | QtCore.Qt.AlignVCenter)
        self.shine.paint(p, self.rect(), 10.0)
        p.end()


# عناوين الأقسام داخل الشاشات (①، ②…): لوحاتٌ صغيرة بالحلية نفسها على
# اليمين حيث يبدأ القسم — لونٌ وموضعٌ فقط، فلا يتغيّر مقاسٌ في الشاشة
# الإطار المصوَّر نفسه لما ترسمه ورقة التنسيق (عناوين الأقسام وزرّ ☰)
_CHIP = (A.ART / "frame" / "chip.png")


def _rim(px, plain):
    """لوحةٌ داكنة بإطارها المصوَّر بعرض `px` — أو `plain` إن غابت الصورة."""
    if not _CHIP.is_file():
        return plain
    return (f" background: transparent; border-radius: 0px; border-width: {px}px;"
            f" border-image: url(\"{_CHIP.as_posix()}\")"
            " 9 9 9 9 stretch stretch;")


_DARK = (" background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
         " stop:0 #43330F, stop:.5 #241A09, stop:1 #130E06);"
         " border: 2px solid #D8B04A; border-radius: 6px;")
HEADS = (
    "QStackedWidget#screenHost QGroupBox::title {"
    " subcontrol-origin: margin; subcontrol-position: top left; left: 16px;"
    " right: 0px; color: #F6DD8E; padding: -2px 9px -2px 9px;"
    + _rim(4, _DARK) + " }"
    # وحدُّ القسم نفسه ذهبيٌّ رفيع — لونٌ وحده، والسماكة كما هي
    " QStackedWidget#screenHost QGroupBox {"
    " border-color: rgba(198, 156, 52, 190); }")

GOLD_LINE = ("qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #8C6714,"
             " stop:.18 #E3C265, stop:.34 #B98E25, stop:.5 #FFF0BF,"
             " stop:.66 #B98E25, stop:.82 #E3C265, stop:1 #8C6714)")


def bar_css(pal, op=None):
    """سطح الشريط حول اللوحة: هادئٌ بخيطٍ ذهبي تحته، وزرّاه بحليته.

    `op`: (لون العملية، أرضيتها، حدّها) — أو بلا عملية."""
    top, dark = pal["surface"], pal["goldDim"]
    if op:
        _fg, bg, edge = op
        ground, line = bg, (
            "qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            f" stop:0 {edge}, stop:.3 #B98E25, stop:.42 #FFF0BF,"
            f" stop:.54 #B98E25, stop:.75 {edge}, stop:1 {edge})")
    else:
        ground, line = pal["goldSoft2"], GOLD_LINE
    return (
        "QFrame#subbar { background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
        f" stop:0 {top}, stop:.45 {ground}, stop:1 {ground});"
        f" border-bottom: 3px solid {line}; }}"
        " QToolButton#navToggle { color: #F3DB8C;" + _rim(5, _DARK)
        + " padding: 1px 6px; }"
        " QToolButton#navToggle:hover, QToolButton#navToggle:checked {"
        " color: #FFF9E2; }"
        f" QToolButton#notesBtn {{ color: {dark}; }}")
