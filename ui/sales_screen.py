# -*- coding: utf-8 -*-
"""شاشة المبيعات والمرتجعات — ثلاث طبقات: العملية والطرف (ومن أي حساب
يخرج الذهب)، ثم سطر إدخال الطقم بترتيب الورقة نفسها والتنقّل فيه
بـEnter والأسهم، ثم البنود بأعمدة الفاتورة المطبوعة حرفياً وصفُّ
إجماليٍّ في ذيلها ولوحاتُ ما بعد الفاتورة.

تدعم: عيار إدخالٍ لكل سطر (والقيد بمكافئ 18 دائماً)، والتحويل الداخلي
(إعادة تشغيل)، والرقمان التجميعيان 00010 و0010 بالوزن الجزئي، والمرتجع لباركود
غير مسجّل، وإشعاراً مديناً ضريبياً لفاتورة سابقة غير ضريبية.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit, theme

import config
from database.database import db
from models import entities, inventory, invoices, pending, stock_home
from models.accounts import acc_id
from models.inventory import BULK_LABEL, is_bulk_no
from services import drafts, plan
from ui.widgets import plan_tabs
from ui.widgets.draft_keeper import keep as keep_draft
from services import gold_math, karat_view as kv
from ui.widgets.common import (busy, cell, confirm_post, posted, ask,
                               big_label, date_after_edit, date_edit, dstr,
                               enter_chain, err,
                               fill, info, load_pref,
                               make_table, mspin, reload_combo,
                               row_action_buttons, row_height, run_bg,
                               save_pref, search_combo, show_model_image,
                               TitledSections, wspin, zspin,
                               pick_image_file, show_image_file,
                               view_or_add_model_image)
from ui.widgets import art_strip
from ui.widgets.art_strip import (NUM_INK, TEXT_INK,
                                  ArtGroup, ArtStrip, Digits, GoldLine,
                                  fit_font, ink_height, ink_shift, less)
from ui.widgets.table_fit import fit_columns, two_line_header
from ui.widgets.model_pic import ModelPic, thumb, thumb_file
from services import numfmt as _nf
from ui.widgets.common import guard_click

DRAFT_KEY = "sales"


class _HeldEnterGuard(QtCore.QObject):
    """إصبعٌ باقٍ على Enter لا يضيف السطر (4.61).

    المفتاح المضغوط باستمرار يكرّر نفسه (auto-repeat) عشرات المرات في
    الثانية: فكان يمشي على الخانات حتى الأجر — وهذا مقصود — ثم تُحسب
    تكراراته «الضغطةَ الثانية» فيُضاف السطر قبل أن تُرفع اليد. الآن عند
    الوقفة على الأجر لا يضيف السطر إلا **ضغطةٌ جديدة بعد رفع الإصبع**:
    تكرارات المفتاح تُبتلع، ويُشترط تحريرٌ حقيقي له منذ الوقفة.

    يُركَّب على خانة الأجر **بعد** سلسلة Enter فيسبقها (آخر مرشّحٍ
    يُركَّب هو أول من يرى الحدث).
    """

    KEYS = (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter)

    def __init__(self, screen):
        super().__init__(screen)
        self.screen = screen

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t not in (QtCore.QEvent.KeyPress, QtCore.QEvent.KeyRelease):
            return False
        if ev.key() not in self.KEYS:
            return False
        if t == QtCore.QEvent.KeyRelease:
            # تحريرٌ حقيقي — لا ما يولّده التكرار التلقائي في بعض الأنظمة
            if not ev.isAutoRepeat():
                self.screen._enter_up = True
            return False
        if self.screen._wage_armed and (ev.isAutoRepeat()
                                        or not self.screen._enter_up):
            return True           # الإصبع ما زال على Enter: لا إضافة
        return False


class _WageDelegate(QtWidgets.QStyledItemDelegate):
    """خانتا الأجر في جدول البنود تُكتبان في مكانهما (4.59).

    كان تصحيح أجر سطرٍ يمرّ بنافذة «✎» كاملة، ومراجعةُ أجور فاتورةٍ من
    عشرة أسطر عشرُ نوافذ. الآن نقرةٌ على الخانة تفتحها للكتابة، وEnter
    يحفظ وينزل إلى خانة الأجر في السطر التالي مفتوحةً — فتُراجَع أجور
    الفاتورة كلها متتابعةً بلوحة المفاتيح. ↑ ↓ تصعد وتنزل كذلك، وEsc
    يتراجع عمّا كُتب. والخانة حقلٌ ذكي كخانات الإدخال: «120+35» تُحسب،
    والأرقام العربية تُقبل.

    ما يُكتب يدخل بيانات السطر **فوراً** (`_set_inline_wage`)؛ وإعادةُ رسم
    الجدول والنزول للسطر التالي تتأخّر لحظةً حتى تُغلق الخانة — فترحيلٌ
    بـF2 والخانة مفتوحة لا يفوته الرقم الجديد.
    """

    def __init__(self, screen):
        super().__init__(screen.items_table)
        self.screen = screen
        self.editor = None
        self.index = None
        self.move = 0
        self.cancelled = False

    def createEditor(self, parent, option, index):
        ed = mspin()
        ed.setParent(parent)
        ed.setAlignment(QtCore.Qt.AlignCenter)
        ed.setFrame(False)
        ed.setToolTip("Enter يحفظ وينزل للسطر التالي · ↑ ↓ تنقّل · "
                      "Esc تراجع")
        self.editor = ed
        self.index = QtCore.QPersistentModelIndex(index)
        self.move = 0
        self.cancelled = False
        return ed

    def paint(self, painter, option, index):
        """5.12.96: الخانة تُرسم كبقية أعمدة الجدول — كان رسّام Qt العادي
        يُسقط لون صفّ «الإجمالي» فيختفي مجموع الأجور (أبيض على أبيض)."""
        base = self.screen.items_table.itemDelegate()
        if base is None or base is self:
            return super().paint(painter, option, index)
        base.paint(painter, option, index)

    def setEditorData(self, editor, index):
        # Qt يحدّد النص كله عند الفتح، فالكتابة تستبدل القيمة كلها
        editor.setValue(self.screen._inline_value(index.row(),
                                                  index.column()))

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect)

    def setModelData(self, editor, model, index):
        """لا يُكتب نصٌّ في الخانة: السطر يُحدَّث ثم يُعاد رسم الجدول."""
        if self.cancelled:
            return
        self.cancelled = True          # مرةً واحدة لكل فتح
        try:
            editor.interpretText()
            val = editor.value()
        except RuntimeError:
            return
        row, col, move = index.row(), index.column(), self.move
        self.move = 0
        changed = self.screen._set_inline_wage(row, col, val)
        QtCore.QTimer.singleShot(
            0, lambda: self.screen._after_inline_wage(row, col, move,
                                                     changed))

    def eventFilter(self, editor, ev):
        if ev.type() == QtCore.QEvent.KeyPress:
            k = ev.key()
            if k in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                self.move = 1
            elif k in (QtCore.Qt.Key_Down, QtCore.Qt.Key_Up,
                       QtCore.Qt.Key_Tab, QtCore.Qt.Key_Backtab):
                # السهمان يزيدان قيمة الحقل وينقصانها في العادة — وهنا
                # يتنقّلان بين الأسطر. وTab لا يتجوّل في خانات السطر
                # الأخرى (لا تُكتب): يحفظ ويبقى.
                self.move = {QtCore.Qt.Key_Down: 1,
                             QtCore.Qt.Key_Up: -1}.get(k, 0)
                self.commitData.emit(editor)
                self.closeEditor.emit(
                    editor, QtWidgets.QAbstractItemDelegate.NoHint)
                return True
        return super().eventFilter(editor, ev)

    def is_open(self):
        try:
            return self.editor is not None and self.editor.isVisible()
        except RuntimeError:
            self.editor = None
            return False

    def flush(self):
        """ما كُتب في الخانة المفتوحة يُعتمد الآن — قبل الترحيل أو التعليق
        أو تفريغ الفاتورة."""
        if not self.is_open() or self.cancelled or self.index is None:
            return False
        ed = self.editor
        try:
            ed.interpretText()
            val = ed.value()
        except RuntimeError:
            return False
        row, col = self.index.row(), self.index.column()
        self.cancelled = True
        self.closeEditor.emit(ed, QtWidgets.QAbstractItemDelegate.NoHint)
        if self.screen._set_inline_wage(row, col, val):
            self.screen._after_inline_wage(row, col, 0, True)
        return True

    def cancel(self):
        """Esc والخانة مفتوحة: تُغلق كما كانت بلا حفظ."""
        if not self.is_open():
            return False
        self.cancelled = True
        self.closeEditor.emit(
            self.editor, QtWidgets.QAbstractItemDelegate.RevertModelCache)
        self.screen.items_table.setFocus()
        return True


class NewReturnItemDialog(QtWidgets.QDialog):
    """إدخال طقم غير مسجّل عائد بمرتجع — بوزنه ومكوّناته."""

    def __init__(self, parent, wo_no, sale=False, karat=None, buy=False):
        super().__init__(parent)
        # الأوزان والأجر بعيار السطر — وبه تُحفظ (5.12.106)
        u = self._unit = kv.unit(karat)
        self.setWindowTitle(f"طقم جديد: {wo_no}" if buy
                            else f"طقم غير مسجّل: {wo_no}")
        self.setMinimumWidth(420)
        self.gold = wspin()
        self.small = wspin()
        self.big = wspin()
        self.rate = mspin()
        self.rate.setValue(config.STONE_DISCOUNT_RATE * 100)
        self.wage = mspin()
        self.wage.setValue(config.DEFAULT_WAGE_PER_GRAM)
        self.preview = QtWidgets.QLabel("")
        for w in (self.gold, self.small, self.big, self.rate):
            w.valueChanged.connect(self._calc)

        note = QtWidgets.QLabel(
            f"الباركود {wo_no} غير مسجّل في النظام.\n"
            + ("أدخل وزنه ومكوّناته — يدخل الخزنة بهذه الفاتورة." if buy else
               "أدخل وزنه ومكوّناته — يُسجَّل في مخزونك ثم يُباع بهذه "
               "الفاتورة مباشرةً (بلا شاشة الوارد)." if sale else
               "أدخل وزنه ومكوّناته لتسجيله وإرجاعه للمخزون."))
        note.setWordWrap(True)
        f = QtWidgets.QFormLayout()
        f.addRow(note)
        f.addRow(f"الذهب ({u}):", self.gold)
        f.addRow(f"الفصوص ({u}):", self.small)
        f.addRow(f"الأحجار ({u}):", self.big)
        f.addRow("نسبة خصم الأحجار %:", self.rate)
        f.addRow(f"الأجر/{u}:", self.wage)
        f.addRow(self.preview)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(box)
        self._calc()

    def _calc(self):
        from services import gold_math
        reg = gold_math.registered_weight(
            self.gold.value(), self.small.value(), self.big.value(),
            self.rate.value() / 100.0)
        self.preview.setText(f"الوزن: {_nf.f2(reg)} {self._unit}")

    def values(self):
        """القيم كما أدخلها المستخدم — بعيار السطر لا بمكافئ 18.

        التحويل عند الحفظ وحده (`add_item`)، فتبقى النافذة تعرض ما
        كُتب فيها حرفياً.
        """
        return {"gold": self.gold.value(), "small": self.small.value(),
                "big": self.big.value(), "rate": self.rate.value() / 100.0,
                "wage": self.wage.value()}


class BulkWeightDialog(QtWidgets.QDialog):
    """نافذة إدخال الوزن المطلوب من رقمٍ تجميعي (00010 أو 0010)."""

    def __init__(self, parent, available, is_sale, wo_no="", karat=None,
                 buy=False):
        super().__init__(parent)
        u = kv.unit(karat)           # المتاح والمطلوب بعيار السطر
        self.setWindowTitle(f"الرقم التجميعي {wo_no}".strip())
        self.w = wspin()
        form = QtWidgets.QFormLayout(self)
        form.addRow(QtWidgets.QLabel(
            f"الرصيد التجميعي المتاح حالياً: {_nf.f2(available)} {u}"
            if is_sale else
            f"الرصيد التجميعي الحالي: {_nf.f2(available)} {u} "
            + ("(الشراء يزيده)" if buy else "(المرتجع يزيده)")))
        form.addRow(f"الوزن المطلوب ({u}):", self.w)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)

    def value(self):
        return self.w.value()


class TaxDebitNoteDialog(QtWidgets.QDialog):
    """إشعار مدين ضريبي: تسوية ضريبية لاحقة لفاتورة سابقة غير ضريبية."""

    def __init__(self, parent, username):
        super().__init__(parent)
        self.username = username
        self.setWindowTitle("تسويات على أرصدة العملاء")
        self.setMinimumWidth(760)
        tabs = QtWidgets.QTabWidget()
        tabs.addTab(self._tax_tab(), "إشعار مدين ضريبي")
        tabs.addTab(self._direct_tab(), "إضافة مبلغ مباشر")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(tabs)
        self.reload()
        self.reload_entities()

    def _tax_tab(self):
        w = QtWidgets.QWidget()
        self.invoice = kit.ComboBox()
        self.date = date_edit()
        self.preview = big_label()
        self.invoice.currentIndexChanged.connect(self.update_preview)
        btn = kit.PushButton("إصدار الإشعار وترحيل قيد الضريبة")
        btn.clicked.connect(self.issue)
        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(QtWidgets.QLabel(
            "اختر فاتورة سابقة صدرت بدون ضريبة ليصدر لها إشعار مدين ضريبي "
            "ملحق برقمها. القيد: مدين حساب العميل / دائن ضريبة المخرجات — "
            "دون أي مساس برصيد المخزون أو أوزان الفاتورة الأصلية."))
        form = QtWidgets.QFormLayout()
        form.addRow("الفاتورة غير الضريبية:", self.invoice)
        form.addRow("تاريخ الإشعار:", self.date)
        form.addRow(self.preview)
        lay.addLayout(form)
        lay.addWidget(btn)
        return w

    def _direct_tab(self):
        """إضافة مبلغ مباشر لرصيد العميل دون المساس بالصندوق."""
        w = QtWidgets.QWidget()
        self.adj_entity = search_combo("اكتب اسم الجهة…")
        self.adj_entity.currentIndexChanged.connect(self.adj_preview)
        self.adj_amount = mspin()
        self.adj_amount.valueChanged.connect(self.adj_preview)
        self.adj_dir = kit.ComboBox()
        self.adj_dir.addItem("زيادة رصيد العميل المدين (عليه)", "debit")
        self.adj_dir.addItem("تخفيض رصيد العميل (له)", "credit")
        self.adj_contra = kit.ComboBox()
        self.adj_contra.addItem("حساب التسويات المباشرة (2900)", "adjust")
        self.adj_contra.addItem("حساب ضريبة المخرجات (2100)", "vat")
        self.adj_date = date_edit()
        self.adj_note = kit.LineEdit()
        self.adj_note.setPlaceholderText("بيان التسوية (اختياري)")
        self.adj_prev = big_label()
        btn = kit.PushButton("ترحيل التسوية المباشرة")
        btn.clicked.connect(self.issue_direct)
        lay = QtWidgets.QVBoxLayout(w)
        lay.addWidget(QtWidgets.QLabel(
            "إضافة مبلغ مباشر إلى رصيد العميل النقدي دون ربطه بفاتورة، "
            "ودون أي مساس بحساب الصندوق أو البنك — قيد تسوية دفتري بحت "
            "مقابل حساب التسويات أو الضريبة."))
        form = QtWidgets.QFormLayout()
        form.addRow("الجهة:", self.adj_entity)
        form.addRow("المبلغ (ريال):", self.adj_amount)
        form.addRow("اتجاه التسوية:", self.adj_dir)
        form.addRow("الحساب المقابل:", self.adj_contra)
        form.addRow("التاريخ:", self.adj_date)
        form.addRow("البيان:", self.adj_note)
        form.addRow(self.adj_prev)
        lay.addLayout(form)
        lay.addWidget(btn)
        return w

    def reload_entities(self):
        with db() as conn:
            reload_combo(self.adj_entity, entities.list_entities(conn),
                        lambda r: ((("🏢 " if r["is_internal"] else
                                    f"[{entities.TYPE_LABELS[r['entity_type']]}] ")
                                   + r["name"])))
        self.adj_preview()

    def adj_preview(self):
        eid = self.adj_entity.currentData()
        if eid is None:
            self.adj_prev.setText("")
            return
        with db() as conn:
            g, c = entities.balances(conn, eid)
        self.adj_prev.setText(
            f"رصيد العميل الحالي — نقد: {_nf.f2(c)} ريال "
            f"(هذه التسوية لا تمس الصندوق إطلاقاً)")

    def issue_direct(self):
        try:
            eid = self.adj_entity.currentData()
            if eid is None:
                raise ValueError("اختر الجهة")
            with db() as conn:
                res = invoices.create_direct_adjustment(
                    conn, eid, self.adj_amount.value(), dstr(self.adj_date),
                    self.username, contra=self.adj_contra.currentData(),
                    direction=self.adj_dir.currentData(),
                    notes=self.adj_note.text().strip())
            info(self, f"تمت التسوية المباشرة {res['note_no']} بمبلغ "
                       f"{_nf.f2(res['amount'])} ريال مقابل حساب "
                       f"{res['contra_code']} — دون أي مساس بالصندوق.")
            self.adj_amount.setValue(0)
            self.adj_note.clear()
            self.adj_preview()
        except Exception as e:
            err(self, e)

    def reload(self):
        with db() as conn:
            rows = conn.execute(
                "SELECT i.id, i.invoice_no, i.invoice_date, i.total_wages,"
                " e.name cname FROM invoices i JOIN entities e"
                " ON e.id=i.customer_id WHERE i.is_deleted=0"
                " AND i.vat_applied=0 AND i.kind='sale'"
                " AND e.entity_type<>'internal'"
                " AND NOT EXISTS (SELECT 1 FROM tax_debit_notes n"
                "                 WHERE n.invoice_id=i.id AND n.is_deleted=0)"
                " ORDER BY i.id DESC").fetchall()
        self.invoice.clear()
        for r in rows:
            self.invoice.addItem(
                f"{r['invoice_no']} — {r['cname']} — {r['invoice_date']} — "
                f"أجور {_nf.f2(r['total_wages'])}", r["id"])
        self.update_preview()

    def update_preview(self):
        iid = self.invoice.currentData()
        if iid is None:
            self.preview.setText("لا توجد فواتير غير ضريبية بانتظار تسوية.")
            return
        with db() as conn:
            r = conn.execute("SELECT total_wages FROM invoices WHERE id=?",
                             (iid,)).fetchone()
        base = r["total_wages"] if r else 0.0
        self.preview.setText(
            f"الوعاء: {_nf.f2(base)} ريال — الضريبة المستحقة "
            f"({config.VAT_RATE*100:.0f}%): {_nf.f2(gold_math.wages_vat(base))} ريال")

    def issue(self):
        try:
            iid = self.invoice.currentData()
            if iid is None:
                raise ValueError("لا توجد فاتورة قابلة للتسوية")
            with db() as conn:
                res = invoices.create_tax_debit_note(
                    conn, iid, dstr(self.date), self.username)
            info(self, f"تم إصدار الإشعار {res['note_no']} بقيمة ضريبة "
                       f"{_nf.f2(res['vat_amount'])} ريال (قيد {res['entry_id']})")
            self.reload()
        except Exception as e:
            err(self, e)


class InvoiceLayoutBox(QtWidgets.QFrame):
    """«نوع الفاتورة: عادية · تفصيلية» (5.12.96، و5.12.100 بالشاشة) — آخر
    اختيارٍ يُحفظ.

    عادية: الباركود والعدد والوزن والعيار والأجر (5.12.106) — في سطر
    الإدخال والجدول والطباعة. وتفصيلية: كل الخانات والأعمدة (الموديل والذهب والفصوص
    والأحجار…). القيد واحدٌ في الحالين.

    5.12.113: لا تظهر في الشاشة — الاختيار من «⚙ عرض ← نوع الفواتير
    المعتمد» وحده لكل الشاشات (`ui.doc_layout`)، وهذه تحمله وتتبعه."""
    changed = QtCore.pyqtSignal()

    def __init__(self, trade, username="", parent=None):
        super().__init__(parent)
        from services.print_manager import INVOICE_LAYOUT_KEYS
        from ui.widgets.common import load_pref
        self.key = INVOICE_LAYOUT_KEYS.get(trade, INVOICE_LAYOUT_KEYS["sale"])
        self.username = username or ""
        self.b_simple = kit.RadioButton("عادية")
        self.b_simple.setToolTip("الباركود والعدد والوزن والعيار والأجر —"
                                 " في الإدخال والجدول والطباعة")
        self.b_full = kit.RadioButton("تفصيلية")
        self.b_full.setToolTip("كل الخانات والأعمدة: الموديل والصورة والذهب"
                               " والفصوص والأحجار والوزن القائم والعيار")
        self._g = QtWidgets.QButtonGroup(self)
        self._g.addButton(self.b_full)
        self._g.addButton(self.b_simple)
        simple = str(load_pref(self.key, "full")) == "simple"
        (self.b_simple if simple else self.b_full).setChecked(True)
        lbl = QtWidgets.QLabel("نوع الفاتورة:")
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(8, 0, 8, 0)
        lay.setSpacing(8)
        for w in (lbl, self.b_simple, self.b_full):
            w.setFocusPolicy(QtCore.Qt.NoFocus)   # لا يقطع سلسلة Enter
            lay.addWidget(w)
        self.b_simple.toggled.connect(self._save)
        # 5.12.110: «نوع الفواتير المعتمد» من قائمة «عرض» يحوّلها في الحال
        from ui import doc_layout
        doc_layout.bus().changed.connect(self._follow)

    def _follow(self):
        from ui.widgets.common import load_pref
        simple = str(load_pref(self.key, "full")) == "simple"
        (self.b_simple if simple else self.b_full).setChecked(True)

    def is_simple(self):
        return self.b_simple.isChecked()

    def _save(self, *_):
        from ui.widgets.common import save_pref
        save_pref(self.key, "simple" if self.is_simple() else "full",
                  self.username)
        self.changed.emit()


class QRDialog(QtWidgets.QDialog):
    def __init__(self, parent, res):
        super().__init__(parent)
        self.setWindowTitle(f"فاتورة {res['invoice_no']} — QR هيئة الزكاة")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(big_label(
            f"الإجمالي شامل الضريبة: {_nf.f2(res['grand_total'])} ريال — "
            f"الضريبة: {_nf.f2(res['vat'])} ريال"))
        # الصورة تُبنى الآن لا عند الحفظ — فالحفظ يبقى فورياً
        if not res.get("qr_path") and res.get("qr_base64"):
            try:
                from services import zatca
                res["qr_path"] = zatca.generate_qr_image(
                    res["qr_base64"], res["invoice_no"])
            except Exception:
                res["qr_path"] = None
        if res.get("qr_path"):
            img = QtWidgets.QLabel()
            img.setAlignment(QtCore.Qt.AlignCenter)
            img.setPixmap(QtGui.QPixmap(res["qr_path"]).scaledToWidth(
                240, QtCore.Qt.SmoothTransformation))
            lay.addWidget(img)
        else:
            lay.addWidget(QtWidgets.QLabel(
                "لعرض صورة QR ثبّت: pip install qrcode Pillow\n"
                "محتوى TLV Base64 (متوافق مع ZATCA):"))
        txt = QtWidgets.QTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(res["qr_base64"])
        txt.setMaximumHeight(90)
        lay.addWidget(txt)


class _NoteLabel(QtWidgets.QLabel):
    """سطرُ تنبيهٍ يختفي وهو فارغ (5.0.5) — فلا يترك فراغاً في الرأس."""

    def setText(self, text):
        super().setText(text)
        self.setVisible(bool(text))


class _Elided(QtWidgets.QLabel):
    """سطرٌ لا يفرض عرضه (فلا يعود شريط السحب الأفقي): يصغر خطّه قليلاً،
    ثم يُختصر بنقطٍ إن ضاق عنه المكان — وكاملُه في التلميح."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                           QtWidgets.QSizePolicy.Preferred)
        self.setMinimumWidth(0)
        self.plain = False           # اللوحة العادية: `QLabel` كما هو
        self.ink = None              # حبرُه من ألوان اللوحات (`art_strip.ink`)
        self.less = 0                # كم يصغر خطّه حين يتراصّ الشريط

    def paintEvent(self, e):
        if self.plain:
            super().paintEvent(e)
            return
        r = QtCore.QRectF(self.contentsRect())
        if r.width() < 44:           # لا يسع كلمة: كاملُه في التلميح
            return
        p = QtGui.QPainter(self)
        f = less(self.font(), self.less)
        r.translate(0, ink_shift(f, r.height()))
        f = fit_font(f, self.text(), r.width(),
                     max(9, self.fontInfo().pixelSize() - 3))
        p.setFont(f)
        p.setPen(art_strip.ink(self.ink) if self.ink else
                 self.palette().color(QtGui.QPalette.WindowText))
        p.drawText(r, int(self.alignment() | QtCore.Qt.AlignVCenter
                          | QtCore.Qt.TextDontClip),
                   QtGui.QFontMetrics(f).elidedText(
                       self.text(), QtCore.Qt.ElideRight, int(r.width())))
        p.end()


