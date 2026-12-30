# -*- coding: utf-8 -*-
"""رابط المدير وجهاز البرنامج مطفأ — النسخة السحابية الواحدة (5.12.135 · قطعاً 5.12.138).

    python3 tools/check_link_cloud.py
    (والتجربة الكاملة في متصفح: node tools/offline/e2e_cloud.cjs
     · وخادم السحابة وحده: node mobile/tests/link_cloud.test.mjs)

* النسخة تحمل صفحات الرابط كما يعرضها الجهاز، بلا المقفل ولا التسجيل ولا الرمز.
* مشفّرة: لا تُقرأ بلا الرابط ورمزه، وأي عبثٍ فيها يُرفض. ويفكّها المتصفح بالمثل.
* وفيها صور الموديلات والفواتير؛ كلٌّ منها مرةً واحدة مهما تكرّرت.
* الجديدة تحلّ محل السابقة ولا يُرفع منها إلا ما تغيّر، ولا شيء إن لم يتغيّر شيء.
* الإيقاف · رابطٌ جديد · الشبكة المحلية · حسابٌ موقوف · إلغاء الخيار: تُحذف.
* التوقيت: كل خمس دقائق فيها حركة، ومهلةٌ عند التعثّر، وعند الإغلاق.
"""
import datetime
import hmac
import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zlib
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
    copies, parts, log, sent, down, slow, full = {}, {}, [], [], False, 0, False
    gap, day, crowd = 0, 0, False         # 5.12.139: السحابة تطلب التباعد حين تقترب من حدّ اليوم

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
        j = json.loads(body or b"{}")
        i = q.get("id") or j.get("id")
        row, have = c.copies.get(i), {k[1] for k in c.parts if k[0] == i}
        out = {"ok": True}
        if row and row["wk"] != wk:
            out = {"ok": False, "e": "wk"}
        elif a == "have":
            out["no"] = [h for h in j["hs"] if h not in have]
        elif a == "add" and c.crowd:
            out = {"ok": False, "e": "busy"}
        elif a == "add" and c.full and q.get("k") == "p":
            out = {"ok": False, "e": "full"}
        elif a == "add":
            assert len(body) <= 1_001_000, len(body)
            c.copies.setdefault(i, {"wk": wk, "gen": ""})
            for h, d in j:
                c.parts[(i, h)] = d
                c.sent.append((h, len(d), q.get("k")))
        elif a == "commit":
            L = j.get("all") or j["add"]
            if "all" not in j and (row or {}).get("gen") != j["base"]:
                out = {"ok": False, "e": "base"}
            elif set(L) - have or j["gen"] not in L:
                out = {"ok": False, "e": "short"}
            else:
                row.update(gen=j["gen"], share=j["share"], p=j["p"], salt=j["salt"])
                for h in (have - set(L) if "all" in j else j["drop"]):
                    c.parts.pop((i, h), None)
                out["used"] = 9_000_000
                out["size"] = sum(len(d) for k, d in c.parts.items() if k[0] == i)
        elif a in ("seen", "del") and not (row and row["gen"]):
            out = {"ok": False, "e": "none"}
        elif a == "seen":
            out.update(gen=row["gen"], used=9_000_000)
        elif a == "del":
            del c.copies[i]
            for k in [k for k in c.parts if k[0] == i]:
                del c.parts[k]
        if out["ok"] and a in ("commit", "seen"):
            out.update(gap=c.gap, day=c.day)
        b = json.dumps(out).encode()
        self.send_response(200 if out["ok"] else 403)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    @classmethod
    def blob(cls, i, h=None):
        import base64
        return base64.b64decode(cls.parts[(i, h or cls.copies[i]["gen"])])


class Copy:
    """النسخة كما يقرؤها الجوال: الأصل ثم قطعه."""

    def __init__(self, i, mk):
        self.i, self.mk = i, mk
        self.hd = self.js(Cloud.copies[i]["gen"])
        self.T = {k: v for q in self.hd["b"] for k, v in self.js(q[0]).items()}
        self.rels, self.seg = [e[0] for e in self.hd["u"]], {}

    def raw(self, h):
        return lc.unseal(Cloud.blob(self.i, h), self.mk, h)

    def js(self, h):
        return json.loads(zlib.decompress(self.raw(h)))

    def page(self, rel):
        e = next((x for x in self.hd["u"] if x[0] == rel), None)
        if e and e[1] not in self.seg:
            self.seg[e[1]] = self.js(self.hd["q"][e[1]][0])
        return e and "".join(self.T[p["b"]] if isinstance(p, dict) else p for p in self.seg[e[1]][e[2]])

    def names(self):
        return {Cloud.copies[self.i]["gen"]} | {q[0] for q in self.hd["q"] + self.hd["b"]} | {a[0] for a in self.hd["a"].values()}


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

