# -*- coding: utf-8 -*-
"""النسخة الاحتياطية في رابط المدير (5.12.121) — محفوظةٌ على جوال المدير نفسه.

    جهاز المصنع يعمل ← الجوال يأخذ منه نسخةً كاملة وحده كلما تغيّر شيء
    ← تعطّل الجهاز ← يفتح المدير الرابط نفسه فيجد «نسخة احتياطية»
    ← «تنزيل النسخة» ← يستعيدها البرنامج على أي جهازٍ جديد.

**بلا سحابة**: لا تُحفظ النسخة في أي خادم. هي على الجوال وحده، فتُنزَّل منه
وجهاز المصنع مطفأ أو تالف، ولو تغيّر الرابط أو أُوقف بعد ذلك.

ملف النسخة بترتيب الفلاشة نفسه (`services.usb_mirror`)، فتستعيده شاشة
«♻ استعادة» (`services.usb_restore`) بخطواتها وفحوصها نفسها:

    TreeSoft_Mirror/mirror.json · .mirror_state.json
    TreeSoft_Mirror/Data/data/tenants/<الحساب>/gold_erp.db  (وسنواته)
    TreeSoft_Mirror/Data/…  إعداداته وصوره

**ما لا يخرج إلى الجوال أبداً**: بيانات حسابٍ آخر على الجهاز نفسه · مفاتيح
الخدمة والنشر · رمز المدير العام · المفتاح الخاص للربط مع الهيئة (يُربط الجهاز
الجديد برمزٍ جديد من بوابتها).

**من يأخذها؟** جوالٌ دخل الرابط وفتح لوحة «نسخة احتياطية» مرةً واحدة، فيُعلَّم
بملف تعريفٍ موقَّع. 5.12.127: بلا رمز اللوحات — إلا إن اختارها المدير في «الرموز
والأقفال» ← «اللوحات المقفلة»: فتُفتح به، وتغييره يوقف كل من قبله حتى يفتحها
بالجديد؛ وما نُزّل إلى جوالٍ من قبل يبقى عليه.
"""
import base64
import hashlib
import hmac
import io
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import time
import zipfile
import zlib
from datetime import datetime
from pathlib import Path

from services import usb_mirror as um

COOKIE = "mwbk"
COOKIE_DAYS = 365
TOP = um.ROOT_NAME + "/"
DATA = TOP + "Data/"
README = "اقرأني - كيف تستعيد هذه النسخة.txt"
FILE_PREFIX = "TreeSoft_Backup_"         # اسم الملف الذي يُنزَّل من الرابط
PART = 1024 * 1024                       # يُنزَّل أجزاءً: انقطاعٌ لا يعيد كله
IDLE = 600.0                             # النسخة المجهَّزة تبقى في الذاكرة
SMALL = 2 * 1024 * 1024                  # أكبر ملف إعداداتٍ يدخلها
SMALL_ALL = 30 * 1024 * 1024
DRAFTS = ".drafts"                       # مسوّدات الشاشات (`services.drafts`)
PHOTO_RAW = 350 * 1024                   # صورةٌ أكبر من هذا تُصغَّر للجوال
PHOTO_W = 1600
PHOTO_DIRS = ("model_images", "invoice_photos")
# 5.12.123: وما تحتهما كذلك — صور الفواتير المعلّقة والمسوّدات، وأصول صور
# الموديلات المحسّنة (تُطبع «بخلفيتها» ويُعاد التحسين منها). والأصول آخراً
PHOTO_SUBS = ("model_images", "invoice_photos", "invoice_photos/pending",
              "model_images/_original")
# مجلداتٌ في مساحة الحساب لا تدخل: تُبنى وحدها، أو تُرسل على حدة
SKIP_DIRS = set(PHOTO_DIRS) | {"cache", "vision", "tenants",
                               "backups", "barcodes", "phone_capture", "logs",
                               um.RESTORE_DIR, "__pycache__"}
# ملفاتٌ تخصّ الجهاز أو فيها سرّ — لا تخرج منه
SECRET = {"admin_token.json", "device_id.txt", "admin_accounts.json",
          "screen_code.json",
          "hotspot.json", "auth_cache.json", "tenant.json", "publish.key",
          "link_cloud.json", "link_cloud_map.json"}

