# -*- coding: utf-8 -*-
"""رابط المدير وجهاز البرنامج مطفأ — النسخة السحابية الواحدة (5.12.135).

    python3 tools/check_link_cloud.py
    (والتجربة الكاملة في متصفح: node tools/offline/e2e_cloud.cjs
     · وخادم السحابة وحده: node mobile/tests/link_cloud.test.mjs)

* النسخة تحمل صفحات الرابط كما يعرضها الجهاز، بلا المقفل ولا التسجيل ولا الرمز.
* مشفّرة: لا تُقرأ بلا الرابط ورمزه، وأي عبثٍ فيها يُرفض. ويفكّها المتصفح بالمثل.
* الجديدة تحلّ محل السابقة، ولا شيء يُرسل إن لم يتغيّر شيء.
* الإيقاف · رابطٌ جديد · الشبكة المحلية · حسابٌ موقوف · إلغاء الخيار: تُحذف.
* التوقيت: بعد الهدوء، وبحدٍّ أقصى أثناء العمل، ومهلةٌ عند التعثّر، وعند الإغلاق.
"""
import datetime
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_cloud_")
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{str(info)[:600]}]"), flush=True)


# ══ سحابةٌ مصغّرة في الذاكرة — بقواعد `mobile/site/_worker.js` نفسها ══
class Cloud(BaseHTTPRequestHandler):
    copies, parts, log, down, slow = {}, {}, [], False, 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        c, q = Cloud, {k: v[-1] for k, v in parse_qs(urlsplit(self.path).query).items()}
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
        a, wk = q.get("a"), self.headers.get("X-WK")
        c.log.append(a)
        time.sleep(c.slow)
        if c.down:
            self.close_connection = True
            return self.connection.shutdown(2)
        j = json.loads(body) if a == "commit" else {}
        i = q.get("id") or j.get("id")
        row = c.copies.get(i)
        out = {"ok": True}
        if row and row["wk"] != wk:
            out = {"ok": False, "e": "wk"}
        elif a == "put":
            c.copies.setdefault(i, {"wk": wk, "gen": ""})
            c.parts[(i, q["gen"], int(q["i"]))] = body
        elif a == "commit":
            got = [c.parts.get((i, j["gen"], k), "") for k in range(j["n"])]
            if sum(map(len, got)) != j["size"]:
                out = {"ok": False, "e": "short"}
            else:
                row.update(gen=j["gen"], share=j["share"], p=j["p"], salt=j["salt"], n=j["n"])
                for k in [k for k in c.parts if k[0] == i and k[1] != j["gen"]]:
                    del c.parts[k]
        elif a in ("seen", "del") and not (row and row["gen"]):
            out = {"ok": False, "e": "none"}
        elif a == "seen":
            out["gen"] = row["gen"]
        elif a == "del":
            del c.copies[i]
            for k in [k for k in c.parts if k[0] == i]:
                del c.parts[k]
        b = json.dumps(out).encode()
        self.send_response(200 if out["ok"] else 403)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    @classmethod
    def blob(cls, i):
        import base64
        return base64.b64decode("".join(cls.parts[k] for k in sorted(cls.parts) if k[0] == i))


srv = ThreadingHTTPServer(("127.0.0.1", 0), Cloud)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["MANAGER_CLOUD_URL"] = f"http://127.0.0.1:{srv.server_address[1]}"

import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import link_backup, link_cloud as lc, link_cloud_ui as ui, manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

D = datetime.date.today().isoformat()
with db() as c:
    A = add_entity(c, "عميل السحابة", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{9100 + k}", "model_no": "Q1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for k in range(5)], D, "t")
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='9101'").fetchone()[0]
    invoices.create_sale(c, A, [{"work_order_id": wid}], D, "t", apply_vat=False)
    ACC = c.execute("SELECT account_id FROM entities WHERE id=?", (A,)).fetchone()[0]


