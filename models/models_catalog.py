# -*- coding: utf-8 -*-
"""دليل الموديلات — تصنيف الأطقم بتصميمها.

**الفكرة المحاسبية**: رقم الموديل تصنيف **وصفي** لا مالي — يجمع أرقام
التشغيل التي تشترك في التصميم نفسه. فلا يُنشأ له حساب في الدليل ولا
يدخل في أي قيد، لكنه يجيب سؤالاً إدارياً مهماً:

    «موديل الخاتم رقم 55: كم قطعة منه بيعت وأين، وكم بقي بالخزنة؟»

البنية شجرية كدليل الحسابات:

    ◄ الموديل 55                    (الإجمالي)
        ├─ المبيعات                 (خرجت وعند العملاء)
        │    └─ رقم التشغيل + العميل
        └─ الموجود                  (متاح للبيع في الذهب المشغول)
             └─ رقم التشغيل + الوزن
"""
import os
import re


# تاريخ الورود: تاريخُ **قيد** الدفعة لا لحظةُ كتابة السجل. القيد
# يُؤرَّخ بيوم التوريد كما أدخله المستخدم في «الوارد من التصنيع»،
# أما `created_at` فلحظةُ الكتابة — وقد تتأخّر يوماً أو شهراً عن
# التوريد نفسه. والسؤال «ماذا ورد يوم كذا» يريد الأول لا الثاني.
IN_DATE = ("COALESCE((SELECT e.entry_date FROM journal_entries e"
           " WHERE e.id=w.entry_id AND e.is_deleted=0),"
           " substr(w.created_at,1,10))")

# مكانُ القطعة اليوم: الخزنة أو جهة. لا ثالث لهما — حالة الطقم
# `in_stock` أو `sold`، والمرتجع يعيدها `in_stock` فتعود للخزنة.
SAFE = "الخزنة"


_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def model_key(name):
    """مفتاح ترتيبٍ **طبيعي** لأسماء الموديلات: A1 ← A2 ← A3 ← A10 ← B1.

    الترتيب النصّي المجرّد يضع A10 قبل A2 (لأن «1» قبل «2» حرفاً
    بحرف)، فتتبعثر صور الموديلات في الورقة. هنا تُقرأ الأرقام داخل
    الاسم أرقاماً — والعربية والهندية منها سواء — والحروف بلا تفريقٍ بين
    كبيرها وصغيرها. و«بلا موديل» في الذيل دائماً.
    """
    s = str(name or "").strip()
    if not s or s.startswith("—"):
        return (1, ())
    s = s.translate(_DIGITS).casefold()
    parts = re.split(r"(\d+)", s)
    return (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p)
                     for p in parts if p != ""))


def canon_model(name):
    """مفتاح هوية الموديل (5.12.10): «A12» و«a12» و«A١٢» و« A12 » موديلٌ
    واحد — الحروف بلا تفريقٍ بين كبيرها وصغيرها، والأرقام العربية
    والهندية لاتينية، والمسافات الزائدة محذوفة. فلا يتكرّر الموديل في
    التقارير لأن رقمه كُتب مرةً بشكلٍ ومرةً بآخر."""
    s = " ".join(str(name or "").split())
    if not s or s.startswith("—"):
        return "—"
    return s.translate(_DIGITS).casefold()


def merge_models(rows, sums, key="model", rank=None):
    """يدمج صفوفاً مجمّعة برقم الموديل كما كُتب في صفٍّ واحد لكل موديل
    (`canon_model`) — بجمع حقول `sums`. والاسم الظاهر أكثرُ كتابةٍ وروداً
    (بـ`rank(row)` إن أُعطي، وإلا أول ما ورد)."""
    out, best = {}, {}
    for r in rows:
        k = canon_model(r[key])
        cur = out.get(k)
        score = rank(r) if rank else 0
        if cur is None:
            out[k] = dict(r)
            best[k] = score
            continue
        for f in sums:
            cur[f] = (cur.get(f) or 0) + (r.get(f) or 0)
        if score > best[k]:
            best[k] = score
            cur[key] = r[key]
    return list(out.values())


# 5.12.41: رقم تشغيلٍ «فيه أحجار» = خانة الأحجار **و**خانة الأحجار بعد الخصم
# كلتاهما بوزنٍ حقيقي (0.01 فأكثر) — الفصوص وحدها، أو كسرٌ من التقريب، لا يُعدّ
STONES_SQL = ("(COALESCE(w.big_stones,0)>=0.005"
              " AND COALESCE(w.stones_after_discount,0)>=0.005)")


# 5.12.77: «بدون أحجار» — أي طقمٍ فيه أحجار **أو** أحجار بعد الخصم يُستبعد
ANY_STONES_SQL = ("(COALESCE(w.big_stones,0)>=0.005"
                  " OR COALESCE(w.stones_after_discount,0)>=0.005)")


def no_stones(items):
    """الموديل «بدون أحجار» إذا لم يكن في أي طقمٍ منه أحجار ولا أحجار بعد
    الخصم — طقمٌ واحد فيه أحجار يُخرج الموديل كلّه (5.12.77)."""
    return not any(i.get("any_stones") for i in (items or []))


def all_stones(items):
    """5.12.43: الموديل «أحجار» إذا كانت **كل** أطقمه أحجاراً — طقمٌ واحد
    ذهبٌ فقط أو ذهبٌ وفصوص يُخرجه من الأحجار."""
    items = list(items or [])
    return bool(items) and all(i.get("stones") for i in items)