from PIL import Image, ImageDraw  # noqa: E402
from models import models_catalog as mc  # noqa: E402

for nm, size in (("Q1", (900, 700)), ("Q2", (300, 200)), ("Q3", (300, 200))):
    im = Image.new("RGB", size, (250, 240, 215))
    for z in range(0, size[0], 9):
        ImageDraw.Draw(im).ellipse((z, z // 2, z + 90, z // 2 + 70), outline=(z % 200, 120, 40), width=3)
    im.save(str(mc.images_dir() / f"{nm}.jpg"), quality=90)
D = datetime.date.today().isoformat()
with db() as c:
    A = add_entity(c, "عميل السحابة", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": f"{9100 + k}", "model_no": "Q1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5} for k in range(5)], D, "t")
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='9101'").fetchone()[0]
    SALE = invoices.create_sale(c, A, [{"work_order_id": wid}], D, "t", apply_vat=False)
    SALE = SALE if isinstance(SALE, int) else c.execute("SELECT MAX(id) FROM invoices").fetchone()[0]
    ACC = c.execute("SELECT account_id FROM entities WHERE id=?", (A,)).fetchone()[0]
    # 5.12.142: العميل نفسه اشترينا منه — فله صفحةٌ في قسمي «تحليل المبيعات»
    invoices.create_purchase(c, A, [{"work_order_id": inventory.create_return_stub(c, "9300", 7, 0, 0, .5, 9, "t")["id"]}], D, "t", apply_vat=False)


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
check("عبر الإنترنت: تُرفع", lc.once(0) == "up" and Cloud.log == ["have", "add", "commit"], Cloud.log)
with db(readonly=True) as c:
    W = lc._who(c)
ID = W["id"]
check("والرابط الدائم يحمل عنوان الجهاز ورمزه بعد «#» (لا يصلان خادماً)",
      lc.link_for(URL) == f"{lc.site()}/m/#fac.tail1.ts.net/{TOK}"
      and lc.share_url(URL, True).endswith("/s") and lc.share_url("http://192.168.1.5:8000/m/abc") == "http://192.168.1.5:8000/m/abc")

print("── 2) ما في النسخة")
K = Copy(ID, W["mk"])
rels, page = K.rels, K.page
check(f"فيها صفحات الرابط ({len(rels)}) وفهرس الأسماء", "" in rels and "/boxes" in rels and "/offline/index" in rels
      and any(r.startswith("/stmt?acc=") for r in rels) and "?tab=guide" in rels, rels[:20])
from services import link_fp  # noqa: E402


def live(rel):
    sp = urlsplit(BASE + rel)
    r = mw._handle("GET", [p for p in sp.path.split("/") if p][1:], {k: v[-1] for k, v in parse_qs(sp.query).items()}, {"Host": "fac.tail1.ts.net", "X-Forwarded-Proto": "https"}, None)
    b = r["body"]
    return b.decode() if isinstance(b, bytes) else b


def slim(b):                              # صور المستند خرجت منه إلى قطعها
    return re.sub(r"data:image/[a-z]+;base64,[A-Za-z0-9+/=]{1500,}|" + re.escape(BASE) + r"/\.p/\w+", "@", b)


