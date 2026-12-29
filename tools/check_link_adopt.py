# -*- coding: utf-8 -*-
"""اعتماد رابط المدير القديم نفسه على كمبيوترٍ جديد (5.12.136).

    python3 tools/check_link_adopt.py

* الرابط يُقرأ كما يُلصق من واتساب، وما ليس رابط المدير يُرفض.
* الجهاز يأخذ اسم القديم في Tailscale، والرمز القديم يُحفظ — فيصير الرابط هو
  نفسه حرفاً بحرف ويُفتح.
* أي تعثّر (الاسم محجوز · حسابٌ آخر · Tailscale مفصول · نسخةٌ قديمة): يعود
  الاسم كما كان ولا يُمسّ الرمز، ويقال ما يُفعل.
"""
import json
import os
import pathlib
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_adopt_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MANAGER_CLOUD_URL"] = "http://127.0.0.1:1"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import link_adopt as la, models_web as mw, photo_server as ps  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{str(info)[:600]}]"), flush=True)


# ══ Tailscale مصغّر: أسماءٌ فريدة في الحساب، والمكرر يأخذ «-1» كالحقيقي ══
class TS:
    net, os_name, me, peers = "tail1a2b.ts.net", "DESKTOP-NEW9", "desktop-new9", ["old-office"]
    installed, running, pinned, modern, hide, lag = True, True, False, True, False, 0
    route, log = None, []
    pending = None


def fake(args, timeout=25):
    TS.log.append(list(args))
    if not TS.installed:
        return None
    if args[:2] == ["status", "--json"]:
        if TS.pending and TS.lag <= 0:
            TS.me, TS.pending = TS.pending, None
        TS.lag -= 1
        d = {"BackendState": "Running" if TS.running else "NeedsLogin",
             "Self": {"DNSName": f"{TS.me}.{TS.net}." if TS.running else "", "HostName": TS.os_name},
             "Peer": None if TS.hide else {str(i): {"DNSName": f"{p}.{TS.net}.", "Online": False} for i, p in enumerate(TS.peers)}}
        if not TS.running:
            d["AuthURL"] = "https://login.tailscale.com/a/abc"
        return 0, json.dumps(d)
    if args[0] == "set":
        if not TS.modern:
            return 2, "flag provided but not defined: -hostname"
        n = args[1].split("=", 1)[1]
        TS.os_name = n
        n = n.lower()
        if not TS.pinned:
            TS.pending = n + "-1" if n in TS.peers else n
        return 0, ""
    if args[:2] == ["serve", "reset"]:
        TS.route = None
        return 0, ""
    if "--bg" in args:
        TS.route = (args[0], TS.pending or TS.me)
        return 0, ""
    return 0, ""


mw.RUNNER = fake
mw.warm_async = lambda: None
la.STEP, la.WAIT = 0.01, 0.6
OLD_TOK = "oLd_Token-1234567890abcD"
OLD = f"https://old-office.tail1a2b.ts.net/m/{OLD_TOK}"


def adopt(*a):
    """كما في النافذة: في خيطٍ خلفي، والخطأ يعود لمن ناداه."""
    import threading
    out = {}

    def go():
        try:
            out["r"] = la.adopt(*a)
        except Exception as x:                       # noqa: BLE001
            out["e"] = x
    t = threading.Thread(target=go)
    t.start()
    t.join(20)
    if "e" in out:
        raise out["e"]
    return out["r"]


def reset(**k):
    TS.net, TS.os_name, TS.me, TS.peers = "tail1a2b.ts.net", "DESKTOP-NEW9", "desktop-new9", []
    TS.installed, TS.running, TS.pinned, TS.modern, TS.hide, TS.lag = True, True, False, True, False, 0
    TS.pending, TS.log = None, []
    for a, b in k.items():
        setattr(TS, a, b)
    with db() as c:
        t = mw.regenerate(c, "t")
        mw.set_mode(c, "funnel")
        mw.set_enabled(c, True)
        mw._set(c, mw.K_TS_DNS, "desktop-new9.tail1a2b.ts.net")
    return t


def now():
    with db(readonly=True) as c:
        return mw._get(c, mw.K_TOKEN), mw._get(c, mw.K_TS_DNS), mw.settings(c)["mode"]


print("── 1) قراءة الرابط الملصوق")
H = "old-office.tail1a2b.ts.net"
good = [OLD, OLD + "/", f"  {OLD}\n", f"رابط المدير:\n{OLD}\nافتحه", OLD.replace("https://", ""), OLD.replace("https", "http"),
        OLD + "/stmt?acc=5&per=all", OLD.upper().replace(OLD_TOK.upper(), OLD_TOK), OLD.replace(".net/", ".net:443/")]
