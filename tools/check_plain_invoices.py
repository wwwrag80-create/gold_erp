"""5.12.83: «ضريبية / عادية» في شاشتي المبيعات والمشتريات الضريبية.

    python3 tools/check_plain_invoices.py

الفاتورة العادية: بلا ضريبة ولا رفعٍ للهيئة ولا دخولٍ في الإقرار وسجلّه،
وإيرادها في المبيعات العادية (4110 · 4120) ومشترياتها في «مشتريات الأطقم»
(5560)، وتُحذف (ويتحرّر رقمها) وتُعدَّل (حذفٌ وإصدارٌ برقمها في معاملةٍ
واحدة) — والضريبية كما كانت: لا حذف ولا تعديل ولا تدخل عليها العادية.
والاختيار يبقى محفوظاً في الشاشتين حتى يُغيَّر.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="plain_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_STOCK_GUARD"] = "on"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402
from database.database import db  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from models import set_purchases as sp, tax_invoices as tx  # noqa: E402
from models import tax_free as tf, stock_guard, doc_delete  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity, get_entity  # noqa: E402
from services.accounting_engine import account_balance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def bal(conn, code):
    g, c = account_balance(conn, acc_id(conn, code))
    return round(g, 3), round(c, 2)


def ent_bal(conn, eid):
    g, c = account_balance(conn, get_entity(conn, eid)["account_id"])
    return round(g, 3), round(c, 2)


def ledger_ok(conn):
    r = conn.execute(
        "SELECT ROUND(SUM(gold_debit-gold_credit),3) g,"
        " ROUND(SUM(cash_debit-cash_credit),2) c FROM journal_lines l"
        " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0"
        ).fetchone()
    return abs(r["g"] or 0) < 1e-6 and abs(r["c"] or 0) < 1e-6, tuple(r)


def guard_clean(conn):
    r = stock_guard.report(conn)
    w, it = r["worked"] or {}, r["italian"] or {}
    ok = (abs(w.get("diff", 0)) < 0.001 and abs(it.get("diff", 0)) < 0.001
          and not r["broken"])
    return ok, {"worked": w, "italian": it, "broken": r["broken"]}


def raises(fn, needle=""):
    try:
        fn()
    except ValueError as e:
        return needle in str(e) or print("      ↳", e)
    return False


def inv(conn, iid):
    return dict(conn.execute("SELECT * FROM invoices WHERE id=?",
                             (iid,)).fetchone())


D = "2026-11-10"
print("— نسبة الضريبة في نطاق «عادية»")
check("doc_vat(100) = 15 خارج النطاق", tx.doc_vat(100) == 15.0)
with tx.vat_off():
    check("داخل vat_off: الضريبة صفر و«شامل» = الصافي",
          tx.doc_vat(100) == 0.0 and tx.incl_doc_net(115) == 115.0
          and tx.incl_nets([50, 60]) == [50.0, 60.0])
    with tx.vat_off(False):
        check("نطاقٌ متداخل يعيد النسبة", tx.doc_vat(100) == 15.0)
    check("ويعود صفراً بعده", tx.doc_vat(100) == 0.0)
check("وتعود النسبة بعد الخروج", tx.doc_vat(100) == 15.0)

with db() as c:
    sup = add_entity(c, "مورد عادي", "supplier",
                     vat_number="300000000000003", username="t")
    cus = add_entity(c, "عميل عادي", "customer", username="t")
    com = add_entity(c, "شركة ضريبية", "customer",
                     vat_number="311111111111113", username="t")
    s4130_0, s4110_0, s4120_0 = bal(c, "4130"), bal(c, "4110"), bal(c, "4120")

    print("— مبيعات عادية بالإدخال اليدوي")
    p0 = tf.create_sale(c, cus, [
        {"wo_no": "A1", "weight": 10, "karat": 18, "wage": 12}], D, "t",
        "wage", vat=False)
    r = inv(c, p0["id"])
    check("صافي 120 بلا ضريبة والإجمالي 120",
          (p0["net"], p0["vat"], p0["grand_total"]) == (120.0, 0.0, 120.0),
          p0)
    check("vat_applied=0 ولا رمز QR ولا نوع ضريبي",
          r["vat_applied"] == 0 and not r["qr_base64"]
          and not (r["tax_subtype"] or ""), r)
    check("هي «عادية» (is_plain) لا ضريبية في السجل",
          tx.is_plain(c, p0["id"]) and any(
              x["id"] == p0["id"] for x in tx.search(c, plain=True))
          and not any(x["id"] == p0["id"]
                      for x in tx.search(c, plain=False)))
    check("الإيراد في 4110 (وزناً) و4120 (أجوراً) لا في 4130",
          bal(c, "4130") == s4130_0
          and bal(c, "4110")[0] == round(s4110_0[0] - 10, 3)
          and bal(c, "4120")[1] == round(s4120_0[1] - 120, 2),
          (bal(c, "4130"), bal(c, "4110"), bal(c, "4120")))
    check("ذمة العميل: ذهب 10 ونقد 120", ent_bal(c, cus) == (10.0, 120.0),
          ent_bal(c, cus))
    check("لا تظهر في سجل المبيعات الضريبية (الإقرار)",
          not any(x["id"] == p0["id"]
                  for x in tx.sales_register(c, D, D)))
    check("ولا في قائمة الإشعار الدائن",
          not any(x["id"] == p0["id"] for x in tx.open_invoices(c)))
    check("الإشعار الدائن عليها مرفوض", raises(lambda: tx.create_credit_note(
        c, p0["id"], D, [], "x", "t"), "لا إشعار دائن"))
    check("نقلها/عكسها من شاشةٍ أخرى مرفوض برسالةٍ تدلّ على شاشتها",
          raises(lambda: tx.guard(c, p0["id"], "نقل"), "الفواتير العادية"))
    tx.guard(c, p0["id"], "حذف")
    check("والحذف مسموح لها", True)
    walk = tf.create_sale(c, None, [
        {"wo_no": "A2", "weight": 2, "karat": 18, "wage": 10,
         "gold_price": 200}], D, "t", "gram", gold_price=200,
        price_karat=18, buyer_name="زبون", pay_mode="cash",
        pay_account_id=acc_id(c, "1400"), vat=False)
    check("عميل نقدي عادي (بلا نوع ضريبي): 2×(200+10) = 420 بلا ضريبة",
          (walk["vat"], walk["grand_total"]) == (0.0, 420.0), walk)

    print("— الضريبية كما كانت")
    t1 = tf.create_sale(c, com, [
        {"wo_no": "B1", "weight": 10, "karat": 18, "wage": 12}], D, "t",
        "wage", subtype="standard")
    check("الضريبية: ضريبة 18 وvat_applied=1",
          t1["vat"] == 18.0 and inv(c, t1["id"])["vat_applied"] == 1)
    check("الضريبية لا تُحذف", raises(lambda: doc_delete.check(
        c, inv(c, t1["id"])["entry_id"]), "لا تُحذف"))
    check("الضريبية لا تُعدَّل", raises(lambda: tx.guard(
        c, t1["id"], "تعديل"), "لا يصح"))
    check("الضريبية في سجل الإقرار",
          any(x["id"] == t1["id"] for x in tx.sales_register(c, D, D)))
    tot = tx.totals(c, D, D)
    check("إجماليات المبيعات الضريبية بالأطقم لا تعدّ العادية",
          tot["n"] == 1 and tot["vat"] == 18.0 and tot["base"] == 120.0, tot)
    from models import reports
    v = reports.vat_return(c, D, D)
    check("الإقرار: ضريبة المخرجات 18 ووعاء الأطقم 120 فقط",
          abs(v["output_vat"] - 18.0) < 0.01
          and abs(v["set_sales_base"] - 120.0) < 0.01,
          (v["output_vat"], v["set_sales_base"]))

    print("— حذف العادية وتحرّر رقمها")
    no0 = p0["invoice_no"]
    bal_1230 = tf.balance(c)
    res = doc_delete.delete(c, inv(c, p0["id"])["entry_id"], "t", "تجربة")
    check("حُذفت الفاتورة العادية وعُكس قيدها", res["ok"]
          and inv(c, p0["id"])["is_deleted"] == 1, res)
    check("رصيد 1230 عاد (+10)", tf.balance(c) == round(bal_1230 + 10, 3),
          (bal_1230, tf.balance(c)))
    check("ذمة العميل صفر بعد الحذف", ent_bal(c, cus) == (0.0, 0.0),
          ent_bal(c, cus))
    p1 = tf.create_sale(c, cus, [
        {"wo_no": "A1", "weight": 8, "karat": 18, "wage": 12}], D, "t",
        "wage", vat=False)
    check(f"الفاتورة التالية تأخذ رقمها {no0}", p1["invoice_no"] == no0,
          p1["invoice_no"])

    print("— التعديل = حذفٌ وإصدارٌ برقمها في معاملةٍ واحدة")
    doc_delete.delete(c, inv(c, p1["id"])["entry_id"], "t", "تعديل")
    p2 = tf.create_sale(c, cus, [
        {"wo_no": "A1", "weight": 9, "karat": 18, "wage": 13}], D, "t",
        "wage", vat=False)
    check("المعدّلة برقم الأصل وبأرقامها الجديدة (9 × 13 = 117)",
          p2["invoice_no"] == no0 and p2["grand_total"] == 117.0, p2)
    check("ذمة العميل بالمعدّلة وحدها", ent_bal(c, cus) == (9.0, 117.0),
          ent_bal(c, cus))

    print("— مشتريات عادية بالإدخال اليدوي")
    s5540, s5560 = bal(c, "5540"), bal(c, "5560")
    q0 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "P1", "registered": 20, "karat": 18, "wage": 5}], "t",
        pricing="wage", mode="free", vat=False)
    row = dict(c.execute("SELECT * FROM set_purchases WHERE id=?",
                         (q0["id"],)).fetchone())
    check("بلا رقم فاتورة مورد: صافي 100 بلا ضريبة",
          (q0["net"], q0["vat"], q0["total"]) == (100.0, 0.0, 100.0), q0)
    check("plain=1 ونسبة الضريبة صفر", row["plain"] == 1
          and row["vat_rate"] == 0.0, row)
    check("القيد في 5560 لا في 5540 «المشتريات الضريبية»",
          bal(c, "5540") == s5540 and bal(c, "5560")[1] == round(
              s5560[1] + 100, 2), (bal(c, "5540"), bal(c, "5560")))
    check("لا تدخل إجماليات الإقرار ولا سجلّه",
          sp.totals(c, D, D)["n"] == 0 and not any(
              x["id"] == q0["id"] for x in sp.tax_register(c, D, D)))
    check("ولا قائمة مرتجع المشتريات",
          not any(x["id"] == q0["id"] for x in sp.open_purchases(c)))
    check("المرتجع عليها مرفوض", raises(lambda: sp.create_return(
        c, q0["id"], D, [], "x", "t"), "لا مرتجع"))
    t_p = sp.create_purchase(c, sup, D, "S-9", [
        {"wo_no": "P2", "registered": 10, "karat": 18, "wage": 5}], "t",
        pricing="wage", mode="free")
    check("الضريبية كما كانت (ضريبة 7.5) ولا تُحذف",
          t_p["vat"] == 7.5 and raises(lambda: doc_delete.check(
              c, t_p["entry_id"]), "شاشته"), t_p)
    b1230 = tf.balance(c)
    pno = q0["doc_no"]
    doc_delete.delete(c, q0["entry_id"], "t", "تجربة")
    check("حُذفت مشتريات عادية وعاد 1230 (−20)",
          tf.balance(c) == round(b1230 - 20, 3) and c.execute(
              "SELECT is_deleted FROM set_purchases WHERE id=?",
              (q0["id"],)).fetchone()[0] == 1, (b1230, tf.balance(c)))
    q1 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "P1", "registered": 21, "karat": 18, "wage": 5}], "t",
        pricing="wage", mode="free", vat=False)
    check(f"والتالية تأخذ رقمها {pno}", q1["doc_no"] == pno, q1["doc_no"])

    print("— الخزنة: شراء عادي ثم بيع عادي وحذفهما")
    q2 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "V-100", "registered": 15, "standing": 16, "karat": 18,
         "wage": 4}], "t", pricing="wage", mode="vault", vat=False)
    wo = c.execute("SELECT * FROM work_orders WHERE work_order_no='V-100'"
                   " AND is_deleted=0").fetchone()
    check("الطقم دخل الخزنة بالشراء العادي", wo is not None
          and wo["status"] == "in_stock")
    s_v = tx.create_invoice(c, cus, [
        {"work_order_id": wo["id"], "weight": 15, "wage_override": 6,
         "pieces": 1, "karat": 18}], D, "t", "wage", vat=False)
    r = inv(c, s_v["id"])
    check("بيعه بفاتورةٍ عادية: 90 بلا ضريبة وvat_applied=0",
          (s_v["vat"], s_v["grand_total"], r["vat_applied"])
          == (0.0, 90.0, 0), s_v)
    check("الطقم مبيع", c.execute("SELECT status FROM work_orders WHERE id=?",
                                  (wo["id"],)).fetchone()[0] == "sold")
    check("حذف الشراء والطقم مبيعٌ مرفوض", raises(
        lambda: doc_delete.delete(c, q2["entry_id"], "t"), "V-100"))
    doc_delete.delete(c, r["entry_id"], "t", "تجربة")
    check("حذف البيع العادي يعيد الطقم للخزنة",
          c.execute("SELECT status FROM work_orders WHERE id=?",
                    (wo["id"],)).fetchone()[0] == "in_stock")
    doc_delete.delete(c, q2["entry_id"], "t", "تجربة")
    check("ثم حذف الشراء يطوي الطقم",
          c.execute("SELECT is_deleted FROM work_orders WHERE id=?",
                    (wo["id"],)).fetchone()[0] == 1)
    q3 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "V-100", "registered": 14, "karat": 18, "wage": 4}], "t",
        pricing="wage", mode="vault", vat=False)
    check("ويُعاد شراؤه برقمه (تعديل الشراء) برقم المستند نفسه",
          q3["doc_no"] == q2["doc_no"], (q3["doc_no"], q2["doc_no"]))

    print("— سلامة الدفتر")
    ok, info = ledger_ok(c)
    check("الدفتر متزن (ذهباً ونقداً)", ok, info)
    ok, info = guard_clean(c)
    check("حارس المخزون نظيف", ok, info)

# ══════════════════════════ الشاشتان ══════════════════════════
print("— الشاشتان: الاختيار والترحيل والتعديل والحذف")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.tax_purchases_screen as tps  # noqa: E402
import ui.tax_sets_sales as tss  # noqa: E402
import ui.tax_plain_docs as tpd  # noqa: E402
import ui.widgets.common as uc  # noqa: E402
from services import print_manager as pm  # noqa: E402

ERRS, POSTED, INFO = [], [], []
for mod in (tss, tps):
    mod.confirm_post = lambda *a, **k: True
    mod.posted = lambda _p, msg, doc, did, **k: POSTED.append((doc, did, msg))
    mod.err = lambda _p, e: ERRS.append(str(e))
tpd.ask = lambda *a, **k: True
tpd.info = lambda _p, text, *a, **k: INFO.append(str(text))
tpd.err = lambda _p, e: ERRS.append(str(e))
uc.info = lambda _p, text, *a, **k: INFO.append(str(text))
USER = {"username": "t", "role": "admin"}


def line(tab, no, w, rate):
    tab.e_wo.setText(no)
    tab.e_reg.setValue(w)
    tab.e_rate.setValue(rate)
    app.processEvents()
    return tab.add_item()


sa = tss.SetsInvoiceTab(USER)
sa.reload()
check("الافتراضي «ضريبية» (كما كان)", not sa._plain()
      and sa.vat_kind.b_tax.isChecked())
from PyQt5 import QtCore  # noqa: E402
_TODAY = QtCore.QDate.currentDate()
check("5.12.85: الضريبية بتاريخ اليوم والخانة مقفلة",
      not sa.date.isEnabled() and sa.date.date() == _TODAY)
sa.vat_kind.b_plain.setChecked(True)
app.processEvents()
check("والعادية تاريخها حرّ", sa.date.isEnabled())
sa.date.setDate(_TODAY.addDays(-3))
sa.vat_kind.b_tax.setChecked(True)
app.processEvents()
check("العودة إلى «ضريبية» تعيد اليوم وتقفل",
      not sa.date.isEnabled() and sa.date.date() == _TODAY)
sa.vat_kind.b_plain.setChecked(True)
app.processEvents()
check("اختيار «عادية»: لا خانة ضريبة ولا عمودها ولا فئة ضريبية",
      sa._plain() and sa.tbl.isColumnHidden(sa.C_VAT)
      and sa.tbl.isColumnHidden(sa.C_INCL) and sa.types_field.isHidden()
      and sa.totals.c_vat.isHidden(), sa.btn_post.text())
check("ولا «شامل الضريبة» في طرق التسعير (حرة · تلقائية)",
      all(sa.pricing.mode.itemData(i) not in tx.INCL_BASE
          for i in range(sa.pricing.mode.count())))
sa2 = tss.SetsInvoiceTab(USER)
check("الاختيار يبقى محفوظاً حتى يُغيَّر (شاشةٌ جديدة تفتح «عادية»)",
      sa2._plain() and sa2.vat_kind.b_plain.isChecked())
sa2.deleteLater()

sa.src_mode.set_mode("free")
app.processEvents()
sa.customer.setCurrentIndex(sa.customer.findData(cus))
check("سطرٌ يدوي: 5 جم × 10", line(sa, "U-1", 5, 10), ERRS)
check("بطاقة الإجمالي بلا ضريبة = 50",
      sa.totals.text(sa.totals.c_total) == "50.00",
      sa.totals.text(sa.totals.c_total))
n0 = len(POSTED)
sa.post()
check("ترحيل فاتورةٍ عادية من الشاشة", len(POSTED) == n0 + 1 and not ERRS,
      (ERRS, POSTED[-1:]))
sid = POSTED[-1][1]
with db() as c:
    r = inv(c, sid)
check("المرحَّلة: vat=0 ولا ضريبة", r["vat_applied"] == 0
      and r["vat_amount"] == 0 and r["grand_total"] == 50.0, r)
html = pm.build_body("invoice", sid)
check("ورقتها «فاتورة مبيعات» بلا ضريبة ولا أرقام ضريبية",
      "فاتورة مبيعات" in html and "ضريبة القيمة المضافة" not in html
      and "الرقم الضريبي" not in html and "شامل الضريبة" not in html)

pl = tpd.PlainDocsTab(USER, "sale", on_edit=None)
pl.period.set_mode("all")
pl.reload()
check("تبويب «الفواتير العادية» يعرضها",
      any(d["id"] == sid for d in pl._rows), pl._rows)
check("ولا يعرض الضريبية", not any(d["id"] == t1["id"] for d in pl._rows))

sa.load_plain(sid)
check("«✏ تعديل» يعيدها إلى تبويب الفاتورة بأسطرها",
      sa._editing and sa._editing["id"] == sid and len(sa.items) == 1
      and sa.items[0]["wo_no"] == "U-1" and sa._plain()
      and not sa.vat_kind.isEnabled(), (sa._editing, sa.items))
check("زرّ الترحيل يصير «حفظ التعديل»", "حفظ التعديل" in sa.btn_post.text(),
      sa.btn_post.text())
check("سطرٌ ثانٍ في التعديل", line(sa, "U-2", 2, 10), ERRS)
old_no = r["invoice_no"]
sa.post()
nid = POSTED[-1][1]
with db() as c:
    r2 = inv(c, nid)
    old = inv(c, sid)
check("حُفظ التعديل برقم الفاتورة نفسه وبالإجمالي الجديد 70",
      r2["invoice_no"] == old_no and r2["grand_total"] == 70.0
      and old["is_deleted"] == 1 and not ERRS, (r2, ERRS))
check("وانتهى وضع التعديل", sa._editing is None and sa.edit_bar.isHidden())
check("ويبقى الاختيار المحفوظ «عادية»", sa._plain())

pl.reload()
row = next(i for i, d in enumerate(pl._rows) if d["id"] == nid)
pl._delete(row)
with db() as c:
    check("«🗑 حذف» من التبويب يحذفها ويعكس قيدها",
          inv(c, nid)["is_deleted"] == 1 and not ERRS, ERRS)

sa.vat_kind.b_tax.setChecked(True)
app.processEvents()
check("العودة إلى «ضريبية» تعيد الضريبة والفئة وطريقتي التسعير",
      not sa._plain() and not sa.tbl.isColumnHidden(sa.C_VAT)
      and not sa.types_field.isHidden() and [
          sa.pricing.mode.itemData(i)
          for i in range(sa.pricing.mode.count())] == ["wage", "auto"])

# 5.12.111: المبيعات بطريقتين — «حرة» و«تلقائية» (لا «شامل الضريبة» بالسطر)
print("— «تلقائية» ثم «عادية»: الإجمالي المكتوب باقٍ، والضريبة صفر")
sa.items = []
sa._render()
sa.pricing.mode.setCurrentIndex(sa.pricing.mode.findData("auto"))
app.processEvents()
sa.e_wo.setText("INC-1")
sa.e_reg.setValue(10)
sa.e_gp.setValue(10)
sa.add_item()
sa._total_edited("230")
app.processEvents()
check("ضريبية: 230 = قبل الضريبة 200 + 30، والذهب 100 والأجور 100",
      sa.totals.text(sa.totals.c_total) == "230.00"
      and (sa._auto_res["net"], sa._auto_res["wages"]) == (200.0, 100.0),
      (sa.totals.text(sa.totals.c_total), sa._auto_res))
sa.vat_kind.b_plain.setChecked(True)
app.processEvents()
check("بعد «عادية»: «تلقائية» باقية والإجمالي 230 بلا ضريبة (الأجور 130)",
      sa.pricing.choice() == "auto"
      and sa.totals.text(sa.totals.c_total) == "230.00"
      and sa._auto_res["wages"] == 130.0 and sa._auto_res["vat"] == 0,
      (sa.pricing.choice(), sa.totals.text(sa.totals.c_total), sa._auto_res))
sa.pricing.mode.setCurrentIndex(sa.pricing.mode.findData("wage"))
sa.clear()

print("— تعديل فاتورةٍ عادية من الخزنة بالشاشة")
with db() as c:
    q4 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "V-200", "registered": 12, "karat": 18, "wage": 4}], "t",
        pricing="wage", mode="vault", vat=False)
    w2 = c.execute("SELECT id FROM work_orders WHERE work_order_no='V-200'"
                   " AND is_deleted=0").fetchone()[0]
    sv = tx.create_invoice(c, cus, [
        {"work_order_id": w2, "weight": 12, "wage_override": 5,
         "pieces": 1, "karat": 18}], D, "t", "wage", vat=False)
sa.load_plain(sv["id"])
check("أسطر الخزنة تعود بطقمها ووزنه",
      len(sa.items) == 1 and sa.items[0]["wo_id"] == w2
      and sa.items[0]["w18"] == 12.0 and not sa._free(), sa.items)
sa.items[0]["wage18"] = 6.0
sa.post()
with db() as c:
    r3 = inv(c, POSTED[-1][1])
    st = c.execute("SELECT status FROM work_orders WHERE id=?",
                   (w2,)).fetchone()[0]
check("حُفظ برقمه (72) والطقم ما زال مبيعاً",
      r3["invoice_no"] == sv["invoice_no"] and r3["grand_total"] == 72.0
      and st == "sold" and not ERRS, (r3["invoice_no"], r3["grand_total"],
                                      st, ERRS))

print("— شاشة المشتريات")
pu = tps.PurchaseInvoiceTab(USER)
pu.reload()
pu.vat_kind.b_plain.setChecked(True)
app.processEvents()
pu.src_mode.set_mode("free")
app.processEvents()
pu.supplier.setCurrentIndex(pu.supplier.findData(sup))
check("سطر مشتريات عادية 4 × 10", line(pu, "PU-1", 4, 10), ERRS)
pu.post()
check("ترحيلها بلا رقم فاتورة مورد", not ERRS
      and POSTED[-1][0] == "set_purchase", (ERRS, POSTED[-1:]))
did = POSTED[-1][1]
with db() as c:
    d = sp.get(c, did)
check("المرحَّلة عادية بلا ضريبة (40)", d["plain"] == 1 and d["vat"] == 0
      and d["total"] == 40.0, d)
html = pm.build_body("set_purchase", did)
check("ورقتها «فاتورة مشتريات» بلا ضريبة مدخلات",
      "فاتورة مشتريات" in html and "ضريبة المدخلات" not in html
      and "الرقم الضريبي" not in html)
pp = tpd.PlainDocsTab(USER, "purchase")
pp.period.set_mode("all")
pp.reload()
check("تبويبها يعرضها", any(x["id"] == did for x in pp._rows), pp._rows)
pu.load_plain(did)
check("تعديلها يعيد أسطرها", pu._editing and len(pu.items) == 1
      and pu.items[0]["reg18"] == 4.0, pu.items)
pu.items[0]["wage18"] = 12.0
pu.post()
nd = POSTED[-1][1]
with db() as c:
    d2 = sp.get(c, nd)
check("حُفظ التعديل برقمه (48)", d2["doc_no"] == d["doc_no"]
      and d2["total"] == 48.0 and not ERRS, (d2["doc_no"], d2["total"],
                                             ERRS))
pp.reload()
pp._delete(next(i for i, x in enumerate(pp._rows) if x["id"] == nd))
with db() as c:
    check("وحذفها من التبويب", c.execute(
        "SELECT is_deleted FROM set_purchases WHERE id=?",
        (nd,)).fetchone()[0] == 1 and not ERRS, ERRS)
    ok, info = ledger_ok(c)
    check("الدفتر متزن بعد عمليات الشاشتين", ok, info)

# ══ 5.12.85: تاريخ المستند الضريبي = اليوم في كل طريق ══
import datetime as _dt  # noqa: E402
from services.fatoora import ledger as _lg  # noqa: E402
from services import tax_web as _tw  # noqa: E402
_y = (_dt.date.today() - _dt.timedelta(days=1)).isoformat()
try:
    with db(readonly=True) as c:
        _lg.issue(c, "invoices", 0, {"issue_date": _y})
    check("مستندٌ إلكتروني بتاريخ أمس يُرفض عند الإصدار", False)
except ValueError as e:
    check("مستندٌ إلكتروني بتاريخ أمس يُرفض عند الإصدار",
          "تاريخ اليوم" in str(e), str(e))
for _name, _fn in (("أمس", lambda: _tw._tax_date({"date": _y})),):
    try:
        _fn()
        check("الرابط: فاتورةٌ ضريبية بتاريخ أمس تُرفض", False)
    except ValueError as e:
        check("الرابط: فاتورةٌ ضريبية بتاريخ أمس تُرفض",
              "تاريخ اليوم" in str(e), str(e))
check("الرابط: وبتاريخ اليوم تُقبل",
      _tw._tax_date({"date": _dt.date.today().isoformat()})
      == _dt.date.today().isoformat())
_cn = tss.SetsCreditTab(USER)
if _cn is not None:
    check("الإشعار الدائن: بتاريخ اليوم مقفلاً",
          not _cn.date.isEnabled() and _cn.date.date() == _TODAY)
import ui.tax_sales_screen as _tsc  # noqa: E402
_de = uc.date_edit()
_de.setDate(_TODAY.addDays(-5))
check("فاتورة المندوب وإشعاراها: الخانة تُضبط اليوم وتُقفل",
      _tsc._lock_today(_de) is _de and not _de.isEnabled()
      and _de.date() == _TODAY)

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
