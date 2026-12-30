# -*- coding: utf-8 -*-
"""رابط المدير يُفتح وجهاز البرنامج مطفأ (5.12.135 · 5.12.138) — نسخةٌ سحابية واحدة.

**لماذا**: الرابط يُعرض من جهاز البرنامج نفسه؛ فإن أُطفئ لم يُفتح من جوالٍ جديد،
والجوال الذي فتحه من قبل يعرض ما حفظه يومَها لا آخر ما في الدفاتر.

**كيف** (5.12.138): النسخة **قطعٌ** مضغوطة مشفّرة — كل بضعٍ وثلاثين صفحةً قطعة،
وكل صورةٍ قطعة — واسم القطعة بصمةُ محتواها. كل خمس دقائق فيها حركة يُرفع **ما
تغيّر وحده**، ثم تصير الجديدة هي النسخة ويُحذف ما لم يعد فيها في اللحظة نفسها.
فانقطاعٌ في منتصف الرفع يُبقي السابقة سليمة، ولا يبقى إلا نسخةٌ واحدة، وتبقى
المساحة ثابتةً مهما مضى الوقت. وكانت تُرفع كاملةً كل مرة بلا صور، وصورُ الفواتير
داخل صفحاتها تملؤها فيسقط بعضها.

**من يقرؤها؟** مفتاحها من رمز الرابط نفسه (ومن رمز الدخول إن وُضع)، ولا يُرسل
المفتاح إلى السحابة: ما فيها غير مقروءٍ لأحدٍ — ولا لصاحبها. ورمزُ الدخول لا
يُخمَّن: السحابة تحمل نصف المفتاح ولا تعطيه إلا لمن أثبت الرمز، وعشر محاولاتٍ خاطئة
تقفله ربع ساعة.

**ما لا يخرج إليها أبداً**: لوحةٌ قفلها المدير برمز · صفحات التسجيل والرموز ·
النسخة الاحتياطية. وإيقاف الرابط أو تغييره أو إيقاف الحساب يحذف النسخة.

**ولمن؟** (5.12.141) يختار المدير العام لكل حساب: نسخةٌ سحابية، أو «مباشر» وحده
كما كان قبلها — من «الحسابات» (`plan.NO_CLOUD`).

الجهة الأخرى: موقع المالك على Cloudflare (`mobile/site/_worker.js` — المسار
`/api/m` — و`mobile/site/link`): يعمل دائماً ولا ينام، بلا إعدادٍ على العميل.
"""
import base64
import hashlib
import hmac
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

SITE = "https://gold-erp.pages.dev"
K_ON = "models_web_cloud"            # «1» افتراضاً: ما دام الرابط على الإنترنت
STATE_FILE = "link_cloud.json"       # في cache/ — لا في القاعدة (وإلا عُدّ تغييراً)
MAP_FILE = "link_cloud_map.json"     # قطع النسخة التي في السحابة وما فيها
MAGIC = b"MWC2"
BASE = "@@MWB@@"                     # مكان «/m/<الرمز>» داخل النسخة
SEG = 36                             # صفحاتٌ في القطعة الواحدة تقريباً
PIECE = 450_000                      # أكبر قطعةٍ بعد الضغط
PIC_W = 640                          # عرض صورة المستند في النسخة
REQ = 880_000                        # أحرف الطلب الواحد
MAX_PAGES = 30_000_000               # بعد الضغط — وما زاد يُترك
MAX_ASSETS = 45_000_000              # صور الموديلات والفواتير
STEP = 6_000_000                     # صورٌ في الجولة الواحدة (الصفحات أولاً)
DOCS, SETS = 4000, 4000              # مستنداتٌ وأطقمٌ (على الجوال نفسه أقلّ)
QUIET = 20                           # بعد أول حركةٍ — فتُرسل العملية كاملة
GAP = 5 * 60                         # نسخةٌ كل خمس دقائق ما دامت فيها حركة
SEEN = 5 * 60                        # وإن لم يتغيّر شيء: «ما زلت هنا»
FIRST = 60                           # بعد فتح البرنامج
RETRY = (60, 5 * 60, 15 * 60, 60 * 60)   # تعثّرٌ يتكرر
AGAIN = 1.5                          # بين محاولات الطلب الواحد
REST = 0.03                          # نفَسٌ للبرنامج بين صفحتين
FREE_MB = 500                        # مساحة السحابة المجانية

