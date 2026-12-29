"""النسخة على جوال المدير بلا سحابة (5.11.5 · 5.11.7) — جانب جهاز المصنع.

    python3 tools/check_link_offline.py
    (والتجربة الكاملة في متصفح حقيقي: node tools/offline/e2e.cjs <مجلد>)

* `/ver`: بصمةٌ صغيرة تتغيّر مع كل حفظٍ في القاعدة — يسألها الجوال كل دقيقة.
* كل ردٍّ من الجهاز يحمل علامة `X-MW` (صفحة الوسيط والجهاز مطفأ لا تحملها).
* ما لا يُحفظ على الجوال أبداً: لوحةٌ قفلها المدير برمز · التسجيل · الرموز ·
  صفحة رمز الدخول.
* الرابط الموقوف أو المتغيّر: `X-MW-Gone` فيمسح الجوال نسخته.
* قائمة «حفظ كل شيء»: الرئيسية والصناديق وكشف كل حسابٍ له حركة وتحليل كل
  عميل — بلا المقفل.
"""
import datetime
import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="link_offline_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import main  # noqa: E402

for _l, f in main.prepare_steps():
    f()
from database.database import db  # noqa: E402
from models import inventory, invoices  # noqa: E402
from models.accounts import acc_id  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import manager_web as mweb  # noqa: E402
from services import models_web as mw  # noqa: E402
from services.accounting_engine import post_entry  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


D = datetime.date.today().isoformat()
with db() as c:
    A = add_entity(c, "عميل النسخة", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "9101", "model_no": "Q1", "gold": 10, "small_stones": 0,
         "big_stones": 0, "wage_per_gram": 5}], D, "t")
    wid = c.execute("SELECT id FROM work_orders WHERE work_order_no='9101'").fetchone()[0]
    invoices.create_sale(c, A, [{"work_order_id": wid}], D, "t", apply_vat=False)
    TOK = mw.ensure_token(c)
    mw.set_enabled(c, True)
    ACC = c.execute("SELECT account_id FROM entities WHERE id=?", (A,)).fetchone()[0]
BASE = f"/{mw.PREFIX}/{TOK}"


def get(path, query=None):
    parts = [TOK] + [p for p in path.split("/") if p]
    r = mw.handle("GET", parts, query or {}, {}, None)
    b = r["body"]
    return r, (b.decode("utf-8", "replace") if isinstance(b, bytes) else b)


print("── 1) بصمة البيانات")
r, b = get("ver")
v1 = json.loads(b)["v"]
check("/ver تردّ بصمةً صغيرة بلا تخزين", r["code"] == 200
      and len(v1.split(".")[0]) == 16 and v1.endswith(".main")
      and r["headers"].get("Cache-Control") == "no-store", b)
r, _ = get("ver")
check("ولا تتغيّر بلا حفظ (قراءة الصفحات لا تغيّرها)",
      json.loads(get("ver")[1])["v"] == v1 and get("stmt", {"acc": str(ACC)})
      and json.loads(get("ver")[1])["v"] == v1)
with db() as c:
    post_entry(c, D, "قيد", [{"account_id": ACC, "cash_debit": 5},
                             {"account_id": acc_id(c, "1400"), "cash_credit": 5}],
               username="t")
check("وتتغيّر مع كل حفظ", json.loads(get("ver")[1])["v"] != v1)
r, h = get("")
check("والصفحة تحمل بصمتها وسكربت التحديث وعامل الخدمة",
      'data-ver="' in h and "'?w='+encodeURIComponent(cur)" in h and "serviceWorker.register" in h
      and 'data-live="1"' in h)

print("── 2) علامة الجهاز وما لا يُحفظ")
check("كل ردٍّ من الجهاز يحمل X-MW", all(get(p, q)[0]["headers"].get("X-MW") == "1"
      for p, q in (("", {}), ("boxes", {}), ("ver", {}), ("stmt", {"acc": str(ACC)}))))
r, _ = get("stmt", {"acc": str(ACC)})
check("الكشف يُحفظ على الجوال", r["headers"].get("X-MW-Offline") != "no")
r, _ = get("ops")
check("صفحة التسجيل تُحفظ (يُسجَّل منها والجهاز مطفأ — 5.11.8)",
      r["headers"].get("X-MW-Offline") != "no")
r, _ = get("ops/unlock")
check("وصفحة فتحها برمزها لا تُحفظ", r["headers"].get("X-MW-Offline") == "no")
r, _ = get("sec")
check("ولا صفحة الرموز", r["headers"].get("X-MW-Offline") == "no")
with db() as c:
    mweb.set_ops_pin(c, "4321") if hasattr(mweb, "set_ops_pin") else None
    if hasattr(mweb, "set_locked_panels"):
        mweb.set_locked_panels(c, ["boxes"])
    else:
        mweb._set(c, mweb.K_LOCKED, json.dumps(["boxes"]))
with db(readonly=True) as c:
    locked = mweb.panel_locked(c, "boxes")
r, h = get("boxes")
check("لوحةٌ قفلها المدير برمز لا تُحفظ على الجوال",
      locked and r["headers"].get("X-MW-Offline") == "no", (locked, r["headers"].get("X-MW-Offline")))
with db(readonly=True) as c:
    pages = mweb.offline_list(c, BASE)
