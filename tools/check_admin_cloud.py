# -*- coding: utf-8 -*-
"""شاشة «الحسابات وإيقاف المصانع» على خادمٍ حقيقي (5.12.99).

يُشغَّل PostgreSQL حقيقي ويُنفَّذ عليه ملفّا السحابة كما في Supabase
(`cloud/supabase_schema.sql` ثم `cloud/admin_rpc.sql`)، وأمامه خادمٌ صغير
يجيب كما يجيب PostgREST (`/rest/v1/rpc/<دالة>`) — فتعمل الشاشة نفسها كما
على جهاز المدير العام:

  * إنشاء المدير العام ثم الدخول به ← الشاشة تعرض الحسابات.
  * إنشاء حساب مصنع · محلات · عميل — كلٌّ يدخل بهويته ونوعه.
  * مستخدمٌ إضافي · إيقاف/تفعيل حساب · إيقاف المصنع كاملاً · تعديل · حذف.
  * رمزٌ إداري مفقود ⇒ يُطلب حساب المدير العام ويُجدَّد ويكمل.
  * دخولٌ بالحساب المحلي ⇒ يُعبّأ اسم المدير العام السحابي.
  * الخادم لا يردّ ⇒ يُعاد وحده، ثم سطرٌ واضح وآخر قائمةٍ محفوظة (لا جدول
    فارغ ولا نافذة «فشل»).
  * دوال الخادم غير منفَّذة ⇒ السطر يقول نفّذ admin_rpc.sql.

يلزمه PostgreSQL 16 (`/usr/lib/postgresql/*/bin`) و`psycopg2` — وإن غابا
يُتخطّى بلا فشل.

    python tools/check_admin_cloud.py
"""
import glob
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


try:
    import psycopg2
    import psycopg2.extras
except ImportError:
    psycopg2 = None
BIN = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
if psycopg2 is None or not BIN:
    print("— تُخطّي: لا PostgreSQL أو psycopg2 على هذا الجهاز")
    sys.exit(0)
BIN = pathlib.Path(BIN[-1]).parent

# ══ 1) PostgreSQL حقيقي بملفّي السحابة ══
AS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
if AS_ROOT:                      # initdb يرفض الجذر: يُشغَّل باسم postgres
    PGD = pathlib.Path(tempfile.mkdtemp(prefix="jt_pg_",
                                        dir="/var/lib/postgresql"))
    shutil.chown(PGD, "postgres", "postgres")
else:
    PGD = pathlib.Path(tempfile.mkdtemp(prefix="jt_pg_"))
PORT = 55000 + os.getpid() % 900


def _pg(cmd):
    full = " ".join(cmd)
    if AS_ROOT:
        return subprocess.run(["su", "postgres", "-c", full],
                              capture_output=True, text=True, timeout=120)
    return subprocess.run(full, shell=True, capture_output=True, text=True,
                          timeout=120)


r = _pg([str(BIN / "initdb"), "-D", str(PGD / "d"), "-E", "UTF8",
         "--locale=C.UTF-8", "-U", "postgres"])
if r.returncode:
    print("— تُخطّي: تعذّر initdb:", r.stderr[-300:])
    sys.exit(0)
r = _pg([str(BIN / "pg_ctl"), "-D", str(PGD / "d"), "-w", "-o",
         f"'-p {PORT} -k {PGD} -c listen_addresses='''",
         "-l", str(PGD / "log"), "start"])
if r.returncode:
    print("— تُخطّي: تعذّر تشغيل PostgreSQL:", r.stderr[-300:])
    sys.exit(0)
DSN = f"host={PGD} port={PORT} user=postgres dbname=postgres"


def stop_pg():
    if not PGD.exists():
        return
    _pg([str(BIN / "pg_ctl"), "-D", str(PGD / "d"), "-m", "immediate",
         "stop"])
    shutil.rmtree(PGD, ignore_errors=True)


