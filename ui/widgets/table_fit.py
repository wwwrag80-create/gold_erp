# -*- coding: utf-8 -*-
"""تحجيم الجداول المتجاوب — حل موحّد لكل شاشات النظام.

**المشكلة التي يحلّها**: كل شاشة كانت تضبط أعمدتها بطريقتها، فتتعارض
الإعدادات ويعود الجدول للتمدد الأفقي. وأجهزة المستخدمين تختلف: شاشة
13 بوصة وأخرى 27 بوصة — فالعرض الثابت لا يصلح للاثنين.

**الحل**: مُحجِّم واحد يُركَّب على أي جدول، يوزّع العرض المتاح
بأوزان نسبية، ويُعيد الحساب تلقائياً عند أي تغيّر في حجم النافذة —
فيظهر الجدول كاملاً على أي جهاز بلا تمرير أفقي.
"""
import re

from PyQt5 import QtCore, QtWidgets


class ColumnFitter(QtCore.QObject):
    """يوزّع أعمدة الجدول على العرض المتاح ويحافظ على التوزيع.

    يعمل بمرشّح أحداث على منفذ العرض، فيلتقط كل تغيّر حجم مهما كان
    مصدره — تكبير النافذة أو تغيير دقة الشاشة أو طيّ الشريط الجانبي.
    """

    def __init__(self, table, weights, min_px=42):
        super().__init__(table)
        self.table = table
        self.weights = list(weights)
        self.min_px = min_px
        self._busy = False
        self._last_w = -1
        self._last_n = -1
        self._last_shown = None
        # مؤقّت تهدئة: تغييرات الحجم المتتالية تُجمَّع في نداء واحد.
        # بدونه يُطلق كل `setColumnWidth` حدثَ تغيير حجم جديداً فتنشأ
        # سلسلة لا تنتهي تُجمّد الواجهة عند إظهار/إخفاء الشريط الجانبي.
        self._timer = QtCore.QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._do_apply)
        try:
            hh = table.horizontalHeader()
            hh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
            hh.setStretchLastSection(False)
            hh.setMinimumSectionSize(min_px)
            table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
            # (5.2.9) لا يُفرض لفّ النص هنا: اللفّ يقيس كل خلية عند كل
            # تغيّر — من يريده لجدوله الصغير يضبطه صراحةً بعد التركيب
            table.viewport().installEventFilter(self)
        except Exception:
            pass
        self.apply()

    def set_weights(self, weights):
        self.weights = list(weights)
        self._last_w = self._last_n = -1
        self._last_shown = None
        self.apply()

    def refit(self):
        """يُجبر إعادة الحساب — بعد تعبئة بيانات جديدة."""
        self._last_w = self._last_n = -1
        self._last_shown = None
        self.apply()

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QtCore.QEvent.Resize and not self._busy:
                self._timer.start()      # تهدئة بدل تنفيذ فوري
        except Exception:
            pass
        return False

    def apply(self):
        """يطلب إعادة التوزيع (مؤجَّلة بالتهدئة)."""
        try:
            self._timer.start()
        except Exception:
            self._do_apply()

    def _do_apply(self):
        """يحسب عرض كل عمود من نصيبه في الأوزان."""
        if self._busy:
            return
        t0 = self.table
        # لا عمل على جدول مخفيّ: يُعاد التوزيع عند ظهوره
        try:
            if not t0.isVisible():
                return
        except Exception:
            pass
        self._busy = True
        try:
            t = self.table
            n = t.columnCount()
            if n <= 0:
                return
            # ══ اختيار المستخدم يسبق أوزان الشاشة ══
            # من وسّع عمود «البيان» يريده موسَّعاً في كل مرة. وأوزان
            # الشاشة تُمرَّر مع كل إعادة تعبئة، فلولا هذه الأسبقية
            # لمحت كلُّ عملية تحديث ما اختاره بعد ثوانٍ من اختياره.
            w = self.weights
            try:
                saved = t.property("_user_weights")
            except Exception:
                saved = None
            if saved and len(saved) == n:
                w = list(saved)
            # أوزان متساوية إن لم تُحدَّد أو تغيّر عدد الأعمدة
            if len(w) != n:
                w = [1] * n
            avail = t.viewport().width()
            if not isinstance(avail, int) or avail < 200:
                avail = max(200, t.width() - 22)
            # لا نعيد الحساب إن لم يتغيّر العرض فعلياً — يمنع الدوران.
            # **وعدد الأعمدة شرطٌ مثله**: شاشة تبدّل أعمدتها (كشف
            # الحساب ↔ اليومية · تقرير يغيّر بعده) كانت تحتفظ بعروض
            # الأعمدة القديمة، فيبقى الجدول أضيق من إطاره ويظهر فراغ
            # أبيض في طرفه لا يملؤه شيء.
            # **العمود المخفيّ لا يأخذ حصّة**: كان يُحجز له الحدّ الأدنى
            # ويُحسب في المجموع، فيضيق آخرُ عمودٍ ظاهر بقدره ويبقى في
            # طرف الجدول فراغٌ أبيض لا يملؤه شيء. (5.5.2) والأعمدة
            # الظاهرة شرطٌ كالعرض: شاشةٌ تُظهر عموداً وتخفي آخر (طريقة
            # التسعير) كانت تُبقي العروض القديمة فيضيق الجدول عن إطاره.
            shown = [i for i in range(n) if not t.isColumnHidden(i)]
            if not shown:
                return
            fit_header_height(t)
            if (avail == self._last_w and n == self._last_n
                    and tuple(shown) == self._last_shown):
                return
            self._last_w, self._last_n = avail, n
            self._last_shown = tuple(shown)
            total = float(sum(w[i] for i in shown)) or 1.0
            share = {i: max(self.min_px, avail * w[i] / total)
                     for i in shown}
            need = _content_need(t, shown, avail)
            # (5.12.19) عنوان العمود كاملاً ما اتسع الجدول: عرضُ أطول سطرٍ
            # فيه حدٌّ أدنى للعمود كالرقم — والفائض يُقتطع من الأعمدة
            # الأعرض من حاجتها، والضيق الحقيقي يُصغّر الكل بالتناسب
            for i, wdt in header_text_need(t).items():
                if i in share:
                    need[i] = max(need.get(i, 0), min(wdt, avail / 2.0))
            px = {i: max(share[i], need.get(i, 0)) for i in shown}
            # ══ الرقم كاملاً قبل النصّ ══
            # عمودٌ رقمه أعرض من نصيبه يأخذ ما يحتاجه، ويُقتطع الفرق من
            # الأعمدة التي عندها فائض (الاسم والبيان) — والنصّ يحتمل
            # القصّ بنقاطٍ وكاملُه في التلميح، أمّا الرقم المقصوص فخطأ.
            over = sum(px.values()) - (avail - 2)
            if over > 0:
                slack = {i: px[i] - max(need.get(i, 0), self.min_px)
                         for i in shown}
                room = sum(v for v in slack.values() if v > 0)
                if room > 0:
                    cut = min(over, room)
                    for i in shown:
                        if slack[i] > 0:
                            px[i] -= cut * slack[i] / room
            # أرقامٌ أعرض من الجدول كلّه: تصغيرٌ متناسب لكل الأعمدة —
            # لا يُضحّى بآخر عمودٍ وحده
            tot_px = sum(px.values())
            if tot_px > avail - 2:
                k = (avail - 2) / tot_px
                px = {i: v * k for i, v in px.items()}
            used = 0
            for i in shown[:-1]:
                v = max(self.min_px, int(px[i]))
                t.setColumnWidth(i, v)
                used += v
            t.setColumnWidth(shown[-1], max(self.min_px, avail - used - 2))
            fit_row_height(t, shown)
            # ملاحظة: كان هنا `resizeRowsToContents()` للجداول الصغيرة،
            # فيصير ارتفاع كل صفٍّ بقدر محتواه: صفٌّ بيانه سطرٌ يبقى
            # قصيراً وصفٌّ بيانه طويل يعلو ثلاثة أضعاف — وهو ما شُكي
            # منه بـ«صفٌّ واسع وصفٌّ قصير وصفٌّ كبير». ارتفاع الصف
            # صار من شأن `fill`/`bulk_rows`/`ledger_rows`: واحدٌ
            # دائماً، وما طال من النصّ يُقصّ ويبقى في التلميح.
        except Exception:
            pass
        finally:
            self._busy = False


