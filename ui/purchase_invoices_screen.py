# -*- coding: utf-8 -*-
"""المشتريات / مرتجع المشتريات (5.12.74) — شاشة المبيعات والمرتجعات نفسها.

كل خانةٍ وكل خاصيةٍ هي هي — لأنها **الصنف نفسه** (`SalesScreen`) لا
نسخةٌ منه: سطر إدخال الطقم بترتيبه وEnter والأسهم، وأعمدة الجدول،
والعيار لكل سطر، والرقم التجميعي، وأسطر «أجر فقط» وأسطر الوزن، والخصم
النقدي والوزني، والمعلّقات، والمسوّدة، والصور، والتعديل في المكان،
وحساب المخزن. فما يُضاف لشاشة المبيعات يظهر هنا تلقائياً.

**الفرق في القيد وحده** (`models.invoices`):
  · فاتورة المشتريات: تدخل الأطقم الخزنة، و**المورد دائن** بالوزن والأجور
    (والضريبة) — على حساب «مشتريات الأطقم» 5560.
  · مرتجع المشتريات: تخرج الأطقم، و**المورد مدين** — «مردودات مشتريات
    الأطقم» 5565.
  · الضريبة 15%: **ضريبة مدخلات** (1900) تُخصم في الإقرار — ومرتجعها
    يعكسها. ولا رمز QR ولا مستند إلكتروني: فاتورة المورد يصدرها المورد.

وفي الجدول: `kind` اتجاه البضاعة — المشتريات "sale_return" (تدخل كالمرتجع)
ومرتجعها "sale" (يخرج كالبيع) — و`trade='purchase'` يفرّقها عن البيع.
"""
from ui.sales_screen import SalesScreen
from ui.widgets import op_tone
from models import invoices
from ui.widgets.common import dstr

DRAFT_KEY = "purchase_invoices"


class PurchaseInvoicesScreen(SalesScreen):
    TRADE = "purchase"
    DRAFT = DRAFT_KEY
    PREF = "purchase_inv"
    # اتجاه البضاعة: المشتريات تُدخل (sale_return) ومرتجعها يُخرج (sale)
    KINDS = (("فاتورة مشتريات", "sale_return"),
             ("مرتجع مشتريات", "sale"))
    PLAN_KEY = "المشتريات/مرتجع المشتريات"
    PLAN_KINDS = {"sale_return": "فاتورة مشتريات", "sale": "مرتجع مشتريات"}
    HELD_KINDS = {"sale_return": "مشتريات", "sale": "مرتجع مشتريات"}
    PARTY = "المورد"
    SECTION_TITLE = "المشتريات ومرتجع المشتريات"

    def __init__(self, user):
        super().__init__(user)
        # ما لا يخصّ المشتريات: رمز صفحة الفاتورة للعميل، والإشعار المدين
        # الضريبي (مستندٌ نصدره نحن للمشتري)
        self.qr_check.setChecked(False)
        self.qr_check.setVisible(False)
        self.btn_tax_note.setVisible(False)
        self.vat_check.setToolTip(
            "فاتورة المورد ضريبية (15%): تُقيَّد ضريبتها **مدخلاتٍ** تُخصم في "
            "الإقرار الضريبي — ومرتجعها يعكسها.\nاكتب رقم فاتورة المورد في "
            "البيان: الهيئة تشترط الاحتفاظ بها لخصم الضريبة.")
        self.description.setPlaceholderText(
            "البيان — رقم فاتورة المورد (يلزم لخصم ضريبة المدخلات) أو ملاحظة")
        self.internal_note.setVisible(False)

    def toolbar_widgets(self):
        """5.12.96: اختصاراتها في الشريط العلوي — «سند صرف» لسداد المورد
        (لا «سند قبض» كشاشة المبيعات)."""
        if getattr(self, "_sc_btns", None) is None:
            from ui.widgets import shortcuts as _sc
            self._sc_btns = _sc.buttons(self, _sc.PURCHASES)
        return list(self._sc_btns)

    # ══ ما يفرق عن البيع ══
    def _is_purchase_return(self):
        return self.kind.currentData() == "sale"

    def page_tone(self):
        """«فاتورة مشتريات» أخضر · «مرتجع مشتريات» أحمر — كالبيع والمرتجع."""
        if self._is_purchase_return():
            return op_tone.OUT, "مرتجع مشتريات"
        return op_tone.IN, "فاتورة مشتريات"

    def _held_note(self, wo):
        """«كم جلس الطقم عند من بِيع له» سؤالُ المرتجع من العميل — لا شأن
        للشراء من المورد به (5.12.133)."""
        self._clear_held()
        return None

    def _parties(self, rows):
        # الجهة الداخلية (خزينة التصنيع) تحويلٌ لا شراء — مكانها المبيعات
        return [r for r in rows if not r["is_internal"]]

    def _doc_label(self):
        return invoices.kind_label(self.kind.currentData(), self.TRADE)

    def _create_doc(self, conn, cid, cart, apply_vat, desc, src_id, karat):
        fn = (invoices.create_purchase_return if self._is_purchase_return()
              else invoices.create_purchase)
        return fn(conn, cid, cart, dstr(self.date), self.user["username"],
                  apply_vat, desc, source_account_id=src_id,
                  scrap_karat=karat, discount=self._disc_payload())

    def customer_changed(self):
        super().customer_changed()
        self.internal_note.setVisible(False)

    def _load_open_orders(self, cid):
        """طلبات الموديلات يطلبها عميلٌ منا — لا شأن لها بالشراء."""
        super()._load_open_orders(None)

    def open_tax_note(self):          # لا إشعار مدين ضريبي من المشتري
        return None
