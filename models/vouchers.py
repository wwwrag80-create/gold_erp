# -*- coding: utf-8 -*-
"""السندات: تسديد ذهب (بتحويل العيار) ونقد وفرق الصافي والخصومات —
توجيه شامل: إلى (جهة تعامل: عميل/مورد/شريك/داخلي) أو (أي حساب مباشر
من شجرة الحسابات) — سداد الموردين يتم حصراً عبر سندات الصرف."""
from models import numbering as _numbering
from models.accounts import acc_id
from models.entities import get_entity
from models.inventory import BOX_CODE, add_scrap_move
from services import gold_math
from services.accounting_engine import post_entry
from services.audit import log_action
from services import numfmt as _nf


# ══ 5.12.81: حساب الذهب في السند ══
# ذهب السند كان يُرحَّل إلى صندوق الكسر دائماً. الآن يُختار: صندوق الكسر
# افتراضاً، أو أي مخزن ذهبٍ في الشجرة (تحت «الذهب والمخازن») — «الأمانات»
# مثلاً أو حسابٌ جديد. فيُرحَّل إليه الذهب بمكافئه، ويُحفظ لكل سطرٍ وزنه
# الفعلي وعياره، ولا تُمسّ صناديق الكسر ولا عياراتها.
# الذهب المشغول وايطالي/نواعم لا يُختاران: رصيدهما أوزان الأطقم وبطاقتيهما.
_NOT_FOR_VOUCHERS = ("1200", "1210")


def gold_accounts(conn):
    """مخازن الذهب التي يصلح لها السند — صندوق الكسر أولاً."""
    from models.accounts import SCRAP_BOX
    from models.accounts import gold_accounts as _all
    rows = [r for r in _all(conn) if r["code"] not in _NOT_FOR_VOUCHERS]
    return sorted(rows, key=lambda r: (r["code"] != SCRAP_BOX, r["code"]))


def resolve_gold_account(conn, account_id=None):
    """(معرّف حساب الذهب، هل هو صندوق الكسر؟) — وبلا اختيارٍ صندوق الكسر."""
    from models.accounts import SCRAP_BOX
    from models.accounts import resolve_gold_account as _resolve
    scrap = acc_id(conn, SCRAP_BOX)
    if not account_id or int(account_id) == int(scrap):
        return scrap, True
    r = conn.execute("SELECT code FROM accounts WHERE id=?",
                     (account_id,)).fetchone()
    if r and r["code"] in _NOT_FOR_VOUCHERS:
        raise ValueError("الذهب المشغول وايطالي/نواعم رصيدهما أوزان الأطقم"
                         " وبطاقتيهما — لا يُرحَّل إليهما ذهب سند. اختر صندوق"
                         " الكسر أو مخزن ذهبٍ آخر")
    return _resolve(conn, account_id, SCRAP_BOX,
                    verb="يُرحَّل إليه أو منه"), False


def voucher_gold_account(conn, v):
    """(معرّف حساب ذهب السند، هل هو صندوق الكسر؟) لسندٍ محفوظ."""
    from models.accounts import SCRAP_BOX
    scrap = acc_id(conn, SCRAP_BOX)
    g = v["gold_account_id"] if "gold_account_id" in v.keys() else None
    if not g or int(g) == int(scrap):
        return scrap, True
    return int(g), False


def karat_balances(conn, account_id=None):
    """{العيار: الوزن الفعلي} لحساب الذهب بالأعيرة الأربعة — صندوق الكسر
    كما في لوحته، وغيره من كل ما حُفظ بعياره.

    5.12.114: كان غير الصندوق يُقرأ من أسطر سنداته وحدها، فرصيده الافتتاحي
    بالعيارات وقيوده اليدوية لا تظهر. الآن: السندات (وهو حساب ذهبها أو
    طرفها) + القيود اليدوية بعيارها + الأرصدة الافتتاحية بالعيارات +
    فواقد الورشة. وما لا عيار له (توريد أطقم مثلاً) يُنسب لعيار الأساس 18
    كما في الصندوق — فمجموع الأعيرة بمكافئها هو رصيد الحساب دائماً."""
    gid, on_scrap = resolve_gold_account(conn, account_id)
    if on_scrap:
        from models.inventory import scrap_actuals
        return {int(k): float(w) for k, w in scrap_actuals(conn).items()}
    return karats_of(conn, gid)


