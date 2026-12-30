# -*- coding: utf-8 -*-
"""تبويب «إنتاج العمال» في شاشة رواتب العمال والإدارة (5.12.12).

قسمان: المصنعين · المركبين — جدولٌ يُدخل يدوياً، والأعمدة المحسوبة
(ذهب باقي · مسموح · ذهب صافي · المرجع 750 · الإنتاج · الخياس) تتحدّث مع
كل رقم، وصفّ «الإجمالي العام» في آخره. نسبتا المسموح والعيار الافتراضي
فوق الجدول، والحفظ تلقائي كبقية تبويبات الشاشة. الحساب كلّه في
`models.worker_production.compute`.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import worker_production as wp
from services import numfmt as _nf
from services import year_db
from ui.widgets.common import ask, err
from ui.widgets.wrap_row import WrapRow

# (المفتاح، العنوان، محسوب؟)
COLS = [
    ("name", "الاسم", False),
    ("issued", "الصرف", False),
    ("received", "القبض", False),
    ("laser", "الليز", False),
    ("polish", "البوليش", False),
    ("work1", "شغل", False),
    ("work2", "شغل", False),
    ("remaining", "ذهب باقي", True),
    ("allow1", "مسموح", True),
    ("allow2", "مسموح", True),
    ("net", "ذهب صافي", True),
    ("wire", "السلك الراجع", False),
    ("karat", "عيار الفحص", False),
    ("ref750", "المرجع 750", True),
    ("production", "الإنتاج", True),
    ("loss", "الخياس", True),
]
KEYS = [c[0] for c in COLS]
COL = {k: i for i, k in enumerate(KEYS)}
WEIGHTS = [14, 6, 6, 5, 6, 6, 6, 7, 6, 6, 7, 7, 6, 7, 6, 6]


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


def _fmt(v):
    f = float(v or 0)
    return f"({_nf.f2(abs(f))})" if f < -0.0049 else _nf.f2(f)


def _fmt_k(v):
    f = float(v or 0)
    return f"{f:g}" if f else ""


class _NameDelegate(QtWidgets.QStyledItemDelegate):
    """خانة الاسم: إكمالٌ تلقائي من أسماء العمال والموظفين."""

    def __init__(self, names, parent=None):
        super().__init__(parent)
        self.names = names

    def createEditor(self, parent, option, index):
        ed = QtWidgets.QLineEdit(parent)
        c = QtWidgets.QCompleter(self.names, ed)
        c.setCaseSensitivity(QtCore.Qt.CaseInsensitive)
        c.setFilterMode(QtCore.Qt.MatchContains)
        ed.setCompleter(c)
        return ed


class WorkerProductionTab(QtWidgets.QWidget):
    def __init__(self, user, period_fn, label_fn, parent=None):
        super().__init__(parent)
        self.user = user or {}
        self._period_fn, self._label_fn = period_fn, label_fn
        self.section = "maker"
        self._loading = False
        self._dirty = False
        self._loaded = None                 # (الشهر، القسم) المعروضان
        self._painted = None                # ألوان آخر عرض (5.12.148)

        # ── القسمان ──
        self.seg = QtWidgets.QButtonGroup(self)
        seg_row = QtWidgets.QHBoxLayout()
        seg_row.setSpacing(4)
        self.seg_btns = {}
        for key, label in wp.SECTIONS.items():
            b = kit.PushButton(label)
            b.setCheckable(True)
            b.setMinimumWidth(110)
            self.seg.addButton(b)
            self.seg_btns[key] = b
            b.clicked.connect(lambda _c=False, k=key: self.switch(k))
            seg_row.addWidget(b)
        self.seg_btns["maker"].setChecked(True)

        # ── النسبتان والعيار ──
        self.rate1 = self._spin(0, 100, 8.0, " %")
        self.rate2 = self._spin(0, 100, 4.0, " %")
        self.karat = self._spin(0, 1000, 750.0, "")
        self.karat.setDecimals(1)
        for s in (self.rate1, self.rate2):
            s.valueChanged.connect(self._rates_changed)
        self._karat_prev = 750.0
        self.karat.valueChanged.connect(self._karat_changed)

        btn_add = kit.PushButton("➕ سطر")
        btn_add.clicked.connect(self.add_row)
        btn_del = kit.PushButton("➖ حذف السطر")
        btn_del.setObjectName("ghost")
        btn_del.clicked.connect(self.drop_row)
        btn_up = kit.PushButton("▲")
        btn_up.setObjectName("ghost")
        btn_up.setMaximumWidth(44)
        btn_up.clicked.connect(lambda: self.move(-1))
        btn_dn = kit.PushButton("▼")
        btn_dn.setObjectName("ghost")
        btn_dn.setMaximumWidth(44)
        btn_dn.clicked.connect(lambda: self.move(1))
        self.state = QtWidgets.QLabel("")
        self.state.setObjectName("cardSub")

        bar = WrapRow()
        bar.setSpacing(6)
        bar.addLayout(seg_row)
        bar.addSpacing(14)
        bar.addWidget(QtWidgets.QLabel("المسموح الأول:"))
        bar.addWidget(self.rate1)
        bar.addWidget(QtWidgets.QLabel("الثاني:"))
        bar.addWidget(self.rate2)
        # عيار المرجع: به يُحسب «المرجع» واسم عموده يتبعه (5.12.13)
        bar.addWidget(QtWidgets.QLabel("عيار المرجع:"))
        bar.addWidget(self.karat)
        bar.addStretch(1)
        bar.addWidget(self.state)
        bar.addWidget(btn_add)
        bar.addWidget(btn_del)
        bar.addWidget(btn_up)
        bar.addWidget(btn_dn)

        from ui.mfg_costs_screen import VerticalEnterTable
        self.table = VerticalEnterTable()
        self._setup_table()
        self.table.cellChanged.connect(self._edited)
        self._triggers = self.table.editTriggers()
        self._write_btns = (btn_add, btn_del, btn_up, btn_dn)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 4, 0, 0)
        lay.setSpacing(4)
        # خياس القسم تحت الجدول: ذهب باقي − المرجع − الخياس الموجب
        self.sec_loss = QtWidgets.QLabel("")
        self.sec_loss.setAlignment(QtCore.Qt.AlignCenter)
        self._dress_loss()

        lay.addLayout(bar)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.sec_loss)
        self.load()

    def _dress_loss(self):
        """لوحة خياس القسم بألوان المظهر الحالي (تُعاد مع كل قراءة)."""
        try:
            from ui import theme
            _k = float(theme.current_scale() or 1.0)
            _gold = theme.palette(theme.current_theme()).get("gold", "#9A7B22")
            if theme.clear():            # «فنية»: لوحةٌ عاجية بلا إطار
                _gold = "transparent; background: " + theme.CLEAR["sumBg"]
        except Exception:
            _k, _gold = 1.0, "#9A7B22"
        css = (f"QLabel {{ font-size: {14 * _k:.1f}pt; font-weight: bold;"
               f" padding: 8px; border: 1.5px solid {_gold};"
               " border-radius: 8px; }")
        if self.sec_loss.styleSheet() != css:
            self.sec_loss.setStyleSheet(css)

    # ══ أدوات ══
    @staticmethod
    def _spin(lo, hi, val, suffix):
        s = kit.DoubleSpinBox() if hasattr(kit, "DoubleSpinBox") else \
            QtWidgets.QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(2)
        s.setValue(val)
        if suffix:
            s.setSuffix(suffix)
        s.setMaximumWidth(110)
        return s

    def _setup_table(self):
        from ui.widgets.table_fit import fit_columns
        t = self.table
        t.setColumnCount(len(COLS))
        t.setAlternatingRowColors(True)
        t.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectItems)
        vh = t.verticalHeader()
        vh.setVisible(False)
        vh.setDefaultSectionSize(32)
        vh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
        hh = t.horizontalHeader()
        hh.setMinimumSectionSize(40)
        hh.setStretchLastSection(False)
        hh.setDefaultAlignment(QtCore.Qt.AlignCenter)
        t.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
        t.setWordWrap(True)
        t.setTextElideMode(QtCore.Qt.ElideNone)
        # ستة عشر عموداً: خطٌّ أصغر قليلاً وعناوين أصغر — فيأخذ الاسم
        # مكانه على شاشةٍ صغيرة ولا تُقصّ الأرقام
        try:
            from ui import theme
            k = float(theme.current_scale() or 1.0)
        except Exception:
            k = 1.0
        t.setStyleSheet(
            f"QTableWidget {{ font-size: {11.5 * k:.1f}pt; }}"
            " QTableWidget::item { padding: 4px 2px; }"
            f" QHeaderView::section {{ font-size: {10.5 * k:.1f}pt;"
            " padding: 6px 2px; }")
        self._names = self._known_names()
        t.setItemDelegateForColumn(0, _NameDelegate(self._names, t))
        self._headers()
        fit_columns(t, WEIGHTS, min_px=40)

    # عناوين على سطرين — فتتسع الأعمدة الستة عشر بلا تمرير أفقي
    TWO = {"remaining": "ذهب\nباقي", "net": "ذهب\nصافي",
           "wire": "السلك\nالراجع", "karat": "عيار\nالفحص",
           "ref750": "المرجع"}

    def _headers(self):
        r1, r2 = self.rate1.value(), self.rate2.value()
        labels = []
        for k, title, _c in COLS:
            if k in ("work1", "allow1"):
                title = f"{title}\n{r1:g}%"
            elif k in ("work2", "allow2"):
                title = f"{title}\n{r2:g}%"
            elif k == "ref750":
                title = f"المرجع\n{self._ref_k():g}"
            else:
                title = self.TWO.get(k, title)
            labels.append(title)
        self.table.setHorizontalHeaderLabels(labels)

    def _ref_k(self):
        """عيار المرجع (فوق الجدول) — بالألف."""
        return wp.fineness(self.karat.value()) or wp.REF

    @staticmethod
    def _known_names():
        try:
            with db(readonly=True) as conn:
                return [r["name"] for r in conn.execute(
                    "SELECT name FROM entities WHERE is_deleted=0 AND"
                    " entity_type IN ('worker','employee') ORDER BY name")]
        except Exception:
            return []

    def _palette(self):
        try:
            from ui import theme
            return theme.palette(theme.current_theme())
        except Exception:
            return {}

    # ══ التحميل والحفظ ══
    def period(self):
        return self._period_fn()

    def load(self):
        per, sec = self.period(), self.section
        try:
            from models.mfg_costs import month_end
            with year_db.reader(month_end(per)) as (conn, other):
                st = wp.settings(conn, per, sec)
                data, carried = wp.rows(conn, per, sec)
        except Exception as e:
            err(self, e)
            return
        # 5.12.145: شهرٌ من سنةٍ لها قاعدتها — للاطلاع، فلا يُحفظ في غيرها
        for w in (self.rate1, self.rate2, self.karat, *self._write_btns):
            w.setEnabled(not other)
        self.table.setEditTriggers(
            QtWidgets.QAbstractItemView.NoEditTriggers if other
            else self._triggers)
        self._loading = True
        try:
            for s, v in ((self.rate1, st["rate1"]), (self.rate2, st["rate2"]),
                         (self.karat, st["karat"])):
                s.blockSignals(True)
                s.setValue(v)
                s.blockSignals(False)
            self._karat_prev = float(st["karat"])
            self._headers()
            self._fill(data)
        finally:
            self._loading = False
        self._loaded = (per, sec)
        self._dirty = False
        self.state.setText(f"من سنة {other} — للاطلاع" if other else
                           "أسماء الشهر السابق" if carried else "")

    def _fill(self, data):
        t = self.table
        self._painted = self._colors()
        t.blockSignals(True)
        try:
            t.setRowCount(len(data) + 1)
            for i, r in enumerate(data):
                self._put_row(i, r)
            self._put_total()
        finally:
            t.blockSignals(False)

    def _colors(self):
        pal = self._palette()
        return tuple(pal.get(k) for k in (
            "goldSoft2", "totBg", "totFg", "red", "green", "ink"))

    def recolor(self):
        """تبدّل المظهر والجدول معروض: الخلايا تأخذ ألوانه، والأرقام كما
        هي (5.12.148) — كان صفّ الإجمالي يبقى بلونه القديم حتى يتبدّل الشهر."""
        self._dress_loss()
        if self._loaded is not None and self._colors() != self._painted:
            self._fill(self.read())

    def _item(self, r, c, text, editable):
        t = self.table
        it = t.item(r, c)
        if it is None:
            it = QtWidgets.QTableWidgetItem()
            t.setItem(r, c, it)
        it.setText(text)
        it.setTextAlignment(QtCore.Qt.AlignCenter)
        # الخلية تُعاد لأصلها: صفُّ الإجمالي السابق صار سطر عامل
        it.setData(QtCore.Qt.BackgroundRole, None)
        it.setData(QtCore.Qt.ForegroundRole, None)
        f = it.font()
        f.setBold(False)
        it.setFont(f)
        fl = QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
        if editable:
            fl |= QtCore.Qt.ItemIsEditable
        it.setFlags(fl)
        return it

    def _put_row(self, i, r):
        pal = self._palette()
        calc_bg = QtGui.QColor(pal.get("goldSoft2", "#F7EFD9"))
        vals = dict(r)
        vals.update(wp.compute(vals, self.rate1.value(), self.rate2.value(),
                               self.karat.value()))
        for c, (k, _t, calc) in enumerate(COLS):
            if k == "name":
                txt = str(vals.get("name") or "")
            elif k == "karat":
                txt = _fmt_k(vals.get("karat"))
            else:
                txt = _fmt(vals.get(k))
            it = self._item(i, c, txt, not calc)
            if calc:
                it.setBackground(QtGui.QBrush(calc_bg))
            if k == "loss":
                v = float(vals.get("loss") or 0)
                it.setForeground(QtGui.QBrush(QtGui.QColor(
                    # الخياس = المرجع − ذهب صافي: السالب نقصٌ (أحمر)
                    pal.get("red", "#A33131") if v < -0.0049 else
                    pal.get("green", "#0F5A24") if v > 0.0049 else
                    pal.get("ink", "#0B0907"))))
            if k == "name":
                f = it.font()
                f.setBold(True)
                it.setFont(f)

    def _put_total(self):
        t = self.table
        n = t.rowCount() - 1
        data = self.read()
        tot = wp.totals(data)
        pal = self._palette()
        bg = QtGui.QColor(pal.get("totBg", "#1C1A17"))
        fg = QtGui.QColor(pal.get("totFg", "#FFFFFF"))
        for c, (k, _t, _calc) in enumerate(COLS):
            txt = ("الإجمالي العام" if k == "name" else "—" if k == "karat"
                   else _fmt(tot.get(k)))
            it = self._item(n, c, txt, False)
            it.setBackground(QtGui.QBrush(bg))
            it.setForeground(QtGui.QBrush(fg))
            f = it.font()
            f.setBold(True)
            it.setFont(f)
        self._show_section_loss(tot)

    def _show_section_loss(self, tot):
        """خياس القسم = ذهب باقي − المرجع − الخياس الموجب (5.12.13)."""
        lbl = getattr(self, "sec_loss", None)
        if lbl is None:
            return
        sec = wp.SECTIONS.get(self.section, "")
        lbl.setText(
            f"خياس {sec}:  {_fmt(tot['section_loss'])}      "
            f"(ذهب باقي {_fmt(tot['remaining'])}  −  المرجع "
            f"{self._ref_k():g} {_fmt(tot['ref750'])}  −  الخياس الموجب "
            f"{_fmt(tot['loss_pos'])})")

    def read(self):
        """أسطر الجدول (بلا صفّ الإجمالي) كما هي الآن — مع المحسوب."""
        t = self.table
        out = []
        for i in range(max(0, t.rowCount() - 1)):
            r = {}
            for k in ["name"] + list(wp.INPUTS):
                it = t.item(i, COL[k])
                txt = it.text() if it is not None else ""
                r[k] = (" ".join(txt.split()) if k == "name"
                        else _parse(txt))
            r.update(wp.compute(r, self.rate1.value(), self.rate2.value(),
                                self.karat.value()))
            out.append(r)
        return out

    def autosave(self):
        if not self._dirty or self._loaded is None:
            return True
        per, sec = self._loaded
        try:
            with db() as conn:
                wp.save(conn, per, sec, self.read(), self.rate1.value(),
                        self.rate2.value(), self.karat.value(),
                        self.user.get("username"))
            self._dirty = False
            self.state.setText("✔ حُفظ تلقائياً")
            return True
        except Exception as e:
            err(self, e)
            return False

    def _mark(self):
        if not self._loading:
            self._dirty = True
            self.state.setText("")

    # ══ التحرير ══
    def _edited(self, r, c):
        if self._loading or r >= self.table.rowCount() - 1:
            return
        self._dirty = True
        self.state.setText("")
        row = self.read()[r]
        self.table.blockSignals(True)
        try:
            self._put_row(r, row)
            self._put_total()
        finally:
            self.table.blockSignals(False)

    def _rates_changed(self, *_):
        if self._loading:
            return
        self._headers()
        data = self.read()
        self._fill(data)
        self._mark()

    def _karat_changed(self, v):
        """عيار الفحص فوق الجدول: يتبعه كل سطرٍ ما زال على العيار السابق
        (أو بلا عيار) — وما عُدّل في سطره وحده يبقى كما هو."""
        old, self._karat_prev = self._karat_prev, float(v)
        if self._loading:
            return
        self._headers()             # «المرجع 750» يتبع العيار
        data = self.read()
        for r in data:
            k = float(r.get("karat") or 0)
            if not k or abs(k - old) < 1e-9:
                r["karat"] = float(v)
        self._fill(data)
        self._mark()

    def switch(self, section):
        if section == self.section:
            self.seg_btns[section].setChecked(True)
            return
        self.autosave()
        self.section = section
        self.seg_btns[section].setChecked(True)
        self.load()

    def period_changed(self):
        self.autosave()
        self.load()

    def add_row(self):
        data = self.read()
        new = {"name": ""}
        new.update({k: 0.0 for k in wp.INPUTS})
        new["karat"] = self.karat.value()
        data.append(new)
        self._fill(data)
        self._mark()
        r = len(data) - 1
        self.table.setCurrentCell(r, 0)
        self.table.editItem(self.table.item(r, 0))

    def drop_row(self):
        r = self.table.currentRow()
        data = self.read()
        if not 0 <= r < len(data):
            err(self, "حدّد سطر العامل أولاً")
            return
        has = any(float(data[r].get(k) or 0) for k in wp.INPUTS
                  if k != "karat")
        if has and not ask(self, f"حذف سطر «{data[r]['name'] or '—'}»"
                                 " بأرقامه؟"):
            return
        del data[r]
        self._fill(data)
        self._mark()

    def move(self, delta):
        r = self.table.currentRow()
        data = self.read()
        j = r + delta
        if not (0 <= r < len(data) and 0 <= j < len(data)):
            return
        data[r], data[j] = data[j], data[r]
        c = max(0, self.table.currentColumn())
        self._fill(data)
        self._mark()
        self.table.setCurrentCell(j, c)

    # ══ الطباعة ══
    def print(self):
        try:
            from services import print_manager
            print_manager.preview_document(
                self, "worker_production", 0, period=self.period(),
                period_label=self._label_fn(), section=self.section,
                rows=self.read(), rate1=self.rate1.value(),
                rate2=self.rate2.value(), ref_karat=self.karat.value())
        except Exception as e:
            err(self, e)
