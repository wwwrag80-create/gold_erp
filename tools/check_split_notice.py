# -*- coding: utf-8 -*-
"""رسالة «فُصلت الإيطاليات في الفاتورة …» بعد ترحيل فاتورةٍ مختلطة.

    python3 tools/check_split_notice.py

شكوى صاحب النظام (5.12.117): «عندما أرحّل فاتورة كان يظهر لي تم فصل فاتورة
الإيطاليات، الآن لا يظهر». كانت الرسالة معلّقةً بإظهار رمز QR للصور — فلما
صار مخفياً افتراضاً (5.12.111) اختفت معه، والفاتورة الثانية تُرحَّل بصمت.

المبيعات ومرتجعها · المشتريات ومرتجعها، ورمز الصور مخفيٌّ وظاهر:
  · الرسالتان تظهران (الأطقم ثم الإيطاليات) برقميهما، ولكلٍّ معاينتها.
  · ولا رسالة فصلٍ حيث لا فصل: أطقمٌ وحدها · إيطاليٌّ وحده · وضع «عام».
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="splitmsg_")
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
from models import inventory, italian  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import invoice_share, print_manager as pm  # noqa: E402
import ui.purchase_invoices_screen as pis  # noqa: E402
import ui.sales_screen as ss  # noqa: E402
import ui.widgets.common as common  # noqa: E402

PUBLISHED, SAID, E, VIEWED = [], [], [], []
invoice_share.ensure_published = lambda i, *a, **k: PUBLISHED.append(i)
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:600]}"))


def _said(parent, message, title="", kind="", buttons=(), **k):
    """المربّع الذي يراه المستخدم — ويضغط فيه «معاينة وطباعة»."""
    SAID.append((title, message))
    return "preview" if any(b[0] == "preview" for b in buttons) else None


common.kit.message = _said
pm.preview_document = lambda p, t, i, **k: VIEWED.append((t, i))
for m in (ss, pis):
    for n, v in (("ask", True), ("confirm_post", True), ("info", None)):
        if hasattr(m, n):
            setattr(m, n, lambda *a, _v=v, **k: _v)
    if hasattr(m, "err"):
        m.err = lambda w, e, *a, **k: E.append(str(e))
QtWidgets.QDialog.exec_ = lambda self, *a, **k: 0

U = {"id": 1, "username": "admin", "full_name": "م", "role": "admin",
     "role_local": "accountant"}
with db() as c:
    CUS = add_entity(c, "زبون", "customer", username="t")
    SUP = add_entity(c, "مورد", "supplier", vat_number="300000000000003",
                     username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": str(n), "model_no": "M1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for n in range(5501, 5521)]
        + [{"wo_no": n, "gold": 500, "small_stones": 0, "big_stones": 0,
            "wage_per_gram": 5} for n in ("0010", "00010")],
        "2026-01-01", "t")
S, P = ss.SalesScreen(U), pis.PurchaseInvoicesScreen(U)


def post(s, kind, party, *lines):
    """يكتب الأسطر كما يفعل المستخدم ثم «ترحيل» — الفواتير التي صدرت."""
    for x in (E, SAID, VIEWED, PUBLISHED):
        x.clear()
    with db(readonly=True) as c:
        top = c.execute("SELECT COALESCE(MAX(id),0) FROM invoices"
                        ).fetchone()[0]
    s.refresh()
    s.clear_items()
    s.kind.setCurrentIndex(s.kind.findData(kind))
    s.customer.setCurrentIndex(s.customer.findData(party))
    if s.vat_check.isChecked():
        s.vat_check.setChecked(False)
    for no, w in lines:
        s.barcode.setText(no)
        s._wo_lookup()
        if w:
            s.line_gold.setValue(w)
            s.line_reg.setValue(w)
        s.line_wage.setValue(5)
        s.add_item()
    s.save()
    for _ in range(5):
        app.processEvents()
    with db(readonly=True) as c:
        return [(r["id"], r["invoice_no"]) for r in c.execute(
            "SELECT id, invoice_no FROM invoices WHERE id>? ORDER BY id",
            (top,))]


FLOWS = (("المبيعات", S, "sale", CUS), ("مرتجع المبيعات", S, "sale_return", CUS),
         ("المشتريات", P, "sale_return", SUP), ("مرتجع المشتريات", P, "sale", SUP))
WORD = "فُصلت الإيطاليات"
for n, shown in enumerate((False, True)):
    with db() as c:
        invoice_share.set_print_qr(c, shown, "t")
    print(f"── رمز الصور {'ظاهر' if shown else 'مخفيّ (الافتراضي)'}")
    for label, s, kind, party in FLOWS:
        new = f"{88 + n}01" if s is P else str(5501 + n)
        docs = post(s, kind, party, (new, 10 if s is P else 0), ("00010", 4),
                    ("0010", 3))
        ids, nos = [d[0] for d in docs], [d[1] for d in docs]
        check(f"{label}: الأطقم والإيطاليات فاتورتان", len(docs) == 2 and not E,
              (docs, E))
        check(f"{label}: ورسالة الفصل تظهر برقم فاتورة الإيطاليات والأطقم",
              len(docs) == 2 and len(SAID) == 2 and WORD not in SAID[0][1]
              and nos[0] in SAID[0][1] and WORD in SAID[1][1]
              and nos[1] in SAID[1][1] and nos[0] in SAID[1][1], SAID)
        check(f"{label}: ولكلٍّ منهما معاينتها", [v[1] for v in VIEWED] == ids,
              (VIEWED, ids))
        check(f"{label}: وصفحة الصور تُجهَّز للاثنتين حين يظهر الرمز وحده",
              sorted(PUBLISHED) == (sorted(ids) if shown else []), PUBLISHED)

print("── حيث لا فصل لا رسالة فصل")
docs = post(S, "sale", CUS, ("5510", 0), ("5511", 0))
check("أطقمٌ وحدها: فاتورةٌ ورسالةٌ واحدة", len(docs) == 1 == len(SAID)
      and WORD not in SAID[0][1] and not E, (docs, SAID, E))
docs = post(S, "sale", CUS, ("00010", 4), ("0010", 2))
check("إيطاليٌّ وحده: فاتورةٌ ورسالةٌ واحدة", len(docs) == 1 == len(SAID)
      and WORD not in SAID[0][1] and not E, (docs, SAID, E))
with db() as c:
    italian.set_mode(c, "general", "t")
docs = post(S, "sale", CUS, ("5512", 0), ("00010", 4))
check("وضع «عام»: فاتورةٌ واحدة بلا فصل", len(docs) == 1 == len(SAID)
      and WORD not in SAID[0][1] and not E, (docs, SAID, E))
with db() as c:
    italian.set_mode(c, "split", "t")
docs = post(S, "sale", CUS, ("5513", 0), ("00010", 4))
check("والعودة إلى «فصل»: الرسالة تعود", len(docs) == 2 and len(SAID) == 2
      and WORD in SAID[1][1], (docs, SAID, E))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
