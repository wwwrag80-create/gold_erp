# -*- coding: utf-8 -*-
"""شاشة تسوية فواقد الورشة — عمليات خزينة التصنيع (4.77 · 5.11.8).

كل عمليةٍ طرفُها خزينة التصنيع — بمسمّيات شاشة صرف الذهب وقبضه:

    قبض (خرج من الخزينة — الفاقد):  مدين حـ/ <الحساب>  ·  دائن حـ/ خزينة التصنيع
    صرف (دخل إلى الخزينة):           مدين حـ/ خزينة التصنيع  ·  دائن حـ/ <الحساب>

والوزن يُكتب بعياره، ويظهر مكافئه بعيار النظام قبل الترحيل.

الحساب أيُّ حسابٍ من الدليل بالبحث، و«+ إضافة حساب» يُنشئ جديداً تحت
«فواقد الورشة»،
ولكل عمليةٍ سندُها المطبوع (سند صرف · سند قبض) من الجدول بنقرةٍ مزدوجة.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

from database.database import db
from services import karat_view as kv
from models import workshop_losses as wl
from services.accounting_engine import balance_by_code
from ui.widgets.common import (ask, big_label, confirm_post, date_edit, dstr,
                               err, fill, info, make_table, posted,
                               reload_combo, search_combo, title_label, wspin)
from services import numfmt as _nf
from ui.widgets.common import guard_click
from ui.widgets.edit_mode import EditModeMixin

KIND_ITEMS = (("payment", "قبض — يخرج الذهب من خزينة التصنيع (فاقد)"),
              ("receipt", "صرف — يدخل الذهب إلى خزينة التصنيع"))
KARATS = (18, 21, 22, 24)


class WorkshopLossesScreen(EditModeMixin, QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.types = []
        self.rows = []

        # ── العملية ──
        self.kind = kit.ComboBox()
        for k, label in KIND_ITEMS:
            self.kind.addItem(label, k)
        self.kind.setMinimumWidth(260)
        self.kind.currentIndexChanged.connect(self._preview)
        self.date = date_edit()
        self.doc_no = kit.LineEdit()
        self.doc_no.setPlaceholderText("يُولَّد تلقائياً")
        self.doc_no.setMaximumWidth(140)

        # ── الحساب: أي حسابٍ من الدليل بالبحث (4.78) ──
        self.account = search_combo("اكتب رقم الحساب أو اسمه…")
        self.account.setMinimumWidth(300)
        self.account.currentIndexChanged.connect(self._preview)
        btn_add_acc = kit.PushButton("➕ إضافة حساب")
        btn_add_acc.setToolTip(
            "يُنشئ حساباً جديداً تحت «فواقد الورشة» في الدليل تلقائياً")
        btn_add_acc.clicked.connect(self.new_account)
        self.weight = wspin()
        self.weight.valueChanged.connect(self._preview)
        # 5.11.8: الوزن بعياره — والمكافئ بعيار النظام يظهر بجانبه
        self.karat = kit.ComboBox()
        for k in KARATS:
            self.karat.addItem(f"عيار {k}", k)
        i = self.karat.findData(int(kv.active()))
        self.karat.setCurrentIndex(max(i, 0))
        self.karat.setMaximumWidth(110)
        self.karat.currentIndexChanged.connect(self._preview)
        self.eq = QtWidgets.QLabel()
        self.eq.setObjectName("cardSub")
        self.desc = kit.LineEdit()
        self.desc.setPlaceholderText("البيان (اختياري)")

        self.btn_post = kit.PushButton("📥 ترحيل القبض")
        self.btn_post.setObjectName("homeBtn")
        self.btn_post.clicked.connect(self.save)
        self.init_edit_mode(self.btn_post, "السند")

        r1 = QtWidgets.QHBoxLayout()
        r1.addWidget(QtWidgets.QLabel("العملية:"))
        r1.addWidget(self.kind, 0)
        r1.addWidget(QtWidgets.QLabel("التاريخ:"))
        r1.addWidget(self.date, 0)
        r1.addWidget(QtWidgets.QLabel("رقم السند:"))
        r1.addWidget(self.doc_no, 0)
        r1.addStretch(1)

        r2 = QtWidgets.QHBoxLayout()
        r2.addWidget(QtWidgets.QLabel("الحساب:"))
        r2.addWidget(self.account, 0)
        r2.addWidget(btn_add_acc)
        r2.addWidget(QtWidgets.QLabel("الوزن:"))
        r2.addWidget(self.weight, 0)
        r2.addWidget(self.karat, 0)
        r2.addWidget(self.eq, 0)
        r2.addStretch(1)

        r3 = QtWidgets.QHBoxLayout()
        r3.addWidget(QtWidgets.QLabel("البيان:"))
        r3.addWidget(self.desc, 1)
        r3.addWidget(self.btn_post)
        r3.addWidget(self.btn_cancel_edit)

        # القيد قبل ترحيله — يتبع العملية والحساب والوزن
        self.effect = QtWidgets.QLabel()
        self.effect.setObjectName("cardSub")

        form = QtWidgets.QFrame()
        form.setObjectName("card")
        fl = QtWidgets.QVBoxLayout(form)
        fl.addLayout(r1)
        fl.addLayout(r2)
        fl.addLayout(r3)
        fl.addWidget(self.effect)
        fl.addWidget(self.edit_banner)

        self.treasury = big_label()
        self.table = make_table()
        self.table.doubleClicked.connect(guard_click(lambda *_: self.print_selected()))
        self.totals = big_label()

        btn_refresh = kit.PushButton("↻ تحديث")
        btn_refresh.clicked.connect(self.refresh)
        btn_doc = kit.PushButton("🖨 طباعة السند المحدد")
        btn_doc.setToolTip("قالب السند: سند قبض أو سند صرف — خزينة التصنيع"
                           " (أو نقرة مزدوجة على السطر)")
        btn_doc.clicked.connect(self.print_selected)
        btn_edit = kit.PushButton("✎ تعديل السند المحدد")
        btn_edit.setToolTip("يفتح السند أعلى الشاشة بكل بياناته — ويُحفظ"
                            " برقمه ووقته")
        btn_edit.clicked.connect(self.edit_selected)
        btn_print = kit.PushButton("🖨 طباعة السجل")
        btn_print.clicked.connect(self.print_log)
        btn_del = kit.PushButton("🗑 حذف السند المحدد")
        btn_del.setObjectName("ghost")
        btn_del.setToolTip("يحذف السند ويعكس أثره المحاسبي معاً")
        btn_del.clicked.connect(self.delete_selected)
        row = QtWidgets.QHBoxLayout()
        for b in (btn_refresh, btn_edit, btn_doc, btn_print, btn_del):
            row.addWidget(b)
        row.addStretch(1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("تسوية فواقد الورشة — عمليات خزينة التصنيع"))
        lay.addWidget(self.treasury)
        lay.addWidget(form)
        lay.addLayout(row)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.totals)
        self.refresh()

    # ══════════ العرض ══════════
    def _kind(self):
        return self.kind.currentData() or "payment"

    def _k(self):
        return int(self.karat.currentData() or kv.active())

    def _w18(self):
        """الوزن المكتوب بعياره ← مكافئ 18 للقيد."""
        from services.gold_math import to_base_karat
        return to_base_karat(float(self.weight.value() or 0), self._k())

    def _preview(self, *_):
        out = self._kind() == "payment"          # قبض: يخرج من الخزينة
        # `_save_text` نصُّ الزرّ خارج التعديل (وفي التعديل نصُّه للتعديل)
        self._save_text = "📥 ترحيل القبض" if out else "📤 ترحيل الصرف"
        if self.editing_entry_id is None:
            self.btn_post.setText(self._save_text)
        acc = self.account.currentText().split("—")[-1].strip() or "الحساب"
        w = float(self.weight.value() or 0)
        eq = kv.g(self._w18())
        self.eq.setText(f"= المكافئ {_nf.f2(eq)} {kv.unit()}" if w else
                        f"المكافئ بعيار النظام ({kv.unit()})")
        amt = (f"{_nf.f2(w)} جم عيار {self._k()} (مكافئ {_nf.f2(eq)}"
               f" {kv.unit()})" if w else "بالوزن")
        if out:
            self.effect.setText(
                f"القيد:  مدين حـ/ {acc}  ·  دائن حـ/ خزينة التصنيع  — {amt}"
                "   (قبض: الذهب يخرج من الخزينة)")
        else:
            self.effect.setText(
                f"القيد:  مدين حـ/ خزينة التصنيع  ·  دائن حـ/ {acc}  — {amt}"
                "   (صرف: الذهب يدخل إلى الخزينة)")

    def refresh(self):
        try:
            with db() as conn:
                # مزامنة: سندات حُذف قيدها من مكان آخر تُخفى هنا أيضاً
                wl.purge_orphans(conn, self.user["username"])
                self.types = wl.accounts(conn)
                rows = wl.list_losses(conn)
                g, _c = balance_by_code(conn, "1100")
                self.doc_no.setPlaceholderText(wl.next_doc_no(conn))
            reload_combo(self.account, self.types,
                         lambda t: f"{t['code']} — {t['name']}")
            self.treasury.setText(
                f"رصيد خزينة التصنيع: {_nf.f2(kv.g(g))} جم {kv.label()}")
            self.rows = rows
            def actual(r):
                return (f"{_nf.f2(r['actual_weight'])}"
                        if r.get("actual_weight") is not None else "—")
            fill(self.table,
                 ["رقم السند", "التاريخ", "العملية", "الحساب",
                  "الوزن", "العيار", f"المكافئ ({kv.unit()})", "البيان"],
                 [(r["doc_no"] or "—", r["loss_date"],
                   wl.KINDS.get(r.get("kind") or "payment", "قبض"),
                   r["acc_name"], actual(r),
                   str(r.get("karat") or "—"),
                   f"{_nf.f2(kv.g(r['weight']))}",
                   r["description"] or "")
                  for r in rows])
            red, green = QtGui.QColor("#9A1414"), QtGui.QColor("#1E6B33")
            for i, r in enumerate(rows):
                it = self.table.item(i, 2)
                if it is not None:
                    it.setForeground(green if r.get("kind") == "receipt"
                                     else red)
            out = sum(float(r["weight"] or 0) for r in rows
                      if (r.get("kind") or "payment") == "payment")
            inn = sum(float(r["weight"] or 0) for r in rows
                      if r.get("kind") == "receipt")
            u = kv.unit()
            self.totals.setText(
                f"{len(rows)} عملية   |   قبض (خرج من الخزينة) "
                f"{_nf.f2(kv.g(out))} {u}   ·   صرف (دخل الخزينة) "
                f"{_nf.f2(kv.g(inn))} {u}   ·   صافي الفاقد "
                f"{_nf.f2(kv.g(out - inn))} {u}")
            self._preview()
        except Exception as e:
            err(self, e)

    # ══════════ الإجراءات ══════════
    def _selected(self):
        i = self.table.currentRow()
        if not (0 <= i < len(self.rows)):
            raise ValueError("اختر سنداً من الجدول")
        return self.rows[i]

    def new_account(self):
        try:
            name, ok = QtWidgets.QInputDialog.getText(
                self, "إضافة حساب",
                "اسم الحساب:\n(سيُنشأ تحت «فواقد الورشة» في الدليل)")
            if not ok or not name.strip():
                return
            with db() as conn:
                r = wl.add_loss_type(conn, name.strip(),
                                     self.user["username"])
            info(self, f"أُنشئ الحساب «{r['name']}»\n"
                       f"رقمه في الدليل: {r['code']}")
            self.refresh()
            i = self.account.findData(r["id"])
            if i >= 0:
                self.account.setCurrentIndex(i)
        except Exception as e:
            err(self, e)

    # الاسم القديم للزرّ — تبقى الشاشات والاختبارات التي تناديه تعمل
    new_type = new_account

    # ══════════ التعديل (5.12.144) ══════════
    def edit_selected(self):
        try:
            self.load_document(self._selected()["id"])
        except Exception as e:
            err(self, e)

    def load_document(self, source_id):
        """يفتح سنداً قائماً للتعديل — من الجدول أو من كشف الحساب."""
        try:
            with db(readonly=True) as conn:
                r = wl.get_loss(conn, source_id)
                types = wl.accounts(conn)
                if r and r["account_id"] not in {t["id"] for t in types}:
                    a = conn.execute("SELECT * FROM accounts WHERE id=?",
                                     (r["account_id"],)).fetchone()
                    types = types + ([dict(a)] if a else [])
            if not r or r["is_deleted"] or not r["entry_id"]:
                raise ValueError("السند غير موجود أو محذوف — اضغط «تحديث»")
            self.types = types
            reload_combo(self.account, types,
                         lambda t: f"{t['code']} — {t['name']}")
            self.kind.setCurrentIndex(
                max(self.kind.findData(r["kind"] or "payment"), 0))
            self.account.setCurrentIndex(
                self.account.findData(r["account_id"]))
            # سندٌ قديم بلا عيار: وزنه بمكافئ 18 كما قُيّد
            k = int(r["karat"] or 18)
            w = r["actual_weight"] if r["actual_weight"] is not None \
                else r["weight"]
            i = self.karat.findData(k)
            if i < 0:
                self.karat.addItem(f"عيار {k}", k)
                i = self.karat.findData(k)
            self.karat.setCurrentIndex(i)
            self.weight.setValue(float(w or 0))
            self.date.setDate(QtCore.QDate.fromString(
                str(r["loss_date"])[:10], "yyyy-MM-dd"))
            self.doc_no.setText(r["doc_no"] or "")
            self.desc.setText(r["description"] or "")
            self.begin_edit(r["entry_id"], r["id"])
            self._preview()
        except Exception as e:
            err(self, e)

    def on_edit_cancelled(self):
        self.weight.setValue(0)
        self.desc.clear()
        self.doc_no.clear()
        self.karat.setCurrentIndex(
            max(self.karat.findData(int(kv.active())), 0))
        self._preview()

    def save(self):
        try:
            self.verify_edit_target()
            aid = self.account.currentData()
            if aid is None:
                raise ValueError("اختر الحساب")
            w = float(self.weight.value() or 0)
            if w <= 0:
                raise ValueError("أدخل الوزن")
            kind = self._kind()
            acc = self.account.currentText().split("—")[-1].strip()
            out = kind == "payment"
            k = self._k()
            eq = kv.g(self._w18())
            if not confirm_post(
                    self, ("تعديل: " if self.is_editing else "")
                          + f"فواقد الورشة — {'سند قبض' if out else 'سند صرف'}"
                          f" — خزينة التصنيع\n\n"
                          f"الحساب: {acc}\n"
                          f"الوزن: {_nf.f2(w)} جم عيار {k}\n"
                          f"المكافئ: {_nf.f2(eq)} {kv.unit()}\n"
                          f"التاريخ: {dstr(self.date)}\n\n"
                          + (f"مدين  حـ/ {acc}\nدائن  حـ/ خزينة التصنيع"
                             if out else
                             f"مدين  حـ/ خزينة التصنيع\nدائن  حـ/ {acc}")):
                return
            no = self.doc_no.text().strip() or None
            was_editing = bool(self.is_editing)
            with db() as conn:
                if was_editing:
                    r = wl.update_loss(
                        conn, self.editing_source_id, aid, dstr(self.date),
                        self.user["username"], self.desc.text().strip(),
                        doc_no=no, kind=kind, karat=k, actual_weight=w)
                else:
                    r = wl.create_loss(
                        conn, aid, None, dstr(self.date),
                        self.user["username"], self.desc.text().strip(),
                        doc_no=no, kind=kind, karat=k, actual_weight=w)
            posted(self, f"{'عُدّل' if was_editing else 'رُحّل'}"
                         f" {'القبض' if out else 'الصرف'} {r['doc_no']}"
                         f" — {r['account']}: {_nf.f2(w)} جم عيار {k}"
                         f" (مكافئ {_nf.f2(kv.g(r['weight']))} {kv.unit()})",
                   "workshop_losses", r["id"], editing=was_editing)
            self.end_edit()
            self.weight.setValue(0)
            self.desc.clear()
            self.doc_no.clear()
            self.refresh()
        except Exception as e:
            err(self, e)

    def delete_selected(self):
        """يحذف السند المحدد ويعكس قيده في معاملة واحدة."""
        try:
            r = self._selected()
            pay = (r.get("kind") or "payment") == "payment"
            if not ask(self,
                       f"حذف {'سند القبض' if pay else 'سند الصرف'} "
                       f"{r['doc_no']}؟\n\n"
                       f"الحساب: {r['acc_name']}\n"
                       f"الوزن: {_nf.f2(kv.g(r['weight']))} {kv.unit()}\n\n"
                       + ("سيُعكس القيد فيعود الوزن لخزينة التصنيع.\n"
                          if pay else
                          "سيُعكس القيد فيخرج الوزن من خزينة التصنيع.\n")
                       + "لا يمكن التراجع."):
                return
            with db() as conn:
                d = wl.delete_loss(conn, r["id"], self.user["username"])
            info(self, f"حُذف السند {d['doc_no']} وعُكس أثره على "
                       f"خزينة التصنيع.")
            self.refresh()
        except Exception as e:
            err(self, e)

    def print_selected(self):
        try:
            r = self._selected()
            from services import print_manager
            print_manager.preview_document(self, "workshop_losses", r["id"])
        except Exception as e:
            err(self, e)

    def print_log(self):
        try:
            from services import print_manager
            print_manager.preview_document(self, "workshop_losses_log", 0)
        except Exception as e:
            err(self, e)
