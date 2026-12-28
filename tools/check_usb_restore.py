"""الاستعادة من الفلاشة والعمل بين جهازين وأكثر من فلاشة (5.12.87).

    python3 tools/check_usb_restore.py

كل «جهاز» هنا **عمليةٌ مستقلة** بمجلد بياناته ومستخدمه واسمه، و«الفلاشة»
مجلدٌ مشترك — والبرنامج نفسه يعمل في كلٍّ منها (قواعده وترقياته وقيوده):

1. الجهاز الأول: عملٌ على مصنعين وسنةٍ مستقلة وصور، ونسخٌ على الفلاشة.
2. جهازٌ جديد: استعادة ← مطابقةٌ تامة صفاً صفاً وصورةً صورة.
3. عملٌ على الثاني ونسخٌ إلى الفلاشة نفسها ← رجوعٌ إلى الأول: لا يكتب فوق
   العمل الأحدث، ويستعيده كاملاً، ثم يُكمل — وذهابٌ وإيابٌ ثانٍ.
4. الأعطال: نزع الفلاشة أثناء التحضير · قاعدة تالفة · مساحة · انقطاع
   الكهرباء في منتصف التركيب · ملفٌ مشغول · إصدارٌ أحدث · عملٌ على الجهازين.
5. أكثر من فلاشة: كلٌّ مستقلة، وإضافةٌ وإزالةٌ بلا حذف.
6. الواجهة: شاشة الدخول · نافذة الاستعادة · قائمة الفلاشات · الشريط السفلي.
"""
import json
import os
import pathlib
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# ══════════════════ «جهازٌ» في عمليةٍ مستقلة ══════════════════
if len(sys.argv) > 1 and sys.argv[1] == "--pc":
    os.chdir(ROOT)
    from services import usb_mirror as um
    from services import usb_restore as ur
    roots = json.loads(os.environ["PC_ROOTS"])
    um._drive_roots = lambda: [pathlib.Path(r) for r in roots
                               if pathlib.Path(r).is_dir()]
    um._label = lambda r: ""
    um.device_name = lambda: os.environ["PC_NAME"]
    # «البرنامج» المثبَّت على كل جهاز
    prog = pathlib.Path(os.environ["PC_PROG"])
    um.PROGRAM_DIR = str(prog)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from services import tenant_db

    BOOTED = []

    def boot():
        """إقلاع البرنامج: الخطّاف ثم خطوات التجهيز الحقيقية — مرةً واحدة
        في كل عملية، كالواقع (قواعد التشغيل السابق مغلقةٌ بخروجه)."""
        assert not BOOTED, "إقلاعان في عمليةٍ واحدة — استعمل RESTART"
        BOOTED.append(1)
        msgs = []
        ok = ur.at_boot(msgs.append)
        res = ur.take_result()
        if ok:
            import main
            from services import (health, maintenance, preload, storage)
            for m, f in ((health, "start_health_worker"), (preload, "start"),
                         (storage, "start_backup_worker"),
                         (maintenance, "start_worker")):
                setattr(m, f, lambda *a, **k: None)
            for _l, f in main.prepare_steps():
                f()
        return {"ok": ok, "result": res, "msgs": msgs}

    def work(tenant, tag, n, year=None, day=None):
        """عملٌ حقيقي في قاعدة المصنع: قيودٌ بمحرّك النظام وسجلّ التدقيق."""
        from database.database import close_thread_connection, db
        from services.audit import log_action
        tenant_db.set_active_tenant(tenant)
        tenant_db.set_active_year(year)
        close_thread_connection()
        import main
        for _l, f in main.prepare_steps()[:-1]:
            f()
        with db() as c:
            ids = [r[0] for r in c.execute(
                "SELECT id FROM accounts WHERE is_postable=1 AND"
                " code LIKE '1%' ORDER BY code LIMIT 2")]
            for i in range(n):
                c.execute(
                    "INSERT INTO journal_entries(doc_no, entry_date,"
                    " description, created_by) VALUES(?,?,?,?)",
                    (f"{tag}-{i}", day or "2026-12-20", f"{tag} قيد {i}",
                     "ali"))
                e = c.execute("SELECT last_insert_rowid()").fetchone()[0]
                c.execute("INSERT INTO journal_lines(entry_id, account_id,"
                          " cash_debit) VALUES(?,?,100)", (e, ids[0]))
                c.execute("INSERT INTO journal_lines(entry_id, account_id,"
                          " cash_credit) VALUES(?,?,100)", (e, ids[1]))
                log_action(c, "ali", "create", "journal_entries", e, tag)
        close_thread_connection()
        tenant_db.set_active_year(None)
        tenant_db.clear_active_tenant()
        close_thread_connection()

    def pick(root=None):
        srcs = ur.sources(local=False)
        s = next((x for x in srcs if root is None or x["root"] == root), None)
        return s

    def restore(root=None, snap=None, adopt=True, **kw):
        s = pick(root)
        x = s["snaps"][0] if snap is None else next(
            y for y in s["snaps"] if snap in (y["key"], y["kind"]))
        c = ur.compare(s, x)
        try:
            r = ur.prepare(s, x, adopt=adopt, **kw)
        except ur.RestoreError as e:
            return {"cmp": c, "error": str(e)}
        return {"cmp": c, "plan": {k: r[k] for k in
                ("copied", "same", "adopt", "stale", "dbs", "code")}}

    env = {"um": um, "ur": ur, "tenant_db": tenant_db, "boot": boot,
           "work": work, "pick": pick, "restore": restore, "os": os,
           "pathlib": pathlib, "json": json, "time": time, "shutil": shutil,
           "sqlite3": sqlite3, "was": json.loads(
               os.environ.get("PC_WAS") or "null"), "BASE": pathlib.Path(
               os.environ["JADEITE_DATA_DIR"]), "out": None}
    exec(compile(sys.stdin.read(), "<pc>", "exec"), env)
    try:
        from database.database import close_thread_connection as _cl
        _cl()
    except Exception:
        pass
    print("\n@@" + json.dumps(env["out"], ensure_ascii=False, default=str))
    sys.stdout.flush()
    os._exit(0)

T = pathlib.Path(tempfile.mkdtemp(prefix="usb_restore_"))
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)
    return cond


USB, USB2 = T / "usbE", T / "usbF"
USB.mkdir()
USB2.mkdir()
PROG = T / "Program"
(PROG / "_internal").mkdir(parents=True)
(PROG / "gold_erp.exe").write_bytes(b"MZ" + b"\0" * 3000)


