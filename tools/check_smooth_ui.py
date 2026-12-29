# -*- coding: utf-8 -*-
"""الشاشة لا تقف أثناء عمل الخلفية (5.12.130) — يُقاس على ويندوز نفسه.

    python tools/check_smooth_ui.py

تقرير أداءٍ من جهاز المستخدم: «تجمّد الواجهة 1 مرة — tenant_db_path»، وهو
سطرٌ يحسب مساراً ولا ينتظر شيئاً: فالشاشة كانت تنتظر دورها خلف خيطٍ آخر.
هنا يُقاس ذلك: عملُ واجهةٍ صغير مع خيوطٍ تحسب في الخلفية، ثم شاشة «صحة
النظام» وتقرير الأداء معاً على قاعدةٍ بحجم 90 م.ب.
"""
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="smooth_"))
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

OK, BAD = [], []
now = time.perf_counter


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + (f"  [{str(info)[:900]}]" if info != "" else ""), flush=True)


print(f"── 1) دور الشاشة بين الخيوط ({sys.platform} · {sys.version[:6]}"
      f" · {os.cpu_count()} معالجاً)")


def burn(stop, n):
    while not stop[0]:
        s = 0
        for i in range(2000):
            s += i
        n[0] += 1


def ui_job():
    """كحدثٍ في الواجهة: حسابٌ قصير بين نداءات Qt (كلٌّ يُفلت الدور)."""
    for _ in range(300):
        s = 0
        for i in range(400):
            s += i
        time.sleep(0)
    return s


def measure(interval, threads):
    sys.setswitchinterval(interval)
    stop, n = [0], [0]
    ts = [threading.Thread(target=burn, args=(stop, n), daemon=True)
          for _ in range(threads)]
    for x in ts:
        x.start()
    time.sleep(.05)
    n[0], t0, worst = 0, now(), 0.0
    for _ in range(12):
        t = now()
        ui_job()
        worst = max(worst, now() - t)
        if now() - t0 > .7:
            break
    rate = n[0] / (now() - t0)
    stop[0] = 1
    for x in ts:
        x.join()
    return worst, rate


base = measure(0.005, 0)[0]
print(f"    وحدها: {base * 1000:.0f} م.ث")


