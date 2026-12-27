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
# الموظف والعامل: ما استحقوه لهم وما صُرف لهم سدادٌ — كالمورد في اتجاهه
STAFF = ("employee", "worker")
FIXED_MODE = {"customer": SALE, "supplier": BUY, "employee": BUY,
              "worker": BUY}
_PLURALS = {"supplier": "الموردين", "employee": "الموظفين"}
_ONE = {"customer": "العميل", "supplier": "المورد", "partner": "الشريك",
        "employee": "الموظف", "worker": "العامل"}
# «على 5 …» — تمييز العدد
COUNT_WORD = {"customer": "عميلاً", "supplier": "مورداً",
              "partner": "شريكاً", "employee": "موظفاً", "worker": "عاملاً"}


# ══ 5.12.106: كل جهةٍ تحتها حسابات ══
# «ابغا اي جهه تحتها حسابات مثل الشركاء وغيرهم، ومستقبلاً ممكن اضيف ناس
# اتعامل معهم باسم جهه معين». فالقائمة لا تُكتب هنا اسماً اسماً: العملاء
# والموردون أولاً، ثم الشركاء والموظفون والعمال والجهات الأخرى متى وُجد
# تحتها حساب، ثم كل نوعٍ أنشأه المستخدم، ثم كل مجموعةٍ أضافها في دليل
# الحسابات وتحتها حسابات («acc:رقمها»). فما يُضاف غداً يظهر وحده.

def _groups(conn):
    """[(المفتاح، الاسم)] مجموعات الدليل التي أضافها المستخدم وتحتها حسابات
    حركة — بترتيب الكود، والأعلى وحدها (ما تحتها ضمنها).

    ليست منها رؤوس الدليل، ولا ما يتبع نوعاً معروفاً (فرعٌ تحت
    «إجمالي العملاء» عملاء)، ولا النقدية والمخازن والأصول الثابتة
    والضريبة والإيرادات والمصروفات — تلك ليست جهاتٍ يُتعامل معها."""
    from models import coa, entities, entity_types
    from models.accounts import subtree_ids, subtree_ids_by_code
    system = coa._program_codes()
    skip = set()
    for code in (["1010", "1020", "1700", "1900", "2020"]
                 + [entities.PARENT_CODE[t] for t in ("customer", "supplier",
                    "other", "employee", "worker")]
                 + [entities.EMPLOYEE_ACCRUED_PARENT,
                    entities.WORKER_ACCRUED_PARENT, entities.PARTNER_GROUP,
                    entities.PARTNER_CAPITAL_PARENT,
                    entities.PARTNER_CURRENT_PARENT]
                 + list(entity_types.control_codes())):
        skip.update(subtree_ids_by_code(conn, code) or [])
    # رؤوس الدليل: تحتها كل شيء، فليست جهةً بعينها
    heads = {"1000", "1005", "1030", "2000", "2010", "3000"}
    out, inside = [], set()
    for r in conn.execute(
            "SELECT a.id, a.code, a.name FROM accounts a WHERE a.type IN"
            " ('asset','liability','equity') AND COALESCE(a.is_active,1)=1"
            " AND EXISTS (SELECT 1 FROM accounts k WHERE k.parent_id=a.id)"
            " ORDER BY LENGTH(a.code), a.code").fetchall():
        if r["id"] in skip or r["id"] in inside or r["code"] in heads:
            continue
        ids = subtree_ids(conn, r["id"])
        q = ",".join("?" * len(ids))
        kids = {k["code"] for k in conn.execute(
            f"SELECT code FROM accounts WHERE id IN ({q}) AND id<>?"
            " AND is_postable=1", [*ids, r["id"]])}
        # حسابٌ من البرنامج («عهد الموظفين» مثلاً) يظهر متى فُتح تحته حساب
        if not (kids - system if r["code"] in system else kids):
            continue
        inside.update(ids)
        out.append((f"{entities.GROUP_PREFIX}{r['id']}", r["name"]))
    return out


