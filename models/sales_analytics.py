# -*- coding: utf-8 -*-
"""تحليل مبيعات العملاء (Sales Analytical Dashboard).

أداة رقابة إدارية بأربع لوحات لكل عميل خلال فترة:

* **المبيعات**: إجمالي فواتير البيع (وزناً وأجوراً وعدداً).
* **المرتجعات**: إجمالي فواتير المرتجع.
* **المباع الفعلي (Net Sold)**: أرقام الباركود المباعة التي لم تُرتجع
  لنفس العميل — يُحسب باستبعاد أرقام باركود المرتجعات من المبيعات.
* **التحصيل**: إجمالي المقبوض نقداً وذهباً من سندات القبض للعميل.

5.12.51: **الإلغاء ليس مرتجعاً**. نقلُ فاتورةٍ إلى جهةٍ أخرى وتعديلُ
بنودها وعكسُ نوعها وإلغاؤها تُصدر كلها «فاتورةً مقابلة» تعكس أثرها —
فكان الطقم يظهر في «المرتجع» ويختفي من «المباع الفعلي» وهو لم يُرتجع
قط. الآن الفاتورة الملغاة بعكس ومستندُ عكسها خارج اللوحات كلها
(`reversal.live`)، والفاتورة الجديدة (بعد النقل أو التعديل) هي المعدودة.

كل لوحة لها تفاصيل قابلة للعرض (الباركود والوزن المقيد).

5.12.142: **قسمان** — «المبيعات» كما هي، و«المشتريات» باللوحات نفسها
والقواعد نفسها على شاشة «المشتريات/مرتجع المشتريات»: إجمالي المشتريات ·
مرتجعها · المشترى الفعلي (الصافي لكل باركود) · السداد لهم (سندات الصرف).
كل دالةٍ هنا تأخذ `side`: `SALE` (الأصل) أو `BUY`.
"""
import re

from models import reversal as _rv
from services import numfmt as _nf

# اللوحات التي تفاصيلها أرقام باركود — فتقبل «الفرز» بلا تكرار
MERGEABLE = ("sales", "returns", "net_sold")
OPENING_LABEL = "رصيد افتتاحي"
# 5.0.2: الرقمان التجميعيان (00010 و0010) سطرٌ واحد في المباع الفعلي —
# 5.0.3: باسمهما «00010/0010» (بخطٍّ أصغر في خانته) بدل «ايطاليات»
ITALIAN_LABEL = "00010/0010"

# ══ 5.12.142: القسمان — المبيعات والمشتريات ══
SALE, BUY = "sale", "purchase"
# اتجاه البضاعة في جدول الفواتير (`models.invoices`): المشتريات تُدخل
# الطقم كالمرتجع، ومرتجعها يُخرجه كالبيع — والعمود `trade` يفرّق بينهما
_KIND = {SALE: {"sales": "sale", "returns": "sale_return"},
         BUY: {"sales": "sale_return", "returns": "sale"}}
_VOUCHER = {SALE: "receipt", BUY: "payment"}     # تحصيلٌ منهم · سدادٌ لهم
# اختيار «فرز» المحفوظ لكل قسم — واحدٌ في البرنامج ورابط المدير
MERGE_PREF = {SALE: "sales_analytics_merged", BUY: "purchase_analytics_merged"}