urls = [p["u"] for p in pages]
check("ولا تُدرج في «حفظ كل شيء»", not any("/boxes" in u for u in urls), urls[:6])
check("و«حفظ كل شيء» فيه الرئيسية والدليل وكشف الحساب وتحليل العميل",
      BASE in urls and any("tab=guide" in u for u in urls)
      and any(u.endswith(f"/stmt?acc={ACC}") for u in urls)
      and any(u.endswith(f"/analytics?c={A}") for u in urls), urls)
with db() as c:
    mw.set_pin(c, "2468") if hasattr(mw, "set_pin") else mw._set(
        c, mw.K_PIN, mw._hash_pin("2468"))
r, h = get("")
check("صفحة رمز الدخول لا تُحفظ (فلا تغطّي نسخةً محفوظة)",
      r["headers"].get("X-MW-Offline") == "no" and ("رمز" in h), r["headers"])

print("── 2ب) بصمة كل صفحة — لا يُنزَّل إلا ما تغيّر")
with db() as c:
    mweb._set(c, mweb.K_LOCKED, json.dumps([]))
    mw._set(c, mw.K_PIN, "")                 # بلا رمز دخولٍ للرابط هنا
    B2 = add_entity(c, "عميل آخر", "customer", username="t")
    ACC2 = c.execute("SELECT account_id FROM entities WHERE id=?", (B2,)).fetchone()[0]
    post_entry(c, D, "قيد", [{"account_id": ACC2, "cash_debit": 3},
                             {"account_id": acc_id(c, "1400"), "cash_credit": 3}],
               username="t")
with db(readonly=True) as c:
    p1 = {p["u"]: p for p in mweb.offline_list(c, BASE)}
with db() as c:
    post_entry(c, D, "قيد", [{"account_id": ACC, "cash_debit": 9},
                             {"account_id": acc_id(c, "1400"), "cash_credit": 9}],
               username="t")
with db(readonly=True) as c:
    p2 = {p["u"]: p for p in mweb.offline_list(c, BASE)}
s1, s2 = f"{BASE}/stmt?acc={ACC}", f"{BASE}/stmt?acc={ACC2}"
check("كشف الحساب الذي تحرّك تتغيّر بصمته (وإلا فتحديثُ أمانٍ يومي فقط)",
      p1[s1]["f"] != p2[s1]["f"] and p2[s1]["r"] == 86400)
check("وكشف حسابٍ لم يتحرّك تبقى بصمته (فلا يُعاد تنزيله)", p1[s2]["f"] == p2[s2]["f"])
check("واللوحات المجمّعة بحدٍّ أدنى بين تحديثين (رفقاً بباقة الجوال)",
      p2[BASE]["r"] >= 10 and all(p["r"] >= 10 for u, p in p2.items()
                                   if "/stmt?acc=" not in u and "/analytics?c=" not in u
                                   and not p.get("img")))
r, b = get("offline/list")
j = json.loads(b)
check("/offline/list: البصمة العامة وكل صفحةٍ ببصمتها", j.get("v") and j.get("pages")
      and all({"u", "f", "r"} <= set(p) for p in j["pages"]))
r, h = get("")
check("الرابط نظيف: لا لوحة نسخةٍ ولا أزرار ولا شرح",
      "mwoffp" not in h and "mwsave" not in h and "حفظ كل شيء" not in h
      and "النسخة على جوالي" not in h)

print("── 2ج) كل شيءٍ يُحفظ (5.11.7)")
with db(readonly=True) as c:
    allp = mweb.offline_list(c, BASE)
urls = [p["u"] for p in allp]
check("حركة كل طقمٍ برقمه ببصمته", any(u.endswith("/sets?by=no&q=9101") for u in urls)
      and all(p["f"] for p in allp if "/sets?by=no" in p["u"]), urls)
check("وكل عرضٍ للدليل (والفرز على الجوال نفسه)", sum("tab=guide&view=" in u for u in urls) == 3)
check("وفهرس البحث", any(u.endswith("/offline/index") for u in urls))
r, b = get("offline/index")
ix = json.loads(b)
check("فهرس البحث: الحسابات والجهات والموديلات بصيغة البحث نفسها",
      ix["acc"] and ix["party"] and "Q1" in ix["models"]
      and {"id", "code", "name", "label", "sub", "group"} <= set(ix["acc"][0])
      and {"id", "label", "acc", "type", "sub"} <= set(ix["party"][0]))
r, h = get("stmt", {"acc": str(ACC)})
check("سطر الكشف يحمل تاريخه ورصيده قبله وبعده (لعرض أي فترةٍ والجهاز مطفأ)",
      'data-d="' in h and 'data-b="' in h and 'data-per="all"' in h
      and "getElementById('mwoff')" in h)
with db() as c:
    post_entry(c, D, "قيد", [{"account_id": ACC, "cash_debit": 1},
                             {"account_id": acc_id(c, "1400"), "cash_credit": 1}],
               username="t")
with db(readonly=True) as c:
    p3 = {p["u"]: p for p in mweb.offline_list(c, BASE)}
check("وقيدٌ لا يمسّ الطقم لا يغيّر بصمته", p3[f"{BASE}/sets?by=no&q=9101"]["f"]
      == {p["u"]: p for p in allp}[f"{BASE}/sets?by=no&q=9101"]["f"])

print("── 2د) التسجيل والجهاز مطفأ (5.11.8)")
with db(readonly=True) as c:
    urls = [p["u"] for p in mweb.offline_list(c, BASE)]
