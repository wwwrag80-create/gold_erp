"""السنوات المستقلة (5.11) — «بدء سنة جديدة» ببياناتٍ جديدة، ولكل سنةٍ قاعدتها.

    python3 tools/check_year_db.py

* السنة الجديدة تبدأ فارغةً من كل حركة: لا قيود ولا فواتير ولا أطقم ولا أرصدة.
* وينتقل إليها التعريف وحده بالأرقام نفسها: شجرة الحسابات والجهات والمستخدمون
  والإعدادات ورابط المدير.
* السنة السابقة لا تُمسّ، والعودة إليها وإلى الجديدة من زرّ السنة.
* صور الموديلات مشتركة، والنسخ الاحتياطية لكل سنةٍ في مجلّدها.
* السجلّ يحفظ سنة كل مستخدم، فيفتح الدخولُ قاعدةَ سنته.
* لا تُبدأ السنة مرّتين، وتُبدأ 2028 من 2027 (أحدث التعريفات).
* بيانات رقم التشغيل من السنة السابقة (للأرصدة الافتتاحية).
"""
import datetime
import json
import os
import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="year_db_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402
import main  # noqa: E402

from database.database import db  # noqa: E402
from models import fiscal, fiscal_years as fy, inventory  # noqa: E402
from models import models_catalog as mc  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, storage, tenant_db, work_year  # noqa: E402
from services import models_web as mw  # noqa: E402
from services import year_db  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


TID = "factory-Y-3333"
tenant_db.set_active_tenant(TID)
for _l, f in main.prepare_steps():
    f()
login_flow.bootstrap_tenant_db()
D0 = datetime.date.today().isoformat()
Y = datetime.date.today().year
NEW = Y + 1
MAIN = str(config.DB_PATH)

with db() as c:
    E = add_entity(c, "عميل السنوات المستقلة", "customer", username="t")
    inventory.create_work_orders_batch(c, [
        {"wo_no": "77001", "model_no": "MY1", "gold": 12.5,
         "small_stones": 0.4, "big_stones": 0, "wage_per_gram": 6}], D0, "t")
    TOK = mw.ensure_token(c)
    fiscal.set_setting(c, "fiscal_lock_date", f"{Y - 1}-12-31", "t")
    fiscal.set_setting(c, "fiscal_work_year:t", str(Y), "t")
    n_acc = c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
    n_ent = c.execute("SELECT COUNT(*) FROM entities").fetchone()[0]
    n_je = c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0]
    n_wo = c.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    ent_acc = c.execute("SELECT account_id FROM entities WHERE id=?",
                        (E,)).fetchone()[0]
    c.execute("UPDATE entities SET opening_entry_id=(SELECT MAX(id) FROM"
              " journal_entries) WHERE id=?", (E,))
IMG = mc.images_dir()
IMG.mkdir(parents=True, exist_ok=True)
(IMG / "MY1.png").write_bytes(b"\x89PNG-test")
BK_MAIN = storage.backup_dir()
check("القاعدة الرئيسية فيها حركة (قيود · أطقم)", n_je > 0 and n_wo == 1, (n_je, n_wo))

print("── 1) بدء سنةٍ مستقلة")
with db() as c:
    work_year.set_year(c, "t", Y)
dst = year_db.start_fresh_year(NEW, "t")
check("قاعدة السنة في مجلّد المصنع years/<السنة>",
      dst.exists() and dst.parent.name == str(NEW)
      and dst.parent.parent.name == "years" and TID in str(dst), dst)
check("والسنة مسجّلةٌ مستقلة", year_db.is_fresh(NEW) and NEW in year_db.fresh_years())
check("ولم تُفتح بعد (البرنامج على الرئيسية)",
      tenant_db.active_year() is None and str(config.DB_PATH) == MAIN)
try:
    year_db.start_fresh_year(NEW, "t")
    twice = False
except ValueError:
    twice = True
check("لا تُبدأ السنة نفسها مرّتين", twice)

print("── 2) ما انتقل وما لم ينتقل")
r = sqlite3.connect(str(dst))
q = lambda s, *a: r.execute(s, a).fetchone()[0]  # noqa: E731
check("شجرة الحسابات كاملة بالأرقام نفسها",
      q("SELECT COUNT(*) FROM accounts") == n_acc, q("SELECT COUNT(*) FROM accounts"))
