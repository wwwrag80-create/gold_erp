"""شريط تمرير أقسام رابط المدير (5.12.7).

    python3 tools/check_nav_bar.py

على الجوال لا تتسع أقسام الرابط (الرئيسية · دليل الموديلات · الصناديق ·
فواتير …) في عرض الشاشة. تحتها شريطٌ خفيف ظاهر بمقبضٍ يُسحب فتظهر بقية
الأقسام — يُفحص في متصفحٍ حقيقي بمقاس جوال (`offline/e2e_navbar.cjs`).
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="navbar_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import manager_web as mweb  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


nav = mweb.nav_html("/m/tok", "boxes")
check("الشريط ومقبضه بعد الأقسام مباشرة",
      '</nav><div class="mnavbar" hidden><b><i></i></b></div><script>' in nav)
check("وأنماطه في صفحات الرابط ودليل الموديلات",
      ".mnavbar{" in mweb.MCSS and ".mnavbar{" in mweb.NAV_CSS)
with db() as c:
    page = mweb.boxes_page(c, "/m/tok", "csrf")
page = page if isinstance(page, str) else page["body"]
page = page.decode() if isinstance(page, bytes) else page
check("في رأس كل صفحة", page.count('class="mnavbar"') == 1)

node = shutil.which("node")
if node:
    out = pathlib.Path(tempfile.mkdtemp(prefix="navbar_html_"))
    (out / "page.html").write_text(page, encoding="utf-8")
    r = subprocess.run([node, str(ROOT / "tools/offline/e2e_navbar.cjs"),
                        str(out)], capture_output=True, text=True,
                       timeout=180)
    print(r.stdout.rstrip())
    check("متصفح الجوال: الشريط يعمل", r.returncode == 0,
          (r.stderr or "")[-400:])
else:
    print("  … تُخطّى فحص المتصفح (node غير متاح)")

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
