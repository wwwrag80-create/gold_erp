# -*- coding: utf-8 -*-
"""هل كل ما يحمّله العملاء موجودٌ وسليم في مستودع التنزيلات العام؟ (5.12.98)

    python3 tools/downloads_ready.py wwwrag80-create/gold_erp_downloads

قبل إخفاء كود البرنامج يجب أن تبقى ملفات العملاء مفتوحة: البرنامج والجوال
يقرآنها من عناوين ثابتة. يفحص هذا كما يقرآن هما — بلا حساب ولا رمز — ملف
التثبيت، وأدوات البحث بالصورة، وتحديث الجوال، والإعلانات. ومعه أن المكان العام
لا كود فيه. ولا يُخفى شيء قبل أن ينجح كله.
"""
import hashlib
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"),
          flush=True)
    return cond


def get(url, digest=False):
    """البايتات (أو بصمتها) — أو None إن لم يُفتح الرابط لغير صاحبه."""
    req = urllib.request.Request(url, headers={"User-Agent": "gold-erp-check"})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            if not digest:
                return r.read()
            h = hashlib.sha256()
            for b in iter(lambda: r.read(1 << 20), b""):
                h.update(b)
            return h.hexdigest()
    except (urllib.error.URLError, OSError) as e:
        print(f"    · {url} → {e}", flush=True)
        return None


def main(repo):
    from services import vision_search as vs
    rel = f"https://github.com/{repo}/releases/download/"
    raw = f"https://raw.githubusercontent.com/{repo}/main/"

    print("── ملف تثبيت العميل الجديد")
    d = json.loads(get(f"https://api.github.com/repos/{repo}/releases/tags/"
                       "desktop-folder") or b"{}")
    names = [a["name"] for a in d.get("assets") or []]
    setup = next((n for n in names if re.fullmatch(
        r"Gold_ERP_Setup_[\d.]+\.exe", n)), "")
    if check("منشور ومعه بصمته", setup and setup + ".sha256" in names, names):
        want = (get(rel + f"desktop-folder/{setup}.sha256") or b"").split()
        check(f"ويُحمَّل سليماً ({setup})", want and get(
            rel + "desktop-folder/" + setup, True) == want[0].decode())

    print("── أدوات البحث بالصورة")
    check("تُحمَّل ببصمتها التي يعرفها البرنامج", get(
        rel + f"{vs.PACK_TAG}/{vs.PACK_FILE}", True) == vs.PACK_SHA)

    print("── تطبيق الجوال")
    v = json.loads(get(raw + "mobile/dist/versions.json") or b"[]")
    if check("قائمة إصداراته", bool(v)):
        check(f"وآخرها ({v[-1]['version']}) يُحمَّل ببصمته", get(
            raw + "mobile/dist/" + v[-1]["file"], True) == v[-1]["sha256"])
    p = json.loads(get(raw + "mobile/promo/promo.json") or b"{}")
    check("وملف إعلاناته", p.get("channel") == "jadeite-promo", p)

    print("── المكان العام لا كود فيه")
    t = json.loads(get(f"https://api.github.com/repos/{repo}/git/trees/main"
                       "?recursive=1") or b"{}")
    code = [x["path"] for x in t.get("tree") or [] if x["path"].endswith(
        (".py", ".java", ".js", ".iss", ".sql", ".yml", ".ps1"))]
    check("لا ملف كودٍ واحد", bool(t.get("tree")) and not code, code[:5])
    print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
    return 1 if BAD else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1
                  else "wwwrag80-create/gold_erp_downloads"))
