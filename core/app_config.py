# -*- coding: utf-8 -*-
"""قارئ الإعدادات المركزي (.env / config.ini).

ترتيب الأولوية: متغيّرات البيئة ← ملف `.env` ← ملف `config.ini` ←
القيم الافتراضية. فيمكن لكل مصنع تخصيص اتصاله دون تعديل الكود.
"""
import configparser
import json
import os
import sys
from pathlib import Path


def _app_dir():
    """مجلد الإعدادات الدائم — نفس مجلد بيانات النظام.

    في نسخة الملف الواحد يكون مجلد التنفيذ مؤقتاً، فتُقرأ الإعدادات
    وتُكتب في المجلد الدائم مع قاعدة البيانات.
    """
    try:
        import config as _cfg
        return Path(_cfg.BASE_DIR)
    except Exception:
        if getattr(sys, "frozen", False):
            return Path(sys.executable).resolve().parent
        return Path(__file__).resolve().parent


def _bundle_dir():
    """مجلد الحزمة — لقراءة .env المرفق مع النسخة المُسلَّمة."""
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        return Path(mei)
    # هذا الملف داخل core/، فجذر المشروع أعلاه
    return Path(__file__).resolve().parent.parent


def _user_dir():
    """مجلد بيانات المستخدم القابل للكتابة دائماً.

    عند التثبيت في Program Files يكون مجلد التطبيق للقراءة فقط، فتُحفظ
    إعدادات المصنع هنا: %APPDATA%/JadeiteERP (أو ~/.jadeite_erp).
    """
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
        d = base / "JadeiteERP"
    else:
        d = Path.home() / ".jadeite_erp"
    d.mkdir(parents=True, exist_ok=True)
    return d


BASE_DIR = _app_dir()
USER_DIR = _user_dir()

# الأولوية: ملف المستخدم (قابل للكتابة) ثم ملف بجانب التطبيق
BUNDLE_DIR = _bundle_dir()

# الأولوية: ملف دائم عند المستخدم ← بجانب التطبيق ← المرفق في الحزمة
if (BASE_DIR / ".env").exists():
    ENV_FILE = BASE_DIR / ".env"
elif (USER_DIR / ".env").exists():
    ENV_FILE = USER_DIR / ".env"
else:
    ENV_FILE = BUNDLE_DIR / ".env"
INI_FILE = ((BASE_DIR / "config.ini")
            if (BASE_DIR / "config.ini").exists()
            else (BUNDLE_DIR / "config.ini"))

_cache = None


def _load_env_file():
    data = {}
    if not ENV_FILE.exists():
        return data
    for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        data[_normalize_key(k)] = v.strip().strip('"').strip("'")
    return data


def _load_ini():
    data = {}
    if not INI_FILE.exists():
        return data
    cp = configparser.ConfigParser()
    try:
        cp.read(INI_FILE, encoding="utf-8")
        for section in cp.sections():
            for k, v in cp.items(section):
                data[_normalize_key(f"{section}_{k}")] = v
                data[_normalize_key(k)] = v
    except Exception:
        pass
    return data


# أخطاء إملائية شائعة تُصحَّح تلقائياً عند القراءة، فلا يتعطّل
# النظام بسبب حرف ناقص في اسم المفتاح.
_ALIASES = {
    "SUPABASE": "SUPABASE",      # SUP_BASE بلا حرف A
    "SUPPABASE": "SUPABASE",
    "SUPBASE": "SUPABASE",
    "SUPERBASE": "SUPABASE",
}


def _safe():
    """كتابةٌ تصمد لانقطاع الكهرباء — يُستورد عند الحاجة وحدها."""
    from core import safefile
    return safefile


def _perm(p):
    try:
        return None if os.name == "nt" else (os.stat(p).st_mode & 0o777)
    except OSError:
        return None


def _normalize_key(k):
    """يوحّد اسم المفتاح: أحرف كبيرة، بلا مسافات، مع تصحيح الإملاء."""
    k = (k or "").strip().upper().replace(" ", "").replace("-", "_")
    for wrong, right in _ALIASES.items():
        if k.startswith(wrong + "_"):
            return right + k[len(wrong):]
    return k


# 5.11.1: نسخةٌ احتياطية من **الرابط والمفتاح العام فقط** في مجلد المستخدم —
# تُكتب بعد دخولٍ ناجح من نسخةٍ تحملهما، فتجدهما نسخة المجلد المبنية بلا
# إعدادات. أدنى أولوية: لا تغلب أي إعدادٍ قائم أبداً، ولا تحمل مفتاح الخدمة.
SEED_NAME = "cloud_public.env"
_SEED_KEYS = ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "SUPABASE_ANON_KEY")


def _load_seed():
    data = {}
    p = USER_DIR / SEED_NAME
    try:
        if not p.exists():
            return data
        for line in _safe().read_text(p, None).splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = _normalize_key(k)
            if k in _SEED_KEYS:
                data[k] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return data