def karats_of(conn, gid, known=None):
    """أعيرة **أي** حسابٍ في الدليل (لا مخازن الذهب وحدها) — كما فوق.

    و`known` قائمةٌ تُملأ بـTrue إن كان له عيارٌ مكتوبٌ في مستند (سندٌ أو
    قيدٌ يدوي أو رصيدٌ افتتاحي) — لا رصيدٌ نُسب كله لعيار الأساس."""
    import config
    from services import gold_math
    from services.accounting_engine import account_balance
    out = {int(k): 0.0 for k in config.KARATS}

    def add(k, w, seen=True):
        k = int(k or config.BASE_KARAT)
        if k in out:
            out[k] += float(w or 0)
            if seen and known is not None and not known:
                known.append(True)
    for col, sign in (("gold_account_id", 1), ("target_account_id", -1)):
        for r in conn.execute(
                "SELECT l.gold_karat k, SUM(CASE WHEN v.kind='receipt'"
                " THEN l.gold_weight ELSE -l.gold_weight END) w"
                " FROM voucher_lines l JOIN vouchers v ON v.id=l.voucher_id"
                f" WHERE v.is_deleted=0 AND v.{col}=?"
                " AND l.line_kind='gold' GROUP BY l.gold_karat", (gid,)):
            add(r["k"], sign * float(r["w"] or 0))
    net = "SUM(COALESCE(l.gold_debit,0)-COALESCE(l.gold_credit,0))"
    # الفواقد بعيار ورشتها: تدخل الوزن ولا تجعل الحساب «حساب أعيرة»
    for seen, sql in zip((True, False), (
            f"SELECT k.karat k, {net} g FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            "  AND COALESCE(e.source_table,'') IN ('','manual')"
            " JOIN entry_karats k ON k.entry_id=e.id"
            " WHERE l.account_id=? GROUP BY k.karat",
            f"SELECT w.karat k, {net} g FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            "  AND e.source_table='workshop_losses'"
            " JOIN workshop_losses w ON w.id=e.source_id"
            " WHERE l.account_id=? GROUP BY w.karat")):
        try:
            rows = conn.execute(sql, (gid,)).fetchall()
        except Exception:                            # noqa: BLE001
            continue                  # قاعدةٌ لم تُنشأ فيها أعيرة القيود بعد
        for r in rows:
            k = int(r["k"] or config.BASE_KARAT)
            add(k, gold_math.from_base_karat(float(r["g"] or 0), k), seen)
    from models.closing import parse_opening_karats
    for r in conn.execute(
            "SELECT l.line_desc d, COALESCE(l.gold_debit,0)"
            "-COALESCE(l.gold_credit,0) g FROM journal_lines l"
            " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
            "  AND e.source_table='opening_entry' WHERE l.account_id=?",
            (gid,)):
        ks = parse_opening_karats(r["d"])
        eq = sum(gold_math.to_base_karat(w, k) for k, w in ks.items())
        if ks and abs(eq - abs(float(r["g"] or 0))) <= 0.002:
            for k, w in ks.items():
                add(k, w if r["g"] > 0 else -w)
    out = {k: round(w, 3) for k, w in out.items()}
    gap = round(account_balance(conn, gid)[0] - sum(
        gold_math.to_base_karat(w, k) for k, w in out.items()), 3)
    if abs(gap) > 0.01:
        out[config.BASE_KARAT] = round(out[config.BASE_KARAT] + gap, 3)
    return out


def _resolve_target(conn, entity_id, account_id):
    """يحلّ طرف السند إلى (account_id فعلي، تسمية عرض) — إما من جهة
    تعامل أو من حساب مباشر بالشجرة، أحدهما إلزامي."""
    if entity_id:
        ent = get_entity(conn, entity_id)
        if not ent:
            raise ValueError("اختر جهة تعامل صحيحة")
        return ent["account_id"], ent["name"]
    if account_id:
        row = conn.execute("SELECT id, code, name FROM accounts WHERE id=?",
                           (account_id,)).fetchone()
        if not row:
            raise ValueError("اختر حساباً صحيحاً")
        return row["id"], f"{row['code']} — {row['name']}"
    raise ValueError("اختر جهة تعامل أو حساباً مباشراً لتوجيه السند إليه")


def doc_note(notes, rows):
    """بيانُ السند كما يُقرأ في كشف الحساب — نصُّ المستخدم وحده.

    للسند بيانٌ عام، ولكل سطرٍ فيه بيانٌ خاص يكتبه المستخدم كذلك
    («كسر ٢١» · «دفعة أولى»). وكشفُ الحساب يقرأ القيد لا الأسطر،
    فما كُتب في السطر كان يضيع. هنا يُجمَع الاثنان في بيانٍ واحد
    بلا تكرار — ولا يُضاف إليه شيءٌ من عند النظام.
    """
    parts = []
    base = (notes or "").strip()
    if base:
        parts.append(base)
    seen = []
    for r in (rows or []):
        n = str(r.get("notes") or "").strip()
        if n and n != base and n not in seen:
            seen.append(n)
    if seen:
        txt = " · ".join(seen[:3])
        if len(seen) > 3:
            txt += f" … (+{len(seen) - 3})"
        parts.append(txt)
    return "  —  ".join(parts)