def post(n=5):
    with db() as c:
        post_entry(c, D, f"قيد {n}", [{"account_id": ACC, "cash_debit": n},
                                      {"account_id": acc_id(c, "1400"), "cash_credit": n}], username="t")


print("── 1) لا شيء يخرج قبل أن يُفعَّل الرابط على الإنترنت")
check("بلا رابط: لا نسخة ولا اتصال", lc.once(0) == "off" and not Cloud.log)
with db() as c:
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    mw.set_mode(c, "lan")
check("رابط الشبكة المحلية: لا نسخة", lc.once(0) == "off" and not Cloud.log)
with db() as c:
    mw.set_mode(c, "funnel")
    mw._set(c, mw.K_TS_DNS, "fac.tail1.ts.net")
URL = f"https://fac.tail1.ts.net/m/{TOK}"
BASE = f"/m/{TOK}"
check("وقبل أول نسخةٍ يبقى الرابط كما هو", lc.link_for(URL) == URL)
check("عبر الإنترنت: تُرفع", lc.once(0) == "up" and Cloud.log == ["put", "commit"], Cloud.log)
with db(readonly=True) as c:
    W = lc._who(c)
ID = W["id"]
check("والرابط الدائم يحمل عنوان الجهاز ورمزه بعد «#» (لا يصلان خادماً)",
      lc.link_for(URL) == f"{lc.site()}/m/#fac.tail1.ts.net/{TOK}"
      and lc.share_url(URL, True).endswith("/s") and lc.share_url("http://192.168.1.5:8000/m/abc") == "http://192.168.1.5:8000/m/abc")

print("── 2) ما في النسخة")
plain = lc.unseal(Cloud.blob(ID), W["mk"])
segs = lc.unpack(plain)
HD, BL = segs[0], segs[1]


def page(rel, segs=None):
    s = segs or globals()["segs"]
    e = next((x for x in s[0]["u"] if x[0] == rel), None)
    return e and "".join(s[1][p] if isinstance(p, int) else p for p in s[2 + e[1]][e[2]])


rels = [x[0] for x in HD["u"]]
check(f"فيها صفحات الرابط ({len(rels)}) وفهرس الأسماء", "" in rels and "/boxes" in rels and "/offline/index" in rels
      and any(r.startswith("/stmt?acc=") for r in rels) and "?tab=guide" in rels, rels[:20])
from services import link_fp  # noqa: E402


def live(rel):
    sp = urlsplit(BASE + rel)
    r = mw._handle("GET", [p for p in sp.path.split("/") if p][1:], {k: v[-1] for k, v in parse_qs(sp.query).items()}, {"Host": "fac.tail1.ts.net", "X-Forwarded-Proto": "https"}, None)
    b = r["body"]
    return b.decode() if isinstance(b, bytes) else b


diff = [r for r in rels if link_fp.body_hash(page(r).replace(lc.BASE, BASE)) != link_fp.body_hash(live(r))]
check("وكل صفحةٍ فيها كما يعرضها الجهاز حرفاً بحرف", not diff, diff[:5])
bad = [r for r in rels if r.startswith(("/ops", "/sec", "/codes", "/backup", "/logout", "/img", "/offline/wo", "/offline/tax")) or "tab=sale" in r]
check("بلا تسجيلٍ ولا رموزٍ ولا نسخٍ احتياطية ولا صور", not bad, bad)
raw = json.dumps(segs, ensure_ascii=False)
check("ورمز الرابط ومفاتيحه ليست فيها", TOK not in raw and W["secret"] not in raw and W["wk"] not in raw)
b64 = "".join(Cloud.parts.values())
check("والسحابة لا ترى اسماً ولا رمزاً", TOK not in b64 + json.dumps(Cloud.copies) and "عميل".encode() not in Cloud.blob(ID)
      and W["secret"] not in json.dumps(Cloud.copies) and W["mk"] not in json.dumps(Cloud.copies))
check("والقطع المكررة محفوظةٌ مرةً: أصغر بعشر مرات فأكثر", len(b64) * 10 < sum(len(page(r).encode()) for r in rels), (len(b64), sum(len(page(r).encode()) for r in rels)))

