# -*- coding: utf-8 -*-
"""لوحة العملاء — كم باع لكل عميل، وكم رجع، وكم سدّد، وكم بقي.

**السؤال**: كشف الحساب يجيب عن عميلٍ واحد، وأرصدة الجهات تعطي الباقي
وحده. والإدارة تسأل سؤالاً ثالثاً: **من يسدّد ومن يتأخّر؟** والجواب
يحتاج أربعة أرقامٍ متجاورة لكل عميل — المبيعات والمرتجع والسداد
والباقي — ونسبتين تقرأهما العين دون حساب.

**الذهب والنقد منفصلان**: ذهب العميل وزنٌ وأجوره ريال، ولا يُجمع
أحدهما إلى الآخر. فكل رقمٍ هنا زوجان.

**التصنيف من مصدر القيد لا من وصفه**:
    فاتورة بيع         → المبيعات
    فاتورة مرتجع       → المرتجع
    سند قبض            → السداد (صافي ما قيّده السند على الحساب،
                          ومعه ما منحه من خصم — فكلاهما يُطفئ الدين)
    تسكير              → السداد بذهبه، وقيمته النقدية مبيعاتٌ بالنقد
    رصيد افتتاحي       → رصيدٌ سابق (بطاقة الجهة، أرصدة أول المدة…)
    قيد يومي           → **يُقرأ بحسابه المقابل** (models.entry_kind):
                          مدينٌ مقابل جهةٍ أو بضاعة = مبيعات، دائنٌ
                          مقابلها = مرتجع، دائنٌ مقابل صندوقٍ أو خزينة
                          أو خصم = سداد، مقابل «الأرصدة الافتتاحية» =
                          رصيدٌ سابق — والمقسوم يُقسم بحصصه
    كل ما عدا ذلك      → حركات أخرى (سند صرف، تسوية…) — مسمّاةً
فالمعادلة تُغلق دائماً:
    صافي المبيعات = مبيعات − مرتجع
    سابق + صافي المبيعات − سداد + أخرى = الباقي
والباقي هو رصيد الحساب في دفتر الأستاذ بعينه — لا رقمٌ موازٍ له.

**أي حسابٍ من الشجرة**: العملاء المسجّلون يظهرون وحدهم، ويُضاف إليهم
ما يختاره المستخدم من دليل الحسابات (عميلٌ قديمٌ بلا بطاقة، أو حساب
وسيط…). والقائمة محفوظةٌ في القاعدة فتبقى بين الجلسات والأجهزة.

قراءةٌ محضة: لا تكتب قيداً ولا تغيّر رصيداً.
"""
import json
from datetime import date

from models import fiscal
from models import entry_kind as _ek
from models import opening as _opening

EXTRA_KEY = "customer_board.accounts"

# مصادر الرصيد الافتتاحي وحسابه المقابل — القاعدة في `models.opening`
OPENING_SOURCES = _opening.OPENING_SOURCES

KINDS = ("open", "sales", "returns", "paid", "other")


# ══════════════════════════════════════════════════════════════════
#  الجهة ونشاطها (5.12.102)
# ------------------------------------------------------------------
#  «اختار الجهة سواء عملاء أو موردين أو جهات جديدة سويتها … بدل ما يظهر
#  مبيعات يظهر مشتريات والمرتجعات والسداد اللي سددناهم — عملية عكسية حسب
#  نشاطهم». فاللوحة نفسها لكل نوعٍ من الجهات، ونشاطه يقول اتجاهها:
#    بيع   — مبيعاتنا لهم ومرتجعهم وما سدّدوه لنا، والباقي **عليهم**
#    شراء  — مشترياتنا منهم ومرتجعنا وما سدّدناه لهم، والباقي **لهم**
#  والعميل بيعٌ والمورد شراءٌ دائماً؛ والنوع الذي أنشأه المستخدم يتبع
#  طبيعته (مدينون كالعملاء · دائنون كالموردين) ما لم يُغيَّر من الشاشة.
# ══════════════════════════════════════════════════════════════════

SALE, BUY = "sale", "buy"
MODE_KEY = "customer_board.mode."
FIXED_MODE = {"customer": SALE, "supplier": BUY}


def party_types(conn=None):
    """[(المفتاح، الجمع)] لما تعرضه اللوحة: العملاء · الموردون · الجهات
    الأخرى · وكل نوعٍ أنشأه المستخدم."""
    from models import entities
    return [(t, "الموردين" if t == "supplier" else entities.PLURALS[t])
            for t in entities.trade_types()]


def mode_of(conn, etype):
    """نشاط النوع: `sale` نبيع لهم · `buy` نشتري منهم."""
    if etype in FIXED_MODE:
        return FIXED_MODE[etype]
    try:
        m = fiscal.get_setting(conn, MODE_KEY + str(etype), "") or ""
    except Exception:                                # noqa: BLE001
        m = ""
    if m in (SALE, BUY):
        return m
    from models import entity_types
    row = entity_types.get(etype) or {}
    return BUY if row.get("side") == "liability" else SALE


def set_mode(conn, etype, mode, username=None):
    if etype in FIXED_MODE or mode not in (SALE, BUY):
        return
    fiscal.set_setting(conn, MODE_KEY + str(etype), mode, username)


