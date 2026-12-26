# -*- coding: utf-8 -*-
"""«📦 عميل جديد» (5.12.37) — ملف تثبيتٍ واحد لعميلٍ جديد من جهاز المدير.

ملف التثبيت العام (`Gold_ERP_Setup_<v>.exe`) يُبنى على GitHub من المصدر
بلا أي إعداد اتصال (لا أسرار في المستودع)؛ فمن يثبّته وحده لا يستطيع
تسجيل الدخول: الدخول يتحقّق من الحساب عبر السحابة. هنا يُكمَّل على جهاز
المدير — حيث إعدادات الاتصال معروفة — فيخرج ملفٌّ واحد جاهز للعميل:

  1. يُقرأ إصدار «desktop-folder» على GitHub ويُحمَّل منه ملف التثبيت
     العام، وتُطابَق بصمته (sha256) المنشورة بجواره.
  2. يُلحق بآخره «ختم» فيه **رابط المشروع والمفتاح العام فقط** (وعنوان
     التحديثات) — المفتاح العام مصمَّمٌ ليكون في كل نسخة عميل؛ ومفتاح
     الخدمة (السري) يُرفض صراحةً ولا يُختم أبداً.
  3. ملف التثبيت عند العميل (setup.iss) يقرأ الختم من آخر ملفه ويكتبه
     `%APPDATA%/JadeiteERP/cloud_public.env` (ولا يغلب ملفاً موجوداً) —
     وهو الملف الذي تقرأ منه نسخة المجلد إعدادات الاتصال أصلاً.

شكل الختم في آخر الملف: <نص الإعدادات UTF-8> + طوله (8 خانات hex)
+ العلامة `MAGIC` (16 حرفاً). الملف الأصلي قبله لا يتغيّر بايتاً.

**الرابط القصير** (5.12.103): الملف الكامل نحو 150 ميجا — كبيرٌ على واتساب.
`make_link` يختم بالطريقة نفسها ملفاً صغيراً (`Gold_ERP_Online.exe`، نحو 3
ميجا — tools/folder_pack/online.iss) ويرفعه إلى مساحة التحديثات، ويعيد رابطه:
يُرسل للعميل رسالةً نصية، فينزّل الملف الصغير، وهو ينزّل الكامل ويثبّته.

**ملف واتساب** (5.12.105): `make_file` يضع الملف الصغير نفسه مختوماً في ملفٍ
مضغوط (zip، نحو 2 ميجا) على سطح المكتب يُرسل كأي ملف — بلا رفعٍ ولا مفتاح نشر.
مضغوطٌ لأن واتساب على ويندوز لا يفتح ملفات exe المرسلة فيه.
"""
import base64
import hashlib
import json
import re
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

MAGIC = b"GOLDERPSTAMPv001"          # يطابق StampMagic في setup.iss
TAIL = 8 + len(MAGIC)
MAX_PAYLOAD = 4096
RELEASE_TAG = "desktop-folder"
# 5.12.98: مستودع التنزيلات العام أولاً (حين يُنشئه المدير)، ثم مستودع البرنامج
# ما دام مفتوحاً — فيُخفى الكود متى شاء ولا ينقطع التحميل
APIS = tuple(f"https://api.github.com/repos/wwwrag80-create/{r}/releases/tags/"
             f"{RELEASE_TAG}" for r in ("gold_erp_downloads", "gold_erp"))
ASSET_RE = re.compile(r"^Gold_ERP_Setup_(\d+(?:\.\d+)*)\.exe$")
OUT_NAME = "نظام محاسبة الذهب - تثبيت {v}.exe"
ONLINE_NAME = "Gold_ERP_Online.exe"
LINK_PATH = "setup/Gold_ERP_Setup.exe"     # في مساحة التحديثات — رابطٌ ثابت
LINK_MESSAGE = (
    "برنامج «نظام محاسبة الذهب»\n\n"
    "1) افتح هذا الرابط من الكمبيوتر (ويندوز 10 أو 11):\n{link}\n\n"
    "2) افتح الملف الذي نزل واضغط «تثبيت» — يُنزَّل البرنامج ويُثبَّت ويفتح "
    "وحده.\n\n"
    "إذا سألك المتصفح عن الملف اختر «Keep»، وإذا ظهرت رسالة زرقاء من ويندوز "
    "اضغط «More info» ثم «Run anyway».")
