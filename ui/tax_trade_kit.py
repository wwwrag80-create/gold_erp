# -*- coding: utf-8 -*-
"""أدوات الشاشتين الضريبيتين بالأطقم (5.5): المبيعات والمشتريات.

الشاشتان تتشاركان طريقة التسعير وحساب السطر والبطاقات — فيُكتب ذلك هنا
مرةً واحدة، ويبقى الحساب نفسه الذي يرحّله الدفتر (`models.tax_invoices`):

* **الأجر فقط**: الذهب بالوزن، والضريبة على الأجور.
* **جرام + أجر**: الوزن × (سعر الجرام + الأجر) — كلّه بالريال، والضريبة
  على الإجمالي.
* **بالقطعة**: سعر الطقم بالريال — والضريبة على الإجمالي، وسعر الجرام
  يفصل قيمة الذهب عن المصنعية في الدفتر.

الأوزان والأجور تُعرض بعيار العرض (`karat_view`) وتُخزَّن بمكافئ 18.
"""
from PyQt5 import QtCore, QtGui, QtWidgets

from ui import kit

import config
from models import tax_invoices as tx
from services import karat_view as kv
from services import numfmt as _nf
from ui.widgets.common import StatChip as Card
from ui.widgets.common import mspin, row_height
from ui.widgets.table_fit import fit_columns
from ui.widgets.wrap_row import WrapRow

KARATS = (18, 21, 22, 24)


def m(v):
    return _nf.f2(float(v or 0))


# 5.12.24: كل جدول أصنافٍ ضريبي — الضريبة بعد الأجور ثم «شامل الضريبة»
VAT_HEAD = f"الضريبة {config.VAT_RATE * 100:g}%"
INCL_HEAD = "شامل الضريبة"


def vat_cells(net):
    """(ضريبة السطر، السطر شاملاً الضريبة) نصّاً — بتقريب الهيئة نفسه.
    ضريبة المستند تُحسب على صافيه كلّه مرةً واحدة (البطاقات أسفل)، وهذا
    عرضٌ لكل سطر كما في الفاتورة المطبوعة."""
    from models import tax_invoices as _tx
    v = _tx.doc_vat(float(net or 0))
    return m(v), m(round(float(net or 0) + v, 2))


def w(v18):
    return _nf.f2(kv.g(v18))


def scroll(widget):
    sa = QtWidgets.QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QtWidgets.QFrame.NoFrame)
    sa.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarAlwaysOff)
    sa.setWidget(widget)
    return sa


def sub(text):
    lbl = QtWidgets.QLabel(text)
    lbl.setObjectName("cardSub")
    lbl.setAlignment(QtCore.Qt.AlignCenter)
    return lbl


def cards(*items):
    row = QtWidgets.QHBoxLayout()
    for c in items:
        row.addWidget(c, 1)
    return row


def fix_rows(t, extra=0):
    t.verticalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Fixed)
    t.verticalHeader().setDefaultSectionSize(row_height(t) + extra)
    fit_columns(t)


def karat_combo():
    """خانة عيار السطر — الوزن والأجر/جم يُكتبان ويُعرضان به."""
    cb = kit.ComboBox()
    for k in KARATS:
        cb.addItem(f"عيار {k}", k)
    set_karat(cb, kv.active())
    return cb


def set_karat(cb, k):
    i = cb.findData(int(k or kv.active()))
    cb.blockSignals(True)
    cb.setCurrentIndex(i if i >= 0 else 0)
    cb.blockSignals(False)


def wk(v18, karat):
    """الوزن بعيار السطر (المخزَّن بمكافئ 18)."""
    return _nf.f2(kv.g(v18, int(karat or kv.active())))


def wspin():
    """خانة وزنٍ بمنزلتين (بعيار العرض)."""
    sp = mspin(maximum=1_000_000.0)
    sp.setDecimals(2)
    return sp