check("والجهات بالأرقام نفسها وحساباتها",
      q("SELECT COUNT(*) FROM entities") == n_ent
      and q("SELECT account_id FROM entities WHERE id=?", E) == ent_acc)
check("والمستخدمون", q("SELECT COUNT(*) FROM users") >= 1)
check("ورابط المدير برمزه نفسه",
      q("SELECT COUNT(*) FROM app_settings WHERE value=?", TOK) >= 1)
check("لا قيود ولا سطور قيود", q("SELECT COUNT(*) FROM journal_entries") == 0
      and q("SELECT COUNT(*) FROM journal_lines") == 0)
check("لا أطقم ولا فواتير ولا سندات ولا توريدات",
      all(q(f"SELECT COUNT(*) FROM {t}") == 0 for t in
          ("work_orders", "invoices", "invoice_items", "vouchers", "supply_docs",
           "wo_batch_lines")))
check("ولا سجلّ تدقيق قديم", q("SELECT COUNT(*) FROM audit_log") == 0)
check("رابط القيد الافتتاحي للجهات مُفرَّغ",
      q("SELECT COUNT(*) FROM entities WHERE opening_entry_id IS NOT NULL") == 0)
check("قفل السنوات وسنة العمل لا ينتقلان",
      q("SELECT COUNT(*) FROM app_settings WHERE key='fiscal_lock_date'"
        " OR key LIKE 'fiscal_work_year:%'") == 0)
r.close()

print("── 3) الانتقال إلى السنة الجديدة والعودة")
moved = year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
with db() as c:
    work_year.set_year(c, "t", NEW)
check("الانتقال يغيّر القاعدة", moved and str(config.DB_PATH) == str(dst),
      config.DB_PATH)
with db(readonly=True) as c:
    check("الجديدة: صفر قيود وصفر أطقم",
          c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0] == 0
          and c.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] == 0)
    check("وسنة العمل فيها هي الجديدة", fy.work_year(c, "t") == NEW)
    check("ولا قفل فيها", fy.closed_through(c) is None)
# 5.11.18: الطقم عبر السنوات — حركته السابقة واستيراد أطقم الخزنة
hist = year_db.prev_years_history("77001")
check("بطاقة الطقم في السنة الجديدة تُري حركته في السنوات السابقة",
      len(hist) == 1 and hist[0]["wo"]["model_no"] == "MY1"
      and any(r["kind"] == "توريد" for r in hist[0]["rows"]), hist[:1])
ins = year_db.prev_in_stock()
check("أطقم الخزنة في السنة السابقة جاهزةٌ للاستيراد ببياناتها",
      [r["work_order_no"] for r in ins] == ["77001"]
      and abs(float(ins[0]["gold_weight"]) - 12.5) < 1e-6, ins[:1])
from models import opening_stock as _ops  # noqa: E402
with db(readonly=True) as c:
    wi = _ops.wo_info(c, "77001")
check("ورقمه في الأرصدة الافتتاحية يأتي ببياناته من السنة السابقة",
      wi["state"] == "prev" and wi["row"]["model_no"] == "MY1", wi.get("state"))
from services import manager_web as _mw  # noqa: E402
with db(readonly=True) as c:
    html = _mw._set_detail(c, "/m/x", "77001")
check("ورابط المدير: الطقم ليس في هذه السنة ← حركته في السنوات السابقة",
      "حركته في السنوات السابقة" in html and "توريد" in html)
check("صور الموديلات مشتركة (مجلّد المصنع نفسه)",
      mc.images_dir() == IMG and (mc.images_dir() / "MY1.png").exists(),
      (mc.images_dir(), IMG))
check("والمجلّد المشترك فوق مجلّد السنوات",
      tenant_db.shared_dir() == pathlib.Path(MAIN).parent, tenant_db.shared_dir())
bk_new = storage.backup_dir()
check("والنسخ الاحتياطية لكل سنةٍ في مجلّدها",
      bk_new != BK_MAIN and str(NEW) in str(bk_new), (BK_MAIN, bk_new))
