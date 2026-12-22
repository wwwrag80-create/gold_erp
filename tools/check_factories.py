"""المصانع (5.12.71) — كل مصنعٍ مستقلٌّ بكل شيء على الجهاز نفسه.

    python3 tools/check_factories.py

* مصنعان في تشغيلٍ واحد (خروجٌ ثم دخولٌ بالآخر): القاعدة والجهات والترقيم
  وأنواع الجهات وبيانات الربط الضريبي ومفاتيحه لكلٍّ وحده.
* الذاكرة المؤقتة لا تنقل شيئاً من مصنعٍ إلى آخر (أنواع الجهات · معاينات
  الصور في الرابط).
* الربط مع الهيئة: «بدء سنة جديدة» يعمل لمصنعٍ أصدر فواتير إلكترونية (كان
  يتوقف)، والعدّاد والسلسلة متّصلان عبر سنواته، ولا يقرأ سنوات مصنعٍ آخر.
* إرسال المعلّق للهيئة يبقى للمصنع الذي بدأ به ولو دخل غيره أثناء الإرسال.
"""
import datetime
import os
import pathlib
import sqlite3
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
T = tempfile.mkdtemp(prefix="factories_")
os.environ["JADEITE_DATA_DIR"] = T
os.environ["GOLD_ERP_DATA_DIR"] = T
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import config  # noqa: E402
import main  # noqa: E402

from database.database import db  # noqa: E402
from models import entity_types, numbering  # noqa: E402
from models.entities import add_entity  # noqa: E402
from services import login_flow, tenant_db, year_db  # noqa: E402
from services import models_web as mw  # noqa: E402
from services.fatoora import ledger, ubl  # noqa: E402
from services.fatoora import profile as pf  # noqa: E402

OK, BAD = [], []


def check(name, cond, info=""):
    (OK if cond else BAD).append(name)
    print(("  ✔ " if cond else "  ✘ ") + name + ("" if cond else f"  [{info}]"))


A, B = "factory-A-1111", "factory-B-2222"
Y = datetime.date.today().year
NEW = Y + 1


def enter(tid, year=None):
    """دخول المصنع: هويته وسنته ثم قاعدته (كما يفعل الدخول)."""
    tenant_db.set_active_tenant(tid)
    tenant_db.set_active_year(year)
    login_flow.bootstrap_tenant_db()


_PREV = {}


def add_doc(conn, tid, no, status="pending"):
    """مستندٌ إلكتروني على رأس سلسلة المصنع — كما يضعه `ledger.issue`."""
    ledger.ensure_tables(conn)
    icv, pih = ledger._chain_head(conn)
    h = f"H-{tid}-{icv + 1}"
    conn.execute(
        "INSERT INTO fatoora_documents(source_table,source_id,doc_no,kind,"
        "subtype,uuid,icv,pih,invoice_hash,qr,xml,env,status) VALUES("
        "'invoices',?,?,'invoice','simplified',?,?,?,?,'q','x','production',?)",
        (icv + 1, no, f"u-{tid}-{icv + 1}", icv + 1, pih, h, status))
    return icv + 1


for _l, f in main.prepare_steps():
    f()

print("── 1) مصنعان على الجهاز نفسه: لكلٍّ قاعدته وبياناته")
enter(A)
PATH_A, DIR_A = str(config.DB_PATH), tenant_db.shared_dir()
with db() as c:
    add_entity(c, "عميل مصنع أ", "customer", username="t")
    entity_types.create(c, "مكاتب الصيانة", "مكتب صيانة", username="t")
    NOS_A = [numbering.next_no(c, "TST") for _ in range(3)]
    pf.save(c, {"name": "مصنع أ", "vat": "300000000000003", "env": "production"})
pf.save_keys("production", {"private_key": "A-KEY", "vat": "300000000000003",
                            "production": {"token": "A-TOK", "secret": "s"}})
TYPES_A = set(entity_types.all_types())

enter(B)
PATH_B, DIR_B = str(config.DB_PATH), tenant_db.shared_dir()
check("قاعدة كل مصنعٍ في مجلّده", PATH_A != PATH_B and A in PATH_A
      and B in PATH_B, (PATH_A, PATH_B))
