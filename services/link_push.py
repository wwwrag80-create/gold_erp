# -*- coding: utf-8 -*-
"""تحديث الرابط على الجوال في الخلفية — لحظةً بلحظة، بلا سحابة (5.12.28).

**المشكلة**: الجوال يحدّث نسخة الرابط وهو مفتوح فقط. فإن كانت الشاشة
مطفأة أو الرابط مغلقاً لم يصله جديدٌ، وإن أُطفئ جهاز المصنع بعدها فتح المدير
الرابط على آخر ما رآه لا على آخر ما حدث.

**الحل**: مع كل حركةٍ في قاعدة المصنع (وعند تشغيل البرنامج) يرسل جهاز المصنع
«طرقةً» فارغة إلى كل جوالٍ فعّل التحديث في الخلفية — عبر خدمة إشعارات
الجوال نفسها (Google لأندرويد · Apple لآيفون: القناة التي يصل بها إشعار
واتساب والجوال نائم). الطرقة **بلا أي بيانات**: لا رقمٌ ولا اسمٌ ولا نصّ —
توقظ عامل الرابط على الجوال فقط، فيأخذ الجديد **من جهاز المصنع مباشرةً**
ويحفظه على الجوال. لا شيء من بيانات المصنع يمرّ بخدمةٍ أخرى أو يُخزَّن فيها.

* الطرقات تُجمع: حركاتٌ كثيرة متتالية = طرقةٌ كل `MIN_GAP` ثانية على الأكثر
  (والأخيرة تُرسل دائماً فلا يفوت آخر تعديل).
* «Topic» واحد: إن كان الجوال بلا إنترنت تنتظره **طرقةٌ واحدة** (الأحدث)
  يوماً كاملاً، تصله فور عودة الاتصال.
* «Urgency: high»: تصل والجوال نائم والشاشة مطفأة.
* الجوال الذي ألغى التحديث (أو حُذف الرابط منه) تردّ خدمته 404/410 فيُزال.
* التوقيع بمفتاح الرابط (VAPID · RFC 8292) — يُولَّد على هذا الجهاز مرةً
  ويبقى فيه؛ بـ`services.p256` بلا مكتبة خارجية.
"""
import base64
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

# 5.12.30: **موقوف** — المدير لا يريد إشعاراتٍ ولا سؤالاً أبداً، والمتصفح يشترط
# إشعاراً لكل طرقة. فلا يُطرق جوالٌ ولا يُسجَّل، ويُمسح المسجَّل من 5.12.28–29.
# الرابط يتحدّث في الخلفية بصمت بمزامنة المتصفح (انظر عامل الخدمة). يبقى
# الكود مُختبراً ليُعاد إن احتيج إليه (ENABLED = True).
ENABLED = False
K_VAPID = "link_push_vapid"          # المفتاح الخاص (hex) — لا يغادر الجهاز
K_SUBS = "link_push_subs"            # جوالات التحديث في الخلفية (JSON)
MIN_GAP = 20                         # أقلّ مهلةٍ بين طرقتين (ثانية)
START_AGAIN = 90                     # طرقةٌ ثانية بعد تشغيل البرنامج
TTL = 86400                          # تنتظر الجوالَ يوماً إن كان بلا إنترنت
TOPIC = "mwsync"
MAX_SUBS = 12
TIMEOUT = 12
# خدمات إشعارات المتصفحات وحدها — لا يُرسل الجهاز إلى عنوانٍ آخر أبداً
HOSTS = ("fcm.googleapis.com", "android.googleapis.com",
         "updates.push.services.mozilla.com", "push.services.mozilla.com",
         "web.push.apple.com", "api.push.apple.com", "push.apple.com",
         "notify.windows.com")
TEST_HOSTS = set()                   # للفحص وحده (خادم طرقٍ محلي)
# صاحب المفتاح — عنوانٌ عام لا يدلّ على المصنع (تشترطه بعض الخدمات)
SUBJECT = "mailto:noreply@example.com"
# 5.12.29: جوالٌ رابطه مفتوحٌ الآن يتحدّث مباشرةً (سؤال «هل تغيّر شيء؟»
# المعلّق) — فلا يُطرق ولا يرى إشعاراً. يُعرف بمعرّفه مع كل سؤال
LIVE_SKIP = 60
_SEEN = {}

_STATE = {"v": None, "last": 0.0, "due": 0.0, "start": 0.0, "again": 0.0,
          "sending": False, "log": [], "jwt": {}}
_LOCK = threading.Lock()


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _settings():
    from services import models_web as mw
    return mw._get, mw._set