_S = {"busy": False, "next": 0.0, "v": "", "first": 0.0,
      "try": 0.0, "fails": 0, "born": 0.0, "err": "", "force": False,
      "noimg": 0.0}
_LOCK = threading.Lock()
_KEEP = {}                           # الصفحة ← ما رُسم منها
_FOR = [None]                        # ولأي قاعدةٍ ورابط
_BLK = {}                            # بصمة نصٍّ مكرر (تنسيق · سكربت) ← هو
_PIC = {}                            # بصمة صورةٍ داخل مستند ← (هي، نوعها)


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
    """(اسم القطعة، القطعة مشفّرة). الاسم والرقم من بصمة محتواها بالمفتاح: فالقطعة
    نفسها اسمُها نفسه (لا تُرفع مرتين)، ولا يدلّ اسمها على ما فيها."""
    ek, mac = _keys(mk)
    d = hmac.new(hashlib.sha256(bytes.fromhex(mk) + b"name").digest(), plain,
                 hashlib.sha256).digest()
    body = MAGIC + d + _stream(ek, d[16:], plain)
    return d[:16].hex(), body + hmac.new(mac, body, hashlib.sha256).digest()


def unseal(blob, mk, name=""):
    """يفكّ قطعةً — ValueError إن تلفت أو لم يكن مفتاحها أو لم تكن هي."""
    ek, mac = _keys(mk)
    body, tag = blob[:-32], blob[-32:]
    if len(blob) < 68 or body[:4] != MAGIC or not hmac.compare_digest(
            hmac.new(mac, body, hashlib.sha256).digest(), tag) \
            or (name and body[4:20].hex() != name):
        raise ValueError("النسخة تالفة أو مفتاحها غيره")
    return _stream(ek, body[20:36], body[36:])


# ══════════════════════════ تجهيز النسخة ══════════════════════════
_BLOCK = re.compile(r"(<style[^>]*>.*?</style>|<script[^>]*>.*?</script>"
                    r"|<nav[^>]*>.*?</nav>|<svg.*?</svg>)", re.S)
_INLINE = re.compile(r"data:image/(?:png|jpeg|webp|gif);base64,"
                     r"([A-Za-z0-9+/=]{1500,})")
# أوراقٌ تُفتح من أزرار الصفحات وليست في قائمة الجوال: صور الفاتورة · تقرير
# العميل وصوره (5.12.138: كان زرّها في النسخة يعود إلى الرئيسية)
_MORE = re.compile(re.escape(BASE) + r"(/doc/(?:\w+_models|panel_photos|"
                   r"customer_analytics)/\d+[^\"'<>\s\\]*)")
_IMG = re.compile(re.escape(BASE) + r"/img/([^?\"'&<>\s\\]+)")


def _js(x):
    return json.dumps(x, ensure_ascii=False, separators=(",", ":"))


def _light(raw):
    """(الصورة أخفّ، نوعها) — الرمز والختم WebP بلا فقد، والصورة الملوّنة
    بعرض الجوال (صور ورق الطباعة أضعافُه). والصغيرة أصلاً تبقى كما هي."""
    kind = ("image/png" if raw[:4] == b"\x89PNG" else "image/webp"
            if raw[8:12] == b"WEBP" else "image/gif" if raw[:3] == b"GIF"
            else "image/jpeg")
    if kind == "image/gif" or (kind != "image/png" and len(raw) < 60_000):
        return raw, kind
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        im.load()
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.mode or "transparency"
                            in im.info else "RGB")
        out = io.BytesIO()
        few = kind == "image/png" and im.getcolors(1024)
        if not few and im.width > PIC_W:
            im = im.resize((PIC_W, max(round(im.height * PIC_W / im.width),
                                       1)), Image.LANCZOS)
        im.save(out, "WEBP", method=2, **(
            {"lossless": True} if few else {"quality": 80}))
        w = out.getvalue()
        if len(w) < len(raw):
            return w, "image/webp"
    except Exception:                                # noqa: BLE001
        pass
    return raw, kind