def terms(etype="customer", mode=SALE):
    """أسماء الأعمدة واللوحات بحسب الجهة ونشاطها — واحدةٌ في الشاشة والقالب
    ورابط المدير."""
    plural = dict(party_types()).get(etype, "الجهات")
    one = {"customer": "العميل", "supplier": "المورد"}.get(etype, "الجهة")
    buy = mode == BUY
    return {
        "one": one, "plural": plural, "buy": buy,
        "open": "رصيد سابق",
        "sales": "المشتريات" if buy else "المبيعات",
        "returns": "المرتجع",
        "net": "صافي المشتريات" if buy else "صافي المبيعات",
        "paid": "السداد", "other": "حركات أخرى", "remaining": "الباقي",
        "last_sale": "آخر شراء" if buy else "آخر بيع",
        "title": f"{plural} — {'المشتريات' if buy else 'المبيعات'} والسداد",
        "rem_card": (f"الباقي ل{plural[1:]}" if buy and plural.startswith("ال")
                     else f"الباقي لـ {plural}" if buy
                     else f"الباقي على {plural}")}


# ══════════════════════════════════════════════════════════════════
#  الحسابات المضافة من الشجرة
# ══════════════════════════════════════════════════════════════════

def _today():
    """«اليوم» داخل السنة التي تُقرأ — لا يوم التقويم في سنةٍ لم يأتِ يومها
    بعد: أرصدتها الافتتاحية بتاريخ أولها فكان التقرير يخرج صفراً (5.12.95)."""
    from services import year_db
    return year_db.ref_today()


def _extra_key(etype):
    return EXTRA_KEY if etype == "customer" else f"{EXTRA_KEY}.{etype}"


def extra_accounts(conn, etype="customer"):
    """معرّفات الحسابات التي أضافها المستخدم — مرتّبةً كما أُضيفت."""
    try:
        raw = json.loads(fiscal.get_setting(conn, _extra_key(etype), "[]")
                         or "[]")
    except Exception:
        return []
    out = []
    for x in raw if isinstance(raw, list) else []:
        try:
            x = int(x)
        except Exception:
            continue
        if x not in out:
            out.append(x)
    return out


def _save_extra(conn, ids, username, etype="customer"):
    fiscal.set_setting(conn, _extra_key(etype), json.dumps(ids), username)


def add_account(conn, account_id, username=None, etype="customer"):
    """يضيف حساباً من الشجرة إلى اللوحة. يُرجع اسمه."""
    a = conn.execute(
        "SELECT id, code, name, is_postable FROM accounts WHERE id=?",
        (account_id,)).fetchone()
    if not a:
        raise ValueError("الحساب غير موجود في الدليل")
    if not a["is_postable"]:
        raise ValueError(
            f"«{a['name']}» حسابٌ تجميعي لا تُقيَّد عليه حركة —\n"
            "اختر أحد الحسابات الفرعية تحته.")
    if account_id in _type_accounts(conn, etype):
        raise ValueError(f"«{a['name']}» " + (
            "عميلٌ مسجّل" if etype == "customer" else "مسجّلٌ في هذا النوع")
            + " — ظاهرٌ في اللوحة أصلاً")
    ids = extra_accounts(conn, etype)
    if account_id in ids:
        raise ValueError(f"«{a['name']}» مضافٌ مسبقاً")
    ids.append(int(account_id))
    _save_extra(conn, ids, username, etype)
    return display_name(a["name"])


def remove_account(conn, account_id, username=None, etype="customer"):
    """يُخرج حساباً مضافاً من اللوحة — لا يمسّ الحساب نفسه."""
    ids = [x for x in extra_accounts(conn, etype) if x != int(account_id)]
    _save_extra(conn, ids, username, etype)


PREFIXES = ("عميل:", "مورد:", "موظف:", "عامل:", "أخرى:", "شريك:")


def display_name(name):
    """اسم الحساب بلا بادئته الوصفية («أخرى: »، «مورد: »…) كما في الكشوف."""
    n = (name or "").strip()
    for p in PREFIXES:
        if n.startswith(p):
            return n[len(p):].strip() or n
    return n


def _type_accounts(conn, etype="customer"):
    return {r["account_id"] for r in conn.execute(
        "SELECT account_id FROM entities WHERE entity_type=?"
        " AND is_deleted=0 AND COALESCE(is_internal,0)=0",
        (etype,)).fetchall()}


# ══════════════════════════════════════════════════════════════════
#  اللوحة
# ══════════════════════════════════════════════════════════════════

def _members(conn, etype="customer"):
    """جهات النوع المسجّلة ثم الحسابات المضافة إليه — بلا تكرار."""
    out, seen = [], set()
    for r in conn.execute(
            "SELECT e.id eid, e.name, e.phone, e.account_id,"
            " COALESCE(e.credit_limit,0) lim_c,"
            " COALESCE(e.credit_limit_gold,0) lim_g, a.code"
            " FROM entities e JOIN accounts a ON a.id=e.account_id"
            " WHERE e.entity_type=? AND e.is_deleted=0"
            " AND COALESCE(e.is_internal,0)=0"
            " ORDER BY e.name", (etype,)).fetchall():
        if r["account_id"] in seen:
            continue
        seen.add(r["account_id"])
        out.append({"account_id": r["account_id"], "code": r["code"],
                    "name": r["name"], "phone": r["phone"] or "",
                    "entity_id": r["eid"], "added": False,
                    "limit_cash": float(r["lim_c"] or 0),
                    "limit_gold": float(r["lim_g"] or 0)})
    for aid in extra_accounts(conn, etype):
        if aid in seen:
            continue
        a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                         (aid,)).fetchone()
        if not a:
            continue
        seen.add(aid)
        out.append({"account_id": aid, "code": a["code"],
                    "name": display_name(a["name"]),
                    "phone": "", "entity_id": None, "added": True,
                    "limit_cash": 0.0, "limit_gold": 0.0})
    return out


