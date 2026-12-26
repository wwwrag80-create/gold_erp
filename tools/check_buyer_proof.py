# -*- coding: utf-8 -*-
"""«نوع الإثبات» للمشتري في المبيعات الضريبية (5.12.99).

طلب صاحب المحل: عند إضافة حساب (عميل · محلات) من المبيعات الضريبية يُسجَّل
نوع الإثبات — سجل تجاري أو غيره — ورقمه، ويظهر في قالب الفاتورة ببساطة:
«سجل تجاري 100038377».

    python tools/check_buyer_proof.py
"""
import os
import pathlib
import re
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="buyer_proof_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = "on"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import entity_types as et  # noqa: E402
from models import set_purchases as sp, tax_invoices as ti  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import print_manager as pm  # noqa: E402
from services.fatoora import profile as pf, ubl  # noqa: E402
import ui.tax_sales_screen as tss  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


ERR = []
tss.err = lambda p, e, *a, **k: ERR.append(str(e))

print("── 1) نافذة «حساب جديد»")
d = tss.NewCustomerDialog(None, "t", "customer")
labels = [d.proof_type.itemText(i) for i in range(d.proof_type.count())]
check("«نوع الإثبات»: سجل تجاري أولاً ثم الهوية والإقامة والجواز … وآخر",
      labels[0] == "سجل تجاري" and {"هوية وطنية", "إقامة", "جواز سفر",
                                     "إثبات آخر"} <= set(labels), labels)
check("يظهر لحساب العميل", d.proof_box.isVisibleTo(d)
      and d._proof_lbl.isVisibleTo(d))
d.name.setText("محل النخبة")
d.proof_no.setText("100038377")
d.save()
with db(readonly=True) as c:
    b = pf.buyer(c, d.customer_id)
check("يُحفظ برقمه ونوعه", b and b["crn"] == "100038377"
      and pf.buyer_scheme(b) == "CRN", b)
check("ويُقرأ ببساطة: «سجل تجاري 100038377»",
      pf.buyer_proof(b) == ("سجل تجاري", "100038377"), pf.buyer_proof(b))
cus = d.customer_id

with db() as c:
    shops = et.create(c, "المحلات", "محل", username="t")
d2 = tss.NewCustomerDialog(None, "t", shops)
check("ولحساب «المحلات» (نوعٌ أنشأه المستخدم)", d2.proof_box.isVisibleTo(d2)
      and d2.type.currentData() == shops, d2.type.currentData())
d2.name.setText("محلات الريم")
d2.proof_type.setCurrentIndex(d2.proof_type.findData("NAT"))
d2.proof_no.setText("1012345678")
d2.save()
with db(readonly=True) as c:
    b2 = pf.buyer(c, d2.customer_id)
check("نوعٌ غير السجل: «هوية وطنية 1012345678»",
      pf.buyer_proof(b2) == ("هوية وطنية", "1012345678"), b2)

d3 = tss.NewCustomerDialog(None, "t", "supplier")
check("ولا يظهر للمورد", not d3.proof_box.isVisibleTo(d3))
d4 = tss.NewCustomerDialog(None, "t", "customer")
d4.name.setText("عميل بلا إثبات")
d4.save()
with db(readonly=True) as c:
    check("بلا رقم: لا إثبات يُحفظ ولا يُطبع",
          pf.buyer_proof(pf.buyer(c, d4.customer_id)) is None)
d5 = tss.NewCustomerDialog(None, "t", "customer")
d5.name.setText("خطأ")
d5.proof_no.setText("١٢٣ ٤٥")
ERR.clear()
d5.save()
check("رقمٌ بعلاماتٍ أو مسافات يُرفض برسالةٍ واضحة", d5.customer_id is None
      and ERR and "رقم الإثبات" in ERR[-1], ERR)
d6 = tss.NewCustomerDialog(None, "t", "customer")
d6.type.setCurrentIndex(d6.type.findData("supplier"))
hid = not d6.proof_box.isVisibleTo(d6)
d6.type.setCurrentIndex(d6.type.findData("customer"))
check("تغيير نوع الحساب: المورد يُخفيه والعميل يعيده",
      hid and d6.proof_box.isVisibleTo(d6))

