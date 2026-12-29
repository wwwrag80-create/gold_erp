# -*- coding: utf-8 -*-
"""دليل الموديلات — تصنيف الأطقم بتصميمها.

**الفكرة المحاسبية**: رقم الموديل تصنيف **وصفي** لا مالي — يجمع أرقام الباركود التي تشترك في التصميم نفسه. فلا يُنشأ له حساب في الدليل ولا
يدخل في أي قيد، لكنه يجيب سؤالاً إدارياً مهماً:

    «موديل الخاتم رقم 55: كم قطعة منه بيعت وأين، وكم بقي بالخزنة؟»

البنية شجرية كدليل الحسابات:

    ◄ الموديل 55                    (الإجمالي)
        ├─ المبيعات                 (خرجت وعند العملاء)
        │    └─ الباركود + العميل
        └─ الموجود                  (متاح للبيع في الذهب المشغول)
             └─ الباركود + الوزن
"""
import os
import re
from core import safefile
from database.database import after_commit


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


# 5.12.41: باركودٍ «فيه أحجار» = خانة الأحجار **و**خانة الأحجار بعد الخصم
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
    """أرقام الباركود (المعرّفات) التي فيها أحجار وأحجار بعد الخصم."""
    return {r[0] for r in conn.execute(
        "SELECT w.id FROM work_orders w WHERE w.is_deleted=0 AND "
        + STONES_SQL)}


def list_models(conn, date_from=None, date_to=None):
    """كل الموديلات المسجّلة مع إجمالياتها — ومعها في السنة الجديدة موديلات
    السنوات السابقة وقطعها (5.12.88): الدليل لا يبدأ فارغاً."""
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
    named, by = namer(conn), {}

    def at(model):
        return by.setdefault(named(model), {
            "model": named(model), "count": 0, "in_count": 0, "out_count": 0,
            "in_weight": 0.0, "out_weight": 0.0, "stones": False,
            "any_stones": False})
    for r in rows:
        m = at(r["mno"])
        m["count"] += r["n"]
        m["in_count"] += r["in_n"] or 0
        m["out_count"] += r["out_n"] or 0
        m["in_weight"] = round(m["in_weight"] + (r["in_w"] or 0.0), 2)
        m["out_weight"] = round(m["out_weight"] + (r["out_w"] or 0.0), 2)
        m["stones"] = m["stones"] or bool(r["has_st"])
        m["any_stones"] = m["any_stones"] or bool(r["has_any"])
    for p in _earlier_pieces(conn):
        d = p["ins"][0][0] if p["ins"] else ""
        if (date_from and d < date_from) or (date_to and d > date_to):
            continue
        m = at(p["model"])
        side = "out" if p["status"] == "sold" else "in"
        m["count"] += 1
        m[side + "_count"] += 1
        m[side + "_weight"] = round(m[side + "_weight"] + (
            p["reg"] if side == "out" else p["weight"]), 2)
        m["stones"] = m["stones"] or p["stones"]
        m["any_stones"] = m["any_stones"] or p["any_stones"]
    return list(by.values())


BARE = "— بلا موديل —"


def _earlier_pieces(conn):
    """قطع السنوات السابقة التي لم تدخل هذه السنة (`model_years.extra`)."""
    from models import model_years as my
    return my.extra(conn)


def best_name(votes):
    """الاسم الظاهر من {الاسم كما كُتب: عدد مرّاته}: أكثرُها كتابةً."""
    return min(votes.items(), key=lambda t: (-t[1], t[0]))[0]