_LOCK = threading.Lock()
_PKG = {}                                # مجلّد الحساب ← آخر نسخةٍ جُهّزت
_DROP = [None]

README_TEXT = """نسخة احتياطية من رابط المدير

كيف تستعيدها على جهازٍ جديد:
1) ثبّت البرنامج على الجهاز الجديد.
2) انقل هذا الملف إلى الجهاز كما هو (لا تفكّ ضغطه).
3) في شاشة الدخول اضغط «♻ استعادة»، ثم «📄 ملف من الرابط…» واختر هذا الملف.
4) اضغط «استعد الآن»، ثم ادخل باسمك وكلمة مرورك كالمعتاد.

في هذا الملف حساباتك كلها: احفظه في مكانٍ آمن ولا ترسله إلى أحد.
"""


# ══════════════════════════ ما يدخل النسخة ══════════════════════════

def _where():
    """(مجلد الحساب على هذا الجهاز, مكانه في النسخة, هويته أو "")."""
    from services import tenant_db
    root = Path(str(tenant_db.shared_dir()))
    tid = tenant_db.active_tenant() or ""
    rel = f"data/tenants/{tenant_db._safe_id(tid)}/" if tid else "data/"
    return root, rel, tid


def _databases(root):
    """[(المكان داخل مجلد الحساب, المسار)] — الرئيسية ثم السنوات المستقلة."""
    from services import year_db
    out = [(year_db.DB_NAME, Path(str(year_db.main_db_path())))]
    try:
        for p in sorted((root / year_db.YEARS_DIR).glob(
                f"*/{year_db.DB_NAME}")):
            out.append((f"{year_db.YEARS_DIR}/{p.parent.name}/{p.name}", p))
    except OSError:
        pass
    return [(r, p) for r, p in out if p.is_file()]


def _is_secret(name):
    low = name.lower()
    return low in SECRET or low.startswith("egs_") or low.startswith(".") \
        or low.endswith((".key", ".pem", ".env")) or um._skip(name)


def _small_files(root):
    """ملفات إعداد الحساب (ترتيب اللوحات والقوائم، سجلّ السنوات، شعاره…)."""
    total = 0
    for dirpath, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS
                         and not d.startswith("."))
        for n in sorted(files):
            p = Path(dirpath) / n
            if _is_secret(n) or n.lower().endswith(um.DB_EXT):
                continue
            try:
                size = p.stat().st_size
            except OSError:
                continue
            total += size
            keep = n.lower().endswith((".json", DRAFTS))
            if (size > SMALL and not keep) or total > SMALL_ALL:
                total -= size
                continue
            yield p.relative_to(root).as_posix(), p
    # سجلّ تحسين صور الدليل (ملفٌّ صغير داخل مجلد الصور)
    for d in PHOTO_DIRS:
        try:
            for p in sorted(list((root / d).glob("*.json"))
                            + list((root / d / "_original").glob("*.json"))):
                if p.stat().st_size <= SMALL and not _is_secret(p.name):
                    yield p.relative_to(root).as_posix(), p
        except OSError:
            continue


def _read_small(p):
    """محتوى ملفٍ صغير. المسوّدات قاعدةٌ صغيرة قد تُكتب الآن: لقطةٌ متّسقة."""
    if not p.name.lower().endswith(DRAFTS):
        return p.read_bytes()
    fd, tmp = tempfile.mkstemp(prefix="treesoft_dr_")
    os.close(fd)
    try:
        um.snapshot_db(p, tmp)
        return Path(tmp).read_bytes()
    except (um.MirrorError, sqlite3.Error):
        return p.read_bytes()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def version():
    """بصمة كل ما يدخل النسخة: الحسابات، والمسوّدات وترتيب الشاشات معها —
    فما تغيّر منها وحده يدخل النسخة التالية كذلك (5.12.123)."""
    from services import models_web
    root, _rel, _tid = _where()
    h = hashlib.sha1()
    for r, p in _small_files(root):
        try:
            s = p.stat()
        except OSError:
            continue
        h.update(f"{r}|{s.st_size}|{s.st_mtime_ns}".encode("utf-8"))
    return f"{models_web.data_version()}.{h.hexdigest()[:10]}"


