# اختبار 5.12.110: «باركود 00010/0010» — فصل ↔ عام (قائمة «عرض») — python3 tools/check_bulk_mode.py
# كل العمليات تمرّ بحارس المخزون الحقيقي (يرفض أي فرق بين الحسابات والخزنة).
import sys, os, tempfile, pathlib  # noqa: E401
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="tbm_")
import config
config.DB_PATH = pathlib.Path(T) / "t.db"
from database.database import create_tables, db, migrate_schema, run_migrations_files
from database.seed import ensure_new_accounts, ensure_system_tags, seed_initial_data
from models.entities import ensure_employee_accrual_accounts, ensure_internal_counterparties, add_entity
from models.accounts import acc_id
from models import invoices, inventory, italian, stock_home, stock_guard, doc_check, doc_delete, integrity
from models import set_purchases
ok = bad = 0


def check(n, c, d=""):
    global ok, bad
    if c:
        ok += 1; print("  ✔", n)
    else:
        bad += 1; print("  ✘", n, d)


create_tables(); migrate_schema(); run_migrations_files(); seed_initial_data(); ensure_new_accounts()
with db() as conn:
    ensure_internal_counterparties(conn); ensure_employee_accrual_accounts(conn); ensure_system_tags(conn)
    stock_guard.init(conn, force=True)
U = "t"


def bal(conn, code):
    r = conn.execute("SELECT COALESCE(SUM(l.gold_debit),0)-COALESCE(SUM(l.gold_credit),0) b FROM journal_lines l"
                     " JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0 AND l.account_id=?",
                     (acc_id(conn, code),)).fetchone()
    return round(r["b"], 3)


def balanced(conn):
    r = conn.execute("SELECT ROUND(SUM(gold_debit)-SUM(gold_credit),3) g, ROUND(SUM(cash_debit)-SUM(cash_credit),2) c"
                     " FROM journal_lines l JOIN journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0").fetchone()
    return abs(r["g"] or 0) < 0.001 and abs(r["c"] or 0) < 0.01


def cards(conn):
    return round(sum(c["balance"] for c in italian.cards(conn)), 3)


def codes(conn, eid):
    return sorted((r["code"], round(r["d"], 3), round(r["c"], 3)) for r in conn.execute(
        "SELECT a.code, l.gold_debit d, l.gold_credit c FROM journal_lines l JOIN accounts a ON a.id=l.account_id"
        " WHERE l.entry_id=? AND (l.gold_debit>0 OR l.gold_credit>0)", (eid,)))


def clean(conn, label):
    """لا فرق ولا مستند يخالف قيده — بعد كل مرحلة."""
    w = stock_guard.worked(conn)
    it = stock_guard.italian(conn)
    check(f"{label}: الذهب المشغول = الخزنة", w and abs(w["diff"]) < 0.001, w)
    if stock_home.bulk_general(conn):
        check(f"{label}: لا فحص للإيطالي في «عام» ولا رصيد عليه", it is None and abs(bal(conn, "1210")) < 0.001,
              (it, bal(conn, "1210")))
    else:
        check(f"{label}: الإيطالي = البطاقتين", it and abs(it["diff"]) < 0.001 and bal(conn, "1210") == cards(conn),
              (it, bal(conn, "1210"), cards(conn)))
    check(f"{label}: دفعات التوريد = قيودها", inventory.batch_mismatches(conn) == [], inventory.batch_mismatches(conn))
    ms = doc_check.mismatches(conn, limit=1000)
    check(f"{label}: الفواتير والسندات = قيودها", ms == [], ms)
    check(f"{label}: القيود متوازنة", balanced(conn))


with db() as conn:
    cid = add_entity(conn, "عميل الاختبار", "customer", username=U)
    cid = cid if isinstance(cid, int) else cid["id"]
    sid = add_entity(conn, "مورد الاختبار", "supplier", username=U, vat_number="300000000000003")
    sid = sid if isinstance(sid, int) else sid["id"]
    fin = acc_id(conn, "1200")
    # حسابٌ ثانٍ للأطقم (معرض) — كما في اختبار السنة الجديدة
    conn.execute("INSERT INTO accounts(code,name,type,parent_id,is_postable,is_active,balance_type)"
                 " SELECT '1295','معرض الاختبار',type,parent_id,1,1,'both' FROM accounts WHERE code='1200'")
    other = acc_id(conn, "1295")
    X = "1295"
