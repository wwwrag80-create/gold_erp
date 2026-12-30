# -*- coding: utf-8 -*-
"""العملاء — المبيعات والمرتجع والسداد والباقي لكل عميل.

5.12.102: وفوقها **الجهة** — 5.12.106: كل جهةٍ تحتها حسابات: العملاء ·
الموردون · الشركاء · الموظفون · العمال · الجهات الأخرى · وكل نوعٍ أنشأه
المستخدم أو مجموعةٍ أضافها في الدليل (`customer_board.party_types`). ومن نشتري منهم تنعكس شاشتهم: مشترياتنا منهم ومرتجعنا وما
سدّدناه لهم والباقي لهم (`customer_board.mode_of`).

شاشةٌ تجيب عن سؤال الإدارة: **من يسدّد ومن يتأخّر؟**

┌ شريطٌ واحد: الفترة (أو منذ البداية) · بحث · إخفاء من لا حركة له
├ لوحاتٌ خمس: العملاء · المبيعات · المرتجع · السداد · الباقي
├ ثلاثة تبويبات:
│     الذهب  — الأرقام وزناً بعيار المصنع
│     النقد  — الأجور والضريبة بالريال
│     نظرةٌ عامة — الباقيان ذهباً ونقداً جنباً إلى جنب، وتقديرٌ لكلٍّ
└ سطرٌ هادئ أسفل الجدول يفصّل العميل المحدَّد

والعملاء المسجّلون يظهرون وحدهم، ويُضاف إليهم أي حسابٍ من الشجرة بزرّ
«إضافة حساب» — ويبقى مضافاً بين الجلسات. نقرةٌ مزدوجة تفتح كشف الحساب.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import customer_board as cb
from services import karat_view as kv
from ui import theme
from ui.widgets.common import (StatChip as Card, ask, big_label, date_edit, dstr, err,
                               fill, info, load_pref, make_table, save_pref,
                               search_combo, tab_widget, title_label)
from ui.widgets.table_fit import fit_columns
from ui.widgets.table_tools import (TOTAL_ROLE, enhance, export_csv,
                                    total_row)
from services import numfmt as _nf
from ui.widgets.common import guard_click
from ui.widgets.common import live_search
from services import work_year as _wy

ACC_ROLE = QtCore.Qt.UserRole + 11          # معرّف الحساب في خلية الاسم

# أعمدة تبويبَي الذهب والنقد — بالترتيب الذي تُقرأ به المعادلة
SIDE_COLS = ["العميل", "رصيد سابق", "المبيعات", "المرتجع",
             "صافي المبيعات", "السداد", "حركات أخرى", "الباقي",
             "نسبة المرتجع", "نسبة السداد", "آخر سداد", "التقدير"]
# الأقسام المنقولة من «التحليل والدراسات» (4.31)
SECTIONS = [
    ("ملف الجهة", "ui.reports.dossier_screen", "DossierScreen"),
    ("أعمار الديون", "ui.reports.aging_screen", "AgingScreen"),
]

SIDE_W = [22, 8, 9, 8, 9, 9, 8, 9, 8, 8, 11, 7]
C_OPEN, C_OTHER = 1, 6

OVER_COLS = ["العميل", "الجوال", "عدد الفواتير", "آخر بيع", "آخر سداد",
             "منذ آخر سداد", "الباقي ذهباً", "تقدير الذهب",
             "الباقي نقداً", "تقدير النقد"]
OVER_W = [19, 10, 7, 11, 11, 8, 9, 8, 9, 8]

C_GRADE = 11                      # «التقدير» — حكمٌ على سدادهم لنا
OG_GOLD, OG_CASH = 7, 9           # والتقديران في «نظرة عامة»

# 5.12.102: شرح الأعمدة حين نشتري من الجهة — العملية معكوسة
BUY_HINTS = {
    "رصيد سابق": "ما كان لهم قبل بداية الفترة، ومعه الرصيد الافتتاحي",
    "المشتريات": "ما اشتريناه منهم في الفترة: فواتير المشتريات (العادية "
                 "والضريبية والتشغيلية)، وسندات القبض (ما استلمناه منهم فصار "
                 "لهم)، وقيودٌ يومية جعلتهم دائنين مقابل جهةٍ أو بضاعةٍ أو "
                 "مصروف",
    "المرتجع": "ما أرجعناه لهم بفواتير مرتجع المشتريات",
    "صافي المشتريات": "المشتريات − المرتجع: صافي ما اشتريناه في الفترة",
    "السداد": "ما سدّدناه لهم: سندات الصرف (ومعها خصم السند)، والتسكير، "
              "وما سُدّد بقيدٍ يومي",
    "حركات أخرى": "تسويةٌ أو قيدٌ لا يُصنَّف أو فاتورة بيعٍ لهم — (+) تزيد "
                  "ما لهم و(−) تنقصه",
    "الباقي": "رصيدٌ سابق + صافي المشتريات − السداد + حركاتٌ أخرى = رصيد "
              "الحساب في دفتر الأستاذ: موجبٌ لهم علينا، وسالبٌ لنا عليهم",
    "نسبة المرتجع": "المرتجع ÷ (رصيد سابق + المشتريات)",
    "نسبة السداد": "السداد ÷ المستحق لهم (رصيد سابق + صافي المشتريات)",
    "آخر سداد": "تاريخ آخر ما سدّدناه لهم حتى نهاية الفترة",
}

# 5.12.106: وللموظف والعامل — راتبه وأجره لا بضاعته
STAFF_HINTS = dict(BUY_HINTS, **{
    "المستحقات": "ما استحقوه في الفترة: الرواتب والأجور من مسير الرواتب أو "
                 "بقيدٍ يومي",
    "المرتجع": "قيدٌ يومي جعلهم مدينين مقابل جهةٍ أو بضاعة",
    "صافي المستحقات": "المستحقات − المرتجع",
    "السداد": "ما صرفناه لهم: السلف والرواتب وسندات الصرف — ذهباً أو نقداً — "
              "بعد طرح ما أعادوه بسند قبض",
    "الباقي": "رصيدٌ سابق + صافي المستحقات − السداد + حركاتٌ أخرى = رصيد "
              "حسابيه (السلف والمستحقات) معاً: موجبٌ لهم علينا، وسالبٌ لنا "
              "عليهم",
    "نسبة المرتجع": "المرتجع ÷ (رصيد سابق + المستحقات)",
    "نسبة السداد": "السداد ÷ المستحق لهم (رصيد سابق + صافي المستحقات)",
})

HINTS = {
    "رصيد سابق": "الرصيد قبل بداية الفترة، ومعه الرصيد الافتتاحي للعميل: "
                 "بطاقته، وأرصدة أول المدة، والقيد اليومي الذي طرفه "
                 "المقابل «الأرصدة الافتتاحية»",
    "المبيعات": "فواتير البيع في الفترة، وسندات الصرف (ما صُرف له فصار "
                "عليه)، وقيودٌ يومية جعلته مديناً مقابل جهةٍ أو بضاعةٍ أو "
                "صندوق — وفي النقد: قيمة ما سُكّر من ذهبه",
    "المرتجع": "ما رجع من العميل بفواتير المرتجع",
    "صافي المبيعات": "المبيعات − المرتجع: صافي ما بِيع له في الفترة "
                     "(والرصيد السابق يُضاف إلى الباقي)",
    "السداد": "ما قبضناه من العميل: سندات القبض (ومعها خصم السند)،"
              " والتسكير (ذهبٌ سُوّي بسعره)، وما سُدّد بقيدٍ يومي"
              " — والجدول مرتّبٌ بالأعلى سداداً",
    "حركات أخرى": "تسويةٌ أو قيدٌ يومي لا يُصنَّف — (+) تزيد ما على "
                  "العميل و(−) تنقصه (سند الصرف صار في «المبيعات»)",
    "الباقي": "رصيدٌ سابق + صافي المبيعات − السداد + حركاتٌ أخرى = "
              "رصيد الحساب في دفتر الأستاذ: موجبٌ على العميل، وسالبٌ له",
    "نسبة المرتجع": "المرتجع ÷ (رصيد سابق + المبيعات)",
    "نسبة السداد": "السداد ÷ المستحق (رصيد سابق + صافي المبيعات)",
    "آخر سداد": "تاريخ آخر سداد حتى نهاية الفترة: سند قبض أو تسكير أو قيدٌ يومي",
    "التقدير": "مسدَّد: لا شيء عليه · ممتاز: ٨٠٪–١٠٠٪ · جيد: ٦٠٪–٨٠٪"
               " · مقبول: ٤٠٪–٦٠٪ · سيء: أقل من ٤٠٪",
}


def _pal():
    try:
        return theme.palette(theme.current_theme())
    except Exception:
        return theme.LIGHT


class CustomersScreen(QtWidgets.QWidget):
    def __init__(self, user, on_drill_account=None):
        super().__init__()
        self.user = user
        self.on_drill_account = on_drill_account
        self.res = None
        self._sorters = {}

        # ── الجهة ونشاطها (5.12.102) ──
        self.party = kit.ComboBox()
        self.party.setMinimumWidth(170)
        self.party.setMaximumWidth(280)      # لا تتمدّد مع عرض الشاشة
        self.party.setToolTip(
            "أي الجهات تعرض: العملاء، الموردين، الشركاء، الموظفين… وكل جهةٍ"
            " تضيفها وتحتها حسابات تظهر هنا وحدها — يُحفظ اختيارك")
        # 5.12.111: بأبٍ من أول لحظة — `_sync_mode` يُظهرهما قبل وضعهما في
        # الشاشة، وعنصرٌ بلا أبٍ يُظهَر يومض نافذةً مستقلة ثم يختفي (ويندوز)
        self.mode = kit.ComboBox(self)
        self.mode.addItem("نبيع لهم (مبيعات)", cb.SALE)
        self.mode.addItem("نشتري منهم (مشتريات)", cb.BUY)
        self.mode.setToolTip("نشاط هذه الجهات — يُحفظ لكل نوعٍ وحده")
        self.mode.setMaximumWidth(260)
        self.mode_lbl = QtWidgets.QLabel("نشاطهم:", self)
        self._fill_parties(load_pref("customers.party", "customer"))
        self.party.currentIndexChanged.connect(self._party_changed)
        self.mode.activated.connect(self._mode_changed)

        # ── الشريط ──
        self.since_start = kit.CheckBox("منذ البداية")
        self.since_start.setToolTip(
            "كل حركة العميل منذ فتح حسابه — بلا «رصيد سابق»")
        self.d_from = date_edit()
        self.d_from.setDate(
            _wy.qstart())
        self.d_to = date_edit()
        self.search = kit.LineEdit()
        self.search.setPlaceholderText("🔍 ابحث بالاسم أو رقم الحساب…")
        self.search.setClearButtonEnabled(True)
        self.hide_idle = kit.CheckBox("إخفاء من لا حركة له")
        # 5.11.18: الترتيب باختيار المستخدم — الأعلى رصيداً أو الأعلى سداداً
        self.sort_by = kit.ComboBox()
        for lbl, key in (("الأعلى سداداً", "paid"),
                         ("الأعلى رصيداً (الباقي)", "remaining"),
                         ("الأعلى مبيعات", "sales"), ("بالاسم", "name")):
            self.sort_by.addItem(lbl, key)
        self.sort_by.setToolTip("ترتيب الأسماء في الجداول والطباعة")
        i = self.sort_by.findData(load_pref("customers.sort", "paid"))
        self.sort_by.setCurrentIndex(max(i, 0))
        self.sort_by.currentIndexChanged.connect(self._sort_changed)
        btn_load = kit.PushButton("↻ تحديث")
        btn_load.clicked.connect(self.refresh)

        self.since_start.setChecked(
            load_pref("customers.since_start", "1") == "1")
        self.hide_idle.setChecked(
            load_pref("customers.hide_idle", "1") == "1")
        self.d_from.setEnabled(not self.since_start.isChecked())
        self.since_start.toggled.connect(self._since_toggled)
        self.hide_idle.toggled.connect(self._hide_toggled)
        live_search(self.search, self._render)
        self.d_from.dateChanged.connect(self._dates_changed)
        self.d_to.dateChanged.connect(self._dates_changed)

        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(QtWidgets.QLabel("من:"))
        bar.addWidget(self.d_from)
        bar.addWidget(QtWidgets.QLabel("إلى:"))
        bar.addWidget(self.d_to)
        bar.addWidget(self.since_start)
        bar.addSpacing(10)
        bar.addWidget(self.search, 1)
        bar.addWidget(self.hide_idle)
        bar.addWidget(QtWidgets.QLabel("الترتيب:"))
        bar.addWidget(self.sort_by)
        bar.addWidget(btn_load)

        # ── اللوحات ──
        self.c_count = Card("العملاء", "")
        self.c_sales = Card("المبيعات", "")
        self.c_ret = Card("المرتجع", "")
        self.c_paid = Card("السداد", "")
        self.c_rem = Card("الباقي على العملاء", "", summary=True)
        # لوحاتٌ مدمجة بسطرٍ واحد — المساحة للجدول
        cards = QtWidgets.QHBoxLayout()
        cards.setSpacing(6)
        for c in (self.c_count, self.c_sales, self.c_ret, self.c_paid,
                  self.c_rem):
            cards.addWidget(c, 1)

        # ── الجداول ──
        self.t_gold = self._table("customers_gold", SIDE_W)
        self.t_cash = self._table("customers_cash", SIDE_W)
        self.t_over = self._table("customers_over", OVER_W)
        self.tabs = tab_widget()
        self.tabs.addTab(self.t_gold, f"الذهب ({kv.unit()})")
        self.tabs.addTab(self.t_cash, "النقد (ريال)")
        self.tabs.addTab(self.t_over, "نظرة عامة")
        try:
            self.tabs.setCurrentIndex(int(load_pref("customers.tab", "0")))
        except Exception:
            pass
        self._pick_tab = True        # القسم يُختار عند الفتح وتغيير الجهة
        self.tabs.currentChanged.connect(self._tab_changed)

        # ── الأزرار ──
        btn_add = kit.PushButton("➕ إضافة حساب من الشجرة")
        btn_add.setToolTip(
            "يضيف أي حسابٍ من دليل الحسابات إلى اللوحة — ويبقى مضافاً")
        btn_add.clicked.connect(self.add_account)
        self.btn_remove = kit.PushButton("✕ إخراج الحساب المضاف")
        self.btn_remove.setObjectName("ghost")
        self.btn_remove.setToolTip(
            "يُخرج الحساب المحدّد من اللوحة (للحسابات المضافة وحدها)")
        self.btn_remove.clicked.connect(self.remove_account)
        self.btn_remove.setEnabled(False)
        btn_ledger = kit.PushButton("📄 كشف الحساب")
        btn_ledger.setObjectName("ghost")
        btn_ledger.clicked.connect(self.open_ledger)
        btn_detail = kit.PushButton("🔍 تفصيل الحركة")
        btn_detail.setObjectName("ghost")
        btn_detail.setToolTip(
            "كل قيدٍ للاسم المحدد، والعمود الذي حُسب فيه ولماذا —\n"
            "فالقيد اليومي يُقرأ بحسابه المقابل: مبيعات (أو مشتريات) أو مرتجع أو "
            "سداد أو رصيد سابق")
        btn_detail.clicked.connect(self.show_detail)
        btn_print = kit.PushButton("🖨 معاينة وطباعة")
        btn_print.clicked.connect(self.print_report)
        btn_export = kit.PushButton("⬇ تصدير Excel")
        btn_export.setObjectName("ghost")
        btn_export.setToolTip("يحفظ التبويب المعروض ملفاً يفتحه Excel")
        btn_export.clicked.connect(self._export_current)
        tools = QtWidgets.QHBoxLayout()
        tools.addWidget(btn_add)
        tools.addWidget(self.btn_remove)
        tools.addStretch(1)
        tools.addWidget(btn_detail)
        tools.addWidget(btn_ledger)
        tools.addWidget(btn_export)
        tools.addWidget(btn_print)

        self.detail = big_label("اختر اسماً لترى تفاصيله.")
        self.detail.setWordWrap(True)

        # ══ أقسام الشاشة (4.31) ══ «المبيعات والسداد» كما كانت، ومعها
        # «ملف الجهة» و«أعمار الديون» — نُقلا من التحليل والدراسات:
        # من يسأل «كم على فلان» يسأل بعدها «منذ متى» و«ماذا أخذ».
        self._main_page = QtWidgets.QWidget()
        lay = QtWidgets.QVBoxLayout(self._main_page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.intro = QtWidgets.QLabel("")
        self.intro.setObjectName("cardSub")
        self.intro.setWordWrap(True)
        who = QtWidgets.QHBoxLayout()
        who.setSpacing(6)
        who.addWidget(QtWidgets.QLabel("الجهة:"))
        who.addWidget(self.party)
        who.addWidget(self.mode_lbl)
        who.addWidget(self.mode)
        who.addSpacing(8)
        who.addWidget(self.intro, 1)
        who.addStretch(0 if self.intro.isVisibleTo(self) else 1)
        lay.addLayout(who)
        lay.addLayout(bar)
        # 5.11.19: شريط المتأخرين في السداد — لا يظهر إلا إن وُجدوا
        self.late_bar = kit.PushButton("")
        self.late_bar.setObjectName("danger")
        self.late_bar.setToolTip("العملاء الذين عليهم رصيد ولم يسدّدوا منذ مدةٍ"
                                 " تحددها — انقر للقائمة")
        self.late_bar.clicked.connect(self.show_late)
        self.late_bar.hide()
        self._late = []
        lay.addWidget(self.late_bar)
        lay.addLayout(cards)
        lay.addWidget(self.tabs, 1)
        lay.addWidget(self.detail)
        lay.addLayout(tools)
        self.foot_note = QtWidgets.QLabel("")
        self.foot_note.setObjectName("cardSub")
        self.foot_note.setWordWrap(True)
        lay.addWidget(self.foot_note)

        self._built = {}
        self.sections = tab_widget()
        self.sections.addTab(self._main_page, "المبيعات والسداد")
        for label, _m, _c in SECTIONS:
            holder = QtWidgets.QWidget()
            QtWidgets.QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
            self.sections.addTab(holder, label)
        self.sections.currentChanged.connect(self._ensure_section)
        from ui.widgets import plan_tabs
        plan_tabs.apply(self.sections, "العملاء — المبيعات والسداد",
                        ["المبيعات والسداد"] + [s[0] for s in SECTIONS])
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(6, 4, 6, 4)
        outer.setSpacing(4)
        self.title = title_label("العملاء — المبيعات والسداد")
        outer.addWidget(self.title)
        outer.addWidget(self.sections, 1)
        self._apply_terms()

    # ══════════ الجهة ونشاطها (5.12.102) ══════════
    def etype(self):
        return self.party.currentData() or "customer"

    def _fill_parties(self, keep=None):
        """الأنواع كما هي الآن — فالنوع الذي أُنشئ للتوّ يظهر بلا إعادة فتح."""
        keep = keep or self.etype()
        try:
            items = cb.party_types()
        except Exception:                            # noqa: BLE001
            items = [("customer", "العملاء")]
        now = [(self.party.itemData(i), self.party.itemText(i))
               for i in range(self.party.count())]
        self.party.blockSignals(True)
        if now != items:
            self.party.clear()
            for k, t in items:
                self.party.addItem(t, k)
        self.party.setCurrentIndex(max(self.party.findData(keep), 0))
        self.party.blockSignals(False)
        self._sync_mode()

    def _sync_mode(self):
        et = self.etype()
        try:
            with db(readonly=True) as conn:
                m = cb.mode_of(conn, et)
        except Exception:                            # noqa: BLE001
            m = cb.FIXED_MODE.get(et, cb.SALE)
        self.t = cb.terms(et, m)
        self.mode.blockSignals(True)
        self.mode.setCurrentIndex(max(self.mode.findData(m), 0))
        self.mode.blockSignals(False)
        # العميل بيعٌ والمورد شراءٌ دائماً — والباقي يُختار نشاطه
        for w in (self.mode, self.mode_lbl):
            w.setVisible(et not in cb.FIXED_MODE)

    def _party_changed(self, *_):
        save_pref("customers.party", self.etype(), self.user.get("username"))
        self._pick_tab = True
        self._sync_mode()
        self._apply_terms()
        self.refresh()

    def _mode_changed(self, *_):
        try:
            with db() as conn:
                cb.set_mode(conn, self.etype(), self.mode.currentData(),
                            self.user.get("username"))
        except Exception as e:                       # noqa: BLE001
            err(self, e)
        self._sync_mode()
        self._apply_terms()
        self.refresh()

    def _apply_terms(self):
        """أسماء الشاشة بحسب الجهة ونشاطها."""
        t, buy = self.t, self.t["buy"]
        self.title.setText(t["title"])
        self.sections.setTabText(0, f"{t['sales']} والسداد")
        self.c_count.title_lbl.setText(t["plural"])
        self.c_sales.title_lbl.setText(t["sales"])
        self.c_rem.title_lbl.setText(t["rem_card"])
        self.sort_by.setItemText(self.sort_by.findData("sales"),
                                 f"الأعلى {t['sales'][2:]}")
        self.intro.setText(
            "ما استحقوه وما صُرف لهم — ذهباً ونقداً — وما بقي لهم؛ "
            "نقرةٌ مزدوجة تفتح كشف الحساب." if t["staff"] else
            "ما اشتريناه منهم وأرجعناه وسدّدناه وما بقي لهم — "
            "نقرةٌ مزدوجة تفتح كشف الحساب." if buy else
            "ما اشتروه وأرجعوه وسدّدوه وما بقي عليهم — "
            "نقرةٌ مزدوجة تفتح كشف الحساب.")
        net = t["net"]
        self.foot_note.setText(
            f"{net} = {t['sales']} − المرتجع · الباقي = رصيدٌ سابق + "
            f"{net} − السداد + حركاتٌ أخرى، وهو رصيد الحساب في دفتر "
            f"الأستاذ نفسه. ونسبة السداد من المستحق (رصيد سابق + {net})؛ "
            f"ونسبة المرتجع من (رصيد سابق + {t['sales']}). الترتيب: الأعلى "
            "سداداً أولاً، ويتغيّر بالنقر على أي عمود.")

    def side_cols(self):
        t = self.t
        return [{"العميل": t["one"], "المبيعات": t["sales"],
                 "صافي المبيعات": t["net"]}.get(c, c) for c in SIDE_COLS]

    def over_cols(self):
        t = self.t
        return [{"العميل": t["one"], "آخر بيع": t["last_sale"],
                 "عدد الفواتير": t["count"]}.get(c, c)
                for c in OVER_COLS]

    # ══════════ الأقسام المنقولة ══════════
    def _ensure_section(self, index):
        """يبني «ملف الجهة» أو «أعمار الديون» عند أول فتح — لا قبله."""
        k = index - 1
        if index == 0 or k in self._built or not (0 <= k < len(SECTIONS)):
            return
        label, mod_name, cls_name = SECTIONS[k]
        holder = self.sections.widget(index)
        try:
            mod = __import__(mod_name, fromlist=[cls_name])
            w = getattr(mod, cls_name)(self.user, embedded=True)
        except Exception as e:                       # noqa: BLE001
            w = QtWidgets.QLabel(f"تعذّر فتح «{label}»:\n{e}")
            w.setObjectName("warn")
            w.setWordWrap(True)
        holder.layout().addWidget(w)
        self._built[k] = w

    def open_section(self, label):
        """يفتح قسماً باسمه — لمن يوجّه إليه من شاشةٍ أخرى."""
        for i in range(self.sections.count()):
            if self.sections.tabText(i) == label \
                    and self.sections.isTabVisible(i):
                self.sections.setCurrentIndex(i)
                return self._built.get(i - 1)
        return None

    # ══════════ بناء ══════════
    def _table(self, key, weights):
        t = make_table()
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        t.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.doubleClicked.connect(guard_click(self.open_ledger))
        t.itemSelectionChanged.connect(self._selection_changed)
        t.currentCellChanged.connect(
            lambda *_: self._selection_changed())
        bundle = enhance(t, key=key, username=self.user.get("username"))
        self._sorters[id(t)] = bundle.get("sorter")
        t.setProperty("_weights", weights)
        return t

    def _mark_sorted(self, t, col):
        """سهم الفرز على عمود «السداد» — والنقرة التالية عليه تعكسه."""
        srt = self._sorters.get(id(t))
        if srt is not None:
            srt.col, srt.desc = col, True
        try:
            hh = t.horizontalHeader()
            hh.setSortIndicator(col, QtCore.Qt.DescendingOrder)
            hh.setSortIndicatorShown(col >= 0)
        except Exception:
            pass

    def _current_table(self):
        return self.tabs.currentWidget()

    # ══════════ أحداث الشريط ══════════
    def _since_toggled(self, on):
        self.d_from.setEnabled(not on)
        save_pref("customers.since_start", "1" if on else "0",
                  self.user.get("username"))
        self.refresh()

    def _hide_toggled(self, on):
        save_pref("customers.hide_idle", "1" if on else "0",
                  self.user.get("username"))
        self._render()

    def _dates_changed(self, *_):
        if self.res is not None:
            self.refresh()

    def _tab_changed(self, i):
        save_pref("customers.tab", str(i), self.user.get("username"))
        self._cards()
        self._selection_changed()

    # ══════════ البيانات ══════════
    def refresh(self):
        # قسمٌ منقول مفتوح: يُحدَّث هو — لا لوحة السداد المخفية
        i = self.sections.currentIndex() if hasattr(self, "sections") else 0
        if i > 0:
            self._ensure_section(i)
            fn = getattr(self._built.get(i - 1), "refresh", None)
            if callable(fn):
                try:
                    fn()
                except Exception as e:                # noqa: BLE001
                    err(self, e)
            return
        try:
            self._fill_parties()
            self._apply_terms()
            d_from = None if self.since_start.isChecked() else dstr(self.d_from)
            with db(readonly=True) as conn:
                self.res = cb.board(conn, d_from, dstr(self.d_to),
                                    self.etype(), once=True)
            self._update_late()
            self._open_tab()
            self._render()
        except Exception as e:
            err(self, e)

    def _open_tab(self):
        """5.12.106: من تعاملهم نقدٌ كله (مشتريات نقدية) يُفتح لهم قسم النقد
        — لا جدول ذهبٍ كله أصفار. ولغيرهم القسم الذي اختاره المستخدم."""
        if not self._pick_tab:
            return
        self._pick_tab = False
        try:
            want = int(load_pref("customers.tab", "0"))
        except Exception:                            # noqa: BLE001
            want = 0
        if want == 0 and cb.only_cash(self.res["rows"]):
            want = 1
        if want != self.tabs.currentIndex():
            self.tabs.blockSignals(True)             # لا يُحفظ اختياراً
            self.tabs.setCurrentIndex(want)
            self.tabs.blockSignals(False)

    def _side(self):
        """قسم التبويب المفتوح — و«نظرة عامة» بلا قسم."""
        return {0: "gold", 1: "cash"}.get(self.tabs.currentIndex())

    def _visible(self, side=None):
        if not self.res:
            return []
        rows = self.res["rows"]
        q = self.search.text().strip()
        if self.hide_idle.isChecked():
            # في كل قسمٍ من له فيه حركة — والبحث يجد الاسم في أيّهما
            rows = [r for r in rows if r["active"]
                    and (q or cb.moved(r, side))]
        if q:
            from models import entities
            nq = entities.normalize_name(q)
            rows = [r for r in rows
                    if nq in entities.normalize_name(r["name"])
                    or q in str(r["code"])]
        return rows

    # ══════════ العرض ══════════
    def _update_late(self):
        try:
            with db(readonly=True) as c:
                self._late_days = cb.late_days(c)
                self._late = cb.late_payers(c, self._late_days,
                                            etype=self.etype(), once=True)
        except Exception:
            self._late = []
        n = len(self._late)
        self.late_bar.setVisible(bool(n))
        if n:
            self.late_bar.setText(
                f"⚠ {n} {self._count_word()} عليهم رصيد ولم يسدّدوا منذ أكثر من "
                f"{self._late_days} يوماً — عرض القائمة")

    def _count_word(self):
        return cb.COUNT_WORD.get(self.etype(), "جهة")

    def show_late(self):
        try:
            dlg = LatePayersDialog(self, self.user, self.open_ledger_account,
                                   self.etype())
            dlg.exec_()
            self._update_late()
            self._render()
        except Exception as e:
            err(self, e)

    def open_ledger_account(self, account_id):
        try:
            if getattr(self, "on_drill_account", None):
                self.on_drill_account(account_id)
        except Exception as e:
            err(self, e)

    def _render(self):
        self._fill_side(self.t_gold, self._visible("gold"), "gold")
        self._fill_side(self.t_cash, self._visible("cash"), "cash")
        self._fill_over(self.t_over, self._visible())
        self._cards()
        self._selection_changed()

    @staticmethod
    def _fmt(side, v):
        return (_nf.f2(kv.g(v)) if side == "gold" else _nf.f2(v))

    @staticmethod
    def _pct(v):
        return "—" if v is None else f"{v:,.1f}%"

    def _name_item(self, t, i, r):
        it = t.item(i, 0)
        it.setData(ACC_ROLE, r["account_id"])
        it.setTextAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        tip = f"رقم الحساب: {r['code']}"
        # 5.11.19: المتأخر في السداد باسمه أحمر وتلميحٍ بأيامه
        late = {x["account_id"]: x for x in getattr(self, "_late", [])}
        lt = late.get(r["account_id"])
        if lt:
            it.setForeground(QtGui.QBrush(QtGui.QColor(_pal()["redText"])))
            tip += (f"\n⚠ لم يسدّد منذ {lt['days']} يوماً" if not lt["never"]
                    else f"\n⚠ لم يسدّد أبداً — آخر بيعٍ منذ {lt['days']} يوماً")
        if r["added"]:
            it.setForeground(QtGui.QBrush(QtGui.QColor(_pal()["goldDim"])))
            tip += "\nمضافٌ من الشجرة — يُخرَج بزرّ «إخراج الحساب المضاف»"
        it.setToolTip(tip)

    def _paint_grade(self, it, grade):
        p = _pal()
        col = {"ممتاز": p["green"], "مسدَّد": p["green"],
               "جيد": p["goldDim"], "مقبول": p.get("amber", p["goldHi"]),
               "سيء": p["redText"]}.get(grade)
        if col:
            it.setForeground(QtGui.QBrush(QtGui.QColor(col)))

    def _sort_changed(self, *_):
        try:
            save_pref("customers.sort", self.sort_by.currentData() or "paid",
                      self.user.get("username"))
        except Exception:
            pass
        self._render()

    def _sorted(self, rows, side):
        """الترتيب المختار (5.11.18) — والتعادل بالجانب الآخر ثم بالاسم."""
        key = self.sort_by.currentData() or "paid"
        if key == "paid":
            return cb.by_paid(rows, side)
        if key == "name":
            return sorted(rows, key=lambda r: r["name"])
        other = "cash" if side == "gold" else "gold"
        return sorted(rows, key=lambda r: (-r[side][key], -r[other][key],
                                           r["name"]))

    _SORT_COL = {"paid": 5, "remaining": 7, "sales": 2, "name": -1}

    def _fill_side(self, t, rows, side):
        # الترتيب المختار — الافتراضي: الأعلى سداداً (بمبلغه لا بنسبته)
        rows = self._sorted(rows, side)
        data = []
        for r in rows:
            x = r[side]
            data.append((
                r["name"], self._fmt(side, x["open"]),
                self._fmt(side, x["sales"]), self._fmt(side, x["returns"]),
                self._fmt(side, x["net"]), self._fmt(side, x["paid"]),
                self._fmt(side, x["other"]), self._fmt(side, x["remaining"]),
                self._pct(x["ret_pct"]), self._pct(x["paid_pct"]),
                r["last_paid"] or "—", x["grade"]))
        fill(t, self.side_cols(), data)
        self._headers(t)
        buy = self.t["buy"]
        p = _pal()
        bold = QtGui.QFont(t.font())
        bold.setBold(True)
        for i, r in enumerate(rows):
            x = r[side]
            self._name_item(t, i, r)
            for c in range(1, len(SIDE_COLS)):
                t.item(i, c).setTextAlignment(QtCore.Qt.AlignCenter)
            rem = t.item(i, 7)
            rem.setFont(bold)
            if x["remaining"] < -0.005:
                rem.setForeground(QtGui.QBrush(QtGui.QColor(p["green"])))
                rem.setToolTip("لنا عليهم: سدّدنا أكثر مما لهم" if buy
                               else "دائن: له علينا")
            if x["ret_pct"] is not None and x["ret_pct"] >= 20:
                t.item(i, 8).setForeground(
                    QtGui.QBrush(QtGui.QColor(p["redText"])))
            self._paint_grade(t.item(i, 11), x["grade"])
            self._paint_grade(t.item(i, 9), x["grade"])
            # «حركات أخرى» لا تبقى مجهولة: التلميح يسمّي ما فيها
            parts = x.get("other_parts") or {}
            if parts:
                t.item(i, 6).setToolTip("\n".join(
                    f"{k}: {self._fmt(side, v)}" for k, v in
                    sorted(parts.items(), key=lambda kv: -abs(kv[1])))
                    + "\n\n(«🔍 تفصيل الحركة» يعرضها قيداً قيداً)")
        # صف الإجمالي من المعروض لا من الكل: يطابق ما أمام المستخدم
        tot = {k: sum(r[side][k] for r in rows) for k in cb.KINDS}
        s = cb._side(tot, side)
        fr = total_row(t, {
            0: f"الإجمالي ({len(rows)})", 1: self._fmt(side, s["open"]),
            2: self._fmt(side, s["sales"]), 3: self._fmt(side, s["returns"]),
            4: self._fmt(side, s["net"]), 5: self._fmt(side, s["paid"]),
            6: self._fmt(side, s["other"]),
            7: self._fmt(side, s["remaining"]),
            8: self._pct(s["ret_pct"]), 9: self._pct(s["paid_pct"])})
        self._paint_total(t, fr)
        # عمودا «رصيد سابق» و«حركات أخرى» يُخفيان إن خلَوا — فلا يزاحم
        # صفرٌ متكرّرٌ الأرقامَ التي فُتحت الشاشة لأجلها.
        t.setColumnHidden(C_OPEN, abs(s["open"]) < 0.005 and not any(
            abs(r[side]["open"]) > 0.005 for r in rows))
        t.setColumnHidden(C_OTHER, not any(
            abs(r[side]["other"]) > 0.005 for r in rows))
        # التقدير حكمٌ على سدادهم لنا — لا معنى له فيمن نسدّد نحن له
        t.setColumnHidden(C_GRADE, buy)
        self._fit(t)
        self._mark_sorted(t, self._SORT_COL.get(
            self.sort_by.currentData() or "paid", 5))

    def _fill_over(self, t, rows):
        rows = self._sorted(rows, "gold")
        data = []
        for r in rows:
            d = r["days_since_paid"]
            data.append((
                r["name"], r["phone"] or "—", f"{r['n_sales']:,}",
                r["last_sale"] or "—", r["last_paid"] or "—",
                "—" if d is None else f"{d:,} يوماً",
                self._fmt("gold", r["gold"]["remaining"]),
                r["gold"]["grade"],
                self._fmt("cash", r["cash"]["remaining"]),
                r["cash"]["grade"]))
        fill(t, self.over_cols(), data)
        p = _pal()
        for i, r in enumerate(rows):
            self._name_item(t, i, r)
            for c in range(1, len(OVER_COLS)):
                t.item(i, c).setTextAlignment(QtCore.Qt.AlignCenter)
            self._paint_grade(t.item(i, 7), r["gold"]["grade"])
            self._paint_grade(t.item(i, 9), r["cash"]["grade"])
            d = r["days_since_paid"]
            owes = (r["gold"]["remaining"] > 0.005
                    or r["cash"]["remaining"] > 0.005)
            if owes and (d is None or d > 60):
                t.item(i, 5).setForeground(
                    QtGui.QBrush(QtGui.QColor(p["redText"])))
                t.item(i, 5).setToolTip(
                    "له رصيدٌ علينا ولم نسدّد له منذ أكثر من ٦٠ يوماً"
                    if self.t["buy"] else
                    "عليه رصيدٌ ولم يسدّد منذ أكثر من ٦٠ يوماً")
        g = sum(r["gold"]["remaining"] for r in rows)
        c = sum(r["cash"]["remaining"] for r in rows)
        fr = total_row(t, {0: f"الإجمالي ({len(rows)})",
                           2: f"{sum(r['n_sales'] for r in rows):,}",
                           6: self._fmt("gold", g), 8: self._fmt("cash", c)})
        self._paint_total(t, fr)
        for col in (OG_GOLD, OG_CASH):
            t.setColumnHidden(col, self.t["buy"])
        self._fit(t)
        self._mark_sorted(t, -1)

    def _paint_total(self, t, r):
        p = _pal()
        bg = QtGui.QBrush(QtGui.QColor(p.get("totBg", "#1C1A17")))
        ink = QtGui.QBrush(QtGui.QColor(p.get("totFg", "#FFFFFF")))
        for c in range(t.columnCount()):
            it = t.item(r, c)
            if it is None:
                continue
            it.setBackground(bg)
            it.setForeground(ink)
            it.setTextAlignment(QtCore.Qt.AlignCenter if c else
                                QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)

    def _headers(self, t):
        hints = (STAFF_HINTS if self.t["staff"] else
                 BUY_HINTS if self.t["buy"] else HINTS)
        for c in range(t.columnCount()):
            h = t.horizontalHeaderItem(c)
            if h is not None and h.text() in hints:
                h.setToolTip(hints[h.text()])

    def _fit(self, t):
        # الأعمدة المخفية لا تأخذ حصّة — المُحجِّم يتخطّاها
        fit_columns(t, list(t.property("_weights") or []))

    def _cards(self):
        if not self.res:
            return
        rows = self._visible(self._side())
        total = len(self.res["rows"])
        active = sum(1 for r in self.res["rows"] if r["active"])
        self.c_count.set_value(
            f"{len(rows):,}", f"ظاهرون · {active:,} بحركة من {total:,}")
        side = "cash" if self.tabs.currentIndex() == 1 else "gold"
        tot = {k: sum(r[side][k] for r in rows) for k in cb.KINDS}
        s = cb._side(tot, side)
        u = kv.unit() if side == "gold" else "ريال"
        tag = "ذهباً" if side == "gold" else "نقداً"
        self.c_sales.set_value(self._fmt(side, s["sales"]),
                               f"{u} · صافيها {self._fmt(side, s['net'])}")
        self.c_ret.set_value(self._fmt(side, s["returns"]),
                             f"{u} · {self._pct(s['ret_pct'])} من السابق "
                             f"و{self.t['sales']}")
        self.c_paid.set_value(self._fmt(side, s["paid"]),
                              f"{u} · {self._pct(s['paid_pct'])} من الصافي")
        owing = sum(1 for r in rows if r[side]["remaining"] > 0.005)
        self.c_rem.set_value(self._fmt(side, s["remaining"]),
                             f"{u} {tag} · " + (
                                 f"لهم رصيد: {owing:,}" if self.t["buy"] else
                                 f"على {owing:,} {self._count_word()}"))

    # ══════════ التحديد ══════════
    def _selected(self):
        t = self._current_table()
        r = t.currentRow() if t is not None else -1
        if r < 0:
            return None
        it = t.item(r, 0)
        if it is None or it.data(TOTAL_ROLE):
            return None
        aid = it.data(ACC_ROLE)
        if aid is None or not self.res:
            return None
        return next((x for x in self.res["rows"]
                     if x["account_id"] == aid), None)

    def _selection_changed(self):
        r = self._selected()
        self.btn_remove.setEnabled(bool(r and r["added"]))
        if not r:
            self.detail.setText("اختر اسماً لترى تفاصيله — ونقرةٌ مزدوجة "
                                "تفتح كشف حسابه.")
            return
        g, c = r["gold"], r["cash"]
        parts = [f"<b>{r['name']}</b>"]
        if r["n_sales"]:
            parts.append(
                f"{r['n_sales']:,} "
                f"{'استحقاق' if self.t['staff'] else 'فاتورة'} · متوسطها "
                f"{_nf.f2(kv.g(r['avg_sale_gold']))} {kv.unit()} و"
                f"{_nf.f2(r['avg_sale_cash'])} ريال")
        if r["last_sale"]:
            parts.append(f"{self.t['last_sale']} {r['last_sale']}")
        d = r["days_since_paid"]
        parts.append(("لم نسدّد له بعد" if self.t["buy"] else
                      "لم يسدّد بعد") if d is None else
                     f"آخر سداد قبل {d:,} يوماً")
        lim = []
        if r["limit_gold"] > 0:
            use = max(g["remaining"], 0) / r["limit_gold"] * 100
            lim.append(f"سقف الذهب مستهلكٌ {use:,.0f}٪")
        if r["limit_cash"] > 0:
            use = max(c["remaining"], 0) / r["limit_cash"] * 100
            lim.append(f"سقف النقد مستهلكٌ {use:,.0f}٪")
        parts += lim
        if r["added"]:
            parts.append(f"حسابٌ مضاف ({r['code']})")
        self.detail.setText("  ·  ".join(parts))

    # ══════════ الإجراءات ══════════
    def show_detail(self):
        """نافذةٌ بحركة العميل قيداً قيداً وعمود كل قيد — لماذا هنا؟"""
        r = self._selected()
        if not r:
            err(self, "اختر اسماً من الجدول أولاً")
            return
        try:
            d_from = (None if self.since_start.isChecked()
                      else dstr(self.d_from))
            with db(readonly=True) as conn:
                res = cb.detail(conn, r["account_ids"], d_from,
                                dstr(self.d_to),
                                cb.BUY if self.t["buy"] else cb.SALE,
                                self.etype())
        except Exception as e:
            err(self, e)
            return
        dlg = MovementDetailDialog(self, r["name"], res,
                                   self.on_drill_account and
                                   (lambda: self.on_drill_account(
                                       r["account_id"])),
                                   buy=self.t["buy"],
                                   **({"staff": True} if self.t["staff"]
                                      else {}))
        self._detail_dlg = dlg
        dlg.exec_()

    def open_ledger(self, *_):
        r = self._selected()
        if r and self.on_drill_account:
            self.on_drill_account(r["account_id"])

    def add_account(self):
        try:
            with db(readonly=True) as conn:
                taken = {a for x in (self.res or {}).get("rows", [])
                         for a in x["account_ids"]}
                accs = [dict(a) for a in conn.execute(
                    "SELECT id, code, name FROM accounts WHERE is_postable=1"
                    " ORDER BY code").fetchall() if a["id"] not in taken]
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("إضافة حساب من الشجرة")
            dlg.setMinimumWidth(480)
            combo = search_combo("اكتب رقم الحساب أو اسمه…")
            for a in accs:
                combo.addItem(f"{a['code']} — {a['name']}", a["id"])
            combo.clear_selection()
            note = QtWidgets.QLabel(
                f"يظهر الحساب سطراً مع «{self.t['plural']}» "
                f"ب{self.t['sales'][2:]}ه ومرتجعه وسداده، ويبقى مضافاً حتى "
                "تُخرجه.")
            note.setObjectName("cardSub")
            note.setWordWrap(True)
            box = QtWidgets.QDialogButtonBox(
                QtWidgets.QDialogButtonBox.Ok
                | QtWidgets.QDialogButtonBox.Cancel)
            box.button(QtWidgets.QDialogButtonBox.Ok).setText("إضافة")
            box.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
            box.accepted.connect(dlg.accept)
            box.rejected.connect(dlg.reject)
            f = QtWidgets.QFormLayout()
            f.addRow("الحساب:", combo)
            f.addRow(note)
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addLayout(f)
            lay.addWidget(box)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            aid = combo.currentData()
            if aid is None:
                raise ValueError("اختر حساباً من القائمة")
            with db() as conn:
                name = cb.add_account(conn, int(aid),
                                      self.user.get("username"),
                                      self.etype())
            self.refresh()
            self._select_account(int(aid))
            info(self, f"أُضيف «{name}» إلى {self.t['plural']}.")
        except Exception as e:
            err(self, e)

    def remove_account(self):
        try:
            r = self._selected()
            if not r or not r["added"]:
                raise ValueError("اختر حساباً مضافاً من الجدول")
            if not ask(self, f"إخراج «{r['name']}» من هذه اللوحة؟\n"
                             "الحساب نفسه وحركته لا يُمسّان."):
                return
            with db() as conn:
                cb.remove_account(conn, r["account_id"],
                                  self.user.get("username"), self.etype())
            self.refresh()
        except Exception as e:
            err(self, e)

    def _select_account(self, aid):
        t = self._current_table()
        for i in range(t.rowCount()):
            it = t.item(i, 0)
            if it is not None and it.data(ACC_ROLE) == aid:
                # setCurrentCell لا selectRow: الأخير لا يحدّد شيئاً في RTL
                t.setCurrentCell(i, 0)
                t.scrollToItem(it)
                return

    def _export_current(self):
        p = self.t["plural"]
        names = {0: f"{p} — الذهب", 1: f"{p} — النقد",
                 2: f"{p} — نظرة عامة"}
        export_csv(self, self._current_table(),
                   names.get(self.tabs.currentIndex(), p))

    def _shown_ids(self, t):
        out = []
        for i in range(t.rowCount()):
            it = t.item(i, 0)
            if it is not None and not it.data(TOTAL_ROLE):
                aid = it.data(ACC_ROLE)
                if aid is not None:
                    out.append(aid)
        return out

    def print_report(self):
        try:
            from services import print_manager
            side = "cash" if self.tabs.currentIndex() == 1 else "gold"
            t = self.t_cash if side == "cash" else self.t_gold
            print_manager.preview_document(
                self, "customer_board", 0,
                date_from=(None if self.since_start.isChecked()
                           else dstr(self.d_from)),
                date_to=dstr(self.d_to), side=side,
                account_ids=self._shown_ids(t), etype=self.etype())
        except Exception as e:
            err(self, e)


class LatePayersDialog(QtWidgets.QDialog):
    """العملاء المتأخرون في السداد (5.11.19) — المدة يحددها المدير."""
    COLS = ["العميل", "الجوال", "آخر سداد", "الأيام", "عليه ذهب", "عليه نقد"]

    def __init__(self, parent, user, on_ledger=None, etype="customer"):
        super().__init__(parent)
        self.user, self.on_ledger, self.etype = user, on_ledger, etype
        one = {"customer": "العملاء"}.get(
            etype, cb.terms(etype)["plural"])
        self.heading = (f"{one} المتأخرون في السداد" if etype == "customer"
                        else f"المتأخرون في السداد — {one}")
        self.setWindowTitle(self.heading)
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(900, 560)
        with db(readonly=True) as c:
            d0 = cb.late_days(c)
        self.days = kit.SpinBox() if hasattr(kit, "SpinBox") else \
            QtWidgets.QSpinBox()
        self.days.setRange(1, 3650)
        self.days.setValue(d0)
        self.days.setSuffix(" يوماً")
        self.days.setToolTip("من لم يسدّد منذ هذه المدة وعليه رصيد — تُحفظ")
        self.days.valueChanged.connect(self._days_changed)
        self.note = QtWidgets.QLabel("")
        self.note.setObjectName("cardSub")
        top = QtWidgets.QHBoxLayout()
        top.addWidget(QtWidgets.QLabel("لم يسدّد منذ أكثر من:"))
        top.addWidget(self.days)
        top.addStretch(1)
        top.addWidget(self.note)
        self.table = make_table()
        self.table.doubleClicked.connect(self._ledger)
        b_led = kit.PushButton("📄 كشف الحساب")
        b_led.clicked.connect(self._ledger)
        b_print = kit.PushButton("🖨 طباعة القائمة")
        b_print.clicked.connect(self._print)
        b_close = kit.PushButton("إغلاق")
        b_close.setObjectName("ghost")
        b_close.clicked.connect(self.accept)
        btns = QtWidgets.QHBoxLayout()
        btns.addWidget(b_led)
        btns.addWidget(b_print)
        btns.addStretch(1)
        btns.addWidget(b_close)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        lay.addLayout(btns)
        self._rows = []
        self.load()

    def _days_changed(self, v):
        try:
            with db() as c:
                cb.set_late_days(c, int(v), self.user.get("username"))
        except Exception:
            pass
        self.load()

    def load(self):
        with db(readonly=True) as c:
            self._rows = cb.late_payers(c, self.days.value(),
                                        etype=self.etype, once=True)
        data = [(r["name"], r["phone"] or "—",
                 r["last_paid"] or "لم يسدّد أبداً",
                 f"{r['days']:,}" + (" (منذ آخر بيع)" if r["never"] else ""),
                 _nf.f2(kv.g(r["gold"])) if r["gold"] > 0.005 else "—",
                 _nf.f2(r["cash"]) if r["cash"] > 0.005 else "—")
                for r in self._rows]
        fill(self.table, self.COLS, data)
        g = sum(r["gold"] for r in self._rows)
        c = sum(r["cash"] for r in self._rows)
        word = "عميلاً" if self.etype == "customer" else "جهة"
        self.note.setText(f"{len(self._rows)} {word} · عليهم {_nf.f2(kv.g(g))} "
                          f"{kv.unit()} و{_nf.f2(c)} ريال")

    def _ledger(self, *_):
        i = self.table.currentRow()
        if 0 <= i < len(self._rows) and self.on_ledger:
            self.accept()
            self.on_ledger(self._rows[i]["account_id"])

    def _print(self):
        try:
            from services import print_manager
            print_manager.preview_document(
                self, "screen_view", 0,
                view={"headers": self.COLS,
                      "rows": [{"cells": [self.table.item(i, j).text()
                                          if self.table.item(i, j) else ""
                                          for j in range(len(self.COLS))],
                                "num": [False, True, True, True, True, True]}
                               for i in range(self.table.rowCount())]},
                title=f"{self.heading} — أكثر من {self.days.value()} يوماً",
                note=self.note.text())
        except Exception as e:
            err(self, e)


class MovementDetailDialog(QtWidgets.QDialog):
    """حركة عميلٍ قيداً قيداً — ومع كل قيدٍ عمودُه في اللوحة وسببه.

    المجاميع أسفلها تساوي أرقام اللوحة بالضبط: فمن رأى رقماً لا يفهمه
    يجد هنا القيود التي صنعته.
    """
    COLS = ["التاريخ", "العملية", "رقم المستند", "الحساب المقابل",
            "يُحسب في", "ذهب", "نقد", "لماذا", "البيان"]

    def __init__(self, parent, name, res, on_ledger=None, buy=False,
                 staff=False):
        super().__init__(parent)
        self.buy, self.staff = buy, staff
        self.setWindowTitle(f"تفصيل الحركة — {name}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(1180, 640)
        self.res = res
        self.filter = kit.ComboBox()
        self.filter.addItem("كل الأعمدة", "")
        for k in cb.KINDS:
            self.filter.addItem(_ek_label(k, buy, staff), k)
        self.filter.currentIndexChanged.connect(self._render)
        self.table = make_table()
        enhance(self.table, key="customers_detail")
        self.totals = QtWidgets.QLabel()
        self.totals.setObjectName("cardSub")
        self.totals.setWordWrap(True)
        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("العمود:"))
        head.addWidget(self.filter)
        head.addStretch(1)
        if on_ledger:
            b = kit.PushButton("📄 كشف الحساب")
            b.setObjectName("ghost")
            b.clicked.connect(lambda: (self.accept(), on_ledger()))
            head.addWidget(b)
        note = QtWidgets.QLabel(
            "ما قُيّد له من راتبٍ أو أجر = مستحقات · وما صُرف له من سلفةٍ أو "
            "راتبٍ أو سند صرف — ذهباً أو نقداً — = سداد · وما أعاده بسند قبض "
            "ينقص السداد · والافتتاحي = رصيد سابق." if staff else
            "القيد اليومي يُقرأ بحسابه المقابل: دائنٌ مقابل جهةٍ أو بضاعةٍ أو "
            "مصروف = مشتريات · مدينٌ مقابل جهةٍ أو بضاعة = مرتجع · مدينٌ مقابل "
            "صندوقٍ أو خزينةٍ أو خصم = سداد · مقابل «الأرصدة الافتتاحية» = رصيد "
            "سابق. والقيد المقسوم بين حسابين يظهر سطرين." if buy else
            "القيد اليومي يُقرأ بحسابه المقابل: مدينٌ مقابل جهةٍ أو بضاعةٍ = "
            "مبيعات · دائنٌ مقابل جهةٍ أو بضاعة = مرتجع · دائنٌ مقابل صندوقٍ "
            "أو خزينةٍ أو خصم = سداد · مقابل «الأرصدة الافتتاحية» = رصيد "
            "سابق. والقيد المقسوم بين حسابين يظهر سطرين.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addLayout(head)
        lay.addWidget(note)
        from ui.widgets.common import statement_table
        statement_table(self.table, 0)      # 5.11.3
        lay.addWidget(self.table, 1)
        lay.addWidget(self.totals)
        self._render()

    def _render(self):
        k = self.filter.currentData()
        rows = [r for r in self.res["rows"] if not k or r["cat"] == k]
        # المرتجع والسداد موجبان كما في اللوحة — العمود يقول اتجاههما
        def _s(r):
            return -1.0 if r["cat"] in ("returns", "paid") else 1.0
        fill(self.table, self.COLS, [
            (r["date"], r["op"], r["doc_no"] or "—", r["name"],
             r["cat_label"],
             f"{_nf.f2(kv.g(r['gold'] * _s(r)))}" if r["gold"] else "",
             f"{_nf.f2(r['cash'] * _s(r))}" if r["cash"] else "",
             r["why"], r["desc"]) for r in rows])
        p = _pal()
        colors = {"sales": p["goldDim"], "returns": p["redText"],
                  "paid": p["green"], "open": p["muted"]}
        for i, r in enumerate(rows):
            col = colors.get(r["cat"])
            if col:
                self.table.item(i, 4).setForeground(
                    QtGui.QBrush(QtGui.QColor(col)))
        fit_columns(self.table, [8, 11, 8, 11, 7, 7, 7, 27, 14])
        from ui.widgets.common import scroll_to_latest
        scroll_to_latest(self.table)        # 5.11.3: آخر العمليات
        t = self.res["totals"]
        u = kv.unit()
        self.totals.setText("   ·   ".join(
            f"{_ek_label(c, self.buy, self.staff)}: {_nf.f2(kv.g(t[c]['gold']))} {u}"
            f" / {_nf.f2(t[c]['cash'])} ريال"
            for c in cb.KINDS if abs(t[c]["gold"]) > 0.005
            or abs(t[c]["cash"]) > 0.005))


def _ek_label(cat, buy=False, staff=False):
    from models import entry_kind
    return entry_kind.labels(buy, staff).get(cat, cat)
