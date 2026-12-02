# -*- coding: utf-8 -*-
"""تقرير إنتاج خزينة التصنيع (5.11.8) — بترتيب المصنع نفسه:

    رصيد بداية الفترة
    − الوارد من التصنيع (عمليات التوريد كلها إجمالاً)
    − فواقد الورشة
    + الفصوص والأحجار المصروفة
    + الذهب المصروف إلى الخزينة (صرفٌ ناقص قبض — شاشة سندات الصرف والقبض)
    = رصيد نهاية الفترة

الفترة: اليوم · الأسبوع · الشهر · … · سنةٌ بعينها · أو من/إلى. وتحت الجدول
عمليات الفترة نفسها بندًا بندًا. ورصيد النهاية يطابق دفتر الأستاذ دائماً
(ما لا يقع في البنود الأربعة يظهر في «حركات أخرى» إن وُجد).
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
KIND_NAMES = {"supply": "توريد", "losses": "فواقد الورشة",
              "stones": "فصوص وأحجار", "gold": "ذهب (سند)",
              "other": "حركة أخرى"}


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
        head.addStretch(1)

        self.span = QtWidgets.QLabel()
        self.span.setObjectName("cardSub")
        self.table = make_table()
        self.table.setProperty("emptyText", "اختر الفترة ثم «عرض التقرير»")
        _enhance(self.table, key="khazina2")
        self.result = big_label()
        self.details = make_table()
        self.details.setProperty("emptyText", "لا عمليات في الفترة")
        _enhance(self.details, key="khazina2_lines")

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("تقرير إنتاج خزينة التصنيع"))
        lay.addLayout(head)
        lay.addWidget(self.span)
        lay.addWidget(self.table, 0)
        lay.addWidget(self.result)
        cap = QtWidgets.QLabel("عمليات الفترة على خزينة التصنيع")
        cap.setObjectName("cardSub")
        lay.addWidget(cap)
        lay.addWidget(self.details, 1)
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
            from models.reports import TREASURY_ITEMS, treasury_flow
            d1, d2 = dstr(self.d_from), dstr(self.d_to)
            if d1 > d2:
                raise ValueError("تاريخ «من» بعد تاريخ «إلى»")
            with db(readonly=True) as conn:
                r = treasury_flow(conn, d1, d2)
            u = kv.unit()

            def w(v):
                return _nf.f2(kv.g(v))
            t, n = r["totals"], r["counts"]
            rows = [("", f"رصيد بداية الفترة ({d1})", w(r["opening"]))]
            for k, title, sign in TREASURY_ITEMS:
                extra = ""
                if k == "gold":
                    extra = (f" — صرف {w(r['gold_issued'])} · قبض "
                             f"{w(r['gold_received'])}")
                elif n.get(k):
                    extra = f" — {n[k]} عملية"
                rows.append(("−" if sign < 0 else "+", title + extra, w(t[k])))
            if abs(t["other"]) >= 0.0005 or n.get("other"):
                rows.append(("±", f"حركات أخرى (قيد يومي · جرد · صب …) — "
                                  f"{n['other']} عملية", w(t["other"])))
            rows.append(("=", f"رصيد نهاية الفترة ({d2})", w(r["closing"])))
            fill(self.table, ["", "البند", f"الوزن ({u})"], rows)
            bold = QtGui.QFont(self.table.font())
            bold.setBold(True)
            for i in (0, len(rows) - 1):
                for c in range(3):
                    it = self.table.item(i, c)
                    if it is not None:
                        it.setFont(bold)
            self.table.setMaximumHeight(
                self.table.horizontalHeader().height()
                + sum(self.table.rowHeight(i) for i in range(len(rows))) + 8)
            self.span.setText(f"الفترة: {d1} ← {d2}")
            ok = r["matches"]
            self.result.setText(
                f"رصيد بداية الفترة {w(r['opening'])} − التوريد "
                f"{w(t['supply'])} − فواقد الورشة {w(t['losses'])} + الفصوص "
                f"والأحجار {w(t['stones'])} + الذهب {w(t['gold'])}"
                + (f" ± أخرى {w(t['other'])}"
                   if abs(t["other"]) >= 0.0005 else "")
                + f" = رصيد نهاية الفترة {w(r['closing'])} {u}   "
                + ("✔ يطابق دفتر الأستاذ" if ok else
                   f"⚠ دفتر الأستاذ {w(r['ledger_closing'])}"))
            fill(self.details,
                 ["التاريخ", "البند", "المستند", f"دخل الخزينة ({u})",
                  f"خرج من الخزينة ({u})"],
                 [(x["date"], KIND_NAMES.get(x["kind"], x["kind"]),
                   x.get("doc") or f"#{x['eid']}",
                   w(x["in"]) if x["in"] else "",
                   w(x["out"]) if x["out"] else "")
                  for x in r["lines"]])
            self._last = r
        except Exception as e:
            err(self, e)

    def refresh(self):
        pass
