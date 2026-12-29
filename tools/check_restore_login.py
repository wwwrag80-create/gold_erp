# -*- coding: utf-8 -*-
"""جهازٌ جديد استُعيدت بياناته: الدخول لا يُرفض لأن رابط السحابة ناقص (5.12.126).

بلاغ العميل: ثبّت البرنامج من الملف العام على جهازٍ جديد (بلا إعداداتٍ
عمداً — الملف منشورٌ للجميع)، واستعاد بياناته، ثم رُفض الدخول: «إعدادات
السحابة غير مكتملة. افتح ملف .env». فبياناته كلها عنده ولا يصل إليها، وإصلاح
الإعدادات كان داخل البرنامج — خلف الدخول نفسه.

الفحص بأجهزةٍ مستقلة (`check_usb_restore.py --pc`) وتشغيلٍ حقيقي:
  1. الرابط يعود من أي موضعٍ في النسخة: Settings · ‎.env · tenant.json، ومن
     مجلد Data منسوخٍ وحده، ومن فلاشةٍ موصولة بعد استعادةٍ سابقة.
  2. ولو لم يوجد في أي مكان: يُفتح بالاسم وكلمة المرور نفسيهما من ذاكرة
     الجهاز — وكلمةُ مرورٍ خاطئة أو حسابٌ موقوف لا يدخلان.
  3. ولا مفتاح خدمةٍ يخرج إلى الفلاشة ولا يُؤخذ منها.
  4. وشاشة الدخول فيها «🔗 إعدادات السحابة» حين تلزم وحدها.

    python tools/check_restore_login.py
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
TOOL = str(ROOT / "tools" / "check_usb_restore.py")
T = pathlib.Path(tempfile.mkdtemp(prefix="restore_login_"))
URL, PUB = "https://127.0.0.1:9", "sb_publishable_TEST"
SECRET = "sb_secret_NEVER"
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:700]}]"), flush=True)
    return cond


def program(name, env_text=None):
    p = T / f"prog_{name}"
    (p / "_internal").mkdir(parents=True)
    (p / "gold_erp.exe").write_bytes(b"MZ" + b"\0" * 3000)
    if env_text:
        (p / ".env").write_text(env_text)
    return p


def run(name, usb, code, prog=None):
    """تشغيلٌ واحد للبرنامج على جهازٍ باسمه."""
    h = T / name
    base = h / "TreeSoft"
    base.mkdir(parents=True, exist_ok=True)
    e = {k: v for k, v in os.environ.items() if not k.startswith("SUPABASE")}
    e.update(JADEITE_DATA_DIR=str(base), APPDATA=str(h / "appdata"),
             HOME=str(h), LOCALAPPDATA=str(h / "local"), USERPROFILE=str(h),
             PYTHONUTF8="1", PC_NAME=name, PC_WAS="null",
             PC_PROG=str(prog or PROG), QT_QPA_PLATFORM="offscreen",
             PC_ROOTS=json.dumps([str(usb)] if usb else []))
    e.pop("GOLD_ERP_DATA_DIR", None)
    p = subprocess.run([sys.executable, TOOL, "--pc"], input=code, env=e,
                       capture_output=True, text=True, encoding="utf-8",
                       timeout=240)
    if "\n@@" not in p.stdout:
        return {"crash": p.stdout[-500:] + p.stderr[-1500:]}
    return json.loads(p.stdout.rsplit("\n@@", 1)[1])


PROG = program("plain")

OLD = '''
MODE, USBR = %r, %r
URL, PUB, SECRET = %r, %r, %r
import app_config
app_config.USER_DIR.mkdir(parents=True, exist_ok=True)
both = f"SUPABASE_URL={URL}\\nSUPABASE_PUBLISHABLE_KEY={PUB}\\n"
seed = app_config.USER_DIR / "cloud_public.env"
if MODE in ("seed", "blank"):
    seed.write_text(both)
if MODE == "blank":            # سطورٌ فارغة في .env: لا تمحو المحفوظ
    (BASE / ".env").write_text("SUPABASE_URL=\\nSUPABASE_PUBLISHABLE_KEY=\\n")
if MODE == "env":
    (BASE / ".env").write_text(both + f"SUPABASE_SERVICE_KEY={SECRET}\\n")
if MODE in ("tenant", "secret"):
    (BASE / "data").mkdir(exist_ok=True)
    (BASE / "data/tenant.json").write_text(json.dumps({"tenant_id": "F1",
        "cloud_url": URL, "cloud_key": SECRET if MODE == "secret" else PUB}))
app_config.reload()
boot()
work("F1", "A1", 5)
from services import cloud_auth
from services.auth import hash_password
row = {"tenant_id": "F1", "password_hash": hash_password("123456"),
       "role": "factory", "full_name": "جاديت"}
cloud_auth._cache_put("جاديت", row)
cloud_auth._cache_put("موقوف", dict(row, is_active=False))
um.configure(USBR, factory="مصنع جاديت")
um.sync_once()
m = pathlib.Path(USBR) / "TreeSoft_Mirror"
f = m / "Settings/cloud_public.env"
from services import link_backup
out = {"flash": f.read_text() if f.exists() else "",
       "prog": sorted(p.name for p in (m / "Program").iterdir()),
       "link": [n for n, _b in link_backup._settings()],
       "leak": [str(p) for p in m.rglob("*") if p.is_file()
                and p.stat().st_size < 3000000 and SECRET.encode()
                in p.read_bytes() and p.name != "tenant.json"]}
'''

LOGIN = '''
b = boot()
import app_config
from services import cloud_auth, login_flow
def enter(u, p):
    try:
        s = cloud_auth.login(u, p)
        return "in:" + s["tenant_id"] + (":online" if s["online"] else "")
    except Exception as e:
        return str(e)
seed = app_config.USER_DIR / "cloud_public.env"
r = {"wrong": enter("جاديت", "999999"), "stopped": enter("موقوف", "123456"),
     "nobody": enter("شخص", "123456")}
r["login"] = enter("جاديت", "123456")
try:
    s = login_flow.sign_in("جاديت", "123456")
    from database.database import db
    with db(readonly=True) as c:
        r["entries"] = c.execute("SELECT COUNT(*) FROM journal_entries"
                                 " WHERE created_by='ali'").fetchone()[0]
except Exception as e:
    r["entries"] = str(e)
r.update(res=(b["result"] or {}).get("ok"), url=app_config.supabase_url(),
         key=app_config.supabase_key(),
         seed=seed.read_text() if seed.exists() else "")
out = r
'''


def old_pc(mode, prog=None):
    usb = T / f"usb_{mode}"
    usb.mkdir()
    return usb, run(f"OLD_{mode}", usb,
                    OLD % (mode, str(usb), URL, PUB, SECRET), prog)


def restored(mode, how="flash", strip=False):
    """(ما أخرجه الجهاز الأول، ودخولٌ على جهازٍ جديد بعد الاستعادة)."""
    usb, o = USBS[mode]
    new = f"NEW_{mode}_{how}_{int(strip)}"
    if how == "flash":
        if strip:                        # نسخةٌ قديمة بلا مجلد الإعدادات
            u2 = T / f"usb_{new}"
            shutil.copytree(usb, u2)
            shutil.rmtree(u2 / "TreeSoft_Mirror" / "Settings",
                          ignore_errors=True)
            usb = u2
        c = run(new, usb, f"out = restore({str(usb)!r})")
    else:                                # مجلد Data منسوخٌ وحده على القرص
        d = T / f"desk_{new}" / "Data"
        shutil.copytree(usb / "TreeSoft_Mirror" / "Data", d)
        c = run(new, None, f"s = ur.resolve({str(d)!r})\n"
                "ur.prepare(s, s['snaps'][0])\nout = {'plan': s['kind']}")
    if "plan" not in c:
        return {"prep": c}
    return run(new, None, LOGIN)         # والفلاشة نُزعت


print("── 1) الجهاز الأول: النسخة تحمل رابط السحابة أينما كان عنده")
MODES = ("seed", "env", "tenant", "blank", "none", "secret")
with ThreadPoolExecutor(4) as ex:
    USBS = dict(zip(MODES, ex.map(old_pc, MODES)))
for m in ("seed", "env", "tenant"):
    o = USBS[m][1]
    check(f"[{m}] على الفلاشة: الرابط والمفتاح العام",
          URL in o.get("flash", "") and PUB in o.get("flash", ""), o)
    check(f"[{m}] وفي نسخة رابط المدير كذلك",
          "cloud_public.env" in (o.get("link") or []), o)
check("ولا مفتاح خدمةٍ على الفلاشة", all(
    USBS[m][1].get("leak") == [] for m in MODES), {
    m: USBS[m][1].get("leak") for m in MODES})
check("ومفتاحُ خدمةٍ موضوعٌ مكان العام لا يُنسخ إعداداً",
      USBS["secret"][1].get("flash") == "", USBS["secret"][1])
o = old_pc("progenv", program("env", f"SUPABASE_SERVICE_KEY={SECRET}\n"))[1]
check("وملف .env بجوار البرنامج لا يُنسخ مع البرنامج",
      ".env" not in o.get("prog", [".env"])
      and "gold_erp.exe" in o["prog"] and o["leak"] == [], o)

print("── 2) الجهاز الجديد: استعادةٌ ثم دخول")
CASES = [("seed", "flash", False), ("env", "flash", True),
         ("tenant", "flash", True), ("blank", "flash", False),
         ("seed", "data", False), ("env", "data", False),
         ("none", "flash", False), ("none", "data", False)]
with ThreadPoolExecutor(4) as ex:
    GOT = dict(zip(CASES, ex.map(lambda a: restored(*a), CASES)))
for (m, how, strip), r in GOT.items():
    tag = f"[{m} · {how}{' بلا Settings' if strip else ''}]"
    check(f"{tag} يدخل بكلمة مروره وبياناته كلها أمامه",
          r.get("login") == "in:F1" and r.get("entries") == 5
          and r.get("res") is True, r)
    if m != "none":
        check(f"{tag} ورابط السحابة عاد وحُفظ في مجلد المستخدم",
              r.get("url") == URL and r.get("key") == PUB
              and URL in r.get("seed", "") and "service" not in
              r["seed"].lower().replace("مفاتيح خدمة", ""), r)
r = GOT[("none", "flash", False)]
check("بلا رابطٍ في أي مكان: كلمة المرور الخاطئة تُرفض بقولها",
      "كلمة المرور غير صحيحة" in r.get("wrong", ""), r)
check("والحساب الموقوف لا يدخل", "موقوف" in r.get("stopped", ""), r)
check("ومن لم يدخل من قبل: يُقال الحلّ لا اسمُ ملف",
      "🔗 إعدادات السحابة" in r.get("nobody", "")
      and ".env" not in r["nobody"] and "استعدها" in r["nobody"], r)

print("── 3) جهازٌ استُعيد بالإصدار السابق وبقي بلا رابط: يُصلَح وحده")
new = "NEW_none_flash_0"
r = run(new, USBS["seed"][0], LOGIN)     # فلاشةٌ فيها الرابط، موصولة
check("الفلاشة الموصولة تكفي: يُؤخذ منها الرابط عند الدخول",
      r.get("login") == "in:F1" and r.get("url") == URL
      and URL in r.get("seed", ""), r)
r = run(new, None, LOGIN)
check("ويبقى محفوظاً بعد نزعها", r.get("url") == URL
      and r.get("login") == "in:F1", r)

print("── 4) شاشة الدخول")
r = run("GATE", None, '''
from PyQt5 import QtWidgets
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
boot()
from ui import gate_window as gw
from ui import cloud_settings_dialog as csd
import app_config
from services import cloud_auth
import urllib.request
g = gw.GateWindow()
g.resize(1366, 768)
if g.card is None:
    g._build_card() if not hasattr(g, "_ensure_card") else g._ensure_card()
a = g.cloud_btn.isHidden()
g._login_failed("هذا الجهاز لا يعرف رابط السحابة")
b = g.cloud_btn.isHidden()
seen = []
def fake(parent=None, **k):
    seen.append(parent is g)
    app_config.save_public_cloud("https://abcd.supabase.co", "sb_publishable_X")
    return True
csd.edit = fake
g._busy = False
ok = g.open_cloud()
c = g.cloud_btn.isHidden()
state = g.state.text()
g._login_failed("كلمة المرور غير صحيحة")
out = {"first": a, "missing": b, "ok": ok, "seen": seen, "after": c,
       "state": state, "known": g.cloud_btn.isHidden(),
       "url": app_config.supabase_url()}
''')
check("الزرّ مخفيٌّ حتى يلزم، ويظهر حين لا يعرف الجهاز الرابط",
      r.get("first") is True and r.get("missing") is False, r)
check("ويفتح نافذة الإعدادات، وبعد الحفظ يختفي ويُقال «ادخل الآن»",
      r.get("ok") is True and r.get("seen") == [True] and r.get("after")
      and "ادخل الآن" in r.get("state", ""), r)
check("ولا يظهر لخطأ كلمة المرور", r.get("known") is True, r)

shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
