# -*- coding: utf-8 -*-
"""«هل يصل الجوال إلى هذا الجهاز؟» — الطريق نفسه الذي يسلكه (5.12.137).

    python3 tools/check_link_public.py           كل الحالات بلا إنترنت
    python3 tools/check_link_public.py --live    دليل العناوين الحقيقي

البلاغ: اعتُمد الرابط القديم على كمبيوترٍ جديد، والجوال باقٍ على صفحته القديمة،
والبرنامج يقول «يعمل» — لأنه كان يفتح العنوان من داخل الجهاز نفسه.
"""
import io
import json
import os
import pathlib
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_public_")
os.environ["GOLD_ERP_DATA_DIR"] = os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["MANAGER_CLOUD_URL"] = "http://127.0.0.1:1"
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
from services import link_public as lp, tls  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{str(info)[:600]}]"), flush=True)


def bye():
    print(f"\n{len(OK)} ✔  {len(BAD)} ✘")
    sys.stdout.flush()
    shutil.rmtree(T, ignore_errors=True)
    os._exit(1 if BAD else 0)


if "--live" in sys.argv:
    print("── دليل العناوين الحقيقي (من جهازٍ متصل بالإنترنت)")
    for _ in range(3):
        a, b = lp.lookup("gold-erp.pages.dev"), lp.lookup(f"no-such-pc-{os.getpid()}.tail0000.ts.net")
        r = lp.probe("gold-erp.pages.dev", "/")
        if a and b == [] and r["ok"] is False:
            break
        time.sleep(5)
    check("موقعٌ موجود: تُعرف عناوينه العامة", bool(a), a)
    check("وجهازٌ لا وجود لعنوانه: يقال ذلك (لا «تعذّر السؤال»)", b == [], b)
    check("ويُفتح بعنوانه وشهادته الحقيقية، والردّ ليس من البرنامج", r["step"] == "relay" and "HTTP 200" in r["detail"], r)
    bye()

HOST = "old-office.tail1a2b.ts.net"
print("── 1) دليل العناوين")
NET = {}


def fake_open(req, timeout=40, redirect=True):
    x = NET["cf" if "cloudflare" in req.full_url else "gg"]
    if isinstance(x, Exception):
        raise x
    return io.BytesIO(json.dumps(x).encode())


_open = tls.urlopen
tls.urlopen = fake_open
A = {"Status": 0, "Answer": [{"type": 5, "data": "x.ts.net."}, {"type": 1, "data": "208.111.34.178"}]}
NX, SF, NO = {"Status": 3}, {"Status": 2}, OSError("blocked")
for cf, gg, want, nm in ((A, NO, ["208.111.34.178"], "العنوان معروف"), (NO, A, ["208.111.34.178"], "الأول محجوبٌ في الشبكة: يُسأل الثاني"),
                         (NX, A, ["208.111.34.178"], "وصل أحدهما قبل الآخر"), (NX, NX, [], "لم يصل بعد"), (NX, NO, [], "لم يصل والثاني محجوب"),
                         (NO, NO, None, "بلا إنترنت: تعذّر السؤال"), (SF, SF, None, "خللٌ في الدليل نفسه: لا يُحكم"),
                         ({"Status": 0, "Answer": [{"type": 1, "data": "100.101.2.3"}]}, NX, [], "عنوانٌ داخليّ لا يفتحه الجوال")):
    NET.update(cf=cf, gg=gg)
    got = lp.lookup(HOST)
    check(nm, got == want, got)

print("── 2) الحكم")
NET.update(cf=A, gg=A)
REPLY = {}


def fake_fetch(host, ip, path, timeout=20):
    x = REPLY["r"]
    if isinstance(x, Exception):
        raise x
    return x


_fetch = lp.fetch
lp.fetch = fake_fetch
for rep, ok, step, nm in (((200, {"X-Mw": "1"}), True, "ok", "ردّ البرنامج: يصل"), ((502, {}), False, "relay", "ردٌّ من غير البرنامج: لا يصل"),
                          (TimeoutError(), False, "relay", "لا ردّ: لا يصل"),
                          (ssl.SSLCertVerificationError("x"), None, "unknown", "برنامج حمايةٍ يعترض الشهادة: لا يُحكم")):
    REPLY["r"] = rep
    r = lp.probe(HOST, "/m/x")
    check(nm, r["ok"] is ok and r["step"] == step, r)
NET.update(cf=NX, gg=NX)
r = lp.probe(HOST, "/m/x")
check("العنوان لم يصل: يقال ذلك", r["ok"] is False and r["step"] == "dns" and "لم يصل" in r["title"], r)