def stone_wo_ids(conn):
    """أرقام التشغيل (المعرّفات) التي فيها أحجار وأحجار بعد الخصم."""
    return {r[0] for r in conn.execute(
        "SELECT w.id FROM work_orders w WHERE w.is_deleted=0 AND "
        + STONES_SQL)}


def list_models(conn, date_from=None, date_to=None):
    """كل الموديلات المسجّلة مع إجمالياتها."""
    p = []
    clause = ""
    if date_from:
        clause += f" AND {IN_DATE} >= ?"
        p.append(date_from)
    if date_to:
        clause += f" AND {IN_DATE} <= ?"
        p.append(date_to)
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        " COUNT(*) n,"
        " SUM(CASE WHEN w.status='in_stock' THEN 1 ELSE 0 END) in_n,"
        " SUM(CASE WHEN w.status='sold' THEN 1 ELSE 0 END) out_n,"
        " ROUND(SUM(CASE WHEN w.status='in_stock'"
        "   THEN COALESCE(w.remaining_weight, w.registered_weight) ELSE 0 END),2) in_w,"
        " ROUND(SUM(CASE WHEN w.status='sold'"
        "   THEN w.registered_weight ELSE 0 END),2) out_w,"
        # 5.12.40: «أحجار فقط» — طقمٌ فيه أحجار **وأحجار بعد الخصم**؛
        # الفصوص وحدها لا تُعدّ أحجاراً
        " MAX(CASE WHEN " + STONES_SQL + " THEN 1 ELSE 0 END) has_st,"
        " MAX(CASE WHEN " + ANY_STONES_SQL + " THEN 1 ELSE 0 END) has_any"
        " FROM work_orders w WHERE w.is_deleted=0"
        " AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%'" + clause +
        " GROUP BY mno ORDER BY mno", p).fetchall()
    return [{"model": r["mno"], "count": r["n"],
             "in_count": r["in_n"] or 0, "out_count": r["out_n"] or 0,
             "in_weight": r["in_w"] or 0.0,
             "out_weight": r["out_w"] or 0.0,
             "stones": bool(r["has_st"]),
             "any_stones": bool(r["has_any"])} for r in rows]


def weight_range(conn, mode="all"):
    """{الموديل: (أصغر وزن، أكبر وزن)} بين أطقمه — بالوزن المقيد (5.3.3).

    `mode`: "in_stock" ما بالخزنة وحده · "sold" ما عند المناديب · "all"
    الكل — كما في ورقة الصور. الرقم التجميعي لا يدخل (رصيدٌ لا قطعة)."""
    st = {"in_stock": " AND w.status='in_stock'",
          "sold": " AND w.status='sold'"}.get(mode, "")
    w_expr = ("COALESCE(w.remaining_weight, w.registered_weight)"
              if mode == "in_stock" else "w.registered_weight")
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        f" MIN({w_expr}) lo, MAX({w_expr}) hi"
        " FROM work_orders w WHERE w.is_deleted=0"
        " AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%' AND COALESCE(w.is_bulk,0)=0"
        f" AND {w_expr} > 0" + st + " GROUP BY mno").fetchall()
    return {r["mno"]: (float(r["lo"] or 0), float(r["hi"] or 0))
            for r in rows}


def model_items(conn, model_no, branch):
    """أطقم الموديل في فرع محدد.

    `branch='sold'`     → الخارجة المباعة، مع اسم آخر من أخذها
    `branch='in_stock'` → المتاحة في الذهب المشغول
    """
    bare = model_no in ("— بلا موديل —", "", None)
    where = ("(w.model_no IS NULL OR TRIM(w.model_no)='')" if bare
             else "TRIM(w.model_no)=?")
    p = [] if bare else [str(model_no).strip()]
    status = "sold" if branch == "sold" else "in_stock"
    rows = conn.execute(
        "SELECT w.id, w.work_order_no wo,"
        " (CASE WHEN w.status='in_stock' THEN COALESCE(w.remaining_weight, w.registered_weight)"
        "  ELSE w.registered_weight END) reg,"
        " w.standing_gold standing, w.gold_weight gold,"
        " substr(w.created_at,1,10) created,"
        " (SELECT en.name FROM invoice_items it"
        "   JOIN invoices i ON i.id=it.invoice_id"
        "   JOIN entities en ON en.id=i.customer_id"
        "  WHERE it.work_order_id=w.id AND i.is_deleted=0"
        "    AND i.kind='sale'"
        "  ORDER BY i.invoice_date DESC, i.id DESC LIMIT 1) holder,"
        " (SELECT i.invoice_date FROM invoice_items it"
        "   JOIN invoices i ON i.id=it.invoice_id"
        "  WHERE it.work_order_id=w.id AND i.is_deleted=0"
        "    AND i.kind='sale'"
        "  ORDER BY i.invoice_date DESC, i.id DESC LIMIT 1) sold_date"
        f" FROM work_orders w WHERE w.is_deleted=0"
        f" AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%' AND {where}"
        f" AND w.status=? ORDER BY w.work_order_no", p + [status]).fetchall()
    return [{"id": r["id"], "wo": r["wo"],
             "reg": round(r["reg"] or 0, 2),
             "standing": round(r["standing"] or 0, 2),
             "gold": round(r["gold"] or 0, 2),
             "holder": r["holder"] or "—",
             "date": r["sold_date"] or r["created"] or ""}
            for r in rows]


