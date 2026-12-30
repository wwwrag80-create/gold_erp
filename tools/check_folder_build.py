"""نسخة المجلد لويندوز (5.11.1) — ما يمكن فحصه هنا قبل البناء على ويندوز.

    python3 tools/check_folder_build.py

* إعدادات السحابة: نسختها الاحتياطية (الرابط والمفتاح العام وحدهما) تُكتب في
  مجلد المستخدم، وتقرؤها نسخة المجلد، ولا تغلب أي إعدادٍ قائم أبداً.
* تقرير الأداء يميّز نسخة المجلد من الملف الواحد.
* أداة البناء: MAKE_EXE.bat يبني المجلد، والملف الواحد باقٍ باسمٍ آخر،
  وINSTALL.bat يحفظ البيانات ولا يحذف شيئاً.
* تحليل مبيعات العملاء: زرّ «طباعة صور اللوحة» ظاهرٌ في كل لوحةٍ لها أرقام باركود.
(البناء الفعلي وقياس زمن الإقلاع على ويندوز: .github/workflows/desktop-folder.yml)
"""
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="folder_build_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for k in list(os.environ):
    if k.upper().startswith("SUPABASE_"):
        os.environ.pop(k)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


print("── 1) إعدادات السحابة: النسخة الاحتياطية")
from core import app_config as ac  # noqa: E402

U = pathlib.Path(tempfile.mkdtemp(prefix="userdir_"))
ac.USER_DIR = U
ac.ENV_FILE = U / "none.env"                 # لا ملف .env (كنسخة المجلد)
ac.INI_FILE = U / "none.ini"
ac.reload()
check("بلا أي إعدادات: لا رابط", ac.supabase_url() == "" and ac.supabase_key() == "")
check("ولا تُكتب نسخةٌ احتياطية فارغة", ac.persist_public_cloud() is False
      and not (U / ac.SEED_NAME).exists())

E = U / "bundle.env"                         # .env المرفق في الملف الواحد
E.write_text("SUPABASE_URL=https://proj-a.example/rest/v1\n"
             "SUPABASE_PUBLISHABLE_KEY=pub_A\nSUPABASE_SERVICE_KEY=svc_SECRET\n",
             encoding="utf-8")
ac.ENV_FILE = E
ac.reload()
check("البرنامج القديم يحفظ النسخة الاحتياطية بعد الدخول", ac.persist_public_cloud() is True)
seed = (U / ac.SEED_NAME).read_text(encoding="utf-8")
check("فيها الرابط والمفتاح العام وحدهما — لا مفتاح خدمة",
      "SUPABASE_URL=https://proj-a.example\n" in seed and "pub_A" in seed
      and "svc_SECRET" not in seed and "SERVICE" not in seed, seed)
check("ولا تُعاد كتابتها بلا تغيير", ac.persist_public_cloud() is False)

ac.ENV_FILE = U / "none.env"                 # نسخة المجلد: بلا .env
ac.reload()
check("نسخة المجلد تقرأ الرابط والمفتاح من النسخة الاحتياطية",
      ac.supabase_url() == "https://proj-a.example" and ac.supabase_key() == "pub_A",
      (ac.supabase_url(), ac.supabase_key()))
check("ولا تقرأ منها مفتاح خدمة", ac.supabase_service_key() == "")
(U / ac.SEED_NAME).write_text(seed + "SUPABASE_SERVICE_KEY=injected\n", encoding="utf-8")
ac.reload()
check("ولو أُضيف إليها مفتاح خدمة يُتجاهل", ac.supabase_service_key() == "")

E.write_text("SUPABASE_URL=https://proj-b.example\nSUPABASE_PUBLISHABLE_KEY=pub_B\n",
             encoding="utf-8")
ac.ENV_FILE = E
ac.reload()
check("وأي إعدادٍ قائم يغلبها (أدنى أولوية)",
      ac.supabase_url() == "https://proj-b.example" and ac.supabase_key() == "pub_B")
os.environ["SUPABASE_URL"] = "https://env.example"
ac.reload()
check("ومتغيّرات البيئة تغلبها كذلك", ac.supabase_url() == "https://env.example")
os.environ.pop("SUPABASE_URL")

src = (ROOT / "services" / "login_flow.py").read_text(encoding="utf-8")
check("الحفظ بعد دخولٍ ناجح، ولنسخة الـexe وحدها",
      "persist_public_cloud()" in src and 'getattr(sys, "frozen", False)' in src
      and src.index("cloud_auth.login(user, password)")
      < src.index("persist_public_cloud()"))
ca = (ROOT / "services" / "cloud_auth.py").read_text(encoding="utf-8")
check("ورسالةٌ واضحة إن لم يعرف الجهاز رابط السحابة — بلا ذكر ملف .env",
      "SETTINGS_FIX" in ca and "افتح ملف .env" not in ca)

