"""5.12.139: كل مكتبةٍ تدخل برنامج العملاء مثبّتةٌ بإصدارها وبصمتها.

    python3 tools/check_build_libs.py

* `requirements-build*.txt` كما تكتبها `tools/lock_libs.py`: كل مكتبةٍ بإصدارٍ
  واحد وببصمةٍ واحدة على الأقل.
* ما تُشغَّل به الفحوص (`requirements.txt`) هو ما يُبنى به.
* لا بناء ولا فحص ويندوز يثبّت مكتبةً من الأسماء وحدها («الأحدث الآن»).
* مكتبة الواجهة المثبّتة سليمة الذاكرة عند الإقلاع (5.12.140): ‏PyQt5 ‏5.15.13
  يترك عدد معطيات البرنامج في ذاكرةٍ زالت، فينهار مشهد الدخول على ويندوز.
"""
import importlib.util
import os
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + (f"  [{str(info)[:400]}]" if not cond and info != "" else ""))


spec = importlib.util.spec_from_file_location("lock_libs",
                                              ROOT / "tools/lock_libs.py")
ll = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ll)
norm = lambda n: re.sub(r"[-_.]+", "-", n).lower()             # noqa: E731
have = {}
for f, pins in ll.FILES.items():
    text = (ROOT / f).read_text(encoding="utf-8")
    items = [b for b in re.split(r"\n(?=\S)", text) if not b.startswith("#")]
    bad = [b.split("\n")[0] for b in items if b.strip() and not re.fullmatch(
        r"[\w.-]+==[\w.]+( ; [^\\\n]+)? \\\n(    --hash=sha256:[0-9a-f]{64}"
        r"( \\\n|\n?$))+", b)]
    check(f"{f}: كل مكتبةٍ بإصدارها وبصمتها", not bad, bad)
    got = dict(re.findall(r"^([\w.-]+)==([\w.]+)", text, re.M))
    check(f"{f}: كما في قائمة القفل", got == {n: v for n, v, _ in pins}, got)
    have.update({norm(n): v for n, v in got.items()})
req = dict(re.findall(r"^([\w.-]+)==([\w.]+)",
                      (ROOT / "requirements.txt").read_text(encoding="utf-8"),
                      re.M))
check("الفحوص تعمل بالإصدارات نفسها",
      len(req) >= 6 and all(have.get(norm(n)) == v for n, v in req.items()), req)
loose = []
for f in sorted((ROOT / ".github/workflows").glob("*.yml")):
    s = f.read_text(encoding="utf-8")
    if "ci_build_exe" not in s:
        continue
    for ln in re.findall(r"pip install (.+)", s):
        if "--upgrade pip" in ln or "--require-hashes" in ln:
            continue
        loose.append((f.name, ln))
check("لا بناء يأخذ مكتبةً غير مثبّتة", not loose, loose)
pins = {norm(n): v for ps in ll.FILES.values() for n, v, _m in ps}
off = [(f.name, n, v) for f in ROOT.glob("*.bat")
       for n, v in re.findall(r'"([\w.-]+)==([\w.]+)"',
                              f.read_text(encoding="utf-8", errors="replace"))
       if pins.get(norm(n)) != v]
check("وملفات البناء اليدوي بالإصدارات نفسها", not off, off)
if importlib.util.find_spec("PyQt5"):
    code = ("import sys\nfrom PyQt5 import QtCore, QtWidgets\n"
            "a = QtWidgets.QApplication(['x', 'ab', 'cd'])\n"
            "def deep(n):\n    return n and deep(n - 1)\n"
            "deep(200); keep = [bytes(40) for _ in range(10000)]\n"
            "w = QtWidgets.QWidget(); w.show(); a.processEvents()\n"
            "print(QtCore.PYQT_VERSION_STR, a.arguments()[-2:])\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True,
                       text=True, timeout=60,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    check("مكتبة الواجهة تُقلع وتحفظ معطيات البرنامج", r.returncode == 0
          and "['ab', 'cd']" in r.stdout,
          (r.returncode, r.stdout[-80:], r.stderr[-120:]))
try:
    import yaml
except ImportError:
    yaml = None
if yaml:                         # سطرٌ واحد مكسور يُسقط الفحص كله بلا تشغيل
    broken = []
    for f in sorted((ROOT / ".github/workflows").glob("*.yml")):
        try:
            assert yaml.safe_load(f.read_text(encoding="utf-8"))["jobs"]
        except Exception as e:                           # noqa: BLE001
            broken.append((f.name, str(e)[:120]))
    check("وكل ملفات البناء تُقرأ", not broken, broken)
print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
