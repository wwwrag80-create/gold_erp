"""تعديل أي عمليةٍ يُبقيها بوقتها ويومها ورقم سندها (5.12.96).

    python3 tools/check_edit_identity.py

تُسجَّل كل عمليةٍ من **شاشات البرنامج الحقيقية**، ثم تُعاد إلى يومٍ ووقتٍ
سابقين (كأنها سُجّلت من شهر)، ثم تُفتح للتعديل وتُحفظ — ويُفحص بعد كل تعديل:

  · رقم السند هو هو، ووقت تسجيله ومن سجّله وموضعه في الكشف كما كانت.
  · يومه كما كان — ولا يتغيّر إلا إن غيّره المستخدم (ورقمه ووقته باقيان).
  · خانة التاريخ في الشاشة تفتح بتاريخ المستند، وتعود إلى اليوم بعد حفظه.
  · الأرصدة على قيمته الجديدة وحدها، ولا مستند مكرّر ولا رقم مكرّر ولا
    فجوة، ولا تظهر نسخته السابقة في «المستندات المحذوفة».
  · وبعد حفظه تُعرض «👁 معاينة وطباعة» للمستند **بعد تعديله** (5.12.115) —
    في كل شاشةٍ وفي نوافذ الدمج وتعديل البنود والراتب وتسوية الوزن.

المبيعات والمرتجع · المشتريات ومرتجعها · القبض والصرف · القيد اليومي ·
التسكير · الوارد · الفواتير العادية (مبيعات ومشتريات) · المشتريات النقدية ·
الصب · رواتب العمال — ومن رابط المدير: الفاتورة والسند والقيد.
"""
import datetime
import json
import os
import pathlib
import shutil
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
T = pathlib.Path(tempfile.mkdtemp(prefix="editid_"))
os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["JADEITE_STOCK_GUARD"] = "off"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import config  # noqa: E402

config.DB_PATH = T / "t.db"
import main  # noqa: E402
for _l, _f in main.prepare_steps():
    _f()

from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from database.database import db  # noqa: E402
from models import (coa, doc_restore, editing, integrity,  # noqa: E402
                    inventory, mfg_costs, numbering)
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402

D0 = datetime.date.today()
DAY = lambda n: (D0 - datetime.timedelta(days=n)).isoformat()   # noqa: E731
OLD, WHEN, WHO = DAY(20), DAY(20) + " 09:14:33", "المحاسب"
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {info}"))


# ══ الشاشات ══
import services.invoice_share as ish  # noqa: E402

ish.ensure_published = lambda *a, **k: None
from ui import (fixing_screen, journal_screen, melting_screen,  # noqa: E402
                production_screen, purchase_invoices_screen,
                purchases_screen, sales_screen,
                tax_purchases_screen, tax_sets_sales, vouchers_screen)

USER = {"id": 1, "username": WHO, "full_name": "م", "role": "admin",
        "role_local": "accountant"}
ERR = []
for m in (fixing_screen, journal_screen, melting_screen, production_screen,
          purchases_screen, sales_screen,
          tax_purchases_screen, tax_sets_sales, vouchers_screen):
    for n in ("confirm_post", "ask", "confirm_doc_date"):
        if hasattr(m, n):
            setattr(m, n, lambda *a, **k: True)
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: ERR.append(str(e))
    if hasattr(m, "info"):
        m.info = lambda *a, **k: None
sales_screen.QRDialog = lambda *a, **k: type("Q", (), {
    "exec_": lambda s: 0})()

# ══ المعاينة بعد الحفظ: `posted` الحقيقية، ومن يضغط «معاينة وطباعة» ══
from services import print_manager as pm  # noqa: E402
from ui import kit  # noqa: E402
ASKED, SEEN = [], []


def _message(parent, text, title="", kind="", buttons=(), **k):
    ASKED.append((title, [b[0] for b in buttons]))
    return "preview" if "preview" in ASKED[-1][1] else "ok"


kit.message = _message
pm.preview_document = lambda parent, t, i, **k: SEEN.append((t, i, k))


def fresh():
    app.processEvents()
    ASKED.clear()
    SEEN.clear()


