# -*- coding: utf-8 -*-
"""خادم تجربة «النسخة على جوال المدير» (5.11.5) — البرنامج الحقيقي ورابطه.

    python3 tools/offline/server.py <ملف-الإعداد.json> [منفذ]

قاعدةٌ مؤقتة فيها عملاء وفواتير وقيود، والرابط مفعّل؛ يكتب العنوان في ملف
الإعداد ويبقى يعمل حتى يُقتل (= «جهاز المصنع أُطفئ»). وبمنفذٍ ثابتٍ ومجلّد
بياناتٍ في ملف الإعداد يُعاد تشغيله على البيانات نفسها (= «عاد الجهاز»).
وأمر «post» في ملف `<الإعداد>.cmd` يضيف قيداً (= «تغيّرت البيانات»).
"""
import datetime
import faulthandler
import json
import os
import pathlib
import signal
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
OUT = pathlib.Path(sys.argv[1])
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 0
prev = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
T = prev.get("data") or tempfile.mkdtemp(prefix="offline_e2e_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

# 5.12.2: «تحديث البرنامج على الجهاز» في الفحص — إصدارٌ آخر بلا بناء حزمة
if os.environ.get("MW_FAKE_VERSION"):
    config.APP_VERSION = os.environ["MW_FAKE_VERSION"]
config.DB_PATH = pathlib.Path(T) / "t.db"
fresh = not config.DB_PATH.exists()
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import models_web as mw, photo_server  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

D = datetime.date.today()
if fresh:
    with db() as c:
        A = add_entity(c, "عميل النسخة", "customer", username="t")
        B = add_entity(c, "عميل ثانٍ", "customer", username="t")
        inventory.create_work_orders_batch(c, [
            {"wo_no": f"{8100 + i}", "model_no": "OF1", "gold": 10 + i,
             "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}
            for i in range(4)], (D - datetime.timedelta(days=9)).isoformat(), "t")
        W = {r[1]: r[0] for r in c.execute(
            "SELECT id, work_order_no FROM work_orders")}
        invoices.create_sale(c, A, [{"work_order_id": W["8100"]},
                                    {"work_order_id": W["8101"]}],
                             (D - datetime.timedelta(days=5)).isoformat(), "t",
                             apply_vat=False)
        # 5.12.142: ومشترياتٌ من مورد — لقسم «المشتريات» في تحليل المبيعات
        V = add_entity(c, "مورد النسخة", "supplier", username="t",
                       vat_number="300000000000003")
        invoices.create_purchase(c, V, [{"work_order_id": inventory
                                         .create_return_stub(
                                             c, "8190", 7.25, 0, 0, .5, 9,
                                             "t")["id"]}],
                                 D.isoformat(), "t", apply_vat=False)
        invoices.create_sale(c, B, [{"work_order_id": W["8102"]}],
                             (D - datetime.timedelta(days=3)).isoformat(), "t",
                             apply_vat=False)
        # 5.11.7: حركةٌ قديمة وحركةُ اليوم — لاختبار الفترات والجهاز مطفأ
        aa = c.execute("SELECT account_id FROM entities WHERE id=?", (A,)).fetchone()[0]
        for days, amt in ((40, 100), (0, 50)):
            post_entry(c, (D - datetime.timedelta(days=days)).isoformat(),
                       f"قيد {amt}", [{"account_id": aa, "cash_debit": amt},
                                      {"account_id": acc_id(c, "1400"),
                                       "cash_credit": amt}], username="t")
        tok = mw.ensure_token(c)
        mw.set_enabled(c, True)
        mw.set_mode(c, "lan")
        # صورةٌ لموديل الدليل — تُحفظ على الجوال كذلك
        from models import models_catalog as mc
        from PyQt5 import QtGui
        im = QtGui.QImage(64, 64, QtGui.QImage.Format_RGB32)
        im.fill(QtGui.QColor(200, 160, 60))
        im.save(str(mc.images_dir() / "OF1.png"), "PNG")
        # 5.11.17: موديلان آخران بصورةٍ حقيقية الحجم (تُصغَّر JPEG ثم WebP)
        # ولكلٍّ عددٌ مختلف من القطع — لاختبار الفرز على الجوال
        inventory.create_work_orders_batch(c, [
            {"wo_no": f"{8200 + i}", "model_no": m, "gold": 7,
             "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}
            for i, m in enumerate(("OF2", "OF3", "OF3"))],
            (D - datetime.timedelta(days=8)).isoformat(), "t")
        big = QtGui.QImage(1400, 1050, QtGui.QImage.Format_RGB32)
        pnt = QtGui.QPainter(big)
        grad = QtGui.QLinearGradient(0, 0, 1400, 1050)
        grad.setColorAt(0, QtGui.QColor(250, 240, 210))
        grad.setColorAt(1, QtGui.QColor(160, 110, 40))
        pnt.fillRect(0, 0, 1400, 1050, grad)
        for k in range(60):
            pnt.setPen(QtGui.QPen(QtGui.QColor(120 + k, 90, 30), 3))
            pnt.drawEllipse(100 + k * 9, 80 + k * 6, 400 - k * 3, 300 - k * 2)
        pnt.end()
        big.save(str(mc.images_dir() / "OF2.jpg"), "JPEG", 92)
        if os.environ.get("MW_DNS"):     # 5.12.138: فاتورةٌ فيها صورةٌ حقيقية
            big.save(str(mc.images_dir() / "OF4.jpg"), "JPEG", 92)
            inventory.create_work_orders_batch(c, [
                {"wo_no": "8300", "model_no": "OF4", "gold": 7,
                 "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}],
                D.isoformat(), "t")
            w = c.execute("SELECT id FROM work_orders WHERE"
                          " work_order_no='8300'").fetchone()[0]
            invoices.create_sale(c, A, [{"work_order_id": w}], D.isoformat(),
                                 "t", apply_vat=False)
else:
    with db(readonly=True) as c:
        tok = mw._get(c, mw.K_TOKEN)
if os.environ.get("MW_DNS"):             # 5.12.135: رابطٌ عبر الإنترنت (سحابي)
    with db() as c:
        mw.set_mode(c, "funnel")
        mw._set(c, mw.K_TS_DNS, os.environ["MW_DNS"])
mw.register()
srv = photo_server._bind(PORT)
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]
url = f"http://localhost:{port}/{mw.PREFIX}/{tok}"
with db(readonly=True) as c:
    acc = c.execute("SELECT account_id FROM entities WHERE name=?",
                    ("عميل النسخة",)).fetchone()[0]
OUT.write_text(json.dumps({"url": url, "data": T, "port": port, "acc": acc}),
               encoding="utf-8")
if hasattr(faulthandler, "register"):    # «أين وقف الخادم؟» عند تعثّر تجربة
    faulthandler.register(signal.SIGUSR1, all_threads=True)
print("ready", url, flush=True)
cmd = pathlib.Path(str(OUT) + ".cmd")
while True:
    time.sleep(0.3)
    if cmd.exists():
        what = cmd.read_text(encoding="utf-8").strip()
        if not what:                     # أُنشئ الملف ولم يُكتب بعد
            continue
        cmd.unlink()
        if what == "post":
            with db() as c:
                a = c.execute("SELECT account_id FROM entities WHERE name=?",
                              ("عميل النسخة",)).fetchone()[0]
                post_entry(c, D.isoformat(), "قيدٌ جديد للتجربة",
                           [{"account_id": a, "cash_debit": 777},
                            {"account_id": acc_id(c, "1400"),
                             "cash_credit": 777}], username="t")
            print("posted", flush=True)
        elif what.startswith("cloud"):
            # 5.12.135: جولةٌ من النسخة السحابية الآن — والردّ في `.last`
            from services import link_cloud
            t0 = time.time()
            did = link_cloud._go(None, 0)
            tmp = pathlib.Path(str(OUT) + ".tmp")
            tmp.write_text(json.dumps(dict(
                did=did, err=link_cloud._S["err"], sec=time.time() - t0,
                state=link_cloud.state(), link=link_cloud.link_for(
                    "https://" + os.environ["MW_DNS"] + f"/m/{tok}"))),
                encoding="utf-8")
            tmp.replace(str(OUT) + ".last")
        elif what.startswith("pin "):      # «pin -» يزيله · «pin» أدناه: 1234
            with db() as c:
                mw.set_pin(c, what[3:].strip().strip("-"))
            print("pin", flush=True)
        elif what in ("link off", "link on"):
            with db() as c:
                mw.set_enabled(c, what == "link on")
            print(what, flush=True)
        elif what == "bklock":
            # 5.12.127: لوحة النسخة بلا رمز إلا إن اختارها المدير
            from services import manager_web as _mweb
            with db() as c:
                _mweb.set_ops_pin(c, "4321")
                _mweb._set(c, _mweb.K_LOCKED, json.dumps(["ops", "backup"]))
                _mweb.set_ops_enabled(c, True)
            print("bklock", flush=True)
        elif what == "panel":
            # 5.12.4: رمز اللوحات — «التسجيل» و«الضريبية» مقفلتان (كجهاز المدير)
            from services import manager_web as _mweb
            with db() as c:
                _mweb.set_ops_pin(c, "4321")
                _mweb._set(c, _mweb.K_LOCKED, json.dumps(["ops", "tax"]))
                _mweb.set_ops_enabled(c, True)
            print("panel", flush=True)
        elif what.startswith("acc "):
            # 5.12.94: حسابٌ جديد من البرنامج — «acc gold الأمانات» · «acc cash …»
            from models import coa
            _c, kind, name = what.split(" ", 2)
            with db() as c:
                parent = acc_id(c, "1020") if kind == "gold" else c.execute(
                    "SELECT parent_id FROM accounts WHERE code='1500'"
                ).fetchone()[0]
                coa.add_sub_account(c, parent, name, "t", measurement=kind)
            print("acc", flush=True)
        elif what in ("ops on", "ops off"):
            from services import manager_web as _mweb
            with db() as c:
                _mweb.set_ops_enabled(c, what == "ops on")
            print(what, flush=True)
        elif what == "last":
            # آخر سندٍ كما هو في دفاتر المصنع: السند وأسطر قيده بأسماء الحسابات
            with db(readonly=True) as c:
                v = dict(c.execute("SELECT * FROM vouchers ORDER BY id DESC"
                                   " LIMIT 1").fetchone())
                v["un"] = c.execute(
                    "SELECT user_note FROM journal_entries WHERE id=?",
                    (v["entry_id"],)).fetchone()[0]
                ls = [list(r) for r in c.execute(
                    "SELECT a.name, l.gold_debit, l.gold_credit, l.cash_debit,"
                    " l.cash_credit FROM journal_lines l JOIN accounts a ON"
                    " a.id=l.account_id WHERE l.entry_id=? ORDER BY l.id",
                    (v["entry_id"],))]
                n = c.execute("SELECT COUNT(*) FROM vouchers WHERE"
                              " is_deleted=0").fetchone()[0]
            tmp = pathlib.Path(str(OUT) + ".tmp")
            tmp.write_text(json.dumps({"v": v, "lines": ls, "n": n},
                                      default=str), encoding="utf-8")
            tmp.replace(str(OUT) + ".last")
        elif what.startswith("fresh "):
            # 5.12.122: تغييراتٌ لا يغيّر أكثرُها مجموعاً — كلٌّ يجب أن يظهر على
            # كل صفحةٍ من الرابط. («fresh <نوع> <قيمة>» والردّ في `.last`)
            from models import coa, doc_delete, entities, inventory, vouchers
            from models import models_catalog as mc, tax_free
            _f, kind, val = (what + " ").split(" ", 2)
            val, res = val.strip(), {}
            with db(readonly=True) as c:
                b2 = c.execute("SELECT id, account_id FROM entities ORDER BY id"
                               " LIMIT 1 OFFSET 1").fetchone()
                v = c.execute("SELECT * FROM vouchers WHERE is_deleted=0"
                              " ORDER BY id DESC LIMIT 1").fetchone()
                wo = c.execute("SELECT id FROM work_orders WHERE"
                               " work_order_no='8200'").fetchone()
            res.update(who=b2[0], acc=b2[1], last=v["id"] if v else 0)
            if kind == "who":
                pass
            elif kind == "delete":
                doc_delete.delete_document(v["entry_id"], "t")
            elif kind == "photo":
                im = QtGui.QImage(90, 90, QtGui.QImage.Format_RGB32)
                im.fill(QtGui.QColor(20, 40, 160))
                pp = os.path.join(T, "new.png")
                im.save(pp, "PNG")
                mc.set_image("OF1", pp)
            else:
                with db() as c:
                    if kind == "receipt":
                        r = vouchers.create_voucher(
                            c, "receipt", D.isoformat(), "t", entity_id=b2[0],
                            rows=[{"kind": "cash", "amount": float(val)}],
                            notes="بيان أول")
                        vid = r["id"] if isinstance(r, dict) else r
                        res.update(voucher=vid)
                    elif kind in ("note", "date", "split"):
                        rows = [{"kind": "cash", "amount": v["cash_amount"]}]
                        if kind == "split":
                            rows = [{"kind": "cash",
                                     "amount": v["cash_amount"] - 1},
                                    {"kind": "cash", "amount": 1}]
                        vouchers.update_voucher(
                            c, v["id"], "t", kind="receipt", entity_id=b2[0],
                            rows=rows, notes=val if kind == "note" else
                            v["notes"], voucher_date=val if kind == "date"
                            else v["voucher_date"])
                    elif kind == "name":
                        entities.update_entity(c, b2[0], "t", name=val)
                    elif kind == "box":
                        coa.rename_account(c, acc_id(c, "1400"), val, "t")
                    elif kind == "weight":
                        inventory.edit_supply_item(c, wo[0], float(val), 0, 0,
                                                   "t")
                    elif kind == "pin":      # حسابٌ يضيفه المدير لقسم «الصناديق»
                        from services import manager_web as _mweb
                        bx = _mweb.load_boxes(c)
                        bx[0]["codes"].append(val)
                        _mweb._set(c, _mweb.K_BOXES, json.dumps(
                            [b for b in bx if b.get("kind") != "scrap"],
                            ensure_ascii=False))
                    elif kind == "sale":     # طقمٌ يخرج من «الذهب المشغول»
                        w = c.execute("SELECT id FROM work_orders WHERE"
                                      " work_order_no=?", (val,)).fetchone()
                        r = invoices.create_sale(
                            c, b2[0], [{"work_order_id": w[0]}],
                            D.isoformat(), "t", apply_vat=False)
                        res.update(sale=r if isinstance(r, int) else 0)
                    elif kind == "tax":
                        tax_free.create_sale(
                            c, b2[0], [{"wo_no": val, "weight": 3,
                                        "karat": 18, "wage": 10}],
                            D.isoformat(), "t", "wage",
                            subtype="simplified")
            tmp = pathlib.Path(str(OUT) + ".tmp")
            tmp.write_text(json.dumps(res), encoding="utf-8")
            tmp.replace(str(OUT) + ".last")
        elif what == "newlink":
            # 5.12.121: تغيّر الرابط من البرنامج — القديم لا يعمل بعد الآن
            with db() as c:
                mw._set(c, mw.K_TOKEN, "changed" + mw._get(c, mw.K_TOKEN)[7:])
            print("newlink", flush=True)
        elif what == "oldlink":
            with db() as c:
                mw._set(c, mw.K_TOKEN, tok)
            print("oldlink", flush=True)
        elif what == "pin":
            with db() as c:
                if hasattr(mw, "set_pin"):
                    mw.set_pin(c, "1234")
                else:
                    mw._set(c, mw.K_PIN, mw._hash_pin("1234"))
            print("pin", flush=True)