with db() as c:
    inventory.create_work_orders_batch(c, [
        {"wo_no": "88001", "model_no": "MY1", "gold": 3,
         "small_stones": 0, "big_stones": 0, "wage_per_gram": 4}],
        f"{NEW}-01-05", "t")
prev = year_db.lookup_prev_wo("77001")
check("بيانات رقم التشغيل من السنة السابقة",
      prev is not None and abs(float(prev["gold_weight"] if "gold_weight" in prev
                                     else prev.get("gold", 0)) - 12.5) < 1e-6
      and prev.get("model_no") == "MY1", prev)
check("ورقمٌ غير موجود ← None", year_db.lookup_prev_wo("NOPE-1") is None)

ys = year_db.all_years()
yy = {x["year"]: x for x in ys}
check("القائمة: سنوات الرئيسية ثم المستقلة",
      Y in yy and NEW in yy and yy[NEW]["fresh"] and not yy[Y]["fresh"], ys)
check("وأحدث سنة هي الجديدة", year_db.latest_year() == NEW)

moved = year_db.activate(Y)
with db() as c:
    work_year.set_year(c, "t", Y)
check("العودة إلى السابقة: القاعدة الرئيسية", moved and str(config.DB_PATH) == MAIN)
with db(readonly=True) as c:
    check("والسابقة لم تُمسّ (قيودها وأطقمها كما هي)",
          c.execute("SELECT COUNT(*) FROM journal_entries").fetchone()[0] == n_je
          and c.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] == 1
          and c.execute("SELECT COUNT(*) FROM work_orders WHERE work_order_no="
                        "'88001'").fetchone()[0] == 0)
check("ولا شيء من سنةٍ يظهر في الأخرى", year_db.lookup_prev_wo("77001") is None)

print("── 4) سنة كل مستخدم — والدخول يفتح قاعدتها")
check("السجلّ يحفظ سنة المستخدم", year_db.user_year("t") == Y)
year_db.set_user_year("t", NEW)
tenant_db.set_active_year(None)
check("الدخول: activate_for_user ينقل إلى سنته",
      year_db.activate_for_user("t") and tenant_db.active_year() == NEW
      and str(config.DB_PATH) == str(dst))
login_flow.bootstrap_tenant_db()
tenant_db.set_active_year(None)
check("ومستخدمٌ لم يختر سنةً يدخل على سنة البرنامج — لا على الأولى (5.12.95)",
      year_db.activate_for_user("other") and tenant_db.active_year() == NEW
      and year_db.user_year("other") == NEW, tenant_db.active_year())

print("── 4ب) رابط المدير على سنة البرنامج نفسه (5.12.95)")
import threading  # noqa: E402
year_db.activate(Y)
login_flow.bootstrap_tenant_db()
check("سنة الرابط: الرئيسية ما دام البرنامج عليها — ولو بُدئت الجديدة",
      year_db.link_year() is None)
year_db.activate(NEW)                                  # المفتوح على الجهاز: الجديدة
check("ولا ينتقل قبل أن تُجهَّز قاعدة السنة", year_db.link_year() is None)
seen = {}


def _srv():
    tenant_db.pin_thread_year(year_db.link_year())
    seen["db"] = str(config.DB_PATH)
    seen["shared"] = str(tenant_db.shared_dir())
    tenant_db.pin_thread_year(NEW)
    seen["db2"] = str(config.DB_PATH)
    seen["shared2"] = str(tenant_db.shared_dir())


th = threading.Thread(target=_srv)
th.start()
th.join()
check("خيط الرابط يقرأ قاعدة سنته — والجهاز في طريقه إلى غيرها",
      seen["db"] == MAIN and str(config.DB_PATH) == str(dst), seen)
check("والتثبيت لسنةٍ مستقلة يقرأ قاعدتها، والمجلّد المشترك واحد",
      seen["db2"] == str(dst) and seen["shared"] == seen["shared2"]
      == str(pathlib.Path(MAIN).parent), seen)


login_flow.bootstrap_tenant_db()
check(f"وإذا استقرّ البرنامج على {NEW}: الرابط عليها — واليوم في {Y}",
      year_db.link_year() == NEW, year_db.link_year())