diff = [r for r in rels if link_fp.body_hash(slim(page(r).replace(lc.BASE, BASE))) != link_fp.body_hash(slim(live(r)))]
check("وكل صفحةٍ فيها كما يعرضها الجهاز حرفاً بحرف", not diff, diff[:5])
bad = [r for r in rels if r.startswith(("/ops", "/sec", "/codes", "/backup", "/logout", "/img", "/offline/wo", "/offline/tax")) or "tab=sale" in r]
check("بلا تسجيلٍ ولا رموزٍ ولا نسخٍ احتياطية ولا صور", not bad, bad)
raw = "".join(page(r) for r in rels) + json.dumps(K.hd, ensure_ascii=False)
check("ورمز الرابط ومفاتيحه ليست فيها", TOK not in raw and W["secret"] not in raw and W["wk"] not in raw)
b64 = "".join(Cloud.parts.values())
allb = b"".join(Cloud.blob(ID, h) for _i, h in Cloud.parts)
check("والسحابة لا ترى اسماً ولا رمزاً", TOK not in b64 + json.dumps(Cloud.copies) and "عميل".encode() not in allb and b"RIFF" not in allb
      and W["secret"] not in json.dumps(Cloud.copies) and W["mk"] not in json.dumps(Cloud.copies))
check("والقطع المكررة محفوظةٌ مرةً: أصغر بعشر مرات فأكثر", len(b64) * 10 < sum(len(page(r).encode()) for r in rels), (len(b64), sum(len(page(r).encode()) for r in rels)))
check("وليس في السحابة إلا قطعها", K.names() == {h for _i, h in Cloud.parts})

print("── 2ب) الصور")
check("الصفحات أولاً ثم الصور: الجولة التالية ترفعها وحدها", not [a for a in K.hd["a"] if a.startswith("/img/")] and lc.state()["more"] and lc.pending())
Cloud.sent.clear()
check("فتُرفع", lc.once(0) == "up" and not lc.state()["more"] and [x for x in Cloud.sent if x[2] == "p"], Cloud.sent)
K = Copy(ID, W["mk"])
page = K.page
more_ = [r for r in K.rels if r not in rels]
check("ومعها ما تفتحه الأزرار: صور الفاتورة وصور اللوحة وتقرير العميل", all(any(x in r for r in more_) for x in ("_models/", "panel_photos", "customer_analytics")) and all(r in K.rels for r in rels), more_[:5])
rels = list(K.rels)
diff = [r for r in more_ if link_fp.body_hash(slim(page(r).replace(lc.BASE, BASE))) != link_fp.body_hash(slim(live(r)))]
check("كما يعرضها الجهاز حرفاً بحرف", not diff, diff[:5])
A_ = K.hd["a"]
check("صورة موديلٍ ظهر في صفحةٍ — وما لم يظهر لا يُرفع", "/img/q1" in A_ and A_["/img/q1"][1] in ("image/webp", "image/jpeg") and "/img/q3" not in A_, list(A_))
check("وهي صورة البرنامج نفسها", K.raw(A_["/img/q1"][0]) in (mw.thumb_webp(mc.image_path("Q1"), mw.THUMB_W), mw.thumb(mc.image_path("Q1"), mw.THUMB_W)[0]))
inv = next((r for r in K.rels if r.startswith("/doc/invoices/") and lc.BASE + "/.p/" in page(r)), None)
pic = inv and re.search(re.escape(lc.BASE) + r"(/\.p/\w+)", page(inv)).group(1)
check("وصورة الفاتورة خارجها وفي مكانها رابطها", inv and "base64," not in re.sub(r"base64,[^\"')]{0,1500}[\"')]", "", page(inv)) and Image.open(io.BytesIO(K.raw(A_[pic][0]))).size[0] > 20, (inv, pic, [r for r in K.rels if "/doc/" in r][:5]))
import html  # noqa: E402

LNK = sorted({html.unescape(x) for r in K.rels for x in re.findall(r'(?:href|action)="' + re.escape(lc.BASE) + r'([^"#]*)', page(r))})
# اختيار الجهة في «تحليل المبيعات» يرسل النموذج كاملاً: العيار والفترة وطريقة العرض
ANF = [f"/analytics{s}?c={A}&mf=1&from=2020-01-01&to={D}&k=18&mode=detail" for s in ("", "/buy")]
check("وخطّ المستندات معها", any(a.startswith("/font/") for a in A_))
check("والسحابة بعدها على آخرها: لا شيء يُرسل", lc.once(0) == "idle")

print("── 3) التشفير")


def bad_open(blob, mk):
    try:
        lc.unseal(blob, mk)
        return False
    except ValueError:
        return True


