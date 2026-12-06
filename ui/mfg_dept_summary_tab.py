# -*- coding: utf-8 -*-
"""تبويب «ملخص قسم التصنيع» في شاشة رواتب العمال والإدارة (5.12.15).

جدول فواقد الورشة (خياس كل قسم وإجماليه)، ثم رصيد خزينة التصنيع في
دفتر الأستاذ وتحته «الرصيد الواقعي» يُكتب للمطابقة وفرقه — لشهر الشاشة
أو لفترةٍ مخصّصة، ويُطبع كما يُرى. الحساب في `models.mfg_dept_summary`.

5.12.16: بلا لوحاتٍ كبيرة — جدولان في لوحتين أنيقتين: شريط عنوانٍ داكن
بذهبي، ورأس أعمدةٍ ذهبيٌّ فاتح، وصفوفٌ متناوبة، وصفّ إجماليٍّ داكن.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import mfg_dept_summary as ms
from services import karat_view as kv
from services import numfmt as _nf
from ui.widgets.common import date_edit, dstr, err, make_table

REAL = "الرصيد الواقعي"

BAL_KEYS = ["opening", "supply", "stones", "losses", "gold", "other",
            "closing"]


def _fmt(v):
    f = float(v or 0)
    return f"({_nf.f2(abs(f))})" if f < -0.0049 else _nf.f2(f)


def _two_lines(text):
    """عنوان عمودٍ طويل على سطرين متقاربين — فلا تُقصّ كلمةٌ على شاشةٍ
    صغيرة."""
    words = str(text).split(" ")
    if len(text) <= 12 or len(words) < 2:
        return text
    best, cut = None, 1
    for i in range(1, len(words)):
        d = abs(len(" ".join(words[:i])) - len(" ".join(words[i:])))
        if best is None or d < best:
            best, cut = d, i
    return " ".join(words[:cut]) + "\n" + " ".join(words[cut:])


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


_LIGHT = {"surface": "#FFFFFF", "surface2": "#FAF8F3", "ink": "#0B0907",
          "barBg": "#2B2723", "barFg": "#F3EEE2", "gold": "#9A7B22",
          "goldBright": "#C9A227", "goldRing": "#E4C665",
          "goldEdge": "#E0CC8F", "goldEdge2": "#B99B33",
          "goldSoft": "#F3E9CE", "goldSoft2": "#F7EFD9", "goldSel": "#EFDFAE",
          "hdrFg": "#1E1A14", "line": "#E3DDD0", "sumBg": "#FDF3E2",
          "totBg": "#1C1A17", "green": "#0F5A24", "red": "#A33131",
          "redText": "#9A1414", "muted": "#4A443A"}


def _look():
    """(المقياس، الألوان) من السمة الحالية — تُقرأ عند كل عرض فتتبع
    تبديل السمة."""
    try:
        from ui import theme
        k = float(theme.current_scale() or 1.0)
        pal = dict(_LIGHT)
        pal.update(theme.palette(theme.current_theme()) or {})
        return k, pal
    except Exception:
        return 1.0, dict(_LIGHT)


def _mix(a, b, t):
    """لونٌ بين a و b (t = 0 ⇒ a)."""
    ca, cb = QtGui.QColor(a), QtGui.QColor(b)
    return QtGui.QColor(
        round(ca.red() + (cb.red() - ca.red()) * t),
        round(ca.green() + (cb.green() - ca.green()) * t),
        round(ca.blue() + (cb.blue() - ca.blue()) * t)).name()


class _Panel(QtWidgets.QFrame):
    """لوحة جدول: شريط عنوانٍ داكن بخطٍّ ذهبي ووسمٍ صغير، ثم الجدول."""

    def __init__(self, title, table, parent=None):
        super().__init__(parent)
        self.setObjectName("mdPanel")
        self.table = table
        head = QtWidgets.QFrame()
        head.setObjectName("mdHead")
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("mdTitle")
        self.tag = QtWidgets.QLabel("")
        self.tag.setObjectName("mdTag")
        hl = QtWidgets.QHBoxLayout(head)
        hl.setContentsMargins(16, 10, 16, 10)
        hl.addWidget(self.title)
        hl.addStretch(1)
        hl.addWidget(self.tag)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 12)
        lay.setSpacing(0)
        lay.addWidget(head)
        lay.addWidget(table)
        self.restyle()

    def restyle(self):
        k, p = _look()
        band = _mix(p["barBg"], p["gold"], 0.28)
        self.setStyleSheet(
            f"QFrame#mdPanel {{ background: {p['surface']};"
            f" border: 1px solid {p['goldEdge']}; border-radius: 14px; }}"
            " QFrame#mdHead { background: qlineargradient(x1:0, y1:0,"
            f" x2:1, y2:0, stop:0 {p['barBg']}, stop:1 {band});"
            " border: none; border-top-left-radius: 13px;"
            " border-top-right-radius: 13px;"
            f" border-bottom: 2px solid {p['goldBright']}; }}"
            f" QLabel#mdTitle {{ color: {p['goldRing']}; background:"
            f" transparent; font-size: {15 * k:.1f}pt; font-weight: bold; }}"
            f" QLabel#mdTag {{ color: {p['barFg']}; background: transparent;"
            f" border: 1px solid {p['goldEdge2']}; border-radius: 11px;"
            f" padding: 3px 12px; font-size: {10.5 * k:.1f}pt; }}")
        t = self.table
        t.setFrameShape(QtWidgets.QFrame.NoFrame)
        t.setAlternatingRowColors(True)
        t.setShowGrid(True)
        t.setStyleSheet(
            f"QTableWidget {{ border: none; background: {p['surface']};"
            f" alternate-background-color: {p['surface2']};"
            f" gridline-color: {p['line']}; color: {p['ink']};"
            f" font-size: {12.5 * k:.1f}pt;"
            f" selection-background-color: {p['goldSel']};"
            f" selection-color: {p['ink']}; }}"
            " QTableWidget::item { padding: 6px 4px; }"
            f" QHeaderView::section {{ background: {p['goldSoft']};"
            f" color: {p['hdrFg']}; font-size: {11 * k:.1f}pt;"
            " font-weight: bold; padding: 10px 4px; border: none;"
            f" border-left: 1px solid {p['goldEdge']};"
            f" border-bottom: 2px solid {p['goldEdge2']}; }}")
        vh = t.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(int(40 * k))
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        t.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignCenter)
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)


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
        self.t_loss = make_table()
        self.t_loss.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.p_loss = _Panel("فواقد الورشة", self.t_loss)

        # ── ٢) رصيد الخزينة في الدفتر + ٣) الرصيد الواقعي للمطابقة ──
        self.t_bal = make_table()
        self.t_bal.cellChanged.connect(self._manual_edited)
        self.p_bal = _Panel("رصيد خزينة التصنيع — دفتر الأستاذ", self.t_bal)
        self.match = QtWidgets.QLabel("")
        self.match.setAlignment(QtCore.Qt.AlignCenter)
        self.match.setVisible(False)
        mrow = QtWidgets.QHBoxLayout()
        mrow.addStretch(1)
        mrow.addWidget(self.match)
        mrow.addStretch(1)

        body = QtWidgets.QWidget()
        bl = QtWidgets.QVBoxLayout(body)
        bl.setContentsMargins(2, 2, 2, 2)
        bl.setSpacing(14)
        bl.addWidget(self.p_loss)
        bl.addWidget(self.p_bal)
        bl.addLayout(mrow)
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
        self.p_loss.restyle()
        self.p_bal.restyle()
        self._fill_losses(secs, tot)
        self._fill_balance(sysv, man)
        self._dirty = False

    def _fill_losses(self, secs, tot):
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
        # «خياس القسم» عمود الخلاصة: عريضٌ بلون الذهب
        _k, p = _look()
        last = len(hdr) - 1
        for r in range(len(rows) - 1):
            it = self.t_loss.item(r, last)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            it.setForeground(QtGui.QBrush(QtGui.QColor(p["gold"])))
        self.p_loss.tag.setText(f"{tot['workers']} عامل · الإنتاج "
                                f"{_fmt(tot['production'])}")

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
                [REAL] + [_fmt(man.get(k, 0)) for k in keys],
                ["الفرق"] + [_fmt(man.get(k, 0) - sys_d[k]) for k in keys]]
        self._loading = True
        try:
            self._grid(self.t_bal, hdr, rows, wrap=True)
            _k, p = _look()
            brush = lambda c: QtGui.QBrush(QtGui.QColor(c))  # noqa: E731
            real_bg = brush(p["goldSoft2"])
            cl_bg = brush(p["sumBg"])
            ok_bg = brush(_mix(p["surface"], p["green"], 0.14))
            bad_bg = brush(_mix(p["surface"], p["red"], 0.16))
            head = self.t_bal.item(1, 0)
            head.setBackground(real_bg)
            head.setForeground(brush(p["gold"]))
            head.setToolTip("اكتب الرصيد الواقعي لكل عمود — يُقارَن بالنظام")
            for c, k in enumerate(keys, start=1):
                it = self.t_bal.item(1, c)
                if k == "closing":
                    for r in (0, 1):
                        cell = self.t_bal.item(r, c)
                        cell.setBackground(cl_bg)
                        f = cell.font()
                        f.setBold(True)
                        cell.setFont(f)
                else:
                    it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                    it.setBackground(real_bg)
                    it.setToolTip("اكتب الرصيد الواقعي")
                d = self.t_bal.item(2, c)
                bad = abs(man.get(k, 0) - sys_d[k]) >= 0.005
                d.setBackground(bad_bg if bad else ok_bg)
                d.setForeground(brush(p["red"] if bad else p["green"]))
                f = d.font()
                f.setBold(True)
                d.setFont(f)
        finally:
            self._loading = False
        self.p_bal.tag.setText(f"الأرقام بـ {kv.unit()}")
        diff = man["closing"] - sys_d["closing"]
        entered = any(abs(man.get(k, 0)) >= 0.0005 for k in ms.COLS)
        if not entered:
            self._set_match("", None)
        elif abs(diff) < 0.005:
            self._set_match(f"✔ {REAL} مطابقٌ لرصيد النظام", True)
        else:
            self._set_match(f"✘ غير مطابق — الفرق في رصيد النهاية "
                            f"{_fmt(diff)} {kv.unit()}", False)

    def _set_match(self, text, ok):
        """سطر الحكم: شارةٌ خضراء إن طابق الرصيد الواقعي، وحمراء إن خالف."""
        self.match.setText(text)
        self.match.setVisible(bool(text))
        if not text:
            return
        k, p = _look()
        c = p["green"] if ok else p["red"]
        self.match.setStyleSheet(
            f"QLabel {{ color: {c}; background: {_mix(p['surface'], c, 0.12)};"
            f" border: 1.5px solid {c}; border-radius: 16px;"
            f" padding: 8px 26px; font-size: {13 * k:.1f}pt;"
            " font-weight: bold; }")

    def _grid(self, t, hdr, rows, total_last=False, wrap=False):
        from ui.widgets.table_fit import fit_columns
        _k, p = _look()
        t.blockSignals(True)
        try:
            t.clear()
            t.setColumnCount(len(hdr))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(
                [_two_lines(h) for h in hdr] if wrap else hdr)
            for i, row in enumerate(rows):
                tot = total_last and i == len(rows) - 1
                for j, v in enumerate(row):
                    it = QtWidgets.QTableWidgetItem(str(v))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    it.setFlags(QtCore.Qt.ItemIsEnabled
                                | QtCore.Qt.ItemIsSelectable)
                    if j == 0 or tot:
                        f = it.font()
                        f.setBold(True)
                        it.setFont(f)
                    if tot:
                        it.setBackground(QtGui.QBrush(QtGui.QColor(
                            p["totBg"])))
                        it.setForeground(QtGui.QBrush(QtGui.QColor(
                            p["goldRing"])))
                    t.setItem(i, j, it)
            hh = t.horizontalHeader()
            h = max(hh.sizeHint().height(), hh.height(), 44)
            t.setFixedHeight(h + sum(t.rowHeight(i) for i in range(len(rows)))
                             + 4)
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