check("صفحات التسجيل وبيانات الأطقم وتعديل آخر المستندات في «حفظ كل شيء»",
      f"{BASE}/ops/sale" in urls and f"{BASE}/ops/receipt" in urls
      and f"{BASE}/offline/wo" in urls and any("/ops/sale?edit=" in u for u in urls), urls[-8:])
r, b = get("offline/wo")
wo = json.loads(b)
check("بيانات كل طقمٍ للبيع والمرتجع كما يردّها الجهاز",
      "9101" in wo["wo"] and len(wo["wo"]["9101"]) == 2
      and wo["wo"]["9101"][1].get("ok") and wo["wo"]["9101"][1] == mweb.wo_info(
          db(readonly=True).__enter__(), "9101", "sale_return"))
with db(readonly=True) as c:
    pid = c.execute("SELECT id FROM entities WHERE name='عميل النسخة'").fetchone()[0]
body = {"nonce": "chk-offline-1", "party": pid, "box": "1400", "date": D,
        "rows": [{"kind": "cash", "amount": 444}]}
r1 = mweb.post_op("receipt", dict(body))
mweb._nonces.clear()                    # = أُعيد تشغيل جهاز المصنع
r2 = mweb.post_op("receipt", dict(body))
with db(readonly=True) as c:
    n = c.execute("SELECT COUNT(*) FROM vouchers WHERE is_deleted=0 AND"
                  " cash_amount=444").fetchone()[0]
check("العملية نفسها تُرسل مرتين (ولو بعد إعادة تشغيل الجهاز): تُرحَّل مرةً واحدة",
      r1.get("ok") and r2.get("again") and n == 1, (r1, r2, n))
with db(readonly=True) as c:
    m0 = c.execute("SELECT COUNT(*) FROM web_nonces").fetchone()[0]
bad = mweb.post_op("receipt", {"nonce": "chk-offline-2", "party": pid, "box": "1400",
                               "date": D, "rows": []})
with db(readonly=True) as c:
    m1 = c.execute("SELECT COUNT(*) FROM web_nonces").fetchone()[0]
check("وما رُفض لا يُحفظ رقمه (يُصحَّح ويُعاد)", not bad.get("ok") and m1 == m0)

print("── 2هـ) الجهاز على شاشة الدخول لا «يُلغي» الرابط (5.11.10)")
with db() as c:
    keep_tok = mw._get(c, mw.K_TOKEN)
    mw._set(c, mw.K_TOKEN, "")          # = قاعدةٌ ليس فيها الرابط (قبل معرفة المصنع)
r = mw.handle("GET", [TOK], {}, {}, None)
with db() as c:
    mw._set(c, mw.K_TOKEN, keep_tok)
check("قاعدةٌ بلا رابط: ردٌّ «انتظر» بلا علامة الجهاز ولا «أُلغي» — فلا يُمسح المحفوظ",
      r["code"] == 503 and "X-MW-Gone" not in r["headers"] and "X-MW" not in r["headers"], r["headers"])
import threading as _th  # noqa: E402
from services import tenant_db  # noqa: E402
import config as _cfg  # noqa: E402
tenant_db.set_active_tenant("tLINK")
tenant_db.clear_active_tenant()
seen = {}


def _t():
    t = tenant_db.link_tenant()
    tenant_db.pin_thread_tenant(t)
    seen["p"] = str(_cfg.DB_PATH)
    tenant_db.unpin_thread_tenant()
    seen["after"] = str(_cfg.DB_PATH)


th = _th.Thread(target=_t)
th.start()
th.join()
check("ولم يدخل أحدٌ بعد: خيط الرابط يقرأ قاعدة آخر مصنعٍ دخل على الجهاز",
      tenant_db.link_tenant() == "tLINK" and "tLINK" in seen["p"] and "tLINK" not in seen["after"]
      and "tLINK" not in str(_cfg.DB_PATH), seen)
import pathlib as _pl  # noqa: E402
_pl.Path(str(_cfg.BASE_DIR), tenant_db.LINK_TENANT_FILE).unlink()
ps = (ROOT / "services" / "photo_server.py").read_text(encoding="utf-8")
check("وخادم الرابط يفعل ذلك لكل طلب", "tenant_db.pin_thread_tenant(t)" in ps)

print("── 3) الرابط الموقوف")
r = mw.handle("GET", ["wrong-token"], {}, {}, None)
check("رمزٌ خاطئ أو رابطٌ موقوف: X-MW-Gone فيمسح الجوال نسخته",
      r["code"] == 404 and r["headers"].get("X-MW-Gone") == "1")

print("── 4) عامل الخدمة")
r = mw.handle("GET", [TOK, "sw.js"], {}, {}, None)
sw = r["body"] if isinstance(r["body"], str) else r["body"].decode()
check("يحفظ الصفحات ويعرض المحفوظ بلا شريطٍ ولا شرح («● آخر تحديث»)",
      "caches.open(P)" in sw and "mwoff" in sw and "● آخر تحديث" in sw
      and "آخر نسخةٍ محفوظة" not in sw
      and "X-MW-Offline" in sw and "X-MW-Gone" in sw)
