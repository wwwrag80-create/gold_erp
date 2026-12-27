"""مئات العمليات العشوائية، والدفتر يُفحص بعد كل خطوة (5.12.115).

    python3 tools/check_random_ops.py [--seed N] [--n 130] [--trace]

بدوالّ البرنامج نفسها: مبيعات ومرتجعات ومشتريات ومرتجعها وسندات وقيود
وتسكيرات وتوريد وتسويات وفواقد وصبّ وجرد — تُنشأ وتُعدَّل وتُنقل وتُعكس
وتُدمج وتُحذف وتُستعاد بترتيبٍ عشوائي وتواريخ عشوائية. بعد **كل خطوة**:

  · كل قيدٍ متوازن، وكل مستندٍ يطابق قيده (`doc_check`)
  · حالة كل طقمٍ ووزنه كما تقول سلسلة حركته، ولا حركة غير منتظمة
  · الخزنة تطابق الدفتر (حارس المخزون)، وصناديق الكسر تطابق أعيرتها
  · المرفوض لا يترك أثراً، و«أنشئ ثم احذف» و«احذف ثم استعد» و«عدّل بلا
    تغيير» تُعيد الدفتر كما كان **رقماً برقم**
  · لا خطأ برمجيّ: الرفض برسالةٍ عربية (ValueError) وحدها

وفي الآخر تُحذف العمليات كلها فيعود الدفتر إلى نقطة بدايته.
"""
import argparse
import datetime
import os
import pathlib
import random
import subprocess
import sys
import tempfile
import time
import traceback

ap = argparse.ArgumentParser()
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--n", type=int, default=130)
ap.add_argument("--trace", action="store_true")
ap.add_argument("--tie", action="store_true",
                help="كل العمليات في الثانية نفسها (بلا ساعةٍ بينها)")
ap.add_argument("--seeds", default="11,12,13,14")
A = ap.parse_args()
if not A.seed:
    ps = [subprocess.Popen([sys.executable, __file__, "--seed", s, "--n",
                            str(A.n)], stdout=subprocess.PIPE,
                           stderr=subprocess.STDOUT, text=True,
                           encoding="utf-8", errors="replace")
          for s in A.seeds.split(",")]
    rc = 0
    for p in ps:
        print(p.communicate()[0], end="")
        rc = rc or p.returncode
    print("\nالنتيجة:", "✔ الدفتر سليم بعد كل خطوة" if not rc else "✘")
    sys.exit(1 if rc else 0)

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="rnd_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = "on"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402
for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import (coa_audit, doc_check, doc_delete, doc_restore,  # noqa
                    editing, fixing, inventory, invoices, journal, melting,
                    operations, stock_guard, stocktake, vouchers, wo_moves,
                    workshop_losses as wl)
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402

R = random.Random(A.seed)
U = "admin"
TODAY = datetime.date.today()
DOCS = ("invoices", "vouchers", "fixing_ops", "melting_ops",
        "workshop_losses", "stocktakes")
BAD, COUNT, REFUSED = [], {}, {}
GUARDED, LAST = [], [""]


def day(lo=0, hi=40):
    return (TODAY - datetime.timedelta(days=R.randint(lo, hi))).isoformat()


