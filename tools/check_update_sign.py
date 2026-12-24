# -*- coding: utf-8 -*-
"""توقيع التحديثات (5.12.98): لا يُثبَّت عند عميلٍ إلا ما وقّعه المدير.

    python3 tools/check_update_sign.py
"""
import io
import json
import os
import pathlib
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

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)


from core import app_config  # noqa: E402
from services import p256, update_publish as up, updater  # noqa: E402
from services import update_sign as us  # noqa: E402

MANAGER, CLIENT, OTHER = T / "manager", T / "client", T / "other"


def on(machine):
    """الجهاز الذي يجري عليه ما بعد هذا (مجلد إعداداته)."""
    machine.mkdir(parents=True, exist_ok=True)
    app_config.USER_DIR = machine


def pack(ver, extra=None, evil=False):
    """حزمة تحديثٍ صغيرة كما يبنيها `make_update`."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("gold_erp/core/config.py", f'APP_VERSION = "{ver}"\n')
        z.writestr("gold_erp/services/x.py",
                   "EVIL = 1\n" if evil else "GOOD = 1\n")
        for n, d in (extra or {}).items():
            z.writestr(n, d)
        z.writestr("update.json", json.dumps({"version": ver}))
    return b.getvalue()


def put(name, data):
    p = T / name
    p.write_bytes(data)
    return p


def refused(path):
    try:
        updater.apply_update(str(path))
        return ""
    except ValueError as e:
        return str(e)


APP = T / "installed"
(APP / "core").mkdir(parents=True)
updater._root = lambda: APP
updater._post_check = lambda _r: (True, "")
updater.current_version = lambda: "9.0.0"


def installed():
    p = APP / "services" / "x.py"
    return p.read_text(encoding="utf-8").strip() if p.exists() else ""


print("── 1) المفتاح على جهاز المدير")
on(MANAGER)
d = us.key_for_publish("")
pub = p256.public_bytes(d)
f = MANAGER / us.PRIVATE
check("أول نشر: يُولَّد المفتاح ويُحفظ على الجهاز وحده", f.is_file()
      and us.load_private() == d)
check("والنشر التالي بالمفتاح نفسه", us.key_for_publish("") == d)
if not sys.platform.startswith("win"):
    check("وملفه لا يقرؤه غير صاحب الجهاز", f.stat().st_mode & 0o077 == 0)
code = us.to_code(d)
check("رمز الاسترداد حروفٌ تُكتب (11 مجموعة)", len(code.split("-")) == 11
      and us.from_code(code) == d, code.count("-"))
check("ويُقرأ بأي كتابة (صغيرة · فراغات · صفرٌ مكان O)", us.from_code(
    code.lower().replace("-", " ").replace("o", "0")) == d)
bad = ("B" if code[0] != "B" else "C") + code[1:]
try:
    us.from_code(bad)
    check("وحرفٌ خاطئ يُكشف", False)
except ValueError as e:
    check("وحرفٌ خاطئ يُكشف", "غير صحيح" in str(e))
check("الرمز لم يُكتب بعد: يبقى يُعرض", us.noted() is False
      and us.noted(mark=True) is True and us.noted() is True
      and us.load_private() == d)

print("── 2) الحزمة الموقّعة")
URL = "https://abcd.supabase.co"
raw1, raw2, raw3 = pack("9.0.1"), pack("9.0.2"), pack("9.0.3", evil=True)
s1 = up.with_source(raw1, URL, "gold_erp", d)
z = zipfile.ZipFile(io.BytesIO(s1))
check("فيها التوقيع والمفتاح العام وحده", us.SIG in z.namelist()
      and json.loads(z.read("gold_erp/services/update_keys.json"))["keys"]
      == json.loads(us.keys_json(d))["keys"])
secret = d.to_bytes(32, "big")
check("ولا أثر للمفتاح الخاص ولا رمزه فيها", all(
    secret not in z.read(n) and code.encode() not in z.read(n)
    and code.replace("-", "").encode() not in z.read(n)
    and us._b64(secret).encode() not in z.read(n) for n in z.namelist()))
check("والتوقيع يطابق محتواها", us.signer(s1) == pub)
info = updater.inspect(put("s1.jup", s1))
check("وقارئ الحزم القديم يفهمها كما هي (جذرها وإصدارها)",
      info["root"] == "gold_erp" and info["version"] == "9.0.1", info)


def tamper(data, change=None, drop=None, add=None):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as a, \
            zipfile.ZipFile(out, "w") as b:
        for n in a.namelist():
            if n == drop:
                continue
            b.writestr(n, (change or {}).get(n, a.read(n)))
        for n, v in (add or {}).items():
            b.writestr(n, v)
    return out.getvalue()


for why, data in (
        ("ملفٌّ معدَّل", tamper(s1, {"gold_erp/services/x.py": b"EVIL=1"})),
        ("ملفٌّ محذوف", tamper(s1, drop="gold_erp/services/x.py")),
        ("ملفٌّ مضاف", tamper(s1, add={"gold_erp/services/y.py": b"E=1"})),
        ("رقم إصدارٍ مبدَّل", tamper(s1, {
            "update.json": json.dumps({"version": "99.0"}).encode()}))):
    try:
        us.signer(data)
        got = ""
    except us.SignatureError as e:
        got = str(e)
    check(f"حزمةٌ موقّعة ثم {why}: تُكشف", "لا يطابق" in got, got)
dup = io.BytesIO(s1)
import warnings  # noqa: E402
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    with zipfile.ZipFile(dup, "a") as zz:
        zz.writestr("gold_erp/services/x.py", "EVIL = 1")
try:
    us.signer(dup.getvalue())
    check("ملفٌّ مكرّر الاسم (خدعةٌ معروفة): تُرفض", False)
except us.SignatureError:
    check("ملفٌّ مكرّر الاسم (خدعةٌ معروفة): تُرفض", True)

print("── 3) جهاز العميل")
on(CLIENT)
check("جهازٌ لم يصله توقيعٌ بعد: يقبل ما كان يقبله (لا ينقطع أحد)",
      us.trusted() == [] and us.guard(put("raw1.jup", raw1)) == "first")
updater.apply_update(str(T / "s1.jup"))
check("أول تحديثٍ موقّع: يُثبَّت ويُحفظ المفتاح العام", installed() == "GOOD = 1"
      and us.trusted() == [pub] and (CLIENT / us.KEYS).is_file())
check("ولا مفتاح خاصاً على جهاز العميل", us.load_private() is None
      and not (CLIENT / us.PRIVATE).exists())
why = refused(put("raw3.jup", raw3))
check("بعدها حزمةٌ بلا توقيع: تُرفض ولا يُمسّ شيء", "غير موقّع" in why
      and installed() == "GOOD = 1", why)
d2 = p256.new_private()
why = refused(put("evil.jup", up.with_source(raw3, URL, "gold_erp", d2)))
check("وحزمةٌ وقّعها غيره (وصل إلى مساحة التحديثات): تُرفض",
      "غير موقّع" in why and installed() == "GOOD = 1"
      and us.trusted() == [pub], why)
why = refused(put("tam.jup", tamper(s1, {
    "gold_erp/services/x.py": b"EVIL = 1"})))
check("وموقّعةٌ عُدّلت: تُرفض", "لا يطابق" in why and installed()
      == "GOOD = 1", why)
updater.apply_update(str(put("s2.jup",
                             up.with_source(raw2, URL, "gold_erp", d))))
check("والتحديث التالي من المدير: يُثبَّت", us.trusted() == [pub]
      and "9.0.2" in (APP / "core/config.py").read_text(encoding="utf-8"))
old = put("old.jup", up.with_source(pack("8.0.0"), URL, "gold_erp", d))
check("وموقّعةٌ قديمة لا تُرجع الجهاز إلى الوراء", "أقدم" in refused(old))

print("── 4) جهاز المدير يجرّب قبل أن ينشر")
on(MANAGER)
us.pin([pub])
check("الملف غير الموقّع يُثبَّت على جهاز المدير وحده",
      us.guard(T / "raw1.jup") == "owner")
try:
    us.guard(T / "evil.jup")
    check("وموقّعٌ من غيره يُرفض حتى عليه", False)
except us.SignatureError:
    check("وموقّعٌ من غيره يُرفض حتى عليه", True)

print("── 5) جهازٌ جديد للمدير")
on(OTHER)
KID = us.key_id(pub)
for keys, kid, why in (([], KID, "البيان المنشور موقّع"),
                       ([pub], "", "الجهاز يعرف المفتاح")):
    (OTHER / us.KEYS).unlink(missing_ok=True)
    if keys:
        us.pin(keys)
    try:
        us.key_for_publish(kid)
        got = ""
    except us.NeedCode as e:
        got = str(e)
    check(f"{why} ولا مفتاح هنا: يُطلب الرمز ولا يُولَّد غيره",
          "رمز الاسترداد" in got and not (OTHER / us.PRIVATE).exists(), got)
try:
    us.restore_code(us.to_code(d2), KID)
    check("رمزٌ لمفتاحٍ آخر: يُرفض", False)
except ValueError as e:
    check("رمزٌ لمفتاحٍ آخر: يُرفض", "ليس المفتاح" in str(e)
          and us.load_private() is None, str(e))
us.restore_code(code, KID)
check("ورمزه الصحيح: يتابع النشر بالمفتاح نفسه",
      us.key_for_publish(KID) == d and us.noted())
os.environ["UPDATE_SIGN_KEY"] = code
on(T / "ci")
check("والنشر من سطر الأوامر بالرمز في متغيّر البيئة",
      us.key_for_publish(KID) == d and us.noted())
os.environ.pop("UPDATE_SIGN_KEY")

print("── 6) العميل الجديد وملف التثبيت")
from services import customer_setup as cs  # noqa: E402
on(MANAGER)
line = us.public_line()
SETUP = T / "Gold_ERP_Setup_9.1.0.exe"
SETUP.write_bytes(b"MZ" + os.urandom(90_000))
made = cs.stamp(SETUP, T / "a.exe", URL, "sb_publishable_abc", URL, line)
got = cs.read_stamp(made)
check("المفتاح العام مختومٌ في ملف تثبيته (88 حرفاً يكتبها المثبّت)",
      got.get("UPDATE_KEY") == line and len(line) == 88, got)
iss = (ROOT / "tools/folder_pack/setup.iss").read_text(encoding="utf-8")
check("والمثبّت يكتبه حيث يقرؤه البرنامج", "UPDATE_KEY=" in iss
      and "\\update_keys.json" in iss and '{"keys": ["' in iss)
NEW = T / "new_client"
on(NEW)
(NEW / us.KEYS).write_text('{"keys": ["' + line + '"]}', encoding="utf-8")
check("فلا يقبل من أول يومٍ إلا توقيع المدير", us.trusted() == [pub]
      and "غير موقّع" in refused(T / "raw3.jup"))

# ملفٌّ موقّعٌ بشهادة: الختم داخل خانة التوقيع (لا يفسد توقيع ويندوز)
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
made = cs.stamp(SIGNED, T / "b.exe", URL, "sb_publishable_abc", URL, line)
b = made.read_bytes()
size = int.from_bytes(b[at + 4:at + 8], "little")
check("ملفٌّ موقّعٌ بشهادة: الختم داخل خانة التوقيع حتى آخر الملف",
      start + size == len(b) and size % 8 == 0
      and int.from_bytes(b[start:start + 4], "little") == size
      and cs.read_stamp(made)["UPDATE_KEY"] == line, (start, size, len(b)))
same = bytearray(b[:start])
same[at + 4:at + 8] = head[at + 4:at + 8]
check("وما يحسبه ويندوز للتوقيع لم يتغيّر بايتاً",
      bytes(same) == bytes(head) + body
      and b[start + 4:start + len(cert)] == cert[4:])
again = cs.stamp(made, T / "c.exe", URL, "sb_publishable_two", URL, line)
b2 = again.read_bytes()
check("وإعادة الختم عليه سليمة", cs.read_stamp(again)[
    "SUPABASE_PUBLISHABLE_KEY"] == "sb_publishable_two"
      and start + int.from_bytes(b2[at + 4:at + 8], "little") == len(b2)
      and b2.count(cs.MAGIC) == 1)

print("── 7) لا يخرج المفتاح من جهاز المدير")
from services import usb_mirror as um  # noqa: E402
check("ولا إلى الفلاشة", us.PRIVATE not in um.SETTINGS_FILES
      and "publish.key" not in um.SETTINGS_FILES)
src = "\n".join((ROOT / p).read_text(encoding="utf-8") for p in (
    "services/update_publish.py", "services/customer_setup.py",
    "services/usb_mirror.py", "services/update_channel.py"))
check("ولا يذكره ما يرفع إلى السحابة أو يجهّز ملف العميل",
      f'"{us.PRIVATE}"' not in src and "to_code" not in src)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
