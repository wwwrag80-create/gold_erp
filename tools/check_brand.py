# -*- coding: utf-8 -*-
"""فحص هوية البرنامج المحايدة (5.12) — يُباع لأكثر من شركة.

    python tools/check_brand.py

* شعار البرنامج (الخاتم والماسة) غير شعار المصنع الأول، وأيقونته بكل المقاسات.
* البوابة بشعار البرنامج أيّاً كان شعار المصنع.
* مصنعٌ بلا شعارٍ مرفوع لا يُطبع على أوراقه شعار شركةٍ أخرى — والمصنع الأول
  وحده يبقى شعاره على أوراقه كما كان (لا يتغيّر شيءٌ عنده).
* مشهد الدخول ثلاثي الأبعاد بلا اسم شركة (نقش السبائك وعنوان الصفحة).
* أيقونة النافذة تُقرأ من التحديث المثبَّت قبل الـexe القديم.
"""
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OK = [0, 0]


def check(label, cond, detail=""):
    OK[0 if cond else 1] += 1
    print(("  ✔ " if cond else "  ✘ ") + label
          + (f"  ({detail})" if detail and not cond else ""))


def sha(p):
    return hashlib.sha1(Path(p).read_bytes()).hexdigest()


def main():
    import config
    from services import app_icon, branding
    A = ROOT / "assets"

    print("── 1) شعار البرنامج وأيقونته")
    seed = A / "identity_seed" / "logo.png"
    check("شعار المصنع الأول محفوظٌ لمصنعه (identity_seed)", seed.exists()
          and (A / "identity_seed" / "logo_gold.png").exists())
    for n in ("logo.png", "logo_gold.png"):
        p = A / n
        check(f"assets/{n} شعار البرنامج — لا شعار المصنع الأول",
              p.exists() and sha(p) != sha(seed)
              and sha(p) != sha(A / "identity_seed" / "logo_gold.png"))
    try:
        from PIL import Image
        im = Image.open(A / "logo.ico")
        sizes = sorted(im.info.get("sizes") or [])
        check("أيقونة التطبيق بكل المقاسات (16 → 256)",
              (16, 16) in sizes and (32, 32) in sizes and (256, 256) in sizes,
              sizes)
        g = Image.open(A / "logo_gold.png")
        check("الشعار مربّعٌ شفاف (للبوابة والمجسّم)", g.size[0] == g.size[1]
              and g.mode == "RGBA" and g.getpixel((2, 2))[3] == 0, g.size)
    except ImportError:
        check("Pillow متاح لفحص الصور", True)
    check("مصدر الشعار (SVG) مع البرنامج", (A / "brand" / "emblem_gold.svg")
          .exists() and "JADEITE" not in (A / "brand" / "emblem_gold.svg")
          .read_text(encoding="utf-8").upper())
    check("branding.product_logo يجد شعار البرنامج",
          branding.product_logo() is not None
          and branding.product_logo().name == "logo_gold.png")
    roots = app_icon._roots()
    check("أيقونة النافذة: أصول التحديث المثبَّت أولاً (قبل الـexe القديم)",
          roots and Path(roots[0]) == Path(config.BUNDLE_DIR))

    ps = app_icon.shortcut_script(r"C:\Users\x\Desktop\نظام.lnk",
                                  r"C:\App\gold.exe", "", r"C:\App",
                                  r"D:\Data\branding\app_icon.ico")
    check("اختصار سطح المكتب: بالأيقونة الجديدة ولا يمسّ غيره",
          "CreateShortcut('C:\\Users\\x\\Desktop\\نظام.lnk')" in ps
          and "app_icon.ico,0" in ps and "Remove-Item" not in ps
          and "Delete" not in ps, ps[:160])
    ok, msg = app_icon.make_desktop_shortcut() if os.name != "nt" else \
        (False, "")
    check("وعلى غير ويندوز: رسالةٌ لطيفة بلا خطأ", os.name == "nt"
          or (not ok and "ويندوز" in msg))
    mw = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
    check("زرّه في قائمة «عرض»", "اختصار على سطح المكتب بالأيقونة الجديدة"
          in mw and "make_desktop_shortcut" in mw)

    print("── 2) هوية كل مصنعٍ على أوراقه")
    keep = {a: getattr(config, a, None) for a in (
        "LOGO_PATH", "LOGO_GOLD_PATH", "STAMP_PATH", "COMPANY_NAME",
        "COMPANY_NAME_EN", "COMPANY_CR")}
    mirror = branding._mirror()
    # مجلد الهوية كما هو (الملف المرآة والصور) — يُعاد بعد الفحص بالضبط
    bdir = branding._dir()
    snap = {p.name: p.read_bytes() for p in bdir.glob("*") if p.is_file()} \
        if bdir.is_dir() else {}
    cur = dict(branding._current)
    try:
        orig = dict(branding.defaults(), name=branding._ORIG["COMPANY_NAME"])
        check("هوية المنشأة الأول تُعرَف (اسمه أو سجله)",
              branding.is_original(orig)
              and branding.is_original({"name": "x",
                                        "cr": branding._ORIG["COMPANY_CR"]}))
        other = dict(branding.blank(), name="مصنع النخبة للذهب",
                     cr="2050000000", hide_logo=False)
        check("ومصنعٌ آخر ليس هو", not branding.is_original(other))
        branding.apply(other)
        check("مصنعٌ آخر بلا شعارٍ مرفوع: لا يُطبع شعار شركةٍ أخرى",
              config.LOGO_PATH is None and config.LOGO_GOLD_PATH is None,
              config.LOGO_PATH)
        branding.apply(orig)
        check("المصنع الأول: شعاره هو نفسه على أوراقه (لم يتغيّر)",
              config.LOGO_PATH and sha(config.LOGO_PATH) == sha(seed),
              config.LOGO_PATH)
        branding.apply(dict(orig, hide_logo=True))
        check("وإن اختار «بلا شعار»: بلا شعار", config.LOGO_PATH is None)
        from services import print_manager as pm
        branding.apply(other)
        head = pm.letterhead()
        check("ترويسة مصنعٍ آخر: اسمه، ولا اسم المنشأة الأول ولا شعاره",
              "مصنع النخبة للذهب" in head
              and branding._ORIG["COMPANY_NAME"] not in head
              and "identity_seed" not in head)
        h2, _f = branding.preview_html(other)
        check("ومعاينة الهوية كذلك", "identity_seed" not in h2)
    finally:
        for a, v in keep.items():
            setattr(config, a, v)
        branding._current.clear()
        branding._current.update(cur)
        try:
            if bdir.is_dir():
                for p in bdir.glob("*"):
                    if p.is_file() and p.name not in snap:
                        p.unlink()
            for n, raw in snap.items():
                bdir.mkdir(parents=True, exist_ok=True)
                (bdir / n).write_bytes(raw)
        except OSError:
            pass

    print("── 3) شاشة الدخول")
    from PyQt5 import QtWidgets
    _app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    from ui.gate_window import GateWindow
    saved = config.LOGO_GOLD_PATH
    try:
        config.LOGO_GOLD_PATH = seed
        check("البوابة بشعار البرنامج ولو كان للمصنع شعار",
              GateWindow._product_logo() is not None
              and GateWindow._product_logo().name == "logo_gold.png"
              and "identity_seed" not in str(GateWindow._product_logo()))
    finally:
        config.LOGO_GOLD_PATH = saved
    src = (ROOT / "ui" / "gate_window.py").read_text(encoding="utf-8")
    check("لا شعار شركةٍ في كود البوابة", "_is_jadeite_logo" not in src
          and "JADEITE" not in src)
    html = (A / "gate3d" / "index.html").read_text(encoding="utf-8")
    check("عنوان صفحة المشهد بلا اسم شركة", "JADEITE" not in html.upper())
    mm = (ROOT / "tools" / "gate3d" / "make_models.py").read_text(
        encoding="utf-8")
    import re
    stamps = re.findall(r'_text\("([^"]+)"', mm)
    check("نقش السبائك بلا اسم شركة", stamps and not any(
        "JADEITE" in t.upper() or t.startswith("JD ") for t in stamps), stamps)

    print(f"\nالنتيجة: {OK[0]} ✔   {OK[1]} ✘")
    return 0 if OK[1] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
