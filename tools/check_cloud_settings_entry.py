# -*- coding: utf-8 -*-
"""«🔗 إعدادات السحابة» في شاشة الحسابات، وفحصٌ صادق (5.12.101).

    python3 tools/check_cloud_settings_entry.py

على جهاز المدير العام ثُبّت ملف التثبيت العام (بلا إعدادات اتصال) فظهر في
«🔍 فحص الإعدادات»: ✘ رابط السحابة · ✘ المفتاح العام — بعنوان «تم بنجاح»،
والحلّ المقترح «نفّذ admin_rpc.sql» وهو ليس السبب. الآن:

  * الفحص يقول السبب الحقيقي وعنوانه ليس «تم بنجاح»، ويعرض الإدخال فوراً.
  * «🔗 إعدادات السحابة»: رابط المشروع والمفتاح العام — المفتاح السري يُرفض
    بلا اتصال، والخاطئ يُرفض بردّ الخادم، والصحيح يُحفظ في النسخة الاحتياطية
    بمجلد المستخدم (cloud_public.env) لا في .env.
  * والخادم لا يُتصل به حقاً هنا: urlopen مُستبدَل بخادمٍ مُحاكى.
"""
import io
import json
import os
import pathlib
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="cloudset_"))
os.environ["HOME"] = str(T / "home")
os.environ["APPDATA"] = str(T / "appdata")
os.environ["JADEITE_DATA_DIR"] = str(T / "data")
os.environ["GOLD_ERP_DATA_DIR"] = str(T / "data")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in list(os.environ):
    if k.upper().startswith("SUPABASE"):
        del os.environ[k]

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import app_config  # noqa: E402
from services import cloud_auth  # noqa: E402

GOOD_URL = "https://abcd1234.supabase.co"
GOOD_KEY = "sb_publishable_GOODkey123"
CALLS = []


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_urlopen(req, timeout=None, **_k):
    url = req.full_url
    key = req.headers.get("Apikey") or req.headers.get("apikey")
    CALLS.append(url)
    if "unreachable" in url:
        raise urllib.error.URLError("no route")
    fn = url.rsplit("/", 1)[-1]
    if key != GOOD_KEY:
        raise urllib.error.HTTPError(
            url, 401, "Unauthorized", {},
            io.BytesIO(json.dumps({"message": "Invalid API key"}).encode()))
    if "nofns" in url:
        raise urllib.error.HTTPError(url, 404, "Not Found", {},
                                     io.BytesIO(b"{}"))
    if fn == "rpc_version":
        return _Resp(json.dumps("3.3.0").encode())
    return _Resp(b"[]")


urllib.request.urlopen = fake_urlopen
SEED = app_config.USER_DIR / app_config.SEED_NAME
check("البداية: لا رابط ولا مفتاح ولا نسخة احتياطية",
      not app_config.supabase_url() and not app_config.supabase_key()
      and not SEED.exists())

print("── 1) الفحص يقول السبب الحقيقي")
d = cloud_auth.diagnose()
check("diagnose: ناقص · ويوجّه إلى «🔗 إعدادات السحابة» لا إلى ملف .env",
      not d["url"] and not d["pub"] and "إعدادات السحابة" in d["message"]
      and ".env" not in d["message"], d)

print("── 2) التجربة قبل الحفظ")
n0 = len(CALLS)
r = cloud_auth.probe(GOOD_URL, "sb_secret_ABC")
check("المفتاح السري (sb_secret_) يُرفض بلا أي اتصال",
      not r["ok"] and "السري" in r["message"] and len(CALLS) == n0, r)
import base64  # noqa: E402

body = base64.urlsafe_b64encode(json.dumps(
    {"role": "service_role"}).encode()).decode().rstrip("=")
r = cloud_auth.probe(GOOD_URL, f"eyJhbGciOiJIUzI1NiJ9.{body}.sig")
check("ومفتاح JWT بدور service_role يُرفض كذلك",
      not r["ok"] and "السري" in r["message"] and len(CALLS) == n0, r)
r = cloud_auth.probe("abcd.supabase.co", "sb_publishable_WRONG")
check("المفتاح الخاطئ: «المفتاح غير صحيح لهذا المشروع»",
      not r["ok"] and r["reachable"] and "غير صحيح" in r["message"]
      and CALLS[-1].startswith("https://abcd.supabase.co/rest/v1/rpc/"), r)
r = cloud_auth.probe(GOOD_URL + "/rest/v1/", GOOD_KEY)
check("الصحيح: يُقبل ويُقرأ إصدار دوال الخادم (والرابط يُنظَّف)",
      r["ok"] and r["rpc"] and r["version"] == "3.3.0"
      and CALLS[-1] == GOOD_URL + "/rest/v1/rpc/rpc_version", (r, CALLS[-1]))
