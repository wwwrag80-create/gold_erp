# -*- coding: utf-8 -*-
"""قفل مكتبات البناء (5.12.139): إصدارٌ واحد معروف وبصمة كل ملف.

    python tools/lock_libs.py            يكتب requirements-build*.txt من جديد
    python tools/lock_libs.py --new      ما صدر أحدث من المثبّت (لا يغيّر شيئاً)
    python tools/lock_libs.py --symbols  هل في Qt المثبّتة كلُّ ما تطلبه PyQt5؟
                                         (يحتاج pefile — ‏64 و32-بت)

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
# (المكتبة، الإصدار، الشرط). PyQt5 5.15.13 (5.12.140): أصلح انهيار 5.15.12 عند
# الفتح. وهو يطلب Qt ‏5.15.19 ولم تُنشر لويندوز إلا 5.15.2 — فيُثبَّت بـ`--no-deps`:
# كل ما يستدعيه من Qt موجودٌ في 5.15.2 (`--symbols` يقارنها اسماً اسماً)، والقائمة
# هنا كاملةٌ بكل ما تجلبه المكتبات (`tools/check_build_libs.py`)
PINS = [
    ("PyQt5", "5.15.13", ""), ("PyQt5-Qt5", "5.15.2", ""),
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
WEB = [("PyQtWebEngine", "5.15.8", ""), ("PyQtWebEngine-Qt5", "5.15.2", "")]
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


def _norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def _missing(needs):
    """ما تجلبه المكتبات وليس في القفل — فالتثبيت بلا بحثٍ عمّا ينقص."""
    from packaging.requirements import Requirement
    have, out = {_norm(p[0]) for p in PINS + WEB}, []
    env = {"sys_platform": "win32", "platform_system": "Windows", "extra": "",
           "python_version": "3.11", "python_full_version": "3.11.9",
           "os_name": "nt", "platform_machine": "AMD64"}
    for name, need in needs:
        for r in map(Requirement, need or []):
            if (not r.marker or r.marker.evaluate(env)) \
                    and _norm(r.name) not in have:
                out.append(f"{name} ← {r}")
    return out


def _lines(pin):
    name, ver, mark = pin
    got = _get(f"{name}/{ver}")
    sums = sorted({u["digests"]["sha256"] for u in got["urls"]
                   if FITS.search(u["filename"]) and not u["yanked"]})
    if not sums:
        raise SystemExit(f"✘ لا ملف يصلح: {name} {ver}")
    lost = _missing([(name, got["info"]["requires_dist"])])
    if lost:
        raise SystemExit(f"✘ ينقص القفل: {lost}")
    return " \\\n    ".join([f"{name}=={ver}{' ' + mark if mark else ''}"]
                           + [f"--hash=sha256:{s}" for s in sums])


def _wheel(name, bits):
    """ملف المكتبة لويندوز — بعد مطابقة بصمته بما في القفل."""
    import hashlib
    import io
    import zipfile
    ver = next(v for n, v, _m in PINS + WEB if n == name)
    tag = "win_amd64.whl" if bits == 64 else "win32.whl"
    for u in _get(f"{name}/{ver}")["urls"]:
        if u["filename"].endswith(tag) and FITS.search(u["filename"]):
            with urllib.request.urlopen(u["url"], timeout=120) as r:
                raw = r.read()
            if hashlib.sha256(raw).hexdigest() != u["digests"]["sha256"]:
                raise SystemExit(f"✘ بصمة {u['filename']} لا تطابق")
            return zipfile.ZipFile(io.BytesIO(raw))
    return None


def _exports(pe, raw):
    """أسماء ما يقدّمه الملف. (‏pefile يقف عند أول 8192 اسماً، و`Qt5Gui` أكثر)"""
    import struct
    at = pe.get_offset_from_rva(
        pe.OPTIONAL_HEADER.DATA_DIRECTORY[0].VirtualAddress)
    n, = struct.unpack_from("<I", raw, at + 24)
    names = pe.get_offset_from_rva(struct.unpack_from("<I", raw, at + 32)[0])
    out = set()
    for i in range(n):
        q = pe.get_offset_from_rva(
            struct.unpack_from("<I", raw, names + 4 * i)[0])
        out.add(raw[q:raw.index(b"\0", q)])
    return out


def symbols(bits):
    """(عدد ما تطلبه PyQt5 من Qt، [ما ليس فيها])."""
    import pefile
    web = bits == 64                       # مشهد الدخول لنسخة 64-بت وحدها
    dlls, have, asked, miss = {}, {}, 0, []
    for lib in ["PyQt5-Qt5"] + ["PyQtWebEngine-Qt5"] * web:
        z = _wheel(lib, bits)
        dlls.update({n.split("/")[-1].lower(): (z, n) for n in z.namelist()
                     if "/bin/" in n and n.lower().endswith(".dll")})
    for lib in ["PyQt5"] + ["PyQtWebEngine"] * web:
        z = _wheel(lib, bits)
        for mod in (n for n in z.namelist() if n.endswith((".pyd", ".dll"))):
            pe = pefile.PE(data=z.read(mod), fast_load=True)
            pe.parse_data_directories([1, 13])
            for e in (getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
                      + getattr(pe, "DIRECTORY_ENTRY_DELAY_IMPORT", [])):
                d = e.dll.decode().lower()
                if not d.startswith("qt5"):
                    continue
                if d not in dlls:
                    miss.append((mod, d))
                    continue
                if d not in have:
                    raw = dlls[d][0].read(dlls[d][1])
                    have[d] = _exports(pefile.PE(data=raw, fast_load=True),
                                       raw)
                asked += len(e.imports)
                miss += [(mod, i.name.decode()) for i in e.imports
                         if i.name and i.name not in have[d]]
    return asked, miss


def main():
    if "--symbols" in sys.argv:
        bad = 0
        with cf.ProcessPoolExecutor(2) as ex:
            for bits, (asked, miss) in zip((64, 32), ex.map(symbols,
                                                            (64, 32))):
                bad += len(miss)
                print(f"{'✘' if miss else '✔'} {bits}-بت: {asked} دالة"
                      f" مطلوبة، ينقص منها {len(miss)} {miss[:5] or ''}")
        raise SystemExit(1 if bad else 0)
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
