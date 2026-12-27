# -*- coding: utf-8 -*-
"""الفتح والدخول بلا تأخير على أي جهاز (5.12.116).

    python3 tools/check_fast_start.py

شكوى صاحب النظام: «يتأخر الفتح … والرسوم … لا تأخير في الدخول». يُفحص:
  1) الدخول: طلبات الخادم معاً لا متتابعة — وعلى إنترنتٍ بطيء يُفتح من
     بيانات الجهاز بعد أربع ثوانٍ لا بعد نصف دقيقة، بلا أي تساهل: كلمة
     المرور الخاطئة والحساب الموقوف والجهاز الزائد تبقى مرفوضة.
  2) بعد تحديثٍ من داخل البرنامج: الملفات تُترجم مرةً لا في كل فتح.
  3) شاشة الدخول: محرّك المشهد الثقيل لا يُحمَّل لجهازٍ لا يعرضه، والحقول
     تظهر في أقل من ثانية، والنظام بعد الدخول كذلك.
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
    os.environ.pop(k, None)
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:400]}"), flush=True)


# ══════════ خادمٌ وهمي ══════════
S = {"delay": 0.0, "pw": "Shop-1", "salt": "ab" * 16, "active": True,
     "plan_err": "", "hits": [], "name": "المحل"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(
            int(self.headers.get("Content-Length") or 0)) or b"{}")
        fn = self.path.rsplit("/", 1)[1]
        S["hits"].append(fn)
        time.sleep(S["delay"])
        code, out = 200, None
        if fn == "auth_salt":
            out = S["salt"]
        elif fn == "auth_login2":
            from services.auth import ITER
            want = hashlib.pbkdf2_hmac("sha256", S["pw"].encode(),
                                       bytes.fromhex(S["salt"]), ITER).hex()
            out = [{"username": "shop", "full_name": S["name"],
                    "role": "factory", "tenant_id": "",
                    "is_active": S["active"]}] \
                if body.get("p_proof") == want else []
        elif fn == "auth_plan":
            if S["plan_err"]:
                code, out = 400, {"message": S["plan_err"]}
            else:
                out = []
        elif fn == "auth_profile":
            out = None
        else:
            code, out = 404, {"message": "no function"}
        b = json.dumps(out).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
        except OSError:
            pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
T = tempfile.mkdtemp(prefix="fast_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["SUPABASE_URL"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test_only"
import ui.widgets.gate3d_stage as g3  # noqa: E402
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import cloud_auth as ca  # noqa: E402

ca.CACHE = pathlib.Path(T) / "auth_cache.json"


def go(pw=None):
    """(الجلسة أو رسالة الرفض، الثواني)."""
    S["hits"].clear()
    t = time.time()
    try:
        r = ca.login("shop", pw or S["pw"])
    except Exception as e:                       # noqa: BLE001
        r = str(e)
    return r, time.time() - t


def until(fn, sec=6):
    end = time.time() + sec
    while time.time() < end:
        if fn():
            return True
        time.sleep(.05)
    return False


print("── 1) الدخول")
S["delay"] = 0.4
r, first = go()
check("أول دخولٍ على الجهاز يتحقق من الخادم كالمعتاد",
      isinstance(r, dict) and r["online"], r)
r, again = go()
check("والدخول بعده: الطلبات معاً — أسرع من النصف "
      f"({first:.1f} ث ← {again:.1f} ث)",
      isinstance(r, dict) and r["online"] and again < first / 2
      and again < 1.0 and "auth_salt" not in S["hits"], (r, first, again))
r, _s = go("wrong")
check("كلمة المرور الخاطئة مرفوضة", isinstance(r, str)
      and "غير صحيحة" in r, r)
S["plan_err"] = "تجاوز الحساب عدد الأجهزة المسموح"
r, _s = go()
check("والجهاز الزائد يُرفض برسالته", isinstance(r, str)
      and "الأجهزة" in r, r)
S["plan_err"], S["active"] = "", False
r, _s = go()
check("والحساب الموقوف يُرفض", isinstance(r, str) and "موقوف" in r, r)
S["active"] = True
go()

S["delay"], S["name"] = 6.0, "المحل الجديد"
r, slow = go()
check(f"إنترنت بطيء: يُفتح من بيانات الجهاز في {slow:.1f} ث (كان ينتظر "
      "كل طلبٍ وحده)", isinstance(r, dict) and not r["online"]
      and slow < ca.FAST_WAIT + 1.5, (r, slow))
check("ويكتمل التحقق في الخلفية ويُحفظ", until(
    lambda: isinstance(r, dict) and r["online"]
    and ca._cache_get("shop")["full_name"] == "المحل الجديد", 9), r)
old = S["pw"]
S["pw"], S["delay"] = "Shop-2", 4.6
r, _s = go(old)
check("كلمة مرورٍ تغيّرت والخادم متأخر: القديمة لا تفتح بعد وصول الجواب",
      until(lambda: ca._cache_get("shop")["password_hash"] == "", 8),
      ca._cache_get("shop"))
S["delay"] = 0
r, _s = go(old)
check("فتُرفض", isinstance(r, str) and "غير صحيحة" in r, r)
r, _s = go("Shop-2")
check("والجديدة تفتح", isinstance(r, dict) and r["online"], r)
c = ca._cache_read()
c["users"]["shop"]["cached_at"] = time.time() - 40 * 86400
ca._cache_write(c)
S["delay"] = 5.0
r, _s = go("Shop-2")
check("ومن مضى عليه 30 يوماً بلا تحقق لا يُفتح له قبل جواب الخادم",
      isinstance(r, dict) and r["online"], r)
S["delay"] = 0

print("── 2) الفتح بعد تحديثٍ من داخل البرنامج")
code = pathlib.Path(T) / "app_code"
for d in ("core", "ui", "services", "models", "database", "reports"):
    if (ROOT / d).is_dir():
        shutil.copytree(ROOT / d, code / d,
                        ignore=shutil.ignore_patterns("__pycache__"))
for f in ROOT.glob("*.py"):
    shutil.copy2(f, code / f.name)
RUN = ("import sys,time;sys.frozen=True;sys.dont_write_bytecode=True;"
       f"sys.path.insert(0,{str(ROOT)!r});import code_overlay as o;"
       f"o.install({str(code)!r});t=time.time();import services.crash_guard;"
       "import config;import ui.gate_window, ui.main_window as m;"
       "print('T',round(time.time()-t,2),m.__file__)")
env = dict(os.environ, JADEITE_GATE3D="off")


def launch():
    p = subprocess.run([sys.executable, "-c", RUN], env=env, cwd=T,
                       capture_output=True, text=True, timeout=60)
    line = [x for x in p.stdout.splitlines() if x.startswith("T ")]
    return (float(line[0].split()[1]), str(code) in line[0]) if line \
        else (0, p.stderr[-400:])


a, b = launch(), launch()
check(f"الملفات تُترجم مرةً واحدة: {a[0]} ث ← {b[0]} ث في كل فتحٍ بعدها",
      a[1] is True and b[1] is True and 0 < b[0] < a[0] * 0.6
      and any(code.rglob("main_window.*.pyc")), (a, b))

print("── 3) شاشة الدخول")
p = subprocess.run([sys.executable, "-c", (
    f"import sys;sys.path.insert(0,{str(ROOT)!r});"
    "import ui.widgets.gate3d_stage as g;"
    "print('ENG', any('WebEngine' in m for m in sys.modules), g._web,"
    " g.why_not())")], env=env, cwd=T, capture_output=True, text=True,
    timeout=60)
check("جهازٌ لا يعرض المشهد الثقيل لا يُحمَّل له محرّكه",
      "ENG False None" in p.stdout, p.stdout + p.stderr[-300:])


class Mem(dict):
    def value(self, k, d=None):
        return self.get(k, d)

    def setValue(self, k, v):
        self[k] = v

    def sync(self):
        pass


mem = Mem()
_m, g3._memory = g3._memory, lambda: mem
_f, g3.forced = g3.forced, lambda: False
r1 = g3.note_speed(5.0, 0.5)
r2 = g3.note_speed(1.0, 0.5)
r3, r4 = g3.note_speed(5.0, 0.5), g3.note_speed(2.0, 2.2)
check("بطءٌ عابر لا يُغيّر المشهد، وتكرارُه مرتين ينقله للخفيف",
      (r1, r2, r3, r4) == (False, False, False, True)
      and mem.get("failed_reason"), (r1, r2, r3, r4, mem))
g3._memory, g3.forced = _m, _f

os.environ["JADEITE_GATE3D"] = "off"
from ui import gate_window as gw  # noqa: E402
from ui.widgets import gold_stage  # noqa: E402

gold_stage.animations_on = gw.animations_on = lambda: True


def pump(fn, sec):
    t = time.time()
    while time.time() - t < sec:
        app.processEvents()
        if fn():
            return time.time() - t
        time.sleep(.002)
    return 99


g = gw.GateWindow()
g.on_signed_in = lambda s: None
g.show()
g.prepare([])
s1 = pump(lambda: g._card_shown and g.card.isVisible()
          and g._card_in.state() == 0 and g._intro.state() == 0, 6)
check(f"الحقول جاهزةٌ مكتملة بعد {s1:.2f} ث من ظهور البوابة", s1 < 1.4, s1)
done = []
g._name = "محمد"
t = time.time()
g.hand_off(lambda: done.append(time.time() - t))
pump(lambda: done, 5)
check(f"ومن نجاح الدخول إلى بناء النظام {done[0] if done else 99:.2f} ث",
      done and done[0] < 0.8, done)
check("وظهور النظام فوقها أقل من نصف ثانية", main.REVEAL_MS <= 400,
      main.REVEAL_MS)
g.finish()

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
srv.shutdown()
shutil.rmtree(T, ignore_errors=True)
sys.stdout.flush()
os._exit(1 if BAD else 0)
