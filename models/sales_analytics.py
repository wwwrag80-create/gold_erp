# -*- coding: utf-8 -*-
"""تحليل مبيعات العملاء (Sales Analytical Dashboard).

أداة رقابة إدارية بأربع لوحات لكل عميل خلال فترة:

* **المبيعات**: إجمالي فواتير البيع (وزناً وأجوراً وعدداً).
* **المرتجعات**: إجمالي فواتير المرتجع.
* **المباع الفعلي (Net Sold)**: أرقام التشغيل المباعة التي لم تُرتجع
  لنفس العميل — يُحسب باستبعاد أرقام تشغيل المرتجعات من المبيعات.
* **التحصيل**: إجمالي المقبوض نقداً وذهباً من سندات القبض للعميل.

5.12.51: **الإلغاء ليس مرتجعاً**. نقلُ فاتورةٍ إلى جهةٍ أخرى وتعديلُ
بنودها وعكسُ نوعها وإلغاؤها تُصدر كلها «فاتورةً مقابلة» تعكس أثرها —
فكان الطقم يظهر في «المرتجع» ويختفي من «المباع الفعلي» وهو لم يُرتجع
قط. الآن الفاتورة الملغاة بعكس ومستندُ عكسها خارج اللوحات كلها
(`reversal.live`)، والفاتورة الجديدة (بعد النقل أو التعديل) هي المعدودة.

كل لوحة لها تفاصيل قابلة للعرض (رقم التشغيل والوزن المقيد).
"""
import re

from models import reversal as _rv
from services import numfmt as _nf

# اللوحات التي تفاصيلها أرقام تشغيل — فتقبل «الفرز» بلا تكرار
MERGEABLE = ("sales", "returns", "net_sold")
OPENING_LABEL = "رصيد افتتاحي"
# 5.0.2: الرقمان التجميعيان (00010 و0010) سطرٌ واحد في المباع الفعلي —
# 5.0.3: باسمهما «00010/0010» (بخطٍّ أصغر في خانته) بدل «ايطاليات»
ITALIAN_LABEL = "00010/0010"



def _shown(no):
    """رقم التشغيل كما يُعرض — سطر الذهب بالوزن «بالوزن» (5.12.53)."""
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


def _opening_weight(conn, customer_id, date_from=None, date_to=None):
    """وزن الرصيد الافتتاحي ضمن الفترة — صفر خارجها."""
    r = opening_balance_row(conn, customer_id, date_from, date_to)
    return round(float(r["weight"]) if r else 0.0, 3)


def sales_panel(conn, customer_id, date_from=None, date_to=None):
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(DISTINCT i.id) n, COALESCE(SUM(i.total_weight),0) w,"
        " COALESCE(SUM(i.total_wages),0) g"
        " FROM invoices i WHERE i.customer_id=? AND i.kind='sale'"
        " AND i.is_deleted=0" + _rv.live(conn) + c, p).fetchone()
    ob = _opening_weight(conn, customer_id, date_from, date_to)
    # الرصيد الافتتاحي جزء من إجمالي ما على العميل، فيُضاف للوزن
    return {"opening": ob, "count": r["n"], "weight": round(round(r["w"] + ob, 3), 3),
            "wages": round(r["g"], 2)}


def returns_panel(conn, customer_id, date_from=None, date_to=None):
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(DISTINCT i.id) n, COALESCE(SUM(i.total_weight),0) w,"
        " COALESCE(SUM(i.total_wages),0) g"
        " FROM invoices i WHERE i.customer_id=? AND i.kind='sale_return'"
        " AND i.is_deleted=0" + _rv.live(conn) + c, p).fetchone()
    return {"count": r["n"], "weight": round(r["w"], 3),
            "wages": round(r["g"], 2)}


def _sold_items(conn, customer_id, date_from, date_to):
    """أرقام التشغيل المباعة (رقم التشغيل، الوزن المقيد، رقم الفاتورة)."""
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    return conn.execute(
        "SELECT w.work_order_no wo, it.work_order_id wid,"
        " it.registered_weight rw, i.invoice_no inv"
        " FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.customer_id=? AND i.kind='sale' AND i.is_deleted=0"
        + _rv.live(conn) + c, p).fetchall()