def _sub_groups(conn, etype):
    """5.12.110: مجموعةٌ فرعية أنشأها المستخدم تحت حساب نوعٍ في الدليل
    (العملاء · الموردون · الجهات الأخرى · نوعٌ أنشأه) لوحةٌ باسمها
    وحساباتها — «مدينون آخرون» أو «عملاء الرميزان» لا تذوب في «الجهات
    الأخرى». والأعلى وحدها (ما تحتها ضمنها). ومنذ 5.12.113 حساباتها في
    لوحتها **وحدها** (`_elsewhere`): كانت تبقى في لوحة النوع أيضاً، فتتكرر
    الجهة هنا وهناك."""
    from models import entities
    from models.accounts import subtree_ids
    if str(etype).startswith(entities.GROUP_PREFIX):
        return []
    root = entities.ledger_root(conn, etype)
    if not root:
        return []
    out = []
    for r in conn.execute(
            "SELECT a.id, a.name FROM accounts a WHERE a.parent_id=?"
            " AND COALESCE(a.is_active,1)=1 AND EXISTS (SELECT 1 FROM"
            " accounts k WHERE k.parent_id=a.id) ORDER BY a.code",
            (root,)).fetchall():
        ids = [i for i in subtree_ids(conn, r["id"]) if i != r["id"]]
        q = ",".join("?" * len(ids))
        if ids and conn.execute(
                f"SELECT 1 FROM accounts WHERE id IN ({q}) AND is_postable=1"
                " LIMIT 1", ids).fetchone():
            out.append((f"{entities.GROUP_PREFIX}{r['id']}",
                        display_name(r["name"])))
    return out


def _root_label(conn, etype):
    """اسم حساب النوع في الدليل متى غيّره المستخدم (بلا «إجمالي») — فإن
    سمّى «الجهات الأخرى» «مدينون آخرون» ظهرت لوحتها بهذا الاسم."""
    from models import entities
    if etype not in entities.TREE_LEDGER:
        return None
    code = entities.PARENT_CODE.get(etype)
    r = conn.execute("SELECT name FROM accounts WHERE code=?",
                     (code,)).fetchone() if code else None
    name = ((r["name"] if r else "") or "").strip()
    try:
        from database import seed
        if not name or name == seed.RENAMES.get(code):
            return None
    except Exception:                                # noqa: BLE001
        return None
    for p in ("إجمالي ", "اجمالي "):
        if name.startswith(p):
            name = name[len(p):].strip()
    return name or None


# ══ 5.12.113: كل جهةٍ في لوحةٍ واحدة ══
# «ف رابط المدير ف لوحة العملاء يظهر فيه جهات تتكرر هنا وهناك». فالحساب يظهر
# في أخصّ لوحاته وحدها: ما أضافه المستخدم بيده إلى لوحةٍ ففيها، وما تحت
# مجموعةٍ باسمها ففيها، والباقي في لوحة نوعه.

def _places(conn):
    """ما يلزم ليُعرف أين يظهر كل حساب — يُحسب مرةً للوحات كلها."""
    from models import entities, entity_types
    from models.accounts import subtree_ids
    types = ["customer", "supplier", "partner", "employee", "worker",
             "other"] + list(entity_types.codes())
    subs = {t: _sub_groups(conn, t) for t in types}
    groups = _groups(conn)
    under = {}
    for k, _n in [g for t in types for g in subs[t]] + groups:
        root = entities.ledger_root(conn, k)
        under[k] = set(subtree_ids(conn, root)) - {root}
    # للموظف والعامل والشريك حسابان: يبقيان في سطره لا يتفرّقان
    dual = {a for t in entities.DUAL_TYPES for m in _dual_members(conn, t)
            for a in m["account_ids"]} if under else set()
    keys = types + list(under)
    return {"types": types, "subs": subs, "groups": groups, "under": under,
            "dual": dual, "keys": keys,
            "extra": {k: extra_accounts(conn, k) for k in keys}}


def _elsewhere(conn, etype, pl=None):
    """حساباتٌ لوحتها غير هذه — فلا تُعرض هنا."""
    pl = pl or _places(conn)
    mine, out, passed = set(pl["extra"].get(etype) or ()), set(), False
    for k in pl["keys"]:
        if k == etype:
            passed = True
            continue
        # المضاف بيد المستخدم إلى لوحتين يبقى في أولاهما
        out |= {a for a in pl["extra"][k] if a not in mine or not passed}
    if etype in pl["under"]:
        return out | (pl["dual"] - mine)
    for k, ids in pl["under"].items():
        out |= ids - pl["dual"] - mine
    return out


def shown_members(conn, etype="customer", pl=None):
    """جهات اللوحة كما تُعرض: بلا ما يظهر في لوحةٍ أخرى باسمها."""
    away = _elsewhere(conn, etype, pl)
    return [m for m in _members(conn, etype)
            if not set(m["account_ids"]) <= away]


