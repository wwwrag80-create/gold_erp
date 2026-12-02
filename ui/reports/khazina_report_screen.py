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

from ui import kit

from database.database import db
from services import karat_view as kv
from ui.widgets.common import (big_label, date_edit, dstr, err, fill,
                               make_table, title_label)
from ui.widgets.table_tools import enhance as _enhance
from services import numfmt as _nf
from services import work_year as _wy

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

        head = QtWidgets.QHBoxLayout()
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
        self.table = make_table()
        self.table.setProperty("emptyText", "اختر الفترة ثم «عرض التقرير»")
        _enhance(self.table, key="khazina2")
        self.result = big_label()
        self.result.setWordWrap(True)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("تقرير إنتاج خزينة التصنيع"))
        lay.addLayout(head)
        lay.addWidget(self.span)
        lay.addWidget(self.table, 0)
        lay.addWidget(self.result)
        lay.addStretch(1)
        self._fill_years()
        self._period_changed()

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
            a, b = dp.period_range(k)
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
            fill(self.table, ["", "البند", f"الوزن ({u})"],
                 [(sign, title, _nf.f2(kv.g(v)))
                  for sign, title, v, _b in rows])
            bold = QtGui.QFont(self.table.font())
            bold.setBold(True)
            band = QtGui.QBrush(QtGui.QColor("#F7EFD9"))
            for i, (_s, _t, _v, strong) in enumerate(rows):
                for c in range(3):
                    it = self.table.item(i, c)
                    if it is None:
                        continue
                    it.setTextAlignment(
                        (QtCore.Qt.AlignRight if c == 1 else
                         QtCore.Qt.AlignCenter) | QtCore.Qt.AlignVCenter)
                    if strong:
                        it.setFont(bold)
                        it.setBackground(band)
            hh = self.table.horizontalHeader()
            hh.setSectionResizeMode(0, QtWidgets.QHeaderView.ResizeToContents)
            hh.setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
            hh.setSectionResizeMode(2, QtWidgets.QHeaderView.ResizeToContents)
            self.table.verticalHeader().setVisible(False)
            self.table.setMaximumHeight(
                hh.height() + sum(self.table.rowHeight(i)
                                  for i in range(len(rows))) + 8)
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
