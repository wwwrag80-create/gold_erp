"""5.12.94: الرابط والبرنامج يعملان معاً — لا يفشل أحدهما بسبب الآخر.

    python3 tools/check_link_busy.py

1. **والبرنامج يحفظ** (قفل الكتابة محجوز): كل صفحةٍ من الرابط تُفتح — لوحاته
   ومستنداته وما يُنزَّل إلى الجوال — بلا انتظارٍ ولا خطأ، ولا تحجز هي الحفظ.
2. **تسجيلٌ من جوالاتٍ عدة والبرنامج يسجّل في اللحظة نفسها**: تُسجَّل كلها،
   كلٌّ مرةً واحدة برقمه بلا تكرارٍ ولا فجوة، ويبقى الدفتر متوازناً.
"""
import datetime
import json
import os
import pathlib
import sqlite3
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qsl, unquote, urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_busy_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database import database as D  # noqa: E402
from database.database import db  # noqa: E402
from models import inventory, invoices, vouchers  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import manager_web as mweb, models_web as mw  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + (
        "" if cond else f"  [{str(info)[:1500]}]"))


DAY = datetime.date.today().isoformat()
with db() as c:
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mweb.set_ops_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
    A = add_entity(c, "عميل", "customer", username="t")
    B = add_entity(c, "عميل ثانٍ", "customer", username="t")
    add_entity(c, "مورد", "supplier", username="t",
               vat_number="311111111111113")
    inventory.create_work_orders_batch(c, [
        {"wo_no": str(100 + i), "model_no": "K", "gold": 9, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for i in range(20)], DAY, "t")
    W = [r[0] for r in c.execute("SELECT id FROM work_orders ORDER BY id")]
    SRC = c.execute("SELECT id FROM accounts WHERE code='1200'").fetchone()[0]
    invoices.create_sale(c, A, [{"work_order_id": W[0]}], DAY, "t",
                         apply_vat=False)
    vouchers.create_voucher(c, "receipt", DAY, "t", entity_id=A,
                            rows=[{"kind": "cash", "amount": 5}])

print("── 1) صفحات الرابط والبرنامج يحفظ")
with db(readonly=True) as c:
    urls = [x["u"] for x in mweb.offline_list(c, f"/m/{TOK}", True)
            if not x.get("img")]
urls += [f"/m/{TOK}/{x}" for x in ("ages?s=profit", "sec", "doc/manual/1")]
hold = sqlite3.connect(str(config.DB_PATH), isolation_level=None)
hold.execute("BEGIN IMMEDIATE")
real = D._thread_conn


def quick():
    k = real()
    k.execute("PRAGMA busy_timeout=20")      # الانتظار نفسه فشلٌ في هذا الفحص
    return k


D._thread_conn = quick
bad = []
for u in urls:
    s = urlsplit(u)
    ps = [unquote(x) for x in s.path.split("/") if x][1:]
    try:
        r = mw._handle_once("GET", ps, dict(parse_qsl(s.query)), {}, None)
        if r["code"] != 200 and "/doc/manual/" not in u:
            bad.append((u.split(TOK)[1], r["code"]))
    except Exception as e:                       # noqa: BLE001
        bad.append((u.split(TOK)[1], str(e)))
check(f"كلها تُفتح ({len(urls)} صفحة ومستنداً) بلا انتظار", not bad, bad)
hold.execute("ROLLBACK")
D._thread_conn = real

# والعكس: عرض مستندٍ لا يحجز حفظ البرنامج
from services import print_manager as pm  # noqa: E402

seen = []


def _probe(conn):
    hold.execute("PRAGMA busy_timeout=20")
    try:
        hold.execute("BEGIN IMMEDIATE")
        hold.execute("ROLLBACK")
        seen.append("ok")
    except sqlite3.OperationalError as e:
        seen.append(str(e))


D.read_first(_probe)
check("وعرض المستند لا يحجز حفظ البرنامج", seen == ["ok"]
      and "read_first" in pm.build_body.__code__.co_names
      and "read_first" in pm.build_html.__code__.co_names, seen)
hold.close()

print("── 2) جوالاتٌ عدة والبرنامج يسجّلون معاً")
CSRF = mw._csrf(TOK, SECRET)
N, res, errs = 12, [], []


def phone(k):
    for i in range(N):
        body = {"csrf": CSRF, "nonce": f"busy-{k}-{i:03d}", "party": B,
                "box": "1400", "date": DAY,
                "rows": [{"kind": "cash", "amount": 100 + k}]}
        if k == 0 and i < 10:                # وأطقمٌ تُباع
            kind, body = "sale", {
                "csrf": CSRF, "nonce": f"busy-s-{i:03d}", "party": B,
                "src": SRC, "date": DAY, "vat": False, "lines": [
                    {"no": str(105 + i), "weight": 9, "karat": 18,
                     "wage": 5}]}
        else:
            kind = "receipt"
        for _twice in range(2):              # كل عمليةٍ تُرسل مرتين
            r = mw.handle("POST", [TOK, "api", "post", kind], {}, {},
                          json.dumps(body).encode())
            j = json.loads(r["body"])
            (res if j.get("ok") else errs).append(j)


def desk():
    for i in range(N):
        try:
            with db() as c:
                vouchers.create_voucher(c, "receipt", DAY, "desk",
                                        entity_id=A, rows=[
                                            {"kind": "cash", "amount": 7}])
                time.sleep(0.01)             # حفظٌ يطول
        except Exception as e:               # noqa: BLE001
            errs.append(f"desk {e}")


t0 = time.time()
TH = [threading.Thread(target=phone, args=(k,)) for k in range(4)] + [
    threading.Thread(target=desk)]
for t in TH:
    t.start()
for t in TH:
    t.join()
check("كل ما أُرسل سُجِّل", not errs and len(res) == 4 * N * 2, errs[:4])
check("والإرسال الثاني لا يُسجَّل مرتين",
      sum(1 for r in res if r.get("again")) == 4 * N,
      sum(1 for r in res if r.get("again")))
with db(readonly=True) as c:
    nos = [r[0] for r in c.execute("SELECT voucher_no FROM vouchers"
                                   " WHERE kind='receipt' ORDER BY id")]
    sales = [r[0] for r in c.execute("SELECT invoice_no FROM invoices"
                                     " WHERE kind='sale' ORDER BY id")]
    g = c.execute("SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3),"
                  " ROUND(SUM(cash_debit)-SUM(cash_credit),2)"
                  " FROM journal_lines").fetchone()
    left = c.execute("SELECT COUNT(*) FROM work_orders WHERE"
                     " status='in_stock'").fetchone()[0]
seq = [int(x.split("-")[-1]) for x in nos]
check("بأرقامٍ متتابعة بلا تكرارٍ ولا فجوة",
      seq == list(range(1, 1 + 4 * N - 10 + N + 1)) and [
          int(x.split("-")[-1]) for x in sales] == list(range(1, 12)),
      (seq, sales))
check("والدفتر متوازن والأطقم المباعة خرجت من الخزنة",
      tuple(g) == (0.0, 0.0) and left == 20 - 11, (tuple(g), left))
check("في وقتٍ معقول", time.time() - t0 < 40, time.time() - t0)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
for b in BAD:
    print("  ✘", b)
sys.exit(1 if BAD else 0)
