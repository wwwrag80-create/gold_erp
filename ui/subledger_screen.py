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


from ui.widgets.common import (Card, bulk_rows, cell, err, fill, info,
                               load_pref, make_table, save_pref, title_label)
from services import numfmt as _nf
from ui.widgets.common import guard_click
from ui.widgets.common import live_search
from ui.widgets import art_frame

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
        self.hide_zero.setChecked(self._remembered("hide_zero", "0") == "1")
        self.hide_zero.toggled.connect(self._hide_zero_changed)

        # 5.11.18: الذهب وحده أو النقد وحده أو كلاهما — في الجدول والطباعة
        self.dims = kit.ComboBox()
        for lbl, key in (("الذهب والنقد", "both"), ("الذهب فقط", "gold"),
                         ("النقد فقط", "cash")):
            self.dims.addItem(lbl, key)
        self.dims.setCurrentIndex(max(
            self.dims.findData(self._remembered("dims", "both")), 0))
        self.dims.currentIndexChanged.connect(self._dims_changed)

        # 5.11.19: أي حسابٍ رئيسي في الدليل (شركةٌ بفروعها مثلاً) — يُختار من
        # شجرةٍ بأرصدتها، ويُعرض بفروعه مجمّعةً أو بكل حساباته، ويُفتح الفرع
        btn_pick = kit.PushButton("📁 حساب رئيسي من الدليل…")
        btn_pick.setToolTip("اختر أي حسابٍ رئيسي من دليل الحسابات — تظهر"
                            " حساباته الفرعية وأرصدتها هنا")
        btn_pick.clicked.connect(self.pick_group)
        self.by_branch = kit.CheckBox("تجميع بالفروع")
        self.by_branch.setToolTip("كل فرعٍ (حسابٍ رئيسي تحته) سطرٌ واحد برصيده"
                                  " المجمّع — انقر عليه مرتين فيُفتح")
        self.by_branch.toggled.connect(lambda *_: self.refresh())
        self.btn_up = kit.PushButton("⬆ رجوع")
        self.btn_up.setToolTip("العودة إلى الحساب الرئيسي السابق")
        self.btn_up.clicked.connect(self.go_back)
        self.btn_up.hide()
        self._back = []
        self.path = QtWidgets.QLabel("")
        self.path.setObjectName("cardSub")

        head = QtWidgets.QHBoxLayout()
        head.addWidget(QtWidgets.QLabel("حساب المراقبة التجميعي:"))
        head.addWidget(self.category)
        head.addWidget(btn_pick)
        head.addWidget(self.btn_up)
        head.addWidget(self.search, 1)
        head.addWidget(QtWidgets.QLabel("العرض:"))
        head.addWidget(self.dims)
        head.addWidget(self.by_branch)
        head.addWidget(self.hide_zero)

        self.c_count = Card("عدد الجهات", "في هذه الفئة")
        self.c_cash = Card("إجمالي الرصيد النقدي", "ريال — موجب مدين / سالب دائن")
        self.c_gold = Card("إجمالي الرصيد الوزني", f"جم {kv.label()}")
        cards = QtWidgets.QHBoxLayout()
        # 5.12.23: الذهب قبل النقد — كما في الطباعة
        for c in (self.c_count, self.c_gold, self.c_cash):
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
            "تصفير الذهب · تصفير النقد — للجهة المحدّدة أو لكل الظاهرة إن لم"
            " يُحدَّد شيء: يصير رصيدها المختار 0.00 تماماً (بكل حساباتها)"
            " بقيدٍ مقابل «فروقات التقريب»")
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
        lay.addWidget(self.path)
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
            "الموجب = مدين (على الجهة لنا) | السالب = دائن (للجهة "
            "علينا). أرصدة الشركاء تشمل الجاري ورأس المال معاً في "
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
        if cur and str(cur).startswith(entities.GROUP_PREFIX) and \
                cur not in [v for _l, v in cats]:
            cats.append((self.category.currentText(), cur))   # ما فُتح يبقى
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
        if r < 0:
            return
        visible = self._visible_rows()
        if r < len(visible):
            self._open_row(visible[r])

    def _open_row(self, d):
        """فرعٌ (حسابٌ رئيسي) يُفتح هنا بحساباته — وحساب الحركة إلى كشفه."""
        if d.get("branch"):
            return self.open_group(d["account_id"], push=True)
        if self.on_drill_account:
            self.on_drill_account(d["account_id"])

    def open_group(self, account_id, push=False):
        """يعرض حساباً رئيسياً (acc:<id>) — ويُضيفه إلى القائمة إن لم يكن."""
        key = f"{entities.GROUP_PREFIX}{int(account_id)}"
        cur = self.category.currentData()
        if push and cur and cur != key:
            self._back.append(cur)
        i = self.category.findData(key)
        if i < 0:
            with db(readonly=True) as conn:
                r = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                                 (int(account_id),)).fetchone()
            self.category.addItem(f"📁 {r['code']} — {r['name']}" if r
                                  else key, key)
            i = self.category.findData(key)
        self.category.setCurrentIndex(i)
        self.btn_up.setVisible(bool(self._back))

    def open_key(self, key):
        """يفتح الشاشة على فئةٍ أو حسابٍ رئيسي (acc:<id>) — من لوحة التحكم
        (5.12.7). يُحدَّث الجدول دائماً ولو كانت الفئة نفسها معروضة."""
        before = self.category.currentData()
        self._back = []
        try:
            self._fill_categories()
        except Exception:
            pass
        key = str(key or "")
        if key.startswith(entities.GROUP_PREFIX):
            try:
                self.open_group(int(key[len(entities.GROUP_PREFIX):]))
            except ValueError:
                return
        else:
            i = self.category.findData(key)
            if i < 0:
                return
            self.category.setCurrentIndex(i)
        self.btn_up.setVisible(False)
        if self.category.currentData() == before:
            self.refresh()

    def go_back(self):
        if not self._back:
            return
        prev = self._back.pop()
        i = self.category.findData(prev)
        if i >= 0:
            self.category.setCurrentIndex(i)
        self.btn_up.setVisible(bool(self._back))

    def pick_group(self):
        try:
            dlg = GroupPickerDialog(self)
            if dlg.exec_() and dlg.chosen:
                self.open_group(dlg.chosen, push=True)
        except Exception as e:
            err(self, e)

    def zero_fractions(self):
        """«تصفير الكسور» (5.12.22): للمحدَّد — أو لكل الظاهر — نافذةٌ بأرصدة
        حساباته وزرّا «تصفير الذهب» و«تصفير النقد». السطر بكل حساباته
        (الجاري · السلف · المستحقات · رأس المال)، والفرعُ بحساباته كلها —
        فيصير ما يُرى في الجدول 0.00 تماماً."""
        try:
            rows = self._visible_rows()
            sel = sorted({i.row() for i in self.table.selectedIndexes()})
            pick = [rows[i] for i in sel if 0 <= i < len(rows)] or rows
            ids = []
            for d in pick:
                # الفرع (شركةٌ بفروعها): حسابه الرئيسي يُوسَّع إلى حساباته
                ids += list(d.get("account_ids") or [d.get("account_id")])
            ids = [i for i in ids if i]
            if not ids:
                info(self, "لا حسابات ظاهرة لتصفير كسورها.")
                return
            title = (pick[0]["name"] if len(pick) == 1 else
                     f"{len(pick)} من {self.category.currentText()}")
            from ui.widgets import zero_fractions as zf
            if zf.open_dialog(self, self.user, ids, title):
                self.refresh()
        except Exception as e:
            err(self, e)

    @staticmethod
    def _remembered(key, default):
        """5.12.123: في إعدادات الحساب لا في سجلّ ويندوز — فتدخل النسخ
        الاحتياطية وتعود على الجهاز الجديد. وما في السجلّ يُقرأ حتى يُحفظ."""
        v = load_pref("subledger." + key, "")
        if v:
            return v
        try:
            v = QtCore.QSettings("Jadeite", "SubLedger").value(key, None)
        except Exception:
            v = None
        if v is None:
            return default
        return {"true": "1", "false": "0"}.get(str(v).lower(), str(v))

    def _hide_zero_changed(self, on):
        save_pref("subledger.hide_zero", "1" if on else "0")
        self.render()

    def _dims_changed(self, *_):
        save_pref("subledger.dims", self.dims.currentData() or "both")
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
        self._show_counts(vis)
        # 5.12.23: أعمدة الذهب قبل النقد
        if cat in entities.DUAL_LABELS:
            # 5.12.96: الموظفون والعمال كالشركاء بحسابيهم — كانت «المستحقات»
            # في إجمالي البطاقة ولا عمودَ لها في الجدول
            a, b = entities.DUAL_LABELS[cat]
            cols = ([(f"{a} — ذهب", lambda d: _nf.f2(kv.g(d["gold"]))),
                     (f"{b} — ذهب", lambda d: _nf.f2(kv.g(d["cap_gold"])))]
                    if sg else []) + \
                   ([(f"{a} — نقد", lambda d: _nf.f2(d["cash"])),
                     (f"{b} — نقد", lambda d: _nf.f2(d["cap_cash"]))]
                    if sc else [])
            headers = ([entities.TYPE_LABELS.get(cat, "الاسم"), "الجوال"]
                       + [c[0] for c in cols] + ["إجراءات"])
            data = [tuple([d["name"], d["phone"] or "—"]
                          + [f(d) for _h, f in cols]) for d in vis]
        else:
            def st(v):
                return "مدين" if v > 0 else ("دائن" if v < 0 else "متزن")
            headers = (["الاسم", "الجوال"]
                       + ([f"رصيد الذهب ({kv.unit()})", "الحالة الوزنية"]
                          if sg else [])
                       + (["الرصيد النقدي", "الحالة النقدية"] if sc else [])
                       + ["إجراءات"])
            data = []
            for d in vis:
                data.append(tuple(
                    [d["name"], d["phone"] or "—"]
                    + ([f"{_nf.f2(kv.g(d['gold']))}", st(d["gold"])]
                       if sg else [])
                    + ([f"{_nf.f2(d['cash'])}", st(d["cash"])] if sc else [])))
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

    def _show_counts(self, vis):
        """(5.12.22) العدد والإجماليات بما في الجدول نفسه — بعد «إخفاء
        الصفرية» والبحث — لا بكل الفئة: «عدد الجهات» = أسطر الجدول."""
        n_all = len(getattr(self, "_rows", []) or [])
        cat_name = self.category.currentText()
        cash = round(sum(float(d.get("cash") or 0)
                         + float(d.get("cap_cash") or 0) for d in vis), 2)
        gold = round(sum(float(d.get("gold") or 0)
                         + float(d.get("cap_gold") or 0) for d in vis), 3)
        part = len(vis) != n_all
        self.c_count.set_value(
            str(len(vis)),
            f"من أصل {n_all} · فئة: {cat_name}" if part
            else f"فئة: {cat_name}")
        self.c_cash.set_value(f"{_nf.f2(cash)}",
                              ("إجمالي الظاهر" if part else "إجمالي الفئة")
                              + " — ريال")
        self.c_gold.set_value(f"{_nf.f2(kv.g(gold))}",
                              ("إجمالي الظاهر" if part else "إجمالي الفئة")
                              + f" — جم {kv.label()}")

    def _ledger_btn(self, d):
        """زر «كشف حساب» داخل كل صف — والفرع: «فتح الفرع» بحساباته."""
        b = kit.CellButton("📂 فتح الفرع" if d.get("branch") else "📄 كشف حساب")
        b.clicked.connect(lambda _, row=d: self._open_row(row))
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
                root = entities.ledger_root(conn, cat)
                if root is not None and self.by_branch.isChecked():
                    summary, details = entities.branch_ledger(
                        conn, root, self.category.currentText())
                else:
                    summary, details = entities.subledger_summary(conn, cat)
                path = entities.account_path(conn, root) if root else []
            self.path.setText(("المسار: " + "  ◄  ".join(
                f"{c} {n}" for _i, c, n in path)) if path else "")
            self.btn_up.setVisible(bool(self._back))
            self._rows = details
            self._summary = summary
            self._show_cards()
            self.render()
        except Exception as e:
            err(self, e)


