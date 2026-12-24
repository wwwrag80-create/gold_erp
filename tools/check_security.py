# -*- coding: utf-8 -*-
"""حماية النظام المنشور على أجهزة كثيرة — ما يجب ألا ينكسر أبداً (5.12.97).

    python3 tools/check_security.py

* الحسابات المحلية التي تأتي مع كل تثبيت (admin · sales) لا تفتح جهاز عميلٍ
  دخل عليه حسابه — لا بالإنترنت ولا بدونه.
* لا سرّ في الملفات المتتبَّعة: لا مفتاح خدمة ولا مفتاح توقيع ولا رمز.
* التحديث: https وحده، ومن العنوان المعتمد وحده، وبصمته تُطابَق إلزاماً.
* ملف العميل المختوم لا يحمل إلا الرابط والمفتاح العام.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="sec_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in [k for k in os.environ if k.upper().startswith("SUPABASE_")]:
    os.environ.pop(k)
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from services import cloud_auth as ca  # noqa: E402
from services import update_channel as uc  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


print("── 1) الحسابات الافتراضية")
STORE = {"users": {}}
ca._cache_read = lambda: STORE
ca.LOGIN_RETRY_WAIT = 0


def offline(*_a, **_k):
    raise OSError("offline")


def nobody(*_a, **_k):
    return []


def enter(u, p):
    try:
        return ca.login(u, p)["role"]
    except Exception as e:                       # noqa: BLE001
        return f"رُفض: {str(e).splitlines()[0]}"


ca._rpc = offline
check("جهازٌ جديد لم يُربط بعد: admin يفتحه ليُجهَّز",
      enter("admin", "admin") == ca.ROLE_SUPER, enter("admin", "admin"))
STORE["users"]["factory1"] = {"password_hash": "00$00", "tenant_id": "F-1",
                              "is_active": True}
for nm, rpc in (("بلا إنترنت", offline), ("بالإنترنت", nobody)):
    ca._rpc = rpc
    for u in ("admin", "sales", "Admin", "SALES", " sales "):
        r = enter(u, u.strip().lower())
        check(f"جهاز عميلٍ دخل عليه حسابه ({nm}): «{u}» لا يفتحه",
              r.startswith("رُفض"), r)

print("── 2) لا أسرار في ملفات المشروع")
pat = re.compile(
    r"sb_secret_(?!x{4}|TOPSECRET)[A-Za-z0-9_-]{12,}"
    r"|eyJ[A-Za-z0-9_-]{30,}\.[A-Za-z0-9_-]{30,}"
    r"|-----BEGIN (?:EC |RSA |ENCRYPTED )?PRIVATE KEY-----\s*[A-Za-z0-9+/]{20}"
    r"|gh[ps]_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_-]{32,}")
found = []
try:
    files = subprocess.run(["git", "ls-files"], capture_output=True,
                           text=True, encoding="utf-8", timeout=30
                           ).stdout.splitlines()
except Exception:                                # noqa: BLE001
    files = []
for f in files:
    p = ROOT / f
    if not p.is_file() or p.stat().st_size > 3_000_000:
        continue
    if pat.search(p.read_text(encoding="utf-8", errors="ignore")):
        found.append(f)
check(f"{len(files)} ملفاً بلا مفتاحٍ ولا رمز", files and not found, found[:5])
bad = [f for f in files if re.search(
    r"(^|/)\.env$|\.(pem|key|pfx|p12|jks|keystore|db)$", f)]
check("ولا ملف مفاتيح ولا قاعدة بيانات", not bad, bad)

print("── 3) التحديث لا يأتي إلا من مكانه")
uc._base_url = lambda: "https://real.example"
for nm, u in (("بلا تشفير", "http://real.example/x.jup"),
              ("من عنوانٍ آخر", "https://evil.example/x.jup"),
              ("عنوانٌ يشبهه", "https://real.example.evil.example/x.jup"),
              ("عنوانٌ مموَّه", "https://real.example@evil.example/x.jup")):
    try:
        uc.download(u, "0" * 64)
        r = "نُزِّل"
    except ValueError as e:
        r = str(e)
    except Exception as e:                       # noqa: BLE001
        r = f"حاول الاتصال: {type(e).__name__}"
    check(f"رابطٌ {nm}: يُرفض قبل الاتصال",
          "الرابط" in r, r)
try:
    uc.download("https://real.example/x.jup", "")
    r = "نُزِّل"
except ValueError as e:
    r = str(e)
check("وحزمةٌ بلا بصمة: مرفوضة", "بصمة" in r, r)

print("── 4) ملف التثبيت الذي يصل العميل")
from services import customer_setup as cs  # noqa: E402

base = pathlib.Path(tempfile.mkdtemp()) / "s.exe"
base.write_bytes(b"MZ" + b"\0" * 5000)
out = base.with_name("c.exe")
cs.stamp(str(base), str(out), "https://a.example", "sb_publishable_AAA",
         "https://a.example")
tail = out.read_bytes()[5000:]
check("فيه الرابط والمفتاح العام وحدهما",
      b"sb_publishable_AAA" in tail and b"SERVICE" not in tail
      and b"secret" not in tail.lower(), tail[:200])
try:
    cs.stamp(str(base), str(out), "https://a.example", "sb_secret_AAAAAAAA",
             "https://a.example")
    r = "قُبل"
except Exception as e:                           # noqa: BLE001
    r = str(e) or type(e).__name__
check("ومفتاح الخدمة يُرفض لو أُدخل مكانه", r != "قُبل", r)

print(f"\nالنتيجة: {len(OK)} ناجحة · {len(BAD)} فاشلة")
sys.exit(1 if BAD else 0)