check("وصفحةٌ لم تُحفظ: أقرب محفوظ (الصفحة نفسها ثم الرئيسية)", "near(u)" in sw)
check("التسجيل والجهاز مطفأ: رسالةٌ قصيرة (503)", "503" in sw and "الجهاز الرئيسي مغلق" in sw)
check("«خروج» يمسح النسخة", "logout" in sw and "wipe()" in sw)
check("التحويل بعد رمز الدخول يُقبل من الجهاز (لا «غير متصل»)", "opaqueredirect" in sw)
check("الاتصال البطيء: المحفوظ بعد ثانيتين والجديد يُحفظ في الخلفية", "function slow(" in sw and "},2000);" in sw)
check("لا صفحة فارغة: أي صفحةٍ محفوظة، وإلا صفحةٌ تتصل وحدها",
      "function anyPage(" in sw and "function wait(" in sw and "location.reload()" in sw)
check("والرئيسية تُحفظ عند التثبيت", "addEventListener('install'" in sw and "keep(home,res)" in sw)
check("البحث والجهاز مطفأ: من الفهرس المحفوظ بقواعد البحث نفسها",
      "function cu(" in sw and "cu('index')" in sw
      and "function look(" in sw and "nz(" in sw)
check("الصفحة المضغوطة تُحفظ صحيحة (بلا رأس الضغط)", "delete('Content-Encoding')" in sw)
check("التسجيل والجهاز مطفأ: يُحفظ على الجوال بترتيبه ويُرسل وحده برقمه الفريد",
      "indexedDB.open('mw-out'" in sw and "function flush(" in sw
      and "X-MW-Replay" in sw and "function queue(" in sw)

check("الرابط مغلق: يُرسل المحفوظ وحده حين يعود الاتصال، ويحدّث النسخة في الخلفية",
      "addEventListener('sync'" in sw and "register('mw-out')" in sw
      and "addEventListener('periodicsync'" in sw and "function bgSync(" in sw)
check("امتلأت مساحة الجوال: تُخلى المستندات وتُحفظ الصفحة — والصور لا تُمسّ",
      "trim().then(function(){return put(P,url,mk);})" in sw
      and sw.count("caches.delete(I)") == 1 and "function wipe(){WG++;return Promise.all([caches.delete(P),caches.delete(I),caches.delete(CN)])" in sw)
check("الخروج يوقف أي حفظٍ جارٍ في الخلفية (لا يعود شيءٌ إلى الجوال بعده)",
      "var WG=0;" in sw and "g0=WG" in sw and "if(WG!==g0||qi>=q.length" in sw)
check("صورة الدليل بإعادة المحاولة («r=») تُعرض من المحفوظة، وإلا أي نسخةٍ منها",
      "key.searchParams.delete('r')" in sw and "function anyVer(" in sw)
check("كل صفحةٍ محفوظة تحمل بصمتها فلا تُنزَّل ثانيةً",
      "h.set('X-MW-F',f)" in sw and "h.set('X-MW-V',v)" in sw)

print("── 5) لا يتوقف أبداً (5.11.12)")
lj = mweb.LIVE_JS
check("يُطلب من المتصفح ألا يمسح النسخة حين تضيق مساحته",
      "navigator.storage.persist()" in lj)
check("التحديث في الخلفية والرابط مغلق (الرابط المثبّت)",
      "periodicSync.register('mw-pages'" in lj)
check("سؤالٌ معلّق عند الجهاز (يصل الجديد خلال ثانية)، ويُعاد فور عودة الشبكة أو الرجوع للصفحة",
      "'?w='+encodeURIComponent(cur)" in lj and "'online'" in lj and "pageshow" in lj and "visibilitychange" in lj)
check("الحفظ كله في عامل الخدمة (لا ينقطع بالتنقّل) ولا يُعاد ما هو محدَّث",
      "sw({t:'bg',v:v})" in lj and "يحفظ... " in lj and "mw_sync_map" not in lj
      and "if(v&&SY.ok&&SY.v===v&&Date.now()<SY.due)" in sw)
check("الدخول برمز الرابط يدوم سنة (يبطل وحده إن تغيّر الرمز أو الرابط)",
      mw.COOKIE_DAYS >= 365)
calls = []
_orig = mweb.offline_list


def _count(conn, base, *a, **k):
    calls.append(1)
    return _orig(conn, base, *a, **k)


mweb.offline_list = _count
try:
    _r1, b1 = get("offline/list")
    _r2, b2 = get("offline/list")
    n_same = len(calls)
    with db() as c:
        post_entry(c, D, "تجربة الذاكرة", [
            {"account_id": ACC, "cash_debit": 5},
            {"account_id": acc_id(c, "1400"), "cash_credit": 5}], username="t")
    _r3, b3 = get("offline/list")
finally:
    mweb.offline_list = _orig
check("قائمة النسخة تُحسب مرةً لكل بصمة بيانات (جوالان معاً لا يثقلان الجهاز)",
      n_same <= 1 and b1 == b2, n_same)
check("وتُحسب من جديد فور تغيّر البيانات",
      len(calls) == n_same + 1 and json.loads(b3)["v"] != json.loads(b1)["v"],
      len(calls))

print("── 6) مباشرٌ كالجهاز الرئيسي (5.11.13)")
import threading as _th  # noqa: E402
import time as _tm  # noqa: E402
v_now = json.loads(get("ver")[1])["v"]
t0 = _tm.monotonic()
_r, b_old = get("ver", {"w": "قديمة"})
check("بصمةٌ قديمة: الردّ فوراً بالجديدة", json.loads(b_old)["v"] == v_now
      and _tm.monotonic() - t0 < 1.5)
box = {}


def _wait():
    box["b"] = get("ver", {"w": v_now})[1]
    box["t"] = _tm.monotonic()


