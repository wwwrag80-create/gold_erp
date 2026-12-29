# -*- coding: utf-8 -*-
"""رابط المدير يُفتح وجهاز البرنامج مطفأ (5.12.135) — نسخةٌ سحابية واحدة صغيرة.

**لماذا**: الرابط يُعرض من جهاز البرنامج نفسه؛ فإن أُطفئ لم يُفتح من جوالٍ جديد،
والجوال الذي فتحه من قبل يعرض ما حفظه يومَها لا آخر ما في الدفاتر.

**كيف**: بعد كل تغييرٍ يهدأ (وكل ساعةٍ «ما زلت هنا») يرسل البرنامج في الخلفية
صفحات الرابط — نصّاً بلا صور — مضغوطةً ومشفّرة. والجديدة **تحلّ محل** القديمة:
تُرفع كاملةً أولاً، ثم تصير هي النسخة وتُحذف السابقة في اللحظة نفسها؛ فانقطاعٌ في
منتصف الرفع يُبقي السابقة سليمة، ولا يبقى في السحابة إلا نسخةٌ واحدة.

**من يقرؤها؟** مفتاحها من رمز الرابط نفسه (ومن رمز الدخول إن وُضع)، ولا يُرسل
المفتاح إلى السحابة: ما فيها غير مقروءٍ لأحدٍ — ولا لصاحبها. ورمزُ الدخول لا
يُخمَّن: السحابة تحمل نصف المفتاح ولا تعطيه إلا لمن أثبت الرمز، وعشر محاولاتٍ خاطئة
تقفله ربع ساعة.

**ما لا يخرج إليها أبداً**: لوحةٌ قفلها المدير برمز · صفحات التسجيل والرموز ·
النسخة الاحتياطية. وإيقاف الرابط أو تغييره أو إيقاف الحساب يحذف النسخة.

الجهة الأخرى: موقع المالك على Cloudflare (`mobile/site/_worker.js` — المسار
`/api/m` — و`mobile/site/link`): يعمل دائماً ولا ينام، بلا إعدادٍ على العميل.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import struct
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

SITE = "https://gold-erp.pages.dev"
K_ON = "models_web_cloud"            # «1» افتراضاً: ما دام الرابط على الإنترنت
STATE_FILE = "link_cloud.json"       # في cache/ — لا في القاعدة (وإلا عُدّ تغييراً)
MAGIC = b"MWC1"
BASE = "@@MWB@@"                     # مكان «/m/<الرمز>» داخل النسخة
PART = 900_000                       # أحرف الجزء الواحد (من مضاعفات 4)
MAX_BYTES = 8 * 1024 * 1024          # أكبر نسخة — وما زاد يُترك أقدمُه
SEG = 60                             # صفحاتٌ في المقطع الواحد
QUIET = 90                           # ثانية بلا حركةٍ قبل الإرسال
GAP = 5 * 60                         # أقلّ ما بين نسختين
MAX_WAIT = 15 * 60                   # وإن لم تهدأ الحركة
SEEN = 3600                          # «لم يتغيّر شيء» كل ساعة
FIRST = 60                           # بعد فتح البرنامج
RETRY = (5 * 60, 15 * 60, 60 * 60)   # تعثّرٌ يتكرر
AGAIN = 1.5                          # بين محاولات الطلب الواحد
REST = 0.03                          # نفَسٌ للبرنامج بين صفحتين

_S = {"busy": False, "next": 0.0, "v": "", "chg": 0.0, "first": 0.0,
      "try": 0.0, "fails": 0, "born": 0.0, "err": "", "force": False}
_LOCK = threading.Lock()
_KEEP = {}                           # القاعدة ← {الصفحة: ما رُسم منها}
_BLK = {}                            # بصمة قطعةٍ مكررة (تنسيق · سكربت) ← نصّها


def site():
    return (os.environ.get("MANAGER_CLOUD_URL") or SITE).strip().rstrip("/")


# ══════════════════════════ المفاتيح والتشفير ══════════════════════════
def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def copy_id(token):
    """اسم النسخة في السحابة — من رمز الرابط ولا يُستخرج الرمز منه."""
    return _sha(f"mwc1|id|{token}")[:32]


def proof(token, pin_hash=""):
    """إثبات من يفتح: يعرف رمز الرابط ورمز الدخول — بلا أن يُرسل أيٌّ منهما."""
    return _sha(f"mwc1|proof|{token}|{pin_hash}")


def write_key(secret):
    return hmac.new(secret.encode(), b"mwc1|write", hashlib.sha256).hexdigest()


def share_of(secret, pin_hash=""):
    """نصف المفتاح الذي تحمله السحابة ولا تعطيه إلا لمن أثبت الرمز."""
    return hmac.new(secret.encode(), f"mwc1|share|{pin_hash}".encode(),
                    hashlib.sha256).hexdigest()


def master(token, pin_hash, share):
    return _sha(f"mwc1|key|{token}|{pin_hash}|{share}")


def _keys(mk):
    raw = bytes.fromhex(mk)
    return (hashlib.sha256(raw + b"enc").digest(),
            hashlib.sha256(raw + b"mac").digest())


def _xor(a, b):
    n = len(a)
    return (int.from_bytes(a, "little") ^ int.from_bytes(b, "little")
            ).to_bytes(n, "little")


def _stream(key, nonce, data):
    """التشفير بسيل SHAKE-256 (مفتاحٌ ورقمٌ عشوائي لكل نسخة) — من مكتبة بايثون
    نفسها، فيعمل على كل ويندوز بلا مكتبةٍ إضافية."""
    if not data:
        return b""
    return _xor(data, hashlib.shake_256(key + nonce).digest(len(data)))


def seal(plain, mk):
    ek, mac = _keys(mk)
    nonce = secrets.token_bytes(16)
    body = MAGIC + nonce + _stream(ek, nonce, plain)
    return body + hmac.new(mac, body, hashlib.sha256).digest()


def unseal(blob, mk):
    """يفكّ ما يردّه الخادم — ValueError إن تلف أو لم يكن مفتاحه."""
    ek, mac = _keys(mk)
    body, tag = blob[:-32], blob[-32:]
    if len(blob) < 52 or body[:4] != MAGIC or not hmac.compare_digest(
            hmac.new(mac, body, hashlib.sha256).digest(), tag):
        raise ValueError("النسخة تالفة أو مفتاحها غيره")
    return _stream(ek, body[4:20], body[20:])


# ══════════════════════════ تجهيز النسخة ══════════════════════════
_BLOCK = re.compile(r"(<style[^>]*>.*?</style>|<script[^>]*>.*?</script>"
                    r"|<nav[^>]*>.*?</nav>|<svg.*?</svg>)", re.S)


def _cut(body, blk):
    """الصفحة قطعاً: المكرر في كل الصفحات (التنسيق · السكربت · القائمة) يُحفظ
    مرةً واحدة — فتصغر النسخة من عشرات الميجات إلى ميجتين."""
    out = []
    for i, x in enumerate(_BLOCK.split(body)):
        if not x:
            continue
        if i % 2 and len(x) > 60:
            h = hashlib.blake2b(x.encode("utf-8"), digest_size=12).hexdigest()
            blk.setdefault(h, x)
            out.append({"b": h})
        else:
            out.append(x)
    return zlib.compress(json.dumps(out, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8"), 6)


def _wanted(rel, item):
    """ما يدخل النسخة: صفحات العرض. (التسجيل يحتاج الجهاز — والجوال الذي فتح
    الرابط من قبل عنده صفحاته.)"""
    if item.get("img"):
        return False
    p = rel.split("?", 1)[0]
    if p == "/ops" or p.startswith("/ops/") or p in ("/offline/wo",
                                                     "/offline/tax"):
        return False
    if p in ("/taxs", "/taxp"):
        return "tab=reg" in rel
    return True


def _render(token, want, headers, v, rest=REST):
    """[(المكان، نصّه مقطّعاً، بصمته، نوعه، رؤوسه)] — ولا يُعاد إلا ما تغيّر."""
    from urllib.parse import parse_qs, unquote, urlsplit
    import config
    from services import link_fp, models_web as mw
    base = f"/{mw.PREFIX}/{token}"
    day = time.strftime("%Y-%m-%d")
    db_ = (str(config.DB_PATH), token)
    old = _KEEP.get(db_) or {}
    new, out, size = {}, [], 0
    for it in want:
        rel, f = it["u"][len(base):], str(it.get("f") or "")
        hit = old.get(rel)
        t = time.time()
        fresh = hit and hit["day"] == day and (
            (f and hit["f"] == f and t - hit["t"] < max(it.get("r") or 0, 60))
            or (not f and hit["v"] == v))
        if not fresh:
            if rest:
                time.sleep(rest)
            sp = urlsplit(it["u"])
            ps = [unquote(x) for x in sp.path.split("/") if x]
            q = {k: x[-1] for k, x in parse_qs(sp.query).items()}
            mine = mw._PAGE_GATE.acquire(timeout=15)
            try:
                r = mw._handle("GET", ps[1:], q, headers, None)
            except Exception:                        # noqa: BLE001
                continue                     # صفحةٌ تعثّرت لا توقف النسخة
            finally:
                if mine:
                    mw._PAGE_GATE.release()
            h = r.get("headers") or {}
            if r.get("code") != 200 or r.get("file") \
                    or h.get("X-MW-Offline") == "no" or h.get("X-MW-Lock"):
                continue
            b = r.get("body") or ""
            b = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
            hit = {"f": f, "v": v, "t": t, "day": day,
                   "h": link_fp.body_hash(b.replace(base, BASE)),
                   "c": r.get("ctype", "text/html; charset=utf-8"),
                   "s": h.get("Content-Security-Policy", ""),
                   "z": _cut(b.replace(base, BASE), _BLK)}
        new[rel] = hit
        size += len(hit["z"])
        out.append((rel, hit))
    _KEEP.clear()                            # حسابٌ واحد يكفي
    _KEEP[db_] = new
    return out


def pack(pages, meta):
    """النسخة قبل التشفير: مقاطعُ مضغوطة [طولٌ · مقطع]… — أولها الفهرس، وثانيها
    القطع المكررة، ثم الصفحات ستّين ستّين (فيفتح الجوال ما يحتاجه وحده)."""
    idx, blocks, ctypes, csps, index, segs = {}, [], [], [], [], []
    comp, n, total, cut = None, 0, 0, 0

    def ref(L, x):
        if x not in L:
            L.append(x)
        return L.index(x)
    used = set()
    for rel, hit in pages:
        if total + (len(comp[1]) if comp else 0) > MAX_BYTES - 1024 * 1024:
            cut += 1
            continue
        if comp is None:
            comp, n = [zlib.compressobj(9), bytearray()], 0
            comp[1] += comp[0].compress(b"[")
        parts = json.loads(zlib.decompress(hit["z"]))
        for i, x in enumerate(parts):
            if isinstance(x, dict):
                h = x["b"]
                used.add(h)
                if h not in idx:
                    idx[h] = len(blocks)
                    blocks.append(_BLK.get(h, ""))
                parts[i] = idx[h]
        comp[1] += comp[0].compress(
            (("," if n else "") + json.dumps(
                parts, ensure_ascii=False, separators=(",", ":"))
             ).encode("utf-8"))
        index.append([rel, len(segs), n, ref(ctypes, hit["c"]),
                      ref(csps, hit["s"]), hit["h"], hit["f"]])
        n += 1
        if n >= SEG:
            comp[1] += comp[0].compress(b"]") + comp[0].flush()
            segs.append(bytes(comp[1]))
            total += len(segs[-1])
            comp = None
    if comp:
        comp[1] += comp[0].compress(b"]") + comp[0].flush()
        segs.append(bytes(comp[1]))
    for h in [h for h in _BLK if h not in used]:
        _BLK.pop(h, None)                    # لا تتراكم في الذاكرة

    def z(x):
        return zlib.compress(json.dumps(
            x, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 9)
    head = dict(meta, u=index, c=ctypes, s=csps, cut=cut)
    out = b""
    for s in [z(head), z(blocks)] + segs:
        out += struct.pack(">I", len(s)) + s
    return out


def unpack(plain):
    """[مقاطع] — للفحص، وكما يقرؤها الجوال."""
    out, i = [], 0
    while i < len(plain):
        n = struct.unpack(">I", plain[i:i + 4])[0]
        out.append(json.loads(zlib.decompress(plain[i + 4:i + 4 + n])))
        i += 4 + n
    return out


def _books(conn, v):
    """بصمة كل ما في الدفاتر — حفظٌ لا يغيّر شيئاً معروضاً (دخولٌ · عرضُ أعمدة)
    لا يُعيد رسم الصفحات."""
    from services import link_fp
    px = link_fp.prints(conn, v)
    return "|".join(str(x) for x in (
        v.split(".")[-1], px.names, px.cfg, sum(px.ent.values()) % (1 << 61),
        sum(px.wo.values()) % (1 << 61), len(px.ent),
        time.strftime("%Y-%m-%d")))


def build(token, secret, pin_hash="", rest=REST):
    """(نصّ النسخة، بصمة محتواها، بصمة الدفاتر، بصمة البيانات، عدد صفحاتها)."""
    from database.database import db
    from services import link_fp, manager_web, models_web as mw
    base = f"/{mw.PREFIX}/{token}"
    v = mw.data_version()
    with db(readonly=True) as conn:
        books = _books(conn, v)
        L = manager_web.offline_list(conn, base, False, v)
        dns = mw._get(conn, mw.K_TS_DNS).strip()
    headers = {"Host": dns or "localhost", "X-Forwarded-Proto": "https"}
    if pin_hash:
        headers["Cookie"] = (f"{mw.COOKIE}="
                             + mw._cookie_value(token, secret, pin_hash))
    want = [x for x in L if _wanted(x["u"][len(base):], x)]
    pages = _render(token, want, headers, v, rest)
    sig = hashlib.sha256("|".join(
        f"{r}:{h['h']}" for r, h in pages).encode("utf-8")).hexdigest()
    meta = {"v": v, "T": link_fp.clock(), "at": int(time.time() * 1000),
            "app": mw._version(), "name": mw._company().strip()}
    return pack(pages, meta), sig, books, v, len(pages)


# ══════════════════════════ السحابة ══════════════════════════
class Refused(Exception):
    """ردٌّ واضح من السحابة (لا انقطاع): رمزُ سببه."""


def _call(a, wk="", data=b"", timeout=45, **q):
    from urllib.parse import urlencode
    from services import tls
    url = f"{site()}/api/m?" + urlencode(dict(a=a, **q))
    if isinstance(data, dict):
        data = json.dumps(data, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Content-Type": "text/plain; charset=utf-8", "X-WK": wk,
        "User-Agent": "GoldERP-Link"})
    go = tls.urlopen if url.startswith("https") else urllib.request.urlopen
    try:
        with go(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        try:
            why = json.loads(e.read().decode("utf-8")).get("e") or ""
        except Exception:                            # noqa: BLE001
            why = ""
        if why:
            raise Refused(why) from None
        raise OSError(f"HTTP {e.code}") from None
    j = json.loads(raw.decode("utf-8"))
    if not j.get("ok"):
        raise Refused(j.get("e") or "?")
    return j


def _tries(fn, n=3):
    for i in range(n):
        try:
            return fn()
        except Refused:
            raise
        except Exception:                            # noqa: BLE001
            if i == n - 1:
                raise
            time.sleep(AGAIN * (i + 1))


def upload(blob, who):
    """يرفع النسخة أجزاءً ثم يعتمدها: عندها وحدها تُحذف السابقة."""
    b64 = base64.b64encode(blob).decode("ascii")
    parts = [b64[i:i + PART] for i in range(0, len(b64), PART)] or [""]
    gen = secrets.token_hex(8)
    for i, p in enumerate(parts):
        _tries(lambda i=i, p=p: _call("put", who["wk"], p.encode("ascii"),
                                      timeout=120, id=who["id"], gen=gen, i=i))
    _tries(lambda: _call("commit", who["wk"], {
        "id": who["id"], "gen": gen, "n": len(parts), "size": len(b64),
        "p": who["proof"], "share": who["share"], "salt": who["salt"],
        "v": who["v"], "at": int(time.time() * 1000)}))
    return gen, len(b64)


# ══════════════════════════ الحال ══════════════════════════
def _state_path():
    from services.tenant_db import shared_dir
    return Path(str(shared_dir())) / "cache" / STATE_FILE


def state():
    try:
        d = json.loads(_state_path().read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                                # noqa: BLE001
        return {}


def _save(d):
    p = _state_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def cloud_on(conn):
    from services import models_web as mw
    return mw._get(conn, K_ON, "1") == "1"


def set_on(conn, on, username=None):
    from services import models_web as mw
    mw._set(conn, K_ON, "1" if on else "0", username)
    kick()


def _who(conn):
    """هوية النسخة المطلوبة الآن — أو None: الرابط موقوف أو محليٌّ أو الحساب
    موقوف أو أُلغيت النسخة السحابية (فتُحذف إن وُجدت)."""
    from services import models_web as mw
    st = mw.settings(conn)
    secret = mw._get(conn, mw.K_SECRET).strip()
    if not (st["enabled"] and st["token"] and secret
            and st["mode"] in ("funnel", "serve") and cloud_on(conn)):
        return None
    try:
        from services import licensing, tenant_db
        if licensing.tenant_blocked(tenant_db.active_tenant()):
            return None
    except Exception:                                # noqa: BLE001
        pass
    from services import manager_web
    tok, pin = st["token"], mw._get(conn, mw.K_PIN).strip()
    share = share_of(secret, pin)
    lock = ("|".join(sorted(manager_web.locked_panels(conn)))
            if manager_web.has_ops_pin(conn) else "")
    return {"id": copy_id(tok), "token": tok, "secret": secret, "pin": pin,
            "wk": write_key(secret), "proof": proof(tok, pin), "share": share,
            "salt": pin.split("$", 1)[0] if pin else "",
            "mk": master(tok, pin, share), "lock": lock}


def _same(w, st):
    """النسخة التي في السحابة لهذا الرابط بهذا الرمز وبهذه الأقفال نفسها؟"""
    return bool(st.get("gen") and st.get("id") == w["id"]
                and st.get("kh") == _sha(w["mk"])
                and st.get("lock", "") == w["lock"])


def phone_config(conn):
    """ما يحتاجه جوالٌ دخل الرابط ليقرأ النسخة وجهاز البرنامج مطفأ."""
    w = _who(conn)
    return w and {"a": site() + "/api/m", "id": w["id"], "p": w["proof"],
                  "k": w["mk"]}


# ══════════════════════════ الرابط الدائم ══════════════════════════
def share_url(url, serve=False):
    """الرابط الذي يُعطى للمدير: يفتح جهاز البرنامج إن كان يعمل، وإلا آخر نسخة.

    ما بعد «#» لا يصل أي خادم (يبقى في المتصفح): فيه عنوان الجهاز ورمز الرابط
    (و«s»: رابط أجهزة Tailscale وحدها — يسأل الجوال عنه بنفسه)."""
    m = re.match(r"^https://([a-z0-9][a-z0-9.-]*\.ts\.net)/m/"
                 r"([A-Za-z0-9_-]{8,64})/?$", str(url or "").strip())
    return (f"{site()}/m/#{m.group(1)}/{m.group(2)}"
            + ("/s" if serve else "")) if m else url


def ready(conn):
    """هل للرابط الحالي نسخةٌ في السحابة الآن؟"""
    w, st = _who(conn), state()
    return bool(w and st.get("id") == w["id"] and st.get("gen"))


def link_for(url, conn=None):
    """`url` كما هو — أو الرابط الدائم إن كانت له نسخةٌ سحابية."""
    from database.database import db
    from services import models_web as mw
    try:
        if conn is None:
            with db(readonly=True) as c:
                return link_for(url, c)
        return share_url(url, mw._get(conn, mw.K_MODE).strip() == "serve") \
            if ready(conn) else url
    except Exception:                                # noqa: BLE001
        return url


def status():
    """{"on","ready","at","seen","size","err"} — لنافذة الرابط."""
    from database.database import db
    st = state()
    with db(readonly=True) as conn:
        on, w = cloud_on(conn), _who(conn)
    ok = bool(w and st.get("id") == w["id"] and st.get("gen"))
    return {"on": on, "want": bool(w), "ready": ok,
            "at": st.get("at") if ok else 0,
            "seen": st.get("seen") if ok else 0,
            "size": st.get("size") if ok else 0, "err": _S["err"],
            "busy": _S["busy"]}


# ══════════════════════════ العمل نفسه ══════════════════════════
def _now():
    return time.time()


def once(rest=REST):
    """جولةٌ كاملة: يحذف نسخة رابطٍ لم يعد، ويرفع الجديدة إن تغيّر شيء.

    يعيد ما فعله: off · del · up · same · seen · idle. ويرمي عند الانقطاع."""
    from database.database import db
    with db(readonly=True) as conn:
        w = _who(conn)
    st, did = state(), "idle"
    if st.get("id") and (w is None or st["id"] != w["id"]):
        try:
            _tries(lambda: _call("del", st.get("wk") or "", id=st["id"]))
        except Refused:                              # حُذفت من قبل
            pass
        st, did = {}, "del"
        _save(st)
    if w is None:
        _KEEP.clear()
        _BLK.clear()
        return did if did == "del" else "off"
    from services import models_web as mw
    v, mine = mw.data_version(), _same(w, st)
    if mine and st.get("v") != v:
        with db(readonly=True) as conn:
            if _books(conn, v) == st.get("books"):
                st["v"] = v                          # حفظٌ لا يُعرض
                _save(st)
    if mine and st.get("v") == v:
        if _now() - float(st.get("seen") or 0) < SEEN:
            return did
        return _touch(w, st) or once_again(w, rest)
    return once_again(w, rest, st if mine else None)


def once_again(w, rest=REST, st=None):
    """يُجهّز النسخة ويرفعها — وإن خرجت كما هي في السحابة يُكتفى بخبرها."""
    plain, sig, books, v, n = build(w["token"], w["secret"], w["pin"], rest)
    if st and st.get("sig") == sig:
        st.update(v=v, books=books)
        if _touch(w, st):
            return "same"
    blob = seal(plain, w["mk"])
    gen, size = upload(blob, dict(w, v=v))
    now = _now()
    _save({"id": w["id"], "wk": w["wk"], "kh": _sha(w["mk"]), "gen": gen,
           "sig": sig, "books": books, "v": v, "at": now, "seen": now,
           "size": size, "pages": n, "lock": w["lock"]})
    return "up"


def _touch(w, st):
    """«لم يتغيّر شيءٌ حتى الآن» — وإن لم تعد النسخة هناك تُرفع من جديد."""
    try:
        j = _tries(lambda: _call("seen", w["wk"], id=w["id"]))
    except Refused:
        return ""
    if j.get("gen") != st.get("gen"):
        return ""
    st["seen"] = _now()
    _save(st)
    return "seen"


def pending(now=None):
    """هل حان وقت جولة؟ — نظرةٌ خفيفة (بلا استعلامٍ ثقيل)."""
    from services import models_web as mw
    now = _now() if now is None else now
    v = mw.data_version()
    if v != _S["v"]:
        if not _S["first"]:
            _S["first"] = now
        _S["v"], _S["chg"] = v, now
    st = state()
    if _S["force"]:
        return True
    if st.get("gen") and st.get("v") == v:
        _S["first"] = 0.0
        return now - float(st.get("seen") or 0) >= SEEN
    if not st.get("gen"):
        return True                                  # أول نسخة
    if now - _S["try"] < GAP:
        return False
    return now - _S["chg"] >= QUIET or now - _S["first"] >= MAX_WAIT


def _go(tid, rest=REST):
    from services import link_share
    _S["force"], _S["try"] = False, _now()
    try:
        with link_share._on(tid):
            did = once(rest)
        _S.update(err="", fails=0, first=0.0)
        return did
    except Refused as e:
        _S["err"] = {"full": "مساحة السحابة ممتلئة", "wk": "النسخة لجهازٍ آخر",
                     "limit": "محاولات كثيرة اليوم"}.get(str(e), str(e))
        _S["next"] = _now() + RETRY[-1]
    except Exception as e:                           # noqa: BLE001
        _S["err"] = str(e) or type(e).__name__
        _S["next"] = _now() + RETRY[min(_S["fails"], len(RETRY) - 1)]
        _S["fails"] += 1
    return ""


def tick(now=None):
    """نظرةٌ من حارس الرابط كل ثوانٍ — والعمل كله في خيطٍ خلفي صامت."""
    now = _now() if now is None else now
    if not _S["born"]:
        _S["born"] = now
        _S["next"] = max(_S["next"], now + FIRST)
    if _S["busy"] or now < _S["next"]:
        return False
    _S["next"] = now + 10
    from database.database import db
    from services import link_share, tenant_db
    # كخادم الرابط: حساب من دخل — وعلى شاشة الدخول آخرُ حسابٍ عمل هنا
    tid = tenant_db.active_tenant() or tenant_db.link_tenant()
    with link_share._on(tid):
        with db(readonly=True) as conn:
            w = _who(conn)
        st = state()
        if w is None and not st.get("id"):
            return False
        # رابطٌ أو رمزٌ أو قفلٌ تغيّر: تُستبدل النسخة الآن لا بعد حين
        if w is not None and (not st.get("gen") or _same(w, st)) \
                and not pending(now):
            return False
    if not _LOCK.acquire(blocking=False):
        return False
    _S["busy"] = True

    def work():
        try:
            _go(tid)
        finally:
            _S["busy"] = False
            _LOCK.release()
    threading.Thread(target=work, daemon=True, name="link-cloud").start()
    return True


def kick():
    """بعد التفعيل أو الإيقاف أو تغيير الرمز: الآن لا بعد حين."""
    _S.update(next=0.0, force=True, fails=0)
    if not _S["born"]:
        _S["born"] = _now()


def flush(limit=10.0):
    """عند الخروج من البرنامج: ما لم يصل السحابة بعد يُرسل — بمهلةٍ قصيرة.

    يعيد دالة الانتظار (تُنادى في آخر الإغلاق: يعمل مع نسخة الإغلاق معاً)، أو
    None: السحابة على آخر ما في الدفاتر أو لا نسخة سحابية أصلاً."""
    from database.database import db
    from services import link_share, tenant_db
    try:
        tid = tenant_db.active_tenant() or tenant_db.link_tenant()
        with link_share._on(tid):
            from services import models_web as mw
            with db(readonly=True) as conn:
                if _who(conn) is None:
                    return None
            st = state()
            if not st.get("gen") or st.get("v") == mw.data_version():
                return None
        end = time.monotonic() + limit

        def work():
            if _LOCK.acquire(timeout=max(end - time.monotonic(), 0.1)):
                try:
                    _go(tid, 0)
                finally:
                    _LOCK.release()
        t = threading.Thread(target=work, daemon=True, name="link-cloud-end")
        t.start()

        def wait():
            t.join(max(end - time.monotonic(), 0))
            return not t.is_alive()
        return wait
    except Exception:                                # noqa: BLE001
        return None