# ══════════════════════════════════════════════════════════════════
#  تحميل سند الصرف مصروفاً (4.45 للعمال والموظفين · 4.46 لكل جهة)
# ------------------------------------------------------------------
#  سند الصرف لجهةٍ **سدادٌ** لما لها أو **سلفةٌ** عليها — لا مصروف: فالمصروف
#  أُثبت يوم نشأ الدين (فاتورة المورد، مسير الرواتب). لكن يُصرف أحياناً
#  ما هو مصروفٌ بذاته: أجرٌ لعاملٍ بلا مسير، خدمةٌ من موردٍ بلا فاتورة
#  مشتريات، تعويضٌ أو هديةٌ لعميل. فيُحمَّل السند مصروفاً على حسابه
#  بقيدٍ مقابلٍ على حساب الجهة في السند نفسه: يظهر في كشفها المدفوعُ
#  والمُحمَّل معاً، ويظهر المصروف في قائمة الدخل في بنده.
#
#  الحساب الافتراضي بنوع الجهة:
#    • العامل ← «مصروفات العمال» 5710 · الموظف ← «رواتب الإدارة» 5700
#    • العميل ← «مدفوعات وتعويضات للعملاء» 5250 — تُطرح من الإيراد
#      (المدفوع للعميل تخفيضٌ لثمن ما بيع له — المعيار الدولي 15)
#    • المورد والجهة الأخرى ← «مصروفات تشغيلية» 5500 (ويُختار غيره)
# ══════════════════════════════════════════════════════════════════
STAFF_EXPENSE = {"worker": ("5710", "أجر عامل — مصروفات العمال"),
                 "employee": ("5700", "راتب موظف — رواتب الإدارة")}
EXPENSE_DEFAULT = {"worker": "5710", "employee": "5700",
                   "customer": "5250", "supplier": "5500", "other": "5500"}
EXPENSE_LABEL = {"worker": "أجر عامل — مصروفات العمال",
                 "employee": "راتب موظف — رواتب الإدارة",
                 "customer": "مدفوعٌ للعميل — يُطرح من الإيراد",
                 "supplier": "مصروفٌ مدفوع للمورد",
                 "other": "مصروفٌ مدفوع للجهة"}


def staff_expense_default(conn, entity_id):
    """هل يُحمَّل صرفُ هذا العامل/الموظف مصروفاً افتراضاً؟

    بحسب بطاقته: «يُصرف له مباشرةً بلا مسير رواتب» ⇒ نعم — فكل ما
    يُصرف له أجرٌ يُحمَّل مصروفاً. وإلا (الأصل) فأجره يُثبت مصروفاً يوم
    ترحيل مسير الرواتب، وما يُصرف له قبله سلفةٌ وبعده سداد — فلو حُمِّل
    الصرف مصروفاً لتكرّر الأجر مرتين (مرةً بالسند ومرةً بالمسير).
    والجهات الأخرى لا تُحمَّل إلا باختيارٍ صريح في السند.
    """
    ent = get_entity(conn, entity_id) if entity_id else None
    if not ent or ent["entity_type"] not in STAFF_EXPENSE:
        return False
    try:
        return bool(ent["direct_pay"])
    except (IndexError, KeyError):
        return False


def expense_default_account(conn, entity_id):
    """الحساب المقترح لتحميل صرفٍ لهذه الجهة — أو None (لا يصلح)."""
    ent = get_entity(conn, entity_id) if entity_id else None
    if not ent or ent["entity_type"] not in EXPENSE_DEFAULT:
        return None
    try:
        return acc_id(conn, EXPENSE_DEFAULT[ent["entity_type"]])
    except Exception:
        return None


def expense_accounts(conn):
    """الحسابات التي يُحمَّل عليها سند صرف: كل مصروفٍ قابلٍ للترحيل."""
    return conn.execute(
        "SELECT id, code, name FROM accounts WHERE"
        " type='expense' AND is_active=1 AND is_postable=1"
        " ORDER BY code").fetchall()


def _resolve_expense(conn, kind, entity_id, target_acc, cash_amount, gold18,
                     expense_account_id=None, staff_flag=None):
    """(حساب المصروف، بيانه) لسند الصرف — أو None (سدادٌ/سلفة).

    `expense_account_id`: حسابٌ صريح (> 0)، أو 0 = «لا تحميل» صراحةً،
    أو None = بحسب الجهة (العامل/الموظف من بطاقته، وغيرهما لا).
    """
    if kind != "payment" or not entity_id or not (cash_amount or gold18):
        return None
    ent = get_entity(conn, entity_id)
    if not ent or ent["account_id"] != target_acc \
            or ent["entity_type"] not in EXPENSE_DEFAULT:
        return None
    t = ent["entity_type"]
    if expense_account_id is None:
        flag = staff_flag
        if flag is None:
            flag = staff_expense_default(conn, entity_id)
        if not flag:
            return None
        aid = acc_id(conn, EXPENSE_DEFAULT[t])
    elif not expense_account_id:
        return None
    else:
        aid = int(expense_account_id)
    acc = conn.execute("SELECT * FROM accounts WHERE id=?", (aid,)).fetchone()
    if not acc or acc["type"] != "expense" or not acc["is_postable"] \
            or not acc["is_active"]:
        raise ValueError("اختر حساب مصروفٍ قابلاً للترحيل لتحميل السند عليه")
    return aid, EXPENSE_LABEL[t]


def staff_expense_account(conn, kind, entity_id, target_acc, cash_amount,
                          flag=None):
    """توافق خلفي: حساب تحميل صرفٍ نقدي لعاملٍ/موظف."""
    ent = get_entity(conn, entity_id) if entity_id else None
    if not ent or ent["entity_type"] not in STAFF_EXPENSE:
        return None
    return _resolve_expense(conn, kind, entity_id, target_acc, cash_amount,
                            0.0, None, flag)