class PricingBox(QtWidgets.QWidget):
    """طريقة التسعير وسعر الجرام وعياره — تُختار في كل فاتورة.

    `changed` تُطلق عند أي تغيير فيُعاد حساب الأسطر."""
    changed = QtCore.pyqtSignal()

    def __init__(self, parent=None, with_price=True, gram_incl=False,
                 sales=False, buy=False):
        super().__init__(parent)
        # 5.12.111 (`sales`): شاشة المبيعات الضريبية بطريقتين فقط — «حرة»
        # (الأجر فقط كما هو) و«تلقائية» (`tx.AUTO`). 5.12.118: والمشتريات
        # الضريبية كذلك (`buy` لنصّ التوضيح وحده)
        self.sales = bool(sales)
        self._temp = None            # طريقةٌ سابقة لفاتورةٍ قديمة تُعدَّل
        # 5.12.110: «سعر الجرام + الأجر شامل الضريبة» — للمبيعات الضريبية
        self._incl_items = [] if self.sales else list(tx.INCL_PRICING)
        if gram_incl and not self.sales:
            self._incl_items.insert(1, tx.GRAM_INCL)
        # 5.5.2: سعر الجرام صار في سطر الإدخال (لكل طقمٍ بعياره) — فالرأس
        # يحمل طريقة التسعير وحدها (`with_price=False`)
        self.with_price = bool(with_price)
        self.mode = kit.ComboBox()
        for key, label in (tx.SALES_PRICING if self.sales
                           else tx.TAX_PRICING):
            self.mode.addItem(label, key)
        # 5.8.5: السعر شامل الضريبة — يُكتب ما اتُّفق عليه مع الضريبة ويُفصل
        for key, label, _b in self._incl_items:
            self.mode.addItem(label, key)
        if self.sales:
            self.mode.setToolTip(
                "حرة: الأجر فقط — الذهب يُقيَّد "
                + ("للمورد" if buy else "على المشتري") + " وزناً والضريبة"
                " على الأجور\nتلقائية: تكتب إجمالي الفاتورة شاملاً الضريبة "
                "وسعر الجرام بالعيار المختار،\nوالنظام يحسب الضريبة وقيمة "
                "الذهب (الوزن × سعر الجرام) والأجور = الفرق.\nوفي السطر "
                "تكتب الأجر/جم فيظهر الوزن — أو الوزن فيظهر الأجر")
        self.mode.setToolTip(self.mode.toolTip() or (
            "الأجر فقط: الذهب يُقيَّد وزناً والضريبة على الأجور\n"
            "جرام + أجر: الوزن × (سعر الجرام + الأجر) بالريال — الضريبة على"
            " الإجمالي\nبالقطعة: سعر الطقم بالريال — الضريبة على الإجمالي\n"
            "شامل الضريبة: تكتب الأجر (أو سعر الطقم) كما اتفقت عليه مع "
            "الضريبة،\nوالنظام يفصله تلقائياً: الصافي = المبلغ ÷ 1.15 والباقي"
            " ضريبة"
            + ("\nسعر الجرام + الأجر شامل الضريبة: تكتب إجمالي السطر شاملاً"
               " الضريبة وسعر الجرام،\nوالنظام يُظهر قيمة الذهب (الوزن × سعر"
               " الجرام) والأجور والأجر للجرام" if gram_incl else "")))
        self.price = mspin()
        self.price.setToolTip("سعر جرام الذهب بالعيار المختار بجانبه — به "
                              "تُحسب قيمة الذهب بالريال")
        self.karat = kit.ComboBox()
        for k in KARATS:
            self.karat.addItem(f"عيار {k}", k)
        i = self.karat.findData(int(kv.active()))
        self.karat.setCurrentIndex(i if i >= 0 else 0)
        self.l_price = QtWidgets.QLabel("سعر الجرام:")
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.mode, 3)
        lay.addWidget(self.l_price)
        lay.addWidget(self.price, 2)
        lay.addWidget(self.karat, 1)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self.price.valueChanged.connect(lambda *_: self.changed.emit())
        self.karat.currentIndexChanged.connect(lambda *_: self.changed.emit())
        self._mode_changed()

    def _mode_changed(self, *_):
        riyal = self.pricing() in tx.RIYAL and self.with_price
        for wd in (self.l_price, self.price, self.karat):
            wd.setVisible(riyal)
        self.changed.emit()

    def choice(self):
        """الاختيار كما في القائمة (ومنه «شامل الضريبة»)."""
        return self.mode.currentData() or "wage"

    def inclusive(self):
        """هل تُكتب المبالغ شاملةً الضريبة؟ (5.8.5)"""
        return self.choice() in tx.INCL_BASE

    def pricing(self):
        """طريقة القيد: «شامل الضريبة» يُرحَّل بطريقته الأصل بالصافي —
        و«تلقائية» (5.12.111) بطريقة «سعر الجرام + الأجر»."""
        c = self.choice()
        if c == tx.AUTO[0]:
            return tx.AUTO[2]
        return tx.INCL_BASE.get(c, c)

    def auto(self):
        """«تلقائية» (5.12.111): إجمالي الفاتورة شاملاً الضريبة وسعر الجرام
        يُكتبان، والضريبة وقيمة الذهب والأجور تُحسب منهما."""
        return self.choice() == tx.AUTO[0]

    def is_piece(self):
        return self.pricing() == "piece"

    def gram_incl(self):
        """«سعر الجرام + الأجر شامل الضريبة» (5.12.110): الإجمالي الشامل
        يُكتب، والأجور تُشتقّ منه بعد قيمة الذهب."""
        return self.choice() == tx.GRAM_INCL[0]

    def is_riyal(self):
        return self.pricing() in tx.RIYAL

    def values(self):
        """{pricing, gold_price, price_karat} كما يُرسل للدفتر."""
        return {"pricing": self.pricing(),
                "gold_price": self.price.value() if self.is_riyal() else 0.0,
                "price_karat": (int(self.karat.currentData() or 18)
                                if self.is_riyal() else 0)}

    def checked(self):
        """التسعير مُتحقَّقاً — أو ValueError برسالةٍ واضحة."""
        return tx.norm(self.values())

    def preview(self):
        """للعرض: التسعير ولو بلا سعر جرامٍ بعد (قيمة الذهب صفر)."""
        try:
            return tx.norm(self.values()), ""
        except ValueError as e:
            v = self.values()
            return ({"pricing": v["pricing"], "gold_price": 0.0,
                     "price_karat": v["price_karat"] or 18,
                     "ref_invoice_id": None, "reason": ""}, str(e))

    def set_plain(self, plain):
        """(5.12.83) الفاتورة العادية بلا ضريبة — فلا «شامل الضريبة» في
        القائمة؛ والضريبية تعيدها. يُبقي الطريقة الأصل المختارة."""
        plain = bool(plain)
        if not self._incl_items:
            return                   # 5.12.111: المبيعات — لا «شامل الضريبة»
        keys = {k for k, _l, _b in self._incl_items}
        have = any(self.mode.itemData(i) in keys
                   for i in range(self.mode.count()))
        if plain == (not have):
            return
        cur = self.pricing()
        self.mode.blockSignals(True)
        if plain:
            for i in reversed(range(self.mode.count())):
                if self.mode.itemData(i) in keys:
                    self.mode.removeItem(i)
        else:
            for key, label, _b in self._incl_items:
                self.mode.addItem(label, key)
        i = self.mode.findData(cur)
        self.mode.setCurrentIndex(i if i >= 0 else 0)
        self.mode.blockSignals(False)
        self._mode_changed()

    def set_values(self, pricing, gold_price=0.0, karat=0, inclusive=False):
        if inclusive:
            pricing = next((k for k, _l, b in self._incl_items
                            if b == (pricing or "wage")), pricing)
        i = self.mode.findData(pricing or "wage")
        if i < 0 and self.sales and pricing in tx.PRICING_LABEL:
            # 5.12.111: فاتورةٌ قديمة بطريقةٍ حُذفت من القائمة — تُفتح
            # وتُعدَّل بطريقتها كما صدرت، ثم تعود القائمة بطريقتيها
            self.drop_temp()
            self.mode.blockSignals(True)
            self.mode.addItem(tx.PRICING_LABEL[pricing], pricing)
            self.mode.blockSignals(False)
            self._temp = pricing
            i = self.mode.findData(pricing)
        self.mode.setCurrentIndex(i if i >= 0 else 0)
        self.price.setValue(float(gold_price or 0))
        j = self.karat.findData(int(karat or kv.active()))
        if j >= 0:
            self.karat.setCurrentIndex(j)

    def drop_temp(self):
        """يُزيل طريقة الفاتورة القديمة بعد تعديلها — فتبقى «حرة» و«تلقائية»
        وحدهما. يعيد True إن أُزيلت."""
        key, self._temp = self._temp, None
        i = self.mode.findData(key) if key else -1
        if i < 0:
            return False
        cur = self.mode.currentIndex() == i
        self.mode.blockSignals(True)
        self.mode.removeItem(i)
        if cur:
            self.mode.setCurrentIndex(0)
        self.mode.blockSignals(False)
        self._mode_changed()
        return True

    def label(self):
        p = self.values()
        if self.auto():
            return tx.AUTO[1]
        if self.inclusive():
            return tx.INCL_LABEL[self.choice()]
        if p["pricing"] in tx.RIYAL and self.with_price:
            return (f"{tx.PRICING_LABEL[p['pricing']]} — سعر الجرام "
                    f"{m(p['gold_price'])} عيار {p['price_karat']}")
        return tx.PRICING_LABEL[p["pricing"]]


def apply_incl(items, base, wkey):
    """5.8.5: أسطرٌ بمبالغها شاملةً الضريبة (`incl`) ← صافي كل سطر: أجر
    الجرام (`wage18`) أو سعر الطقم (`piece_price`) — ومجموعها يبلغ المطلوب
    بالهللة (`tx.incl_nets`)."""
    nets = tx.incl_nets([it.get("incl") or 0 for it in items])
    for it, n in zip(items, nets):
        it.pop("incl_short", None)
        if base == "piece":
            it["piece_price"] = n
        elif base == "gram":
            # 5.12.110: الأجور = صافي السطر − قيمة ذهبه (الوزن × سعر الجرام)
            w = float(it.get(wkey) or 0)
            gv = tx.gold_value(w, line_pricing(
                "gram", it.get("gold_price") or 0, it.get("karat") or 0))
            if n < gv - 0.005:
                it["incl_short"] = gv
            it["wage18"] = (round(max(0.0, n - gv) / w, 6) if w > 0
                            else 0.0)
        else:
            it["wage18"] = tx.incl_wage18(n, it.get(wkey) or 0)
    return nets


def incl_hint(items, piece, gram=False):
    """سطر التوضيح في وضع «شامل الضريبة»."""
    tot = round(sum(float(it.get("incl") or 0) for it in items), 2)
    if gram:
        return (f"المبالغ مكتوبةٌ شاملةً الضريبة ({m(tot)} ريال) — والنظام "
                f"فصلها: قبل الضريبة = المبلغ ÷ {1 + config.VAT_RATE:g}، وقيمة"
                " الذهب = الوزن × سعر الجرام، والباقي أجور (والأجر للجرام منها)")
    what = "سعر الطقم" if piece else "الأجور"
    return (f"{what} مكتوبةٌ شاملةً الضريبة ({m(tot)} ريال) — والنظام فصلها: "
            f"الصافي = المبلغ ÷ {1 + config.VAT_RATE:g} والباقي ضريبة"
            + ("" if piece else "، والذهب يُقيَّد على الطرف وزناً"))


class _SelectOnFocus(QtCore.QObject):
    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.FocusIn:
            QtCore.QTimer.singleShot(0, obj.selectAll)
        return False


def select_on_focus(line_edit):
    """(5.12.25) دخول الخانة يحدّد نصّها كلّه — فما يُكتب يحلّ محلّه ولا
    يُلصق بعده (كانت «0.00» تصير «0.001150»)."""
    f = _SelectOnFocus(line_edit)
    line_edit.installEventFilter(f)
    line_edit._sel_focus = f
    return line_edit


def incl_back(incl, w18, t, piece=False):
    """(5.12.25) «شامل الضريبة» مكتوباً في سطر الإدخال ← ما قبله:

        قبل الضريبة = المبلغ ÷ 1.15 (بالهللة الأقرب — `tx.incl_doc_net`)
        الأجور = قبل الضريبة − قيمة الذهب (بسعر الجرام) — أو كلّه في «الأجر فقط»
        الأجر للجرام = الأجور ÷ الوزن

    يعيد (أجر الجرام بمكافئ 18، سعر الطقم، قبل الضريبة، الضريبة، خطأ)."""
    x = round(max(0.0, float(incl or 0)), 2)
    net = tx.incl_doc_net(x)
    vat = tx.doc_vat(net)
    if piece:
        return 0.0, net, net, vat, ""
    w = float(w18 or 0)
    if w <= 0:
        return 0.0, 0.0, net, vat, "اكتب الوزن أولاً"
    if t.get("pricing") in tx.RIYAL and float(t.get("gold_price") or 0) <= 0:
        return 0.0, 0.0, net, vat, "اكتب سعر الجرام أولاً"
    gv = tx.gold_value(w, t)
    wages = round(net - gv, 2)
    if wages < 0:
        return 0.0, 0.0, net, vat, (f"المبلغ أقل من قيمة الذهب ({m(gv)}) — "
                                    "راجع المبلغ أو سعر الجرام")
    return round(wages / w, 6), 0.0, net, vat, ""