def _pct(part, whole):
    return round(part / whole * 100.0, 1) if whole > 1e-9 else None


def _side(d, kind):
    """أرقام جانبٍ واحد (ذهب أو نقد) ونسبتاه."""
    x = {k: round(d.get(k, 0.0), 3 if kind == "gold" else 2) for k in KINDS}
    # **صافي المبيعات = المبيعات − المرتجع** (5.9): ما باعه في الفترة بعد ما
    # رجع منه — فيُعرف كم بيع وكم رجع وكم صافيه. والرصيد السابق يُضاف إلى
    # الباقي لا إلى الصافي: **المستحق = رصيدٌ سابق + صافي المبيعات**، وهو
    # ما يُطالَب به ويُقاس عليه السداد (فمن سدّد رصيده القديم كاملاً لا
    # تظهر نسبته فوق المئة، ومن لم يسدّد منه شيئاً تُنذر نسبته).
    x["net"] = round(x["sales"] - x["returns"], 3)
    x["due"] = round(x["open"] + x["net"], 3)
    x["remaining"] = round(x["due"] - x["paid"] + x["other"], 3)
    # نسبة المرتجع من **كل ما خرج إليه**: رصيدٌ سابق + مبيعات. فالرصيد
    # السابق بضاعةٌ عنده كالمبيعات، ويُرجَع منها كما يُرجَع من المبيعات
    x["ret_pct"] = _pct(x["returns"], x["open"] + x["sales"])
    # والسداد من المستحق (سابق + صافي): عميلٌ باع مئةً ورجع أربعين وسدّد
    # ستين قد سدّد كل ما عليه — ونسبته من الإجمالي (٦٠٪) تظلمه.
    x["paid_pct"] = _pct(x["paid"], x["due"])
    return x


def by_paid(rows, side="gold"):
    """الأعلى سداداً أولاً — بمبلغ السداد نفسه لا بنسبته.

    النسبة تُنصف الصغير: عميلٌ سدّد عشرة جرامات من عشرة نسبته ١٠٠٪،
    ومن سدّد خمسمئةٍ من ستمئة نسبته ٨٣٪ — والإدارة تريد الثاني أولاً،
    فهو من يُدخل الذهب والمال. والتعادل يُحسم بالجانب الآخر ثم بالاسم.
    """
    other = "cash" if side == "gold" else "gold"
    return sorted(rows, key=lambda r: (-r[side]["paid"], -r[other]["paid"],
                                       r["name"]))


GRADES = ("مسدَّد", "ممتاز", "جيد", "مقبول", "سيء")


def grade(paid_pct, remaining, has_sales, paid=0.0):
    """تقديرٌ بكلمةٍ واحدة: مسدَّد · ممتاز · جيد · مقبول · سيء.

    بنسبة السداد من صافي المبيعات:
        مسدَّد  لا شيء عليه
        ممتاز   ٨٠٪ – ١٠٠٪
        جيد     ٦٠٪ – أقل من ٨٠٪
        مقبول   ٤٠٪ – أقل من ٦٠٪
        سيء     أقل من ٤٠٪ (أو عليه رصيدٌ ولم يسدّد منه شيئاً)
    ومن لا حركة له ولا رصيد لا يُقدَّر («—»).
    """
    if remaining <= 0.005:
        return "مسدَّد" if has_sales or paid > 0.005 else "—"
    p = paid_pct if paid_pct is not None else 0.0
    if p >= 80:
        return "ممتاز"
    if p >= 60:
        return "جيد"
    if p >= 40:
        return "مقبول"
    return "سيء"


def _other_label(sub):
    """اسم ما وقع في «حركات أخرى» — ليُفصَّل ولا يبقى مجهولاً."""
    src, _, kind = (sub or ":").partition(":")
    if src == "cancelled":
        return "فواتير ملغاة بعكس"
    if src == "purchase":
        return "مرتجع مشتريات" if kind == "sale" else "فواتير مشتريات"
    if src == "sold":
        return "مرتجع مبيعات" if kind == "sale_return" else "فواتير مبيعات"
    if src == "vouchers":
        return "صرف" if kind == "payment" else "سند"
    if src in ("", "manual"):
        return "قيد يومي"
    from models.journal import OP_LABELS
    return OP_LABELS.get(src, src)


def _cols_of(conn, table):
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    except Exception:                                # noqa: BLE001
        return set()