print("── 2) قالب الفاتورة الضريبية")
D = "2026-11-10"
with db() as c:
    sup = add_entity(c, "مورد", "supplier", vat_number="300000000000003",
                     username="t")
    sp.create_purchase(c, sup, D, "SUP-1", [
        {"wo_no": "P701", "pieces": 1, "registered": 10, "standing": 10,
         "wage": 20},
        {"wo_no": "P702", "pieces": 1, "registered": 5, "standing": 5,
         "wage": 20}], "t", pricing="wage")
    ids = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders WHERE work_order_no"
        " LIKE 'P70%'")}
    s1 = ti.create_invoice(c, cus, [{"work_order_id": ids["P701"],
                                     "wage_override": 40, "pieces": 1}],
                           D, "t", "wage", subtype="simplified")
    s2 = ti.create_invoice(c, d4.customer_id,
                           [{"work_order_id": ids["P702"],
                             "wage_override": 40, "pieces": 1}],
                           D, "t", "wage", subtype="simplified")
h1 = pm.build_html("invoice", s1["id"])
text = re.sub(r"<[^>]+>", " ", h1)
text = re.sub(r"\s+", " ", text)
check("يظهر «سجل تجاري 100038377» بجوار المشتري",
      "سجل تجاري 100038377" in text,
      text[text.find("المشتري"):text.find("المشتري") + 160])
h2 = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ",
                                 pm.build_html("invoice", s2["id"])))
check("وفاتورة عميلٍ بلا إثبات بلا سطرٍ له", "سجل تجاري" not in h2
      and "هوية وطنية" not in h2)

print("── 3) الفاتورة الإلكترونية (الهيئة)")
body = ubl.build_body({
    "kind": "invoice", "subtype": "standard", "number": "INV-1",
    "issue_date": D, "issue_time": "10:00:00", "supply_date": D,
    "uuid": "8e6000cf-1a98-4174-b3e7-b5d5954bc10d", "icv": 1,
    "pih": "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0Njcy"
           "OWQ3M2EyN2ZiNTdlOQ==",
    "seller": {"name": "مصنع", "vat": "399999999900003", "crn": "1010010000",
               "crn_scheme": "CRN", "street": "ش", "building": "1234",
               "plot": "", "district": "ح", "city": "الرياض",
               "postal": "12345"},
    "buyer": {"name": "محلات الريم", "vat": "", "crn": "1012345678",
              "crn_scheme": "NAT", "street": "ش", "building": "1234",
              "district": "ح", "city": "جدة", "postal": "22222"},
    "lines": [{"name": "طقم", "amount": 100}], "payment_means": "10",
    "expect_gross": 115})
xml = ubl._assemble(body[0], "")
check("المشتري بمعرّفه ونوعه: schemeID=\"NAT\"",
      'schemeID="NAT">1012345678<' in xml,
      xml[xml.find("AccountingCustomerParty"):][:300])
check("بلا نوعٍ محفوظ (قبل 5.12.99) يبقى «سجل تجاري»",
      pf.buyer_scheme({"crn": "1"}) == "CRN"
      and pf.buyer_scheme({"crn": "1", "crn_scheme": "zz"}) == "OTH")
from services.fatoora import rules  # noqa: E402

src = (ROOT / "services" / "fatoora" / "rules.py").read_text(encoding="utf-8")
check("قاعدة الهيئة: رقم الإثبات حروفٌ وأرقام لاتينية (BR-KSA-14)",
      "valid_buyer_id" in src and not pf.valid_buyer_id("١٢٣")
      and pf.valid_buyer_id("A12345") and pf.valid_buyer_id("100038377"))
with db() as c:
    cols = {r[1] for r in c.execute("PRAGMA table_info(fatoora_buyers)")}
check("قاعدةٌ قديمة يُضاف إليها عمود النوع وحده", "crn_scheme" in cols, cols)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
