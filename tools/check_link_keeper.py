"""5.8.5: حارس رابط المدير — يعمل ولو انطفأت الشاشة أو نام الجهاز.

    python3 tools/check_link_keeper.py

يُختبر منطق الحارس بلا ويندوز: طلب «النظام مطلوب» يُطلب ما دام الرابط
مفعّلاً والخيار مختاراً ويُرفع بإيقاف أيّهما، والاستيقاظ من النوم أو توقّف
الخادم يعيد الرابط مرةً واحدة، وقراءة إعداد الغطاء من ناتج powercfg بأي
لغة، والبدء مع ويندوز يتبع الرابط.
"""
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="keeper_")
os.environ["GOLD_ERP_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import link_keeper as lk, models_web as mw  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


calls, restarts = [], []
lk._execution_state = lambda flags: calls.append(flags) or True
lk._restart_link = lambda why="": restarts.append(why) or True
lk._hold_lid = lambda on: None
alive = {"v": True}
lk._server_alive = lambda: alive["v"]
_apply_now = lk.apply_now
lk.apply_now = lambda: None          # الفحص يقود الحارس بيده — بلا خيط
routes = []
_route_async = lk._route_async
lk._route_async = lambda: routes.append(1) or True    # حارس الطريق: يُعدّ فقط
_real_probe = lk._probe


def set_link(on):
    with db() as c:
        mw._set(c, mw.K_ENABLED, "1" if on else "0")


print("── الجهاز لا ينام ما دام الرابط مفعّلاً")
set_link(False)
check("الخيار مختارٌ افتراضاً", lk.always_on())
check("والرابط موقوف ⇒ لا شيء", lk.tick(1000.0) == [] and not calls, calls)
set_link(True)
did = lk.tick(1030.0)
check("تفعيل الرابط ⇒ طلب «النظام مطلوب» (مستمر)", "awake" in did and calls
      and calls[-1] & lk.ES_SYSTEM_REQUIRED and calls[-1] & lk.ES_CONTINUOUS,
      (did, calls))
check("والشاشة تبقى تنطفئ (لا طلب للشاشة)",
      not any(c & 0x00000002 for c in calls), calls)
n = len(calls)
lk.tick(1060.0)
check("الفحص التالي يجدّد الطلب", len(calls) > n)
lk.set_always_on(False, "t")
did = lk.tick(1090.0)
check("إيقاف الخيار يرفع الطلب", "released" in did
      and calls[-1] == lk.ES_CONTINUOUS, (did, calls[-1:]))
lk.set_always_on(True, "t")
lk.tick(1120.0)
set_link(False)
did = lk.tick(1150.0)
check("وإيقاف الرابط يرفعه", "released" in did and not lk._STATE["awake"])

print("── الاستيقاظ وتوقّف الخادم")
set_link(True)
lk.tick(2000.0)
restarts.clear()
did = lk.tick(2000.0 + lk.WAKE_GAP + 600)
check("قفزةٌ في الوقت (نام ثم استيقظ) ⇒ يعود الرابط", "wake" in did
      and restarts == ["wake"], (did, restarts))
restarts.clear()
alive["v"] = False
did = lk.tick(lk._STATE["last"] + 30)
check("توقّف الخادم ⇒ يعود الرابط", "server" in did and restarts == ["server"],
      (did, restarts))
alive["v"] = True
restarts.clear()
did = lk.tick(lk._STATE["last"] + 30)
check("وفي الحال العادية لا إعادة", restarts == [] and "wake" not in did, did)

print("── حارس الطريق (5.12.2): لحظةً بلحظة")
check("يفحص كل 5 ثوانٍ (لا كل دقيقتين)", lk.CHECK_EVERY <= 5
      and lk.ROUTE_EVERY <= 5 and lk.TS_EVERY <= 15 and lk.NAME_EVERY <= 30,
      (lk.CHECK_EVERY, lk.ROUTE_EVERY, lk.TS_EVERY, lk.NAME_EVERY))
routes.clear()
lk._STATE["route_at"] = 0.0
t0 = lk._STATE["last"] + 5
did = lk.tick(t0)
check("فحص الطريق في موعده", "route" in did and routes == [1], did)
did = lk.tick(t0 + 2)
check("ولا يتكرّر قبل موعده", "route" not in did and routes == [1], did)
did = lk.tick(t0 + lk.ROUTE_EVERY + 1)
check("ثم بعد 5 ثوانٍ", "route" in did and routes == [1, 1], did)
lk._STATE["restarting"] = True
lk._STATE["route_at"] = 0.0
did = lk.tick(lk._STATE["last"] + 5)
check("ولا يُفحص الطريق أثناء إعادة تشغيل الرابط", "route" not in did, did)
lk._STATE["restarting"] = False

from services import photo_server as ps  # noqa: E402
import socket  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

# المنفذ المعتاد مشغول واثنان يبدآن الخادم معاً: منفذٌ واحد لا يتغيّر بعدها
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    BASE = min(_s.getsockname()[1], 65000)


def _two(free_after=None):
    """(ما أُعطي للأول، ما أُعطي للثاني، ما بقي) والمنفذ المعتاد ممسوك."""
    hold = ps._bind(BASE)
    got = {}
    ts = [threading.Thread(target=lambda w=w: got.update(
        {w: ps.ensure_running(port=BASE, wait=w)})) for w in (0.0, 2.0)]
    ts[0].start()
    ts[0].join(10)
    ps._state["server"], keep = None, ps._state["server"]
    ts[1].start()                        # لم يرَ الأولَ بعد — كالسباق نفسه
    time.sleep(0.2)
    ps._state["server"] = keep
    if free_after is not None:
        time.sleep(free_after)
        hold.server_close()
    ts[1].join(10)
    end = ps.current()
    alive = [t for t in threading.enumerate() if t.name == "photo-server"]
    ps.stop()
    hold.server_close()
    until = time.time() + 20             # جهازٌ مزدحم يتأخر — لا يُحسب خطأً
    for t in alive:
        t.join(max(.1, until - time.time()))
    return got, end, len(alive), any(t.is_alive() for t in alive)


g, e, n, left = _two()
check("المنفذ المعتاد مشغول واثنان يبدآن معاً: خادمٌ واحد ومنفذٌ لا يتغيّر",
      g[0.0] == g[2.0] == e and e[1] != BASE and n == 1 and not left,
      (g, e, n, left))
g, e, n, left = _two(free_after=0.3)
check("وإن فرغ المعتاد أثناء الانتظار: يُؤخذ هو (رابط المدير المحفوظ)،"
      " ويُغلق الاثنان معاً", g[2.0] == e and e[1] == BASE and not left,
      (g, e, n, left))
PORT = 8733
cur = {"addr": ("192.168.1.5", PORT)}
ps.current = lambda: cur["addr"]
hard = []
ps.stop = lambda: hard.append("stop") or True
ps.ensure_running = lambda port=PORT, wait=0: (hard.append(("start", port))
                                               or cur["addr"])
TS = {"targets": [8740], "funnel": True, "state": "Running", "login": ""}
ts_calls = []


def fake_ts(args, timeout=25):
    ts_calls.append(list(args))
    if args[:2] == ["status", "--json"]:
        d = {"BackendState": TS["state"],
             "Self": {"DNSName": "pc.tail1.ts.net." if TS["state"] ==
                      "Running" else ""}}
        if TS["login"]:
            d["AuthURL"] = TS["login"]
        return 0, json.dumps(d)
    if args == ["up"]:
        TS["state"] = "Running"
        return 0, ""
    if args[:1] in (["funnel"], ["serve"]) and "status" in args:
        tg = ",".join(f'"https://pc.tail1.ts.net:443/": {{"Proxy": '
                      f'"http://127.0.0.1:{p}"}}' for p in TS["targets"])
        return 0, ('{"Web": {' + tg + '}, "AllowFunnel": {"pc:443": '
                   + ("true" if TS["funnel"] else "false") + '}}')
    if args[:2] == ["serve", "reset"]:
        TS["targets"] = []
        return 0, ""
    if args[:1] in (["funnel"], ["serve"]) and "--bg" in args:
        TS["targets"] = [int(args[-1])]
        return 0, ""
    return 0, ""


mw.RUNNER = fake_ts
NET = {"local": (200, {"X-MW": "1"}), "name": [(200, {"X-MW": "1"})]}
probes = []


def fake_probe(url, timeout=10):
    probes.append(url)
    if url.startswith("http://127.0.0.1"):
        c, h = NET["local"]
        return c, h, ""
    seq = NET["name"]
    c, h = seq.pop(0) if len(seq) > 1 else seq[0]
    return c, h, ""


lk._probe = fake_probe
set_link(False)
r = lk.check_route()
check("الرابط موقوف: لا فحص ولا إصلاح", r["ok"] is None and r["step"] == "off")
set_link(True)
with db() as c:
    mw.ensure_token(c)
    mw.set_mode(c, "funnel")
restarts.clear()
cur["addr"] = None
r = lk.check_route()
check("الخادم متوقف ⇒ يُعاد تشغيل الرابط", r["ok"] is False
      and r["step"] == "server" and restarts == ["route"], (r, restarts))
cur["addr"] = ("192.168.1.5", PORT)
ps._routes.pop(mw.PREFIX, None)
r = lk.check_route(full=True)
check("مسار الرابط غائبٌ عن الخادم ⇒ يُسجَّل", mw.PREFIX in ps._routes
      and "register" in r["fixed"], r)
check("Tailscale موجّهٌ إلى منفذٍ قديم ⇒ يُعاد توجيهه إلى منفذ البرنامج",
      ["funnel", "--bg", str(PORT)] in ts_calls and TS["targets"] == [PORT]
      and "ts_route" in r["fixed"] and r["ok"] is True, (r, ts_calls[-3:]))
check("والاسم الثابت يُجرَّب من الجهاز نفسه",
      any(u.startswith("https://pc.tail1.ts.net/m/") for u in probes), probes)
ts_calls.clear()
r = lk.check_route()
check("الفحص التالي بعد ثوانٍ: البرنامج وحده (لا يُشغَّل Tailscale كل 5 ثوانٍ)",
      r["ok"] is True and r["fixed"] == [] and ts_calls == [], ts_calls)
r = lk.check_route(full=True)
check("والطريق سليم ⇒ لا يُمسّ شيء", r["ok"] is True and r["fixed"] == []
      and not any("--bg" in c or "reset" in c for c in ts_calls), ts_calls)
# 5.12.3: Tailscale يمرّر ردّ البرنامج باسم رأسٍ آخر الحالة («X-Mw»)
NET["name"] = [(200, {"X-Mw": "1"})]
ts_calls.clear()
lk._STATE["reapplied"] = 0.0
r = lk.check_route(full=True)
r = lk.check_route(full=True)
check("ردّ البرنامج عبر Tailscale باسم «X-Mw» = سليم (لا إعادة توجيهٍ تقطعه)",
      r["ok"] is True and r["step"] == "ok" and r["fixed"] == []
      and not any("--bg" in c or "reset" in c for c in ts_calls),
      (r, ts_calls))
check("والعلامة تُقرأ بأي حالة حروف", lk._ours({"x-mw": "1"})
      and lk._ours({"X-Mw": "1"}) and lk._ours({"X-MW": "1"})
      and not lk._ours({"X-Mw": "0"}) and not lk._ours({}))
lk._STATE["reapplied"] = 0.0
NET["name"] = [(502, {})]
r = lk.check_route(full=True)
check("ردٌّ خاطئٌ واحد ⇒ لا يُحكم بانقطاع، ويُعاد التأكد بعد 5 ثوانٍ",
      r["ok"] is True and r["fixed"] == [] and lk._STATE["ts_at"] == 0.0, r)
NET["name"] = [(502, {}), (200, {"X-MW": "1"})]
ts_calls.clear()
r = lk.check_route(full=True)
check("ردّان خاطئان (502) ⇒ يُعاد التوجيه فيعمل",
      r["ok"] is True and "ts_reroute" in r["fixed"], r)
check("وإعادة التوجيه في مكانه بلا «serve reset» (بلا لحظة انقطاع)",
      ["funnel", "--bg", str(PORT)] in ts_calls
      and ["serve", "reset"] not in ts_calls, ts_calls)
NET["name"] = [(502, {})]
lk.check_route(full=True)
ts_calls.clear()
r = lk.check_route(full=True)
check("ولا يُعاد التوجيه مرةً أخرى قبل دقيقة (بلا تذبذب)",
      r["ok"] is False and r["step"] == "ts_proxy"
      and not any("--bg" in c for c in ts_calls), (r, ts_calls))
r = lk.check_route()
check("وبين الفحوص يبقى الحكم «منقطع» حتى يُصلح", r["ok"] is False
      and r["step"] == "ts_proxy", r)
NET["name"] = [(None, {})]
r = lk.check_route(full=True)
check("الاسم لا يُفتح من الجهاز نفسه (DNS) ⇒ لا يُحكم بانقطاع",
      r["ok"] is True and r["step"] == "ok_local", r)
NET["name"] = [(200, {"X-MW": "1"})]
NET["local"] = (None, {})
hard.clear()
r1 = lk.check_route()
r2 = lk.check_route()
check("البرنامج لا يردّ مرةً أو مرتين ⇒ لا تُعاد إعادة تشغيلٍ متسرّعة",
      r1["step"] == "local" and r2["step"] == "local" and hard == [], hard)
r3 = lk.check_route()
check("وثالثة ⇒ الخادم العالق يُغلق ويُفتح على المنفذ نفسه",
      r3["ok"] is False and "hard_restart" in r3["fixed"]
      and hard[:2] == ["stop", ("start", PORT)], (r3, hard))
NET["local"] = (200, {"X-MW": "1"})
TS["state"] = "Stopped"
lk._STATE["ts_up_at"] = 0.0
ts_calls.clear()
r = lk.check_route(full=True)
check("Tailscale موقوف (زرّ «قطع») ⇒ يُعاد وصله وحده",
      ["up"] in ts_calls and "ts_up" in r["fixed"] and r["ok"] is True,
      (r, ts_calls))
TS["state"], TS["login"] = "NeedsLogin", "https://login.tailscale.com/a/x"
r = lk.check_route(full=True)
check("Tailscale يحتاج تسجيل الدخول ⇒ يُقال ذلك ومعه رابط الدخول",
      r["ok"] is False and r["step"] == "ts_login"
      and "login.tailscale.com" in r["detail"], r)
TS["state"], TS["login"] = "Running", ""
r = lk.check_route(full=True)
check("آخر نتيجةٍ محفوظة لشريط الحالة", lk.route_state().get("step")
      in ("ok", "ok_local"))
log = [e["text"] for e in lk.guard_log()]
check("سجلّ الحارس: ما انقطع وما أُصلح ومتى عاد",
      any(t.startswith("انقطع") for t in log)
      and any(t.startswith("أُصلح") for t in log)
      and any("عاد الرابط" in t for t in log), log[:6])
lf = pathlib.Path(config.BASE_DIR) / "logs" / "link_guard.log"
check("ويُكتب في ملف سجلات (يبقى بعد إغلاق البرنامج)", lf.exists()
      and "أُصلح" in lf.read_text(encoding="utf-8"))
items = mw.diagnose()
check("«🔎 فحص الرابط» يعرض حال الحارس وآخر أحداثه",
      any(i["key"] == "guard" for i in items)
      and any(i["key"] == "guard_log" for i in items),
      [i["key"] for i in items])
src = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
check("حال الرابط لونُ اسم الحساب ويتجدّد كل 5 ثوانٍ (وثلاث نقراتٍ تفتح نافذته)",
      "_tick_link" in src and "route_state()" in src
      and "_open_link_quick" in src and "TripleClick" in src
      and "start(5_000)" in src)
# فحصٌ حقيقي: خادمٌ صغير يردّ برأسٍ بحالة حروف Go («X-Mw») — كما يمرّره Tailscale
import http.server  # noqa: E402
import threading as _th  # noqa: E402


class _GoLike(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.send_header("X-Mw", "1")
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def log_message(self, *_a):
        pass


_srv = http.server.HTTPServer(("127.0.0.1", 0), _GoLike)
_th.Thread(target=_srv.serve_forever, daemon=True).start()
_c, _h, _e = _real_probe(f"http://127.0.0.1:{_srv.server_port}/m/x", 5)
_srv.shutdown()
check("فحصٌ حقيقي: ردٌّ برأس «X-Mw» يُعرف أنه من البرنامج",
      _c == 200 and lk._ours(_h), (_c, _h))
ms = (ROOT / "services" / "models_web.py").read_text(encoding="utf-8")
check("تفعيل الرابط من النافذة يبقى يمسح القديم (reset) — والحارس لا يمسح",
      "def ts_apply(mode, port, reset=True)" in ms)
ps_src = (ROOT / "services" / "photo_server.py").read_text(encoding="utf-8")
check("الخادم يسجّل مسار الرابط وحده إن غاب", "models_web.register()"
      in ps_src)

print("── إعداد الغطاء من ناتج powercfg (بأي لغة)")
EN = """Power Setting GUID: 5ca83367-6e45-459f-a27b-476b1d01c936  (Lid close action)
      Possible Setting Index: 000
      Possible Setting Friendly Name: Do nothing
      Possible Setting Index: 001
      Possible Setting Friendly Name: Sleep
    Current AC Power Setting Index: 0x00000001
    Current DC Power Setting Index: 0x00000002
"""
AR = """معرف GUID لإعداد الطاقة: 5ca83367-6e45-459f-a27b-476b1d01c936  (إجراء إغلاق الغطاء)
    فهرس إعداد طاقة التيار المتردد الحالي: 0x00000003
    فهرس إعداد طاقة التيار المستمر الحالي: 0x00000001
"""
for txt, want, nm in ((EN, 1, "الإنجليزية"), (AR, 3, "العربية")):
    lk._powercfg = lambda args, timeout=15, t=txt: (0, t)
    check(f"قيمة الكهرباء تُقرأ من ناتج ويندوز بـ{nm}", lk._lid_ac() == want,
          lk._lid_ac())

print("── البدء مع ويندوز")
check("نسخة المطوّر لا تُسجَّل (exe وحدها)", lk._exe_command() == "")
sys.frozen = True
check("ونسخة exe تُسجَّل بمسارها بين علامتي تنصيص",
      lk._exe_command().startswith('"') and lk._exe_command().endswith('"'))
del sys.frozen
check("خارج ويندوز لا شيء يُكتب", lk.set_autostart(True) is False
      and lk.autostart_registered() is False)
set_link(True)
check("سطر الحال يذكر أن الجهاز لا ينام والبرنامج يبقى بجوار الساعة",
      "لا ينام" in lk.status_text() and "بجوار الساعة" in lk.status_text(),
      lk.status_text())

print("── الحارس يبدأ مرةً واحدة")
lk.CHECK_EVERY = 3600
lk.apply_now = _apply_now
first = lk.start()
again = lk.start()
check("start ثم start ⇒ خيطٌ واحد", first and not again and lk.started())
lk.stop()

print(f"\n{len(OK)} ✔ · {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