print("— الوضع الافتراضي: فصل —")
with db() as conn:
    check("الوضع الافتراضي «فصل»", stock_home.bulk_mode(conn) == "split")
    b1 = inventory.create_work_orders_batch(conn, [
        {"wo_no": "A100", "gold": 20, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10},
        {"wo_no": "A101", "gold": 15, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10},
        {"wo_no": "00010", "gold": 50, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5},
        {"wo_no": "0010", "gold": 30, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}], "2026-11-01", U)
    check("فصل: توريد مختلط ⇒ المشغول 35 والإيطالي 80", bal(conn, "1200") == 35 and bal(conn, "1210") == 80)
    wo = {r["work_order_no"]: r["id"] for r in conn.execute("SELECT id, work_order_no FROM work_orders")}
    s1 = invoices.create_sale(conn, cid, [
        {"work_order_id": wo["A100"]}, {"work_order_id": wo["00010"], "weight": 12},
        {"work_order_id": wo["0010"], "weight": 8}], "2026-11-02", U, apply_vat=False)
    check("فصل: بيع مختلط ⇒ فاتورتان", bool(s1.get("split")))
    r1 = invoices.create_sale_return(conn, cid, [{"work_order_id": wo["00010"], "weight": 5}], "2026-11-03", U,
                                     apply_vat=False)
    check("فصل: مرتجع إيطالي ⇒ إلى 1210", bal(conn, "1210") == 65, bal(conn, "1210"))
    p1 = set_purchases.create_purchase(conn, sid, "2026-11-03", "SP-1", [
        {"wo_no": "00010", "registered": 4, "standing": 4, "karat": 18, "wage": 5},
        {"wo_no": "B300", "registered": 6, "standing": 6, "karat": 18, "wage": 5}], U, vat=False)
    check("فصل: شراء أطقم مع 00010 ⇒ 1210 +4", bal(conn, "1210") == 69, bal(conn, "1210"))
    b2 = None
    if other:
        b2 = inventory.create_work_orders_batch(conn, [
            {"wo_no": "C1", "gold": 9, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10},
            {"wo_no": "00010", "gold": 3, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}],
            "2026-11-04", U, dest_account_id=other)
        check(f"فصل: توريد إلى {X} ⇒ {X} 9 والإيطالي 3", codes(conn, b2["entry_id"])[:2] == sorted(
            [(X, 9.0, 0.0), ("1210", 3.0, 0.0)])[:2] or (X, 9.0, 0.0) in codes(conn, b2["entry_id"]),
            codes(conn, b2["entry_id"]))
    from models import tax_invoices as ti
    t1 = ti.create_invoice(conn, cid, [{"work_order_id": wo["00010"], "weight": 3, "wage_override": 10}],
                           "2026-11-04", U, "wage", subtype="simplified")
    check("فصل: فاتورة ضريبية لـ 00010 ⇒ من الإيطالي 3", ("1210", 0.0, 3.0) in codes(conn, t1["entry_id"]),
          codes(conn, t1["entry_id"]))
    o1 = inventory.opening_stock_batch(conn, [
        {"wo_no": "E1", "gold": 4, "small_stones": 0, "big_stones": 0},
        {"wo_no": "00010", "gold": 2, "small_stones": 0, "big_stones": 0}], "2026-11-04", U)
    check("فصل: رصيد افتتاحي مختلط ⇒ المشغول 4 والإيطالي 2", ("1210", 2.0, 0.0) in codes(conn, o1["entry_id"])
          and ("1200", 4.0, 0.0) in codes(conn, o1["entry_id"]), codes(conn, o1["entry_id"]))
    # رصيدٌ قديم بلا مستندات على الإيطالي (6 جم على 0010 وعلى حسابه)
    from services.accounting_engine import post_entry
    conn.execute("UPDATE work_orders SET registered_weight=registered_weight+6 WHERE work_order_no='0010'")
    post_entry(conn, "2026-10-01", "رصيد قديم", [{"account_id": acc_id(conn, "1210"), "gold_debit": 6},
                                               {"account_id": acc_id(conn, "3900"), "gold_credit": 6}], username=U)