th = _th.Thread(target=_wait)
th.start()
_tm.sleep(1.2)
check("لا جديد: السؤال يبقى معلّقاً عند الجهاز", th.is_alive())
t_post = _tm.monotonic()
with db() as c:
    post_entry(c, D, "دفعٌ فوري", [
        {"account_id": ACC, "cash_debit": 7},
        {"account_id": acc_id(c, "1400"), "cash_credit": 7}], username="t")
th.join(10)
check("حُفظ شيءٌ في المصنع: يصل الجوالَ خلال ثانية", "b" in box
      and json.loads(box["b"])["v"] != v_now and box["t"] - t_post < 1.5,
      round(box.get("t", 0) - t_post, 2))
r, h = get("")
check("كل صفحةٍ تحمل بصمة البيانات التي رُسمت عليها (X-MW-V)",
      r["headers"].get("X-MW-V") == json.loads(get("ver")[1])["v"])
with db(readonly=True) as c:
    L = mweb.offline_list(c, BASE)
# 5.12.90: ورقة أعمار الموديلات تقريرٌ لا مستند — بصمته بيانات المصنع كلها
_REP = "/doc/stock_aging/"
docs = [p["u"] for p in L if "/doc/" in p["u"] and _REP not in p["u"]
        and "/doc/model_profit/" not in p["u"]]
check("مستندات آخر العمليات (فاتورة · سند · قيد) تُحفظ على الجوال",
      len(docs) >= 2 and any("/doc/invoices/" in u for u in docs)
      and all(p["f"] for p in L if p["u"] in docs), len(docs))
check("ولوحة «أعمار وربحية الموديل» بقسميها وورقتها تُحفظ كذلك (5.12.90)",
      {BASE + "/ages", BASE + "/ages?s=profit", BASE + _REP + "0",
       BASE + "/doc/model_profit/0"}
      <= {p["u"] for p in L if not p["f"] and p["r"] >= 600})
with db(readonly=True) as c:
    check("وتُعلَّم صالحةً للحفظ (إلا تقارير التحليل خلف قفلها)",
          mweb.offline_ok(c, ["doc", "invoices", "1"])
          and not mweb.offline_ok(c, ["doc", "customer_analytics", "1"]))
want = [p["u"] for p in L if not p.get("img")][:12] + docs[:3]
from urllib.parse import parse_qs as _pq, urlsplit as _us  # noqa: E402
for _try in range(3):
    # الصفحة تحمل وقت عرضها بالدقيقة: فإن انقلبت الدقيقة بين الرسمتين
    # أُعيدت المقارنة — لا يُحسب ذلك اختلافاً بينهما
    minute = _tm.strftime("%H:%M")
    r = mw.handle("POST", [TOK, "offline", "pack"], {}, {},
                  json.dumps({"u": want}).encode())
    pk = json.loads(r["body"])
    same = 0
    for it in pk["p"]:
        sp = _us(it["u"])
        rr = mw.handle("GET", [x for x in sp.path.split("/") if x][1:],
                       {k: x[-1] for k, x in _pq(sp.query).items()}, {}, None)
        bb = rr["body"].decode() if isinstance(rr["body"], bytes) \
            else rr["body"]
        same += int(it.get("s") == rr["code"] and it.get("b") == bb)
    if _tm.strftime("%H:%M") == minute:
        break
check("حزمة صفحات في طلبٍ واحد: كل صفحةٍ كما يردّها الرابط وحدها تماماً",
      len(pk["p"]) == len(want) and same == len(want), (len(pk["p"]), same))
r = mw.handle("POST", [TOK, "offline", "pack"], {}, {},
              json.dumps({"u": ["/x/y", f"/{mw.PREFIX}/{TOK}/offline/pack"]}).encode())
check("ولا تُطلب بها إلا صفحات الرابط نفسه",
      [x["s"] for x in json.loads(r["body"])["p"]] == [404, 404])
check("الصور بإصدارها تُعرض من الجوال فوراً، والكاملة بلا جهاز: المصغّرة",
      "if(hit&&fixed)return hit;" in sw and "searchParams.delete('full')" in sw)
check("الصفحة المحفوظة الحاليّة تُعرض فوراً بلا انتظار الجهاز",
      "hh.set('X-MW-From','cache')" in sw)

check("ما حُفظ من سنةٍ أخرى يُجدَّد فوراً، وما لا وجود له في هذه يُزال (5.12.95)",
      "||yr(v)!==yr(j.v))q.push" in sw and "return prune(cs[0],L,j.v)" in sw)

print("── 7) متصلٌ مهما حدث (5.11.22)")
import config as _cfg  # noqa: E402
from services import tenant_db as _td  # noqa: E402
v_a = mw.data_version()
_old_ver = _cfg.APP_VERSION
_cfg.APP_VERSION = _old_ver + ".test"
v_b = mw.data_version()
with db(readonly=True) as c:
    f_b = [p["f"] for p in mweb.offline_list(c, BASE) if "/stmt?acc=" in p["u"]][:1]
_cfg.APP_VERSION = _old_ver
check("تحديث البرنامج يجدّد بصمة البيانات (فتتجدّد الصفحات المفتوحة)", v_a != v_b,
      (v_a, v_b))
# 5.12.122: قبل «|» شكل الصفحة (إصدار البرنامج) وبعدها ما فيها: كشفٌ لم يتحرّك
# يصل بشكله الجديد بعد التحديث، **بعد** ما تغيّرت أرقامه وبلا أن يُحسب في النسبة
with db(readonly=True) as c:
    f_a = [p["f"] for p in mweb.offline_list(c, BASE)
           if "/stmt?acc=" in p["u"]][:1]
