# -*- coding: utf-8 -*-
"""نافذة الرابط تُفتح فوراً والنسخة السحابية تُجهَّز في الخلفية (5.12.141).

    python tools/check_link_smooth.py

تقرير أداءٍ من جهاز المستخدم (ويندوز · 24 معالجاً): «تجمّد الواجهة 12.8 ثانية»
عند فتح نافذة الرابط بعد تشغيل البرنامج، وفي الخلفية خيطان: `link-cloud` يرسم
صفحات النسخة و`models-web-warm` يصغّر صور الدليل. هنا الموقف نفسه بالنافذة
الرئيسية وصورٍ حقيقية، ويُقاس كم وقفت الشاشة.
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
sys.path.insert(0, str(ROOT / "tools"))
os.chdir(ROOT)
T = pathlib.Path(tempfile.mkdtemp(prefix="lsmooth_"))
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = str(T)
os.environ["MANAGER_CLOUD_URL"] = "http://127.0.0.1:9"
if "--native" not in sys.argv:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

main.smooth_ui()
for _l, f in main.prepare_steps():
    f()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from PIL import Image  # noqa: E402

import full_seed  # noqa: E402
from database.database import db  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from services import link_cloud as lc, link_keeper, models_web as mw  # noqa: E402
from ui import theme  # noqa: E402
from ui.link_quick_dialog import LinkQuickDialog  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.models_link_dialog import ModelsLinkDialog  # noqa: E402
from ui.widgets import fit_screen  # noqa: E402

OK, BAD = [], []
now = time.perf_counter


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + (f"  [{str(info)[:900]}]" if info != "" else ""), flush=True)


theme.apply(app)
fit_screen.install()
link_keeper.public_now = lambda *a, **k: None     # بلا إنترنت هنا
with db() as c:
    full_seed.seed(c, n_wo=60)
    mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "funnel")
    mw._set(c, mw.K_TS_DNS, "a.b.ts.net")
noise = Image.effect_noise((1600, 1200), 60).convert("RGB")
for i in range(40):
    noise.rotate(i).save(str(mc.images_dir() / f"P{i}.jpg"), quality=85)
with db(readonly=True) as c:
    W = lc._who(c)
mw.peek = lambda *a, **k: {
    "settings": SET, "url": "https://a.b.ts.net/m/" + W["token"], "ts": {},
    "lan": "", "running": True, "ts_down": False}
with db(readonly=True) as c:
    SET = mw.settings(c)
USER = {"id": 1, "username": "admin", "role": "admin", "role_local": "admin",
        "is_super": True}
win = MainWindow(USER)
win.resize(1500, 900)
win.show()

beat, gap = [now()], [0.0]
pulse = QtCore.QTimer()
pulse.setInterval(20)


def tick():
    t = now()
    gap[0] = max(gap[0], t - beat[0])
    beat[0] = t


pulse.timeout.connect(tick)
pulse.start()


def pump(sec):
    t0 = now()
    while now() - t0 < sec:
        app.processEvents(QtCore.QEventLoop.AllEvents, 20)
        time.sleep(.002)


stop, pages = [0], [0]


def cloud():
    """النسخة تُجهَّز من أولها مرةً بعد مرة — كأول دقائق البرنامج."""
    while not stop[0]:
        lc.forget()
        try:
            pages[0] += lc.build(W, None, lc.REST, True)["pages"]
        except Exception as e:                       # noqa: BLE001
            print("  !", repr(e)[:300])
            return


def go(cls, **k):
    """يفتح النافذة كما يفتحها المستخدم — ويعيد أطول وقفةٍ للشاشة."""
    pump(.2)
    beat[0], gap[0], t = now(), 0.0, now()
    QtCore.QTimer.singleShot(1200, lambda: [
        x.close() for x in app.topLevelWidgets()
        if isinstance(x, (ModelsLinkDialog, LinkQuickDialog))])
    cls(win, USER, **k).exec_()
    tick()
    return max(gap[0], now() - t - 1.6)


def rounds(title, n):
    out = [max(go(ModelsLinkDialog), go(LinkQuickDialog, auto=False))
           for _ in range(n)]
    print(f"    {title}: " + " · ".join(f"{x:.2f}" for x in out) + " ث",
          flush=True)
    return max(out)


print(f"── نافذة الرابط ({sys.platform} · {os.cpu_count()} معالجاً ·"
      f" {app.platformName()})")
pump(1.0)
alone = rounds("وحدها", 2)
ts = [threading.Thread(target=cloud, daemon=True, name="link-cloud")]
ts[0].start()
mw.warm_async()
busy = rounds("والنسخة تُجهَّز والصور تُصغَّر", 5)
stop[0] = 1
print(f"    رُسمت في الخلفية: {pages[0] + len(lc._KEEP)} صفحة")
check("الشاشة لا تقف ثانيةً وعمل الرابط في الخلفية", busy < 1.0,
      f"{busy:.2f} ث · وحدها {alone:.2f}")
check("والنسخة تتقدّم أثناء ذلك", pages[0] + len(lc._KEEP) > 20,
      pages[0] + len(lc._KEEP))
shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(OK)} ✔  ·  {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