def _cut(body):
    """الصفحة قطعاً: المكرر في كل الصفحات (التنسيق · السكربت · القائمة) يُحفظ
    مرةً واحدة، وصورُ المستند تخرج منه: كل صورةٍ مرةً مهما تكرّرت."""
    pics = []

    def pic(m):
        k = hashlib.blake2b(m.group(1).encode(), digest_size=12).hexdigest()
        if k not in _PIC:
            _PIC[k] = _light(base64.b64decode(m.group(1)))
        pics.append(k)
        return f"{BASE}/.p/{k}"
    body = _INLINE.sub(pic, body)
    out, blk = [], []
    for i, x in enumerate(_BLOCK.split(body)):
        if not x:
            continue
        if i % 2 and len(x) > 60:
            h = hashlib.blake2b(x.encode("utf-8"), digest_size=12).hexdigest()
            _BLK.setdefault(h, x)
            blk.append(h)
            out.append({"b": h})
        else:
            out.append(x)
    from urllib.parse import unquote
    return {"z": zlib.compress(_js(out).encode("utf-8"), 6),
            "blk": sorted(set(blk)), "pic": sorted(set(pics)),
            "img": sorted({unquote(x) for x in _IMG.findall(body)}),
            "lnk": sorted({html.unescape(x) for x in _MORE.findall(body)})}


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


def _page(token, rel, it, headers, v, rest, oas=()):
    """الصفحة كما يعرضها الجهاز، مقطّعة — ولا تُرسم إلا إن تغيّرت."""
    from urllib.parse import parse_qs, unquote, urlsplit
    from services import link_fp, models_web as mw, ui_watchdog
    base, f = f"/{mw.PREFIX}/{token}", str(it.get("f") or "")
    hit, t, day = _KEEP.get(rel), time.time(), time.strftime("%Y-%m-%d")
    if hit and hit["day"] == day and (
            (f and hit["f"] == f and t - hit["t"] < max(it.get("r") or 0, 60))
            or (not f and hit["v"] == v)) and all(
            p in _PIC or "/.p/" + p in oas for p in hit["pic"]):
        return hit
    if rest:
        time.sleep(rest)
        ui_watchdog.give_way()
    sp = urlsplit(it["u"])
    ps = [unquote(x) for x in sp.path.split("/") if x]
    q = {k: x[-1] for k, x in parse_qs(sp.query).items()}
    mine = mw._PAGE_GATE.acquire(timeout=15)
    try:
        r = mw._handle("GET", ps[1:], q, headers, None)
    except Exception:                                # noqa: BLE001
        return None                          # صفحةٌ تعثّرت لا توقف النسخة
    finally:
        if mine:
            mw._PAGE_GATE.release()
    h = r.get("headers") or {}
    if r.get("code") != 200 or r.get("file") \
            or h.get("X-MW-Lock") or (h.get("X-MW-Offline") == "no"
                                      and not _MORE.match(BASE + rel)):
        return None
    b = r.get("body") or ""
    b = b.decode("utf-8", "replace") if isinstance(b, bytes) else str(b)
    b = b.replace(base, BASE)
    return dict(_cut(b), f=f, v=v, t=t, day=day, h=link_fp.body_hash(b),
                c=r.get("ctype", "text/html; charset=utf-8"),
                s=h.get("Content-Security-Policy", ""))


def _groups(want, base, more=False):
    """{القطعة: [(المكان، بنده)]} — مكان كل صفحةٍ من اسمها فلا ينتقل بإضافة غيرها:
    ما يتغيّر مع كل حركة معاً · ما له بصمةٌ معاً · المستندات والكشوف معاً."""
    kinds, out = {"a": [], "f": [], "d": []}, {}
    for it in want:
        k = "a" if not it.get("f") else \
            "d" if (it.get("r") or 0) >= 86400 else "f"
        kinds[k].append((it["u"][len(base):], it))
    for k, L in kinds.items():
        n = 1
        while n * SEG < len(L):
            n *= 2
        for rel, it in L:
            i = int.from_bytes(hashlib.blake2b(
                rel.encode("utf-8"), digest_size=4).digest(), "big") % n
            out.setdefault(f"{k.upper() if more else k}{n}.{i}", []).append(
                (rel, it))
    return out


