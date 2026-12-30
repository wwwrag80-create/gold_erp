# -*- coding: utf-8 -*-
"""فواتير البيع والمرتجعات — الضريبة اختيارية لكل فاتورة + QR للضريبية
فقط. الأجر مرتبط بكل باركود ويُستدعى ديناميكياً منه (وليس رقماً
موحّداً للفاتورة كلها)، مع إمكانية تعديله يدوياً لكل سطر. الرقم
التجميعي يُباع/يُرتجع بجزء من رصيده الوزني القائم بدل قطعة كاملة.
الطرف المقابل أي جهة تعامل (عميل/مورد/شريك) أو حساب داخلي."""
from models import numbering as _numbering
from datetime import datetime

import contextlib
import config
from models import accounts as _acc
from models.accounts import acc_id
from models.entities import get_entity
from models.inventory import add_scrap_move, adjust_bulk_wo
from models import stock_home
from services import gold_math, zatca
from services.accounting_engine import post_entry
from services.audit import log_action
from services import numfmt as _nf

# ══════════════════════════════════════════════════════════════════
#  «من أي حساب يخرج ذهب الفاتورة؟»
# ------------------------------------------------------------------
#  كان الجواب واحداً لا ثاني له: الذهب المشغول (1200). وهو الأغلب لا
#  الكل — يُباع من صندوق الكسر، ومن خزينة التصنيع، ومن حسابٍ يُنشئه
#  المصنع لبضاعةٍ بعينها. وحين لا يجد البائع حسابه اضطر أن يبيع من
#  المشغول ثم «يصحّح» بقيدٍ يدوي بعدها — قيدٌ يُنسى فيختلّ الصندوقان.
#
#  فصار الحساب **اختياراً في الفاتورة** يُحفظ معها: يظهر في كشفه،
#  ويعود عند تعديلها، ويُطبع عليها. والافتراضي كما كان تماماً، فلا
#  تتغيّر فاتورةٌ واحدة لمن لا يريد الخيار.
#
#  والمسموح: كل حسابٍ **قابل للترحيل** تحت مجموعة الذهب والمخازن
#  (1020). لا حساب عميلٍ ولا صندوق نقدٍ ولا مصروف — فالبيع يُخرج
#  بضاعةً من مخزنٍ لا من ذمّة. والقائمة والتحقق في `models.accounts`
#  لأن دفعة التوريد تسأل السؤال نفسه معكوساً: **إلى** أي حساب تدخل.
# ══════════════════════════════════════════════════════════════════
GOLD_GROUP = _acc.GOLD_GROUP     # الأصول المتداولة — الذهب والمخازن
DEFAULT_SOURCE = _acc.FINISHED_GOLD   # الذهب المشغول (بضاعة تامة)

# ══ 5.12.66: خصم فاتورة المبيعات والمرتجع — نقداً أو وزناً ══
# كخصم السند تماماً: النقدي على «خصم مسموح به نقداً» (5200) والوزن على
# «خصم مسموح به وزناً» (5300) — سطران في قيد الفاتورة نفسه يُنقصان ما على
# الطرف. والمرتجع صورةُ البيع: يُعيد الخصم بنسبته (يُنقص ما يُردّ للطرف).
DISC_CASH_ACC, DISC_GOLD_ACC = "5200", "5300"

# ══ 5.12.74: فاتورة المشتريات ومرتجعها — صورة المبيعات والمرتجعات ══
# في الجدول نفسه بعمود `trade='purchase'`. و`kind` يبقى **اتجاه البضاعة**
# كما هو في كل النظام (السلسلة · الخزنة · الرقم التجميعي · صندوق الكسر):
#   فاتورة المشتريات  ← kind='sale_return': تدخل الأطقم، والمورد دائن
#   مرتجع المشتريات   ← kind='sale':        تخرج الأطقم، والمورد مدين
# والفرق في القيد وحده: «مشتريات الأطقم» 5560 ومردوداتها 5565 بدل
# الإيرادات، والمقابل الوزني 5549، وضريبة **المدخلات** 1900 بدل المخرجات.
SALE, PURCHASE = "sale", "purchase"
PURCHASES_ACC, PURCHASE_RETURNS_ACC = "5560", "5565"
PURCHASE_OFFSET = "5549"         # الذهب المستلم للمخزون (مقابل الوزن)
VAT_IN_ACC = "1900"              # ضريبة القيمة المضافة — المدخلات
# خصم المورد: النقدي «خصم مكتسب من الموردين» 4600 والوزن 4610
EARNED_CASH_ACC, EARNED_GOLD_ACC = "4600", "4610"
# الحرف الأول من رقم المستند: B فاتورة مشتريات · BR مرتجعها
_PREFIX = {(SALE, "sale"): "S", (SALE, "sale_return"): "R",
           (PURCHASE, "sale_return"): "B", (PURCHASE, "sale"): "BR"}
KIND_LABELS = {"sale": "فاتورة بيع", "sale_return": "مرتجع بيع",
               "purchase": "فاتورة مشتريات",
               "purchase_return": "مرتجع مشتريات"}


def trade_of(inv):
    """'purchase' لفاتورة المشتريات ومرتجعها — وإلا 'sale'."""
    try:
        keys = inv.keys() if hasattr(inv, "keys") else ()
        t = inv["trade"] if "trade" in keys else None
    except Exception:
        t = None
    return PURCHASE if (t or "") == PURCHASE else SALE


def doc_kind(kind, trade=SALE):
    """نوع المستند كما يقرؤه المستخدم: sale · sale_return · purchase ·
    purchase_return (`kind` في الجدول اتجاه البضاعة لا اسم المستند)."""
    if (trade or SALE) == PURCHASE:
        return "purchase" if kind == "sale_return" else "purchase_return"
    return kind


def kind_label(kind, trade=SALE):
    return KIND_LABELS.get(doc_kind(kind, trade), kind)


def move_word(kind, trade=SALE, sale="بيع", ret="مرتجع"):
    """كلمة الحركة القصيرة في سجلّ الطقم وسلسلته: «بيع/مرتجع» للمبيعات،
    و«مشتريات/مرتجع مشتريات» لما جاء من شاشة المشتريات (5.12.74)."""
    if (trade or SALE) == PURCHASE:
        return "مشتريات" if kind == "sale_return" else "مرتجع مشتريات"
    return sale if kind == "sale" else ret


def _need_supplier_vat(ent):
    """ضريبة المدخلات لا تُخصم إلا بفاتورةٍ ضريبية من مورّدٍ مسجّل — فلا
    تُحتسب على فاتورة مشتريات من جهةٍ بلا رقمٍ ضريبي (5.12.74)."""
    keys = ent.keys() if hasattr(ent, "keys") else ()
    vn = (ent["vat_number"] if "vat_number" in keys else "") or ""
    if not str(vn).strip():
        raise ValueError(
            f"«{ent['name']}» بلا رقمٍ ضريبي — ضريبة المدخلات لا تُخصم إلا "
            "بفاتورةٍ ضريبية من مورّدٍ مسجّل.\n\nأضف رقمه الضريبي في بطاقة "
            "الجهة، أو احفظ الفاتورة بلا ضريبة.")


def inv_label(inv):
    """اسم المستند لفاتورةٍ من الجدول."""
    return kind_label(inv["kind"], trade_of(inv))


def ensure_discount_columns(conn):
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(invoices)")}
    for c in ("disc_cash", "disc_gold"):
        if c not in cols:
            conn.execute(f"ALTER TABLE invoices ADD COLUMN {c}"
                         " REAL NOT NULL DEFAULT 0")


def norm_discount(discount):
    """(نقد، وزن) من {"cash": …, "gold": …} — موجبان ومقرّبان، وإلا خطأ."""
    if not discount:
        return 0.0, 0.0
    try:
        dc = round(float(discount.get("cash") or 0), 2)
        dg = round(float(discount.get("gold") or 0), 3)
    except (TypeError, ValueError, AttributeError):
        raise ValueError("قيمة الخصم غير صحيحة")
    if dc < 0 or dg < 0:
        raise ValueError("الخصم لا يكون سالباً")
    return dc, dg


def _check_discount(dc, dg, grand, total_w, internal, vat_on, tax=False):
    if not (dc or dg):
        return
    if internal:
        raise ValueError("لا خصم في التحويل الداخلي")
    if tax:
        raise ValueError("الفاتورة الضريبية لها خصمها في شاشتها")
    if dc and vat_on:
        raise ValueError("الخصم النقدي يكون في فاتورةٍ بلا ضريبة — وللفاتورة"
                         " الضريبية خصمها في شاشة الضريبة")
    if dc > round(float(grand or 0), 2) + 0.005:
        raise ValueError(f"الخصم النقدي ({_nf.f2(dc)}) أكبر من إجمالي"
                         f" الأجور ({_nf.f2(grand)})")
    if dg > round(float(total_w or 0), 3) + 0.0005:
        raise ValueError(f"خصم الوزن ({_nf.f2(dg)}) أكبر من وزن الفاتورة"
                         f" ({_nf.f2(total_w)})")


def _discount_lines(conn, kind, party_acc, dc, dg, trade=SALE):
    """سطرا كل خصم: حسابه مدين وحساب الطرف دائن (والمرتجع عكسه).

    5.12.74 — المشتريات: خصم المورد يُنقص ما له علينا، فالمورد مدين
    و«خصم مكتسب» دائن (4600 نقداً · 4610 وزناً)، ومرتجع المشتريات عكسه.
    وهو اتجاه الخصم نفسه في البيع والمرتجع بحسب حركة البضاعة."""
    sale = kind == "sale"
    buy = (trade or SALE) == PURCHASE
    cash_acc = EARNED_CASH_ACC if buy else DISC_CASH_ACC
    gold_acc = EARNED_GOLD_ACC if buy else DISC_GOLD_ACC
    lines = []
    if dc:
        txt = (("ردّ خصم المورد النقدي بالمرتجع" if sale
                else "خصم نقدي من المورد") if buy else
               ("خصم نقدي" if sale else "ردّ الخصم النقدي بالمرتجع"))
        lines += [{"account_id": acc_id(conn, cash_acc),
                   ("cash_debit" if sale else "cash_credit"): dc,
                   "line_desc": txt},
                  {"account_id": party_acc,
                   ("cash_credit" if sale else "cash_debit"): dc,
                   "line_desc": txt}]
    if dg:
        txt = (("ردّ خصم وزن المورد بالمرتجع" if sale
                else "خصم وزن من المورد") if buy else
               ("خصم وزن" if sale else "ردّ خصم الوزن بالمرتجع"))
        lines += [{"account_id": acc_id(conn, gold_acc),
                   ("gold_debit" if sale else "gold_credit"): dg,
                   "line_desc": txt},
                  {"account_id": party_acc,
                   ("gold_credit" if sale else "gold_debit"): dg,
                   "line_desc": txt}]
    return lines


def discount_of(inv):
    """خصم الفاتورة بصيغة `discount=` — أو None — لنسخها كما هي (العكس ·
    التحويل · عكس النوع · تعديل البنود)."""
    dc, dg = invoice_discount(inv)
    return {"cash": dc, "gold": dg} if (dc or dg) else None


def invoice_discount(inv):
    """(نقد، وزن) خصم الفاتورة المحفوظ — صفران لفاتورةٍ قبل 5.12.66."""
    keys = inv.keys() if hasattr(inv, "keys") else ()
    return (round(float(inv["disc_cash"] or 0), 2) if "disc_cash" in keys
            else 0.0,
            round(float(inv["disc_gold"] or 0), 3) if "disc_gold" in keys
            else 0.0)


def source_accounts(conn):
    """الحسابات التي يجوز أن يخرج منها ذهب فاتورة."""
    return _acc.gold_accounts(conn)


def is_scrap_account(conn, account_id):
    """هل هذا الحساب صندوق الكسر؟ — فيلزم بيان العيار المخصوم منه."""
    return _acc.is_scrap_account(conn, account_id)


def resolve_source(conn, account_id=None):
    """يتحقق من حساب المصدر ويعيده — وبلا اختيارٍ يعيد الذهب المشغول."""
    return _acc.resolve_gold_account(conn, account_id, DEFAULT_SOURCE,
                                     verb="يخرج منه")


def _sync_scrap_moves(conn, invoice_id, source_id, karat, total_w18, kind):
    """يكتب حركة الكسر بعيارها لهذه الفاتورة — أو يمحوها.

    **لماذا**: حساب الكسر واحد يضمّ الأعيرة الأربعة (18·21·22·24)،
    والتفصيل بالعيار كله في `scrap_moves`. فبيعٌ من الكسر لا يُسجَّل
    فيه يُنقص الحساب ولا يُنقص أي صندوق — فيظهر في لوحة التحكم رصيدٌ
    بعيارٍ لا وجود له في الواقع.

    والكتابة **استبدالٌ لا إضافة**: تُمحى حركة هذه الفاتورة أولاً ثم
    تُكتب من جديد، فتعديلُ الفاتورة مرتين لا يخصم مرتين.
    """
    conn.execute("DELETE FROM scrap_moves WHERE ref_table='invoices'"
                 " AND ref_id=?", (invoice_id,))
    if not karat or not is_scrap_account(conn, source_id):
        return False
    k = int(karat)
    if k not in config.KARATS:
        raise ValueError(f"عيارٌ غير مدعوم لصندوق الكسر: {karat}")
    # الوزن المقيد مكافئ 18؛ وصندوق الكسر يُمسك بالوزن **الفعلي**
    # بعياره — فيُحوَّل إليه قبل الكتابة.
    actual = gold_math.from_base_karat(round(total_w18, 3), k)
    add_scrap_move(conn, k, -actual if kind == "sale" else actual,
                   "invoices", invoice_id)
    return True


def _where_is(conn, work_order_id):
    """أين ذهب هذا الطقم؟ — آخر فاتورةٍ حرّكته، برقمها وتاريخها وجهتها.

    رسالةُ رفضٍ تقول «ليس بالمخزون» وتسكت تترك المحاسب يفتّش. وهذه
    تدلّه على المستند الذي أخرجه فيقرّر في ثانية: يحذفه من تلك
    الفاتورة، أو يرتجعه، أو يترك الأمر.
    """
    try:
        from models import wo_moves
        last = wo_moves.last_move(conn, work_order_id)
        r = last and conn.execute(
            "SELECT i.*, COALESCE(e.name,'—') party"
            "  FROM invoices i LEFT JOIN entities e ON e.id=i.customer_id"
            " WHERE i.id=?", (last["id"],)).fetchone()
    except Exception:
        return ""
    if not r:
        return ""
    label = move_word(r["kind"], trade_of(r))
    return (f"\n\nآخر حركةٍ له: {label} بالفاتورة {r['invoice_no']} "
            f"بتاريخ {r['invoice_date']} — {r['party']}."
            f"\nاحذفه من تلك الفاتورة أو ارتجعه أولاً.")


# أطقم عمليةٍ مركّبة (مستند عكسٍ + مستندٌ جديد معاً، 5.2.4) تُفحص سلسلتها
# مرةً في آخر العملية لا بعد كل مستند: النقل والتعديل والدمج يمرّ في
# منتصفه بحالةٍ لا تصحّ وحدها (عكسُ مرتجعٍ بِيع طقمه لغيره قبل أن يُسجَّل
# مرتجعه الصحيح). والفحص النهائي في `models.operations._one_move`.
_CHAIN_RELAX = set()


@contextlib.contextmanager
def chain_checked_at_end(wo_ids):
    ids = {int(i) for i in wo_ids if i} - _CHAIN_RELAX
    _CHAIN_RELAX.update(ids)
    try:
        yield
    finally:
        _CHAIN_RELAX.difference_update(ids)