_sw0 = mw.handle("GET", [TOK, "sw.js"], {}, {}, None)["body"]
check("تحديث البرنامج يُجدّد شكل كل صفحةٍ على الجوال — وما فيها كما هو",
      f_b and f_b[0].startswith(_old_ver + ".test.") and f_a != f_b
      and f_a[0].split("|")[1] == f_b[0].split("|")[1], (f_a, f_b))
check("ويأتي ذلك بعد ما تغيّرت أرقامه، ولا تعود النسبة من أولها",
      "tail(f)===tail(ef)" in _sw0 and "k:lo?k+1000000:k" in _sw0
      and "q.filter(function(x){return !x.lo;})" in _sw0
      and "if(it&&it.lo)return;" in _sw0)
swb = mw.handle("GET", [TOK, "sw.js"], {}, {}, None)["body"]
swb = swb if isinstance(swb, str) else swb.decode()
check("نصّ العامل يحمل إصدار البرنامج (يُثبَّت الجديد على الجوال وحده)",
      swb.rstrip().endswith(f"jadeite {_cfg.APP_VERSION}")
      and "postMessage({mw:'sw-new',v:" in swb and "var SWV='" in swb)
check("صفحة الانتظار تقول السبب وتُصلح نفسها (تُزيل العامل العالق وتفتح مباشرةً)",
      "X-MW-Wait" in swb and "unregister()" in swb and "فتح مباشرةً من الجهاز" in swb)
# الرابط يجد مصنعه بنفسه: الرمز ليس في القاعدة المفتوحة بل في قاعدة مصنعٍ آخر
src_db = pathlib.Path(str(_cfg.DB_PATH))
tdir = pathlib.Path(str(_cfg.BASE_DIR)) / "data" / "tenants" / "factoryB"
tdir.mkdir(parents=True, exist_ok=True)
import sqlite3 as _sq  # noqa: E402
_s, _d = _sq.connect(str(src_db)), _sq.connect(str(tdir / _td.LEGACY_NAME))
_s.backup(_d)                           # نسخةٌ متّسقة ولو كانت القاعدة مفتوحة
_d.close()
_s.close()
with db() as c:
    c.execute("UPDATE app_settings SET value=? WHERE key=?", ("other-token-xyz", mw.K_TOKEN))
mw._LOCATED.clear()
r_loc = mw.handle("GET", [TOK, "ver"], {}, {}, None)
loc_ok = r_loc["code"] == 200 and r_loc["headers"].get("X-MW") == "1" \
    and not r_loc["headers"].get("X-MW-Gone")
check("الرمز ليس في القاعدة المفتوحة: يجد الرابط مصنعه في قواعد الجهاز ويعمل عليها",
      loc_ok and mw._locate_tenant(TOK) == "factoryB", (r_loc["code"], r_loc["headers"]))
_td.unpin_thread_tenant()
_td.unpin_thread_year()
with db() as c:
    c.execute("UPDATE app_settings SET value=? WHERE key=?", (TOK, mw.K_TOKEN))
r_bad = mw.handle("GET", ["no-such-token-123"], {}, {}, None)
check("ورمزٌ لا يوجد في أي قاعدة: «أُوقف» كما كان (لا يُفتح شيء)",
      r_bad["code"] == 404 and r_bad["headers"].get("X-MW-Gone") == "1")

print("── 8) تحديث الجهاز يصل الجوال فوراً (5.12.2)")
r_ver = mw.handle("GET", [TOK, "ver"], {}, {}, None)
try:
    jv = json.loads(r_ver["body"])
except Exception:                                    # noqa: BLE001
    jv = {}
check("«هل تغيّر شيء؟» يحمل إصدار البرنامج على الجهاز",
      jv.get("a") == _cfg.APP_VERSION, jv)
r_home = mw.handle("GET", [TOK], {}, {}, None)
hb = r_home["body"] if isinstance(r_home["body"], str) else \
    r_home["body"].decode("utf-8", "replace")
check("وكل صفحةٍ تعرف الإصدار الذي بُنيت به (data-app)",
      f'data-app="{_cfg.APP_VERSION}"' in hb)
from services import manager_web as _mweb  # noqa: E402
check("إصدارٌ أحدث على الجهاز ⇒ الجوال يثبّت العامل الجديد ويتجدّد وحده",
      "newApp(j.a)" in _mweb.LIVE_JS and "r.update()" in _mweb.LIVE_JS
      and "pend=true;tryReload()" in _mweb.LIVE_JS)
check("وصفحة الانتظار تعيد المحاولة كل 3 ثوانٍ وعند عودة الإنترنت",
      "setInterval(t,3000)" in swb and 'addEventListener("online",t)' in swb)

print("── 9) التسجيل والجهاز مطفأ ولو كانت اللوحات مقفلة (5.12.4)")
import time as _time  # noqa: E402
from services import tax_web as _tw  # noqa: E402
with db() as c:
    _mweb.set_ops_pin(c, "4321")          # رمز اللوحات ⇒ «التسجيل» و«الضريبية» مقفلتان
    _mweb._set(c, _mweb.K_LOCKED, json.dumps(["ops", "tax"]))
    _mweb.set_ops_enabled(c, True)
    SECRET = mw._get(c, mw.K_SECRET)
