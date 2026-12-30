# -*- coding: utf-8 -*-
"""دليل جهات التعامل الموحّد (Entities & Sub-Ledgers): عملاء، موردون،
شركاء، موظفون، وحسابات داخلية — البوابة الوحيدة لتأسيس الحسابات.
كل جهة تُربط آلياً بحساب فرعي (أو حسابين للشريك) تحت مجموعتها في شجرة
الحسابات، ويُولَّد قيد افتتاحي آلي لأي رصيد افتتاحي نقدي أو وزني."""
from models import entity_types as _et
from models.accounts import acc_id
from services.accounting_engine import account_balance, post_entry
from services.audit import log_action


class _TypeMap(dict):
    """قاموس الأنواع الثابتة — ويكمّله ما أنشأه المستخدم من أنواع (5.8.4).

    `TYPE_LABELS[نوع]` و`.get(...)` و`in` تعمل لنوعٍ جديد كما تعمل للثابت،
    فلا يتغيّر شيءٌ في الشاشات التي تعرض اسم النوع بجانب الجهة."""

    def __init__(self, base, field):
        super().__init__(base)
        self._field = field

    def __missing__(self, key):
        row = _et.get(key)
        if row is None:
            raise KeyError(key)
        return row[self._field]

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def __contains__(self, key):
        return dict.__contains__(self, key) or _et.get(key) is not None


# المجموعة الرئيسية في شجرة الحسابات لكل نوع جهة
PARENT_CODE = _TypeMap({"customer": "1600", "supplier": "2300",
                        "employee": "1950", "worker": "1970",
                        "other": "1650"}, "parent_code")
PARTNER_CAPITAL_PARENT = "3110"
EMPLOYEE_ACCRUED_PARENT = "2200"   # مستحقات الموظفين (خصوم متداولة)
PARTNER_CURRENT_PARENT = "3120"
OPENING_SUSPENSE = "3900"      # الأرصدة الافتتاحية للتسوية

TYPE_LABELS = _TypeMap({"customer": "عميل", "supplier": "مورد",
                        "partner": "شريك", "employee": "موظف",
                        "worker": "عامل", "other": "جهة أخرى",
                        "internal": "حساب داخلي"}, "label")
# جمع النوع — عنوان مجموعته في الدليل والميزانية
PLURALS = _TypeMap({"customer": "العملاء", "supplier": "الموردون",
                    "partner": "الشركاء", "employee": "الموظفون",
                    "worker": "العمال", "other": "الجهات الأخرى",
                    "internal": "الحسابات الداخلية"}, "plural")
BUILTIN_TYPES = ("customer", "supplier", "partner", "employee", "worker",
                 "other")

# حساب مستحقات عمال التصنيع — أب حسابات العمال الفرعية
WORKER_ACCRUED_PARENT = "2250"
ACC_TYPE = _TypeMap({"customer": "asset", "supplier": "liability",
                     "employee": "asset", "worker": "asset",
                     "other": "asset"}, "side")
PREFIX = _TypeMap({"customer": "عميل: ", "supplier": "مورد: ",
                   "employee": "موظف: ", "worker": "عامل: ",
                   "other": "أخرى: "}, "prefix")


def all_types(include_custom=True):
    """[(المفتاح، الاسم)] لكل الأنواع — الثابتة ثم ما أنشأه المستخدم."""
    out = [(t, dict.__getitem__(TYPE_LABELS, t)) for t in BUILTIN_TYPES]
    if include_custom:
        out += [(c, r["label"]) for c, r in _et.all_types().items()]
    return out


ALEF = "أإآٱا"
_NORM_MAP = {**{c: "ا" for c in ALEF}, "ة": "ه", "ى": "ي", "ؤ": "و",
            "ئ": "ي", "\u0640": ""}


def normalize_name(name: str) -> str:
    """تطبيع الاسم العربي لكشف التكرار: توحيد الهمزات والتاء المربوطة
    والألف المقصورة، وحذف التطويل والتشكيل والمسافات الزائدة."""
    s = "".join(_NORM_MAP.get(ch, ch) for ch in (name or "").strip())
    s = "".join(ch for ch in s if not ("\u064b" <= ch <= "\u0652"))
    return " ".join(s.split()).lower()


def find_similar(conn, name, entity_type=None, limit=8):
    """أسماء مشابهة موجودة مسبقاً (للإكمال التلقائي ومنع التكرار)."""
    target = normalize_name(name)
    if not target:
        return []
    rows = list_entities(conn, (entity_type,) if entity_type else None)
    out = []
    for r in rows:
        n = normalize_name(r["name"])
        if target in n or n in target or n.startswith(target[:3]):
            out.append(r)
    return out[:limit]


def name_exists(conn, name, entity_type):
    """هل يوجد اسم مطابق بعد التطبيع (يمنع «الأفق» و«الافق» معاً)؟"""
    target = normalize_name(name)
    for r in conn.execute(
            "SELECT id, name FROM entities WHERE entity_type=? AND is_deleted=0",
            (entity_type,)):
        if normalize_name(r["name"]) == target:
            return r
    return None


# الفئات التي حسابها الرقابي واحدٌ في الشجرة — أستاذها المساعد = فروعه
TREE_LEDGER = ("customer", "supplier", "other")
GROUP_PREFIX = "acc:"          # فئةٌ هي مجموعةٌ في الدليل نفسها (acc:<id>)


def ledger_root(conn, category):
    """معرّف الحساب الرقابي لفئةٍ في الأستاذ المساعد — أو None (الشركاء
    والموظفون والعمال: كلٌّ منهم حسابان فيُقرؤون من الجهات نفسها)."""
    cat = str(category or "")
    if cat.startswith(GROUP_PREFIX):
        try:
            return int(cat[len(GROUP_PREFIX):])
        except ValueError:
            return None
    if cat in TREE_LEDGER or _et.get(cat) is not None:
        code = PARENT_CODE.get(cat)
        if code:
            r = conn.execute("SELECT id FROM accounts WHERE code=?",
                             (code,)).fetchone()
            return r["id"] if r else None
    return None


def extra_ledger_groups(conn):
    """5.11.15: مجموعاتٌ في الدليل تحتها حسابات جهات وليست حساباً رقابياً
    معروفاً (نقل المحاسب حساباتٍ إليها) — لكلٍّ منها أستاذٌ مساعد بفروعه.
    يعيد [(العنوان، المفتاح)]."""
    from models.accounts import subtree_ids
    known = set()
    for c in list(PARENT_CODE.values()) + list(_et.control_codes()) + [
            PARTNER_GROUP, PARTNER_CAPITAL_PARENT, PARTNER_CURRENT_PARENT,
            EMPLOYEE_ACCRUED_PARENT, WORKER_ACCRUED_PARENT]:
        r = conn.execute("SELECT id FROM accounts WHERE code=?",
                         (c,)).fetchone()
        if r:
            known.update(subtree_ids(conn, r["id"]))
    out, seen = [], set()
    for r in conn.execute(
            "SELECT DISTINCT p.id, p.code, p.name FROM entities e"
            " JOIN accounts a ON a.id=e.account_id"
            " JOIN accounts p ON p.id=a.parent_id"
            " WHERE e.is_deleted=0 AND e.entity_type<>'internal'"
            " ORDER BY p.code"):
        if r["id"] in known or r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append((f"{r['code']} — {r['name']}", f"{GROUP_PREFIX}{r['id']}"))
    return out


def _tree_ledger(conn, root_id, label):
    """أستاذٌ مساعد من الشجرة: كل حساب حركةٍ تحت الحساب الرقابي — جهةً كان
    أو حساباً فرعياً عادياً — فمجموعه = رصيد الحساب الرقابي نفسه دائماً
    (في الدليل ولوحة التحكم)، ولا يبقى فيه حسابٌ نُقل خارجه."""
    from models.accounts import subtree_ids
    ids = subtree_ids(conn, root_id)
    if not ids:
        return ({"count": 0, "total_cash": 0.0, "total_gold": 0.0,
                 "label": label}, [])
    q = ",".join("?" * len(ids))
    ents = {r["account_id"]: r for r in conn.execute(
        f"SELECT * FROM entities WHERE is_deleted=0 AND account_id IN ({q})",
        ids)}
    details, tot_cash, tot_gold = [], 0.0, 0.0
    for a in conn.execute(
            f"SELECT id, code, name, is_postable, COALESCE(is_active,1) act"
            f" FROM accounts WHERE id IN ({q}) AND id<>? ORDER BY code",
            ids + [root_id]):
        e = ents.get(a["id"])
        if not a["is_postable"] and e is None:
            continue                     # مجموعةٌ فرعية: فروعها في الجدول
        g, c = account_balance(conn, a["id"])
        if not a["act"] and e is None and abs(g) < 0.0005 and abs(c) < 0.005:
            continue                     # 5.12.82: حسابٌ مجمَّدٌ فارغ
        name = e["name"] if e is not None else a["name"]
        details.append({"id": e["id"] if e is not None else None,
                        "name": name,
                        "phone": e["phone"] if e is not None else "",
                        "gold": g, "cash": c, "cap_gold": 0.0,
                        "cap_cash": 0.0, "account_id": a["id"],
                        "code": a["code"]})
        tot_cash = round(tot_cash + c, 2)
        tot_gold = round(tot_gold + g, 3)
    details.sort(key=lambda d: normalize_name(d["name"]))
    return ({"count": len(details), "total_cash": tot_cash,
             "total_gold": tot_gold, "label": label}, details)