def full_catalog(conn):
    """الدليل كاملاً في استعلامٍ واحد: {الموديل: {"sold": […], "in_stock": […]}}.

    القيم كما يعيدها `model_items` تماماً — لكن بلا استعلامين لكل موديل:
    صفحة المدير على الجوال (`services.models_web`) تعرض الدليل كلّه دفعةً
    واحدة، ومصنعٌ بخمسمئة موديل كان يعني ألف استعلام لكل فتح.
    """
    rows = conn.execute(
        "SELECT w.id, w.work_order_no wo,"
        " (CASE WHEN w.status='in_stock' THEN COALESCE(w.remaining_weight, w.registered_weight)"
        "  ELSE w.registered_weight END) reg,"
        " w.standing_gold standing, w.gold_weight gold, w.status st,"
        " COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        " substr(w.created_at,1,10) created,"
        " " + STONES_SQL + " has_st, " + ANY_STONES_SQL + " has_any"
        " FROM work_orders w WHERE w.is_deleted=0"
        " AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%'"
        " AND w.status IN ('sold','in_stock')"
        " ORDER BY w.work_order_no").fetchall()
    sold_ids = [r["id"] for r in rows if r["st"] == "sold"]
    names = _holders(conn, sold_ids)
    dates = {}
    for i in range(0, len(sold_ids), 400):
        chunk = sold_ids[i:i + 400]
        ph = ",".join("?" * len(chunk))
        for r in conn.execute(
                "SELECT it.work_order_id wid, i.invoice_date d"
                " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
                f" WHERE it.work_order_id IN ({ph}) AND i.is_deleted=0"
                " AND i.kind='sale' ORDER BY i.invoice_date, i.id", chunk):
            dates[r["wid"]] = r["d"]         # الأحدث يغلب كما في `_holders`
    out = {}
    for r in rows:
        g = out.setdefault(r["mno"], {"sold": [], "in_stock": []})
        sold = r["st"] == "sold"
        g["sold" if sold else "in_stock"].append({
            "id": r["id"], "wo": r["wo"],
            "reg": round(r["reg"] or 0, 2),
            "standing": round(r["standing"] or 0, 2),
            "gold": round(r["gold"] or 0, 2),
            "holder": (names.get(r["id"]) or "—") if sold else "—",
            "stones": bool(r["has_st"]),
            "any_stones": bool(r["has_any"]),
            "date": (dates.get(r["id"]) or r["created"] or "") if sold
            else (r["created"] or "")})
    return out


# ══════════════════════════════════════════════════════════════════
# الوارد من التصنيع بتاريخ — ماذا دخل ذلك اليوم، وأين هو الآن
# ══════════════════════════════════════════════════════════════════
#
# **لماذا لا يُقرأ الوارد من بطاقة الطقم**: الرقم التجميعي سجلٌّ
# **تراكمي** واحد يزيد رصيده مع كل دفعة، وبطاقتُه تحمل تاريخ آخر
# دفعة ورصيدَها الكلي. فمن سأل «ماذا ورد يوم الأحد» وقرأ البطاقات
# رأى رصيد الشهر كلِّه منسوباً ليوم واحد. لذلك يُقرأ الوارد من
# `wo_batch_lines` — وهو سجلُّ حصة كل طقم في دفعته كما أُدخلت.
#
# والدفعات القديمة (قبل وجود ذلك الجدول) لا سطور لها، فتُقرأ من
# بطاقاتها مباشرةً — وإلا اختفى وارد سنةٍ كاملة من التقرير.

# 5.2.7: «الوارد» من شاشة الوارد من التصنيع **وحدها** — قيد توريدٍ مصدره
# `work_orders` وليس رصيداً افتتاحياً مخزنياً (ذاك يُقيَّد دائناً 3900 من
# شاشة الأرصدة الافتتاحية، ومنه البيع المباشر لحساب «عميل»). والطقم الذي
# أُدخل عبر مرتجعٍ (بلا قيد توريد) ليس وارداً أبداً — كان يظهر «وارداً»
# بتاريخ إنشائه يوم المرتجع.
SUPPLY_ENTRY = ("e.source_table='work_orders' AND NOT EXISTS ("
                "SELECT 1 FROM journal_lines jl JOIN accounts ja"
                " ON ja.id=jl.account_id WHERE jl.entry_id=e.id"
                " AND ja.code='3900')")

_RECV_SQL = f"""
SELECT e.entry_date d, w.id wid, w.work_order_no wo,
       -- 5.12.77: موديل الطقم **الآن** (بعد إعادة التسمية أو الربط في
       -- الدليل) لا ما كُتب في سطر التوريد أول مرة — والتجميعي بسطره
       CASE WHEN COALESCE(w.is_bulk,0)=1
            THEN COALESCE(NULLIF(TRIM(l.model_no),''),
                          NULLIF(TRIM(w.model_no),''))
            ELSE COALESCE(NULLIF(TRIM(w.model_no),''),
                          NULLIF(TRIM(l.model_no),'')) END mno,
       l.registered_weight reg, l.wage_per_gram wage,
       w.status st, w.is_bulk bulk,
       (COALESCE(l.big_stones,0)>=0.005
        AND COALESCE(l.big_stones,0)*(1-COALESCE(l.discount_rate,0))>=0.005)
         has_st,
       (COALESCE(l.big_stones,0)>=0.005) has_any
  FROM wo_batch_lines l
  JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0
  JOIN work_orders w ON w.id=l.work_order_id AND w.is_deleted=0
 WHERE e.entry_date BETWEEN ? AND ? AND {SUPPLY_ENTRY}
UNION ALL
SELECT e.entry_date d, w.id wid, w.work_order_no wo,
       NULLIF(TRIM(w.model_no),'') mno,
       w.registered_weight reg, w.wage_per_gram wage,
       w.status st, w.is_bulk bulk, {STONES_SQL} has_st,
       {ANY_STONES_SQL} has_any
  FROM work_orders w
  JOIN journal_entries e ON e.id=w.entry_id AND e.is_deleted=0
 WHERE w.is_deleted=0
   AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%' AND COALESCE(w.is_bulk,0)=0
   AND NOT EXISTS (SELECT 1 FROM wo_batch_lines l2
                    WHERE l2.work_order_id=w.id)
   AND e.entry_date BETWEEN ? AND ? AND {SUPPLY_ENTRY}
"""
# (4.81) الشقّ الثاني للأطقم القديمة وحدها (قبل جدول السطور) بقيد توريدها
# لا بتاريخ إنشائها (5.2.7): لا الطقم
# الخدمي «أجر» ولا رقمٌ تجميعيّ أنشأه بيعٌ أو مرتجع — كلاهما يُنشأ بتاريخ
# أول فاتورةٍ تمسّه فكان يظهر «وارداً من التصنيع» يومها. والتجميعي يرد
# من التصنيع بسطور دفعاته في الشقّ الأول دائماً.