def snap(c):
    s = {"أرصدة": {r[0]: (round(r[1], 3), round(r[2], 2)) for r in c.execute(
        "SELECT a.code, SUM(l.gold_debit-l.gold_credit) g,"
        " SUM(l.cash_debit-l.cash_credit) k FROM journal_lines l"
        " JOIN journal_entries e ON e.id=l.entry_id AND e.is_deleted=0"
        " JOIN accounts a ON a.id=l.account_id GROUP BY a.code")
        if abs(r[1]) > .0006 or abs(r[2]) > .006}}
    s["أطقم"] = {r[0]: tuple(r)[1:] for r in c.execute(
        "SELECT work_order_no, status, ROUND(gold_weight,3),"
        " ROUND(small_stones,3), ROUND(big_stones,3),"
        " ROUND(registered_weight,3),"
        " ROUND(COALESCE(remaining_weight, registered_weight),3)"
        " FROM work_orders WHERE is_deleted=0")}
    s["كسر"] = {r[0]: r[1] for r in c.execute(
        "SELECT karat, ROUND(SUM(actual_delta),3) w FROM scrap_moves"
        " WHERE is_deleted=0 GROUP BY karat") if abs(r[1] or 0) > .0006}
    if c.execute("SELECT 1 FROM sqlite_master WHERE name='doc_reversals'"
                 ).fetchone():
        s["إلغاء"] = {r[0]: r[1] for r in c.execute(
            "SELECT src_entry_id, rev_entry_id FROM doc_reversals")}
    else:
        s["إلغاء"] = {}
    for t in DOCS:
        s[t] = {"عدد": c.execute(f"SELECT COUNT(*) FROM {t} WHERE"
                                 " is_deleted=0").fetchone()[0]}
    return s


def diff(a, b):
    return {k: {x: (a[k].get(x), b[k].get(x)) for x in {*a[k], *b[k]}
                if a[k].get(x) != b[k].get(x)}
            for k in a if a[k] != b[k]}


KNOWN = set()


def health(c):
    """عيوب الدفتر الآن (ما لم يُذكر من قبل)."""
    out = [f"قيد {r[0]} غير متوازن ({r[1]:.3f} ذهب · {r[2]:.2f} نقد)"
           for r in c.execute(
               "SELECT e.id, SUM(l.gold_debit-l.gold_credit) g,"
               " SUM(l.cash_debit-l.cash_credit) k FROM journal_entries e"
               " JOIN journal_lines l ON l.entry_id=e.id WHERE"
               " e.is_deleted=0 GROUP BY e.id HAVING ABS(g)>0.0006 OR"
               " ABS(k)>0.006")]
    out += [f"{m['kind']} {m['doc']}: {'؛ '.join(m['problems'])}"
            for m in doc_check.mismatches(c, limit=50)]
    out += [f"حركة غير منتظمة: {dict(x) if hasattr(x, 'keys') else x}"
            for x in (wo_moves.irregular(c) or [])]
    c.execute("SAVEPOINT chk")
    out += [f"حالة الطقم {x}" for x in wo_moves.resync(c)]
    c.execute("ROLLBACK TO chk")
    c.execute("RELEASE chk")
    rep = stock_guard.report(c)
    w = rep.get("worked") or {}
    gap = w.get("diff", w.get("gap", 0)) if isinstance(w, dict) else 0
    if abs(gap or 0) > .002:
        out.append(f"الخزنة تخالف الدفتر: {w}")
    out += [f"دفعة: {b}" for b in rep["batches"]]
    out += [f"باركود مكرر: {b}" for b in rep["duplicates"]]
    # الكسر: أرصدة صناديقه في الدفتر = أعيرته (مكافئ 18)
    # وصندوق كل عيارٍ (1310 …) بحركته
    gl = c.execute(
        "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0) FROM"
        " journal_lines l JOIN journal_entries e ON e.id=l.entry_id AND"
        " e.is_deleted=0 JOIN accounts a ON a.id=l.account_id"
        " WHERE a.code IN ('1310','1320','1330','1340')").fetchone()[0]
    sc = c.execute("SELECT COALESCE(SUM(actual_delta*karat/18.0),0) FROM"
                   " scrap_moves WHERE is_deleted=0").fetchone()[0]
    if abs(gl - sc) > .05:
        out.append(f"صناديق الكسر {gl:.3f} والأعيرة {sc:.3f}")
    out += [f"{t}: {d}"[:200] for s_, t, d, _ in coa_audit.audit(c)
            if s_ == coa_audit.ERROR]
    new = [x for x in out if x not in KNOWN]
    KNOWN.update(new)
    return new