with db() as conn:
    clean(conn, "فصل")
    total0 = round(bal(conn, "1200") + bal(conn, "1210"), 3)
    card0 = cards(conn)

print("— التبديل إلى «عام» —")
with db() as conn:
    out = italian.set_mode(conn, "general", U, today="2026-11-05")
    print("   ", out)
with db() as conn:
    check("الوضع الآن «عام»", stock_home.bulk_mode(conn) == "general")
    # 5.12.112: لا حساب ثابتاً لهما في «عام» — يتبعان الحساب المختار
    check("لا حساب ثابتاً للرقمين في «عام» (يتبعان الحساب المختار)",
          stock_home.italian_account(conn) is None)
    check("رصيد «ايطالي / نواعم» صفر", bal(conn, "1210") == 0, bal(conn, "1210"))
    check("ومجموع المخزون لم يتغيّر", round(bal(conn, "1200"), 3) == total0, (bal(conn, "1200"), total0))
    check("والبطاقتان لم تتغيّرا", cards(conn) == card0)
    check("المستندات نُقلت في قيودها (فاتورة · ضريبية · توريد · افتتاحي · شراء)", out["invoices"] == 3
          and out["batches"] == 3 and out["purchases"] == 1, out)
    check("والرصيد القديم بلا مستندات (6) نُقل بقيد تحويلٍ ظاهر", abs(out["transfer"] + 6) < 0.001, out)
    check("الفاتورة الضريبية القديمة: من المشغول", ("1200", 0.0, 3.0) in codes(conn, t1["entry_id"]),
          codes(conn, t1["entry_id"]))
    check("توريد «فصل» القديم صار سطراً واحداً على المشغول 115", codes(conn, b1["entry_id"]) ==
          sorted([("1200", 115.0, 0.0), ("1100", 0.0, 115.0)]), codes(conn, b1["entry_id"]))
    sp = s1["split"]
    check("فاتورة الإيطالي القديمة: قيدها من المشغول ورأسها كذلك",
          all(c[0] != "1210" for c in codes(conn, sp["entry_id"])) and conn.execute(
              "SELECT source_account_id s FROM invoices WHERE id=?", (sp["id"],)).fetchone()["s"] == fin)
    if b2:
        check(f"توريد {X} القديم: {X} 9 والمشغول 3", (X, 9.0, 0.0) in codes(conn, b2["entry_id"])
              and ("1200", 3.0, 0.0) in codes(conn, b2["entry_id"]), codes(conn, b2["entry_id"]))
    clean(conn, "عام بعد التبديل")
    check("التبديل لنفس الوضع لا يفعل شيئاً", italian.set_mode(conn, "general", U) is None)