import atexit  # noqa: E402

atexit.register(stop_pg)          # ولو توقّف الفحص في منتصفه


def sql(text):
    con = psycopg2.connect(DSN)
    con.autocommit = True
    try:
        con.cursor().execute(text)
    finally:
        con.close()


print("── 1) خادمٌ حقيقي بملفّات السحابة")
try:
    sql("CREATE ROLE anon; CREATE ROLE authenticated;"
        "CREATE EXTENSION IF NOT EXISTS pgcrypto;"
        # ما يوفّره Supabase نفسه (مساحة الملفات) — ليمرّ ملف المخطط كاملاً
        "CREATE SCHEMA storage; CREATE TABLE storage.buckets(id TEXT PRIMARY"
        " KEY, name TEXT, public BOOL, file_size_limit BIGINT,"
        " allowed_mime_types TEXT[]); CREATE TABLE storage.objects(id SERIAL,"
        " bucket_id TEXT, name TEXT);"
        "CREATE FUNCTION storage.foldername(n TEXT) RETURNS TEXT[] LANGUAGE"
        " sql AS $$ SELECT string_to_array(n, '/') $$;")
    sql("ALTER TABLE storage.objects ENABLE ROW LEVEL SECURITY;")
    for f in ("supabase_schema.sql", "admin_rpc.sql"):
        sql((ROOT / "cloud" / f).read_text(encoding="utf-8"))
    ready = True
except Exception as e:                                      # noqa: BLE001
    ready = False
    print("   ", e)
check("المخطط ثم admin_rpc.sql يُنفَّذان كما في Supabase", ready)
if not ready:
    stop_pg()
    sys.exit(1)

# ══ 2) PostgREST مصغّر: POST /rest/v1/rpc/<دالة> ══
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

DOWN = {"on": False}
HITS = []


def _jd(o):
    import datetime
    import decimal
    if isinstance(o, (datetime.date, datetime.datetime)):
        return o.isoformat()
    if isinstance(o, decimal.Decimal):
        return float(o)
    raise TypeError(type(o))