def namer(conn):
    """دالةٌ تعيد **الاسم الواحد** للموديل كيفما كُتب رقمه (5.12.89).

    «B2» و« b2 » و«B٢» موديلٌ واحد (`canon_model`): كان الدليل يكرّره صفّين
    والأعمار والربحية تعدّه واحداً. فيظهر في كل شاشةٍ باسمٍ واحد — أكثر ما
    كُتب — ويجتمع عدده وصورته وأطقمه. ولا يُغيَّر ما كُتب في البيانات."""
    votes = {}

    def add(m, n):
        v = votes.setdefault(canon_model(m), {})
        v[m] = v.get(m, 0) + n
    for r in conn.execute(
            "SELECT TRIM(model_no) m, COUNT(*) n FROM work_orders"
            " WHERE is_deleted=0 AND TRIM(COALESCE(model_no,''))<>''"
            " AND COALESCE(is_service,0)=0 AND work_order_no NOT LIKE '⚖%'"
            " GROUP BY 1"):
        add(r["m"], r["n"])
    for p in _earlier_pieces(conn):
        if p["model"]:
            add(p["model"], 1)
    shown = {k: best_name(v) for k, v in votes.items()}

    def name(model):
        model = str(model or "").strip()
        if not model or model.startswith("—"):
            return BARE
        return shown.setdefault(canon_model(model), model)
    return name


def _earlier_item(p):
    """قطعةُ سنةٍ سابقة كما يعرضها الدليل — بلا `id`: لا تُعدَّل من هنا."""
    from models import model_years as my
    sold = p["status"] == "sold"
    got = (my.last_out(p) if sold else my.last_in(p)) or ("", "")
    return {"id": None, "wo": p["wo"], "year": p["year"],
            "reg": round(p["reg"] if sold else p["weight"], 2),
            "standing": round(p["standing"], 2), "gold": round(p["gold"], 2),
            "holder": (got[1] or "—") if sold else "—",
            "stones": p["stones"], "any_stones": p["any_stones"],
            "date": got[0] or p["created"]}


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
    named, out = namer(conn), {}

    def add(model, lo, hi):
        a, b = out.get(named(model), (lo, hi))
        out[named(model)] = (min(a, lo), max(b, hi))
    for r in rows:
        add(r["mno"], float(r["lo"] or 0), float(r["hi"] or 0))
    for p in _earlier_pieces(conn):
        w = p["weight"] if mode == "in_stock" else p["reg"]
        if p["bulk"] or w <= 0 or (mode in ("in_stock", "sold")
                                   and p["status"] != mode):
            continue
        add(p["model"], w, w)
    return out


def model_items(conn, model_no, branch):
    """أطقم الموديل في فرع محدد — من الدليل نفسه (`full_catalog`).

    `branch='sold'`     → الخارجة المباعة، مع اسم آخر من أخذها
    `branch='in_stock'` → المتاحة في الذهب المشغول
    """
    g = full_catalog(conn).get(namer(conn)(model_no)) or {}
    return g.get("sold" if branch == "sold" else "in_stock") or []


def _last_moves(conn, ids, kind):
    """{معرّف الطقم: تاريخ آخر خروجٍ (sale) أو آخر رجوعٍ (sale_return)} —
    والفاتورة الملغاة بعكسٍ لم تُخرجه ولم تُدخله."""
    from models import reversal
    skip = reversal.cancelled_invoice_ids(conn)
    out = {}
    for i in range(0, len(ids), 400):
        chunk = ids[i:i + 400]
        ph = ",".join("?" * len(chunk))
        for r in conn.execute(
                "SELECT it.work_order_id wid, i.id, i.invoice_date d"
                " FROM invoice_items it JOIN invoices i ON i.id=it.invoice_id"
                f" WHERE it.work_order_id IN ({ph}) AND i.is_deleted=0"
                " AND i.kind=? ORDER BY i.invoice_date, i.id",
                chunk + [kind]):
            if r["id"] not in skip:
                out[r["wid"]] = r["d"]       # الأحدث يغلب كما في `_holders`
    return out