with db() as c:
    P = [add_entity(c, f"محل {n}", "customer", username=U)
         for n in ("الياسمين", "النخبة", "الفرح")]
    SUP = add_entity(c, "مورد أول", "supplier", username=U,
                     vat_number="311111111111113")
    inventory.create_work_orders_batch(c, [
        {"wo_no": str(100 + i), "model_no": f"M{i % 4}",
         "gold": round(R.uniform(3, 30), 2),
         "small_stones": round(R.choice((0, .15, .3)), 2),
         "big_stones": R.choice((0, .5)), "wage_per_gram": R.choice((8, 12))}
        for i in range(24)], day(41, 45), U)
    inventory.create_work_orders_batch(c, [
        {"wo_no": "0010", "model_no": "", "gold": 900, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 3}], day(41, 45), U)
    journal.manual_entry(c, day(41, 45), "تمويل", [
        {"account_id": acc_id(c, "1400"), "cash_debit": 90000},
        {"account_id": acc_id(c, "3110"), "cash_credit": 90000}], U)
    vouchers.create_voucher(c, "receipt", day(41, 45), U, entity_id=P[0],
                            rows=[{"kind": "gold", "weight": 400,
                                   "karat": 18},
                                  {"kind": "gold", "weight": 300,
                                   "karat": 21}])
with db() as c:
    h0 = health(c)
    BASE = snap(c)
    BASE_IDS = {r[0] for r in c.execute("SELECT id FROM journal_entries")}
if h0:
    print("  ✘ قبل البدء:", h0)
    BAD += h0
NEXT = [500]


# ══ العمليات — كلٌّ يعيد وصفاً قصيراً ══
def one(c, sql, *a):
    r = c.execute(sql, a).fetchall()
    if not r:
        raise ValueError("لا شيء بعد")
    x = R.choice(r)
    LAST[0] = str(dict(x))[:300]
    return x


def pick(c, sql):
    r = c.execute(sql).fetchall()
    return R.choice(r) if r else None


def inv(c, extra=""):
    return one(c, "SELECT * FROM invoices WHERE is_deleted=0 " + extra)


def vou(c):
    return one(c, "SELECT * FROM vouchers WHERE is_deleted=0 AND entry_id"
               f" NOT IN ({','.join(map(str, BASE_IDS))})")


def stock(c, k):
    r = c.execute("SELECT id FROM work_orders WHERE is_deleted=0 AND"
                  " status='in_stock' AND work_order_no<>'0010'").fetchall()
    return [{"work_order_id": x[0]} for x in R.sample(r, min(k, len(r)))]


def bulk(c):
    w = c.execute("SELECT id FROM work_orders WHERE work_order_no='0010'"
                  " AND is_deleted=0").fetchone()
    return [{"work_order_id": w[0], "weight": round(R.uniform(1, 25), 2),
             "wage_override": R.choice((2, 3.5))}] if w else []


def sold_to(c, ent, k, purchase=0):
    r = c.execute(
        "SELECT DISTINCT it.work_order_id w FROM invoice_items it JOIN"
        " invoices i ON i.id=it.invoice_id JOIN work_orders o ON"
        " o.id=it.work_order_id WHERE i.is_deleted=0 AND i.kind='sale' AND"
        " i.customer_id=? AND o.status<>'in_stock' AND o.is_deleted=0",
        (ent,)).fetchall()
    return [{"work_order_id": x[0]} for x in R.sample(r, min(k, len(r)))]


def disc():
    return R.choice((None, None, {"cash": round(R.uniform(1, 9), 2)}))


def op_sale(c):
    cart = stock(c, R.randint(1, 4)) + (bulk(c) if R.random() < .4 else [])
    r = invoices.create_sale(c, R.choice(P), cart, day(), U, apply_vat=False,
                             description=R.choice(("", "بيان")),
                             discount=disc())
    return f"بيع {r['invoice_no']}"