# مسمّيات كل قسم — يقرؤها البرنامج والورقة ورابط المدير من هنا وحدها
SIDES = {
    SALE: {
        "tab": "المبيعات", "party": "العميل",
        "title": "لوحة تحليل مبيعات العملاء — رقابة إدارية",
        "pick": "اكتب اسم العميل…",
        "ask": "اختر العميل أولاً",
        "wait": "اختر عميلاً لعرض رصيده",
        "panels": (("sales", "إجمالي المبيعات"),
                   ("returns", "إجمالي المرتجعات"),
                   ("net_sold", "إجمالي المباع الفعلي"),
                   ("collection", "إجمالي التحصيل")),
        "report": {"sales": "المصروف (المبيعات)",
                   "net_sold": "المباع الصافي"},
        "report_menu": "تقرير — المصروف والمرتجع والصافي بأرقامها فقط",
        "net_note": "المصروف − المرتجع",
        "doc": "تقرير المبيعات", "voucher": "سند قبض",
        "print": {"sales": "المصروف", "returns": "المرتجع",
                  "net_sold": "المباع الصافي", "collection": "السداد"},
        "bulk_tip": "الرقمان التجميعيان 00010 و0010 معاً: ما صُرف منهما"
                    " ناقص ما رجع منهما"},
    BUY: {
        "tab": "المشتريات", "party": "المورد",
        "title": "لوحة تحليل المشتريات من الموردين — رقابة إدارية",
        "pick": "اكتب اسم المورد…",
        "ask": "اختر المورد أولاً",
        "wait": "اختر مورداً لعرض رصيده",
        "panels": (("sales", "إجمالي المشتريات"),
                   ("returns", "إجمالي مرتجع المشتريات"),
                   ("net_sold", "إجمالي المشترى الفعلي"),
                   ("collection", "إجمالي السداد")),
        "report": {"sales": "المستلم (المشتريات)",
                   "net_sold": "المشترى الصافي"},
        "report_menu": "تقرير — المستلم والمرتجع والصافي بأرقامها فقط",
        "net_note": "المستلم − المرتجع",
        "doc": "تقرير المشتريات", "voucher": "سند صرف",
        "print": {"sales": "المشتريات", "returns": "مرتجع المشتريات",
                  "net_sold": "المشترى الصافي", "collection": "السداد له"},
        "bulk_tip": "الرقمان التجميعيان 00010 و0010 معاً: ما اشتُري منهما"
                    " ناقص ما رُدّ منهما"},
}


def side_of(value):
    """القسم من أي قيمةٍ وردت (رابطٌ أو خيار طباعة) — والأصل المبيعات."""
    return BUY if str(value or "") in (BUY, "buy") else SALE


def parties(conn, side=SALE):
    """من يُختار في القسم: العملاء للمبيعات كما كانت، والموردون للمشتريات —
    ومعهم كل جهةٍ سُجّلت لها فاتورة مشتريات أياً كان نوعها (عميلٌ اشترينا
    منه مثلاً). والجهات الداخلية تحويلٌ لا بيعٌ ولا شراء."""
    from models import entities
    rows = [e for e in entities.list_entities(conn) if not e["is_internal"]]
    if side_of(side) == SALE:
        return [e for e in rows if e["entity_type"] == "customer"]
    ids = bought_from(conn)
    return [e for e in rows
            if e["entity_type"] == "supplier" or e["id"] in ids]


def bought_from(conn):
    """{معرّفات من سُجّلت لهم فاتورة من شاشة المشتريات أو مرتجعها}."""
    if not _rv._has_trade(conn):
        return set()
    return {r[0] for r in conn.execute(
        "SELECT DISTINCT customer_id FROM invoices WHERE is_deleted=0"
        " AND trade='purchase'")}


def balance(conn, party_id):
    """(ذهب، نقد) رصيد حساب الجهة في الدليل — مدينٌ موجب."""
    acc = conn.execute("SELECT account_id FROM entities WHERE id=?",
                       (party_id,)).fetchone()
    if not acc or not acc["account_id"]:
        return 0.0, 0.0
    r = conn.execute(
        "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
        " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " WHERE e.is_deleted=0 AND l.account_id=?",
        (acc["account_id"],)).fetchone()
    return round(r["g"], 2), round(r["c"], 2)


