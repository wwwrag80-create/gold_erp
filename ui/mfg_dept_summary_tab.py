# -*- coding: utf-8 -*-
"""تبويب «ملخص قسم التصنيع» في شاشة رواتب العمال والإدارة (5.12.15).

لوحتا الفواقد جنباً إلى جنب، ثم رصيد خزينة التصنيع في دفتر الأستاذ وتحته
«الرصيد الواقعي» يُكتب للمطابقة وفرقه — لشهر الشاشة أو لفترةٍ مخصّصة،
ويُطبع كما يُرى. الحساب في `models.mfg_dept_summary`.

5.12.16: بلا لوحاتٍ كبيرة. 5.12.17: ألوانٌ فاتحة هادئة للعين.
5.12.18:
  • لوحتان متجاورتان (فلا تنزل الصفحة): «خياس إنتاج العمال» للعرض فقط
    (فاقد المصنعين وفاقد المركبين كما في قسم الإنتاج)، و«فواقد الورشة —
    من الدفتر» لكل حسابٍ من حسابات الفاقد (شاشة تسوية فواقد الورشة).
  • عناوين الأعمدة بارتفاعٍ يُحسب من الخط نفسه — فلا تتداخل الكلمات.
  • خانات «الرصيد الواقعي» تُكتب فعلاً (نقرتان أو الكتابة مباشرة)، ويتحدّث
    رصيد النهاية والفرق مكانهما دون إعادة بناء الجدول.
"""
import math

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
    elif s.startswith("-"):
        neg, s = True, s[1:].strip()
    try:
        v = float(s or 0)
    except ValueError:
        v = 0.0
    return -v if neg else v


_LIGHT = {"surface": "#FFFFFF", "surface2": "#FAF8F3", "ink": "#0B0907",
          "gold": "#9A7B22", "goldBright": "#C9A227", "hdrFg": "#1E1A14",
          "line": "#E3DDD0", "green": "#0F5A24", "red": "#A33131",
          "muted": "#4A443A"}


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


# ألوان اللوحات الهادئة (فاتحة · داكنة): ذهبيٌّ لفواقد الدفتر، ورماديٌّ
# أزرق لخياس الإنتاج (للعرض)، وفيروزيٌّ للرصيد. والأزرق لخانات الكتابة.
ACCENTS = {"slate": ("#6B7FA0", "#9AAAC6"), "teal": ("#3F8F8A", "#62B3AC")}
BLUE, BLUE_DARK = "#3B6EA5", "#86AEDA"


def _is_dark(p):
    return QtGui.QColor(p["surface"]).lightness() < 128


