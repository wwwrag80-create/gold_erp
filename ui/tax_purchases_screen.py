# -*- coding: utf-8 -*-
"""شاشة المشتريات الضريبية (5.5) — شراء أطقمٍ بفاتورةٍ ضريبية تدخل الخزنة.

كشاشة المبيعات الضريبية تماماً: الباركود ← العدد ← الوزن ← العيار ←
الأجر، والتسعير يُختار في كل فاتورة بالطريقتين نفسيهما (5.12.118):
«حرة» (الأجر فقط) و«تلقائية» (إجمالي الفاتورة وسعر الجرام — `ui.tax_auto`).
الوزن وزن الذهب المقيد وحده بعيار السطر (5.5.1). والمحاسبة في
`models.set_purchases`:

* الأطقم تدخل الخزنة ببطاقاتها (والرقمان التجميعيان إلى حساب الإيطالي).
* ضريبة المدخلات تُقيَّد في حسابها وتنتقل للإقرار الضريبي.
* **مرتجع المشتريات** من فاتورةٍ بعينها: الطقم يُرجع ما دام في الخزنة
  بوزنه كله، ويظهر في كشف المورد «مرتجع مشتريات».
* 5.8.2: **المشتريات العامة** (مصروفات وأصول — كانت شاشةً مستقلة) قسمٌ
  هنا، والسجل يجمع الذهب والمشتريات العامة كلها كما في الإقرار. وطريقة
  الدفع في فاتورة الذهب تُكتب عليها فقط — والسداد بسند صرفٍ يدوي.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

import config
from database.database import db
from models import entities, inventory
from models import set_purchases as sp
from models import tax_invoices as tx
from services import karat_view as kv
from ui import tax_trade_kit as tk
from ui.tax_auto import AutoPricing
from ui.widgets.common import StatChip as Card
from ui.widgets.common import (confirm_post, date_after_edit, date_edit,
                               dstr, enter_chain,
                               err, guard_click, load_pref, make_table, mspin,
                               num_item, posted, reload_combo,
                               row_action_buttons, save_pref, search_combo,
                               tab_widget, text_item, title_label)
from ui.widgets.table_fit import fit_columns

MODE_PREF = "tax_purchase_line_mode"   # 5.8.0: آخر مصدرٍ اختاره المستخدم
VAT_PREF = "tax_purchase_vat_kind"     # 5.12.83: «ضريبية / عادية» — محفوظ
RET_PREF = "tax_purchase_ret_kind"     # 5.12.88: «ضريبي / عادي» للمرتجع
RETURN_REASONS = ("عيبٌ في الطقم", "اختلاف الوزن عن الفاتورة",
                  "إلغاء جزئي للشراء", "إرجاع الفاتورة كاملة")


def _parties(conn):
    return [r for r in entities.list_entities(conn)
            if r["entity_type"] != "internal"]


@tk.vat_scoped
class PurchaseInvoiceTab(AutoPricing, tk.LinePhotos, QtWidgets.QWidget):
    """فاتورة مشتريات الذهب — ضريبية أو عادية. و`ret=True` (5.12.88): مرتجع
    مشترياتٍ **عادي** بالإدخال نفسه (الوزن أو المبلغ أو كلاهما)."""

    PURCHASE = True
    W18 = "reg18"                # وزن السطر في `items` (`ui.tax_auto`)
    # 5.5.2: لا عمود «مصنعية» (الصافي يغني عنه) — وسعر الجرام لكل سطر
    # 5.8.1: «رقم الباركود/الصنف» بدل الباركود، ولا عمود موديل
    # 5.12.79: «الصورة» بعد «م» — كما في شاشة المبيعات والمرتجع
    COLS = ["", "م", "الصورة", tk.ITEM_NO, "العدد", "الوزن", "العيار",
            "سعر الجرام", "الأجر/جم", "قيمة الذهب", "قبل الضريبة",
            tk.VAT_HEAD, tk.INCL_HEAD]
    C_PIC = 2
    C_GP, C_RATE, C_GV, C_NET = 7, 8, 9, 10
    # 5.12.24: الضريبة بعد الأجور ثم «شامل الضريبة» — الصافي النهائي
    C_VAT, C_INCL = 11, 12

    def __init__(self, user, ret=False):
        super().__init__()
        self.user = user
        self.ret = bool(ret)
        self.items = []
        self._wage18 = 0.0
        self._plain_state = False
        self._editing = None         # 5.12.83: فاتورةٌ عادية قيد التعديل
        self._auto_init()            # 5.12.118: «تلقائية»
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addWidget(self._build_edit_bar())
        lay.addWidget(self._build_header())
        lay.addWidget(self._build_entry())
        lay.addWidget(self._build_items(), 1)
        self.btn_post = kit.PushButton("✔ ترحيل فاتورة المشتريات الضريبية")
        self.btn_post.setObjectName("primary")
        self.btn_post.setMinimumHeight(40)
        self.btn_post.clicked.connect(self.post)
        b_clear = kit.PushButton("تفريغ")
        b_clear.setObjectName("ghost")
        b_clear.clicked.connect(self.clear)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(self.btn_post, 1)
        row.addWidget(b_clear)
        lay.addLayout(row)
        self.pricing.changed.connect(self._pricing_changed)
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
        self._pricing_changed()

    # ══════════ نوع الفاتورة: ضريبية · عادية (5.12.83) ══════════
    def _plain(self):
        return bool(getattr(self, "_plain_state", False))

    def _vat_kind_changed(self):
        plain = self.vat_kind.is_plain()
        if plain == self._plain_state:
            return
        if plain and self._incl():
            self.pricing.set_values(self.pricing.pricing(),
                                    self.pricing.price.value(),
                                    self.pricing.karat.currentData())
        self._plain_state = plain
        self.pricing.set_plain(plain)
        self._apply_plain()
        self._pricing_changed()

    def _apply_plain(self):
        plain = self._plain()
        self.l_vat.setVisible(not plain and not self._auto_on())
        self.e_vat.setVisible(not plain and not self._auto_on())
        self.tbl.setColumnHidden(self.C_VAT, plain)
        self.tbl.setColumnHidden(self.C_INCL, plain)
        self.totals.set_plain(plain)
        self.sup_inv.setPlaceholderText("اختياري" if plain else "إلزامي")
        self.e_wo.setPlaceholderText("اختياري — رقم أو وصف" if plain else
                                     "الرقم كما في فاتورة المورد")
        self.e_net.setToolTip(
            "اكتب المبلغ وحده (بلا وزن) أو مع الوزن فيُحسب منه الأجر" if plain
            else "اكتب مبلغ السطر شاملاً الضريبة — يُحسب منه الأجر تلقائياً"
                 " (قبل الضريبة = المبلغ ÷ 1.15)")
        self._post_text()

    def _post_text(self):
        ed = getattr(self, "_editing", None)
        self.btn_post.setText(
            f"✔ حفظ التعديل ({ed['no']})" if ed else
            "✔ ترحيل مرتجع المشتريات العادي" if self.ret else
            "✔ ترحيل فاتورة المشتريات العادية" if self._plain() else
            "✔ ترحيل فاتورة المشتريات الضريبية")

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
            self.pricing.drop_temp()     # 5.12.118: طريقة الفاتورة القديمة
        self.vat_kind.setEnabled(not ed)
        self.src_mode.setEnabled(not ed)
        if ed:
            self.edit_lbl.setText(
                "✏ تعديل " + ("مرتجع المشتريات العادي" if self.ret else
                              "فاتورة المشتريات العادية")
                + f" {ed['no']} — عدّل الأسطر"
                " والبيانات ثم «حفظ التعديل»: تُستبدل برقمها نفسه.")
        self._post_text()

    def _own_no(self, no):
        """رقم طقمٍ من الفاتورة قيد التعديل — يُعاد شراؤه بها فلا يُرفض."""
        ed = getattr(self, "_editing", None)
        return bool(ed and no in ed.get("wo_nos", ()))

    def cancel_edit(self):
        self._set_editing(None)
        self.clear()

    def load_plain(self, doc_id):
        """(5.12.83) يعيد فاتورة مشترياتٍ عادية إلى الشاشة لتعديلها."""
        from models import line_photos
        with db(readonly=True) as conn:
            d = sp.get(conn, doc_id)
            if not d or d["is_deleted"] or d["kind"] != (
                    "purchase_return" if self.ret else "purchase"):
                raise ValueError("المستند غير موجود أو محذوف")
            if not d.get("plain"):
                raise ValueError("التعديل هنا للفواتير العادية (بلا ضريبة)"
                                 " وحدها — الضريبية لا تُعدَّل")
            items = []
            for ln in d["lines"]:
                p = line_photos.set_purchase_photo(conn, d["id"],
                                                   ln["line_no"])
                only = (float(ln["net"] or 0)
                        if float(ln["registered_weight"] or 0) <= 0 else 0.0)
                items.append({
                    "wo_no": ln["wo_no"],
                    "pieces": int(ln["pieces"] or (0 if only else 1)),
                    **({"amount": only} if only else {}),
                    "reg18": float(ln["registered_weight"]),
                    "model": ln["model_no"] or "",
                    "karat": int(ln["karat"] or kv.active()),
                    "wage18": float(ln["wage_per_gram"] or 0),
                    "gold_price": float(ln["gold_price"] or 0),
                    "piece_price": float(ln["piece_price"] or 0),
                    **({"photo": str(p)} if p else {})})
        free = bool(d.get("free_lines"))
        self.vat_kind.set_plain(True)
        self.src_mode.blockSignals(True)
        self.src_mode.set_mode("free" if free else "vault")
        self.src_mode.blockSignals(False)
        with db(readonly=True) as conn:
            self._reload_dest(conn, want=str(d.get("dest_account_id") or ""))
        self.pricing.set_values(d["pricing"], d.get("gold_price") or 0,
                                d.get("price_karat") or 0)
        i = self.supplier.findData(d["supplier_id"])
        if i >= 0:
            self.supplier.setCurrentIndex(i)
        self.sup_inv.setText(d.get("supplier_inv_no") or "")
        self.date.setDate(QtCore.QDate.fromString(d["doc_date"],
                                                  "yyyy-MM-dd"))
        j = self.pay.cb.findData(d.get("pay_account_id")
                                 if d.get("pay_account_id") else tk.CREDIT)
        if j >= 0:
            self.pay.cb.setCurrentIndex(j)
        self.notes.setText(d.get("notes") or "")
        self.disc.blockSignals(True)
        self.disc.setValue(float(d.get("discount") or 0))
        self.disc.blockSignals(False)
        self._clear_entry()
        self.items = items
        self._set_editing({"id": d["id"], "no": d["doc_no"],
                           "entry_id": d["entry_id"], "free": free,
                           "wo_nos": {it["wo_no"] for it in items}})
        self._render()

    # ══════════ المصدر: يدوي حر · أطقم الخزنة (5.8.0) ══════════
    def _free(self):
        return self.src_mode.is_free()

    def _mode_changed(self):
        save_pref(MODE_PREF, self.src_mode.mode(), self.user.get("username"))
        self.items = []
        self._clear_entry()
        with db(readonly=True) as conn:
            self._reload_dest(conn)
        self._render()

    def _show_balance(self):
        if not self._free() or self.dest.currentData() is None:
            self.dest_bal.setText("")
            return
        try:
            with db(readonly=True) as conn:
                self.dest_bal.setText(tk.balance_text(
                    conn, self.dest.currentData()))
        except Exception:                            # noqa: BLE001
            self.dest_bal.setText("")

    def _build_header(self):
        box = tk.section("① بيانات المرتجع" if self.ret else
                         "① بيانات الفاتورة")
        # 5.8.4: أي حساب — مورد · عميل · جهة أخرى · نوعٌ أنشأه المستخدم
        self.supplier = search_combo("اكتب اسم الحساب…")
        b_new = kit.PushButton("+ جديد")
        b_new.setObjectName("ghost")
        b_new.setToolTip("حسابٌ جديد: اختر نوعه (مورد · عميل · جهة …) واكتب"
                         " اسمه")
        b_new.clicked.connect(self.new_supplier)
        self.sup_inv = kit.LineEdit()
        self.sup_inv.setPlaceholderText("إلزامي")
        self.date = date_edit()
        # 5.12.118: كالمبيعات — «حرة» (الأجر فقط) و«تلقائية» لا غير
        self.pricing = tk.PricingBox(with_price=False, sales=True, buy=True)
        # 5.8.2: الدفع «آجل» أو صندوقٌ/بنك — يُكتب على الفاتورة فقط، والسداد
        # بسند صرفٍ يدوي من «سندات قبض/صرف»
        self.pay = tk.PayCombo("آجل — على حساب المورد",
                               username=self.user.get("username", ""))
        # «حساب المخزون»: الحساب الذي يدخله وزن الفاتورة (ومنه يخرج)
        self.dest = kit.ComboBox()
        self.dest.setToolTip("الحساب الذي يدخله وزن هذه الفاتورة — ومنه "
                             "يخرج عند بيعه")
        self.dest.currentIndexChanged.connect(self._dest_changed)
        b_acc = kit.PushButton("+")
        b_acc.setObjectName("ghost")
        b_acc.setToolTip("حساب مخزونٍ جديد")
        b_acc.clicked.connect(self.new_account)
        self.notes = kit.LineEdit()
        self.notes.setPlaceholderText("اختياري")
        # 5.8.0: يدوي حر (افتراضي) أو أطقمٌ تدخل الخزنة ببطاقاتها
        self.src_mode = tk.ModeBox("إلى أطقم الخزنة")
        self.dest_bal = QtWidgets.QLabel("")
        self.dest_bal.setObjectName("cardSub")
        self.disc = tk.discount_spin()
        self.disc.setToolTip("خصمٌ نقدي من المورد على الفاتورة كلها (ريال) — "
                             "يُطرح من الصافي قبل الضريبة")
        self.disc.valueChanged.connect(lambda *_: self._render())
        # 5.12.83: «ضريبية / عادية» — يبقى محفوظاً حتى يُغيَّر
        self.vat_kind = tk.VatKindBox(VAT_PREF,
                                      self.user.get("username", ""))
        # 5.12.116: خاناتٌ تضيق مع النافذة — فلا تنسحب الشاشة يميناً ويساراً
        for f in (self.notes, self.disc, self.sup_inv):
            f.setMinimumWidth(92)
        dest_f = tk.field("حساب المخزون", tk.hbox(self.dest, b_acc))
        dest_f.layout().addWidget(self.dest_bal)
        self.kind_field = tk.field("الضريبة", self.vat_kind)
        self.mode_field = tk.field("الأصناف", self.src_mode)
        # 5.12.100: «طريقة الدفع» لا تظهر (طلب صاحب النظام) — الفاتورة على
        # حساب المورد، والسداد كما كان بسندٍ من «سندات قبض/صرف»
        self.pay.setParent(box)
        self.pay.hide()
        r1 = tk.hbox(self.kind_field,
                     tk.field("الحساب (مورد · عميل · جهة)",
                              tk.hbox(self.supplier, b_new)),
                     tk.field("رقم فاتورة المورد", self.sup_inv),
                     tk.field("التاريخ", self.date), stretch=[2, 5, 2, 1])
        # «الإجمالي شامل الضريبة» مكان الخصم في «تلقائية» — ولا تتّسع الشاشة
        self.disc_field = tk.field("خصم نقدي (ريال)", self.disc)
        self._build_total()
        r2 = tk.hbox(tk.field("طريقة التسعير", self.pricing),
                     self.mode_field, dest_f,
                     self.disc_field, self.total_field,
                     tk.field("ملاحظات", self.notes),
                     stretch=[3, 3, 3, 1, 1, 2])
        v = QtWidgets.QVBoxLayout(box)
        v.setSpacing(6)
        v.addLayout(r1)
        v.addLayout(r2)
        return box

    # ── «إلى حساب» ──
    def _dest_pref(self):
        return ("tax_purchase_dest_free" if self._free()
                else "tax_purchase_dest")

    def _reload_dest(self, conn, want=None):
        from models import tax_free
        keep = want if want is not None else (
            str(load_pref(self._dest_pref(), "")).strip())
        self.dest.blockSignals(True)
        self.dest.clear()
        rows = (tax_free.stock_accounts(conn) if self._free()
                else sp.dest_accounts(conn))
        for r in rows:
            self.dest.addItem(f"{r['code']} — {r['name']}", int(r["id"]))
        i = -1
        if keep:
            i = self.dest.findData(int(keep)) if str(keep).isdigit() else -1
            if i < 0:
                i = next((j for j in range(self.dest.count())
                          if self.dest.itemText(j).startswith(f"{keep} ")),
                         -1)
        if i < 0:
            first = tax_free.TAX_STOCK if self._free() else "1200"
            i = next((j for j in range(self.dest.count())
                      if self.dest.itemText(j).startswith(f"{first} ")), 0)
        self.dest.setCurrentIndex(i)
        self.dest.blockSignals(False)
        self._show_balance()

    def _dest_changed(self, *_):
        if self.dest.currentData():
            save_pref(self._dest_pref(), str(self.dest.currentData()),
                      self.user.get("username"))
        self._show_balance()

    def new_account(self):
        from ui.sales_screen import NewSourceDialog
        dlg = NewSourceDialog(self, self.user["username"])
        dlg.setWindowTitle("حساب جديد تدخله الأطقم")
        dlg.name.setPlaceholderText("مثال: الألماس · ذهب مشغول المعرض")
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            with db(readonly=True) as conn:
                self._reload_dest(conn, dlg.account_id)
            self._dest_changed()

    def _build_entry(self):
        box = tk.section("② إدخال السطر المرتجع" if self.ret else
                         "② إدخال الصنف كما في فاتورة المورد")
        self.e_wo = kit.LineEdit()
        self.e_wo.setPlaceholderText("الرقم كما في فاتورة المورد")
        self.e_wo.editingFinished.connect(self._check_no)
        self.e_pieces = kit.SpinBox()
        self.e_pieces.setRange(1, 999)
        self.e_pieces.setButtonSymbols(QtWidgets.QAbstractSpinBox.NoButtons)
        self.e_pieces.setAlignment(QtCore.Qt.AlignCenter)
        self.e_reg = tk.wspin()
        self.e_reg.setToolTip("وزن الذهب كما في فاتورة المورد — "
                              "بالعيار المختار بجانبه")
        self.e_reg.valueChanged.connect(self._line_changed)
        self.e_reg.valueChanged.connect(self._auto_weight_typed)
        # 5.8.1: لا خانة موديل — يبقى الحقل مخفياً للتوافق
        self.e_model = kit.LineEdit()
        self.e_model.setVisible(False)
        self.e_karat = tk.karat_combo()
        self.e_karat.currentIndexChanged.connect(self._karat_changed)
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
        self._incl_total = None
        self._was_incl = False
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
        self._vat_col, self._net_col = 6, 7
        for c, (label, wd, st) in enumerate(fields):
            if wd is not self.pic:
                wd.setMinimumWidth(88)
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
        enter_chain(self, [self.supplier, self.sup_inv, self.date,
                           self.pricing.mode, self.dest, self.disc,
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
        self.totals = tk.TotalsRow("ضريبة المدخلات", "تُخصم في الإقرار")
        self.hint = QtWidgets.QLabel("")
        self.hint.setObjectName("cardSub")
        self.hint.setWordWrap(True)
        v = QtWidgets.QVBoxLayout(box)
        v.addWidget(self.tbl, 1)
        v.addWidget(self.hint)
        v.addWidget(self.totals)
        return box

    def new_supplier(self):
        from ui.tax_sales_screen import NewCustomerDialog
        dlg = NewCustomerDialog(self, self.user["username"], "supplier")
        if dlg.exec_() == QtWidgets.QDialog.Accepted:
            self.reload()
            i = self.supplier.findData(dlg.customer_id)
            if i >= 0:
                self.supplier.setCurrentIndex(i)

    def _k(self):
        return int(self.e_karat.currentData() or kv.active())

    def _incl(self):
        return self.pricing.inclusive()

    def _pricing_changed(self):
        piece, riyal = self.pricing.is_piece(), self.pricing.is_riyal()
        auto = self._auto_on()
        incl = self._incl()
        if incl != self._was_incl:
            f = 1 + tx.vat_rate()
            for it in self.items:
                if incl:
                    net = tk.line_calc(it["reg18"], it["wage18"],
                                       it["piece_price"], self._line_pricing(
                                           it.get("gold_price") or 0,
                                           it["karat"]))[2]
                    it["incl"] = round(net * f, 2)
                else:
                    it.pop("incl", None)
            self._was_incl = incl
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(0)
            self.e_rate.blockSignals(False)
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
        if (incl or auto) and self.disc.value():
            self.disc.setValue(0)
        self.disc.setEnabled(not incl)
        self._auto_show()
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
        if not auto:
            self._rate_typed()
        self._render()
        self._auto_begin()

    def _line_pricing(self, gold_price=None, karat=None):
        return tk.line_pricing(
            self.pricing.pricing(),
            self.e_gp.value() if gold_price is None else gold_price,
            self._k() if karat is None else karat)

    def _check_no(self):
        no = self.e_wo.text().strip()
        if self._free() or not no or inventory.is_bulk_no(no) or \
                self._own_no(no):
            return                   # الحر: الرقم وصفٌ — ولو تكرّر
        if any(x["wo_no"] == no for x in self.items):
            err(self, f"الرقم {no} مكرّر في الفاتورة")
            self.e_wo.selectAll()
            return
        with db(readonly=True) as conn:
            have = inventory.get_wo_by_no(conn, no)
        if have is not None:
            err(self, f"الرقم {no} موجود في خزنتك من قبل — لكل طقمٍ "
                      "رقمه")
            self.e_wo.selectAll()

    def _rate_typed(self, *_):
        if not self.pricing.is_piece():
            self._wage18 = kv.rate_store(self.e_rate.value(), self._k())
        if self.sender() is self.e_rate:
            self._incl_total = None      # الأجر للجرام كُتب — الإجمالي منه
            self._amount_typed = False
        if not self._auto_rate_typed():
            self._line_changed()

    def _karat_changed(self, *_):
        """العيار: ما كُتب بيد المستخدم يبقى كما كُتب — وزناً أو أجراً بالعيار
        الجديد؛ و«تلقائية» تحوّل إليه سعر الجرام وتعيد حساب الآخر."""
        self._auto_karat()
        if not self._auto_on():
            self._rate_typed()
            return
        if self._auto_by == "wage":
            self._wage18 = kv.rate_store(self.e_rate.value(), self._k())
        self._auto_fill()

    def _w18(self):
        """وزن سطر الإدخال بمكافئ 18 — و«تلقائية» بدقّة المحسوب."""
        v, k = self.e_reg.value(), self._k()
        if self._auto_w18 and self._auto_on() and \
                abs(v - kv.g(self._auto_w18, k)) <= 0.0051:
            return self._auto_w18
        return kv.store(v, k)

    def _incl_line(self):
        """إجمالي سطر الإدخال شاملاً الضريبة (5.8.5)."""
        if self.pricing.is_piece():
            return round(self.e_rate.value(), 2)
        if self._incl_total is not None:
            return self._incl_total
        from services import gold_math
        return gold_math.total_wages(self._wage18, self._w18())

    def _net_edited(self, txt):
        """كُتب مبلغ السطر شاملاً الضريبة — يُشتقّ منه الأجر (أو سعر الطقم).
        5.12.25: في كل طريقة — و«سعر الجرام + الأجر» تُطرح منه قيمة الذهب."""
        x = tk.num_text(txt)
        if self._amount_first(x):
            return
        piece = self.pricing.is_piece()
        if self._incl():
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
        wage18, price, _net, vat, why = tk.incl_back(
            x, self._w18(), self._line_pricing(), piece)
        self.e_net.setToolTip(why or "الأجر حُسب من هذا المبلغ تلقائياً")
        if why:
            self.e_vat.setText("—")
            return
        self.e_rate.blockSignals(True)
        if piece:
            self.e_rate.setValue(price)
        else:
            self._wage18 = wage18
            self.e_rate.setValue(kv.rate(wage18, self._k()))
        self.e_rate.blockSignals(False)
        self.e_vat.setText(tk.m(vat) if x else "")

    def _line_changed(self, *_):
        if self._keep_amount() or self._auto_on():
            return                       # «تلقائية»: الأجر من إجمالي الفاتورة
        if self.e_reg.value() <= 0 and not self.pricing.is_piece():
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
            return
        if self.e_reg.value() <= 0:
            self.e_net.clear()
            self.e_vat.clear()
            return
        t = self._line_pricing()
        piece = self.e_rate.value() if self.pricing.is_piece() else 0
        _a, _b, net, why = tk.line_calc(self._w18(), self._wage18, piece, t)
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

    def _clear_entry(self):
        if "pic" in self.__dict__:
            self._set_line_photo(None)
        self._amount_typed = False
        self._auto_by, self._auto_w18 = "", 0.0
        self.e_wo.clear()
        self.e_model.clear()
        self.e_net.clear()
        self.e_vat.clear()
        self.e_pieces.setValue(1)
        for s in (self.e_reg, self.e_rate):
            s.blockSignals(True)
            s.setValue(0)
            s.blockSignals(False)
        self._wage18 = 0.0
        self._incl_total = None

    def add_item(self):
        no = self.e_wo.text().strip()
        plain = self._plain()
        if not no and not plain:
            return False
        try:
            # 5.12.88: العادية — وزنٌ فقط أو مبلغٌ فقط، والرقم اختياري
            amount = self._typed_amount()
            if amount > 0:
                if no and not self._free():
                    self.e_reg.setFocus()
                    raise ValueError(f"اكتب وزن الطقم {no} — ولإضافة مبلغٍ"
                                     " وحده امسح الرقم")
                self._add_amount(no, amount)
                return True
            if plain and self.e_reg.value() <= 0:
                raise ValueError(self._auto_missing() if self._auto_on()
                                 else self._plain_missing())
            if not no:
                if not self._free():
                    self.e_wo.setFocus()
                    raise ValueError(
                        "اكتب رقم الطقم ليدخل الخزنة ببطاقته — ولإضافة وزن"
                        " ذهبٍ بلا رقم اختر «إدخال يدوي حر»")
                from models import tax_free
                no = tax_free.auto_name(self.e_reg.value(), purchase=True)
            if not self._free() and not inventory.is_bulk_no(no):
                if any(x["wo_no"] == no for x in self.items):
                    raise ValueError(f"الرقم {no} مكرّر في الفاتورة")
                with db(readonly=True) as conn:
                    if inventory.get_wo_by_no(conn, no) is not None \
                            and not self._own_no(no):
                        raise ValueError(f"الرقم {no} موجود في خزنتك"
                                         " من قبل — لكل طقمٍ رقمه")
            reg = self._w18()
            if reg <= 0:
                raise ValueError(self._auto_missing() if self._auto_on()
                                 else "اكتب الوزن")
            if self.pricing.is_riyal() and self.e_gp.value() <= 0:
                self.e_gp.setFocus()
                raise ValueError(self._gp_missing())
            if self.pricing.is_piece() and self.e_rate.value() <= 0:
                raise ValueError("اكتب سعر الطقم بالريال")
            incl = None
            if self._incl():
                if self.e_net.hasFocus():
                    self._net_edited(self.e_net.text())
                incl = self._incl_line()
                if incl <= 0:
                    raise ValueError("اكتب المبلغ شاملاً الضريبة — الأجر "
                                     "للجرام أو إجمالي السطر")
        except ValueError as e:
            err(self, e)
            return False
        self.items.append({
            "wo_no": no, "pieces": self.e_pieces.value(), "reg18": reg,
            "model": self.e_model.text().strip(),
            "karat": self._k(), "wage18": self._wage18,
            "gold_price": self._entry_gp(),
            "piece_price": (self.e_rate.value() if self.pricing.is_piece()
                            else 0.0)})
        if self._auto_on() and self._auto_by == "wage":
            self.items[-1]["auto_w"] = True
            self._auto_wage = self._wage18
        if incl is not None:
            self.items[-1]["incl"] = incl
        if self.__dict__.get("_line_photo"):
            self.items[-1]["photo"] = self._line_photo
        self._clear_entry()
        self._render()
        if not self._free():
            from ui.widgets import order_notice
            order_notice.show(self, self.items[-1]["model"])
        return True

    def _add_amount(self, no, amount):
        """(5.12.88) سطر «مبلغ فقط» في العادية — بلا ذهب."""
        from models import tax_free
        self.items.append({
            "wo_no": no or tax_free.auto_name(0, purchase=True), "pieces": 0,
            "reg18": 0.0, "model": "", "karat": self._k(), "wage18": 0.0,
            "gold_price": 0.0, "piece_price": 0.0, "amount": amount,
            **({"photo": self._line_photo}
               if self.__dict__.get("_line_photo") else {})})
        self._clear_entry()
        self._render()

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
        self._set_line_photo(it.get("photo"))
        self.e_wo.setText(self._item_no(it))
        self.e_pieces.setValue(int(it["pieces"]))
        tk.set_karat(self.e_karat, it["karat"])
        self.e_model.setText(it["model"])
        rate = (it["piece_price"] if self.pricing.is_piece()
                else kv.rate(it["wage18"], it["karat"]))
        self._wage18 = it["wage18"]
        if it.get("incl") is not None:
            # شامل الضريبة: يعود المبلغ كما كُتب (والأجر للجرام منه)
            x = float(it["incl"])
            if self.pricing.is_piece():
                rate = x
            else:
                self._wage18 = round(x / it["reg18"], 6) if it["reg18"] \
                    else 0.0
                rate = kv.rate(self._wage18, it["karat"])
        for s, v in ((self.e_reg, kv.g(it["reg18"], it["karat"])),
                     (self.e_rate, rate)):
            s.blockSignals(True)
            s.setValue(v)
            s.blockSignals(False)
        if it.get("incl") is not None and not self.pricing.is_piece():
            self._incl_total = round(float(it["incl"]), 2)
        if it.get("gold_price"):
            self.e_gp.blockSignals(True)
            self.e_gp.setValue(it["gold_price"])
            self.e_gp.blockSignals(False)
            self._auto_karat()
        self._line_changed()
        self._render()
        f = self._auto_edit(it) if self._auto_on() else self.e_rate
        f.setFocus()
        f.selectAll()

    def _render(self):
        t = self.tbl
        if self._incl() and self.items:
            tk.apply_incl(self.items, self.pricing.pricing(), "reg18")
        if self._auto_on():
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
            wg, gv, net, why = tk.item_calc(it, "reg18", tp, self._plain())
            only = bool(it.get("amount"))
            if why:
                bad.append(f"{it['wo_no']}: {why}")
            tw += it["reg18"]
            tgv += gv
            twg += wg
            npcs += int(it["pieces"])
            k = it["karat"]
            vals = [r + 1, None, it["wo_no"],
                    "—" if only else str(it["pieces"]),
                    "—" if only else tk.wk(it["reg18"], k),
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
        self._auto_totals()
        msgs = bad
        if self._auto_note(bad):
            return
        self.hint.setText("⚠ " + " · ".join(msgs) if msgs else (
            tk.incl_hint(self.items, piece) if self._incl() and self.items
            else
            "مرتجع مشتريات عادي بلا ضريبة: يخرج وزنه من حساب المخزون ويُنقص"
            " ما للمورد — أضف السطر بالوزن أو المبلغ أو كليهما، والرقم"
            " اختياري" if self.ret else
            "فاتورة مشتريات عادية بلا ضريبة مدخلات — أضف السطر بالوزن فقط أو"
            " المبلغ فقط أو كليهما، والرقم اختياري. لا تدخل الإقرار، وتُحذف"
            " وتُعدَّل من تبويب «الفواتير العادية»" if self._plain()
            else
            "الذهب يُقيَّد للمورد وزناً، والضريبة على الأجور وحدها"
            if not riyal else
            "الفاتورة كلها بالريال: الصافي = الوزن × (سعر الجرام + الأجر)"
            " — والضريبة عليه كله" if not piece else
            "الفاتورة كلها بالريال: الصافي سعر الطقم — والضريبة عليه كله"))

    def clear(self):
        self.items = []
        self.sup_inv.clear()
        self.notes.clear()
        self._auto_clear()
        self.disc.blockSignals(True)
        self.disc.setValue(0)
        self.disc.blockSignals(False)
        self._show_balance()
        self._clear_entry()
        self._render()

    def post(self):
        try:
            sid = self.supplier.currentData()
            if sid is None:
                raise ValueError("اختر المورد")
            plain = self._plain()
            ed = self._editing
            if not self.sup_inv.text().strip() and not plain:
                raise ValueError("اكتب رقم فاتورة المورد — بها تُخصم ضريبة "
                                 "المدخلات")
            if (self.e_wo.text().strip() or plain) and (
                    self.e_reg.value() > 0 or self._typed_amount() > 0):
                if not self.add_item():
                    return
            if not self.items:
                raise ValueError("أضف سطراً واحداً على الأقل — بالوزن أو"
                                 " المبلغ" if plain else
                                 "أضف طقماً واحداً على الأقل")
            if self._incl():
                tk.apply_incl(self.items, self.pricing.pricing(), "reg18")
            self._auto_check()
            for it in self.items:
                t = self._line_pricing(it.get("gold_price") or 0, it["karat"])
                why = tk.item_calc(it, "reg18", t, plain)[3]
                if why:
                    raise ValueError(f"{it['wo_no']}: {why}")
            if self.dest.currentData() is None:
                raise ValueError("اختر الحساب الذي تدخله الأطقم («إلى حساب»)")
            T = self.totals
            free = self._free()
            disc = self.disc.value()
            pay, pay_acc = self.pay.pay()
            sup_no = self.sup_inv.text().strip()
            ret = self.ret
            doc = ("مرتجع مشتريات عادي" if ret else
                   "فاتورة مشتريات عادية" if plain else
                   "فاتورة مشتريات ضريبية")
            weight = sum(it["reg18"] for it in self.items)
            if not confirm_post(
                    self, (f"حفظ تعديل {ed['no']} — " if ed else "") + doc
                          + (" إلى" if ret else " من")
                          + f" «{self.supplier.currentText()}»"
                          + (f" رقم {sup_no}" if sup_no else "") + " — "
                          f"{self.pricing.label()}\n"
                          f"{len(self.items)} سطر{self._line_kinds()} · "
                          + (f"الوزن {tk.w(weight)} {kv.unit()} · "
                             if plain else "") +
                          f"الصافي {T.text(T.c_net)}"
                          + (f" (بعد خصم {tk.m(disc)})" if disc else "")
                          + (f" = {T.text(T.c_total)} ريال بلا ضريبة\n"
                             if plain else
                             f" + ضريبة المدخلات {T.text(T.c_vat)} = "
                             f"{T.text(T.c_total)} ريال\n")
                          + ("لا ذهب في هذا المستند — مبلغٌ فقط."
                             if plain and weight <= 0 else
                             f"الوزن يخرج من «{self.dest.currentText()}»."
                             + self._vault_note(self.items) if ret else
                             f"الوزن يدخل «{self.dest.currentText()}» "
                             "(إدخال يدوي — بلا بطاقات أطقم)." if free else
                             f"الأطقم تدخل «{self.dest.currentText()}»."),
                    self.date):
                return
            v = self.pricing.values()
            if self.pricing.is_riyal():
                # سعر الفاتورة سعرُ أول سطر — ولكل سطرٍ سعره بعياره
                first = next((it for it in self.items
                              if not it.get("amount")), self.items[0])
                v["gold_price"] = first["gold_price"]
                v["price_karat"] = first["karat"]
            lines = [{"wo_no": it["wo_no"], "model_no": it["model"],
                      "amount": it.get("amount") or 0,
                      "pieces": it["pieces"], "registered": it["reg18"],
                      "standing": it["reg18"], "karat": it["karat"],
                      "wage": it["wage18"], "piece_price": it["piece_price"],
                      "gold_price": it.get("gold_price") or 0}
                     for it in self.items]

            def make(conn):
                return sp.create_purchase(
                    conn, sid, dstr(self.date), sup_no,
                    lines, self.user["username"], v["pricing"],
                    v["gold_price"], v["price_karat"], self.notes.text(),
                    dest_account_id=self.dest.currentData(),
                    mode=self.src_mode.mode(), discount=disc,
                    pay_mode=pay, pay_account_id=pay_acc, vat=not plain,
                    ret=ret)

            with db() as conn:
                if ed:
                    # التعديل: تُلغى الأصل (فتخرج أطقمها) وتصدر المعدّلة
                    # برقمها ووقتها (5.12.96) — في المعاملة نفسها
                    from models import editing
                    if not sp.is_plain(conn, ed["id"]):
                        raise ValueError("الفاتورة لم تعد عادية — لا تُعدَّل")
                    res = editing.repost_plain(conn, ed["entry_id"],
                                               self.user["username"], make)
                else:
                    res = make(conn)
            pics = [(n, it["photo"]) for n, it in enumerate(self.items, 1)
                    if it.get("photo")]
            self._set_editing(None)
            self.clear()
            self._save_photos(res["id"], pics)
            msg = ((f"تم تعديل {ed['no']} ← " if ed else
                    "تم ترحيل ")
                   + ("مرتجع المشتريات العادي " if ret else
                      "فاتورة المشتريات العادية " if plain else
                      "فاتورة المشتريات ")
                   + f"{res['doc_no']} " + ("إلى " if ret else "من ")
                   + f"{res['supplier_name']} — {res['n']} سطر\n"
                   f"الإجمالي {tk.m(res['total'])} ريال"
                   + ("" if plain else
                      f" (ضريبة المدخلات {tk.m(res['vat'])})"))
            if not res.get("vat_number_set") and not plain:
                msg += ("\n⚠ رقمك الضريبي غير مسجّل في بيانات المنشأة — "
                        "سجّله لتُخصم ضريبة المدخلات في الإقرار")
            posted(self, msg, "set_purchase", res["id"],
                   editing=bool(ed))
        except Exception as e:
            err(self, e)

    def _save_photos(self, doc_id, pics):
        """5.12.79: صور الأسطر مع المستند — برقم السطر (1، 2، …) كما رُحِّل."""
        if not pics:
            return
        from models import line_photos
        from ui.widgets.common import info
        try:
            with db() as conn:
                key = line_photos.set_purchase_key(doc_id)
                for n, path in pics:
                    line_photos.attach(conn, key, n, path,
                                       self.user["username"])
        except Exception as e:                    # noqa: BLE001
            info(self, f"رُحِّلت الفاتورة، ولم تُحفظ صور بعض أسطرها:\n{e}",
                 "صور الأسطر")

    def reload(self):
        with db(readonly=True) as conn:
            rows = _parties(conn)
            self._reload_dest(conn)
            self.pay.reload(conn)
        reload_combo(self.supplier, rows, tk.party_text)


class PurchaseReturnTab(QtWidgets.QWidget):
    # 5.8.1: «رقم الباركود/الصنف» ولا موديل — ونوع التسعير وسعر السطر
    COLS = ["", tk.ITEM_NO, "العدد", "الوزن", "العيار", "نوع التسعير",
            "السعر", "الحالة", "وزن المرتجع", "قبل الضريبة",
            tk.VAT_HEAD, tk.INCL_HEAD]
    C_SPIN, C_NET, C_VAT, C_INCL = 8, 9, 10, 11

    def __init__(self, user):
        super().__init__()
        self.user = user
        self._rows, self._spins, self._orig = [], [], None
        self.doc = search_combo("اكتب رقم الفاتورة أو المورد…")
        self.doc.currentIndexChanged.connect(self._load)
        self.date = date_edit()
        self.reason = kit.ComboBox()
        self.reason.setEditable(True)
        self.reason.addItems(RETURN_REASONS)
        self.reason.setCurrentIndex(-1)
        self.reason.lineEdit().setPlaceholderText("سبب المرتجع — إلزامي")
        self.info = QtWidgets.QLabel("—")
        self.info.setObjectName("cardSub")
        self.info.setWordWrap(True)
        head = tk.section("① فاتورة المشتريات الأصلية")
        hv = QtWidgets.QVBoxLayout(head)
        hv.setSpacing(6)
        hv.addLayout(tk.hbox(tk.field("الفاتورة", self.doc),
                             tk.field("تاريخ المرتجع", self.date),
                             tk.field("سبب المرتجع", self.reason),
                             stretch=[5, 1, 3]))
        hv.addWidget(self.info)
        enter_chain(self, [self.doc, self.date, self.reason],
                    on_last=lambda: tk.first_spin(self._spins), within=self)
        self.tbl = make_table()
        self.tbl.setColumnCount(len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        self.tbl.setMinimumHeight(220)
        fit_columns(self.tbl, [4, 12, 5, 7, 5, 9, 13, 11, 10, 9, 8, 10])
        self.tbl.itemChanged.connect(self._checked)
        lines = tk.section("② الأصناف المرتجعة للمورد")
        bl = QtWidgets.QVBoxLayout(lines)
        bl.addWidget(self.tbl, 1)
        self.totals = tk.TotalsRow("ضريبة المدخلات المردودة")
        btn = kit.PushButton("✔ ترحيل مرتجع المشتريات")
        btn.setMinimumHeight(40)
        btn.clicked.connect(self.post)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addWidget(head)
        lay.addWidget(lines, 1)
        lay.addWidget(self.totals)
        lay.addWidget(btn)

    @staticmethod
    def _label(r):
        return (f"{r['doc_no']} — {r['supplier_name']} — فاتورة المورد "
                f"{r['supplier_inv_no']} — {tk.m(r['total'])} ريال — "
                f"{r['doc_date']}")

    def reload(self):
        with db(readonly=True) as conn:
            rows = sp.open_purchases(conn)
        reload_combo(self.doc, rows, self._label)
        self._load()

    def _load(self, *_):
        did = self.doc.currentData()
        self._rows, self._spins, self._orig = [], [], None
        info = "—"
        if did is not None:
            with db(readonly=True) as conn:
                self._orig = sp.get(conn, did)
                self._rows = sp.returnable(conn, did)
            o = self._orig
            free = bool(o.get("free_lines"))
            disc = float(o.get("discount") or 0)
            info = (f"المورد: {o['supplier_name']} · نوع التسعير: "
                    f"{tx.PRICING_LABEL.get(o['pricing'], '')}"
                    + (f" · خصم الأصل {tk.m(disc)} — يُردّ منه بنسبة المرتجع"
                       if disc else "")
                    + ("\nيُرجع من كل سطرٍ ما بقي من وزنه (كله أو جزءٌ منه)"
                       if free else
                       "\nالطقم يُرجع كاملاً ما دام في الخزنة بوزنه كله")
                    + " — ويظهر في كشف المورد «مرتجع مشتريات ضريبي».")
        self.info.setText(info)
        t = self.tbl
        t.blockSignals(True)
        t.setRowCount(len(self._rows))
        for r, x in enumerate(self._rows):
            ok = x["left"] > 0.0005
            chk = QtWidgets.QTableWidgetItem()
            chk.setFlags((QtCore.Qt.ItemIsUserCheckable
                          | QtCore.Qt.ItemIsEnabled) if ok
                         else QtCore.Qt.NoItemFlags)
            chk.setCheckState(QtCore.Qt.Unchecked)
            t.setItem(r, 0, chk)
            k = int(x["karat"] or kv.active())
            kind, price = self._price_txt(x, k)
            free = bool(x.get("free"))
            state = x["why"] or (("يُرجع منه حتى " + tk.wk(x["left"], k))
                                 if free and ok else
                                 "في الخزنة — يُرجع" if ok else "—")
            vals = [x["wo_no"], str(x["pieces"] or "—"),
                    tk.wk(x["registered"], k), str(k), kind, price, state]
            for c, v in enumerate(vals, 1):
                t.setItem(r, c, text_item(v) if c in (1, 5, 6, 7)
                          else num_item(v))
            s = tk.wspin()
            s.setMaximum(max(kv.g(x["left"], k), 0))
            # الطقم المفرد يُرجع كاملاً — والتجميعي والحر بوزنٍ يُكتب
            s.setEnabled(ok and (x["bulk"] or free))
            s.setToolTip("وزن المرتجع بعيار السطر")
            s.valueChanged.connect(lambda _v, i=r: self._spin_moved(i))
            t.setCellWidget(r, self.C_SPIN, s)
            for c in (self.C_NET, self.C_VAT, self.C_INCL):
                t.setItem(r, c, num_item(""))
            self._spins.append(s)
        t.blockSignals(False)
        tk.spin_nav(self, self._spins, back=self.reason)
        tk.fix_rows(t, 6)
        self._recalc()

    def _price_txt(self, x, k):
        """(نوع التسعير، السعر كما اشتُري) لسطر الفاتورة الأصلية."""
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

    def _spin_moved(self, r):
        it = self.tbl.item(r, 0)
        if it is not None and (it.flags() & QtCore.Qt.ItemIsEnabled):
            self.tbl.blockSignals(True)
            it.setCheckState(QtCore.Qt.Checked if self._spins[r].value() > 0
                             else QtCore.Qt.Unchecked)
            self.tbl.blockSignals(False)
        self._recalc()

    def _checked(self, item):
        if item.column() != 0 or item.row() >= len(self._spins):
            return
        x, s = self._rows[item.row()], self._spins[item.row()]
        s.blockSignals(True)
        k = int(x["karat"] or kv.active())
        s.setValue(kv.g(x["left"], k)
                   if item.checkState() == QtCore.Qt.Checked else 0)
        s.blockSignals(False)
        self._recalc()

    def _returns(self):
        out = []
        for r, (x, s) in enumerate(zip(self._rows, self._spins)):
            it = self.tbl.item(r, 0)
            if it is None or it.checkState() != QtCore.Qt.Checked:
                continue
            if x["bulk"] or x.get("free"):
                v = s.value()
                if v <= 0:
                    continue
                k = int(x["karat"] or kv.active())
                w18 = (x["left"] if abs(v - kv.g(x["left"], k)) <= 0.0051
                       else kv.store(v, k))
                out.append({"line_id": x["line_id"], "weight": w18})
            else:
                out.append({"line_id": x["line_id"], "weight": None})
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
        o = self._orig
        t = None
        if o:
            t = tx.norm({"pricing": o["pricing"],
                         "gold_price": o["gold_price"],
                         "price_karat": o["price_karat"]})
        by = {r["line_id"]: r["weight"] for r in self._returns()}
        tw = tgv = twg = 0.0
        n = npcs = 0
        for r, x in enumerate(self._rows):
            if x["line_id"] not in by or t is None:
                self._net_cells(r, None)
                continue
            w18 = by[x["line_id"]] or x["left"]
            frac = w18 / x["registered"] if x["registered"] else 1.0
            wg, gv, net, _why = tk.line_calc(
                w18, x["wage"], (x["piece_price"] or 0) * frac, t)
            tw += w18
            tgv += gv
            twg += wg
            n += 1
            npcs += int(x["pieces"] or 0) if frac >= 0.999 else 0
            self._net_cells(r, net)
        disc = 0.0
        if o and float(o.get("discount") or 0) > 0:
            from models import tax_free
            disc = tax_free.share(o["discount"], round(tgv + twg, 2),
                                  float(o.get("net") or 0))
        self.totals.show_totals(n, npcs, tw, tgv, twg,
                                bool(o and o["pricing"] in tx.RIYAL), disc)

    def post(self):
        try:
            did = self.doc.currentData()
            if did is None:
                raise ValueError("اختر فاتورة المشتريات الأصلية")
            reason = self.reason.currentText().strip()
            if not reason:
                raise ValueError("اكتب سبب المرتجع (إلزامي)")
            rets = self._returns()
            if not rets:
                raise ValueError("حدّد طقماً واحداً على الأقل للإرجاع")
            T = self.totals
            if not confirm_post(
                    self, f"مرتجع مشتريات على {self._orig['doc_no']} — "
                          f"{self._orig['supplier_name']}\n{len(rets)} صنف — "
                          f"الإجمالي {T.text(T.c_total)} ريال — السبب: "
                          f"{reason}\n"
                          + ("يخرج الوزن للمورد."
                             if self._orig.get("free_lines") else
                             "تخرج الأطقم من الخزنة للمورد."),
                    self.date):
                return
            with db() as conn:
                res = sp.create_return(conn, did, dstr(self.date), rets,
                                       reason, self.user["username"])
            self.reason.setCurrentIndex(-1)
            self.reason.clearEditText()
            self.reload()
            posted(self, f"تم ترحيل مرتجع المشتريات {res['doc_no']} إلى "
                         f"{res['supplier_name']} — الإجمالي "
                         f"{tk.m(res['total'])} ريال",
                   "set_purchase", res["id"])
        except Exception as e:
            err(self, e)


class PurchaseRegisterTab(QtWidgets.QWidget):
    """سجل المشتريات الضريبية (5.8.2): الذهب والمشتريات العامة ومرتجعاتهما
    — فترةٌ بزر (شهري · ربع سنوي · سنوي · من تاريخ إلى تاريخ) والبحث في كل
    الفترات، وأعمدته:
    رقم الفاتورة · التاريخ · النوع · المورد · الوزن · الأجور · الخصم ·
    الضريبة · الإجمالي — وبجانبه «عرض»."""
    COLS = ["رقم الفاتورة", "التاريخ", "النوع", "الحساب", "فاتورة المورد",
            "الوزن", "الأجور / المبلغ", "قيمة الذهب", "الخصم", "الضريبة",
            "شامل الضريبة", ""]
    C_GV, C_VIEW = 7, 11

    def __init__(self, user):
        super().__init__()
        from ui.widgets.common import live_search
        self.user = user
        self._rows = []
        self.period = tk.PeriodBar("tax_purchase_reg_period")
        self.period.changed.connect(self.reload)
        self.q = kit.LineEdit()
        self.q.setPlaceholderText("بحث في كل الفترات: رقم الفاتورة · فاتورة"
                                  " المورد · المورد · رقم الباركود/الصنف…")
        live_search(self.q, self.reload)
        # 5.8.3: «بحث» يعرض كل السندات في كل الفترات حسب الاختيارات
        self.b_search = tk.search_button()
        self.b_search.clicked.connect(self.search_all)
        self.q.returnPressed.connect(self.search_all)
        self.kind = kit.ComboBox()
        for k, lbl in sp.REG_KINDS:
            self.kind.addItem(lbl, k or None)
        self.kind.currentIndexChanged.connect(lambda *_: self.reload())
        self.empty = QtWidgets.QLabel("")
        self.empty.setObjectName("cardSub")
        self.c_n = Card("المستندات", "")
        self.c_base = Card("صافي المشتريات الخاضعة", "بعد المرتجعات والخصم")
        self.c_vat = Card("ضريبة المدخلات القابلة للخصم",
                          "تنتقل للإقرار الضريبي")
        self.c_total = Card("الإجمالي شامل الضريبة", "", summary=True)
        self.tbl = make_table()
        self.tbl.setColumnCount(len(self.COLS))
        self.tbl.setHorizontalHeaderLabels(self.COLS)
        fit_columns(self.tbl, [9, 8, 12, 13, 8, 7, 9, 8, 7, 8, 9, 6])
        self.tbl.doubleClicked.connect(guard_click(
            lambda ix: self._preview(ix.row())))
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 4)
        lay.setSpacing(6)
        lay.addLayout(tk.hbox(self.period, self.q, self.kind, self.b_search,
                              stretch=[0, 3, 1, 0], wrap=True))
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
            rows = sp.tax_register(conn, a, b, q, self.kind.currentData())
        self._rows = rows
        t = self.tbl
        t.setRowCount(0)
        t.setRowCount(len(rows) + (1 if rows else 0))
        red = QtGui.QBrush(QtGui.QColor("#a4262c"))
        tot = {"w": 0.0, "wg": 0.0, "gv": 0.0, "d": 0.0, "v": 0.0, "t": 0.0,
               "base": 0.0, "claim": 0.0}
        any_gv = False
        for r, s in enumerate(rows):
            ret = s["ret"]
            sg = -1 if ret else 1
            any_gv = any_gv or s["gold_value"] > 0
            for k, key in (("w", "weight"), ("wg", "wages"),
                           ("gv", "gold_value"), ("d", "discount"),
                           ("v", "vat"), ("t", "total"), ("base", "base"),
                           ("claim", "claim")):
                tot[k] += sg * float(s.get(key) or 0)
            vals = [s["no"], s["date"], s["kind_label"], s["party"],
                    s["sup_inv"] or "—",
                    tk.w(s["weight"]) if s["weight"] is not None else "—",
                    tk.m(s["wages"]),
                    tk.m(s["gold_value"]) if s["gold_value"] else "—",
                    tk.m(s["discount"]) if s["discount"] else "—",
                    tk.m(s["vat"]), tk.m(s["total"])]
            for c, v in enumerate(vals):
                it = num_item(v) if c >= 5 else text_item(v)
                if ret and (c >= 5 or c == 2):
                    it.setForeground(red)
                tip = s.get("description") or (
                    f"على الفاتورة {s['ref_no']}" if s.get("ref_no") else "")
                if tip and c in (0, 2):
                    it.setToolTip(tip)
                t.setItem(r, c, it)
        tk.view_buttons(t, self.C_VIEW, len(rows), self._preview)
        if rows:
            from ui.widgets.common import style_total_row
            n = len(rows)
            vals = ["الإجمالي", "", f"{n} مستند", "", "", tk.w(tot["w"]),
                    tk.m(tot["wg"]), tk.m(tot["gv"]) if any_gv else "—",
                    tk.m(tot["d"]), tk.m(tot["v"]), tk.m(tot["t"]), ""]
            for c, v in enumerate(vals):
                t.setItem(n, c, num_item(v) if c >= 5 else text_item(v))
            style_total_row(t, n)
        t.setColumnHidden(self.C_GV, not any_gv)
        tk.fix_rows(t, 4)
        self.c_n.set_value(str(len(rows)),
                           f"نتائج البحث «{q}» في كل الفترات" if q
                           else self.period.title())
        self.c_base.set_value(tk.m(tot["base"]))
        self.c_vat.set_value(tk.m(tot["claim"]))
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
            print_manager.preview_document(
                self, "set_purchase" if row["src"] == "set_purchases"
                else "purchase", row["id"])
        except Exception as e:
            err(self, e)


def _general_purchases(user):
    """شاشة المشتريات العامة (مصروفات وأصول) قسماً هنا — بلا عنوانها
    الكبير (العنوان للشاشة الأم)."""
    from ui.purchases_screen import PurchasesScreen
    w = PurchasesScreen(user)
    for lbl in w.findChildren(QtWidgets.QLabel):
        if lbl.objectName() == "title":
            lbl.setVisible(False)
            break
    return w


PLAN_KEY = "المشتريات الضريبية"         # مفتاح الشاشة في خطة الحساب


class TaxPurchasesScreen(QtWidgets.QWidget):
    """المشتريات الضريبية: فاتورة ذهب · مرتجع مشتريات · المشتريات العامة
    (مصروفات وأصول — 5.8.2: كانت شاشةً مستقلة) · السجل."""

    def __init__(self, user):
        super().__init__()
        from ui.widgets.lazy_tabs import LazyTabs
        self.user = user
        self.tabs = tab_widget()
        # 5.6.0: التبويب يُبنى عند أول فتحٍ له — فتُفتح الشاشة أسرع
        self._lazy = LazyTabs(self.tabs)
        self._lazy.add("🧾  فاتورة مشتريات ذهب",
                       lambda: PurchaseInvoiceTab(user), wrap=tk.scroll)
        # 5.12.88: المرتجع «ضريبي» من فاتورته، أو «عادي» يُكتب سطره بالوزن
        # أو المبلغ
        self._lazy.add("↩  مرتجع مشتريات", lambda: tk.ReturnKindTab(
            lambda: PurchaseReturnTab(user),
            lambda: PurchaseInvoiceTab(user, ret=True), RET_PREF,
            (user or {}).get("username", ""),
            tax_tip="من فاتورة مشترياتٍ ضريبية — تُردّ ضريبة مدخلاتها",
            plain_tip="بلا ضريبة وبلا فاتورةٍ أصلية: الوزن أو المبلغ أو"
                      " كلاهما — يُحذف ويُعدَّل من «الفواتير العادية»"),
            wrap=tk.scroll)
        # 5.8.2: المشتريات العامة قسمٌ من هذه الشاشة (لم تعد شاشةً مستقلة)
        self._gen = self.tabs.count()
        # 5.8.4: «المشتريات النقدية» (كانت «العامة»)
        self._lazy.add("💵  المشتريات النقدية (مصروفات وأصول)",
                       lambda: _general_purchases(user), wrap=tk.scroll)
        self._reg = self.tabs.count()
        self._lazy.add("☰  السجل", lambda: PurchaseRegisterTab(user))
        # 5.12.83: الفواتير العادية (بلا ضريبة) — تُعدَّل وتُحذف
        from ui.tax_plain_docs import PlainDocsTab
        self._plain_i = self.tabs.count()
        self._lazy.add("📄  الفواتير العادية", lambda: PlainDocsTab(
            user, "purchase", on_edit=self.edit_plain))
        from ui.widgets import plan_tabs
        plan_tabs.inner(self.tabs, PLAN_KEY)
        self.tabs.currentChanged.connect(lambda _i: self.refresh())
        lay = QtWidgets.QVBoxLayout(self)
        lay.setSpacing(4)
        lay.addWidget(title_label("المشتريات الضريبية"))
        lay.addWidget(self.tabs, 1)
        self.refresh()

    @property
    def inv_tab(self):
        return self._lazy.get(0)

    @property
    def ret_tab(self):
        return self._lazy.get(1)

    @property
    def gen_tab(self):
        return self._lazy.get(self._gen) if self._gen is not None else None

    @property
    def reg_tab(self):
        return self._lazy.get(self._reg)

    @property
    def plain_tab(self):
        return self._lazy.get(self._plain_i)

    def edit_plain(self, doc_id):
        """(5.12.83) فاتورة المشتريات العادية تعود إلى تبويب الفاتورة —
        والمرتجع العادي إلى تبويب المرتجع (5.12.88)."""
        with db(readonly=True) as conn:
            d = sp.get(conn, doc_id) or {}
        from services import plan
        ret = d.get("kind") == "purchase_return" and d.get("plain")
        plan.need_section(PLAN_KEY, "مرتجع مشتريات" if ret
                          else "فاتورة مشتريات ذهب")
        if ret:
            self.tabs.setCurrentIndex(1)
            self.ret_tab.load_plain(doc_id)
            return
        self.tabs.setCurrentIndex(0)
        w = self.inv_tab
        w.reload()
        w.load_plain(doc_id)

    def load_plain(self, doc_id):
        """من «فتح المستند للتعديل» في الكشوف والقيود."""
        try:
            self.edit_plain(doc_id)
        except Exception as e:                       # noqa: BLE001
            err(self, e)

    def load_document(self, source_id):
        """فتح فاتورة مشتريات نقدية للتعديل (من الكشوف وسجل التعديل)."""
        if self._gen is None:
            return
        from services import plan
        plan.need_section(PLAN_KEY, "المشتريات النقدية")
        self.tabs.setCurrentIndex(self._gen)
        w = self.gen_tab
        if w is not None and hasattr(w, "load_document"):
            w.load_document(source_id)

    def refresh(self):
        w = self._lazy.current()
        try:
            if w is None:
                return
            if hasattr(w, "reload"):
                w.reload()
            elif hasattr(w, "refresh"):
                w.refresh()
        except Exception as e:                       # noqa: BLE001
            err(self, e)