def full_catalog(conn):
    """الدليل كاملاً في استعلامٍ واحد: {الموديل: {"sold": […], "in_stock": […]}}.

    القيم كما يعيدها `model_items` تماماً — لكن بلا استعلامين لكل موديل:
    صفحة المدير على الجوال (`services.models_web`) تعرض الدليل كلّه دفعةً
    واحدة، ومصنعٌ بخمسمئة موديل كان يعني ألف استعلام لكل فتح.

    `date` **تاريخ آخر حركةٍ للطقم** (5.12.89): ما في الخزنة بتاريخ آخر
    دخولٍ لها — توريده أو آخر مرتجعٍ رجع به — وما في الخارج بآخر خروج.
    فالعمر هنا وفي «أعمار الموديلات» من يومٍ واحد.
    """
    rows = conn.execute(
        "SELECT w.id, w.work_order_no wo,"
        " (CASE WHEN w.status='in_stock' THEN COALESCE(w.remaining_weight, w.registered_weight)"
        "  ELSE w.registered_weight END) reg,"
        " w.standing_gold standing, w.gold_weight gold, w.status st,"
        " COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        " COALESCE(e.entry_date, substr(w.created_at,1,10)) created,"
        " " + STONES_SQL + " has_st, " + ANY_STONES_SQL + " has_any"
        " FROM work_orders w LEFT JOIN journal_entries e ON e.id=w.entry_id"
        " WHERE w.is_deleted=0"
        " AND COALESCE(w.is_service,0)=0 AND w.work_order_no NOT LIKE '⚖%'"
        " AND w.status IN ('sold','in_stock')"
        " ORDER BY w.work_order_no").fetchall()
    sold_ids = [r["id"] for r in rows if r["st"] == "sold"]
    names = _holders(conn, sold_ids)
    dates = _last_moves(conn, sold_ids, "sale")
    dates.update(_last_moves(conn, [r["id"] for r in rows
                                    if r["st"] != "sold"], "sale_return"))
    named, out = namer(conn), {}
    for r in rows:                       # بترتيب الباركود
        g = out.setdefault(named(r["mno"]), {"sold": [], "in_stock": []})
        sold = r["st"] == "sold"
        g["sold" if sold else "in_stock"].append({
            "id": r["id"], "wo": r["wo"],
            "reg": round(r["reg"] or 0, 2),
            "standing": round(r["standing"] or 0, 2),
            "gold": round(r["gold"] or 0, 2),
            "holder": (names.get(r["id"]) or "—") if sold else "—",
            "stones": bool(r["has_st"]),
            "any_stones": bool(r["has_any"]),
            "date": dates.get(r["id"]) or r["created"] or ""})
    # 5.12.88: قطع السنوات السابقة — وما دخل منها هذه السنة برصيدٍ افتتاحي
    # تاريخُه آخرُ دخولٍ فعليّ له لا يوم تسجيل الرصيد
    from models import model_years as my
    old = my.carried(conn)
    if old:
        for g in out.values():
            for i in g["in_stock"] + g["sold"]:
                p = old.get(i["id"])
                if not p:
                    continue
                sold = p["status"] == "sold"
                got = my.last_out(p) if sold else my.last_in(p)
                if got:
                    i["date"] = got[0]
                    if sold:             # وصاحبه إن بِيع في سنةٍ سابقة
                        i["holder"] = got[1]
    touched = set()
    for p in _earlier_pieces(conn):
        name = named(p["model"])
        g = out.setdefault(name, {"sold": [], "in_stock": []})
        side = "sold" if p["status"] == "sold" else "in_stock"
        g[side].append(_earlier_item(p))
        touched.add((name, side))
    for name, side in touched:
        out[name][side].sort(key=lambda i: str(i["wo"]))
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
SUPPLY_ENTRY = ("e.source_table='work_orders' AND e.id NOT IN ("
                "SELECT jl.entry_id FROM journal_lines jl JOIN accounts ja"
                " ON ja.id=jl.account_id WHERE ja.code='3900'"
                " AND jl.entry_id IS NOT NULL)")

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
   AND w.id NOT IN (SELECT l2.work_order_id FROM wo_batch_lines l2
                    WHERE l2.work_order_id IS NOT NULL)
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