def create_voucher(conn, kind, voucher_date, username, *,
                   entity_id=None, account_id=None,
                   gold_weight=0.0, gold_karat=18, cash_amount=0.0,
                   cash_account_code="1400", net_diff=0.0,
                   disc_cash=0.0, disc_gold=0.0, notes="", rows=None,
                   staff_expense=None, expense_account_id=None,
                   gold_account_id=None, _number=None):
    """سند قبض/صرف يقبل **أسطراً متعددة** في السند الواحد.

    `gold_account_id` (5.12.81): حساب ذهب السند — صندوق الكسر افتراضاً
    (بحركة عياره)، أو مخزن ذهبٍ آخر يختاره المستخدم فلا تُمسّ صناديق الكسر.

    `expense_account_id` (سند صرفٍ لجهة): يُحمَّل المصروف على هذا
    الحساب بقيدٍ مقابلٍ على حساب الجهة في السند نفسه (0 = لا تحميل؛
    None = بحسب الجهة). `staff_expense` توافقٌ خلفي للعامل والموظف —
    None ⇒ من بطاقته («يُصرف له مباشرةً بلا مسير»).

    `rows`: قائمة أسطر مرنة تسمح بأعيرة مختلفة ونقد معاً، مثال:
        [{"kind": "gold", "weight": 100, "karat": 21, "notes": "كسر"},
         {"kind": "gold", "weight": 50,  "karat": 18},
         {"kind": "cash", "amount": 5000, "notes": "دفعة"}]

    وإن لم تُمرَّر `rows` يعمل بالمعاملات المفردة كما كان (توافق خلفي).
    """
    target_acc, target_label = _resolve_target(conn, entity_id, account_id)
    gold_acc, on_scrap = resolve_gold_account(conn, gold_account_id)
    if kind not in ("receipt", "payment"):
        raise ValueError("نوع سند غير صحيح")

    # ── تطبيع الأسطر ──
    norm = []
    if rows:
        for r in rows:
            rk = (r.get("kind") or "gold").strip()
            note = (r.get("notes") or "").strip()
            if rk == "gold":
                wt = round(float(r.get("weight") or 0), 2)
                kt = int(r.get("karat") or 18)
                if wt <= 0:
                    continue
                if kt not in BOX_CODE:
                    raise ValueError(f"عيار غير مدعوم: {kt}")
                norm.append({"kind": "gold", "weight": wt, "karat": kt,
                             "equiv": gold_math.to_base_karat(wt, kt),
                             "amount": 0.0, "notes": note})
            else:
                amt = round(float(r.get("amount") or 0), 2)
                if amt <= 0:
                    continue
                norm.append({"kind": "cash", "weight": 0.0, "karat": 0,
                             "equiv": 0.0, "amount": amt, "notes": note})
        if not norm:
            raise ValueError("أضف سطراً واحداً على الأقل في السند")
        # إجماليات ترويسة السند
        gold_weight = round(sum(x["weight"] for x in norm
                                if x["kind"] == "gold"), 2)
        cash_amount = round(sum(x["amount"] for x in norm
                                if x["kind"] == "cash"), 2)
        golds = [x for x in norm if x["kind"] == "gold"]
        gold_karat = golds[0]["karat"] if golds else 18
    if gold_karat not in BOX_CODE:
        raise ValueError("العيار يجب أن يكون 18 أو 21 أو 24")
    for v in (gold_weight, cash_amount, disc_cash, disc_gold):
        if v < 0:
            raise ValueError("القيم لا تقبل السالب (فرق الصافي فقط يقبل الإشارة)")
    if not any((gold_weight, cash_amount, net_diff, disc_cash, disc_gold)):
        raise ValueError("أدخل قيمة واحدة على الأقل في السند")
    if kind == "payment" and (disc_cash or disc_gold):
        raise ValueError("الخصومات المسموحة تخص سندات القبض فقط")

    lines = []
    if norm:
        # كل سطر ذهب يُرحَّل لحساب ذهب السند (صندوق الكسر افتراضاً)
        equiv = round(sum(x["equiv"] for x in norm if x["kind"] == "gold"), 2)
        for x in norm:
            if x["kind"] == "gold":
                box = gold_acc
                d = (f"وزن فعلي {_nf.f2(x['weight'], sep=False)} جم عيار {x['karat']}"
                     f" = {_nf.f2(x['equiv'], sep=False)} جم عيار 18")
                if kind == "receipt":
                    lines += [{"account_id": box, "gold_debit": x["equiv"],
                               "line_desc": d},
                              {"account_id": target_acc,
                               "gold_credit": x["equiv"],
                               "line_desc": x["notes"] or "تسديد ذهب"}]
                else:
                    lines += [{"account_id": target_acc,
                               "gold_debit": x["equiv"],
                               "line_desc": x["notes"] or "صرف ذهب"},
                              {"account_id": box, "gold_credit": x["equiv"],
                               "line_desc": d}]
            else:
                cashbox = acc_id(conn, cash_account_code)
                if kind == "receipt":
                    lines += [{"account_id": cashbox,
                               "cash_debit": x["amount"]},
                              {"account_id": target_acc,
                               "cash_credit": x["amount"],
                               "line_desc": x["notes"] or "تسديد نقدي"}]
                else:
                    lines += [{"account_id": target_acc,
                               "cash_debit": x["amount"],
                               "line_desc": x["notes"] or "صرف نقدي"},
                              {"account_id": cashbox,
                               "cash_credit": x["amount"]}]
    else:
        equiv = (gold_math.to_base_karat(gold_weight, gold_karat)
                 if gold_weight else 0.0)
        if gold_weight:
            box = gold_acc
            d = (f"وزن فعلي {_nf.f2(gold_weight, sep=False)} جم عيار {gold_karat}"
                 f" = {_nf.f2(equiv, sep=False)} جم عيار 18")
            if kind == "receipt":
                lines += [{"account_id": box, "gold_debit": equiv,
                           "line_desc": d},
                          {"account_id": target_acc, "gold_credit": equiv,
                           "line_desc": "تسديد ذهب"}]
            else:
                lines += [{"account_id": target_acc, "gold_debit": equiv,
                           "line_desc": "صرف ذهب"},
                          {"account_id": box, "gold_credit": equiv,
                           "line_desc": d}]
        if cash_amount:
            cashbox = acc_id(conn, cash_account_code)
            if kind == "receipt":
                lines += [{"account_id": cashbox, "cash_debit": cash_amount},
                          {"account_id": target_acc,
                           "cash_credit": cash_amount,
                           "line_desc": "تسديد نقدي"}]
            else:
                lines += [{"account_id": target_acc,
                           "cash_debit": cash_amount,
                           "line_desc": "صرف نقدي"},
                          {"account_id": cashbox,
                           "cash_credit": cash_amount}]

    if net_diff:
        diff_acc = acc_id(conn, "5600")
        if net_diff > 0:
            lines += [{"account_id": target_acc, "cash_debit": net_diff,
                       "line_desc": "فرق الصافي (زيادة)"},
                      {"account_id": diff_acc, "cash_credit": net_diff}]
        else:
            v = abs(net_diff)
            lines += [{"account_id": diff_acc, "cash_debit": v},
                      {"account_id": target_acc, "cash_credit": v,
                       "line_desc": "فرق الصافي (تخفيض)"}]

    if disc_cash:
        lines += [{"account_id": acc_id(conn, "5200"), "cash_debit": disc_cash},
                  {"account_id": target_acc, "cash_credit": disc_cash,
                   "line_desc": "خصم مسموح نقداً"}]
    if disc_gold:
        lines += [{"account_id": acc_id(conn, "5300"), "gold_debit": disc_gold},
                  {"account_id": target_acc, "gold_credit": disc_gold,
                   "line_desc": "خصم مسموح وزناً"}]

    _gold18 = round(sum(x["equiv"] for x in norm if x["kind"] == "gold"), 3) \
        if norm else (gold_math.to_base_karat(gold_weight, gold_karat)
                      if gold_weight else 0.0)
    staff_exp = _resolve_expense(conn, kind, entity_id, target_acc,
                                 cash_amount, _gold18, expense_account_id,
                                 staff_expense)
    if staff_exp:
        exp_acc, label_exp = staff_exp
        if cash_amount:
            lines += [{"account_id": exp_acc, "cash_debit": cash_amount,
                       "line_desc": label_exp},
                      {"account_id": target_acc, "cash_credit": cash_amount,
                       "line_desc": f"{label_exp} — يُحمَّل مصروفاً"}]
        if _gold18:
            lines += [{"account_id": exp_acc, "gold_debit": _gold18,
                       "line_desc": label_exp + " (ذهب)"},
                      {"account_id": target_acc, "gold_credit": _gold18,
                       "line_desc": f"{label_exp} — يُحمَّل مصروفاً (ذهب)"}]

    label = "سند قبض" if kind == "receipt" else "سند صرف"
    cur = conn.execute(
        "INSERT INTO vouchers(kind,customer_id,target_account_id,voucher_date,"
        "gold_weight,gold_karat,gold_equiv18,cash_amount,cash_account_code,"
        "net_diff,disc_cash,disc_gold,notes,created_by,staff_expense,"
        "expense_account_id,gold_account_id)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (kind, entity_id, target_acc, voucher_date, gold_weight, gold_karat,
         equiv, cash_amount, cash_account_code, net_diff, disc_cash, disc_gold,
         notes, username, 1 if staff_exp else 0,
         staff_exp[0] if staff_exp else None,
         None if on_scrap else gold_acc))
    v_id = cur.lastrowid
    # `_number`: سندٌ مؤقّت يبنيه التعديل في مكانه — لا يستهلك رقماً من
    # التسلسل (وإلا ظهرت فجوةٌ في أرقام السندات بعد كل تعديل)
    v_no = _number or _numbering.next_no(
        conn, "RV" if kind == "receipt" else "PV")
    entry_id = post_entry(conn, voucher_date,
                          f"{label} {v_no} — {target_label}", lines,
                          source_table="vouchers", source_id=v_id,
                          username=username, note=doc_note(notes, norm), doc_no=v_no)
    conn.execute("UPDATE vouchers SET voucher_no=?, entry_id=? WHERE id=?",
                 (v_no, entry_id, v_id))
    if norm:
        for x in norm:
            conn.execute(
                "INSERT INTO voucher_lines(voucher_id,line_kind,gold_weight,"
                "gold_karat,gold_equiv18,cash_amount,line_notes)"
                " VALUES(?,?,?,?,?,?,?)",
                (v_id, x["kind"], x["weight"], x["karat"] or 18, x["equiv"],
                 x["amount"], x["notes"]))
            if x["kind"] == "gold" and on_scrap:
                delta = x["weight"] if kind == "receipt" else -x["weight"]
                add_scrap_move(conn, x["karat"], delta, "vouchers", v_id)
    else:
        if gold_weight:
            conn.execute(
                "INSERT INTO voucher_lines(voucher_id,line_kind,gold_weight,"
                "gold_karat,gold_equiv18) VALUES(?,'gold',?,?,?)",
                (v_id, gold_weight, gold_karat, equiv))
        if cash_amount:
            conn.execute(
                "INSERT INTO voucher_lines(voucher_id,line_kind,cash_amount)"
                " VALUES(?,'cash',?)", (v_id, cash_amount))
        if gold_weight and on_scrap:
            delta = gold_weight if kind == "receipt" else -gold_weight
            add_scrap_move(conn, gold_karat, delta, "vouchers", v_id)
    log_action(conn, username, "create", "vouchers", v_id, v_no)
    return {"id": v_id, "voucher_no": v_no, "equiv18": equiv,
            "entry_id": entry_id, "target_label": target_label,
            "gold_account_id": gold_acc}


