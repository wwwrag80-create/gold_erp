# -*- coding: utf-8 -*-
"""دفتر الأستاذ العام / كشف الحساب الشامل — أي حساب من شجرة الحسابات
كاملة (عميل، خزينة تصنيع، مشغول، بنك، فاقد، مصروف رواتب...) بنفس
الأعمدة الثمانية المزدوجة (ذهب/نقد) بغض النظر عن طبيعة الحساب."""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import entities, journal, operations
from models.accounts import list_postable

from services import browser_print, gold_math, karat_view as kv
from ui.widgets.table_fit import fit_columns
from ui.widgets.flow_layout import FlowLayout
from ui.widgets.common import (StatChip, ask, big_label, date_edit, dstr, err,
                               fill, info, karat_combo, ledger_rows,
                               make_table, num_item, search_combo, text_item,
                               title_label)

from models.editing import EDITABLE
from services import numfmt as _nf
from ui.widgets.common import guard_click
from services import work_year as _wy


def _doc_target(r, builders):
    """(نوع القالب، رقمه) لمعاينة حركةٍ من الكشف.

    مستندها الأصلي إن كان له قالب (فاتورة · سند · مشتريات · تسكير…)،
    وإلا قيدها نفسه بقالب «قيد يومية» — فلا تبقى حركةٌ بلا معاينة.
    """
    src, sid = r.get("src"), r.get("sid")
    eid = r.get("eid")
    if src == "opening_entry" and eid:       # 5.12.90: قالب الأرصدة الافتتاحية
        return src, eid
    if src and sid and src in builders and src != "manual":
        return src, sid
    if eid:
        return "manual", eid
    return None