print("── 3) التشفير")


def bad_open(blob, mk):
    try:
        lc.unseal(blob, mk)
        return False
    except ValueError:
        return True


B = Cloud.blob(ID)
check("بمفتاحٍ آخر لا تُفتح", bad_open(B, lc.master(TOK, "x", W["share"])) and bad_open(B, lc.master(TOK, "", "0" * 64)) and bad_open(B, lc.master(TOK[:-1], "", W["share"])))
check("وتغيير بايتٍ واحدٍ أو بترها يُرفض", all(bad_open(x, W["mk"]) for x in (B[:100] + bytes([B[100] ^ 1]) + B[101:], B[:-1], B[:40], b"", b"XXXX" + B[4:])))
check("وكل نسخةٍ برقمها العشوائي (لا يتكرر السيل)", lc.seal(b"a" * 100, W["mk"])[4:20] != lc.seal(b"a" * 100, W["mk"])[4:20])
node = shutil.which("node")
js = (ROOT / "mobile/site/link/mc.js").read_text(encoding="utf-8")
check("قارئ النسخة في الموقع وفي عامل الرابط واحدٌ حرفاً بحرف", ui.MC_JS == js)
look = (ROOT / "mobile/site/link/look.js").read_text(encoding="utf-8").split("\n", 1)[1]
i = mw._SW_JS.index("function look(")
check("وقواعد البحث كذلك", look[:look.index("function look(")] in mw._SW_JS and look[look.index("function look("):].rstrip() in mw._SW_JS and i > 0)
if node:
    (pathlib.Path(T) / "b.bin").write_bytes(B)
    pin = mw._hash_pin("4826")
    code = js.replace("var MC=", "globalThis.MC=") + """
const fs=require('fs');(async()=>{const [t,ph,sh,pin,mk]=JSON.parse(process.argv[2]),u=new Uint8Array(fs.readFileSync(process.argv[3]));
const k=await MC.key(t,'',sh),pl=await MC.unseal(u,k),pk=await MC.load(pl);const p=await pk.page('/boxes','/m/x');
let e='';try{u[60]^=1;await MC.unseal(u,k);}catch(x){e=x.mc;}
const DS=globalThis.DecompressionStream;globalThis.DecompressionStream=undefined;const p2=await (await MC.load(pl)).page('/boxes','/m/x');
console.log(JSON.stringify({id:await MC.id(t),pr:await MC.proof(t,ph),k,ph:await MC.pinHash('4826',ph.split('$')[0]),n:pk.hd.u.length,b:p.b,same:p.b===p2.b,e}));})();"""
    (pathlib.Path(T) / "t.cjs").write_text(code, encoding="utf-8")
    r = subprocess.run([node, str(pathlib.Path(T) / "t.cjs"), json.dumps([TOK, pin, W["share"], "4826", ""]), str(pathlib.Path(T) / "b.bin")], capture_output=True, timeout=60)
    try:
        j = json.loads(r.stdout.decode())
    except ValueError:
        j = {"err": r.stderr.decode()[-500:]}
    check("والمتصفح يشتقّ المفاتيح نفسها ويفتحها كما هي", j.get("id") == ID and j.get("pr") == lc.proof(TOK, pin) and j.get("k") == W["mk"]
          and j.get("ph") == pin and j.get("n") == len(rels) and j.get("b") == page("/boxes").replace(lc.BASE, "/m/x"), {k: str(v)[:80] for k, v in j.items()})
    check("ويفكّ الضغط ولو كان قديماً، ويرفض ما عُبث به", j.get("same") and j.get("e") == "seal")

print("── 4) متى تُرسل")
n0 = len(Cloud.log)
check("لم يتغيّر شيء: لا اتصال أصلاً", lc.once(0) == "idle" and len(Cloud.log) == n0)
with db() as c:
    mw._set(c, "ui_some_width", "5")
