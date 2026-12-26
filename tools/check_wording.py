# -*- coding: utf-8 -*-
"""«إدارة حسابات الذهب» — بلا كلمة «مصنع» في أي مكانٍ يظهر (5.12.102).

    python3 tools/check_wording.py

طلب المدير: «كلمة مصنع احذفها، خليها إدارة حسابات الذهب، احذف كلمة مصنع من كل
مكان». يُفحص كل نصٍّ في البرنامج ورابط المدير (لا التعليقات)، وأن ما حُفظ
بالأسماء القديمة — خطط الحسابات على الخادم وترتيب القائمة على الجهاز — يبقى
نافذاً بعد تغيير الاسمين. و«المصنعية» و«التصنيع» كلمتان أخريان تبقيان.
"""
import ast
import io
import json
import os
import pathlib
import re
import sys
import tempfile
import tokenize

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="wording_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


WORD = re.compile(r"مصنع(?!ي)|مصانع")
# ما يبقى: اسمُ منشأةٍ مسجّلة (بيانات صاحبها)، والاسمان القديمان لمطابقة
# المحفوظ بهما
KEEP = ("مصنع جاديت للتصنيع", "تقارير مبيعات وإنتاج المصنع",
        "الحسابات وإيقاف المصانع")


def texts(src):
    """نصوص الملف الظاهرة: (رقم السطر، النص) — بلا تعليقات ولا توثيق."""
    docs = set()
    for n in ast.walk(ast.parse(src)):
        body = getattr(n, "body", None)
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef,
                          ast.AsyncFunctionDef)) and body \
                and isinstance(body[0], ast.Expr) \
                and isinstance(getattr(body[0], "value", None), ast.Constant):
            docs.add(body[0].value.lineno)
    for tk in tokenize.generate_tokens(io.StringIO(src).readline):
        kind = tokenize.tok_name[tk.type]
        if kind not in ("STRING", "FSTRING_MIDDLE"):
            continue
        if tk.start[0] in docs and '"""' in tk.string[:5]:
            continue
        yield tk.start[0], tk.string


print("── 1) كل نصوص البرنامج")
left, files = [], 0
for p in sorted(ROOT.glob("**/*.py")):
    rel = p.relative_to(ROOT).as_posix()
    if rel.startswith(("tools/", "mobile/", "build/", "dist/")):
        continue
    src = p.read_text(encoding="utf-8")
    files += 1
    if not WORD.search(src):
        continue
    for ln, s in texts(src):
        for k in KEEP:
            s = s.replace(k, "")
        for part in s.split("\n"):
            # تعليقٌ في SQL أو JavaScript داخل نصٍّ لا يظهر لأحد
            part = part.split("--")[0] if part.strip().startswith("--") \
                else part
            if part.strip().startswith("//"):
                continue
            if WORD.search(part):
                left.append(f"{rel}:{ln}: {part.strip()[:80]}")
check(f"لا كلمة «مصنع» في نصوص {files} ملفاً", files > 150 and not left,
      left[:8])
js = [f"{p.name}:{i}" for p in (ROOT / "assets").glob("**/*.js")
      for i, ln in enumerate(p.read_text(encoding="utf-8",
                                         errors="replace").split("\n"), 1)
      if WORD.search(ln) and not ln.strip().startswith(("*", "//"))]
check("ولا في أدوات رابط المدير", not js, js[:5])

print("── 2) الواجهة")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from services import plan  # noqa: E402
from ui import gate_window  # noqa: E402

check("شاشة الدخول: «مرحباً بك في نظام إدارة حسابات الذهب»",
      gate_window.WELCOME == "مرحباً بك في نظام إدارة حسابات الذهب",
      gate_window.WELCOME)
import config  # noqa: E402

check("واسم البرنامج داخله «إدارة حسابات الذهب»",
      "إدارة حسابات الذهب" in config.APP_NAME, config.APP_NAME)
from ui import main_window as mw  # noqa: E402

USER = {"id": 1, "username": "admin", "role": "admin", "full_name": "المدير",
        "is_super": True}
win = mw.MainWindow(USER)


def labels(w):
    out = [w.windowTitle()]
    for c in (QtWidgets.QLabel, QtWidgets.QAbstractButton):
        out += [x.text() for x in w.findChildren(c)]
    for a in w.findChildren(QtWidgets.QAction):
        out += [a.text(), a.toolTip()]
    out += [x.toolTip() for x in w.findChildren(QtWidgets.QWidget)]
    for it, _d in w._iter_nav():
        out.append(it.text(0))
    return [t for t in out if t]


def clean(t):
    for k in KEEP[:1]:
        t = t.replace(k, "")
    return t


shown = labels(win)
bad = [t for t in shown if WORD.search(clean(t))]
check(f"النافذة الرئيسية وقوائمها ({len(shown)} نصّاً) بلا الكلمة", not bad,
      bad[:5])
nav = [it.text(0) for it, _d in win._iter_nav()]
check("والقائمة بالاسم الجديد «تقارير المبيعات والإنتاج»",
      "تقارير المبيعات والإنتاج" in nav, nav[:40])

print("── 3) المحفوظ بالاسم القديم يبقى نافذاً")
OLD, NEW = "تقارير مبيعات وإنتاج المصنع", "تقارير المبيعات والإنتاج"
p = plan.normalize({"plan_type": "factory",
                    "screens": json.dumps(["لوحة التحكم", OLD])})
check("خطةٌ على الخادم بالاسم القديم: الشاشة ظاهرة",
      plan.allows(p, NEW) and not plan.allows(p, "الجرد الفعلي"), p)
check("وعددها كما هو", plan.count_screens(["لوحة التحكم", OLD]) == 2)
packed = plan.pack_screens(["لوحة التحكم", NEW], [])
check("وما يُحفظ الآن يحمل الاسمين — فيفهمه جهازٌ لم يتحدّث",
      NEW in packed and OLD in packed
      and plan.normalize({"screens": packed})["screens"].count(NEW) == 1
      and OLD not in plan.normalize({"screens": packed})["screens"], packed)
check("ومن لم تُختر له لا يُكتب اسمها القديم",
      OLD not in plan.pack_screens(["لوحة التحكم"], []))
check("نوع الحساب «شامل» مكان «مصنع» — ورمزه على الخادم لم يتغيّر",
      plan.TYPE_LABEL["factory"] == "شامل"
      and plan.normalize({"plan_type": "factory"})["type"] == "factory")

# ترتيب القائمة المحفوظ على الجهاز بالاسم القديم: موضع الشاشة كما وضعه صاحبه
path = win._nav_layout_path()
win._save_nav_layout()
raw = path.read_text(encoding="utf-8")
data = json.loads(raw)


def walk(nodes):
    for n in nodes:
        yield nodes, n
        yield from walk(n.get("children", []))


tree = data if isinstance(data, list) else next(
    v for v in data.values() if isinstance(v, list))
box, node = next((b, n) for b, n in walk(tree) if n.get("key") == NEW)
box.remove(node)
node["key"] = node["text"] = OLD
tree.insert(0, node)
path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
win2 = mw.MainWindow(USER)
top = win2.sidebar.topLevelItem(0)
names = [it.text(0) for it, _d in win2._iter_nav()]
check("ترتيب القائمة المحفوظ بالاسم القديم: موضعها كما هو وباسمها الجديد",
      top.text(0) == NEW and names.count(NEW) == 1 and OLD not in names
      and (top.data(0, QtCore.Qt.UserRole) or -1) >= 0,
      (top.text(0), names.count(NEW)))

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
