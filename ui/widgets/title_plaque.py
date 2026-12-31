# -*- coding: utf-8 -*-
"""لوحة اسم الشاشة (5.12.146): لكل شاشةٍ لوحتُها الفنية في الشريط العلوي.

طلب صاحب النظام: «لوحه فنيه لكل اسم شاشه … عاليه الدقه والاطار نفس اللوحات».

* اللوحة الزجاجية الفاتحة نفسها (`art_strip.glass`) بلا إطار، واسم الشاشة بحبرٍ
  غامق واضح (5.12.148)، ومعه **مجسّمٌ يخصّ الشاشة** (ميزانٌ للفواقد، خزنةٌ لخزينة التصنيع، طابعةٌ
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
ART_H, ART_W = 40, 71            # ارتفاع المجسّم · والمكان المتروك له
NAME, SNUG = 19, 15              # خطّ الاسم · وأصغره قبل أن يختفي المجسّم

# الاسم الافتراضي للشاشة (`NAV_KEY_ROLE`) → مجسّمها
SCREENS = {
    HOME: "home",
    # ── العمل اليومي ──
    "لوحة التحكم": "dashboard",
    "دليل الموديلات": "models",
    "حركة الطقم": "setmove",
    "كشف حساب": "statement",
    "الحركة اليومية": "daily",
    "الوارد من التصنيع": "incoming",
    "ملخص قسم التصنيع": "factory",
    "مبيعات/مرتجعات": "sale",
    "المبيعات والمرتجعات": "sale",
    "المشتريات/مرتجع المشتريات": "buy",
    "المشتريات": "buy",
    "المبيعات": "posted",
    "المبيعات الضريبية": "taxsale",
    "المشتريات الضريبية": "taxbuy",
    "سندات قبض/صرف": "vouchers",
    "العملاء — المبيعات والسداد": "customers",
    "مجموعات العملاء": "groups",
    "التسكيرات": "fixing",
    "القيود اليومية": "journal",
    "تقارير المبيعات والإنتاج": "reports",
    "التحليل والدراسات": "analysis",
    # ── الإدارة والتقارير ──
    "الإغلاق اليومي": "close",
    "دليل الحسابات (شجرة الحسابات)": "tree",
    "التكويد الموحّد لجهات التعامل": "coding",
    "أرصدة الأستاذ المساعد": "subledger",
    "الأرصدة الافتتاحية المخزنية": "opening",
    "تسوية فواقد الورشة": "losses",
    "حسابات الورشة": "workshop",
    "الجرد الفعلي": "stocktake",
    "إدارة وتحويل العمليات": "transfer",
    "سجل العمليات": "log",
    "سلامة السجل (بصمة القيود)": "integrity",
    "صحة النظام": "health",
    "مطابقة كشف البنك": "bank",
    "أرشيف المستندات والطباعة": "archive",
    "من عدّل ماذا بعد الترحيل": "edits",
    "المستندات المحذوفة": "deleted",
    "رواتب العمال والإدارة": "payroll",
    "الإقرار الضريبي (VAT)": "vat",
    "القوائم المالية": "finance",
    "تحليل مبيعات العملاء": "pie",
    "إنتاج خزينة التصنيع (مطابقة)": "vault",
    "تهيئة أرصدة أول المدة (تاريخ القطع)": "start",
    "الإقفال السنوي": "yearend",
    # ── الإدارة العليا ──
    "الحسابات والإيقاف": "access",
    # ── مجموعتا القائمة الجانبية (5.12.149) ──
    "الإدارة والتقارير": "admin",
    "الإدارة العليا": "crown",
}
OTHER = "ledger"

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
    """[المجسّم | المسار صغيراً فوق اسم الشاشة] على لوحةٍ فاتحة شفافة."""

    def __init__(self, title, path, parent=None):
        """`title` و`path`: ملصقا الشريط العاديّان — منهما الخطّ والنصّ."""
        super().__init__(parent)
        self.setObjectName("titlePlaque")
        self._title, self._path = title, path
        self._art = SCREENS[HOME]
        self._sub, self._name = "", ""
        self.tight, self._room = False, 0
        self._cache, self._key = None, None
        self.shine = A._Shine(self)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Fixed)
        self.setFixedHeight(HEIGHT)

    # ── ما يُعرض ─────────────────────────────────────────────────
    def show_screen(self, key, name, sub=""):
        art = SCREENS.get(str(key or ""), OTHER)
        new = (art, name, sub) != (self._art, self._name, self._sub)
        self._art, self._name, self._sub = art, name, sub
        self.setAccessibleName(name)
        self.updateGeometry()
        self.update()
        if new:
            self.shine.go()

    def text(self):
        return self._name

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
        if tight or emblem(self._art, ART_H, self.devicePixelRatioF()) is None:
            return 0
        return ART_W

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
        p = QtGui.QPainter(pm)
        p.setRenderHints(QtGui.QPainter.Antialiasing
                         | QtGui.QPainter.SmoothPixmapTransform, True)
        A.glass(p, QtCore.QRectF(0, 0, w, h), 10)
        if aw:
            c = QtCore.QPointF(w - 12 - aw / 2.0, h * .58)
            px = emblem(self._art, ART_H, dpr)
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
        key = (self.width(), self.height(), dpr, self._art, aw,
               id(A.look()))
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
            p.setPen(A.ink("sub"))
            p.drawText(top.translated(0, A.ink_shift(f, top.height())),
                       int(al | QtCore.Qt.AlignVCenter
                           | QtCore.Qt.TextDontClip), self._sub)
            low = QtCore.QRectF(box.left(), 19, box.width(), 26)
        else:
            low = QtCore.QRectF(box.left(), 5, box.width(), HEIGHT - 10)
        A.digits(p, low, self._name, big, al | QtCore.Qt.AlignVCenter)
        self.shine.paint(p, self.rect(), 10.0)
        p.end()


def heads(pal):
    """عناوين الأقسام داخل الشاشات (①، ②…): بيضاءُ بخيطٍ ذهبي تحتها، على
    اليمين حيث يبدأ القسم — لونٌ وموضعٌ فقط، فلا يتغيّر مقاسٌ في الشاشة."""
    from ui.widgets import art_look
    ground = (art_look.under(pal["surface"], pal["goldBright"], .91)
              if pal["surface"].upper() == "#FFFFFF" else pal["goldPale"])
    return (
        "QStackedWidget#screenHost QGroupBox::title {"
        " subcontrol-origin: margin; subcontrol-position: top left;"
        f" left: 16px; right: 0px; color: {pal['hdrFg']};"
        f" background: {ground}; border: none; border-radius: 6px;"
        " padding: 2px 13px 2px 13px; }"
        " QStackedWidget#screenHost QGroupBox {"
        " border-color: transparent; }")


def bar_css(pal, op=None):
    """سطح الشريط حول اللوحة: صافٍ بخيطٍ فاتح تحته، وزرّاه بلونه.

    `op`: (لون العملية، أرضيتها، حدّها) — أو بلا عملية."""
    ground, line = (op[1], op[2]) if op else (pal["goldSoft2"],
                                              pal["goldEdge"])
    nav, nav2 = pal["goldPale"], pal["goldSel"]
    if pal["surface"].upper() == "#FFFFFF":      # أبيضُ وخيطه وحده ملوّن
        from ui.widgets import art_look
        ground = pal["surface"]
        nav = art_look.under(pal["surface"], pal["goldBright"], .93)
        nav2 = art_look.under(pal["goldSoft"], pal["goldBright"], .93)
    return (
        "QFrame#subbar { background: qlineargradient(x1:0, y1:0, x2:0, y2:1,"
        f" stop:0 {pal['surface']}, stop:.6 {ground}, stop:1 {ground});"
        f" border-bottom: 3px solid {line}; }}"
        f" QToolButton#navToggle {{ color: {pal['hdrFg']};"
        f" background: {nav}; border: none; border-radius: 9px;"
        " padding: 6px 11px; }"
        " QToolButton#navToggle:hover, QToolButton#navToggle:checked {"
        f" background: {nav2}; }}"
        f" QToolButton#notesBtn {{ color: {pal['goldDim']}; }}")
