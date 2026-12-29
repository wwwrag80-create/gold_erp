"""يبني موقع ÀUR (رابط نسخة الآيفون) في مجلدٍ واحد يُنشر كما هو (Cloudflare Pages، وNetlify قبله):

    python3 mobile/tools/build_site.py OUT_DIR

- الجذر: صفحة التثبيت (mobile/site/index.html) وسياسة الخصوصية وملفا ads.txt/app-ads.txt.
- app/: التطبيق نفسه (mobile/web) يعمل من الشاشة الرئيسية وبلا إنترنت؛ sw.js يُكتب فيه رقم
  الإصدار وقائمة الملفات (فيُنزَّل الإصدار الجديد وينتظر «حدّث الآن»).
- _worker.js و_routes.json: إحصاءات الاستخدام (mobile/site/_worker.js) — /api/p و/stats — والنسخة السحابية
  لرابط المدير في برنامج الكمبيوتر: /api/m و/m/c/* (صفحتها m/ من mobile/site/link).
- تطبيق أندرويد: آخر إصدارٍ منشور (mobile/dist/versions.json) يُنسخ إلى الموقع باسم AUR.apk. وحين يُنشر
  في Google Play (site/config.json ← "play_live": true) يصير زرّ أندرويد رابط المتجر، والملف بديلاً تحته.
"""
import hashlib
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]           # mobile/


def moved_site(out: Path, to: str) -> None:
    """الموقع انتقل (site/config.json ← moved_to): كل رابطٍ قديم يُحوَّل إلى مكانه نفسه في الموقع الجديد —
    تحويلٌ من الخادم (301) فلا صفحة تُعرض هنا، ولا شعار استضافة."""
    to = to.rstrip("/")
    (out / "_redirects").write_text(f"/*  {to}/:splat  301!\n", encoding="utf-8")
    (out / "index.html").write_text(
        f'<!doctype html><meta charset="utf-8"><meta http-equiv="refresh" content="0;url={to}/">'
        f'<title>ÀUR</title><a href="{to}/">ÀUR</a>\n', encoding="utf-8")
    print(f"✔ {out} — تحويلٌ إلى {to}")


def manager_link(m: Path) -> None:
    """رابط المدير في برنامج الكمبيوتر (site/link): صفحة الفتح /m/ وعاملها /m/sw.js — يفتحان جهاز البرنامج
    إن كان يعمل، وإلا آخر نسخةٍ سحابية منه."""
    src = ROOT / "site" / "link"
    t = {n: (src / n).read_text(encoding="utf-8") for n in ("mc.js", "look.js", "sw.js", "open.html")}
    assert "</script" not in t["mc.js"] and t["open.html"].count("/*MC_JS*/") == 1
    assert t["sw.js"].count("/*MC_JS*/") == 1 and t["sw.js"].count("/*LOOK_JS*/") == 1
    m.mkdir()
    ver = hashlib.sha256("".join(t.values()).encode("utf-8")).hexdigest()[:12]
    sw = t["sw.js"].replace("/*MC_JS*/", t["mc.js"]).replace("/*LOOK_JS*/", t["look.js"])
    assert 'const VERSION = "dev";' in sw
    (m / "sw.js").write_text(sw.replace('const VERSION = "dev";', f'const VERSION = "{ver}";'), encoding="utf-8")
    (m / "index.html").write_text(t["open.html"].replace("/*MC_JS*/", t["mc.js"]), encoding="utf-8")


