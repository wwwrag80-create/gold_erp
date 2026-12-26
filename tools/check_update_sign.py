# -*- coding: utf-8 -*-
"""توقيع التحديثات أُلغي (5.12.99) — والتحديث يصل كل الأجهزة كما كان.

    python3 tools/check_update_sign.py

ألغى صاحب البرنامج توقيع التحديثات الذي أُضيف في 5.12.98. يفحص هذا أن:
  · جهاز العميل يثبّت أي تحديثٍ سليم (موقّعاً أو لا) — كما قبل 5.12.98
  · النشر لا يولّد مفتاحاً ولا يُظهر رمز استرداد ولا يطلبه
  · وإن بقي على جهاز المدير مفتاحٌ من 5.12.98 تُوقَّع به الحزمة بصمت —
    فيقبلها جهازٌ ما زال على 5.12.98 وحفظ المفتاح (لا ينقطع أحد)
  · ملف تثبيت العميل الجديد لم يعد يُختم بمفتاح
"""
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = pathlib.Path(tempfile.mkdtemp(prefix="upd_sign_"))
os.environ["JADEITE_DATA_DIR"] = str(T / "data")
os.environ["GOLD_ERP_DATA_DIR"] = str(T / "data")
os.environ["HOME"] = os.environ["APPDATA"] = str(T / "home")
os.environ.pop("UPDATE_SIGN_KEY", None)
OLD = "7ee53647e1257c95242039101c6238599e312ee9"      # 5.12.98

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


from core import app_config  # noqa: E402
from services import p256, update_publish as up, updater  # noqa: E402
from services import update_sign as us  # noqa: E402

MANAGER, CLIENT = T / "manager", T / "client"


def on(machine):
    machine.mkdir(parents=True, exist_ok=True)
    app_config.USER_DIR = machine


def pack(ver):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("gold_erp/core/config.py", f'APP_VERSION = "{ver}"\n')
        z.writestr("gold_erp/services/x.py", f"V = '{ver}'\n")
        z.writestr("update.json", json.dumps({"version": ver}))
    return b.getvalue()


def put(name, data):
    p = T / name
    p.write_bytes(data)
    return p


APP = T / "installed"
(APP / "core").mkdir(parents=True)
updater._root = lambda: APP
updater._post_check = lambda _r: (True, "")
updater.current_version = lambda: "9.0.0"
URL = "https://abcd.supabase.co"


def installed():
    p = APP / "services" / "x.py"
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


print("── 1) جهاز العميل يقبل التحديث كما كان قبل 5.12.98")
on(CLIENT)
d_old = p256.new_private()
pub_old = p256.public_bytes(d_old)
# جهازٌ حفظ مفتاح المدير في 5.12.98: الملف باقٍ ولا يمنع شيئاً الآن
(CLIENT / us.KEYS).write_text(us.keys_json(d_old), encoding="utf-8")
updater.apply_update(str(put("u1.jup", pack("9.0.1"))))
check("تحديثٌ بلا توقيع: يُثبَّت (ولو حفظ الجهاز مفتاحاً قديماً)",
      installed() == "V = '9.0.1'")
other = up.with_source(pack("9.0.2"), URL, "gold_erp", p256.new_private())
updater.apply_update(str(put("u2.jup", other)))
check("وموقّعٌ بأي مفتاح: يُثبَّت كذلك (لا فحص)", installed() == "V = '9.0.2'")
updater.apply_update(str(put("u3.jup", up.with_source(pack("9.0.3"), URL,
                                                       "gold_erp"))))
check("وكما ينشره المدير بلا مفتاح: يُثبَّت", installed() == "V = '9.0.3'")
try:
    updater.apply_update(str(put("old.jup", pack("8.0.0"))))
    check("والحزمة الأقدم ما زالت تُرفض (لا رجوع للخلف)", False)
except ValueError as e:
    check("والحزمة الأقدم ما زالت تُرفض (لا رجوع للخلف)", "أقدم" in str(e))

