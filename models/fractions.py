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