def _returned_wo_ids(conn, customer_id, date_from, date_to):
    """مجموعة أرقام التشغيل المُرتجعة لنفس العميل."""
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    rows = conn.execute(
        "SELECT DISTINCT it.work_order_id wid FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " WHERE i.customer_id=? AND i.kind='sale_return' AND i.is_deleted=0"
        + _rv.live(conn) + c, p).fetchall()
    return {r["wid"] for r in rows}


def _net_by_wo(conn, customer_id, date_from, date_to):
    """صافي كل رقم تشغيل = وزن مبيعاته − وزن مرتجعاته.

    الاستبعاد الكامل للرقم عند وجود أي مرتجع كان يُخفي الجزء المتبقي
    مباعاً. الصحيح محاسبياً هو **الصافي**: لو بيع 00010 بـ20 جم ورُدّ
    منه 5 جم فالمباع الفعلي 15 جم لا صفر.
    """
    sold = _sold_items(conn, customer_id, date_from, date_to)
    p = [customer_id]
    c = _period_clause("i.invoice_date", date_from, date_to, p)
    # التجميع **برقم التشغيل** لا بمعرّف السجل: الرقم التجميعي
    # قد يُشار إليه بأكثر من سجل (توريد قديم · طقم مرتجع مُنشأ)،
    # فالتجميع بالمعرّف يُفوّت مرتجعاته ويُظهر المباع كاملاً.
    ret = conn.execute(
        "SELECT w.work_order_no wno,"
        " COALESCE(SUM(it.registered_weight),0) rw"
        " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
        " LEFT JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.customer_id=? AND i.kind='sale_return' AND i.is_deleted=0"
        + _rv.live(conn) + c + " GROUP BY w.work_order_no", p).fetchall()
    ret_w = {r["wno"]: float(r["rw"] or 0) for r in ret}

    agg = {}
    bulk_sold = 0.0
    for it in sold:
        k = it["wo"]          # رقم التشغيل هو المفتاح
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


def opening_balance_row(conn, customer_id, date_from=None, date_to=None):
    """الرصيد الافتتاحي للعميل — **ضمن نطاق التاريخ المحدد**.

    كان يظهر مثبتاً في كل فترة مهما تغيّر التاريخ، وهذا خطأ: القيد
    الافتتاحي له تاريخ محدد، فلا يجوز إظهاره في فترة لا يقع فيها —
    وإلا اختلّت مقارنة الفترات.
    """
    r = conn.execute(
        "SELECT e.account_id FROM entities e WHERE e.id=?",
        (customer_id,)).fetchone()
    if not r or not r["account_id"]:
        return None
    # القاعدة الموحّدة (`models.entry_kind`): كان يُقرأ من البيان وحده،
    # فيسقط القيد اليومي المقابل للأرصدة الافتتاحية وقيدُ فتح السنة
    from models import entry_kind as _ek
    g, c = _ek.opening_part(conn, r["account_id"], date_from, date_to)
    if abs(g) < 0.001 and abs(c) < 0.01:
        return None
    return {"wo": OPENING_LABEL, "weight": g, "cash": c, "ref": "—"}


def net_sold_panel(conn, customer_id, date_from=None, date_to=None):
    """المباع الفعلي = صافي وزن كل رقم تشغيل بعد خصم مرتجعاته."""
    net = _net_by_wo(conn, customer_id, date_from, date_to)
    return {"count": len(net),
            "weight": round(sum(x["weight"] for x in net), 3),
            "returned_excluded": 0}


def collection_panel(conn, customer_id, date_from=None, date_to=None):
    """إجمالي التحصيل من سندات القبض للعميل (نقداً وذهباً بمعادل 18)."""
    p = [customer_id]
    c = _period_clause("v.voucher_date", date_from, date_to, p)
    r = conn.execute(
        "SELECT COUNT(*) n, COALESCE(SUM(v.cash_amount),0) cash,"
        " COALESCE(SUM(v.gold_equiv18),0) gold"
        " FROM vouchers v WHERE v.customer_id=? AND v.kind='receipt'"
        " AND v.is_deleted=0" + c, p).fetchone()
    return {"count": r["n"], "cash": round(r["cash"], 2),
            "gold": round(r["gold"], 3)}


def _wo_key(wo):
    """ترتيبٌ طبيعي لأرقام التشغيل: 2 قبل 10، و00002 قبل 00010."""
    return [(0, int(t), "") if t.isdigit() else (1, 0, t)
            for t in re.split(r"(\d+)", str(wo or "")) if t]


