# -*- coding: utf-8 -*-
"""المشتريات النقدية تُرحَّل بلا بيان — مصروفاً وأصلاً ومرتجعاً (5.12.143).

    python3 tools/check_cash_note.py [مجلد_القوالب]

طلب صاحب النظام: «شاشة المشتريات النقدية مش ضروري أسجّل البيان عشان تترحّل
العملية». والقيد والكشف والسجل وقالب الطباعة لا يبقى فيها فراغٌ محيّر."""
import datetime
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="cashnote_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OUT = sys.argv[1] if len(sys.argv) > 1 else ""

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import entities, purchases  # noqa: E402
from ui import purchases_screen as ps  # noqa: E402

OK, BAD, ERR, SHOWN = [], [], [], []
D = datetime.date.today().isoformat()
USER = {"id": 1, "username": "المحاسب", "full_name": "م", "role": "admin",
        "role_local": "accountant"}


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


for n, fn in (("err", lambda _p, e, *a, **k: ERR.append(str(e))),
              ("confirm_post", lambda *a, **k: True),
              ("confirm_doc_date", lambda *a, **k: True),
              ("posted", lambda _p, m, *a, **k: SHOWN.append((m, a))),
              ("info", lambda *a, **k: None)):
    if hasattr(ps, n):
        setattr(ps, n, fn)

with db() as c:
    SUP = entities.add_entity(c, "مؤسسة الصيانة", "supplier", username="t",
                              vat_number="300000000000003")
    ASSETS = [r["code"] for r in
              purchases.purchase_accounts(c, "asset")]


def last():
    with db(readonly=True) as c:
        p = dict(c.execute("SELECT * FROM purchases ORDER BY id DESC LIMIT 1"
                           ).fetchone())
        e = dict(c.execute("SELECT * FROM journal_entries WHERE id=?",
                           (p["entry_id"],)).fetchone())
        ls = [dict(r) for r in c.execute(
            "SELECT l.*,a.name an FROM journal_lines l JOIN accounts a"
            " ON a.id=l.account_id WHERE l.entry_id=?", (p["entry_id"],))]
    return p, e, ls


def sound(p, e, ls):
    """قيدٌ متوازن، وكل سطرٍ فيه مشروح، والبيان فارغٌ كما تركه صاحبه."""
    return (not (p["description"] or "").strip()
            and abs(sum(x["cash_debit"] - x["cash_credit"] for x in ls)) < .005
            and all((x["line_desc"] or "").strip() for x in ls)
            and not e["description"].rstrip().endswith("—")
            and "None" not in e["description"]
            and p["purchase_no"] in e["description"])


print("① من شاشة البرنامج")
scr = ps.PurchasesScreen(USER)
scr.refresh()


def fill(acc=0, price=100, inv="F-1"):
    scr.supplier.setCurrentIndex(max(0, scr.supplier.findData(SUP)))
    scr.inv_no.setText(inv)
    scr.desc.clear()
    scr.account.setCurrentIndex(acc)
    scr.l_qty.setValue(1)
    scr.l_price.setValue(price)
    scr.add_line()


check("خانة البيان تقول إنه اختياري", "اختياري"
      in scr.desc.placeholderText(), scr.desc.placeholderText())
fill(1)
scr.save_purchase()
p, e, ls = last()
check("مصروفٌ بلا بيان يُرحَّل بلا رسالة", not ERR and p["amount"] == 100, ERR)
check("وقيده متوازنٌ وكل سطرٍ مشروحٌ باسم حسابه", sound(p, e, ls),
      (e["description"], [x["line_desc"] for x in ls]))
first = p["id"], p["purchase_no"], p["amount"]
scr.load_document(p["id"])
scr.l_price.setValue(50)
scr.l_qty.setValue(1)
scr.add_line()
scr.save_purchase()
p, e, ls = last()
check("ويُعدَّل بلا بيان ويبقى رقمه", not ERR and p["purchase_no"] == first[1]
      and p["amount"] == 150 and sound(p, e, ls), (ERR, p["amount"]))
