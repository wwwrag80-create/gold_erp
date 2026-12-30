# -*- coding: utf-8 -*-
"""القيود اليومية المزدوجة رباعية الأعمدة + قائمة القيود والحذف المنطقي."""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from services import karat_view as kv
from services import gold_math
from models import editing, entry_edit, journal, operations
from models.accounts import list_postable
from services.accounting_engine import validate_lines
from ui.widgets.common import (confirm_post, posted, ask, big_label, cell, date_edit, dstr,
                               enter_chain, err, fill, info, make_table,
                               mspin, search_combo, title_label, wspin)
from services import numfmt as _nf
from services import drafts
from ui.widgets.draft_keeper import keep as keep_draft

DRAFT_KEY = "journal"

COLS = ["الحساب", "مدين ذهب", "دائن ذهب", "مدين نقد", "دائن نقد"]


def _cols(k=None):
    """عناوين الأعمدة بعيار الذهب المُدخل (عيار المصنع افتراضاً)."""
    k = int(k or kv.active())
    if k == kv.BASE and kv.is_base():
        return list(COLS)
    return ["الحساب", f"مدين ذهب {k}", f"دائن ذهب {k}",
            "مدين نقد", "دائن نقد"]


class EntryLinesDialog(QtWidgets.QDialog):
    def __init__(self, parent, entry_id):
        super().__init__(parent)
        self.setWindowTitle(f"أسطر القيد رقم {entry_id}")
        self.setMinimumSize(760, 340)
        table = make_table()
        with db() as conn:
            # 5.12.59: الأوزان بعيار القيد كما أُدخل (24 مثلاً)
            k = journal.entry_karat(conn, entry_id) or kv.active()
            rows = [(f"{l['acode']} — {l['aname']}",
                     kv.g(l["gold_debit"], k), kv.g(l["gold_credit"], k),
                     l["cash_debit"], l["cash_credit"], l["line_desc"])
                    for l in journal.entry_lines(conn, entry_id)]
        fill(table, _cols(k) + ["البيان"], rows)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(table)


from ui.widgets.edit_mode import EditModeMixin


