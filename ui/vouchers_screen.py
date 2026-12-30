# -*- coding: utf-8 -*-
"""شاشة السندات: تسديد ذهب (تحويل عيار آلي) ونقد وفرق صافي وخصومات —
توجيه شامل: إلى جهة تعامل (عميل/مورد/شريك/داخلي) أو أي حساب مباشر من
شجرة الحسابات — أداة التسوية المالية والوزنية الوحيدة لسداد الموردين."""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from models import editing, entities, inventory, vouchers
from models.accounts import acc_id, list_postable
from services import drafts, gold_math, karat_view as kv, plan
from ui.widgets import plan_tabs
from ui.widgets import art_strip
from ui.widgets.art_strip import ArtGroup, Meter, meter_height
from ui.widgets.draft_keeper import keep as keep_draft
from services.accounting_engine import account_balance
from ui.widgets.common import (busy, confirm_post, big_label, posted, date_edit, dstr, enter_chain, err,
                               fill, make_table, mspin, reload_combo,
                               search_combo, title_label, wspin)


from ui.widgets.edit_mode import EditModeMixin
from services import numfmt as _nf
from ui.widgets.wrap_row import WrapRow

DRAFT_KEY = "vouchers"


def _signed(v, plus=False):
    """الرقم بإشارته في مكانها: LRM قبلها، فلا تُقرأ «300-» في سطرٍ عربي."""
    v = float(v or 0)
    if abs(v) < 0.005:
        return "0.00"
    return ("\u200e-" if v < 0 else "\u200e+" if plus else "") \
        + _nf.f2(abs(v))


def _mark(lb, v):
    """لون الخانة: موجبٌ · سالبٌ (أحمر) · صفرٌ باهت."""
    on = "neg" if v <= -0.005 else "yes" if v >= 0.005 else "no"
    if lb.property("has") != on:
        lb.setProperty("has", on)
        lb.style().unpolish(lb)
        lb.style().polish(lb)


def _sub(t):
    lbl = QtWidgets.QLabel(t)
    lbl.setObjectName("cardSub")
    lbl.setAlignment(QtCore.Qt.AlignCenter)
    return lbl


