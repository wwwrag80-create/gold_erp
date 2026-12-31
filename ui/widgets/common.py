# -*- coding: utf-8 -*-
"""مكونات واجهة مشتركة: حقول أوزان/مبالغ، جداول، رسائل، مربعات اختيار."""
import contextlib
import time

from PyQt5 import QtCore, QtGui, QtWidgets

# مكوّنات الواجهة الحديثة (QFluentWidgets) أو مكوّنات Qt إن غابت — `ui.kit`
from ui import kit
from services import numfmt as _nf


class Card(QtWidgets.QFrame):
    """بطاقة إحصائية قابلة للنقر (للوحة التحكم التفاعلية) — تصدر clicked
    عند الضغط لفتح دفتر الأستاذ العام مفلتراً على حساب البطاقة."""
    clicked = QtCore.pyqtSignal()

    def __init__(self, title, subtitle_hint="", summary=False):
        """`summary=True` للوحة الخلاصة — الرصيد وحده.

        بين ستّ لوحاتٍ متشابهة يضيع الرصيد، وهو الرقم الذي فُتحت
        الشاشة لأجله. فيُعطى نبرةً كهرمانيةً خافتة تلتقطها العين
        أولاً، من عائلة الألوان نفسها فلا تبدو دخيلة.
        """
        super().__init__()
        self.setObjectName("cardSum" if summary else "card")
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setFrameShape(QtWidgets.QFrame.StyledPanel)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(4)
        self.title_lbl = QtWidgets.QLabel(title)
        self.title_lbl.setObjectName("cardTitle")
        self.value_lbl = QtWidgets.QLabel("—")
        self.value_lbl.setObjectName("cardValue")
        self.sub_lbl = QtWidgets.QLabel(subtitle_hint)
        self.sub_lbl.setObjectName("cardSub")
        lay.addWidget(self.title_lbl)
        lay.addWidget(self.value_lbl)
        lay.addWidget(self.sub_lbl)

    def set_value(self, value_text, subtitle=None):
        self.value_lbl.setText(value_text)
        if subtitle is not None:
            self.sub_lbl.setText(subtitle)

    def mousePressEvent(self, event):
        self.clicked.emit()
        super().mousePressEvent(event)


class StatChip(QtWidgets.QFrame):
    """لوحة إجماليٍّ مدمجة: العنوان والرقم في سطرٍ واحد، والتفصيل سطرٌ
    صغيرٌ تحته إن وُجد. ارتفاعها ثلث بطاقة `Card` — للشاشات التي يجب أن
    يأخذ جدولها المساحة كلّها.
    """

    def __init__(self, title, sub="", summary=False, stacked=False):
        """`stacked` (5.12.66): لوحةٌ صغيرة — العنوان وتفصيله في سطر والرقم
        تحته — فتتّسع ست لوحاتٍ لصفٍّ واحد تحت الجدول."""
        super().__init__()
        self.setObjectName("chipSum" if summary else "chip")
        v = QtWidgets.QVBoxLayout(self)
        v.setContentsMargins(*((8, 3, 8, 3) if stacked else (10, 4, 10, 4)))
        v.setSpacing(0)
        row = QtWidgets.QHBoxLayout()
        self.title_lbl = QtWidgets.QLabel(title)
        self.title_lbl.setObjectName("chipTitleS" if stacked else "chipTitle")
        self.value_lbl = QtWidgets.QLabel("—")
        self.value_lbl.setObjectName("chipValueS" if stacked else "chipValue")
        # بأبٍ منذ إنشائه: إخفاءُ أو إظهارُ widget بلا أب يجعله نافذةً
        # مستقلّة تومض على الشاشة قبل أن تُضمّ الشاشة إلى مكانها
        self.sub_lbl = QtWidgets.QLabel(sub, self)
        self.sub_lbl.setObjectName("chipSub")
        row.addWidget(self.title_lbl)
        row.addStretch(1)
        self.sub_row = None
        if stacked:
            # سطرٌ: العنوان القصير وتفصيله الصغير (مدين/عليه…) وما يُضاف من
            # أزرار · وتحته الرقم وحده — فعرض اللوحة عرضُ رقمها تقريباً
            row.setSpacing(6)
            row.addWidget(self.sub_lbl)
            v.addLayout(row)
            self.sub_row = row
            row2 = QtWidgets.QHBoxLayout()
            row2.addWidget(self.value_lbl)
            row2.addStretch(1)
            v.addLayout(row2)
        else:
            row.addWidget(self.value_lbl)
            v.addLayout(row)
            v.addWidget(self.sub_lbl)
        self.sub_lbl.setVisible(bool(sub))
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Maximum)

    def set_value(self, value_text, subtitle=None):
        self.value_lbl.setText(value_text)
        if subtitle is not None:
            self.sub_lbl.setText(subtitle)
            self.sub_lbl.setVisible(bool(subtitle))
        if getattr(self, "_peers", None):
            StatChip.equalize(self._peers)

    @staticmethod
    def link_widths(chips):
        """5.12.65: لوحاتٌ بعرضٍ واحد (أعرضها) — فإن انطوى صفّها على سطرين
        وقفت أعمدة السطر الثاني تحت الأول تماماً. يُعاد الحساب مع كل رقم."""
        chips = list(chips)
        for c in chips:
            c._peers = chips
        StatChip.equalize(chips)

    @staticmethod
    def equalize(chips):
        m = max((c.sizeHint().width() for c in chips), default=0)
        for c in chips:
            if c.minimumWidth() != m:
                c.setMinimumWidth(m)


class ElidedLabel(QtWidgets.QLabel):
    """ملصق يقصّ نصّه بثلاث نقاط بدل أن يفرض عرضه على النافذة.

    **لماذا**: `QLabel` يطلب عرضاً بطول نصّه كاملاً، ولا يقبل أقلّ
    منه. فاسم مصنع طويل في الشريط العلوي كان يجعل أدنى عرضٍ للنافذة
    أكبر من الشاشة — فتُفتح النافذة متمدّدة أفقياً ويضطر المستخدم
    لتصغيرها بعد كل فتح.

    هنا: أدنى عرض صغير ثابت، والنص يُقصّ في العرض المتاح، وكامله في
    التلميح. فالشريط يضيق ويتّسع مع النافذة بلا أن يفرض عليها شيئاً.
    """

    def __init__(self, text="", minimum=90, parent=None):
        super().__init__(text, parent)
        self._full = text
        self._min = int(minimum)
        self.setToolTip(text)
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Preferred)

    def setText(self, text):
        self._full = text or ""
        self.setToolTip(self._full)
        super().setText(self._full)

    def minimumSizeHint(self):
        sh = super().minimumSizeHint()
        return QtCore.QSize(min(self._min, sh.width()), sh.height())

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        fm = QtGui.QFontMetrics(self.font())
        # 5.12.116: بعرضه الكامل لا يُقصّ (كان يُطرح منه بكسلان فيُقصّ دائماً)
        txt = self._full if self.width() >= super().sizeHint().width() \
            else fm.elidedText(self._full, QtCore.Qt.ElideRight,
                               max(10, self.width() - 2))
        painter.drawText(self.rect(), int(self.alignment()), txt)


class _BlankZeroSpin(kit.DoubleSpinBox):
    """QDoubleSpinBox يظهر فارغاً تماماً عند القيمة صفر (بدل "0.00") —
    يمنع أخطاء التداخل أثناء الإدخال السريع، ويعمل بلا أثر جانبي على
    Range أو minimum/maximum الفعلي للحقل (خلافاً لـ setSpecialValueText
    التي ترتبط حصراً بالحد الأدنى)."""

    # **حقلٌ ذكي** (`ui.widgets.smart_input`): «120+35.5» يصير 155.50
    # عند Enter أو مغادرة الخانة، والأرقام العربية «١٢٫٥» تُقبل وتتحوّل
    # فوراً إلى «12.5». التقييم آمن بشجرة التعبير — أرقامٌ وعمليات فقط.

    def textFromValue(self, value):
        if value == 0:
            return ""
        return super().textFromValue(value)

    def setValue(self, value):
        # 4.99: القيمة المقترحة (وزن طقمٍ مخزَّن بثلاث منازل) تُقرَّب
        # نصفياً للأعلى كسائر العرض — Qt يقرّب التعادل ‎10.125 أحياناً
        # إلى 10.12
        if self.decimals() == 2:
            value = _nf.r2(value)
        super().setValue(value)

    def valueFromText(self, text):
        from ui.widgets import smart_input as _si
        if not text.strip():
            return 0.0
        if _si.is_expression(text):
            v = _si.evaluate(text)
            if v is not None:
                return max(self.minimum(), min(self.maximum(), v))
        return super().valueFromText(_si.normalize(text))

    def validate(self, text, pos):
        from ui.widgets import smart_input as _si
        if not text.strip():
            return (QtGui.QValidator.Acceptable, text, pos)
        norm = _si.normalize(text)
        if _si.is_expression(norm):
            # **العملية «قيد الكتابة» دائماً** — لا تُقبل قيمةً حتى Enter أو
            # مغادرة الخانة، فيحسبها `fixup` مرةً واحدة. لو قُبلت أثناء
            # الكتابة لاعتمد Qt ناتجاً جزئياً («5-1» = 4 وأنت تكتب «5-10»)
            # ولأطلق الحقلُ قيماً عابرة على شاشاتٍ تحسب مع كل تغيير.
            return (QtGui.QValidator.Intermediate, norm, pos)
        if norm != text:
            # أرقامٌ عربية: تُحوَّل في مكانها ثم تُفحص كأي رقم
            st, t2, p2 = super().validate(norm, pos)
            return (st, t2, p2)
        return super().validate(text, pos)

    def fixup(self, text):
        from ui.widgets import smart_input as _si
        if _si.is_expression(text):
            v = _si.evaluate(text)
            if v is not None and self.minimum() <= v <= self.maximum():
                return self.textFromValue(v)
            # عمليةٌ ناقصة أو ناتجٌ خارج المدى (وزنٌ سالب): لا يُقصّ
            # صامتاً إلى صفر، بل يعود الحقل إلى قيمته قبل الكتابة
            return self.textFromValue(getattr(self, "_pre_edit",
                                              self.value()))
        return super().fixup(_si.normalize(text))

    def focusInEvent(self, ev):
        self._pre_edit = self.value()
        super().focusInEvent(ev)

    def _commit_pre_edit(self):
        # القيمة المعتمدة بعد كل إدخالٍ تامّ — مرجعُ العودة للإدخال التالي
        self._pre_edit = self.value()


def _smart(s):
    s.editingFinished.connect(s._commit_pre_edit)
    return s


class _ZeroOkSpin(_BlankZeroSpin):
    """كالحقل الذي يُظهر الصفر فارغاً — لكن **الصفر المكتوب صراحةً**
    يبقى ظاهراً «0.00» ويُعدّ قيمةً لا فراغاً (4.95: أجرٌ صفر).

    `explicit_zero` يُعرف من النص نفسه: «0» مكتوبةً ⇒ صفرٌ مقصود،
    والخانة الفارغة ⇒ لا قيمة (فيُقترح لها). ويُضبط برمجياً بـ
    `set_zero(True)` لصفرٍ مقترحٍ مقصود (أجرٌ سُجّل صفراً قبل)."""

    explicit_zero = False

    def textFromValue(self, value):
        if value == 0 and self.explicit_zero:
            return super(_BlankZeroSpin, self).textFromValue(value)
        return super().textFromValue(value)

    def valueFromText(self, text):
        v = super().valueFromText(text)
        self.explicit_zero = bool(str(text).strip()) and v == 0
        return v

    def set_zero(self, on=True):
        """صفرٌ ظاهرٌ مقصود (`on`) — أو تفريغ الخانة (`False`)."""
        self.explicit_zero = bool(on)
        self.setValue(0)
        self.lineEdit().setText(self.textFromValue(0))


def zspin(maximum=1_000_000_000.0, minimum=0.0):
    """حقل مبلغٍ يقبل الصفر قيمةً مكتوبة (الأجر) — انظر `_ZeroOkSpin`."""
    s = _smart(_ZeroOkSpin())
    s.setDecimals(2)
    s.setRange(minimum, maximum)
    s.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
    s.setGroupSeparatorShown(True)
    return s


def wspin(maximum=10_000_000.0):
    s = _smart(_BlankZeroSpin())
    s.setDecimals(2)
    s.setRange(0.0, maximum)
    s.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
    s.setGroupSeparatorShown(True)
    return s


def mspin(maximum=1_000_000_000.0, minimum=0.0):
    s = _smart(_BlankZeroSpin())
    s.setDecimals(2)
    s.setRange(minimum, maximum)
    s.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
    s.setGroupSeparatorShown(True)
    return s


def _default_qdate():
    """«اليوم» داخل السنة التي يعمل فيها المستخدم (5.9)."""
    try:
        from services import work_year as _wy
        return _wy.qref()
    except Exception:
        return QtCore.QDate.currentDate()


# ══ 5.12.47: التاريخ يتبع منتصف الليل ══
# الشاشات تُبنى مرةً وتبقى مفتوحة، فخانة «التاريخ» كانت تبقى على يوم فتحها
# حتى يُغلق البرنامج. الآن كل خانةٍ ما زالت على «اليوم» تنتقل وحدها إلى اليوم
# الجديد بعد الساعة 12 — إلا خانةً غيّرها المستخدم، أو خانةَ مستندٍ مفتوحٍ
# للتعديل، أو خانةً داخل نافذة حوار: تلك لا تُمسّ أبداً (لا يتغيّر تاريخ مستند).
import weakref as _weakref