def _back_card(conn, wo_id):
    """5.12.133: الباركود الجديد كُتب في نافذتين (أو جهازين) معاً ثم أُزيل
    من إحداهما فطُويت بطاقته — والأخرى ترحّله الآن: تعود، أو تُؤخذ بطاقته
    القائمة إن أُدخل من جديد. كان الترحيل يُرفض «طقم غير موجود»."""
    from models import inventory as _inv
    wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                      (wo_id,)).fetchone()
    if not wo or not _inv.is_retired(wo):
        return None
    live = _inv.get_wo_by_no(conn, wo["work_order_no"])
    if live:
        return live
    _inv.revive_weight_stubs(conn, [wo_id], "system")
    return conn.execute("SELECT * FROM work_orders WHERE id=?",
                        (wo_id,)).fetchone()


def _fetch_cart_lines(conn, cart, kind, skip_ids=None, invoice_date=None,
                      trade=SALE):
    """يحلّ كل سطر من السلة إلى (صف الطقم، الوزن المطبَّق، أجر الجرام).
    cart: [{"work_order_id", "weight": None أو رقم للتجميعي (00010 · 0010),
            "wage_override": None أو رقم}]"""
    need_status = "in_stock" if kind == "sale" else "sold"
    out = []
    seen_single = set()
    for c in cart:
        if c.get("wage_only"):
            # ══ سطر أجرٍ فقط ══ بلا ذهب ولا مخزون: مبلغٌ يُحمَّل على
            # العميل في أجوره (ويُردّ في المرتجع) — يُشار به إلى الطقم
            # الخدمي «أجر» لأن البند يشير إلى طقمٍ دائماً.
            amt = round(float(c.get("amount") or 0), 2)
            if amt <= 0:
                raise ValueError("أدخل مبلغ الأجر لسطر «أجر فقط»")
            out.append({"wo": stock_home.service_wo(conn), "weight": 0.0,
                        "wage": 0.0, "amount": amt, "wage_only": True,
                        "item_id": c.get("item_id"), "karat": 0,
                        "acc": None,
                        "note": str(c.get("note") or "").strip()})
            continue
        wo = conn.execute("SELECT * FROM work_orders WHERE id=? AND is_deleted=0",
                          (c["work_order_id"],)).fetchone()
        if not wo and c.get("item_id"):
            # طقمٌ حُذف من القوائم (5.1.8) وهو سطرٌ قائم في هذه الفاتورة:
            # حذفه لا يمسّ فواتيره، فتبقى تُعدَّل كما كانت
            wo = conn.execute(
                "SELECT w.* FROM work_orders w JOIN invoice_items it"
                " ON it.work_order_id=w.id WHERE w.id=? AND it.id=?",
                (c["work_order_id"], c["item_id"])).fetchone()
        if not wo:
            wo = _back_card(conn, c["work_order_id"])
        if not wo:
            raise ValueError("طقم غير موجود")
        # الأجر صفر قيمة صحيحة — `or` كان يستبدله بأجر الطقم الأصلي
        _ov = c.get("wage_override")
        wage = wo["wage_per_gram"] if _ov is None or _ov == "" else float(_ov)
        if wo["is_bulk"]:
            weight = c.get("weight")
            if not weight or weight <= 0:
                raise ValueError(f"أدخل الوزن المطلوب من الرقم التجميعي {wo['work_order_no']}")
            # الرقم التجميعي رصيد وزني لا قطعة: يُسمح بتجاوز المتاح
            # فيصير سالباً — وهي حالة واقعية (بضاعة خرجت قبل تسجيل
            # توريدها). الرصيد السالب يظهر في الكشف فيُصحَّح لاحقاً،
            # والقيد المزدوج يبقى متوازناً على أي حال.
        else:
            # `skip_ids`: أطقم هذه الفاتورة نفسها عند تعديلها.
            # حالتها الحالية أثر **هذه** الفاتورة، فاشتراط الحالة
            # السابقة عليها يمنع تعديل الفاتورة التي غيّرتها أصلاً.
            # الحكم بسلسلة الحركة لا بالحالة المخزّنة (4.75): حالةٌ قديمة
            # بقيت بعد حذف فاتورة لا تمنع بيع ما تقول حركته إنه بالخزنة،
            # وبيعٌ بتاريخٍ قديم قبل مرتجعٍ لاحق يُرفض كبيع ما هو خارج
            from models import wo_moves as _wm
            # الوزن المُدخل صراحةً يُعتمد (4.82): أقلّ من الباقي في الخزنة
            # = بيعُ جزءٍ يبقى باقيه للبيع لاحقاً، وفي المرتجع = جزءٌ عاد.
            # والفارغ يُقترح له الباقي في الخزنة (بيع) أو الخارج (مرتجع).
            _w = c.get("weight")
            weight = (float(_w) if _w not in (None, "", 0)
                      else _wm.default_weight(conn, wo, kind))
            why = (None if wo["id"] in (skip_ids or ())
                   or wo["id"] in _CHAIN_RELAX
                   else _wm.refusal(conn, wo, kind, invoice_date, weight))
            if why:
                need = ("ليس بالمخزون" if need_status == "in_stock" else
                        # 5.12.133: المشتريات تُدخل ما ليس في الخزنة
                        "في الخزنة أصلاً — لا يُشترى ما هو فيها"
                        if trade == PURCHASE else "ليس مباعاً")
                if why != "none-left":
                    # فيه وزنٌ لكن المكتوب أكبر منه، أو التاريخ يسبق
                    # حركةً قائمة — السبب بعينه (4.85)
                    raise ValueError(why)
                # الرفض وحده لا يكفي: «ليس بالمخزون» تترك المستخدم
                # يبحث. فيُدلّ على **أين ذهب** ليقرّر — يحذفه من تلك
                # الفاتورة أو يرتجعه أو يتركه.
                raise ValueError(
                    f"الطقم {wo['work_order_no']} {need}"
                    + _where_is(conn, wo["id"]))
        # ══ الطقم المفرد لا يتكرّر في فاتورة ══
        # قطعةٌ واحدة تخرج مرة: سطران لها في فاتورةٍ واحدة يعني أن
        # العميل حوسب على أجرتها مرتين ووزنها خرج مرتين من المخزون،
        # وهو خللٌ صامت لا يظهر إلا في جردٍ لاحق. والرقم التجميعي
        # مستثنى: هو **رصيدٌ وزني** يُباع منه مراراً بطبيعته.
        if not wo["is_bulk"]:
            if wo["id"] in seen_single:
                raise ValueError(
                    f"الطقم {wo['work_order_no']} مكرّر في الفاتورة — "
                    "الطقم المفرد قطعةٌ واحدة لا تُباع مرتين في مستندٍ "
                    "واحد.\n\nاحذف السطر المكرّر، أو استعمل الرقم "
                    "التجميعي إن أردت بيع وزنٍ لا قطعة.")
            seen_single.add(wo["id"])
        # `item_id`: هويّة السطر في فاتورةٍ تُعدَّل. الرقم التجميعي
        # **رصيد وزني لا قطعة**، فيتكرّر في الفاتورة الواحدة بأسطرٍ
        # مستقلة — ولا يميّزها إلا هذا. (تفصيله في `update_invoice`.)
        out.append({"wo": wo, "weight": round(weight, 3), "wage": wage,
                    "item_id": c.get("item_id"),
                    # 5.0: الماس للعرض — لا يدخل الوزن ولا الأجر ولا القيد
                    "diamond": _cart_diamond(c, wo, weight),
                    "diamond_given": c.get("diamond") not in (None, ""),
                    # عيار الإدخال: وصفٌ لا حساب — الوزن والأجر
                    # وصلا هنا بمكافئ 18 على أي حال.
                    "karat": int(c.get("karat") or 0),
                    # بيت الطقم: منه يخرج وإليه يعود (stock_home) —
                    # والرقم التجميعي من حساب الإيطالي (5.2.0)
                    # والشراء يدخل الحساب المختار في فاتورته (5.12.145)
                    "acc": (None if trade == PURCHASE
                            and kind == "sale_return"
                            and stock_home.bought_into(conn, wo)
                            else stock_home.line_account(conn, wo)),
                    "note": str(c.get("note") or "").strip(),
                    # 5.5: الفاتورة الضريبية بالأطقم — سعر الطقم وعدد قطعه
                    # وسطر الأصل في الإشعار الدائن (يُتجاهل في غيرها)
                    "piece_price": c.get("piece_price"),
                    # 5.12.106: وعدد السطر في الفاتورة العادية — للعرض والطباعة،
                    # لا يدخل الوزن ولا الأجر ولا القيد
                    "pieces": int(c.get("pieces") or 0),
                    "pieces_given": c.get("pieces") not in (None, ""),
                    # 5.12.116: مكوّنات السطر كما كُتبت — للعرض والطباعة
                    "parts": c.get("parts"),
                    "src_item_id": c.get("src_item_id"),
                    "gold_price": c.get("gold_price")})
    return out


def _cart_diamond(c, wo, weight18):
    """ماس السطر: المكتوب في الشاشة إن مُرِّر، وإلا ماس بطاقة الطقم
    بنسبة الوزن المباع منه (بيع جزءٍ يحمل جزءاً من ماسه)."""
    if wo["is_bulk"]:
        return 0.0
    d = c.get("diamond")
    if d not in (None, ""):
        try:
            return round(max(0.0, float(d)), 3)
        except (TypeError, ValueError):
            return 0.0
    card = float((wo["diamond_weight"] if "diamond_weight" in wo.keys()
                  else 0) or 0)
    full = float(wo["registered_weight"] or 0)
    f = min(1.0, float(weight18 or 0) / full) if full > 0.001 else 1.0
    return round(card * f, 3)


def _line_wages(li, internal):
    """أجور السطر: مبلغه إن كان «أجراً فقط»، وإلا الأجر × الوزن."""
    if internal:
        return 0.0
    if li.get("wage_only"):
        return round(float(li["amount"]), 2)
    return gold_math.total_wages(li["wage"], li["weight"])


def _acc_weights(lines_info, src_id):
    """أوزان الفاتورة موزّعةً على حسابات مخازنها — بترتيب ظهورها."""
    out = {}
    for li in lines_info:
        if li.get("wage_only"):
            continue
        a = int(li.get("acc") or src_id)
        out[a] = round(out.get(a, 0.0) + float(li["weight"] or 0), 3)
    return [(a, w) for a, w in out.items() if abs(w) > 1e-9]


def _scrap_acc(conn, acc_weights, src_id):
    for a, _w in acc_weights:
        if is_scrap_account(conn, a):
            return a
    return src_id


def _scrap_weight(conn, acc_weights):
    return round(sum(w for a, w in acc_weights
                     if is_scrap_account(conn, a)), 3)


def _scrap_karat(conn, lines_info, given):
    """عيار ما خرج من صندوق الكسر: المختار في الفاتورة، وإلا عيار
    الدفعة التي ورّدت الطقم إلى الصندوق."""
    if given:
        return int(given)
    from models.inventory import batch_dest_karat
    for li in lines_info:
        a = li.get("acc")
        if a and is_scrap_account(conn, a) and li["wo"]["entry_id"]:
            k = batch_dest_karat(conn, li["wo"]["entry_id"])
            if k:
                return int(k)
    return 0


# 5.8.2: الفاتورة الضريبية بالأطقم (شاشة المبيعات الضريبية) تُقيَّد في
# حسابين يُتابَع كشفهما: «المبيعات الضريبية» ومرتجعها «مردودات المبيعات
# الضريبية» — الوزن ذهباً والأجور ريالاً في سطرٍ واحد مقابل العميل
TAX_SALES, TAX_SALES_RETURNS = "4130", "4930"


def _purchase_lines(conn, kind, ent, acc_weights, wages, vat, grand,
                    apply_vat, nm):
    """5.12.74: قيد فاتورة المشتريات (`kind='sale_return'`: تدخل الأطقم)
    ومرتجعها (`kind='sale'`: تخرج) — صورة قيد البيع والمرتجع:

      المشتريات:  من حـ/ مشتريات الأطقم 5560 (الوزن والأجور)
                  من حـ/ المخزن (الوزن يدخل)      إلى حـ/ المقابل 5549 (الوزن)
                  من حـ/ ضريبة المدخلات 1900      إلى حـ/ المورد (الوزن + الأجور والضريبة)
      المرتجع:    عكسه — مردودات مشتريات الأطقم 5565 دائنة
    """
    total_w = round(sum(w for _a, w in acc_weights), 3)
    ent_acc = ent["account_id"]
    vat_word = "" if apply_vat else " (غير ضريبية)"
    if kind == "sale_return":
        desc = f"فاتورة مشتريات{vat_word} — {ent['name']}"
        party_desc = ("دائنية ذهب + أجور" + (" وضريبة" if apply_vat
                                             else ""))
        lines = [{"account_id": acc_id(conn, PURCHASES_ACC),
                  "gold_debit": total_w, "cash_debit": wages,
                  "line_desc": party_desc}]
        lines += [{"account_id": a, "gold_debit": w,
                   "line_desc": f"دخول الذهب إلى {nm(a)}"}
                  for a, w in acc_weights]
        lines.append({"account_id": acc_id(conn, PURCHASE_OFFSET),
                      "gold_credit": total_w,
                      "line_desc": "الذهب المستلم للمخزون"})
        if vat:
            lines.append({"account_id": acc_id(conn, VAT_IN_ACC),
                          "cash_debit": vat,
                          "line_desc": "ضريبة المدخلات على المشتريات"})
        lines.append({"account_id": ent_acc, "gold_credit": total_w,
                      "cash_credit": grand, "line_desc": party_desc})
    else:
        desc = f"مرتجع مشتريات{vat_word} — {ent['name']}"
        party_desc = "عكس دائنية الذهب والأجور"
        lines = [{"account_id": ent_acc, "gold_debit": total_w,
                  "cash_debit": grand, "line_desc": party_desc},
                 {"account_id": acc_id(conn, PURCHASE_RETURNS_ACC),
                  "gold_credit": total_w, "cash_credit": wages,
                  "line_desc": party_desc},
                 {"account_id": acc_id(conn, PURCHASE_OFFSET),
                  "gold_debit": total_w,
                  "line_desc": "عكس الذهب المستلم للمخزون"}]
        lines += [{"account_id": a, "gold_credit": w,
                   "line_desc": f"خروج الذهب من {nm(a)}"}
                  for a, w in acc_weights]
        if vat:
            lines.append({"account_id": acc_id(conn, VAT_IN_ACC),
                          "cash_credit": vat,
                          "line_desc": "عكس ضريبة المدخلات بالمرتجع"})
    return desc, lines