B, G0 = Cloud.blob(ID), Cloud.copies[ID]["gen"]
check("بمفتاحٍ آخر لا تُفتح", bad_open(B, lc.master(TOK, "x", W["share"])) and bad_open(B, lc.master(TOK, "", "0" * 64)) and bad_open(B, lc.master(TOK[:-1], "", W["share"])))
check("وتغيير بايتٍ واحدٍ أو بترها يُرفض", all(bad_open(x, W["mk"]) for x in (B[:100] + bytes([B[100] ^ 1]) + B[101:], B[:-1], B[:40], b"", b"XXXX" + B[4:])))
try:
    lc.unseal(Cloud.blob(ID, K.hd["q"][0][0]), W["mk"], G0)
    swap = False
except ValueError:
    swap = True
check("وقطعةٌ مكان أخرى تُرفض", swap)
s1, s2, s3 = lc.seal(b"a" * 100, W["mk"]), lc.seal(b"a" * 99 + b"b", W["mk"]), lc.seal(b"a" * 100, W["mk"][::-1])
check("واسم القطعة ورقمها من محتواها ومفتاحها (لا يتكرر السيل على محتوى آخر)", s1 == lc.seal(b"a" * 100, W["mk"]) and len({s1[0], s2[0], s3[0]}) == 3
      and len({s1[1][20:36], s2[1][20:36], s3[1][20:36]}) == 3 and s1[1][36:80] != s2[1][36:80])
