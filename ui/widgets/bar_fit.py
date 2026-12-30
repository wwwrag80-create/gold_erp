# -*- coding: utf-8 -*-
"""شريطا النافذة على كل عرض (5.12.97).

الشريط العلوي (العنوان والبحث والعيار و«عرض» و«تحديث»…) كان يفرض على
النافذة عرضاً أدنى 959 — فتخرج عن شاشة لوحيٍّ يُمسك طولياً. وشريط الشاشة
(اسمها وأدواتها وأقسامها و«رجوع») كان يعصر أزراره حتى تصير «كش…حساب».

الآن: **ما دام العرض كافياً فلا شيء يتغيّر.** وحين يضيق:
* الشريط العلوي يختصر ما ليس زرّاً ثم يُخفيه (اسم المستخدم، ثم «العيار:»،
  ثم اسم النظام) ويضيّق البحث، ثم تبقى أيقونات الأزرار بلا كلام.
  5.12.116: وكل ما يظهر فيه يظهر **كاملاً** — لا كلامَ مقصوصاً بنقاط.
* شريط الشاشة يختصر «رجوع: …» إلى «رجوع»، فإن لم يكفِ نزلت أدوات الشاشة
  وأقسامها إلى سطرٍ ثانٍ تحته — كاملةً لا مقصوصة.
"""
from PyQt5 import QtCore, QtWidgets

_EV = QtCore.QEvent
_IGN = QtWidgets.QSizePolicy.Ignored
_FIX = QtWidgets.QSizePolicy.Fixed


def _hint(w):
    """العرض الذي يطلبه العنصر ليظهر كاملاً."""
    s = w.sizeHint().width()
    return min(max(s, w.minimumSizeHint().width(), w.minimumWidth()),
               w.maximumWidth())


class HeaderFit(QtCore.QObject):
    """الشريط العلوي: يضيق مع النافذة ولا يفرض عليها عرضاً."""

    def __init__(self, bar, quick, optional, buttons):
        """`optional` بترتيب الاختصار: عنصرٌ يُخفى، أو (ملصق، دالة النص
        الكامل، دالة النص المختصر) يُختصر."""
        super().__init__(bar)
        self.bar, self.quick = bar, quick
        self.optional = list(optional)
        self.buttons = list(buttons)
        self._full = {b: b.text() for b in self.buttons}
        self._quick_w = quick.width() if quick.width() > 60 else 200
        self._level = 0
        self._busy = False
        self._seen = None
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._maybe)
        bar.setSizePolicy(_IGN, _FIX)
        bar.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() == _EV.Resize:
            self.fit()
        elif ev.type() == _EV.LayoutRequest and not self._busy:
            self._timer.start(0)         # تغيّر نصٌّ فيه (تحديثٌ متاح، الاسم)
        return False

    def _state(self):
        """ما يُبنى عليه الاختصار: العرض ونصوص الشريط الكاملة."""
        return (self.bar.width(), self._level, tuple(
            o[1]() for o in self.optional if isinstance(o, tuple)), tuple(
            b.text() for b in self.buttons))

    def _maybe(self):
        try:
            if self._state() != self._seen:
                self.fit()
        except RuntimeError:
            pass

    def _set(self, level):
        n = len(self.optional)
        for i, w in enumerate(self.optional):
            if isinstance(w, tuple):
                w[0].setText(w[1 if i >= level else 2]())
            else:
                w.setVisible(i >= level)
        self.quick.setFixedWidth(self._quick_w if level < n else 130)
        icons = level > n
        for b in self.buttons:
            full = self._full[b]
            b.setText(full.split(" ")[0] if icons else full)
        self._level = level

    def _level_heights(self):
        """أزرار الشريط كلها بارتفاعٍ واحد (كان بعضها أعلى من بعض)."""
        bs = [b for b in self.bar.findChildren(QtWidgets.QAbstractButton)
              if b.parent() is self.bar]
        h = max((b.sizeHint().height() for b in bs), default=0)
        for b in bs:
            if h and (b.minimumHeight(), b.maximumHeight()) != (h, h):
                b.setFixedHeight(h)

    def _need(self):
        lay = self.bar.layout()
        lay.invalidate()
        return lay.minimumSize().width()

    def fit(self):
        """أقلّ اختصارٍ يكفي — والعرض الواسع يُبقي كل شيءٍ كما هو."""
        if self._busy or self.bar.width() <= 0:
            return
        self._busy = True
        try:
            # نصّ زرٍّ تغيّر من خارجنا («⬆ تحديث 5.13») يصير هو الأصل
            icons = self._level > len(self.optional)
            for b in self.buttons:
                if not icons or b.text() != self._full[b].split(" ")[0]:
                    self._full[b] = b.text()
            self._level_heights()
            top = len(self.optional) + 1
            for level in range(0, top + 1):
                self._set(level)
                if self._need() <= self.bar.width() or level == top:
                    break
            self._seen = self._state()
        except RuntimeError:
            pass
        finally:
            self._busy = False