CSRF = mw._csrf(TOK, SECRET)


def hget(path, query=None, cookie=""):
    parts = [TOK] + [p for p in path.split("/") if p]
    r = mw.handle("GET", parts, query or {}, {"Cookie": cookie} if cookie
                  else {}, None)
    b = r["body"]
    return r, (b.decode("utf-8", "replace") if isinstance(b, bytes) else b)


r0, b0 = hget("ops/receipt")
check("جوالٌ لم يُدخل الرمز: «هذه اللوحة مقفلة» ولا يُحفظ منها شيء",
      "يرجى إدخال الرمز" in b0 and r0["headers"].get("X-MW-Offline") == "no"
      and not r0["headers"].get("X-MW-Lock"), r0["headers"])
form = f"csrf={CSRF}&pin=4321&next={BASE}/ops"
ru = mw.handle("POST", [TOK, "ops", "unlock"], {}, {}, form.encode())
ck = str(ru["headers"].get("Set-Cookie") or "")
val = ck.split(";", 1)[0].split("=", 1)[-1]
check("إدخال الرمز ⇒ ملف فتحٍ يحمل وقته (يُعرف متى ينتهي)",
      ru["code"] == 303 and "." in val and val.split(".")[0].isdigit(), ck)
COOK = f"{_mweb.OPS_COOKIE}={val}"
r1, b1 = hget("ops/receipt", cookie=COOK)
until = int(r1["headers"].get("X-MW-Until") or 0)
check("والجوال المفتوح: اللوحة تُحفظ عليه ومعها متى ينتهي فتحها (12 ساعة)",
      "يرجى إدخال الرمز" not in b1 and r1["headers"].get("X-MW-Lock") == "ops"
      and r1["headers"].get("X-MW-Offline") != "no"
      and abs(until / 1000 - (_time.time() + 12 * 3600)) < 120, r1["headers"])
r2, b2 = hget("taxp", {"tab": "cash"}, cookie=COOK)
check("والمشتريات النقدية الضريبية كذلك (تُحفظ وتُفتح والجهاز مطفأ)",
      r2["headers"].get("X-MW-Lock") == "tax" and 'id="post"' in b2,
      r2["headers"])
r3, _b3 = hget("taxs", {"tab": "reg"})
check("وسجلّ المبيعات الضريبية مفتوحٌ يُحفظ بلا رمز", r3["code"] == 200
      and r3["headers"].get("X-MW-Offline") != "no"
      and not r3["headers"].get("X-MW-Lock"), r3["headers"])
_rl0, bl0 = hget("offline/list")
_rl1, bl1 = hget("offline/list", cookie=COOK)
u0 = [x["u"] for x in json.loads(bl0)["pages"]]
u1 = [x["u"] for x in json.loads(bl1)["pages"]]
need = [BASE + "/ops", BASE + "/ops/receipt", BASE + "/taxs?tab=inv",
        BASE + "/taxs?tab=ret", BASE + "/taxp?tab=inv", BASE + "/taxp?tab=cash",
        BASE + "/offline/tax", BASE + "/offline/wo"]
check("قائمة الحفظ لجوالٍ مفتوح: لوحة التسجيل والضريبية وبياناتها",
      all(n in u1 for n in need), [n for n in need if n not in u1])
check("ولجوالٍ لم يُدخل الرمز: السجلّان وحدهما (لا نماذج مقفلة)",
      not any(n in u0 for n in need[:6]) and BASE + "/taxs?tab=reg" in u0
      and BASE + "/taxp?tab=reg" in u0)
_rt0, bt0 = hget("offline/tax")
_rt1, bt1 = hget("offline/tax", cookie=COOK)
jt = json.loads(bt1)
check("بيانات النماذج الضريبية: للجوال المفتوح وحده",
      json.loads(bt0) == {} and jt.get("party") and "bal" in jt
      and "sret" in jt and "pret" in jt, list(jt)[:5])
check("والحسابات برقمها الضريبي (للفاتورة الضريبية) كما يردّها الجهاز",
      all({"id", "label", "sub", "vat", "std"} <= set(x) for x in jt["party"]))
old_ts = int(_time.time()) - 13 * 3600
with db(readonly=True) as c:
    hh = mw._get(c, _mweb.K_OPS_PIN)
    stale_v = _mweb._ops_cookie_value(CSRF, hh, old_ts)
    legacy_v = _mweb._ops_cookie_value(CSRF, hh)
    exp_ok = _mweb.ops_unlocked(c, {"Cookie": f"{_mweb.OPS_COOKIE}={stale_v}"},
                                CSRF)
    leg_ok = _mweb.ops_unlocked(c, {"Cookie": f"{_mweb.OPS_COOKIE}={legacy_v}"},
                                CSRF)
check("فتحٌ مضى عليه أكثر من 12 ساعة: مقفلٌ من جديد (يتحقّق الجهاز نفسه)",
      not exp_ok)
check("وملف الفتح القديم (قبل التحديث) يبقى يعمل", leg_ok)
# عمليةٌ ضريبية من الجوال تُرسل مرتين (انقطع الرد) ⇒ تُرحَّل مرةً واحدة
with db(readonly=True) as c:
    sup = c.execute("SELECT id FROM entities WHERE entity_type='customer'"
                    " AND is_deleted=0 LIMIT 1").fetchone()[0]
    nj0 = c.execute("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0"
                    ).fetchone()[0]