def _buy_sql(conn, buy):
    """(وصلات، شروط الفئة، شرط «فاتورة شراء»، شرط «سدادٌ لهم») لنشاط الشراء.

    فاتورة المشتريات: من شاشة «المشتريات/مرتجع المشتريات» (`invoices` بنوع
    `trade`)، ومن «المشتريات الضريبية» (`set_purchases`)، ومن المشتريات
    العامة (`purchases`)، وطقمٌ ورد من حسابهم (`work_orders`)."""
    joins, whens = "", []
    bought = [f"(e.source_table='invoices' AND {buy}"
              " AND i.kind='sale_return')"]
    if "kind" in _cols_of(conn, "set_purchases"):
        joins += (" LEFT JOIN set_purchases sp ON"
                  " e.source_table='set_purchases' AND sp.id=e.source_id")
        whens.append("WHEN e.source_table='set_purchases' THEN CASE WHEN"
                     " sp.kind='purchase_return' THEN 'returns'"
                     " ELSE 'sales' END")
        bought.append("(e.source_table='set_purchases' AND"
                      " COALESCE(sp.kind,'')<>'purchase_return')")
    ret = ("COALESCE(pu.is_return,0)"
           if "is_return" in _cols_of(conn, "purchases") else "0")
    joins += (" LEFT JOIN purchases pu ON e.source_table='purchases'"
              " AND pu.id=e.source_id")
    whens.append(f"WHEN e.source_table='purchases' THEN CASE WHEN {ret}=1"
                 " THEN 'returns' ELSE 'sales' END")
    bought.append(f"(e.source_table='purchases' AND {ret}=0)")
    whens.append("WHEN e.source_table='work_orders' THEN CASE WHEN"
                 " l.gold_debit>l.gold_credit OR l.cash_debit>l.cash_credit"
                 " THEN 'returns' ELSE 'sales' END")
    return joins, " ".join(whens), "(" + " OR ".join(bought) + ")"