check("وحفظٌ لا يُعرض (عرض عمود): لا يُعاد الرفع", lc.once(0) == "idle" and "put" not in Cloud.log[n0:], Cloud.log[n0:])
post(777)
calls, orig = [], mw._handle


def spy(method, parts, q, h, b):
    calls.append("/".join(parts[1:]) + str(q))
    return orig(method, parts, q, h, b)


mw._handle = spy
g0 = lc.state()["gen"]
check("تغيّرت الدفاتر: تُرفع الجديدة وحدها وتُحذف السابقة", lc.once(0) == "up" and lc.state()["gen"] != g0 and len({k[1] for k in Cloud.parts}) == 1)
mw._handle = orig
check(f"ولا يُعاد رسم إلا ما تأثّر ({len(calls)} من {len(rels)})", 0 < len(calls) < len(rels), len(calls))
segs = lc.unpack(lc.unseal(Cloud.blob(ID), W["mk"]))
check("وفيها الحركة الجديدة", "777" in page(next(r for r in rels if r.startswith(f"/stmt?acc={ACC}"))))
v = mw.data_version()
check("وإرسالها لا يغيّر بصمة البيانات (وإلا تكرّر بلا نهاية)", lc.state()["v"] == v and lc.once(0) == "idle")
check("وملف حالها لا يدخل النسخ الاحتياطية", link_backup._is_secret(lc.STATE_FILE) and lc._state_path().exists())
now = [time.time()]
lc._now = lambda: now[0]
lc.AGAIN = 0.02
lc._go.__defaults__ = (0,)                # بلا استراحة البرنامج بين كل صفحتين
now[0] += lc.SEEN + 5
n0 = len(Cloud.log)
check("وكل ساعة «ما زلت هنا» بلا رفع", lc.pending() and lc.once(0) == "seen" and Cloud.log[n0:] == ["seen"], Cloud.log[n0:])
Cloud.copies.clear()
Cloud.parts.clear()
now[0] += lc.SEEN + 5
check("وإن ضاعت من السحابة رُفعت من جديد", lc.once(0) == "up" and ID in Cloud.copies)


def reset():
    lc._S.update(busy=False, next=0.0, v=mw.data_version(), chg=0.0, first=0.0, fails=0, err="", force=False, born=now[0] - 9999)
    lc._S["try"] = now[0]


def spin(sec, step=5, stop=True):
    """يمضي الوقت والحارس ينظر — يعيد الثواني حتى أول رفع."""
    n0, t0 = len(Cloud.log), now[0]
    while now[0] - t0 < sec:
        now[0] += step
        if lc.tick(now[0]):
            for _ in range(400):
                if not lc._S["busy"]:
                    break
                time.sleep(0.02)
        if "commit" in Cloud.log[n0:] and stop:
            return now[0] - t0
    return None


reset()
check("نصف ساعةٍ بلا حركة: صمت", spin(1800) is None)
reset()
now[0] += lc.GAP
post(11)
s = spin(600)
check(f"حركةٌ ثم هدوء: تُرسل بعد {s} ث", s and lc.QUIET <= s <= lc.QUIET + 20, s)
reset()
n0, t0 = len(Cloud.log), now[0]
for k in range(80):                       # حركةٌ كل نصف دقيقة أربعين دقيقة
    post(20 + k)
    spin(30, 10, False)
ups = Cloud.log[n0:].count("commit")
check(f"وعملٌ متواصل أربعين دقيقة: كل ربع ساعةٍ نسخة ({ups})", 2 <= ups <= 4, ups)
reset()
now[0] += lc.GAP
post(12)
Cloud.down = True
n0 = len(Cloud.log)
spin(3600, 10, False)
tries = Cloud.log[n0:].count("put")
check(f"والسحابة لا تردّ ساعةً: محاولاتٌ متباعدة ({tries}) بلا خطأٍ للمستخدم", 3 <= tries <= 15 and lc._S["err"], tries)
g1 = lc.state()["gen"]
check("والسابقة باقية", Cloud.copies[ID]["gen"] == g1)
Cloud.down = False
check("وعادت: تُرفع وحدها", spin(3700, 10) is not None and lc._S["err"] == "")