# ══════════════════════════ المفتاح ══════════════════════════
def _key(conn):
    """(المفتاح الخاص، العام بترميز base64url) — يُولَّد مرةً واحدة."""
    from services import p256
    get, put = _settings()
    raw = (get(conn, K_VAPID) or "").strip()
    d = 0
    try:
        d = int(raw, 16) if raw else 0
    except ValueError:
        d = 0
    if not (0 < d < p256.N):
        d = p256.new_private()
        put(conn, K_VAPID, f"{d:064x}")
    return d, _b64u(p256.public_bytes(d))


def public_key(conn):
    return _key(conn)[1]


# ══════════════════════════ الجوالات ══════════════════════════
def allowed(endpoint):
    try:
        u = urllib.parse.urlsplit(str(endpoint or ""))
    except Exception:                                  # noqa: BLE001
        return False
    host = (u.hostname or "").lower()
    if u.scheme == "http" and host in TEST_HOSTS:
        return True
    if u.scheme != "https" or len(str(endpoint)) > 1024:
        return False
    return host in TEST_HOSTS or any(
        host == h or host.endswith("." + h) for h in HOSTS)


def subs(conn):
    get, _put = _settings()
    try:
        L = json.loads(get(conn, K_SUBS) or "[]")
    except ValueError:
        L = []
    return [x for x in L if isinstance(x, dict) and allowed(x.get("e"))]


def _save(conn, L):
    _get, put = _settings()
    put(conn, K_SUBS, json.dumps(L[-MAX_SUBS:], ensure_ascii=False))


def add(conn, sub, agent=""):
    """جوالٌ فعّل التحديث في الخلفية — True إن أُضيف أو تغيّر.

    لا يكتب في القاعدة إن كان مسجَّلاً كما هو (فتح الرابط كل مرة لا يغيّر
    بصمة البيانات فلا يطرق الجوالات بلا داع)."""
    if not ENABLED:
        raise ValueError("التحديث بالإشعارات موقوف — الرابط يتحدّث بصمت")
    e = str((sub or {}).get("endpoint") or "")
    if not allowed(e):
        raise ValueError("عنوان خدمة الإشعارات غير مقبول")
    keys = (sub or {}).get("keys") or {}
    item = {"e": e, "p": str(keys.get("p256dh") or "")[:200],
            "a": str(keys.get("auth") or "")[:100],
            "ua": str(agent or "")[:120]}
    L = subs(conn)
    old = next((x for x in L if x.get("e") == e), None)
    if old and all(old.get(k) == item[k] for k in ("p", "a")):
        return False
    L = [x for x in L if x.get("e") != e]
    item["t"] = int(time.time())
    L.append(item)
    _save(conn, L)
    return True


def sub_id(endpoint):
    """معرّفٌ قصير للجوال (لا يكشف عنوان اشتراكه) — يرسله مع كل سؤال."""
    import hashlib
    return hashlib.sha256(str(endpoint or "").encode()).hexdigest()[:16]


def seen(sid, now=None):
    """الجوال صاحب المعرّف رابطه مفتوحٌ الآن (سأل «هل تغيّر شيء؟»)."""
    sid = str(sid or "")[:32]
    if sid:
        _SEEN[sid] = time.time() if now is None else now
        if len(_SEEN) > 64:
            for k in sorted(_SEEN, key=_SEEN.get)[:len(_SEEN) - 64]:
                _SEEN.pop(k, None)


def left(sid):
    """أُغلق الرابط على الجوال (أو انطفأت شاشته) — يُطرق من الحركة التالية."""
    _SEEN.pop(str(sid or "")[:32], None)


def live(endpoint, now=None):
    now = time.time() if now is None else now
    return now - _SEEN.get(sub_id(endpoint), 0) < LIVE_SKIP


def remove(conn, endpoint):
    L = subs(conn)
    keep = [x for x in L if x.get("e") != endpoint]
    if len(keep) != len(L):
        _save(conn, keep)
        return True
    return False


def count():
    try:
        from database.database import db
        with db(readonly=True) as conn:
            return len(subs(conn))
    except Exception:                                  # noqa: BLE001
        return 0


# ══════════════════════════ الطرقة ══════════════════════════
def _jwt(d, pub, aud, now=None):
    """رمز VAPID لخدمةٍ بعينها — يُعاد استعماله ساعةً (التوقيع سريع لكن
    لا داعي لتكراره مع كل طرقة)."""
    from services import p256
    now = int(now or time.time())
    hit = _STATE["jwt"].get((aud, pub))
    if hit and hit[1] - now > 3600:
        return hit[0]
    exp = now + 12 * 3600
    head = _b64u(json.dumps({"typ": "JWT", "alg": "ES256"},
                            separators=(",", ":")).encode())
    body = _b64u(json.dumps({"aud": aud, "exp": exp, "sub": SUBJECT},
                            separators=(",", ":")).encode())
    sig = _b64u(p256.sign(d, f"{head}.{body}".encode("ascii")))
    tok = f"{head}.{body}.{sig}"
    _STATE["jwt"][(aud, pub)] = (tok, exp)
    return tok