class _Panel(QtWidgets.QFrame):
    """لوحةُ رقمٍ واحد في سطر: عنوانٌ صغير، ثم سطرُ شرح، ثم الرقم كبيراً.

    الأرقام التي يُسأل عنها بعد كل فاتورة (الوزن · الأجور · رصيد
    العميل) كانت سطراً نصياً واحداً تحت الجدول تقرؤه العين بجهد.
    هنا كلُّ رقمٍ في لوحته، فيُلتقط بنظرةٍ لا بقراءة.
    """

    def __init__(self, title, sub=""):
        # مدمجة (سطرٌ للعنوان والرقم): الجدول فوقها يأخذ المساحة كلّها،
        # والشاشة كلّها أمام العين بلا تمريرٍ صعوداً ونزولاً
        super().__init__()
        # 5.12.145: على الشريط الفني — العنوان ثم الرقم كبيراً ثم
        # الشرح، والخانة بعرضها كاملاً لكلٍّ منها فلا ينكسر العنوان
        self.setObjectName("artCell")
        g = self.grid = QtWidgets.QGridLayout(self)
        g.setSpacing(0)
        g.setContentsMargins(10, 0, 10, 0)
        t = self.title = _Elided(title)
        t.setObjectName("chipTitle")
        t.ink = "title"
        self.value = Digits("—")
        self.value.setObjectName("chipValue")
        # الرقم الطويل يصغر في خانته — لا يفرض عرضه على صفّ اللوحات
        self.value.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                 QtWidgets.QSizePolicy.Preferred)
        self.value.setMinimumWidth(60)
        self.sub = _Elided(sub, self)
        self.sub.setObjectName("chipSub")
        self.sub.ink = "sub"
        self.sub.setToolTip(sub)
        g.setRowStretch(0, 1)
        g.setRowStretch(4, 1)
        g.setColumnStretch(1, 1)
        self._mode = None
        self.set_mode("full")
        self.sub.setVisible(bool(sub))
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Preferred)

    def set_mode(self, mode):
        """«full» ثلاثة أسطرٍ براحتها · «tight» الثلاثة متراصّة · «row»
        سطران (الشرح بجوار الرقم) — بقدر ما يترك جدول البنود. و«plain»
        اللوحة العادية كما كانت قبل الأشرطة."""
        if mode == self._mode:
            return
        was, self._mode = self._mode, mode
        g, row = self.grid, mode == "row"
        for x in (self.title, self.value, self.sub):
            g.removeWidget(x)
        if "plain" in (was, mode):
            self._dress(mode == "plain")
        if mode == "plain":
            return
        g.addWidget(self.title, 1, 0, 1, 2)
        if row:
            g.addWidget(self.value, 2, 0)
            g.addWidget(self.sub, 2, 1)
        else:
            g.addWidget(self.value, 2, 0, 1, 2)
            g.addWidget(self.sub, 3, 0, 1, 2)
        g.setHorizontalSpacing(8 if row else 0)
        self.value.setSizePolicy(
            QtWidgets.QSizePolicy.Preferred if row
            else QtWidgets.QSizePolicy.Ignored,
            QtWidgets.QSizePolicy.Preferred)
        for x, h in zip((self.title, self.value, self.sub), self._heights()):
            x.less = 0 if mode == "full" else 1
            if mode == "full":
                x.setMinimumHeight(0)
                x.setMaximumHeight(16777215)
            else:
                x.setFixedHeight(h)

    def _dress(self, plain):
        """العادية: العنوان وتحته الشرح، والرقم بجانبهما بارتفاعهما في
        بطاقةٍ بيضاء (5.1.2) — والفنية: ثلاثة أسطرٍ على الشريط."""
        P = QtWidgets.QSizePolicy
        g, t, v, s = self.grid, self.title, self.value, self.sub
        self.setObjectName("chip" if plain else "artCell")
        # العنوان ينكسر سطرين في الشاشة الضيّقة بدل أن يفرض عرضه (5.0.5)
        t.setWordWrap(plain)
        t.setMinimumWidth(70 if plain else 0)
        t.setSizePolicy(P.Preferred if plain else P.Ignored, P.Preferred)
        v.setSizePolicy(P.Preferred if plain else P.Ignored, P.Preferred)
        v.setMinimumWidth(0 if plain else 60)
        self.setSizePolicy(P.Preferred, P.Maximum if plain else P.Preferred)
        for x in (t, v, s):
            x.plain, x.less = plain, 0
            x.setMinimumHeight(0)
            x.setMaximumHeight(16777215)
        for r in (0, 4):
            g.setRowStretch(r, 0 if plain else 1)
        g.setColumnStretch(0, 1 if plain else 0)
        g.setColumnStretch(1, 0 if plain else 1)
        g.setContentsMargins(10, 2 if plain else 0, 10, 2 if plain else 0)
        g.setVerticalSpacing(0)
        if plain:
            g.setHorizontalSpacing(8)
            g.addWidget(t, 0, 0)
            g.addWidget(s, 1, 0)
            g.addWidget(v, 0, 1, 2, 1, QtCore.Qt.AlignVCenter)
        art_strip.repolish(self, t, v, s)

    def _heights(self):
        """ارتفاع كل سطرٍ متراصّاً: حروفُه نفسها بخطّ هذا الجهاز."""
        out = []
        for x, ref in ((self.title, TEXT_INK), (self.value, NUM_INK),
                       (self.sub, TEXT_INK)):
            x.ensurePolished()
            out.append(ink_height(less(x.font(), 1), ref))
        return out

    def need(self, mode):
        """ارتفاع الخانة في كل هيئة."""
        if mode == "full":
            return sum(w.sizeHint().height() for w in
                       (self.title, self.value, self.sub))
        return sum(self._heights()[:2 if mode == "row" else 3])

    def set_title(self, title):
        self.title.setText(title)

    def set_value(self, value, sub=None):
        self.value.setText(value)
        if sub is not None:
            self.sub.setText(sub)
            self.sub.setToolTip(sub)
            self.sub.setVisible(bool(sub))


class _ClickPanel(_Panel):
    """لوحةٌ تُنقر (5.12.66 — «الخصم»): تفتح قائمة اختيار."""
    clicked = QtCore.pyqtSignal()

    def __init__(self, title, sub=""):
        super().__init__(title, sub)
        self.setProperty("click", "yes")
        self.setAttribute(QtCore.Qt.WA_StyledBackground, True)
        self.setCursor(QtCore.Qt.PointingHandCursor)
        self.setToolTip("انقر لإضافة خصم: نقدي (ريال) أو وزن (جرام)")

    def mousePressEvent(self, e):
        if e.button() == QtCore.Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)


