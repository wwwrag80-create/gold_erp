# -*- coding: utf-8 -*-
"""شاشة التسكيرات (5.12.58) — قسمان رئيسيان:

* **🟢 مشتريات تسكير ذهب**: على حساب الجهة الذهبُ **مدين** بالوزن، وقيمة
  الذهب والأجور **دائن** بالريال.
* **🔵 مبيعات تسكير ذهب**: العكس تماماً — الذهب **دائن**، والقيمة والأجور
  **مدين**.

قيمة الذهب = الوزن × سعر الجرام، والأجور = الوزن × أجر الجرام **(اختيارية:
فارغةً = صفر، ولا تمنع الحفظ)**. الذهب بالجرام في ميزانه، والقيمة والأجور
بالريال في الميزان النقدي، والمقابل «مركز التسكير» 6100 — فلا ربح ولا
إيراد لمجرّد الترحيل.

5.12.71: قسمان في تبويبين — «🔵 مبيعات تسكير» (مبيعات تسكير ذهب) و«🟢
مشتريات تسكير» وفيه: مشتريات تسكير ذهب · تسكير ذهب · تسكير نقد. لوحةٌ واحدة
ظاهرة في كل مرة، والتعديل يفتح تبويب عمليته.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from services import gold_math
from services import karat_view as kv, plan
from ui.widgets import plan_tabs
from models import editing, entities, fixing
from ui.widgets.common import (confirm_post, big_label, date_edit, dstr,
                               enter_chain, err, mspin, posted, reload_combo,
                               search_combo, title_label, wspin)

from ui.widgets.edit_mode import EditModeMixin
from services import numfmt as _nf

# 5.12.143: أقسامها في خطة الحساب
PLAN_KEY = "التسكيرات"
PLAN_KINDS = {"sell": "مبيعات تسكير", "buy": "مشتريات تسكير ذهب",
              "gold": "تسكير ذهب", "both": "تسكير ذهب",
              "cash": "تسكير نقد"}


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


class _TradeSection:
    """قسم «مشتريات/مبيعات تسكير ذهب» (5.12.58): الوزن · العيار · سعر الجرام
    · أجر الجرام (اختياري) ← قيمة الذهب · الأجور · الإجمالي، وأثرها على
    حساب الجهة سطراً سطراً قبل التنفيذ."""

    def __init__(self, kind, title, hint, button):
        self.kind = kind
        self.buy = kind == "buy"
        self.box = QtWidgets.QGroupBox(title)
        self.box.setObjectName(f"fixing_{kind}")
        self.weight = wspin()
        self.karat = _karat_box()
        self.equiv = QtWidgets.QLabel("")
        self.equiv.setObjectName("cardSub")
        self.price = mspin()
        self.wage = mspin()
        self.wage.setToolTip("اختياري — فارغاً أو صفراً تُرحَّل العملية بلا"
                             " أجور")
        self.value_lbl = QtWidgets.QLabel("")
        self.wages_lbl = QtWidgets.QLabel("")
        self.total_lbl = big_label("")
        self.effect = QtWidgets.QLabel("")
        self.effect.setWordWrap(True)
        self.effect.setObjectName("cardSub")
        self.btn = kit.PushButton(button)
        self.btn.setObjectName("primary")
        form = QtWidgets.QFormLayout()
        form.addRow("الوزن:", self.weight)
        form.addRow("العيار:", self.karat)
        form.addRow("الوزن المكافئ:", self.equiv)
        form.addRow(f"سعر جرام عيار {kv.active()} — اختياري (ريال):",
                    self.price)
        form.addRow(f"أجر الجرام — اختياري (ريال):", self.wage)
        form.addRow("قيمة الذهب:", self.value_lbl)
        form.addRow("إجمالي الأجور:", self.wages_lbl)
        form.addRow(self.total_lbl)
        lay = QtWidgets.QVBoxLayout(self.box)
        h = QtWidgets.QLabel(hint)
        h.setWordWrap(True)
        h.setObjectName("cardSub")
        lay.addWidget(h)
        lay.addLayout(form)
        lay.addWidget(self.effect)
        lay.addWidget(self.btn)
        for w in (self.weight, self.price, self.wage):
            w.valueChanged.connect(self.recalc)
        self.karat.currentIndexChanged.connect(self.recalc)
        self.recalc()

    def karat_value(self):
        return int(self.karat.currentData() or kv.active())

    def weight18(self):
        return gold_math.to_base_karat(float(self.weight.value() or 0),
                                       self.karat_value())

    def price18(self):
        return kv.rate_store(self.price.value())

    def wage18(self):
        return kv.rate_store(self.wage.value() or 0)

    def _exact(self):
        # كالقيد تماماً: من الوزن كما أُدخل بعياره لا من المكافئ المقرَّب
        return float(self.weight.value() or 0) * self.karat_value() / 18.0

    def value(self):
        return round(self._exact() * self.price18(), 2)

    def wages(self):
        return round(self._exact() * self.wage18(), 2)

    def recalc(self):
        eq = kv.g(self.weight18())
        self.equiv.setText(f"{_nf.f2(eq)} جم بعيار {kv.active()}")
        v, w = self.value(), self.wages()
        self.value_lbl.setText(f"{_nf.f2(v)} ريال")
        self.wages_lbl.setText(f"{_nf.f2(w)} ريال" if w > 0
                               else "— (بلا أجور)")
        self.total_lbl.setText(f"الإجمالي: {_nf.f2(v + w)} ريال")
        g_side = "مدين — عليه لنا" if self.buy else "دائن — له علينا"
        c_side = "دائن — له علينا" if self.buy else "مدين — عليه لنا"
        self.effect.setText(
            "على حساب الجهة:\n"
            f"• الذهب {_nf.f2(eq)} جم: {g_side}"
            + (f"\n• قيمة الذهب {_nf.f2(v)} ريال: {c_side}" if v > 0
               else "\n• بلا سعر — ذهبٌ فقط")
            + (f"\n• الأجور {_nf.f2(w)} ريال: {c_side}" if w > 0 else ""))

    def clear(self):
        self.weight.setValue(0)
        self.wage.setValue(0)
        self.recalc()


class FixingScreen(EditModeMixin, QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user

        self.customer = search_combo("اكتب اسم الجهة…")
        self.customer.currentIndexChanged.connect(self.show_balances)
        self.balances = big_label()
        self.date = date_edit()
        self.notes = kit.LineEdit()
        self.notes.setPlaceholderText("البيان (اختياري) — يظهر في الكشف"
                                      " والسند")

        # ══ القسمان الرئيسيان (5.12.58) ══
        self.buy = _TradeSection(
            "buy", "🟢 مشتريات تسكير ذهب",
            "نشتري الذهب بسعره: على الجهة الذهبُ بالوزن (مدين)، "
            "ولها قيمته والأجور بالريال (دائن).",
            "تنفيذ مشتريات التسكير")
        self.sell = _TradeSection(
            "sell", "🔵 مبيعات تسكير ذهب",
            "نبيع الذهب بسعره: للجهة الذهبُ بالوزن (دائن)، "
            "وعليها قيمته والأجور بالريال (مدين).",
            "تنفيذ مبيعات التسكير")
        self.buy.btn.clicked.connect(lambda *_: self.save("buy"))
        self.sell.btn.clicked.connect(lambda *_: self.save("sell"))

        # ══ الأنواع السابقة (5.12.38) — في صندوقٍ مطويّ، لا تُعطَّل ══
        self.gold = _Section(
            "gold", "🟡 تسكير ذهب فقط",
            "ينقص رصيد الذهب للجهة بالوزن المكافئ — والرصيد النقدي "
            "(الأجور) لا يتغيّر. سعر الذهب اختياري للعلم.",
            "تنفيذ تسكير الذهب", price_optional=True)
        self.cash = _Section(
            "cash", "💵 تسكير نقداً فقط",
            "يُخصم من الأجور/الرصيد النقدي للجهة: الوزن المكافئ × سعر "
            "الجرام — ورصيد الذهب لا يتغيّر.",
            "تنفيذ تسكير النقد", price_optional=False)
        self.gold.btn.clicked.connect(lambda *_: self.save("gold"))
        self.cash.btn.clicked.connect(lambda *_: self.save("cash"))
        self.gold.legacy_both.stateChanged.connect(self.gold.recalc)
        # 5.12.71: قسمان في تبويبين — «مبيعات تسكير» و«مشتريات تسكير» (وفي
        # المشتريات: مشتريات تسكير ذهب · تسكير ذهب · تسكير نقد) — لوحةٌ واحدة
        # ظاهرة في كل مرة، فالشاشة قصيرة مرتّبة بلا لوحاتٍ متراكمة
        self.sections = QtWidgets.QTabWidget()
        self.sections.setObjectName("fixingSections")
        self.sections.setDocumentMode(True)
        self.buy_tabs = QtWidgets.QTabWidget()
        self.buy_tabs.setObjectName("fixingBuyTabs")
        self.buy_tabs.addTab(self._page(self.buy.box), "مشتريات تسكير ذهب")
        self.buy_tabs.addTab(self._page(self.gold.box), "تسكير ذهب")
        self.buy_tabs.addTab(self._page(self.cash.box), "تسكير نقد")
        self.sections.addTab(self._page(self.sell.box), "🔵  مبيعات تسكير")
        self.sections.addTab(self._page(self.buy_tabs), "🟢  مشتريات تسكير")
        buys = ("مشتريات تسكير ذهب", "تسكير ذهب", "تسكير نقد")
        plan_tabs.inner(self.sections, PLAN_KEY, ["مبيعات تسكير", buys])
        plan_tabs.inner(self.buy_tabs, PLAN_KEY, buys)

        self.init_edit_mode(self.buy.btn, "التسكير")
        self._edit_kind = None

        top = QtWidgets.QFormLayout()
        top.addRow("الجهة (عميل/مورد/تاجر/شريك/عامل/داخلي):", self.customer)
        top.addRow(self.balances)
        top.addRow("التاريخ:", self.date)
        top.addRow("البيان:", self.notes)

        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(title_label("التسكيرات — مبيعات تسكير · مشتريات تسكير"))
        lay.addLayout(top)
        lay.addWidget(self.sections)
        lay.addWidget(self.edit_banner)
        crow = QtWidgets.QHBoxLayout()
        crow.addStretch(1)
        crow.addWidget(self.btn_cancel_edit)
        lay.addLayout(crow)
        lay.addStretch(1)
        note = QtWidgets.QLabel(
            "السعر والأجور اختياريان: بلاهما يُرحَّل الذهب وحده. والمقابل"
            " «مركز التسكير» — فلا ربح ولا إيراد لمجرّد الترحيل. ولتعديل"
            " عمليةٍ سابقة: افتح كشف الجهة أو «سجل العمليات» واضغط «تعديل».")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)
        enter_chain(self, [self.buy.weight, self.buy.price, self.buy.wage],
                    lambda: self.save("buy"))
        enter_chain(self, [self.sell.weight, self.sell.price, self.sell.wage],
                    lambda: self.save("sell"))
        enter_chain(self, [self.gold.weight, self.gold.price],
                    lambda: self.save("gold"))
        enter_chain(self, [self.cash.weight, self.cash.price],
                    lambda: self.save("cash"))

    @staticmethod
    def _page(w):
        page = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(page)
        v.setContentsMargins(0, 6, 0, 0)
        v.addWidget(w)
        v.addStretch(1)
        return page

    def show_section(self, kind):
        """يُظهر قسم النوع: مبيعات تسكير ← تبويبها؛ والبقية في المشتريات."""
        if kind == "sell":
            self.sections.setCurrentIndex(0)
            return
        self.sections.setCurrentIndex(1)
        self.buy_tabs.setCurrentIndex({"buy": 0, "gold": 1, "both": 1,
                                       "cash": 2}.get(kind, 0))

    def _section(self, kind):
        return {"buy": self.buy, "sell": self.sell, "gold": self.gold,
                "cash": self.cash}[kind]

    # ── وضع التعديل: القسم الذي فُتحت فيه العملية وحده يعمل ──
    def _sync_edit_ui(self):
        on = self.is_editing
        self.edit_banner.setVisible(on)
        self.btn_cancel_edit.setVisible(on)
        for sec, text in ((self.buy, "تنفيذ مشتريات التسكير"),
                          (self.sell, "تنفيذ مبيعات التسكير"),
                          (self.gold, "تنفيذ تسكير الذهب"),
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
        sec = self._section(kind)
        try:
            # التحقق من حياة القيد **قبل** فتح المعاملة — لا داخلها
            self.verify_edit_target()
            if self.is_editing and self._edit_kind != kind:
                raise ValueError("العملية المفتوحة للتعديل في قسمٍ آخر")
            cid = self.customer.currentData()
            if cid is None:
                raise ValueError("اختر الجهة")
            if sec.weight.value() <= 0:
                raise ValueError("أدخل الوزن")
            notes = self.notes.text().strip()
            if kind in fixing.TRADE_KINDS:
                post_kind = kind
                # 5.12.67: السعر والأجور اختياريان — بلاهما ذهبٌ فقط
                if sec.value() <= 0 and sec.wages() <= 0:
                    what = (f"{fixing.LABELS[kind]} — ذهبٌ فقط (بلا سعر ولا"
                            " أجور)\n\n" + sec.effect.text())
                else:
                    what = (f"{fixing.LABELS[kind]}\n"
                            f"قيمة الذهب: "
                            + (f"{_nf.f2(sec.value())} ريال"
                               if sec.value() > 0 else "بلا سعر")
                            + " · الأجور: "
                            + (f"{_nf.f2(sec.wages())} ريال"
                               if sec.wages() > 0 else "بلا أجور")
                            + f"\nالإجمالي: "
                              f"{_nf.f2(sec.value() + sec.wages())}"
                              " ريال\n\n" + sec.effect.text())
                args = dict(kind=post_kind, karat=sec.karat_value(),
                            orig_weight=float(sec.weight.value()),
                            wage_rate=sec.wage18())
            else:
                post_kind = sec.kind_to_post()
                if post_kind in ("cash", "both") and sec.amount_value() <= 0:
                    raise ValueError("أدخل سعر الجرام")
                what = {"gold": "تسكير ذهب — ينقص رصيد الذهب فقط",
                        "cash": f"تسكير نقداً — يُخصم "
                                f"{_nf.f2(sec.amount_value())}"
                                " ريال من الأجور/الرصيد النقدي فقط",
                        "both": "تسكير ذهب ونقد معاً (العملية القديمة)"
                        }[post_kind]
                args = dict(kind=post_kind, karat=sec.karat_value(),
                            orig_weight=float(sec.weight.value()))
            if not confirm_post(
                    self, f"{what}\nالجهة: {self.customer.currentText()}"
                          f"\nالوزن: {_nf.f2(sec.weight.value())} جم عيار "
                          f"{sec.karat_value()}\nالتاريخ: {dstr(self.date)}",
                    self.date):
                return None
            with db() as conn:
                if self.is_editing:
                    res = fixing.edit_fixing(
                        conn, self.editing_source_id, self.user["username"],
                        cid, sec.weight18(), sec.price18(), dstr(self.date),
                        notes, **args)
                else:
                    res = fixing.create_fixing(
                        conn, cid, sec.weight18(), sec.price18(),
                        dstr(self.date), self.user["username"], notes,
                        **args)
            was_edit = self.is_editing
            if res["kind"] in fixing.TRADE_KINDS:
                msg = (f"تم {fixing.LABELS[res['kind']]} {res['op_no']}: "
                       f"{_nf.f2(sec.weight.value())} جم عيار {res['karat']}"
                       f" — قيمة الذهب {_nf.f2(res['value'])} ريال"
                       + (f" + الأجور {_nf.f2(res['wages'])} ريال"
                          if res["wages"] > 0 else " (بلا أجور)"))
            elif res["kind"] == "cash":
                msg = (f"تم تسكير النقد {res['op_no']}: خُصم "
                       f"{_nf.f2(res['amount'])} ريال — الذهب كما هو")
            elif res["kind"] == "gold":
                msg = (f"تم تسكير الذهب {res['op_no']}: "
                       f"{_nf.f2(sec.weight.value())} جم عيار "
                       f"{res['karat']} — النقد كما هو")
            else:
                msg = (f"تم التسكير {res['op_no']} بمبلغ "
                       f"{_nf.f2(res['amount'])} ريال")
            # 5.12.103: كسائر الشاشات — «👁 معاينة وطباعة · طباعة مباشرة ·
            # لاحقاً» بعد كل ترحيل (كانت رسالةً بلا معاينة)
            posted(self, ("تم حفظ التعديل ✓\n" if was_edit else "") + msg,
                   "fixing_ops", res["id"], editing=was_edit)
            self.end_edit()
            sec.clear()
            self.notes.clear()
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
                plan.need_section(PLAN_KEY, PLAN_KINDS[fixing.kind_of(op)])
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
            self.notes.setText(str(op.get("notes") or ""))
            if kind in fixing.TRADE_KINDS:
                # 5.12.58: مشتريات/مبيعات تسكير — في قسمها بسعرها وأجرها
                sec = self._section(kind)
                self.show_section(kind)
                k = int(op.get("karat") or kv.active())
                i = sec.karat.findData(k)
                sec.karat.setCurrentIndex(i if i >= 0 else 0)
                ow = op.get("orig_weight")
                sec.weight.setValue(
                    float(ow) if ow is not None
                    else gold_math.from_base_karat(op["weight"], k))
                sec.price.setValue(kv.rate(float(op["price"] or 0)))
                wr = float(op.get("wage_rate") or 0)
                sec.wage.setValue(kv.rate(wr) if wr > 0 else 0)
                self._edit_kind = kind
                self.begin_edit(eid, source_id)
                sec.recalc()
                sec.weight.setFocus()
                return True
            # تسكير ذهب · تسكير نقد — يُفتح تبويبها وتُعدَّل كما رُحِّلت
            self.show_section(kind)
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
        for sec in (self.buy, self.sell, self.gold, self.cash):
            sec.clear()
        self.notes.clear()

    def refresh(self):
        with db() as conn:
            reload_combo(self.customer, entities.list_entities(conn),
                        lambda r: (("🏢 " if r["is_internal"] else
                                   f"[{entities.TYPE_LABELS[r['entity_type']]}] ")
                                  + r["name"]))
        self.show_balances()
        for sec in (self.buy, self.sell, self.gold, self.cash):
            sec.recalc()