def _holders(conn, ids):
    """اسم آخر جهةٍ أخذت كل طقم — للمباع وحده."""
    out = {}
    ids = [int(i) for i in (ids or [])]
    for i in range(0, len(ids), 400):        # دفعات: لا استعلام بألف مُعامل
        chunk = ids[i:i + 400]
        ph = ",".join("?" * len(chunk))
        for r in conn.execute(
                "SELECT it.work_order_id wid, en.name nm"
                " FROM invoice_items it"
                " JOIN invoices i ON i.id=it.invoice_id"
                " JOIN entities en ON en.id=i.customer_id"
                f" WHERE it.work_order_id IN ({ph}) AND i.is_deleted=0"
                " AND i.kind='sale'"
                " ORDER BY i.invoice_date, i.id", chunk):
            out[r["wid"]] = r["nm"]          # الأحدث يغلب — الترتيب تصاعدي
    return out


def received(conn, date_from, date_to, models=None):
    """الوارد من التصنيع في فترة — موديلاً موديلاً، ومع من كل قطعة.

    `models`: قائمة أرقام موديلات للقصر عليها (أو لا شيء = الكل).

    كل قطعة تحمل مكانها **اليوم** لا يوم ورودها: «الخزنة» إن كانت
    متاحةً للبيع، واسمُ الجهة إن خرجت إليها. فالسؤال الذي يُسأل بعد
    شهرٍ من التوريد ليس «أين وضعتُها» بل «أين هي الآن».
    """
    d1 = str(date_from or "")
    d2 = str(date_to or d1)
    if d2 < d1:
        d1, d2 = d2, d1
    rows = conn.execute(_RECV_SQL, (d1, d2, d1, d2)).fetchall()
    want = {str(m).strip() for m in (models or []) if str(m).strip()}

    groups, wids = {}, set()
    for r in rows:
        mno = (r["mno"] or "").strip() or "— بلا موديل —"
        if want and mno not in want:
            continue
        if r["st"] == "sold":
            wids.add(r["wid"])
        groups.setdefault(mno, []).append(r)
    names = _holders(conn, wids)

    out, t_n, t_w, in_n, in_w = [], 0, 0.0, 0, 0.0
    for mno in sorted(groups):
        items, g_n, g_w, g_in, g_inw = [], 0, 0.0, 0, 0.0
        for r in sorted(groups[mno], key=lambda x: (x["d"] or "",
                                                    str(x["wo"]))):
            reg = round(float(r["reg"] or 0), 2)
            safe = r["st"] != "sold"
            items.append({
                "id": r["wid"], "wo": r["wo"], "reg": reg,
                "wage": round(float(r["wage"] or 0), 2),
                "date": r["d"] or "", "bulk": bool(r["bulk"]),
                # 5.12.43: أحجار هذا السطر نفسه (لا مجموع الرقم التجميعي)
                "stones": bool(r["has_st"]),
                "any_stones": bool(r["has_any"]),
                "safe": safe,
                "holder": SAFE if safe else (names.get(r["wid"]) or "جهة"),
            })
            g_n += 1
            g_w = round(g_w + reg, 2)
            if safe:
                g_in += 1
                g_inw = round(g_inw + reg, 2)
        out.append({"model": mno, "count": g_n, "weight": g_w,
                    "in_count": g_in, "in_weight": g_inw,
                    "out_count": g_n - g_in,
                    "out_weight": round(g_w - g_inw, 2),
                    "items": items})
        t_n += g_n
        t_w = round(t_w + g_w, 2)
        in_n += g_in
        in_w = round(in_w + g_inw, 2)

    holders = sorted({i["holder"] for m in out for i in m["items"]
                      if not i["safe"]})
    return {"date_from": d1, "date_to": d2, "models": out,
            "count": t_n, "weight": t_w,
            "in_count": in_n, "in_weight": in_w,
            "out_count": t_n - in_n, "out_weight": round(t_w - in_w, 2),
            "model_count": len(out), "holders": holders,
            "days": sorted({i["date"] for m in out for i in m["items"]
                            if i["date"]})}