def _has_accounts(conn, etype):
    if conn.execute("SELECT 1 FROM entities WHERE entity_type=? AND"
                    " is_deleted=0 AND COALESCE(is_internal,0)=0 LIMIT 1",
                    (etype,)).fetchone():
        return True
    return bool(_members(conn, etype))


def party_types(conn=None):
    """[(المفتاح، الجمع)] لما تعرضه اللوحة — كل جهةٍ تحتها حسابات، بترتيبٍ
    ثابت: العملاء · الموردون · الشركاء · الموظفون · العمال · الجهات الأخرى
    · ما أنشأه المستخدم من أنواع · ثم مجموعاته في الدليل."""
    from models import entities, entity_types
    if conn is None:
        from database.database import db
        with db(readonly=True) as c:
            return party_types(c)
    out, pl = [], _places(conn)

    def add(t, label, always=False):
        subs = pl["subs"][t]
        # 5.12.113: من توزّعت جهاته كلها على لوحاتٍ بأسمائها لا لوحة فارغةً له
        if (always and not subs) or shown_members(conn, t, pl) or (
                _has_accounts(conn, t) and not _members(conn, t)):
            out.append((t, label))
        out.extend(subs)                     # 5.12.110: بعد نوعها مباشرة
    for t in ("customer", "supplier"):
        add(t, plural_of(t, conn), True)
    for t in ("partner", "employee", "worker", "other"):
        add(t, plural_of(t, conn))
    for t in entity_types.codes():
        add(t, entities.PLURALS[t], True)
    out += pl["groups"]
    return out or [("customer", plural_of("customer", conn))]


# ══ 5.12.113: نشاط الجهة من حركتها ══
# «فئة مبيعات وفئة مشتريات وفئة مشتريات نقدية وفئة سندات … النظام يتعرف
# تلقائي على نشاطهم من حركتهم». ولكل جهةٍ نشاطٌ واحد (الأكثر مستنداتٍ، وعند
# التساوي الأحدث) — فلا تتكرر في فئتين. والسندات نشاطُ من لا فاتورة له.
ACT_SALE, ACT_BUY, ACT_CASH, ACT_VOUCHER, ACT_OTHER = (
    "sale", "buy", "cash_buy", "voucher", "other")
ACTIVITIES = ((ACT_SALE, "مبيعات"), (ACT_BUY, "مشتريات"),
              (ACT_CASH, "مشتريات نقدية"), (ACT_VOUCHER, "سندات"),
              (ACT_OTHER, "أخرى"))
ACT_LABEL = dict(ACTIVITIES)


def _moves(conn, account_ids, date_to=None):
    """{الحساب: {النشاط: [عدد المستندات، آخر تاريخ]}} من قيوده."""
    from models import reversal as _rv
    ids = sorted({int(a) for a in account_ids})
    out = {}
    if not ids:
        return out
    date_to = date_to or "9999-12-31"
    open_cond, open_params = _opening.sql(conn, "e")
    buy = ("COALESCE(i.trade,'sale')='purchase'" if _rv._has_trade(conn)
           else "0")
    for k in range(0, len(ids), 400):
        part = ids[k:k + 400]
        q = ",".join("?" * len(part))
        for r in conn.execute(
                f"""SELECT aid, act, COUNT(DISTINCT eid) n, MAX(d) d FROM (
                  SELECT l.account_id aid, e.id eid, e.entry_date d, CASE
                    WHEN {open_cond} THEN 'open'
                    WHEN e.source_table='invoices'
                         AND {_rv.cancelled_sql(conn, "i")} THEN 'void'
                    WHEN e.source_table='invoices' AND {buy} THEN 'buy'
                    WHEN e.source_table IN ('invoices','tax_sales')
                         THEN 'sale'
                    WHEN e.source_table IN ('set_purchases','work_orders')
                         THEN 'buy'
                    WHEN e.source_table='purchases' THEN 'cash_buy'
                    WHEN e.source_table='fixing_ops' THEN CASE WHEN
                         l.gold_credit>l.gold_debit OR
                         l.cash_debit>l.cash_credit THEN 'sale' ELSE 'buy' END
                    WHEN e.source_table='vouchers' THEN 'voucher'
                    ELSE 'other' END act
                  FROM journal_lines l
                  JOIN journal_entries e ON e.id=l.entry_id
                  LEFT JOIN invoices i ON e.source_table='invoices'
                                      AND i.id=e.source_id
                  WHERE e.is_deleted=0 AND l.account_id IN ({q})
                    AND e.entry_date<=?)
                GROUP BY aid, act""",
                (*open_params, *part, date_to)).fetchall():
            out.setdefault(r["aid"], {})[r["act"]] = [r["n"], r["d"] or ""]
    # المدفوعة رأساً من الصندوق لا تمرّ بحساب المورد — تُقرأ من فاتورتها
    for p in direct_buys(conn, ids, date_to):
        x = out.setdefault(p["aid"], {}).setdefault(ACT_CASH, [0, ""])
        x[0] += 1
        x[1] = max(x[1], p["date"])
    return out