def num_text(txt):
    """رقمٌ من نصٍّ يكتبه المستخدم (بالأرقام العربية أو الإنجليزية)."""
    t = str(txt or "").strip().translate(str.maketrans(
        "٠١٢٣٤٥٦٧٨٩٫", "0123456789.")).replace(",", "").replace("،", "")
    try:
        return max(0.0, float(t))
    except ValueError:
        return 0.0


def line_pricing(pricing, gold_price=0.0, karat=0):
    """تسعير سطرٍ للعرض: طريقة الفاتورة وسعر جرام السطر بعياره."""
    riyal = pricing in tx.RIYAL
    return {"pricing": pricing,
            "gold_price": float(gold_price or 0) if riyal else 0.0,
            "price_karat": int(karat or kv.active()) if riyal else 0,
            "ref_invoice_id": None, "reason": ""}


def line_calc(weight18, wage18, piece_price, t):
    """(الأجور، قيمة الذهب، الصافي، خطأ) لسطرٍ بتسعير الفاتورة."""
    li = {"weight": float(weight18 or 0), "wage": float(wage18 or 0),
          "piece_price": float(piece_price or 0)}
    try:
        wages, gv = tx.line_amounts(li, t)
        return wages, gv, round(wages + gv, 2), ""
    except ValueError as e:
        try:
            gv = tx.gold_value(li["weight"], t)
        except Exception:                            # noqa: BLE001
            gv = 0.0
        return 0.0, gv, 0.0, str(e)


# ══ 5.12.88: سطر الفاتورة العادية — وزنٌ فقط، أو مبلغٌ فقط، أو الاثنان ══
def item_calc(it, wkey, t, plain=False):
    """`line_calc` لسطرٍ في جدول الأصناف — ومنه سطر «مبلغ فقط» العادي."""
    a = round(float(it.get("amount") or 0), 2)
    if a > 0:
        if plain:
            return a, 0.0, a, ""
        return 0.0, 0.0, 0.0, ("سطر «مبلغ فقط» للفاتورة العادية وحدها —"
                               " احذفه أو اختر «عادية»")
    if it.get("incl_short") and it.get("incl") is not None:
        # 5.12.110: الإجمالي الشامل لا يبلغ قيمة الذهب بسعر الجرام
        return 0.0, float(it["incl_short"]), 0.0, (
            f"المبلغ شاملاً الضريبة ({m(it['incl'])}) لا يغطي قيمة الذهب "
            f"({m(it['incl_short'])}) وضريبتها — راجع المبلغ أو سعر الجرام")
    return line_calc(it[wkey], it["wage18"], it["piece_price"], t)


def auto_named(name):
    """هل الاسم سمّاه النظام لسطرٍ بلا رقم؟ — فلا يعود إلى خانة الرقم."""
    from models import tax_free as _tf
    return name in (_tf.ONLY_GOLD, _tf.ONLY_WAGES, _tf.ONLY_AMOUNT)


class PlainLine:
    """مزيجٌ لتبويبي فاتورة المبيعات والمشتريات (5.12.88): في «العادية»
    يُضاف السطر بما فيه — الوزن وحده، أو المبلغ وحده، أو الاثنان معاً،
    والرقم اختياري. والضريبية على شروطها كما هي."""

    _amount_typed = False            # كُتب المبلغ قبل الوزن في سطرٍ عادي
    PURCHASE = False
    # يعرّفها التبويب نفسه (المبيعات · المشتريات)
    _k = _plain = _net_edited = add_item = None

    def _typed_amount(self):
        """مبلغ سطر الإدخال إن كان «مبلغاً فقط» (عاديٌّ بلا وزن) — وإلا 0."""
        if not self._plain() or self.e_reg.value() > 0:
            return 0.0
        x = num_text(self.e_net.text())
        if x <= 0 and self.pricing.is_piece():
            x = self.e_rate.value()
        return round(x, 2)

    def _amount_first(self, x):
        """كُتب المبلغ ولا وزن في السطر (عاديّ) — يبقى كما كُتب."""
        if not self._plain() or self.e_reg.value() > 0:
            return False
        self._amount_typed = x > 0
        if self.pricing.is_piece():
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(x)
            self.e_rate.blockSignals(False)
        self.e_net.setToolTip("مبلغٌ فقط بلا ذهب — «إضافة سطر» تضيفه وحده،"
                              " وإن كتبت الوزن حُسب منه الأجر للجرام")
        return True

    def _keep_amount(self):
        """يُستدعى أول `_line_changed`: المبلغ المكتوب قبل الوزن لا يُمحى —
        وإن جاء الوزن بعده حُسب الأجر منه. True = لا يُكمَل."""
        if not self._plain():
            self._amount_typed = False
            return False
        if self._amount_typed:
            if self.e_reg.value() > 0 and not self.e_net.hasFocus():
                self._net_edited(self.e_net.text())
            return True
        if self.e_reg.value() <= 0:
            if not self.e_net.hasFocus():
                self.e_net.clear()
                self.e_vat.clear()
            return True
        return False

    def _plain_missing(self):
        """رسالة سطرٍ عاديٍّ لا وزن فيه ولا مبلغ — والمؤشر إلى خانته."""
        self.e_net.setFocus()
        if self.e_rate.value() > 0 and not self.pricing.is_piece():
            return ("السطر بلا وزن — اكتب المبلغ في خانة «المبلغ» لا في"
                    " «الأجر/جم»")
        return "اكتب الوزن أو المبلغ"

    def _gp_missing(self):
        t = f"اكتب سعر الجرام (عيار {self._k()})"
        if self._plain():
            t += (" — ولإضافة الذهب بوزنه وحده بلا سعر اختر طريقة التسعير"
                  f" «{tx.FREE_LABEL}»")
        return t

    def _enter_last(self):
        """Enter في آخر السطر: يُضاف، وإن كان عادياً بلا وزنٍ ولا مبلغ
        انتقل المؤشر إلى خانة «المبلغ»."""
        if self._plain() and self.e_reg.value() <= 0 and \
                self._typed_amount() <= 0:
            return self.e_net
        return self.e_wo if self.add_item() else False

    def _wo_ready(self):
        return self._plain() or bool(self.e_wo.text().strip())

    def _put_amount(self, it):
        """يعيد سطر «مبلغ فقط» إلى الإدخال لتصحيحه."""
        a = float(it["amount"])
        self._amount_typed = True
        self.e_net.setText(m(a))
        if self.pricing.is_piece():
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(a)
            self.e_rate.blockSignals(False)

    def _item_no(self, it):
        return "" if auto_named(it["wo_no"]) else it["wo_no"]

    def _line_kinds(self):
        """«· منها سطران ذهبٌ فقط …» — لرسالة التأكيد في العادية."""
        if not self._plain():
            return ""
        amt = sum(1 for it in self.items if it.get("amount"))
        return f" (منها {amt} مبلغٌ فقط بلا ذهب)" if amt else ""

    def _vault_note(self, items):
        """المرتجع العادي بالإدخال اليدوي لا يحرّك بطاقات الأطقم — يُقال ذلك
        إن طابق رقمٌ مكتوب طقماً مسجّلاً."""
        from database.database import db
        from models import inventory
        nos = [it["wo_no"] for it in items if not auto_named(it["wo_no"])]
        try:
            with db(readonly=True) as conn:
                hit = [n for n in nos
                       if inventory.get_wo_by_no(conn, n) is not None]
        except Exception:                            # noqa: BLE001
            return ""
        if not hit:
            return ""
        return ("\n⚠ " + "، ".join(hit[:5]) + (" …" if len(hit) > 5 else "")
                + " مسجّلٌ في الأطقم — هذا المرتجع يحرّك الوزن والمبلغ وحدهما،"
                " ولا يغيّر حالة الطقم في الخزنة.")


