# -*- coding: utf-8 -*-
"""الشريط السفلي المرتّب (5.12.87) — كل بندٍ كاملٌ أو مختصر، لا مقصوص.

كان كل بندٍ (المستخدم · المصنع · الهيئة · الرابط · الفلاشة · المراجع · الوقت)
يأخذ نصّه كاملاً، فإذا ضاق العرض ضغطها ويندوز فوق بعضها وقُصّت من نصفها.

الآن لكل بندٍ صيغٌ من الأطول إلى الأقصر (`set_forms`)، والشريط يقيس عرضه:
يبدأ بالكاملة، ثم يُخفي الأقل أهمية ويختصر الباقي بالترتيب حتى يتّسع — بفاصلٍ
رفيع بين البنود، والوقت على الطرف. والتلميح يحمل النص كاملاً دائماً.
"""
from PyQt5 import QtCore, QtWidgets

PAD = 24                    # حشو البند يميناً ويساراً (كما في `ui.styles`)
SEP = 1


def set_forms(w, forms):
    """صيغ البند من الأطول إلى الأقصر — أو None ليختفي (لا حال يُعرض)."""
    w._forms = [str(f) for f in forms] if forms else []
    strip = getattr(w, "_strip", None)
    if strip is not None and strip.isVisible():
        strip.refit()
    elif w._forms and w.text() != w._forms[0]:
        w.setText(w._forms[0])           # يُرتَّب حين يظهر الشريط


class StatusStrip(QtWidgets.QWidget):
    """يُضاف وحده إلى شريط الحالة ويملؤه."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("statusStrip")
        self._lay = QtWidgets.QHBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        self._items = {}                 # الاسم: (العنصر، الفاصل بعده)
        self._order = []
        self._steps = []
        self._last = None
        # العرض من النافذة لا من النصوص: لا يدفع شريطٌ طويل النافذةَ لتتّسع
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                           QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(0)

    def add(self, name, w, end=False):
        """`end`: على الطرف الآخر من الشريط (الوقت · الاختصارات)."""
        line = QtWidgets.QFrame(self)
        line.setObjectName("statusSep")
        line.setFixedWidth(SEP)
        if end and not getattr(self, "_split", False):
            self._lay.addStretch(1)
            self._split = True
        w._strip = self
        if not hasattr(w, "_forms"):
            w._forms = [w.text()] if w.text() else []
        w.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                        QtWidgets.QSizePolicy.Preferred)
        if end:
            self._lay.addWidget(line)
            self._lay.addWidget(w)
        else:
            self._lay.addWidget(w)
            self._lay.addWidget(line)
        self._items[name] = (w, line)
        self._order.append(name)
        return w

    def set_steps(self, steps):
        """ترتيب التنازل عند الضيق: [(اسم البند, رقم الصيغة أو "hide")]."""
        self._steps = list(steps)
        self.refit()

    # ── القياس ──
    @staticmethod
    def _width(w, text):
        return w.fontMetrics().horizontalAdvance(text) + PAD + SEP

    def _plan(self, avail):
        """{الاسم: النص الذي يُعرض أو None} بما يتّسع له `avail`."""
        show, wid = {}, {}
        for n in self._order:
            w = self._items[n][0]
            forms = w._forms
            show[n] = forms[0] if forms else None
            wid[n] = self._width(w, forms[0]) if forms else 0
        for n, how in self._steps:
            if sum(wid.values()) <= avail:
                break
            if show.get(n) is None:
                continue
            w = self._items[n][0]
            if how == "hide":
                show[n], wid[n] = None, 0
                continue
            f = w._forms[min(how, len(w._forms) - 1)]
            show[n], wid[n] = f, self._width(w, f)
        over = sum(wid.values()) - avail
        for n in ("factory", "user"):    # آخر الحيل: الاسم الطويل بـ«…»
            if over <= 0 or not show.get(n):
                continue
            w = self._items[n][0]
            room = max(56, wid[n] - PAD - SEP - over)
            t = w.fontMetrics().elidedText(show[n], QtCore.Qt.ElideRight,
                                           int(room))
            new = self._width(w, t)
            over -= wid[n] - new
            show[n], wid[n] = t, new
        return show, wid

    def refit(self):
        if not self._order or self.width() <= 0:
            return
        show, wid = self._plan(self.width())
        key = (tuple(show.items()), tuple(wid.items()))
        if key == self._last:
            return
        self._last = key
        vis = [n for n in self._order if show[n] is not None]
        for n in self._order:
            w, line = self._items[n]
            t = show[n]
            if t is not None:
                if w.text() != t:
                    w.setText(t)
                w.setFixedWidth(wid[n] - SEP)
            elif w._forms and w.text() != w._forms[0]:
                w.setText(w._forms[0])   # المخفي لضيقٍ يبقى بنصّه الكامل
            w.setVisible(t is not None)
            line.setVisible(t is not None and len(vis) > 1)

    def showEvent(self, e):
        super().showEvent(e)
        self._last = None
        self.refit()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.refit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QtCore.QEvent.FontChange, QtCore.QEvent.StyleChange):
            self._last = None
            QtCore.QTimer.singleShot(0, self.refit)