def _act_of(parts, etype=""):
    """نشاطٌ واحد من حركة حسابات السطر — ومن لا حركة له بعدُ إلا رصيدٌ
    افتتاحي (سنةٌ جديدة) فنشاطه نشاط نوعه."""
    tot = {}
    for moves in parts:
        for act, (n, d) in moves.items():
            x = tot.setdefault(act, [0, ""])
            x[0] += n
            x[1] = max(x[1], d)
    docs = [(tot[a][0], tot[a][1], a) for a in (ACT_CASH, ACT_BUY, ACT_SALE)
            if a in tot]
    if docs:
        return max(docs, key=lambda x: x[:2])[2]
    if "open" in tot and etype in ("customer", "supplier"):
        return ACT_SALE if etype == "customer" else ACT_BUY
    return ACT_VOUCHER if ACT_VOUCHER in tot else ACT_OTHER


def activities(conn, members, date_to=None, etype=""):
    """{رقم حساب السطر: نشاطه} — `etype` نوعها أو يُقرأ من `m["etype"]`."""
    mv = _moves(conn, [a for m in members for a in m["account_ids"]],
                date_to)
    return {m["account_id"]: _act_of(
        [mv[a] for a in m["account_ids"] if a in mv],
        m.get("etype") or etype) for m in members}


def _mode_from_moves(conn, etype):
    """البيع أم الشراء هو الغالب في حركة هذه الجهات — أو None."""
    n = {SALE: 0, BUY: 0}
    for moves in _moves(conn, [a for m in _members(conn, etype)
                               for a in m["account_ids"]]).values():
        n[SALE] += moves.get(ACT_SALE, [0])[0]
        n[BUY] += moves.get(ACT_BUY, [0])[0] + moves.get(ACT_CASH, [0])[0]
    if n[SALE] == n[BUY]:
        return None
    return SALE if n[SALE] > n[BUY] else BUY


def plural_of(etype, conn=None):
    from models import entities
    if str(etype).startswith(entities.GROUP_PREFIX):
        if conn is None:
            from database.database import db
            with db(readonly=True) as c:
                return plural_of(etype, c)
        r = conn.execute("SELECT name FROM accounts WHERE id=?",
                         (entities.ledger_root(conn, etype),)).fetchone()
        return r["name"] if r else "الجهات"
    if etype in entities.TREE_LEDGER:
        try:
            if conn is None:
                from database.database import db
                with db(readonly=True) as c:
                    own = _root_label(c, etype)
            else:
                own = _root_label(conn, etype)
        except Exception:                            # noqa: BLE001
            own = None
        if own:
            return own
    return _PLURALS.get(etype) or entities.PLURALS.get(etype) or "الجهات"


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
    # 5.12.113: بلا اختيارٍ محفوظ يُعرف نشاطهم من حركتهم، ثم من طبيعة حسابهم
    try:
        m = _mode_from_moves(conn, etype)
    except Exception:                                # noqa: BLE001
        m = None
    if m:
        return m
    from models import entities, entity_types
    if str(etype).startswith(entities.GROUP_PREFIX):
        r = conn.execute("SELECT type FROM accounts WHERE id=?",
                         (entities.ledger_root(conn, etype),)).fetchone()
        return BUY if r and r["type"] == "liability" else SALE
    row = entity_types.get(etype) or {}
    return BUY if row.get("side") == "liability" else SALE


def set_mode(conn, etype, mode, username=None):
    if etype in FIXED_MODE or mode not in (SALE, BUY):
        return
    fiscal.set_setting(conn, MODE_KEY + str(etype), mode, username)