from services import photo_server  # noqa: E402
check("خادم الرابط يثبّت سنة البرنامج لكل طلب",
      "pin_thread_year" in open(photo_server.__file__, encoding="utf-8").read())
year_db.activate(Y)
login_flow.bootstrap_tenant_db()
check(f"ويرجع معه إلى {Y}", year_db.link_year() is None)

print("── 4ج) الرابط: السنة الجارية افتراضاً، والسابقة بتاريخها للاطلاع (5.12.54)")
from models import vouchers  # noqa: E402

with db() as c:                                       # الرئيسية: سنة Y
    vouchers.create_voucher(c, "receipt", D0, "t", entity_id=E,
                            rows=[{"kind": "cash", "amount": 111}])
    E_ACC = c.execute("SELECT account_id FROM entities WHERE id=?",
                      (E,)).fetchone()[0]
year_db.activate(NEW)
with db() as c:                                       # المستقلة: سنة NEW
    vouchers.create_voucher(c, "receipt", f"{NEW}-01-05", "t", entity_id=E,
                            rows=[{"kind": "cash", "amount": 222}])
year_db.activate(Y)

v0 = year_db.view_for()
check("بلا تاريخ: سنة الرابط (البرنامج) — لا شريط سنةٍ أخرى",
      v0["db"] == year_db.link_year() and not v0["past"], v0)
v1 = year_db.view_for(f"{NEW}-01-01", f"{NEW}-12-31")
check(f"تاريخٌ في {NEW} (بدأها المصنع مبكراً): قاعدتها للاطلاع",
      v1["db"] == NEW and v1["past"] and v1["future"], v1)
_ly = year_db.link_year
year_db.link_year = lambda: NEW                       # انتقل البرنامج إليها
try:
    v2 = year_db.view_for()
    v3 = year_db.view_for(f"{Y}-01-01", f"{Y}-12-31")
    v4 = year_db.view_for(f"{Y}-12-01", f"{NEW}-01-31")
finally:
    year_db.link_year = _ly
check(f"بعد بدء {NEW}: الافتراضي سنتها", v2["db"] == NEW and not v2["past"], v2)
check(f"وتاريخٌ في {Y}: قاعدتها السابقة للاطلاع فقط",
      v3["db"] is None and v3["past"] and not v3["future"], v3)
check("وفترةٌ تعبر سنتين: من سنة بدايتها وحدها — مع التنبيه",
      v4["db"] is None and v4["cross"] and v4["to_year"] == NEW, v4)

from services import manager_web as mweb  # noqa: E402

CSRF = "x" * 16
PAGES = {}


def _link_get(key, query, now_year=None):
    """طلبٌ كما يمرّ بخادم الرابط: سنة البرنامج مثبّتة، ثم الصفحة."""
    def run():
        saved = year_db.link_year
        if now_year:
            year_db.link_year = lambda: now_year
        try:
            tenant_db.pin_thread_year(year_db.link_year())
            PAGES[key] = mweb.route("GET", ["stmt"], query, {}, b"", "/m/t",
                                    CSRF)["body"]
        finally:
            year_db.link_year = saved
    th = threading.Thread(target=run)
    th.start()
    th.join()
    return PAGES.get(key, "")


h_new = _link_get("new", {"acc": str(E_ACC)}, now_year=NEW)
h_old = _link_get("old", {"acc": str(E_ACC), "from": f"{Y}-01-01",
                          "to": f"{Y}-12-31"}, now_year=NEW)
check(f"كشف العميل في الرابط (سنة {NEW}): حركة سنته وحدها",
      "222" in h_new and "111.00" not in h_new
      and 'class="yrban"' not in h_new,
      ("222" in h_new, "111.00" in h_new))
check(f"وبتاريخ {Y}: كشفه في تلك السنة كما هو",
      "111" in h_old and "222.00" not in h_old, ("111" in h_old,))
check("وشريط «للاطلاع فقط» وشارة السنة — ولا أزرار تعديلٍ أو حذف",
      "للاطلاع فقط" in h_old and f'data-yr="{Y}"' in h_old
      and 'class="mw pastyr"' in h_old.replace(" elock", "")
      and 'data-delx="' not in h_old and "edit=" not in h_old,
      ('class="yrban"' in h_old, f'data-yr="{Y}"' in h_old,
       'data-delx="' in h_old, "edit=" in h_old))
