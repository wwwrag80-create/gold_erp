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
from database.database import db
from models import invoices, wo_moves
from services import karat_view as kv
from services import numfmt as _nf
from ui.widgets import op_tone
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
    STRIP_ART = "buy"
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

    def _note_kind(self):
        return self._is_purchase_return()

    def _held_note(self, wo):
        """مرتجع المشتريات (5.12.145): الإشعار نفسه — ممن اشترينا الطقم،
        ومتى، وكم له عندنا. وإن اشتُري من غير المورد المختار يُنبَّه.
        وما لم يُشترَ (توريدٌ من عندنا) يُقال ذلك بتاريخ دخوله.
        وفاتورة الشراء نفسها بلا إشعار (5.12.133)."""
        self._clear_held()
        if not self._is_purchase_return() or not self.isVisible():
            return None
        day = dstr(self.date)
        try:
            with db(readonly=True) as conn:
                h = wo_moves.last_buy(conn, wo, day)
                e = None if h else conn.execute(
                    "SELECT entry_date FROM journal_entries WHERE id=?",
                    (wo["entry_id"],)).fetchone()
        except Exception:                        # noqa: BLE001
            return None
        no = wo["work_order_no"]
        if not h:
            if not e:
                return None
            # LRM حول التاريخ: بدونه يُقلب في السطر العربي
            return self._show_held(
                f"الطقم {no}: لم يُشترَ من جهة — دخل الخزنة بالتوريد"
                f" بتاريخ \u200e{str(e[0])[:10]}\u200e", True)
        n = h["days"]
        since = ("اليوم نفسه" if n <= 0 else f"وله عندنا {wo_moves.days_ar(n)}")
        txt = (f"الطقم {no}: اشتريناه من «{h['party']}» {since} — بفاتورة"
               f" المشتريات {h['invoice_no']} بتاريخ"
               f" \u200e{h['date']}\u200e")
        if h["wage"]:
            txt += f" بأجر {_nf.f2(kv.rate(h['wage']))}"
        cust = self.customer.currentData()
        other = bool(cust and h["party_id"]
                     and int(cust) != int(h["party_id"]))
        if other:
            txt += f"\n⚠ اشتُري من «{h['party']}» لا من المورد المختار"
        return self._show_held(txt, other)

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