class NewGoldAccountDialog(QtWidgets.QDialog):
    """5.12.81: حساب ذهبٍ جديد **باسمه** من لوحة الذهب نفسها — «الأمانات»
    مثلاً: يُضاف تحت «الذهب والمخازن» بقياسٍ وزني، فيُرحَّل إليه ذهب السند
    بعياراته ولا تُمسّ صناديق الكسر."""

    def __init__(self, parent=None, username=""):
        super().__init__(parent)
        from ui.tax_trade_kit import field, hbox
        self.setWindowTitle("حساب ذهبٍ جديد")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.username = username
        self.account_id = None
        self.name = kit.LineEdit()
        self.name.setPlaceholderText("مثال: الأمانات · مخزن المعرض")
        ok = kit.PushButton("✔ إضافة")
        ok.clicked.connect(self._save)
        cancel = kit.PushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(field("اسم الحساب", self.name))
        note = QtWidgets.QLabel(
            "يُضاف تحت «الذهب والمخازن» في دليل الحسابات بقياسٍ وزني، ويظهر "
            "في «حساب الذهب» بالسندات وله كشف حسابٍ مستقل. ذهب السند يدخله "
            "بوزنه الفعلي وعياره — وصناديق الكسر لا تتأثر.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addLayout(hbox(ok, cancel, stretch=[1, 0]))
        self.resize(420, 200)
        self.name.setFocus()

    def _save(self):
        try:
            from models import coa
            from models.accounts import GOLD_GROUP, acc_id
            with db() as conn:
                res = coa.add_sub_account(
                    conn, acc_id(conn, GOLD_GROUP), self.name.text().strip(),
                    self.username)
            self.account_id = res["id"]
            self.accept()
        except Exception as e:
            err(self, e)


def new_gold_account(parent, username=""):
    """يفتح نافذة حساب الذهب الجديد — ويعيد معرّفه (أو None)."""
    dlg = NewGoldAccountDialog(parent, username)
    if dlg.exec_() == QtWidgets.QDialog.Accepted:
        return dlg.account_id
    return None


NOTE_COL = 5                # عمود «البيان» في جدول أسطر السند


# 5.12.143: أقسامها في خطة الحساب
PLAN_KEY = "سندات قبض/صرف"
PLAN_KINDS = {"receipt": "سند قبض", "payment": "سند صرف"}


class VouchersScreen(EditModeMixin, QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user

        self.kind = kit.ComboBox()
        self.kind.addItem("سند قبض (نستلم)", "receipt")
        self.kind.addItem("سند صرف (ندفع)", "payment")
        plan_tabs.limit(self.kind, PLAN_KEY, PLAN_KINDS)
        self.kind.currentIndexChanged.connect(self.kind_changed)
        # 5.2.2: القبض أخضر والصرف أحمر — في الخانة وفي شريط الشاشة
        self.kind.currentIndexChanged.connect(lambda *_: self._apply_tone())
        self._apply_tone(notify=False)

        self.target_mode = kit.ComboBox()
        self.target_mode.addItem("جهة تعامل (عميل/مورد/شريك/داخلي)", "entity")
        self.target_mode.addItem("حساب مباشر من شجرة الحسابات", "account")
        self.target_mode.currentIndexChanged.connect(self.mode_changed)

        self.entity_combo = search_combo("اكتب اسم الجهة…")
        self.entity_combo.currentIndexChanged.connect(self.show_balances)
        # 4.82: حقلٌ واحد عام — أيُّ حسابٍ في شجرة الحسابات مباشرةً، وحساب
        # الجهة (عميل · مورد · عامل…) منها: يُعرف بحسابه فيبقى سند الجهة
        # كما كان (رصيدها ومصروف العامل). اختيار «الوجهة» أُلغي
        self.account_combo = search_combo(
            "اكتب رقم الحساب أو اسمه — أي حساب في شجرة الحسابات…")
        self.account_combo.currentIndexChanged.connect(self.show_balances)
        self._acc_ent = {}
        self.target_stack = QtWidgets.QStackedWidget()
        self.target_stack.addWidget(self.entity_combo)
        self.target_stack.addWidget(self.account_combo)

        self.date = date_edit()
        self.balances = big_label()

        # ── شبكة أسطر السند: تسمح بأعيرة مختلفة ونقد في السند الواحد ──
        self.rows = []
        self._note0 = ""             # بيان السند كما فُتح للتعديل

        self.g_weight = wspin()
        self.g_karat = kit.ComboBox()
        # الأعيرة من BOX_CODE فيظهر أي عيار يُضاف مستقبلاً تلقائياً
        for k in sorted(inventory.BOX_CODE):
            self.g_karat.addItem(f"عيار {k}", k)
        # 5.12.145: مع اللوحة الفنية يُقرأ المكافئ في شريطها فوق الخانات
        self.g_equiv = big_label(f"المكافئ بـ{kv.label()}: 0.00 جم")
        self.g_strip = Meter("gold", "الوزن المكتوب", "gold21")
        self.c_strip = Meter("cash", "المبلغ المكتوب", "cash")
        self.g_weight.valueChanged.connect(self.recalc_equiv)
        _ki = self.g_karat.findData(kv.active())
        if _ki >= 0:
            self.g_karat.setCurrentIndex(_ki)
        self.g_karat.currentIndexChanged.connect(self.recalc_equiv)
        self.g_note = kit.LineEdit()
        self.g_note.setPlaceholderText("بيان السطر (اختياري)")
        btn_add_gold = kit.PushButton("➕ إضافة سطر ذهب")
        btn_add_gold.clicked.connect(self.add_gold_row)
        # ══ الترتيب: صفٌّ للسند · لوحتا الذهب والنقد متجاورتين · صفُّ
        # الخصومات بخاناتٍ صغيرة · ثم الجدول والترحيل — كلّه أمام العين
        # بلا تمرير ══
        # 5.12.145: كل لوحةٍ في حاويةٍ من رخام، وفي أعلاها شريطٌ فني يُسجَّل
        # فيه ما يُكتب (السبيكة بعيارها · النقد) وما صار في السند
        # — أو عاديةً كما كانت، من «⚙ عرض» (`_apply_look` يضع الخانات)
        gold_box = self.gold_box = ArtGroup("الذهب")
        QtWidgets.QGridLayout(gold_box)
        self._gold_w = (_sub("الوزن الفعلي (جم)"), _sub("العيار"),
                        _sub("البيان"), btn_add_gold)
        for w in (self.g_strip, self.g_equiv):
            w.setParent(gold_box)      # لا قطعةَ بلا أبٍ فتظهر نافذة
        # 5.12.81: حساب الذهب — صندوق الكسر افتراضاً، أو مخزن ذهبٍ آخر
        # (الأمانات · حسابٌ جديد) فلا تُمسّ صناديق الكسر
        from ui.tax_trade_kit import add_button as _addb
        from ui.tax_trade_kit import pick_combo as _pick
        self.g_acc = _pick("الحساب الذي يدخله ذهب السند أو يخرج منه —"
                           " صندوق الكسر افتراضاً، أو أي حساب ذهبٍ آخر"
                           " (الأمانات مثلاً) فلا تتأثر صناديق الكسر")
        self.g_acc.currentIndexChanged.connect(self._gold_acc_changed)
        self.g_acc_add = _addb("حساب ذهبٍ جديد (الأمانات مثلاً) — تكتب اسمه"
                               " فقط، ويُحفظ ويُختار")
        self.g_acc_add.clicked.connect(self._new_gold_account)
        # 5.12.114: كم في الحساب من كل عيار — الأربعة ظاهرةٌ دائماً في سطرٍ
        # واحد تحت الحساب، لأي حساب ذهبٍ لا لصندوق الكسر وحده؛ ثم رصيده كله
        self.g_acc_bal = QtWidgets.QLabel("")
        self.g_kt = {}
        self.g_kt_box = QtWidgets.QWidget()
        self.g_kt_box.setObjectName("artRowK")
        _kl = QtWidgets.QHBoxLayout(self.g_kt_box)
        _kl.setContentsMargins(0, 0, 0, 0)
        _kl.setSpacing(4)
        for k in [*sorted(inventory.BOX_CODE), None]:
            lb = self.g_acc_bal if k is None else QtWidgets.QLabel("")
            lb.setObjectName("karatChip")
            lb.setAlignment(QtCore.Qt.AlignCenter)
            # لا تُوسّع اللوحة: تأخذ ربع عرضها كيفما كان
            lb.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                             QtWidgets.QSizePolicy.Fixed)
            if k is None:
                lb.setProperty("has", "sum")
                lb.setToolTip("رصيد الحساب المختار كله بمكافئه")
            else:
                lb.setToolTip(f"الوزن الفعلي عيار {k} في الحساب المختار")
                self.g_kt[k] = lb
            _kl.addWidget(lb, 1)
        _ga = self._gold_row = QtWidgets.QWidget()
        _ga.setObjectName("artRow")
        _gl = QtWidgets.QHBoxLayout(_ga)
        _gl.setContentsMargins(0, 0, 0, 0)
        _gl.setSpacing(4)
        _gl.addWidget(QtWidgets.QLabel("حساب الذهب:"))
        _gl.addWidget(self.g_acc, 1)
        _gl.addWidget(self.g_acc_add)

        # تسديد النقد
        self.c_amount = mspin()
        # 5.8.3: الصندوق أو البنك **اختيارٌ فقط** — لا كتابة في الخانة؛ النقر
        # عليها يُظهر الصناديق والبنوك (آخرها إضافةً أولاً)، و«+ إضافة» يُنشئ
        # حساباً جديداً باسمه ويحفظه ويختاره
        from ui.tax_trade_kit import add_button, pick_combo
        self.c_target = pick_combo("الصندوق أو البنك الذي يُقبض فيه النقد أو "
                                   "يُصرف منه — اختر من القائمة")
        self.c_target.addItem("الصندوق الرئيسي (صندوق)", "1400")
        self.c_target.addItem("البنك (بنك)", "1500")
        self.c_target.setCurrentIndex(0)
        from ui.widgets.common import fit_combo_width
        fit_combo_width(self.c_target, cap=300)
        self.c_add = add_button()
        self.c_add.clicked.connect(self._new_cash_target)
        self.c_target_box = QtWidgets.QWidget()
        _ct = QtWidgets.QHBoxLayout(self.c_target_box)
        _ct.setContentsMargins(0, 0, 0, 0)
        _ct.setSpacing(4)
        _ct.addWidget(self.c_target, 1)
        _ct.addWidget(self.c_add)
        self.c_note = kit.LineEdit()
        self.c_note.setPlaceholderText("بيان السطر (اختياري)")
        btn_add_cash = kit.PushButton("➕ إضافة سطر نقد")
        btn_add_cash.clicked.connect(self.add_cash_row)
        cash_box = self.cash_box = ArtGroup("النقد", "cash")
        QtWidgets.QGridLayout(cash_box)
        self._cash_w = (_sub("المبلغ (ريال)"), _sub("الصندوق / البنك"),
                        _sub("البيان"), btn_add_cash)
        _ca = self._cash_row = QtWidgets.QWidget()
        _ca.setObjectName("artRow")
        _cl = QtWidgets.QHBoxLayout(_ca)
        _cl.setContentsMargins(0, 0, 0, 0)
        _cl.setSpacing(4)
        _cl.addWidget(QtWidgets.QLabel("الصندوق / البنك:"))
        # 5.12.114: كم نقدٍ في الحساب المختار — تحته، بإشارته
        self.c_acc_bal = QtWidgets.QLabel("")
        self.c_acc_bal.setObjectName("karatChip")
        self.c_acc_bal.setAlignment(QtCore.Qt.AlignCenter)
        self.c_acc_bal.setToolTip("النقد في الصندوق أو البنك المختار:"
                                  " + موجودٌ فيه · − مكشوف")
        self.c_target.currentIndexChanged.connect(
            lambda *_: self._show_cash_acc())
        for w in (self.c_strip, self._cash_row, self._cash_w[1]):
            w.setParent(cash_box)
        self._apply_look()
        art_strip.bus().changed.connect(self._apply_look)
        self.c_amount.valueChanged.connect(lambda *_: self._sync_strips())

        # جدول أسطر السند
        self.rows_table = make_table()
        # 5.12.114: بيان السطر يُصحَّح في مكانه بنقرتين — كان تغييره (وأنت
        # تعدّل سنداً) يستلزم حذف السطر وإعادة كتابته، فيبقى البيان القديم
        self.rows_table.setEditTriggers(
            QtWidgets.QAbstractItemView.DoubleClicked
            | QtWidgets.QAbstractItemView.EditKeyPressed)
        self.rows_table.itemChanged.connect(self._row_note_edited)
        self.rows_table.setToolTip("انقر البيان نقرتين لتغييره")
        btn_del_row = kit.PushButton("حذف السطر المحدد")
        btn_del_row.setObjectName("ghost")
        btn_del_row.clicked.connect(self.del_row)
        self.rows_total = big_label()

        # فرق الصافي والخصومات — ضابط صارم: لا يُحتسب شيءٌ منها إلا
        # بتفعيل صريح، وإلا فُرضت القيمة صفراً مهما كان في الخانة.
        self.adj_enable = kit.CheckBox("تفعيل الخصم والفرق")
        self.adj_enable.stateChanged.connect(self.toggle_adjustments)
        self.net_diff = mspin(minimum=-1_000_000_000.0)
        self.net_diff.setToolTip("+ يزيد مديونية الطرف النقدية / − يخفضها")
        self.disc_cash = mspin()
        self.disc_gold = wspin()
        self.notes = kit.LineEdit()
        self.notes.setPlaceholderText("البيان / ملاحظات السند")
        adj = QtWidgets.QHBoxLayout()
        adj.addWidget(self.adj_enable)
        for lbl, wd in (("مسموح نقداً:", self.disc_cash),
                        (f"خصم ذهباً ({kv.unit()}):", self.disc_gold),
                        ("فرق صافي:", self.net_diff)):
            adj.addWidget(QtWidgets.QLabel(lbl))
            wd.setFixedWidth(130)
            adj.addWidget(wd)
        adj.addSpacing(12)
        adj.addWidget(self.notes, 1)
        # ══ تحميل سند الصرف مصروفاً (4.46: لأي جهة) ══
        # الصرف لجهةٍ سدادٌ أو سلفة — إلا ما هو مصروفٌ بذاته: أجرُ عاملٍ
        # بلا مسير، خدمةٌ من موردٍ بلا فاتورة مشتريات، تعويضٌ لعميل.
        # فيُختار الحساب، ويظهر المبلغ في قائمة الدخل في بنده.
        self.staff_exp = kit.CheckBox("تحميل المبلغ مصروفاً على:")
        self.staff_exp.setToolTip(
            "سند صرفٍ لجهة: إن فُعِّل يُحمَّل المبلغ (نقداً أو ذهباً) على"
            " الحساب المختار ويظهر في كشف الجهة مدفوعاً ومُحمَّلاً.\n"
            "العامل ← مصروفات العمال 5710 · الموظف ← رواتب الإدارة 5700 ·"
            " العميل ← مدفوعات وتعويضات للعملاء 5250 (تُطرح من الإيراد) ·"
            " المورد ← مصروفات تشغيلية (أو ما تختاره).\n"
            "وإن لم يُفعَّل فالسند سدادٌ لما لها أو سلفةٌ عليها — لا مصروف"
            " (فاتورة المورد ومسير الرواتب أثبتا المصروف من قبل).")
        self.exp_account = kit.ComboBox()
        self.exp_account.setMinimumWidth(320)
        self._staff_touched = False
        self.staff_exp.clicked.connect(
            lambda *_: setattr(self, "_staff_touched", True))
        self.exp_account.activated.connect(
            lambda *_: setattr(self, "_staff_touched", True))
        self.staff_exp.toggled.connect(self.exp_account.setEnabled)
        self.exp_row = QtWidgets.QWidget()
        _er = QtWidgets.QHBoxLayout(self.exp_row)
        _er.setContentsMargins(0, 0, 0, 0)
        _er.addWidget(self.staff_exp)
        _er.addWidget(self.exp_account)
        _er.addStretch(1)
        self.exp_row.setVisible(False)

        btn_save = kit.PushButton("✔ ترحيل السند")
        btn_save.clicked.connect(self.save)
        self.init_edit_mode(btn_save, "السند")

        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("نوع السند:"))
        head.addWidget(self.kind)
        head.addWidget(QtWidgets.QLabel("التاريخ:"))
        head.addWidget(self.date)
        head.addWidget(QtWidgets.QLabel("الحساب:"))
        head.addWidget(self.target_mode)
        head.addWidget(self.target_stack, 1)
        self.target_mode.setCurrentIndex(1)       # حسابٌ من الشجرة دائماً
        self.target_mode.setVisible(False)
        self.target_stack.setCurrentIndex(1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("السندات والخصومات — ميزان مزدوج (ذهب/نقد)"))
        lay.addLayout(head)
        info_row = QtWidgets.QHBoxLayout()
        info_row.addWidget(self.balances, 1)
        lay.addLayout(info_row)
        panels = WrapRow()
        panels.addWidget(gold_box, 1)
        panels.addWidget(cash_box, 1)
        lay.addLayout(panels)
        lay.addLayout(adj)
        lay.addWidget(self.exp_row)
        enter_chain(self, [self.g_weight, self.c_amount, self.notes],
                    self.save)
        lay.addWidget(self.rows_table, 1)
        trow = QtWidgets.QHBoxLayout()
        trow.addWidget(self.rows_total, 1)
        trow.addWidget(btn_del_row)
        lay.addLayout(trow)
        # يظهر حين يُستعاد سند لم يُرحَّل — فلا يظن المستخدم أن أسطراً
        # ظهرت من تلقاء نفسها.
        self.draft_note = QtWidgets.QLabel("")
        self.draft_note.setObjectName("ok")
        self.draft_note.setWordWrap(True)
        self.draft_note.setVisible(False)
        lay.addWidget(self.draft_note)
        lay.addWidget(self.edit_banner)
        srow = QtWidgets.QHBoxLayout()
        srow.addWidget(btn_save, 1)
        srow.addWidget(self.btn_cancel_edit)
        lay.addLayout(srow)
        self.toggle_adjustments()

    # ══ لون العملية (5.2.2) ══
    def page_tone(self):
        """(اللون، الاسم) لشريط الشاشة: «سند قبض» أخضر · «سند صرف» أحمر."""
        from ui.widgets import op_tone
        if self.kind.currentData() == "payment":
            return op_tone.OUT, "سند صرف"
        return op_tone.IN, "سند قبض"

    def _apply_tone(self, notify=True):
        from ui.widgets import op_tone
        op_tone.style_combo(self.kind, self.page_tone()[0])
        if notify:
            op_tone.notify_window(self)

    def kind_changed(self):
        self._sync_staff()
        receipt = self.kind.currentData() == "receipt"
        self.disc_cash.setEnabled(receipt)
        self.disc_gold.setEnabled(receipt)
        if not receipt:
            self.disc_cash.setValue(0)
            self.disc_gold.setValue(0)

    def mode_changed(self):
        self.target_stack.setCurrentIndex(
            0 if self.target_mode.currentData() == "entity" else 1)
        self.show_balances()

    def recalc_equiv(self):
        """المكافئ المعروض بعيار المصنع.

        **الوزن المستلم لا يُحوَّل**: هو وزن حقيقي بعياره المختار في
        الحقل المجاور (كسر 21 مثلاً)، لا مكافئ. المكافئ وحده هو الذي
        يُقرأ بوحدة المصنع.
        """
        karat = self.g_karat.currentData() or 18
        eq = gold_math.to_base_karat(self.g_weight.value(), karat)
        self.g_equiv.setText(f"المكافئ بـ{kv.label()}: {_nf.f2(kv.g(eq), sep=False)} جم")
        self._sync_strips()

    # ══ لوحتا الذهب والنقد: فنية أو عادية كما كانت (5.12.145) ══
    def _apply_look(self):
        """يضع خانات اللوحتين بالشكل المختار في «⚙ عرض» — القطع نفسها،
        فما كُتب فيها يبقى كما هو عند التبديل."""
        art = art_strip.art_on()
        for box, name, old in ((self.gold_box, "الذهب", "🟡 الذهب"),
                               (self.cash_box, "النقد", "💵 النقد")):
            g = box.layout()
            while g.count():
                g.takeAt(0)
            for i in range(6):
                g.setRowStretch(i, 0)
                g.setColumnStretch(i, 0)
            m = 8 if art else -1           # −1: ما يقوله التنسيق
            g.setContentsMargins(m, m, m, m)
            g.setVerticalSpacing(5 if art else -1)
            box.setTitle(name if art else old)
            box.setProperty("dense", art)
            box.set_plain(not art)
        gg, cg = self.gold_box.layout(), self.cash_box.layout()
        weight, karat, note, add = self._gold_w
        n = 1 if art else 0                # أول صفوف الخانات
        for col, (lb, w) in enumerate(((weight, self.g_weight),
                                       (karat, self.g_karat),
                                       (note, self.g_note))):
            gg.addWidget(lb, n, col)
            gg.addWidget(w, n + 1, col)
        amount, box_lb, note, cadd = self._cash_w
        cg.addWidget(amount, n, 0)
        cg.addWidget(self.c_amount, n + 1, 0)
        if art:
            gg.addWidget(self.g_strip, 0, 0, 1, 4)
            gg.addWidget(add, 2, 3)
            cg.addWidget(self.c_strip, 0, 0, 1, 3)
            cg.addWidget(note, 1, 1)
            cg.addWidget(self.c_note, 2, 1)
            cg.addWidget(cadd, 2, 2)
            self._cash_row.layout().addWidget(self.c_target_box, 1)
            cg.addWidget(self._cash_row, 3, 0, 1, 3)
            cg.addWidget(self.c_acc_bal, 4, 0, 1, 3)
        else:
            gg.addWidget(self.g_equiv, 2, 0, 1, 2)
            gg.addWidget(add, 2, 2)
            cg.addWidget(box_lb, 0, 1)
            cg.addWidget(self.c_target_box, 1, 1)
            cg.addWidget(note, 0, 2)
            cg.addWidget(self.c_note, 1, 2)
            cg.addWidget(self.c_acc_bal, 2, 1)
            cg.addWidget(cadd, 2, 2)
        gg.addWidget(self._gold_row, 3, 0, 1, 4 if art else 3)
        gg.addWidget(self.g_kt_box, 4, 0, 1, 4 if art else 3)
        gg.setRowStretch(5, 1)
        cg.setRowStretch(5 if art else 3, 1)    # الخانات متلاصقةٌ في أعلاها
        for col, k in enumerate((2, 1, 3)):
            gg.setColumnStretch(col, k)
        for col, k in enumerate((2, 3) if art else (2, 2, 3)):
            cg.setColumnStretch(col, k)
        for w, on in ((self.g_strip, art), (self.c_strip, art),
                      (self._cash_row, art), (box_lb, not art),
                      (self.g_equiv, not art)):
            w.setVisible(on)
        art_strip.repolish(self.gold_box, self.cash_box)

    # ══ الشريطان الفنيان (5.12.145) ══
    def _sync_strips(self, shine=None):
        """يكتب في الشريطين ما في الخانات الآن وما سُجّل في أسطر السند."""
        if getattr(self, "c_strip", None) is None \
                or getattr(self, "rows_total", None) is None:
            return
        k = self.g_karat.currentData() or 18
        w, a = self.g_weight.value(), self.c_amount.value()
        gold = [r for r in self.rows if r["kind"] == "gold"]
        cash = [r for r in self.rows if r["kind"] == "cash"]
        g18 = sum(gold_math.to_base_karat(r["weight"], r["karat"])
                  for r in gold)
        eq = gold_math.to_base_karat(w, k)

        def lines(n):
            return ("بلا أسطر" if not n else "سطرٌ واحد" if n == 1 else
                    "سطران" if n == 2 else
                    f"{n} {'أسطر' if n <= 10 else 'سطراً'}")
        self.g_strip.set_state(
            art=f"gold{k}" if k in (18, 21, 22, 24) else "gold21",
            shine=shine == "gold", value=_nf.f2(w), unit=f"جم عيار {k}",
            sub=f"المكافئ بعيار {kv.active()}: {_nf.f2(kv.g(eq))} جم",
            total=_nf.f2(kv.g(g18)), total_unit=kv.unit(),
            total_sub=lines(len(gold)), empty=w <= 0)
        self.c_strip.set_state(
            shine=shine == "cash", value=_nf.f2(a), unit="ريال",
            sub=self.c_target.currentText(),
            total=_nf.f2(sum(r["amount"] for r in cash)), total_unit="ريال",
            total_sub=lines(len(cash)), empty=a <= 0)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        h = meter_height(self.height())
        self.g_strip.set_height(h)
        self.c_strip.set_height(h)

    # ══ حساب الذهب (5.12.81) ══
    def _reload_gold_accounts(self, conn, keep=None):
        from models.accounts import SCRAP_BOX, acc_id
        keep = keep or self.g_acc.currentData() or acc_id(conn, SCRAP_BOX)
        self.g_acc.blockSignals(True)
        self.g_acc.clear()
        for r in vouchers.gold_accounts(conn):
            self.g_acc.addItem(f"{r['name']} ({r['code']})", r["id"])
        i = self.g_acc.findData(keep)
        self.g_acc.setCurrentIndex(i if i >= 0 else 0)
        self.g_acc.blockSignals(False)
        self._show_gold_acc(conn)

    def _gold_acc_changed(self, *_):
        self._show_gold_acc()

    def _show_gold_acc(self, conn=None):
        """رصيد حساب الذهب المختار بعياراته الأربعة — تحت الخانة."""
        aid = self.g_acc.currentData()
        self.g_kt_box.setVisible(aid is not None)
        if aid is None:
            return
        try:
            if conn is None:
                with db(readonly=True) as c:
                    kb = vouchers.karat_balances(c, aid)
                    g, _c = account_balance(c, aid)
            else:
                kb = vouchers.karat_balances(conn, aid)
                g, _c = account_balance(conn, aid)
        except Exception:                            # noqa: BLE001
            self.g_kt_box.setVisible(False)
            return
        for k, lb in self.g_kt.items():
            w = float(kb.get(k) or 0)
            lb.setText(f"عيار {k}\n{_signed(w)}")
            _mark(lb, w)
        self.g_acc_bal.setText(f"الرصيد ({kv.active()})\n{_signed(kv.g(g))}")

    def _show_cash_acc(self, conn=None):
        """رصيد الصندوق أو البنك المختار — تحت خانته، بإشارته."""
        self._sync_strips()
        code = self.c_target.currentData()
        try:
            if conn is None:
                with db(readonly=True) as c:
                    _g, v = account_balance(c, acc_id(c, code))
            else:
                _g, v = account_balance(conn, acc_id(conn, code))
        except Exception:                            # noqa: BLE001
            self.c_acc_bal.setText("")
            self.c_acc_bal.setVisible(False)
            return
        self.c_acc_bal.setText(f"رصيده: {_signed(v, plus=True)} ريال")
        _mark(self.c_acc_bal, v)
        self.c_acc_bal.setVisible(True)

    def _new_gold_account(self):
        aid = new_gold_account(self, self.user.get("username", ""))
        if aid:
            with db(readonly=True) as conn:
                self._reload_gold_accounts(conn, keep=aid)

    def _current_target(self):
        """(entity، معرّف الجهة) إن كان الحساب المختار حسابَ جهة، وإلا
        (account، معرّف الحساب) — فسند الجهة يُرحَّل كما كان تماماً."""
        aid = self.account_combo.currentData()
        if aid is not None and aid in self._acc_ent:
            return "entity", self._acc_ent[aid]
        return "account", aid

    def _select_entity(self, entity_id):
        """يختار حساب الجهة في الحقل العام."""
        for aid, eid in self._acc_ent.items():
            if eid == entity_id:
                i = self.account_combo.findData(aid)
                if i >= 0:
                    self.account_combo.setCurrentIndex(i)
                return True
        return False

    def _reload_exp_accounts(self):
        """حسابات المصروف التي يُحمَّل عليها سند الصرف — مرةً لكل تحديث."""
        cur = self.exp_account.currentData()
        self.exp_account.blockSignals(True)
        self.exp_account.clear()
        try:
            with db(readonly=True) as conn:
                for r in vouchers.expense_accounts(conn):
                    self.exp_account.addItem(f"{r['code']} — {r['name']}",
                                             r["id"])
        except Exception:
            pass
        if cur is not None:
            i = self.exp_account.findData(cur)
            if i >= 0:
                self.exp_account.setCurrentIndex(i)
        self.exp_account.blockSignals(False)

    def _sync_staff(self):
        """خيار «تحميل المبلغ مصروفاً» لسند صرفٍ إلى جهة تعامل."""
        mode, val = self._current_target()
        on = False
        dflt = False
        dacc = None
        if mode == "entity" and val is not None \
                and self.kind.currentData() == "payment":
            try:
                with db(readonly=True) as conn:
                    e = entities.get_entity(conn, val)
                    on = bool(e) and e["entity_type"] in \
                        vouchers.EXPENSE_DEFAULT
                    if on:
                        dflt = vouchers.staff_expense_default(conn, val)
                        dacc = vouchers.expense_default_account(conn, val)
            except Exception:
                on = False
        self.exp_row.setVisible(on)
        if on and self.exp_account.count() == 0:
            self._reload_exp_accounts()
        if on and not self._staff_touched:
            self.staff_exp.setChecked(dflt)
            if dacc is not None:
                i = self.exp_account.findData(dacc)
                if i >= 0:
                    self.exp_account.setCurrentIndex(i)
        self.exp_account.setEnabled(self.staff_exp.isChecked())

    def show_balances(self):
        self._sync_staff()
        mode, val = self._current_target()
        if val is None:
            self.balances.setText("")
            return
        with db() as conn:
            if mode == "entity":
                g, c = entities.balances(conn, val)
            else:
                g, c = account_balance(conn, val)
        self.balances.setText(
            f"الرصيد الحالي — ذهب: {_nf.f2(kv.g(g))} جم {kv.label()} "
            f"({'مدين' if g >= 0 else 'دائن'}) | "
            f"نقد: {_nf.f2(c)} ريال ({'مدين' if c >= 0 else 'دائن'})")

    def add_gold_row(self):
        """يضيف سطر ذهب بعياره الخاص إلى أسطر السند."""
        try:
            wt = round(self.g_weight.value(), 2)
            if wt <= 0:
                raise ValueError("أدخل وزناً أكبر من صفر")
            kt = self.g_karat.currentData()
            self.rows.append({"kind": "gold", "weight": wt, "karat": kt,
                              "amount": 0.0,
                              "notes": self.g_note.text().strip()})
            self.g_weight.setValue(0)
            self.g_note.clear()
            self.render_rows()
            self._sync_strips("gold")
        except Exception as e:
            err(self, e)

    def add_cash_row(self):
        """يضيف سطر نقد إلى أسطر السند."""
        try:
            amt = round(self.c_amount.value(), 2)
            if amt <= 0:
                raise ValueError("أدخل مبلغاً أكبر من صفر")
            self.rows.append({"kind": "cash", "weight": 0.0, "karat": 0,
                              "amount": amt,
                              "notes": self.c_note.text().strip()})
            self.c_amount.setValue(0)
            self.c_note.clear()
            self.render_rows()
            self._sync_strips("cash")
        except Exception as e:
            err(self, e)

    # ══ ما كُتب في اللوحة ولم يُضف (5.4) ══
    def _pending_panel(self):
        """ما في لوحتي الذهب والنقد ولم يُضف سطراً: [(النوع، القيمة)]."""
        out = []
        wt = round(self.g_weight.value(), 2)
        if wt > 0:
            out.append(("gold", wt))
        amt = round(self.c_amount.value(), 2)
        if amt > 0 and self.c_amount.isEnabled():
            out.append(("cash", amt))
        return out

    def _pending_text(self, pend):
        parts = []
        for kind, val in pend:
            if kind == "gold":
                parts.append(f"لوحة الذهب: وزن {_nf.f2(val)} جم "
                             f"عيار {self.g_karat.currentData()}")
            else:
                parts.append(f"لوحة النقد: مبلغ {_nf.f2(val)} ريال")
        return parts

    def _ask_pending(self, pend, others):
        """يُقال ما في اللوحة صراحةً — ويختار المستخدم: يُضاف أو لا يُرحَّل.

        «رحّل بدونه» لا يُعرض إلا إن كان في السند غيره — وإلا فلا شيء
        يُرحَّل أصلاً.
        """
        lines = self._pending_text(pend)
        what = ("مبلغ" if all(k == "cash" for k, _ in pend)
                else "وزن" if all(k == "gold" for k, _ in pend)
                else "قيمٌ")
        head = (f"هناك {what} في اللوحة لم تُضِفه سطراً في السند"
                if what != "قيمٌ" else
                "هناك قيمٌ في اللوحة لم تُضِفها أسطراً في السند")
        buttons = [("add", "➕ أضِفه ثم رحّل", "primary")]
        if others:
            buttons.append(("skip", "رحّل بدونه", "secondary"))
        buttons.append(("cancel", "إلغاء — أراجع", "secondary"))
        detail = "\n".join("• " + t for t in lines) + "\n\n" + (
            "«أضِفه ثم رحّل» يضيفه سطراً إلى جدول السند ثم يعرض تأكيد"
            " الترحيل." + ("\n«رحّل بدونه» يرحّل أسطر الجدول وحدها ولا"
                           " يدخل ما في اللوحة في السند." if others else ""))
        return kit.message(self, head, "مبلغٌ لم يُضَف", "warning",
                           buttons=tuple(buttons), detail=detail,
                           default="cancel")     # الإغلاق = مراجعة لا ترحيل

    def _add_pending(self, pend):
        """يضيف ما في اللوحة سطراً — كما يفعل زرّ «إضافة سطر» تماماً."""
        for kind, _v in pend:
            (self.add_gold_row if kind == "gold" else self.add_cash_row)()

    def del_row(self):
        i = self.rows_table.currentRow()
        if 0 <= i < len(self.rows):
            self.rows.pop(i)
            self.render_rows()

    def render_rows(self):
        data, tg, tc = [], 0.0, 0.0
        for r in self.rows:
            if r["kind"] == "gold":
                eq = gold_math.to_base_karat(r["weight"], r["karat"])
                tg += eq
                data.append(("ذهب", f"{_nf.f2(r['weight'])}",
                             f"عيار {r['karat']}",
                             _nf.f2(kv.g(eq)), "—", r["notes"] or "—"))
            else:
                tc += r["amount"]
                data.append(("نقد", "—", "—", "—",
                             f"{_nf.f2(r['amount'])}", r["notes"] or "—"))
        self.rows_table.blockSignals(True)
        try:
            fill(self.rows_table, ["النوع", "الوزن الفعلي", "العيار",
                                   f"المكافئ ع{kv.active()}", "المبلغ",
                                   "البيان"], data)
            for r in range(self.rows_table.rowCount()):
                for c in range(NOTE_COL):      # البيان وحده يُكتب فيه
                    it = self.rows_table.item(r, c)
                    if it is not None:
                        it.setFlags(it.flags() & ~QtCore.Qt.ItemIsEditable)
        finally:
            self.rows_table.blockSignals(False)
        self.rows_total.setText(
            f"إجمالي السند — ذهب: {_nf.f2(kv.g(tg))} جم {kv.label()}   |   "
            f"نقد: {_nf.f2(tc)} ريال   ({len(self.rows)} سطر)")
        self._sync_strips()

    # ══ البيان (5.12.114) ══
    def _row_note_edited(self, item):
        """كُتب بيانُ سطرٍ في الجدول نفسه: يُحفظ في سطره."""
        r = item.row()
        if item.column() != NOTE_COL or not 0 <= r < len(self.rows):
            return
        self.rows[r]["notes"] = item.text().strip().strip("—").strip()
        self.render_rows()

    def _settle_notes(self):
        """كل بيانٍ مكتوب يصل سطره قبل الترحيل — ولا يبقى معلَّقاً.

        · بيانٌ في لوحة الذهب أو النقد بلا وزنٍ أو مبلغ: كان يُهمَل بصمت
          ويبقى في خانته. يذهب إلى سطر نوعه (المحدَّد في الجدول، وإلا ما
          لا بيان له، وإلا الأخير) — وإن لم يكن فبيانُ السند إن كان فارغاً.
        · وسطرٌ يحمل بيان السند القديم نفسه يتبعه إذا غُيّر — وإلا ظهر
          البيانان معاً في كشف الحساب.
        """
        new = self.notes.text().strip()
        if self.is_editing and self._note0 and new != self._note0:
            for r in self.rows:
                if (r.get("notes") or "").strip() == self._note0:
                    r["notes"] = new
            self._note0 = new
        sel = {i.row() for i in self.rows_table.selectedItems()}
        for kind, box in (("gold", self.g_note), ("cash", self.c_note)):
            txt = box.text().strip()
            if not txt:
                continue
            mine = [i for i, r in enumerate(self.rows) if r["kind"] == kind]
            if mine:
                at = next((i for i in mine if i in sel), None)
                if at is None:
                    at = next((i for i in mine
                               if not (self.rows[i].get("notes") or "")),
                              mine[-1])
                self.rows[at]["notes"] = txt
            elif not self.notes.text().strip():
                self.notes.setText(txt)
            box.clear()
        self.render_rows()

    def _reset_form(self):
        """السند التالي يبدأ نظيفاً: لا سطر ولا بيان ولا خصم من سابقه."""
        self._staff_touched = False
        self._note0 = ""
        self.rows = []
        self.adj_enable.setChecked(False)
        self.toggle_adjustments()
        self.render_rows()
        for w in (self.g_note, self.c_note, self.notes):
            w.clear()
        for w in (self.g_weight, self.c_amount, self.net_diff,
                  self.disc_cash, self.disc_gold):
            w.setValue(0)

    def on_edit_cancelled(self):
        self._reset_form()

    def toggle_adjustments(self):
        """تعطيل حقول الخصم وفرق الصافي وتصفيرها ما لم تُفعَّل صراحةً."""
        on = self.adj_enable.isChecked()
        for w in (self.net_diff, self.disc_cash, self.disc_gold):
            w.setEnabled(on)
            if not on:
                w.setValue(0)
        if on:
            self.kind_changed()      # الخصم المسموح للقبض وحده

    def adj_values(self):
        """القيم المعتمدة للترحيل — أصفار ما لم يُفعّلها المستخدم."""
        if not self.adj_enable.isChecked():
            return 0.0, 0.0, 0.0
        return (round(self.net_diff.value(), 2),
                round(self.disc_cash.value(), 2),
                round(kv.store(self.disc_gold.value()), 2))

    def _target_label(self):
        """اسم الجهة أو الحساب المختار — لعرضه في تأكيد الترحيل."""
        try:
            return self.account_combo.currentText()
        except Exception:
            return "—"

    def save(self):
        try:
            # التحقق من حياة القيد **قبل** فتح المعاملة — لا داخلها
            self.verify_edit_target()
            mode, val = self._current_target()
            if val is None:
                raise ValueError("اختر جهة التعامل أو الحساب المباشر")
            # الأسطر المضافة للجدول هي مصدر السند. وما بقي مكتوباً في
            # لوحتي الذهب والنقد ولم يُضف سطراً **يُسأل عنه صراحةً** (5.4):
            # كان يُرحَّل وحده إن لم يكن في الجدول شيء، ويُهمَل بصمتٍ إن كان
            # — فيُرحَّل سندٌ ناقص ويُمحى المكتوب بعده بلا أثر.
            nd, dc, dg = self.adj_values()
            pend = self._pending_panel()
            if pend:
                choice = self._ask_pending(
                    pend, others=bool(self.rows) or any((nd, dc, dg)))
                if choice == "cancel":
                    return
                if choice == "add":
                    self._add_pending(pend)
            self._settle_notes()
            rows = list(self.rows)
            if not rows and not any((nd, dc, dg)):
                raise ValueError("أضف سطراً واحداً على الأقل في السند")
            # تأكيد الترحيل قبل إحداث أي أثر في الحسابات
            k_label = ("سند قبض" if self.kind.currentData() == "receipt"
                       else "سند صرف")
            tg = sum(float(r.get("weight") or 0) for r in rows
                     if r.get("kind") == "gold")
            tc = sum(float(r.get("amount") or 0) for r in rows
                     if r.get("kind") == "cash")
            note = vouchers.doc_note(self.notes.text(), rows)
            if not confirm_post(
                    self,
                    f"{k_label}\n\n"
                    f"الجهة: {self._target_label()}\n"
                    f"الذهب: {_nf.f2(tg)} جم"
                    + (f" — في «{self.g_acc.currentText()}»" if tg else "")
                    + "\n"
                    f"النقد: {_nf.f2(tc)} ريال\n"
                    f"التاريخ: {dstr(self.date)}"
                    + (f"\nالبيان: {note}" if note else "")):
                return
            kw = dict(
                    entity_id=val if mode == "entity" else None,
                    account_id=val if mode == "account" else None,
                    rows=rows or None,
                    cash_account_code=self._cash_code(tc),
                    net_diff=nd, disc_cash=dc, disc_gold=dg,
                    notes=self.notes.text(),
                    gold_account_id=self.g_acc.currentData(),
                    # مصروفٌ على الحساب المختار، أو 0 = سدادٌ/سلفة صراحةً
                    expense_account_id=(
                        (self.exp_account.currentData() or 0)
                        if self.staff_exp.isChecked() else 0)
                    if not self.exp_row.isHidden() else None)
            with busy(self, "جارٍ ترحيل السند…", stage="ترحيل سند"):
                with db() as conn:
                    if self.is_editing:
                        # تعديل **في مكانه**: نفس رقم السند وتاريخه وقيده
                        # التاريخ يُمرَّر كما هو في الحقل: إن غيّره
                        # المستخدم انتقل السند وقيده إليه.
                        res = vouchers.update_voucher(
                            conn, self.editing_source_id,
                            self.user["username"],
                            kind=self.kind.currentData(),
                            voucher_date=dstr(self.date), **kw)
                    else:
                        res = vouchers.create_voucher(
                            conn, self.kind.currentData(), dstr(self.date),
                            self.user["username"], **kw)
            if res.get("in_place"):
                _rn = res.get("renumbered")
                posted(self, f"عُدّل السند {res['voucher_no']} في مكانه.\n\n"
                           + (f"تغيّر نوعه فأخذ رقمه من دفتر نوعه الجديد:"
                              f" {_rn[0]} ← {_rn[1]} — وقيدُه نفسه.\n"
                              if _rn else "")
                           + (f"رقم السند ثابت، وتاريخه نُقل من "
                              f"{res['moved_date'][0]} إلى "
                              f"{res['moved_date'][1]} — وقيدُه معه."
                              if res.get("moved_date")
                              else "" if _rn
                              else "رقم السند وتاريخه وقيده لم تتغيّر."),
                       "vouchers", res["id"], editing=True)
                # 5.12.114: كان التعديل يُبقي البيان في خانته فيُكتب على
                # السند التالي — والآن تُفرَّغ الشاشة كما بعد كل ترحيل
                self.end_edit()
                self._drop_draft()
                self.refresh()
                return
            posted(self, f"تم ترحيل السند {res['voucher_no']} إلى "
                         f"{res['target_label']} (قيد رقم {res['entry_id']})"
                         + (" — بديلاً عن السند السابق بعد عكس قيده"
                            if res.get("replaced_id") else ""),
                   "vouchers", res["id"],
                   editing=bool(res.get("replaced_id")))
            self.end_edit()
            self._drop_draft()
            self.refresh()
        except Exception as e:
            err(self, e)

    def load_document(self, source_id):
        """يفتح سنداً قائماً للتعديل ويعبّئ كل حقوله."""
        try:
            with db() as conn:
                v = editing.load_document(conn, "vouchers", source_id)
                if not v:
                    raise ValueError("السند غير موجود")
                plan.need_section(PLAN_KEY, PLAN_KINDS[v["kind"]])
                eid = editing.entry_of(conn, "vouchers", source_id)
            self.refresh()
            i = self.kind.findData(v["kind"])
            if i >= 0:
                self.kind.setCurrentIndex(i)
            # 5.12.96: بتاريخه — كانت الخانة تبقى على اليوم، فيُنقل السند
            # المعدَّل إلى يوم تعديله بلا قصد
            self.date.setDate(QtCore.QDate.fromString(
                str(v["voucher_date"])[:10], "yyyy-MM-dd"))
            # الأعمدة الفعلية: customer_id (جهة التعامل) و target_account_id
            if v.get("customer_id"):
                self._select_entity(v["customer_id"])
            elif v.get("target_account_id"):
                i = self.account_combo.findData(v["target_account_id"])
                if i >= 0:
                    self.account_combo.setCurrentIndex(i)
            # ══ الأسطر تُحمَّل في الجدول لا في خانة الإدخال ══
            # وضعها في خانة الإدخال يجعل السند يبدو سطراً واحداً مهما
            # كان عدد أسطره، فيفقد المستخدم رؤية ما سجّله فعلاً.
            rows = []
            with db() as conn:
                for ln in conn.execute(
                        "SELECT * FROM voucher_lines WHERE voucher_id=?"
                        " ORDER BY id", (source_id,)):
                    if ln["line_kind"] == "gold":
                        rows.append({
                            "kind": "gold",
                            "weight": float(ln["gold_weight"] or 0),
                            "karat": int(ln["gold_karat"] or 18),
                            "equiv": float(ln["gold_equiv18"] or 0),
                            "amount": 0.0,
                            "notes": ln["line_notes"] or ""})
                    else:
                        rows.append({
                            "kind": "cash", "weight": 0.0, "karat": None,
                            "equiv": 0.0,
                            "amount": float(ln["cash_amount"] or 0),
                            "notes": ln["line_notes"] or ""})
            self.rows = rows
            self.render_rows()
            # خانات الإدخال تبقى فارغة: الأسطر معروضة في الجدول
            self.g_weight.setValue(0)
            self.c_amount.setValue(0)
            self.g_note.clear()
            self.c_note.clear()
            i = self.g_karat.findData(v.get("gold_karat") or 18)
            if i >= 0:
                self.g_karat.setCurrentIndex(i)
            # 5.12.81: حساب ذهب السند كما رُحِّل (فارغاً = صندوق الكسر)
            with db(readonly=True) as conn:
                from models.accounts import SCRAP_BOX, acc_id
                self._reload_gold_accounts(
                    conn, keep=v.get("gold_account_id")
                    or acc_id(conn, SCRAP_BOX))
            # الخصم والفرق مقفلان ما لم يُفعَّلا — والسند المفتوح للتعديل
            # يحملهما فيُفعَّلان أولاً، وإلا صُفّرا عند الحفظ بصمت
            self._staff_touched = True
            self._reload_exp_accounts()
            self.staff_exp.setChecked(bool(v.get("staff_expense")))
            _ea = v.get("expense_account_id")
            if not _ea and v.get("staff_expense") and v.get("customer_id"):
                with db(readonly=True) as conn:
                    _ea = vouchers.expense_default_account(
                        conn, v["customer_id"])
            if _ea:
                i = self.exp_account.findData(_ea)
                if i >= 0:
                    self.exp_account.setCurrentIndex(i)
            self.exp_account.setEnabled(self.staff_exp.isChecked())
            has_adj = any(v.get(k) for k in ("net_diff", "disc_cash",
                                             "disc_gold"))
            self.adj_enable.setChecked(bool(has_adj))
            self.net_diff.setValue(v.get("net_diff") or 0)
            self.disc_cash.setValue(v.get("disc_cash") or 0)
            self.disc_gold.setValue(kv.g(v.get("disc_gold") or 0))
            self.notes.setText(v.get("notes") or "")
            self._note0 = (v.get("notes") or "").strip()
            self.begin_edit(eid, source_id)
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  مسوّدة السند غير المرحَّل
    #  الشرح كاملاً في `services/drafts.py`.
    # ══════════════════════════════════════════════════════════════

    def draft_state(self):
        """أسطر السند ورأسه — والأوزان بأعيارها الفعلية كما أُدخلت."""
        if getattr(self, "is_editing", False):
            return None          # وضع التعديل لا يُحفظ مسوّدةً
        if not self.rows:
            return None
        return {
            "kind": self.kind.currentData(),
            "account_id": self.account_combo.currentData(),
            "date": dstr(self.date),
            "notes": self.notes.text().strip(),
            "gold_account_id": self.g_acc.currentData(),
            "rows": [dict(r) for r in self.rows],
        }

    def apply_draft(self, d):
        if not d or not d.get("rows") or (
                d.get("kind") and self.kind.findData(d["kind"]) < 0):
            return False
        for combo, key in ((self.kind, "kind"),
                           (self.account_combo, "account_id")):
            i = combo.findData(d.get(key))
            if i >= 0:
                combo.setCurrentIndex(i)
        # مسوّدةٌ قديمة بوجهة «جهة تعامل»: يُختار حساب الجهة
        if d.get("target_mode") == "entity" and d.get("entity_id"):
            self._select_entity(d["entity_id"])
        if d.get("date"):
            self.date.setDate(QtCore.QDate.fromString(d["date"],
                                                      "yyyy-MM-dd"))
        self.notes.setText(d.get("notes") or "")
        if d.get("gold_account_id"):
            i = self.g_acc.findData(d["gold_account_id"])
            if i >= 0:
                self.g_acc.setCurrentIndex(i)
        self.rows = [dict(r) for r in d["rows"]]
        self.render_rows()
        return True

    def _restore_draft(self):
        if getattr(self, "_draft_done", False):
            return
        self._draft_done = True
        try:
            if self.apply_draft(drafts.load(DRAFT_KEY,
                                            self.user.get("username"))):
                self.draft_note.setText(
                    "↩ استُعيد سند لم يُرحَّل بعد — أكمله أو احذف أسطره.")
                self.draft_note.setVisible(True)
        except Exception:
            pass
        # 5.0: تُحفظ وهي تُكتب — لا عند المغادرة وحدها (انقطاع الكهرباء)
        keep_draft(self, DRAFT_KEY, self.user.get("username"))

    def _drop_draft(self):
        """يمحو المسوّدة — فور الترحيل."""
        try:
            drafts.clear(DRAFT_KEY, self.user.get("username"))
            self.draft_note.setVisible(False)
        except Exception:
            pass

    def on_close(self):
        """يُستدعى من `LazyScreen.release` عند مغادرة الشاشة."""
        try:
            drafts.save(DRAFT_KEY, self.user.get("username"),
                        self.draft_state())
        except Exception:
            pass

    def _cash_code(self, cash_total):
        """كود الصندوق أو البنك المختار — ولا نقد في السند بلا اختيار."""
        code = self.c_target.currentData()
        if not code and cash_total:
            raise ValueError("اختر الصندوق أو البنك في لوحة النقد")
        return code or "1400"

    def _new_cash_target(self):
        from ui.tax_trade_kit import new_pay_account
        aid = new_pay_account(self, self.user.get("username", ""), "")
        if aid:
            with db(readonly=True) as conn:
                r = conn.execute("SELECT code FROM accounts WHERE id=?",
                                 (aid,)).fetchone()
                self._reload_cash_targets(conn, keep=r["code"] if r
                                          else None)

    def _reload_cash_targets(self, conn, keep=None):
        from ui.tax_trade_kit import pay_row_label, pay_rows_recent
        keep = keep or self.c_target.currentData() or "1400"
        self.c_target.blockSignals(True)
        self.c_target.clear()
        # آخر الحسابات إضافةً أولاً
        for r in pay_rows_recent(conn):
            self.c_target.addItem(pay_row_label(r), r["code"])
        i = self.c_target.findData(keep)
        self.c_target.setCurrentIndex(i if i >= 0 else 0)
        self.c_target.blockSignals(False)
        self._show_cash_acc(conn)

    def refresh(self):
        with db() as conn:
            self._reload_cash_targets(conn)
            self._reload_gold_accounts(conn)
            reload_combo(self.entity_combo, entities.list_entities(conn),
                        lambda r: (("🏢 " if r["is_internal"] else
                                   f"[{entities.TYPE_LABELS[r['entity_type']]}] ")
                                  + r["name"]))
            reload_combo(self.account_combo, list_postable(conn),
                        lambda r: f"{r['code']} — {r['name']}")
            self._acc_ent = {r["account_id"]: r["id"] for r in conn.execute(
                "SELECT id, account_id FROM entities WHERE is_deleted=0"
                " AND account_id IS NOT NULL")}
        self._reload_exp_accounts()
        self.show_balances()
        self.kind_changed()
        self.recalc_equiv()
        self._restore_draft()


# ══ 5.3.2: اختصاراتٌ في الشريط العلوي — بجوار «إغلاق الشاشة» ══
def _shortcut_tools(self):
    if getattr(self, "_sc_btns", None) is None:
        from ui.widgets import shortcuts as _sc
        self._sc_btns = _sc.buttons(self, _sc.RECEIPT)
    return list(self._sc_btns)


VouchersScreen.toolbar_widgets = _shortcut_tools