def group_tree(conn):
    """5.11.19: كل الحسابات الرئيسية (المجموعات) في الدليل — بأرصدتها
    المجمّعة وعدد حسابات الحركة تحتها، للاختيار في الأستاذ المساعد.
    [{id, code, name, parent_id, gold, cash, n}] بترتيب الكود."""
    accs = {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, code, name, parent_id, is_postable FROM accounts"
        " WHERE is_active=1 ORDER BY code")}
    bal = {r["a"]: (r["g"] or 0.0, r["c"] or 0.0) for r in conn.execute(
        "SELECT l.account_id a, SUM(l.gold_debit-l.gold_credit) g,"
        " SUM(l.cash_debit-l.cash_credit) c FROM journal_lines l JOIN"
        " journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
        " GROUP BY l.account_id")}
    has_kids = {a["parent_id"] for a in accs.values() if a["parent_id"]}
    agg = {i: [0.0, 0.0, 0] for i in accs}
    for i, a in accs.items():
        g, c = bal.get(i, (0.0, 0.0))
        cur, guard = i, 0
        while cur in accs and guard < 40:
            x = agg[cur]
            x[0] += g
            x[1] += c
            if a["is_postable"] and cur != i:
                x[2] += 1
            cur = accs[cur]["parent_id"]
            guard += 1
    out = []
    for i, a in accs.items():
        if i not in has_kids:
            continue
        g, c, n = agg[i]
        out.append({"id": i, "code": a["code"], "name": a["name"],
                    "parent_id": a["parent_id"], "gold": round(g, 3),
                    "cash": round(c, 2), "n": n})
    return out


def account_path(conn, account_id):
    """[(id, code, name)] من الجذر حتى الحساب — لمسار الأستاذ المساعد."""
    out, cur, guard = [], account_id, 0
    while cur and guard < 40:
        r = conn.execute("SELECT id, code, name, parent_id FROM accounts"
                         " WHERE id=?", (cur,)).fetchone()
        if r is None:
            break
        out.append((r["id"], r["code"], r["name"]))
        cur, guard = r["parent_id"], guard + 1
    return list(reversed(out))


def branch_ledger(conn, root_id, label=""):
    """5.11.19: الأستاذ المساعد «بالفروع» — الأبناء المباشرون للحساب الرئيسي:
    الفرعُ (مجموعة) برصيده المجمّع وعدد حساباته، وحساب الحركة برصيده.
    مجموعه = رصيد الحساب الرئيسي نفسه. يُفتح الفرع فيظهر ما تحته."""
    from models.accounts import subtree_ids
    details, tot_c, tot_g = [], 0.0, 0.0
    for k in conn.execute("SELECT id, code, name, is_postable FROM accounts"
                          " WHERE parent_id=? ORDER BY code", (root_id,)):
        ids = subtree_ids(conn, k["id"])
        q = ",".join("?" * len(ids))
        r = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) g,"
            " COALESCE(SUM(l.cash_debit-l.cash_credit),0) c FROM journal_lines"
            " l JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            f" WHERE l.account_id IN ({q})", ids).fetchone()
        g, c = round(r["g"] or 0, 3), round(r["c"] or 0, 2)
        group = (not k["is_postable"]) or len(ids) > 1
        e = None if group else conn.execute(
            "SELECT id, name, phone FROM entities WHERE account_id=? AND"
            " is_deleted=0", (k["id"],)).fetchone()
        n = 0
        if group:
            n = conn.execute(f"SELECT COUNT(*) FROM accounts WHERE id IN ({q})"
                             " AND is_postable=1", ids).fetchone()[0]
        details.append({
            "id": e["id"] if e else None,
            "name": (("📁 " + k["name"]) if group else
                     (e["name"] if e else k["name"])),
            "phone": (f"{n} حساباً" if group else (e["phone"] if e else "")),
            "gold": g, "cash": c, "cap_gold": 0.0, "cap_cash": 0.0,
            "account_id": k["id"], "code": k["code"], "branch": group})
        tot_c, tot_g = round(tot_c + c, 2), round(tot_g + g, 3)
    return ({"count": len(details), "total_cash": tot_c, "total_gold": tot_g,
             "label": label}, details)


# ══ 5.12.7: الشركاء والموظفون والعمال من الشجرة أيضاً ══
# كانوا يُقرؤون من سجلّ الجهات (نوع الجهة) لا من الدليل: فحساب شريكٍ أُنشئ
# في الدليل مباشرةً لا يظهر، وحسابٌ نُقل إلى «حقوق الشركاء» أو منها لا
# يتبع مكانه الجديد. الآن **مكان الحساب في الدليل هو الحَكَم** كما في
# العملاء والموردين: كل حساب حركةٍ تحت جذور الفئة يظهر فيها، وما خرج منها
# يظهر حيث نُقل. ولكلٍّ حسابان (جارٍ ورأس مال · سلف ومستحقات) يُجمعان في
# سطرٍ واحد بالجهة — أو بالاسم لحسابٍ أُنشئ في الدليل بلا جهة.
PARTNER_GROUP = "3100"              # حقوق الشركاء: رأس المال والجاري تحته
DUAL_TYPES = ("partner", "employee", "worker")
# عنوانا حسابيهما في الجدول والطباعة ورابط المدير (5.12.96)
DUAL_LABELS = {"partner": ("جاري", "رأس المال"),
               "employee": ("سلف", "مستحقات"),
               "worker": ("سلف", "مستحقات")}
_ADVANCES = {"1950": "employee", "1970": "worker"}   # السلف: أين يقع الحساب
_NAME_PREFIXES = ("جاري الشريك:", "رأس مال الشريك:", "مستحقات الموظف:",
                  "مستحقات العامل:", "جاري الشريك", "رأس مال الشريك",
                  "جاري الشركاء", "رأس مال الشركاء", "رأس المال", "رأس مال",
                  "جاري", "مستحقات", "شريك:", "الشريك", "موظف:", "عامل:",
                  "عميل:", "مورد:", "أخرى:")


def _bare_name(name):
    """اسم الشخص بلا وصف الحساب («جاري الشريك: أحمد» ← «أحمد») — به يُجمع
    حسابا شريكٍ أُنشئا في الدليل بلا جهة."""
    n = str(name or "").strip()
    for p in _NAME_PREFIXES:
        if n.startswith(p):
            n = n[len(p):].strip(" :-—–")
            break
    return n


def _dual_roots(conn, cat):
    """(جذور الفئة في الدليل، معرّفات حسابها الثاني، {الجذر: فئة السلف})."""
    from models.accounts import subtree_ids

    def _id(code):
        r = conn.execute("SELECT id, parent_id FROM accounts WHERE code=?",
                         (code,)).fetchone()
        return r
    if cat == "partner":
        g, cap, cur = (_id(PARTNER_GROUP), _id(PARTNER_CAPITAL_PARENT),
                       _id(PARTNER_CURRENT_PARENT))
        if g is not None and cap is not None and cur is not None and \
                cap["parent_id"] == g["id"] == cur["parent_id"]:
            roots = [g["id"]]
        else:
            roots = [r["id"] for r in (cap, cur) if r is not None]
        second = set(subtree_ids(conn, cap["id"])) if cap is not None else set()
        return roots, second, {}
    acc_code = (EMPLOYEE_ACCRUED_PARENT if cat == "employee"
                else WORKER_ACCRUED_PARENT)
    acc = _id(acc_code)
    adv = {}
    for code, kind in _ADVANCES.items():
        r = _id(code)
        if r is not None:
            adv[r["id"]] = kind
    roots = list(adv) + ([acc["id"]] if acc is not None else [])
    second = set(subtree_ids(conn, acc["id"])) if acc is not None else set()
    return roots, second, adv