node = shutil.which("node")
js = (ROOT / "mobile/site/link/mc.js").read_text(encoding="utf-8")
check("قارئ النسخة في الموقع وفي عامل الرابط واحدٌ حرفاً بحرف", ui.MC_JS == js)
look = (ROOT / "mobile/site/link/look.js").read_text(encoding="utf-8").split("\n", 1)[1]
i = mw._SW_JS.index("function look(")
check("وقواعد البحث كذلك", look[:look.index("function look(")] in mw._SW_JS and look[look.index("function look("):].rstrip() in mw._SW_JS and i > 0)
if node:
    pin = mw._hash_pin("4826")
    # والنسخة المتصلة من برنامجٍ أقدم (5.12.135 – 5.12.137) تبقى مقروءة
    old = b"".join(len(z).to_bytes(4, "big") + z for z in (zlib.compress(json.dumps(x).encode()) for x in (
        {"u": [["/boxes", 0, 0, 0, 0, "h", ""]], "c": ["text/html"], "s": [""], "T": "", "at": 1}, ["<nav>x</nav>"], [["a@@MWB@@", 0, "z"]])))
    ek, mac = lc._keys(W["mk"])
    ob = b"MWC1" + b"n" * 16 + lc._stream(ek, b"n" * 16, old)
    ob += hmac.new(mac, ob, "sha256").digest()
    import base64
    (pathlib.Path(T) / "b.json").write_text(json.dumps({"p": {h: d for (_i, h), d in Cloud.parts.items()}, "old": base64.b64encode(ob).decode()}))
    code = js.replace("var MC=", "globalThis.MC=") + """
const fs=require('fs');(async()=>{const [t,ph,sh,gen,pic]=JSON.parse(process.argv[2]),F=JSON.parse(fs.readFileSync(process.argv[3])),b=x=>new Uint8Array(Buffer.from(x,'base64')),raw=x=>Uint8Array.from(Buffer.from(x,'hex'));
const k=await MC.key(t,'',sh),got=h=>MC.piece(b(F.p[h]),raw(k),h),hd=async()=>JSON.parse(new TextDecoder().decode(MC.inflJS(await got(gen))));
const pk=MC.load2(await hd(),got),p=await pk.page('/boxes','/m/x'),a=await pk.asset('/img/Q1?'.slice(0,-1)),q=await pk.asset(pic);
const ks=Object.keys(F.p);let e='',s='';try{const u=b(F.p[gen]);u[60]^=1;await MC.piece(u,raw(k),gen);}catch(x){e=x.mc;}try{await MC.piece(b(F.p[ks.find(x=>x!==gen)]),raw(k),gen);}catch(x){s=x.mc;}
const L=JSON.parse(process.argv[4]),dead=L.filter(u=>MC.near(pk,u)===null&&!/^\\/(img|font|\\.p|ops|sec|backup|logout|api|vis|manifest|icon)|^\\/tax[sp]\\?tab=|edit=/.test(u));
const DS=globalThis.DecompressionStream;globalThis.DecompressionStream=undefined;const p2=await MC.load2(await hd(),got).page('/boxes','/m/x');globalThis.DecompressionStream=DS;
const o=await (await MC.load(await MC.unseal(b(F.old),k))).page('/boxes','/m/x');
console.log(JSON.stringify({id:await MC.id(t),pr:await MC.proof(t,ph),k,ph:await MC.pinHash('4826',ph.split('$')[0]),n:pk.hd.u.length,b:p.b,same:p.b===p2.b,e,s,a:a.c+Buffer.from(a.b.slice(0,4)).toString(),q:q.b.length,dead:dead,links:L.length,wrong:MC.near(pk,"/doc/panel_photos/1?p=nothing"),tax:MC.near(pk,"/taxs"),an:JSON.parse(process.argv[5]).map(u=>MC.near(pk,u)),doc:MC.near(pk,"/doc/customer_analytics/"+process.argv[6]+"?s=buy&k=21"),nob:MC.near(pk,"/analytics/buy?c=99999&k=18"),none:await pk.asset('/img/none'),o:o.b}));})();"""
    (pathlib.Path(T) / "t.cjs").write_text(code, encoding="utf-8")
    r = subprocess.run([node, str(pathlib.Path(T) / "t.cjs"), json.dumps([TOK, pin, W["share"], G0, pic]), str(pathlib.Path(T) / "b.json"), json.dumps(LNK), json.dumps(ANF), str(A)], capture_output=True, timeout=60)
    try:
        j = json.loads(r.stdout.decode())
    except ValueError:
        j = {"err": r.stderr.decode()[-500:]}
    check("والمتصفح يشتقّ المفاتيح نفسها ويفتحها كما هي", j.get("id") == ID and j.get("pr") == lc.proof(TOK, pin) and j.get("k") == W["mk"]
          and j.get("ph") == pin and j.get("n") == len(rels) and j.get("b") == page("/boxes").replace(lc.BASE, "/m/x"), {k: str(v)[:80] for k, v in j.items()})
    check("ويفكّ الضغط ولو كان قديماً، ويرفض ما عُبث به وما وُضع مكان غيره", j.get("same") and j.get("e") == "seal" and j.get("s") == "seal")
    check("والصور: الموديل بأي كتابةٍ لاسمه، وصورة الفاتورة", j.get("a") in ("image/webpRIFF",) and j.get("q") > 100 and j.get("none") is None, j.get("a"))
    check(f"وكل زرٍّ في صفحاتها ({j.get('links')}) يفتح صفحته: صور الفاتورة وتقرير العميل وصوره — إلا ما يُسجَّل من الجهاز", j.get("dead") == [] and any("/doc/invoice_models/" in x for x in LNK) and any("/doc/panel_photos/" in x for x in LNK), str(j.get("dead"))[:900])
    check("وصور بندٍ لا تُعرض مكان بندٍ آخر، ولوحة الضريبية تفتح سجلّها", j.get("wrong") is None and j.get("tax") == "/taxs?tab=reg", (j.get("wrong"), j.get("tax")))
    check("واختيار الجهة في «تحليل المبيعات» يفتح صفحتها في قسمها — المبيعات والمشتريات — وورقتها، ولا يفتح غيرها",
          j.get("an") == [f"/analytics?c={A}", f"/analytics/buy?c={A}"] and "s=buy" in (j.get("doc") or "") and j.get("nob") is None,
          (j.get("an"), j.get("doc"), j.get("nob")))
    check("والنسخة المتصلة من برنامجٍ أقدم تبقى تُفتح", j.get("o") == "a/m/x<nav>x</nav>z", j.get("o"))

print("── 4) متى تُرسل")
n0 = len(Cloud.log)
check("لم يتغيّر شيء: لا اتصال أصلاً", lc.once(0) == "idle" and len(Cloud.log) == n0)
with db() as c:
    mw._set(c, "ui_some_width", "5")
check("وحفظٌ لا يُعرض (عرض عمود): لا يُعاد الرفع", lc.once(0) == "idle" and "add" not in Cloud.log[n0:], Cloud.log[n0:])
post(777)
Cloud.sent.clear()
whole = sum(map(len, Cloud.parts.values()))
calls, orig = [], mw._handle


def spy(method, parts, q, h, b):
    calls.append("/".join(parts[1:]) + str(q))
    return orig(method, parts, q, h, b)


