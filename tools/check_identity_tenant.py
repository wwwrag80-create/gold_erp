"""هوية المصنع تصل لحسابه هو — لا لحساب المدير (5.12.66).

    python3 tools/check_identity_tenant.py

الحالة التي بلّغ عنها صاحب النظام: من «الحسابات وإيقاف المصانع» صمّم هويةً
لمصنعٍ (اسم وشعار) فلم تظهر في حساب المصنع وظهرت في حساب المدير، ولمّا
أزالها من حسابه عادت بعد التحديث. السبب: ملف المدير كان يُطبَّق عند الدخول
**قبل** فتح قاعدة الحساب — فيُكتب في قاعدة من دخل قبله على الجهاز (أو
القاعدة المشتركة)، ويُحمَّل منها عند الإقلاع.

هنا مديرٌ ومصنعٌ على جهازٍ واحد بقواعدهما الحقيقية (`tenants/<المصنع>`)،
والخادم مُحاكى.
"""
import hashlib
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="ident_tenant_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_DATA_DIR"] = T
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import config  # noqa: E402
import main  # noqa: E402

STEPS = main.prepare_steps()
for _l, f in STEPS:
    f()
from database.database import db  # noqa: E402
from services import (account_profile as ap, branding, cloud_auth,  # noqa: E402
                      login_flow, storage, tenant, tenant_db)
from services.auth import ITER  # noqa: E402

storage.start_backup_worker = lambda *a, **k: None
cloud_auth.CACHE = pathlib.Path(T) / "auth_cache.json"
cloud_auth.ADMIN_TOKEN_FILE = pathlib.Path(T) / "admin_token.json"
tenant.update = lambda **k: None
SALT = "22" * 16
PROOF = hashlib.pbkdf2_hmac("sha256", b"pw", bytes.fromhex(SALT), ITER).hex()
USERS = {"boss": ("F-BOSS", "super_admin"), "shop": ("F-SHOP", "factory")}
PROF = {}                                   # tenant → (ver, data)
STATE = {"shop_active": True, "shop_expires": None}


def fake_rpc(fn, payload, timeout=25):
    if fn == "rpc_version":
        return "3.2.0"
    if fn == "auth_salt":
        return SALT
    if fn == "auth_login2":
        u = payload["p_username"]
        if payload["p_proof"] != PROOF or u not in USERS:
            return []
        tid, role = USERS[u]
        return [{"username": u, "tenant_id": tid, "role": role,
                 "is_active": STATE["shop_active"] if u == "shop" else True,
                 "full_name": u,
                 "admin_token": "tok" if role == "super_admin" else None}]
    if fn == "auth_plan":
        return [{"plan_type": "factory", "screens": "",
                 "expires_at": STATE["shop_expires"],
                 "max_devices": 0, "devices_used": 1, "device_ok": True}]
    if fn == "auth_profile":
        tid = USERS[payload["p_username"]][0]
        ver, data = PROF.get(tid, (0, None))
        have = int(payload.get("p_have") or 0)
        return [{"ver": ver, "data": data if ver > have else None}]
    if fn == "admin_set_profile":
        ver = PROF.get(payload["p_tenant"], (0, None))[0] + 1
        PROF[payload["p_tenant"]] = (ver, payload["p_profile"])
        return ver
    raise ValueError(f"دالة غير متوقعة {fn}")


cloud_auth._rpc = fake_rpc


def sign_in(user):
    return login_flow.sign_in(user, "pw")


def ident_of(tid):
    """الهوية المحفوظة في قاعدة حسابٍ (لا ما في الذاكرة)."""
    tenant_db.pin_thread_tenant(tid)
    try:
        with db(readonly=True) as c:
            return (branding.load(c)["name"] if branding.is_custom(c)
                    else None)
    finally:
        tenant_db.unpin_thread_tenant()


def legacy_ident():
    import sqlite3
    p = pathlib.Path(T) / "data" / "gold_erp.db"
    if not p.exists():
        return None
    c = sqlite3.connect(str(p))
    try:
        r = c.execute("SELECT value FROM app_settings WHERE key=?",
                      (branding.KEY,)).fetchone()
    except Exception:
        r = None
    c.close()
    return json.loads(r[0]).get("name") if r and r[0] else None


LOGO = ("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGA"
        "hKmMIQAAAABJRU5ErkJggg==")