def _dual_ledger(conn, cat):
    """أستاذ الشركاء/الموظفين/العمال من الدليل — سطرٌ لكل شخص بحسابيه."""
    from models.accounts import subtree_ids
    roots, second, adv = _dual_roots(conn, cat)
    owner = {}                       # الحساب ← جذره (لتمييز سلف الموظف/العامل)
    for r in roots:
        for i in subtree_ids(conn, r):
            owner.setdefault(i, r)
    ids = list(owner)
    label = TYPE_LABELS.get(cat, "")
    if not ids:
        return ({"count": 0, "total_cash": 0.0, "total_gold": 0.0,
                 "label": label}, [])
    q = ",".join("?" * len(ids))
    accs = [dict(r) for r in conn.execute(
        f"SELECT id, code, name, parent_id, is_postable,"
        f" COALESCE(is_active,1) is_active FROM accounts"
        f" WHERE id IN ({q}) ORDER BY code", ids)]
    parents = {a["parent_id"] for a in accs}
    links = {}
    for e in conn.execute(
            f"SELECT * FROM entities WHERE is_deleted=0 AND (account_id IN"
            f" ({q}) OR capital_account_id IN ({q}))", ids + ids):
        for k in ("account_id", "capital_account_id"):
            if e[k] in owner:
                links[e[k]] = e
    rows, order = {}, []
    tot_c = tot_g = 0.0
    for a in accs:
        e = links.get(a["id"])
        if not a["is_postable"]:
            continue                 # مجموعةٌ: حساباتها هي الأسطر
        g, c = account_balance(conn, a["id"])
        if not a["is_active"] and abs(g) < 0.0005 and abs(c) < 0.005:
            continue                 # 5.12.82: مجمَّدٌ فارغ (مستحقات من نُقل)
        if a["id"] in parents or a["id"] in roots:
            # حسابٌ رقابي يقبل الترحيل: يظهر إن رُحِّل عليه هو نفسه
            if abs(g) < 0.0005 and abs(c) < 0.005:
                continue
        if a["id"] in second:
            pass                     # المستحقات/رأس المال: مكانها يكفي
        elif owner.get(a["id"]) in adv:
            # السلف (1950 · 1970): لمن كان الحساب لجهةٍ موظفاً أو عاملاً،
            # وإلا فبمكانه
            kind = (e["entity_type"] if e is not None and e["entity_type"]
                    in ("employee", "worker") else adv[owner[a["id"]]])
            if kind != cat:
                continue
        if e is not None:
            key = ("e", e["id"])
            name = e["name"]
        else:
            name = _bare_name(a["name"]) or a["name"]
            key = ("n", normalize_name(name))
        d = rows.get(key)
        if d is None:
            d = rows[key] = {
                "id": e["id"] if e is not None else None, "name": name,
                "phone": (e["phone"] if e is not None else "") or "",
                "gold": 0.0, "cash": 0.0, "cap_gold": 0.0, "cap_cash": 0.0,
                "account_id": None, "code": a["code"], "cap_account_id": None,
                # (5.12.22) كل الحسابات التي جُمع منها السطر (الجاري · السلف
                # · المستحقات · رأس المال) — تصفير كسوره يشملها كلها
                "account_ids": []}
            order.append(key)
        d["account_ids"].append(a["id"])
        if a["id"] in second:
            d["cap_gold"] = round(d["cap_gold"] + g, 3)
            d["cap_cash"] = round(d["cap_cash"] + c, 2)
            d["cap_account_id"] = d["cap_account_id"] or a["id"]
        else:
            d["gold"] = round(d["gold"] + g, 3)
            d["cash"] = round(d["cash"] + c, 2)
            if d["account_id"] is None:
                d["account_id"], d["code"] = a["id"], a["code"]
        tot_c, tot_g = round(tot_c + c, 2), round(tot_g + g, 3)
    details = []
    for k in order:
        d = rows[k]
        if d["account_id"] is None:          # رأس مالٍ/مستحقاتٌ وحدها
            d["account_id"] = d["cap_account_id"]
        details.append(d)
    details.sort(key=lambda d: normalize_name(d["name"]))
    return ({"count": len(details), "total_cash": tot_c, "total_gold": tot_g,
             "label": label}, details)


def subledger_key(conn, account_id):
    """5.12.7: مفتاح الأستاذ المساعد لحسابٍ له حساباتٌ فرعية — أو None.

    من لوحة التحكم: النقر على «إجمالي العملاء» يفتح أرصدة العملاء، وعلى
    «جاري الشركاء» أرصدة الشركاء، وعلى أي حسابٍ رئيسي آخر (شركةٌ بفروعها
    مثلاً) أرصدةَ حساباته الفرعية. وحساب الحركة بلا فروع: None (كشفه)."""
    r = conn.execute("SELECT id, code FROM accounts WHERE id=?",
                     (account_id,)).fetchone()
    if r is None:
        return None
    code = str(r["code"])
    fixed = {PARENT_CODE["customer"]: "customer",
             PARENT_CODE["supplier"]: "supplier",
             PARENT_CODE["other"]: "other",
             PARENT_CODE["employee"]: "employee", EMPLOYEE_ACCRUED_PARENT:
             "employee", "1970": "worker", WORKER_ACCRUED_PARENT: "worker",
             PARTNER_GROUP: "partner", PARTNER_CAPITAL_PARENT: "partner",
             PARTNER_CURRENT_PARENT: "partner"}
    if code in fixed:
        return fixed[code]
    try:
        for key, t in _et.all_types(conn).items():
            if t.get("parent_code") and str(t["parent_code"]) == code:
                return key
    except Exception:
        pass
    # حسابٌ رقابيٌّ معروف يُفتح أستاذه ولو فرغ؛ وغيره إن كانت تحته حسابات
    kids = conn.execute("SELECT COUNT(*) FROM accounts WHERE parent_id=?",
                        (r["id"],)).fetchone()[0]
    return f"{GROUP_PREFIX}{r['id']}" if kids else None


def subledger_summary(conn, entity_type):
    """أرصدة الأستاذ المساعد لفئة كاملة (حساب مراقبة تجميعي):
    يعيد (ملخص الفئة، تفاصيل كل جهة).

    5.11.15: العملاء والموردون والجهات الأخرى وكل نوعٍ أنشأه المستخدم (وأي
    مجموعةٍ في الدليل) تُقرأ من **الشجرة** — فروع حسابها الرقابي — لا من
    نوع الجهة: فحسابٌ نُقل في الدليل يخرج من أستاذه القديم ويدخل الجديد،
    ومجموع الأستاذ = رصيد الحساب الرقابي في الدليل ولوحة التحكم."""
    root = ledger_root(conn, entity_type)
    if root is not None:
        label = TYPE_LABELS.get(entity_type, "")
        if str(entity_type).startswith(GROUP_PREFIX):
            r = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                             (root,)).fetchone()
            label = f"{r['code']} — {r['name']}" if r else ""
        return _tree_ledger(conn, root, label)
    if entity_type in DUAL_TYPES:
        return _dual_ledger(conn, entity_type)
    rows = list_entities(conn, (entity_type,))
    details, tot_cash, tot_gold = [], 0.0, 0.0
    for r in rows:
        g, c = account_balance(conn, r["account_id"])
        cap_g = cap_c = 0.0
        if r["capital_account_id"]:
            cap_g, cap_c = account_balance(conn, r["capital_account_id"])
        details.append({"id": r["id"], "name": r["name"],
                        "phone": r["phone"], "gold": g, "cash": c,
                        "cap_gold": cap_g, "cap_cash": cap_c,
                        "account_id": r["account_id"],
                        "account_ids": [x for x in (r["account_id"],
                                                    r["capital_account_id"])
                                        if x]})
        tot_cash = round(tot_cash + c + cap_c, 2)
        tot_gold = round(tot_gold + g + cap_g, 3)
    return ({"count": len(details), "total_cash": tot_cash,
             "total_gold": tot_gold, "label": TYPE_LABELS.get(entity_type, "")},
            details)


def sequence_parents():
    """حساباتٌ رقابية أبناؤها بتسلسل كودها (1600 ← 1601، 1602…)."""
    return set(dict.values(PARENT_CODE)) | {
        EMPLOYEE_ACCRUED_PARENT, WORKER_ACCRUED_PARENT,
        PARTNER_CAPITAL_PARENT, PARTNER_CURRENT_PARENT}


def _next_child_code(conn, parent_code):
    """أول كود متاح تحت الأب — **مع ضمان عدم تكراره عالمياً**.

    الاعتماد على `MAX` بين الأبناء وحدهم كان يُنتج كوداً مستخدماً تحت
    أب آخر (مثال: أبناء 1950 يصلون إلى 1970 وهو كود «سلف عمال
    التصنيع») فيفشل الإدراج بـ`UNIQUE constraint failed`.

    الآن نبحث عن أول رقم حرّ فعلياً في الشجرة كلها، فلا يتعارض أبداً
    مهما كثرت الجهات.

    5.12.114: «آخر ابن» من تسلسل الأب نفسه — حسابٌ نُقل إليه بكوده القديم
    (أو فرعٌ أُضيف من الدليل بكودٍ أطول) لا يجرّ من بعده إلى تسلسل غيره.
    """
    parent = conn.execute("SELECT id FROM accounts WHERE code=?",
                          (parent_code,)).fetchone()
    if not parent:
        raise ValueError(f"حساب رئيسي غير موجود في الشجرة: {parent_code}")
    used = {r["code"] for r in conn.execute("SELECT code FROM accounts")}
    row = conn.execute(
        "SELECT MAX(CAST(code AS INTEGER)) m FROM accounts WHERE parent_id=?"
        " AND LENGTH(code)=? AND (COALESCE(parent_locked,0)=0"
        " OR SUBSTR(code,1,2)=?) AND code>?",
        (parent["id"], len(parent_code), parent_code[:2],
         parent_code)).fetchone()
    n = int(row["m"] or int(parent_code))
    # نتقدّم حتى أول كود غير مستخدم في الشجرة كلها
    for _ in range(100000):
        n += 1
        if str(n) not in used:
            return str(n), parent["id"]
    raise ValueError("تعذّر إيجاد كود حساب متاح — راجع شجرة الحسابات")


