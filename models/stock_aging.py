# -*- coding: utf-8 -*-
"""أعمار الموديلات — ما رقد في المخزن، ومنذ متى.

**السؤال الذي وُجد لأجله**: تقرير المخزون يقول «في المخزن ٨٤٠ طقماً
وزنها ١٢ كيلو». وهذا رقمٌ لا يُتَّخذ عليه قرار. الذي يُتَّخذ عليه
قرارٌ هو: **كم منها راقدٌ منذ أكثر من تسعين يوماً**.

فالطقم الذي دخل المخزن أمس بضاعة، والطقم الذي دخله قبل سنةٍ مالٌ
مدفونٌ في الرفّ: ذهبُه مجمَّدٌ لا يدور، وأجرةُ تصنيعه صُرفت على
العامل ولم تُحصَّل من أحد. والمصنع الذي نصفُ مخزونه فوق التسعين
يشتري ذهباً جديداً وهو لا يحتاجه.

**والقياس هو قياس أعمار الديون نفسه** — الفئات نفسها والتسميات
نفسها (`models.aging.BUCKET_LABELS`)، فلا يقرأ المستخدم «أقل من ٣٠»
في شاشةٍ و«٠–٣٠» في أخرى للمعنى ذاته.

**وتاريخ الدخول يُؤخذ من القيد لا من وقت إنشاء السجل**: السجل قد
يُدخَل اليوم لدفعةٍ ورَدَت الشهر الماضي، فعمرها من تاريخ قيدها لا من
لحظة كتابتها. و`created_at` احتياطٌ لا أصل.

**والرقم التجميعي (00010 · 0010) لا عمر له**: هو رصيد وزنٍ لا قطعة — يزيد
وينقص بلا هوية، فلو عُومل كقطعةٍ عمرها عمر سجلّه لأظهر التقرير عشرات
الكيلوات «راكدة منذ سنتين» وهي تدور كل يوم. فيُفصل في سطرٍ مستقلّ
يُعلَن فيه أنه بلا عمر، ولا يدخل الفئات.

**والعرض صفٌّ لكل موديل** (5.12.88 بطلب صاحب النظام): الموديل وصورته
وعدده وأكثر عمرٍ وأقله، و«التفاصيل» تفتح أرقام تشغيله كلها بأعمارها —
فلا يتكرّر الموديل في الجدول ولا تضيع القطعة (`group`).

قراءةٌ محضة: لا تكتب رقماً ولا تُنشئ قيداً.
"""
import datetime as _dt

from models.aging import BUCKETS, BUCKET_LABELS
from services import numfmt as _nf

NO_MODEL = "— بلا موديل —"


def _days(a, b):
    try:
        d1 = _dt.date.fromisoformat(str(a)[:10])
        d2 = _dt.date.fromisoformat(str(b)[:10])
        return max(0, (d2 - d1).days)
    except Exception:
        return 0


def _bucket(n):
    for i, (lo, hi) in enumerate(BUCKETS):
        if n >= lo and (hi is None or n <= hi):
            return i
    return len(BUCKETS) - 1


def _today():
    """«اليوم» داخل السنة التي تُقرأ (5.12.95)."""
    from services import year_db
    return year_db.ref_today().isoformat()


def as_list(model):
    """يقبل المرشِّح نصّاً واحداً أو قائمةً — والفارغ يعني «الكل».

    شاشةُ التقرير تُرشِّح بموديلٍ أو بعدة موديلات، والنموذج لا يعرف
    أيَّهما جاء. فيُوحَّد هنا مرةً واحدة بدل أن يتكرّر الفحص في كل
    موضع يستعمل المرشِّح.
    """
    if not model:
        return []
    if isinstance(model, str):
        return [model.strip()] if model.strip() else []
    return [str(x).strip() for x in model if str(x).strip()]


def _wanted(model):
    """مرشِّح الموديلات بهويتها («a12» = «A١٢») — أو None للكل."""
    from models.models_catalog import canon_model
    chosen = as_list(model)
    return {canon_model(x) for x in chosen} if chosen else None


def _rows(conn, model=None):
    """قطع المصنع من سجلّها الواحد عبر السنوات (`model_years`) — بالترشيح."""
    from models import model_years as my
    from models.models_catalog import canon_model
    want = _wanted(model)
    return [p for p in my.pieces(conn)
            if want is None or canon_model(p["model"]) in want]