def _received_rows(conn, d1, d2):
    """سطور الوارد في فترةٍ من قاعدةٍ واحدة — وأين القطعة فيها الآن."""
    rows = conn.execute(_RECV_SQL, (d1, d2, d1, d2)).fetchall()
    names = _holders(conn, {r["wid"] for r in rows if r["st"] == "sold"})
    return [{                            # الموديل كما كُتب — يُوحَّد بعدها
        "model": (r["mno"] or "").strip() or BARE,
        "id": r["wid"], "wo": r["wo"], "reg": round(float(r["reg"] or 0), 2),
        "wage": round(float(r["wage"] or 0), 2),
        "date": r["d"] or "", "bulk": bool(r["bulk"]),
        # 5.12.43: أحجار هذا السطر نفسه (لا مجموع الرقم التجميعي)
        "stones": bool(r["has_st"]), "any_stones": bool(r["has_any"]),
        "safe": r["st"] != "sold",
        "holder": (SAFE if r["st"] != "sold"
                   else (names.get(r["wid"]) or "جهة"))} for r in rows]


def _received_before(conn, d1, d2):
    """الوارد في السنوات السابقة ضمن الفترة (5.12.88) — ومكان كل قطعةٍ
    **اليوم**: قد تكون بِيعت أو رجعت في السنة المفتوحة."""
    from models import model_years as my
    rows = my.each_earlier(conn, lambda c: _received_rows(c, d1, d2))
    if not rows:
        return []
    now = {p["wo"]: p for p in my.pieces(conn)
           if p["carried"] or p["year"] is not None}
    for r in rows:
        p = now.get(str(r["wo"]))
        r["id"] = p["id"] if p else None
        if p and not r["bulk"]:
            r["safe"] = p["status"] != "sold"
            r["holder"] = (SAFE if r["safe"]
                           else (my.last_out(p) or ("", "جهة"))[1])
    return rows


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
    named = namer(conn)
    want = {named(m) for m in (models or []) if str(m).strip()}
    rows = _received_rows(conn, d1, d2) + _received_before(conn, d1, d2)
    groups = {}
    for r in rows:
        mno = named(r["model"])
        if want and mno not in want:
            continue
        groups.setdefault(mno, []).append(r)

    out, t_n, t_w, in_n, in_w = [], 0, 0.0, 0, 0.0
    for mno in sorted(groups):
        items, g_n, g_w, g_in, g_inw = [], 0, 0.0, 0, 0.0
        for i in sorted(groups[mno], key=lambda x: (x["date"],
                                                    str(x["wo"]))):
            i = {k: v for k, v in i.items() if k != "model"}
            items.append(i)
            reg, safe = i["reg"], i["safe"]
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
    أراد «ماذا ورد آخر مرة» وجده في أول السطر. وفي السنة الجديدة تتبعها
    أيامُ السنوات السابقة (5.12.88).
    """
    from models import model_years as my
    out = _received_days(conn, limit)
    have = {r["date"] for r in out}
    out += [r for r in my.each_earlier(
        conn, lambda c: _received_days(c, limit)) if r["date"] not in have]
    out.sort(key=lambda r: r["date"], reverse=True)
    return out[:int(limit)]


def _received_days(conn, limit):
    rows = conn.execute(f"""
        SELECT d, COUNT(*) n, ROUND(SUM(reg),2) w,
               COUNT(DISTINCT COALESCE(mno,'')) k FROM (
          SELECT e.entry_date d, l.registered_weight reg,
                 COALESCE(NULLIF(TRIM(w.model_no),''),
                          NULLIF(TRIM(l.model_no),'')) mno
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
             AND w.id NOT IN (SELECT l2.work_order_id FROM wo_batch_lines l2
                    WHERE l2.work_order_id IS NOT NULL)
             AND {SUPPLY_ENTRY})
         WHERE d IS NOT NULL AND d<>''
         GROUP BY d ORDER BY d DESC LIMIT ?""", (int(limit),)).fetchall()
    return [{"date": r["d"], "count": r["n"], "weight": r["w"] or 0.0,
             "models": r["k"]} for r in rows]


def model_names(conn):
    """أرقام الموديلات المسجّلة — للاقتراح في شاشة التوريد: كلٌّ مرةً واحدة
    كيفما كُتب. وموديلات السنوات السابقة منها (5.12.88): السنة الجديدة لا
    تنسى موديلاً."""
    named = namer(conn)
    out = {named(r["m"]) for r in conn.execute(
        "SELECT DISTINCT TRIM(model_no) m FROM work_orders"
        " WHERE is_deleted=0 AND model_no IS NOT NULL"
        " AND TRIM(model_no)<>''")}
    out |= {named(p["model"]) for p in _earlier_pieces(conn) if p["model"]}
    return sorted(out)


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


def _spellings(conn, key):
    """كل ما كُتب به هذا الموديل في القاعدة: «B2» و«b2» و«B٢».

    يشمل المحذوف عمداً: طقمٌ حُذف من القوائم وبقيت فواتيره يتبع موديله في
    إعادة التسمية والحذف — وإلا بقي اسمه القديم في الربحية والفاتورة."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT TRIM(model_no) FROM work_orders"
        " WHERE TRIM(COALESCE(model_no,''))<>''"
        " UNION SELECT DISTINCT TRIM(model_no) FROM wo_batch_lines"
        " WHERE TRIM(COALESCE(model_no,''))<>''")
        if canon_model(r[0]) == key]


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
    k, n = canon_model(old_no), 0
    for m in _spellings(conn, k):
        n += conn.execute(
            "SELECT COUNT(*) FROM work_orders WHERE is_deleted=0"
            " AND TRIM(COALESCE(model_no,''))=?", (m,)).fetchone()[0]
        # 5.12.89: وما حُذف وبقيت فواتيره أيضاً — وإلا بقي الاسم القديم
        # سطراً في الربحية وعلى الفاتورة المطبوعة
        conn.execute("UPDATE work_orders SET model_no=?"
                     " WHERE TRIM(COALESCE(model_no,''))=?", (new_no, m))
        conn.execute("UPDATE wo_batch_lines SET model_no=?"
                     " WHERE TRIM(COALESCE(model_no,''))=?", (new_no, m))
    n += sum(1 for p in _earlier_pieces(conn)
             if canon_model(p["model"]) == k)
    # 5.12.88: وأطقمه في السنوات السابقة تُقرأ باسمه الجديد (قواعدها لا تُمسّ)
    from models import model_years as my
    my.remember_rename(conn, old_no, new_no)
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
        cur, has = image_path(old_no), image_path(new_no)
        new_safe = _safe_name(new_no)
        if cur is None or not new_safe or cur.stem == new_safe or (
                has is not None and has != cur):
            return False
        o, m = original_path(old_no), image_meta(old_no)
        if m:
            _meta_set(old_no, None)
        cur.replace(images_dir() / (new_safe + cur.suffix))
        if o is not None:
            o.replace(o.parent / (new_safe + o.suffix))
        if m:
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
                f"الباركود {wo['work_order_no']} موديله «{ITALIAN_MODEL}»"
                " دائماً — لا يقبل موديلاً آخر.")
    else:
        m = model_for(wo["work_order_no"], m)
    conn.execute("UPDATE work_orders SET model_no=? WHERE id=?", (m, wo_id))
    if not wo["is_bulk"]:
        conn.execute("UPDATE wo_batch_lines SET model_no=?"
                     " WHERE work_order_id=?", (m, wo_id))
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