class JournalScreen(EditModeMixin, QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.accounts = []
        # 5.12.144: قيدٌ أنشأه النظام (رصيد افتتاحي · جرد · استحقاق …)
        # مفتوحٌ للتعديل: اسمه — ويُحفظ في مكانه بمصدره لا قيداً يدوياً
        self._entry_name = ""

        self.date = date_edit()
        self.desc = kit.LineEdit()
        # 5.12.59: عيار الذهب كما أُدخل — يُرحَّل بمكافئ عيار المصنع
        self.karat = kit.ComboBox()
        for k in kv.KARATS:
            self.karat.addItem(f"عيار {k}", k)
        self._set_karat(kv.active())
        self.karat.currentIndexChanged.connect(self._karat_changed)
        self.karat_hint = QtWidgets.QLabel()
        self.karat_hint.setObjectName("muted")
        self.karat_hint.setWordWrap(True)
        self.lines = kit.TableWidget()
        self.lines.setColumnCount(len(COLS))
        self.lines.setHorizontalHeaderLabels(_cols())
        self.lines.verticalHeader().setVisible(False)
        self.lines.horizontalHeader().setSectionResizeMode(
            0, QtWidgets.QHeaderView.Stretch)
        self.totals = big_label()

        btn_add = kit.PushButton("+ إضافة سطر")
        btn_add.setObjectName("ghost")
        btn_add.clicked.connect(self.add_row)
        btn_rem = kit.PushButton("حذف السطر المحدد")
        btn_rem.setObjectName("ghost")
        btn_rem.clicked.connect(self.remove_row)
        btn_post = kit.PushButton("ترحيل القيد")
        btn_post.clicked.connect(self.post)
        self.init_edit_mode(btn_post, "القيد")
        self._banner_text = self.edit_banner.text()

        head = QtWidgets.QFormLayout()
        head.addRow("التاريخ:", self.date)
        krow = QtWidgets.QHBoxLayout()
        krow.addWidget(self.karat)
        krow.addWidget(self.karat_hint, 1)
        head.addRow("عيار الذهب المُدخل:", krow)
        head.addRow("بيان القيد:", self.desc)

        box = QtWidgets.QGroupBox(
            "قيد يومية مزدوج: يجب توازن ميزان الذهب وميزان النقد كلٌّ على حدة")
        bl = QtWidgets.QVBoxLayout(box)
        bl.addLayout(head)
        bl.addWidget(self.lines)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(btn_add)
        row.addWidget(btn_rem)
        row.addStretch(1)
        row.addWidget(self.totals)
        bl.addLayout(row)
        bl.addWidget(self.edit_banner)
        prow = QtWidgets.QHBoxLayout()
        prow.addWidget(btn_post, 1)
        prow.addWidget(self.btn_cancel_edit)
        bl.addLayout(prow)

        self.entries = make_table()
        btn_view = kit.PushButton("عرض أسطر القيد المحدد")
        btn_view.setObjectName("ghost")
        btn_view.clicked.connect(self.view_entry)
        btn_del = kit.PushButton("🗑 حذف القيد المحدد")
        btn_del.setObjectName("danger")
        btn_del.clicked.connect(self.delete_entry)
        # سجل القيود مخفيّ افتراضياً: بناء مئات الصفوف عند كل فتح
        # يُبطئ الشاشة، وهو متاح كاملاً في دفتر الأستاذ العام.
        ebox = QtWidgets.QGroupBox("سجل القيود (يشمل المحذوف منطقياً)")
        ebox.setVisible(False)
        self._log_box = ebox
        self.btn_log = kit.PushButton("إظهار سجل القيود")
        self.btn_log.setObjectName("ghost")
        self.btn_log.clicked.connect(self.toggle_log)
        el = QtWidgets.QVBoxLayout(ebox)
        el.addWidget(self.entries)
        hrow = QtWidgets.QHBoxLayout()
        hrow.addWidget(btn_view)
        hrow.addWidget(btn_del)
        hrow.addStretch(1)
        el.addLayout(hrow)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("القيود اليومية والافتتاحية وقيود التسوية"))
        lay.addWidget(box, 1)
        lay.addWidget(self.btn_log)
        lay.addWidget(ebox, 1)

    # ---- بناء أسطر القيد ----
    def _account_model(self):
        """نموذج حسابات **واحد** تتشاركه كل أسطر القيد.

        **الخلل السابق**: كل سطر كان يُنشئ قائمته ويملؤها بكل
        الحسابات — قيد بعشرة أسطر وشجرة بمئة حساب يعني ألف عنصر
        واجهة، فيتجمّد النظام عند فتح قيد للتعديل.

        النموذج المشترك يُبنى مرة واحدة، وكل قائمة تعرضه بلا نسخ.
        """
        m = getattr(self, "_acc_model", None)
        if m is not None and getattr(self, "_acc_count", -1) == len(
                self.accounts):
            return m
        m = QtGui.QStandardItemModel()
        for a in self.accounts:
            it = QtGui.QStandardItem(f"{a['code']} — {a['name']}")
            it.setData(a["id"], QtCore.Qt.UserRole)
            m.appendRow(it)
        self._acc_model = m
        self._acc_count = len(self.accounts)
        return m

    def _sync_row_models(self):
        """يحدّث نموذج كل قائمة حسابات قائمة بعد تغيّر الشجرة."""
        try:
            m = self._account_model()
            for r in range(self.lines.rowCount()):
                w = self.lines.cellWidget(r, 0)
                if w is not None and hasattr(w, "setModel"):
                    cur = w.currentData()
                    w.setModel(m)
                    if cur is not None:
                        i = w.findData(cur)
                        if i >= 0:
                            w.setCurrentIndex(i)
        except Exception:
            pass

    def _load_log(self):
        """يملأ سجل القيود — عند إظهاره فقط."""
        try:
            with db() as conn:
                rows = [(e["id"], e["entry_date"], e["description"],
                         operations.table_ar(e["source_table"]),
                         e["gd"], e["cd"],
                         e["created_by"] or "—",
                         "محذوف" if e["is_deleted"] else "ساري")
                        for e in journal.list_entries(conn)]
            fill(self.entries,
                 ["رقم", "التاريخ", "البيان", "المصدر", "مدين ذهب",
                  "مدين نقد", "المستخدم", "الحالة"], rows)
        except Exception:
            pass

    def toggle_log(self):
        """يُظهر سجل القيود أو يُخفيه."""
        try:
            vis = not self._log_box.isVisible()
            self._log_box.setVisible(vis)
            if vis:
                self._load_log()
            self.btn_log.setText("إخفاء سجل القيود" if vis
                                 else "إظهار سجل القيود")
        except Exception:
            pass

    # ---- عيار الذهب المُدخل (5.12.59) ----
    def cur_karat(self):
        try:
            return int(self.karat.currentData() or kv.active())
        except (TypeError, ValueError):
            return kv.active()

    def _set_karat(self, k):
        i = self.karat.findData(int(k or kv.active()))
        self.karat.setCurrentIndex(i if i >= 0 else 0)

    def _karat_changed(self, *_):
        k = self.cur_karat()
        self.lines.setHorizontalHeaderLabels(_cols(k))
        kf = kv.active()
        self.karat_hint.setText(
            "" if k == kf else
            f"اكتب الأوزان بعيار {k} كما هي — تُرحَّل للحسابات بمكافئ عيار"
            f" {kf} (الوزن × {k} ÷ {kf})، ويُحفظ العيار مع القيد ويُطبع.")
        self.recalc()

    def add_row(self):
        r = self.lines.rowCount()
        self.lines.insertRow(r)
        acc = search_combo("اكتب رقم الحساب أو اسمه…")
        acc.setModel(self._account_model())
        acc.clear_selection()
        self.lines.setCellWidget(r, 0, acc)
        for col in (1, 2):
            s = wspin()
            s.valueChanged.connect(self.recalc)
            self.lines.setCellWidget(r, col, s)
        for col in (3, 4):
            s = mspin()
            s.valueChanged.connect(self.recalc)
            self.lines.setCellWidget(r, col, s)
        self.lines.setRowHeight(r, 42)
        # Enter: ينتقل بين خانات السطر، وفي آخر خانة يضيف سطراً جديداً
        # ويضع المؤشر في أول خانة فيه
        widgets = [self.lines.cellWidget(r, c) for c in range(len(COLS))]
        enter_chain(self, widgets, self._enter_new_row)
        return r

    def _enter_new_row(self):
        self.add_row()
        w = self.lines.cellWidget(self.lines.rowCount() - 1, 0)
        if w is not None:
            w.setFocus()

    def remove_row(self):
        r = self.lines.currentRow()
        if r >= 0:
            self.lines.removeRow(r)
            self.recalc()

    def collect(self, with_entered=False):
        out, entered = [], []
        k = self.cur_karat()
        for r in range(self.lines.rowCount()):
            vals = [self.lines.cellWidget(r, c).value() for c in (1, 2, 3, 4)]
            if not any(vals):
                continue
            # الحد الفاصل: الذهب يُدخل بعيار القيد (عيار المصنع
            # افتراضاً) ويُقيَّد بمكافئ 18 — وحدة الدفتر الواحدة
            acc = self.lines.cellWidget(r, 0)
            was = acc.property("was") or {}
            gold = [kv.store(v, k) for v in vals[:2]]
            for i in (0, 1):
                # 5.12.144: وزنٌ لم يُمسّ يبقى كما في دفتره تماماً — لا
                # يتغيّر جزءٌ من الألف بتحويل العيار ذهاباً وإياباً
                if was and was["k"] == k and \
                        abs(vals[i] - was["shown"][i]) < 0.0005:
                    gold[i] = was["gold"][i]
            out.append({
                "account_id": acc.currentData(),
                "gold_debit": gold[0], "gold_credit": gold[1],
                "cash_debit": vals[2], "cash_credit": vals[3],
                "line_desc": (was["desc"] if was and was["acc"]
                              == acc.currentData() else "")})
            entered.append((round(vals[0], 3), round(vals[1], 3)))
        out = journal.settle_karat_residual(out, entered)
        return (out, entered) if with_entered else out

    def recalc(self):
        lines, entered = self.collect(with_entered=True)
        gd = sum(l["gold_debit"] for l in lines)
        gc = sum(l["gold_credit"] for l in lines)
        cd = sum(l["cash_debit"] for l in lines)
        cc = sum(l["cash_credit"] for l in lines)
        ok = abs(gd - gc) < 0.011 and abs(cd - cc) < 0.011 and lines
        state = "متوازن ✔" if ok else "غير متوازن ✘"
        k, kf = self.cur_karat(), kv.active()
        ed = sum(e[0] for e in entered)
        ec = sum(e[1] for e in entered)
        gold = (f"ذهب {k}: {_nf.f2(ed, sep=False)} / "
                f"{_nf.f2(ec, sep=False)}")
        if k != kf:
            # المكافئ الذي يدخل الحسابات فعلاً — بعيار المصنع
            gold += (f" (= {_nf.f2(kv.g(gd), sep=False)} / "
                     f"{_nf.f2(kv.g(gc), sep=False)} عيار {kf})")
        self.totals.setText(
            f"{gold} | نقد: {_nf.f2(cd)} / {_nf.f2(cc)} — {state}")
        self.totals.setStyleSheet(
            "color:#0F5A24;font-weight:bold" if ok
            else "color:#9A1414;font-weight:bold")

    def post(self):
        try:
            # التحقق من حياة القيد **قبل** فتح المعاملة — لا داخلها
            self.verify_edit_target()
            if self._entry_name and not self.is_editing:
                raise ValueError(f"«{self._entry_name}» حُذفت بعد فتحها —"
                                 " اضغط «إلغاء التعديل» أو أغلق الشاشة.")
            lines = self.collect()
            validate_lines(lines)
            # التأكيد هنا عند الترحيل (كان خطأً عند عرض أسطر قيد) — ومعه
            # تنبيه التاريخ إن خالف تاريخ النظام (5.2.7)
            k = self.cur_karat()
            ktxt = ""
            if k != kv.active() and any(l["gold_debit"] or l["gold_credit"]
                                        for l in lines):
                gd = sum(l["gold_debit"] for l in lines)
                ktxt = (f"\nالذهب: {_nf.f2(gold_math.from_base_karat(gd, k))}"
                        f" جم عيار {k} = {_nf.f2(kv.g(gd))} جم عيار"
                        f" {kv.active()} (المكافئ المرحَّل)")
            if not confirm_post(self, (f"تعديل {self._entry_name}"
                                       if self._entry_name else "قيد يومية")
                                      + f"\nالبيان: {self.desc.text()}"
                                      f"\nالتاريخ: {dstr(self.date)}" + ktxt,
                                self.date):
                return
            with db() as conn:
                if self.is_editing and self._entry_name:
                    # 5.12.144: قيدٌ من عمليةٍ أخرى — في مكانه بمصدره
                    eid = entry_edit.save(
                        conn, self.editing_entry_id, dstr(self.date), lines,
                        self.desc.text(), self.user["username"],
                        karat=k)["entry_id"]
                elif self.is_editing:
                    # 5.7.0: القيد المعدَّل يبقى برقمه — لا رقم محذوف
                    eid = editing.repost_manual(
                        conn, self.editing_entry_id, dstr(self.date),
                        self.desc.text(), lines, self.user["username"],
                        karat=k)
                else:
                    eid = journal.manual_entry(conn, dstr(self.date),
                                               self.desc.text(), lines,
                                               self.user["username"],
                                               karat=k)
            was_editing = bool(self.is_editing)
            posted(self, (f"حُفظ تعديل «{self._entry_name}» برقمه"
                          if was_editing and self._entry_name else
                          f"تم ترحيل القيد رقم {eid}"
                          + (" بديلاً عن القيد السابق بعد عكسه"
                             if was_editing else "")), "manual", eid,
                   editing=was_editing)
            self.end_edit()
            self.lines.setRowCount(0)
            self.desc.clear()
            # العيار يعود لعيار المصنع: قيدٌ تالٍ لا يرث عياراً سهواً
            self._set_karat(kv.active())
            self.recalc()
            self._drop_draft()
            self.refresh()
        except Exception as e:
            err(self, e)

    # ── المسوّدة (5.0): قيدٌ نصف مكتوب يبقى بعد انقطاع الكهرباء ──
    def draft_state(self):
        if getattr(self, "editing_entry_id", None):
            return None
        rows = []
        for r in range(self.lines.rowCount()):
            acc = self.lines.cellWidget(r, 0)
            vals = [self.lines.cellWidget(r, c).value() for c in (1, 2, 3, 4)]
            aid = acc.currentData() if acc is not None else None
            if aid is None and not any(vals):
                continue
            rows.append({"account_id": aid, "vals": vals})
        if not rows:
            return None
        return {"date": dstr(self.date), "desc": self.desc.text().strip(),
                "karat": kv.active(), "entry_karat": self.cur_karat(),
                "rows": rows}

    def apply_draft(self, d):
        if not d or not d.get("rows"):
            return False
        # أوزان الذهب محفوظة بعيار العرض وقت حفظها — لا تُستعاد بغيره
        if int(d.get("karat") or kv.active()) != kv.active():
            return False
        self.lines.setRowCount(0)
        # الأوزان محفوظة بعيار القيد الذي كُتبت به
        self._set_karat(d.get("entry_karat") or kv.active())
        for ln in d["rows"]:
            r = self.add_row()
            acc = self.lines.cellWidget(r, 0)
            i = acc.findData(ln.get("account_id"))
            if i >= 0:
                acc.setCurrentIndex(i)
            for col, v in zip((1, 2, 3, 4), ln.get("vals") or ()):
                self.lines.cellWidget(r, col).setValue(float(v or 0))
        while self.lines.rowCount() < 2:
            self.add_row()
        if d.get("date"):
            self.date.setDate(QtCore.QDate.fromString(d["date"],
                                                      "yyyy-MM-dd"))
        self.desc.setText(d.get("desc") or "")
        self.recalc()
        return True

    def _restore_draft(self):
        if getattr(self, "_draft_done", False):
            return
        self._draft_done = True
        try:
            if self.apply_draft(drafts.load(DRAFT_KEY,
                                            self.user.get("username"))):
                kit.notify(self, "↩ استُعيد قيدٌ لم يُرحَّل بعد", "info")
        except Exception:
            pass
        keep_draft(self, DRAFT_KEY, self.user.get("username"))

    def _drop_draft(self):
        drafts.clear(DRAFT_KEY, self.user.get("username"))
        k = getattr(self, "_draft_keeper", None)
        if k is not None:
            k.cleared()

    def on_close(self):
        """يُستدعى من `LazyScreen.release` عند مغادرة الشاشة."""
        try:
            drafts.save(DRAFT_KEY, self.user.get("username"),
                        self.draft_state())
        except Exception:
            pass

    # ---- سجل القيود ----
    def view_entry(self):
        r = self.entries.currentRow()
        if r >= 0 and cell(self.entries, r, 0):
            EntryLinesDialog(self, int(cell(self.entries, r, 0))).exec_()

    def delete_entry(self):
        r = self.entries.currentRow()
        if r < 0:
            return
        eid = cell(self.entries, r, 0)
        from models import doc_delete
        try:
            if not ask(self, doc_delete.confirm_text(int(eid))):
                return
            info(self, doc_delete.delete_document(int(eid),
                                                  self.user["username"]))
            self.refresh()
        except Exception as e:
            err(self, e)

    def load_entry(self, entry_id):
        """5.12.144: قيدُ عمليةٍ لا شاشة إدخالٍ لها (رصيد افتتاحي · تصفير
        كسور · جرد · استحقاق …) — يُعدَّل هنا ويُحفظ في مكانه برقمه."""
        self.load_document(entry_id)

    def _name_entry(self, name):
        """اسم القيد المفتوح في شريط التعديل وزرّ الحفظ (وفارغٌ لليدوي)."""
        self._entry_name = name
        self._edit_label = f"«{name}»" if name else "القيد"
        self.edit_banner.setText(
            f"✎ تعديل «{name}»: عدّل التاريخ أو البيان أو الحسابات أو المبالغ"
            " — يُحفظ في مكانه برقمه ووقته." if name else self._banner_text)

    def load_document(self, source_id):
        """يفتح قيداً قائماً للتعديل بكل أسطره — يدوياً أو من عمليةٍ أخرى."""
        try:
            with db() as conn:
                self.accounts = list_postable(conn)
                doc = editing.load_document(conn, "manual", source_id)
                if not doc:
                    raise ValueError("القيد غير موجود")
                e, lines = doc["entry"], doc["lines"]
                k = journal.entry_karat(conn, e["id"]) or kv.active()
                own = (e["source_table"] or "manual") == "manual"
                name = "" if own else entry_edit.label_of(conn, e)
                # حسابٌ في القيد ليس في القائمة (جُمّد أو صار رئيسياً بعده):
                # يُضاف فيُرى سطره — لا يُفتح فارغاً فيضيع حسابه
                have = {a["id"] for a in self.accounts}
                lost = {ln["account_id"] for ln in lines} - have
                if lost:
                    self.accounts = [dict(a) for a in self.accounts] + [
                        dict(a) for a in conn.execute(
                            "SELECT * FROM accounts WHERE id IN"
                            f" ({','.join('?' * len(lost))})", sorted(lost))]
            if e["is_deleted"]:
                raise ValueError("القيد محذوف — لا يمكن تعديله")
            self._acc_model = None
            self._name_entry(name)
            self.date.setDate(QtCore.QDate.fromString(e["entry_date"],
                                                      "yyyy-MM-dd"))
            # بيانُ القيد اليدوي وصفُه — وغيره ما كتبه المستخدم وحده
            self.desc.setText((e["description"] if own else e["user_note"])
                              or "")
            self._set_karat(k)
            self.lines.setRowCount(0)
            for ln in lines:
                r = self.add_row()
                acc = self.lines.cellWidget(r, 0)
                i = acc.findData(ln["account_id"])
                if i >= 0:
                    acc.setCurrentIndex(i)
                for col, key in ((1, "gold_debit"), (2, "gold_credit"),
                                (3, "cash_debit"), (4, "cash_credit")):
                    val = ln[key] or 0
                    if col in (1, 2):      # الذهب بعيار القيد كما أُدخل
                        val = kv.g(val, k)
                    self.lines.cellWidget(r, col).setValue(val)
                acc.setProperty("was", {
                    "k": k, "acc": ln["account_id"],
                    "desc": ln["line_desc"] or "",
                    "gold": [ln["gold_debit"] or 0, ln["gold_credit"] or 0],
                    "shown": [self.lines.cellWidget(r, c).value()
                              for c in (1, 2)]})
            self.begin_edit(e["id"], e["id"])
            self.recalc()
        except Exception as ex:
            err(self, ex)

    def on_edit_cancelled(self):
        self._name_entry("")
        self.lines.setRowCount(0)
        self.desc.clear()
        self._set_karat(kv.active())
        self.add_row()
        self.add_row()
        self.recalc()

    def refresh(self):
        # لا نُعيد بناء النموذج أثناء وضع التعديل: القيد محمَّل
        # وأسطره مربوطة، وإعادة البناء تمسح ما حُمِّل.
        if getattr(self, "editing_entry_id", None):
            return
        with db() as conn:
            self.accounts = list_postable(conn)
        # النموذج يُعاد بناؤه مرة واحدة عند تغيّر الشجرة
        self._acc_model = None
        self._sync_row_models()
        # السجل لا يُبنى إلا إن كان ظاهراً — يوفّر بناء مئات الصفوف
        if getattr(self, "_log_box", None) is not None \
                and self._log_box.isVisible():
            self._load_log()
        if self.lines.rowCount() == 0:
            self.add_row()
            self.add_row()
        self.recalc()
        self._restore_draft()