check("وفي سنة البرنامج أزرار التعديل والحذف كما كانت",
      'data-delx="' in h_new, 'data-delx="' in h_new)
if os.environ.get("YR_SHOT"):                        # لقطةٌ للمراجعة بالعين
    for _k, _h in (("new", h_new), ("old", h_old)):
        pathlib.Path(os.environ["YR_SHOT"], f"link_{_k}.html").write_text(
            _h, encoding="utf-8")
check("وأزرار «السنوات» لفتح سنةٍ كاملة بنقرة",
      f"سنة {Y}</a>" in h_new and f"سنة {NEW}</a>" in h_new)
r_post = mweb.route("POST", ["api", "delete"], {}, {},
                    json.dumps({"csrf": CSRF, "yr": str(Y), "eid": 1}).encode(),
                    "/m/t", CSRF)
check("ولا يُعدَّل ولا يُحذف من صفحة سنةٍ أخرى (الخادم يرفض)",
      "للاطلاع فقط" in r_post["body"], r_post["body"][:200])

print("── 4د) السنة تبدأ من تاريخٍ يُختار — لا 1 يناير بالضرورة (5.12.55)")
# العمل في Y حتى 4 يناير من NEW، ثم تبدأ NEW من 5 يناير بأرصدتها
S = f"{NEW}-01-05"
year_db.set_year_start(NEW, S)
check("بداية السنة تُحفظ في السجلّ", year_db.year_start(NEW) == S)
_bad = ""
try:
    year_db.set_year_start(NEW, f"{Y}-12-30")
except ValueError as e:
    _bad = str(e)
check("ولا تُقبل بدايةٌ من سنةٍ أخرى", "نفسها" in _bad, _bad)
check(f"{NEW}-01-03 (قبل البداية) في قاعدة {Y} — و{S} في قاعدة {NEW}",
      year_db.db_for_date(f"{NEW}-01-03") is None
      and year_db.db_for_date(S) == NEW)
check(f"سنة {Y} كاملةً حتى يومٍ قبل بداية {NEW}",
      year_db.year_range(Y) == (f"{Y}-01-01", f"{NEW}-01-04")
      and year_db.year_range(NEW)[0] == S,
      (year_db.year_range(Y), year_db.year_range(NEW)))


def _link_on(day):
    """قبل أول دخولٍ بعد التحديث: لا تُعرف سنة البرنامج ⇐ بتاريخ اليوم."""
    class _DD(datetime.date):
        @classmethod
        def today(cls):
            return datetime.date.fromisoformat(day)
    keep, was = datetime.date, dict(year_db._OPEN)
    reg = year_db.registry
    datetime.date = _DD
    year_db._OPEN.clear()
    year_db.registry = lambda: {k: v for k, v in reg().items() if k != "open"}
    try:
        return year_db.link_year()
    finally:
        datetime.date, year_db.registry = keep, reg
        year_db._OPEN.update(was)


check(f"قبل أول دخولٍ بعد التحديث، يوم {NEW}-01-03: على {Y} (لم تبدأ {NEW})",
      _link_on(f"{NEW}-01-03") is None, _link_on(f"{NEW}-01-03"))
check(f"ومن {S}: على سنة {NEW}", _link_on(S) == NEW, _link_on(S))

year_db.activate(Y)
with db() as c:
    vouchers.create_voucher(c, "receipt", f"{NEW}-01-03", "t", entity_id=E,
                            rows=[{"kind": "cash", "amount": 333}])
check(f"العمل في {Y} حتى {NEW}-01-04: يُقبل", True)
_late = ""
try:
    with db() as c:
        vouchers.create_voucher(c, "receipt", f"{NEW}-01-06", "t",
                                entity_id=E, rows=[{"kind": "cash",
                                                    "amount": 1}])
except ValueError as e:
    _late = str(e)
check(f"وبعد بداية {NEW}: لا يُسجَّل في {Y} (يدلّ على سنته)",
      "بدأت سنة" in _late and "📅" in _late, _late)