check("ومجلّده المشترك (الصور · الفوترة) منفصل", DIR_A != DIR_B)
with db() as c:
    names = {r[0] for r in c.execute("SELECT name FROM entities")}
    check("جهات المصنع (أ) لا تظهر في (ب)", "عميل مصنع أ" not in names)
    check("وأنواع الجهات التي أنشأها (أ) لا تظهر في (ب) — ولو كانت في الذاكرة",
          not (set(entity_types.all_types()) & TYPES_A) and bool(TYPES_A),
          (TYPES_A, entity_types.all_types()))
    NO_B1 = numbering.next_no(c, "TST")
    check("الترقيم مستقل: (أ) حجز ثلاثة أرقام و(ب) يبدأ من أوّلها",
          NO_B1 == NOS_A[0] and NOS_A[2] == "TST-00003", (NOS_A, NO_B1))
    pb = pf.load(c)
    check("بيانات الربط الضريبي لـ(ب) ليست بيانات (أ)",
          pb.get("vat") != "300000000000003" and pb.get("name") != "مصنع أ",
          pb)
    pf.save(c, {"name": "مصنع ب", "vat": "311111111111113",
                "env": "production"})
check("مفاتيح الهيئة (EGS) لـ(أ) لا تُقرأ من (ب)",
      pf.load_keys("production") == {} and pf.active_credentials(
          "production") == ("", "", ""))
check("ومجلّد مفاتيح (ب) غير مجلّد (أ)", pf.keys_dir() != DIR_A / "fatoora"
      and str(pf.keys_dir()).startswith(str(DIR_B)))

enter(A)
with db() as c:
    check("العودة إلى (أ): بياناته كما تركها",
          pf.load(c)["name"] == "مصنع أ" and "عميل مصنع أ" in {
              r[0] for r in c.execute("SELECT name FROM entities")})
check("ومفاتيحه كما هي", pf.load_keys("production").get("private_key")
      == "A-KEY")
check("وأنواع جهاته تعود (الذاكرة تتبع القاعدة)",
      set(entity_types.all_types()) == TYPES_A)

print("── 2) معاينات صور الرابط لا تنتقل بين المصنعين")
mw._BLUR.clear()
mw._BLUR_STATE["loaded"] = False
mw._blur_load()
mw._BLUR["A12|v1"] = "data:A"
enter(B)
mw._blur_load()
check("تبديل المصنع يُسقط معاينات الآخر من الذاكرة", "A12|v1" not in mw._BLUR,
      list(mw._BLUR)[:3])
enter(A)

print("── 3) الربط مع الهيئة عبر السنوات المستقلة")
with db() as c:
    for i in range(3):
        add_doc(c, A, f"A-S{i + 1}")
with db() as c:
    head_a = ledger._chain_head(c)
check("ثلاثة مستندات في سنة (أ) الحالية", head_a[0] == 3, head_a)
try:
    year_db.start_fresh_year(NEW, "t")
    started, err = True, ""
except Exception as e:                       # noqa: BLE001
    started, err = False, str(e)
check("«بدء سنة جديدة» يعمل لمصنعٍ أصدر فواتير إلكترونية", started, err)
NEW_DB = year_db.year_db_path(NEW)
con = sqlite3.connect(str(NEW_DB))
rows = con.execute("SELECT icv, archived FROM fatoora_documents ORDER BY icv"
                   ).fetchall() if started else []
trig = {r[0] for r in con.execute(
    "SELECT name FROM sqlite_master WHERE type='trigger'")}
con.close()
check("سجلّها ينتقل كاملاً ومؤرشفاً (لا يُنسب لفواتير السنة الجديدة)",
      rows == [(1, 1), (2, 1), (3, 1)], rows)
check("وحماية السجل من الحذف والتعديل باقية في القاعدة الجديدة",
      {"fatoora_no_delete", "fatoora_no_edit"} <= trig, trig)

year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
with db() as c:
    check("السنة الجديدة: العدّاد يكمل من 3 لا من الصفر",
          ledger._chain_head(c)[0] == 3, ledger._chain_head(c))
    n4 = add_doc(c, A, "A-N1")
    check("وأول مستندٍ فيها يحمل العدّاد 4 وبصمة المستند 3",
          n4 == 4 and c.execute("SELECT pih FROM fatoora_documents WHERE icv=4"
                                ).fetchone()[0] == head_a[1])
    check("ولا يُرسَل المؤرشف من السنة الجديدة (أرقام فواتيرها تبدأ من جديد)",
          ledger.doc_for(c, "invoices", 1) is None
          if hasattr(ledger, "doc_for") else True)

