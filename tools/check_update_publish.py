"""التحديث عبر الإنترنت لكل المصانع (5.12.33) — النشر والتنبيه.

    python3 tools/check_update_publish.py

على خادمٍ محلي يقوم مقام تخزين Supabase (لا اتصال بالسحابة في الفحص):
* النشر: الحزمة ثم البيان ببصمتها، والتحقق بعده كما يفعل كل مصنع.
* لا يُنشر الإصدار نفسه مرتين ولا إصدارٌ أقدم.
* **المساحة**: تبقى آخر حزمتين فقط — القديمة تُحذف.
* البرنامج يقرأ البيان فيعرف أن هناك أحدث، ويحمّل الحزمة ويطابق بصمتها
  (والمعدَّلة تُرفض).
* الشريط «يتوفّر تحديث جديد — ⬆ تحديث الآن · لاحقاً» في النافذة الرئيسية:
  يظهر مع إصدارٍ أحدث، و«لاحقاً» يخفيه ساعات ثم يعود، ولا يظهر بلا جديد،
  وزرّ التحديث يتلوّن، وإشعار ويندوز مرةً كل بضع ساعات.
"""
import hashlib
import json
import os
import pathlib
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="upd_pub_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["HOME"] = os.environ["APPDATA"] = os.path.join(T, "home")

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


# ── خادمٌ محلي يقوم مقام تخزين Supabase ──
STORE = {}
META = {}                      # الاسم ← cache-control المرفوع
KEY = "service-key-for-test"
FAULT = {"bucket": False, "drop_jup": False, "delete": False}
STALE = {"latest.json": None}
CREATED = []                   # مساحاتٌ أُنشئت من البرنامج  # نسخةٌ قديمة في «ذاكرة شبكة التوزيع» (بلا ?t=)


class Storage(BaseHTTPRequestHandler):
    def _auth(self):
        return self.headers.get("Authorization") == f"Bearer {KEY}"

    def _send(self, code, body=b"", ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):  # noqa: N802
        p, _, q = self.path.partition("?")
        if p == "/storage/v1/bucket/app-updates":
            if not self._auth():
                return self._send(400, b'{"statusCode":"403","error":'
                                       b'"Unauthorized","message":"invalid signature"}')
            if FAULT["bucket"]:
                return self._send(400, b'{"statusCode":"404","error":'
                                       b'"Bucket not found"}')
            return self._send(200, b'{"id":"app-updates","public":true}')
        pre = "/storage/v1/object/public/app-updates/"
        name = p[len(pre):] if p.startswith(pre) else ""
        if name == "latest.json" and STALE["latest.json"] is not None \
                and "t=" not in q:
            return self._send(200, STALE["latest.json"])   # نسخة الذاكرة القديمة
        if name in STORE:
            return self._send(200, STORE[name])
        return self._send(400, b'{"error":"not_found"}')

    def do_POST(self):  # noqa: N802
        body = self._body()
        if not self._auth():
            return self._send(403, b'{"error":"denied"}')
        if self.path == "/storage/v1/bucket":
            b = json.loads(body or b"{}")
            if b.get("id") == "app-updates" and b.get("public") is True:
                FAULT["bucket"] = False
                CREATED.append(b)
                return self._send(200, b'{"name":"app-updates"}')
            return self._send(400)
        if self.path == "/storage/v1/object/list/app-updates":
            return self._send(200, json.dumps([
                {"name": n, "metadata": {"size": len(b)}}
                for n, b in STORE.items()]).encode())
        pre = "/storage/v1/object/app-updates/"
        if self.path.startswith(pre):
            name = self.path[len(pre):]
            if FAULT["bucket"]:
                return self._send(400, b'{"statusCode":"404","error":'
                                       b'"Bucket not found"}')
            if FAULT["drop_jup"] and name.endswith(".jup"):
                self.connection.close()            # انقطع الاتصال أثناء الرفع
                return None
            STORE[name] = body
            META[name] = self.headers.get("cache-control") or ""
            return self._send(200, b'{"Key":"ok"}')
        return self._send(404)

    def do_DELETE(self):  # noqa: N802
        body = json.loads(self._body() or b"{}")
        if not self._auth():
            return self._send(403)
        if FAULT["delete"]:
            return self._send(500, b'{"error":"boom"}')
        for n in body.get("prefixes") or []:
            STORE.pop(n, None)
        return self._send(200, b"[]")

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Storage)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"
os.environ["SUPABASE_URL"] = URL
os.environ["SUPABASE_SERVICE_KEY"] = KEY

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
app.setLayoutDirection(QtCore.Qt.RightToLeft)
import config  # noqa: E402
from tools import make_update  # noqa: E402
from tools import publish_update as pu  # noqa: E402