year_db.activate(NEW)
_early = ""
try:
    with db() as c:
        vouchers.create_voucher(c, "receipt", f"{NEW}-01-02", "t",
                                entity_id=E, rows=[{"kind": "cash",
                                                    "amount": 1}])
except ValueError as e:
    _early = str(e)
check(f"ولا يُسجَّل في {NEW} ما قبل بدايتها",
      "تبدأ من" in _early and S in _early, _early)
year_db.activate(Y)

_ly2 = year_db.link_year
year_db.link_year = lambda: NEW
try:
    v5 = year_db.view_for(f"{NEW}-01-01", f"{NEW}-01-04")
    v6 = year_db.view_for(S, f"{NEW}-01-31")
finally:
    year_db.link_year = _ly2
check(f"أيام {NEW} قبل بدايتها تُقرأ من {Y} (باسمها) للاطلاع",
      v5["db"] is None and v5["past"] and v5["year"] == Y, v5)
check(f"ومن {S}: سنة {NEW} نفسها", v6["db"] == NEW and not v6["past"], v6)
h_y = _link_get("y_full", {"acc": str(E_ACC), "from": f"{Y}-01-01",
                           "to": f"{NEW}-01-04"}, now_year=NEW)
check(f"كشف «سنة {Y}» في الرابط يشمل ما سُجّل حتى {NEW}-01-04",
      "333" in h_y and "111" in h_y and "222.00" not in h_y,
      ("333" in h_y, "111" in h_y))
check("وزرّ السنة يفتح مداها الحقيقي",
      f"from={Y}-01-01&amp;to={NEW}-01-04" in h_y
      or f"from={Y}-01-01&to={NEW}-01-04" in h_y)
from ui import year_dialog as _yd  # noqa: E402
_src = open(_yd.__file__, encoding="utf-8").read()
check("نافذة البدء تسأل: «تبدأ السنة من تاريخ»",
      "من تاريخ:" in _src and "start=start" in _src)

print("── 5) سنةٌ بعد سنة")
year_db.activate(NEW)
with db() as c:
    add_entity(c, "جهة أُضيفت في السنة الجديدة", "customer", username="t")
year_db.activate(Y)                                   # المفتوح: السابقة
d2 = year_db.start_fresh_year(NEW + 1, "t")
r = sqlite3.connect(str(d2))
check(f"سنة {NEW + 1} تُبدأ من أحدث سنة ({NEW}) — بتعريفاتها",
      r.execute("SELECT COUNT(*) FROM entities WHERE name=?",
                ("جهة أُضيفت في السنة الجديدة",)).fetchone()[0] == 1)
check("وفارغة من الحركة",
      r.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] == 0)
r.close()
year_db.activate(NEW + 1)
check(f"والسنة السابقة لـ{NEW + 1} هي {NEW}",
      year_db.prev_db_path() == dst
      and (year_db.lookup_prev_wo("88001") or {}).get("model_no") == "MY1")
check("القائمة بالترتيب", [x["year"] for x in year_db.all_years()][-2:]
      == [NEW, NEW + 1])

print("── 6) الواجهة: زرّ السنة ونافذة البدء")
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
from ui.year_dialog import YearStartDialog  # noqa: E402
year_db.activate(Y)
dlg = YearStartDialog(None, {"username": "t"}, NEW + 2)
txt = " ".join(w.text() for w in dlg.findChildren(QtWidgets.QLabel))
check("النافذة تشرح: ما ينتقل وما لا ينتقل",
      "ينتقل" in txt and "لا ينتقل" in txt and "الأرصدة الافتتاحية" in txt)
from ui.widgets import common  # noqa: E402
common.info = lambda *a, **k: None
import ui.year_dialog as ydm  # noqa: E402
ydm.info = lambda *a, **k: None
ydm.err = lambda _p, e: print("   err:", e)
dlg.run()
check("«بدء» ينشئ السنة ويعيدها", dlg.started == NEW + 2
      and year_db.is_fresh(NEW + 2))
check("ونسخةٌ احتياطية قبل البدء",
      any(f"before_year_{NEW + 2}" in p.name for p in storage.backup_dir().glob("*")),
      list(storage.backup_dir().glob("*"))[:5])

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