def received_days(conn, limit=400):
    """أيامُ التوريد الفعلية — ليختار المستخدم يوماً موجوداً.

    قائمةُ أيامٍ فيها وارد أنفعُ من تقويمٍ يفتح على يومٍ فارغ: فمن
    أراد «ماذا ورد آخر مرة» وجده في أول السطر.
    """
    rows = conn.execute(f"""
        SELECT d, COUNT(*) n, ROUND(SUM(reg),2) w,
               COUNT(DISTINCT COALESCE(mno,'')) k FROM (
          SELECT e.entry_date d, l.registered_weight reg,
                 COALESCE(NULLIF(TRIM(l.model_no),''),
                          NULLIF(TRIM(w.model_no),'')) mno
            FROM wo_batch_lines l
            JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0
            JOIN work_orders w ON w.id=l.work_order_id AND w.is_deleted=0
           WHERE {SUPPLY_ENTRY}
          UNION ALL
          SELECT e.entry_date d, w.registered_weight reg,
                 NULLIF(TRIM(w.model_no),'') mno
            FROM work_orders w
            JOIN journal_entries e ON e.id=w.entry_id AND e.is_deleted=0
           WHERE w.is_deleted=0
             AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%' AND COALESCE(w.is_bulk,0)=0
             AND NOT EXISTS (SELECT 1 FROM wo_batch_lines l2
                              WHERE l2.work_order_id=w.id)
             AND {SUPPLY_ENTRY})
         WHERE d IS NOT NULL AND d<>''
         GROUP BY d ORDER BY d DESC LIMIT ?""", (int(limit),)).fetchall()
    return [{"date": r["d"], "count": r["n"], "weight": r["w"] or 0.0,
             "models": r["k"]} for r in rows]


def model_names(conn):
    """أرقام الموديلات المسجّلة — للاقتراح في شاشة التوريد."""
    return [r["m"] for r in conn.execute(
        "SELECT DISTINCT TRIM(model_no) m FROM work_orders"
        " WHERE is_deleted=0 AND model_no IS NOT NULL"
        " AND TRIM(model_no)<>'' ORDER BY m")]


def _italian_guard(old=None, new=None):
    """موديل «ايطاليات» للرقمين التجميعيين وحدهما (5.1.8): لا يُعاد
    تسميته ولا يُحذف ولا يُعطى لغيرهما."""
    from models.inventory import BULK_LABEL, ITALIAN_MODEL
    if old is not None and str(old).strip() == ITALIAN_MODEL:
        raise ValueError(
            f"موديل «{ITALIAN_MODEL}» ثابتٌ للرقمين التجميعيين {BULK_LABEL}"
            " — لا يُعاد تسميته ولا يُحذف.")
    if new is not None and str(new).strip() == ITALIAN_MODEL:
        raise ValueError(
            f"موديل «{ITALIAN_MODEL}» خاصٌّ بالرقمين التجميعيين {BULK_LABEL}"
            " — اختر اسماً آخر.")