class PC:
    """جهازٌ باسمه ومجلد بياناته — كل `run` تشغيلٌ جديد للبرنامج."""

    def __init__(self, name, usb=(USB,)):
        self.name, self.usb = name, list(usb)
        self.home = T / name
        self.base = self.home / "TreeSoft"
        self.base.mkdir(parents=True)

    def env(self):
        e = dict(os.environ, JADEITE_DATA_DIR=str(self.base),
                 APPDATA=str(self.home / "appdata"), HOME=str(self.home),
                 LOCALAPPDATA=str(self.home / "local"), PYTHONUTF8="1",
                 USERPROFILE=str(self.home),
                 PC_NAME=self.name, PC_PROG=str(PROG),
                 QT_QPA_PLATFORM="offscreen",
                 PC_ROOTS=json.dumps([str(u) for u in self.usb]))
        e.pop("GOLD_ERP_DATA_DIR", None)
        return e

    def start(self, code):
        p = subprocess.Popen(
            [sys.executable, __file__, "--pc"], env=self.env(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding="utf-8")
        p.stdin.write(code)
        p.stdin.close()
        return p

    @staticmethod
    def end(p):
        out = p.stdout.read()
        er = p.stderr.read()
        p.wait(timeout=240)
        if "\n@@" not in out:
            print("    ⚠", out[-600:], er[-1500:])
            return None
        return json.loads(out.rsplit("\n@@", 1)[1])

    def run(self, code):
        """`#RESTART`: خروجٌ ثم تشغيلٌ جديد، و`was` ما أخرجه السابق."""
        out = None
        try:
            for part in code.split("#RESTART\n"):
                os.environ["PC_WAS"] = json.dumps(out)
                out = self.end(self.start(part))
        finally:
            os.environ.pop("PC_WAS", None)
        return out


def dump(base):
    """كل صفٍّ في كل جدولٍ في كل قاعدة — للمطابقة التامة."""
    out = {}
    for p in sorted(pathlib.Path(base).glob("data/**/gold_erp.db")):
        con = sqlite3.connect(str(p))
        try:
            names = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name"
                " NOT LIKE 'sqlite_%' ORDER BY name")]
            out[p.relative_to(base).as_posix()] = {
                n: sorted(map(repr, con.execute(f'SELECT * FROM "{n}"')))
                for n in names}
        finally:
            con.close()
    return out


def docs(base, tenant="F1", year=None):
    p = pathlib.Path(base) / "data" / "tenants" / tenant
    if year:
        p = p / "years" / str(year)
    con = sqlite3.connect(str(p / "gold_erp.db"))
    try:
        return {r[0] for r in con.execute(
            "SELECT doc_no FROM journal_entries WHERE created_by='ali'")}
    finally:
        con.close()


def same_rows(a, b, skip=("audit_log",)):
    """الفروق بين تفريغين (سجلّ التدقيق يُستثنى حين يُقلع البرنامج بينهما)."""
    bad = []
    for db_ in sorted(set(a) | set(b)):
        ta, tb = a.get(db_), b.get(db_)
        if ta is None or tb is None:
            bad.append(db_)
            continue
        for t in sorted(set(ta) | set(tb)):
            if t not in skip and ta.get(t) != tb.get(t):
                bad.append(f"{db_}:{t}")
    return bad


def files_of(base):
    b = pathlib.Path(base)
    return {p.relative_to(b).as_posix(): p.read_bytes()
            for p in b.rglob("*") if p.is_file() and "_restore" not in p.parts
            and p.suffix in (".jpg", ".png")}


print("── 1) الجهاز الأول: عملٌ على مصنعين وسنةٍ مستقلة، ونسخٌ على الفلاشة")
A = PC("PC-FACTORY")
r = A.run(f"""
boot()
work("F1", "A1", 12)
work("F2", "B1", 5)
work("F1", "Y27", 4, year=2027, day="2027-01-02")
d = BASE / "data/tenants/F1"
(d / "model_images").mkdir(parents=True, exist_ok=True)
for i in range(6):
    (d / "model_images" / f"M{{i}}.jpg").write_bytes(bytes([255, 216, i]) * 4000)
(d / "fatoora").mkdir(exist_ok=True)
(d / "fatoora" / "egs_simulation.json").write_text('{{"k": "cert-A"}}')
(BASE / "data" / "auth_cache.json").write_text(json.dumps({{"users": {{
    "ali": {{"tenant_id": "F1", "password_hash": "h1", "cached_at": 100}}}}}}))
(BASE / "data" / "tenant.json").write_text('{{"tenant_id": "F1"}}')
(BASE / "data" / "device_id.txt").write_text("device-A")
(BASE / "data" / "admin_token.json").write_text('{{"token": "tok-A"}}')
(BASE / "branding").mkdir(exist_ok=True)
(BASE / "branding" / "logo_1.png").write_bytes(b"PNG" * 900)
(BASE / ".env").write_text("SUPABASE_URL=https://x\\nSUPABASE_SERVICE_KEY=sb_secret_TOP\\n")
ud = pathlib.Path(os.environ["APPDATA"]) / "JadeiteERP"
ud.mkdir(parents=True, exist_ok=True)
import app_config
pathlib.Path(str(app_config.USER_DIR)).mkdir(parents=True, exist_ok=True)
(pathlib.Path(str(app_config.USER_DIR)) / "cloud_public.env").write_text("SUPABASE_URL=https://x\\n")
um.configure({str(USB)!r}, factory="مصنع جاديت")
r = um.sync_once()
out = {{"sync": {{k: r[k] for k in ("dbs", "files", "program")}},
       "id": um.targets()[0]["id"], "state": um.status()["state"]}}
""")
check("النسخ اكتمل: قاعدتا المصنعين والسنة والصور والبرنامج",
      r and r["state"] == "ok" and r["sync"]["dbs"] >= 4
      and r["sync"]["files"] >= 9, r)
M = USB / "TreeSoft_Mirror"
check("على الفلاشة: لا مفتاح خدمة، ولا إعداد هذا الجهاز ولا تذكرة دخوله",
      "sb_secret" not in (M / "Data/.env").read_text()
      and not (M / "Data/usb_mirror.json").exists()
      and not (M / "Data/.resume_key").exists())
IDA = r["id"]