pay = {"csrf": CSRF, "nonce": "offline-tax-123456", "op": "buy", "party": sup,
       "supinv": "S-1", "date": str(__import__("datetime").date.today()),
       "itype": "standard", "pay": "credit", "kind": "expense",
       "treat": "unregistered", "life": 0, "notes": "قرطاسية من الجوال",
       "lines": [{"acc": "5500", "qty": 1, "price": 100, "disc": 0}]}
hdr = {"Cookie": COOK, "X-MW-Replay": "1"}
pa = mw.handle("POST", [TOK, "tax", "post", "cash_pur"], {}, hdr,
               json.dumps(pay).encode())
pb = mw.handle("POST", [TOK, "tax", "post", "cash_pur"], {}, hdr,
               json.dumps(pay).encode())
ja, jb = json.loads(pa["body"]), json.loads(pb["body"])
with db(readonly=True) as c:
    nj1 = c.execute("SELECT COUNT(*) FROM journal_entries WHERE is_deleted=0"
                    ).fetchone()[0]
check("مشتريات نقدية أُرسلت مرتين ⇒ تُرحَّل مرةً واحدة (الرقم الفريد)",
      ja.get("ok") and jb.get("ok") and jb.get("again") and nj1 == nj0 + 1,
      (ja, jb, nj0, nj1))
pc_ = mw.handle("POST", [TOK, "tax", "post", "cash_pur"], {}, {},
                json.dumps(dict(pay, nonce="offline-tax-999999")).encode())
check("ووصلت بعد انتهاء فتح اللوحة ⇒ تنتظر الرمز (لا تُرحَّل ولا تُرفض)",
      json.loads(pc_["body"]).get("locked") is True)
swj = mw._SW_JS
check("الجوال يحفظ تسجيل الضريبية حين الجهاز مطفأ ويرسله وحده",
      "\\/tax\\/post\\/[a-z_]+$" in swj and "cash_pur:'مشتريات نقدية'" in swj)
check("والبحث والمرتجع والأرصدة في النماذج الضريبية من نسخة الجوال",
      "taxLook(" in swj and "/offline/tax" in swj)
check("ولوحةٌ انتهى فتحها على الجوال ⇒ «هذه اللوحة مقفلة، يرجى إدخال الرمز»",
      "function expired(" in swj and "هذه اللوحة مقفلة، يرجى إدخال الرمز" in swj
      and "if(expired(hit))hit=null" in swj)
check("والرقم التجميعي (0010) لا يُحجز على الجوال (يُباع مراراً)",
      "(ix.bulk||[]).indexOf(no)<0" in swj)
check("وصفحةٌ محفوظة فُتحت في يومٍ لاحق: تاريخها اليوم لا يوم حفظها",
      "data-today" in _mweb.LIVE_JS and "i.value===t0" in _mweb.LIVE_JS)

print("── 10) حفظٌ يكتمل: صفحاتٌ خفيفة وتقدّمٌ يصل 100% (5.12.5)")
with db(readonly=True) as c:
    rows_doc = [p for p in mweb.offline_list(c, BASE, True) if "/doc/" in p["u"]]
    font_items = [p for p in mweb.offline_list(c, BASE, True) if "/font/" in p["u"]]
if rows_doc:
    from urllib.parse import parse_qsl, urlsplit  # noqa: E402
    sp = urlsplit(rows_doc[0]["u"])
    rd = mw.handle("GET", [p for p in sp.path.split("/") if p][1:],
                   dict(parse_qsl(sp.query)), {}, None)
    bd = rd["body"] if isinstance(rd["body"], str) else rd["body"].decode()
    check("المستند المحفوظ خفيف: الخطّ برابطٍ لا مضمَّنٌ فيه (كان ~600 ك.ب)",
          "data:font/ttf" not in bd and "/font/IBMPlexSansArabic" in bd
          and len(bd) < 120_000, len(bd))
check("وملفّا الخطّ في قائمة الحفظ مرةً واحدة", len(font_items) == 2, font_items)
rf = mw.handle("GET", [TOK, "font", "IBMPlexSansArabic-Regular.ttf"], {}, {}, None)
check("ويُقدَّم الخطّ ملفّاً ثابتاً يُحفظ على الجوال طويلاً",
      rf["code"] == 200 and len(rf["body"]) > 50_000
      and "immutable" in rf["headers"].get("Cache-Control", ""))
rx = mw.handle("GET", [TOK, "font", "..%2Fsecret.ttf"], {}, {}, None)
check("ولا يُقدَّم غير ملفّي الخطّ", rx["code"] == 404)
check("حركة الطقم لآخر الأطقم وحدها (لا آلاف الصفحات)",
      mweb.SETS_OFFLINE <= 1000 and "LIMIT ?\", (sets or SETS_OFFLINE,)" in pathlib.Path(
          mweb.__file__).read_text(encoding="utf-8"))
sw5 = mw._SW_JS
check("التقدّم من القائمة كلها (ما حُفظ من قبل محسوب) — يصل 100%",
      "all=L.length;have=all-total;" in sw5 and "done:have+done,total:all" in sw5)
check("والصفحة تستأنف الحفظ وحده إن توقّف العامل، ولا تبقى النسبة معلّقة",
      "sw('mw-bg')" in _mweb.LIVE_JS and "if(pKick>=3)" in _mweb.LIVE_JS)
check("وخطّ المستندات من الجوال بعد أول تنزيل (والجهاز مطفأ كذلك)",
      "\\/font\\/" in sw5)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