_DATE_EDITS = _weakref.WeakSet()
_ROLL = {"day": None, "timer": None, "busy": False}
ROLL_EVERY_MS = 20_000


def _date_changed(d, qd):
    if _ROLL["busy"]:
        return
    try:
        d._auto_today = (qd == _default_qdate())
    except Exception:
        d._auto_today = False


def _in_edit_or_dialog(w):
    p = w
    while p is not None:
        if isinstance(p, QtWidgets.QDialog):
            return True
        try:
            if getattr(p, "is_editing", False) is True:
                return True
            # 5.12.96: المبيعات والمشتريات (`editing_id`) والفواتير العادية
            # (`_editing`) — لا ينتقل تاريخ مستندٍ مفتوح للتعديل بعد 12
            if getattr(p, "editing_id", None) is not None or \
                    isinstance(getattr(p, "_editing", None), dict):
                return True
        except Exception:
            return True
        p = p.parentWidget()
    return False


def roll_dates(today=None):
    """يحرّك خانات «اليوم» إلى اليوم الجديد — يُستدعى من المؤقّت (أو الفحص)."""
    today = today or QtCore.QDate.currentDate()
    if _ROLL["day"] is not None and today == _ROLL["day"]:
        return 0
    _ROLL["day"] = today
    new = _default_qdate()
    moved = 0
    _ROLL["busy"] = True
    try:
        for d in list(_DATE_EDITS):
            try:
                if not getattr(d, "_auto_today", False):
                    continue
                if d.date() == new or _in_edit_or_dialog(d):
                    continue
                d.setDate(new)
                moved += 1
            except RuntimeError:          # حُذفت الخانة مع شاشتها
                continue
    finally:
        _ROLL["busy"] = False
    return moved


def date_after_edit(w):
    """5.12.96 — انتهى التعديل (حُفظ أو أُلغي): خانة التاريخ تعود إلى اليوم،
    فلا يأخذ المستند الجديد بعده تاريخَ المستند الذي عُدّل."""
    try:
        if isinstance(w, QtWidgets.QDateEdit):
            w.setDate(_default_qdate())
    except RuntimeError:                  # حُذفت الخانة مع شاشتها
        pass


def _ensure_rollover():
    if _ROLL["timer"] is not None:
        return
    app = QtWidgets.QApplication.instance()
    if app is None:
        return
    _ROLL["day"] = QtCore.QDate.currentDate()
    t = QtCore.QTimer(app)
    t.setInterval(ROLL_EVERY_MS)
    t.timeout.connect(lambda: roll_dates())
    t.start()
    _ROLL["timer"] = t


def date_edit():
    start = _default_qdate()
    d = kit.DateEdit(start)
    d.setCalendarPopup(True)
    d.setDisplayFormat("yyyy-MM-dd")
    d._auto_today = True
    try:
        d.dateChanged.connect(lambda qd, _w=_weakref.ref(d):
                              _w() is not None and _date_changed(_w(), qd))
        _DATE_EDITS.add(d)
        _ensure_rollover()
    except Exception:
        pass
    return d


def qdstr(qdate) -> str:
    """نص التاريخ `YYYY-MM-DD` **بأرقام إنجليزية دائماً**.

    على ويندوز بلغة عربية يُنتج `QDate.toString` أرقاماً عربية-هندية
    (`٢٠٢٦-٠٩-١٦`). والتواريخ تُحفظ نصاً وتُقارَن نصاً، ورمز الرقم
    العربي في يونيكود أكبر من الإنجليزي — فالتاريخ العربي يفشل في
    شرط «أصغر من أو يساوي» ويسقط من كل فلتر.

    وهذا يضرب من طرفين معاً: ما يُحفظ (فيصير القيد غير مرئي)، وما
    يُبحث به (فلا يطابق الفلتر شيئاً ويظهر كل شيء «رصيداً سابقاً»).
    كل نص تاريخ في النظام يمرّ من هنا.
    """
    from services.dates import normalize_digits
    return normalize_digits(qdate.toString("yyyy-MM-dd"))


def dstr(date_widget) -> str:
    return qdstr(date_widget.date())


# ══════════════════════════════════════════════════════════════════
#  كشوف الحساب (5.11.3): شريط سحبٍ ظاهر، وتُفتح على آخر العمليات
# ══════════════════════════════════════════════════════════════════

STATEMENT_MIN_H = 320        # أدنى ارتفاعٍ للكشف — الأصغر منه تُمرَّر الصفحة


def statement_table(t, min_height=STATEMENT_MIN_H):
    """يجهّز جدول كشف حساب:

    * **شريط سحبٍ ظاهرٌ دائماً داخل الكشف**: شريط Fluent الرفيع يختفي ما لم
      يمرّ عليه المؤشّر فلا يُرى أن في الكشف أسطراً أكثر؛ هنا يُخفى ويظهر
      شريط النظام العادي بعرضه — والعجلة تعمل كما كانت.
    * **أدنى ارتفاعٍ للكشف**: على شاشةٍ قصيرة لا ينضغط الجدول إلى سطرين،
      بل تظهر للصفحة كلها شريط سحبٍ (الشاشات مغلّفة بمنطقة تمرير).
    """
    def _native(real=None):
        try:
            if real is not None:
                real.vScrollBar.setForceHidden(True)
        except Exception:
            pass
        try:
            QtWidgets.QAbstractScrollArea.setVerticalScrollBarPolicy(
                t, QtCore.Qt.ScrollBarAlwaysOn)
        except Exception:
            pass
    d = getattr(t, "scrollDelagate", None)
    if d is not None and hasattr(d, "on_ready"):
        d.on_ready(_native)
    elif d is not None and hasattr(d, "vScrollBar"):
        _native(d)
    else:
        _native()
    if min_height:
        t.setMinimumHeight(int(min_height))
    return t


def scroll_to_latest(t):
    """ينزل بالكشف إلى آخر العمليات ويحدّد آخر صف — **بعد** أن يُرسم.

    الكشف مرتّب زمنياً (الأقدم أعلى · الأحدث أسفل). النزول فور التعبئة
    كان يسبق رسم الجدول وتحديد ارتفاعه فيقف قبل الآخر؛ فيُعاد بعد دورة
    الرسم وبعد قليل (ومنها أول فتحٍ للشاشة قبل ظهورها)."""
    def go():
        try:
            n = t.rowCount()
            if n <= 0:
                return
            t.setCurrentCell(n - 1, 0)
            t.scrollToBottom()
            sb = t.verticalScrollBar()
            sb.setValue(sb.maximum())
        except Exception:
            pass
    go()
    for ms in (0, 120, 400):
        QtCore.QTimer.singleShot(ms, go)


def make_table(stretch_last=True):
    """جدول بمواصفات أنظمة ERP: أعمدة تتمدد لملء الإطار، صفوف متناوبة
    الألوان، رأس داكن غامق، إخفاء أرقام الصفوف، وارتفاع صف مريح."""
    # جدول Fluent (4.69): صفوفٌ مستديرة وتظليلٌ عند المرور وشريط تحديد
    # ذهبي وتمريرٌ ناعم — وواجهته واجهة `QTableWidget` كاملة
    t = kit.TableWidget()
    t.setAlternatingRowColors(True)
    t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
    t.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
    t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    t.setWordWrap(False)
    t.setShowGrid(True)
    vh = t.verticalHeader()
    vh.setVisible(False)                     # إخفاء أرقام الصفوف الجانبية
    # ══ ارتفاع الصف ثابتٌ من البداية (5.2.9) ══
    # كان «بقدر المحتوى» مع لفّ النص: فكل `setItem` على جدولٍ ظاهر يعيد
    # قياس **كل** صفوفه — كلفةٌ تربيعية. قيس: 300 صفاً تُعاد تعبئتها يدوياً
    # في 75 ثانية، ولوحة أرقام الباركود (آلاف الصفوف) تجمّد الواجهة حتى
    # يعلن ويندوز «لا يستجيب». `fill` و`bulk_rows` كانا يثبّتانه لمن
    # يستعملهما، ومن يملأ جدوله بيده كان يدفع الثمن كاملاً. الآن الثابت هو
    # الأصل لكل جدول، وما طال من النص يُقصّ ويظهر كاملاً في التلميح.
    vh.setDefaultSectionSize(max(34, row_height(t)))
    vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
    hh = t.horizontalHeader()
    hh.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    hh.setHighlightSections(False)
    hh.setMinimumSectionSize(56)
    hh.setDefaultAlignment(QtCore.Qt.AlignCenter)
    hh.setStretchLastSection(False)
    # رأس الجدول يلفّ عناوينه الطويلة على سطرين بدل تمديد العمود
    hh.setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    try:
        hh.setTextElideMode(QtCore.Qt.ElideNone)
    except Exception:
        pass
    # لا تمرير أفقي: الأعمدة تتوزّع على العرض المتاح دائماً
    t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    t.setHorizontalScrollMode(QtWidgets.QAbstractItemView.ScrollPerPixel)
    # مُحجِّم موحّد: يوزّع الأعمدة على العرض المتاح ويتابع تغيّر الحجم
    try:
        from ui.widgets.table_fit import fit_columns
        fit_columns(t)
    except Exception:
        pass
    # سطرٌ واحد لكل صف: بلا لفّ (اللفّ يقيس كل خلية)، والمقصوص بنقاطٍ
    # وكاملُه في التلميح (`kit.TableWidget` يعرضه لكل خليةٍ مقصوصة)
    t.setWordWrap(False)
    t.setTextElideMode(QtCore.Qt.ElideRight)
    # النسخ والتصدير في كل جدول بلا استثناء (الزر الأيمن): حاجةٌ
    # يوميّة لا ميزةَ تقرير. والفرز بالنقر يُطلب صراحةً في شاشات
    # العرض وحدها — شرحه في `table_tools.attach_sorter`.
    try:
        from ui.widgets.table_tools import attach_menu
        attach_menu(t)
    except Exception:
        pass
    return t


def stretch_column(table, col):
    """يجعل عموداً بعينه (البيان/اسم الحساب) هو الذي يملأ الفراغ،
    وبقية الأعمدة بحجم محتواها."""
    hh = table.horizontalHeader()
    for c in range(table.columnCount()):
        hh.setSectionResizeMode(
            c, QtWidgets.QHeaderView.Stretch if c == col
            else QtWidgets.QHeaderView.ResizeToContents)


# فوق هذا العدد يُعطَّل لفّ النص وقياس المحتوى — كلاهما يقيس كل
# خلية على حدة فيتجمّد النظام على الجداول الكبيرة.
BIG_TABLE = 120


def tab_widget():
    """تبويباتٌ تُظهر عناوينها كاملة.

    **الخلل**: Qt يقصّ عنوان التبويب حين يحسب عرضاً أضيق مما يلزم —
    وفي الواجهة العربية يقصّه من طرفيه معاً، فيصير «جسر الرصيد»
    «تسر الرصيـ» ولا يُفهم. فيُمنع القصّ صراحةً وتُمنع أزرار التمرير،
    ويُترك للتبويب عرضه الطبيعي.
    """
    t = QtWidgets.QTabWidget()
    try:
        bar = t.tabBar()
        bar.setElideMode(QtCore.Qt.ElideNone)
        bar.setUsesScrollButtons(False)
        bar.setExpanding(False)
    except Exception:
        pass
    return t


class TitledSections(QtWidgets.QWidget):
    """قسمان في شاشة إدخال (الإصدار والمعلّقات، التوريد والمستعجل)
    وعناوينهما في سطر عنوان الشاشة نفسه — لا شريطَ تبويبٍ فوق الصفحة
    يقتطع من جدول البنود. واجهتها واجهة `QTabWidget` فيما يلزم."""
    currentChanged = QtCore.pyqtSignal(int)
    # قسمٌ داخل شاشةٍ تجمع تقارير (`FactoryReportsScreen`): شريطه يبقى معه —
    # وإلا ظهر في رأس الصفحة والتقرير الظاهر غيره (5.12.142)
    docks = True

    def __init__(self, title, parent=None):
        super().__init__(parent)
        self.bar = QtWidgets.QTabBar()
        self.bar.setElideMode(QtCore.Qt.ElideNone)
        self.bar.setUsesScrollButtons(False)
        self.bar.setExpanding(False)
        self.bar.setDrawBase(False)
        self.bar.setDocumentMode(True)
        self.bar.setStyleSheet("QTabBar::tab { padding: 5px 18px; }")
        self.stack = QtWidgets.QStackedWidget()
        self.bar.currentChanged.connect(self._switch)
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        self.title = title_label(title)
        row.addWidget(self.title)
        row.addStretch(1)
        row.addWidget(self.bar, 0, QtCore.Qt.AlignBottom)
        self._row = row
        self._docked = True
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        lay.addLayout(row)
        lay.addWidget(self.stack, 1)

    # ══ الأقسام في رأس الصفحة (5.1.3) ══
    # النافذة الرئيسية تأخذ الشريط إلى رأس الصفحة بجانب «رجوع» ما دامت
    # الشاشة ظاهرة — فلا يبقى له سطرٌ فوق الصفحة يقتطع من جدولها —
    # وتعيده إلى مكانه هنا عند مغادرتها.
    def take_bar(self):
        if self._docked:
            self._row.removeWidget(self.bar)
            self._docked = False
        return self.bar

    def restore_bar(self):
        if not self._docked:
            self._row.addWidget(self.bar, 0, QtCore.Qt.AlignBottom)
            self._docked = True

    def _switch(self, i):
        if 0 <= i < self.stack.count():
            self.stack.setCurrentIndex(i)
            self.currentChanged.emit(i)

    def addTab(self, w, text):
        self.stack.addWidget(w)
        return self.bar.addTab(text)

    def tabBar(self):
        return self.bar

    def count(self):
        return self.bar.count()

    def tabText(self, i):
        return self.bar.tabText(i)

    def setTabText(self, i, text):
        self.bar.setTabText(i, text)

    def currentIndex(self):
        return self.bar.currentIndex()

    def setCurrentIndex(self, i):
        self.bar.setCurrentIndex(i)

    def widget(self, i):
        return self.stack.widget(i)

    # أقسام الحساب المختارة في خطته (`plan_tabs.inner`)
    def setTabVisible(self, i, on):
        self.bar.setTabVisible(i, on)

    def isTabVisible(self, i):
        return self.bar.isTabVisible(i)