def public_text(url, key):
    """نصّ `cloud_public.env`: الرابط والمفتاح العام وحدهما."""
    return ("# نسخة احتياطية: رابط السحابة والمفتاح العام فقط (لا مفاتيح خدمة)\n"
            f"SUPABASE_URL={url}\nSUPABASE_PUBLISHABLE_KEY={key}\n")


def _secret(key):
    """مفتاح خدمةٍ لا مفتاحٌ عام؟ (والشكّ منعٌ: لا يُنسخ إلى أي مكان)"""
    try:
        from services.customer_setup import is_secret_key
        return bool(is_secret_key(key))
    except Exception:
        return True


def public_from(*paths):
    """(الرابط، المفتاح العام) من أول ملفٍ يحملهما كاملين — أو ("", "").

    5.12.126: الجهاز الجديد يُثبَّت من الملف العام بلا إعداداتٍ، وقد لا يكون
    في النسخة `cloud_public.env`؛ والرابط مكتوبٌ فيها في موضعٍ آخر: ملف
    `.env` القديم، أو `tenant.json`. يُقرآن منه وحدهما، ولا يُؤخذ مفتاح خدمة."""
    for p in paths:
        try:
            p = Path(p)
            if not p.is_file() or p.stat().st_size > 262144:
                continue
            txt = p.read_text(encoding="utf-8-sig", errors="replace")
            if p.suffix.lower() == ".json":
                d = json.loads(txt)
                url, keys = d.get("cloud_url"), [d.get("cloud_key")]
            else:
                d = {}
                for line in txt.splitlines():
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        d[_normalize_key(k)] = v.strip().strip('"').strip("'")
                url = d.get("SUPABASE_URL")
                keys = [d.get("SUPABASE_PUBLISHABLE_KEY"),
                        d.get("SUPABASE_ANON_KEY")]
            url = clean_url(str(url or ""))
            for key in keys:
                key = str(key or "").strip()
                if url and key and not any(c in url + key for c in "\r\n\0 ") \
                        and not _secret(key):
                    return url, key
        except Exception:
            continue
    return "", ""


def data_files(base):
    """أين قد يكون الرابط داخل مجلد بيانات البرنامج."""
    base = Path(base)
    return [base / ".env", base / "data" / ".env",
            base / "data" / "tenant.json"]


def known_public_cloud():
    """الرابط والمفتاح العام كما يعرفهما هذا الجهاز الآن — من إعداداته، وإلا
    من بياناته. ("", "") إن لم يعرفهما."""
    url, key = supabase_url(), supabase_key()
    if url and key:
        return ("", "") if _secret(key) else (url, key)
    try:
        import config
        return public_from(*data_files(config.BASE_DIR))
    except Exception:
        return "", ""


def adopt_from_data():
    """جهازٌ لا يعرف السحابة وبياناته تعرفها (بعد استعادة): يُكتب الإعداد في
    مجلد المستخدم فيعمل فوراً. لا يغلب إعداداً قائماً. True إن كُتب."""
    if supabase_url() and supabase_key():
        return False
    url, key = known_public_cloud()
    if not (url and key):
        return False
    try:
        USER_DIR.mkdir(parents=True, exist_ok=True)
        _safe().write_text(USER_DIR / SEED_NAME, public_text(url, key),
                           keep=True)
    except Exception:
        return False
    reload()
    return True


def persist_public_cloud():
    """يحفظ رابط السحابة ومفتاحها **العام** في مجلد المستخدم (احتياطاً) —
    لتعمل نسخة المجلد على الجهاز نفسه. يعيد True إن كُتب أو تغيّر."""
    url, key = supabase_url(), supabase_key()
    if not (url and key):
        return False
    want = public_text(url, key)
    p = USER_DIR / SEED_NAME
    try:
        if p.exists() and p.read_text(encoding="utf-8") == want:
            return False
        _safe().write_text(p, want, keep=True)
        return True
    except Exception:
        return False


def clean_url(u):
    """رابط المشروع منظّفاً: https:// · بلا / في آخره ولا /rest/v1."""
    u = (u or "").strip().rstrip("/")
    for tail in ("/rest/v1", "/rest", "/auth/v1"):
        if u.endswith(tail):
            u = u[: -len(tail)]
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u.rstrip("/")


def save_public_cloud(url, key):
    """5.12.101: يحفظ رابط المشروع ومفتاحه **العام** كما أدخلهما المدير في
    البرنامج — في النسخة الاحتياطية بمجلد المستخدم (كختم ملف التثبيت)، لا في
    .env ولا مع مفتاح خدمة. يعيد مسار الملف."""
    url, key = clean_url(url), str(key or "").strip()
    if not (url.startswith("https://") and key) or any(
            c in url + key for c in "\r\n\0 "):
        raise ValueError("الرابط أو المفتاح غير صحيح")
    p = USER_DIR / SEED_NAME
    _safe().write_text(p, public_text(url, key), keep=True)
    reload()
    return str(p)