_IDX = {"key": None, "map": {}, "canon": {}, "at": 0, "t": 0.0}
_IDX_TICK = 2_500_000_000        # دقّة تاريخ المجلد: 16 م.ث (NTFS) — ثانيتان (FAT)
_IDX_FRESH = 0.05


def _image_index(d):
    """{اسم الملف بلا امتداد: [أسماء ملفاته]} لمجلد الصور — قراءةٌ واحدة
    للمجلد تُعاد ما لم يتغيّر (5.3.6). كان كل موديلٍ يُفحص بخمس عمليات
    على القرص (امتدادٌ امتداد): دليلٌ من 400 موديل = 2000 عملية عند كل
    فتح — وعلى ويندوز مع مضاد الفيروسات يصير ذلك ثوانيَ."""
    import os
    import time
    try:
        mt = os.stat(d).st_mtime_ns
    except OSError:
        return {}
    key = (str(d), mt)
    # 5.12.125: صورةٌ تُضاف بعد القراءة في «دقّة الساعة» نفسها لا تغيّر تاريخ
    # المجلد — فكانت لا تظهر حتى يتغيّر المجلد ثانيةً. فما قُرئ والمجلد
    # تغيّر للتوّ تُعاد قراءته (كل 50 م.ث على الأكثر)
    if _IDX["key"] != key or (
            _IDX["at"] - mt < _IDX_TICK
            and not 0 <= time.monotonic() - _IDX["t"] < _IDX_FRESH):
        now, t = time.time_ns(), time.monotonic()
        m = {}
        try:
            with os.scandir(d) as it:
                for e in it:
                    stem, ext = os.path.splitext(e.name)
                    if ext.lower() in IMAGE_EXTS:
                        m.setdefault(stem, []).append(e.name)
        except OSError:
            m = {}
        # 5.12.88: «a» و«A» و«A١» موديلٌ واحد — فصورته واحدة كيفما كُتب
        cn = {}
        for stem in m:
            cn.setdefault(canon_model(stem), stem)
        _IDX.update(key=key, map=m, canon=cn, at=now, t=t)
    return _IDX["map"]


