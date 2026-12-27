# -*- coding: utf-8 -*-
"""صفّ أدواتٍ ينزل ما لا يتّسع منه إلى سطرٍ ثانٍ (5.12.116).

**المشكلة**: صفٌّ أفقي فيه أزرار فترةٍ وبحثٌ وقائمتان يفرض على الشاشة كلها
أدنى عرضٍ = مجموع ما فيه (1374 في «المبيعات الضريبية»). فإن كانت الشاشة
أضيق — محمولٌ 1366، أو القائمة الجانبية مفتوحة — اتّسعت الواجهة خلف إطارها
ومالت لجهة: طرفها مقصوصٌ لا يُرى إلا بالسحب يميناً ويساراً.

**الحل**: `WrapRow` هو `QHBoxLayout` نفسه ما اتّسع العرض — لا يتغيّر مكان
شيءٍ ولا تمدّده. وحين يضيق يكمل في سطرٍ ثانٍ، والمتمدّد (البحث، الجهة) يملأ
ما بقي من سطره. والتسمية المنتهية بـ«:» لا تُفصل عن خانتها.

والفرق بينه وبين `FlowLayout`: ذاك يرصّ العناصر بعرضها الطبيعي دائماً، وهذا
يحفظ شكل الصفّ القائم على الشاشات الواسعة.
"""
from PyQt5 import QtCore, QtWidgets

MAX = 16777215


class WrapRow(QtWidgets.QHBoxLayout):
    VGAP = 6

    def __init__(self, parent=None):
        # الارتفاع الذي احتاجه آخر عرضٍ ضيّق — 0: سطرٌ واحد كالمعتاد
        self._tall = 0
        if parent is None:
            super().__init__()
        else:
            super().__init__(parent)

    # ── المقاسات ─────────────────────────────────────────────────
    def _margins_w(self):
        m = self.contentsMargins()
        return m.left() + m.right()

    def minimumSize(self):
        s = super().minimumSize()
        w = max((sum(self._w(i) for i in u) + self._gap() * (len(u) - 1)
                 for u in self._units()), default=0) + self._margins_w()
        return QtCore.QSize(min(s.width(), w), max(s.height(), self._tall))

    def sizeHint(self):
        s = super().sizeHint()
        return QtCore.QSize(s.width(), max(s.height(), self._tall))

    def maximumSize(self):
        s = super().maximumSize()
        return QtCore.QSize(MAX, self._tall) if self._tall else s

    # ── التوزيع ──────────────────────────────────────────────────
    def setGeometry(self, rect):
        if rect.width() >= super().minimumSize().width():
            super().setGeometry(rect)
            self._need(0)
            return
        QtWidgets.QLayout.setGeometry(self, rect)
        self._need(self._wrap(rect))

    def _need(self, tall):
        """تغيّر عدد الأسطر: يُطلب من الشاشة الارتفاع الجديد."""
        if tall == self._tall:
            return
        self._tall = tall
        QtCore.QTimer.singleShot(0, self._ask)

    def _ask(self):
        try:
            self.invalidate()
            self.update()
        except RuntimeError:            # أُغلقت الشاشة قبل أن يأتي الدور
            pass

    def _gap(self):
        return max(0, self.spacing())

    @staticmethod
    def _w(it):
        lo, hi = it.minimumSize().width(), it.maximumSize().width()
        return max(lo, min(it.sizeHint().width(), hi))

    def _units(self):
        """ما لا ينقسم: التسمية المنتهية بـ«:» مع الخانة التي تليها."""
        out, glue = [], False
        for i in range(self.count()):
            it = self.itemAt(i)
            if it is None or it.spacerItem() is not None or it.isEmpty():
                continue
            if glue:
                out[-1].append(it)
            else:
                out.append([it])
            w = it.widget()
            glue = isinstance(w, QtWidgets.QLabel) \
                and w.text().rstrip().endswith(":")
        return out

    def _grows(self, it):
        i = self.indexOf(it.widget() if it.widget() is not None
                         else it.layout())
        return (i >= 0 and self.stretch(i) > 0) or bool(
            it.expandingDirections() & QtCore.Qt.Horizontal)

    def _wrap(self, rect):
        m = self.contentsMargins()
        r = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        gap, lines, used = self._gap(), [], 0
        for u in self._units():
            w = sum(self._w(i) for i in u) + gap * (len(u) - 1)
            if lines and used + gap + w <= r.width():
                lines[-1].extend(u)
                used += gap + w
            else:
                lines.append(list(u))
                used = w
        host = self.parentWidget()
        rtl = (host.layoutDirection() if host is not None else
               QtWidgets.QApplication.layoutDirection()) \
            == QtCore.Qt.RightToLeft
        y = r.y()
        for ln in lines:
            ws = [min(self._w(i), r.width()) for i in ln]
            spare = r.width() - sum(ws) - gap * (len(ln) - 1)
            grow = [k for k, i in enumerate(ln) if self._grows(i)]
            if spare > 0 and grow:
                for n, k in enumerate(grow):
                    add = min(spare // (len(grow) - n),
                              ln[k].maximumSize().width() - ws[k])
                    ws[k] += max(0, add)
                    spare -= max(0, add)
            lh = max(max(i.sizeHint().height(), i.minimumSize().height())
                     for i in ln)
            x = r.x()
            for i, w in zip(ln, ws):
                h = min(lh, max(i.minimumSize().height(),
                                min(i.sizeHint().height(),
                                    i.maximumSize().height())))
                g = QtCore.QRect(x, y + (lh - h) // 2, w, h)
                if rtl:
                    g.moveLeft(r.x() + r.right() - g.right())
                i.setGeometry(g)
                x += w + gap
            y += lh + self.VGAP
        return max(0, y - self.VGAP - rect.y()) + m.bottom()