print("── 2) النشر: لا مفتاح يُولَّد ولا رمز")
on(MANAGER)
check("جهازٌ بلا مفتاح: لا توقيع", us.transition_key() is None)
check("ولا ملف مفتاحٍ يُنشأ", not (MANAGER / us.PRIVATE).exists())
plain = up.with_source(pack("9.1.0"), URL, "gold_erp", us.transition_key())
z = zipfile.ZipFile(io.BytesIO(plain))
check("فالحزمة المنشورة بلا توقيع وبلا مفاتيح", us.SIG not in z.namelist()
      and not any(n.endswith(us.KEYS) for n in z.namelist()))
check("وفيها «عنوان التحديثات» كما كانت", "gold_erp/services/"
      "update_source.json" in z.namelist())
for gone in ("NeedCode", "key_for_publish", "restore_code", "guard", "learn",
             "pin", "trusted", "public_line", "noted", "save_private"):
    if hasattr(us, gone):
        check(f"أُزيل «{gone}»", False)
check("لا توليد مفتاح ولا رمز استرداد في الكود", not any(hasattr(us, g) for g in (
    "key_for_publish", "restore_code", "save_private", "guard")))
check("ولا نافذة رمز الاسترداد", not (ROOT / "ui/update_key_dialog.py")
      .exists())
mw = (ROOT / "ui/main_window.py").read_text(encoding="utf-8")
check("ولا عنصر «رمز استرداد التحديثات» في القائمة",
      "رمز استرداد" not in mw and "update_key_dialog" not in mw
      and "NeedCode" not in mw)

print("── 3) الانتقال: مفتاح 5.12.98 إن بقي يُوقَّع به بصمت")
# كما حفظه 5.12.98 على جهاز المدير (بلا DPAPI خارج ويندوز)
(MANAGER / us.PRIVATE).write_text(json.dumps({
    "v": 1, "dpapi": False, "noted": True,
    "data": us._b64(d_old.to_bytes(32, "big"))}), encoding="utf-8")
check("مفتاح 5.12.98 الباقي يُقرأ", us.transition_key() == d_old)
signed = up.with_source(pack("9.1.0"), URL, "gold_erp", us.transition_key())
check("والحزمة موقّعةٌ به", us.signer(signed) == pub_old)
os.environ["UPDATE_SIGN_KEY"] = "خطأ"
check("ورمزٌ خاطئ في متغيّر البيئة: بلا توقيع ولا عطل",
      us.transition_key() is None)
os.environ.pop("UPDATE_SIGN_KEY")


def old_guard(pkg_path, keys):
    """توقيع 5.12.98 كما يفحصه جهازٌ لم يتحدّث بعد — "ok" أو سبب الرفض."""
    code = subprocess.run(["git", "show", f"{OLD}:services/update_sign.py"],
                          capture_output=True, text=True, encoding="utf-8")
    if code.returncode:
        subprocess.run(["git", "fetch", "-q", "--depth", "1", "origin", OLD],
                       capture_output=True)
        code = subprocess.run(["git", "show",
                               f"{OLD}:services/update_sign.py"],
                              capture_output=True, text=True,
                              encoding="utf-8")
    if code.returncode:
        return None
    o = T / "old"
    (o / "services").mkdir(parents=True, exist_ok=True)
    (o / "core").mkdir(exist_ok=True)
    (o / "services/__init__.py").write_text("", encoding="utf-8")
    (o / "core/__init__.py").write_text("", encoding="utf-8")
    (o / "services/update_sign.py").write_text(code.stdout, encoding="utf-8")
    (o / "services/p256.py").write_text(
        (ROOT / "services/p256.py").read_text(encoding="utf-8"),
        encoding="utf-8")
    dev = T / "old_device"
    dev.mkdir(exist_ok=True)
    (o / "core/app_config.py").write_text(f"USER_DIR = {str(dev)!r}\n",
                                          encoding="utf-8")
    (dev / "update_keys.json").write_text(json.dumps({"keys": keys}),
                                          encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, sys.argv[1])\n"
         "from services import update_sign as us\n"
         "try:\n print(us.guard(sys.argv[2]))\n"
         "except us.SignatureError as e:\n print('refused')",
         str(o), str(pkg_path)], capture_output=True, text=True,
        encoding="utf-8", cwd=str(T))
    return (r.stdout.strip() or r.stderr.strip()[-200:])


