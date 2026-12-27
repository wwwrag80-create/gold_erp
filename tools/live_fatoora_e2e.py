"""End-to-end ZATCA run through the app's OWN path, against ZATCA's developer
sandbox, with a test company identity (no real business data):

  profile → ① key+CSR → ② compliance CSID (OTP) → ③ six checks →
  ④ production CSID → ⑤ enable → real invoices from the models (each one
  issues its e-invoice inside its own transaction) → background sender
  (process_queue) → statuses / cleared QR / chain → network drop + retry →
  duplicate resend → backdated invoice refused → plain invoice not sent.

    python3 tools/live_fatoora_e2e.py

Live (needs gw-fatoora.zatca.gov.sa) — deliberately NOT named check_* so the
offline suite never runs it. Temp DB + temp keys dir; the sandbox OTP is the
public developer-portal one (onboard.DEV_OTP). Never touches real data.
5.12.86: 28 ✔ 0 ✘ (invoices, credit/debit notes, standard + simplified).
"""
import datetime as dt
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="zt_e2e_")
os.environ["GOLD_ERP_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402
from database.database import db  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from models import set_purchases as sp, tax_free as tf, tax_invoices as ti  # noqa
from models.entities import add_entity  # noqa: E402
from services.fatoora import api, ledger, onboard as ob, profile as pf  # noqa

KEYS = pathlib.Path(T) / "keys"
KEYS.mkdir()
pf.keys_dir = lambda: KEYS
ENV = "sandbox"
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:400]}]"), flush=True)


def docs(c):
    return [dict(r) for r in c.execute(
        "SELECT id, source_table, source_id, doc_no, kind, subtype, icv, pih,"
        " invoice_hash, status, attempts, last_error, response, cleared_qr,"
        " issue_date FROM fatoora_documents ORDER BY icv")]


TODAY = dt.date.today().isoformat()
print("— التسجيل بخطوات البرنامج نفسه")
with db() as c:
    seller = {k: ob.DEV_SELLER.get(k, "") for k in pf.FIELDS
              if k in ob.DEV_SELLER}
    pf.save(c, dict(seller, env=ENV), "t")
    p = pf.load(c)
    check("بيانات المنشأة التجريبية مكتملة", not pf.seller_problems(p),
          pf.seller_problems(p))
    ob.generate(c, ENV, "t")
check("① المفتاح وطلب الشهادة", ob.stage(ENV)["key"])
ob.request_compliance(ENV, ob.DEV_OTP)
check("② شهادة الامتثال من الهيئة", ob.stage(ENV)["compliance"])
with db(readonly=True) as c:
    res = ob.run_checks(c, ENV)
bad = {n: v for n, v in res.items() if not v["ok"] or v["warnings"]}
check("③ فحوص الامتثال الستة بلا أخطاء ولا تنبيهات", not bad, bad)
ob.request_production(ENV)
check("④ الشهادة الإنتاجية", ob.stage(ENV)["production"])
with db() as c:
    ob.set_enabled(c, True, "t")
    check("⑤ الإصدار مفعّل", ledger.enabled(c))

pf_vat = str(p["vat"])
print("— فواتير حقيقية من البرنامج")
with db() as c:
    sup = add_entity(c, "مورد تجريبي", "supplier",
                     vat_number="300000000000003", username="t")
    com = add_entity(c, "شركة تجريبية", "customer",
                     vat_number="311111111111113", username="t")
    pf.save_buyer(c, com, {k: v for k, v in ob.SAMPLE_BUYER.items()
                           if k in pf.BUYER_FIELDS})
ids = []
with db() as c:
    s1 = tf.create_sale(c, com, [
        {"wo_no": "1", "weight": 50, "karat": 18, "wage": 15, "model_no": "M9"},
        {"wo_no": "2", "weight": 7.777, "karat": 21, "wage": 13.33}],
        TODAY, "t", "wage", subtype="standard", discount=50)
    ids.append(s1["id"])
with db() as c:
    s2 = tf.create_sale(c, None, [
        {"wo_no": "9", "weight": 12.5, "karat": 21, "piece_price": 4999.99}],
        TODAY, "t", "piece", 300, 21, subtype="simplified",
        buyer_name="عميل نقدي", pay_mode="cash")
    ids.append(s2["id"])
with db() as c:
    many = [{"wo_no": f"L{i}", "weight": 1.0 + i / 100, "karat": 18,
             "wage": 10 + i / 10} for i in range(60)]
    s3 = tf.create_sale(c, com, many, TODAY, "t", "wage",
                        subtype="standard")
    ids.append(s3["id"])