year_db.activate(Y)
login_flow.bootstrap_tenant_db()
with db() as c:
    check("العودة للسنة السابقة: العدّاد للمصنع كله (4) لا لقاعدتها (3)",
          ledger._chain_head(c)[0] == 4, ledger._chain_head(c))
    n5 = add_doc(c, A, "A-S4")
    check("فاتورةٌ متأخرة في السابقة تأخذ 5 — لا تكرار للعدّاد",
          n5 == 5, n5)
    docs = ledger.chain_docs(c)
icvs = [d["icv"] for d in docs]
links = all(docs[i]["pih"] == docs[i - 1]["invoice_hash"]
            for i in range(1, len(docs)))
check("السلسلة الكاملة من السنتين متّصلة بلا فجوة", icvs == [1, 2, 3, 4, 5]
      and docs[0]["pih"] == ubl.FIRST_PIH and links, icvs)
check("ولكل مستندٍ مفتاحٌ فريد بين القواعد",
      len({d["key"] for d in docs}) == len(docs))
year_db.activate(NEW)
login_flow.bootstrap_tenant_db()
with db() as c:
    check("ومن السنة الجديدة: العدّاد 5 والسلسلة نفسها",
          ledger._chain_head(c)[0] == 5
          and [d["icv"] for d in ledger.chain_docs(c)] == [1, 2, 3, 4, 5])

try:
    from services.fatoora import readiness
    with db() as c:
        rep = readiness.run(c) if hasattr(readiness, "run") else None
    if rep is not None:
        items = rep.get("items") if isinstance(rep, dict) else rep
        chain = [i for i in items if "ICV" in str(i) or "PIH" in str(i)]
        bad = [i for i in chain if "FAIL" in str(i).upper()
               or "فجوات" in str(i) or "مكسورة" in str(i)]
        check("فحص الجاهزية: العدّاد والسلسلة سليمان عبر السنتين",
              chain and not bad, bad or chain)
except Exception as e:                       # noqa: BLE001
    check("فحص الجاهزية يعمل", False, e)

enter(B)
with db() as c:
    check("المصنع (ب) لا يرى سلسلة (أ): عدّاده صفر",
          ledger._chain_head(c)[0] == 0 and ledger.chain_docs(c) == [],
          ledger._chain_head(c))
    nb = add_doc(c, B, "B-S1")
check("وأول مستندٍ له العدّاد 1 ببصمة البداية", nb == 1)

print("── 4) الإرسال للهيئة لا يختلط بين المصنعين")
enter(A, NEW)
with db() as c:
    p = pf.load(c)
    pf.save(c, dict(p, enabled=True))
    pend_a = [r[0] for r in c.execute(
        "SELECT id FROM fatoora_documents WHERE archived=0 AND"
        " status='pending' ORDER BY icv")]
check("في (أ) مستندٌ معلّق للإرسال", len(pend_a) >= 1, pend_a)
with db() as c:
    add_doc(c, A, "A-N2")
    pend_a = [r[0] for r in c.execute(
        "SELECT id FROM fatoora_documents WHERE archived=0 AND"
        " status='pending' ORDER BY icv")]
seen = []
_orig_submit = ledger.submit_one


def fake_submit(row, env):
    seen.append((row["doc_no"], pf.active_credentials(env)[0]))
    if len(seen) == 1:
        # المستخدم يخرج ويدخل بالمصنع (ب) أثناء الإرسال
        tenant_db.set_active_tenant(B)
        tenant_db.set_active_year(None)
    return "reported", {}, ""


ledger.submit_one = fake_submit
try:
    done = ledger.process_queue()
finally:
    ledger.submit_one = _orig_submit
check("أُرسلت مستندات (أ) كلها", done == len(pend_a), (done, seen))
check("وكلها بشهادة (أ) — ولو دخل (ب) أثناء الإرسال",
      seen and all(tok == "A-TOK" for _n, tok in seen), seen)
