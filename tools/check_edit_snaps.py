# -*- coding: utf-8 -*-
"""صور المستندات قبل التعديل وبعده: كل صورةٍ تُحفظ مرةً واحدة (5.12.130).

    python3 tools/check_edit_snaps.py

تعديلُ فاتورةٍ من عشرين طقماً بصورها: ما يُكتب في القاعدة · تُقرأ كما طُبعت
حرفاً بحرف · القديم المحفوظ كاملاً يُقرأ كما هو · و«ضغط القاعدة» يصغّر
القديم ولا يغيّر منه حرفاً.
"""
import datetime
import os
import pathlib
import random
import shutil
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="snaps_"))
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from PIL import Image  # noqa: E402

from database.database import db  # noqa: E402
from models import (doc_edits, entities, inventory as inv,  # noqa: E402
                    invoices, models_catalog as mc, vouchers)
from services import browser_print, maintenance  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:400]}]"))


D = datetime.date.today().isoformat()
random.seed(3)
for i in range(20):
    im = Image.effect_noise((260, 260), 70).convert("RGB")
    im.save(T / f"p{i}.png")
    mc.set_image(f"MG-{i}", str(T / f"p{i}.png"))
with db() as c:
    A = entities.add_entity(c, "محل الياسمين", "customer", username="admin")
    ids = inv.create_work_orders_batch(c, [
        {"wo_no": str(700 + i), "model_no": f"MG-{i}", "gold": 10 + i,
         "small_stones": .5, "big_stones": 1, "wage_per_gram": 12}
        for i in range(21)], D, "admin")
    wos = [r[0] for r in c.execute(
        "SELECT id FROM work_orders ORDER BY id").fetchall()]
    inv_id = invoices.create_sale(c, A, [
        {"work_order_id": w, "wage_per_gram": 12} for w in wos[:20]], D,
        "admin")["id"]
    eid = c.execute("SELECT entry_id FROM invoices WHERE id=?",
                    (inv_id,)).fetchone()[0]


def size(c):
    out = 0
    for t, cols in (("doc_edit_snaps", ("before_html", "after_html")),
                    ("doc_snap_imgs", ("data",))):
        try:
            out += sum(int(c.execute(f"SELECT COALESCE(SUM(LENGTH({k})),0)"
                                     f" FROM {t}").fetchone()[0])
                       for k in cols)
        except Exception:                            # noqa: BLE001
            pass
    return out


print("── 1) التعديل الجديد")
with db() as c:
    html = doc_edits.render(c, "invoices", inv_id, eid)
    full = len(zlib.compress(html.encode("utf-8"), 6))
    n_img = html.count(";base64,")
    b = doc_edits.capture(c, "invoices", inv_id, eid)
    check("الورقة فيها صور الأطقم", n_img >= 20, n_img)
    check(f"تُقرأ كما طُبعت حرفاً بحرف ({len(html) >> 10} ك.ب)",
          doc_edits._unpack(c, b) == html)
    one = size(c)
for k in range(5):
    with db() as c:
        doc_edits.record(c, "invoices", inv_id, "admin", (1, 1),
                         entry_id=eid, note=f"تعديل {k}",
                         before_html=doc_edits.capture(
                             c, "invoices", inv_id, eid))
with db(readonly=True) as c:
    five = size(c)
    eds = [r[0] for r in c.execute("SELECT id FROM doc_edits ORDER BY id")]
    s = doc_edits.snapshots(c, eds[-1])
print(f"    خمسة تعديلات: كانت {10 * full >> 10} ك.ب ← الآن {five >> 10} ك.ب")
check("خمسة تعديلاتٍ لا تزيد عن حجم صور الورقة مرةً واحدة وقليلٍ من النص",
      five < full * 1.2 and five < one + 60_000, (five, full, one))
check("و«قبل · بعد» في السجل بصورهما كاملتين",
      s["before"] == html and s["after"] == html and s["stored_before"])
page = browser_print.build_compare_page(eds[-1])
check("وصفحة المقارنة تُفتح بصورها", page.count(";base64,") >= 2 * n_img,
      page.count(";base64,"))

