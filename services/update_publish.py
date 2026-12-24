# -*- coding: utf-8 -*-
"""نشر تحديث البرنامج لكل المصانع (5.12.34) — من جهاز المدير نفسه.

زرّ «📤 نشر التحديث لكل المصانع» في برنامج المدير يستعمل هذا الملف: يختار
المدير **ملف التحديث نفسه الذي ثبّته على جهازه وجرّبه**، فيُرفع إلى تخزين
التحديثات (Supabase · حاوية `app-updates`) بمفتاح الخدمة الموجود في `.env`
على جهازه وحده — لا يخرج المفتاح منه إلى أحد ولا يمرّ بـGitHub.
و`tools/publish_update.py` (سطر الأوامر و GitHub) يستعمله كذلك.

الضمانات:
* لا يظهر الزرّ إلا حيث مفتاح الخدمة (نسخة المدير العام) — نسخ المصانع بلا مفتاح.
* الملف يجب أن يكون **الإصدار المثبَّت الآن** على الجهاز (جُرِّب) — وإلا رُفض.
* لا يُنشر إصدارٌ منشورٌ أصلاً أو أقدم منه.
* الحزمة أولاً ثم البيان — فلا يرى مصنعٌ إعلاناً برابطٍ ناقص.
* **المساحة**: تبقى آخر حزمتين فقط (~16 م.ب لكلٍّ منهما).
* بعد النشر: يُقرأ البيان العام وتُحمَّل الحزمة وتُطابَق بصمتها كما يفعل كل مصنع.
"""
import hashlib
import json
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

BUCKET = "app-updates"
MANIFEST = "latest.json"
PRODUCT = "Jadeite Gold ERP"
KEEP = 2


def creds():
    """(رابط المشروع، مفتاح الخدمة) من إعدادات هذا الجهاز — أو فارغان.
    5.12.36: والجهاز الذي يدخل بالحساب المحلي (بلا إعدادات سحابة) يقرؤهما مما
    حفظه المدير في نافذة الربط."""
    try:
        from core import app_config
        return ((app_config.publish_url() or "").strip().rstrip("/"),
                (app_config.supabase_service_key() or "").strip())
    except Exception:                                  # noqa: BLE001
        return "", ""


def available():
    """زرّ النشر لنسخة المدير العام وحدها (فيها الرابط ومفتاح الخدمة)."""
    url, key = creds()
    return bool(url and key)


def check_key(url, key, timeout=30):
    """يجرّب مفتاح الخدمة على التخزين: "ok" · "no_bucket" · "bad_key"."""
    req = urllib.request.Request(
        f"{url}/storage/v1/bucket/{BUCKET}",
        headers={"Authorization": f"Bearer {key}", "apikey": key})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return "ok" if r.status == 200 else "bad_key"
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", "replace")
        except Exception:                              # noqa: BLE001
            pass
        low = body.lower()
        if e.code in (401, 403) or any(w in low for w in (
                "unauthorized", "signature", "invalid api key", "jwt")):
            return "bad_key"
        if e.code in (400, 404) and "not found" in low:
            return "no_bucket"
        return f"error:{e.code}"


def create_bucket(url, key):
    """ينشئ مساحة التحديثات «app-updates» عامّة القراءة (مرةً واحدة)."""
    _api(url, key, "POST", "bucket",
         {"id": BUCKET, "name": BUCKET, "public": True})
    return True


def save_key(key, url=None):
    """يحفظ مفتاح الخدمة (ورابط المشروع) على هذا الجهاز وحده (ملف «publish.key»
    في مجلد المستخدم)."""
    from core import app_config
    return app_config.save_publish_key(key, url)


def normalize_url(u):
    """رابط المشروع كما يُلصق (بمسارٍ زائد أو بلا https) ← https://xxxx.supabase.co"""
    u = str(u or "").strip().rstrip("/")
    for tail in ("/rest/v1", "/rest", "/auth/v1", "/storage/v1"):
        if u.endswith(tail):
            u = u[: -len(tail)]
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u.rstrip("/")


SOURCE_NAME = "update_source.json"