class _Panel(QtWidgets.QFrame):
    """لوحة جدول بألوانٍ هادئة: شريط عنوانٍ بلونٍ خفيف يبدأ بشَرطة اللون،
    ووسمٌ صغير، ثم الجدول. `accent`: gold · slate · teal."""

    def __init__(self, title, table, accent="gold", parent=None):
        super().__init__(parent)
        self.setObjectName("mdPanel")
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Maximum)
        self.table = table
        self.accent = accent
        self.c = {}
        self.row_h = 40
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
        hl.setContentsMargins(14, 9, 16, 9)
        hl.setSpacing(10)
        hl.addWidget(self.bar)
        hl.addWidget(self.title)
        hl.addStretch(1)
        hl.addWidget(self.tag)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(1, 1, 1, 10)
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
               ACCENTS[self.accent][1 if dark else 0])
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
            "hdrFg": p["hdrFg"],
        }

    def fonts(self):
        """(خط الخلايا، خط العناوين) بالمقاس نفسه الذي في ورقة الأنماط —
        لحساب الارتفاعات من الخط الحقيقي."""
        k, _p = _look()
        f = QtGui.QFont(self.table.font())
        f.setPointSizeF(12.5 * k)
        h = QtGui.QFont(self.table.font())
        h.setPointSizeF(11 * k)
        h.setBold(True)
        return f, h

    def restyle(self):
        k, _p = _look()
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
            f" transparent; font-size: {14.5 * k:.1f}pt; font-weight: bold; }}"
            f" QLabel#mdTag {{ color: {c['muted']}; background:"
            f" {c['surface']}; border: 1px solid {c['edge']};"
            " border-radius: 11px;"
            f" padding: 3px 12px; font-size: {10.5 * k:.1f}pt; }}")
        t = self.table
        t.setFrameShape(QtWidgets.QFrame.NoFrame)
        t.setAlternatingRowColors(True)
        t.setShowGrid(True)
        t.setWordWrap(False)
        t.setTextElideMode(QtCore.Qt.ElideNone)
        t.setStyleSheet(
            f"QTableWidget {{ border: none; background: {c['surface']};"
            f" alternate-background-color: {c['alt']};"
            f" gridline-color: {c['grid']}; color: {c['ink']};"
            f" font-size: {12.5 * k:.1f}pt;"
            f" selection-background-color: {c['sel']};"
            f" selection-color: {c['ink']}; }}"
            " QTableWidget::item { padding: 2px 6px; }"
            f" QHeaderView::section {{ background: {c['hdr']};"
            f" color: {c['hdrFg']}; font-size: {11 * k:.1f}pt;"
            " font-weight: bold; padding: 4px 4px; border: none;"
            f" border-left: 1px solid {c['grid']};"
            f" border-bottom: 2px solid {c['hdrLine']}; }}"
            f" QLineEdit {{ background: {c['surface']}; color: {c['ink']};"
            f" border: 2px solid {c['blue']}; border-radius: 4px;"
            f" font-size: {12.5 * k:.1f}pt; padding: 0 4px; }}")
        # ارتفاع الصف من الخط نفسه: لا يُقصّ حرفٌ مهما كبر الخط أو المقياس
        cell, _h = self.fonts()
        self.row_h = max(int(36 * k),
                         int(QtGui.QFontMetrics(cell).lineSpacing() * 1.25) + 14)
        vh = t.verticalHeader()
        vh.setVisible(False)
        vh.setMinimumSectionSize(10)
        vh.setDefaultSectionSize(self.row_h)
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        t.horizontalHeader().setDefaultAlignment(QtCore.Qt.AlignCenter)
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setVerticalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)

    def header_height(self, labels):
        """ارتفاع رأس الأعمدة لعدد أسطر أطول عنوان — من خطّه الحقيقي."""
        _c, h = self.fonts()
        lines = max([str(x).count("\n") + 1 for x in labels] or [1])
        ls = QtGui.QFontMetrics(h).lineSpacing()
        return int(math.ceil(lines * ls * 1.18)) + 22


