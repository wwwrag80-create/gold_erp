# -*- coding: utf-8 -*-
"""البرنامج يفتح مالئاً الشاشة على أي جهاز وأي مقاسٍ وأي تكبير (5.12.116).

    python3 tools/check_full_window.py
    python tools/check_full_window.py --screens --exe dist/gold_erp/gold_erp.exe
        (ويندوز في GitHub وحده: يبدّل دقة الشاشة وتكبيرها فعلاً ثم يعيدهما)

طلب صاحب النظام ثلاثة أشياء: المقاس الحقيقي أول ما يشتغل البرنامج · لا مقاس
ثابت · يفتح مكبَّراً ويُتأكَّد أنه ملأ الشاشة، والأصغر يُكبَّر من جديد.
"""
import json
import os
import pathlib
import random
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
WIN = sys.platform == "win32"
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"   ← {str(info)[:500]}"), flush=True)


# ══════════ البرنامج كما يفتحه `main.py` ══════════
def child():
    from services import device
    device.aware()
    f = device.prepare()
    import main
    for _l, fn in main.prepare_steps():
        fn()
    from PyQt5 import QtCore, QtWidgets
    app = QtWidgets.QApplication([])
    from ui import gate_window, styles
    from ui.widgets import fill_screen, fit_screen
    from ui.widgets.table_fit import apply_screen_scale
    fit_screen.install()
    apply_screen_scale(app)
    styles.apply(app)
    from services import photo_server
    from ui.main_window import MainWindow
    # عدّة نسخٍ معاً في الفحص: كلٌّ منها كانت تأخذ منفذاً من عشرة خادم الصور،
    # فلا يبقى لفحصٍ آخر يعمل في الوقت نفسه منفذ
    photo_server.ensure_running = lambda *a, **k: None
    out = {"factor": f, "aware": awareness(os.getpid()) if WIN else 2}

    def pump(sec):
        t = time.time()
        while time.time() - t < sec:
            app.processEvents()
            time.sleep(.005)

    g = gate_window.GateWindow()
    g.on_signed_in = lambda s: None
    g.showFullScreen()
    pump(.3)
    out["gate"] = fill_screen.fills(g, whole=True)
    if not WIN:
        g.showNormal()
    g.resize(500, 300)
    pump(.05)
    small = not fill_screen.fills(g, whole=True)
    g._cover()
    pump(.2)
    out["gate_again"] = small and fill_screen.fills(g, whole=True)
    g.hide()

    w = MainWindow({"id": 1, "username": "admin", "role": "admin",
                    "full_name": "المدير"})
    w.showMaximized()
    fill_screen.keep(w)
    a = fill_screen.area(w)
    out["screen"] = (a.width(), a.height())
    pump(.2)
    out["at_once"] = fill_screen.fills(w) and w.isMaximized()
    # طلعت أصغر من الشاشة في أول لحظاتها ⇒ تُكبَّر وحدها
    w.setWindowState(QtCore.Qt.WindowNoState)
    w.resize(640, 400)
    out["was_small"] = not fill_screen.fills(w)
    pump(1.8)
    out["again"] = fill_screen.fills(w)
    f_ = w.frameGeometry()
    out["win"] = (f_.width(), f_.height())
    if WIN:
        out["real"] = real_rect(int(w.winId()))
    # تقول «مكبَّرة» ومقاسها أصغر (تأخّر النظام) ⇒ تُعاد
    if not WIN:
        w.setGeometry(0, 0, 500, 300)
        w.setWindowState(QtCore.Qt.WindowMaximized)
        pump(.1)
        w.resize(500, 300)
        pump(.05)
        stale = w.isMaximized() and not fill_screen.fills(w)
        # (وتبدّلت دقة الشاشة وهي مكبَّرة: المسار نفسه)
        w.__dict__["_fill_keeper"]._changed()
        pump(.8)
        out["stale"] = stale and fill_screen.fills(w)
    # وصغّرها صاحبها بعد ذلك ⇒ تبقى كما أراد
    w.showNormal()
    w.resize(640, 400)
    pump(1.0)
    out["users"] = w.width() <= 700 and not w.isMaximized()
    # وتبدّلت الشاشة: المكبَّرة وحدها تعود تملأ
    w.__dict__["_fill_keeper"]._changed()
    pump(.5)
    out["users_kept"] = w.width() <= 700
    w._show_from_tray()
    pump(.5)
    out["tray"] = fill_screen.fills(w)
    # أصغر من ذلك: كل الشاشات تقبل أي مقاسٍ بلا حدٍّ أدنى يخرج عنها
    m = w.minimumSizeHint()
    out["min"] = (m.width(), m.height())
    print("OUT " + json.dumps(out), flush=True)
    os._exit(0)


