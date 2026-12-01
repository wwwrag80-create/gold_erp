"""النسخة على جوال المدير بلا سحابة (5.11.5) — جانب جهاز المصنع.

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
check("/ver تردّ بصمةً صغيرة بلا تخزين", r["code"] == 200 and len(v1) == 16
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
      'data-ver="' in h and "/ver'" in h and "serviceWorker.register" in h
      and 'data-live="1"' in h)

print("── 2) علامة الجهاز وما لا يُحفظ")
check("كل ردٍّ من الجهاز يحمل X-MW", all(get(p, q)[0]["headers"].get("X-MW") == "1"
      for p, q in (("", {}), ("boxes", {}), ("ver", {}), ("stmt", {"acc": str(ACC)}))))
r, _ = get("stmt", {"acc": str(ACC)})
check("الكشف يُحفظ على الجوال", r["headers"].get("X-MW-Offline") != "no")
r, _ = get("ops")
check("صفحة التسجيل لا تُحفظ", r["headers"].get("X-MW-Offline") == "no")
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
    urls = mweb.offline_list(c, BASE)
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

print("── 3) الرابط الموقوف")
r = mw.handle("GET", ["wrong-token"], {}, {}, None)
check("رمزٌ خاطئ أو رابطٌ موقوف: X-MW-Gone فيمسح الجوال نسخته",
      r["code"] == 404 and r["headers"].get("X-MW-Gone") == "1")

print("── 4) عامل الخدمة")
r = mw.handle("GET", [TOK, "sw.js"], {}, {}, None)
sw = r["body"] if isinstance(r["body"], str) else r["body"].decode()
check("يحفظ الصفحات ويعرض المحفوظ بشريطٍ حين لا يردّ الجهاز",
      "caches.open(P)" in sw and "mwoff" in sw and "آخر نسخةٍ محفوظة" in sw
      and "X-MW-Offline" in sw and "X-MW-Gone" in sw)
check("التسجيل والجهاز مطفأ: رسالةٌ واضحة (503)", "503" in sw and "جهاز المصنع مغلق" in sw)
check("«خروج» يمسح النسخة", "logout" in sw and "wipe()" in sw)

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