def knock(endpoint, d, pub):
    """طرقةٌ فارغة لجوالٍ واحد — رمز الرد (أو 0 إن لم تصل الخدمة)."""
    u = urllib.parse.urlsplit(endpoint)
    aud = f"{u.scheme}://{u.netloc}"
    req = urllib.request.Request(endpoint, data=b"", method="POST", headers={
        "TTL": str(TTL), "Urgency": "high", "Topic": TOPIC,
        "Content-Length": "0",
        "Authorization": f"vapid t={_jwt(d, pub, aud)}, k={pub}"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:                                  # noqa: BLE001
        return 0


def _note(text):
    L = _STATE["log"]
    L.append(time.strftime("%Y-%m-%d %H:%M:%S") + "  " + text)
    del L[:-40]


def log():
    return list(_STATE["log"])


def send_all(reason=""):
    """يطرق كل الجوالات الآن — {sent, gone, failed, live}.

    الجوال الذي رابطه مفتوحٌ الآن لا يُطرق: يصله الجديد مباشرةً بلا إشعار."""
    from database.database import db
    out = {"sent": 0, "gone": 0, "failed": 0, "live": 0}
    if not ENABLED:
        return out
    with db(readonly=True) as conn:
        L = subs(conn)
    if not L:
        return out
    n0 = len(L)
    L = [x for x in L if not live(x["e"])]
    out["live"] = n0 - len(L)
    if not L:
        return out
    with db() as conn:
        d, pub = _key(conn)
    gone = []
    for x in L:
        st = knock(x["e"], d, pub)
        if 200 <= st < 300:
            out["sent"] += 1
        elif st in (404, 410):
            out["gone"] += 1
            gone.append(x["e"])
        else:
            out["failed"] += 1
            _note(f"طرقة {reason or '-'}: لم تصل ({st or 'لا اتصال'})")
    if gone:
        with db() as conn:
            for e in gone:
                remove(conn, e)
        _note(f"أُزيل {len(gone)} جوال ألغى التحديث في الخلفية")
    return out


def _send_async(reason):
    with _LOCK:
        if _STATE["sending"]:
            _STATE["due"] = time.time()      # جديدٌ أثناء الإرسال: طرقةٌ بعدها
            return False
        _STATE["sending"] = True
        _STATE["last"] = time.time()

    def work():
        try:
            send_all(reason)
        except Exception as e:                         # noqa: BLE001
            _note(f"طرقة {reason}: {e}")
        finally:
            _STATE["sending"] = False
    threading.Thread(target=work, daemon=True, name="link-push").start()
    return True


def tick(now=None):
    """يُنادى كل بضع ثوانٍ من حارس الرابط: تغيّرت البيانات؟ ← طرقة.

    يعيد سبب الطرقة إن أُرسلت الآن ("start" · "change" · "again") أو "".
    لا يقرأ القاعدة إلا إن كان هناك جوالٌ مسجّل (بصمة البيانات قراءةٌ
    لتاريخ ملفّها وحجمه فقط)."""
    from services import models_web as mw
    now = time.time() if now is None else now
    if not ENABLED:
        _forget_all()
        return ""
    if not count():
        _STATE["v"] = None
        return ""
    v = mw.data_version()
    st = _STATE
    reason = ""
    if st["v"] is None:                      # أول فحص بعد تشغيل البرنامج
        st["v"], st["start"] = v, now
        st["again"] = now + START_AGAIN
        reason = "start"
    elif v != st["v"]:
        st["v"] = v
        if not st["due"]:
            st["due"] = now                  # موعدٌ سابق ينتظر: يبقى كما هو
    if not reason and st["again"] and now >= st["again"]:
        st["again"] = 0.0
        reason = "again"
    if not reason and st["due"] and now >= st["due"]:
        if now - st["last"] >= MIN_GAP:
            reason = "change"
        else:
            st["due"] = st["last"] + MIN_GAP
            return ""
    if not reason:
        return ""
    st["due"] = 0.0
    return reason if _send_async(reason) else ""


def _forget_all():
    """الطرقات موقوفة: يُمسح ما سُجّل من جوالاتٍ مرةً واحدة (فلا يُطرق أحد)."""
    if _STATE.get("forgot"):
        return
    try:
        from database.database import db
        with db(readonly=True) as conn:
            has = bool(subs(conn))
        if has:
            with db() as conn:
                _save(conn, [])
        _STATE["forgot"] = True
    except Exception:                                  # noqa: BLE001
        pass


def reset():
    """للفحص: يبدأ العدّاد من جديد كأن البرنامج شُغّل الآن."""
    _STATE.update({"v": None, "last": 0.0, "due": 0.0, "start": 0.0,
                   "again": 0.0, "sending": False, "forgot": False})
    _STATE["jwt"].clear()
    _SEEN.clear()
