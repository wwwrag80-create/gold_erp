# -*- coding: utf-8 -*-
"""لوحة تحليل مبيعات العملاء — أداة رقابة إدارية.

5.12.142: قسمان في رأس الشاشة — «المبيعات» كما هي، و«المشتريات» باللوحات
والأزرار نفسها على شاشة «المشتريات/مرتجع المشتريات». والقسمان **صنفٌ واحد**
(`AnalysisSection`) لا نسختان: ما يُضاف لأحدهما يظهر في الآخر، ولكلٍّ اختياره
(الجهة · الفترة · العيار · الفرز) يبقى كما تُرك عند التنقل بينهما.

أربع لوحات علوية (المبيعات · المرتجعات · المباع الفعلي · التحصيل)
لعميل مختار خلال فترة، وتحت كل لوحة جدولها التفصيلي المستقل (الباركود والوزن المقيد) مع زر إخفاء/إظهار لطيّه أو فرده، وزر لطباعة
تقرير العميل. وزر «فرز» يعرض أرقام باركود اللوحات المختارة بلا تكرار
بأوزانها، والورقة تطبعها كما تُرى.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import sales_analytics as sa
from services import gold_math

from ui.widgets.common import (TitledSections, big_label, date_edit, dstr,
                               err, fill, karat_combo, load_pref, make_table,
                               reload_combo, save_pref, search_combo)
from ui.widgets.table_tools import enhance as _enhance
from services import numfmt as _nf
from services import work_year as _wy
from ui.widgets.wrap_row import WrapRow

PANELS = sa.SIDES[sa.SALE]["panels"]
# تخطيط الجداول (عرض الأعمدة) لكل قسمٍ وحده
_TABLE_KEY = {sa.SALE: "sales_analytics", sa.BUY: "purchase_analytics"}
WO_UNIQUE = "الباركود (بلا تكرار)"


class _StayOpenMenu(QtWidgets.QMenu):
    """قائمةٌ تبقى مفتوحة عند تأشير خياراتها — تُختار عدة لوحات معاً."""

    def mouseReleaseEvent(self, e):
        a = self.activeAction()
        if a is not None and a.isEnabled() and a.isCheckable():
            a.trigger()
            return
        super().mouseReleaseEvent(e)


class PanelColumn(QtWidgets.QFrame):
    """لوحة إحصائية يعلوها المربع الرئيسي وأسفلها جدولها التفصيلي."""

    def __init__(self, key, title, side=sa.SALE):
        super().__init__()
        self.key = key
        self.side = side

        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(4)

        box = QtWidgets.QFrame()
        box.setObjectName("statPanel")
        # (5.12.19) أدنى ارتفاعٍ لا ارتفاعٌ ثابت: العنوان والوصف يلتفّان
        # سطرين على الشاشة الضيّقة، والثابت كان يقصّهما مع الرقم
        box.setMinimumHeight(96)
        box.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                          QtWidgets.QSizePolicy.Minimum)
        bl = QtWidgets.QVBoxLayout(box)
        t = QtWidgets.QLabel(title)
        self.title = t
        t.setObjectName("panelTitle")
        t.setAlignment(QtCore.Qt.AlignCenter)
        self.value = QtWidgets.QLabel("—")
        self.value.setObjectName("panelValue")
        self.value.setAlignment(QtCore.Qt.AlignCenter)
        bl.addWidget(t)
        bl.addWidget(self.value)
        lay.addWidget(box)

        # 5.11.1: زرّ طباعة صور اللوحة ظاهرٌ بارز تحت المربع مباشرة —
        # كان «🖼 صور» صغيراً باهتاً بجوار «إخفاء الجدول» فلم يُلحظ
        self.photos = None
        if key != "collection":
            self.photos = kit.PushButton("🖨  طباعة صور اللوحة")
            self.photos.setMinimumHeight(34)
            self.photos.setToolTip(
                "ورقة صور الموديلات، وتحت كل صورة أرقام باركودها — لأرقام جدول"
                f" هذه اللوحة وحدها، ومعها اسم {sa.SIDES[side]['party']} واسم"
                " اللوحة وإجماليها")
            lay.addWidget(self.photos)
        else:
            # لوحة التحصيل نقدٌ بلا أرقام باركود: مكانٌ فارغ بالارتفاع نفسه
            # فتبقى الجداول الأربعة على خطٍّ واحد
            spacer = QtWidgets.QWidget()
            spacer.setFixedHeight(34)
            lay.addWidget(spacer)

        self.toggle = kit.PushButton("إخفاء الجدول")
        self.toggle.setObjectName("ghost")
        self.toggle.clicked.connect(self._toggle)
        lay.addWidget(self.toggle)

        self.table = make_table()
        _enhance(self.table, key=_TABLE_KEY[side])
        self.table.setColumnCount(2)
        self.table.setHorizontalHeaderLabels(["الباركود", "الوزن المقيد"])
        lay.addWidget(self.table, 1)
        # حشوةٌ تظهر في «تقرير» وحده: اللوحات بلا جداول تبقى في أعلى
        # الشاشة لا في وسطها
        self.filler = QtWidgets.QWidget()
        self.filler.setVisible(False)
        lay.addWidget(self.filler, 1)

    def _toggle(self):
        """يطوي/يفرد الجدول التفصيلي فقط — المربع الرئيسي (الوزن
        الإجمالي) يبقى ظاهراً وثابتاً دائماً."""
        vis = not self.table.isVisible()
        self.table.setVisible(vis)
        self.toggle.setText("إخفاء الجدول" if vis else "إظهار الجدول")

    def set_value(self, text):
        self.value.setText(text)

    def set_title(self, text):
        self.title.setText(text)

    def set_rows(self, rows, headers=None):
        fill(self.table, headers or ["الباركود", "الوزن المقيد"], rows)
        # «00010/0010» (5.0.2): سطر الرقمين التجميعيين معاً — بارزٌ في
        # آخره، واسمه بخطٍّ أصغر يتّسع له عمود الباركود (5.0.3)
        self._bulk_row = None
        for r, row in enumerate(rows):
            if row and row[0] == sa.ITALIAN_LABEL:
                self._bulk_row = r
                for c in range(self.table.columnCount()):
                    it = self.table.item(r, c)
                    if it is not None:
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                        it.setToolTip(sa.SIDES[self.side]["bulk_tip"])
        if self._bulk_row is not None:
            if not getattr(self, "_fit_hooked", False):
                self._fit_hooked = True
                self.table.horizontalHeader().sectionResized.connect(
                    lambda i, *_: self._fit_bulk() if i == 0 else None)
            self._fit_bulk()

    def _fit_bulk(self):
        """يصغّر خطّ «00010/0010» حتى يتّسع له عرض الخانة — فلا يُقصّ."""
        r = getattr(self, "_bulk_row", None)
        it = self.table.item(r, 0) if r is not None else None
        if it is None or it.text() != sa.ITALIAN_LABEL:
            return
        room = max(30, self.table.columnWidth(0) - 12)
        f = QtGui.QFont(self.table.font())
        f.setBold(True)
        base = f.pointSizeF() if f.pointSizeF() > 0 else 10.0
        size = base * 0.85
        while size > 6.0:
            f.setPointSizeF(size)
            if QtGui.QFontMetrics(f).horizontalAdvance(it.text()) <= room:
                break
            size -= 0.25
        f.setPointSizeF(max(6.0, size))
        it.setFont(f)


class AnalysisSection(QtWidgets.QWidget):
    """قسمٌ واحد: المبيعات (`sa.SALE`) أو المشتريات (`sa.BUY`)."""

    def __init__(self, user, side=sa.SALE):
        super().__init__()
        self.user = user
        self.side = side
        self.words = words = sa.SIDES[side]
        self.panels = words["panels"]
        self.customer_id = None

        # شريط الرصيد المتبقي — بارز أسفل الشاشة
        self.remaining = big_label(words["wait"])
        self.remaining.setObjectName("cardValue")

        self.customer = search_combo(words["pick"])
        self.customer.currentIndexChanged.connect(self.on_customer)
        self.d_from = date_edit()
        self.d_from.setDate(_wy.qref().addMonths(-6))
        self.d_to = date_edit()
        # العيارات: اللوحات والتقرير المطبوع يخرجان بالعيار المختار
        self.karat = karat_combo()
        self.karat.currentIndexChanged.connect(self._karat_changed)
        # «تحديث اللوحات» بخيارين (4.50): تفصيلي — اللوحات وتحتها أرقام
        # التشغيل وأوزانها كما كان · تقرير — اللوحات وحدها بالمعادلة:
        # المصروف − المرتجع = المباع الفعلي، بلا أرقام باركود
        self.mode = "detail"
        btn_run = kit.PushButton("تحديث اللوحات ▾")
        menu = QtWidgets.QMenu(btn_run)
        menu.addAction("تفصيلي — اللوحات وأرقام الباركود والأوزان",
                       lambda: self.run_mode("detail"))
        menu.addAction(words["report_menu"], lambda: self.run_mode("report"))
        btn_run.setMenu(menu)
        self.btn_run = btn_run
        # «فرز» (4.72): لوحةٌ أو أكثر تُعرض أرقام باركودها بلا تكرار —
        # كل رقمٍ سطرٌ واحد بمجموع وزنه. الاختيار يُحفظ للمرة القادمة
        saved = str(load_pref(sa.MERGE_PREF[side], "") or "")
        self.merged = {k for k in saved.split(",") if k in sa.MERGEABLE}
        self.btn_sort = kit.PushButton()
        sort_menu = _StayOpenMenu(self.btn_sort)
        self._sort_actions = {}
        titles = dict(self.panels)
        for key in sa.MERGEABLE:
            a = sort_menu.addAction(titles[key])
            a.setCheckable(True)
            a.setChecked(key in self.merged)
            a.toggled.connect(lambda on, k=key: self._toggle_merge(k, on))
            self._sort_actions[key] = a
        sort_menu.addSeparator()
        sort_menu.addAction("فرز كل اللوحات",
                            lambda: self.set_merged(sa.MERGEABLE))
        sort_menu.addAction("إلغاء الفرز", lambda: self.set_merged(()))
        self.btn_sort.setMenu(sort_menu)
        self._sort_label()
        btn_print = kit.PushButton(f"🖨 طباعة تقرير {words['party']}")
        btn_print.clicked.connect(self.print_report)

        filt = WrapRow()
        filt.addWidget(QtWidgets.QLabel(f"{words['party']}:"))
        filt.addWidget(self.customer, 2)
        filt.addWidget(QtWidgets.QLabel("من:"))
        filt.addWidget(self.d_from)
        filt.addWidget(QtWidgets.QLabel("إلى:"))
        filt.addWidget(self.d_to)
        filt.addWidget(QtWidgets.QLabel("العيارات:"))
        filt.addWidget(self.karat)
        filt.addWidget(btn_run)
        filt.addWidget(self.btn_sort)
        filt.addWidget(btn_print)

        self.columns = {}
        cols = QtWidgets.QHBoxLayout()
        for key, title in self.panels:
            c = PanelColumn(key, title, side)
            self.columns[key] = c
            if c.photos is not None:
                c.photos.clicked.connect(
                    lambda _=False, k=key: self.print_panel_photos(k))
            cols.addWidget(c)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(filt)
        lay.addLayout(cols, 1)
        lay.addWidget(self.remaining)

    def run_mode(self, mode):
        """يبدّل بين التفصيلي والتقرير ثم يحدّث اللوحات."""
        self.mode = mode if mode in ("detail", "report") else "detail"
        report = self.mode == "report"
        for key, c in self.columns.items():
            # التقرير: المصروف والمرتجع والصافي وحدها — بلا جداول
            c.setVisible(not report or key != "collection")
            c.table.setVisible(not report)
            c.toggle.setVisible(not report)
            c.filler.setVisible(report)
            c.toggle.setText("إخفاء الجدول")
        titles = dict(self.panels)
        for key, title in self.words["report"].items():
            self.columns[key].set_title(title if report else titles[key])
        # التقرير بلا جداول أرقام باركود — فلا شيء يُفرز
        self.btn_sort.setEnabled(not report)
        self.reload_panels()

    # ══════════════════════════════════════════════════════════════
    #  الفرز: أرقام الباركود بلا تكرار بأوزانها وحدها (4.72)
    # ══════════════════════════════════════════════════════════════

    def set_merged(self, keys):
        """يحدّد اللوحات المفروزة دفعةً واحدة (الكل · لا شيء · قائمة)."""
        self.merged = {k for k in keys if k in sa.MERGEABLE}
        for k, a in self._sort_actions.items():
            a.blockSignals(True)
            a.setChecked(k in self.merged)
            a.blockSignals(False)
        self._merge_changed()

    def _toggle_merge(self, key, on):
        (self.merged.add if on else self.merged.discard)(key)
        self._merge_changed()

    def _merge_changed(self):
        self._sort_label()
        u = self.user if isinstance(self.user, dict) else {}
        save_pref(sa.MERGE_PREF[self.side],
                  ",".join(k for k in sa.MERGEABLE if k in self.merged),
                  u.get("username"))
        self.reload_panels()

    def _sort_label(self):
        n = len(self.merged)
        self.btn_sort.setText(f"فرز ({n}) ▾" if n else "فرز ▾")
        titles = dict(self.panels)
        self.btn_sort.setToolTip(
            "أرقام الباركود بلا تكرار في: "
            + "، ".join(titles[k] for k in sa.MERGEABLE if k in self.merged)
            if n else "اختر لوحةً أو أكثر لعرض أرقام باركودها بلا تكرار")

    def _merged_panels(self):
        """اللوحات المفروزة بترتيب الشاشة — ليطبعها القالب كما تُرى."""
        return [k for k in sa.MERGEABLE if k in self.merged]

    def on_customer(self):
        self.customer_id = self.customer.currentData()
        self.reload_panels()

    # ══════════════════════════════════════════════════════════════
    #  العيار: تحويل عرضٍ محض — القيد يبقى بمكافئ عيار 18
    # ══════════════════════════════════════════════════════════════

    def _k(self):
        try:
            return int(self.karat.currentData() or 18)
        except (TypeError, ValueError):
            return 18

    def _g(self, value):
        return gold_math.from_base_karat(value or 0, self._k())

    def _karat_changed(self):
        """يعيد بناء اللوحات بالعيار المختار.

        الشاشة تفتح على عيار المصنع، وهذه القائمة معاينة مؤقتة لهذا
        التقرير وحده.
        """
        self.reload_panels()

    def reload_panels(self):
        if self.customer_id is None:
            return
        try:
            with db(readonly=True) as conn:
                p = sa.all_panels(conn, self.customer_id, dstr(self.d_from),
                                  dstr(self.d_to), self.side)
                details = {k: sa.panel_details(
                    conn, k, self.customer_id, dstr(self.d_from),
                    dstr(self.d_to), merged=k in self.merged, side=self.side)
                    for k, _ in self.panels}
                # 5.11.3: المرتجعات — أين كل رقمٍ الآن (الخزنة أم عند جهة)
                places = ({} if self.mode == "report" else sa.wo_places(
                    conn, [d["wo"] for d in details["returns"]]))
            k = self._k()
            if self.mode == "report":
                p["net_sold"] = sa.report_net(p)
            self.columns["sales"].set_value(
                f"{_nf.f2(self._g(p['sales']['weight']))} جم {k}")
            self.columns["returns"].set_value(
                f"{_nf.f2(self._g(p['returns']['weight']))} جم {k}")
            # الصافي ناتجاً مباشرةً (4.51) — في «تقرير» يُحسب: المصروف −
            # المرتجع، ويُعرض رقمه وحده بلا المعادلة
            self.columns["net_sold"].set_value(
                f"{_nf.f2(self._g(p['net_sold']['weight']))} جم {k}")
            coll = p["collection"]
            self.columns["collection"].set_value(
                f"ذهب {_nf.f2(self._g(coll['gold']))} · "
                f"نقد {_nf.f2(coll['cash'])}")
            # الرصيد المتبقي = رصيد حساب الجهة في الدليل
            with db(readonly=True) as conn:
                g, c = sa.balance(conn, self.customer_id)
            text, state = sa.balance_text(self._g(g), c, k, self.side)
            self.remaining.setText(f"{text}      ({state})" if state else text)
            for key, _ in self.panels:
                if key == "returns":
                    rows = [(d["wo"], f"{_nf.f2(self._g(d['weight']))}",
                             places.get(str(d["wo"]), "—"))
                            for d in details[key]]
                    col = self.columns[key]
                    col.set_rows(
                        rows, [WO_UNIQUE if key in self.merged
                               else "الباركود",
                               f"الوزن المقيد (جم {k})", "الآن"])
                    for i, r_ in enumerate(rows):
                        it = col.table.item(i, 2)
                        if it is not None and r_[2] != "—":
                            it.setForeground(QtGui.QColor(
                                "#1E7B45" if r_[2] == "في الخزنة"
                                else "#A33131"))
                elif key == "collection":
                    # التحصيل: عمود المبلغ النقدي بجانب الذهب
                    rows = [(d["wo"], f"{_nf.f2(self._g(d['weight']))}",
                             f"{_nf.f2(d.get('cash', 0))}")
                            for d in details[key]]
                    self.columns[key].set_rows(
                        rows, ["رقم السند", f"الذهب (جم {k})",
                               "المبلغ (ريال)"])
                elif key in self.merged:
                    # مفروزة: الباركود مرةً واحدة ووزنه وحده
                    rows = [(d["wo"], f"{_nf.f2(self._g(d['weight']))}")
                            for d in details[key]]
                    self.columns[key].set_rows(
                        rows, [WO_UNIQUE,
                               f"الوزن (جم {k})" if key == "net_sold"
                               else f"الوزن المقيد (جم {k})"])
                elif key == "net_sold":
                    # 5.0.4: الباركود ووزنه (الصافي) وحده — بلا عمودَي
                    # المباع والمرتجع
                    rows = [(d["wo"], f"{_nf.f2(self._g(d['weight']))}")
                            for d in details[key]]
                    self.columns[key].set_rows(
                        rows, ["الباركود", f"الوزن (جم {k})"])
                else:
                    rows = [(d["wo"], f"{_nf.f2(self._g(d['weight']))}")
                            for d in details[key]]
                    self.columns[key].set_rows(
                        rows, ["الباركود", f"الوزن المقيد (جم {k})"])
        except Exception as e:
            err(self, e)

    def print_report(self):
        from services import print_manager
        if self.customer_id is None:
            err(self, ValueError(self.words["ask"]))
            return
        try:
            # القالب يحاكي الشاشة: اللوحات المخفية لا تُطبع، والجداول
            # المطوية تُطبع بإجمالياتها فقط بلا تفاصيل، والمفروزة تُطبع
            # بأرقامها بلا تكرار — على ورقةٍ عمودية.
            print_manager.preview_document(
                self, "customer_analytics", self.customer_id,
                date_from=dstr(self.d_from), date_to=dstr(self.d_to),
                visible=self._visible_panels(),
                expanded=self._expanded_panels(),
                merged=self._merged_panels(),
                karat=self._k(), mode=self.mode, side=self.side)
        except Exception as e:
            err(self, e)

    def print_panel_photos(self, key):
        """ورقة صور لوحةٍ واحدة: العميل واللوحة وإجماليها، ثم صور موديلات
        أرقام باركود جدولها وحده بأوزانها (كما تظهر: مفروزةً أو لا)."""
        if self.customer_id is None:
            err(self, ValueError(self.words["ask"]))
            return
        try:
            # 5.12.7: نافذة خيارات طباعة الصور أولاً (العدد · في الصفحة
            # · الخلفية) ثم المعاينة
            from ui.widgets.common import preview_photos
            col = self.columns[key]
            preview_photos(
                self, "panel_photos", self.customer_id, panel=key,
                date_from=dstr(self.d_from), date_to=dstr(self.d_to),
                merged=key in self.merged, karat=self._k(),
                title=col.title.text(), total=col.value.text(),
                side=self.side)
        except Exception as e:
            err(self, e)

    def _visible_panels(self):
        """اللوحات الظاهرة حالياً — ليطبعها القالب وحدها."""
        out = []
        for key, _t in self.panels:
            c = self.columns.get(key)
            try:
                if c is not None and c.isVisible():
                    out.append(key)
            except Exception:
                out.append(key)
        return out

    def _expanded_panels(self):
        """اللوحات التي جدولها مفرود — لتُطبع بتفاصيلها."""
        out = []
        for key, _t in self.panels:
            c = self.columns.get(key)
            try:
                if c is not None and c.table.isVisible():
                    out.append(key)
            except Exception:
                pass
        return out

    def refresh(self):
        with db(readonly=True) as conn:
            reload_combo(self.customer, sa.parties(conn, self.side),
                         lambda r: r["name"])
        if self.customer.count():
            self.customer_id = self.customer.currentData()
        # من عُرضت لوحاته تتحدّث أرقامها بما سُجّل بعدها (5.12.142) — كانت
        # تبقى كما هي عند العودة إلى الشاشة حتى يُضغط «تحديث اللوحات»
        self.reload_panels()


class SalesAnalyticsScreen(QtWidgets.QWidget):
    """الشاشة: قسم المبيعات وقسم المشتريات (5.12.142)."""

    def __init__(self, user):
        super().__init__()
        self.user = user
        self.sections = TitledSections(sa.SIDES[sa.SALE]["title"])
        self.sales = AnalysisSection(user, sa.SALE)
        # قسم المشتريات يُبنى عند أول فتحٍ له — فلا تبطؤ الشاشة بما لم يُطلب
        self.purchases = None
        self._buy_page = QtWidgets.QWidget()
        page = QtWidgets.QVBoxLayout(self._buy_page)
        page.setContentsMargins(0, 0, 0, 0)
        self.sections.addTab(self.sales, sa.SIDES[sa.SALE]["tab"])
        self.sections.addTab(self._buy_page, sa.SIDES[sa.BUY]["tab"])
        self.sections.currentChanged.connect(self._section_changed)
        from ui.widgets import plan_tabs
        plan_tabs.inner(self.sections, "تحليل مبيعات العملاء")
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.sections)

    def current(self):
        """القسم الظاهر الآن."""
        if self.sections.currentIndex() != 1:
            return self.sales
        if self.purchases is None:
            self.purchases = AnalysisSection(self.user, sa.BUY)
            self._buy_page.layout().addWidget(self.purchases)
        return self.purchases

    def _section_changed(self, _i):
        try:
            cur = self.current()
            self.sections.title.setText(cur.words["title"])
            cur.refresh()
        except Exception as e:
            err(self, e)

    def refresh(self):
        self.current().refresh()
