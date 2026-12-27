# -*- coding: utf-8 -*-
"""كل استيرادٍ وكل نداءٍ لوحدةٍ في البرنامج يشير إلى شيءٍ موجود (5.12.115).

    python3 tools/check_imports.py

الاستيراد داخل دالّة لا يظهر خطؤه إلا يوم تُنادى: «تعديل تسوية وزن الطقم»
كان يستورد نافذةً باسمٍ لا وجود له، فيفتح رسالة خطأ. هنا يُفحص كل
`from x import y` وكل `وحدة.اسم` في الشيفرة كلها دفعةً واحدة.
"""
import ast
import importlib
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="imports_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from PyQt5 import QtCore, QtWidgets  # noqa: E402

QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_ShareOpenGLContexts)
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
OURS = ("models", "services", "ui", "database", "config")
BAD, seen = [], 0


def load(name):
    try:
        return importlib.import_module(name)
    except Exception:                                # noqa: BLE001
        return None


for top in ("models", "services", "ui", "database"):
    for p in sorted((ROOT / top).rglob("*.py")):
        tree = ast.parse(p.read_text(encoding="utf-8"))
        rel, alias, other = p.relative_to(ROOT).as_posix(), {}, set()
        for x in ast.walk(tree):
            if isinstance(x, ast.ImportFrom) and x.level == 0:
                mine = (x.module or "").split(".")[0] in OURS
                m = load(x.module) if mine else None
                if mine and m is None:
                    BAD.append(f"{rel}:{x.lineno} الوحدة {x.module} لا توجد")
                    continue
                for a in x.names:
                    nm = a.asname or a.name
                    if not mine:
                        other.add(nm)
                        continue
                    seen += 1
                    o = getattr(m, a.name, None)
                    if o is None and not hasattr(m, a.name):
                        o = load(f"{x.module}.{a.name}")
                        if o is None and a.name != "*":
                            BAD.append(f"{rel}:{x.lineno} لا يوجد «{a.name}»"
                                       f" في {x.module}")
                            continue
                    if type(o).__name__ == "module":
                        alias.setdefault(nm, set()).add(o)
            elif isinstance(x, ast.Import):
                for a in x.names:
                    if a.name.split(".")[0] in OURS and a.asname:
                        alias.setdefault(a.asname, set()).add(load(a.name))
                    elif a.name.split(".")[0] not in OURS:
                        other.add(a.asname or a.name.split(".")[0])
            elif isinstance(x, ast.arg):
                other.add(x.arg)
            elif isinstance(x, ast.Name) and isinstance(x.ctx, ast.Store):
                other.add(x.id)
        for x in ast.walk(tree):
            if isinstance(x, ast.Attribute) and isinstance(x.value, ast.Name) \
                    and isinstance(x.ctx, ast.Load) \
                    and x.value.id in alias and x.value.id not in other:
                seen += 1
                if not any(hasattr(m, x.attr) for m in alias[x.value.id]):
                    BAD.append(f"{rel}:{x.lineno} لا يوجد"
                               f" «{x.value.id}.{x.attr}»")
for b in BAD:
    print("  ✘", b)
print(f"── {seen:,} استيراداً ونداءً")
print("✔ كلها موجودة" if not BAD else f"✘ {len(BAD)} غير موجود")
sys.stdout.flush()
os._exit(1 if BAD else 0)