class SubbarFit(QtCore.QObject):
    """شريط الشاشة: سطرٌ واحد ما اتّسع، وسطران حين يضيق."""

    def __init__(self, bar, row, second, movable, back, plaque=None):
        """`movable`: [(عنصر، بعد أي عنصر يعود إلى السطر الأول)]

        `plaque`: لوحة اسم الشاشة — مجسّمها يختفي قبل أن يُشقّ الشريط سطرين."""
        super().__init__(bar)
        self.plaque = plaque
        self.bar, self.row, self.second = bar, row, second
        self.movable = list(movable)
        self.back = back
        self._two = False
        self._busy = False
        second.setVisible(False)
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.fit)
        bar.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if ev.type() in (_EV.Resize, _EV.LayoutRequest) and not self._busy:
            self._timer.start(0)
        return False

    def _natural(self):
        """عرض السطر كاملاً بكل ما يظهر فيه الآن (ولو كان في سطرين)."""
        lay, total, n = self.row, 0, 0
        extra = []
        if self._two:
            extra = [w for w, _a in self.movable]
        for i in range(lay.count()):
            it = lay.itemAt(i)
            w = it.widget()
            if w is not None:
                if w.isHidden():
                    continue
                total += _hint(w)
            elif it.layout() is not None:
                if it.isEmpty():
                    continue
                total += it.layout().sizeHint().width()
            else:
                total += it.minimumSize().width()
                continue
            n += 1
        for w in extra:
            if not w.isHidden():
                total += _hint(w)
                n += 1
        m = lay.contentsMargins()
        return (total + max(0, n - 1) * lay.spacing()
                + m.left() + m.right())

    def _split(self, two):
        if two == self._two:
            return
        lay2 = self.second.layout()
        for w, after in self.movable:
            hidden = w.isHidden()
            if two:
                self.row.removeWidget(w)
                lay2.insertWidget(lay2.count() - 1, w)
            else:
                lay2.removeWidget(w)
                self.row.insertWidget(self.row.indexOf(after) + 1
                                      if isinstance(after, QtWidgets.QWidget)
                                      else after(), w)
            w.setHidden(hidden)
        self._two = two

    def fit(self):
        if self._busy or self.bar.width() <= 0 or not self.bar.isVisible():
            return
        self._busy = True
        try:
            # 5.12.146: يُحسب ما يلزم أولاً ثم يُغيَّر **ما اختلف وحده**. كان
            # النص يُعاد كاملاً ثم يُختصر في كل مرة، وكل تغييرٍ يطلب حساباً
            # جديداً — فيدور بلا توقّف ما دام «رجوع» مختصراً
            back, now = self.back, self.back.text()
            full = back.property("fullText") or now
            text, avail, need = full, self.bar.width(), self._natural()
            adv = back.fontMetrics().horizontalAdvance
            if not back.isHidden():
                need += adv(full) - adv(now)
                if need > avail and ":" in full:
                    text = full.split(":")[0].rstrip()
                    need += adv(text) - adv(full)
            plaque = self.plaque
            if plaque is not None and not plaque.isHidden():
                need += plaque.width_for(False) - _hint(plaque)
                over = need - avail
                if over > 0:
                    need = max(avail, need - plaque.spare())
                if need > avail:
                    # سطران: ما بقي في الأول قد يتّسع للمجسّم
                    over -= sum(_hint(w) + self.row.spacing()
                                for w, _a in self.movable
                                if not w.isHidden())
                plaque.give_way(over)
            if now != text:
                back.setText(text)
            two = need > avail
            self._split(two)
            self.second.setVisible(two and any(
                not w.isHidden() for w, _a in self.movable))
        except RuntimeError:
            pass
        finally:
            self._busy = False