def two_line_header(table, labels, pad=24):
    """عناوين الجدول كما تُعرض — والطويل منها سطران (5.0.5).

    رأس الجدول في Qt لا يكسر العنوان، فالعنوان الأطول من عموده يُقصّ
    في الشاشة الضيّقة. يُكتب الطويل بسطرين (`\n`) ويُعطى الرأس ارتفاع
    سطرين صراحةً — فهو لا يحسب السطر الثاني من تلقاء نفسه.
    (5.12.19) الارتفاع من خطّ الرأس الحقيقي (`fit_header_height`).
    """
    table.setHorizontalHeaderLabels(list(labels))
    fit_header_height(table)


# ══════════════════════════════════════════════════════════════════
# ارتفاع رأس الجدول من عناوينه (5.12.19)
# ══════════════════════════════════════════════════════════════════
# ورقة أنماط الجداول (المكتبة ثم `kit`) تثبّت ارتفاع قسم الرأس
# (`height: 38px`) — فلا يحسب Qt السطر الثاني من العنوان أبداً، ويُقصّ
# نصفه الأسفل فتبدو الكلمات «متداخلة». والرأس يُرسم بارتفاع عنصره نفسه،
# فيكفي أن يُعطى أدنى ارتفاعٍ يسع أسطره بخطّه الحقيقي (خط ورقة الأنماط
# العريض، لا خط العنصر الأصغر منه).