class TotalsRow(QtWidgets.QWidget):
    """بطاقات المستند: العدد · الوزن · قيمة الذهب · المصنعية · الصافي ·
    الضريبة · الإجمالي — والضريبة على صافي المستند كلّه مرةً واحدة.

    5.12.118: إن ضاق العرض عن العناوين الكاملة (شاشةٌ صغيرة وأرقامٌ كبيرة)
    قصُرت العناوين — فلا تنسحب الشاشة يميناً ويساراً، والأرقام كاملةٌ دائماً."""

    def __init__(self, vat_title="الضريبة", vat_sub=""):
        super().__init__()
        # العدد والوزن في لوحةٍ واحدة — ست لوحاتٍ تتّسع لشاشة 1366
        self.c_n = Card("الأصناف", "")
        self.c_w = self.c_n
        self.c_gv = Card("قيمة الذهب", "بالريال")
        # 5.5.2: لا لوحة «مصنعية» — الصافي يغني عنها
        self.c_net = Card("الصافي الخاضع", "قبل الضريبة")
        self.c_vat = Card(f"{vat_title} {config.VAT_RATE * 100:g}%", vat_sub)
        # 5.6.0: الإجمالي شامل الضريبة هو الرقم البارز — لا الضريبة
        self.c_total = Card("الإجمالي شامل الضريبة", "", summary=True)
        self._cards = (self.c_n, self.c_gv, self.c_net, self.c_vat,
                       self.c_total)
        rate = f" {config.VAT_RATE * 100:g}%"
        self._names = {self.c_n: ("الأصناف", "الأصناف"),
                       self.c_gv: ("قيمة الذهب", "الذهب"),
                       self.c_net: ("الصافي الخاضع", "الصافي"),
                       self.c_vat: (vat_title + rate, "الضريبة" + rate),
                       self.c_total: ("الإجمالي شامل الضريبة", "الإجمالي")}
        self._short = False
        lay = cards(*self._cards)
        lay.setContentsMargins(0, 0, 0, 0)
        self.setLayout(lay)

    # ── العناوين الكاملة إن اتّسع العرض، وإلا القصيرة ──
    def _need(self, short):
        """العرض اللازم للبطاقات الظاهرة بعناوينها الكاملة أو القصيرة."""
        out, n = 0, 0
        for c in self._cards:
            if not c.isVisibleTo(self):
                continue
            n += 1

            def w_(lbl, text=None):
                return lbl.fontMetrics().horizontalAdvance(
                    lbl.text() if text is None else text)
            head = (w_(c.title_lbl, self._names[c][short]) + 14
                    + w_(c.value_lbl))
            sub = w_(c.sub_lbl) if c.sub_lbl.isVisibleTo(c) else 0
            mg = c.layout().contentsMargins()
            out += max(head, sub) + mg.left() + mg.right() + 6
        return out + max(0, n - 1) * max(0, self.layout().spacing())

    def refit(self):
        """بعد كل رقمٍ أو تغيّر عرض: أيّ العنوانين يتّسع؟"""
        self._short = self.width() < self._need(False)
        for c in self._cards:
            t = self._names[c][self._short]
            if c.title_lbl.text() != t:
                c.title_lbl.setText(t)
        self.updateGeometry()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self.refit()

    def minimumSizeHint(self):
        s = super().minimumSizeHint()
        return QtCore.QSize(min(s.width(), self._need(True)), s.height())

    def sizeHint(self):
        s = super().sizeHint()
        return QtCore.QSize(self._need(False), s.height())

    def put(self, vat, total):
        """بطاقتا الضريبة والإجمالي بقيمتين محسوبتين («تلقائية»)."""
        self.c_vat.set_value(m(vat))
        self.c_total.set_value(m(total))
        self.refit()

    def set_plain(self, plain):
        """(5.12.83) الفاتورة العادية: لا لوحة ضريبة، والإجمالي بلا «شامل»."""
        plain = bool(plain)
        self.c_vat.setVisible(not plain)
        self._names[self.c_net] = ("الصافي" if plain else "الصافي الخاضع",
                                   "الصافي")
        self._names[self.c_total] = ("الإجمالي" if plain
                                     else "الإجمالي شامل الضريبة", "الإجمالي")
        self.refit()

    def show_totals(self, n, pieces, weight18, gv, wages, riyal,
                    discount=0.0):
        net = round(gv + wages, 2)
        # 5.8.0: الخصم النقدي يُطرح من الوعاء قبل الضريبة
        disc = min(max(0.0, round(float(discount or 0), 2)), net)
        base = round(net - disc, 2)
        vat = tx.doc_vat(base)
        self.c_n.set_value(
            str(n), f"{w(weight18)} {kv.unit()}"
            + (f" · {pieces} قطعة" if pieces else "")
            + ("" if riyal else " — ذهبٌ بالوزن"))
        self.c_gv.set_value(m(gv) if riyal else "—")
        self.c_gv.setVisible(riyal)
        self.c_net.set_value(m(base), (f"{m(net)} − خصم {m(disc)}" if disc
                                       else "بلا ضريبة" if not tx.vat_rate()
                                       else "قبل الضريبة"))
        self.c_vat.set_value(m(vat))
        self.c_total.set_value(m(base + vat))
        self.refit()
        return base, vat, round(base + vat, 2)

    def text(self, card):
        return card.value_lbl.text()


# ══════════════════════════════════════════════════════════════════
#  5.8.0: الإدخال اليدوي الحر · حساب المخزون · الخصم النقدي
# ══════════════════════════════════════════════════════════════════
class ModeBox(QtWidgets.QWidget):
    """مصدر الأسطر: «إدخال يدوي حر» (أي باركود بوزنه وعياره — الافتراضي)
    أو «من أطقم الخزنة» (الطريق القديم: الطقم يخرج من خزنتك أو يدخلها)."""
    changed = QtCore.pyqtSignal()

    def __init__(self, vault_text="من أطقم الخزنة", parent=None):
        super().__init__(parent)
        self.b_free = kit.RadioButton("إدخال يدوي حر")
        self.b_free.setToolTip(
            "أي رقم باركود/صنف — ولو تكرّر أو لم يكن عندك — تكتب وزنه وعياره بيدك،"
            "\nويتحرك الوزن في «مخزون الذهب» (ويقبل السالب)")
        self.b_vault = kit.RadioButton(vault_text)
        self.b_vault.setToolTip("الطقم الحقيقي في خزنتك برقمه — كما كان")
        g = QtWidgets.QButtonGroup(self)
        g.addButton(self.b_free)
        g.addButton(self.b_vault)
        self.b_free.setChecked(True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.b_free)
        lay.addSpacing(14)
        lay.addWidget(self.b_vault)
        lay.addStretch(1)
        self.b_free.toggled.connect(lambda *_: self.changed.emit())

    def is_free(self):
        return self.b_free.isChecked()

    def mode(self):
        return "free" if self.is_free() else "vault"

    def set_mode(self, mode):
        (self.b_free if mode != "vault" else self.b_vault).setChecked(True)


def fill_stock_accounts(cb, conn, keep=None):
    """حسابات الإدخال الحر: مخزون الذهب أولاً، ثم ما يصلح مثله."""
    from models import tax_free
    cur = keep if keep is not None else cb.currentData()
    cb.blockSignals(True)
    cb.clear()
    for r in tax_free.stock_accounts(conn):
        cb.addItem(f"{r['code']} — {r['name']}", int(r["id"]))
    i = cb.findData(cur) if cur is not None else -1
    cb.setCurrentIndex(i if i >= 0 else 0)
    cb.blockSignals(False)


def discount_spin():
    sp = mspin()
    sp.setToolTip("خصمٌ نقدي على الفاتورة كلها (ريال) — يُطرح من الصافي قبل "
                  "الضريبة، فالضريبة على ما بعد الخصم")
    return sp


def balance_text(conn, account_id):
    """«رصيد الحساب: X جم» — والسالب منبَّهٌ عليه (مسموحٌ به)."""
    from models import tax_free
    try:
        b = tax_free.balance(conn, account_id)
    except Exception:                                # noqa: BLE001
        return ""
    t = f"رصيده الآن: {w(b)} {kv.unit()}"
    return t + (" — سالب (بيعٌ قبل شراء: مسموح)" if b < -0.0005 else "")


# ══════════════════════════════════════════════════════════════════
#  5.8.1: تنسيقٌ واحد للشاشتين — خانةٌ بعنوانٍ فوقها · الدفع من الشجرة ·
#  فترة السجل (شهري · ربع سنوي · سنوي · فترة محددة) · زر «عرض»
# ══════════════════════════════════════════════════════════════════
ITEM_NO = "رقم الباركود/الصنف"          # كان «الباركود»


