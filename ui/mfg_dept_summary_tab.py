# -*- coding: utf-8 -*-
"""تبويب «ملخص قسم التصنيع» في شاشة رواتب العمال والإدارة (5.12.15).

لوحات فواقد الورشة (خياس كل قسم وإجماليه، ومعه المسجّل في الدفتر)،
ثم رصيد خزينة التصنيع في دفتر الأستاذ، ثم سطرٌ يدوي للمطابقة وفرقه —
لشهر الشاشة أو لفترةٍ مخصّصة، ويُطبع كما يُرى. الحساب في
`models.mfg_dept_summary`.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import mfg_dept_summary as ms
from services import karat_view as kv
from services import numfmt as _nf
from ui.widgets.common import Card, date_edit, dstr, err, make_table

BAL_KEYS = ["opening", "supply", "stones", "losses", "gold", "other",
            "closing"]


def _fmt(v):
    f = float(v or 0)
    return f"({_nf.f2(abs(f))})" if f < -0.0049 else _nf.f2(f)


def _parse(text):
    s = str(text or "").strip().replace(",", "").replace("٬", "")
    s = s.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩٫", "0123456789."))
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1].strip()
    try:
        v = float(s or 0)
    except ValueError:
        v = 0.0
    return -v if neg else v


def _title(text):
    lbl = QtWidgets.QLabel(text)
    try:
        from ui import theme
        k = float(theme.current_scale() or 1.0)
        gold = theme.palette(theme.current_theme()).get("gold", "#9A7B22")
    except Exception:
        k, gold = 1.0, "#9A7B22"
    lbl.setStyleSheet(f"QLabel {{ font-size: {15 * k:.1f}pt; font-weight:"
                      f" bold; color: {gold}; padding: 4px 2px; }}")
    return lbl


class MfgDeptSummaryTab(QtWidgets.QWidget):
    def __init__(self, user, period_fn, label_fn, parent=None):
        super().__init__(parent)
        self.user = user or {}
        self._period_fn, self._label_fn = period_fn, label_fn
        self._loading = False
        self._dirty = False
        self._range = None
        self._sys = {}
        self._show_other = False

        # ── الفترة ──
        self.mode = kit.ComboBox()
        self.mode.addItem("شهر الشاشة", "month")
        self.mode.addItem("تخصيص (من · إلى)", "custom")
        self.mode.setMinimumWidth(160)
        self.d_from = date_edit()
        self.d_to = date_edit()
        d1, d2 = ms.month_range(self._period_fn())
        self.d_from.setDate(QtCore.QDate.fromString(d1, "yyyy-MM-dd"))
        self.d_to.setDate(QtCore.QDate.fromString(d2, "yyyy-MM-dd"))
        self.mode.currentIndexChanged.connect(self._mode_changed)
        btn = kit.PushButton("↻ عرض")
        btn.clicked.connect(self.load)
        btn_print = kit.PushButton("🖨 طباعة الملخص")
        btn_print.clicked.connect(self.print)
        self.span = QtWidgets.QLabel("")
        self.span.setObjectName("cardSub")
        bar = QtWidgets.QHBoxLayout()
        bar.setSpacing(6)
        bar.addWidget(QtWidgets.QLabel("الفترة:"))
        bar.addWidget(self.mode)
        bar.addWidget(QtWidgets.QLabel("من:"))
        bar.addWidget(self.d_from)
        bar.addWidget(QtWidgets.QLabel("إلى:"))
        bar.addWidget(self.d_to)
        bar.addWidget(btn)
        bar.addStretch(1)
        bar.addWidget(self.span)
        bar.addWidget(btn_print)

        # ── ١) فواقد الورشة ──
        self.cards = {}
        crow = QtWidgets.QHBoxLayout()
        crow.setSpacing(8)
        from models import worker_production as wp
        for sec, label in wp.SECTIONS.items():
            c = Card(f"خياس {label}", "")
            self.cards[sec] = c
            crow.addWidget(c)
        self.c_total = Card("إجمالي الخياس", "", summary=True)
        self.c_book = Card("فواقد الورشة في الدفتر", "")
        crow.addWidget(self.c_total)
        crow.addWidget(self.c_book)
        self.t_loss = make_table()
        self.t_loss.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)

        # ── ٢) رصيد الخزينة في الدفتر + ٣) المطابقة اليدوية ──
        self.t_bal = make_table()
        self.t_bal.cellChanged.connect(self._manual_edited)
        self.match = QtWidgets.QLabel("")
        self.match.setAlignment(QtCore.Qt.AlignCenter)
        f = self.match.font()
        f.setBold(True)
        f.setPointSizeF(f.pointSizeF() * 1.1)
        self.match.setFont(f)

        body = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(8)
        bl.addWidget(_title("فواقد الورشة"))
        bl.addLayout(crow)
        bl.addWidget(self.t_loss)
        bl.addSpacing(6)
        bl.addWidget(_title("رصيد خزينة التصنيع — دفتر الأستاذ"))
        bl.addWidget(self.t_bal)
        bl.addWidget(self.match)
        bl.addStretch(1)
        area = QtWidgets.QScrollArea()
        area.setWidgetResizable(True)
        area.setFrameShape(QtWidgets.QFrame.NoFrame)
        area.setWidget(body)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(6)
        lay.addLayout(bar)
        lay.addWidget(area, 1)
        self._mode_changed()

    # ══ الفترة ══
    def _mode_changed(self, *_):
        custom = self.mode.currentData() == "custom"
        self.d_from.setEnabled(custom)
        self.d_to.setEnabled(custom)

    def range(self):
        if self.mode.currentData() == "custom":
            a, b = dstr(self.d_from), dstr(self.d_to)
            return (a, b) if a <= b else (b, a)
        return ms.month_range(self._period_fn())

    def label(self):
        d1, d2 = self.range()
        if self.mode.currentData() != "custom":
            return f"{self._label_fn()} ({d1} ← {d2})"
        return f"{d1} ← {d2}"

    # ══ التحميل ══
    def load(self):
        self.autosave()
        d1, d2 = self.range()
        if self.mode.currentData() != "custom":
            self.d_from.setDate(QtCore.QDate.fromString(d1, "yyyy-MM-dd"))
            self.d_to.setDate(QtCore.QDate.fromString(d2, "yyyy-MM-dd"))
        try:
            with db(readonly=True) as conn:
                secs, tot = ms.losses(conn, d1, d2)
                sysv = ms.system(conn, d1, d2)
                man = ms.manual(conn, d1, d2)
        except Exception as e:
            err(self, e)
            return
        self._range, self._sys = (d1, d2), sysv
        self.span.setText(self.label())
        self._fill_losses(secs, tot, sysv)
        self._fill_balance(sysv, man)
        self._dirty = False

    def _fill_losses(self, secs, tot, sysv):
        for s in secs:
            c = self.cards.get(s["section"])
            if c is not None:
                c.set_value(_fmt(s["section_loss"]),
                            f"{s['workers']} عامل · الإنتاج "
                            f"{_fmt(s['production'])}")
        self.c_total.set_value(_fmt(tot["section_loss"]),
                               f"{tot['workers']} عامل")
        self.c_book.set_value(_nf.f2(kv.g(sysv["losses"])),
                              f"{kv.unit()} · "
                              f"{sysv['counts'].get('losses', 0)} سند")
        hdr = ["القسم", "العمال", "الإنتاج", "ذهب باقي", "المرجع",
               "الخياس الموجب", "خياس القسم"]
        rows = [[s["label"], str(s["workers"]), _fmt(s["production"]),
                 _fmt(s["remaining"]), _fmt(s["ref750"]),
                 _fmt(s["loss_pos"]), _fmt(s["section_loss"])]
                for s in secs]
        rows.append(["الإجمالي", str(tot["workers"]),
                     _fmt(tot["production"]), _fmt(tot["remaining"]),
                     _fmt(tot["ref750"]), _fmt(tot["loss_pos"]),
                     _fmt(tot["section_loss"])])
        self._grid(self.t_loss, hdr, rows, total_last=True)

    def _bal_cols(self):
        keys = [k for k in BAL_KEYS if k != "other" or self._show_other]
        hdr = ["البيان"] + [
            (f"{ms.SIGNS[k]} " if k in ms.SIGNS else
             "= " if k == "closing" else "") + ms.LABELS[k] for k in keys]
        return keys, hdr

    def _fill_balance(self, sysv, man):
        self._show_other = abs(float(sysv.get("other") or 0)) >= 0.0005 \
            or bool((man or {}).get("other"))
        keys, hdr = self._bal_cols()
        sys_d = {k: kv.g(sysv.get(k, 0)) for k in BAL_KEYS}
        man = dict(man or {k: 0.0 for k in ms.COLS})
        man["closing"] = ms.closing_of(man)
        rows = [["النظام (دفتر الأستاذ)"] + [_fmt(sys_d[k]) for k in keys],
                ["يدوي — للمطابقة"] + [_fmt(man.get(k, 0)) for k in keys],
                ["الفرق"] + [_fmt(man.get(k, 0) - sys_d[k]) for k in keys]]
        self._loading = True
        try:
            self._grid(self.t_bal, hdr, rows)
            pal = self._pal()
            soft = QtGui.QColor(pal.get("goldSoft2", "#F7EFD9"))
            for c, k in enumerate(keys, start=1):
                it = self.t_bal.item(1, c)
                if k != "closing":
                    it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                    it.setBackground(QtGui.QBrush(soft))
                d = self.t_bal.item(2, c)
                bad = abs(man.get(k, 0) - sys_d[k]) >= 0.005
                d.setForeground(QtGui.QBrush(QtGui.QColor(
                    pal.get("red", "#A33131") if bad else
                    pal.get("green", "#0F5A24"))))
        finally:
            self._loading = False
        diff = man["closing"] - sys_d["closing"]
        entered = any(abs(man.get(k, 0)) >= 0.0005 for k in ms.COLS)
        if not entered:
            self.match.setText("")
        elif abs(diff) < 0.005:
            self.match.setText("✔ رصيد النهاية اليدوي مطابقٌ لرصيد النظام")
        else:
            self.match.setText(f"✘ غير مطابق — الفرق في رصيد النهاية "
                               f"{_fmt(diff)} {kv.unit()}")

    def _pal(self):
        try:
            from ui import theme
            return theme.palette(theme.current_theme())
        except Exception:
            return {}

    def _grid(self, t, hdr, rows, total_last=False):
        from ui.widgets.table_fit import fit_columns
        t.blockSignals(True)
        try:
            t.clear()
            t.setColumnCount(len(hdr))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(hdr)
            t.verticalHeader().setVisible(False)
            pal = self._pal()
            for i, row in enumerate(rows):
                for j, v in enumerate(row):
                    it = QtWidgets.QTableWidgetItem(str(v))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    it.setFlags(QtCore.Qt.ItemIsEnabled
                                | QtCore.Qt.ItemIsSelectable)
                    if j == 0 or (total_last and i == len(rows) - 1):
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                    if total_last and i == len(rows) - 1:
                        it.setBackground(QtGui.QBrush(QtGui.QColor(
                            pal.get("totBg", "#1C1A17"))))
                        it.setForeground(QtGui.QBrush(QtGui.QColor(
                            pal.get("totFg", "#FFFFFF"))))
                    t.setItem(i, j, it)
            h = t.horizontalHeader().height() or 44
            t.setFixedHeight(h + sum(t.rowHeight(i) for i in range(len(rows)))
                             + 8)
            fit_columns(t, [18] + [10] * (len(hdr) - 1), min_px=60)
        finally:
            t.blockSignals(False)

    # ══ السطر اليدوي ══
    def _read_manual(self):
        keys, _h = self._bal_cols()
        vals = {k: 0.0 for k in ms.COLS}
        for c, k in enumerate(keys, start=1):
            if k == "closing":
                continue
            it = self.t_bal.item(1, c)
            vals[k] = _parse(it.text() if it is not None else "")
        return vals

    def _manual_edited(self, r, c):
        if self._loading or r != 1:
            return
        self._dirty = True
        self._fill_balance(self._sys, self._read_manual())

    def autosave(self):
        if not self._dirty or self._range is None:
            return True
        try:
            with db() as conn:
                ms.save_manual(conn, self._range[0], self._range[1],
                               self._read_manual(),
                               self.user.get("username"))
            self._dirty = False
            return True
        except Exception as e:
            err(self, e)
            return False

    # ══ الطباعة ══
    def print(self):
        try:
            self.autosave()
            d1, d2 = self.range()
            from services import print_manager
            print_manager.preview_document(
                self, "mfg_dept_summary", 0, date_from=d1, date_to=d2,
                period_label=self.label())
        except Exception as e:
            err(self, e)