def with_source(data, url, root="", sign_with=None):
    """الحزمة نفسها ومعها «عنوان التحديثات» (`services/update_source.json`):
    رابط المشروع **وحده** (لا مفاتيح) — فكل مصنعٍ ثبّتها يعرف من أين يقرأ
    التحديثات التالية ولو لم يكن برنامجه مربوطاً بالسحابة.

    `sign_with`: المفتاح الخاص — تُضاف المفاتيح العامة ثم تُوقَّع (5.12.98)."""
    import io
    import zipfile
    from services import update_sign
    pre = (f"{root}/" if root else "") + "services/"
    name, keys = pre + SOURCE_NAME, pre + update_sign.KEYS
    src = io.BytesIO(data)
    out = io.BytesIO()
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(
            out, "w", zipfile.ZIP_DEFLATED) as zout:
        for it in zin.infolist():
            if it.filename in (name, keys, update_sign.SIG):
                continue
            zout.writestr(it, zin.read(it.filename))
        zout.writestr(name, json.dumps({"url": url}, ensure_ascii=False))
        if sign_with is not None:
            zout.writestr(keys, update_sign.keys_json(sign_with))
    data = out.getvalue()
    return data if sign_with is None else update_sign.sign_bytes(
        data, sign_with)


def _vt(v):
    out = []
    for part in str(v).split("."):
        d = "".join(c for c in part if c.isdigit())
        out.append(int(d) if d else 0)
    return tuple((out + [0, 0, 0, 0])[:4])


