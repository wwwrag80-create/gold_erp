"""«📦 ملف تثبيت لعميل جديد» (5.12.37) — الختم والتحميل والتحقق والواجهة.

    python3 tools/check_customer_setup.py

خادمٌ محلي يقوم مقام GitHub (صفحة الإصدار + ملف التثبيت + بصمته):
* الختم يُلحق بآخر الملف رابط السحابة والمفتاح العام فقط، والأصل لا يتغيّر
  بايتاً، وإعادة الختم لا تُكرّره، ومفتاح الخدمة يُرفض بكل صيغه.
* الإعدادات من هذا الجهاز كما يدخل بها (الإعدادات المركزية ثم إعدادات المصنع).
* التحميل يطابق البصمة المنشورة، والملف المعدَّل يُرفض، والنسخة المحمَّلة
  تُستعمل ثانيةً بلا تحميل.
* العلامة في setup.iss هي نفسها في البرنامج.
* الزرّ في نسخة المدير: يُخرج الملف الجاهز على سطح المكتب.
"""
import base64
import hashlib
import json
import os
import pathlib
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="cust_setup_"))
os.environ["JADEITE_DATA_DIR"] = str(T / "data")
os.environ["GOLD_ERP_DATA_DIR"] = str(T / "data")
os.environ["APPDATA"] = str(T / "appdata")
os.environ["HOME"] = str(T / "home")
(T / "home" / "Desktop").mkdir(parents=True)
for k in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY",
          "SUPABASE_SERVICE_KEY"):
    os.environ.pop(k, None)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


from services import customer_setup as cs  # noqa: E402

URL = "https://abcd.supabase.co"
PUB = "sb_publishable_abc123XYZ"

print("── 1) الختم")
SETUP = T / "Gold_ERP_Setup_9.1.0.exe"
body = b"MZ" + os.urandom(300_000)
SETUP.write_bytes(body)
out = cs.stamp(SETUP, T / "out" / "a.exe", URL, PUB, URL)
got = cs.read_stamp(out)
check("الختم يُقرأ: الرابط والمفتاح العام وعنوان التحديثات",
      got == {"SUPABASE_URL": URL, "SUPABASE_PUBLISHABLE_KEY": PUB,
              "UPDATE_URL": URL}, got)
check("الأصل قبل الختم لا يتغيّر بايتاً", out.read_bytes()[:len(body)] == body
      and SETUP.read_bytes() == body)
check("الذيل: الطول (8 hex) ثم العلامة", out.read_bytes().endswith(cs.MAGIC)
      and int(out.read_bytes()[-24:-16], 16) == len(cs.payload(URL, PUB, URL)))
check("النص المختوم لاتيني كله (يكتبه المثبّت كما هو)",
      cs.payload(URL, PUB, URL).isascii())
out2 = cs.stamp(out, T / "out" / "b.exe", URL, "sb_publishable_NEW", URL)
check("إعادة الختم تستبدل القديم ولا تُكرّره",
      cs.read_stamp(out2)["SUPABASE_PUBLISHABLE_KEY"] == "sb_publishable_NEW"
      and out2.stat().st_size == len(body) + cs.TAIL + len(
          cs.payload(URL, "sb_publishable_NEW", URL))
      and out2.read_bytes().count(cs.MAGIC) == 1)
check("ملفٌّ بلا ختم: لا شيء", cs.read_stamp(SETUP) is None)


