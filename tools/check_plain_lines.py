"""5.12.88: سطر الفاتورة العادية — ذهبٌ فقط، أو مبلغٌ (أجور) فقط، أو الاثنان،
والرقم اختياري؛ والمرتجع العادي في المبيعات والمشتريات.

    python3 tools/check_plain_lines.py

بالمحاسبة أولاً (القيد والأرصدة والحذف والتعديل والإقرار) ثم بالشاشات كما
يكتب المستخدم — والضريبية على شروطها كما هي: لا سطر بلا رقمٍ ولا وزن.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="plainln_")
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
with db() as c:
    sup = add_entity(c, "مورد عادي", "supplier",
                     vat_number="300000000000011", username="t")
    cus = add_entity(c, "عميل عادي", "customer", username="t")
    com = add_entity(c, "شركة ضريبية", "customer",
                     vat_number="311111111111113", username="t")
    vs = add_entity(c, "مورد ضريبي", "supplier",
                    vat_number="300000000000003", username="t")

    print("— المبيعات العادية: ذهبٌ فقط · أجورٌ فقط · الاثنان")
    b0 = tf.balance(c)
    a = tf.create_sale(c, cus, [{"wo_no": "", "weight": 10, "karat": 18,
                                 "wage": 0}], D, "t", "wage", vat=False)
    check("ذهبٌ فقط بلا رقم: على العميل 10 جم ولا ريال",
          ent_bal(c, cus) == (10.0, 0.0) and a["grand_total"] == 0
          and tf.balance(c) == round(b0 - 10, 3), (ent_bal(c, cus), a))
    check("وسُمّي السطر «ذهب»", tf.lines_of(c, a["id"])[0]["wo_no"] == "ذهب")
    b = tf.create_sale(c, cus, [{"amount": 350}], D, "t", "wage", vat=False)
    check("أجورٌ فقط: على العميل 350 ريال ولا وزن",
          ent_bal(c, cus) == (10.0, 350.0) and b["grand_total"] == 350.0
          and tf.balance(c) == round(b0 - 10, 3), (ent_bal(c, cus), b))
    ln = dict(tf.lines_of(c, b["id"])[0])
    check("وسُمّي «أجور» بلا وزنٍ ولا أجر جرام", ln["wo_no"] == "أجور"
          and ln["weight"] == 0 and ln["wages"] == 350.0, ln)
    e = tf.create_sale(c, cus, [
        {"wo_no": "X1", "weight": 5, "karat": 21, "wage": 10},
        {"wo_no": "تلميع", "amount": 40}, {"weight": 2, "karat": 18}],
        D, "t", "wage", vat=False)
    check("الثلاثة في فاتورةٍ واحدة: 7 جم و90 ريال",
          e["grand_total"] == 90.0 and ent_bal(c, cus) == (17.0, 440.0),
          (e, ent_bal(c, cus)))
    g = tf.create_sale(c, cus, [
        {"wo_no": "G1", "weight": 2, "karat": 18, "wage": 10,
         "gold_price": 200}, {"amount": 30}], D, "t", "gram",
        gold_price=200, price_karat=18, vat=False)
    check("«سعر الجرام + الأجر» ومعه مبلغٌ فقط: 420 + 30",
          g["grand_total"] == 450.0, g)
    g2 = tf.create_sale(c, cus, [{"amount": 25}], D, "t", "gram", vat=False)
    check("وكلها «مبلغ فقط» لا تطلب سعر الجرام", g2["grand_total"] == 25.0)
    w = tf.create_sale(c, None, [{"amount": 60}], D, "t", "wage",
                       buyer_name="زبون", pay_mode="cash",
                       pay_account_id=acc_id(c, "1400"), vat=False)
    check("والعميل النقدي يُحاسَب بأجورٍ فقط", w["grand_total"] == 60.0)
    check("سطرٌ بلا وزنٍ ولا مبلغ مرفوض", raises(lambda: tf.create_sale(
        c, cus, [{"wo_no": "Z"}], D, "t", "wage", vat=False), "أو المبلغ"))
    check("ومبلغٌ سالب مرفوض", raises(lambda: tf.create_sale(
        c, cus, [{"amount": -5}], D, "t", "wage", vat=False), "سالباً"))
    check("الضريبية: مبلغٌ بلا وزن مرفوض كما كان", raises(
        lambda: tf.create_sale(c, com, [{"wo_no": "T", "amount": 50}], D, "t",
                               "wage", subtype="standard"), "اكتب الوزن"))
    check("والضريبية: سطرٌ بلا رقم مرفوض كما كان", raises(
        lambda: tf.create_sale(c, com, [{"weight": 5, "wage": 5}], D, "t",
                               "wage", subtype="standard"), "الباركود"))
    ok, info = ledger_ok(c)
    check("الدفتر متزن", ok, info)

    print("— أجورٌ فقط مع أطقم الخزنة")
    sp.create_purchase(c, sup, D, "", [
        {"wo_no": "V-1", "registered": 12, "karat": 18, "wage": 3}], "t",
        pricing="wage", mode="vault", vat=False)
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='V-1'"
                    " AND is_deleted=0").fetchone()[0]
    v0 = ent_bal(c, cus)
    v = tx.create_invoice(c, cus, [
        {"work_order_id": wid, "weight": 12, "wage_override": 5,
         "pieces": 1, "karat": 18},
        {"wage_only": True, "amount": 15, "note": "تركيب"}], D, "t", "wage",
        vat=False)
    check("طقمٌ وأجورٌ فقط: 60 + 15 = 75 وخرج الطقم",
          v["grand_total"] == 75.0 and ent_bal(c, cus) == (
              round(v0[0] + 12, 3), round(v0[1] + 75, 2)), (v, v0))
    check("والضريبية بالأطقم ترفض سطر الأجور كما كانت", raises(
        lambda: tx.create_invoice(c, com, [
            {"wage_only": True, "amount": 15}], D, "t", "wage",
            subtype="standard"), "أجر فقط"))
    doc_delete.delete(c, inv(c, v["id"])["entry_id"], "t", "تجربة")
    check("حذفها يعيد الطقم والحساب", ent_bal(c, cus) == v0 and c.execute(
        "SELECT status FROM work_orders WHERE id=?",
        (wid,)).fetchone()[0] == "in_stock", ent_bal(c, cus))

    print("— المشتريات العادية: وزنٌ فقط · مبلغٌ فقط")
    s0, b0 = ent_bal(c, sup), tf.balance(c)
    p = sp.create_purchase(c, sup, D, "", [{"registered": 20, "karat": 18}],
                           "t", pricing="wage", mode="free", vat=False)
    check("وزنٌ فقط بلا رقم: للمورد 20 جم ولا ريال، ودخل 1230",
          p["total"] == 0 and ent_bal(c, sup) == (
              round(s0[0] - 20, 3), s0[1])
          and tf.balance(c) == round(b0 + 20, 3), (p, s0, ent_bal(c, sup)))
    q = sp.create_purchase(c, sup, D, "", [{"amount": 500}], "t",
                           pricing="wage", mode="free", vat=False)
    check("مبلغٌ فقط: للمورد 500 ولا وزن", q["total"] == 500.0
          and ent_bal(c, sup) == (round(s0[0] - 20, 3),
                                  round(s0[1] - 500, 2)), ent_bal(c, sup))
    check("وسُمّي «مبلغ»", sp.get(c, q["id"])["lines"][0]["wo_no"] == "مبلغ")
    q2 = sp.create_purchase(c, sup, D, "", [
        {"wo_no": "V-2", "registered": 8, "karat": 18, "wage": 2},
        {"amount": 9}], "t", pricing="wage", mode="vault", vat=False)
    check("وإلى الخزنة: طقمٌ ومعه مبلغٌ فقط (16 + 9)", q2["total"] == 25.0
          and c.execute("SELECT COUNT(*) FROM work_orders WHERE is_deleted=0"
                        " AND work_order_no IN ('V-2','مبلغ')").fetchone()[0]
          == 1, q2)
    check("وزنٌ بلا رقمٍ إلى الخزنة مرفوض ويدلّ على اليدوي", raises(
        lambda: sp.create_purchase(c, sup, D, "", [{"registered": 4,
                                                    "karat": 18}], "t",
                                   pricing="wage", mode="vault", vat=False),
        "إدخال يدوي"))
    check("الضريبية: مبلغٌ بلا وزن مرفوض كما كان", raises(
        lambda: sp.create_purchase(c, vs, D, "S1", [
            {"wo_no": "T", "amount": 50}], "t", pricing="wage",
            mode="free")))
    check("والضريبية بإجمالي صفر مرفوضة كما كانت", raises(
        lambda: sp.create_purchase(c, vs, D, "S2", [
            {"wo_no": "T", "registered": 5, "karat": 18}], "t",
            pricing="wage", mode="free"), "صفر"))
    doc_delete.delete(c, q2["entry_id"], "t", "تجربة")
    doc_delete.delete(c, q["entry_id"], "t", "تجربة")
    doc_delete.delete(c, p["entry_id"], "t", "تجربة")
    check("حذفها كلها يعيد المورد والمخزون كما كانا",
          ent_bal(c, sup) == s0 and tf.balance(c) == b0,
          (s0, ent_bal(c, sup)))

    print("— مرتجع المشتريات العادي")
    r1 = sp.create_purchase(c, sup, D, "", [
        {"registered": 6, "karat": 18}, {"amount": 70}], "t",
        pricing="wage", mode="free", vat=False, ret=True)
    d1 = sp.get(c, r1["id"])
    check("يخرج 6 جم و70 ريال من حساب المورد والمخزون",
          ent_bal(c, sup) == (round(s0[0] + 6, 3), round(s0[1] + 70, 2))
          and tf.balance(c) == round(b0 - 6, 3), (s0, ent_bal(c, sup)))
    check("نوعه مرتجعٌ عادي برقم PSR", d1["kind"] == "purchase_return"
          and d1["plain"] == 1 and d1["doc_no"].startswith("PSR"), d1)
    check("لا يدخل إقرار المشتريات ولا سجلّه", sp.totals(c, D, D)["n"] == 0
          and not any(x["id"] == r1["id"] for x in sp.tax_register(c, D, D)))
    check("في 5565 لا في مردودات الضريبية", bal(c, "5565")[1] == -70.0
          and bal(c, "5545") == (0.0, 0.0), (bal(c, "5565"), bal(c, "5545")))
    from models import journal as _j
    check("واسمه في القيود «مرتجع مشتريات عادي»", _j._doc_info(
        c, "set_purchases", r1["id"], {})[1] == "مرتجع مشتريات عادي")
    pno = r1["doc_no"]
    res = doc_delete.delete(c, r1["entry_id"], "t", "تجربة")
    check("ويُحذف فيعود كل شيء", ent_bal(c, sup) == s0
          and tf.balance(c) == b0, (res, ent_bal(c, sup)))
    r2 = sp.create_purchase(c, sup, D, "", [{"amount": 10}], "t",
                            pricing="wage", mode="free", vat=False, ret=True)
    check("والتالي يأخذ رقمه", r2["doc_no"] == pno, r2["doc_no"])
    check("المرتجع الحر الضريبي مرفوض", raises(lambda: sp.create_purchase(
        c, vs, D, "S3", [{"wo_no": "T", "registered": 5, "karat": 18,
                          "wage": 3}], "t", mode="free", ret=True),
        "الأصلية"))

    print("— مرتجع المبيعات العادي")
    c0, b0 = ent_bal(c, cus), tf.balance(c)
    m1 = tf.create_sale(c, cus, [{"weight": 4, "karat": 18},
                                 {"amount": 45}], D, "t", "wage",
                        vat=False, ret=True)
    r = inv(c, m1["id"])
    check("يعود 4 جم للمخزون ويُنقص العميل 4 جم و45 ريال",
          ent_bal(c, cus) == (round(c0[0] - 4, 3), round(c0[1] - 45, 2))
          and tf.balance(c) == round(b0 + 4, 3), (c0, ent_bal(c, cus)))
    check("نوعه مرتجعٌ بلا ضريبة ولا إشعار", r["kind"] == "sale_return"
          and r["vat_applied"] == 0 and tx.is_plain(c, m1["id"])
          and not r["qr_base64"], r)
    check("لا يدخل سجل الإقرار", not any(
        x["id"] == m1["id"] for x in tx.sales_register(c, D, D)))
    from models import reports
    vr = reports.vat_return(c, D, D)
    check("والإقرار صفرٌ كله (لا ضريبية في اليوم)",
          abs(vr["output_vat"]) < 0.01 and abs(vr["set_sales_base"]) < 0.01,
          vr)
    doc_delete.delete(c, r["entry_id"], "t", "تجربة")
    check("ويُحذف فيعود كل شيء", ent_bal(c, cus) == c0
          and tf.balance(c) == b0, ent_bal(c, cus))
    check("المرتجع الحر الضريبي مرفوض", raises(lambda: tf.create_sale(
        c, com, [{"wo_no": "T", "weight": 5, "wage": 3}], D, "t", "wage",
        subtype="standard", ret=True), "إشعارٌ دائن"))
    ok, info = ledger_ok(c)
    check("الدفتر متزن", ok, info)
    ok, info = guard_clean(c)
    check("حارس المخزون نظيف", ok, info)
    from models import self_audit as _sa
    bad = _sa.scan(c, deep=True)
    # السالب في 1230 من التجربة نفسها (بيعٌ قبل شراء) — تنبيهٌ لا خطأ
    check("المدقّق الآلي: لا خطأ", not [x for x in bad
                                         if x[0] == _sa.ERROR], bad)

# ══════════════════════════ الشاشات كما يكتب المستخدم ══════════════════════════
print("— الشاشات")
from PyQt5 import QtCore, QtTest, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.tax_plain_docs as tpd  # noqa: E402
import ui.tax_purchases_screen as tps  # noqa: E402
import ui.tax_sales_screen as tsc  # noqa: E402
import ui.tax_sets_sales as tss  # noqa: E402
import ui.widgets.common as uc  # noqa: E402
from services import print_manager as pm  # noqa: E402

ERRS, POSTED, CONF = [], [], []
for mod in (tss, tps):
    mod.confirm_post = lambda _p, t, *a, **k: CONF.append(t) or True
    mod.posted = lambda _p, msg, doc, did, **k: POSTED.append((doc, did, msg))
    mod.err = lambda _p, e: ERRS.append(str(e))
tpd.ask = lambda *a, **k: True
tpd.info = lambda *a, **k: None
tpd.err = tsc.err = lambda _p, e: ERRS.append(str(e))
uc.info = lambda *a, **k: None
USER = {"username": "t", "role": "admin"}


def typed(tab, no="", w=0, amount="", rate=0):
    """يكتب في خانات السطر بالترتيب كما يفعل المستخدم."""
    if no:
        tab.e_wo.setText(no)
        tab.e_wo.editingFinished.emit()
    if amount and amount[0] == "<":          # المبلغ قبل الوزن
        tab.e_net.setText(amount[1:])
        tab.e_net.textEdited.emit(amount[1:])
    if w:
        tab.e_reg.setValue(w)
    if rate:
        tab.e_rate.setValue(rate)
    if amount and amount[0] != "<":
        tab.e_net.setText(amount)
        tab.e_net.textEdited.emit(amount)
    app.processEvents()
    return tab.add_item()


def cell(tab, r, c):
    it = tab.tbl.item(r, c)
    return it.text() if it else ""


sale = tsc.TaxSalesScreen(USER)
buy = tps.TaxPurchasesScreen(USER)
for scr, eid, kind, name in ((sale, cus, "sale", "المبيعات"),
                             (buy, sup, "purchase", "المشتريات")):
    print(f"— {name}: الفاتورة العادية")
    tab = scr.inv_tab
    tab.reload()
    party = tab.customer if kind == "sale" else tab.supplier
    tab.vat_kind.b_tax.setChecked(True)
    app.processEvents()
    ERRS.clear()
    typed(tab, w=5)
    check("الضريبية: سطرٌ بلا رقم لا يُضاف", not tab.items, tab.items)
    tab.clear()
    tab.vat_kind.b_plain.setChecked(True)
    app.processEvents()
    tab.src_mode.set_mode("free")
    tab.pricing.mode.setCurrentIndex(tab.pricing.mode.findData("wage"))
    app.processEvents()
    party.setCurrentIndex(party.findData(eid))
    ERRS.clear()
    check("ذهبٌ فقط: الوزن وحده يُضاف", typed(tab, w=10)
          and cell(tab, 0, tab.C_PIC + 1) == "ذهب", (ERRS, tab.items))
    auto = "أجور" if kind == "sale" else "مبلغ"
    check("مبلغٌ فقط: المبلغ وحده يُضاف", typed(tab, amount="250")
          and cell(tab, 1, tab.C_PIC + 1) == auto
          and cell(tab, 1, tab.C_NET) == "250.00", (ERRS, tab.items))
    check("وتظهر خاناته الفارغة «—» لا أصفاراً",
          [cell(tab, 1, i) for i in (4, 5, 6, tab.C_RATE)] == ["—"] * 4,
          [cell(tab, 1, i) for i in (4, 5, 6, tab.C_RATE)])
    check("الاثنان معاً بلا رقم: 5 × 20", typed(tab, w=5, rate=20)
          and cell(tab, 2, tab.C_NET) == "100.00", (ERRS, tab.items))
    check("المبلغ أولاً ثم الوزن: يبقى المبلغ ويُحسب الأجر (300 ÷ 6)",
          typed(tab, w=6, amount="<300")
          and cell(tab, 3, tab.C_NET) == "300.00"
          and cell(tab, 3, tab.C_RATE) == "50.00", (ERRS, tab.items))
    check("وصفٌ حر لسطر المبلغ", typed(tab, no="تلميع", amount="10")
          and cell(tab, 4, tab.C_PIC + 1) == "تلميع", (ERRS, tab.items))
    check("الإجمالي 660", tab.totals.text(tab.totals.c_total) == "660.00",
          tab.totals.text(tab.totals.c_total))
    n = len(tab.items)
    ERRS.clear()
    tab.add_item()
    check("سطرٌ فارغ: رسالةٌ «اكتب الوزن أو المبلغ» ولا يُضاف",
          len(tab.items) == n and ERRS == ["اكتب الوزن أو المبلغ"], ERRS)
    ERRS.clear()
    tab.e_rate.setValue(9)
    tab.add_item()
    check("أجر جرامٍ بلا وزن: يُدلّ على خانة «المبلغ»", len(tab.items) == n
          and "خانة «المبلغ»" in (ERRS or [""])[0], ERRS)
    tab._clear_entry()
    ERRS.clear()
    # الوزن كُتب ثم مُسح: المبلغ المحسوب منه لا يصير «مبلغاً فقط»
    tab.e_reg.setValue(10)
    tab.e_rate.setValue(20)
    tab.e_reg.setValue(0)
    app.processEvents()
    check("وزنٌ مُسح: المبلغ المحسوب يُمسح معه", tab.e_net.text() == ""
          and tab._typed_amount() == 0, tab.e_net.text())
    tab._clear_entry()
    tab._edit(1)
    check("تصحيح سطر المبلغ يعيده إلى خانته", tab.e_net.text() == "250.00"
          and tab.e_wo.text() == "" and tab.e_reg.value() == 0,
          (tab.e_net.text(), tab.e_wo.text()))
    tab.e_net.setText("240")
    tab.e_net.textEdited.emit("240")
    check("ويُضاف بمبلغه الجديد", tab.add_item()
          and tab.items[-1].get("amount") == 240.0, tab.items[-1:])
    # سطرٌ معلّق في الإدخال يُضاف مع الترحيل
    tab.e_net.setText("5")
    tab.e_net.textEdited.emit("5")
    tab.post()
    check("الترحيل يضيف السطر المكتوب ولم يُضف", not ERRS and POSTED
          and "منها 3 مبلغٌ فقط" in CONF[-1], (ERRS, CONF[-1:]))
    did = POSTED[-1][1]
    with db() as c:
        if kind == "sale":
            r = inv(c, did)
            got = (r["total_weight"], r["grand_total"], r["invoice_no"])
        else:
            r = sp.get(c, did)
            got = (r["total_weight"], r["total"], r["doc_no"])
    check("المرحَّلة: 21 جم و655 ريال", got[:2] == (21.0, 655.0), got)
    doc = "invoice" if kind == "sale" else "set_purchase"
    html = pm.build_body(doc, did)
    check("وتُطبع: سطر المبلغ بلا وزن ولا عيار", "تلميع" in html
          and auto in html and "655.00" in html)
    scr.edit_plain(did)
    check("التعديل يعيد أسطرها كلها بأنواعها", len(tab.items) == 6
          and [bool(x.get("amount")) for x in tab.items]
          == [False, False, False, True, True, True], tab.items)
    tab._del(5)
    tab.post()
    nid = POSTED[-1][1]
    with db() as c:
        r = inv(c, nid) if kind == "sale" else sp.get(c, nid)
        check("ويُحفظ برقمها (650)", not ERRS and got[2] == (
            r.get("invoice_no") or r.get("doc_no")) and (
            r.get("grand_total") or r.get("total")) == 650.0, (ERRS, dict(r)))

    # من أطقم الخزنة ومعها مبلغٌ فقط
    tab.src_mode.set_mode("vault")
    app.processEvents()
    party.setCurrentIndex(party.findData(eid))
    ERRS.clear()
    vno = "V-1" if kind == "sale" else "V-9"
    typed(tab, no=vno, w=0 if kind == "sale" else 3)
    check("الخزنة: الطقم يُضاف برقمه", len(tab.items) == 1, (ERRS, tab.items))
    check("ومعه مبلغٌ فقط", typed(tab, amount="33") and len(tab.items) == 2,
          (ERRS, tab.items))
    ERRS.clear()
    typed(tab, w=4)
    check("ووزنٌ بلا رقم لا يُضاف ويُدلّ على اليدوي", len(tab.items) == 2
          and "إدخال يدوي حر" in (ERRS or [""])[0], ERRS)
    tab._clear_entry()
    ERRS.clear()
    tab.post()
    vid = POSTED[-1][1]
    check("وتُرحَّل", not ERRS, ERRS)
    pm.build_body(doc, vid)
    scr.edit_plain(vid)
    check("وتعود للتعديل بطقمها ومبلغها", len(tab.items) == 2
          and tab.items[1].get("amount") == 33.0 and not tab._free(),
          tab.items)
    tab.cancel_edit()
    tab.src_mode.set_mode("free")
    app.processEvents()

    print(f"— {name}: المرتجع العادي")
    ret = scr.ret_tab if kind == "purchase" else scr.cn_tab
    check("تبويب المرتجع يفتح «ضريبي» كما كان", not ret.kind.is_plain()
          and ret.stack.currentIndex() == 0)
    ret.kind.b_plain.setChecked(True)
    app.processEvents()
    rt = ret.plain
    check("«عادي» يفتح شاشة المرتجع العادي بلا نوعٍ ولا مصدر",
          ret.stack.currentIndex() == 1 and rt._plain()
          and rt.kind_field.isHidden() and rt.mode_field.isHidden()
          and "مرتجع" in rt.btn_post.text(), rt.btn_post.text())
    party = rt.customer if kind == "sale" else rt.supplier
    party.setCurrentIndex(party.findData(eid))
    with db() as c:
        b4, s4 = ent_bal(c, eid), tf.balance(c)
    ERRS.clear()
    typed(rt, w=3)
    typed(rt, amount="80")
    typed(rt, no="V-1", w=1)
    rt.post()
    rid = POSTED[-1][1]
    check("يُرحَّل بوزنٍ فقط ومبلغٍ فقط", not ERRS
          and "مرتجع" in POSTED[-1][2], (ERRS, POSTED[-1:]))
    check("ويُنبَّه أن رقم الطقم المسجّل لا يتحرك في الخزنة",
          "V-1" in CONF[-1] and "حالة الطقم" in CONF[-1], CONF[-1])
    sg = -1 if kind == "sale" else 1
    with db() as c:
        check("الحساب والمخزون يتحركان عكس الفاتورة",
              ent_bal(c, eid) == (round(b4[0] + sg * 4, 3),
                                  round(b4[1] + sg * 80, 2))
              and tf.balance(c) == round(s4 - sg * 4, 3),
              (b4, ent_bal(c, eid), s4, tf.balance(c)))
    html = pm.build_body(doc, rid)
    title = "مرتجع مبيعات" if kind == "sale" else "مرتجع مشتريات"
    check(f"ورقته «{title}» بلا «على الفاتورة» ولا ضريبة", title in html
          and "على الفاتورة" not in html
          and "ضريبة المدخلات" not in html and "إشعار" not in html)
    pl = scr.plain_tab
    pl.period.set_mode("all")
    pl.reload()
    row = next((i for i, x in enumerate(pl._rows) if x["id"] == rid
                and x["ret"]), -1)
    check("سجل «الفواتير العادية» يعرضه «مرتجع»", row >= 0
          and pl.tbl.item(row, 1).text() == "مرتجع", pl._rows[:3])
    pl._edit(row)
    app.processEvents()
    check("«تعديل» يعيده إلى تبويب المرتجع بأسطره",
          scr.tabs.currentIndex() == 1 and ret.kind.is_plain()
          and rt._editing and len(rt.items) == 3, (ERRS, rt.items))
    rt._del(2)
    rt.post()
    pl.reload()
    row = next(i for i, x in enumerate(pl._rows)
               if x["id"] == POSTED[-1][1] and x["ret"])
    check("ويُحفظ برقمه", not ERRS and pl._rows[row]["weight"] == 3.0, ERRS)
    pl._delete(row)
    with db() as c:
        check("ويُحذف من السجل فيعود الحساب والمخزون", not ERRS
              and ent_bal(c, eid) == b4 and tf.balance(c) == s4,
              (ERRS, b4, ent_bal(c, eid)))
    # Enter: من الرقم الفارغ يتقدّم، ومن آخر خانةٍ بلا شيء إلى «المبلغ»
    rt.show()
    rt._clear_entry()
    check("Enter في آخر السطر الفارغ ينتقل إلى «المبلغ» بلا رسالة",
          rt._enter_last() is rt.e_net and not ERRS, ERRS)
    rt.e_reg.setValue(2)
    check("وبعد الوزن يضيف السطر ويعود لأوله",
          rt._enter_last() is rt.e_wo and len(rt.items) == 1, ERRS)
    rt.clear()
    rt.hide()

with db() as c:
    ok, info = ledger_ok(c)
    check("الدفتر متزن بعد الشاشات", ok, info)
    ok, info = guard_clean(c)
    check("حارس المخزون نظيف بعدها", ok, info)

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
