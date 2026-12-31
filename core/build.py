# -*- coding: utf-8 -*-
"""بناء النسخة التنفيذية (.exe) لنظام جاديت.

ينتج ملفين في `dist/gold_erp/`:
  * `gold_erp.exe`  — التطبيق الرئيسي
  * `updater.exe`   — برنامج التحديث المستقل

الاستخدام:
    pip install pyinstaller
    python build.py               # بناء كامل
    python build.py --clean       # حذف مخلفات البناء أولاً
    python build.py --onefile     # ملف واحد (أبطأ إقلاعاً: يُفكّ مع كل تشغيل)

نسخة المجلد (الافتراضية، 5.11.1) لا تُفكّ مع كل تشغيل — فلا شاشة سوداء
ولا «لا يستجيب» في أول ثوانيها، وبرنامج الحماية يفحص ملفّاتها مرةً واحدة.
    python build.py --console     # نسخة تشخيص بنافذة سوداء تُظهر أي خطأ
                                  # (gold_erp_debug.exe)
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# ══ جذر المشروع في مسار الاستيراد ══
# `MAKE_EXE.bat` يشغّل `python core\build.py`، فيكون مسار الاستيراد
# الأول هو مجلد core/ لا جذر المشروع — فيفشل استيراد وحداته هنا.
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DIST = ROOT / "dist"
BUILD = ROOT / "build"
OUT = DIST / "gold_erp"

APP_NAME = "gold_erp"
ICON = ROOT / "assets" / "logo.ico"

# ملفات ومجلدات تُرفَق مع التطبيق (بيانات لا كود)
DATA = [
    ("assets", "assets"),
    ("migrations", "migrations"),
    ("cloud", "cloud"),
]

# وحدات يستوردها النظام ديناميكياً فلا يكتشفها PyInstaller وحده
# وحدات تُستورد ديناميكياً فلا يكتشفها PyInstaller وحده.
# نقصان أيٍّ منها يجعل الـexe يفشل صامتاً عند تسجيل الدخول.
HIDDEN = [
    "PyQt5.QtPrintSupport", "PyQt5.QtSvg", "PyQt5.QtNetwork", "sqlite3",
    "gzip", "urllib.request", "urllib.parse", "urllib.error",
    "services.migrations", "services.licensing", "services.storage",
    "services.tenant", "services.cloud_auth", "services.branding",
    "services.sync_queue", "services.auth", "services.audit",
    "ui.backups_dialog", "ui.factory_identity_dialog",
    "app_config", "core.app_config", "core.config",
    "qrcode", "PIL", "barcode",
    # مُحمِّل التحديثات بالزر (4.55) — يُقرأ قبل أي وحدة أخرى
    "code_overlay",
]

# ══ مكتبات بايثون القياسية تُضمّ كلها تحسّباً للتحديثات (4.55) ══
# التحديث بالزر يحمل كوداً جديداً لا مكتبات: إن احتاج كودٌ لاحق وحدةً
# قياسية لم يستعملها كود يوم البناء لما وجدها في الـexe. فتُضمّ هنا
# مسبقاً — وفحصُ ما قبل التثبيت يكشف أي نقصٍ آخر ويرفض التحديث.
STDLIB_EXTRA = [
    "html", "html.parser", "zlib", "gzip", "bz2", "lzma", "zipfile",
    "tarfile", "csv", "difflib", "statistics", "decimal", "fractions",
    "secrets", "hmac", "hashlib", "uuid", "base64", "binascii",
    "bisect", "heapq", "textwrap", "unicodedata", "calendar", "locale",
    "glob", "fnmatch", "tempfile", "shutil", "queue", "threading",
    "concurrent.futures", "dataclasses", "enum", "typing", "functools",
    "itertools", "collections", "json", "re", "string", "struct",
    "pickle", "copy", "pprint", "logging", "logging.handlers",
    "traceback", "platform", "subprocess", "webbrowser", "socket",
    "socketserver", "selectors", "ipaddress", "ssl", "http.client",
    "http.server", "http.cookies", "email", "email.message",
    "email.utils", "mimetypes", "xml.etree.ElementTree", "xml.dom.minidom",
    "sqlite3", "ctypes", "ctypes.wintypes", "wave", "array", "io",
    "contextlib", "weakref", "inspect", "ast", "tokenize", "random",
    "math", "cmath", "numbers", "datetime", "zoneinfo", "time",
    "smtplib", "imaplib", "ftplib", "urllib.request", "urllib.parse",
    "urllib.error", "configparser", "argparse", "getpass", "codecs",
    "encodings.idna", "colorsys", "operator", "abc", "graphlib",
]


def _sep():
    return ";" if sys.platform.startswith("win") else ":"


def _clean():
    for d in (DIST, BUILD):
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
    for spec in ROOT.glob("*.spec"):
        spec.unlink(missing_ok=True)
    print("✔ نُظّفت مخلفات البناء السابقة")


def _common_args(onefile, console=False):
    # نسخة التشخيص بنافذة سوداء: أي خطأ يمنع الإقلاع يُقرأ فيها مباشرة
    args = ["--noconfirm", "--clean",
            "--console" if console else "--windowed",
            "--distpath", str(DIST), "--workpath", str(BUILD),
            "--specpath", str(ROOT)]
    args.append("--onefile" if onefile else "--onedir")
    if ICON.exists():
        args += ["--icon", str(ICON)]
    return args + _manifest_args()


def _bundled_env():
    """يُجهّز ملف .env مُصفّى للإرفاق داخل الـexe.

    يُرفق **الرابط والمفتاح العام فقط** — وهما مصمَّمان للنشر ومحميّان
    بسياسات RLS. أما مفتاح الخدمة وكلمة مرور القاعدة فلا يُرفقان
    إطلاقاً، فمن يفكّ الـexe لا يجد فيهما شيئاً خطيراً.
    """
    import tempfile
    try:
        import app_config
        url = app_config.supabase_url()
        pub = app_config.supabase_key()
    except Exception:
        url = pub = ""
    if not (url and pub):
        print("")
        print("  [ERROR] Cloud settings are missing in .env")
        print("          Open .env and fill these two lines:")
        print("              SUPABASE_URL=https://xxxx.supabase.co")
        print("              SUPABASE_PUBLISHABLE_KEY=sb_publishable_...")
        print("          Without them factory accounts cannot sign in.")
        print("")
        raise SystemExit(1)
    d = Path(tempfile.mkdtemp(prefix="jadeite_env_"))
    (d / ".env").write_text(
        f"SUPABASE_URL={url}\nSUPABASE_PUBLISHABLE_KEY={pub}\n",
        encoding="utf-8")
    print(f"  [OK] Cloud settings bundled: {url}")
    return d / ".env"


# ══ المقاس الحقيقي من أول لحظة (5.12.116) ══
# الإعلان داخل ملف البرنامج نفسه: ويندوز يقرؤه قبل أن يعمل أي سطر — فتُرسم
# البوابة والنظام بنقاط الشاشة الحقيقية مهما كان التكبير (125% ·
# 150% · 200%)، بدل نافذةٍ يمطّها ويندوز بنفسه. الوضع نفسه الذي تضبطه Qt.
MANIFEST = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{e2011457-1546-43c5-a5fe-008deee3d3f0}"/>
      <supportedOS Id="{35138b9a-5d96-4fbd-8e2d-a2440225f93a}"/>
      <supportedOS Id="{4a2f28e3-53b9-4441-ba9c-d69d4a4a6e38}"/>
      <supportedOS Id="{1f676c76-80e1-4239-95bb-83d0f6d0da78}"/>
      <supportedOS Id="{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}"/>
    </application>
  </compatibility>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitor</dpiAwareness>
      <longPathAware xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">true</longPathAware>
    </windowsSettings>
  </application>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
</assembly>
"""


