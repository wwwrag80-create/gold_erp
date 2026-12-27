# -*- coding: utf-8 -*-
"""الدخول والمشروع السحابي موقوف (HTTP 540) — 5.12.103.

    python tools/check_paused_login.py

خادمٌ محلي يقوم مقام Supabase: يعمل، ثم يُوقَف المشروع (540)، ثم يتعثّر
بغيره (503 · 599)، ثم يعود:
  * من دخل على هذا الجهاز من قبل يدخل بكلمة مروره والمشروع موقوف — العميل
    والمدير العام — وكلمة المرور الخاطئة والحساب الموقوف يبقيان مرفوضين.
  * أول دخولٍ على جهازٍ جديد: يُقال إن الخدمة متوقفة وما يفعله صاحب النظام،
    لا «كلمة المرور غير صحيحة» ولا «تحقّق من الإنترنت».
  * «فحص الإعدادات» وسطر الحسابات يقولان الحلّ الصحيح: Restore project.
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
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


CODE = {"v": 200}
HITS = []
SALT = "00112233445566778899aabbccddeeff"
PW = {"owner": "Owner#2026", "shop": "Shop#2026", "newbie": "New#2026"}
ROLE = {"owner": "super_admin", "shop": "factory", "newbie": "factory"}


class SB(BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def _send(self, code, obj, raw=None):
        b = raw if raw is not None else json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(
            int(self.headers.get("Content-Length") or 0)) or b"{}")
        fn = self.path.rsplit("/", 1)[1]
        HITS.append(fn)
        if CODE["v"] != 200:
            return self._send(CODE["v"], None, b"<html>Project paused</html>")
        u = body.get("p_username", "")
        if fn == "rpc_version":
            return self._send(200, "3.2.0")
        if fn == "auth_salt":
            return self._send(200, SALT)
        if fn == "auth_login2":
            from services.auth import ITER
            want = hashlib.pbkdf2_hmac("sha256", PW.get(u, "?").encode(),
                                       bytes.fromhex(SALT), ITER).hex()
            if body.get("p_proof") != want:
                return self._send(200, [])
            return self._send(200, [{
                "username": u, "full_name": u, "role": ROLE[u],
                "tenant_id": "", "is_active": True}])
        if fn == "auth_login":
            return self._send(200, [])
        return self._send(404, {"message": "no function"})


srv = ThreadingHTTPServer(("127.0.0.1", 0), SB)
threading.Thread(target=srv.serve_forever, daemon=True).start()
T = tempfile.mkdtemp(prefix="paused_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ["SUPABASE_URL"] = f"http://127.0.0.1:{srv.server_port}"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test_only"
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import cloud_auth, login_flow  # noqa: E402

cloud_auth.CACHE = pathlib.Path(T) / "auth_cache.json"
cloud_auth._retry_pause = lambda s: None


def refused(user, pw, fn=cloud_auth.login):
    try:
        fn(user, pw)
        return ""
    except Exception as e:                                  # noqa: BLE001
        return str(e)


print("── 1) المشروع يعمل: أول دخول يُحفظ على الجهاز")
a, b = cloud_auth.login("owner", PW["owner"]), cloud_auth.login(
    "shop", PW["shop"])
check("المدير العام والعميل يدخلان سحابياً",
      a["online"] and a["is_super"] and b["online"] and not b["is_super"])

print("── 2) المشروع موقوف (540)")
CODE["v"] = 540
HITS.clear()
t0 = time.time()
b = cloud_auth.login("shop", PW["shop"])
check("العميل يدخل بالبيانات المحفوظة على الجهاز",
      b["username"] == "shop" and not b["online"], b)
# 5.12.116: الطلبات الثلاثة تُرسل معاً مرةً واحدة — ولا يُعاد أيٌّ منها
check("بلا محاولاتٍ تؤخّره (الإيقاف ليس عابراً)",
      HITS.count("auth_login2") == 1 and "auth_salt" not in HITS
      and time.time() - t0 < 3, (HITS, time.time() - t0))
check("ويُقال له إن الخدمة متوقفة — بلا تعليمات صاحب النظام",
      "متوقفة" in b["notice"] and "supabase" not in b["notice"].lower(),
      b["notice"])
a = cloud_auth.login("owner", PW["owner"])
check("المدير العام يدخل، ويُقال له الحلّ: Restore project",
      a["is_super"] and not a["online"] and "Restore project" in a["notice"],
      a)
s = login_flow.sign_in("shop", PW["shop"])
check("والدخول كاملاً من البوابة (مساحة الحساب وسنته)",
      s and s["username"] == "shop", s)
e = refused("shop", "wrong")
check("كلمة المرور الخاطئة تبقى مرفوضة", "كلمة المرور غير صحيحة" in e, e)
e = refused("newbie", PW["newbie"])
check("أول دخولٍ على هذا الجهاز: «متوقفة» والحلّ — لا «كلمة المرور خاطئة»",
      "متوقفة" in e and "Restore project" in e and "غير صحيحة" not in e
      and "تحقّق من الاتصال" not in e, e)
e = login_flow._diagnosed("X")
check("ورسالة البوابة لا تزيد عليها «تحقق من الإنترنت»", e == "X", e)

c = cloud_auth._cache_read()
c["users"]["shop"]["is_active"] = False
cloud_auth._cache_write(c)
e = refused("shop", PW["shop"])
check("الحساب الموقوف من الإدارة يبقى موقوفاً", "موقوف" in e
      and "الإدارة" in e, e)
c["users"]["shop"]["is_active"] = True
c["users"]["shop"]["cached_at"] = time.time() - 40 * 86400
cloud_auth._cache_write(c)
e = refused("shop", PW["shop"])
check("وبعد 30 يوماً بلا تحقّق: يُطلب استئناف المشروع لا «الإنترنت»",
      "40" in e and "Restore project" in e and "بالإنترنت" not in e, e)

print("── 3) شاشة الحسابات تقول الحلّ")
import ui.super_admin_screen as sas  # noqa: E402

d = cloud_auth.diagnose()
check("الفحص: الخادم يُوصَل والمشروع موقوف", d["reachable"] and d["paused"],
      d)
check("سطر الحسابات: Restore project", "Restore project" in sas.explain(
    cloud_auth.ProjectPaused("x"), {}) and "Restore project" in sas.explain(
    ValueError("x"), d))
MSG = []
for n in ("warn", "info", "err", "ask"):
    setattr(sas, n, lambda p, m, *a, _n=n, **k: MSG.append((_n, str(m))))
scr = sas.SuperAdminScreen.__new__(sas.SuperAdminScreen)
sas.SuperAdminScreen.check_keys(scr)
check("«فحص الإعدادات»: الحلّ Restore project لا الإنترنت ولا admin_rpc",
      MSG and MSG[0][0] == "warn" and "Restore project" in MSG[0][1]
      and "الإنترنت" not in MSG[0][1] and "admin_rpc" not in MSG[0][1], MSG)
_real = cloud_auth._rpc


def _paused(*_a, **_k):
    raise cloud_auth.ProjectPaused(cloud_auth.PAUSED_MSG)


cloud_auth._rpc = _paused
r = cloud_auth.probe("https://abcd.supabase.co", "sb_publishable_x")
cloud_auth._rpc = _real
check("وتجربة «إعدادات السحابة»: الحلّ نفسه", not r["ok"]
      and "Restore project" in r["message"], r)

print("── 4) تعثّرٌ آخر في الخادم (503 · رمزٌ غير معروف 599)")
c["users"]["shop"]["cached_at"] = time.time()
cloud_auth._cache_write(c)
for code in (503, 530, 599):
    CODE["v"] = code
    HITS.clear()
    b = cloud_auth.login("shop", PW["shop"])
    check(f"{code}: يُعاد مرةً ثم يُدخل بالمحفوظ", not b["online"]
          and HITS.count("auth_login2") == 1
          and HITS.count("auth_salt") == cloud_auth.LOGIN_TRIES - 1,
          (b, HITS))
MSG.clear()
sas.SuperAdminScreen.check_keys(scr)
check("والفحص يقول «انتظر دقيقة»", MSG and "انتظر دقيقة" in MSG[0][1], MSG)

print("── 5) استُؤنف المشروع")
CODE["v"] = 200
b = cloud_auth.login("shop", PW["shop"])
check("الدخول سحابيٌّ كما كان وحده", b["online"] and not b["notice"], b)
e = refused("shop", "wrong")
check("والخاطئة مرفوضة", "غير صحيحة" in e, e)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
