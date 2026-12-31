# -*- coding: utf-8 -*-
"""مسرح البوابة ثلاثي الأبعاد (5.3) — مشهدٌ حيّ يُصيَّر لحظةً بلحظة.

**ما الجديد عن المقطع المصوَّر** (`cinema_stage`): ذاك فيديو مسجَّل يتكرّر؛
هذا مشهدٌ ثلاثيّ الأبعاد حقيقي يرسمه كرت الشاشة الآن (WebGL عبر محرّك
Chromium المدمج في Qt — `QtWebEngine`):
  · سبائك ذهبٍ مجسّمة من Blender بختمها المحفور (شعار البرنامج · ASSAYER · FINE GOLD ·
    999.9 · 1 KILO) بمادّة ذهبٍ فيزيائية، على أرضٍ سوداء لامعة تعكسها.
  · إضاءة استوديو (صورة بيئة من Poly Haven + صناديق ضوء) وظلالٌ ناعمة،
    وغبارُ ذهبٍ في شعاعٍ مائل، وتوهّجٌ وحبيبٌ سينمائي.
  · الكاميرا تخرج من العتمة وتقترب ثم تدور ببطءٍ حول السبائك.
  · شعار البرنامج (الخاتم والماسة) مجسّماً في موضع شعار البوابة نفسه: يستدير إلى الأمام
    ثم تعبره لمعة كل بضع ثوانٍ.

**كلّه من القرص**: الصفحة وثلاثة ملفّاتٍ بجوارها (`assets/gate3d`) — لا
إنترنت ولا خوادم. تُبنى من `tools/gate3d` (انظر `build.mjs`).

**والبديل مضمون**: إن غاب محرّك الويب (ملفٌّ تنفيذي قديم)، أو رفض كرت الشاشة
WebGL، أو لم يجهز المشهد في وقته، أو توقّفت عملية العرض — يُطلق `failed`
فتستبدل البوابة به المقطعَ المصوَّر القديم في مكانه، والدخول لا ينتظر شيئاً.

خصائصه هي خصائص `CinemaStage` نفسها (`intro` · `exit` · `card_rect` …) فتعمل
البوابة معه كما هي، ويزيد عليها `set_logo_rect` و`ready` و`failed`.
"""
import os
import sys
from pathlib import Path

from PyQt5 import QtCore, QtGui, QtWidgets

# محرّك الويب يُستورد قبل إنشاء التطبيق (شرطٌ من Qt) — هذا الملف يُستورد
# من البوابة قبله. وبعده (اختبارٌ أنشأ التطبيق أولاً) يتعذّر: فلا 3D.
_web = None
_WEB_ERR = ""
# «صندوق العزل» في Chromium يُسقط عملية العرض فوراً (0xC0000005) حين يعمل من
# ملف ويندوز التنفيذي الواحد — ثبت ذلك بفحص ويندوز في GitHub (ومن بايثون
# مباشرةً يعمل). الصفحة هنا ملفٌّ محلّيٌّ واحد من البرنامج نفسه، ممنوعٌ من
# الشبكة ومن الانتقال إلى أي عنوان (انظر `_Page`) — فلا محتوى غريبَ يُعزل
# عنه. يُضبط قبل أن يبدأ المحرّك، ولا يغلب ضبطاً صريحاً من البيئة.
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")

PAGE = "index.html"
FILES = ("index.html", "gate3d.js", "data.js")
BUILT_MS = 7000         # مهلة بناء المشهد (تحميل المجسّمات وتجهيز الإضاءة)
READY_MS = 4000         # ومهلة أول إطارٍ بعد البناء
# حارس السلاسة: بعد أول إطار تُقاس استجابة خيط الواجهة ثوانيَ — إن كان
# عرضُ المشهد يُثقلها (كرتٌ ضعيف أو Qt نفسه يرسم بالمعالج) فالكتابة في
# الحقول تتباطأ، وهذا ما لا يُقبل أبداً: يُستبدل المقطع المصوَّر بالمشهد.
WATCH_DELAY_MS = 1500   # يُترك الإقلاع (تجهيز القاعدة) يمرّ أولاً
WATCH_TICK_MS = 30
WATCH_SAMPLES = 90      # ≈ ثلاث ثوانٍ
WATCH_LAG_MS = 40.0     # وسيط التأخّر فوقه يُعدّ العرضُ ثقيلاً


