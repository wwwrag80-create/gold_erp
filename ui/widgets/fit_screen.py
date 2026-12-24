# -*- coding: utf-8 -*-
"""كل نافذةٍ حوارية تتسع لها الشاشة (5.12.97).

في النظام أكثر من مئة نافذة، ولبعضها مقاسٌ أدنى (980×560 مثلاً) — وعلى
شاشة لوحيٍّ صغيرة أو يُمسك طولياً تخرج أزرار «حفظ» و«إلغاء» عن الشاشة فلا
تُبلغ. الحلّ في مكانٍ واحد لا في كل نافذة: قبل أن تظهر النافذة يُقاس ما
تطلبه؛ **فإن اتسعت لها الشاشة لا يُمسّ فيها شيء**، وإلا وُضع محتواها في
منطقة تمرير، وبقي صفُّ الأزرار الأخير ثابتاً تحته ظاهراً دائماً.
"""
from PyQt5 import QtCore, QtWidgets

MARGIN = 8                      # بين النافذة وحافة الشاشة
_done = {"on": False}


def _avail(dlg):
    app = QtWidgets.QApplication.instance()
    scr = None
    try:
        p = dlg.parentWidget()
        host = p.window() if p is not None else app.activeWindow()
        h = host.windowHandle() if host is not None else None
        scr = h.screen() if h is not None else None
    except Exception:
        scr = None
    return (scr or app.primaryScreen()).availableGeometry()


def _frame():
    """إطار النافذة (عنوانها وحوافها) — يُحسب من نمط ويندوز نفسه."""
    st = QtWidgets.QApplication.style()
    try:
        t = st.pixelMetric(QtWidgets.QStyle.PM_TitleBarHeight)
    except Exception:
        t = 30
    return 2 * MARGIN, 2 * MARGIN + max(24, min(48, int(t)))


def _is_buttons(item):
    """صفُّ أزرارٍ في آخر النافذة — يبقى ثابتاً تحت التمرير."""
    w = item.widget()
    if isinstance(w, QtWidgets.QDialogButtonBox):
        return True
    lay = item.layout()
    if not isinstance(lay, QtWidgets.QHBoxLayout):
        return False
    btn = 0
    for i in range(lay.count()):
        x = lay.itemAt(i).widget()
        if x is None:
            continue
        if isinstance(x, QtWidgets.QAbstractButton):
            btn += 1
        elif not isinstance(x, QtWidgets.QLabel):
            return False
    return btn > 0


def _wrap(dlg, w, h):
    """محتوى النافذة في منطقة تمرير بمقاس الشاشة."""
    lay = dlg.layout()
    if lay is None or dlg.property("screenFit"):
        return False
    tail = None
    if isinstance(lay, QtWidgets.QVBoxLayout) and lay.count() > 1 \
            and _is_buttons(lay.itemAt(lay.count() - 1)):
        tail = lay.takeAt(lay.count() - 1)
        x = tail.layout()
        if x is not None:
            x.setParent(None)
    m = lay.contentsMargins()
    inner = QtWidgets.QWidget()
    inner.setObjectName("screenFitBody")
    inner.setLayoutDirection(dlg.layoutDirection())
    inner.setLayout(lay)                 # ينتقل التخطيط بعناصره كلها
    area = QtWidgets.QScrollArea(dlg)
    area.setObjectName("screenFitArea")
    area.setFrameShape(QtWidgets.QFrame.NoFrame)
    area.setWidgetResizable(True)
    area.setWidget(inner)
    out = QtWidgets.QVBoxLayout(dlg)
    out.setContentsMargins(0, 0, 0, m.bottom() if tail is not None else 0)
    out.setSpacing(6)
    out.addWidget(area, 1)
    if tail is not None:
        box = QtWidgets.QWidget()
        bl = QtWidgets.QHBoxLayout(box)
        bl.setContentsMargins(m.left(), 0, m.right(), 0)
        if tail.widget() is not None:
            bl.addWidget(tail.widget())
        else:
            bl.addLayout(tail.layout())
        out.addWidget(box)
        inner.layout().setContentsMargins(m.left(), m.top(), m.right(), 6)
    dlg.setProperty("screenFit", True)
    return True


def fit(dlg):
    """يُنادى قبل إظهار النافذة — لا يغيّر نافذةً تتسع لها الشاشة."""
    try:
        if not isinstance(dlg, QtWidgets.QDialog) or \
                isinstance(dlg, (QtWidgets.QFileDialog,
                                 QtWidgets.QMessageBox)):
            return
        if dlg.isFullScreen() or dlg.isMaximized() or \
                (dlg.windowFlags() & QtCore.Qt.FramelessWindowHint
                 and dlg.parentWidget() is not None):
            return                       # بطاقات Fluent فوق النافذة نفسها
        g = _avail(dlg)
        fw, fh = _frame()
        max_w, max_h = g.width() - fw, g.height() - fh
        dlg.ensurePolished()
        lay = dlg.layout()
        need = dlg.minimumSizeHint() if lay is None else lay.minimumSize()
        need = need.expandedTo(dlg.minimumSize())
        if lay is not None and lay.hasHeightForWidth():
            need.setHeight(max(need.height(), lay.minimumHeightForWidth(
                min(max_w, max(need.width(), dlg.width())))))
        if need.width() <= max_w and need.height() <= max_h:
            # تتسع — وما زاد من حجمها المفضّل وحده يُردّ إلى الشاشة
            if dlg.testAttribute(QtCore.Qt.WA_Resized) and (
                    dlg.width() > max_w or dlg.height() > max_h):
                dlg.resize(min(dlg.width(), max_w), min(dlg.height(), max_h))
            return
        want = need
        if dlg.testAttribute(QtCore.Qt.WA_Resized):
            want = want.expandedTo(dlg.size())
        dlg.setMinimumSize(0, 0)
        dlg.setMaximumSize(QtWidgets.QWIDGETSIZE_MAX if hasattr(
            QtWidgets, "QWIDGETSIZE_MAX") else 16777215, 16777215)
        _wrap(dlg, max_w, max_h)
        # شريط التمرير الجانبي يأخذ عرضه من الهامش لا من المحتوى
        w = min(max_w, want.width() + (18 if want.height() > max_h else 0))
        h = min(max_h, want.height() + (18 if want.width() > max_w else 0))
        dlg.resize(w, h)
        dlg.move(g.x() + max(0, (g.width() - w - fw) // 2) + MARGIN,
                 g.y() + max(0, (g.height() - h - fh) // 2))
    except Exception:
        pass


def install():
    """يركّب القياس على كل نوافذ البرنامج مرةً واحدة — بلا مرشّح أحداث."""
    if _done["on"]:
        return
    _done["on"] = True
    D = QtWidgets.QDialog
    base = {"exec_": D.exec_, "exec": D.exec, "open": D.open,
            "show": QtWidgets.QWidget.show}

    def wrap(name):
        old = base[name]

        def run(self, *a, **k):
            fit(self)
            return old(self, *a, **k)
        run.__name__ = name
        return run

    for name in base:
        setattr(D, name, wrap(name))
