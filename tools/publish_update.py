# -*- coding: utf-8 -*-
"""نشر حزمة تحديث على السحابة.

    python tools/publish_update.py

يبني الحزمة، يرفعها إلى مساحة التخزين، ثم ينشر بيان `latest.json`
الذي يقرأه كل عميل فيرى الإشعار.

**ترتيب الخطوات مقصود**: تُرفع الحزمة **أولاً** ثم البيان. لو نُشر
البيان قبل اكتمال رفع الحزمة، لرأى العملاء إشعاراً برابط لا يعمل.

5.12.98: التحديث يوقَّع بمفتاح جهاز المدير. من جهازٍ آخر يُوضع رمز الاسترداد في
متغيّر البيئة `UPDATE_SIGN_KEY` — وبلا الرمز لا يُنشر شيء إن كانت الأجهزة تنتظره.

يحتاج مفتاح الخدمة (`SUPABASE_SERVICE_KEY`) — لا يُوزَّع مع النظام
ولا يُخزَّن فيه؛ يُقرأ من متغيّر البيئة عند النشر فقط.

5.12.33 (النشر من GitHub — `.github/workflows/publish-update.yml`):
* لا يُنشر إصدارٌ منشورٌ أصلاً أو أقدم منه (خطأٌ في الرقم لا يُعيد العملاء
  إلى الوراء ولا يزعجهم بالتحديث نفسه مرتين).
* **المساحة**: تبقى في التخزين آخر حزمتين فقط (`--keep`) — كل حزمة ~16 م.ب،
  فلا يتجاوز التحديث 35 م.ب تقريباً من مساحة الحساب مهما كثرت الإصدارات.
* بعد النشر يُقرأ البيان العام وتُحمَّل الحزمة وتُطابَق بصمتها — كما يفعل
  برنامج كل مصنع — فلا يُعلن «تم» إلا وهو يعمل فعلاً.
"""
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

BUCKET = "app-updates"
MANIFEST = "latest.json"


def _cfg():
    """يقرأ إعدادات السحابة من القارئ المركزي (.env) مباشرةً.

    فلا يحتاج المستخدم ضبط أي متغيّر بيئة يدوياً — الإعدادات
    الموجودة في `.env` تكفي للنشر.
    """
    from core import app_config
    url = (app_config.supabase_url() or "").strip().rstrip("/")
    key = (app_config.supabase_service_key()
           or os.environ.get("SUPABASE_SERVICE_KEY") or "").strip()
    if not url:
        raise SystemExit(
            "SUPABASE_URL غير موجود.\n"
            "افتح ملف .env وتأكد من وجود السطر:\n"
            "    SUPABASE_URL=https://xxxx.supabase.co")
    if not key:
        raise SystemExit(
            "SUPABASE_SERVICE_KEY غير موجود.\n"
            "افتح ملف .env وتأكد من وجود السطر:\n"
            "    SUPABASE_SERVICE_KEY=<مفتاح service_role>\n\n"
            "تجده في: Supabase ← Settings ← API ← service_role")
    return url, key


# 5.12.34: النشر نفسه في `services.update_publish` — يستعمله زرّ «📤 نشر التحديث
# لكل المصانع» في برنامج المدير وهذا الملف (سطر الأوامر و GitHub) معاً
from services.update_publish import (published, prune, verify,  # noqa: E402,F401
                                     publish_package, _vt)


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--keep", type=int, default=2,
                    help="عدد حزم التحديث التي تبقى في التخزين")
    ap.add_argument("--force", action="store_true",
                    help="انشر ولو كان الإصدار نفسه منشوراً")
    args = ap.parse_args(argv)
    url, key = _cfg()
    from tools.make_update import _version
    want = str(_version())
    cur = published(url)
    if cur and not args.force and _vt(cur.get("version")) >= _vt(want):
        raise SystemExit(
            f"الإصدار المنشور {cur.get('version')} ليس أقدم من {want} — "
            "لا يُنشر شيء (ارفع رقم الإصدار أولاً)")

    print("بناء الحزمة…")
    from tools.make_update import build
    r = build(str(ROOT.parent))
    print(f"  الإصدار {r['version']} · {r['files']} ملف · "
          f"{r['size_mb']} ميجابايت")
    try:
        res = publish_package(r["path"], url, key, keep=args.keep,
                              force=args.force, require_running=False,
                              on_step=lambda t: print("  " + t))
    except ValueError as e:
        raise SystemExit(str(e))
    if res["removed"]:
        print(f"  ✔ حُذفت الحزم القديمة: {', '.join(res['removed'])}")
    if res.get("warn"):
        print(f"  ⚠ {res['warn']}")
    print(f"  مساحة التحديثات الآن ≈ {res['left'] / 1048576:.1f} ميجابايت")
    print(f"  ✔ البيان والحزمة ({res['size'] / 1048576:.1f} م.ب) ببصمتها")
    print("=" * 56)
    print("  تم النشر — كل برنامجٍ يرى «يتوفّر تحديث جديد» خلال ساعة")
    print("=" * 56)
    print(f"  البيان: {url}/storage/v1/object/public/app-updates/latest.json")


if __name__ == "__main__":
    main()