class GroupPickerDialog(QtWidgets.QDialog):
    """شجرة الحسابات الرئيسية بأرصدتها (5.11.19) — يُختار منها ما يُعرض في
    الأستاذ المساعد: شركةٌ وفروعها، أو أي مجموعةٍ أنشأتها في الدليل."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.chosen = None
        self.setWindowTitle("اختر حساباً رئيسياً من الدليل")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.resize(760, 560)
        self.q = kit.LineEdit()
        self.q.setPlaceholderText("ابحث بالاسم أو الرقم…")
        self.q.textChanged.connect(self._filter)
        self.tree = art_frame.TreeWidget()
        self.tree.setHeaderLabels(["الحساب", "حسابات تحته",
                                   f"الذهب ({kv.unit()})", "النقد (ريال)"])
        self.tree.itemDoubleClicked.connect(lambda *_: self._ok())
        ok = kit.PushButton("عرض في الأستاذ المساعد")
        ok.clicked.connect(self._ok)
        cancel = kit.PushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        btns = QtWidgets.QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(ok)
        btns.addWidget(cancel)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(self.q)
        lay.addWidget(self.tree, 1)
        lay.addLayout(btns)
        with db(readonly=True) as conn:
            rows = entities.group_tree(conn)
        items = {}
        for r in rows:
            it = QtWidgets.QTreeWidgetItem([
                f"{r['code']} — {r['name']}", f"{r['n']:,}",
                _nf.f2(kv.g(r["gold"])), _nf.f2(r["cash"])])
            it.setData(0, QtCore.Qt.UserRole, r["id"])
            items[r["id"]] = (it, r)
        for i, (it, r) in items.items():
            par = items.get(r["parent_id"])
            if par:
                par[0].addChild(it)
            else:
                self.tree.addTopLevelItem(it)
        self.tree.expandToDepth(1)
        try:
            self.tree.header().setSectionResizeMode(
                0, QtWidgets.QHeaderView.Stretch)
        except Exception:
            pass

    def _filter(self, text):
        t = entities.normalize_name(text or "")

        def walk(it):
            own = (not t) or t in entities.normalize_name(it.text(0))
            kid = False
            for k in range(it.childCount()):
                kid = walk(it.child(k)) or kid
            it.setHidden(not (own or kid))
            if t and kid:
                it.setExpanded(True)
            return own or kid
        for k in range(self.tree.topLevelItemCount()):
            walk(self.tree.topLevelItem(k))

    def _ok(self):
        it = self.tree.currentItem()
        if it is None:
            return
        self.chosen = it.data(0, QtCore.Qt.UserRole)
        self.accept()