mw._handle = spy
g0 = lc.state()["gen"]
check("تغيّرت الدفاتر: تُرفع الجديدة وحدها وتُحذف السابقة", lc.once(0) == "up" and lc.state()["gen"] != g0 and Copy(ID, W["mk"]).names() == {h for _i, h in Cloud.parts})
up = sum(x[1] for x in Cloud.sent)
check(f"ولا يُرفع إلا ما تغيّر ({up // 1000} من {whole // 1000} ك.ب، بلا صورٍ من جديد)", up < whole * .7 and not [x for x in Cloud.sent if x[2] == "p"], (up, whole))
mw._handle = orig
check(f"ولا يُعاد رسم إلا ما تأثّر ({len(calls)} من {len(rels)})", 0 < len(calls) < len(rels), len(calls))
page = Copy(ID, W["mk"]).page
check("وفيها الحركة الجديدة", "777" in page(next(r for r in rels if r.startswith(f"/stmt?acc={ACC}"))))
v = mw.data_version()
check("وإرسالها لا يغيّر بصمة البيانات (وإلا تكرّر بلا نهاية)", lc.state()["v"] == v and lc.once(0) == "idle")
check("وملف حالها لا يدخل النسخ الاحتياطية", link_backup._is_secret(lc.STATE_FILE) and link_backup._is_secret(lc.MAP_FILE) and lc._state_path().exists())
now = [time.time()]
lc._now = lambda: now[0]
lc.AGAIN = 0.02
lc._go.__defaults__ = (0,)                # بلا استراحة البرنامج بين كل صفحتين
now[0] += lc.SEEN + 5
n0 = len(Cloud.log)
check("وكل خمس دقائق «ما زلت هنا» بلا رفع", lc.pending() and lc.once(0) == "seen" and Cloud.log[n0:] == ["seen"], Cloud.log[n0:])
Cloud.copies.clear()
Cloud.parts.clear()
now[0] += lc.SEEN + 5
check("وإن ضاعت من السحابة رُفعت من جديد", lc.once(0) == "up" and ID in Cloud.copies)
lc.once(0)
del Cloud.parts[next(k for k in Cloud.parts if k[1] in [q[0] for q in Copy(ID, W["mk"]).hd["q"]])]
post(3)
lc._save(dict(lc.state(), day="2000-01-01"))
check("وقطعةٌ ضاعت منها وحدها: تُعرف في فحص اليوم وتُرفع", lc.once(0) == "up" and Copy(ID, W["mk"]).names() <= {h for _i, h in Cloud.parts})
lc.once(0)
lc.forget()                               # البرنامج أُعيد تشغيله: الذاكرة فارغة وسجلّه على القرص
with db() as c:                           # حركةٌ لا تخصّ جهةً لها مستندات
    far = [r[0] for r in c.execute("SELECT id FROM accounts WHERE is_active=1 AND code LIKE '5%' AND id NOT IN (SELECT parent_id FROM accounts WHERE parent_id IS NOT NULL) AND id NOT IN (SELECT account_id FROM journal_lines) ORDER BY code LIMIT 2")]
    post_entry(c, D, "قيد مصروف", [{"account_id": far[0], "cash_debit": 4}, {"account_id": far[1], "cash_credit": 4}], username="t")
drew, orig = [], mw._handle
mw._handle = lambda *a: (drew.append("/".join(a[1][1:])), orig(*a))[1]
Cloud.sent.clear()
ok_ = lc.once(0) == "up"
mw._handle = orig
K = Copy(ID, W["mk"])
check(f"وبعد إعادة تشغيله: لا تُرسم مستنداتٌ لم تتغيّر، ولا تُرفع صورةٌ ثانيةً ({len(drew)} من {len(K.rels)})", ok_ and len(drew) < len(K.rels) and not [x for x in Cloud.sent if x[2] == "p"]
      and "/img/q1" in K.hd["a"] and K.names() == {h for _i, h in Cloud.parts}, (len(drew), drew, Cloud.sent))
