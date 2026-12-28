# -*- coding: utf-8 -*-
"""«تلقائية» — طريقة التسعير المشتركة بين المبيعات والمشتريات الضريبية.

5.12.111 في المبيعات، و5.12.118 في المشتريات بالحساب نفسه: يُكتب إجمالي
الفاتورة شاملاً الضريبة وسعر جرام الذهب بالعيار المختار، والنظام يستخرج
الضريبة وقيمة الذهب (الوزن × سعر الجرام)، والأجور = قبل الضريبة − قيمة الذهب
موزّعةً على الأسطر بأوزانها (`models.tax_invoices.auto_split`). وفي السطر يُكتب
الأجر/جم فيظهر الوزن — أو الوزن فيظهر الأجر (5.12.113).

الشاشة تعرّف: `items` وخانات السطر (`e_reg` · `e_rate` · `e_gp` · `e_net` ·
`e_vat`) و`pricing` و`disc_field` و`_plain` · `_free` · `_k` · `_w18` ·
`_line_pricing` · `_render`، ومفتاح وزن السطر `W18`.
"""
from PyQt5 import QtCore, QtWidgets

from ui import kit

from database.database import db
from models import tax_invoices as tx
from services import karat_view as kv
from ui import tax_trade_kit as tk

NO_TOTAL = "اكتب إجمالي الفاتورة"


class _CapFit(QtCore.QObject):
    """تغيّر عرض خانة الإجمالي ⇒ يُعاد اختيار عنوانها الذي يتّسع."""

    def eventFilter(self, _obj, ev):
        if ev.type() in (QtCore.QEvent.Resize, QtCore.QEvent.Show):
            self.parent()._total_caption()
        return False


