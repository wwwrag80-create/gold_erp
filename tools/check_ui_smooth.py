# -*- coding: utf-8 -*-
"""5.12.113 — «هناك تأخير في بعض الشاشات»: الواجهة لا تنتظر عمل الخلفية.

السبب المقيس: كل حدثٍ في الواجهة كان ينتظر 5 م.ث خلف أي خيطٍ يحسب (صفحات رابط
المدير التي يحفظها الجوال)، فتتجمّد نافذةٌ ثوانيَ. وصور الموديلات كانت تُقرأ من
القرص أربعين في المرة. وتقرير الأداء كان يعدّ انتظار كلمة المرور بطئاً.

    python3 tools/check_ui_smooth.py
"""
import os
import pathlib
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="smooth_")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


print("── 1) أحداث الواجهة مع عملٍ ثقيل في الخلفية")


stop = [False]


def burn():
    while not stop[0]:
        sum(i * i for i in range(300))


def run(n=150):
    """كما في النافذة الحقيقية: رسمٌ في Qt (بلا قفل) ثم حدثٌ يمرّ ببايثون."""
    t = time.perf_counter()
    for _ in range(n):
        time.sleep(0.0001)
    return time.perf_counter() - t


old = sys.getswitchinterval()
threading.Thread(target=burn, daemon=True).start()
sys.setswitchinterval(0.005)
before = run()
main.smooth_ui()
after = run()
stop[0] = True
check("المهلة الجديدة مضبوطة", abs(sys.getswitchinterval() - main.GIL_SWITCH)
      < 1e-6)
check(f"150 حدثاً خلف عملٍ ثقيل: {before:.2f} ث كانت ← {after:.2f} ث",
      after < before / 4 and after < 0.8, (before, after))
check("وتُضبط في أول سطرٍ من التشغيل",
      "def main():\n    smooth_ui()" in (ROOT / "main.py").read_text("utf-8"))
sys.setswitchinterval(old)

print("── 2) صور الموديلات في الجداول على دفعاتٍ بالوقت")
from models import models_catalog as mc  # noqa: E402
from ui.widgets import model_pic as mp  # noqa: E402

d = mc.images_dir()
os.makedirs(d, exist_ok=True)
im = QtGui.QImage(900, 700, QtGui.QImage.Format_RGB32)
im.fill(QtGui.QColor("#a98a2b"))
names = [f"S{i}" for i in range(60)]
for n in names:
    im.save(str(pathlib.Path(d) / f"{mc._stem(n)}.jpg"), "JPG", 90)
slow = mp.thumb


def slow_thumb(m, size=110):                       # قرصٌ بطيء: 25 م.ث للصورة
    time.sleep(0.025)
    return slow(m, size)


mp.thumb = slow_thumb
t = QtWidgets.QTableWidget(len(names) + 1, 2)
t0 = time.perf_counter()
mp.fill_table_pics(t, 0, names + ["بلا صورة"], 54)
first = time.perf_counter() - t0
gaps, last = [], time.perf_counter()
end = last + 20
while time.perf_counter() < end:
    app.processEvents()
    now = time.perf_counter()
    gaps.append(now - last)
    last = now
    it = t.item(len(names), 0)
    if it is not None and it.text():
        break
mp.thumb = slow
check("أول دفعةٍ لا تحبس الشاشة", first < 0.4, first)
check("ولا دفعةٌ بعدها", max(gaps) < 0.4, max(gaps))
check("وكل الصور وصلت، ومن لا صورة له «—»",
      all(not t.item(i, 0).icon().isNull() for i in range(len(names)))
      and t.item(len(names), 0).text() == "—")

print("── 3) تقرير الأداء: انتظار كلمة المرور ليس بطئاً")
from services import crash_guard, perf_report  # noqa: E402

log = crash_guard.log_dir() / "startup.log"
log.parent.mkdir(parents=True, exist_ok=True)
log.write_text("\n".join((
    "[2026-12-27 11:00:00.000] بدء التشغيل",
    "[2026-12-27 11:00:02.500] بدأ العرض",
    f"[2026-12-27 11:00:13.000] {perf_report.LOGIN_CLICK}",
    "[2026-12-27 11:00:13.400] نجح الدخول",
    "[2026-12-27 11:00:16.000] بناء النافذة الرئيسية")), encoding="utf-8")
ls = perf_report.boot_lines()
hit = next(x for x in ls if perf_report.LOGIN_CLICK in x)
check("يُقال إنه انتظار كتابة كلمة المرور", "انتظار كتابة كلمة المرور" in hit
      and "(+" not in hit, hit)
check("والبطء الحقيقي بعده يبقى ظاهراً", any(
    "(+2.6)" in x and "بناء النافذة" in x for x in ls), ls)
src = (ROOT / "ui" / "gate_window.py").read_text("utf-8")
check("والبوابة تسجّل ضغط «دخول»", "perf_report.LOGIN_CLICK" in src)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