# ══════════ ويندوز: القراءة من خارج البرنامج ══════════
def awareness(pid):
    """0 غير واعٍ (ويندوز يمطّه) · 1 · 2 المقاس الحقيقي لكل شاشة."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = wintypes.HANDLE
    h = k.OpenProcess(0x1000, False, pid)
    v = ctypes.c_int(-1)
    ctypes.windll.shcore.GetProcessDpiAwareness(wintypes.HANDLE(h),
                                                ctypes.byref(v))
    k.CloseHandle(wintypes.HANDLE(h))
    return v.value


def real_rect(hwnd):
    """(نافذة · مساحة شاشتها · الشاشة كلها) بنقاط الشاشة الحقيقية."""
    import ctypes
    from ctypes import wintypes
    u = ctypes.windll.user32

    class MI(ctypes.Structure):
        _fields_ = [("n", wintypes.DWORD), ("mon", wintypes.RECT),
                    ("work", wintypes.RECT), ("f", wintypes.DWORD)]
    r, m = wintypes.RECT(), MI()
    m.n = ctypes.sizeof(MI)
    u.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r))
    u.MonitorFromWindow.restype = wintypes.HANDLE
    u.GetMonitorInfoW(wintypes.HANDLE(u.MonitorFromWindow(
        wintypes.HWND(hwnd), 2)), ctypes.byref(m))
    return [[x.right - x.left, x.bottom - x.top]
            for x in (r, m.work, m.mon)]


def family(pid):
    """العملية وما فتحته: ملف البرنامج قد يعمل بعمليتين (شاشة البدء ثم هو)."""
    import ctypes
    from ctypes import wintypes as t

    class PE(ctypes.Structure):
        _fields_ = [("size", t.DWORD), ("use", t.DWORD), ("pid", t.DWORD),
                    ("heap", ctypes.c_size_t), ("mod", t.DWORD),
                    ("threads", t.DWORD), ("parent", t.DWORD),
                    ("pri", t.LONG), ("flags", t.DWORD),
                    ("exe", t.WCHAR * 260)]
    k = ctypes.windll.kernel32
    k.CreateToolhelp32Snapshot.restype = t.HANDLE
    h = t.HANDLE(k.CreateToolhelp32Snapshot(2, 0))
    e, rows = PE(), []
    e.size = ctypes.sizeof(PE)
    more = k.Process32FirstW(h, ctypes.byref(e))
    while more:
        rows.append((e.pid, e.parent, e.exe.lower()))
        more = k.Process32NextW(h, ctypes.byref(e))
    k.CloseHandle(h)
    got, grew = [pid], True
    while grew:
        grew = False
        for p, up, exe in rows:
            if up in got and p not in got and "gold_erp" in exe:
                got.append(p)
                grew = True
    return got


def windows(pids):
    """[(العملية، المقبض، النوع، العنوان، المقاس)] لما يراه المستخدم منها."""
    import ctypes
    from ctypes import wintypes
    u, out = ctypes.windll.user32, []
    PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def each(h, _l):
        p = wintypes.DWORD()
        u.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(p))
        if p.value in pids and u.IsWindowVisible(wintypes.HWND(h)):
            a, b = (ctypes.create_unicode_buffer(80) for _ in range(2))
            u.GetClassNameW(wintypes.HWND(h), a, 80)
            u.GetWindowTextW(wintypes.HWND(h), b, 80)
            out.append((p.value, h, a.value, b.value, real_rect(h)[0]))
        return True
    u.EnumWindows(PROC(each), 0)
    return sorted(out, key=lambda x: -x[4][0] * x[4][1])


def picture(tag):
    """صورة الشاشة مصغّرةً في السجل (GitHub) — لا ملفّ يُنزَّل."""
    if "--pictures" not in sys.argv or "150" not in tag:
        return
    import base64
    import io
    from PIL import ImageGrab
    im = ImageGrab.grab().convert("L")
    im.thumbnail((480, 300))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=30)
    s = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(s), 3500):
        print(f"PIC {i // 3500} " + s[i:i + 3500], flush=True)


def modes():
    """الدقّات التي تقبلها شاشة هذا الجهاز."""
    out = set()
    i = 0
    while True:
        d = _devmode()
        if not _user().EnumDisplaySettingsW(None, i, _ref(d)):
            break
        out.add((d.w, d.h))
        i += 1
    return sorted(out)


def _user():
    import ctypes
    return ctypes.windll.user32


def _ref(x):
    import ctypes
    return ctypes.byref(x)


def _devmode():
    import ctypes
    from ctypes import wintypes as t

    class DM(ctypes.Structure):
        _fields_ = [("name", t.WCHAR * 32), ("spec", t.WORD),
                    ("drv", t.WORD), ("size", t.WORD), ("extra", t.WORD),
                    ("fields", t.DWORD), ("u", t.BYTE * 16),
                    ("c", t.SHORT * 5), ("form", t.WCHAR * 32),
                    ("log", t.WORD), ("bpp", t.DWORD), ("w", t.DWORD),
                    ("h", t.DWORD), ("flags", t.DWORD), ("hz", t.DWORD),
                    ("rest", t.DWORD * 8)]
    d = DM()
    d.size = ctypes.sizeof(DM)
    return d


def set_mode(w, h):
    d = _devmode()
    d.w, d.h, d.fields = w, h, 0x80000 | 0x100000
    return _user().ChangeDisplaySettingsW(_ref(d), 0) == 0


SCALES = (100, 125, 150, 175, 200, 225, 250, 300, 350, 400, 450, 500)


def scale(to=None):
    """تكبير ويندوز للشاشة الأولى: قراءته، أو ضبطه (كما تفعل الإعدادات)."""
    import ctypes
    import struct
    u = _user()
    n, m = ctypes.c_uint32(), ctypes.c_uint32()
    if u.GetDisplayConfigBufferSizes(2, _ref(n), _ref(m)):
        return None
    pa = ctypes.create_string_buffer(72 * n.value)
    mo = ctypes.create_string_buffer(64 * m.value)
    if u.QueryDisplayConfig(2, _ref(n), pa, _ref(m), mo, None):
        return None
    src = pa.raw[:12]                     # المحوّل ورقم المصدر
    get = ctypes.create_string_buffer(
        struct.pack("<iI", -3, 32) + src + b"\0" * 12, 32)
    if u.DisplayConfigGetDeviceInfo(get):
        return None
    lo, cur, hi = struct.unpack("<iii", get.raw[20:32])
    if to is None:
        return SCALES[-lo + cur], [SCALES[i] for i in range(0, -lo + hi + 1)]
    put = ctypes.create_string_buffer(
        struct.pack("<iI", -4, 24) + src
        + struct.pack("<i", SCALES.index(to) + lo), 24)
    return u.DisplayConfigSetDeviceInfo(put) == 0


# ══════════ التشغيل والحكم ══════════
def launch(size=None):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               JADEITE_GATE3D="off", QT_LOGGING_RULES="*=false",
               JADEITE_DATA_DIR=tempfile.mkdtemp(prefix="full_"))
    for k in ("GOLD_ERP_DATA_DIR", "QT_SCALE_FACTOR", "QT_FONT_DPI",
              "JADEITE_DEVICE_FACTOR", "QT_QPA_PLATFORM"):
        env.pop(k, None)
    if size:
        env["QT_QPA_PLATFORM"] = (f"vnc:size={size[0]}x{size[1]}:port="
                                  f"{random.randint(20000, 60000)}")
        env["QT_FONT_DPI"] = "96"
    r = subprocess.run([sys.executable, __file__, "--child"], env=env,
                       capture_output=True, timeout=240)
    txt = r.stdout.decode("utf-8", "replace")
    m = re.search(r"^OUT (.*)$", txt, re.M)
    return json.loads(m.group(1)) if m else {
        "error": (r.stderr.decode("utf-8", "replace") or txt)[-500:]}


def judge(nm, o):
    check(f"{nm}: البوابة تغطّي الشاشة — وإن صغرت عادت",
          o.get("gate") and o.get("gate_again"), o)
    check("  والبرنامج يفتح مالئاً الشاشة من أول لحظة", o.get("at_once"), o)
    check("  وإن طلع أصغر كبّر نفسه وحده", o.get("was_small")
          and o.get("again") and o.get("stale", True), o)
    check("  ومن صغّره بنفسه يبقى كما أراد", o.get("users")
          and o.get("users_kept") and o.get("tray"), o)
    if "real" in o:
        w, work, _m = o["real"]
        check(f"  بنقاط الشاشة الحقيقية: {w[0]}×{w[1]} على {work[0]}×"
              f"{work[1]} · المعامل {o['factor']:g}", o["aware"] == 2
              and w[0] >= work[0] - 2 and w[1] >= work[1] - 2, o)


def try_exe(exe, nm):
    env = dict(os.environ, JADEITE_DATA_DIR=tempfile.mkdtemp(prefix="exe_"))
    for k in ("QT_QPA_PLATFORM", "QT_SCALE_FACTOR", "GOLD_ERP_DATA_DIR"):
        env.pop(k, None)
    p = subprocess.Popen([exe], env=env)
    try:
        got, seen, first = None, [], None
        for _i in range(480):
            time.sleep(.02 if _i < 400 else .25)
            ws = windows(family(p.pid))
            for x in ws:
                row = (x[2], x[3], x[4], awareness(x[0]))
                if row not in seen:
                    seen.append(row)
            if ws:
                first = awareness(ws[0][0]) if first is None else first
                got = real_rect(ws[0][1])
                if got[0][0] >= got[2][0] and got[0][1] >= got[2][1]:
                    break
        time.sleep(4)
        picture(re.sub(r"\W+", "_", nm))
        print("  · النوافذ:", [(s[0][:30], s[1][:24], s[2], s[3])
                              for s in seen][:7], "· عمليات:",
              len(family(p.pid)))
        check(f"{nm}: البرنامج المبني يرى المقاس الحقيقي من أول نافذةٍ له",
              first == 2 and all(s[3] == 2 for s in seen), (first, got))
        check("  وبوابته تغطّي الشاشة كلها", got and got[0][0] >= got[2][0]
              and got[0][1] >= got[2][1], got)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)],
                       capture_output=True)
        time.sleep(1.5)


def on_windows():
    from services import device
    device.aware()
    exe = sys.argv[sys.argv.index("--exe") + 1] if "--exe" in sys.argv \
        else ""
    if "--screens" not in sys.argv:
        judge("هذا الجهاز", launch())
        if exe:
            try_exe(exe, "هذا الجهاز")
        return
    d = _devmode()
    _user().EnumDisplaySettingsW(None, 0xFFFFFFFF, _ref(d))
    was, sc = (d.w, d.h), scale()
    have = modes()
    print(f"  · الشاشة الآن {was} · التكبير {sc} · الدقّات {have}")
    want = [m for m in ((1024, 768), (1280, 720), (1366, 768), (1600, 900),
                        (1920, 1080), (2560, 1440), (3840, 2160))
            if m in have] or [was]
    tried = 0
    try:
        for m in want:
            if not set_mode(*m):
                print(f"  · الدقة {m} لم تُقبل")
                continue
            time.sleep(1)
            s = scale()
            for z in ([z for z in (100, 150, 200) if z in s[1]] if s
                      else [0]):
                if z and not scale(z):
                    print(f"  · التكبير {z}% لم يُقبل")
                    continue
                time.sleep(1)
                nm = f"{m[0]}×{m[1]}" + (f" بتكبير {z}%" if z else "")
                judge(nm, launch())
                tried += 1
                if exe and (m in (want[0], want[-1])):
                    try_exe(exe, nm)
    finally:
        set_mode(*was)
        if sc:
            scale(sc[0])
    check("جُرّب مقاسٌ واحد على الأقل", tried, want)


if __name__ == "__main__":
    if "--child" in sys.argv:
        child()
    print("── البرنامج يملأ الشاشة على كل مقاس")
    if WIN:
        on_windows()
    else:
        SIZES = [(800, 600), (1024, 560), (1366, 728), (1920, 1040),
                 (3840, 2088)]
        with ThreadPoolExecutor(3) as ex:
            for s, o in zip(SIZES, ex.map(launch, SIZES)):
                judge(f"{s[0]}×{s[1]}", o)
                check("  وأصغر مقاسٍ يقبله أصغر من أي شاشة",
                      o.get("min", [9999])[0] <= 640
                      and o["min"][1] <= 480, o.get("min"))
        src = (ROOT / "main.py").read_text(encoding="utf-8")
        body = src[src.index("def main():"):]
        check("المقاس الحقيقي أول ما يُطلب في البرنامج",
              0 < body.index("device.aware()") < body.index("QtWidgets")
              and body.index("device.aware()") < body.index("from ui"))
        from core import build
        check("وملف البرنامج نفسه يحمل الإعلان لويندوز",
              "PerMonitor" in build.MANIFEST and "true/pm" in build.MANIFEST)
    print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
    sys.stdout.flush()
    os._exit(1 if BAD else 0)