print("── 2) تقرير الأداء: مجلد أم ملفٌّ واحد")
from services import perf_report as pr  # noqa: E402

check("من المصدر", pr.package_kind() == "من المصدر")
exe_dir = pathlib.Path(tempfile.mkdtemp(prefix="exe_"))
sys.frozen = True
_exe = sys.executable
try:
    sys.executable = str(exe_dir / "gold_erp.exe")
    sys._MEIPASS = str(exe_dir / "_internal")
    k1 = pr.package_kind()
    sys._MEIPASS = str(pathlib.Path(tempfile.gettempdir()) / "_MEI12345")
    k2 = pr.package_kind()
finally:
    sys.executable = _exe
    del sys.frozen
    del sys._MEIPASS
check("نسخة المجلد (_internal بجوار البرنامج)", "مجلد" in k1, k1)
check("الملف الواحد (يُفكّ في مجلدٍ مؤقّت)", "واحد" in k2, k2)
check("وتقرير --about يذكر طريقة التشغيل ومجلد البيانات",
      '"package"' in (ROOT / "main.py").read_text(encoding="utf-8")
      and '"data_dir"' in (ROOT / "main.py").read_text(encoding="utf-8"))

print("── 3) أدوات البناء والتثبيت")
mk = (ROOT / "MAKE_EXE.bat").read_bytes()
check("MAKE_EXE.bat يبني المجلد (بلا --onefile)",
      b"core\\build.py --clean" in mk and b"--onefile" not in mk
      and b"dist\\gold_erp\\gold_erp.exe" in mk)
check("والملف الواحد باقٍ في MAKE_EXE_ONEFILE.bat",
      b"--onefile" in (ROOT / "MAKE_EXE_ONEFILE.bat").read_bytes())
inst = (ROOT / "tools" / "folder_pack" / "INSTALL.bat").read_bytes()
check("INSTALL.bat نصٌّ لاتيني بسطور ويندوز", inst.isascii() and b"\r\n" in inst
      and b"\n" not in inst.replace(b"\r\n", b""))
low = inst.lower()
check("INSTALL.bat ينسخ ولا يحذف (لا /MIR ولا del ولا rmdir)",
      b"robocopy" in low and b"/mir" not in low and b" del " not in low
      and b"rmdir" not in low and b"rd /s" not in low)
check("ولا يمسّ مجلد البيانات (ينسخ إلى Program)",
      b"TreeSoft_System\\Program" in inst and b"Data\\" not in inst.replace(b"LOCALAPPDATA", b""))
check("ويرفض العمل والبرنامج مفتوح، ويضع اختصاراً على سطح المكتب",
      b"tasklist" in inst and b"CreateShortcut" in inst)
bsrc = (ROOT / "core" / "build.py").read_text(encoding="utf-8")
check("أداة البناء تجد ملف المجلد (dist/gold_erp/gold_erp.exe) فلا تُعلن فشلاً كاذباً",
      "DIST / name / fname" in bsrc)
check("وبناء الفحص على ويندوز يعرف --onedir",
      '"--onedir" not in sys.argv' in (ROOT / "tools" / "ci_build_exe.py").read_text(
          encoding="utf-8"))
wf = (ROOT / ".github" / "workflows" / "desktop-folder.yml").read_text(encoding="utf-8")
check("مسار البناء على ويندوز: يقيس ويفحص وينشر",
      "--onedir" in wf and "ظهرت البوابة" in wf and "cloud_public.env" in wf
      and "desktop-folder" in wf and "INSTALL.bat" in wf)

print("── 4) تحليل مبيعات العملاء: زرّ طباعة صور اللوحة")
import main  # noqa: E402
for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.sales_analytics_screen import SalesAnalyticsScreen  # noqa: E402
_scr = SalesAnalyticsScreen({"username": "t"})
_scr.resize(1300, 700)
_scr.show()
w = _scr.sales                  # 5.12.142: قسم المبيعات
app.processEvents()
btns = {k: c.photos for k, c in w.columns.items()}
check("زرٌّ في المبيعات والمرتجعات والمباع الفعلي — ظاهرٌ وعريض",
      all(btns[k] is not None and btns[k].isVisible() and btns[k].width() > 150
          and "طباعة" in btns[k].text() for k in ("sales", "returns", "net_sold")),
      {k: (b.text(), b.width()) if b else None for k, b in btns.items()})
check("والتحصيل بلا زرّ (لا أرقام باركود فيه)", btns["collection"] is None)
called = []
w.print_panel_photos = lambda k: called.append(k)
w.columns["returns"].photos.click()
check("الزرّ يطبع لوحته", called == ["returns"], called)
w.run_mode("report")
app.processEvents()
check("ويبقى ظاهراً في وضع «تقرير»",
      w.columns["sales"].photos.isVisible() and not w.columns["sales"].toggle.isVisible())

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