print("── 5) الرمز والأقفال والرابط الجديد: في الحال")
with db() as c:
    mw.set_pin(c, "4826")
s = spin(60)
with db(readonly=True) as c:
    W2 = lc._who(c)
check(f"رمز دخولٍ جديد: نسخةٌ بمفتاحٍ جديد خلال {s} ث", s and s <= 15 and W2["mk"] != W["mk"] and bad_open(Cloud.blob(ID), W["mk"]) and lc.unseal(Cloud.blob(ID), W2["mk"]))
check("والسحابة تعرف ملح الرمز لا الرمز ولا بصمته", Cloud.copies[ID]["salt"] == W2["pin"].split("$")[0] and W2["pin"].split("$")[1] not in json.dumps(Cloud.copies))
with db() as c:
    mweb.set_ops_pin(c, "9999")
    mweb._set(c, mweb.K_LOCKED, json.dumps(["boxes", "customers", "ops"]))
s = spin(60)
segs2 = lc.unpack(lc.unseal(Cloud.blob(ID), W2["mk"]))
r2 = [x[0] for x in segs2[0]["u"]]
check("لوحةٌ قُفلت برمز: تخرج من النسخة في الحال", s and s <= 15 and not [r for r in r2 if r.startswith("/boxes") or "customers" in r] and "?tab=guide" in r2, (s, len(r2)))
lk = [r for r in r2 if "unlock" in page(r, segs2) and "رمز" in page(r, segs2) and "هذه اللوحة مقفلة" in page(r, segs2)]
check("ولا صفحةَ قفلٍ فيها", not lk, lk[:4])
with db() as c:
    mw.regenerate(c, "t")
s = spin(60)
with db(readonly=True) as c:
    W3 = lc._who(c)
check("رابطٌ جديد: القديمة تُحذف والجديدة تُرفع", s and ID not in Cloud.copies and W3["id"] in Cloud.copies and len(Cloud.copies) == 1, list(Cloud.copies))
with db() as c:
    mw.set_enabled(c, False)
spin(30)
check("أُوقف الرابط: تُحذف من السحابة", not Cloud.copies and not Cloud.parts and not lc.state().get("id"))
n0 = len(Cloud.log)
spin(1200, 10, False)
check("ولا يُسأل بعدها شيء", len(Cloud.log) == n0)
with db() as c:
    mw.set_enabled(c, True)
check("وعاد: تُرفع", spin(120) is not None and Cloud.copies)
with db() as c:
    lc.set_on(c, False)
spin(30)
check("أُلغي الخيار: تُحذف، والرابط يعود رابط الجهاز", not Cloud.copies and lc.link_for(URL) == URL)
with db() as c:
    lc.set_on(c, True)
spin(120)
from services import licensing  # noqa: E402

_tb = licensing.tenant_blocked
licensing.tenant_blocked = lambda t: "suspended"
spin(60)
check("حسابٌ أُوقف: تُحذف نسخته", not Cloud.copies)
licensing.tenant_blocked = _tb
spin(120)

print("── 6) الجوال الذي دخل الرابط")
lst = json.loads(mw.handle("GET", [mw.ensure_token(None) if False else W3["token"], "offline", "list"], {}, {"Cookie": f"{mw.COOKIE}={mw._cookie_value(W3['token'], W3['secret'], W3['pin'])}"}, None)["body"])
with db(readonly=True) as c:
    PC = lc.phone_config(c)