def _entry_lines(conn, kind, internal, ent, acc_weights, wages, vat, grand,
                 apply_vat, gold_value=0.0, riyal=False, tax_rev=False,
                 trade=SALE):
    """أسطر قيد الفاتورة — المرجع الواحد للإنشاء والتعديل.

    الذهب يخرج من **حساب كل طقم** (أو يعود إليه)، فقد تحمل الفاتورة
    الواحدة سطراً لكل مخزن. والأسطر الصفرية تُحذف: فاتورة «أجر فقط»
    لا سطر ذهبٍ فيها.
    """
    total_w = round(sum(w for _a, w in acc_weights), 3)
    ent_acc = ent["account_id"]

    def _nm(a):
        r = conn.execute("SELECT name FROM accounts WHERE id=?",
                         (a,)).fetchone()
        return r["name"] if r else str(a)

    if (trade or SALE) == PURCHASE:
        if internal:
            raise ValueError("المشتريات لا تكون من جهةٍ داخلية — التحويل"
                             " الداخلي من شاشة المبيعات والمرتجعات")
        desc, lines = _purchase_lines(conn, kind, ent, acc_weights, wages,
                                      vat, grand, apply_vat, _nm)
    elif internal:
        if kind == "sale":
            desc = f"تحويل داخلي (إعادة تشغيل) — إلى {ent['name']}"
            lines = [{"account_id": ent_acc, "gold_debit": total_w,
                      "line_desc": "استلام طقم لإعادة التشغيل"}]
            lines += [{"account_id": a, "gold_credit": w,
                       "line_desc": f"خروج الذهب من {_nm(a)}"}
                      for a, w in acc_weights]
        else:
            desc = f"عكس تحويل داخلي — من {ent['name']}"
            lines = [{"account_id": a, "gold_debit": w,
                      "line_desc": f"عودة الذهب إلى {_nm(a)}"}
                     for a, w in acc_weights]
            lines.append({"account_id": ent_acc, "gold_credit": total_w,
                          "line_desc": "إعادة الطقم من خزينة التصنيع"})
    elif kind == "sale":
        desc = ("فاتورة بيع" + ("" if apply_vat else " (غير ضريبية)")
                + f" — {ent['name']}")
        # الإيراد وزناً وأجوراً: الذهب بوزنه في «إيرادات مبيعات ذهب»
        # 4110، ويقابله «الذهب المسلَّم من المخزون» 4950 بالوزن نفسه —
        # فصافي الذهب من البيع صفر (يُباع بوزنه) وربح المصنع أجوره 4120.
        # 5.5 — الفاتورة بالريال كاملاً (سعر جرام أو سعر طقم): لا ذهب على
        # العميل؛ الذهب يُسلَّم وزناً إلى مركز التسكير 6100 وقيمته بالريال
        # تقابله فيه — بيعٌ وتسكيرٌ فوري في قيدٍ واحد.
        if riyal:
            party_desc = "قيمة ذهب + أجور + ضريبة (بالريال)"
            lines = [
                {"account_id": ent_acc, "cash_debit": grand,
                 "line_desc": party_desc},
                {"account_id": acc_id(conn, "6100"), "gold_debit": total_w,
                 "line_desc": "ذهبٌ بيع بالريال — تسكيرٌ فوري (الوزن)"},
                {"account_id": acc_id(conn, "6100"), "cash_credit": gold_value,
                 "line_desc": "ذهبٌ بيع بالريال — تسكيرٌ فوري (القيمة)"},
            ]
        else:
            party_desc = ("مديونية ذهب + أجور"
                          + (" وضريبة" if apply_vat else ""))
            lines = [
                {"account_id": ent_acc, "gold_debit": total_w,
                 "cash_debit": grand, "line_desc": party_desc}]
        if tax_rev:
            # سطرٌ واحد بالوزن والأجور وبيانه بيانُ سطر العميل — فيظهر في
            # كشف «المبيعات الضريبية» صفاً لكل فاتورة مقابل اسم العميل
            lines.append({"account_id": acc_id(conn, TAX_SALES),
                          "gold_credit": total_w, "cash_credit": wages,
                          "line_desc": party_desc})
        else:
            lines += [
                {"account_id": acc_id(conn, "4110"), "gold_credit": total_w,
                 "line_desc": "إيراد مبيعات ذهب (وزناً)"},
                {"account_id": acc_id(conn, "4120"), "cash_credit": wages,
                 "line_desc": "إيراد مبيعات أجور"}]
        lines.append({"account_id": acc_id(conn, "4950"),
                      "gold_debit": total_w,
                      "line_desc": "الذهب المسلَّم من المخزون"})
        lines += [{"account_id": a, "gold_credit": w,
                   "line_desc": f"خروج الذهب من {_nm(a)}"}
                  for a, w in acc_weights]
        if vat:
            lines.append({"account_id": acc_id(conn, "2100"),
                          "cash_credit": vat})
    else:
        desc = ("مرتجع بيع" + ("" if apply_vat else " (غير ضريبي)")
                + f" — {ent['name']}")
        # المرتجع: عكس البيع — مردودات الذهب وزناً 4910 والأجور 4920،
        # ويعود كل طقمٍ إلى حسابه فيُعكس «الذهب المسلَّم» 4950
        party_desc = ("ردّ قيمة الذهب والأجور والضريبة" if riyal
                      else "عكس مديونية الذهب والأجور")
        if tax_rev:
            # 5.8.2: «مردودات المبيعات الضريبية» سطرٌ واحد مقابل العميل
            lines = [{"account_id": acc_id(conn, TAX_SALES_RETURNS),
                      "gold_debit": total_w, "cash_debit": wages,
                      "line_desc": party_desc}]
        else:
            lines = [
                {"account_id": acc_id(conn, "4910"), "gold_debit": total_w,
                 "line_desc": "مردودات مبيعات ذهب (وزناً)"},
                {"account_id": acc_id(conn, "4920"), "cash_debit": wages,
                 "line_desc": "مردودات مبيعات أجور"},
            ]
        lines += [{"account_id": a, "gold_debit": w,
                   "line_desc": f"عودة الذهب إلى {_nm(a)}"}
                  for a, w in acc_weights]
        lines.append({"account_id": acc_id(conn, "4950"),
                      "gold_credit": total_w,
                      "line_desc": "عودة الذهب إلى المخزون"})
        if vat:
            lines.append({"account_id": acc_id(conn, "2100"),
                          "cash_debit": vat})
        if riyal:
            # 5.5: مرتجع فاتورةٍ بالريال — يعود الذهب من مركز التسكير
            # بقيمته، ويُردّ للعميل المبلغ كله بالريال
            lines.append({"account_id": acc_id(conn, "6100"),
                          "gold_credit": total_w,
                          "line_desc": "ذهبٌ عاد بالريال — عكس التسكير (الوزن)"})
            lines.append({"account_id": acc_id(conn, "6100"),
                          "cash_debit": gold_value,
                          "line_desc": "ذهبٌ عاد بالريال — عكس التسكير (القيمة)"})
            lines.append({"account_id": ent_acc, "cash_credit": grand,
                          "line_desc": party_desc})
        else:
            lines.append({"account_id": ent_acc, "gold_credit": total_w,
                          "cash_credit": grand,
                          "line_desc": party_desc})
    keys = ("gold_debit", "gold_credit", "cash_debit", "cash_credit")
    lines = [l for l in lines
             if any(abs(float(l.get(k) or 0)) > 1e-9 for k in keys)]
    return desc, lines


def _invoice_acc_weights(conn, invoice_id, src):
    return [(int(r["a"]), round(float(r["w"] or 0), 3)) for r in conn.execute(
        "SELECT COALESCE(it.stock_account_id, ?) a,"
        " SUM(it.registered_weight) w FROM invoice_items it"
        " JOIN work_orders wo ON wo.id=it.work_order_id"
        " WHERE it.invoice_id=? AND COALESCE(wo.is_service,0)=0"
        " GROUP BY 1 ORDER BY MIN(it.id)", (src, invoice_id))
        if abs(float(r["w"] or 0)) > 1e-9]


def _rebuild_invoice_entry(conn, invoice_id):
    """يعيد كتابة أسطر قيد الفاتورة من بنودها — بعد تعديلها في مكانها.

    القيد نفسه (رقمه وتاريخه ومستنده) يبقى؛ وأسطره تُبنى بالقاعدة
    نفسها التي أنشأته، فتطابق الفاتورة دائماً: ذهب كل طقمٍ على حسابه،
    والأجور وأسطر الأجر فقط، والضريبة.
    """
    from models import tax_invoices as _txg
    _txg.guard(conn, invoice_id, "تعديل")
    inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                       (invoice_id,)).fetchone()
    entry_id = inv["entry_id"]
    if not entry_id:
        raise ValueError("الفاتورة بلا قيد محاسبي — تعذّر التعديل")
    ent = get_entity(conn, inv["customer_id"])
    internal = ent["entity_type"] == "internal"
    src = inv["source_account_id"] or acc_id(conn, DEFAULT_SOURCE)
    acc_w = {}
    for r in conn.execute(
            "SELECT COALESCE(it.stock_account_id, ?) a,"
            " SUM(it.registered_weight) w FROM invoice_items it"
            " JOIN work_orders wo ON wo.id=it.work_order_id"
            " WHERE it.invoice_id=? AND COALESCE(wo.is_service,0)=0"
            " GROUP BY 1 ORDER BY MIN(it.id)", (src, invoice_id)):
        if abs(float(r["w"] or 0)) > 1e-9:
            acc_w[int(r["a"])] = round(float(r["w"]), 3)
    wages = 0.0 if internal else round(float(inv["total_wages"] or 0), 2)
    vat = 0.0 if internal else round(float(inv["vat_amount"] or 0), 2)
    grand = round(wages + vat, 2)
    _desc, lines = _entry_lines(conn, inv["kind"], internal, ent,
                                list(acc_w.items()), wages, vat, grand,
                                bool(inv["vat_applied"]),
                                trade=trade_of(inv))
    # 5.12.66: خصم الفاتورة يُعاد معها — ويُتحقَّق أنه لا يزيد عنها بعد التعديل
    _dc, _dg = invoice_discount(inv)
    if _dc or _dg:
        _check_discount(_dc, _dg, grand, round(sum(acc_w.values()), 3),
                        internal, bool(inv["vat_applied"]))
        lines += _discount_lines(conn, inv["kind"], ent["account_id"],
                                 _dc, _dg, trade=trade_of(inv))
    # وصف القيد يحمل اسم الطرف — يتبعه إن تبدّل الطرف في التعديل
    conn.execute("UPDATE journal_entries SET description=? WHERE id=?",
                 (f"{_desc} — {inv['invoice_no'] or ''}", entry_id))
    if not lines:
        raise ValueError("الفاتورة بلا قيمة بعد التعديل — احذفها بدل"
                         " تعديلها")
    from services.accounting_engine import balance_rounding, validate_lines
    validate_lines(lines)
    lines = balance_rounding(conn, lines)        # 5.11.18: يتزن تماماً
    conn.execute("DELETE FROM journal_lines WHERE entry_id=?", (entry_id,))
    for l in lines:
        conn.execute(
            "INSERT INTO journal_lines(entry_id,account_id,gold_debit,"
            "gold_credit,cash_debit,cash_credit,line_desc)"
            " VALUES(?,?,?,?,?,?,?)",
            (entry_id, l["account_id"], round(float(l.get("gold_debit") or 0), 3),
             round(float(l.get("gold_credit") or 0), 3),
             round(float(l.get("cash_debit") or 0), 2),
             round(float(l.get("cash_credit") or 0), 2),
             l.get("line_desc", "")))
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass
    return list(acc_w.items())


def _verify_posted(conn, invoice_id, entry_id):
    """يتحقق أن الفاتورة وقيدها كُتبا فعلاً قبل إنهاء المعاملة.

    لو فشل الترحيل صامتاً لأي سبب يُرفع خطأ فوراً فتتراجع المعاملة
    بالكامل — فلا تبقى فاتورة أو حركة طقم بلا قيد مالي.
    """
    if not entry_id:
        raise RuntimeError("فشل ترحيل القيد المالي للفاتورة")
    ok = conn.execute(
        "SELECT COUNT(*) c FROM journal_lines WHERE entry_id=?",
        (entry_id,)).fetchone()["c"]
    if ok < 2:
        raise RuntimeError(
            f"القيد {entry_id} غير مكتمل ({ok} سطر) — أُلغيت العملية")
    inv = conn.execute(
        "SELECT entry_id FROM invoices WHERE id=?", (invoice_id,)).fetchone()
    if not inv:
        raise RuntimeError("لم تُحفظ الفاتورة — أُلغيت العملية")


def _sync_wo_weight(conn, wo, new_reg, username,
                    why="اعتماد وزن عائد بالمرتجع", parts=None):
    """يعتمد وزناً جديداً لبطاقة الطقم — بالنسبة نفسها لمكوّناته.

    الوزن المقيد مشتقّ من الذهب والفصوص والأحجار ونسبة الخصم؛ فتغييره
    وحده يجعل البطاقة غير متسقة. نضبط المكوّنات بنفس النسبة فيبقى
    التفصيل موافقاً للإجمالي. و`parts` (5.12.116): مكوّناتٌ كُتبت في السطر
    ومجموعها هو الوزن الجديد — تُكتب كما هي لا بالنسبة.
    """
    old = float(wo["registered_weight"] or 0)
    if abs(old) < 1e-9:
        return False
    k = float(new_reg) / old
    p = {x: float((parts or {}).get(x) or 0) for x in PART_KEYS}
    if p["gold"] > 0 and abs(p["gold"] + p["small"] + p["after"]
                             - float(new_reg)) < 0.011:
        g, sm, bg, af = (p[x] for x in PART_KEYS)
        rate = 1.0 - af / bg if bg > 0 else float(wo["discount_rate"] or 0)
        new = (g, sm, bg, af, g + sm + bg, g + sm + bg, sm + bg)
    else:
        rate = float(wo["discount_rate"] or 0)
        new = tuple(float(wo[c] or 0) * k for c in (
            "gold_weight", "small_stones", "big_stones",
            "stones_after_discount", "standing_gold", "gross_weight",
            "stones_weight"))
    conn.execute(
        "UPDATE work_orders SET registered_weight=?, gold_weight=?,"
        " small_stones=?, big_stones=?, stones_after_discount=?,"
        " standing_gold=?, gross_weight=?, stones_weight=?,"
        " discount_rate=? WHERE id=?",
        (round(new_reg, 3), *(round(x, 3) for x in new), rate, wo["id"]))
    log_action(conn, username, "update", "work_orders", wo["id"],
               f"{why}: {_nf.f2(old, sep=False)} ← {_nf.f2(new_reg, sep=False)} جم")
    return True


def _numeric_keep_weight(conn, wo, weight, username, trade=SALE,
                         parts=None):
    """5.12.100 — الخزنة بالأرقام («محلات» و«عميل»): الطقم الداخل الخزنة
    (شراءً أو مرتجعاً) يحفظ وزنه على بطاقته فيُقترح عند بيعه — بلا قيد:
    الحساب تأثّر بوزن الفاتورة نفسها."""
    from models import wo_moves as _wm
    if not _wm.numeric() or wo["is_bulk"]:
        return False
    w = round(float(weight or 0), 3)
    if w <= _wm.EPS or abs(w - float(wo["registered_weight"] or 0)) < 0.0005:
        return False
    return _sync_wo_weight(conn, wo, w, username,
                           "وزن الشراء" if trade == PURCHASE
                           else "وزن المرتجع", parts=parts)


def _born_weight(conn, wo_id, invoice_id, li, username, trade=SALE):
    """5.12.133 — طقمٌ جديد وُلدت بطاقته من سطر هذه الفاتورة: وزنه ومكوّناته
    ما رُحّل به لا ما كُتب أول مرة ثم صُحّح (`wo_moves.opens_with`)."""
    from models import wo_moves as _wm
    wo = conn.execute("SELECT * FROM work_orders WHERE id=?",
                      (wo_id,)).fetchone()
    w = round(float(li["weight"] or 0), 3)
    if not wo or w <= _wm.EPS or not _wm.opens_with(conn, wo, invoice_id):
        return False
    p = li.get("parts") or None
    same = abs(w - float(wo["registered_weight"] or 0)) < 0.0005
    if same and (not p or all(
            abs(float(p.get(k) or 0) - float(wo[c] or 0)) < 0.0005
            for k, c in (("gold", "gold_weight"), ("small", "small_stones"),
                         ("big", "big_stones")))):
        return False
    if same and abs(float(p.get("gold") or 0) + float(p.get("small") or 0)
                    + float(p.get("after") or 0) - w) >= 0.011:
        return False                 # مكوّناتٌ لا تساوي الوزن: لا تُكتب
    return _sync_wo_weight(conn, wo, w, username,
                           "وزن الشراء" if trade == PURCHASE
                           else "وزن المرتجع", parts=p)