def op_return(c):
    e = R.choice(P)
    cart = sold_to(c, e, R.randint(1, 3)) + (
        bulk(c) if R.random() < .3 else [])
    r = invoices.create_sale_return(c, e, cart, day(0, 15), U,
                                    apply_vat=False)
    return f"مرتجع {r['invoice_no']}"


def op_buy(c):
    r = c.execute(
        "SELECT id FROM work_orders WHERE is_deleted=0 AND status<>'in_stock'"
        " AND work_order_no<>'0010' ORDER BY id").fetchall()
    cart = [{"work_order_id": x[0], "wage_override": 5}
            for x in R.sample(r, min(2, len(r)))]
    r = invoices.create_purchase(c, SUP, cart, day(0, 15), U,
                                 apply_vat=False)
    return f"مشتريات {r['invoice_no']}"


def op_buy_ret(c):
    r = invoices.create_purchase_return(c, SUP, stock(c, 2), day(0, 15), U,
                                        apply_vat=False)
    return f"مرتجع مشتريات {r['invoice_no']}"


def rows():
    out = [{"kind": "gold", "weight": round(R.uniform(1, 20), 2),
            "karat": R.choice((18, 21, 22, 24)),
            "notes": R.choice(("", "كسر"))} for _ in range(R.randint(0, 3))]
    if R.random() < .6 or not out:
        out.append({"kind": "cash", "amount": round(R.uniform(5, 900), 2)})
    return out


def op_voucher(c):
    r = vouchers.create_voucher(
        c, R.choice(("receipt", "payment")), day(), U,
        entity_id=R.choice(P + [SUP]), rows=rows(),
        disc_cash=R.choice((0, 0, 3)), notes=R.choice(("", "دفعة")))
    return f"سند {r.get('voucher_no') if isinstance(r, dict) else r}"


def lines(c):
    x = round(R.uniform(5, 700), 2)
    a_, b_ = R.sample(["1400", "1500", "5810", "5830", "3110"], 2)
    return [{"account_id": acc_id(c, a_), "cash_debit": x},
            {"account_id": acc_id(c, b_), "cash_credit": x}]


def op_manual(c):
    return f"قيد {journal.manual_entry(c, day(), 'قيد عشوائي', lines(c), U)}"


def op_fix(c):
    fixing.create_fixing(c, R.choice(P), round(R.uniform(1, 9), 2),
                         R.choice((210, 233.5)), day(), U,
                         kind=R.choice(("gold", "cash", "both")))
    return "تسكير"


def op_supply(c):
    k = R.randint(1, 3)
    inventory.create_work_orders_batch(c, [
        {"wo_no": str(NEXT[0] + i), "model_no": "N1",
         "gold": round(R.uniform(3, 20), 2), "small_stones": .1,
         "big_stones": 0, "wage_per_gram": 9} for i in range(k)], day(), U)
    NEXT[0] += k
    return f"توريد {k}"


def op_supply_edit(c):
    w = one(c, "SELECT * FROM work_orders WHERE is_deleted=0 AND entry_id"
            " IS NOT NULL AND work_order_no<>'0010'")
    inventory.edit_supply_item(c, w["id"], round(R.uniform(3, 25), 2), .2,
                               R.choice((0, .4)), U)
    return f"تعديل توريد {w['work_order_no']}"


def op_supply_del(c):
    w = one(c, "SELECT * FROM work_orders WHERE is_deleted=0 AND entry_id"
            " IS NOT NULL AND CAST(work_order_no AS INT)>=500")
    inventory.delete_supply_item(c, w["id"], U)
    return f"حذف توريد {w['work_order_no']}"


def op_adjust(c):
    w = one(c, "SELECT * FROM work_orders WHERE is_deleted=0 AND"
            " status='in_stock' AND work_order_no<>'0010'")
    inventory.adjust_or_delete_wo(c, w["id"], U,
                                  new_gold=round(R.uniform(3, 25), 2),
                                  new_small=.1, new_big=0)
    return f"تسوية {w['work_order_no']}"


