# -*- coding: utf-8 -*-
"""الوارد من التصنيع — ثلاث طبقات: وجهة الدفعة وتاريخها (وإلى أي
حساب تدخل البضاعة)، ثم سطر إدخال الطقم بترتيب الورقة نفسه والتنقّل فيه
بـEnter والأسهم، ثم الدفعة في جدولٍ أول عمودٍ فيه زرّا تعديل السطر
وحذفه.

تفكيك أوزان الباركود: الذهب | الفصوص | الأحجار | الأحجار بعد الخصم |
الوزن المقيد (الأثر المالي والمخزني) | الذهب القائم (للإحصاء فقط، بلا
أثر محاسبي). ولكل سطرٍ عيارُ كتابته، والقيد بمكافئ 18 دائماً.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

import config
from database.database import db
from models import inventory, pending
from models.accounts import acc_id
from services import drafts, gold_math, karat_view as kv
from ui.widgets.draft_keeper import keep as keep_draft
from ui.widgets.common import (busy, confirm_post, posted, ask, big_label,
                               date_edit, dstr, enter_chain, err, fill,
                               load_pref, make_table, mspin,
                               row_action_buttons, save_pref,
                               TitledSections, wspin)
from ui.widgets.table_fit import fit_columns, two_line_header
from ui.widgets.model_pic import ModelPic  # noqa: F401 (4.93: مشتركة)
from ui.widgets import order_notice
from services import numfmt as _nf
from ui.widgets.common import guard_click

DRAFT_KEY = "production"
# 5.12.100: «نوع الإدخال: عادي · تفصيلي» — آخر اختيارٍ يُحفظ
ENTRY_KIND_PREF = "supply_entry_kind"


# ══════════════════════════════════════════════════════════════════
#  حدود التخزين: الدفعة على الشاشة بعيار سطرها، وفي القاعدة بمكافئ 18
# ══════════════════════════════════════════════════════════════════

def _bk(b):
    """عيار السطر — وصفرُه يعني عيار المصنع (أسطرٌ سابقة لهذا الخيار)."""
    return int(b.get("karat") or kv.active())


def _wage18(b):
    """أجر البطاقة بمكافئ 18 — كما هو، بلا تقريبٍ ذهاباً وإياباً.

    لا خانة أجرٍ في الشاشة: الأجر المحفوظ في السطر يمرّ إلى القاعدة
    كما جاء. وأسطرُ المسوّدات القديمة (وقد كُتب فيها الأجر بعيار
    العرض) تُحوَّل مرةً واحدة.
    """
    if b.get("wage18") is not None:
        return round(float(b["wage18"]), 6)
    if b.get("wage_per_gram") is not None:
        return kv.rate_store(b.get("wage_per_gram") or 0, _bk(b))
    return float(config.DEFAULT_WAGE_PER_GRAM)


def _to_store(b):
    """سطر دفعة كما يراه المستخدم ← كما يُخزَّن (مكافئ 18)."""
    k = _bk(b)
    return {**b, "karat": k,
            "gold": kv.store(b.get("gold"), k),
            "small_stones": kv.store(b.get("small_stones"), k),
            "big_stones": kv.store(b.get("big_stones"), k),
            "wage_per_gram": _wage18(b)}


def _to_view(b):
    """سطر دفعة كما هو مخزَّن ← كما يُعرض بعيار كتابته.

    الأجر يُحمل كما خُزِّن (`wage18`): تعديلُ دفعةٍ لا يمسّ أجر
    أطقمها وليس في الشاشة ما يغيّره.
    """
    k = _bk(b)
    w = dict(b)
    stored = w.pop("wage_per_gram", None)
    return {**w, "karat": k,
            "gold": kv.g(b.get("gold"), k),
            "small_stones": kv.g(b.get("small_stones"), k),
            "big_stones": kv.g(b.get("big_stones"), k),
            "wage18": (float(stored) if stored is not None
                       else float(config.DEFAULT_WAGE_PER_GRAM))}



class DiscountDialog(QtWidgets.QDialog):
    """نافذة صغيرة لتحديد نسبة الخصم التجاري على الأحجار."""

    def __init__(self, parent, current_rate):
        super().__init__(parent)
        self.setWindowTitle("نسبة الخصم على الأحجار")
        self.rate = kit.DoubleSpinBox()
        self.rate.setDecimals(1)
        self.rate.setRange(0, 100)
        self.rate.setSuffix(" %")
        self.rate.setValue(current_rate * 100)
        form = QtWidgets.QFormLayout(self)
        form.addRow(QtWidgets.QLabel(
            "نسبة الخصم التجاري المخصومة من وزن الأحجار.\n"
            "الأحجار بعد الخصم = وزن الأحجار × (1 − النسبة)."))
        form.addRow("نسبة الخصم:", self.rate)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def value(self):
        return self.rate.value() / 100.0


from ui.widgets.edit_mode import EditModeMixin


class NewDestDialog(QtWidgets.QDialog):
    """حساب مخزنٍ جديد تدخل إليه بضاعة التوريد.

    يُضاف تحت مجموعة الذهب والمخازن فيرث طبيعتها — الاسم وحده يُسأل
    عنه، والكود والنوع والطبيعة من الشجرة.
    """

    def __init__(self, parent, username):
        super().__init__(parent)
        self.username = username
        self.account_id = None
        self.setWindowTitle("حساب مخزن جديد")
        self.setMinimumWidth(420)
        self.name = kit.LineEdit()
        self.name.setPlaceholderText("مثال: مخزن الوارد الجديد")
        note = QtWidgets.QLabel(
            "يُنشأ الحساب تحت «الأصول المتداولة — الذهب والمخازن» "
            "بقياسٍ وزني، فيصلح فوراً حساباً تدخل إليه بضاعة التوريد "
            "ويظهر له كشف حسابٍ مستقل.")
        note.setWordWrap(True)
        note.setObjectName("cardSub")
        form = QtWidgets.QFormLayout(self)
        form.addRow(note)
        form.addRow("اسم الحساب:", self.name)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.save)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def save(self):
        try:
            from models import accounts as _a
            from models import coa
            with db() as conn:
                res = coa.add_sub_account(
                    conn, acc_id(conn, _a.GOLD_GROUP),
                    self.name.text().strip(), self.username)
            self.account_id = res["id"]
            self.accept()
        except Exception as e:
            err(self, e)


class ProductionScreen(EditModeMixin, QtWidgets.QWidget):
    """الوارد من التصنيع — ثلاث طبقات كشاشة المبيعات تماماً.

      ① **الوجهة والتاريخ** — يُملأ مرةً للدفعة كلها: تاريخ الترحيل،
        ثم **إلى أي حساب** تدخل البضاعة (الذهب المشغول افتراضاً،
        ويُضاف حسابٌ جديد من الشاشة)، والعيار إن كانت الوجهة صندوق
        الكسر.
      ② **سطر الإدخال** — يتكرّر مع كل طقم: الموديل ← الباركود
        ← الذهب ← الفصوص ← الأحجار ← بعد الخصم ← ملاحظات ← المقيد ←
        القائم ← العيار. وEnter والأسهم تتنقّل بين الخانات، ولا
        يتجاوز Enter الباركود وهو فارغ، وبعد الإضافة يعود إليه.
      ③ **الدفعة** — جدولٌ أول عمودٍ فيه زرّا تعديل السطر وحذفه،
        والإجمالي تحته، ثم الترحيل بقيدٍ مجمّعٍ واحد.

    **ما لا يتغيّر**: الوزن المقيد وحده صاحب الأثر المالي والمخزني،
    وكل وزنٍ يعبر إلى القاعدة بمكافئ عيار 18 مهما كان عيار الإدخال.
    """

    # العمود الأول بلا عنوان: فيه زرّا تعديل السطر وحذفه.
    # عمود الأجر حُذف مع خانته: التوريد لا يُسأل فيه عن أجر.
    COLS = ["", "رقم الموديل", "الباركود", "العيار", "الوزن المقيد",
            "الوزن القائم", "الذهب", "الفصوص", "الأحجار",
            "الأحجار بعد الخصم", "💎 الماس", "نسبة الخصم", "ملاحظات"]
    # 5.0.5: العناوين الطويلة سطران في رأس الجدول — فلا يُقصّ عنوانٌ في
    # الشاشة الضيقة والجدول يملأ العرض بلا سحب (`two_line_header`)
    HEAD_SHOWN = {"رقم الموديل": "رقم\nالموديل",
                  "الباركود": "الباركود",
                  "الوزن المقيد": "الوزن\nالمقيد",
                  "الوزن القائم": "الوزن\nالقائم",
                  "الأحجار بعد الخصم": "الأحجار\nبعد الخصم",
                  "نسبة الخصم": "نسبة\nالخصم"}
    COL_W = [6, 9, 8, 7, 8, 8, 8, 7, 7, 8, 7, 7, 10]

    def __init__(self, user):
        super().__init__()
        self.user = user
        self.batch = []
        self.rate = config.STONE_DISCOUNT_RATE
        self.dests = []
        self._calc = False
        self._w18 = [0.0, 0.0, 0.0]   # ظلُّ أوزان السطر بمكافئ 18

        # قسمان (4.44): «توريد دفعة» للإدخال والترحيل والاستكمال،
        # و«المستعجل» لدفعاتٍ رُحّل ما وصل منها وتنتظر باقيها
        supply = QtWidgets.QWidget()
        sl = QtWidgets.QVBoxLayout(supply)
        sl.setContentsMargins(0, 4, 0, 0)
        sl.addWidget(self._build_header())
        sl.addWidget(self._build_entry())
        sl.addWidget(self._build_batch(), 1)
        self.tabs = TitledSections(
            "الوارد من التصنيع — خزينة التصنيع إلى مخزن البضاعة")
        self.tabs.addTab(supply, "توريد دفعة")
        self.tabs.addTab(self._build_urgent(), "⚡ المستعجل")
        self.tabs.currentChanged.connect(
            lambda i: self.load_urgent() if i == 1 else None)
        from ui.widgets import plan_tabs
        plan_tabs.inner(self.tabs, "الوارد من التصنيع")

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.tabs, 1)

    # ══════════════════════════════════════════════════════════════
    #  ① الوجهة والتاريخ
    # ══════════════════════════════════════════════════════════════

    def _build_header(self):
        box = QtWidgets.QGroupBox("① وجهة الدفعة وتاريخها")
        box.setProperty("dense", True)     # كشاشة المبيعات
        self.date = date_edit()
        # ══ إلى أي حساب تدخل البضاعة ══
        # كانت تدخل الذهب المشغول وحده مهما كانت حقيقتها، فمن ورّد
        # إلى صندوق الكسر احتاج قيداً يدوياً بعدها يُصحّح المخزن —
        # قيدٌ يُنسى فيختلّ الصندوقان. وآخر اختيارٍ يُحفظ ويعود.
        self.dest = kit.ComboBox()
        self.dest.setMinimumWidth(260)
        self.dest.setToolTip(
            "الحساب الذي تدخل إليه بضاعة هذه الدفعة — الطرف المدين "
            "من قيدها. والدائن خزينة التصنيع كما هو دائماً.")
        self.dest.currentIndexChanged.connect(self._dest_changed)
        self.scrap_karat = kit.ComboBox()
        self.scrap_karat.setMaximumWidth(120)
        for k in config.KARATS:
            self.scrap_karat.addItem(f"عيار {k}", k)
        self.scrap_karat.setToolTip(
            "صندوق الكسر حسابٌ واحد يضمّ الأعيرة الأربعة — وهذا يقول "
            "إلى أي عيارٍ أُضيف الوزن فعلاً.")
        self.scrap_karat.currentIndexChanged.connect(self._save_dest_pref)
        self.scrap_lbl = QtWidgets.QLabel("عيار الإضافة:")
        btn_new_dest = kit.PushButton("+ حساب")
        btn_new_dest.setObjectName("ghost")
        btn_new_dest.setToolTip("إضافة حساب مخزنٍ جديد تدخل إليه البضاعة")
        btn_new_dest.clicked.connect(self.new_dest)
        # ══ مرجع العملية ══
        # ورقةُ الورشة ورقمُ الطلب وكشفُ التسليم — للدفعة مرجعٌ خارج
        # النظام يعود إليه المحاسب حين يُسأل «من أين جاءت هذه؟».
        # يُحفظ مع القيد ويظهر في بيان كشف الحساب وحده مُسمّى، فلا
        # يلتبس بالباركود ولا برقم القيد.
        self.reference = kit.LineEdit()
        self.reference.setPlaceholderText("رقم ورقة الورشة أو الطلب…")
        self.reference.setToolTip(
            "مرجع هذه الدفعة — يظهر في بيان كشف الحساب هكذا: "
            "«مرجع: …»، ويعود معها عند فتحها للتعديل.")
        self.tazeena_label = big_label()
        self.tazeena_label.setWordWrap(True)
        # ══ نوع الإدخال (5.12.100) ══
        # «عادي»: الباركود والوزن فقط — والوزن هو الوزن المقيد.
        # «تفصيلي»: السطر كاملاً (الموديل والذهب والفصوص والأحجار…)
        from ui.widgets.common import load_pref
        self.b_normal = kit.RadioButton("عادي")
        self.b_normal.setToolTip("الباركود والوزن فقط")
        self.b_detail = kit.RadioButton("تفصيلي")
        self.b_detail.setToolTip("الموديل والذهب والفصوص والأحجار والماس"
                                 " والملاحظات والعيار")
        self._kind_g = QtWidgets.QButtonGroup(box)
        self._kind_g.addButton(self.b_normal)
        self._kind_g.addButton(self.b_detail)
        normal = str(load_pref(ENTRY_KIND_PREF, "detail")) == "normal"
        (self.b_normal if normal else self.b_detail).setChecked(True)
        # 5.12.113: يُختار من «⚙ عرض ← نوع الفواتير المعتمد» لكل الشاشات —
        # فلا يظهر هنا، والشاشة تتبعه
        kind_box = QtWidgets.QWidget(box)
        kind_box.hide()
        kb = QtWidgets.QHBoxLayout(kind_box)
        kb.setContentsMargins(0, 0, 0, 0)
        kb.setSpacing(8)
        kb.addWidget(QtWidgets.QLabel("نوع الإدخال:"))
        for b in (self.b_normal, self.b_detail):
            b.setFocusPolicy(QtCore.Qt.NoFocus)   # لا يقطع سلسلة Enter
            kb.addWidget(b)
        self.b_normal.toggled.connect(self._entry_kind_changed)
        # 5.12.110: «نوع الفواتير المعتمد» من قائمة «عرض» يحوّله في الحال
        from ui import doc_layout
        doc_layout.bus().changed.connect(self._follow_kind)

        g = QtWidgets.QGridLayout(box)
        g.setHorizontalSpacing(10)
        g.addWidget(QtWidgets.QLabel("تاريخ الترحيل:"), 0, 0)
        g.addWidget(self.date, 0, 1)
        g.addWidget(QtWidgets.QLabel("إلى حساب:"), 0, 2)
        g.addWidget(self.dest, 0, 3)
        g.addWidget(self.scrap_lbl, 0, 4)
        g.addWidget(self.scrap_karat, 0, 5)
        g.addWidget(btn_new_dest, 0, 6)
        g.addWidget(QtWidgets.QLabel("المرجع:"), 1, 0)
        g.addWidget(self.reference, 1, 1, 1, 3)
        g.addWidget(self.tazeena_label, 2, 0, 1, 7)
        g.setColumnStretch(3, 3)
        # ══ Enter يمضي إلى الأمام في الشاشة كلها ══
        # رأسُ الشاشة سلسلةٌ أولى تُسلّم لسطر الإدخال، فالدفعة كلها
        # بضغطات Enter متتابعة بلا انتقالٍ إلى الفأرة.
        self._head_chain = [self.date, self.dest, self.scrap_karat,
                            self.reference]
        enter_chain(self, self._head_chain, on_last=lambda: self.model_no)
        return box

    # ══════════════════════════════════════════════════════════════
    #  ② سطر الإدخال
    # ══════════════════════════════════════════════════════════════

    def _build_entry(self):
        # العنوان قصير — وشرح المفاتيح تلميحٌ عند الوقوف عليه لا سطرٌ
        # يزاحم الجدول
        box = QtWidgets.QGroupBox("② إدخال الطقم")
        box.setProperty("dense", True)     # كشاشة المبيعات
        box.setToolTip("Enter ينتقل للخانة التالية · الأسهم ← → تتنقّل · "
                       "Enter على آخر خانة يضيف السطر")
        # رقم الموديل: تصنيف وصفي يجمع الأطقم المتشابهة تصميماً.
        # يُدخَل قبل الباركود ويبقى ثابتاً لأطقم الدفعة الواحدة،
        # فيُدخل مرة ويُربط بكل ما بعده حتى يُغيّره المستخدم.
        self.model_no = kit.ComboBox()
        self.model_no.setEditable(True)
        self.model_no.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.model_no.lineEdit().setPlaceholderText("رقم الموديل")
        self.wo_no = kit.LineEdit()
        # 5.1.8: الرقمان التجميعيان موديلهما «ايطاليات» ثابتاً
        self.wo_no.textChanged.connect(self._lock_italian)
        self.wo_no.editingFinished.connect(self._saved_model)
        # المقيد والقائم **مشتقّان** من المكوّنات لا يُكتبان: إدخالهما
        # يدوياً يجعل السطر يناقض نفسه (مجموعٌ لا يساوي أجزاءه).
        self.reg = wspin()
        self.reg.setReadOnly(True)
        self.reg.setToolTip(
            "الوزن المقيد = الذهب + الفصوص + الأحجار بعد الخصم — "
            "وهو وحده صاحب الأثر المالي والمخزني. يُحسب تلقائياً."
            " (الماس لا يدخله.)")
        self.standing = wspin()
        self.standing.setReadOnly(True)
        self.standing.setToolTip(
            "الذهب القائم = الذهب + الفصوص + الأحجار قبل الخصم — "
            "للمعرفة والإحصاء، بلا أثرٍ محاسبي.")
        # ══ لا خانة أجرٍ في التوريد ══
        # الأجر يُتّفق عليه عند **البيع** مع العميل، لا عند الاستلام
        # من الورشة. فخانته هنا كانت تُملأ برقمٍ افتراضيٍّ لا يعني
        # شيئاً ويقف عندها المؤشر في كل سطر. يُحفظ للطقم الأجر
        # الافتراضي للنظام كما كان يُحفظ، وشاشة المبيعات تقدّم عليه
        # اتفاق العميل.
        self.karat = kit.ComboBox()
        for k in config.KARATS:
            self.karat.addItem(f"عيار {k}", k)
        self.karat.setToolTip(
            "عيار الأوزان المكتوبة في هذا السطر. القيد يُخزَّن بمكافئ 18 "
            "دائماً — والأرقام تبقى كما كُتبت، والعيار يقول بأي "
            "عيارٍ كُتبت.")
        self._karat_now = kv.active()
        i = self.karat.findData(self._karat_now)
        if i >= 0:
            self.karat.setCurrentIndex(i)
        self.karat.currentIndexChanged.connect(self._karat_changed)
        self.gold = wspin()
        self.small = wspin()
        self.big = wspin()
        self.after = wspin()
        self.after.setReadOnly(True)
        self.after.setToolTip(
            "الأحجار بعد الخصم = وزن الأحجار × (1 − نسبة الخصم)")
        # 5.0: الماس **للعرض والمعرفة** — لا يدخل المقيد ولا القائم ولا
        # القيد. يُحفظ على بطاقة الطقم ويظهر في فاتورته وكشف الحساب.
        self.diamond = wspin()
        self.diamond.setToolTip(
            "وزن الماس — للعرض والمعرفة فقط: لا يدخل الوزن المقيد ولا"
            " القائم ولا أي قيد. يظهر في فاتورة الطقم وفي كشف الحساب.")
        # 5.0.5: النسبة وحدها على الزر (العنوان فوقه «الأحجار بعد الخصم»)
        self.btn_rate = kit.PushButton(f"{self.rate*100:.0f}%")
        self.btn_rate.setToolTip("نسبة خصم الأحجار — انقر لتغييرها")
        self.btn_rate.setObjectName("ghost")
        self.btn_rate.setMaximumWidth(96)
        self.btn_rate.clicked.connect(self.edit_rate)
        self.notes = kit.LineEdit()
        # 4.99: خانات الوزن بمنزلتين كسائر النظام (كانت ثلاثاً) — بطلب
        # صاحب النظام: لا يُكتب ولا يُعرض 0.001 بعد اليوم
        for w in (self.gold, self.small, self.big):
            w.valueChanged.connect(self._parts_typed)
        btn_add = kit.PushButton("+ إضافة")
        btn_add.clicked.connect(self.add_row)

        def _sub(t):
            lbl = QtWidgets.QLabel(t)
            lbl.setObjectName("cardSub")
            lbl.setAlignment(QtCore.Qt.AlignCenter)
            # 5.0.5: العنوان الطويل ينكسر سطرين لا يفرض عرضه على الخانة
            lbl.setWordWrap(True)
            return lbl

        # 4.82: صورة الموديل بجانب رقمه — يُرى أنه الموديل نفسه قبل الإضافة
        self.model_pic = ModelPic()
        self.model_pic.clicked.connect(self._open_model_pic)
        self._pic_timer = QtCore.QTimer(self)
        self._pic_timer.setSingleShot(True)
        self._pic_timer.setInterval(250)
        self._pic_timer.timeout.connect(self._update_model_pic)
        self.model_no.currentTextChanged.connect(self._schedule_pic)
        model_box = QtWidgets.QWidget()
        mb = QtWidgets.QHBoxLayout(model_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(3)
        mb.addWidget(self.model_no, 1)
        mb.addWidget(self.model_pic)

        after_box = QtWidgets.QWidget()
        ab = QtWidgets.QHBoxLayout(after_box)
        ab.setContentsMargins(0, 0, 0, 0)
        ab.setSpacing(3)
        ab.addWidget(self.after, 1)
        ab.addWidget(self.btn_rate)

        # الترتيب كما طلبه صاحب النظام: ما يُكتب أولاً (الموديل
        # والرقم والمكوّنات والملاحظة)، ثم ما يُقرأ في الآخر: المقيد
        # والقائم المحسوبان، والعيار الذي يصف ما كُتب.
        fields = [
            ("رقم الموديل", model_box, 3),
            ("الباركود", self.wo_no, 2),
            ("الذهب", self.gold, 2),
            ("الفصوص", self.small, 2),
            ("الأحجار", self.big, 2),
            ("الأحجار بعد الخصم", after_box, 3),
            ("💎 الماس", self.diamond, 2),
            ("ملاحظات", self.notes, 2),
            ("الوزن المقيد", self.reg, 2),
            ("الوزن القائم", self.standing, 2),
            ("العيار", self.karat, 2),
        ]
        g = QtWidgets.QGridLayout(box)
        g.setHorizontalSpacing(4)
        # 5.0.5: الشاشة كاملةً بلا سحبٍ أفقي — أدنى عرضٍ يكفي رقمه (كان
        # 86 لكل خانة فزاد السطر عن الشاشة بعد خانة الماس)، والفائض من
        # عرض الشاشة يتوزّع على الخانات بنسبها
        self.model_no.setMinimumWidth(76)
        self.after.setMinimumWidth(58)
        _min = {self.wo_no: 84, self.karat: 78, self.notes: 48}
        self._entry_grid = g
        self._entry_cols = []          # (عنوان، خانة، تمدّد، عنوانها)
        for c, (label, widget, stretch) in enumerate(fields):
            if widget not in (model_box, after_box):   # تُحسب من محتواها
                widget.setMinimumWidth(_min.get(widget, 58))
            cap = _sub(label)
            g.addWidget(cap, 0, c)
            g.addWidget(widget, 1, c)
            g.setColumnStretch(c, stretch)
            self._entry_cols.append((label, widget, stretch, cap))
        g.addWidget(btn_add, 1, len(fields))
        # 5.12.100: عمودٌ فارغٌ في الآخر يأخذ عرض الخانات المخفيّة في
        # «عادي» — فلا تتمدّد خانتا الرقم والوزن على عرض الشاشة
        self._spacer_col = len(fields) + 1
        g.setColumnStretch(self._spacer_col, 0)
        self._apply_entry_kind()

        # ترتيب التنقّل هو ترتيب الخانات القابلة للكتابة: المشتقّات
        # (المقيد والقائم وبعد الخصم) تُتخطّى فلا يقف المؤشر عندها.
        # والباركود **إلزامي**: Enter لا يتجاوزه وهو فارغ. وبعد
        # إضافة السطر يعود المؤشر إليه لا إلى الموديل — الموديل ثابتٌ
        # لأطقم الدفعة، والرقم هو ما يتغيّر في كل سطر.
        self._chain = [self.model_no, self.wo_no, self.gold, self.small,
                       self.big, self.diamond, self.notes, self.karat]
        enter_chain(self, self._chain, on_last=self._add_from_enter,
                    require={self.wo_no:
                             lambda: bool(self.wo_no.text().strip())})
        return box

    # ══ نوع الإدخال: عادي · تفصيلي (5.12.100) ══
    def is_normal(self):
        return self.b_normal.isChecked()

    def _follow_kind(self):
        normal = str(load_pref(ENTRY_KIND_PREF, "detail")) == "normal"
        (self.b_normal if normal else self.b_detail).setChecked(True)

    def _entry_kind_changed(self, *_):
        from ui.widgets.common import save_pref
        save_pref(ENTRY_KIND_PREF, "normal" if self.is_normal() else "detail",
                  self.user.get("username", ""))
        self._apply_entry_kind()
        self.render_batch()

    def _apply_entry_kind(self):
        """«عادي»: الباركود والوزن فقط (الوزن = الوزن المقيد)، والعيار
        عيار النظام؛ و«تفصيلي»: السطر كاملاً كما كان."""
        normal = self.is_normal()
        keep = (self.wo_no, self.gold)
        hidden = 0
        g = self._entry_grid
        for c, (label, widget, stretch, cap) in enumerate(self._entry_cols):
            show = (not normal) or widget in keep
            widget.setVisible(show)
            cap.setVisible(show)
            g.setColumnStretch(c, stretch if show else 0)
            if not show:
                hidden += stretch
            if widget is self.gold:
                cap.setText("الوزن" if normal else "الذهب")
                widget.setToolTip("وزن الطقم" if normal else "")
        g.setColumnStretch(self._spacer_col, hidden)
        if normal:
            # لا يبقى في السطر المخفيّ ما يُضاف صامتاً
            self._calc = True
            try:
                for w in (self.small, self.big, self.after, self.diamond):
                    w.setValue(0)
                self.notes.clear()
            finally:
                self._calc = False
            i = self.karat.findData(kv.active())
            if i >= 0:
                self.karat.setCurrentIndex(i)
            self.recalc()

    def _lock_italian(self, *_):
        """باركودٍ تجميعي ⇒ موديله «ايطاليات» لا يُغيَّر؛ وغيره حرّ."""
        bulk = inventory.is_bulk_no(self.wo_no.text())
        if bulk:
            self.model_no.setCurrentText(inventory.ITALIAN_MODEL)
        elif (self.model_no.currentText().strip()
              == inventory.ITALIAN_MODEL and not self.model_no.isEnabled()):
            self.model_no.setCurrentText("")
        self.model_no.setEnabled(not bulk)
        self.model_no.setToolTip(
            f"الرقمان {inventory.BULK_LABEL} موديلهما «{inventory.ITALIAN_MODEL}»"
            " دائماً" if bulk else "")

    def _saved_model(self):
        """رقمٌ محفوظٌ من سنةٍ سابقة وخانة الموديل فارغة ⇒ يظهر موديله فيها
        (5.12.89) — يُراجَع ويُغيَّر بحرّية."""
        no = self.wo_no.text().strip()
        if not no or self.model_no.currentText().strip() \
                or inventory.is_bulk_no(no):
            return
        with db(readonly=True) as conn:
            m = inventory.saved_model(conn, no)
        if m:
            self.model_no.setCurrentText(m)

    # ══ صورة الموديل (4.82) ══
    def _schedule_pic(self, *_):
        self._pic_timer.start()

    def _update_model_pic(self):
        self.model_pic.show_model(self.model_no.currentText())

    def _open_model_pic(self):
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self, self.model_no.currentText())
        except Exception as e:
            err(self, e)

    def _add_from_enter(self):
        """Enter على آخر خانة: يُضاف السطر ويعود المؤشر للباركود.

        وإن رُفض السطر (وزنٌ ناقص مثلاً) يبقى المؤشر حيث هو ليُصحَّح
        — لا يقفز إلى أول السطر فيضيع موضع الخطأ.
        """
        return self.wo_no if self.add_row() else False

    # ══════════════════════════════════════════════════════════════
    #  ③ الدفعة
    # ══════════════════════════════════════════════════════════════

    def _build_batch(self):
        box = QtWidgets.QGroupBox("③ الدفعة الحالية — قبل الترحيل")
        box.setProperty("dense", True)     # كشاشة المبيعات
        self.grid = make_table()
        self.grid.setProperty(
            "emptyText", "الدفعة فارغة — أدخل الطقم في «إدخال الطقم» ثم "
            "«+ إضافة»")
        hint = QtWidgets.QLabel(
            "✎ يفتح السطر كاملاً للتصحيح   ·   ✕ يحذفه من الدفعة "
            "  ·   كلاهما في أول عمودٍ من الجدول")
        hint.setObjectName("cardSub")
        self.totals = big_label()
        btn_post = kit.PushButton(
            "ترحيل الدفعة (قيد محاسبي مجمّع واحد)")
        btn_post.clicked.connect(lambda: self.post_batch(urgent=False))
        # دفعةٌ وصل بعضها: يُرحَّل الواصل الآن ويُثبت في الحسابات، وتبقى
        # في «المستعجل» حتى يُستكمل باقيها
        self.btn_urgent = kit.PushButton("⚡ ترحيل كدفعة مستعجلة")
        self.btn_urgent.setObjectName("ghost")
        self.btn_urgent.setToolTip(
            "يُرحَّل ما في الجدول الآن بقيده المعتاد، وتبقى الدفعة في قسم"
            " «المستعجل» حتى تُستكمل أطقمها الباقية")
        self.btn_urgent.clicked.connect(lambda: self.post_batch(urgent=True))
        self.init_edit_mode(btn_post, "التوريد")
        # يظهر حين تُستعاد دفعة لم تُرحَّل — فلا يظن المستخدم أن
        # أسطراً ظهرت من تلقاء نفسها.
        self.draft_note = QtWidgets.QLabel("")
        self.draft_note.setObjectName("ok")
        self.draft_note.setWordWrap(True)
        self.draft_note.setVisible(False)

        v = QtWidgets.QVBoxLayout(box)
        v.addWidget(self.grid, 1)
        v.addWidget(hint)
        v.addWidget(self.totals)
        v.addWidget(self.draft_note)
        v.addWidget(self.edit_banner)
        prow = QtWidgets.QHBoxLayout()
        prow.addWidget(btn_post, 1)
        prow.addWidget(self.btn_urgent)
        prow.addWidget(self.btn_cancel_edit)
        v.addLayout(prow)
        return box

    # ══════════════════════════════════════════════════════════════
    #  ⚡ المستعجل — دفعاتٌ رُحّل ما وصل منها وتنتظر باقيها
    # ══════════════════════════════════════════════════════════════

    def _build_urgent(self):
        w = QtWidgets.QWidget()
        self.urgent_tbl = make_table()
        self.urgent_tbl.doubleClicked.connect(guard_click(
            lambda *_: self.complete_selected()))
        self.urgent_rows = []
        b_open = kit.PushButton("✎ استكمال الدفعة")
        b_open.setObjectName("homeBtn")
        b_open.setToolTip("تُفتح الدفعة في «توريد دفعة» بأطقمها المرحَّلة —"
                          " أضف الباقي ثم رحّلها فيُعدَّل قيدها وتخرج من هنا")
        b_open.clicked.connect(self.complete_selected)
        b_done = kit.PushButton("✔ اكتملت كما هي")
        b_done.setToolTip("إخراج الدفعة من «المستعجل» بلا إضافة — وصلت"
                          " كاملةً أو لن يصل غيرها")
        b_done.clicked.connect(self.close_urgent)
        b_view = kit.PushButton("👁 معاينة سند التوريد")
        b_view.setObjectName("ghost")
        b_view.clicked.connect(self.preview_urgent)
        row = QtWidgets.QHBoxLayout()
        for b in (b_open, b_done, b_view):
            row.addWidget(b)
        row.addStretch(1)
        self.urgent_note = QtWidgets.QLabel("")
        self.urgent_note.setObjectName("cardSub")
        self.urgent_note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.addLayout(row)
        lay.addWidget(self.urgent_tbl, 1)
        lay.addWidget(self.urgent_note)
        return w

    def load_urgent(self):
        try:
            with db(readonly=True) as conn:
                self.urgent_rows = pending.list_urgent(conn)
            u = kv.unit()
            fill(self.urgent_tbl,
                 ["تاريخ الترحيل", "رقم القيد", "المرجع", "إلى حساب",
                  "عدد الأطقم", f"الوزن المقيد ({u})", "أُرسلت مستعجلةً في"],
                 [(r["date"], r["entry_id"], r["reference"] or "—",
                   r["dest"], r["count"], f"{_nf.f2(kv.g(r['weight']))}",
                   (r["created_at"] or "")[:16])
                  for r in self.urgent_rows])
            n = len(self.urgent_rows)
            self.tabs.setTabText(1, f"⚡ المستعجل ({n})" if n
                                 else "⚡ المستعجل")
            self.urgent_note.setText(
                "الدفعة المستعجلة مُرحَّلةٌ بما وصل منها ومُثبتةٌ في الحسابات."
                " «استكمال الدفعة» يفتحها في «توريد دفعة»: أضف الأطقم"
                " الباقية ثم رحّلها، فيُعدَّل قيدها بالفرق ويُطبع سندها بقيمته"
                " الجديدة وتخرج من هنا." if n else
                "لا دفعات مستعجلة — كل الدفعات مكتملة.")
        except Exception as e:
            err(self, e)

    def _urgent_selected(self):
        i = self.urgent_tbl.currentRow()
        if not (0 <= i < len(self.urgent_rows)):
            raise ValueError("اختر دفعةً من الجدول أولاً")
        return self.urgent_rows[i]

    def complete_selected(self):
        """يفتح الدفعة المستعجلة في «توريد دفعة» للاستكمال."""
        try:
            r = self._urgent_selected()
            if self.batch and not self.is_editing and not ask(
                    self, "في «توريد دفعة» أطقمٌ لم تُرحَّل بعد — ستُستبدل"
                          " بالدفعة المستعجلة. متابعة؟"):
                return
            self.tabs.setCurrentIndex(0)
            self.load_entry(r["entry_id"])
        except Exception as e:
            err(self, e)

    def close_urgent(self):
        try:
            r = self._urgent_selected()
            if not ask(self, f"إخراج الدفعة (قيد {r['entry_id']} ·"
                             f" {r['count']} طقم) من «المستعجل» كما هي؟"):
                return
            with db() as conn:
                pending.complete_urgent(conn, r["entry_id"],
                                        self.user["username"])
            self.load_urgent()
        except Exception as e:
            err(self, e)

    def preview_urgent(self):
        try:
            r = self._urgent_selected()
            with db(readonly=True) as conn:
                wo = conn.execute(
                    "SELECT id FROM work_orders WHERE entry_id=? ORDER BY id"
                    " LIMIT 1", (r["entry_id"],)).fetchone()
            if not wo:
                raise ValueError("لا أطقم مرتبطة بهذه الدفعة")
            from services import print_manager
            print_manager.preview_document(self, "work_orders", wo["id"])
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  حساب الوجهة
    # ══════════════════════════════════════════════════════════════

    def _reload_dests(self, conn):
        """يملأ قائمة المخازن ويعيد آخر اختيارٍ محفوظ."""
        want = str(load_pref("supply_dest_account", "")).strip()
        self.dests = inventory.dest_accounts(conn)
        self.dest.blockSignals(True)
        self.dest.clear()
        for r in self.dests:
            self.dest.addItem(f"{r['name']} ({r['code']})", r["id"])
        idx = -1
        for i, r in enumerate(self.dests):
            if want and r["code"] == want:
                idx = i
                break
        if idx < 0:
            from models import accounts as _a
            for i, r in enumerate(self.dests):
                if r["code"] == _a.FINISHED_GOLD:
                    idx = i
                    break
        if idx >= 0:
            self.dest.setCurrentIndex(idx)
        self.dest.blockSignals(False)
        # عيار الكسر: آخر ما اختاره المستخدم، وإلا عيار المصنع المختار
        # في أعلى النافذة — فتبديل العيار إلى 21 يجعل الصندوق بمكافئ 21
        k = str(load_pref("supply_scrap_karat", "") or kv.active()).strip()
        if k.isdigit():
            i = self.scrap_karat.findData(int(k))
            if i >= 0:
                self.scrap_karat.blockSignals(True)
                self.scrap_karat.setCurrentIndex(i)
                self.scrap_karat.blockSignals(False)
        self._sync_scrap_box()

    def _dest_code(self):
        i = self.dest.currentIndex()
        return self.dests[i]["code"] if 0 <= i < len(self.dests) else ""

    def _is_scrap_dest(self):
        from models import accounts as _a
        return self._dest_code() == _a.SCRAP_BOX

    def _sync_scrap_box(self):
        """خانة العيار لا تظهر إلا لصندوق الكسر — فلا تُسأل عمّا لا يعني."""
        on = self._is_scrap_dest()
        self.scrap_lbl.setVisible(on)
        self.scrap_karat.setVisible(on)

    def _dest_changed(self, *_):
        self._sync_scrap_box()
        self._save_dest_pref()

    def _save_dest_pref(self, *_):
        code = self._dest_code()
        if code:
            save_pref("supply_dest_account", code,
                      self.user.get("username"))
        save_pref("supply_scrap_karat",
                  str(self.scrap_karat.currentData() or ""),
                  self.user.get("username"))

    def _select_dest(self, code=None, karat=None):
        if code:
            for i, r in enumerate(self.dests):
                if r["code"] == code:
                    self.dest.setCurrentIndex(i)
                    break
        if karat:
            i = self.scrap_karat.findData(int(karat))
            if i >= 0:
                self.scrap_karat.setCurrentIndex(i)
        self._sync_scrap_box()

    def new_dest(self):
        dlg = NewDestDialog(self, self.user["username"])
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            with db(readonly=True) as conn:
                self._reload_dests(conn)
            i = self.dest.findData(dlg.account_id)
            if i >= 0:
                self.dest.setCurrentIndex(i)

    # ══════════════════════════════════════════════════════════════
    #  سطر الإدخال
    # ══════════════════════════════════════════════════════════════

    def _k(self):
        """عيار السطر المختار الآن."""
        return int(self.karat.currentData() or kv.active())

    def edit_rate(self):
        dlg = DiscountDialog(self, self.rate)
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            self.rate = dlg.value()
            self.btn_rate.setText(f"{self.rate*100:.0f}%")
            self.recalc()

    def _snap_w18(self):
        """لقطةٌ ظلّيةٌ لمكوّنات السطر بمكافئ 18 — مرجعُ تبديل العيار.

        **لماذا**: الخانة تعرض ثلاث منازل، وتبديل العيار قسمةٌ ثم
        ضرب. فوزنٌ كُتب 40.000 يعود 39.999 بعد ذهابٍ وإياب، فيظن
        المستخدم أن الرقم تغيّر وحده. الظلُّ لا يُقرَّب.
        """
        self._w18 = [kv.store(w.value(), self._karat_now)
                     for w in (self.gold, self.small, self.big)]

    def recalc(self, *_):
        """المشتقّات تتبع المكوّنات فوراً — بعيار السطر كما كُتبت."""
        if self._calc:
            return
        self._calc = True
        try:
            after = gold_math.stones_after_discount(self.big.value(),
                                                    self.rate)
            reg = gold_math.registered_weight(
                self.gold.value(), self.small.value(), self.big.value(),
                self.rate)
            standing = gold_math.standing_gold(
                self.gold.value(), self.small.value(), self.big.value())
            self.after.setValue(after)
            self.reg.setValue(reg)
            self.standing.setValue(standing)
        finally:
            self._calc = False

    def _parts_typed(self, *_):
        """مكوّنٌ كتبه المستخدم: تُحسب المشتقّات ثم تُؤخذ اللقطة.

        اللقطة هنا لا في `recalc`: تبديل العيار يستدعي `recalc` بعد
        أن يكتب الأوزان من الظلّ، فلو أخذت اللقطة هناك لدهست الظلَّ
        الدقيق بقيمةٍ مقرَّبة وضاع ما يحرسه.
        """
        if self._calc:
            return
        self.recalc()
        self._snap_w18()

    def _karat_changed(self, *_):
        """العيار في آخر السطر **يصف** ما كُتب قبله — لا يحوّله.

        الأوزان في التوريد تُكتب باليد من ورقة الورشة. فمن كتب 40 ثم
        اختار عيار 21 يعني «أربعون جراماً عيار 21» — لا أن تتحوّل
        الأربعون إلى 34.29. الأرقام تبقى كما كُتبت، والعيار يقول
        بأي عيارٍ تُقرأ، والتحويل إلى مكافئ 18 عند الترحيل وحده.
        """
        self._karat_now = self._k()
        self._snap_w18()

    def _clear_entry(self):
        """يُفرغ سطر الإدخال — والعيار والموديل يبقيان.

        الموديل يبقى عمداً: الدفعة الواحدة أطقمُ موديلٍ واحدٍ غالباً،
        فإعادة كتابته في كل سطرٍ عملٌ بلا فائدة. (وفي المبيعات يُمسح
        لأن كل سطرٍ هناك طقمٌ مستقل قد يكون من موديلٍ آخر.)
        """
        self._calc = True
        try:
            self.wo_no.clear()
            for w in (self.gold, self.small, self.big, self.after,
                      self.reg, self.standing, self.diamond):
                w.setValue(0)
            self.notes.clear()
        finally:
            self._calc = False

    def add_row(self):
        try:
            wo_no = self.wo_no.text().strip()
            if not wo_no:
                raise ValueError("أدخل الباركود")
            if any(b["wo_no"] == wo_no for b in self.batch):
                raise ValueError(
                    f"الباركود {wo_no} مضاف مسبقاً في هذه الدفعة")
            normal = self.is_normal()
            if normal and self.gold.value() <= 0:
                raise ValueError("أدخل الوزن")
            if self.gold.value() + self.small.value() + self.big.value() <= 0:
                raise ValueError("أدخل وزناً واحداً على الأقل")
            if normal:
                # «عادي»: لا موديل مكتوب — موديل الرقم المحفوظ إن وُجد
                # (لا الموديل الباقي في الخانة المخفيّة)، ولا مكوّنات
                with db(readonly=True) as conn:
                    m = inventory.saved_model(conn, wo_no) or ""
                self.batch.append({
                    "model_no": inventory.model_for(wo_no, m) or "",
                    "wo_no": wo_no, "gold": self.gold.value(),
                    "small_stones": 0.0, "big_stones": 0.0,
                    "discount_rate": self.rate, "diamond": 0.0,
                    "wage18": float(config.DEFAULT_WAGE_PER_GRAM),
                    "karat": kv.active(), "notes": ""})
                self._clear_entry()
                self.wo_no.setFocus()
                self.render_batch()
                order_notice.show(self, self.batch[-1]["model_no"])
                return True
            self.batch.append({
                "model_no": inventory.model_for(
                    wo_no, self.model_no.currentText()) or "",
                "wo_no": wo_no, "gold": self.gold.value(),
                "small_stones": self.small.value(),
                "big_stones": self.big.value(), "discount_rate": self.rate,
                "diamond": self.diamond.value(),
                # أجر البطاقة الافتراضي بمكافئ 18 مباشرةً — لا خانة له
                # في الشاشة، فلا يمرّ بتحويل عيارٍ يقرّبه.
                "wage18": float(config.DEFAULT_WAGE_PER_GRAM),
                "karat": self._k(),
                "notes": self.notes.text().strip()})
            self._clear_entry()
            self.wo_no.setFocus()
            self.render_batch()
            order_notice.show(self, self.batch[-1]["model_no"])
            return True
        except Exception as e:
            err(self, e)
            return False

    def edit_row(self, row=None):
        """يفتح السطر كاملاً للتصحيح — بخانات سطر الإدخال نفسها.

        `row` يأتي من زرّ السطر نفسه؛ وبلا رقمٍ يعمل على المحدَّد.
        """
        r = self.grid.currentRow() if row is None else int(row)
        if not (0 <= r < len(self.batch)):
            err(self, "اختر سطراً من الجدول أولاً")
            return
        b = self.batch[r]
        k0 = int(b.get("karat") or kv.active())
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(f"تعديل السطر — {b['wo_no']}")
        dlg.setMinimumWidth(460)
        w_model = kit.LineEdit(str(b.get("model_no") or ""))
        if inventory.is_bulk_no(b["wo_no"]):
            w_model.setText(inventory.ITALIAN_MODEL)
            w_model.setEnabled(False)
        w_no = kit.LineEdit(str(b["wo_no"]))
        w_karat = kit.ComboBox()
        for kk in config.KARATS:
            w_karat.addItem(f"عيار {kk}", kk)
        i = w_karat.findData(k0)
        if i >= 0:
            w_karat.setCurrentIndex(i)
        w_gold, w_small, w_big = wspin(), wspin(), wspin()
        w_gold.setValue(b["gold"])
        w_small.setValue(b["small_stones"])
        w_big.setValue(b["big_stones"])
        w_rate = mspin()
        w_rate.setValue(b["discount_rate"] * 100)
        w_dia = wspin()
        w_dia.setValue(float(b.get("diamond") or 0))
        w_notes = kit.LineEdit(str(b.get("notes") or ""))
        prev = QtWidgets.QLabel("")
        prev.setObjectName("cardSub")

        def _calc():
            reg = gold_math.registered_weight(
                w_gold.value(), w_small.value(), w_big.value(),
                w_rate.value() / 100.0)
            standing = gold_math.standing_gold(
                w_gold.value(), w_small.value(), w_big.value())
            u = kv.unit(int(w_karat.currentData() or k0))
            prev.setText(f"الوزن المقيد: {_nf.f2(reg)} {u}   ·   "
                         f"الذهب القائم: {_nf.f2(standing)} {u}")
        for w in (w_gold, w_small, w_big, w_rate):
            w.valueChanged.connect(_calc)
        w_karat.currentIndexChanged.connect(_calc)
        _calc()

        f = QtWidgets.QFormLayout()
        if self.is_normal() and not self._row_detailed(b):
            # 5.12.100: «عادي» — الرقم والوزن (المقيد) فقط
            f.addRow("الباركود:", w_no)
            f.addRow("الوزن:", w_gold)
            for w in (w_model, w_small, w_big, w_rate, w_dia, w_notes,
                      w_karat, prev):
                w.setParent(dlg)
                w.hide()
        else:
            f.addRow("رقم الموديل:", w_model)
            f.addRow("الباركود:", w_no)
            # بترتيب سطر الإدخال نفسه: المكوّنات ثم الملاحظة ثم العيار
            f.addRow("الذهب:", w_gold)
            f.addRow("الفصوص:", w_small)
            f.addRow("الأحجار:", w_big)
            f.addRow("نسبة الخصم %:", w_rate)
            f.addRow("💎 الماس (للعرض):", w_dia)
            f.addRow("ملاحظات:", w_notes)
            f.addRow("العيار:", w_karat)
            f.addRow(prev)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Save
            | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addLayout(f)
        lay.addWidget(box)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        no = w_no.text().strip()
        if not no:
            err(self, "أدخل الباركود")
            return
        if any(x is not b and x["wo_no"] == no for x in self.batch):
            err(self, f"الباركود {no} مضاف مسبقاً في هذه الدفعة")
            return
        if w_gold.value() + w_small.value() + w_big.value() <= 0:
            err(self, "أدخل وزناً واحداً على الأقل")
            return
        try:
            _model = inventory.model_for(no, w_model.text()) or ""
        except ValueError as e:
            err(self, e)
            return
        changed = _model != (b.get("model_no") or "")
        b.update({
            "model_no": _model,
            "wo_no": no, "gold": w_gold.value(),
            "small_stones": w_small.value(), "big_stones": w_big.value(),
            "discount_rate": w_rate.value() / 100.0,
            "diamond": w_dia.value(),
            "karat": int(w_karat.currentData() or k0),
            "notes": w_notes.text().strip()})
        self.render_batch()
        if changed:
            order_notice.show(self, _model)

    def remove_row(self, row=None):
        r = self.grid.currentRow() if row is None else int(row)
        if 0 <= r < len(self.batch):
            self.batch.pop(r)
            self.render_batch()

    def render_batch(self):
        rows = []
        total18 = 0.0
        t_dia = 0.0
        for b in self.batch:
            k = int(b.get("karat") or kv.active())
            after = gold_math.stones_after_discount(b["big_stones"],
                                                    b["discount_rate"])
            reg = gold_math.registered_weight(b["gold"], b["small_stones"],
                                              b["big_stones"],
                                              b["discount_rate"])
            standing = gold_math.standing_gold(b["gold"], b["small_stones"],
                                               b["big_stones"])
            rows.append(("", b.get("model_no") or "—", b["wo_no"],
                         f"عيار {k}", reg, standing, b["gold"],
                         b["small_stones"], b["big_stones"], after,
                         float(b.get("diamond") or 0),
                         f"{b['discount_rate']*100:.0f}%",
                         b["notes"] or "—"))
            t_dia += float(b.get("diamond") or 0)
            # الإجمالي يُجمع بمكافئ 18: أسطرٌ بأعيرةٍ مختلفة لا يصحّ
            # جمعها كما تُعرض.
            total18 += kv.store(reg, k)
        if rows:
            u = kv.active()
            rows.append(("", "الإجمالي", f"{len(self.batch)} طقم",
                         f"عيار {u}", round(kv.g(total18), 3),
                         "", "", "", "", "", round(t_dia, 3), "", ""))
        fill(self.grid, self._headers(), rows)
        two_line_header(self.grid, [self.HEAD_SHOWN.get(h, h)
                                    for h in self._headers()])
        self._hide_detail_cols()
        # 5.12.106: «الوزن» في «عادي» — لا «الوزن المقيد»
        word = self._weight_word()
        if word == "الوزن":
            self.grid.horizontalHeaderItem(
                self.COLS.index("الوزن المقيد")).setText(word)
        fit_columns(self.grid, self.COL_W)
        if rows:
            self._bold_row(len(rows) - 1)
            row_action_buttons(self.grid, len(self.batch),
                               on_edit=self.edit_row,
                               on_delete=self.remove_row,
                               edit_tip="تعديل هذا السطر كاملاً",
                               del_tip="حذف هذا السطر من الدفعة")
        self.totals.setText(
            f"عدد أطقم الدفعة: {len(self.batch)}   |   إجمالي {word}: "
            f"{_nf.f2(kv.g(total18))} {kv.unit()}"
            + (f"   |   💎 الماس (للعرض): {_nf.f2(t_dia)} جم"
               if t_dia > 0 else ""))
        self.recalc()

    @staticmethod
    def _row_detailed(b):
        """سطرٌ فيه ما لا يُرى في «عادي»: مكوّنات أو ماس أو ملاحظة أو عيارٌ
        غير عيار النظام."""
        return bool(float(b.get("small_stones") or 0)
                    or float(b.get("big_stones") or 0)
                    or float(b.get("diamond") or 0)
                    or (b.get("notes") or "").strip()
                    or int(b.get("karat") or kv.active()) != kv.active())

    def _weight_word(self):
        """«الوزن» والدفعة كلها «عادي»، و«الوزن المقيد» متى وُجد تفصيل."""
        return ("الوزن" if self.is_normal() and not any(
            self._row_detailed(b) for b in self.batch) else "الوزن المقيد")

    def _hide_detail_cols(self):
        """«عادي»: الجدول بالباركود والوزن المقيد (والموديل إن كان لسطرٍ
        موديلٌ محفوظ) — وسطرٌ تفصيليٌّ في الدفعة يُظهر الأعمدة كلها فلا
        يختفي شيءٌ من بياناته."""
        normal = self.is_normal() and not any(
            self._row_detailed(b) for b in self.batch)
        has_model = any((b.get("model_no") or "").strip()
                        for b in self.batch)
        always = {"", "الباركود", "الوزن المقيد"}
        for c, h in enumerate(self.COLS):
            hide = normal and h not in always and not (
                h == "رقم الموديل" and has_model)
            self.grid.setColumnHidden(c, hide)

    def _headers(self):
        """عناوين الجدول — بلا لاحقة عيارٍ لأن لكل سطرٍ عياره."""
        return list(self.COLS)

    def _bold_row(self, r):
        """صفُّ الإجمالي يُعلَّم فلا يُقرأ سطراً من الدفعة."""
        try:
            from ui import theme
            pal = theme.palette(theme.current_theme())
            bg = QtGui.QColor(pal.get("totBg", "#1C1A17"))
            ink = QtGui.QColor(pal.get("totFg", "#FFFFFF"))
        except Exception:
            bg, ink = QtGui.QColor("#1C1A17"), QtGui.QColor("#FFFFFF")
        for c in range(self.grid.columnCount()):
            item = self.grid.item(r, c)
            if item is None:
                continue
            f = item.font()
            f.setBold(True)
            item.setFont(f)
            item.setBackground(bg)
            item.setForeground(ink)

    # ══════════════════════════════════════════════════════════════
    #  مسوّدة الدفعة غير المرحَّلة
    # --------------------------------------------------------------
    #  الشاشة تُغلق عند الانتقال لغيرها، فدفعةٌ من عشرين طقماً كانت
    #  تضيع بخروجةٍ واحدة لمراجعة رقم. الشرح في `services/drafts.py`.
    # ══════════════════════════════════════════════════════════════

    def draft_state(self):
        """أسطر الدفعة كما هي — وهي قواميس بسيطة تُحفظ كما هي.

        الأوزان هنا **بعيار سطرها** لا بمكافئ 18، تماماً كما يراها
        المستخدم في الجدول، فتعود كما تركها. والتحويل يبقى في مكانه
        الوحيد: لحظة الترحيل.
        """
        if getattr(self, "is_editing", False):
            return None          # وضع التعديل لا يُحفظ مسوّدةً
        if not self.batch:
            return None
        return {"date": dstr(self.date), "karat": kv.active(),
                "dest": self._dest_code(),
                "scrap_karat": self.scrap_karat.currentData(),
                "reference": self.reference.text().strip(),
                "batch": [dict(b) for b in self.batch]}

    def apply_draft(self, d):
        if not d or not d.get("batch"):
            return False
        # المسوّدة محفوظة بعيار العرض وقت حفظها. لو بدّل المستخدم عيار
        # المصنع بينهما لصارت الأرقام بوحدةٍ أخرى — فلا تُستعاد بل
        # تُترك للمستخدم قراراً واعياً بدل أوزانٍ صامتة بوحدةٍ خاطئة.
        if int(d.get("karat") or kv.active()) != kv.active():
            return False
        self.batch = [dict(b) for b in d["batch"]]
        if d.get("date"):
            self.date.setDate(QtCore.QDate.fromString(d["date"],
                                                      "yyyy-MM-dd"))
        self._select_dest(d.get("dest"), d.get("scrap_karat"))
        self.reference.setText(d.get("reference") or "")
        self.render_batch()
        return True

    def _restore_draft(self):
        if getattr(self, "_draft_done", False):
            return
        self._draft_done = True
        try:
            if self.apply_draft(drafts.load(DRAFT_KEY,
                                            self.user.get("username"))):
                self.draft_note.setText(
                    "↩ استُعيدت دفعة لم تُرحَّل بعد — أكملها أو احذف "
                    "أسطرها.")
                self.draft_note.setVisible(True)
        except Exception:
            pass
        # 5.0: تُحفظ وهي تُكتب — لا عند المغادرة وحدها (انقطاع الكهرباء)
        keep_draft(self, DRAFT_KEY, self.user.get("username"))

    def on_close(self):
        """يُستدعى من `LazyScreen.release` عند مغادرة الشاشة."""
        try:
            drafts.save(DRAFT_KEY, self.user.get("username"),
                        self.draft_state())
        except Exception:
            pass

    # ══════════════════════════════════════════════════════════════
    #  الترحيل
    # ══════════════════════════════════════════════════════════════

    def post_batch(self, urgent=False):
        if not self.batch:
            err(self, "أضف طقماً واحداً على الأقل إلى الدفعة قبل الترحيل")
            return
        dest_id = self.dest.currentData()
        karat = (self.scrap_karat.currentData()
                 if self._is_scrap_dest() else None)
        if not ask(self, f"ترحيل {len(self.batch)} طقم إلى "
                         f"{self.dest.currentText()}"
                         + (f" (عيار {karat})" if karat else "")
                         + " بقيد محاسبي مجمّع واحد؟"
                         + ("\n\n⚡ دفعة مستعجلة: تُثبت في الحسابات الآن"
                            " وتبقى في «المستعجل» حتى تُستكمل."
                            if urgent else "")):
            return
        try:
            # التحقق من حياة القيد **قبل** فتح المعاملة — لا داخلها
            self.verify_edit_target()
            if not confirm_post(
                    self, f"دفعة توريد أطقم\n\n"
                          f"إلى حساب: {self.dest.currentText()}"
                          + (f" — عيار {karat}" if karat else "")
                          + f"\nعدد الأطقم: {len(self.batch)}\n"
                            f"التاريخ: {dstr(self.date)}"):
                return

            # الحد الفاصل: ما تحته يُخزَّن بمكافئ 18 دائماً مهما كان
            # عيار السطر — فالميزان لا يتزن إلا بوحدة واحدة.
            batch = [_to_store(b) for b in self.batch]
            _word = self._weight_word()
            with busy(self, "جارٍ ترحيل الدفعة…", stage="ترحيل توريد"):
                with db() as conn:
                    if self.is_editing:
                        # تحديث **تفاضلي** لا إعادة إنشاء: المباع يبقى
                        # كما هو، والموجود يُعدَّل، والجديد يُضاف —
                        # والقيد يُعدَّل بالفرق الصافي وحده.
                        res = inventory.update_supply_batch(
                            conn, self.editing_entry_id, batch,
                            dstr(self.date), self.user["username"],
                            dest_account_id=dest_id, scrap_karat=karat,
                            reference=self.reference.text().strip())
                    else:
                        res = inventory.create_work_orders_batch(
                            conn, batch, dstr(self.date),
                            self.user["username"],
                            dest_account_id=dest_id, scrap_karat=karat,
                            reference=self.reference.text().strip())
                    # المستعجل علامةٌ على القيد نفسه — في المعاملة ذاتها
                    _eid = res.get("entry_id")
                    if urgent:
                        pending.mark_urgent(conn, _eid,
                                            self.user["username"])
                    elif self.is_editing and pending.is_urgent(conn, _eid):
                        pending.complete_urgent(conn, _eid,
                                                self.user["username"])
                        res["urgent_done"] = True
            # ══ ما بعد هذه النقطة: المعاملة أُغلقت بنجاح ══
            # بناء الرسالة عرضٌ لا ترحيل. خطأٌ فيه كان يظهر للمستخدم
            # «خطأ» على عمليةٍ **تمّت وحُفظت** — فيعيدها ظانّاً أنها
            # فشلت. (وقع فعلاً: مفتاح `total_registered` كان ناقصاً في
            # مسار التعديل، فظهر `KeyError` إنجليزيّ بعد نجاح الحفظ.)
            if res.get("delta") is not None:
                # ملخّص التعديل التفاضلي
                parts = []
                if res.get("added"):
                    parts.append(f"أُضيف {len(res['added'])} طقم")
                if res.get("updated"):
                    parts.append(f"عُدّل {len(res['updated'])}")
                if res.get("removed"):
                    parts.append(f"حُذف {len(res['removed'])}")
                if res.get("kept_sold"):
                    parts.append(
                        f"{len(res['kept_sold'])} مباع بقي كما هو")
                if res.get("sold_edited"):
                    parts.append(
                        f"منها {len(res['sold_edited'])} مباع: تغيّر توريده"
                        " وفواتير بيعه كما هي")
                lines = ("   ·   ".join(parts)
                         + f"\nصافي التغيّر في مخزن الوجهة: "
                           f"{_nf.f2(kv.g(res['delta']), sep=False, sign=True)} {kv.unit()}"
                         + " — بتاريخ الدفعة نفسه"
                         + ("\nوما في الخزنة من أطقمٍ لها فواتير سابقة يأخذ"
                            " وزنه الجديد من اليوم، وفواتيرها كما هي."
                            if res.get("updated") else ""))
                if res.get("moved_dest"):
                    lines += (f"\nوحساب الوجهة نُقل من "
                              f"{res['moved_dest'][0]} إلى "
                              f"{res['moved_dest'][1]}.")
            else:
                def _one(i):
                    reg = _nf.f2(kv.g(i["registered_weight"]), sep=False)
                    if _word == "الوزن":
                        return f"• {i['work_order_no']}: {reg} {kv.unit()}"
                    std = _nf.f2(kv.g(i["standing_gold"]), sep=False)
                    return (f"• {i['work_order_no']}: مقيد {reg} / قائم "
                            f"{std} {kv.unit()}")
                lines = "\n".join(_one(i) for i in res["items"])
                if res.get("dest_name"):
                    lines = f"إلى حساب: {res['dest_name']}\n" + lines
            was_editing = bool(self.is_editing)
            if urgent:
                lines += ("\n\n⚡ دفعة مستعجلة — في قسم «المستعجل» حتى"
                          " تُستكمل أطقمها الباقية.")
            elif res.get("urgent_done"):
                lines += "\n\n✔ اكتملت الدفعة المستعجلة وخرجت من «المستعجل»."
            _sno = res.get("supply_no")
            if not _sno and res.get("entry_id"):
                try:
                    from models import supply_docs as _sd
                    with db(readonly=True) as _c:
                        _sno = _sd.number_of(_c, res["entry_id"])
                except Exception:
                    _sno = None
            posted(self, (f"تم ترحيل فاتورة الوارد {_sno} (قيد رقم "
                          f"{res.get('entry_id')})\n" if _sno else
                          f"تم ترحيل الدفعة بقيد رقم {res.get('entry_id')}\n")
                   + f"إجمالي {_word}: "
                       f"{_nf.f2(kv.g(res.get('total_registered') or 0), sep=False)} "
                       f"{kv.unit()}\n{lines}", "work_orders",
                   # التعديل يعيد أرقام الأطقم لا معرّفاتها — فتُعرف
                   # الفاتورة بقيدها في الحالين
                   self._sheet_wo(res.get("entry_id")),
                   # الدفعة بقيدها: الرقم التجميعي بطاقةٌ واحدة لكل دفعاته
                   editing=was_editing, entry_id=res.get("entry_id"))
            self.end_edit()
            self.batch = []
            self.reference.clear()
            # المسوّدة تُمحى فور الترحيل: بديلٌ عن الذاكرة لا عن الدفتر
            drafts.clear(DRAFT_KEY, self.user.get("username"))
            self.draft_note.setVisible(False)
            self.render_batch()
            self.refresh()
            self.load_urgent()
        except Exception as e:
            err(self, e)

    @staticmethod
    def _sheet_wo(entry_id):
        """معرّف طقمٍ من الدفعة — به تُفتح فاتورة الوارد للمعاينة."""
        if not entry_id:
            return None
        with db(readonly=True) as conn:
            r = conn.execute(
                "SELECT w.id FROM wo_batch_lines b JOIN work_orders w"
                " ON w.id=b.work_order_id OR (b.work_order_id IS NULL"
                " AND w.work_order_no=b.wo_no AND w.is_deleted=0)"
                " WHERE b.entry_id=? ORDER BY b.seq, b.id LIMIT 1",
                (entry_id,)).fetchone() or conn.execute(
                "SELECT id FROM work_orders WHERE entry_id=? AND"
                " is_deleted=0 ORDER BY id LIMIT 1",
                (entry_id,)).fetchone()
        return r["id"] if r else None

    def load_entry(self, entry_id):
        """يفتح دفعة توريد بقيدها (من «المستعجل») للاستكمال أو التعديل."""
        with db(readonly=True) as conn:
            wo = conn.execute(
                "SELECT id FROM work_orders WHERE entry_id=? AND"
                " is_deleted=0 ORDER BY id LIMIT 1", (entry_id,)).fetchone()
            if wo is None:
                ln = conn.execute(
                    "SELECT w.id FROM wo_batch_lines b JOIN work_orders w"
                    " ON w.work_order_no=b.wo_no AND w.is_deleted=0"
                    " WHERE b.entry_id=? ORDER BY b.seq LIMIT 1",
                    (entry_id,)).fetchone()
                wo = ln
        if wo is None:
            raise ValueError("لا أطقم مرتبطة بهذه الدفعة")
        self.load_document(wo["id"], entry_id=entry_id)

    def load_document(self, source_id, entry_id=None):
        """يفتح دفعة توريد قائمة للتعديل: يُنزل كل أطقم القيد المجمّع
        نفسه في الجدول (لأن عكس القيد يعكس الدفعة كاملة)."""
        try:
            with db() as conn:
                wo = conn.execute(
                    "SELECT * FROM work_orders WHERE id=?", (source_id,)).fetchone()
                if not wo:
                    raise ValueError("الباركود غير موجود")
                # الرقم التجميعي يُحدَّث قيدُه مع كل دفعة — فالدفعة المفتوحة
                # من «المستعجل» تُعرف بقيدها لا بقيد الطقم الأخير
                if entry_id:
                    wo = dict(wo)
                    wo["entry_id"] = entry_id
                # الطقم المباع يُعدَّل توريده أيضاً: تصحيح وزن مُدخل
                # خطأً واجب سواء بقي بالمخزن أو خرج. القيد العكسي
                # يُلغي أثر التوريد القديم كاملاً ويُرحَّل الجديد،
                # فالميزان يبقى سليماً وفاتورة البيع تظل قائمة على
                # الطقم نفسه بوزنه المصحَّح.
                # نقرأ **حصة الدفعة** من سطورها المحفوظة لا من رصيد
                # الطقم: الرقم التجميعي تراكمي، فرصيده يشمل كل
                # الدفعات السابقة ولا يمثل ما أُدخل هنا.
                # الطقم المحذوف من القوائم (5.1.8) لا يظهر هنا — وسطره
                # باقٍ في الدفعة بوزنه فلا يتغيّر قيدها بالحفظ
                lines = conn.execute(
                    "SELECT l.*, " + inventory.LINE_MODEL + " mnow"
                    " FROM wo_batch_lines l JOIN work_orders w"
                    " ON w.id=l.work_order_id AND w.is_deleted=0"
                    " WHERE l.entry_id=? ORDER BY l.seq, l.id",
                    (wo["entry_id"],)).fetchall()
                if lines:
                    rows = lines
                    src = "batch"
                else:
                    rows = conn.execute(
                        "SELECT * FROM work_orders WHERE entry_id=?"
                        " AND is_deleted=0 ORDER BY id",
                        (wo["entry_id"],)).fetchall()
                    src = "wo"
                # وجهة الدفعة من قيدها نفسه — لا من عمودٍ مستقل
                dline = inventory.batch_dest_line(conn, wo["entry_id"])
                dkarat = inventory.batch_dest_karat(conn, wo["entry_id"])
                dref = inventory.batch_reference(conn, wo["entry_id"])
            # المخزَّن بمكافئ 18 ← المعروض بعيار سطره
            if src == "batch":
                self.batch = [_to_view({
                    "model_no": r["mnow"] or "",
                    "wo_no": r["wo_no"], "gold": r["gold"],
                    "small_stones": r["small_stones"],
                    "big_stones": r["big_stones"],
                    "discount_rate": r["discount_rate"],
                    "wage_per_gram": r["wage_per_gram"],
                    "karat": (r["karat"] if "karat" in r.keys() else 0),
                    "diamond": (r["diamond"] if "diamond" in r.keys()
                                else 0) or 0,
                    "notes": r["notes"] or ""}) for r in rows]
            else:
                self.batch = [_to_view({
                    "model_no": (r["model_no"] if "model_no" in r.keys()
                                 else "") or "",
                    "wo_no": r["work_order_no"], "gold": r["gold_weight"],
                    "small_stones": r["small_stones"],
                    "big_stones": r["big_stones"],
                    "discount_rate": r["discount_rate"],
                    "wage_per_gram": r["wage_per_gram"], "karat": 0,
                    "diamond": (r["diamond_weight"]
                                if "diamond_weight" in r.keys() else 0) or 0,
                    "notes": r["notes"] or ""}) for r in rows]
            # التاريخ يبقى تاريخ العملية الأصلي: التعديل تصحيح لا
            # عملية جديدة، فتغيير تاريخه يُزحزح الأرصدة التاريخية.
            try:
                with db() as conn:
                    e = conn.execute(
                        "SELECT entry_date FROM journal_entries WHERE id=?",
                        (wo["entry_id"],)).fetchone()
                if e and e["entry_date"]:
                    self.date.setDate(QtCore.QDate.fromString(
                        e["entry_date"], "yyyy-MM-dd"))
            except Exception:
                pass
            # حساب الوجهة الأصلي يعود معها: التعديل لا يُدخل البضاعة
            # مخزناً غير الذي دخلته أولاً إلا باختيارٍ صريح.
            self._select_dest(dline["code"] if dline else None,
                              dkarat or None)
            self.reference.setText(dref or "")
            self.render_batch()
            self.begin_edit(wo["entry_id"], source_id)
        except Exception as e:
            err(self, e)

    def on_edit_cancelled(self):
        self.batch = []
        self.reference.clear()     # 5.12.114: لا يبقى بيانها للدفعة التالية
        self.render_batch()

    def refresh(self):
        # اقتراح الموديلات المسجّلة سابقاً
        try:
            from models import models_catalog as _mc
            with db() as conn:
                names = _mc.model_names(conn)
            cur = self.model_no.currentText()
            self.model_no.clear()
            self.model_no.addItems(names)
            self.model_no.setCurrentText(cur)
        except Exception:
            pass
        with db() as conn:
            if not self.wo_no.text().strip():
                self.wo_no.setPlaceholderText(
                    f"مقترح: {inventory.next_wo_no(conn)}")
            snap = inventory.stock_snapshot(conn)
            self._reload_dests(conn)
        self.tazeena_label.setText(
            f"رصيد خزينة التصنيع: {_nf.f2(kv.g(snap['tazeena_gold']), sep=False)} "
            f"جم {kv.label()}   |   "
            f"الذهب المشغول: {_nf.f2(kv.g(snap['mashghool_gold']), sep=False)} جم "
            f"({snap['wo_count']} طقم)")
        self.render_batch()
        self._restore_draft()
        self.load_urgent()           # عدّاد «المستعجل» على عنوانه


# ══ 5.3.2: اختصاراتٌ في الشريط العلوي — بجوار «إغلاق الشاشة» ══
def _shortcut_tools(self):
    if getattr(self, "_sc_btns", None) is None:
        from ui.widgets import shortcuts as _sc
        self._sc_btns = _sc.buttons(self, _sc.SUPPLY)
    return list(self._sc_btns)


ProductionScreen.toolbar_widgets = _shortcut_tools
