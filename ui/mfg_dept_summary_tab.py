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
5.12.19:
  • لا لوحة لخياس الإنتاج هنا (يبقى في قسم «إنتاج العمال»).
  • حسابات فواقد الورشة موزّعةٌ على أعمدةٍ متجاورة (عمودان أو ثلاثة بحسب
    عددها) بدل قائمةٍ طويلة، وتحتها شريط الإجمالي.
"""
import math

from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import mfg_dept_summary as ms
from services import karat_view as kv
from services import numfmt as _nf
from services import year_db
from ui.widgets.common import date_edit, dstr, err, make_table
from ui.widgets.wrap_row import WrapRow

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


def _clear():
    from ui import theme
    return theme.clear() and not theme.is_dark()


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

# حسابات فواقد الورشة على أعمدةٍ متجاورة بدل قائمةٍ طويلة (5.12.19)
WL_MAX_COLS = ms.WL_MAX_COLS
wl_columns = ms.wl_columns


def _is_dark(p):
    return QtGui.QColor(p["surface"]).lightness() < 128


class _Panel(QtWidgets.QFrame):
    """لوحة جدول بألوانٍ هادئة: شريط عنوانٍ بلونٍ خفيف يبدأ بشَرطة اللون،
    ووسمٌ صغير، ثم الجدول. `accent`: gold · slate · teal."""

    def __init__(self, title, content, accent="gold", tables=None,
                 parent=None):
        super().__init__(parent)
        self.setObjectName("mdPanel")
        self.setSizePolicy(QtWidgets.QSizePolicy.Preferred,
                           QtWidgets.QSizePolicy.Maximum)
        # المحتوى جدولٌ واحد، أو عنصرٌ فيه عدة جداول (`tables`)
        self.tables = list(tables) if tables else [content]
        self.table = self.tables[0]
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
        lay.addWidget(content)
        self.restyle()

    def colors(self):
        """ألوان اللوحة من السمة ولونها — فاتحةٌ هادئة في السمة الفاتحة،
        وخافتةٌ مريحة في الداكنة."""
        _k, p = _look()
        if _clear():
            # «فنية» (5.12.148): اللوحات كلها بلونٍ واحد صافٍ وبلا إطار
            return {
                "acc": p["goldEdge2"], "surface": p["surface"],
                "ink": p["ink"], "band": p["surface"],
                "edge": "transparent", "title": p["hdrFg"],
                "hdr": p["hdrBg"], "hdrLine": p["hdrLine"],
                "alt": p["surface2"], "grid": p["surface"],
                "sel": p["goldSel"], "tot": p["totBg"], "totFg": p["totFg"],
                "em": p["goldDim"], "blue": p["goldDim"],
                "real": p["goldSoft2"],
                "green": p["green"], "red": p["redText"],
                "muted": p["muted"], "hdrFg": p["hdrFg"]}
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
        for t in self.tables:
            self._style_table(t, k, c)

    def _style_table(self, t, k, c):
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
        self._other = None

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
        bar = WrapRow()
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

        # ── ١) فواقد الورشة من الدفتر: حساباتها على أعمدةٍ متجاورة ──
        wl_body = QtWidgets.QWidget()
        wl_body.setObjectName("mdBody")
        wv = QtWidgets.QVBoxLayout(wl_body)
        wv.setContentsMargins(0, 0, 0, 0)
        wv.setSpacing(0)
        cols = QtWidgets.QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(0)
        self.wl_tables, self.wl_seps = [], []
        for i in range(WL_MAX_COLS):
            if i:
                sep = QtWidgets.QFrame()
                sep.setObjectName("mdSep")
                sep.setFixedWidth(1)
                self.wl_seps.append(sep)
                cols.addWidget(sep)
            t = make_table()
            t.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
            self.wl_tables.append(t)
            cols.addWidget(t, 1, QtCore.Qt.AlignTop)
        wv.addLayout(cols)
        # شريط الإجمالي تحت الأعمدة كلها
        self.wl_total = QtWidgets.QFrame()
        self.wl_total.setObjectName("mdTotal")
        th = QtWidgets.QHBoxLayout(self.wl_total)
        th.setContentsMargins(18, 8, 18, 8)
        self.wl_total_lbl = QtWidgets.QLabel(ms.LEDGER_TOTAL)
        self.wl_total_val = QtWidgets.QLabel("")
        th.addWidget(self.wl_total_lbl)
        th.addStretch(1)
        th.addWidget(self.wl_total_val)
        wv.addWidget(self.wl_total)
        self.p_wl = _Panel("فواقد الورشة — من الدفتر", wl_body, "gold",
                           tables=self.wl_tables)
        self.t_wl = self.wl_tables[0]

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
        bl.addWidget(self.p_wl)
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
            # 5.12.145: شهرٌ من سنةٍ لها قاعدتها يُقرأ منها — للاطلاع
            with year_db.reader(d2) as (conn, self._other):
                wl_rows, wl_total = ms.ledger_losses(conn, d1, d2)
                sysv = ms.system(conn, d1, d2)
                man = ms.manual(conn, d1, d2)
        except Exception as e:
            err(self, e)
            return
        self._range, self._sys = (d1, d2), sysv
        self.span.setText(self.label())
        for p in (self.p_wl, self.p_bal):
            p.restyle()
        self._fill_ledger(wl_rows, wl_total, sysv)
        self._fill_balance(sysv, man)
        self._dirty = False

    def _fill_ledger(self, wl_rows, wl_total, sysv):
        """فواقد الورشة من الدفتر: كل حساب فاقد بكميته، موزّعةً على أعمدةٍ
        متجاورة بالتساوي (بترتيب الدليل، من اليمين)، وتحتها الإجمالي."""
        unit = kv.unit()
        n = len(wl_rows)
        ncol = wl_columns(n)
        per = max(1, math.ceil(n / ncol)) if n else 1
        c = self.p_wl.c
        for i, t in enumerate(self.wl_tables):
            chunk = wl_rows[i * per:(i + 1) * per]
            t.setVisible(i < ncol)
            if i >= ncol:
                continue
            rows = [[r["label"], _fmt(kv.g(r["v18"]))] for r in chunk]
            rows += [["", ""]] * (per - len(rows))     # أعمدةٌ متساوية الطول
            self._grid(self.p_wl, ["الحساب", "الكمية"], rows,
                       weights=[60, 40], table=t)
            for j, r in enumerate(chunk):
                it = t.item(j, 1)
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setForeground(QtGui.QBrush(QtGui.QColor(
                    c["red"] if r["v18"] < -0.0049 else c["em"])))
                tip = (f"{r['code']} · {r['count']} سند في الفترة"
                       if r["count"] else f"{r['code']} · لا حركة في الفترة")
                t.item(j, 0).setToolTip(tip)
                it.setToolTip(tip)
            for j in range(len(chunk), per):
                for col in (0, 1):
                    t.item(j, col).setFlags(QtCore.Qt.NoItemFlags)
        for i, sep in enumerate(self.wl_seps):
            sep.setVisible(i + 1 < ncol)
            sep.setStyleSheet(f"QFrame#mdSep {{ background: {c['edge']};"
                              " border: none; }")
        k, _p = _look()
        self.wl_total.setStyleSheet(
            f"QFrame#mdTotal {{ background: {c['tot']}; border: none;"
            f" border-top: 1px solid {c['edge']}; }}"
            f" QLabel {{ color: {c['totFg']}; background: transparent;"
            f" font-size: {13 * k:.1f}pt; font-weight: bold; }}")
        self.wl_total_val.setText(f"{_fmt(kv.g(wl_total))}  {unit}")
        cnt = (sysv.get("counts") or {}).get("losses", 0)
        self.p_wl.tag.setText(f"{n} حساب · {cnt} سند · {unit}")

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
            real_bg = brush(pc.get("real") or
                            _mix(pc["surface"], pc["blue"], 0.09))
            cl_bg = brush(_mix(pc["surface"], pc["acc"],
                               0.05 if pc.get("real") else 0.13))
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
                    if not self._other:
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
              weights=None, table=None):
        from ui.widgets.table_fit import fit_columns
        t, c = (table or panel.table), panel.c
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


class MfgDeptSummaryScreen(QtWidgets.QWidget):
    """«ملخص قسم التصنيع» وحده (5.12.21) — يُفتح من سهم «الوارد من التصنيع»
    بلا أقسام شاشة الرواتب الأخرى: شهرٌ وسنةٌ خاصّان به، ثم الملخص نفسه
    (وفيه «تخصيص من · إلى» والطباعة كما في شاشة الرواتب)."""

    title = "ملخص قسم التصنيع"

    def __init__(self, user, parent=None):
        super().__init__(parent)
        from ui.mfg_costs_screen import MONTHS
        from ui.widgets.common import title_label
        self._months = MONTHS
        from services import work_year
        today = work_year.qref()        # الشهر الجاري في السنة المفتوحة
        self.month = kit.ComboBox()
        for i, m in enumerate(MONTHS, 1):
            self.month.addItem(m, i)
        self.month.setCurrentIndex(today.month() - 1)
        self.year = kit.SpinBox()
        self.year.setRange(2000, 2100)
        self.year.setValue(today.year())
        self.tab = MfgDeptSummaryTab(user, self.period, self.period_label)
        self.month.currentIndexChanged.connect(self._period_changed)
        self.year.valueChanged.connect(self._period_changed)

        head = WrapRow()
        head.setSpacing(6)
        head.addWidget(title_label(self.title))
        head.addStretch(1)
        head.addWidget(QtWidgets.QLabel("الشهر:"))
        head.addWidget(self.month)
        head.addWidget(self.year)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(6)
        lay.addLayout(head)
        lay.addWidget(self.tab, 1)

    def period(self):
        return f"{int(self.year.value()):04d}-" \
               f"{int(self.month.currentData()):02d}"

    def period_label(self):
        return f"{self._months[self.month.currentIndex()]} " \
               f"{int(self.year.value())}"

    def _period_changed(self, *_):
        self.tab.load()

    def refresh(self):
        self.tab.load()

    def print_current(self):
        self.tab.print()

    def on_close(self):
        """يُستدعى عند مغادرة الشاشة — يُحفظ «الرصيد الواقعي» المكتوب."""
        self.tab.autosave()

    def hideEvent(self, e):
        try:
            self.tab.autosave()
        except Exception:
            pass
        super().hideEvent(e)