def previewed(label, rid, no="", title="تم حفظ التعديل"):
    """عُرضت «معاينة وطباعة» مرةً واحدة، وفتحت المستند المعدَّل نفسه."""
    app.processEvents()
    body, ex = "", ""
    if SEEN:
        t, i, k = SEEN[-1]
        try:
            body = pm.build_body(t, i, **k)
        except Exception as e:                       # noqa: BLE001
            ex = repr(e)
    check(f"{label}: وتُعرض معاينة المستند بعد تعديله",
          len(SEEN) == 1 and (rid is None or SEEN[0][1] == rid)
          and [a[0] for a in ASKED] == [title] and body and str(no) in body,
          (ASKED, SEEN, rid, no, len(body), ex))
    fresh()


IDS = {}
with db() as c:
    for k, name, typ in (("A", "محل الياسمين", "customer"),
                         ("B", "محل النخبة", "customer"),
                         ("S", "مورد الأحجار", "supplier"),
                         ("W", "عامل الجلي", "worker")):
        IDS[k] = add_entity(c, name, typ, username="t", **(
            {"basic_salary": 2000} if k == "W" else
            {"vat_number": "311111111111113"} if k == "S" else {}))
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{700 + i}", "model_no": "K1", "gold": 9 + i,
         "small_stones": .2, "big_stones": .3, "wage_per_gram": 12}
        for i in range(10)], DAY(40), "t")
    numbering.ensure_schema(c)

pick = lambda cb, d: cb.setCurrentIndex(cb.findData(d))          # noqa: E731
qday = lambda w, d: w.setDate(                                   # noqa: E731
    QtCore.QDate.fromString(d, "yyyy-MM-dd"))
day_of = lambda w: w.date().toString("yyyy-MM-dd")               # noqa: E731

TABLES = dict(editing.NUMBERED)
DATE_COL = {"invoices": "invoice_date", "vouchers": "voucher_date",
            "purchases": "purchase_date", "fixing_ops": "op_date",
            "melting_ops": "op_date", "shrinkage_ops": "op_date",
            "set_purchases": "doc_date"}


def last(table):
    """آخر مستندٍ قائم في جدوله (أو آخر قيدٍ يدوي)."""
    with db(readonly=True) as c:
        if table == "manual":
            return c.execute("SELECT MAX(id) FROM journal_entries WHERE"
                             " source_table='manual' AND is_deleted=0"
                             ).fetchone()[0]
        return c.execute(f"SELECT MAX(id) FROM {table} WHERE is_deleted=0"
                         ).fetchone()[0]


def snap(table, rid):
    """هويّة المستند: رقمه · يومه · وقته · من سجّله · موضعه · قيمته."""
    with db(readonly=True) as c:
        if table in ("manual", "entry"):
            e = c.execute("SELECT * FROM journal_entries WHERE id=?",
                          (rid,)).fetchone()
            doc = None
        else:
            doc = c.execute(f"SELECT * FROM {table} WHERE id=?",
                            (rid,)).fetchone()
            e = c.execute("SELECT * FROM journal_entries WHERE id=?",
                          (doc["entry_id"],)).fetchone()
        s = c.execute("SELECT ROUND(SUM(gold_debit),2) g,"
                      " ROUND(SUM(cash_debit),2) c FROM journal_lines"
                      " WHERE entry_id=?", (e["id"],)).fetchone()
    out = {"no": e["doc_no"], "day": e["entry_date"], "at": e["created_at"],
           "by": e["created_by"], "key": e["sort_key"] or e["id"],
           "eid": e["id"], "live": not e["is_deleted"],
           "val": (s["g"], s["c"])}
    if doc is not None:
        out.update(doc_no=doc[TABLES[table]], doc_day=doc[DATE_COL[table]],
                   doc_at=doc["created_at"], doc_by=doc["created_by"])
    return out


def age(table, rid):
    """يعيد المستند إلى يومٍ ووقتٍ سابقين — كأنه سُجّل من شهر."""
    with db() as c:
        if table == "manual":
            eid = rid
        else:
            eid = c.execute(f"SELECT entry_id FROM {table} WHERE id=?",
                            (rid,)).fetchone()[0]
            c.execute(f"UPDATE {table} SET {DATE_COL[table]}=?, created_at=?"
                      " WHERE id=?", (OLD, WHEN, rid))
        c.execute("UPDATE journal_entries SET entry_date=?, created_at=?"
                  " WHERE id=?", (OLD, WHEN, eid))
        integrity.mark(c, eid)


