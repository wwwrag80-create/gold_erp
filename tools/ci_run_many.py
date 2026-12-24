# -*- coding: utf-8 -*-
"""يشغّل أدوات فحصٍ عدّة معاً ويطبع خلاصتها — لخوادم البناء.

    python tools/ci_run_many.py [-j 3] [-t 900] tools/a.py tools/b.py …

كل أداةٍ في مجلد بياناتٍ وحدها، وسجلّها كاملاً إن فشلت.
"""
import concurrent.futures as cf
import os
import pathlib
import subprocess
import sys
import tempfile
import time

args, jobs, limit = sys.argv[1:], 3, 900
while args and args[0] in ("-j", "-t"):
    if args[0] == "-j":
        jobs = int(args[1])
    else:
        limit = int(args[1])
    args = args[2:]


def run(tool):
    t0 = time.time()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               JADEITE_DATA_DIR=tempfile.mkdtemp(prefix="ci_"))
    try:
        r = subprocess.run([sys.executable, tool], env=env, timeout=limit,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        rc, out = r.returncode, r.stdout
    except subprocess.TimeoutExpired as e:
        rc, out = "timeout", e.stdout or b""
    return tool, rc, out.decode("utf-8", "replace"), time.time() - t0


bad = []
with cf.ThreadPoolExecutor(jobs) as ex:
    for tool, rc, out, sec in ex.map(run, args):
        name = pathlib.Path(tool).name
        fails = [x for x in out.splitlines() if "✘" in x or "✗" in x]
        print(f"{'✔' if rc == 0 else '✘'} {name} — {sec:.0f}s"
              f" (rc={rc})", flush=True)
        if rc != 0:
            bad.append(name)
            print("\n".join("      " + x for x in fails[:40]))
            print("      ──── آخر السجل")
            print("\n".join("      " + x for x in out.splitlines()[-30:]),
                  flush=True)
print(f"\n{len(args) - len(bad)} من {len(args)} ناجحة"
      + (f" — فشل: {'، '.join(bad)}" if bad else ""))
sys.exit(1 if bad else 0)