print("── 2) جهازٌ جديد: استعادةٌ كاملة كأنه الأول")
B = PC("PC-NEW")
r = B.run(f"""
b = boot()
(BASE / "data" / "device_id.txt").write_text("device-B")
off = ur.offer()
srcs = ur.sources()
x = restore({str(USB)!r})
out = {{"offer": off and off["why"], "n": len(srcs), "src": {{k: srcs[0][k] for k in
       ("kind", "factory", "pc", "version")}}, "r": x,
       "plan": (BASE / ".restore_plan.json").exists(),
       "untouched": not (BASE / "data/tenants/F1/gold_erp.db").exists()}}
""")
check("الجهاز الجديد يعرف الفلاشة وحده ويعرض الاستعادة", r
      and r["offer"] == "empty" and r["n"] == 1
      and r["src"]["factory"] == "مصنع جاديت"
      and r["src"]["pc"] == "PC-FACTORY", r)
check("المقارنة: جهازٌ جديد لا بيانات عليه، وفي النسخة 21 قيداً",
      r and r["r"]["cmp"]["empty"] and r["r"]["cmp"]["there"]["entries"] == 21
      and r["r"]["cmp"]["there"]["factories"] == 2, r and r["r"]["cmp"])
check("التحضير لا يمسّ بيانات الجهاز — والتركيب بعد إعادة التشغيل",
      r and "plan" in r["r"] and r["plan"] and r["untouched"], r)
usb_before = dump(M / "Data")
usb_files = {p: p.stat().st_mtime_ns for p in (M / "Data").rglob("*")
             if p.is_file()}
r = B.run("""
msgs = []
ok = ur.at_boot(msgs.append)          # التركيب وحده قبل أن يُفتح شيء
out = {"ok": ok, "msgs": msgs, "res": ur.take_result(),
       "again": ur.take_result(), "cfg": um.load_config(),
       "plan": (BASE / ".restore_plan.json").exists()}
""")
check("رُكّبت عند التشغيل ورسالتها تُقرأ مرةً واحدة", r and r["ok"]
      and r["res"]["ok"] and r["again"] is None and not r["plan"], r)
check("مطابقةٌ تامة: كل جدولٍ في كل قاعدة بكل صفوفه (بما فيها السجلّ)",
      same_rows(usb_before, {k: v for k, v in dump(B.base).items()
                             if k in usb_before}, skip=()) == [],
      same_rows(usb_before, dump(B.base), skip=())[:5])
check("والمصنعان والسنة المستقلة", docs(B.base) == docs(A.base)
      and docs(B.base, "F2") == docs(A.base, "F2")
      and docs(B.base, "F1", 2027) == {f"Y27-{i}" for i in range(4)})
check("كل الصور والشعار بايتاً بايتاً", files_of(B.base) == files_of(A.base)
      and len(files_of(B.base)) == 7, len(files_of(B.base)))
check("مفاتيح الفوترة وهوية المنشأة وذاكرة الدخول انتقلت",
      (B.base / "data/tenants/F1/fatoora/egs_simulation.json").read_text()
      == '{"k": "cert-A"}'
      and "F1" in (B.base / "data/tenant.json").read_text()
      and "h1" in (B.base / "data/auth_cache.json").read_text())
check("وما يخصّ الجهاز بقي له: رمزه، ولا رمز إدارةٍ من الجهاز الأول",
      (B.base / "data/device_id.txt").read_text() == "device-B"
      and not (B.base / "data/admin_token.json").exists())
check("إعداد الاتصال العام وُضع في مجلد المستخدم",
      list((B.home).rglob("cloud_public.env")) != [])
check("الاستعادة لم تكتب على بيانات الفلاشة شيئاً", usb_files == {
    p: p.stat().st_mtime_ns for p in (M / "Data").rglob("*") if p.is_file()})

print("── 3) عملٌ على الثاني ← الفلاشة ← رجوعٌ إلى الأول")
r = B.run("""
b = boot()
time.sleep(1.1)
work("F1", "B-NEW", 9)
c = sqlite3.connect(str(BASE / "data/tenants/F1/gold_erp.db"))
c.execute("UPDATE journal_entries SET description='عُدّل على الثاني' WHERE doc_no='A1-3'")
c.execute("UPDATE journal_entries SET is_deleted=1 WHERE doc_no='A1-4'")
c.commit(); c.close()
(BASE / "data/tenants/F1/model_images/NEW.jpg").write_bytes(b"new-photo" * 500)
s = um.sync_once()
out = {"s": {k: s.get(k) for k in ("dbs", "files", "error", "skipped")},
       "t": um.targets(), "st": um.status()["state"], "why": um.status()["msg"]}
""")
mk = json.loads((M / "mirror.json").read_text(encoding="utf-8"))
check("الثاني أكمل على الفلاشة نفسها باسمه (هويةٌ جديدة، والأولى محفوظة)",
      r and r["st"] == "ok" and mk["id"] == r["t"][0]["id"] != IDA
      and IDA in mk["prev"] and mk["pc"] == "PC-NEW"
      and "adopt" not in r["t"][0], (r, mk))
check("ونُسخ ما تغيّر وحده لا الصور كلها", r and r["s"]["files"] <= 6, r)
check("ما كان على الفلاشة قبله محفوظٌ في History",
      any(d.name.startswith("handover_") for d in (M / "History").iterdir()))
b_dump, b_files = dump(B.base), files_of(B.base)
r = A.run(f"""
b = boot()
work("F1", "SEEN", 0)
before = (pathlib.Path({str(M)!r}) / "Data/data/tenants/F1/gold_erp.db").read_bytes()
res = um._guarded(um.targets()[0])
after = (pathlib.Path({str(M)!r}) / "Data/data/tenants/F1/gold_erp.db").read_bytes()
off = ur.offer()
out = {{"res": res, "same": before == after, "d": um.describe(),
       "short": um.short_forms("bad"),
       "taken": um.status()["taken"], "offer": off and off["why"],
       "now": um.sync_now(5.0)}}
""")
check("الأول لا يكتب فوق العمل الأحدث — ولو أُغلق البرنامج أو ضُغط «انسخ»",
      r and r["same"] and "جهاز آخر" in r["res"]["error"] and r["taken"]
      and "PC-NEW" in r["res"]["error"] and r["now"].get("error"), r)
check("ويقول ذلك ويعرض الاستعادة", r and r["offer"] == "newer"
      and "استعده" in r["d"][0] and r["d"][1] == "bad", r)