def _stem(model_no):
    """اسم ملف صورة الموديل: باسمه كما كُتب إن وُجد، وإلا بأي كتابةٍ له
    («b2» صورته «B2.png») — وإلا اسمُه هو لصورةٍ جديدة."""
    safe = _safe_name(model_no)
    if not safe or safe in _image_index(images_dir()):
        return safe
    return _IDX["canon"].get(canon_model(safe)) or safe


def image_path(model_no):
    """مسار صورة الموديل إن وُجدت (الأحدث إن تعدّدت امتداداتها)."""
    d = images_dir()
    safe = _stem(model_no)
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
    return _newest(images_dir() / ORIG_DIR / _stem(model_no))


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


def _place(tmp, dst):
    """يضع الصورة الجاهزة باسمها ثم يحذف القديمة بامتداداتها الأخرى."""
    from services.usb_mirror import _replace
    safefile.flush(tmp)
    _replace(tmp, dst)
    _IDX["key"] = None
    return _drop_files(dst.with_suffix(""), but=dst.suffix.lower())


def _drop_files(base, tries=8, but=None):
    """يحذف ملفات `base` بكل امتدادات الصور — ويعيد ما تعذّر حذفه.

    ويندوز لا يحذف ملفاً مفتوحاً: رابط المدير يقرأ الصورة ليصغّرها،
    والشاشات تقرؤها لتعرضها — لحظاتٍ قصيرة. فيُعاد الحذف قليلاً بدل أن
    يُترك القديم بصمتٍ فيظهر مكان الجديد.
    """
    import time
    left = []
    _IDX["key"] = None
    for ext in IMAGE_EXTS:
        if ext == but:
            continue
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
        return json.loads(safefile.read_text(
            images_dir() / ORIG_DIR / META))
    except Exception:
        return {}


def _meta_save(data):
    try:
        safefile.write_json(_orig_dir() / META, data, keep=True)
    except OSError:
        pass


def image_meta(model_no):
    return _meta_load().get(_stem(model_no)) or {}


def _meta_set(model_no, info):
    d = _meta_load()
    if info is None:
        d.pop(_stem(model_no), None)
    else:
        d[_stem(model_no)] = info
    _meta_save(d)


def _backup_original(model_no):
    """الأصل محفوظاً (يُنسخ مرةً واحدة) — ويعيد (مساره، هل نُسخ الآن)."""
    cur = image_path(model_no)
    if cur is None:
        raise ValueError("لا توجد صورة لهذا الموديل")
    orig = original_path(model_no)
    if orig is not None:
        return orig, False
    orig = _orig_dir() / cur.name
    safefile.copy(cur, orig, times=True)
    return orig, True


