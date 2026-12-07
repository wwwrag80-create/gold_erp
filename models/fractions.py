# -*- coding: utf-8 -*-
"""تصفير كسور الأرصدة (5.11.18).

**المشكلة**: الذهب يُخزَّن بمكافئ عيار 18 بثلاث منازل، ويُعرض بعيار المصنع
(21 مثلاً) بمنزلتين. فرصيدٌ «0.01» على الشاشة قد يكون 0.012 أو 0.006 في
الحقيقة، وخصمُ 0.01 بعيار 21 يُخزَّن 0.012 — فلا يصير الرصيد صفراً أبداً:
يبقى كسرٌ يظهر 0.01 أو −0.01. والنقد كذلك مع أجورٍ تُحسب بالجرام.

**الحل**: قيدٌ واحد بالكسر **المخزَّن نفسه** (لا المعروض) بين الحساب و«فروقات
التقريب» (5610) — فيصير الرصيد صفراً تماماً بكل منازله. يُصفَّر ما دون
الحدّ وحده (أقل من عُشر جرام وأقل من ريال)، فلا يُمسّ رصيدٌ حقيقي.
"""
import datetime

from services.accounting_engine import ROUNDING_CODE, account_balance, post_entry

MAX_GOLD = 0.1      # جم (مكافئ 18) — ما دونه كسر
MAX_CASH = 1.0      # ريال — ما دونه كسر


def rounding_account(conn):
    r = conn.execute("SELECT id FROM accounts WHERE code=?",
                     (ROUNDING_CODE,)).fetchone()
    return r["id"] if r else None


def residual(conn, account_id):
    """(كسر الذهب، كسر النقد) الذي يُصفَّر — صفرٌ لما ليس كسراً."""
    g, c = account_balance(conn, account_id)
    g = g if 0 < abs(g) < MAX_GOLD else 0.0
    c = c if 0 < abs(c) < MAX_CASH else 0.0
    return round(g, 3), round(c, 2)


def zero_account(conn, account_id, username, entry_date=None):
    """يصفّر كسر رصيد حسابٍ بقيدٍ مقابل «فروقات التقريب» — يعيد ما صُفِّر."""
    rid = rounding_account(conn)
    if rid is None:
        raise ValueError("حساب «فروقات التقريب» غير موجود — أعد تشغيل البرنامج")
    if int(account_id) == int(rid):
        raise ValueError("هذا حساب فروقات التقريب نفسه")
    g, c = residual(conn, account_id)
    if not g and not c:
        return None
    a, r = {"account_id": int(account_id)}, {"account_id": rid}
    if g > 0:
        a["gold_credit"], r["gold_debit"] = g, g
    elif g < 0:
        a["gold_debit"], r["gold_credit"] = -g, -g
    if c > 0:
        a["cash_credit"], r["cash_debit"] = c, c
    elif c < 0:
        a["cash_debit"], r["cash_credit"] = -c, -c
    eid = post_entry(conn, entry_date or datetime.date.today().isoformat(),
                     "تصفير كسور", [a, r], source_table="rounding",
                     username=username, note="تصفير كسور الرصيد")
    return {"entry": eid, "gold": g, "cash": c}


def zero_many(conn, account_ids, username, entry_date=None):
    """يصفّر كسور عدّة حسابات — يعيد [(معرّف الحساب، ما صُفِّر)]."""
    out = []
    for aid in account_ids or []:
        try:
            r = zero_account(conn, aid, username, entry_date)
        except ValueError:
            r = None
        if r:
            out.append((aid, r))
    return out


# ══════════════════════════════════════════════════════════════════
#  تصفير الذهب · تصفير النقد — تماماً (5.12.22)
# ══════════════════════════════════════════════════════════════════
# كان الزرّ يصفّر ما دون حدّ الكسور وحده (عُشر جرام **بمكافئ 18**، وريال):
# فرصيدٌ يُرى «0.10» بعيار 21 (0.117 بمكافئ 18) يُرفض «ليس كسراً»، وسطرٌ في
# الأستاذ المساعد جُمع من حسابين (الجاري والسلف · ورأس المال) كان يُصفَّر
# حسابه الأول وحده فيبقى كسر الآخر ظاهراً. الآن يختار المستخدم **الذهب أو
# النقد** ويُصفَّر الرصيد المختار **كاملاً** لكل حسابات السطر حتى 0.00 —
# والحدود بعيار العرض (`ui.widgets.zero_fractions`): الكسر بتأكيدٍ واحد،
# والأكبر منه بتحذير، وما فوق السقف رصيدٌ حقيقي يُسوّى بسندٍ لا بتصفير.

