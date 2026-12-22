# -*- coding: utf-8 -*-
"""ربحية الموديل — أيّ موديلٍ يكسب المصنع، وأيّه يشغل مكاناً بلا عائد.

**السؤال الذي تجيبه**: النظام يعرف كم طقماً أُنتج من كل موديل وكم
بِيع، ولم يكن يعرف **كم كسب** منه. فقرار «أيّ موديلٍ نُكثر منه» كان
يُتّخذ بالانطباع: ما يراه صاحب المصنع يخرج كثيراً — وهو قد يكون كثيرَ
الخروج قليلَ الأجرة.

**مصدر الربح في مصنع ذهب هو الأجرة لا الذهب**: الذهب يدخل ويخرج
بوزنه (انتقال أصلٍ لا بيع)، والمكسب أجرةُ التصنيع على كل جرام. فهذه
الشاشة تقرأ من `invoice_items` أجرةَ كل طقمٍ بِيع فعلاً — لا الأجرة
المقدَّرة وقت الإنتاج — وتطرح منها المرتجع، فيظهر صافي ما كسبه كل
موديل في الفترة.

**والحجارة تكلفة**: الفصوص والأحجار تدخل الطقم ولا تعود، فتُعرض
أوزانها المنسوبة لكل موديل بجانب أجرته — فمقارنة الأجرة بالحجر تكشف
موديلاً أجرتُه عالية وتكلفة حجره أعلى.

لا تكتب شيئاً ولا تُنشئ قيداً: قراءةٌ محضة من الفواتير.
"""


def _clause(date_from, date_to, params):
    c = ""
    if date_from:
        c += " AND i.invoice_date >= ?"
        params.append(date_from)
    if date_to:
        c += " AND i.invoice_date <= ?"
        params.append(date_to)
    return c


def _net_rows(conn, date_from, date_to):
    """صافي كل موديل من فواتير قاعدةٍ واحدة — كما كُتب رقمه فيها."""
    from models import reversal as _rv
    p = []
    clause = _clause(date_from, date_to, p)
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        "  SUM(CASE WHEN i.kind='sale' THEN 1 ELSE 0 END) sold_n,"
        "  SUM(CASE WHEN i.kind='sale' THEN 0 ELSE 1 END) ret_n,"
        "  SUM(CASE WHEN i.kind='sale' THEN it.registered_weight"
        "           ELSE -it.registered_weight END) net_w,"
        "  SUM(CASE WHEN i.kind='sale' THEN it.wages"
        "           ELSE -it.wages END) net_wages,"
        "  SUM(CASE WHEN i.kind='sale' THEN COALESCE(w.small_stones,0)"
        "           ELSE -COALESCE(w.small_stones,0) END) small,"
        "  SUM(CASE WHEN i.kind='sale' THEN COALESCE(w.big_stones,0)"
        "           ELSE -COALESCE(w.big_stones,0) END) big"
        " FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.is_deleted=0 AND COALESCE(w.is_service,0)=0"
        # 5.12.51: الفاتورة الملغاة بعكس ومستند عكسها ليسا بيعاً ولا مرتجعاً
        + _rv.live(conn) + clause +
        " GROUP BY mno", p).fetchall()
    return [{"model": r["mno"], "sold_n": int(r["sold_n"] or 0),
             "ret_n": int(r["ret_n"] or 0), "net_w": float(r["net_w"] or 0),
             "net_wages": float(r["net_wages"] or 0),
             "small": float(r["small"] or 0), "big": float(r["big"] or 0)}
            for r in rows]