SHOP_ID = dict(branding.blank(), name="مصنع اللؤلؤ", logo_b64=LOGO,
               hide_logo=False)

print("── 1) المدير يدخل ويصمّم هويةً للمصنع من «الحسابات وإيقاف المصانع»")
sign_in("boss")
cloud_auth.save_admin_token("tok")
cloud_auth.set_profile("F-SHOP", ap.default_nodes(), SHOP_ID)
check("هوية المصنع لم تُكتب في قاعدة المدير ولا في الذاكرة",
      ident_of("F-BOSS") != "مصنع اللؤلؤ"
      and config.COMPANY_NAME != "مصنع اللؤلؤ", config.COMPANY_NAME)

print("── 2) المصنع يدخل على الجهاز نفسه")
tenant_db.clear_active_tenant()
sign_in("shop")
check("الهوية ظهرت في حساب المصنع (الاسم والشعار)",
      config.COMPANY_NAME == "مصنع اللؤلؤ" and config.LOGO_PATH,
      (config.COMPANY_NAME, config.LOGO_PATH))
check("ومحفوظة في قاعدة المصنع نفسه", ident_of("F-SHOP") == "مصنع اللؤلؤ",
      ident_of("F-SHOP"))
check("ولم تُكتب في قاعدة المدير ولا القاعدة المشتركة",
      ident_of("F-BOSS") != "مصنع اللؤلؤ"
      and legacy_ident() != "مصنع اللؤلؤ", (ident_of("F-BOSS"),
                                             legacy_ident()))
tenant_db.pin_thread_tenant("F-SHOP")
with db(readonly=True) as c:
    v_shop = ap.applied_ver(c)
tenant_db.unpin_thread_tenant()
check("ورقم الملف المطبَّق في قاعدة المصنع", v_shop == 1, v_shop)

print("── 3) المدير يدخل بعده: هويته هو، لا شعار المصنع")
sign_in("boss")
check("حساب المدير بلا هوية المصنع", config.COMPANY_NAME != "مصنع اللؤلؤ",
      config.COMPANY_NAME)
with db() as c:
    branding.save(c, dict(branding.blank(), name="جاديت"), "boss")
check("المدير يعتمد هويته «جاديت»", config.COMPANY_NAME == "جاديت")

print("── 4) تحديثٌ وإعادة تشغيل: لا يعود الشعار المصمَّم")
tenant_db.clear_active_tenant()
branding.apply(dict(branding.blank(), name="قيمة عابرة"), custom=False)
branding._write_mirror(dict(branding.blank(), name="جاديت"))
BRAND = [f for _l, f in STEPS if "هوية" in _l][0]
branding.apply_cached()           # كما يبدأ `main` قبل خطوات التجهيز
BRAND()
check("شاشة الدخول بهوية آخر من دخل (جاديت) لا بغيرها",
      config.COMPANY_NAME == "جاديت", config.COMPANY_NAME)
sign_in("boss")
check("وبعد دخول المدير: «جاديت» كما تركها", config.COMPANY_NAME == "جاديت",
      config.COMPANY_NAME)
sign_in("shop")
check("والمصنع بعده: هويته هو", config.COMPANY_NAME == "مصنع اللؤلؤ",
      config.COMPANY_NAME)
sign_in("boss")
check("والمدير ثانيةً: «جاديت» — الذاكرة تتبع الحساب الداخل",
      config.COMPANY_NAME == "جاديت", config.COMPANY_NAME)

print("── 5) بقايا الخطأ القديم في القاعدة المشتركة لا تظهر")
import sqlite3  # noqa: E402
_lp = pathlib.Path(T) / "data" / "gold_erp.db"
if True:
    _c = sqlite3.connect(str(_lp))
    _c.execute("CREATE TABLE IF NOT EXISTS app_settings(key TEXT PRIMARY KEY,"
               " value TEXT NOT NULL DEFAULT '', updated_by TEXT,"
               " updated_at TEXT)")
    _c.execute("INSERT OR REPLACE INTO app_settings(key, value) VALUES(?,?)",
               (branding.KEY, json.dumps(dict(SHOP_ID), ensure_ascii=False)))
    _c.commit()
    _c.close()
tenant_db.clear_active_tenant()
branding._write_mirror(None)
BRAND()
check("بلا نسخة مرآة: تُقرأ هوية آخر حسابٍ دخل من قاعدته — لا المشتركة",
      config.COMPANY_NAME == "جاديت", config.COMPANY_NAME)