def _former_account(conn, parent_id, name):
    """5.12.128: حسابُ جهةٍ حُذفت بالاسم نفسه في المكان نفسه — تعود إليه من
    تُنشأ من جديد بدل حسابٍ ثانٍ بجواره بالاسم نفسه. ولا يُؤخذ إلا حسابٌ لا
    حركة سارية عليه ولا فروع ولا وسم، وليس لجهةٍ قائمة. يعيد معرّفه أو None."""
    r = conn.execute(
        "SELECT a.id FROM accounts a WHERE a.parent_id=? AND a.name=?"
        " AND COALESCE(a.system_tag,'')=''"
        " AND NOT EXISTS (SELECT 1 FROM accounts k WHERE k.parent_id=a.id)"
        " AND NOT EXISTS (SELECT 1 FROM entities x WHERE x.is_deleted=0"
        "  AND (x.account_id=a.id OR x.capital_account_id=a.id))"
        " AND NOT EXISTS (SELECT 1 FROM journal_lines l JOIN journal_entries"
        "  j ON j.id=l.entry_id WHERE l.account_id=a.id AND j.is_deleted=0)"
        " ORDER BY a.id LIMIT 1", (parent_id, name)).fetchone()
    if not r:
        return None
    conn.execute("UPDATE accounts SET is_active=1, is_postable=1,"
                 " balance_type='both' WHERE id=?", (r["id"],))
    return r["id"]


def _retire_accounts(conn, e):
    """حسابُ الجهة المحذوفة (وحسابها الثاني) يُجمَّد معها: يختفي من دليل
    الحسابات ومن قوائم السندات والبحث. كان يبقى باسمها فيُقبض ويُصرف على
    جهةٍ حُذفت، وإن أُنشئت من جديد ظهر لها حسابان (5.12.128)."""
    from models import coa
    ids = [i for i in (e["account_id"], e["capital_account_id"]) if i]
    kept = coa.system_kept(conn, ids)
    for i in ids:
        if i in kept or coa.has_movement(conn, i) \
                or coa.child_count(conn, i):
            continue
        if conn.execute("SELECT 1 FROM entities WHERE is_deleted=0 AND"
                        " (account_id=? OR capital_account_id=?) LIMIT 1",
                        (i, i)).fetchone():
            continue
        conn.execute("UPDATE accounts SET is_active=0 WHERE id=?", (i,))


def revive_for_entry(conn, entry_id):
    """مستندٌ محذوف استُعيد: صاحبُه إن كان حُذف بعده يعود معه، وحسابُه
    المجمَّد يعود نشطاً — فلا رصيدٌ على حسابٍ مخفيّ بلا جهة (5.12.128)."""
    for a in conn.execute(
            "SELECT DISTINCT a.id FROM journal_lines l JOIN accounts a ON"
            " a.id=l.account_id WHERE l.entry_id=? AND a.is_active=0",
            (entry_id,)).fetchall():
        conn.execute("UPDATE accounts SET is_active=1 WHERE id=?", (a["id"],))
        e = conn.execute(
            "SELECT * FROM entities WHERE is_deleted=1 AND (account_id=? OR"
            " capital_account_id=?) ORDER BY id DESC LIMIT 1",
            (a["id"], a["id"])).fetchone()
        if not e or name_exists(conn, e["name"], e["entity_type"]) \
                or conn.execute("SELECT 1 FROM entities WHERE is_deleted=0"
                                " AND (account_id=? OR capital_account_id=?)",
                                (a["id"], a["id"])).fetchone():
            continue
        conn.execute("UPDATE entities SET is_deleted=0 WHERE id=?",
                     (e["id"],))
        conn.execute("UPDATE accounts SET is_active=1 WHERE id IN (?,?)",
                     (e["account_id"], e["capital_account_id"]))
        if e["employee_id"]:
            conn.execute("UPDATE employees SET is_deleted=0 WHERE id=?",
                         (e["employee_id"],))


def _create_sub_account(conn, parent_code, name, acc_type):
    """حساب الجهة تحت مجموعتها — يقبل الذهب والنقد كغيره (5.12.106)."""
    code, parent_id = _next_child_code(conn, parent_code)
    back = _former_account(conn, parent_id, name)
    if back:
        return back
    nature = "credit" if acc_type in ("liability", "equity", "revenue") else "debit"
    cur = conn.execute(
        "INSERT INTO accounts(code,name,type,parent_id,is_postable,nature,"
        "balance_type) VALUES(?,?,?,?,1,?,'both')",
        (code, name, acc_type, parent_id, nature))
    return cur.lastrowid


def _post_opening(conn, entity_name, account_id, open_cash, open_gold,
                  opening_date, username, label="رصيد افتتاحي"):
    """قيد الرصيد الافتتاحي مقابل حساب الأرصدة الافتتاحية للتسوية.
    الموجب = مدين (على الجهة)، السالب = دائن (لها)."""
    if not open_cash and not open_gold:
        return None
    susp = acc_id(conn, OPENING_SUSPENSE)
    ent_line, susp_line = {"account_id": account_id}, {"account_id": susp}
    if open_cash > 0:
        ent_line["cash_debit"] = open_cash
        susp_line["cash_credit"] = open_cash
    elif open_cash < 0:
        ent_line["cash_credit"] = abs(open_cash)
        susp_line["cash_debit"] = abs(open_cash)
    if open_gold > 0:
        ent_line["gold_debit"] = open_gold
        susp_line["gold_credit"] = open_gold
    elif open_gold < 0:
        ent_line["gold_credit"] = abs(open_gold)
        susp_line["gold_debit"] = abs(open_gold)
    ent_line["line_desc"] = f"{label} — {entity_name}"
    return post_entry(conn, opening_date, f"{label} — {entity_name}",
                      [ent_line, susp_line], source_table="entities",
                      username=username)


def add_entity(conn, name, entity_type, phone="", vat_number="", username=None,
               address="", open_cash=0.0, open_gold=0.0,
               opening_date=None, share_percent=0.0, job_title="",
               basic_salary=0.0, group_id=None):
    """يضيف جهة تعامل وينشئ حسابها الفرعي آلياً + قيد رصيدها الافتتاحي.

    عميل  → فرع تحت 1600 (رصيدا ذهب ونقد)
    مورد  → فرع تحت 2300 (الرقم الضريبي إلزامي لدعم الفوترة الإلكترونية)
    شريك  → فرعان: رأس مال تحت 3110 (يستقبل رأس المال التأسيسي) وجارٍ
             تحت 3120 (المسحوبات والتوزيعات والمعاملات اليومية)
    موظف  → حسابان: سلف تحت 1950 «سلف الموظفين» (أصل)، ومستحقات تحت
             2200 «مستحقات الموظفين» (خصم) يستقبل قيد الاستحقاق الشهري
             ويُقفل بسند صرف الراتب
    أخرى  → فرع تحت 1650 «إجمالي الجهات الأخرى» ضمن الأصول المتداولة
             (مدينون آخرون) برصيدي ذهب ونقد وكشف حساب مفصّل
    """
    name = name.strip()
    if not name:
        raise ValueError("أدخل اسم الجهة")
    custom = _et.get(entity_type)
    if entity_type not in BUILTIN_TYPES and custom is None:
        raise ValueError("نوع الجهة غير صحيح")
    if entity_type == "supplier" and not vat_number.strip():
        raise ValueError("الرقم الضريبي إلزامي للموردين (لدعم الفوترة "
                         "الإلكترونية ZATCA)")
    if entity_type in ("employee", "worker"):
        label = "الموظف" if entity_type == "employee" else "العامل"
        if basic_salary <= 0:
            raise ValueError(f"أدخل الراتب الأساسي {'لل' + label[2:]}")
    if entity_type == "partner" and not 0 <= share_percent <= 100:
        raise ValueError("نسبة الحصة يجب أن تكون بين 0 و100")
    dup = name_exists(conn, name, entity_type)
    if dup:
        raise ValueError(
            f"يوجد {TYPE_LABELS[entity_type]} مسجَّل بنفس الاسم: «{dup['name']}»"
            " — اختره من القائمة بدل إنشاء حساب مكرر")

    opening_date = opening_date or "2000-01-01"
    capital_account_id = employee_id = None

    if entity_type == "partner":
        account_id = _create_sub_account(
            conn, PARTNER_CURRENT_PARENT, f"جاري الشريك: {name}", "equity")
        capital_account_id = _create_sub_account(
            conn, PARTNER_CAPITAL_PARENT, f"رأس مال الشريك: {name}", "equity")
    elif entity_type == "employee":
        # حساب السلف (أصل) + حساب المستحقات (خصم) — كل منهما مستقل
        account_id = _create_sub_account(
            conn, PARENT_CODE["employee"], PREFIX["employee"] + name,
            "asset")
        capital_account_id = _create_sub_account(
            conn, EMPLOYEE_ACCRUED_PARENT, f"مستحقات الموظف: {name}",
            "liability")
    elif entity_type == "worker":
        # العامل: حسابه الشخصي (سلف) + مستحقاته تحت 2250، مستقلان
        # تماماً عن حسابات الموظفين فلا يختلط قسم التصنيع بالإدارة.
        account_id = _create_sub_account(
            conn, PARENT_CODE["employee"], PREFIX["worker"] + name,
            "asset")
        capital_account_id = _create_sub_account(
            conn, WORKER_ACCRUED_PARENT, f"مستحقات العامل: {name}",
            "liability")
    elif custom is not None:
        # 5.8.4: نوعٌ أنشأه المستخدم — حسابٌ تحت حسابه الرقابي بكودٍ من كوده
        from models import coa
        par = conn.execute("SELECT id, account_level FROM accounts WHERE id=?",
                           (custom["account_id"],)).fetchone()
        if not par:
            raise ValueError(f"حساب النوع «{custom['plural']}» غير موجود"
                             " في الشجرة")
        account_id = _former_account(
            conn, par["id"], custom["prefix"] + name) or conn.execute(
            "INSERT INTO accounts(code,name,type,parent_id,is_postable,"
            "nature,balance_type,account_level) VALUES(?,?,?,?,1,?,'both',?)",
            (coa.next_child_code(conn, par["id"]), custom["prefix"] + name,
             custom["side"], par["id"],
             "debit" if custom["side"] == "asset" else "credit",
             (par["account_level"] or 1) + 1)
        ).lastrowid
    else:
        if group_id and entity_type in ("customer", "other"):
            # 4.79: عميلٌ (أو جهة) يُنشأ داخل مجموعته — «عملاء الرميزان»
            # مثلاً — بكودٍ من كودها (1601 ← 160101)
            from models import coa, party_groups
            gid = party_groups._check_group(conn, group_id, entity_type)
            atype = ACC_TYPE[entity_type]
            lvl = (coa.get_account(conn, gid)["account_level"] or 1) + 1
            account_id = _former_account(
                conn, gid, PREFIX[entity_type] + name) or conn.execute(
                "INSERT INTO accounts(code,name,type,parent_id,is_postable,"
                "nature,balance_type,account_level) VALUES(?,?,?,?,1,?,'both',?)",
                (coa.next_child_code(conn, gid), PREFIX[entity_type] + name,
                 atype, gid, "debit", lvl)).lastrowid
        else:
            account_id = _create_sub_account(
                conn, PARENT_CODE[entity_type], PREFIX[entity_type] + name,
                ACC_TYPE[entity_type])

    if entity_type in ("employee", "worker"):
        # كلاهما يُسجَّل في `employees` لتوحيد منطق الرواتب، ويُميَّز
        # بعمود `staff_kind` فتفصل شاشة التصنيع العمال عن الموظفين.
        cur = conn.execute(
            "INSERT INTO employees(name,basic_salary,staff_kind,created_by)"
            " VALUES(?,?,?,?)",
            (name, basic_salary, entity_type, username))
        employee_id = cur.lastrowid

    # الرصيد الافتتاحي: للشريك يُقيَّد رأس المال التأسيسي على حساب رأس
    # المال (دائن بطبيعته)، ولبقية الجهات على حسابها الأساسي.
    if entity_type == "partner":
        opening_entry_id = _post_opening(
            conn, name, capital_account_id, -abs(open_cash), -abs(open_gold),
            opening_date, username, "رأس المال التأسيسي")
    else:
        opening_entry_id = _post_opening(
            conn, name, account_id, open_cash, open_gold, opening_date, username)

    cur = conn.execute(
        "INSERT INTO entities(name,phone,vat_number,address,entity_type,"
        "account_id,capital_account_id,share_percent,job_title,basic_salary,"
        "employee_id,opening_entry_id,created_by)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (name, phone.strip(), vat_number.strip(), address.strip(), entity_type,
         account_id, capital_account_id, share_percent, job_title.strip(),
         basic_salary, employee_id, opening_entry_id, username))
    ent_id = cur.lastrowid
    if opening_entry_id:
        conn.execute("UPDATE journal_entries SET source_id=? WHERE id=?",
                     (ent_id, opening_entry_id))
    log_action(conn, username, "create", "entities", ent_id,
              f"{TYPE_LABELS[entity_type]}: {name}")
    return ent_id


