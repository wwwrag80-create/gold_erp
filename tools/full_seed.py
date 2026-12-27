"""دفترٌ تجريبي فيه **كل نوعٍ من العمليات** (5.12.115) — لفحوص الشاشات والرابط.

يُستعمل من `check_crawl_ui` و`check_crawl_link`: قاعدةٌ مؤقتة وحدها، ولا
يُشغَّل وحده. كل عمليةٍ بدالّة البرنامج نفسها.
"""
import datetime


def seed(conn, n_wo=30, around=None):
    """يملأ القاعدة ويعيد أرقام ما أنشأه. ما يتعذّر يُعاد سببه في `skipped`.

    `around(اسم، دالّة)`: يُنادى بدل كل عمليةٍ فيفحص ما قبلها وما بعدها."""
    from models import (assets, fixing, inventory, invoices, journal, melting,
                        mfg_costs, opening_stock, payroll, period_end,
                        purchases, set_purchases, stocktake, vouchers)
    from models import tax_free as tf
    from models import tax_invoices as ti
    from models import workshop_losses as wl
    from models.accounts import acc_id
    from models.entities import add_entity
    today = datetime.date.today()

    def day(n):
        return (today - datetime.timedelta(days=n)).isoformat()

    d0, per, u = day(0), day(0)[:7], "admin"
    ids, skipped = {}, []

    def do(name, fn):
        sp = "seed_sp"
        conn.execute(f"SAVEPOINT {sp}")
        try:
            r = around(name, fn) if around else fn()
            conn.execute(f"RELEASE {sp}")
            ids[name] = r
            return r
        except Exception as e:                       # noqa: BLE001
            conn.execute(f"ROLLBACK TO {sp}")
            conn.execute(f"RELEASE {sp}")
            skipped.append((name, f"{type(e).__name__}: {e}"))
            return None

    def code(ent):
        return conn.execute(
            "SELECT a.code FROM accounts a JOIN entities e ON"
            " e.account_id=a.id WHERE e.id=?", (ent,)).fetchone()[0]

    a = add_entity(conn, "محل الياسمين", "customer", username=u,
                   phone="0500000001", open_cash=150, open_gold=4)
    b = add_entity(conn, "محل النخبة", "customer", username=u,
                   vat_number="300000000000003")
    s = add_entity(conn, "مورد الأحجار", "supplier", username=u,
                   vat_number="311111111111113")
    for name, typ in (("شريك أول", "partner"), ("عامل الجلي", "worker"),
                      ("موظف المبيعات", "employee")):
        do(typ, lambda name=name, typ=typ: add_entity(
            conn, name, typ, username=u, **(
                {} if typ == "partner" else {"basic_salary": 3000})))
    ids.update(A=a, B=b, S=s)
    inventory.create_work_orders_batch(conn, [
        {"wo_no": str(700 + i), "model_no": f"M{i % 5}", "gold": 8 + i % 7,
         "small_stones": .2, "big_stones": .5 if i % 2 else 0,
         "wage_per_gram": 12} for i in range(n_wo)], day(40), u)
    inventory.create_work_orders_batch(conn, [
        {"wo_no": "0010", "model_no": "", "gold": 60, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 3}], day(38), u)
    w = {r[1]: r[0] for r in conn.execute(
        "SELECT id, work_order_no FROM work_orders")}
    ids["W"] = w
    journal.manual_entry(conn, day(39), "تمويل", [
        {"account_id": acc_id(conn, "1400"), "cash_debit": 90000},
        {"account_id": acc_id(conn, "3110"), "cash_credit": 90000}], u)
    do("vin", lambda: vouchers.create_voucher(
        conn, "receipt", day(36), u, entity_id=a, notes="دفعة", rows=[
            {"kind": "gold", "weight": 50, "karat": 21, "notes": "كسر"},
            {"kind": "gold", "weight": 60, "karat": 18},
            {"kind": "gold", "weight": 5, "karat": 22},
            {"kind": "gold", "weight": 4, "karat": 24},
            {"kind": "cash", "amount": 750}]))
    do("vout", lambda: vouchers.create_voucher(
        conn, "payment", day(30), u, entity_id=s, rows=[
            {"kind": "gold", "weight": 4.1, "karat": 18},
            {"kind": "cash", "amount": 300}]))
    pick = lambda *n: [{"work_order_id": w[str(x)]} for x in n]  # noqa: E731
    do("sale", lambda: invoices.create_sale(
        conn, a, pick(700, 701, 702), day(33), u, apply_vat=False))
    do("sale_disc", lambda: invoices.create_sale(
        conn, a, pick(703), day(20), u, apply_vat=False,
        discount={"cash": 5}))
    do("sale_b", lambda: invoices.create_sale(
        conn, b, pick(704, 705), day(15), u, apply_vat=False))
    do("sale_ret", lambda: invoices.create_sale_return(
        conn, a, pick(701), day(12), u, apply_vat=False))
    do("purchase", lambda: invoices.create_purchase(
        conn, s, [{"work_order_id": w["700"], "wage_override": 9}], day(11),
        u, apply_vat=False))
    do("purchase_ret", lambda: invoices.create_purchase_return(
        conn, s, [{"work_order_id": w["706"], "wage_override": 9}], day(10),
        u, apply_vat=False))
    for i, k in enumerate(("gold", "cash", "both")):
        do(f"fix_{k}", lambda k=k, i=i: fixing.create_fixing(
            conn, a, 2.5 + i, 210, day(9 - i), u, kind=k))
    do("manual", lambda: journal.manual_entry(conn, day(8), "إيجار", [
        {"account_id": acc_id(conn, "5810"), "cash_debit": 250},
        {"account_id": acc_id(conn, "1400"), "cash_credit": 250}], u))
    do("melt_out", lambda: melting.create_disbursement(
        conn, [{"karat": 21, "weight": 10}, {"karat": 18, "weight": 4}],
        day(7), u))
    do("melt_in", lambda: melting.create_receipt(
        conn, [{"karat": 18, "weight": 6}], day(6), u))
    do("adjust", lambda: inventory.adjust_or_delete_wo(
        conn, w["710"], u, new_gold=31.25, new_small=.05, new_big=.9))
    out = conn.execute("SELECT id FROM work_orders WHERE status='sold' AND"
                       " work_order_no<>'0010' LIMIT 1").fetchone()
    do("adjust_out", lambda: inventory.adjust_or_delete_wo(
        conn, out[0], u, new_gold=9.5, new_small=.2, new_big=0))
    do("stocktake", lambda: stocktake.create_bulk_stocktake(
        conn, "1310", 100, day(5), u))
    lacc = next((x["id"] for x in wl.accounts(conn)
                 if x["code"] not in ("1200", "1210")), None)
    for kind in ("payment", "receipt"):
        do(f"loss_{kind}", lambda kind=kind: wl.create_loss(
            conn, lacc, 0, day(4), u, kind=kind, karat=21,
            actual_weight=1.75))
    do("exp", lambda: purchases.create_purchase(
        conn, "expense", s, "صيانة", 400, 60, day(4), u,
        supplier_invoice_no="N-1", account_code="5830"))
    do("exp_cash", lambda: purchases.create_purchase(
        conn, "expense", s, "ضيافة", 100, 15, day(3), u,
        supplier_invoice_no="N-2", account_code="5850", pay_mode="cash"))
    do("exp_ret", lambda: purchases.create_purchase(
        conn, "expense", s, "صيانة", 50, 7.5, day(3), u,
        supplier_invoice_no="N-3", account_code="5830", is_return=True))
    do("asset", lambda: assets.add_asset(
        conn, "مكينة ليزر", acc_id(conn, "1740"), 60000, 60,
        f"{today.year - 1}-01-01", salvage=6000, username=u))
    do("deprec", lambda: assets.run_depreciation(conn, per, u))
    do("prepaid", lambda: period_end.prepaid_add(
        conn, "تأمين", "5810", 2400, f"{today.year}-01-01", 24, u,
        mode="paid"))
    emp = do("emp", lambda: payroll.add_employee(
        conn, "موظف الإدارة", 4000, u))
    emp = emp["id"] if isinstance(emp, dict) else emp
    do("advance", lambda: payroll.give_advance(
        conn, emp, 500, "1400", day(2), u))
    do("accrual", lambda: payroll.run_accrual(conn, per, u, d0))
    do("plain_buy", lambda: set_purchases.create_purchase(
        conn, s, day(2), "P-9", [{"wo_no": "X1", "weight": 5,
                                  "registered": 5, "karat": 18, "wage": 10}],
        u, mode="free", vat=False))
    do("tax_buy", lambda: set_purchases.create_purchase(
        conn, s, day(1), "P-10", [{"wo_no": "X2", "weight": 5,
                                   "registered": 5, "karat": 18,
                                   "wage": 10}], u, mode="free"))
    do("plain_sale", lambda: tf.create_sale(
        conn, b, [{"wo_no": "X1", "weight": 3, "karat": 18, "wage": 10}],
        d0, u, "wage", vat=False))
    do("tax_sale", lambda: tf.create_sale(
        conn, b, [{"wo_no": "X2", "weight": 2, "karat": 18, "wage": 10}],
        d0, u, "wage"))
    do("tax_vault", lambda: ti.create_invoice(
        conn, b, [{"work_order_id": w["711"], "wage_override": 14}], d0, u,
        "wage"))

    # مرتجعات الضريبية والأرصدة الافتتاحية وما بقي من أنواع القيود
    def item(t, key, r):
        i = r.get("invoice_id") or r.get("purchase_id") or r.get("id")
        return i, conn.execute(f"SELECT id FROM {t} WHERE {key}=? LIMIT 1",
                               (i,)).fetchone()[0]

    def back(name, kind):
        i, x = item("tax_free_lines" if kind == "free" else "invoice_items",
                    "invoice_id", ids[name])
        return ti.create_credit_note(conn, i, d0, [
            {"item_id": x, "weight": 1 if kind == "free" else None}],
            "إرجاع", u)
    do("tax_sale_ret", lambda: back("tax_sale", "free"))
    do("tax_vault_ret", lambda: back("tax_vault", "vault"))

    def buy_back():
        i, x = item("set_purchase_lines", "doc_id", ids["tax_buy"])
        return set_purchases.create_return(
            conn, i, d0, [{"line_id": x, "weight": 1}], "إرجاع", u)
    do("tax_buy_ret", buy_back)
    do("opening", lambda: opening_stock.post(
        conn, [{"code": code(b), "gold": 12.5, "cash": 90, "desc": "رصيد"}],
        [{"wo_no": "O-1", "model_no": "M1", "gold": 7, "small_stones": .2,
          "big_stones": 0, "wage_per_gram": 9, "code": "1200"}], day(3), u))
    for i, wt in enumerate((400, 390)):     # زيادةٌ ثم عجز في خزينة التصنيع
        do(f"count_{i}", lambda wt=wt: stocktake.create_bulk_stocktake(
            conn, "1100", wt, day(2), u))
    do("count_sets", lambda: stocktake.create_itemized_reconcile(
        conn, [x[0] for x in conn.execute(
            "SELECT work_order_no FROM work_orders WHERE status='in_stock'"
            " AND is_deleted=0 ORDER BY id").fetchall()[2:]], day(1), u))
    do("salary_pay", lambda: payroll.pay_salaries(conn, per, "1400", d0, u))
    do("mfg_salary", lambda: mfg_costs.post_salaries(
        conn, per, u, d0, rows=[{"employee_id": conn.execute(
            "SELECT employee_id FROM entities WHERE id=?",
            (ids["worker"],)).fetchone()[0], "net_salary": 2100}]))
    do("adjust_cash", lambda: invoices.create_direct_adjustment(
        conn, a, 35, day(1), u, notes="تسوية"))
    do("melt_close", lambda: melting.close_cycle(conn, d0, u))
    ids["skipped"] = skipped
    return ids