got = old_guard(put("s.jup", signed), [us._b64(pub_old)])
if got is None:
    print("  · (نسخة 5.12.98 غير متاحة هنا — تُفحص حيث يوجد تاريخ المستودع)")
else:
    check("جهازٌ ما زال على 5.12.98 وحفظ المفتاح: يقبل حزمة الانتقال",
          got == "signed", got)
    check("ولو نُشرت بلا مفتاح لرفضها (لذلك يُوقَّع بصمت ما دام المفتاح باقياً)",
          old_guard(put("p.jup", plain), [us._b64(pub_old)]) == "refused")
    check("وجهاز 5.12.98 لم يحفظ مفتاحاً: يقبل غير الموقّعة",
          old_guard(T / "p.jup", []) == "first")

print("── 4) العميل الجديد: لا مفتاح في ملف تثبيته")
from services import customer_setup as cs  # noqa: E402
SETUP = T / "Gold_ERP_Setup_9.1.0.exe"
SETUP.write_bytes(b"MZ" + os.urandom(90_000))
made = cs.stamp(SETUP, T / "a.exe", URL, "sb_publishable_abc", URL)
check("الختم: رابط السحابة والمفتاح العام فقط — بلا مفتاح تحديثات",
      "UPDATE_KEY" not in (cs.read_stamp(made) or {}), cs.read_stamp(made))
iss = (ROOT / "tools/folder_pack/setup.iss").read_text(encoding="utf-8")
check("والمثبّت لا يكتب ملف مفاتيح", "UPDATE_KEY=" not in iss
      and "update_keys.json" not in iss)
src = (ROOT / "services/customer_setup.py").read_text(encoding="utf-8")
check("وزرّ «ملف تثبيت لعميل جديد» لا يمرّر مفتاحاً",
      "update_sign" not in src and "public_line" not in src)

# ملفٌّ موقّعٌ بشهادة (إن اشتراها المدير): الختم داخل خانة التوقيع
head = bytearray(4096)
head[0:2], head[0x3C:0x40] = b"MZ", (128).to_bytes(4, "little")
head[128:132], head[152:154] = b"PE\0\0", (0x10B).to_bytes(2, "little")
at, body = 152 + 96 + 32, os.urandom(5000)
start = len(head) + len(body)
cert = (1208).to_bytes(4, "little") + b"\0\2\2\0" + os.urandom(1200)
head[at:at + 8] = start.to_bytes(4, "little") + len(cert).to_bytes(4,
                                                                   "little")
SIGNED = T / "signed.exe"
SIGNED.write_bytes(bytes(head) + body + cert)
made = cs.stamp(SIGNED, T / "b.exe", URL, "sb_publishable_abc", URL)
b = made.read_bytes()
size = int.from_bytes(b[at + 4:at + 8], "little")
check("ملفٌّ موقّعٌ بشهادة: الختم داخل خانة التوقيع حتى آخر الملف",
      start + size == len(b) and size % 8 == 0
      and int.from_bytes(b[start:start + 4], "little") == size
      and cs.read_stamp(made)["SUPABASE_URL"] == URL, (start, size, len(b)))
same = bytearray(b[:start])
same[at + 4:at + 8] = head[at + 4:at + 8]
check("وما يحسبه ويندوز للتوقيع لم يتغيّر بايتاً",
      bytes(same) == bytes(head) + body
      and b[start + 4:start + len(cert)] == cert[4:])

print("── 5) لا يخرج مفتاحٌ خاص من جهاز المدير")
from services import usb_mirror as um  # noqa: E402
check("ولا إلى الفلاشة", us.PRIVATE not in um.SETTINGS_FILES
      and us.KEYS not in um.SETTINGS_FILES
      and "publish.key" not in um.SETTINGS_FILES)
secret = d_old.to_bytes(32, "big")
check("ولا داخل الحزمة المنشورة", all(
    secret not in zipfile.ZipFile(io.BytesIO(signed)).read(n)
    and us._b64(secret).encode() not in zipfile.ZipFile(
        io.BytesIO(signed)).read(n)
    for n in zipfile.ZipFile(io.BytesIO(signed)).namelist()))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