# بعيار العرض: ما دونه كسرٌ صريح · وما فوق السقف لا يُصفَّر
FRACTION_GOLD_VIEW = 0.10
FRACTION_CASH = 1.0
LIMIT_GOLD_VIEW = 10.0
LIMIT_CASH = 1000.0
# سقفٌ أخير في النموذج نفسه (مكافئ 18 · ريال) — حارسٌ لا يُتجاوز من أي شاشة
HARD_GOLD = 15.0
HARD_CASH = 1500.0


def postable_ids(conn, account_ids):
    """الحسابات نفسها — والمجموعة بحسابات الحركة تحتها — بلا تكرار وبلا
    حساب فروقات التقريب."""
    from models.accounts import subtree_ids
    rid = rounding_account(conn)
    out, seen = [], set()
    for aid in account_ids or []:
        if aid is None:
            continue
        r = conn.execute("SELECT id, is_postable FROM accounts WHERE id=?",
                         (int(aid),)).fetchone()
        if r is None:
            continue
        ids = [r["id"]] if r["is_postable"] else [
            x for x in subtree_ids(conn, r["id"])
            if conn.execute("SELECT is_postable FROM accounts WHERE id=?",
                            (x,)).fetchone()[0]]
        for x in ids:
            if x not in seen and x != rid:
                seen.add(x)
                out.append(x)
    return out


def balances(conn, account_ids):
    """[{account_id, code, name, gold, cash}] لكل حساب حركةٍ له رصيد."""
    out = []
    for aid in postable_ids(conn, account_ids):
        g, c = account_balance(conn, aid)
        if abs(g) < 0.0005 and abs(c) < 0.005:
            continue
        a = conn.execute("SELECT code, name FROM accounts WHERE id=?",
                         (aid,)).fetchone()
        out.append({"account_id": aid, "code": a["code"], "name": a["name"],
                    "gold": g, "cash": c})
    return out


def zero_balances(conn, account_ids, username, gold=False, cash=False,
                  max_gold=None, max_cash=None, entry_date=None):
    """يصفّر رصيد **الذهب** و/أو **النقد** لكل حساب تماماً — قيدٌ لكل حساب
    مقابل «فروقات التقريب» بالرصيد المخزَّن نفسه — ثم يتحقق أن الرصيد صار
    صفراً بكل منازله، وإلا رفع خطأً فيُلغى التصفير كله (المعاملة).

    `max_gold` (مكافئ 18) و`max_cash`: ما زاد عنهما لا يُمسّ ويُعاد في
    `skipped`. يعيد {"done": [(حساب، ذهب، نقد)], "skipped": [(حساب، البعد،
    المبلغ)]}."""
    if not gold and not cash:
        raise ValueError("اختر الذهب أو النقد")
    rid = rounding_account(conn)
    if rid is None:
        raise ValueError("حساب «فروقات التقريب» غير موجود — أعد تشغيل البرنامج")
    mg = HARD_GOLD if max_gold is None else min(float(max_gold), HARD_GOLD)
    mc = HARD_CASH if max_cash is None else min(float(max_cash), HARD_CASH)
    date = entry_date or datetime.date.today().isoformat()
    done, skipped = [], []
    for aid in postable_ids(conn, account_ids):
        g, c = account_balance(conn, aid)
        zg = g if gold and abs(g) >= 0.0005 else 0.0
        zc = c if cash and abs(c) >= 0.005 else 0.0
        if zg and abs(zg) > mg + 1e-9:
            skipped.append((aid, "gold", zg))
            zg = 0.0
        if zc and abs(zc) > mc + 1e-9:
            skipped.append((aid, "cash", zc))
            zc = 0.0
        if not zg and not zc:
            continue
        a, r = {"account_id": aid}, {"account_id": rid}
        if zg > 0:
            a["gold_credit"], r["gold_debit"] = zg, zg
        elif zg < 0:
            a["gold_debit"], r["gold_credit"] = -zg, -zg
        if zc > 0:
            a["cash_credit"], r["cash_debit"] = zc, zc
        elif zc < 0:
            a["cash_debit"], r["cash_credit"] = -zc, -zc
        what = " و".join(x for x in ("الذهب" if zg else "",
                                     "النقد" if zc else "") if x)
        post_entry(conn, date, f"تصفير رصيد {what}", [a, r],
                   source_table="rounding", username=username,
                   note=f"تصفير رصيد {what}")
        g2, c2 = account_balance(conn, aid)
        if (zg and abs(g2) >= 0.0005) or (zc and abs(c2) >= 0.005):
            raise ValueError("تعذّر أن يصير الرصيد صفراً تماماً — لم يُرحَّل"
                             " شيء")
        done.append((aid, zg, zc))
    return {"done": done, "skipped": skipped}
