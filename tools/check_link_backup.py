"""النسخة الاحتياطية في رابط المدير واستعادتها على جهازٍ جديد (5.12.121).

    python3 tools/check_link_backup.py
    (والتجربة في متصفحٍ حقيقي: node tools/offline/e2e_backup.cjs <مجلد>)

كل «جهاز» عمليةٌ مستقلة بمجلد بياناته، والبرنامج نفسه يعمل فيها:

1. ما يخرج إلى الجوال: حساب الرابط وحده بسنواته وصوره — لا حسابٌ آخر على
   الجهاز، ولا مفتاح خدمةٍ أو نشر، ولا مفتاح الربط مع الهيئة.
2. من يأخذه: جوالٌ فتح اللوحة (برمزها إن قُفلت) — وتغيير الرمز يوقفه.
3. جهازٌ جديد: الملف كما نُزّل ← استعادة ← مطابقةٌ تامة صفاً صفاً — ودفترٌ فيه
   كل نوعٍ من العمليات، والفاتورة المعلّقة بصورتها والمسوّدة وتفضيلات العرض،
   وكل صفحةٍ من الرابط بأرقامها نفسها، ثم يُكمَل العمل عليه (5.12.123).
4. ملفٌّ ناقص أو تالف أو ليس نسخةً: رسالةٌ واضحة ولا يتغيّر شيء.
5. قاعدةٌ تالفة على الجهاز الرئيسي: لا تُرسل نسخةٌ تالفة.
"""
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
A, B = "acc-aaaa-1111", "acc-bbbb-2222"
JWT = ("eyJhbGciOiJIUzI1NiJ9."
       "eyJyb2xlIjoic2VydmljZV9yb2xlIiwiaXNzIjoic3VwYWJhc2UifQ.sigsigsig")
SECRETS = ("ADMINTOKENSECRET", "ZATCAPRIVATEKEY", "ENVSERVICESECRET", JWT,
           "WIFIPASSWORD", "HASH-OF-B", "سرّ حسابٍ آخر")


def dump(base):
    """كل صفٍّ في كل جدولٍ من كل قاعدة — عدا سجلّ الجهاز نفسه."""
    out = {}
    for p in sorted((base / "data").rglob("gold_erp.db")):
        con = sqlite3.connect(p.resolve().as_uri() + "?mode=ro", uri=True)
        d = {}
        for (t,) in con.execute("SELECT name FROM sqlite_master WHERE"
                                " type='table' AND name NOT LIKE 'sqlite_%'"):
            d[t] = sorted(map(repr, con.execute(f'SELECT * FROM "{t}"')))
        con.close()
        out[p.relative_to(base).as_posix()] = d
    return out


def pages():
    """{الصفحة: نصّها} لكل ما يحفظه الجوال من الرابط — بلا ساعةٍ ولا بصمة."""
    import re
    from urllib.parse import parse_qsl, unquote, urlsplit

    from database.database import db
    from services import link_fp, manager_web as mweb, models_web as mw
    with db(readonly=True) as c:
        base = f"/{mw.PREFIX}/{mw._get(c, mw.K_TOKEN)}"
        L = [p["u"] for p in mweb.offline_list(c, base) if not p.get("img")]
    out = {}
    for u in L:
        s = urlsplit(u)
        b = mw.handle("GET", [unquote(x) for x in s.path.split("/") if x][1:],
                      dict(parse_qsl(s.query)), {}, b"")["body"]
        b = b if isinstance(b, str) else b.decode("utf-8", "replace")
        b = re.sub(r' data-(ver|csrf|h)="[^"]*"', "", link_fp.CLOCK.sub("", b))
        # وقت ملف الصورة وحجمه (تُصغَّر الكبيرة) ليسا من البيانات
        b = re.sub(r'([?&;]v=|data-v="|"ver": ")[\w.-]+', r"\1", b)
        out[u] = re.sub(r"base64,[\w+/=]+", "base64,", b)
    return out


HELD = {"kind": "sale", "items": [
    {"weight_line": True, "weight": 5.5, "wage": 10, "karat": 18}]}