def _save(conn, kind, entity_id, cart, invoice_date, username, apply_vat,
         description="", qr_enabled=False, source_account_id=None,
         scrap_karat=None, tax=None, discount=None, trade=SALE):
    # 5.5: `tax` ← فاتورة ضريبية بالأطقم (طريقة التسعير وسعر الجرام ومرجع
    # الإشعار) — انظر `models.tax_invoices`. بدونه كل شيءٍ كما كان.
    from models import tax_invoices as _tx
    tx = _tx.norm(tax)
    if tx:
        _tx.ensure_schema(conn)
    ent = get_entity(conn, entity_id)
    if not ent:
        raise ValueError("اختر الطرف المقابل")
    if not cart:
        raise ValueError("أضف طقماً واحداً على الأقل")
    trade = PURCHASE if trade == PURCHASE else SALE
    lines_info = _fetch_cart_lines(conn, cart, kind,
                                   invoice_date=invoice_date, trade=trade)
    internal = ent["entity_type"] == "internal"
    buy = trade == PURCHASE
    if buy:
        # 5.12.74: المشتريات من مورّدٍ أو أي جهة — لا تحويلٌ داخلي ولا
        # فاتورةٌ ضريبية بالأطقم (تلك لها شاشة «المشتريات الضريبية»)
        if internal:
            raise ValueError("المشتريات لا تكون من جهةٍ داخلية — التحويل"
                             " الداخلي من شاشة المبيعات والمرتجعات")
        if tx:
            raise ValueError("فاتورة المشتريات لا تُسعَّر بالريال هنا —"
                             " استعمل شاشة «المشتريات الضريبية»")
        if apply_vat:
            _need_supplier_vat(ent)
        qr_enabled = False
    if internal:
        apply_vat = False
        if any(li.get("wage_only") for li in lines_info):
            raise ValueError("سطر «أجر فقط» لا يصح في تحويلٍ داخلي —"
                             " لا أجور على خزينة التصنيع")

    item_gv = [0.0] * len(lines_info)
    gold_value = 0.0
    disc = 0.0
    # 5.12.83: الفاتورة «العادية» من شاشة المبيعات الضريبية — بطريقة
    # تسعيرها نفسها بلا ضريبة، وإيرادها في المبيعات العادية
    plain = bool(tx and tx.get("plain"))
    if tx:
        if internal:
            raise ValueError("الفاتورة الضريبية لا تكون لجهةٍ داخلية")
        # 5.12.88: «مبلغ فقط» في العادية مسموح — والضريبية بأطقمها وحدها
        if not plain and any(li.get("wage_only") for li in lines_info):
            raise ValueError("سطر «أجر فقط» لا يصح في الفاتورة الضريبية"
                             " بالأطقم")
        apply_vat = not plain
        amts = [_tx.line_amounts(li, tx, li["wo"]["work_order_no"])
                for li in lines_info]
        item_wages = [a[0] for a in amts]
        item_gv = [a[1] for a in amts]
        wages = round(sum(item_wages), 2)
        gold_value = round(sum(item_gv), 2)
        # 5.8.0: خصمٌ نقدي على المستند يُطرح من الوعاء قبل الضريبة
        from models import tax_free as _tf
        _tf.ensure_schema(conn)
        disc = _tf.check_discount(round(wages + gold_value, 2),
                                  tx.get("discount"))
        # الضريبة على صافي المستند كلّه (ذهبٌ + أجور − الخصم) مرةً واحدة
        vat = 0.0 if plain else _tx.doc_vat(round(wages + gold_value - disc,
                                                  2))
        grand = round(wages + gold_value - disc + vat, 2)
    elif internal:
        item_wages = [_line_wages(li, internal) for li in lines_info]
        wages = vat = grand = 0.0
    else:
        item_wages = [_line_wages(li, internal) for li in lines_info]
        wages = round(sum(item_wages), 2)
        vat = gold_math.wages_vat(wages) if apply_vat else 0.0
        grand = round(wages + vat, 2)
    # حساب العملية («من حساب»): يُتحقَّق منه قبل أي كتابة. يخرج منه
    # (أو يعود إليه) ما لا بيت له من الأطقم — الرقم التجميعي وما لم
    # يُعرف حسابه — وكل طقمٍ له بيتٌ يخرج من بيته هو.
    src_id = resolve_source(conn, source_account_id)
    src_name = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                            (src_id,)).fetchone()
    acc_weights = _acc_weights(lines_info, src_id)
    total_w = round(sum(w for _a, w in acc_weights), 3)
    riyal = bool(tx and tx["pricing"] in _tx.RIYAL)
    desc, lines = _entry_lines(conn, kind, internal, ent, acc_weights,
                               wages, vat, grand, apply_vat,
                               gold_value=gold_value, riyal=riyal,
                               tax_rev=bool(tx) and not internal
                               and not plain, trade=trade)
    # 5.12.66: خصم الفاتورة (نقداً أو وزناً)
    _dc, _dg = norm_discount(discount)
    if _dc or _dg:
        _check_discount(_dc, _dg, grand, total_w, internal, apply_vat,
                        tax=bool(tx))
        ensure_discount_columns(conn)
        lines += _discount_lines(conn, kind, ent["account_id"], _dc, _dg,
                                 trade=trade)
    if tx and disc:
        lines.append({"account_id": acc_id(conn, _tf.DISC_ALLOWED),
                      ("cash_debit" if kind == "sale" else "cash_credit"):
                      disc, "line_desc": "خصم نقدي على الفاتورة"
                      if kind == "sale" else "ردّ الخصم بنسبة المرتجع"})
    if plain:
        desc = (("فاتورة مبيعات عادية" if kind == "sale"
                 else "مرتجع مبيعات عادي")
                + f" ({_tx.PRICING_LABEL[tx['pricing']].split(' — ')[0]})"
                + f" — {ent['name']}")
    elif tx:
        desc = (("فاتورة ضريبية" if kind == "sale"
                 else "إشعار دائن — مرتجع مبيعات ضريبي")
                + f" ({_tx.PRICING_LABEL[tx['pricing']].split(' — ')[0]})"
                + f" — {ent['name']}")
    if internal:
        new_status, prefix = ("sold", "T") if kind == "sale" \
            else ("in_stock", "TR")
        qr_b64 = ""
    else:
        new_status = "sold" if kind == "sale" else "in_stock"
        prefix = _PREFIX[(trade, kind)]

    if buy:
        # فاتورة المورد ليست فاتورتنا: لا رمز QR للهيئة ولا مستند إلكتروني
        # (البائع هو من يصدرها) — وضريبتها مدخلاتٌ تُخصم في الإقرار
        qr_b64 = ""
    elif apply_vat and not internal:
        ts = f"{invoice_date}T{datetime.now():%H:%M:%S}"
        qr_b64 = zatca.build_tlv_base64(config.COMPANY_NAME,
                                        config.COMPANY_VAT_NUMBER, ts, grand, vat)
    elif not internal:
        qr_b64 = ""

    _scrap_w = _scrap_weight(conn, acc_weights)
    _karat = (_scrap_karat(conn, lines_info, scrap_karat)
              if _scrap_w > 0 or is_scrap_account(conn, src_id) else 0)
    cur = conn.execute(
        "INSERT INTO invoices(kind,customer_id,invoice_date,wage_per_gram,"
        "total_weight,total_wages,vat_amount,grand_total,qr_base64,vat_applied,"
        "qr_enabled,description,source_account_id,scrap_karat,created_by,"
        "trade) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (kind, entity_id, invoice_date, 0.0 if internal else
         (lines_info[0]["wage"] if lines_info else 0.0),
         total_w, wages, vat, grand, qr_b64, int(apply_vat),
         int(bool(qr_enabled)), description.strip(), src_id, _karat,
         username, trade))
    inv_id = cur.lastrowid
    if tx:
        conn.execute(
            "UPDATE invoices SET pricing=?, gold_price=?, price_karat=?,"
            " gold_value=?, ref_invoice_id=?, tax_reason=?, tax_subtype=?,"
            " buyer_name=?, buyer_phone=?, pay_mode=? WHERE id=?",
            (tx["pricing"], tx["gold_price"], tx["price_karat"], gold_value,
             tx.get("ref_invoice_id"), tx.get("reason") or "",
             tx.get("subtype") or "", tx.get("buyer_name") or "",
             tx.get("buyer_phone") or "", tx.get("pay_mode") or "", inv_id))
        if disc:
            conn.execute("UPDATE invoices SET discount=? WHERE id=?",
                         (disc, inv_id))
    if _dc or _dg:
        conn.execute("UPDATE invoices SET disc_cash=?, disc_gold=? WHERE id=?",
                     (_dc, _dg, inv_id))
    inv_no = _numbering.next_no(conn, prefix)
    entry_id = post_entry(conn, invoice_date, f"{desc} — {inv_no}", lines,
                          source_table="invoices", source_id=inv_id,
                          username=username, note=description, doc_no=inv_no)
    conn.execute("UPDATE invoices SET invoice_no=?, entry_id=? WHERE id=?",
                 (inv_no, entry_id, inv_id))

    for li, w, gv in zip(lines_info, item_wages, item_gv):
        wo = li["wo"]
        _icur = conn.execute(
            "INSERT INTO invoice_items(invoice_id,work_order_id,"
            "registered_weight,wage_per_gram,wages,karat,"
            "stock_account_id,line_note,diamond)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (inv_id, wo["id"], li["weight"], li["wage"], w,
             int(li.get("karat") or 0), li.get("acc"),
             li.get("note") or "", li.get("diamond") or 0.0))
        if tx:
            conn.execute(
                "UPDATE invoice_items SET gold_value=?, pieces=?,"
                " piece_price=?, src_item_id=?, gold_price=? WHERE id=?",
                (gv, int(li.get("pieces") or 0),
                 round(float(li.get("piece_price") or 0), 2)
                 if tx["pricing"] == "piece" else 0.0,
                 li.get("src_item_id"),
                 float(_tx.line_tx(li, tx).get("gold_price") or 0),
                 _icur.lastrowid))
        else:
            _set_pieces(conn, _icur.lastrowid, li, wo)
        _set_parts(conn, _icur.lastrowid, li, wo)
        if li.get("wage_only"):
            continue                 # أجرٌ فقط: لا مخزون يتحرّك
        if kind == "sale_return" and not wo["is_bulk"] and not li.get("acc"):
            # طقمٌ لا بيت له يعود إلى حساب المرتجع — فيصير بيته
            stock_home.bind(conn, wo["id"], src_id)
        if wo["is_bulk"]:
            delta = li["weight"] if kind == "sale_return" else -li["weight"]
            adjust_bulk_wo(conn, delta, username, wo_id=wo["id"])
        else:
            # 4.82: البطاقة لا تُمسّ — وزن الطقم في الخزنة يُشتقّ من سلسلة
            # حركته بأوزانها (`wo_moves.resync` بعد الحفظ): بيعُ جزءٍ يُبقي
            # باقيه، ومرتجعٌ بوزنٍ آخر يُدخل الخزنة ما عاد فعلاً.
            conn.execute("UPDATE work_orders SET status=? WHERE id=?",
                        (new_status, wo["id"]))
            if kind == "sale_return":
                _numeric_keep_weight(conn, wo, li["weight"], username, trade,
                                     li.get("parts"))
                _born_weight(conn, wo["id"], inv_id, li, username, trade)

    # صورة QR **خارج** المعاملة: بناؤها استيراد مكتبة وكتابة ملف،
    # وفعلهما داخل المعاملة يحبس قفل الكتابة ويجمّد الواجهة. النص
    # (TLV) وحده يُحفظ هنا، والصورة تُبنى عند عرضها أو طباعتها.
    qr_path = None
    # بيعٌ من صندوق الكسر: يُنقص الصندوق بعياره لا الحساب وحده
    _sync_scrap_moves(conn, inv_id, _scrap_acc(conn, acc_weights, src_id),
                      _karat, _scrap_w, kind)
    # تحقق صريح قبل إنهاء المعاملة: لا فاتورة بلا قيد مرحَّل فعلياً
    _verify_posted(conn, inv_id, entry_id)
    # ══ الفاتورة الإلكترونية (المرحلة الثانية) ══
    # داخل المعاملة نفسها: الفاتورة وقيدها ومستندها الإلكتروني يُحفظون
    # معاً أو لا يُحفظ شيء — فلا رقمٌ في سلسلة الهيئة لفاتورةٍ أُلغيت.
    # لا يفعل شيئاً ما لم يُفعَّل الربط (services/fatoora/ledger.py).
    from services.fatoora import ledger as _fatoora
    _edoc = None if buy else _fatoora.on_invoice_saved(conn, inv_id,
                                                       username)
    if _edoc:
        qr_b64 = _edoc["qr"]
    _resync_wos(conn, _invoice_wos(conn, inv_id), username)
    log_action(conn, username, "create", "invoices", inv_id,
              f"{inv_no} vat={int(apply_vat)}"
              + (f" — {kind_label(kind, trade)}" if buy else ""))
    return {"id": inv_id, "invoice_no": inv_no, "total_weight": total_w,
            "total_wages": wages, "vat": vat, "grand_total": grand,
            "gold_value": gold_value, "discount": disc,
            "disc_cash": _dc, "disc_gold": _dg,
            "pricing": tx["pricing"] if tx else "",
            "qr_base64": qr_b64, "qr_path": qr_path, "entry_id": entry_id,
            "vat_applied": bool(apply_vat), "internal": internal,
            "source_account_id": src_id,
            "source_name": f"{src_name['code']} — {src_name['name']}",
            "scrap_karat": _karat, "trade": trade, "kind": kind,
            "customer_name": ent["name"]}


# ══════════════════════════════════════════════════════════════════
#  فصل الإيطاليات عن الأطقم (5.2.0)
# ------------------------------------------------------------------
#  سلةٌ فيها أطقمٌ والرقمان التجميعيان (0010 · 00010) تُرحَّل **فاتورتين**:
#  فاتورة الأطقم تمسّ الذهب المشغول (أو بيت كل طقم) وحده، وفاتورة
#  الإيطالي تمسّ حساب «ايطالي / نواعم» (1210) وحده. الطرف والتاريخ
#  والضريبة والبيان واحدٌ للاثنتين، ولكلٍّ رقمها وقيدها. وسطور «أجر
#  فقط» تتبع فاتورة الأطقم.
# ══════════════════════════════════════════════════════════════════
def split_cart(conn, cart):
    """(أطقم + أجور، إيطالي) إن اجتمع النوعان في السلة — وإلا None.
    و5.12.110: في وضع «عام» لا فصل — فاتورةٌ واحدة كما كان قبل."""
    if stock_home.bulk_general(conn):
        return None
    italian, sets, wage = [], [], []
    for c in cart or []:
        if c.get("wage_only"):
            wage.append(c)
            continue
        r = conn.execute("SELECT is_bulk FROM work_orders WHERE id=?",
                         (c.get("work_order_id"),)).fetchone()
        (italian if r and r["is_bulk"] else sets).append(c)
    if italian and sets:
        return sets + wage, italian
    return None


def _save_split(conn, kind, entity_id, cart, invoice_date, username,
                apply_vat, description, qr_enabled, source_account_id,
                scrap_karat, tax=None, discount=None, trade=SALE):
    parts = split_cart(conn, cart)
    if not parts:
        # فاتورة إيطالي وحده: حسابها في رأسها حساب الإيطالي كسطورها
        # (وفي وضع «عام» يبقى حساب الفاتورة كما اختير)
        goods = [c for c in cart or [] if not c.get("wage_only")]
        if goods and not stock_home.bulk_general(conn) and all((conn.execute(
                "SELECT is_bulk FROM work_orders WHERE id=?",
                (c.get("work_order_id"),)).fetchone() or {"is_bulk": 0})
                ["is_bulk"] for c in goods):
            source_account_id = (stock_home.italian_account(conn)
                                 or source_account_id)
            scrap_karat = None
        return _save(conn, kind, entity_id, cart, invoice_date, username,
                     apply_vat, description, qr_enabled, source_account_id,
                     scrap_karat, tax=tax, discount=discount, trade=trade)
    sets_cart, italian_cart = parts
    # الخصم على فاتورة الأطقم (الأولى) — والايطالي بلا خصم
    res = _save(conn, kind, entity_id, sets_cart, invoice_date, username,
                apply_vat, description, qr_enabled, source_account_id,
                scrap_karat, tax=tax, discount=discount, trade=trade)
    ita = stock_home.italian_account(conn)
    res["split"] = _save(conn, kind, entity_id, italian_cart, invoice_date,
                         username, apply_vat, description, qr_enabled,
                         ita or source_account_id, None, tax=tax,
                         trade=trade)
    return res