def _manifest_args():
    if not sys.platform.startswith("win"):
        return []
    import tempfile
    p = Path(tempfile.mkdtemp(prefix="jadeite_manifest_")) / "gold_erp.xml"
    p.write_text(MANIFEST, encoding="utf-8")
    return ["--manifest", str(p)]


# ══ مكتبة الواجهات الحديثة (4.69) ══
# QFluentWidgets تحمل أنماطها وأيقوناتها داخل وحدة موارد، وتستورد على
# ويندوز وحدات pywin32 للنوافذ — فتُضمّ كلها صراحةً. وإن لم تكن مثبّتة
# على جهاز البناء يُبنى الـexe بالواجهة الكلاسيكية مع تنبيهٍ واضح.
FLUENT_PKGS = ("qfluentwidgets", "qframelesswindow", "darkdetect")
FLUENT_WIN = ("win32api", "win32con", "win32gui", "pywintypes")


def _fluent_args():
    import importlib.util as _iu
    if _iu.find_spec("qfluentwidgets") is None:
        print("  [!] مكتبة QFluentWidgets غير مثبّتة — يُبنى بالواجهة "
              "الكلاسيكية.\n      للواجهة الحديثة: "
              "python -m pip install \"PyQt-Fluent-Widgets==1.11.3\"")
        return []
    out = []
    for pkg in FLUENT_PKGS:
        if _iu.find_spec(pkg) is not None:
            out += ["--collect-all", pkg]
    if sys.platform.startswith("win"):
        for mod in FLUENT_WIN:
            if _iu.find_spec(mod) is not None:
                out += ["--hidden-import", mod]
    print("  ✔ الواجهة الحديثة (QFluentWidgets) تُضمّ في الـexe")
    return out


# ══ مشهد الدخول ثلاثي الأبعاد (5.3) ══
# يُرسم بمحرّك Chromium المدمج في Qt (PyQtWebEngine) من ملفّات assets/gate3d
# المحلّية. وبلا المكتبة على جهاز البناء يُبنى الـexe بالمقطع المصوَّر القديم
# مكانه — يعمل كاملاً، فقط بلا المشهد الحيّ.
WEBENGINE = ("PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngineCore",
             "PyQt5.QtWebChannel", "PyQt5.QtQuickWidgets")