def op_loss(c):
    la = [x["id"] for x in wl.accounts(c) if x["code"] not in ("1200",
                                                               "1210")]
    wl.create_loss(c, R.choice(la), 0, day(), U,
                   kind=R.choice(("payment", "receipt")),
                   karat=R.choice((18, 21, 24)),
                   actual_weight=round(R.uniform(.1, 3), 2))
    return "فاقد"


def op_melt(c):
    ln = [{"karat": R.choice((18, 21)), "weight": round(R.uniform(1, 9), 2)}]
    if R.random() < .5:
        melting.create_disbursement(c, ln, day(), U)
        return "صرف للصب"
    melting.create_receipt(c, ln, day(), U)
    return "استلام من الصب"


def op_edit_inv(c):
    i = inv(c)
    cart = operations._invoice_cart(c, i["id"])
    how = R.choice(("wage", "add", "drop", "move", "date"))
    kw = {}
    LAST[0] = f"{i['invoice_no']} {i['kind']} {i['trade']} {how}"
    if how == "wage":
        cart[0]["wage_override"] = R.choice((4, 15))
    elif how == "add":
        cart += stock(c, 1) if i["kind"] == "sale" else bulk(c)
    elif how == "drop":
        cart = cart[1:]
    elif how == "move":
        kw["entity_id"] = R.choice(P)
    else:
        kw["invoice_date"] = day()
    invoices.update_invoice(c, i["id"], cart, U, **kw)
    return f"تعديل {i['invoice_no']} ({how})"


def op_edit_items(c):
    i = inv(c)
    cart = operations._invoice_cart(c, i["id"])
    cart = cart[:-1] if R.random() < .5 else cart + stock(c, 1)
    operations.edit_invoice_items(c, i["id"], cart, U)
    return f"تعديل بنود {i['invoice_no']}"


def op_edit_vou(c):
    v = vou(c)
    vouchers.update_voucher(c, v["id"], U, kind=R.choice(
        (None, "receipt", "payment")), entity_id=R.choice(P), rows=rows(),
        voucher_date=R.choice((None, day())))
    return f"تعديل {v['voucher_no']}"


def op_edit_fix(c):
    f_ = one(c, "SELECT * FROM fixing_ops WHERE is_deleted=0")
    fixing.edit_fixing(c, f_["id"], U, R.choice(P),
                       round(R.uniform(1, 9), 2), 215, day(),
                       kind=R.choice(("gold", "cash", "both")))
    return f"تعديل {f_['op_no']}"


def man(c):
    return one(c, "SELECT * FROM journal_entries WHERE is_deleted=0 AND"
               " source_table='manual' AND id NOT IN"
               f" ({','.join(map(str, BASE_IDS))})")


def op_edit_man(c):
    e = man(c)
    editing.repost_manual(c, e["id"], day(), "قيد معدَّل", lines(c), U)
    return f"تعديل قيد {e['doc_no']}"


def op_transfer(c):
    i = inv(c)
    operations.transfer_invoice(c, i["id"], R.choice(P), U)
    return f"نقل {i['invoice_no']}"


def op_transfer_v(c):
    v = vou(c)
    operations.transfer_voucher(c, v["id"], R.choice(P), U)
    return f"نقل {v['voucher_no']}"


def op_flip(c):
    i = inv(c)
    operations.flip_invoice(c, i["id"], i["customer_id"], U)
    return f"عكس نوع {i['invoice_no']}"


def op_flip_kind(c):
    i = inv(c)
    operations.flip_invoice_kind(c, i["id"], U)
    return f"تحويل نوع {i['invoice_no']}"


def op_flip_v(c):
    v = vou(c)
    operations.flip_voucher(c, v["id"], v["customer_id"], U)
    return f"عكس نوع {v['voucher_no']}"


