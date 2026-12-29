# -*- coding: utf-8 -*-
"""ما لا يُفحص إلا على ويندوز نفسه: الشبكة · البثّ · اللمس · لوحة المفاتيح.

    python tools/win_device_check.py          (ويندوز وحده — 5.12.97)

يُشغَّل على خوادم البناء بأنواع ويندوز الثلاثة (64-بت · 32-بت · ARM) في
`.github/workflows/devices.yml`. وما لا عتاد له على الخادم (واي فاي · شاشة
لمس) يُقال إنه لم يُجرَّب، لا أنه نجح.
"""
import os
import pathlib
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ["JADEITE_DATA_DIR"] = tempfile.mkdtemp(prefix="win_dev_")
os.environ.pop("QT_QPA_PLATFORM", None)

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{info}]"), flush=True)


def note(text):
    print("  · " + text, flush=True)


if sys.platform != "win32":
    print("هذا الفحص لويندوز وحده")
    sys.exit(0)

import ctypes as C  # noqa: E402
from ctypes import wintypes as W  # noqa: E402

user32 = C.WinDLL("user32", use_last_error=True)

# ── لمسٌ محقون: يُهيَّأ قبل Qt لتراه كما ترى شاشة لمسٍ حقيقية ──


class _Info(C.Structure):
    _fields_ = [("type", C.c_uint32), ("id", C.c_uint32),
                ("frame", C.c_uint32), ("flags", C.c_uint32),
                ("device", W.HANDLE), ("hwnd", W.HWND),
                ("px", W.POINT), ("himetric", W.POINT),
                ("px_raw", W.POINT), ("himetric_raw", W.POINT),
                ("time", W.DWORD), ("history", C.c_uint32),
                ("input", C.c_int32), ("keys", W.DWORD),
                ("perf", C.c_uint64), ("button", C.c_int32)]


class _Touch(C.Structure):
    _fields_ = [("p", _Info), ("flags", C.c_uint32), ("mask", C.c_uint32),
                ("contact", W.RECT), ("contact_raw", W.RECT),
                ("orientation", C.c_uint32), ("pressure", C.c_uint32)]


injected = bool(user32.InitializeTouchInjection(1, 3))
digitizer = user32.GetSystemMetrics(94)


def touch(x, y, flags):
    t = _Touch()
    t.p.type, t.p.id, t.p.flags = 2, 0, flags
    t.p.px = W.POINT(x, y)
    t.contact = W.RECT(x - 2, y - 2, x + 2, y + 2)
    t.mask, t.orientation, t.pressure = 7, 90, 32000
    return bool(user32.InjectTouchInput(1, C.byref(t)))


from services import device  # noqa: E402

print("── 1) الجهاز")
note(device.describe())
check("مقاس الشاشة وكثافتها يُقرآن", device.screen() is not None,
      device.screen())
f = device.prepare()
check("والتكبير بين 1 و4", 1.0 <= f <= 4.0, f)

import main  # noqa: E402

for _l, fn in main.prepare_steps():
    fn()
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
check("محرّك ويندوز نفسه (لا وضع الفحص)", app.platformName() == "windows",
      app.platformName())

print("── 2) عناوين الشبكة من بطاقات ويندوز")
from services import hotspot, lan, phone_capture, photo_server  # noqa: E402

mine = lan.addresses()
for a in lan._windows():
    note(f"{a['kind']:6} {a['ip']:16} gw={int(a['gateway'])} "
         f"{a['name']} | {a['desc']}")
ps = subprocess.run(
    ["powershell", "-NoProfile", "-Command",
     "Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred |"
     " ForEach-Object IPAddress"], capture_output=True, text=True,
    timeout=60).stdout.split()
got = {a["ip"] for a in lan._windows()}
check("هي نفسها التي يقولها ويندوز", got == set(ps), (sorted(got), ps))
tok = phone_capture.new_session()
urls = phone_capture.urls(tok)
note(str(urls))
if mine:
    check("والرمز يحمل أولها", urls and f"//{mine[0]['ip']}:" in urls[0][1],
          urls)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with op.open(urls[0][1], timeout=15) as r:
        check("وصفحة الكاميرا تُفتح عليه", r.status == 200
              and "افتح الكاميرا" in r.read().decode("utf-8"))
else:
    note("لا بطاقة صالحة على هذا الخادم — لم تُجرَّب الصفحة على عنوانها")
photo_server.stop()

print("── 3) بثّ شبكةٍ من الجهاز (Wi-Fi Direct)")
check("مدعومٌ في هذا الويندوز", hotspot.supported())
hotspot.start()
t0 = time.time()
while hotspot.status()["state"] == "starting" and time.time() - t0 < 20:
    time.sleep(0.2)
