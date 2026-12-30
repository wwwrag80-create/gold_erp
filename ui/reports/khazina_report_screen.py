# -*- coding: utf-8 -*-
"""تقرير إنتاج خزينة التصنيع (5.11.8) — بترتيب المصنع نفسه:

    رصيد بداية الفترة
    − الوارد من التصنيع (عمليات التوريد كلها إجمالاً)
    − فواقد الورشة
    + الفصوص والأحجار المصروفة
    + الذهب المصروف إلى الخزينة (صرفٌ ناقص قبض — شاشة سندات الصرف والقبض)
    = رصيد نهاية الفترة

الفترة: اليوم · الأسبوع · الشهر · … · سنةٌ بعينها · أو من/إلى. والشاشة
ملخّصٌ وحده في جدولٍ مرتّب يُطبع كما يُرى (5.11.9). ورصيد النهاية يطابق
دفتر الأستاذ دائماً (ما لا يقع في البنود الأربعة يظهر في «حركات أخرى»).
"""
import datetime as _dt

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit, theme

from database.database import db
from services import karat_view as kv
from ui.widgets.common import big_label, date_edit, dstr, err, title_label
from services import numfmt as _nf
from services import work_year as _wy
from ui.widgets.wrap_row import WrapRow

PERIODS = (("month", "هذا الشهر"), ("prev_month", "الشهر الماضي"),
           ("week", "هذا الأسبوع"), ("today", "اليوم"),
           ("last3", "آخر 3 أشهر"), ("last6", "آخر 6 أشهر"),
           ("quarter", "هذا الربع"), ("year", "هذه السنة"),
           ("prev_year", "السنة الماضية"), ("custom", "تخصيص (من · إلى)"))


class KhazinaReportScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.period = kit.ComboBox()
        for k, t in PERIODS:
            self.period.addItem(t, k)
        self.period.setMinimumWidth(170)
        self.year = kit.ComboBox()
        self.year.setMinimumWidth(120)
        self.d_from = date_edit()
        self.d_from.setDate(_wy.qstart())
        self.d_to = date_edit()
        btn = kit.PushButton("عرض التقرير")
        btn.setObjectName("homeBtn")
        btn.clicked.connect(self.load)
        self.btn_print = kit.PushButton("🖨 طباعة الملخص")
        self.btn_print.clicked.connect(self.print_summary)
        self.period.currentIndexChanged.connect(self._period_changed)
        self.year.currentIndexChanged.connect(self._year_changed)

        head = WrapRow()
        head.addWidget(QtWidgets.QLabel("الفترة:"))
        head.addWidget(self.period)
        head.addWidget(QtWidgets.QLabel("أو سنة:"))
        head.addWidget(self.year)
        head.addWidget(QtWidgets.QLabel("من:"))
        head.addWidget(self.d_from)
        head.addWidget(QtWidgets.QLabel("إلى:"))
        head.addWidget(self.d_to)
        head.addWidget(btn)
        head.addWidget(self.btn_print)
        head.addStretch(1)

        self.span = QtWidgets.QLabel()
        self.span.setObjectName("cardSub")
        self.table = self._summary_table()
        self.result = big_label()
        self.result.setWordWrap(True)

        # 5.11.9: الملخّص جدولٌ كامل الارتفاع (لا تمرير داخله)، في الوسط
        # بعرضٍ مريح — كان يُحشر في نحو ثلاثة أسطر بشريط تمرير
        mid = QtWidgets.QHBoxLayout()
        mid.addStretch(1)
        mid.addWidget(self.table, 8)
        mid.addStretch(1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("تقرير إنتاج خزينة التصنيع"))
        lay.addLayout(head)
        lay.addWidget(self.span)
        lay.addSpacing(6)
        lay.addLayout(mid)
        self.result.setAlignment(QtCore.Qt.AlignCenter)
        lay.addWidget(self.result)
        lay.addStretch(1)
        self._fill_years()
        self._period_changed()

    # ══════════ جدول الملخّص ══════════
    ROW_H = 46

    def _summary_table(self):
        t = QtWidgets.QTableWidget(0, 3)
        t.setHorizontalHeaderLabels(["", "البند", "الوزن"])
        t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        t.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        t.setFocusPolicy(QtCore.Qt.NoFocus)
        t.setAlternatingRowColors(False)     # الألوان من الصفوف نفسها
        t.setWordWrap(True)
        t.setTextElideMode(QtCore.Qt.ElideNone)
        t.setShowGrid(True)
        t.verticalHeader().setVisible(False)
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setSizeAdjustPolicy(QtWidgets.QAbstractScrollArea.AdjustIgnored)
        t.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                        QtWidgets.QSizePolicy.Fixed)
        t.setMinimumWidth(560)
        t.setMaximumWidth(1100)
        f = QtGui.QFont(t.font())
        f.setPointSizeF(max(f.pointSizeF(), 10.5) + 1.5)
        t.setFont(f)
        self._paint(t)
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Fixed)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        hh.setSectionResizeMode(2, QtWidgets.QHeaderView.Fixed)
        t.setColumnWidth(0, 56)
        t.setColumnWidth(2, 230)
        t.verticalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Fixed)
        t.verticalHeader().setDefaultSectionSize(self.ROW_H)
        return t

    def _paint(self, t):
        """ألوان الجدول — وفي «فنية» لونُها الصافي الواحد بلا إطار."""
        c = theme.CLEAR
        edge, ground, grid, head, ink, line = (
            ("transparent", c["surface"], c["grid"], c["hdrBg"], c["hdrFg"],
             c["hdrLine"]) if theme.clear() else
            ("#E2D3A8", "#FFFDF7", "#EFE6CC", "#F3EAD3", "#5A4318",
             "#E2D3A8"))
        css = (f"QTableWidget{{border:1px solid {edge};border-radius:12px;"
               f"background:{ground};gridline-color:{grid}}}"
               f"QHeaderView::section{{background:{head};color:{ink};"
               "font-weight:bold;padding:8px;border:0;border-bottom:"
               f"1px solid {line}}}")
        if css != t.styleSheet():
            t.setStyleSheet(css)

    def _fit(self):
        """ارتفاع الجدول = عنوانه + كل صفوفه — فيظهر كاملاً بلا تمرير.
        والبند الطويل في شاشةٍ ضيّقة يُلفّ سطرين بدل أن يُقصّ."""
        t = self.table
        hh = t.horizontalHeader()
        w = max(80, t.columnWidth(1) - 28)
        for i in range(t.rowCount()):
            it = t.item(i, 1)
            if it is None:
                continue
            fm = QtGui.QFontMetrics(it.font() if it.font() else t.font())
            need = fm.boundingRect(0, 0, w, 0, QtCore.Qt.TextWordWrap,
                                   it.text()).height() + 18
            base = self.ROW_H + (6 if it.data(QtCore.Qt.UserRole) else 0)
            t.setRowHeight(i, max(base, need))
        head = max(hh.height(), hh.sizeHint().height(), 38)
        rows = sum(t.rowHeight(i) for i in range(t.rowCount()))
        t.setFixedHeight(head + rows + 2 * t.frameWidth() + 4)

    def showEvent(self, e):
        super().showEvent(e)
        QtCore.QTimer.singleShot(0, self._fit)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        QtCore.QTimer.singleShot(0, self._fit)

    # ══════════ الفترة ══════════
    def _fill_years(self):
        this = _dt.date.today().year
        first = this
        try:
            with db(readonly=True) as conn:
                r = conn.execute("SELECT MIN(entry_date) d FROM journal_entries"
                                 " WHERE is_deleted=0").fetchone()
            if r and r["d"]:
                first = min(this, int(str(r["d"])[:4]))
        except Exception:
            pass
        self.year.blockSignals(True)
        self.year.clear()
        self.year.addItem("—", None)
        for y in range(this, first - 1, -1):
            self.year.addItem(str(y), y)
        self.year.blockSignals(False)

    def _set_dates(self, a, b):
        for w, v in ((self.d_from, a), (self.d_to, b)):
            if v:
                w.setDate(QtCore.QDate.fromString(str(v), "yyyy-MM-dd"))

    def _period_changed(self, *_):
        k = self.period.currentData()
        custom = k == "custom"
        self.d_from.setEnabled(custom)
        self.d_to.setEnabled(custom)
        if not custom:
            from models import dash_panels as dp
            a, b = dp.period_range(k, _wy.ref_date())
            self._set_dates(a, b)
            self.year.blockSignals(True)
            self.year.setCurrentIndex(0)
            self.year.blockSignals(False)

    def _year_changed(self, *_):
        y = self.year.currentData()
        if not y:
            return
        self.period.blockSignals(True)
        self.period.setCurrentIndex(self.period.findData("custom"))
        self.period.blockSignals(False)
        self.d_from.setEnabled(True)
        self.d_to.setEnabled(True)
        self._set_dates(f"{y}-01-01", f"{y}-12-31")
        self.load()

    # ══════════ التقرير ══════════
    def load(self):
        try:
            from models.reports import summary_rows, treasury_flow
            d1, d2 = dstr(self.d_from), dstr(self.d_to)
            if d1 > d2:
                raise ValueError("تاريخ «من» بعد تاريخ «إلى»")
            with db(readonly=True) as conn:
                r = treasury_flow(conn, d1, d2)
            u = kv.unit()
            rows = summary_rows(r, d1, d2)
            t = self.table
            t.setHorizontalHeaderLabels(["", "البند", f"الوزن ({u})"])
            t.setRowCount(len(rows))
            bold = QtGui.QFont(t.font())
            bold.setBold(True)
            self._paint(t)
            c = theme.CLEAR
            a, b, z = ((c["totBg"], c["surface"], c["surface2"])
                       if theme.clear() else
                       ("#F3E6C2", "#FFFDF7", "#FBF6EA"))
            band = QtGui.QBrush(QtGui.QColor(a))
            plain = (QtGui.QBrush(QtGui.QColor(b)),
                     QtGui.QBrush(QtGui.QColor(z)))
            red = QtGui.QBrush(QtGui.QColor("#9A1414"))
            green = QtGui.QBrush(QtGui.QColor("#1E6B33"))
            for i, (sign, title, v, strong) in enumerate(rows):
                vals = (sign, title, _nf.f2(kv.g(v)))
                for c, txt in enumerate(vals):
                    it = QtWidgets.QTableWidgetItem(txt)
                    # البند يبدأ من اليمين دائماً (مطلقاً — لا يُعكس مع اتجاه
                    # الواجهة العربية فيذهب يساراً)
                    it.setTextAlignment(
                        (QtCore.Qt.AlignRight | QtCore.Qt.AlignAbsolute
                         if c == 1 else QtCore.Qt.AlignCenter)
                        | QtCore.Qt.AlignVCenter)
                    if c == 1:
                        it.setToolTip(txt)
                    if c == 0 and sign in ("−", "+"):
                        it.setForeground(red if sign == "−" else green)
                        it.setFont(bold)
                    if strong:
                        it.setFont(bold)
                        it.setBackground(band)
                        it.setData(QtCore.Qt.UserRole, True)
                    else:
                        it.setBackground(plain[i % 2])
                    t.setItem(i, c, it)
                t.setRowHeight(i, self.ROW_H + (6 if strong else 0))
            self._fit()
            QtCore.QTimer.singleShot(0, self._fit)
            self.span.setText(f"الفترة: {d1} ← {d2}")
            self.result.setText(
                ("✔ رصيد النهاية يطابق رصيد خزينة التصنيع في دفتر الأستاذ"
                 if r["matches"] else
                 f"⚠ دفتر الأستاذ {_nf.f2(kv.g(r['ledger_closing']))} {u}"))
            self._last = (d1, d2)
        except Exception as e:
            err(self, e)

    def print_summary(self):
        try:
            if not getattr(self, "_last", None):
                self.load()
            d1, d2 = getattr(self, "_last", (dstr(self.d_from),
                                             dstr(self.d_to)))
            from services import print_manager
            print_manager.preview_document(self, "khazina_summary", 0,
                                           date_from=d1, date_to=d2)
        except Exception as e:
            err(self, e)

    def refresh(self):
        pass
