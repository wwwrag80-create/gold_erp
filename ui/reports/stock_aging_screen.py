# -*- coding: utf-8 -*-
"""أعمار الموديلات — ما رقد في المخزن، ومنذ متى.

**السؤال**: «في المخزن ٨٤٠ طقماً وزنها ١٢ كيلو» رقمٌ لا يُتَّخذ عليه
قرار. الذي يُتَّخذ عليه قرارٌ هو **كم منها راقدٌ فوق التسعين يوماً**:
ذهبٌ مجمَّدٌ لا يدور ولا يُباع.

┌ أربع لوحات: في المخزن · فوق ٩٠ يوماً · متوسط المكث · أقدم قطعة
└ **صفٌّ واحد لكل موديل** (5.12.88): صورته · عدده · أكثر عمرٍ وأقله ·
  وزنه، و«التفاصيل» تفتح أرقام تشغيله كلها بأعمارها. قسمان: ما في
  الخزنة، وما في الخارج عند العملاء.

قراءةٌ محضة: لا تكتب رقماً ولا تُنشئ قيداً.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import stock_aging as sa
from models.aging import BUCKET_LABELS
from services import karat_view as kv
from ui.widgets.common import (Card, big_label, date_edit, dstr, err, fill,
                               ledger_rows, make_table, run_bg,
                               style_total_row, tab_widget, title_label)
from ui.widgets.model_pic import ModelPic, fill_table_pics
from ui.widgets.table_fit import fit_columns
from ui.widgets.table_tools import TOTAL_ROLE, enhance as _enhance
from services import numfmt as _nf

MODEL_ROLE = QtCore.Qt.UserRole + 11       # موديل الصف — يبقى معه بعد الفرز
C_MODEL, C_MORE = 1, 6


def _days(n):
    return f"{int(n):,}"


class ModelAgesDialog(QtWidgets.QDialog):
    """تفاصيل موديلٍ واحد: كل أرقام تشغيله بأعمارها — الأقدم أولاً.

    `where` = "in" ما في الخزنة (وآخر دخوله)، أو "out" ما في الخارج (وعند
    من، ومن أي يوم). والنقر المزدوج يفتح الرقم في «حركة الطقم»."""

    def __init__(self, parent, m, where="in", on_wo=None):
        super().__init__(parent)
        self.m, self.where, self.on_wo = m, where, on_wo
        out = where == "out"
        self.setWindowTitle(f"أعمار الموديل {m['model']}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(900, 600)
        u = kv.unit()
        self.pic = ModelPic(size=(150, 112))
        name = str(m["model"])
        self.pic.show_model("" if name.startswith("—") else name)
        self.pic.clicked.connect(self._zoom)
        c_n = Card("العدد", "", summary=True)
        c_n.set_value(f"{m['count']:,}",
                      "عند العملاء" if out else "في الخزنة")
        c_old = Card("أكثر عمر", "")
        c_old.set_value(_days(m["oldest"]), "يوماً")
        c_new = Card("أقل عمر", "")
        c_new.set_value(_days(m["newest"]), "يوماً")
        c_w = Card("الوزن", "")
        c_w.set_value(_nf.f2(kv.g(m["weight"])), u)
        self.cards = (c_n, c_old, c_new, c_w)

        self.table = make_table()
        head = ["رقم التشغيل", "العمر (يوم)",
                "عند" if out else "كيف دخل",
                "آخر خروج" if out else "آخر دخول للخزنة",
                "الفئة", f"الوزن ({u})"]
        old_year = any(x.get("year") for x in m["rows"])
        if old_year:
            head.append("محفوظ من")
        rows = []
        for x in m["rows"]:
            row = [x["wo_no"], _days(x["days"]),
                   x["holder"] if out else x["how"],
                   x["out_date"] if out else x["in_date"],
                   BUCKET_LABELS[x["bucket"]], _nf.f2(kv.g(x["weight"]))]
            if old_year:
                row.append(f"سنة {x['year']}" if x.get("year") else "")
            rows.append(tuple(row))
        fill(self.table, head, rows)
        fit_columns(self.table, [15, 11, 22, 16, 15, 13]
                    + ([12] if old_year else []))
        _enhance(self.table, key=f"model_ages_{where}")
        self.table.cellDoubleClicked.connect(self._open_wo)

        top = QtWidgets.QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self.pic, 0)
        for c in self.cards:
            top.addWidget(c, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label(
            f"الموديل {name} — " + ("في الخارج" if out else "في الخزنة")))
        lay.addLayout(top)
        lay.addWidget(self.table, 1)
        tip = "انقر مرتين على رقم التشغيل لفتحه في «حركة الطقم»."
        if old_year and not out:
            tip += ("  «محفوظ من سنة…»: بقي في الخزنة من تلك السنة ولم"
                    " يُدخل رصيده الافتتاحي في هذه السنة بعد.")
        lb = QtWidgets.QLabel(tip)
        lb.setObjectName("cardSub")
        lb.setWordWrap(True)
        close = kit.PushButton("إغلاق")
        close.clicked.connect(self.accept)
        foot = QtWidgets.QHBoxLayout()
        foot.addWidget(lb, 1)
        foot.addWidget(close, 0)
        lay.addLayout(foot)

    def _zoom(self):
        try:
            from ui.widgets.common import show_model_image
            show_model_image(self, self.m["model"])
        except Exception:                            # noqa: BLE001
            pass

    def _open_wo(self, row, _col=0):
        it = self.table.item(row, 0)
        no = it.text().strip() if it is not None else ""
        if no and callable(self.on_wo):
            self.accept()
            self.on_wo(no)


class StockAgingScreen(QtWidgets.QWidget):
    def __init__(self, user, embedded=False):
        super().__init__()
        self.user = user
        self.res = None

        self.as_of = date_edit()
        # **اختيارٌ متعدّد لا واحد**: السؤال غالباً عن مجموعةِ موديلات
        # («أرِني القمر والياسمين») لا عن موديلٍ واحد ولا عن المخزن
        # كلّه. والقائمةُ المنسدلة تُجيب عن واحدٍ فقط، فصار الاختيار
        # نافذةً بمربّعات تأشير — كما في تقرير أعمار الديون تماماً،
        # فلا يتعلّم المستخدم طريقتين.
        self.models_sel = []                    # فارغة = كل الموديلات
        self.all_models = []
        self.btn_models = kit.PushButton("الموديلات: الكل ▾")
        self.btn_models.setObjectName("ghost")
        self.btn_models.setMinimumWidth(200)
        self.btn_models.clicked.connect(self.pick_models)
        self.btn_models_clear = kit.PushButton("↺")
        self.btn_models_clear.setObjectName("ghost")
        self.btn_models_clear.setMaximumWidth(36)
        self.btn_models_clear.setToolTip("إلغاء التحديد — يعود الكل")
        self.btn_models_clear.clicked.connect(self.clear_models)

        btn = kit.PushButton("📦 إعداد التقرير")
        btn.clicked.connect(self.load)
        btn_print = kit.PushButton("👁 معاينة وطباعة")
        btn_print.clicked.connect(self.print_report)
        btn_copy = kit.PushButton("📋 نسخ الخلاصة")
        btn_copy.setObjectName("ghost")
        btn_copy.clicked.connect(self.copy_summary)

        head = QtWidgets.QHBoxLayout()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("حتى تاريخ:"))
        head.addWidget(self.as_of, 0)
        head.addWidget(QtWidgets.QLabel("الموديل:"))
        head.addWidget(self.btn_models, 0)
        head.addWidget(self.btn_models_clear, 0)
        head.addWidget(btn, 0)
        head.addWidget(btn_print, 0)
        head.addWidget(btn_copy, 0)
        head.addStretch(1)

        self.c_stock = Card("في المخزن", "قطعٌ مفردة", summary=True)
        self.c_old = Card("فوق ٩٠ يوماً", "مالٌ راكد", summary=True)
        self.c_avg = Card("متوسط المكث", "مرجَّحاً بالوزن")
        self.c_oldest = Card("أقدم قطعة", "رقم تشغيلها وعمرها")
        tiles = QtWidgets.QHBoxLayout()
        for c in (self.c_stock, self.c_old, self.c_avg, self.c_oldest):
            tiles.addWidget(c)

        self.verdict = big_label("اختر التاريخ ثم «إعداد التقرير».")
        # الخلاصة عدة جملٍ قد تطول — تُلفّ ولا تُقصّ
        self.verdict.setWordWrap(True)

        self.t_items = make_table()
        _enhance(self.t_items, key="stock_aging_models")

        self.t_out = make_table()
        _enhance(self.t_out, key="stock_aging_models_out")
        for t, where in ((self.t_items, "in"), (self.t_out, "out")):
            t.cellClicked.connect(
                lambda row, c, tb=t, wh=where:
                self.open_details(tb, wh, row) if c == C_MORE else None)
            t.cellDoubleClicked.connect(
                lambda row, c, tb=t, wh=where:
                self.open_details(tb, wh, row) if c not in (0, C_MORE)
                else None)

        self.tabs = tab_widget()
        self.tabs.addTab(self.t_items, "في الخزنة")
        # 5.3.1: قسمٌ ثانٍ — ما في الخارج عند العملاء، وكم له خارج الخزنة
        self.tabs.addTab(self.t_out, "في الخارج")

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        if not embedded:
            lay.addWidget(
                title_label("أعمار الموديلات — ما رقد في المخزن"))
        intro = QtWidgets.QLabel(
            "كل موديلٍ في صفٍّ واحد: صورته وعدده وأكثر عمرٍ فيه وأقله. "
            "ومن «التفاصيل» أرقام تشغيله كلها بأعمارها — ما في الخزنة في "
            "قسم، وما في الخارج عند العملاء في قسم.")
        intro.setObjectName("cardSub")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        lay.addLayout(head)
        lay.addLayout(tiles)
        lay.addWidget(self.verdict)
        lay.addWidget(self.tabs, 1)
        note = QtWidgets.QLabel(
            "العمر من آخر حركةٍ للطقم وحدها: ما في الخزنة من آخر دخول "
            "(التوريد أو آخر مرتجع)، وما في الخارج من آخر خروج — وكلما دخل "
            "أو خرج بدأ عمره من جديد. والرصيد الافتتاحي للسنة الجديدة ليس "
            "حركة: يبقى عمر الطقم من آخر دخولٍ فعليّ له. والرقمان "
            "التجميعيان 00010 و0010 رصيدُ وزنٍ لا قطع فلا عمر لهما.")
        self.note = note
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

        QtCore.QTimer.singleShot(0, self._load_models)

    # ─────────────────────────────── بيانات
    def _load_models(self):
        """موديلات الخزنة والخارج — ومعها «بلا موديل» إن وُجدت.

        القطعةُ بلا موديلٍ جزءٌ من المخزون، فلو غابت عن قائمة الاختيار
        تعذّر على المستخدم أن يرى ما لم يُصنَّف — وهو أوّل ما يُراجع.
        """
        try:
            with db(readonly=True) as conn:
                rows = sa.model_list(conn)
        except Exception as e:
            err(self, e)
            return
        self.all_models = rows
        self._update_models_label()

    def pick_models(self):
        """نافذةُ تأشيرٍ بالموديلات — بحثٌ وتحديدُ الظاهر وإلغاء."""
        if not self.all_models:
            self._load_models()
        if not self.all_models:
            err(self, "لا موديلات في المخزون")
            return
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("اختيار الموديلات")
        dlg.setMinimumSize(420, 480)
        search = kit.LineEdit()
        search.setPlaceholderText("اكتب أول حروف الموديل للتصفية…")
        lst = QtWidgets.QListWidget()
        chosen = set(self.models_sel)
        for name, n in self.all_models:
            it = QtWidgets.QListWidgetItem(f"{name}   ({n:,} قطعة)")
            it.setData(QtCore.Qt.UserRole, name)
            it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
            it.setCheckState(QtCore.Qt.Checked if name in chosen
                             else QtCore.Qt.Unchecked)
            lst.addItem(it)

        def _filter(txt):
            q = (txt or "").strip()
            for i in range(lst.count()):
                it = lst.item(i)
                it.setHidden(bool(q) and q not in it.text())
        search.textChanged.connect(_filter)

        def _set_all(state):
            for i in range(lst.count()):
                if not lst.item(i).isHidden():
                    lst.item(i).setCheckState(state)

        btn_all = kit.PushButton("تحديد الظاهر")
        btn_all.setObjectName("ghost")
        btn_all.clicked.connect(lambda: _set_all(QtCore.Qt.Checked))
        btn_none = kit.PushButton("إلغاء التحديد")
        btn_none.setObjectName("ghost")
        btn_none.clicked.connect(lambda: _set_all(QtCore.Qt.Unchecked))
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok
            | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(dlg.accept)
        box.rejected.connect(dlg.reject)

        row = QtWidgets.QHBoxLayout()
        row.addWidget(btn_all)
        row.addWidget(btn_none)
        row.addStretch(1)
        lay = QtWidgets.QVBoxLayout(dlg)
        lay.addWidget(search)
        lay.addWidget(lst, 1)
        lay.addLayout(row)
        lay.addWidget(box)
        if dlg.exec_() != QtWidgets.QDialog.Accepted:
            return
        self.models_sel = [lst.item(i).data(QtCore.Qt.UserRole)
                           for i in range(lst.count())
                           if lst.item(i).checkState() == QtCore.Qt.Checked]
        self._update_models_label()
        if self.res:
            self.load()

    def clear_models(self):
        self.models_sel = []
        self._update_models_label()
        if self.res:
            self.load()

    def _models_label(self):
        n = len(self.models_sel)
        if not n:
            return "الكل"
        if n == 1:
            return self.models_sel[0]
        return f"{n} موديلات"

    def _update_models_label(self):
        self.btn_models.setText(f"الموديلات: {self._models_label()} ▾")

    def load(self):
        d = dstr(self.as_of)
        mdl = list(self.models_sel) or None

        def _read():
            with db(readonly=True) as conn:
                return sa.report(conn, d, mdl)

        ok, res, ex = run_bg(_read, parent=self,
                             text="جارٍ حساب أعمار الموديلات…",
                             stage="أعمار الموديلات", timeout=90.0)
        if ex:
            err(self, ex)
            return
        if not ok:
            self.verdict.setText("تأخّر الحساب — أعد المحاولة.")
            return
        self.res = res
        self._render()

    # ─────────────────────────────── عرض
    def _render(self):
        r = self.res
        u = kv.unit()

        def w(v):
            return _nf.f2(kv.g(v))

        def m(v):
            return _nf.f2(v)

        t = r["total"]
        self.c_stock.set_value(f"{t['count']:,}",
                               f"قطعة · {w(t['weight'])} {u}")
        self.c_old.set_value(w(r["old_weight"]),
                             f"{u} · {r['old_pct']:,.1f}% من المخزون")
        self.c_avg.set_value(f"{r['avg_days']:,.1f}",
                             "يوماً — مرجّحاً بالوزن")
        o = r["oldest"]
        self.c_oldest.set_value(o["wo_no"] if o else "—",
                                (f"منذ {o['days']:,} يوماً · {o['in_date']}"
                                 if o else "لا قطعَ مفردة"))
        self.verdict.setText("   ·   ".join(sa.verdict(r, w, m)))

        # ── صفٌّ لكل موديل (5.12.88) ──
        # «ما يكرّر الموديل: جنبه العدد، وجنبه أكثر عمر وأقل عمر، وتفاصيل»
        ot = r.get("outside_total") or {"count": 0, "weight": 0}
        extra = [(b["wo_no"], b["model"], w(b["weight"]))
                 for b in r.get("bulk_rows") or []]
        self._fill(self.t_items, r["in_models"], t, extra)
        self._fill(self.t_out, r["out_models"], ot, [])
        self.tabs.setTabText(0, f"في الخزنة ({len(r['in_models']):,} موديل"
                                f" · {t['count']:,} طقم)")
        self.tabs.setTabText(1, f"في الخارج ({len(r['out_models']):,} موديل"
                                f" · {ot['count']:,} طقم)")

    def _fill(self, table, models, total, bulk):
        """يملأ جدول قسمٍ: موديلاته، ثم الأرصدة بالوزن، ثم الإجمالي."""
        u = kv.unit()

        def w(v):
            return _nf.f2(kv.g(v))

        rows = [("", m["model"], f"{m['count']:,}", _days(m["oldest"]),
                 _days(m["newest"]), w(m["weight"]), "📋 التفاصيل")
                for m in models]
        marks = []
        for no, name, wt in bulk:
            marks.append(len(rows))
            rows.append(("", name if not name.startswith("—") else no,
                         "بالوزن", "—", "—", wt,
                         f"رصيد {no}" if not name.startswith("—") else "—"))
        n_total = None
        if models:
            n_total = len(rows)
            rows.append(("", "الإجمالي", f"{total['count']:,}",
                         _days(max(m["oldest"] for m in models)),
                         _days(min(m["newest"] for m in models)),
                         w(total["weight"]), ""))
        fill(table, ["الصورة", "الموديل", "العدد", "أكثر عمر (يوم)",
                     "أقل عمر (يوم)", f"الوزن ({u})", "التفاصيل"], rows)
        fit_columns(table, [9, 24, 10, 14, 14, 14, 15])
        ledger_rows(table, wrap_cols=(1,))
        fill_table_pics(table, 0, [m["model"] for m in models]
                        + [""] * (len(rows) - len(models)))
        link = QtGui.QColor("#8B6A14")
        for i, m in enumerate(models):
            it = table.item(i, C_MODEL)
            it.setData(MODEL_ROLE, m["model"])
            f = it.font()
            f.setBold(True)
            it.setFont(f)
            more = table.item(i, C_MORE)
            f = more.font()
            f.setBold(True)
            f.setUnderline(True)
            more.setFont(f)
            more.setForeground(link)
            more.setToolTip("كل أرقام تشغيل الموديل بأعمارها")
        self._mark(table, marks)
        if n_total is not None:
            style_total_row(table, n_total)
        # الأرصدة بالوزن والإجمالي ثابتةٌ في الأسفل مهما فُرز الجدول
        for i in range(len(models), len(rows)):
            table.item(i, 0).setData(TOTAL_ROLE, True)

    def open_details(self, table, where, row):
        """يفتح أرقام تشغيل موديل الصف بأعمارها."""
        it = table.item(row, C_MODEL)
        name = it.data(MODEL_ROLE) if it is not None else None
        if not name or not self.res:
            return None
        m = next((x for x in self.res["in_models" if where == "in"
                                      else "out_models"]
                  if x["model"] == name), None)
        if m is None:
            return None
        dlg = ModelAgesDialog(self, m, where, on_wo=self._open_wo_movement)
        self._last_details = dlg
        dlg.exec_()
        return dlg

    def _open_wo_movement(self, wo):
        fn = getattr(self.window(), "_open_named", None)
        if callable(fn):
            fn("حركة الطقم", "open_for_wo", wo)

    def _mark(self, table, rows):
        from ui import theme
        pal = theme.palette(theme.current_theme())
        bg = QtGui.QColor(pal.get("totBg", "#1C1A17"))
        ink = QtGui.QColor(pal.get("totFg", "#FFFFFF"))
        for i in rows:
            for c in range(table.columnCount()):
                it = table.item(i, c)
                if it is None:
                    continue
                f = it.font()
                f.setBold(True)
                it.setFont(f)
                it.setBackground(bg)
                it.setForeground(ink)

    # ─────────────────────────────── مخرجات
    def print_report(self):
        if not self.res:
            err(self, "أعدّ التقرير أولاً")
            return
        from services import print_manager
        try:
            print_manager.preview_document(
                self, "stock_aging", 0, as_of=self.res["as_of"],
                model=self.res.get("filter_models") or None, detail=True)
        except Exception as e:
            err(self, e)

    def copy_summary(self):
        if not self.res:
            return
        r = self.res
        u = kv.unit()

        def w(v):
            return _nf.f2(kv.g(v))

        def m(v):
            return _nf.f2(v)

        out = [f"أعمار الموديلات — حتى {r['as_of']}"]
        if r.get("filter_models"):
            out.append("الموديلات: " + "، ".join(r["filter_models"]))
        out += ["", *sa.verdict(r, w, m), ""]
        for b in r["buckets"]:
            out.append(f"  {b['label']:<14} {b['count']:>6,} قطعة   "
                       f"{w(b['weight']):>12} {u}")
        if r["bulk"]["count"]:
            out.append(f"  {'تجميعي (بلا عمر)':<14} "
                       f"{r['bulk']['count']:>6,} قطعة   "
                       f"{w(r['bulk']['weight']):>12} {u}")
        out += ["", f"  الإجمالي: {r['total']['count']:,} قطعة · "
                    f"{w(r['total']['weight'])} {u}"]
        # 5.12.88: صفٌّ لكل موديل كما في الشاشة
        for title, ms in (("في الخزنة", r["in_models"]),
                          ("في الخارج", r["out_models"])):
            if ms:
                out += ["", f"{title}:"]
                out += [f"  {m['model']}: {m['count']:,} طقم · أكثر عمر "
                        f"{m['oldest']:,} يوماً · أقل عمر {m['newest']:,}"
                        for m in ms]
        QtWidgets.QApplication.clipboard().setText("\n".join(out))
        self.verdict.setText("نُسخت الخلاصة — الصقها في أي رسالة.")

    def refresh(self):
        if self.res:
            self.load()
