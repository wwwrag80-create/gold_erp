"""الإلغاء ليس مرتجعاً (5.12.51).

    python3 tools/check_cancel_not_return.py

**الشكوى**: في «تحليل العملاء» رقم تشغيلٍ مباع لم يُسجَّل له مرتجع قط،
ومع ذلك ظهر في لوحة «المرتجع» واختفى من «المباع الفعلي».

**السبب**: نقلُ فاتورةٍ إلى جهةٍ أخرى، وتعديلُ بنودها، وعكسُ نوعها،
وإلغاؤها — كلها تُبقي الفاتورة برقمها وتُصدر فاتورةً مقابلة (مرتجعاً)
تعكس أثرها. صحيحٌ في الكشف، ولكن التحليل كان يعدّ ذلك المستند مرتجعاً
تجارياً: بيع (+) ومرتجع (−) = صافي صفر، فيختفي الطقم من «المباع الفعلي».

**القاعدة**: الفاتورة الملغاة بعكس ومستندُ عكسها خارج إحصاءات البيع
والمرتجع كلها (`reversal.live`) — تحليل العملاء، ما كسب، ملف الجهة،
دوران الأطقم، ملخص الأرباح — وفي لوحة العملاء تنتقل إلى «حركات أخرى»
فيبقى الرصيد والباقي كما هما بالضبط. والمرتجع الحقيقي كما كان.
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="cancel_ret_")
os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from database.database import (create_tables, db, migrate_schema,  # noqa: E402
                               run_migrations_files)
from database.seed import (ensure_new_accounts, ensure_system_tags,  # noqa: E402
                           seed_initial_data)
from models.entities import (add_entity, ensure_employee_accrual_accounts,  # noqa: E402
                             ensure_internal_counterparties)

create_tables()
migrate_schema()
run_migrations_files()
seed_initial_data()
ensure_new_accounts()
with db() as conn:
    ensure_internal_counterparties(conn)
    ensure_employee_accrual_accounts(conn)
    ensure_system_tags(conn)

from models import (customer_board as cb, dossier, inventory,  # noqa: E402
                    invoices, model_profit, operations, reports, reversal,
                    sales_analytics as sa)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def _id(x):
    return x if isinstance(x, int) else x["id"]


print("── 0) الجدول وفهرساه من الترقية نفسها (لا من أول عكس)")
with db() as conn:
    t = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                     " AND name='doc_reversals'").fetchone()
    ix = {r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='index'"
        " AND tbl_name='doc_reversals'")}
check("جدول مستندات العكس موجود من أول تشغيل", t is not None)
check("وفهرسا البحث بالفاتورة", {"ix_docrev_src", "ix_docrev_rev"} <= ix, ix)

with db() as conn:
    A = _id(add_entity(conn, "محل النقل", "customer", username="t"))
    B = _id(add_entity(conn, "محل الوجهة", "customer", username="t"))
    C = _id(add_entity(conn, "محل التعديل", "customer", username="t"))
    D = _id(add_entity(conn, "محل الإلغاء", "customer", username="t"))
    E = _id(add_entity(conn, "محل المرتجع الحقيقي", "customer", username="t"))
    inventory.create_work_orders_batch(conn, [
        {"wo_no": f"{900 + i}", "model_no": f"M{i % 3}", "gold": 10 + i,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 10}
        for i in range(8)], "2026-11-01", "t")
    W = {r[1]: r[0] for r in conn.execute(
        "SELECT id, work_order_no FROM work_orders")}
    # (1) النقل: بِيع 900 لـA ثم نُقلت فاتورته إلى B
    s_a = invoices.create_sale(conn, A, [{"work_order_id": W["900"]}],
                               "2026-11-02", "t", apply_vat=False)
    # (2) التعديل: بِيع 901 و902 لـC ثم حُذف 902 من الفاتورة بالتعديل
    s_c = invoices.create_sale(conn, C, [{"work_order_id": W["901"]},
                                         {"work_order_id": W["902"]}],
                               "2026-11-03", "t", apply_vat=False)
    # (3) الإلغاء: بِيع 903 لـD ثم أُلغيت فاتورته (عكس)
    s_d = invoices.create_sale(conn, D, [{"work_order_id": W["903"]}],
                               "2026-11-04", "t", apply_vat=False)
    # (4) المرتجع الحقيقي: بِيع 904 و905 لـE ثم أرجع 905
    invoices.create_sale(conn, E, [{"work_order_id": W["904"]},
                                   {"work_order_id": W["905"]}],
                         "2026-11-05", "t", apply_vat=False)
    invoices.create_sale_return(conn, E, [{"work_order_id": W["905"]}],
                                "2026-11-06", "t", apply_vat=False)
with db() as conn:
    operations.transfer_invoice(conn, s_a["id"], B, "t")
with db() as conn:
    operations.edit_invoice_items(conn, s_c["id"],
                                  [{"work_order_id": W["901"]}], "t")
with db() as conn:
    e = conn.execute("SELECT entry_id FROM invoices WHERE id=?",
                     (s_d["id"],)).fetchone()[0]
    reversal.reverse(conn, e, "t", day="2026-11-04")


def panels(conn, ent):
    p = sa.all_panels(conn, ent)
    d = {k: [r["wo"] for r in sa.panel_details(conn, k, ent)]
         for k in ("sales", "returns", "net_sold")}
    return p, d


print("── 1) تحليل العملاء — الحالة نفسها التي ظهرت عندك")
with db() as conn:
    pa, da = panels(conn, A)
    pb, db_ = panels(conn, B)
    pc, dc = panels(conn, C)
    pd_, dd = panels(conn, D)
    pe, de = panels(conn, E)
check("النقل: الطقم لا يظهر «مرتجعاً» عند الجهة الأولى",
      "900" not in da["returns"] and pa["returns"]["count"] == 0, da)
check("ولا «مبيعاً» لها — صار لغيرها",
      "900" not in da["sales"] and pa["sales"]["count"] == 0, da)
check("وعند الجهة الجديدة: مبيعات ومباعٌ فعلي (بلا مرتجع)",
      db_["sales"] == ["900"] and db_["net_sold"] == ["900"]
      and db_["returns"] == [], db_)
check("التعديل: الباقي في الفاتورة مبيعٌ مرةً واحدة ومباعٌ فعلي",
      dc["sales"] == ["901"] and dc["net_sold"] == ["901"], dc)
check("والمحذوف منها لا يظهر مرتجعاً (لم يُرتجع، أُزيل)",
      dc["returns"] == [] and "902" not in dc["sales"], dc)
check("الإلغاء: لا مبيعات ولا مرتجع ولا مباع فعلي",
      dd == {"sales": [], "returns": [], "net_sold": []}, dd)
check("المرتجع الحقيقي كما هو: 905 في المرتجع وخارج المباع الفعلي",
      sorted(de["sales"]) == ["904", "905"] and de["returns"] == ["905"]
      and de["net_sold"] == ["904"], de)
check("وأرقام لوحاته: مبيعات 1 · مرتجع 1",
      pe["sales"]["count"] == 1 and pe["returns"]["count"] == 1, pe)

print("── 2) لوحة العملاء — العمودان بلا تضخّم والرصيد كما هو")
with db() as conn:
    board = {r["entity_id"]: r for r in cb.board(conn)["rows"]}
    bal = {}
    for ent in (A, B, C, D, E):
        aid = conn.execute("SELECT account_id FROM entities WHERE id=?",
                           (ent,)).fetchone()[0]
        g = conn.execute(
            "SELECT COALESCE(SUM(l.gold_debit-l.gold_credit),0)"
            " FROM journal_lines l JOIN journal_entries e"
            " ON e.id=l.entry_id WHERE e.is_deleted=0 AND l.account_id=?",
            (aid,)).fetchone()[0]
        bal[ent] = (aid, round(g, 3))
    det = {ent: cb.detail(conn, bal[ent][0]) for ent in (A, C, D)}
ra = board[A]["gold"]
check("الجهة الأولى: لا مبيعات ولا مرتجع", abs(ra["sales"]) < 1e-6
      and abs(ra["returns"]) < 1e-6, ra)
check("والإلغاء في «حركات أخرى» باسمه — وصافيه صفر",
      abs(ra["other"]) < 1e-6, (ra["other"], ra.get("other_parts")))
for ent, name in ((A, "النقل"), (C, "التعديل"), (D, "الإلغاء"),
                  (E, "المرتجع الحقيقي")):
    check(f"الباقي = رصيد الحساب في الدفتر ({name})",
          abs(board[ent]["gold"]["remaining"] - bal[ent][1]) < 0.001,
          (board[ent]["gold"]["remaining"], bal[ent][1]))
rc = board[C]["gold"]
check("التعديل: المبيعات وزن الباقي وحده، والمرتجع صفر",
      abs(rc["sales"] - 11.0) < 0.001 and abs(rc["returns"]) < 1e-6, rc)
re_ = board[E]["gold"]
check("المرتجع الحقيقي: المرتجع وزن 905", abs(re_["returns"] - 15.0) < 0.001,
      re_)
for ent, name in ((A, "النقل"), (C, "التعديل"), (D, "الإلغاء")):
    t = det[ent]["totals"]
    check(f"«🔍 تفصيل الحركة» يطابق اللوحة ({name})",
          all(abs(t[k]["gold"] - board[ent]["gold"][k]) < 0.001
              for k in ("sales", "returns", "other")),
          ({k: t[k]["gold"] for k in ("sales", "returns", "other")},
           {k: board[ent]["gold"][k] for k in ("sales", "returns", "other")}))
check("وسطر الإلغاء في التفصيل يقول لماذا",
      any(r["cat"] == "other" and "ملغاة" in r["why"]
          for r in det[D]["rows"]), [r["why"] for r in det[D]["rows"]])

print("── 3) ما كسب · ملف الجهة · دوران الأطقم · ملخص الأرباح")
with db() as conn:
    bm = {r["model"]: r for r in model_profit.by_model(conn)}
    flow_a = dossier._flow(conn, A)
    flow_c = dossier._flow(conn, C)
    items_d = dossier.model_items(conn, D)
    turn = inventory.turnover_all(conn)
    summ = None
    try:
        summ = reports.profit_summary(conn, "2026-11-01", "2026-11-30")
    except AttributeError:
        pass
tot_ret = sum(int(r["returned"] or 0) for r in bm.values())
tot_sold = sum(int(r["sold"] or 0) for r in bm.values())
tot_back = sum(int(r["ret_in_stock"] or 0) + int(r["ret_resold"] or 0)
               for r in bm.values())
check("ما كسب: المرتجع = المرتجع الحقيقي وحده (1)، و«المرتجع الآن» يطابقه",
      tot_ret == 1 and tot_back == 1,
      {k: (v["sold"], v["returned"]) for k, v in bm.items()})
check("وما بِيع فعلاً: 900 (نُقل) · 901 · 904 · 905 = 4",
      tot_sold == 4, tot_sold)
check("ملف الجهة: لا أخذ ولا رد لجهةٍ نُقلت فاتورتها",
      flow_a["return_lines"] == 0 and flow_a["sold_lines"] == 0, flow_a)
check("وللمعدَّلة: سطر بيعٍ واحد بلا رد",
      flow_c["sold_lines"] == 1 and flow_c["return_lines"] == 0, flow_c)
check("وموديلات الجهة الملغاة فاتورتها: لا شيء", items_d == [], items_d)
returned_wos = {i["wo"] for k in ("returned_once", "returned_few",
                                  "returned_many")
                for i in turn[k]["items"]}
check("دوران الأطقم: «أُرجع» للمرتجع الحقيقي وحده",
      returned_wos == {"905"}, returned_wos)

print("── 4) المصدر: الكشف والقيود كما هي (العكس باقٍ برقمه)")
with db() as conn:
    n_rev = conn.execute("SELECT COUNT(*) FROM doc_reversals").fetchone()[0]
    ids = reversal.cancelled_invoice_ids(conn)
check("ثلاثة مستندات عكس محفوظة (نقل · تعديل · إلغاء)", n_rev == 3, n_rev)
check("والفواتير الست (3 ملغاة + 3 مستندات عكس) معروفة", len(ids) == 6, ids)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