OUT = pathlib.Path(T) / "pkgs"
_build = make_update.build
make_update.build = lambda _out=None: _build(str(OUT))   # الحزم في مجلد الفحص
VER = {"v": "9.0.1"}
make_update._version = lambda: VER["v"]
config.APP_VERSION = VER["v"]

# ── 1) النشر الأول ──
STORE["jadeite_update_8.0.1.jup"] = b"x" * 10
STORE["jadeite_update_8.5.0.jup"] = b"y" * 10
STORE["jadeite_update_7.9.9.jup"] = b"z" * 10
pu.main(["--keep", "2"])
man = json.loads(STORE.get("latest.json", b"{}"))
pkg = STORE.get("jadeite_update_9.0.1.jup", b"")
check("النشر: الحزمة ثم البيان ببصمتها", man.get("version") == "9.0.1"
      and man.get("url") == "jadeite_update_9.0.1.jup" and len(pkg) > 100000
      and man.get("sha256") == hashlib.sha256(pkg).hexdigest(), man)
jups = sorted(n for n in STORE if n.endswith(".jup"))
check("المساحة: تبقى آخر حزمتين فقط (القديمة حُذفت)",
      jups == ["jadeite_update_8.5.0.jup", "jadeite_update_9.0.1.jup"], jups)
check("وحجم التحديثات في التخزين صغير (حزمتان)",
      sum(len(STORE[n]) for n in jups) < 40 * 1048576,
      sum(len(STORE[n]) for n in jups))

# ── 2) لا يُنشر الإصدار نفسه ولا الأقدم ──
for v, why in (("9.0.1", "نفسه"), ("9.0.0", "أقدم")):
    VER["v"] = v
    try:
        pu.main([])
        refused = False
    except SystemExit as e:
        refused = "لا يُنشر شيء" in str(e)
    check(f"إصدارٌ {why} من المنشور: لا يُنشر شيء", refused
          and json.loads(STORE["latest.json"])["version"] == "9.0.1")

# ── 3) إصدارٌ جديد: يُنشر، وتبقى آخر حزمتين ──
VER["v"] = "9.0.2"
pu.main([])
jups = sorted(n for n in STORE if n.endswith(".jup"))
check("إصدارٌ أحدث يُنشر، والأقدم من الحزمتين الأخيرتين يُحذف",
      json.loads(STORE["latest.json"])["version"] == "9.0.2"
      and jups == ["jadeite_update_9.0.1.jup", "jadeite_update_9.0.2.jup"],
      jups)

# ── 4) البرنامج في كل مصنع: يعرف ويحمّل ويتحقق ──
from services import update_channel as uc  # noqa: E402
uc._allowed = lambda u: (u.startswith(URL), "")      # الفحص على http محلي
config.APP_VERSION = "9.0.1"
VER["v"] = "9.0.1"
from services import updater  # noqa: E402
updater.current_version = lambda: "9.0.1"
info = uc.check()
check("البرنامج يقرأ البيان: يوجد إصدارٌ أحدث (9.0.2)",
      info["newer"] and info["version"] == "9.0.2"
      and info["url"].endswith("/app-updates/jadeite_update_9.0.2.jup"), info)
