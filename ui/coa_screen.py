# -*- coding: utf-8 -*-
"""دليل الحسابات (Chart of Accounts) — شجرة الحسابات الديناميكية.

عرض هرمي بـQTreeView مع قائمة سياقية بزر الماوس الأيمن:
إضافة حساب فرعي (بوراثة محاسبية آلية)، تعديل الاسم، تجميد/تنشيط،
كشف حساب، وحذف محمي.

دلالات بصرية:
* **خط عريض** = حساب تجميعي لا يقبل الحركات المباشرة.
* رمادي فاتح = حساب مجمَّد (غير نشط) لا يظهر في قوائم الإدخال.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from models import coa
from ui.widgets.common import ask, big_label, err, info, title_label
from services import numfmt as _nf
from ui.widgets.common import guard_click
from ui.widgets.common import live_search

HEADERS = ["الحساب", "الكود", "النوع", "الطبيعة", "المستوى", "نوع القياس",
           "يقبل الحركة", "الحالة", "الوسم النظامي"]


class AddSubDialog(QtWidgets.QDialog):
    """إضافة حساب فرعي — لا يُطلب سوى الاسم، والباقي يُورَث من الأب."""

    def __init__(self, parent, parent_acc):
        super().__init__(parent)
        self.setWindowTitle("إضافة حساب فرعي")
        self.setMinimumWidth(460)
        self.name = kit.LineEdit()
        self.name.setPlaceholderText("اسم الحساب الجديد")

        form = QtWidgets.QFormLayout(self)
        form.addRow(big_label(f"تحت: {parent_acc['code']} — {parent_acc['name']}"))
        inherit = QtWidgets.QLabel(
            f"يرث آلياً — النوع: {coa.TYPE_LABELS.get(parent_acc['type'], parent_acc['type'])}"
            f"   |   الطبيعة: {coa.NATURE_LABELS.get(parent_acc['nature'], parent_acc['nature'])}"
            f"   |   المستوى: {(parent_acc['account_level'] or 1) + 1}")
        inherit.setObjectName("cardSub")
        form.addRow(inherit)
        form.addRow("اسم الحساب:", self.name)
        note = QtWidgets.QLabel(
            "يقبل الذهب والنقد معاً كسائر الحسابات. الكود يُولَّد آلياً من كود الأب، ولا يُطلب إدخاله. عند إضافة "
            "أول فرع يتحوّل الحساب الأب إلى حساب تجميعي لا يقبل الحركات "
            "المباشرة (ما لم تكن له حركة تاريخية).")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        form.addRow(note)
        box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        form.addRow(box)


class MoveAccountDialog(QtWidgets.QDialog):
    """نقل حسابٍ (بفروعه وحركته) تحت أبٍ آخر — مع ما يترتّب محاسبياً."""

    def __init__(self, parent, acc, targets, cur_parent):
        super().__init__(parent)
        self.acc = acc
        self._codes = {}               # {الأب: (الكود الجديد، سبب بقائه)}
        self.setWindowTitle(f"نقل الحساب — {acc['code']} {acc['name']}")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.setMinimumWidth(620)
        self.targets = list(targets)
        self.combo = kit.ComboBox()
        self.combo.setEditable(True)
        self.combo.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        for t in self.targets:
            self.combo.addItem(
                f"{t['code']} — {t['name']}  ({coa.TYPE_LABELS.get(t['type'])}"
                + ("" if not t["is_postable"] else " · يصير تجميعياً") + ")",
                t["id"])
        comp = self.combo.completer()
        comp.setFilterMode(QtCore.Qt.MatchContains)
        comp.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        # 5.12.114: الكود يُعاد ترقيمه من نفسه — ويُعرض قبل النقل
        self.new_code = QtWidgets.QLabel()
        self.new_code.setWordWrap(True)
        self.preview = QtWidgets.QLabel()
        self.preview.setWordWrap(True)
        self.preview.setObjectName("cardSub")
        self.combo.currentIndexChanged.connect(self._update)
        form = QtWidgets.QFormLayout()
        form.addRow("الحساب:", QtWidgets.QLabel(
            f"<b>{acc['code']} — {acc['name']}</b> · تحت "
            f"{cur_parent['code']} — {cur_parent['name']}"
            if cur_parent else f"{acc['code']} — {acc['name']}"))
        form.addRow("يُنقل تحت:", self.combo)
        form.addRow("الكود بعد النقل:", self.new_code)
        bb = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel)
        bb.button(QtWidgets.QDialogButtonBox.Ok).setText("⇄ نقل")
        bb.button(QtWidgets.QDialogButtonBox.Cancel).setText("إلغاء")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        v = QtWidgets.QVBoxLayout(self)
        v.addLayout(form)
        v.addWidget(self.preview)
        v.addWidget(bb)
        self._update()

    def target_id(self):
        return self.combo.currentData()

    def _code_text(self, parent_id):
        if parent_id not in self._codes:
            try:
                with db(readonly=True) as conn:
                    self._codes[parent_id] = coa.move_preview(
                        conn, self.acc["id"], parent_id)
            except Exception:                        # noqa: BLE001
                self._codes[parent_id] = ("", "")
        code, why = self._codes[parent_id]
        if why:
            return f"<b>{code}</b> — يبقى كما هو: {why}"
        return f"<b>{code}</b> بدلاً من {self.acc['code']}" if code else "—"

    def _update(self, *_):
        i = self.combo.currentIndex()
        if not (0 <= i < len(self.targets)):
            self.preview.setText("")
            self.new_code.setText("—")
            return
        t = self.targets[i]
        self.new_code.setText(self._code_text(t["id"]))
        same = t["type"] == self.acc["type"]
        self.preview.setText(
            "ينتقل الحساب بمعرّفه: قيوده كلها وأرصدته تبقى كما هي، ويتغيّر"
            " مكانه في الشجرة والقوائم المالية.\n"
            + ("النوع باقٍ: " + coa.TYPE_LABELS.get(t["type"], "") if same
               else f"⚠ النوع يتغيّر: {coa.TYPE_LABELS.get(self.acc['type'])}"
                    f" ← {coa.TYPE_LABELS.get(t['type'])} — فيظهر رصيده في"
                    " قسمه الجديد من الميزانية أو قائمة الدخل، وطبيعته"
                    " (مدين/دائن) تتبع أباه الجديد.")
            + ("\nالحساب المختار حساب حركة بلا قيود — يصير تجميعياً."
               if t["is_postable"] else "")
            + "\nوإن كان حسابَ جهة تعامل يتبعه نوعها بحسب مجموعته الجديدة"
              " (تحت إجمالي الموردين ← مورد، تحت إجمالي العملاء ← عميل).")


class CoaScreen(QtWidgets.QWidget):
    def __init__(self, user, on_open_ledger=None):
        super().__init__()
        self.user = user
        self.on_open_ledger = on_open_ledger

        self.tree = QtWidgets.QTreeView()
        self.tree.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.menu)
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.model = QtGui.QStandardItemModel()
        self.model.setHorizontalHeaderLabels(HEADERS)
        self.tree.setModel(self.model)
        self.tree.doubleClicked.connect(guard_click(self.open_ledger))

        self.search = kit.LineEdit()
        self.search.setPlaceholderText("بحث بالاسم أو الكود…")
        live_search(self.search, self.apply_filter)
        self.show_frozen = kit.CheckBox("إظهار الحسابات المجمَّدة")
        self.show_frozen.setChecked(True)
        self.show_frozen.stateChanged.connect(self.refresh)
        btn_expand = kit.PushButton("توسيع الكل")
        btn_expand.setObjectName("ghost")
        btn_expand.clicked.connect(self.tree.expandAll)
        btn_collapse = kit.PushButton("طي الكل")
        btn_collapse.setObjectName("ghost")
        btn_collapse.clicked.connect(self.tree.collapseAll)

        btn_audit = kit.PushButton("🔍 فحص سلامة الدليل")
        btn_audit.setObjectName("homeBtn")
        btn_audit.setToolTip("ما يسأل عنه المراجع: قيود غير متوازنة، حركة على"
                             " مجموعات، أرصدة على خلاف طبيعتها، حسابات"
                             " وسيطة لم تُصفَّر…")
        btn_audit.clicked.connect(self.run_audit)
        btn_print = kit.PushButton("🖨 طباعة الدليل")
        btn_print.clicked.connect(self.print_coa)
        btn_move = kit.PushButton("⇄ نقل الحساب المحدد")
        btn_move.setToolTip("نقل الحساب بفروعه وحركته تحت حسابٍ رئيسي أو"
                            " فرعي آخر")
        btn_move.clicked.connect(
            lambda: self.move(self._selected_id()))

        top = QtWidgets.QHBoxLayout()
        top.addWidget(self.search, 2)
        top.addWidget(self.show_frozen)
        top.addWidget(btn_expand)
        top.addWidget(btn_collapse)
        top.addWidget(btn_move)
        top.addWidget(btn_audit)
        top.addWidget(btn_print)

        self.summary = big_label()
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("دليل الحسابات — شجرة الحسابات الديناميكية"))
        lay.addLayout(top)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.summary)
        note = QtWidgets.QLabel(
            "انقر بزر الماوس الأيمن على أي حساب: إضافة حساب فرعي (يرث نوع "
            "الأب وطبيعته آلياً) · تعديل الاسم · نقله تحت حساب آخر بحركته · "
            "تجميد/تنشيط · كشف حساب · حذف. الخط العريض = حساب تجميعي، والرمادي = حساب مجمَّد لا "
            "يظهر في قوائم الإدخال.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)

    # ── بناء الشجرة ──
    def refresh(self, force=False):
        """يعيد بناء الشجرة — **فقط إن تغيّرت**.

        بناء الشجرة يُنشئ عنصراً لكل خلية (400 حساب × 9 أعمدة =
        3,600 عنصر). إعادته عند كل فتح شاشة بلا تغيّر إهدار خالص،
        فنقارن بصمة الشجرة أولاً.
        """
        with db() as conn:
            rows = coa.tree_rows(conn, include_inactive=self.show_frozen.isChecked())
            # 5.12.128: البصمة من المحتوى نفسه — كانت من العدد وحده فيبقى
            # اسمُ جهةٍ عُدِّل أو كودُ حسابٍ نُقل قديماً في الدليل
            fingerprint = (hash(tuple(map(tuple, rows))),
                           self.show_frozen.isChecked())
            counts = conn.execute(
                "SELECT COUNT(*) t, SUM(is_postable=1 AND is_active=1) p,"
                " SUM(is_active=0) f FROM accounts WHERE NOT "
                + coa.GONE_SQL).fetchone()
        if not force and fingerprint == getattr(self, "_fp", None):
            return                    # لا تغيير — الشجرة المعروضة صالحة
        self._fp = fingerprint
        # ══ بناء الشجرة دفعةً واحدة ══
        # **الخلل السابق**: `resizeColumnToContents` لكل عمود يقيس كل
        # خلية في الشجرة — مع 400 حساب × 8 أعمدة يعني آلاف القياسات
        # فتتجمّد الشاشة عند كل فتح.
        self.tree.setUpdatesEnabled(False)
        try:
            self.model.removeRows(0, self.model.rowCount())
            self.model.setHorizontalHeaderLabels(HEADERS)
            items, pending = {}, []
            for r in rows:
                items[r["id"]] = self._row_items(r)
                pending.append(r)
            root = self.model.invisibleRootItem()
            for r in pending:
                cells = items[r["id"]]
                parent = items.get(r["parent_id"])
                (parent[0] if parent else root).appendRow(cells)
            self.tree.expandToDepth(1)
        finally:
            try:
                self.tree.setUpdatesEnabled(True)
            except Exception:
                pass
        # عرض ثابت للأعمدة: أسرع بكثير من قياس المحتوى، والعمود الأول
        # (اسم الحساب) يمتصّ الفائض.
        try:
            hh = self.tree.header()
            hh.setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
            # 5.12.116: أدنى عرضٍ للعمود كان 117 فلا تُطبَّق العروض هذه —
            # فيضيق اسم الحساب وتنسحب الشجرة يميناً ويساراً
            hh.setMinimumSectionSize(50)
            widths = (280, 72, 72, 72, 72, 92, 92, 72, 92)
            for c in range(len(HEADERS)):
                self.tree.setColumnWidth(
                    c, widths[c] if c < len(widths) else 80)
            hh.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        except Exception:
            pass
        self.summary.setText(
            f"إجمالي الحسابات: {counts['t']}   |   حسابات تقبل الحركة "
            f"ونشطة: {counts['p'] or 0}   |   مجمَّدة: {counts['f'] or 0}")

    def _shared_styles(self):
        """خط وفرشاة يُعادان استخدامهما لكل الخلايا.

        **الخلل السابق**: `it.font()` كان يُنشئ كائن خط جديد لكل خلية
        — مع 410 حساب × 9 أعمدة يعني 3,690 كائناً، وكل واحد يُنسخ
        ويُضبط. إعادة الاستخدام تُلغي ذلك تماماً.
        """
        from ui import theme
        gray = theme.CLEAR["disFg"] if theme.clear() else "#9aa0a6"
        st = getattr(self, "_styles", None)
        if st is None or st["tone"] != gray:
            bold = QtGui.QFont()
            bold.setBold(True)
            st = {"bold": bold, "tone": gray,
                  "gray": QtGui.QBrush(QtGui.QColor(gray))}
            self._styles = st
        return st

    def _row_items(self, r):
        vals = [f"{r['name']}", r["code"],
                coa.TYPE_LABELS.get(r["type"], r["type"]),
                coa.NATURE_LABELS.get(r["nature"], r["nature"]),
                str(r["account_level"] or 1),
                coa.MEASURE,
                "نعم" if r["is_postable"] else "— تجميعي —",
                "نشط" if r["is_active"] else "مجمَّد",
                r["system_tag"] or ""]
        st = self._shared_styles()
        bold = not r["is_postable"]
        frozen = not r["is_active"]
        cells = []
        for v in vals:
            it = QtGui.QStandardItem(str(v))
            it.setEditable(False)
            if bold:                            # حساب تجميعي → عريض
                it.setFont(st["bold"])
            if frozen:                          # مجمَّد → رمادي فاتح
                it.setForeground(st["gray"])
            cells.append(it)
        cells[0].setData(r["id"], QtCore.Qt.UserRole)
        return cells

    def reclass(self, aid):
        """ينقل الرصيد المباشر للمجموعة إلى فرعٍ يختاره المستخدم."""
        try:
            with db(readonly=True) as conn:
                grp = coa.get_account(conn, aid)
                c, g = coa.group_own_balance(conn, aid)
                kids = [dict(r) for r in conn.execute(
                    "SELECT id, code, name FROM accounts WHERE parent_id=?"
                    " AND is_postable=1 AND is_active=1 ORDER BY code",
                    (aid,))]
            if abs(c) < 0.005 and abs(g) < 0.005:
                info(self, "لا رصيد مباشر على هذه المجموعة — لا شيء يُنقل.")
                return
            if not kids:
                raise ValueError("لا فرع يقبل الحركة تحت هذه المجموعة —"
                                 " أضف حساباً فرعياً أولاً")
            labels = [f"{k['code']} — {k['name']}" for k in kids]
            choice, ok = QtWidgets.QInputDialog.getItem(
                self, "نقل الرصيد إلى فرع",
                f"رصيد «{grp['code']} {grp['name']}» المباشر:"
                f" نقد {_nf.f2(c)} · ذهب {_nf.f2(g)}\nإلى الفرع:", labels, 0, False)
            if not ok:
                return
            child = kids[labels.index(choice)]
            from datetime import date
            with db() as conn:
                coa.reclass_group_balance(conn, aid, child["id"],
                                          date.today().isoformat(),
                                          self.user["username"])
            info(self, f"نُقل الرصيد إلى {choice} بقيد تسوية.")
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def run_audit(self):
        """فحص سلامة دليل الحسابات — في نافذةٍ بجدول الملاحظات."""
        try:
            from models import coa_audit
            with db(readonly=True) as conn:
                s = coa_audit.summary(conn)
            dlg = QtWidgets.QDialog(self)
            dlg.setWindowTitle("فحص سلامة دليل الحسابات")
            dlg.setLayoutDirection(QtCore.Qt.RightToLeft)
            dlg.resize(980, 520)
            head = QtWidgets.QLabel(
                ("✔ الدليل سليم — لا أخطاء" if s["ok"] else
                 f"✘ {s['errors']} خطأ يجب إصلاحه")
                + f"   ·   {s['warnings']} تنبيه")
            head.setStyleSheet(
                "font-weight:bold;color:%s" % ("#0F5A24" if s["ok"]
                                                else "#9A0018"))
            t = kit.TableWidget(len(s["items"]), 4)
            t.setHorizontalHeaderLabels(["الخطورة", "البند", "التفصيل",
                                         "الحسابات"])
            colors = {"خطأ": "#9A0018", "تنبيه": "#8A5A00",
                      "ملاحظة": "#3A4A5A"}
            for i, (sev, title, detail, codes) in enumerate(s["items"]):
                for c, v in enumerate((sev, title, detail,
                                       "، ".join(codes))):
                    it = QtWidgets.QTableWidgetItem(v)
                    if c == 0:
                        it.setForeground(QtGui.QColor(colors.get(sev,
                                                                 "#222")))
                    t.setItem(i, c, it)
            t.setWordWrap(True)
            t.horizontalHeader().setStretchLastSection(True)
            t.setColumnWidth(0, 70)
            t.setColumnWidth(1, 260)
            t.setColumnWidth(2, 420)
            t.resizeRowsToContents()
            lay = QtWidgets.QVBoxLayout(dlg)
            lay.addWidget(head)
            lay.addWidget(t, 1)
            if not s["items"]:
                lay.addWidget(QtWidgets.QLabel("لا ملاحظات."))
            row = QtWidgets.QHBoxLayout()
            b_print = kit.PushButton("🖨 طباعة الدليل مع الفحص")
            b_print.clicked.connect(self.print_coa)
            b_close = kit.PushButton("إغلاق")
            b_close.clicked.connect(dlg.reject)
            row.addWidget(b_print)
            row.addStretch(1)
            row.addWidget(b_close)
            lay.addLayout(row)
            self._audit_dlg = dlg
            dlg.exec_()
        except Exception as e:
            from ui.widgets.common import err
            err(self, e)

    def print_coa(self):
        try:
            from services import print_manager
            # 5.0.1: الشجرة مرشّحة (بحثٌ أو إخفاء المجمَّدة) ⇒ تُطبع كما
            # تظهر على الشاشة، لا الدليل كله
            q = self.search.text().strip()
            if q or not self.show_frozen.isChecked():
                from ui.widgets.common import view_snapshot
                bits = ([f"مرشَّح بالبحث: «{q}»"] if q else []) + (
                    [] if self.show_frozen.isChecked()
                    else ["بلا الحسابات المجمَّدة"])
                return print_manager.preview_document(
                    self, "screen_view", 0, view=view_snapshot(self.tree),
                    title="دليل الحسابات", note=" · ".join(bits))
            print_manager.preview_document(self, "coa_list", 0)
        except Exception as e:
            from ui.widgets.common import err
            err(self, e)

    def apply_filter(self, text):
        text = (text or "").strip()

        def walk(item):
            hit = False
            for i in range(item.rowCount()):
                child = item.child(i, 0)
                sub = walk(child)
                code = item.child(i, 1).text()
                mine = (not text) or (text in child.text()) or (text in code)
                idx = self.model.indexFromItem(child)
                self.tree.setRowHidden(i, self.model.indexFromItem(item),
                                       not (mine or sub))
                if mine or sub:
                    hit = True
                    if text:
                        self.tree.expand(idx.parent())
            return hit

        walk(self.model.invisibleRootItem())

    # ── القائمة السياقية ──
    def _selected_id(self):
        idx = self.tree.currentIndex()
        if not idx.isValid():
            return None
        item = self.model.itemFromIndex(idx.siblingAtColumn(0))
        return item.data(QtCore.Qt.UserRole) if item else None

    def menu(self, pos):
        idx = self.tree.indexAt(pos)
        if idx.isValid():
            self.tree.setCurrentIndex(idx)
        aid = self._selected_id()
        if aid is None:
            return
        with db() as conn:
            acc = coa.get_account(conn, aid)
        if not acc:
            return
        m = QtWidgets.QMenu(self)
        m.addAction("➕ إضافة حساب فرعي", lambda: self.add_sub(aid))
        m.addAction("✎ تعديل اسم الحساب", lambda: self.rename(aid))
        if acc["parent_id"]:
            m.addAction("⇄ نقل الحساب تحت حساب آخر…",
                        lambda: self.move(aid))
        m.addSeparator()
        m.addAction("📄 كشف حساب", lambda: self.open_ledger())
        m.addSeparator()
        m.addAction("❄ تجميد الحساب" if acc["is_active"] else "✔ تنشيط الحساب",
                    lambda: self.toggle_active(aid, not acc["is_active"]))
        m.addAction("🏷 تعديل الوسم النظامي", lambda: self.edit_tag(aid))
        if coa.child_count_safe(aid):
            m.addAction("↘ نقل رصيدها المباشر إلى فرع…",
                        lambda: self.reclass(aid))
        m.addSeparator()
        m.addAction("🗑 حذف الحساب", lambda: self.delete(aid))
        m.addAction("🗑 حذف الحساب وكل فروعه",
                    lambda: self.delete_tree(aid))
        m.addAction("🔥 حذف نهائي بالحركات (يؤثر على الميزانية)",
                    lambda: self.purge_tree(aid))
        m.exec_(self.tree.viewport().mapToGlobal(pos))

    def add_sub(self, parent_id):
        try:
            with db() as conn:
                parent = coa.get_account(conn, parent_id)
            dlg = AddSubDialog(self, parent)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            with db() as conn:
                res = coa.add_sub_account(conn, parent_id, dlg.name.text(),
                                          self.user["username"])
            info(self, f"تم إنشاء الحساب {res['code']} — {res['name']}\n"
                       f"ورث النوع «{coa.TYPE_LABELS.get(res['type'])}» "
                       f"والطبيعة «{coa.NATURE_LABELS.get(res['nature'])}» "
                       f"من الحساب الأب (المستوى {res['level']}).\n"
                       "وسيظهر فوراً في قوائم الإدخال بكل الشاشات.")
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def move(self, aid):
        try:
            if aid is None:
                raise ValueError("حدّد حساباً في الشجرة أولاً")
            with db() as conn:
                acc = coa.get_account(conn, aid)
                if not acc["parent_id"]:
                    raise ValueError("الحساب الرئيسي في رأس الشجرة لا يُنقل")
                targets = coa.move_targets(conn, aid)
                cur = coa.get_account(conn, acc["parent_id"])
            dlg = MoveAccountDialog(self, acc, targets, cur)
            if dlg.exec_() != QtWidgets.QDialog.Accepted:
                return
            with db() as conn:
                from services import desk_guard
                desk_guard.require(conn, "نقل الحسابات")
                res = coa.move_account(conn, aid, dlg.target_id(),
                                       self.user["username"], recode=True)
            info(self, "تم النقل — الحركة والأرصدة كما هي.\n\n"
                       + res["message"]
                       + (f"\n\nنُقل معه {res['moved'] - 1} حساب فرعي."
                          if res["moved"] > 1 else ""))
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def rename(self, aid):
        try:
            with db() as conn:
                acc = coa.get_account(conn, aid)
            name, ok = QtWidgets.QInputDialog.getText(
                self, "تعديل اسم الحساب", "الاسم الجديد:",
                QtWidgets.QLineEdit.Normal, acc["name"])
            if not ok:
                return
            with db() as conn:
                coa.rename_account(conn, aid, name, self.user["username"])
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def edit_tag(self, aid):
        try:
            with db() as conn:
                acc = coa.get_account(conn, aid)
            tag, ok = QtWidgets.QInputDialog.getText(
                self, "الوسم النظامي",
                "وسم يربط العمليات الآلية بهذا الحساب (مثل VAT_PAYABLE).\n"
                "اتركه فارغاً لإزالة الوسم:",
                QtWidgets.QLineEdit.Normal, acc["system_tag"] or "")
            if not ok:
                return
            with db() as conn:
                coa.set_tag(conn, aid, tag, self.user["username"])
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def toggle_active(self, aid, active):
        try:
            if not active and not ask(
                    self, "تجميد الحساب يخفيه من كل قوائم الإدخال ويمنع "
                          "ترحيل أي حركة جديدة عليه، مع بقاء حركاته "
                          "التاريخية وأرصدته كما هي. متابعة؟"):
                return
            with db() as conn:
                coa.set_active(conn, aid, active, self.user["username"])
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def purge_tree(self, aid):
        """حذف نهائي: الحساب وفروعه وكل قيوده — يؤثر على الميزانية."""
        try:
            with db() as conn:
                acc = conn.execute("SELECT name FROM accounts WHERE id=?",
                                   (aid,)).fetchone()
                n = conn.execute(
                    "WITH RECURSIVE t(id) AS ("
                    " SELECT id FROM accounts WHERE id=?"
                    " UNION ALL SELECT a.id FROM accounts a"
                    " JOIN t ON a.parent_id=t.id)"
                    " SELECT COUNT(DISTINCT l.entry_id) c"
                    " FROM journal_lines l JOIN t ON t.id=l.account_id",
                    (aid,)).fetchone()["c"]
            if not acc:
                raise ValueError("الحساب غير موجود")
            if not ask(self,
                       f"⚠ حذف نهائي\n\n"
                       f"الحساب: {acc['name']}\n"
                       f"القيود التي ستُحذف: {n}\n\n"
                       f"تُحذف القيود **كاملةً بكل أطرافها** فتبقى بقية "
                       f"القيود متوازنة، وتتحدّث الميزانية بنقصان ما "
                       f"حُذف.\n\nلا يمكن التراجع إطلاقاً. المتابعة؟"):
                return
            txt, ok = QtWidgets.QInputDialog.getText(
                self, "تأكيد الحذف النهائي",
                "اكتب العبارة التالية للتأكيد:\n\n    حذف نهائي\n")
            if not ok:
                return
            with db() as conn:
                r = coa.purge_account_tree(conn, aid,
                                           self.user["username"],
                                           confirm_text=str(txt))
            info(self, f"حُذفت شجرة «{r['root']}» نهائياً.\n"
                       f"حسابات: {r['accounts']}   ·   "
                       f"قيود: {r['entries']}   ·   "
                       f"مستندات: {r['docs']}"
                       + (f"\n\nحسابات نظامية بقيت فارغة: {r['kept']}"
                          if r.get("kept") else ""))
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def delete_tree(self, aid):
        """يحذف الحساب وكل فروعه — مع حماية ذوات الحركة."""
        try:
            with db() as conn:
                acc = conn.execute("SELECT name FROM accounts WHERE id=?",
                                   (aid,)).fetchone()
                n = conn.execute(
                    "WITH RECURSIVE t(id) AS ("
                    " SELECT id FROM accounts WHERE id=?"
                    " UNION ALL SELECT a.id FROM accounts a"
                    " JOIN t ON a.parent_id=t.id)"
                    " SELECT COUNT(*) c FROM t", (aid,)).fetchone()["c"]
            if not acc:
                raise ValueError("الحساب غير موجود")
            if not ask(self,
                       f"حذف «{acc['name']}» وكل فروعه؟\n\n"
                       f"عدد الحسابات في الشجرة: {n}\n\n"
                       f"الحسابات ذات الحركة المحاسبية لن تُحذف — "
                       f"تُجمَّد بدلاً من ذلك حفاظاً على الميزان."):
                return
            # المحاولة الأولى بلا إجبار: ترفض إن وُجدت حركة
            try:
                with db() as conn:
                    r = coa.delete_subtree(conn, aid,
                                           self.user["username"])
            except ValueError as e:
                if "لا يمكن الحذف" not in str(e):
                    raise
                if not ask(self, f"{e}\n\nهل تريد المتابعة مع تجميد "
                                 f"ذوات الحركة؟"):
                    return
                with db() as conn:
                    r = coa.delete_subtree(conn, aid,
                                           self.user["username"], force=True)
            info(self, f"شجرة «{r['root']}»:\n"
                       f"محذوف: {r['deleted']}   ·   "
                       f"مجمَّد (له حركة): {r['frozen']}"
                       + (f"\n\nحسابات نظامية بقيت كما هي: {r['kept']}"
                          if r.get("kept") else ""))
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def delete(self, aid):
        try:
            with db() as conn:
                acc = coa.get_account(conn, aid)
            if not ask(self, f"حذف الحساب «{acc['name']}» نهائياً؟"):
                return
            with db() as conn:
                coa.delete_account(conn, aid, self.user["username"])
            info(self, "تم حذف الحساب")
            self.refresh(force=True)
        except Exception as e:
            err(self, e)

    def open_ledger(self):
        aid = self._selected_id()
        if aid is None:
            return
        with db() as conn:
            acc = coa.get_account(conn, aid)
        if acc and self.on_open_ledger:
            self.on_open_ledger(acc["code"])