def op_merge(c):
    i = inv(c)
    o = c.execute("SELECT id FROM invoices WHERE is_deleted=0 AND kind=? AND"
                  " customer_id=?", (i["kind"], i["customer_id"])).fetchall()
    ids = [x[0] for x in o][:3]
    if len(ids) < 2:
        raise ValueError("لا فاتورتان")
    operations.merge_invoices(c, ids, U)
    return "دمج"


def op_resell(c):
    i = inv(c, "AND kind='sale_return'")
    operations.resell_return(c, i["id"], R.choice(P), U)
    return f"بيع مرتجع {i['invoice_no']}"


OPS = [(op_sale, 14), (op_return, 8), (op_buy, 3), (op_buy_ret, 3),
       (op_voucher, 9), (op_manual, 3), (op_fix, 4), (op_supply, 4),
       (op_supply_edit, 5), (op_supply_del, 2), (op_adjust, 3), (op_loss, 3),
       (op_melt, 3), (op_edit_inv, 14), (op_edit_items, 4), (op_edit_vou, 7),
       (op_edit_fix, 3), (op_edit_man, 3), (op_transfer, 3),
       (op_transfer_v, 3), (op_flip, 3), (op_flip_kind, 3), (op_flip_v, 2),
       (op_merge, 3), (op_resell, 3)]
PURE = {op_sale, op_return, op_buy, op_buy_ret, op_voucher, op_manual,
        op_fix, op_supply, op_loss, op_melt, op_flip, op_flip_v, op_resell}


def bug(what, e=None):
    BAD.append(what)
    print(f"  ✘ {what}" + (f": {type(e).__name__}: {e}" if e else ""))
    if e is not None:
        tb = traceback.extract_tb(e.__traceback__)
        for fr in tb[-4:]:
            print(f"      {os.path.relpath(fr.filename, ROOT)}:{fr.lineno}"
                  f" {fr.line}")


def run(name, fn):
    """(نجح، النتيجة) — والمرفوض لا يترك أثراً (معاملةٌ واحدة)."""
    try:
        with db() as c_:
            r = fn(c_)
        COUNT[name] = COUNT.get(name, 0) + 1
        return True, r
    except ValueError as e:
        if "كانت العملية ستجعل رصيد" in str(e) \
                and "حركة الأطقم" not in str(e):
            # الحارس منع خللاً: العملية نفسها حسبت خطأً — عيبٌ لا رفض
            GUARDED.append((name, LAST[0], str(e)))
        why = " / ".join(x for x in str(e).split("\n") if x.strip())[:330]
        REFUSED.setdefault((name, why[:40]), why)
        return False, str(e)
    except Exception as e:                           # noqa: BLE001
        bug(name, e)
        return False, ""


def view(fn):
    with db() as c_:
        return fn(c_)


def after(step, what):
    h = view(health)
    for x in h:
        bug(f"[{step}] بعد «{what}»: {x}")
    return not h


def same(step, what, s0):
    d = diff(s0, view(snap))
    if d:
        bug(f"[{step}] {what}: {str(d)[:500]}")


def tick():
    """ساعةٌ بين العمليات: العمليات هنا مئاتٌ في الثانية، وعند المستخدم
    بينها دقائق — وترتيب السلسلة بوقت التسجيل."""
    if A.tie:
        return
    import sqlite3
    k = sqlite3.connect(str(config.DB_PATH))
    for t in ("invoices", "wo_weight_edits"):
        k.execute(f"UPDATE {t} SET created_at="
                  "datetime(created_at,'-60 seconds')")
    try:
        k.execute("DELETE FROM sg_touch")
    except sqlite3.OperationalError:
        pass
    k.commit()
    k.close()