def create_sale(conn, entity_id, cart, invoice_date, username,
                apply_vat=True, description="", qr_enabled=False,
                source_account_id=None, scrap_karat=None, tax=None,
                discount=None, trade=SALE):
    # `trade`: عمليات النقل والعكس وتعديل البنود تُعيد إصدار المستند بنوعه
    # — فاتورة المشتريات تبقى مشترياتٍ (5.12.74)
    return _save_split(conn, "sale", entity_id, cart, invoice_date,
                       username, apply_vat, description, qr_enabled,
                       source_account_id, scrap_karat, tax=tax,
                       discount=discount, trade=trade)


def create_sale_return(conn, entity_id, cart, invoice_date, username,
                       apply_vat=True, description="", qr_enabled=False,
                       source_account_id=None, scrap_karat=None, tax=None,
                       discount=None, trade=SALE):
    # `trade`: عمليات النقل والعكس وتعديل البنود تُعيد إصدار المستند بنوعه
    # — فاتورة المشتريات تبقى مشترياتٍ (5.12.74)
    return _save_split(conn, "sale_return", entity_id, cart, invoice_date,
                       username, apply_vat, description, qr_enabled,
                       source_account_id, scrap_karat, tax=tax,
                       discount=discount, trade=trade)


def create_purchase(conn, entity_id, cart, invoice_date, username,
                    apply_vat=False, description="", source_account_id=None,
                    scrap_karat=None, discount=None, **_kw):
    """5.12.74: فاتورة مشتريات — تدخل الأطقم الخزنة والمورد دائن."""
    return _save_split(conn, "sale_return", entity_id, cart, invoice_date,
                       username, apply_vat, description, False,
                       source_account_id, scrap_karat, discount=discount,
                       trade=PURCHASE)


def create_purchase_return(conn, entity_id, cart, invoice_date, username,
                           apply_vat=False, description="",
                           source_account_id=None, scrap_karat=None,
                           discount=None, **_kw):
    """5.12.74: مرتجع مشتريات — تخرج الأطقم من الخزنة والمورد مدين."""
    return _save_split(conn, "sale", entity_id, cart, invoice_date,
                       username, apply_vat, description, False,
                       source_account_id, scrap_karat, discount=discount,
                       trade=PURCHASE)


# ملاحظة: `update_sale` القديمة أُزيلت في 4.6.0.
# كانت تُلغي الفاتورة وتُصدر أخرى برقم وتاريخ جديدين — وهو خطأ
# محاسبي يجعل تصحيح عملية يبدو عمليتين. بديلها `update_invoice`
# التي تعدّل في المكان مع الحفاظ على الرقم والتاريخ.

def last_wage(conn, wo_id):
    """آخر أجرٍ سُجّل للطقم في فاتورة بيعٍ أو مرتجع (4.95) — اقتراحٌ لسطر
    الإدخال لا قيد: الطقم يُرتجع بالأجر الذي بِيع به، ويُعاد بيعه بآخر
    أجرٍ عُرف له، والمستخدم يعدّله. والتحويل الداخلي بلا أجر فلا يُعتدّ به.

    {"wage" (بمكافئ 18), "kind", "trade", "invoice_no", "invoice_date"}
    أو None."""
    sql = ("SELECT it.wage_per_gram wage, i.kind, i.invoice_no,"
           " i.invoice_date, COALESCE(i.trade,'sale') trade"
           " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
           " JOIN entities e ON e.id=i.customer_id"
           " WHERE it.work_order_id=? AND i.is_deleted=0"
           " AND i.kind IN ('sale','sale_return')"
           " AND COALESCE(e.entity_type,'')<>'internal'")
    # فاتورةٌ عُكست، ومستند العكس نفسه: إلغاءٌ لا أجرٌ عُرف للطقم (5.2.4)
    skip = (" AND COALESCE(i.entry_id,0) NOT IN (SELECT src_entry_id FROM"
            " doc_reversals UNION SELECT rev_entry_id FROM doc_reversals)")
    tail = " ORDER BY i.invoice_date DESC, i.id DESC, it.id DESC LIMIT 1"
    try:
        r = conn.execute(sql + skip + tail, (int(wo_id),)).fetchone()
    except Exception:              # قاعدةٌ لم يُنشأ فيها جدول العكس بعد
        r = conn.execute(sql + tail, (int(wo_id),)).fetchone()
    return dict(r) if r else None


def line_pieces(pieces, wo):
    """عدد السطر في الفاتورة العادية (5.12.106): المكتوب، وإلا عدد قطع بطاقة
    الطقم، وإلا فالطقم المفرد واحد. والرقم التجميعي بلا عددٍ مكتوب: 0 —
    رصيدٌ وزني لا يُعرف عدده فلا يُخترع له رقم."""
    n = int(pieces or 0)
    if n > 0:
        return n
    keys = wo.keys() if wo is not None else ()
    if "is_bulk" in keys and wo["is_bulk"]:
        return 0
    # `card_pieces`: صفٌّ جُمع فيه السطر وبطاقته (المعاينة المجمّعة)
    c = next((c for c in ("card_pieces", "pieces") if c in keys), None)
    return max(1, int((wo[c] if c else 0) or 1))


def _set_pieces(conn, item_id, li, wo):
    """يحفظ عدد السطر — المكتوب، وإلا عدد البطاقة، وإلا واحد كما تقترح
    الشاشة؛ فالمسجَّل من رابط المدير كالمسجَّل منها. وسطر الأجر بلا عدد."""
    n = (int(li.get("pieces") or 0) if li.get("pieces_given")
         or li.get("wage_only") else line_pieces(0, wo) or 1)
    if n:
        conn.execute("UPDATE invoice_items SET pieces=? WHERE id=?",
                     (n, item_id))


PART_KEYS = ("gold", "small", "big", "after")
_CARD_PART = {"gold": "gold_weight", "small": "small_stones",
              "big": "big_stones", "after": "stones_after_discount"}


def line_parts(it, wo):
    """مكوّنات سطر الفاتورة بمكافئ 18 (5.12.116): المكتوبة في السطر نفسه،
    وإلا فمكوّنات بطاقة الطقم — وللشاشة وقالب الطباعة مرجعٌ واحد."""
    if it is not None and "part_gold" in it.keys() \
            and it["part_gold"] is not None:
        p = {k: float(it["part_" + k] or 0) for k in PART_KEYS}
        p["standing"] = round(p["gold"] + p["small"] + p["big"], 3)
        return p
    p = {k: float((wo[c] if wo else 0) or 0) for k, c in _CARD_PART.items()}
    p["standing"] = float((wo["standing_gold"] if wo else 0) or 0)
    return p


def _set_parts(conn, item_id, li, wo):
    """يحفظ مكوّنات السطر إن خالفت بطاقة الطقم — للعرض والطباعة، بلا أثرٍ
    في وزنٍ أو قيد. وما وافقها يبقى فارغاً فيتبع البطاقة كما كان."""
    p = li.get("parts")
    if not p or li.get("wage_only") or wo["is_bulk"]:
        return
    vals = [round(max(0.0, float(p.get(k) or 0)), 3) for k in PART_KEYS]
    same = all(abs(v - float(wo[_CARD_PART[k]] or 0)) < 0.011
               for k, v in zip(PART_KEYS, vals))
    if same or not any(vals):
        vals = [None] * 4
    conn.execute("UPDATE invoice_items SET part_gold=?, part_small=?,"
                 " part_big=?, part_after=? WHERE id=?", (*vals, item_id))


def last_pieces(conn, wo):
    """العدد المقترح للطقم: آخر ما كُتب له في فاتورة، وإلا عدد بطاقته، وإلا
    واحد (5.12.106)."""
    if wo["is_bulk"]:
        return 1
    r = conn.execute(
        "SELECT it.pieces FROM invoice_items it JOIN invoices i ON"
        " i.id=it.invoice_id WHERE it.work_order_id=? AND i.is_deleted=0"
        " AND it.pieces>0 ORDER BY i.invoice_date DESC, i.id DESC,"
        " it.id DESC LIMIT 1", (wo["id"],)).fetchone()
    return line_pieces(r["pieces"] if r else 0, wo)


def get_invoice_full(conn, invoice_id):
    """الفاتورة مع كل أطقمها — لتعبئة الشاشة عند التعديل. تُستخدم
    القيم المخزَّنة تاريخياً بجدول invoice_items (وزن السطر وأجره) لا
    الأرقام الحية من work_orders (التي قد تكون تغيّرت للتجميعي)."""
    inv = conn.execute(
        "SELECT i.*, e.name customer_name FROM invoices i"
        " JOIN entities e ON e.id=i.customer_id WHERE i.id=?",
        (invoice_id,)).fetchone()
    if not inv:
        return None, []
    items = conn.execute(
        "SELECT it.id item_id, it.work_order_id, it.registered_weight,"
        " it.wage_per_gram, it.wages, COALESCE(it.karat,0) karat,"
        " COALESCE(it.line_note,'') line_note, it.stock_account_id,"
        " COALESCE(it.diamond,0) diamond, COALESCE(it.pieces,0) pieces,"
        " w.work_order_no, w.is_bulk, COALESCE(w.is_service,0) is_service,"
        " w.gold_weight, w.small_stones, w.big_stones, w.stones_after_discount,"
        " it.part_gold, it.part_small, it.part_big, it.part_after"
        " FROM invoice_items it JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE it.invoice_id=? ORDER BY it.id", (invoice_id,)).fetchall()
    return inv, items


def set_diamonds(conn, invoice_id, cart):
    """الماس على أسطر الفاتورة (5.0) — للعرض وكشف الحساب وحدهما.

    لا يدخل الوزن المقيد ولا الأجور ولا القيد، فيُكتب بعد ترحيل
    الفاتورة أو تعديلها في المعاملة نفسها. السطر المحمَّل من فاتورةٍ
    تُعدَّل يُعرف برقمه، والمُضاف حديثاً بطقمه."""
    for c in cart or ():
        wid = c.get("work_order_id")
        if not wid or c.get("wage_only"):
            continue
        try:
            d = round(max(0.0, float(c.get("diamond") or 0)), 3)
        except (TypeError, ValueError):
            d = 0.0
        if c.get("item_id"):
            conn.execute("UPDATE invoice_items SET diamond=? WHERE id=?"
                         " AND invoice_id=?", (d, c["item_id"], invoice_id))
        else:
            conn.execute("UPDATE invoice_items SET diamond=? WHERE"
                         " invoice_id=? AND work_order_id=?",
                         (d, invoice_id, wid))


def diamonds_by_invoice(conn, invoice_ids):
    """{فاتورة: مجموع الماس} — لخيار «💎 الماس» في كشف الحساب."""
    ids = sorted({int(i) for i in invoice_ids if i})
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    return {r["invoice_id"]: float(r["d"] or 0) for r in conn.execute(
        "SELECT invoice_id, SUM(COALESCE(diamond,0)) d FROM invoice_items"
        f" WHERE invoice_id IN ({q}) GROUP BY invoice_id", ids)}


def recent_invoices(conn, limit=20):
    return conn.execute(
        "SELECT i.*, e.name customer_name FROM invoices i"
        " JOIN entities e ON e.id=i.customer_id"
        " WHERE i.is_deleted=0 ORDER BY i.id DESC LIMIT ?", (limit,)).fetchall()


def search_invoices(conn, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT i.*, e.name customer_name, e.entity_type FROM invoices i"
          " JOIN entities e ON e.id=i.customer_id WHERE i.is_deleted=0")
    params = []
    if q:
        sql += " AND (i.invoice_no LIKE ? OR e.name LIKE ? OR i.description LIKE ?)"
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if date_from:
        sql += " AND i.invoice_date>=?"; params.append(date_from)
    if date_to:
        sql += " AND i.invoice_date<=?"; params.append(date_to)
    sql += " ORDER BY i.created_at DESC, i.id DESC LIMIT ?"
    params.append(limit)
    return conn.execute(sql, params).fetchall()