# ══════════════════════════════════════════════════════════════════
#  حدّ الائتمان
# ------------------------------------------------------------------
#  سقفٌ لِما يُسلَّم للجهة قبل أن تسدّد — يُفحص لحظة الترحيل في
#  `services.credit_guard`. **صفرٌ يعني بلا حدّ**، لا حدّاً صفرياً:
#  فالجهات القائمة تبقى بلا سقف حتى يضعه المستخدم صراحةً.
#  الوزن يُخزَّن بمكافئ عيار 18 كسائر أوزان النظام.
# ══════════════════════════════════════════════════════════════════

def set_credit_limit(conn, entity_id, limit_cash=0.0, limit_gold=0.0,
                     username=None):
    """يضبط سقفَي الجهة النقدي والوزني ويوثّق التغيير في التدقيق."""
    e = get_entity(conn, entity_id)
    if not e:
        raise ValueError("الجهة غير موجودة")
    c = round(float(limit_cash or 0), 2)
    g = round(float(limit_gold or 0), 3)
    if c < 0 or g < 0:
        raise ValueError("حدّ الائتمان لا يكون سالباً — الصفر يعني بلا حدّ")
    conn.execute("UPDATE entities SET credit_limit=?, credit_limit_gold=?"
                 " WHERE id=?", (c, g, entity_id))
    try:
        from services.audit import log_action
        log_action(conn, username, "update", "entities", entity_id,
                   f"حدّ الائتمان: نقد {c} · وزن {g}")
    except Exception:
        pass
    return c, g


def credit_limit(conn, entity_id):
    """(السقف النقدي، السقف الوزني) للجهة — وصفران إن لم يُحدَّد."""
    try:
        r = conn.execute(
            "SELECT COALESCE(credit_limit,0) c,"
            " COALESCE(credit_limit_gold,0) g FROM entities WHERE id=?",
            (entity_id,)).fetchone()
    except Exception:
        return 0.0, 0.0          # قاعدة قبل الترقية
    if not r:
        return 0.0, 0.0
    return round(float(r["c"] or 0), 2), round(float(r["g"] or 0), 3)


# ══════════════════════════════════════════════════════════════════
#  الأجرة المتفق عليها مع الجهة
# ──────────────────────────────────────────────────────────────────
#  **صفرٌ يعني بلا اتفاق** لا اتفاقاً بصفر — كسقف الائتمان تماماً.
#  والاتفاق يُحفظ بتاريخه في `wage_agreements`، فكل فاتورةٍ تُقاس
#  باتفاقها **يوم صدورها** لا بالاتفاق النافذ اليوم. لولا ذلك لصارت
#  كلُّ فاتورةٍ سبقت آخر تعديلٍ «انحرافاً»، فيمتلئ تقرير الانحرافات
#  بما ليس بخطأ ويُهمَل — وتقريرٌ يُهمَل كأنه لم يُكتب.
# ══════════════════════════════════════════════════════════════════

def set_agreed_wage(conn, entity_id, wage, from_date=None, note="",
                    username=None):
    """يضبط أجرة الجرام المتفق عليها ويحفظ الاتفاق بتاريخه."""
    import datetime as _dt
    e = get_entity(conn, entity_id)
    if not e:
        raise ValueError("الجهة غير موجودة")
    w = round(float(wage or 0), 2)
    if w < 0:
        raise ValueError("الأجرة لا تكون سالبة — الصفر يعني بلا اتفاق")
    d = str(from_date or _dt.date.today().isoformat())[:10]
    conn.execute("UPDATE entities SET agreed_wage=? WHERE id=?",
                 (w, entity_id))
    conn.execute(
        "INSERT INTO wage_agreements(entity_id,wage,from_date,note,"
        "created_by) VALUES(?,?,?,?,?)",
        (entity_id, w, d, (note or "").strip(), username))
    try:
        from services.audit import log_action
        log_action(conn, username, "update", "entities", entity_id,
                   f"الأجرة المتفق عليها: {w} من {d}")
    except Exception:
        pass
    return w


def agreed_wage(conn, entity_id):
    """الأجرة النافذة الآن — وصفرٌ إن لم يوجد اتفاق."""
    try:
        r = conn.execute(
            "SELECT COALESCE(agreed_wage,0) w FROM entities WHERE id=?",
            (entity_id,)).fetchone()
    except Exception:
        return 0.0                       # قاعدة قبل الترقية
    return round(float(r["w"] or 0), 2) if r else 0.0


def agreed_wage_on(conn, entity_id, on_date):
    """الأجرة التي كانت نافذةً في تاريخٍ بعينه.

    آخرُ اتفاقٍ تاريخُه **لا يتجاوز** ذلك اليوم. فإن لم يسبقه اتفاقٌ
    (فاتورةٌ أقدم من أول اتفاق) فلا مرجعَ لها ولا انحراف — تُعاد
    `None` صراحةً تمييزاً لها عن الصفر الذي يعني «بلا اتفاق».
    """
    try:
        r = conn.execute(
            "SELECT wage FROM wage_agreements"
            " WHERE entity_id=? AND from_date<=?"
            " ORDER BY from_date DESC, id DESC LIMIT 1",
            (entity_id, str(on_date)[:10])).fetchone()
    except Exception:
        return None
    return round(float(r["wage"]), 2) if r else None


def wage_history(conn, entity_id):
    """سجلّ اتفاقات الجهة — الأحدث أولاً."""
    try:
        return conn.execute(
            "SELECT wage, from_date, note, created_by, created_at"
            " FROM wage_agreements WHERE entity_id=?"
            " ORDER BY from_date DESC, id DESC", (entity_id,)).fetchall()
    except Exception:
        return []


