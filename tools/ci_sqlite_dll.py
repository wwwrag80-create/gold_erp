# -*- coding: utf-8 -*-
"""محرّك SQLite المصلَح في نسخة ويندوز (5.12.131).

    python tools/ci_sqlite_dll.py                    قبل البناء: يضعه في بايثون
    python tools/ci_sqlite_dll.py --verify مجلد      بعده: هل دخل البناء فعلاً؟

بايثون 3.11 يأتي بمحرّك 3.45.1، وفيه خللٌ نادر (3.7.0 – 3.51.2) قد يُتلف
القاعدة إن التقى دمج ملف WAL كتابةً في اللحظة نفسها. هذا يضع الملف الرسمي
من sqlite.org مكانه — ببصمةٍ مثبتة هنا، فأي ملفٍ غيره يوقف البناء.
"""
import hashlib
import io
import pathlib
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile

VERSION = "3.53.3"
URL = "https://www.sqlite.org/2026/sqlite-dll-win-%s-3530300.zip"
SHA256 = {
    "x64": "ad713e1865bdc1e3f7647618697fad71ecf8967edabb9dcc903c1b48c6a7cce2",
    "x86": "da4ae46cb88fc935d44c72fe260dca169f697df0054abbe02785cc81cb9a37c7",
}
TRY = """
import sqlite3
c = sqlite3.connect(":memory:")
c.execute("CREATE TABLE t(a INTEGER PRIMARY KEY, b REAL, d TEXT)")
c.executemany("INSERT INTO t(b,d) VALUES(?,?)", [(i / 7, "ذهب") for i in range(999)])
assert c.execute("SELECT COUNT(*), ROUND(SUM(b),3) FROM t WHERE d='ذهب'").fetchone() == (999, 71214.429)
assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
assert len(c.serialize()) > 4096
d = sqlite3.connect(":memory:")
c.commit()
c.backup(d)
assert d.execute("SELECT COUNT(*) FROM t").fetchone()[0] == 999
print(sqlite3.sqlite_version)
"""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def folder():
    return pathlib.Path(sys.base_prefix) / "DLLs"


def install():
    arch = "x64" if struct.calcsize("P") == 8 else "x86"
    with urllib.request.urlopen(URL % arch, timeout=120) as r:
        z = r.read()
    if sha(z) != SHA256[arch]:
        raise SystemExit(f"✘ بصمة الملف غير المثبتة: {sha(z)}")
    dll = zipfile.ZipFile(io.BytesIO(z)).read("sqlite3.dll")
    dst = folder() / "sqlite3.dll"
    keep = dst.with_suffix(".dll.old")
    if not keep.exists():
        shutil.copy2(dst, keep)
    dst.write_bytes(dll)
    got = subprocess.run([sys.executable, "-X", "utf8", "-c", TRY],
                         capture_output=True, text=True, encoding="utf-8")
    if got.returncode or got.stdout.strip() != VERSION:
        shutil.copy2(keep, dst)
        raise SystemExit(f"✘ لم يعمل: {got.stdout} {got.stderr}")
    print(f"✔ محرّك SQLite {VERSION} ({arch}) — {sha(dll)}")


def verify(built):
    mine = sha((folder() / "sqlite3.dll").read_bytes())
    found = list(pathlib.Path(built).rglob("sqlite3.dll"))
    if len(found) != 1 or sha(found[0].read_bytes()) != mine:
        raise SystemExit(f"✘ محرّك القاعدة في البناء ليس المصلَح: {found}")
    print(f"✔ البناء يحمل محرّك SQLite {VERSION}")


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8")
    if "--verify" in sys.argv:
        verify(sys.argv[sys.argv.index("--verify") + 1])
    else:
        install()