LEVEL_TYPES = (QtWidgets.QLineEdit, QtWidgets.QComboBox,
               QtWidgets.QAbstractSpinBox, QtWidgets.QPushButton,
               QtWidgets.QToolButton)
_TOGGLES = (QtWidgets.QRadioButton, QtWidgets.QCheckBox, QtWidgets.QLabel)
_NO_LEVEL = frozenset(("rowAct", "rowDel", "goldStripBtn"))


def ctrl_h():
    """5.8.4: ارتفاعٌ واحد لكل خانةٍ وقائمةٍ وزرٍّ في الشاشتين — مشتقٌّ من
    خطّ البرنامج (كقياس خانات المكتبة) فلا يُقصّ النصّ بخطٍّ مكبَّر."""
    app = QtWidgets.QApplication.instance()
    f = app.font() if app else QtGui.QFont()
    return max(34, QtGui.QFontMetrics(f).height() + 14)


class _Leveler(QtCore.QObject):
    """يُبقي الارتفاع الموحّد بعد أنماط البرنامج: ورقة الأنماط تضبط عند
    «تهيئة» كل خانة حدَّيها الأدنى والأعلى من `min-height` وحشوها — فتطول
    القائمة وتقصر الخانة. فيُعاد الارتفاع بعد التهيئة وعند كل تغيير مظهرٍ
    أو مقاس أو خط."""

    _NOW = (QtCore.QEvent.Show, QtCore.QEvent.StyleChange,
            QtCore.QEvent.FontChange)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in self._NOW:
            _fix(obj)
        elif t == QtCore.QEvent.Polish:
            # الحدثُ يصل المرشِّح قبل أن تهيّئ الأنماطُ الخانة — فبعده
            QtCore.QTimer.singleShot(0, lambda o=obj: _fix(o))
        return False


_LEVELER = []


def _fix(wd):
    try:
        h = ctrl_h()
        wd.setProperty("kitLevel", h)
        if wd.minimumHeight() != h or wd.maximumHeight() != h:
            wd.setFixedHeight(h)
    except RuntimeError:                 # حُذفت الخانة قبل التأجيل
        pass


def _keep_level(wd):
    if wd.property("kitLevelHooked"):
        return
    if not _LEVELER:
        app = QtWidgets.QApplication.instance()
        _LEVELER.append(_Leveler(app))
    wd.installEventFilter(_LEVELER[0])
    wd.setProperty("kitLevelHooked", True)


def level(*items):
    """يسوّي ارتفاع الخانات والقوائم والأزرار في الصفّ — فلا يميل الصفّ
    بخانةٍ أطول من جارتها. يدخل الحاويات البسيطة (خانة الدفع، شريط
    الفترة) دون الجداول والمجموعات."""
    for it in items:
        if it is None:
            continue
        if isinstance(it, QtWidgets.QLayout):
            level(*[it.itemAt(i).widget() or it.itemAt(i).layout()
                    for i in range(it.count())])
        elif isinstance(it, LEVEL_TYPES):
            if it.objectName() in _NO_LEVEL:
                continue
            _fix(it)
            _keep_level(it)
        elif isinstance(it, (QtWidgets.QAbstractScrollArea,
                             QtWidgets.QGroupBox, QtWidgets.QLabel)):
            continue
        elif isinstance(it, QtWidgets.QWidget):
            # الأبناء المباشرون بكل أسمائهم (`findChildren` بالاسم الفارغ في
            # PyQt5 يطابق غير المسمّاة وحدها فيفوته زرٌّ مسمّى)
            kids = [c for c in it.children()
                    if isinstance(c, QtWidgets.QWidget)]
            if kids and not hasattr(it, "caption") and it.layout() is not None \
                    and all(
                    isinstance(c, _TOGGLES) for c in kids) and any(
                    isinstance(c, _TOGGLES[:2]) for c in kids):
                # مجموعة اختيارات (نوع الفاتورة · مصدر الأصناف): بارتفاع
                # الخانة واختياراتها في وسطه — على خطّ القوائم المجاورة
                _fix(it)
                _keep_level(it)
                gl = it.layout()
                m = gl.contentsMargins()
                gl.setContentsMargins(m.left(), 0, m.right(), 0)
                gl.setAlignment(QtCore.Qt.AlignVCenter)
                continue
            level(*kids)
    return items[0] if len(items) == 1 else None


def field(caption, widget):
    """خانةٌ بعنوانها الصغير فوقها — كخانات سطر الإدخال تماماً، فيتّسق
    الرأس والسطر ويقصر ارتفاع الشاشة (لا عمود عناوين بجانب الخانات).
    5.8.4: الخانة بالارتفاع الموحّد، والقيمة المعروضة نصّاً (كالرقم
    الضريبي) في وسط ارتفاعها — فتصطفّ مع جاراتها."""
    w = QtWidgets.QWidget()
    w.setObjectName("taxField")          # شفّافة داخل القسم (`ui.styles`)
    v = QtWidgets.QVBoxLayout(w)
    v.setContentsMargins(0, 0, 0, 0)
    v.setSpacing(2)
    lbl = QtWidgets.QLabel(caption)
    lbl.setObjectName("cardSub")
    v.addWidget(lbl)
    if isinstance(widget, QtWidgets.QLayout):
        items = [widget.itemAt(i).widget() for i in range(widget.count())]
        if items and all(isinstance(x, _TOGGLES) for x in items if x):
            # اختياراتٌ وحدها (نوع الفاتورة): في حاويةٍ بارتفاع الخانة
            box = QtWidgets.QWidget()
            box.setObjectName("taxField")
            box.setLayout(widget)
            widget = box
    if isinstance(widget, QtWidgets.QLayout):
        v.addLayout(widget)
    else:
        v.addWidget(widget)
    level(widget)
    if isinstance(widget, QtWidgets.QLabel) and not widget.wordWrap():
        widget.setMinimumHeight(ctrl_h())
        widget.setAlignment((widget.alignment() & QtCore.Qt.AlignHorizontal_Mask)
                            | QtCore.Qt.AlignVCenter)
    v.addStretch(1)                  # الخانات تصطفّ من أعلاها في الصف
    w.caption = lbl
    return w


def hbox(*items, stretch=None, wrap=False):
    """صفٌّ أفقي بلا هوامش: عناصرُ وأوزانُ تمدّدها (افتراضاً الأول يتمدّد).
    5.8.4: خاناته وأزراره بارتفاعٍ واحد، وكلٌّ في وسط الصفّ.
    `wrap` (5.12.116): ما لا يتّسع ينزل سطراً ثانياً — لا يدفع الشاشة."""
    lay = WrapRow() if wrap else QtWidgets.QHBoxLayout()
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    for i, it in enumerate(items):
        st = (stretch[i] if stretch else (1 if i == 0 else 0))
        if isinstance(it, QtWidgets.QLayout):
            lay.addLayout(it, st)
        else:
            lay.addWidget(it, st)
            if isinstance(it, LEVEL_TYPES):
                lay.setAlignment(it, QtCore.Qt.AlignVCenter)
        level(it)
    return lay


def section(title, dense=True):
    """حاويةٌ بعنوانٍ ذهبي — مدمجة الحشو (الإطار واللون كما هما)."""
    box = QtWidgets.QGroupBox(title)
    if dense:
        box.setProperty("dense", True)
    return box


CREDIT = "credit"