def _more(segs, want, base):
    """ما تفتحه أزرار الصفحات وليس في القائمة — بصمتُه بصمةُ مستنده أو الصفحة
    التي فيها زرّه؛ ومستندٌ أقدم من الحدّ لا تُطلب صوره."""
    from services import manager_web as web
    F = {it["u"][len(base):]: it.get("f") or "" for it in want}
    docs = {}
    for rel, f in F.items():
        if rel.startswith("/doc/"):
            docs[rel.split("?", 1)[0]] = f
    got = {}
    for o in segs.values():
        for rel, at in o["lnk"].items():
            if rel in F:
                continue
            kind, no = rel.split("?", 1)[0].split("/")[2:4]
            if kind.endswith("_models"):
                src = "work_orders" if kind == "supply_models" \
                    else web._DOC_SRC.get(kind, kind)
                f = docs.get(f"/doc/{src}/{no}")
                if f:
                    got[rel] = (f, 86400)
            elif not (got.get(rel) or ("",))[0]:
                got[rel] = (F.get(at) or "", 600)
    return [{"u": base + rel, "f": f, "r": r}
            for rel, (f, r) in sorted(got.items())]


def _books(conn, v):
    """بصمة كل ما في الدفاتر — حفظٌ لا يغيّر شيئاً معروضاً (دخولٌ · عرضُ أعمدة)
    لا يُعيد رسم الصفحات."""
    from services import link_fp
    px = link_fp.prints(conn, v)
    return "|".join(str(x) for x in (
        v.split(".")[-1], px.names, px.cfg, sum(px.ent.values()) % (1 << 61),
        sum(px.wo.values()) % (1 << 61), len(px.ent),
        time.strftime("%Y-%m-%d")))


def _segment(rows, new):
    """قطعةُ صفحاتٍ (أو أكثر إن كبرت) — سجلُّها، والقطع في `new`."""
    rec = {"p": [], "q": [], "blk": set(), "pic": set(), "img": set(),
           "lnk": {}}
    comp, n, got = None, 0, 0

    def close():
        rec["q"].append(new(buf + comp.compress(b"]") + comp.flush()))
    for rel, hit in rows:
        if comp is None:
            comp, n, buf = zlib.compressobj(9), 0, b""
            buf += comp.compress(b"[")
        buf += comp.compress((b"," if n else b"") + zlib.decompress(hit["z"]))
        got += len(hit["z"])
        rec["p"].append([rel, len(rec["q"]), n, hit["c"], hit["s"]])
        for k in ("blk", "pic", "img"):
            rec[k].update(hit[k])
        for x in hit["lnk"]:
            rec["lnk"].setdefault(x, rel)
        n += 1
        if got > PIECE:                      # أكبر من حدّها: ما بعدها في غيرها
            close()
            comp, got = None, 0
    if comp:
        close()
    return dict(rec, **{k: sorted(rec[k]) for k in ("blk", "pic", "img")})


def _dictionary(segs, old, new):
    """النصوص المكررة في كل الصفحات: قطعٌ تُضاف إليها، وتُجمع من جديد إن كثرت."""
    used = {b for r in segs.values() for b in r["blk"]}
    D = [d for d in old if used & set(d["k"])]
    have = {k for d in D for k in d["k"]}
    if used <= set(_BLK) and (len(D) > 5 or len(have) > 2 * len(used) + 20):
        D, have = [], set()
    todo, part, size = sorted(used - have), {}, 0
    for i, k in enumerate(todo):
        part[k] = _BLK[k]
        size += len(part[k])
        if size > PIECE or i == len(todo) - 1:
            D.append({"k": sorted(part), "q": new(
                zlib.compress(_js(part).encode("utf-8"), 9))})
            part, size = {}, 0
    return D