FILE_NAME = "نظام محاسبة الذهب.zip"
FILE_EXE = "Gold_ERP_Setup.exe"            # داخل المضغوط: لاتيني لأي ويندوز
FILE_MESSAGE = (
    "برنامج «نظام محاسبة الذهب»\n\n"
    "1) نزّل الملف المرسل على الكمبيوتر (ويندوز 10 أو 11) وافتحه.\n\n"
    "2) اضغط مرتين على «Gold_ERP_Setup» ثم «تثبيت» — يُنزَّل البرنامج من "
    "الإنترنت ويُثبَّت ويفتح وحده.\n\n"
    "إذا ظهرت رسالة زرقاء من ويندوز اضغط «More info» ثم «Run anyway».")
UA = "gold-erp-desktop"


class SetupError(Exception):
    """سببٌ مفهوم للمدير بالعربية."""


# ── الختم ──────────────────────────────────────────────────────────────

def is_secret_key(key):
    """مفتاح خدمة (سري)؟ — لا يُختم في ملفٍ يُعطى لعميل أبداً."""
    k = str(key or "").strip()
    if not k:
        return False
    if k.startswith("sb_secret_"):
        return True
    parts = k.split(".")
    if len(parts) == 3:                      # مفتاح JWT القديم: الدور فيه
        try:
            pad = parts[1] + "=" * (-len(parts[1]) % 4)
            body = json.loads(base64.urlsafe_b64decode(pad.encode()))
            return str(body.get("role") or "") not in ("anon", "")
        except Exception:
            return False
    return False


def payload(url, key, update_url=""):
    """نص الإعدادات المختوم — بالصيغة نفسها التي يكتبها البرنامج احتياطاً."""
    url = str(url or "").strip().rstrip("/")
    key = str(key or "").strip()
    update_url = str(update_url or "").strip().rstrip("/")
    if not url.startswith("https://"):
        raise SetupError("رابط السحابة على هذا الجهاز غير صحيح أو غير موجود")
    if not key:
        raise SetupError("المفتاح العام للسحابة غير موجود على هذا الجهاز")
    if is_secret_key(key):
        raise SetupError("المفتاح الموجود مفتاح خدمة سري — لا يوضع في ملف "
                         "عميل أبداً")
    for v in (url, key, update_url):
        if any(c in v for c in "\r\n\0") or not v.isascii():
            raise SetupError("إعدادات الاتصال فيها رموز غير متوقعة")
    txt = ("# public connection settings (installer stamp) - no service keys\n"
           f"SUPABASE_URL={url}\nSUPABASE_PUBLISHABLE_KEY={key}\n")
    if update_url.startswith("https://"):
        txt += f"UPDATE_URL={update_url}\n"
    data = txt.encode("utf-8")
    if len(data) > MAX_PAYLOAD:
        raise SetupError("إعدادات الاتصال أطول من المتوقع")
    return data


def _split(blob):
    """(الأصل, نص الختم أو None) من محتوى ملف."""
    if len(blob) < TAIL or not blob.endswith(MAGIC):
        return blob, None
    try:
        n = int(blob[-TAIL:-len(MAGIC)].decode("ascii"), 16)
    except Exception:
        return blob, None
    if n <= 0 or n > MAX_PAYLOAD or n + TAIL > len(blob):
        return blob, None
    return blob[:-(n + TAIL)], blob[-(n + TAIL):-TAIL]


def read_stamp(path):
    """ما خُتم في آخر ملف التثبيت: {"SUPABASE_URL":..., ...} — أو None."""
    p = Path(path)
    with p.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - (MAX_PAYLOAD + TAIL)))
        tail = f.read()
    _base, raw = _split(tail)
    if raw is None:
        return None
    out = {}
    for line in raw.decode("utf-8").splitlines():
        if "=" in line and not line.startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _signature(f):
    """(موضع خانة التوقيع في ترويسة الملف، موضع التوقيع، حجمه) — أو None إن لم
    يكن الملف موقّعاً بشهادة (Authenticode)."""
    f.seek(0)
    head = f.read(4096)
    try:
        pe = int.from_bytes(head[0x3C:0x40], "little")
        if head[:2] != b"MZ" or head[pe:pe + 4] != b"PE\0\0":
            return None
        magic = int.from_bytes(head[pe + 24:pe + 26], "little")
        at = pe + 24 + {0x10B: 96, 0x20B: 112}[magic] + 4 * 8
        pos = int.from_bytes(head[at:at + 4], "little")
        size = int.from_bytes(head[at + 4:at + 8], "little")
    except (KeyError, IndexError):
        return None
    return (at, pos, size) if pos and size else None