def fit_combo_width(combo, cap=440, extra=46):
    """أدنى عرضٍ لقائمة الاختيار يسع أطول بنودها — حتى سقفٍ لا يدفع
    الشاشة (5.12.19). كان البند المختار الطويل يُقصّ من طرفه حين تضيق
    القائمة في صفّها. يُستدعى بعد تعبئة البنود."""
    try:
        combo.ensurePolished()
        fm = combo.fontMetrics()
        w = max((fm.horizontalAdvance(combo.itemText(i))
                 for i in range(combo.count())), default=0) + extra
        try:
            from ui import theme
            cap = int(cap * float(theme.current_scale() or 1.0))
        except Exception:
            pass
        want = min(cap, w)
        if want > combo.minimumWidth():
            combo.setMinimumWidth(want)
        if combo.maximumWidth() < want:
            combo.setMaximumWidth(want)
    except Exception:
        pass


def row_height(table, lines=1, tight=False):
    """ارتفاع صفٍّ مريحٌ مشتقٌّ من قياس الخط لا من رقمٍ ثابت.

    الرقم الثابت يصلح لجهازٍ واحد: يكبر خطُّ النظام أو تدقّ الشاشة
    فيُقصّ النصّ في صفٍّ ضيق، أو يتباعد في صفٍّ فارغ. والاشتقاق من
    `lineSpacing` يجعل النسبة بين الخط والصف واحدةً على أي جهاز.

    `tight` للجداول الكبيرة: حشوٌ أقلّ فيظهر منها أكثر في الشاشة
    نفسها، ويبقى النصّ كاملاً غير مقصوص.
    """
    fm = QtGui.QFontMetrics(table.font())
    line = max(16, fm.lineSpacing())
    # متنفّسٌ حول الرقم (4.25): الصفّ المريح يُقرأ بلا تحديق، والجداول
    # الكبيرة أضيق قليلاً فيظهر منها أكثر دون أن يُقصّ النصّ
    pad = 14 if tight else 20
    return int(max(lines, 1) * line + pad)


def row_action_buttons(table, count, on_edit=None, on_delete=None,
                       col=0, skip=(), edit_tip="تعديل هذا السطر",
                       del_tip="حذف هذا السطر"):
    """زرّا «تعديل» و«حذف» في أول عمودٍ من الجدول — لكل صفٍّ زرّاه.

    **لماذا في الصف لا تحته**: الأزرار أسفل الجدول تعمل على «السطر
    المحدد»، فتحتاج نقرتين ونيّةً صحيحة: يحدّد المستخدم سطراً ثم
    يضغط الزر، وإن سها عن التحديد عدّل غير ما أراد. والزرّ في صفّه
    لا يُخطئ صاحبه أبداً — نقرةٌ واحدة على السطر المقصود بعينه.

    `skip` لصفوف لا تُعدَّل ولا تُحذف (صفّ الإجمالي مثلاً)، فيبقى
    عمودها فارغاً.
    """
    for r in range(count):
        if r in skip:
            continue
        box = QtWidgets.QWidget()
        # علامةٌ يقرؤها محجِّم الأعمدة: عمودُه بعرض أزراره كاملةً (5.1.2)
        box.setProperty("rowActions", True)
        h = QtWidgets.QHBoxLayout(box)
        h.setContentsMargins(2, 0, 2, 0)
        h.setSpacing(3)
        if on_edit is not None:
            b = QtWidgets.QToolButton()
            b.setObjectName("rowAct")
            b.setText("✎")
            b.setToolTip(edit_tip)
            b.setCursor(QtCore.Qt.PointingHandCursor)
            # `r=r` يثبّت رقم الصف لحظة الإنشاء: بدونه تقرأ كل
            # الأزرار آخر قيمةٍ للمتغيّر فتعدّل جميعها السطر الأخير.
            b.clicked.connect(lambda _=False, i=r: on_edit(i))
            h.addWidget(b)
        if on_delete is not None:
            d = QtWidgets.QToolButton()
            d.setObjectName("rowDel")
            d.setText("✕")
            d.setToolTip(del_tip)
            d.setCursor(QtCore.Qt.PointingHandCursor)
            d.clicked.connect(lambda _=False, i=r: on_delete(i))
            h.addWidget(d)
        h.addStretch(1)
        table.setCellWidget(r, col, box)