path = uc.download(info["url"], info["sha256"])
check("ويحمّل الحزمة ويطابق بصمتها",
      hashlib.sha256(open(path, "rb").read()).hexdigest() == info["sha256"])
STORE["jadeite_update_9.0.2.jup"] = STORE["jadeite_update_9.0.2.jup"][:-5] + b"XXXXX"
try:
    uc.download(info["url"], info["sha256"])
    rejected = False
except ValueError as e:
    rejected = "لا تطابق" in str(e)
check("وحزمةٌ معدَّلة تُرفض ولا تُثبَّت", rejected)

check("البيان بلا ذاكرة في شبكة التوزيع (يُرى فور نشره)، والحزمة تُحفظ طويلاً",
      META.get("latest.json") == "max-age=0"
      and META.get("jadeite_update_9.0.2.jup") == "max-age=31536000", META)
STALE["latest.json"] = json.dumps({"version": "9.0.1",
                                   "url": "jadeite_update_9.0.1.jup",
                                   "sha256": "x"}).encode()
info2 = uc.check()
check("نسخةٌ قديمة من البيان في ذاكرة شبكة التوزيع لا تُخفي التحديث عن المصنع",
      info2["version"] == "9.0.2" and info2["newer"], info2)
STALE["latest.json"] = None

# ── 4ب) أعطال النشر: لا يصل المصانعَ شيءٌ ناقص أبداً ──
from services import update_publish as up, update_sign  # noqa: E402
PKG = {}


def pkg(v):
    """ملف تحديثٍ حقيقي بإصدار v (يُبنى مرةً)."""
    if v not in PKG:
        VER["v"] = v
        PKG[v] = make_update.build(str(OUT))["path"]
    return PKG[v]


def live():
    return json.loads(STORE["latest.json"])["version"]


updater.current_version = lambda: "9.0.3"
before = live()
FAULT["bucket"] = True
try:
    up.publish_package(pkg("9.0.3"), URL, KEY)
    e1 = ""
except ValueError as e:
    e1 = str(e)
FAULT["bucket"] = False
check("مساحة التخزين غير موجودة: رسالة واضحة بالحل، والمصانع لا تُبلَّغ بشيء",
      "غير موجودة" in e1 and "Public" in e1 and live() == before, e1)
try:
    up.publish_package(pkg("9.0.3"), URL, "wrong-key")
    e2 = ""
except ValueError as e:
    e2 = str(e)
check("مفتاح الخدمة خاطئ: رسالة واضحة، ولا شيء يُنشر",
      "مفتاح الخدمة" in e2 and live() == before, e2)
FAULT["drop_jup"] = True
try:
    up.publish_package(pkg("9.0.3"), URL, KEY)
    e3 = ""
except Exception as e:  # noqa: BLE001
    e3 = f"{type(e).__name__}: {e}"
FAULT["drop_jup"] = False
check("انقطع الإنترنت أثناء رفع الحزمة: يتوقف النشر قبل الإعلان — المصانع لا"
      " ترى تحديثاً ناقصاً", e3 != "" and live() == before, e3)
FAULT["delete"] = True
r4 = up.publish_package(pkg("9.0.3"), URL, KEY)
FAULT["delete"] = False
check("تعذّر حذف الحزم القديمة وحده: النشر يتمّ وتُذكر ملاحظة (يُحذف في النشر التالي)",
      live() == "9.0.3" and "تعذّر حذف" in r4.get("warn", ""), r4)
updater.current_version = lambda: "9.0.4"
try:
    up.publish_package(pkg("9.0.3"), URL, KEY)
    e5 = ""
except ValueError as e:
    e5 = str(e)
check("ملفٌ غير المثبَّت على الجهاز (لم يُجرَّب): يُرفض", "ثبّته وجرّبه" in e5, e5)
updater.current_version = lambda: "9.0.3"
try:
    up.publish_package(pkg("9.0.3"), URL, KEY)
    e6 = ""
