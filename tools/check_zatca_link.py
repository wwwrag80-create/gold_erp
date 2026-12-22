# -*- coding: utf-8 -*-
"""الربط مع الهيئة لا يتعطّل (5.12.86): شهادة الموقع · الانقطاع · الرفض ·
التجديد · المجموعة الضريبية · ساعة الجهاز.

    python3 tools/check_zatca_link.py

بلا إنترنت: خوادم محلية تقلّد بوابة الهيئة (منها خادمٌ مشفّر بشهادةٍ جذرها
غير معروف للجهاز — كحال شهادة الهيئة الجديدة على ويندوز).
"""
import base64
import datetime as dt
import http.server
import json
import os
import pathlib
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
T = tempfile.mkdtemp(prefix="zl_")
os.environ["GOLD_ERP_DATA_DIR"] = T
for k in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
    os.environ.pop(k, None)
import config  # noqa: E402

config.DB_PATH = pathlib.Path(T) / "t.db"
import main  # noqa: E402
from database.database import db  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from models import tax_free as tf  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import tls  # noqa: E402
from services.fatoora import (api, ec, ledger, onboard as ob,  # noqa: E402
                              profile as pf, readiness, ubl)

KEYS = pathlib.Path(T) / "keys"
KEYS.mkdir()
pf.keys_dir = lambda: KEYS
OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name
          + ("" if cond else f"  [{str(info)[:500]}]"), flush=True)


def fails(fn, *words):
    try:
        fn()
    except Exception as e:                           # noqa: BLE001
        return all(w in str(e) for w in words), str(e)
    return False, "لم يُرفض"


# ══════════════════════════ 1) شهادة الموقع ══════════════════════════
print("── 1) شهادة الموقع: جذور ويندوز + قائمة موزيلا، والتحقق لا يُعطَّل")
from services import ca_roots  # noqa: E402
subs = [dict(x[0] for x in c["subject"]).get("commonName", "")
        for c in tls.context(system=False).get_ca_certs()]
check("جذر شهادة الهيئة الجديدة (GlobalSign Root R46) مع البرنامج",
      "GlobalSign Root R46" in subs, len(subs))
check("والقائمة كاملة تُقرأ بلا شهادةٍ تالفة",
      len(subs) == ca_roots.PEM.count("BEGIN CERTIFICATE") > 100, len(subs))
c = tls.context()
check("التحقق من الشهادة واسم الموقع إلزاميان — لا يُعطَّلان",
      c.verify_mode == ssl.CERT_REQUIRED and c.check_hostname
      and tls.context(system=False).verify_mode == ssl.CERT_REQUIRED)

# مخزن ويندوز فيه شهادةٌ تالفة: بايثون يرمي خطأً ويُسقط المخزن كله
_enum = getattr(ssl, "enum_certificates", None)
good = ssl.PEM_cert_to_DER_cert(
    "-----BEGIN CERTIFICATE-----" + ca_roots.PEM.split(
        "-----BEGIN CERTIFICATE-----")[1].split("-----END")[0]
    + "-----END CERTIFICATE-----\n")


class _BadStore:
    def __init__(self):
        self.loaded = []

    def load_default_certs(self, *_a):
        raise ssl.SSLError("nested asn1 error")

    def load_verify_locations(self, cadata=None):
        if cadata == b"broken":
            raise ssl.SSLError("bad cert")
        self.loaded.append(cadata)


ssl.enum_certificates = lambda s: [
    (b"broken", "x509_asn", True), (good, "x509_asn", True),
    (good, "x509_asn", {"1.3.6.1.5.5.7.3.4"})] if s == "ROOT" else []
bs = _BadStore()
tls._load_system(bs)
if _enum is None:
    del ssl.enum_certificates
else:
    ssl.enum_certificates = _enum
check("شهادةٌ تالفة في مخزن ويندوز لا تُسقط بقيته (تُتجاوز وحدها)",
      bs.loaded == [good], len(bs.loaded))

# خادمٌ مشفّر حقيقي بشهادةٍ من جذرٍ خاص
d = pathlib.Path(T) / "pki"
d.mkdir()


def _ossl(*a):
    subprocess.run(["openssl", *a], cwd=d, check=True, capture_output=True)