def fill(table, headers, rows):
    """يملأ الجدول دفعةً واحدة — بلا قياس مكلف على الجداول الكبيرة.

    **الخلل السابق**: `resizeColumnsToContents()` يقيس كل خلية في كل
    عمود، و`resizeRowsToContents()` مع لفّ النص يقيس كل صف — على 600
    صف يعني مئات آلاف القياسات، فيتجمّد النظام دقائق.

    الآن: التحديث مُعطَّل أثناء الملء، والقياس المكلف يُستبدل بتوزيع
    نسبي حسابي لا يقرأ المحتوى.

    **وارتفاع الصف واحدٌ دائماً** — لا للجداول الكبيرة وحدها كما كان.
    الشكوى: «الجدول غير مرتب: صفٌّ واسع وصفٌّ قصير وصفٌّ كبير». وسببها
    أن ارتفاع الصف كان تابعاً لمحتواه، فصفٌّ بيانه سطرٌ يبقى قصيراً
    وصفٌّ بيانه طويل يُلفّ على ثلاثة أسطر فيعلو ثلاثة أضعاف — فيخرج
    الكشف مموّجاً لا تتتبّع العين سطراً فيه. والكشف المحاسبي سطرٌ
    واحد لكل حركة بارتفاع واحد؛ وما طال يُقصّ ويبقى كاملاً في التلميح.
    """
    big = len(rows) > BIG_TABLE
    try:
        table.setUpdatesEnabled(False)
        table.setSortingEnabled(False)
        table.setWordWrap(False)
        table.setTextElideMode(QtCore.Qt.ElideRight)
        vh = table.verticalHeader()
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        # الارتفاع من قياس الخط لا برقمٍ ثابت: يكبر مع تكبير خط
        # النظام ومع دقّة الشاشة، فلا يُقصّ النصّ على جهازٍ ولا يتباعد
        # على آخر. والجداول الكبيرة أضيق قليلاً فيظهر منها أكثر.
        vh.setDefaultSectionSize(row_height(table, tight=big))
        table.setColumnCount(len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            for c, val in enumerate(row):
                if isinstance(val, float):
                    # 4.99: منزلتان دائماً ونصفياً للأعلى — «10.00» لا «10»
                    val = _nf.f2(val) if abs(val) < 1e12 else str(val)
                txt = "" if val is None else str(val)
                item = QtWidgets.QTableWidgetItem(txt)
                # النصّ الكامل في التلميح: القصّ لا يُخفي شيئاً
                if len(txt) > 14:
                    item.setToolTip(txt)
                table.setItem(r, c, item)
    finally:
        try:
            table.setUpdatesEnabled(True)
        except Exception:
            pass

    # صفُّ الإجمالي (آخر الجدول عادةً) — أسود بخطٍّ أبيض في كل جدول
    try:
        for r in range(max(0, len(rows) - 2), len(rows)):
            if is_total_row(table, r):
                style_total_row(table, r)
    except Exception:
        pass
    try:
        from ui.widgets.table_fit import fit_columns
        # التوزيع النسبي حسابي محض — لا يقرأ محتوى الخلايا
        fit_columns(table)
    except Exception:
        pass

# ══════════ صفُّ الإجمالي: أسود بخطٍّ أبيض في كل جدول ══════════
TOTAL_LABELS = ("الإجمالي", "إجمالي", "المجموع")


def total_colors():
    """(خلفية، خط) صفِّ الإجمالي من سمة الواجهة الحالية."""
    try:
        from ui import theme
        pal = theme.palette(theme.current_theme())
        return (QtGui.QColor(pal.get("totBg", "#1C1A17")),
                QtGui.QColor(pal.get("totFg", "#FFFFFF")))
    except Exception:
        return QtGui.QColor("#1C1A17"), QtGui.QColor("#FFFFFF")


def style_total_item(it):
    bg, fg = total_colors()
    f = it.font()
    f.setBold(True)
    it.setFont(f)
    it.setBackground(QtGui.QBrush(bg))
    it.setForeground(QtGui.QBrush(fg))


# ══ 5.12.24: «القوائم المالية» بألوانٍ هادئة فاتحة ══
# جدولٌ يحمل الخاصية `softTotals` (جداول القوائم المالية) يُلوَّن إجماليه
# ومستويات حساباته بدرجاتٍ رملية فاتحة وخطٍّ داكن — لا أسود ولا بنّي
# غامق. وفي السمة الداكنة تبقى ألوانها كما هي.
SOFT_TOTAL = ("#E9DFC4", "#2B2418")
SOFT_GROUP = {1: ("#F1E9D5", "#2B2418"), 2: ("#F7F3E8", "#2B2418"),
              3: ("#FCFAF5", "#2B2418")}


def _soft(table):
    try:
        if not table.property("softTotals"):
            return False
        from ui import theme
        return not theme.is_dark(theme.current_theme()) \
            and not theme.clear()
    except Exception:
        return False


def style_total_row(table, r):
    """يلوّن صفَّ الإجمالي: خلفيةٌ سوداء وخطٌّ أبيض عريض — كل الأعمدة،
    وتُملأ الخانات الفارغة فيه بخليةٍ فارغةٍ ملوّنة فلا ينقطع الشريط.
    (5.12.24: جداول القوائم المالية بدرجةٍ رملية فاتحة — `softTotals`.)"""
    soft = _soft(table)
    for c in range(table.columnCount()):
        it = table.item(r, c)
        if it is None:
            if table.cellWidget(r, c) is not None:
                continue
            it = QtWidgets.QTableWidgetItem("")
            table.setItem(r, c, it)
        if soft:
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            it.setBackground(QtGui.QBrush(QtGui.QColor(SOFT_TOTAL[0])))
            it.setForeground(QtGui.QBrush(QtGui.QColor(SOFT_TOTAL[1])))
        else:
            style_total_item(it)


# ══════════ الحسابات الرئيسية في القوائم: ألوانٌ متدرّجة غامقة ══════════
# المستوى الأول (الأصول · الخصوم · حقوق الملكية · الإيرادات · المصروفات)
# غامقٌ بخطٍّ أبيض، والمجموعة تحته أفتح، وما تحتها أفتح منها — فتُقرأ
# الشجرة بالعين: أين يبدأ القسم وأين إجماليه. (صفّ الإجمالي العام أسود.)
GROUP_SHADES = {
    "light": {1: ("#4A3B17", "#FFFFFF"), 2: ("#D6C391", "#1C1A17"),
              3: ("#EDE3C8", "#1C1A17")},
    # «فنية» (5.12.149): بيضاءُ كباقي الجدول — والعريض يميّز المستوى
    "clear": {1: ("#FFFCF3", "#1F1704"), 2: ("#FFFEFB", "#1F1704"),
              3: ("#FFFFFF", "#1F1704")},
    "dark": {1: ("#8A6D1D", "#FFFFFF"), 2: ("#4A3F2A", "#FFFFFF"),
             3: ("#342D20", "#FFFFFF")},
}


def group_colors(level):
    """(خلفية، خط) لصفّ حسابٍ رئيسي بحسب مستواه في الشجرة."""
    try:
        from ui import theme
        name = theme.current_theme()
        if name == "light" and theme.clear():
            name = "clear"
    except Exception:
        name = "light"
    shades = GROUP_SHADES.get(name) or GROUP_SHADES["light"]
    bg, fg = shades[min(max(int(level or 1), 1), 3)]
    return QtGui.QColor(bg), QtGui.QColor(fg)


def style_group_row(table, r, level):
    """يلوّن صفَّ حسابٍ رئيسي (عنوانه أو إجماليه) بعرض الجدول كاملاً."""
    bg, fg = group_colors(level)
    if _soft(table):
        bg, fg = (QtGui.QColor(x) for x in
                  SOFT_GROUP[min(max(int(level or 1), 1), 3)])
    for c in range(table.columnCount()):
        it = table.item(r, c)
        if it is None:
            if table.cellWidget(r, c) is not None:
                continue
            it = QtWidgets.QTableWidgetItem("")
            table.setItem(r, c, it)
        f = it.font()
        f.setBold(True)
        it.setFont(f)
        it.setBackground(QtGui.QBrush(bg))
        it.setForeground(QtGui.QBrush(fg))


def is_total_row(table, r, cols=3):
    for c in range(min(cols, table.columnCount())):
        it = table.item(r, c)
        txt = (it.text() if it is not None else "").strip()
        if txt and txt.startswith(TOTAL_LABELS):
            return True
    return False


@contextlib.contextmanager
def bulk_rows(table, n_rows, headers=None):
    """يهيّئ جدولاً لملءٍ يدويٍّ سريع، ثم يعيده إلى هيئته.

    **الخلل الذي وُجد لأجله**: `make_table` يفعّل لفّ النص ويجعل ارتفاع
    الصف تابعاً لمحتواه. فكل `setItem` يُعيد قياس الصف كله، وقياس صفٍّ
    يُعيد حساب الأعمدة — فتصير كلفة الخلية الواحدة ثابتةً باهظة (قيست
    ١٢.٦ مللي ثانية للخلية الواحدة). على ٣٧٨ صفاً وثمانية أعمدة صار
    فتح **أرشيف المستندات** ثلاثين ثانية: الواجهة لا تعالج أحداثها،
    فيرسمها ويندوز سوداءَ ويعلن «لا يستجيب» — وهي الشكوى بعينها.

    `fill()` يتفادى هذا داخلياً، لكن كل شاشةٍ تملأ جدولها بيدها (لأنها
    تضع أزراراً في الصفوف أو تلوّن خلاياها) كانت تدفع الثمن كاملاً.
    فهذا هو المخرج المشترك:

        with bulk_rows(self.table, len(rows), COLS):
            for i, r in enumerate(rows):
                ...  self.table.setItem(i, c, it)

    ولا يُستعمل `insertRow` داخله: عدد الصفوف يُضبط مرةً واحدة.
    """
    vh = table.verticalHeader()
    big = n_rows > BIG_TABLE
    try:
        table.setUpdatesEnabled(False)
        table.setSortingEnabled(False)
        # ارتفاعٌ واحد دائماً — لا للكبيرة وحدها: الجدول المموّج
        # (صفٌّ واسع وصفٌّ قصير) لا تتتبّعه العين مهما قلّت صفوفه.
        table.setWordWrap(False)
        table.setTextElideMode(QtCore.Qt.ElideRight)
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        vh.setDefaultSectionSize(row_height(table, tight=big))
        if headers:
            table.setColumnCount(len(headers))
            table.setHorizontalHeaderLabels(list(headers))
        table.setRowCount(0)
        table.setRowCount(n_rows)
        yield table
    finally:
        try:
            table.setUpdatesEnabled(True)
        except Exception:
            pass
        try:
            n = table.rowCount()
            for r in range(max(0, n - 2), n):
                if is_total_row(table, r):
                    style_total_row(table, r)
        except Exception:
            pass
        # توزيعٌ حسابي لا يقرأ محتوى الخلايا — بديل
        # `resizeColumnsToContents` الذي يقيس كل خلية (وكل widget فيها)
        try:
            from ui.widgets.table_fit import fit_columns
            fit_columns(table)
        except Exception:
            pass


def ledger_rows(table, height=38, wrap_cols=(), max_lines=2):
    """صفوفٌ متساوية الارتفاع — هيئة الكشف المحاسبي.

    **الشكوى**: «الجدول يظهر غير مرتب: صفٌّ واسع وصفٌّ قصير وصفٌّ
    كبير». وسببها أن `make_table` يفعّل لفّ النص ويجعل ارتفاع الصف
    تابعاً لمحتواه: صفٌّ بيانه سطرٌ واحد يبقى قصيراً، وصفٌّ بيانه
    طويل يُلفّ على ثلاثة أسطر فيعلو ثلاثة أضعاف. فيخرج الكشف مموّجاً
    لا تستطيع العين تتبّع سطرٍ فيه بالمسطرة — وهو أول ما يحتاجه من
    يراجع كشف حساب.

    الكشف المحاسبي سطرٌ واحد لكل حركة، بارتفاع واحد.

    **وارتفاعٌ يكفي المحتوى**: قصُّ اسم الحساب على كلمتين يُفقده
    تمييزه — «خزينة التصنيع…» لا تقول أيّ خزينة. فيُقاس أطولُ اسمٍ
    في العمود مرةً واحدة: إن احتاج سطرين رُفع **كل** الصفوف إلى
    سطرين. فالاسم يظهر كاملاً والجدول يبقى منتظماً — لا هذا على حساب
    ذاك. وسطران حدٌّ أقصى: ما جاوزهما يُقصّ ويبقى في التلميح، وإلا
    صار الصفُّ فقرة.

    الارتفاع يُشتقّ من قياس الخط لا برقمٍ ثابت، فيكبر مع تكبير خط
    النظام ومع دقّة الشاشة بلا ضبطٍ يدوي.

    `wrap_cols` أعمدة النصّ الطويل (الجهة · البيان). بلا تمريرها
    يبقى السطر واحداً كما كان.
    """
    fm = QtGui.QFontMetrics(table.font())
    line = max(16, fm.lineSpacing())
    need = 1
    if wrap_cols:
        # أطولُ نصٍّ في الأعمدة المطلوبة — بعدد الحروف، فالقياس
        # الحقيقي يجري مرةً واحدة على أطولها لا على كل خلية.
        longest, col_w = "", {}
        for c in wrap_cols:
            col_w[c] = max(60, table.columnWidth(c) - 14)
        pick, two = None, False
        for r in range(min(table.rowCount(), 400)):
            for c in wrap_cols:
                it = table.item(r, c)
                t = it.text() if it else ""
                # 5.11.8: سطرٌ ثانٍ صريح (الطرف ثم الحساب المقابل)
                two = two or "\n" in t
                if len(t) > len(longest):
                    longest, pick = t, c
        if longest and pick is not None:
            h = fm.boundingRect(0, 0, col_w[pick], 0,
                                QtCore.Qt.TextWordWrap, longest).height()
            need = max(1, min(int(max_lines), -(-h // line)))
        if two:
            need = max(need, min(2, int(max_lines)))
    table.setWordWrap(need > 1)
    table.setTextElideMode(QtCore.Qt.ElideRight)
    vh = table.verticalHeader()
    vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
    vh.setDefaultSectionSize(max(int(height), row_height(table, need)))


def shade_balance(table, cols, skip_last=False):
    """يظلّل عمودَي الرصيد في الكشف تظليلاً هادئاً (5.7.5): يُعرف بهما
    الرصيد من النظرة الأولى دون أن يزعج العين. اللون من `theme` فيتبع
    الفاتح والداكن. `skip_last`: صفُّ الإجمالي له لونه فلا يُمسّ."""
    from ui import theme
    pal = theme.palette(theme.current_theme())
    # ألوان النظام نفسها (لا لون جديد): الذهبي الهادئ والحبر
    # «فنية»: الجدول أبيضُ كله، والعمودان يُعرفان بخطّهما العريض — وبلا لونٍ
    # للخلية يظهر عليها تظليلُ الصفّ المحدَّد كباقي الصفّ (5.12.149)
    bg = None if theme.clear() and not theme.is_dark() else QtGui.QBrush(
        QtGui.QColor(pal.get("goldSoft2", "#F7EFD9")))
    fg = QtGui.QBrush(QtGui.QColor(pal.get("ink", "#1C1A17")))
    n = table.rowCount() - (1 if skip_last and table.rowCount() else 0)
    for c in cols:
        if c is None or c < 0 or c >= table.columnCount():
            continue
        for r in range(n):
            it = table.item(r, c)
            if it is None:
                continue
            it.setData(QtCore.Qt.BackgroundRole, bg)
            it.setForeground(fg)
            f = it.font()
            f.setBold(True)
            it.setFont(f)


def num_item(text, tip=None):
    """خلية رقم: محاذاةٌ لليمين فتصطفّ الآحاد تحت الآحاد.

    الأرقام الموسَّطة تتراقص يميناً ويساراً بطول الرقم، فلا تُقارَن
    خانةٌ بخانة. ومحاذاتها لليمين هي عُرف كل كشف حساب.
    """
    if isinstance(text, float):
        text = _nf.f2(text)          # 4.99: منزلتان نصفياً للأعلى
    it = QtWidgets.QTableWidgetItem(str(text))
    # `AlignAbsolute` ضرورية: بدونها يقلب Qt معنى «اليمين» في الواجهة
    # العربية فتلتصق الأرقام بالحافة اليسرى — وهو عكس المقصود تماماً.
    it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignAbsolute
                        | QtCore.Qt.AlignVCenter)
    if tip:
        it.setToolTip(str(tip))
    return it


def text_item(text, align=QtCore.Qt.AlignRight, tip=None):
    """خلية نصّ: محاذاةٌ واحدة، والنصّ الكامل في التلميح إن قُصّ."""
    it = QtWidgets.QTableWidgetItem(str(text))
    it.setTextAlignment(align | QtCore.Qt.AlignVCenter)
    it.setToolTip(str(tip if tip is not None else text))
    return it


def cell(table, row, col):
    it = table.item(row, col)
    return it.text() if it else ""


# ══ الرسائل (4.69) ══
# نافذة Fluent فوق قناعٍ معتم بأيقونةٍ ملوّنة وأزرارٍ عربية — أو
# `QMessageBox` كما كان إن غابت المكتبة (`ui.kit.message`).

def info(parent, text, title="تم بنجاح"):
    kit.message(parent, text, title,
                "success" if title == "تم بنجاح" else "info")


def err(parent, text, title="خطأ"):
    kit.message(parent, str(text), title, "error")


def warn(parent, text, title="تنبيه"):
    kit.message(parent, text, title, "warning")


def ask(parent, text, title="تأكيد") -> bool:
    return kit.message(
        parent, text, title, "question",
        buttons=(("yes", "نعم", "primary"), ("no", "لا", "secondary")),
        default="no") == "yes"


def reload_combo(cb, rows, label_fn, id_key="id"):
    """يعيد تعبئة القائمة مع الحفاظ على الاختيار الحالي إن أمكن.

    حقول البحث الذكية (SearchCombo) تبدأ **فارغة** بلا اسم افتراضي —
    فلا يُرحَّل أي مستند على جهة لم يخترها المستخدم صراحةً."""
    current = cb.currentData()
    cb.blockSignals(True)
    cb.clear()
    for r in rows:
        cb.addItem(label_fn(r), r[id_key])
    restored = False
    if current is not None:
        idx = cb.findData(current)
        if idx >= 0:
            cb.setCurrentIndex(idx)
            restored = True
    if not restored and isinstance(cb, SearchCombo):
        cb.clear_selection()
    cb.blockSignals(False)


def title_label(text):
    lb = QtWidgets.QLabel(text)
    lb.setObjectName("title")
    return lb


def big_label(text=""):
    lb = QtWidgets.QLabel(text)
    lb.setObjectName("big")
    return lb


# ═══════════ قائمة منسدلة قابلة للبحث (Searchable Autocomplete) ═══════════

def _norm(text):
    """تطبيع عربي خفيف للبحث: توحيد الهمزات والتاء المربوطة والألف
    المقصورة وحذف التطويل — حتى يجد «الافق» الاسمَ «الأفق»."""
    m = {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي",
         "ؤ": "و", "ئ": "ي", "\u0640": ""}
    return "".join(m.get(c, c) for c in (text or "")).strip().lower()


class _ArabicFilter(QtCore.QSortFilterProxyModel):
    """تصفيةٌ عربية لقائمة الاقتراح: كل كلمةٍ مكتوبة موجودةٌ في الاسم بعد
    توحيد الهمزات والتاء المربوطة والألف المقصورة (`_norm`)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._words = []
        self._cache = {}

    def set_query(self, text):
        self._words = _norm(text).split()
        self._q = " ".join(self._words)
        self.invalidateFilter()
        # الأقرب أولاً: الاسم الذي يبدأ بما كُتب، ثم ما فيه كلمةٌ تبدأ به
        self.invalidate()
        self.sort(0 if self._words else -1)

    def _n(self, s):
        v = self._cache.get(s)
        if v is None:
            if len(self._cache) > 20000:
                self._cache.clear()
            v = self._cache[s] = _norm(s)
        return v

    def _text(self, idx):
        return self._n(str(self.sourceModel().data(idx) or ""))

    def filterAcceptsRow(self, row, parent):
        if not self._words:
            return True
        src = self.sourceModel()
        if src is None:
            return False
        n = self._n(str(src.data(src.index(row, 0, parent)) or ""))
        return all(w in n for w in self._words)

    def _rank(self, n):
        """0 يبدأ الاسم بما كُتب · 1 كلمةٌ في الاسم تبدأ به · 2 داخله."""
        name = n.split("·")[0].strip(" 👤")
        q = getattr(self, "_q", "")
        if name.startswith(q):
            return 0
        if any(w.startswith(self._words[0]) for w in name.split()):
            return 1
        return 2

    def lessThan(self, left, right):
        if not self._words:
            return left.row() < right.row()
        a, b = self._rank(self._text(left)), self._rank(self._text(right))
        return (a, left.row()) < (b, right.row())


class SearchCombo(kit.ComboBox):
    """حقل اختيار ذكي: يبدأ فارغاً بلا اسم افتراضي، يقبل الكتابة اليدوية،
    ويقترح الأسماء/الحسابات المتقاربة فور كتابة أول الحروف. إن لم يُطابق
    ما كُتبَ أي عنصر يُترك الاختيار فارغاً حتى لا تُلتقط قيمة خاطئة."""

    def __init__(self, placeholder="اكتب أول الحروف للبحث…"):
        super().__init__()
        self.setEditable(True)
        self.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.setMinimumWidth(200)
        # ══ العرض لا يتبع أطول عنصر ══
        # السياسة الافتراضية (AdjustToContentsOnFirstShow) تجعل عرض
        # القائمة بعرض أطول اسم فيها. وقوائم الحسابات تحوي أسماءً
        # طويلة («1602 — عميل: مؤسسة الشرق الأوسط للمجوهرات…»)، فتتمدّد
        # القائمة ويتمدّد معها الشريط ثم النافذة كلها أفقياً — وهو سبب
        # اتساع النظام عند فتح الشاشات. العرض الآن ثابت والنص الطويل
        # يُقصّ في العرض وحده بلا أي تأثير على الاختيار.
        self.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        try:
            self.setMinimumContentsLength(16)
            self.view().setTextElideMode(QtCore.Qt.ElideRight)
        except Exception:
            pass
        self.lineEdit().setPlaceholderText(placeholder)
        # 5.12.24: الاقتراح بمطابقةٍ عربية — «ا» تجد «أحمد» و«إبراهيم»،
        # و«ه» تجد «ة»، وكلماتٌ بأي ترتيب («الامل مؤسسة»). كان المكمّل
        # يطابق الحروف حرفاً بحرف، فمن كتب أول اسمٍ مهموز بلا همزة (كما
        # يكتب أكثر الناس) لم يظهر له شيء. التصفية هنا ونافذة المكمّل
        # تعرض ما صفّيناه كما هو.
        self._proxy = _ArabicFilter(self)
        self._proxy.setSourceModel(self.model())
        comp = QtWidgets.QCompleter(self)
        comp.setModel(self._proxy)
        comp.setCompletionMode(
            QtWidgets.QCompleter.UnfilteredPopupCompletion)
        comp.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        comp.setMaxVisibleItems(12)
        self.setCompleter(comp)
        self.lineEdit().textEdited.connect(self._typed)
        self.lineEdit().editingFinished.connect(self._resolve)

    def _typed(self, text):
        """مع كل حرف: تُصفّى الأسماء وتنفتح قائمة الاقتراح — من أول حرف."""
        try:
            self._proxy.set_query(text)
            c = self.completer()
            if c is None:
                return
            if str(text or "").strip() and self._proxy.rowCount() > 0:
                c.complete()
            else:
                c.popup().hide()
        except Exception:
            pass

    def setModel(self, model):
        """يُعيد ربط المكمّل بالنموذج الجديد.

        **الخلل السابق**: المكمّل يحتفظ بمرجع النموذج القديم عند
        `setModel`، فيتوقف اقتراح الأسماء عند أول حرف — وهو ما حدث
        بعد تحويل قوائم القيود إلى نموذج مشترك.
        """
        try:
            super().setModel(model)
        except AttributeError:
            pass          # بيئة اختبار بلا Qt حقيقي
        try:
            self._proxy.setSourceModel(model)
            c = self.completer()
            if c is not None:
                c.setModel(self._proxy)
                c.setCompletionColumn(0)
        except Exception:
            pass

    def _resolve(self):
        """يحوّل النص المكتوب إلى اختيار فعلي (مطابق ثم مُطبَّع ثم جزئي)."""
        txt = self.lineEdit().text().strip()
        if not txt:
            self.setCurrentIndex(-1)
            return
        if self.currentIndex() >= 0 and self.itemText(self.currentIndex()) == txt:
            return
        items = [self.itemText(i) for i in range(self.count())]
        for i, t in enumerate(items):
            if t == txt:
                self.setCurrentIndex(i)
                return
        n = _norm(txt)
        for i, t in enumerate(items):
            if _norm(t) == n:
                self.setCurrentIndex(i)
                return
        for i, t in enumerate(items):
            if n in _norm(t):
                self.setCurrentIndex(i)
                return
        words = n.split()
        for i, t in enumerate(items):        # كلماتٌ بأي ترتيب
            if words and all(w in _norm(t) for w in words):
                self.setCurrentIndex(i)
                return
        self.setCurrentIndex(-1)          # لا مطابقة — يبقى فارغاً
        self.lineEdit().clear()

    def currentData(self, role=QtCore.Qt.UserRole):
        idx = self.currentIndex()
        if idx < 0:
            return None
        return self.itemData(idx, role)

    def clear_selection(self):
        self.setCurrentIndex(-1)
        self.lineEdit().clear()


def search_combo(placeholder="اكتب أول الحروف للبحث…"):
    return SearchCombo(placeholder)


# ═══════════ التنقل بزر Enter وإضافة الأسطر آلياً ═══════════

class _EnterNav(QtCore.QObject):
    """ينقل مؤشر الكتابة للخانة التالية عند Enter؛ وعند آخر خانة ينفّذ
    on_last (إضافة سطر جديد) ثم يعيد التركيز لأول خانة للإدخال الفوري.

    **الحقول المركّبة**: القائمة المنسدلة القابلة للكتابة وحقلُ
    التاريخ ليسا حقلاً واحداً — لكلٍّ منهما حقلُ كتابةٍ داخلي هو
    الذي يتلقّى الضغط. ومرشّح الأحداث المركَّب على الأب لا يرى ما
    يصل ابنه، فكان Enter يبدو معطَّلاً في خانة الموديل والتاريخ
    ويعمل فيما عداهما. لذلك يُركَّب المرشّح على الاثنين معاً،
    ويُردّ الابن إلى أبيه بخريطةٍ صريحة.

    **تسليمُ آخر خانة**: `on_last` قد يُعيد widget — فيُنتقل إليه
    بدل العودة لأول خانة. وبه تتّصل السلاسل: رأسُ الشاشة يُسلّم
    لسطر الإدخال، وسطرُ الإدخال يضيف السطر ويعود لأوله.
    """

    def __init__(self, chain, on_last=None, parent=None, require=None,
                 within=None, back=None):
        super().__init__(parent)
        self.chain = list(chain)
        # 5.12.102: `within` — الظهور يُقاس إليها لا إلى الأب المباشر وحده:
        # خانةٌ داخل صندوقٍ مخفي (اسم العميل النقدي) ليست ظاهرةً ولو لم
        # تُخفَ هي. و`back` خانةٌ يُرجع إليها من أول السلسلة.
        self.within = within
        self.back = back
        self.on_last = on_last
        # خاناتٌ لا يُتجاوَز عنها بـEnter قبل أن تُملأ (الباركود):
        # {الخانة: دالةٌ تقول هل امتلأت}
        self.require = dict(require or {})
        self._owner = {}
        for i, w in enumerate(self.chain):
            w.installEventFilter(self)
            self._owner[w] = i
            for child in self._inner(w):
                child.installEventFilter(self)
                self._owner[child] = i

    @staticmethod
    def _inner(w):
        """حقولُ الكتابة الداخلية لحقلٍ مركّب — إن وُجدت."""
        out = []
        try:
            le = w.lineEdit() if hasattr(w, "lineEdit") else None
            if le is not None:
                out.append(le)
        except Exception:
            pass
        return out

    def _index(self, obj):
        i = self._owner.get(obj)
        if i is not None:
            return i
        try:
            return self.chain.index(obj)
        except ValueError:
            return None

    def _focus(self, w):
        w.setFocus(QtCore.Qt.OtherFocusReason)
        if hasattr(w, "selectAll"):
            w.selectAll()
        elif hasattr(w, "lineEdit") and w.lineEdit() is not None:
            w.lineEdit().selectAll()

    def _step(self, i, d):
        """الخانة التالية **الظاهرة** — تُتخطّى المخفيّة والمعطّلة.

        بعض الخانات تظهر بشرط (عيار الكسر مثلاً لا يظهر إلا لصندوق
        الكسر). والانتقال إلى خانةٍ مخفيّة لا يقع أصلاً، فكان
        المؤشر يبقى مكانه ويبدو Enter معطَّلاً في تلك الخانة بعينها.
        """
        j = i + d
        while 0 <= j < len(self.chain):
            w = self.chain[j]
            try:
                if w.isVisibleTo(w.parentWidget() or w) and w.isEnabled() \
                        and (self.within is None
                             or w.isVisibleTo(self.within)):
                    return j
            except Exception:
                return j
            j += d
        return None

    def eventFilter(self, obj, ev):
        if ev.type() != QtCore.QEvent.KeyPress:
            return False
        key = ev.key()

        # ══ التنقّل بالأسهم بين الخانات ══
        # الواجهة عربية (يمين ← يسار): السهم الأيسر يتقدّم للخانة
        # التالية والأيمن يرجع للسابقة — كاتجاه القراءة نفسه.
        # لا نعترض السهم إن كان المؤشر داخل نص ولم يبلغ طرفه، فيبقى
        # تحريك المؤشر داخل الحقل ممكناً.
        if key in (QtCore.Qt.Key_Left, QtCore.Qt.Key_Right):
            i = self._index(obj)
            if i is None:
                return False
            full = False
            le = obj if hasattr(obj, "cursorPosition") else (
                obj.lineEdit() if hasattr(obj, "lineEdit") else None)
            if le is not None and hasattr(le, "cursorPosition"):
                pos = le.cursorPosition()
                length = len(le.text() or "")
                # ══ النصّ كلّه محدَّد ⇒ المؤشر على الطرف ══
                # الانتقال إلى خانةٍ يحدّد محتواها كلّه (ليُكتب فوقه
                # مباشرة)، وموضع المؤشر حينها يختلف بين حقلٍ وآخر —
                # فكان السهم يبدو معطَّلاً في أول ضغطةٍ بعد الانتقال
                # ويعمل بعد الثانية. والتحديد الكامل يعني أن لا نصّ
                # يُتنقَّل داخله أصلاً، فالسهم للانتقال بين الخانات.
                sel = (le.selectedText() or "") if hasattr(
                    le, "selectedText") else ""
                full = bool(length and sel == (le.text() or ""))
                if not full:
                    if key == QtCore.Qt.Key_Left and pos < length:
                        return False      # ما زال داخل النص
                    if key == QtCore.Qt.Key_Right and pos > 0:
                        return False
            nxt = self._step(i, 1 if key == QtCore.Qt.Key_Left else -1)
            if nxt is not None:
                self._focus(self.chain[nxt])
                return True
            if key == QtCore.Qt.Key_Right and self.back is not None:
                w = self.back() if callable(self.back) else self.back
                if isinstance(w, QtWidgets.QWidget):
                    self._focus(w)
                    return True
            # طرف السلسلة والنص كله محدَّد: لا يُفكّ التحديد — وإلا صار
            # السهم التالي يمشي داخل الاسم حرفاً حرفاً بدل أن ينتقل
            return bool(self.within is not None and full)

        if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            i = self._index(obj)
            if i is None:
                return False
            # ══ خانةٌ إلزامية تُمسك المؤشر حتى تُملأ ══
            # Enter على باركودٍ فارغ كان ينقل للخانة التالية، فيكتب
            # المستخدم أوزاناً لسطرٍ بلا رقم ثم يُرفض عند الإضافة. الآن
            # يبقى المؤشر في مكانه حتى يُكتب الرقم — والضغطة تُبتلع
            # فلا تصل لما تحتها.
            gate = self.require.get(self.chain[i])
            if gate is not None:
                try:
                    if not gate():
                        return True
                except Exception:
                    pass
            nxt = self._step(i, 1)
            if nxt is not None:
                self._focus(self.chain[nxt])
            else:
                nxt = self.on_last() if self.on_last else None
                if isinstance(nxt, QtWidgets.QWidget):
                    self._focus(nxt)          # تسليمٌ لسلسلةٍ أخرى
                elif nxt is not False and self.chain:
                    self._focus(self.chain[0])
            return True
        return False


def _cell_widget_text(w):
    """نصّ ما في خلية الجدول من عنصر (خانة رقم، قائمة، تسمية)."""
    if w is None:
        return ""
    for attr in ("currentText", "text"):
        fn = getattr(w, attr, None)
        if callable(fn) and not isinstance(w, QtWidgets.QAbstractButton):
            try:
                return str(fn() or "")
            except Exception:
                return ""
    return ""


def view_snapshot(view, skip=()):
    """الجدول (أو الشجرة) **كما يظهر على الشاشة** — لطباعة ما يُرى (5.0.1).

    الأعمدة الظاهرة بعناوينها وعروضها، والأسطر الظاهرة وحدها بترتيبها
    الحالي (بعد بحث Ctrl+F والفرز والطيّ)، وصفوف الإجمالي معلَّمة.
    `skip` عناوين أعمدةٍ لا تُطبع (أزرار «معاينة» ونحوها)، والعمود بلا
    عنوانٍ لا يُطبع (عمود أزرار السطر)."""
    model = view.model()
    hh = view.header() if isinstance(view, QtWidgets.QTreeView) \
        else view.horizontalHeader()
    skip = {str(x).replace("\n", " ").strip() for x in skip}
    cols = []
    for vis in range(hh.count()):
        c = hh.logicalIndex(vis)
        if hh.isSectionHidden(c) or hh.sectionSize(c) <= 0:
            continue
        h = model.headerData(c, QtCore.Qt.Horizontal,
                             QtCore.Qt.DisplayRole)
        h = str(h or "").strip()
        if not h or h.replace("\n", " ").strip() in skip:
            continue
        cols.append((c, h, hh.sectionSize(c)))
    try:
        from ui.widgets.table_tools import TOTAL_ROLE
    except Exception:
        TOTAL_ROLE = None
    rows = []

    def _row(idx_of, depth=0):
        texts, num, total = [], [], False
        for c, _h, _w in cols:
            ix = idx_of(c)
            t = ix.data(QtCore.Qt.DisplayRole)
            if t in (None, ""):
                t = _cell_widget_text(view.indexWidget(ix))
            t = "" if t is None else str(t)
            if c == cols[0][0] and depth:
                t = "\u2003" * depth + t
            texts.append(t)
            al = ix.data(QtCore.Qt.TextAlignmentRole)
            try:
                num.append(bool(int(al or 0) & int(QtCore.Qt.AlignRight)))
            except Exception:
                num.append(False)
            if TOTAL_ROLE is not None and ix.data(TOTAL_ROLE):
                total = True
            f = ix.data(QtCore.Qt.FontRole)
            if f is not None and getattr(f, "bold", lambda: False)():
                total = True if c == cols[0][0] else total
        rows.append({"cells": texts, "num": num, "total": total})

    if isinstance(view, QtWidgets.QTreeView):
        def _walk(parent, depth):
            for r in range(model.rowCount(parent)):
                if view.isRowHidden(r, parent):
                    continue
                first = model.index(r, 0, parent)
                _row(lambda c, _r=r, _p=parent: model.index(_r, c, _p), depth)
                if model.rowCount(first) and view.isExpanded(first):
                    _walk(first, depth + 1)
        _walk(QtCore.QModelIndex(), 0)
    else:
        for r in range(model.rowCount()):
            if view.isRowHidden(r):
                continue
            _row(lambda c, _r=r: model.index(_r, c))
    total_w = sum(w for _c, _h, w in cols) or 1
    return {"headers": [h for _c, h, _w in cols],
            "widths": [round(100.0 * w / total_w, 1) for _c, _h, w in cols],
            "rows": rows}


def live_search(edit, fn, ms=240):
    """يربط خانة بحثٍ بدالّتها — والكتابة السريعة تُدمج في نداءٍ واحد (5.2.9).

    كانت خانات البحث تعيد تصفية الجدول (أو قراءة القاعدة) مع **كل حرف**:
    من يكتب «محمد» بسرعة ينتظر أربع إعادات بناءٍ متتابعة والحروف تتأخّر
    عن أصابعه — وعلى الجداول الكبيرة تتجمّد الواجهة. الآن يُنتظر أن تهدأ
    الكتابة (`ms`) ثم يُنفَّذ البحث مرةً واحدة بآخر نصّ؛ و«Enter» ينفّذه
    فوراً. والتغيير من الشيفرة (`setText` والخانة بلا تركيز) ينفَّذ في
    حينه كما كان، فلا يتغيّر شيءٌ على من يضبط النص برمجياً.

    `fn` تُنادى بالنص إن قبلت وسيطاً، وبلا وسائط إن لم تقبل."""
    import inspect
    try:
        ps = [p for p in inspect.signature(fn).parameters.values()
              if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD,
                            p.VAR_POSITIONAL)]
        takes_text = bool(ps)
    except (TypeError, ValueError):
        takes_text = True

    def run():
        try:
            if takes_text:
                fn(edit.text())
            else:
                fn()
        except RuntimeError:
            pass                      # الشاشة أُغلقت قبل أن يحين البحث

    timer = QtCore.QTimer(edit)
    timer.setSingleShot(True)
    timer.setInterval(int(ms))
    timer.timeout.connect(run)

    def changed(*_):
        if edit.hasFocus():
            timer.start()             # يكتب: يُنتظر أن يهدأ
        else:
            timer.stop()
            run()

    def now():
        if timer.isActive():
            timer.stop()
            run()

    edit.textChanged.connect(changed)
    try:
        edit.returnPressed.connect(now)
    except Exception:
        pass
    # مراجع تُبقي الدوالّ حيّة ما بقيت الخانة
    edit._live_search = (timer, changed, now, run)
    return timer


def guard_click(fn, gap=0.7):
    """نقرٌ متلاحق على جدولٍ لا يكرّر عملاً ثقيلاً (5.0).

    **الشكوى**: «عند النقر كثيراً بسرعة في الجدول يظهر لا يستجيب». النقرة
    المزدوجة تفتح كشفاً أو معاينةً أو نافذة — ثانيةٌ أو اثنتان على خيط
    الواجهة. وما نُقر أثناءها يصطفّ في ويندوز ويُسلَّم بعدها دفعةً
    واحدة، فيُفتح الشيء نفسه مرةً ثانية وثالثة والنافذة بيضاء.

    هنا: لا يُنفَّذ النداء وسابقه جارٍ، ولا قبل مضيّ `gap` ثانية على
    انتهائه — فالنقرات المتراكمة تسقط والمقصودة تُنفَّذ مرة. ويُمرَّر من
    معطيات الإشارة ما تقبله الدالة فقط، كما يفعل Qt."""
    import inspect
    import time as _time
    try:
        ps = list(inspect.signature(fn).parameters.values())
        var = any(p.kind == p.VAR_POSITIONAL for p in ps)
        n = sum(1 for p in ps if p.kind in (p.POSITIONAL_ONLY,
                                             p.POSITIONAL_OR_KEYWORD))
    except (TypeError, ValueError):
        var, n = True, 0
    st = {"busy": False, "end": 0.0}

    def _run(*args):
        if st["busy"] or _time.monotonic() - st["end"] < gap:
            return None
        st["busy"] = True
        try:
            return fn(*(args if var else args[:n]))
        finally:
            st["busy"] = False
            st["end"] = _time.monotonic()
    return _run


def enter_chain(widget_owner, widgets, on_last=None, require=None,
                within=None, back=None):
    """يفعّل تسلسل Enter على قائمة حقول. يُحفظ المرجع على الشاشة نفسها
    حتى لا يُلتقط بواسطة جامع المهملات.

    `on_last` يُعيد widget ⇒ ينتقل إليه المؤشر (تسليمٌ بين السلاسل)،
    أو `False` ⇒ يبقى مكانه، أو لا شيء ⇒ يعود لأول خانة.
    `require` = {خانة: دالة} — لا يتقدّم Enter من الخانة ما لم تُعِد
    دالتها صدقاً (خانةٌ إلزامية كالباركود).
    `within` الشاشة التي يُقاس إليها ظهور الخانات، و`back` خانةٌ (أو دالة)
    يُرجع إليها بالسهم الأيمن من أول السلسلة.
    """
    nav = _EnterNav(widgets, on_last, widget_owner, require=require,
                    within=within, back=back)
    if not hasattr(widget_owner, "_enter_navs"):
        widget_owner._enter_navs = []
    widget_owner._enter_navs.append(nav)
    return nav


def enter_saves(dlg, btn, first=None):
    """Enter في نافذة إضافةٍ = زرّ الحفظ (`btn`) — لا أولَ زرٍّ فيها.

    5.12.102: `QDialog` يجعل أول زرٍّ في ترتيب النافذة هو الذي يضغطه Enter،
    فكان Enter في «حساب جديد» يفتح «+ نوع جديد» بدل أن يحفظ الحساب.
    `first` الخانة التي يبدأ منها المؤشر (الاسم)."""
    for b in dlg.findChildren(QtWidgets.QPushButton):
        b.setAutoDefault(False)
        b.setDefault(False)
    btn.setAutoDefault(True)
    btn.setDefault(True)
    if first is not None:
        first.setFocus(QtCore.Qt.OtherFocusReason)


def _as_date_str(v):
    """تاريخٌ من خانة تاريخ أو QDate أو date أو نص ← «YYYY-MM-DD» (أو "")
    — بأرقامٍ إنجليزية دائماً (`qdstr`)."""
    try:
        if v is None:
            return ""
        if isinstance(v, QtWidgets.QDateEdit):
            return dstr(v)
        if isinstance(v, QtCore.QDate):
            return qdstr(v)
        if hasattr(v, "isoformat"):
            return v.isoformat()[:10]
        return str(v)[:10]
    except Exception:
        return ""


def confirm_doc_date(parent, doc_date):
    """5.2.7: تاريخ المستند غير تاريخ النظام ← تنبيهٌ صريح قبل الترحيل.

    مستندٌ بتاريخ أمس أو الشهر الماضي قد يكون مقصوداً (فاتورةٌ تأخّر
    تسجيلها) وقد يكون خطأً لم يُنتبه له (خانة التاريخ بقيت على يومٍ قديم).
    فلا يُرحَّل بصمت: يظهر التنبيه بالتاريخين والفرق بينهما، و«موافق»
    يرحّله كما هو. والمستندات المرحّلة بتاريخٍ مغاير تُعرض في «سلامة
    السجل». يعيد True إن طابق التاريخُ اليوم أو وافق المستخدم."""
    import datetime as _dt
    d = _as_date_str(doc_date)
    today = _dt.date.today()
    if not d or d == today.isoformat():
        return True
    try:
        n = (_dt.date.fromisoformat(d) - today).days
    except ValueError:
        return True
    k = abs(n)
    span = ("يومٌ واحد" if k == 1 else "يومان" if k == 2
            else f"{k} أيام" if 3 <= k <= 10 else f"{k} يوماً")
    rel = f"قبل اليوم بـ{span}" if n < 0 else f"بعد اليوم بـ{span}"
    return kit.message(
        parent, "تاريخ العملية يختلف عن تاريخ النظام",
        "⚠ تنبيه التاريخ", "warning",
        buttons=(("ok", "✔ موافق — بهذا التاريخ", "primary"),
                 ("cancel", "إلغاء — أعدّل التاريخ", "secondary")),
        detail=(f"تاريخ العملية: {d}\n"
                f"تاريخ النظام اليوم: {today.isoformat()}\n"
                f"الفرق: {rel}\n\n"
                "إن كان مقصوداً اضغط «موافق» فتُرحَّل بتاريخها. وإن كان"
                " خطأً فاضغط «إلغاء» وعدّل خانة التاريخ."),
        default="cancel") == "ok"


def confirm_post(parent, summary, doc_date=None):
    """تأكيد صريح قبل ترحيل أي عملية محاسبية.

    الترحيل يُحدث أثراً في الحسابات ولا يُلغى إلا بقيد عكسي، فيستحق
    تأكيداً واعياً — كما في أنظمة ERP الكبيرة.

    5.2.7: وقبله تنبيه التاريخ إن خالف تاريخ النظام (`confirm_doc_date`)
    — بالتاريخ المُمرَّر، أو بخانة «التاريخ» في الشاشة نفسها (`date`).
    """
    if doc_date is None:
        w = getattr(parent, "date", None)
        doc_date = w if isinstance(w, QtWidgets.QDateEdit) else None
    if doc_date is not None and not confirm_doc_date(parent, doc_date):
        return False
    return kit.message(
        parent, "هل تريد ترحيل هذه العملية؟", "تأكيد الترحيل", "question",
        buttons=(("post", "✔ ترحيل", "primary"),
                 ("cancel", "إلغاء", "secondary")),
        detail=summary, default="cancel") == "post"


def posted(parent, message, doc_type=None, doc_id=None,
           editing=False, **print_kw):
    """يؤكّد الترحيل ثم يعرض خيار الطباعة/المعاينة.

    تُستدعى بعد كل عملية ترحيل (بيع · مرتجع · قبض · صرف · توريد ·
    صب · تسكير · قيد يومي · مشتريات) فتوحّد التجربة: رسالة تأكيد
    واضحة، ثم سؤال عن الطباعة بدل البحث عن المستند لاحقاً.

    5.12.115 (بطلب صاحب النظام): و**بعد التعديل** كذلك (`editing`) —
    «👁 معاينة وطباعة» للسند بعد تعديله، كما بعد ترحيله أول مرة.
    """
    # تنبيه حدّ الائتمان يظهر مع رسالة الترحيل نفسها — لا في شاشة
    # أخرى ولا بعد أسابيع. الموضع واحد لكل الشاشات لأنها كلها تمرّ
    # من هنا بعد الترحيل. (وكان معه تنبيه الرصيد السالب فأُلغي.)
    warns = []
    for mod in ("credit_guard",):
        try:
            m = __import__(f"services.{mod}", fromlist=["x"])
            t = m.take_warning()
            if t:
                warns.append(t)
        except Exception:
            pass
    warn_txt = "\n\n".join(warns)
    if warn_txt:
        message = f"{message}\n\n{warn_txt}"

    kind = "warning" if warn_txt else "success"
    if not (doc_type and doc_id):
        kit.message(parent, message,
                    "تم حفظ التعديل" if editing else "تم الترحيل", kind)
        return None

    # نضمن جاهزية وحدة الطباعة **قبل** عرض المربع، بمهلة قصيرة
    # فلا يتجمّد النظام إن لم تكتمل بعد.
    try:
        from services import preload
        preload.ensure(timeout=0.2)
    except Exception:
        pass
    clicked = kit.message(
        parent, message, "تم حفظ التعديل" if editing else "تم الترحيل", kind,
        buttons=(("preview", "👁 معاينة وطباعة", "primary"),
                 ("print", "🖨 طباعة مباشرة", "secondary"),
                 ("later", "لاحقاً", "secondary")),
        detail=("هل تريد معاينة المستند بعد تعديله أو طباعته؟" if editing
                else "هل تريد طباعة المستند أو معاينته؟"), default="later")
    try:
        from services import print_manager
        if clicked == "preview":
            # المعاينة مؤجَّلة لدورة أحداث لاحقة: يُغلق مربع الحوار
            # أولاً فيرى المستخدم أن العملية تمّت، ثم يُفتح المستند.
            QtCore.QTimer.singleShot(
                0, lambda: print_manager.preview_document(
                    parent, doc_type, doc_id, **print_kw))
            return "preview"
        if clicked == "print":
            print_manager.print_document(parent, doc_type, doc_id,
                                         **print_kw)
            return "print"
    except Exception as e:
        err(parent, f"تعذّرت الطباعة: {e}")
    return None


def show_model_image(parent, model_no):
    """يعرض صورة الموديل في نافذة — من أي شاشة.

    الصورة **وصفية بحتة** بلا أثر محاسبي. كانت متاحة من شاشة دليل
    الموديلات وحدها، فمن يبيع أو يرتجع لا يرى شكل الموديل إلا بترك
    شاشته والبحث فيه. هذه الدالة تجعل العرض متاحاً حيثما ظهر رقم
    الموديل، بتطبيق واحد لا بنسختين تتباعدان.
    """
    from PyQt5 import QtGui
    from models import models_catalog as mc

    no = (str(model_no or "").strip().lstrip("🖼").strip())
    if not no or no == "—":
        raise ValueError("لا يوجد رقم موديل لهذا السطر")
    p = mc.image_path(no)
    if p is None:
        raise ValueError(
            f"لا توجد صورة محفوظة للموديل {no}.\n\n"
            "تُضاف الصور من شاشة «دليل الموديلات».")
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle(f"صورة الموديل {no}")
    lbl = QtWidgets.QLabel()
    lbl.setAlignment(QtCore.Qt.AlignCenter)
    lbl.setMinimumSize(320, 240)

    def _show(path):
        # 5.12.46: الصورة تُقرأ **بحجم العرض** مباشرةً (QImageReader يصغّرها
        # أثناء فكّ الضغط) — كانت تُحمَّل كاملةً (صور الكاميرا 12 ميجابكسل)
        # ثم تُصغَّر: 3.6 ثانية تجمّد على جهازٍ ذاكرته شبه ممتلئة
        pix = QtGui.QPixmap()
        try:
            rd = QtGui.QImageReader(str(path))
            rd.setAutoTransform(True)
            sz = rd.size()
            if sz.isValid() and (sz.width() > 900 or sz.height() > 700):
                rd.setScaledSize(sz.scaled(900, 700,
                                           QtCore.Qt.KeepAspectRatio))
            img = rd.read()
            if not img.isNull():
                pix = QtGui.QPixmap.fromImage(img)
        except Exception:
            pix = QtGui.QPixmap()
        if pix.isNull():
            pix = QtGui.QPixmap(str(path))
            try:
                if pix.width() > 900 or pix.height() > 700:
                    pix = pix.scaled(900, 700, QtCore.Qt.KeepAspectRatio,
                                     QtCore.Qt.SmoothTransformation)
            except Exception:
                pass
        lbl.setPixmap(pix)

    lay = QtWidgets.QVBoxLayout(dlg)
    # 4.62: صورةٌ أُزيلت خلفيتها تُعرض بخيارين — بدونها أو بخلفيتها
    orig = mc.original_path(no)
    if orig is not None:
        choice = photo_bg_choice(dlg)
        dlg._bg_choice = choice

        def _flip(*_, save=True):
            _show(orig if choice.with_bg() else p)
            if save:
                choice.remember()
        choice.cut_btn.toggled.connect(_flip)
        lay.addWidget(choice)
        _flip(save=False)
    else:
        _show(p)
    btn = kit.PushButton("إغلاق")
    btn.clicked.connect(dlg.accept)
    lay.addWidget(lbl, 1)
    lay.addWidget(btn)
    dlg._img_label = lbl
    dlg.exec_()
    return True


def photo_bg_choice(parent=None):
    """خياران لصور الموديلات عند المعاينة (4.62): بدون خلفية · بخلفيتها.

    «بدون خلفية» الصورة الشفافة المقصوصة على القطعة، و«بخلفيتها» الأصل
    كما التُقط (لما أُزيلت خلفيته). والاختيار الأخير يُحفظ فيعود.
    يعيد عنصراً فيه `with_bg()` و`remember(user)`.
    """
    w = QtWidgets.QWidget(parent)
    lay = QtWidgets.QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    cut = kit.RadioButton("بدون خلفية (شفافة)")
    org = kit.RadioButton("بخلفيتها الأصلية")
    grp = QtWidgets.QButtonGroup(w)
    grp.addButton(cut)
    grp.addButton(org)
    lay.addWidget(cut)
    lay.addWidget(org)
    lay.addStretch(1)
    (org if str(load_pref("models.photos_bg", "cut")) == "orig"
     else cut).setChecked(True)
    w.cut_btn, w.org_btn, w._grp = cut, org, grp
    w.with_bg = org.isChecked
    w.remember = lambda user=None: save_pref(
        "models.photos_bg", "orig" if org.isChecked() else "cut", user)
    return w


# ══════════════════════════════════════════════════════════════════
#  5.12.52: إضافة الصورة من حيث يُرى غيابها — لا من «دليل الموديلات» وحده
# ══════════════════════════════════════════════════════════════════

IMAGE_FILTER = "صور (*.png *.jpg *.jpeg *.webp *.bmp)"


def pick_image_file(parent, title="اختر صورة"):
    """مسار صورةٍ يختارها المستخدم — أو "" إن تراجع.

    5.12.68: خياران — من ملفات الجهاز، أو تصويرها بالجوال برمز QR
    (`ui.widgets.phone_capture_dialog`)."""
    from ui.widgets.phone_capture_dialog import choose_image
    return choose_image(parent, title)


def add_model_photo(parent, model_no, username="admin", path=None):
    """يضيف صورةً للموديل من أي شاشة — تُحفظ في «دليل الموديلات» فتظهر
    حيث ظهر رقمه (الفواتير · الدليل · رابط المدير). وتُحسَّن كما تُحسَّن
    صور الدليل (الأصل محفوظ). يعيد True إن أُضيفت."""
    from models import models_catalog as mc
    no = str(model_no or "").strip().lstrip("🖼").strip()
    if not no or no == "—":
        raise ValueError("لا يوجد رقم موديل لهذا السطر")
    path = path or pick_image_file(parent, f"اختر صورة الموديل {no}")
    if not path:
        return False
    mc.set_image(no, path, username)
    try:
        with busy(parent, "جارٍ تحسين الصورة…", stage="تحسين صورة"):
            mc.enhance_image(no)
    except Exception:                            # noqa: BLE001
        pass                     # تبقى كما أُضيفت — وتُضبط من الدليل
    return True


def view_or_add_model_image(parent, model_no, username="admin"):
    """صورة الموديل إن وُجدت — وإلا عرضُ إضافتها له الآن (5.12.52).

    يعيد True إن أُضيفت صورةٌ جديدة (فيُحدِّث المستدعي مصغّراته)."""
    from models import models_catalog as mc
    no = str(model_no or "").strip().lstrip("🖼").strip()
    if no and no != "—" and mc.image_path(no) is None:
        if not ask(parent, f"لا توجد صورة للموديل {no}.\n\nإضافة صورةٍ له "
                           "الآن؟ تُحفظ في «دليل الموديلات» فتظهر في "
                           "الفواتير وكل الشاشات.", "صورة الموديل"):
            return False
        if not add_model_photo(parent, no, username):
            return False
        show_model_image(parent, no)
        return True
    show_model_image(parent, no)
    return False


def show_image_file(parent, path, title="الصورة", actions=()):
    """نافذة صورةٍ من ملف (صورة سطر الفاتورة) — بأزرارٍ اختيارية.

    `actions`: [(النص، المفتاح)] — يعيد مفتاح الزر المضغوط أو None."""
    from PyQt5 import QtGui
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle(title)
    lay = QtWidgets.QVBoxLayout(dlg)
    lbl = QtWidgets.QLabel()
    lbl.setAlignment(QtCore.Qt.AlignCenter)
    lbl.setMinimumSize(320, 240)
    pix = QtGui.QPixmap()
    try:
        rd = QtGui.QImageReader(str(path))
        rd.setAutoTransform(True)
        sz = rd.size()
        if sz.isValid() and (sz.width() > 900 or sz.height() > 700):
            rd.setScaledSize(sz.scaled(900, 700, QtCore.Qt.KeepAspectRatio))
        img = rd.read()
        if not img.isNull():
            pix = QtGui.QPixmap.fromImage(img)
    except Exception:                            # noqa: BLE001
        pix = QtGui.QPixmap()
    if pix.isNull():
        lbl.setText("تعذّر عرض الصورة")
    else:
        lbl.setPixmap(pix)
    lay.addWidget(lbl, 1)
    row = QtWidgets.QHBoxLayout()
    dlg._choice = None

    def _pick(key):
        dlg._choice = key
        dlg.accept()
    for text, key in actions or ():
        b = kit.PushButton(text)
        b.clicked.connect(lambda _=False, k=key: _pick(k))
        row.addWidget(b)
    row.addStretch(1)
    close = kit.PushButton("إغلاق")
    close.clicked.connect(dlg.reject)
    row.addWidget(close)
    lay.addLayout(row)
    dlg._img_label = lbl
    dlg.exec_()
    return dlg._choice


# ══════════════════════════════════════════════════════════════════
#  5.12.7: نافذة «طباعة صور الموديلات» قبل كل طباعة صور — في أي شاشة
# ------------------------------------------------------------------
#  الموديلات التي عددها كذا فأكثر · عدد الصور في الصفحة (وتُعرض الشبكة)
#  · الصور بخلفيتها أو بدونها — ثم «معاينة وطباعة». والاختيار يُحفظ
#  لكل ورقةٍ وحدها فيعود كما تُرك.
# ══════════════════════════════════════════════════════════════════

# النوع ← (اسم الورقة، صورٌ في الصفحة افتراضاً، ما تحت الصورة، رأس الورقة ملم)
PHOTO_SHEETS = {
    "invoice_models": ("صور موديلات الفاتورة", 6,
                       "عدد أطقمه واسمه وأرقام باركودها بأوزانها", 28.0),
    "set_purchase_models": ("صور موديلات المستند", 6,
                            "عدد أطقمه واسمه وأرقام باركودها بأوزانها",
                            28.0),
    "supply_models": ("صور موديلات دفعة التوريد", 6,
                      "عدد أطقمه واسمه وأرقام باركودها بأوزانها", 28.0),
    "invoices_models_combined": ("صور الموديلات مجمّعة", 6,
                                 "عدد أطقمه واسمه وأرقام باركودها بأوزانها",
                                 28.0),
    "panel_photos": ("صور موديلات اللوحة", 4,
                     "اسم الموديل وعدد قطعه وأرقام باركودها بأوزانها", 22.0),
    "dossier_models": ("صور موديلات الجهة", 4,
                       "اسم الموديل وعدد قطعه وأرقام باركودها وحركتها", 18.0),
    "sales_sets": ("صور أطقم المبيعات", 4,
                   "اسم الموديل وأطقمه وأين صار كلٌّ منها", 18.0),
    "models_received_photos": ("صور الوارد من التصنيع", 4,
                               "اسم الموديل وعدد قطعه ومع من هي", 18.0),
}


def _exec_photo_dialog(dlg):
    """تنفيذ النافذة — منفصلٌ ليُستبدل في الفحوص."""
    return dlg.exec_()


def ask_photo_print(parent, user=None, *, key="photos",
                    title="طباعة صور الموديلات", sheet="",
                    min_default=1, per_default=4,
                    caption="اسم الموديل وعدد قطعه", header_mm=None,
                    min_pref=None, per_pref=None, show_min=True,
                    per_max=60, describe=None):
    """نافذة خيارات طباعة الصور (5.12.7) — تعيد
    {"min_count", "per_page", "with_bg"} أو None إن أُلغيت.

    `header_mm=None` شبكة ورقة الدليل (صورة وتعليقٌ قصير)؛ وغيرها ورقةٌ
    ببطاقات فيها جدول — فتُعرض الخانة بعرضها وارتفاعها. و`describe(العدد)`
    نصّ مقاس الصورة لورقةٍ ليست شبكة (كشف ربحية الموديلات).
    """
    from services.print_manager import photo_grid
    uname = (user or {}).get("username") if isinstance(user, dict) else None
    min_pref = min_pref or f"{key}.min"
    per_pref = per_pref or f"{key}.per_page"
    dlg = QtWidgets.QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.setMinimumWidth(400)
    bgc = photo_bg_choice(dlg)
    mn = kit.SpinBox()
    mn.setRange(1, 999)
    per = kit.SpinBox()
    per.setRange(1, per_max)
    try:
        mn.setValue(int(load_pref(min_pref, str(min_default)) or min_default))
    except Exception:
        mn.setValue(min_default)
    try:
        per.setValue(int(load_pref(per_pref, str(per_default))
                         or per_default))
    except Exception:
        per.setValue(per_default)
    grid = QtWidgets.QLabel()
    grid.setObjectName("cardSub")
    grid.setWordWrap(True)

    def _grid(v):
        if describe is not None:
            grid.setText(describe(v))
        elif header_mm is None:
            c, r, cw, ch = photo_grid(v)
            grid.setText(f"الصفحة: {c} × {r} — كل صورة نحو "
                         f"{min(cw, ch - 14):.0f} ملم، وتحتها {caption}")
        else:
            c, r, cw, ch = photo_grid(v, height_mm=258.0 - header_mm)
            grid.setText(f"الصفحة: {c} × {r} — كل خانة نحو {cw:.0f} × "
                         f"{ch:.0f} ملم: الصورة وتحتها {caption}")
    per.valueChanged.connect(_grid)
    _grid(per.value())
    box = QtWidgets.QDialogButtonBox(
        QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
    box.button(QtWidgets.QDialogButtonBox.Ok).setText("معاينة وطباعة")
    box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
    box.accepted.connect(dlg.accept)
    box.rejected.connect(dlg.reject)
    f = QtWidgets.QFormLayout(dlg)
    if sheet:
        head = QtWidgets.QLabel(sheet)
        head.setObjectName("cardTitle")
        f.addRow(head)
    if show_min:
        f.addRow("الموديلات التي عددها (قطعة فأكثر):", mn)
    f.addRow("عدد الصور في الصفحة:", per)
    f.addRow(grid)
    f.addRow("الصور:", bgc)
    f.addRow(box)
    dlg._bg_choice, dlg._min, dlg._per, dlg._grid = bgc, mn, per, grid
    try:
        parent._photo_dlg = dlg
    except Exception:
        pass
    if _exec_photo_dialog(dlg) != QtWidgets.QDialog.Accepted:
        return None
    bgc.remember(uname)
    if show_min:
        save_pref(min_pref, str(mn.value()), uname)
    save_pref(per_pref, str(per.value()), uname)
    return {"min_count": mn.value() if show_min else 1,
            "per_page": per.value(), "with_bg": bool(bgc.with_bg())}


def preview_photos(parent, doc_type, doc_id, **kw):
    """كل طباعة صور موديلات تمرّ من هنا (5.12.7): نافذة الخيارات أولاً،
    ثم المعاينة والطباعة بها. تعيد False إن أُلغيت."""
    sheet, per_def, cap, hdr = PHOTO_SHEETS.get(
        doc_type, ("", 4, "اسم الموديل وعدد قطعه", None))
    opts = ask_photo_print(parent, getattr(parent, "user", None),
                           key=f"photos.{doc_type}", sheet=sheet,
                           per_default=per_def, caption=cap, header_mm=hdr)
    if not opts:
        return False
    from services import print_manager
    kw.update(opts)
    print_manager.preview_document(parent, doc_type, doc_id, **kw)
    return True


def has_model_image(model_no):
    """هل للموديل صورة محفوظة؟ — لوسم الخلية القابلة للنقر."""
    try:
        from models import models_catalog as mc
        no = str(model_no or "").strip()
        return bool(no and no != "—" and mc.image_path(no) is not None)
    except Exception:
        return False


# ══════════════════════════════════════════════════════════════════
#  تفضيلات العرض — تُحفظ في قاعدة بيانات المصنع نفسها
# ------------------------------------------------------------------
#  تُخزَّن في `app_settings` لا في ملف على الجهاز: فالتفضيل يتبع بيانات
#  المصنع أينما فُتحت، ويبقى بعد إعادة بناء التطبيق (وهو ما يجري هنا
#  كل تحديث). وهي تفضيلات **عرض** محضة لا تمسّ قيداً.
# ══════════════════════════════════════════════════════════════════

# 5.3.6: ذاكرةٌ للتفضيلات — كان التنقّل بين الشاشات يقرأ القاعدة مئات
# المرات (589 قراءة في جولةٍ واحدة) لتفضيلاتٍ لا تتغيّر إلا بيد المستخدم
_PREFS = {"db": None, "vals": {}}
_MISSING = object()


def _prefs():
    import config
    try:
        from database.database import _WRITES
        w = _WRITES[0]
    except Exception:
        w = None
    key = (str(getattr(config, "DB_PATH", "")), w)
    # مصنعٌ آخر، أو كتابةٌ حقيقية (قد تمسّ تفضيلاً من غير هذا الباب): من جديد
    if _PREFS["db"] != key:
        _PREFS["db"], _PREFS["vals"] = key, {}
    return _PREFS["vals"]


def load_pref(key, default=""):
    """يقرأ تفضيل عرض. لا يُفشل الشاشة أبداً — يعود بالافتراضي."""
    vals = _prefs()
    v = vals.get(key, _MISSING)
    if v is _MISSING:
        try:
            from database.database import db
            from models import fiscal
            with db(readonly=True) as conn:
                v = fiscal.get_setting(conn, key, None)
        except Exception:
            return default
        vals[key] = v
    return v or default


def save_pref(key, value, username=None):
    """يحفظ تفضيل عرض. الفشل لا يمنع المستخدم من متابعة عمله.

    لا كتابة إن لم يتغيّر — ولا تُعدّ تغيّراً في البيانات (5.3.6)."""
    vals = _prefs()
    if vals.get(key, _MISSING) == value:
        return True
    try:
        from database.database import db, quiet_writes
        from models import fiscal
        with quiet_writes(), db() as conn:
            fiscal.set_setting(conn, key, value, username)
        vals[key] = value
        return True
    except Exception:
        vals.pop(key, None)
        return False


def karat_combo(pref_key=None, width=112):
    """قائمة اختيار العيار (18 · 21 · 22 · 24).

    القيد كله بمكافئ عيار 18 — وهذا لا يتغيّر. لكن العميل قد يُحوَّل
    حسابه إلى 21 أو 22 أو 24، فيريد قراءة الكشف نفسه بعياره. الاختيار
    **عرضٌ محض**: نفس الأرقام مقسومة على العيار، والقيد لا يُمسّ.

    `pref_key` يجعل آخر اختيار يُحفظ فيُستعاد عند العودة للشاشة.
    """
    cb = kit.ComboBox()
    cb.setMaximumWidth(width)
    cb.setToolTip("عيار عرض الأوزان — القيد يبقى بمكافئ عيار 18")
    for k in (18, 21, 22, 24):
        cb.addItem(f"عيار {k}", k)
    # بلا مفتاح تفضيل: يتبع عيار المصنع المختار من الشريط العلوي،
    # ويبقى تغييره هنا معاينةً مؤقتة لهذه الشاشة وحدها.
    default = 18
    if pref_key:
        try:
            default = int(str(load_pref(pref_key, "18")).strip() or 18)
        except (TypeError, ValueError):
            default = 18
    else:
        try:
            from services import karat_view
            default = karat_view.active()
        except Exception:
            default = 18
    idx = cb.findData(default)
    if idx >= 0:
        cb.setCurrentIndex(idx)
    return cb


# ══════════════════════════════════════════════════════════════════
#  مؤشر الانشغال ورصد البطء
# ══════════════════════════════════════════════════════════════════

SLOW_SECONDS = 1.5


@contextlib.contextmanager
def busy(parent=None, text="جارٍ التنفيذ…", stage="", slow=SLOW_SECONDS):
    """يُظهر انشغال النظام أثناء عملية قد تطول، ويسجّل بطأها.

    **المشكلة**: عملية تستغرق ثانيتين على خيط الواجهة تجعل ويندوز
    يعلن «لا يستجيب» ويرسم النافذة سوداء — فيظن المستخدم أن النظام
    تعطّل، وقد يضغط ثانيةً فيكرّر العملية.

    هنا ثلاثة أشياء معاً:
    · مؤشر الانتظار يظهر فوراً، ودورة رسم واحدة قبل العمل حتى تُرسم
      النافذة كاملةً بدل أن تُترك سوداء.
    · النافذة تُعطَّل أثناء العمل فلا يُقبل ضغطٌ مكرّر ينتج عملية
      ثانية.
    · ما تجاوز الحد يُسجَّل في `system_errors.log` باسم مرحلته وزمنها
      — فالشكوى تصير دليلاً يُقرأ بدل تخمين.
    """
    app = QtWidgets.QApplication.instance()
    t0 = time.time()
    try:
        if app is not None:
            app.setOverrideCursor(QtGui.QCursor(QtCore.Qt.WaitCursor))
            app.processEvents()
        if parent is not None:
            try:
                parent.setEnabled(False)
                app and app.processEvents()
            except Exception:
                pass
        yield
    finally:
        if parent is not None:
            try:
                parent.setEnabled(True)
            except Exception:
                pass
        if app is not None:
            try:
                app.restoreOverrideCursor()
            except Exception:
                pass
        took = time.time() - t0
        if took > slow:
            try:
                from services import health
                health.log_slow(stage or text, took)
            except Exception:
                pass


def cloud_call(fn, parent=None, text="جارٍ الاتصال بالسحابة…", timeout=45):
    """نداء السحابة في خيطٍ جانبي والواجهة حيّة (5.11) — يعيد نتيجته أو يرفع
    خطأه كما لو نُفّذ مباشرة. كان يُنفَّذ على خيط الواجهة فيتجمّد البرنامج
    («لا يستجيب») طوال انتظار الإنترنت."""
    ok, res, e = run_bg(fn, parent, text, timeout=timeout)
    if e is not None:
        raise e
    if not ok:
        raise TimeoutError("السحابة لا تردّ الآن — تحقّق من الإنترنت وحاول بعد قليل")
    return res


def run_bg(fn, parent=None, text="جارٍ التنفيذ…", stage="", timeout=None,
           slow=SLOW_SECONDS):
    """ينفّذ عملاً بطيئاً في خيطٍ جانبي **والواجهة حيّة**.

    **الفرق عن `busy`**: `busy` يُظهر مؤشر انتظارٍ ثم ينفّذ العمل على
    خيط الواجهة نفسه. فما دام العمل جارياً لا تعالج الواجهة حدثاً
    واحداً: لا تُرسم النافذة فتبقى سوداء، ويُعلن ويندوز «لا يستجيب».
    مقبولٌ لاستعلامٍ في جزء من ثانية، وغيرُ مقبولٍ لنداء **شبكة**:
    رفعُ صفحة فاتورة قد يستغرق عشر ثوانٍ على اتصالٍ بطيء — وهي عشر
    ثوانٍ يرى فيها المستخدم شاشةً سوداء بعد كل ترحيل.

    هنا يجري العمل في خيطٍ جانبي، وتُدار حلقةُ الأحداث أثناءه فتُرسم
    النافذة ويبقى النظام حيّاً. وتُستبعَد أحداث **إدخال المستخدم**
    من الحلقة: الضغط أثناء العمل لا يُنفَّذ ولا يُصطفّ ليُنفَّذ بعده
    على شاشةٍ تغيّرت — وهو ما يُشتكى منه بـ«نقرتُ في مكان خاطئ».

    تُرجع `(تمّ, النتيجة, الخطأ)`. و`timeout` سقفُ الانتظار: بعده
    يُترك العمل يُكمل في الخلفية وتعود الدالة بـ`تمّ=False` — فلا
    يُحبس المستخدم خلف شبكةٍ لا تستجيب.

    ملاحظة: `fn` يعمل على خيطٍ آخر، فلا يلمس أي widget. اتصال قاعدة
    البيانات محليٌّ لكل خيط (`database.db`) فالكتابة منه سليمة.
    """
    import threading
    box = {"done": False, "res": None, "err": None}

    def work():
        try:
            box["res"] = fn()
        except Exception as e:                  # الخطأ يُنقل لا يُبتلع
            box["err"] = e
        finally:
            box["done"] = True

    app = QtWidgets.QApplication.instance()
    t0 = time.time()
    th = threading.Thread(target=work, daemon=True, name="run_bg")
    th.start()
    if app is None:                             # بلا واجهة (أدوات الفحص)
        th.join(timeout)
        return box["done"], box["res"], box["err"]

    app.setOverrideCursor(QtGui.QCursor(QtCore.Qt.WaitCursor))
    if parent is not None:
        try:
            parent.setEnabled(False)
        except Exception:
            pass
    # بطاقة «جارٍ التنفيذ…» بدائرةٍ دوّارة إن طال العمل (4.69)
    tip = kit.busy_tip(parent, text)
    try:
        while not box["done"]:
            if timeout is not None and time.time() - t0 > timeout:
                break
            # بلا أحداث إدخال: الواجهة تُرسم ولا يُنفَّذ ضغطٌ عارض
            app.processEvents(QtCore.QEventLoop.ExcludeUserInputEvents, 40)
            th.join(0.02)
            tip.tick((time.time() - t0) * 1000)
    finally:
        tip.done(box["done"] and box["err"] is None)
        if parent is not None:
            try:
                parent.setEnabled(True)
            except Exception:
                pass
        try:
            app.restoreOverrideCursor()
        except Exception:
            pass
        took = time.time() - t0
        if took > slow:
            try:
                from services import health
                health.log_slow(stage or text, took)
            except Exception:
                pass
    return box["done"], box["res"], box["err"]