def by_model(conn, date_from=None, date_to=None):
    """صافي كل موديل في الفترة: العدد والوزن والأجرة، مرتّباً بالأجرة.

    البيع موجب والمرتجع سالب في البنود الثلاثة معاً — فالصافي هو ما
    بقي للمصنع فعلاً، لا ما صدرت به فواتير.
    """
    # 5.12.10: موديلٌ واحد مهما اختلفت كتابة رقمه (A12 · a12 · A١٢)
    # 5.12.88: ومعه ما بِيع منه في السنوات السابقة إن شملتها الفترة
    from models import models_catalog as mc
    from models import model_years as my
    raw = _net_rows(conn, date_from, date_to)
    raw += my.each_earlier(conn, lambda c: _net_rows(c, date_from, date_to))
    raw = mc.merge_models(raw, ("sold_n", "ret_n", "net_w", "net_wages",
                                "small", "big"),
                          rank=lambda r: r["sold_n"])
    named = mc.namer(conn)               # اسمه كما في الدليل وكل الشاشات
    for r in raw:
        r["model"] = named(r["model"])
    stock = _in_stock_now(conn)
    back = _returned_now(conn, date_from, date_to)
    out = []
    for r in raw:
        net_w = r["net_w"]
        net_wages = r["net_wages"]
        k = mc.canon_model(r["model"])
        b = back.get(k, (0, 0))
        out.append({
            "model": r["model"],
            "sold": r["sold_n"],
            "returned": r["ret_n"],
            "net_count": r["sold_n"] - r["ret_n"],
            "net_weight": net_w,
            "wages": net_wages,
            # متوسطٌ محسوبٌ من الصافي لا من أجرة الفاتورة: فاتورةٌ
            # أُعطي فيها الطقم بأجرةٍ خاصّة تظهر هنا كما هي
            "avg_wage": (net_wages / net_w) if net_w else 0.0,
            "small_stones": r["small"],
            "big_stones": r["big"],
            # 5.12.10: «الصافي» ما بقي عند المشترين — لا ما في المخزن.
            # فبجانبه ما في الخزنة فعلاً اليوم، وأين صار مرتجع الفترة
            "in_stock": stock.get(k, 0),
            "ret_in_stock": b[0],
            "ret_resold": b[1],
        })
    total = sum(x["wages"] for x in out) or 0.0
    for x in out:
        x["share"] = (x["wages"] / total * 100.0) if total else 0.0
    out.sort(key=lambda x: -x["wages"])
    return out


def by_stock(conn, date_from=None, date_to=None):
    """جدول الموديلات كما يُقرأ في المصنع (5.12.89 بطلب صاحب النظام):

        العدد = المباع + المخزون

      • `pieces`  العدد: قطع الموديل **بلا تكرار** — ما خرج ورجع قطعةٌ واحدة.
      • `outside` المباع: كم منها في الخارج الآن.
      • `count`   المخزون: كم منها موجودٌ في الخزنة حالياً.

    والثلاثة **حالٌ** في آخر الفترة لا حركةُ الفترة. و`count` محسوبٌ من حركته:
    المخزون = الوارد + المرتجع − المبيعات (5.12.88)، وهي في الصف أيضاً:

      • الوارد    = قطعٌ دخلت الخزنة أول مرة: توريد أو مشتريات أو رصيد افتتاحي.
      • المرتجع   = مرّاتٌ رجعت فيها قطعةٌ من عميل.
      • المبيعات  = مرّاتٌ خرجت فيها قطعةٌ بالبيع.
      • قبل الفترة = ما كان في الخزنة قبل أولها (صفرٌ إن بدأت من أول حركة).

    يُعدّ بالقطعة من حركتها الحقيقية وعبر السنوات (`model_years.counts`):
    فاتورةٌ حُذفت أو أُلغيت لا تُعدّ، وطقمٌ بِيع على جزءين خرج مرةً، وما دخل
    السنة الجديدة برصيدٍ افتتاحي ليس وارداً ثانياً. والرقمان التجميعيان
    (ايطاليات) رصيدٌ بالوزن لا قطع — `by_weight`."""
    from models import models_catalog as mc
    from models import model_years as my
    rows = by_model(conn, date_from, date_to)
    have = {mc.canon_model(r["model"]): r for r in rows}
    cnt = my.counts(conn, date_from, date_to)
    for k, c in cnt.items():
        if k in have:
            continue
        have[k] = {"model": c["name"], "sold": 0, "returned": 0,
                   "net_count": 0, "net_weight": 0.0, "wages": 0.0,
                   "avg_wage": 0.0, "small_stones": 0.0, "big_stones": 0.0,
                   "in_stock": 0, "ret_in_stock": 0, "ret_resold": 0,
                   "share": 0.0}
        rows.append(have[k])
    bulk = {mc.canon_model(p["model"]) for p in my.pieces(conn) if p["bulk"]}
    zero = {"before": 0, "supply": 0, "returned": 0, "sold": 0, "count": 0,
            "pieces": 0}
    for k, r in have.items():
        c = cnt.get(k) or zero
        r["before"], r["supply"] = c["before"], c["supply"]
        r["back"], r["out"], r["count"] = c["returned"], c["sold"], c["count"]
        r["pieces"], r["outside"] = c["pieces"], c["pieces"] - c["count"]
        r["by_weight"] = k in bulk and k not in cnt
        # سطورٌ بالوزن بلا رقم تشغيل ولا موديل: وزنٌ لا قطع
        if not r["by_weight"] and k not in cnt:
            r["by_weight"] = k == "—"
    # الأكثر مبيعاً أولاً (ما رجع ليس مبيعاً)، ثم ما لم يُبَع منه مرتّباً
    # بما في الخزنة
    rows.sort(key=lambda r: (-r["outside"], -float(r["net_weight"]),
                             -r["count"], str(r["model"])))
    return rows


