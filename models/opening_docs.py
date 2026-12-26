# -*- coding: utf-8 -*-
"""مستندات الأرصدة الافتتاحية — كل عمليةٍ وكل حساب (5.12.90).

طلب صاحب النظام: «ابغا قالب خاص بالراصدة المخزنية لكل عملية لكل حساب».
كان الرصيد الافتتاحي يُطبع بقوالب غيره: أرقام الباركود بقالب «سند توريد»،
وأرصدة الجهات بقالب «قيد يومية». هنا تُقرأ العملية كما رُحّلت — لا تُكتب:

* `operations` — كل عمليات الافتتاح في هذه السنة (أو عمليات حسابٍ واحد):
  أسطرها على الحسابات، وأطقمها بأوزانها وموديلاتها.
* `accounts_summary` — مجموع ما افتُتح به كل حساب.

والطرف الموازن (3900) ليس رصيداً لأحد فلا يُعرض بين الأسطر.
"""

# مصادر القيود الافتتاحية — ومعها دفعة أرقام الباركود (`work_orders`) والقيد
# اليومي متى كان طرفه المقابل «الأرصدة الافتتاحية»
SOURCES = ("opening_entry", "opening", "entities", "year_open")
DIRECT_NOTE = "طقم أُدخل مباشرةً من شاشة المبيعات"
SETS, ACCOUNTS = "sets", "accounts"
LABELS = {"opening_entry": "أرصدة حسابات", "opening": "أرصدة حسابات",
          "entities": "رصيد بطاقة الجهة", "year_open": "فتح السنة",
          "work_orders": "أرقام باركود"}


def _balancing(conn):
    """حسابات الطرف الموازن: 3900 وما تحته."""
    from models.accounts import subtree_ids
    from models.opening import OPENING_CODE
    r = conn.execute("SELECT id FROM accounts WHERE code=?",
                     (OPENING_CODE,)).fetchone()
    return set(subtree_ids(conn, r["id"]) or [r["id"]]) if r else set()


def _in(ids):
    return ",".join(str(int(i)) for i in ids) or "0"


def _reversed(conn):
    """قيودٌ عُكست وقيودُ عكسها — لا أثر لها فلا تُذكر."""
    try:
        return {i for r in conn.execute(
            "SELECT src_entry_id, rev_entry_id FROM doc_reversals")
            for i in r}
    except Exception:                            # noqa: BLE001
        return set()


def _entries(conn, bal, entry_id=None):
    src = ",".join("?" * len(SOURCES))
    sql = ("SELECT e.* FROM journal_entries e WHERE e.is_deleted=0 AND ("
           f"e.source_table IN ({src}) OR"
           " (COALESCE(e.source_table,'') IN ('','manual','work_orders')"
           " AND EXISTS(SELECT 1 FROM journal_lines b WHERE b.entry_id=e.id"
           f" AND b.account_id IN ({_in(bal)}))))")
    args = list(SOURCES)
    if entry_id is not None:
        sql += " AND e.id=?"
        args.append(int(entry_id))
    return [dict(r) for r in conn.execute(
        sql + " ORDER BY e.entry_date, e.id", args)]


def _lines(conn, ids, bal):
    """{القيد: أسطره على حساباته بلا الطرف الموازن — مجموعةً لكل حساب}."""
    out = {}
    for r in conn.execute(
            "SELECT l.*, a.code, a.name FROM journal_lines l"
            " JOIN accounts a ON a.id=l.account_id"
            f" WHERE l.entry_id IN ({_in(ids)}) ORDER BY l.id"):
        if r["account_id"] in bal:
            continue
        out.setdefault(r["entry_id"], []).append({
            "account_id": r["account_id"], "code": r["code"],
            "name": r["name"], "desc": (r["line_desc"] or "").strip(),
            "gold_debit": float(r["gold_debit"] or 0),
            "gold_credit": float(r["gold_credit"] or 0),
            "cash_debit": float(r["cash_debit"] or 0),
            "cash_credit": float(r["cash_credit"] or 0)})
    return out