t0 = time.time()
for step in range(A.n):
    tick()
    if len(BAD) > 6:
        break
    if step and R.random() < .22:        # حذف مستندٍ — ونصفه يُستعاد
        e = view(lambda c_: pick(
            c_, "SELECT id, doc_no, source_table s FROM journal_entries"
            " WHERE is_deleted=0 AND doc_no NOT LIKE '%محذوف%' AND id NOT IN"
            f" ({','.join(map(str, BASE_IDS))})"))
        if not e:
            continue
        s0 = view(snap)
        what = f"حذف {e['doc_no']} ({e['s']})"
        try:
            doc_delete.delete_document(e["id"], U)
            COUNT["حذف"] = COUNT.get("حذف", 0) + 1
        except ValueError as x:
            REFUSED.setdefault(("حذف", str(x)[:40]),
                               str(x).replace("\n", " / ")[:330])
            same(step, f"رُفض {what} وترك أثراً", s0)
            continue
        except Exception as x:                       # noqa: BLE001
            bug(what, x)
            continue
        if A.trace:
            print(step, what)
        if not after(step, what):
            continue
        if R.random() < .5:
            try:
                doc_restore.restore_document(e["id"], U)
                COUNT["استعادة"] = COUNT.get("استعادة", 0) + 1
            except ValueError as x:
                REFUSED.setdefault(("استعادة", str(x)[:40]),
                                   str(x).replace("\n", " / ")[:330])
                continue
            except Exception as x:                   # noqa: BLE001
                bug(f"استعادة {what}", x)
                continue
            same(step, f"{what} ثم استعادته", s0)
            after(step, f"استعادة {what}")
        continue
    fn = R.choices([o for o, _ in OPS], [w for _, w in OPS])[0]
    name = fn.__name__[3:]
    s0 = view(snap)
    top = view(lambda c_: c_.execute(
        "SELECT COALESCE(MAX(id),0) FROM journal_entries").fetchone()[0])
    ok, r = run(name, fn)
    if A.trace:
        print(step, name, ok, r if ok else str(r)[:90])
    if not ok:
        same(step, f"رُفض {name} وترك أثراً", s0)
        continue
    if not after(step, r):
        continue
    if fn in PURE and R.random() < .35:  # أنشئ ثم احذف = كأنه لم يكن
        new = view(lambda c_: [x[0] for x in c_.execute(
            "SELECT id FROM journal_entries WHERE id>? AND is_deleted=0"
            " ORDER BY id DESC", (top,))])
        try:
            for eid in new:
                doc_delete.delete_document(eid, U)
        except ValueError as x:
            bug(f"[{step}] «{r}» لا تُحذف فور إنشائها: {x}")
            continue
        except Exception as x:                       # noqa: BLE001
            bug(f"[{step}] حذف «{r}»", x)
            continue
        COUNT["أنشئ ثم احذف"] = COUNT.get("أنشئ ثم احذف", 0) + 1
        same(step, f"«{r}» ثم حذفها", s0)
        after(step, f"حذف {r}")
    elif name in ("sale", "return", "buy") and R.random() < .5:
        # حفظ التعديل بلا تغييرٍ لا يحرّك شيئاً
        s1 = view(snap)

        def again(c_):
            i = c_.execute("SELECT * FROM invoices WHERE is_deleted=0"
                           " ORDER BY id DESC LIMIT 1").fetchone()
            invoices.update_invoice(
                c_, i["id"], operations._invoice_cart(c_, i["id"]), U,
                discount=invoices.discount_of(i))
            return i["invoice_no"]
        ok, r2 = run("حفظٌ بلا تغيير", again)
        if not ok:
            bug(f"[{step}] تعديل «{r}» بلا تغيير رُفض: {r2}")
        same(step, f"تعديل «{r}» بلا تغيير", s1)
        after(step, f"تعديل {r}")

# ══ حذف كل ما أُنشئ — فيعود الدفتر كما بدأ ══
left = []