def board(conn, date_from=None, date_to=None, etype="customer", mode=None):
    """لوحة العملاء خلال الفترة. `date_from` فارغاً = منذ البداية.

    `etype` نوع الجهات (عملاء · موردون · نوعٌ أنشأه المستخدم)، و`mode`
    نشاطه — وفارغاً: `mode_of`. وفي «الشراء» كل رقمٍ معكوس الاتجاه: الدائن
    لهم موجب، و«sales» مشترياتنا منهم و«paid» ما سدّدناه لهم (5.12.102).

    يُرجع {"rows": [...], "totals": {"gold": …, "cash": …},
    "date_from", "date_to"}. كل صف فيه جانبا "gold" و"cash" بالأرقام
    الخمسة والباقي والنسبتين، ومعها آخر بيعٍ وآخر سدادٍ وعدد الفواتير.
    """
    date_to = date_to or _today().isoformat()
    date_from = date_from or ""
    mode = mode or mode_of(conn, etype)
    buying = mode == BUY
    members = _members(conn, etype)
    if not members:
        return {"rows": [], "totals": {"gold": _side({}, "gold"),
                                       "cash": _side({}, "cash")},
                "date_from": date_from, "date_to": date_to,
                "etype": etype, "mode": mode}
    ids = [m["account_id"] for m in members]
    marks = ",".join("?" * len(ids))

    # **القيد الافتتاحي** بمصدره (بطاقة الجهة، أرصدة أول المدة، فتح
    # السنة…). والقيد اليومي لا يُحكم عليه جملةً: يُقرأ بحساباته
    # المقابلة (`models.entry_kind`) — فما قابل «الأرصدة الافتتاحية»
    # رصيدٌ سابق، وما قابل جهةً أخرى مبيعاتٌ أو مرتجع، وما قابل
    # الصندوق سداد.
    open_cond, open_params = _opening.sql(conn, "e", by_counter=False)
    read_src = ",".join("?" * 2)
    # 5.12.51: الفاتورة الملغاة بعكس (نقلٌ · تعديلُ بنود · عكسُ نوع · إلغاء)
    # ومستندُ عكسها ليسا بيعاً ولا مرتجعاً: يُحسبان في «حركات أخرى» باسم
    # «فواتير ملغاة» — فلا يتضخّم العمودان، والرصيد والباقي كما هما
    from models import reversal as _rv
    cancelled = _rv.cancelled_sql(conn, "i")
    # 5.12.74: فاتورة المشتريات ومرتجعها ليسا بيعاً ولا مرتجع بيع
    buy = ("COALESCE(i.trade,'sale')='purchase'" if _rv._has_trade(conn)
           else "0")
    if buying:
        joins, whens, bought = _buy_sql(conn, buy)
        cats = f"""WHEN e.source_table='invoices' AND NOT {buy}
                        THEN 'other'
                   WHEN e.source_table='invoices' AND i.kind='sale_return'
                        THEN 'sales'
                   WHEN e.source_table='invoices' THEN 'returns'
                   WHEN e.source_table='vouchers' AND v.kind='payment'
                        THEN 'paid'
                   WHEN e.source_table='vouchers' AND v.kind='receipt'
                        THEN 'paysale'
                   {whens}"""
        subs = (f"WHEN e.source_table='invoices' AND NOT {buy}"
                " THEN 'sold:' || i.kind"
                # التسكير بأثره: ما صار لهم مشتريات، وما سقط عنّا سداد
                " WHEN e.source_table='fixing_ops' THEN CASE WHEN"
                " l.gold_credit>l.gold_debit OR l.cash_credit>l.cash_debit"
                " THEN 'fix:+' ELSE 'fix:-' END")
        doc = bought
    else:
        joins = ""
        cats = f"""WHEN e.source_table='invoices' AND {buy}
                        THEN 'other'
                   WHEN e.source_table='invoices' AND i.kind='sale'
                        THEN 'sales'
                   WHEN e.source_table='invoices' AND i.kind='sale_return'
                        THEN 'returns'
                   WHEN e.source_table='vouchers' AND v.kind='receipt'
                        THEN 'paid'
                   WHEN e.source_table='vouchers' AND v.kind='payment'
                        THEN 'paysale'"""
        subs = (f"WHEN e.source_table='invoices' AND {buy}"
                " THEN 'purchase:' || i.kind")
        doc = f"(e.source_table='invoices' AND i.kind='sale' AND NOT {buy})"
    # تجميعٌ واحد: الحساب × الفئة × (قبل الفترة؟) × المصدر. والقيد
    # المقروء بحساباته يبقى قيداً قيداً (`reid`) ليُقسَّم بحصصه.
    q = f"""
        SELECT aid, cat, before, sub,
               CASE WHEN cat='read' AND before=0 THEN eid ELSE 0 END reid,
               SUM(g) g, SUM(c) c, COUNT(DISTINCT eid) n, MAX(d) d
        FROM (
          SELECT l.account_id aid, e.id eid, e.entry_date d,
                 CASE
                   WHEN {open_cond} THEN 'open'
                   WHEN e.source_table='invoices' AND {cancelled}
                        THEN 'other'
                   {cats}
                   WHEN e.source_table='fixing_ops' THEN 'fixing'
                   WHEN COALESCE(e.source_table,'') IN ('', {read_src})
                        THEN 'read'
                   ELSE 'other'
                 END cat,
                 CASE WHEN e.source_table='invoices' AND {cancelled}
                      THEN 'cancelled:'
                      {subs}
                      ELSE COALESCE(e.source_table,'') || ':'
                           || COALESCE(v.kind,'') END sub,
                 CASE WHEN e.entry_date < ? THEN 1 ELSE 0 END before,
                 l.gold_debit - l.gold_credit g,
                 l.cash_debit - l.cash_credit c
          FROM journal_lines l
          JOIN journal_entries e ON e.id = l.entry_id
          LEFT JOIN invoices i ON e.source_table='invoices'
                              AND i.id=e.source_id
          LEFT JOIN vouchers v ON e.source_table='vouchers'
                              AND v.id=e.source_id
          {joins}
          WHERE e.is_deleted=0 AND l.account_id IN ({marks})
            AND e.entry_date <= ?)
        GROUP BY aid, cat, before, sub, reid"""
    agg = {aid: {"gold": {}, "cash": {}, "n_sales": 0, "fix_cash": 0.0,
                 "other_parts": {"gold": {}, "cash": {}},
                 "ls": "", "lp": ""} for aid in ids}
    kinds = _ek.Kinds(conn)

    def _add(a, cat, g, c, sub=""):
        # المبيعات والرصيد مدينان بطبعهما، والمرتجع والسداد دائنان:
        # يُقلب الإشارة للدائنَين فيُعرض كلُّ رقمٍ موجباً كما يُقرأ.
        sign = -1.0 if cat in ("returns", "paid") else 1.0
        for side, v in (("gold", g), ("cash", c)):
            if not v:
                continue
            a[side][cat] = a[side].get(cat, 0.0) + sign * v
            if cat == "other":
                lbl = _other_label(sub)
                parts = a["other_parts"][side]
                parts[lbl] = parts.get(lbl, 0.0) + v

    for r in conn.execute(q, (*open_params, *_ek.READ_SOURCES[2:],
                              date_from, *ids, date_to)).fetchall():
        a = agg[r["aid"]]
        g, c = float(r["g"] or 0), float(r["c"] or 0)
        if buying:                      # من جهتهم: الدائن لهم هو الموجب
            g, c = -g, -c
        if r["before"]:
            _add(a, "open", g, c)
            continue
        cat = r["cat"]
        if cat == "read":
            # القيد يُقسَّم بحساباته المقابلة — والمجموع كما هو
            sp = kinds.split(r["reid"], [r["aid"]], buying)
            m = -1.0 if buying else 1.0
            cats = set(sp["gold"]) | set(sp["cash"])
            for k in cats:
                _add(a, k, m * sp["gold"].get(k, 0.0),
                     m * sp["cash"].get(k, 0.0), "manual:")
            if "sales" in cats:
                a["n_sales"] += 1
                a["ls"] = max(a["ls"], r["d"] or "")
            if "paid" in cats:
                a["lp"] = max(a["lp"], r["d"] or "")
            continue
        if cat == "paysale":
            # **سند الصرف مبيعات** (4.77): ما صُرف للعميل صار عليه كما
            # تصير عليه الفاتورة — فيُحسب في «المبيعات» لا في «حركات
            # أخرى». وليس فاتورةً فلا يُعدّ في عدد الفواتير ولا آخر بيع.
            _add(a, "sales", g, c)
            continue
        if cat == "fixing" and buying:
            plus = (r["sub"] or "").endswith("+")
            _add(a, "sales" if plus else "paid", g, c)
            if plus:
                a["fix_cash"] += c
            else:
                a["lp"] = max(a["lp"], r["d"] or "")
            continue
        if cat == "fixing":
            # **التسكير سداد**: ذهبُ العميل سُوّي بسعره فانطفأ دينُه
            # الذهبي — فشقُّه الذهبي في «السداد». وشقُّه النقدي قيمةُ
            # ذلك الذهب صارت عليه نقداً: مبيعاتٌ بالنقد، فيُقاس عليها
            # سدادُه النقدي حين يدفعها (ولولا ذلك لظهرت نسبة سداد
            # النقد فوق المئة لمن دفع قيمة تسكيره).
            _add(a, "paid", g, 0.0)
            _add(a, "sales", 0.0, c)
            a["fix_cash"] += c
            a["lp"] = max(a["lp"], r["d"] or "")
            continue
        _add(a, cat, g, c, r["sub"] or "")
        if cat == "sales":
            a["n_sales"] += int(r["n"] or 0)
            a["ls"] = max(a["ls"], r["d"] or "")
        elif cat == "paid":
            a["lp"] = max(a["lp"], r["d"] or "")

    paid_kind = "payment" if buying else "receipt"
    # آخر بيعٍ وآخر سدادٍ حتى نهاية الفترة — من أي تاريخ (وما قبل
    # الفترة يُحمل رصيداً، فتاريخه يُقرأ هنا من المستندات)
    for r in conn.execute(
            f"""SELECT l.account_id aid,
                   MAX(CASE WHEN {doc} AND NOT (e.source_table='invoices'
                                                AND {cancelled})
                            THEN e.entry_date END) ls,
                   MAX(CASE WHEN (e.source_table='vouchers'
                                  AND v.kind='{paid_kind}')
                              OR e.source_table='fixing_ops'
                            THEN e.entry_date END) lp
            FROM journal_lines l
            JOIN journal_entries e ON e.id = l.entry_id
            LEFT JOIN invoices i ON e.source_table='invoices'
                                AND i.id=e.source_id
            LEFT JOIN vouchers v ON e.source_table='vouchers'
                                AND v.id=e.source_id
            {joins}
            WHERE e.is_deleted=0 AND l.account_id IN ({marks})
              AND e.entry_date <= ?
            GROUP BY aid""", (*ids, date_to)).fetchall():
        a = agg[r["aid"]]
        a["ls"] = max(a["ls"], r["ls"] or "")
        a["lp"] = max(a["lp"], r["lp"] or "")
    last = {aid: (a["ls"], a["lp"]) for aid, a in agg.items()}

    try:
        end = date.fromisoformat(date_to)
    except Exception:
        end = _today()

    rows = []
    tot = {"gold": {k: 0.0 for k in KINDS}, "cash": {k: 0.0 for k in KINDS}}
    for m in members:
        a = agg[m["account_id"]]
        gold, cash = _side(a["gold"], "gold"), _side(a["cash"], "cash")
        ls, lp = last.get(m["account_id"], ("", ""))
        try:
            days = (end - date.fromisoformat(lp)).days if lp else None
        except Exception:
            days = None
        for side, x in (("gold", gold), ("cash", cash)):
            x["grade"] = grade(x["paid_pct"], x["remaining"],
                               x["due"] > 0.005, x["paid"])
            for k in KINDS:
                tot[side][k] += x[k]
        active = any(abs(x[k]) > 0.0005 for x in (gold, cash) for k in KINDS)
        for side, x in (("gold", gold), ("cash", cash)):
            x["other_parts"] = {
                k: round(v, 3 if side == "gold" else 2)
                for k, v in a["other_parts"][side].items()
                if abs(v) > 0.0005}
        rows.append(dict(m, gold=gold, cash=cash, n_sales=a["n_sales"],
                         last_sale=ls, last_paid=lp, days_since_paid=days,
                         active=active,
                         avg_sale_gold=(round(gold["sales"] / a["n_sales"], 3)
                                        if a["n_sales"] else 0.0),
                         # متوسط الفاتورة من الفواتير: قيمة التسكير
                         # ليست فاتورة فلا تُضخّم متوسطها
                         avg_sale_cash=(round((cash["sales"] - a["fix_cash"])
                                              / a["n_sales"], 2)
                                        if a["n_sales"] else 0.0)))
    return {"rows": by_paid(rows, "gold"),
            "totals": {"gold": _side(tot["gold"], "gold"),
                       "cash": _side(tot["cash"], "cash")},
            "date_from": date_from, "date_to": date_to,
            "etype": etype, "mode": mode}