def terms(etype="customer", mode=SALE):
    """أسماء الأعمدة واللوحات بحسب الجهة ونشاطها — واحدةٌ في الشاشة والقالب
    ورابط المدير."""
    plural = plural_of(etype)
    one = _ONE.get(etype, "الجهة")
    buy = mode == BUY
    staff = etype in STAFF
    # للموظف والعامل: «المستحقات» مكان «المشتريات» — راتبه لا بضاعته
    sales = ("المستحقات" if staff else "المشتريات" if buy else "المبيعات")
    return {
        "one": one, "plural": plural, "buy": buy, "staff": staff,
        "open": "رصيد سابق",
        "sales": sales,
        "returns": "المرتجع",
        "net": f"صافي {sales}",
        "paid": "السداد", "other": "حركات أخرى", "remaining": "الباقي",
        "last_sale": ("آخر استحقاق" if staff else
                      "آخر شراء" if buy else "آخر بيع"),
        "count": "عدد الاستحقاقات" if staff else "عدد الفواتير",
        "title": f"{plural} — {sales} والسداد",
        "rem_card": (f"الباقي ل{plural[1:]}" if buy and plural.startswith("ال")
                     else f"الباقي لـ {plural}" if buy
                     else f"الباقي على {plural}")}


# مستندات الرواتب والسلف: دائنها استحقاقٌ ومدينها سداد
_STAFF_SRC = ("payroll_ledger", "mfg_salaries")
STAFF_SOURCES = ",".join(f"'{s}'" for s in _STAFF_SRC)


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
    return {a for m in _members(conn, etype) if not m["added"]
            for a in m["account_ids"]}


# ══════════════════════════════════════════════════════════════════
#  اللوحة
# ══════════════════════════════════════════════════════════════════

def _members(conn, etype="customer"):
    """جهات النوع المسجّلة، ثم الحسابات المضافة إليه، ثم ما أُنشئ من حساباتٍ
    تحته في الدليل بلا بطاقة — بلا تكرار.

    `account_ids` كل حسابات السطر: واحدٌ إلا للموظف والعامل (سلفه ومستحقاته
    معاً). والشريك بحسابه الجاري: رأس ماله ليس تعاملاً (5.12.106)."""
    from models import entities
    if etype in entities.DUAL_TYPES:
        return _dual_members(conn, etype)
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
        out.append({"account_id": r["account_id"],
                    "account_ids": [r["account_id"]], "code": r["code"],
                    "name": r["name"], "phone": r["phone"] or "",
                    "entity_id": r["eid"], "added": False,
                    "limit_cash": float(r["lim_c"] or 0),
                    "limit_gold": float(r["lim_g"] or 0)})
    _add_extra(conn, etype, out, seen)
    for m in _tree_members(conn, etype):
        if m["account_id"] not in seen:
            seen.add(m["account_id"])
            out.append(m)
    return out


def _row(aid, code, name, ids=None, phone="", entity_id=None, added=False):
    return {"account_id": aid, "account_ids": list(ids or [aid]),
            "code": code, "name": name, "phone": phone or "",
            "entity_id": entity_id, "added": added,
            "limit_cash": 0.0, "limit_gold": 0.0}


def _add_extra(conn, etype, out, seen):
    """ما أضافه المستخدم بزرّ «إضافة حساب من الشجرة»."""
    for aid in extra_accounts(conn, etype):
        if aid in seen:
            continue
        a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                         (aid,)).fetchone()
        if a:
            seen.add(aid)
            out.append(_row(aid, a["code"], display_name(a["name"]),
                            added=True))


def _dual_members(conn, etype):
    """الشركاء والموظفون والعمال — من مكان حساباتهم في الدليل كما يقرؤهم
    الأستاذ المساعد، سطرٌ لكل شخص."""
    from models import coa, entities
    capital = (entities._dual_roots(conn, etype)[1] if etype == "partner"
               else set())
    system = coa._program_codes()
    out, seen = [], set()
    for d in entities._dual_ledger(conn, etype)[1]:
        ids = [a for a in d["account_ids"] if a not in capital]
        if not ids:
            continue
        if d["id"] is None and d["code"] in system:
            # حساب البرنامج العام («جاري الشركاء») ليس شخصاً: يظهر باسمه
            # كاملاً إن رُحّل عليه هو نفسه، وإلا فلا
            if not conn.execute(
                    "SELECT 1 FROM journal_lines l JOIN journal_entries e ON"
                    " e.id=l.entry_id AND e.is_deleted=0 WHERE l.account_id=?"
                    " LIMIT 1", (ids[0],)).fetchone():
                continue
            d = dict(d, name=conn.execute(
                "SELECT name FROM accounts WHERE id=?",
                (ids[0],)).fetchone()["name"])
        seen.update(ids)
        first = d["account_id"] if d["account_id"] in ids else ids[0]
        out.append(_row(first, d["code"], d["name"], ids, d["phone"],
                        d["id"]))
    _add_extra(conn, etype, out, seen)
    return out