class Rest(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj, default=_jd, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        fn = self.path.rsplit("/", 1)[1]
        HITS.append(fn)
        if DOWN["on"]:
            return self._send(503, {"message": "Service Unavailable"})
        con = psycopg2.connect(DSN)
        con.autocommit = True
        try:
            cur = con.cursor()
            cur.execute("SELECT p.proretset, t.typname, p.proargnames,"
                        " p.pronargs FROM pg_proc p JOIN pg_type t ON"
                        " t.oid = p.prorettype WHERE p.proname = %s", (fn,))
            fit = [x for x in cur.fetchall()
                   if set(body) <= set((x[2] or [])[:x[3]])]
            if not fit:
                return self._send(404, {"code": "PGRST202", "message":
                                        f"Could not find the function {fn}"})
            retset, typ = fit[0][0], fit[0][1]
            args = ", ".join(f"{k} := %({k})s" for k in body)
            c2 = con.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            if retset:
                c2.execute(f"SELECT * FROM {fn}({args})", body)
                out = [dict(x) for x in c2.fetchall()]
            else:
                c2.execute(f"SELECT {fn}({args}) AS v", body)
                out = c2.fetchone()["v"]
            self._send(200, out)
        except psycopg2.Error as e:
            self._send(400, {"code": e.pgcode,
                             "message": e.diag.message_primary or str(e)})
        finally:
            con.close()


srv = ThreadingHTTPServer(("127.0.0.1", 0), Rest)
threading.Thread(target=srv.serve_forever, daemon=True).start()

T = tempfile.mkdtemp(prefix="admin_cloud_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["SUPABASE_URL"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test_only"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import cloud_auth, licensing  # noqa: E402

cloud_auth._retry_pause = lambda s: None
check("الخادم يجيب: إصدار الدوال 3.2.0",
      cloud_auth.server_version() == cloud_auth.RPC_EXPECTED,
      cloud_auth.server_version())

print("── 2) المدير العام والشاشة")
cloud_auth.create_admin("owner", "Owner#2026", full_name="المالك")
check("إنشاء المدير العام الأول (بلا رمز) يحفظ رمزه", bool(
    cloud_auth.admin_token()))
me = cloud_auth.login("owner", "Owner#2026")
check("الدخول به سحابياً: مدير عام", me.get("is_super") and me.get("online"),
      me)

import ui.super_admin_screen as sas  # noqa: E402
from ui import plan_dialog  # noqa: E402

MSG = []
sas.err = lambda p, e, *a, **k: MSG.append(("err", str(e)))
sas.info = lambda p, m, *a, **k: MSG.append(("info", str(m)))
sas.ask = lambda *a, **k: True
sas.RETRY_WAIT = 0.01
plan_dialog.PlanDialog.exec_ = lambda self: QtWidgets.QDialog.Accepted
scr = sas.SuperAdminScreen(me)
scr.resize(1300, 800)
scr.show()
app.processEvents()
scr.refresh()
check("تعرض الحسابات من السحابة وسطر حالها أخضر",
      [u["username"] for u in scr.users] == ["owner"]
      and "✔ 1 حساب" in scr.list_state.text()
      and scr.btn_retry.isHidden() and not [m for m in MSG if m[0] == "err"],
      (scr.list_state.text(), MSG))


def row_of(name):
    for i, u in enumerate(scr.users):
        if u["username"] == name:
            return i
    return -1


def select(name):
    scr.users_table.setCurrentCell(row_of(name), 0)


KINDS = {"factory": ("مصنع الأمل", "amal"), "shop": ("محل النور", "noor"),
         "customer": ("عميل الوفاء", "wafa")}
for kind, (fac, usr) in KINDS.items():
    scr.nu_factory.setText(fac)
    scr.nu_user.setText(usr)
    scr.nu_pass.setText("Pass#1234")
    scr.nu_kind.setCurrentIndex(scr.nu_kind.findData(kind))
    scr.create_factory_user()
errs = [m for m in MSG if m[0] == "err"]
check("إنشاء حساب مصنع · محلات · عميل — بلا خطأ", not errs, errs)
check("ويظهرون في الجدول فوراً بأنواعهم",
      {u["username"] for u in scr.users} == {"owner", "amal", "noor", "wafa"}
      and {scr.plans[u["tenant_id"]]["type"] for u in scr.users
           if u["username"] != "owner"} == {"factory", "shop", "customer"},
      [(u["username"], u.get("tenant_id")) for u in scr.users])
for kind, (fac, usr) in KINDS.items():
    who = cloud_auth.login(usr, "Pass#1234")
    tid = next(u["tenant_id"] for u in scr.users if u["username"] == usr)
    check(f"«{usr}» يدخل بهويته ({kind})", who.get("tenant_id") == tid
          and not who.get("is_super"), who)
me = cloud_auth.login("owner", "Owner#2026")

select("amal")
_answers = iter([("amal2", True), ("Pass#5678", True)])
QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: next(_answers))
scr.add_user_to_factory()
amal_t = next(u["tenant_id"] for u in scr.users if u["username"] == "amal")
check("مستخدمٌ إضافي لمصنعٍ قائم بالهوية نفسها",
      any(u["username"] == "amal2" and u["tenant_id"] == amal_t
          for u in scr.users), [m for m in MSG if m[0] == "err"])
select("noor")
scr.toggle_user()
check("إيقاف حساب", not next(u for u in scr.users
                             if u["username"] == "noor")["is_active"])
try:
    cloud_auth.login("noor", "Pass#1234")
    blocked = ""
except ValueError as e:
    blocked = str(e)
check("والموقوف لا يدخل", "موقوف" in blocked, blocked)
me = cloud_auth.login("owner", "Owner#2026")
select("noor")
scr.toggle_user()
check("ثم تفعيله", next(u for u in scr.users
                        if u["username"] == "noor")["is_active"])
select("amal")
scr.set_factory(False)
check("إيقاف المصنع كاملاً يوقف حسابيه",
      all(not u["is_active"] for u in scr.users if u["tenant_id"] == amal_t))
select("amal")
scr.set_factory(True)
check("وتفعيله يعيدهما",
      all(u["is_active"] for u in scr.users if u["tenant_id"] == amal_t))
scr.nu_factory.setText("")
scr.nu_user.setText("boss2")
scr.nu_pass.setText("Boss#2026")
scr.nu_is_admin.setChecked(True)
scr.create_factory_user()
check("إنشاء مديرٍ عام ثانٍ من الشاشة", any(
    u["username"] == "boss2" and u["role"] == "super_admin"
    for u in scr.users), [m for m in MSG if m[0] == "err"])
select("amal2")
scr.delete_user()
check("حذف حساب", row_of("amal2") < 0 and not [m for m in MSG
                                              if m[0] == "err"], MSG[-2:])

print("── 3) الرمز الإداري مفقود — يُجدَّد بحساب المدير العام")
cloud_auth.clear_admin_token()
ASKED = []
scr._ask_admin_login = lambda: ASKED.append(1) or ("owner", "Owner#2026")
scr.load_users()
check("يُطلب حساب المدير العام مرةً ويكمل بلا خروج",
      ASKED == [1] and row_of("wafa") >= 0 and "✔" in scr.list_state.text(),
      (ASKED, scr.list_state.text()))
del scr._ask_admin_login
local = sas.SuperAdminScreen({"username": "admin", "is_super": True})
check("الدخول بالحساب المحلي: يُعبّأ اسم المدير العام السحابي",
      local._admin_username() == "owner", local._admin_username())

print("── 4) الخادم لا يردّ")
DOWN["on"] = True
HITS.clear()
MSG.clear()
scr.load_users()
check("يُعاد وحده قبل أن يُقال «تعذّر» (3 محاولات)",
      HITS.count("admin_list_users") == 3, HITS)
check("سطرٌ واضح لا نافذة «فشل»", "✘ تعذّر جلب الحسابات" in
      scr.list_state.text() and not [m for m in MSG if m[0] == "err"]
      and not scr.btn_retry.isHidden(), (scr.list_state.text(), MSG))
check("وآخر قائمةٍ محفوظة معروضة (لا جدول فارغ)",
      row_of("wafa") >= 0 and "آخر قائمة" in scr.list_state.text()
      and scr.users_table.rowCount() == len(scr.users) >= 4,
      scr.list_state.text())
check("ويُعاد وحده بعد قليل", scr._retry_timer.isActive())
DOWN["on"] = False
scr._retry_timer.stop()
scr.btn_retry.click()
check("«↻ إعادة المحاولة» حين يعود الخادم: من السحابة الآن",
      "✔" in scr.list_state.text() and scr.btn_retry.isHidden(),
      scr.list_state.text())

print("── 5) دوال الخادم غير منفَّذة")
sql("DROP FUNCTION admin_list_users(TEXT);")
scr.load_users()
check("السطر يقول نفّذ admin_rpc.sql", "admin_rpc.sql" in
      scr.list_state.text(), scr.list_state.text())
sql((ROOT / "cloud" / "admin_rpc.sql").read_text(encoding="utf-8"))
scr.load_users()
check("وبعد تنفيذه تعود القائمة", "✔" in scr.list_state.text()
      and row_of("wafa") >= 0, scr.list_state.text())
check("إعادة تنفيذ admin_rpc.sql 3.2.0 لا تُبطل رمز المدير",
      bool(cloud_auth.admin_token()) and "✔" in scr.list_state.text())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
srv.shutdown()
stop_pg()
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