r = A.run(f"""
x = restore({str(USB)!r})
b = boot()
out = {{"x": x, "b": b, "pics": len(list((BASE / "data/tenants/F1/model_images").iterdir()))}}
""")
check("الأول: كل ما عليه موجودٌ في النسخة (لا تحذير)",
      r and r["x"]["cmp"]["only_here"] == 0 and r["x"]["cmp"]["newer"]
      and not r["x"]["cmp"]["empty"], r and r["x"])
check("ونُسخ ما اختلف وحده: الصور القديمة لم تُنسخ ثانيةً",
      r and r["x"]["plan"]["same"] >= 6, r and r["x"].get("plan"))
check("العمل كله على الأول: الجديد والتعديل والحذف والصورة الجديدة",
      same_rows(b_dump, dump(A.base)) == [] and files_of(A.base) == b_files
      and docs(A.base) >= {f"B-NEW-{i}" for i in range(9)},
      same_rows(b_dump, dump(A.base))[:6])
check("مفاتيح الأول (.env) ورمزه باقية كما هي",
      "sb_secret_TOP" in (A.base / ".env").read_text()
      and (A.base / "data/device_id.txt").read_text() == "device-A"
      and "tok-A" in (A.base / "data/admin_token.json").read_text())
olds = [d for d in (A.base / "_restore").iterdir() if (d / "old").is_dir()]
check("بيانات الأول قبل الاستعادة محفوظةٌ جانباً", len(olds) == 1
      and not (docs(olds[0] / "old") & {"B-NEW-0"})
      and docs(olds[0] / "old") >= {"A1-0"}, olds)
r = A.run("""
b = boot()
work("F1", "A2", 3)
s = um.sync_once()
out = {"st": um.status()["state"], "id": um.targets()[0]["id"], "n": len(um.targets())}
""")
check("ثم يُكمل الأول العمل والنسخ على الفلاشة نفسها", r and r["st"] == "ok"
      and r["n"] == 1 and docs(M / "Data") >= {"A2-0", "B-NEW-8", "A1-0"}, r)
r = B.run(f"""
b = boot()
e = um._guarded(um.targets()[0])
x = restore({str(USB)!r})
out = {{"e": e, "x": x}}
#RESTART
b = boot()
work("F1", "B3", 2)
s = um.sync_once()
out = dict(was, st=um.status()["state"])
""")
check("ذهابٌ ثانٍ: الثاني يستعيد عمل الأول ويُكمل", r and r["e"].get("error")
      and r["x"]["cmp"]["only_here"] == 0 and r["st"] == "ok"
      and docs(B.base) >= {"A2-2", "B3-1", "B-NEW-0"}, r)
r = A.run(f"""
x = restore({str(USB)!r})
b = boot()
s = um.sync_once()
out = {{"x": x, "st": um.status()["state"]}}
""")
check("وإيابٌ ثانٍ: الجهازان متطابقان", r and r["st"] == "ok"
      and docs(A.base) == docs(B.base)
      and same_rows(dump(A.base), dump(B.base)) == [], r)

print("── 4) عملٌ على الجهازين معاً: تحذيرٌ صريح ولا يضيع شيء")
r = B.run("""
boot()
work("F1", "ONLY-B", 4)
e = um._guarded(um.targets()[0])
s = ur.sources(local=False)[0]
c = ur.compare(s, s["snaps"][0])
out = {"only": c["only_here"], "e": e}
""")
check("على الجهاز 4 عملياتٍ ليست في النسخة: تُعدّ بدقة", r and r["only"] == 4, r)
r = B.run("""
x = restore()
b = boot()
loc = ur._local_source()
s = loc["snaps"][0]
has = [q["title"] for q in loc["snaps"]]
p = ur.prepare(loc, s)
out = {"b": b, "has": has, "adopt": p["adopt"]}
#RESTART
b2 = boot()
g = um._guarded(um.targets()[0])
s = ur.sources(local=False)[0]
out = dict(was, b2=b2, g=g, t=um.targets(),
           only=ur.compare(s, s["snaps"][0])["only_here"])
""")
check("استعادة ثم تراجعٌ عنها من القائمة نفسها: يعود ما كان على الجهاز",
      r and r["b2"]["result"]["ok"] and docs(B.base) >= {"ONLY-B-0", "ONLY-B-3"}
      and not r["adopt"], r)
check("وبعد التراجع: الفلاشة لصاحبها كما كانت — لا يُكتب فوق عمله",
      r and r["g"].get("error") and r["only"] == 4
      and not any(t.get("adopt") for t in r["t"])
      and "ONLY-B-0" not in docs(M / "Data"), r)
r = B.run("""
boot()
a = um.resume_after_use_elsewhere()
um.sync_once()
out = {"a": a, "mk": um._read_marker(um.locate(um.targets()[0])[0])}
""")
r2 = A.run("""
boot()
e = um._guarded(um.targets()[0])
s = ur.sources(local=False)[0]
c = ur.compare(s, s["snaps"][0])
out = {"e": e, "only": c["only_here"], "k": [x["kind"] for x in s["snaps"]]}
""")
check("«استئناف» من الثاني: الأول يُنبَّه، ولا يُقال له «كل عملك في النسخة»",
      r and r2 and r["mk"]["last"] == {} and r2["e"].get("error")
      and r2["only"] == 0 and "other" in r2["k"], (r, r2))

print("── 5) الأعطال: لا يتغيّر شيء ولا يضيع شيء")
C = PC("PC-3")
C.run("boot(); work('F1', 'C', 3); out = 1")
c0 = dump(C.base)
cut = """
real = um.shutil.copyfileobj
n = [0]
def bad(fi, fo, k=0):
    n[0] += 1
    if n[0] > 2:
        raise OSError(5, "device removed")
    return real(fi, fo, k or 65536)
um.shutil.copyfileobj = bad
x = restore()
um.shutil.copyfileobj = real
import collections
real_du = um.shutil.disk_usage
ur.shutil.disk_usage = lambda p: real_du(p)._replace(free=150 * 1024 * 1024)
y = restore()
ur.shutil.disk_usage = real_du
import config
v = config.APP_VERSION
config.APP_VERSION = "5.0.0"
z = restore()
config.APP_VERSION = v
def stop(p, t):
    if p > 0.2:
        raise ur.RestoreError("أُلغيت")
w = restore(on_progress=stop)
out = {"x": x, "y": y, "z": z, "w": w, "left": [str(d) for d in (BASE/"_restore").glob("*")],
       "plan": (BASE / ".restore_plan.json").exists()}
"""
r = C.run(cut)
check("نُزعت الفلاشة أثناء التحضير: رسالةٌ واضحة ولا تغيير",
      r and "انقطعت" in r["x"].get("error", ""), r and r["x"].get("error"))