# ══════════════════ «جهازٌ» في عمليةٍ مستقلة ══════════════════
if len(sys.argv) > 1 and sys.argv[1] == "--main-pc":
    os.chdir(ROOT)
    base = pathlib.Path(os.environ["JADEITE_DATA_DIR"])
    out = pathlib.Path(sys.argv[2])
    import datetime

    import main
    from services import tenant_db, usb_mirror as um
    um.device_name = lambda: "الجهاز القديم"
    from database.database import close_thread_connection, db
    R = {}

    def work(tid, tag, n, year=None):
        tenant_db.set_active_tenant(tid)
        tenant_db.set_active_year(year)
        close_thread_connection()
        for _l, f in main.prepare_steps():
            f()
        from services.accounting_engine import post_entry
        with db() as c:
            a, b = [r[0] for r in c.execute(
                "SELECT id FROM accounts WHERE is_postable=1 AND code LIKE"
                " '1%' ORDER BY code LIMIT 2")]
            day = f"{year}-01-05" if year else \
                datetime.date.today().isoformat()
            for i in range(n):
                post_entry(c, day, f"{tag} {i}", [
                    {"account_id": a, "cash_debit": 10 + i},
                    {"account_id": b, "cash_credit": 10 + i}], username="t")

    work(B, "سرّ حسابٍ آخر", 3)
    work(A, "عمل", 25)
    sys.path.insert(0, str(ROOT / "tools"))
    import full_seed
    with db() as c:                      # كل نوعٍ من العمليات
        R["seed"] = full_seed.seed(c, n_wo=12).get("skipped")
    for _l, f in main.prepare_steps():   # أُغلق البرنامج وفُتح
        f()
    nxt = datetime.date.today().year + 1
    from services import year_db
    year_db.start_fresh_year(nxt, "t")
    work(A, "سنة جديدة", 4, nxt)
    from services import drafts
    drafts.save("journal", "admin", {"memo": "مسوّدة السنة الجديدة"})
    tenant_db.set_active_year(None)
    close_thread_connection()
    root = base / "data" / "tenants" / A
    # صورٌ: صغيرة، وكبيرة بخلفيةٍ شفافة، وصورة سطر فاتورة كبيرة
    from PyQt5 import QtGui
    import random
    rnd = random.Random(5)
    for d in ("model_images", "model_images/_original", "invoice_photos",
              "fatoora", "cache/thumbs"):
        (root / d).mkdir(parents=True, exist_ok=True)

    def pic(path, w, h, alpha, fmt):
        im = QtGui.QImage(w, h, QtGui.QImage.Format_ARGB32)
        im.fill(QtGui.QColor(0, 0, 0, 0) if alpha
                else QtGui.QColor(240, 220, 180))
        p = QtGui.QPainter(im)
        for _i in range(1500 if w > 500 else 10):
            p.setPen(QtGui.QPen(QtGui.QColor(rnd.randrange(255), 90,
                                             rnd.randrange(255)), 4))
            p.drawLine(rnd.randrange(w // 4, w), rnd.randrange(h // 4, h),
                       rnd.randrange(w // 4, w), rnd.randrange(h // 4, h))
        p.end()
        assert im.save(str(path), fmt, 95 if fmt == "JPEG" else -1)
    pic(root / "model_images" / "م1.png", 80, 60, False, "PNG")
    pic(root / "model_images" / "M2.png", 2400, 1800, True, "PNG")
    pic(root / "invoice_photos" / "inv7_wo3_ab.jpg", 2600, 2000, False,
        "JPEG")
    # بقي لموديلٍ ملفان بامتدادين: المعروض أحدثهما وحده
    pic(root / "model_images" / "M7.png", 40, 40, False, "PNG")
    os.utime(root / "model_images" / "M7.png", (1e9, 1e9))
    import time
    time.sleep(0.05)
    pic(root / "model_images" / "M7.jpg", 50, 50, False, "JPEG")
    pic(root / "model_images" / "_original" / "M2.jpg", 2200, 1500, False,
        "JPEG")
    # فاتورةٌ معلّقة ومسوّدة، ولكلٍّ صورة سطر (5.12.123)
    from models import line_photos, pending
    pic(out / "line.png", 300, 200, False, "PNG")
    held = json.loads(json.dumps(HELD))
    held["items"][0]["photo"] = line_photos.stage(out / "line.png")
    with db() as c:
        pending.hold_invoice(c, held, "admin", "معلّقة")
        from models import fiscal
        fiscal.set_setting(c, "subledger.dims", "gold", "admin")
    held["items"][0]["photo"] = line_photos.stage(out / "line.png")
    drafts.save("sales", "admin", held)
    (base / "ui_kit.json").write_text('{"fluent": false}')
    (root / "cache" / "thumbs" / "t.jpg").write_bytes(b"y" * 9000)
    # أسرارٌ على الجهاز لا يجوز أن تخرج منه
    data = base / "data"
    (data / "admin_token.json").write_text('{"token":"ADMINTOKENSECRET"}')
    (data / "hotspot.json").write_text('{"p":"WIFIPASSWORD"}')
    (root / "fatoora" / "egs_production.json").write_text(
        '{"key":"ZATCAPRIVATEKEY"}')
    (base / ".env").write_text("SUPABASE_SERVICE_KEY=ENVSERVICESECRET\n")
    (data / "tenant.json").write_text(json.dumps(
        {"tenant_id": A, "factory_name": "ذهب الاختبار", "cloud_key": JWT}),
        encoding="utf-8")
    (data / "auth_cache.json").write_text(json.dumps({"users": {
        "owner": {"tenant_id": A, "password_hash": "HASH-OF-A"},
        "other": {"tenant_id": B, "password_hash": "HASH-OF-B"}}}))
    (root / "dashboard_panels.json").write_text('{"mine": 1}')

    from services import link_backup as lb, manager_web as mweb
    from services import models_web as mw
    with db() as c:
        tok = mw.ensure_token(c)
        mw.set_enabled(c, True)

    def req(path, cookie="", method="GET", body=b""):
        """طلبٌ من الجوال كما يصل من الخادم."""
        parts = [mw.PREFIX, tok] + [x for x in path.split("?")[0].split("/")
                                    if x]
        q = dict(x.split("=", 1) for x in path.split("?")[1].split("&")) \
            if "?" in path else {}
        return mw.handle(method, parts[1:], q, {"Cookie": cookie}, body)

    def ck(r):
        v = r["headers"].get("Set-Cookie", "")
        return (v[0] if isinstance(v, list) else v).split(";")[0]

    def js(r):
        b = r["body"]
        return json.loads(b if isinstance(b, str) else b.decode())
    r = req("backup/new")
    R["قبل فتح اللوحة"] = [r["code"], js(r)]
    r = req("backup")
    c0 = ck(r)
    R["فتحها"] = [r["code"], r["headers"].get("X-BK"),
                  c0.startswith(lb.COOKIE + "=")]
    out.joinpath("pages.json").write_text(json.dumps(pages()),
                                          encoding="utf-8")
    p = js(req("backup/new", c0))
    parts = b""
    i = 0
    while len(parts) < p["size"]:
        parts += req(f"backup/part?id={p['id']}&i={i}", c0)["body"]
        i += 1
    again = js(req("backup/new", c0))
    R["بلا تغييرٍ لا تُجهَّز ثانيةً"] = again["id"] == p["id"]
    R["part"] = req("backup/part?id=wrong&i=0", c0)["code"]
    R["info"] = js(req("backup/info", c0))
    f = out / "TreeSoft_Backup_test.zip"
    f.write_bytes(parts)
    ph = js(req("backup/photos", c0))
    R["photos"] = [x[0] for x in ph["l"]]
    from urllib.parse import quote, unquote
    with zipfile.ZipFile(f, "a") as z:   # كما يضيفها الجوال
        for n, _s in ph["l"]:
            r = req("backup/photo?n=" + n, c0)
            z.writestr(ph["p"] + unquote(r["headers"]["X-BK-Name"]),
                       r["body"])
    R["photo_out"] = [req("backup/photo?n=" + quote(x), c0)["code"]
                      for x in ("../auth_cache.json", "fatoora/egs_production"
                                ".json", "model_images/../gold_erp.db")]
    R["p"] = {k: v for k, v in p.items() if k != "ok"}
    # كل ملفٍ في مجلد الحساب: دخل النسخة، أو من القليل المعروف الذي لا يدخل
    with zipfile.ZipFile(f) as z:
        inside = {x.split(f"/{A}/", 1)[1].rsplit(".", 1)[0]
                  for x in z.namelist() if f"/{A}/" in x}
    R["left"] = sorted(
        r for r in (x.relative_to(root).as_posix() for x in root.rglob("*")
                    if x.is_file())
        if r.rsplit(".", 1)[0] not in inside
        and not r.startswith(("cache/", "barcodes/"))    # تُبنى وحدها
        and not r.startswith("fatoora/egs_")             # مفتاح الهيئة
        # ونسخٌ ثانية من ملفاتٍ داخلها (core/safefile.py)
        and not r.endswith(("-wal", "-shm", "-journal", ".twin", ".check")))
    # ما على الجهاز لحظة أخذ النسخة — يُقارن به الجهاز الجديد
    out.joinpath("dump.json").write_text(json.dumps(dump(base)),
                                         encoding="utf-8")
    # 5.12.127: رمز اللوحات لا يخص هذه اللوحة — تُفتح بلا رمز، ومن فتحها
    # (اليوم، أو برمزها قبل هذا الإصدار) يبقى
    with db() as c:
        mweb.set_ops_pin(c, "4321")
        old_h = mweb._get(c, mweb.K_OPS_PIN, "").strip()
        csrf = mw._csrf(tok, mw._get(c, mw.K_SECRET))
    r = req("backup")
    R["بلا رمز"] = [r["headers"].get("X-BK"),
                    req("backup/info", ck(r))["code"],
                    req("backup/info", c0)["code"],
                    req("backup/info",
                        f"{lb.COOKIE}={lb._sign(csrf, old_h)}")["code"],
                    req("backup/info", f"{lb.COOKIE}=wrong")["code"],
                    req("ops")["headers"].get("X-BK")]
    R["بلا قفلٍ في الرئيسية"] = [
        t in str(req("")["body"]) for t in ("نسخة احتياطية</b>",
                                            "نسخة احتياطية 🔒")]
    # اختارها المدير في «اللوحات المقفلة»: قفل اللوحة ثم تغيير رمزها
    with db() as c:
        mweb._set(c, mweb.K_LOCKED, json.dumps(["ops", "backup"]))
    R["وبعد اختيارها"] = "نسخة احتياطية 🔒</b>" in str(req("")["body"])
    R["رمزٌ جديد يوقف من قبله"] = [
        req("backup/info", c0)["code"], js(req("backup/info", c0)).get("why"),
        req("backup", c0)["headers"].get("X-BK")]
    with db(readonly=True) as c:
        csrf = mw._csrf(tok, mw._get(c, mw.K_SECRET))
    base_ = f"/{mw.PREFIX}/{tok}"
    from urllib.parse import urlencode
    r = req("ops/unlock", method="POST", body=urlencode(
        {"csrf": csrf, "pin": "4321", "next": base_ + "/backup"}).encode())
    c1 = ck(r)
    R["بعد الرمز"] = [r["code"], r["headers"].get("Location") ==
                      base_ + "/backup"]
    r = req("backup", c1)
    c2 = ck(r)
    R["فتحها بالرمز"] = [r["headers"].get("X-BK"),
                         req("backup/info", c2)["code"]]
    # حسابٌ موقوف: لا بيانات من الرابط
    from services import licensing
    keep = licensing.tenant_blocked
    licensing.tenant_blocked = lambda t: "suspended"
    R["موقوف"] = req("backup/new", c2)["code"]
    licensing.tenant_blocked = keep
    close_thread_connection()
    # قاعدةٌ تالفة: لا تُرسل
    main_db = root / "gold_erp.db"
    con = sqlite3.connect(main_db)
    con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    con.close()
    raw = bytearray(main_db.read_bytes())
    for k in range(8192, len(raw) - 4096, 4096):
        raw[k:k + 600] = b"\x5a" * 600
    lb._PKG.clear()
    real = lb._databases
    bad = out / "bad.db"
    bad.write_bytes(raw)
    lb._databases = lambda r_: [("gold_erp.db", bad)]
    r = req("backup/new", c2)
    R["قاعدة تالفة"] = [r["code"], js(r).get("why")]
    lb._databases = real
    out.joinpath("R.json").write_text(json.dumps(R, ensure_ascii=False),
                                      encoding="utf-8")
    os._exit(0)

if len(sys.argv) > 1 and sys.argv[1] == "--new-pc":
    os.chdir(ROOT)
    base = pathlib.Path(os.environ["JADEITE_DATA_DIR"])
    step, f = sys.argv[2], pathlib.Path(sys.argv[3])
    from services import usb_mirror as um, usb_restore as ur
    um._drive_roots = lambda: []
    um.device_name = lambda: "الجهاز الجديد"
    if step == "restore":
        got = {"offer": None}
        o = ur.offer()
        got["offer"] = o and [o["kind"], o["why"], o["factory"], o["pc"]]
        s = ur.resolve(str(f))
        c = ur.compare(s, s["snaps"][0])
        got["cmp"] = [c["there"]["entries"], c["empty"], c["version"],
                      ur.can_continue(s)]
        ur.prepare(s, s["snaps"][0])
        got["temp"] = pathlib.Path(s["mroot"]).exists()
        print(json.dumps(got, ensure_ascii=False))
    elif step == "boot":
        ok = ur.at_boot(lambda t: print("MSG", t))
        r = ur.take_result()
        (base / "text.txt").write_text(ur.result_text(r), encoding="utf-8")
        print(json.dumps({"ok": ok, "res": bool((r or {}).get("ok"))}))
    elif step == "use":                  # البرنامج نفسه على ما استُعيد
        import datetime

        import main
        from PyQt5 import QtWidgets
        app = QtWidgets.QApplication([])
        from database.database import close_thread_connection, db
        from services import drafts, tenant_db
        tenant_db.set_active_tenant(A)
        close_thread_connection()
        for _l, fn in main.prepare_steps():
            fn()
        got = {}
        old = json.loads(f.with_name("pages.json").read_text("utf-8"))
        now = pages()
        got["pages"] = [len(old), sorted(set(old) ^ set(now))[:3],
                        [u for u in old if now.get(u) != old[u]][:5]]
        from models import invoices, line_photos, pending
        from ui.sales_screen import SalesScreen
        with db() as c:
            h = pending.list_held(c)
            st = pending.get_held(c, h[0]["id"])
            from models import fiscal
            got["pref"] = fiscal.get_setting(c, "subledger.dims")
        scr = SalesScreen({"id": 1, "username": "admin", "role": "admin"})
        res = []
        for d in (st, drafts.load("sales", "admin")):
            scr.items = []
            ok = scr.apply_draft(d)
            res.append([bool(ok), len(scr.items), bool(
                scr.items and scr.items[0].get("photo", "").startswith(
                    str(line_photos.pending_dir())))])
        got["held"] = res
        with db() as c:                  # ويُكمَل العمل: رقمٌ بعد آخر رقم
            top = ("SELECT invoice_no FROM invoices WHERE kind='sale' AND"
                   " trade='sale' AND is_deleted=0 ORDER BY id DESC LIMIT 1")
            last = c.execute(top).fetchone()[0]
            from models import inventory
            inventory.create_work_orders_batch(c, [
                {"wo_no": "990001", "model_no": "M2", "gold": 9,
                 "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}],
                datetime.date.today().isoformat(), "admin")
            w = c.execute("SELECT id FROM work_orders WHERE"
                          " work_order_no='990001'").fetchone()
            e = c.execute("SELECT id FROM entities WHERE entity_type="
                          "'customer' ORDER BY id LIMIT 1").fetchone()[0]
            invoices.create_sale(c, e, [{"work_order_id": w[0]}],
                                 datetime.date.today().isoformat(), "admin",
                                 apply_vat=False)
            new = c.execute(top).fetchone()[0]
        got["next"] = [last, new]
        from services import year_db
        tenant_db.set_active_year(max(year_db.fresh_years()))
        close_thread_connection()
        got["year"] = drafts.load("journal", "admin").get("memo")
        print(json.dumps(got, ensure_ascii=False))
    elif step == "bad":
        s = ur.resolve(str(f))
        if s is None:
            print(json.dumps({"none": True}))
        else:
            try:
                ur.compare(s, s["snaps"][0])
                ur.prepare(s, s["snaps"][0])
                print(json.dumps({"ok": True}))
            except ur.RestoreError as e:
                print(json.dumps({"err": str(e)}, ensure_ascii=False))
        print(json.dumps((base / ur.PLAN).exists()))
    elif step == "ui":
        from PyQt5 import QtWidgets
        app = QtWidgets.QApplication([])
        from ui import usb_restore_dialog as d
        said = []
        d.err = lambda _p, t: said.append(t)
        w = d.UsbRestoreDialog(None, relaunch=lambda: None)
        w.show()
        import time

        def until(fn, sec=15):
            end = time.time() + sec
            while time.time() < end and not fn():
                app.processEvents()
                time.sleep(0.02)
            return bool(fn())
        until(lambda: w.srcs)
        found = [d.source_text(s) for s in w.srcs]
        w.use_file(str(f))
        ready = until(lambda: w.btn_go.isEnabled())
        n = len(w.srcs)
        bad = w.use_file(str(ROOT / "main.py"))
        print(json.dumps({"found": found, "ready": ready, "n": n,
                          "text": w.box.currentText(), "bad": bad,
                          "said": said, "info": w.info.text(),
                          "fits": w.minimumSizeHint().width() <= 780},
                         ensure_ascii=False))
        w.reject()
    sys.stdout.flush()
    os._exit(0)

# ══════════════════ الفحص ══════════════════
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:600]}]"))


T = pathlib.Path(tempfile.mkdtemp(prefix="link_backup_"))


def pc(name, *args, home=None, wait=True):
    d = T / name
    d.mkdir(exist_ok=True)
    h = home or (T / f"home_{name}")
    (h / "Downloads").mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, JADEITE_DATA_DIR=str(d), GOLD_ERP_DATA_DIR=str(d),
               QT_QPA_PLATFORM="offscreen", HOME=str(h), USERPROFILE=str(h),
               APPDATA=str(h / "app"), PYTHONIOENCODING="utf-8",
               PYTHONUTF8="1")
    p = subprocess.Popen([sys.executable, __file__, *map(str, args)],
                         cwd=ROOT, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, encoding="utf-8",
                         errors="replace")
    return p if not wait else end(p)


def end(p):
    o, e = p.communicate(timeout=170)
    if p.returncode:
        print(e[-1500:])
    return [json.loads(x) for x in o.splitlines()
            if x[:1] in "{[tfn" and x.strip()]


print("── 1) الجهاز الرئيسي: ما يخرج إلى الجوال")
OUT = T / "out"
OUT.mkdir()
pc("old", "--main-pc", OUT)
R = json.loads((OUT / "R.json").read_text(encoding="utf-8"))
F = OUT / "TreeSoft_Backup_test.zip"
with zipfile.ZipFile(F) as z:
    names = z.namelist()
    whole = b"\n".join(z.read(n) for n in names)
    whole += "\n".join(names).encode("utf-8")
    p_ = "TreeSoft_Mirror/Data/data/"
    cached = json.loads(z.read(p_ + "auth_cache.json"))
    check("الملف سليم", z.testzip() is None)
D1 = json.loads((OUT / "dump.json").read_text(encoding="utf-8"))
main_rel = f"data/tenants/{A}/gold_erp.db"
years = [k for k in D1 if f"/{A}/years/" in k]
check("فيه قاعدة الحساب وسنته المستقلة", len(years) == 1 and all(
    f"TreeSoft_Mirror/Data/{r}" in names for r in [main_rel] + years), names)
check("لا شيء من حسابٍ آخر على الجهاز نفسه",
      not any(B in n for n in names) and list(cached["users"]) == ["owner"],
      names)
leak = [s for s in SECRETS if s.encode("utf-8") in whole]
check("ولا مفتاح خدمةٍ ولا رمز مديرٍ عام ولا مفتاح الهيئة ولا كلمة شبكة",
      not leak, leak)
check("ولا المصغّرات (تُبنى وحدها)", not any("cache/" in n for n in names),
      names)
check("إعدادات الحساب معه", any(n.endswith("dashboard_panels.json")
                                for n in names), names)
N = R["p"]["n"]
check("بطاقته: عدد القيود وآخر عمل — وفيه كل نوعٍ من العمليات", N > 60
      and R["p"]["last"] and not R["seed"], [R["p"], R["seed"]])
check("كل الصور: الموديلات وأصولها، وأسطر الفواتير والمعلّقة والمسوّدة — "
      "والكبيرة صُغّرت", len(R["photos"]) == 7 and sum(
          "/pending/" in x for x in R["photos"]) == 2 and any(
          "/_original/" in x for x in R["photos"])
      and F.stat().st_size < 5_000_000, [R["photos"], F.stat().st_size])
check("ولموديلٍ بقي له ملفان: المعروض منهما وحده", [
    x for x in R["photos"] if "/M7." in x] == ["model_images/M7.jpg"],
    R["photos"])
check("ولا ملفّ في مجلد الحساب بقي خارجها (عدا ما يُبنى وحده ومفتاح الهيئة)",
      not R["left"], R["left"])
print("── 2) من يأخذها")
check("جوالٌ لم يفتح اللوحة: مرفوض", R["قبل فتح اللوحة"][0] == 403,
      R["قبل فتح اللوحة"])
check("فتحُها مرةً يعلّمه", R["فتحها"] == [200, "1", True], R["فتحها"])
check("بلا تغييرٍ لا تُجهَّز النسخة ثانيةً", R["بلا تغييرٍ لا تُجهَّز ثانيةً"])
check("جزءٌ من نسخةٍ أخرى: مرفوض", R["part"] == 410, R["part"])
check("ولا يُطلب بباب الصور ملفٌّ غيرها", R["photo_out"] == [404] * 3,
      R["photo_out"])
check("اللوحة تفتح بلا رمز ولو كان للوحات رمز — ومن فتحها قبل ذلك يبقى",
      R["بلا رمز"] == ["1", 200, 200, 200, 403, None], R["بلا رمز"])
check("ولا قفل عليها في الرئيسية — إلا إن اختارها المدير",
      R["بلا قفلٍ في الرئيسية"] == [True, False] and R["وبعد اختيارها"],
      [R["بلا قفلٍ في الرئيسية"], R["وبعد اختيارها"]])
check("وإن قُفلت: الرمز يوقف من قبله حتى يُدخله",
      R["رمزٌ جديد يوقف من قبله"] == [403, "lock", None],
      R["رمزٌ جديد يوقف من قبله"])
check("وبعد الرمز تعود", R["بعد الرمز"] == [303, True]
      and R["فتحها بالرمز"] == ["1", 200], [R["بعد الرمز"],
                                            R["فتحها بالرمز"]])
check("حسابٌ موقوف من الإدارة: لا بيانات", R["موقوف"] == 403, R["موقوف"])
check("قاعدةٌ تالفة لا تُرسل — تبقى السابقة السليمة على الجوال",
      R["قاعدة تالفة"] == [503, "db"], R["قاعدة تالفة"])

print("── 3) جهازٌ جديد: يستعيد الملف كما نُزّل")
home = T / "home_new"
(home / "Downloads").mkdir(parents=True)
shutil.copy(F, home / "Downloads" / "TreeSoft_Backup_2026-01-01_1000.zip")
cut = T / "cut.zip"
cut.write_bytes(F.read_bytes()[:-3000])
flip = T / "flip.zip"
b = bytearray(F.read_bytes())
for k in range(20000, 20400):
    b[k] ^= 0xFF
flip.write_bytes(b)
# صورةٌ واحدة تلفت: الحسابات تُستعاد وتُذكر الصورة باسمها (5.12.124)
hurt = T / "DOC-20260101 (1).zip"        # وباسمٍ غيّره تطبيق المراسلة
b = bytearray(F.read_bytes())
with zipfile.ZipFile(F) as z:
    i = [x for x in z.infolist() if x.filename.endswith("inv7_wo3_ab.jpg")][0]
    at = i.header_offset + 30 + len(i.filename.encode("utf-8")) + 5000
for k in range(at, at + 300):
    b[k] ^= 0xFF
hurt.write_bytes(b)
# وفُكّ ضغطه (آيفون يفكّه بنقرة): يُختار مجلده
flat = T / "flat" / "TreeSoft_Backup_2026"
with zipfile.ZipFile(F) as z:
    z.extractall(flat)
    z.extractall(T / "flat2")
other = T / "other.zip"
with zipfile.ZipFile(other, "w") as z:
    z.writestr("a.txt", "x")
evil = T / "evil.zip"
with zipfile.ZipFile(F) as z, zipfile.ZipFile(evil, "w") as w:
    for n in z.namelist():
        w.writestr(n, z.read(n))
    w.writestr("TreeSoft_Mirror/../../../evil.txt", "x")
newer = T / "newer.zip"
with zipfile.ZipFile(F) as z, zipfile.ZipFile(newer, "w") as w:
    for n in z.namelist():
        d = z.read(n)
        if n.endswith(".mirror_state.json"):
            d = json.dumps(dict(json.loads(d), version="9.9.9")).encode()
        w.writestr(n, d)
jobs = {k: pc(f"pc_{k}", "--new-pc", "bad", v, wait=False) for k, v in
        (("cut", cut), ("flip", flip), ("other", other), ("hurt", hurt),
         ("flat", flat), ("flat2", T / "flat2" / "TreeSoft_Mirror"))}
g = pc("new", "--new-pc", "restore", F, home=home)
jobs2 = {k: pc(f"pc_{k}", "--new-pc", "bad", v, wait=False) for k, v in
         (("evil", evil), ("newer", newer))}
ui = pc("pc_ui", "--new-pc", "ui", F, home=home, wait=False)
check("شاشة الدخول تعرضه وحدها إن كان في «التنزيلات»",
      g and g[0]["offer"] == ["file", "empty", g[0]["offer"][2],
                              "الجهاز القديم"], g)
check("المقارنة: عدد القيود، والجهاز فارغ", g and g[0]["cmp"][:3] ==
      [N, True, ""], g)
check("ولا يُكمل النسخ على «فلاشةٍ» ليست فلاشة", g and not g[0]["cmp"][3], g)
check("ولا يبقى المجلد المؤقت بعد التحضير", g and not g[0]["temp"], g)
b_ = pc("new", "--new-pc", "boot", F, home=home)
check("رُكّبت عند فتح البرنامج", b_ and b_[-1] == {"ok": True, "res": True},
      b_)
D2 = dump(T / "new")
want = {k: v for k, v in D1.items() if f"/{A}/" in k}
diff = [k for k in want if D2.get(k) != want[k]]
check("كل جدولٍ مطابقٌ صفاً صفاً — والسنة المستقلة كذلك",
      set(want) == set(D2) and not diff and len(want) == 2, [
          list(D2), [(k, [t for t in want[k] if want[k][t] !=
                          (D2.get(k) or {}).get(t)]) for k in diff]])
nd = T / "new" / "data" / "tenants" / A
from PyQt5 import QtGui  # noqa: E402,F811
m1 = QtGui.QImage(str(nd / "model_images" / "م1.png"))
m2 = [p for p in (nd / "model_images").glob("M2.*")]
i2 = QtGui.QImage(str(m2[0])) if m2 else QtGui.QImage()
i3 = QtGui.QImage(str(nd / "invoice_photos" / "inv7_wo3_ab.jpg"))
o2 = [QtGui.QImage(str(p)) for p in
      (nd / "model_images" / "_original").glob("M2.*")]
check("وأصل الصورة المحسّنة معها", len(o2) == 1 and o2[0].width() == 1600,
      [x.width() for x in o2])
check("صور الموديلات تُفتح — والشفافة تبقى شفافة", not m1.isNull()
      and not i2.isNull() and i2.hasAlphaChannel()
      and i2.pixelColor(3, 3).alpha() < 20, [m2, i2.width()])
check("وصورة سطر الفاتورة باسمها في الدفتر", not i3.isNull()
      and i3.width() == 1600, i3.width())
check("ومستخدم الحساب يدخل ولو بلا إنترنت", "owner" in json.loads(
    (T / "new" / "data" / "auth_cache.json").read_text())["users"])
check("ورابط المدير على الحساب نفسه", (T / "new" / ".link_tenant")
      .read_text() == A)
txt = (T / "new" / "text.txt").read_text(encoding="utf-8")
check("ورسالةٌ تقول ما تمّ وما يلزم للهيئة", "✔ استُعيدت بياناتك كاملة" in txt
      and f"{N:,} قيداً" in txt and "فاتورة" in txt, txt)
check("وشكل الواجهة الذي اختاره", '"fluent": false' in (
    T / "new" / "ui_kit.json").read_text())
(T / "old").rename(T / "gone")           # الجهاز القديم لم يعد موجوداً
us = (pc("new", "--new-pc", "use", F, home=home) or [{}])[-1]
pg = us.get("pages") or [0, 1, 1]
check(f"البرنامج يعمل عليه: كل صفحةٍ من الرابط بأرقامها نفسها ({pg[0]})",
      pg[0] > 80 and not pg[1] and not pg[2], us)
check("الفاتورة المعلّقة والمسوّدة تُكمَلان — وصورة السطر معهما",
      us.get("held") == [[True, 1, True]] * 2, us)
check("ومسوّدة السنة الجديدة وتفضيلات العرض", us.get("year") ==
      "مسوّدة السنة الجديدة" and us.get("pref") == "gold", us)
nx = [int("".join(ch for ch in x if ch.isdigit()) or 0)
      for x in us.get("next") or ["0", "0"]]
check("ويُكمَل العمل برقمٍ بعد آخر رقم", nx[0] > 0 and nx[1] == nx[0] + 1, us)

print("── 4) ملفٌّ لا يصلح: لا يتغيّر شيء")
bad = {k: end(v) for k, v in {**jobs, **jobs2}.items()}
check("ملفٌّ لم يكتمل تنزيله", bad["cut"] == [{"none": True}, False],
      bad["cut"])
check("ملفٌّ تلف في الطريق: رسالةٌ واضحة", "ناقصٌ أو تالف" in str(
    bad["flip"][0].get("err")) and bad["flip"][1] is False, bad["flip"])
for k in ("hurt", "flat", "flat2"):
    pc(f"pc_{k}", "--new-pc", "boot", F)
ok_ = {k: dump(T / f"pc_{k}") for k in ("hurt", "flat", "flat2")}
txt = (T / "pc_hurt" / "text.txt").read_text(encoding="utf-8")
check("صورةٌ واحدة تالفة (والملف باسمٍ آخر): الحسابات كلها تعود وتُذكر الصورة",
      bad["hurt"] == [{"ok": True}, True] and ok_["hurt"] == want
      and "inv7_wo3_ab.jpg" in txt and "ملف النسخة" in txt
      and len(list((T / "pc_hurt").rglob("م1.png"))) == 1, [bad["hurt"], txt])
check("ملفٌّ فُكّ ضغطه: يُستعاد من مجلده كذلك", all(
    bad[k] == [{"ok": True}, True] and ok_[k] == want
    and len(list((T / f"pc_{k}").rglob("inv7_wo3_ab.jpg"))) == 1
    for k in ("flat", "flat2")), [bad["flat"], bad["flat2"]])
check("ملفٌّ ليس نسخة", bad["other"] == [{"none": True}, False], bad["other"])
check("ملفٌّ يكتب خارج مكانه: مرفوض", "ليس نسخة" in str(
    bad["evil"][0].get("err")) and not list(T.rglob("evil.txt")), bad["evil"])
check("نسخةٌ من إصدارٍ أحدث: يُطلب تثبيته أولاً", "9.9.9" in str(
    bad["newer"][0].get("err")), bad["newer"])
print("── 5) نافذة الاستعادة")
u = end(ui)
u = u[0] if u else {}
check("تجده في «التنزيلات» وحدها", any("📱 من رابط المدير" in x
                                        for x in u.get("found", [])), u)
check("واختياره بيده يجهّز زرّ الاستعادة بلا تكرارٍ في القائمة",
      u.get("ready") and u.get("n") == 2 and f"{N:,}" in u.get("info", ""),
      u)
check("وملفٌّ آخر: رسالةٌ واضحة", u.get("bad") is False
      and "رابط المدير" in "".join(u.get("said", [])), u)
check("والنافذة لا تتمدّد", u.get("fits"), u)
shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(OK)} ✔  {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