def jwt(role):
    def b64(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode(
        ).rstrip("=")
    return f"{b64({'alg': 'HS256'})}.{b64({'role': role})}.sig"


for bad, why in (("sb_secret_abcdef", "sb_secret_"),
                 (jwt("service_role"), "JWT service_role")):
    try:
        cs.payload(URL, bad)
        e = ""
    except cs.SetupError as ex:
        e = str(ex)
    check(f"مفتاح الخدمة ({why}) يُرفض ولا يُختم", "سري" in e, e)
check("المفتاح العام القديم (JWT anon) مقبول",
      b"SUPABASE_PUBLISHABLE_KEY=" in cs.payload(URL, jwt("anon")))
for u, k in (("", PUB), ("http://x.co", PUB), (URL, ""),
             (URL, "abc\ndef")):
    try:
        cs.payload(u, k)
        e = ""
    except cs.SetupError as ex:
        e = str(ex)
    check(f"إعدادٌ ناقص أو غريب يُرفض ({u!r}, {k[:6]!r})", bool(e))

print("── 2) العلامة في setup.iss")
iss = (ROOT / "tools/folder_pack/setup.iss").read_text(encoding="utf-8-sig")
check("StampMagic في setup.iss = العلامة في البرنامج",
      f"StampMagic = '{cs.MAGIC.decode()}'" in iss
      and f"StampTail = {cs.TAIL}" in iss and f"MaxPayload = {cs.MAX_PAYLOAD}"
      in iss)
check("setup.iss بترميز UTF-8 مع BOM (لعربية Inno Setup)",
      (ROOT / "tools/folder_pack/setup.iss").read_bytes().startswith(
          b"\xef\xbb\xbf"))
check("setup.iss: لا يكتب فوق إعدادٍ موجود، ويكتب cloud_public.env",
      "if FileExists(EnvFile) then" in iss and "cloud_public.env" in iss
      and "{userappdata}\\JadeiteERP" in iss)
check("setup.iss: هوية ثابتة، بلا صلاحيات مدير، والإزالة لا تمسّ البيانات",
      "AppId={{C4374FDA-3F84-4D00-8221-FA3EB45F4418}" in iss
      and "PrivilegesRequired=lowest" in iss and "UninstallDelete" not in iss)

print("── 3) إعدادات هذا الجهاز")
import app_config  # noqa: E402
from services import tenant  # noqa: E402

app_config._cache = None
tenant._state = dict(tenant._state, cloud_url=URL + "/rest/v1",
                     cloud_key=PUB)
u, k, upd = cs.public_creds()
check("جهازٌ بلا إعدادات مركزية: من إعدادات المصنع (كما يدخل)",
      u == URL and k == PUB and upd == URL, (u, k, upd))

print("── 4) التحميل من صفحة الإصدار")
FILES = {}
HITS = []


class GH(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        HITS.append(self.path)
        if self.path == "/rel":
            data = json.dumps({"assets": [
                {"name": n, "size": len(b),
                 "browser_download_url": f"{BASE}/f/{n}"}
                for n, b in FILES.items()]}).encode()
        elif self.path.startswith("/f/") and self.path[3:] in FILES:
            data = FILES[self.path[3:]]
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), GH)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_port}"
API = f"{BASE}/rel"


def publish(ver, data, sha=None):
    FILES.clear()
    n = f"Gold_ERP_Setup_{ver}.exe"
    FILES[n] = data
    FILES[n + ".sha256"] = ((sha or hashlib.sha256(data).hexdigest())
                            + f"  {n}\n").encode()
    FILES["Jadeite_Folder_9.zip"] = b"zip"


try:
    cs.find_setup(API)
    e = ""
except cs.SetupError as ex:
    e = str(ex)
check("لا ملف تثبيت منشور: رسالة واضحة", "لا يوجد ملف تثبيت" in e, e)
publish("9.1.0", body)
FILES["Gold_ERP_Setup_9.0.9.exe"] = b"old"
info = cs.find_setup(API)
check("يختار أحدث ملف تثبيت (لا ملف المجلد ولا الأقدم)",
      info["version"] == "9.1.0" and info["name"] == "Gold_ERP_Setup_9.1.0.exe",
      info)
old_apis, cs.APIS = cs.APIS, (f"{BASE}/no-such-repo", API)
check("مكان التنزيلات الجديد غير موجودٍ بعد: يحمّل من المكان الحالي",
      cs.find_setup()["version"] == "9.1.0")
cs.APIS = (API, f"{BASE}/no-such-repo")
check("والكود مخفيّ: يحمّل من مكان التنزيلات", cs.find_setup()["version"]
      == "9.1.0")
cs.APIS = old_apis
check("ومكان التنزيلات أولاً ثم الحالي", ["gold_erp_downloads/" in a
      for a in cs.APIS] == [True, False], cs.APIS)
cache = T / "cache"
p1 = cs.download(info, cache)
check("التحميل يطابق البصمة", p1.read_bytes() == body)
n_hits = len(HITS)
p2 = cs.download(info, cache)
check("نسخةٌ محمَّلة بالبصمة نفسها: تُستعمل بلا تحميل ثانٍ",
      p2 == p1 and not any(h.startswith("/f/Gold_ERP_Setup_9.1.0.exe")
                           and not h.endswith(".sha256")
                           for h in HITS[n_hits:]), HITS[n_hits:])