def _tree_members(conn, etype):
    """حسابات الحركة تحت مجموعة النوع في الدليل بلا بطاقة جهة — ولمجموعةٍ
    أضافها المستخدم: كل ما تحتها."""
    from models import entities
    from models.accounts import subtree_ids
    root = entities.ledger_root(conn, etype)
    ids = subtree_ids(conn, root) if root else []
    if not ids:
        return []
    group = str(etype).startswith(entities.GROUP_PREFIX)
    q = ",".join("?" * len(ids))
    out = []
    for a in conn.execute(
            "SELECT a.id, a.code, a.name, COALESCE(a.is_active,1) act,"
            " (SELECT e.id FROM entities e WHERE e.is_deleted=0 AND"
            "  (e.account_id=a.id OR e.capital_account_id=a.id)) eid,"
            " EXISTS (SELECT 1 FROM entities e WHERE e.is_deleted=1 AND"
            "  e.account_id=a.id) gone"
            f" FROM accounts a WHERE a.id IN ({q}) AND a.id<>?"
            " AND a.is_postable=1 ORDER BY a.code", [*ids, root]).fetchall():
        if a["eid"] and not group:
            continue                  # جهةٌ من نوعٍ آخر: تظهر في نوعها
        if a["gone"] or not a["act"]:
            r = conn.execute(         # محذوفٌ أو مجمَّد: يبقى ما دام له رصيد
                "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
                " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c"
                " FROM journal_lines l JOIN journal_entries e ON"
                " e.id=l.entry_id AND e.is_deleted=0 WHERE l.account_id=?",
                (a["id"],)).fetchone()
            if abs(r["g"]) < 0.0005 and abs(r["c"]) < 0.005:
                continue
        ent = conn.execute("SELECT name, phone FROM entities WHERE id=?",
                           (a["eid"],)).fetchone() if a["eid"] else None
        out.append(_row(a["id"], a["code"],
                        ent["name"] if ent else display_name(a["name"]),
                        phone=ent["phone"] if ent else "",
                        entity_id=a["eid"]))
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


def moved(row, side=None):
    """هل للسطر حركةٌ أو رصيد في هذا القسم (ذهب · نقد)؟ — وبلا قسم: فيهما.

    5.12.106: مورد المشتريات النقدية لا ذهب له، فكان في قسم الذهب صفراً في
    كل عمود؛ يظهر في قسم النقد حيث تعامله."""
    return any(abs(row[s][k]) > 0.0005 for s in (
        (side,) if side else ("gold", "cash")) for k in KINDS)