def main(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    cfg = json.loads((ROOT / "site" / "config.json").read_text(encoding="utf-8"))
    # على Netlify (المكان القديم) بعد الانتقال: تحويلٌ وحده. والمكان الجديد يُبنى كاملاً كالعادة
    if cfg.get("moved_to") and os.environ.get("NETLIFY") == "true":
        moved_site(out, cfg["moved_to"])
        return
    ver = json.loads((ROOT / "web" / "version.json").read_text(encoding="utf-8"))
    dist = json.loads((ROOT / "dist" / "versions.json").read_text(encoding="utf-8"))
    apk = dist[-1]
    apk_url = "AUR.apk"     # ملف أندرويد من الموقع نفسه — رابطٌ واحد للجميع

    # التطبيق
    app = out / "app"
    shutil.copytree(ROOT / "web", app)
    files = sorted(p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file() and p.name != "sw.js")
    # بصمة الملفات: أي تغييرٍ فيها = نسخةٌ جديدة تصل الآيفون («يوجد تحديث جديد»)
    h = hashlib.sha256()
    for f in files:
        h.update(f.encode()); h.update((app / f).read_bytes())
    sw = (app / "sw.js").read_text(encoding="utf-8")
    assert 'const VERSION = "dev";' in sw and "const FILES = [];" in sw
    sw = sw.replace('const VERSION = "dev";', f'const VERSION = {json.dumps(ver["name"] + "-" + h.hexdigest()[:10])};')
    sw = sw.replace("const FILES = [];", "const FILES = " + json.dumps(["./"] + files, ensure_ascii=False) + ";")
    (app / "sw.js").write_text(sw, encoding="utf-8")

    # الصفحات — أندرويد: ملف التثبيت، أو Google Play حين يُنشر فيه (site/config.json: play_live)
    keep, drop = ("play", "apk") if cfg.get("play_live") else ("apk", "play")
    for name in ("index.html", "privacy.html"):
        html = (ROOT / "site" / name).read_text(encoding="utf-8")
        html = re.sub(rf"<!--{drop}-->.*?<!--/{drop}-->", "", html, flags=re.S)
        html = html.replace(f"<!--{keep}-->", "").replace(f"<!--/{keep}-->", "")
        html = (html.replace("{{APK_URL}}", apk_url).replace("{{APK_VERSION}}", apk["version"])
                .replace("{{WEB_VERSION}}", ver["name"]).replace("{{PLAY_URL}}", cfg["play_url"]))
        assert "{{" not in html, name
        (out / name).write_text(html, encoding="utf-8")
    for name in ("ads.txt", "app-ads.txt"):
        shutil.copy(ROOT / "site" / name, out / name)
    shutil.copy(ROOT / "dist" / apk["file"], out / "AUR.apk")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    # إحصاءات الاستخدام (Cloudflare): خادمٌ صغير — /api/p (يستقبل من التطبيق) و/stats (لوحة
    # المالك) — ولرابط المدير: /api/m و/m/c/*. وكل ما عداهما يبقى ملفاتٍ ثابتة لا يمرّ به (_routes.json)
    worker = (ROOT / "site" / "_worker.js").read_text(encoding="utf-8")
    dash = (ROOT / "site" / "stats_dash.js").read_text(encoding="utf-8")
    assert worker.count('"/*DASH_JS*/"') == 1 and "</script" not in dash
    # نصّ اللوحة سلسلةٌ داخل الخادم (لا شيفرةٌ تُعاد صياغتها عند تجميعه على Cloudflare)
    (out / "_worker.js").write_text(worker.replace('"/*DASH_JS*/"', json.dumps(dash, ensure_ascii=False)),
                                    encoding="utf-8")
    (out / "_routes.json").write_text(json.dumps(
        {"version": 1, "include": ["/api/p", "/stats", "/stats/*", "/api/m", "/m/c/*"], "exclude": []}),
        encoding="utf-8")
    manager_link(out / "m")
    # Netlify: نوع ملف التطبيق الصحيح، وعامل الخدمة يُفحص كل مرة (فيصل التحديث فوراً)
    (out / "_headers").write_text(
        "/app/manifest.webmanifest\n  Content-Type: application/manifest+json\n"
        "/app/sw.js\n  Cache-Control: no-cache\n"
        "/m/*\n  Cache-Control: no-cache\n  X-Frame-Options: DENY\n  X-Robots-Tag: noindex\n"
        "  Referrer-Policy: no-referrer\n  X-Content-Type-Options: nosniff\n", encoding="utf-8")
    print(f"✔ {out} — الويب {ver['name']} · أندرويد {apk['version']} · {len(files)} ملفاً في app/")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "site-out"))
