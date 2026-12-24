# -*- coding: utf-8 -*-
"""اللمس بالإصبع في كل الشاشات (5.12.97) — للأجهزة اللوحية وشاشات اللمس.

البرنامج بُني للفأرة: السحب بالإصبع على جدولٍ كان يحدّد الصفوف ولا يمرّره،
ولا سبيل إلى قوائم النقر الأيمن. هنا في مكانٍ واحد لكل الشاشات والنوافذ:

* **سحب الإصبع يمرّر** الجدول أو القائمة أو الشاشة — ويكمل بعد رفعه. وإن
  لم يكن في الجدول ما يُمرَّر في ذلك الاتجاه مرّر الشاشة التي هو فيها.
* **نقرة** = نقرة فأرة، ونقرتان = نقرٌ مزدوج.
* **ضغطةٌ مطوّلة** = النقر الأيمن: تفتح القائمة نفسها.
* **لمس خانة كتابة** يُظهر لوحة مفاتيح ويندوز (إن لم تكن للجهاز لوحة)
  ويرفع الخانة فوقها.

لا يُركَّب شيء على جهازٍ بلا شاشة لمس، والفأرة لا يتغيّر فيها شيء.
"""
import time

from PyQt5 import QtCore, QtGui, QtWidgets, sip

EV = QtCore.QEvent
MOVE = 14                       # ما دونه اهتزاز إصبعٍ لا سحب
HOLD_MS = 550                   # الضغطة المطوّلة
DOUBLE_MS = 420
FRAME_MS = 16
FRICTION = 0.955                # تباطؤ التمرير بعد رفع الإصبع كل إطار
PREF = "touch_keyboard"         # auto · always · never

# ويندوز يُلحق باللمسة نقرةَ فأرةٍ من عنده ولو عالجناها نحن (وبالمطوّلة
# نقرةً يمنى) — وتصل بعد رفع الإصبع بلحظة: فكل نقرةٍ كانت تُحسب مرتين
ECHO_S = 1.0
_MOUSE = (EV.MouseButtonPress, EV.MouseButtonRelease,
          EV.MouseButtonDblClick, EV.MouseMove)

_RAW = (QtWidgets.QAbstractSlider, QtWidgets.QSplitterHandle)
_active = None


def _is_raw(w):
    """عناصر السحب فيها عملٌ بذاته: شريط تمرير · منزلق · فاصل · رأس جدول ·
    صفحة ويب (تمرّر نفسها) · وما وُسم `touchRaw`."""
    n = 0
    while w is not None and n < 6:
        if isinstance(w, _RAW) or w.property("touchRaw"):
            return True
        if isinstance(w, QtWidgets.QHeaderView):
            return True
        if w.inherits("QWebEngineView") or \
                "WebEngine" in w.metaObject().className():
            return True
        if w.isWindow():
            break
        w = w.parentWidget()
        n += 1
    return False


def _areas(w):
    """مناطق التمرير من تحت الإصبع إلى الأعلى."""
    out = []
    while w is not None:
        if isinstance(w, QtWidgets.QAbstractScrollArea):
            out.append(w)
        if w.isWindow():
            break
        w = w.parentWidget()
    return out


def _bar(area, vertical):
    return (area.verticalScrollBar() if vertical
            else area.horizontalScrollBar())


def _can(area, vertical):
    b = _bar(area, vertical)
    return b is not None and b.maximum() > b.minimum()


def _by_pixel(area):
    """جداول تتحرك صفّاً صفّاً تُجعل بالبكسل — فيتبع التمرير الإصبع."""
    if not isinstance(area, QtWidgets.QAbstractItemView):
        return
    px = QtWidgets.QAbstractItemView.ScrollPerPixel
    if area.verticalScrollMode() != px:
        top = area.indexAt(QtCore.QPoint(2, 2))
        area.setVerticalScrollMode(px)
        if top.isValid():
            area.scrollTo(top, QtWidgets.QAbstractItemView.PositionAtTop)
    if area.horizontalScrollMode() != px:
        area.setHorizontalScrollMode(px)