s = hotspot.status()
note(f"النتيجة بعد {time.time() - t0:.1f} ث: {s['state']} {s['error']}")
if s["state"] == "on":
    check("بدأ البثّ", True)
    note(str(lan.addresses()))
else:
    # بلا بطاقة واي فاي: يصل الطلب إلى ويندوز فيرفضه — لا خطأ في الاستدعاء
    check("بلا واي فاي: رفضٌ من ويندوز لا خطأٌ في البرنامج",
          s["state"] == "failed" and (
              s["error"] in ("aborted", "timeout")
              or s["error"] in ("0x80070490", "0x80070424", "0x8007048F",
                                "0x80070426", "0x80070422")), s)
    note("لا واي فاي على الخادم — البثّ الفعلي لم يُجرَّب هنا")
hotspot.stop()
check("ويقف بعدها", not hotspot.running() and not any(
    t.name == "hotspot" for t in __import__("threading").enumerate()))

print("── 4) لوحة مفاتيح اللمس")
from services import osk  # noqa: E402

check("قراءة مكانها لا تنهار", osk.area() is None or osk.area(), osk.area())
note(f"لوحات المفاتيح الموصولة: {osk.keyboards()}")

print("── 4ب) جدار الحماية: هل يصل الجوال؟ (5.12.98)")
from services import firewall, models_web  # noqa: E402

_here = firewall.current()
note(f"شبكة الجهاز الآن: {_here} · الحال: {firewall.state(8733)}")
check("نوع شبكة الجهاز معروف من ويندوز نفسه", bool(_here), _here)
check("وحال الجدار يُقرأ من السجل", firewall.state(8733) is not None)


def _netsh(*a):
    return subprocess.run(["netsh", "advfirewall", "firewall", *a],
                          capture_output=True).returncode


def _wall(want, secs=20):
    t0 = time.time()
    while time.time() - t0 < secs:
        st = firewall.state(8733) or {}
        if all(v in (want, "ok" if want == "ok" else want)
               for k, v in st.items() if k != "Domain"):
            return True
        time.sleep(0.5)
    return False


_on = subprocess.run(["netsh", "advfirewall", "show", "allprofiles", "state"],
                     capture_output=True, text=True).stdout
note("الجدار على هذا الخادم: " + " ".join(_on.split())[:160])
if (firewall.state(8733) or {}).get("Public") == "ok":
    subprocess.run(["netsh", "advfirewall", "set", "allprofiles", "state",
                    "on"], capture_output=True)
_netsh("add", "rule", "name=win-check-block", "dir=in", "action=block",
       f"program={sys.executable}", "enable=yes")
check("قاعدة منعٍ لهذا البرنامج (كما بعد «إلغاء» سؤال ويندوز): تُعرف",
      _wall("blocked"), firewall.state(8733))
check("زرّ السماح يُرسل إلى ويندوز", models_web.firewall_allow() is True)
check("وبعده يصل الجوال على كل أنواع الشبكات — ومنها بلا إنترنت",
      _wall("ok"), firewall.state(8733))
check("والبرنامج يراه مسموحاً الآن", models_web.firewall_ok(8733) is True)
_netsh("delete", "rule", "name=win-check-block")
_netsh("delete", "rule", f"name={models_web.FW_RULE}")
if "OFF" in _on.upper():
    subprocess.run(["netsh", "advfirewall", "set", "allprofiles", "state",
                    "off"], capture_output=True)

print("── 5) لمسٌ حقيقي من ويندوز على جدول")
from ui.widgets import touch as tm  # noqa: E402

tm.install(app)
note(f"محقون={injected} · SM_DIGITIZER={digitizer} · فعّال={tm.active()}")
w = QtWidgets.QTableWidget(300, 4)
for r in range(300):
    for c in range(4):
        w.setItem(r, c, QtWidgets.QTableWidgetItem(f"{r}-{c}"))
w.setGeometry(60, 60, 620, 420)
w.setWindowFlag(QtCore.Qt.WindowStaysOnTopHint)
w.show()
w.raise_()
w.activateWindow()


def spin(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.003)




class Probe(QtCore.QObject):
    """ما يصل النافذة فعلاً: لمسٌ أم فأرة — لتشخيص ما لا يعمل."""
    n = {}

    def eventFilter(self, o, e):
        if e.type() in (194, 195, 196, 209, 2, 3, 5) and o.isWindowType():
            self.n[int(e.type())] = self.n.get(int(e.type()), 0) + 1
        return False