def add_customer(conn, name, phone="", vat_number="", username=None) -> int:
    """اسم متوافق مع الإصدارات السابقة (إضافة سريعة لعميل)."""
    return add_entity(conn, name, "customer", phone, vat_number, username)


def list_entities(conn, types=None):
    q = "SELECT e.* FROM entities e WHERE e.is_deleted=0"
    params = []
    if types:
        q += " AND e.entity_type IN (%s)" % ",".join("?" * len(types))
        params.extend(types)
    q += " ORDER BY (e.entity_type='internal') DESC, e.entity_type, e.name"
    return conn.execute(q, params).fetchall()


def list_customers(conn):
    """للشاشات التجارية: **كل الجهات المسجّلة بلا استثناء**.

    استبعاد الموظفين والعمال كان يمنع حالة واقعية: موظف بالإدارة يأخذ
    طقماً فيُسجَّل على حسابه الشخصي — وهي عملية سليمة محاسبياً (مدين
    الموظف / دائن الذهب المشغول) تُسدَّد لاحقاً من راتبه أو نقداً.

    فمنعها يدفع المستخدم لتسجيلها على عميل وهمي — وهو تشويه للدفاتر
    أسوأ من السماح بها.
    """
    return list_entities(conn, ("customer", "supplier", "partner",
                                "employee", "worker", "other", "internal")
                         + _et.codes(conn))


def get_entity(conn, entity_id):
    return conn.execute("SELECT * FROM entities WHERE id=?", (entity_id,)).fetchone()


def get_customer(conn, entity_id):
    return get_entity(conn, entity_id)


def balances(conn, entity_id):
    e = get_entity(conn, entity_id)
    if not e:
        raise ValueError("الجهة غير موجودة")
    return account_balance(conn, e["account_id"])


def capital_balance(conn, entity_id):
    e = get_entity(conn, entity_id)
    if not e or not e["capital_account_id"]:
        return (0.0, 0.0)
    return account_balance(conn, e["capital_account_id"])


def partners_share_total(conn):
    r = conn.execute(
        "SELECT COALESCE(SUM(share_percent),0) v FROM entities"
        " WHERE entity_type='partner' AND is_deleted=0").fetchone()
    return round(r["v"], 2)


def can_delete(conn, entity_id) -> bool:
    """يمنع حذف جهة لها رصيد قائم أو حركات (عدا قيد رصيدها الافتتاحي)."""
    e = get_entity(conn, entity_id)
    if not e:
        return False
    accs = [e["account_id"]]
    if e["capital_account_id"]:
        accs.append(e["capital_account_id"])
    for aid in accs:
        used = conn.execute(
            "SELECT 1 FROM journal_lines l JOIN journal_entries j"
            " ON j.id=l.entry_id WHERE l.account_id=? AND j.is_deleted=0"
            " AND j.id IS NOT ? LIMIT 1",
            (aid, e["opening_entry_id"])).fetchone()
        if used:
            return False
    return True


def delete_entity(conn, entity_id, username) -> None:
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "حذف الجهات")
    if not can_delete(conn, entity_id):
        raise ValueError("لا يمكن حذف جهة لها حركات أو رصيد قائم")
    e = get_entity(conn, entity_id)
    if e["opening_entry_id"]:
        conn.execute("UPDATE journal_entries SET is_deleted=1 WHERE id=?",
                     (e["opening_entry_id"],))
    if e["employee_id"]:
        conn.execute("UPDATE employees SET is_deleted=1 WHERE id=?",
                     (e["employee_id"],))
    conn.execute("UPDATE entities SET is_deleted=1 WHERE id=?", (entity_id,))
    _retire_accounts(conn, e)
    log_action(conn, username, "soft_delete", "entities", entity_id, "")


INTERNAL_COUNTERPARTIES = [
    ("خزينة التصنيع (تحويل داخلي / إعادة تشغيل)", "1100"),
]


def ensure_internal_counterparties(conn, username=None) -> None:
    """أطراف التحويل الداخلي — تشير لحساب قائم فعلاً (آمنة للتكرار)."""
    for name, code in INTERNAL_COUNTERPARTIES:
        acc = conn.execute("SELECT id FROM accounts WHERE code=?", (code,)).fetchone()
        if not acc:
            continue
        # يفحص الوجود بما فيه المحذوف: إعادة إنشاء حساب داخلي
        # مرتبط بحساب قائم تُنتج تكراراً في الشجرة.
        if conn.execute(
                "SELECT 1 FROM entities WHERE entity_type='internal'"
                " AND account_id=?", (acc["id"],)).fetchone():
            continue
        conn.execute(
            "INSERT INTO entities(name,entity_type,account_id,is_internal,created_by)"
            " VALUES(?,'internal',?,1,?)", (name, acc["id"], username))


def accrued_account_id(conn, entity_row):
    """حساب مستحقات الموظف (الطرف الدائن لقيد الاستحقاق)."""
    return entity_row["capital_account_id"] if entity_row else None


def ensure_employee_accrual_accounts(conn, username="system"):
    """يستكمل حساب المستحقات للموظفين المُكوَّدين قبل هذه النسخة، دون
    المساس بأي رصيد قائم — الحساب يُنشأ فارغاً ويستقبل الاستحقاق التالي."""
    rows = conn.execute(
        "SELECT * FROM entities WHERE entity_type='employee' AND is_deleted=0"
        " AND (capital_account_id IS NULL OR capital_account_id=0)").fetchall()
    made = 0
    for r in rows:
        acc = _create_sub_account(
            conn, EMPLOYEE_ACCRUED_PARENT, f"مستحقات الموظف: {r['name']}",
            "liability")
        conn.execute("UPDATE entities SET capital_account_id=? WHERE id=?",
                     (acc, r["id"]))
        made += 1
    return made


# ══════════════════════════════════════════════════════════════════
#  تعديل الجهة ونقل نوعها (4.45)
# ══════════════════════════════════════════════════════════════════
#
# الجهة بطاقةٌ وحسابٌ في الشجرة. تعديل بياناتها (الاسم والهاتف
# والعنوان والرقم الضريبي…) يمسّ البطاقة، والاسم يتبعه اسم حسابها.
#
# **نقل النوع** إعادةُ تصنيفٍ محاسبي: الحساب نفسه (بمعرّفه وقيوده
# ورصيده) ينتقل تحت المجموعة الرقابية لنوعه الجديد — العميل تحت «إجمالي
# العملاء» (أصول)، والمورد تحت «إجمالي الموردين» (خصوم)، والجهة الأخرى
# تحت «المدينون الآخرون». فيقرأ الميزان الرصيدَ في قسمه الصحيح من الآن
# ولا يُمسّ قيدٌ سابق. والمسموح:
#   • بين الجهات التجارية: عميل ↔ مورد ↔ جهة أخرى — حسابٌ واحد يُنقل.
#   • بين الموظف والعامل: حساب السلف باقٍ، وحساب المستحقات ينتقل بين
#     «مستحقات الموظفين» و«رواتب العمال المستحقة»، ويتبعه المسير.
# وما عداهما (تجاري ↔ موظف/شريك) بنيةٌ مختلفة — الشريك حسابان في حقوق
# الملكية، والموظف بطاقةٌ في المسير بحسابين — فيُنشأ بنوعه ويُحوَّل
# الرصيد إليه بقيد.

TRADE_TYPES = ("customer", "supplier", "other")
STAFF_TYPES = ("employee", "worker")


def trade_types():
    """الأنواع التجارية: العميل والمورد والجهة الأخرى وما أنشأه المستخدم."""
    return TRADE_TYPES + _et.codes()


def allowed_types(entity_type):
    """5.12.82: الجهة التجارية (عميل · مورد · أخرى · نوعٌ أنشأته) تُنقل إلى
    موظفٍ أو عامل والعكس — بإعادة بناء حساباتها (`_to_staff` · `_to_trade`).
    والشريك وحده بنيته مختلفة (حسابان في حقوق الملكية)."""
    if entity_type in trade_types() or entity_type in STAFF_TYPES:
        return tuple(trade_types()) + STAFF_TYPES
    return (entity_type,)


def _under(conn, account_id, code):
    """هل الحساب تحت الحساب ذي الكود `code` (في أي عمقٍ منه)؟"""
    root = conn.execute("SELECT id FROM accounts WHERE code=?",
                        (code,)).fetchone()
    if root is None or not account_id:
        return False
    cur, guard = conn.execute("SELECT id, parent_id FROM accounts WHERE id=?",
                              (account_id,)).fetchone(), 0
    while cur is not None and cur["parent_id"] and guard < 40:
        if cur["parent_id"] == root["id"]:
            return True
        cur = conn.execute("SELECT id, parent_id FROM accounts WHERE id=?",
                           (cur["parent_id"],)).fetchone()
        guard += 1
    return False


def _accrued_label(kind, name):
    return ("مستحقات الموظف: " if kind == "employee"
            else "مستحقات العامل: ") + name


