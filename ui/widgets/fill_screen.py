# -*- coding: utf-8 -*-
"""النافذة مالئةٌ للشاشة على أي جهاز — ويُتأكَّد من ذلك بعد الفتح (5.12.116).

طلب صاحب النظام: «افتح النافذة بوضع التكبير الكامل، وبعد ما تفتح تأكّد إنها
مالية الشاشة، وإذا طلعت أصغر كبّرها من جديد». لا مقاسَ مكتوبٌ هنا: المساحة
تُقرأ من الشاشة نفسها في كل مرة (أي دقةٍ وأي تكبيرٍ في ويندوز).

* يُتأكَّد أربع مرات في أول ثانيةٍ ونصف (والنظام ما زال يتّضح فوق البوابة) —
  بعدها النافذة لصاحبها: من صغّرها بنفسه تبقى كما أراد.
* وتغيّرت الشاشة والبرنامج مفتوح (شاشةٌ خارجية · دقةٌ أخرى): المكبَّرة وحدها
  تعود تملأ الشاشة الجديدة.
"""
from PyQt5 import QtCore, QtWidgets

CHECKS = (60, 300, 800, 1400)       # م.ث بعد الفتح


def area(win, whole=False):
    """مساحة شاشة هذه النافذة الآن (`whole`: مع شريط المهام)."""
    scr = win.screen() if hasattr(win, "screen") else None
    scr = scr or QtWidgets.QApplication.primaryScreen()
    return scr.geometry() if whole else scr.availableGeometry()


def fills(win, whole=False):
    a, f = area(win, whole), win.frameGeometry()
    return f.width() >= a.width() - 2 and f.height() >= a.height() - 2


def fix(win):
    """يكبّرها إن كانت أصغر من الشاشة — ويعيد: أكانت مالئةً قبل ذلك؟"""
    try:
        if not win.isVisible() or win.isMinimized() or fills(win):
            return True
        if win.isMaximized():        # تقول «مكبَّرة» ومقاسها أصغر: تُعاد
            win.showNormal()
        win.showMaximized()
        return False
    except Exception:
        return True


def force(win):
    """نظامٌ لا يستجيب للتكبير: المقاس نفسه بلا إطار."""
    try:
        if win.isVisible() and not win.isMinimized() and not fills(win):
            a, f, g = area(win), win.frameGeometry(), win.geometry()
            win.setGeometry(a.adjusted(
                g.left() - f.left(), g.top() - f.top(),
                g.right() - f.right(), g.bottom() - f.bottom()))
    except Exception:
        pass


class _Keeper(QtCore.QObject):
    """يعيش مع نافذته وينتهي بها."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self._t = QtCore.QTimer(self)
        self._t.setSingleShot(True)
        self._t.setInterval(300)
        self._t.timeout.connect(self._after_change)
        self._left, self._tried = [], False
        self._open = QtCore.QTimer(self)
        self._open.setSingleShot(True)
        self._open.timeout.connect(self._check)
        app = QtWidgets.QApplication.instance()
        for s in app.screens():
            self._watch(s)
        app.screenAdded.connect(self._watch)

    def _watch(self, scr):
        scr.availableGeometryChanged.connect(self._changed)
        scr.geometryChanged.connect(self._changed)

    def _changed(self, *_a):
        self._t.start()

    def _after_change(self):
        if self.win.isMaximized() and not fix(self.win):
            QtCore.QTimer.singleShot(200, self._force)

    def _force(self):
        force(self.win)

    def opened(self):
        self._left, self._tried = list(CHECKS), False
        self._t0 = QtCore.QElapsedTimer()
        self._t0.start()
        self._next()

    def _next(self):
        if self._left:
            self._open.start(max(1, self._left[0] - self._t0.elapsed()))

    def _check(self):
        """كُبّرت في المرة السابقة وبقيت أصغر ⇒ تُعطى المقاس نفسه."""
        self._left.pop(0)
        if self._tried:
            force(self.win)
            self._tried = False
        else:
            self._tried = not fix(self.win)
        self._next()


def keep(win):
    """يُنادى بعد `showMaximized()` — التأكد في أول ثانيةٍ ونصف."""
    try:
        k = win.__dict__.get("_fill_keeper")
        if k is None:
            k = win.__dict__["_fill_keeper"] = _Keeper(win)
        k.opened()
    except Exception:
        pass