def _stock_rows(conn):
    return conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(model_no),''),'— بلا موديل —') m,"
        " COUNT(*) n FROM work_orders WHERE is_deleted=0"
        " AND status='in_stock' AND COALESCE(is_service,0)=0"
        " AND COALESCE(is_bulk,0)=0 GROUP BY m").fetchall()


def _in_stock_now(conn):
    """{مفتاح الموديل: عدد أطقمه في الخزنة الآن} — كل الأطقم لا الفترة."""
    from models import models_catalog as mc
    out = {}
    for r in _stock_rows(conn):
        k = mc.canon_model(r["m"])
        out[k] = out.get(k, 0) + int(r["n"] or 0)
    return out


def _returned_now(conn, date_from=None, date_to=None):
    """{مفتاح الموديل: (مرتجعاتٌ بقيت قطعتها في الخزنة، مرتجعاتٌ بِيعت
    قطعتها بعدها ثانيةً)} — **لكل عملية مرتجع** في الفترة لا لكل قطعة.

    5.12.11: كانت تُعدّ القطع: فطقمٌ رجع ثم بِيع ثم رجع ثانيةً يُعدّ في
    «مرتجع» مرتين وفي «المرتجع الآن» مرة — فلا يطابق المجموعُ المرتجع.
    الآن يُقرأ تسلسل حركة كل طقم بترتيبه الحقيقي (`wo_moves.order`):
    مرتجعٌ تلته فاتورة بيعٍ للطقم نفسه = «بِيع ثانيةً»، وإلا فالقطعة
    عادت إلى الخزنة وبقيت. فمجموع الاثنين = عدد المرتجع دائماً."""
    from models import models_catalog as mc
    from models import reversal as _rv
    from models import wo_moves as wm
    p = []
    clause = _clause(date_from, date_to, p)
    rets = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') m,"
        " it.work_order_id wid, i.id iid FROM invoice_items it"
        " JOIN invoices i ON i.id=it.invoice_id"
        " JOIN work_orders w ON w.id=it.work_order_id"
        " WHERE i.is_deleted=0 AND i.kind<>'sale'"
        # الرقم التجميعي رصيدٌ وزني لا قطعة — لا «بِيع ثانيةً» له
        " AND COALESCE(w.is_service,0)=0 AND COALESCE(w.is_bulk,0)=0"
        + _rv.live(conn) + clause, p).fetchall()
    if not rets:
        return {}
    wids = sorted({r["wid"] for r in rets})
    later = {}                       # (الطقم، فاتورة المرتجع) ← بِيع بعدها؟
    for k in range(0, len(wids), 400):
        chunk = wids[k:k + 400]
        q = ",".join("?" * len(chunk))
        wos = {r["id"]: r for r in conn.execute(
            f"SELECT * FROM work_orders WHERE is_deleted=0 AND id IN ({q})",
            chunk)}
        mv = {}
        for r in conn.execute(wm._MOVES_SQL + f" AND it.work_order_id IN"
                              f" ({q})" + wm._MOVES_GROUP, chunk):
            mv.setdefault(r["wid"], []).append(dict(r))
        adj = wm.adj_moves(conn, chunk)
        for wid in chunk:
            moves = mv.get(wid, []) + adj.get(wid, [])
            wo = wos.get(wid)
            try:
                seq = wm.order(moves, wm._born(wo, moves), wm._full(wo))
            except Exception:
                seq = sorted(moves, key=lambda m: (m["date"] or "", m["id"]))
            seen_sale_after = False
            for m in reversed(seq):
                if m["kind"] == wm.SALE:
                    seen_sale_after = True
                elif m["kind"] == wm.RETURN:
                    later[(wid, m["id"])] = seen_sale_after
    out = {}
    for r in rets:
        k = mc.canon_model(r["m"])
        a, b = out.get(k, (0, 0))
        out[k] = ((a, b + 1) if later.get((r["wid"], r["iid"]))
                  else (a + 1, b))
    return out