except ValueError as e:
    e6 = str(e)
check("نشر الإصدار نفسه مرتين: يُرفض", "لا يُنشر شيء" in e6, e6)
r7 = up.publish_package(pkg("9.0.4"), URL, KEY, require_running=False)
jups = sorted(n for n in STORE if n.endswith(".jup"))
check("بعد الأعطال: النشر التالي سليم وتبقى آخر حزمتين", live() == "9.0.4"
      and jups == ["jadeite_update_9.0.3.jup", "jadeite_update_9.0.4.jup"],
      (r7, jups))
updater.current_version = lambda: "9.0.1"

# ── 5) الشريط في النافذة الرئيسية ──
from ui.widgets import update_banner as ub  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
FIRED = []
uc.start_background_check = lambda delay=0.0, on_done=None: FIRED.append(delay)
win = MainWindow({"username": "admin", "full_name": "المدير",
                  "role": "admin", "is_super": True})
win._upd_last = time.time()        # الفحص الدوري يُختبر وحده في آخر القسم
win.resize(1400, 900)
win.show()
app.processEvents()
banner = win.update_banner
strip = win._sb_user.parent()
for _ in range(5):
    app.processEvents()
TOP = win.stack.mapTo(win, QtCore.QPoint(0, 0)).y()
check("بلا تحديثٍ منشور أحدث: لا بند", banner.isHidden())
check("5.12.99: البند في الشريط السفلي لا شريطٌ أعلى البرنامج",
      banner.parent() is strip and banner._strip is strip, banner.parent())
TRAY = []
win._ensure_tray = lambda: type("T", (), {
    "isVisible": lambda s: True, "show": lambda s: None,
    "showMessage": lambda s, *a: TRAY.append(a)})()
w0 = win.btn_update.width()
uc._state.update({"checked": True, "available": True,
                  "info": dict(info, newer=True), "error": ""})
win._update_tick()
for _ in range(5):
    app.processEvents()
check("يوجد أحدث: «⬆ تحديث جديد 9.0.2» ذهبيّاً في الشريط السفلي",
      not banner.isHidden() and banner.text() == "⬆ تحديث جديد 9.0.2"
      and "#8B6914" in banner.styleSheet(), banner.text())
check("ولا تنزاح الشاشة إلى أسفل (لا صفّ جديد أعلاها)",
      win.stack.mapTo(win, QtCore.QPoint(0, 0)).y() == TOP, TOP)
check("وزرّ «⬆ تحديث» في الشريط العلوي يتلوّن بنصّه نفسه (لا يطول)",
      win.btn_update.text() == "⬆ تحديث"
      and win.btn_update.objectName() == "updateReady"
      and "9.0.2" in win.btn_update.toolTip()
      and win.btn_update.width() == w0,
      (win.btn_update.text(), win.btn_update.width(), w0))
win._update_tick()
check("ولا إشعار ويندوز ولا نافذة تقفز", TRAY == [], TRAY)
check("التلميح يقول ما يجري", "9.0.2" in banner.toolTip()
      and "انقر" in banner.toolTip(), banner.toolTip())
CALLED = []
win._online_update = lambda i: CALLED.append(i["version"])
banner.click()
check("النقر على البند يحمّل ويثبّت الإصدار الجديد", CALLED == ["9.0.2"],
      CALLED)
win._upd_lit = ""
uc._state.update({"available": True, "info": dict(info, newer=True)})
win._update_tick()
uc._state.update({"available": False, "info": dict(info, newer=False)})
win._update_tick()
app.processEvents()
check("بعد التحديث (لا أحدث): يختفي البند", banner.isHidden())
for wd in (1024, 1280):
    win.resize(wd, 768)
    uc._state.update({"available": True, "info": dict(info, newer=True)})
    banner.version = ""
    win._update_tick()
    for _ in range(6):
        app.processEvents()
    vis = [w for w in strip.findChildren(QtWidgets.QWidget)
           if w.isVisible() and w.parent() is strip
           and isinstance(w, (QtWidgets.QLabel, QtWidgets.QPushButton))]
    over = [(a.objectName(), b.objectName()) for a in vis for b in vis
            if a is not b and a.geometry().intersects(b.geometry())]
    check(f"عرض {wd}: البند ظاهرٌ ولا يتداخل مع غيره",
          not banner.isHidden() and not over, over)