def _sets(conn, ids):
    """{القيد: أطقمه كما أُدخلت} — بأسمائها وأرقامها الحالية."""
    from models.inventory import LINE_MODEL
    out = {}
    for r in conn.execute(
            f"SELECT l.*, {LINE_MODEL} mnow, w.work_order_no wnow,"
            " COALESCE(w.is_bulk,0) bulk FROM wo_batch_lines l"
            " LEFT JOIN work_orders w ON w.id=l.work_order_id"
            f" WHERE l.entry_id IN ({_in(ids)}) ORDER BY l.seq, l.id"):
        out.setdefault(r["entry_id"], []).append({
            "id": r["work_order_id"],
            "wo_no": str(r["wo_no"] if r["bulk"] else r["wnow"] or r["wo_no"]
                         or ""),
            "model": str(r["mnow"] or r["model_no"] or "").strip(),
            "bulk": bool(r["bulk"]), "gold": float(r["gold"] or 0),
            "small": float(r["small_stones"] or 0),
            "big": float(r["big_stones"] or 0),
            "rate": float(r["discount_rate"] or 0),
            "weight": float(r["registered_weight"] or 0),
            "wage": float(r["wage_per_gram"] or 0),
            "notes": str(r["notes"] or "")})
    return out


def operations(conn, account_id=None, entry_id=None):
    """[{eid, no, date, kind, label, by, note, lines, sets}] — الأقدم أولاً.

    `account_id`: عمليات هذا الحساب وحده، بأسطره وأطقمه هو. والطقم يدخل
    حساب دفعته، والتجميعي (0010 · 00010) «النواعم» كما قُيّد."""
    from models import stock_home
    bal = _balancing(conn)
    es = _entries(conn, bal, entry_id)
    off = _reversed(conn)
    es = [e for e in es if e["id"] not in off]
    ids = [e["id"] for e in es]
    lines, sets = _lines(conn, ids, bal), _sets(conn, ids)
    ita = stock_home.italian_account(conn)
    out = []
    for e in es:
        ln, st = lines.get(e["id"]) or [], sets.get(e["id"]) or []
        src = e["source_table"] or ""
        if src == "work_orders" and (not st or all(
                DIRECT_NOTE in s["notes"] for s in st)):
            continue            # بيعٌ مباشر أو تسوية وزن — لا رصيدٌ افتتاحي
        if not ln:
            continue
        if st:
            accs = [x["account_id"] for x in ln]
            home = next((a for a in accs if a != ita), accs[0])
            for s in st:
                s["account_id"] = (ita if s["bulk"] and ita in accs
                                   else home)
        if account_id is not None:
            ln = [x for x in ln if x["account_id"] == int(account_id)]
            st = [s for s in st if s["account_id"] == int(account_id)]
            if not ln:
                continue
        out.append({
            "eid": e["id"], "no": (e["doc_no"] or "").strip() or f"#{e['id']}",
            "date": str(e["entry_date"] or ""), "source": src,
            "kind": SETS if st else ACCOUNTS,
            "label": LABELS.get(src, "قيد يومي"),
            "by": e.get("created_by") or "",
            "note": (e.get("user_note") or "").strip(),
            "lines": ln, "sets": st})
    return out


def is_operation(conn, entry_id):
    """هل القيد رصيدٌ افتتاحي يُطبع بقالبه؟"""
    try:
        return bool(entry_id) and bool(operations(conn, entry_id=entry_id))
    except Exception:                            # noqa: BLE001
        return False


def totals(lines):
    out = {k: round(sum(x[k] for x in lines), 3) for k in (
        "gold_debit", "gold_credit", "cash_debit", "cash_credit")}
    out["gold"] = round(out["gold_debit"] - out["gold_credit"], 3)
    out["cash"] = round(out["cash_debit"] - out["cash_credit"], 2)
    return out


def accounts_summary(conn, ops=None):
    """[{account_id, code, name, ops, sets, gold_debit, …, gold, cash}] —
    ما افتُتح به كل حساب، بترتيب دليل الحسابات."""
    ops = operations(conn) if ops is None else ops
    acc = {}
    for o in ops:
        for x in o["lines"]:
            a = acc.setdefault(x["account_id"], {
                "account_id": x["account_id"], "code": x["code"],
                "name": x["name"], "eids": set(), "sets": 0, "lines": []})
            a["eids"].add(o["eid"])
            a["lines"].append(x)
        for s in o["sets"]:
            if s["account_id"] in acc and not s["bulk"]:
                acc[s["account_id"]]["sets"] += 1
    out = []
    for a in acc.values():
        ln = a.pop("lines")
        out.append(dict(a, ops=len(a.pop("eids")), **totals(ln)))
    return sorted(out, key=lambda a: str(a["code"]))
