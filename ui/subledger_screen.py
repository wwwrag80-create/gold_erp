# -*- coding: utf-8 -*-
"""كشف الأرصدة المجمعة للجهات (Entities Balances Summary).

اختر الفئة — عملاء، موردون، شركاء، موظفون، جهات أخرى — ليعرض الجدول
كل جهات الفئة بأرصدتها النقدية والوزنية ومعلومات التواصل، مع زر
«كشف حساب» داخل كل صف ينقلك مباشرة إلى حركات تلك الجهة التفصيلية،
وزر لطباعة القائمة كاملة PDF لتقديمها للإدارة."""
from PyQt5 import QtWidgets

from ui import kit

from database.database import db
from services import karat_view as kv
from models import coa, entities
from PyQt5 import QtCore


from ui.widgets.common import (Card, ask, bulk_rows, cell, err, fill, info,
                               make_table, title_label)
from services import numfmt as _nf
from ui.widgets.common import guard_click
from ui.widgets.common import live_search

CATEGORIES = [("إجمالي العملاء", "customer"), ("إجمالي الموردين", "supplier"),
              ("الشركاء", "partner"), ("الموظفون", "employee"),
              ("العمال", "worker"),
              ("الجهات الأخرى (مدينون آخرون)", "other")]


class SubLedgerScreen(QtWidgets.QWidget):
    def __init__(self, user, on_drill_account=None):
        super().__init__()
        self.user = user
        self.on_drill_account = on_drill_account
        self._rows = []

        self.category = kit.ComboBox()
        self._fill_categories()
        self.category.currentIndexChanged.connect(self.refresh)
        self.search = kit.LineEdit()
        self.search.setPlaceholderText("بحث بالاسم داخل الفئة…")
        live_search(self.search, self.render)

        # 5.11.16: إخفاء الحسابات الصفرية — من الجدول والطباعة معاً، ويُحفظ
        # الاختيار لفتحٍ قادم
        self.hide_zero = kit.CheckBox("إخفاء الحسابات الصفرية")
        self.hide_zero.setToolTip("لا يظهر في الجدول ولا في الطباعة إلا ما"
                                  " عليه رصيد (نقدي أو وزني)")
        try:
            self.hide_zero.setChecked(QtCore.QSettings(
                "Jadeite", "SubLedger").value("hide_zero", False, type=bool))
        except Exception:
            pass
        self.hide_zero.toggled.connect(self._hide_zero_changed)

        # 5.11.18: الذهب وحده أو النقد وحده أو كلاهما — في الجدول والطباعة
        self.dims = kit.ComboBox()
        for lbl, key in (("الذهب والنقد", "both"), ("الذهب فقط", "gold"),
                         ("النقد فقط", "cash")):
            self.dims.addItem(lbl, key)
        try:
            i = self.dims.findData(QtCore.QSettings("Jadeite", "SubLedger")
                                   .value("dims", "both"))
            self.dims.setCurrentIndex(max(i, 0))
        except Exception:
            pass
        self.dims.currentIndexChanged.connect(self._dims_changed)

        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("حساب المراقبة التجميعي:"))
        head.addWidget(self.category)
        head.addWidget(self.search, 1)
        head.addWidget(QtWidgets.QLabel("العرض:"))
        head.addWidget(self.dims)
        head.addWidget(self.hide_zero)

        self.c_count = Card("عدد الجهات المسجلة", "في هذه الفئة")
        self.c_cash = Card("إجمالي الرصيد النقدي", "ريال — موجب مدين / سالب دائن")
        self.c_gold = Card("إجمالي الرصيد الوزني", f"جم {kv.label()}")
        cards = QtWidgets.QHBoxLayout()
        for c in (self.c_count, self.c_cash, self.c_gold):
            cards.addWidget(c)

        self.table = make_table()
        self.table.doubleClicked.connect(guard_click(self.open_ledger))
        btn = kit.PushButton("فتح دفتر الأستاذ للجهة المحددة")
        btn.setObjectName("ghost")
        btn.clicked.connect(self.open_ledger)
        btn_rename = kit.PushButton("✎ تعديل الاسم")

        btn_rename.setToolTip("يعدّل اسم الجهة وحسابها معاً")

        btn_rename.clicked.connect(self.rename_selected)
        # 5.11.18: كسور الأرصدة (0.01 · 0.03) — تُصفَّر تماماً بنقرة
        btn_frac = kit.PushButton("⚖ تصفير الكسور")
        btn_frac.setToolTip(
            "يصفّر الكسور الباقية (أقل من عُشر جرام وأقل من ريال) — للحساب"
            " المحدّد، أو لكل الظاهرة إن لم يُحدَّد شيء — بقيدٍ مقابل"
            " «فروقات التقريب»")
        btn_frac.clicked.connect(self.zero_fractions)
        btn_print = kit.PushButton("🖨 معاينة/طباعة قائمة الأرصدة (PDF)")
        btn_print.clicked.connect(self.print_report)
        btn_pdf = kit.PushButton("💾 حفظ القائمة PDF")
        btn_pdf.setObjectName("ghost")
        btn_pdf.clicked.connect(self.save_pdf)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label(
            "كشف الأرصدة المجمعة للجهات — أرصدة نقدية ووزنية"))
        lay.addLayout(head)
        lay.addLayout(cards)
        lay.addWidget(self.table, 1)
        brow = QtWidgets.QHBoxLayout()
        brow.addWidget(btn)
        brow.addStretch(1)
        brow.addWidget(btn_rename)
        brow.addWidget(btn_frac)
        brow.addWidget(btn_print)
        brow.addWidget(btn_pdf)
        lay.addLayout(brow)
        note = QtWidgets.QLabel(
            "الموجب = مدين (على الجهة لصالح المصنع) | السالب = دائن (للجهة "
            "على المصنع). أرصدة الشركاء تشمل الجاري ورأس المال معاً في "
            "الإجمالي، وتُفصَّل في الجدول.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

    def _fill_categories(self):
        """الفئات الثابتة + كل نوعٍ أنشأه المستخدم + كل مجموعةٍ في الدليل
        نُقلت إليها حسابات جهات (5.11.15) — مع إبقاء الفئة المختارة."""
        cur = self.category.currentData()
        cats = list(CATEGORIES)
        try:
            from models import entity_types as _et
            with db(readonly=True) as conn:
                for code, r in _et.all_types(conn).items():
                    if r.get("parent_code"):
                        cats.append((f"إجمالي {r.get('plural') or r.get('label')}",
                                     code))
                cats += entities.extra_ledger_groups(conn)
        except Exception:
            pass
        self.category.blockSignals(True)
        try:
            self.category.clear()
            for label, val in cats:
                self.category.addItem(label, val)
            i = self.category.findData(cur) if cur else 0
            self.category.setCurrentIndex(max(i, 0))
        finally:
            self.category.blockSignals(False)

    def showEvent(self, e):
        try:
            self._fill_categories()
        except Exception:
            pass
        super().showEvent(e)

    def open_ledger(self):
        r = self.table.currentRow()
        if r < 0 or not self.on_drill_account:
            return
        visible = self._visible_rows()
        if r < len(visible):
            self.on_drill_account(visible[r]["account_id"])

    def zero_fractions(self):
        """يصفّر كسور المحدَّد — أو كل الظاهر (5.11.18)."""
        try:
            from models import fractions
            rows = self._visible_rows()
            sel = sorted({i.row() for i in self.table.selectedIndexes()})
            pick = [rows[i] for i in sel if 0 <= i < len(rows)] or rows
            with db(readonly=True) as conn:
                todo = []
                for d in pick:
                    g, c = fractions.residual(conn, d["account_id"])
                    if g or c:
                        todo.append((d, g, c))
            if not todo:
                info(self, "لا كسور تُصفَّر — كل الأرصدة صفرٌ أو أكبر من حدّ"
                           " الكسور (عُشر جرام · ريال واحد).")
                return
            names = "\n".join(f"• {d['name']}: ذهب {_nf.f2(kv.g(g), sign=True)}"
                              f" · نقد {_nf.f2(c, sign=True)}"
                              for d, g, c in todo[:12])
            more = (f"\n… و{len(todo) - 12} غيرها" if len(todo) > 12 else "")
            if not ask(self, f"تصفير كسور {len(todo)} حساباً؟\n\n{names}{more}"
                             "\n\nلكلٍّ قيدٌ مقابل «فروقات التقريب» فيصير "
                             "رصيده صفراً تماماً."):
                return
            with db() as conn:
                done = fractions.zero_many(conn, [d["account_id"]
                                                  for d, _g, _c in todo],
                                           self.user["username"])
            info(self, f"صُفِّرت كسور {len(done)} حساباً.")
            self.refresh()
        except Exception as e:
            err(self, e)

    def _hide_zero_changed(self, on):
        try:
            QtCore.QSettings("Jadeite", "SubLedger").setValue(
                "hide_zero", bool(on))
        except Exception:
            pass
        self.render()

    def _dims_changed(self, *_):
        try:
            QtCore.QSettings("Jadeite", "SubLedger").setValue(
                "dims", self.dims.currentData() or "both")
        except Exception:
            pass
        self._show_cards()
        self.render()

    def _show(self):
        d = self.dims.currentData() or "both"
        return d in ("both", "gold"), d in ("both", "cash")

    def _show_cards(self):
        sg, sc = self._show()
        self.c_gold.setVisible(sg)
        self.c_cash.setVisible(sc)

    def _nonzero(self, d):
        sg, sc = self._show()
        keys = (("gold", "cap_gold") if sg else ()) + \
            (("cash", "cap_cash") if sc else ())
        return any(abs(float(d.get(k) or 0)) >= 0.005 for k in keys)

    def _visible_rows(self):
        rows = self._rows
        if self.hide_zero.isChecked():
            rows = [d for d in rows if self._nonzero(d)]
        q = self.search.text().strip()
        if not q:
            return rows
        nq = entities.normalize_name(q)
        return [d for d in rows
                if nq in entities.normalize_name(d["name"])]

    def render(self):
        cat = self.category.currentData()
        vis = self._visible_rows()
        sg, sc = self._show()
        if cat == "partner":
            cols = ([("جاري — نقد", lambda d: _nf.f2(d["cash"])),
                     ("رأس المال — نقد", lambda d: _nf.f2(d["cap_cash"]))]
                    if sc else []) + \
                   ([("جاري — ذهب", lambda d: _nf.f2(kv.g(d["gold"]))),
                     ("رأس المال — ذهب", lambda d: _nf.f2(kv.g(d["cap_gold"])))]
                    if sg else [])
            headers = ["الشريك", "الجوال"] + [c[0] for c in cols] + ["إجراءات"]
            data = [tuple([d["name"], d["phone"] or "—"]
                          + [f(d) for _h, f in cols]) for d in vis]
        else:
            def st(v):
                return "مدين" if v > 0 else ("دائن" if v < 0 else "متزن")
            headers = (["الاسم", "الجوال"]
                       + (["الرصيد النقدي", "الحالة النقدية"] if sc else [])
                       + ([f"رصيد الذهب ({kv.unit()})", "الحالة الوزنية"]
                          if sg else []) + ["إجراءات"])
            data = []
            for d in vis:
                data.append(tuple(
                    [d["name"], d["phone"] or "—"]
                    + ([f"{_nf.f2(d['cash'])}", st(d["cash"])] if sc else [])
                    + ([f"{_nf.f2(kv.g(d['gold']))}", st(d["gold"])]
                       if sg else [])))
        # `bulk_rows` ضرورةٌ لا تحسين: بدونه يُعيد لفُّ النص قياسَ الصف
        # مع كل خلية، فيتجمّد المصنعُ ذو المئات من الجهات عند كل فتح.
        with bulk_rows(self.table, len(data), headers):
            for i, row in enumerate(data):
                for c, v in enumerate(row):
                    it = QtWidgets.QTableWidgetItem(_nf.txt(v))
                    it.setTextAlignment(QtCore.Qt.AlignCenter)
                    self.table.setItem(i, c, it)
                self.table.setCellWidget(i, len(headers) - 1,
                                        self._ledger_btn(vis[i]))

    def _ledger_btn(self, d):
        """زر «كشف حساب» داخل كل صف — تعمّق فوري لحركات الجهة."""
        b = kit.CellButton("📄 كشف حساب")
        b.clicked.connect(
            lambda _, acc=d["account_id"]: self.on_drill_account(acc)
            if self.on_drill_account else None)
        return b

    def print_report(self):
        from services import print_manager
        try:
                        print_manager.preview_document(
                self, "balances", self.category.currentData(),
                rows=self._visible_rows(),
                show=self.dims.currentData() or "both")
        except Exception as e:
            err(self, e)

    def save_pdf(self):
        from services import print_manager
        try:
            path = print_manager.export_pdf_dialog(
                self, "balances", self.category.currentData(),
                suggested=f"أرصدة {self.category.currentText()}",
                rows=self._visible_rows(),
                show=self.dims.currentData() or "both")
            if path:
                info(self, f"تم حفظ التقرير:\n{path}")
        except Exception as e:
            err(self, e)

    def rename_selected(self):
        """يعدّل اسم الجهة المحددة — والاسم يتزامن مع حسابها."""
        try:
            i = self.table.currentRow()
            rows = self._visible_rows()
            if not (0 <= i < len(rows)):
                raise ValueError("اختر جهة من الجدول أولاً")
            r = rows[i]
            cur = r.get("name") if isinstance(r, dict) else r["name"]
            new, ok = QtWidgets.QInputDialog.getText(
                self, "تعديل الاسم",
                f"الاسم الحالي: {cur}\n\nالاسم الجديد:", text=str(cur))
            if not ok or not str(new).strip():
                return
            eid = r.get("id") if isinstance(r, dict) else r["id"]
            if eid is None:
                # حسابٌ فرعي في المجموعة ليس جهة: يُعدَّل اسمه في الدليل
                with db() as conn:
                    coa.rename_account(conn, r["account_id"], str(new).strip(),
                                       self.user["username"])
                info(self, f"عُدّل اسم الحساب إلى «{str(new).strip()}».")
                self.refresh()
                return
            with db() as conn:
                ent = conn.execute(
                    "SELECT account_id FROM entities WHERE id=?",
                    (eid,)).fetchone()
                if not ent:
                    raise ValueError("الجهة غير موجودة")
                acc = conn.execute(
                    "SELECT name FROM accounts WHERE id=?",
                    (ent["account_id"],)).fetchone()
                # نُبقي البادئة الوصفية («عميل: » مثلاً) كما هي
                old_full = acc["name"] if acc else ""
                pre = ""
                for p_ in ("عميل: ", "مورد: ", "موظف: ", "عامل: ",
                           "أخرى: ", "شريك: "):
                    if old_full.startswith(p_):
                        pre = p_
                        break
                coa.rename_account(conn, ent["account_id"],
                                   pre + str(new).strip(),
                                   self.user["username"])
            info(self, f"عُدّل الاسم إلى «{str(new).strip()}»\n"
                       f"وتزامن مع حسابه في دليل الحسابات.")
            self.refresh()
        except Exception as e:
            err(self, e)

    def refresh(self):
        try:
            cat = self.category.currentData()
            with db(readonly=True) as conn:
                summary, details = entities.subledger_summary(conn, cat)
            self._rows = details
            self.c_count.set_value(str(summary["count"]),
                                  f"فئة: {self.category.currentText()}")
            self.c_cash.set_value(f"{_nf.f2(summary['total_cash'])}",
                                 "إجمالي الفئة — ريال")
            self.c_gold.set_value(f"{_nf.f2(kv.g(summary['total_gold']))}",
                                 f"إجمالي الفئة — جم {kv.label()}")
            self._show_cards()
            self.render()
        except Exception as e:
            err(self, e)