def undo_supply(c_):
    """أوزان ما وُرِّد قبل البدء تُعاد إلى أصلها بتعديل التوريد نفسه."""
    for r_ in c_.execute("SELECT * FROM work_orders WHERE is_deleted=0 AND"
                         " work_order_no<>'0010'").fetchall():
        o = BASE["أطقم"].get(r_["work_order_no"])
        if o and abs(o[4] - float(r_["registered_weight"])) > .0005:
            inventory.edit_supply_item(c_, r_["id"], *o[1:4], U)


if not BAD:
    for _ in range(12):
        ids = view(lambda c_: [x[0] for x in c_.execute(
            "SELECT id FROM journal_entries WHERE is_deleted=0 AND id NOT IN"
            f" ({','.join(map(str, BASE_IDS))}) ORDER BY entry_date DESC,"
            " id DESC")])
        left = []
        if not ids:
            break
        for eid in ids:
            try:
                doc_delete.delete_document(eid, U)
            except ValueError as x:
                left.append(f"{eid}: {str(x)[:400]}")
            except Exception as x:                   # noqa: BLE001
                bug(f"حذف القيد {eid} في الختام", x)
        after("ختام", "حذف الكل")
        if len(left) == len(ids):
            ok, r = run("إعادة الأوزان", undo_supply)
            if not ok or view(lambda c_: c_.execute(
                    "SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0"
                    " AND id NOT IN (" + ",".join(map(str, BASE_IDS))
                    + ")").fetchone()[0]) == len(ids):
                left = [] if ok and not diff(BASE, view(snap)) else left
                break
    ok, r = run("إعادة الأوزان", undo_supply)
    d = diff(BASE, view(snap))
    # تسويةٌ ثم تعديل توريدٍ قد يوزّعان الوزن نفسه بين ذهبٍ وأحجار غير
    # توزيعه الأول: العبرة بالحالة والوزن المقيد والباقي
    if "أطقم" in d:
        d["أطقم"] = {k: v for k, v in d["أطقم"].items() if None in v
                     or (v[0][0],) + v[0][4:] != (v[1][0],) + v[1][4:]}
        if not d["أطقم"]:
            del d["أطقم"]
    # حركاتٌ متشابكة (نُقلت فاتورةٌ بعد أن رُدّ بعض أطقمها): لا يُحذف مستندٌ
    # منها وحده بسببٍ يُذكر بأسماء أطقمه — والدفتر سليم (`after` أعلاه)
    known = ("غير منتظمة", "عُكس بالمستند", "تابعٌ لتعديل توريده",
             "تسويةٌ أحدث", "خرج بفاتورةٍ", "تصحيح وزن توريده",
             "تسوية وزنٍ مسجّلة", "له حركة بيعٍ أو مرتجع")
    odd = [x for x in left if not any(k in x for k in known)]
    if left and not odd:
        print(f"  · بقي {len(left)} مستنداً متشابكاً لا يُحذف وحده")
    elif left:
        bug(f"بقي {len(left)} قيداً لا يُحذف: {odd[:3]}")
    elif d:
        bug(f"بعد حذف الكل بقي أثر: {str(d)[:600]}")
for n_, l_, w_ in GUARDED:
    # الحارس أوقف خللاً في الحساب بلا سببٍ في مُدخل المستخدم: عيبٌ في العملية
    BAD.append(n_)
    print(f"  ✘ رفضها الحارس بلا سببٍ مفهوم — {n_}: {l_}\n     {w_[:420]}")
print(f"── البذرة {A.seed}: {sum(COUNT.values())} عملية · "
      + " · ".join(f"{k} {v}" for k, v in sorted(COUNT.items()))
      + f" · {time.time() - t0:.0f}ث"
      + ("" if BAD else " ✔"))
if A.trace:
    for (k, _), v in REFUSED.items():
        print(f"   رُفض {k}: {v}")
sys.stdout.flush()
os._exit(1 if BAD else 0)