# ══════════════════════════════════════════════════════════════════
#  تفصيل الحركة — لماذا وقع كل قيدٍ في عموده؟
# ══════════════════════════════════════════════════════════════════

def detail(conn, account_id, date_from=None, date_to=None, mode=SALE):
    """حركة الحساب قيداً قيداً، ومع كل قيدٍ العمودُ الذي حُسب فيه.

    **لماذا**: اللوحة أرقامٌ مجمّعة، ومن رأى «مرتجع ٥ جم» لعميلٍ لم
    يُرجع فاتورةً يحتاج أن يرى القيد الذي صُنّف كذلك — وبأي حسابٍ قابله.
    فتُعرض كل حركة بعمودها، والقيد اليومي المقسوم بين عمودين سطرين،
    والمجاميع تساوي أرقام اللوحة بالضبط (مفحوصٌ في smoke_flow).

    يُرجع {"rows": [...], "totals": {cat: {"gold", "cash"}}}.
    """
    from models import journal
    date_to = date_to or _today().isoformat()
    rows = journal.statement(conn, [int(account_id)], date_from or None,
                             date_to)
    buying = mode == BUY
    m = -1.0 if buying else 1.0
    labels = _ek.BUY_LABELS if buying else _ek.LABELS
    kinds = _ek.Kinds(conn)
    open_ids = _opening.entry_ids(conn, [r["eid"] for r in rows
                                         if r["op"] != "رصيد سابق"],
                                  by_counter=False)
    # 5.12.51: القاعدة نفسها التي تصنّف بها اللوحة — الفاتورة الملغاة
    # بعكس ومستند عكسها في «حركات أخرى» لا في البيع والمرتجع
    from models import reversal as _rv
    dead = _rv.cancelled_invoice_ids(conn)
    inv_of = {}
    if dead:
        eids = [r["eid"] for r in rows if (r.get("src") or "") == "invoices"]
        for k in range(0, len(eids), 400):
            chunk = eids[k:k + 400]
            q = ",".join("?" * len(chunk))
            for e in conn.execute(
                    f"SELECT id, source_id FROM journal_entries WHERE"
                    f" is_deleted=0 AND id IN ({q})", chunk):
                inv_of[e["id"]] = e["source_id"]
    out = []
    totals = {k: {"gold": 0.0, "cash": 0.0} for k in KINDS}

    def _put(r, cat, g, c, why):
        if abs(g) < 0.0005 and abs(c) < 0.005:
            return
        totals[cat]["gold"] += g
        totals[cat]["cash"] += c
        out.append({"date": str(r["date"])[:10], "op": r["op"],
                    "doc_no": r.get("doc_no") or "",
                    "name": r.get("name") or "—",
                    "desc": r.get("desc") or "", "eid": r["eid"],
                    "cat": cat, "cat_label": labels[cat],
                    "gold": round(g, 3), "cash": round(c, 2), "why": why})

    for r in rows:
        g = m * (float(r["gd"] or 0) - float(r["gc"] or 0))
        c = m * (float(r["cd"] or 0) - float(r["cc"] or 0))
        if r["op"] == "رصيد سابق":
            _put(r, "open", m * float(r["gbal"] or 0),
                 m * float(r["cbal"] or 0), "رصيد الحساب قبل بداية الفترة")
            continue
        src = r.get("src") or ""
        if r["eid"] in open_ids:
            _put(r, "open", g, c, "قيدٌ افتتاحي بمصدره")
            continue
        if _ek.is_read_source(src):
            sp = kinds.split(r["eid"], [int(account_id)], buying)
            for cat in KINDS:
                pg = pc = 0.0
                for dim, v in (("gold", g), ("cash", c)):
                    tot = sum(sp[dim].values())
                    if abs(tot) > 1e-12 and v:
                        amt = sp[dim].get(cat, 0.0) * v / tot
                        if dim == "gold":
                            pg = amt
                        else:
                            pc = amt
                _put(r, cat, pg, pc, (_why_buy if buying else _why)(
                    cat, pg or pc))
            continue
        if src == "invoices" and inv_of.get(r["eid"]) in dead:
            cat = "other"
            why = ("فاتورة ملغاة بعكس (نقلٌ أو تعديلٌ أو إلغاء) — لا بيعٌ"
                   " ولا مرتجع")
        elif src == "invoices" and buying != ("مشتريات" in (r["op"] or "")):
            # فاتورةٌ في غير نشاط الجهة — كما تضعها اللوحة نفسها
            cat = "other"
            why = f"فاتورة {r['op'] or 'مبيعات'} — في «حركات أخرى»"
        elif src == "invoices" or (buying and src in (
                "set_purchases", "purchases", "work_orders")):
            if src == "purchases":
                cat = ("returns" if _is_return(conn, r["eid"]) else "sales")
            elif src == "work_orders":
                cat = "sales" if (g or c) > 0 else "returns"
            else:
                cat = "returns" if "مرتجع" in (r["op"] or "") else "sales"
            why = "فاتورة " + ("مرتجع" if cat == "returns" else
                               "شراء" if buying else "بيع")
        elif buying and src == "vouchers":
            cat, why = (("paid", "سند صرف — سدادٌ له") if r["op"] == "صرف"
                        else ("sales", "سند قبض — استلمنا منه فصار له:"
                                       " مشتريات"))
        elif src == "vouchers" and r["op"] == "قبض":
            cat, why = "paid", "سند قبض"
        elif src == "vouchers" and r["op"] == "صرف":
            cat, why = "sales", "سند صرف — صُرف له فصار عليه: مبيعات"
        elif src == "fixing_ops" and buying:
            for pg, pc in ((g, 0.0), (0.0, c)):
                plus = pg + pc > 0
                _put(r, "sales" if plus else "paid", pg, pc,
                     "تسكير: صار له — مشتريات" if plus
                     else "تسكير: سقط عنّا — سدادٌ له")
            continue
        elif src == "fixing_ops":
            _put(r, "paid", g, 0.0, "تسكير: ذهبٌ سُوّي بسعره — سداد")
            _put(r, "sales", 0.0, c, "تسكير: قيمة الذهب المسكَّر نقداً")
            continue
        else:
            cat = "other"
            why = r["op"] or "حركة"
        _put(r, cat, g, c, why)

    # المرتجع والسداد يُعرضان موجبَين في اللوحة — وكذا مجموعهما هنا
    for k in ("returns", "paid"):
        totals[k] = {d: -v for d, v in totals[k].items()}
    for k in totals:
        totals[k] = {"gold": round(totals[k]["gold"], 3),
                     "cash": round(totals[k]["cash"], 2)}
    return {"rows": out, "totals": totals}