def counts():
    """كم مستنداً قائماً في كل دفتر — التعديل لا يزيدها ولا يُنقصها."""
    with db(readonly=True) as c:
        out = {}
        for t in list(TABLES) + ["journal_entries"]:
            try:
                out[t] = c.execute(f"SELECT COUNT(*) FROM {t} WHERE"
                                   " is_deleted=0").fetchone()[0]
            except Exception:                        # noqa: BLE001
                pass
    return out


KEEP = ("no", "day", "at", "by", "key")


def edits(label, table, make, load, change, save, date_w=None, move=None):
    """يسجّل ← يعيده إلى الماضي ← يعدّله (قيمةً، ثم يوماً) ← يفحص هويّته."""
    ERR.clear()
    make()
    rid = last(table)
    if ERR or not rid:
        check(f"{label}: تُسجَّل", False, ERR or "لا مستند")
        return
    age(table, rid)
    a, n0 = snap(table, rid), counts()
    load(rid)
    if date_w is not None:
        check(f"{label}: تُفتح للتعديل بتاريخها", day_of(date_w()) == OLD,
              day_of(date_w()))
    change()
    fresh()
    save()
    rid = last(table)
    b = snap(table, rid)
    previewed(label, rid, b["no"])
    check(f"{label}: بعد التعديل برقمها ويومها ووقتها وموضعها",
          not ERR and b["live"] and all(a[k] == b[k] for k in KEEP)
          and all(a.get(k) == b.get(k) for k in
                  ("doc_no", "doc_day", "doc_at", "doc_by")),
          ERR or {k: (a.get(k), b.get(k)) for k in b if a.get(k) != b[k]})
    check(f"{label}: وقيمتها هي المعدّلة وحدها",
          a["val"] != b["val"] and counts() == n0,
          (a["val"], b["val"], {k: (n0[k], v) for k, v in counts().items()
                                if n0[k] != v}))
    if date_w is not None:
        check(f"{label}: وخانة التاريخ عادت إلى اليوم للمستند التالي",
              day_of(date_w()) == D0.isoformat(), day_of(date_w()))
        # وتغيير اليوم وحده: ينتقل اليوم ويبقى الرقم والوقت
        ERR.clear()
        load(rid)
        qday(date_w(), DAY(15))
        save()
        rid = last(table)
        d = snap(table, rid)
        check(f"{label}: غُيّر يومها فانتقلت إليه — ورقمها ووقتها باقيان",
              not ERR and d["day"] == DAY(15) == d.get("doc_day", d["day"])
              and d["no"] == a["no"] and d["at"] == WHEN
              and d["val"] == b["val"] and counts() == n0,
              ERR or {k: (a.get(k), d[k]) for k in KEEP if a[k] != d[k]})
    return rid


# ══════════════ 1) الفواتير والسندات — في مكانها ══════════════
print("── 1) المبيعات والمشتريات والسندات")


def inv_make(s, kind, party, no, wage):
    def go():
        s.refresh()
        s.clear_items()
        pick(s.kind, kind)
        pick(s.customer, IDS[party])
        s._clear_entry()
        s.barcode.setText(no)
        s.on_barcode() if hasattr(s, "on_barcode") else None
        s.line_reg.setValue(5)
        s.line_wage.setValue(wage)
        s.add_item()
        s.save()
    return go


def inv_change(s):
    def go():
        s.items[0]["wage"] = float(s.items[0]["wage"]) + 3
        s.render_items()
    return go


S_ = sales_screen.SalesScreen(USER)
P_ = purchase_invoices_screen.PurchaseInvoicesScreen(USER)
for s, lbl, kind, party, no, w in (
        (S_, "المبيعات", "sale", "A", "700", 15),
        (S_, "مرتجع المبيعات", "sale_return", "A", "700", 15),
        (P_, "المشتريات", "sale_return", "S", "950", 8),
        (P_, "مرتجع المشتريات", "sale", "S", "950", 8)):
    edits(lbl, "invoices", inv_make(s, kind, party, no, w),
          s.load_invoice, inv_change(s), s.save, lambda s=s: s.date)

V_ = vouchers_screen.VouchersScreen(USER)


def v_make(kind, party):
    def go():
        V_.refresh()
        pick(V_.kind, kind)
        pick(V_.account_combo, next(a for a, e in V_._acc_ent.items()
                                    if e == IDS[party]))
        V_.rows = []
        pick(V_.g_karat, 21)
        V_.g_weight.setValue(6)
        V_.add_gold_row()
        V_.c_amount.setValue(200)
        V_.add_cash_row()
        V_.save()
    return go