check("والخيط عاد بلا تثبيت (يتبع المصنع المفتوح)",
      tenant_db.active_tenant() == B)
with db() as c:
    st_b = [r[0] for r in c.execute(
        "SELECT status FROM fatoora_documents ORDER BY icv")]
check("ولم تُكتب نتيجةٌ واحدة في قاعدة (ب)", st_b == ["pending"], st_b)
enter(A, NEW)
with db() as c:
    st_a = [r[0] for r in c.execute(
        "SELECT status FROM fatoora_documents WHERE archived=0 ORDER BY icv")]
check("ونتائجها في قاعدة (أ) نفسها", st_a and all(
    s == "reported" for s in st_a), st_a)
print("── 5) تبديل السنة أثناء الإرسال (يحدث والبرنامج يعمل)")
with db() as c:
    add_doc(c, A, "A-N3")
    add_doc(c, A, "A-N4")
seen.clear()


def fake_submit_y(row, env):
    seen.append(row["doc_no"])
    if len(seen) == 1:
        year_db.activate(Y)                  # زرّ «📅» ← السنة السابقة
    return "reported", {}, ""


ledger.submit_one = fake_submit_y
try:
    done = ledger.process_queue()
finally:
    ledger.submit_one = _orig_submit
check("أُرسل مستندا السنة الجديدة", done == 2 and seen == ["A-N3", "A-N4"],
      (done, seen))
check("والبرنامج انتقل للسابقة ولم يُمسّ تثبيت الخيط",
      tenant_db.active_year() is None)
with db() as c:
    st_y = [r[0] for r in c.execute(
        "SELECT status FROM fatoora_documents WHERE archived=0 ORDER BY icv")]
check("قاعدة السابقة لم تُكتب فيها نتيجةٌ ليست لها",
      st_y and all(s == "pending" for s in st_y), st_y)
year_db.activate(NEW)
with db() as c:
    st_n = [r[0] for r in c.execute(
        "SELECT status FROM fatoora_documents WHERE archived=0 ORDER BY icv")]
check("والنتيجتان في قاعدة السنة الجديدة", st_n and all(
    s == "reported" for s in st_n), st_n)
# 5.12.86: فاتورةُ آخر يومٍ في السنة لم تُرسل قبل فتح السنة الجديدة
year_db.activate(Y)
with db() as c:
    pf.save(c, dict(pf.load(c), enabled=True))
year_db.activate(NEW)
seen.clear()
ledger.submit_one = lambda row, env: (seen.append(row["doc_no"])
                                      or ("reported", {}, ""))
try:
    done = ledger.process_queue()
finally:
    ledger.submit_one = _orig_submit
year_db.activate(Y)
with db() as c:
    st_y = [r[0] for r in c.execute(
        "SELECT status FROM fatoora_documents WHERE archived=0 ORDER BY icv")]
year_db.activate(NEW)
check("معلّقُ السنة السابقة يُرسل والسنة الجديدة مفتوحة — ويُكتب في قاعدته",
      done == len(st_y) >= 1 and all(s == "reported" for s in st_y),
      (done, st_y, seen))

tenant_db.clear_active_tenant()
check("بلا مصنعٍ داخل: لا إرسال", ledger.process_queue() == 0)

print("── 6) إيقاف المصنع من شاشة المدير: كاملٌ أو يُذكر الناقص")
from services import cloud_auth, licensing  # noqa: E402
USERS = [
    {"username": "a1", "tenant_id": A, "is_active": True, "role": "factory"},
    {"username": "a2", "tenant_id": A, "is_active": True, "role": "factory"},
    {"username": "a3", "tenant_id": A, "is_active": True, "role": "factory"},
    {"username": "b1", "tenant_id": B, "is_active": True, "role": "factory"},
    {"username": "boss", "tenant_id": A, "is_active": True,
     "role": "super_admin"}]
calls = []
_orig_active = cloud_auth.set_user_active


def flaky(u, a):
    if u == "a2" and not calls.count(("a2-fail", a)):
        calls.append(("a2-fail", a))
        raise ConnectionError("انقطع الاتصال")
    calls.append((u, a))