class _Pan(QtCore.QObject):
    """تمرير منطقةٍ في اتجاه — مع الإصبع ثم وحدها بعد رفعه."""

    def __init__(self, area, vertical, parent):
        super().__init__(parent)
        self.area, self.vertical = area, vertical
        self.unit = 1.0
        if vertical and isinstance(area, QtWidgets.QPlainTextEdit):
            self.unit = max(8.0, area.fontMetrics().lineSpacing())
        # الشريط الأفقي في واجهةٍ من اليمين: قيمته تكبر نحو اليسار
        self.sign = 1.0 if (not vertical and area.isRightToLeft()) else -1.0
        self.pos = float(_bar(area, vertical).value())
        self.trail = []

    def move(self, delta):
        now = time.monotonic()
        self.trail.append((now, delta))
        self.trail = [t for t in self.trail if now - t[0] < 0.1]
        self.step(delta)

    def step(self, delta):
        b = _bar(self.area, self.vertical)
        want = self.pos + self.sign * delta / self.unit
        self.pos = min(float(b.maximum()), max(float(b.minimum()), want))
        b.setValue(int(round(self.pos)))
        return self.pos == want          # False: بلغ الطرف

    def speed(self):
        """بكسل لكل إطار في لحظة رفع الإصبع."""
        now = time.monotonic()
        tr = [t for t in self.trail if now - t[0] < 0.1]
        if len(tr) < 2:
            return 0.0
        dt = max(0.016, now - tr[0][0])
        return sum(d for _t, d in tr) / dt * (FRAME_MS / 1000.0)