def _to_staff(conn, e, new_type, username):
    """جهةٌ تجارية تصير موظفاً أو عاملاً (5.12.82) — بنية `add_entity` نفسها:
    حسابها الشخصي (بقيوده ورصيده) تحت «سلف الموظفين» 1950، وحساب مستحقاتٍ
    تحت 2200 (الموظف) أو 2250 (العامل)، وبطاقة مسيرٍ في `employees`
    فيظهر في شاشة الرواتب. يعيد أكواد ما نُقل إليه."""
    from models import coa
    moved = []
    adv = PARENT_CODE["employee"]
    if not _under(conn, e["account_id"], adv):
        coa.move_account(conn, e["account_id"], acc_id(conn, adv), username,
                         entity_ok=True)
        moved.append(adv)
    _rename_acc(conn, e["account_id"], PREFIX[new_type] + e["name"])
    dest = (EMPLOYEE_ACCRUED_PARENT if new_type == "employee"
            else WORKER_ACCRUED_PARENT)
    cap = e["capital_account_id"]
    if cap and conn.execute("SELECT 1 FROM accounts WHERE id=?",
                            (cap,)).fetchone():
        conn.execute("UPDATE accounts SET is_active=1 WHERE id=?", (cap,))
        if not _under(conn, cap, dest):
            coa.move_account(conn, cap, acc_id(conn, dest), username,
                             entity_ok=True)
        _rename_acc(conn, cap, _accrued_label(new_type, e["name"]))
    else:
        cap = _create_sub_account(conn, dest,
                                  _accrued_label(new_type, e["name"]),
                                  "liability")
    moved.append(dest)
    emp = e["employee_id"]
    if emp and conn.execute("SELECT 1 FROM employees WHERE id=?",
                            (emp,)).fetchone():
        conn.execute("UPDATE employees SET staff_kind=?, is_active=1,"
                     " is_deleted=0, name=? WHERE id=?",
                     (new_type, e["name"], emp))
    else:
        emp = conn.execute(
            "INSERT INTO employees(name,basic_salary,staff_kind,created_by)"
            " VALUES(?,?,?,?)",
            (e["name"], float(e["basic_salary"] or 0), new_type,
             username)).lastrowid
    conn.execute("UPDATE entities SET capital_account_id=?, employee_id=?"
                 " WHERE id=?", (cap, emp, e["id"]))
    return moved


def _to_trade(conn, e, new_type, username):
    """موظفٌ أو عامل يصير جهةً تجارية (5.12.82): حسابه الشخصي بقيوده ورصيده
    تحت مجموعة النوع الجديد، وبطاقة مسيره تُوقَف فلا يظهر في الرواتب.
    ومستحقاتٌ لم تُصرف تمنع النقل — تُصرف أو تُحوَّل أولاً."""
    from models import coa
    cap = e["capital_account_id"]
    if cap:
        g, c = account_balance(conn, cap)
        if abs(c) >= 0.005 or abs(g) >= 0.0005:
            raise ValueError(
                f"لـ«{e['name']}» مستحقاتٌ لم تُصرف ({_nf_f2(abs(c))} ريال"
                + (f" · {_nf_f2(abs(g))} جم" if abs(g) >= 0.0005 else "")
                + ") — اصرفها أو حوّلها بقيد يومية أولاً، ثم انقل نوعه")
    par = acc_id(conn, PARENT_CODE[new_type])
    if not _under(conn, e["account_id"], PARENT_CODE[new_type]):
        coa.move_account(conn, e["account_id"], par, username,
                         entity_ok=True)
    _rename_acc(conn, e["account_id"], PREFIX[new_type] + e["name"])
    if cap:
        # حساب المستحقات صار فارغاً بلا صاحب: يُجمَّد ولا يُحذف (قيوده باقية)
        conn.execute("UPDATE accounts SET is_active=0 WHERE id=?", (cap,))
    if e["employee_id"]:
        conn.execute("UPDATE employees SET is_active=0 WHERE id=?",
                     (e["employee_id"],))
    conn.execute("UPDATE entities SET capital_account_id=NULL,"
                 " employee_id=NULL WHERE id=?", (e["id"],))
    return [PARENT_CODE[new_type]]


def _nf_f2(v):
    from services import numfmt
    return numfmt.f2(float(v or 0))


def _rename_acc(conn, account_id, new_name):
    if account_id:
        conn.execute("UPDATE accounts SET name=? WHERE id=?",
                     (new_name, account_id))


def update_entity(conn, entity_id, username, name=None, phone=None,
                  address=None, vat_number=None, job_title=None,
                  basic_salary=None, share_percent=None, direct_pay=None):
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل الجهات")
    e = get_entity(conn, entity_id)
    if not e or e["is_deleted"]:
        raise ValueError("الجهة غير موجودة")
    if e["entity_type"] == "internal":
        raise ValueError("الحساب الداخلي لا يُعدَّل من هنا")
    t = e["entity_type"]
    name = e["name"] if name is None else name.strip()
    if not name:
        raise ValueError("أدخل اسم الجهة")
    if name != e["name"]:
        dup = name_exists(conn, name, t)
        if dup and dup["id"] != e["id"]:
            raise ValueError(f"يوجد {TYPE_LABELS[t]} بالاسم نفسه:"
                             f" «{dup['name']}»")
    vat = e["vat_number"] if vat_number is None else vat_number.strip()
    if t == "supplier" and not (vat or "").strip():
        raise ValueError("الرقم الضريبي إلزامي للموردين")
    sal = e["basic_salary"] if basic_salary is None else float(basic_salary)
    if t in STAFF_TYPES and sal <= 0:
        raise ValueError("أدخل الراتب الأساسي")
    share = e["share_percent"] if share_percent is None else float(share_percent)
    if t == "partner" and not 0 <= share <= 100:
        raise ValueError("نسبة الحصة بين 0 و100")
    conn.execute(
        "UPDATE entities SET name=?, phone=?, address=?, vat_number=?,"
        " job_title=?, basic_salary=?, share_percent=? WHERE id=?",
        (name, (e["phone"] if phone is None else phone.strip()),
         (e["address"] if address is None else address.strip()), vat,
         (e["job_title"] if job_title is None else job_title.strip()),
         sal, share, entity_id))
    if name != e["name"]:
        if t == "partner":
            _rename_acc(conn, e["account_id"], f"جاري الشريك: {name}")
            _rename_acc(conn, e["capital_account_id"],
                        f"رأس مال الشريك: {name}")
        elif t in STAFF_TYPES:
            _rename_acc(conn, e["account_id"], PREFIX[t] + name)
            _rename_acc(conn, e["capital_account_id"],
                        ("مستحقات الموظف: " if t == "employee"
                         else "مستحقات العامل: ") + name)
        else:
            _rename_acc(conn, e["account_id"], PREFIX[t] + name)
    if direct_pay is not None and t in STAFF_TYPES:
        conn.execute("UPDATE entities SET direct_pay=? WHERE id=?",
                     (1 if direct_pay else 0, entity_id))
    if t in STAFF_TYPES and e["employee_id"]:
        # 5.12.145: الراتب الجديد من الشهر الجاري وما بعده — والأشهر الماضية
        # براتبها؛ وإنتاجُه المسجَّل يتبع اسمه
        from models import salary_rates, worker_production
        salary_rates.card_changed(conn, e["employee_id"],
                                  e["basic_salary"], sal, username)
        conn.execute("UPDATE employees SET name=?, basic_salary=? WHERE id=?",
                     (name, sal, e["employee_id"]))
        if name != e["name"]:
            worker_production.rename(conn, e["name"], name)
    log_action(conn, username, "update", "entities", entity_id,
               f"تعديل بيانات {TYPE_LABELS[t]}: {e['name']}"
               + (f" ← {name}" if name != e["name"] else ""))
    return get_entity(conn, entity_id)


def change_entity_type(conn, entity_id, new_type, username):
    """ينقل الجهة إلى نوعٍ آخر — وحسابها تحت مجموعته الرقابية."""
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل نوع الجهة")
    from models import coa
    e = get_entity(conn, entity_id)
    if not e or e["is_deleted"]:
        raise ValueError("الجهة غير موجودة")
    old = e["entity_type"]
    if new_type == old:
        return {"changed": False}
    if new_type not in allowed_types(old):
        raise ValueError(
            f"لا يُنقل {TYPE_LABELS.get(old)} إلى {TYPE_LABELS.get(new_type)}"
            " — البنية المحاسبية مختلفة (الشريك حسابان في حقوق الملكية،"
            " والموظف والعامل بطاقة مسيرٍ بحسابين).\n\nأنشئ الجهة بنوعها"
            " الجديد، ثم حوّل الرصيد إليها بقيد يومية.")
    if new_type == "supplier" and not (e["vat_number"] or "").strip():
        raise ValueError("أدخل الرقم الضريبي أولاً — إلزامي للموردين")
    dup = name_exists(conn, e["name"], new_type)
    if dup and dup["id"] != e["id"]:
        raise ValueError(f"يوجد {TYPE_LABELS[new_type]} بالاسم نفسه:"
                         f" «{dup['name']}»")
    moved = []
    if new_type in STAFF_TYPES and old in trade_types():
        with _no_sync():
            moved = _to_staff(conn, e, new_type, username)
    elif new_type in trade_types() and old in STAFF_TYPES:
        with _no_sync():
            moved = _to_trade(conn, e, new_type, username)
    elif new_type in trade_types():
        par = acc_id(conn, PARENT_CODE[new_type])
        coa.move_account(conn, e["account_id"], par, username,
                         entity_ok=True)
        _rename_acc(conn, e["account_id"], PREFIX[new_type] + e["name"])
        moved.append(PARENT_CODE[new_type])
    else:
        # موظف ↔ عامل: حساب السلف باقٍ، والمستحقات تنتقل
        _rename_acc(conn, e["account_id"], PREFIX[new_type] + e["name"])
        if e["capital_account_id"]:
            dest = (EMPLOYEE_ACCRUED_PARENT if new_type == "employee"
                    else WORKER_ACCRUED_PARENT)
            coa.move_account(conn, e["capital_account_id"],
                             acc_id(conn, dest), username, entity_ok=True)
            _rename_acc(conn, e["capital_account_id"],
                        ("مستحقات الموظف: " if new_type == "employee"
                         else "مستحقات العامل: ") + e["name"])
            moved.append(dest)
        if e["employee_id"]:
            conn.execute("UPDATE employees SET staff_kind=? WHERE id=?",
                         (new_type, e["employee_id"]))
    conn.execute("UPDATE entities SET entity_type=? WHERE id=?",
                 (new_type, entity_id))
    log_action(conn, username, "update", "entities", entity_id,
               f"نقل نوع الجهة {e['name']}: {TYPE_LABELS[old]} ←"
               f" {TYPE_LABELS[new_type]} (الحساب تحت {' · '.join(moved)})")
    return {"changed": True, "from": old, "to": new_type, "moved": moved}