win.resize(1400, 900)
uc._state.update({"available": False, "info": dict(info, newer=False)})
win._update_tick()
FIRED.clear()
win._upd_last = time.time() - ub.CHECK_EVERY_MIN * 60 - 1
win._update_tick()
check("يفحص وحده كل ساعة", FIRED == [0.0], FIRED)

# ── 6) زرّ «📤 نشر» في برنامج المدير ──
import ui.main_window as mwin  # noqa: E402
MSG = []
mwin.ask = lambda *a, **k: MSG.append(("ask", a[1])) or True
mwin.info = lambda *a, **k: MSG.append(("info", a[1]))
mwin.err = lambda *a, **k: MSG.append(("err", a[1]))
mwin.warn = lambda *a, **k: MSG.append(("warn", a[1]))
check("الزرّ ظاهرٌ في نسخة المدير (فيها مفتاح الخدمة)",
      not win.btn_publish.isHidden())
PICK = {"p": ""}
QtWidgets.QFileDialog.getOpenFileName = staticmethod(
    lambda *a, **k: (PICK["p"], ""))
updater.current_version = lambda: "9.0.5"
PICK["p"] = pkg("9.0.6")
MSG.clear()
win.do_publish_update()
check("ملفٌ غير المثبَّت: تنبيه «ثبّته وجرّبه أولاً» ولا نشر",
      MSG and MSG[-1][0] == "warn" and "ثبّته على هذا الجهاز" in MSG[-1][1]
      and live() == "9.0.4", MSG)
PICK["p"] = pkg("9.0.5")
MSG.clear()
win.do_publish_update()
check("الملف المجرَّب: تأكيدٌ ثم نشرٌ لكل المشتركين ورسالة «تم النشر» بالحجم والمساحة",
      [m[0] for m in MSG] == ["ask", "info"] and "9.0.5" in MSG[0][1]
      and "تم نشر الإصدار 9.0.5" in MSG[1][1] and live() == "9.0.5", MSG)
from core import app_config as _ac  # noqa: E402
check("5.12.99: النشر بلا مفتاحٍ يُولَّد ولا رمز استرداد",
      update_sign.transition_key() is None and not (
          pathlib.Path(str(_ac.USER_DIR)) / update_sign.PRIVATE).exists())
MSG.clear()
win.do_publish_update()
check("الضغط مرةً ثانية: «منشورٌ أصلاً» ولا شيء يُرفع", MSG
      and MSG[-1][0] == "info" and "منشورٌ أصلاً" in MSG[-1][1], MSG)
FAULT["drop_jup"] = True                     # انقطع الاتصال أثناء الرفع
updater.current_version = lambda: "9.0.7"
PICK["p"] = pkg("9.0.7")
MSG.clear()
win.do_publish_update()
FAULT["drop_jup"] = False
check("انقطع الاتصال أثناء الرفع: رسالة خطأ واضحة والمصانع لم تُبلَّغ بشيء",
      MSG and MSG[-1][0] == "err" and "لم يكتمل النشر" in MSG[-1][1]
      and live() == "9.0.5", MSG)
PICK["p"] = ""
MSG.clear()
win.do_publish_update()
check("إلغاء اختيار الملف: لا شيء", MSG == [])
os.environ.pop("SUPABASE_SERVICE_KEY", None)  # كجهاز مصنع: لا مفتاح أبداً
from core import app_config  # noqa: E402
EMPTY = pathlib.Path(T) / "factory.env"
EMPTY.write_text(f"SUPABASE_URL={URL}\n", encoding="utf-8")
app_config.ENV_FILE = EMPTY
app_config._cache = None
win2 = MainWindow({"username": "u", "full_name": "مصنع", "role": "admin"})
check("نسخة المصنع (بلا مفتاح الخدمة): لا زرّ نشر", win2.btn_publish.isHidden())