def v_change():
    V_.c_amount.setValue(55)
    V_.add_cash_row()


for kind, party, lbl in (("receipt", "A", "سند القبض"),
                         ("payment", "S", "سند الصرف")):
    edits(lbl, "vouchers", v_make(kind, party), V_.load_document, v_change,
          V_.save, lambda: V_.date)

# ══════════════ 2) ما يُعاد ترحيله ══════════════
print("── 2) القيد والتسكير والمشتريات النقدية والفواتير العادية")
J_ = journal_screen.JournalScreen(USER)


def j_make():
    J_.refresh()
    J_.lines.setRowCount(0)
    J_.desc.setText("قيدٌ تجريبي")
    with db(readonly=True) as c:
        ac = [acc_id(c, "1400"), acc_id(c, "5600")]
    for a, col in zip(ac, (4, 3)):
        r = J_.add_row()
        pick(J_.lines.cellWidget(r, 0), a)
        J_.lines.cellWidget(r, col).setValue(120)
    J_.post()


def j_change():
    J_.lines.cellWidget(0, 4).setValue(150)
    J_.lines.cellWidget(1, 3).setValue(150)


edits("القيد اليومي", "manual", j_make, J_.load_document, j_change, J_.post,
      lambda: J_.date)

F_ = fixing_screen.FixingScreen(USER)


def f_make():
    F_.refresh()
    pick(F_.customer, IDS["B"])
    F_.show_section("sell")
    F_.sell.weight.setValue(10)
    F_.sell.price.setValue(300)
    F_.save("sell")


edits("التسكير", "fixing_ops", f_make, F_.load_document,
      lambda: F_.sell.weight.setValue(12), lambda: F_.save("sell"),
      lambda: F_.date)

C_ = purchases_screen.PurchasesScreen(USER)


def c_make():
    C_.refresh()
    pick(C_.supplier, IDS["S"])
    C_.inv_no.setText("مورد-77")
    C_.desc.setText("كهرباء")
    C_.account.setCurrentIndex(1)
    C_.l_qty.setValue(1)
    C_.l_price.setValue(400)
    C_.add_line()
    C_.save_purchase()


def c_change():
    C_.account.setCurrentIndex(1)
    C_.l_qty.setValue(1)
    C_.l_price.setValue(90)
    C_.add_line()


PID = edits("المشتريات النقدية", "purchases", c_make, C_.load_document,
            c_change, C_.save_purchase, lambda: C_.p_date)
with db(readonly=True) as c:
    OLD_NO = c.execute("SELECT purchase_no FROM purchases WHERE id=?",
                       (PID,)).fetchone()[0]
ERR.clear()
C_.load_document(PID)
pick(C_.op, "ret")
C_.save_purchase()
with db(readonly=True) as c:
    r = c.execute("SELECT purchase_no, created_at FROM purchases WHERE id=?",
                  (last("purchases"),)).fetchone()
    pool = numbering.pooled(c, "P")
check("المشتريات النقدية: صارت مرتجعاً ← رقمٌ من دفتر المرتجع بوقتها،"
      " ورقمها السابق للفاتورة التالية بلا فجوة",
      not ERR and r["purchase_no"].startswith("PR-")
      and r["created_at"] == WHEN and pool == [OLD_NO],
      (ERR, dict(r), pool, OLD_NO))

TS = tax_sets_sales.SetsInvoiceTab(USER)
TP = tax_purchases_screen.PurchaseInvoiceTab(USER)


def ts_make(mode, no):
    def go():
        TS.reload()
        TS.vat_kind.set_plain(True)
        TS.src_mode.set_mode(mode)
        TS._mode_changed()
        pick(TS.customer, IDS["B"])
        TS.e_wo.setText(no)
        TS.e_pieces.setValue(1)
        if mode == "vault":
            TS._lookup()               # بوزنه كاملاً من بطاقته
        else:
            TS.e_reg.setValue(4)
        TS.e_rate.setValue(20)
        TS.add_item()
        TS.post()
    return go


def ts_change(t, rate, gkey):
    def go():
        it = t.items[0]
        it["wage18"] = float(it["wage18"]) + rate
        t._render()
    return go