publish("9.1.1", body + b"tampered", sha=hashlib.sha256(body).hexdigest())
try:
    cs.download(cs.find_setup(API), cache)
    e = ""
except cs.SetupError as ex:
    e = str(ex)
check("ملفٌّ لا يطابق بصمته المنشورة: يُرفض ولا يُستعمل",
      "لا يطابق" in e and not (cache / "Gold_ERP_Setup_9.1.1.exe").exists(), e)
check("لا ملف ناقص باقٍ", not list(cache.glob("*.part")))
FILES.pop("Gold_ERP_Setup_9.1.1.exe.sha256")
try:
    cs.find_setup(API)
    e = ""
except cs.SetupError as ex:
    e = str(ex)
check("ملف تثبيت بلا بصمة منشورة: لا يُستعمل", "بلا بصمة" in e, e)

print("── 5) الطريق كاملاً + الزرّ")
publish("9.2.0", body)
res = cs.make_for_customer(out_dir=T / "desk", api=API,
                           creds=(URL, PUB, URL))
outp = pathlib.Path(res["path"])
check("الملف الجاهز: اسمٌ عربي بالإصدار، وختمٌ صحيح",
      outp.name == "نظام محاسبة الذهب - تثبيت 9.2.0.exe"
      and cs.read_stamp(outp)["SUPABASE_URL"] == URL, res)
check("قديمٌ في الذاكرة يُحذف بعد تحميل الأحدث",
      sorted(x.name for x in cs.cache_dir().glob("*.exe"))
      == ["Gold_ERP_Setup_9.2.0.exe"],
      list(cs.cache_dir().glob("*")))

from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.main_window as mwin  # noqa: E402
from services import update_channel as uc  # noqa: E402

uc.start_background_check = lambda delay=0.0, on_done=None: None
MSG = []
mwin.ask = lambda *a, **k: MSG.append(("ask", a[1])) or True
mwin.info = lambda *a, **k: MSG.append(("info", a[1]))
mwin.err = lambda *a, **k: MSG.append(("err", a[1]))
mwin.warn = lambda *a, **k: MSG.append(("warn", a[1]))
from PyQt5 import QtGui  # noqa: E402

QtGui.QDesktopServices.openUrl = staticmethod(lambda *a: True)
win = mwin.MainWindow({"username": "boss", "full_name": "المدير العام",
                       "role": "super_admin", "is_super": True})
try:
    from services import usb_mirror
    usb_mirror.stop_worker()
except Exception:
    pass
acts = [a.text() for a in win.btn_publish.menu().actions()]
check("سهم «📤 نشر»: «📦 ملف تثبيت لعميل جديد…»",
      any("ملف تثبيت لعميل جديد" in t for t in acts), acts)
cs.APIS = (API,)
publish("9.3.0", body)
MSG.clear()
r = win.do_customer_setup()
desk = pathlib.Path(cs.default_out_dir())
made = desk / "نظام محاسبة الذهب - تثبيت 9.3.0.exe"
check("الزرّ: تأكيد ثم الملف الجاهز على سطح المكتب", r and made.exists()
      and [m[0] for m in MSG] == ["ask", "info"] and "سطح المكتب" in MSG[1][1]
      and cs.read_stamp(made)["SUPABASE_PUBLISHABLE_KEY"] == PUB, MSG)
tenant._state = dict(tenant._state, cloud_url="", cloud_key="")
app_config._cache = None
MSG.clear()
r2 = win.do_customer_setup()
check("جهازٌ بلا إعدادات اتصال: رسالة واضحة ولا تحميل", r2 is None
      and MSG and MSG[0][0] == "err" and "لا يمكن تجهيز" in MSG[0][1], MSG)
tenant._state = dict(tenant._state, cloud_url=URL, cloud_key="sb_secret_zz")
MSG.clear()
r3 = win.do_customer_setup()
check("المفتاح المحفوظ مفتاح خدمة: يُرفض", r3 is None and MSG
      and "سري" in MSG[0][1], MSG)

srv.shutdown()
print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