check("كما هو، ومعه كلام، وبلا https، ومن صفحةٍ من صفحاته", all(la.parse(x) == (H, OLD_TOK, False) for x in good), [la.parse(x) for x in good])
check("ومن الرابط الإضافي (وخاصّه)", la.parse(f"https://gold-erp.pages.dev/m/#{H}/{OLD_TOK}") == (H, OLD_TOK, False)
      and la.parse(f"https://gold-erp.pages.dev/m/#{H}/{OLD_TOK}/s") == (H, OLD_TOK, True)
      and la.parse(f"https://gold-erp.pages.dev/m/%23{H}%2F{OLD_TOK}") == (H, OLD_TOK, False))
bad = ["", None, "مرحبا", "https://google.com/m/" + OLD_TOK, f"https://{H}/", f"https://{H}/m/", f"https://{H}/m/short", f"https://{H}/x/{OLD_TOK}",
       f"http://192.168.1.5:8740/m/{OLD_TOK}", f"https://evil.com/?u=ts.net/m/{OLD_TOK}", f"https://-a.tail1.ts.net/m/{OLD_TOK}x y"[:20]]
check("وما ليس رابط المدير يُرفض", not any(la.parse(x) for x in bad), [x for x in bad if la.parse(x)])
check("ولا يصل أمرَ Tailscale إلا اسمٌ سليم", not any(la.parse(f"https://a{ch}b.tail1a2b.ts.net/m/{OLD_TOK}") and set(la.parse(f"https://a{ch}b.tail1a2b.ts.net/m/{OLD_TOK}")[0]) - set("abcdefghijklmnopqrstuvwxyz0123456789-.") for ch in " ;&|\"'`$=_/\\"))

print("── 2) كمبيوترٌ جديد والاسم متاح")
try:
    la.adopt(OLD)
    e = ""
except RuntimeError as x:
    e = str(x)
check("لا يجري على خيط الواجهة أبداً (فلا تتجمّد الشاشة)", "خيط" in e)
reset(lag=3)
r = adopt(OLD, "admin")
check("صار الرابط هو القديم نفسه حرفاً بحرف", r["ok"] and r["url"] == OLD and now() == (OLD_TOK, H, "funnel"), (r, now()))
check("والتوجيه أُعيد بالاسم الجديد بعد تغييره", TS.route == ("funnel", "old-office") and TS.me == "old-office", (TS.route, TS.me))
w = mw.handle("GET", [OLD_TOK], {}, {"Host": H, "X-Forwarded-Proto": "https"}, None)
check("ويُفتح به الرابط", w["code"] == 200 and w["headers"].get("X-MW") == "1" and not w["headers"].get("X-MW-Gone"), w["code"])
n = len(TS.log)
r = adopt(OLD, "admin")
check("واعتماده ثانيةً: لا يُغيَّر شيء ولا يُسمّى من جديد", r["ok"] and r["url"] == OLD and not [x for x in TS.log[n:] if x[0] == "set"], TS.log[n:])
with db() as c:
    mw.set_pin(c, "4826", "t")
    sec = mw._get(c, mw.K_SECRET)
    mw._set(c, mw.K_TOKEN, "another-token-000000000")
ck = {"Cookie": f"{mw.COOKIE}={mw._cookie_value(OLD_TOK, sec, mw._get(db(readonly=True).__enter__(), mw.K_PIN))}"}
adopt(OLD, "admin")
w = mw.handle("GET", [OLD_TOK], {}, ck, None)
check("والجوال الذي أدخل الرمز من قبل لا يُسأل عنه ثانيةً", w["code"] == 200 and "رمز الدخول" not in str(w["body"])[:4000], w["code"])
with db() as c:
    mw.set_pin(c, "", "t")

print("── 3) أي تعثّر: الرابط الحالي يبقى كما هو")


def same(name, step, tok, r, me="desktop-new9", mode="funnel"):
    check(name, r["ok"] is False and r["step"] == step and r["message"] and now() == (tok, "desktop-new9.tail1a2b.ts.net", mode)
          and (TS.pending or TS.me) == me, (r, now(), TS.me, TS.pending))


t = reset(peers=["old-office"])
r = adopt(OLD)
same("الاسم ما زال للكمبيوتر القديم: يقال ذلك قبل أي تغيير", "taken", t, r)
check("ولم يُلمس اسم هذا الجهاز", not [x for x in TS.log if x[0] == "set"] and r["page"].startswith("https://login.tailscale.com/admin/"))
t = reset(peers=["old-office"], hide=True, lag=2)
same("ولو لم يظهر القديم في القائمة (فأخذ «-1»): يُعاد الاسم كما كان", "taken", t, adopt(OLD))
TS.peers = ["old-pc"]
r = adopt(OLD)
check("وبعد تسمية القديم old-pc: ينجح من أول محاولة", r["ok"] and r["url"] == OLD, r)
t = reset(pinned=True)
same("اسمٌ مثبّتٌ يدوياً في الموقع", "fixed_name", t, adopt(OLD))
t = reset(net="tailzzzz.ts.net")
with db() as c:
    mw._set(c, mw.K_TS_DNS, "desktop-new9.tail1a2b.ts.net")