for mode, no, lbl in (("free", "Q-5", "فاتورة مبيعات عادية (يدوي)"),
                      ("vault", "705", "فاتورة مبيعات عادية (من الخزنة)")):
    # رقمٌ أصغر محرَّر في المخزن: لا يأخذه المستند المعدَّل بدل رقمه
    edits(lbl, "invoices", ts_make(mode, no), TS.load_plain,
          ts_change(TS, 2, "w18"), TS.post, lambda: TS.date)
with db(readonly=True) as c:
    st = c.execute("SELECT status FROM work_orders WHERE work_order_no="
                   "'705'").fetchone()[0]
check("والطقم في الفاتورة العادية ما زال خارج الخزنة", st == "sold", st)


def tp_make(mode, no):
    def go():
        TP.reload()
        TP.vat_kind.set_plain(True)
        TP.src_mode.set_mode(mode)
        TP._mode_changed()
        pick(TP.supplier, IDS["S"])
        TP.sup_inv.setText("")
        TP.e_wo.setText(no)
        TP.e_pieces.setValue(1)
        TP.e_reg.setValue(6)
        TP.e_rate.setValue(10)
        TP.add_item()
        TP.post()
    return go


for mode, no, lbl in (("free", "X-9", "فاتورة مشتريات عادية (يدوي)"),
                      ("vault", "8801", "فاتورة مشتريات عادية (أطقم)")):
    edits(lbl, "set_purchases", tp_make(mode, no), TP.load_plain,
          ts_change(TP, 2, "reg18"), TP.post, lambda: TP.date)

# رقمٌ أصغر محرَّر بحذفٍ سابق: لا يأخذه المستند المعدَّل بدل رقمه
ERR.clear()
ts_make("free", "Q-8")()
ts_make("free", "Q-9")()
i2 = last("invoices")
from models import doc_delete  # noqa: E402
with db() as c:
    i1 = c.execute("SELECT id, entry_id e, invoice_no n FROM invoices WHERE"
                   " id<? AND is_deleted=0 AND pricing<>'' ORDER BY id DESC"
                   " LIMIT 1", (i2,)).fetchone()
    doc_delete.delete(c, i1["e"], WHO, "أُدخلت خطأً")
a = snap("invoices", i2)
TS.load_plain(i2)
ts_change(TS, 1, "")()
TS.post()
b = snap("invoices", last("invoices"))
with db(readonly=True) as c:
    pool = numbering.pooled(c, "S")
check("ورقمٌ أصغر محرَّر بحذفٍ سابق لا يأخذه المستند المعدَّل بدل رقمه",
      not ERR and b["no"] == a["no"] == b["doc_no"] and pool == [i1["n"]],
      (ERR, a["no"], b["no"], pool, i1["n"]))

# ══════════════ 3) الوارد والصب والرواتب ══════════════
print("── 3) الوارد والصب والرواتب")
W_ = production_screen.ProductionScreen(USER)


def w_make():
    W_.refresh()
    W_.batch = []
    W_._clear_entry()
    W_.wo_no.setText("4401")
    W_.model_no.setCurrentText("K7")
    W_.gold.setValue(8)
    W_.add_row()
    W_.post_batch()


w_make()
with db() as c:
    e = c.execute("SELECT entry_id FROM work_orders WHERE work_order_no="
                  "'4401'").fetchone()[0]
    c.execute("UPDATE journal_entries SET entry_date=?, created_at=? WHERE"
              " id=?", (OLD, WHEN, e))
    integrity.mark(c, e)
a, n0 = snap("entry", e), counts()
W_.load_entry(e)
d_open = day_of(W_.date)
W_.batch[0]["gold"] = 9.5
fresh()
W_.post_batch()
b = snap("entry", e)
previewed("الوارد", None, "4401")
check("الوارد: بعد التعديل برقمه ويومه ووقته، وتاريخه في الشاشة عند فتحه",
      not ERR and d_open == OLD and all(a[k] == b[k] for k in KEEP)
      and a["val"] != b["val"] and counts() == n0
      and day_of(W_.date) == D0.isoformat(), (ERR, d_open, a, b))

M_ = melting_screen.MeltingScreen(USER)


def m_make():
    pick(M_.kind, "disbursement")
    M_.lines = [{"karat": 21, "weight": 3.0}]
    M_.save()


def m_change():
    M_.lines = [{"karat": 21, "weight": 2.0}]


edits("سند الصب", "melting_ops", m_make, M_.load_document, m_change, M_.save,
      lambda: M_.date)

