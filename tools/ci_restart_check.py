# -*- coding: utf-8 -*-
"""على ويندوز (GitHub Actions): «أعد التشغيل بعد خروج القديم» حقيقيةً (5.11.7).

يشغّل «برنامجاً قديماً» يعمل 6 ثوانٍ، ثم يطلب منتظِر PowerShell الحقيقي
(`ui.main_window._launch_after_exit`) أن يشغّل «الجديد» بعد خروجه — في مجلدٍ
باسمٍ فيه مسافات وفاصلة عليا وعربية. ينجح إن بدأ الجديد بعد خروج القديم.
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
old_mark, new_mark = work / "old_exit.txt", work / "new_start.txt"
old = work / "old.py"
old.write_text("import time,sys\ntime.sleep(6)\nopen(sys.argv[1],'w').write(repr(time.time()))\n",
               encoding="utf-8")
new = work / "new.py"
new.write_text("import time,sys,os\nopen(sys.argv[1],'w').write(repr(time.time())+'|'+os.getcwd())\n",
               encoding="utf-8")
p = subprocess.Popen([sys.executable, str(old), str(old_mark)])
t0 = time.time()
ok = mwm._launch_after_exit([sys.executable, str(new), str(new_mark)],
                            dict(os.environ), p.pid)
print("waiter started:", ok, "after", round(time.time() - t0, 2), "s")
deadline = time.time() + 60
while time.time() < deadline and not new_mark.exists():
    time.sleep(0.25)
p.wait()
if not new_mark.exists():
    print("✘ the new program never started")
    sys.exit(1)
t_old = float(old_mark.read_text())
t_new, cwd = new_mark.read_text().split("|", 1)
t_new = float(t_new)
print(f"old exited at +{t_old - t0:.2f}s, new started at +{t_new - t0:.2f}s, cwd={cwd}")
bad = []
if not ok:
    bad.append("waiter not launched")
if t_new < t_old:
    bad.append("new started BEFORE the old exited")
if pathlib.Path(cwd).resolve() != work.resolve():
    bad.append("wrong working folder")
print("✔ restart waits for the old program, then starts the new one in its folder"
      if not bad else "✘ " + "; ".join(bad))
sys.exit(1 if bad else 0)