def _all():
    global _cache
    if _cache is None:
        merged = {}
        merged.update(_load_seed())
        # 5.12.126: سطرٌ فارغ في .env («SUPABASE_URL=») ليس إعداداً — كان
        # يمحو الرابط المحفوظ في مجلد المستخدم فيُرفض الدخول
        for part in (_load_ini(), _load_env_file()):
            merged.update({k: v for k, v in part.items()
                           if v or not merged.get(k)})
        merged.update({_normalize_key(k): v for k, v in os.environ.items()
                       if _normalize_key(k).startswith(
                           ("SUPABASE_", "JADEITE_"))})
        _cache = merged
    return _cache


def get(key, default=""):
    return _all().get(key, default)


def reload():
    global _cache
    _cache = None
    return _all()


def env_write_target():
    """أين تُكتب الإعدادات: بجانب التطبيق إن أمكن، وإلا مجلد المستخدم."""
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        probe = BASE_DIR / ".write_test"
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return BASE_DIR / ".env"
    except Exception:
        return USER_DIR / ".env"


def write_env(**kw):
    """يحفظ القيم في ملف .env (يُنشأ إن لم يوجد)."""
    global ENV_FILE
    current = _load_env_file()
    current.update({k: str(v) for k, v in kw.items()})
    lines = ["# إعدادات الاتصال السحابي — نظام جاديت",
             "# لا تشارك هذا الملف علناً إن حوى مفاتيح خدمية.", ""]
    lines += [f"{k}={v}" for k, v in sorted(current.items())]
    target = env_write_target()
    target.parent.mkdir(parents=True, exist_ok=True)
    _safe().write_text(target, "\n".join(lines) + "\n", mode=_perm(target))
    ENV_FILE = target
    reload()
    return str(target)


# ══════════════════════════════════════════════════════════════════
# القيم السحابية المعتمدة
# ══════════════════════════════════════════════════════════════════

def supabase_url():
    """رابط المشروع منظّفاً من أي مسار زائد مثل /rest/v1."""
    return clean_url(get("SUPABASE_URL", "") or "")


def supabase_key():
    """المفتاح العام (publishable/anon) — يُستخدم في نسخ المصانع."""
    return get("SUPABASE_PUBLISHABLE_KEY") or get("SUPABASE_ANON_KEY", "")


# 5.12.35: مفتاح النشر الذي يلصقه المدير العام في برنامجه (زرّ «📤 نشر») —
# في ملفٍ مستقلّ بمجلد المستخدم، لا في .env: كتابة .env تنسخ إعدادات السحابة
# كلها بجوار البرنامج فتغلب إعدادات أي نسخةٍ مبنية بعدها
PUBLISH_KEY_FILE = USER_DIR / "publish.key"


def _publish_file():
    """{url, key} من ملف النشر على هذا الجهاز — أو {}."""
    try:
        p = Path(str(PUBLISH_KEY_FILE))
        if not p.exists():
            return {}
        raw = p.read_text(encoding="utf-8").strip()
        if raw.startswith("{"):
            import json
            d = json.loads(raw)
            return {"url": str(d.get("url") or "").strip(),
                    "key": str(d.get("key") or "").strip()}
        return {"url": "", "key": raw}            # 5.12.35: المفتاح وحده
    except Exception:
        return {}


def supabase_service_key():
    """مفتاح الخدمة — **لنسخة المدير الأعلى فقط** ولا يُوزَّع للمصانع."""
    return get("SUPABASE_SERVICE_KEY", "") or _publish_file().get("key", "")


def publish_url():
    """رابط مشروع Supabase للنشر: إعدادات السحابة، وإلا ما حفظه المدير مع
    مفتاح النشر (جهازٌ يدخل بالحساب المحلي بلا إعدادات سحابة)."""
    return supabase_url() or _publish_file().get("url", "").rstrip("/")


def save_publish_key(key, url=None):
    """يحفظ مفتاح النشر (ورابط المشروع) على هذا الجهاز وحده — و"" يمسحهما."""
    import json
    p = Path(str(PUBLISH_KEY_FILE))
    key = str(key or "").strip()
    if not key:
        try:
            p.unlink()
        except FileNotFoundError:
            pass
        return str(p)
    url = str(url if url is not None else _publish_file().get("url", "")
              ).strip().rstrip("/")
    p.parent.mkdir(parents=True, exist_ok=True)
    _safe().write_text(p, json.dumps({"url": url, "key": key}), mode=0o600)
    try:
        os.chmod(str(p), 0o600)
    except Exception:
        pass
    return str(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    _safe().write_text(p, key + "\n", mode=0o600)
    try:
        os.chmod(str(p), 0o600)
    except Exception:
        pass
    return str(p)