def balance_text(gold, cash, karat, side=SALE, fmt=_nf.f2):
    """(النص، الحالة) لسطر «الرصيد المتبقي» — واحدٌ في الشاشة والرابط.

    `gold` بعيار العرض، والمدين موجب. وفي «المشتريات» لكل رقمٍ حالته بجانبه
    — «له» ما بقي للمورد علينا و«عليه» ما زاد من سدادنا أو مرتجعنا: قد يكون
    الذهب له والنقد عليه في آنٍ واحد. فلا حالة واحدة للاثنين."""
    if side == BUY:
        def one(v, unit):
            return (f"{fmt(abs(v))} {unit}" + (
                "" if abs(v) < 0.005 else " (له)" if v < 0 else " (عليه)"))
        return ("الرصيد المتبقي للمورد — ذهب: "
                f"{one(gold, f'جم عيار {karat}')}   |   "
                f"نقد: {one(cash, 'ريال')}", "")
    return (f"الرصيد المتبقي على العميل — ذهب: {fmt(gold)} جم عيار {karat}"
            f"   |   نقد: {fmt(cash)} ريال",
            "مدين/عليه" if (gold > 0 or cash > 0) else "دائن/له")



def _shown(no):
    """الباركود كما يُعرض — سطر الذهب بالوزن «بالوزن» (5.12.53)."""
    from models.inventory import shown_no
    return shown_no(no)

def _is_bulk(wo_no):
    from models.inventory import is_bulk_no
    return is_bulk_no(wo_no)


def _period_clause(alias, date_from, date_to, params):
    clause = ""
    if date_from:
        clause += f" AND {alias}>=?"
        params.append(date_from)
    if date_to:
        clause += f" AND {alias}<=?"
        params.append(date_to)
    return clause


def _opening_weight(conn, customer_id, date_from=None, date_to=None,
                    side=SALE):
    """وزن الرصيد الافتتاحي ضمن الفترة — صفر خارجها."""
    r = opening_balance_row(conn, customer_id, date_from, date_to, side)
    return round(float(r["weight"]) if r else 0.0, 3)


def sales_panel(conn, customer_id, date_from=None, date_to=None, side=SALE):
    p = [customer_id, _KIND[side]["sales"]]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(DISTINCT i.id) n, COALESCE(SUM(i.total_weight),0) w,"
        " COALESCE(SUM(i.total_wages),0) g"
        " FROM invoices i WHERE i.customer_id=? AND i.kind=?"
        " AND i.is_deleted=0" + _rv.live(conn, trade=side) + c, p).fetchone()
    ob = _opening_weight(conn, customer_id, date_from, date_to, side)
    # الرصيد الافتتاحي جزء من إجمالي ما على العميل، فيُضاف للوزن
    return {"opening": ob, "count": r["n"], "weight": round(round(r["w"] + ob, 3), 3),
            "wages": round(r["g"], 2)}


def returns_panel(conn, customer_id, date_from=None, date_to=None, side=SALE):
    p = [customer_id, _KIND[side]["returns"]]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(DISTINCT i.id) n, COALESCE(SUM(i.total_weight),0) w,"
        " COALESCE(SUM(i.total_wages),0) g"
        " FROM invoices i WHERE i.customer_id=? AND i.kind=?"
        " AND i.is_deleted=0" + _rv.live(conn, trade=side) + c, p).fetchone()
    return {"count": r["n"], "weight": round(r["w"], 3),
            "wages": round(r["g"], 2)}


def _sold_items(conn, customer_id, date_from, date_to, side=SALE):
    """أرقام الباركود المباعة (الباركود، الوزن المقيد، رقم الفاتورة)."""
    p = [customer_id, _KIND[side]["sales"]]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    return conn.execute(
        "SELECT w.work_order_no wo, it.work_order_id wid,"
        " it.registered_weight rw, i.invoice_no inv"
        " FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.customer_id=? AND i.kind=? AND i.is_deleted=0"
        + _rv.live(conn, trade=side) + c, p).fetchall()


def _returned_wo_ids(conn, customer_id, date_from, date_to):
    """مجموعة أرقام الباركود المُرتجعة لنفس العميل."""
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    rows = conn.execute(
        "SELECT DISTINCT it.work_order_id wid FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " WHERE i.customer_id=? AND i.kind='sale_return' AND i.is_deleted=0"
        + _rv.live(conn) + c, p).fetchall()
    return {r["wid"] for r in rows}


