# -*- coding: utf-8 -*-
"""على ويندوز (GitHub Actions): «أعد التشغيل بعد خروج القديم» حقيقيةً (5.11.7).

يشغّل «برنامجاً قديماً» يعمل 6 ثوانٍ، ثم يطلب منتظِر PowerShell الحقيقي
(`ui.main_window._launch_after_exit`) أن يشغّل «الجديد» بعد خروجه — في مجلدٍ
باسمٍ فيه مسافات وفاصلة عليا وعربية. حالتان:
  أ) كالبرنامج المثبّت: ملفٌّ تنفيذي بلا وسائط (هنا ملف .cmd).
  ب) من المصدر: بايثون ومسار السكربت (وسيطٌ فيه مسافات).
ينجح إن بدأ الجديد بعد خروج القديم، في مجلده.
"""
import os
import pathlib
import subprocess
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import ui.main_window as mwm  # noqa: E402

work = pathlib.Path(tempfile.mkdtemp()) / "it's a dir" / "برنامج"
work.mkdir(parents=True)
OLD = "import time,sys\ntime.sleep(6)\nopen(sys.argv[1],'w').write(repr(time.time()))\n"
NEW = ("import time,sys,os,pathlib\n"
       "m = sys.argv[1] if len(sys.argv) > 1 else str(pathlib.Path(__file__).with_name('new_a.txt'))\n"
       "open(m,'w').write(repr(time.time())+'|'+os.getcwd())\n")
(work / "old.py").write_text(OLD, encoding="utf-8")
(work / "new.py").write_text(NEW, encoding="utf-8")
(work / "new.cmd").write_text(f'@"{sys.executable}" "%~dp0new.py"\r\n', encoding="ascii")

# تشخيص: السطر نفسه بلا انفصال، لنرى أي خطأ من PowerShell
dead = subprocess.Popen([sys.executable, "-c", "pass"])
dead.wait()
diag = work / "diag.txt"
ps = mwm.relaunch_script([sys.executable, str(work / "new.py"), str(diag)], dead.pid, 5)
print("script:", ps)
r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                   capture_output=True, text=True, encoding="utf-8", errors="replace",
                   timeout=60)
time.sleep(3)
print("diag rc:", r.returncode, "| out:", r.stdout.strip()[:400], "| err:", r.stderr.strip()[:800])
print("diag started new:", diag.exists())


def case(name, cmd, mark):
    old_mark = work / f"old_{name}.txt"
    p = subprocess.Popen([sys.executable, str(work / "old.py"), str(old_mark)])
    t0 = time.time()
    ok = mwm._launch_after_exit(cmd, dict(os.environ), p.pid)
    print(f"[{name}] waiter started:", ok)
    deadline = time.time() + 60
    while time.time() < deadline and not mark.exists():
        time.sleep(0.25)
    p.wait()
    if not mark.exists():
        return [f"[{name}] the new program never started"]
    t_old = float(old_mark.read_text())
    t_new, cwd = mark.read_text().split("|", 1)
    t_new = float(t_new)
    print(f"[{name}] old exited at +{t_old - t0:.2f}s, new started at +{t_new - t0:.2f}s, cwd={cwd}")
    bad = []
    if not ok:
        bad.append(f"[{name}] waiter not launched")
    if t_new < t_old:
        bad.append(f"[{name}] new started BEFORE the old exited")
    if pathlib.Path(cwd).resolve() != work.resolve():
        bad.append(f"[{name}] wrong working folder")
    return bad


bad = case("a", [str(work / "new.cmd")], work / "new_a.txt")
bad += case("b", [sys.executable, str(work / "new.py"), str(work / "new_b.txt")], work / "new_b.txt")
print("✔ restart waits for the old program, then starts the new one in its folder"
      if not bad else "✘ " + "; ".join(bad))
sys.exit(1 if bad else 0)