def header_font(view):
    """خط عناوين الأعمدة كما يُرسم: خطّ ورقة الأنماط العريض."""
    from PyQt5 import QtGui
    f = QtGui.QFont(view.font())
    f.setBold(True)
    try:
        from ui import kit
        if getattr(kit, "ACTIVE", False):
            f.setPixelSize(kit._px(15))
            return f
    except Exception:
        pass
    try:
        from ui import theme
        f.setPointSizeF(12.0 * float(theme.current_scale() or 1.0))
    except Exception:
        f.setPointSizeF(12.0)
    return f


def header_labels(view):
    from PyQt5 import QtCore
    m = view.model()
    if m is None:
        return {}
    out = {}
    for c in range(m.columnCount()):
        if view.isColumnHidden(c):
            continue
        t = m.headerData(c, QtCore.Qt.Horizontal, QtCore.Qt.DisplayRole)
        out[c] = "" if t is None else str(t)
    return out


def fit_header_height(view):
    """يعطي رأس الجدول ارتفاعاً يسع أطول عنوانٍ فيه (سطرٌ أو أكثر).

    لا يمسّ رأساً ثبّتت الشاشة ارتفاعه بنفسها (`setFixedHeight`)، ويعيد
    الرأس إلى ارتفاعه الطبيعي إن صارت العناوين سطراً واحداً."""
    try:
        from PyQt5 import QtGui
        hh = view.horizontalHeader()
        if hh is None or hh.maximumHeight() < 16777215:
            return
        labels = header_labels(view)
        lines = max([t.count("\n") + 1 for t in labels.values() if t] or [1])
        auto = hh.property("_auto_min_h")
        if lines <= 1:
            if auto:
                hh.setMinimumHeight(0)
                hh.setProperty("_auto_min_h", 0)
            return
        ls = QtGui.QFontMetrics(header_font(view)).lineSpacing()
        # الحشو 7 فوقاً وتحتاً + خطّ الرأس السفلي 2 + متنفّس
        need = int(lines * ls * 1.08) + 7 * 2 + 2 + 8
        if need > hh.minimumHeight() or (auto and need != auto):
            hh.setMinimumHeight(need)
            hh.setProperty("_auto_min_h", need)
    except Exception:
        pass


def fit_row_height(view, cols=None, sample=60, max_lines=3):
    """جدولٌ يلفّ نصّه وصفوفه بارتفاعٍ ثابت (5.12.19): ارتفاعٌ **واحد**
    لكل الصفوف يسع أطول خليةٍ ملفوفة بعروض الأعمدة الحالية — كان الصفّ
    ثابتاً على سطرٍ واحد (32) فيُقصّ السطر الثاني من الاسم أو الحالة
    وتتداخل الكلمات. يعود إلى ارتفاعه الأصلي إن لم يلتفّ شيء."""
    try:
        from PyQt5 import QtCore, QtWidgets
        if not view.wordWrap():
            return
        vh = view.verticalHeader()
        m = view.model()
        if m is None or m.rowCount() <= 0:
            return
        if vh.sectionResizeMode(0) != QtWidgets.QHeaderView.Fixed:
            return
        base = view.property("_base_row_h")
        if not base:
            base = vh.defaultSectionSize()
            view.setProperty("_base_row_h", base)
        cols = cols if cols is not None else [
            c for c in range(m.columnCount()) if not view.isColumnHidden(c)]
        need = base
        for r in range(min(m.rowCount(), sample)):
            if view.isRowHidden(r):
                continue
            for c in cols:
                idx = m.index(r, c)
                if view.indexWidget(idx) is not None or not idx.data():
                    continue
                opt = QtWidgets.QStyleOptionViewItem()
                opt.initFrom(view)
                opt.rect = QtCore.QRect(0, 0, view.columnWidth(c), 4000)
                opt.features |= QtWidgets.QStyleOptionViewItem.WrapText
                f = idx.data(QtCore.Qt.FontRole)
                if f is not None:
                    opt.font = f
                need = max(need, view.itemDelegate(idx).sizeHint(
                    opt, idx).height())
        need = min(need, base * max_lines)
        if need != vh.defaultSectionSize():
            vh.setDefaultSectionSize(need)
            for r in range(m.rowCount()):
                if view.rowHeight(r) != need:
                    view.setRowHeight(r, need)
    except Exception:
        pass