def _is_return(conn, entry_id):
    """هل القيد مرتجعٌ من «المشتريات العامة»؟"""
    if "is_return" not in _cols_of(conn, "purchases"):
        return False
    r = conn.execute(
        "SELECT COALESCE(p.is_return,0) x FROM journal_entries e"
        " JOIN purchases p ON p.id=e.source_id WHERE e.id=?",
        (entry_id,)).fetchone()
    return bool(r and r["x"])


def _why_buy(cat, v):
    """سبب تصنيف القيد اليومي للجهة التي نشتري منها."""
    return {
        "open": "قيدٌ يومي مقابل «الأرصدة الافتتاحية»",
        "sales": ("قيدٌ يومي: صار دائناً مقابل جهةٍ أو بضاعةٍ أو مصروفٍ أو"
                  " استلمنا منه في الصندوق"),
        "returns": "قيدٌ يومي: صار مديناً مقابل جهةٍ أو بضاعةٍ",
        "paid": "قيدٌ يومي: صار مديناً مقابل صندوقٍ أو خزينةٍ أو خصم",
        "other": "قيدٌ يومي مقابل حسابٍ لا يُصنَّف",
    }.get(cat, "")


def _why(cat, v):
    """سبب تصنيف القيد اليومي — بلغة المحاسب."""
    debit = v > 0
    return {
        "open": "قيدٌ يومي مقابل «الأرصدة الافتتاحية»",
        "sales": ("قيدٌ يومي: صار مديناً مقابل جهةٍ أو بضاعةٍ أو إيراد"
                  " أو صُرف له من الصندوق"),
        "returns": "قيدٌ يومي: صار دائناً مقابل جهةٍ أو بضاعةٍ",
        "paid": "قيدٌ يومي: صار دائناً مقابل صندوقٍ أو خزينةٍ أو خصم",
        "other": ("قيدٌ يومي: صُرف له من الصندوق" if debit
                  else "قيدٌ يومي مقابل حسابٍ لا يُصنَّف"),
    }.get(cat, "")


