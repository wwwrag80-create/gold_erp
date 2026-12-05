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

print("── حارس الطريق (5.12.1): يُفحص الطريق كله كل دقيقتين")
routes.clear()
lk._STATE["route_at"] = 0.0
t0 = lk._STATE["last"] + 30
did = lk.tick(t0)
check("أول فحصٍ للطريق في موعده", "route" in did and routes == [1], did)
did = lk.tick(t0 + 30)
check("ولا يتكرّر قبل دقيقتين", "route" not in did and routes == [1], did)
did = lk.tick(t0 + lk.ROUTE_EVERY + 1)
check("ثم يعود بعد دقيقتين", "route" in did and routes == [1, 1], did)
lk._STATE["restarting"] = True
lk._STATE["route_at"] = 0.0
did = lk.tick(lk._STATE["last"] + 30)
check("ولا يُفحص الطريق أثناء إعادة تشغيل الرابط", "route" not in did, did)
lk._STATE["restarting"] = False

from services import photo_server as ps  # noqa: E402
PORT = 8733
cur = {"addr": ("192.168.1.5", PORT)}
ps.current = lambda: cur["addr"]
TS = {"targets": [8740], "funnel": True, "running": True}
ts_calls = []


def fake_ts(args, timeout=25):
    ts_calls.append(list(args))
    if args[:2] == ["status", "--json"]:
        return 0, json.dumps({"BackendState": "Running" if TS["running"]
                              else "Stopped",
                              "Self": {"DNSName": "pc.tail1.ts.net."}})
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
r = lk.check_route()
check("مسار الرابط غائبٌ عن الخادم ⇒ يُسجَّل", mw.PREFIX in ps._routes
      and "register" in r["fixed"], r)
check("Tailscale موجّهٌ إلى منفذٍ قديم ⇒ يُعاد توجيهه إلى منفذ البرنامج",
      ["funnel", "--bg", str(PORT)] in ts_calls and TS["targets"] == [PORT]
      and "ts_route" in r["fixed"] and r["ok"] is True, (r, ts_calls[-3:]))
check("والاسم الثابت يُجرَّب من الجهاز نفسه",
      any(u.startswith("https://pc.tail1.ts.net/m/") for u in probes), probes)
ts_calls.clear()
r = lk.check_route()
check("والطريق سليم ⇒ لا يُمسّ شيء", r["ok"] is True and r["fixed"] == []
      and not any("--bg" in c or "reset" in c for c in ts_calls), ts_calls)
lk._STATE["reapplied"] = 0.0
NET["name"] = [(502, {}), (200, {"X-MW": "1"})]
r = lk.check_route()
check("Tailscale يردّ 502 (لا يجد البرنامج) ⇒ يُعاد التوجيه فيعمل",
      r["ok"] is True and "ts_reroute" in r["fixed"], r)
NET["name"] = [(502, {})]
ts_calls.clear()
r = lk.check_route()
check("ولا يُعاد التوجيه مرةً أخرى قبل 5 دقائق (بلا تذبذب)",
      r["ok"] is False and r["step"] == "ts_proxy"
      and not any("--bg" in c for c in ts_calls), (r, ts_calls))
NET["name"] = [(None, {})]
r = lk.check_route()
check("الاسم لا يُفتح من الجهاز نفسه (DNS) ⇒ لا يُحكم بانقطاع",
      r["ok"] is True and r["step"] == "ok_local", r)
NET["name"] = [(200, {"X-MW": "1"})]
NET["local"] = (None, {})
restarts.clear()
r = lk.check_route()
check("البرنامج لا يردّ على الجهاز نفسه ⇒ يُعاد تشغيل الرابط",
      r["ok"] is False and r["step"] == "local" and restarts == ["local"], r)
NET["local"] = (200, {"X-MW": "1"})
TS["running"] = False
r = lk.check_route()
check("Tailscale غير متصل ⇒ يُقال ذلك بوضوح", r["ok"] is False
      and r["step"] == "ts_off" and "Tailscale" in r["title"], r)
TS["running"] = True
check("آخر نتيجةٍ محفوظة لشريط الحالة", lk.route_state().get("step")
      == "ts_off")
src = (ROOT / "ui" / "main_window.py").read_text(encoding="utf-8")
check("مؤشّر الرابط في شريط الحالة (والنقر يفتح نافذته)",
      "_tick_link" in src and "route_state()" in src
      and "_open_link_dialog" in src)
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
