# -*- coding: utf-8 -*-
"""كل نوعٍ من المستندات: يُحذف فكأنه لم يكن، ويُستعاد فكأنه لم يُحذف (5.12.115).

    python3 tools/check_every_doc.py [--say]

لكل عمليةٍ في `full_seed` (نحو خمسين: مبيعات ومشتريات ضريبية وعادية
ومرتجعاتها وسندات وتسكير وصبّ وجرد وفواقد وأصول ورواتب ومقدّمات وأرصدة
افتتاحية …) لحظةَ إنشائها:

  · القيد متوازن، والمستند يطابق قيده، والخزنة تطابق الدفتر
  · **حذفها** يعيد كل جدولٍ في القاعدة كما كان قبلها، حقلاً بحقل
  · **واستعادتها** تعيده كما كان بعدها
  · وما لا يُحذف أو لا يُستعاد: رسالةٌ عربيةٌ واضحة، بلا أثر

ثم تُحذف العمليات كلها من آخرها فيعود الدفتر صفراً.
"""
import argparse
import os
import pathlib
import re
import sys
import tempfile
import time
import traceback

ap = argparse.ArgumentParser()
ap.add_argument("--say", action="store_true")
A = ap.parse_args()
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="every_doc_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
import full_seed  # noqa: E402
from database.database import db  # noqa: E402
from services import audit  # noqa: E402
from models import (coa_audit, doc_check, doc_delete, doc_restore,  # noqa: E402
                    stock_guard, wo_moves)

U = "admin"
BAD, NOTE = [], []
# سجلاتٌ تُحفظ عمداً (من فعل ماذا ومتى) — ليست من حال الدفتر
LOGS = re.compile(r"^(audit_log|doc_edits?|doc_edit_snaps|doc_numbers?|"
                  r"numbering|counters|seq.*|sqlite_.*|deleted_.*|"
                  r"app_settings|stock_guard.*|self_audit.*|doc_seq.*)")
VOLATILE = {"created_at", "updated_at", "deleted_at", "deleted_by",
            "delete_reason", "modified_at", "is_deleted"}
MONEY = """SELECT a.code, ROUND(SUM(l.gold_debit-l.gold_credit),3) g,
 ROUND(SUM(l.cash_debit-l.cash_credit),2) k FROM journal_lines l
 JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0
 JOIN accounts a ON a.id=l.account_id GROUP BY a.code
 HAVING ABS(g)>0.0005 OR ABS(k)>0.005"""


PARENTS = {"journal_entries", "invoices", "vouchers", "set_purchases",
           "purchases", "melting_ops", "tax_sales", "stocktakes"}


def snap(c):
    """الجداول كلها (الحيّ من صفوفها) بلا أختام الوقت."""
    out = {"الأرصدة": {tuple(r) for r in c.execute(MONEY)}}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE"
                          " type='table'").fetchall():
        if LOGS.match(t):
            continue
        cols = [r[1] for r in c.execute(f'PRAGMA table_info("{t}")')]
        if t == "mfg_salaries":          # راتبٌ لم يُنزَل بعد يبقى معلّقاً
            live = " WHERE is_posted=1"
        elif "is_deleted" in cols:
            live = " WHERE COALESCE(is_deleted,0)=0"
        else:                            # سطور مستندٍ محذوف: ليست حيّة
            w = [f'("{fk[3]}" IS NULL OR "{fk[3]}" IN (SELECT id FROM'
                 f' "{fk[2]}" WHERE COALESCE(is_deleted,0)=0))'
                 for fk in c.execute(f'PRAGMA foreign_key_list("{t}")')
                 if fk[2] in PARENTS]
            live = " WHERE " + " AND ".join(w) if w else ""
        keep = [x for x in cols if x not in VOLATILE]
        out[t] = {tuple(round(v, 3) if isinstance(v, float) else v
                        for v in r) for r in c.execute(
            "SELECT " + ",".join(f'"{x}"' for x in keep)
            + f' FROM "{t}"{live}')}
        out[t].add(("#", ",".join(keep)))
    return out


def diff(a, b):
    out = []
    for t in sorted({*a, *b}):
        x, y = a.get(t, set()), b.get(t, set())
        x, y = ({r for r in s if r[0] != "#"} for s in (x, y))
        if x != y:
            out.append(f"{t}: نقص {sorted(x - y, key=str)[:2]} · زاد"
                       f" {sorted(y - x, key=str)[:2]}")
    return out


def health(c):
    out = [f"قيد {r[0]} غير متوازن" for r in c.execute(
        "SELECT e.id, SUM(l.gold_debit-l.gold_credit) g,"
        " SUM(l.cash_debit-l.cash_credit) k FROM journal_entries e"
        " JOIN journal_lines l ON l.entry_id=e.id WHERE e.is_deleted=0"
        " GROUP BY e.id HAVING ABS(g)>0.0006 OR ABS(k)>0.006")]
    out += [f"{m['kind']} {m['doc']}: {'؛ '.join(m['problems'])}"
            for m in doc_check.mismatches(c, limit=50)]
    out += [f"حركة: {dict(x) if hasattr(x, 'keys') else x}"
            for x in wo_moves.irregular(c) or []]
    rep = stock_guard.report(c)
    w = rep.get("worked") or {}
    if abs(w.get("diff", w.get("gap", 0)) or 0) > .002:
        out.append(f"الخزنة تخالف الدفتر: {w}")
    out += [f"دفعة {b}" for b in rep["batches"]]
    out += [f"مكرر {b}" for b in rep["duplicates"]]
    out += [f"{t}: {d}"[:200] for s_, t, d, _ in coa_audit.audit(c)
            if s_ == coa_audit.ERROR]
    return out