check("المساحة لا تكفي: يُقال قبل أي نسخ", r and "المساحة" in
      r["y"].get("error", ""), r and r["y"])
check("نسخةٌ من إصدارٍ أحدث: يطلب تحديث البرنامج أولاً", r and "إصدارٍ أحدث"
      in r["z"].get("error", "") and r["z"]["cmp"]["version"], r and r["z"])
check("إلغاء المستخدم، ولا بقايا ولا خطة معلّقة", r and "أُلغيت" in
      r["w"].get("error", "") and not r["left"] and not r["plan"], r)
check("وبيانات الجهاز كما هي تماماً", same_rows(c0, dump(C.base), ()) == [])
good = (M / "Data/data/tenants/F1/gold_erp.db").read_bytes()
(M / "Data/data/tenants/F1/gold_erp.db").write_bytes(
    good[:8192] + b"\xff" * 40000 + good[48192:])
r = C.run("""
s = pick()
x = restore()
d = restore(snap="day")
out = {"x": x, "d": d, "days": [k["kind"] for k in s["snaps"]]}
ur.cancel()
""")
check("قاعدةٌ تالفة على الفلاشة: تُرفض ويُقترح نسخة يومٍ سابق — وهي تعمل",
      r and ("تالفة" in r["x"].get("error", "") or "الفحص" in
             r["x"].get("error", "")) and "plan" in r["d"]
      and "سابق" in r["x"]["error"], r)
(M / "Data/data/tenants/F1/gold_erp.db").write_bytes(good)

# ── 5.12.120: نُزعت الفلاشة لحظة الكتابة فتضرّر ما عليها
HURT = """
import builtins
_open = builtins.open
def hurt(p, mode="r", *a, **k):
    if "M3.jpg" in str(p) and "TreeSoft_Mirror" in str(p) and "r" in mode:
        raise OSError(22, "The file or directory is corrupted and unreadable")
    return _open(p, mode, *a, **k)
builtins.open = hurt
"""
r = C.run(HURT + """
x = restore()
plan = json.loads((BASE / ".restore_plan.json").read_text("utf-8"))
out = {"x": x, "lost": plan["lost"], "in": [i for i in plan["items"] if "M3" in i],
       "say": ur.result_text(dict(plan, ok=True))}
ur.cancel()
""")
check("صورةٌ تالفة على الفلاشة لا توقف الاستعادة — وتُسمّى", r and "plan" in r["x"]
      and len(r["lost"]) == 1 and not r["in"] and "M3.jpg" in r["say"]
      and "كاملة" not in r["say"], r)
f1 = M / "Data/data/tenants/F1/gold_erp.db"
half = pathlib.Path(str(f1) + ".mirror-tmp")
os.replace(f1, half)                    # كُتبت كاملةً ونُزعت قبل تسميتها
r = C.run("""
x = restore()
plan = json.loads((BASE / ".restore_plan.json").read_text("utf-8"))
out = {"x": x, "f1": "data/tenants/F1/gold_erp.db" in plan["dbs"], "lost": plan["lost"]}
ur.cancel()
""")
check("ملف حسابٍ كُتب كاملاً ونُزعت الفلاشة قبل تسميته: يُستعاد", r
      and "plan" in r["x"] and r["f1"] and not r["lost"], r)