def _service_key(v):
    """مفتاح خدمةٍ (لا المفتاح العام)؟ — لا يُكتب في النسخة أبداً."""
    v = str(v or "").strip().strip("\"'")
    if v.startswith("sb_secret_"):
        return True
    p = v.split(".")
    if len(p) != 3:
        return False
    try:
        body = json.loads(base64.urlsafe_b64decode(p[1] + "=" * 3))
        return body.get("role") not in (None, "anon", "authenticated")
    except Exception:
        return False


def _shared(tid):
    """[(المكان, المحتوى)] مما هو خارج مجلد الحساب ويخصّه وحده."""
    from services import tenant_db
    base = um._base()
    out = []

    def js(name):
        try:
            d = json.loads((base / "data" / name).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def dump(d):
        return json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8")
    users = {k: v for k, v in (js("auth_cache.json").get("users") or {})
             .items() if isinstance(v, dict)
             and (v.get("tenant_id") or "") == tid}
    if users:                            # يدخل بكلمة مروره ولو بلا إنترنت
        out.append(("data/auth_cache.json", dump({"users": users})))
    t = js("tenant.json")
    if t and (t.get("tenant_id") or "") in ("", tid):
        out.append(("data/tenant.json", dump(
            {k: ("" if _service_key(v) else v) for k, v in t.items()})))
    if tid:
        out.append((tenant_db.LINK_TENANT_FILE, tid.encode("utf-8")))
    try:
        alone = len(tenant_db.list_tenant_dbs(str(base))) <= 1
    except Exception:
        alone = False
    if alone:                            # جهازٌ لحسابٍ واحد: شعاره وترتيبه
        found = []
        if tid:
            found += [(base / "data").glob("*.json")]
        found += [(base / "branding").glob("*"),
                  (base / "assets").glob("letterhead.*")]
        for g in found:
            try:
                for p in sorted(g):
                    if p.is_file() and not _is_secret(p.name) \
                            and p.stat().st_size <= SMALL:
                        out.append((p.relative_to(base).as_posix(),
                                    p.read_bytes()))
            except OSError:
                continue
    try:                                 # شكل الواجهة الذي اختاره
        out.append(("ui_kit.json", (base / "ui_kit.json").read_bytes()))
    except OSError:
        pass
    return out


def _settings():
    """إعدادات الاتصال العامة — كالتي توضع على الفلاشة، بلا مفتاح خدمة."""
    out = []
    try:
        import app_config
        udir = Path(str(app_config.USER_DIR))
    except Exception:
        return out
    for name in um.SETTINGS_FILES:
        try:
            p = udir / name
            if name == um.SETTINGS_FILES[0] and not p.is_file():
                data = um.public_settings()      # 5.12.126
                if data:
                    out.append((name, data))
                continue
            if not p.is_file() or p.stat().st_size > SMALL:
                continue
            if name.endswith(".env"):
                txt = um._env_filtered(p).decode("utf-8")
                txt = "\n".join(
                    ln for ln in txt.splitlines()
                    if not _service_key(ln.split("=", 1)[-1])) + "\n"
                out.append((name, txt.encode("utf-8")))
            else:
                out.append((name, p.read_bytes()))
        except OSError:
            continue
    return out


def _linked_zatca(root):
    """الجهاز مربوطٌ بالهيئة (إنتاج)؟ — يُقال بعد الاستعادة: اربطه من جديد."""
    try:
        return (root / "fatoora" / "egs_production.json").is_file()
    except OSError:
        return False


# ══════════════════════════ تجهيز النسخة ══════════════════════════

def _company():
    try:
        from services import models_web
        return models_web._company().strip()
    except Exception:
        return ""


def tag(tid=None):
    """علامة الحساب على الجوال — لا هويته نفسها."""
    if tid is None:
        tid = _where()[2]
    return hashlib.sha1(f"bk|{tid}".encode("utf-8")).hexdigest()[:12]


def _facts(paths):
    from services import usb_restore as ur
    n, last = 0, ""
    for p in paths:
        con = sqlite3.connect(str(p))
        try:
            a, b = ur._facts(con)
        except sqlite3.Error:
            a, b = 0, ""
        finally:
            con.close()
        n += a
        last = max(last, b or "")
    return n, last


def build():
    """نسخةٌ كاملة الآن: {id, at, size, crc, h, n, last, data…}.

    كل قاعدةٍ تُؤخذ لقطةً متّسقة والبرنامج يعمل ثم تُفحص — وقاعدةٌ تالفة توقف
    التجهيز، فلا تحلّ نسخةٌ تالفة محل نسخةٍ سليمة على الجوال."""
    root, rel, tid = _where()
    v, st = version(), _stamp(root)
    began = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="treesoft_link_"))
    try:
        snaps = []
        for i, (r, p) in enumerate(_databases(root)):
            dst = tmp / f"{i}.db"
            um.snapshot_db(p, dst)
            snaps.append((rel + r, dst))
        if not snaps:
            raise um.MirrorError("لا توجد قاعدة بيانات بعد")
        n, last = _facts([d for _r, d in snaps])
        body = hashlib.sha1()            # محتوى الحسابات وحده: «هل تغيّر شيء؟»
        buf = io.BytesIO()
        when = datetime.fromtimestamp(began)
        zt = when.timetuple()[:6]
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED,
                             compresslevel=6) as z:
            def put(name, data, mark=True):
                inf = zipfile.ZipInfo(name, zt)
                inf.compress_type = zipfile.ZIP_DEFLATED
                inf.external_attr = 0o600 << 16
                z.writestr(inf, data)
                if mark:
                    body.update(name.encode("utf-8"))
                    body.update(hashlib.sha1(data).digest())
            put(README, ("\ufeff" + README_TEXT).encode("utf-8"), False)
            seen = set()
            for r, d in snaps:
                put(DATA + r, d.read_bytes())
                seen.add(r.lower())
            for r, p in _small_files(root):
                if (rel + r).lower() in seen:
                    continue
                try:
                    data = _read_small(p)
                except OSError:
                    continue
                put(DATA + rel + r, data)
                seen.add((rel + r).lower())
            for r, data in _shared(tid):
                if r.lower() not in seen:
                    put(DATA + r, data)
                    seen.add(r.lower())
            for name, data in _settings():
                put(TOP + "Settings/" + name, data)
            pc, ver = um.device_name(), um._app_version()
            put(TOP + um.MARKER, json.dumps(
                {"from_link": True, "factory": _company(), "pc": pc,
                 "made": when.isoformat(timespec="seconds"),
                 "relink": _linked_zatca(root)},
                ensure_ascii=False).encode("utf-8"), False)
            put(TOP + um.STATE_NAME, json.dumps(
                {"last_ok": began, "upto": began, "version": ver, "pc": pc,
                 "dbs": {r: {} for r, _d in snaps}},
                ensure_ascii=False).encode("utf-8"), False)
        data = buf.getvalue()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return {"id": f"{int(began)}{os.urandom(3).hex()}", "at": int(began),
            "ats": when.strftime("%Y-%m-%d %H:%M"), "v": v, "st": st, "size": len(data),
            "crc": zlib.crc32(data) & 0xFFFFFFFF, "ps": PART,
            "h": body.hexdigest()[:24], "n": n, "last": last, "ver": ver,
            "t": tag(tid), "co": _company(), "data": data,
            "used": time.monotonic()}