def recent_vouchers(conn, limit=20):
    return conn.execute(
        "SELECT v.*, COALESCE(e.name, a.code || ' — ' || a.name) target_label"
        " FROM vouchers v LEFT JOIN entities e ON e.id=v.customer_id"
        " JOIN accounts a ON a.id=v.target_account_id"
        " WHERE v.is_deleted=0 ORDER BY v.id DESC LIMIT ?", (limit,)).fetchall()


def search_vouchers(conn, kind=None, q="", date_from=None, date_to=None, limit=200):
    sql = ("SELECT v.*, COALESCE(e.name, a.code || ' — ' || a.name) target_label"
          " FROM vouchers v LEFT JOIN entities e ON e.id=v.customer_id"
          " JOIN accounts a ON a.id=v.target_account_id WHERE v.is_deleted=0")
    params = []
    if kind:
        sql += " AND v.kind=?"; params.append(kind)
    if q:
        sql += " AND (v.voucher_no LIKE ? OR e.name LIKE ? OR a.name LIKE ?)"
        params += [f"%{q}%", f"%{q}%", f"%{q}%"]
    if date_from:
        sql += " AND v.voucher_date>=?"; params.append(date_from)
    if date_to:
        sql += " AND v.voucher_date<=?"; params.append(date_to)
    sql += " ORDER BY v.id DESC LIMIT ?"; params.append(limit)
    return conn.execute(sql, params).fetchall()