r = adopt(OLD)
same("حساب Tailscale آخر", "account", t, r)
check("ويُذكر الحسابان", r["want"] == "tail1a2b.ts.net" and r["have"] == "tailzzzz.ts.net")
t = reset(running=False)
r = adopt(OLD)
same("Tailscale غير متصل", "ts_off", t, r)
check("ومعه رابط تسجيل الدخول", r["login_url"].startswith("https://login.tailscale.com/"))
t = reset(installed=False)
same("Tailscale غير مثبّت", "no_ts", t, adopt(OLD))
t = reset(modern=False)
r = adopt(OLD)
same("نسخة Tailscale قديمة", "set", t, r)
check("ويقال «حدّثها»", "حدّثها" in r["message"], r)
t = reset()
_loc = mw._locate_tenant
mw._locate_tenant = lambda x: "tenant-b"
try:
    adopt(OLD)
    e = ""
except ValueError as x:
    e = str(x)
mw._locate_tenant = _loc
check("رابط حسابٍ آخر على هذا الجهاز لا يُؤخذ منه", "حسابٍ آخر" in e and now()[0] == t and not [x for x in TS.log if x[0] == "set"], e)

print("── 4) من شبكة المصنع أو الخاص")
reset()
with db() as c:
    mw.set_mode(c, "lan")
r = adopt(OLD)
check("كان على الشبكة المحلية: يصير عبر الإنترنت", r["ok"] and r["url"] == OLD and now()[2] == "funnel", (r, now()))
reset()
r = adopt(f"https://gold-erp.pages.dev/m/#{H}/{OLD_TOK}/s")
check("والخاص يبقى خاصاً", r["ok"] and now()[2] == "serve" and TS.route[0] == "serve", (r, now()))

print("── 5) من نافذة «رابط المدير»")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import link_quick_dialog as lqd, theme  # noqa: E402
from ui.models_link_dialog import ModelsLinkDialog  # noqa: E402

theme.apply(app)
lqd.report_link = lambda *a, **k: None
t = reset(peers=["old-office"])
mw.activate("t")


def settle(d, sec=8):
    end = time.time() + sec
    time.sleep(0.2)
    while time.time() < end:
        app.processEvents()
        if d._job is None and d.url.text():
            break
        time.sleep(0.01)
    app.processEvents()


d = ModelsLinkDialog(None, {"username": "admin", "is_super": 1})
d._keeper_now = d._cloud_kick = lambda *a: None
d.show()
for _ in range(60):
    app.processEvents()
    time.sleep(0.01)
settle(d)
CUR = f"https://desktop-new9.tail1a2b.ts.net/m/{t}"
check("تعرض الرابط الحالي", d.url.text() == CUR, d.url.text())
d._ask_old = lambda: f"تفضل {OLD}"
d.btn_adopt.click()
settle(d)
s = d.status.text()
check("الاسم محجوز: خطواتٌ واضحة بباب Tailscale، والرابط الحالي معروضٌ كما هو", d.url.text() == CUR and la.MACHINES in s and "old-pc" in s and "old-office" in s and "رابطك الحالي يبقى كما هو" in s, s)
d.grab().save(os.environ["SHOT"] + "1.png") if os.environ.get("SHOT") else None
from PyQt5 import QtCore  # noqa: E402

for _ in range(20):                      # شاشة لابتوب 1366×768 وشريط المهام
    d.screen = lambda: type("S", (), {"availableGeometry": lambda s: QtCore.QRect(0, 0, 1366, 728)})()
    app.processEvents()
    d._tall()
    time.sleep(0.01)
low = [w.text()[:25] for w in d.findChildren(QtWidgets.QLabel) if w.isVisible() and w.wordWrap() and w.text() and w.height() + 1 < w.heightForWidth(w.width())]
check("ولا سطر مقصوص في النافذة", not low, low)
TS.peers = ["old-pc"]
d.btn_adopt.click()
settle(d)
check("ثم ينجح: يُعرض القديم نفسه ورمزه المربّع", d.url.text() == OLD and "اعتُمد رابطك القديم نفسه" in d.status.text() and not d.qr.pixmap().isNull() and d.btn_adopt.isEnabled(), (d.url.text(), d.status.text()))
d.grab().save(os.environ["SHOT"] + "2.png") if os.environ.get("SHOT") else None
d._ask_old = lambda: None
d.btn_adopt.click()
check("والإلغاء لا يفعل شيئاً", d._job is None and d.url.text() == OLD)
for a, b, z in ((760, 700, 1), (640, 640, 1)):
    d.resize(a, b)
    app.processEvents()
    over = [w.text()[:20] for w in d.findChildren(QtWidgets.QPushButton) if w.isVisible() and w.width() < w.sizeHint().width() - 2]
    check(f"والأزرار كاملة النص بعرض {d.width()}", not over, over)
d.close()
print(f"\n{len(OK)} ✔  {len(BAD)} ✘")
sys.stdout.flush()
import shutil  # noqa: E402

shutil.rmtree(T, ignore_errors=True)
os._exit(1 if BAD else 0)
