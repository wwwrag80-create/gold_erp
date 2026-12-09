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

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


# ── خادمٌ محلي يقوم مقام تخزين Supabase ──
STORE = {}
KEY = "service-key-for-test"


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
        p = self.path.split("?", 1)[0]
        pre = "/storage/v1/object/public/app-updates/"
        if p.startswith(pre) and p[len(pre):] in STORE:
            return self._send(200, STORE[p[len(pre):]])
        return self._send(400, b'{"error":"not_found"}')

    def do_POST(self):  # noqa: N802
        body = self._body()
        if not self._auth():
            return self._send(403, b'{"error":"denied"}')
        if self.path == "/storage/v1/object/list/app-updates":
            return self._send(200, json.dumps([
                {"name": n, "metadata": {"size": len(b)}}
                for n, b in STORE.items()]).encode())
        pre = "/storage/v1/object/app-updates/"
        if self.path.startswith(pre):
            STORE[self.path[len(pre):]] = body
            return self._send(200, b'{"Key":"ok"}')
        return self._send(404)

    def do_DELETE(self):  # noqa: N802
        body = json.loads(self._body() or b"{}")
        if not self._auth():
            return self._send(403)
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

# ── 5) الشريط في النافذة الرئيسية ──
from ui.widgets import update_banner as ub  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
win = MainWindow({"username": "admin", "full_name": "المدير",
                  "role": "admin", "is_super": True})
win.resize(1400, 900)
win.show()
app.processEvents()
banner = win.update_banner
check("بلا تحديثٍ منشور أحدث: لا شريط", banner.isHidden())
TRAY = []
win._ensure_tray = lambda: type("T", (), {
    "isVisible": lambda s: True, "show": lambda s: None,
    "showMessage": lambda s, *a: TRAY.append(a)})()
uc._state.update({"checked": True, "available": True,
                  "info": dict(info, newer=True), "error": ""})
win._update_tick()
app.processEvents()
check("يوجد أحدث: شريط «يتوفّر تحديث جديد — الإصدار 9.0.2» بزرّي «تحديث الآن» "
      "و«لاحقاً»", not banner.isHidden() and "9.0.2" in banner.text.text()
      and banner.btn_now.text() == "⬆ تحديث الآن"
      and banner.btn_later.text() == "لاحقاً", banner.text.text())
check("وزرّ التحديث في الشريط العلوي يتلوّن", "9.0.2" in win.btn_update.text(),
      win.btn_update.text())
check("وإشعار ويندوز بجوار الساعة", len(TRAY) == 1 and "9.0.2" in TRAY[0][1],
      TRAY)
win._update_tick()
check("ولا يتكرّر إشعار ويندوز كل دقيقة", len(TRAY) == 1, len(TRAY))
banner.btn_later.click()
win._update_tick()
check("«لاحقاً» يخفيه", banner.isHidden())
later = time.time() + ub.SNOOZE_HOURS * 3600 + 5
check("ويعود بعد ساعات (يذكّر حتى يُحدَّث)",
      banner.show_for("9.0.2", now=later) and not banner.isHidden())
CALLED = []
win._online_update = lambda i: CALLED.append(i["version"])
banner.btn_now.click()
check("«⬆ تحديث الآن» يحمّل ويثبّت الإصدار الجديد", CALLED == ["9.0.2"],
      CALLED)
uc._state.update({"available": False, "info": dict(info, newer=False)})
win._update_tick()
check("بعد التحديث (لا أحدث): يختفي الشريط", banner.isHidden())
FIRED = []
uc.start_background_check = lambda delay=0.0, on_done=None: FIRED.append(delay)
win._upd_last = time.time() - ub.CHECK_EVERY_MIN * 60 - 1
win._update_tick()
check("يفحص وحده كل ساعة", FIRED == [0.0], FIRED)

srv.shutdown()
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