with db() as c:
    rl = ti.returnable(c, s1["id"])
    cn = ti.create_credit_note(c, s1["id"], TODAY, [
        {"item_id": rl[0]["item_id"], "weight": 25}], "مرتجع جزئي", "t")
    ids.append(cn["id"])
with db() as c:
    sp.create_purchase(c, sup, TODAY, "SUP-1", [
        {"wo_no": "T1", "model_no": "A1", "pieces": 3, "registered": 10,
         "standing": 11, "wage": 20}], "t", pricing="wage")
    wo = c.execute("SELECT id FROM work_orders WHERE work_order_no='T1'"
                   ).fetchone()[0]
    v1 = ti.create_invoice(c, None, [{"work_order_id": wo,
                                      "piece_price": 3500, "pieces": 1}],
                           TODAY, "t", "piece", 300, 18,
                           subtype="simplified", buyer_name="سارة",
                           pay_mode="cash")
    ids.append(v1["id"])
with db() as c:
    pl = tf.create_sale(c, None, [
        {"wo_no": "P1", "weight": 3, "karat": 18, "piece_price": 2000}],
        TODAY, "t", "piece", 300, 18, buyer_name="نقدي", pay_mode="cash",
        vat=False)
with db(readonly=True) as c:
    D = docs(c)
check("كل فاتورةٍ ضريبية صدر لها مستندٌ إلكتروني (5)", len(D) == 5,
      [(d["doc_no"], d["kind"]) for d in D])
check("والفاتورة العادية لم يصدر لها مستند", all(
    d["source_id"] != pl["id"] for d in D))
check("العدّاد متسلسل 1..5", [d["icv"] for d in D] == [1, 2, 3, 4, 5],
      [d["icv"] for d in D])
check("السلسلة: بصمة كل مستند = بصمة سابقه",
      all(D[i]["pih"] == D[i - 1]["invoice_hash"] for i in range(1, len(D))))

print("— المُرسِل الخلفي كما يعمل في الجهاز")
n = ledger._process_queue(25)
with db(readonly=True) as c:
    D = docs(c)
for d in D:
    r = json.loads(d["response"] or "{}")
    _e, w = api.messages(r)
    check(f"{d['doc_no']} ({d['subtype']}:{d['kind']}) ← "
          f"{ledger.STATUS_LABELS.get(d['status'], d['status'])}",
          d["status"] in ("reported", "cleared") and not w,
          (d["status"], d["last_error"], w))
with db(readonly=True) as c:
    std = [d for d in D if d["subtype"] == "standard"]
    okqr = all(d["cleared_qr"] and c.execute(
        "SELECT qr_base64 FROM invoices WHERE id=?",
        (d["source_id"],)).fetchone()[0] == d["cleared_qr"] for d in std)
check("الضريبية المعتمدة: رمز QR المختوم من الهيئة حُفظ على الفاتورة", okqr)

print("— باقي أنواع المستندات: مبيعات خارج المخزون + إشعار مدين + إشعار"
      " دائن مبسّط")
from models import tax_sales as ts  # noqa: E402
with db() as c:
    t1 = ts.create_invoice(c, com, TODAY, [
        {"description": "أجور صياغة", "qty": 2, "unit_price": 750.5},
        {"description": "تلميع", "qty": 1, "unit_price": 99.99}], "t")
    li = list(ts.remaining(c, t1["id"]).values())
    ts.create_credit_note(c, t1["id"], TODAY, [
        {"src_line_id": li[0]["line"]["id"], "qty": 1}], "مرتجع", "t")
    ts.create_debit_note(c, t1["id"], TODAY, 120, "فرق سعر", "t")
with db() as c:
    rl2 = ti.returnable(c, s2["id"])
    ti.create_credit_note(c, s2["id"], TODAY, [
        {"item_id": rl2[0]["item_id"], "weight": 2.5}], "مرتجع جزئي", "t")
ledger._process_queue(25)
with db(readonly=True) as c:
    D = docs(c)
for d in D[5:]:
    r = json.loads(d["response"] or "{}")
    _e, w = api.messages(r)
    check(f"{d['doc_no']} ({d['subtype']}:{d['kind']}) ← "
          f"{ledger.STATUS_LABELS.get(d['status'], d['status'])}",
          d["status"] in ("reported", "cleared") and not w,
          (d["status"], d["last_error"], w))
check("السلسلة كاملة بعد كل المستندات", all(
    D[i]["pih"] == D[i - 1]["invoice_hash"] for i in range(1, len(D)))
    and [d["icv"] for d in D] == list(range(1, len(D) + 1)))