def rename_model(conn, old_no, new_no, username):
    """يعيد تسمية موديل — تصنيف وصفي، بلا أي أثر مالي."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الموديلات")
    from services.audit import log_action
    new_no = str(new_no or "").strip()
    if not new_no:
        raise ValueError("أدخل رقم الموديل الجديد")
    _italian_guard(old=old_no, new=new_no)
    cur = conn.execute(
        "UPDATE work_orders SET model_no=? WHERE TRIM(model_no)=?"
        " AND is_deleted=0", (new_no, str(old_no).strip()))
    n = cur.rowcount or 0
    moved = _move_images(old_no, new_no)
    log_action(conn, username, "rename", "work_orders", None,
               f"موديل: {old_no} ← {new_no} ({n} طقم)"
               + (" · ونُقلت صورته" if moved else ""))
    return {"old": old_no, "new": new_no, "count": n}


def _move_images(old_no, new_no):
    """صورة الموديل (وأصلها) تتبع اسمه الجديد — ما لم يكن للجديد صورة.

    كانت الصورة تبقى باسمه القديم بعد إعادة التسمية فتختفي من الدليل.
    """
    try:
        cur = image_path(old_no)
        if cur is None or image_path(new_no) is not None \
                or _safe_name(old_no) == _safe_name(new_no):
            return False
        new_safe = _safe_name(new_no)
        cur.replace(images_dir() / (new_safe + cur.suffix))
        o = original_path(old_no)
        if o is not None:
            o.replace(o.parent / (new_safe + o.suffix))
        m = image_meta(old_no)
        if m:
            _meta_set(old_no, None)
            _meta_set(new_no, m)
        return True
    except OSError:
        return False


def assign_model(conn, wo_id, model_no, username):
    """يربط طقماً برقم موديل (أو يفكّه بتركه فارغاً)."""
    from services.audit import log_action
    m = str(model_no or "").strip() or None
    wo = conn.execute(
        "SELECT work_order_no, is_bulk, model_no FROM work_orders"
        " WHERE id=? AND is_deleted=0", (wo_id,)).fetchone()
    if not wo:
        raise ValueError("الطقم غير موجود")
    from models.inventory import ITALIAN_MODEL, is_bulk_no, model_for
    if wo["is_bulk"] or is_bulk_no(wo["work_order_no"]):
        if m != ITALIAN_MODEL:
            raise ValueError(
                f"رقم التشغيل {wo['work_order_no']} موديله «{ITALIAN_MODEL}»"
                " دائماً — لا يقبل موديلاً آخر.")
    else:
        m = model_for(wo["work_order_no"], m)
    conn.execute("UPDATE work_orders SET model_no=? WHERE id=?", (m, wo_id))
    log_action(conn, username, "update", "work_orders", wo_id,
               f"ربط الطقم {wo['work_order_no']} بالموديل {m or '—'}")
    return {"wo": wo["work_order_no"], "model": m}


# ══════════════════════════════════════════════════════════════════
# صور الموديلات
# ══════════════════════════════════════════════════════════════════

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


_MADE_DIRS = set()


def images_dir():
    """مجلد صور الموديلات — داخل مساحة المصنع فلا تختلط بين المصانع."""

    from services.tenant_db import shared_dir
    d = shared_dir() / "model_images"
    key = str(d)
    if key not in _MADE_DIRS:          # 5.3.6: مرةً لا مع كل صورة
        d.mkdir(parents=True, exist_ok=True)
        _MADE_DIRS.add(key)
    return d


def _safe_name(model_no):
    keep = "-_"
    return "".join(c for c in str(model_no)
                   if c.isalnum() or c in keep or "\u0600" <= c <= "\u06FF")[:80]


def file_stamp(st):
    """متى وُضع الملف في مجلد الصور — الأحدث من تاريخ تعديله وإنشائه.

    النسخ بـ`copy2` (حتى 4.66) كان يُبقي تاريخ تعديل الملف المصدر، فقد
    تبدو الصورة المضافة الآن أقدم من سابقتها؛ وتاريخ الإنشاء (ويندوز)
    أو تغيّر الملف (غيره) يقول متى وُضعت هنا فعلاً.
    """
    return max(st.st_mtime_ns, getattr(st, "st_ctime_ns", 0))


def prune_stale_images():
    """يحذف الصور المكرّرة للموديل نفسه بامتدادٍ آخر — ويُبقي الأحدث.

    بقايا إصداراتٍ سابقة: صورةٌ استُبدلت بامتدادٍ مختلف فبقيت القديمة
    بجانبها، وكانت تُختار أحياناً بدل الجديدة. ويعيد عدد المحذوف.
    """
    n = 0
    for folder in (images_dir(), _orig_dir()):
        groups = {}
        try:
            for f in folder.iterdir():
                if f.suffix.lower() in IMAGE_EXTS and f.is_file():
                    groups.setdefault(f.stem.casefold(), []).append(f)
        except OSError:
            continue
        for files in groups.values():
            if len(files) < 2:
                continue
            files.sort(key=lambda f: file_stamp(f.stat()), reverse=True)
            for f in files[1:]:
                try:
                    f.unlink()
                    n += 1
                except OSError:
                    pass
    return n


def _newest(base):
    """أحدث ملفٍ باسم `base` بأي امتدادٍ من امتدادات الصور — أو None.

    **لماذا الأحدث لا الأول (4.67)**: إن بقي للموديل ملفان (صورةٌ قديمة
    بامتدادٍ وجديدةٌ بآخر — حذفٌ تعذّر لأن الملف كان مفتوحاً لحظتها) كان
    يُختار ‎.png‎ دائماً لأنه أول القائمة، فتظهر الصورة القديمة بعد
    استبدالها. الأحدث هو ما أضافه المستخدم آخراً.
    """
    best, best_t = None, -1
    for ext in IMAGE_EXTS:
        p = base.with_suffix(ext)
        try:
            t = file_stamp(p.stat())
        except OSError:
            continue
        if t > best_t:
            best, best_t = p, t
    return best


_IDX = {"key": None, "map": {}}


def _image_index(d):
    """{اسم الملف بلا امتداد: [أسماء ملفاته]} لمجلد الصور — قراءةٌ واحدة
    للمجلد تُعاد ما لم يتغيّر (5.3.6). كان كل موديلٍ يُفحص بخمس عمليات
    على القرص (امتدادٌ امتداد): دليلٌ من 400 موديل = 2000 عملية عند كل
    فتح — وعلى ويندوز مع مضاد الفيروسات يصير ذلك ثوانيَ."""
    import os
    try:
        mt = os.stat(d).st_mtime_ns
    except OSError:
        return {}
    key = (str(d), mt)
    if _IDX["key"] != key:
        m = {}
        try:
            with os.scandir(d) as it:
                for e in it:
                    stem, ext = os.path.splitext(e.name)
                    if ext.lower() in IMAGE_EXTS:
                        m.setdefault(stem, []).append(e.name)
        except OSError:
            m = {}
        _IDX["key"], _IDX["map"] = key, m
    return _IDX["map"]


def image_path(model_no):
    """مسار صورة الموديل إن وُجدت (الأحدث إن تعدّدت امتداداتها)."""
    d = images_dir()
    safe = _safe_name(model_no)
    names = _image_index(d).get(safe)
    if not names:
        return None
    if len(names) == 1:
        return d / names[0]
    return _newest(d / safe)


# ══ الصورة الأصلية بخلفيتها (4.61) ══
# إزالة الخلفية تُعدّل الصورة المعروضة، والأصل يُحفظ هنا كما أضافه
# المستخدم — فيُستعاد بنقرة، وتُعاد المعالجة منه لا من نسخةٍ معالجة.
ORIG_DIR = "_original"


def _orig_dir():
    d = images_dir() / ORIG_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def original_path(model_no):
    """الأصل المحفوظ قبل إزالة الخلفية — أو None."""
    return _newest(images_dir() / ORIG_DIR / _safe_name(model_no))


def image_for(model_no, with_bg=False):
    """الصورة للعرض والطباعة: بلا خلفية (الافتراض) أو بخلفيتها الأصلية.

    «بخلفيتها» تعيد الأصل المحفوظ إن كانت الصورة قد عولجت، وإلا الصورة
    نفسها — فهي بخلفيتها أصلاً.
    """
    if with_bg:
        o = original_path(model_no)
        if o is not None:
            return o
    return image_path(model_no)


def _drop_files(base, tries=8):
    """يحذف ملفات `base` بكل امتدادات الصور — ويعيد ما تعذّر حذفه.

    ويندوز لا يحذف ملفاً مفتوحاً: رابط المدير يقرأ الصورة ليصغّرها،
    والشاشات تقرؤها لتعرضها — لحظاتٍ قصيرة. فيُعاد الحذف قليلاً بدل أن
    يُترك القديم بصمتٍ فيظهر مكان الجديد.
    """
    import time
    left = []
    for ext in IMAGE_EXTS:
        p = base.with_suffix(ext)
        for i in range(tries):
            try:
                p.unlink()
                break
            except FileNotFoundError:
                break
            except OSError:
                if i == tries - 1:
                    left.append(p)
                else:
                    time.sleep(0.08 * (i + 1))
    return left


# ══ سجلّ المعالجة (4.63) ══
# لكل صورةٍ معالَجة: إصدار المعالِج، ونوعها (رسمٌ/صورة)، ومن عالجها
# (تلقائياً أو يدوياً في الاستوديو) وخياراته. به:
#   · يُعاد تحسين ما عالجه إصدارٌ أقدم (إزالة الخلفية في 4.61 كانت تُتلف
#     الرسومات الدقيقة) — من الأصل دائماً.
#   · ولا يُمسّ أبداً ما عُدّل يدوياً في الاستوديو.
#   · ويفتح الاستوديو على آخر ضبطٍ له (الممحاة والتدوير معه).
META = "_meta.json"


def _meta_load():
    import json
    try:
        return json.loads((images_dir() / ORIG_DIR / META).read_text(
            encoding="utf-8"))
    except Exception:
        return {}


def _meta_save(data):
    import json
    try:
        (_orig_dir() / META).write_text(
            json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def image_meta(model_no):
    return _meta_load().get(_safe_name(model_no)) or {}


def _meta_set(model_no, info):
    d = _meta_load()
    if info is None:
        d.pop(_safe_name(model_no), None)
    else:
        d[_safe_name(model_no)] = info
    _meta_save(d)


def _backup_original(model_no):
    """الأصل محفوظاً (يُنسخ مرةً واحدة) — ويعيد (مساره، هل نُسخ الآن)."""
    import shutil
    cur = image_path(model_no)
    if cur is None:
        raise ValueError("لا توجد صورة لهذا الموديل")
    orig = original_path(model_no)
    if orig is not None:
        return orig, False
    orig = _orig_dir() / cur.name
    shutil.copy2(cur, orig)
    return orig, True


def _install(model_no, tmp):
    safe = _safe_name(model_no)
    _drop_files(images_dir() / safe)
    tmp.replace(images_dir() / (safe + ".png"))


def enhance_image(model_no, opts=None, by="auto"):
    """يحسّن صورة الموديل من أصلها — ويعيد وصف ما جرى.

    الرسم الممسوح يصير واضحاً بارزاً على ورقٍ شفاف ومقصوصاً على القطعة،
    والصورة الفوتوغرافية تُزال خلفيتها (`services.enhance`). ويرفع
    `CutoutError` بسببٍ مقروء إن تعذّر — والصورة حينها تبقى كما هي.
    """
    from services import enhance as _en
    orig, fresh = _backup_original(model_no)
    tmp = images_dir() / (_safe_name(model_no) + ".cut.tmp")
    try:
        mode, note = _en.process_file(orig, tmp, opts)
    except Exception:
        for f in ((tmp, orig) if fresh else (tmp,)):
            # صورةٌ لم تُعالَج قط: لا داعي لنسخةٍ أصلية مكرّرة منها
            try:
                f.unlink()
            except OSError:
                pass
        if not fresh:
            # أصلٌ محفوظ ومعالجةٌ تعذّرت: يُسجَّل فلا تُعاد كل مرة
            # (وضبط الاستوديو باقٍ فيه)
            _meta_set(model_no, {"v": _en.VERSION, "by": by,
                                 "mode": "none",
                                 "opts": _en.options(**(opts or {}))})
        raise
    _install(model_no, tmp)
    _meta_set(model_no, {"v": _en.VERSION, "by": by, "mode": mode,
                         "opts": _en.options(**(opts or {}))})
    return note


def refresh_image(model_no):
    """يعيد معالجة الصورة بالمعالِج الحالي من أصلها (4.64).

    ما ضُبط في الاستوديو يُعاد **بضبطه نفسه** (الممحاة والتدوير والقوة…)
    ويُضاف إليه ما جدّ في المعالِج بقيمته الافتراضية.
    """
    m = image_meta(model_no) or {}
    if m.get("by") == "studio" and m.get("opts"):
        opts = dict(m["opts"])
        if int(m.get("v") or 0) < 4:
            # تظليل 4.64 كان افتراضياً لا اختياراً — فلا يُبقى (4.65)
            opts.pop("shade", None)
            opts.pop("reach", None)
        return enhance_image(model_no, opts, by="studio")
    return enhance_image(model_no)


def cutout_image(model_no):
    """(توافق) تحسينٌ تلقائي — كان إزالةَ خلفيةٍ وحدها حتى 4.62."""
    return enhance_image(model_no)


def save_studio(model_no, image, opts):
    """يحفظ ما عُدّل في الاستوديو يدوياً — ولا يمسّه التحسين الجماعي."""
    from services import enhance as _en
    _backup_original(model_no)
    tmp = images_dir() / (_safe_name(model_no) + ".cut.tmp")
    if not image.save(str(tmp), "PNG"):
        raise ValueError("تعذّر حفظ الصورة")
    _install(model_no, tmp)
    _meta_set(model_no, {"v": _en.VERSION, "by": "studio",
                         "mode": opts.get("mode", "auto"),
                         "opts": _en.options(**opts)})
    return True


def restore_original(model_no):
    """يعيد الصورة الأصلية بخلفيتها مكان المعالَجة."""
    orig = original_path(model_no)
    if orig is None:
        return False
    safe = _safe_name(model_no)
    _drop_files(images_dir() / safe)
    dst = images_dir() / (safe + orig.suffix)
    orig.replace(dst)
    try:
        os.utime(dst, None)          # الأحدث — ورابطه في رابط المدير يتغيّر
    except OSError:
        pass
    _meta_set(model_no, None)
    return True


def needs_enhance(conn=None):
    """الصور التي لم تُحسَّن بالمعالِج الحالي.

    تشمل ما عولج في 4.61 (إزالة الخلفية الأولى) فيُعاد من أصله، وما
    ضُبط في الاستوديو بمعالِجٍ أقدم — فيُعاد بضبطه (`refresh_image`).
    """
    from services import enhance as _en
    meta = _meta_load()
    out = []
    for stem in sorted(models_with_images(conn)):
        m = meta.get(stem) or {}
        if int(m.get("v") or 0) < _en.VERSION:
            out.append(stem)
    return out


def needs_cutout(conn=None):
    """(توافق) = `needs_enhance`."""
    return needs_enhance(conn)


def set_image(model_no, src_path, username="admin"):
    """ينسخ صورة من جهاز المستخدم ويربطها بالموديل.

    الصورة **وصفية بحتة** — لا أثر محاسبي لها إطلاقاً. تُنسخ داخل
    مساحة المصنع فتبقى مع النسخ الاحتياطي ولا تنكسر إن نُقل الملف
    الأصلي أو حُذف.
    """
    import shutil
    from pathlib import Path
    src = Path(str(src_path))
    if not src.exists():
        raise ValueError("الملف غير موجود")
    ext = src.suffix.lower()
    if ext not in IMAGE_EXTS:
        raise ValueError(
            "صيغة غير مدعومة — المسموح: " + " · ".join(IMAGE_EXTS))
    if src.stat().st_size > 8 * 1024 * 1024:
        raise ValueError("حجم الصورة يتجاوز 8 ميجابايت")
    remove_image(model_no)            # ومعها أصل الصورة السابقة
    left = _drop_files(images_dir() / _safe_name(model_no)) + \
        _drop_files(_orig_dir() / _safe_name(model_no))
    if left:
        raise ValueError("تعذّر حذف الصورة السابقة لهذا الموديل — قد تكون"
                         " مفتوحةً في برنامجٍ آخر. أغلقه ثم أعد المحاولة.")
    dst = images_dir() / (_safe_name(model_no) + ext)
    shutil.copyfile(src, dst)
    # تاريخ الملف «الآن» لا تاريخ الملف المصدر: به يُعرف أنه الأحدث،
    # ويتغيّر رابطه في رابط المدير فلا يعرض الجوال الصورة السابقة
    os.utime(dst, None)
    return str(dst)


def remove_image(model_no):
    """يحذف صورة الموديل إن وُجدت — وأصلها المحفوظ وسجلّها معها.

    بكل امتداداتها (4.67): كان يُحذف ملفٌ واحد فيبقى غيره إن تعدّد.
    """
    _meta_set(model_no, None)
    safe = _safe_name(model_no)
    _drop_files(_orig_dir() / safe)
    had = image_path(model_no) is not None
    left = _drop_files(images_dir() / safe)
    return had and not left


def models_with_images(conn=None):
    """أرقام الموديلات التي لها صور."""
    out = set()
    try:
        for f in images_dir().iterdir():
            if f.suffix.lower() in IMAGE_EXTS:
                out.add(f.stem)
    except Exception:
        pass
    return out


def delete_model(conn, model_no, username, reason=""):
    """يحذف موديلاً بكامله — يفكّ ارتباط كل أطقمه به.

    **بلا أي أثر محاسبي**: الموديل تصنيف وصفي لا حساب له ولا يدخل في
    أي قيد. حذفه يفكّ الرابط فقط — الأطقم تبقى بأوزانها وحالاتها
    وفواتيرها كما هي تماماً، وتنتقل لمجموعة «بلا موديل».
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "حذف الموديلات")
    from services.audit import log_action
    name = str(model_no or "").strip()
    if not name:
        raise ValueError("حدّد الموديل المراد حذفه")
    _italian_guard(old=name)
    n = conn.execute(
        "SELECT COUNT(*) c FROM work_orders"
        " WHERE is_deleted=0 AND TRIM(COALESCE(model_no,''))=?",
        (name,)).fetchone()["c"]
    conn.execute(
        "UPDATE work_orders SET model_no=NULL"
        " WHERE TRIM(COALESCE(model_no,''))=?", (name,))
    conn.execute(
        "UPDATE wo_batch_lines SET model_no=NULL"
        " WHERE TRIM(COALESCE(model_no,''))=?", (name,))
    removed_img = remove_image(name)
    log_action(conn, username, "delete", "work_orders", None,
               f"حذف الموديل «{name}»: فُكّ عن {n} طقم"
               + (" · حُذفت صورته" if removed_img else "")
               + (f" | {reason}" if reason else ""))
    return {"model": name, "count": n, "image": removed_img}