def directory(conn, types=None, q=""):
    """دليل الجهات للعرض: الكود والحساب الرقابي والرصيدان بطبيعتهما."""
    out = []
    qn = normalize_name(q) if q else ""
    for e in list_entities(conn, types):
        if qn and qn not in normalize_name(e["name"]) \
                and q not in (e["phone"] or "") \
                and q not in (e["vat_number"] or ""):
            continue
        acc = conn.execute(
            "SELECT a.code, p.code pcode, p.name pname FROM accounts a"
            " LEFT JOIN accounts p ON p.id=a.parent_id WHERE a.id=?",
            (e["account_id"],)).fetchone()
        g, c = account_balance(conn, e["account_id"])
        out.append({"id": e["id"], "name": e["name"],
                    "type": e["entity_type"],
                    "code": acc["code"] if acc else "",
                    "group": (f"{acc['pcode']} — {acc['pname']}"
                              if acc and acc["pcode"] else ""),
                    "cash": round(c, 2), "gold": round(g, 3), "row": e})
    return out


# مجموعة رقابية ← نوع الجهة التجارية التي يقع حسابها تحتها
GROUP_TYPE = {"1600": "customer", "2300": "supplier", "1650": "other"}


def _group_type(code):
    if code in GROUP_TYPE:
        return GROUP_TYPE[code]
    for c, r in _et.all_types().items():
        if r["parent_code"] == code:
            return c
    return None


def type_of_account(conn, account_id):
    """النوع التجاري الذي تقتضيه مكانة الحساب في الشجرة — أو None."""
    cur = conn.execute("SELECT id, code, parent_id FROM accounts WHERE id=?",
                       (account_id,)).fetchone()
    guard = 0
    while cur is not None and guard < 30:
        gt = _group_type(cur["code"]) if cur["id"] != account_id else None
        if gt:
            return gt
        if not cur["parent_id"]:
            break
        cur = conn.execute("SELECT id, code, parent_id FROM accounts"
                           " WHERE id=?", (cur["parent_id"],)).fetchone()
        guard += 1
    return None


def staff_type_of_account(conn, account_id):
    """5.12.82: «employee» أو «worker» إن كان الحساب تحت سلف الموظفين/العمال
    — أو None. تحت 1970 عاملٌ؛ وتحت 1950 (مكان الاثنين في `add_entity`)
    عاملٌ إن كان صاحبه عاملاً، وإلا موظف."""
    if _under(conn, account_id, "1970"):
        return "worker"
    if _under(conn, account_id, PARENT_CODE["employee"]):
        r = conn.execute("SELECT entity_type FROM entities WHERE account_id=?"
                         " AND is_deleted=0", (account_id,)).fetchone()
        return ("worker" if r is not None and r["entity_type"] == "worker"
                else "employee")
    return None


import contextlib as _ctx   # noqa: E402


@_ctx.contextmanager
def _savepoint(conn):
    """تراجعٌ جزئي داخل المعاملة القائمة — ما فشل يُمحى وحده."""
    conn.execute("SAVEPOINT ent_sync")
    try:
        yield
    except BaseException:
        conn.execute("ROLLBACK TO ent_sync")
        conn.execute("RELEASE ent_sync")
        raise
    conn.execute("RELEASE ent_sync")


def resync_all_types(conn, username="system"):
    """5.11.15: تصحيحٌ لمرةٍ واحدة لما نُقل قبل هذا الإصدار — نوع كل جهةٍ
    تجارية يتبع مكان حسابها في الشجرة. يعيد [(اسم، قديم، جديد)]."""
    ids = [r["account_id"] for r in conn.execute(
        "SELECT account_id FROM entities WHERE is_deleted=0"
        " AND account_id IS NOT NULL")]
    return sync_types_from_tree(conn, ids, username)


_SYNC = __import__("threading").local()


@_ctx.contextmanager
def _no_sync():
    """نقلٌ تُجريه الجهات نفسها (تحويل النوع): لا تُعاد مزامنته من الشجرة
    في منتصفه — وإلا بُنيت حسابات الموظف مرتين (5.12.82)."""
    prev = getattr(_SYNC, "off", False)
    _SYNC.off = True
    try:
        yield
    finally:
        _SYNC.off = prev


def sync_types_from_tree(conn, account_ids, username):
    """بعد نقل حسابات في الشجرة: الجهة التجارية يتبع نوعُها مجموعةَ
    حسابها الجديدة، ويُصحَّح بادئ اسم الحساب («عميل: » ← «مورد: »).
    يعيد [(اسم الجهة، النوع القديم، الجديد)]."""
    if getattr(_SYNC, "off", False):
        return []
    ids = [int(a) for a in account_ids or []]
    if not ids:
        return []
    q = ",".join("?" * len(ids))
    out = []
    for e in conn.execute(
            f"SELECT * FROM entities WHERE is_deleted=0 AND account_id IN ({q})",
            ids).fetchall():
        old = e["entity_type"]
        # 5.12.82: نُقل حساب جهةٍ تجارية تحت «سلف الموظفين/العمال» في الدليل
        # ← تصير موظفاً (أو عاملاً) ببنيته كاملة؛ وموظفٌ نُقل حسابه تحت
        # مجموعة نوعٍ تجاري ← يصير ذلك النوع (ما لم تمنعه مستحقاتٌ قائمة)
        staff = staff_type_of_account(conn, e["account_id"])
        if old in trade_types() and staff:
            try:
                with _savepoint(conn), _no_sync():
                    _to_staff(conn, e, staff, username)
            except Exception:
                continue
            conn.execute("UPDATE entities SET entity_type=? WHERE id=?",
                         (staff, e["id"]))
            log_action(conn, username, "update", "entities", e["id"],
                       f"نوع الجهة يتبع حسابها في الشجرة: {TYPE_LABELS[old]}"
                       f" ← {TYPE_LABELS[staff]}")
            out.append((e["name"], TYPE_LABELS[old], TYPE_LABELS[staff]))
            continue
        if old in STAFF_TYPES:
            new = type_of_account(conn, e["account_id"])
            if new and not staff:
                try:
                    with _savepoint(conn), _no_sync():
                        _to_trade(conn, e, new, username)
                except Exception:
                    continue          # مستحقاتٌ قائمة: يبقى، والمراجع ينبّه
                conn.execute("UPDATE entities SET entity_type=? WHERE id=?",
                             (new, e["id"]))
                log_action(conn, username, "update", "entities", e["id"],
                           f"نوع الجهة يتبع حسابها في الشجرة:"
                           f" {TYPE_LABELS[old]} ← {TYPE_LABELS[new]}")
                out.append((e["name"], TYPE_LABELS[old], TYPE_LABELS[new]))
            continue
        if old not in trade_types():
            continue
        new = type_of_account(conn, e["account_id"])
        if not new and old in ("customer", "supplier"):
            # 5.11.15: خرج من مجموعة العملاء/الموردين إلى مجموعةٍ لا نوع لها
            # («أرصدة جهات أخرى» أنشأها المحاسب): لم يعد عميلاً ولا مورداً
            new = "other"
        if not new or new == old:
            continue
        conn.execute("UPDATE entities SET entity_type=? WHERE id=?",
                     (new, e["id"]))
        a = conn.execute("SELECT name FROM accounts WHERE id=?",
                         (e["account_id"],)).fetchone()
        if a and a["name"].startswith(PREFIX[old]):
            _rename_acc(conn, e["account_id"],
                        PREFIX[new] + a["name"][len(PREFIX[old]):])
        log_action(conn, username, "update", "entities", e["id"],
                   f"نوع الجهة يتبع حسابها في الشجرة: {TYPE_LABELS[old]} ←"
                   f" {TYPE_LABELS[new]}")
        out.append((e["name"], TYPE_LABELS[old], TYPE_LABELS[new]))
    return out