def _net_by_wo(conn, customer_id, date_from, date_to, side=SALE):
    """صافي كل باركود = وزن مبيعاته − وزن مرتجعاته.

    الاستبعاد الكامل للرقم عند وجود أي مرتجع كان يُخفي الجزء المتبقي
    مباعاً. الصحيح محاسبياً هو **الصافي**: لو بيع 00010 بـ20 جم ورُدّ
    منه 5 جم فالمباع الفعلي 15 جم لا صفر.
    """
    sold = _sold_items(conn, customer_id, date_from, date_to, side)
    p = [customer_id, _KIND[side]["returns"]]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    # التجميع **بالباركود** لا بمعرّف السجل: الرقم التجميعي
    # قد يُشار إليه بأكثر من سجل (توريد قديم · طقم مرتجع مُنشأ)،
    # فالتجميع بالمعرّف يُفوّت مرتجعاته ويُظهر المباع كاملاً.
    ret = conn.execute(
        "SELECT w.work_order_no wno,"
        " COALESCE(SUM(it.registered_weight),0) rw"
        " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
        " LEFT JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.customer_id=? AND i.kind=? AND i.is_deleted=0"
        + _rv.live(conn, trade=side) + c + " GROUP BY w.work_order_no",
        p).fetchall()
    ret_w = {r["wno"]: float(r["rw"] or 0) for r in ret}

    agg = {}
    bulk_sold = 0.0
    for it in sold:
        k = it["wo"]          # الباركود هو المفتاح
        if _is_bulk(k):
            bulk_sold += float(it["rw"] or 0)
            continue
        a = agg.setdefault(k, {"wo": it["wo"], "sold": 0.0, "ref": it["inv"]})
        a["sold"] += float(it["rw"] or 0)
    out = []
    for wno, a in agg.items():
        net = round(a["sold"] - ret_w.get(wno, 0.0), 3)
        if abs(net) > 0.001:
            out.append({"wo": _shown(a["wo"]), "weight": net, "ref": a["ref"],
                        "sold": round(a["sold"], 3),
                        "returned": round(ret_w.get(wno, 0.0), 3)})
    out.sort(key=lambda x: str(x["wo"]))
    # ══ «00010/0010» (5.0.2): الرقمان سطرٌ واحد في آخر الجدول ══
    # الرقمان رصيدٌ وزنيٌّ واحد بطبيعته لا قطعتان: يُجمع ما صُرف منهما
    # في الفترة (لوحة المبيعات) ويُطرح ما رجع منهما فيها (لوحة
    # المرتجعات) — ولو رجع في الفترة ما صُرف قبلها — فيظهر الفارق.
    bulk_ret = sum(w for k, w in ret_w.items() if _is_bulk(k))
    if abs(bulk_sold) > 0.0005 or abs(bulk_ret) > 0.0005:
        out.append({"wo": ITALIAN_LABEL,
                    "weight": round(bulk_sold - bulk_ret, 3),
                    "ref": "00010 + 0010",
                    "sold": round(bulk_sold, 3),
                    "returned": round(bulk_ret, 3), "italian": True})
    return out


def opening_balance_row(conn, customer_id, date_from=None, date_to=None,
                        side=SALE):
    """الرصيد الافتتاحي للعميل — **ضمن نطاق التاريخ المحدد**.

    كان يظهر مثبتاً في كل فترة مهما تغيّر التاريخ، وهذا خطأ: القيد
    الافتتاحي له تاريخ محدد، فلا يجوز إظهاره في فترة لا يقع فيها —
    وإلا اختلّت مقارنة الفترات.

    وفي «المشتريات» ما لهم علينا موجب (دائن). ورصيد **العميل** الذي اشترينا
    منه مكانه قسم المبيعات وحده — فلا يُعدّ الرصيد الواحد في القسمين.
    """
    r = conn.execute(
        "SELECT e.account_id, e.entity_type FROM entities e WHERE e.id=?",
        (customer_id,)).fetchone()
    if not r or not r["account_id"]:
        return None
    if side == BUY and r["entity_type"] == "customer":
        return None
    # القاعدة الموحّدة (`models.entry_kind`): كان يُقرأ من البيان وحده،
    # فيسقط القيد اليومي المقابل للأرصدة الافتتاحية وقيدُ فتح السنة
    from models import entry_kind as _ek
    g, c = _ek.opening_part(conn, r["account_id"], date_from, date_to)
    if abs(g) < 0.001 and abs(c) < 0.01:
        return None
    if side == BUY:
        g, c = -g + 0.0, -c + 0.0
    return {"wo": OPENING_LABEL, "weight": g, "cash": c, "ref": "—"}