def bad(what, e=None):
    BAD.append(what)
    print(f"  ✘ {what}" + (f": {type(e).__name__}: {e}" if e else ""))
    if e is not None:
        for fr in traceback.extract_tb(e.__traceback__)[-4:]:
            print(f"      {os.path.basename(fr.filename)}:{fr.lineno}"
                  f" {fr.line}")


def live(c, top=0):
    return [r[0] for r in c.execute(
        "SELECT id FROM journal_entries WHERE id>? AND is_deleted=0"
        " ORDER BY id DESC", (top,))]


def tried(c, name, fn):
    """(نجح، الاستثناء) في نقطة رجوع — والمرفوض لا يترك أثراً."""
    c.execute("SAVEPOINT t")
    try:
        fn()
        c.execute("RELEASE t")
        return None
    except Exception as e:                           # noqa: BLE001
        c.execute("ROLLBACK TO t")
        c.execute("RELEASE t")
        if not isinstance(e, ValueError) or not re.search("[ء-ي]", str(e)):
            bad(name, e)
        return e


CONN, N = [], [0, 0, 0]


def drop(c, eid):
    """الحذف كما تفعله الشاشات (`doc_delete.delete_document`)."""
    try:
        doc_delete.delete(c, eid, U)
    except ValueError as x:
        if "يُلغى من شاشته" not in str(x):
            raise
        audit.reverse_entry(c, eid, U)
        KEEP[0] = False


KEEP = [True]


def around(name, fn):
    c = CONN[0]
    top = c.execute("SELECT COALESCE(MAX(id),0) FROM journal_entries"
                    ).fetchone()[0]
    before = snap(c)
    r = fn()
    N[0] += 1
    after = snap(c)
    ids = live(c, top)
    for h in health(c):
        bad(f"بعد «{name}»: {h}")
    gone, KEEP[0] = [], True
    c.execute("SAVEPOINT back")
    for eid in ids:
        if eid in gone or not c.execute(
                "SELECT 1 FROM journal_entries WHERE id=? AND is_deleted=0",
                (eid,)).fetchone():
            continue                     # حُذف مع صاحبه
        e = tried(c, f"حذف «{name}»",
                  lambda: drop(c, eid))
        if e:
            NOTE.append(f"«{name}» لا تُحذف: {e}")
            break
        gone.append(eid)
    if not ids:
        NOTE.append(f"«{name}» بلا قيد")
        return r
    if not gone:
        c.execute("RELEASE back")
        return r
    N[1] += 1
    d = diff(before, snap(c))
    if d and live(c, top) == []:
        bad(f"حُذفت «{name}» فبقي أثرٌ: " + " | ".join(d)[:900])
    for h in health(c):
        bad(f"بعد حذف «{name}»: {h}")
    if not KEEP[0]:                      # لا استعادة لنوعها — كما كانت
        c.execute("ROLLBACK TO back")
        c.execute("RELEASE back")
        return r
    c.execute("RELEASE back")
    for eid in reversed(gone):
        if c.execute("SELECT is_deleted FROM journal_entries WHERE id=?",
                     (eid,)).fetchone()[0] == 0:
            continue
        e = tried(c, f"استعادة «{name}»",
                  lambda: doc_restore.restore(c, eid, U))
        if e:
            NOTE.append(f"«{name}» لا تُستعاد: {e}")
            raise RuntimeError(f"لا تُستعاد: {e}")
    N[2] += 1
    d = diff(after, snap(c))
    if d:
        bad(f"استُعيدت «{name}» فاختلفت: " + " | ".join(d)[:900])
    for h in health(c):
        bad(f"بعد استعادة «{name}»: {h}")
    return r


t0 = time.time()
with db() as c:
    CONN.append(c)
    ids = full_seed.seed(c, around=around)

# ══ 5.12.119: ما كانت استعادته تُرفض ══
from models import invoices, set_purchases  # noqa: E402
from models import inventory as inv  # noqa: E402

DAY = time.strftime("%Y-%m-%d")


def weight_line(c, sale=True, more=()):
    """فاتورةٌ فيها سطر ذهبٍ بالوزن بلا باركود — كما ترحّلها الشاشة."""
    no = inv.next_weight_label(c)
    wo = inv.create_direct_stock(c, no, 33.0, 0, 0, .5, 20, DAY, U) if sale \
        else inv.create_return_stub(c, no, 21.5, 0, 0, .5, 14, U)
    cart = [{"work_order_id": wo["id"],
             "weight": float(wo["registered_weight"])}] + [
        {"work_order_id": ids["W"][n], "weight": w} for n, w in more]
    fn = invoices.create_sale if sale else invoices.create_sale_return
    return fn(c, ids["A"], cart, DAY, U, apply_vat=False)