class TouchHelper(QtCore.QObject):
    """يراقب نوافذ البرنامج (لا كل عنصرٍ فيها) — فلا كلفة على ما عداها."""

    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self._seen = set()
        self._mode = ""                # "" · press · pan · pass · done
        self._ours = False             # نحن من ينقر (لا Qt) في هذه اللمسة
        self._mine = False             # صداها من ويندوز يُهمل
        self._down = False
        self._lifted = 0.0
        self._sending = 0
        self._win = None
        self._start = QtCore.QPointF()
        self._last = QtCore.QPointF()
        self._target = None
        self._pans = []
        self._speeds = []
        self._tap = (0.0, QtCore.QPointF(), None)
        self._hold = QtCore.QTimer(self)
        self._hold.setSingleShot(True)
        self._hold.setInterval(HOLD_MS)
        self._hold.timeout.connect(self._long_press)
        self._fling = QtCore.QTimer(self)
        self._fling.setInterval(FRAME_MS)
        self._fling.timeout.connect(self._glide)
        self.keyboard = KeyboardLift(self)
        app.focusWindowChanged.connect(lambda *_: self.watch())
        self.watch()

    # ── النوافذ ──
    def watch(self):
        """كل نافذةٍ مفتوحة (رئيسية · حوار · قائمة منسدلة) تُراقَب مرة."""
        for win in self.app.topLevelWindows():
            # عنوان النافذة نفسها لا غلاف بايثون (يُعاد استعمال عنوانه)
            key = sip.unwrapinstance(win)
            if key in self._seen:
                continue
            self._seen.add(key)
            win.installEventFilter(self)
            win.destroyed.connect(
                lambda *_a, k=key: self._seen.discard(k))

    def _widget_at(self, win, pos):
        for w in self.app.topLevelWidgets():
            if w.windowHandle() is win:
                p = pos.toPoint()
                return w.childAt(p) or w
        return None

    # ── الأحداث ──
    def eventFilter(self, win, ev):
        t = ev.type()
        if t in _MOUSE and not self._sending and ev.source() == \
                QtCore.Qt.MouseEventSynthesizedBySystem:
            return self._echo()
        if t == EV.TouchBegin:
            self._down, self._mine = True, False
            r = self._begin(win, ev)
            self._mine = self._ours
            return r
        if t in (EV.TouchEnd, EV.TouchCancel):
            self._down, self._lifted = False, time.monotonic()
        if t == EV.TouchUpdate:
            return self._update(ev)
        if t == EV.TouchEnd:
            return self._end(ev)
        if t == EV.TouchCancel:
            self._reset()
            return False
        if t == EV.MouseButtonRelease and not self._sending and \
                self._mode == "done" and \
                ev.source() != QtCore.Qt.MouseEventNotSynthesized:
            self._mode = ""            # رفعُ الإصبع بعد القائمة المطوّلة
            return True
        return False

    def _echo(self):
        """نقرةٌ من ويندوز سببها لمسةٌ عالجناها — تُهمل. والقلم والفأرة
        واللمسة المتروكة لغيرنا («pass») لا يُمسّ شيءٌ منها."""
        return self._mine and (
            self._down or time.monotonic() - self._lifted < ECHO_S)

    def _begin(self, win, ev):
        was_gliding = self._fling.isActive()
        self._ours = False
        self._reset()
        pts = ev.touchPoints()
        if len(pts) != 1 or QtWidgets.QApplication.activePopupWidget() \
                is not None and win is not self._popup_window():
            return False
        self._win = win
        self._start = self._last = pts[0].pos()
        w = self._target = self._widget_at(win, self._start)
        self._hold.start()
        if w is None or _is_raw(w) or \
                not any(_can(a, v) for a in _areas(w) for v in (True, False)):
            self._mode = "pass"        # Qt يحوّلها نقرةَ فأرةٍ كالمعتاد
            self._ours = False
            return False
        for a in _areas(w):
            _by_pixel(a)
        self._mode = "press"
        self._ours = True
        if was_gliding:                # لمسةٌ توقف التمرير ولا تنقر
            self._mode = "stop"
            self._hold.stop()
        ev.accept()
        return True

    def _popup_window(self):
        p = QtWidgets.QApplication.activePopupWidget()
        return p.window().windowHandle() if p is not None else None

    def _update(self, ev):
        if not self._mode:
            return False
        pts = ev.touchPoints()
        if not pts:
            return False
        p = pts[0].pos()
        d = p - self._start
        far = abs(d.x()) > MOVE or abs(d.y()) > MOVE
        if far:
            self._hold.stop()
        if self._mode in ("pass", "done"):
            return self._mode == "done" and self._ours
        if self._mode in ("press", "stop") and far:
            self._pans = self._choose(d)
            self._mode = "pan"
            self._last = self._start
        if self._mode == "pan":
            step = p - self._last
            for pan in self._pans:
                pan.move(step.y() if pan.vertical else step.x())
        self._last = p
        ev.accept()
        return True

    def _choose(self, d):
        """أقرب منطقةٍ تتحرك في اتجاه السحب — لكل اتجاهٍ منطقته."""
        out = []
        areas = _areas(self._target)
        main_v = abs(d.y()) >= abs(d.x())
        for vertical in ((True, False) if main_v else (False, True)):
            strength = abs(d.y() if vertical else d.x())
            other = abs(d.x() if vertical else d.y())
            if out and strength < other * 0.5:
                continue               # سحبٌ مستقيم لا يميل
            for a in areas:
                if _can(a, vertical):
                    out.append(_Pan(a, vertical, self))
                    break
        return out

    def _end(self, ev):
        mode, self._mode = self._mode, ""
        self._hold.stop()
        if mode == "pan":
            self._speeds = [[p, p.speed()] for p in self._pans]
            self._speeds = [s for s in self._speeds if abs(s[1]) > 1.0]
            if self._speeds:
                self._fling.start()
            ev.accept()
            return True
        if mode == "press":
            pos, win = self._start, self._win
            QtCore.QTimer.singleShot(0, lambda: self._click(win, pos))
            ev.accept()
            return True
        if mode == "stop":
            ev.accept()
            return True
        if mode == "done":
            if self._ours:             # لم يرَ Qt هذه اللمسة أصلاً
                ev.accept()
                return True
            self._mode = "done"        # حتى يُبتلع رفع الفأرة المصطنع
            QtCore.QTimer.singleShot(80, self._undone)
            return False
        if mode == "pass":
            QtCore.QTimer.singleShot(60, self._after_tap)
        return False

    def _undone(self):
        if self._mode == "done":
            self._mode = ""

    def _reset(self):
        self._hold.stop()
        self._fling.stop()
        self._mode = ""
        self._speeds = []
        for p in self._pans:
            p.deleteLater()
        self._pans = []

    def _glide(self):
        alive = []
        for s in self._speeds:
            try:
                if s[0].step(s[1]):
                    s[1] *= FRICTION
                    if abs(s[1]) > 0.6:
                        alive.append(s)
            except RuntimeError:       # أُغلقت الشاشة وهي تتحرك
                pass
        self._speeds = alive
        if not alive:
            self._fling.stop()

    # ── النقر ──
    def _send(self, win, kind, pos, button, buttons):
        g = win.mapToGlobal(pos.toPoint())
        e = QtGui.QMouseEvent(kind, pos, pos, QtCore.QPointF(g), button,
                              buttons, QtCore.Qt.NoModifier,
                              QtCore.Qt.MouseEventSynthesizedByApplication)
        self._sending += 1
        try:
            QtWidgets.QApplication.sendEvent(win, e)
        finally:
            self._sending -= 1

    def _click(self, win, pos):
        """نقرةٌ من طريق النافذة نفسه الذي تسلكه الفأرة (تركيزٌ وقوائم)."""
        L, N = QtCore.Qt.LeftButton, QtCore.Qt.NoButton
        try:
            now = time.monotonic()
            t0, p0, w0 = self._tap
            d = pos - p0
            dbl = (w0 is win and now - t0 < DOUBLE_MS / 1000.0
                   and abs(d.x()) < 28 and abs(d.y()) < 28)
            self._tap = (0.0 if dbl else now, pos, win)
            self._send(win, EV.MouseMove, pos, N, N)
            self._send(win, EV.MouseButtonDblClick if dbl
                       else EV.MouseButtonPress, pos, L, L)
            self._send(win, EV.MouseButtonRelease, pos, L, N)
        except RuntimeError:
            return
        self._after_tap()

    def _after_tap(self):
        """قد تكون النقرة فتحت نافذةً أو قائمة — وقد تكون في خانة كتابة."""
        self.watch()
        QtCore.QTimer.singleShot(250, self.watch)
        self.keyboard.tapped()

    def _long_press(self):
        """الضغطة المطوّلة: نقرٌ أيمن في المكان نفسه."""
        win, pos, mode = self._win, self._start, self._mode
        if win is None or mode not in ("press", "pass"):
            return
        self._mode = "done"
        self._mine = True              # ويندوز يلحقها بنقرةٍ يمنى من عنده
        L, R, N = (QtCore.Qt.LeftButton, QtCore.Qt.RightButton,
                   QtCore.Qt.NoButton)
        try:
            if mode == "pass":         # ضغطةٌ أُرسلت — تُلغى بعيداً عن الزر
                far = QtCore.QPointF(-9999, -9999)
                self._send(win, EV.MouseMove, far, N, L)
                self._send(win, EV.MouseButtonRelease, far, L, N)
            self._send(win, EV.MouseButtonPress, pos, R, R)
            self._send(win, EV.MouseButtonRelease, pos, R, N)
            # وقائمة النقر الأيمن يطلقها Qt نفسه من هذا الزر كالفأرة
        except RuntimeError:
            pass
        self.watch()