print("— العمل في «عام» —")
with db() as conn:
    s2 = invoices.create_sale(conn, cid, [
        {"work_order_id": wo["A101"]}, {"work_order_id": wo["00010"], "weight": 2}], "2026-11-06", U,
        apply_vat=False)
    check("عام: بيع مختلط ⇒ فاتورةٌ واحدة", not s2.get("split"))
    check("عام: قيدها من المشغول وحده 17", codes(conn, s2["entry_id"]).count(("1200", 0.0, 17.0)) == 1
          and all(c[0] != "1210" for c in codes(conn, s2["entry_id"])), codes(conn, s2["entry_id"]))
    s3 = invoices.create_sale(conn, cid, [{"work_order_id": wo["0010"], "weight": 1}], "2026-11-06", U,
                              apply_vat=False)
    check("عام: فاتورة 0010 وحده من المشغول", conn.execute("SELECT source_account_id s FROM invoices WHERE id=?",
                                                       (s3["id"],)).fetchone()["s"] == fin)
    b3 = inventory.create_work_orders_batch(conn, [
        {"wo_no": "D1", "gold": 5, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10},
        {"wo_no": "0010", "gold": 7, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}], "2026-11-06", U)
    check("عام: توريد مختلط ⇒ سطرٌ واحد 12 على المشغول", codes(conn, b3["entry_id"]) ==
          sorted([("1200", 12.0, 0.0), ("1100", 0.0, 12.0)]), codes(conn, b3["entry_id"]))
    b4 = None
    if other:
        b4 = inventory.create_work_orders_batch(conn, [
            {"wo_no": "C2", "gold": 4, "small_stones": 0, "big_stones": 0, "wage_per_gram": 10},
            {"wo_no": "00010", "gold": 6, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}],
            "2026-11-06", U, dest_account_id=other)
        check(f"عام: توريد إلى {X} ⇒ الطقم والرقمان معاً في {X} (10) — 5.12.112",
              codes(conn, b4["entry_id"]) == sorted([(X, 10.0, 0.0), ("1100", 0.0, 10.0)]),
              codes(conn, b4["entry_id"]))
        check(f"عام: وجهة الدفعة ما زالت {X}", inventory.batch_dest_line(conn, b4["entry_id"])["code"] == X)
    check("عام: وجهة الدفعة المختلطة = الذهب المشغول", inventory.batch_dest_line(conn, b3["entry_id"])["code"] == "1200")
    p2 = set_purchases.create_purchase(conn, sid, "2026-11-06", "SP-2", [
        {"wo_no": "0010", "registered": 2, "standing": 2, "karat": 18, "wage": 5}], U, vat=False)
    check("عام: شراء 0010 ⇒ المشغول", all(c[0] != "1210" for c in codes(conn, p2["entry_id"])))
    pr = invoices.create_purchase(conn, sid, [{"work_order_id": wo["00010"], "weight": 1.5}], "2026-11-06", U,
                                  apply_vat=False)
    check("عام: شاشة المشتريات ⇒ 00010 إلى المشغول", ("1200", 1.5, 0.0) in codes(conn, pr["entry_id"]),
          codes(conn, pr["entry_id"]))
    clean(conn, "عام بعد العمليات")