print("── 2) القديم المحفوظ كاملاً قبل هذا الإصدار")
old = zlib.compress(html.encode("utf-8"), 6)
odd = html.replace("محل الياسمين", "محلٌّ آخر") + ";base64," + "A" * 401
with db() as c:
    for k in range(12):
        c.execute("INSERT INTO doc_edits(source_table,source_id,doc_no,"
                  "entry_id,username,kind,old_gold,new_gold,old_cash,"
                  "new_cash,note) VALUES('invoices',?,?,?,?,'inplace',"
                  "0,0,0,0,'')", (inv_id, f"S-{k}", eid, "admin"))
        e = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("INSERT INTO doc_edit_snaps VALUES(?,?,?)", (
            e, old, zlib.compress(odd.encode("utf-8"), 6)))
    c.execute("INSERT INTO doc_edit_snaps VALUES(999999,?,NULL)",
              (b"not-a-page" * 1000,))
    last = e
with db(readonly=True) as c:
    s = doc_edits.snapshots(c, last)
    was = size(c)
check("يُقرأ كما هو", s["before"] == html and s["after"] == odd)
b0, b1 = maintenance.compact()
with db(readonly=True) as c:
    s = doc_edits.snapshots(c, last)
    now = size(c)
    keep = c.execute("SELECT before_html FROM doc_edit_snaps WHERE"
                     " edit_id=999999").fetchone()[0]
    ok = c.execute("PRAGMA integrity_check").fetchone()[0]
print(f"    ملف القاعدة: {b0} ← {b1} م.ب")
check("«ضغط القاعدة» يصغّر الملف", b1 < b0 * .55 and now < was / 5,
      (b0, b1, was, now))
check("ولا يغيّر حرفاً: قبل وبعد كما كانا", s["before"] == html
      and s["after"] == odd)
check("وما لا يُقرأ لا يُمسّ، والملف سليم", keep == b"not-a-page" * 1000
      and ok == "ok", ok)
with db() as c:
    check("ومرةً ثانية: لا شيء يُعاد", doc_edits.compact_snaps(c) == 0)

from services import perf_report  # noqa: E402

_dp = perf_report._db_parts
said = []
for mb in (81, 5):
    perf_report._db_parts = lambda c, n=4, m=mb: [("doc_edit_snaps", m << 20)]
    said.append("ضغط قاعدة" in perf_report.build())
perf_report._db_parts = _dp
check("وتقرير الأداء يدلّ على الزرّ حين تكبر الصور القديمة وحدها",
      said == [True, False], said)

print("── 3) تعديلٌ حقيقيٌّ من البرنامج")
with db() as c:
    v = vouchers.create_voucher(c, "receipt", D, "admin", entity_id=A, rows=[
        {"kind": "gold", "weight": 5, "karat": 21}])
    vid = v["id"] if isinstance(v, dict) else v
    try:
        vouchers.update_voucher(c, vid, "admin", entity_id=A, rows=[
            {"kind": "gold", "weight": 6, "karat": 21}])
        done = True
    except (TypeError, ValueError) as ex:
        done = str(ex)
    r = c.execute("SELECT MAX(id) FROM doc_edits").fetchone()[0]
    s = doc_edits.snapshots(c, r)
check("تعديل سندٍ يحفظ صورته قبل وبعد", done is True and s["stored_before"]
      and "5.00" in s["before"] and "6.00" in s["after"], done)
# جدول الصور لم يُنشأ بعد (قاعدةٌ قديمة) — القراءة لا تتعثّر
with db() as c:
    c.execute("DROP TABLE doc_snap_imgs")
    c.execute("UPDATE doc_edit_snaps SET before_html=? WHERE edit_id=?",
              (old, last))
with db(readonly=True) as c:
    check("قاعدةٌ قديمة بلا جدول الصور: القديم يُقرأ",
          doc_edits.snapshots(c, last)["before"] == html)
with db() as c:
    # الورقة نفسها تغيّرت (رصيد العميل بعد السند) — فتُقارن بورقة اللحظة
    check("ويُنشأ مع أول تعديل", doc_edits._unpack(
        c, doc_edits.capture(c, "invoices", inv_id, eid))
        == doc_edits.render(c, "invoices", inv_id, eid)
        and c.execute("SELECT COUNT(*) FROM doc_snap_imgs").fetchone()[0])

shutil.rmtree(T, ignore_errors=True)
print(f"\n{'✅' if not BAD else '❌'} {len(OK)} ناجح · {len(BAD)} فشل")
sys.stdout.flush()
os._exit(1 if BAD else 0)
