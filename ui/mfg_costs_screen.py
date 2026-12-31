# -*- coding: utf-8 -*-
"""شاشة رواتب العمال والإدارة (وتكاليف قسم التصنيع).

ثلاثة تبويبات:
* **التارجت** — جدول إدخال بأعمدة محسوبة تلقائياً.
* **رواتب العمال** — مرتبط ديناميكياً بالتارجت وسندات الصرف، وبه زر
  الترحيل المحاسبي.
* **الملخص** — إجماليات الشهر ومقارنة الإنتاج بالمستهدف.

**تسريع الإدخال**: زر Enter ينقل المؤشر للخلية **أسفلها في نفس
العمود** بدل الانتقال أفقياً — وهو ما يناسب إدخال عمود كامل دفعةً.
"""
import functools

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit, theme

from database.database import db
from models import mfg_costs
from ui.widgets.common import (ask, big_label, dstr, err, info, make_table,
                               posted, title_label)
from services import numfmt as _nf
from services import work_year, year_db
from ui.widgets.wrap_row import WrapRow


def _shade(token):
    """أرضية خانةٍ للقراءة مع «فنية» البيضاء — وNone مع غيرها (كما كانت)."""
    if theme.clear() and not theme.is_dark():
        return QtGui.QColor(theme.CLEAR[token])
    return None


MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
          "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

# (المفتاح، العنوان، للقراءة فقط)
TARGET_COLS = [
    ("name", "الاسم", True),
    ("month_days", "أيام", False),
    ("hours", "ساعات", False),
    ("overtime_hours", "إضافية", False),
    ("absence", "الغياب", False),
    ("deduction", "الخصم", True),
    ("overtime_month", "إضافية/شهر", True),
    ("target_per_hour", "تارجت/ساعة", True),
    ("expected_output", "المفترض", True),
    ("actual_output", "الفعلي", False),
    ("difference", "الحوافز", True),     # الفعلي − المفترض
    ("target_amount", "التارجت", False),
]

SALARY_COLS = [
    ("name", "اسم العامل", False),        # يُعدَّل ويتبعه دليل الحسابات
    ("basic_salary", "الأساسي", False),
    # **ساعات الإضافي لا ساعات الدوام**: العمود الثالث كان «ساعات»
    # فيُضرب معاملُ الإضافي في ساعات الشهر كلها ويصير «الإضافي»
    # راتباً ثانياً. الصواب عمود «إضافية» من شاشة التارجت.
    ("overtime_hours", "إضافية", True),
    ("overtime_rate", "معامل", False),
    ("overtime", "الإضافي", True),
    ("absence", "الغياب", True),
    ("deduction", "الخصم", False),
    ("gold_loss", "الفاقد/ذهب", False),
    ("gold_deduction", "خصم/ذهب", False),
    ("target_amount", "التارجت", False),
    ("bonus", "المكافأة", False),
    ("net_salary", "الصافي", True),
    # **الرصيد**: رصيدُ العامل في كشف حسابه آخرَ الشهر المعروض
    # (5.12.145) — لا يغيّر شهراً مضى سندٌ بعده. وهو أصدق من «مسحوبات
    # الشهر» لأنه يحمل باقي الشهور السابقة أيضاً.
    # الاثنان للعرض والطباعة وحدهما: **الصافي** هو ما يُنزَل في
    # حساب كل عامل عند الترحيل.
    # 4.48: الرصيد بطرفه — «مدين» عليه · «دائن» له
    ("owed", "الرصيد", True),
    ("due", "المستحق", True),
    # 4.78: لكل شخص قيدُ راتبه — فيظهر عند اسمه «مرحّل» أو «معلّق»،
    # وتعديلُ راتبٍ مرحّل يُعدّل قيدَه هو وحده عند الحفظ
    ("status", "الحالة", True),
    # 4.81: زرٌّ صغير عند كل مرحّل يفتح نافذة تعديل راتبه وتاريخ قيده
    ("edit", "تعديل", True),
]

# أعمدةٌ يُترك فيها الصفر فراغاً لا «0.00»
BLANK_IF_ZERO = {"owed"}

# أوزان أعمدة الجدولين — تُوزَّع على العرض المتاح بلا تمرير أفقي
# ولا سحبٍ باليد. الاسم أعرضها لأنه نصٌّ، والباقي أرقام.
TARGET_W = [20, 7, 7, 7, 7, 7, 9, 9, 8, 8, 7, 8]
SALARY_W = [18, 8, 6, 5, 7, 6, 7, 7, 7, 7, 7, 8, 10, 8, 8, 7]


class SalaryEditDialog(QtWidgets.QDialog):
    """تعديل راتب عاملٍ مرحّل (4.81): بنوده وصافيه يُحسب أمامه، وتاريخ
    قيده — ثم يُعاد قيده هو وحده (`mfg_costs.edit_posted_salary`)."""

    FIELDS = (("basic_salary", "الأساسي"),
              ("overtime_hours", "ساعات الإضافي"),
              ("overtime_rate", "معامل الإضافي"), ("absence", "أيام الغياب"),
              ("deduction_manual", "الخصم"), ("gold_loss", "الفاقد/ذهب"),
              ("gold_deduction", "خصم/ذهب"), ("target_amount", "التارجت"),
              ("bonus", "المكافأة"))

    def __init__(self, parent, row, entry_date=None):
        super().__init__(parent)
        self.row = dict(row)
        # المسجَّل مع القيد يُعرض كما هو، ويُحسب من جديد عند أول تعديل
        self._rec = self.row.pop("rec", None)
        self.setWindowTitle(f"تعديل راتب {row.get('name', '')}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(380)
        form = QtWidgets.QFormLayout()
        self.spins = {}
        for k, label in self.FIELDS:
            sp = kit.DoubleSpinBox()
            sp.setDecimals(2)
            sp.setRange(-10_000_000.0, 10_000_000.0)
            v = row.get(k)
            if k == "deduction_manual" and not v:
                v = row.get("deduction")      # المحسوب من الغياب
            sp.setValue(float(v or 0))
            sp.valueChanged.connect(functools.partial(self._changed, k))
            self.spins[k] = sp
            form.addRow(f"{label}:", sp)
        self._was = {k: sp.value() for k, sp in self.spins.items()}
        live = row.get("live") or {}
        if any(abs(float(live.get(k) or 0) - float(row.get(k) or 0)) >= 0.01
               for k in live):
            # التارجت عُدّل بعد الإنزال: يُرى الفرق ولا يتغيّر المسجَّل وحده
            info_lbl = QtWidgets.QLabel(
                "في التارجت الآن: ساعات الإضافي "
                f"{_nf.f2(float(live.get('overtime_hours') or 0))} · الغياب "
                f"{_nf.f2(float(live.get('absence') or 0))}")
            info_lbl.setObjectName("cardSub")
            form.addRow(info_lbl)
        self.d = kit.DateEdit()
        self.d.setCalendarPopup(True)
        self.d.setDisplayFormat("yyyy-MM-dd")
        qd = QtCore.QDate.fromString(str(entry_date or ""), "yyyy-MM-dd")
        self.d.setDate(qd if qd.isValid() else QtCore.QDate.currentDate())
        form.addRow("تاريخ القيد:", self.d)
        self.net = QtWidgets.QLabel("")
        self.net.setObjectName("big")
        form.addRow("الصافي:", self.net)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.button(QtWidgets.QDialogButtonBox.Ok).setText(
            "حفظ وترحيل القيد الجديد")
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(form)
        lay.addWidget(box)
        self._preview()

    def _changed(self, key, *_):
        # الخصم يتبع الأساسي والغياب كما في الجدول — ويُكتب فوقه بعدهما
        if key in ("basic_salary", "absence"):
            r = dict(self.row, **self.values())
            r["deduction_manual"] = 0
            sp = self.spins["deduction_manual"]
            sp.blockSignals(True)
            sp.setValue(mfg_costs.compute_salary_row(r)["deduction"])
            sp.blockSignals(False)
        self._preview()

    def values(self):
        """ما تغيّر وحده — وما لم يُلمس يبقى كما سُجّل بدقّته."""
        return {k: sp.value() for k, sp in self.spins.items()
                if abs(sp.value() - self._was[k]) >= 0.005}

    def date(self):
        return dstr(self.d)

    def _preview(self, *_):
        v = self.values()
        if not v and self._rec:
            net = self._rec["net_salary"]
        else:
            net = mfg_costs.compute_salary_row(
                dict(self.row, **v))["net_salary"]
        self.net.setText(f"{_nf.f2(float(net))} ريال")


class VerticalEnterTable(QtWidgets.QTableWidget):
    """جدول ينقل المؤشر لأسفل عند Enter — لتسريع إدخال عمود كامل.

    **سبب الانهيار السابق**: كان المعالج ينادي `setCurrentCell` أثناء
    حالة التحرير، فيُطلق `cellChanged` الذي يعيد بناء الجدول كاملاً،
    فتصبح العناصر التي يشير إليها Qt معلَّقة (dangling) وينهار البرنامج.

    **الحل**: إنهاء التحرير بـ`closePersistentEditor`/`commitData` أولاً،
    ثم تأجيل نقل التركيز إلى دورة أحداث لاحقة عبر `QTimer.singleShot`
    فيكتمل إعادة البناء قبل لمس أي خلية. وكل شيء داخل `try` فلا يمكن
    لاستثناء أن يُسقط النافذة.
    """

    def keyPressEvent(self, e):
        try:
            if e.key() not in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                super().keyPressEvent(e)
                return
            r, c = self.currentRow(), self.currentColumn()
            # أنهِ التحرير بأمان ليُحفظ ما كُتب قبل أي إعادة بناء
            ed = self.indexWidget(self.currentIndex()) if hasattr(
                self, "indexWidget") else None
            if ed is not None:
                try:
                    self.commitData(ed)
                    self.closeEditor(
                        ed, QtWidgets.QAbstractItemDelegate.NoHint)
                except Exception:
                    pass
            QtCore.QTimer.singleShot(0, lambda: self._move_down(r, c))
        except Exception:
            # لا يجوز لخطأ في التنقّل أن يُغلق النظام
            pass

    def _move_down(self, r, c):
        """ينقل التركيز للخلية القابلة للتحرير أسفل الحالية."""
        try:
            rows = self.rowCount()
            if rows <= 1 or c < 0:
                return
            nxt = r + 1
            # الصف الأخير هو صف الإجمالي — يُتخطّى
            while nxt < rows - 1:
                it = self.item(nxt, c)
                if it is not None and (it.flags() & QtCore.Qt.ItemIsEditable):
                    break
                nxt += 1
            if nxt >= rows - 1:
                return
            self.setCurrentCell(nxt, c)
            it = self.item(nxt, c)
            if it is not None:
                self.editItem(it)
        except Exception:
            pass


def _num(v, d=2):
    """السالب بين قوسين — لا بإشارةٍ تزيغ في نصٍّ عربي.

    الإشارة الأمامية تُرمى في السطر العربي إلى آخر الرقم، فيُقرأ
    «571.66-» موجباً وهو سالب. والقوسان عُرف المحاسبة للسالب،
    وهما لا يزيغان مع اتجاه الكتابة.
    """
    try:
        f = float(v or 0)
    except Exception:
        return "0.00"
    return f"({_nf.f2(abs(f))})" if f < 0 else _nf.f2(f)


def _val(text):
    """يقرأ ما كتبه `_num` — والقوسان سالبٌ لا زينة.

    الخلية تُعرض بالقوسين وتُقرأ كما هي عند الحفظ؛ فلو قُرئت قراءةً
    ساذجة لصار السالبُ صفراً في أول حفظٍ بلا تعديل.
    """
    s = str(text or "").strip().replace(",", "").replace("٬", "")
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1].strip()
    v = float(s or 0)
    return -v if neg else v


class MfgCostsScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.target_rows = []
        self.salary_rows = []
        self._loading = False

        self._other = None              # سنةُ شهرٍ في قاعدةٍ غير المفتوحة
        today = work_year.qref()        # الشهر الجاري في السنة المفتوحة
        self.month = kit.ComboBox()
        for i, m in enumerate(MONTHS, 1):
            self.month.addItem(m, i)
        self.month.setCurrentIndex(today.month() - 1)
        self.year = kit.SpinBox()
        self.year.setRange(2000, 2100)
        self.year.setValue(today.year())
        # تبديل الشهر يحفظ ما كُتب في الشهر السابق أولاً (حفظٌ تلقائي)
        self.month.currentIndexChanged.connect(self._period_changed)
        self.year.valueChanged.connect(self._period_changed)
        btn_reload = kit.PushButton("↻ تحديث")
        btn_reload.clicked.connect(self._reload_saving)
        self._dirty = {"t": False, "s": False}
        # من عُدّل صفُّه منذ آخر حفظ — راتبُه المرحّل يتبعه قيده
        self._edited = set()
        self._loaded_period = None

        self.s_date = kit.DateEdit()
        self.s_date.setCalendarPopup(True)
        self.s_date.setDisplayFormat("yyyy-MM-dd")
        # آخر يومٍ في الشهر المختار (4.81) — ويُعدَّل في نافذة الإنزال
        self.s_date.setDate(self._month_end())
        self.s_date.setMaximumWidth(130)

        # لا زرّ «حفظ»: كل تعديلٍ يُحفظ تلقائياً عند الانتقال لتبويبٍ
        # آخر أو لشهرٍ آخر أو الخروج من الشاشة (4.48)
        self.save_state = QtWidgets.QLabel("")
        self.save_state.setObjectName("cardSub")
        # 4.82: تاريخٌ أُدخل خطأً عند الإنزال يُصحَّح لقيود الشهر كلها بنقرة
        self.btn_redate = kit.PushButton("📅 تطبيقه على القيود")
        self.btn_redate.setToolTip(
            "يغيّر تاريخ قيود رواتب هذا الشهر المرحّلة كلها إلى التاريخ"
            " المكتوب — المبالغ كما هي")
        self.btn_redate.clicked.connect(self.redate_posted)
        btn_post = kit.PushButton("📥 إنزال الرواتب")
        btn_post.setObjectName("homeBtn")
        btn_post.clicked.connect(self.post_salaries)
        btn_print = kit.PushButton("🖨 طباعة")
        btn_print.clicked.connect(self.print_current)
        btn_add = kit.PushButton("➕ إضافة / إعادة")
        btn_add.setObjectName("ghost")
        btn_add.setToolTip("يعيد من أُزيل من هذا الجدول (عاد من إجازته "
                           "مثلاً)، أو يضيف موظفاً إليه")
        btn_add.clicked.connect(self.add_staff)
        btn_drop = kit.PushButton("➖ إزالة من الجدول")
        btn_drop.setObjectName("ghost")
        btn_drop.setToolTip("يُزيل العامل أو الموظف المحدَّد من هذا الجدول "
                            "فلا ينزل له راتب — حسابه وقيوده باقية")
        btn_drop.clicked.connect(self.drop_staff)
        btn_up = kit.PushButton("▲ أعلى")
        btn_up.setObjectName("ghost")
        btn_up.setMaximumWidth(90)
        btn_up.setToolTip("تحريك العامل المحدَّد لأعلى — الترتيب يُحفظ")
        btn_up.clicked.connect(lambda: self.move_staff(-1))
        self._write_btns = [btn_post, btn_add, btn_drop, btn_up]
        btn_dn = kit.PushButton("▼ أسفل")
        btn_dn.setObjectName("ghost")
        btn_dn.setMaximumWidth(90)
        btn_dn.setToolTip("تحريك العامل المحدَّد لأسفل — الترتيب يُحفظ")
        btn_dn.clicked.connect(lambda: self.move_staff(1))
        self._write_btns.append(btn_dn)

        # ══ شريطان قصيران لا شريطٌ واحد طويل ══
        # كان الشريط الواحد يحتاج ~1300 بكسل فيُجبر الشاشة كلها على
        # عرضٍ أكبر من النافذة، فتمتدّ الجداول خارجها لليسار. الأول
        # للفترة والعمليات، والثاني لترتيب الأسماء — وكلاهما ينضغط.
        for b in (btn_reload, btn_post, btn_print, btn_add, btn_drop,
                  btn_up, btn_dn):
            b.setSizePolicy(QtWidgets.QSizePolicy.Maximum,
                            QtWidgets.QSizePolicy.Fixed)
            b.setMinimumWidth(0)
        self.month.setMinimumWidth(90)
        head = WrapRow()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("الشهر:"))
        head.addWidget(self.month)
        head.addWidget(self.year)
        head.addWidget(btn_reload)
        head.addWidget(QtWidgets.QLabel("تاريخ القيد:"))
        head.addWidget(self.s_date)
        head.addWidget(self.btn_redate)
        head.addStretch(1)
        head.addWidget(self.save_state)
        head.addWidget(btn_post)
        head.addWidget(btn_print)
        head2 = WrapRow()
        head2.setSpacing(6)
        head2.addWidget(btn_add)
        head2.addWidget(btn_drop)
        head2.addStretch(1)
        head2.addWidget(btn_up)
        head2.addWidget(btn_dn)

        self.tabs = QtWidgets.QTabWidget()
        # 5.12.15: «إنتاج العمال» أول الأقسام — منه يُقرأ «الفعلي» في
        # التارجت و«الفاقد/ذهب» في الرواتب
        from ui.worker_production_tab import WorkerProductionTab
        self.prod = WorkerProductionTab(user, self.period, self.period_label)
        self._w_target = self._target_tab()
        self._w_salary = self._salary_tab()
        self._w_summary = self._summary_tab()
        self.tabs.addTab(self.prod, "إنتاج العمال")
        self.tabs.addTab(self._w_target, "التارجت")
        self.tabs.addTab(self._w_salary, "الرواتب")
        self.tabs.addTab(self._w_summary, "الملخص")
        # 5.12.15: ملخص قسم التصنيع — الفواقد ورصيد الخزينة والمطابقة
        from ui.mfg_dept_summary_tab import MfgDeptSummaryTab
        self.dept = MfgDeptSummaryTab(user, self.period, self.period_label)
        self.tabs.addTab(self.dept, "ملخص قسم التصنيع")
        self._head2 = [btn_add, btn_drop, btn_up, btn_dn]
        from ui.widgets import plan_tabs
        plan_tabs.inner(self.tabs, "رواتب العمال والإدارة")
        self._tab_now = self.tabs.currentIndex()
        self.tabs.currentChanged.connect(self._tab_changed)
        self._tab_changed(self._tab_now)

        # ══ الأزرار كلُّها في شريطٍ واحد أعلى الشاشة ══
        # كانت موزّعةً: شريطُ مسحٍ فوق، وأزرارُ التارجت تحت جدوله،
        # وأزرارُ الرواتب فوق جدولها. فيختلف موضع الزرّ باختلاف
        # التبويب، ويأكل كلُّ شريطٍ سطراً من ارتفاع الجدول.
        # وزرُّ «مسح بيانات الشهر» حُذف: عمليةٌ لا رجعة فيها ليس
        # مكانُها شاشةَ إدخالٍ يومية.
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        lay.addWidget(title_label("رواتب العمال والإدارة"))
        lay.addLayout(head)
        lay.addLayout(head2)
        lay.addWidget(self.tabs, 1)

    # ══════════ التبويب الأول: التارجت ══════════
    def _target_tab(self):
        w = QtWidgets.QWidget()
        self.t_table = VerticalEnterTable()
        self._setup_table(self.t_table, TARGET_W)
        self.t_table.cellChanged.connect(self.on_target_edit)
        # 5.12.15: أيام الشهر للكل بزرّ — ويبقى يوم كل عاملٍ يُعدَّل في خانته
        self.days_all = kit.SpinBox()
        self.days_all.setRange(0, 31)
        try:
            from ui.widgets.common import load_pref
            self.days_all.setValue(int(load_pref("mfg.days_all", "30") or 30))
        except Exception:
            self.days_all.setValue(30)
        self.days_all.setSuffix(" يوم")
        self.days_all.setMaximumWidth(120)
        btn_days = kit.PushButton("⤓ للكل")
        btn_days.setToolTip("يضع هذا العدد في عمود «أيام» لكل العمال — "
                            "ثم يُعدَّل يوم أي عاملٍ في خانته")
        btn_days.clicked.connect(self.set_days_all)
        drow = WrapRow()
        drow.setSpacing(6)
        drow.addWidget(QtWidgets.QLabel("أيام الشهر:"))
        drow.addWidget(self.days_all)
        drow.addWidget(btn_days)
        drow.addStretch(1)
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(3)
        lay.addLayout(drow)
        lay.addWidget(self.t_table, 1)
        return w

    # ══════════ التبويب الثاني: الرواتب ══════════
    def _salary_tab(self):
        w = QtWidgets.QWidget()
        self.s_table = VerticalEnterTable()
        self._setup_table(self.s_table, SALARY_W)
        self.s_table.cellChanged.connect(self.on_salary_edit)
        # نقرٌ مزدوج على «عليه» أو «المستحق» يفتح كشف حساب العامل
        self.s_table.cellDoubleClicked.connect(self.peek_ledger)

        # لا شرحَ تحت الجدول: الأعمدة تقول نفسها، والشرح يأكل سطراً
        # من ارتفاعٍ الجدولُ أحوجُ إليه. وما يحتاج بياناً فتلميحةٌ
        # على رأس عموده تكفيه.
        self.s_total = big_label("")
        self.s_total.setWordWrap(True)
        self.s_total.setMinimumWidth(0)
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 2, 0, 0)
        lay.setSpacing(3)
        lay.addWidget(self.s_table, 1)
        lay.addWidget(self.s_total)
        return w

    # ══════════ التبويب الثالث: الملخص ══════════
    def _summary_tab(self):
        w = QtWidgets.QWidget()
        self.sum_table = make_table()
        btn_add = kit.PushButton("➕ إضافة حساب للملخص")
        btn_add.setToolTip("يضيف صفاً يعرض حركة حساب من دليل الحسابات")
        btn_add.clicked.connect(self.add_summary_account)
        btn_del = kit.PushButton("🗑 حذف الصف المحدد")
        btn_del.setToolTip(
            "الصف المضاف يُحذف نهائياً، والأساسي يُخفى")
        btn_del.clicked.connect(self.del_summary_row)
        btn_reset = kit.PushButton("↺ استعادة الصفوف الأساسية")
        btn_reset.clicked.connect(self.reset_summary)
        row = WrapRow()
        row.addWidget(btn_add)
        row.addWidget(btn_del)
        row.addWidget(btn_reset)
        row.addStretch(1)
        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(QtWidgets.QLabel(
            "ملخص أداء وتكاليف قسم التصنيع للشهر المحدد:"))
        lay.addLayout(row)
        lay.addWidget(self.sum_table, 1)
        return w

    # ══════════ تخصيص الملخص ══════════
    def add_summary_account(self):
        """يضيف صفاً للملخص يعرض حركة حساب خلال الشهر."""
        try:
            with db() as conn:
                accs = [dict(r) for r in conn.execute(
                    "SELECT code, name FROM accounts ORDER BY code")]
            items = [f"{a['code']} — {a['name']}" for a in accs]
            if not items:
                raise ValueError("لا توجد حسابات")
            txt, ok = QtWidgets.QInputDialog.getItem(
                self, "إضافة حساب للملخص",
                "اختر الحساب (يُعرض إجمالي حركته وفروعه في الشهر):",
                items, 0, True)
            if not ok or not txt:
                return
            code = str(txt).split("—")[0].strip()
            name = next((a["name"] for a in accs if a["code"] == code),
                        code)
            cfg = mfg_costs.load_summary_config()
            if any(x.get("code") == code for x in cfg["accounts"]):
                raise ValueError("هذا الحساب مضاف مسبقاً")
            cfg["accounts"].append({"code": code, "name": name})
            mfg_costs.save_summary_config(cfg)
            self.reload()
        except Exception as e:
            err(self, e)

    def del_summary_row(self):
        """يحذف الصف المضاف أو يُخفي الأساسي."""
        try:
            i = self.sum_table.currentRow()
            it = self.sum_table.item(i, 0) if i >= 0 else None
            if it is None:
                raise ValueError("اختر صفاً من الجدول أولاً")
            label = it.text().strip()
            if label == "الإجمالي":
                raise ValueError("صف الإجمالي لا يُحذف")
            cfg = mfg_costs.load_summary_config()
            # صف مضاف؟
            before = len(cfg["accounts"])
            cfg["accounts"] = [x for x in cfg["accounts"]
                               if (x.get("name") or x.get("code")) != label]
            if len(cfg["accounts"]) == before:
                # صف أساسي → يُخفى
                key = next((k for k, t in mfg_costs.SUMMARY_KEYS
                            if t == label), None)
                if key is None:
                    raise ValueError("تعذّر تحديد الصف")
                if not ask(self, f"إخفاء صف «{label}» من الملخص؟"):
                    return
                if key not in cfg["hidden"]:
                    cfg["hidden"].append(key)
            mfg_costs.save_summary_config(cfg)
            self.reload()
        except Exception as e:
            err(self, e)

    def reset_summary(self):
        """يستعيد كل الصفوف الأساسية ويُبقي المضافة."""
        try:
            cfg = mfg_costs.load_summary_config()
            cfg["hidden"] = []
            mfg_costs.save_summary_config(cfg)
            self.reload()
        except Exception as e:
            err(self, e)

    def _setup_table(self, t, weights=None):
        """جدولٌ مرتّب لا يتمدّد ولا يُسحب عموده باليد.

        **الوزن لا التساوي**: `Stretch` يعطي كل عمودٍ العرض نفسه،
        فيضيق عمود الاسم — وهو النصّ الوحيد — ويتّسع عمودُ «معامل»
        وفيه رقمٌ من خانتين. الأوزان تعطي كلاً بقدر ما يحمل.
        """
        from ui.widgets.table_fit import fit_columns
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
        vh = t.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(32)
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        hh = t.horizontalHeader()
        hh.setMinimumSectionSize(40)
        hh.setStretchLastSection(False)
        hh.setDefaultAlignment(QtCore.Qt.AlignCenter)
        try:
            hh.setTextElideMode(QtCore.Qt.ElideNone)
        except Exception:
            pass
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setWordWrap(True)
        t.setTextElideMode(QtCore.Qt.ElideNone)
        fit_columns(t, list(weights or []), min_px=40)

    # ══════════ العرض ══════════
    def period(self):
        return f"{int(self.year.value()):04d}-{int(self.month.currentData()):02d}"

    def _fill(self, table, cols, rows, totals_skip=("name",)):
        """يملأ الجدول ويضيف صف إجمالي في الأسفل."""
        self._loading = True
        try:
            table.clear()
            table.setColumnCount(len(cols))
            table.setRowCount(len(rows) + 1)
            # (5.12.19) على الشاشة: «الفاقد/ذهب» سطران («الفاقد/» ثم «ذهب»)
            # — ستة عشر عموداً لا يتسع لها سطرٌ واحد على حاسوبٍ محمول.
            # والطباعة والكود بالاسم كما هو
            table.setHorizontalHeaderLabels(
                [c[1].replace("/", "/\n") for c in cols])
            for i, r in enumerate(rows):
                for j, (key, _, ro) in enumerate(cols):
                    v = r.get(key, "")
                    if key == "name":
                        txt = v
                    elif key == "status":
                        txt = "✔ مرحّل" if r.get("is_posted") else "معلّق"
                    elif key == "edit":
                        txt = ""
                    elif key == "owed":
                        # الرصيد بإشارته: سالبٌ عليه · موجبٌ له — والصفر
                        # فراغ
                        txt = mfg_costs.bal_text(v)
                    else:
                        txt = _num(v)
                    it = QtWidgets.QTableWidgetItem(str(txt))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    if key == "owed":
                        it.setToolTip(
                            "رصيده في كشف حسابه إلى آخر هذا الشهر: بالسالب"
                            " ما عليه، وبالموجب ما له — نقرٌ مزدوج يفتح"
                            " الكشف")
                        if float(v or 0) > 0.004:      # عليه: بالأحمر
                            it.setForeground(QtGui.QBrush(
                                QtGui.QColor("#a4262c")))
                    if key == "status":
                        it.setToolTip(
                            "مرحّل: أرقامه كما نزلت بقيده ولا تتغيّر —"
                            " وتعديلها بزرّ «✎ تعديل»"
                            if r.get("is_posted") else
                            "لم يُنزَل راتب هذا الشهر بعد")
                        if r.get("is_posted"):
                            it.setForeground(QtGui.QBrush(
                                QtGui.QColor("#107c10")))
                    if not ro:
                        it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                    if ro:
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                        it.setBackground(_shade("disBg")
                                         or QtCore.Qt.lightGray)
                    # 5.12.145: راتبٌ مرحّل — أرقامه المسجَّلة لا تُكتب في
                    # الجدول؛ نقرٌ مزدوج أو «✎ تعديل» يفتح نافذته
                    if table is self.s_table and not ro and key != "name" \
                            and r.get("is_posted"):
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                        it.setToolTip("كما نزل بقيده — نقرٌ مزدوج يفتح"
                                      " نافذة تعديله")
                    if key == "target_amount" and r.get("target_manual") \
                            and not r.get("is_posted"):
                        it.setToolTip("كُتب بيدك — امسح الخانة ليعود من"
                                      " التارجت")
                    if self._other:
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                    # 5.12.15: من «إنتاج العمال» — يُعدَّل هناك لا هنا
                    if (key == "actual_output" and r.get("from_prod")) or (
                            key == "gold_loss" and r.get("loss_from_prod")
                            and not r.get("is_posted")):
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                        it.setBackground(_shade("goldSoft2")
                                         or QtGui.QColor("#F7EFD9"))
                        it.setToolTip(
                            "من «إنتاج العمال»: " + (
                                "مجموع شغله (مفنش الأول + الثاني)"
                                if key == "actual_output" else "خياسه")
                            + " — يُعدَّل هناك")
                    table.setItem(i, j, it)
            # صف الإجمالي
            last = len(rows)
            for j, (key, _, _) in enumerate(cols):
                if key in totals_skip:
                    txt = "الإجمالي"
                elif key == "status":
                    n = sum(1 for r in rows if r.get("is_posted"))
                    txt = f"مرحّل {n} من {len(rows)}"
                elif key == "edit":
                    txt = ""
                else:
                    tot = sum(float(r.get(key) or 0) for r in rows)
                    txt = mfg_costs.bal_text(tot) if key == "owed" \
                        else _num(tot)
                it = QtWidgets.QTableWidgetItem(txt)
                it.setTextAlignment(QtCore.Qt.AlignCenter)
                it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                table.setItem(last, j, it)
            # زرّ «✎ تعديل» عند كل مرحّل (4.81)
            keys = [c[0] for c in cols]
            if "edit" in keys:
                ce = keys.index("edit")
                for i, r in enumerate(rows):
                    if r.get("is_posted") and r.get("employee_id") \
                            and not self._other:
                        b = kit.CellButton(
                            "✎ تعديل", "تعديل راتبه وتاريخ قيده — يُعاد"
                            " قيده هو وحده")
                        b.clicked.connect(functools.partial(
                            self._edit_row, r["employee_id"]))
                        table.setCellWidget(i, ce, b)
            # عددُ الأعمدة قد يتغيّر بين تبويبٍ وآخر، والمُحجِّم يعيد
            # التوزيع عند تغيّره — لكنه لا يسمع تغييراً لم يُصحبه
            # حدثُ حجم، فيُطلب منه صراحةً بعد كل تعبئة.
            f = table.property("_fitter")
            if f is not None:
                try:
                    f.refit()
                except Exception:
                    pass
        finally:
            self._loading = False

    def _read(self, table, cols, rows):
        """يقرأ القيم المُدخلة من الجدول إلى الصفوف."""
        for i, r in enumerate(rows):
            if rows is self.salary_rows and r.get("is_posted"):
                continue                  # المسجَّل بدقّته لا بما يُعرض منه
            for j, (key, _, ro) in enumerate(cols):
                if ro or key == "name":
                    continue
                it = table.item(i, j)
                if it is None:
                    continue
                try:
                    r[key] = _val(it.text())
                except ValueError:
                    r[key] = 0.0
        return rows

    # ══════════ الأحداث ══════════
    def on_target_edit(self, *_):
        if self._loading:
            return
        self._mark_dirty("t")
        self._read(self.t_table, TARGET_COLS, self.target_rows)
        for r in self.target_rows:
            r.update(mfg_costs.compute_target_row(r))
        cur = (self.t_table.currentRow(), self.t_table.currentColumn())
        self._fill(self.t_table, TARGET_COLS, self.target_rows)
        self.t_table.setCurrentCell(*cur)

    def set_days_all(self):
        """«⤓ للكل»: عدد الأيام في عمود «أيام» لكل العمال (5.12.15)."""
        n = int(self.days_all.value())
        try:
            from ui.widgets.common import save_pref
            save_pref("mfg.days_all", str(n), (self.user or {}).get("username"))
        except Exception:
            pass
        self._read(self.t_table, TARGET_COLS, self.target_rows)
        for r in self.target_rows:
            r["month_days"] = n
            r.update(mfg_costs.compute_target_row(r))
        self._fill(self.t_table, TARGET_COLS, self.target_rows)
        self._mark_dirty("t")

    def on_salary_edit(self, *_):
        if self._loading:
            return
        col = self.s_table.currentColumn()
        edited = SALARY_COLS[col][0] if 0 <= col < len(SALARY_COLS) else ""
        if edited == "name":
            self._rename_worker()
            return
        self._mark_dirty("s")
        cur_row = self.s_table.currentRow()
        if 0 <= cur_row < len(self.salary_rows):
            self._edited.add(self.salary_rows[cur_row].get("employee_id"))
        self._read(self.s_table, SALARY_COLS, self.salary_rows)
        for i, r in enumerate(self.salary_rows):
            # الكتابة في خانة الخصم تعني خصماً يدوياً يتجاوز المعادلة
            if i == cur_row:
                r.pop("rec", None)       # عُدّل: لا يبقى على أرقام قيده
                if edited == "deduction":
                    r["deduction_manual"] = r.get("deduction") or 0
                # تعديل الأساسي يُعيد الحساب التلقائي — لصاحب الصف وحده
                # (5.12.145: كان يمسح الخصم المكتوب لكل العمال)
                elif edited == "basic_salary":
                    r["deduction_manual"] = 0
                elif edited == "target_amount":
                    auto = self._auto_target(r)
                    it = self.s_table.item(i, self.s_table.currentColumn())
                    if not (it.text() if it else "").strip():
                        r["target_amount"] = auto     # خانةٌ مُسحت
                    r["target_manual"] = int(
                        abs(float(r["target_amount"] or 0) - auto) >= 0.005)
            r.update(mfg_costs.compute_salary_row(r))
        cur = (self.s_table.currentRow(), self.s_table.currentColumn())
        self._fill(self.s_table, SALARY_COLS, self.salary_rows)
        self.s_table.setCurrentCell(*cur)
        self._update_total()

    def _auto_target(self, row):
        """حوافزه من شاشة التارجت — ما يملأ العمود ما لم يُكتب باليد."""
        return next((float(t.get("difference") or 0)
                     for t in self.target_rows
                     if t.get("employee_id") == row.get("employee_id")), 0.0)

    def _rename_worker(self):
        """اسمٌ يُكتب في الخانة يُعاد تسميته في **دليل الحسابات**.

        الاسم يُخزَّن في ثلاثة مواضع: الحساب، والجهة، وسجلّ الموظف.
        فتغييرُه هنا وحده يجعل الجدول يقول اسماً وكشفُ الحساب آخر —
        ولا يُصدَّق نظامٌ يسمّي الرجل باسمين. لذلك يمرّ التعديل من
        `coa.rename_account` وهو الذي يُزامن المواضع الثلاثة.
        """
        r = self.s_table.currentRow()
        it = self.s_table.item(r, 0)
        if it is None or not (0 <= r < len(self.salary_rows)):
            return
        new = str(it.text()).strip()
        row = self.salary_rows[r]
        old = str(row.get("name") or "").strip()
        if not new or new == old:
            self._fill(self.s_table, SALARY_COLS, self.salary_rows)
            return
        try:
            from models import coa
            with db() as conn:
                ent = conn.execute(
                    "SELECT account_id FROM entities WHERE employee_id=?"
                    " AND is_deleted=0", (row.get("employee_id"),)
                ).fetchone()
                if not ent or not ent["account_id"]:
                    raise ValueError(f"«{old}» بلا حساب في الشجرة")
                coa.rename_account(conn, ent["account_id"], new,
                                   self.user["username"])
            info(self, f"أُعيدت التسمية: «{old}» ← «{new}»\n"
                       "وتبعها اسمُ الحساب في الدليل وكشوفه.")
        except Exception as e:
            err(self, e)
        self.reload()

    # ══════════ الحفظ التلقائي ══════════
    def _mark_dirty(self, which):
        self._dirty[which] = True
        self.save_state.setText("✎ تعديلٌ لم يُحفظ بعد")

    def autosave(self, quiet=True):
        """يحفظ ما عُدِّل في التارجت والرواتب — بلا زرّ ولا سؤال.

        يُستدعى عند الانتقال بين التبويبين، وعند تبديل الشهر (قبل تحميل
        الجديد، فيُحفظ في شهره هو)، وعند الخروج من الشاشة. وما لم يُعدَّل
        لا يُكتب. ويعيد False إن تعذّر الحفظ (والخطأ يُعرض).
        """
        per = self._loaded_period or self.period()
        if not (self._dirty["t"] or self._dirty["s"]):
            return True
        try:
            if self._dirty["t"]:
                self._read(self.t_table, TARGET_COLS, self.target_rows)
                for r in self.target_rows:
                    r.update(mfg_costs.compute_target_row(r))
            if self._dirty["s"]:
                self._read(self.s_table, SALARY_COLS, self.salary_rows)
                for r in self.salary_rows:
                    r.update(mfg_costs.compute_salary_row(r))
            with db() as conn:
                if self._dirty["t"]:
                    mfg_costs.save_targets(conn, per, self.target_rows,
                                           self.user["username"])
                if self._dirty["s"]:
                    mfg_costs.save_salaries(conn, per, self.salary_rows,
                                            self.user["username"],
                                            edited=self._edited)
            self._dirty = {"t": False, "s": False}
            self._edited = set()
            self.save_state.setText("✔ حُفظ تلقائياً")
            return True
        except Exception as e:
            err(self, e)
            return False

    def _tab_key(self, i=None):
        """التبويب بهويته لا برقمه: prod · target · salary · summary · dept."""
        w = self.tabs.widget(self.tabs.currentIndex() if i is None else i)
        return {id(getattr(self, "prod", None)): "prod",
                id(getattr(self, "_w_target", None)): "target",
                id(getattr(self, "_w_salary", None)): "salary",
                id(getattr(self, "_w_summary", None)): "summary",
                id(getattr(self, "dept", None)): "dept"}.get(id(w), "")

    def _tab_changed(self, i):
        prev, self._tab_now = self._tab_now, i
        key, pkey = self._tab_key(i), self._tab_key(prev)
        # أزرار إضافة العامل وإزالته وترتيبه لجدولَي التارجت والرواتب —
        # ولإنتاج العمال أزراره في تبويبه
        for b in getattr(self, "_head2", []):
            b.setVisible(key in ("target", "salary"))
        if prev == i:
            return
        if pkey == "prod":
            # الإنتاج يغذّي «الفعلي» و«الفاقد/ذهب»: يُحفظ ثم يُعاد التحميل
            changed = getattr(self.prod, "_dirty", False)
            self.prod.autosave()
            if changed:
                self.reload()
                return
        if self._dirty["t"] or self._dirty["s"]:
            # التارجت يغذّي الرواتب: بعد حفظه يُعاد التحميل فيظهر أثره
            self.reload()
        if key == "dept":
            self.dept.load()

    def _period_changed(self, *_):
        # تاريخ القيد يتبع الشهر: آخر يومٍ فيه (يُعدَّل في نافذة الإنزال)
        try:
            self.s_date.setDate(self._month_end())
        except Exception:
            pass
        self.save_state.setText("")
        if getattr(self, "prod", None) is not None:
            self.prod.period_changed()
        self.reload()
        if getattr(self, "dept", None) is not None and \
                self._tab_key() == "dept":
            self.dept.load()

    def _reload_saving(self):
        self.reload()
        if getattr(self, "prod", None) is not None:
            self.prod.autosave()
            self.prod.load()

    def on_close(self):
        """يُستدعى عند مغادرة الشاشة (`LazyScreen.release`)."""
        self.autosave()
        if getattr(self, "prod", None) is not None:
            self.prod.autosave()
        if getattr(self, "dept", None) is not None:
            self.dept.autosave()

    def hideEvent(self, e):
        # الخروج من الشاشة إلى غيرها يُخفيها — فيُحفظ ما كُتب
        try:
            self.autosave()
            if getattr(self, "prod", None) is not None:
                self.prod.autosave()
            if getattr(self, "dept", None) is not None:
                self.dept.autosave()
        except Exception:
            pass
        super().hideEvent(e)

    # ══════════ من يظهر في كل جدول (4.54) ══════════
    def _section(self):
        """الجدول المعروض: التارجت أو الرواتب."""
        key = self._tab_key()
        if key == "target":
            return "target", self.t_table, self.target_rows
        if key == "salary":
            return "salary", self.s_table, self.salary_rows
        raise ValueError("الإضافة والإزالة في جدولَي التارجت والرواتب")

    def add_staff(self):
        """يعيد من أُزيل من الجدول المعروض، أو يضيف إليه موظفاً."""
        try:
            sec, _t, _rows = self._section()
            if not self.autosave():
                return
            per = self.period()
            with db(readonly=True) as conn:
                people = mfg_costs.available_people(conn, sec, per)
            label = mfg_costs.SECTIONS[sec]
            if not people:
                raise ValueError(f"كل العمال والموظفين ظاهرون في جدول "
                                 f"{label}")
            items = [f"{p['name']}"
                     + ("   — مُزال (إعادة)" if p["hidden"] else "")
                     + ("" if p["kind"] == "worker" else "   · إدارة")
                     for p in people]
            txt, ok = QtWidgets.QInputDialog.getItem(
                self, f"إضافة إلى جدول {label}",
                "اختر من يُعاد أو يُضاف — يظهر صفُّه حتى تزيله:",
                items, 0, False)
            if not ok or not txt or txt not in items:
                return
            pick = people[items.index(txt)]
            with db() as conn:
                mfg_costs.add_person(conn, sec, pick["id"],
                                     self.user["username"], period=per)
            self.reload()
            self.save_state.setText(f"✔ أُضيف «{pick['name']}» لجدول "
                                    f"{label}")
        except Exception as e:
            err(self, e)

    def drop_staff(self):
        """يُزيل المحدَّد من الجدول المعروض — حسابُه وقيودُه باقية."""
        try:
            sec, table, rows = self._section()
            r = table.currentRow()
            if not (0 <= r < len(rows)):
                raise ValueError("اختر عاملاً أو موظفاً من الجدول أولاً")
            row = rows[r]
            label = mfg_costs.SECTIONS[sec]
            extra = ("\nلا ينزل له راتبٌ ما دام مُزالاً."
                     if sec == "salary" else "")
            if not ask(self, f"إزالة «{row.get('name')}» من جدول {label} من"
                             f" شهر {self.period_label()} وما بعده؟"
                             f"{extra}\nوالأشهر التي قبله كما هي."
                             "\n\nلا يُحذف حسابه ولا قيوده — "
                             "ويعود بزرّ «➕ إضافة / إعادة» متى شئت "
                             "(بعد عودته من الإجازة مثلاً)."):
                return
            if not self.autosave():
                return
            with db() as conn:
                mfg_costs.remove_person(conn, sec, row.get("employee_id"),
                                        self.user["username"],
                                        period=self.period())
            self.reload()
            self.save_state.setText(f"✔ أُزيل «{row.get('name')}» من جدول "
                                    f"{label}")
        except Exception as e:
            err(self, e)

    # ══════════ كشف حساب العامل ══════════
    def peek_ledger(self, row=None, col=None):
        """نقرٌ مزدوج على «عليه (مدين)» يفتح كشف حساب العامل.

        العمود يقول رقماً، وهذه النافذة تقول **من أين جاء**: راتبٌ
        مُرحَّل هنا وسندُ صرفٍ هناك. فمن رأى رقماً استغربه وجد جوابه
        في نقرةٍ واحدة بدل أن يخرج إلى شاشة كشف الحساب ويبحث.
        """
        try:
            keys = [c[0] for c in SALARY_COLS]
            r = row if row is not None else self.s_table.currentRow()
            if col is not None and keys[col] not in ("owed", "due", "name"):
                if 0 <= r < len(self.salary_rows) and not self._other and \
                        self.salary_rows[r].get("is_posted"):
                    self._edit_row(self.salary_rows[r]["employee_id"])
                return
            if not (0 <= r < len(self.salary_rows)):
                raise ValueError("اختر عاملاً من الجدول أولاً")
            person = self.salary_rows[r]
            with year_db.reader(self._day()) as (conn, _y):
                rows = mfg_costs.month_statement(
                    conn, person.get("employee_id"), self.period())
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle(f"كشف حساب: {person.get('name')} — إلى آخر"
                               f" {self.period_label()}")
            dlg.resize(820, 480)
            t = make_table()
            cols = ["التاريخ", "العملية", "الجهة/البيان", "مدين",
                    "دائن", "الرصيد"]
            t.setColumnCount(len(cols))
            t.setHorizontalHeaderLabels(cols)
            t.setRowCount(len(rows))
            for i, x in enumerate(rows):
                d = float(x.get("cd") or 0)
                c = float(x.get("cc") or 0)
                vals = (x.get("date", ""), x.get("op", ""),
                        (x.get("desc") or x.get("name") or ""),
                        _num(d) if d else "", _num(c) if c else "",
                        _num(x.get("cbal") or 0))
                for j, v in enumerate(vals):
                    it = QtWidgets.QTableWidgetItem(_nf.txt(v))
                    it.setTextAlignment(
                        QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter
                        if j == 2 else QtCore.Qt.AlignCenter)
                    t.setItem(i, j, it)
            from ui.widgets.common import shade_balance
            shade_balance(t, (5,))       # 5.7.5: عمود الرصيد مظلّل
            bal = float(rows[-1].get("cbal") or 0) if rows else 0.0
            lbl = big_label(
                f"الرصيد آخر {self.period_label()}: {_num(abs(bal))} ريال  "
                + ("عليه (مدين)" if bal > 0.004 else
                   "له (دائن)" if bal < -0.004 else "صفر"))
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addWidget(lbl)
            from ui.widgets.common import scroll_to_latest, statement_table
            statement_table(t, 0)            # 5.11.3
            lay.addWidget(t, 1)
            box = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Close)
            box.rejected.connect(dlg.reject)
            lay.addWidget(box)
            try:
                from ui.widgets.table_fit import fit_columns
                fit_columns(t, [13, 15, 33, 13, 13, 13])
            except Exception:
                pass
            scroll_to_latest(t)              # 5.11.3: آخر العمليات
            dlg.exec_()
        except Exception as e:
            err(self, e)

    # ══════════ ترتيب الأسماء ══════════
    def move_staff(self, delta):
        """يحرّك العامل المحدَّد في ترتيب الجدولين معاً.

        الترتيب واحدٌ للتارجت وللرواتب: لو اختلفا لقرأ المستخدم
        الاسم في سطرٍ هنا وسطرٍ آخر هناك، فيُقارن صفّاً بصفٍّ ليس له.
        وهو عرضٌ محض — لا يمسّ راتباً ولا قيداً.
        """
        try:
            salary = self._tab_key() == "salary"
            table = self.s_table if salary else self.t_table
            rows = self.salary_rows if salary else self.target_rows
            if self._tab_key() not in ("target", "salary"):
                raise ValueError("الترتيب في جدولَي التارجت والرواتب")
            i = table.currentRow()
            if not (0 <= i < len(rows)):
                raise ValueError("اختر عاملاً من الجدول أولاً")
            j = i + delta
            if not (0 <= j < len(rows)):
                return
            order = [r.get("employee_id") for r in rows
                     if r.get("employee_id")]
            if len(order) != len(rows):
                raise ValueError("تعذّر قراءة ترتيب الأسماء")
            order[i], order[j] = order[j], order[i]
            # الأسماء التي لا تظهر في هذا الجدول تبقى خلفهم بترتيبها
            rest = [x for x in mfg_costs.load_staff_order()
                    if x not in set(order)]
            mfg_costs.save_staff_order(order + rest)
            self.reload()
            table.setCurrentCell(j, 0)
        except Exception as e:
            err(self, e)

    def _update_total(self):
        tot = sum(float(r.get("net_salary") or 0) for r in self.salary_rows)
        ow = sum(float(r.get("owed") or 0) for r in self.salary_rows)
        n = len([r for r in self.salary_rows
                 if float(r.get("net_salary") or 0)])
        due = sum(float(r.get("due") or 0) for r in self.salary_rows)
        adm = len([r for r in self.salary_rows
                   if float(r.get("net_salary") or 0)
                   and r.get("staff_kind", "worker") != "worker"])
        who = (f"{n - adm} عامل · {adm} إدارة" if adm else f"{n} عامل")
        self.s_total.setText(
            f"{who}   |   الصافي: {_nf.f2(tot)}   |   الرصيد: "
            f"{mfg_costs.bal_text(ow) or '0.00'}   |   المستحق: "
            f"{_nf.f2(due)} ريال")

    # ══════════ الإجراءات ══════════
    def reload(self):
        # كل إعادة تحميل (شهرٌ آخر · ترتيب · إضافة حساب) تحفظ ما كُتب
        # أولاً في شهره — وإن تعذّر الحفظ لا يُمحى ما كُتب
        if not self.autosave():
            return
        try:
            per = self.period()
            if not year_db.other_year(self._day()):
                with db() as conn:
                    mfg_costs.freeze_posted(conn)
            with year_db.reader(self._day()) as (conn, other):
                self.target_rows = mfg_costs.list_targets(conn, per)
                self.salary_rows = mfg_costs.list_salaries(conn, per)
                pd = mfg_costs.posted_date(conn, per)
            self._set_other(other)
            self._loaded_period = per
            self._dirty = {"t": False, "s": False}
            self._edited = set()
            # شهرٌ نزلت رواتبه: يظهر تاريخ قيوده لا آخرُ الشهر (4.82)
            try:
                if pd:
                    self.s_date.setDate(
                        QtCore.QDate.fromString(pd, "yyyy-MM-dd"))
                    if not other:
                        self.save_state.setText(
                            f"✔ نزلت رواتبه بتاريخ {pd}")
                self.btn_redate.setEnabled(bool(pd) and not other)
            except Exception:
                pass
            self._fill(self.t_table, TARGET_COLS, self.target_rows)
            self._fill(self.s_table, SALARY_COLS, self.salary_rows)
            self._update_total()
            self._fill_summary()
        except Exception as e:
            err(self, e)

    def _day(self):
        """آخر يومٍ في الشهر المعروض — به تُعرف قاعدة سنته."""
        return mfg_costs.month_end(self.period())

    def _set_other(self, year):
        """شهرٌ من سنةٍ لها قاعدتها: بأرقامه المسجَّلة للاطلاع وحده — كان
        يُقرأ من السنة المفتوحة فيظهر بلا رواتبه ولا سنداته (5.12.145)."""
        self._other = year
        for b in self._write_btns:
            b.setEnabled(not year)
        if year:
            self.save_state.setText(f"📅 من سنة {year} — للاطلاع؛ والتعديل"
                                    " بعد الانتقال إليها من «📅» بالأعلى")

    def _fill_summary(self):
        """ملخص القسم: الاسم · المبلغ · الذهب، مع صف إجمالي."""
        from ui.widgets.common import fill
        try:
            with year_db.reader(self._day()) as (conn, _y):
                rows = mfg_costs.summary(conn, self.period())
        except Exception:
            rows = []
        fill(self.sum_table, ["الاسم", "المبلغ", "الذهب"],
             [(n, _num(c), _num(g)) for n, c, g in rows])
        # إبراز صف الإجمالي
        last = self.sum_table.rowCount() - 1
        if last >= 0:
            for j in range(self.sum_table.columnCount()):
                it = self.sum_table.item(last, j)
                if it:
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
        return

    def _fill_summary_old(self):
        from ui.widgets.common import fill
        t = self.target_rows
        s = self.salary_rows
        exp = sum(float(r.get("expected_output") or 0) for r in t)
        act = sum(float(r.get("actual_output") or 0) for r in t)
        rows = [
            ("عدد العمال", f"{len(t)}"),
            ("إجمالي الساعات", _num(sum(float(r.get('hours') or 0)
                                        for r in t))),
            ("إجمالي الغياب", _num(sum(float(r.get('absence') or 0)
                                       for r in t))),
            ("المفترض إنتاجه", _num(exp)),
            ("الإنتاج الفعلي", _num(act)),
            ("الحوافز", _num(act - exp)),
            ("نسبة الإنجاز", f"{(act / exp * 100):,.1f}%" if exp else "—"),
            ("إجمالي الرواتب الأساسية",
             _num(sum(float(r.get('basic_salary') or 0) for r in s))),
            ("إجمالي الإضافي",
             _num(sum(float(r.get('overtime') or 0) for r in s))),
            ("إجمالي الخصومات",
             _num(sum(float(r.get('deduction') or 0)
                      + float(r.get('gold_deduction') or 0) for r in s))),
            ("إجمالي السحوبات",
             _num(sum(float(r.get('draw_cash') or 0)
                      + float(r.get('draw_bank') or 0) for r in s))),
            ("إجمالي الرواتب الصافية",
             _num(sum(float(r.get('net_salary') or 0) for r in s))),
        ]
        fill(self.sum_table, ["البند", "القيمة"], rows)

    def save_targets(self):
        try:
            self._read(self.t_table, TARGET_COLS, self.target_rows)
            for r in self.target_rows:
                r.update(mfg_costs.compute_target_row(r))
            with db() as conn:
                n = mfg_costs.save_targets(conn, self.period(),
                                           self.target_rows,
                                           self.user["username"])
            self._dirty["t"] = False
            self.save_state.setText(f"✔ حُفظ تارجت {n} عامل")
            self.reload()
        except Exception as e:
            err(self, e)

    def save_salaries(self):
        try:
            self._read(self.s_table, SALARY_COLS, self.salary_rows)
            for r in self.salary_rows:
                r.update(mfg_costs.compute_salary_row(r))
            with db() as conn:
                n = mfg_costs.save_salaries(conn, self.period(),
                                            self.salary_rows,
                                            self.user["username"],
                                            edited=self._edited)
            self._dirty["s"] = False
            self._edited = set()
            self.save_state.setText(f"✔ حُفظت رواتب {n} عامل")
            self.reload()
        except Exception as e:
            err(self, e)

    def _month_end(self):
        """آخر يوم في الشهر المختار — التاريخ المعتاد لقيد الرواتب."""
        import calendar
        y, m = int(self.year.value()), int(self.month.currentData())
        return QtCore.QDate(y, m, calendar.monthrange(y, m)[1])

    def _ask_post(self, pending):
        """نافذة الإنزال (4.81): من يُنزَل راتبه وصافيه، وتاريخ القيد ظاهرٌ
        يُعدَّل قبل الترحيل. تعيد التاريخ أو None عند الإلغاء."""
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(f"إنزال رواتب شهر {self.period()}")
        dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
        dlg.resize(460, 480)
        d = kit.DateEdit()
        d.setCalendarPopup(True)
        d.setDisplayFormat("yyyy-MM-dd")
        d.setDate(self.s_date.date())
        # 5.12.82: مربّعٌ عند كل اسم — يُنزَل راتب شخصٍ واحد أو بعضهم أو
        # الكل (كلهم محدَّدون افتراضاً)، والباقون يبقون معلّقين لوقتهم
        t = make_table()
        t.setColumnCount(2)
        t.setHorizontalHeaderLabels(["الاسم", "الصافي (ريال)"])
        t.setRowCount(len(pending))
        for i, r in enumerate(pending):
            nm = QtWidgets.QTableWidgetItem(str(r["name"]))
            nm.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsUserCheckable)
            nm.setCheckState(QtCore.Qt.Checked)
            nm.setData(QtCore.Qt.UserRole, int(r["employee_id"]))
            t.setItem(i, 0, nm)
            it = QtWidgets.QTableWidgetItem(f"{_nf.f2(float(r['net_salary']))}")
            it.setTextAlignment(QtCore.Qt.AlignCenter)
            t.setItem(i, 1, it)
        note = QtWidgets.QLabel()
        note.setWordWrap(True)

        def picked():
            return [i for i in range(t.rowCount())
                    if t.item(i, 0).checkState() == QtCore.Qt.Checked]

        def upd(*_):
            rows = picked()
            tot = sum(float(pending[i]["net_salary"]) for i in rows)
            note.setText(
                f"المحدَّد: {len(rows)} من {len(pending)} · الإجمالي "
                f"{_nf.f2(tot)} ريال\nحدّد من تريد إنزال راتبه الآن — شخصاً"
                " واحداً أو الكل؛ وغير المحدَّد يبقى معلّقاً تُنزله متى شئت."
                "\nلكل شخص قيدٌ مستقل باسمه: مدين مصروف الرواتب · دائن"
                " حسابه، ويبقى قابلاً للتعديل بزرّ «✎ تعديل» عند اسمه.")
            ok.setEnabled(bool(rows))
            ok.setText(f"📥 إنزال رواتب المحدَّدين ({len(rows)})"
                       if 0 < len(rows) < len(pending) else "📥 إنزال الرواتب")

        def set_all(state):
            for i in range(t.rowCount()):
                t.item(i, 0).setCheckState(state)

        b_all = kit.PushButton("✔ تحديد الكل")
        b_all.setObjectName("ghost")
        b_all.clicked.connect(lambda: set_all(QtCore.Qt.Checked))
        b_none = kit.PushButton("✖ إلغاء التحديد")
        b_none.setObjectName("ghost")
        b_none.clicked.connect(lambda: set_all(QtCore.Qt.Unchecked))
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        ok = box.button(QtWidgets.QDialogButtonBox.Ok)
        box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        t.itemChanged.connect(upd)
        row = WrapRow()
        row.addWidget(QtWidgets.QLabel("تاريخ القيد:"))
        row.addWidget(d)
        row.addStretch(1)
        row.addWidget(b_all)
        row.addWidget(b_none)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addLayout(row)
        lay.addWidget(t, 1)
        lay.addWidget(note)
        lay.addWidget(box)
        upd()
        self._post_dlg = (dlg, d, t)       # للاختبار
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return None
        self._post_only = [int(t.item(i, 0).data(QtCore.Qt.UserRole))
                           for i in picked()]
        return dstr(d)

    def redate_posted(self):
        """يطبّق تاريخ القيد المكتوب أعلاه على قيود الشهر المرحّلة كلها."""
        try:
            if self._dirty["s"] and not self.autosave():
                return
            per, date = self.period(), dstr(self.s_date)
            with db(readonly=True) as conn:
                n = sum(1 for r in mfg_costs.list_salaries(conn, per)
                        if r.get("is_posted"))
            if not n:
                raise ValueError(f"لا رواتب مرحّلة لشهر {per}")
            if not ask(self, f"تغيير تاريخ قيود رواتب شهر {per} المرحّلة"
                             f" ({n}) إلى {date}؟\n\nالمبالغ كما هي —"
                             " يتغيّر التاريخ وحده."):
                return
            with db() as conn:
                k = mfg_costs.redate_salaries(conn, per, date,
                                              self.user["username"])
            info(self, f"تغيّر تاريخ {k} قيداً إلى {date}." if k else
                       "كل القيود بهذا التاريخ أصلاً.")
            self.reload()
        except Exception as e:
            err(self, e)

    def load_document(self, source_id):
        """5.12.144: من كشف الحساب — يفتح شهر الراتب ونافذة تعديله."""
        try:
            with db(readonly=True) as conn:
                r = conn.execute("SELECT period, employee_id FROM"
                                 " mfg_salaries WHERE id=?",
                                 (source_id,)).fetchone()
            if not r:
                raise ValueError("سطر هذا الراتب غير موجود — حدّث الكشف")
            i = self.tabs.indexOf(self._w_salary)
            if i < 0 or not self.tabs.isTabVisible(i):
                raise ValueError("قسم «الرواتب» غير مفعّل في هذا الحساب"
                                 " — يفعّله المدير العام من «الحسابات"
                                 " والإيقاف».")
            self.tabs.setCurrentIndex(i)
            year, month = (int(x) for x in str(r["period"]).split("-")[:2])
            if self.period() != r["period"]:
                for w, v in ((self.year, year), (self.month, month)):
                    w.blockSignals(True)
                    w.setValue(v) if w is self.year else \
                        w.setCurrentIndex(w.findData(v))
                    w.blockSignals(False)
                self._period_changed()
            self._edit_row(r["employee_id"])
        except Exception as e:
            err(self, e)

    def _edit_row(self, employee_id):
        """نافذة تعديل راتب عاملٍ مرحّل وتاريخ قيده (4.81)."""
        try:
            if self._dirty["s"] and not self.autosave():
                return
            per = self.period()
            r = next((x for x in self.salary_rows
                      if x.get("employee_id") == employee_id), None)
            if r is None:
                raise ValueError("العامل ليس في الجدول")
            with db(readonly=True) as conn:
                cur_date = mfg_costs.entry_date_of(conn, per, employee_id)
            dlg = SalaryEditDialog(self, r, cur_date)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            with db() as conn:
                res = mfg_costs.edit_posted_salary(
                    conn, per, employee_id, dlg.values(),
                    self.user["username"], entry_date=dlg.date())
                now = conn.execute(
                    "SELECT entry_id FROM mfg_salaries WHERE period=? AND"
                    " employee_id=?", (per, employee_id)).fetchone()
            posted(self, f"عُدّل راتب {r['name']}: الصافي {_nf.f2(res['net'])}"
                       " ريال\n" + ("وأُعيد قيده بالصافي والتاريخ الجديدين."
                                    if res.get("entry_id") else
                                    "لم يتغيّر الصافي ولا التاريخ — القيد"
                                    " كما هو."),
                   "manual", now["entry_id"] if now else None, editing=True)
            self.reload()
        except Exception as e:
            err(self, e)

    def post_salaries(self):
        """يرحّل الرواتب بقيدٍ مستقل لكل عامل (سطران باسمه)."""
        try:
            if self._dirty["t"] and not self.autosave():
                return
            self._read(self.s_table, SALARY_COLS, self.salary_rows)
            # قيدٌ حُذف من كشف العامل والشاشة مفتوحة: الوسم يُقرأ الآن
            with db(readonly=True) as conn:
                mfg_costs.refresh_posted(conn, self.period(),
                                         self.salary_rows)
            for r in self.salary_rows:
                r.update(mfg_costs.compute_salary_row(r))
            pending = [r for r in self.salary_rows
                       if float(r.get("net_salary") or 0)
                       and not r.get("is_posted")]
            if not pending:
                raise ValueError(
                    "لا توجد رواتب معلّقة — ربما رُحّلت مسبقاً")
            self._post_only = None          # الكل ما لم تُحدِّد النافذة
            date = self._ask_post(pending)
            if not date:
                return
            self.s_date.setDate(QtCore.QDate.fromString(date, "yyyy-MM-dd"))
            with db() as conn:
                mfg_costs.save_salaries(conn, self.period(),
                                        self.salary_rows,
                                        self.user["username"],
                                        edited=self._edited)
                res = mfg_costs.post_salaries(
                    conn, self.period(), self.user["username"],
                    entry_date=date, rows=self.salary_rows,
                    only=getattr(self, "_post_only", None))
            self._dirty["s"] = False
            self._edited = set()
            left = len(pending) - res["count"]
            info(self, f"تم الترحيل.\nعدد القيود: {res['count']}"
                       f" — قيدٌ لكل شخص\n"
                       + (f"وبقي {left} معلّقاً — تُنزل رواتبهم متى شئت.\n"
                          if left > 0 else "") +
                       f"الإجمالي: {_nf.f2(res['total'])} ريال\n\n"
                       f"يظهر عند كل اسمٍ «✔ مرحّل»، وفي كشف حسابه راتبه "
                       f"دائناً مقابل مصروف الرواتب.")
            self.reload()
        except Exception as e:
            err(self, e)

    def print_current(self):
        """يطبع التبويب المعروض حالياً بقالبه الخاص."""
        key = self._tab_key()
        if key == "prod":
            return self.prod.print()
        if key == "dept":
            return self.dept.print()
        try:
            from services import print_manager
            kinds = {"target": "mfg_target", "salary": "mfg_salary",
                     "summary": "mfg_summary"}
            kind = kinds.get(key, "mfg_summary")
            self._read(self.t_table, TARGET_COLS, self.target_rows)
            self._read(self.s_table, SALARY_COLS, self.salary_rows)
            for r in self.target_rows:
                r.update(mfg_costs.compute_target_row(r))
            for r in self.salary_rows:
                r.update(mfg_costs.compute_salary_row(r))
            print_manager.preview_document(
                self, kind, 0, period=self.period(),
                targets=self.target_rows, salaries=self.salary_rows)
        except Exception as e:
            err(self, e)

    def period_label(self):
        return f"{MONTHS[self.month.currentIndex()]} {int(self.year.value())}"

    def refresh(self):
        self.reload()
        self.prod.recolor()
        if self._tab_key() == "dept":      # قد يكون هو أول الظاهر (الخطة)
            self.dept.load()
