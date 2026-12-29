# -*- coding: utf-8 -*-
"""الأرصدة الافتتاحية — الذهب والمخزون (5.11): ① الجهة ② الطريقة ③ الإدخال.

① **الجهة**: أي حسابٍ في دليل الحسابات (عميل · مصنع · صندوق · الذهب المشغول …).
② **الطريقة**:
   * ⚖ وزن وأجور — الذهب والأجور مباشرة، وحالها: مدين (عليه لنا) أو دائن (له علينا).
   * 🏷 أرقام الباركود — يُكتب الرقم فتظهر بياناته المحفوظة تلقائياً (من السنة
     السابقة — ولو بِيع فيها أو أُخرج من خزنتها)، والطقم يدخل حساب الجهة المختارة — الذهب المشغول أو أي حسابٍ
     يقبل الذهب (5.12.86)؛ و0010 · 00010 تتكرّر وتدخل النواعم.
   * ◈ عيارات — أوزانٌ بعياراتها (24 · 22 · 21 · 18) تُحوَّل إلى المكافئ.
③ ثم الدفعة كلها أمامك، وتُرحَّل مرةً واحدة (`models.opening_stock.post`).

5.12.90: وتُطبع بقالبها — كل عمليةٍ وكل حساب («🖨 العمليات المرحّلة»).
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

import config
from database.database import db
from models import inventory, opening_stock as ops, stock_home
from models.accounts import list_postable
from services import gold_math, karat_view as kv
from services import numfmt as _nf
from ui.widgets.common import (ask, big_label, date_edit, dstr, enter_chain,
                               err, fill, info, make_table, mspin, posted,
                               reload_combo, search_combo, title_label, wspin)
from ui.widgets.model_pic import ModelPic

M_WEIGHT, M_WO, M_KARAT = 0, 1, 2
METHODS = ((M_WEIGHT, "⚖  وزن وأجور"), (M_WO, "🏷  أرقام الباركود"),
           (M_KARAT, "◈  عيارات"))
KARATS = (24, 22, 21, 18)
# نوع الإدخال في «أرقام الباركود»: مختصر (باركود ووزن) · تفصيلي — ويُحفظ
ENTRY_KIND_PREF = "opening_entry_kind"
COLS = ["الجهة", "الطريقة", "التفاصيل", "ذهب مدين", "ذهب دائن",
        "أجور مدين", "أجور دائن"]


def _sub(text):
    lb = QtWidgets.QLabel(text)
    lb.setObjectName("cardSub")
    lb.setWordWrap(True)
    return lb


def _plain(text):
    lb = QtWidgets.QLabel(text)
    lb.setObjectName("cardSub")
    return lb


def _field(label, widget, width=None):
    box = QtWidgets.QVBoxLayout()
    box.setSpacing(2)
    box.caption = _sub(label)
    box.addWidget(box.caption)
    if width:
        widget.setMinimumWidth(width)
    box.addWidget(widget)
    return box


class _Side(QtWidgets.QWidget):
    """حال الرصيد: مدين (عليه لنا) · دائن (له علينا)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.deb = kit.RadioButton("مدين — عليه لنا")
        self.cre = kit.RadioButton("دائن — له علينا")
        self.deb.setToolTip("الجهة مدينةٌ لنا بالذهب والأجور (أصل)")
        self.cre.setToolTip("الجهة دائنةٌ لنا — لها علينا ذهبٌ وأجور (خصم)")
        g = QtWidgets.QButtonGroup(self)
        g.addButton(self.deb)
        g.addButton(self.cre)
        self._g = g
        self.deb.setChecked(True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.deb)
        lay.addSpacing(12)
        lay.addWidget(self.cre)
        lay.addStretch(1)

    def sign(self):
        return 1 if self.deb.isChecked() else -1


