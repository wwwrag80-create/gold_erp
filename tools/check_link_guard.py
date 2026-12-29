"""5.12.139: حراسة الرابط — اتصالاتٌ عالقة، تخمين الرموز، روابط وهمية، قيمٌ شاذة.

    python3 tools/check_link_guard.py

* ثلاثمئة اتصالٍ يُفتح ولا يُكمل طلبه: لا يتجاوز الخيوطُ الحدّ، وتُحرَّر وحدها،
  والرابط يعود يعمل.
* الرمز الخاطئ: قفلٌ يطول (ربع ساعة ← ساعة ← ست ← يوم)، والصحيح يعيده من أوله.
* رموزُ روابطَ عشوائية لا تتراكم في الذاكرة ولا تفتح القواعد كل مرة.
* من فتح الرابط: كل جهازٍ مرةً واحدة باسمه ووقته، بلا كتابةٍ في القاعدة، ولا
  يُسجَّل من لم يعرف رمز الدخول.
* أرقامٌ لا نهاية لها أو أكبر من القاعدة وحروفٌ لا تُكتب: رسالةٌ لا عطل، ولا قيد.
"""
import json
import os
import pathlib
import socket
import sys
import tempfile
import threading
import time
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="linkguard_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import health  # noqa: E402
from services import manager_web as mg  # noqa: E402
from services import models_web as mw  # noqa: E402
from services import photo_server as ps  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + (f"  [{str(info)[:300]}]" if not cond and info != "" else ""))


with db() as c:
    mw.ensure_token(c)
    mw.set_enabled(c, True)
    TOK, SEC = mw._get(c, mw.K_TOKEN), mw._get(c, mw.K_SECRET)
CSRF = mw._csrf(TOK, SEC)

print("── اتصالاتٌ عالقة")
ps._Handler.timeout = 2                       # عشرون ثانيةً في البرنامج
mw.register()
with socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    port = _s.getsockname()[1]
_h, port = ps.ensure_running(port)
URL = f"http://127.0.0.1:{port}/m/{TOK}"


def fetch(t=8):
    try:
        with urllib.request.urlopen(URL, timeout=t) as r:
            return r.status
    except OSError as e:
        return str(e)


check("الرابط يفتح", fetch() == 200)
base = threading.active_count()
socks = []
for i in range(300):
    try:
        s = socket.create_connection(("127.0.0.1", port), 3)
        s.sendall(b"GET /m/x HTTP/1.1\r\nHost: x\r\nX-A: "[:20 + i % 20])
        socks.append(s)
    except OSError:
        pass
time.sleep(0.6)
top = threading.active_count() - base
check("لا يتجاوز عددُ الخيوط حدَّه", 50 < top <= ps._Server.MAX_BUSY + 2, top)
end = time.time() + 15
while time.time() < end and threading.active_count() > base + 3:
    time.sleep(0.2)
check("وتُحرَّر وحدها والاتصالات مفتوحة", threading.active_count() <= base + 3,
      threading.active_count() - base)
check("والرابط يعمل بعدها", fetch() == 200)
for s in socks:
    s.close()
big = socket.create_connection(("127.0.0.1", port), 3)
big.sendall(f"POST /m/{TOK}/api/post/sale HTTP/1.1\r\nHost: x\r\n"
            "Content-Length: 99999999999\r\n\r\n".encode())
big.settimeout(8)
try:
    got = big.recv(300)
except OSError as e:
    got = str(e).encode()
check("جسمٌ أكبر من الحد يُردّ قبل قراءته", b"200 OK" not in got
      and threading.active_count() <= base + 4, got[:80])
big.close()

print("── تخمين الرموز")
now = [1_800_000_000.0]
_t, mw.time.time = time.time, lambda: now[0]
try:
    mw._fails.clear()
    stored = mw._hash_pin("4821", "ab" * 8)
    miss = lambda: (mw._pin_ok(stored, "0000"), mw._fail())    # noqa: E731
    waits, stuck = [], []
    for _ in range(42):
        w = mw._locked()
        if w:
            if not waits or waits[-1] != w:
                waits.append(w)
            now[0] += {"ربع ساعة": 901, "ساعة": 3601, "ست ساعات": 21601,
                       "إلى الغد": 86401}[w]
            stuck += [mw._locked()] if mw._locked() else []
        miss()
    check("القفل يطول كلما تكرر الخطأ",
          waits == ["ربع ساعة", "ساعة", "ست ساعات", "إلى الغد"], waits)
    check("ثم يُفتح وحده بعد مدّته", not stuck, stuck)
    check("والرمز الصحيح يعيده من أوله", mw._pin_ok(stored, "4821")
          and not mw._fails and mw._locked() == "")
finally:
    mw.time.time = _t
    mw._fails.clear()

print("── روابط وهمية")
mw._LOCATED.clear()
for i in range(300):
    mw.handle("GET", [f"tok{i:021d}"], {}, {}, b"")
check("لا تتراكم في الذاكرة", len(mw._LOCATED) <= 20, len(mw._LOCATED))
check("والرابط الصحيح يفتح بينها",
      mw.handle("GET", [TOK], {}, {}, b"")["code"] == 200)

print("── الأجهزة التي فتحت الرابط")
from services import link_devices as ld  # noqa: E402

ld._mem.clear()
ld._path().unlink(missing_ok=True)
clock = [time.time() - 86400]
ld._now = lambda: clock[0]
IPH = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605"
       ".1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1")
