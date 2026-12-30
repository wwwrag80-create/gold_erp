"""5.12.139: حراسة الرابط — اتصالاتٌ عالقة، تخمين الرموز، روابط وهمية، قيمٌ شاذة.

    python3 tools/check_link_guard.py

* ثلاثمئة اتصالٍ يُفتح ولا يُكمل طلبه: لا يتجاوز الخيوطُ الحدّ، وتُحرَّر وحدها،
  والرابط يعود يعمل.
* الرمز الخاطئ: قفلٌ يطول (ربع ساعة ← ساعة ← ست ← يوم)، والصحيح يعيده من أوله.
* رموزُ روابطَ عشوائية لا تتراكم في الذاكرة ولا تفتح القواعد كل مرة.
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