def totals(rows):
    """إجماليات الفترة — تُحسب من الصفوف نفسها فلا تختلف عنها."""
    w = sum(r["net_weight"] for r in rows)
    g = sum(r["wages"] for r in rows)
    return {
        "models": len(rows),
        "net_count": sum(r["net_count"] for r in rows),
        "net_weight": w,
        "wages": g,
        "avg_wage": (g / w) if w else 0.0,
        "small_stones": sum(r["small_stones"] for r in rows),
        "big_stones": sum(r["big_stones"] for r in rows),
        "in_stock": sum(r.get("in_stock", 0) for r in rows),
        # 5.12.88: العدد = قبل الفترة + الوارد + المرتجع − المبيعات
        "sold_models": sum(1 for r in rows
                           if r.get("out") or r.get("by_weight")),
        **{f: sum(r.get(f, 0) for r in rows)
           for f in ("before", "supply", "back", "out", "count", "pieces",
                     "outside")},
    }


def unsold(conn, date_from=None, date_to=None):
    """موديلاتٌ أُنتجت في الفترة ولم يُبَع منها شيء — مالٌ راكد.

    تُقرأ من أوامر التشغيل لا من الفواتير، فهي عمداً خارج `by_model`:
    تلك تقيس ما بِيع، وهذه تقيس ما لم يُبَع. وكلاهما سؤالٌ يُسأل.
    """
    p = []
    c = ""
    # بتاريخ التوريد (قيده) لا بيوم كتابته
    day = "COALESCE(e.entry_date, substr(w.created_at,1,10), '')"
    if date_from:
        c += f" AND {day} >= ?"
        p.append(date_from)
    if date_to:
        c += f" AND {day} <= ?"
        p.append(date_to)
    rows = conn.execute(
        "SELECT COALESCE(NULLIF(TRIM(w.model_no),''),'— بلا موديل —') mno,"
        "  COUNT(*) n, ROUND(SUM(COALESCE(w.remaining_weight, w.registered_weight)),3) wt,"
        "  ROUND(AVG(w.wage_per_gram),2) wpg"
        " FROM work_orders w LEFT JOIN journal_entries e ON e.id=w.entry_id"
        " WHERE w.is_deleted=0 AND w.status='in_stock'"
        " AND COALESCE(w.is_service,0)=0" + c +
        " GROUP BY mno ORDER BY SUM(COALESCE(w.remaining_weight, w.registered_weight)) DESC", p).fetchall()
    out = [{"model": r["mno"], "count": int(r["n"] or 0),
            "weight": float(r["wt"] or 0),
            "wage_per_gram": float(r["wpg"] or 0),
            # أجرةٌ لم تُحصَّل بعد: ما كان المصنع سيكسبه لو بِيع
            "potential": float(r["wt"] or 0) * float(r["wpg"] or 0)}
           for r in rows]
    # 5.12.88: وما بقي في الخزنة من سنةٍ سابقة ولم يُدخل رصيده هنا بعد
    from models import model_years as my
    out += [{"model": x["model"] or "— بلا موديل —", "count": 1,
             "weight": round(x["weight"], 3),
             "wage_per_gram": x["wage_per_gram"],
             "potential": x["weight"] * x["wage_per_gram"]}
            for x in my.extra(conn) if x["status"] == my.IN_STOCK
            and (not date_from or x["sup"] >= date_from)
            and (not date_to or x["sup"] <= date_to)]
    # 5.12.10: موديلٌ واحد مهما اختلفت كتابة رقمه
    from models import models_catalog as mc
    out = mc.merge_models(out, ("count", "weight", "potential"),
                          rank=lambda r: r["count"])
    named = mc.namer(conn)
    for r in out:
        r["model"] = named(r["model"])
        r["wage_per_gram"] = (r["potential"] / r["weight"]
                              if r["weight"] else r["wage_per_gram"])
    out.sort(key=lambda r: -r["weight"])
    return out