def too_slow(lags):
    """وسيط تأخّر نبضات الواجهة (م.ث) فوق الحدّ؟ الوسيط لا المتوسّط: خطوةُ
    تجهيزٍ ثقيلةٌ عابرة لا تُحسب على المشهد، والثقلُ الدائم يُحسب."""
    if not lags:
        return False
    s = sorted(lags)
    return s[len(s) // 2] > WATCH_LAG_MS


def forced():
    """`JADEITE_GATE3D=force`: المشهد ولو بالمعالج وبلا حارس — للاختبار وحده."""
    return os.environ.get("JADEITE_GATE3D", "").strip().lower() == "force"


def light():
    """«فنية» مختارةٌ على هذا الجهاز: شاشة الدخول فاتحة — لا مشهدَ داكناً
    يُحمَّل له محرّكٌ ولا يُجرَّب."""
    if forced():
        return False
    try:
        from ui.widgets import art_look
        return art_look.gate_light()
    except Exception:
        return False


def page_dir():
    """مجلد المشهد: من التحديث المثبَّت أو الحزمة أو المستودع."""
    try:
        import config
        p = Path(config.BUNDLE_DIR) / "assets" / "gate3d"
        if all((p / f).exists() for f in FILES):
            return p
    except Exception:
        pass
    p = Path(__file__).resolve().parents[2] / "assets" / "gate3d"
    return p if all((p / f).exists() for f in FILES) else None


def _version():
    try:
        import config
        return str(getattr(config, "APP_VERSION", ""))
    except Exception:
        return ""


def _memory():
    """ذاكرة الجهاز (سجلّ ويندوز للمستخدم) — لا شيء في مجلد البيانات."""
    return QtCore.QSettings("Jadeite", "Gate3D")


def scene_key():
    """بصمة ملفّات المشهد نفسها — لا رقم إصدار البرنامج.

    5.12.85: كان التعذّر يُنسى مع كل تحديث (والتحديثات متتابعة)، فيُجرَّب
    المشهد من جديد ويحبس شاشة الدخول ~10 ثوانٍ على الجهاز الذي تعذّر عليه.
    الآن لا يُعاد تجريبه إلا إن تغيّر المشهد ذاته."""
    import hashlib
    d = page_dir()
    if d is None:
        return ""
    h = hashlib.sha1()
    try:
        for f in FILES:
            p = d / f
            h.update(f.encode())
            h.update(str(p.stat().st_size).encode())
            if f != "data.js":               # المجسّمات: حجمها يكفي
                h.update(p.read_bytes())
    except Exception:
        return ""
    return h.hexdigest()[:16]


def _failed_last_boot():
    """هل تعذّر المشهد في التشغيل السابق؟ (من سجلّ الإقلاع الماضي) —
    فلا يُحبس الجهاز الذي سبق تعذّره مرةً أخرى بعد التحديث."""
    try:
        from services import crash_guard
        prev = crash_guard.previous_trace()
    except Exception:
        return ""
    for line in reversed((prev or "").splitlines()):
        if "مشهد 3D: تعذّر:" in line:
            return line.split("مشهد 3D: تعذّر:", 1)[1].strip()[:200] \
                or "تعذّر في التشغيل السابق"
    return ""


def remembered_failure():
    """تعذّر المشهد على هذا الجهاز؟ (كرتٌ لا يرسم أو بطيء أو لم يجهز)

    يُتذكّر فلا يُجرَّب في كل فتح ثم يُستبدل أمام صاحبه. ولا يُعاد
    تجريبه إلا إن تغيّرت ملفّات المشهد نفسها (`scene_key`)."""
    try:
        m = _memory()
        key = scene_key()
        if key and str(m.value("failed_scene", "") or "") == key:
            return str(m.value("failed_reason", "") or "تعذّر سابقاً")
        # ذاكرة ما قبل 5.12.85 (بالإصدار) — تُحترم في إصدارها
        if str(m.value("failed_version", "") or "") == _version() != "":
            return str(m.value("failed_reason", "") or "تعذّر سابقاً")
    except Exception:
        pass
    last = _failed_last_boot()
    if last:
        remember_failure(last)
        return last
    return ""


def remember_failure(why):
    try:
        m = _memory()
        m.setValue("failed_version", _version())
        m.setValue("failed_scene", scene_key())
        m.setValue("failed_reason", str(why)[:200])
        m.sync()
    except Exception:
        pass


def why_not(engine=True):
    """سبب تعذّر المشهد ثلاثي الأبعاد — أو "" إن كان متاحاً.
    `engine=False`: ما يُعرف قبل تحميل محرّك الويب نفسه."""
    v = os.environ.get("JADEITE_GATE3D", "").strip().lower()
    if v in ("0", "off", "no", "false"):
        return "أُطفئ بالإعداد"
    if light():
        return "شاشة الدخول الفاتحة (فنية)"
    if not forced():
        old = remembered_failure()
        if old:
            return "تعذّر سابقاً على هذا الجهاز: " + old
    if engine and _web is None:
        return "محرّك الويب غير مضمَّن" + (f" ({_WEB_ERR})" if _WEB_ERR else "")
    if page_dir() is None:
        return "ملفّات المشهد غير موجودة"
    try:
        from ui.widgets.cinema_stage import motion_allowed
        if not motion_allowed():
            return "تقليل الحركة"
    except Exception:
        pass
    low = _low_memory()
    if low and not forced():
        return low
    return ""


# 5.11: جهازٌ ذاكرته المتاحة قليلة عند البدء — محرّك المشهد (Chromium) يحتاج
# مئات الميجابايت ويبدأ على خيط الواجهة، فتسودّ الشاشة ويُعلن ويندوز «لا
# يستجيب» ثوانيَ. المقطع المصوَّر الخفيف يكفي هنا.
LOW_MEM_MB = 2500          # 5.12.85: كان 1500 — جهازٌ متاحه 1.8 ج.ب حُبس 10 ث
SLOW_READY_S = 7.0
SLOW_START_S = 4.0         # إنشاء المحرّك نفسه (على خيط الواجهة) أبطأ من هذا
# 5.12.116: وما دون ذلك بطءٌ محسوس — إن تكرّر في فتحتين متتاليتين (لا مرةً
# عابرة بعد تشغيل الجهاز) انتقل الجهاز إلى المقطع الخفيف
DRAG_READY_S = 3.5
DRAG_START_S = 1.5


def note_speed(ready_s=0.0, start_s=0.0):
    """يحسب الفتحات البطيئة المتتالية — الثانية تُتذكّر، والسريعة تُصفّرها."""
    if forced():
        return False
    try:
        m = _memory()
        if ready_s <= DRAG_READY_S and start_s <= DRAG_START_S:
            m.setValue("slow_runs", 0)
            return False
        n = int(m.value("slow_runs", 0) or 0) + 1
        m.setValue("slow_runs", n)
        if n >= 2:
            remember_failure(f"بطيءٌ مرتين على هذا الجهاز ({ready_s:.1f} ث)")
            m.setValue("slow_runs", 0)
            return True
    except Exception:
        pass
    return False


def _low_memory():
    try:
        import ctypes
        import sys as _sys
        if not _sys.platform.startswith("win"):
            return ""

        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = _MS()
        st.dwLength = ctypes.sizeof(_MS)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return ""
        avail = st.ullAvailPhys / (1 << 20)
        if avail < LOW_MEM_MB:
            return f"الذاكرة المتاحة قليلة ({avail:,.0f} م.ب)"
    except Exception:
        pass
    return ""


def available():
    return not why_not()


def _trace(msg):
    try:
        from services import crash_guard
        crash_guard.trace("مشهد 3D: " + str(msg))
    except Exception:
        pass


def _load_engine():
    """يستورد محرّك الويب — إن كان هذا الجهاز سيستعمله.

    5.12.116: كان يُحمَّل في كل فتح (مئة ميجابايت من القرص) ولو كان الجهاز
    يعرض المقطع الخفيف أصلاً: تعذّر عليه المشهد أو ذاكرته قليلة."""
    global _web, _WEB_ERR
    try:
        why = why_not(engine=False)
    except Exception:
        why = ""
    if why:
        _WEB_ERR = why
        return
    try:
        if QtCore.QCoreApplication.instance() is None:
            QtCore.QCoreApplication.setAttribute(
                QtCore.Qt.AA_ShareOpenGLContexts, True)
        from PyQt5 import QtWebEngineWidgets as web
        _web = web
    except Exception as e:                         # ملفٌّ تنفيذيّ بلا المحرّك
        _web = None
        _WEB_ERR = str(e)


_load_engine()

if _web is not None:
    class _Page(_web.QWebEnginePage):
        """صفحة المشهد: رسائله تصل من وحدة التحكّم («GATE3D:…»)."""
        said = QtCore.pyqtSignal(str)

        def javaScriptConsoleMessage(self, level, msg, line, source):
            msg = str(msg or "")
            if msg.startswith("GATE3D:"):
                self.said.emit(msg[7:])
            elif level >= 2:          # خطأ في الصفحة نفسها
                self.said.emit("error " + msg[:300])

        def acceptNavigationRequest(self, url, typ, main):
            # الصفحة محلّية لا تنتقل إلى أي مكان (ولا روابط فيها أصلاً)
            return url.isLocalFile() or url.scheme() in ("about", "data")
else:
    _Page = None


class _Cover(QtWidgets.QWidget):
    """صورة المشهد الساكنة فوق المشهد الحيّ (5.12.149).

    محرّك العرض يحتاج ثوانيَ ثم يخرج مشهده من العتمة — وكان ذلك كله
    يُرى: شاشةٌ سوداء عليها الترحيب ثم شاشة الدخول. الآن الصورة ظاهرةٌ من
    أول لحظة، والمشهد يضيء تحتها، ثم تذوب عنه."""

    def __init__(self, parent):
        super().__init__(parent)
        from ui.widgets.cinema_stage import CinemaStage
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self._still = CinemaStage(self, animate=False)
        self._pix, self._k = None, 1.0

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._still.setGeometry(self.rect())
        self._pix = None

    def fade(self, k):
        if self._pix is None:
            self._pix = self._still.grab()
        self._still.hide()
        self._k = k
        self.setVisible(k > 0.0)
        self.update()

    def paintEvent(self, _e):
        if self._still.isVisible() or self._pix is None:
            return
        p = QtGui.QPainter(self)
        p.setOpacity(self._k)
        p.drawPixmap(0, 0, self._pix)
        p.end()


class Gate3DStage(QtWidgets.QWidget):
    """خلفية البوابة: المشهد ثلاثي الأبعاد يملأ الشاشة."""

    uses_overlay = False
    first_paint = QtCore.pyqtSignal()
    ready = QtCore.pyqtSignal()         # أول إطارٍ رُسم فعلاً — يبدأ الترحيب
    failed = QtCore.pyqtSignal(str)     # تعذّر المشهد — يُستبدل به المقطع

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setAutoFillBackground(True)
        pal = self.palette()
        pal.setColor(QtGui.QPalette.Window, QtCore.Qt.black)
        self.setPalette(pal)
        # خصائص المسرح — تضبطها البوابة كما مع المقطع
        self.intro = 0.0
        self.exit = 0.0
        self.settle = 0.0
        self.ripple = -1.0
        self.focus_y = 0.5
        self.logo_center = None
        self.card_rect = None
        self.card_k = 0.0
        self.overlay = None
        self.side = "right"
        self.mode = "movie"
        self.is_ready = False
        self._t0 = __import__("time").monotonic()
        self._built = False
        self._dead = False
        self._want_start = False
        self._want_warm = False     # 5.4: يُرسم في عتمته قبل أن تبدأ حركته
        self._sent_exit = -1.0
        self._sent_settle = -1.0
        self._logo = None

        self.view = _web.QWebEngineView(self)
        self.view.setFocusPolicy(QtCore.Qt.NoFocus)
        self.view.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.view.setContextMenuPolicy(QtCore.Qt.NoContextMenu)
        self.page = _Page(self.view)
        self.page.setBackgroundColor(QtCore.Qt.black)
        self.page.said.connect(self._on_said)
        self.page.loadFinished.connect(self._on_loaded)
        self.page.renderProcessTerminated.connect(self._on_crash)
        S = _web.QWebEngineSettings
        st = self.page.settings()
        for attr, on in (("WebGLEnabled", True), ("Accelerated2dCanvasEnabled", True),
                         ("LocalContentCanAccessFileUrls", True),
                         ("LocalContentCanAccessRemoteUrls", False),
                         ("JavascriptCanOpenWindows", False),
                         ("ShowScrollBars", False), ("ErrorPageEnabled", False),
                         ("FocusOnNavigationEnabled", False),
                         ("PluginsEnabled", False), ("AutoLoadImages", True)):
            a = getattr(S, attr, None)
            if a is not None:
                st.setAttribute(a, on)
        self.view.setPage(self.page)
        self.view.setGeometry(self.rect())
        self.view.hide()                # يظهر مع أول إطار — لا ومضةَ بيضاء
        self.cover = _Cover(self)

        self._built_timer = QtCore.QTimer(self, singleShot=True)
        self._built_timer.timeout.connect(lambda: self._fail("لم يُبنَ المشهد في وقته"))
        self._ready_timer = QtCore.QTimer(self, singleShot=True)
        self._ready_timer.timeout.connect(lambda: self._fail("لم يُرسم أول إطار"))
        self._built_timer.start(BUILT_MS)
        self._watch = QtCore.QTimer(self)
        self._watch.setTimerType(QtCore.Qt.PreciseTimer)
        self._watch.setInterval(WATCH_TICK_MS)
        self._watch.timeout.connect(self._watch_tick)
        self._lags = []
        self._last_tick = None
        url = QtCore.QUrl.fromLocalFile(str(page_dir() / PAGE))
        if forced():
            url.setQuery("soft=1")
        self.view.load(url)
        _trace("تحميل الصفحة")

    # ─────────────────────────────── من الصفحة
    def _on_said(self, msg):
        kind = msg.split(" ", 1)[0]
        if kind == "built":
            self._built = True
            self._built_timer.stop()
            self.view.show()            # الصفحة سوداء — تحت صورته الساكنة
            self.cover.raise_()
            if self._logo is not None:
                self._js("gate3d.setLogoRect(%f,%f,%f,%f)" % self._logo)
            if self._want_start or self._want_warm:
                self._kick()
        elif kind == "ready":
            self._ready_timer.stop()
            if not self.is_ready:
                self.is_ready = True
                took = __import__("time").monotonic() - self._t0
                _trace(f"جاهز بعد {took:.1f} ث " + msg[6:80])
                # 5.11: مشهدٌ أبطأ من 7 ثوانٍ على هذا الجهاز ← يُكمل هذه
                # المرة، ومن التشغيل التالي المقطعُ المصوَّر الخفيف (لا سواد
                # ولا «لا يستجيب»). وإصدارٌ جديد يجرّبه مرةً أخرى
                if took > SLOW_READY_S and not forced():
                    remember_failure(f"بطيءٌ على هذا الجهاز ({took:.0f} ث)")
                else:
                    note_speed(took, getattr(self, "_start_s", 0.0))
                self.ready.emit()
                self._arm_watch()
        elif kind == "nogl":            # كرتٌ لا يرسم WebGL2 أو يرسم بالمعالج
            self._fail(msg, remember=True)
        elif kind == "fail":
            self._fail(msg)
        elif kind in ("tier", "fps"):
            _trace(msg)
        elif kind == "error" and not self._built:
            _trace(msg)

    # ─────────────────────────────── حارس السلاسة
    def _arm_watch(self):
        """القياس يبدأ بعد أن تبدأ الحركة فعلاً (5.4) — لا أثناء الإحماء
        والبرنامجُ يجهّز قاعدته: تأخّرُ تلك اللحظات من التجهيز لا من العرض."""
        if forced() or not (self.is_ready and self._want_start) \
                or getattr(self, "_watch_armed", False):
            return
        self._watch_armed = True
        QtCore.QTimer.singleShot(WATCH_DELAY_MS, self._watch_start)

    def _watch_start(self):
        if self._dead or not self.isVisible():
            return
        self._lags = []
        self._last_tick = None
        self._clock = QtCore.QElapsedTimer()
        self._clock.start()
        self._watch.start()

    def _watch_tick(self):
        now = self._clock.elapsed()
        if self._last_tick is not None:
            self._lags.append(max(0.0, now - self._last_tick - WATCH_TICK_MS))
        self._last_tick = now
        if len(self._lags) < WATCH_SAMPLES:
            return
        self._watch.stop()
        lags = sorted(self._lags)
        med = lags[len(lags) // 2]
        _trace("استجابة الواجهة: وسيط التأخّر %.0f م.ث" % med)
        if too_slow(self._lags):
            self._fail("العرض يُثقل الواجهة (%.0f م.ث)" % med, remember=True)

    def _on_loaded(self, ok):
        if not ok:
            self._fail("تعذّر فتح صفحة المشهد")

    def _on_crash(self, status, code):
        self._fail(f"توقّفت عملية العرض ({int(status)}/{code})")

    def _fail(self, why, remember=True):
        # 5.12.85: **كل** تعذّرٍ يُتذكّر (كان «لم يُبنَ المشهد في وقته» وتعطّل
        # الصفحة يُنسيان فيُحبس الدخول ~10 ث في كل تشغيل على الجهاز نفسه)
        if self._dead:
            return
        if remember and not forced():
            remember_failure(why)
        self._dead = True
        self._built_timer.stop()
        self._ready_timer.stop()
        self._watch.stop()
        _trace("تعذّر: " + str(why))
        self.failed.emit(str(why))

    def _js(self, code):
        if self._dead:
            return
        try:
            self.page.runJavaScript("window.gate3d&&" + code)
        except Exception:
            pass

    # ─────────────────────────────── واجهة المسرح
    def _kick(self):
        """أول تشغيل: المشهد يُرسم — ويُنتظر أول إطارٍ منه.

        5.4: إن طُلب الإحماء وحده (`hold`) يُرسم في عتمته بلا حركة: تُبنى
        مظلّلاته ويُعلَن جاهزاً، وتبدأ الحركة مع `start` حين يفرغ البرنامج
        من تجهيز قاعدته — فلا تقطعها خطوات التجهيز."""
        if not getattr(self, "_kicked", False):
            self._kicked = True
            self._ready_timer.start(READY_MS)
        self._js("gate3d.start()" if self._want_start else "gate3d.warm()")

    def hold(self):
        """المشهد في عتمته ساكناً حتى يُطلب العرض (5.4)."""
        self._want_warm = True
        if self._built:
            self._kick()

    def start(self):
        first = not self._want_start
        self._want_start = True
        if not self._built:
            return                      # يبدأ حين يُبنى
        if getattr(self, "_kicked", False) and not first:
            self._js("gate3d.resume()")
        else:
            self._kick()
        self._arm_watch()

    def stop(self):
        self._js("gate3d.pause()")

    def set_exit(self, v):
        v = max(0.0, min(1.0, float(v)))
        self.exit = v
        if abs(v - self._sent_exit) >= 0.01 or v in (0.0, 1.0):
            self._sent_exit = v
            self._js("gate3d.setExit(%f)" % v)

    def set_settle(self, v):
        """هدوء المشهد قبل الدخول (5.4): 0 حيٌّ · 1 ساكنٌ تماماً."""
        v = max(0.0, min(1.0, float(v)))
        self.settle = v
        if abs(v - self._sent_settle) >= 0.01 or v in (0.0, 1.0):
            self._sent_settle = v
            self._js("gate3d.setSettle(%f)" % v)

    def set_cover(self, k):
        """الصورة الساكنة فوق المشهد: 1 تغطّيه · 0 ذابت عنه."""
        self.cover.fade(max(0.0, min(1.0, float(k))))

    def set_logo_rect(self, rect):
        """الشعار المجسّم في هذا المستطيل (إحداثيات المسرح) — أو None لإخفائه."""
        if rect is None:
            self._logo = None
            self._js("gate3d.hideLogo()")
            return
        r = QtCore.QRectF(rect)
        logo = (r.center().x(), r.center().y(), r.width(), r.height())
        if logo == self._logo:
            return
        self._logo = logo
        self._js("gate3d.setLogoRect(%f,%f,%f,%f)" % logo)

    @property
    def disposed(self):
        return bool(getattr(self, "_disposed", False))

    def dispose(self):
        """يُطلق كرت الشاشة وعملية العرض بعد أن تغيب البوابة."""
        if getattr(self, "_disposed", False):
            return
        self._disposed = True
        self._dead = True
        self._built_timer.stop()
        self._ready_timer.stop()
        self._watch.stop()
        try:
            self.view.setUrl(QtCore.QUrl("about:blank"))
            self.view.deleteLater()
            self.page.deleteLater()
        except Exception:
            pass

    # ─────────────────────────────── Qt
    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.view.setGeometry(self.rect())
        self.cover.setGeometry(self.rect())

    def showEvent(self, e):
        super().showEvent(e)
        QtCore.QTimer.singleShot(0, self._announce)

    def _announce(self):
        if not getattr(self, "_announced", False):
            self._announced = True
            self.first_paint.emit()


def make_stage(parent):
    """المسرح المناسب لهذا الجهاز: الفاتح مع «فنية»، وإلا ثلاثي الأبعاد إن
    أمكن، وإلا المقطع."""
    if light():
        _trace("شاشة الدخول الفاتحة (فنية)")
        from ui.widgets.cinema_stage import LightStage
        return LightStage(parent)
    why = why_not()
    if not why:
        import time
        t0 = time.monotonic()
        try:
            st = Gate3DStage(parent)
            took = st._start_s = time.monotonic() - t0
            # إنشاء المحرّك يجري على خيط الواجهة — إن أبطأ هنا حُبست شاشة
            # الدخول: يكمل هذه المرة، ومن التالية المقطعُ الخفيف
            if took > SLOW_START_S and not forced():
                _trace(f"إنشاء المحرّك بطيء ({took:.1f} ث)")
                remember_failure(f"إنشاء المحرّك بطيء ({took:.0f} ث)")
            return st
        except Exception as e:          # لا يمنع الدخولَ مسرحٌ أبداً
            why = f"تعذّر إنشاؤه ({e})"
            remember_failure(why)
    _trace("المقطع المصوَّر بدلاً منه: " + why)
    from ui.widgets.cinema_stage import CinemaStage
    return CinemaStage(parent)