print("── 3) اتصالٌ حقيقي مشفّر بعنوانٍ بعينه واسم الرابط")
if shutil.which("openssl"):
    k, c = os.path.join(T, "k.pem"), os.path.join(T, "c.pem")
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "30", "-subj", f"/CN={HOST}", "-addext",
                    f"subjectAltName=DNS:{HOST}", "-keyout", k, "-out", c], check=True, capture_output=True, timeout=60)
    sc = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    sc.load_cert_chain(c, k)
    sni, got = [], []
    sc.sni_callback = lambda s, n, x: sni.append(n)
    ls = socket.create_server(("127.0.0.1", 0))

    def serve():
        while True:
            s, _a = ls.accept()
            try:
                with sc.wrap_socket(s, server_side=True) as t:
                    got.append(t.recv(4096).decode())
                    t.sendall(b"HTTP/1.1 200 OK\r\nX-Mw: 1\r\nContent-Length: 2\r\n\r\n{}")
            except OSError:
                pass
    threading.Thread(target=serve, daemon=True).start()
    cc = socket.create_connection
    lp.socket = type("S", (), {"create_connection": staticmethod(lambda a, t=None: cc(ls.getsockname() if a == ("208.111.34.178", 443) else a, t))})
    lp.fetch = _fetch
    NET.update(cf=A)
    good, tc = ssl.create_default_context(cafile=c), tls.context
    tls.context = lambda system=True: good
    r = lp.probe(HOST, "/m/tok/manifest.webmanifest")
    check("يُفتح من عنوانه العام باسمه وشهادته", r["ok"] is True and sni[-1] == HOST and f"Host: {HOST}" in got[-1] and got[-1].startswith("GET /m/tok/"), (r, sni, got))
    tls.context = lambda system=True: ssl.create_default_context()
    r = lp.probe(HOST, "/m/tok/x")
    check("وشهادةٌ لا يوثق بها لا تُقبل أبداً ولا يُرسل إليها شيء", r["ok"] is None and len(got) == 1, (r, len(got)))
    tls.context, lp.socket = tc, socket
else:
    print("    (لا openssl على هذا الجهاز — يُفحص في الأجهزة الأخرى)")
lp.fetch = fake_fetch

print("── 4) حارس الرابط")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from services import link_keeper as lk, models_web as mw, photo_server as ps  # noqa: E402

TS = {"dns": HOST, "log": []}


def fake_ts(args, timeout=25):
    TS["log"].append(list(args))
    if args[:2] == ["status", "--json"]:
        return 0, json.dumps({"BackendState": "Running", "Self": {"DNSName": TS["dns"] + "."}})
    if "status" in args:
        return 0, '{"Web": {"x": {"Proxy": "http://127.0.0.1:%d"}}, "AllowFunnel": {"x:443": true}}' % ps.current()[1]
    return 0, ""


mw.RUNNER, mw.warm_async = fake_ts, lambda: None
lk._probe = lambda url, timeout=10: (200, {"X-MW": "1"}, "")       # من داخل الجهاز: يعمل دائماً
mw._http_get = lambda url, timeout, local=False: (200, "ok")
with db() as conn:
    mw.ensure_token(conn)
    mw.set_enabled(conn, True)
    mw.set_mode(conn, "funnel")
mw.activate("t")
_now = lk.public_now
lk.public_now = lambda age=0: False                                # خطوةً خطوة هنا


def road(ok):
    NET.update(cf=A if ok else NX, gg=A if ok else NX)
    REPLY["r"] = (200, {"X-MW": "1"})
    lk.public_check()
    return lk.check_route(full=True)


r = road(False)
check("من داخل الجهاز يعمل والجوال لا يصل: «لم يصل إلى الجوالات بعد» لا «يعمل ✔»", r["ok"] is False and r["step"] == "public" and "لم يصل" in r["title"], r)
check("وبين الفحوص يبقى الحكم", lk.check_route()["step"] == "public")
r = road(True)
check("ثم وصل: «يعمل ✔» وفي السجل", r["ok"] is True and any("وصل العنوان" in e["text"] for e in lk.guard_log()), r)
r = road(False)
check("وتعثّرٌ عابر بعد أن كان يصل: لا يُحكم به", r["ok"] is True, r)
r = road(False)
check("وتعثّران: يُحكم", r["ok"] is False, r)
TS["log"].clear()
lk._PUB["since"] = time.time() - 200
road(False)
up = [x for x in TS["log"] if "reset" in x or "--bg" in x]
check("لا يصل منذ 3 دقائق: يُعاد نشر العنوان", up == [["serve", "reset"], ["funnel", "--bg", str(ps.current()[1])]], up)
TS["log"].clear()
road(False)
check("ولا يُعاد قبل نصف ساعة", not [x for x in TS["log"] if "reset" in x])
NET.update(cf=NO, gg=NO)
lk.public_check()
check("انقطع إنترنت الجهاز: يبقى آخر حكم", lk.public_state(HOST).get("ok") is False)
check("وعنوانٌ آخر لا يأخذ حكم هذا", lk.public_state("desktop.tail1a2b.ts.net") == {})
with db(readonly=True) as conn:
    tok = mw._get(conn, mw.K_TOKEN)