def _assets(segs, old, new, first):
    """({المسار: [بصمته، قطعته، نوعه، حجمها]}، أبقي منها شيء؟) — صور المستندات
    ثم الخطّ ثم صور الموديلات؛ والجديد منها دفعاتٌ فلا يؤخّر الصفحات."""
    from models import models_catalog as mc
    from services import models_web as mw, print_fonts as pf
    vers, out, todo = mw._img_versions(), {}, []
    for k in sorted({p for r in segs.values() for p in r["pic"]}):
        todo.append(("/.p/" + k, "", lambda k=k: _PIC.get(k)))
    if any(r[0].startswith("/doc/") for s in segs.values() for r in s["p"]):
        for n in pf.font_names():
            todo.append(("/font/" + n, "1",
                         lambda n=n: (pf.font_bytes(n), "font/ttf")))

    def photo(name):
        p = mc.image_path(name) or mw._find_ci(name)
        if p is None:
            return None
        w = mw.thumb_webp(p, mw.THUMB_W)
        return (w, "image/webp") if w else mw.thumb(p, mw.THUMB_W)
    names = {}
    for s in segs.values():
        for n in s["img"]:
            names.setdefault(mw._vkey(n), n)
    for key, n in sorted(names.items()):
        if vers.get(key):
            todo.append(("/img/" + key, vers[key], lambda n=n: photo(n)))
    left = 0 if first or _now() < _S["noimg"] else STEP
    more, total = False, 0
    for path, ver, get in todo:
        o = old.get(path)
        if not o or o[0] != ver:
            if left <= 0:
                more = more or _now() >= _S["noimg"]
                if not o:
                    continue
            else:
                try:
                    data, kind = get() or (b"", "")
                except Exception:                    # noqa: BLE001
                    data = b""
                if not data or len(data) > PIECE:
                    continue
                o = [ver] + [new(data, True), kind]
                left -= o[1][1]
        total += o[1][1]
        if total > MAX_ASSETS * 4 / 3:
            break
        out[path] = o
    return out, more


