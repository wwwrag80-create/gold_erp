"""المشتريات / مرتجع المشتريات (5.12.74) — صورة شاشة المبيعات والمرتجعات.

    python3 tools/check_purchase_invoices.py

فاتورة المشتريات تُدخل الأطقم الخزنة والمورد **دائن** بالوزن والأجور، على
«مشتريات الأطقم» 5560 والمقابل الوزني 5549؛ ومرتجعها يُخرجها والمورد **مدين**
على «مردودات مشتريات الأطقم» 5565. والضريبة 15% **مدخلات** (1900) لا مخرجات،
بلا رمز QR ولا مستندٍ إلكتروني. ويُفحص: سلسلة الطقم وحالته، والرقم التجميعي،
وصندوق الكسر، والخصم (المكتسب 4600 · 4610)، والتعديل في المكان، والتحويل
والعكس والدمج والحذف والاستعادة، والمعلّقات لكل شاشة، وأن التقارير لا تعدّ
المشتريات مبيعات، وأن الفاتورة = قيدها (`doc_check`) في كل خطوة.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="purch_inv_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (inventory as inv, entities, invoices, doc_check,  # noqa
                    operations as ops, doc_delete, doc_restore, pending,
                    wo_moves)
from models.accounts import acc_id  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = "2026-12-10"


def row(no, g):
    return {"wo_no": no, "gold": g, "small_stones": 0, "big_stones": 0,
            "discount_rate": 0.5, "wage_per_gram": 20, "karat": 18}


with db() as c:
    inv.create_work_orders_batch(c, [row("00010", 100), row("611", 10)], D,
                                 "t")
    S = entities.add_entity(c, "مورد الأطقم", "supplier", username="t",
                            vat_number="300000000000003")
    S2 = entities.add_entity(c, "مورد ثانٍ", "supplier", username="t",
                             vat_number="300000000000013")
    C = entities.add_entity(c, "عميل البيع", "customer", username="t")
    W = {r[1]: r[0] for r in c.execute(
        "SELECT id, work_order_no FROM work_orders")}


def _b(c, a):
    return tuple(c.execute(
        "SELECT ROUND(COALESCE(SUM(l.gold_debit-l.gold_credit),0),3),"
        " ROUND(COALESCE(SUM(l.cash_debit-l.cash_credit),0),2)"
        " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id"
        " AND e.is_deleted=0 WHERE l.account_id=?", (a,)).fetchone())


def eb(e):
    with db() as c:
        return _b(c, entities.get_entity(c, e)["account_id"])


def bal(code):
    with db() as c:
        return _b(c, acc_id(c, code))


def clean():
    with db() as c:
        return doc_check.mismatches(c)


def status(no):
    with db() as c:
        return c.execute("SELECT status FROM work_orders WHERE"
                         " work_order_no=? AND is_deleted=0",
                         (no,)).fetchone()[0]


def stub(c, no, g):
    """طقمٌ جديد من المورد — كما تُنشئه الشاشة لرقمٍ غير مسجّل."""
    return inv.create_return_stub(c, no, g, 0, 0, 0.5, 15, "t")["id"]


with db() as c:
    b0 = {k: bal(k) for k in ("1200", "5560", "5549", "1900", "2100")}

print("── 1) فاتورة مشتريات بلا ضريبة: طقمان جديدان + 00010 (فاتورتان)")
with db() as c:
    w1, w2 = stub(c, "P-701", 10), stub(c, "P-702", 20)
    r = invoices.create_purchase(
        c, S, [{"work_order_id": w1, "wage_override": 15},
               {"work_order_id": w2, "wage_override": 15},
               {"work_order_id": W["00010"], "weight": 5,
                "wage_override": 10}], D, "t", apply_vat=False)
PID = r["id"]
check("رقمها B- ومرتجعها BR- (لا S ولا R)",
      r["invoice_no"].startswith("B-") and r["split"]["invoice_no"]
      .startswith("B-"), (r["invoice_no"], r["split"]["invoice_no"]))
check("trade='purchase' و kind='sale_return' (تدخل كالمرتجع)",
      r["trade"] == "purchase" and r["kind"] == "sale_return", r)
# 30 جم × 15 = 450 · و5 × 10 = 50
check("المورد دائن: 35 جم · 500 ريال", eb(S) == (-35.0, -500.0), eb(S))
check("مشتريات الأطقم 5560: 35 جم و500 مدينة · والمقابل 5549 دائن 35",
      bal("5560") == (35.0, 500.0) and bal("5549") == (-35.0, 0.0),
      (bal("5560"), bal("5549")))
check("الطقمان في الخزنة", status("P-701") == "in_stock"
      and status("P-702") == "in_stock", (status("P-701"), status("P-702")))
with db() as c:
    bulk = c.execute("SELECT registered_weight FROM work_orders WHERE id=?",
                     (W["00010"],)).fetchone()[0]
check("رصيد 00010 زاد 5 (100 ← 105)", abs(bulk - 105) < 1e-6, bulk)
check("لا ضريبة مخرجات ولا QR", bal("2100") == b0["2100"]
      and not r["qr_base64"], (bal("2100"), r["qr_base64"]))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 2) فاتورة مشتريات ضريبية: ضريبة مدخلات 1900 لا مخرجات")
with db() as c:
    w3 = stub(c, "P-703", 40)
    rv = invoices.create_purchase(
        c, S, [{"work_order_id": w3, "wage_override": 10}], D, "t",
        apply_vat=True)
check("الضريبة 60 (15% من 400) على 1900 مدينة",
      rv["vat"] == 60.0 and bal("1900") == (0.0, 60.0), (rv["vat"],
                                                         bal("1900")))
check("ضريبة المخرجات 2100 لم تُمسّ", bal("2100") == b0["2100"],
      bal("2100"))
check("المورد دائن بالإجمالي شامل الضريبة (460)",
      eb(S) == (-75.0, -960.0), eb(S))
check("بلا رمز QR (فاتورة المورد يصدرها المورد)", not rv["qr_base64"],
      rv["qr_base64"])
with db() as c:
    nd = c.execute("SELECT COUNT(*) FROM sqlite_master WHERE"
                   " name='fatoora_documents'").fetchone()[0]
    nf = (c.execute("SELECT COUNT(*) FROM fatoora_documents WHERE"
                    " source_table='invoices' AND source_id=?",
                    (rv["id"],)).fetchone()[0] if nd else 0)
check("ولا مستند فوترة إلكترونية", nf == 0, nf)
check("الفاتورة = قيدها", clean() == [], clean())

print("── 3) مرتجع مشتريات: يخرج الطقم والمورد مدين وتنعكس الضريبة")
with db() as c:
    rr = invoices.create_purchase_return(
        c, S, [{"work_order_id": w3, "wage_override": 10}], D, "t",
        apply_vat=True)
check("رقمه BR-", rr["invoice_no"].startswith("BR-"), rr["invoice_no"])
check("الطقم خرج من الخزنة", status("P-703") == "sold", status("P-703"))
check("1900 صفر بعد المرتجع · و5565 دائنة 40 جم و400",
      bal("1900") == (0.0, 0.0) and bal("5565") == (-40.0, -400.0),
      (bal("1900"), bal("5565")))
check("المورد عاد إلى 35 جم · 500", eb(S) == (-35.0, -500.0), eb(S))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 4) بيع طقمٍ مشترى من شاشة المبيعات (إيراد لا مشتريات)")
with db() as c:
    rs = invoices.create_sale(c, C, [{"work_order_id": w1,
                                      "wage_override": 25}], D, "t",
                              apply_vat=False)
check("فاتورة بيع S- والعميل مدين 10 جم · 250",
      rs["invoice_no"].startswith("S-") and eb(C) == (10.0, 250.0),
      (rs["invoice_no"], eb(C)))
with db() as c:
    lw = invoices.last_wage(c, w1)
check("آخر أجر للطقم يُقرأ", lw is not None, lw)
check("الفاتورة = قيدها", clean() == [], clean())

print("── 5) مرتجع مشتريات لطقمٍ بِيع — يُرفض (ليس في الخزنة)")
_e = ""
try:
    with db() as c:
        invoices.create_purchase_return(c, S, [{"work_order_id": w1}], D,
                                        "t", apply_vat=False)
except ValueError as e:
    _e = str(e)
check("رُفض برسالة", bool(_e), _e)

print("── 6) لا مشتريات من جهةٍ داخلية")
with db() as c:
    internal = c.execute("SELECT id FROM entities WHERE"
                         " entity_type='internal' LIMIT 1").fetchone()
_e = ""
if internal:
    try:
        with db() as c:
            w9 = stub(c, "P-709", 5)
            invoices.create_purchase(c, internal[0],
                                     [{"work_order_id": w9}], D, "t")
    except ValueError as e:
        _e = str(e)
check("رُفضت", "داخلية" in _e or not internal, _e)

print("── 6ب) ضريبة المدخلات تحتاج رقم المورد الضريبي")
_e = ""
try:
    with db() as c:
        w8 = stub(c, "P-708", 5)
        invoices.create_purchase(c, C, [{"work_order_id": w8}], D, "t",
                                 apply_vat=True)
except ValueError as e:
    _e = str(e)
check("مشتريات بضريبة من جهةٍ بلا رقمٍ ضريبي تُرفض",
      "رقمٍ ضريبي" in _e, _e)

print("── 7) الخصم: خصم مكتسب من المورد (4600 نقداً · 4610 وزناً)")
with db() as c:
    w4 = stub(c, "P-704", 10)
    rd = invoices.create_purchase(
        c, S2, [{"work_order_id": w4, "wage_override": 20}], D, "t",
        apply_vat=False, discount={"cash": 30})
check("المورد: 10 جم و(200 − 30) = 170 دائن", eb(S2) == (-10.0, -170.0),
      eb(S2))
check("4600 دائن 30 · و5200 (خصم مسموح به) لم يُمسّ",
      bal("4600") == (0.0, -30.0) and bal("5200") == (0.0, 0.0),
      (bal("4600"), bal("5200")))
with db() as c:
    invoices.update_invoice(c, rd["id"], [{"work_order_id": w4,
                                           "weight": 10,
                                           "wage_override": 20}], "t",
                            discount={"gold": 1})
check("تعديل الخصم إلى وزن: المورد 9 جم و200 · 4610 دائن 1 جم",
      eb(S2) == (-9.0, -200.0) and bal("4610") == (-1.0, 0.0)
      and bal("4600") == (0.0, 0.0), (eb(S2), bal("4610"), bal("4600")))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 8) التعديل في المكان: الوزن والأجر والضريبة")
with db() as c:
    invoices.update_invoice(c, rd["id"], [{"work_order_id": w4,
                                           "weight": 10,
                                           "wage_override": 30}], "t",
                            apply_vat=True)
    x = c.execute("SELECT invoice_no, vat_amount, qr_base64, trade FROM"
                  " invoices WHERE id=?", (rd["id"],)).fetchone()
check("رقمها ثابت B- · ضريبة 45 · بلا QR · ما زالت مشتريات",
      x[0] == rd["invoice_no"] and x[1] == 45.0 and not x[2]
      and x[3] == "purchase", tuple(x))
check("1900 مدين 45", bal("1900") == (0.0, 45.0), bal("1900"))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 9) التحويل لمورد آخر · وعكس النوع · يبقيان مشتريات")
with db() as c:
    w6, w7 = stub(c, "P-706", 6), stub(c, "P-707", 7)
    r67 = invoices.create_purchase(
        c, S, [{"work_order_id": w6, "wage_override": 10},
               {"work_order_id": w7, "wage_override": 10}], D, "t",
        apply_vat=False)
    t = ops.transfer_invoice(c, r67["id"], S2, "t")
    tn = c.execute("SELECT trade, kind FROM invoices WHERE id=?",
                   (t["new_id"],)).fetchone()
check("الجديدة مشتريات على المورد الثاني",
      tuple(tn) == ("purchase", "sale_return")
      and t["new_no"].startswith("B-"), (tuple(tn), t["new_no"]))
check("الفاتورة = قيدها", clean() == [], clean())
with db() as c:
    f = ops.flip_invoice(c, t["new_id"], S2, "t")
    fn = c.execute("SELECT trade, kind FROM invoices WHERE id=?",
                   (f["new_id"],)).fetchone()
check("عكس النوع: مرتجع مشتريات BR-",
      tuple(fn) == ("purchase", "sale") and f["new_no"].startswith("BR-")
      and f["label"] == "مرتجع مشتريات", (tuple(fn), f))
check("الطقم P-706 خرج بمرتجع المشتريات", status("P-706") == "sold",
      status("P-706"))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 10) الدمج: لا مبيعات مع مشتريات")
_e = ""
try:
    with db() as c:
        ops.merge_check(c, [rs["id"], rd["id"]])
except ValueError as e:
    _e = str(e)
check("رُفض", bool(_e), _e)

print("── 11) الحذف والاستعادة")
with db() as c:
    w5 = stub(c, "P-705", 8)
    r5 = invoices.create_purchase(c, S, [{"work_order_id": w5,
                                          "wage_override": 10}], D, "t",
                                  apply_vat=False)
s_before = eb(S)
with db() as c:
    eid = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                    (r5["id"],)).fetchone()[0]
    doc_delete.delete(c, eid, "t")
check("الحذف يعيد المورد ويُخرج الطقم",
      eb(S) == (round(s_before[0] + 8, 3), round(s_before[1] + 80, 2)),
      (s_before, eb(S)))
with db() as c:
    lst = doc_restore.deleted_docs(c)
row5 = [d for d in lst if d["eid"] == eid]
check("في شاشة المحذوفات باسمه «فاتورة المشتريات» ووزنه 8 لا 16",
      bool(row5) and row5[0]["label"] == "فاتورة المشتريات"
      and row5[0]["gold"] == 8.0 and row5[0]["cash"] == 80.0,
      row5[0] if row5 else lst)
with db() as c:
    out = doc_restore.restore(c, eid, "t")
check("الاستعادة تعيد رقمه وأثره", out["no"] == r5["invoice_no"]
      and eb(S) == s_before and status("P-705") == "in_stock",
      (out, eb(S), status("P-705")))
check("الفاتورة = قيدها", clean() == [], clean())

print("── 12) المعلّقات لكل شاشة")
with db() as c:
    h1 = pending.hold_invoice(c, {"kind": "sale_return", "trade": "purchase",
                                  "customer_id": S, "items": [
                                      {"wo_id": w5, "weight": 8,
                                       "wage": 10}]}, "t")
    h2 = pending.hold_invoice(c, {"kind": "sale", "customer_id": C,
                                  "items": [{"wo_id": w5, "weight": 8,
                                             "wage": 10}]}, "t")
    hp = [h["id"] for h in pending.list_held(c, trade="purchase")]
    hs = [h["id"] for h in pending.list_held(c, trade="sale")]
check("كل شاشة ترى معلّقاتها", hp == [h1] and hs == [h2], (hp, hs))

print("── 13) التقارير: المشتريات ليست مبيعات")
from models import (day_feed, sales_analytics, customer_board,  # noqa: E402
                    reports, tax_invoices, purchases as _pu)
from services import print_manager as _pm  # noqa: E402
with db() as c:
    # عميلٌ يشتري منه المصنع أيضاً — لوحة العملاء لا تعدّ شراءه بيعاً
    w10 = stub(c, "P-710", 5)
    rc = invoices.create_purchase(c, C, [{"work_order_id": w10,
                                          "wage_override": 10}], D, "t",
                                  apply_vat=False)
    dd = day_feed.day(c, D)
    keys = {g["key"]: g for g in dd["groups"]}
    pur = [d for d in keys.get("purchase", {}).get("docs", [])
           if d["src"] == "invoices"]
    sale_nos = [str(d["no"]) for k in ("sale", "sale_return")
                for d in keys.get(k, {}).get("docs", [])]
check("الحركة اليومية: فواتير المشتريات في «المشتريات» لا في المبيعات",
      bool(pur) and not any(n.startswith("B") for n in sale_nos),
      (len(pur), sale_nos))
check("ومستند المشتريات بتفصيل فاتورته ووزنه",
      all(d["detail"] and d["weight"] > 0 for d in pur),
      [(d["no"], d["weight"]) for d in pur])
check("واسمه في الدفتر «مشتريات» / «مرتجع مشتريات»",
      {d["op"] for d in pur} <= {"مشتريات", "مرتجع مشتريات"},
      {d["op"] for d in pur})
with db() as c:
    spn = sales_analytics.sales_panel(c, S)
    rpn = sales_analytics.returns_panel(c, S)
    csp = sales_analytics.sales_panel(c, C)
check("تحليل المبيعات للمورد: لا مبيعات ولا مرتجع",
      spn["count"] == 0 and rpn["count"] == 0, (spn, rpn))
check("والعميل الذي اشترينا منه: مبيعاته فاتورته وحدها",
      csp["count"] == 1 and abs(csp["weight"] - 10) < 1e-6, csp)
with db() as c:
    brd = customer_board.board(c, None, D)
    c_acc = entities.get_entity(c, C)["account_id"]
rowc = [r for r in brd["rows"] if r["account_id"] == c_acc]
check("لوحة العملاء: شراؤنا منه «فواتير مشتريات» لا مرتجع",
      bool(rowc) and abs(rowc[0]["gold"]["sales"] - 10) < 1e-6
      and abs(rowc[0]["gold"]["returns"]) < 1e-6
      and "فواتير مشتريات" in rowc[0]["gold"]["other_parts"],
      rowc[0]["gold"] if rowc else brd["rows"])
with db() as c:
    vr = reports.vat_return(c, "2026-01-01", "2026-12-31")
check("الإقرار: ضريبة فواتير المشتريات مدخلات (45) والمبيعات صفر",
      vr["inv_purchases_vat"] == 45.0 and vr["sales_vat"] == 0.0
      and vr["input_vat"] == 45.0 and vr["output_vat"] == 0.0,
      {k: vr[k] for k in ("inv_purchases_vat", "sales_vat", "input_vat",
                          "output_vat")})
with db() as c:
    reg = tax_invoices.sales_register(c, "2026-01-01", "2026-12-31")
    vreg, vtot, _by = _pu.vat_register(c, "2026-01-01", "2026-12-31")
check("سجل المبيعات الضريبية بلا فاتورة مشتريات",
      not any(str(x["no"]).startswith("B") for x in reg),
      [x["no"] for x in reg])
inv_rows = [x for x in vreg if x.get("src") == "invoices"]
check("وسجل المشتريات الضريبية فيه فواتيرها (الضريبة الصافية 45)",
      len(inv_rows) == 3 and vtot["claimed"] == 45.0,
      ([x["purchase_no"] for x in inv_rows], vtot))
with db() as c:
    _wo, hrows = inv.item_history(c, "P-703")
kinds = [x.get("kind") for x in hrows]
check("سجلّ الطقم: «مشتريات» ثم «مرتجع مشتريات»",
      "مشتريات" in kinds and "مرتجع مشتريات" in kinds, kinds)
with db() as c:
    html_b = _pm._tpl_invoice(c, rv["id"])
    html_r = _pm._tpl_invoice(c, rr["id"])
check("ورقة الفاتورة: «المشتريات» و«اسم المورد»",
      "المشتريات" in html_b and "اسم المورد" in html_b
      and "اسم العميل" not in html_b, "")
check("وورقة المرتجع: «مرتجع المشتريات»", "مرتجع المشتريات" in html_r, "")
check("الفاتورة = قيدها", clean() == [], clean())

print("── 14) الشاشة: تُبنى وتُرحّل بالنوعين")
import ui.sales_screen as _ss  # noqa: E402
_msgs = []
# رسائل الخطأ نوافذ تنتظر «موافق» — تُسجَّل هنا بدل أن تُعلّق الفحص
_ss.err = lambda _p, e, *a, **k: _msgs.append(str(e))
_ss.info = _ss.posted = lambda *a, **k: None
from ui.purchase_invoices_screen import PurchaseInvoicesScreen  # noqa: E402
scr = PurchaseInvoicesScreen({"username": "t", "role_local": "accountant"})
scr.refresh()
check("نوعاها: فاتورة مشتريات · مرتجع مشتريات",
      [scr.kind.itemText(i) for i in range(scr.kind.count())]
      == ["فاتورة مشتريات", "مرتجع مشتريات"],
      [scr.kind.itemText(i) for i in range(scr.kind.count())])
check("لا جهات داخلية في قائمة المورد",
      not any(r["is_internal"] for r in scr.customers), "")
check("لا QR ولا إشعار مدين", not scr.qr_check.isVisibleTo(scr)
      and not scr.btn_tax_note.isVisibleTo(scr), "")
check("لون الشاشة: مشتريات أخضر", scr.page_tone()[1] == "فاتورة مشتريات",
      scr.page_tone())
_e = ""
try:
    scr.load_invoice(rs["id"])
except Exception as e:      # noqa: BLE001
    _e = str(e)
check("فاتورة بيع لا تُفتح فيها للتعديل",
      scr.editing_id is None and "تُعدَّل من شاشة" in (_msgs[-1:] or [""])[0],
      (scr.editing_id, _msgs[-1:]))
from ui.sales_screen import SalesScreen  # noqa: E402
ss = SalesScreen({"username": "t", "role_local": "accountant"})
ss.refresh()
ss.load_invoice(rd["id"])
check("وفاتورة مشتريات لا تُفتح في المبيعات للتعديل",
      ss.editing_id is None, ss.editing_id)
scr.load_invoice(rd["id"])
check("وتُفتح في شاشتها بنوعها",
      scr.editing_id == rd["id"]
      and scr.kind.currentText() == "فاتورة مشتريات"
      and len(scr.items) == 1, (scr.editing_id, scr.kind.currentText()))
scr.cancel_edit()

print("── 15) القيد كله متوازن والفواتير = قيودها")
with db() as c:
    ub = c.execute(
        "SELECT COUNT(*) FROM (SELECT e.id FROM journal_entries e JOIN"
        " journal_lines l ON l.entry_id=e.id WHERE e.is_deleted=0 GROUP BY"
        " e.id HAVING ABS(SUM(l.gold_debit-l.gold_credit))>0.001 OR"
        " ABS(SUM(l.cash_debit-l.cash_credit))>0.01)").fetchone()[0]
    bad_chain = wo_moves.bad_ids(c, [w2, w3, w4, w5, w6, w7])
check("لا قيد غير متوازن", ub == 0, ub)
check("سلسلة الأطقم منتظمة", not bad_chain, bad_chain)
check("الفواتير = قيودها", clean() == [], clean())

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