def header_text_need(view, pad=26):
    """{عمود: عرض أطول سطرٍ في عنوانه} بخطّ الرأس الحقيقي."""
    try:
        from PyQt5 import QtGui
        fm = QtGui.QFontMetrics(header_font(view))
        return {c: max(fm.horizontalAdvance(x) for x in t.split("\n")) + pad
                for c, t in header_labels(view).items() if t}
    except Exception:
        return {}


_NUMERIC = set("0123456789٠١٢٣٤٥٦٧٨٩.,٫٬-−+%() ")


def _is_number(txt):
    return bool(txt) and any(ch.isdigit() for ch in txt) and all(
        ch in _NUMERIC for ch in txt)


# رقم مستند: «S-00012» · «PRV-00003» — مقصوصاً «S-0…» لا يُعرف به شيء
_DOC_NO = re.compile(r"[A-Z]{1,5}-\d[\d/-]*")


def _content_need(t, shown, avail, sample=80):
    """العرض الذي يحتاجه أعرضُ رقمٍ في كل عمود — من عيّنة صفوف.

    5.12.107: ورقمُ المستند رقمٌ كذلك (كان يُقصّ في كشف الحساب وبجانبه فراغ).

    الأعمدة الرقمية وحدها: رقمٌ مقصوص يُقرأ خطأً، والنصّ يحتمل القصّ.
    والعيّنة أول الجدول وآخره (حيث صفُّ الإجمالي) فلا يُقاس جدولٌ كبير
    خليةً خلية. وسقف العمود ثلث الجدول فلا يبتلع رقمٌ شاذٌّ الباقي.
    """
    try:
        from PyQt5 import QtGui
        n = t.rowCount()
        rows = list(range(min(n, sample)))
        rows += [r for r in range(max(0, n - 6), n) if r not in rows]
        fm = QtGui.QFontMetrics(t.font())
        bold = QtGui.QFont(t.font())
        bold.setBold(True)
        fmb = QtGui.QFontMetrics(bold)
        pad = 26
        cap = avail / 3.0
        out = {}
        for c in shown:
            best = 0
            # عمود أزرار الصف (✎ ✕): عرضُ الأزرار كاملةً — كان يأخذ
            # نصيبه من الأوزان فيُقصّ أحد الزرّين عند حافّة الجدول
            cw = t.cellWidget(rows[0], c) if rows else None
            if cw is not None and cw.property("rowActions"):
                out[c] = min(cap, cw.sizeHint().width() + 6)
                continue
            for r in rows:
                it = t.item(r, c)
                if it is None:
                    continue
                txt = (it.text() or "").strip()
                if not _is_number(txt) and not _DOC_NO.fullmatch(txt):
                    continue
                m = fmb if it.font().bold() else fm
                best = max(best, m.horizontalAdvance(txt))
            if best:
                out[c] = min(cap, best + pad)
        return out
    except Exception:
        return {}


def fit_columns(table, weights=None, min_px=42):
    """يُركّب المُحجِّم على جدول ويعيده.

    يُستدعى مرة واحدة بعد إنشاء الجدول؛ ويكفي `fitter.apply()` بعد كل
    تعبئة بيانات (أو تلقائياً عند تغيّر الحجم).
    """
    existing = table.property("_fitter")
    if existing is not None:
        if weights:
            existing.set_weights(weights)
        else:
            existing.refit()
        return existing
    f = ColumnFitter(table, weights or [], min_px)
    table.setProperty("_fitter", f)
    return f


# ══════════════════════════════════════════════════════════════════
# التناسب مع حجم الشاشة
# ══════════════════════════════════════════════════════════════════

def screen_scale(app=None):
    """معامل تناسب من عرض شاشة المستخدم.

    شاشة 1366 → 0.85 · شاشة 1920 → 1.0 · شاشة 2560 → 1.15
    فتصغر الخطوط والحشو على الأجهزة الصغيرة وتكبر على الكبيرة.
    """
    try:
        app = app or QtWidgets.QApplication.instance()
        g = app.primaryScreen().availableGeometry()
        w = g.width()
        if not isinstance(w, int) or w <= 0:
            return 1.0
        if w <= 1366:
            return 0.85
        if w <= 1600:
            return 0.92
        if w <= 1920:
            return 1.0
        return 1.12
    except Exception:
        return 1.0


def apply_screen_scale(app=None):
    """يضبط خط التطبيق بحسب حجم الشاشة — مرة واحدة عند الإقلاع."""
    try:
        app = app or QtWidgets.QApplication.instance()
        s = screen_scale(app)
        f = app.font()
        base = f.pointSize()
        if isinstance(base, int) and base > 0:
            f.setPointSize(max(7, int(round(base * s))))
            app.setFont(f)
        return s
    except Exception:
        return 1.0