class OpeningStockScreen(QtWidgets.QWidget):
    def __init__(self, user):
        super().__init__()
        self.user = user
        self.lines = []          # أسطر الجهات: ذهب (مكافئ 18 بإشارة) · أجور
        self.wos = []            # أرقام الباركود (بعيار العرض — تُحوَّل عند الترحيل)
        self.rate = config.STONE_DISCOUNT_RATE
        self._acc = {}

        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(10)
        lay.addWidget(title_label("الأرصدة الافتتاحية — الذهب والمخزون"))
        self.head = _sub("")
        lay.addWidget(self.head)

        # ── ① الجهة ──
        b1 = QtWidgets.QGroupBox("①  الجهة — أي حسابٍ في دليل الحسابات")
        l1 = QtWidgets.QHBoxLayout(b1)
        self.party = search_combo("اكتب اسم الحساب أو رقمه…")
        self.party.currentIndexChanged.connect(self.on_party)
        self.party_hint = _sub("")
        l1.addWidget(self.party, 2)
        l1.addWidget(self.party_hint, 3)
        lay.addWidget(b1)

        # ── ② الطريقة ──
        b2 = QtWidgets.QGroupBox("②  طريقة الرصيد الافتتاحي")
        l2 = QtWidgets.QHBoxLayout(b2)
        self.method_grp = QtWidgets.QButtonGroup(self)
        self.method_btns = {}
        for mid, text in METHODS:
            b = kit.PushButton(text)
            b.setCheckable(True)
            b.setMinimumHeight(38)
            self.method_grp.addButton(b, mid)
            self.method_btns[mid] = b
            l2.addWidget(b, 1)
        self.method_grp.buttonClicked.connect(
            lambda b: self.set_method(self.method_grp.id(b)))
        lay.addWidget(b2)

        # ── ③ الإدخال ──
        self.b3 = QtWidgets.QGroupBox("③  الإدخال")
        l3 = QtWidgets.QVBoxLayout(self.b3)
        self.pages = QtWidgets.QStackedWidget()
        self.pages.addWidget(self._page_weight())
        self.pages.addWidget(self._page_wo())
        self.pages.addWidget(self._page_karat())
        l3.addWidget(self.pages)
        lay.addWidget(self.b3)

        # ── الدفعة ──
        b4 = QtWidgets.QGroupBox("الدفعة قبل الترحيل")
        l4 = QtWidgets.QVBoxLayout(b4)
        self.grid = make_table()
        l4.addWidget(self.grid, 1)
        self.totals = big_label("")
        l4.addWidget(self.totals)
        r = QtWidgets.QHBoxLayout()
        rm = kit.PushButton("حذف السطر المحدد")
        rm.setObjectName("ghost")
        rm.clicked.connect(self.remove_row)
        r.addWidget(rm)
        # 5.12.90: ما رُحّل من قبل — وطباعة العملية أو الحساب بقالبه
        self.btn_docs = kit.PushButton("🖨 العمليات المرحّلة والطباعة")
        self.btn_docs.setObjectName("ghost")
        self.btn_docs.clicked.connect(self.open_docs)
        r.addWidget(self.btn_docs)
        r.addStretch(1)
        r.addWidget(QtWidgets.QLabel("تاريخ الرصيد الافتتاحي:"))
        self.date = date_edit()
        day = ops.first_day()            # 5.12.91: أول السنة لا يوم الإدخال
        if day:
            self.date.setDate(QtCore.QDate.fromString(day, "yyyy-MM-dd"))
            self.date._auto_today = False
        r.addWidget(self.date)
        self.btn_post = kit.PushButton("💾 ترحيل الأرصدة الافتتاحية")
        self.btn_post.setObjectName("homeBtn")
        self.btn_post.clicked.connect(self.post)
        r.addWidget(self.btn_post)
        l4.addLayout(r)
        lay.addWidget(b4, 1)
        lay.addWidget(_sub(
            "الطرف الموازن لكل رصيدٍ افتتاحي: حساب «الأرصدة الافتتاحية للتسوية» "
            "(3900). والدفعة تُرحَّل كلها معاً أو لا شيء."))
        self.set_method(M_WEIGHT)
        self.render()

    # ══════════════════ الصفحات ══════════════════
    def _page_weight(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        row = QtWidgets.QHBoxLayout()
        self.w_gold = wspin()
        self.w_wage = mspin()
        self.w_side = _Side()
        self.w_desc = kit.LineEdit()
        self.w_desc.setPlaceholderText("بيان اختياري")
        add = kit.PushButton("+ إضافة")
        add.clicked.connect(self.add_weight)
        row.addLayout(_field(f"الذهب ({kv.unit()})", self.w_gold, 110))
        row.addLayout(_field("الأجور (ريال)", self.w_wage, 110))
        row.addLayout(_field("الحالة", self.w_side, 260))
        row.addLayout(_field("البيان", self.w_desc, 160), 1)
        row.addLayout(_field("", add, 100))
        v.addLayout(row)
        v.addStretch(1)                  # العناوين كلها على سطرٍ واحد
        enter_chain(self, [self.w_gold, self.w_wage, self.w_desc], self.add_weight)
        return w

    def _page_wo(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        row = QtWidgets.QHBoxLayout()
        self.o_no = kit.LineEdit()
        self.o_no.setPlaceholderText("مثلاً 12345 · 0010 · 00010")
        self.o_no.editingFinished.connect(self.lookup_wo)
        self.o_model = kit.LineEdit()
        # 5.12.88: صورة الموديل بجانب رقمه — المحفوظة من السنة السابقة
        self.o_pic = ModelPic()
        self.o_model.textChanged.connect(self.o_pic.show_model)
        self.o_pic.clicked.connect(self._zoom_model)
        self.o_gold, self.o_small, self.o_big = wspin(), wspin(), wspin()
        self.o_wage = mspin()
        self.o_wage.setValue(kv.rate(config.DEFAULT_WAGE_PER_GRAM))
        for s in (self.o_gold, self.o_small, self.o_big):
            s.valueChanged.connect(self.recalc_wo)
        self.o_reg = big_label("0.00")
        # 5.12.102: «مختصر» — الباركود والوزن فقط، والوزن هو الوزن المقيد
        self.o_w = wspin()
        self.o_w.setToolTip("وزن الطقم")
        self.o_w.valueChanged.connect(self._brief_typed)
        self._syncing = False
        add = kit.PushButton("+ إضافة")
        add.clicked.connect(self.add_wo)
        self._o_brief, self._o_detail = [], []

        def put(label, wd, width, group=None):
            f = _field(label, wd, width)
            row.addLayout(f)
            if group is not None:
                group += [f.caption, wd]
        put("الباركود", self.o_no, 130)
        put(f"الوزن ({kv.unit()})", self.o_w, 130, self._o_brief)
        put("الموديل", self.o_model, 90, self._o_detail)
        row.addWidget(self.o_pic, 0, QtCore.Qt.AlignBottom)
        self._o_detail.append(self.o_pic)
        put("الذهب", self.o_gold, 85, self._o_detail)
        put("الفصوص", self.o_small, 80, self._o_detail)
        put("الأحجار", self.o_big, 80, self._o_detail)
        put("الأجر/جم", self.o_wage, 80, self._o_detail)
        put(f"الوزن المقيد ({kv.unit()})", self.o_reg, 110, self._o_detail)
        put("", add, 100)
        # مكان الخانات المخفيّة في «مختصر» يبقى فارغاً — فلا تتمدّد البقية
        gap = QtWidgets.QWidget()
        gap.setSizePolicy(QtWidgets.QSizePolicy.Expanding,
                          QtWidgets.QSizePolicy.Preferred)
        row.addWidget(gap, 1)
        self._o_brief.append(gap)
        self._make_kind(w)
        v.addLayout(row)
        self.o_state = _sub("اكتب الباركود ثم Enter — تظهر بياناته المحفوظة "
                            "تلقائياً.")
        v.addWidget(self.o_state)
        # 5.11.18: كل أطقم الخزنة في السنة السابقة دفعةً واحدة — ببياناتها
        imp = kit.PushButton("⇩ استيراد أطقم الخزنة من السنة السابقة")
        imp.setToolTip("يضيف كل طقمٍ بقي في الخزنة آخر السنة السابقة — رقمه"
                       " وموديله وأوزانه وأجره — فتراجعها ثم «ترحيل»")
        imp.clicked.connect(self.import_prev_stock)
        v.addWidget(imp)
        note = _sub("أرقام الباركود تدخل الحساب المختار في ① متاحةً "
                    "للبيع: منه تخرج عند البيع وإليه تعود بالمرتجع. "
                    "و0010 · 00010 تدخل «النواعم» ويتكرّران كما تشاء.")
        v.addWidget(note)
        self._o_detail.append(note)
        enter_chain(self, [self.o_no, self.o_w, self.o_model, self.o_gold,
                           self.o_small, self.o_big, self.o_wage],
                    self.add_wo,
                    require={self.o_no: lambda: bool(
                        self.o_no.text().strip())})
        self._apply_entry_kind()
        return w

    # ══ نوع الإدخال: مختصر · تفصيلي (5.12.102) ══
    def _make_kind(self, page):
        """5.12.113: يُختار من «⚙ عرض ← نوع الفواتير المعتمد» لكل الشاشات —
        فلا يظهر هنا، والشاشة تتبعه."""
        from ui.widgets.common import load_pref
        box = QtWidgets.QWidget(page)
        box.hide()
        self.b_brief = kit.RadioButton("مختصر")
        self.b_brief.setToolTip("الباركود والوزن فقط")
        self.b_full = kit.RadioButton("تفصيلي")
        self.b_full.setToolTip("الموديل والذهب والفصوص والأحجار والأجر")
        g = QtWidgets.QButtonGroup(self)
        self._kind_g = g
        row = QtWidgets.QHBoxLayout(box)
        row.setSpacing(8)
        row.addWidget(_plain("نوع الإدخال:"))
        for b in (self.b_brief, self.b_full):
            g.addButton(b)
            b.setFocusPolicy(QtCore.Qt.NoFocus)     # لا يقطع سلسلة Enter
            row.addWidget(b)
        row.addStretch(1)
        brief = str(load_pref(ENTRY_KIND_PREF, "detail")) == "brief"
        (self.b_brief if brief else self.b_full).setChecked(True)
        self.b_brief.toggled.connect(self._kind_changed)
        # 5.12.110: «نوع الفواتير المعتمد» من قائمة «عرض» يحوّله في الحال
        from ui import doc_layout
        doc_layout.bus().changed.connect(self._follow_kind)

    def _follow_kind(self):
        from ui.widgets.common import load_pref
        brief = str(load_pref(ENTRY_KIND_PREF, "detail")) == "brief"
        (self.b_brief if brief else self.b_full).setChecked(True)

    def is_brief(self):
        return self.b_brief.isChecked()

    def _kind_changed(self, *_):
        from ui.widgets.common import save_pref
        save_pref(ENTRY_KIND_PREF, "brief" if self.is_brief() else "detail",
                  self.user.get("username", ""))
        self._apply_entry_kind()
        self.o_no.setFocus()

    def _apply_entry_kind(self):
        brief = self.is_brief()
        for wd in self._o_brief:
            wd.setVisible(brief)
        for wd in self._o_detail:
            wd.setVisible(not brief)
        self.o_no.setMaximumWidth(320 if brief else 16777215)
        self.o_w.setMaximumWidth(200)
        self.recalc_wo()

    def _brief_typed(self, v):
        """وزنٌ كُتب في «مختصر» = وزنٌ مقيد: ذهبٌ بلا فصوصٍ ولا أحجار."""
        if self._syncing:
            return
        self._syncing = True
        try:
            self.o_small.setValue(0)
            self.o_big.setValue(0)
            self.o_gold.setValue(v)
        finally:
            self._syncing = False
        self.recalc_wo()

    def _page_karat(self):
        w = QtWidgets.QWidget()
        v = QtWidgets.QVBoxLayout(w)
        row = QtWidgets.QHBoxLayout()
        self.k_spins = {}
        for k in KARATS:
            s = wspin()
            s.valueChanged.connect(self.recalc_karat)
            self.k_spins[k] = s
            row.addLayout(_field(f"عيار {k} (جم)", s, 90))
        self.k_side = _Side()
        self.k_eq = big_label("")
        add = kit.PushButton("+ إضافة")
        add.clicked.connect(self.add_karat)
        row.addLayout(_field("الحالة", self.k_side, 250))
        row.addLayout(_field("", add, 100))
        v.addLayout(row)
        v.addWidget(self.k_eq)
        v.addStretch(1)
        enter_chain(self, [self.k_spins[k] for k in KARATS], self.add_karat)
        return w

    # ══════════════════ الجهة والطريقة ══════════════════
    def party_row(self):
        return self._acc.get(self.party.currentData())

    def on_party(self, *_):
        """اختيرت جهة: الذهب المشغول ← أرقام الباركود مباشرة."""
        self._apply_party()
        a = self.party_row()
        if a and a["code"] == ops.STOCK_CODE and self.pages.currentIndex() != M_WO:
            self.set_method(M_WO)

    def _apply_party(self):
        a = self.party_row()
        if not a:
            self.party_hint.setText("اختر الجهة أولاً.")
            return
        # 5.12.106: كل حسابٍ يقبل الذهب والنقد
        self.party_hint.setText("حساب ذهب ونقد")
        if self.pages.currentIndex() == M_WO:
            why = stock_home.wo_refusal(a["code"])
            self.party_hint.setText(
                f"⚠ لا تدخله أرقام الباركود: {why}" if why else
                f"أرقام الباركود تدخل «{a['name']}» — و0010 · 00010 تدخل "
                "«النواعم».")

    def set_method(self, mid):
        self.method_btns[mid].setChecked(True)
        # المختارة ممتلئةٌ بلون النظام، والبقية بإطارٍ فقط — بنمط النظام نفسه
        for k, b in self.method_btns.items():
            b.setObjectName("" if k == mid else "ghost")
            b.style().unpolish(b)
            b.style().polish(b)
            b.update()
        self.pages.setCurrentIndex(mid)
        titles = {M_WEIGHT: "③  الإدخال — الذهب والأجور مباشرة",
                  M_WO: "③  الإدخال — أرقام الباركود (تدخل المخزون)",
                  M_KARAT: "③  الإدخال — الأوزان بعياراتها"}
        self.b3.setTitle(titles[mid])
        if mid == M_WO:
            # 5.12.86: أرقام الباركود لأي حسابٍ يقبل الذهب — وبلا اختيارٍ
            # (أو حسابٍ لا يقبلها) فالذهب المشغول
            a = self.party_row()
            if not a or stock_home.wo_refusal(a["code"], a["balance_type"]):
                self._select_party(ops.STOCK_CODE)
            QtCore.QTimer.singleShot(0, self.o_no.setFocus)
        self._apply_party()

    def _select_party(self, code):
        for i in range(self.party.count()):
            if self.party.itemData(i) == code:
                self.party.blockSignals(True)
                self.party.setCurrentIndex(i)
                self.party.blockSignals(False)
                return True
        return False

    # ══════════════════ وزن وأجور ══════════════════
    def add_weight(self):
        try:
            a = self._need_party()
            g, c = self.w_gold.value(), self.w_wage.value()
            if g <= 0 and c <= 0:
                raise ValueError("أدخل الذهب أو الأجور")
            sg = self.w_side.sign()
            self.lines.append({
                "code": a["code"], "name": a["name"], "method": "وزن وأجور",
                "detail": self.w_desc.text().strip() or "—",
                "gold": round(sg * kv.store(g), 3), "cash": round(sg * c, 2),
                "desc": self.w_desc.text().strip() or "رصيد افتتاحي"})
            self.w_gold.setValue(0)
            self.w_wage.setValue(0)
            self.w_desc.clear()
            self.w_gold.setFocus()
            self.render()
        except Exception as e:
            err(self, e)

    # ══════════════════ عيارات ══════════════════
    def _karat_weights(self):
        return {k: s.value() for k, s in self.k_spins.items() if s.value() > 0}

    def recalc_karat(self):
        eq = ops.karat_eq18(self._karat_weights())
        self.k_eq.setText(f"المكافئ: {_nf.f2(kv.g(eq), sep=False)} {kv.unit()}")

    def add_karat(self):
        try:
            a = self._need_party()
            ws = self._karat_weights()
            if not ws:
                raise ValueError("أدخل وزناً لعيارٍ واحدٍ على الأقل")
            eq = ops.karat_eq18(ws)
            detail = " · ".join(f"عيار {k}: {_nf.f2(w, sep=False)}"
                                for k, w in sorted(ws.items(), reverse=True))
            sg = self.k_side.sign()
            self.lines.append({
                "code": a["code"], "name": a["name"], "method": "عيارات",
                "detail": detail, "gold": round(sg * eq, 3),
                # 5.12.111: كل عيارٍ بوزنه — صندوق الكسر يظهر بعياره في اللوحة
                "karats": {k: round(sg * w, 3) for k, w in ws.items()},
                "cash": 0.0, "desc": f"رصيد افتتاحي بالعيارات — {detail}"})
            for s in self.k_spins.values():
                s.setValue(0)
            self.k_spins[KARATS[0]].setFocus()
            self.render()
        except Exception as e:
            err(self, e)

    # ══════════════════ أرقام الباركود ══════════════════
    def _zoom_model(self):
        no = self.o_model.text().strip()
        if no:
            from ui.widgets.common import show_model_image
            show_model_image(self, no)

    def _clear_wo_fields(self):
        self.o_model.clear()
        for s in (self.o_gold, self.o_small, self.o_big):
            s.setValue(0)
        self.o_wage.setValue(kv.rate(config.DEFAULT_WAGE_PER_GRAM))
        self.rate = config.STONE_DISCOUNT_RATE

    def lookup_wo(self):
        no = inventory.clean_no(self.o_no.text())
        if no != self.o_no.text():
            self.o_no.setText(no)        # «١٠٠١» هو 1001 نفسه
        if not no or no == getattr(self, "_last_no", None):
            return                 # الرقم نفسه: لا تُمسّ بياناتٌ عدّلها المستخدم
        self._last_no = no
        self._clear_wo_fields()    # رقمٌ آخر: لا تبقى أوزان الرقم السابق
        with db(readonly=True) as c:
            r = ops.wo_info(c, no)
        st, row = r["state"], r["row"]
        if st == "bulk":
            self.o_model.setText(inventory.ITALIAN_MODEL)
            self.o_state.setText(f"✦ {no} رقمٌ تجميعي — يدخل «النواعم» "
                                 "ويتكرّر. اكتب وزنه.")
            return
        if st == "used":
            self.o_state.setText(f"⚠ الباركود {no} مسجّلٌ في هذه السنة من قبل.")
            return
        if st == "prev" and row:
            self.o_model.setText(str(row.get("model_no") or ""))
            self.o_gold.setValue(kv.g(float(row.get("gold_weight") or 0)))
            self.o_small.setValue(kv.g(float(row.get("small_stones") or 0)))
            self.o_big.setValue(kv.g(float(row.get("big_stones") or 0)))
            self.o_wage.setValue(kv.rate(float(row.get("wage_per_gram") or 0)))
            try:
                self.rate = float(row.get("discount_rate"))
            except (TypeError, ValueError):
                self.rate = config.STONE_DISCOUNT_RATE
            sold = (" (أُخرج من الخزنة)" if row.get("is_deleted") else
                    " (كان مباعاً)" if row.get("status") == "sold" else "")
            if row.get("part"):          # بِيع جزءٌ منه: الوزن هو الباقي
                sold = (f" (بِيع جزءٌ منه — وزنه كان "
                        f"{_nf.f2(kv.g(row['part']))} {kv.unit()} وهذا "
                        "الباقي)")
            yr = f" من سنة {r['year']}" if r.get("year") else ""
            self.o_state.setText(f"✔ بياناته المحفوظة{yr}{sold}: الموديل "
                                 f"{row.get('model_no') or '—'} — راجعها ثم أضِف.")
            self.recalc_wo()
            if self.is_brief() and self.o_w.hasFocus():
                self.o_w.selectAll()      # الوزن المحفوظ — يُكتب فوقه مباشرة
            return
        self.o_state.setText(f"رقمٌ جديد ({no}) — "
                             + ("اكتب وزنه." if self.is_brief()
                                else "اكتب بياناته."))

    def recalc_wo(self):
        reg = gold_math.registered_weight(self.o_gold.value(), self.o_small.value(),
                                          self.o_big.value(), self.rate)
        self.o_reg.setText(_nf.f2(reg, sep=False))
        # وزن «مختصر» يتبع بيانات الرقم المحفوظة (من السنة السابقة) — ولا
        # تُمسّ تفاصيلها ما لم يُكتب وزنٌ غيره
        if not self._syncing:
            self._syncing = True
            try:
                self.o_w.setValue(reg)
            finally:
                self._syncing = False

    def add_wo(self):
        try:
            no = inventory.clean_no(self.o_no.text())
            if not no:
                raise ValueError("أدخل الباركود")
            bulk = inventory.is_bulk_no(no)
            a = self._need_party()
            why = "" if bulk else stock_home.wo_refusal(
                a["code"], a["balance_type"])
            if why:
                raise ValueError(f"لا تدخل أرقام الباركود «{a['name']}»: {why}")
            if not bulk:
                if any(w["wo_no"] == no for w in self.wos):
                    raise ValueError(f"الباركود {no} مضافٌ في الدفعة")
                with db(readonly=True) as c:
                    if ops.wo_info(c, no)["state"] == "used":
                        raise ValueError(f"الباركود {no} مسجّلٌ في هذه السنة")
            if self.o_gold.value() + self.o_small.value() + self.o_big.value() <= 0:
                raise ValueError("اكتب الوزن" if self.is_brief() else
                                 "أدخل وزناً واحداً على الأقل")
            self.wos.append({
                "wo_no": no, "model_no": self.o_model.text().strip(),
                "gold": self.o_gold.value(), "small_stones": self.o_small.value(),
                "big_stones": self.o_big.value(), "discount_rate": self.rate,
                "wage_per_gram": self.o_wage.value(), "bulk": bulk,
                "code": a["code"], "name": a["name"]})
            self.o_no.clear()
            self._clear_wo_fields()
            self._last_no = None
            self.o_state.setText("أُضيف ✔ — اكتب الرقم التالي.")
            self.o_no.setFocus()
            self.render()
        except Exception as e:
            err(self, e)

    def import_prev_stock(self):
        """أطقم الخزنة في السنة السابقة ← أسطر الدفعة (5.11.18)."""
        try:
            from services import year_db
            if not year_db.prev_in_stock():
                info(self, "لا أطقم في خزنة السنة السابقة — أو هذه أول سنة"
                           " (لا سنة سابقة مستقلة).\n\nاكتب أرقامها في"
                           " «الباركود»: تظهر بياناتها المحفوظة وأوزانها"
                           " وموديلاتها ولو بِيعت أو أُخرجت من الخزنة.")
                return
            with db(readonly=True) as c:
                new = ops.prev_stock(c, {w["wo_no"] for w in self.wos})
            for r in new:
                try:
                    rate = float(r.get("discount_rate"))
                except (TypeError, ValueError):
                    rate = config.STONE_DISCOUNT_RATE
                # كل طقمٍ يعود إلى حسابه نفسه في السنة السابقة (5.12.86)
                self.wos.append({
                    "wo_no": r["work_order_no"], "model_no": r["model_no"],
                    "gold": kv.g(float(r.get("gold_weight") or 0)),
                    "small_stones": kv.g(float(r.get("small_stones") or 0)),
                    "big_stones": kv.g(float(r.get("big_stones") or 0)),
                    "discount_rate": rate,
                    "wage_per_gram": kv.rate(float(r.get("wage_per_gram") or 0)),
                    "bulk": False, "code": r["home_code"],
                    "name": r["home_name"]})
            self.render()
            part = sum(1 for r in new if r.get("part"))
            bulk = " · ".join(f"{no}: {_nf.f2(kv.g(w))} {kv.unit()}"
                              for no, w in year_db.prev_bulk())
            info(self, (f"أُضيف {len(new)} طقماً من خزنة السنة السابقة"
                        " ببياناتها — راجعها ثم «💾 ترحيل الأرصدة"
                        " الافتتاحية»." if new else
                        "كل أطقم خزنة السنة السابقة أُدخلت من قبل — لا جديد"
                        " يُضاف.")
                 + (f"\n\n• منها {part} بِيع جزءٌ منه: دخل بوزنه الباقي."
                    if part else "")
                 + (f"\n\n• رصيد النواعم كان {bulk} — اكتبه بيدك إن لم"
                    " تكن أدخلته." if bulk else ""))
        except Exception as e:
            err(self, e)

    # ══════════════════ الدفعة ══════════════════
    def _need_party(self):
        a = self.party_row()
        if not a:
            raise ValueError("اختر الجهة أولاً (①)")
        return a

    def _wo_reg(self, w):
        return gold_math.registered_weight(w["gold"], w["small_stones"],
                                           w["big_stones"], w["discount_rate"])

    def render(self):
        rows = []
        for ln in self.lines:
            g, c = kv.g(ln["gold"]), ln["cash"]
            rows.append((ln["name"], ln["method"], ln["detail"],
                         _nf.f2(g) if g > 0 else "", _nf.f2(-g) if g < 0 else "",
                         _nf.f2(c) if c > 0 else "", _nf.f2(-c) if c < 0 else ""))
        for w in self.wos:
            reg = self._wo_reg(w)
            where = ("النواعم" if w["bulk"] else
                     w.get("name") or "الذهب المشغول")
            rows.append((where, "باركود",
                         f"{w['wo_no']}" + (f" · {w['model_no']}" if w["model_no"]
                                             else ""),
                         _nf.f2(reg), "", "", ""))
        fill(self.grid, COLS, rows)
        hh = self.grid.horizontalHeader()
        for i in (0, 2):
            hh.setSectionResizeMode(i, QtWidgets.QHeaderView.Stretch)
        hh.setSectionResizeMode(1, QtWidgets.QHeaderView.ResizeToContents)
        gd = sum(kv.g(x["gold"]) for x in self.lines if x["gold"] > 0) \
            + sum(self._wo_reg(w) for w in self.wos)
        gc = sum(-kv.g(x["gold"]) for x in self.lines if x["gold"] < 0)
        cd = sum(x["cash"] for x in self.lines if x["cash"] > 0)
        cc = sum(-x["cash"] for x in self.lines if x["cash"] < 0)
        self.totals.setText(
            f"{len(self.lines)} رصيد جهة · {len(self.wos)} باركود   |   "
            f"ذهب: مدين {_nf.f2(gd)} · دائن {_nf.f2(gc)} {kv.unit()}   |   "
            f"أجور: مدين {_nf.f2(cd)} · دائن {_nf.f2(cc)} ريال")
        self.btn_post.setEnabled(bool(self.lines or self.wos))

    def remove_row(self):
        i = self.grid.currentRow()
        if 0 <= i < len(self.lines):
            self.lines.pop(i)
        elif 0 <= i - len(self.lines) < len(self.wos):
            self.wos.pop(i - len(self.lines))
        else:
            return
        self.render()

    def post(self):
        if not (self.lines or self.wos):
            err(self, "أضف رصيداً واحداً على الأقل")
            return
        party = [{"code": x["code"], "gold": x["gold"], "cash": x["cash"],
                  "desc": x["desc"], "karats": x.get("karats")}
                 for x in self.lines]
        wos = [{"wo_no": w["wo_no"], "model_no": w["model_no"] or None,
                "code": w.get("code") or ops.STOCK_CODE,
                "gold": kv.store(w["gold"]),
                "small_stones": kv.store(w["small_stones"]),
                "big_stones": kv.store(w["big_stones"]),
                "discount_rate": w["discount_rate"],
                "wage_per_gram": kv.rate_store(w["wage_per_gram"]),
                "notes": "رصيد افتتاحي"} for w in self.wos]
        try:
            with db(readonly=True) as conn:
                twice = ops.warn_text(ops.already(conn, party, wos))
        except Exception:                        # noqa: BLE001
            twice = ""
        if not ask(self, f"ترحيل {len(self.lines)} رصيد جهة و{len(self.wos)} "
                         f"باركود بتاريخ {dstr(self.date)}؟{twice}"):
            return
        try:
            with db() as conn:
                res = ops.post(conn, party, wos, dstr(self.date),
                               self.user["username"])
        except Exception as e:
            err(self, e)
            return
        msg = ["تم ترحيل الأرصدة الافتتاحية ✔"]
        if res["entry_id"]:
            msg.append(f"• أرصدة الجهات: القيد رقم {res['entry_id']}")
        if res["wo_entry_id"]:
            msg.append(f"• أرقام الباركود: {res['wo_count']} بوزنٍ مقيد "
                       f"{_nf.f2(kv.g(res['wo_registered']), sep=False)} "
                       f"{kv.unit()} — متاحةٌ للبيع الآن")
            if len(res["wo_entries"]) > 1:
                msg += [f"   – {nm}: {n} رقم (القيد {eid})"
                        for nm, eid, n in res["wo_entries"]]
        # 5.12.90: الدفعة كلها في ورقةٍ واحدة — أرصدة الجهات وأرقام الباركود
        ids = [i for i in [res["entry_id"]]
               + [eid for _nm, eid, _n in res["wo_entries"]] if i]
        self.lines, self.wos = [], []
        self.refresh()
        posted(self, "\n".join(msg), "opening_entry", ids[0], entries=ids)

    def open_docs(self):
        """العمليات المرحّلة في هذه السنة — وطباعة كل عمليةٍ وكل حساب."""
        try:
            from ui.opening_docs_dialog import OpeningDocsDialog
            OpeningDocsDialog(self).exec_()
        except Exception as e:
            err(self, e)

    def refresh(self):
        with db(readonly=True) as conn:
            accs = [dict(a) for a in list_postable(conn)]
            snap = inventory.stock_snapshot(conn)
        self._acc = {a["code"]: a for a in accs}
        reload_combo(self.party, accs, lambda a: f"{a['code']} — {a['name']}",
                     id_key="code")
        yr = ""
        try:
            from services import tenant_db, work_year
            y = work_year.year()
            yr = f"سنة {y}" + (" (مستقلة)" if tenant_db.active_year() else "") + " · "
        except Exception:
            pass
        self.head.setText(
            f"{yr}الذهب المشغول حالياً: "
            f"{_nf.f2(kv.g(snap['mashghool_gold']), sep=False)} {kv.unit()} "
            f"({snap['wo_count']} طقم)")
        self._apply_party()
        self.render()