def _forget():
    """نسخةٌ لم يطلبها أحدٌ منذ عشر دقائق لا تبقى في ذاكرة الجهاز."""
    now = time.monotonic()
    with _LOCK:
        for k in [k for k, p in _PKG.items() if now - p["used"] > IDLE]:
            _PKG.pop(k, None)
        left = bool(_PKG)
        _DROP[0] = None
    if left:
        _later()


def _later():
    with _LOCK:
        if _DROP[0] is None:
            t = threading.Timer(IDLE / 2, _forget)
            t.daemon = True
            _DROP[0] = t
            t.start()


def _stamp(root):
    """حال ملفات القواعد نفسها — تتغيّر مع كل كتابةٍ ولو لم تُعدّ «بيانات»
    (تفضيلات العرض)."""
    return [um._db_sig(p) for _r, p in _databases(root)]


def package(exact=False):
    """النسخة الحالية — المجهَّزة إن لم يتغيّر بعدها شيء، وإلا جديدة.

    `exact`: طلبها الآن بيده: ولا يفوتها حتى تفضيلُ عرضٍ تغيّر وحده."""
    root = _where()[0]
    key = str(root)
    with _LOCK:
        p = _PKG.get(key)
        if p is None or p["v"] != version() or (
                exact and p["st"] != _stamp(root)):
            p = _PKG[key] = build()
        p["used"] = time.monotonic()
    _later()
    return p