def row(title, iv, times=1):
    """ثلاث جولاتٍ لكل عدد خيوط — والوسيط: أجهزة الفحص مشتركةٌ متقلّبة."""
    out = {}
    for k in (1, 2, 3, 6):
        ms = sorted(measure(iv, k) for _ in range(times))
        out[k] = (ms[times // 2][0], sorted(m[1] for m in ms)[times // 2])
    print(f"    {title}: " + " · ".join(
        f"{k}: {a * 1000:5.0f} م.ث ({b:5.0f}/ث)"
        for k, (a, b) in out.items()), flush=True)
    return out


base_rate = row("بايثون كما يأتي (5 م.ث)      ", 0.005, 3)
was = row("حتى 5.12.129 (0.1 م.ث)       ", 0.0001)
main.smooth_ui()
got = row(f"إعداد البرنامج ({main.GIL_SWITCH * 1000:g} م.ث وضبطه)", main.GIL_SWITCH, 3)
main.smooth_ui()
check("الشاشة خلف خيطين (سقف الرابط): أقل من 0.4 ثانية",
      got[2][0] < 0.4, f"{got[2][0]:.2f} ث")
check("وخلف ستة: أقل من ثانية ونصف", got[6][0] < 1.5, f"{got[6][0]:.2f} ث")
# مجموع خيطين وثلاثة وستة، والوسيط من ثلاث جولاتٍ للطرفين: قياسٌ واحد على
# جهازٍ مشترك يتأرجح إلى النصف وحده. والتخاطف الحقيقي (0.1 م.ث) عُشر السرعة
many, plain, bad = (sum(x[k][1] for k in (2, 3, 6))
                    for x in (got, base_rate, was))
check("وعمل الخلفية بسرعته (لا تخاطف على القفل)", many > plain * .5,
      f"{many / plain:.2f} من سرعة بايثون — وبالتخاطف {bad / plain:.2f}")

print("── 2) تقرير الأداء وفحص النظام معاً على قاعدةٍ كبيرة")
for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import doc_edits  # noqa: E402
from services import health, perf_report, ui_watchdog as wd  # noqa: E402

with db() as c:
    doc_edits._ensure_snaps(c)
    for i in range(200):
        c.execute("INSERT INTO doc_edit_snaps VALUES(?,?,?)",
                  (9_000_000 + i, os.urandom(220_000), os.urandom(220_000)))
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import theme  # noqa: E402

theme.apply(app)
from ui.reports.diagnostics_screen import DiagnosticsScreen  # noqa: E402

for k in range(2):
    t = now()
    txt = perf_report.build()
    print(f"    إعداد التقرير وحده: {now() - t:.2f} ث")
beat, gap = [now()], [0.0, ""]
MAIN = threading.get_ident()


def tick():
    beat[0] = now()


def watch():
    while beat[0]:
        time.sleep(.02)
        g = now() - beat[0]
        if beat[0] and g > gap[0]:
            fr = sys._current_frames().get(MAIN)
            gap[0], gap[1] = g, wd._fmt_stack(fr)[1] if fr else ""


tm = QtCore.QTimer()
tm.setInterval(10)
tm.timeout.connect(tick)
tm.start()
seen = []
QtWidgets.QDialog.exec_ = lambda self: (seen.append(
    self.findChild(QtWidgets.QPlainTextEdit)), self.show(), [
        app.processEvents() for _ in range(5)], self.hide(), 1)[-1]
try:
    d = DiagnosticsScreen({"username": "admin", "role": "admin", "id": 1})
except TypeError:
    d = DiagnosticsScreen()
d.resize(1200, 800)
d.show()
threading.Thread(target=watch, daemon=True).start()
for k in range(3):
    d.run_check()
    for _ in range(3):
        app.processEvents()
        time.sleep(.01)
    beat[0], gap[0], gap[1] = now(), 0.0, ""
    t = now()
    d.show_perf()
    while getattr(d, "_checking", False) and now() - t < 30:
        app.processEvents(QtCore.QEventLoop.AllEvents, 20)
    print(f"    الجولة {k + 1}: {now() - t:.2f} ث · أطول وقفةٍ للشاشة"
          f" {gap[0]:.2f} ث")
    if gap[0] > .3:
        print(gap[1])
check("الشاشة حيّةٌ والتقرير يُعدّ والفحص يعمل (أطول وقفةٍ دون ثانية)",
      gap[0] < 1.0 and len(seen) == 3, f"{gap[0]:.2f} ث")
beat[0] = 0
print("── 3) الحارس يقول من كان يعمل في الخلفية، ويميّز نوم الجهاز")
app.processEvents()
wd._state.update(count=0, paused=0, last="", seen={}, beat=now())
wd._state["main_id"] = MAIN
wd._state["thread"] = None
wd._state["stop"] = False
wd.start()


def pump(sec):
    t0 = now()
    while now() - t0 < sec:
        app.processEvents()
        time.sleep(.01)


stop, n = [0], [0]
th = threading.Thread(target=burn, args=(stop, n), daemon=True,
                      name="link-pages")
th.start()
pump(.8)
time.sleep(4.3)                       # الشاشة واقفة
stop[0] = 1
pump(1.2)
s = wd.stalls()
check("تجمّدٌ واحد، ومعه اسم العامل في الخلفية وسطره", s["count"] == 1
      and "link-pages" in s["last"], s)
check("ويظهر في تقرير الأداء كاملاً", "link-pages" in perf_report.build())
real = time.sleep
wd.time = type("T", (), {"sleep": staticmethod(real), "perf_counter":
                         staticmethod(lambda: now() + skew[0])})
skew = [0.0]
pump(.6)
wd._state["beat"] = now()
skew[0] = 3600.0                      # الجهاز نام ساعة
pump(1.4)
s2 = wd.stalls()
check("نوم الجهاز ليس تجمّداً للشاشة", s2["count"] == 1
      and s2["paused"] == 1 and s2["paused_s"] > 3500, s2)
wd.stop()

shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(OK)} ✔  ·  {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