print("— «عام»: الرقمان يتبعان الحساب المختار في كل عملية (5.12.112) —")
from models import opening_stock as _ops  # noqa: E402
with db() as conn:
    wo = {r["work_order_no"]: r["id"] for r in conn.execute("SELECT id, work_order_no FROM work_orders")}
    f0, x0, c0 = bal(conn, "1200"), bal(conn, X), cards(conn)
    g1 = invoices.create_sale(conn, cid, [{"work_order_id": wo["C2"]}, {"work_order_id": wo["00010"], "weight": 2}],
                              "2026-11-06", U, apply_vat=False, source_account_id=other)
    check(f"عام: بيع طقم + 00010 من {X} ⇒ الاثنان من {X} (6) ولا شيء من المشغول",
          (X, 0.0, 6.0) in codes(conn, g1["entry_id"]) and all(c[0] != "1200" for c in codes(conn, g1["entry_id"])),
          codes(conn, g1["entry_id"]))
    g2 = invoices.create_sale_return(conn, cid, [{"work_order_id": wo["0010"], "weight": 1}], "2026-11-06", U,
                                     apply_vat=False, source_account_id=other)
    check(f"عام: مرتجع 0010 ⇒ يعود إلى {X}", (X, 1.0, 0.0) in codes(conn, g2["entry_id"]), codes(conn, g2["entry_id"]))
    g3 = invoices.create_purchase(conn, sid, [{"work_order_id": wo["00010"], "weight": 3}], "2026-11-06", U,
                                  apply_vat=False, source_account_id=other)
    check(f"عام: شاشة المشتريات 00010 ⇒ إلى {X}", (X, 3.0, 0.0) in codes(conn, g3["entry_id"]),
          codes(conn, g3["entry_id"]))
    g4 = set_purchases.create_purchase(conn, sid, "2026-11-06", "SP-3", [
        {"wo_no": "0010", "registered": 2, "standing": 2, "karat": 18, "wage": 5}], U, vat=False,
        dest_account_id=other)
    check(f"عام: شراء الأطقم 0010 ⇒ إلى {X}", (X, 2.0, 0.0) in codes(conn, g4["entry_id"])
          and all(c[0] not in ("1200", "1210") for c in codes(conn, g4["entry_id"])), codes(conn, g4["entry_id"]))
    g5 = _ops.post(conn, [], [{"wo_no": "00010", "code": X, "gold": 1.25, "small_stones": 0, "big_stones": 0}],
                   "2026-11-06", U)
    check(f"عام: رصيد افتتاحي 00010 ⇒ في {X}", (X, 1.25, 0.0) in codes(conn, g5["wo_entry_id"]),
          codes(conn, g5["wo_entry_id"]))
    g6 = invoices.create_sale(conn, cid, [{"work_order_id": wo["0010"], "weight": 500}], "2026-11-06", U,
                              apply_vat=False, source_account_id=other)
    neg = {c["no"]: c["balance"] for c in italian.cards(conn)}
    check("عام: بيعٌ أكبر من الرصيد مسموح — رصيد 0010 بالسالب", neg.get("0010", 0) < 0, neg)
    check("عام: المشغول لم يتحرّك بكل ذلك", bal(conn, "1200") == f0, (bal(conn, "1200"), f0))
    check(f"عام: {X} = قبلها −6 +1 +3 +2 +1.25 −500",
          bal(conn, X) == round(x0 - 6 + 1 + 3 + 2 + 1.25 - 500, 3), (bal(conn, X), x0))
    check("عام: البطاقتان تحرّكتا بالقدر نفسه", cards(conn) == round(c0 - 2 + 1 + 3 + 2 + 1.25 - 500, 3),
          (cards(conn), c0))
    check("الحارس: ما في الحسابات الأخرى من الرقمين محسوب",
          stock_guard.bulk_outside(conn) != 0, stock_guard.bulk_outside(conn))
    clean(conn, f"عام: الرقمان في {X}")
with db() as conn:
    doc_delete.delete(conn, g6["entry_id"], U, reason="اختبار")
with db() as conn:
    check(f"عام: حذف البيع الكبير ⇒ عاد إلى {X} والبطاقة", bal(conn, X) == round(x0 - 6 + 1 + 3 + 2 + 1.25, 3),
          bal(conn, X))
    clean(conn, f"عام بعد حذف بيعٍ من {X}")
with db() as conn:
    # تعديل وحذف مستندات «فصل» القديمة بعد التبديل
    rows = inventory._batch_rows(conn, b1["entry_id"])
    for r in rows:
        if r["wo_no"] == "00010":
            r["gold"] = 45
    inventory.update_supply_batch(conn, b1["entry_id"], rows, "2026-11-01", U)
with db() as conn:
    check("عام: تعديل توريد «فصل» القديم (00010 50←45) ⇒ قيده سطرٌ واحد 110", codes(conn, b1["entry_id"]) ==
          sorted([("1200", 110.0, 0.0), ("1100", 0.0, 110.0)]), codes(conn, b1["entry_id"]))
    doc_delete.delete(conn, s1["split"]["entry_id"], U, reason="اختبار")
with db() as conn:
    check("عام: حذف فاتورة الإيطالي القديمة ⇒ عاد الوزن للبطاقتين والمشغول", bal(conn, "1210") == 0)
    clean(conn, "عام بعد تعديل وحذف القديم")

print("— العودة إلى «فصل» —")
with db() as conn:
    out = italian.set_mode(conn, "split", U, today="2026-11-07")
    print("   ", out)