def _part(pid, i):
    with _LOCK:
        for p in _PKG.values():
            if hmac.compare_digest(p["id"], str(pid)):
                p["used"] = time.monotonic()
                return p["data"][i * PART:(i + 1) * PART]
    return None


# ══════════════════════════ الصور ══════════════════════════

_PH = {}                                 # مجلّد الحساب ← (متى, القائمة)


def photos(now=False):
    """[(المكان داخل مجلد الحساب, بصمته)] — صور الدليل وصور الفواتير.

    `now`: صورةٌ أضيفت قبل لحظةٍ تدخل ما يُنزَّل الآن."""
    from models.models_catalog import IMAGE_EXTS, file_stamp
    root = _where()[0]
    hit = _PH.get(str(root))
    if hit and not now and time.monotonic() - hit[0] < 20:
        return hit[1]
    out = []
    for d in PHOTO_SUBS:
        got = []
        try:
            with os.scandir(root / d) as it:
                for e in it:
                    if e.is_file() and os.path.splitext(e.name)[1].lower() \
                            in IMAGE_EXTS:
                        s = e.stat()
                        got.append((f"{d}/{e.name}",
                                    f"{s.st_size}-{s.st_mtime_ns // 1000000}",
                                    file_stamp(s)))
        except OSError:
            continue
        if d.startswith("model_images"):
            # 5.12.124: بقي للموديل ملفان بامتدادين؟ يُعرض الأحدث — فهو وحده
            # يدخل النسخة، وإلا ظهرت القديمة بعد الاستعادة (تتساوى أوقاتهما)
            new = {}
            for r, s, t in sorted(got, key=lambda x: x[2]):
                new[os.path.splitext(r)[0].casefold()] = (r, s, t)
            got = list(new.values())
        out += sorted((r, s) for r, s, _t in got)
    _PH[str(root)] = (time.monotonic(), out)
    return out


def _photos_sig(ph):
    return hashlib.sha1(json.dumps(ph).encode("utf-8")).hexdigest()[:16]


def _shrink(path, keep_name):
    """(المحتوى, الامتداد) لصورةٍ كبيرة: بعرض 1600 وبشفافيتها إن كانت لها.

    `keep_name`: صورة سطر فاتورة — اسمها في الدفتر فلا يتغيّر امتدادها."""
    ext = path.suffix.lower()
    try:
        from PyQt5.QtCore import QBuffer, QByteArray, Qt
        from PyQt5.QtGui import QImageReader
        rd = QImageReader(str(path))
        rd.setAutoTransform(True)
        rd.setDecideFormatFromContent(True)
        img = rd.read()
        if img.isNull():
            return None
        if max(img.width(), img.height()) > PHOTO_W:
            img = img.scaled(PHOTO_W, PHOTO_W, Qt.KeepAspectRatio,
                             Qt.SmoothTransformation)
        if keep_name:
            tries = [("JPEG", ext)] if ext in (".jpg", ".jpeg") else (
                [("PNG", ext)] if ext == ".png" else [])
        elif img.hasAlphaChannel():
            tries = [("WEBP", ".webp"), ("PNG", ".png")]
        else:
            tries = [("JPEG", ".jpg")]
        for fmt, e in tries:
            ba = QByteArray()
            b = QBuffer(ba)
            b.open(QBuffer.WriteOnly)
            good = img.save(b, fmt, 88 if fmt != "PNG" else -1)
            b.close()
            if good and len(ba) > 0:
                return bytes(ba), e
    except Exception:                            # noqa: BLE001
        pass
    return None


def photo(rel):
    """(اسمها في النسخة, محتواها) — أو None. من القائمة وحدها لا غيرها."""
    if rel not in {r for r, _s in photos()}:
        return None
    root = _where()[0]
    p = root / rel
    try:
        size = p.stat().st_size
        if size > PHOTO_RAW:
            got = _shrink(p, rel.startswith("invoice_photos/"))
            if got and len(got[0]) < size:
                return str(Path(rel).with_suffix(got[1]).as_posix()), got[0]
        return rel, p.read_bytes()
    except OSError:
        return None


# ══════════════════════════ من يُسمح له ══════════════════════════

