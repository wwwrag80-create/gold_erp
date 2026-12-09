# -*- coding: utf-8 -*-
"""شاشة التسكير (5.12.38) — قسمان، كلٌّ منهما يمسّ ميزاناً واحداً:

* **🟡 تسكير ذهب**: ينقص رصيد الذهب للجهة بالوزن المكافئ، والرصيد النقدي
  كما هو. سعر الذهب اختياري (يُفعَّل بعلامة) ويُحفظ ويُطبع للعلم.
* **💵 تسكير نقداً**: يُخصم من الأجور/الرصيد النقدي (الوزن × سعر الجرام)،
  ورصيد الذهب كما هو.

في القسمين: الوزن + العيار ← الوزن المكافئ بعيار المصنع. والتعديل من أي
كشف يفتح العملية في قسمها ويحفظها برقمها نفسه.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import gold_math
from services import karat_view as kv
from models import editing, entities, fixing
from ui.widgets.common import (confirm_post, big_label, date_edit, dstr,
                               enter_chain, err, info, mspin, reload_combo,
                               search_combo, title_label, wspin)

from ui.widgets.edit_mode import EditModeMixin
from services import numfmt as _nf


def _karat_box():
    cb = kit.ComboBox()
    for k in fixing.KARATS:
        cb.addItem(f"عيار {k}", k)
    i = cb.findData(kv.active())
    cb.setCurrentIndex(i if i >= 0 else 0)
    return cb


class _Section:
    """حقول قسمٍ واحد: الوزن · العيار · المكافئ · السعر · المبلغ · الزر."""

    def __init__(self, kind, title, hint, button, price_optional):
        self.kind = kind
        self.box = QtWidgets.QGroupBox(title)
        self.box.setObjectName(f"fixing_{kind}")
        self.weight = wspin()
        self.karat = _karat_box()
        self.equiv = QtWidgets.QLabel("")
        self.equiv.setObjectName("cardSub")
        self.use_price = kit.CheckBox("تفعيل سعر الذهب (للعلم — لا أثر نقدي)") \
            if price_optional else None
        self.price = mspin()
        self.amount = big_label("")
        self.btn = kit.PushButton(button)
        # عملية قديمة «ذهب ونقد معاً» تُعدَّل كما رُحِّلت (أو تُفصل بإلغاء العلامة)
        self.legacy_both = kit.CheckBox(
            "مع خصم القيمة نقداً — كما رُحِّلت هذه العملية القديمة")
        self.legacy_both.setVisible(False)
        self.legacy = False          # عملية قديمة مفتوحة للتعديل
        form = QtWidgets.QFormLayout()
        form.addRow("الوزن:", self.weight)
        form.addRow("العيار:", self.karat)
        form.addRow("الوزن المكافئ:", self.equiv)
        if self.use_price is not None:
            form.addRow(self.use_price)
        form.addRow(f"سعر جرام عيار {kv.active()} (ريال):", self.price)
        form.addRow(self.amount)
        form.addRow(self.legacy_both)
        lay = QtWidgets.QVBoxLayout(self.box)
        h = QtWidgets.QLabel(hint)
        h.setWordWrap(True)
        h.setObjectName("cardSub")
        lay.addWidget(h)
        lay.addLayout(form)
        lay.addWidget(self.btn)
        self.weight.valueChanged.connect(self.recalc)
        self.price.valueChanged.connect(self.recalc)
        self.karat.currentIndexChanged.connect(self.recalc)
        if self.use_price is not None:
            self.use_price.stateChanged.connect(self.toggle_price)
            self.toggle_price()
        self.recalc()

    # ── القيم ──
    def price_on(self):
        return self.use_price is None or self.use_price.isChecked()

    def toggle_price(self):
        on = self.price_on()
        self.price.setEnabled(on)
        if not on:
            self.price.setValue(0)
        self.recalc()

    def karat_value(self):
        return int(self.karat.currentData() or kv.active())

    def weight18(self):
        """الوزن المكافئ بعيار 18 (وحدة القيد)."""
        return gold_math.to_base_karat(float(self.weight.value() or 0),
                                       self.karat_value())

    def price18(self):
        return kv.rate_store(self.price.value()) if self.price_on() else 0.0

    def amount_value(self):
        # كالقيد تماماً: من الوزن كما أُدخل بعياره، لا من المكافئ المقرَّب
        exact = float(self.weight.value() or 0) * self.karat_value() / 18.0
        return round(exact * self.price18(), 2)

    def recalc(self):
        eq = kv.g(self.weight18())
        self.equiv.setText(f"{_nf.f2(eq)} جم بعيار {kv.active()}")
        amt = self.amount_value()
        if self.kind == "cash":
            self.amount.setText(f"يُخصم من الأجور/الرصيد النقدي: "
                                f"{_nf.f2(amt)} ريال")
        elif self.price_on() and amt > 0:
            extra = (" — ويُخصم نقداً" if self.legacy
                     and self.legacy_both.isChecked() else " (للعلم فقط)")
            self.amount.setText(f"القيمة: {_nf.f2(amt)} ريال{extra}")
        else:
            self.amount.setText("بلا سعر — ينقص رصيد الذهب فقط")

    def kind_to_post(self):
        if self.kind == "gold" and self.legacy and self.legacy_both.isChecked():
            return "both"
        return self.kind

    def set_legacy(self, on):
        self.legacy = bool(on)
        self.legacy_both.setVisible(self.legacy)
        self.legacy_both.setChecked(self.legacy)
        self.recalc()

    def clear(self):
        self.weight.setValue(0)
        self.legacy = False
        self.legacy_both.setChecked(False)
        self.legacy_both.setVisible(False)
        self.recalc()


class FixingScreen(EditModeMixin, QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user

        self.customer = search_combo("اكتب اسم الجهة…")
        self.customer.currentIndexChanged.connect(self.show_balances)
        self.balances = big_label()
        self.date = date_edit()

        self.gold = _Section(
            "gold", "🟡 تسكير ذهب",
            "ينقص رصيد الذهب للجهة بالوزن المكافئ — والرصيد النقدي "
            "(الأجور) لا يتغيّر. سعر الذهب اختياري للعلم.",
            "تنفيذ تسكير الذهب", price_optional=True)
        self.cash = _Section(
            "cash", "💵 تسكير نقداً",
            "يُخصم من الأجور/الرصيد النقدي للجهة: الوزن المكافئ × سعر "
            "الجرام — ورصيد الذهب لا يتغيّر.",
            "تنفيذ تسكير النقد", price_optional=False)
        self.gold.btn.clicked.connect(lambda *_: self.save("gold"))
        self.cash.btn.clicked.connect(lambda *_: self.save("cash"))
        self.gold.legacy_both.stateChanged.connect(self.gold.recalc)
        self.init_edit_mode(self.gold.btn, "التسكير")
        self._edit_kind = None

        top = QtWidgets.QFormLayout()
        top.addRow("الجهة (عميل/مورد/شريك/عامل/داخلي):", self.customer)
        top.addRow(self.balances)
        top.addRow("التاريخ:", self.date)

        secs = QtWidgets.QHBoxLayout()
        secs.addWidget(self.gold.box, 1)
        secs.addWidget(self.cash.box, 1)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("التسكير — ذهب · نقداً"))
        lay.addLayout(top)
        lay.addLayout(secs)
        lay.addWidget(self.edit_banner)
        crow = QtWidgets.QHBoxLayout()
        crow.addStretch(1)
        crow.addWidget(self.btn_cancel_edit)
        lay.addLayout(crow)
        lay.addStretch(1)
        note = QtWidgets.QLabel(
            "لعرض عمليات التسكير السابقة أو تعديلها: افتح كشف الجهة أو "
            "(سجل العمليات) واضغط «تعديل».")
        note.setObjectName("cardSub")
        lay.addWidget(note)
        enter_chain(self, [self.gold.weight, self.gold.price],
                    lambda: self.save("gold"))
        enter_chain(self, [self.cash.weight, self.cash.price],
                    lambda: self.save("cash"))

    # ── وضع التعديل: القسم الذي فُتحت فيه العملية وحده يعمل ──
    def _sync_edit_ui(self):
        on = self.is_editing
        self.edit_banner.setVisible(on)
        self.btn_cancel_edit.setVisible(on)
        for sec, text in ((self.gold, "تنفيذ تسكير الذهب"),
                          (self.cash, "تنفيذ تسكير النقد")):
            mine = on and self._edit_kind == sec.kind
            sec.btn.setText(f"حفظ تعديل {sec.box.title().split(' ', 1)[1]}"
                            " (برقم العملية نفسه)" if mine else text)
            sec.btn.setEnabled(not on or mine)
            sec.box.setEnabled(not on or mine)
        if not on:
            self._edit_kind = None
            self.gold.set_legacy(False)

    def show_balances(self):
        cid = self.customer.currentData()
        if cid is None:
            self.balances.setText("")
            return
        with db() as conn:
            g, c = entities.balances(conn, cid)
        self.balances.setText(
            f"الرصيد الحالي — ذهب: {_nf.f2(kv.g(g))} {kv.unit()} | "
            f"نقد/جاري (الأجور): {_nf.f2(c)} ريال")

    def save(self, kind):
        sec = self.gold if kind == "gold" else self.cash
        try:
            # التحقق من حياة القيد **قبل** فتح المعاملة — لا داخلها
            self.verify_edit_target()
            if self.is_editing and self._edit_kind != kind:
                raise ValueError("العملية المفتوحة للتعديل في القسم الآخر")
            cid = self.customer.currentData()
            if cid is None:
                raise ValueError("اختر الجهة")
            if sec.weight.value() <= 0:
                raise ValueError("أدخل الوزن")
            post_kind = sec.kind_to_post()
            if post_kind in ("cash", "both") and sec.amount_value() <= 0:
                raise ValueError("أدخل سعر الجرام")
            what = {"gold": "تسكير ذهب — ينقص رصيد الذهب فقط",
                    "cash": f"تسكير نقداً — يُخصم {_nf.f2(sec.amount_value())}"
                            " ريال من الأجور/الرصيد النقدي فقط",
                    "both": "تسكير ذهب ونقد معاً (العملية القديمة)"}[post_kind]
            if not confirm_post(
                    self, f"{what}\nالجهة: {self.customer.currentText()}"
                          f"\nالوزن: {_nf.f2(sec.weight.value())} جم عيار "
                          f"{sec.karat_value()}\nالتاريخ: {dstr(self.date)}",
                    self.date):
                return None
            args = dict(kind=post_kind, karat=sec.karat_value(),
                        orig_weight=float(sec.weight.value()))
            with db() as conn:
                if self.is_editing:
                    res = fixing.edit_fixing(
                        conn, self.editing_source_id, self.user["username"],
                        cid, sec.weight18(), sec.price18(), dstr(self.date),
                        **args)
                else:
                    res = fixing.create_fixing(
                        conn, cid, sec.weight18(), sec.price18(),
                        dstr(self.date), self.user["username"], **args)
            was_edit = self.is_editing
            if res["kind"] == "cash":
                msg = (f"تم تسكير النقد {res['op_no']}: خُصم "
                       f"{_nf.f2(res['amount'])} ريال — الذهب كما هو")
            elif res["kind"] == "gold":
                msg = (f"تم تسكير الذهب {res['op_no']}: "
                       f"{_nf.f2(sec.weight.value())} جم عيار "
                       f"{res['karat']} — النقد كما هو")
            else:
                msg = (f"تم التسكير {res['op_no']} بمبلغ "
                       f"{_nf.f2(res['amount'])} ريال")
            info(self, ("تم حفظ التعديل ✓\n" if was_edit else "") + msg)
            self.end_edit()
            sec.clear()
            self.show_balances()
            return res
        except Exception as e:
            err(self, e)
            return None

    def load_document(self, source_id):
        """يفتح عملية تسكير قائمة للتعديل في قسمها ويعبّئ حقولها."""
        try:
            with db() as conn:
                fixing.ensure_columns(conn)
                op = editing.load_document(conn, "fixing_ops", source_id)
                if not op:
                    raise ValueError("العملية غير موجودة")
                eid = editing.entry_of(conn, "fixing_ops", source_id)
            if not eid:
                raise ValueError("قيد العملية غير موجود (حُذفت؟)")
            self.cancel_edit()
            self.refresh()
            idx = self.customer.findData(op["customer_id"])
            if idx >= 0:
                self.customer.setCurrentIndex(idx)
            try:
                self.date.setDate(QtCore.QDate.fromString(
                    str(op["op_date"])[:10], "yyyy-MM-dd"))
            except Exception:
                pass
            kind = fixing.kind_of(op)
            sec = self.cash if kind == "cash" else self.gold
            k = int(op.get("karat") or kv.active())
            i = sec.karat.findData(k)
            sec.karat.setCurrentIndex(i if i >= 0 else 0)
            ow = op.get("orig_weight")
            sec.weight.setValue(float(ow) if ow is not None
                                else gold_math.from_base_karat(op["weight"], k))
            price = float(op["price"] or 0)
            if sec.use_price is not None:
                sec.use_price.setChecked(price > 0)
            sec.price.setValue(kv.rate(price) if price > 0 else 0)
            self.gold.set_legacy(kind == "both")
            self._edit_kind = "cash" if kind == "cash" else "gold"
            self.begin_edit(eid, source_id)
            sec.recalc()
            sec.weight.setFocus()
            return True
        except Exception as e:
            err(self, e)
            return False

    def on_edit_cancelled(self):
        self.gold.clear()
        self.cash.clear()

    def refresh(self):
        with db() as conn:
            reload_combo(self.customer, entities.list_entities(conn),
                        lambda r: (("🏭 " if r["is_internal"] else
                                   f"[{entities.TYPE_LABELS[r['entity_type']]}] ")
                                  + r["name"]))
        self.show_balances()
        self.gold.recalc()
        self.cash.recalc()
