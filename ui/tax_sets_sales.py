# -*- coding: utf-8 -*-
"""المبيعات الضريبية بالأطقم (5.5) — فاتورةٌ تخرج بها الأطقم من الخزنة.

**نوع الفاتورة يُختار أولاً** (5.5.1):
  * ضريبية — لمحلٍ أو شركة برقمها الضريبي (إلزامي).
  * مبسطة — لعميلٍ فرد: من الدليل، أو «عميل نقدي» بلا حساب يُكتب اسمه
    وجواله على الفاتورة، ويدفع في الحال (نقداً أو شبكة).

الإدخال: الباركود ← العدد ← الوزن ← العيار ← الأجر (أو سعر الطقم) —
وEnter يُنزل السطر. الوزن هو **وزن الذهب المقيد** وحده، والعيار عيار
السطر: به يُكتب الوزن والأجر ويُعرضان. والمحاسبة في `models.tax_invoices`:

* الفاتورة فاتورة بيعٍ حقيقية: الأطقم تخرج من خزنتها، وتظهر في كشف العميل
  وحركة الطقم والإقرار الضريبي. وطريقة الدفع تُكتب على الفاتورة فقط —
  والسداد بسند قبضٍ يدوي من «سندات قبض/صرف» (5.8.2).
* **الإشعار الدائن = مرتجع مبيعات**: يُختار من فاتورةٍ ضريبية سابقة،
  فتعود أطقمه للخزنة ويظهر في كشف الحساب «مرتجع مبيعات» بسعر الأصل،
  ويُخصم من حساب العميل (والردّ النقدي بسند صرفٍ يدوي).
* الفاتورة الضريبية لا تُعدَّل بعد إصدارها — التصحيح بالإشعار وحده.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

import config
from database.database import db
from models import entities, inventory
from models import tax_invoices as tx
from services import karat_view as kv
from ui import tax_trade_kit as tk
from ui.widgets.common import (confirm_post, date_after_edit, date_edit,
                               dstr, enter_chain,
                               err, guard_click, make_table, mspin, num_item,
                               posted, reload_combo, row_action_buttons,
                               search_combo, text_item)
from ui.widgets.table_fit import fit_columns

CREDIT_REASONS = ("مرتجع أطقم من العميل", "إلغاء جزئي للفاتورة",
                  "خطأ في الوزن أو السعر", "إلغاء الفاتورة كاملة")
KIND_LABEL = {"sale": "فاتورة", "sale_return": "مرتجع (إشعار دائن)"}
SUB_SHORT = {"standard": "ضريبية", "simplified": "مبسطة"}
WALKIN = 0                     # بند «عميل نقدي» في قائمة المشتري
MODE_PREF = "tax_sales_line_mode"   # 5.8.0: آخر مصدرٍ اختاره المستخدم
VAT_PREF = "tax_sales_vat_kind"     # 5.12.83: «ضريبية / عادية» — يبقى محفوظاً


def _wo_pieces(wo):
    try:
        return max(1, int(wo["pieces"] or 1))
    except (KeyError, IndexError, TypeError, ValueError):
        return 1


def _buyer_label(row):
    """اسم المشتري في القوائم والسجل: الفرد باسمه المكتوب على الفاتورة."""
    name = (row.get("buyer_name") or "").strip()
    return name or row.get("customer_name") or "—"


@tk.vat_scoped
class SetsInvoiceTab(tk.PlainLine, tk.LinePhotos, QtWidgets.QWidget):
    """فاتورةٌ ضريبية (أو مبسطة) بالأطقم من الخزنة — أو «عادية» بلا ضريبة
    (5.12.83: تُحذف وتُعدَّل من تبويب «الفواتير العادية»). و`ret=True`
    (5.12.88): مرتجع مبيعاتٍ **عادي** بالإدخال نفسه (الوزن أو الأجور)."""

    # 5.8.1: «رقم الباركود/الصنف» بدل الباركود، ولا عمود موديل
    # 5.12.79: «الصورة» بعد «م» — كما في شاشة المبيعات والمرتجع
    COLS = ["", "م", "الصورة", tk.ITEM_NO, "العدد", "الوزن", "العيار",
            "سعر الجرام", "الأجر/جم", "قيمة الذهب", "قبل الضريبة",
            tk.VAT_HEAD, tk.INCL_HEAD]
    C_PIC = 2
    C_GP, C_RATE, C_GV, C_NET = 7, 8, 9, 10
    # 5.12.24: الضريبة بعد الأجور ثم «شامل الضريبة» — الصافي النهائي
    C_VAT, C_INCL = 11, 12

    def __init__(self, user, new_customer=None, ret=False):
        super().__init__()
        self.user = user
        self.ret = bool(ret)
        self._new_customer = new_customer
        self.items = []
        self._wo = None              # الطقم المستدعى في سطر الإدخال
        self._avail18 = 0.0          # الباقي منه في الخزنة (مكافئ 18)
        self._wage18 = 0.0
        self._k_shown = int(kv.active())
        self._parties = []
        self._plain_state = False
        self._editing = None         # 5.12.83: فاتورةٌ عادية قيد التعديل
        self._auto_T = 0.0           # 5.12.111: «تلقائية» — الإجمالي المكتوب
        self._auto_res = None
        self._gp_ref = None          # (سعر الجرام كما كُتب، عياره)
        # 5.12.113 «تلقائية»: آخر ما كُتب في السطر — الأجر فيُحسب الوزن، أو
        # الوزن فيُحسب الأجر؛ والوزن المحسوب بدقّته وراء خانة المنزلتين
        self._auto_by = ""
        self._auto_w18 = 0.0
        self._auto_wage = 0.0        # أجر الجرام المكتوب (مكافئ 18) للفاتورة
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        self.btn_post = kit.PushButton("✔ ترحيل الفاتورة")
        self.btn_post.setObjectName("primary")
        self.btn_post.setMinimumHeight(40)
        self.btn_post.clicked.connect(self.post)
        lay.addWidget(self._build_edit_bar())
        lay.addWidget(self._build_header())
        lay.addWidget(self._build_entry())
        lay.addWidget(self._build_items(), 1)
        b_clear = kit.PushButton("تفريغ")
        b_clear.setObjectName("ghost")
        b_clear.clicked.connect(self.clear)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.btn_post, 1)
        row.addWidget(b_clear)
        lay.addLayout(row)
        self.pricing.changed.connect(self._pricing_changed)
        from ui.widgets.common import load_pref
        if self.ret:                 # المرتجع العادي: عاديٌّ وبالإدخال اليدوي
            self.vat_kind.set_plain(True)
            self.kind_field.setVisible(False)
            self.mode_field.setVisible(False)
        self.src_mode.set_mode("free" if self.ret else str(
            load_pref(MODE_PREF, "free") or "free"))
        self.src_mode.changed.connect(self._mode_changed)
        self._plain_state = self.vat_kind.is_plain()
        self.pricing.set_plain(self._plain_state)
        self.vat_kind.changed.connect(self._vat_kind_changed)
        self._apply_plain()
        self._type_changed()
        self._pricing_changed()
        self._mode_changed(initial=True)

    # ══════════ نوع الفاتورة: ضريبية · عادية (5.12.83) ══════════
    def _plain(self):
        return bool(getattr(self, "_plain_state", False))

    def _doc_label(self):
        return ("مرتجع مبيعات عادي" if self.ret else
                "فاتورة مبيعات عادية" if self._plain()
                else tx.SUBTYPE_LABEL[self._subtype()])

    def _vat_kind_changed(self):
        plain = self.vat_kind.is_plain()
        if plain == self._plain_state:
            return
        if plain and self._incl():
            # «شامل الضريبة» يُفصل أولاً بنسبة الضريبية — ثم تصير عادية
            self.pricing.set_values(self.pricing.pricing(),
                                    self.pricing.price.value(),
                                    self.pricing.karat.currentData())
        self._plain_state = plain
        self.pricing.set_plain(plain)
        self._apply_plain()
        self._type_changed()
        self._pricing_changed()

    def _apply_plain(self):
        plain = self._plain()
        self.types_field.setVisible(not plain)
        self.l_vat.setVisible(not plain and not self._auto_on())
        self.e_vat.setVisible(not plain and not self._auto_on())
        self.tbl.setColumnHidden(self.C_VAT, plain)
        self.tbl.setColumnHidden(self.C_INCL, plain)
        self.totals.set_plain(plain)
        # 5.12.85: الضريبية بتاريخ اليوم مقفلاً — والعادية تاريخها حرّ
        tk.lock_today(self.date, not plain)
        self.e_net.setToolTip(
            "اكتب المبلغ (الأجور) وحده بلا وزن — أو مع الوزن فيُحسب منه"
            " الأجر للجرام" if plain else
            "اكتب مبلغ السطر شاملاً الضريبة — يُحسب منه الأجر تلقائياً"
            " (قبل الضريبة = المبلغ ÷ 1.15)")
        self._wo_hint()

    def _wo_hint(self):
        self.e_wo.setPlaceholderText(
            ("اختياري — رقم أو وصف" if self._plain() else
             "اكتب الرقم كما تريده (ولو تكرّر)") if self._free()
            else "امسح الباركود أو اكتب الرقم")

    def _build_edit_bar(self):
        self.edit_bar = QtWidgets.QFrame()
        self.edit_bar.setObjectName("card")
        self.edit_lbl = QtWidgets.QLabel("")
        self.edit_lbl.setWordWrap(True)
        b = kit.PushButton("إلغاء التعديل")
        b.setObjectName("ghost")
        b.clicked.connect(self.cancel_edit)
        h = QtWidgets.QHBoxLayout(self.edit_bar)
        h.setContentsMargins(8, 4, 8, 4)
        h.addWidget(self.edit_lbl, 1)
        h.addWidget(b)
        self.edit_bar.setVisible(False)
        return self.edit_bar

    def _set_editing(self, ed):
        was = self._editing
        self._editing = ed
        self.edit_bar.setVisible(bool(ed))
        if was and not ed and not self.ret:
            self.vat_kind.restore()     # يعود الاختيار المحفوظ
        if was and not ed:
            date_after_edit(self.date)
            self.pricing.drop_temp()     # 5.12.111: طريقة الفاتورة القديمة
        self.vat_kind.setEnabled(not ed)
        self.src_mode.setEnabled(not ed)
        if ed:
            self.edit_lbl.setText(
                "✏ تعديل " + ("المرتجع العادي" if self.ret else
                              "الفاتورة العادية")
                + f" {ed['no']} — عدّل الأسطر والبيانات"
                " ثم «حفظ التعديل»: يُستبدل المستند برقمه نفسه.")
        self._type_changed_button()

    def cancel_edit(self):
        self._set_editing(None)
        self.clear()

    def load_plain(self, invoice_id):
        """(5.12.83) يعيد فاتورةً عادية إلى الشاشة لتعديلها."""
        from models import line_photos
        from models import tax_free as _tf
        with db(readonly=True) as conn:
            if not tx.is_plain(conn, invoice_id):
                raise ValueError("التعديل هنا للفواتير العادية (بلا ضريبة)"
                                 " وحدها — الضريبية لا تُعدَّل")
            r = dict(conn.execute("SELECT * FROM invoices WHERE id=?",
                                  (int(invoice_id),)).fetchone())
            if r["is_deleted"] or r["kind"] != (
                    "sale_return" if self.ret else "sale"):
                raise ValueError("المستند محذوف أو ليس "
                                 + ("مرتجع" if self.ret else "فاتورة")
                                 + " مبيعات")
            free = bool(r.get("free_lines"))
            items = []
            if free:
                for ln in _tf.lines_of(conn, r["id"]):
                    p = line_photos.tax_line_photo(conn, r["id"],
                                                   ln["line_no"])
                    if float(ln["weight"] or 0) <= 0:
                        items.append(self._amount_item(
                            ln["wo_no"], float(ln["wages"] or 0),
                            int(ln["karat"] or kv.active()), True, p))
                        continue
                    items.append({
                        "wo_id": None, "wo_no": ln["wo_no"],
                        "model": ln["model_no"] or "", "bulk": False,
                        "free": True, "pieces": int(ln["pieces"] or 1),
                        "w18": float(ln["weight"]), "avail18": 0.0,
                        "karat": int(ln["karat"] or kv.active()),
                        "wage18": float(ln["wage_per_gram"] or 0),
                        "gold_price": float(ln["gold_price"] or 0),
                        "piece_price": float(ln["piece_price"] or 0),
                        "wo": {"id": None, "work_order_no": ln["wo_no"],
                               "bulk": False},
                        **({"photo": str(p)} if p else {})})
            else:
                for n, it in enumerate(conn.execute(
                        "SELECT it.*, w.work_order_no, w.model_no,"
                        " COALESCE(w.is_bulk,0) bulk,"
                        " COALESCE(w.is_service,0) svc FROM invoice_items it"
                        " JOIN work_orders w ON w.id=it.work_order_id"
                        " WHERE it.invoice_id=? ORDER BY it.id", (r["id"],)),
                        1):
                    if it["svc"]:        # 5.12.88: «مبلغ فقط»
                        items.append(self._amount_item(
                            (it["line_note"] or "").strip()
                            or _tf.ONLY_WAGES, float(it["wages"] or 0),
                            int(kv.active()), False,
                            line_photos.tax_line_photo(conn, r["id"], n)))
                        continue
                    wo = dict(conn.execute(
                        "SELECT * FROM work_orders WHERE id=?",
                        (it["work_order_id"],)).fetchone())
                    wo["bulk"] = bool(it["bulk"])
                    p = line_photos.path_for(conn, r["id"],
                                             it["work_order_id"])
                    w18 = float(it["registered_weight"])
                    items.append({
                        "wo_id": it["work_order_id"],
                        "wo_no": it["work_order_no"],
                        "model": it["model_no"] or "",
                        "bulk": bool(it["bulk"]), "free": False,
                        "pieces": int(it["pieces"] or 1), "w18": w18,
                        "avail18": w18,
                        "karat": int(it["karat"] or kv.active()),
                        "wage18": float(it["wage_per_gram"] or 0),
                        "gold_price": float(it["gold_price"] or 0),
                        "piece_price": float(it["piece_price"] or 0),
                        "wo": wo, **({"photo": str(p)} if p else {})})
        self.vat_kind.set_plain(True)
        self.src_mode.blockSignals(True)       # لا يتغيّر المصدر المحفوظ
        self.src_mode.set_mode("free" if free else "vault")
        self.src_mode.blockSignals(False)
        self._mode_changed(initial=True)
        self.pricing.set_values(r["pricing"], r.get("gold_price") or 0,
                                r.get("price_karat") or 0)
        self.date.setDate(QtCore.QDate.fromString(r["invoice_date"],
                                                  "yyyy-MM-dd"))
        with db(readonly=True) as conn:
            walk = tx.is_walkin(conn, r["customer_id"])
        i = self.customer.findData(WALKIN if walk else r["customer_id"])
        if i >= 0:
            self.customer.setCurrentIndex(i)
        self._on_customer()
        if walk:
            self.w_name.setText(r.get("buyer_name") or "")
            self.w_phone.setText(r.get("buyer_phone") or "")
        j = self.pay.cb.findData(r.get("pay_account_id")
                                 if r.get("pay_account_id") else tk.CREDIT)
        if j >= 0:
            self.pay.cb.setCurrentIndex(j)
        if free and r.get("source_account_id"):
            k = self.acc.findData(int(r["source_account_id"]))
            if k >= 0:
                self.acc.setCurrentIndex(k)
        self.notes.setText(r.get("description") or "")
        self.disc.blockSignals(True)
        self.disc.setValue(float(r.get("discount") or 0))
        self.disc.blockSignals(False)
        self.items = items
        self._clear_entry()
        self._set_editing({"id": r["id"], "no": r["invoice_no"],
                           "entry_id": r["entry_id"], "free": free})
        self._render()

    # ══════════ المصدر: يدوي حر · من أطقم الخزنة (5.8.0) ══════════
    def _free(self):
        return self.src_mode.is_free()

    def _mode_changed(self, initial=False):
        free = self._free()
        if not initial:
            from ui.widgets.common import save_pref
            save_pref(MODE_PREF, self.src_mode.mode(),
                      (self.user or {}).get("username"))
            if self.items:
                self.items = []
            self._clear_entry()
        self.acc_field.setVisible(free)
        self._wo_hint()
        self.e_reg.setToolTip(
            "وزن الذهب بعيار السطر — تكتبه بيدك" if free else
            "وزن الذهب بعيار السطر — الباقي في الخزنة مقترحاً؛ أقلّ "
            "منه = بيع جزءٍ من الطقم")
        self._show_balance()
        self._render()

    def _show_balance(self):
        if not self._free() or self.acc.currentData() is None:
            self.acc_bal.setText("")
            return
        try:
            with db(readonly=True) as conn:
                self.acc_bal.setText(tk.balance_text(conn,
                                                     self.acc.currentData()))
        except Exception:                            # noqa: BLE001
            self.acc_bal.setText("")

    # ══════════ ① بيانات الفاتورة (5.8.1: صفّان بعناوين فوق الخانات) ══════════
    def _build_header(self):
        box = tk.section("① بيانات المرتجع" if self.ret else
                         "① بيانات الفاتورة")
        self.b_std = kit.RadioButton("ضريبية (شركة)")
        self.b_std.setToolTip("المشتري منشأةٌ برقمها الضريبي — تخصم ضريبة "
                              "هذه الفاتورة من إقرارها")
        self.b_simple = kit.RadioButton("مبسطة (فرد)")
        self.b_simple.setToolTip("لفردٍ بلا رقمٍ ضريبي: من الدليل، أو «عميل "
                                 "نقدي» يُكتب اسمه على الفاتورة")
        grp = QtWidgets.QButtonGroup(self)
        grp.addButton(self.b_std)
        grp.addButton(self.b_simple)
        self.b_std.setChecked(True)
        self.b_std.toggled.connect(lambda *_: self._type_changed())
        self.date = date_edit()
        # 5.8.4: أي حساب — عميل · مورد · جهة أخرى · نوعٌ أنشأه المستخدم
        self.customer = search_combo("اكتب اسم الحساب…")
        self.customer.currentIndexChanged.connect(self._on_customer)
        self.b_new = kit.PushButton("+ جديد")
        self.b_new.setObjectName("ghost")
        self.b_new.setToolTip("حسابٌ جديد: اختر نوعه (عميل · مورد · جهة …)"
                              " واكتب اسمه")
        self.b_new.clicked.connect(self.new_customer)
        self.w_name = kit.LineEdit()
        self.w_name.setPlaceholderText("اسم المشتري (يُطبع على الفاتورة)")
        self.w_phone = kit.LineEdit()
        self.w_phone.setPlaceholderText("الجوال (اختياري)")
        self.walkin_box = QtWidgets.QWidget()
        wl = QtWidgets.QHBoxLayout(self.walkin_box)
        wl.setContentsMargins(0, 0, 0, 0)
        wl.addWidget(self.w_name, 2)
        wl.addWidget(self.w_phone, 1)
        # 5.12.111: طريقتان فقط — «حرة» (الأجر فقط كما كانت) و«تلقائية»
        self.pricing = tk.PricingBox(with_price=False, sales=True)
        # «تلقائية»: إجمالي الفاتورة شاملاً الضريبة — يُكتب مرةً للفاتورة
        self.e_total = kit.LineEdit()
        self.e_total.setPlaceholderText("إجمالي الفاتورة")
        self.e_total.setToolTip(
            "اكتب إجمالي الفاتورة شاملاً الضريبة — والنظام يستخرج الضريبة"
            " وقيمة الذهب (الوزن × سعر الجرام)، والأجور = الفرق")
        self.e_total.textEdited.connect(self._total_edited)
        tk.select_on_focus(self.e_total)
        # 5.8.1: الدفع «آجل» أو صندوقٌ/بنكٌ يُبحث عنه من شجرة الحسابات
        self.pay = tk.PayCombo("آجل — على حساب المشتري",
                               username=(self.user or {}).get("username", ""))
        self.notes = kit.LineEdit()
        self.notes.setPlaceholderText("اختياري")
        # 5.8.0: مصدر الأصناف — يدوي حر (افتراضي) أو من أطقم الخزنة
        self.src_mode = tk.ModeBox("من أطقم الخزنة")
        self.acc = kit.ComboBox()
        self.acc.setToolTip("الحساب الذي يخرج منه وزن الإدخال اليدوي — "
                            "مخزون الذهب افتراضاً (يقبل السالب)")
        self.acc.currentIndexChanged.connect(lambda *_: self._show_balance())
        self.acc_bal = QtWidgets.QLabel("")
        self.acc_bal.setObjectName("cardSub")
        self.disc = tk.discount_spin()
        self.disc.valueChanged.connect(lambda *_: self._render())
        # 5.12.116: خاناتٌ تضيق مع النافذة — فلا تنسحب الشاشة يميناً ويساراً
        for f in (self.notes, self.disc, self.e_total):
            f.setMinimumWidth(92)
        types = tk.hbox(self.b_std, self.b_simple, stretch=[0, 1])
        # 5.12.83: «ضريبية / عادية» — يبقى محفوظاً حتى يُغيَّر
        self.vat_kind = tk.VatKindBox(VAT_PREF,
                                      (self.user or {}).get("username", ""))
        self.types_field = tk.field("فئة الفاتورة", types)
        self.cust_field = tk.field(
            "الحساب", tk.hbox(self.customer, self.walkin_box,
                                      self.b_new, stretch=[3, 3, 0]))
        self.acc_field = tk.field("حساب المخزون", self.acc)
        self.acc_field.layout().addWidget(self.acc_bal)
        # 5.12.113: «الضريبة» — «نوع الفاتورة» (مفصّلة/مختصرة) في «⚙ عرض»
        self.kind_field = tk.field("الضريبة", self.vat_kind)
        self.mode_field = tk.field("الأصناف", self.src_mode)
        # 5.12.100: «طريقة الدفع» لا تظهر (طلب صاحب النظام) — الفاتورة على
        # حساب المشتري، والعميل النقدي بالصندوق الرئيسي ضمناً؛ والسداد كما
        # كان بسندٍ من «سندات قبض/صرف». تبقى الأداة مخفيّةً لتحمل قيمتها
        self.pay.setParent(box)
        self.pay.hide()
        r1 = tk.hbox(self.kind_field,
                     self.types_field, self.cust_field,
                     tk.field("التاريخ", self.date), stretch=[2, 2, 5, 1])
        # 5.12.111: «الإجمالي شامل الضريبة» مكان الخصم في «تلقائية» — لا
        # خصم مع إجماليٍّ مكتوب، ولا تتّسع الشاشة
        self.disc_field = tk.field("خصم نقدي (ريال)", self.disc)
        self.total_field = tk.field("الإجمالي شامل الضريبة", self.e_total)
        self.total_field.setVisible(False)
        r2 = tk.hbox(tk.field("طريقة التسعير", self.pricing),
                     self.mode_field, self.acc_field,
                     self.disc_field, self.total_field,
                     tk.field("البيان", self.notes),
                     stretch=[3, 3, 3, 1, 1, 2])
        v = QtWidgets.QVBoxLayout(box)
        v.setSpacing(6)
        v.addLayout(r1)
        v.addLayout(r2)
        return box

    # ══════════ ② سطر الإدخال ══════════
    def _build_entry(self):
        box = tk.section("② إدخال السطر المرتجع" if self.ret else
                         "② إدخال الصنف")
        self.e_wo = kit.LineEdit()
        self.e_wo.setPlaceholderText("امسح الباركود أو اكتب الرقم")
        self.e_wo.editingFinished.connect(self._lookup)
        self.e_pieces = kit.SpinBox()
        self.e_pieces.setRange(1, 999)
        self.e_pieces.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.e_pieces.setAlignment(QtCore.Qt.AlignCenter)
        self.e_reg = tk.wspin()
        self.e_reg.setToolTip("وزن الذهب بعيار السطر — الباقي في "
                              "الخزنة مقترحاً؛ أقلّ منه = بيع جزءٍ من الطقم")
        self.e_reg.valueChanged.connect(self._line_changed)
        self.e_reg.valueChanged.connect(self._auto_weight_typed)
        self.e_karat = tk.karat_combo()
        self.e_karat.currentIndexChanged.connect(self._karat_changed)
        # 5.8.1: لا خانة موديل — يبقى الحقل مخفياً للتوافق
        self.e_model = kit.LineEdit()
        self.e_model.setVisible(False)
        # سعر الجرام بعيار السطر — يبقى من سطرٍ لسطر (يظهر بالتسعير بالريال)
        self.e_gp = mspin()
        self.e_gp.setToolTip("سعر جرام الذهب بعيار هذا السطر — قيمة الذهب ="
                             " الوزن × سعر الجرام")
        self.e_gp.valueChanged.connect(self._line_changed)
        self.e_gp.valueChanged.connect(self._gp_typed)
        self.l_gp = tk.sub("سعر الجرام")
        self.e_rate = mspin()
        self.e_rate.valueChanged.connect(self._rate_typed)
        # 5.12.25: «الضريبة» بعد الأجر، ثم «شامل الضريبة» — يُكتب فيه المبلغ
        # شاملاً الضريبة بأي طريقة تسعير فيُحسب منه الأجر تلقائياً
        self.e_vat = kit.LineEdit()
        self.e_vat.setReadOnly(True)
        self.e_vat.setToolTip("ضريبة القيمة المضافة على السطر — تُحسب تلقائياً")
        self.l_vat = tk.sub(f"الضريبة {config.VAT_RATE * 100:g}%")
        self.e_net = kit.LineEdit()
        self.e_net.setToolTip("اكتب مبلغ السطر شاملاً الضريبة — يُحسب منه "
                              "الأجر تلقائياً (قبل الضريبة = المبلغ ÷ 1.15)")
        self.e_net.textEdited.connect(self._net_edited)
        tk.select_on_focus(self.e_net)
        self.e_net.returnPressed.connect(
            lambda: self.add_item() and self.e_wo.setFocus())
        self._incl_total = None          # إجمالي السطر الشامل إن كُتب بيده
        self._wage_from_incl = False     # الأجر حُسب من «شامل الضريبة»
        self._was_incl = False
        self._was_scaled = False         # الأجر المقترح شاملٌ الضريبة
        self.l_net = tk.sub("شامل الضريبة")
        self.l_rate = tk.sub("الأجر/جم")
        self.btn_add = kit.PushButton("+ إضافة سطر")
        self.btn_add.clicked.connect(self.add_item)
        # 5.12.79: «الصورة» — من الملفات أو تصويرها بالجوال (رمز QR)
        fields = [(tk.ITEM_NO, self.e_wo, 4), ("العدد", self.e_pieces, 1),
                  ("الوزن", self.e_reg, 2), ("العيار", self.e_karat, 2),
                  ("gp", self.e_gp, 2), (None, self.e_rate, 2),
                  ("vat", self.e_vat, 2), ("net", self.e_net, 2),
                  ("الصورة", self._make_pic(), 0)]
        g = QtWidgets.QGridLayout(box)
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(2)
        # عمود «سعر الجرام» يُطوى مع خانته في «الأجر فقط» — فلا فجوة
        self._egrid, self._gp_col = g, 4
        self._rate_col, self._vat_col, self._net_col = 5, 6, 7
        for c, (label, wd, st) in enumerate(fields):
            if wd is not self.pic:
                wd.setMinimumWidth(86)
            lbl = (self.l_rate if label is None else
                   self.l_gp if label == "gp" else
                   self.l_vat if label == "vat" else
                   self.l_net if label == "net" else tk.sub(label))
            g.addWidget(lbl, 0, c)
            g.addWidget(wd, 1, c)
            g.setColumnStretch(c, st)
        g.addWidget(self.btn_add, 1, len(fields))
        # 5.12.102: Enter والأسهم في الشاشة كلها — رأس الفاتورة (الحساب وما
        # بعده) ثم خانات السطر كلها حتى «شامل الضريبة»، تقدّماً ورجوعاً؛
        # والمخفي والمقفل يُتخطّى
        enter_chain(self, [self.customer, self.w_name, self.w_phone,
                           self.date, self.pricing.mode, self.acc, self.disc,
                           self.e_total, self.notes,
                           self.e_wo, self.e_pieces, self.e_reg, self.e_karat,
                           self.e_gp, self.e_rate, self.e_net],
                    on_last=self._enter_last,
                    require={self.e_wo: self._wo_ready}, within=self)
        return box

    def _build_items(self):
        box = tk.section("③ أصناف المرتجع" if self.ret else
                         "③ أصناف الفاتورة")
        self.tbl = make_table()
        self.tbl.setColumnCount(len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.setMinimumHeight(220)
        fit_columns(self.tbl, [7, 4, 5, 14, 5, 9, 6, 9, 9, 10, 10, 9, 11])
        self.tbl.cellClicked.connect(guard_click(self._pic_clicked, 0.3))
        self.totals = tk.TotalsRow("ضريبة المخرجات")
        self.hint = QtWidgets.QLabel("")
        self.hint.setObjectName("cardSub")
        self.hint.setWordWrap(True)
        v = QtWidgets.QVBoxLayout(box)
        v.addWidget(self.tbl, 1)
        v.addWidget(self.hint)
        v.addWidget(self.totals)
        return box

    # ══════════ النوع والمشتري ══════════
    def _std(self):
        return self.b_std.isChecked() and not self._plain()

    def _subtype(self):
        return "standard" if self._std() else "simplified"

    def _is_walkin(self):
        return (not self._std()) and self.customer.currentData() == WALKIN

    def _type_changed(self):
        std = self._std()
        self.cust_field.caption.setText("المحل / الشركة" if std
                                        else "العميل")
        self.b_new.setToolTip("منشأةٌ جديدة برقمها الضريبي" if std
                              else "عميلٌ فرد جديد في الدليل")
        self._type_changed_button()
        self._fill_parties()
        # تغيير النوع يبدأ المشتري من جديد — لا يبقى مشتري النوع الآخر
        if std:
            if hasattr(self.customer, "clear_selection"):
                self.customer.clear_selection()
            else:
                self.customer.setCurrentIndex(-1)
        else:
            self.customer.setCurrentIndex(0)
        self._on_customer()

    def _type_changed_button(self):
        if getattr(self, "_editing", None):
            self.btn_post.setText(f"✔ حفظ التعديل ({self._editing['no']})")
        elif self.ret:
            self.btn_post.setText("✔ ترحيل مرتجع المبيعات العادي")
        elif self._plain():
            self.btn_post.setText("✔ ترحيل الفاتورة العادية")
        else:
            self.btn_post.setText("✔ ترحيل الفاتورة الضريبية" if self._std()
                                  else "✔ ترحيل الفاتورة المبسطة")

    def _fill_parties(self):
        from services.fatoora import profile as pf
        rows = self._parties
        if self._std():
            # 5.12.24: كل الحسابات تظهر عند الكتابة — ذات الرقم الضريبي
            # أولاً، وما لا رقم له يُعلَّم ويرفضه الترحيل برسالةٍ تقول ما
            # يُفعل. كانت تُحذف من القائمة فيظنّ المستخدم أن البحث معطّل
            # («لا يظهر اسم الحساب عند كتابة أول حرف»)
            shown = sorted(rows, key=lambda r: not pf.valid_vat(
                r.get("vat") or ""))
        else:
            shown = [{"id": WALKIN, "name": "👤 عميل نقدي — بلا حساب"}] + rows

        def label(r):
            if not r.get("type"):
                return r["name"]
            t = tk.party_text(r)
            if self._std() and not pf.valid_vat(r.get("vat") or ""):
                t += "  ·  بلا رقم ضريبي"
            return t
        reload_combo(self.customer, shown, label)
        if not self._std() and self.customer.currentData() is None:
            self.customer.setCurrentIndex(0)

    def new_customer(self):
        if self._new_customer is None:
            return
        cid = self._new_customer(self, self._std())
        if cid:
            self.reload()
            i = self.customer.findData(cid)
            if i >= 0:
                self.customer.setCurrentIndex(i)

    def _on_customer(self, *_):
        from services.fatoora import profile as pf
        walk = self._is_walkin()
        self.walkin_box.setVisible(walk)
        # 5.8.1: العميل النقدي يدفع في الحال — لا «آجل» في قائمة الدفع
        self.pay.set_allow_credit(not walk)
        base = "الحساب"
        if walk:
            self.cust_field.caption.setText(
                base + " — عميل نقدي: اكتب اسمه وجواله")
            return
        cid = self.customer.currentData()
        if cid is None:
            self.cust_field.caption.setText(
                base if not self._std() else
                base + " — ذات الرقم الضريبي («+ جديد» لمنشأةٍ برقمها)")
            return
        if self._plain():
            self.cust_field.caption.setText(base)   # العادية: لا رقم ضريبي
            return
        try:
            from services.fatoora import ledger
            with db(readonly=True) as conn:
                b = pf.buyer(conn, cid) or {}
                live = ledger.enabled(conn)
            if self._std() and not pf.valid_vat(b.get("vat") or ""):
                txt = ("⚠ بلا رقم ضريبي — أضفه من «التكويد الموحّد» أو اختر"
                       " «مبسطة (فرد)»")
            elif self._std():
                txt = f"✔ الرقم الضريبي {b.get('vat') or '—'}"
                # العنوان يلزم المستند الإلكتروني وحده (الربط مع الهيئة)
                miss = pf.buyer_problems(b) if live else []
                if miss:
                    txt += " · ينقص عنوانه: " + "، ".join(miss)
            else:
                txt = "بلا رقم ضريبي للمشتري"
            self.cust_field.caption.setText(f"{base} — {txt}")
        except Exception as e:                       # noqa: BLE001
            self.cust_field.caption.setText(f"{base} — {e}")

    # ══════════ التسعير والعيار ══════════
    def _k(self):
        return int(self.e_karat.currentData() or kv.active())

    def _incl(self):
        return self.pricing.inclusive()

    def _gram_incl(self):
        """«سعر الجرام + الأجر شامل الضريبة» (5.12.110): الإجمالي الشامل هو
        ما يُكتب، والأجر للجرام صافٍ يُشتقّ منه بعد قيمة الذهب."""
        return self.pricing.gram_incl()

    def _scaled(self):
        """الأجر المقترح (`_wage18`) شاملٌ الضريبة؟ — في «الأجر/سعر الطقم
        شامل الضريبة» نعم، وفي «سعر الجرام + الأجر شامل الضريبة» صافٍ."""
        return self._incl() and not self._gram_incl()

    # ══════════ «تلقائية» (5.12.111) ══════════
    def _auto_on(self):
        """«تلقائية»: يُكتب إجمالي الفاتورة وسعر الجرام — والباقي محسوب."""
        return "pricing" in self.__dict__ and self.pricing.auto()

    def _total_edited(self, txt):
        self._auto_T = round(tk.num_text(txt), 2)
        self._render()
        self._auto_fill()

    def _ref_price(self, k):
        """سعر الجرام بالعيار `k` من السعر المكتوب بعياره (الذهب الخالص
        نفسه) — فلكل عيارٍ سعره."""
        gp, rk = self._gp_ref or (self.e_gp.value(), self._k())
        return round(float(gp) * int(k) / int(rk or k), 4) if gp else 0.0

    def _spread_gp(self):
        """سعر الجرام المكتوب لكل أسطر الفاتورة — كلٌّ بعياره."""
        for it in self.items:
            if not it.get("amount"):
                it["gold_price"] = self._ref_price(it["karat"])

    def _gp_typed(self, *_):
        self._gp_ref = (self.e_gp.value(), self._k())
        if self._auto_on():
            if self.items:
                self._spread_gp()
                self._render()
            self._auto_fill()

    # ══ 5.12.113: الأجر والوزن في «تلقائية» — يُكتب أحدهما فيظهر الآخر ══
    def _auto_room(self):
        """(قبل الضريبة للذهب وأجوره، سعر الجرام 18، أوزان الأسطر المضافة)."""
        net = tx.incl_doc_net(self._auto_T) if self._auto_T > 0 else 0.0
        net -= sum(float(it.get("amount") or 0) for it in self.items)
        gp, k = self._gp_ref or (self.e_gp.value(), self._k())
        gp18 = float(gp or 0) * 18.0 / int(k or 18)
        return (max(0.0, net), gp18,
                sum(float(it["w18"]) for it in self.items))

    def _auto_line(self):
        """آخر سطرٍ حُسب وزنه من الأجر — هو الذي يتبع الإجمالي؛ وإلا None."""
        return next((it for it in reversed(self.items)
                     if it.get("auto_w") and not it.get("amount")), None)

    @staticmethod
    def _auto_digits(free):
        """الوزن كما يُرحَّل: اليدوي 4 منازل، والخزنة 3."""
        return 4 if free else 3

    def _auto_weight_typed(self, *_):
        if not self._auto_on():
            return
        self._auto_by = "weight" if self.e_reg.value() > 0 else ""
        self._auto_w18 = 0.0
        self._auto_fill()

    def _auto_fill(self):
        """سطر الإدخال في «تلقائية»: كُتب الأجر ⇒ الوزن = قبل الضريبة ÷ (سعر
        الجرام + الأجر) ناقصاً أوزان الأسطر المضافة؛ أو كُتب الوزن (أو جاء من
        الباركود) ⇒ الأجر = قبل الضريبة ÷ الأوزان − سعر الجرام."""
        if not self._auto_on():
            return
        net, gp18, others = self._auto_room()
        ready = net > 0 and gp18 > 0
        if self._auto_by == "wage":
            a = self._wage18
            w = (net / (gp18 + a) - others) if ready and a > 0 else 0.0
            w = round(max(0.0, w), self._auto_digits(self._free()))
            self._auto_w18 = w
            self.e_reg.blockSignals(True)
            self.e_reg.setValue(kv.g(w, self._k()) if w else 0)
            self.e_reg.blockSignals(False)
        else:
            self._auto_w18 = 0.0
            w = self._w18() if self.e_reg.value() > 0 else 0.0
            if self._auto_line() is not None:
                a = self._auto_wage      # أجر الفاتورة كُتب — ووزن سطره يتبع
            else:
                a = (net / (others + w) - gp18) if ready and w > 0 else 0.0
            a = max(0.0, a) if w > 0 else 0.0
            self._wage18 = round(a, 6)
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(kv.rate(a, self._k()) if a else 0)
            self.e_rate.blockSignals(False)
        if not self.items:
            self.hint.setText(self._auto_preview(net, gp18, w, a))

    def _auto_preview(self, net, gp18, w, a):
        """توضيح السطر قبل إضافته — ما ينقص، أو كيف حُسب."""
        if self._auto_T <= 0:
            return "تلقائية: اكتب «" + ("إجمالي الفاتورة" if self._plain() else
                                        "الإجمالي شامل الضريبة") + \
                "» وسعر الجرام، ثم الأجر فيظهر الوزن — أو الوزن فيظهر الأجر"
        if gp18 <= 0:
            return "تلقائية: اكتب سعر الجرام"
        if w <= 0:
            return ("تلقائية: اكتب الأجر/جم فيظهر الوزن — أو الوزن (أو امسح"
                    " الباركود) فيظهر الأجر")
        gold = round(w * gp18, 2)
        if self._auto_by != "wage" and net - gold <= 0:
            return (f"⚠ الإجمالي {tk.m(self._auto_T)} لا يغطي قيمة الذهب "
                    f"{tk.m(gold)}" + ("" if self._plain() else " وضريبتها"))
        k = self._k()
        return (("الإجمالي " if self._plain() else "قبل الضريبة ")
                + f"{tk.m(net)} = قيمة الذهب {tk.m(gold)} + الأجور "
                f"{tk.m(net - gold)} — الوزن {tk.wk(w, k)} عيار {k} والأجر "
                f"{tk.m(kv.rate(a, k))} للجرام")

    def _auto_groups(self, gold):
        """الأطقم والإيطالي يصدران فاتورتين (وضع «فصل» 0010 · 00010) —
        فضريبة كلٍّ تُقرَّب وحدها. None إن كانت فاتورةً واحدة."""
        if self._plain() or self._free() or \
                len({bool(it.get("bulk")) for it in gold}) < 2:
            return None
        try:
            from models import stock_home
            with db(readonly=True) as conn:
                if stock_home.bulk_general(conn):
                    return None
        except Exception:                            # noqa: BLE001
            return None
        return ["i" if it.get("bulk") else "s" for it in gold]

    def _apply_auto(self):
        """الإجمالي المكتوب ← الضريبة وقبلها، وقيمة ذهب كل سطر، والأجور =
        قبل الضريبة − قيمة الذهب موزّعةً بالأوزان (`tx.auto_split`)."""
        gold = [it for it in self.items if not it.get("amount")]
        short = self._auto_follow()
        fixed = sum(float(it.get("amount") or 0) for it in self.items
                    if it.get("amount"))
        lines = []
        for it in gold:
            # الوزن كما يُرحَّل (الخزنة 3 منازل · اليدوي 4) — فالحساب نفسه
            it["w18"] = round(float(it["w18"]), 4 if it.get("free") else 3)
            lines.append((it["w18"], tx.gold_value(it["w18"], self._line_pricing(
                it.get("gold_price") or 0, it["karat"]))))
        res = tx.auto_split(self._auto_T, lines, fixed,
                            self._auto_groups(gold))
        if not res["why"] and any(float(it.get("gold_price") or 0) <= 0
                                  for it in gold):
            res["why"] = "اكتب سعر الجرام"
        if short and self._auto_T > 0:
            res["why"] = short
        for it, s in zip(gold, res["shares"]):
            it["wage18"] = tx.auto_wage18(s, it["w18"])
        self._auto_res = res
        return res

    def _auto_follow(self):
        """5.12.113: السطر الذي حُسب وزنه من الأجر المكتوب يتبع الإجمالي
        وسعر الجرام وأوزان بقية الأسطر — والأجر ثابتٌ كما كُتب. يعيد نصّ
        الخطأ أو ""."""
        it = self._auto_line()
        if it is None:
            return ""
        net, gp18, total = self._auto_room()
        if net <= 0 or gp18 <= 0:
            return ""
        others = total - float(it["w18"])
        w = round(net / (gp18 + self._auto_wage) - others,
                  self._auto_digits(it.get("free")))
        if w <= 0:
            return ("أوزان الأسطر الأخرى تستوعب الإجمالي كله بهذا الأجر — "
                    f"ارفع الإجمالي أو صحّح وزن أحدها أو احذف {it['wo_no']}")
        it["w18"] = w
        if not it.get("free") and not it.get("bulk") and \
                w > float(it.get("avail18") or 0) + 0.0005:
            return (f"الوزن المحسوب للطقم {it['wo_no']} "
                    f"({tk.wk(w, it['karat'])}) أكبر من الباقي في الخزنة "
                    f"({tk.wk(it['avail18'], it['karat'])}) — ارفع الأجر أو"
                    " أضف طقماً آخر")
        return ""

    def _auto_hint(self):
        r = self._auto_res or {}
        if not self.items:
            return ""
        if r.get("why"):
            return "⚠ " + r["why"] + (
                " — في «الإجمالي شامل الضريبة» أعلى الشاشة"
                if r["why"] == "اكتب إجمالي الفاتورة" else "")
        plain = self._plain()
        s = (f"تلقائية: الإجمالي {tk.m(r['total'])}"
             + ("" if plain else f" = قبل الضريبة {tk.m(r['net'])} + الضريبة"
                                 f" {tk.m(r['vat'])}")
             + f" — قيمة الذهب {tk.m(r['gold'])} (الوزن × سعر الجرام)"
             f" والأجور {tk.m(r['wages'])} = "
             + ("الإجمالي" if plain else "قبل الضريبة")
             + " − قيمة الذهب، موزّعةً على الأسطر بأوزانها")
        if abs(r["total"] - self._auto_T) >= 0.005:
            s += (f" · {tk.m(self._auto_T)} لا يُبلغ بالهللة لأن الضريبة "
                  "تُقرَّب مرةً على الفاتورة — فالأقرب إليه")
        if self._auto_groups([it for it in self.items
                              if not it.get("amount")]):
            s += " · تصدر فاتورتين (الأطقم والإيطالي) ومجموعهما الإجمالي"
        return s

    def _pricing_changed(self):
        piece, riyal = self.pricing.is_piece(), self.pricing.is_riyal()
        auto = self._auto_on()
        incl = self._incl()
        scaled = self._scaled()
        if scaled != self._was_scaled:
            f = 1 + tx.vat_rate()
            self._wage18 = round(self._wage18 * f if scaled
                                 else self._wage18 / f, 6)
            self._was_scaled = scaled
        if incl != self._was_incl:
            # الأسطر المضافة تُنقل بين الصافي والشامل
            f = 1 + tx.vat_rate()
            for it in self.items:
                if incl:
                    net = tk.line_calc(it["w18"], it["wage18"],
                                       it["piece_price"], self._line_pricing(
                                           it.get("gold_price") or 0,
                                           it["karat"]))[2]
                    it["incl"] = round(net * f, 2)
                else:
                    it.pop("incl", None)
            self._was_incl = incl
        self._incl_total = None
        # 5.12.26: «الأجر/جم» و«سعر الطقم» بلا «شامل الضريبة» في الطريقتين —
        # «شامل الضريبة» خانةٌ مستقلة في آخر السطر
        self.l_rate.setText("سعر الطقم (ريال)" if piece else "الأجر/جم")
        self.e_rate.setToolTip(
            "اكتب الأجر فيظهر الوزن تلقائياً — أو اكتب الوزن فيظهر الأجر"
            if auto else
            ("يُكتب كما اتُّفق عليه شاملاً الضريبة — ويُفصل تلقائياً"
             if incl else ""))
        self.l_net.setText("المبلغ" if self._plain() else "شامل الضريبة")
        self.e_net.setReadOnly(False)
        # الخصم النقدي لا يلزم مع المبلغ المتفق عليه شاملاً
        if (incl or auto) and self.disc.value():
            self.disc.setValue(0)
        self.disc.setEnabled(not incl)
        # 5.12.111 «تلقائية»: الإجمالي مكان الخصم، ولا مبلغ في السطر —
        # يُحسب من الإجمالي. 5.12.113: و«الأجر/جم» ظاهرٌ يُكتب فيظهر الوزن
        self.disc_field.setVisible(not auto)
        self.total_field.setVisible(auto)
        self.total_field.findChild(QtWidgets.QLabel).setText(
            "إجمالي الفاتورة" if self._plain() else "الإجمالي شامل الضريبة")
        vat_shown = not auto and not self._plain()
        for wd, show in ((self.l_net, not auto), (self.e_net, not auto),
                         (self.l_vat, vat_shown), (self.e_vat, vat_shown)):
            wd.setVisible(show)
        for c in (self._vat_col, self._net_col):
            self._egrid.setColumnStretch(c, 0 if auto else 2)
        if auto:
            self.e_net.clear()
            self.e_vat.clear()
            if self.e_gp.value() > 0:
                self._spread_gp()
        self.e_rate.blockSignals(True)
        self.e_rate.setValue(0 if piece else kv.rate(self._wage18, self._k()))
        self.e_rate.blockSignals(False)
        # سعر الجرام لا يلزم «الأجر فقط» — يظهر بالريال وحده
        self.l_gp.setVisible(riyal)
        self.e_gp.setVisible(riyal)
        self._egrid.setColumnStretch(self._gp_col, 2 if riyal else 0)
        self.l_gp.setText("سعر الجرام" + (" (للفصل)" if piece else ""))
        hdr = list(self.COLS)
        hdr[self.C_RATE] = "سعر الطقم" if piece else "الأجر/جم"
        hdr[self.C_NET] = (("المبلغ" if self._plain() else "قبل الضريبة")
                           if riyal else "الأجور")
        self.tbl.setHorizontalHeaderLabels(hdr)
        self.tbl.setColumnHidden(self.C_GP, not riyal)
        self.tbl.setColumnHidden(self.C_GV, not riyal)
        self._line_changed()
        self._render()
        if auto:
            self._auto_by = "weight" if self.e_reg.value() > 0 else ""
            self._auto_fill()

    def _line_pricing(self, gold_price=None, karat=None):
        return tk.line_pricing(
            self.pricing.pricing(),
            self.e_gp.value() if gold_price is None else gold_price,
            self._k() if karat is None else karat)

    def _karat_changed(self, *_):
        """تبديل العيار يعيد كتابة الوزن والأجر/جم به — والذهب نفسه ثابت."""
        old, new = self._k_shown, self._k()
        w18 = self._w18(old)
        self._k_shown = new
        if self._auto_on() and old != new and self.e_gp.value() > 0:
            # «تلقائية»: سعر الجرام بالعيار المختار — من السعر المكتوب
            self.e_gp.blockSignals(True)
            self.e_gp.setValue(round(self._ref_price(new), 2))
            self.e_gp.blockSignals(False)
        self.e_reg.blockSignals(True)
        self.e_reg.setValue(kv.g(w18, new) if w18 else 0)
        self.e_reg.blockSignals(False)
        if not self.pricing.is_piece():
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(kv.rate(self._wage18, new))
            self.e_rate.blockSignals(False)
        self._line_changed()
        self._auto_fill()

    # ══════════ سطر الإدخال ══════════
    def _clear_entry(self):
        self._wo = None
        self._avail18 = 0.0
        self._wage18 = 0.0
        self._incl_total = None
        self._wage_from_incl = False
        self._amount_typed = False
        self._auto_by, self._auto_w18 = "", 0.0
        if "pic" in self.__dict__:
            self._set_line_photo(None)
        for f in (self.e_wo, self.e_model, self.e_net, self.e_vat):
            f.clear()
        self.e_pieces.setValue(1)
        for sp in (self.e_reg, self.e_rate):
            sp.blockSignals(True)
            sp.setValue(0)
            sp.blockSignals(False)

    def _lookup(self):
        if self._free():
            self._line_changed()      # الإدخال اليدوي: لا خزنة يُسأل منها
            return
        no = self.e_wo.text().strip()
        if not no or (self._wo is not None
                      and self._wo["work_order_no"] == no):
            return
        self._wo = None
        try:
            from models import invoices as inv
            from models import wo_moves as wm
            with db(readonly=True) as conn:
                wo = inventory.get_wo_by_no(conn, no)
                if wo is None:
                    raise ValueError(f"الرقم {no} غير موجود في خزنتك")
                if any(x["wo_id"] == wo["id"] for x in self.items
                       if not x["bulk"]):
                    raise ValueError(f"الطقم {no} مضافٌ في الفاتورة من قبل")
                bulk = bool(wo["is_bulk"])
                avail = (0.0 if bulk
                         else wm.default_weight(conn, wo, wm.SALE))
                why = (None if bulk else
                       wm.refusal(conn, wo, wm.SALE, dstr(self.date), avail))
                if why == "none-left":
                    raise ValueError(f"الطقم {no} ليس في الخزنة"
                                     + inv._where_is(conn, wo["id"]))
                if why:
                    raise ValueError(why)
        except ValueError as e:
            err(self, e)
            self.e_wo.selectAll()
            return
        typed = (self._wage18 if self._auto_on() and self._auto_by == "wage"
                 else None)
        self._wo = dict(wo)
        self._wo["bulk"] = bulk
        self._avail18 = float(avail)
        self._wage18 = float(wo["wage_per_gram"] or 0) * (
            1 + tx.vat_rate() if self._scaled() else 1)
        self._incl_total = None
        self.e_model.setText(wo["model_no"] or ("ايطالي" if bulk else "—"))
        self.e_pieces.setValue(_wo_pieces(wo))
        self.e_reg.blockSignals(True)
        self.e_reg.setValue(kv.g(avail, self._k()))
        self.e_reg.blockSignals(False)
        if not self.pricing.is_piece():
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(kv.rate(self._wage18, self._k()))
            self.e_rate.blockSignals(False)
        if self._auto_on():
            # وزن الطقم من الباركود ⇒ الأجر يُحسب؛ وبلا وزن (0010) يبقى
            # ما كُتب من الأجر فيُحسب الوزن منه
            if avail > 0 or typed is None:
                self._auto_by = "weight" if avail > 0 else ""
            else:
                self._auto_by, self._wage18 = "wage", typed
                self.e_rate.blockSignals(True)
                self.e_rate.setValue(kv.rate(typed, self._k()))
                self.e_rate.blockSignals(False)
            self._auto_fill()
        self._line_changed()

    def _w18(self, k=None):
        """وزن السطر بمكافئ 18 — الباقي كما خُزِّن إن لم يُغيَّر."""
        k = int(k or self._k())
        v = self.e_reg.value()
        if self._auto_w18 and self._auto_on() and \
                abs(v - kv.g(self._auto_w18, k)) <= 0.0051:
            return self._auto_w18        # «تلقائية»: المحسوب بدقّته
        if self._avail18 and abs(v - kv.g(self._avail18, k)) <= 0.0051:
            return self._avail18
        return kv.store(v, k)

    def _rate_typed(self, *_):
        if not self.pricing.is_piece():
            self._wage18 = kv.rate_store(self.e_rate.value(), self._k())
        self._incl_total = None          # الأجر للجرام كُتب — الإجمالي منه
        self._wage_from_incl = False
        self._amount_typed = False
        if self._auto_on():
            self._auto_by = "wage" if self.e_rate.value() > 0 else ""
            if not self._auto_by:
                self._wage18 = 0.0
                if self._avail18 or self._auto_w18:
                    # مُسح الأجر: وزن الطقم من الخزنة، وغيره يُكتب
                    self.e_reg.blockSignals(True)
                    self.e_reg.setValue(kv.g(self._avail18, self._k()))
                    self.e_reg.blockSignals(False)
                    self._auto_by = "weight" if self._avail18 else ""
            self._auto_fill()
            return
        self._line_changed()

    def _incl_line(self):
        """إجمالي سطر الإدخال شاملاً الضريبة (5.8.5)."""
        if self.pricing.is_piece():
            return round(self.e_rate.value(), 2)
        if self._incl_total is not None:
            return self._incl_total
        if self._gram_incl():
            # من الأجر للجرام (صافٍ) وقيمة الذهب: الصافي + ضريبته
            net = tk.line_calc(self._w18(), self._wage18, 0,
                               self._line_pricing())[2]
            return round(net + tx.doc_vat(net), 2)
        from services import gold_math
        return gold_math.total_wages(self._wage18, self._w18())

    def _gram_back(self):
        """5.12.110: الإجمالي الشامل المكتوب ← الأجر للجرام (بعد قيمة الذهب)
        وتوضيحه. يعيد نصّ الخطأ أو ""."""
        x = self._incl_total or 0.0
        t = self._line_pricing()
        wage18, _p, net, vat, why = tk.incl_back(x, self._w18(), t, False)
        if why:
            self.e_net.setToolTip(why)
            return why
        self._wage18 = wage18
        self.e_rate.blockSignals(True)
        self.e_rate.setValue(kv.rate(wage18, self._k()))
        self.e_rate.blockSignals(False)
        gv = tx.gold_value(self._w18(), t)
        self.e_net.setToolTip(
            f"قيمة الذهب {tk.m(gv)} + الأجور {tk.m(net - gv)} = قبل الضريبة"
            f" {tk.m(net)} + الضريبة {tk.m(vat)}")
        return ""

    def _net_edited(self, txt):
        """كُتب مبلغ السطر شاملاً الضريبة — يُشتقّ منه الأجر (أو سعر الطقم).

        5.12.25: في كل طريقة تسعير — و«سعر الجرام + الأجر» تُطرح فيه قيمة
        الذهب أولاً: الأجور = المبلغ ÷ 1.15 − الوزن × سعر الجرام."""
        x = tk.num_text(txt)
        if self._amount_first(x):
            return
        piece = self.pricing.is_piece()
        if self._incl():
            # «الأجر/سعر الطقم شامل الضريبة» (5.8.5): المبلغ يُحفظ كما كُتب
            if self._gram_incl():
                # 5.12.110: والأجر يُشتقّ منه بعد قيمة الذهب بسعر الجرام
                self._incl_total = round(x, 2)
                self._gram_back()
                self.e_vat.setText(tk.m(x - tx.incl_doc_net(x)) if x else "")
                return
            if piece:
                self.e_rate.blockSignals(True)
                self.e_rate.setValue(x)
                self.e_rate.blockSignals(False)
            else:
                self._incl_total = round(x, 2)
                w18 = self._w18()
                if w18 > 0:
                    self._wage18 = round(x / w18, 6)
                    self.e_rate.blockSignals(True)
                    self.e_rate.setValue(kv.rate(self._wage18, self._k()))
                    self.e_rate.blockSignals(False)
            self.e_vat.setText(tk.m(x - tx.incl_doc_net(x)) if x else "")
            return
        w18, why = self._w18(), ""
        wage18, price, _net, vat, why = tk.incl_back(
            x, w18, self._line_pricing(), piece)
        self.e_net.setToolTip(why or "الأجر حُسب من هذا المبلغ تلقائياً")
        if why:
            self.e_vat.setText("—")
            return
        self.e_rate.blockSignals(True)
        if piece:
            self.e_rate.setValue(price)
        else:
            self._wage18 = wage18
            self._wage_from_incl = True
            self.e_rate.setValue(kv.rate(wage18, self._k()))
        self.e_rate.blockSignals(False)
        self.e_vat.setText(tk.m(vat) if x else "")

    def _line_changed(self, *_):
        if self._keep_amount() or self._auto_on():
            return                       # «تلقائية»: الأجر من إجمالي الفاتورة
        if self._wo is None and not (self._free() and self._wo_ready()):
            if not self.e_net.hasFocus():
                self.e_net.clear()
                self.e_vat.clear()
            return
        if self.e_net.hasFocus():
            return                       # يكتب المبلغ الآن — لا يُكتب فوقه
        if self._incl():
            x = self._incl_line()
            net = tx.incl_doc_net(x)
            self.e_net.setText(tk.m(x))
            self.e_vat.setText(tk.m(x - net))
            self.e_net.setToolTip(f"قبل الضريبة {tk.m(net)} + الضريبة "
                                  f"{tk.m(x - net)}")
            if self._gram_incl() and self._incl_total is not None:
                # الإجمالي ثابتٌ كما كُتب — والوزن أو سعر الجرام تغيّر
                self._gram_back()
            return
        t = self._line_pricing()
        piece = self.e_rate.value() if self.pricing.is_piece() else 0
        _wg, _gv, net, why = tk.line_calc(self._w18(), self._wage18, piece, t)
        vat = tx.doc_vat(net) if not why else 0.0
        if not why and net <= 0:
            self.e_net.clear()          # لا مبلغ بعد — الخانة فارغةٌ للكتابة
            self.e_vat.clear()
            return
        self.e_net.setText(tk.m(net + vat) if not why else "—")
        self.e_vat.setText(tk.m(vat) if not why else "—")
        self.e_net.setToolTip(why or f"قبل الضريبة {tk.m(net)} + الضريبة "
                                     f"{tk.m(vat)} — اكتب المبلغ شاملاً "
                                     "الضريبة ليُحسب منه الأجر")

    def add_item(self):
        free = self._free()
        no = " ".join(self.e_wo.text().split())
        plain = self._plain()
        if plain:
            # 5.12.88: العادية — ذهبٌ فقط أو أجورٌ فقط، والرقم اختياري
            amount = self._typed_amount()
            if amount > 0:
                if no and not free:
                    err(self, f"اكتب وزن الطقم {no} — ولإضافة أجورٍ وحدها"
                              " امسح الرقم")
                    self.e_reg.setFocus()
                    return False
                self.items.append(self._amount_item(
                    no, amount, self._k(), free,
                    self.__dict__.get("_line_photo")))
                self._clear_entry()
                self._render()
                return True
            if self.e_reg.value() <= 0 and (free or not no):
                err(self, self._plain_missing())
                return False
            if not no and not free:
                err(self, "اكتب رقم الطقم ليخرج من الخزنة — ولإضافة وزن ذهبٍ"
                          " بلا رقم اختر «إدخال يدوي حر»")
                self.e_wo.setFocus()
                return False
        if free:
            if not no and plain:
                from models import tax_free
                no = tax_free.auto_name(self.e_reg.value())
            if not no:
                err(self, "اكتب رقم الباركود/الصنف")
                self.e_wo.setFocus()
                return False
            # الإدخال اليدوي: الرقم وصفٌ للسطر — لا بطاقة ولا باقٍ في الخزنة
            self._wo = {"id": None, "work_order_no": no, "bulk": False}
            self._avail18 = 0.0
        if self._wo is None:
            self._lookup()
        if self._wo is None:
            return False
        w18 = self._w18()
        by_wage = self._auto_on() and self._auto_by == "wage"
        if w18 <= 0 and by_wage:
            err(self, "اكتب الإجمالي ليُحسب الوزن من الأجر"
                if self._auto_T <= 0 else self._gp_missing()
                if self.e_gp.value() <= 0 else
                "الأسطر المضافة تستوعب الإجمالي كله بهذا الأجر — ارفع "
                "الإجمالي أو صحّح وزن أحدها")
            (self.e_total if self._auto_T <= 0 else self.e_gp
             if self.e_gp.value() <= 0 else self.e_rate).setFocus()
            return False
        if w18 <= 0:
            err(self, "اكتب الوزن")
            self.e_reg.setFocus()
            return False
        if not free and not self._wo["bulk"] and \
                w18 > self._avail18 + 0.0005:
            err(self, (f"الوزن المحسوب من الأجر ({tk.wk(w18, self._k())})"
                       " أكبر" if by_wage else "الوزن أكبر")
                + " من الباقي في الخزنة "
                f"({tk.wk(self._avail18, self._k())} عيار {self._k()})")
            return False
        if self.pricing.is_riyal() and self.e_gp.value() <= 0:
            err(self, self._gp_missing())
            self.e_gp.setFocus()
            return False
        if self.pricing.is_piece() and self.e_rate.value() <= 0:
            err(self, "اكتب سعر الطقم بالريال")
            self.e_rate.setFocus()
            return False
        incl = None
        if self._incl():
            if self.e_net.hasFocus():
                self._net_edited(self.e_net.text())
            incl = self._incl_line()
            if incl <= 0:
                err(self, "اكتب المبلغ شاملاً الضريبة — الأجر للجرام أو إجمالي"
                          " السطر")
                self.e_rate.setFocus()
                return False
            if self._gram_incl() and self._incl_total is not None:
                why = self._gram_back()
                if why:
                    err(self, why)
                    self.e_net.setFocus()
                    return False
        elif free and not self.pricing.is_piece() and \
                not self._wage_from_incl and not self._auto_on():
            self._wage18 = kv.rate_store(self.e_rate.value(), self._k())
        self.items.append({
            "wo_id": self._wo["id"], "wo_no": self._wo["work_order_no"],
            "model": " ".join(self.e_model.text().split()),
            "bulk": self._wo["bulk"], "free": free,
            "pieces": self.e_pieces.value(), "w18": w18,
            "avail18": self._avail18, "karat": self._k(),
            "wage18": self._wage18,
            "gold_price": ((self._ref_price(self._k()) or self.e_gp.value())
                           if self._auto_on() else self.e_gp.value()
                           if self.pricing.is_riyal() else 0.0),
            "piece_price": (self.e_rate.value() if self.pricing.is_piece()
                            else 0.0), "wo": self._wo})
        if by_wage:
            self.items[-1]["auto_w"] = True
            self._auto_wage = self._wage18
        if incl is not None:
            self.items[-1]["incl"] = incl
        if self.__dict__.get("_line_photo"):
            self.items[-1]["photo"] = self._line_photo
        self._clear_entry()
        self._render()
        if not free:
            from ui.widgets import order_notice
            order_notice.added(
                self, self.items[-1]["model"], self.customer.currentData(),
                [x["model"] for x in self.items[:-1] if not x["free"]], True)
        return True

    @staticmethod
    def _amount_item(no, amount, karat, free, photo=None):
        """(5.12.88) سطر «أجورٌ فقط» في العادية — بلا ذهبٍ ولا طقم."""
        from models import tax_free
        name = no or tax_free.auto_name(0)
        return {"wo_id": None, "wo_no": name, "model": "", "bulk": False,
                "free": free, "pieces": 0, "w18": 0.0, "avail18": 0.0,
                "karat": karat, "wage18": 0.0, "gold_price": 0.0,
                "piece_price": 0.0, "amount": round(float(amount), 2),
                "wo": {"id": None, "work_order_no": name, "bulk": False},
                **({"photo": str(photo)} if photo else {})}

    def _del(self, r):
        if 0 <= r < len(self.items):
            del self.items[r]
            self._render()
            self._auto_fill()

    def _edit(self, r):
        if not (0 <= r < len(self.items)):
            return
        it = self.items.pop(r)
        if it.get("amount"):
            self._clear_entry()
            self._set_line_photo(it.get("photo"))
            self.e_wo.setText(self._item_no(it))
            self._put_amount(it)
            self._render()
            self.e_net.setFocus()
            self.e_net.selectAll()
            return
        self._amount_typed = False
        self._wo = it["wo"]
        self._set_line_photo(it.get("photo"))
        self._avail18 = it["avail18"]
        self._wage18 = it["wage18"]
        tk.set_karat(self.e_karat, it["karat"])
        self._k_shown = self._k()
        self.e_wo.setText(self._item_no(it))
        self.e_model.setText(it["model"])
        self.e_pieces.setValue(int(it["pieces"]))
        self.e_reg.blockSignals(True)
        self.e_reg.setValue(kv.g(it["w18"], it["karat"]))
        self.e_reg.blockSignals(False)
        self.e_rate.blockSignals(True)
        if it.get("incl") is not None:
            # شامل الضريبة: يعود المبلغ كما كُتب (والأجر للجرام منه)
            x = float(it["incl"])
            if self.pricing.is_piece():
                self.e_rate.setValue(x)
            elif self._gram_incl():
                self._incl_total = round(x, 2)
                self.e_rate.setValue(kv.rate(self._wage18, it["karat"]))
            else:
                self._wage18 = round(x / it["w18"], 6) if it["w18"] else 0.0
                self._incl_total = round(x, 2)
                self.e_rate.setValue(kv.rate(self._wage18, it["karat"]))
        else:
            self.e_rate.setValue(it["piece_price"] if self.pricing.is_piece()
                                 else kv.rate(it["wage18"], it["karat"]))
        self.e_rate.blockSignals(False)
        if it.get("gold_price"):
            self.e_gp.blockSignals(True)
            self.e_gp.setValue(it["gold_price"])
            self.e_gp.blockSignals(False)
        self._line_changed()
        self._render()
        if self._auto_on():
            self._auto_by = "wage" if it.get("auto_w") else "weight"
            if it.get("auto_w"):
                self._wage18 = self._auto_wage
                self.e_rate.blockSignals(True)
                self.e_rate.setValue(kv.rate(self._auto_wage, self._k()))
                self.e_rate.blockSignals(False)
            self._auto_fill()
        f = self.e_reg if self._auto_on() and self._auto_by != "wage" \
            else self.e_rate
        f.setFocus()
        f.selectAll()

    def _render(self):
        t = self.tbl
        if self._incl() and self.items:
            tk.apply_incl(self.items, self.pricing.pricing(), "w18")
        auto = self._auto_on()
        if auto:
            self._apply_auto()
        # الصفوف تُفرَّغ أولاً فتذهب أزرارها معها — لا تبقى أزرار سطرٍ قديم
        t.setRowCount(0)
        t.setRowCount(len(self.items))
        piece, riyal = self.pricing.is_piece(), self.pricing.is_riyal()
        tw = tgv = twg = 0.0
        npcs = 0
        bad = []
        red = QtGui.QBrush(QtGui.QColor("#a4262c"))
        for r, it in enumerate(self.items):
            tp = self._line_pricing(it.get("gold_price") or 0, it["karat"])
            wg, gv, net, why = tk.item_calc(it, "w18", tp, self._plain())
            only = bool(it.get("amount"))
            if why:
                bad.append(f"{it['wo_no']}: {why}")
            tw += it["w18"]
            tgv += gv
            twg += wg
            npcs += int(it["pieces"])
            k = it["karat"]
            vals = [r + 1, None, it["wo_no"],
                    "—" if only else str(it["pieces"]),
                    "—" if only else tk.wk(it["w18"], k),
                    "—" if only else str(k),
                    tk.m(it.get("gold_price") or 0)
                    if riyal and not only else "—",
                    "—" if only else tk.m(it["piece_price"]) if piece
                    else tk.m(kv.rate(it["wage18"], k)),
                    tk.m(gv) if riyal and not only else "—",
                    tk.m(net) if not why else "—",
                    *(tk.vat_cells(net) if not why else ("—", "—"))]
            for c, v in enumerate(vals, 1):
                if c == self.C_PIC:
                    continue                 # المصغّرة من `_fill_pics`
                cell = (text_item(v) if c == self.C_PIC + 1
                        else num_item(v))
                if why and c == self.C_NET:
                    cell.setForeground(red)
                    cell.setToolTip(why)
                t.setItem(r, c, cell)
        self._fill_pics()
        row_action_buttons(t, len(self.items), self._edit, self._del,
                           edit_tip="تصحيح السطر", del_tip="حذف السطر")
        tk.fix_rows(t, 10)
        self.totals.show_totals(len(self.items), npcs, tw, tgv, twg, riyal,
                                self.disc.value())
        r = self._auto_res if auto else None
        if r and self.items and not r["why"]:
            # الفاتورتان (الأطقم والإيطالي): ضريبة كلٍّ وحدها — كما تصدران
            self.totals.c_vat.set_value(tk.m(r["vat"]))
            self.totals.c_total.set_value(tk.m(r["total"]))
        msgs = bad
        if auto and not self.items:
            self._auto_fill()
            return
        if auto and self.items:
            self.hint.setText(self._auto_hint() if not msgs or (r or {}).get(
                "why") else "⚠ " + " · ".join(msgs))
            return
        self.hint.setText("⚠ " + " · ".join(msgs) if msgs else (
            tk.incl_hint(self.items, piece, self._gram_incl())
            if self._incl() and self.items
            else
            "مرتجع مبيعات عادي بلا ضريبة: يعود وزنه إلى حساب المخزون ويُنقص"
            " ما على العميل — أضف السطر بالذهب أو الأجور أو كليهما، والرقم"
            " اختياري" if self.ret else
            "فاتورة عادية بلا ضريبة — أضف السطر بالذهب فقط أو الأجور فقط أو"
            " كليهما، والرقم اختياري. لا ترفع للهيئة، وتُحذف وتُعدَّل من"
            " تبويب «الفواتير العادية»" if self._plain() else
            "الذهب يُقيَّد على المشتري وزناً، والضريبة على الأجور وحدها"
            if not riyal else
            "الفاتورة كلها بالريال: الصافي = الوزن × (سعر الجرام + الأجر)"
            " — والضريبة عليه كله" if not piece else
            "الفاتورة كلها بالريال: الصافي سعر الطقم — والضريبة عليه كله"))

    # ══════════ الترحيل ══════════
    def clear(self):
        self.items = []
        self.notes.clear()
        self.e_total.clear()
        self._auto_T = 0.0
        self._auto_wage = 0.0
        self.disc.blockSignals(True)
        self.disc.setValue(0)
        self.disc.blockSignals(False)
        self._show_balance()
        self.w_name.clear()
        self.w_phone.clear()
        self._clear_entry()
        self._render()

    def post(self):
        try:
            cid = self.customer.currentData()
            walk = self._is_walkin()
            if cid is None:
                raise ValueError("اختر المحل أو الشركة" if self._std()
                                 else "اختر العميل أو «عميل نقدي»")
            # سطرٌ كُتب ولم يُضف بعد: يُضاف قبل الترحيل — لا يضيع بصمت
            if (self.e_wo.text().strip() and self._wo is not None) or (
                    self._free() and self._wo_ready()
                    and self.e_reg.value() > 0) or self._typed_amount() > 0:
                if not self.add_item():
                    return
            if not self.items:
                raise ValueError("أضف سطراً واحداً على الأقل — بالذهب أو"
                                 " الأجور" if self._plain() else
                                 "أضف صنفاً واحداً على الأقل")
            if self._incl():
                tk.apply_incl(self.items, self.pricing.pricing(), "w18")
            if self._auto_on():
                why = self._apply_auto()["why"]
                if why:
                    self._render()
                    if why == "اكتب إجمالي الفاتورة":
                        self.e_total.setFocus()
                    raise ValueError(why)
            for it in self.items:
                t = self._line_pricing(it.get("gold_price") or 0, it["karat"])
                why = tk.item_calc(it, "w18", t, self._plain())[3]
                if why:
                    raise ValueError(f"{it['wo_no']}: {why}")
            buyer = (self.w_name.text().strip() or "عميل نقدي") if walk \
                else self.customer.currentText()
            T = self.totals
            pay, pay_acc = self.pay.pay()
            if walk and pay == "credit":
                pay, pay_acc = "cash", None      # الصندوق الرئيسي ضمناً
            free = self._free()
            disc = self.disc.value()
            plain, ret = self._plain(), self.ret
            weight = sum(it["w18"] for it in self.items)
            where = ("لا ذهب في هذا المستند — أجورٌ فقط."
                     if plain and weight <= 0 else
                     f"الوزن يعود إلى «{self.acc.currentText()}»."
                     + self._vault_note(self.items) if ret else
                     f"الوزن يخرج من «{self.acc.currentText()}» (ولو صار "
                     "رصيده سالباً)." if free else "الأطقم تخرج من الخزنة.")
            ed = self._editing
            if not plain:                  # 5.12.85: الشاشة فُتحت أمس؟ اليوم
                tk.lock_today(self.date, True)
            if not confirm_post(
                    self, (f"حفظ تعديل {ed['no']} — " if ed else "")
                    + f"{self._doc_label()} — «{buyer}»\n"
                    f"{self.pricing.label()}\n"
                    f"{len(self.items)} "
                    + (f"سطر{self._line_kinds()} · الوزن {tk.w(weight)}"
                       f" {kv.unit()}" if plain else "طقم")
                    + f" · الصافي {T.text(T.c_net)}"
                    + (f" (بعد خصم {tk.m(disc)})" if disc else "")
                    + (f" = {T.text(T.c_total)} ريال بلا ضريبة" if plain else
                       f" + الضريبة {T.text(T.c_vat)} = {T.text(T.c_total)}"
                       " ريال")
                    + f"\n{where}", self.date):
                return
            v = self.pricing.values()
            if self.pricing.is_riyal():
                # سعر الفاتورة سعرُ أول سطر — ولكل سطرٍ سعره بعياره
                first = next((it for it in self.items
                              if not it.get("amount")), self.items[0])
                v["gold_price"] = first["gold_price"]
                v["price_karat"] = first["karat"]
            cart = [{"wage_only": True, "amount": it["amount"],
                     "note": self._item_no(it)} if it.get("amount") else
                    {"work_order_id": it["wo_id"], "weight": it["w18"],
                     "wage_override": it["wage18"],
                     "piece_price": it["piece_price"],
                     "pieces": it["pieces"], "karat": it["karat"],
                     "gold_price": it.get("gold_price") or 0}
                    for it in self.items]

            def make(conn):
                if free:
                    from models import tax_free
                    return tax_free.create_sale(
                        conn, None if walk else cid,
                        [{"wo_no": it["wo_no"], "model_no": it["model"],
                          "amount": it.get("amount") or 0,
                          "pieces": it["pieces"], "weight": it["w18"],
                          "karat": it["karat"], "wage": it["wage18"],
                          "piece_price": it["piece_price"],
                          "gold_price": it.get("gold_price") or 0}
                         for it in self.items],
                        dstr(self.date), self.user["username"], v["pricing"],
                        v["gold_price"], v["price_karat"],
                        self.notes.text().strip(), subtype=self._subtype(),
                        buyer_name=self.w_name.text().strip() if walk else "",
                        buyer_phone=(self.w_phone.text().strip() if walk
                                     else ""),
                        pay_mode=pay, account_id=self.acc.currentData(),
                        discount=disc, pay_account_id=pay_acc,
                        vat=not plain, ret=ret)
                return tx.create_invoice(
                    conn, None if walk else cid, cart, dstr(self.date),
                    self.user["username"], v["pricing"], v["gold_price"],
                    v["price_karat"], self.notes.text().strip(),
                    subtype=self._subtype(),
                    buyer_name=self.w_name.text().strip() if walk else "",
                    buyer_phone=(self.w_phone.text().strip() if walk
                                 else ""),
                    pay_mode=pay, discount=disc,
                    pay_account_id=pay_acc, vat=not plain)

            with db() as conn:
                if ed:
                    # التعديل: تُلغى الأصل (فتعود أطقمها) وتصدر المعدّلة
                    # برقمها ووقتها (5.12.96) — في المعاملة نفسها
                    from models import editing
                    if not tx.is_plain(conn, ed["id"]):
                        raise ValueError("الفاتورة لم تعد عادية — لا تُعدَّل")
                    res = editing.repost_plain(conn, ed["entry_id"],
                                               self.user["username"], make)
                else:
                    res = make(conn)
            pics = [(n, it) for n, it in enumerate(self.items, 1)
                    if it.get("photo")]
            label = self._doc_label()
            self._set_editing(None)
            self.clear()
            self._save_photos(res, free, pics)
            msg = ((f"تم تعديل {ed['no']} ← " if ed else "تم ترحيل ")
                   + f"{label} {res['invoice_no']} — «{buyer}» — الإجمالي "
                   f"{tk.m(res['grand_total'])} ريال")
            if res.get("split"):
                msg += (f"\nوالإيطالي بفاتورةٍ مستقلة {res['split']['invoice_no']}"
                        f" — {tk.m(res['split']['grand_total'])} ريال")
            posted(self, msg, "invoice", res["id"], editing=bool(ed))
        except Exception as e:
            err(self, e)

    def _save_photos(self, res, free, pics):
        """5.12.79: صور الأسطر مع الفاتورة — بعد ترحيلها. الإدخال اليدوي
        برقم السطر، والخزنة بالطقم في فاتورته (والإيطالي قد يُفصل
        بفاتورةٍ مستقلة)."""
        if not pics:
            return
        from models import line_photos
        from ui.widgets.common import info
        ids = [res["id"]] + ([res["split"]["id"]] if res.get("split")
                             else [])
        q = ",".join("?" * len(ids))
        try:
            with db() as conn:
                for n, it in pics:
                    if free or not it.get("wo_id"):
                        line_photos.attach(
                            conn, res["id"], line_photos.free_key(n),
                            it["photo"], self.user["username"])
                        continue
                    r = conn.execute(
                        f"SELECT invoice_id FROM invoice_items WHERE"
                        f" work_order_id=? AND invoice_id IN ({q})"
                        f" ORDER BY id LIMIT 1",
                        (it["wo_id"], *ids)).fetchone()
                    line_photos.attach(conn, r[0] if r else res["id"],
                                       it["wo_id"], it["photo"],
                                       self.user["username"])
        except Exception as e:                    # noqa: BLE001
            info(self, f"رُحِّلت الفاتورة، ولم تُحفظ صور بعض أسطرها:\n{e}",
                 "صور الأسطر")

    def reload(self):
        with db(readonly=True) as conn:
            tk.fill_stock_accounts(self.acc, conn)
            self.pay.reload(conn)
            walk = tx.walkin_customer(conn, False)
            self._parties = [
                {"id": r["id"], "name": r["name"],
                 "type": r["entity_type"],
                 "vat": (r["vat_number"] if "vat_number" in r.keys()
                         else "") or ""}
                for r in entities.list_entities(conn)
                if r["entity_type"] != "internal" and r["id"] != walk]
        self._fill_parties()
        self._on_customer()
        self._show_balance()


class SetsCreditTab(QtWidgets.QWidget):
    """الإشعار الدائن = مرتجع مبيعات من فاتورةٍ ضريبية بالأطقم."""

    # 5.8.0: «وزن المرتجع» باسمه، ونوع تسعير السطر وسعره كما بِيع
    COLS = ["", tk.ITEM_NO, "العدد", "الوزن المباع", "الباقي", "العيار",
            "نوع التسعير", "السعر", "وزن المرتجع", "قبل الضريبة",
            tk.VAT_HEAD, tk.INCL_HEAD]
    C_SPIN, C_NET, C_VAT, C_INCL = 8, 9, 10, 11

    def __init__(self, user):
        super().__init__()
        self.user = user
        self._rows = []
        self._spins = []
        self._orig = None
        self.inv = search_combo("اكتب رقم الفاتورة أو اسم المشتري…")
        self.inv.currentIndexChanged.connect(self._load)
        self.date = date_edit()
        tk.lock_today(self.date, True)     # 5.12.85: الإشعار بتاريخ اليوم
        self.reason = kit.ComboBox()
        self.reason.setEditable(True)
        self.reason.addItems(CREDIT_REASONS)
        self.reason.setCurrentIndex(-1)
        self.reason.lineEdit().setPlaceholderText("سبب الإشعار — إلزامي")
        self.info = QtWidgets.QLabel("—")
        self.info.setObjectName("cardSub")
        self.info.setWordWrap(True)
        head = tk.section("① الفاتورة الأصلية")
        hv = QtWidgets.QVBoxLayout(head)
        hv.setSpacing(6)
        hv.addLayout(tk.hbox(tk.field("الفاتورة", self.inv),
                             tk.field("تاريخ الإشعار", self.date),
                             tk.field("سبب الإشعار", self.reason),
                             stretch=[5, 1, 3]))
        hv.addWidget(self.info)
        enter_chain(self, [self.inv, self.date, self.reason],
                    on_last=lambda: tk.first_spin(self._spins), within=self)
        self.tbl = make_table()
        self.tbl.setColumnCount(len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.setMinimumHeight(220)
        fit_columns(self.tbl, [4, 12, 5, 8, 8, 5, 9, 14, 10, 9, 8, 10])
        self.tbl.itemChanged.connect(self._checked)
        b_all = kit.PushButton("إرجاع الباقي كله")
        b_all.setObjectName("ghost")
        b_all.clicked.connect(self._all)
        lines = tk.section("② الأصناف المرتجعة")
        bl = QtWidgets.QVBoxLayout(lines)
        bl.addWidget(self.tbl, 1)
        bl.addWidget(b_all, 0, QtCore.Qt.AlignLeft)
        self.totals = tk.TotalsRow("الضريبة المردودة",
                                   "تُخصم من ضريبة المخرجات")
        btn = kit.PushButton("✔ ترحيل مرتجع المبيعات (إشعار دائن)")
        btn.clicked.connect(self.post)
        btn.setMinimumHeight(40)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addWidget(head)
        lay.addWidget(lines, 1)
        lay.addWidget(self.totals)
        lay.addWidget(btn)

    @staticmethod
    def _label(r):
        sub = SUB_SHORT.get(r.get("tax_subtype") or "", "")
        return (f"{r['invoice_no']} — {_buyer_label(r)}"
                + (f" ({sub})" if sub else "")
                + f" — {tk.m(r['grand_total'])} ريال — {r['invoice_date']}")

    def reload(self):
        with db(readonly=True) as conn:
            rows = tx.open_invoices(conn)
        reload_combo(self.inv, rows, self._label)
        self._load()

    def _load(self, *_):
        iid = self.inv.currentData()
        self._rows, self._spins, self._orig = [], [], None
        info = "—"
        if iid is not None:
            with db(readonly=True) as conn:
                self._orig = dict(conn.execute(
                    "SELECT i.*, e.name customer_name FROM invoices i JOIN"
                    " entities e ON e.id=i.customer_id WHERE i.id=?",
                    (iid,)).fetchone())
                self._rows = tx.returnable(conn, iid)
            o = self._orig
            disc = float(o.get("discount") or 0)
            info = (f"{tx.SUBTYPE_LABEL.get(o.get('tax_subtype') or '', 'فاتورة')}"
                    f" · المشتري: {_buyer_label(o)} · نوع التسعير: "
                    f"{tx.PRICING_LABEL.get(o['pricing'], '')}"
                    + (f" · خصم الأصل {tk.m(disc)} — يُردّ منه بنسبة المرتجع"
                       if disc else "")
                    + "\nيُردّ بسعر الفاتورة نفسها — "
                    + "ويُخصم من حساب المشتري.")
        self.info.setText(info)
        t = self.tbl
        t.blockSignals(True)
        t.setRowCount(0)
        t.setRowCount(len(self._rows))
        for r, x in enumerate(self._rows):
            k = int(x["karat"] or kv.active())
            chk = QtWidgets.QTableWidgetItem()
            chk.setFlags(QtCore.Qt.ItemIsUserCheckable
                         | QtCore.Qt.ItemIsEnabled)
            chk.setCheckState(QtCore.Qt.Unchecked)
            t.setItem(r, 0, chk)
            kind, price = self._price_txt(x, k)
            vals = [x["wo_no"], str(x["pieces"] or "—"),
                    tk.wk(x["weight"], k), tk.wk(x["left"], k), str(k),
                    kind, price]
            for c, v in enumerate(vals, 1):
                t.setItem(r, c, text_item(v) if c in (1, 6, 7)
                          else num_item(v))
            sp = tk.wspin()
            sp.setMaximum(max(kv.g(x["left"], k), 0))
            sp.setEnabled(x["left"] > 0.0005)
            sp.setToolTip("وزن المرتجع بعيار السطر — الباقي كله أو جزءٌ منه")
            sp.valueChanged.connect(lambda _v, i=r: self._spin_moved(i))
            t.setCellWidget(r, self.C_SPIN, sp)
            for c in (self.C_NET, self.C_VAT, self.C_INCL):
                t.setItem(r, c, num_item(""))
            self._spins.append(sp)
        t.blockSignals(False)
        tk.spin_nav(self, self._spins, back=self.reason)
        tk.fix_rows(t, 6)
        self._recalc()

    def _price_txt(self, x, k):
        """(نوع التسعير، السعر كما بِيع) لسطر الفاتورة الأصلية."""
        p = (self._orig or {}).get("pricing") or "wage"
        rate = tk.m(kv.rate(x.get("wage") or 0, k))
        if p == "piece":
            return ("سعر الطقم",
                    f"{tk.m(x.get('piece_price') or 0)} ريال للطقم"
                    + (f" (جرام {tk.m(x.get('gold_price') or 0)})"
                       if x.get("gold_price") else ""))
        if p == "gram":
            return ("جرام + أجر",
                    f"جرام {tk.m(x.get('gold_price') or 0)} + أجر {rate}")
        return ("الأجر فقط", f"أجر {rate}/جم")

    @staticmethod
    def _kx(x):
        return int(x["karat"] or kv.active())

    def _checked(self, item):
        if item.column() != 0 or item.row() >= len(self._spins):
            return
        x, sp = self._rows[item.row()], self._spins[item.row()]
        on = item.checkState() == QtCore.Qt.Checked
        sp.blockSignals(True)
        sp.setValue(kv.g(x["left"], self._kx(x)) if on else 0)
        sp.blockSignals(False)
        self._recalc()

    def _spin_moved(self, r):
        it = self.tbl.item(r, 0)
        if it is not None:
            self.tbl.blockSignals(True)
            it.setCheckState(QtCore.Qt.Checked if self._spins[r].value() > 0
                             else QtCore.Qt.Unchecked)
            self.tbl.blockSignals(False)
        self._recalc()

    def _all(self):
        for r in range(len(self._rows)):
            it = self.tbl.item(r, 0)
            if it is not None and self._spins[r].isEnabled():
                it.setCheckState(QtCore.Qt.Checked)

    def _returns(self):
        out = []
        for x, sp in zip(self._rows, self._spins):
            v = sp.value()
            if v <= 0:
                continue
            k = self._kx(x)
            w18 = (x["left"] if abs(v - kv.g(x["left"], k)) <= 0.0051
                   else kv.store(v, k))
            out.append({"item_id": x["item_id"], "weight": w18})
        return out

    def _net_cells(self, r, net):
        """(5.12.24) صافي المرتجع ثم ضريبته ثم شامله — أو فراغٌ لسطرٍ لا
        يُرجَع منه شيء."""
        vals = ("", "", "") if net is None else (tk.m(net),
                                                  *tk.vat_cells(net))
        for c, v in zip((self.C_NET, self.C_VAT, self.C_INCL), vals):
            cell = self.tbl.item(r, c)
            if cell is None:
                cell = num_item("")
                self.tbl.setItem(r, c, cell)
            cell.setText(v)

    def _recalc(self, *_):
        by = {r["item_id"]: r["weight"] for r in self._returns()}
        tw = tgv = twg = 0.0
        n = npcs = 0
        for r, x in enumerate(self._rows):
            w18 = by.get(x["item_id"], 0.0)
            if not w18:
                self._net_cells(r, None)
                continue
            frac = w18 / x["weight"] if x["weight"] > 0 else 1.0
            gv = round(x["gold_value"] * frac, 2)
            wg = round(x["wages"] * frac, 2)
            tw += w18
            tgv += gv
            twg += wg
            n += 1
            npcs += int(x["pieces"] or 0) if frac >= 0.999 else 0
            self._net_cells(r, round(gv + wg, 2))
        riyal = bool(self._orig and self._orig["pricing"] in tx.RIYAL)
        # 5.8.0: يُردّ من خصم الأصل بنسبة صافي المرتجع
        disc = 0.0
        o = self._orig or {}
        if float(o.get("discount") or 0) > 0:
            from models import tax_free
            disc = tax_free.share(o["discount"], round(tgv + twg, 2),
                                  round(float(o.get("total_wages") or 0)
                                        + float(o.get("gold_value") or 0), 2))
        self.totals.show_totals(n, npcs, tw, tgv, twg, riyal, disc)

    def post(self):
        try:
            iid = self.inv.currentData()
            if iid is None:
                raise ValueError("اختر الفاتورة الأصلية")
            reason = self.reason.currentText().strip()
            if not reason:
                raise ValueError("اكتب سبب الإشعار الدائن (إلزامي)")
            rets = self._returns()
            if not rets:
                raise ValueError("حدّد طقماً واحداً على الأقل للإرجاع")
            T = self.totals
            tk.lock_today(self.date, True)
            if not confirm_post(
                    self, f"مرتجع مبيعات (إشعار دائن) على "
                          f"{self._orig['invoice_no']} — "
                          f"{_buyer_label(self._orig)}\n{len(rets)} طقم — "
                          f"الإجمالي {T.text(T.c_total)} ريال — السبب: "
                          f"{reason}\n"
                          + "يُخصم من حساب المشتري.", self.date):
                return
            with db() as conn:
                res = tx.create_credit_note(conn, iid, dstr(self.date), rets,
                                            reason, self.user["username"])
            ref = self._orig["invoice_no"]
            self.reason.setCurrentIndex(-1)
            self.reason.clearEditText()
            self.reload()
            msg = (f"تم ترحيل مرتجع المبيعات {res['invoice_no']} على {ref}"
                   f" — الإجمالي {tk.m(res['grand_total'])} ريال")
            posted(self, msg, "invoice", res["id"])
        except Exception as e:
            err(self, e)


class SetsRegisterTab(QtWidgets.QWidget):
    """سجل المبيعات الضريبية (5.8.2): كل ما يدخل الإقرار — فواتير هذه الشاشة
    ومرتجعاتها وفواتير البيع الضريبية من شاشة المبيعات وفواتير المندوب.
    فترةٌ بزر (شهري · ربع سنوي · سنوي · من تاريخ إلى تاريخ)، **والبحث في كل
    الفترات** — رقم الفاتورة · التاريخ · النوع · العميل · الوزن · الأجور ·
    الخصم · الضريبة · الإجمالي · «عرض»."""

    COLS = ["رقم الفاتورة", "التاريخ", "النوع", "العميل", "الوزن", "الأجور",
            "قيمة الذهب", "الخصم", "الضريبة", "شامل الضريبة", ""]
    C_GV, C_VIEW = 6, 10

    def __init__(self, user):
        super().__init__()
        from ui.widgets.common import live_search
        self.user = user
        self._rows = []
        self.period = tk.PeriodBar("tax_sales_reg_period")
        self.period.changed.connect(self.reload)
        self.q = kit.LineEdit()
        self.q.setPlaceholderText("بحث في كل الفترات: رقم الفاتورة · العميل ·"
                                  " الجوال · رقم الباركود/الصنف…")
        live_search(self.q, self.reload)
        # 5.8.3: «بحث» يعرض كل السندات في كل الفترات حسب الاختيارات
        self.b_search = tk.search_button()
        self.b_search.clicked.connect(self.search_all)
        self.q.returnPressed.connect(self.search_all)
        self.kind = kit.ComboBox()
        for k, lbl in tx.REG_KINDS:
            self.kind.addItem(lbl, k or None)
        self.kind.currentIndexChanged.connect(lambda *_: self.reload())
        self.sub = kit.ComboBox()
        self.sub.addItem("ضريبية ومبسطة", None)
        for k, lbl in SUB_SHORT.items():
            self.sub.addItem(lbl, k)
        self.sub.currentIndexChanged.connect(lambda *_: self.reload())
        from ui.widgets.common import StatChip as Card
        self.c_n = Card("المستندات", "")
        self.c_base = Card("صافي المبيعات الخاضعة", "بعد المرتجعات والخصم")
        self.c_vat = Card("صافي ضريبة المخرجات", "تنتقل للإقرار الضريبي")
        self.c_total = Card("الإجمالي شامل الضريبة", "", summary=True)
        self.empty = QtWidgets.QLabel("")
        self.empty.setObjectName("cardSub")
        self.tbl = make_table()
        self.tbl.setColumnCount(len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        fit_columns(self.tbl, [9, 8, 13, 15, 7, 8, 8, 7, 8, 9, 6])
        self.tbl.doubleClicked.connect(guard_click(
            lambda ix: self._preview(ix.row())))
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addLayout(tk.hbox(self.period, self.q, self.kind, self.sub,
                              self.b_search, stretch=[0, 3, 1, 1, 0],
                              wrap=True))
        lay.addLayout(tk.cards(self.c_n, self.c_base, self.c_vat,
                               self.c_total))
        lay.addWidget(self.empty)
        lay.addWidget(self.tbl, 1)

    def search_all(self):
        """كل السندات في كل الفترات — بالنوع المختار وما كُتب في البحث."""
        if self.period.mode != "all":
            self.period.set_mode("all")          # يعيد التحميل
        else:
            self.reload()

    def reload(self, *_):
        q = self.q.text().strip()
        a, b = (("0000-01-01", "9999-12-31") if q else self.period.range())
        with db(readonly=True) as conn:
            rows = tx.sales_register(conn, a, b, q, self.kind.currentData(),
                                     self.sub.currentData())
        self._rows = rows
        t = self.tbl
        t.setRowCount(0)
        t.setRowCount(len(rows) + (1 if rows else 0))
        red = QtGui.QBrush(QtGui.QColor("#a4262c"))
        tot = {"w": 0.0, "wg": 0.0, "gv": 0.0, "d": 0.0, "v": 0.0, "t": 0.0,
               "base": 0.0}
        any_gv = False
        for r, s in enumerate(rows):
            ret = s["ret"]
            sg = -1 if ret else 1
            any_gv = any_gv or s["gold_value"] > 0
            for k, key in (("w", "weight"), ("wg", "wages"),
                           ("gv", "gold_value"), ("d", "discount"),
                           ("v", "vat"), ("t", "total"), ("base", "base")):
                tot[k] += sg * float(s.get(key) or 0)
            vals = [s["no"], s["date"], s["kind_label"], s["party"],
                    tk.w(s["weight"]) if s["weight"] is not None else "—",
                    tk.m(s["wages"]),
                    tk.m(s["gold_value"]) if s["gold_value"] else "—",
                    tk.m(s["discount"]) if s["discount"] else "—",
                    tk.m(s["vat"]), tk.m(s["total"])]
            for c, v in enumerate(vals):
                it = num_item(v) if c >= 4 else text_item(v)
                if ret and (c >= 4 or c == 2):
                    it.setForeground(red)
                if c in (0, 2) and s.get("ref_no"):
                    it.setToolTip(f"على الفاتورة {s['ref_no']}")
                t.setItem(r, c, it)
        tk.view_buttons(t, self.C_VIEW, len(rows), self._preview)
        if rows:
            from ui.widgets.common import style_total_row
            n = len(rows)
            vals = ["الإجمالي", "", f"{n} مستند", "", tk.w(tot["w"]),
                    tk.m(tot["wg"]), tk.m(tot["gv"]) if any_gv else "—",
                    tk.m(tot["d"]), tk.m(tot["v"]), tk.m(tot["t"]), ""]
            for c, v in enumerate(vals):
                t.setItem(n, c, num_item(v) if c >= 4 else text_item(v))
            style_total_row(t, n)
        t.setColumnHidden(self.C_GV, not any_gv)
        tk.fix_rows(t, 4)
        title = (f"نتائج البحث «{q}» في كل الفترات" if q
                 else self.period.title())
        self.c_n.set_value(str(len(rows)), title)
        self.c_base.set_value(tk.m(tot["base"]))
        self.c_vat.set_value(tk.m(tot["v"]))
        self.c_total.set_value(tk.m(tot["t"]))
        self.empty.setText("" if rows else (
            f"لا نتائج لـ«{q}»." if q else
            "لا مستندات بهذه الاختيارات في كل الفترات." if
            self.period.mode == "all" else
            f"لا مستندات في {self.period.title()} — اختر «سنوي» أو فترةً "
            "أخرى بالسهمين، أو اضغط «🔍 بحث» لكل السندات في كل الفترات."))
        self.empty.setVisible(not rows)

    def _preview(self, r):
        if not (0 <= r < len(self._rows)):
            return
        try:
            from services import print_manager
            row = self._rows[r]
            print_manager.preview_document(self, row["doc"], row["id"])
        except Exception as e:
            err(self, e)