# ══════════════════════════════════════════════════════════════════
#  5.11.19: تنبيه المتأخرين في السداد
# ------------------------------------------------------------------
#  عميلٌ عليه رصيد (ذهبٌ أو نقد) ولم يسدّد منذ مدةٍ يحددها المدير (30 يوماً
#  افتراضاً) — أو لم يسدّد أبداً وآخر بيعٍ له أقدم منها. يظهر شريطٌ في
#  شاشة العملاء وتنبيهٌ عند الدخول، وقائمةٌ بأسمائهم وأيامهم وما عليهم.
# ══════════════════════════════════════════════════════════════════

LATE_KEY = "late_pay_days"
LATE_DEFAULT = 30


def late_days(conn):
    from models import fiscal
    try:
        d = int(float(fiscal.get_setting(conn, LATE_KEY, str(LATE_DEFAULT))))
    except (TypeError, ValueError):
        d = LATE_DEFAULT
    return max(1, d)


def set_late_days(conn, days, username=None):
    from models import fiscal
    d = max(1, int(days))
    fiscal.set_setting(conn, LATE_KEY, str(d), username)
    return d


def late_payers(conn, days=None, today=None, etype="customer"):
    """[{name, account_id, code, gold, cash, last_paid, last_sale, days, never}]
    — الأطول تأخراً أولاً. `gold`/`cash` ما على العميل الآن (موجب)."""
    days = int(days or late_days(conn))
    to = today or _today().isoformat()
    try:
        end = date.fromisoformat(to)
    except Exception:
        end = _today()
    out = []
    if mode_of(conn, etype) == BUY:       # ما علينا لهم ليس تأخّراً منهم
        return []
    for r in board(conn, None, to, etype)["rows"]:
        g, c = r["gold"]["remaining"], r["cash"]["remaining"]
        if g <= 0.005 and c <= 0.005:
            continue
        d, never = r["days_since_paid"], False
        if d is None:
            never = True
            try:
                d = (end - date.fromisoformat(r["last_sale"])).days \
                    if r["last_sale"] else None
            except Exception:
                d = None
        if d is None or d < days:
            continue
        out.append({"name": r["name"], "account_id": r["account_id"],
                    "code": r.get("code"), "gold": round(max(g, 0), 3),
                    "cash": round(max(c, 0), 2), "last_paid": r["last_paid"],
                    "last_sale": r["last_sale"], "days": int(d),
                    "never": never, "phone": r.get("phone") or ""})
    out.sort(key=lambda x: (-x["days"], x["name"]))
    return out