_ossl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key",
      "-out", "ca.pem", "-days", "30", "-subj", "/O=Company Firewall/CN=Test"
      " Root", "-addext", "basicConstraints=critical,CA:TRUE")
_ossl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "s.key", "-out",
      "s.csr", "-subj", "/CN=localhost")
(d / "x.cnf").write_text("subjectAltName=DNS:localhost,IP:127.0.0.1\n")
_ossl("x509", "-req", "-in", "s.csr", "-CA", "ca.pem", "-CAkey", "ca.key",
      "-CAcreateserial", "-out", "s.pem", "-days", "30", "-extfile", "x.cnf")
HITS = []


class _H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(n)
        HITS.append(self.path)
        raw = b"{}"
        self.send_response(200)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class _Quiet(http.server.ThreadingHTTPServer):
    def handle_error(self, *_a):
        pass


srv = _Quiet(("127.0.0.1", 0), _H)
sctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
sctx.load_cert_chain(d / "s.pem", d / "s.key")
srv.socket = sctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
os.environ["GOLD_ERP_FATOORA_URL"] = f"https://localhost:{srv.server_port}"
ok, msg = fails(lambda: api.call("sandbox", "/x", {}), "برنامج حماية",
                "Company Firewall")
check("موقعٌ بشهادةٍ غير موثوقة يُرفض — والرسالة عربية وتسمّي مُصدِرها",
      ok and not HITS, (msg, HITS))
check("ولم يصله شيءٌ من بياناتنا", not HITS, HITS)
ping_ok, ping_msg = api.ping("sandbox")
check("واختبار الاتصال يقول السبب نفسه", not ping_ok
      and "برنامج حماية" in ping_msg, ping_msg)
# الجذر في مخزن الجهاز وحده ← يُقبل؛ وفي القائمة المدمجة وحدها ← يُقبل
_saved = dict(tls._ctx)
for kind in ("full", "bundle"):
    tls._ctx.clear()
    good_ctx = tls._base()
    good_ctx.load_verify_locations(cafile=str(d / "ca.pem"))
    tls._ctx.update({"full": tls._base(), "bundle": tls._base()})
    tls._ctx[kind] = good_ctx
    HITS.clear()
    st, _p = api.call("sandbox", "/x", {})
    check({"full": "الجذر معروفٌ للجهاز ← يتصل من أول مرة",
           "bundle": "الجذر ناقصٌ في الجهاز وموجودٌ في قائمة البرنامج ← يتصل،"
           " والطلب يصل مرةً واحدة"}[kind], st == 200 and HITS == ["/x"],
          (st, HITS))
tls._ctx.clear()
tls._ctx.update(_saved)
srv.shutdown()

exp = ssl.SSLCertVerificationError(1, "certificate has expired")
exp.verify_code = 10
check("شهادةٌ «منتهية»: الرسالة تدلّ على ساعة الجهاز",
      "الوقت" in tls.explain(urllib.error.URLError(exp)))
_def = ssl._create_default_https_context
tls.install()
check("كل اتصالات البرنامج (السحابة والتحديث) تستعمل السياق نفسه",
      ssl._create_default_https_context() is tls.context())
ssl._create_default_https_context = _def
check("والبرنامج يفعّله عند الإقلاع", "tls.install()" in
      (ROOT / "main.py").read_text(encoding="utf-8"))
for e, w in ((urllib.error.URLError(socket.gaierror(11001, "getaddrinfo")),
              "إنترنت"), (urllib.error.URLError(socket.timeout("t")),
                          "المهلة"),
             (urllib.error.URLError(ConnectionResetError(10054, "x")),
              "جدار حماية")):
    check(f"سبب الانقطاع بالعربية: «{w}»", w in api.network_reason(e),
          api.network_reason(e))

# ══════════════════════════ 2) بوابةٌ محلية ══════════════════════════
MODE = {"doc": "ok", "renew": 200, "otp": True}
SEEN = []
SKEW = [0]
KS = []


_gen = ec.PrivateKey.generate.__func__


def _generate(cls):
    KS.append(_gen(cls))
    return KS[-1]


ec.PrivateKey.generate = classmethod(_generate)


def _tok():
    k = KS[-1]                       # شهادةُ آخر مفتاحٍ وُلّد — كما تفعل الهيئة
    return base64.b64encode(ec.self_signed_certificate(k).encode()).decode()