def items(conn, as_of=None, model=None):
    """كل قطعةٍ في المخزن بعمرها — الأقدم أولاً.

    `as_of` تاريخ القياس؛ ما دخل بعده لا يُحسب.

    `model` موديلٌ واحد أو عدة موديلات — والفارغ يعني كلَّ المخزن.

    5.3.1: **العمر من آخر دخولٍ للخزنة** — التوريد، أو آخر مرتجعٍ رجعت به:
    طقمٌ خرج ثم رجع يبدأ عمره من يوم رجوعه، لا من توريده.
    5.12.88: وفي السنة الجديدة يبقى العمر كما كان — من آخر دخولٍ فعليّ لها
    في السنة التي دخلت فيها، لا من يوم رصيدها الافتتاحي. و`year` سنةُ قطعةٍ
    من سنةٍ سابقة لم يُدخل رصيدها في هذه السنة بعد.
    """
    from models import model_years as my
    as_of = as_of or _today()
    out = []
    for r in _rows(conn, model):
        if r["status"] != my.IN_STOCK:
            continue
        got = my.last_in(r, as_of)
        if got is None:
            continue
        in_date, how = got
        n = _days(in_date, as_of)
        wt, wpg = r["weight"], r["wage_per_gram"]
        out.append({
            "id": r["id"], "wo_no": r["wo"], "year": r["year"],
            "model": r["model"] or NO_MODEL,
            "weight": round(wt, 3), "wage_per_gram": round(wpg, 2),
            "idle_wage": round(wt * wpg, 2),
            "in_date": in_date, "how": how,
            "days": n, "bucket": _bucket(n),
            "is_bulk": r["bulk"], "item_type": r["item_type"],
            "small_stones": round(r["small_stones"], 2),
            "big_stones": round(r["big_stones"], 2),
        })
    if not as_list(model) or _wanted(NO_MODEL) & _wanted(model):
        w = _loose_gold(conn, as_of)
        if w:
            out.append(w)
    out.sort(key=lambda x: (-x["days"], -x["weight"]))
    return out


def model_list(conn):
    """[(الموديل، عدد قطعه)] لقائمة الاختيار — ما في الخزنة وما في الخارج."""
    from models.models_catalog import model_key
    ms = group([{"model": p["model"] or NO_MODEL, "days": 0, "wo_no": p["wo"],
                 "weight": 0.0} for p in _rows(conn) if not p["bulk"]])
    return sorted(((m["model"], m["count"]) for m in ms),
                  key=lambda t: model_key(t[0]))


def _loose_gold(conn, as_of):
    """ذهبٌ في الخزنة سُجّل بوزنه وحده بلا رقم تشغيل — سطرٌ واحد بلا عمر
    كالأرقام التجميعية: وزنٌ لا قطعة. أو None."""
    from models.inventory import WEIGHT_PREFIX, WEIGHT_SHOWN
    r = conn.execute(
        "SELECT COUNT(*) n, SUM(COALESCE(w.remaining_weight,"
        " w.registered_weight)) wt, SUM(COALESCE(w.remaining_weight,"
        " w.registered_weight)*w.wage_per_gram) wg FROM work_orders w"
        " LEFT JOIN journal_entries e ON e.id=w.entry_id"
        " WHERE w.is_deleted=0 AND w.status='in_stock'"
        " AND w.work_order_no LIKE ?"
        " AND COALESCE(e.entry_date, substr(w.created_at,1,10)) <= ?",
        (WEIGHT_PREFIX + "%", as_of)).fetchone()
    if not r["n"]:
        return None
    return {"id": None, "wo_no": WEIGHT_SHOWN, "year": None,
            "model": NO_MODEL, "weight": round(float(r["wt"] or 0), 3),
            "wage_per_gram": 0.0, "idle_wage": round(float(r["wg"] or 0), 2),
            "in_date": "", "how": "—", "days": 0, "bucket": 0,
            "is_bulk": True, "item_type": "", "small_stones": 0.0,
            "big_stones": 0.0}


def outside(conn, as_of=None, model=None):
    """أرقام التشغيل في الخارج (عند العملاء) — كم لها خارج الخزنة.

    العمر من **آخر خروج** (آخر فاتورة مبيعات): طقمٌ خرج ثم رجع ثم خرج
    يُحسب من خروجه الأخير — ورجوعه يُخرجه من هذا القسم إلى الخزنة. وما
    بِيع في سنةٍ سابقة يبقى هنا في السنة الجديدة حتى يرجع (5.12.88).
    """
    from models import model_years as my
    as_of = as_of or _today()
    out = []
    for r in _rows(conn, model):
        if r["status"] != my.SOLD or r["bulk"]:
            continue
        got = my.last_out(r, as_of)
        if got is None:
            continue
        d, holder = got
        n = _days(d, as_of)
        out.append({
            "id": r["id"], "wo_no": r["wo"], "year": r["year"],
            "model": r["model"] or NO_MODEL,
            "weight": round(r["reg"], 3),
            "out_date": d, "holder": holder,
            "days": n, "bucket": _bucket(n),
        })
    out.sort(key=lambda x: (-x["days"], -x["weight"]))
    return out