r = cloud_auth.probe("https://nofns.supabase.co", GOOD_KEY)
check("دوال الإدارة غير منفّذة: الإعدادات صحيحة · ويقول نفّذ admin_rpc.sql",
      r["ok"] and "admin_rpc.sql" in r["message"], r)
r = cloud_auth.probe("https://unreachable.supabase.co", GOOD_KEY)
check("الخادم لا يُوصَل: لا يُقبل ويقول تأكّد من الرابط والإنترنت",
      not r["ok"] and not r["reachable"] and "الإنترنت" in r["message"], r)
check("ولم يُحفظ شيءٌ بالتجربة وحدها", not SEED.exists())

print("── 3) الشاشة")
import ui.super_admin_screen as sas  # noqa: E402

MSG = []
sas.err = lambda p, e, *a, **k: MSG.append(("err", str(e)))
sas.info = lambda p, m, *a, **k: MSG.append(("info", str(m),
                                             a[0] if a else k.get("title")))
sas.warn = lambda p, m, *a, **k: MSG.append(("warn", str(m)))
ANS = []
sas.ask = lambda p, m, *a, **k: (MSG.append(("ask", str(m))),
                                 ANS.pop(0) if ANS else False)[1]
sas.RETRY_WAIT = 0.01
scr = sas.SuperAdminScreen({"username": "admin", "is_super": True})
scr.resize(1300, 800)
scr.show()
app.processEvents()
btns = [b.text() for b in scr.findChildren(QtWidgets.QPushButton)]
check("زرّ «🔗 إعدادات السحابة» في «أدوات»", "🔗 إعدادات السحابة" in btns)

MSG.clear()
ANS[:] = [False]
scr.check_keys()
k = [m[0] for m in MSG]
check("فحص الإعدادات الناقصة: لا «تم بنجاح» — سؤالٌ «أتدخلهما الآن؟»",
      k == ["ask"] and "أتدخلهما الآن" in MSG[0][1]
      and "admin_rpc" not in MSG[0][1], MSG)

FILL = []


def fake_exec(dlg):
    if not FILL:
        return QtWidgets.QDialog.Rejected
    url, key = FILL.pop(0)
    eds = dlg.findChildren(QtWidgets.QLineEdit)
    eds[0].setText(url)
    eds[1].setText(key)
    return QtWidgets.QDialog.Accepted


QtWidgets.QDialog.exec_ = fake_exec
MSG.clear()
FILL[:] = [(GOOD_URL, "sb_secret_ABC")]
check("الإدخال بالمفتاح السري: رسالة خطأ ولا حفظ",
      scr.edit_cloud() is False and not SEED.exists()
      and MSG and MSG[0][0] == "err" and "السري" in MSG[0][1], MSG)
MSG.clear()
FILL[:] = [(GOOD_URL, "sb_publishable_WRONG"), (GOOD_URL, GOOD_KEY)]
ok = scr.edit_cloud()
txt = SEED.read_text(encoding="utf-8") if SEED.exists() else ""
check("خطأٌ ثم صحيح: يُحفظ في النسخة الاحتياطية (cloud_public.env)",
      ok is True and f"SUPABASE_URL={GOOD_URL}" in txt
      and f"SUPABASE_PUBLISHABLE_KEY={GOOD_KEY}" in txt
      and [m[0] for m in MSG][:2] == ["err", "info"]
      and "حُفظت" in MSG[1][1], (ok, txt, MSG))
check("وتُقرأ فوراً بلا إعادة تشغيل",
      app_config.supabase_url() == GOOD_URL
      and app_config.supabase_key() == GOOD_KEY)
check("ولا ملف .env كُتب بجوار البرنامج أو البيانات",
      not (app_config.BASE_DIR / ".env").exists()
      and not (app_config.USER_DIR / ".env").exists())
check("ولا مفتاح سري في الملف", "secret" not in txt.lower()
      and "service" not in txt.lower().replace("مفاتيح خدمة", ""))

MSG.clear()
scr.check_keys()
check("الفحص بعدها: «فحص الإعدادات» بلا ✘ في الرابط والمفتاح والدوال",
      MSG and MSG[0][0] == "info" and MSG[0][2] == "فحص الإعدادات"
      and "✘" not in MSG[0][1], MSG)

print("── 4) مثبّت المدير يقرأ ما حُفظ (لعميلٍ جديد)")
from services import customer_setup as cs  # noqa: E402

try:
    u, kk, _upd = cs.public_creds()
    check("ملف التثبيت لعميل يأخذ الرابط والمفتاح العام المحفوظين",
          (u, kk) == (GOOD_URL, GOOD_KEY), (u, kk))
except Exception as e:                           # noqa: BLE001
    check("ملف التثبيت لعميل يأخذ الرابط والمفتاح العام المحفوظين", False, e)

print(f"\n{len(OK)} ✔ · {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