class _Z(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_a):
        pass

    def date_time_string(self, timestamp=None):
        return super().date_time_string(time.time() + SKEW[0])

    def _go(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        SEEN.append((method, self.path, self.headers.get("OTP"),
                     self.headers.get("Authorization"), body))
        loc = None
        if self.path == "/production/csids" and method == "PATCH":
            code = MODE["renew"]
            out = ({"errors": [{"code": "Invalid-OTP", "message": "x"}]}
                   if code == 400 else
                   {"binarySecurityToken": _tok(), "secret": "new",
                    "requestID": 77})
        elif self.path in ("/compliance", "/production/csids"):
            code, out = 200, {"binarySecurityToken": _tok(), "secret": "s",
                              "requestID": 5}
        elif self.path == "/compliance/invoices":
            code, out = 200, {"reportingStatus": "REPORTED"}
        elif self.path == "/moved":
            code, out = 200, {"reportingStatus": "REPORTED"}
        elif MODE["doc"] == "reject":
            code, out = 400, {"validationResults": {"errorMessages": [
                {"code": "BR-KSA-63", "message": "buyer address"}]}}
        elif MODE["doc"] == "303" and "clearance" in self.path:
            code, out, loc = 303, {"message": "disabled"}, "/moved"
        elif MODE["doc"] == "409":
            code, out = 409, {}
        elif MODE["doc"] == "500":
            code, out = 500, {}
        elif "clearance" in self.path:
            code, out = 200, {"clearanceStatus": "CLEARED",
                              "clearedInvoice": body.get("invoice")}
        else:
            code, out = 200, {"reportingStatus": "REPORTED"}
        raw = json.dumps(out).encode()
        self.send_response(code)
        if loc:
            self.send_header("Location", loc)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        self._go("POST")

    def do_PATCH(self):
        self._go("PATCH")

    def do_GET(self):
        self._go("GET")


z = _Quiet(("127.0.0.1", 0), _Z)
threading.Thread(target=z.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{z.server_port}"
os.environ["GOLD_ERP_FATOORA_URL"] = URL
ENV = "production"

print("── 2) التسجيل والتجديد بلا توقفٍ للفواتير")
with db() as c:
    pf.save(c, dict({k: v for k, v in ob.DEV_SELLER.items()
                     if k in pf.FIELDS}, env=ENV), "t")
    ob.generate(c, ENV, "t")
check("رمز OTP بأرقامٍ عربية وفراغٍ في وسطه يصل للهيئة لاتينياً",
      ob.request_compliance(ENV, " ١٢٣ 456 ") and SEEN[-1][2] == "123456",
      SEEN[-1][:3])
check("ورمزٌ ناقص أو فيه حرف يُرفض قبل الإرسال",
      fails(lambda: ob.request_compliance(ENV, "12345"), "ستة أرقام")[0]
      and fails(lambda: ob.request_compliance(ENV, "12a456"), "ستة")[0])
with db(readonly=True) as c:
    ob.run_checks(c, ENV)
ob.request_production(ENV)
with db() as c:
    ob.set_enabled(c, True, "t")
    check("الربط مفعّل", ledger.enabled(c))
first = pf.active_credentials(ENV)
with db(readonly=True) as c:
    prof = pf.load(c)
MODE["renew"] = 400
ok, msg = fails(lambda: ob.renew(ENV, "654321", prof), "باقية كما هي", "OTP")
check("تجديدٌ رفضته الهيئة: الشهادة الحالية باقية والسبب بالعربية",
      ok and pf.active_credentials(ENV) == first, msg)
MODE["renew"] = 200
ob.renew(ENV, "654321", prof)
second = pf.active_credentials(ENV)
rq = [s for s in SEEN if s[0] == "PATCH"][-1]
check("التجديد: PATCH برمز OTP وبالشهادة السارية — والجديدة تحلّ محلّها",
      rq[1] == "/production/csids" and rq[2] == "654321"
      and rq[3] == api._auth(first[0], first[1])
      and second[0] != first[0] and second[2] == "production", rq[:3])
MODE["renew"] = 428
n0 = len([s for s in SEEN if s[1] == "/compliance/invoices"])
ob.renew(ENV, "654321", prof)
check("وإن طلبت الهيئة فحوص الامتثال (428): تُجرى الستة ثم تصدر الشهادة",
      len([s for s in SEEN if s[1] == "/compliance/invoices"]) == n0 + 6
      and SEEN[-1][:2] == ("POST", "/production/csids")
      and pf.active_credentials(ENV)[0] != second[0])
live = pf.active_credentials(ENV)
with db() as c:
    ob.generate(c, ENV, "t")
    st = ob.stage(ENV)
    check("مفتاحٌ جديد: الشهادة السارية تبقى تُرسل بها الفواتير حتى تصدر"
          " الجديدة", pf.active_credentials(ENV) == live and st["active"]
          and st["renewing"] and not st["production"]
          and ledger.enabled(c), st["renewing"])
    v = readiness.verdict(c)
    check("ولا يقول «هذا الجهاز بلا شهادة»", "بلا شهادة" not in v[1], v)
    ob.request_compliance(ENV, "123456")
    check("وبعد شهادة الامتثال أيضاً", pf.active_credentials(ENV) == live)
    ob.run_checks(c, ENV)
    ob.request_production(ENV)
    check("ثم تحلّ الجديدة ولا تبقى السابقة",
          pf.active_credentials(ENV) != live
          and "previous" not in pf.load_keys(ENV))

print("── 3) المجموعة الضريبية")
g = dict(prof, vat="399999999910003")
check("رقم مجموعة (الخانة 11 = 1): يُطلب الرقم المميّز للعضو",
      any("المجموعة" in x for x in pf.seller_problems(g))
      and not pf.seller_problems(dict(g, group_tin="3999999999"))
      and not pf.seller_problems(prof))
csr = ob._make_csr(dict(g, group_tin="3999999999"), KS[0], ENV, "u-1")
check("ويُكتب في طلب الشهادة مكان اسم الفرع كما تشترط الهيئة",
      b"3999999999" in ec._unpem(csr))

# ══════════════════════════ 4) الانقطاع ══════════════════════════
print("── 4) انقطاع الإنترنت لا يُضيّع فاتورة")
TODAY = dt.date.today().isoformat()


def sale(c, no, who=None, sub="simplified", price=1500):
    return tf.create_sale(c, who, [
        {"wo_no": no, "weight": 2, "karat": 18, "piece_price": price}],
        TODAY, "t", "piece", 300, 18, subtype=sub,
        buyer_name="نقدي", pay_mode="cash")["id"]


def last(c):
    return dict(c.execute("SELECT * FROM fatoora_documents ORDER BY icv DESC"
                          " LIMIT 1").fetchone())


with db() as c:
    com = add_entity(c, "شركة تجريبية", "customer",
                     vat_number="311111111111113", username="t")
    pf.save_buyer(c, com, {k: v for k, v in ob.SAMPLE_BUYER.items()
                           if k in pf.BUYER_FIELDS})
    s1 = sale(c, "N1")
os.environ["GOLD_ERP_FATOORA_URL"] = "http://127.0.0.1:9"
for _ in range(60):                    # ساعةٌ كاملة بلا إنترنت
    ledger._process_queue(25)
with db(readonly=True) as c:
    r = last(c)
check("ستون محاولةً بلا إنترنت لا تُحسب على المستند (كان يُترك بعد 50)",
      r["status"] == "error" and r["attempts"] == 0
      and "الاتصال" in r["last_error"], (r["attempts"], r["last_error"]))
os.environ["GOLD_ERP_FATOORA_URL"] = URL
ledger._process_queue(25)
with db(readonly=True) as c:
    check("وعند عودته يُرسل فوراً ويُقبل", last(c)["status"] == "reported")
MODE["doc"] = "500"
with db() as c:
    sale(c, "N2")
ledger._process_queue(25)
n = len(SEEN)
ledger._process_queue(25)
with db(readonly=True) as c:
    r = last(c)
check("خادم الهيئة متوقف: يُنتظر قبل الإعادة ولا يُثقل عليه",
      len(SEEN) == n and r["attempts"] == 1 and "يُعاد" in r["last_error"],
      (len(SEEN) - n, r["last_error"]))
MODE["doc"] = "ok"
ledger._process_queue(25, force=True)
with db(readonly=True) as c:
    check("و«إرسال المعلّق الآن» لا ينتظر", last(c)["status"] == "reported")
check("المهلة تتضاعف حتى ساعة ولا تتوقف أبداً",
      [ledger._retry_wait(i) for i in (0, 1, 2, 3, 7, 500)]
      == [0, 60, 120, 240, 3600, 3600])
MODE["doc"] = "303"
with db() as c:
    s3 = sale(c, "N3", com, "standard")
SEEN.clear()
ledger._process_queue(25)
with db(readonly=True) as c:
    r = last(c)
check("الهيئة أوقفت الاعتماد (303 بعنوان تحويل): تُبلَّغ ولا يُتبع التحويل",
      r["status"] == "reported" and "/moved" not in [s[1] for s in SEEN],
      (r["status"], [s[:2] for s in SEEN]))
from services import print_manager as pm  # noqa: E402
check("ولا يُطبع عليها «نسخةٌ قبل الاعتماد»", pm._clearance_note(r) == "")
check("مستندٌ وصل الهيئة وضاع ردّه (409/208): مقبول",
      ledger.interpret(409, {}, True)[0] == "cleared"
      and ledger.interpret(208, {}, False)[0] == "reported")

# ══════════════════════════ 5) الرفض ══════════════════════════
print("── 5) فاتورةٌ رفضتها الهيئة تُصحَّح وتُعاد")
MODE["doc"] = "reject"
with db() as c:
    sr = sale(c, "R1", com, "standard")
ledger._process_queue(25)
with db() as c:
    bad = last(c)
    check("رُفضت وسببها محفوظ", bad["status"] == "rejected"
          and "BR-KSA-63" in bad["last_error"], bad["last_error"])
    ok, msg = fails(lambda: ledger.guard_change(c, "invoices", sr),
                    "إعادة إصدار المرفوضة")
    check("ومحاولة تعديلها تدلّ على الطريق الصحيح (لا إشعار دائن)", ok, msg)
    v = readiness.verdict(c)
    check("والحالة تقول: توجد فواتير مرفوضة", "مرفوضة" in v[1], v)
    pf.save_buyer(c, com, dict(ob.SAMPLE_BUYER, street="طريق مصحّح"))
    # صدرت أمس ورُفضت — تُعاد اليوم بتاريخها
    before = ledger.chain_docs(c)
    res = ledger.reissue(c, bad["id"], "t")
    new = last(c)
    old = dict(c.execute("SELECT * FROM fatoora_documents WHERE id=?",
                         (bad["id"],)).fetchone())
MODE["doc"] = "ok"
check("مستندٌ جديد: معرّفٌ وعدّادٌ وبصمة جديدة — والرقم والتاريخ كما هما",
      new["uuid"] != bad["uuid"] and new["icv"] == bad["icv"] + 1
      and new["pih"] == bad["invoice_hash"]
      and new["doc_no"] == bad["doc_no"]
      and new["issue_date"] == bad["issue_date"]
      and "طريق مصحّح" in new["xml"], (new["icv"], bad["icv"]))
check("والمرفوض باقٍ في السجل ويشير إلى بديله",
      old["archived"] == 1 and old["replaced_by"] == new["id"]
      and old["xml"] == bad["xml"], (old["archived"], old["replaced_by"]))
ledger._process_queue(25)
with db() as c:
    r = last(c)
    check("وقبلتها الهيئة", r["status"] == "cleared", r["last_error"])
    check("والسلسلة متصلة بلا فجوة", [x["icv"] for x in ledger.chain_docs(c)]
          == list(range(1, len(before) + 2)))
    check("ولا فواتير مرفوضة باقية", "مرفوضة" not in readiness.verdict(c)[1],
          readiness.verdict(c))
    check("والمقبولة لا تُعاد — تصحيحها إشعارٌ دائن", fails(
        lambda: ledger.reissue(c, r["id"]), "إشعارٍ دائن")[0])
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    check("وفاتورةٌ جديدة بتاريخ أمس ما زالت مرفوضة", fails(
        lambda: ledger.issue(c, "invoices", s1, dict(
            ledger.build_doc(c, s1), issue_date=yesterday)), yesterday)[0])
    items = {i["title"]: i for i in readiness.run(c)["items"]}
    chain = [i for t, i in items.items() if "ICV" in t or "PIH" in t
             or "بصمة كل" in t or "الختم التشفيري" in t]
    check("وفحص الجاهزية: العدّاد والسلسلة والبصمات والأختام سليمة",
          len(chain) == 4 and all(i["status"] == "ok" for i in chain),
          [(i["title"], i["detail"]) for i in chain])
    check("اسم ملف XML كما تشترطه الهيئة",
          ledger.xml_name(r, prof["vat"]).startswith(
              f"{prof['vat']}_{TODAY.replace('-', '')}T")
          and ledger.xml_name(dict(r, doc_no="INV/2026-7"), "3").endswith(
              "_INV-2026-7.xml"), ledger.xml_name(r, prof["vat"]))

print("── 6) ساعة الجهاز والنصوص الملصوقة")
SKEW[0] = 7200                          # ساعة الهيئة تسبق الجهاز ساعتين
api.ping(ENV)
with db(readonly=True) as c:
    n_inv = c.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]


def _try():
    with db() as c:
        sale(c, "K1")


ok, msg = fails(_try, "120 دقيقة")
with db(readonly=True) as c:
    n2 = c.execute("SELECT COUNT(*) FROM invoices").fetchone()[0]
check("ساعةٌ منحرفة ساعتين: لا تصدر الفاتورة بوقتٍ خاطئ — ولا يُحفظ شيء",
      ok and n2 == n_inv, (msg, n_inv, n2))
api.LAST["clock"] = (api.LAST["clock"][0] - 7200, api.LAST["clock"][1])
with db() as c:
    check("وبعد ضبط الساعة تصدر بلا إعادة تشغيل", bool(sale(c, "K2")))
SKEW[0] = 0
api.ping(ENV)
x = ubl.E("cbc:Name", "طقم\x0b ذهب\x00\x1f\nسطر").render(0)
check("محارف التحكم الملصوقة تُحذف (تُسقط الهيئة الفاتورة بها)",
      x == "<cbc:Name>طقم ذهب\nسطر</cbc:Name>", repr(x))

print("── 7) الشاشة")
from PyQt5 import QtWidgets  # noqa: E402

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui import fatoora_screen as fs  # noqa: E402

SHOWN = []
fs.info = lambda _p, m: SHOWN.append(("info", str(m)))
fs.err = lambda _p, m: SHOWN.append(("err", str(m)))
dlg = fs.FatooraDialog(None, {"username": "t"})
check("بعد صدور الشهادة: زر الخطوة ④ يصير «تجديد الشهادة»",
      "تجديد" in dlg.b4.text() and dlg.b4.isEnabled(), dlg.b4.text())
dlg.refresh_log()
cells = [dlg.ltable.item(r, 8).text() for r in range(dlg.ltable.rowCount())]
check("سجل الفواتير يُظهر المرفوضة وما حلّ محلّها",
      any("حلّ محلّها" in t for t in cells), cells)


def _pump(cond, sec=15):
    t0 = time.time()
    while time.time() - t0 < sec and not cond():
        app.processEvents()
        time.sleep(0.02)


ledger._process_queue(25)
MODE["doc"] = "reject"
with db() as c:
    sale(c, "S1", com, "standard")
ledger._process_queue(25)
dlg.refresh_log()
dlg.ltable.setCurrentCell(0, 0)
MODE["doc"] = "ok"
SHOWN.clear()
dlg.reissue()
check("زر «♻ إعادة إصدار المرفوضة» يعمل من الشاشة",
      SHOWN and SHOWN[0][0] == "info" and "العدّاد" in SHOWN[0][1], SHOWN)
from services import tenant_db  # noqa: E402
_pq = ledger.process_queue
ledger.process_queue = lambda limit=25, force=False: ledger._process_queue(
    limit, force)
SHOWN.clear()
btn = QtWidgets.QPushButton("x")
dlg.send_now(btn)
_pump(lambda: SHOWN)
ledger.process_queue = _pq
check("و«إرسال المعلّق» يقول النتيجة لا العدد وحده",
      SHOWN and SHOWN[0][0] == "info" and "قبلتها الهيئة" in SHOWN[0][1],
      SHOWN)
z.shutdown()

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.stdout.flush()
os._exit(1 if BAD else 0)