def stamp(src, dst, url, key, update_url=""):
    """ينسخ ملف التثبيت العام إلى `dst` ويختم آخره بإعدادات الاتصال.

    ختمٌ سابق في الأصل يُزال أولاً (لا ختمان)، والأصل نفسه لا يُمسّ.

    5.12.98: وإن كان الملف موقّعاً بشهادة فالختم يوضع **داخل خانة التوقيع**
    (لا تدخل في حساب ويندوز للتوقيع) — وإلا لقال ويندوز إن الملف عُدّل.
    """
    data = payload(url, key, update_url)
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".part")
    with src.open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        cut = max(0, size - (MAX_PAYLOAD + TAIL))
        f.seek(cut)
        base_tail, old = _split(f.read())
    keep = size if old is None else cut + len(base_tail)
    with src.open("rb") as fi, tmp.open("wb") as fo:
        left = keep
        while left > 0:
            chunk = fi.read(min(1 << 20, left))
            if not chunk:
                break
            fo.write(chunk)
            left -= len(chunk)
        tail = data + b"%08x" % len(data) + MAGIC
        signed = _signature(fi)
        if signed:
            tail = b"\0" * (-(keep + len(tail)) % 8) + tail
        fo.write(tail)
        if signed:
            at, pos, was = signed
            if pos + was != size:
                raise SetupError("ملف التثبيت الموقّع غير متوقّع الشكل")
            now = (keep + len(tail) - pos).to_bytes(4, "little")
            for where in (at + 4, pos):       # حجم الخانة، وطول التوقيع فيها
                fo.seek(where)
                fo.write(now)
    tmp.replace(dst)
    return dst


# ── إعدادات هذا الجهاز ────────────────────────────────────────────────

def public_creds():
    """(رابط المشروع, المفتاح العام, عنوان التحديثات) كما يدخل بها هذا الجهاز.

    بالترتيب نفسه الذي يستعمله الدخول (`cloud_auth._rpc`): الإعدادات
    المركزية ثم إعدادات المصنع المحفوظة في مجلد بياناته.
    """
    import app_config
    url = (app_config.supabase_url() or "").strip()
    key = (app_config.supabase_key() or "").strip()
    if not (url and key):
        try:
            from services import tenant
            cfg = tenant.cloud_config()
            url = url or str(cfg.get("url") or "").strip()
            key = key or str(cfg.get("key") or "").strip()
        except Exception:
            pass
    upd = ""
    try:
        from services import update_channel
        upd = update_channel._base_url() or ""
    except Exception:
        upd = ""
    if not upd:
        try:
            upd = app_config.publish_url() or ""
        except Exception:
            upd = ""
    url = url.rstrip("/")
    for tail in ("/rest/v1", "/rest", "/auth/v1"):
        if url.endswith(tail):
            url = url[: -len(tail)]
    return url, key, (upd or url).rstrip("/")


# ── ملف التثبيت العام من GitHub ────────────────────────────────────────

def _vt(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v or "")))


def _get(url, timeout=30):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def find_setup(api=None):
    """أحدث ملف تثبيت منشور: {"version","name","url","size","sha_url"}.

    من أول مكانٍ فيه ملف تثبيت (`APIS`)."""
    return _first_place(_find_setup, api)


def _first_place(find, api=None):
    places = (api,) if api else APIS
    for i, place in enumerate(places):
        try:
            return find(place)
        except SetupError:
            if i == len(places) - 1:
                raise


def _assets(api):
    try:
        rel = json.loads(_get(api).decode("utf-8"))
    except Exception as e:
        raise SetupError(f"تعذّر الوصول إلى صفحة النسخ على GitHub: {e}")
    return {a.get("name"): a for a in rel.get("assets") or []}


def find_online(api=None):
    """ملف التثبيت الصغير المنشور مع آخر إصدار: {"name","url","sha_url"}."""
    return _first_place(_find_online, api)