# ══════════════════════════════════════════════════════════════════
#  لوحة المفاتيح
# ══════════════════════════════════════════════════════════════════

def _editable(w):
    """خانةٌ يُكتب فيها الآن — أو None."""
    if w is None or not w.isEnabled():
        return None
    if isinstance(w, QtWidgets.QComboBox):
        w = w.lineEdit() if w.isEditable() else None
    elif isinstance(w, QtWidgets.QAbstractSpinBox):
        return None if w.isReadOnly() else w
    if isinstance(w, (QtWidgets.QLineEdit, QtWidgets.QTextEdit,
                      QtWidgets.QPlainTextEdit)):
        return None if w.isReadOnly() else w
    return None


class KeyboardLift(QtCore.QObject):
    """تظهر عند لمس الخانة، وتُرفع الخانة فوقها، ويعود كل شيءٍ حين تختفي."""

    def __init__(self, parent):
        super().__init__(parent)
        self._moved = None             # (النافذة، مكانها أو هامشها)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._follow)
        self._idle = 0

    @staticmethod
    def pref():
        try:
            from ui.widgets.common import load_pref
            v = str(load_pref(PREF, "auto") or "auto").strip()
            return v if v in ("auto", "always", "never") else "auto"
        except Exception:
            return "auto"

    def tapped(self):
        if _editable(QtWidgets.QApplication.focusWidget()) is None:
            return
        QtCore.QTimer.singleShot(350, self._show)

    def _show(self):
        w = _editable(QtWidgets.QApplication.focusWidget())
        if w is None:
            return
        try:
            from services import osk
            if osk.area() is None and osk.wanted(self.pref()):
                QtWidgets.QApplication.inputMethod().show()
                osk.show()
        except Exception:
            pass
        self._idle = 0
        self._timer.start()

    def _rect(self):
        """ما تغطيه اللوحة بمقاس البرنامج (لا بكسل الشاشة)."""
        from services import osk
        a = osk.area()
        if a is None:
            return None
        s = QtWidgets.QApplication.primaryScreen()
        k = s.devicePixelRatio() or 1.0
        return QtCore.QRectF(a[0] / k, a[1] / k, (a[2] - a[0]) / k,
                             (a[3] - a[1]) / k).toRect()

    def _follow(self):
        r = self._rect()
        if r is None:
            self._idle += 1
            if self._moved is not None:
                self.restore()
            if self._idle > 8:
                self._timer.stop()
            return
        self._idle = 0
        w = _editable(QtWidgets.QApplication.focusWidget())
        if w is not None:
            self.lift(w, r)

    def lift(self, w, kb):
        """يرفع الخانة فوق اللوحة: النافذة الرئيسية تضيق، والحوار يُزاح."""
        win = w.window()
        if self._moved is not None and self._moved[0] is not win:
            self.restore()
        bottom = w.mapToGlobal(QtCore.QPoint(0, w.height())).y() + 12
        if isinstance(win, QtWidgets.QMainWindow):
            c = win.centralWidget()
            edge = win.mapToGlobal(QtCore.QPoint(0, win.height())).y()
            over = max(0, edge - kb.top())
            lay = c.layout()
            m = lay.contentsMargins()
            if self._moved is None:
                self._moved = (win, m)
            if m.bottom() != over:
                lay.setContentsMargins(m.left(), m.top(), m.right(), over)
                lay.activate()
            for a in _areas(w.parentWidget()):
                if isinstance(a, QtWidgets.QScrollArea):
                    a.ensureWidgetVisible(w, 20, 24)
            return
        if bottom <= kb.top():
            return
        if self._moved is None:
            self._moved = (win, win.pos())
        win.move(win.x(), win.y() - (bottom - kb.top()))

    def restore(self):
        if self._moved is None:
            return
        win, was = self._moved
        self._moved = None
        try:
            if isinstance(win, QtWidgets.QMainWindow):
                win.centralWidget().layout().setContentsMargins(was)
            else:
                win.move(was)
        except RuntimeError:
            pass


# ══════════════════════════════════════════════════════════════════

def install(app):
    """يُركَّب إن كان للجهاز شاشة لمس — وإلا لا شيء."""
    global _active
    if _active is not None:
        return _active
    try:
        from services import device
        if not device.has_touch():
            return None
        _active = TouchHelper(app)
    except Exception:
        _active = None
    return _active


def active():
    return _active is not None