def create_tax_debit_note(conn, invoice_id, note_date, username):
    """تسوية ضريبية لاحقة: فاتورة بيعت سابقاً بلا ضريبة ثم طُلبت لها
    فاتورة ضريبية. يُثبت القيد فقط (مدين العميل / دائن ضريبة المخرجات)
    دون أي مساس بالمخزون أو ببيانات الفاتورة الأصلية."""
    inv = conn.execute("SELECT * FROM invoices WHERE id=? AND is_deleted=0",
                       (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة")
    if inv["kind"] != "sale":
        raise ValueError("إشعار المدين الضريبي يخص فواتير البيع فقط")
    if inv["vat_applied"] or (inv["pricing"] if "pricing" in inv.keys()
                              else ""):
        raise ValueError("الفاتورة ضريبية أصلاً — لا حاجة لإشعار مدين")
    from services.fatoora import ledger as _fatoora
    if _fatoora.enabled(conn):
        raise ValueError(
            "مع الربط بالفوترة الإلكترونية لا يُضاف الضريبة لفاتورةٍ غير "
            "ضريبية بإشعار مدين: أصدر مرتجعاً للفاتورة ثم فاتورةً ضريبية "
            "جديدة بالأطقم نفسها.")
    existing = conn.execute(
        "SELECT 1 FROM tax_debit_notes WHERE invoice_id=? AND is_deleted=0",
        (invoice_id,)).fetchone()
    if existing:
        raise ValueError("سبق إصدار إشعار مدين ضريبي لهذه الفاتورة")
    # أطقمها فُوترت ضريبياً عبر المندوب (شاشة المبيعات الضريبية)؟ فضريبتها
    # قُيّدت هناك — وإشعارٌ هنا يُحمّلها مرتين
    try:
        taxed = conn.execute(
            "SELECT s.doc_no FROM tax_sale_lines l JOIN tax_sales s"
            " ON s.id=l.sale_id JOIN invoice_items ii ON ii.id=l.sale_item_id"
            " WHERE ii.invoice_id=? AND s.is_deleted=0 AND s.kind='invoice'"
            " LIMIT 1", (invoice_id,)).fetchone()
    except Exception:
        taxed = None
    if taxed:
        raise ValueError(f"أطقم هذه الفاتورة صدرت لها فاتورةٌ ضريبية "
                         f"({taxed['doc_no']}) من شاشة المبيعات الضريبية")
    ent = get_entity(conn, inv["customer_id"])
    vat = gold_math.wages_vat(inv["total_wages"])
    if vat <= 0:
        raise ValueError("لا توجد أجور تُحتسب عليها ضريبة في هذه الفاتورة")
    cur = conn.execute(
        "INSERT INTO tax_debit_notes(invoice_id,note_date,vat_amount,created_by)"
        " VALUES(?,?,?,?)", (invoice_id, note_date, vat, username))
    note_id = cur.lastrowid
    note_no = _numbering.next_no(conn, "TDN")
    entry_id = post_entry(
        conn, note_date,
        f"إشعار مدين ضريبي {note_no} — تسوية لاحقة لفاتورة {inv['invoice_no']} "
        f"— {ent['name']}",
        [{"account_id": ent["account_id"], "cash_debit": vat,
          "line_desc": f"ضريبة مستحقة لاحقاً على {inv['invoice_no']}"},
         {"account_id": acc_id(conn, "2100"), "cash_credit": vat}],
        source_table="tax_debit_notes", source_id=note_id, username=username, doc_no=note_no)
    conn.execute("UPDATE tax_debit_notes SET note_no=?, entry_id=? WHERE id=?",
                 (note_no, entry_id, note_id))
    log_action(conn, username, "create", "tax_debit_notes", note_id,
              f"{note_no} vat={vat}")
    return {"id": note_id, "note_no": note_no, "vat_amount": vat,
            "entry_id": entry_id, "invoice_no": inv["invoice_no"]}


def search_tax_debit_notes(conn, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT n.*, i.invoice_no, e.name customer_name FROM tax_debit_notes n"
          " JOIN invoices i ON i.id=n.invoice_id"
          " JOIN entities e ON e.id=i.customer_id WHERE n.is_deleted=0")
    params = []
    if q:
        sql += " AND (n.note_no LIKE ? OR i.invoice_no LIKE ? OR e.name LIKE ?)"
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if date_from:
        sql += " AND n.note_date>=?"; params.append(date_from)
    if date_to:
        sql += " AND n.note_date<=?"; params.append(date_to)
    sql += " ORDER BY n.id DESC LIMIT ?"; params.append(limit)
    return conn.execute(sql, params).fetchall()


# ═══════════ تسوية مباشرة على رصيد الجهة (بلا تدفق نقدي) ═══════════

ADJUST_ACCOUNT = "2900"     # تسويات مباشرة على أرصدة الجهات
VAT_ACCOUNT = "2100"        # ضريبة المخرجات


def create_direct_adjustment(conn, entity_id, amount, adj_date, username,
                             contra="adjust", direction="debit", notes=""):
    """إضافة مبلغ مباشر إلى رصيد الجهة النقدي دون ربطه بأي فاتورة سابقة.

    **لا يمس حساب الصندوق ولا البنك إطلاقاً** — فهو ليس تدفقاً نقدياً
    فعلياً بل قيد تسوية دفتري:

        زيادة مديونية الجهة (direction='debit'):
            من حـ/ الجهة                       مدين
                إلى حـ/ التسوية (2900 أو 2100)  دائن

        تخفيض مديونية الجهة (direction='credit'):
            من حـ/ التسوية (2900 أو 2100)      مدين
                إلى حـ/ الجهة                  دائن

    `contra`: "adjust" لحساب التسويات المخصص، أو "vat" لحساب الضريبة.
    """
    from models.entities import get_entity
    ent = get_entity(conn, entity_id)
    if not ent:
        raise ValueError("اختر الجهة")
    amount = round(float(amount or 0), 2)
    if amount <= 0:
        raise ValueError("أدخل مبلغاً أكبر من صفر")
    if direction not in ("debit", "credit"):
        raise ValueError("اتجاه التسوية غير صحيح")
    code = VAT_ACCOUNT if contra == "vat" else ADJUST_ACCOUNT
    contra_id = acc_id(conn, code)
    if direction == "debit":          # يزيد رصيد الجهة المدين
        lines = [
            {"account_id": ent["account_id"], "cash_debit": amount,
             "line_desc": "تسوية مباشرة — زيادة الرصيد"},
            {"account_id": contra_id, "cash_credit": amount,
             "line_desc": "الطرف المقابل للتسوية"},
        ]
    else:                             # يخفّض رصيد الجهة
        lines = [
            {"account_id": contra_id, "cash_debit": amount,
             "line_desc": "الطرف المقابل للتسوية"},
            {"account_id": ent["account_id"], "cash_credit": amount,
             "line_desc": "تسوية مباشرة — تخفيض الرصيد"},
        ]
    cur = conn.execute(
        "INSERT INTO tax_debit_notes(invoice_id,note_no,note_date,base_amount,"
        "vat_amount,created_by) VALUES(NULL,?,?,?,?,?)",
        ("", adj_date, amount, 0.0, username))
    adj_id = cur.lastrowid
    note_no = _numbering.next_no(conn, "ADJ")
    entry_id = post_entry(
        conn, adj_date, f"تسوية مباشرة {note_no} — {ent['name']}", lines,
        source_table="tax_debit_notes", source_id=adj_id,
        username=username, note=notes, doc_no=note_no)
    conn.execute("UPDATE tax_debit_notes SET note_no=?, entry_id=? WHERE id=?",
                 (note_no, entry_id, adj_id))
    log_action(conn, username, "create", "tax_debit_notes", adj_id,
               f"direct adjustment {amount} {direction}")
    return {"id": adj_id, "note_no": note_no, "amount": amount,
            "direction": direction, "contra_code": code,
            "entry_id": entry_id}


def _resync_wos(conn, wo_ids, username):
    """حالة الأطقم من سلسلة حركتها المنظّمة (4.75) — لا من آخر معرّف."""
    from models import wo_moves
    return wo_moves.resync(conn, wo_ids, username)


def _chain_guard(conn, invoice_id, wo_before, bad_before):
    """تعديل الفاتورة (تاريخها أو بنودها) لا يكسر تناوب حركة أطقمها.

    نقل فاتورة بيعٍ إلى ما قبل مرتجعٍ سابق لها، أو إلى ما بعد بيعٍ
    لاحق، يجعل الطقم يخرج مرتين — فيُرفض بما يدلّ على الحركة المعارضة.
    ما كان مكسوراً قبل التعديل (بيانات قديمة) لا يمنع تعديلاً لا يزيده.
    """
    from models import wo_moves
    ids = set(wo_before) | set(_invoice_wos(conn, invoice_id))
    now = wo_moves.bad_ids(conn, ids)
    if int(invoice_id) in now and int(invoice_id) not in bad_before:
        names = []
        for wid, no in conn.execute(
                "SELECT w.id, w.work_order_no FROM invoice_items it"
                " JOIN work_orders w ON w.id=it.work_order_id"
                " WHERE it.invoice_id=? AND COALESCE(w.is_bulk,0)=0",
                (invoice_id,)):
            if int(invoice_id) in wo_moves.bad_ids(conn, [wid]):
                names.append(no)
        raise ValueError(
            "هذا التعديل يجعل حركة الطقم غير منتظمة (بيعان أو مرتجعان "
            "متتاليان): " + "، ".join(names or ["—"])
            + "\nراجع تاريخ الفاتورة أو حركات الطقم في «حركة الطقم».")
    # 5.12.133: أو كسر حركةً **بعدها** — شراءُ طقمٍ بِيع يُحذف سطره أو يُنقص
    # وزنه عمّا بِيع: السبب بمستنده، لا «رصيد الحساب أقل من أوزان الأطقم»
    later = wo_moves.broken_by(conn, ids - _CHAIN_RELAX, bad_before)
    if later:
        raise ValueError(
            "لا يُحفظ هذا التعديل — للطقم حركةٌ بعد هذه الفاتورة لا تصحّ"
            " معه:\n" + "\n".join(f"   - {t}" for _i, t in later[:8])
            + "\nاحذف تلك الحركة أو صحّح وزنها أولاً، ثم أعد التعديل.")


def _invoice_wos(conn, invoice_id):
    return [r[0] for r in conn.execute(
        "SELECT work_order_id FROM invoice_items WHERE invoice_id=?",
        (invoice_id,))]


def is_last_movement(conn, work_order_id, invoice_id):
    """هل هذه الفاتورة **آخر حركة زمنية** لهذا الطقم؟

    **لماذا هذا السؤال هو المفصل**: تعديل فاتورة قد يعني شيئين
    مختلفين تماماً:

      • إن كانت آخر حركة للطقم → التعديل يعكس الواقع الحالي.
        حذف الطقم منها يعني أنه لم يخرج أصلاً، فيجب أن يعود
        للخزنة فوراً ليُباع من جديد.

      • إن كانت حركة قديمة سبقتها حركات أحدث → التعديل تصحيح
        تاريخي بحت. حالة الطقم اليوم نتيجة **آخر** حركة لا هذه،
        فلمسها يفسد الواقع.

    الترتيب ترتيب السلسلة المنظّمة (`models.wo_moves`, 4.75): بالتاريخ،
    وحركات اليوم الواحد بالتناوب بيع ← مرتجع — لا بمعرّف الفاتورة، فنقل
    فاتورةٍ أو إعادة إنشائها لا يقلب ترتيب يومها.
    """
    from models import wo_moves
    return wo_moves.is_last(conn, work_order_id, invoice_id)


_VAT_NOTE = {True: "تشغيل الضريبة", False: "إلغاء الضريبة"}
_KEPT_NOTE = "بقي في «{}» لأنه بِيع منه بعدها: {}"


def _apply_vat_totals(conn, invoice_id, vat):
    """5.12.71: ضريبة الفاتورة وإجماليها ورمزها من أجورها كلها — بعد تشغيل
    الضريبة أو إلغائها في التعديل. يعيد (الضريبة، الإجمالي)."""
    r = conn.execute("SELECT * FROM invoices WHERE id=?",
                     (invoice_id,)).fetchone()
    wages = round(float(r["total_wages"] or 0), 2)
    tvat = round(gold_math.wages_vat(wages), 2) if vat else 0.0
    grand = round(wages + tvat, 2)
    qr = ""
    if vat and trade_of(r) != PURCHASE:     # فاتورة المورد بلا رمزٍ منّا
        ts = f"{r['invoice_date']}T{datetime.now():%H:%M:%S}"
        qr = zatca.build_tlv_base64(config.COMPANY_NAME,
                                    config.COMPANY_VAT_NUMBER, ts, grand, tvat)
    conn.execute("UPDATE invoices SET vat_amount=?, grand_total=?,"
                 " qr_base64=? WHERE id=?", (tvat, grand, qr, invoice_id))
    return tvat, grand


def update_invoice(conn, invoice_id, cart, username, apply_vat=None,
                   description=None, preserve_stock=True,
                   invoice_date=None, source_account_id=None,
                   scrap_karat=None, entity_id=None, discount=None):
    """يعدّل فاتورة مُرحَّلة **في مكانها** — بلا فاتورة جديدة.

    `entity_id`: الطرف الجديد إن غيّره المستخدم (محمد ← سالم): تنتقل
    الذمّة كلها في القيد نفسه من حساب الأول إلى حساب الثاني، فلا يبقى
    على القديم شيءٌ ولا تتكرّر على الجديد.

    **لماذا لا نعكس ونُعيد**: العكس يُنشئ فاتورة برقم جديد ووقت جديد،
    فيبدو للمراجع أن عمليتين وقعتا لا واحدة صُحّحت. والأصل المحاسبي
    أن تصحيح مستند لا يغيّر هويته: رقمه وتاريخه يبقيان دليلاً على
    زمن العملية الحقيقي.

    المنطق التفاضلي:

      • بند **بقي** بوزنه: لا يُمسّ
      • بند **تغيّر وزنه**: يُعدَّل، والفرق يُرحَّل
      • بند **أُضيف**: يُسجَّل في الفاتورة بوزنه
      • بند **حُذف**: يُرفع من الفاتورة

    والقيد يُعدَّل بالفرق الصافي وحده — فلا يتضخّم الدفتر بقيدين
    لعملية واحدة.

    ══ حركة المخزون: تُقرَّر **لكل طقم على حدة** ══

    السؤال الفاصل: هل هذه الفاتورة آخر حركة لهذا الطقم؟

      • **نعم** → التعديل يعكس الواقع. حذف الطقم يعيده للخزنة
        فوراً فيُباع من جديد، وإضافته تُخرجه.
      • **لا** (سبقتها حركات أحدث) → تصحيح تاريخي بحت. حالة
        الطقم اليوم نتيجة آخر حركة لا هذه، فلا تُمسّ.

    فالطقم الذي حُذف من فاتورته الأخيرة يصير متاحاً، والطقم الذي
    تحرّك بعدها يبقى حيث هو.

    ══ `preserve_stock` — تعطيل المعالجة الذكية ══

    تصحيح فاتورة **قديمة** لا يجوز أن يحرّك المخزون الحالي: الطقم
    الذي بيع في تلك الفاتورة قد بيع بعدها مرة أخرى، أو رُجّع، أو خرج
    لعميل آخر. إعادة ضبط حالته على ما كانت عليه يوم الفاتورة يفسد
    الواقع الحالي ويجعل النظام يعارض ما في الخزنة فعلاً.

    لذلك — وهو الافتراضي — يُصحَّح **الأثر المالي وحده**:
      ✔ بنود الفاتورة وأوزانها وأجورها
      ✔ إجمالي الفاتورة
      ✔ حساب الجهة والقيد (بالفرق الصافي)
      ✘ حالة الطقم (مباع/بالمخزن) — تبقى كما هي اليوم
      ✔ رصيد الرقم التجميعي — يتبع وزن الفاتورة دائماً (5.1.9): رصيدٌ
        وزني لا حالة، فتعديل بيعٍ قديم منه يُغيّر رصيده بالفرق

    فالدفتر يصحّ، والمخزون يبقى على حقيقته. وإن أردت تحريك المخزون
    فعلاً فالأداة الصحيحة فاتورة جديدة أو تسوية وزن، لا تعديل مستند
    قديم.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الفواتير")
    from models import tax_invoices as _txg
    _txg.guard(conn, invoice_id, "تعديل")
    _wos_before = _invoice_wos(conn, invoice_id)
    from models import wo_moves as _wm
    _bad_before = _wm.bad_ids(conn, _wos_before)
    inv = conn.execute(
        "SELECT * FROM invoices WHERE id=? AND is_deleted=0",
        (invoice_id,)).fetchone()
    if not inv:
        raise ValueError("الفاتورة غير موجودة أو محذوفة")
    from services.fatoora import ledger as _fatoora
    _fatoora.guard_change(conn, "invoices", invoice_id, "تعديل")
    from models import reversal as _rv
    _rv.assert_editable(conn, inv["entry_id"])
    kind = inv["kind"]
    if kind not in ("sale", "sale_return"):
        raise ValueError("هذا النوع من الفواتير لا يُعدَّل في مكانه")
    if not cart:
        raise ValueError("أضف طقماً واحداً على الأقل")

    # ══ تاريخُ العملية يتبع ما أدخله المستخدم ══
    # كان التعديل يُبقي التاريخ الأصلي دائماً، فمن صحّح تاريخاً
    # أُدخل خطأً رأى الفاتورة تتعدّل وتبقى في يومها القديم — وكشفُ
    # الحساب يرتّب بالتاريخ، فتبقى العملية في غير موضعها للأبد.
    # الآن: إن جاء تاريخٌ مختلف نُقلت الفاتورة **وقيدها معاً**، فلا
    # يفترق المستند عن دفتره. والنقل يمرّ بحارس الفترة المقفلة في
    # الطرفين: لا يُنقل من فترةٍ مقفلة ولا إليها.
    _newd = str(invoice_date or "").strip()[:10]
    _oldd = str(inv["invoice_date"] or "")[:10]
    _moved = None
    if _newd and _newd != _oldd:
        from models import fiscal
        fiscal.assert_open(conn, _oldd)
        fiscal.assert_open(conn, _newd)
        conn.execute("UPDATE invoices SET invoice_date=? WHERE id=?",
                     (_newd, invoice_id))
        if inv["entry_id"]:
            conn.execute(
                "UPDATE journal_entries SET entry_date=? WHERE id=?",
                (_newd, inv["entry_id"]))
            from models import integrity
            integrity.mark(conn, inv["entry_id"])
        _moved = (_oldd, _newd)
        inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                           (invoice_id,)).fetchone()

    # ══ تبديل حساب المصدر في فاتورةٍ مُرحَّلة ══
    # الذهب خرج من المخزن الخطأ: لا يُصحَّح بقيدٍ ثانٍ (فيُقرأ حركتين
    # لعمليةٍ واحدة) بل **بنقل السطر نفسه** إلى حسابه الصحيح. المبلغ
    # لا يتغيّر فالقيد يبقى متوازناً بالضرورة، ويبقى للفاتورة قيدٌ
    # واحد كما كان.
    _old_src = inv["source_account_id"] or acc_id(conn, DEFAULT_SOURCE)
    _src = _old_src
    _moved_src, _kept = None, []
    if source_account_id:
        _src = resolve_source(conn, source_account_id)
        if int(_src) != int(_old_src):
            from models.accounts import account_name
            # أسطر القيد تُعاد كتابتها من البنود بعد التعديل
            # (`_rebuild_invoice_entry`): ما لا بيت له من الأطقم ينتقل
            # إلى الحساب الجديد، وما له بيتٌ يبقى على بيته.
            conn.execute("UPDATE invoices SET source_account_id=?"
                         " WHERE id=?", (_src, invoice_id))
            if inv["kind"] == "sale_return":
                # 5.12.145: ما بِيع بعدها خرج من الحساب القديم — يبقى عليه،
                # وإلا دخل حساباً وخرج من آخر
                _kept = stock_home.pin_sold(conn, invoice_id, int(_old_src))
                # أطقمٌ صار حساب هذا المرتجع بيتَها تتبعه إلى الجديد
                conn.execute(
                    "UPDATE work_orders SET stock_account_id=? WHERE id IN"
                    " (SELECT work_order_id FROM invoice_items WHERE"
                    "  invoice_id=? AND stock_account_id IS NULL)"
                    " AND stock_account_id=?",
                    (_src, invoice_id, _old_src))
            _moved_src = (account_name(conn, _old_src),
                          account_name(conn, _src))
    # 5.12.145: وأطقم الشراء تتبع حساب فاتورتها المختار
    _pur_in = trade_of(inv) == PURCHASE and inv["kind"] == "sale_return"
    _settled = (stock_home.follow_purchase(conn, invoice_id, int(_src))
                if _pur_in else 0)
    _karat = int(scrap_karat or 0) if is_scrap_account(conn, _src) else 0
    if _karat != int(inv["scrap_karat"] or 0) or _moved_src:
        conn.execute("UPDATE invoices SET scrap_karat=? WHERE id=?",
                     (_karat, invoice_id))

    # ══ البيان يتبع الفاتورة إلى قيدها ══
    # كشف الحساب يقرأ بيان **القيد**، فمن صحّح بيان الفاتورة بعد
    # ترحيلها كان يراه في شاشة المبيعات ولا يجده في الكشف. البيان
    # واحدٌ في الاثنين، فيُكتب في الاثنين.
    _new_desc = None if description is None else description.strip()
    _desc_moved = (_new_desc is not None
                   and _new_desc != (inv["description"] or "").strip())
    if _desc_moved and inv["entry_id"]:
        conn.execute("UPDATE journal_entries SET user_note=? WHERE id=?",
                     (_new_desc, inv["entry_id"]))
        from models import integrity
        integrity.mark(conn, inv["entry_id"])
    if _moved_src:
        inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                           (invoice_id,)).fetchone()

    # ══ تغيير الطرف (محمد ← سالم) ══
    _moved_cust = None
    if entity_id and int(entity_id) != int(inv["customer_id"]):
        _new_ent = get_entity(conn, entity_id)
        _old_ent = get_entity(conn, inv["customer_id"])
        if not _new_ent or _new_ent["is_deleted"]:
            raise ValueError("الطرف الجديد غير موجود")
        if (_new_ent["entity_type"] == "internal") != \
                (_old_ent is not None
                 and _old_ent["entity_type"] == "internal"):
            raise ValueError(
                "لا يُبدَّل تحويلٌ داخلي بعميل (ولا العكس) في التعديل —"
                " احذف المستند وأصدر الصحيح")
        conn.execute("UPDATE invoices SET customer_id=? WHERE id=?",
                     (int(entity_id), invoice_id))
        _moved_cust = ((_old_ent["name"] if _old_ent else "—"),
                       _new_ent["name"])
        inv = conn.execute("SELECT * FROM invoices WHERE id=?",
                           (invoice_id,)).fetchone()
    entity_id = inv["customer_id"]
    ent = get_entity(conn, entity_id)
    if not ent:
        raise ValueError("جهة الفاتورة غير موجودة")
    # قيمة الفاتورة **قبل** أن يُمسّ قيدها — سطرُ «من عدّل ماذا»
    from models import doc_edits as _de
    _before = _de.totals(conn, inv["entry_id"])
    # وصورة قالبه قبل التعديل: ما يُعدَّل في مكانه لا يُستعاد بعده
    _before_html = _de.capture(conn, "invoices", invoice_id,
                               inv["entry_id"])
    internal = ent["entity_type"] == "internal"
    vat = bool(inv["vat_applied"]) if apply_vat is None else bool(apply_vat)
    # ══ 5.12.71: تشغيل الضريبة أو إلغاؤها في التعديل ══
    # كان يُتجاهَل بصمت إن لم تتغيّر البنود (والشاشة تقول «تمّ»)، ومع
    # تغييرها تُحسب الضريبة فرقاً على غير أساسها: ضريبةٌ سالبة ورسالة
    # «قيمة سالبة في cash_credit». الآن تُحسب من جديد من أجور الفاتورة
    # كلها، ويُعاد رمزها وقيدها — والرقم كما هو (لا يتبع الضريبة)
    _vat_moved = None
    if vat != bool(inv["vat_applied"]):
        if vat and internal:
            raise ValueError("لا ضريبة في التحويل الداخلي")
        if vat and trade_of(inv) == PURCHASE:
            _need_supplier_vat(ent)
        if vat and _fatoora.factory_on(conn) and \
                trade_of(inv) != PURCHASE:
            raise ValueError(
                "الفوترة الإلكترونية مفعّلة لهذه المنشأة: الفاتورة الضريبية "
                "تصدر بمستندها الإلكتروني عند إنشائها.\n\nلتصير هذه "
                "الفاتورة ضريبية: احذفها وأعد إدخالها بالضريبة.")
        _vat_moved = (bool(inv["vat_applied"]), vat)
        conn.execute("UPDATE invoices SET vat_applied=? WHERE id=?",
                     (int(vat), invoice_id))

    # ══ 5.12.66: خصم الفاتورة (نقداً · وزناً) — None: يبقى كما هو ══
    _disc_moved = None
    if discount is not None:
        _ndc, _ndg = norm_discount(discount)
        _odc, _odg = invoice_discount(inv)
        if (_ndc, _ndg) != (_odc, _odg):
            ensure_discount_columns(conn)
            conn.execute("UPDATE invoices SET disc_cash=?, disc_gold=?"
                         " WHERE id=?", (_ndc, _ndg, invoice_id))
            _disc_moved = ((_odc, _odg), (_ndc, _ndg))

    # ══ الحالة الحالية: بنود الفاتورة كما هي ══
    # **هويّة السطر رقمُه لا رقمُ طقمه.** كانت البنود تُفهرَس بـ
    # `work_order_id`، وهو صحيحٌ للطقم المفرد (قطعةٌ لا تتكرّر في
    # فاتورة) وخطأٌ للرقم التجميعي: ذاك **رصيدٌ وزني** يُباع منه في
    # الفاتورة الواحدة أسطرٌ مستقلة — ١٠٠ ثم ٥٠ — ولا يميّزها إلا
    # رقم السطر. فكان الفهرس يدهس السطر الأول بالثاني: تعديلٌ يضيف
    # ٥٠ إلى ١٠٠ يُنهي الفاتورة بـ٥٠ وحدها، فيضيع مئة جرامٍ من
    # الدفتر بلا أثر. وحذفُ أحد سطرَيه لا يحذف شيئاً، لأن رقم طقمه
    # ما زال في السلة بسطره الآخر.
    old = [dict(r) for r in conn.execute(
        "SELECT it.*, w.work_order_no wno, w.is_bulk,"
        " COALESCE(w.is_service,0) is_service"
        " FROM invoice_items it"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE it.invoice_id=? ORDER BY it.id", (invoice_id,))]
    by_item = {r["id"]: r for r in old}
    # احتياطٌ للنداءات التي لا تمرّر `item_id`: الطقم المفرد لا
    # يتكرّر، فمطابقته برقمه سليمة وتُبقي السلوك القديم كما هو.
    free_by_wo = {}
    for r in old:
        if not r["is_bulk"]:
            free_by_wo.setdefault(r["work_order_id"], []).append(r)
    claimed = set()

    # ══ مَن يُعفى من فحص الحالة ══
    # أطقمُ **هذه الفاتورة وحدها**. حالتها اليوم أثرُ هذه الفاتورة
    # نفسها، فاشتراط الحالة السابقة عليها يمنع تعديل الفاتورة التي
    # غيّرتها أصلاً.
    #
    # **والخلل الذي كان**: الإعفاء كان يشمل السلة كلها — بما فيها
    # **المُضاف حديثاً**. فيُضاف إلى فاتورةٍ قديمة طقمٌ خرج وبِيع في
    # فاتورةٍ أخرى، بلا اعتراض ولا رسالة: فيصير الطقم الواحد مباعاً
    # لعميلين، وكلاهما مدينٌ بأجرته، والذهب خرج مرة. وهو ما شُكي منه
    # بـ«يظهر لي طقمٌ خارج ما لي دخلٌ به».
    #
    # الآن يُفحص المُضاف كما يُفحص في فاتورةٍ جديدة تماماً.
    new_lines = _fetch_cart_lines(
        conn, cart, kind,
        skip_ids={r["work_order_id"] for r in old},
        invoice_date=(invoice_date or inv["invoice_date"]),
        trade=trade_of(inv))
    # حالة الطقم بعد هذه الفاتورة وقبلها
    out_status = "sold" if kind == "sale" else "in_stock"
    back_status = "in_stock" if kind == "sale" else "sold"

    added, updated, removed, touched = [], [], [], []
    stale = []        # 5.12.133: أطقمٌ لها حركةٌ أحدث، فلا تُمسّ حالتها
    dw = 0.0          # صافي فرق الوزن
    dg = 0.0          # صافي فرق الأجور

    if internal and any(li.get("wage_only") for li in new_lines):
        raise ValueError("سطر «أجر فقط» لا يصح في تحويلٍ داخلي")
    for li in new_lines:
        wo = li["wo"]
        wid = wo["id"]
        w = round(float(li["weight"] or 0), 3)
        wage = float(li["wage"] or 0)
        wages = _line_wages(li, internal)
        _svc = bool(li.get("wage_only"))

        # مطابقة السطر بسطره: برقمه إن جاء، وإلا فبطقمه المفرد.
        # وما لا يُطابَق سطرٌ **مُضاف** — وهو ما يجعل ١٠٠ ثم ٥٠
        # سطرين مستقلّين لا سطراً يدهس الآخر.
        prev = None
        iid = li.get("item_id")
        if iid is not None and iid in by_item and iid not in claimed:
            prev = by_item[iid]
        elif iid is None:
            pool = free_by_wo.get(wid) or []
            while pool:
                cand = pool.pop(0)
                if cand["id"] not in claimed:
                    prev = cand
                    break
        if prev is not None:
            claimed.add(prev["id"])
            # الماس وحده تغيّر؟ يُحدَّث بلا أثرٍ في وزنٍ أو قيد
            if li.get("diamond_given"):
                conn.execute("UPDATE invoice_items SET diamond=? WHERE id=?",
                             (li.get("diamond") or 0.0, prev["id"]))
            # 5.12.106: والعدد والعيار وصفان — تغييرهما وحدهما يُحفظ بلا
            # أثرٍ في وزنٍ أو قيد (الوزن هنا بمكافئ 18 على أي حال)
            if li.get("pieces_given"):
                conn.execute("UPDATE invoice_items SET pieces=? WHERE id=?",
                             (li.get("pieces") or 0, prev["id"]))
            if li.get("karat"):
                conn.execute("UPDATE invoice_items SET karat=? WHERE id=?",
                             (int(li["karat"]), prev["id"]))
            # 5.12.116: ومكوّناته كما كُتبت. ومن عدّل الوزن وحده (رابط
            # المدير) لا تبقى على سطره مكوّناتُ وزنٍ سابق
            if li.get("parts"):
                _set_parts(conn, prev["id"], li, wo)
            elif prev.get("part_gold") is not None and abs(
                    w - float(prev["registered_weight"] or 0)) >= 0.001:
                conn.execute("UPDATE invoice_items SET part_gold=NULL,"
                             " part_small=NULL, part_big=NULL,"
                             " part_after=NULL WHERE id=?", (prev["id"],))

        if prev is None:
            _nc = conn.execute(
                "INSERT INTO invoice_items(invoice_id,work_order_id,"
                "registered_weight,wage_per_gram,wages,karat,"
                "stock_account_id,line_note,diamond)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                (invoice_id, wid, w, wage, wages,
                 int(li.get("karat") or 0), li.get("acc"),
                 li.get("note") or "", li.get("diamond") or 0.0))
            _set_pieces(conn, _nc.lastrowid, li, wo)
            _set_parts(conn, _nc.lastrowid, li, wo)
            if _svc:
                dg += wages
                added.append(f"{wo['work_order_no']} {_nf.f2(wages)}")
                continue
            if kind == "sale_return" and not wo["is_bulk"] \
                    and not li.get("acc"):
                stock_home.bind(conn, wid, _src)
            # بند مُضاف: يحرّك المخزون فقط إن كانت هذه الفاتورة آخر
            # حركة للطقم — وإلا فحالته اليوم نتيجة حركة أحدث.
            # والرقم التجميعي رصيدٌ وزني لا حالة (5.1.9): كل فاتورةٍ تحرّكه
            # أيّاً كان تاريخها، وإلا اختلف رصيده عن مستنداته
            if preserve_stock and wo["is_bulk"]:
                adjust_bulk_wo(
                    conn, w if kind == "sale_return" else -w, username,
                    wo_id=wid)
                touched.append(wo["work_order_no"])
            elif preserve_stock and is_last_movement(conn, wid, invoice_id):
                conn.execute(
                    "UPDATE work_orders SET status=? WHERE id=?",
                    (out_status, wid))
                touched.append(wo["work_order_no"])
            else:
                stale.append(wo["work_order_no"])
            dw += w
            dg += wages
            added.append(wo["work_order_no"])
            continue

        ow = round(float(prev["registered_weight"] or 0), 3)
        og = round(float(prev["wages"] or 0), 2)
        _note = li.get("note") or ""
        if abs(w - ow) < 0.001 and abs(wages - og) < 0.01:
            if _note != (prev.get("line_note") or ""):
                conn.execute("UPDATE invoice_items SET line_note=?"
                             " WHERE id=?", (_note, prev["id"]))
            continue
        conn.execute(
            "UPDATE invoice_items SET registered_weight=?,"
            " wage_per_gram=?, wages=?, karat=?, line_note=? WHERE id=?",
            (w, wage, wages, int(li.get("karat") or 0), _note, prev["id"]))
        if wo["is_bulk"] and preserve_stock:
            d = (w - ow)
            adjust_bulk_wo(
                conn, d if kind == "sale_return" else -d, username,
                wo_id=wid)
            touched.append(wo["work_order_no"])
        elif not _svc and abs(w - ow) >= 0.001:
            (touched if is_last_movement(conn, wid, invoice_id)
             else stale).append(wo["work_order_no"])
        dw += (w - ow)
        dg += (wages - og)
        updated.append(wo["work_order_no"])

    for prev in old:
        if prev["id"] in claimed:
            continue
        wid = prev["work_order_id"]
        ow = round(float(prev["registered_weight"] or 0), 3)
        og = round(float(prev["wages"] or 0), 2)
        # بند محذوف: يعود الطقم لحالته السابقة فقط إن كانت هذه
        # الفاتورة آخر حركة له — فيصير متاحاً للبيع فوراً.
        if prev["is_service"]:
            pass                     # أجرٌ فقط: لا مخزون يعود
        elif preserve_stock and prev["is_bulk"]:
            adjust_bulk_wo(
                conn, -ow if kind == "sale_return" else ow, username,
                wo_id=wid)
            touched.append(prev["wno"])
        elif preserve_stock and is_last_movement(conn, wid, invoice_id):
            conn.execute("UPDATE work_orders SET status=? WHERE id=?",
                         (back_status, wid))
            touched.append(prev["wno"])
        else:
            stale.append(prev["wno"])
        conn.execute("DELETE FROM invoice_items WHERE id=?",
                     (prev["id"],))
        if _pur_in and not prev["is_service"] and not prev["is_bulk"]:
            stock_home.leave_purchase(conn, invoice_id, [wid])
        dw -= ow
        dg -= og
        removed.append(prev["wno"])

    dw = round(dw, 3)
    dg = round(dg, 2)
    if not (added or updated or removed):
        # **تعديلُ التاريخ وحده تعديلٌ حقيقي**: هذا المخرج المبكر
        # كان يُعيد «لا تغيير» ويبتلع النقل بلا أثرٍ في السجل، فمن
        # صحّح تاريخاً فقط رأى رسالةً تقول إنه لم يغيّر شيئاً —
        # والمستند قد انتقل فعلاً. فيُسجَّل هنا كما يُسجَّل هناك.
        # وكذلك نقلُ حساب المصدر وحده، وتبديلُ الطرف وحده.
        if _vat_moved:
            _apply_vat_totals(conn, invoice_id, vat)
        if _moved_src or _moved_cust or _disc_moved or _vat_moved \
                or _settled:
            _aw = _rebuild_invoice_entry(conn, invoice_id)
            _sync_scrap_moves(conn, invoice_id, _scrap_acc(conn, _aw, _src),
                              _karat, _scrap_weight(conn, _aw), kind)
        else:
            _aw = _invoice_acc_weights(conn, invoice_id, _src)
            _sync_scrap_moves(conn, invoice_id, _scrap_acc(conn, _aw, _src),
                              _karat, _scrap_weight(conn, _aw), kind)
        # تصحيحُ البيان وحده تعديلٌ حقيقي كذلك: يُسجَّل ويُحفظ على
        # الفاتورة، ولا يُقال لصاحبه «لا تغيير» وقد تغيّر بيانه.
        if _desc_moved:
            conn.execute("UPDATE invoices SET description=? WHERE id=?",
                         (_new_desc, invoice_id))
        _notes = []
        if _moved_cust:
            _notes.append(f"الطرف {_moved_cust[0]} ← {_moved_cust[1]}")
        if _moved:
            _notes.append(f"التاريخ {_moved[0]} ← {_moved[1]}")
        if _moved_src:
            _notes.append(f"الحساب {_moved_src[0]} ← {_moved_src[1]}")
            if _kept:
                _notes.append(_KEPT_NOTE.format(_moved_src[0],
                                                "، ".join(_kept[:5])))
        elif _settled:
            _notes.append("الأطقم إلى الحساب المختار")
        if _desc_moved:
            _notes.append("البيان")
        if _disc_moved:
            _notes.append("الخصم")
        if _vat_moved:
            _notes.append(_VAT_NOTE[vat])
        if _notes:
            log_action(conn, username, "update", "invoices", invoice_id,
                       f"تعديل {inv['invoice_no']}: " + " · ".join(_notes))
            _de.record(conn, "invoices", invoice_id, username, _before,
                       doc_no=inv["invoice_no"] or "",
                       entry_id=inv["entry_id"], kind="inplace",
                       before_html=_before_html,
                       note=" · ".join(_notes))
        _chain_guard(conn, invoice_id, _wos_before, _bad_before)
        _resync_wos(conn, _wos_before + _invoice_wos(conn, invoice_id),
                    username)
        # 5.12.133: والإجماليات كما هي الآن — كانت الشاشة تقول «الوزن 0.00»
        _now = conn.execute("SELECT * FROM invoices WHERE id=?",
                            (invoice_id,)).fetchone()
        return {"id": invoice_id, "invoice_no": inv["invoice_no"],
                "added": [], "updated": [], "removed": [],
                "stock_touched": [], "stock_stale": [], "notes": _notes,
                "total_weight": float(_now["total_weight"] or 0),
                "total_wages": float(_now["total_wages"] or 0),
                "vat": float(_now["vat_amount"] or 0),
                "grand_total": float(_now["grand_total"] or 0),
                "vat_applied": bool(_now["vat_applied"]),
                "customer_name": ent["name"], "moved_date": _moved,
                "moved_source": _moved_src, "moved_customer": _moved_cust,
                "delta_weight": 0.0, "delta_wages": 0.0,
                "entry_id": inv["entry_id"],
                "unchanged": not _notes}

    # ── إجماليات الفاتورة: تُحسب من بنودها بعد التعديل ──
    # **لماذا لا نجمع الفروق**: `القديم + الفرق` يفترض أن إجمالي
    # الفاتورة كان مطابقاً لمجموع بنودها. فإن كان بينهما فرق لأي سبب
    # سابق، ورثه الإجمالي الجديد وتفاقم مع كل تعديل — فيظهر للمستخدم
    # وزن لا يطابق ما يراه في شاشة التعديل، ولو لم يمسّ الوزن أصلاً.
    # الحساب من البنود يجعل الإجمالي **هو** مجموعها بالتعريف، ويصحّح
    # أي انحراف سابق من تلقاء نفسه.
    row = conn.execute(
        "SELECT COALESCE(SUM(registered_weight),0) w,"
        " COALESCE(SUM(wages),0) g FROM invoice_items WHERE invoice_id=?",
        (invoice_id,)).fetchone()
    tw = round(float(row["w"] or 0), 3)
    tg = round(float(row["g"] or 0), 2)
    # والفرق المُرحَّل للقيد يُشتقّ من الإجمالي الجديد لا العكس، فيبقى
    # القيد موافقاً للفاتورة تماماً.
    dw = round(tw - float(inv["total_weight"] or 0), 3)
    dg = round(tg - float(inv["total_wages"] or 0), 2)
    dvat = round(gold_math.wages_vat(dg), 2) if vat else 0.0
    tvat = round(float(inv["vat_amount"] or 0) + dvat, 2)
    tgrand = round(tg + tvat, 2)
    conn.execute(
        "UPDATE invoices SET total_weight=?, total_wages=?,"
        " vat_amount=?, grand_total=?" +
        (", description=?" if description is not None else "") +
        " WHERE id=?",
        ((tw, tg, tvat, tgrand, description, invoice_id)
         if description is not None
         else (tw, tg, tvat, tgrand, invoice_id)))
    if _vat_moved:                      # الضريبة من الأجور كلها لا فرقاً
        tvat, tgrand = _apply_vat_totals(conn, invoice_id, vat)

    # ── أسطر القيد تُبنى من البنود بعد التعديل ──
    # كانت تُضرب بنسبة التغيّر — يصحّ ذلك ومخزن الفاتورة واحد. أما
    # وكل طقمٍ يخرج من حسابه، فطقمٌ يُضاف من مخزنٍ آخر لا تُصيبه نسبة؛
    # فيُكتب القيد بالقاعدة التي أنشأته، ويبقى قيداً واحداً برقمه.
    _aw = _rebuild_invoice_entry(conn, invoice_id)
    # حركة صندوق الكسر تُكتب من الإجمالي **بعد** التعديل لا بفرقه:
    # استبدالٌ لسطرٍ واحد، فلا يتراكم خصمان لفاتورةٍ عُدِّلت مرتين.
    _sync_scrap_moves(conn, invoice_id, _scrap_acc(conn, _aw, _src),
                      _karat, _scrap_weight(conn, _aw), kind)

    # صفحة الفاتورة على الجوال صارت غير مطابقة لها: تُعلَّم لتُعاد
    # كتابتها عقب الترحيل. والرمز المطبوع لا يتغيّر — المسار نفسه
    # يُعاد رفعه، فورقة العميل تبقى صحيحة وتعرض الجديد.
    try:
        from services import invoice_share
        invoice_share.invalidate(conn, invoice_id)
    except Exception:
        pass

    _notes = ([f"الطرف {_moved_cust[0]} ← {_moved_cust[1]}"]
              if _moved_cust else [])
    if _desc_moved:
        _notes.append("البيان")
    if _disc_moved:
        _notes.append("الخصم")
    if _vat_moved:
        _notes.append(_VAT_NOTE[vat])
    if _kept:
        _notes.append(_KEPT_NOTE.format(_moved_src[0], "، ".join(_kept[:5])))
    _mv = f" · التاريخ {_moved[0]} ← {_moved[1]}" if _moved else ""
    if _vat_moved:
        _mv += f" · {_VAT_NOTE[vat]}"
    if _disc_moved:
        _mv += " · الخصم"
    if _moved_cust:
        _mv += f" · الطرف {_moved_cust[0]} ← {_moved_cust[1]}"
    if _moved_src:
        _mv += f" · الحساب {_moved_src[0]} ← {_moved_src[1]}"
    log_action(conn, username, "update", "invoices", invoice_id,
               f"تعديل {inv['invoice_no']} في مكانه: +{len(added)} · "
               f"~{len(updated)} · -{len(removed)} · "
               f"وزن {_nf.f2(dw, sep=False, sign=True)} · أجور {_nf.f2(dg, sep=False, sign=True)}{_mv}")
    _de.record(conn, "invoices", invoice_id, username, _before,
               doc_no=inv["invoice_no"] or "", entry_id=inv["entry_id"],
               kind="inplace", before_html=_before_html,
               note=f"+{len(added)} · ~{len(updated)} · -{len(removed)}"
                    + _mv)
    _chain_guard(conn, invoice_id, _wos_before, _bad_before)
    if kind == "sale_return":
        # 5.12.100: الخزنة بالأرقام — وزن الشراء/المرتجع المعدَّل على بطاقته
        for li in new_lines:
            if not li.get("wage_only") and is_last_movement(
                    conn, li["wo"]["id"], invoice_id):
                _numeric_keep_weight(conn, li["wo"], li["weight"], username,
                                     trade_of(inv), li.get("parts"))
            if not li.get("wage_only"):
                _born_weight(conn, li["wo"]["id"], invoice_id, li, username,
                             trade_of(inv))
    _resync_wos(conn, _wos_before + _invoice_wos(conn, invoice_id),
                username)
    return {"id": invoice_id, "invoice_no": inv["invoice_no"],
            "moved_date": _moved, "moved_source": _moved_src,
            "moved_customer": _moved_cust,
            "source_account_id": _src, "scrap_karat": _karat,
            "added": added, "updated": updated, "removed": removed,
            "stock_touched": sorted(set(touched)),
            "stock_stale": sorted(set(stale) - set(touched)),
            "notes": _notes,
            "delta_weight": dw, "delta_wages": dg,
            "total_weight": tw, "total_wages": tg, "vat": tvat,
            "grand_total": tgrand, "entry_id": inv["entry_id"],
            "customer_name": ent["name"], "vat_applied": vat}


def _adjust_invoice_entry(conn, inv, kind, internal, dw, dg, dvat):
    """يضيف الفرق الصافي لأسطر قيد الفاتورة القائم.

    **المبدأ**: لا نفترض بنية أسطر معيّنة — نقرأ القيد كما هو ونزيد
    كل سطر **بنسبة حصته الحالية**. فالقيد يبقى بشكله الأصلي ويظل
    متوازناً بالضرورة، مهما اختلفت حسابات البيع عن المرتجع.

    السطر الذي يحمل وزناً يتحرّك بفرق الوزن، والذي يحمل نقداً يتحرّك
    بفرق الأجور — كلٌّ بإشارته الأصلية (مدين يبقى مديناً).
    """
    entry_id = inv["entry_id"]
    if not entry_id:
        raise ValueError("الفاتورة بلا قيد محاسبي — تعذّر التعديل")

    rows = [dict(r) for r in conn.execute(
        "SELECT id, gold_debit gd, gold_credit gc,"
        " cash_debit cd, cash_credit cc"
        " FROM journal_lines WHERE entry_id=?", (entry_id,))]
    if not rows:
        raise ValueError("قيد الفاتورة بلا أسطر — تعذّر التعديل")

    old_w = round(float(inv["total_weight"] or 0), 3)
    old_g = round(float(inv["total_wages"] or 0), 2)
    old_v = round(float(inv["vat_amount"] or 0), 2)
    old_cash = round(old_g + old_v, 2)
    new_w = round(old_w + dw, 3)
    new_cash = round(old_cash + dg + dvat, 2)

    # ══ النسبة من القيد نفسه لا من إجمالي الفاتورة المخزَّن ══
    # **الخلل الذي كان**: المعامل كان «الجديد ÷ إجمالي الفاتورة
    # المخزَّن»، فيفترض أن القيد يساوي ذلك الإجمالي. فإن افترقا لأي
    # سببٍ سابق (فاتورةٌ إجماليها ٦٣٠ وقيدها ١٠٠) ضُرب القيد الصحيح
    # في نسبةٍ خاطئة: ١٠٠ × ١٠٠÷٦٣٠ = ١٥٫٨٧ — ثم تتراكم مع كل تعديل
    # حتى صار قيدُ فاتورةٍ وزنها ٥٠ جراماً ٧٫٩٣٦ في مديونية العميل.
    # الآن: المعامل = الهدف ÷ ما في سطر الجهة فعلاً، فيخرج القيد
    # مساوياً للفاتورة تماماً أياً كان ما سبق — ويُصحَّح الانحراف.
    cur_w, cur_cash = old_w, old_cash
    try:
        ent_acc = conn.execute(
            "SELECT account_id FROM entities WHERE id=?",
            (inv["customer_id"],)).fetchone()
        if ent_acc:
            j = conn.execute(
                "SELECT COALESCE(SUM(gold_debit+gold_credit),0) g,"
                " COALESCE(SUM(cash_debit+cash_credit),0) c"
                " FROM journal_lines WHERE entry_id=? AND account_id=?",
                (entry_id, ent_acc["account_id"])).fetchone()
            if j and abs(float(j["g"] or 0)) > 1e-9:
                cur_w = round(float(j["g"]), 3)
            if j and abs(float(j["c"] or 0)) > 1e-9:
                cur_cash = round(float(j["c"]), 2)
    except Exception:
        pass

    # معامل التغيّر: نسبة الهدف لما في القيد في كل بُعد
    kw = (new_w / cur_w) if abs(cur_w) > 1e-9 else None
    kc = (new_cash / cur_cash) if abs(cur_cash) > 1e-9 else None
    if kw is not None and abs(kw - 1.0) < 1e-12:
        kw = None
    if kc is not None and abs(kc - 1.0) < 1e-12:
        kc = None

    if kw is None and abs(cur_w) <= 1e-9 and abs(new_w) > 0.001:
        raise ValueError(
            "تعذّر تعديل وزن فاتورة رصيدها الأصلي صفر — "
            "احذف الفاتورة وأعد إدخالها")
    if kc is None and abs(cur_cash) <= 1e-9 and abs(new_cash) > 0.01:
        raise ValueError(
            "تعذّر تعديل أجور فاتورة أجورها الأصلية صفر — "
            "احذف الفاتورة وأعد إدخالها")

    for r in rows:
        gd, gc = float(r["gd"] or 0), float(r["gc"] or 0)
        cd, cc = float(r["cd"] or 0), float(r["cc"] or 0)
        if kw is not None:
            gd, gc = round(gd * kw, 3), round(gc * kw, 3)
        if kc is not None:
            cd, cc = round(cd * kc, 2), round(cc * kc, 2)
        conn.execute(
            "UPDATE journal_lines SET gold_debit=?, gold_credit=?,"
            " cash_debit=?, cash_credit=? WHERE id=?",
            (gd, gc, cd, cc, r["id"]))

    # التحقق: القيد ما زال متوازناً بعد التعديل
    chk = conn.execute(
        "SELECT ROUND(SUM(gold_debit-gold_credit),3) g,"
        " ROUND(SUM(cash_debit-cash_credit),2) c"
        " FROM journal_lines WHERE entry_id=?", (entry_id,)).fetchone()
    if abs(chk["g"] or 0) > 0.011 or abs(chk["c"] or 0) > 0.011:
        raise ValueError(
            f"اختلّ توازن القيد بعد التعديل "
            f"(ذهب {chk['g']} · نقد {chk['c']}) — أُلغيت العملية")
    # تعديلٌ مشروع لمبالغ قيدٍ قائم: يُوسَم ليُعاد ختمه في سلسلة
    # البصمات عند إغلاق المعاملة، وإلا ظهر التعديل السليم «عبثاً».
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass
    return True