cloud_auth.set_user_active = flaky
try:
    try:
        licensing.set_factory_active(A, False, users=USERS)
        part = None
    except licensing.PartialFactoryChange as e:
        part = e
    check("انقطاعٌ عند حسابٍ واحد لا يوقف البقية",
          ("a1", False) in calls and ("a3", False) in calls, calls)
    check("ويُذكر الحساب الناقص بالاسم وعدد ما تغيّر",
          part is not None and part.changed == 2 and "a2" in str(part),
          part)
    for u in USERS:
        if (u["username"], False) in calls:
            u["is_active"] = False
    n = licensing.set_factory_active(A, False, users=USERS)
    check("والمحاولة الثانية تكمل الناقص وحده", n == 1
          and calls[-1] == ("a2", False), calls)
    for u in USERS:
        if u["tenant_id"] == A and u["role"] != "super_admin":
            u["is_active"] = False
    check("المصنع (أ) موقوف كاملاً · (ب) لا يُمسّ · والمدير لا يُعدّ منه",
          licensing.factory_suspended(USERS, A)
          and not licensing.factory_suspended(USERS, B)
          and all(c[0] not in ("b1", "boss") for c in calls))

    tok_err = []

    def token_dead(u, a):
        tok_err.append(u)
        raise ValueError("انتهت صلاحية الرمز الإداري")

    cloud_auth.set_user_active = token_dead
    try:
        licensing.set_factory_active(A, True, users=USERS)
        raised = ""
    except licensing.PartialFactoryChange:
        raised = "partial"
    except ValueError as e:
        raised = "token" if cloud_auth.is_token_error(e) else str(e)
    check("انتهاء صلاحية الإدارة يتوقف فوراً ليُجدَّد الرمز ثم يُعاد كلّه",
          raised == "token" and tok_err == ["a1"], (raised, tok_err))
finally:
    cloud_auth.set_user_active = _orig_active

print("── 7) مستخدمٌ جديد لمصنعٍ موقوف يُنشأ موقوفاً")
from PyQt5 import QtWidgets  # noqa: E402
app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
import ui.super_admin_screen as sas  # noqa: E402
made, acts, msgs = [], [], []
_orig = (cloud_auth.create_user, cloud_auth.set_user_active,
         cloud_auth.list_users, QtWidgets.QInputDialog.getText,
         sas.info, sas.err)
answers = iter([("a9", True), ("pw-123456", True),
                ("b9", True), ("pw-123456", True)])
cloud_auth.create_user = lambda u, p, **k: (made.append((u, k)) or
                                            {"username": u})
cloud_auth.set_user_active = lambda u, a: acts.append((u, a))
cloud_auth.list_users = lambda: USERS
QtWidgets.QInputDialog.getText = staticmethod(lambda *a, **k: next(answers))
sas.info = lambda p, t, *a, **k: msgs.append(t)
sas.err = lambda p, t, *a, **k: msgs.append(f"ERR {t}")
try:
    scr = sas.SuperAdminScreen({"username": "boss", "role": "super_admin",
                                "is_super": True})
    scr.users, scr.plans = list(USERS), {}
    scr._fill_users()
    scr._admin = lambda fn: fn()
    scr.load_users = lambda: None
    scr.users_table.setCurrentCell(
        [u["username"] for u in scr.users].index("a1"), 0)
    scr.add_user_to_factory()
    check("(أ) موقوف: المستخدم الجديد أُنشئ ثم أُوقف معه",
          made and made[-1][0] == "a9" and ("a9", False) in acts, (made, acts))
    check("ورسالةٌ توضّح أنه يعمل عند «تفعيل المصنع»",
          msgs and "موقوف" in msgs[-1], msgs[-1:])
    scr.users_table.setCurrentCell(
        [u["username"] for u in scr.users].index("b1"), 0)
    scr.add_user_to_factory()
    check("(ب) يعمل: المستخدم الجديد نشط كما هو",
          made[-1][0] == "b9" and ("b9", False) not in acts, acts)
finally:
    (cloud_auth.create_user, cloud_auth.set_user_active,
     cloud_auth.list_users, QtWidgets.QInputDialog.getText,
     sas.info, sas.err) = _orig

print(f"\nالنتيجة: {len(OK)} ✔   {len(BAD)} ✘")
sys.exit(1 if BAD else 0)