print("— انقطاع الإنترنت ثم عودته")
os.environ["GOLD_ERP_FATOORA_URL"] = "https://127.0.0.1:9/e-invoicing"
with db() as c:
    s4 = tf.create_sale(c, None, [
        {"wo_no": "N1", "weight": 2, "karat": 18, "piece_price": 1500}],
        TODAY, "t", "piece", 300, 18, subtype="simplified",
        buyer_name="نقدي", pay_mode="cash")
ledger._process_queue(25)
with db(readonly=True) as c:
    d4 = docs(c)[-1]
check("بلا إنترنت: الفاتورة محفوظة ومستندها ينتظر (لا تضيع)",
      d4["status"] == "error" and d4["attempts"] == 0
      and "الاتصال" in d4["last_error"], (d4["status"], d4["attempts"]))
os.environ.pop("GOLD_ERP_FATOORA_URL")
ledger._process_queue(25)
with db(readonly=True) as c:
    d4 = docs(c)[-1]
check("عاد الإنترنت: أُرسلت تلقائياً وقُبلت", d4["status"] == "reported",
      (d4["status"], d4["last_error"]))

print("— إرسال المستند نفسه مرةً ثانية")
with db(readonly=True) as c:
    row = dict(c.execute("SELECT * FROM fatoora_documents WHERE icv=2"
                         ).fetchone())
st, payload, err = ledger.submit_one(row, ENV)
check("إعادة إرسال مستندٍ مقبول لا تُفسده (تُعدّ مقبولة)",
      st in ledger.ACCEPTED, (st, err))

print("— تجديد الشهادة ثم الإرسال بها (5.12.86)")
with db(readonly=True) as c:
    prof = pf.load(c)
old_tok = pf.active_credentials(ENV)[0]
ob.renew(ENV, ob.DEV_OTP, prof)
check("جدّدت الهيئة الشهادة (PATCH /production/csids)",
      pf.active_credentials(ENV)[0] != old_tok
      and pf.active_credentials(ENV)[2] == "production")
with db() as c:
    tf.create_sale(c, com, [
        {"wo_no": "RN1", "weight": 5, "karat": 18, "wage": 20}], TODAY, "t",
        "wage", subtype="standard")
ledger._process_queue(25)
with db(readonly=True) as c:
    dr = docs(c)[-1]
check("وفاتورةٌ بعد التجديد تعتمدها الهيئة", dr["status"] in (
    "cleared", "warning"), (dr["status"], dr["last_error"]))

print("— مستندٌ مرفوض يُصحَّح ويُعاد إصداره (5.12.86)")
with db() as c:
    c.execute("UPDATE fatoora_documents SET status='rejected' WHERE id=?",
              (dr["id"],))
    ledger.reissue(c, dr["id"], "t")
ledger._process_queue(25)
with db(readonly=True) as c:
    dn = docs(c)[-1]
check("قبلت الهيئة المستند البديل بالرقم نفسه", dn["status"] in (
    "cleared", "warning") and dn["doc_no"] == dr["doc_no"]
      and dn["icv"] == dr["icv"] + 1, (dn["status"], dn["last_error"]))

print("— من شاشة المبيعات الضريبية نفسها: «حرة» و«تلقائية» (5.12.116)")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import html as _h  # noqa: E402
import re  # noqa: E402

from PyQt5 import QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.tax_sets_sales as ss  # noqa: E402
from services import print_manager as pm  # noqa: E402

ERRS = []
ss.err = lambda *a, **k: ERRS.append(str(a[1:]))
for nm in ("info", "posted", "ask", "confirm_post"):
    if hasattr(ss, nm):
        setattr(ss, nm, lambda *a, **k: True)


def from_screen(mode, subtype, lines, total=""):
    """يُدخل الفاتورة في الشاشة كما يدخلها المستخدم ويرحّلها."""
    t = ss.SetsInvoiceTab({"username": "t", "role": "admin"})
    t.reload()
    t.show()
    app.processEvents()
    t.src_mode.set_mode("free")
    (t.b_std if subtype == "standard" else t.b_simple).setChecked(True)
    t.pricing.mode.setCurrentIndex(t.pricing.mode.findData(mode))
    app.processEvents()
    if total:
        t.e_total.setFocus()
        QtTest.QTest.keyClicks(t.e_total, total)
        app.processEvents()
    for no, w, rate, gp in lines:
        t.e_wo.setText(no)
        t.e_reg.setValue(w)
        if mode == "auto":
            t.e_gp.setValue(gp)
        else:
            t.e_rate.setValue(rate)
        app.processEvents()
        t.add_item()
        app.processEvents()
    if subtype == "standard":
        t.customer.setCurrentIndex(t.customer.findData(com))
    elif mode == "wage":             # الأجر وحده: لفردٍ له حساب (عليه الذهب)
        t.customer.setCurrentIndex(t.customer.findData(one))
    else:
        i = next((i for i in range(t.customer.count())
                  if "نقدي" in t.customer.itemText(i)), -1)
        t.customer.setCurrentIndex(i)
        t.w_name.setText("عميل تجريبي")
    app.processEvents()
    n = len(ERRS)
    t.post()
    app.processEvents()
    with db(readonly=True) as c:
        d = dict(c.execute("SELECT * FROM invoices ORDER BY id DESC LIMIT 1"
                           ).fetchone())
    return d, ERRS[n:]