class NewSourceDialog(QtWidgets.QDialog):
    """حسابُ مخزنٍ جديد يخرج منه ذهب الفواتير.

    يُضاف تحت مجموعة الذهب والمخازن فيرث طبيعتها، فلا يُسأل المستخدم
    عن نوعٍ ولا طبيعةٍ ولا كود — الاسم وحده، والباقي من الشجرة.
    """

    def __init__(self, parent, username):
        super().__init__(parent)
        self.username = username
        self.account_id = None
        self.setWindowTitle("حساب مخزن جديد")
        self.setMinimumWidth(420)
        self.name = kit.LineEdit()
        self.name.setPlaceholderText("مثال: مخزن ذهب المعرض")
        note = QtWidgets.QLabel(
            "يُنشأ الحساب تحت «الأصول المتداولة — الذهب والمخازن» "
            "بقياسٍ وزني، فيصلح فوراً حساباً يخرج منه ذهب الفاتورة "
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
            from models import coa
            with db() as conn:
                res = coa.add_sub_account(
                    conn, acc_id(conn, invoices.GOLD_GROUP),
                    self.name.text().strip(), self.username)
            self.account_id = res["id"]
            self.accept()
        except Exception as e:
            err(self, e)


class SalesScreen(QtWidgets.QWidget):
    """المبيعات والمرتجعات — ثلاث طبقات لا واحدة.

    **لماذا أُعيد تصميمها**: كانت الشاشة صفَّ حقولٍ واحداً يخلط رأس
    العملية (الطرف والتاريخ والضريبة) بسطر الإدخال (الطقم وأجره)،
    فيقرأ العين في السطر الواحد شيئين مختلفين. والترتيب المحاسبي
    الصحيح ثلاث طبقات، كلٌّ تُقرأ مرةً واحدة في وقتها:

      ① **العملية والطرف** — يُملأ مرةً في أول الفاتورة: النوع، ثم
         مَن، ثم **من أي حساب** يخرج الذهب (والعيار إن كان كسراً).
      ② **سطر الإدخال** — يتكرّر مع كل طقم، بترتيب الورقة نفسه:
         الموديل ← الباركود ← المقيد ← القائم ← الأجر ← العيار ←
         الذهب ← الفصوص ← الأحجار ← بعد الخصم. وEnter والأسهم تنقل
         بين خاناته فلا تُترك لوحة المفاتيح لالتقاط الفأرة.
      ③ **البنود والخلاصة** — الجدول بأعمدة الفاتورة المطبوعة حرفياً،
         وصفُّ إجماليٍّ في ذيله، ثم لوحات ما بعد الفاتورة.

    **ما لا يتغيّر**: كل وزنٍ يعبر إلى القاعدة بمكافئ عيار 18 مهما
    كان عيار الإدخال (`services.karat_view`)، والقيد كما هو تماماً.
    عيارُ السطر **وحدةُ كتابةٍ وقراءة** لا أكثر — يُحفظ مع السطر
    ليُعاد عرضه كما كُتب.
    """

    # العمود الأول بلا عنوان: فيه زرّا تعديل السطر وحذفه.
    # 4.93: صورة الموديل بعد رقمه، و«الحساب» أُخفي من الجدول (يظهر في
    # تلميح الباركود وفي نافذة تأكيد الترحيل)
    # 5.0: «💎 الماس» بعد الأحجار — للعرض، لا يدخل المقيد ولا الأجرة
    # 5.12.106: «العدد» بعد الباركود و«العيار» بعد الوزن للفاتورة العادية —
    # عمودان لا يظهران في التفصيلية (عيارها قبل المقيد كما كان)
    COLS = ["", "الموديل", "الصورة", "الباركود", "العدد", "العيار",
            "الوزن المقيد", "العيار ", "الوزن القائم", "الذهب", "الفصوص", "الأحجار",
            "الأحجار بعد الخصم", "💎 الماس", "الأجر/جم", "الأجرة (ريال)"]
    # 5.0.5: العناوين الطويلة تُعرض سطرين في رأس الجدول — فلا يُقصّ
    # عنوانٌ في الشاشة الضيقة، ويملأ الجدول العرض بلا سحبٍ أفقي
    HEAD_SHOWN = {"الباركود": "الباركود",
                  "الوزن المقيد": "الوزن\nالمقيد",
                  "الوزن القائم": "الوزن\nالقائم",
                  "الأحجار بعد الخصم": "الأحجار\nبعد الخصم",
                  "الأجرة (ريال)": "الأجرة\n(ريال)"}
    # أوزان العرض (مجموعها 100): عمود الأزرار يكفيه القليل
    COL_W = [5, 7, 7, 8, 5, 5, 7, 5, 6, 6, 6, 6, 7, 6, 6, 8]
    # عمود الصورة ومقاس مصغّرتها — 5.1.2: أصغر (كان 46) فيقصر الصفّ
    # ويتّسع الجدول لصفوفٍ أكثر؛ والنقر على الموديل يكبّر الصورة
    C_PIC, PIC = 2, 32
    C_DIA = 13                    # عمود الماس
    C_PCS, C_REG, C_KARAT2 = 4, 6, 7        # العدد · الوزن · العيار بعده
    # خانتا الأجر — تُكتبان في مكانهما (4.59)
    C_WAGE, C_AMOUNT = 14, 15
    WAGE_COLS = (C_WAGE, C_AMOUNT)

    # ══ 5.12.74: الشاشة نفسها للمشتريات (`ui.purchase_invoices_screen`) ══
    # ما يفرق بينهما هنا وحده: نوع التجارة، ومفتاح المسوّدة والتفضيلات،
    # وأسماء النوعين — والبيانات في القيد (`models.invoices`). و`kind`
    # اتجاه البضاعة: "sale" تخرج · "sale_return" تدخل
    TRADE = "sale"
    DRAFT = DRAFT_KEY
    PREF = "sales"
    KINDS = (("فاتورة بيع", "sale"), ("مرتجع بيع", "sale_return"))
    # 5.12.143: أقسامها في خطة الحساب — نوع العملية والمعلّقات
    PLAN_KEY = "مبيعات/مرتجعات"
    PLAN_KINDS = {"sale": "فاتورة مبيعات", "sale_return": "مرتجع مبيعات"}
    HELD_KINDS = {"sale": "مبيعات", "sale_return": "مرتجع"}
    PARTY = "العميل"
    STRIP_ART = "sale"        # المشهد المرسوم في طرف شريط الخلاصة
    SECTION_TITLE = "المبيعات والمرتجعات والتحويلات الداخلية — فوترة ZATCA"

    def __init__(self, user):
        super().__init__()
        self.user = user
        self.items = []          # [{wo, weight, wage, karat, مكوّنات}]
        self.editing_id = None
        self.customers = []
        self.sources = []
        self._agreed_wage = 0.0      # بعيار العرض · صفر = بلا اتفاق
        self._calc = False           # حارس إعادة الحساب المتبادل
        self._reg_manual = False     # هل كُتب الوزن المقيد يدوياً؟
        self._rate = config.STONE_DISCOUNT_RATE
        self._wo = None              # آخر طقمٍ استُدعي في سطر الإدخال
        self._held_bar = None        # إشعار «مدة بقاء الطقم» في المرتجع
        self._w18 = [0.0] * 6        # ظلُّ الأوزان بمكافئ 18
        # الوزن المقترح من بطاقة الطقم بدقّته المخزَّنة: (معرّف الطقم،
        # الوزن بمكافئ 18). الخانة تعرضه بمنزلتين، فإن قُبل كما هو بيع
        # الطقم بوزنه الحقيقي — لا بوزنٍ مقرَّب يترك في المخزون فُتاتاً
        # (0.004 جم لكل طقم تتراكم مع الأيام)
        self._reg_exact = None
        self._wage18 = 0.0           # وظلُّ الأجر
        self._held_id = None         # المعلّقة المفتوحة للاستكمال

        # قسمان (4.44): «إصدار فاتورة» و«المعلّقات» — فواتير بدأ
        # إعدادها ولم تُثبت: بلا قيدٍ ولا أثر حتى تُستكمل وتُرحَّل
        issue = QtWidgets.QWidget()
        il = QtWidgets.QVBoxLayout(issue)
        # 5.1.2: الرأس والإدخال مدمجان فوق، والجدول يأخذ ما بقي كلّه —
        # «أبغى الجدول يحمل صفوفاً كافية مش جدولاً صغيراً»
        il.setContentsMargins(0, 2, 0, 0)
        il.setSpacing(4)
        il.addWidget(self._build_header())
        il.addWidget(self._build_entry())
        il.addWidget(self._build_items(), 1)
        il.addLayout(self._build_footer())
        # 5.12.100: «نوع الفاتورة: عادية · تفصيلية» يغيّر الشاشة نفسها
        self.inv_layout.changed.connect(self._apply_layout_kind)
        self._apply_layout_kind(render=False)
        # 5.12.145: فنية أو عادية كما كانت — من «⚙ عرض»، وفي الحال
        art_strip.bus().changed.connect(self._apply_look)
        self._apply_look()
        self.tabs = TitledSections(self.SECTION_TITLE)
        self.tabs.addTab(issue, "إصدار فاتورة")
        self.tabs.addTab(self._build_held(), "⏸ المعلّقات")
        plan_tabs.inner(self.tabs, self.PLAN_KEY,
                        [tuple(self.PLAN_KINDS.values()), "المعلّقات"])
        if not plan.section_on(self.PLAN_KEY, "المعلّقات"):
            self.btn_hold.hide()
        self.tabs.currentChanged.connect(
            lambda i: self.load_held() if i == 1 else None)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.tabs, 1)
        self._install_shortcuts()
        self._sync_kind_labels()
        self._update_mode()

    # ══════════════════════════════════════════════════════════════
    #  ① العملية والطرف
    # ══════════════════════════════════════════════════════════════

    def _build_header(self):
        box = QtWidgets.QGroupBox("① العملية والطرف")
        box.setProperty("dense", True)
        self.kind = kit.ComboBox()
        for _lbl, _k in self.KINDS:
            self.kind.addItem(_lbl, _k)
        plan_tabs.limit(self.kind, self.PLAN_KEY, self.PLAN_KINDS)
        self.kind.setMinimumWidth(118)
        self.kind.currentIndexChanged.connect(self.clear_items)
        self.kind.currentIndexChanged.connect(self._clear_held)
        self.kind.currentIndexChanged.connect(self._sync_kind_labels)
        # 5.2.2: البيع أخضر والمرتجع أحمر — في الخانة وفي شريط الشاشة
        self.kind.currentIndexChanged.connect(lambda *_: self._apply_tone())
        self._apply_tone(notify=False)
        self.date = date_edit()
        self.customer = search_combo(
            f"اكتب اسم {self.PARTY} أو الطرف المقابل…")
        self.customer.currentIndexChanged.connect(self.customer_changed)
        self.customer.setMinimumWidth(180)
        btn_new_cust = kit.PushButton("+ جهة")
        btn_new_cust.setToolTip("إضافة جهة جديدة: اختر نوعها (عميل · مورد ·"
                                " جهة أخرى · نوعٌ مسجّل) أو «+ نوع جديد»، ثم"
                                " الاسم — فتنضاف تحت نوعها")
        btn_new_cust.setObjectName("ghost")
        btn_new_cust.clicked.connect(self.new_customer)

        # ══ من أي حساب يخرج الذهب ══
        # آخر اختيارٍ يُحفظ ويعود: من يبيع يومه كله من صندوق الكسر لا
        # يُطالَب باختياره في كل فاتورة، ومن لا يعرف الخيار أصلاً يجد
        # الذهب المشغول كما كان دائماً.
        self.source = kit.ComboBox()
        self.source.setMinimumWidth(150)
        self.source.setToolTip(
            "الحساب الذي يخرج منه ذهب هذه الفاتورة — ويعود إليه في "
            "المرتجع. يُحفظ مع الفاتورة ويُطبع عليها.")
        self.source.currentIndexChanged.connect(self._source_changed)
        self.scrap_karat = kit.ComboBox()
        self.scrap_karat.setMaximumWidth(120)
        for k in config.KARATS:
            self.scrap_karat.addItem(f"عيار {k}", k)
        self.scrap_karat.setToolTip(
            "صندوق الكسر حسابٌ واحد يضمّ الأعيرة الأربعة — وهذا يقول "
            "من أي عيارٍ خُصم الوزن فعلاً.")
        self.scrap_karat.currentIndexChanged.connect(self._save_source_pref)
        self.scrap_lbl = QtWidgets.QLabel("عيار الخصم:")
        btn_new_src = kit.PushButton("+ حساب")
        btn_new_src.setObjectName("ghost")
        btn_new_src.setToolTip("إضافة حساب مخزنٍ جديد يخرج منه الذهب")
        btn_new_src.clicked.connect(self.new_source)

        self.description = kit.LineEdit()
        self.description.setPlaceholderText(
            "البيان (اختياري) — يُحفظ مع العملية ويظهر في كشف الحساب")
        self.vat_check = kit.CheckBox("ضريبة 15%")
        self.vat_check.setToolTip("فاتورة ضريبية بضريبة 15% ورمز QR الضريبي")
        self.vat_check.setChecked(False)
        self.vat_check.stateChanged.connect(self.recalc)
        # ══ رمز QR لصفحة الفاتورة — قرارٌ لكل فاتورة ══
        # إنشاؤه يعني رفع صور موديلاتها إلى التخزين، فلا يُنشأ ما لم
        # يُطلب. وآخر اختيارٍ يبقى فلا يُسأل عنه كل مرة.
        self.qr_check = kit.CheckBox("QR الصفحة")
        self.qr_check.setToolTip(
            "عند تفعيله يُطبع على الفاتورة رمزٌ يفتح صفحتها على الجوال:\n"
            "الفاتورة أولاً ثم موديلاتها بأسمائها وأعدادها.\n\n"
            "يبقى الاختيار مفعّلاً للفواتير التالية حتى تُلغيه — "
            "وما لم يُفعَّل لا يُنشأ رمز ولا تُرفع صورة ولا تُستهلك "
            "مساحة.")
        self.qr_check.setChecked(
            str(load_pref(f"{self.PREF}_qr_enabled", "0")).strip() == "1")
        self.qr_check.stateChanged.connect(self._qr_pref_changed)
        btn_tax_note = kit.PushButton("إشعار مدين ضريبي")
        btn_tax_note.setObjectName("ghost")
        btn_tax_note.clicked.connect(self.open_tax_note)
        self.btn_tax_note = btn_tax_note

        self.internal_note = QtWidgets.QLabel(
            "🏢 تحويل داخلي (إعادة تشغيل): تخرج الأطقم إلى خزينة التصنيع "
            "بالوزن فقط — بلا أجور ولا ضريبة.")
        self.internal_note.setObjectName("warn")
        self.internal_note.setVisible(False)
        # الأجرة المتفق عليها تُستدعى من بطاقة العميل وتظهر أمام عين
        # البائع، ويُنبَّه فوراً إن خالفها — بلا منع.
        self.wage_note = _NoteLabel("")
        self.wage_note.setVisible(False)
        self.wage_note.setObjectName("cardSub")
        self.wage_note.setProperty("live", True)     # تنبيهٌ حيّ لا شرح
        self.wage_note.setWordWrap(True)
        # 5.1.3: في سطر البيان بجانب «إشعار مدين» لا سطراً وحده تحت
        # الرأس — مختصرٌ هنا وكاملٌ في التلميح، فلا يقتطع من الجدول
        self.wage_note.setSizePolicy(QtWidgets.QSizePolicy.Ignored,
                                     QtWidgets.QSizePolicy.Preferred)
        self.wage_note.setMinimumWidth(0)
        # 4.59: للعميل طلبٌ مفتوح من دليل الموديلات؟ يظهر هنا عند اختياره
        # برابطٍ يفتحه — فلا يُباع له وطلبه منسيّ في الدفتر
        self.order_note = QtWidgets.QLabel("")
        self.order_note.setObjectName("cardSub")
        self.order_note.setProperty("live", True)
        self.order_note.setWordWrap(True)
        self.order_note.setTextFormat(QtCore.Qt.RichText)
        self.order_note.linkActivated.connect(self._open_customer_order)
        self.order_note.setVisible(False)

        g = QtWidgets.QGridLayout(box)
        g.setContentsMargins(8, 4, 8, 4)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        g.addWidget(QtWidgets.QLabel("نوع العملية:"), 0, 0)
        g.addWidget(self.kind, 0, 1)
        g.addWidget(QtWidgets.QLabel(f"{self.PARTY}:"), 0, 2)
        g.addWidget(self.customer, 0, 3)
        g.addWidget(btn_new_cust, 0, 4)
        # العنوان يتبع نوع العملية: البيع **يخرج من** حساب، والمرتجع
        # **يدخل إلى** الحساب نفسه — فالكلمة تقول اتجاه الحركة لا
        # اسم الحقل وحده.
        self.source_lbl = QtWidgets.QLabel("من حساب:")
        g.addWidget(self.source_lbl, 0, 5)
        g.addWidget(self.source, 0, 6)
        g.addWidget(self.scrap_lbl, 0, 7)
        g.addWidget(self.scrap_karat, 0, 8)
        g.addWidget(btn_new_src, 0, 9)
        # 5.2.1: عدد الأطقم في صفّ العميل — آخره من اليسار
        self.sets_count = QtWidgets.QLabel("عدد الأطقم: 0")
        self.sets_count.setObjectName("cardSub")
        self.sets_count.setStyleSheet("font-weight:bold;")
        g.addWidget(self.sets_count, 0, 10)
        g.addWidget(QtWidgets.QLabel("التاريخ:"), 1, 0)
        g.addWidget(self.date, 1, 1)
        g.addWidget(QtWidgets.QLabel("البيان:"), 1, 2)
        g.addWidget(self.description, 1, 3, 1, 3)
        opts = QtWidgets.QHBoxLayout()
        opts.addWidget(self.vat_check)
        # 5.12.111: لا خانة «QR الصفحة» في الشاشة — رمز الصور يُظهَر ويُخفى
        # من «⚙ عرض ← 🖼 رمز QR للصور في قالب المبيعات والمرتجع» (مخفيٌّ
        # افتراضاً). تبقى الأداة مخفيّةً بأبيها لمسوّدات الفواتير القديمة
        self.qr_check.setParent(self)
        self.qr_check.hide()
        opts.addWidget(btn_tax_note)
        opts.addSpacing(6)
        opts.addWidget(self.wage_note, 1)
        g.addLayout(opts, 1, 6, 1, 4)
        g.addWidget(self.internal_note, 2, 0, 1, 11)
        g.addWidget(self.order_note, 4, 0, 1, 11)
        g.setColumnStretch(3, 3)
        g.setColumnStretch(6, 3)
        # ══ Enter يمضي إلى الأمام في الشاشة كلها ══
        # كان التنقّل بـEnter في سطر الإدخال وحده، فمن اختار العميل
        # أو الحساب في الرأس وقف — ويده على لوحة المفاتيح — ينتظر
        # الفأرة لينزل. الآن رأسُ الشاشة سلسلةٌ أولى تُسلّم لسطر
        # الإدخال، فالفاتورة كلها بضغطات Enter متتابعة.
        self._head_chain = [self.kind, self.customer, self.source,
                            self.scrap_karat, self.date, self.description]
        enter_chain(self, self._head_chain,
                    on_last=lambda: self.barcode)
        return box

    # ══════════════════════════════════════════════════════════════
    #  ② سطر الإدخال
    # ══════════════════════════════════════════════════════════════

    def _build_entry(self):
        # العنوان قصير — وشرح المفاتيح تلميحٌ عند الوقوف عليه لا سطرٌ
        # يزاحم الجدول
        box = self.entry_box = ArtGroup("② إدخال الطقم")
        box.setProperty("dense", True)
        box.setToolTip("Enter ينتقل للخانة التالية · الأسهم ← → تتنقّل · "
                       "وعند خانة الأجر يقف: Enter مرةً ثانية يضيف السطر")
        # رقم الموديل أولاً: يُملأ تلقائياً من دليل الموديلات عند
        # إدخال باركود مسجّل، ويُكتب يدوياً للأطقم الجديدة فيُسجَّل
        # في الدليل ويبقى مرتبطاً بالطقم.
        self.model_no = kit.ComboBox()
        self.model_no.setEditable(True)
        self.model_no.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        self.model_no.lineEdit().setPlaceholderText("رقم الموديل")
        self.barcode = kit.LineEdit()
        self.barcode.setPlaceholderText(
            f"امسح الباركود أو اكتب الرقم ({BULK_LABEL} = رصيد تجميعي)")
        # 5.12.52: حسابا «عميل» و«محلات» يبيعان بالوزن بلا باركود
        from services import plan as _plan
        if _plan.free_sets():
            self.barcode.setPlaceholderText(
                "الباركود — كلامٌ أو رقم (اختياري: فارغاً يُسجَّل بالوزن)")
        # البحث عند مغادرة الخانة لا عند Enter وحده: الماسح الضوئي
        # يُنهي بـEnter فينتقل التركيز فيقع البحث، ومن ينقر بالفأرة
        # على الخانة التالية يجد البيانات جاهزةً كذلك.
        self.barcode.editingFinished.connect(self._wo_lookup)
        # 5.12.106: «العدد» في الفاتورة العادية — عدد قطع السطر، يُحفظ معه
        # ويُطبع، ولا يدخل الوزن ولا الأجر
        self.line_pieces = kit.SpinBox()
        self.line_pieces.setRange(1, 9999)
        self.line_pieces.setButtonSymbols(
            QtWidgets.QAbstractSpinBox.NoButtons)
        self.line_pieces.setAlignment(QtCore.Qt.AlignCenter)
        self.line_pieces.setToolTip(
            "عدد القطع في هذا السطر — يظهر في الفاتورة، ولا يغيّر الوزن ولا"
            " الأجر")
        self.line_reg = wspin()
        self.line_reg.setToolTip(
            "الوزن المقيد — صاحب الأثر المالي والمخزني. يظهر تلقائياً "
            "للأطقم المسجّلة، ويُكتب يدوياً للجديد وللرقم التجميعي.")
        self.line_standing = wspin()
        self.line_standing.setToolTip(
            "الذهب القائم = الذهب + الفصوص + الأحجار قبل الخصم — "
            "للمعرفة والإحصاء، بلا أثرٍ محاسبي.")
        # 4.95: الأجر يقبل الصفر المكتوب صراحةً (يظهر «0.00» ويُعتمد)،
        # ويُقترح له أجر الطقم المسجّل في آخر فاتورة (`invoices.last_wage`)
        self.line_wage = zspin()
        self._wage_manual = False     # كتب المستخدم الأجر بيده لهذا السطر
        self.line_wage.lineEdit().textEdited.connect(
            lambda *_: setattr(self, "_wage_manual", True))
        self.line_karat = kit.ComboBox()
        for k in config.KARATS:
            self.line_karat.addItem(f"عيار {k}", k)
        self.line_karat.setToolTip(
            "عيار أوزان هذا السطر. القيد يُخزَّن بمكافئ 18 دائماً، "
            "وتبديل العيار هنا يعيد كتابة الأوزان بعياره — فالذهب "
            "الفعلي واحدٌ لا يتغيّر.")
        self.line_karat.currentIndexChanged.connect(self._karat_changed)
        self._karat_now = kv.active()
        i = self.line_karat.findData(self._karat_now)
        if i >= 0:
            self.line_karat.setCurrentIndex(i)
        self.line_gold = wspin()
        self.line_small = wspin()
        self.line_big = wspin()
        self.line_after = wspin()
        # 5.0: الماس للعرض — يُملأ من بطاقة الطقم ولا يدخل المقيد
        self.line_diamond = wspin()
        self.line_diamond.setToolTip(
            "وزن الماس — للعرض والمعرفة فقط: لا يدخل الوزن المقيد ولا"
            " الأجرة ولا القيد. يُملأ من بطاقة الطقم ويظهر في الفاتورة"
            " وفي كشف الحساب (خيار «💎 الماس»).")
        # 4.99: خانات الوزن بمنزلتين كسائر النظام (كانت ثلاثاً). وتبديل
        # العيار ذهاباً وإياباً يرجع من الظلّ `_w18` لا من الخانة، والوزن
        # المقترح من الطقم يُحفظ بدقّته المخزَّنة في `_reg_exact`
        # ══ الأجر يُحفظ بمكافئ 18 في الظلّ ══
        # خانة الأجر بمنزلتين (ريالٌ وهللتان)، وتبديل العيار يضرب
        # ويقسم: 22 بعيار 18 تصير 25.67 بعيار 21، والعودة تُرجع
        # 21.99 — فتخرج فاتورة المئة جرام ناقصةً ريالاً من لا شيء.
        # فالمرجع قيمةٌ ظلّيةٌ بمكافئ 18 لا تُقرَّب، والخانة عرضٌ لها.
        self._wage18 = 0.0
        self.line_wage.valueChanged.connect(self._wage_typed)
        for w in (self.line_gold, self.line_small, self.line_big):
            w.valueChanged.connect(self._parts_changed)
        self.line_after.valueChanged.connect(self._after_changed)
        self.line_reg.valueChanged.connect(self._reg_changed)
        self.btn_add_line = kit.PushButton("+ إضافة سطر")
        self.btn_add_line.clicked.connect(self.add_item)
        # ══ سطر «أجر فقط» ══ أجرٌ على العميل بلا طقم ولا ذهب (تلميع،
        # تعديل مقاس، أجرةٌ فاتت): يدخل أجوره وحدها ولا يمسّ المخزون.
        # ويُضاف كذلك بكتابة المبلغ في خانة الأجر والباركود فارغ.
        self.btn_wage_only = kit.PushButton("+ أجر فقط")
        self.btn_wage_only.setObjectName("ghost")
        # مدمجٌ: يقف في صفّ العناوين فوق «+ إضافة سطر» فلا يرفعه
        self.btn_wage_only.setProperty("dense", True)
        self.btn_wage_only.setToolTip(
            f"سطر أجرٍ بلا طقم ولا ذهب — يُضاف إلى أجور {self.PARTY} وحدها.\n"
            "أو: اكتب المبلغ في خانة الأجر والباركود فارغ ثم Enter"
            " مرتين.")
        self.btn_wage_only.clicked.connect(self.add_wage_only)

        def _sub(t):
            lbl = QtWidgets.QLabel(t)
            lbl.setObjectName("cardSub")
            lbl.setAlignment(QtCore.Qt.AlignCenter)
            # 5.0.5: العنوان الطويل («الأحجار بعد الخصم») ينكسر سطرين
            # بدل أن يفرض عرضه على الخانة كلها
            lbl.setWordWrap(True)
            return lbl

        # الترتيب كما طلبه صاحب النظام: الموديل والرقم ثم المكوّنات،
        # وفي الآخر المقيد والقائم والعيار والأجر — ما يُراجَع قبل
        # الإضافة مباشرةً، والأجرُ آخرها: Enter يقف عنده، والثانية تضيف.
        fields = [
            ("رقم الموديل", self.model_no, 2),
            ("الباركود", self.barcode, 3),
            ("العدد", self.line_pieces, 1),
            ("الذهب", self.line_gold, 2),
            ("الفصوص", self.line_small, 2),
            ("الأحجار", self.line_big, 2),
            ("الأحجار بعد الخصم", self.line_after, 2),
            ("💎 الماس", self.line_diamond, 2),
            ("الوزن المقيد", self.line_reg, 2),
            ("الوزن القائم", self.line_standing, 2),
            ("العيار", self.line_karat, 2),
            ("الأجر/جم", self.line_wage, 2),
        ]
        # 4.93: صورة الموديل بجانب رقمه — كشاشة الوارد من التصنيع
        self.model_pic = ModelPic(size=(52, 36))
        self.model_pic.clicked.connect(self._open_model_pic)
        self._pic_timer = QtCore.QTimer(self)
        self._pic_timer.setSingleShot(True)
        self._pic_timer.setInterval(250)
        self._pic_timer.timeout.connect(self._update_model_pic)
        self.model_no.currentTextChanged.connect(
            lambda *_: self._pic_timer.start())
        model_box = QtWidgets.QWidget()
        mb = QtWidgets.QHBoxLayout(model_box)
        mb.setContentsMargins(0, 0, 0, 0)
        mb.setSpacing(3)
        mb.addWidget(self.model_no, 1)
        mb.addWidget(self.model_pic)
        g = QtWidgets.QGridLayout(box)
        g.setContentsMargins(8, 2, 8, 4)
        g.setHorizontalSpacing(5)
        g.setVerticalSpacing(2)
        # 5.0.5: الشاشة كاملةً بلا سحبٍ أفقي — كانت كل خانةٍ لا تقلّ عن
        # 86 بكسلاً فزاد السطر عن عرض الشاشات الشائعة (1366، و1920 بتكبير
        # 150%) فظهر شريط السحب. الآن أدنى عرضٍ يكفي رقمه، والفائض من
        # عرض الشاشة يتوزّع على الخانات بنسبها.
        _min = {self.model_no: 70, self.barcode: 100,
                self.line_karat: 88}
        self._entry_grid = g
        self._entry_cols = []          # (الخانة، ما يُضاف للشبكة، تمدّد، عنوان)
        for c, (label, widget, stretch) in enumerate(fields):
            widget.setMinimumWidth(_min.get(widget, 58))
            cap = _sub(label)
            box_w = model_box if widget is self.model_no else widget
            st = stretch + (2 if widget is self.model_no else 0)
            g.addWidget(cap, 0, c)
            g.addWidget(box_w, 1, c)
            g.setColumnStretch(c, st)
            self._entry_cols.append((widget, box_w, st, cap))
            if widget is self.line_reg:
                self._reg_cap = cap        # «الوزن» في العادية (5.12.106)
        # 5.12.100: عمودٌ فارغٌ بعد الزرّين يأخذ عرض الخانات المخفيّة في
        # «عادية» — فلا تتمدّد الخانات الباقية على عرض الشاشة
        self._spacer_col = len(fields) + 1
        g.setColumnStretch(self._spacer_col, 0)
        # 5.0.5: «+ أجر فقط» فوق «+ إضافة سطر» في عمودٍ واحد — صفّ
        # العناوين فوق الزرّين كان فارغاً، والعمود الثاني كان يزيد السطر
        # عرضاً حتى يُسحب أفقياً
        g.addWidget(self.btn_wage_only, 0, len(fields))
        g.addWidget(self.btn_add_line, 1, len(fields))
        # Enter على زرّ الإضافة يضغطه (الزر خارج سلسلة الخانات، ومن
        # وصل إليه بـTab كان يحتاج المسطرة لا Enter)
        for _b in (self.btn_add_line, self.btn_wage_only):
            _b.setAutoDefault(True)

        # ترتيب التنقّل هو ترتيب الخانات نفسه، وEnter على آخر خانة
        # يضيف السطر. والباركود **إلزامي**: Enter لا يتجاوزه وهو
        # فارغ. وبعد الإضافة يعود المؤشر إليه لا إلى الموديل — فالموديل
        # يُملأ من بطاقة الطقم، والرقم هو ما يُكتب في كل سطر.
        self._chain = [w for _, w, _ in fields]
        enter_chain(self, self._chain, on_last=self._add_from_enter,
                    require={self.barcode:
                             lambda: bool(self.barcode.text().strip())})
        # 4.60: «وقفةٌ» عند الأجر — تُلغى بأي كتابةٍ فيه أو بمغادرته
        self._wage_armed = False
        self._enter_up = True
        # 4.61: والإضافة بضغطةٍ جديدة بعد رفع الإصبع عن Enter لا بتكراره
        self._held_guard = _HeldEnterGuard(self)
        self.line_wage.installEventFilter(self._held_guard)
        try:
            self.line_wage.lineEdit().installEventFilter(self._held_guard)
        except Exception:
            pass
        self._add_text = self.btn_add_line.text()
        try:
            self.line_wage.lineEdit().textEdited.connect(
                lambda *_: self._arm_wage(False))
        except Exception:
            pass
        QtWidgets.QApplication.instance().focusChanged.connect(
            self._entry_focus_moved)
        return box

    def _add_from_enter(self):
        """Enter على خانة الأجر (آخر السطر): **الأولى تقف، والثانية تضيف**.

        طلب صاحب النظام (4.60): Enter من الباركود يمشي على الخانات حتى
        الأجر ثم **يقف عنده** — فيُراجَع الأجر أو يُكتب — ولا يُضاف السطر
        إلا بضغطةٍ ثانية. كانت ضغطةٌ واحدة تضيفه قبل أن تقع العين على
        الأجر. والأولى تعتمد ما كُتب («12+3» تصير 15) فيُرى قبل الإضافة،
        وأي كتابةٍ في الخانة بعدها تعيدها «أولى» من جديد.

        وبعد الإضافة يعود المؤشر للباركود. وإن رُفض السطر يبقى حيث
        هو ليُصحَّح — لا يقفز إلى أول السطر فيضيع موضع الخطأ.
        """
        if not self._wage_armed:
            try:
                self.line_wage.interpretText()
            except Exception:
                pass
            self.line_wage.selectAll()
            self._arm_wage(True)
            return False             # يبقى المؤشر في خانة الأجر
        self._arm_wage(False)
        return self.barcode if self.add_item() else False

    def _arm_wage(self, on):
        """الوقفة عند الأجر: الزرّ يقول إن Enter التالية تضيف السطر."""
        on = bool(on)
        if on == self._wage_armed and not on:
            return
        self._wage_armed = on
        if on:
            # الوقفة تبدأ والإصبع على Enter — لا إضافة قبل رفعه
            self._enter_up = False
        self.btn_add_line.setText("↵ " + self._add_text.lstrip("+ ").strip()
                                  if on else self._add_text)
        if on:
            w = self.line_wage
            QtWidgets.QToolTip.showText(
                w.mapToGlobal(QtCore.QPoint(0, w.height())),
                "↵ ارفع إصبعك ثم Enter مرةً ثانية يضيف السطر", w)
        else:
            QtWidgets.QToolTip.hideText()

    def _entry_focus_moved(self, _old, new):
        if not getattr(self, "_wage_armed", False):
            return
        try:
            inner = self.line_wage.lineEdit()
            if new is not self.line_wage and new is not inner:
                self._arm_wage(False)
        except RuntimeError:          # الشاشة أُغلقت وحُرِّر كائنها
            pass

    # ══════════════════════════════════════════════════════════════
    #  ③ البنود والخلاصة
    # ══════════════════════════════════════════════════════════════

    def _build_items(self):
        box = QtWidgets.QGroupBox("③ بنود الفاتورة")
        box.setProperty("dense", True)
        self.items_table = make_table()
        self.items_table.setProperty(
            "emptyText", "لا بنود بعد — أدخل الطقم في «إدخال الطقم» ثم "
            "«+ إضافة سطر»")
        self.items_table.cellClicked.connect(guard_click(self._model_clicked, 0.3))
        self.items_table.setToolTip(
            "انقر خانة الموديل لعرض صورته المحفوظة في دليل الموديلات\n"
            "وانقر خانة الأجر لتعديله في مكانه — Enter يحفظ وينزل للسطر"
            " التالي")
        # 4.59: الأجر يُكتب في خانته — نقرةً أو بالكتابة مباشرةً والخانة
        # محدّدة. وما سواها من الخانات لا يُكتب (`_mark_wage_cells`).
        self._wage_delegate = _WageDelegate(self)
        for c in self.WAGE_COLS:
            self.items_table.setItemDelegateForColumn(c, self._wage_delegate)
        self.items_table.setEditTriggers(
            QtWidgets.QAbstractItemView.AnyKeyPressed)
        # الزر الأيمن على سطر: أجرُه على كل الأسطر، أو المتفق عليه
        self.items_table._tt_extra = self._wage_menu
        # التعديل والحذف في **عمود السطر الأول** لا تحت الجدول:
        # زرٌّ في صفّه لا يُخطئ صاحبه، ولا يحتاج تحديداً سابقاً.
        hint = QtWidgets.QLabel(
            "✎ يفتح السطر كاملاً للتصحيح   ·   ✕ يحذفه من الفاتورة "
            "  ·   خانة الأجر تُعدَّل بالنقر عليها، وEnter ينزل للتي تحتها")
        hint.setObjectName("cardSub")
        hint.setWordWrap(True)

        self.p_weight = _Panel("إجمالي الوزن المقيد")
        self.p_wages = _Panel("إجمالي الأجور")
        # 5.12.66: «الخصم» — انقر: خصم نقدي أو وزن، ويُطبع تحت إجمالي الأجور
        self.p_disc = _ClickPanel("الخصم", "انقر: نقدي أو وزن")
        self.p_disc.clicked.connect(self._discount_menu)
        self._disc = {}                       # {"cash": ريال} أو {"gold": مكافئ 18}
        self.p_gold_bal = _Panel(f"رصيد ذهب {self.PARTY} بعد الفاتورة")
        self.p_cash_bal = _Panel(f"رصيد أجور {self.PARTY} بعد الفاتورة")

        self.live_note = QtWidgets.QLabel("")
        self.live_note.setObjectName("ok")
        self.live_note.setWordWrap(True)
        self.live_note.setVisible(False)
        self.edit_banner = QtWidgets.QLabel(
            "✎ وضع التعديل: تُعدَّل الفاتورة في مكانها برقمها نفسه، "
            "ويُرحَّل الفرق وحده على قيدها القائم.")
        self.edit_banner.setObjectName("warn")
        self.edit_banner.setWordWrap(True)
        self.edit_banner.setVisible(False)

        v = QtWidgets.QVBoxLayout(box)
        v.setContentsMargins(8, 4, 8, 4)
        v.setSpacing(5)
        v.addWidget(self.items_table, 1)
        v.addWidget(hint)
        # 5.12.145: الخلاصة شريطٌ فني واحد — لوحةٌ صافية
        # وطقمٌ مرسوم في طرفه (يختفي إن ضاق العرض، فالأرقام أولاً)
        self.strip = ArtStrip(self.page_tone()[0], self.STRIP_ART)
        for i, p in enumerate((self.p_weight, self.p_wages, self.p_disc,
                               self.p_gold_bal, self.p_cash_bal)):
            if i:
                self.strip.lay.addWidget(GoldLine())
            self.strip.lay.addWidget(p, 1)
        self.strip.beside(self.items_table)
        v.addWidget(self.strip)
        v.addWidget(self.live_note)
        v.addWidget(self.edit_banner)
        return box

    def _build_footer(self):
        self.btn_save = kit.PushButton("ترحيل الفاتورة")
        self.btn_save.clicked.connect(self.save)
        self.btn_cancel_edit = kit.PushButton("إلغاء التعديل")
        self.btn_cancel_edit.setObjectName("ghost")
        self.btn_cancel_edit.clicked.connect(self.cancel_edit)
        self.btn_cancel_edit.setVisible(False)
        # تعليق: تُحفظ الفاتورة في «المعلّقات» بلا قيد ولا أثر
        self.btn_hold = kit.PushButton("⏸ تعليق الفاتورة")
        self.btn_hold.setObjectName("ghost")
        self.btn_hold.setToolTip(
            "تُحفظ الفاتورة في «المعلّقات» بلا ترحيل ولا أثر على المخزون أو"
            " الحسابات — تُفتح لاحقاً لاستكمالها وإثباتها")
        self.btn_hold.clicked.connect(self.hold_invoice)
        keys = QtWidgets.QLabel(
            f"⌨ F3 الباركود  ·  F4 {self.PARTY}  ·  Enter ينتقل ويضيف  ·  "
            "F2 ترحيل الفاتورة  ·  Delete حذف السطر المحدد  ·  "
            "Esc إلغاء التعديل   |   سجل الفواتير وحذفها: شاشة "
            "«سجل العمليات».")
        keys.setObjectName("cardSub")
        keys.setWordWrap(True)
        v = QtWidgets.QVBoxLayout()
        v.setSpacing(2)
        # 5.12.96: «نوع الفاتورة» — القالب الذي تُعاين وتُطبع به فواتير هذه
        # الشاشة، وآخر اختيارٍ محفوظٌ لها (المبيعات غير المشتريات)
        # 5.12.113: يُختار من «⚙ عرض» لكل الشاشات — فلا يظهر هنا
        self.inv_layout = InvoiceLayoutBox(self.TRADE,
                                           self.user.get("username"), self)
        self.inv_layout.hide()
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.btn_save, 1)
        row.addWidget(self.btn_hold)
        row.addWidget(self.btn_cancel_edit)
        v.addLayout(row)
        v.addWidget(keys)
        return v

    # ══════════════════════════════════════════════════════════════
    #  ⏸ المعلّقات — فواتير لم تُثبت بعد (بلا قيد ولا أثر)
    # ══════════════════════════════════════════════════════════════

    def _build_held(self):
        w = QtWidgets.QWidget()
        self.held_tbl = make_table()
        self.held_tbl.doubleClicked.connect(guard_click(lambda *_: self.open_held()))
        self.held_rows = []
        b_open = kit.PushButton("↩ فتح لاستكمالها وإثباتها")
        b_open.setObjectName("homeBtn")
        b_open.clicked.connect(self.open_held)
        b_drop = kit.PushButton("🗑 إلغاء المعلّقة")
        b_drop.setObjectName("ghost")
        b_drop.clicked.connect(self.drop_held)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(b_open)
        row.addWidget(b_drop)
        row.addStretch(1)
        self.held_note = QtWidgets.QLabel("")
        self.held_note.setObjectName("cardSub")
        self.held_note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(w)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.addLayout(row)
        lay.addWidget(self.held_tbl, 1)
        lay.addWidget(self.held_note)
        return w

    def load_held(self):
        try:
            with db(readonly=True) as conn:
                self.held_rows = pending.list_held(conn, trade=self.TRADE)
            u = kv.unit()
            kinds = self.HELD_KINDS
            fill(self.held_tbl,
                 ["رقم", "النوع", "الطرف", "التاريخ", "عدد\nالأطقم",
                  f"الوزن\n({u})", "الأجور\n(ريال)", "تنبيه",
                  "ملاحظة", "علّقها", "آخر تحديث"],
                 [(r["id"], kinds.get(r["kind"], r["kind"]), r["customer"],
                   r["date"], r["count"], f"{_nf.f2(kv.g(r['weight']))}",
                   f"{_nf.f2(r['wages'])}",
                   (f"⚠ {r['unavailable']} طقم لم يعد بالمخزن"
                    if r["unavailable"] else "—"),
                   r["note"] or "—", r["created_by"],
                   (r["created_at"] or "")[:16])
                  for r in self.held_rows])
            n = len(self.held_rows)
            self.tabs.setTabText(1, f"⏸ المعلّقات ({n})" if n
                                 else "⏸ المعلّقات")
            self.held_note.setText(
                "الفاتورة المعلّقة لا قيد لها ولا أثر على المخزون أو الذمم —"
                " لا تُثبت إلا بالترحيل. «فتح لاستكمالها» يعيدها إلى «إصدار"
                " فاتورة»: أكملها ثم رحّلها فتُثبت وتخرج من هنا. والتعليق لا"
                " يحجز الطقم: إن بِيع في فاتورةٍ أخرى ظهر هنا تنبيه."
                if n else "لا فواتير معلّقة.")
        except Exception as e:
            err(self, e)

    def _held_selected(self):
        i = self.held_tbl.currentRow()
        if not (0 <= i < len(self.held_rows)):
            raise ValueError("اختر فاتورةً معلّقة من الجدول أولاً")
        return self.held_rows[i]

    def hold_invoice(self):
        """يعلّق الفاتورة الجارية: تُحفظ بلا ترحيل وتُمسح الشاشة."""
        self._wage_delegate.flush()
        try:
            if self.editing_id is not None:
                raise ValueError("فاتورةٌ مُرحَّلة مفتوحة للتعديل لا تُعلَّق —"
                                 " احفظ تعديلها أو ألغِه")
            state = self.draft_state()
            if not state:
                raise ValueError("لا بنود في الفاتورة — أضف طقماً قبل"
                                 " تعليقها")
            note, ok = QtWidgets.QInputDialog.getText(
                self, "تعليق الفاتورة",
                "ملاحظة تُذكّرك بها (اختياري):",
                text=self.description.text().strip())
            if not ok:
                return
            with db() as conn:
                hid = pending.hold_invoice(conn, state,
                                           self.user["username"],
                                           note.strip(), self._held_id)
            self._held_id = None
            self.description.clear()
            self._clear_items_now()
            self._clear_entry()
            self.live_note.setVisible(False)
            drafts.clear(self.DRAFT, self.user.get("username"))
            self.load_held()
            info(self, f"عُلّقت الفاتورة برقم {hid} في «المعلّقات» — بلا قيد"
                       " ولا أثر على المخزون أو الحسابات.")
        except Exception as e:
            err(self, e)

    def open_held(self):
        """يعيد المعلّقة إلى «إصدار فاتورة» لاستكمالها وترحيلها."""
        try:
            r = self._held_selected()
            plan.need_section(self.PLAN_KEY, self.PLAN_KINDS[r["kind"]])
            if self.items and self._held_id != r["id"] and not ask(
                    self, "في «إصدار فاتورة» بنودٌ لم تُرحَّل — ستُستبدل"
                          " بالفاتورة المعلّقة. متابعة؟"):
                return
            if self.editing_id is not None:
                self.cancel_edit()
            with db(readonly=True) as conn:
                state = pending.get_held(conn, r["id"])
            self._clear_items_now()
            if not self.apply_draft(state):
                raise ValueError("أطقم هذه الفاتورة لم تعد موجودة —"
                                 " ألغِ المعلّقة")
            self._held_id = r["id"]
            self.tabs.setCurrentIndex(0)
            self.live_note.setText(
                f"⏸ فاتورة معلّقة رقم {r['id']} — أكملها ثم رحّلها لإثباتها"
                " (أو علّقها ثانيةً)."
                + (f"  ⚠ {r['unavailable']} طقم فيها لم يعد بالمخزن"
                   " — احذفه قبل الترحيل." if r["unavailable"] else ""))
            self.live_note.setVisible(True)
        except Exception as e:
            err(self, e)

    def drop_held(self):
        try:
            r = self._held_selected()
            if not ask(self, f"إلغاء الفاتورة المعلّقة رقم {r['id']}"
                             f" ({r['customer']} · {r['count']} طقم)؟"
                             "\nلا قيد لها فلا يتأثر شيء في الحسابات."):
                return
            with db() as conn:
                gone = [i.get("wo_id") for i in (pending.get_held(
                    conn, r["id"]).get("items") or [])]
                pending.drop_held(conn, r["id"], self.user["username"],
                                  "أُلغيت")
            self._forget_cards(gone)
            if self._held_id == r["id"]:
                self._held_id = None
            self.load_held()
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  حساب المصدر
    # ══════════════════════════════════════════════════════════════

    def _reload_sources(self, conn):
        """يملأ قائمة الحسابات ويعيد آخر اختيارٍ محفوظ.

        **في التعديل يبقى حساب الفاتورة نفسها**: كان تحديث الشاشة أثناء
        تعديل فاتورة يعيد «آخر اختيار» المحفوظ مكان حسابها — فتنتقل
        أطقمها عند الحفظ إلى حسابٍ لم يختره أحد.
        """
        want = str(load_pref(f"{self.PREF}_source_account", "")).strip()
        if self.editing_id is not None or getattr(self, "_loading_doc",
                                                  False):
            cur = self._source_code()
            if cur:
                want = cur
        self.sources = invoices.source_accounts(conn)
        self.source.blockSignals(True)
        self.source.clear()
        for r in self.sources:
            self.source.addItem(f"{r['name']} ({r['code']})", r["id"])
        idx = -1
        if want:
            for i, r in enumerate(self.sources):
                if r["code"] == want:
                    idx = i
                    break
        if idx < 0:
            for i, r in enumerate(self.sources):
                if r["code"] == invoices.DEFAULT_SOURCE:
                    idx = i
                    break
        if idx >= 0:
            self.source.setCurrentIndex(idx)
        self.source.blockSignals(False)
        # عيار الكسر: آخر ما اختاره المستخدم، وإلا عيار المصنع المختار
        # في أعلى النافذة — فتبديل العيار إلى 21 يجعل الصندوق بمكافئ 21
        k = str(load_pref(f"{self.PREF}_scrap_karat", "")
                or kv.active()).strip()
        if k.isdigit():
            i = self.scrap_karat.findData(int(k))
            if i >= 0:
                self.scrap_karat.blockSignals(True)
                self.scrap_karat.setCurrentIndex(i)
                self.scrap_karat.blockSignals(False)
        self._sync_scrap_box()

    def _source_code(self):
        i = self.source.currentIndex()
        return self.sources[i]["code"] if 0 <= i < len(self.sources) else ""

    def _is_scrap_source(self):
        from models.inventory import SCRAP_ACCOUNT
        return self._source_code() == SCRAP_ACCOUNT

    def _sync_scrap_box(self):
        """خانة العيار لا تظهر إلا لصندوق الكسر — فلا تُسأل عمّا لا يعني."""
        on = self._is_scrap_source()
        self.scrap_lbl.setVisible(on)
        self.scrap_karat.setVisible(on)

    def _is_return(self):
        return self.kind.currentData() == "sale_return"

    # ══ لون العملية (5.2.2) ══
    def page_tone(self):
        """(اللون، الاسم) لشريط الشاشة: «فاتورة بيع» أخضر · «مرتجع بيع» أحمر."""
        from ui.widgets import op_tone
        if self._is_return():
            return op_tone.OUT, "مرتجع بيع"
        return op_tone.IN, "فاتورة بيع"

    def _apply_look(self):
        plain = not art_strip.art_on()
        self.entry_box.set_plain(plain)
        self.strip.set_plain(plain)

    def _apply_tone(self, notify=True):
        from ui.widgets import op_tone
        tone = self.page_tone()[0]
        op_tone.style_combo(self.kind, tone)
        if getattr(self, "strip", None) is not None:
            self.strip.set_tone(tone)
        if notify:
            op_tone.notify_window(self)

    def _sync_kind_labels(self, *_):
        """«من حساب» في البيع و«إلى حساب» في المرتجع — الحساب واحد.

        المرتجع يُدخل البضاعة إلى المخزن نفسه الذي خرجت منه، فتسميته
        «من حساب» تقلب المعنى في ذهن من يقرأ الشاشة.
        """
        ret = self._is_return()
        self.source_lbl.setText("إلى حساب:" if ret else "من حساب:")
        self.source.setToolTip(
            ("الطقم المرتبط بحسابٍ (من دفعة توريده) يعود إلى حسابه هو.\n"
             "وهذا الحساب لما لا حساب له: الطقم الجديد غير المسجّل "
             "(فيصير حسابه) والرقم التجميعي.") if ret else
            ("الطقم المرتبط بحسابٍ (من دفعة توريده) يخرج من حسابه هو — "
             "عمود «الحساب» في البنود.\nوهذا الحساب لما لا حساب له: "
             "الرقم التجميعي وما لم يُعرف حسابه."))
        self.scrap_lbl.setText("عيار الإضافة:" if ret else "عيار الخصم:")

    def _source_changed(self, *_):
        self._sync_scrap_box()
        # اختيار حساب فاتورةٍ تُعدَّل لا يصير «آخر اختيار» للفواتير الجديدة
        if self.editing_id is None and not getattr(self, "_loading_doc",
                                                   False):
            self._save_source_pref()
        if getattr(self, "items", None):
            self.render_items()      # أسطر بلا بيتٍ تتبع الحساب المختار

    def _line_acc_id(self, it):
        """الحساب الذي يخرج منه السطر أو يعود إليه: المحفوظ مع سطر
        فاتورةٍ تُعدَّل، وإلا بيت الطقم، وإلا حساب العملية المختار."""
        if it.get("wage_only"):
            return None
        if it.get("acc"):
            return int(it["acc"])
        h = stock_home.home_of(it["wo"])
        return h or self.source.currentData()

    def _line_acc_name(self, it):
        a = self._line_acc_id(it)
        for r in self.sources:
            if r["id"] == a:
                return r["name"]
        if a:
            try:
                with db(readonly=True) as conn:
                    r = conn.execute("SELECT name FROM accounts WHERE id=?",
                                     (a,)).fetchone()
                return r["name"] if r else "—"
            except Exception:
                return "—"
        return "—"

    def _save_source_pref(self, *_):
        code = self._source_code()
        if code:
            save_pref(f"{self.PREF}_source_account", code,
                      self.user.get("username"))
        save_pref(f"{self.PREF}_scrap_karat",
                  str(self.scrap_karat.currentData() or ""),
                  self.user.get("username"))

    def new_source(self):
        dlg = NewSourceDialog(self, self.user["username"])
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            with db(readonly=True) as conn:
                self._reload_sources(conn)
            i = self.source.findData(dlg.account_id)
            if i >= 0:
                self.source.setCurrentIndex(i)

    def _qr_printed(self):
        """5.12.111: رمز QR لصور الموديلات على الفاتورة؟ — من «⚙ عرض» وحده
        (مخفيٌّ افتراضاً)؛ ومعه تُجهَّز صفحة الفاتورة عقب الترحيل."""
        try:
            from services import invoice_share
            with db(readonly=True) as conn:
                return invoice_share.print_qr(conn)
        except Exception:                            # noqa: BLE001
            return False

    def _qr_pref_changed(self):
        """يحفظ آخر اختيار لرمز QR فيبقى بعد الخروج من الشاشة والنظام."""
        save_pref(f"{self.PREF}_qr_enabled",
                  "1" if self.qr_check.isChecked() else "0",
                  self.user.get("username"))

    # ══════════════════════════════════════════════════════════════
    #  مسوّدة الفاتورة غير المرحَّلة
    # --------------------------------------------------------------
    #  الشاشة تُغلق عند الانتقال لغيرها، فما لم يُرحَّل يُحفظ ويُستعاد.
    #  شرح الفكرة كاملاً في `services/drafts.py`.
    # ══════════════════════════════════════════════════════════════

    def draft_state(self):
        """وصفُ ما في الشاشة الآن — أو None إن لم يكن فيها شيء.

        تُحفظ **أرقام** الأطقم لا صفوفها: الصف صورةٌ من لحظةٍ مضت، وقد
        تتغيّر حالة الطقم قبل العودة. القراءة من جديد عند الاستعادة
        تضمن أن ما يُرحَّل يطابق الواقع.
        """
        if self.editing_id is not None:
            return None          # وضع التعديل لا يُحفظ مسوّدةً
        if not self.items:
            return None
        return {
            "kind": self.kind.currentData(),
            "trade": self.TRADE,
            "customer_id": self.customer.currentData(),
            "date": dstr(self.date),
            "description": self.description.text().strip(),
            "vat": bool(self.vat_check.isChecked()),
            "qr": bool(self.qr_check.isChecked()),
            "source": self._source_code(),
            "scrap_karat": self.scrap_karat.currentData(),
            "items": [({"wage_only": True, "amount": i["amount"],
                        "note": i.get("note") or "", "weight": 0.0,
                        "wage": 0.0}
                       if i.get("wage_only") else
                       # 5.12.53: سطرٌ بالوزن لم يُرحَّل — بوزنه ومكوّناته
                       {"weight_line": True, "weight": i["weight"],
                        "wage": i["wage"], "karat": i.get("karat") or 0,
                        "diamond": i.get("diamond") or 0,
                        "pieces": i.get("pieces") or 0,
                        "model": i["wo"].get("model_no") or "",
                        "parts": self._parts_of(i),
                        "photo": i.get("photo") or ""}
                       if i.get("weight_line") and i["wo"]["id"] is None else
                       {"wo_id": i["wo"]["id"], "weight": i["weight"],
                        "wage": i["wage"], "karat": i.get("karat") or 0,
                        "diamond": i.get("diamond") or 0,
                        "pieces": i.get("pieces") or 0,
                        "parts": self._parts_of(i),
                        "photo": i.get("photo") or ""})
                      for i in self.items],
        }

    def apply_draft(self, d):
        """يعيد بناء الشاشة من مسوّدة — بتجاهل ما لم يعد موجوداً."""
        from models import line_photos
        if not d or not d.get("items") or self.kind.findData(
                d.get("kind") or "sale") < 0:
            return False
        items = []
        try:
            with db() as conn:
                for it in d["items"]:
                    if it.get("wage_only"):
                        items.append(self._wage_item(
                            stock_home.service_wo(conn),
                            float(it.get("amount") or 0),
                            it.get("note") or ""))
                        continue
                    if it.get("weight_line"):
                        _k = int(it.get("karat") or 0) or kv.active()
                        items.append(self._weight_item(
                            float(it.get("weight") or 0),
                            float(it.get("wage") or 0), _k,
                            dict(it.get("parts") or {
                                "gold": float(it.get("weight") or 0),
                                "small": 0.0, "big": 0.0, "after": 0.0,
                                "standing": float(it.get("weight") or 0)}),
                            model=it.get("model") or "",
                            diamond=float(it.get("diamond") or 0),
                            pieces=it.get("pieces")))
                        ph = line_photos.here(it.get("photo"))
                        if ph:
                            items[-1]["photo"] = ph
                        continue
                    wo = conn.execute(
                        "SELECT * FROM work_orders WHERE id=? AND"
                        " is_deleted=0", (it.get("wo_id"),)).fetchone()
                    if wo is None:
                        continue      # طقمٌ حُذف بعد حفظ المسوّدة
                    items.append(self._item_from_wo(
                        wo, float(it.get("weight") or 0),
                        float(it.get("wage") or 0),
                        int(it.get("karat") or 0) or kv.active(),
                        # مسوّدةٌ قبل 5.12.116 بلا مكوّنات: من البطاقة
                        parts=(dict(it["parts"]) if it.get("parts")
                               and not wo["is_bulk"] else None),
                        diamond=it.get("diamond"), pieces=it.get("pieces")))
                    ph = line_photos.here(it.get("photo"))
                    if ph:
                        items[-1]["photo"] = ph
        except Exception:
            return False
        if not items:
            return False
        self._loading_doc = True
        try:
            i = self.kind.findData(d.get("kind") or "sale")
            if i >= 0:
                self.kind.setCurrentIndex(i)
            i = self.customer.findData(d.get("customer_id"))
            if i >= 0:
                self.customer.setCurrentIndex(i)
        finally:
            self._loading_doc = False
        if d.get("date"):
            self.date.setDate(QtCore.QDate.fromString(d["date"], "yyyy-MM-dd"))
        self.description.setText(d.get("description") or "")
        self.vat_check.setChecked(bool(d.get("vat")))
        self.qr_check.setChecked(bool(d.get("qr")))
        self._select_source(d.get("source"), d.get("scrap_karat"))
        self.items = items
        self.render_items()
        return True

    def _select_source(self, code=None, karat=None):
        """يختار حساب المصدر بكوده — أو يترك المحفوظ كما هو."""
        if code:
            for i, r in enumerate(self.sources):
                if r["code"] == code:
                    self.source.setCurrentIndex(i)
                    break
        if karat:
            i = self.scrap_karat.findData(int(karat))
            if i >= 0:
                self.scrap_karat.setCurrentIndex(i)
        self._sync_scrap_box()

    def _restore_draft(self):
        """يستعيد المسوّدة مرةً واحدة عند أول بناء للشاشة."""
        if getattr(self, "_draft_done", False):
            return
        self._draft_done = True
        try:
            if self.apply_draft(drafts.load(self.DRAFT,
                                            self.user.get("username"))):
                self.live_note.setText(
                    "↩ استُعيدت فاتورة لم تُرحَّل بعد — أكملها أو "
                    "امسح أسطرها.")
                self.live_note.setVisible(True)
        except Exception:
            pass          # المسوّدة راحةٌ لا تُعطّل الشاشة
        # 5.0: تُحفظ وهي تُكتب — لا عند المغادرة وحدها (انقطاع الكهرباء)
        keep_draft(self, self.DRAFT, self.user.get("username"))

    def _save_draft(self):
        try:
            drafts.save(self.DRAFT, self.user.get("username"),
                        self.draft_state())
        except Exception:
            pass

    def on_close(self):
        """يُستدعى من `LazyScreen.release` عند مغادرة الشاشة."""
        self._wage_delegate.flush()
        self._save_draft()

    # ══════════════════════════════════════════════════════════════
    #  الإدخال السريع بلوحة المفاتيح
    # ══════════════════════════════════════════════════════════════

    def _install_shortcuts(self):
        """مفاتيح تُغني عن الفأرة في شاشة الإدخال الأكثر استعمالاً.

        **لماذا هنا بالذات**: المبيعات شاشةُ الدوام كله — عشرات
        الفواتير في اليوم، وكل فاتورة عدة أسطر. وترك لوحة المفاتيح
        لالتقاط الفأرة بين كل سطرٍ وآخر يضاعف زمن الفاتورة ويُدخل
        أخطاءً في النقر.

        المفاتيح محصورة في هذه الشاشة (`WidgetWithChildrenShortcut`)
        فلا تتسرّب إلى شاشةٍ أخرى ولا تصطدم باختصار عام.
        """
        self._shortcuts = []
        for seq, fn in (("F2", self._save_shortcut),
                        ("F3", lambda: self._focus(self.barcode)),
                        ("F4", lambda: self._focus(self.customer)),
                        ("Ctrl+Return", self.add_item),
                        ("Ctrl+Enter", self.add_item),
                        ("Esc", self._escape)):
            sc = QtWidgets.QShortcut(QtGui.QKeySequence(seq), self)
            sc.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)
            self._shortcuts.append(sc)
        # ══ Delete على الجدول وحده ══
        # الاختصار يبتلع المفتاح قبل أن يصل لمن تحته. فلو كان مداه
        # الشاشة كلها لحذف سطراً من الفاتورة كلما ضغط المستخدم Delete
        # وهو يصحّح رقماً في حقل الكتابة — وهو أسوأ ما يمكن أن يفعله
        # اختصارٌ يُفترض أنه تسهيل.
        sc = QtWidgets.QShortcut(QtGui.QKeySequence("Delete"),
                                 self.items_table)
        sc.setContext(QtCore.Qt.WidgetShortcut)
        sc.activated.connect(self._delete_shortcut)
        self._shortcuts.append(sc)

    def _focus(self, widget):
        widget.setFocus(QtCore.Qt.ShortcutFocusReason)
        if hasattr(widget, "selectAll"):
            widget.selectAll()
        elif hasattr(widget, "lineEdit") and widget.lineEdit() is not None:
            widget.lineEdit().selectAll()

    def _save_shortcut(self):
        """F2 يرحّل — وزرُّ الترحيل هو المرجع لا الدالة مباشرةً.

        الزر يُعطَّل أثناء الترحيل، فالمرور به يمنع ترحيلاً ثانياً لو
        ضُغط المفتاح مرتين متتاليتين.
        """
        if self.btn_save.isEnabled():
            self.btn_save.click()

    def _delete_shortcut(self):
        """Delete يحذف السطر المحدد — ولا يعمل إلا والجدول هو المُركَّز."""
        if self.items_table.currentRow() >= 0:
            self.remove_item()

    def _escape(self):
        """Esc يلغي وضع التعديل، أو يعيد المؤشر للباركود.

        لا يمسح فاتورةً قيد الإدخال: مفتاحٌ واحد يمحو عمل خمس دقائق
        خطأٌ في التصميم لا تسهيل.
        """
        if self._wage_delegate.cancel():   # خانة أجرٍ مفتوحة: تراجعٌ عنها
            return
        if self.editing_id is not None:
            self.cancel_edit()
        else:
            self._focus(self.barcode)

    # ══════════════════════════════════════════════════════════════
    #  الطرف المقابل
    # ══════════════════════════════════════════════════════════════

    def _is_internal(self, cid):
        return any(c["id"] == cid and c["is_internal"] for c in self.customers)

    def customer_changed(self):
        cid = self.customer.currentData()
        internal = cid is not None and self._is_internal(cid)
        self.vat_check.setEnabled(not internal)
        self.internal_note.setVisible(internal)
        if internal:
            self.vat_check.setChecked(False)
        self._load_agreed_wage(cid)
        self._load_open_orders(cid)
        # الأجور تُخفى في التحويل الداخلي وتعود لغيره — وخاناتها تتبعها
        self.render_items()

    def _load_open_orders(self, cid):
        """طلبات العميل المفتوحة من دليل الموديلات — تنبيهٌ برابط."""
        orders = []
        if cid is not None and not self._is_internal(cid):
            try:
                from models import model_orders as mo
                with db(readonly=True) as conn:
                    orders = mo.open_for_customer(
                        conn, cid, self.customer.currentText())
            except Exception:
                orders = []
        if not orders:
            self.order_note.setText("")
            self.order_note.setVisible(False)
            return
        links = " · ".join(
            f"<a href='{o['id']}'>{o['order_no']}</a> ({o['n_models']} موديل"
            f" · {o['n_pieces']} قطعة)" for o in orders[:4])
        more = f" و{len(orders) - 4} غيرها" if len(orders) > 4 else ""
        self.order_note.setText(
            f"📝 لهذا {self.PARTY} {'طلبٌ مفتوح' if len(orders) == 1 else 'طلبات مفتوحة'}"
            f" من دليل الموديلات: {links}{more} — انقر الرقم لعرضه بالصور.")
        self.order_note.setVisible(True)

    def _open_customer_order(self, link):
        try:
            from ui.model_orders_dialog import ModelOrdersDialog
            dlg = ModelOrdersDialog(self, self.user)
            dlg.show_order(int(link))
            self._order_dlg = dlg
            dlg.exec_()
        except Exception as e:
            err(self, e)
        finally:
            self._order_dlg = None
            self._load_open_orders(self.customer.currentData())

    def _load_agreed_wage(self, cid):
        """أجرة العميل المتفق عليها — تُقرأ مرةً عند اختياره.

        **صفرٌ يعني بلا اتفاق** لا اتفاقاً بصفر، فلا يُفرض على من لم
        يُكتب له اتفاق. والتحويل إلى عيار العرض هنا: المخزَّن مكافئ
        عيار 18 وحقلُ الأجر في الشاشة بعيار المصنع.
        """
        self._agreed_wage = 0.0
        if not cid:
            self._set_wage_note("")
            return
        try:
            with db(readonly=True) as conn:
                stored = entities.agreed_wage(conn, cid)
        except Exception:
            stored = 0.0
        if stored > 0:
            self._agreed_wage = round(kv.rate(stored), 2)
            self._set_wage_note(
                f"💠 الأجرة المتفق عليها: {_nf.f2(self._agreed_wage)} "
                f"ريال/{kv.unit()}",
                f"💠 الأجرة المتفق عليها مع هذا {self.PARTY}: "
                f"{_nf.f2(self._agreed_wage)} ريال لكل {kv.unit()} — "
                "تُملأ تلقائياً، ولك أن تغيّرها في أي سطر.")
        else:
            self._set_wage_note(
                f"لا أجرةَ متفق عليها مسجّلة لهذا {self.PARTY}",
                f"لا أجرةَ متفق عليها مسجّلة لهذا {self.PARTY} — تُكتب في "
                "بطاقة الجهة، فيُقاس عليها ويُكشف أي انحراف.")

    def _set_wage_note(self, short, full=""):
        """تنبيه الأجرة: مختصرٌ في سطر البيان، وكاملُه في التلميح."""
        self.wage_note.setText(short)
        self.wage_note.setToolTip(full or short)

    def _wage_hint(self, used):
        """يوازن أجر السطر بالمتفق عليه ويقول الفرق — بلا منع."""
        if self._agreed_wage <= 0:
            return
        d = round(used - self._agreed_wage, 2)
        if abs(d) < 0.005:
            self._set_wage_note(
                f"✔ أجر السطر {_nf.f2(used)} — مطابقٌ للمتفق عليه.")
        else:
            side = "أقلّ" if d < 0 else "أعلى"
            self._set_wage_note(
                f"⚠ أجر السطر {_nf.f2(used)} {side} من المتفق عليه "
                f"{_nf.f2(self._agreed_wage)} بـ {_nf.f2(abs(d))}",
                f"⚠ أجر السطر {_nf.f2(used)} والمتفق عليه "
                f"{_nf.f2(self._agreed_wage)} — {side}"
                f" بـ {_nf.f2(abs(d))} ريال لكل {kv.unit()}. "
                "أُضيف كما أدخلتَه — راجعه إن لم يكن عن قصد.")

    def new_customer(self):
        """جهةٌ جديدة من الفاتورة (5.12.52): **نوع الجهة** أولاً — عميل ·
        مورد · جهة أخرى · نوعٌ أنشأه المستخدم، أو «+ نوع جديد» — ثم الاسم،
        فتنضاف تحت نوعها وتُختار في الفاتورة مباشرةً (نافذة الشاشات
        الضريبية نفسها — لا نسختان تتباعدان)."""
        from ui.tax_sales_screen import NewCustomerDialog
        dlg = NewCustomerDialog(self, self.user["username"], "customer")
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            self.refresh()
            idx = self.customer.findData(dlg.customer_id)
            if idx >= 0:
                self.customer.setCurrentIndex(idx)

    def open_tax_note(self):
        TaxDebitNoteDialog(self, self.user["username"]).exec_()

    # ══════════════════════════════════════════════════════════════
    #  سطر الإدخال: الاستدعاء والحساب
    # ══════════════════════════════════════════════════════════════

    def _k(self):
        """عيار السطر المختار الآن."""
        return int(self.line_karat.currentData() or kv.active())

    # ══ نوع الفاتورة: عادية · تفصيلية (5.12.100) ══
    # «عادية» (5.12.106): الباركود ← العدد ← الوزن ← العيار ← الأجر — في سطر
    # الإدخال والجدول والطباعة. و«تفصيلية»: كل شيءٍ كما كان. القيد واحدٌ
    # في الحالين.
    SIMPLE_COLS = ("", "الباركود", "العدد", "الوزن المقيد", "العيار ",
                   "الأجر/جم", "الأجرة (ريال)")
    DETAIL_HIDDEN = ("العدد", "العيار ")

    def _reg_word(self):
        """«الوزن» في الفاتورة العادية، و«الوزن المقيد» في التفصيلية."""
        return "الوزن" if self.is_simple_kind() else "الوزن المقيد"

    def is_simple_kind(self):
        box = self.__dict__.get("inv_layout")
        return bool(box is not None and box.is_simple())

    def _apply_layout_kind(self, render=True):
        simple = self.is_simple_kind()
        keep = (self.barcode, self.line_pieces, self.line_reg,
                self.line_karat, self.line_wage)
        hidden = 0
        g = self._entry_grid
        for c, (widget, box_w, st, cap) in enumerate(self._entry_cols):
            show = widget in keep if simple \
                else widget is not self.line_pieces
            box_w.setVisible(show)
            cap.setVisible(show)
            g.setColumnStretch(c, st if show else 0)
            if not show:
                hidden += st
        # التفصيلية بعرضها كما كان: لا يُحجز مكانٌ لخانة «العدد» المخفيّة
        g.setColumnStretch(self._spacer_col, hidden if simple else 0)
        self._reg_cap.setText(self._reg_word())
        self.p_weight.set_title("إجمالي " + self._reg_word())
        if simple:
            # لا يبقى في الخانات المخفيّة ما يُضاف صامتاً: بلا موديلٍ مكتوب
            # (موديل الطقم من بطاقته كما هو)
            if self.model_no.isEnabled():
                self.model_no.setCurrentText("")
        elif self._wo is None:
            self.line_pieces.setValue(1)
        if render:
            self.render_items()

    def _hide_detail_cols(self):
        simple = self.is_simple_kind()
        for c, h in enumerate(self.COLS):
            self.items_table.setColumnHidden(
                c, h not in self.SIMPLE_COLS if simple
                else h in self.DETAIL_HIDDEN)

    def _clear_entry(self):
        """يُفرغ سطر الإدخال — والعيار يبقى كما اختاره المستخدم.

        الموديل يُمسح كغيره: تركه يجعل الطقم التالي يرث موديل سابقه
        فيُسجَّل خطأً في الدليل.
        """
        self._calc = True
        try:
            self.barcode.clear()
            self.model_no.setCurrentText("")
            self.model_no.setEnabled(True)
            self.model_no.setToolTip("")
            for w in (self.line_reg, self.line_standing,
                      self.line_gold, self.line_small, self.line_big,
                      self.line_after, self.line_diamond):
                w.setValue(0)
            self.line_pieces.setValue(1)
            self.line_wage.set_zero(False)
            self.line_wage.setToolTip("")
        finally:
            self._calc = False
        self._snap_w18()
        self._wage18 = 0.0
        self._wage_manual = False
        self._reg_manual = False
        self._reg_exact = None
        self._rate = config.STONE_DISCOUNT_RATE
        self._wo = None
        self._line_photo = None       # 5.12.52: صورة السطر تذهب مع سطرها
        try:
            self._update_model_pic()
        except Exception:
            pass
        self._clear_held()            # أُضيف السطر ⇒ يُغلق إشعار المدة

    def _fill_from_wo(self, wo):
        """ينسخ بطاقة الطقم إلى سطر الإدخال بعيار السطر المختار."""
        k = self._k()
        self._calc = True
        try:
            mn = (wo["model_no"] if "model_no" in wo.keys() else "") or ""
            # 5.1.8: الرقم التجميعي موديله «ايطاليات» ثابتاً في البيع
            # والمرتجع — لا يُكتب له غيره
            bulk = bool(wo["is_bulk"]) or inventory.is_bulk_no(
                wo["work_order_no"])
            if bulk:
                mn = inventory.ITALIAN_MODEL
            self.model_no.setEnabled(not bulk)
            self.model_no.setToolTip(
                f"موديل الرقم التجميعي «{inventory.ITALIAN_MODEL}» دائماً"
                if bulk else "")
            if mn:
                self.model_no.setCurrentText(str(mn))
            try:                       # العدد: آخر ما كُتب للطقم أو بطاقته
                with db(readonly=True) as conn:
                    self.line_pieces.setValue(invoices.last_pieces(conn, wo))
            except Exception:
                self.line_pieces.setValue(1)
            if wo["is_bulk"]:
                # الرقم التجميعي رصيدٌ وزني لا قطعة: لا تُنسخ بطاقته
                # (فهي الرصيد كله) — يُكتب الوزن المطلوب وحده.
                self.line_gold.setValue(0)
                self.line_small.setValue(0)
                self.line_big.setValue(0)
                self.line_after.setValue(0)
                self.line_standing.setValue(0)
                self.line_reg.setValue(0)
                self.line_diamond.setValue(0)
                self._reg_exact = None
            else:
                # 4.82: المقترح الباقي في الخزنة (بيع) أو الخارج (مرتجع) —
                # طقمٌ بِيع منه جزءٌ يُعرض بباقيه، ومكوّناته بنسبته
                full = float(wo["registered_weight"] or 0)
                avail = full
                try:
                    from models import wo_moves as _wm
                    kind = ("sale" if self.kind.currentData() == "sale"
                            else "sale_return")
                    with db(readonly=True) as conn:
                        avail = _wm.default_weight(conn, wo, kind)
                except Exception:
                    pass
                f = avail / full if full > 0.001 else 1.0
                self.line_gold.setValue(kv.g((wo["gold_weight"] or 0) * f, k))
                self.line_small.setValue(
                    kv.g((wo["small_stones"] or 0) * f, k))
                self.line_big.setValue(kv.g((wo["big_stones"] or 0) * f, k))
                self.line_after.setValue(
                    kv.g((wo["stones_after_discount"] or 0) * f, k))
                self.line_standing.setValue(
                    kv.g((wo["standing_gold"] or 0) * f, k))
                # الماس بلا عيار: كما كُتب على البطاقة، وبنسبة الجزء
                self.line_diamond.setValue(
                    float((wo["diamond_weight"]
                           if "diamond_weight" in wo.keys() else 0) or 0)
                    * min(f, 1.0))
                self.line_reg.setValue(kv.g(avail, k))
                self._reg_exact = (wo["id"], float(avail or 0))
                self.line_reg.setToolTip(
                    "" if abs(avail - full) < 0.001 else
                    f"وزن الطقم {_nf.f2(kv.g(full, k))} — المقترح هنا"
                    f" {_nf.f2(kv.g(avail, k))} (الباقي بعد ما بِيع/رُدّ منه)."
                    " اكتب وزناً أقل لبيع جزءٍ يبقى باقيه في الخزنة.")
            self._rate = float(wo["discount_rate"]
                               if "discount_rate" in wo.keys()
                               else config.STONE_DISCOUNT_RATE)
            # الأجر (4.95): **أجره المسجّل** أولاً — آخر ما بِيع به أو
            # رُدّ في فاتورة (مقترحٌ يُعدَّل، لا قيد) — ثم اتفاق العميل،
            # ثم أجر بطاقة الطقم. وما كتبه المستخدم بيده لا يُمسّ، والصفر
            # المسجّل يظهر صفراً. وكلّها تُحوَّل لعيار السطر.
            if not self._wage_manual:
                last = None
                if not wo["is_bulk"]:
                    try:
                        with db(readonly=True) as conn:
                            last = invoices.last_wage(conn, wo["id"])
                    except Exception:
                        last = None
                if last is not None:
                    base = float(last["wage"] or 0)
                    tip = (f"أجره المسجّل: {_nf.f2(kv.rate(base, k))} — "
                           + invoices.kind_label(last["kind"],
                                                 last["trade"])
                           + f" {last['invoice_no']} بتاريخ "
                           f"{last['invoice_date']} · يُعدَّل هنا")
                elif self._agreed_wage > 0:
                    base = kv.rate_store(self._agreed_wage)
                    tip = f"الأجر المتفق عليه مع هذا {self.PARTY}"
                else:
                    base = float(wo["wage_per_gram"] or 0)
                    tip = "أجر بطاقة الطقم"
                self._wage18 = float(base or 0)
                self.line_wage.set_zero(last is not None and base == 0)
                self.line_wage.setValue(kv.rate(base, k))
                self.line_wage.setToolTip(tip)
        finally:
            self._calc = False
        self._reg_manual = False
        self._snap_w18()

    # ══ صورة الموديل (4.93) — وصورة السطر بلا موديل (5.12.52) ══
    def _update_model_pic(self):
        from models import models_catalog as mc
        mn = self.model_no.currentText().strip()
        photo = self.__dict__.get("_line_photo")
        if photo and not (mn and mc.image_path(mn) is not None):
            self.model_pic.show_file(
                photo, "صورة هذا السطر (تُحفظ مع الفاتورة) — انقر لعرضها")
            return
        self.model_pic.show_model(mn)
        if not mn:
            self.model_pic.setText("➕ صورة")
            self.model_pic.setToolTip(
                "انقر لإضافة صورةٍ لهذا السطر (من الملفات أو تصويرها بالجوال) — تُحفظ مع الفاتورة نفسها"
                "\n(وإن كُتب رقم الموديل تُضاف صورته إلى دليل الموديلات)")
        elif mc.image_path(mn) is None:
            self.model_pic.setToolTip(
                f"لا صورة للموديل {mn} — انقر لإضافتها إلى دليل الموديلات")

    def _open_model_pic(self):
        """صورة الموديل إن كُتب — تُعرض، أو تُضاف إلى الدليل إن لم تكن
        له صورة. وبلا موديل: صورةٌ لهذا السطر تُحفظ مع الفاتورة."""
        mn = self.model_no.currentText().strip()
        try:
            if mn:
                if view_or_add_model_image(self, mn, self.user["username"]):
                    self._update_model_pic()
                    self._fill_pics()
                return
            new = self._line_photo_dialog(self.__dict__.get("_line_photo"))
            if new is not False:
                self._line_photo = new
                self._update_model_pic()
        except Exception as e:
            info(self, str(e), "الصورة")

    def _line_photo_dialog(self, current):
        """يعرض صورة السطر (تغيير · حذف) أو يختار صورةً جديدة.

        يعيد المسار الجديد، أو None إن حُذفت، أو False إن لم يتغيّر شيء."""
        from models import line_photos
        if current:
            act = show_image_file(self, current, "صورة السطر",
                                  (("🔄 تغيير الصورة", "change"),
                                   ("🗑 حذف الصورة", "delete")))
            if act == "delete":
                return None
            if act != "change":
                return False
        path = pick_image_file(self, "اختر صورة السطر")
        if not path:
            return False
        return line_photos.stage(path)

    def _wo_lookup(self):
        """يستدعي بطاقة الطقم من الباركود ويملأ السطر بها."""
        no = self.barcode.text().strip()
        if not no:
            return
        if self._wo is not None and self._wo["work_order_no"] == no:
            # الطقم نفسه أُعيد إدخاله: يعود إشعاره إن أُغلق (4.88)
            if (self._note_kind() and not self._wo["is_bulk"]
                    and not self._held_shown()):
                self._held_note(self._wo)
            return
        try:
            with db(readonly=True) as conn:
                wo = inventory.get_wo_by_no(conn, no)
        except Exception:
            wo = None
        if wo is None:
            # لا رسالةَ خطأ هنا: قد يكون الرقم جديداً في مرتجع، أو
            # ما زال المستخدم يكتبه. الرفض موضعه الإضافة لا الكتابة.
            self._wo = None
            self._clear_held()
            return
        self._wo = wo
        self._fill_from_wo(wo)
        if self._note_kind() and not wo["is_bulk"]:
            self._held_note(wo)
        else:
            self._clear_held()
        # الخانة التي انتقل إليها المؤشر تُحدَّد كاملة، فيُكتب فوقها
        # مباشرةً إن أراد المستخدم تصحيح ما جاء من البطاقة.
        fw = QtWidgets.QApplication.focusWidget()
        if fw is not None and hasattr(fw, "selectAll"):
            fw.selectAll()

    def _note_kind(self):
        """العملية التي يظهر معها إشعار «مدة بقاء الطقم»: مرتجع البيع هنا
        — ومرتجع المشتريات في شاشتها."""
        return self._is_return()

    def _held_note(self, wo):
        """المرتجع (4.87): إشعارٌ بكم جلس الطقم عند الجهة منذ بِيع لها —
        حتى تاريخ هذه الفاتورة. وإن بِيع لغير العميل المختار يُنبَّه.

        ثابتٌ (4.88): يبقى حتى «إضافة سطر» أو إدخال طقمٍ آخر أو مغادرة
        الشاشة — ويعود إن أُعيد إدخال الطقم نفسه."""
        self._clear_held()
        if not self.isVisible():
            # مغادرة الشاشة تُفقد الباركود التركيز فيُستدعى الطقم —
            # والإشعار لا يُعرض فوق شاشةٍ أخرى
            return None
        try:
            from models import wo_moves as _wm
            with db(readonly=True) as conn:
                h = _wm.last_out(conn, wo, dstr(self.date))
        except Exception:
            return None
        if not h:
            return None
        n = h["days"]
        span = ("أُرجع في يوم بيعه نفسه" if n <= 0
                else f"جلس عند «{h['party']}» {_wm.days_ar(n)}")
        # LRM حول التاريخ: بدونه يُقلب في السطر العربي (05-10-2026)
        txt = (f"الطقم {wo['work_order_no']}: {span} — بِيع بالفاتورة"
               f" {h['invoice_no']} بتاريخ \u200e{h['date']}\u200e")
        # 4.95: وبأيّ أجرٍ بِيع — يُقترح في خانة الأجر للمرتجع
        try:
            with db(readonly=True) as conn:
                lw = invoices.last_wage(conn, wo["id"])
            if lw and lw["invoice_no"] == h["invoice_no"]:
                txt += f" بأجر {_nf.f2(kv.rate(float(lw['wage'] or 0)))}"
        except Exception:
            pass
        cust = self.customer.currentData()
        other = bool(cust and h["party_id"]
                     and int(cust) != int(h["party_id"]))
        if other:
            txt += (f"\n⚠ بِيع لـ«{h['party']}» لا "
                    f"لل{self.PARTY[2:]} المختار")
        return self._show_held(txt, other)

    def _show_held(self, txt, other):
        """إشعارٌ ثابت على الشاشة — أصفر إن كانت الجهة غير المختارة."""
        bar = kit.notify(self, txt, "warning" if other else "info",
                         title="مدة بقاء الطقم", ms=-1)
        if bar is None:
            from ui.widgets import toast
            bar = toast.show(self, txt, -1)
        self._held_bar = bar
        return txt

    def _held_shown(self):
        try:
            bar = getattr(self, "_held_bar", None)
            return bar is not None and bar.isVisible()
        except RuntimeError:          # أُغلق بزرّه فحُذف
            return False

    def _clear_held(self, *_):
        """يُغلق إشعار «مدة بقاء الطقم» إن كان ظاهراً."""
        bar, self._held_bar = getattr(self, "_held_bar", None), None
        if bar is None:
            return
        try:
            if isinstance(bar, QtWidgets.QLabel):
                bar.deleteLater()
            else:
                bar.close()
        except RuntimeError:
            pass

    def hideEvent(self, e):
        # الإشعار على النافذة لا على الشاشة: لا يبقى فوق شاشةٍ أخرى
        self._clear_held()
        super().hideEvent(e)

    def _w_fields(self):
        """خانات الوزن الست بترتيبها — مرجعٌ واحد لكل ما يمسّها."""
        return (self.line_reg, self.line_standing, self.line_gold,
                self.line_small, self.line_big, self.line_after)

    def _snap_w18(self):
        """لقطةٌ ظلّيةٌ للأوزان بمكافئ 18 — مرجعُ تبديل العيار.

        **لماذا**: الخانة تعرض منزلتين، وتبديل العيار قسمةٌ ثم
        ضرب. فوزنٌ كُتب 45.00 يعود 44.99 بعد ذهابٍ وإياب، فتنقص
        أجرة الفاتورة هللتين من لا شيء ويظن المستخدم أن الرقم تغيّر
        وحده. الظلُّ لا يُقرَّب، فالعودة تُرجع ما كُتب حرفياً.
        """
        self._w18 = [kv.store(w.value(), self._karat_now)
                     for w in self._w_fields()]

    def _parts_changed(self, *_):
        """تغيّر الذهب أو الفصوص أو الأحجار ⇒ يُعاد حساب المشتقّات."""
        if self._calc:
            return
        self._calc = True
        try:
            big = self.line_big.value()
            after = gold_math.stones_after_discount(big, self._rate)
            self.line_after.setValue(after)
            self.line_standing.setValue(gold_math.standing_gold(
                self.line_gold.value(), self.line_small.value(), big))
            if not self._reg_manual:
                self.line_reg.setValue(
                    round(self.line_gold.value()
                          + self.line_small.value() + after, 3))
        finally:
            self._calc = False
        self._snap_w18()

    def _after_changed(self, *_):
        """كتابةُ «الأحجار بعد الخصم» يدوياً تُعيد اشتقاق نسبة الخصم.

        بعض البطاقات خُصمت بنسبةٍ خاصة، فمن كتب الرقم الصحيح بيده
        يجب ألا يُدهس رقمُه بنسبةٍ افتراضية عند أول تعديلٍ تالٍ.
        """
        if self._calc:
            return
        big = self.line_big.value()
        if big > 0:
            self._rate = max(0.0, min(1.0, 1.0 - self.line_after.value() / big))
        self._calc = True
        try:
            if not self._reg_manual:
                self.line_reg.setValue(
                    round(self.line_gold.value() + self.line_small.value()
                          + self.line_after.value(), 3))
        finally:
            self._calc = False
        self._snap_w18()

    def _reg_changed(self, *_):
        """الوزن المقيد المكتوب بيدٍ يُحترم ولا يُعاد حسابه بعدها."""
        if self._calc:
            return
        self._reg_manual = True
        self._snap_w18()

    def _karat_changed(self, *_):
        """العيار في آخر السطر — ومعناه يتبع مصدر الأوزان.

        • **أوزانٌ من بطاقة الطقم** (باركودٍ مسجّل): هي ذهبٌ فعليٌّ
          معروف، فتبديل العيار يعيد كتابتها بعياره — ما كان 100 جم
          عيار 18 هو 85.71 جم عيار 21 — والأجر يتحرّك عكسياً فيبقى
          حاصلُ الضرب (مبلغاً نقدياً) كما هو.
        • **أوزانٌ كُتبت باليد** (طقمٌ جديد في مرتجع): العيار بعدها
          **يصفها** ولا يحوّلها — من كتب 40 ثم اختار 21 يعني أربعين
          جراماً عيار 21. فالأرقام تبقى، والظلُّ يُعاد أخذه بالعيار
          الجديد.
        """
        old, new = self._karat_now, self._k()
        self._karat_now = new
        if old == new or self._calc:
            return
        if self._wo is None:
            self._snap_w18()
            self._wage18 = kv.rate_store(self.line_wage.value(), new)
            return
        self._calc = True
        try:
            # الأوزان من ظلّها بمكافئ 18 لا من الخانات المقرَّبة
            for w, base in zip(self._w_fields(), self._w18):
                w.setValue(kv.g(base, new))
            # والأجر كذلك — من قيمته الظلّية غير المقرَّبة
            self.line_wage.setValue(kv.rate(self._wage18, new))
        finally:
            self._calc = False

    def _wage_typed(self, *_):
        """كلّ أجرٍ يكتبه المستخدم يُحفظ بمكافئ 18 في الظلّ."""
        if self._calc:
            return
        self._wage18 = kv.rate_store(self.line_wage.value(),
                                     self._karat_now)

    # ══════════════════════════════════════════════════════════════
    #  بنود الفاتورة
    # ══════════════════════════════════════════════════════════════

    def clear_items(self, *_):
        """يُفرغ السلة — إلا أثناء تحميل فاتورة للتعديل."""
        if getattr(self, "_loading_doc", False):
            return
        gone = self._card_ids(self.items)
        self._clear_items_now()
        self._forget_cards(gone)

    def _clear_items_now(self):
        self.items = []
        self._disc = {}                  # فاتورةٌ جديدة بلا خصم
        self.render_items()

    def _item_from_wo(self, wo, weight, wage, karat, item_id=None,
                      parts=None, diamond=None, pieces=None):
        """سطرُ سلّةٍ كامل: الوزن والأجر بعياره، والمكوّنات معه.

        المكوّنات تُقرأ من بطاقة الطقم ما لم تُمرَّر صراحةً — فالسطر
        يعرض ما في البطاقة لا فراغاً، وما كُتب يدوياً يبقى كما كُتب.
        """
        k = int(karat or kv.active())
        if parts is None:
            if wo["is_bulk"]:
                parts = {"gold": weight, "small": 0.0, "big": 0.0,
                         "after": 0.0, "standing": weight}
            else:
                parts = {"gold": kv.g(wo["gold_weight"], k),
                         "small": kv.g(wo["small_stones"], k),
                         "big": kv.g(wo["big_stones"], k),
                         "after": kv.g(wo["stones_after_discount"], k),
                         "standing": kv.g(wo["standing_gold"], k)}
        if diamond is None:
            diamond = self._card_diamond(wo, weight, k)
        return {"wo": wo, "weight": round(float(weight or 0), 3),
                "wage": float(wage or 0), "karat": k, "item_id": item_id,
                "pieces": invoices.line_pieces(pieces, wo),
                "diamond": round(float(diamond or 0), 3), **parts}

    @staticmethod
    def _card_diamond(wo, weight, k):
        """ماس البطاقة بنسبة الوزن المباع منها — للعرض وحده (5.0)."""
        if wo["is_bulk"]:
            return 0.0
        card = float((wo["diamond_weight"] if "diamond_weight" in wo.keys()
                      else 0) or 0)
        full = float(wo["registered_weight"] or 0)
        w18 = kv.store(float(weight or 0), k)
        return card * (min(1.0, w18 / full) if full > 0.001 else 1.0)

    def _parts_of(self, it):
        """مكوّنات السطر — تُشتقّ من بطاقته إن كان السطر قديماً بلا مكوّنات.

        الأسطر المحفوظة قبل هذا التصميم (وفي الاختبارات) لا تحمل
        مكوّنات، فلا يجوز أن يسقط الجدول عليها.
        """
        wo = it["wo"]
        k = int(it.get("karat") or kv.active())
        if "gold" in it:
            return {key: it.get(key, 0.0) or 0.0
                    for key in ("gold", "small", "big", "after", "standing")}
        if wo["is_bulk"]:
            w = float(it.get("weight") or 0)
            return {"gold": w, "small": 0.0, "big": 0.0, "after": 0.0,
                    "standing": w}
        return {"gold": kv.g(wo["gold_weight"], k),
                "small": kv.g(wo["small_stones"], k),
                "big": kv.g(wo["big_stones"], k),
                "after": kv.g(wo["stones_after_discount"], k),
                "standing": kv.g(wo["standing_gold"], k)}

    def _store_parts(self, it):
        """مكوّنات السطر بمكافئ 18 — تُحفظ معه فيُطبع ما في الجدول."""
        if it.get("wage_only") or it["wo"]["is_bulk"]:
            return None
        k = int(it.get("karat") or kv.active())
        p = self._parts_of(it)
        return {key: kv.store(float(p[key] or 0), k)
                for key in invoices.PART_KEYS}

    def _store_w(self, it, key="weight"):
        """وزن السطر بمكافئ 18 — الحدّ الفاصل بين العرض والدفتر."""
        return kv.store(float(it.get(key) or 0),
                        int(it.get("karat") or kv.active()))

    def load_invoice(self, invoice_id):
        """يفتح فاتورة قائمة للتعديل ويُنزل أطقمها بكامل تفاصيلها."""
        try:
            with db() as conn:
                inv, items = invoices.get_invoice_full(conn, invoice_id)
                if not inv:
                    raise ValueError("الفاتورة غير موجودة")
                if inv["is_deleted"]:
                    raise ValueError("الفاتورة محذوفة — لا يمكن تعديلها")
                # 5.12.74: فاتورة المشتريات تُعدَّل من شاشتها — والبيع من هنا
                if invoices.trade_of(inv) != self.TRADE:
                    raise ValueError(
                        f"«{invoices.inv_label(inv)}» تُعدَّل من شاشة "
                        + ("المشتريات/مرتجع المشتريات"
                           if invoices.trade_of(inv) == "purchase"
                           else "المبيعات والمرتجعات"))
                plan.need_section(self.PLAN_KEY, self.PLAN_KINDS[inv["kind"]])
                cart = []
                for it in items:
                    wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                                      (it["work_order_id"],)).fetchone()
                    if stock_home.is_service(wo):
                        cart.append(self._wage_item(
                            wo, float(it["wages"] or 0),
                            it["line_note"] or "", item_id=it["item_id"]))
                        continue
                    # المخزَّن بمكافئ 18 ← المعروض بعيار السطر كما كُتب
                    k = int(it["karat"] or 0) or kv.active()
                    cart.append(self._item_from_wo(
                        wo, kv.g(it["registered_weight"], k),
                        self._wage_view(it["wage_per_gram"], k), k,
                        # هويّة السطر: بها يعرف التعديل أيَّ سطرٍ
                        # يُحدِّث. الرقم التجميعي يتكرّر في الفاتورة
                        # بأسطرٍ مستقلة، ولا يميّزها إلا هذا الرقم.
                        item_id=it["item_id"],
                        parts=(None if wo["is_bulk"] else {
                            key: kv.g(v, k) for key, v in
                            invoices.line_parts(it, wo).items()}),
                        diamond=float(it["diamond"] or 0),
                        pieces=it["pieces"]))
                    cart[-1]["acc"] = it["stock_account_id"]
                # 5.12.52: صور الأسطر المحفوظة مع الفاتورة
                from models import line_photos
                _ph = line_photos.for_invoice(conn, invoice_id)
                for c in cart:
                    if not c.get("wage_only") and c["wo"]["id"] in _ph:
                        c["photo"] = str(_ph[c["wo"]["id"]])
                src = conn.execute(
                    "SELECT code FROM accounts WHERE id=?",
                    (inv["source_account_id"],)).fetchone() \
                    if inv["source_account_id"] else None
            self.editing_id = invoice_id
            self.refresh()
            # ══ تعطيل الإشارات أثناء التحميل ══
            # تغيير نوع العملية مربوط بـ`clear_items`، وتغيير الجهة
            # بـ`customer_changed` — وكلاهما يُفرغ السلة. ضبطهما هنا
            # كان يمسح أطقم الفاتورة فور تحميلها.
            self._loading_doc = True
            try:
                self.kind.blockSignals(True)
                self.customer.blockSignals(True)
                idx = self.kind.findData(inv["kind"])
                if idx >= 0:
                    self.kind.setCurrentIndex(idx)
                idx = self.customer.findData(inv["customer_id"])
                if idx >= 0:
                    self.customer.setCurrentIndex(idx)
            finally:
                self.kind.blockSignals(False)
                self.customer.blockSignals(False)
                self._loading_doc = False
            self.date.setDate(QtCore.QDate.fromString(inv["invoice_date"],
                                                      "yyyy-MM-dd"))
            self.description.setText(inv["description"] or "")
            self.vat_check.setChecked(bool(inv["vat_applied"]))
            # حساب الفاتورة الأصلي يعود معها: التعديل لا يُخرج الذهب
            # من حسابٍ غير الذي خرج منه أولاً إلا باختيارٍ صريح.
            self._select_source(src["code"] if src else invoices.DEFAULT_SOURCE,
                                inv["scrap_karat"] or None)
            self.items = cart
            # 5.12.66: خصمها كما حُفظ
            _dc, _dg = invoices.invoice_discount(inv)
            self._disc = ({"cash": _dc} if _dc else {"gold": _dg} if _dg
                          else {})
            if _dc and _dg:
                self._disc = {"cash": _dc, "gold": _dg}
            self.render_items()
            self._update_mode()
        except Exception as e:
            err(self, e)

    def cancel_edit(self):
        if self.editing_id is not None:
            date_after_edit(self.date)
        self.editing_id = None
        self.description.clear()
        self.clear_items()
        self._update_mode()

    def _update_mode(self):
        editing = self.editing_id is not None
        self.edit_banner.setVisible(editing)
        self.btn_cancel_edit.setVisible(editing)
        self.btn_save.setText("حفظ التعديل (في مكانه بنفس الرقم)"
                              if editing else "ترحيل الفاتورة")

    @staticmethod
    def _old_year_row(no):
        """بيانات باركودٍ من السنوات السابقة — أو None (5.12.88)."""
        from models import opening_stock
        with db(readonly=True) as conn:
            return opening_stock.prev_row(conn, no)

    def add_item(self):
        """يضيف سطر الإدخال إلى بنود الفاتورة بعد التحقّق منه."""
        self._commit_spins()
        no = self.barcode.text().strip()
        from services import plan as _plan
        if not no and _plan.free_sets() and (
                self.line_reg.value() > 0 or self.line_gold.value() > 0):
            # 5.12.53: «عميل» و«محلات» — الذهب بالوزن وحده بلا باركود:
            # سطرٌ بالوزن لا رقم له يُعرض، وبطاقته الداخلية تُنشأ عند
            # الترحيل وحده (في معاملة الفاتورة نفسها)
            return self._add_weight_line()
        if not no:
            # باركودٍ فارغ ومبلغٌ في خانة الأجر ⇒ سطر «أجر فقط»
            if self.line_wage.value() > 0:
                return self._append_wage_only(self.line_wage.value(), "")
            self._focus(self.barcode)
            return
        try:
            # من كتب 0001 بحكم العادة يُدلّ على الرقم الجديد
            inventory.assert_not_legacy(no)
            is_sale = self.kind.currentData() == "sale"
            k = self._k()
            reg_view = self.line_reg.value()
            with db() as conn:
                wo = inventory.get_wo_by_no(conn, no)
                if not wo and is_bulk_no(no):
                    wo = inventory.get_or_create_bulk_wo(
                        conn, self.user["username"], no)
            # 5.2.1: حساب «عميل» يبيع أي طقم برقمه ووزنه بلا شاشة الوارد
            # (5.12.52: و«محلات» — وبالوزن وحده برقمٍ تلقائي)
            direct_sale = is_sale and not wo and _plan.free_sets()
            if not wo and (not is_sale or direct_sale):
                # **مرتجع لباركود غير مسجّل**: بضاعة قديمة تعود
                # للمصنع قبل تشغيل النظام. تُسجَّل بمكوّناتها المكتوبة
                # في سطر الإدخال — فيُنشأ الطقم بحالة «مباع» ثم يرجعه
                # المرتجع للمخزون، فيبقى القيد المزدوج سليماً.
                # **وبيعٌ مباشر** (نوع «عميل»): يُثبت الطقم في المخزون
                # بتاريخ الفاتورة ثم يُخرجه قيد البيع كأي طقم.
                d = {"gold": self.line_gold.value(),
                     "small": self.line_small.value(),
                     "big": self.line_big.value(),
                     "rate": self._rate, "wage": self.line_wage.value()}
                # 5.12.88: رقمٌ محفوظٌ من سنةٍ سابقة ← بياناته منها: وزنه
                # وفصوصه وأحجاره وموديله، بلا إعادة كتابتها (و5.12.100:
                # وفي البيع المباشر كذلك)
                if d["gold"] <= 0 and reg_view <= 0:
                    old = self._old_year_row(no)
                    if old:
                        d = {"gold": kv.g(float(old["gold_weight"] or 0), k),
                             "small": kv.g(float(old["small_stones"] or 0), k),
                             "big": kv.g(float(old["big_stones"] or 0), k),
                             "rate": float(old["discount_rate"]
                                           if old["discount_rate"] is not None
                                           else self._rate),
                             "wage": d["wage"] or kv.rate(float(
                                 old["wage_per_gram"] or 0), k)}
                if d["gold"] <= 0 and reg_view <= 0:
                    dlg = NewReturnItemDialog(self, no, sale=direct_sale,
                                              karat=k, buy=self._is_buy())
                    if dlg.exec_() != QtWidgets.QDialog.Accepted:
                        return
                    d = dlg.values()
                if d["gold"] <= 0 and reg_view > 0:
                    # وزنٌ بلا تفصيل: يُعتبر كلّه ذهباً فيستقيم المقيد
                    d["gold"] = reg_view
                from models import wo_moves as _wmn
                with db() as conn:
                    # الطقم يُنشأ بمكافئ 18 مهما كان عيار الإدخال
                    if direct_sale and _wmn.numeric():
                        # 5.12.100: الخزنة بالأرقام — رقمٌ غير موجود يُباع
                        # بلا رصيدٍ افتتاحي: يخرج وزنه من الخزنة وحده
                        # (ولو صارت سالبة)، وبطاقته تحفظ وزنه
                        wo = inventory.create_return_stub(
                            conn, no, kv.store(d["gold"], k),
                            kv.store(d["small"], k), kv.store(d["big"], k),
                            d["rate"], kv.rate_store(d["wage"] or 0, k),
                            self.user["username"],
                            notes=inventory.NUMERIC_SALE_NOTE)
                    elif direct_sale:
                        wo = inventory.create_direct_stock(
                            conn, no, kv.store(d["gold"], k),
                            kv.store(d["small"], k), kv.store(d["big"], k),
                            d["rate"], kv.rate_store(d["wage"] or 0, k),
                            dstr(self.date), self.user["username"])
                    else:
                        wo = inventory.create_return_stub(
                            conn, no, kv.store(d["gold"], k),
                            kv.store(d["small"], k), kv.store(d["big"], k),
                            d["rate"], kv.rate_store(d["wage"] or 0, k),
                            self.user["username"], **self._stub_note())
                self._wo = wo
            if not wo:
                old = self._old_year_row(no) if is_sale else None
                if old:
                    raise ValueError(
                        f"الباركود {no} محفوظٌ من سنة {old['db_year']} ولم"
                        " يدخل هذه السنة بعد — أدخله أولاً من «الأرصدة"
                        " الافتتاحية» برقمه (تظهر بياناته وحدها) ثم بِعه.")
                raise ValueError(
                    f"لا يوجد طقم بالباركود {no}"
                    + (" — تحقق من الرقم: لا يُرجع للمورد إلا ما هو في"
                       " الخزنة" if is_sale and self.TRADE == "purchase" else
                       " — تحقق من الرقم أو أدخله من شاشة التوريد"
                       if is_sale else ""))

            if wo["is_bulk"]:
                # الرصيد والمقارنة بعيار السطر معاً — مقارنة رقمٍ
                # معروضٍ برقمٍ مخزَّنٍ تُنذر خطأً حيث لا خطأ.
                avail = kv.g(wo["registered_weight"], k)
                weight = reg_view
                if weight <= 0:
                    dlg = BulkWeightDialog(self, avail, is_sale,
                                           wo["work_order_no"], karat=k,
                                           buy=self._is_buy())
                    if dlg.exec_() != QtWidgets.QDialog.Accepted:
                        return
                    weight = dlg.value()
                if weight <= 0:
                    raise ValueError("أدخل وزناً أكبر من صفر")
                # الرقم التجميعي يقبل التجاوز (يصير رصيده سالباً)،
                # لكن ننبّه المستخدم فلا يمرّ خطأ إدخال بلا انتباه.
                if is_sale and weight > avail + 0.001:
                    if not ask(self,
                               f"الوزن المطلوب {_nf.f2(weight)} "
                               f"{kv.unit(k)} يتجاوز المتاح "
                               f"{_nf.f2(avail)} {kv.unit(k)} في الرقم "
                               f"التجميعي.\n\nسيصبح رصيده سالباً "
                               f"({_nf.f2(avail - weight)} "
                               f"{kv.unit(k)}).\n\nالمتابعة؟"):
                        return
                parts = {"gold": weight, "small": 0.0, "big": 0.0,
                         "after": 0.0, "standing": weight}
            else:
                # حالة الطقم تُشترط عند **إنشاء** فاتورة جديدة فقط.
                # أما تعديل فاتورة قائمة فتصحيح لمستند سابق: حالة
                # الطقم اليوم نتيجة آخر حركة له — وقد تكون حركةً بعد
                # هذه الفاتورة — و`update_invoice` لا يمسّ المخزون إلا
                # إن كانت هذه الفاتورة آخر حركة فعلاً.
                # 4.82: بالوزن لا بالحالة — يُباع ما بقي منه في الخزنة
                # ولو بِيع جزءٌ قبله، ويُرتجع ما خرج منه ولو بقي جزءٌ فيها
                from models import wo_moves as _wm
                with db(readonly=True) as conn:
                    _st = _wm.state(conn, wo)
                part = _st["rem"] if is_sale else _st["out"]
                # 5.12.100: «محلات»/«عميل» — الخزنة بالأرقام: يُباع ويُشترى
                # أيّاً كانت حالته، بوزنه المحفوظ أو بما يُكتب
                if self.editing_id is None and part <= _wm.EPS \
                        and not _wm.numeric():
                    raise ValueError(
                        f"الطقم {no} " + self._state_refusal(is_sale))
                if any(i["wo"]["id"] == wo["id"] for i in self.items):
                    raise ValueError("الطقم مضاف مسبقاً للفاتورة")
                weight = reg_view if reg_view > 0 else kv.g(
                    part if part > _wm.EPS else wo["registered_weight"], k)
                ex = self._reg_exact
                if ex and ex[0] == wo["id"] and reg_view > 0 \
                        and abs(reg_view - kv.g(ex[1], k)) <= 0.0051:
                    weight = kv.g(ex[1], k)    # المقترح كما هو: بدقّته
                parts = {"gold": self.line_gold.value(),
                         "small": self.line_small.value(),
                         "big": self.line_big.value(),
                         "after": self.line_after.value(),
                         "standing": (self.line_standing.value()
                                      or weight)}
                if parts["gold"] <= 0 and parts["small"] <= 0 \
                        and parts["big"] <= 0:
                    parts = None      # فارغٌ ⇒ تُقرأ من البطاقة

            # الأجر: قيمة الحقل إن أُدخلت، وإلا أجر الطقم الافتراضي.
            # كلاهما بعيار السطر — والتحويل عند الحفظ وحده.
            wage = self.line_wage.value()
            # 4.95: الصفر المكتوب (أو المسجّل) أجرٌ صفر — لا فراغ يُقترح له
            if wage <= 0 and not self.line_wage.explicit_zero:
                wage = kv.rate(
                    kv.rate_store(self._agreed_wage) if self._agreed_wage > 0
                    else (wo["wage_per_gram"] or 0.0), k)
            self._wage_hint(kv.rate(kv.rate_store(wage, k)))
            # ربط الطقم بالموديل المكتوب إن لم يكن له موديل
            self._apply_model(wo)
            with db() as conn:
                wo = inventory.get_wo_by_no(conn, wo["work_order_no"]) or wo
            # الماس: المكتوب في سطر الإدخال إن نُسخت إليه بطاقة هذا الطقم
            # (وقد يُعدَّل يدوياً)، وإلا ماس بطاقته بنسبة الوزن
            _same = (self._wo is not None and not wo["is_bulk"]
                     and self._wo["work_order_no"] == wo["work_order_no"])
            dia = (self.line_diamond.value() if _same or parts is not None
                   and self.line_diamond.value() > 0 else None)
            self.items.append(self._item_from_wo(
                wo, weight, wage, k, parts=parts, diamond=dia,
                pieces=self.line_pieces.value()))
            if self.__dict__.get("_line_photo"):
                self.items[-1]["photo"] = self._line_photo
            self._clear_entry()
            self.barcode.setFocus()      # العودة للباركود مباشرة
            self.render_items()
            self._order_notice()
            return True
        except Exception as e:
            err(self, e)
            return False

    # ══ 5.12.133: كلام المشتريات غير كلام المبيعات ══
    def _is_buy(self):
        """فاتورة مشتريات: طقمٌ يدخل من مورد — لا مرتجعٌ يعود."""
        return self.TRADE == "purchase" and self._is_return()

    def _stub_note(self):
        return {"notes": inventory.PURCHASE_NOTE} if self._is_buy() else {}

    def _state_refusal(self, is_sale):
        if self.TRADE == "purchase":
            return ("ليس في الخزنة — لا يُرجع للمورد إلا ما هو فيها"
                    if is_sale else
                    "في الخزنة أصلاً — لا يُشترى ما هو فيها")
        return "حالته لا تسمح: " + (
            "خرج بوزنه كله — لا باقي منه في الخزنة يُباع" if is_sale else
            "لا شيء منه خارجٌ عند الجهات يُرتجع")

    @staticmethod
    def _disc_done_line(res):
        """الخصم في رسالة الترحيل: الصافي هو ما على الطرف (أو له) فعلاً."""
        dc, dg = res.get("disc_cash") or 0, res.get("disc_gold") or 0
        out = ""
        if dc:
            out += (f"بعد الخصم {_nf.f2(dc)}: "
                    f"{_nf.f2(res['grand_total'] - dc)} ريال\n")
        if dg:
            out += f"خصم وزني: {_nf.f2(kv.g(dg))} {kv.unit()}\n"
        return out

    def _forget_cards(self, wids):
        """بطاقة طقمٍ جديد أنشأها سطرٌ حُذف قبل ترحيله تُطوى كأنها لم تكن —
        فلا يبقى «طقمٌ خارج الخزنة» لم يوجد، ويُعاد إدخال الباركود بوزنه
        الصحيح. وما له فاتورةٌ أو معلّقةٌ لا يُمسّ."""
        keep = {i["wo"]["id"] for i in self.items if i.get("wo")}
        wids = [w for w in wids if w and w not in keep]
        if not wids:
            return
        try:
            with db() as conn:
                inventory.retire_weight_stubs(conn, wids,
                                              self.user["username"])
        except Exception:                          # noqa: BLE001
            pass          # تنظيفٌ لا يعطّل الحذف

    @staticmethod
    def _card_ids(items):
        return [i["wo"]["id"] for i in items
                if i.get("wo") and not i.get("wage_only")]

    def _order_notice(self):
        """السطر المضاف الآن موديلٌ طلبه عميل؟ شريطٌ أصفر بأسماء من طلبه
        (5.12.97). وما سبقه من الموديل نفسه في هذه الفاتورة لعميلها يُحسب
        له، فلا يُنبَّه عمّا صار في يده."""
        from ui.widgets import order_notice
        fresh = [x["wo"]["model_no"] for x in self.items
                 if not x.get("wage_only") and not x.get("item_id")]
        order_notice.added(
            self, fresh.pop() if fresh else "", self.customer.currentData(),
            fresh, self.TRADE == "sale" and self.kind.currentData() == "sale")

    # ══ سطر الذهب بالوزن بلا باركود (5.12.53) ══
    @staticmethod
    def _is_weight_item(it):
        """سطرٌ بالوزن وحده — جديدٌ لم يُرحَّل، أو محفوظٌ ببطاقته الداخلية."""
        if not it or it.get("wage_only"):
            return False
        return bool(it.get("weight_line")) or inventory.is_weight_wo(
            it.get("wo"))

    def _wo_label(self, it):
        """ما يُعرض في خانة الباركود: «بالوزن» لسطر الوزن، والرقم لغيره."""
        if self._is_weight_item(it):
            return inventory.WEIGHT_SHOWN
        wo = it.get("wo") or {}
        return inventory.shown_no(wo["work_order_no"] if wo else "")

    def _weight_card(self, weight, parts, k, model=""):
        """بطاقةٌ مؤقتة لسطر الوزن في السلّة — بلا أي كتابةٍ في الدفتر."""
        st = {key: kv.store(float(parts.get(key) or 0), k)
              for key in ("gold", "small", "big", "after", "standing")}
        return {"id": None, "work_order_no": "", "model_no": model or "",
                "is_bulk": 0, "is_service": 0, "status": "",
                "gold_weight": st["gold"], "small_stones": st["small"],
                "big_stones": st["big"], "stones_after_discount": st["after"],
                "standing_gold": st["standing"],
                "registered_weight": kv.store(float(weight or 0), k),
                "discount_rate": float(self._rate), "wage_per_gram": 0.0,
                "diamond_weight": 0.0}

    def _weight_item(self, weight, wage, k, parts, model="", diamond=0.0,
                     item_id=None, pieces=None):
        it = self._item_from_wo(self._weight_card(weight, parts, k, model),
                                weight, wage, k, item_id=item_id,
                                parts=dict(parts), diamond=diamond,
                                pieces=pieces)
        it["weight_line"] = True
        return it

    def _add_weight_line(self):
        """«+ إضافة سطر» بباركودٍ فارغ ووزنٍ مكتوب («عميل»/«محلات»).

        الوزن المقيد يُحسب من المكوّنات المكتوبة (الذهب · الفصوص · الأحجار)،
        وإن لم يُكتب إلا «الوزن المقيد» فهو كلّه ذهب. ولا يُكتب في الدفتر
        شيءٌ حتى الترحيل — فسطرٌ يُحذف قبله لا يترك أثراً."""
        try:
            k = self._k()
            gold = self.line_gold.value()
            small = self.line_small.value()
            big = self.line_big.value()
            if gold + small + big <= 0:
                gold = self.line_reg.value()
            if gold <= 0:
                raise ValueError("أدخل وزن الذهب")
            after = gold_math.stones_after_discount(big, self._rate)
            weight = round(gold_math.registered_weight(
                gold, small, big, self._rate), 3)
            parts = {"gold": gold, "small": small, "big": big,
                     "after": after,
                     "standing": gold_math.standing_gold(gold, small, big)}
            wage = self.line_wage.value()
            if wage <= 0 and not self.line_wage.explicit_zero \
                    and self._agreed_wage > 0:
                wage = kv.rate(kv.rate_store(self._agreed_wage), k)
            self._wage_hint(kv.rate(kv.rate_store(wage, k)))
            model = self.model_no.currentText().strip()
            self.items.append(self._weight_item(
                weight, wage, k, parts, model=model,
                diamond=self.line_diamond.value(),
                pieces=self.line_pieces.value()))
            if self.__dict__.get("_line_photo"):
                self.items[-1]["photo"] = self._line_photo
            self._clear_entry()
            self.barcode.setFocus()
            self.render_items()
            self._order_notice()
            return True
        except Exception as e:
            err(self, e)
            return False

    def _post_weight_cards(self, conn, cart):
        """عند الترحيل — داخل معاملة الفاتورة: لكل سطرٍ بالوزن جديد بطاقته
        الداخلية (مفتاحٌ «⚖» لا يُعرض). البيع يُثبتها في المخزون بتاريخ
        الفاتورة ثم يُخرجها قيده؛ والمرتجع يُنشئها «مباعة» فيُدخلها قيده.
        يعيد {موضع السطر: البطاقة} لتُربط بالسلّة بعد نجاح الترحيل."""
        made = {}
        is_sale = self.kind.currentData() == "sale"
        for n, it in enumerate(self.items):
            if it.get("wage_only") or not it.get("weight_line") \
                    or it["wo"]["id"] is not None:
                continue
            k = int(it.get("karat") or kv.active())
            p = self._parts_of(it)
            rate = float(it["wo"].get("discount_rate", self._rate))
            gold, small, big = (kv.store(p["gold"], k),
                                kv.store(p["small"], k),
                                kv.store(p["big"], k))
            no = inventory.next_weight_label(conn)
            from models import wo_moves as _wmn
            if is_sale and _wmn.numeric():
                # 5.12.100: الخزنة بالأرقام — يخرج وزنه منها وحده (ولو صارت
                # سالبة)، بلا رصيدٍ افتتاحي يسبقه
                wo = inventory.create_return_stub(
                    conn, no, gold, small, big, rate,
                    self._wage_store(it), self.user["username"],
                    notes=inventory.NUMERIC_SALE_NOTE)
            elif is_sale:
                wo = inventory.create_direct_stock(
                    conn, no, gold, small, big, rate,
                    self._wage_store(it), dstr(self.date),
                    self.user["username"])
            else:
                wo = inventory.create_return_stub(
                    conn, no, gold, small, big, rate,
                    self._wage_store(it), self.user["username"],
                    **self._stub_note())
            model = (it["wo"].get("model_no") or "").strip()
            if model:
                from models import models_catalog as mc
                mc.assign_model(conn, wo["id"], model, self.user["username"])
                wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                                  (wo["id"],)).fetchone()
            cart[n]["work_order_id"] = wo["id"]
            # الوزن المرحَّل = وزن بطاقته تماماً (لا فرق تقريبٍ بينهما)
            cart[n]["weight"] = float(wo["registered_weight"])
            made[n] = wo
        return made

    def _save_line_photos(self, invoice_id):
        from models import line_photos
        todo = [i for i in self.items if not i.get("wage_only")
                and (i.get("photo") or i.get("photo_removed"))]
        if not todo:
            return
        try:
            with db() as conn:
                for i in todo:
                    wid = i["wo"]["id"]
                    if i.get("photo"):
                        line_photos.attach(conn, invoice_id, wid, i["photo"],
                                           self.user["username"])
                    elif i.get("photo_removed"):
                        line_photos.remove(conn, invoice_id, wid)
        except Exception as e:                    # noqa: BLE001
            info(self, f"رُحِّلت الفاتورة، ولم تُحفظ صور بعض أسطرها:\n{e}",
                 "صور الأسطر")

    def _commit_spins(self):
        """ما كُتب في خانةٍ ولم يُعتمد بعد (عمليةٌ مثل 12+3، أو رقمٌ
        لم تُغادَر خانته) يُعتمد قبل قراءة السطر."""
        for w in (self.line_reg, self.line_standing, self.line_gold,
                  self.line_small, self.line_big, self.line_after,
                  self.line_wage, self.line_pieces):
            try:
                w.interpretText()
            except Exception:
                pass

    def add_wage_only(self):
        """زرّ «+ أجر فقط»: مبلغٌ وبيانٌ اختياري."""
        try:
            self._guard_wage_only()
        except Exception as e:
            err(self, e)
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("سطر أجر فقط")
        dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
        amt = mspin()
        amt.setDecimals(2)
        if self.line_wage.value() > 0 and not self.barcode.text().strip():
            amt.setValue(self.line_wage.value())
        note = kit.LineEdit()
        note.setPlaceholderText("مثلاً: تلميع · تعديل مقاس · أجرة سابقة")
        form = QtWidgets.QFormLayout()
        form.addRow("المبلغ (ريال):", amt)
        form.addRow("البيان:", note)
        hint = QtWidgets.QLabel(
            f"يُضاف إلى أجور {self.PARTY} وحدها — بلا ذهب ولا أثرٍ على"
            " المخزون."
            "\nوفي المرتجع يُردّ من أجوره.")
        hint.setObjectName("cardSub")
        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("إضافة")
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        v = QtWidgets.QVBoxLayout(dlg)
        v.addLayout(form)
        v.addWidget(hint)
        v.addWidget(bb)
        amt.setFocus()
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        amt.interpretText()
        self._append_wage_only(amt.value(), note.text().strip())

    def _guard_wage_only(self):
        cid = self.customer.currentData()
        if cid is not None and self._is_internal(cid):
            raise ValueError("سطر «أجر فقط» لا يصح في تحويلٍ داخلي —"
                             " لا أجور على خزينة التصنيع")

    def _append_wage_only(self, amount, note=""):
        try:
            self._guard_wage_only()
            amount = round(float(amount or 0), 2)
            if amount <= 0:
                raise ValueError("أدخل مبلغ الأجر")
            with db() as conn:
                swo = stock_home.service_wo(conn, self.user["username"])
            self.items.append(self._wage_item(swo, amount, note))
            self._clear_entry()
            self.barcode.setFocus()
            self.render_items()
            return True
        except Exception as e:
            err(self, e)
            return False

    @staticmethod
    def _wage_item(swo, amount, note="", item_id=None):
        return {"wo": swo, "wage_only": True, "amount": round(amount, 2),
                "note": note or "", "weight": 0.0, "wage": 0.0,
                "karat": kv.active(), "item_id": item_id,
                "gold": 0.0, "small": 0.0, "big": 0.0, "after": 0.0,
                "standing": 0.0}

    @staticmethod
    def _wage_store(it):
        """أجر جرام السطر بمكافئ 18 للقيد — بستّ منازل في كل عيار.

        `kv.rate_store` يقرّب عيار 18 إلى منزلتين، وهو ما يكتبه المستخدم
        فلا يضيع منه شيء. لكن الأجرة المقطوعة للقطعة (تُكتب في خانة
        «الأجرة (ريال)» — 4.59) تُقسَم على الوزن فتخرج بمنازل أكثر،
        وتقريبها إلى منزلتين يزيد الأجرة هللاتٍ أو ينقصها: 333 تصير 333.09.
        """
        k = int(it.get("karat") or kv.active())
        return round(float(it.get("wage") or 0) * kv.BASE / k, 6)

    @staticmethod
    def _wage_view(rate18, karat):
        """عكس `_wage_store`: الأجر المرحَّل بعيار السطر بلا تقريبٍ —
        فأجرةٌ مقطوعة تُفتح للتعديل وتُعاد كما رُحّلت لا تزيد هللة."""
        return round(float(rate18 or 0) * int(karat) / kv.BASE, 6)

    @staticmethod
    def _wages_of(it, internal=False):
        if internal:
            return 0.0
        if it.get("wage_only"):
            return float(it.get("amount") or 0)
        return gold_math.total_wages(it["wage"] or 0.0, it["weight"])

    def remove_item(self, row=None):
        """يحذف السطر — ويفكّ ربط الموديل الذي سُجّل في هذه الجلسة.

        **لماذا**: لو أخطأ المستخدم في رقم الموديل ثم حذف السطر
        ليعيده، يجب أن يعود الطقم بلا موديل فيُدخل الصحيح — لا أن
        يرث الخطأ. أما موديل كان مسجّلاً قبل الجلسة فيبقى كما هو.

        `row` يأتي من زرّ الصف نفسه؛ وبلا رقمٍ يعمل على المحدَّد
        (اختصار Delete).
        """
        r = self.items_table.currentRow() if row is None else int(row)
        if not (0 <= r < len(self.items)):
            return
        it = self.items.pop(r)
        try:
            wo = it.get("wo") or {}
            wid = wo["id"] if "id" in wo.keys() else None
            sess = getattr(self, "_session_models", {})
            if wid is not None and wid in sess:
                from models import models_catalog as mc
                with db() as conn:
                    mc.assign_model(conn, wid, sess.pop(wid),
                                    self.user["username"])
                self._reload_models()
        except Exception:
            pass          # الموديل وصفي: فشله لا يعطّل الحذف
        self._forget_cards(self._card_ids([it]))
        self.render_items()

    def edit_item(self, row=None):
        """يفتح السطر كاملاً للتصحيح — بنفس خانات سطر الإدخال.

        **لماذا الصفّ كلّه لا الوزن وحده**: الخطأ في الإدخال السريع
        لا يقع في خانةٍ بعينها. وفتحُ نافذةٍ لكل خانة يعني ثلاث
        نوافذ لتصحيح سطرٍ واحد — فصارت نافذةً واحدة فيها ما في
        السطر، تُفتح من زرّ السطر نفسه فلا تُخطئ صاحبها.

        والوزن المقيد («الوزن» في العادية) للطقم المفرد يبقى محروساً: تغييره يخالف بطاقة
        الطقم، فيُسأل عنه صراحةً قبل القبول.
        """
        r = self.items_table.currentRow() if row is None else int(row)
        if not (0 <= r < len(self.items)):
            err(self, "اختر سطراً من جدول البنود أولاً")
            return
        it = self.items[r]
        wo = it["wo"]
        if it.get("wage_only"):
            v, ok = QtWidgets.QInputDialog.getDouble(
                self, "تعديل سطر أجر فقط", "المبلغ (ريال):",
                float(it.get("amount") or 0), 0.01, 1e9, 2)
            if ok:
                n, ok2 = QtWidgets.QInputDialog.getText(
                    self, "تعديل سطر أجر فقط", "البيان:",
                    text=it.get("note") or "")
                it["amount"] = round(v, 2)
                if ok2:
                    it["note"] = n.strip()
                self.render_items()
            return
        k0 = int(it.get("karat") or kv.active())
        p = self._parts_of(it)
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle(f"تعديل السطر — {self._wo_label(it)}")
        dlg.setMinimumWidth(460)
        w_model = kit.LineEdit(
            ((wo["model_no"] if "model_no" in wo.keys() else "") or ""))
        w_karat = kit.ComboBox()
        for kk in config.KARATS:
            w_karat.addItem(f"عيار {kk}", kk)
        i = w_karat.findData(k0)
        if i >= 0:
            w_karat.setCurrentIndex(i)
        w_reg, w_stand = wspin(), wspin()
        w_gold, w_small, w_big, w_after = wspin(), wspin(), wspin(), wspin()
        w_wage = mspin()
        w_pcs = kit.SpinBox()
        w_pcs.setRange(1, 9999)
        w_pcs.setValue(max(1, int(it.get("pieces") or 1)))
        w_dia = wspin()
        w_dia.setValue(float(it.get("diamond") or 0))
        w_reg.setValue(float(it.get("weight") or 0))
        w_stand.setValue(p["standing"])
        w_gold.setValue(p["gold"])
        w_small.setValue(p["small"])
        w_big.setValue(p["big"])
        w_after.setValue(p["after"])
        w_wage.setValue(float(it.get("wage") or 0))
        # ══ 5.12.116: الخانات متّصلة كسطر الإدخال ══
        # كانت كل خانةٍ وحدها: يُغيَّر «الذهب» فيبقى «الوزن المقيد» — وهو
        # الذي يُحسب به الأجر ويُرحَّل — كما كان، فكأن التعديل لم يقع.
        rate = (max(0.0, min(1.0, 1.0 - p["after"] / p["big"]))
                if p["big"] > 0 else float(
                    (wo["discount_rate"] if "discount_rate" in wo.keys()
                     else None) or self._rate))
        self._link_parts(w_reg, w_stand, w_gold, w_small, w_big, w_after,
                         rate)
        shown = {w: w.value() for w in (w_reg, w_stand, w_gold, w_small,
                                        w_big, w_after)}

        def kept(w, exact):
            """الخانة منزلتان: ما لم يُغيَّر يبقى بدقّته لا مقرَّباً."""
            return (float(exact) if abs(w.value() - shown[w]) < 0.0005
                    else round(w.value(), 3))
        agreed = QtWidgets.QLabel(
            f"💠 المتفق عليه مع هذا {self.PARTY}: "
            f"{_nf.f2(self._agreed_wage)}"
            if self._agreed_wage > 0 else "")
        agreed.setObjectName("cardSub")

        f = QtWidgets.QFormLayout()
        if self.is_simple_kind():
            # 5.12.106: «عادية» — الباركود والعدد والوزن والعيار والأجر
            f.addRow("الباركود:", QtWidgets.QLabel(self._wo_label(it)))
            f.addRow("العدد:", w_pcs)
            f.addRow("الوزن:", w_reg)
            f.addRow("العيار:", w_karat)
            f.addRow("الأجر/جم:", w_wage)
            f.addRow(agreed)
            for _w in (w_model, w_stand, w_gold, w_small, w_big,
                       w_after, w_dia):
                _w.setParent(dlg)
                _w.hide()
        else:
            f.addRow("رقم الموديل:", w_model)
            f.addRow("الباركود:", QtWidgets.QLabel(self._wo_label(it)))
            f.addRow("العيار:", w_karat)
            f.addRow("الوزن المقيد:", w_reg)
            f.addRow("الوزن القائم:", w_stand)
            f.addRow("الذهب:", w_gold)
            f.addRow("الفصوص:", w_small)
            f.addRow("الأحجار:", w_big)
            f.addRow("الأحجار بعد الخصم:", w_after)
            f.addRow("💎 الماس (للعرض):", w_dia)
            f.addRow("الأجر/جم:", w_wage)
            f.addRow(agreed)
            w_pcs.setParent(dlg)
            w_pcs.hide()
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
        if self.is_simple_kind():
            it["pieces"] = w_pcs.value()
        k = int(w_karat.currentData() or k0)
        reg = round(w_reg.value(), 3)
        _w0 = float(it.get("weight") or 0)
        if k == k0 and abs(reg - _w0) <= 0.0051:
            reg = _w0     # لم يُغيَّر: يبقى بدقّته لا بمنزلتي الخانة
        if reg <= 0:
            err(self, f"{self._reg_word()} يجب أن يكون أكبر من صفر")
            return
        if self._is_weight_item(it):
            # 5.12.53: سطر الذهب بالوزن — لا بطاقة طقمٍ يُقاس عليها: الوزن
            # المقيد من مكوّناته، أو الذهب من الوزن إن لم يُغيَّر غيره
            return self._edit_weight_item(
                it, k, k0, reg, _w0, round(w_wage.value(), 2),
                {"gold": kept(w_gold, p["gold"]),
                 "small": kept(w_small, p["small"]),
                 "big": kept(w_big, p["big"])},
                round(w_dia.value(), 3), w_model.text().strip())
        # 4.82: وزنٌ أقل من المتاح = جزءٌ يبقى باقيه (في الخزنة للبيع، وعند
        # الجهة للمرتجع) — يُقال صراحةً؛ والأكثر منه يُسأل عنه
        if not wo["is_bulk"]:
            _rem = None
            from models import wo_moves as _wmn
            _num = _wmn.numeric()
            try:
                from models import wo_moves as _wm
                with db(readonly=True) as conn:
                    _st = _wm.state(conn, wo)
                _rem = _st["rem"]
                avail = (_st["rem"] if self.kind.currentData() == "sale"
                         else _st["out"]) or _st["full"]
                if self.editing_id is not None:
                    # 5.12.133: وما في هذه الفاتورة نفسها منه يعود قبل أن
                    # يُحسب — كان «المتاح» ينقصه فيُسأل عن وزنٍ موجود
                    with db(readonly=True) as conn:
                        own = float(conn.execute(
                            "SELECT COALESCE(SUM(registered_weight),0) FROM"
                            " invoice_items WHERE invoice_id=? AND"
                            " work_order_id=?", (self.editing_id, wo["id"])
                            ).fetchone()[0] or 0)
                        if own and _wm.is_last(conn, wo["id"],
                                               self.editing_id):
                            avail = own + (_st["rem"] if self.kind.currentData()
                                           == "sale" else _st["out"])
                    avail = max(avail, float(it.get("weight_store") or 0),
                                kv.store(float(it.get("weight") or 0), k0))
            except Exception:
                avail = float(wo["registered_weight"] or 0)
            new18 = kv.store(reg, k)
            if self.kind.currentData() == "sale_return":
                # 5.12.133: طقمٌ جديد بدأ بهذه الفاتورة — وزنه ما يُكتب هنا،
                # فلا «متاح» يُقاس عليه ولا باقٍ عند أحد
                try:
                    with db(readonly=True) as conn:
                        if _wmn.opens_with(conn, wo, self.editing_id):
                            avail = new18
                except Exception:                  # noqa: BLE001
                    pass
            # 5.12.100: الخزنة بالأرقام («محلات»/«عميل») — يُباع بالوزن
            # المكتوب كما هو بلا سؤالٍ عن المتاح
            if _rem is not None and _num:
                pass
            elif new18 > avail + 0.001:
                if not ask(self,
                           f"الطقم {wo['work_order_no']} المتاح منه"
                           f" {_nf.f2(kv.g(avail, k))} {kv.unit(k)}، وأنت تكتب"
                           f" {_nf.f2(reg)}.\n\nالمتابعة على أي حال؟"):
                    return
            elif new18 < avail - 0.001:
                where = (("في الخزنة" if self.TRADE == "purchase" else
                          "في الخزنة ويُباع لاحقاً")
                         if self.kind.currentData() == "sale"
                         else "خارج الخزنة" if self.TRADE == "purchase"
                         else "عند الجهة")
                info(self, f"يبقى من الطقم {wo['work_order_no']}"
                           f" {_nf.f2(kv.g(avail - new18, k))} {kv.unit(k)}"
                           f" {where}.")
        # الأجر الدقيق (أجرةٌ مقطوعة قُسمت على الوزن) يبقى كما هو ما لم
        # يُغيَّر رقمه الظاهر أو عياره — فحفظ النافذة بلا تغييرٍ لا يقرّبه
        wage = round(w_wage.value(), 2)
        if k == k0 and reg == _w0 and \
                abs(wage - round(float(it.get("wage") or 0), 2)) < 0.005:
            wage = float(it.get("wage") or 0)
        it.update({"karat": k, "weight": reg,
                   "wage": wage,
                   "diamond": round(w_dia.value(), 3),
                   "gold": kept(w_gold, p["gold"]),
                   "small": kept(w_small, p["small"]),
                   "big": kept(w_big, p["big"]),
                   "after": kept(w_after, p["after"]),
                   "standing": kept(w_stand, p["standing"]) or reg})
        typed = w_model.text().strip()
        cur_model = ((wo["model_no"] if "model_no" in wo.keys() else "")
                     or "").strip()
        if typed and typed != cur_model:
            try:
                from models import models_catalog as mc
                with db() as conn:
                    mc.assign_model(conn, wo["id"], typed,
                                    self.user["username"])
                    it["wo"] = inventory.get_wo_by_no(
                        conn, wo["work_order_no"]) or wo
                self._remember_model_change(wo, cur_model)
                self._reload_models()
            except Exception:
                pass      # الموديل وصفي: فشله لا يُبطل تصحيح الأوزان
        self._wage_hint(kv.rate(kv.rate_store(it["wage"], k)))
        self.render_items()

    @staticmethod
    def _link_parts(reg, stand, gold, small, big, after, rate):
        """يصل خانات الوزن الست في نافذة التعديل (5.12.116).

        المقيد = الذهب + الفصوص + الأحجار بعد الخصم، والقائم = الذهب +
        الفصوص + الأحجار. فتغيير أي مكوّنٍ يغيّر الوزنين، وكتابة «الوزن
        المقيد» نفسه يتبعها الذهب (الفصوص والأحجار كما هي)."""
        st = {"on": False, "rate": float(rate)}

        def run(fn):
            def go(*_):
                if st["on"]:
                    return
                st["on"] = True
                try:
                    fn()
                finally:
                    st["on"] = False
            return go

        def totals():
            stand.setValue(gold_math.standing_gold(
                gold.value(), small.value(), big.value()))
            reg.setValue(round(gold.value() + small.value()
                               + after.value(), 3))

        def by_big():
            after.setValue(gold_math.stones_after_discount(
                big.value(), st["rate"]))
            totals()

        def by_after():
            if big.value() > 0:
                st["rate"] = max(0.0, min(
                    1.0, 1.0 - after.value() / big.value()))
            totals()

        def by_reg():
            g = round(reg.value() - small.value() - after.value(), 3)
            if g > 0:
                gold.setValue(g)
                stand.setValue(gold_math.standing_gold(
                    g, small.value(), big.value()))

        gold.valueChanged.connect(run(totals))
        small.valueChanged.connect(run(totals))
        big.valueChanged.connect(run(by_big))
        after.valueChanged.connect(run(by_after))
        reg.valueChanged.connect(run(by_reg))

    def _edit_weight_item(self, it, k, k0, reg, w0, wage, parts, dia,
                          model):
        """تصحيح سطرٍ بالوزن من نافذة التعديل (5.12.53).

        سطرٌ محفوظ تغيّر وزنه أو عياره يصير سطراً جديداً (بطاقةً جديدة
        عند الترحيل)، وبطاقته القديمة تُطوى بعد الترحيل — فلا يبقى منها
        ذهبٌ مخفي. وتغيير الأجر أو الموديل وحده لا يمسّ بطاقته."""
        p0 = self._parts_of(it)
        rate = float((it["wo"]["discount_rate"]
                      if "discount_rate" in it["wo"].keys() else None)
                     or self._rate)
        g, sm, bg = parts["gold"], parts["small"], parts["big"]
        changed = any(abs(parts[key] - float(p0.get(key) or 0)) > 0.0005
                      for key in ("gold", "small", "big"))
        if not changed and abs(reg - w0) > 0.0005:
            g = round(reg - sm - gold_math.stones_after_discount(bg, rate), 3)
        if g <= 0:
            err(self, "وزن الذهب يجب أن يكون أكبر من صفر")
            return
        reg = round(gold_math.registered_weight(g, sm, bg, rate), 3)
        if k == k0 and abs(reg - w0) <= 0.0005:
            reg = w0
        if k == k0 and reg == w0 and \
                abs(wage - round(float(it.get("wage") or 0), 2)) < 0.005:
            wage = float(it.get("wage") or 0)
        new_parts = {"gold": g, "small": sm, "big": bg,
                     "after": gold_math.stones_after_discount(bg, rate),
                     "standing": gold_math.standing_gold(g, sm, bg)}
        saved = it["wo"]["id"] is not None
        cur_model = ((it["wo"]["model_no"] if "model_no" in it["wo"].keys()
                      else "") or "").strip()
        weight_moved = k != k0 or reg != w0 or changed
        if not saved or weight_moved:
            # جديدٌ لم يُرحَّل، أو محفوظٌ تغيّر وزنه: بطاقةٌ مؤقتة جديدة
            new = self._weight_item(reg, wage, k, new_parts,
                                    model=model or cur_model, diamond=dia,
                                    pieces=it.get("pieces"))
            for key in ("photo", "photo_removed"):
                if it.get(key):
                    new[key] = it[key]
            it.clear()
            it.update(new)
        else:
            it.update({"wage": wage, "diamond": dia, **new_parts})
            if model and model != cur_model:
                try:
                    from models import models_catalog as mc
                    with db() as conn:
                        mc.assign_model(conn, it["wo"]["id"], model,
                                        self.user["username"])
                        it["wo"] = conn.execute(
                            "SELECT * FROM work_orders WHERE id=?",
                            (it["wo"]["id"],)).fetchone() or it["wo"]
                except Exception:
                    pass
        self._wage_hint(kv.rate(kv.rate_store(it["wage"], k)))
        self.render_items()

    def _remember_model_change(self, wo, before):
        """يسجّل أن الموديل رُبط في هذه الجلسة — ليُفكّ عند الحذف."""
        try:
            self._session_models = getattr(self, "_session_models", {})
            self._session_models[wo["id"]] = before or ""
        except Exception:
            pass

    def _apply_model(self, wo):
        """يربط الطقم بالموديل المكتوب إن لم يكن له موديل.

        **الطبيعة**: الموديل تصنيف وصفي لا مالي — ربطه أو تغييره لا
        يمسّ أي رصيد. يُسجَّل مرة ويبقى مع الطقم، إلا أن يُغيَّر صراحةً.
        """
        try:
            typed = self.model_no.currentText().strip()
            if not typed:
                return
            if wo["is_bulk"] or inventory.is_bulk_no(wo["work_order_no"]):
                return            # «ايطاليات» ثابت للرقم التجميعي (5.1.8)
            cur = (wo["model_no"] if "model_no" in wo.keys() else "") or ""
            if cur.strip() == typed:
                return
            from models import models_catalog as mc
            with db() as conn:
                mc.assign_model(conn, wo["id"], typed,
                                self.user["username"])
            # نحفظ الموديل السابق ليُستعاد إن حُذف السطر
            self._remember_model_change(wo, cur)
            self._reload_models()
        except Exception:
            pass          # الموديل وصفي: فشله لا يوقف البيع

    def _reload_models(self):
        """يحدّث قائمة اقتراح الموديلات."""
        try:
            from models import models_catalog as mc
            with db() as conn:
                names = mc.model_names(conn)
            cur = self.model_no.currentText()
            self.model_no.clear()
            self.model_no.addItems(names)
            self.model_no.setCurrentText(cur)
        except Exception:
            pass

    def _model_clicked(self, row, col):
        """النقر على خانة الموديل يفتح صورته المحفوظة.

        من يبيع أو يرتجع يحتاج التأكد من شكل الموديل، وكان ذلك يتطلب
        ترك الشاشة والبحث في دليل الموديلات. الصورة وصفية بحتة بلا أي
        أثر محاسبي، فعرضها هنا لا يمسّ شيئاً.
        """
        if col in self.WAGE_COLS:
            # بعد لحظة: خانةٌ أخرى كانت مفتوحة تُعتمد ويُعاد رسم الجدول
            # أولاً، ثم تُفتح هذه على البيانات الجديدة
            QtCore.QTimer.singleShot(
                0, lambda: self.start_wage_edit(row, col))
            return
        if col not in (1, self.C_PIC):    # الموديل وصورته بعد عمود الأزرار
            return
        if not (0 <= row < len(self.items)) or \
                self.items[row].get("wage_only"):
            return
        it = self.items[row]
        wo = it["wo"]
        mn = ((wo["model_no"] if "model_no" in wo.keys() else "") or "")\
            .strip()
        try:
            from models import models_catalog as mc
            # 5.12.52: موديلٌ بلا صورة ← تُضاف إلى الدليل من هنا؛ وسطرٌ
            # بلا موديل (أو موديله بلا صورة وللسطر صورته) ← صورة السطر
            if mn and (mc.image_path(mn) is not None
                       or not it.get("photo")):
                if view_or_add_model_image(self, mn, self.user["username"]):
                    self._fill_pics()
                return
            new = self._line_photo_dialog(it.get("photo"))
            if new is False:
                return
            if new is None:
                it.pop("photo", None)
                it["photo_removed"] = True
            else:
                it["photo"] = new
                it.pop("photo_removed", None)
            self._fill_pics()
        except Exception as e:
            info(self, str(e), "الصورة")

    # ══ الأجر في خانته (4.59) ══
    def _wage_editable(self, row, col):
        """تُكتب الخانة في مكانها؟ أسطر البنود وحدها — لا صفّ الإجمالي،
        ولا شيء في التحويل الداخلي (بلا أجور). وسطر «أجر فقط» خانته
        المبلغ، والأجرة الكلية لسطرٍ بلا وزنٍ لا تُقسَم على شيء."""
        if col not in self.WAGE_COLS or not (0 <= row < len(self.items)):
            return False
        cid = self.customer.currentData()
        if cid is not None and self._is_internal(cid):
            return False
        it = self.items[row]
        if it.get("wage_only"):
            return col == self.C_AMOUNT
        return col == self.C_WAGE or float(it.get("weight") or 0) > 0

    def _inline_value(self, row, col):
        if not (0 <= row < len(self.items)):
            return 0.0
        it = self.items[row]
        if it.get("wage_only"):
            return float(it.get("amount") or 0)
        if col == self.C_WAGE:
            return round(float(it.get("wage") or 0), 2)
        return gold_math.total_wages(float(it.get("wage") or 0),
                                     float(it.get("weight") or 0))

    def _set_inline_wage(self, row, col, val):
        """يكتب ما أُدخل في بيانات السطر — ويعيد هل تغيّر شيء.

        الأجر/جم يُحفظ كما كُتب. والأجرة الكلية (ريال) تُقسَم على الوزن
        المقيد بستّ منازل — فأجرةٌ مقطوعة للقطعة تبقى هي هي في الفاتورة
        ولا تزيد هللةً ولا تنقصها بالتقريب.
        """
        if not self._wage_editable(row, col):
            return False
        it = self.items[row]
        val = round(max(0.0, float(val or 0)), 2)
        if abs(val - self._inline_value(row, col)) < 0.005:
            return False
        if it.get("wage_only"):
            if val <= 0:
                return False     # سطر أجرٍ بلا مبلغ يُحذف بزرّه لا يُصفَّر
            it["amount"] = val
        elif col == self.C_WAGE:
            it["wage"] = val
        else:
            it["wage"] = round(val / float(it["weight"]), 6)
        return True

    def _after_inline_wage(self, row, col, move=0, changed=True):
        if changed:
            it = self.items[row] if 0 <= row < len(self.items) else None
            if it is not None and not it.get("wage_only"):
                k = int(it.get("karat") or kv.active())
                self._wage_hint(kv.rate(kv.rate_store(it["wage"], k)))
            self.render_items()
        if move:
            nxt = self._next_wage_row(row, col, move)
            if nxt is not None:
                self.start_wage_edit(nxt, col)
                return
            if move > 0:
                # بعد آخر سطر: إلى الباركود لطقمٍ تالٍ — Enter يمضي
                # إلى الأمام في الشاشة كلها
                self._focus(self.barcode)
                return
        if 0 <= row < len(self.items):
            self.items_table.setCurrentCell(row, col)
        self.items_table.setFocus()

    def _next_wage_row(self, row, col, step):
        r = row + step
        while 0 <= r < len(self.items):
            if self._wage_editable(r, col):
                return r
            r += step
        return None

    def start_wage_edit(self, row, col=None):
        """يفتح خانة أجر السطر للكتابة في مكانها."""
        col = self.C_WAGE if col is None else col
        if 0 <= row < len(self.items) and self.items[row].get("wage_only"):
            col = self.C_AMOUNT          # سطر «أجر فقط»: مبلغه هو أجره
        if not self._wage_editable(row, col):
            return False
        item = self.items_table.item(row, col)
        if item is None:
            return False
        self.items_table.setCurrentCell(row, col)
        self.items_table.scrollToItem(item)
        self.items_table.setFocus()
        self.items_table.editItem(item)
        return True

    def _wage_menu(self, pos):
        """أفعال الأجر في قائمة الزر الأيمن على سطرٍ من البنود."""
        idx = self.items_table.indexAt(pos)
        r = idx.row() if idx.isValid() else -1
        if not (0 <= r < len(self.items)):
            return []
        cid = self.customer.currentData()
        if cid is not None and self._is_internal(cid):
            return []
        it = self.items[r]
        sets = [i for i in self.items if not i.get("wage_only")]
        out = [("✎ تعديل الأجر في خانته",
                lambda: self.start_wage_edit(r, idx.column()
                                             if idx.column() in
                                             self.WAGE_COLS else None))]
        if not it.get("wage_only") and len(sets) > 1:
            k = int(it.get("karat") or kv.active())
            w = float(it.get("wage") or 0)
            out.append((f"⇊ أجر هذا السطر ({_nf.f2(w)}/جم {k}) لكل الأطقم",
                        lambda: self.apply_wage_all(w, k)))
        if self._agreed_wage > 0 and sets:
            a = self._agreed_wage
            out.append((f"💠 الأجرة المتفق عليها ({_nf.f2(a)}) لكل الأطقم",
                        lambda: self.apply_wage_all(a, kv.active())))
        return out

    def apply_wage_all(self, wage, karat):
        """أجرٌ واحد لكل أطقم الفاتورة — بمكافئه في عيار كل سطر.

        الأجر/جم بعيارٍ يقابله في غيره أجرٌ يُبقي الأجرة نفسها لذهبٍ واحد
        (`kv.rate`): 18 ريالاً لجرام 18 هي 21 لجرام 21. وأسطر «أجر فقط»
        لا تُمسّ.
        """
        self._wage_delegate.flush()
        karat = int(karat or kv.active())
        n = 0
        for it in self.items:
            if it.get("wage_only"):
                continue
            k = int(it.get("karat") or kv.active())
            it["wage"] = (round(float(wage), 6) if k == karat
                          else round(float(wage) * k / karat, 6))
            n += 1
        if n:
            self._wage_hint(kv.rate(kv.rate_store(wage, karat)))
            self.render_items()
        return n

    def _mark_wage_cells(self):
        """خانات الأجر القابلة للكتابة بلونٍ ذهبي خفيف — وما سواها لا
        يُكتب (فالكتابة والخانة محدّدة لا تفتح إلا الأجر)."""
        tint = QtGui.QColor(201, 162, 39, 46)
        if theme.clear() and not theme.is_dark():
            tint = QtGui.QColor(theme.CLEAR["goldSoft"])    # 5.12.149
        tip = ("انقر لتعديل الأجر هنا — Enter يحفظ وينزل للسطر التالي،"
               " وEsc يتراجع")
        t = self.items_table
        for r in range(t.rowCount()):
            for c in range(t.columnCount()):
                x = t.item(r, c)
                if x is None:
                    continue
                if self._wage_editable(r, c):
                    x.setFlags(x.flags() | QtCore.Qt.ItemIsEditable)
                    x.setBackground(tint)
                    x.setToolTip(tip)
                else:
                    x.setFlags(x.flags() & ~QtCore.Qt.ItemIsEditable)

    # ══════════════════════════════════════════════════════════════
    #  العرض والحساب
    # ══════════════════════════════════════════════════════════════

    def render_items(self):
        n, self._n_shown = getattr(self, "_n_shown", 0), len(self.items)
        if self._n_shown > n:
            self.strip.shine.go()        # لمعةٌ واحدة: سُجّل طقمٌ في الشريط
        cid = self.customer.currentData()
        internal = cid is not None and self._is_internal(cid)
        rows = []
        t = {"reg": 0.0, "standing": 0.0, "gold": 0.0, "small": 0.0,
             "big": 0.0, "after": 0.0, "wages": 0.0, "diamond": 0.0,
             "pcs": 0}
        n_sets = 0
        n_wt = 0
        for it in self.items:
            wo = it["wo"]
            if self._is_weight_item(it):
                n_wt += 1
            if it.get("wage_only"):
                amt = 0.0 if internal else float(it.get("amount") or 0)
                rows.append(("", "—", "", "أجر فقط" + (
                    f" — {it['note']}" if it.get("note") else ""),
                    "—", "—", "", "—", "", "", "", "", "", "", "—", amt))
                t["wages"] += amt
                continue
            n_sets += 1
            k = int(it.get("karat") or kv.active())
            wage = 0.0 if internal else (it["wage"] or 0.0)
            weight = float(it.get("weight") or 0)
            p = self._parts_of(it)
            mn = (wo["model_no"] if "model_no" in wo.keys() else "") or "—"
            wages = gold_math.total_wages(wage, weight)
            pcs = int(it.get("pieces") or 0)
            t["pcs"] += pcs
            rows.append(("", mn, "", self._wo_label(it), pcs or "—",
                         f"عيار {k}", weight, f"عيار {k}",
                         p["standing"], p["gold"], p["small"], p["big"],
                         p["after"], float(it.get("diamond") or 0),
                         wage, wages))
            t["diamond"] += float(it.get("diamond") or 0)
            # الإجماليات تُجمع بمكافئ 18 لا بأرقام الشاشة: أسطرٌ
            # بأعيرةٍ مختلفة لا يصحّ جمعها كما تُعرض.
            t["reg"] += kv.store(weight, k)
            for key in ("standing", "gold", "small", "big", "after"):
                t[key] += kv.store(p[key], k)
            t["wages"] += wages
        if hasattr(self, "sets_count"):
            self.sets_count.setText(
                f"عدد الأطقم: {n_sets - n_wt}"
                + (f" · بالوزن: {n_wt}" if n_wt else ""))
        if rows:
            u = kv.active()
            n_w = len(self.items) - n_sets
            # 5.12.53: سطر الذهب بالوزن ليس طقماً — يُعدّ وحده
            rows.append(("", "الإجمالي", "",
                         (f"{n_sets - n_wt} طقم" if n_sets - n_wt or not n_wt
                          else "")
                         + (f" + {n_wt} بالوزن" if n_wt and n_sets - n_wt
                            else (f"{n_wt} بالوزن" if n_wt else ""))
                         + (f" + {n_w} أجر" if n_w else ""),
                         t["pcs"] or "—",
                         f"عيار {u}", round(kv.g(t['reg']), 3), f"عيار {u}",
                         round(kv.g(t["standing"]), 3),
                         round(kv.g(t["gold"]), 3),
                         round(kv.g(t["small"]), 3),
                         round(kv.g(t["big"]), 3),
                         round(kv.g(t["after"]), 3),
                         round(t["diamond"], 3), "—",
                         round(t["wages"], 2)))
        fill(self.items_table, self.COLS, rows)
        two_line_header(self.items_table,
                        ["الوزن" if h == "الوزن المقيد"
                         and self.is_simple_kind()
                         else self.HEAD_SHOWN.get(h, h).strip()
                         for h in self.COLS],
                        pad=12)
        # بارتفاع صورة الموديل (4.93). 5.1.2: صفٌّ أقصر (كان 55 بكسلاً
        # بزيادةٍ فوق الخط) — النصّ كاملٌ غير مقصوص، والجدول يتّسع
        # لضعف الصفوف في الشاشة نفسها
        self.items_table.verticalHeader().setDefaultSectionSize(
            max(row_height(self.items_table, tight=True) + 1, self.PIC + 6))
        self._hide_detail_cols()
        fit_columns(self.items_table, self.COL_W)
        self._fill_pics()
        if rows:
            self._bold_row(len(rows) - 1)
            # الأزرار لأسطر البنود وحدها — وصفُّ الإجمالي لا يُعدَّل
            row_action_buttons(self.items_table, len(self.items),
                               on_edit=self.edit_item,
                               on_delete=self.remove_item,
                               edit_tip="تعديل هذا السطر كاملاً",
                               del_tip="حذف هذا السطر من الفاتورة")
        self._mark_wage_cells()
        self.recalc()

    def _fill_pics(self):
        """صورة موديل كل سطرٍ في عمودها (4.93) — مصغّرةٌ من ذاكرة الصور،
        و«الحساب» الذي أُخفي عموده في تلميح الباركود."""
        t = self.items_table
        t.setIconSize(QtCore.QSize(self.PIC, self.PIC))
        for r, it in enumerate(self.items):
            if it.get("wage_only"):
                continue
            wo = it["wo"]
            mn = (wo["model_no"] if "model_no" in wo.keys() else "") or ""
            pm = thumb(mn, self.PIC) if mn else None
            x = t.item(r, self.C_PIC)
            if x is None:
                x = QtWidgets.QTableWidgetItem("")
                t.setItem(r, self.C_PIC, x)
            if pm is not None:
                x.setIcon(QtGui.QIcon(pm))
                x.setText("")
                x.setToolTip(f"الموديل {mn} — انقر لتكبير الصورة")
            elif it.get("photo") and thumb_file(it["photo"], self.PIC):
                # 5.12.52: صورة السطر نفسه (بلا موديلٍ له صورة)
                x.setIcon(QtGui.QIcon(thumb_file(it["photo"], self.PIC)))
                x.setText("")
                x.setToolTip("صورة هذا السطر — تُحفظ مع الفاتورة")
            else:
                x.setIcon(QtGui.QIcon())
                x.setText("➕")
                x.setToolTip(
                    f"لا صورة للموديل {mn} — انقر لإضافتها إلى الدليل"
                    if mn else "انقر لإضافة صورةٍ لهذا السطر — تُحفظ مع"
                    " الفاتورة")
            w = t.item(r, 3)
            if w is not None:
                w.setToolTip(f"الحساب: {self._line_acc_name(it)}")

    def _bold_row(self, r):
        """صفُّ الإجمالي يُعلَّم فلا يُقرأ سطراً من البنود."""
        try:
            from ui import theme
            pal = theme.palette(theme.current_theme())
            bg = QtGui.QColor(pal.get("totBg", "#1C1A17"))
            ink = QtGui.QColor(pal.get("totFg", "#FFFFFF"))
        except Exception:
            bg, ink = QtGui.QColor("#1C1A17"), QtGui.QColor("#FFFFFF")
        for c in range(self.items_table.columnCount()):
            item = self.items_table.item(r, c)
            if item is None:
                continue
            f = item.font()
            f.setBold(True)
            item.setFont(f)
            item.setBackground(bg)
            item.setForeground(ink)

    def recalc(self):
        cid = self.customer.currentData()
        internal = cid is not None and self._is_internal(cid)
        w18 = round(sum(self._store_w(i) for i in self.items), 3)
        u = kv.unit()
        if internal:
            self.p_weight.set_value(f"{_nf.f2(kv.g(w18))} {u}",
                                    "تحويل داخلي — بالوزن وحده")
            self.p_wages.set_value("—", "بلا أجور ولا ضريبة")
            self._disc = {}
            self._show_discount()
            self._update_live_balance(cid, w18, 0.0)
            return
        wages = round(sum(self._wages_of(i) for i in self.items), 2)
        self.p_weight.set_value(
            f"{_nf.f2(kv.g(w18))} {u}",
            f"{len(self.items)} طقم — وهو وعاء الأجور")
        if self.vat_check.isChecked():
            vat = gold_math.wages_vat(wages)
            self.p_wages.set_value(
                f"{_nf.f2(wages + vat)} ريال",
                f"الأجور {_nf.f2(wages)} + ضريبة 15% {_nf.f2(vat)}")
        else:
            self.p_wages.set_value(f"{_nf.f2(wages)} ريال",
                                   "فاتورة غير ضريبية — بلا QR")
        self._show_discount()
        dc, dg = self._disc_values()
        self._update_live_balance(cid, round(w18 - dg, 3),
                                  round(wages - dc, 2))

    # ══ 5.12.66: الخصم — نقدي (ريال) أو وزن (جرام) ══
    def _disc_values(self):
        return (round(float(self._disc.get("cash") or 0), 2),
                round(float(self._disc.get("gold") or 0), 3))

    def _disc_payload(self):
        dc, dg = self._disc_values()
        return {"cash": dc, "gold": dg}

    def _disc_confirm_line(self):
        dc, dg = self._disc_values()
        if dc:
            return f"الخصم: {_nf.f2(dc)} ريال\n"
        if dg:
            return f"الخصم: {_nf.f2(kv.g(dg))} {kv.unit()}\n"
        return ""

    def _show_discount(self):
        dc, dg = self._disc_values()
        if dc:
            self.p_disc.set_value(f"{_nf.f2(dc)} ريال", "خصم نقدي — انقر للتغيير")
        elif dg:
            self.p_disc.set_value(f"{_nf.f2(kv.g(dg))} {kv.unit()}",
                                  "خصم وزن — انقر للتغيير")
        else:
            self.p_disc.set_value("—", "انقر: نقدي أو وزن")

    def _discount_menu(self):
        cid = self.customer.currentData()
        if cid is not None and self._is_internal(cid):
            info(self, "لا خصم في التحويل الداخلي.")
            return
        m = QtWidgets.QMenu(self)
        a_cash = m.addAction("💵 خصم نقدي (ريال)…")
        a_gold = m.addAction(f"⚖ خصم وزن ({kv.unit()})…")
        a_clear = None
        if any(self._disc_values()):
            m.addSeparator()
            a_clear = m.addAction("✕ إلغاء الخصم")
        act = m.exec_(QtGui.QCursor.pos())
        if act is None:
            return
        if act is a_clear:
            self._disc = {}
        elif act is a_cash:
            dc, _dg = self._disc_values()
            v, ok = QtWidgets.QInputDialog.getDouble(
                self, "خصم نقدي", "مبلغ الخصم (ريال):", dc, 0, 1e9, 2)
            if not ok:
                return
            self._disc = {"cash": round(v, 2)} if v > 0 else {}
        elif act is a_gold:
            _dc, dg = self._disc_values()
            v, ok = QtWidgets.QInputDialog.getDouble(
                self, "خصم وزن", f"وزن الخصم ({kv.unit()}):",
                kv.g(dg) if dg else 0.0, 0, 1e7, 2)
            if not ok:
                return
            self._disc = {"gold": kv.store(v)} if v > 0 else {}
        self.recalc()

    def _update_live_balance(self, cid, weight18, wages):
        """رصيد العميل بعد ترحيل هذه الفاتورة — قبل أن تُرحَّل.

        الرقم الذي يُسأل عنه في كل فاتورة: «كم صار عليه؟». حسابه
        هنا: الرصيد الدفتري الحالي + أثر ما في الشاشة (بيعٌ يزيد،
        مرتجعٌ ينقص).
        """
        if cid is None:
            self.p_gold_bal.set_value("—", f"اختر {self.PARTY} أولاً")
            self.p_cash_bal.set_value("—", "")
            return
        try:
            with db() as conn:
                gold_bal, cash_bal = entities.balances(conn, cid)
                if self.editing_id is not None:
                    # 5.12.96: فاتورةٌ مفتوحة للتعديل رصيدُها داخلٌ في
                    # الرصيد الحالي — يُطرح أولاً فلا تُحسب مرتين
                    r = conn.execute(
                        "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0)"
                        " g, COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
                        " FROM invoices i JOIN journal_lines l"
                        " ON l.entry_id=i.entry_id JOIN entities e"
                        " ON e.account_id=l.account_id"
                        " WHERE i.id=? AND e.id=?",
                        (self.editing_id, cid)).fetchone()
                    gold_bal = round(gold_bal - float(r["g"] or 0), 3)
                    cash_bal = round(cash_bal - float(r["c"] or 0), 2)
        except Exception:
            self.p_gold_bal.set_value("—", "تعذّرت قراءة الرصيد")
            self.p_cash_bal.set_value("—", "")
            return
        sign = -1 if self.kind.currentData() == "sale_return" else 1
        gold_after = round(gold_bal + sign * weight18, 3)
        cash_after = round(cash_bal + sign * wages, 2)
        u = kv.unit()

        def _f(v, dec=2):
            # السالب بين قوسين: الإشارة قبل الرقم تنقلب في السطر
            # العربي فتُقرأ «1,234.5-»، والقوسان عرفٌ محاسبي لا يلتبس.
            return (f"({_nf.f2(abs(v))})" if v < 0 else _nf.f2(v))

        self.p_gold_bal.set_value(
            f"{_f(kv.g(gold_after))} {u}",
            f"كان {_f(kv.g(gold_bal))} {u} قبل هذه الفاتورة")
        self.p_cash_bal.set_value(
            f"{_f(cash_after)} ريال",
            f"كان {_f(cash_bal)} ريال قبل هذه الفاتورة")

    # ══════════════════════════════════════════════════════════════
    #  الترحيل
    # ══════════════════════════════════════════════════════════════

    def _parties(self, rows):
        """الجهات في قائمة الطرف — المشتريات تُخرج الجهات الداخلية."""
        return rows

    def _doc_label(self):
        """اسم المستند في نافذة تأكيد الترحيل."""
        return ("فاتورة مبيعات" if self.kind.currentData() == "sale"
                else "فاتورة مرتجع")

    def _create_doc(self, conn, cid, cart, apply_vat, desc, src_id, karat):
        """يرحّل فاتورةً جديدة بنوعها المختار — المشتريات تعيد تعريفه."""
        fn = (invoices.create_sale if self.kind.currentData() == "sale"
              else invoices.create_sale_return)
        return fn(conn, cid, cart, dstr(self.date), self.user["username"],
                  apply_vat, desc, qr_enabled=self._qr_printed(),
                  source_account_id=src_id, scrap_karat=karat,
                  discount=self._disc_payload())

    def save(self):
        # أجرٌ كُتب في خانته ولم تُغادَر بعد (F2 والخانة مفتوحة) يُعتمد أولاً
        self._wage_delegate.flush()
        try:
            cid = self.customer.currentData()
            if cid is None:
                raise ValueError(f"اختر {self.PARTY} أو الطرف المقابل")
            if not self.items:
                raise ValueError("أضف طقماً واحداً على الأقل")
            internal = self._is_internal(cid)
            apply_vat = False if internal else self.vat_check.isChecked()
            src_id = self.source.currentData()
            karat = (self.scrap_karat.currentData()
                     if self._is_scrap_source() else None)
            # الحد الفاصل: كل ما يعبر إلى القاعدة بمكافئ 18
            cart = [({"wage_only": True, "amount": i["amount"],
                      "note": i.get("note") or "",
                      "item_id": i.get("item_id"), "weight": 0.0}
                     if i.get("wage_only") else
                     {"work_order_id": i["wo"]["id"],
                      # سطرٌ حُمِّل من فاتورةٍ تُعدَّل يحمل رقمه؛
                      # والمُضاف حديثاً بلا رقم فيُسجَّل سطراً جديداً
                      "item_id": i.get("item_id"),
                      "weight": self._store_w(i),
                      # 5.12.106: عدد السطر — للعرض والطباعة
                      "pieces": int(i.get("pieces") or 0),
                      "karat": int(i.get("karat") or kv.active()),
                      # 5.0: الماس للعرض — لا يدخل الوزن ولا الأجرة
                      "diamond": float(i.get("diamond") or 0),
                      # 5.12.116: ومكوّناته كما في الجدول — للطباعة
                      "parts": self._store_parts(i),
                      "wage_override": (None if internal
                                        else self._wage_store(i))})
                    for i in self.items]
            desc = self.description.text().strip()
            # تأكيد الترحيل: أثر محاسبي لا يُلغى إلا بقيد عكسي
            kind_label = self._doc_label()
            tot_w = round(sum(c["weight"] for c in cart), 3)
            tot_wage = sum(self._wages_of(i) for i in self.items)
            # الذهب موزّعاً على حساباته: كل طقمٍ يخرج من حسابه
            _by = {}
            for i in self.items:
                if i.get("wage_only"):
                    continue
                n = self._line_acc_name(i)
                _by[n] = _by.get(n, 0.0) + self._store_w(i)
            _acc_txt = "".join(
                f"\n   • {n}: {_nf.f2(kv.g(w))} {kv.unit()}"
                for n, w in _by.items())
            if not confirm_post(
                    self,
                    f"{kind_label}\n\n"
                    f"الطرف: {self.customer.currentText()}\n"
                    + ("إلى حساب: " if self._is_return() else "من حساب: ")
                    + f"{self.source.currentText()}"
                    + (f" — عيار {karat}" if karat else "") + "\n"
                    f"عدد الأطقم: {len(self.items)}\n"
                    + (("دخول الذهب إلى:" if self._is_return()
                        else "خروج الذهب من:") + _acc_txt + "\n"
                       if _by else "")
                    + f"{self._reg_word()}: {_nf.f2(kv.g(tot_w))}"
                    f" {kv.unit()}\n"
                    f"الأجور: {_nf.f2(tot_wage)} ريال\n"
                    + self._disc_confirm_line()
                    + f"التاريخ: {dstr(self.date)}"
                    + ("\n\nفاتورة ضريبية (15%)" if apply_vat else "")):
                return
            # حارس وضع التعديل: لو حُذفت الفاتورة الأصلية بعد فتحها
            # للتعديل، لا يجوز محاولة تعديلها — نخرج من الوضع تلقائياً
            # وتُحفظ العملية كفاتورة جديدة مستقلة، فلا تضيع صامتة.
            if self.editing_id is not None:
                with db() as conn:
                    alive = conn.execute(
                        "SELECT 1 FROM invoices WHERE id=? AND is_deleted=0",
                        (self.editing_id,)).fetchone()
                if not alive:
                    self.editing_id = None
                    self._update_mode()
            # الترحيل داخل مؤشر انشغال: النافذة تُرسم وتُعطَّل فلا
            # يظهر «لا يستجيب» ولا يُقبل ضغطٌ مكرّر ينتج فاتورة ثانية.
            made = {}
            with busy(self, "جارٍ ترحيل الفاتورة…", stage="ترحيل فاتورة"):
                with db() as conn:
                    # 5.12.53: أسطر الذهب بالوزن الجديدة — بطاقاتها الداخلية
                    # هنا، في معاملة الفاتورة: يفشل الترحيل فلا يبقى منها شيء
                    made = self._post_weight_cards(conn, cart)
                    old_wids = ([r[0] for r in conn.execute(
                        "SELECT work_order_id FROM invoice_items"
                        " WHERE invoice_id=?", (self.editing_id,))]
                        if self.editing_id is not None else [])
                    if self.editing_id is not None:
                        # تعديل **في مكانه**: نفس رقم الفاتورة وتاريخها،
                        # والفرق وحده يُرحَّل — لا فاتورة جديدة ولا قيد
                        # عكسي، فتبقى العملية عمليةً واحدة في السجل.
                        # التاريخ والحساب يُمرَّران كما هما في الشاشة:
                        # إن غيّرهما المستخدم انتقلت الفاتورة إليهما.
                        res = invoices.update_invoice(
                            conn, self.editing_id, cart,
                            self.user["username"], apply_vat=apply_vat,
                            description=desc,
                            invoice_date=dstr(self.date),
                            source_account_id=src_id, scrap_karat=karat,
                            # الطرف كما في الشاشة: إن غيّره المستخدم
                            # انتقلت الذمّة كلها إلى الطرف الجديد
                            entity_id=cid,
                            discount=self._disc_payload())
                    else:
                        res = self._create_doc(conn, cid, cart, apply_vat,
                                               desc, src_id, karat)
                    # سطرٌ بالوزن حُذف من فاتورةٍ تُعدَّل (أو تغيّر وزنه فصار
                    # سطراً جديداً): بطاقته المخفية تُطوى بلا ذهبٍ باقٍ
                    if old_wids:
                        inventory.retire_weight_stubs(
                            conn, old_wids, self.user["username"])
                    # المعلّقة المستكملة أُثبتت الآن — تخرج من المعلّقات
                    # في المعاملة نفسها (فلا تبقى معلّقةً فاتورةٌ رُحّلت)
                    if self._held_id and self.editing_id is None:
                        pending.drop_held(
                            conn, self._held_id, self.user["username"],
                            f"أُثبتت بالفاتورة {res.get('invoice_no', '')}")
            # الترحيل تمّ: أسطر الوزن تحمل بطاقاتها الآن (لصورها وما بعدها)
            for n, wo in made.items():
                self.items[n]["wo"] = wo
            # 5.12.52: صور الأسطر تُحفظ للفاتورة نفسها — بعد ترحيلها، وفشلها
            # لا يُبطل ترحيلاً تمّ (تُنبَّه وتبقى الفاتورة كما رُحِّلت)
            if res.get("id"):
                self._save_line_photos(res["id"])
            # ══ نشر صفحة الفاتورة — **بعد إغلاق المعاملة، وخارج خيط
            #    الواجهة** ══
            # الرفع داخل معاملة الكتابة يحبس قفل القاعدة ثوانيَ فتتعطّل
            # المزامنة. وعلى خيط الواجهة تبقى النافذة لا تستجيب حتى
            # ينتهي. فهنا في خيطٍ جانبي بسقف انتظارٍ عشر ثوانٍ: بعده
            # يُكمل الرفع في الخلفية ولا يُحبَس أحدٌ خلف شبكةٍ بطيئة.
            if res.get("id") and self._qr_printed():
                try:
                    from services import invoice_share
                    _iid, _co = res["id"], config.COMPANY_NAME
                    run_bg(lambda: invoice_share.ensure_published(_iid, _co),
                           parent=self, text="جارٍ تجهيز صفحة الفاتورة…",
                           stage="نشر صفحة الفاتورة", timeout=10.0)
                except Exception:
                    pass          # تعذّر النشر لا يُبطل ترحيلاً تمّ

            if res.get("added") is not None and self.editing_id is not None:
                parts = []
                # 5.12.133: سطرُ وزنٍ عُدّل يُحفظ بطاقةً جديدة مكان القديمة —
                # يُقال «عُدّل» لا «أُضيف وحُذف»
                _wn = [sum(1 for x in res.get(key) or []
                           if inventory.is_weight_no(x))
                       for key in ("added", "removed")]
                _same = min(_wn)
                for word, n in (
                        ("أُضيف {} سطر", len(res.get("added") or []) - _same),
                        ("عُدّل {}", len(res.get("updated") or []) + _same),
                        ("حُذف {}", len(res.get("removed") or []) - _same)):
                    if n > 0:
                        parts.append(word.format(n))
                # 5.12.133: ما تغيّر غير الأطقم يُقال بعينه (الطرف · الضريبة
                # · الخصم · البيان) — كانت تقول «لا تغيير» وقد نُقلت الذمّة
                parts += res.get("notes") or []
                touched = res.get("stock_touched") or []
                stale = res.get("stock_stale") or []
                stock = ("\n\nتأثّر المخزون: "
                         + " · ".join(dict.fromkeys(
                             inventory.shown_no(x) for x in touched))
                         + "\n(هذه الفاتورة آخر حركة لها)"
                         if touched else
                         "\n\nلم يتأثر المخزون: للأطقم حركات أحدث "
                         "من هذه الفاتورة، فحالتها اليوم تتبع آخر "
                         "حركة لا هذه." if stale else "")
                if not parts and res.get("moved_date"):
                    parts.append("نُقل تاريخها")
                if not parts and res.get("moved_source"):
                    parts.append("نُقل حسابها")
                posted(self,
                     f"عُدّلت الفاتورة {res['invoice_no']} في مكانها.\n"
                     + ("   ·   ".join(parts) or "لا تغيير")
                     + f"\n\nالوزن: "
                       f"{_nf.f2(kv.g(res.get('total_weight', 0)))} "
                       f"{kv.unit()}"
                       f"   ·   الأجور: {_nf.f2(res.get('total_wages', 0))} ريال"
                     + (f"\nالإجمالي مع الضريبة: "
                        f"{_nf.f2(res.get('grand_total', 0))} ريال"
                        if res.get("vat_applied") else "")
                     + stock
                     + ("\n\nرقم الفاتورة ثابت، وتاريخها نُقل من "
                        f"{res['moved_date'][0]} إلى "
                        f"{res['moved_date'][1]} — وقيدُها معه."
                        if res.get("moved_date")
                        else "\n\nرقم الفاتورة وتاريخها لم يتغيّرا.")
                     + (f"\nوحساب الذهب نُقل من {res['moved_source'][0]} "
                        f"إلى {res['moved_source'][1]}."
                        if res.get("moved_source") else ""),
                     "invoices", res["id"], editing=True)
            elif res["internal"]:
                posted(self, f"تم ترحيل التحويل الداخلي {res['invoice_no']} — "
                           f"الوزن: {_nf.f2(kv.g(res['total_weight']), sep=False)} "
                           f"{kv.unit()} — إلى "
                           f"{res['customer_name']}", "invoices", res["id"])
            elif res["vat_applied"] and self.TRADE == "sale":
                QRDialog(self, res).exec_()
            else:
                # 5.12.133: فاتورة المورد قد تكون ضريبية — كانت تقول «غير
                # ضريبية» عنها، و«من حساب» والذهب داخلٌ إليه
                posted(self, f"تم ترحيل الفاتورة {res['invoice_no']} "
                             + (f"(ضريبية) — الإجمالي "
                                f"{_nf.f2(res['grand_total'])} ريال، منه "
                                f"الضريبة {_nf.f2(res['vat'])}\n"
                                if res["vat_applied"] else
                                f"(غير ضريبية) — الإجمالي "
                                f"{_nf.f2(res['grand_total'])} ريال\n")
                             + self._disc_done_line(res)
                             + ("إلى حساب: " if self._is_return()
                                else "من حساب: ")
                             + f"{res.get('source_name', '—')}",
                       "invoices", res["id"])
            # 5.2.0: الإيطاليات (0010 · 00010) فُصلت في فاتورةٍ مستقلة على
            # حساب «ايطالي / نواعم» — تُعرض وتُنشر كالأولى
            # 5.12.117: الرسالة تظهر دائماً — إخفاء رمز الصور (5.12.111) كان
            # يخفيها معه، فلا يُعرف أن فاتورةً ثانية رُحّلت ولا تُعاين
            sp = res.get("split") if self.editing_id is None else None
            if sp:
                if self._qr_printed():
                    try:
                        from services import invoice_share
                        _sid, _co = sp["id"], config.COMPANY_NAME
                        run_bg(lambda: invoice_share.ensure_published(
                            _sid, _co), parent=self,
                            text="جارٍ تجهيز صفحة الفاتورة…",
                            stage="نشر صفحة الفاتورة", timeout=10.0)
                    except Exception:
                        pass
                if sp.get("vat_applied") and self.TRADE == "sale":
                    QRDialog(self, sp).exec_()
                else:
                    posted(self, f"فُصلت الإيطاليات في الفاتورة "
                                 f"{sp['invoice_no']} — الوزن "
                                 f"{_nf.f2(kv.g(sp['total_weight']))} "
                                 f"{kv.unit()} · الإجمالي "
                                 f"{_nf.f2(sp['grand_total'])} ريال\n"
                                 f"وفاتورة الأطقم {res['invoice_no']} على "
                                 f"{res.get('source_name', '—')}",
                           "invoices", sp["id"])
            if self.editing_id is not None:
                date_after_edit(self.date)
            self.editing_id = None
            if self._held_id:
                self._held_id = None
                self.load_held()
            self.description.clear()
            self._clear_items_now()      # رُحّلت أسطرها: لا بطاقة تُطوى
            self._clear_entry()
            self._update_mode()
            # المسوّدة تُمحى فور الترحيل — بديلٌ عن الذاكرة لا عن
            # الدفتر، فلا يجوز أن تُعيد أسطراً صارت قيداً.
            self.live_note.setVisible(False)
            drafts.clear(self.DRAFT, self.user.get("username"))
            with busy(self, "جارٍ تحديث الشاشة…", stage="تحديث المبيعات"):
                self.refresh()
        except Exception as e:
            err(self, e)

    def refresh(self):
        self._reload_models()
        with db() as conn:
            self.customers = self._parties(entities.list_customers(conn))
            self._reload_sources(conn)
        reload_combo(self.customer, self.customers,
                    lambda r: ("🏢 " if r["is_internal"] else
                              f"[{entities.TYPE_LABELS[r['entity_type']]}] ")
                              + r["name"])
        self.render_items()
        self.customer_changed()
        # الاستعادة بعد تعبئة قائمة العملاء: قبلها لا يوجد ما يُختار
        # منه، فيضيع العميل المحفوظ في المسوّدة.
        self._restore_draft()
        self.load_held()             # عدّاد «المعلّقات» على عنوانه


# ══ 5.3.2: اختصاراتٌ في الشريط العلوي — بجوار «إغلاق الشاشة» ══
def _shortcut_tools(self):
    if getattr(self, "_sc_btns", None) is None:
        from ui.widgets import shortcuts as _sc
        self._sc_btns = _sc.buttons(self, _sc.SALES)
    return list(self._sc_btns)


SalesScreen.toolbar_widgets = _shortcut_tools