def only_cash(rows):
    """كل تعامل هؤلاء نقدٌ بلا ذهب — فيُفتح لهم قسم النقد."""
    return (not any(moved(r, "gold") for r in rows)
            and any(moved(r, "cash") for r in rows))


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

    فاتورة المشتريات على الحساب (والنقدية من `direct_buys`): من شاشة «المشتريات/مرتجع المشتريات» (`invoices` بنوع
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


# ══ 5.12.106: المشتريات النقدية ══
# «هناك جهات نشاطهم من المشتريات النقدية من شاشة المشتريات … رصيدهم 0 وكل
# عمود لهم صفر». الفاتورة المدفوعة نقداً أو من البنك تخرج من الصندوق رأساً
# ولا تمرّ بحساب المورد، فلا سطر له في الدفتر تقرؤه اللوحة. فتُقرأ من
# فاتورتها: **مشترياتٌ منه وسدادٌ له في اليوم نفسه** — وباقيه كما في دفتره
# (صفرٌ منها). ومرتجعها المستردّ نقداً مرتجعٌ ونقصٌ في السداد.

def direct_buys(conn, account_ids, date_to=None):
    """فواتير «المشتريات» المدفوعة رأساً من الصندوق أو البنك لهذه الحسابات
    — بترتيب التاريخ."""
    ids = [int(a) for a in account_ids]
    cols = _cols_of(conn, "purchases")
    if not ids or "supplier_id" not in cols:
        return []
    from models.accounts import subtree_ids_by_code
    boxes = ",".join(str(int(a)) for a in
                     subtree_ids_by_code(conn, _ek.CASH_GROUP) or [0])
    ret = "COALESCE(p.is_return,0)" if "is_return" in cols else "0"
    out = []
    for k in range(0, len(ids), 400):
        part = ids[k:k + 400]
        q = ",".join("?" * len(part))
        out += [{"aid": r["aid"], "eid": r["eid"], "sid": r["sid"],
                 "date": str(r["d"])[:10], "doc_no": r["no"] or "",
                 "desc": r["descr"] or "", "ret": bool(r["is_ret"]),
                 "amount": round(abs(r["amt"]), 2), "box": r["box"]}
                for r in conn.execute(
            f"SELECT p.id sid, p.purchase_no no, p.description descr,"
            f" {ret} is_ret, n.account_id aid, e.id eid, e.entry_date d,"
            " SUM(COALESCE(b.cash_credit,0)-COALESCE(b.cash_debit,0)) amt,"
            " MAX(x.name) box"
            " FROM purchases p JOIN entities n ON n.id=p.supplier_id"
            " JOIN journal_entries e ON e.source_table='purchases'"
            " AND e.source_id=p.id AND e.is_deleted=0"
            f" JOIN journal_lines b ON b.entry_id=e.id AND b.account_id IN ({boxes})"
            " JOIN accounts x ON x.id=b.account_id"
            f" WHERE n.account_id IN ({q}) AND e.entry_date<=?"
            " AND NOT EXISTS (SELECT 1 FROM journal_lines l WHERE"
            "  l.entry_id=e.id AND l.account_id=n.account_id)"
            " GROUP BY e.id", [*part, date_to or "9999-12-31"]).fetchall()
            if abs(r["amt"]) >= 0.005]
    out.sort(key=lambda x: (x["date"], x["eid"]))
    return out


def board(conn, date_from=None, date_to=None, etype="customer", mode=None,
          once=False):
    """لوحة العملاء خلال الفترة. `date_from` فارغاً = منذ البداية.

    `once` (5.12.113): كما تُعرض — بلا جهةٍ لوحتُها أخرى باسمها. وبدونه
    جهات النوع كلها (تنبيه المتأخرين مثلاً).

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
    members = (shown_members if once else _members)(conn, etype)
    if not members:
        return {"rows": [], "totals": {"gold": _side({}, "gold"),
                                       "cash": _side({}, "cash")},
                "date_from": date_from, "date_to": date_to,
                "etype": etype, "mode": mode}
    # الحساب ← سطره: للموظف حسابان في سطرٍ واحد (5.12.106)
    owner = {a: m["account_id"] for m in members for a in m["account_ids"]}
    whole = {m["account_id"]: m["account_ids"] for m in members}
    ids = list(owner)
    marks = ",".join("?" * len(ids))
    staff = etype in STAFF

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
                        THEN '{'payback' if staff else 'paysale'}'
                   WHEN e.source_table IN ({STAFF_SOURCES}) THEN 'dir'
                   {whens}"""
        subs = (f"WHEN e.source_table='invoices' AND NOT {buy}"
                " THEN 'sold:' || i.kind"
                # التسكير بأثره: ما صار لهم مشتريات، وما سقط عنّا سداد
                f" WHEN e.source_table IN ('fixing_ops',{STAFF_SOURCES})"
                " THEN CASE WHEN"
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
                 "ls": "", "lp": ""} for aid in whole}
    kinds = _ek.Kinds(conn)
    done = set()                 # (السطر، القيد) المقروء بحسابيه معاً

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
        me = owner[r["aid"]]
        a = agg[me]
        g, c = float(r["g"] or 0), float(r["c"] or 0)
        if buying:                      # من جهتهم: الدائن لهم هو الموجب
            g, c = -g, -c
        if r["before"]:
            _add(a, "open", g, c)
            continue
        cat = r["cat"]
        if cat == "read":
            # القيد يُقسَّم بحساباته المقابلة — والمجموع كما هو
            if (me, r["reid"]) in done:
                continue
            done.add((me, r["reid"]))
            sp = kinds.split(r["reid"], whole[me], buying)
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
        if cat == "payback":
            # ما أعاده الموظف لنا بسند قبض يُنقص ما سُدّد له
            _add(a, "paid", g, c)
            continue
        if cat == "dir":
            # مسير الرواتب والسلف: ما قُيّد له استحقاق، وما صُرف له سداد
            if (r["sub"] or "").endswith("+"):
                _add(a, "sales", g, c)
                a["n_sales"] += int(r["n"] or 0)
                a["ls"] = max(a["ls"], r["d"] or "")
            else:
                _add(a, "paid", g, c)
                a["lp"] = max(a["lp"], r["d"] or "")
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

    for p in (direct_buys(conn, ids, date_to) if buying else ()):
        a = agg[owner[p["aid"]]]
        if not p["ret"]:
            a["ls"] = max(a["ls"], p["date"])
            a["lp"] = max(a["lp"], p["date"])
        if p["date"] < date_from:
            continue                    # دُفعت في يومها: لا رصيد سابق منها
        v = -p["amount"] if p["ret"] else p["amount"]
        _add(a, "returns" if p["ret"] else "sales", 0.0, v)
        _add(a, "paid", 0.0, -v)
        a["n_sales"] += 0 if p["ret"] else 1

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
        a = agg[owner[r["aid"]]]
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