check("يصله مفتاح النسخة مع قائمة صفحاته", lst.get("cloud") == PC and PC["id"] == W3["id"] and PC["k"] == W3["mk"])
r = mw.handle("GET", [W3["token"], "offline", "list"], {}, {}, None)
check("ومن لم يُدخل الرمز لا يصله", PC["k"] not in str(r["body"]) and "cloud" not in str(r["body"])[:200])
r = mw.handle("GET", ["up"], {}, {}, None)
check("«هل يعمل الجهاز؟» يردّ لأي متصفح بلا بيانات", r["code"] == 200 and r["headers"]["X-MW"] == "1" and r["headers"]["Access-Control-Allow-Origin"] == "*" and len(r["body"]) < 20)
sw = mw.handle("GET", [W3["token"], "sw.js"], {}, {}, None)
check("وعامل الرابط وحده يصل موقع السحابة", f"connect-src 'self' {lc.site()}" in sw["headers"]["Content-Security-Policy"] and lc.site() not in mw._SEC["Content-Security-Policy"])

print("── 7) الحدّ الأعلى والإغلاق")
mx, lc.MAX_BYTES = lc.MAX_BYTES, 1024 * 1024 + 9000
plain, *_x = lc.build(W3["token"], W3["secret"], W3["pin"], 0)
sg = lc.unpack(plain)
lc.MAX_BYTES = mx
check(f"دفترٌ أكبر من الحدّ: تبقى أهمّ صفحاته ({len(sg[0]['u'])}) ويُترك الباقي ({sg[0]['cut']})", 0 < len(sg[0]["u"]) and sg[0]["cut"] > 0 and sg[0]["u"][0][0] == "" and sg[0]["u"][1][0] == "?tab=guide", sg[0]["u"][:2])
lc._now = time.time
lc.once(0)
check("الإغلاق بلا جديد: لا انتظار", lc.flush() is None)
post(99)
g = lc.state()["gen"]
t0 = time.time()
w = lc.flush(10)
check(f"والإغلاق وفيه جديد: يُرسل ({time.time() - t0:.1f} ث)", w is not None and w() is True and lc.state()["gen"] != g)
post(98)
Cloud.slow = 6
t0 = time.time()
w = lc.flush(1.5)
check("وإن بطؤت السحابة لا يتأخر الإغلاق عن مهلته", w() is False and time.time() - t0 < 2.5)
Cloud.slow = 0

print("── 8) نافذة «رابط المدير»")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.models_link_dialog import ModelsLinkDialog  # noqa: E402

for _ in range(300):
    if not lc._LOCK.locked():
        break
    time.sleep(0.05)
mw.peek = lambda: {"settings": {"mode": "funnel"}, "running": True, "url": f"https://fac.tail1.ts.net/m/{W3['token']}", "lan": "http://192.168.1.2/m/x"}
dlg = ModelsLinkDialog(None, {"username": "admin", "is_super": 1})
end = time.time() + 8
while time.time() < end and not (dlg.url.text() and dlg.btn_perm.isEnabled()):
    app.processEvents()
    time.sleep(0.02)
check("تعرض رابط المدير نفسه لا يتغيّر، ورمزه المربّع", dlg.url.text() == f"https://fac.tail1.ts.net/m/{W3['token']}" and dlg.qr.pixmap() is not None and not dlg.qr.pixmap().isNull(), dlg.url.text())
check("وحال النسخة: وقتها وحجمها", dlg.cloud.isChecked() and "آخر نسخة" in dlg.cloud_state.text() and "ميجا" in dlg.cloud_state.text(), dlg.cloud_state.text())
dlg.btn_perm.click()
check("والرابط الإضافي (لجوالٍ جديد والجهاز مطفأ) يُنسخ من زرّه", app.clipboard().text() == f"{lc.site()}/m/#fac.tail1.ts.net/{W3['token']}" and dlg.url.text().startswith("https://fac.tail1"), app.clipboard().text())
dlg.cloud.setChecked(False)
app.processEvents()
with db(readonly=True) as c:
    off = not lc.cloud_on(c)
check("وإلغاؤها من النافذة يُحفظ، ويُطفأ زرّ الرابط الإضافي", off and not dlg.btn_perm.isEnabled() and dlg.url.text().startswith("https://fac.tail1.ts.net/"), dlg.url.text())
dlg.close()
print(f"\n{len(OK)} ✔  {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