def net_sold_panel(conn, customer_id, date_from=None, date_to=None,
                   side=SALE):
    """المباع الفعلي = صافي وزن كل باركود بعد خصم مرتجعاته."""
    net = _net_by_wo(conn, customer_id, date_from, date_to, side)
    return {"count": len(net),
            "weight": round(sum(x["weight"] for x in net), 3),
            "returned_excluded": 0}


def collection_panel(conn, customer_id, date_from=None, date_to=None,
                     side=SALE):
    """إجمالي التحصيل من سندات القبض للعميل (نقداً وذهباً بمعادل 18) —
    وفي «المشتريات» ما سدّدناه للمورد من سندات الصرف."""
    p = [customer_id, _VOUCHER[side]]
    c = _period_clause("v.voucher_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(v.cash_amount),0) cash,"
        " COALESCE(SUM(v.gold_equiv18),0) gold"
        " FROM vouchers v WHERE v.customer_id=? AND v.kind=?"
        " AND v.is_deleted=0" + c, p).fetchone()
    return {"count": r["n"], "cash": round(r["cash"], 2),
            "gold": round(r["gold"], 3)}


def _wo_key(wo):
    """ترتيبٌ طبيعي لأرقام الباركود: 2 قبل 10، و00002 قبل 00010."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t)
            for t in re.split(r"(\d+)", str(wo or "")) if t]


def merge_by_wo(rows):
    """«فرز» (4.72): كل باركود سطرٌ واحد بمجموع أوزانه.

    أخذ العميل 1 و2 ثم ردّ 2 ثم أخذه ثانيةً: لوحة المبيعات تسرد
    1 · 2 · 2 (سطراً لكل بند فاتورة)، والفرز يعرض 1 · 2 — الرقمين اللذين
    أخذ منهما — ووزن 2 مجموع ما أخذه منه. فإجمالي اللوحة لا يتغيّر.
    الرصيد الافتتاحي ليس باركود: يبقى سطره أولاً كما هو.
    """
    head, agg, tail = [], {}, []
    for r in rows:
        if r.get("wo") == OPENING_LABEL:
            head.append(r)
            continue
        if r.get("wo") == ITALIAN_LABEL:
            tail.append(r)        # سطر 00010/0010 آخر الجدول دائماً
            continue
        a = agg.setdefault(str(r["wo"]), {"wo": r["wo"], "weight": 0.0,
                                          "ref": r.get("ref")})
        a["weight"] += float(r.get("weight") or 0)
    out = sorted(agg.values(), key=lambda x: _wo_key(x["wo"]))
    for a in out:
        a["weight"] = round(a["weight"], 3)
    return head + out + tail


def panel_details(conn, panel, customer_id, date_from=None, date_to=None,
                  merged=False, side=SALE):
    """تفاصيل لوحة معيّنة: قائمة (الباركود، الوزن المقيد).

    للوحة التحصيل تُعاد قائمة سندات القبض (الرقم، النقد، الذهب).
    `merged`: أرقام الباركود بلا تكرار بأوزانها وحدها (`merge_by_wo`).
    """
    rows = _panel_rows(conn, panel, customer_id, date_from, date_to,
                       side_of(side))
    if merged and panel in MERGEABLE:
        return merge_by_wo(rows)
    return rows


def _panel_rows(conn, panel, customer_id, date_from=None, date_to=None,
                side=SALE):
    if panel == "sales":
        rows = _sold_items(conn, customer_id, date_from, date_to, side)
        out = [{"wo": _shown(r["wo"]), "weight": round(r["rw"], 3),
                "ref": r["inv"]} for r in rows]
        # الرصيد الافتتاحي سطر واضح في أعلى القائمة
        ob = opening_balance_row(conn, customer_id, date_from, date_to, side)
        if ob:
            out.insert(0, ob)
        return out
    if panel == "returns":
        p = [customer_id, _KIND[side]["returns"]]
        c = _period_clause("i.invoice_date", date_from, date_to, p)
        rows = conn.execute(
            "SELECT w.work_order_no wo, it.registered_weight rw,"
            " i.invoice_no inv FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id"
            " JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE i.customer_id=? AND i.kind=?"
            " AND i.is_deleted=0" + _rv.live(conn, trade=side) + c,
            p).fetchall()
        return [{"wo": _shown(r["wo"]), "weight": round(r["rw"], 3),
                 "ref": r["inv"]} for r in rows]
    if panel == "net_sold":
        return _net_by_wo(conn, customer_id, date_from, date_to, side)
    if panel == "collection":
        p = [customer_id, _VOUCHER[side]]
        c = _period_clause("v.voucher_date", date_from, date_to, p)
        rows = conn.execute(
            "SELECT v.voucher_no vn, v.cash_amount cash, v.gold_equiv18 gold,"
            " v.voucher_date d FROM vouchers v"
            " WHERE v.customer_id=? AND v.kind=? AND v.is_deleted=0"
            + c, p).fetchall()
        # عمودان مستقلان: التحصيل ذهباً والتحصيل نقداً
        return [{"wo": r["vn"], "weight": round(r["gold"], 2),
                 "cash": round(r["cash"], 2),
                 "ref": f"{_nf.f2(r['cash'])}"} for r in rows]
    return []


def wo_places(conn, wo_nos):
    """{الباركود: «في الخزنة» · «عند فلان» · «بعضه في الخزنة وبعضه عند
    فلان»} — أين الطقم **الآن** (5.11.3، للمرتجعات خاصة: هل عاد إلى
    الخزنة أم خرج إلى جهةٍ أخرى بعد رجوعه).

    من `set_lookup.where_now` نفسها التي تعرضها «حركة الطقم» — فيطابق
    الجوابان. الرقمان التجميعيان وسطر الرصيد الافتتاحي بلا مكان."""
    from models import set_lookup
    out = {}
    for no in dict.fromkeys(str(x or "").strip() for x in wo_nos or ()):
        if not no or no in (ITALIAN_LABEL, OPENING_LABEL):
            continue
        r = conn.execute("SELECT * FROM work_orders WHERE work_order_no=?"
                         " AND is_deleted=0 ORDER BY id DESC LIMIT 1",
                         (no,)).fetchone()
        if r is None:
            continue
        try:
            if r["is_bulk"]:
                continue
        except (KeyError, IndexError):
            pass
        try:
            out[no] = set_lookup.where_now(conn, r)["label"]
        except Exception:                        # noqa: BLE001
            continue
    return out


def report_net(panels):
    """الصافي بالمعادلة وحدها (عرض «تقرير»): المصروف − المرتجع.

    التفصيلي يحسب الصافي باركودٍ برقم (مرتجعُ طقمٍ بِيع قبل الفترة
    لا يُطرح من مبيعاتها)؛ والتقرير يقرأ الرقمين كما في لوحتيهما — ما
    صُرف في الفترة ناقص ما رجع فيها — فيطابق ما يحسبه المستخدم بيده.
    """
    s = float(panels["sales"]["weight"] or 0)
    r = float(panels["returns"]["weight"] or 0)
    return {"count": None, "weight": round(s - r, 3),
            "returned_excluded": 0}


def all_panels(conn, customer_id, date_from=None, date_to=None, side=SALE):
    a = (conn, customer_id, date_from, date_to, side_of(side))
    return {"sales": sales_panel(*a), "returns": returns_panel(*a),
            "net_sold": net_sold_panel(*a),
            "collection": collection_panel(*a)}