class NewPayAccountDialog(QtWidgets.QDialog):
    """5.8.2: صندوقٌ أو بنكٌ جديد **باسمه** من خانة الدفع نفسها."""

    def __init__(self, parent=None, username="", name=""):
        super().__init__(parent)
        self.setWindowTitle("حساب دفع جديد")
        self.setLayoutDirection(QtCore.Qt.RightToLeft)
        self.username = username
        self.account_id = None
        self.name = kit.LineEdit()
        self.name.setPlaceholderText("مثال: بنك الراجحي · صندوق المعرض")
        self.name.setText(name or "")
        self.b_cash = kit.RadioButton("صندوق نقدي")
        self.b_bank = kit.RadioButton("بنك / شبكة")
        g = QtWidgets.QButtonGroup(self)
        g.addButton(self.b_cash)
        g.addButton(self.b_bank)
        (self.b_bank if "بنك" in (name or "") else self.b_cash).setChecked(
            True)
        ok = kit.PushButton("✔ إضافة")
        ok.clicked.connect(self._save)
        cancel = kit.PushButton("إلغاء")
        cancel.setObjectName("ghost")
        cancel.clicked.connect(self.reject)
        lay = QtWidgets.QVBoxLayout(self)
        lay.addWidget(field("اسم الحساب", self.name))
        lay.addWidget(field("نوعه", hbox(self.b_cash, self.b_bank,
                                          stretch=[0, 1])))
        note = QtWidgets.QLabel("يُضاف تحت «النقدية وشبه النقدية» في دليل "
                                "الحسابات، ويظهر في كل خانات الدفع وفي "
                                "سندات القبض والصرف.")
        note.setObjectName("cardSub")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addLayout(hbox(ok, cancel, stretch=[1, 0]))
        self.resize(420, 220)
        self.name.setFocus()

    def _save(self):
        from database.database import db
        from models.accounts import create_pay_account
        from ui.widgets.common import err
        try:
            with db() as conn:
                self.account_id = create_pay_account(
                    conn, self.name.text(),
                    "cash" if self.b_cash.isChecked() else "bank",
                    self.username)
        except Exception as e:                       # noqa: BLE001
            err(self, e)
            return
        self.accept()


def new_pay_account(parent, username="", name=""):
    """يفتح نافذة الحساب الجديد — ويعيد معرّفه (أو None)."""
    dlg = NewPayAccountDialog(parent, username, name)
    if dlg.exec_() == QtWidgets.QDialog.Accepted:
        return dlg.account_id
    return None


CREDIT = "credit"


def party_text(r):
    """5.8.4: الحساب في القوائم باسمه ونوعه — «شركة الريان · عميل»."""
    from models import entities
    t = entities.TYPE_LABELS.get(r["entity_type"] if "entity_type" in
                                 r.keys() else r.get("type"), "")
    return f"{r['name']}  ·  {t}" if t else r["name"]


def pay_rows_recent(conn):
    """الصناديق والبنوك — آخرها إضافةً أولاً (5.8.3: النقر على الخانة
    يُظهر آخر الحسابات المضافة)."""
    from models.accounts import pay_accounts
    return sorted(pay_accounts(conn), key=lambda r: -int(r["id"]))


def pay_row_label(r):
    from models.accounts import pay_kind
    word = "صندوق" if pay_kind(r["code"]) == "cash" else "بنك"
    return f"{r['name']} ({word})"


def pick_combo(tip=""):
    """قائمةٌ للاختيار فقط (5.8.3) — لا كتابة فيها: النقر عليها يفتحها."""
    cb = kit.ComboBox()          # بسهمها وقائمتها المنبثقة كبقية القوائم
    cb.setEditable(False)
    cb.setMaxVisibleItems(16)
    cb.setCursor(QtCore.Qt.PointingHandCursor)
    cb.setMinimumWidth(170)
    if tip:
        cb.setToolTip(tip)
    return level(cb)


def add_button(tip="صندوق أو بنك جديد — تكتب اسمه فقط، ويُحفظ ويُختار"):
    b = QtWidgets.QToolButton()
    b.setText("+ إضافة")
    b.setObjectName("payAdd")
    b.setCursor(QtCore.Qt.PointingHandCursor)
    b.setToolButtonStyle(QtCore.Qt.ToolButtonTextOnly)
    b.setToolTip(tip)
    return level(b)


class PayCombo(QtWidgets.QWidget):
    """طريقة الدفع (5.8.2): «آجل» ثم الصناديق والبنوك — **اختيارٌ فقط**
    (5.8.3: لا كتابة في الخانة؛ النقر عليها يُظهر الحسابات، آخرها إضافةً
    أولاً)، و«+ إضافة» يُنشئ حساباً جديداً باسمه ويحفظه ويختاره.
    **تُسجَّل على الفاتورة وتُطبع فقط** — لا سند قبضٍ ولا صرفٍ تلقائي؛
    السداد من «سندات قبض/صرف»."""
    changed = QtCore.pyqtSignal()

    def __init__(self, credit_text="آجل — على الحساب", parent=None,
                 username=""):
        super().__init__(parent)
        self.credit_text = credit_text
        self.username = username
        self._allow_credit = True
        self.cb = pick_combo("اختر: آجل أو الصندوق/البنك — تُكتب على الفاتورة"
                             " وتُطبع.\nالسداد نفسه بسندٍ يدوي من «سندات قبض/صرف».")
        self.b_add = add_button()
        self.b_add.clicked.connect(self.add_account)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addWidget(self.cb, 1)
        lay.addWidget(self.b_add)
        self.cb.currentIndexChanged.connect(lambda *_: self.changed.emit())

    def reload(self, conn, keep=None):
        cur = keep if keep is not None else self.cb.currentData()
        self.cb.blockSignals(True)
        self.cb.clear()
        if self._allow_credit:
            self.cb.addItem(self.credit_text, CREDIT)
        # آخر الحسابات إضافةً أولاً
        for r in pay_rows_recent(conn):
            self.cb.addItem(pay_row_label(r), int(r["id"]))
        i = self.cb.findData(cur) if cur is not None else -1
        self.cb.setCurrentIndex(i if i >= 0 else 0)
        self.cb.blockSignals(False)

    def add_account(self):
        from database.database import db
        aid = new_pay_account(self, self.username, "")
        if aid:
            with db(readonly=True) as conn:
                self.reload(conn, keep=int(aid))
            self.changed.emit()

    def set_allow_credit(self, ok):
        """العميل النقدي يدفع في الحال — لا «آجل» له."""
        ok = bool(ok)
        if ok == self._allow_credit:
            return
        self._allow_credit = ok
        self.cb.blockSignals(True)
        if ok:
            self.cb.insertItem(0, self.credit_text, CREDIT)
        else:
            i = self.cb.findData(CREDIT)
            if i >= 0:
                self.cb.removeItem(i)
            if self.cb.currentIndex() < 0 and self.cb.count():
                self.cb.setCurrentIndex(0)
        self.cb.blockSignals(False)
        self.changed.emit()

    def is_credit(self):
        return self.cb.currentData() in (None, CREDIT)

    def pay(self):
        """(الطريقة، حساب الدفع) كما يُرسل للدفتر — والطريقة يحدّدها
        الدفتر من كود الحساب (صندوق = نقداً · غيره = بنكي)."""
        d = self.cb.currentData()
        if d in (None, CREDIT):
            return CREDIT, None
        return "cash", int(d)

    def text(self):
        return self.cb.currentText() or self.credit_text

    def setFocus(self):
        self.cb.setFocus()


MONTHS = ("يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
          "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر")
QUARTERS = ("الربع الأول", "الربع الثاني", "الربع الثالث", "الربع الرابع")