def voucher_lines(conn, voucher_id):
    """أسطر السند التفصيلية (أعيرة متعددة ونقد)."""
    return conn.execute(
        "SELECT * FROM voucher_lines WHERE voucher_id=? ORDER BY id",
        (voucher_id,)).fetchall()


_KEEP = object()            # «كما هو في السند» — لما لم يُمرَّر


def update_voucher(conn, voucher_id, username, kind=None, entity_id=None,
                   account_id=None, rows=None, gold_weight=0.0,
                   gold_karat=18, cash_amount=0.0, cash_account_code=None,
                   net_diff=0.0, disc_cash=0.0, disc_gold=0.0, notes="",
                   voucher_date=None, staff_expense=None,
                   expense_account_id=None, gold_account_id=_KEEP):
    """يعدّل سنداً مُرحَّلاً **في مكانه** — بنفس رقمه وتاريخه.

    `gold_account_id` (5.12.81): حساب ذهب السند — وبلا تمريره يبقى حسابه.

    **لماذا لا نعكس ونُعيد**: العكس يُنشئ سنداً برقم ووقت جديدين،
    فيبدو للمراجع أن سندين صدرا لا سنداً صُحّح. والأصل المحاسبي أن
    تصحيح مستند لا يغيّر هويته.

    **كيف**: تُحذف أسطر السند وأثرها الوزني، ثم تُبنى الأسطر الجديدة
    وقيدها، ويُستبدل محتوى القيد القائم بها — فيبقى رقم السند
    وتاريخه ومعرّف قيده كما هي.
    """
    # 5.9: رمز المدير — التعديل والحذف في البرنامج مقفلان به
    from services import desk_guard
    desk_guard.require(conn, "تعديل السندات")
    v = conn.execute(
        "SELECT * FROM vouchers WHERE id=? AND is_deleted=0",
        (voucher_id,)).fetchone()
    if not v:
        raise ValueError("السند غير موجود أو محذوف")
    entry_id = v["entry_id"]
    if not entry_id:
        raise ValueError("السند بلا قيد محاسبي — تعذّر التعديل")
    from models import reversal as _rv
    _rv.assert_editable(conn, entry_id)
    # قيمة السند **قبل** أن يُستبدل محتوى قيده
    from models import doc_edits as _de
    _before = _de.totals(conn, entry_id)
    # وصورة قالبه قبل التعديل: ما يُعدَّل في مكانه لا يُستعاد بعده
    _before_html = _de.capture(conn, "vouchers", voucher_id, entry_id)

    kind = kind or v["kind"]
    # الرقم يحمل نوعه (RV قبض · PV صرف): سندُ قبضٍ صُحِّح إلى صرفٍ يأخذ
    # رقمه من دفتر الصرف — فلا يحمل صرفٌ رقماً من دفتر القبض، ويُسجَّل
    # الرقم السابق في سجل التعديل. الأرقام القديمة (V-) بلا نوعٍ فتبقى.
    _renum = None
    if kind != v["kind"] and str(v["voucher_no"] or "")[:3] in ("RV-",
                                                                "PV-"):
        _renum = _numbering.next_no(conn, "RV" if kind == "receipt"
                                    else "PV")

    # ══ تاريخُ السند يتبع ما أدخله المستخدم ══
    # الرقم يبقى — فهو هوية المستند — أما التاريخ فبيانٌ عن زمن
    # العملية، وتصحيحُه تصحيحٌ للواقع لا تزويرٌ له. ويُنقل القيد معه
    # في النَّفَس نفسه، وإلا افترق السند عن دفتره: ورقةٌ بتاريخٍ
    # وكشفُ حسابٍ بتاريخٍ آخر. وحارسُ الفترة المقفلة يُسأل في
    # الطرفين: لا نقلَ من مقفلةٍ ولا إليها.
    _newd = str(voucher_date or "").strip()[:10]
    _oldd = str(v["voucher_date"] or "")[:10]
    _moved = None
    if _newd and _newd != _oldd:
        from models import fiscal
        fiscal.assert_open(conn, _oldd)
        fiscal.assert_open(conn, _newd)
        conn.execute("UPDATE vouchers SET voucher_date=? WHERE id=?",
                     (_newd, voucher_id))
        conn.execute("UPDATE journal_entries SET entry_date=? WHERE id=?",
                     (_newd, entry_id))
        _moved = (_oldd, _newd)
        v = conn.execute("SELECT * FROM vouchers WHERE id=?",
                         (voucher_id,)).fetchone()

    # صندوق النقد يُورَّث من السند الأصلي إن لم يُمرَّر صراحةً
    if not cash_account_code:
        cash_account_code = (v["cash_account_code"]
                             if "cash_account_code" in v.keys() else None) \
            or "1400"

    # ── عكس الأثر الوزني للأسطر القديمة — في صندوق الكسر وحده ──
    _old_gacc, _old_scrap = voucher_gold_account(conn, v)
    if gold_account_id is _KEEP:
        gold_account_id = _old_gacc
    for ln in (conn.execute(
            "SELECT * FROM voucher_lines WHERE voucher_id=?",
            (voucher_id,)) if _old_scrap else ()):
        if ln["line_kind"] == "gold" and (ln["gold_weight"] or 0):
            back = (-(ln["gold_weight"] or 0) if v["kind"] == "receipt"
                    else (ln["gold_weight"] or 0))
            add_scrap_move(conn, int(ln["gold_karat"] or 18), back,
                           "vouchers", voucher_id)
    conn.execute("DELETE FROM voucher_lines WHERE voucher_id=?",
                 (voucher_id,))

    # ── تحميل المصروف: يبقى كما في السند الأصلي ما لم يُغيَّر صراحةً ──
    # (سندات 4.45 للعامل/الموظف حُمِّلت بعلامةٍ بلا حساب محفوظ)
    _exp_keep, _staff_keep = expense_account_id, staff_expense
    if _exp_keep is None and _staff_keep is None:
        _ea = v["expense_account_id"] if "expense_account_id" in v.keys() \
            else None
        if _ea:
            _exp_keep = _ea
        elif "staff_expense" in v.keys() and v["staff_expense"]:
            _staff_keep = True
        else:
            _exp_keep = 0

    # ── بناء السند الجديد في سجل مؤقّت ثم نقل محتواه ──
    tmp = create_voucher(
        conn, kind, v["voucher_date"], username, entity_id=entity_id,
        account_id=account_id, rows=rows, gold_weight=gold_weight,
        gold_karat=gold_karat, cash_amount=cash_amount,
        cash_account_code=cash_account_code, net_diff=net_diff,
        disc_cash=disc_cash, disc_gold=disc_gold, notes=notes,
        # التعديل يُبقي تحميل السند الأصلي (حسابه) ما لم يُغيَّر صراحةً
        staff_expense=_staff_keep, expense_account_id=_exp_keep,
        gold_account_id=gold_account_id, _number=f"~TMP-{voucher_id}")

    # أسطر السند تنتقل للسند الأصلي
    conn.execute("UPDATE voucher_lines SET voucher_id=? WHERE voucher_id=?",
                 (voucher_id, tmp["id"]))
    conn.execute("UPDATE scrap_moves SET ref_id=?"
                 " WHERE ref_table='vouchers' AND ref_id=?",
                 (voucher_id, tmp["id"]))

    # أسطر القيد تنتقل للقيد الأصلي، ويُحذف القيد المؤقّت.
    # الترتيب مهم: يُفكّ مرجع السند المؤقّت للقيد أولاً، وإلا رفض
    # القيد المرجعي حذفه.
    _tmp_e = conn.execute(
        "SELECT description, user_note FROM journal_entries WHERE id=?",
        (tmp["entry_id"],)).fetchone()
    desc = _tmp_e["description"]
    # **والبيان ينتقل معه**: كان الوصف الداخلي وحده يُنسخ، فمن
    # صحّح بيان السند بعد ترحيله رآه في شاشة السند ولم يجده في
    # كشف الحساب — الكشف يقرأ بيان القيد لا بيان السند.
    _tmp_note = (_tmp_e["user_note"] or "").strip()
    # رأس السند المؤقّت يحمل القيم المحسوبة (الحساب المستهدف
    # والمكافئ والنقد) — ننسخها قبل حذفه.
    src = conn.execute("SELECT * FROM vouchers WHERE id=?",
                       (tmp["id"],)).fetchone()
    conn.execute("DELETE FROM journal_lines WHERE entry_id=?", (entry_id,))
    conn.execute("UPDATE journal_lines SET entry_id=? WHERE entry_id=?",
                 (entry_id, tmp["entry_id"]))
    conn.execute("UPDATE journal_entries SET description=?, user_note=?"
                 " WHERE id=?", (desc, _tmp_note, entry_id))
    # تعديلٌ مشروع لمضمون قيدٍ قائم: يُوسَم ليُعاد ختمه في سلسلة
    # البصمات عند إغلاق المعاملة، وإلا ظهر التعديل السليم «عبثاً».
    try:
        from models import integrity
        integrity.mark(conn, entry_id)
    except Exception:
        pass
    conn.execute("UPDATE vouchers SET entry_id=NULL WHERE id=?",
                 (tmp["id"],))
    conn.execute("DELETE FROM vouchers WHERE id=?", (tmp["id"],))
    conn.execute("DELETE FROM journal_entries WHERE id=?",
                 (tmp["entry_id"],))

    # رأس السند يتحدّث بالقيم الجديدة — بلا رقمه وتاريخه
    conn.execute(
        "UPDATE vouchers SET kind=?, customer_id=?, target_account_id=?,"
        " gold_weight=?, gold_karat=?, gold_equiv18=?, cash_amount=?,"
        " cash_account_code=?, net_diff=?, disc_cash=?, disc_gold=?,"
        " notes=?, staff_expense=?, expense_account_id=?,"
        " gold_account_id=? WHERE id=?",
        (src["kind"], src["customer_id"], src["target_account_id"],
         src["gold_weight"], src["gold_karat"], src["gold_equiv18"],
         src["cash_amount"], src["cash_account_code"],
         src["net_diff"], src["disc_cash"], src["disc_gold"],
         src["notes"], src["staff_expense"], src["expense_account_id"],
         src["gold_account_id"], voucher_id))

    # ── حارس التوازن ──
    chk = conn.execute(
        "SELECT ROUND(SUM(gold_debit-gold_credit),3) g,"
        " ROUND(SUM(cash_debit-cash_credit),2) c"
        " FROM journal_lines WHERE entry_id=?", (entry_id,)).fetchone()
    if abs(chk["g"] or 0) > 0.011 or abs(chk["c"] or 0) > 0.011:
        raise ValueError(
            f"اختلّ توازن القيد بعد التعديل "
            f"(ذهب {chk['g']} · نقد {chk['c']}) — أُلغيت العملية")

    _mv = f" · التاريخ {_moved[0]} ← {_moved[1]}" if _moved else ""
    v_no = v["voucher_no"]
    if _renum:
        conn.execute("UPDATE vouchers SET voucher_no=? WHERE id=?",
                     (_renum, voucher_id))
        conn.execute("UPDATE journal_entries SET doc_no=? WHERE id=?",
                     (_renum, entry_id))
        _mv += f" · النوع والرقم {v_no} ← {_renum}"
        v_no = _renum
    # الوصف الداخلي بُني في السند المؤقّت فحمل رقمه المؤقّت — يُعاد للرقم
    conn.execute("UPDATE journal_entries SET description=REPLACE(description,"
                 " ?, ?) WHERE id=?", (f"~TMP-{voucher_id}", v_no or "",
                                       entry_id))
    log_action(conn, username, "update", "vouchers", voucher_id,
               f"تعديل {v_no} في مكانه{_mv}")
    _de.record(conn, "vouchers", voucher_id, username, _before,
               doc_no=v_no or "", entry_id=entry_id,
               kind="inplace", before_html=_before_html,
               note=_mv.strip(" ·"))
    return {"id": voucher_id, "voucher_no": v_no,
            "renumbered": (v["voucher_no"], _renum) if _renum else None,
            "moved_date": _moved,
            "entry_id": entry_id, "kind": kind,
            "target_label": tmp.get("target_label", ""),
            "in_place": True}
