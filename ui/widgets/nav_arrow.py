# -*- coding: utf-8 -*-
"""سهمٌ ذهبيٌّ بارز بجانب كل مجموعةٍ في القائمة الجانبية تحتها شاشات.

السهم الافتراضي للشجرة صغيرٌ باهت ويضيع بين الأيقونات، فلا يُعرف أن
«الإدارة والتقارير» مثلاً تفتح على شاشاتٍ تحتها. هنا يُرسم بدلاً منه
سهمٌ داخل دائرةٍ بلون الهوية في طرف البند:
  ◂ المجموعة مطويّة (اضغط لتفتح)   ▾ مفتوحة (اضغط لتطوي)
يُرسم لأي بندٍ له أبناء — مجموعةً، أو شاشةً في داخلها شاشات (5.2.4)،
ولو صنعه المستخدم بالسحب والإفلات — والنقر على اسم الشاشة يفتحها كالعادة.
ولا يُكتب في نص البند، فلا يدخل اسمَه ولا ملفَّ ترتيب القائمة المحفوظ.

5.12.7: النقر على السهم يفتح **نافذةً على يسار القائمة** بشاشاته
(`nav_flyout`) — لا تحته في القائمة. والقائمة لا تنفتح أسفل بنودها بعد
اليوم (ولا وحدها حين تُفتح شاشةٌ داخل مجموعة)، والمجموعة التي فيها
الشاشة المفتوحة تُظلَّل فيُعرف أين هي.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import theme

BADGE = 24        # قطر الدائرة
GAP = 10          # بُعدها عن حافة البند
RESERVE = BADGE + GAP + 6


def used_width(icon, kids):
    """ما يأخذه البند من عرضه لغير الاسم: الحشو والهامش والأيقونة والسهم."""
    return 24 + 16 + (icon + 8 if icon else 0) + (RESERVE if kids else 0)


def item_font(tree, item):
    """الخط الذي يُرسم به البند: خطّه الخاص فوق خط القائمة."""
    f = item.data(0, QtCore.Qt.FontRole)
    return QtGui.QFont(f).resolve(tree.font()) if f is not None else tree.font()


def _has_children(index):
    try:
        return bool(index.model().hasChildren(index))
    except Exception:
        return False


class NavArrowDelegate(QtWidgets.QStyledItemDelegate):
    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if not _has_children(index) or not option.text:
            return
        # مكانٌ محجوز للسهم: يُختصر الاسم الطويل قبل أن يبلغه
        icon_w = 0 if option.icon.isNull() else option.decorationSize.width()
        avail = option.rect.width() - used_width(icon_w, True)
        if avail > 20:
            option.text = option.fontMetrics.elidedText(
                option.text, QtCore.Qt.ElideRight, avail)

    def paint(self, painter, option, index):
        if _has_children(index) and _holds_current(self._view, index):
            # المجموعة التي فيها الشاشة المفتوحة: تظليلٌ ذهبيٌّ خفيف وخطٌّ
            # على طرفها — فالشاشة داخل النافذة الجانبية لا تضيع
            tk = theme.palette(theme.current_theme())
            painter.save()
            painter.fillRect(option.rect, QtGui.QColor(tk.get("goldSoft",
                                                               "#F3E9CE")))
            edge = QtCore.QRect(option.rect)
            rtl = option.direction == QtCore.Qt.RightToLeft
            edge = (QtCore.QRect(edge.right() - 3, edge.top() + 4, 4,
                                 edge.height() - 8) if rtl else
                    QtCore.QRect(edge.left(), edge.top() + 4, 4,
                                 edge.height() - 8))
            painter.fillRect(edge, QtGui.QColor(tk.get("gold", "#9A7B22")))
            painter.restore()
        super().paint(painter, option, index)
        if not _has_children(index):
            return
        try:
            expanded = self._view.isExpanded(index)
        except Exception:
            expanded = False
        tk = theme.palette(theme.current_theme())
        gold = QtGui.QColor(tk.get("gold", "#9A7B22"))
        rtl = option.direction == QtCore.Qt.RightToLeft
        r = option.rect
        # طرف نهاية القراءة: اليسار في العربية
        cx = (r.left() + 8 + GAP + BADGE / 2) if rtl else (r.right() - 8 - GAP - BADGE / 2)
        cy = r.center().y() + 0.5
        painter.save()
        painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
        # الدائرة: ممتلئةٌ بالذهب حين تُفتح، وإطارٌ ذهبي حين تُطوى
        fill = QtGui.QColor(gold)
        fill.setAlpha(255 if expanded else 38)
        painter.setPen(QtGui.QPen(gold, 1.6))
        painter.setBrush(fill)
        painter.drawEllipse(QtCore.QPointF(cx, cy), BADGE / 2, BADGE / 2)
        # السهم
        ink = QtGui.QColor("#FFFFFF") if expanded else gold
        if expanded and theme.is_dark():
            ink = QtGui.QColor("#1B1609")
        pen = QtGui.QPen(ink, 2.6, QtCore.Qt.SolidLine, QtCore.Qt.RoundCap,
                         QtCore.Qt.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(QtCore.Qt.NoBrush)
        s = 4.6
        path = QtGui.QPainterPath()
        if expanded:                          # ▾
            path.moveTo(cx - s, cy - s / 2)
            path.lineTo(cx, cy + s / 2 + 0.5)
            path.lineTo(cx + s, cy - s / 2)
        else:
            d = -1 if rtl else 1              # ◂ بالعربية · ▸ بالإنجليزية
            path.moveTo(cx - d * s / 2, cy - s)
            path.lineTo(cx + d * (s / 2 + 0.5), cy)
            path.lineTo(cx - d * s / 2, cy + s)
        painter.drawPath(path)
        painter.restore()

    def sizeHint(self, option, index):
        sz = super().sizeHint(option, index)
        if _has_children(index):
            sz.setHeight(max(sz.height(), BADGE + 14))
        return sz


def _holds_current(view, index):
    """هل الشاشة الحالية في القائمة داخل هذا البند (في أي عمق)؟"""
    try:
        cur = view.currentIndex()
        p = cur.parent()
        while p.isValid():
            if p == index:
                return True
            p = p.parent()
    except Exception:
        pass
    return False


def arrow_rect(view, index):
    """مكان السهم في البند (للنقر) — أوسع قليلاً من الدائرة نفسها."""
    r = view.visualRect(index)
    rtl = view.layoutDirection() == QtCore.Qt.RightToLeft
    pad = 6
    left = (r.left() + 8 + GAP - pad) if rtl \
        else (r.right() - 8 - GAP - BADGE - pad)
    return QtCore.QRect(int(left), r.top(), BADGE + 2 * pad, r.height())


class _ArrowClicks(QtCore.QObject):
    """النقر على السهم يفتح نافذة شاشاته على يسار القائمة — ولا يفتح الشاشة
    نفسها. (النقر على اسم الشاشة يفتحها كالعادة.)"""

    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QtCore.QEvent.MouseButtonPress,
                     QtCore.QEvent.MouseButtonRelease,
                     QtCore.QEvent.MouseButtonDblClick):
            return False
        try:
            if ev.button() != QtCore.Qt.LeftButton:
                return False
            v = self._view
            idx = v.indexAt(ev.pos())
            if not idx.isValid() or not _has_children(idx):
                return False
            if not arrow_rect(v, idx).contains(ev.pos()):
                return False
            if t == QtCore.QEvent.MouseButtonPress:
                from ui.widgets import nav_flyout
                nav_flyout.open_for(v, v.itemFromIndex(idx))
            return True
        except Exception:
            return False


def collapse_all(tree):
    """يطوي كل بنود القائمة — شاشاتها في النافذة الجانبية لا تحتها."""
    def walk(it):
        for i in range(it.childCount()):
            ch = it.child(i)
            if ch.childCount():
                ch.setExpanded(False)
                walk(ch)
    try:
        walk(tree.invisibleRootItem())
    except Exception:
        pass


def install(tree):
    """يركّب السهم على الشجرة ويُخفي سهمها الافتراضي الصغير، ويعيد
    الرسم فور الفتح أو الطيّ، ويجعل السهم نفسه زرّاً يفتح النافذة
    الجانبية. والبنود لا تنفتح في القائمة نفسها (5.12.7): لا بنقرٍ مزدوج
    ولا بلوحة المفاتيح ولا وحدها حين تُحدَّد شاشةٌ داخل مجموعة."""
    tree.setItemDelegate(NavArrowDelegate(tree))
    tree.setRootIsDecorated(False)
    tree.setItemsExpandable(False)
    tree.setExpandsOnDoubleClick(False)
    tree.itemExpanded.connect(lambda it: it.setExpanded(False))
    # المجموعة المظلَّلة تتبع الشاشة الحالية أينما تغيّرت
    tree.currentItemChanged.connect(lambda *_: tree.viewport().update())
    upd = lambda *_: tree.viewport().update()
    tree.itemExpanded.connect(upd)
    tree.itemCollapsed.connect(upd)
    f = _ArrowClicks(tree)
    tree.viewport().installEventFilter(f)
    tree._nav_arrow_clicks = f
    return tree