@tk.vat_scoped
class AutoPricing(tk.PlainLine):
    """مزيجٌ لتبويبي الفاتورة — وكل دوالّه بنسبة ضريبة نوع الفاتورة."""

    W18 = "w18"                  # مفتاح وزن السطر (مكافئ 18) في `items`
    # يعرّفها التبويب نفسه (المبيعات · المشتريات)
    _k = _plain = _free = _w18 = _line_pricing = _render = add_item = None

    def _auto_init(self):
        self._auto_T = 0.0           # الإجمالي المكتوب
        self._auto_res = None
        self._gp_ref = None          # (سعر الجرام كما كُتب، عياره)
        # آخر ما كُتب في السطر — الأجر فيُحسب الوزن، أو الوزن فيُحسب الأجر؛
        # والوزن المحسوب بدقّته وراء خانة المنزلتين
        self._auto_by = ""
        self._auto_w18 = 0.0
        self._auto_wage = 0.0        # أجر الجرام المكتوب (مكافئ 18) للفاتورة

    def _auto_on(self):
        """«تلقائية»: يُكتب إجمالي الفاتورة وسعر الجرام — والباقي محسوب."""
        return "pricing" in self.__dict__ and self.pricing.auto()

    # ══════════ خانة الإجمالي — مكان الخصم ══════════
    def _build_total(self):
        """«الإجمالي شامل الضريبة»: يُكتب مرةً للفاتورة — مكان الخصم (لا خصم
        مع إجماليٍّ مكتوب، ولا تتّسع الشاشة)."""
        self.e_total = kit.LineEdit()
        self.e_total.setPlaceholderText("إجمالي الفاتورة")
        self.e_total.setToolTip(
            "اكتب إجمالي الفاتورة شاملاً الضريبة — والنظام يستخرج الضريبة"
            " وقيمة الذهب (الوزن × سعر الجرام)، والأجور = الفرق")
        self.e_total.textEdited.connect(self._total_edited)
        self.e_total.setMinimumWidth(92)
        tk.select_on_focus(self.e_total)
        self.total_field = tk.field("الإجمالي شامل الضريبة", self.e_total)
        self.total_field.setVisible(False)
        # عنوانٌ طويل: يقصُر إن ضاقت النافذة — فلا تتّسع الشاشة بهذه الطريقة
        self._total_cap = self.total_field.findChild(QtWidgets.QLabel)
        self._total_cap.setMinimumWidth(92)
        self._cap_fit = _CapFit(self)
        self.e_total.installEventFilter(self._cap_fit)

    def _auto_show(self):
        """خانات الطريقة المختارة: في «تلقائية» الإجمالي مكان الخصم، ولا
        مبلغ في السطر — يُحسب من الإجمالي."""
        auto, plain = self._auto_on(), self._plain()
        self.disc_field.setVisible(not auto)
        self.total_field.setVisible(auto)
        self._total_caption()
        vat = not auto and not plain
        for wd, show in ((self.l_net, not auto), (self.e_net, not auto),
                         (self.l_vat, vat), (self.e_vat, vat)):
            wd.setVisible(show)
        for c in (self._vat_col, self._net_col):
            self._egrid.setColumnStretch(c, 0 if auto else 2)
        if auto:
            self.e_net.clear()
            self.e_vat.clear()
            self._show_gp()
            if self.e_gp.value() > 0:
                self._spread_gp()

    def _total_caption(self):
        """عنوان الخانة: كاملاً إن اتّسع عرضها، وإلا المختصر."""
        full, short = (("إجمالي الفاتورة",) * 2 if self._plain() else
                       ("الإجمالي شامل الضريبة", "شامل الضريبة"))
        lbl = self._total_cap
        fits = lbl.fontMetrics().horizontalAdvance(full) \
            <= self.e_total.width() + 4
        t = full if fits else short
        if lbl.text() != t:
            lbl.setText(t)

    def _auto_begin(self):
        """بعد اختيار الطريقة: سطر الإدخال يُحسب بما فيه."""
        if self._auto_on():
            self._auto_by = "weight" if self.e_reg.value() > 0 else ""
            self._auto_fill()

    def _auto_clear(self):
        self.e_total.clear()
        self._auto_T = 0.0
        self._auto_wage = 0.0

    def _total_edited(self, txt):
        self._auto_T = round(tk.num_text(txt), 2)
        self._render()
        self._auto_fill()

    # ══════════ سعر الجرام: سعرٌ واحد للفاتورة — كل سطرٍ بعياره ══════════
    def _ref_price(self, k):
        """سعر الجرام بالعيار `k` من السعر المكتوب بعياره (الذهب الخالص
        نفسه) — فلكل عيارٍ سعره."""
        gp, rk = self._gp_ref or (self.e_gp.value(), self._k())
        return round(float(gp) * int(k) / int(rk or k), 4) if gp else 0.0

    def _entry_gp(self):
        """سعر جرام سطر الإدخال كما يُحفظ مع السطر."""
        if not self.pricing.is_riyal():
            return 0.0
        return (self._ref_price(self._k()) if self._auto_on() else 0.0) \
            or self.e_gp.value()

    def _show_gp(self):
        """خانة «سعر الجرام» بالعيار المختار — من السعر المكتوب."""
        if self.e_gp.value() > 0:
            self.e_gp.blockSignals(True)
            self.e_gp.setValue(round(self._ref_price(self._k()), 2))
            self.e_gp.blockSignals(False)

    def _auto_karat(self):
        """تغيّر عيار السطر: «تلقائية» تحوّل سعر الجرام إليه، وفي غيرها يبقى
        الرقم المكتوب سعراً للعيار الجديد."""
        if self._auto_on():
            self._show_gp()
        elif self.pricing.is_riyal():
            self._gp_ref = (self.e_gp.value(), self._k())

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

    # ══ 5.12.113: الأجر والوزن — يُكتب أحدهما فيظهر الآخر ══
    def _auto_room(self):
        """(قبل الضريبة للذهب وأجوره، سعر الجرام 18، أوزان الأسطر المضافة)."""
        net = tx.incl_doc_net(self._auto_T) if self._auto_T > 0 else 0.0
        net -= sum(float(it.get("amount") or 0) for it in self.items)
        gp, k = self._gp_ref or (self.e_gp.value(), self._k())
        gp18 = float(gp or 0) * 18.0 / int(k or 18)
        return (max(0.0, net), gp18,
                sum(float(it[self.W18]) for it in self.items))

    def _auto_line(self):
        """آخر سطرٍ حُسب وزنه من الأجر — هو الذي يتبع الإجمالي؛ وإلا None."""
        return next((it for it in reversed(self.items)
                     if it.get("auto_w") and not it.get("amount")), None)

    def _auto_digits(self, free):
        """منازل الوزن كما يُرحَّل: بيع الإدخال اليدوي 4، وغيره 3 (الخزنة
        والمشتريات)."""
        return 4 if free and not self.PURCHASE else 3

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
            return ("تلقائية: اكتب الأجر/جم فيظهر الوزن — أو الوزن"
                    + ("" if self.PURCHASE else " (أو امسح الباركود)")
                    + " فيظهر الأجر")
        gold = round(w * gp18, 2)
        if self._auto_by != "wage" and net - gold <= 0:
            return (f"⚠ الإجمالي {tk.m(self._auto_T)} لا يغطي قيمة الذهب "
                    f"{tk.m(gold)}" + ("" if self._plain() else " وضريبتها"))
        k = self._k()
        return (("الإجمالي " if self._plain() else "قبل الضريبة ")
                + f"{tk.m(net)} = قيمة الذهب {tk.m(gold)} + الأجور "
                f"{tk.m(net - gold)} — الوزن {tk.wk(w, k)} عيار {k} والأجر "
                f"{tk.m(kv.rate(a, k))} للجرام")

    def _auto_missing(self):
        """رسالة سطرٍ بلا وزن في «تلقائية» — والمؤشر إلى الخانة الناقصة."""
        if self._auto_by != "wage":
            self.e_reg.setFocus()
            return "اكتب الوزن فيظهر الأجر — أو اكتب الأجر/جم فيظهر الوزن"
        if self._auto_T <= 0:
            self.e_total.setFocus()
            return "اكتب الإجمالي ليُحسب الوزن من الأجر"
        if self.e_gp.value() <= 0:
            self.e_gp.setFocus()
            return self._gp_missing()
        self.e_rate.setFocus()
        return ("الأسطر المضافة تستوعب الإجمالي كله بهذا الأجر — ارفع "
                "الإجمالي أو صحّح وزن أحدها")

    def _enter_last(self):
        """Enter في آخر السطر: في «تلقائية» لا خانة مبلغ — يُضاف السطر."""
        if self._auto_on():
            return self.e_wo if self.add_item() else False
        return super()._enter_last()

    def _auto_rate_typed(self):
        """كُتب الأجر (أو مُسح) في «تلقائية». True = عولج هنا."""
        if not self._auto_on():
            return False
        self._auto_by = "wage" if self.e_rate.value() > 0 else ""
        if not self._auto_by:
            self._wage18 = 0.0
            left = self._auto_left()
            if left or self._auto_w18:
                # مُسح الأجر: وزن الطقم من الخزنة، وغيره يُكتب
                self.e_reg.blockSignals(True)
                self.e_reg.setValue(kv.g(left, self._k()) if left else 0)
                self.e_reg.blockSignals(False)
                self._auto_by = "weight" if left else ""
        self._auto_fill()
        return True

    def _auto_left(self):
        """الباقي في الخزنة من الطقم المستدعى (المبيعات وحدها)."""
        return 0.0

    def _auto_edit(self, it):
        """عاد السطر إلى الإدخال لتصحيحه — بما كُتب فيه: أجره أو وزنه.
        يعيد الخانة التي يقف عليها المؤشر."""
        self._auto_by = "wage" if it.get("auto_w") else "weight"
        if it.get("auto_w"):
            self._wage18 = self._auto_wage
            self.e_rate.blockSignals(True)
            self.e_rate.setValue(kv.rate(self._auto_wage, self._k()))
            self.e_rate.blockSignals(False)
        self._auto_fill()
        return self.e_rate if self._auto_by == "wage" else self.e_reg

    # ══════════ الإجمالي ← الأسطر ══════════
    def _auto_groups(self, gold):
        """بيع الأطقم والإيطالي يصدر فاتورتين (وضع «فصل» 0010 · 00010) —
        فضريبة كلٍّ تُقرَّب وحدها. None إن كانت فاتورةً واحدة (والمشتريات
        فاتورةٌ واحدة دائماً)."""
        if self.PURCHASE or self._plain() or self._free() or \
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
        key = self.W18
        gold = [it for it in self.items if not it.get("amount")]
        short = self._auto_follow()
        fixed = sum(float(it.get("amount") or 0) for it in self.items
                    if it.get("amount"))
        lines = []
        for it in gold:
            # الوزن بمنازل الترحيل نفسها — فالحساب نفسه
            it[key] = round(float(it[key]), self._auto_digits(it.get("free")))
            lines.append((it[key], tx.gold_value(it[key], self._line_pricing(
                it.get("gold_price") or 0, it["karat"]))))
        res = tx.auto_split(self._auto_T, lines, fixed,
                            self._auto_groups(gold))
        if not res["why"] and any(float(it.get("gold_price") or 0) <= 0
                                  for it in gold):
            res["why"] = "اكتب سعر الجرام"
        if short and self._auto_T > 0:
            res["why"] = short
        for it, s in zip(gold, res["shares"]):
            it["wage18"] = tx.auto_wage18(s, it[key])
        self._auto_res = res
        return res

    def _auto_check(self):
        """قبل الترحيل: الإجمالي يغطي الذهب والأجور — أو ValueError."""
        if not self._auto_on():
            return
        why = self._apply_auto()["why"]
        if why:
            self._render()
            if why == NO_TOTAL:
                self.e_total.setFocus()
            raise ValueError(why)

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
        others = total - float(it[self.W18])
        w = round(net / (gp18 + self._auto_wage) - others,
                  self._auto_digits(it.get("free")))
        if w <= 0:
            return ("أوزان الأسطر الأخرى تستوعب الإجمالي كله بهذا الأجر — "
                    f"ارفع الإجمالي أو صحّح وزن أحدها أو احذف {it['wo_no']}")
        it[self.W18] = w
        return self._auto_over(it, w)

    def _auto_over(self, it, w):
        """هل يزيد الوزن المحسوب على الباقي في الخزنة؟ (المبيعات وحدها)."""
        return ""

    def _auto_totals(self):
        """بطاقتا الضريبة والإجمالي كما ستصدر الفاتورة (أو الفاتورتان:
        ضريبة كلٍّ وحدها)."""
        if self._auto_on():
            r = self._auto_res
            if r and self.items and not r["why"]:
                self.totals.put(r["vat"], r["total"])
            return
        # 5.12.119: وفي «حرة» كذلك — المعروض هو ما سيُرحَّل بالهللة
        keys = None if self.disc.value() else self._auto_groups(self.items)
        if keys:
            nets = {}
            for k, it in zip(keys, self.items):
                net = tk.item_calc(it, self.W18, self._line_pricing(
                    it.get("gold_price") or 0, it["karat"]), False)[2]
                nets[k] = round(nets.get(k, 0) + net, 2)
            vat = round(sum(tx.doc_vat(n) for n in nets.values()), 2)
            self.totals.put(vat, round(sum(nets.values()) + vat, 2))

    def _auto_note(self, bad):
        """سطر التوضيح في «تلقائية». True = كُتب هنا."""
        if not self._auto_on():
            return False
        if not self.items:
            self._auto_fill()
        else:
            self.hint.setText(
                self._auto_hint() if not bad or (self._auto_res or {}).get(
                    "why") else "⚠ " + " · ".join(bad))
        return True

    def _auto_hint(self):
        r = self._auto_res or {}
        if not self.items:
            return ""
        if r.get("why"):
            return "⚠ " + r["why"] + (
                f" — في «{'إجمالي الفاتورة' if self._plain() else 'الإجمالي شامل الضريبة'}»"
                " أعلى الشاشة" if r["why"] == NO_TOTAL else "")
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