with db() as c:
    per = OLD[:7]
    mfg_costs.ensure_schema(c)
    rows = mfg_costs.list_salaries(c, per)
    emp = next(r["employee_id"] for r in rows if r["name"] == "عامل الجلي")
    mfg_costs.post_salaries(c, per, WHO, entry_date=OLD, rows=rows)
SAL = "SELECT * FROM mfg_salaries WHERE period=? AND employee_id=?"
with db(readonly=True) as c:
    sal = c.execute(SAL, (per, emp)).fetchone()
if sal and sal["entry_id"]:
    with db() as c:
        c.execute("UPDATE journal_entries SET created_at=? WHERE id=?",
                  (WHEN, sal["entry_id"]))
    a, n0 = snap("entry", sal["entry_id"]), counts()
    with db() as c:
        mfg_costs.edit_posted_salary(c, per, emp, {"bonus": 150}, "المدير")
    with db(readonly=True) as c:
        s2 = c.execute(SAL, (per, emp)).fetchone()["entry_id"]
    b = snap("entry", s2)
    check("الراتب المرحَّل: بعد تعديله برقمه ويومه ووقته ومن سجّله",
          all(a[k] == b[k] for k in KEEP) and a["val"] != b["val"]
          and counts() == n0, (a, b))
    with db() as c:
        mfg_costs.redate_salaries(c, per, DAY(15), "المدير")
    with db(readonly=True) as c:
        s3 = c.execute(SAL, (per, emp)).fetchone()["entry_id"]
    d = snap("entry", s3)
    check("وتغيير تاريخ الرواتب ينقل اليوم وحده — الرقم والوقت باقيان",
          d["day"] == DAY(15) and d["no"] == a["no"] and d["at"] == WHEN
          and d["val"] == b["val"], (a, d))
else:
    check("الراتب يُرحَّل", False, dict(sal) if sal else None)

# ══════════════ 4) من رابط المدير ══════════════
print("── 4) من رابط المدير")
from services import manager_web, models_web  # noqa: E402
with db() as c:
    models_web.ensure_token(c)
    models_web.set_enabled(c, True)
    TOK = models_web._get(c, models_web.K_TOKEN)
    SEC = models_web._get(c, models_web.K_SECRET)
N, LINKS = [0], []


def call(path, data):
    N[0] += 1
    r = models_web.handle("POST", [TOK] + path.split("/"), {}, {}, json.dumps(
        dict(data, nonce=f"id-{N[0]:05d}",
             csrf=models_web._csrf(TOK, SEC))).encode())
    j = json.loads(r["body"])
    LINKS[:] = j.get("links") or []
    return "" if j.get("ok") else (j.get("error") or "?")


def link_edit(label, table, kind, make, mutate):
    ERR.clear()
    make()
    rid = last(table)
    age(table, rid)
    a, n0 = snap(table, rid), counts()
    with db(readonly=True) as c:
        p = manager_web.edit_payload(c, kind, a["eid"])
    check(f"{label} في الرابط: يُفتح للتعديل بتاريخه", p["date"] == OLD,
          p["date"])
    d = mutate(p)
    e = call(f"api/edit/{kind}/{a['eid']}", d)
    b = snap(table, last(table))
    check(f"{label} من الرابط: برقمه ويومه ووقته ومن سجّله",
          not e and all(a[k] == b[k] for k in KEEP)
          and a["val"] != b["val"] and counts() == n0,
          (e, {k: (a[k], b[k]) for k in KEEP if a[k] != b[k]}, a["val"],
           b["val"]))
    pages = [models_web.handle("GET", [TOK] + x[1].strip("/").split("/"),
                               {}, {}, b"") for x in LINKS]
    check(f"{label} من الرابط: وبعد الحفظ زرّ يفتح المستند المعدَّل",
          pages and all(p["code"] == 200 for p in pages)
          and b["no"] in str(pages[0]["body"]),
          (LINKS, [p["code"] for p in pages]))


def m_inv(p):
    p["lines"][0]["wage"] += 4
    return {"party": p["party"]["id"], "src": p["src"],
            "scrap_karat": p["scrap_karat"], "date": p["date"],
            "vat": p["vat"], "notes": p["notes"], "lines": p["lines"]}


def m_vch(p):
    p["rows"][-1]["amount"] = 333
    return {"party": p["party"]["id"], "account": None, "box": p["box"],
            "date": p["date"], "notes": p["notes"], "rows": p["rows"],
            "gacc": p["gacc"]}