diff = [r for r in K.rels if link_fp.body_hash(slim(K.page(r).replace(lc.BASE, BASE))) != link_fp.body_hash(slim(live(r)))]
check("وكل صفحةٍ بعدها كما يعرضها الجهاز", not diff, diff[:5])
with db() as c:
    inventory.create_work_orders_batch(c, [{"wo_no": "9201", "model_no": "Q2", "gold": 10, "small_stones": 0, "big_stones": 0, "wage_per_gram": 5}], D, "t")
Cloud.full = True
lc._go(None)
check("امتلأت مساحة السحابة: الصفحات تُرفع بلا صورٍ جديدة", lc._S["err"] and lc._go(None) == "up" and "/img/q2" not in Copy(ID, W["mk"]).hd["a"] and "/img/q1" in Copy(ID, W["mk"]).hd["a"] and not lc.state()["more"], (lc._S, Cloud.log[-6:]))
Cloud.full = False
now[0] += 90000
post(6)
check("وبعد يومٍ تُعاد المحاولة فتصل", lc.once(0) == "up" and "/img/q2" in Copy(ID, W["mk"]).hd["a"])


def reset():
    lc._S.update(busy=False, next=0.0, v=mw.data_version(), first=0.0, fails=0, err="", force=False, born=now[0] - 9999)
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
n0 = len(Cloud.log)
check("نصف ساعةٍ بلا حركة: لا رفع، ووقتها يتجدّد كل خمس دقائق", spin(1800) is None and set(Cloud.log[n0:]) == {"seen"} and 5 <= len(Cloud.log) - n0 <= 7, Cloud.log[n0:])
reset()
now[0] += lc.GAP
post(11)
s = spin(600)
check(f"أول حركةٍ بعد هدوء: تُرسل بعد {s} ث", s and lc.QUIET <= s <= lc.QUIET + 20, s)
reset()
n0, t0 = len(Cloud.log), now[0]
for k in range(80):                       # حركةٌ كل نصف دقيقة أربعين دقيقة
    post(20 + k)
    spin(30, 10, False)
ups = Cloud.log[n0:].count("commit")
check(f"وعملٌ متواصل أربعين دقيقة: كل خمس دقائق نسخة ({ups})", 7 <= ups <= 9, ups)
reset()
now[0] += lc.GAP
post(12)
Cloud.down = True
n0 = len(Cloud.log)
spin(3600, 10, False)
tries = len(Cloud.log[n0:])
check(f"والسحابة لا تردّ ساعةً: محاولاتٌ متباعدة ({tries}) بلا خطأٍ للمستخدم", 3 <= tries <= 15 and lc._S["err"], tries)
g1 = lc.state()["gen"]
check("والسابقة باقية", Cloud.copies[ID]["gen"] == g1)
Cloud.down = False
check("وعادت: تُرفع وحدها", spin(3700, 10) is not None and lc._S["err"] == "")
Cloud.gap, Cloud.day = 1800, 74           # ازدحمت: نسخةٌ كل نصف ساعة
reset()
now[0] += lc.GAP
post(13)
spin(900)
n0 = len(Cloud.log)
for k in range(60):                       # ساعةٌ من العمل المتواصل
    post(40 + k)
    spin(60, 20, False)
ups = Cloud.log[n0:].count("commit")
check(f"وازدحام السحابة: تتباعد النسخ كما طلبت ({ups} في الساعة) ويظهر سببه", 1 <= ups <= 3 and lc.status()["gap"] == 1800 and lc.status()["load"] == 74, (ups, lc.status()))
Cloud.crowd = True
post(14)
spin(4000, 20, False)
check("وبلغت حدّ اليوم: السابقة باقية والسبب مفهوم", lc._S["err"] == "السحابة مشغولة الآن" and Cloud.copies[ID]["gen"], lc._S["err"])
Cloud.crowd, Cloud.gap, Cloud.day = False, 0, 0
check("وفي اليوم التالي تعود كل خمس دقائق", spin(7300, 10) is not None and lc._S["err"] == "" and lc.status()["gap"] <= lc.GAP, (lc._S["err"], lc.status()["gap"]))

print("── 5) الرمز والأقفال والرابط الجديد: في الحال")
with db() as c:
    mw.set_pin(c, "4826")
s = spin(60)
with db(readonly=True) as c:
    W2 = lc._who(c)