def _install(model_no, tmp):
    # 5.12.134: الجديدة تأخذ مكانها **أولاً** ثم يُحذف ما بامتدادٍ آخر — كان
    # الحذف أولاً، فانقطاعُ الكهرباء بينهما يترك الموديل بلا صورة
    safe = _stem(model_no)
    _place(tmp, images_dir() / (safe + ".png"))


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
    safe = _stem(model_no)
    dst = images_dir() / (safe + orig.suffix)
    _place(orig, dst)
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
    # 5.12.134: الجديدة تُنسخ وتصل القرص ثم تأخذ مكانها، ثم تُحذف السابقة
    # (وأصلها) — كان الحذف أولاً، فانقطاعُ الكهرباء بينهما يُضيع الصورتين
    was, name = _stem(model_no), _safe_name(model_no)
    dst = images_dir() / (name + ext)
    tmp = images_dir() / (name + ".new.tmp")
    try:
        safefile.copy(src, tmp)
        left = _place(tmp, dst)
    except PermissionError:
        raise ValueError("تعذّر استبدال الصورة السابقة لهذا الموديل — قد تكون"
                         " مفتوحةً في برنامجٍ آخر. أغلقه ثم أعد المحاولة.")
    finally:
        tmp.unlink(missing_ok=True)
    if was and was != name:
        # كُتب اسمه بحروفٍ أخرى («b2» و«B2»): وويندوز يعدّهما ملفاً واحداً
        same = os.name == "nt" and was.casefold() == name.casefold()
        left += _drop_files(images_dir() / was, but=ext if same else None)
    _meta_set(was, None)
    _meta_set(name, None)
    for stem in {was, name} - {""}:
        left += _drop_files(_orig_dir() / stem)
    if left:
        raise ValueError("حُفظت الصورة الجديدة، وبقيت السابقة لم تُحذف — قد"
                         " تكون مفتوحةً في برنامجٍ آخر. أغلقه ثم أعد المحاولة.")
    # تاريخ الملف «الآن» لا تاريخ الملف المصدر: به يُعرف أنه الأحدث،
    # ويتغيّر رابطه في رابط المدير فلا يعرض الجوال الصورة السابقة
    os.utime(dst, None)
    _IDX["key"] = None
    return str(dst)


def remove_image(model_no):
    """يحذف صورة الموديل إن وُجدت — وأصلها المحفوظ وسجلّها معها.

    بكل امتداداتها (4.67): كان يُحذف ملفٌ واحد فيبقى غيره إن تعدّد.
    """
    _meta_set(model_no, None)
    safe = _stem(model_no)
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
    k, n = canon_model(name), 0
    for m in _spellings(conn, k):
        n += conn.execute(
            "SELECT COUNT(*) c FROM work_orders"
            " WHERE is_deleted=0 AND TRIM(COALESCE(model_no,''))=?",
            (m,)).fetchone()["c"]
        conn.execute(
            "UPDATE work_orders SET model_no=NULL"
            " WHERE TRIM(COALESCE(model_no,''))=?", (m,))
        conn.execute(
            "UPDATE wo_batch_lines SET model_no=NULL"
            " WHERE TRIM(COALESCE(model_no,''))=?", (m,))
    n += sum(1 for p in _earlier_pieces(conn)
             if canon_model(p["model"]) == k)
    from models import model_years as my
    my.remember_rename(conn, name, "")
    removed_img = image_path(name) is not None
    after_commit(lambda: remove_image(name))     # بعد ثبوت الحذف لا قبله
    log_action(conn, username, "delete", "work_orders", None,
               f"حذف الموديل «{name}»: فُكّ عن {n} طقم"
               + (" · حُذفت صورته" if removed_img else "")
               + (f" | {reason}" if reason else ""))
    return {"model": name, "count": n, "image": removed_img}
