"""التحديث يعمل من أول مرة (5.11.7).

    python3 tools/check_update_restart.py

كان يلزم تثبيت التحديث أربع مرات حتى يعمل. السبب:
* فتحُ البرنامج وهو يعمل (الاختصار والبرنامج بجوار الساعة) كان يُحسب «إقلاعاً
  فاشلاً» للتحديث؛ مرتان ⇒ يُعطَّل التحديث ويعمل الإصدار المدمج القديم.
* وإعادة التشغيل بعد التحديث كانت تبدأ الجديد والقديم ما زال يُغلق.
* وتبديل مجلد الكود قد ينجح نصفه فيبقى البرنامج بلا كوده.

الفحص هنا: تصفير العدّاد · التبديل الآمن بمحاولاتٍ ورجوع · سطر الانتظار ثم
التشغيل · إعادة التشغيل التلقائية · رسالة «تم التحديث». (والانتظار الحقيقي على
ويندوز: .github/workflows/restart-check.yml)
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="upd_restart_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


import code_overlay  # noqa: E402
from services import single_instance, updater  # noqa: E402

print("── 1) فتحٌ ثانٍ والبرنامج يعمل ليس إقلاعاً فاشلاً")
live = pathlib.Path(T) / "app_code"
(live / "core").mkdir(parents=True)
(live / code_overlay.MARK).write_text("1", encoding="utf-8")
code_overlay.STATE.update(active=True, dir=str(live))
single_instance._boot_ok()
check("نداء نسخةٍ ثانية يصفّر عدّاد محاولات التحديث",
      not (live / code_overlay.MARK).exists())
src = (ROOT / "services" / "single_instance.py").read_text(encoding="utf-8")
check("ويُصفَّر عند كل نداء قبل إظهار النافذة",
      "def _bring_up():\n    _boot_ok()" in src)
mw_src = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
check("والبرنامج العامل يصفّره كل دقيقة", "self._boot_ok_timer.start(60000)" in mw_src)
code_overlay.STATE.update(active=False, dir=None)

print("── 2) تبديل مجلد الكود آمن")


def setup():
    base = pathlib.Path(tempfile.mkdtemp(prefix="swap_"))
    (base / "app_code").mkdir()
    (base / "app_code" / "v.txt").write_text("old", encoding="utf-8")
    (base / "app_code.new").mkdir()
    (base / "app_code.new" / "v.txt").write_text("new", encoding="utf-8")
    (base / "app_code.new" / code_overlay.READY).write_text("s", encoding="utf-8")
    return base


b = setup()
snap = updater._safe_swap(b, "s1")
check("التبديل: الجديد مكان القديم، والقديم محفوظٌ للرجوع",
      (b / "app_code" / "v.txt").read_text(encoding="utf-8") == "new"
      and snap and (pathlib.Path(snap) / "v.txt").read_text(encoding="utf-8") == "old"
      and not (b / "app_code" / code_overlay.READY).exists()
      and not (b / "app_code.new").exists())
b = setup()
real = pathlib.Path.rename
calls = {"n": 0}


def flaky(self, target):
    if self.name == "app_code.new":
        calls["n"] += 1
        raise PermissionError("in use")
    return real(self, target)


pathlib.Path.rename = flaky
try:
    r = updater._safe_swap(b, "s2", tries=3, wait=0.01)
finally:
    pathlib.Path.rename = real
check("فشل نصف التبديل: يعود القديم مكانه (لا يبقى البرنامج بلا كود)",
      r is None and (b / "app_code" / "v.txt").read_text(encoding="utf-8") == "old"
      and (b / "app_code.new" / code_overlay.READY).exists() and calls["n"] == 3,
      (r, calls))
check("ويبقى الجديد جاهزاً بعلامته فيُبدَّل أول التشغيل التالي",
      (b / "app_code.new" / "v.txt").read_text(encoding="utf-8") == "new")
pathlib.Path.rename = flaky
calls["n"] = 0
seq = {"n": 0}


def once(self, target):
    if self.name == "app_code.new" and seq["n"] == 0:
        seq["n"] += 1
        raise PermissionError("antivirus scanning")
    return real(self, target)


pathlib.Path.rename = once
try:
    r = updater._safe_swap(b, "s3", tries=4, wait=0.01)
finally:
    pathlib.Path.rename = real
check("انشغالٌ عابر (برنامج الحماية يفحص الملفّات): ينجح في المحاولة التالية",
      (b / "app_code" / "v.txt").read_text(encoding="utf-8") == "new", r)
check("ولا شيء جاهز ⇒ لا تبديل", updater._safe_swap(setup() / "nothing", "x") is None)

print("── 3) إعادة التشغيل بعد خروج القديم تماماً")
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.main_window as mwm  # noqa: E402
ps = mwm.relaunch_script([r"D:\TreeSoft_System\Program\gold_erp.exe"], 4242)
check("ينتظر خروج البرنامج نفسه ثم يفتحه من مجلده",
      "Wait-Process -Id 4242" in ps and ps.index("Wait-Process") < ps.index("Start-Process")
      and r"-FilePath 'D:\TreeSoft_System\Program\gold_erp.exe'" in ps
      and r"-WorkingDirectory 'D:\TreeSoft_System\Program'" in ps)
ps = mwm.relaunch_script([r"C:\Users\Ali's PC\برنامج\gold_erp.exe"], 7)
check("ومسارٌ فيه فاصلة عليا أو عربي أو مسافات يُقتبس صحيحاً",
      r"'C:\Users\Ali''s PC\برنامج\gold_erp.exe'" in ps)
ps = mwm.relaunch_script(["python", "/x/main.py"], 9)
check("ومن المصدر: البرنامج ووسيطه", "-ArgumentList '/x/main.py'" in ps)
ps = mwm.relaunch_script(["python", r"C:\it's a dir\برنامج\main.py"], 9)
check("ووسيطٌ فيه مسافة يُقتبس (لا ينقسم عند PowerShell)",
      """-ArgumentList '"C:\\it''s a dir\\برنامج\\main.py"'""" in ps, ps)
check("خارج ويندوز: يرجع للطريقة السابقة (لا منتظِر)",
      mwm._launch_after_exit(["x"], {}, 1) is False)

print("── 4) بعد التثبيت: إعادة تشغيلٍ تلقائية ورسالة الإصدار")


class Fake:
    user = {"username": "t"}
    restarted = 0
    toasts = []

    def _restart_app(self):
        Fake.restarted += 1

    def toast(self, t, ms=0):
        Fake.toasts.append(t)


mwm.info = lambda *a, **k: None
mwm.MainWindow._update_done(Fake(), {"version": "9.9.9"})
from PyQt5 import QtCore as _QC  # noqa: E402
_end = _QC.QTime.currentTime().addMSecs(1500)
while _QC.QTime.currentTime() < _end:
    app.processEvents()
check("اكتمل التحديث ⇒ يُعاد التشغيل وحده بلا سؤالٍ ولا رسالةٍ تنتظر نقرة",
      Fake.restarted == 1 and any("اكتمل التحديث" in t for t in Fake.toasts),
      (Fake.restarted, Fake.toasts))
Fake.toasts = []
import main  # noqa: E402
for _l, f in main.prepare_steps():
    f()
import config  # noqa: E402
from models import fiscal  # noqa: E402
from database.database import db  # noqa: E402
mwm.MainWindow._announce_version(Fake())
check("أول تشغيلٍ على جهازٍ جديد: لا رسالة (يُحفظ الإصدار فقط)", Fake.toasts == [])
with db() as c:
    fiscal.set_setting(c, "app_last_version", "0.0.1", "t")
mwm.MainWindow._announce_version(Fake())
check("أول تشغيلٍ بعد تحديث: «✔ تم التحديث إلى الإصدار …»",
      Fake.toasts == [f"✔ تم التحديث إلى الإصدار {config.APP_VERSION}"], Fake.toasts)
mwm.MainWindow._announce_version(Fake())
check("ومرةً واحدة فقط", len(Fake.toasts) == 1)
check("الإغلاق قبل إعادة التشغيل إغلاقٌ حقيقي (لا إخفاء بجوار الساعة) وبمهلة",
      "self._quitting = True" in mw_src and "os._exit(0)" in mw_src
      and "_launch_after_exit(cmd, env, os.getpid())" in mw_src)

print("── 5) بعد التحديث يفتح النظام مباشرةً لصاحبه (5.11.9)")
from services import login_flow  # noqa: E402
login_flow.write_resume({"username": "ali", "tenant_id": "", "id": 3})
s1 = login_flow.take_resume()
check("تذكرة الفتح بعد التحديث تُقرأ مرةً واحدة", s1 and s1["username"] == "ali"
      and login_flow.take_resume() is None, s1)
login_flow.write_resume({"username": "ali"})
p_, _k = login_flow._resume_files()
raw = p_.read_text(encoding="utf-8")
p_.write_text(raw.replace("ali", "bob"), encoding="utf-8")
check("وتذكرةٌ غُيّرت باليد لا تُقبل", login_flow.take_resume() is None)
import json as _json, time as _time, hmac as _hm, hashlib as _hl  # noqa: E401,E402
body = _json.dumps({"s": {"username": "ali"}, "t": _time.time() - 600})
p_.write_text(_hm.new(login_flow._resume_key(), body.encode(), _hl.sha256).hexdigest()
              + "\n" + body, encoding="utf-8")
check("ومنتهية المدة (أكثر من دقيقتين) لا تُقبل — تظهر شاشة الدخول", login_flow.take_resume() is None)
check("وإعادة التشغيل تكتب التذكرة وتُغلق بسرعة (بلا نسخة إغلاقٍ ثانية)",
      "login_flow.write_resume(self.user)" in mw_src or "login_flow.write_resume(self.user)"
      in (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8"))
gsrc = (ROOT / "ui" / "gate_window.py").read_text(encoding="utf-8")
check("والبوابة تفتح النظام بالتذكرة، وإلا شاشة الدخول كالعادة",
      "_resume_after_update()" in gsrc and "def _resume_failed" in gsrc)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
