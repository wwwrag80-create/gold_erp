"""عكس نوع الفاتورة (5.11.20).

    python3 tools/check_flip_invoice.py

مبيعاتٌ ← مرتجع، ومرتجعٌ ← مبيعات: بالأطقم نفسها وأوزانها وأجورها، للجهة
نفسها أو لغيرها — عمليةٌ حقيقية تتبعها حركة كل طقمٍ والأرصدة.
"""
import datetime
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="flip_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import entities, inventory, invoices, operations  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
with db() as c:
    A = entities.add_entity(c, "خالد", "customer", username="t")
    B = entities.add_entity(c, "محمد", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{9400 + i}", "model_no": "F1", "gold": 10 + i,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}
        for i in range(2)], D, "t")
    W = {r[1]: r[0] for r in c.execute("SELECT id, work_order_no FROM work_orders")}
    sale = invoices.create_sale(c, A, [{"work_order_id": W["9400"]},
                                       {"work_order_id": W["9401"]}], D, "t",
                                apply_vat=False)
    aA = entities.get_entity(c, A)["account_id"]
    aB = entities.get_entity(c, B)["account_id"]
    st = lambda: [r[0] for r in c.execute(  # noqa: E731
        "SELECT status FROM work_orders WHERE work_order_no IN ('9400','9401')"
        " ORDER BY work_order_no")]
    bal_sold = account_balance(c, aA)
    pv = operations.flip_preview(c, sale["id"])
check("يعرف النظام نوع الفاتورة وجهتها ونوعها المعاكس",
      pv["label"] == "مبيعات" and pv["to_label"] == "مرتجع"
      and pv["party"] == "خالد" and pv["items"] == 2, pv)
with db() as c:
    r1 = operations.flip_invoice(c, sale["id"], A, "t", D)
    k1 = c.execute("SELECT kind FROM invoices WHERE id=?", (r1["new_id"],)).fetchone()[0]
    check("مبيعات ← مرتجع: فاتورة مرتجع حقيقية بالأطقم نفسها",
          k1 == "sale_return" and r1["items"] == 2 and r1["label"] == "مرتجع", r1)
    check("والأطقم عادت إلى الخزنة (حركتها تبعت الفاتورة)",
          st() == ["in_stock", "in_stock"], st())
    check("ورصيد الجهة رجع صفراً (الذهب والأجور)",
          account_balance(c, aA) == (0.0, 0.0) and bal_sold != (0.0, 0.0),
          (account_balance(c, aA), bal_sold))
    try:
        operations.flip_invoice(c, sale["id"], A, "t", D)
        twice = False
    except ValueError as e:
        twice = "من قبل" in str(e)
    check("ولا تُعكس الفاتورة نفسها مرتين", twice)
with db() as c:
    r2 = operations.flip_invoice(c, r1["new_id"], B, "t", D)
    k2 = c.execute("SELECT kind, customer_id FROM invoices WHERE id=?",
                   (r2["new_id"],)).fetchone()
    check("مرتجع ← مبيعات لجهةٍ أخرى: فاتورة مبيعات لمحمد بالأطقم نفسها",
          k2[0] == "sale" and k2[1] == B and r2["to"] == "محمد", (tuple(k2), r2))
    check("والأطقم خرجت بالبيع، وعلى محمد ما بيع له",
          st() == ["sold", "sold"] and account_balance(c, aB) == bal_sold,
          (st(), account_balance(c, aB), bal_sold))
    hist = inventory.item_history(c, "9400")[1]
    kinds = [h["kind"] for h in hist]
check("وسجلّ الطقم: توريد ← مبيعات ← مرتجع ← مبيعات (كأي عمليات)",
      len(kinds) == 4 and kinds[0] == "توريد", kinds)
with db() as c:
    try:
        operations.flip_invoice(c, r2["new_id"], A, "t", D)
        wrong = False
    except ValueError:
        wrong = True
check("ولا يُرتجع من جهةٍ لا تملك الأطقم (خالد لم يعد يحملها)", wrong)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