def _sign(csrf, h):
    return hmac.new(str(csrf).encode("utf-8"), f"bk|{h}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:40]


def _pin_hash(conn):
    from services import manager_web as mweb
    return mweb._get(conn, mweb.K_OPS_PIN, "").strip()


def _locked(conn):
    from services import manager_web as mweb
    return mweb.panel_locked(conn, "backup")


def _cookie_value(conn, csrf):
    return _sign(csrf, _pin_hash(conn) if _locked(conn) else "")


def enrolled(conn, headers, csrf):
    """جوالٌ فتح اللوحة من قبل (وإن قُفلت: برمزها الحالي)."""
    from services import models_web
    got = models_web._cookies(headers).get(COOKIE, "")
    if not got:
        return False
    ok = [_cookie_value(conn, csrf)]
    if not _locked(conn):                # فُتحت برمزها قبل 5.12.127
        ok.append(_sign(csrf, _pin_hash(conn)))
    return any([hmac.compare_digest(got, v) for v in ok])


def may_open(conn, headers, csrf):
    from services import manager_web as mweb
    return enrolled(conn, headers, csrf) or mweb.panel_open(
        conn, "backup", headers, csrf)


# ══════════════════════════ الطلبات ══════════════════════════

_HDR = {"Cache-Control": "no-store", "X-MW-Offline": "no"}


def _json(d, code=200):
    from services import models_web
    return models_web._resp(code, json.dumps(d, ensure_ascii=False),
                            "application/json", _HDR)


def _every(size):
    """أقلّ مدّةٍ بين نسختين: ثلاث دقائق، وأطول كلما كبرت البيانات — رفقاً
    بالجهاز وبباقة الجوال."""
    return int(max(180, min(1800, size / 1048576 * 60)))


def _soon(size):
    """هدأ العمل على الجهاز؟ تُؤخذ النسخة بعد هذه المدّة من سابقتها لا أكثر —
    فآخر ما سُجّل يصل الجوال بدقيقة (5.12.123)."""
    return int(max(60, min(600, size / 1048576 * 20)))


def _guess(root):
    p = _PKG.get(str(root))
    if p:
        return p["size"]
    n = 0
    for _r, d in _databases(root):
        try:
            n += d.stat().st_size
        except OSError:
            pass
    return n // 5


def api(rest, query, headers, csrf):
    """`/backup/<info|new|part|photos|photo>` — للجوال الذي فتح اللوحة."""
    from database.database import db
    from services import models_web
    with db(readonly=True) as conn:
        if not enrolled(conn, headers, csrf):
            return _json({"ok": False, "why": "lock"}, 403)
    what = rest[0] if rest else ""
    try:
        if what == "info":
            ph = photos(now=query.get("f") == "1")
            size = _guess(_where()[0])
            return _json({"ok": True, "v": version(),
                          "ats": datetime.now().strftime("%Y-%m-%d %H:%M"),
                          "t": tag(), "co": _company(),
                          "every": _every(size), "soon": _soon(size),
                          "ph": {"n": len(ph), "s": _photos_sig(ph)}})
        if what == "new":
            p = package(exact=query.get("f") == "1")
            return _json({"ok": True, **{k: v for k, v in p.items()
                                         if k not in ("data", "used", "st")}})
        if what == "part":
            i = str(query.get("i") or "")
            b = _part(query.get("id") or "", int(i)) if i.isdigit() else None
            if b is None:
                return _json({"ok": False, "why": "gone"}, 410)
            return models_web._resp(200, b, "application/octet-stream", _HDR)
        if what == "photos":
            ph = photos()
            rel = _where()[1]
            return _json({"ok": True, "s": _photos_sig(ph), "t": tag(),
                          "p": DATA + rel, "l": ph})
        if what == "photo":
            got = photo(str(query.get("n") or ""))
            if got is None:
                return _json({"ok": False, "why": "gone"}, 404)
            from urllib.parse import quote
            return models_web._resp(200, got[1], "application/octet-stream",
                                    {**_HDR, "X-BK-Name": quote(got[0])})
    except (um.MirrorError, sqlite3.Error) as e:
        return _json({"ok": False, "why": "db", "error": str(e)[:300]}, 503)
    except OSError as e:
        return _json({"ok": False, "why": "disk", "error": str(e)[:300]}, 503)
    return _json({"ok": False, "why": "none"}, 404)