check("والرابط نفسه لم يتغيّر", mw.fixed_url() == f"https://{HOST}/m/{tok}")
with db() as conn:
    mw.set_mode(conn, "serve")
lk.public_check()
check("و«الخاص» لا يُسأل عنه الإنترنت", lk.public_state(HOST) == {})
with db() as conn:
    mw.set_mode(conn, "funnel")

print("── 5) «🔎 فحص الرابط» والنافذة")
from PyQt5 import QtCore, QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import theme  # noqa: E402
from ui.models_link_dialog import ModelsLinkDialog as D  # noqa: E402

theme.apply(app)
# وجدار ويندوز لم يُسمح فيه بعد: يخصّ الشبكة المحلية وحدها فلا يُلام على رابط الإنترنت
mw.firewall_ok = lambda port: False
NET.update(cf=NX, gg=NX)
v = D.verdict(mw.diagnose())
check("الفحص يقول أين وقف الطريق", v[0] is False and "لم يصل إلى الجوالات" in v[1], v)
NET.update(cf=A, gg=A)
v = D.verdict(mw.diagnose())
check("ويصل: يعمل من الإنترنت", v[0] is True and "من الإنترنت ✔" in v[1], v)
NET.update(cf=NO, gg=NO)
v = D.verdict(mw.diagnose())
check("وتعذّر السؤال: لا يدّعي أنه جُرّب من الإنترنت", v[0] is True and "لم يتيسّر" in v[1], v)
fw = [x for x in mw.diagnose() if x["key"] == "firewall"]
with db() as conn:
    mw.set_mode(conn, "lan")
v = D.verdict(mw.diagnose())
check("وجدار ويندوز: تنبيهٌ على رابط الإنترنت، وعطلٌ على رابط الشبكة وحده", fw and fw[0]["ok"] is None and fw[0]["fix"] == "firewall" and v[0] is False and "جدار" in v[1], (fw, v))
with db() as conn:
    mw.set_mode(conn, "funnel")
lk.public_now = _now
NET.update(cf=NX, gg=NX)
lk._PUB.update(host="", r={}, at=0.0)
d = D(None, {"username": "admin", "is_super": 1})
d._keeper_now = d._cloud_kick = lambda *a: None
d.screen = lambda: type("S", (), {"availableGeometry": lambda s: QtCore.QRect(0, 0, 1366, 728)})()
d.show()


def until(fn, sec=9):
    end = time.time() + sec
    while time.time() < end and not fn():
        app.processEvents()
        time.sleep(0.01)
    return fn()


check("النافذة تقول إن الجوال لا يصل بعد، وأن صفحته تتحدّث وحدها", until(lambda: "لم يصل إلى الجوالات بعد" in d.status.text()), d.status.text())
if os.environ.get("SHOT"):
    until(lambda: False, .4)
    d.grab().save(os.environ["SHOT"] + "1.png")
low = [w.text()[:25] for w in d.findChildren(QtWidgets.QLabel) if w.isVisible() and w.wordWrap() and w.text() and w.height() + 1 < w.heightForWidth(w.width())]
check("بلا سطرٍ مقصوص", not low, low)
NET.update(cf=A, gg=A)
lk._PUB["at"] = 0.0
check("وحين يصل يظهر ✔ وحده بلا ضغط", until(lambda: "✔ جُرّب من الإنترنت" in d.status.text()), d.status.text())
if os.environ.get("SHOT"):
    d.grab().save(os.environ["SHOT"] + "2.png")
d._show_diag = lambda items: None
d.check()
until(lambda: d._job is None)
check("وبعد «فحص الرابط» يعود سطر الحال (لا يبقى «جارٍ فحص…»)", "جارٍ" not in d.status.text() and "الرابط مفعّل" in d.status.text(), d.status.text())
d.close()
bye()