probe = Probe()
app.installEventFilter(probe)
user32.WindowFromPoint.argtypes = [W.POINT]
user32.WindowFromPoint.restype = W.HWND
user32.GetAncestor.argtypes = [W.HWND, C.c_uint]
user32.GetAncestor.restype = W.HWND
user32.GetWindowTextW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
user32.GetClassNameW.argtypes = [W.HWND, W.LPWSTR, C.c_int]
user32.PostMessageW.argtypes = [W.HWND, C.c_uint, C.c_size_t, C.c_ssize_t]


def top_at(px, py):
    h = user32.GetAncestor(user32.WindowFromPoint(W.POINT(px, py)), 2)
    t, c = C.create_unicode_buffer(200), C.create_unicode_buffer(200)
    user32.GetWindowTextW(h, t, 200)
    user32.GetClassNameW(h, c, 200)
    return h, c.value, t.value


spin(600)
k = w.devicePixelRatioF()
p = w.viewport().mapToGlobal(QtCore.QPoint(150, 300))
x, y = int(p.x() * k), int(p.y() * k)


def clear(px, py):
    """نافذةٌ لغيرنا فوق نافذتنا؟ تُبعد (شاشات ترحيب ويندوز على الخوادم)."""
    for _i in range(6):
        h, c_, t_ = top_at(px, py)
        if h == int(w.winId()):
            break
        note(f"نافذةٌ أخرى فوق مكان اللمس: {c_} «{t_}»")
        user32.ShowWindow(W.HWND(h), 6)
        w.raise_()
        w.activateWindow()
        spin(500)


clear(x, y)
sent = touch(x, y, 0x10000 | 0x2 | 0x4)              # نزول
for i in range(1, 16):
    spin(12)
    sent = touch(x, y - i * 14, 0x20000 | 0x2 | 0x4) and sent
spin(12)
touch(x, y - 210, 0x40000)
spin(900)
v = w.verticalScrollBar().value()
note(f"وصل النافذةَ: {probe.n} · فوق المكان: {top_at(x, y)[1:]}")
note(f"أُرسل={sent} · خطأ={C.get_last_error()} · موضع التمرير={v}")
if sent and tm.active():
    check("السحب بالإصبع يمرّر الجدول", v > 0, v)
else:
    note("لا شاشة لمسٍ يراها ويندوز على هذا الخادم — لم يُجرَّب")

# اللمسة نقرة، والسحب ليس نقرة، والضغطة المطوّلة قائمة الزر الأيمن
log = []
w.setContextMenuPolicy(QtCore.Qt.CustomContextMenu)
w.customContextMenuRequested.connect(lambda _p: log.append("menu"))
w.cellClicked.connect(lambda r, c: log.append(("cell", r, c)))
helper = tm._active
t0 = time.time()
while helper is not None and helper._fling.isActive() and time.time() - t0 < 6:
    spin(50)                              # لمسةٌ على جدولٍ يتحرك توقفه وحسب
w.verticalScrollBar().setValue(0)
spin(400)
if sent and tm.active():
    p = w.viewport().mapToGlobal(w.visualItemRect(w.item(5, 1)).center())
    x, y = int(p.x() * k), int(p.y() * k)
    for _t in range(3):
        clear(x, y)
        probe.n.clear()
        log.clear()
        a = touch(x, y, 0x10000 | 0x2 | 0x4)
        for _i in range(6):
            spin(10)
            touch(x, y, 0x20000 | 0x2 | 0x4)
        b = touch(x, y, 0x40000)
        spin(900)
        note(f"نقرة: أُرسل={a},{b} · وصل={probe.n} · فوق={top_at(x, y)[1:]}")
        if probe.n.get(196):
            break
        # رفعُ الإصبع لم يصل النافذة أصلاً: أخذته نافذةٌ لويندوز ظهرت لحظتها
        note("رفعُ الإصبع ذهب إلى نافذةٍ أخرى — تُعاد اللمسة")
    check("واللمسة نقرةٌ واحدة على الخانة نفسها", log == [("cell", 5, 1)],
          log)
    spin(700)
    log.clear()
    probe.n.clear()
    a = touch(x, y, 0x10000 | 0x2 | 0x4)
    for _i in range(100):
        spin(10)
        touch(x, y, 0x20000 | 0x2 | 0x4)
    b = touch(x, y, 0x40000)
    spin(900)
    note(f"مطوّلة: أُرسل={a},{b} · وصل={probe.n}")
    check("والضغطة المطوّلة تفتح القائمة مرةً واحدة", log == ["menu"], log)
w.close()

print(f"\nالنتيجة: {len(OK)} ناجحة · {len(BAD)} فاشلة · "
      f"{struct.calcsize('P') * 8}-bit")
sys.stdout.flush()
os._exit(1 if BAD else 0)