class MfgDeptSummaryTab(QtWidgets.QWidget):
    def __init__(self, user, period_fn, label_fn, parent=None):
        super().__init__(parent)
        self.user = user or {}
        self._period_fn, self._label_fn = period_fn, label_fn
        self._loading = False
        self._dirty = False
        self._range = None
        self._sys = {}
        self._sys_d = {}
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

        # ── ١) خياس إنتاج العمال (للعرض) · ٢) فواقد الورشة من الدفتر ──
        self.t_prod = make_table()
        self.p_prod = _Panel("خياس إنتاج العمال", self.t_prod, "slate")
        self.t_wl = make_table()
        self.p_wl = _Panel("فواقد الورشة — من الدفتر", self.t_wl, "gold")
        for t in (self.t_prod, self.t_wl):
            t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)

        # ── ٣) رصيد الخزينة في الدفتر + الرصيد الواقعي للمطابقة ──
        self.t_bal = make_table()
        # (5.12.18) `make_table` يمنع الكتابة — وخانات الرصيد الواقعي تُكتب:
        # نقرتان، أو نقرةٌ على خانةٍ محدّدة، أو الكتابة مباشرةً، أو F2
        self.t_bal.setEditTriggers(
            QtWidgets.QAbstractItemView.DoubleClicked
            | QtWidgets.QAbstractItemView.SelectedClicked
            | QtWidgets.QAbstractItemView.EditKeyPressed
            | QtWidgets.QAbstractItemView.AnyKeyPressed)
        self.t_bal.setSelectionBehavior(
            QtWidgets.QAbstractItemView.SelectItems)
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
        bl.setSpacing(12)
        lrow = QtWidgets.QHBoxLayout()
        lrow.setSpacing(14)
        lrow.addWidget(self.p_prod, 1, QtCore.Qt.AlignTop)
        lrow.addWidget(self.p_wl, 1, QtCore.Qt.AlignTop)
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
                wl_rows, wl_total = ms.ledger_losses(conn, d1, d2)
                sysv = ms.system(conn, d1, d2)
                man = ms.manual(conn, d1, d2)
        except Exception as e:
            err(self, e)
            return
        self._range, self._sys = (d1, d2), sysv
        self.span.setText(self.label())
        for p in (self.p_prod, self.p_wl, self.p_bal):
            p.restyle()
        self._fill_prod(secs, tot)
        self._fill_ledger(wl_rows, wl_total, sysv)
        self._fill_balance(sysv, man)
        self._dirty = False

    def _emphasize(self, panel, n):
        """الكميات عريضةٌ بلون اللوحة (عدا صفّ الإجمالي)."""
        for i in range(n):
            it = panel.table.item(i, 1)
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            it.setForeground(QtGui.QBrush(QtGui.QColor(panel.c["em"])))

    def _fill_prod(self, secs, tot):
        """خياس «إنتاج العمال» للعرض فقط — كما في قسم الإنتاج نفسه."""
        rows_, total = ms.prod_rows(secs)
        rows = [[r["label"], _fmt(r["value"])] for r in rows_]
        rows.append([ms.PROD_TOTAL, _fmt(total)])
        self._grid(self.p_prod, ["الفاقد", "الخياس"], rows,
                   total_last=True, weights=[58, 42])
        self._emphasize(self.p_prod, len(rows_))
        tip = "من «إنتاج العمال» — للعرض فقط، لا يُرحَّل إلى الدفتر"
        for i in range(len(rows)):
            for j in (0, 1):
                self.t_prod.item(i, j).setToolTip(tip)
        self.p_prod.tag.setText(f"للعرض فقط · {tot['workers']} عامل")

    def _fill_ledger(self, wl_rows, wl_total, sysv):
        """فواقد الورشة من الدفتر: لكل حساب فاقد، وإجماليها."""
        unit = kv.unit()
        rows = [[r["label"], _fmt(kv.g(r["v18"]))] for r in wl_rows]
        rows.append([ms.LEDGER_TOTAL, _fmt(kv.g(wl_total))])
        self._grid(self.p_wl, ["الحساب", f"الكمية ({unit})"], rows,
                   total_last=True, weights=[58, 42])
        self._emphasize(self.p_wl, len(wl_rows))
        for i, r in enumerate(wl_rows):
            tip = (f"{r['code']} · {r['count']} سند في الفترة"
                   if r["count"] else f"{r['code']} · لا حركة في الفترة")
            self.t_wl.item(i, 0).setToolTip(tip)
            self.t_wl.item(i, 1).setToolTip(tip)
        n = (sysv.get("counts") or {}).get("losses", 0)
        self.p_wl.tag.setText(f"{n} سند · {unit}")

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
        self._sys_d = sys_d = {k: kv.g(sysv.get(k, 0)) for k in BAL_KEYS}
        man = dict(man or {k: 0.0 for k in ms.COLS})
        man["closing"] = ms.closing_of(man)
        rows = [["النظام (دفتر الأستاذ)"] + [_fmt(sys_d[k]) for k in keys],
                [REAL] + [_fmt(man.get(k, 0)) for k in keys],
                ["الفرق"] + [""] * len(keys)]
        self._loading = True
        try:
            self._grid(self.p_bal, hdr, rows, wrap=True)
            pc = self.p_bal.c
            brush = lambda x: QtGui.QBrush(QtGui.QColor(x))  # noqa: E731
            real_bg = brush(_mix(pc["surface"], pc["blue"], 0.09))
            cl_bg = brush(_mix(pc["surface"], pc["acc"], 0.13))
            head = self.t_bal.item(1, 0)
            head.setBackground(real_bg)
            head.setForeground(brush(_mix(pc["blue"], pc["ink"], 0.25)))
            head.setToolTip("اكتب الرصيد الواقعي لكل عمود — يُقارَن بالنظام")
            for c, k in enumerate(keys, start=1):
                if k == "closing":
                    for r in (0, 1):
                        cell = self.t_bal.item(r, c)
                        cell.setBackground(cl_bg)
                        f = cell.font()
                        f.setBold(True)
                        cell.setFont(f)
                else:
                    it = self.t_bal.item(1, c)
                    it.setFlags(it.flags() | QtCore.Qt.ItemIsEditable)
                    it.setBackground(real_bg)
                    it.setToolTip("اكتب الرصيد الواقعي (نقرتان أو اكتب مباشرة)")
        finally:
            self._loading = False
        self.p_bal.tag.setText(f"الأرقام بـ {kv.unit()}")
        self._apply_manual(man)

    def _apply_manual(self, man):
        """يحدّث رصيد النهاية الواقعي والفروق وشارة الحكم مكانها — بلا
        إعادة بناء الجدول، فتبقى الكتابة سلسة من خانةٍ إلى خانة."""
        keys, _h = self._bal_cols()
        sys_d = self._sys_d
        man = dict(man)
        man["closing"] = ms.closing_of(man)
        pc = self.p_bal.c
        brush = lambda x: QtGui.QBrush(QtGui.QColor(x))  # noqa: E731
        ok_bg = brush(_mix(pc["surface"], pc["green"], 0.10))
        bad_bg = brush(_mix(pc["surface"], pc["red"], 0.11))
        self._loading = True
        try:
            for c, k in enumerate(keys, start=1):
                it = self.t_bal.item(1, c)
                txt = _fmt(man.get(k, 0))
                if it is not None and it.text() != txt:
                    it.setText(txt)
                d = self.t_bal.item(2, c)
                if d is None:
                    continue
                diff = man.get(k, 0) - sys_d.get(k, 0)
                bad = abs(diff) >= 0.005
                d.setText(_fmt(diff))
                d.setBackground(bad_bg if bad else ok_bg)
                d.setForeground(brush(pc["red"] if bad else pc["green"]))
                f = d.font()
                f.setBold(True)
                d.setFont(f)
        finally:
            self._loading = False
        diff = man["closing"] - sys_d.get("closing", 0)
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
        labels = [_two_lines(h) for h in hdr] if wrap else list(hdr)
        t.blockSignals(True)
        try:
            t.clear()
            t.setColumnCount(len(hdr))
            t.setRowCount(len(rows))
            t.setHorizontalHeaderLabels(labels)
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
                t.setRowHeight(i, panel.row_h)
            # (5.12.18) رأسٌ بارتفاعٍ يتسع لأسطره بخطّه الحقيقي — كان يُقصّ
            # السطر الثاني على بعض الشاشات فتتداخل الكلمات
            hh = t.horizontalHeader()
            h = panel.header_height(labels)
            hh.setMinimumHeight(h)
            hh.setFixedHeight(h)
            t.setFixedHeight(h + panel.row_h * len(rows) + 4)
            fit_columns(t, weights or [18] + [10] * (len(hdr) - 1),
                        min_px=60)
        finally:
            t.blockSignals(False)

    # ══ الرصيد الواقعي ══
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
        self._apply_manual(self._read_manual())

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