def spare(c):
    """طقمٌ في الخزنة بوزنه كله."""
    r = c.execute("SELECT work_order_no n, registered_weight w FROM"
                  " work_orders WHERE status='in_stock' AND is_deleted=0 AND"
                  " is_bulk=0 AND work_order_no GLOB '7[0-9][0-9]' ORDER BY id"
                  " LIMIT 1").fetchone()
    return r["n"], float(r["w"])


def vault_buy(c, *lines):
    return set_purchases.create_purchase(
        c, ids["S"], DAY, f"V-{N[0]}-{lines[0][:2]}", [
            {"wo_no": n, "registered": w, "weight": w, "karat": k, "wage": 9,
             "model_no": "M1"} for n, w, k in lines], U, mode="vault",
        vat=False)


MORE = [("بيعٌ بالوزن بلا باركود", lambda c: weight_line(c)),
        ("مرتجعٌ بالوزن بلا باركود", lambda c: weight_line(c, False)),
        ("بيعٌ بالوزن ومعه طقمٌ و0010",
         lambda c: weight_line(c, True, [spare(c), ("0010", 2.5)])),
        ("مشترياتٌ عادية: طقمان إلى الخزنة",
         lambda c: vault_buy(c, ("9101", 12.345, 18), ("9102", 7.5, 21))),
        ("مشترياتٌ عادية: طقمٌ و0010",
         lambda c: vault_buy(c, ("9103", 4.4, 18), ("0010", 6.25, 18)))]
with db() as c:
    CONN[0] = c
    for name, fn in MORE:
        was = N[2]
        try:
            around(name, lambda: fn(c))
        except Exception as e:                       # noqa: BLE001
            bad(name, e)
        if N[2] == was:
            bad(f"«{name}» لم تُستعد")
    # رقمٌ أُدخل من جديد بعد حذف فاتورته: يُرفض بسببه وبلا أثر
    r = vault_buy(c, ("9200", 3, 18))
    eid = c.execute("SELECT entry_id FROM set_purchases WHERE id=?",
                    (r["id"],)).fetchone()[0]
    drop(c, eid)
    r2 = vault_buy(c, ("9200", 5, 18))
    s0 = snap(c)
    e = tried(c, "رقمٌ أُدخل من جديد", lambda: doc_restore.restore(c, eid, U))
    if e is None or "9200" not in str(e) or diff(s0, snap(c)):
        bad(f"استعادة رقمٍ أُدخل من جديد: {e} {diff(s0, snap(c))}")
    drop(c, c.execute("SELECT entry_id FROM set_purchases WHERE id=?",
                      (r2["id"],)).fetchone()[0])
    doc_restore.restore(c, eid, U)       # وبعد حذف الجديد تُستعاد
    for h in health(c):
        bad(f"بعد استعادة 9200: {h}")
    names = {d["eid"]: d["label"] for d in doc_restore.deleted_docs(c)}
    if eid in names:
        bad("المستعاد ما زال في قائمة المحذوفات")
with db(readonly=True) as c:             # عجز خزينة التصنيع يُرحَّل (كان يُرفض)
    if not c.execute(
            "SELECT 1 FROM journal_lines l JOIN journal_entries e ON"
            " e.id=l.entry_id AND e.source_table='stocktakes' JOIN accounts a"
            " ON a.id=l.account_id WHERE a.code='5130' AND l.gold_debit>0 AND"
            " e.source_id=?", (ids["count_1"]["id"],)).fetchone():
        bad("عجز جرد خزينة التصنيع لم يُرحَّل")
for name, why in ids["skipped"]:
    bad(f"لم تكتمل «{name}»: {why}")

# ══ حذف الكل من آخره ══
left = {}
with db() as c:
    for rnd in range(4):
        for eid in live(c):
            e = tried(c, f"حذف القيد {eid}",
                      lambda: drop(c, eid))
            if e:
                left[eid] = str(e)
            else:
                left.pop(eid, None)
    h = health(c)
    money = c.execute(MONEY).fetchall()
    n = len(live(c))
for x in h:
    bad(f"بعد حذف الكل: {x}")
if not n and money:
    bad(f"حُذف الكل وبقيت أرصدة: {[tuple(r) for r in money]}")
if n:
    NOTE.append(f"بقي {n} قيداً: " + " · ".join(
        f"{k}: {v[:110]}" for k, v in list(left.items())[:6]))
if A.say or BAD:
    for x in NOTE:
        print("  ·", x)
print(f"── {N[0]} عملية · حُذف منها {N[1]} واستُعيد {N[2]} ·"
      f" {time.time() - t0:.0f}ث")
print("✔ الحذف والاستعادة سليمان لكل نوع" if not BAD
      else f"✘ {len(BAD)} خللاً")
sys.stdout.flush()
os._exit(1 if BAD else 0)