print("── 6) المدير يحفظ ملفاً جديداً للمصنع: يصل في الدخول التالي")
cloud_auth.set_profile("F-SHOP", ap.default_nodes(),
                       dict(SHOP_ID, name="مصنع اللؤلؤ — الفرع"))
sign_in("shop")
check("الهوية الجديدة في حساب المصنع",
      config.COMPANY_NAME == "مصنع اللؤلؤ — الفرع", config.COMPANY_NAME)
check("وقاعدة المدير كما هي (جاديت)", ident_of("F-BOSS") == "جاديت",
      ident_of("F-BOSS"))

print("── 7) إعدادات المصنع في مجلّده: لوحة التحكم لا تنتقل لمصنعٍ آخر")
from ui.widgets import dashboard_config as dc  # noqa: E402
sign_in("shop")
dc.save_config({"order": [], "sizes": {}, "custom": [{"code": "1101"}],
                "combos": [], "hidden": [], "columns": 3})
shop_path = dc.config_path()
sign_in("boss")
check("لوحة المصنع محفوظة في مجلّده هو",
      "F-SHOP" in str(shop_path) and shop_path.exists(), shop_path)
check("والمدير لا يرى بطاقات المصنع المخصّصة",
      dc.load_config()["custom"] == [] and "F-BOSS" in str(dc.config_path()),
      dc.load_config())

print("── 8) إيقاف المصنع: لا دخول · ورابطه يتوقف بلا مسحٍ · ويعود بالتفعيل")
from services import licensing, models_web as mw  # noqa: E402
sign_in("shop")
with db() as c:
    TOK = mw.regenerate(c, "shop")
    mw.set_enabled(c, True, "shop")
r = mw.handle("GET", [TOK], {}, {}, b"")
check("رابط المصنع يعمل وهو نشط",
      r.get("code") != 403 and "X-MW-Blocked" not in (r.get("headers") or {}),
      r.get("code"))
STATE["shop_active"] = False
_e = ""
try:
    sign_in("shop")
except Exception as e:                          # noqa: BLE001
    _e = str(e)
check("المدير أوقفه: الدخول مرفوض برسالة", "موقوف" in _e, _e)
check("والإيقاف محفوظ على الجهاز فوراً (من محاولة الدخول نفسها)",
      licensing.tenant_blocked("F-SHOP") == "suspended")
r = mw.handle("GET", [TOK], {}, {}, b"")
check("رابطه من شاشة الدخول: «موقوف» بلا بيانات — ولا يمسح الجوال نسخته",
      r.get("code") == 403
      and (r.get("headers") or {}).get("X-MW-Blocked") == "suspended"
      and "X-MW-Gone" not in (r.get("headers") or {})
      and "موقوف" in r.get("body", ""), (r.get("code"), r.get("headers")))
check("ولا يمسّ مصنعاً آخر", licensing.tenant_blocked("F-BOSS") == "")
STATE["shop_active"] = True
sign_in("shop")
r = mw.handle("GET", [TOK], {}, {}, b"")
check("إعادة التفعيل: يدخل ويعود رابطه كما كان",
      licensing.tenant_blocked("F-SHOP") == "" and r.get("code") != 403,
      (licensing.tenant_blocked("F-SHOP"), r.get("code")))

print("── 9) انتهاء الاشتراك: لا دخول · والرابط يتوقف · ويعود بالتجديد")
STATE["shop_expires"] = "2020-01-01"
_e = ""
try:
    sign_in("shop")
except Exception as e:                          # noqa: BLE001
    _e = str(e)
licensing.forget_block_memo()
check("الاشتراك منتهٍ: الدخول مرفوض", bool(_e), _e)
check("والرابط يعرف الانتهاء", licensing.tenant_blocked("F-SHOP") == "expired")
r = mw.handle("GET", [TOK], {}, {}, b"")
check("صفحة «انتهى اشتراك المصنع»", r.get("code") == 403
      and "انتهى اشتراك" in r.get("body", ""), r.get("code"))
STATE["shop_expires"] = "2099-12-31"
sign_in("shop")
licensing.forget_block_memo()
check("التجديد: يعود كل شيء", licensing.tenant_blocked("F-SHOP") == "")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