def build(w, old=None, rest=REST, first=False):
    """النسخة قطعاً: {"gen": أصلها، "make": {اسمٌ: قطعةٌ جديدة}، "names": أسماء
    كل قطعها، "map": سجلّها، "sig" · "books" · "v" · "pages" · "more"}.

    `old`: سجلّ التي في السحابة — ما لم يتغيّر منها لا يُرسم ولا يُضغط ولا يُرفع."""
    from database.database import db
    from services import link_fp, manager_web, models_web as mw
    old = old or {}
    base = f"/{mw.PREFIX}/{w['token']}"
    v = mw.data_version()
    with db(readonly=True) as conn:
        books = _books(conn, v)
        L = manager_web.offline_list(conn, base, False, v, DOCS, SETS)
        dns = mw._get(conn, mw.K_TS_DNS).strip()
    headers = {"Host": dns or "localhost", "X-Forwarded-Proto": "https"}
    if w["pin"]:
        headers["Cookie"] = (f"{mw.COOKIE}=" + mw._cookie_value(
            w["token"], w["secret"], w["pin"]))
    make, photos = {}, set()

    def new(plain, pic=False):
        h, blob = seal(plain, w["mk"])
        make[h] = blob
        if pic:
            photos.add(h)
        return [h, (len(blob) + 2) // 3 * 4]
    import config
    if _FOR[0] != (str(config.DB_PATH), base):
        forget()                             # حسابٌ واحد يكفي
        _FOR[0] = (str(config.DB_PATH), base)
    day = time.strftime("%Y-%m-%d")
    want = [x for x in L if _wanted(x["u"][len(base):], x)]
    oas = old.get("as") or {}
    osegs, segs, total, cut, seen = old.get("segs") or {}, {}, 0, 0, set()

    def groups():
        yield from _groups(want, base).items()
        also = [] if first else _more(segs, want, base)
        want.extend(also)
        yield from _groups(also, base, True).items()
    for key, items in groups():
        seen.update(rel for rel, _ in items)
        o = osegs.get(key)
        # مستنداتٌ لم يتحرّك فيها شيء اليوم: لا تُرسم أصلاً
        fs = key[0] in "dD" and _sha(day + "|".join(
            f"{rel}={it['f']}" for rel, it in items))
        if not (o and fs and o["f"] == fs and all(
                p in _PIC or "/.p/" + p in oas for p in o["pic"])):
            rows = []
            for rel, it in items:
                hit = _page(w["token"], rel, it, headers, v, rest, oas)
                if hit:
                    _KEEP[rel] = hit
                    rows.append((rel, hit))
            if not rows:
                continue
            c = _sha("|".join(f"{r}:{h['h']}" for r, h in rows))
            if not (o and o["c"] == c):
                o = dict(_segment(rows, new), c=c)
            o = dict(o, f=fs)
        size = sum(q[1] for q in o["q"])
        if total + size > MAX_PAGES * 4 / 3:
            cut += len(items)
            for q in o["q"]:
                make.pop(q[0], None)
            continue
        total += size
        segs[key] = o
    for rel in [r for r in _KEEP if r not in seen]:
        _KEEP.pop(rel)
    D = _dictionary(segs, old.get("dict") or [], new)
    A, more = _assets(segs, oas, new, first)
    more = more or first                     # وما تفتحه الأزرار بعد الصفحات
    hits = list(_KEEP.values())
    for keep, k in ((_BLK, "blk"), (_PIC, "pic")):   # لا تتراكم في الذاكرة
        use = {x for h in hits for x in h[k]
               if not (k == "pic" and "/.p/" + x in oas)}   # وصلت السحابة
        for x in [x for x in keep if x not in use]:
            keep.pop(x)
    cts, csps, index, Q = [], [], [], []

    def ref(T, x):
        if x not in T:
            T.append(x)
        return T.index(x)
    order = {x["u"][len(base):]: i for i, x in enumerate(want)}
    for o in segs.values():
        for rel, q, n, c, s in o["p"]:
            index.append([rel, len(Q) + q, n, ref(cts, c), ref(csps, s)])
        Q += o["q"]
    index.sort(key=lambda e: order.get(e[0], 0))
    head = {"f": 2, "app": mw._version(), "name": mw._company().strip(),
            "cut": cut, "u": index, "c": cts, "s": csps, "q": Q,
            "b": [d["q"] for d in D],
            "a": {p: [a[1][0], a[2], a[1][1]] for p, a in A.items()}}
    sig = _sha(_js(head))
    root = new(zlib.compress(_js(dict(
        head, v=v, T=link_fp.clock(), at=int(time.time() * 1000))
        ).encode("utf-8"), 9))
    names = {root[0]} | {q[0] for q in Q} | {d["q"][0] for d in D} \
        | {a[1][0] for a in A.values()}
    return {"gen": root[0], "make": {h: b for h, b in make.items()
                                     if h in names}, "photos": photos,
            "names": names, "sig": sig, "books": books, "v": v,
            "pages": len(index), "more": more, "cut": cut,
            "pics": sum(1 for p in A if not p.startswith("/font/")),
            "map": {"gen": root[0], "names": sorted(names), "segs": segs,
                    "dict": D, "as": A}}


def forget():
    """يُنسى ما رُسم — فتُجهَّز النسخة القادمة من أولها."""
    _KEEP.clear()
    _BLK.clear()
    _PIC.clear()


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


class Lost(Exception):
    """قطعةٌ حسبناها في السحابة وليست فيها — تُجهَّز النسخة من أولها."""


def upload(w, b, had=None):
    """يرفع القطع الجديدة ثم يعتمد النسخة: عندها وحدها يُحذف ما لم يعد فيها.

    `had`: سجلّ التي في السحابة الآن (فيُرسل الفرق وحده) — أو None فيُسأل عن كل
    قطعة. ويعيد حجمها كلها في السحابة."""
    want, had = b["names"], had or {}
    old = set(had.get("names") or ())
    add = want - old
    need = add
    if not old or len(add) > 40 or _S["fails"]:
        need = set(_tries(lambda: _call("have", w["wk"], {
            "id": w["id"], "hs": sorted(add)}, timeout=60))["no"])
    if need - set(b["make"]):
        raise Lost
    for pics in (False, True):               # الصفحات ثم الصور
        batch, size = [], 0
        L = sorted(h for h in need if (h in b["photos"]) == pics)
        for i, h in enumerate(L):
            x = f'["{h}","{base64.b64encode(b["make"][h]).decode("ascii")}"]'
            if batch and size + len(x) > REQ:
                _put(w, batch, pics)
                batch, size = [], 0
            batch.append(x)
            size += len(x) + 1
            if i == len(L) - 1:
                _put(w, batch, pics)
    body = {"id": w["id"], "gen": b["gen"], "p": w["proof"], "v": b["v"],
            "share": w["share"], "salt": w["salt"]}
    body.update({"base": had["gen"], "add": sorted(add),
                 "drop": sorted(old - want)} if old else
                {"all": sorted(want)})
    j = _tries(lambda: _call("commit", w["wk"], body, timeout=60))
    return j


def _put(w, batch, pics):
    data = ("[" + ",".join(batch) + "]").encode("ascii")
    _tries(lambda: _call("add", w["wk"], data, timeout=120, id=w["id"],
                         k="p" if pics else ""))


# ══════════════════════════ الحال ══════════════════════════
def _state_path(name=STATE_FILE):
    from services.tenant_db import shared_dir
    return Path(str(shared_dir())) / "cache" / name


def state(name=STATE_FILE):
    try:
        d = json.loads(_state_path(name).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:                                # noqa: BLE001
        return {}


def _map(st):
    """سجلّ قطع النسخة التي في السحابة — أو {}: ليس لها (إصدارٌ أقدم أو تلف)."""
    m = state(MAP_FILE) if st.get("f") == 2 and st.get("gen") else {}
    return m if m.get("gen") == st.get("gen") else {}


def _save(d, name=STATE_FILE):
    p = _state_path(name)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def denied():
    """المدير العام جعل رابط هذا الحساب «مباشراً» وحده (5.12.141)؟"""
    from services import licensing, tenant_db
    return licensing.cloud_denied(tenant_db.active_tenant())


def cloud_on(conn):
    from services import models_web as mw
    return mw._get(conn, K_ON, "1") == "1" and not denied()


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
    return bool(st.get("gen") and st.get("f") == 2 and st.get("id") == w["id"]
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
    """{"on","ready","at","seen","size","used","pages","pics","err"} — لنافذة
    الرابط. `size`: ما تستهلكه نسخة هذا الرابط · `used`: الروابط كلها معاً."""
    from database.database import db
    st = state()
    with db(readonly=True) as conn:
        on, w = cloud_on(conn), _who(conn)
    ok = bool(w and st.get("id") == w["id"] and st.get("gen"))
    return {"on": on, "want": bool(w), "ready": ok, "denied": denied(),
            "at": st.get("at") if ok else 0,
            "seen": st.get("seen") if ok else 0,
            **{k: (st.get(k) or 0) if ok else 0
               for k in ("size", "used", "pages", "pics", "load")},
            "gap": _gap(st), "err": _S["err"],
            "busy": _S["busy"]}


# ══════════════════════════ العمل نفسه ══════════════════════════
def _now():
    return time.time()


def once(rest=REST, now=False):
    """جولةٌ كاملة: يحذف نسخة رابطٍ لم يعد، ويرفع ما تغيّر إن تغيّر شيء.

    `now`: طلبها المستخدم — يُسأل عنها السحابة ولو سُئلت قبل قليل.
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
        _save({}, MAP_FILE)
    if w is None:
        forget()
        return did if did == "del" else "off"
    from services import models_web as mw
    v, mine = mw.data_version(), _same(w, st)
    if mine and st.get("v") != v:
        with db(readonly=True) as conn:
            if _books(conn, v) == st.get("books"):
                st["v"] = v                          # حفظٌ لا يُعرض
                _save(st)
    if mine and st.get("v") == v and not st.get("more"):
        if not now and _now() - float(st.get("seen") or 0) < SEEN:
            return did
        return _touch(w, st) or once_again(w, rest)
    return once_again(w, rest, st)


def once_again(w, rest=REST, st=None):
    """يُجهّز النسخة ويرفع ما تغيّر منها — وإن خرجت كما هي في السحابة يُكتفى
    بخبرها. ومرةً في اليوم تُطابَق كل قطعها بما في السحابة."""
    st = st or {}
    day = time.strftime("%Y-%m-%d")
    # مفتاحٌ آخر (رمزٌ تغيّر): لا يُعاد شيءٌ من القديمة
    had = _map(st) if st.get("id") == w["id"] \
        and st.get("kh") == _sha(w["mk"]) else {}
    b = build(w, had, rest, not had)
    if had and st.get("sig") == b["sig"] and _same(w, st):
        st.update(v=b["v"], books=b["books"], more=b["more"])
        if _touch(w, st):
            _save(dict(b["map"], gen=st["gen"], names=had["names"]), MAP_FILE)
            return "same"
        had = {}
    try:
        j = upload(w, b, had if st.get("day") == day else None)
    except (Lost, Refused) as e:
        if isinstance(e, Refused) and str(e) not in ("base", "short"):
            raise
        b = build(w, None, rest, True)       # ضاع منها شيءٌ في السحابة: من أولها
        j = upload(w, b)
    now = _now()
    _save(b["map"], MAP_FILE)
    _save({"f": 2, "id": w["id"], "wk": w["wk"], "kh": _sha(w["mk"]),
           "gen": b["gen"], "sig": b["sig"], "books": b["books"], "v": b["v"],
           "at": now, "seen": now, "size": j["size"],
           "used": j.get("used") or 0, **_pace(j),
           "pages": b["pages"], "pics": b["pics"],
           "cut": b["cut"], "lock": w["lock"], "more": b["more"], "day": day})
    return "up"


def _touch(w, st):
    """«لم يتغيّر شيءٌ حتى الآن» — وإن لم تعد النسخة هناك تُرفع من جديد."""
    try:
        j = _tries(lambda: _call("seen", w["wk"], id=w["id"]))
    except Refused:
        return ""
    if j.get("gen") != st.get("gen"):
        return ""
    st.update(seen=_now(), used=j.get("used") or st.get("used") or 0,
              **_pace(j))
    _save(st)
    return "seen"


def _pace(j):
    """5.12.139: السحابة المجانية تكتب قدراً محدوداً كل يوم لكل الحسابات معاً —
    فإن اقتربت منه قالت: تباعَدوا (`gap` ثانية). `load`: كم بلغت اليوم %."""
    return {"gap": min(int(j.get("gap") or 0), 3600),
            "load": int(j.get("day") or 0)}


def _gap(st):
    """ثوانٍ بين نسختين: خمس دقائق — أو أكثر إن طلبت السحابة ذلك اليوم."""
    try:
        return max(GAP, min(int(st.get("gap") or 0), 3600))
    except (TypeError, ValueError):
        return GAP


def pending(now=None):
    """هل حان وقت جولة؟ — نظرةٌ خفيفة (بلا استعلامٍ ثقيل)."""
    from services import models_web as mw
    now = _now() if now is None else now
    v = mw.data_version()
    if v != _S["v"]:
        _S["v"], _S["first"] = v, _S["first"] or now
    st = state()
    if _S["force"] or not st.get("gen") or st.get("f") != 2:
        return True                                  # أول نسخة
    if st.get("v") == v:
        _S["first"] = 0.0
        return bool(st.get("more")) \
            or now - float(st.get("seen") or 0) >= max(SEEN, _gap(st))
    return now - _S["try"] >= _gap(st) and now - _S["first"] >= QUIET


def _go(tid, rest=REST):
    from services import link_share
    asked, _S["force"], _S["try"] = _S["force"], False, _now()
    try:
        with link_share._on(tid):
            did = once(rest, asked)
        _S.update(err="", fails=0, first=0.0)
        return did
    except Refused as e:
        if str(e) == "full":
            _S["noimg"] = _now() + 86400     # بلا صورٍ جديدة يوماً، والصفحات تُرفع
        _S["err"] = {"full": "مساحة السحابة ممتلئة", "wk": "النسخة لجهازٍ آخر",
                     "busy": "السحابة مشغولة الآن",
                     "limit": "محاولات كثيرة اليوم"}.get(str(e), str(e))
        _S["next"] = _now() + RETRY[-1 if str(e) != "full" else 0]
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
