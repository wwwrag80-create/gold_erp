# -*- coding: utf-8 -*-
"""أسماءٌ وبياناتٌ فيها «<» و«&» لا تُفسد أي ورقةٍ مطبوعة (5.12.115).

    python3 tools/check_print_safe.py

دفترٌ فيه كل نوعٍ من العمليات، ويُلحق بكل اسمٍ وبيانٍ فيه نصٌّ على شكل وسم؛
ثم تُبنى كل القوالب (للمتصفّح ولمعاينة البرنامج) فلا يصل الوسمُ عاملاً،
ولا ينقص من النص شيء."""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="print_safe_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import full_seed  # noqa: E402
from database.database import db  # noqa: E402
from services import browser_print, print_manager as pm  # noqa: E402

TEXT = ("name", "notes", "description", "line_desc", "reason", "address",
        "city", "model_no", "supplier_invoice_no", "supplier_inv_no",
        "buyer_name")
MARK = "ق<b>خ</b>ك"
n_col = 0
with db() as c:
    ids = full_seed.seed(c)
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE"
                          " type='table'").fetchall():
        for col in c.execute(f'PRAGMA table_info("{t}")').fetchall():
            if col[1] in TEXT and not t.startswith(("sqlite_", "users")):
                c.execute(f'UPDATE "{t}" SET "{col[1]}"="{col[1]}"||?'
                          f" WHERE COALESCE(\"{col[1]}\",'')<>''", (MARK,))
                n_col += 1
IDS = {"manual": "journal_entries", "journal": "journal_entries",
       "opening_entry": "journal_entries", "invoice": "invoices",
       "invoice_models": "invoices", "tax_line_photos": "invoices",
       "voucher": "vouchers", "set_purchase": "set_purchases",
       "set_purchase_models": "set_purchases", "purchase": "purchases",
       "set_purchase_line_photos": "set_purchases", "fixing": "fixing_ops",
       "melting": "melting_ops", "supply_models": "work_orders",
       "wo_supply": "work_orders", "wo_adjust": "work_orders",
       "set_card": "work_orders", "dossier": "entities",
       "dossier_models": "entities"}
bad, built, shown = [], 0, 0
with db(readonly=True) as c:
    tables = {r[0] for r in c.execute(
        "SELECT name FROM sqlite_master WHERE type='table'")}
    want = {}
    for key in pm.BUILDERS:
        if key == "panel_photos":        # يلزمها اختيار لوحة — يفحصها الرابط
            continue
        t = IDS.get(key, key if key in tables else None)
        want[key] = [r[0] for r in c.execute(
            f'SELECT id FROM "{t}" ORDER BY id DESC LIMIT 12')] if t else [0]
for key, nums in want.items():
    for i in nums:
        for how, fn in (("المتصفّح", lambda: browser_print.build_page(
                key, i, auto_print=False, viewer=False)),
                ("المعاينة", lambda: pm.build_html(key, i))):
            try:
                h = fn()
            except ValueError:
                continue                 # ورقةٌ لا بيانات لها هنا
            built += 1
            shown += "ق&lt;b&gt;خ" in h
            if "\ue000" in h or "&amp;lt;" in h:
                bad.append(f"{key} {i} ({how}): رمزٌ لم يعد إلى أصله")
            if "ق<b>خ" in h:
                at = h.index("ق<b>خ")
                bad.append(f"{key} {i} ({how}): …{h[max(0, at - 60):at + 8]}")
for b in bad[:20]:
    print("  ✘", b.replace("\n", " "))
print(f"── {n_col} عموداً نصّياً · {built} ورقة · ظهر النص في {shown} منها")
ok = not bad and built > 100 and shown > 60
print("✔ كل القوالب سليمة" if ok else "✘ قوالب تطبع النص كما كُتب")
sys.stdout.flush()
os._exit(0 if ok else 1)
