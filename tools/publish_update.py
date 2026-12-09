# -*- coding: utf-8 -*-
"""نشر حزمة تحديث على السحابة.

    python tools/publish_update.py

يبني الحزمة، يرفعها إلى مساحة التخزين، ثم ينشر بيان `latest.json`
الذي يقرأه كل عميل فيرى الإشعار.

**ترتيب الخطوات مقصود**: تُرفع الحزمة **أولاً** ثم البيان. لو نُشر
البيان قبل اكتمال رفع الحزمة، لرأى العملاء إشعاراً برابط لا يعمل.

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


def _upload(url, key, name, data, content_type):
    """يرفع ملفاً — يستبدل الموجود إن وُجد."""
    endpoint = f"{url}/storage/v1/object/{BUCKET}/{name}"
    req = urllib.request.Request(
        endpoint, data=data, method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "apikey": key,
            "Content-Type": content_type,
            "x-upsert": "true",
        })
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status in (200, 201)
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:300]
        except Exception:
            pass
        if e.code == 404:
            raise SystemExit(
                f"مساحة التخزين «{BUCKET}» غير موجودة.\n"
                f"أنشئها في Supabase ← Storage باسم {BUCKET} "
                f"واجعلها عامة (public).")
        raise SystemExit(f"فشل الرفع ({e.code}): {detail}")


def _vt(v):
    out = []
    for part in str(v).split("."):
        d = "".join(c for c in part if c.isdigit())
        out.append(int(d) if d else 0)
    return tuple((out + [0, 0, 0, 0])[:4])


def _get(u, key=None, timeout=60):
    h = {"Cache-Control": "no-cache"}
    if key:
        h.update({"Authorization": f"Bearer {key}", "apikey": key})
    with urllib.request.urlopen(urllib.request.Request(u, headers=h),
                                timeout=timeout) as r:
        return r.read()


def published(url):
    """البيان المنشور الآن (dict) — أو None إن لم يُنشر شيءٌ بعد."""
    try:
        return json.loads(_get(
            f"{url}/storage/v1/object/public/{BUCKET}/{MANIFEST}"
            f"?t={int(datetime.now().timestamp())}").decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):
            return None
        raise


def _api(url, key, method, path, body):
    req = urllib.request.Request(
        f"{url}/storage/v1/{path}", method=method,
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "apikey": key,
                 "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    return json.loads(raw.decode("utf-8")) if raw else None


def prune(url, key, keep=2):
    """يحذف حزم التحديث القديمة ويُبقي أحدث `keep` — (المحذوف، الحجم الباقي)."""
    items = _api(url, key, "POST", f"object/list/{BUCKET}",
                 {"prefix": "", "limit": 1000, "offset": 0}) or []
    pk = []
    for it in items:
        n = str(it.get("name") or "")
        if n.startswith("jadeite_update_") and n.endswith(".jup"):
            pk.append((_vt(n[len("jadeite_update_"):-4]), n,
                       int(((it.get("metadata") or {}).get("size")) or 0)))
    pk.sort(reverse=True)
    old = [n for _v, n, _s in pk[max(1, int(keep)):]]
    if old:
        _api(url, key, "DELETE", f"object/{BUCKET}", {"prefixes": old})
    left = sum(sz for _v, _n, sz in pk[:max(1, int(keep))])
    return old, left


def verify(url, version, sha256):
    """كما يفعل برنامج كل مصنع: يقرأ البيان العام ويحمّل الحزمة ويطابق بصمتها."""
    import hashlib
    man = published(url)
    if not man or str(man.get("version")) != str(version):
        raise SystemExit(f"التحقق فشل: البيان المنشور {man and man.get('version')}"
                         f" لا {version}")
    data = _get(f"{url}/storage/v1/object/public/{BUCKET}/{man['url']}",
                timeout=300)
    if hashlib.sha256(data).hexdigest() != sha256 or man.get("sha256") != sha256:
        raise SystemExit("التحقق فشل: بصمة الحزمة المنشورة لا تطابق")
    return len(data)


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
    pkg = Path(r["path"])
    print(f"  الإصدار {r['version']} · {r['files']} ملف · "
          f"{r['size_mb']} ميجابايت")

    # 1) الحزمة أولاً
    print("رفع الحزمة…")
    _upload(url, key, pkg.name, pkg.read_bytes(),
            "application/octet-stream")
    print(f"  ✔ {pkg.name}")

    # 2) ثم البيان — فلا يرى العميل إشعاراً برابط ناقص
    notes = ""
    for name in ("الجديد.txt", "WHATSNEW.txt"):
        p = ROOT / name
        if p.exists():
            notes = p.read_text(encoding="utf-8-sig")[:4000]
            break
    manifest = {
        "product": "Jadeite Gold ERP",
        "version": r["version"],
        "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "url": pkg.name,
        "sha256": r["sha256"],
        "size": pkg.stat().st_size,
        "notes": notes,
    }
    print("نشر البيان…")
    _upload(url, key, MANIFEST,
            json.dumps(manifest, ensure_ascii=False, indent=1)
            .encode("utf-8"),
            "application/json")
    print(f"  ✔ {MANIFEST}")

    # 3) المساحة: آخر حزمتين فقط
    gone, left = prune(url, key, args.keep)
    if gone:
        print(f"  ✔ حُذفت الحزم القديمة: {', '.join(gone)}")
    print(f"  مساحة التحديثات الآن ≈ {left / 1048576:.1f} ميجابايت")
    # 4) التحقق كما يفعل كل مصنع
    print("التحقق من النشر…")
    n = verify(url, r["version"], r["sha256"])
    print(f"  ✔ البيان والحزمة ({n / 1048576:.1f} م.ب) ببصمتها")

    pub = f"{url}/storage/v1/object/public/{BUCKET}/{MANIFEST}"
    print("=" * 56)
    print("  تم النشر — كل برنامجٍ يرى «يتوفّر تحديث جديد» خلال ساعة")
    print("=" * 56)
    print(f"  البيان: {pub}")
    print(f"  البصمة: {r['sha256'][:40]}…")


if __name__ == "__main__":
    main()
