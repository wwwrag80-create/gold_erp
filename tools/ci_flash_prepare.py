# -*- coding: utf-8 -*-
"""يجهّز «فلاشةً» في مجلد على خادم البناء (ويندوز) بالبرنامج المبني حقاً.

    python tools/ci_flash_prepare.py <مجلد البرنامج المبني> <جذر الفلاشة>

ثم يُشغَّل المشغّل الحقيقي من جذرها (بالعربية) بـ`--about` في الخطوة التالية
من سير العمل — فيُثبت أن البرنامج المبني يفتح على بيانات الفلاشة نفسها.
"""
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
prog, usb = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
usb.mkdir(parents=True, exist_ok=True)
data = Path(tempfile.mkdtemp(prefix="ci_factory_"))
os.environ["JADEITE_DATA_DIR"] = str(data)

import config  # noqa: E402

(data / "data").mkdir(parents=True, exist_ok=True)
c = sqlite3.connect(str(data / "data" / "gold_erp.db"))
c.execute("PRAGMA journal_mode = WAL")
c.execute("CREATE TABLE ci_probe (x TEXT)")
c.execute("INSERT INTO ci_probe VALUES ('from-factory')")
c.commit()

from services import usb_mirror as um  # noqa: E402

um.PROGRAM_DIR = str(prog)
um._drive_roots = lambda: [usb]
um.configure(str(usb), factory="CI")
res = um.sync_once()
c.close()
print("mirror:", res, "base:", config.BASE_DIR)
launcher = usb / um.LAUNCHER
assert launcher.exists(), launcher
assert (usb / um.ROOT_NAME / "Program" / "gold_erp.exe").exists()
assert (usb / um.ROOT_NAME / "Data" / "data" / "gold_erp.db").exists()
print("launcher:", launcher)