def _find_online(api):
    assets = _assets(api)
    a, sha = assets.get(ONLINE_NAME), assets.get(ONLINE_NAME + ".sha256")
    if not a or not sha or not a.get("browser_download_url"):
        raise SetupError("ملف الرابط يُجهَّز الآن على الخادم — لم يُنشر بعد. "
                         "أعد المحاولة بعد دقائق")
    return {"name": ONLINE_NAME, "url": a["browser_download_url"],
            "size": int(a.get("size") or 0),
            "sha_url": sha.get("browser_download_url")}


def _find_setup(api):
    best = None
    assets = _assets(api)
    for name, a in assets.items():
        m = ASSET_RE.match(str(name or ""))
        if not m:
            continue
        if best is None or _vt(m.group(1)) > _vt(best["version"]):
            sha = assets.get(f"{name}.sha256") or {}
            best = {"version": m.group(1), "name": name,
                    "url": a.get("browser_download_url"),
                    "size": int(a.get("size") or 0),
                    "sha_url": sha.get("browser_download_url")}
    if not best or not best["url"]:
        raise SetupError("لا يوجد ملف تثبيت منشور بعد على GitHub")
    if not best["sha_url"]:
        raise SetupError("ملف التثبيت المنشور بلا بصمة للتحقق — لن يُستعمل")
    return best


