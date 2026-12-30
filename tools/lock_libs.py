# -*- coding: utf-8 -*-
"""قفل مكتبات البناء (5.12.139): إصدارٌ واحد معروف وبصمة كل ملف.

    python tools/lock_libs.py            يكتب requirements-build*.txt من جديد
    python tools/lock_libs.py --new      ما صدر أحدث من المثبّت (لا يغيّر شيئاً)

كانت أربع مكتبات (qrcode · pillow · python-barcode · pyinstaller) وما تجلبه
تُؤخذ «الأحدث وقت البناء»: إصدارٌ معيب أو مخترَق يصدر اليوم يدخل برنامج العملاء
غداً بلا فحص. الآن البناء لا يقبل إلا هذه الملفات بعينها (`--require-hashes`)،
والترقية قرارٌ يُفحص: غيّر `PINS` ثم أعد الكتابة وشغّل الفحوص.
"""
import concurrent.futures as cf
import json
import pathlib
import re
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
WIN = '; sys_platform == "win32"'
# (المكتبة، الإصدار، الشرط). PyQt5 يبقى 5.15.11. جُرّب ما بعده (2026-12-30):
# 5.15.12 ينهار عند فتح أي نافذة، و5.15.13 يحفظ عدد معطيات البرنامج في ذاكرةٍ
# تُترك بعد لحظتها (كانت `static`) — فينهار `QApplication.arguments()`، ومعه مشهد
# الدخول على ويندوز 64-بت فلا تظهر البوابة. ثم إنه يطلب Qt ‏5.15.19 ولم تُنشر
# لويندوز. ولا إصلاح أمنيّاً فيهما. يكشف العلّةَ `tools/check_build_libs.py`
PINS = [
    ("PyQt5", "5.15.11", ""), ("PyQt5-Qt5", "5.15.2", ""),
    ("PyQt5-sip", "12.20.2", ""),
    ("PyQt-Fluent-Widgets", "1.11.3", ""),
    ("PyQt5-Frameless-Window", "0.8.2", ""), ("darkdetect", "0.8.0", ""),
    ("pywin32", "312", WIN), ("colorama", "0.4.6", WIN),
    ("qrcode", "8.3.1", ""), ("pillow", "13.0.0", ""),
    ("python-barcode", "0.16.1", ""),
    ("pyinstaller", "6.22.3", ""),
    ("pyinstaller-hooks-contrib", "2026.11", ""), ("altgraph", "0.17.5", ""),
    ("packaging", "26.4", ""), ("setuptools", "84.2.1", ""),
    ("pefile", "2024.8.26", WIN), ("pywin32-ctypes", "0.2.3", WIN),
]
# مشهد الدخول — لنسخة 64-بت وحدها
WEB = [("PyQtWebEngine", "5.15.7", ""), ("PyQtWebEngine-Qt5", "5.15.2", "")]
FILES = {"requirements-build.txt": PINS, "requirements-build-web.txt": WEB}
# الملفات التي تصلح لجهاز البناء: بايثون 3.11 على ويندوز (64 و32)
FITS = re.compile(r"(-none-any|-(cp311-cp311|cp3(\d|10)-abi3|cp3\d\.cp3\d\S*-abi3|"
                  r"py3-none|cp311-abi3)-win(32|_amd64))\.whl$")
HEAD = """# مكتبات بناء نسخة ويندوز — يكتبه tools/lock_libs.py، لا يُعدَّل باليد.
# كل ملفٍ ببصمته: أي ملفٍ غيره يوقف البناء (pip --require-hashes).
"""


def _get(path):
    with urllib.request.urlopen(f"https://pypi.org/pypi/{path}/json",
                                timeout=60) as r:
        return json.load(r)


def _lines(pin):
    name, ver, mark = pin
    sums = sorted({u["digests"]["sha256"] for u in _get(f"{name}/{ver}")["urls"]
                   if FITS.search(u["filename"]) and not u["yanked"]})
    if not sums:
        raise SystemExit(f"✘ لا ملف يصلح: {name} {ver}")
    return " \\\n    ".join([f"{name}=={ver}{' ' + mark if mark else ''}"]
                           + [f"--hash=sha256:{s}" for s in sums])


def main():
    with cf.ThreadPoolExecutor(8) as ex:
        if "--new" in sys.argv:
            every = PINS + WEB
            for (n, v, _m), d in zip(every, ex.map(lambda p: _get(p[0]),
                                                   every)):
                last = d["info"]["version"]
                if last != v:
                    up = d["releases"][last][0]["upload_time"][:10]
                    print(f"  {n}: {v} ← {last} ({up})")
            return
        text = {f: HEAD + "\n".join(ex.map(_lines, p)) + "\n"
                for f, p in FILES.items()}
    for f, t in text.items():
        (ROOT / f).write_text(t, encoding="utf-8", newline="\n")
        print(f"✔ {f}: {len(FILES[f])} مكتبة")


if __name__ == "__main__":
    main()