half.write_bytes(good[:len(good) // 3])
r = C.run("""
x = restore()
d = restore(snap="day")
out = {"x": x, "d": d}
ur.cancel()
""")
check("ملف حسابٍ اختفى: لا يُقال «تمّت» بدونه — يُسمّى اليوم الذي يعيده", r
      and "F1" in r["x"].get("error", "") and "نسخة يوم" in r["x"]["error"]
      and "plan" in r["d"], r)
half.unlink()
keep = {p: p.read_bytes() for p in (M / "Data").rglob("gold_erp.db")}
f1.write_bytes(good)
keep[f1] = good
for p in keep:
    p.unlink()
N9 = PC("PC-9")
r = N9.run("""
boot()
o = ur.offer()
d = restore(snap="day")
out = {"why": o and o["why"], "d": d}
ur.cancel()
""")
check("«آخر نسخة» كلها ضاعت: شاشة الدخول تعرض نسخ الأيام — وتعمل", r
      and r["why"] == "empty" and "plan" in r["d"], r)
for p, b in keep.items():
    p.write_bytes(b)

crash = """
import os as _o
real = ur._move
n = [0]
def die(a, b, tries=12):
    n[0] += 1
    if n[0] == 5:
        _o._exit(9)                   # انقطاع الكهرباء في منتصف التركيب
    return real(a, b, tries)
x = restore()
ur._move = die
ur.at_boot(lambda m: None)
"""
p = C.start(crash)
p.stdout.read()
p.wait()
check("انقطعت الكهرباء في منتصف التركيب", p.returncode == 9
      and (C.base / ".restore_plan.json").exists(), p.returncode)
r = C.run("b = boot(); out = b")
check("التشغيل التالي يُكمله وحده: البيانات كاملة", r and r["result"]
      and r["result"]["ok"] and docs(C.base) == docs(M / "Data")
      and same_rows({k: v for k, v in dump(M / "Data").items()},
                    {k: v for k, v in dump(C.base).items()}) == [], r)
kept = [d / "old" for d in (C.base / "_restore").iterdir()]
check("وبيانات الجهاز السابقة محفوظةٌ كاملة رغم الانقطاع",
      any(docs(k) == {"C-0", "C-1", "C-2"} for k in kept), kept)

D = PC("PC-4")
D.run("boot(); work('F1', 'D', 2); out = 1")
d0 = dump(D.base)
r = D.run("""
x = restore()
real = ur.os.replace
def busy(a, b):
    p = pathlib.Path(a)
    if p.name == "gold_erp.db" and p.parent.name == "F1" and "_restore" not in p.parts:
        raise PermissionError(13, "in use")
    return real(a, b)
ur.os.replace = busy
ur.time.sleep = lambda s: None
b = {"ok": ur.at_boot(lambda m: None), "result": ur.take_result()}
ur.os.replace = real
out = {"b": b, "text": ur.result_text(b["result"]),
       "plan": (BASE / ".restore_plan.json").exists()}
""")
check("ملفٌ مشغول عند التركيب: يعود كل شيء كما كان ويُقال ذلك",
      r and r["b"]["ok"] and r["b"]["result"]["ok"] is False
      and "لم تتغيّر" in r["text"] and not r["plan"]
      and same_rows(d0, dump(D.base), ()) == [], r)

r = D.run("""
x = restore()
real = ur.os.replace
def stuck(a, b):
    p = pathlib.Path(b)
    if p.name == "gold_erp.db" and p.parent.name == "F1" and "_restore" not in p.parts:
        raise PermissionError(13, "in use")
    return real(a, b)
ur.os.replace = stuck
ur.time.sleep = lambda s: None
msgs = []
ok = ur.at_boot(msgs.append)
out = {"ok": ok, "msgs": msgs, "plan": (BASE / ".restore_plan.json").exists()}
""")
check("تعذّر التركيب والتراجع معاً: لا يُفتح البرنامج على بياناتٍ ناقصة",
      r and r["ok"] is False and r["plan"] and any("أعد تشغيل" in m
                                                   for m in r["msgs"]), r)
r = D.run("out = boot()")
check("ويكتمل وحده في التشغيل التالي", r and r["result"]["ok"]
      and docs(D.base) == docs(M / "Data"), r)

print("── 6) عملٌ أُدخل والبرنامج مفتوحٌ من الفلاشة نفسها (‎-wal)")
con = sqlite3.connect(str(M / "Data/data/tenants/F1/gold_erp.db"))
con.execute("PRAGMA journal_mode=WAL")
con.execute("INSERT INTO journal_entries(doc_no, entry_date, description,"
            " created_by) VALUES('ON-FLASH','2026-12-22','x','ali')")
con.commit()
(M / "OPENED_FROM_FLASH.txt").write_text("OTHER 22/12", encoding="utf-8")
wal = M / "Data/data/tenants/F1/gold_erp.db-wal"
check("(تمهيد) آخر إدخالٍ ما زال في ملف -wal", wal.exists()
      and wal.stat().st_size > 0)
hold = {p.name: p.read_bytes() for p in wal.parent.glob("gold_erp.db*")}
con.close()
for n, b in hold.items():
    (wal.parent / n).write_bytes(b)
r = A.run(f"""
off = ur.offer()
x = restore({str(USB)!r})
b = boot()
s = um._guarded(um.targets()[0])
out = {{"off": off and off["why"], "x": x, "b": b, "s": s,
       "st": um.status()["state"]}}
""")
check("استعادةٌ تشمل ما أُدخل على الفلاشة حتى آخر عملية", r
      and r["off"] == "newer" and "ON-FLASH" in docs(A.base), r)
check("ثم تعود الفلاشة إلى النسخ العادي (لا -wal ولا علامة فتح)",
      r and r["st"] == "ok" and not wal.exists()
      and not (M / "OPENED_FROM_FLASH.txt").exists()
      and "ON-FLASH" in docs(M / "Data"), r)

print("── 7) أكثر من فلاشة")
A.usb = [USB, USB2]
r = A.run(f"""
boot()
um.add_target({str(USB2)!r}, factory="مصنع جاديت")
work("F1", "TWO", 2)
s = um.sync_once()
out = {{"n": len(um.targets()), "s": {{k: s[k] for k in ("done", "count", "missing")}},
       "d": um.describe(), "short": um.short_forms("ok"), "cfg": um.load_config()}}
""")
M2 = USB2 / "TreeSoft_Mirror"
check("فلاشتان معاً: كلتاهما كاملة", r and r["n"] == 2 and r["s"]["done"] == 2
      and docs(M / "Data") == docs(M2 / "Data") == docs(A.base)
      and "2/2" in r["d"][0] and r["d"][1] == "ok", r)
check("الإعداد يبقى مقروءاً للإصدار الأقدم (الأولى في أعلاه)",
      r and r["cfg"]["id"] == r["cfg"]["targets"][0]["id"]
      and r["cfg"]["root"] == str(USB), r and r["cfg"])
os.replace(USB, T / "away")
r = A.run("""
boot()
work("F1", "ONE", 2)
w = um.start_worker()
um.CHECK_EVERY = 0.3
end = time.time() + 20
while time.time() < end and um.status().get("good") != 1:
    time.sleep(0.2)
st1, d1 = um.status(), um.describe()
os.replace(os.environ["PC_AWAY"], os.environ["PC_BACK"])
end = time.time() + 25
while time.time() < end and um.status().get("good") != 2:
    time.sleep(0.2)
um.stop_worker(); w.join(8)
s = um.sync_now(5.0)
out = {"d1": d1, "good": st1.get("good"), "d2": um.describe(),
       "s": {k: s.get(k) for k in ("done", "count", "error")}}
""") if not os.environ.update(PC_AWAY=str(T / "away"), PC_BACK=str(USB)) \
    else None
check("إحداهما غير موصولة: الأخرى تُنسخ والحال «1/2»", r and r["good"] == 1
      and "1/2" in r["d1"][0] and r["d1"][1] == "warn", r)
check("ثم وُصلت فلحقت وحدها بالخيط الخلفي", r and "2/2" in r["d2"][0]
      and docs(M / "Data") == docs(M2 / "Data") >= {"ONE-0", "TWO-0"}, r)
r = A.run(f"""
t = um.targets()[1]
um.remove_target(t["id"])
n = len(um.targets())
work("F1", "THREE", 1)
um.sync_once()
kept = pathlib.Path({str(M2)!r}, "Data/data/tenants/F1/gold_erp.db").exists()
re = um.add_target({str(USB2)!r})
s = um.sync_once()
out = {{"n": n, "kept": kept, "moved": re["moved"], "same": re["id"] == t["id"],
       "done": s["done"], "d": um.describe()}}
""")
check("الإزالة من القائمة لا تحذف شيئاً — والإعادة تُكمل على نسختها",
      r and r["n"] == 1 and r["kept"] and not r["moved"] and r["same"]
      and r["done"] == 2 and "THREE-0" in docs(M2 / "Data"), r)
r = A.run(f"""
real = um.shutil.disk_usage
um.shutil.disk_usage = lambda p: (real(p)._replace(free=10*1024*1024)
                                  if {str(USB)!r} in str(p) else real(p))
work("F1", "FULL", 1)
s = um.sync_once()
um.shutil.disk_usage = real
out = {{"err": s.get("error"), "done": s["done"], "d": um.describe()}}
""")
check("إحداهما ممتلئة: يُقال أيّها، والأخرى تُنسخ", r and "ممتلئة" in
      (r["err"] or "") and r["done"] == 1 and "FULL-0" in docs(M2 / "Data")
      and "FULL-0" not in docs(M / "Data") and r["d"][1] == "bad", r)

print("── 8) نسخةٌ لم يُطلب إكمالها، ومجلدٌ يختاره المستخدم")
USB3 = T / "usbH"
shutil.copytree(USB2, USB3)
E = PC("PC-5", usb=[USB3])
r = E.run(f"""
boot()
x = restore({str(USB3)!r}, adopt=False)
#RESTART
b = boot()
none = um.targets()
off = ur.offer()
r = um.add_target({str(USB3)!r})
um.sync_once()
out = {{"t": none, "lineage": um.load_config().get("lineage"), "moved": r["moved"],
       "st": um.status()["state"], "off": off}}
""")
check("بلا «يُكمل هذا الجهاز»: الفلاشة تبقى لصاحبها", r and r["t"] == [], r)
check("ثم فعّلها لاحقاً: يُكمل عليها بلا نسخةٍ ثانية", r and r["st"] == "ok"
      and not r["moved"], r)
copy = T / "my copy"
shutil.copytree(M / "Data", copy / "Data")
r = PC("PC-6", usb=[]).run(f"""
import pathlib as pl
boot()
a = ur.resolve({str(USB)!r}); b = ur.resolve({str(M)!r})
c = ur.resolve({str(M / 'Data' / 'data')!r}); d = ur.resolve({str(copy)!r})
e = ur.resolve({str(copy / 'Data')!r}); f = ur.resolve({str(T)!r})
g = ur.resolve(sorted(pl.Path({str(M / 'History')!r}).glob('20*'))[0])
x = ur.prepare(d, d["snaps"][0])
out = {{"k": [z and z["kind"] for z in (a, b, c, d, e, f, g)], "pick": g.get("pick"),
       "adopt": x["adopt"]}}
#RESTART
out = dict(was, ok=boot()["result"]["ok"])
""")
check("اختيار المجلد بأي صورة: القرص، TreeSoft_Mirror، data، مجلدٌ منسوخ، يوم",
      r and r["k"] == ["mirror", "mirror", "mirror", "folder", "folder", None,
                       "mirror"] and r["pick"] and r["ok"]
      and not r["adopt"], r)

print("── 9) إصدارٌ أقدم من البرنامج على الجهاز الأول")
r = subprocess.run(["git", "show", "d101656:services/usb_mirror.py"],
                   cwd=str(ROOT), capture_output=True)
if r.returncode == 0:
    old = T / "old_um.py"
    old.write_bytes(r.stdout)
    F, U3 = PC("PC-OLD"), T / "usbG"
    U3.mkdir()
    F.usb = [U3]
    F.run(f"""
boot(); work("F1", "OLD", 3)
um.configure({str(U3)!r}); um.sync_once(); out = 1""")
    G = PC("PC-MID", usb=[U3])
    G.run("""
boot(); restore()
#RESTART
boot(); work("F1", "MID", 3); um.sync_once(); out = 1""")
    r = F.run(f"""
import importlib.util
sp = importlib.util.spec_from_file_location("old_um", {str(old)!r})
o = importlib.util.module_from_spec(sp); sp.loader.exec_module(o)
o._drive_roots = um._drive_roots; o.PROGRAM_DIR = um.PROGRAM_DIR
out = o.sync_once()""")
    check("حتى الإصدار السابق لا يكتب فوق عمل الجهاز الآخر",
          r == {"skipped": "missing"}
          and "MID-0" in docs(U3 / "TreeSoft_Mirror/Data"), r)
else:
    print("  · (لا تاريخ git هنا — يُتخطّى)")

print("── 10) البرنامج نفسه (main.py) يركّبها أول تشغيله")
H = PC("PC-MAIN")
H.run("boot(); restore(); out = 1")
log = open(T / "main.log", "wb")
p = subprocess.Popen([sys.executable, str(ROOT / "main.py")], env=H.env(),
                     cwd=str(ROOT), stdout=log, stderr=log)
end = time.time() + 45
while time.time() < end and p.poll() is None \
        and (H.base / ".restore_plan.json").exists():
    time.sleep(0.2)
time.sleep(1.0)
alive = p.poll() is None
p.kill()
p.wait()
log.close()
check("التشغيل العادي للبرنامج يركّب البيانات ويفتح شاشة الدخول",
      alive and not (H.base / ".restore_plan.json").exists()
      and docs(H.base) == docs(M / "Data"),
      (alive, (T / "main.log").read_text("utf-8", "replace")[-600:]))

print("── 11) الواجهة")
r = A.run("""
from PyQt5 import QtCore, QtWidgets
app = QtWidgets.QApplication([])
boot()
import ui.usb_restore_dialog as urd, ui.usb_mirror_dialog as umd
import ui.gate_window as gw
MSG = []
def pump(cond, sec=20):
    end = time.time() + sec
    while time.time() < end and not cond():
        app.processEvents(); time.sleep(0.01)
    return cond()
for m in (urd, umd):
    m.err = lambda *a, **k: MSG.append(("err", a[1]))
urd.ask = lambda *a, **k: MSG.append(("ask", a[1])) or True
umd.ask = lambda *a, **k: MSG.append(("ask", a[1])) or True
umd.info = lambda *a, **k: MSG.append(("info", a[1]))
umd.warn = lambda *a, **k: MSG.append(("warn", a[1]))
umd.run_bg = lambda fn, **k: (True, fn(), None)
um.sync_once()
d = umd.UsbMirrorDialog(None, factory="م")
rows = d.table.rowCount()
state = d.state.text()
vis = [not b.isHidden() for b in (d.btn_now, d.btn_change, d.btn_toggle,
       d.btn_remove, d.btn_restore, d.table)]
d.table.setCurrentCell(1, 0); d.toggle()
paused = [t.get("enabled") for t in um.targets()]
d.table.setCurrentCell(1, 0); d.toggle(); um.stop_worker()
d.copy_now(); now = MSG[-1]
d.close()
GONE = []
work("F1", "UI", 2)
q = urd.UsbRestoreDialog(None, relaunch=lambda: GONE.append(1))
pump(lambda: q.cmp is not None)
srcs = [q.box.itemText(i) for i in range(q.box.count())]
html, go = q.info.text(), q.btn_go.isEnabled()
q.restore()
busy = q.busy
q.reject(); still = q.isHidden() is not None and q.busy
pump(lambda: bool(GONE))
plan = (BASE / ".restore_plan.json").exists()
ur.cancel()
g = gw.GateWindow(); g._ready = True; g._ensure_card(); g._phase = "show"
OPEN = []
urd.open_dialog = lambda parent=None, relaunch=None, prefer=None: OPEN.append((relaunch is urd.gate_relaunch, prefer))
txt0 = g.restore_btn.text()
first = ur.sources()[0]["root"]
g._offered(dict(ur.sources()[0], why="newer"))
txt1, hot = g.restore_btn.text(), g.restore_btn.property("hot")
g.restore_btn.click()
foc = int(g.restore_btn.focusPolicy())
g._busy = True; g.restore_btn.click(); g._busy = False
out = dict(rows=rows, state=state, vis=vis, paused=paused, now=now, srcs=srcs,
  html=html, go=go, busy=busy, still=still, gone=len(GONE), plan=plan,
  asked=[m for m in MSG if m[0] == "ask"][-1][1], txt0=txt0, txt1=txt1, hot=hot,
  open=OPEN == [(True, first)], foc=foc, errs=[m for m in MSG if m[0] == "err"])
""")
check("نافذة الفلاشات: القائمة بفلاشتين وأزرارها كلها", r and r["rows"] == 2
      and all(r["vis"]) and "2/2" in r["state"], r)
check("إيقاف واحدةٍ لا يوقف الأخرى، و«انسخ الآن» للكل", r
      and r["paused"] == [True, False] and r["now"][0] == "info"
      and "(2)" in r["now"][1], r)
check("نافذة الاستعادة: المصادر والمقارنة، والعمليتان اللتان ليستا فيها",
      r and len(r["srcs"]) == 3 and r["go"]
      and "2 عمليةً ليست في النسخة" in r["html"], r and (r["srcs"], r["html"]))
check("السؤال يقول ما سيجري بالضبط", r and "لن تظهر بعد الاستعادة" in r["asked"]
      and "تُحفظ جانباً" in r["asked"], r and r["asked"])
check("التحضير في الخلفية ولا تُغلق النافذة أثناءه، ثم يُعاد الفتح",
      r and r["busy"] and r["still"] and r["gone"] == 1 and r["plan"]
      and not r["errs"], r)
check("شاشة الدخول: زر الاستعادة، ويُضيء حين توجد نسخةٌ أحدث",
      r and "استعادة من فلاشة" in r["txt0"] and "أحدث" in r["txt1"]
      and r["hot"] == "yes" and r["open"]
      and r["foc"] == 0, r)

r = A.run("""
from PyQt5 import QtCore, QtWidgets
app = QtWidgets.QApplication([])
boot()
from ui import styles
styles.apply(app)
from ui.widgets.status_strip import StatusStrip, set_forms, PAD, SEP
s = StatusStrip(); s.setObjectName("statusStrip")
def lab(n, forms, end=False):
    w = QtWidgets.QLabel(""); w.setObjectName("statusItem"); s.add(n, w, end=end)
    set_forms(w, forms); return w
W = {"user": lab("user", ["👤 عبدالرحمن بن محمد المدير العام للمصنع"]),
     "factory": lab("factory", ["🏭 مصنع جاديت للذهب والمجوهرات والأحجار الكريمة"]),
     "update": lab("update", ["⬆ تحديث جديد 5.12.99", "⬆ تحديث جديد", "⬆"]),
     "usb": lab("usb", ["🛡 الفلاشة: عملٌ أحدث من جهاز آخر — استعده", "🛡 عملٌ أحدث ✕", "🛡 ✕"]),
     "zatca": lab("zatca", ["🧾 مربوط — وتوجد فواتير مرفوضة من الهيئة", "🧾 الهيئة ✕", "🧾 ✕"]),
     "audit": lab("audit", ["🩺 الحسابات سليمة · 2 تنبيه", "🩺 الحسابات ✓", "🩺 ✓"]),
     "hint": lab("hint", ["Ctrl+K بحث · F5 تحديث · F1 الاختصارات"], True),
     "version": lab("version", ["الإصدار 5.12.87", "5.12.87"], True),
     "clock": lab("clock", ["🕒 الثلاثاء 22-12-2026 · 10:32", "🕒 22-12 · 10:32", "10:32"], True)}
s.set_steps([("hint","hide"),("version",1),("audit",1),("zatca",1),("clock",1),
  ("update",1),("usb",1),("version","hide"),("audit",2),("zatca",2),("update",2),("clock",2),("usb",2)])
s.show()
bad, seen = [], {}
for w in (700, 800, 1024, 1152, 1280, 1366, 1440, 1600, 1920, 2560):
    s.resize(w, 36)
    for _ in range(6): app.processEvents()
    boxes = sorted((x.geometry().left(), x.geometry().right(), n) for n, x in W.items() if x.isVisible())
    for (l1, r1, a), (l2, r2, b) in zip(boxes, boxes[1:]):
        if l2 <= r1: bad.append((w, a, b))
    if boxes[0][0] < 0 or boxes[-1][1] > w: bad.append((w, "خارج الشريط"))
    for n, x in W.items():
        if x.isVisible() and x.fontMetrics().horizontalAdvance(x.text()) > x.width() - 18:
            bad.append((w, n, "مقصوص"))
    seen[w] = {n: x.text() for n, x in W.items() if x.isVisible()}
out = {"bad": bad, "wide": seen[2560], "narrow": seen[1024], "min": s.minimumSizeHint().width()}
""")
check("الشريط السفلي من 700 إلى 2560: لا تداخل ولا نص مقصوص", r
      and r["bad"] == [], r and r["bad"])
check("العريض كاملٌ والضيّق مختصر، والوقت وحال الفلاشة لا يغيبان", r
      and len(r["wide"]) == 9 and "الاختصارات" in r["wide"]["hint"]
      and "hint" not in r["narrow"] and "10:32" in r["narrow"]["clock"]
      and "🛡" in r["narrow"]["usb"], r)

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
