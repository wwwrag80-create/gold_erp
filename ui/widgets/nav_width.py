# -*- coding: utf-8 -*-
"""عرض القائمة الجانبية بقدر أطول اسمٍ فيها (5.12.127).

كان ثابتاً (260)، فتُقصّ الأسماء الطويلة: «العملاء — المبيعا…». الآن يُقاس
أطول اسمٍ ظاهر بخطّه الحقيقي (ومعه أيقونته وسهمه) وتتسع القائمة له إلى
اليسار — ولا تأخذ من النافذة أكثر من نسبةٍ محدودة، فلا تضيق الشاشة بجانبها
على جهازٍ صغير، ولا تتمدد النافذة. ويُعاد القياس حين يتغيّر اسمٌ أو ترتيبٌ أو
حجم الخط أو حجم النافذة.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui.widgets import nav_arrow

BASE = 260        # العرض المعتاد — لا أقل منه
CAP = 420         # ولا أكثر من هذا مهما طال الاسم
SHARE = 0.27      # ولا أكثر من هذه النسبة من عرض النافذة
ROOM = 1040       # ما يبقى للشاشة المفتوحة بجانبها — فلا تُسحب يميناً ويساراً
SLACK = 14        # فراغٌ بعد أطول اسم (ومعه إطار القائمة)


def text_need(tree, item, icon_w=None):
    """ما يحتاجه هذا البند ليظهر اسمه كاملاً (بحشوه وأيقونته وسهمه)."""
    fm = QtGui.QFontMetrics(nav_arrow.item_font(tree, item))
    icon = 0 if item.icon(0).isNull() else (
        icon_w or tree.iconSize().width())
    kids = item.childCount() > 0
    return (fm.horizontalAdvance(item.text(0))
            + nav_arrow.used_width(icon, kids) + SLACK)


def limit(tree):
    """أقصى عرضٍ للقائمة في هذه النافذة. في الرئيسية حصّتها كلها، وبجانب
    شاشةٍ مفتوحة («☰») لا تزيد عن المعتاد إلا إن بقي للشاشة `ROOM`."""
    win = tree.window()
    if win.isVisible():
        w = win.width()
    else:                     # قبل الظهور: النافذة تُفتح ملء الشاشة
        scr = QtWidgets.QApplication.primaryScreen()
        w = scr.availableGeometry().width() if scr is not None else 1366
    top = min(CAP, int(w * SHARE))
    if getattr(win, "_current_row", 0):
        top = min(top, w - ROOM)
    return max(BASE, top)


def needed(tree, icon_w=None):
    need = BASE
    for i in range(tree.topLevelItemCount()):
        it = tree.topLevelItem(i)
        if not it.isHidden():
            need = max(need, text_need(tree, it, icon_w))
    bar = tree.verticalScrollBar()          # نافذةٌ قصيرة: شريط التمرير
    need += bar.sizeHint().width() if bar.maximum() > 0 else 0
    return int(need)


def wanted(tree):
    return min(needed(tree), limit(tree))


def fit_art(tree):
    """«فنية» (5.12.149): المجسّم كبيرٌ ما اتسع المكان، وأصغر في النافذة
    الضيقة — فالاسم كاملٌ دائماً ولا يُقصّ لأجل الرسم."""
    from ui.widgets import nav_icons
    if not nav_icons.art():
        return
    big = nav_icons.ART
    size = big if needed(tree, big.width()) <= limit(tree) else nav_icons.SNUG
    if tree.iconSize() != size:
        tree.setIconSize(size)


class NavPanel(QtWidgets.QWidget):
    """عمود القائمة: يطلب عرضه طلباً ولا يفرضه — فأصغر مقاسٍ تقبله النافذة
    كما كان، والقائمة تتنازل عمّا زاد عن المعتاد إن ضاق المكان."""

    nav_w = BASE

    def set_nav_width(self, w):
        self.nav_w = w
        self.setMinimumWidth(BASE)
        self.setMaximumWidth(w)
        self.updateGeometry()

    def sizeHint(self):
        return QtCore.QSize(self.nav_w, super().sizeHint().height())


class NavWidth(QtCore.QObject):
    """يضبط عرض القائمة وعمودها معاً، ويتابع ما يغيّره."""

    def __init__(self, tree, panel):
        super().__init__(tree)
        self._tree, self._panel, self._last = tree, panel, 0
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.apply)
        m = tree.model()
        for sig in (m.dataChanged, m.rowsInserted, m.rowsRemoved,
                    m.rowsMoved, m.modelReset):
            sig.connect(self.later)
        tree.verticalScrollBar().rangeChanged.connect(self.later)
        tree.installEventFilter(self)
        tree.window().installEventFilter(self)
        panel.installEventFilter(self)
        self.apply()

    def later(self, *_):
        self._timer.start()

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QtCore.QEvent.Resize:
            if obj is not self._tree and obj is not self._panel:
                self.later()
        elif t == QtCore.QEvent.Show and obj is self._panel:
            self.apply()           # من الرئيسية إلى «☰» داخل شاشة والعكس
        elif t in (QtCore.QEvent.FontChange, QtCore.QEvent.StyleChange):
            self.later()
        return False

    def apply(self):
        try:
            self._tree.ensurePolished()
            fit_art(self._tree)
            w = wanted(self._tree)
            if w != self._last:
                self._last = w
                self._panel.set_nav_width(w)
        except RuntimeError:
            pass


def install(tree, panel):
    tree._nav_width = NavWidth(tree, panel)
    return tree._nav_width