def m_jrn(p):
    p["lines"][0]["cc"] = p["lines"][1]["cd"] = 170
    return {"date": p["date"], "notes": p["notes"], "karat": p["karat"],
            "lines": p["lines"]}


link_edit("فاتورة المبيعات", "invoices", "sale",
          inv_make(S_, "sale", "B", "703", 10), m_inv)
link_edit("سند القبض", "vouchers", "receipt", v_make("receipt", "B"), m_vch)
link_edit("القيد اليومي", "manual", "journal", j_make, m_jrn)

# ══════════════ 5) الدفاتر بعد كل ذلك ══════════════
print("── 5) الدفاتر بعد كل التعديلات")
with db(readonly=True) as c:
    dup = [tuple(r) for r in c.execute(
        "SELECT doc_no, COUNT(*) FROM journal_entries WHERE is_deleted=0"
        " AND doc_no LIKE '%-%' GROUP BY doc_no HAVING COUNT(*)>1")]
    bal = c.execute(
        "SELECT ROUND(SUM(gold_debit-gold_credit),2),"
        " ROUND(SUM(cash_debit-cash_credit),2) FROM journal_lines l JOIN"
        " journal_entries e ON e.id=l.entry_id WHERE e.is_deleted=0"
    ).fetchone()
    gone = doc_restore.deleted_docs(c)
    ed = c.execute("SELECT COUNT(*), GROUP_CONCAT(CASE WHEN"
                   " new_entry_id IS NULL AND kind='repost'"
                   " OR new_gold=0 AND new_cash=0 THEN source_table END)"
                   " FROM doc_edits").fetchone()
    vr = integrity.verify(c) if hasattr(integrity, "verify") else None
    bad_no = [r[0] for r in c.execute(
        "SELECT doc_no FROM journal_entries WHERE is_deleted=0 AND doc_no"
        " LIKE '%محذوف%'")]
check("لا رقم مكرّر بين المستندات القائمة ولا رقم «محذوف» على قائم",
      not dup and not bad_no, (dup, bad_no))
check("الميزانان متوازنان", abs(bal[0]) < .01 and abs(bal[1]) < .01,
      tuple(bal))
check("«المستندات المحذوفة»: ما حذفه المستخدم وحده — لا نسخ التعديل",
      [g["no"] for g in gone] == [i1["n"]],
      [(g["no"], g["label"], g["reason"]) for g in gone])
check("و«من عدّل ماذا» يحفظ كل تعديلٍ بقيمتيه", ed[0] >= 20 and not ed[1],
      tuple(ed))
check("وبصمة القيود سليمة", vr is None or bool(
    vr.get("ok", not vr.get("bad"))), vr)

# ══════════════ 6) النوافذ: المعاينة بعد كل تعديل ══════════════
print("── 6) نوافذ التعديل: المعاينة بعد الحفظ")
from ui import (merge_invoices_dialog, mfg_costs_screen,  # noqa: E402
                operations_screen, wo_adjust_dialog)
for m in (merge_invoices_dialog, mfg_costs_screen, operations_screen,
          wo_adjust_dialog):
    m.ask = lambda *a, **k: True
    m.err = lambda w, e, *a, **k: ERR.append(str(e))
HOST = QtWidgets.QWidget()


def inv_no(i):
    with db(readonly=True) as c:
        return c.execute("SELECT invoice_no FROM invoices WHERE id=?",
                         (i,)).fetchone()[0]


ERR.clear()
inv_make(S_, "sale", "A", "707", 10)()
g1 = last("invoices")
inv_make(S_, "sale", "A", "708", 11)()
g2 = last("invoices")
with db(readonly=True) as c:
    rows = merge_invoices_dialog.candidates(c, [g1, g2])
dlg = merge_invoices_dialog.MergeInvoicesDialog(HOST, USER, rows, [g1, g2])
fresh()
dlg._merge()
check("دمج فاتورتين يتمّ وتُغلق نافذته",
      not ERR and dlg.result() == QtWidgets.QDialog.Accepted, ERR)
kept = (dlg.result_info or {}).get("id")
previewed("دمج الفواتير", kept, inv_no(kept) if kept else "?")

