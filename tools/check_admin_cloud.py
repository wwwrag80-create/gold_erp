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
  * رابط المدير لكل حساب (تلقائي 5.12.109) — فروع المالك وحساباته: يظهر
    بعد الإنشاء متى فُعِّل الرابط على جهاز الحساب، تلقائياً بلا خيارٍ ولا
    تدخّل، ويُنسخ من الشاشة؛ ويُحذف بإيقاف الرابط، ولا يقرؤه سوى المالك.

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

_BY_TENANT = config.DB_PATH           # مسارٌ يتبع الحساب المفتوح (2ب)
config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import cloud_auth, licensing  # noqa: E402

cloud_auth._retry_pause = lambda s: None
check("الخادم يجيب: إصدار الدوال 3.3.0",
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
ASKED = []                                  # نوافذ الخطة التي فُتحت
plan_dialog.PlanDialog.exec_ = lambda self: (
    ASKED.append(self.windowTitle()) or QtWidgets.QDialog.Accepted)
from ui import account_link_dialog as ald  # noqa: E402

LINKS = []                                 # نوافذ «رابط المدير» التي فُتحت
LIVE = {"ok": True}


def _wait(dlg, n=100):
    from PyQt5 import QtTest
    for _ in range(n):
        app.processEvents()
        if dlg._job is None:
            break
        QtTest.QTest.qWait(20)


def _shown(self):
    _wait(self)
    _wait(self)
    LINKS.append({"title": self.windowTitle(), "note": self.note.text(),
                  "urls": [r["url"].text() for r in self._rows],
                  "state": [r["state"].text() for r in self._rows],
                  "sql": not self.btn_sql.isHidden(),
                  "head": " ".join(x.text() for x in self.findChildren(
                      QtWidgets.QLabel))})
    if self._rows:
        self._rows[0]["copy"].click()
    self.done(0)
    return 0


ald.AccountLinkDialog.exec_ = _shown
from services import link_share  # noqa: E402

link_share.is_live = lambda url, timeout=12: LIVE["ok"]
scr = sas.SuperAdminScreen(me)
scr.resize(1300, 800)
scr.show()
app.processEvents()
t0 = time.time()
scr.refresh()
opened = time.time() - t0
check("5.12.113: الفتح لا ينتظر السحابة — «يُحدَّث» ثم تصل القائمة وحدها",
      scr._fetching and "يُحدَّث" in scr.list_state.text() and opened < 1,
      (opened, scr.list_state.text()))


def arrive(s, sec=20):
    end = time.time() + sec
    while s._fetching and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


arrive(scr)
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
check("وبعد الإنشاء تُفتح نافذة «رابط المدير» للحساب المضاف ببياناته",
      [x["title"] for x in LINKS] == [f"رابط المدير — «{f}»" for f, _u in
                                      KINDS.values()]
      and all(u in x["head"] for x, (_f, u) in zip(LINKS, KINDS.values())),
      LINKS)
check("ولا رابط مخمَّن قبل تفعيله على جهازه: تقول ما يُفعل", all(
    not x["urls"] and "لم يصل رابط هذا الحساب بعد" in x["note"]
    and not x["sql"] for x in LINKS), LINKS)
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

print("── 2أ) كل حسابٍ أُنشئ يدخل أول مرةٍ على جهازه ويعمل (5.12.128)")
from database.database import db  # noqa: E402
from services import login_flow, plan as _pl, storage, tenant_db  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402

storage.start_backup_worker = lambda *a, **k: None
_gm_dev, _one_db = _pl.device_id, config.DB_PATH
config.DB_PATH = _BY_TENANT
MainWindow.close = lambda self, *a: True


def new_user(usr, fac, kind, values=None, pw="Pass#1234"):
    """المدير العام ينشئ حساباً من شاشته — بخطةٍ يختارها إن شاء."""
    keep = plan_dialog.PlanDialog.values
    if values:
        plan_dialog.PlanDialog.values = lambda self: dict(keep(self), **values)
    try:
        MSG.clear()
        scr.nu_factory.setText(fac)
        scr.nu_user.setText(usr)
        scr.nu_pass.setText(pw)
        scr.nu_kind.setCurrentIndex(scr.nu_kind.findData(kind))
        scr.nu_is_admin.setChecked(False)
        scr.create_factory_user()
    finally:
        plan_dialog.PlanDialog.values = keep
    return [m for m in MSG if m[0] == "err"]


FEW = ["مبيعات/مرتجعات", "كشف حساب"]
errs = new_user("few", "محل المختار", "shop", {
    "screens": _pl.pack_screens(FEW, (), no_delete=True), "no_delete": True,
    "max_devices": 1, "expires_at": "2099-01-01"})
errs += new_user("late", "حساب منتهٍ", "customer",
                 {"expires_at": "2020-01-01"})
check("حسابٌ بشاشتين وبلا حذفٍ ولجهازٍ واحد، وآخر منتهٍ: يُنشآن بلا خطأ",
      not errs, errs)
cloud_auth.login("few", "Pass#1234")         # جرّبه المدير على جهازه هو
cloud_auth.login("owner", "Owner#2026")
check("تجربة المدير للحساب على جهازه لا تأخذ مكان جهاز العميل",
      cloud_auth.owner_device() and not any(
          p["devices_used"] for p in cloud_auth.list_plans().values()),
      cloud_auth.list_plans())
for usr, pw, say in (("AMAL", "Pass#1234", "مستخدمٌ لحساب"),
                     ("fresh", "123", "قصيرة")):
    ASKED.clear()
    errs = new_user(usr, "محل آخر", "shop", pw=pw)
    check(f"«{usr}» يُرفض قبل اختيار شاشاته ({say})", len(errs) == 1
          and say in str(errs[0]) and not ASKED, (errs, ASKED))
# 5.12.143: شاشة الحسابات تسأل عن رمزها — يكتب كل مديرٍ كلمة مروره هو
from ui import screen_code_dialog as _scd  # noqa: E402

_ASKED_CODE = []


def _type_password(dlg):
    dlg.edit.setText("خطأ")
    dlg.go()
    wrong = dlg.result()
    dlg.edit.setText({"owner": "Owner#2026", "boss2": "Boss#2026"}.get(
        dlg.user, "Pass#1234"))
    dlg.go()
    _ASKED_CODE.append((dlg.user, wrong, dlg.result()))
    return dlg.result()


_scd.AccessDialog.exec_ = _type_password
_gm_here = cloud_auth.owner_device           # وما يلي على أجهزة الحسابات
cloud_auth.owner_device = lambda: False
FIRST = {"amal": _pl.PRESETS["factory"], "noor": _pl.PRESETS["shop"],
         "wafa": _pl.PRESETS["customer"], "few": FEW, "boss2": None,
         "owner": None}
DBS = {}
for usr, want in FIRST.items():
    _pl.device_id = lambda u=usr: f"new-device-{u}"      # جهازه هو
    tenant_db.clear_active_tenant()
    pw = {"owner": "Owner#2026", "boss2": "Boss#2026"}.get(usr, "Pass#1234")
    try:
        ses = login_flow.sign_in(usr, pw)
        W = MainWindow(ses)
        W.resize(1366, 768)
        W.show()
        app.processEvents()
        def shown(it):                  # في القائمة، ظاهرٌ هو ومجموعته
            if it.treeWidget() is None:
                return False
            while it is not None:
                if it.isHidden():
                    return False
                it = it.parent()
            return True

        menu = {it.text(0).strip() for it in W._items.values()
                if it is not None and shown(it)}
        seen = {n for n in _pl.ALL_SCREENS if n in menu}
        bad = []
        for i in range(len(W.screens)):            # كل شاشةٍ له تُفتح
            it = W._items.get(W.screens[i])
            if it is None or not shown(it):
                continue
            if not W._plan_allows(i):
                bad.append("تظهر ولا تُفتح: " + it.text(0))
                continue
            W.switch(i)
            app.processEvents()
            real = getattr(W.screens[i], "_real", W.screens[i])
            if isinstance(real, QtWidgets.QLabel):
                bad.append(real.text()[:200])
        with db() as c:                             # ويسجّل أول حركةٍ له
            from models import entities, vouchers
            e = entities.add_entity(c, f"أول عميل {usr}", "customer",
                                    username=usr)
            vouchers.create_voucher(c, "receipt", "2026-12-01", usr,
                                    entity_id=e, rows=[
                                        {"kind": "cash", "amount": 100,
                                         "weight": 0, "karat": 0}])
            mine = [r[0] for r in c.execute(
                "SELECT name FROM entities WHERE entity_type='customer'")]
        DBS[usr] = str(config.DB_PATH)
        W.hide()
        why = ""
    except Exception as ex:                         # noqa: BLE001
        import traceback
        traceback.print_exc()
        seen, bad, mine, menu, why = set(), [], [], set(), str(ex)
    right = (seen == set(want)) if want is not None else (
        seen == set(_pl.ALL_SCREENS) and "الحسابات والإيقاف" in menu)
    check(f"«{usr}» يدخل على جهازه: شاشاته هو كلها تُفتح، ويسجّل أول حركة",
          not why and right and not bad and mine == [f"أول عميل {usr}"],
          (why, bad, mine, sorted(set(want or ()) ^ seen)))
check("ولكلٍّ قاعدته المستقلة", len(set(DBS.values())) == len(FIRST), DBS)
tenant_db.clear_active_tenant()


def deny(usr, pw="Pass#1234", dev="second-device"):
    _pl.device_id = lambda: dev
    try:
        login_flow.sign_in(usr, pw)
        return ""
    except login_flow.LoginError as ex:
        return str(ex)


check("المنتهي لا يدخل وتُقال له علّته", "انتهى الاشتراك" in deny("late"))
check("وجهازٌ ثانٍ فوق العدد المسموح لا يدخل", "الأجهزة" in deny("few"))
check("وكلمة مرورٍ خطأ لا تدخل", bool(deny("amal", "Wrong#1234")))
_pl.device_id = lambda: "new-device-few"
ses = login_flow.sign_in("FEW", "Pass#1234")   # بحروفٍ كبيرة — وهو few
again = login_flow.sign_in("Few", "Pass#1234")  # ومن ذاكرة الجهاز كذلك
check("ومن كتب اسمه بحروفٍ كبيرة يدخل بحسابه هو",
      (ses["username"], again["username"]) == ("few", "few")
      and str(config.DB_PATH) == DBS["few"]
      and bool(deny("FEW", "Wrong#1234", "new-device-few")), (ses, again))
_pl.device_id = lambda: "new-device-few"
tenant_db.clear_active_tenant()
DOWN["on"] = True
ses = {}
try:
    ses = login_flow.sign_in("Few", "Pass#1234")
except login_flow.LoginError as ex:
    ses = {"why": str(ex)}
DOWN["on"] = False
check("ومن دخل مرةً يدخل على جهازه والخادم لا يردّ — بشاشاته وقيوده",
      ses.get("username") == "few" and not _pl.allowed("سندات قبض/صرف")
      and _pl.allowed("كشف حساب") and str(config.DB_PATH) == DBS["few"], ses)
tenant_db.clear_active_tenant()
_pl.set_current(None)
_pl.device_id = _gm_dev
check("وشاشة الحسابات: للمديرين وحدهم، والخاطئة لا تفتحها والصحيحة تفتحها",
      _ASKED_CODE == [("boss2", 0, 1), ("owner", 0, 1)], _ASKED_CODE)
cloud_auth.owner_device = _gm_here
config.DB_PATH = _one_db
me = cloud_auth.login("owner", "Owner#2026")
for usr in ("few", "late"):
    scr.load_users()
    select(usr)
    scr.delete_user()
scr.load_users()
MSG.clear()
LINKS.clear()

print("── 2ب) رابط المدير لكل حساب (5.12.108)")
from services import models_web as mw, plan as _plan  # noqa: E402

DEV_GM = _plan.device_id()
_plan.device_id = lambda: "dev-amal-0001"      # جهاز الحساب لا جهاز المدير
_plan.device_name = lambda: "AMAL-PC"
cloud_auth.owner_device = lambda: False
cloud_auth.reset_devices(amal_t)
cloud_auth.login("amal", "Pass#1234")          # يُسجَّل جهازه
config.DB_PATH = _BY_TENANT                    # لكل حسابٍ قاعدته
tenant_db.set_active_tenant(amal_t)
for _l, f in main.prepare_steps():
    f()
with db() as c:
    tok = mw.ensure_token(c)
    mw.set_enabled(c, True, "t")
    mw.set_mode(c, "funnel", "t")
    mw._set(c, mw.K_TS_DNS, "amal-pc.tail1234.ts.net")
URL = f"https://amal-pc.tail1234.ts.net/m/{tok}"
_clock = [1000.0]


def beat():
    """نظرةٌ من الحارس — وينتظر خيط الإرسال."""
    _clock[0] = max(_clock[0], time.time()) + 3600 * 2
    link_share._S["next"] = 0.0
    HITS.clear()
    link_share.tick(_clock[0])
    for _ in range(100):
        if not link_share._S["busy"]:
            break
        time.sleep(0.02)
    return "device_link" in HITS


link_share.kick = lambda: None
from ui import link_quick_dialog as lqd  # noqa: E402

amal_user = {"username": "amal", "role": "factory"}
check("رابطٌ مفعَّل يُرسل عنوانه تلقائياً (بلا خيارٍ ولا تدخّل)", beat()
      and not link_share._S["err"], link_share._S["err"])
check("ولا يُعاد إرساله ما لم يتغيّر", not beat())
check("إلا تأكيداً يومياً", link_share._job(time.time() + 25 * 3600)
      == (URL, "funnel"))
check("ولا خيار ولا ذكرٌ للمدير العام في نافذة الرابط على جهاز الحساب",
      not hasattr(lqd, "share_box") and not hasattr(lqd, "save_share"))


def gm(name="amal"):
    """شاشة المدير العام على جهازه: تُحدَّث وتُفتح نافذة الحساب."""
    tenant_db.set_active_tenant(None)
    scr.load_users()
    select(name)
    LINKS.clear()
    scr.show_link()
    tenant_db.set_active_tenant(amal_t)
    return LINKS[0]


# 5.12.141: النسخة السحابية لكل حسابٍ على حدة — من النافذة إلى الخادم فجهازه
_was = {t: dict(p) for t, p in cloud_auth.list_plans().items()}
CLICK = []


class _Tick(ald.AccountLinkDialog):
    def exec_(self):
        CLICK.append(self.cloud.isChecked())
        self.cloud.click()
        CLICK.append(self.cloud.isChecked())


def tick_cloud():
    keep, ald.AccountLinkDialog = ald.AccountLinkDialog, _Tick
    try:
        tenant_db.set_active_tenant(None)
        scr.load_users()
        select("amal")
        scr.show_link()
    finally:
        ald.AccountLinkDialog = keep
        tenant_db.set_active_tenant(amal_t)


def same_but(a, b, keys):
    return {k: x for k, x in a.items() if k not in keys} == {
        k: x for k, x in b.items() if k not in keys}


CLICK.clear()
tick_cloud()
now_ = cloud_auth.list_plans()
off = now_[amal_t]["no_cloud"]
check("علامة «☁» في نافذة الحساب تُحفظ في الخادم وباقي خطته كما هي",
      CLICK == [not _was[amal_t]["no_cloud"], _was[amal_t]["no_cloud"]]
      and off == (not _was[amal_t]["no_cloud"])
      and same_but(now_[amal_t], _was[amal_t], ("no_cloud",)),
      (CLICK, now_[amal_t], _was[amal_t]))
check("ولا تتغيّر خطة حسابٍ آخر", all(
    now_[t] == p for t, p in _was.items() if t != amal_t))
_gm_now, cloud_auth.owner_device = cloud_auth.owner_device, lambda: False
GOT = []
for _i in range(2):
    login_flow.sign_in("amal", "Pass#1234")
    licensing.forget_block_memo()
    GOT.append(licensing.cloud_denied(amal_t))
    cloud_auth.login("owner", "Owner#2026")
    if not _i:
        tick_cloud()
cloud_auth.owner_device = _gm_now
check("وتصل جهازه عند دخوله: مرةً ألغيت ومرةً أعيدت", GOT == [off, not off],
      (GOT, off))
tenant_db.set_active_tenant(amal_t)
_local = link_share.local_links
link_share.local_links = lambda tids: {}       # جهازٌ آخر غير جهاز الحساب
got = gm()
check("فيظهر في شاشة الحسابات عند المدير العام ومعه حاله", got["urls"] == [URL]
      and got["state"] == ["✔ يعمل الآن"] and "AMAL-PC" in got["head"], got)
check("و«📋 نسخ الرابط» ينسخه كاملاً",
      QtWidgets.QApplication.clipboard().text() == URL)
check("وعموده في الجدول يقول أيُّ حسابٍ له رابط", scr.users_table.item(
    row_of("amal"), sas.LINK_COL).text() == "🔗 نسخ" and scr.users_table.item(
    row_of("wafa"), sas.LINK_COL).text() == "—")
LIVE["ok"] = None
check("وجهازٌ مطفأ يقال ذلك (لا «يعمل»)", "لا يردّ الآن" in gm()["state"][0])
LIVE["ok"] = True
link_share.local_links = _local
got = link_share.local_links([amal_t, None])
check("وحسابٌ على هذا الجهاز نفسه: رابطه معروفٌ بلا خادم",
      got.get(amal_t, {}).get("url") == URL, got)
check("ولا يتكرّر الرابط الواحد", gm()["urls"] == [URL])
link_share.local_links = lambda tids: {}
with db() as c:
    tok2 = mw.regenerate(c, "t")
check("«رابط جديد» يصل بدل القديم وحده", beat() and gm()["urls"] == [
    f"https://amal-pc.tail1234.ts.net/m/{tok2}"])
with db() as c:
    mw.set_enabled(c, False, "t")
check("وإيقاف الرابط على جهاز الحساب يحذفه من عند المدير العام",
      gm()["urls"] != [] and beat() and gm()["urls"] == [] and not beat())
with db() as c:
    mw.set_enabled(c, True, "t")
beat()


def refused(tid, dev, url):
    try:
        cloud_auth._rpc("device_link", {"p_tenant": tid, "p_device": dev,
                                        "p_url": url, "p_mode": "funnel",
                                        "p_name": ""})
        return ""
    except ValueError as e:
        return str(e)


check("الخادم يرفض جهازاً غير مسجّل للحساب، وعنواناً ليس رابط البرنامج",
      "غير مسجّل" in refused(amal_t, "x", URL)
      and "صيغة الرابط" in refused(amal_t, "dev-amal-0001",
                                   "https://evil.example/m/abcdefgh1")
      and "صيغة الرابط" in refused(amal_t, "dev-amal-0001",
                                   URL + "'><script>"))
con = psycopg2.connect(DSN)
cur = con.cursor()
cur.execute("GRANT SELECT ON factory_links TO anon; SET ROLE anon;"
            " SELECT COUNT(*) FROM factory_links")
seen = cur.fetchone()[0]
con.rollback()
cur.execute("SELECT COUNT(*) FROM factory_links")
check("ولا يقرأ الجدولَ حاملُ المفتاح العام (0 من 1)",
      (seen, cur.fetchone()[0]) == (0, 1), seen)
con.close()
try:
    cloud_auth._rpc("admin_list_links", {"p_token": "x"})
    bad = ""
except ValueError as e:
    bad = str(e)
check("ولا القائمةَ إلا رمزُ المدير العام", "رمز إداري" in bad, bad)
sql("DROP FUNCTION admin_list_links(TEXT); DROP FUNCTION"
    " device_link(TEXT,TEXT,TEXT,TEXT,TEXT);")
got = gm()
check("خادمٌ لم يُرقَّ: القائمة تعمل، والنافذة تقول نفّذ admin_rpc.sql وتنسخه",
      "✔" in scr.list_state.text() and got["urls"] == []
      and "admin_rpc.sql" in got["note"] and got["sql"]
      and "'3.3.0'::TEXT" in ald.sql_text(), got)
with db() as c:
    mw.regenerate(c, "t")
beat()
check("وجهاز الحساب لا يتعطّل: يعيد المحاولة بعد ساعة",
      "غير موجودة على الخادم" in link_share._S["err"]
      and 3000 < link_share._S["next"] - time.time() <= 3600,
      (link_share._S, time.time()))
sql((ROOT / "cloud" / "admin_rpc.sql").read_text(encoding="utf-8"))
check("وبعد تنفيذه تصل الروابط من جديد", beat() and len(gm()["urls"]) == 1)
tenant_db.clear_active_tenant()
config.DB_PATH = pathlib.Path(T) / "t.db"
_plan.device_id = lambda: DEV_GM
MSG.clear()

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
check("إعادة تنفيذ admin_rpc.sql لا تُبطل رمز المدير",
      bool(cloud_auth.admin_token()) and "✔" in scr.list_state.text())

cloud_auth.delete_user("amal")
con = psycopg2.connect(DSN)
cur = con.cursor()
cur.execute("SELECT COUNT(*) FROM factory_links")
check("حذف آخر حسابٍ للمنشأة يحذف رابطها", cur.fetchone()[0] == 0)
con.close()

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
srv.shutdown()
stop_pg()
shutil.rmtree(T, ignore_errors=True)
sys.exit(1 if BAD else 0)