# ── 7) المدير العام بلا مفتاح محفوظ: يلصقه في برنامجه مرةً ويُحفظ على جهازه ──
ENVF = pathlib.Path(T) / "manager.env"
ENVF.write_text(f"SUPABASE_URL={URL}\n", encoding="utf-8")
app_config.env_write_target = lambda: ENVF
app_config.ENV_FILE = ENVF
KEYF = pathlib.Path(T) / "user" / "publish.key"
app_config.PUBLISH_KEY_FILE = KEYF
app_config._cache = None
win3 = MainWindow({"username": "boss", "full_name": "المدير العام",
                   "role": "super_admin", "is_super": True})
check("المدير العام: زرّ «📤 نشر» ظاهرٌ ولو لم يُحفظ المفتاح بعد",
      not win3.btn_publish.isHidden())
import ui.publish_key_dialog as pkd  # noqa: E402
TYPED = [{"url": "", "key": "wrong-key-xxxxxxxxxxxxxxxxxxxxxxx"},
         {"url": "", "key": KEY}]
ASKED_URL = []
pkd.ask_service_key = lambda parent=None, need_url=False: (
    ASKED_URL.append(need_url) or (TYPED.pop(0) if TYPED else None))
FAULT["bucket"] = True                       # والمساحة غير موجودة بعد
updater.current_version = lambda: "9.0.8"
PICK["p"] = pkg("9.0.8")
MSG.clear()
win3.do_publish_update()
kinds = [m[0] for m in MSG]
check("مفتاحٌ خاطئ: «غير صحيح» ويُطلب ثانيةً — ثم الصحيح: «تم ربط النشر» ويُحفظ"
      " على هذا الجهاز وحده (ملفٌّ مستقل لا يمسّ إعدادات السحابة)",
      kinds[:2] == ["warn", "info"]
      and "غير صحيح" in MSG[0][1] and "تم ربط النشر" in MSG[1][1]
      and json.loads(KEYF.read_text(encoding="utf-8"))["key"] == KEY
      and "SERVICE" not in ENVF.read_text(encoding="utf-8")
      and ASKED_URL == [False, False], (MSG, ASKED_URL))
check("المساحة غير موجودة: يعرض إنشاءها ويُنشئها عامّة القراءة",
      CREATED and CREATED[-1]["public"] is True and "ask" in kinds
      and "غير موجودة" in MSG[kinds.index("ask")][1], (CREATED, MSG))
check("ثم ينشر الملف المجرَّب لكل المشتركين", live() == "9.0.8"
      and MSG[-1][0] == "info" and "تم نشر الإصدار 9.0.8" in MSG[-1][1], MSG)
MSG.clear()
TYPED[:] = [{"url": "", "key": "should-not-be-asked-xxxxxxxxxxxx"}]
updater.current_version = lambda: "9.0.9"
PICK["p"] = pkg("9.0.9")
win3.do_publish_update()
check("المرة التالية: لا يُطلب المفتاح ثانيةً — ينشر مباشرة", TYPED
      and [m[0] for m in MSG] == ["ask", "info"] and live() == "9.0.9", MSG)
TYPED[:] = []
MSG.clear()
app_config.save_publish_key("")
PICK["p"] = pkg("9.0.9")
win3.do_publish_update()
check("إلغاء لصق المفتاح: لا شيء يُنشر ولا يُحفظ", live() == "9.0.9"
      and not any(m[0] == "info" for m in MSG), MSG)