with db() as c:
    one = add_entity(c, "فردٌ له حساب", "customer", username="t")
CASES = [("wage", "standard", [("SC1", 40, 17, 0), ("SC2", 8.5, 21, 0)], ""),
         ("wage", "simplified", [("SC3", 5.25, 30, 0)], ""),
         ("auto", "standard", [("SC4", 10, 0, 400), ("SC5", 6.4, 0, 400)],
          "9000"),
         ("auto", "simplified", [("SC6", 3.2, 0, 410)], "1750")]
for mode, sub_, lines, total in CASES:
    who = ("حرة" if mode == "wage" else "تلقائية") + " · " + (
        "ضريبية" if sub_ == "standard" else "مبسطة")
    d, e = from_screen(mode, sub_, lines, total)
    check(f"{who}: رُحّلت من الشاشة", not e and not d["is_deleted"], (e, d))
    if total:
        check(f"{who}: إجماليها هو المكتوب {total}",
              abs(float(d["grand_total"]) - float(total)) < 0.02,
              d["grand_total"])
    ledger._process_queue(25)
    with db(readonly=True) as c:
        x = [q for q in docs(c) if q["source_id"] == d["id"]
             and q["source_table"] == "invoices"][-1]
        inv = dict(c.execute("SELECT * FROM invoices WHERE id=?",
                             (d["id"],)).fetchone())
    _e, w = api.messages(json.loads(x["response"] or "{}"))
    check(f"{who}: قبلتها الهيئة بلا أخطاء ولا تنبيهات ← "
          f"{ledger.STATUS_LABELS.get(x['status'], x['status'])}",
          x["status"] in ("reported", "cleared") and not w
          and x["subtype"] == sub_,
          (x["status"], x["subtype"], x["last_error"], w))
    page = pm.build_html("invoice", d["id"])
    txt = re.sub(r"\s+", " ", _h.unescape(re.sub(
        r"<style.*?</style>|<[^>]+>", " ", page, flags=re.S)))
    flat = txt.replace(",", "")
    need = {"العنوان": ("فاتورة ضريبية مبسطة" if sub_ == "simplified"
                        else "فاتورة ضريبية") in txt,
            "رقمها": inv["invoice_no"] in txt,
            "رقم البائع الضريبي": pf_vat in flat,
            "المشتري": sub_ == "simplified" or "311111111111113" in flat,
            "الضريبة": f"{float(inv['vat_amount']):.2f}" in flat,
            "الإجمالي": f"{float(inv['grand_total']):.2f}" in flat,
            "رمز QR": "data:image" in page and bool(inv["qr_base64"])}
    check(f"{who}: والورقة المطبوعة فيها كل ما تطلبه الهيئة",
          all(need.values()), {k: v for k, v in need.items() if not v})
with db(readonly=True) as c:
    D = docs(c)
check("والسلسلة ما زالت متصلة", all(
    D[i]["pih"] == D[i - 1]["invoice_hash"] for i in range(1, len(D))))

print("— تاريخٌ سابق")
y = (dt.date.today() - dt.timedelta(days=1)).isoformat()
try:
    with db() as c:
        tf.create_sale(c, None, [
            {"wo_no": "B1", "weight": 2, "karat": 18, "piece_price": 1500}],
            y, "t", "piece", 300, 18, subtype="simplified",
            buyer_name="نقدي", pay_mode="cash")
    check("فاتورةٌ ضريبية بتاريخ أمس تُرفض كاملةً", False)
except ValueError as e:
    with db(readonly=True) as c:
        n_inv = c.execute("SELECT COUNT(*) FROM invoices WHERE"
                          " invoice_date=?", (y,)).fetchone()[0]
    check("فاتورةٌ ضريبية بتاريخ أمس تُرفض كاملةً (لا فاتورة ولا قيد)",
          "تاريخ اليوم" in str(e) and n_inv == 0, (str(e)[:120], n_inv))

with db(readonly=True) as c:
    s = ledger.summary(c)
print("ملخّص السجل:", {k: s[k] for k in s if not isinstance(s[k], list)}
      if isinstance(s, dict) else s)
print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