class PeriodBar(QtWidgets.QWidget):
    """فترة السجل بزرٍّ واحد: شهري · ربع سنوي · سنوي · فترة محددة · كل
    الفترات (5.8.3) — والسهمان ينقلان للفترة السابقة أو التالية. `changed`
    عند كل تغيير."""
    changed = QtCore.pyqtSignal()
    MODES = (("month", "شهري"), ("quarter", "ربع سنوي"), ("year", "سنوي"),
             ("custom", "من تاريخ إلى تاريخ"), ("all", "كل الفترات"))

    def __init__(self, pref_key="", parent=None):
        super().__init__(parent)
        from ui.widgets.common import date_edit, load_pref
        self.pref_key = pref_key
        self.anchor = QtCore.QDate.currentDate()
        self.btns = {}
        grp = QtWidgets.QButtonGroup(self)
        grp.setExclusive(True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        for key, label in self.MODES:
            b = kit.PushButton(label)
            b.setObjectName("dashPanel")
            b.setCheckable(True)
            b.setSizePolicy(QtWidgets.QSizePolicy.Maximum,
                            QtWidgets.QSizePolicy.Fixed)
            b.clicked.connect(lambda _c=False, k=key: self.set_mode(k))
            grp.addButton(b)
            self.btns[key] = b
            lay.addWidget(b)
        lay.addSpacing(10)
        self.b_next = QtWidgets.QToolButton()
        self.b_next.setText("‹")
        self.b_next.setToolTip("الفترة التالية")
        self.b_prev = QtWidgets.QToolButton()
        self.b_prev.setText("›")
        self.b_prev.setToolTip("الفترة السابقة")
        self.b_prev.clicked.connect(lambda: self._shift(-1))
        self.b_next.clicked.connect(lambda: self._shift(1))
        self.lbl = QtWidgets.QLabel("")
        self.lbl.setObjectName("chipTitle")
        self.lbl.setMinimumWidth(150)
        self.lbl.setAlignment(QtCore.Qt.AlignCenter)
        self.d1 = date_edit()
        self.d2 = date_edit()
        self.d1.setDate(QtCore.QDate(self.anchor.year(), self.anchor.month(),
                                     1))
        self.l_from = QtWidgets.QLabel("من:")
        self.l_to = QtWidgets.QLabel("إلى:")
        for wd in (self.b_prev, self.lbl, self.b_next, self.l_from, self.d1,
                   self.l_to, self.d2):
            lay.addWidget(wd)
        self.d1.dateChanged.connect(lambda *_: self._custom_changed())
        self.d2.dateChanged.connect(lambda *_: self._custom_changed())
        mode = str(load_pref(pref_key, "month") or "month") if pref_key \
            else "month"
        self.mode = mode if mode in dict(self.MODES) else "month"
        self.set_mode(self.mode, emit=False)
        level(self)                      # 5.8.4: أزرارها بارتفاع خانات السجل
        self.lbl.setMinimumHeight(ctrl_h())

    def set_mode(self, mode, emit=True):
        from ui.widgets.common import save_pref
        self.mode = mode
        self.btns[mode].setChecked(True)
        custom = mode == "custom"
        for wd in (self.l_from, self.d1, self.l_to, self.d2):
            wd.setVisible(custom)
        for wd in (self.b_prev, self.lbl, self.b_next):
            wd.setVisible(mode not in ("custom", "all"))
        if self.pref_key:
            try:
                save_pref(self.pref_key, mode)
            except Exception:                        # noqa: BLE001
                pass
        self._refresh()
        if emit:
            self.changed.emit()

    def _shift(self, step):
        n = {"month": 1, "quarter": 3, "year": 12}.get(self.mode, 0)
        if n:
            self.anchor = self.anchor.addMonths(step * n)
            self._refresh()
            self.changed.emit()

    def _custom_changed(self):
        if self.mode == "custom":
            self.changed.emit()

    def _refresh(self):
        y, mo = self.anchor.year(), self.anchor.month()
        if self.mode == "month":
            self.lbl.setText(f"{MONTHS[mo - 1]} {y}")
        elif self.mode == "quarter":
            self.lbl.setText(f"{QUARTERS[(mo - 1) // 3]} {y}")
        elif self.mode == "year":
            self.lbl.setText(f"سنة {y}")
        elif self.mode == "all":
            self.lbl.setText("كل الفترات")

    def range(self):
        """(من، إلى) نصّاً بصيغة yyyy-MM-dd."""
        fmt = "yyyy-MM-dd"
        y, mo = self.anchor.year(), self.anchor.month()
        if self.mode == "all":
            return "0000-01-01", "9999-12-31"
        if self.mode == "custom":
            a, b = self.d1.date(), self.d2.date()
            if a > b:
                a, b = b, a
            return a.toString(fmt), b.toString(fmt)
        if self.mode == "month":
            a = QtCore.QDate(y, mo, 1)
            b = a.addMonths(1).addDays(-1)
        elif self.mode == "quarter":
            a = QtCore.QDate(y, (mo - 1) // 3 * 3 + 1, 1)
            b = a.addMonths(3).addDays(-1)
        else:
            a = QtCore.QDate(y, 1, 1)
            b = QtCore.QDate(y, 12, 31)
        return a.toString(fmt), b.toString(fmt)

    def title(self):
        a, b = self.range()
        return (self.lbl.text() if self.mode != "custom"
                else f"من {a} إلى {b}")


def search_button(tip="يعرض كل السندات في كل الفترات حسب الاختيارات"
                  " (النوع وما تكتبه في البحث)"):
    """زرّ «بحث» في السجل (5.8.3)."""
    b = kit.PushButton("🔍  بحث")
    b.setObjectName("primary")
    b.setCursor(QtCore.Qt.PointingHandCursor)
    b.setToolTip(tip)
    b.setSizePolicy(QtWidgets.QSizePolicy.Maximum, QtWidgets.QSizePolicy.Fixed)
    return level(b)


def view_buttons(table, col, count, on_view, text="عرض"):
    """زرّ «عرض» في عمودٍ بجانب كل صفٍّ من السجل."""
    for r in range(count):
        b = QtWidgets.QToolButton()
        b.setObjectName("rowAct")
        b.setText(text)
        b.setToolTip("معاينة المستند وطباعته")
        b.setCursor(QtCore.Qt.PointingHandCursor)
        b.clicked.connect(lambda _c=False, i=r: on_view(i))
        box = QtWidgets.QWidget()
        bl = QtWidgets.QHBoxLayout(box)
        bl.setContentsMargins(4, 2, 4, 2)
        bl.addWidget(b)
        table.setCellWidget(r, col, box)


# ══ صورة السطر (5.12.79) — كما في شاشة المبيعات والمرتجع ══
PIC = 28                      # مقاس المصغّرة في جدول الأصناف
PIC_TIP = ("انقر لإضافة صورةٍ لهذا السطر (من الملفات أو تصويرها بالجوال)"
           " — تُحفظ مع الفاتورة وتظهر في المعاينة")


def photo_dialog(parent, current):
    """يعرض صورة السطر (تغيير · حذف) أو يختار صورةً جديدة — من الملفات
    أو تصويرها بالجوال برمز QR (`pick_image_file`).

    يعيد المسار الجديد، أو None إن حُذفت، أو False إن لم يتغيّر شيء."""
    from models import line_photos
    from ui.widgets.common import pick_image_file, show_image_file
    if current:
        act = show_image_file(parent, current, "صورة السطر",
                              (("🔄 تغيير الصورة", "change"),
                               ("🗑 حذف الصورة", "delete")))
        if act == "delete":
            return None
        if act != "change":
            return False
    path = pick_image_file(parent, "اختر صورة السطر")
    if not path:
        return False
    return line_photos.stage(path)


class LinePhotos:
    """مزيجٌ لشاشتي المبيعات والمشتريات الضريبية (5.12.79).

    خانة «الصورة» في سطر الإدخال (من الملفات أو بالجوال)، ومصغّرتها في
    عمود «الصورة» بجدول الأصناف — نقرةٌ عليها تعرضها أو تغيّرها أو
    تحذفها — وتعود مع السطر حين يُصحَّح. والشاشة تحفظها بعد الترحيل."""

    C_PIC = 2

    def _render(self):
        """تعيد الشاشةُ رسم جدول أصنافها — تعرّفها كلٌّ منهما."""
        raise NotImplementedError

    def _make_pic(self):
        from ui.widgets.model_pic import ModelPic
        self._line_photo = None
        self.pic = ModelPic(size=(52, 36))
        self.pic.clicked.connect(self._open_pic)
        self._show_pic()
        return self.pic

    def _show_pic(self):
        p = self.__dict__.get("_line_photo")
        if p:
            self.pic.show_file(p, "صورة هذا السطر (تُحفظ مع الفاتورة) — "
                                  "انقر لعرضها أو تغييرها")
            return
        self.pic.show_model("")
        self.pic.setText("➕ صورة")
        self.pic.setToolTip(PIC_TIP)

    def _set_line_photo(self, path):
        self._line_photo = path or None
        self._show_pic()

    def _open_pic(self):
        from ui.widgets.common import info
        try:
            new = photo_dialog(self, self.__dict__.get("_line_photo"))
        except Exception as e:                     # noqa: BLE001
            info(self, str(e), "الصورة")
            return
        if new is not False:
            self._set_line_photo(new)

    def _pic_clicked(self, r, c):
        """نقرة خانة «الصورة» في جدول الأصناف."""
        from ui.widgets.common import info
        if c != self.C_PIC or not (0 <= r < len(self.items)):
            return
        it = self.items[r]
        try:
            new = photo_dialog(self, it.get("photo"))
        except Exception as e:                     # noqa: BLE001
            info(self, str(e), "الصورة")
            return
        if new is False:
            return
        if new:
            it["photo"] = new
        else:
            it.pop("photo", None)
        self._render()

    def _fill_pics(self):
        """مصغّرات عمود «الصورة» — تُستدعى من `_render`."""
        from ui.widgets.model_pic import thumb_file
        t = self.tbl
        t.setIconSize(QtCore.QSize(PIC, PIC))
        for r, it in enumerate(self.items):
            x = QtWidgets.QTableWidgetItem("")
            x.setTextAlignment(QtCore.Qt.AlignCenter)
            x.setFlags(x.flags() & ~QtCore.Qt.ItemIsEditable)
            pm = thumb_file(it["photo"], PIC) if it.get("photo") else None
            if pm is not None:
                x.setIcon(QtGui.QIcon(pm))
                x.setToolTip("صورة هذا السطر — انقر لعرضها أو تغييرها")
            else:
                x.setText("➕")
                x.setToolTip(PIC_TIP)
            t.setItem(r, self.C_PIC, x)


# ══ 5.12.83: نوع الفاتورة «ضريبية / عادية» — يبقى محفوظاً حتى يُغيَّر ══
class VatKindBox(QtWidgets.QWidget):
    """«ضريبية» (كما كانت: 15% وترفع للهيئة ولا تُحذف ولا تُعدَّل) أو
    «عادية» (بلا ضريبة ولا رفع — تُحذف وتُعدَّل كفواتير المبيعات
    والمرتجعات). الاختيار يُحفظ باسم `pref_key` ويعود عند كل فتح."""
    changed = QtCore.pyqtSignal()

    def __init__(self, pref_key, username="", parent=None,
                 tax_text="ضريبية", plain_text="عادية",
                 tax_tip="ضريبة القيمة المضافة 15% — ترفع للهيئة،"
                         " ولا تُحذف ولا تُعدَّل بعد إصدارها",
                 plain_tip="بلا ضريبة ولا رفعٍ للهيئة — تُحذف وتُعدَّل"
                           " من تبويب «الفواتير العادية»"):
        super().__init__(parent)
        from ui.widgets.common import load_pref
        self.pref_key = pref_key
        self.username = username or ""
        self.b_tax = kit.RadioButton(tax_text)
        self.b_tax.setToolTip(tax_tip)
        self.b_plain = kit.RadioButton(plain_text)
        self.b_plain.setToolTip(plain_tip)
        g = QtWidgets.QButtonGroup(self)
        g.addButton(self.b_tax)
        g.addButton(self.b_plain)
        plain = str(load_pref(pref_key, "tax") or "tax") == "plain"
        (self.b_plain if plain else self.b_tax).setChecked(True)
        lay = QtWidgets.QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.b_tax)
        lay.addSpacing(10)
        lay.addWidget(self.b_plain)
        lay.addStretch(1)
        self.b_plain.toggled.connect(self._toggled)

    def _toggled(self, *_):
        from ui.widgets.common import save_pref
        save_pref(self.pref_key, "plain" if self.is_plain() else "tax",
                  self.username)
        self.changed.emit()

    def is_plain(self):
        return self.b_plain.isChecked()

    def restore(self):
        """يعيد الاختيار المحفوظ (بعد انتهاء تعديل فاتورةٍ عادية)."""
        from ui.widgets.common import load_pref
        self.set_plain(str(load_pref(self.pref_key, "tax") or "tax")
                       == "plain")

    def set_plain(self, plain, save=False):
        """يختار النوع — بلا حفظٍ (للتعديل) ما لم يُطلب."""
        self.b_plain.blockSignals(True)
        (self.b_plain if plain else self.b_tax).setChecked(True)
        self.b_plain.blockSignals(False)
        if save:
            self._toggled()
        else:
            self.changed.emit()


class ReturnKindTab(QtWidgets.QWidget):
    """تبويب المرتجع (5.12.88): «ضريبي» من فاتورته الأصلية كما كان، أو
    «عادي» بلا ضريبة يُكتب سطره بالوزن أو المبلغ — والاختيار محفوظ."""

    def __init__(self, make_tax, make_plain, pref_key, username="",
                 tax_tip="", plain_tip=""):
        super().__init__()
        self._make = (make_tax, make_plain)
        self._w = [None, None]
        self.kind = VatKindBox(pref_key, username, tax_text="ضريبي",
                               plain_text="عادي", tax_tip=tax_tip,
                               plain_tip=plain_tip)
        self.kind.changed.connect(self._show)
        self.stack = QtWidgets.QStackedWidget()
        for _i in (0, 1):
            page = QtWidgets.QWidget()
            pv = QtWidgets.QVBoxLayout(page)
            pv.setContentsMargins(0, 0, 0, 0)
            self.stack.addWidget(page)
        lbl = QtWidgets.QLabel("نوع المرتجع")
        lbl.setObjectName("cardSub")
        row = QtWidgets.QHBoxLayout()
        row.setContentsMargins(8, 2, 8, 0)
        row.addWidget(lbl)
        row.addSpacing(10)
        row.addWidget(self.kind, 1)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        lay.addLayout(row)
        lay.addWidget(self.stack, 1)
        self._show(load=False)

    def _get(self, i):
        if self._w[i] is None:
            self._w[i] = self._make[i]()
            self.stack.widget(i).layout().addWidget(self._w[i])
        return self._w[i]

    @property
    def tax(self):
        return self._get(0)

    @property
    def plain(self):
        return self._get(1)

    def current(self):
        return self._get(1 if self.kind.is_plain() else 0)

    def _show(self, *_, load=True):
        w = self.current()
        self.stack.setCurrentIndex(1 if self.kind.is_plain() else 0)
        if load:
            from ui.widgets.common import err
            try:
                w.reload()
            except Exception as e:                   # noqa: BLE001
                err(self, e)

    def reload(self):
        self.current().reload()

    def load_plain(self, doc_id):
        """يفتح مرتجعاً عادياً لتعديله — بلا تغيير الاختيار المحفوظ."""
        self.kind.set_plain(True)
        self.plain.reload()
        self.plain.load_plain(doc_id)


def spin_nav(owner, spins, back=None):
    """5.12.102: Enter والأسهم بين خانات «وزن المرتجع» في جدول المرتجع —
    من سطرٍ لسطر، و`back` خانة الرأس التي يُرجع إليها من أول سطر. تُبنى مع
    كل فاتورةٍ تُحمَّل بخاناتها الجديدة (والقديمة تذهب مع أسطرها)."""
    from ui.widgets.common import _EnterNav
    old = getattr(owner, "_spin_nav", None)
    if old is not None:
        old.deleteLater()
    owner._spin_nav = _EnterNav(spins, on_last=lambda: False, parent=owner,
                                back=back) if spins else None


def first_spin(spins):
    """أول خانة وزنٍ تقبل الكتابة — أو `False` فيبقى المؤشر مكانه."""
    return next((s for s in spins if s.isEnabled()), False)


TODAY_TIP = ("تاريخ الفاتورة الضريبية والإشعار هو تاريخ اليوم ولا يُغيَّر — "
             "الهيئة تمنع تغيير تاريخ الفاتورة في نظام الفوترة")


def lock_today(date_w, locked=True):
    """5.12.85: خانة تاريخ المستند الضريبي = اليوم، مقفلة. والفاتورة العادية
    (`locked=False`) يُكتب تاريخها كما كان."""
    if date_w is None:
        return
    if locked:
        from services.fatoora import ledger as _lg
        date_w.setDate(QtCore.QDate.fromString(_lg.today(), "yyyy-MM-dd"))
    date_w.setEnabled(not locked)
    date_w.setToolTip(TODAY_TIP if locked else "")


def vat_scoped(cls):
    """كل دالةٍ في الشاشة تعمل بنسبة ضريبة نوع فاتورتها: صفرٌ للعادية
    (`tx.vat_off`) — فحساب السطر و«شامل الضريبة» والبطاقات كلها يتبعه
    بلا تمرير النسبة في كل نداء. الشاشة تعرّف `_plain()`.

    الإشارات تُمرّر أحياناً وسائط أكثر مما تأخذه الدالة (كـ`clicked`) —
    فيُقصّ الزائد كما تفعل Qt مع الدالة نفسها."""
    import functools
    import inspect
    for name, fn in list(vars(cls).items()):
        if name.startswith("__") or name == "_plain" or \
                not inspect.isfunction(fn):
            continue
        code = fn.__code__
        varargs = bool(code.co_flags & inspect.CO_VARARGS)
        maxpos = code.co_argcount - 1

        def make(fn=fn, varargs=varargs, maxpos=maxpos):
            @functools.wraps(fn)
            def w(self, *a, **k):
                if not varargs and len(a) > maxpos:
                    a = a[:maxpos]
                with tx.vat_off(self._plain()):
                    return fn(self, *a, **k)
            return w
        setattr(cls, name, make())
    return cls