def detail(conn, account_id, date_from=None, date_to=None, mode=SALE,
           etype="customer"):
    """حركة الحساب قيداً قيداً، ومع كل قيدٍ العمودُ الذي حُسب فيه.

    **لماذا**: اللوحة أرقامٌ مجمّعة، ومن رأى «مرتجع ٥ جم» لعميلٍ لم
    يُرجع فاتورةً يحتاج أن يرى القيد الذي صُنّف كذلك — وبأي حسابٍ قابله.
    فتُعرض كل حركة بعمودها، والقيد اليومي المقسوم بين عمودين سطرين،
    والمجاميع تساوي أرقام اللوحة بالضبط (مفحوصٌ في smoke_flow).

    `account_id` رقمٌ أو قائمة: للموظف سلفه ومستحقاته معاً (5.12.106).

    يُرجع {"rows": [...], "totals": {cat: {"gold", "cash"}}}.
    """
    from models import journal
    date_to = date_to or _today().isoformat()
    ids = ([int(account_id)] if isinstance(account_id, int)
           else [int(x) for x in account_id])
    staff = etype in STAFF
    rows = []
    for one in ids:
        rows += journal.statement(conn, [one], date_from or None, date_to)
    if len(ids) > 1:
        rows.sort(key=lambda r: (r["op"] != "رصيد سابق",
                                 str(r["date"])[:10], r["eid"] or 0))
    buying = mode == BUY
    m = -1.0 if buying else 1.0
    labels = _ek.labels(buying, staff)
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
                    "src": r.get("src"), "sid": r.get("sid"),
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
            sp = kinds.split(r["eid"], ids, buying)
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
        elif buying and src in _STAFF_SRC:
            for pg, pc in ((g, 0.0), (0.0, c)):
                due = pg + pc > 0
                _put(r, "sales" if due else "paid", pg, pc,
                     "استحقاق راتبٍ أو أجر" if due
                     else "صُرف له: راتبٌ أو سلفة")
            continue
        elif staff and src == "vouchers" and r["op"] == "قبض":
            cat, why = "paid", "سند قبض — أعاده لنا فنقص ما سُدّد له"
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

    # المشتريات النقدية: فاتورةٌ وسدادها من الصندوق — كما تحسبها اللوحة
    paid_now = [p for p in (direct_buys(conn, ids, date_to) if buying else ())
                if p["date"] >= (date_from or "")]
    for p in paid_now:
        v = -p["amount"] if p["ret"] else p["amount"]
        r = dict(p, op="مرتجع مشتريات نقدية" if p["ret"]
                 else "مشتريات نقدية", name=p["box"], src="purchases")
        _put(r, "returns" if p["ret"] else "sales", 0.0, v,
             "فاتورة مرتجع" if p["ret"] else "فاتورة شراء")
        _put(r, "paid", 0.0, -v, (f"استُردّت في «{p['box']}» مباشرة"
                                  if p["ret"] else
                                  f"دُفعت من «{p['box']}» مباشرة — سداد"))
    if paid_now:
        out.sort(key=lambda x: (x["op"] != "رصيد سابق", x["date"],
                                x["eid"] or 0))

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


def late_payers(conn, days=None, today=None, etype="customer", once=False):
    """[{name, account_id, code, gold, cash, last_paid, last_sale, days, never}]
    — الأطول تأخراً أولاً. `gold`/`cash` ما على العميل الآن (موجب)."""
    days = int(days or late_days(conn))
    to = today or _today().isoformat()
    try:
        end = date.fromisoformat(to)
    except Exception:
        end = _today()
    out = []
    # ما علينا لهم ليس تأخّراً منهم — ومسحوبات الشريك ليست ديناً متأخراً
    if mode_of(conn, etype) == BUY or etype == "partner":
        return []
    for r in board(conn, None, to, etype, once=once)["rows"]:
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