def _webengine_args():
    import importlib.util as _iu
    try:
        ok = _iu.find_spec("PyQt5.QtWebEngineWidgets") is not None
    except Exception:
        ok = False
    if not ok:
        print("  [!] PyQtWebEngine غير مثبّتة — مشهد الدخول ثلاثي الأبعاد لن "
              "يُضمّ (يظهر المقطع المصوَّر بدلاً منه).\n      لضمّه: "
              "python -m pip install PyQtWebEngine==5.15.7")
        return []
    out = []
    for mod in WEBENGINE:
        out += ["--hidden-import", mod]
    print("  ✔ مشهد الدخول ثلاثي الأبعاد (QtWebEngine) يُضمّ في الـexe")
    return out


def drop_old_ssl(folder):
    """مكتبة تشفيرٍ واحدة في البناء: التي يستعملها بايثون (5.12.134).

    أداة البناء تضمّ معها مكتباتٍ قديمة لأن Qt **قد** يطلبها للاتصال — ولا
    يتصل البرنامج بـQt أبداً (`urllib` وحده)، فهي ملفاتٌ قديمة بلا عمل. ومعها
    مشغّل PostgreSQL في Qt ومكتبته (تلتقطها من جهاز البناء): بياناتنا SQLite."""
    import re
    keep = {p.name.lower() for p in (Path(sys.base_prefix) / "DLLs").glob(
        "lib*.dll")}
    for f in list(Path(folder).rglob("*.dll")):
        if re.match(r"(lib(crypto|ssl)-|libeay|ssleay|libpq\.|qsqlpsql\.)",
                    f.name, re.I) \
                and f.name.lower() not in keep:
            f.unlink()
            print(f"  - {f.name}: لا يستعملها البرنامج — حُذفت")


def build_app(onefile=False, console=False):
    _build_app(onefile, console)
    if not onefile and sys.platform.startswith("win"):
        drop_old_ssl(DIST / (APP_NAME + ("_debug" if console else "")))


def _build_app(onefile, console):
    print("── بناء التطبيق الرئيسي ──")
    name = APP_NAME + ("_debug" if console else "")
    args = [sys.executable, "-m", "PyInstaller",
            "--name", name] + _common_args(onefile, console)
    for src, dst in DATA:
        p = ROOT / src
        if p.exists():
            args += ["--add-data", f"{p}{_sep()}{dst}"]
    env_file = _bundled_env()
    if env_file:
        args += ["--add-data", f"{env_file}{_sep()}."]
    for h in HIDDEN + STDLIB_EXTRA:
        args += ["--hidden-import", h]
    # وحدات Qt التي قد يحتاجها تحديثٌ لاحق
    for h in ("PyQt5.QtSql", "PyQt5.QtMultimedia"):
        args += ["--hidden-import", h]
    # الوحدة الجديدة تُضمّ صراحةً — هي التي تُظهر أي عطل إقلاع
    args += ["--hidden-import", "services.crash_guard"]
    # ضمّ كل حزم المشروع كاملةً — أضمن من الاعتماد على الاكتشاف
    for pkg in ("services", "models", "ui", "database", "core", "tools"):
        if (ROOT / pkg).is_dir():
            args += ["--collect-submodules", pkg]
    # ضمّ ملفات بيانات المكتبات (خطوط الباركود مثلاً) تحسّباً
    for pkg in ("barcode", "qrcode"):
        args += ["--collect-all", pkg]
    args += _fluent_args()
    args += _webengine_args()
    args.append(str(ROOT / "main.py"))

    # 5.12.149: بلا بطاقة بدء (`--splash`) — أول ما يُرى شاشة الدخول نفسها
    subprocess.check_call(args)
    print("✔ gold_erp.exe جاهز")


def main():
    onefile = "--onefile" in sys.argv
    console = "--console" in sys.argv
    if "--clean" in sys.argv:
        _clean()
    try:
        build_app(onefile, console)
    except FileNotFoundError:
        print("")
        print("  [ERROR] PyInstaller is NOT installed.")
        print("  Run this command then try again:")
        print("      python -m pip install pyinstaller")
        print("")
        return 1
    except subprocess.CalledProcessError as e:
        print("")
        print(f"  [ERROR] Build failed (code {e.returncode})")
        print("")
        return 1
    name = APP_NAME + ("_debug" if console else "")
    fname = f"{name}.exe" if sys.platform.startswith("win") else name
    # الملف الواحد في dist/ مباشرة، ونسخة المجلد في dist/<الاسم>/
    exe = DIST / fname if onefile else DIST / name / fname
    print("")
    print("=" * 52)
    if exe.exists():
        if onefile:
            size = exe.stat().st_size / (1024 * 1024)
        else:
            size = sum(f.stat().st_size for f in exe.parent.rglob("*")
                       if f.is_file()) / (1024 * 1024)
        print(f"  SUCCESS: {exe}  ({size:.1f} MB)")
        if not onefile:
            print("  نسخة المجلد: انسخ المجلد كله (لا الملف وحده) — "
                  "والبيانات تبقى في مكانها")
    else:
        print("  [ERROR] Output file was not created.")
        print(f"  Expected: {exe}")
        return 1
    print("=" * 52)
    return 0


if __name__ == "__main__":
    sys.exit(main())
