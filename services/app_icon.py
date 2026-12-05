# -*- coding: utf-8 -*-
"""أيقونة التطبيق — بمسار موثوق وهوية ويندوز صحيحة.

**لماذا لم تظهر الأيقونة**: سببان مستقلان:

1. **مسار الأصول داخل الـexe**: PyInstaller بوضع `--onefile` يفكّ
   الملفات في مجلد مؤقّت، ومساره في `sys._MEIPASS` لا في مجلد
   التطبيق. البحث في `BASE_DIR` وحده يفشل داخل الـexe.

2. **هوية شريط المهام**: ويندوز يجمع النوافذ في شريط المهام بحسب
   `AppUserModelID`. بلا ضبطه يرث التطبيق هوية مُفسّر بايثون، فيعرض
   شريط المهام أيقونة بايثون مهما ضبطنا أيقونة النافذة.
"""
import os
import sys
from pathlib import Path

APP_ID = "TreeSoft.Jadeite.GoldERP.1"
ICON_NAMES = ("logo.ico", "logo.png", "logo.jpg")


def _roots():
    """كل الأماكن المحتملة للأصول — بترتيب الأولوية."""
    out = []
    # 0) 5.12: أصول البرنامج الحالية (مجلد التحديث المثبَّت بالزر أولاً) —
    #    وإلا بقيت أيقونة النافذة من الـexe القديم بعد التحديث
    try:
        import config
        out.append(Path(config.BUNDLE_DIR))
    except Exception:
        pass
    # 1) مجلد فكّ الـexe (onefile)
    mei = getattr(sys, "_MEIPASS", None)
    if mei:
        out.append(Path(mei))
    # 2) مجلد الملف التنفيذي (onedir أو بجواره)
    try:
        out.append(Path(sys.executable).parent)
    except Exception:
        pass
    # 3) مجلد المشروع
    try:
        import config
        out.append(Path(config.BASE_DIR))
    except Exception:
        pass
    # 4) مجلد هذا الملف
    out.append(Path(__file__).resolve().parent.parent)
    return out


def icon_path():
    """أول أيقونة موجودة فعلاً — أو None."""
    for root in _roots():
        for sub in ("assets", ""):
            for name in ICON_NAMES:
                p = root / sub / name if sub else root / name
                try:
                    if p.exists():
                        return p
                except Exception:
                    continue
    return None


def set_windows_app_id(app_id=APP_ID):
    """يضبط هوية التطبيق في ويندوز — بدونها يعرض شريط المهام أيقونة
    بايثون بدل أيقونتنا."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            app_id)
        return True
    except Exception:
        return False


def apply(app=None, window=None):
    """يضبط الأيقونة على التطبيق والنافذة معاً.

    ضبطها على التطبيق وحده لا يكفي: بعض النوافذ (الحوارات ونافذة
    الدخول) تُنشأ قبل ذلك أو تتجاهله، فنضبطها على النافذة أيضاً.
    """
    set_windows_app_id()
    p = icon_path()
    if p is None:
        return None
    try:
        from PyQt5 import QtGui
        ico = QtGui.QIcon(str(p))
        if ico.isNull():
            return None
        if app is not None:
            app.setWindowIcon(ico)
        if window is not None:
            window.setWindowIcon(ico)
        return str(p)
    except Exception:
        return None


# ══════════════════════════════════════════════════════════════════
#  5.12: اختصار سطح المكتب بأيقونة البرنامج الجديدة
# ══════════════════════════════════════════════════════════════════
#
# أيقونة الملف التنفيذي محفورةٌ فيه عند بنائه، فتبقى أيقونة الاختصار القديم
# كما هي بعد التحديث (النافذة وشريط المهام يتبدّلان وحدهما). هذا يصنع
# اختصاراً جديداً على سطح المكتب بالأيقونة الجديدة — بطلب المستخدم وحده،
# ولا يمسّ أي اختصارٍ قائم. الأيقونة تُنسخ إلى مجلد البيانات الدائم فلا
# تضيع مع التحديث التالي.

SHORTCUT_NAME = "نظام محاسبة الذهب"


def _stable_icon():
    """نسخةٌ من الأيقونة في مجلد البيانات الدائم — أو None."""
    src = icon_path()
    if src is None or src.suffix.lower() != ".ico":
        return None
    try:
        import config
        import shutil
        dst = Path(config.BASE_DIR) / "branding" / "app_icon.ico"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        return dst
    except Exception:
        return src


def shortcut_script(lnk, target, args, workdir, icon):
    """سكربت PowerShell يصنع الاختصار (يُختبر نصّه على غير ويندوز)."""
    def q(s):
        return "'" + str(s).replace("'", "''") + "'"
    return ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut("
            f"{q(lnk)});$s.TargetPath={q(target)};$s.Arguments={q(args)};"
            f"$s.WorkingDirectory={q(workdir)};"
            f"$s.IconLocation={q(str(icon) + ',0')};"
            f"$s.Description={q(SHORTCUT_NAME)};$s.Save()")


def make_desktop_shortcut():
    """(نجح؟، رسالة) — اختصارٌ جديد على سطح المكتب بأيقونة البرنامج."""
    if os.name != "nt":
        return False, "الاختصار يُصنع على ويندوز وحده."
    icon = _stable_icon()
    if icon is None:
        return False, "لم تُوجد أيقونة البرنامج."
    if getattr(sys, "frozen", False):
        target, args = sys.executable, ""
        workdir = str(Path(sys.executable).parent)
    else:
        main = Path(__file__).resolve().parent.parent / "main.py"
        exe = Path(sys.executable)
        pw = exe.with_name("pythonw.exe")
        target, args = str(pw if pw.exists() else exe), f'"{main}"'
        workdir = str(main.parent)
    try:
        import base64
        import subprocess
        desk = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Environment]::GetFolderPath('Desktop')"],
            capture_output=True, text=True, timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        desk = (desk.stdout or "").strip() or str(Path.home() / "Desktop")
        lnk = Path(desk) / f"{SHORTCUT_NAME}.lnk"
        ps = shortcut_script(lnk, target, args, workdir, icon)
        enc = base64.b64encode(ps.encode("utf-16-le")).decode("ascii")
        r = subprocess.run(
            ["powershell", "-NoProfile", "-EncodedCommand", enc],
            capture_output=True, text=True, timeout=30,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not lnk.exists():
            return False, "تعذّر صنع الاختصار: " + (r.stderr or "").strip()[:200]
        return True, (f"صُنع على سطح المكتب اختصار «{SHORTCUT_NAME}» بالأيقونة "
                      "الجديدة. يمكنك حذف الاختصار القديم إن أردت.")
    except Exception as ex:
        return False, f"تعذّر صنع الاختصار: {ex}"
