"""تحديث الرابط في الخلفية بـ«طرقة» فارغة من جهاز المصنع (5.12.28) — جانب الجهاز.

    python3 tools/check_link_push.py
    (وعامل الجوال في متصفحٍ حقيقي: node tools/offline/e2e_push.cjs <مجلد>)

* التوقيع (P-256 · ES256) بلا مكتبة: يتحقّق منه مقابلٌ مستقل (cryptography)
  ويتحقّق هو من توقيع المقابل، والتوقيع المعدَّل مرفوض.
* مفتاح الرابط يُولَّد مرةً ويبقى؛ والعام يُعطى للجوال من `push/key`.
* تسجيل الجوال: خدمات إشعارات المتصفحات وحدها (لا عنوانٌ آخر أبداً)، والتسجيل
  المكرَّر لا يكتب في القاعدة (فلا يطرق الجوالات بلا داع)، والإلغاء يزيله.
* الطرقة فارغة تماماً (لا بيانات)، بـTTL يوماً و«Urgency: high» و«Topic»
  واحد، وتوقيع VAPID صحيح لعنوان الخدمة، و«sub» عامٌّ لا يدلّ على المصنع.
* جوالٌ ألغى (410/404) يُزال؛ وخدمةٌ لا تردّ لا تُسقط الجوال.
* التوقيت: طرقةٌ مع تشغيل البرنامج، ومع كل حركة — والمتتالية تُجمع (طرقةٌ كل
  `MIN_GAP` على الأكثر والأخيرة لا تفوت)، وطرقةٌ ثانية بعد التشغيل.
* حارس الرابط ينادي الطرقة في فحصه الدوري.
"""
import base64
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
T = tempfile.mkdtemp(prefix="link_push_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import link_keeper as lk  # noqa: E402
from services import link_push as lp  # noqa: E402
from services import models_web as mw  # noqa: E402
from services import p256  # noqa: E402

OK, BAD = [], []
# 5.12.30: الطرقات موقوفة في البرنامج (لا إشعارات) — تُختبر هنا مفعّلةً ليبقى
# الكود سليماً إن أُعيد، ثم يُختبر الإيقاف نفسه في آخر الفحص
lp.ENABLED = True


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# ── 1) التوقيع ──
d = p256.new_private()
pub = p256.public_bytes(d)
sig = p256.sign(d, b"knock")
check("التوقيع: 64 بايت خام والنقطة العامة 65 بايت على المنحنى",
      len(sig) == 64 and len(pub) == 65 and pub[0] == 4
      and p256.on_curve(p256.point_from_bytes(pub)))
check("وتوقيعٌ حتميّ (RFC 6979): الرسالة نفسها ← التوقيع نفسه",
      p256.sign(d, b"knock") == sig)
check("يتحقّق من نفسه ويرفض المعدَّل", p256.verify(pub, b"knock", sig)
      and not p256.verify(pub, b"knockX", sig)
      and not p256.verify(pub, b"knock", sig[:-1] + bytes([sig[-1] ^ 1])))
try:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    pk = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), pub)
    pk.verify(utils.encode_dss_signature(int.from_bytes(sig[:32], "big"),
                                         int.from_bytes(sig[32:], "big")),
              b"knock", ec.ECDSA(hashes.SHA256()))
    der = ec.derive_private_key(d, ec.SECP256R1()).sign(
        b"other", ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(der)
    cross = p256.verify(pub, b"other", r.to_bytes(32, "big")
                        + s.to_bytes(32, "big"))
    check("مقابلٌ مستقل (cryptography) يقبل توقيعنا ونقبل توقيعه", cross)
except ImportError:
    print("  · (cryptography غير موجودة — تُخطّى المقابلة المستقلة)")

# ── 2) خادم طرقٍ محلي يقوم مقام خدمة الإشعارات ──
GOT = []
REPLY = {"code": 201}


class Push(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        GOT.append({"path": self.path, "h": dict(self.headers), "b": body})
        code = REPLY["code"](self.path) if callable(REPLY["code"]) \
            else REPLY["code"]
        self.send_response(code)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Push)
threading.Thread(target=srv.serve_forever, daemon=True).start()
EP = f"http://127.0.0.1:{srv.server_address[1]}"
lp.TEST_HOSTS.add("127.0.0.1")

with db() as c:
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
BASE = f"/{mw.PREFIX}/{TOK}"


def call(method, path, body=None):
    r = mw._handle(method, [TOK] + [p for p in path.split("/") if p], {},
                   {"User-Agent": "Test Phone"},
                   json.dumps(body).encode() if body is not None else None)
    try:
        j = json.loads(r["body"])
    except Exception:  # noqa: BLE001
        j = None
    return r["code"], j, r.get("headers", {})


code, j, h = call("GET", "push/key")
k1 = (j or {}).get("k", "")
check("push/key: مفتاح الرابط العام (نقطةٌ غير مضغوطة) — ولا يُحفظ على الجوال",
      code == 200 and len(b64d(k1)) == 65 and b64d(k1)[0] == 4
      and h.get("X-MW-Offline") == "no", (code, j))
code, j, _h = call("GET", "push/key")
check("والمفتاح ثابتٌ لا يتغيّر بين الطلبات", (j or {}).get("k") == k1)

for bad in ("http://evil.example/x", "https://evil.example/x",
            "file:///etc/passwd", "https://fcm.googleapis.com.evil.io/x"):
    code, j, _h = call("POST", "push/sub", {"endpoint": bad, "keys": {}})
    if code != 400:
        break
check("لا يُقبل إلا عنوان خدمة إشعارات معروفة (لا يطرق الجهاز عنواناً آخر)",
      code == 400 and not lp.count(), (bad, code))
check("وخدمات المتصفحات مقبولة (Google · Apple · Mozilla)",
      lp.allowed("https://fcm.googleapis.com/fcm/send/abc")
      and lp.allowed("https://web.push.apple.com/QOx")
      and lp.allowed("https://updates.push.services.mozilla.com/wpush/v2/x"))

SUB1 = {"endpoint": EP + "/phone1", "keys": {"p256dh": "BP1", "auth": "A1"}}
SUB2 = {"endpoint": EP + "/phone2", "keys": {"p256dh": "BP2", "auth": "A2"}}
code, j, _h = call("POST", "push/sub", SUB1)
check("تسجيل جوال: يُحفظ عند الجهاز الرئيسي", code == 200 and lp.count() == 1,
      (code, j))
ID1 = (j or {}).get("id", "")
check("ويعود للجوال معرّفٌ قصير (لا عنوان اشتراكه)",
      len(ID1) == 16 and ID1 == lp.sub_id(SUB1["endpoint"])
      and "127.0.0.1" not in ID1, j)
v0 = mw.data_version()
time.sleep(0.05)
call("POST", "push/sub", SUB1)
check("وتكراره (كل فتحٍ للرابط) لا يكتب في القاعدة — فلا طرقة بلا داع",
      mw.data_version() == v0 and lp.count() == 1)
call("POST", "push/sub", SUB2)
code, j, _h = call("POST", "push/unsub", {"endpoint": EP + "/phone2"})
check("وإلغاؤه يزيله", code == 200 and lp.count() == 1)
call("POST", "push/sub", SUB2)

# ── 3) الطرقة ──
GOT.clear()
res = lp.send_all("test")
check("الطرقة تصل كل جوال", res["sent"] == 2 and len(GOT) == 2, (res, GOT))
g = GOT[0] if GOT else {"h": {}, "b": b"x"}
hh = {k.lower(): v for k, v in g["h"].items()}
check("فارغةٌ تماماً: لا بيانات فيها أبداً",
      g["b"] == b"" and hh.get("content-length") == "0"
      and "content-encoding" not in hh, hh)
check("تنتظر الجوال يوماً إن كان بلا إنترنت، وتصله والشاشة مطفأة، وطرقةٌ واحدة"
      " تنتظره لا كومة", hh.get("ttl") == "86400"
      and hh.get("urgency") == "high" and hh.get("topic") == lp.TOPIC, hh)
auth = hh.get("authorization", "")
tok = auth.split("t=", 1)[-1].split(",", 1)[0].strip()
kk = auth.split("k=", 1)[-1].strip()
parts = tok.split(".")
ok_sig = len(parts) == 3 and p256.verify(
    b64d(kk), f"{parts[0]}.{parts[1]}".encode(), b64d(parts[2]))
claims = json.loads(b64d(parts[1])) if len(parts) == 3 else {}
check("موقَّعةٌ بمفتاح الرابط (VAPID): التوقيع صحيح والمفتاح نفسه",
      auth.startswith("vapid ") and ok_sig and kk == k1, auth[:80])
check("لعنوان الخدمة نفسها وتنتهي خلال يوم، و«sub» عامٌّ لا يدلّ على المصنع",
      claims.get("aud") == EP and 0 < claims.get("exp", 0) - time.time()
      <= 86400 and claims.get("sub") == lp.SUBJECT
      and "example.com" in lp.SUBJECT, claims)

REPLY["code"] = lambda p: 410 if p.endswith("phone2") else 201
GOT.clear()
res = lp.send_all("gone")
check("جوالٌ ألغى التحديث (410) يُزال، والآخر يبقى",
      res == {"sent": 1, "gone": 1, "failed": 0, "live": 0}
      and lp.count() == 1, res)
REPLY["code"] = 500
res = lp.send_all("down")
check("خدمةٌ لا تردّ (500) لا تُسقط الجوال — يُطرق في المرة التالية",
      res["failed"] == 1 and lp.count() == 1, res)
REPLY["code"] = 201

# ── 3ب) الرابط مفتوح على الجوال: لا طرقة ولا إشعار — يتحدّث مباشرةً ──
call("POST", "push/sub", SUB2)
ID2 = lp.sub_id(SUB2["endpoint"])
mw._wait_change = lambda w: "x"          # لا ينتظر السؤال المعلّق في الفحص
code, _j, _h = mw._handle("GET", [TOK, "ver"], {"w": "a", "p": ID1},
                          {}, None)["code"], None, None
GOT.clear()
res = lp.send_all("live")
check("جوالٌ رابطه مفتوح (سأل «هل تغيّر شيء؟» بمعرّفه): لا يُطرق — يصله الجديد "
      "مباشرةً بلا إشعار، والآخر يُطرق",
      code == 200 and res["live"] == 1 and res["sent"] == 1
      and [g["path"] for g in GOT] == ["/phone2"], (res, GOT))
r = mw._handle("POST", [TOK, "bye"], {"p": ID1}, {}, b"")
GOT.clear()
res = lp.send_all("left")
check("أُغلق الرابط على الجوال (أو انطفأت الشاشة): يُبلَّغ الجهاز فيُطرق من الحركة "
      "التالية فوراً", r["code"] == 204 and res["sent"] == 2
      and res["live"] == 0, (r["code"], res))
mw._handle("GET", [TOK, "ver"], {"w": "a", "p": ID1}, {}, None)
lp._SEEN[ID1] = time.time() - lp.LIVE_SKIP - 1
check("ولو لم يُبلَّغ (انقطع فجأة): يعود يُطرق بعد دقيقةٍ من آخر سؤال",
      not lp.live(SUB1["endpoint"]))
with db() as c:
    lp.remove(c, SUB2["endpoint"])

# ── 4) التوقيت ──
VER = {"v": "a"}
mw.data_version = lambda: VER["v"]


def wait_send():
    end = time.time() + 5
    while lp._STATE["sending"] and time.time() < end:
        time.sleep(0.02)


lp.reset()
GOT.clear()
t0 = 1_000_000.0
r1 = lp.tick(t0)
wait_send()
check("طرقةٌ مع تشغيل البرنامج (يأخذ الجوال ما فاته)", r1 == "start"
      and len(GOT) == 1, (r1, len(GOT)))
lp._STATE["last"] = t0
VER["v"] = "b"
r2 = lp.tick(t0 + 3)
check("حركةٌ بعد 3 ثوانٍ من الطرقة: تنتظر حتى تمضي المهلة (لا طرقة الآن)",
      r2 == "" and lp._STATE["due"] == t0 + lp.MIN_GAP, (r2, lp._STATE))
VER["v"] = "c"
r3 = lp.tick(t0 + 8)
check("وحركةٌ أخرى أثناء الانتظار تُجمع معها (موعدٌ واحد)",
      r3 == "" and lp._STATE["due"] == t0 + lp.MIN_GAP)
GOT.clear()
r4 = lp.tick(t0 + lp.MIN_GAP + 1)
wait_send()
check("ثم طرقةٌ واحدة بالجديد كله — والأخيرة لا تفوت", r4 == "change"
      and len(GOT) == 1, (r4, len(GOT)))
lp._STATE["last"] = t0 + lp.MIN_GAP + 1
r5 = lp.tick(t0 + lp.MIN_GAP + 6)
check("وبلا حركةٍ جديدة لا طرقة", r5 == "")
r6 = lp.tick(t0 + lp.START_AGAIN + 1)
wait_send()
check("وطرقةٌ ثانية بعد التشغيل (إن لم يكن الطريق جاهزاً في الأولى)",
      r6 == "again", r6)
lp._STATE["last"] = t0 + lp.START_AGAIN + 1
VER["v"] = "d"
GOT.clear()
r7 = lp.tick(t0 + lp.START_AGAIN + lp.MIN_GAP + 5)
wait_send()
check("حركةٌ بعد مهلةٍ طويلة: طرقةٌ فورية", r7 == "change" and len(GOT) == 1,
      (r7, len(GOT)))
with db() as c:
    lp.remove(c, EP + "/phone1")
lp.reset()
check("بلا جوالٍ مسجّل لا شيء يُرسل ولا يُقرأ", lp.tick(t0 + 999) == "")

# ── 5) حارس الرابط ينادي الطرقة ──
with db() as c:
    lp.add(c, SUB1)
lp.reset()
lk.link_on = lambda: True
lk.active = lambda: False
lk._server_alive = lambda: True
lk._hold_lid = lambda on: None
lk._STATE.update({"last": time.time(), "route_at": time.time(),
                  "restarting": False, "awake": False})
did = lk.tick()
wait_send()
check("حارس الرابط (كل 5 ثوانٍ) يطرق الجوالات مع أول فحص", "push" in did, did)

# ── 6) 5.12.30: موقوفة — لا إشعارات ولا سؤال أبداً ──
lp.ENABLED = False
lp.reset()
with db() as c:
    lp.ENABLED = True
    lp.add(c, SUB1)
    lp.add(c, SUB2)
    lp.ENABLED = False
GOT.clear()
code, j, _h = call("POST", "push/sub", {"endpoint": EP + "/phone9", "keys": {}})
check("الطرقات موقوفة: لا يُسجَّل جوالٌ جديد", code == 400
      and lp.count() == 2, (code, j, lp.count()))
VER["v"] = "z1"
r = lp.tick(time.time())
check("ولا طرقة مع التشغيل ولا مع الحركات — ويُمسح ما سُجّل من التحديثين"
      " السابقين", r == "" and lp.count() == 0 and not GOT, (r, lp.count(), GOT))
VER["v"] = "z2"
r2 = lp.tick(time.time() + 100)
res = lp.send_all("off")
check("ولو طُلبت طرقة لا يُرسل شيء", r2 == "" and res["sent"] == 0
      and not GOT, (r2, res, GOT))
check("ونافذة الرابط تقول: يتحدّث وحده بصمت بلا إشعارات",
      "بلا إشعاراتٍ ولا سؤال" in lk.status_text(), lk.status_text())
_ui = (ROOT / "services" / "manager_web.py").read_text(encoding="utf-8")
_sw = (ROOT / "services" / "models_web.py").read_text(encoding="utf-8")
check("الرابط لا يسأل عن الإشعارات ولا يشترك فيها أبداً، وعامله لا يُظهر إشعاراً",
      "requestPermission" not in _ui and "pushManager.subscribe" not in _ui
      and "showNotification" not in _sw and ".subscribe(" not in _sw)

srv.shutdown()
print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