def group(rows):
    """صفٌّ واحد لكل موديل (5.12.88): عدده ووزنه وأكثر عمرٍ فيه وأقله، ومعه
    `rows` أرقامُ تشغيله بأعمارها — الأقدم أولاً.

    «أبغى قسم أعمار الموديلات ما يكرّر الموديل: الموديل وجنبه العدد، وجنبه
    أكثر عمر وأقل عمر، وتفاصيل أرقامهم وأعمارهم كلهم». والموديل واحدٌ مهما
    اختلفت كتابة رقمه. والترتيب بأقدم قطعةٍ فيه."""
    from models.models_catalog import canon_model
    by = {}
    for x in rows:
        by.setdefault(canon_model(x["model"]), []).append(x)
    out = []
    for xs in by.values():
        xs = sorted(xs, key=lambda x: (-x["days"], str(x["wo_no"])))
        names = {}
        for x in xs:
            names[x["model"]] = names.get(x["model"], 0) + 1
        out.append({
            "model": max(names.items(), key=lambda t: t[1])[0],
            "count": len(xs),
            "weight": round(sum(x["weight"] for x in xs), 3),
            "oldest": xs[0]["days"], "newest": xs[-1]["days"],
            "rows": xs})
    out.sort(key=lambda m: (-m["oldest"], -m["count"], str(m["model"])))
    return out


def _blank():
    return {"count": 0, "weight": 0.0, "idle_wage": 0.0}


def _add(acc, it):
    acc["count"] += 1
    acc["weight"] = round(acc["weight"] + it["weight"], 3)
    acc["idle_wage"] = round(acc["idle_wage"] + it["idle_wage"], 2)


def report(conn, as_of=None, model=None):
    """أعمار الموديلات: القطع الأقدم فالأقدم، ومعها الفئات
    والموديلات لأن اللوحات والخلاصة تُبنى منها."""
    as_of = as_of or _today()
    rows = items(conn, as_of, model)
    aged = [x for x in rows if not x["is_bulk"]]
    # الأرقام التجميعية بترتيبها المعلن (00010 ثم 0010) لا بعمر سجلّها
    bulk = sorted((x for x in rows if x["is_bulk"]),
                  key=lambda x: (not str(x["wo_no"])[:1].isdigit(),
                                 -len(x["wo_no"] or ""), x["wo_no"]))

    buckets = [dict(_blank(), label=BUCKET_LABELS[i], index=i)
               for i in range(len(BUCKETS))]
    total = _blank()
    for it in aged:
        _add(buckets[it["bucket"]], it)
        _add(total, it)
    # صفٌّ لكل موديل — ومعه فئاته لأن الخلاصة تُبنى منها
    groups = group(aged)
    for m in groups:
        m["idle_wage"] = 0.0
        m["buckets"] = [_blank() for _ in BUCKETS]
        for it in m["rows"]:
            m["idle_wage"] = round(m["idle_wage"] + it["idle_wage"], 2)
            _add(m["buckets"][it["bucket"]], it)

    base_w = total["weight"] or 1.0
    for b in buckets:
        b["weight_pct"] = round(b["weight"] * 100.0 / base_w, 1)
    models = sorted(groups, key=lambda m: -m["weight"])
    for m in models:
        # **الترتيب بالوزن والتنبيه بالقِدَم**: أخطر الموديلات ما
        # كَبُر وزنُه وطال مكثه معاً، فتُحسب نسبةُ ما تجاوز التسعين
        # من كل موديل ليُفرز بها.
        m["old_weight"] = m["buckets"][-1]["weight"]
        m["old_pct"] = round(m["old_weight"] * 100.0 / (m["weight"] or 1.0), 1)

    bulk_sum = _blank()
    for it in bulk:
        _add(bulk_sum, it)

    # **ثلاثة مجاميع لا واحد**: `total` مجموع ما له عمر (وهو ما تجمعه
    # الفئات)، و`bulk` ما لا عمر له، و`grand` المخزون كلّه. لو عُرض
    # مجموعٌ واحد تحت سطر التجميعي لبدا أنه يشمله وهو لا يشمله —
    # فيُطرح الفرقُ سؤالاً على كل من قرأ الورقة.
    grand = {
        "count": total["count"] + bulk_sum["count"],
        "weight": round(total["weight"] + bulk_sum["weight"], 3),
        "idle_wage": round(total["idle_wage"] + bulk_sum["idle_wage"], 2),
    }

    out_rows = outside(conn, as_of, model)
    return {
        "outside": out_rows,
        "outside_total": {
            "count": len(out_rows),
            "weight": round(sum(x["weight"] for x in out_rows), 3)},
        # 5.12.88: صفٌّ واحد لكل موديل — في الخزنة وفي الخارج
        "in_models": groups, "out_models": group(out_rows),
        # قطعٌ من سنةٍ سابقة لم يُدخل رصيدها الافتتاحي في هذه السنة
        "pending": sum(1 for x in aged if x.get("year")),
        "as_of": as_of, "model": model, "filter_models": as_list(model),
        "items": aged, "buckets": buckets, "models": models,
        "total": total, "bulk": bulk_sum, "bulk_rows": bulk,
        "grand": grand,
        "oldest": aged[0] if aged else None,
        "old_weight": buckets[-1]["weight"],
        "old_pct": buckets[-1]["weight_pct"],
        "avg_days": (round(sum(x["days"] * x["weight"] for x in aged)
                           / base_w, 1) if aged else 0.0),
    }


