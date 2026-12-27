# -*- coding: utf-8 -*-
"""أعمار الديون — توزيع أرصدة الجهات على فئات عمرية (30/60/90 يوماً).

الرصيد رقمٌ واحد لا يقول شيئاً عن خطورته: مئة ألف عمرها أسبوع غير
مئة ألف عمرها سنة. هذه الشاشة تُظهر أيّ الديون تأخّرت وكم، وتُبرز
أقدمها أولاً.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import aging
from services import karat_view as kv
from ui.widgets.common import (Card, big_label, date_edit, dstr, err,
                               load_pref, make_table, save_pref, title_label)
from ui.widgets.table_fit import fit_columns
from ui.widgets.table_tools import enhance as _enhance
from services import numfmt as _nf
from ui.widgets.wrap_row import WrapRow



class AgingScreen(QtWidgets.QWidget):
    def __init__(self, user, embedded=False):
        super().__init__()
        self.user = user
        self.rows = []
        self.owed = False            # الفئة ممن نشتري منهم: ما علينا لهم

        # 5.12.113: كل الجهات، أو نشاطٌ بعينه (مبيعات · مشتريات · مشتريات
        # نقدية · سندات — يُعرف من حركة الجهة)، أو نوعٌ بعينه
        self.kind = kit.ComboBox()
        self.kind.setMinimumWidth(170)
        self.kind.setMaximumWidth(230)
        self.kind.setToolTip(
            "كل الجهات معاً، أو جهاتُ نشاطٍ واحد — يعرفه النظام من حركتها: "
            "مبيعات · مشتريات · مشتريات نقدية · سندات — أو نوعٌ من الجهات")
        self._fill_kinds(load_pref("aging.category", aging.ALL))
        self.kind.currentIndexChanged.connect(self._kind_changed)
        self.as_of = date_edit()
        self.dim = kit.ComboBox()
        self.dim.setMaximumWidth(150)
        # النقد أولاً: أربعة عشر عموداً في شاشة واحدة لا تُقرأ، وسؤال
        # «كم تأخّر علينا؟» نقديٌّ في الغالب. والبعدان متاحان لمن أراد.
        self.dim.addItem("النقد فقط", "cash")
        self.dim.addItem("الذهب فقط", "gold")
        self.dim.addItem("نقد وذهب معاً", "both")
        self.dim.currentIndexChanged.connect(self.render)

        # ── ترشيح بالأسماء ──
        # التقرير كاملاً مفيد للنظرة العامة، لكن المتابعة اليومية تكون
        # مع جهةٍ بعينها أو مجموعة. النافذة أنسب من قائمة منسدلة لأن
        # الجهات قد تبلغ المئات، وفيها بحثٌ بالاسم.
        self.selected = []                  # فارغة = كل الجهات
        self.btn_names = kit.PushButton("الجهات: كل الجهات ▾")
        self.btn_names.setMinimumWidth(220)
        self.btn_names.setToolTip(
            "اختر جهةً أو أكثر ليقتصر الجدول عليها — والفراغ يعني الكل")
        self.btn_names.clicked.connect(self.pick_names)
        btn_clear = kit.PushButton("مسح التحديد")
        btn_clear.setObjectName("ghost")
        btn_clear.setToolTip("يعيد عرض كل الجهات")
        btn_clear.clicked.connect(self.clear_names)
        btn = kit.PushButton("عرض")
        btn.clicked.connect(self.refresh)
        btn_print = kit.PushButton("👁 معاينة وطباعة")
        btn_print.clicked.connect(self.print_report)

        head = WrapRow()
        head.setSpacing(6)
        head.addWidget(QtWidgets.QLabel("الفئة:"))
        head.addWidget(self.kind, 0)
        head.addWidget(QtWidgets.QLabel("حتى تاريخ:"))
        head.addWidget(self.as_of, 0)
        head.addWidget(QtWidgets.QLabel("البعد:"))
        head.addWidget(self.dim, 0)
        head.addWidget(self.btn_names, 0)
        head.addWidget(btn_clear, 0)
        head.addWidget(btn, 0)
        head.addStretch(1)
        head.addWidget(btn_print, 0)

        self.c_count = Card("عدد الجهات المدينة", "لها رصيد قائم")
        self.c_cur = Card("جارٍ (أقل من 30)", "أجور — ريال")
        self.c_late = Card("متأخر (أقل من 90)", "أجور — ريال")
        self.c_bad = Card("متعثّر (أكثر من 90)", "أجور — ريال")
        cards = QtWidgets.QHBoxLayout()
        cards.setSpacing(4)
        for c in (self.c_count, self.c_cur, self.c_late, self.c_bad):
            cards.addWidget(c)

        self.table = make_table()
        _enhance(self.table, key="aging")
        self.note = big_label()
        self.lbl_sel = QtWidgets.QLabel("المعروض: كل الجهات")
        self.lbl_sel.setObjectName("cardSub")
        self.lbl_sel.setProperty("live", True)

        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(4)
        # داخل «التحليل والدراسات» للشاشة عنوانٌ واحد فوق الأقسام،
        # فلا يُكرَّر هنا ويُؤكل من ارتفاع الجدول.
        if not embedded:
            lay.addWidget(title_label(
                "أعمار الديون — توزيع الأرصدة على فئات عمرية بطريقة "
                "«الأقدم فالأقدم»"))
        lay.addLayout(head)
        lay.addWidget(self.lbl_sel)
        lay.addWidget(self.table, 1)
        lay.addLayout(cards)
        lay.addWidget(self.note)
        hint = QtWidgets.QLabel(
            "كل مدين يفتح دفعة بتاريخها، وكل دائن يُسدّد أقدم الدفعات "
            "المفتوحة أولاً — وهو المتّبع محاسبياً ما لم يخصّص العميل "
            "دفعته. الرصيد الدائن (له علينا) لا عمر له فيُعرض مستقلاً.")
        hint.setObjectName("cardSub")
        hint.setWordWrap(True)
        lay.addWidget(hint)

    # ══════════════════════════════════════════════════════════════

    # ── الفئة ──

    def _fill_kinds(self, keep=None):
        """الفئات كما هي الآن — فالجهة التي أُنشئت للتوّ تظهر وحدها."""
        keep = keep or self.kind.currentData() or aging.ALL
        try:
            with db(readonly=True) as conn:
                groups = aging.categories(conn)
        except Exception:                            # noqa: BLE001
            groups = [("", [(aging.ALL, "كل الفئات والجهات")])]
        if groups == getattr(self, "_groups", None):
            return
        self._groups = groups
        self.kind.blockSignals(True)
        self.kind.clear()
        for title, items in groups:
            if title:
                self.kind.addItem(f"— {title} —")
                self.kind.model().item(self.kind.count() - 1).setEnabled(False)
            for key, label in items:
                self.kind.addItem(label, key)
        self.kind.setMaxVisibleItems(18)
        self.kind.setCurrentIndex(max(self.kind.findData(keep), 0))
        self.kind.blockSignals(False)

    def _kind_changed(self, *_):
        save_pref("aging.category", self.kind.currentData() or aging.ALL,
                  self.user.get("username"))
        self.selected = []           # أسماء الفئة السابقة ليست فيها
        self.refresh()

    # ── اختيار الجهات ──

    def pick_names(self):
        """نافذة اختيار الجهات: بحث بالاسم وتأشير متعدّد."""
        try:
            # الجهات ذات الرصيد في الفئة المعروضة — وهي وحدها في التقرير
            rows = sorted(({"id": r["entity_id"], "name": r["name"]}
                           for r in self.rows), key=lambda e: e["name"])
            with_bal = {e["id"] for e in rows}

            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("اختيار الجهات")
            dlg.setMinimumSize(420, 480)
            search = kit.LineEdit()
            search.setPlaceholderText("اكتب أول حروف الاسم للتصفية…")
            lst = QtWidgets.QListWidget()
            chosen = set(self.selected)
            for e in rows:
                it = QtWidgets.QListWidgetItem(
                    e["name"] + ("" if e["id"] in with_bal
                                 else "   (بلا رصيد)"))
                it.setData(QtCore.Qt.UserRole, e["id"])
                it.setFlags(it.flags() | QtCore.Qt.ItemIsUserCheckable)
                it.setCheckState(QtCore.Qt.Checked if e["id"] in chosen
                                 else QtCore.Qt.Unchecked)
                lst.addItem(it)

            def _filter(txt):
                n = (txt or "").strip()
                for i in range(lst.count()):
                    it = lst.item(i)
                    it.setHidden(bool(n) and n not in it.text())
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
            self.selected = [lst.item(i).data(QtCore.Qt.UserRole)
                             for i in range(lst.count())
                             if lst.item(i).checkState() == QtCore.Qt.Checked]
            self._update_names_label()
            self.render()
        except Exception as e:
            err(self, e)

    def _selected_label(self):
        if not self.selected:
            return "كل الجهات"
        if len(self.selected) == 1:
            one = [r for r in self.rows
                   if r["entity_id"] == self.selected[0]]
            return one[0]["name"] if one else "جهة واحدة"
        return f"{len(self.selected)} جهات"

    def _update_names_label(self):
        txt = self._selected_label()
        self.btn_names.setText(f"الجهات: {txt} ▾")
        self.lbl_sel.setText(f"المعروض: {txt}")

    def clear_names(self):
        self.selected = []
        self._update_names_label()
        self.render()

    def refresh(self):
        try:
            self._fill_kinds()
            cat = self.kind.currentData() or aging.ALL
            with db(readonly=True) as conn:
                self.rows = aging.listing(conn, cat, dstr(self.as_of))
                self.owed = aging.owed_to_them(conn, cat)
            self._update_names_label()
            self.render()
        except Exception as e:
            err(self, e)

    def _visible_rows(self):
        """الصفوف بعد الترشيح بالأسماء — الفراغ يعني الكل."""
        chosen = set(self.selected)
        if not chosen:
            return self.rows
        return [r for r in self.rows if r["entity_id"] in chosen]

    # عناوين مختصرة على الشاشة: الفئة رقمان لا جملة، فالعمود يضيق
    # والعنوان يُقرأ كاملاً بدل أن يُقصّ.
    # مصدرٌ واحد للتسمية مع الورقة (`models.aging.BUCKET_LABELS`):
    # ما يراه المحاسب على الشاشة هو نفسه ما يُسلَّم للعميل مطبوعاً.
    SHORT = aging.BUCKET_LABELS

    def _headers(self, dim):
        # الذهب أولاً ثم الأجور: المصنع يزن قبل أن يحاسب، وكشف
        # العميل يُقرأ بالوزن أولاً — فالترتيب يتبع القراءة.
        cols = ["الجهة", "النشاط", "الجوال", "أحدث\nدين", "أقدم\nدين"]
        both = dim == "both"
        if dim in ("both", "gold"):
            cols += [(f"ذهب\n{b}" if both else b) for b in self.SHORT]
            cols += ["إجمالي\nالذهب"]
        if dim in ("both", "cash"):
            cols += [(f"أجور\n{b}" if both else b) for b in self.SHORT]
            cols += ["إجمالي\nالأجور"]
        cols += ["لنا عليهم" if self.owed else "له علينا"]
        return cols

    def _row_cells(self, r, dim):
        # أحدث دين وأقدمه **للبُعد المعروض**: «النقد فقط» يُجاب بدين
        # النقد، لا بتاريخ دينٍ ذهبي
        nd, od = aging.ages(r, dim)
        out = [r["name"], r.get("activity_label") or "—", r["phone"] or "—",
               "—" if nd is None else str(nd),
               "—" if not od else str(od)]
        if dim in ("both", "gold"):
            out += [_nf.f2(kv.g(x)) if x else ""
                    for x in r["gold_buckets"]]
            out += [f"{_nf.f2(kv.g(r['gold']))}" if r["gold"] else ""]
        if dim in ("both", "cash"):
            out += [_nf.f2(x) if x else "" for x in r["cash_buckets"]]
            out += [f"{_nf.f2(r['cash'])}" if r["cash"] else ""]
        cr = []
        if r["cash_credit"]:
            cr.append(f"نقد {_nf.f2(abs(r['cash_credit']))}")
        if r["gold_credit"]:
            cr.append(f"ذهب {_nf.f2(kv.g(abs(r['gold_credit'])))}")
        out.append(" · ".join(cr) or "—")
        return out

    def render(self):
        dim = self.dim.currentData() or "both"
        headers = self._headers(dim)
        rows = self._visible_rows()
        t = aging.totals(rows)

        self.table.setUpdatesEnabled(False)
        self.table.setSortingEnabled(False)
        try:
            self.table.setColumnCount(len(headers))
            self.table.setHorizontalHeaderLabels(headers)
            _tips = {"أحدث\nدين": "أقدم دينٍ في فئة «أقل من 30» — منذ كم "
                                   "يوماً بدأ الدين الجاري",
                     "أقدم\nدين": "أقدم دينٍ قائم — بالأيام"}
            for _c, _h in enumerate(headers):
                _it = self.table.horizontalHeaderItem(_c)
                if _it is not None and _h in _tips:
                    _it.setToolTip(_tips[_h])
            self.table.setRowCount(len(rows) + (1 if rows else 0))
            for i, r in enumerate(rows):
                for c, v in enumerate(self._row_cells(r, dim)):
                    it = QtWidgets.QTableWidgetItem(_nf.txt(v))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    # المتعثّر يُلوَّن: العين تلتقطه قبل أن تقرأ الأرقام
                    if r["days"] >= 91:
                        it.setForeground(QtGui.QColor("#9A1414"))
                    elif r["days"] >= 61:
                        it.setForeground(QtGui.QColor("#5E4A0C"))
                    self.table.setItem(i, c, it)
            if rows:
                # الترتيب نفسه الذي في `_headers` و`_row_cells`:
                # الذهب أولاً ثم الأجور — وإلا وقع الإجمالي تحت عمودٍ
                # ليس له، وهو خطأٌ لا يُرى لأن الأرقام تبدو معقولة.
                tot = ["الإجمالي", "—", "—", "—", "—"]
                if dim in ("both", "gold"):
                    tot += [_nf.f2(kv.g(x)) for x in t["gold_buckets"]]
                    tot += [f"{_nf.f2(kv.g(t['gold']))}"]
                if dim in ("both", "cash"):
                    tot += [_nf.f2(x) for x in t["cash_buckets"]]
                    tot += [f"{_nf.f2(t['cash'])}"]
                tot.append(f"نقد {_nf.f2(abs(t['cash_credit']))}"
                           if t["cash_credit"] else "—")
                last = len(rows)
                for c, v in enumerate(tot):
                    it = QtWidgets.QTableWidgetItem(_nf.txt(v))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    f = it.font()
                    f.setBold(True)
                    it.setFont(f)
                    try:
                        __import__("ui.widgets.common", fromlist=["x"]).style_total_item(it)
                    except Exception:
                        pass
                    self.table.setItem(last, c, it)
        finally:
            self.table.setUpdatesEnabled(True)
        # الاسم يأخذ الحصة الأكبر، والأرقام تتساوى
        w = [20, 9, 9, 7, 7] + [8] * (len(headers) - 6) + [10]
        fit_columns(self.table, w)

        self.c_count.set_value(f"{t['count']:,}")
        self.c_cur.set_value(f"{_nf.f2(t['cash_buckets'][0])}",
                             f"{t['cash_pct'][0]:.1f}% من الإجمالي")
        late = t["cash_buckets"][1] + t["cash_buckets"][2]
        self.c_late.set_value(
            _nf.f2(late),
            f"{(t['cash_pct'][1] + t['cash_pct'][2]):.1f}% من الإجمالي")
        self.c_bad.set_value(f"{_nf.f2(t['cash_buckets'][3])}",
                             f"{t['cash_pct'][3]:.1f}% من الإجمالي")
        # في فئات الشراء الأعمار لما علينا لهم — وتقولها الشاشة
        self.c_count.title_lbl.setText(
            "عدد الجهات الدائنة" if self.owed else "عدد الجهات"
            if self.kind.currentData() == aging.ALL else "عدد الجهات المدينة")
        worst = rows[0] if rows else None
        self.note.setText(
            ("الأعمار لما علينا لهم — " if self.owed and worst else "")
            + (f"أقدم دين: {worst['name']} منذ {worst['days']} يوماً "
             f"({worst['oldest']})" if worst else
             "لا توجد أرصدة قائمة في هذه الفئة."))

    def print_report(self):
        from services import print_manager
        try:
            print_manager.preview_document(
                self, "aging", 0,
                entity_type=self.kind.currentData() or aging.ALL,
                as_of=dstr(self.as_of), dim=self.dim.currentData(),
                only=list(self.selected))
        except Exception as e:
            err(self, e)