def _get(u, timeout=60):
    req = urllib.request.Request(u, headers={"Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def published(url=None):
    """البيان المنشور الآن (dict) — أو None إن لم يُنشر شيءٌ بعد."""
    url = url or creds()[0]
    try:
        return json.loads(_get(
            f"{url}/storage/v1/object/public/{BUCKET}/{MANIFEST}"
            f"?t={int(datetime.now().timestamp())}").decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            return None
        raise


def _upload(url, key, name, data, content_type, cache="max-age=0"):
    """يرفع ملفاً (ويستبدل الموجود). `cache`: مدة بقائه في ذاكرة شبكة التوزيع —
    Supabase يجعلها ساعةً افتراضاً، فلو بقي بها البيان لما رأت المصانع التحديث
    الجديد ساعة، ولفشل التحقق بعد النشر. البيان بلا ذاكرة، والحزمة باسمٍ فريد
    لكل إصدار فتُحفظ طويلاً بلا ضرر."""
    req = urllib.request.Request(
        f"{url}/storage/v1/object/{BUCKET}/{name}", data=data,
        method="POST", headers={
            "Authorization": f"Bearer {key}", "apikey": key,
            "Content-Type": content_type, "x-upsert": "true",
            "cache-control": cache})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            if r.status not in (200, 201):
                raise ValueError(f"فشل الرفع ({r.status})")
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:                              # noqa: BLE001
            pass
        if e.code == 404 or "Bucket not found" in detail:
            raise ValueError(
                f"مساحة التخزين «{BUCKET}» غير موجودة — أنشئها في Supabase ← "
                f"Storage باسم {BUCKET} واجعلها عامة (Public)")
        if e.code in (401, 403):
            raise ValueError("مفتاح الخدمة غير صحيح أو بلا صلاحية — راجع "
                             "SUPABASE_SERVICE_KEY في ملف .env")
        raise ValueError(f"فشل الرفع ({e.code}): {detail}")


def _api(url, key, method, path, body):
    req = urllib.request.Request(
        f"{url}/storage/v1/{path}", method=method,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "apikey": key,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw.decode("utf-8")) if raw else None


def prune(url, key, keep=KEEP):
    """يحذف حزم التحديث القديمة ويُبقي أحدث `keep` — (المحذوف، الحجم الباقي)."""
    items = _api(url, key, "POST", f"object/list/{BUCKET}",
                 {"prefix": "", "limit": 1000, "offset": 0}) or []
    pk = []
    for it in items:
        n = str(it.get("name") or "")
        if n.startswith("jadeite_update_") and n.endswith(".jup"):
            pk.append((_vt(n[len("jadeite_update_"):-4]), n,
                       int(((it.get("metadata") or {}).get("size")) or 0)))
    pk.sort(reverse=True)
    keep = max(1, int(keep))
    old = [n for _v, n, _s in pk[keep:]]
    if old:
        _api(url, key, "DELETE", f"object/{BUCKET}", {"prefixes": old})
    return old, sum(sz for _v, _n, sz in pk[:keep])


def verify(url, version, sha256, tries=6, wait=3.0):
    """كما يفعل برنامج كل مصنع: البيان العام ثم الحزمة ببصمتها — حجمها.
    يعيد المحاولة ثوانيَ قليلة (انتشار التحديث في شبكة التوزيع)."""
    # يجري دائماً في خيطٍ جانبي (زرّ البرنامج يناديه بـrun_bg) أو في سطر الأوامر —
    # فالانتظار بين المحاولات لا يجمّد الواجهة
    import threading
    pause = threading.Event()
    last = None
    for n in range(max(1, int(tries))):
        try:
            return _verify_once(url, version, sha256)
        except (ValueError, urllib.error.URLError, OSError) as e:
            last = e
            if n + 1 < tries:
                pause.wait(wait)
    raise ValueError(str(last))


def _verify_once(url, version, sha256):
    man = published(url)
    if not man or str(man.get("version")) != str(version):
        raise ValueError(f"التحقق فشل: المنشور {man and man.get('version')}"
                         f" لا {version}")
    data = _get(f"{url}/storage/v1/object/public/{BUCKET}/{man['url']}",
                timeout=300)
    if hashlib.sha256(data).hexdigest() != sha256 or \
            man.get("sha256") != sha256:
        raise ValueError("التحقق فشل: بصمة الحزمة المنشورة لا تطابق")
    from services import update_sign
    pub = update_sign.signer(data)
    if pub is None or update_sign.key_id(pub) != man.get("key"):
        raise ValueError("التحقق فشل: الحزمة المنشورة بلا توقيعك")
    return len(data)


def publish_package(path, url=None, key=None, keep=KEEP, force=False,
                    require_running=True, on_step=None):
    """ينشر ملف التحديث `path` لكل المصانع — {version, size, removed, left}.

    `require_running`: الملف يجب أن يكون الإصدار المثبَّت الآن (زرّ البرنامج)."""
    from services import updater

    def step(t):
        if callable(on_step):
            try:
                on_step(t)
            except Exception:                          # noqa: BLE001
                pass
    if not (url and key):
        url, key = creds()
    if not (url and key):
        raise ValueError("رابط السحابة أو مفتاح الخدمة غير موجود في إعدادات "
                         "هذا الجهاز (.env)")
    step("فحص ملف التحديث…")
    info = updater.inspect(path)
    ver = str(info.get("version") or "")
    if not ver or ver == "غير معروف":
        raise ValueError("ملف التحديث بلا رقم إصدار")
    if require_running and not info.get("is_same"):
        raise ValueError(
            f"هذا الملف إصداره {ver}، والمثبَّت على هذا الجهاز {info['current']}"
            " — ثبّته وجرّبه أولاً، ثم انشره")
    step("قراءة الإصدار المنشور…")
    pub = published(url)
    if pub and not force and _vt(pub.get("version")) >= _vt(ver):
        raise ValueError(
            f"الإصدار المنشور {pub.get('version')} ليس أقدم من {ver} — "
            "لا يُنشر شيء")
    # 5.12.98: التوقيع بمفتاح هذا الجهاز (يُولَّد أول مرة) — وإن كانت الأجهزة
    # تنتظر مفتاحاً آخر توقّف النشر هنا قبل رفع أي شيء
    from services import p256, update_sign
    step("توقيع التحديث…")
    d = update_sign.key_for_publish(str((pub or {}).get("key") or ""))
    p = Path(str(path))
    # 5.12.36: «عنوان التحديثات» داخل الحزمة المنشورة — ونسخةٌ منها بجوار
    # الملف تُرسل مرةً للمصانع التي لم تُربط بعد
    data = with_source(p.read_bytes(), url, info.get("root") or "", d)
    sha = hashlib.sha256(data).hexdigest()
    name = f"jadeite_update_{ver}.jup"
    factory_copy = ""
    try:
        fc = p.with_name(f"jadeite_update_{ver}_factories.jup")
        fc.write_bytes(data)
        factory_copy = str(fc)
    except Exception:                                  # noqa: BLE001
        factory_copy = ""
    step(f"رفع الحزمة ({len(data) / 1048576:.1f} م.ب)…")
    _upload(url, key, name, data, "application/octet-stream",
            cache="max-age=31536000")
    step("نشر الإعلان لكل المصانع…")
    man = {"product": PRODUCT, "version": ver,
           "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
           "url": name, "sha256": sha, "size": len(data),
           "key": update_sign.key_id(p256.public_bytes(d)),
           "notes": str(info.get("notes") or "")[:4000]}
    _upload(url, key, MANIFEST,
            json.dumps(man, ensure_ascii=False, indent=1).encode("utf-8"),
            "application/json")
    step("حذف الحزم القديمة (توفير المساحة)…")
    warn = ""
    try:
        removed, left = prune(url, key, keep)
    except Exception as e:                             # noqa: BLE001
        # النشر تمّ — تعذّر الحذف وحده (يُعاد في النشر التالي)
        removed, left, warn = [], 0, f"تعذّر حذف الحزم القديمة: {e}"
    step("التحقق كما يفعل كل مصنع…")
    size = verify(url, ver, sha)
    update_sign.pin([p256.public_bytes(d)])
    return {"show_code": not update_sign.noted(), "version": ver, "size": size, "removed": removed, "left": left,
            "previous": (pub or {}).get("version") or "", "warn": warn,
            "factory_copy": factory_copy}