fill(1, inv="F-2")
fill(2, 40, "F-2")
scr.save_purchase()
p, e, ls = last()
check("وفاتورةٌ بأكثر من حساب", not ERR and sound(p, e, ls)
      and len({x["line_desc"] for x in ls}) >= 3,
      (ERR, [x["line_desc"] for x in ls]))
fill(1, inv="")
scr.save_purchase()
check("ورقم فاتورة المورد يبقى مطلوباً حين تُخصم ضريبتها", len(ERR) == 1
      and "رقم فاتورة" in ERR[0], ERR)
ERR.clear()

print("② الأصول والمرتجع والمحرّك")
with db() as c:
    acc = ASSETS[0]
    a = purchases.create_purchase(c, "asset", SUP, "", 900, 0, D, "t",
                                  tax_treatment="exempt", account_code=acc,
                                  life_months=12)
    name = c.execute("SELECT name FROM fixed_assets ORDER BY id DESC LIMIT 1"
                     ).fetchone()[0]
p, e, ls = last()
check("أصلٌ بلا بيان: يُسجَّل باسم المورد وحسابه", sound(p, e, ls)
      and "مؤسسة الصيانة" in name and "—" in name and "()" not in name, name)
with db() as c:
    purchases.create_purchase(c, "expense", SUP, None, 30, 4.5, D, "t",
                              supplier_invoice_no="F-1", is_return=True)
p, e, ls = last()
check("ومرتجعٌ بلا بيان", sound(p, e, ls) and p["is_return"], e["description"])
with db() as c:
    purchases.create_purchase(c, "expense", SUP, "كهرباء الورشة", 30, 0, D,
                              "t", tax_treatment="exempt")
p, e, ls = last()
check("ومن كتب بياناً بقي بيانه كما كان", p["description"] == "كهرباء الورشة"
      and e["description"].endswith("— كهرباء الورشة")
      and any(x["line_desc"] == "كهرباء الورشة" for x in ls), e["description"])

print("③ يُعرض ويُطبع ويظهر في الكشف بلا فراغٍ ولا «None»")
from services import print_manager as pm  # noqa: E402

bad = []
with db(readonly=True) as c:
    ids = c.execute("SELECT id, purchase_no FROM purchases WHERE"
                    " is_deleted=0").fetchall()
for i, no in ids:
    html = str(pm.build_html("purchases", i))
    if ">None" in html or "None<" in html or no not in html:
        bad.append(no)
    if OUT:
        pathlib.Path(OUT, f"{no}.html").write_text(html, encoding="utf-8")
check("قالب الطباعة لكل فاتورة", not bad and len(ids) >= 5, bad)

print("④ من رابط المدير")
from services import models_web as mw, tax_web  # noqa: E402

base = {"op": "buy", "party": SUP, "supinv": "", "date": D,
        "itype": "standard", "pay": "credit", "kind": "expense",
        "treat": "unregistered", "life": 0, "notes": "",
        "lines": [{"acc": "5500", "qty": 1, "price": 77, "disc": 0}]}
r = tax_web.post("cash_pur", dict(base, nonce="cash-note-000001"))
p, e, ls = last()
check("يُرحَّل بلا بيان", r.get("ok") and p["amount"] == 77
      and sound(p, e, ls), r)
r = tax_web.post("cash_pur", dict(base, op="ret", nonce="cash-note-000002"))
p, e, ls = last()
check("ومرتجعه", r.get("ok") and p["is_return"] and sound(p, e, ls), r)
src = pathlib.Path(tax_web.__file__).read_text(encoding="utf-8")
check("والصفحة لا تشترطه ولا تقول «إلزامي»", "البيان (إلزامي)" not in src
      and "اكتب البيان" not in src and 'placeholder="اختياري' in src)
with db(readonly=True) as c:
    d = c.execute("SELECT ROUND(SUM(cash_debit-cash_credit),2),"
                  "ROUND(SUM(gold_debit-gold_credit),3) FROM"
                  " journal_lines").fetchone()
check("والدفتر كله متوازن", all(abs(x or 0) < .005 for x in d), tuple(d))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
for n in BAD:
    print("   ✘", n)
sys.stdout.flush()
os._exit(1 if BAD else 0)