check(f"رمز دخولٍ جديد: نسخةٌ بمفتاحٍ جديد خلال {s} ث", s and s <= 15 and W2["mk"] != W["mk"] and bad_open(Cloud.blob(ID), W["mk"]) and Copy(ID, W2["mk"]).names() >= {h for _i, h in Cloud.parts})
check("والسحابة تعرف ملح الرمز لا الرمز ولا بصمته", Cloud.copies[ID]["salt"] == W2["pin"].split("$")[0] and W2["pin"].split("$")[1] not in json.dumps(Cloud.copies))
with db() as c:
    mweb.set_ops_pin(c, "9999")
    mweb._set(c, mweb.K_LOCKED, json.dumps(["boxes", "customers", "ops"]))
s = spin(60)
K2 = Copy(ID, W2["mk"])
r2 = K2.rels
check("لوحةٌ قُفلت برمز: تخرج من النسخة في الحال", s and s <= 15 and not [r for r in r2 if r.startswith("/boxes") or "customers" in r] and "?tab=guide" in r2, (s, len(r2)))
lk = [r for r in r2 if "unlock" in K2.page(r) and "رمز" in K2.page(r) and "هذه اللوحة مقفلة" in K2.page(r)]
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
_cd, n0 = licensing.cloud_denied, len(Cloud.log)
licensing.cloud_denied = lambda t: True
spin(60)
check("ألغاها المدير العام لهذا الحساب (5.12.141): تُحذف، والرابط يعمل مباشراً", not Cloud.copies and not Cloud.parts and lc.link_for(URL) == URL)
n0 = len(Cloud.log)
spin(1200, 10, False)
check("ولا يُرفع بعدها شيء", len(Cloud.log) == n0)
licensing.cloud_denied = _cd
check("وأعادها: تُرفع من جديد", spin(120) is not None and Cloud.copies)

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
mx, lc.MAX_PAGES = lc.MAX_PAGES, 60_000
b = lc.build(W3, None, 0)
lc.MAX_PAGES = mx
hd = json.loads(zlib.decompress(lc.unseal(b["make"][b["gen"]], W3["mk"], b["gen"])))
check(f"دفترٌ أكبر من الحدّ: تبقى أهمّ صفحاته ({len(hd['u'])}) ويُترك الباقي ({hd['cut']})", 0 < len(hd["u"]) and hd["cut"] > 0 and hd["u"][0][0] == "" and set(b["make"]) == b["names"], hd["u"][:2])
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
lc._S["noimg"] = 0.0
lc._save(dict(lc.state(), more=True))
lc.once(0)
lc.once(0)                                # والصور لحقتها
dlg = ModelsLinkDialog(None, {"username": "admin", "is_super": 1})
dlg.show()
end = time.time() + 8
while time.time() < end and not (dlg.url.text() and dlg.btn_perm.isEnabled()):
    app.processEvents()
    time.sleep(0.02)
check("تعرض رابط المدير نفسه لا يتغيّر، ورمزه المربّع", dlg.url.text() == f"https://fac.tail1.ts.net/m/{W3['token']}" and dlg.qr.pixmap() is not None and not dlg.qr.pixmap().isNull(), dlg.url.text())
check("وحال النسخة: وقتها وما تستهلكه من السحابة", dlg.cloud.isChecked() and all(x in dlg.cloud_state.text() for x in ("آخر نسخة", " صفحة و", " صورة", "تستهلك", "من 500 المجانية")) and dlg.cloud_bar.isVisible(), dlg.cloud_state.text())
check("وللمدير العام وحده: ما تستهلكه روابط الحسابات كلها", "كل الحسابات" in dlg.cloud_bar.toolTip(), dlg.cloud_bar.toolTip())
st0, n0 = lc.state(), len(Cloud.log)
lc._save(dict(st0, seen=1.0, at=1.0))
dlg.btn_now.click()
end = time.time() + 30
while time.time() < end and (lc._LOCK.locked() or lc._S["force"] or lc.state().get("seen") == 1.0):
    app.processEvents()
    time.sleep(0.02)
dlg._cloud_label()
check("و«انسخ الآن»: في الحال، ولا يُرفع ما لم يتغيّر", Cloud.log[n0:] == ["seen"] and time.time() - lc.state()["seen"] < 40 and dlg.btn_now.isEnabled(), (Cloud.log[n0:], lc._S))
end = time.time() + 2
while time.time() < end:
    app.processEvents()
    time.sleep(0.02)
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