class GeneralLedgerScreen(QtWidgets.QWidget):
    def __init__(self, user, on_edit_doc=None):
        super().__init__()
        self.user = user
        self._col_weights = []
        self.on_edit_doc = on_edit_doc
        self.accounts = []
        self.rows = []
        # (الصف، موضع التمرير) — يبقى عليهما الكشف بعد حذفٍ أو تعديل
        self._stay = None

        self.account = search_combo("اكتب رقم الحساب أو اسمه…")
        # عرض **ثابت**: القائمة لا تتمدد بطول اسم الحساب فتدفع الأزرار
        # وحقول التواريخ خارج الشاشة.
        self.account.setMinimumWidth(300)
        self.account.setMaximumWidth(340)
        self.account.setSizePolicy(QtWidgets.QSizePolicy.Fixed,
                                   QtWidgets.QSizePolicy.Fixed)
        self.account.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon)
        try:
            # النص الطويل يُقصّ في العرض ولا يوسّع العنصر
            self.account.view().setTextElideMode(QtCore.Qt.ElideRight)
        except Exception:
            pass
        self.d_from = date_edit()
        self.d_from.setDate(_wy.qstart())
        self.d_to = date_edit()
        # مرشّح نوع العملية: يعرض حركة الحساب من نوع بعينه
        self.op_kind = kit.ComboBox()
        self.op_kind.setMaximumWidth(130)
        for label, val in (("كل العمليات", ""), ("سند قبض", "قبض"),
                           ("سند صرف", "صرف"), ("مبيعات", "مبيعات"),
                           ("مرتجع", "مرتجع"), ("توريد", "توريد"),
                           ("تسوية", "تسوية"), ("قيد يومي", "قيد يومي"),
                           ("تسكير", "تسكير"),
                           ("مشتريات تسكير", "مشتريات تسكير"),
                           ("مبيعات تسكير", "مبيعات تسكير"),
                           ("صب وتصفية", "صب"),
                           # 5.12.110: مشتريات الذهب ومرتجعها · والنقدية
                           ("مشتريات", "مشتريات"),
                           ("مرتجع مشتريات", "مرتجع مشتريات"),
                           ("مشتريات نقدية", "مشتريات نقدية"),
                           ("فواقد الورشة", "فواقد الورشة")):
            self.op_kind.addItem(label, val)
        # العيارات: يعرض الكشف نفسه بالعيار المختار (عرضٌ محض)
        self.karat = karat_combo()
        self.karat.currentIndexChanged.connect(self._karat_changed)
        btn = kit.PushButton("عرض")
        btn.clicked.connect(self.load)
        # 5.0: «💎 الماس» — عمودٌ يعرض مجموع ماس كل فاتورة في الكشف
        # (للعرض: الماس لا يدخل الوزن المقيد ولا رصيد الذهب)
        self.btn_dia = kit.PushButton("💎 الماس")
        self.btn_dia.setObjectName("ghost")
        self.btn_dia.setCheckable(True)
        self.btn_dia.setToolTip(
            "يُظهر عموداً بمجموع الماس في كل فاتورة مبيعات أو مرتجع —"
            " للعرض والمعرفة، ولا يدخل الوزن المقيد ولا الرصيد.")
        self.btn_dia.toggled.connect(lambda *_: self.load()
                                     if self.account.currentData()
                                     is not None else None)
        # ست لوحات: مدين · دائن · الرصيد — للذهب والنقد
        # 5.12.64: لوحاتٌ مدمجة هادئة (العنوان والرقم في سطرٍ واحد) بدل
        # البطاقات الكبيرة — فيأخذ جدول الكشف المساحة كلّها
        self.g_debit = StatChip(f"مدين ذهب {kv.active()}", stacked=True)
        self.g_credit = StatChip(f"دائن ذهب {kv.active()}", stacked=True)
        self.g_bal = StatChip("رصيد الذهب", "", summary=True,
                              stacked=True)
        # 5.12.57: «عرض ▾» في لوحة رصيد الذهب — ما بقي عند الجهة من أطقم:
        # صورها (قالب «الصافي» في تحليل مبيعات العملاء) أو تقريرٌ بأرقامها
        self._held = None                 # (id الجهة، اسمها) للحساب المعروض
        self.btn_gview = QtWidgets.QToolButton()
        self.btn_gview.setText("عرض")
        self.btn_gview.setObjectName("cardBtn")
        self.btn_gview.setCursor(QtCore.Qt.PointingHandCursor)
        self.btn_gview.setPopupMode(QtWidgets.QToolButton.InstantPopup)
        self.btn_gview.setFixedHeight(26)
        self.btn_gview.setToolTip(
            "ما بقي عند هذه الجهة من أطقم (المباع لها ناقص ما أرجعته):"
            " صورها، أو تقريرٌ بأرقام الباركود وأوزانها")
        _gm = QtWidgets.QMenu(self.btn_gview)
        _gm.addAction("🖼 صور ما بقي عنده", self.show_held_photos)
        _gm.addAction("📋 تقرير بأرقام الباركود المتبقية",
                      self.show_held_report)
        self.btn_gview.setMenu(_gm)
        self.btn_gview.setVisible(False)
        # 5.12.66: في سطر العنوان وتفصيله — والرقم وحده تحته
        self.btn_gview.setFixedHeight(20)
        self.g_bal.sub_row.addWidget(self.btn_gview, 0,
                                     QtCore.Qt.AlignVCenter)
        self.c_debit = StatChip("مدين نقد", stacked=True)
        self.c_credit = StatChip("دائن نقد", stacked=True)
        self.c_bal = StatChip("الرصيد النقدي", "", summary=True,
                              stacked=True)
        self.summary = big_label()
        self.summary.setVisible(False)
        self.table = make_table()
        # Ctrl+F في الكشف يبحث بالباركود أيضاً (5.2.4)
        self.table.setProperty(
            "searchHint", "🔍 ابحث في الكشف: رقم سند · جهة · بيان · رقم"
            " تشغيل…  (Esc يغلق)")
        # 5.1: الجدول الفارغ يقول ما ينتظره بدل مستطيلٍ أبيض صامت
        self.table.setProperty(
            "emptyText", "اختر الحساب والفترة ثم اضغط «عرض»")
        # تحديد أكثر من صف (Ctrl/Shift) — لدمج الفواتير (4.95)
        self.table.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection)
        # المعاينة بالنقر المزدوج بدل زر في كل صف (أسرع بكثير)
        self.table.doubleClicked.connect(guard_click(lambda *_: self.preview_selected()))

        # شريط أدوات ثابت: الأزرار والتواريخ لا تخرج من الشاشة مهما
        # طال اسم الحساب — المساحة الفائضة تذهب لفراغ في النهاية.
        # 5.12.65: ينطوي على سطرين إن ضاقت الشاشة بدل أن يمدّها لليسار
        head = FlowLayout(hspacing=6, vspacing=4)
        head.addWidget(QtWidgets.QLabel("الحساب:"))
        head.addWidget(self.account, 0)
        head.addWidget(QtWidgets.QLabel("من:"))
        head.addWidget(self.d_from, 0)
        head.addWidget(QtWidgets.QLabel("إلى:"))
        head.addWidget(self.d_to, 0)
        head.addWidget(QtWidgets.QLabel("العملية:"))
        head.addWidget(self.op_kind, 0)
        head.addWidget(QtWidgets.QLabel("العيارات:"))
        head.addWidget(self.karat, 0)
        head.addWidget(btn, 0)
        head.addWidget(self.btn_dia, 0)
        head.addStretch(1)

        lay = QtWidgets.QVBoxLayout(self)
        # واجهة مضغوطة: حشو وتباعد أقل فيتسع المحتوى على أي شاشة
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        lay.addWidget(title_label(
            "دفتر الأستاذ العام — أي حساب من الشجرة، ميزان الذهب وميزان "
            "النقد معاً"))
        lay.addLayout(head)
        btn_edit = kit.PushButton("✎ تعديل")
        btn_edit.clicked.connect(self.edit_doc)
        btn_move = kit.PushButton("⇄ نقل لحساب آخر")
        btn_move.setToolTip(
            "ينقل العملية لجهة أخرى بنفس التاريخ والرقم والمبالغ")
        btn_move.clicked.connect(self.transfer_doc)
        # 4.95: دمج فواتير الجهة — حدّد صفوفها بـCtrl ثم «دمج»
        btn_merge = kit.PushButton("⧉ دمج فواتير")
        btn_merge.setToolTip(
            "يدمج فاتورتي مبيعات أو أكثر (أو مرتجع) لهذه الجهة في فاتورةٍ"
            " واحدة تحمل أطقمها كلها — حدّد صفوفها بـCtrl أولاً أو اخترها"
            " من النافذة")
        btn_merge.clicked.connect(self.merge_docs)
        # 5.2.5: معاينة فواتير مختارة في فاتورةٍ واحدة — عرضٌ لا دمج
        btn_combo = kit.PushButton("👁 معاينة مجمّعة")
        btn_combo.setToolTip(
            "اختر فاتورتين أو أكثر فتُعرض في فاتورةٍ واحدة: الأطقم في"
            " فاتورة والايطالي في فاتورة — للعرض والطباعة فقط، لا يُدمج"
            " شيءٌ في الكشف")
        btn_combo.clicked.connect(self.combined_preview)
        # 4.96: مرتجعٌ من جهة يُباع لجهةٍ أخرى بالبنود نفسها
        # 5.11.20: «عكس نوع الفاتورة» — مبيعاتٌ ← مرتجع، ومرتجعٌ ← مبيعات
        btn_resell = kit.PushButton("⇄ عكس نوع الفاتورة / السند")
        btn_resell.setToolTip(
            "حدّد فاتورة مبيعات أو مرتجع أو سند قبض أو صرف: يعرف النظام نوعها"
            " وجهتها ويُصدر المعاكس (مرتجع ↔ مبيعات · صرف ↔ قبض) بالأطقم"
            " نفسها وأوزانها وأجورها — للجهة نفسها أو لغيرها — فتتبعها حركة"
            " الأطقم كأي عملية. والفاتورة الأصلية تبقى كما هي")
        btn_resell.clicked.connect(self.resell_doc)
        # 5.12.107: عاد الحذف باسمه — كان خلف زرّ «عكس بمستندٍ جديد» الذي
        # أُزيل في 5.12.104 فذهب معه
        btn_del = kit.PushButton("🗑 حذف")
        btn_del.setObjectName("danger")
        btn_del.setToolTip(
            "يحذف العملية المحددة: يُعكس قيدها كاملاً (الأرصدة والأطقم وصندوق"
            " الكسر) وتختفي من الكشوف، ورقمها يأخذه أول مستندٍ جديد من نوعها")
        btn_del.clicked.connect(self.delete_doc)
        # 5.12.110: يُفتح أو يُلغى لكل حساب من «إدارة حسابات الذهب»
        from services import plan as _plan
        self._delete_ok = _plan.delete_ok()
        # 5.11.18: رصيدٌ بقي فيه كسر (0.01 لا يُصفَّر بخصم) — يُصفَّر تماماً
        btn_frac = kit.PushButton("⚖ تصفير الكسور")
        btn_frac.setToolTip(
            "تصفير الذهب · تصفير النقد: يصير رصيد هذا الحساب المختار 0.00 تماماً"
            " بقيدٍ مقابل «فروقات التقريب»")
        btn_frac.clicked.connect(self.zero_fractions)
        # 5.12.65: الأزرار تنطوي على سطرٍ ثانٍ في الشاشة الضيقة
        actions = FlowLayout(hspacing=6, vspacing=4)
        btn_print = kit.PushButton("👁 معاينة")
        btn_print.clicked.connect(self.print_statement)
        btn_direct = kit.PushButton("🖨 طباعة")
        btn_direct.setToolTip(
            "يفتح نافذة طباعة النظام مباشرةً متجاوزاً شاشة المعاينة")
        btn_direct.clicked.connect(self.print_statement_direct)
        actions.addWidget(btn_edit)
        actions.addWidget(btn_move)
        actions.addWidget(btn_merge)
        actions.addWidget(btn_combo)
        actions.addWidget(btn_resell)
        if self._delete_ok:
            actions.addWidget(btn_del)
        else:
            btn_del.deleteLater()
        actions.addWidget(btn_frac)
        actions.addStretch(1)
        actions.addWidget(btn_print)
        actions.addWidget(btn_direct)
        actions.addStretch(1)
        actions.addWidget(self.summary)
        # الإجماليات: ست لوحاتٍ صغيرة في **صفٍّ واحد** تحت الجدول (5.12.66)
        # — العنوان وتفصيله في سطر والرقم تحته، فعرض اللوحة عرضُ رقمها؛
        # والصفّ يملأ العرض بالتساوي. ولا يمدّ الشاشة أبداً: إن ضاقت عن
        # الست (شاشةٌ صغيرة جداً) انطوى ولم يتمدّد لليسار
        self.totals_row = FlowLayout(hspacing=6, vspacing=4, fill=True)
        self.totals_row.setContentsMargins(0, 2, 0, 0)
        for _c in (self.g_debit, self.g_credit, self.g_bal,
                   self.c_debit, self.c_credit, self.c_bal):
            _c.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                             QtWidgets.QSizePolicy.Fixed)
            self.totals_row.addWidget(_c)

        # 5.11.3: شريط سحبٍ ظاهر داخل الكشف، وللصفحة إن قصرت الشاشة
        from ui.widgets.common import statement_table
        statement_table(self.table)
        lay.addWidget(self.table, 1)
        lay.addLayout(self.totals_row)
        lay.addLayout(actions)
        note = QtWidgets.QLabel(
            "التعديل يفتح الشاشة الأصلية معبّأة بالبيانات؛ عند الحفظ يُلغى "
            "أثر القيد القديم ويُرحَّل قيد جديد داخل معاملة واحدة."
            + (" الحذف يعكس الأثر المالي والمخزني بالكامل."
               if self._delete_ok else ""))
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

    # ══════════════════════════════════════════════════════════════
    #  العيار: تحويل عرضٍ محض — القيد يبقى بمكافئ عيار 18
    # ══════════════════════════════════════════════════════════════

    def _sum_row(self, row, items):
        """يضع صف الختام ويُلبسه نبرة الخلاصة نفسها التي في لوحتَيها.

        اللون من `theme` لا رقمٌ مكتوب هنا: فيتبع الوضع الفاتح
        والداكن معاً بدل أن يصير في الداكن بقعةً بيضاء.
        """
        from ui import theme
        pal = theme.palette(theme.current_theme())
        bg = QtGui.QColor(pal.get("totBg", "#1C1A17"))
        ink = QtGui.QColor(pal.get("totFg", "#FFFFFF"))
        # ══ خطُّ الإجمالي أصغر قليلاً ══
        # أرقام الإجمالي أكبر من أرقام الأسطر بطبيعتها (مجموع مئة
        # سطر) والعمود بعرضه، فكان الرقم الكبير يُقصّ فيُقرأ ناقصاً —
        # وهو أسوأ ما يقع في صفٍّ اسمه «الإجمالي». والإبراز باقٍ في
        # العريض واللون؛ الحجم وحده تنازل.
        # والأساس خطُّ **الجدول** لا خطُّ الخانة: الخانة التي لم
        # يُضبط خطها تعيد خط التطبيق لا خط الجدول الذي تضبطه الأنماط،
        # فلو قيس عليه لخرج صفُّ الإجمالي أصغر من إخوته بكثير.
        sf = QtGui.QFont(self.table.font())
        sf.setBold(True)
        base = sf.pointSizeF()
        if base > 0:
            sf.setPointSizeF(max(8.0, base - 1.5))
        for c, it in enumerate(items):
            it.setFont(sf)
            it.setBackground(bg)
            it.setForeground(ink)
            self.table.setItem(row, c, it)

    def _k(self):
        """العيار المختار حالياً (18 افتراضاً)."""
        try:
            return int(self.karat.currentData() or 18)
        except (TypeError, ValueError):
            return 18

    def _g(self, value):
        """يحوّل وزناً من مكافئ 18 إلى العيار المعروض."""
        return gold_math.from_base_karat(value or 0, self._k())

    def _karat_changed(self):
        """يعيد عرض الكشف بالعيار المختار فوراً.

        الشاشة تفتح على **عيار المصنع** المختار من الشريط العلوي،
        وهذه القائمة معاينة مؤقتة لهذا الكشف وحده — لقراءة حساب بعيار
        يختلف عن عيار المصنع دون تبديل النظام كله.
        """
        # لا نعيد الاستعلام إن لم يُعرض شيء بعد
        if self.account.currentData() is not None and self.table.rowCount():
            self.load()

    def open_for_code(self, account_code):
        """تُستدعى من لوحة التحكم عند الضغط على بطاقة — تفتح الكشف
        مفلتراً جاهزاً على حساب البطاقة."""
        idx = self.account.findData(account_code)
        if idx < 0:
            # 5.8.5: حسابٌ أُضيف بعد بناء الشاشة — تُحدَّث القائمة ثم يُختار
            # (كان الكشف يبقى على الحساب السابق أو فارغاً)
            try:
                self.refresh()
            except Exception:
                pass
            idx = self.account.findData(account_code)
        if idx >= 0:
            self.account.setCurrentIndex(idx)
        self.load()

    def _preview_btn(self, r):
        from services import print_manager
        """زر «معاينة العملية» داخل كل صف من كشف الحساب: يلتقط نوع
        المستند ورقمه ويفتح المستند الأصلي (فاتورة/سند/قيد) الذي أنتج
        هذه الحركة، للمراجعة والتدقيق السريع."""
        target = _doc_target(r, print_manager.BUILDERS)
        if target is None:
            return None
        src, sid = target
        b = kit.PushButton("👁")
        b.setObjectName("ghost")
        b.setToolTip("فتح المستند في المتصفح للمعاينة والطباعة")
        b.setMaximumWidth(40)
        b.clicked.connect(lambda _, s=src, i=sid, e=r.get("eid"):
                          self._preview(s, i, e))
        return b

    def _preview(self, src, sid, eid=None):
        """معاينة الحركة. حركة فاتورة: قائمةٌ صغيرة — الفاتورة نفسها أو
        صور موديلاتها (صورةٌ لكل رقم موديل وتحتها أرقام باركوده بوزنها).

        `eid` قيد الحركة: به تُفتح دفعة الرقم التجميعي نفسها (5.12.90)."""
        from services import print_manager
        try:
            if src in ("invoices", "invoice"):
                # 5.12.81: الفاتورة الضريبية — «عرض الصور» يُري الصور
                # المُدخلة مع أسطرها وحدها (لا تُطبع في الفاتورة)
                from models import tax_invoices as _ti
                with db(readonly=True) as c:
                    tax = _ti.is_tax(c, sid)
                menu = QtWidgets.QMenu(self)
                a_inv = menu.addAction("📄 معاينة الفاتورة")
                a_mdl = menu.addAction("🖼 عرض الصور" if tax
                                       else "🖼 صور موديلات الفاتورة")
                picked = menu.exec_(QtGui.QCursor.pos())
                if picked is a_mdl and tax:
                    print_manager.preview_document(
                        self, "tax_line_photos", sid)
                elif picked is a_mdl:
                    # 5.12.7: نافذة خيارات طباعة الصور أولاً
                    from ui.widgets.common import preview_photos
                    preview_photos(self, "invoice_models", sid)
                elif picked is a_inv:
                    print_manager.preview_document(self, src, sid)
                return
            if src in ("set_purchases", "set_purchase"):
                # 5.5.2: المشتريات الضريبية كالفاتورة — المستند أو صور
                # موديلاته بأرقام باركودها
                # 5.12.81: «عرض الصور» — الصور المُدخلة مع أسطره وحدها
                menu = QtWidgets.QMenu(self)
                a_doc = menu.addAction("📄 معاينة المستند")
                a_mdl = menu.addAction("🖼 عرض الصور")
                picked = menu.exec_(QtGui.QCursor.pos())
                if picked is a_mdl:
                    print_manager.preview_document(
                        self, "set_purchase_line_photos", sid)
                elif picked is a_doc:
                    print_manager.preview_document(self, src, sid)
                return
            print_manager.preview_document(
                self, src, sid,
                **({"entry_id": eid} if src == "work_orders" and eid else {}))
        except Exception as e:
            err(self, e)

    def _print_args(self):
        """ما على الشاشة **كما هو** (5.0.1) — لا الحساب كاملاً.

        كانت الورقة تُبنى من القاعدة من جديد، فمن عرض «سندات القبض»
        وحدها ثم عاين وجد كل العمليات. الآن تُطبع أسطر الجدول الظاهرة
        نفسها: بعد ترشيح «العملية» وبحث Ctrl+F، وبأرصدتها المعروضة،
        وبالحساب والفترة اللذين عُرضا (لا ما غُيّر في الخانات بعدها بلا
        «عرض»)، ومعها عمود الماس إن كان ظاهراً."""
        shown = getattr(self, "_shown", None)
        if not shown:
            self.load()
            shown = getattr(self, "_shown", None)
        if not shown:
            raise ValueError("اختر الحساب أولاً ثم اعرض الكشف")
        rows = [r for i, r in enumerate(self.rows)
                if i < self.table.rowCount()
                and not self.table.isRowHidden(i)]
        kw = {"date_from": shown["date_from"], "date_to": shown["date_to"],
              "karat": shown["karat"], "rows": rows}
        if shown.get("op_label"):
            kw["op_label"] = shown["op_label"]
        if shown.get("diamonds") is not None:
            kw["diamonds"] = shown["diamonds"]
        return shown["account_id"], kw

    def print_statement(self):
        from services import print_manager
        """معاينة/طباعة كشف الحساب كما يظهر على الشاشة."""
        try:
            if self._showing_day_book():
                return self._print_screen(direct=False)
            aid, kw = self._print_args()
            print_manager.preview_document(self, "statement", aid, **kw)
        except Exception as e:
            err(self, e)

    def print_statement_direct(self):
        from services import print_manager
        """طباعة كشف الحساب مباشرةً — كما يظهر على الشاشة."""
        try:
            if self._showing_day_book():
                return self._print_screen(direct=True)
            aid, kw = self._print_args()
            print_manager.print_document(self, "statement", aid, **kw)
        except Exception as e:
            err(self, e)

    def _showing_day_book(self):
        """هل المعروض الآن «★ كل الحسابات»؟ — بما عُرض لا بالخانة."""
        shown = getattr(self, "_shown", None)
        if shown is None:
            return self.account.currentData() == journal.ALL_ACCOUNTS
        return bool(shown.get("day_book"))

    def _print_screen(self, direct=False):
        """«★ كل الحسابات»: الجدول نفسه كما هو على الشاشة."""
        from services import print_manager
        from ui.widgets.common import view_snapshot
        snap = view_snapshot(self.table, skip=("معاينة",))
        kw = {"view": snap,
              "title": "حركة كل الحسابات",
              "note": f"من {dstr(self.d_from)} إلى {dstr(self.d_to)}"
                      + (f" · {self.op_kind.currentText()}"
                         if self.op_kind.currentData() else "")}
        fn = print_manager.print_document if direct \
            else print_manager.preview_document
        fn(self, "screen_view", 0, **kw)

    @staticmethod
    def _wo_keys(rows):
        """{(المصدر، المعرّف): "أرقام باركود أطقمه"} — للبحث بالباركود
        في الكشف: الفاتورة بأطقمها، والتوريد بطقمه (5.2.4)."""
        inv = sorted({r.get("sid") for r in rows
                      if r.get("src") == "invoices" and r.get("sid")})
        wos = sorted({r.get("sid") for r in rows
                      if r.get("src") == "work_orders" and r.get("sid")})
        out = {}
        try:
            with db(readonly=True) as conn:
                for i in range(0, len(inv), 400):
                    part = inv[i:i + 400]
                    for r in conn.execute(
                            "SELECT it.invoice_id, w.work_order_no FROM"
                            " invoice_items it JOIN work_orders w ON"
                            " w.id=it.work_order_id WHERE it.invoice_id IN"
                            f" ({','.join('?' * len(part))})", part):
                        k = ("invoices", r[0])
                        out[k] = (out.get(k, "") + " " + str(r[1])).strip()
                for i in range(0, len(wos), 400):
                    part = wos[i:i + 400]
                    for r in conn.execute(
                            "SELECT id, work_order_no FROM work_orders WHERE"
                            f" id IN ({','.join('?' * len(part))})", part):
                        out[("work_orders", r[0])] = str(r[1])
        except Exception:
            return {}
        return out

    def _tag_row(self, row, r, keys):
        """يضع أرقام باركود السطر في نصّه الخفيّ (يُبحث فيه بـ Ctrl+F)."""
        from ui.widgets.table_search import SEARCH_ROLE
        k = keys.get((r.get("src"), r.get("sid")))
        it = self.table.item(row, 0)
        if k and it is not None:
            it.setData(SEARCH_ROLE, k)
            tip = it.toolTip() or ""
            it.setToolTip((tip + "\n" if tip else "") + f"الأطقم: {k}")

    def zero_fractions(self):
        """«تصفير الكسور» (5.12.22): نافذةٌ بأرصدة الحساب المعروض — أو
        حسابات المجموعة تحته — وزرّا «تصفير الذهب» و«تصفير النقد»؛ يُصفَّر
        المختار تماماً حتى 0.00."""
        try:
            code = self.account.currentData()
            if code is None or code == journal.ALL_ACCOUNTS:
                raise ValueError("اختر حساباً أولاً")
            with db(readonly=True) as conn:
                row = conn.execute("SELECT id, code, name FROM accounts"
                                   " WHERE code=?", (code,)).fetchone()
            if not row:
                raise ValueError("الحساب غير موجود")
            from ui.widgets import zero_fractions as zf
            if not zf.open_dialog(self, self.user, [row["id"]],
                                  f"{row['code']} — {row['name']}"):
                return
            # قيد التصفير بتاريخ اليوم: كشفٌ ينتهي قبله لا يُظهره
            today = QtCore.QDate.currentDate()
            if self.d_to.date() < today:
                self.d_to.setDate(today)
            self.load()
        except Exception as e:
            err(self, e)

    def load(self):
        try:
            code = self.account.currentData()
            if code is None:
                raise ValueError(
                    "اختر الحساب — أو اختر «★ كل الحسابات» لعرض عمليات "
                    "الفترة كلها")
            if code == journal.ALL_ACCOUNTS:
                return self._load_day_book()
            with db(readonly=True) as conn:
                acc = conn.execute("SELECT id FROM accounts WHERE code=?",
                                   (code,)).fetchone()
                if not acc:
                    raise ValueError("الحساب غير موجود")
                # 5.12.57: جهةٌ لهذا الحساب ⇒ «عرض ▾» ما بقي عندها
                ent = conn.execute(
                    "SELECT id, name FROM entities WHERE account_id=?"
                    " AND is_deleted=0"
                    " AND COALESCE(entity_type,'')<>'internal'"
                    " ORDER BY id LIMIT 1",
                    (acc["id"],)).fetchone()
                self._held = (ent["id"], ent["name"]) if ent else None
                self.btn_gview.setVisible(ent is not None)
                rows = journal.statement(
                    conn, acc["id"],
                    dstr(self.d_from),
                    dstr(self.d_to))
            # ترشيح بنوع العملية — مع إبقاء سطر «رصيد سابق» دائماً
            # (5.12.20: عاد كما كان قبل 5.12.5 بطلب المستخدم — الفترة
            # المحدّدة تبدأ بسطر «رصيد سابق» = رصيد الحساب قبل «من»، والرصيد
            # التراكمي يكمل منه حتى رصيد الحساب الحقيقي آخر الفترة)
            kind = self.op_kind.currentData()
            if kind:
                rows = [r for r in rows
                        if r["op"] == "رصيد سابق"
                        or journal.op_matches(kind, r["op"])]
                # إعادة حساب الأرصدة التراكمية للمعروض فقط
                gb = cb = 0.0
                for r in rows:
                    if r["op"] == "رصيد سابق":
                        gb, cb = r["gbal"], r["cbal"]
                        continue
                    gb = round(gb + (r["gd"] or 0) - (r["gc"] or 0), 3)
                    cb = round(cb + (r["cd"] or 0) - (r["cc"] or 0), 2)
                    r["gbal"], r["cbal"] = gb, cb
            self.rows = rows
            # عناوين مختصرة على سطرين — تُقلّص عرض الأعمدة فيظهر
            # الجدول كاملاً بلا تمرير أفقي.
            k = self._k()
            # ما عُرض فعلاً — منه تُطبع الورقة (لا من الخانات بعد تغييرها)
            self._shown = {"account_id": acc["id"],
                           "date_from": dstr(self.d_from),
                           "date_to": dstr(self.d_to), "karat": k,
                           "op_label": (self.op_kind.currentText()
                                        if kind else ""),
                           "diamonds": None}
            headers = ["التاريخ", "نوع\nالعملية", "رقم\nالسند",
                       "الجهة /\nالحساب المقابل", "البيان",
                       f"مدين\nذهب {k}", f"دائن\nذهب {k}",
                       f"رصيد\nذهب {k}",
                       "مدين\nنقد", "دائن\nنقد", "رصيد\nنقد", "معاينة"]
            # 5.0: عمود الماس قبل «معاينة» — مجموع ماس الفاتورة
            dia_on = self.btn_dia.isChecked()
            dmap = {}
            if dia_on:
                from models import invoices as _inv
                with db(readonly=True) as conn:
                    dmap = _inv.diamonds_by_invoice(
                        conn, [r.get("sid") for r in rows
                               if r.get("src") == "invoices"])
                headers.insert(11, "💎 الماس\nجم")
                self._shown["diamonds"] = dict(dmap)
            self.table.setRowCount(0)
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            # توزيع العرض: البيان والجهة يأخذان الفائض، والأرقام ضيقة
            # مُحجِّم موحّد: يوزّع الأعمدة على العرض المتاح ويُعيد
            # الحساب تلقائياً مع أي تغيّر في حجم النافذة أو الشاشة.
            _cw = [
                8,    # التاريخ
                7,    # نوع العملية
                6,    # رقم السند
                19,   # الجهة / الحساب المقابل — اسمٌ كاملٌ لا كلمتان
                19,   # البيان
                6, 6, 7,      # مدين/دائن/رصيد ذهب
                6, 6, 7,      # مدين/دائن/رصيد نقد
                7,    # معاينة
            ]
            if dia_on:
                _cw[3] -= 3
                _cw[4] -= 3
                _cw.insert(11, 6)
            fit_columns(self.table, _cw)
            # ══ بناء الجدول دفعةً واحدة ══
            # **الخلل السابق**: زر معاينة QPushButton لكل صف — 500 صف
            # تعني 500 عنصر واجهة إضافي، وكل واحد يُنشئ تخطيطه وأنماطه
            # فيتجمّد النظام عند عرض حساب كثير الحركة.
            # الحل: عمود نصي بسيط، والمعاينة بالنقر المزدوج على الصف.
            # ══ صفُّ الإجمالي داخل الجدول ══
            # الإجماليات كانت في لوحاتٍ أسفل الشاشة وحدها، فمن طبع
            # الكشف أو صوّره لم يأخذ معه جُمَله. وصفُّ الختام في آخر
            # الجدول عُرفُ كل كشف حساب: يُقرأ مع آخر حركةٍ لا بعد
            # مسافة، ويُطبع معها.
            tgd_ = sum(float(r.get("gd") or 0) for r in rows
                       if r["op"] != "رصيد سابق")
            tgc_ = sum(float(r.get("gc") or 0) for r in rows
                       if r["op"] != "رصيد سابق")
            tcd_ = sum(float(r.get("cd") or 0) for r in rows
                       if r["op"] != "رصيد سابق")
            tcc_ = sum(float(r.get("cc") or 0) for r in rows
                       if r["op"] != "رصيد سابق")
            _keys = self._wo_keys(rows)
            self.table.setUpdatesEnabled(False)
            self.table.setSortingEnabled(False)
            try:
                self.table.setRowCount(len(rows) + (1 if rows else 0))
                # ══ هيئة الكشف: سطرٌ لكل حركة، وارتفاعٌ واحد ══
                # التاريخ والنوع والمستند تُوسَّط (طولها ثابت)، والاسم
                # والبيان يُحاذَيان اليمين كالنصّ العربي، والأرقام
                # تُحاذى اليمين فتصطفّ الآحاد تحت الآحاد وتُقارَن
                # خانةٌ بخانة. وما طال يُقصّ ويبقى كاملاً في التلميح.
                _C = QtCore.Qt.AlignCenter
                for i, r in enumerate(rows):
                    cellv = [
                        text_item(r["date"], _C), text_item(r["op"], _C),
                        text_item(r["doc_no"], _C), text_item(r["name"]),
                        text_item(r["desc"]),
                        num_item(self._g(r["gd"]) if r["gd"] else ""),
                        num_item(self._g(r["gc"]) if r["gc"] else ""),
                        num_item(self._g(r["gbal"])),
                        num_item(r["cd"] or ""), num_item(r["cc"] or ""),
                        num_item(r["cbal"]),
                        # كل حركةٍ لها معاينة: مستندها إن كان له قالب،
                        # وإلا قيدها نفسه (القيد اليومي والرواتب والجرد…)
                        text_item("👁" if (r.get("eid") or (
                            r.get("src") and r.get("sid"))) else "", _C),
                    ]
                    if dia_on:
                        _d = (dmap.get(r.get("sid"), 0.0)
                              if r.get("src") == "invoices" else 0.0)
                        cellv.insert(11, num_item(_d) if _d > 0
                                     else text_item(""))
                    for c, it in enumerate(cellv):
                        self.table.setItem(i, c, it)
                    self._tag_row(i, r, _keys)
                if rows:
                    last_g = rows[-1]["gbal"]
                    last_c = rows[-1]["cbal"]
                    tot = [
                        text_item("الإجمالي", _C), text_item("", _C),
                        text_item("", _C), text_item(""), text_item(""),
                        num_item(self._g(tgd_)), num_item(self._g(tgc_)),
                        num_item(self._g(last_g)),
                        num_item(_nf.f2(tcd_)), num_item(_nf.f2(tcc_)),
                        num_item(_nf.f2(last_c)), text_item("", _C),
                    ]
                    if dia_on:
                        # الصافي: ماس المبيعات ناقصاً ماس المرتجع
                        _net = sum(
                            dmap.get(r.get("sid"), 0.0)
                            * (-1 if "مرتجع" in (r["op"] or "") else 1)
                            for r in rows if r.get("src") == "invoices")
                        _ti = num_item(_net)
                        _ti.setToolTip("صافي الماس: المبيعات − المرتجع")
                        tot.insert(11, _ti)
                    self._sum_row(len(rows), tot)
                # 5.7.5: عمودا رصيد الذهب (7) ورصيد النقد (10) مظلّلان
                from ui.widgets.common import shade_balance
                shade_balance(self.table, (7, 10), skip_last=bool(rows))
            finally:
                self.table.setUpdatesEnabled(True)
            # الجهة (٣) والبيان (٤): يتّسعان لسطرين إن لزم،
            # وكل الصفوف ترتفع معاً فيبقى الجدول منتظماً
            ledger_rows(self.table, wrap_cols=(3, 4))
            self.table.setHorizontalScrollBarPolicy(
                QtCore.Qt.ScrollBarAlwaysOff)
            fit_columns(self.table)
            if rows:
                g, c = rows[-1]["gbal"], rows[-1]["cbal"]
            else:
                g = c = 0.0
            # إجماليات الحركة خلال الفترة (بلا الرصيد السابق)
            tgd = sum(float(r.get("gd") or 0) for r in rows
                      if r["op"] != "رصيد سابق")
            tgc = sum(float(r.get("gc") or 0) for r in rows
                      if r["op"] != "رصيد سابق")
            tcd = sum(float(r.get("cd") or 0) for r in rows
                      if r["op"] != "رصيد سابق")
            tcc = sum(float(r.get("cc") or 0) for r in rows
                      if r["op"] != "رصيد سابق")
            self.g_debit.set_value(_nf.f2(self._g(tgd)), "")
            self.g_credit.set_value(_nf.f2(self._g(tgc)), "")
            self._gold_titles(k)
            self.g_bal.set_value(
                _nf.f2(abs(self._g(g))),
                # العيار في عنوان القسم «الذهب — جم عيار k» (5.12.66)
                "مدين/عليه" if g >= 0 else "دائن/له")
            self.c_debit.set_value(_nf.f2(tcd))
            self.c_credit.set_value(_nf.f2(tcc))
            self.c_bal.set_value(
                _nf.f2(abs(c)),
                "مدين/عليه" if c >= 0 else "دائن/له")
            # الجهة/الحساب المقابل (3) والبيان (4): يُلفّان على أسطر
            self._show_latest()
        except Exception as e:
            err(self, e)

    def _show_latest(self):
        """ينزل بالكشف إلى **آخر** العمليات عند العرض.

        الكشف مرتّب زمنياً تصاعدياً، فيفتح على أقدم حركة — وهي أبعد ما
        يُسأل عنه. المحاسب يريد آخر ما جرى على الحساب ورصيده الأخير،
        وهما في آخر الصفوف. فيُنزل الجدول إليها ويُحدَّد آخر صف.
        """
        try:
            from ui.widgets.common import scroll_to_latest
            keep, self._stay = self._stay, None
            if keep is not None and self.rows:
                # بعد الحذف (على العملية التي تليها) أو بعد تعديل مستندٍ
                # والعودة: يبقى الكشف في موضعه لا يقفز إلى آخره
                self._go_row(min(keep[0], len(self.rows) - 1), keep[1])
                return
            scroll_to_latest(self.table)      # 5.11.3: بعد الرسم لا قبله
        except Exception:
            pass          # التمرير رفاهية عرض لا تُفشل الكشف

    def _go_row(self, r, pos):
        def go():
            try:
                sb = self.table.verticalScrollBar()
                self.table.setCurrentCell(r, 0)
                sb.setValue(min(pos, sb.maximum()))
                it = self.table.item(r, 0)
                if it is not None:
                    self.table.scrollToItem(it)      # ظاهرٌ على الأقل
            except Exception:
                pass
        go()
        for ms in (0, 120):
            QtCore.QTimer.singleShot(ms, go)

    def _selected(self):
        r = self.table.currentRow()
        if r < 0 or r >= len(self.rows):
            return None
        row = self.rows[r]
        return row if row.get("eid") else None

    def edit_doc(self):
        row = self._selected()
        if not row:
            err(self, "اختر سطر مستند من الكشف أولاً")
            return
        src = row.get("src") or "manual"
        sid = row.get("sid")
        eid = row.get("eid")
        # لا يوجد سطر بلا قيد: إن غاب معرّف المستند المصدري نفتح القيد
        # نفسه — فيُعكس أثره القديم ويُرحَّل الجديد بنفس الآلية.
        if not sid:
            if not eid:
                err(self, "هذا السطر رصيد افتتاحي ولا يقبل التعديل.")
                return
            src, sid = "manual", eid
        # قيد تسوية وزن طقم يُفتح بحواره لا بشاشة التوريد
        if journal.is_wo_adjust(src, row.get("desc")):
            src = "wo_adjust"
        if src not in EDITABLE:
            # لا نمنع المستخدم: نفتح القيد نفسه للتعديل اليدوي، فيُعكس
            # الأثر القديم ويُرحَّل الجديد بنفس آلية بقية المستندات.
            if not ask(self,
                       "هذا السطر ناتج عن عملية مجمّعة.\n\n"
                       "سيُفتح القيد المحاسبي نفسه للتعديل، وعند الحفظ "
                       "يُعكس الأثر القديم ويُرحَّل الجديد على كل "
                       "الحسابات المقابلة.\n\nالمتابعة؟"):
                return
            src, sid = "manual", eid
        if self.on_edit_doc:
            self.on_edit_doc(src, sid)

    def transfer_doc(self):
        """ينقل العملية المحددة لجهة أخرى — بنفس تاريخها ورقمها.

        **الضمان المحاسبي**: يُبدَّل الطرف المقابل فقط. التاريخ والرقم
        والمبالغ والأوزان تبقى كما هي، فتخرج من كشف الجهة القديمة
        وتدخل كشف الجديدة في مكانها الزمني نفسه — والميزان لا يتأثر
        لأن المبلغ لم يتغيّر.
        """
        try:
            from models import doc_transfer
            r = self._selected()
            if not r:
                raise ValueError("اختر سطراً من الكشف أولاً")
            src, sid = r.get("src"), r.get("sid")
            if not src or not sid:
                raise ValueError("هذا السطر بلا مستند مصدري")
            if not doc_transfer.can_transfer(src):
                raise ValueError(
                    "هذا النوع من المستندات لا يُنقل — النقل متاح "
                    "للفواتير والسندات والمشتريات والتسكير.")
            with db(readonly=True) as conn:
                info = doc_transfer.preview(conn, src, sid)
                ents = conn.execute(
                    "SELECT id, name, entity_type FROM entities"
                    " WHERE is_deleted=0 AND id<>? ORDER BY name",
                    (info["from_id"],)).fetchall()
            if not ents:
                raise ValueError("لا توجد جهة أخرى للنقل إليها")

            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("نقل العملية لحساب آخر")
            dlg.setMinimumWidth(440)
            cb = search_combo("اكتب اسم الجهة…")
            for e in ents:
                cb.addItem(
                    f"[{entities.TYPE_LABELS.get(e['entity_type'], '')}] "
                    f"{e['name']}", e["id"])
            note = QtWidgets.QLabel(
                f"العملية: {info['doc_no']}\n"
                f"التاريخ: {info['date']}  (لن يتغيّر)\n"
                f"من: {info['from_name']}\n"
                f"أسطر ستُنقل: {info['line_count']}\n\n"
                f"يُبدَّل الطرف المقابل فقط — المبالغ والأوزان "
                f"والتاريخ والرقم تبقى كما هي.")
            note.setWordWrap(True)
            reason = kit.LineEdit()
            reason.setPlaceholderText("سبب النقل (يُسجَّل في التدقيق)")
            box = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok
                | QtWidgets.QDialogButtonBox.Cancel)
            box.accepted.connect(dlg.accept)
            box.rejected.connect(dlg.reject)
            f = QtWidgets.QFormLayout()
            f.addRow(note)
            f.addRow("إلى الجهة:", cb)
            f.addRow("السبب:", reason)
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addLayout(f)
            lay.addWidget(box)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            new_id = cb.currentData()
            if new_id is None:
                raise ValueError("اختر الجهة المنقول إليها")
            with db() as conn:
                res = doc_transfer.transfer(
                    conn, src, sid, new_id, self.user["username"],
                    reason.text().strip())
            info2 = (f"نُقلت العملية {res['doc_no']} بتاريخ "
                     f"{res['date']}\n\n"
                     f"من: {res['from_name']}\n"
                     f"إلى: {res['to_name']}\n"
                     f"أسطر منقولة: {res['lines_moved']}\n\n"
                     f"التاريخ والمبالغ لم تتغيّر.")
            from ui.widgets.common import info as _info
            _info(self, info2)
            self.refresh()
        except Exception as e:
            err(self, e)

    def merge_docs(self):
        """يدمج فواتير مبيعات (أو مرتجع) من هذا الكشف في فاتورةٍ واحدة."""
        try:
            from ui.merge_invoices_dialog import (MergeInvoicesDialog,
                                                  candidates)
            sids = {r.get("sid") for r in self.rows
                    if r.get("src") == "invoices" and r.get("sid")}
            pre = set()
            for idx in self.table.selectionModel().selectedRows():
                i = idx.row()
                if 0 <= i < len(self.rows) \
                        and self.rows[i].get("src") == "invoices":
                    pre.add(self.rows[i]["sid"])
            with db(readonly=True) as conn:
                rows = candidates(conn, sids)
            # الدمج لفواتير جهةٍ واحدة: كشف حسابٍ عام (المبيعات مثلاً)
            # يجمع جهاتٍ كثيرة — فيُقصر على جهة الصف المحدد
            if len({r["customer_id"] for r in rows}) > 1:
                cust = {r["customer_id"] for r in rows if r["id"] in pre}
                if len(cust) != 1:
                    raise ValueError(
                        "هذا الكشف يجمع فواتير جهاتٍ مختلفة — حدّد فاتورةً"
                        " من الجهة المطلوبة أولاً، أو افتح كشف حسابها.")
                rows = [r for r in rows if r["customer_id"] in cust]
            if len(rows) < 2:
                raise ValueError("لا فاتورتان على الأقل في هذا الكشف للدمج"
                                 " — وسّع الفترة إن كانت خارجها.")
            dlg = MergeInvoicesDialog(self, self.user, rows, pre)
            if dlg.exec_() == QtWidgets.QDialog.Accepted:
                self.load()
        except Exception as e:
            err(self, e)

    def combined_preview(self):
        """فواتير مختارة من الكشف في فاتورةٍ واحدة — للعرض فقط (5.2.5).

        الأطقم (أرقام الباركود) في فاتورة والايطالي في فاتورة، ولكلٍّ من
        المبيعات والمرتجع قسمه. الصفوف المحدّدة في الكشف (Ctrl) تأتي
        مختارةً في النافذة."""
        try:
            sids = [r.get("sid") for r in self.rows
                    if r.get("src") == "invoices" and r.get("sid")]
            if not sids:
                raise ValueError("لا فواتير في هذا الكشف — اعرض الكشف أولاً")
            pre = set()
            for idx in self.table.selectionModel().selectedRows():
                i = idx.row()
                if 0 <= i < len(self.rows) \
                        and self.rows[i].get("src") == "invoices":
                    pre.add(self.rows[i]["sid"])
            q = ",".join("?" * len(sids))
            with db(readonly=True) as conn:
                rows = [dict(r) for r in conn.execute(
                    "SELECT i.id, i.invoice_no, i.invoice_date, i.kind,"
                    " COALESCE(i.trade,'sale') trade,"
                    " COALESCE(e.name,'—') party, COUNT(it.id) n,"
                    " COALESCE(SUM(it.registered_weight),0) wt"
                    " FROM invoices i LEFT JOIN entities e"
                    " ON e.id=i.customer_id LEFT JOIN invoice_items it"
                    f" ON it.invoice_id=i.id WHERE i.id IN ({q})"
                    " AND i.is_deleted=0 AND i.kind IN ('sale','sale_return')"
                    " GROUP BY i.id ORDER BY i.invoice_date, i.id", sids)]
            from models import invoices as _iv
            for r in rows:
                r["note"] = _iv.move_word(r["kind"], r["trade"],
                                          "مبيعات", "مرتجع")
            if not rows:
                raise ValueError("لا فواتير مبيعات أو مرتجع في هذا الكشف")
            from ui.sales_sets_screen import InvoicePicker
            dlg = InvoicePicker(
                rows, pre, self, title="معاينة مجمّعة — اختر الفواتير",
                ok_text="👁 معاينة",
                hint="ضع علامةً على الفواتير التي تريد رؤيتها فاتورةً واحدة:"
                     " الأطقم في فاتورة والايطالي في فاتورة. عرضٌ وطباعةٌ"
                     " فقط — الفواتير في الكشف تبقى كما هي.")
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            ids = dlg.chosen()
            if not ids:
                raise ValueError("لم تُختر فواتير")
            from services import print_manager
            # 5.3.1: الفاتورة المجمّعة أو صور موديلاتها مجمّعة
            menu = QtWidgets.QMenu(self)
            a_inv = menu.addAction("📄 الفاتورة المجمّعة")
            a_mdl = menu.addAction("🖼 صور الموديلات مجمّعة")
            picked = menu.exec_(QtGui.QCursor.pos())
            if picked is a_mdl:
                from ui.widgets.common import preview_photos
                preview_photos(self, "invoices_models_combined", 0,
                               invoice_ids=ids)
            elif picked is a_inv:
                print_manager.preview_document(self, "invoices_combined", 0,
                                               invoice_ids=ids)
        except Exception as e:
            err(self, e)

    def resell_doc(self):
        """عكس نوع الفاتورة المحددة (5.11.20 — كان «مبيعات من المرتجع»).

        يعرف النظام نوع الفاتورة وجهتها ويعرضهما، وتحتهما النوع المعاكس:
        مبيعاتٌ ← مرتجع، ومرتجعٌ ← مبيعات. والجهة نفسها افتراضاً أو غيرها
        (مرتجعٌ من خالد ثم بيعٌ لمحمد). تصدر فاتورةٌ حقيقية بالأطقم نفسها
        (`operations.flip_invoice`) فتتبعها حركة كل طقم والأرصدة."""
        try:
            r = self._selected()
            sid = r.get("sid") if r else None
            src = r.get("src") if r else None
            if not (r and src in ("invoices", "vouchers") and sid):
                raise ValueError("حدّد فاتورة مبيعات أو مرتجع، أو سند قبض أو"
                                 " صرف، من الكشف أولاً")
            is_v = src == "vouchers"
            with db(readonly=True) as conn:
                pv = (operations.flip_voucher_preview(conn, int(sid)) if is_v
                      else operations.flip_preview(conn, int(sid)))
                ents = conn.execute(
                    "SELECT id, name, entity_type FROM entities"
                    " WHERE is_deleted=0 AND entity_type<>'internal'"
                    " ORDER BY name").fetchall()
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("عكس النوع")
            dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
            dlg.setMinimumWidth(520)
            u = kv.unit()
            if is_v:
                gl = " · ".join(f"{_nf.f2(w)} عيار {k}" for w, k in pv["gold"])
                det = ((f"ذهب: {gl}" if gl else "")
                       + (" · " if gl and pv["cash"] else "")
                       + (f"نقد: {_nf.f2(pv['cash'])} ريال" if pv["cash"] else ""))
            else:
                det = (f"البنود: {pv['items']} · الوزن "
                       f"{_nf.f2(kv.g(pv['weight']))} {u} · الأجور "
                       f"{_nf.f2(pv['wages'])} ريال")
            head = QtWidgets.QLabel(
                f"<b>العملية:</b> {pv['label']} — رقم {pv['no']} بتاريخ "
                f"{pv['date']}<br><b>الجهة:</b> {pv['party']}<br>"
                f"<b>{det}</b>")
            head.setWordWrap(True)
            arrow = QtWidgets.QLabel(
                f"⇩ تصبح: <b style='font-size:15pt'>{pv['to_label']}</b>")
            arrow.setAlignment(QtCore.Qt.AlignCenter)
            arrow.setStyleSheet("padding:8px;border:1px solid #c9a24a;"
                                "border-radius:8px")
            cb = search_combo("اكتب اسم الجهة…")
            for e in ents:
                tag = " (نفس الجهة)" if e["id"] == pv["party_id"] else ""
                cb.addItem(f"[{entities.TYPE_LABELS.get(e['entity_type'], '')}]"
                           f" {e['name']}{tag}", e["id"])
            if is_v and not pv["party_id"]:
                cb.insertItem(0, f"{pv['party']} (نفس الحساب)", None)
                cb.setCurrentIndex(0)
            else:
                cb.setCurrentIndex(cb.findData(pv["party_id"]))
            day = date_edit()
            reason = kit.LineEdit()
            reason.setPlaceholderText("ملاحظة تُضاف لبيان الفاتورة (اختياري)")
            if is_v:
                what = ("يخرج الذهب والنقد من الصندوق إلى الجهة"
                        if pv["to_kind"] == "payment" else
                        "يدخل الذهب والنقد إلى الصندوق من الجهة")
                note = QtWidgets.QLabel(
                    f"يصدر {pv['to_label']} جديد بأسطر السند نفسها (الأعيرة "
                    f"والأوزان والنقد والصندوق والخصم) — {what}، ويتحرّك رصيد "
                    "الجهة وصندوق الكسر بعياره كأي سند. والسند الأصلي يبقى كما "
                    "هو، ولا يُعكس مرتين.")
            else:
                what = ("ترجع الأطقم إلى الخزنة وينقص ما على الجهة"
                        if pv["to_kind"] == "sale_return" else
                        "تخرج الأطقم بالبيع ويزيد ما على الجهة")
                note = QtWidgets.QLabel(
                    f"تصدر فاتورة {pv['to_label']} جديدة بالأطقم نفسها وأوزانها "
                    f"وأجورها — {what}، وتتبعها حركة كل طقم كأي عملية. والفاتورة "
                    f"الأصلية تبقى كما هي، ولا تُعكس مرتين. (0010 و00010 "
                    f"تجميعيان يُرتجعان من أي جهة)")
            note.setWordWrap(True)
            note.setObjectName("cardSub")
            box = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok
                | QtWidgets.QDialogButtonBox.Cancel)
            box.button(QtWidgets.QDialogButtonBox.Ok).setText(
                f"إصدار {pv['to_label']}")
            box.accepted.connect(dlg.accept)
            box.rejected.connect(dlg.reject)
            f = QtWidgets.QFormLayout()
            f.addRow(head)
            f.addRow(arrow)
            f.addRow("الجهة:", cb)
            f.addRow("التاريخ:", day)
            f.addRow("ملاحظة:", reason)
            f.addRow(note)
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addLayout(f)
            lay.addWidget(box)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            new_id = cb.currentData()
            if new_id is None and not (is_v and not pv["party_id"]):
                raise ValueError("اختر الجهة")
            with db() as conn:
                if is_v:
                    res = operations.flip_voucher(
                        conn, pv["id"], new_id, self.user["username"],
                        dstr(day), reason.text().strip())
                else:
                    res = operations.flip_invoice(
                        conn, pv["id"], new_id, self.user["username"],
                        dstr(day), reason.text().strip())
            self.load()
            what = "" if is_v else f" ({res['items']} بنداً)"
            if ask(self, f"صدر {res['label']} {res['new_no']} لـ«{res['to']}»"
                         f"{what} — عكسَ {pv['label']} {res['from_no']}."
                         "\n\nمعاينته وطباعته؟"):
                from services import print_manager
                print_manager.preview_document(
                    self, "voucher" if is_v else "invoice", res["new_id"])
        except Exception as e:
            err(self, e)

    def delete_doc(self):
        """يحذف عملية السطر المحدد (5.12.107).

        البيع والمرتجع والقبض والصرف والقيد والتسكير تُحذف ويتحرّر رقمها
        للمستند التالي، والفاتورة الضريبية تُعكس بمرتجع (لا تُحذف نظاماً)،
        وما سواها يُحذف بأثره كاملاً — وما لا يُحذف يُقال سببه."""
        if not getattr(self, "_delete_ok", True):
            return
        row = self._selected()
        if not row:
            err(self, "اختر سطر العملية من الكشف أولاً")
            return
        from models import doc_delete
        try:
            text = doc_delete.confirm_text(int(row["eid"]))
            if not ask(self, self._row_line(row) + "\n\n" + text,
                       "حذف العملية"):
                return
            at = (self.table.currentRow(),
                  self.table.verticalScrollBar().value())
            msg = doc_delete.delete_document(int(row["eid"]),
                                             self.user["username"])
            self._stay = at
            self.load()
            self._stay = None
            info(self, msg)
        except Exception as e:
            err(self, e)

    def _row_line(self, row):
        """«2026-12-26 · مبيعات S-00012 · محل الياسمين · ذهب 12.40 · نقد …» —
        أي عمليةٍ ستُحذف بالضبط، قبل التأكيد."""
        g = (abs(float(row.get("gd") or 0) - float(row.get("gc") or 0))
             or float(row.get("gold") or 0))
        c = (abs(float(row.get("cd") or 0) - float(row.get("cc") or 0))
             or float(row.get("cash") or 0))
        who = str(row.get("name") or row.get("accounts") or "").strip()
        op = f"{row.get('op') or ''} {row.get('doc_no') or ''}".strip()
        if journal.is_wo_adjust(row.get("src"), row.get("desc")):
            op = str(row.get("desc") or op)
        return " · ".join(p for p in (
            str(row.get("date") or "")[:10], op,
            who if who != "—" else "",
            f"ذهب {_nf.f2(self._g(g))}" if g >= 0.0005 else "",
            f"نقد {_nf.f2(c)}" if c >= 0.005 else "") if p)

    def preview_selected(self):
        from services import print_manager
        """يعاين مستند الصف المحدد (نقر مزدوج أو زر المعاينة)."""
        try:
            i = self.table.currentRow()
            rows = getattr(self, "rows", [])
            if not (0 <= i < len(rows)):
                return
            target = _doc_target(rows[i], print_manager.BUILDERS)
            if target is None:
                return
            self._preview(*target)
        except Exception as e:
            err(self, e)

    # ══════════════════════════════════════════════════════════════
    #  دفتر اليومية — كل عمليات الفترة بلا تحديد حساب
    # ══════════════════════════════════════════════════════════════

    # ══ «عرض ▾» في لوحة رصيد الذهب (5.12.57) ══
    def _held_kw(self):
        if not self._held:
            raise ValueError("اختر حساب جهةٍ (عميل · مندوب · مورد …) ثم «عرض»")
        # ما بقي عنده حتى نهاية الفترة: كل بيعه ومرتجعه حتى «إلى»
        return {"date_from": None, "date_to": dstr(self.d_to),
                "karat": self._k()}

    def _gold_titles(self, k):
        """عنوانا مدين/دائن الذهب بعيار العرض (مدين ذهب 18…)."""
        self.g_debit.title_lbl.setText(f"مدين ذهب {k}")
        self.g_credit.title_lbl.setText(f"دائن ذهب {k}")

    def show_held_photos(self):
        """صور ما بقي عند الجهة — قالب لوحة «الصافي» في تحليل المبيعات."""
        try:
            kw = self._held_kw()
            from ui.widgets.common import preview_photos
            preview_photos(
                self, "panel_photos", self._held[0], panel="net_sold",
                merged=True, title=f"المتبقي عند {self._held[1]}",
                total=self.g_bal.value_lbl.text(), **kw)
        except Exception as e:
            err(self, e)

    def show_held_report(self):
        """تقريرٌ بأرقام الباركود المتبقية عند الجهة وأوزانها — قالب تحليل
        المبيعات بلوحة «الصافي» وحدها مفصّلةً بلا تكرار."""
        try:
            kw = self._held_kw()
            from services import print_manager
            print_manager.preview_document(
                self, "customer_analytics", self._held[0],
                visible=["net_sold"], expanded=["net_sold"],
                merged=["net_sold"], mode="detail", **kw)
        except Exception as e:
            err(self, e)

    def _load_day_book(self):
        """يعرض كل مستندات الفترة على جميع الحسابات.

        الغرض عملي: بعد جرد أو مراجعة يظهر فرق، فيُراد معرفة ما جرى
        في يوم بعينه دون معرفة حسابه مسبقاً. كشف الحساب لا يجيب عن
        هذا لأنه يشترط حساباً، والرصيد التراكمي بلا معنى عبر الحسابات.
        """
        self._held = None
        self.btn_gview.setVisible(False)
        d1, d2 = dstr(self.d_from), dstr(self.d_to)
        if d1 > d2:
            raise ValueError("تاريخ «من» بعد تاريخ «إلى»")
        kind = self.op_kind.currentData()
        with db(readonly=True) as conn:
            rows = journal.day_book(conn, d1, d2, kind)
        self.rows = rows
        self._shown = {"day_book": True}

        k = self._k()
        headers = ["التاريخ", "نوع\nالعملية", "رقم\nالسند",
                   "الحسابات المتأثرة", "البيان",
                   f"إجمالي\nذهب {k}", "إجمالي\nنقد", "المستخدم", "معاينة"]
        self.table.setRowCount(0)
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        fit_columns(self.table, [9, 8, 8, 26, 20, 8, 8, 8, 5])

        _keys = self._wo_keys(rows)
        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        try:
            self.table.setRowCount(len(rows) + (1 if rows else 0))
            _C = QtCore.Qt.AlignCenter
            for i, r in enumerate(rows):
                cellv = [
                    text_item(r["date"], _C), text_item(r["op"], _C),
                    text_item(r["doc_no"], _C), text_item(r["accounts"]),
                    text_item(r["desc"]),
                    num_item(f"{_nf.f2(self._g(r['gold']))}" if r["gold"] else ""),
                    num_item(f"{_nf.f2(r['cash'])}" if r["cash"] else ""),
                    text_item(r["who"], _C),
                    text_item("👁" if (r.get("src") and r.get("sid")) else "",
                              _C),
                ]
                for c, it in enumerate(cellv):
                    self.table.setItem(i, c, it)
                self._tag_row(i, r, _keys)
            if rows:
                # صفُّ الختام هنا أيضاً: اليومية تُطبع كما يُطبع الكشف
                self._sum_row(len(rows), [
                    text_item("الإجمالي", _C), text_item("", _C),
                    text_item("", _C), text_item(""), text_item(""),
                    num_item(f"{_nf.f2(self._g(sum(r['gold'] for r in rows)))}"),
                    num_item(f"{_nf.f2(sum(r['cash'] for r in rows))}"),
                    text_item("", _C), text_item("", _C),
                ])
        finally:
            self.table.setUpdatesEnabled(True)
        ledger_rows(self.table, wrap_cols=(3, 4))
        self.table.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        fit_columns(self.table)

        tg = sum(r["gold"] for r in rows)
        tc = sum(r["cash"] for r in rows)
        self.g_debit.set_value(_nf.f2(self._g(tg)), "")
        self._gold_titles(k)
        self.g_credit.set_value("—")
        self.g_bal.set_value(f"{len(rows):,}", "عدد المستندات")
        self.c_debit.set_value(_nf.f2(tc))
        self.c_credit.set_value("—")
        self.c_bal.set_value(f"{len(rows):,}", "عدد المستندات")
        # الحسابات المتأثرة (3) والبيان (4)
        self._show_latest()
        if not rows:
            info(self, f"لا توجد عمليات بين {d1} و{d2}.")

    def _reload_keep_place(self):
        try:
            # 5.12.107: كان النزول إلى آخر الكشف (بعد الرسم) يغلب العودة إلى
            # الموضع — فيُطلب الموضع من `load` نفسها. ومن كان في آخره
            # (سطر الإجمالي) يبقى في آخره
            row = self.table.currentRow()
            if 0 <= row < len(self.rows):
                self._stay = (row, self.table.verticalScrollBar().value())
            self.load()
            self._stay = None
        except Exception:
            pass

    def refresh(self):
        with db(readonly=True) as conn:
            self.accounts = list_postable(conn)
        current = self.account.currentData()
        self.account.blockSignals(True)
        self.account.clear()
        # خيار «كل الحسابات» أولاً: يعرض عمليات الفترة كلها بلا تحديد
        # حساب — للبحث عن خطأ لا يُعرف حسابه مسبقاً.
        self.account.addItem("★ كل الحسابات — عمليات الفترة كاملةً",
                             journal.ALL_ACCOUNTS)
        for a in self.accounts:
            self.account.addItem(f"{a['code']} — {a['name']}", a["code"])
        if current is not None:
            idx = self.account.findData(current)
            if idx >= 0:
                self.account.setCurrentIndex(idx)
                # العودة بـ«رجوع» بعد تعديل مستندٍ من الكشف: يُعاد
                # الكشف بأرقامه الجديدة في الموضع نفسه من الجدول
                if self.table.rowCount():
                    QtCore.QTimer.singleShot(0, self._reload_keep_place)
        else:
            # عند فتح الشاشة تبقى قائمة البحث فارغة تماماً حتى يبحث
            # المستخدم ويختار حساباً بنفسه.
            self.account.setCurrentIndex(-1)
            if hasattr(self.account, "lineEdit") and self.account.lineEdit():
                self.account.lineEdit().clear()
            self.table.setRowCount(0)
        self.account.blockSignals(False)
