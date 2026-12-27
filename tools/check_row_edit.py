# -*- coding: utf-8 -*-
"""زرّ «تعديل» في صفّ الجدول: كل خانة وزنٍ تُعدَّل يتبعها ما يُبنى عليها.

    python3 tools/check_row_edit.py

شكوى صاحب النظام (5.12.116): «لما نعدل على رقم الذهب ما يتعدل، في شاشة
المبيعات». كانت خانات النافذة منفصلة: يتغيّر «الذهب» وحده ويبقى «الوزن
المقيد» — وهو الذي يُحسب به الأجر ويُرحَّل — كما كان؛ وبعد الترحيل تعود
الورقة إلى ذهب البطاقة القديم.

في المبيعات ومرتجعها والمشتريات ومرتجعها والتوريد، «تفصيلية» و«عادية»،
للمصنع ولـ«محلات» — كما يكتب المستخدم في الشاشة:
  · الذهب/الفصوص/الأحجار/بعد الخصم ← المقيد والقائم والأجور والإجمالي.
  · الوزن المقيد ← الذهب.   · فتحُ النافذة وحفظها بلا تغيير لا يغيّر رقماً.
  · الجدول = المرحَّل = الفاتورة المفتوحة للتعديل = الورقة المطبوعة.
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
T = tempfile.mkdtemp(prefix="rowedit_")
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
from models import inventory  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import plan, print_manager as pm  # noqa: E402
import services.invoice_share as ish  # noqa: E402
import ui.production_screen as ps  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402

ish.ensure_published = lambda *a, **k: None
OK, BAD, E = [], [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:600]}"))


for m in (ss, pis, ps):
    for n, v in (("ask", True), ("confirm_post", True), ("info", None),
                 ("posted", None)):
        if hasattr(m, n):
            setattr(m, n, lambda *a, _v=v, **k: _v)
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: E.append(str(e))
ss.QRDialog = lambda *a, **k: type("Q", (), {"exec_": lambda s: 0})()

TYPE = {}              # {«اسم الخانة»: ما يُكتب فيها} حين تُفتح النافذة
SEEN = {}              # وما يراه المستخدم فيها بعد كتابته


def _exec(dlg):
    if "تعديل السطر" not in dlg.windowTitle():
        return 0
    form, w = dlg.findChild(QtWidgets.QFormLayout), {}
    for r in range(form.rowCount()):
        a = form.itemAt(r, QtWidgets.QFormLayout.LabelRole)
        b = form.itemAt(r, QtWidgets.QFormLayout.FieldRole)
        if a and b and a.widget() and b.widget():
            w[a.widget().text().rstrip(":")] = b.widget()
    for k, v in TYPE.items():
        w[k].setValue(v)
    SEEN.clear()
    SEEN.update({k: round(x.value(), 2) for k, x in w.items()
                 if hasattr(x, "value")})
    return QtWidgets.QDialog.Accepted


QtWidgets.QDialog.exec_ = _exec
U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
with db() as c:
    CUS = add_entity(c, "زبون", "customer", username="t")
    SUP = add_entity(c, "مورد", "supplier", vat_number="300000000000003",
                     username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": str(n), "model_no": "M1", "gold": 10, "small_stones": 1,
         "big_stones": 2, "wage_per_gram": 5}
        for n in list(range(5501, 5521)) + list(range(6601, 6621))],
        "2026-01-01", "t")
S = ss.SalesScreen(U)
P = pis.PurchaseInvoicesScreen(U)
KEYS = ("gold", "small", "big", "after", "standing")


def row(s, r=0):
    it = s.items[r]
    p = s._parts_of(it)
    return (round(it["weight"], 2),) + tuple(round(p[k], 2) for k in KEYS)


def start(s, kind, party, no, parts=None):
    E.clear()
    s.refresh()
    s.clear_items()
    s.kind.setCurrentIndex(s.kind.findData(kind))
    s.customer.setCurrentIndex(s.customer.findData(party))
    s.barcode.setText(no)
    s._wo_lookup()
    if parts:
        for w, v in zip((s.line_gold, s.line_small, s.line_big), parts):
            w.setValue(v)
    s.line_wage.setValue(5)
    s.add_item()


def edit(s, r=0, **typed):
    TYPE.clear()
    TYPE.update({{"gold": "الذهب", "small": "الفصوص", "big": "الأحجار",
                  "after": "الأحجار بعد الخصم", "reg": "الوزن المقيد",
                  "w": "الوزن"}[k]: v for k, v in typed.items()})
    s.edit_item(r)


def saved():
    with db(readonly=True) as c:
        i = c.execute("SELECT MAX(id) FROM invoices WHERE is_deleted=0"
                      ).fetchone()[0]
        r = c.execute("SELECT registered_weight, wages FROM invoice_items"
                      " WHERE invoice_id=?", (i,)).fetchone()
        g = c.execute("SELECT ROUND(SUM(l.gold_debit),2) FROM journal_lines l"
                      " JOIN invoices i ON i.entry_id=l.entry_id"
                      " WHERE i.id=?", (i,)).fetchone()[0]
    return i, round(r[0], 2), round(r[1], 2), g


def sheet(i):
    """أرقام أوزان السطر الأول كما طُبعت في الورقة المفصّلة."""
    body = pm.build_body("invoices", i)
    txt = re.sub(r"<[^>]+>", " ", body)
    return {x.replace(",", "") for x in re.findall(r"\d[\d,]*\.\d+", txt)}


def shown(v, nums):
    return any(abs(float(x) - v) < 0.0051 for x in nums)


def flow(label, s, kind, party, no, parts=None, g1=9.5):
    """سطرٌ يُضاف ← يُعدَّل ذهبه ← يُرحَّل ← يُطبع ← يُفتح ← يُعدَّل ثانيةً."""
    start(s, kind, party, no, parts)
    if not s.items:
        check(f"{label}: يُضاف السطر", False, E)
        return
    a = row(s)
    edit(s)
    check(f"{label}: فتحُ النافذة وحفظها بلا تغيير لا يغيّر رقماً",
          row(s) == a, (a, row(s)))
    edit(s, gold=g1)
    b = row(s)
    want = (round(g1 + a[2] + a[4], 2), g1, a[2], a[3], a[4],
            round(g1 + a[2] + a[3], 2))
    check(f"{label}: «الذهب» {g1} ← المقيد {want[0]} والقائم {want[5]}",
          b == want and SEEN["الوزن المقيد"] == want[0], (a, b, want, SEEN))
    last = s.items_table.rowCount() - 1
    tot = s.items_table.item(last, s.items_table.columnCount() - 1).text()
    check(f"{label}: والأجور والإجمالي على الوزن الجديد",
          abs(float(tot.replace(",", "")) - want[0] * 5) < .011, tot)
    s.save()
    i, w, wg, g = saved()
    check(f"{label}: والمرحَّل في الدفتر الوزن الجديد نفسه",
          not E and w == want[0] and abs(wg - want[0] * 5) < .011,
          (E, w, wg, g, want))
    if E:
        return
    nums = sheet(i)
    check(f"{label}: والورقة المطبوعة بالذهب الجديد",
          all(shown(v, nums) for v in want), (want, sorted(nums)))
    s.load_invoice(i)
    check(f"{label}: وفتحُ الفاتورة للتعديل يعرضه كما كُتب",
          row(s) == want, (want, row(s)))
    edit(s, gold=g1 - .5)
    s.save()
    i2, w, wg, g = saved()
    nums = sheet(i)
    check(f"{label}: وتعديله ثانيةً في فاتورةٍ محفوظة يُحفظ ويُطبع",
          not E and i2 == i and w == round(want[0] - .5, 2)
          and shown(g1 - .5, nums) and shown(w, nums)
          and not shown(g1, nums),
          (E, w, sorted(nums)))


BUY, BUYR = "sale_return", "sale"
for kind in (None, "shop"):
    base = 5501 if kind is None else 6601
    if kind:
        plan.set_current({"plan_type": kind,
                          "screens": list(plan.PRESETS[plan.CUSTOMER])})
    who = "المصنع" if kind is None else "محلات"
    print(f"── {who}: المبيعات والمرتجع · المشتريات ومرتجعها")
    for s in (S, P):
        s.refresh()
    flow(f"{who} · المبيعات", S, "sale", CUS, str(base))
    flow(f"{who} · مرتجع المبيعات", S, "sale_return", CUS, str(base))
    flow(f"{who} · المشتريات (رقمٌ جديد)", P, BUY, SUP, f"77{base}",
         (10, 1, 2))
    # المصنع لا يُرجع أكثر مما في خزنته (حارسه) — فيُنقص الذهب لا يُزاد
    flow(f"{who} · مرتجع المشتريات", P, BUYR, SUP, f"77{base}",
         g1=9.5 if kind else 8)
    start(S, "sale", CUS, str(base + 1))
    a = row(S)
    edit(S, small=1.5)
    check(f"{who}: «الفصوص» ← المقيد والقائم يزيدان بها",
          row(S) == (a[0] + .5, a[1], 1.5, a[3], a[4], a[5] + .5), row(S))
    edit(S, big=1)
    check(f"{who}: «الأحجار» ← بعد الخصم والمقيد والقائم",
          row(S) == (12.0, 10.0, 1.5, 1.0, .5, 12.5), row(S))
    edit(S, after=.8)
    check(f"{who}: «الأحجار بعد الخصم» ← المقيد وحده",
          row(S) == (12.3, 10.0, 1.5, 1.0, .8, 12.5), row(S))
    edit(S, reg=11)
    check(f"{who}: «الوزن المقيد» ← الذهب، والفصوص والأحجار كما هي",
          row(S) == (11.0, 8.7, 1.5, 1.0, .8, 11.2), row(S))
    S.save()
    i = saved()[0]
    S.load_invoice(i)
    check(f"{who}: وكلها كما كُتبت بعد الترحيل", not E and row(S) == (
        11.0, 8.7, 1.5, 1.0, .8, 11.2), (E, row(S)))
    S.cancel_edit()

print("── الفاتورة العادية والرقم التجميعي والمسوّدة")
start(S, "sale", CUS, "6603")
_k = S.is_simple_kind
ss.SalesScreen.is_simple_kind = lambda self: True
edit(S, w=10)
ss.SalesScreen.is_simple_kind = _k.__func__
check("العادية: «الوزن» ← ذهبُ السطر يتبعه",
      row(S)[:2] == (10.0, 8.0), row(S))
d = S.draft_state()
a = row(S)
S.clear_items()
S.apply_draft(d)
check("والمسوّدة تعود بمكوّنات السطر كما عُدّلت", row(S) == a, (a, row(S)))
start(S, "sale", CUS, "0010")
if not S.items:
    S.barcode.setText("0010")
    S._wo_lookup()
    S.line_reg.setValue(20)
    S.add_item()
edit(S, gold=15)
check("الرقم التجميعي 0010: «الذهب» ← وزنه", row(S)[:2] == (15.0, 15.0),
      (E, S.items and row(S)))
S.save()
check("ويُرحَّل بالوزن الجديد", not E and saved()[1] == 15.0, (E, saved()))

print("── التوريد")
plan.set_current({"plan_type": plan.FACTORY if hasattr(plan, "FACTORY")
                  else "factory", "screens": []})
W = ps.ProductionScreen(U)
W.refresh()
W.batch = []
W.wo_no.setText("8801")
W.model_no.setCurrentText("M1")
W.gold.setValue(10)
W.small.setValue(1) if hasattr(W, "small") else None
W.add_row()
b0 = dict(W.batch[0])
TYPE.clear()
W.edit_row(0)
check("التوريد: فتحُ النافذة وحفظها بلا تغيير لا يغيّر رقماً",
      W.batch[0] == b0, (b0, W.batch[0]))
TYPE["الذهب" if not (W.is_normal() and not W._row_detailed(W.batch[0]))
     else "الوزن"] = 7.5
W.edit_row(0)
col = W.COLS.index("الوزن المقيد")
check("التوريد: «الذهب» ← الوزن المقيد في الجدول",
      W.batch[0]["gold"] == 7.5 and float(W.grid.item(0, col).text())
      == 7.5 + W.batch[0]["small_stones"], W.grid.item(0, col).text())
W.post_batch()
with db(readonly=True) as c:
    wo = inventory.get_wo_by_no(c, "8801")
check("ويُرحَّل بالذهب الجديد", not E and wo and wo["gold_weight"] == 7.5,
      (E, dict(wo) if wo else None))
W.load_entry(wo["entry_id"])
TYPE.clear()
TYPE["الذهب" if not (W.is_normal() and not W._row_detailed(W.batch[0]))
     else "الوزن"] = 6
W.edit_row(0)
W.post_batch()
with db(readonly=True) as c:
    wo = inventory.get_wo_by_no(c, "8801")
check("وتعديله في فاتورة واردٍ محفوظة يُحفظ", not E
      and wo["gold_weight"] == 6, (E, wo["gold_weight"]))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