SAM = ("Mozilla/5.0 (Linux; Android 14; SM-S918B) AppleWebKit/537.36 (KHTML, "
       "like Gecko) SamsungBrowser/27.0 Chrome/125.0 Mobile Safari/537.36")


def visit(ua, ck="", path=(), accept="text/html,*/*"):
    r = mw.handle("GET", [TOK, *path], {}, {"User-Agent": ua, "Cookie": ck,
                                            "Accept": accept}, b"")
    s = r["headers"].get("Set-Cookie") or ""
    s = " ".join(s) if isinstance(s, list) else s
    return r, (s.split(";")[0] if ld.COOKIE in s else "")


visit(IPH, path=("imgver",), accept="*/*")
visit("Python-urllib/3.11")
v0 = mw.data_version()
check("صورةٌ أو فحص البرنامج لنفسه لا يُعدّ جهازاً", not ld.rows(), ld.rows())
_r, ck1 = visit(IPH)
_r, ck2 = visit(SAM)
clock[0] += 3600
r, again = visit(IPH, ck1)
check("الجهاز نفسه لا يتكرّر ويُجدَّد وقته", ck1 and ck2 and ck1 != ck2
      and not again and len(ld.rows()) == 2, ld.rows())
rows_ = ld.rows()
check("باسمه ووقته، والأحدث أولاً", rows_[0][0] == "آيفون · سفاري"
      and rows_[0][3] and rows_[0][2] - rows_[0][1] == 3600
      and rows_[1][0] == "أندرويد SM-S918B · متصفح سامسونج", rows_)
check("ولا يغيّر بصمة البيانات ولا يُكتب في القاعدة",
      mw.data_version() == v0 and ld._path().is_file())
r, _x = visit(IPH, ck1, ("sec",))
check("ويظهر في «الرموز والأقفال»", r["body"].count("آيفون · سفاري") == 1
      and "هذا الجهاز" in r["body"] and "SM-S918B" in r["body"]
      and "ضع «رمز دخول الرابط»" in r["body"])
r, _x = visit('Mozilla <script>x</script> Android 9; <img src=q>)', "", ("sec",))
check("واسمٌ فيه أوسمة يظهر نصّاً", "<img src=q>" not in r["body"]
      and "&lt;img" in r["body"])
with db() as c:
    mw.set_pin(c, "4826")
n = len(ld.rows())
r, ck3 = visit("Mozilla/5.0 (Windows NT 10.0) Chrome/130 Safari/537 Edg/130")
check("ومن لم يعرف رمز الدخول لا يُسجَّل", not ck3 and len(ld.rows()) == n)
with db() as c:
    mw.set_pin(c, "")
for i in range(60):
    clock[0] += 1
    visit("Mozilla/5.0 (Macintosh) Firefox/130")
check("والسجلّ محدود", len(ld.rows()) == ld.KEEP, len(ld.rows()))
clock[0] += 200 * 86400
_r, ck4 = visit(IPH, ck1)
check("ومن غاب نصف سنةٍ يخرج منه", len(ld.rows()) == 1, len(ld.rows()))
ld._mem.clear()
check("ويبقى بعد إعادة تشغيل البرنامج", len(ld.rows()) == 1)
ld._path().write_text('{"x": 3, "zz"', encoding="utf-8")
ld._mem.clear()
check("وملفٌّ تالف لا يعطّل الرابط", visit(IPH)[0]["code"] == 200
      and len(ld.rows()) == 1)

print("── قيمٌ شاذة")
logged = []
health.log_error = lambda w, e, *a, **k: logged.append((w, repr(e)))
HUGE = "9" * 23
for p, q in (("stmt", {"acc": HUGE}), ("analytics", {"c": HUGE}),
             ("doc/sale/" + HUGE, {}), ("moves", {"g": HUGE, "per": "x"})):
    r = mw.handle("GET", [TOK] + p.split("/"), q, {}, b"")
    check(f"رقمٌ أكبر من القاعدة: {p[:12]}", r["code"] in (200, 404), r["code"])
with db(readonly=True) as c:
    before = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
VALS = ("Infinity", "-Infinity", "NaN", "1e308", "1" + "0" * 30, "[1]", "{}",
        '"\\ud800"', '"\\u0000"', "null", "true", "[" * 2000 + "]" * 2000)
bad = []
for op in ("post/sale", "post/receipt", "post/journal", "post/supply",
           "delete", "merge"):
    for i, v in enumerate(VALS):
        body = ("{" + ",".join(f'"{k}":{v}' for k in (
            "eid", "ids", "party", "acc", "lines", "date", "karat", "gold",
            "cash", "note")) + f',"csrf":"{CSRF}","nonce":"guard-{op}-{i:04d}"}}')
        r = mw.handle("POST", [TOK, "api"] + op.split("/"), {},
                      {"Content-Type": "application/json"}, body.encode())
        try:
            if json.loads(r["body"]).get("ok"):
                bad.append((op, v[:20], "قُبلت"))
        except ValueError:
            bad.append((op, v[:20], r["code"]))
check("كل قيمةٍ شاذة تُردّ برسالة", not bad, bad)
check("وبلا خطأٍ في السجل", not logged, logged[:3])
with db(readonly=True) as c:
    after = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
check("ولا قيد منها", before == after, (before, after))

print(f"\n{len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