def verdict(r, fmt=None, money=None):
    """جملةٌ تُقرأ — والمنسِّق من الواجهة لأن الأوزان مكافئُ عيار 18."""
    fmt = fmt or (lambda v: _nf.f2(v))
    money = money or (lambda v: _nf.f2(v))
    out = []
    if not r["items"] and not r["bulk"]["count"]:
        return ["لا مخزون في هذا التاريخ."]
    if not r["items"]:
        out.append("لا قطعَ مفردةً في المخزن — الرصيد كلّه تجميعي.")
        return out
    out.append(
        f"{r['total']['count']:,} قطعةً وزنها {fmt(r['total']['weight'])} "
        f"— متوسط مكثها {r['avg_days']:,.1f} يوماً.")
    out.append(
        f"فوق التسعين يوماً: {fmt(r['old_weight'])} "
        f"({r['old_pct']:,.1f}% من وزن المخزون).")
    if r["old_pct"] >= 50:
        out.append(
            "أكثر من نصف المخزون راكدٌ فوق التسعين — هذا ذهبٌ لا يدور. "
            "راجع التسعير أو أعد الصهر قبل شراء ذهبٍ جديد.")
    elif r["old_pct"] >= 30:
        out.append("ثلث المخزون تقريباً فوق التسعين — راقب الموديلات "
                   "الراكدة قبل أن تُنتج منها مرة أخرى.")
    o = r["oldest"]
    if o:
        out.append(
            f"أقدم قطعة: {o['wo_no']}"
            + (f" (موديل {o['model']})" if o["model"] != NO_MODEL else "")
            + f" منذ {o['days']:,} يوماً — دخلت في {o['in_date']}.")
    slow = [m for m in r["models"] if m["old_pct"] >= 60
            and m["old_weight"] > 0.0005][:3]
    if slow:
        out.append(
            "موديلات أغلبُها راكد: "
            + "، ".join(f"{m['model']} ({m['old_pct']:,.0f}%)"
                        for m in slow) + ".")
    if r["bulk"]["count"]:
        out.append(
            f"وخارج الفئات رصيدٌ تجميعي وزنه {fmt(r['bulk']['weight'])} "
            "— رصيد وزنٍ لا قطعة، فلا عمر له.")
    return out


def summary_text(r, fmt, money, unit):
    """خلاصة التقرير نصّاً يُلصق في أي رسالة — زرّ «نسخ الخلاصة» في
    البرنامج وفي رابط المدير معاً (5.12.90)."""
    out = [f"أعمار الموديلات — حتى {r['as_of']}"]
    if r.get("filter_models"):
        out.append("الموديلات: " + "، ".join(r["filter_models"]))
    out += ["", *verdict(r, fmt, money), ""]
    for b in r["buckets"]:
        out.append(f"  {b['label']:<14} {b['count']:>6,} قطعة   "
                   f"{fmt(b['weight']):>12} {unit}")
    if r["bulk"]["count"]:
        out.append(f"  {'تجميعي (بلا عمر)':<14} "
                   f"{r['bulk']['count']:>6,} قطعة   "
                   f"{fmt(r['bulk']['weight']):>12} {unit}")
    out += ["", f"  الإجمالي: {r['total']['count']:,} قطعة · "
                f"{fmt(r['total']['weight'])} {unit}"]
    # 5.12.88: صفٌّ لكل موديل كما في الشاشة
    for title, ms in (("في الخزنة", r["in_models"]),
                      ("في الخارج", r["out_models"])):
        if ms:
            out += ["", f"{title}:"]
            out += [f"  {m['model']}: {m['count']:,} طقم · أكثر عمر "
                    f"{m['oldest']:,} يوماً · أقل عمر {m['newest']:,}"
                    for m in ms]
    return "\n".join(out)