with db() as conn:
    check("الوضع الآن «فصل»", stock_home.bulk_mode(conn) == "split")
    check("حساب الرقمين «ايطالي / نواعم»", stock_home.italian_account(conn) == acc_id(conn, "1210"))
    check("رصيده = البطاقتين (والرصيد القديم 6 عاد بالتحويل)", bal(conn, "1210") == cards(conn)
          and abs(out["transfer"] - 6) < 0.001,
          (bal(conn, "1210"), cards(conn), out))
    check("فاتورة «عام» المختلطة: الأطقم من المشغول 15 والرقمان من الإيطالي 2",
          ("1200", 0.0, 15.0) in codes(conn, s2["entry_id"]) and ("1210", 0.0, 2.0) in codes(conn, s2["entry_id"]),
          codes(conn, s2["entry_id"]))
    check("توريد «عام» المختلط: المشغول 5 والإيطالي 7", ("1200", 5.0, 0.0) in codes(conn, b3["entry_id"])
          and ("1210", 7.0, 0.0) in codes(conn, b3["entry_id"]), codes(conn, b3["entry_id"]))
    if b4:
        check(f"توريد «عام» إلى {X}: {X} 4 والإيطالي 6", (X, 4.0, 0.0) in codes(conn, b4["entry_id"])
              and ("1210", 6.0, 0.0) in codes(conn, b4["entry_id"]), codes(conn, b4["entry_id"]))
    check("فاتورة 0010 وحده: رأسها الإيطالي", conn.execute("SELECT source_account_id s FROM invoices WHERE id=?",
                                                       (s3["id"],)).fetchone()["s"] == acc_id(conn, "1210"))
    clean(conn, "فصل بعد العودة")
    xs = round(conn.execute(
        "SELECT COALESCE(SUM(COALESCE(remaining_weight, registered_weight)),0) w FROM work_orders"
        " WHERE is_deleted=0 AND status='in_stock' AND is_bulk=0 AND stock_account_id=?",
        (other,)).fetchone()["w"], 3)
    check(f"العودة إلى «فصل»: ما كان في {X} من الرقمين انتقل إلى الإيطالي ({X} = أطقمه {xs})",
          bal(conn, X) == xs, (bal(conn, X), xs))
    check("ولا يبقى في الحسابات الأخرى شيءٌ من الرقمين", stock_guard.bulk_outside(conn) == 0,
          stock_guard.bulk_outside(conn))
with db() as conn:
    doc_delete.delete(conn, s2["entry_id"], U, reason="اختبار")
    rows = inventory._batch_rows(conn, b3["entry_id"])
    for r in rows:
        if r["wo_no"] == "0010":
            r["gold"] = 9
    inventory.update_supply_batch(conn, b3["entry_id"], rows, "2026-11-06", U)
with db() as conn:
    check("فصل: حذف فاتورة «عام» وتعديل توريدها ⇒ 1210 = البطاقتين",
          bal(conn, "1210") == cards(conn), (bal(conn, "1210"), cards(conn)))
    wo = {r["work_order_no"]: r["id"] for r in conn.execute("SELECT id, work_order_no FROM work_orders")}
    s4 = invoices.create_sale(conn, cid, [
        {"work_order_id": wo["D1"]}, {"work_order_id": wo["0010"], "weight": 1}], "2026-11-08", U, apply_vat=False)
    check("فصل من جديد: بيع مختلط ⇒ فاتورتان", bool(s4.get("split")))
    clean(conn, "فصل بعد العمليات")

print("— تبديلٌ متكرر —")
for m in ("general", "split", "general"):
    with db() as conn:
        tot = round(bal(conn, "1200") + bal(conn, "1210"), 3)
        italian.set_mode(conn, m, U, today="2026-11-09")
    with db() as conn:
        check(f"← {m}: المجموع ثابت", round(bal(conn, "1200") + bal(conn, "1210"), 3) == tot)
        clean(conn, f"بعد ← {m}")
with db() as conn:
    v = integrity.verify(conn, full=True)
    good = v.get("ok") if isinstance(v, dict) else bool(v)
    check("سلسلة بصمات القيود سليمة بعد كل التبديلات", good, v)
    check("الترقية القديمة لا تعمل في «عام»", italian.migrate(conn, U) is None)
    italian.set_mode(conn, "split", U)

print(f"\n{'✔' if not bad else '✘'} {ok} نجح · {bad} فشل")
sys.exit(1 if bad else 0)
