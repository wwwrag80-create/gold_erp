# -*- coding: utf-8 -*-
"""تبويب «ملخص قسم التصنيع» في شاشة رواتب العمال والإدارة (5.12.15).

جدول فواقد الورشة (خياس كل قسم وإجماليه)، ثم رصيد خزينة التصنيع في
دفتر الأستاذ وتحته «الرصيد الواقعي» يُكتب للمطابقة وفرقه — لشهر الشاشة
أو لفترةٍ مخصّصة، ويُطبع كما يُرى. الحساب في `models.mfg_dept_summary`.

5.12.16: بلا لوحاتٍ كبيرة — جدولان في لوحتين أنيقتين.
5.12.17: ألوانٌ فاتحة هادئة للعين (لا أسود): شريط عنوانٍ بلونٍ خفيف
وشَرطة لونٍ صغيرة — ذهبيٌّ للفواقد وفيروزيٌّ هادئ للرصيد — وصفّ إجماليٍّ
فاتح. وجدول الفواقد عمودان فقط: اسم الفاقد وكمّه — فاقد المصنعين وفاقد
المركبين (من «إنتاج العمال») وفواقد الورشة المسجّلة في الدفتر، ثم الإجمالي.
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


TEAL = "#3F8F8A"      # فيروزيٌّ هادئ — لوحة الرصيد
TEAL_DARK = "#62B3AC"
BLUE = "#3B6EA5"      # أزرق هادئ — خانات «الرصيد الواقعي» التي تُكتب
BLUE_DARK = "#86AEDA"


def _is_dark(p):
    return QtGui.QColor(p["surface"]).lightness() < 128


class _Panel(QtWidgets.QFrame):
    """لوحة جدول بألوانٍ هادئة: شريط عنوانٍ بلونٍ خفيف يبدأ بشَرطة اللون،
    ووسمٌ صغير، ثم الجدول. `accent`: «gold» أو «teal»."""

    def __init__(self, title, table, accent="gold", parent=None):
        super().__init__(parent)
        self.setObjectName("mdPanel")
        self.table = table
        self.accent = accent
        self.c = {}
        head = QtWidgets.QFrame()
        head.setObjectName("mdHead")
        self.bar = QtWidgets.QFrame()
        self.bar.setObjectName("mdBar")
        self.bar.setFixedSize(6, 26)
        self.title = QtWidgets.QLabel(title)
        self.title.setObjectName("mdTitle")
        self.tag = QtWidgets.QLabel("")
        self.tag.setObjectName("mdTag")
        hl = QtWidgets.QHBoxLayout(head)
        hl.setContentsMargins(14, 10, 16, 10)
        hl.setSpacing(10)
        hl.addWidget(self.bar)
        hl.addWidget(self.title)
        hl.addStretch(1)
        hl.addWidget(self.tag)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 12)
        lay.setSpacing(0)
        lay.addWidget(head)
        lay.addWidget(table)
        self.restyle()

    def colors(self):
        """ألوان اللوحة من السمة ولونها — فاتحةٌ هادئة في السمة الفاتحة،
        وخافتةٌ مريحة في الداكنة."""
        _k, p = _look()
        dark = _is_dark(p)
        acc = (p["goldBright"] if self.accent == "gold" else
               (TEAL_DARK if dark else TEAL))
        srf, ink = p["surface"], p["ink"]
        return {
            "acc": acc, "surface": srf, "ink": ink,
            "band": _mix(srf, acc, 0.20 if dark else 0.15),
            "edge": _mix(srf, acc, 0.40),
            "title": _mix(acc, ink, 0.40),
            "hdr": _mix(srf, acc, 0.10 if dark else 0.07),
            "hdrLine": _mix(srf, acc, 0.50),
            "alt": _mix(srf, acc, 0.05 if dark else 0.035),
            "grid": _mix(srf, acc, 0.14),
            "sel": _mix(srf, acc, 0.28),
            "tot": _mix(srf, acc, 0.24 if dark else 0.18),
            "totFg": _mix(acc, ink, 0.55),
            "em": _mix(acc, ink, 0.30),
            "blue": BLUE_DARK if dark else BLUE,
            "green": p["green"], "red": p["red"], "muted": p["muted"],
        }

    def restyle(self):
        k, p = _look()
        c = self.c = self.colors()
        self.setStyleSheet(
            f"QFrame#mdPanel {{ background: {c['surface']};"
            f" border: 1px solid {c['edge']}; border-radius: 14px; }}"
            " QFrame#mdHead { background: qlineargradient(x1:0, y1:0,"
            f" x2:1, y2:0, stop:0 {c['surface']}, stop:1 {c['band']});"
            " border: none; border-top-left-radius: 13px;"
            " border-top-right-radius: 13px;"
            f" border-bottom: 1px solid {c['edge']}; }}"
            f" QFrame#mdBar {{ background: {c['acc']}; border: none;"
            " border-radius: 3px; }"
            f" QLabel#mdTitle {{ color: {c['title']}; background:"
            f" transparent; font-size: {15 * k:.1f}pt; font-weight: bold; }}"
            f" QLabel#mdTag {{ color: {c['muted']}; background:"
            f" {c['surface']}; border: 1px solid {c['edge']};"
            " border-radius: 11px;"
            f" padding: 3px 12px; font-size: {10.5 * k:.1f}pt; }}")
        t = self.table
        t.setFrameShape(QtWidgets.QFrame.NoFrame)
        t.setAlternatingRowColors(True)
        t.setShowGrid(True)
        t.setStyleSheet(
            f"QTableWidget {{ border: none; background: {c['surface']};"
            f" alternate-background-color: {c['alt']};"
            f" gridline-color: {c['grid']}; color: {c['ink']};"
            f" font-size: {12.5 * k:.1f}pt;"
            f" selection-background-color: {c['sel']};"
            f" selection-color: {c['ink']}; }}"
            " QTableWidget::item { padding: 6px 4px; }"
            f" QHeaderView::section {{ background: {c['hdr']};"
            f" color: {p['hdrFg']}; font-size: {11 * k:.1f}pt;"
            " font-weight: bold; padding: 10px 4px; border: none;"
            f" border-left: 1px solid {c['grid']};"
            f" border-bottom: 2px solid {c['hdrLine']}; }}")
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
        self.p_loss = _Panel("فواقد الورشة", self.t_loss, "gold")

        # ── ٢) رصيد الخزينة في الدفتر + ٣) الرصيد الواقعي للمطابقة ──
        self.t_bal = make_table()
        self.t_bal.cellChanged.connect(self._manual_edited)
        self.p_bal = _Panel("رصيد خزينة التصنيع — دفتر الأستاذ", self.t_bal,
                            "teal")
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
        # جدول الفواقد عمودان: لوحةٌ في نصف العرض من جهة البداية
        lrow = QtWidgets.QHBoxLayout()
        lrow.setSpacing(0)
        lrow.addWidget(self.p_loss, 1)
        lrow.addStretch(1)
        bl.addLayout(lrow)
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
        """عمودان: اسم الفاقد وكمّه — فاقد المصنعين وفاقد المركبين (من
        «إنتاج العمال»)، وفواقد الورشة المسجّلة في الدفتر، ثم الإجمالي."""
        rows18, total18 = ms.loss_rows(secs, self._sys)
        hdr = ["الفاقد", f"الكمية ({kv.unit()})"]
        rows = [[r["label"], _fmt(kv.g(r["v18"]))] for r in rows18]
        rows.append([ms.LOSS_TOTAL, _fmt(kv.g(total18))])
        self._grid(self.p_loss, hdr, rows, total_last=True,
                   weights=[60, 40])
        c = self.p_loss.c
        for i, r in enumerate(rows18):
            it = self.t_loss.item(i, 1)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            it.setForeground(QtGui.QBrush(QtGui.QColor(c["em"])))
            tip = ("من عملية «فواقد الورشة» في الدفتر — "
                   f"{r.get('count', 0)} سند" if r["key"] == "ledger" else
                   "خياس القسم من «إنتاج العمال»")
            self.t_loss.item(i, 0).setToolTip(tip)
            it.setToolTip(tip)
        self.p_loss.tag.setText(f"{tot['workers']} عامل")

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
            self._grid(self.p_bal, hdr, rows, wrap=True)
            pc = self.p_bal.c
            brush = lambda x: QtGui.QBrush(QtGui.QColor(x))  # noqa: E731
            real_bg = brush(_mix(pc["surface"], pc["blue"], 0.09))
            cl_bg = brush(_mix(pc["surface"], pc["acc"], 0.13))
            ok_bg = brush(_mix(pc["surface"], pc["green"], 0.10))
            bad_bg = brush(_mix(pc["surface"], pc["red"], 0.11))
            head = self.t_bal.item(1, 0)
            head.setBackground(real_bg)
            head.setForeground(brush(_mix(pc["blue"], pc["ink"], 0.25)))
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
                d.setForeground(brush(pc["red"] if bad else pc["green"]))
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
            f"QLabel {{ color: {c}; background: {_mix(p['surface'], c, 0.09)};"
            f" border: 1px solid {_mix(p['surface'], c, 0.45)};"
            " border-radius: 16px;"
            f" padding: 8px 26px; font-size: {13 * k:.1f}pt;"
            " font-weight: bold; }")

    def _grid(self, panel, hdr, rows, total_last=False, wrap=False,
              weights=None):
        from ui.widgets.table_fit import fit_columns
        t, c = panel.table, panel.c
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
                            c["tot"])))
                        it.setForeground(QtGui.QBrush(QtGui.QColor(
                            c["totFg"])))
                    t.setItem(i, j, it)
            hh = t.horizontalHeader()
            h = max(hh.sizeHint().height(), hh.height(), 44)
            t.setFixedHeight(h + sum(t.rowHeight(i) for i in range(len(rows)))
                             + 4)
            fit_columns(t, weights or [18] + [10] * (len(hdr) - 1),
                        min_px=60)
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