def _sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download(info, cache_dir):
    """يحمّل ملف التثبيت العام إلى مجلدٍ مؤقت دائم ويطابق بصمته.

    نسخةٌ سابقة بالبصمة نفسها تُستعمل بلا تحميل.
    """
    try:
        want = _get(info["sha_url"]).decode("ascii", "replace").split()[0]
    except Exception as e:
        raise SetupError(f"تعذّر تحميل بصمة ملف التثبيت: {e}")
    want = want.strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", want):
        raise SetupError("بصمة ملف التثبيت المنشورة غير صالحة")
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    dst = cache / info["name"]
    if dst.exists() and _sha256(dst) == want:
        return dst
    part = cache / (info["name"] + ".part")
    try:
        req = urllib.request.Request(info["url"], headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=60) as r, \
                part.open("wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
    except Exception as e:
        try:
            part.unlink()
        except Exception:
            pass
        raise SetupError(f"انقطع تحميل ملف التثبيت: {e}")
    if _sha256(part) != want:
        part.unlink()
        raise SetupError("ملف التثبيت المحمَّل لا يطابق بصمته المنشورة — "
                         "لم يُستعمل. أعد المحاولة")
    part.replace(dst)
    for old in cache.glob("Gold_ERP_Setup_*.exe"):
        if old != dst and ASSET_RE.match(info["name"]):
            try:
                old.unlink()
            except Exception:
                pass
    return dst


def cache_dir():
    import app_config
    return Path(str(app_config.USER_DIR)) / "setup_cache"


def default_out_dir():
    d = Path.home() / "Desktop"
    return d if d.is_dir() else Path(tempfile.gettempdir())


def make_for_customer(out_dir=None, api=None, creds=None):
    """الطريق كاملاً: إعدادات هذا الجهاز ← التحميل والتحقق ← الختم.

    يُعيد {"path","version","url"}؛ أو يرفع `SetupError` بسببٍ مفهوم.
    """
    url, key, upd = creds or public_creds()
    payload(url, key, upd)                    # يفشل مبكراً قبل أي تحميل
    info = find_setup(api)
    src = download(info, cache_dir())
    out = Path(out_dir or default_out_dir()) / OUT_NAME.format(
        v=info["version"])
    stamp(src, out, url, key, upd)
    got = read_stamp(out) or {}
    if got.get("SUPABASE_URL") != url.rstrip("/") \
            or got.get("SUPABASE_PUBLISHABLE_KEY") != key:
        raise SetupError("تعذّر التحقق من الملف الناتج")
    return {"path": str(out), "version": info["version"], "url": url}


# ── الملف الصغير المختوم: ملفٌّ يُرسل أو رابط ──────────────────────────

def _small(api, creds):
    """محتوى الملف الصغير المنشور مختوماً بإعدادات الاتصال العامة."""
    url, key, upd = creds
    src = download(find_online(api), cache_dir())
    out = stamp(src, cache_dir() / "Gold_ERP_link.exe", url, key, upd)
    got = read_stamp(out) or {}
    if got.get("SUPABASE_URL") != url.rstrip("/") \
            or got.get("SUPABASE_PUBLISHABLE_KEY") != key:
        raise SetupError("تعذّر التحقق من الملف الناتج")
    return out.read_bytes()


def make_file(out_dir=None, api=None, creds=None):
    """«ملف واتساب» (5.12.105): {"path","message","size"} — ملفٌّ مضغوط فيه
    الملف الصغير المختوم. واحدٌ لكل العملاء، ويثبّت آخر إصدارٍ دائماً."""
    import time
    url, key, upd = creds or public_creds()
    payload(url, key, upd)
    data = _small(api, (url, key, upd))
    out = Path(out_dir or default_out_dir()) / FILE_NAME
    tmp = out.with_name(out.name + ".part")
    try:
        item = zipfile.ZipInfo(FILE_EXE, time.localtime()[:6])
        item.compress_type = zipfile.ZIP_DEFLATED
        with zipfile.ZipFile(tmp, "w") as z:
            z.writestr(item, data)
        with zipfile.ZipFile(tmp) as z:
            if z.namelist() != [FILE_EXE] or z.read(FILE_EXE) != data:
                raise SetupError("تعذّر التحقق من الملف الناتج")
        tmp.replace(out)
    except OSError as e:
        raise SetupError(f"تعذّر حفظ الملف في {out.parent}: {e}")
    finally:
        tmp.unlink(missing_ok=True)
    return {"path": str(out), "message": FILE_MESSAGE,
            "size": out.stat().st_size}


# ── الرابط القصير (5.12.103) ───────────────────────────────────────────

def link_of(url):
    """رابط الملف الصغير في مساحة التحديثات — واحدٌ ثابت لكل العملاء."""
    from services.update_publish import BUCKET
    return f"{url.rstrip('/')}/storage/v1/object/public/{BUCKET}/{LINK_PATH}"


def link_message(link):
    """الرسالة الجاهزة للإرسال: الرابط وما يفعله العميل."""
    return LINK_MESSAGE.format(link=link)


def _live(link):
    """ما يصل إلى من يفتح الرابط الآن (bytes) — أو None إن لم يُرفع بعد."""
    import time
    import urllib.error
    req = urllib.request.Request(f"{link}?t={int(time.time() * 1000)}",
                                 headers={"User-Agent": UA,
                                          "Cache-Control": "no-cache"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            return None
        raise SetupError(f"تعذّر فتح الرابط بعد رفعه ({e.code})")
    except OSError as e:
        raise SetupError(f"تعذّر الاتصال بالسحابة: {e}")


def make_link(api=None, creds=None, service=None, tries=5, wait=2.0):
    """يجهّز رابط البرنامج ويعيد {"link","message","uploaded"}.

    الملف الصغير المنشور ← بصمته ← ختمه بإعدادات الاتصال العامة ← رفعه إلى
    مساحة التحديثات بمفتاح الخدمة الذي على جهاز المدير (`service`) ← ثم
    يُفتح الرابط كما يفتحه العميل ويُطابَق. والمرفوع نفسه لا يُرفع ثانيةً.
    مفتاح الخدمة للرفع وحده: لا يُختم في الملف ولا يظهر في الرابط.
    """
    import threading
    from services import update_publish as up
    url, key, upd = creds or public_creds()
    payload(url, key, upd)
    purl, skey = service or up.creds()
    if not (purl and skey):
        raise SetupError("مفتاح النشر غير محفوظ على هذا الجهاز")
    data = _small(api, (url, key, upd))
    link = link_of(purl)
    res = {"link": link, "message": link_message(link), "uploaded": False,
           "size": len(data)}
    if _live(link) == data:
        return res
    up._upload(purl, skey, LINK_PATH, data, "application/octet-stream")
    res["uploaded"] = True
    pause = threading.Event()
    for n in range(max(1, int(tries))):
        if _live(link) == data:
            return res
        if n + 1 < tries:
            pause.wait(wait)
    raise SetupError("رُفع الملف لكن الرابط لم يُحدَّث بعد — أعد المحاولة بعد "
                     "دقيقة")