# ── 8) جهاز المدير يدخل بالحساب المحلي: لا رابط سحابة ولا مفتاح ──
os.environ.pop("SUPABASE_URL", None)
LOCALENV = pathlib.Path(T) / "local.env"
LOCALENV.write_text("# بلا إعدادات سحابة\n", encoding="utf-8")
app_config.ENV_FILE = LOCALENV
app_config.save_publish_key("")
app_config._cache = None
check("بلا إعدادات سحابة: لا رابط ولا مفتاح", up.creds() == ("", ""),
      up.creds())
TYPED[:] = [{"url": URL + "/rest/v1/", "key": KEY}]
ASKED_URL.clear()
updater.current_version = lambda: "9.1.0"
PICK["p"] = pkg("9.1.0")
MSG.clear()
win3.do_publish_update()
check("الربط يطلب رابط المشروع مع المفتاح (مرةً) ويحفظهما على هذا الجهاز وحده",
      ASKED_URL == [True] and up.creds() == (URL, KEY)
      and json.loads(KEYF.read_text(encoding="utf-8")) == {"url": URL,
                                                             "key": KEY},
      (ASKED_URL, up.creds()))
check("ثم ينشر", live() == "9.1.0" and MSG and MSG[-1][0] == "info"
      and "تم نشر الإصدار 9.1.0" in MSG[-1][1], MSG)
import io  # noqa: E402
import zipfile  # noqa: E402
zf = zipfile.ZipFile(io.BytesIO(STORE["jadeite_update_9.1.0.jup"]))
srcs = [n for n in zf.namelist() if n.endswith("services/update_source.json")]
src_url = json.loads(zf.read(srcs[0]))["url"] if srcs else ""
check("الحزمة المنشورة تحمل «عنوان التحديثات» (الرابط وحده بلا أي مفتاح)",
      src_url == URL and KEY.encode() not in STORE["jadeite_update_9.1.0.jup"],
      srcs)
fc = pathlib.Path(PICK["p"]).with_name("jadeite_update_9.1.0_factories.jup")
check("ونسخةٌ للمصانع غير المربوطة بجوار الملف، وذكرها في رسالة «تم النشر»",
      fc.exists() and fc.read_bytes() == STORE["jadeite_update_9.1.0.jup"]
      and fc.name in MSG[-1][1], (fc, MSG[-1][1][-160:]))
check("وتثبيت الحزمة المنشورة سليم (بنيتها وإصدارها كما هي)",
      updater.inspect(str(fc))["version"] == "9.1.0"
      and updater.inspect(str(fc))["files"]
      == updater.inspect(PICK["p"])["files"] + 1)    # «عنوان التحديثات» وحده
check("وبلا توقيع (أُلغي) — والبيان بلا مفتاح", update_sign.signer(
    fc.read_bytes()) is None and not json.loads(STORE["latest.json"])["key"])

# ── 9) مصنعٌ بلا إعدادات سحابة: يعرف عنوان التحديثات من الحزمة المثبّتة ──
UD = pathlib.Path(T) / "factory_user"
UD.mkdir(exist_ok=True)
app_config.USER_DIR = UD
check("قبل تثبيت حزمةٍ منشورة: لا عنوان (لا فحص)", uc.manifest_url() == "")
here = pathlib.Path(uc.__file__).resolve().with_name("update_source.json")
try:
    here.write_text(json.dumps({"url": "https://abcd.supabase.co"}),
                    encoding="utf-8")
    m1 = uc.manifest_url()
finally:
    here.unlink()
check("بعد تثبيتها: يقرأ «يتوفّر تحديث» من عنوانها",
      m1 == "https://abcd.supabase.co/storage/v1/object/public/app-updates/"
            "latest.json", m1)
check("ويحفظ العنوان في مجلد المستخدم — فيبقى ولو ثُبّتت بعده حزمةٌ بلا عنوان",
      uc.manifest_url() == m1 and (UD / "update_source.json").exists())
check("ولا يقبل عنواناً غير مشفّر", (UD / "update_source.json").write_text(
      json.dumps({"url": "http://evil.example"}), encoding="utf-8") > 0
      and uc.manifest_url() == "")

srv.shutdown()
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