dlg = operations_screen.InvoiceItemsDialog(HOST, kept, USER)
dlg.cart.pop()
fresh()
dlg.save()
check("تعديل بنود فاتورةٍ محفوظة يتمّ وتُغلق نافذته",
      not ERR and dlg.result() == QtWidgets.QDialog.Accepted, ERR)
cur = last("invoices")
previewed("تعديل بنود فاتورة", cur, inv_no(cur))

ERR.clear()
O_ = operations_screen.OperationsScreen(USER)
O_.refresh()


def op_pick(no):
    O_.search_no.setText(no)
    O_.search_doc()


op_pick(inv_no(cur))
pick(O_.target, IDS["B"])
fresh()
O_.do_transfer()
check("تحويل فاتورةٍ إلى جهةٍ أخرى يتمّ", not ERR, ERR)
cur = last("invoices")
previewed("تحويل فاتورة", cur, inv_no(cur))
# الرقم التجميعي: كميةٌ لا طقمٌ بعينه — فعكس نوعه لا يُدخله الخزنة مرتين
inv_make(S_, "sale", "A", "0010", 9)()
op_pick(inv_no(last("invoices")))
fresh()
O_.do_flip()
check("عكس نوع الفاتورة يتمّ", not ERR, ERR)
cur = last("invoices")
previewed("عكس نوع الفاتورة", cur, inv_no(cur))
v_make("receipt", "A")()
with db(readonly=True) as c:
    vno = c.execute("SELECT voucher_no FROM vouchers WHERE id=?",
                    (last("vouchers"),)).fetchone()[0]
op_pick(vno)
pick(O_.target, IDS["B"])
fresh()
O_.do_transfer()
check("تحويل سندٍ إلى جهةٍ أخرى يتمّ", not ERR, ERR)
cur = last("vouchers")
with db(readonly=True) as c:
    vno = c.execute("SELECT voucher_no FROM vouchers WHERE id=?",
                    (cur,)).fetchone()[0]
previewed("تحويل سند", cur, vno)

with db(readonly=True) as c:
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='702'"
                    ).fetchone()[0]
dlg = wo_adjust_dialog.WorkOrderAdjustDialog(HOST, wid, USER)
dlg.gold.setValue(dlg.gold.value() + 1.5)
fresh()
dlg.save()
check("تسوية وزن الطقم تتمّ وتُغلق نافذتها",
      not ERR and dlg.result() == QtWidgets.QDialog.Accepted, ERR)
previewed("تسوية وزن الطقم", None, "702")

MF = mfg_costs_screen.MfgCostsScreen(USER)
MF.period = lambda: per
MF.reload()
_exec = mfg_costs_screen.SalaryEditDialog.exec_


def sal_edit(bonus):
    def go(self):
        self.spins["bonus"].setValue(bonus)
        return QtWidgets.QDialog.Accepted
    return go


for bonus, what in ((275, "تعديل راتبٍ مرحّل"),
                    (275, "تعديل راتبٍ مرحّل بلا فرق")):
    mfg_costs_screen.SalaryEditDialog.exec_ = sal_edit(bonus)
    fresh()
    MF._edit_row(emp)
    check(f"{what} يتمّ", not ERR, ERR)
    with db(readonly=True) as c:
        se = c.execute(SAL, (per, emp)).fetchone()["entry_id"]
    previewed(what, se, snap("entry", se)["no"])
mfg_costs_screen.SalaryEditDialog.exec_ = _exec

# منتصف الليل: فاتورةٌ بتاريخ اليوم مفتوحةٌ للتعديل لا ينتقل تاريخها
from ui.widgets import common as cm  # noqa: E402
ERR.clear()
inv_make(S_, "sale", "B", "706", 10)()
S_.load_invoice(last("invoices"))
ts_make("free", "Q-30")()
TS.load_plain(last("invoices"))
real = cm._default_qdate
cm._default_qdate = lambda: QtCore.QDate.currentDate().addDays(1)
cm._ROLL["day"] = QtCore.QDate.currentDate()
cm.roll_dates(QtCore.QDate.currentDate().addDays(1))
check("بعد الساعة 12: مستندٌ مفتوح للتعديل يبقى بتاريخه",
      day_of(S_.date) == D0.isoformat() == day_of(TS.date),
      (day_of(S_.date), day_of(TS.date)))
check("والشاشة الأخرى (بلا تعديل) تنتقل إلى اليوم الجديد",
      day_of(P_.date) == DAY(-1), day_of(P_.date))
cm._default_qdate = real

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