def merge_by_wo(rows):
    """«فرز» (4.72): كل رقم تشغيل سطرٌ واحد بمجموع أوزانه.

    أخذ العميل 1 و2 ثم ردّ 2 ثم أخذه ثانيةً: لوحة المبيعات تسرد
    1 · 2 · 2 (سطراً لكل بند فاتورة)، والفرز يعرض 1 · 2 — الرقمين اللذين
    أخذ منهما — ووزن 2 مجموع ما أخذه منه. فإجمالي اللوحة لا يتغيّر.
    الرصيد الافتتاحي ليس رقم تشغيل: يبقى سطره أولاً كما هو.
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
                  merged=False):
    """تفاصيل لوحة معيّنة: قائمة (رقم التشغيل، الوزن المقيد).

    للوحة التحصيل تُعاد قائمة سندات القبض (الرقم، النقد، الذهب).
    `merged`: أرقام التشغيل بلا تكرار بأوزانها وحدها (`merge_by_wo`).
    """
    rows = _panel_rows(conn, panel, customer_id, date_from, date_to)
    if merged and panel in MERGEABLE:
        return merge_by_wo(rows)
    return rows


def _panel_rows(conn, panel, customer_id, date_from=None, date_to=None):
    if panel == "sales":
        rows = _sold_items(conn, customer_id, date_from, date_to)
        out = [{"wo": _shown(r["wo"]), "weight": round(r["rw"], 3),
                "ref": r["inv"]} for r in rows]
        # الرصيد الافتتاحي سطر واضح في أعلى القائمة
        ob = opening_balance_row(conn, customer_id, date_from, date_to)
        if ob:
            out.insert(0, ob)
        return out
    if panel == "returns":
        p = [customer_id]
        c = _period_clause("i.invoice_date", date_from, date_to, p)
        rows = conn.execute(
            "SELECT w.work_order_no wo, it.registered_weight rw,"
            " i.invoice_no inv FROM invoice_items it"
            " JOIN invoices i ON i.id=it.invoice_id"
            " JOIN work_orders w ON w.id=it.work_order_id"
            " WHERE i.customer_id=? AND i.kind='sale_return'"
            " AND i.is_deleted=0" + _rv.live(conn) + c, p).fetchall()
        return [{"wo": _shown(r["wo"]), "weight": round(r["rw"], 3),
                 "ref": r["inv"]} for r in rows]
    if panel == "net_sold":
        return _net_by_wo(conn, customer_id, date_from, date_to)
    if panel == "collection":
        p = [customer_id]
        c = _period_clause("v.voucher_date", date_from, date_to, p)
        rows = conn.execute(
            "SELECT v.voucher_no vn, v.cash_amount cash, v.gold_equiv18 gold,"
            " v.voucher_date d FROM vouchers v"
            " WHERE v.customer_id=? AND v.kind='receipt' AND v.is_deleted=0"
            + c, p).fetchall()
        # عمودان مستقلان: التحصيل ذهباً والتحصيل نقداً
        return [{"wo": r["vn"], "weight": round(r["gold"], 2),
                 "cash": round(r["cash"], 2),
                 "ref": f"{_nf.f2(r['cash'])}"} for r in rows]
    return []


def wo_places(conn, wo_nos):
    """{رقم التشغيل: «في الخزنة» · «عند فلان» · «بعضه في الخزنة وبعضه عند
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

    التفصيلي يحسب الصافي رقمَ تشغيلٍ برقم (مرتجعُ طقمٍ بِيع قبل الفترة
    لا يُطرح من مبيعاتها)؛ والتقرير يقرأ الرقمين كما في لوحتيهما — ما
    صُرف في الفترة ناقص ما رجع فيها — فيطابق ما يحسبه المستخدم بيده.
    """
    s = float(panels["sales"]["weight"] or 0)
    r = float(panels["returns"]["weight"] or 0)
    return {"count": None, "weight": round(s - r, 3),
            "returned_excluded": 0}


def all_panels(conn, customer_id, date_from=None, date_to=None):
    return {
        "sales": sales_panel(conn, customer_id, date_from, date_to),
        "returns": returns_panel(conn, customer_id, date_from, date_to),
        "net_sold": net_sold_panel(conn, customer_id, date_from, date_to),
        "collection": collection_panel(conn, customer_id, date_from, date_to),
    }
